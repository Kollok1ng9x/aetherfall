"""Adrenaline Draught: a status-driven tradeoff consumable.

Drinking applies the ``adrenaline`` status (foes act every other
hero turn — the cadence speed lever, in status form); when it
expires it crashes into ``fatigue`` (-2 defense via the status's
``defense_delta``). Both are ordinary statuses: pips, refresh
rules, and save serialization included.
"""

import copy
import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.consumables import (
    ADRENALINE_TURNS,
    CONSUMABLES,
    FATIGUE_DEFENSE_PENALTY,
    FATIGUE_TURNS,
    spawn_keys,
)
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.merchant import stock_for_level
from aetherfall.core.status import apply_status, get_status
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    load_item_templates,
    status_template,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


def open_game(**kwargs):
    game = Game(seed=42, **kwargs)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def foe(position, name="Goblin", **kwargs):
    defaults = {
        "hp": 30, "max_hp": 30, "attack": 5, "defense": 1,
        "speed": 10, "position": position, "key": "goblin_skirmisher",
    }
    defaults.update(kwargs)
    return Fighter(name=name, **defaults)


def give(game, key, count=1):
    game.inventory[key] = game.inventory.get(key, 0) + count


def drink(game):
    give(game, "adrenaline_draught")
    assert game.use_consumable("adrenaline_draught")


# -- catalog / data -------------------------------------------------------


def test_status_templates_carry_the_mechanics():
    adrenaline = status_template("adrenaline")
    assert adrenaline is not None
    assert adrenaline.turns_remaining == ADRENALINE_TURNS == 5
    assert adrenaline.foes_half_pace
    assert adrenaline.defense_delta == 0
    fatigue = status_template("fatigue")
    assert fatigue is not None
    assert fatigue.turns_remaining == FATIGUE_TURNS == 4
    assert fatigue.defense_delta == -FATIGUE_DEFENSE_PENALTY == -2
    assert not fatigue.foes_half_pace


def test_item_data_and_spec_agree():
    template = load_item_templates()["adrenaline_draught"]
    spec = CONSUMABLES["adrenaline_draught"]
    assert template["name"] == spec.name == "Adrenaline Draught"
    assert template["kind"] == spec.kind == "consumable"
    assert template["effect"] == spec.effect == "adrenaline"
    assert template["duration"] == ADRENALINE_TURNS


def test_merchant_stocks_it_from_level_3_at_40_gold():
    keys2 = [entry.key for entry in stock_for_level(2)]
    assert "adrenaline_draught" not in keys2
    entries = {e.key: e for e in stock_for_level(3)}
    assert entries["adrenaline_draught"].price == 40
    assert entries["adrenaline_draught"].quantity == 1
    merchant_data = json.loads((DATA_DIR / "merchant.json").read_text())
    assert merchant_data["merchant"]["prices"]["adrenaline_draught"] == 40


def test_spawn_rotation_reaches_it_and_floor_spawns_it():
    assert spawn_keys(4, 2) == ["adrenaline_draught"]
    game = Game(seed=4)
    game.level = 2
    game._generate_level()
    assert any(
        item.key == "adrenaline_draught" for item in game.items
    )


# -- the buff ---------------------------------------------------------------


def test_drink_applies_adrenaline_and_names_the_trade():
    game = open_game()
    drink(game)
    status = get_status(game.player, "adrenaline")
    assert status is not None
    # Full 5 on application; the drink turn's tick leaves 4.
    assert status.turns_remaining == ADRENALINE_TURNS - 1
    assert game.consumable_count("adrenaline_draught") == 0
    # No defense cost while the buff lasts (that is the crash's job).
    assert game.player.defense_modifier == 0
    assert any(
        "Adrenaline Draught" in line and "fatigue" in line
        for line in game.log
    )


def test_adrenaline_skips_alternate_enemy_phases():
    game = open_game()
    enemy = foe((7, 5))
    game.enemies = [enemy]
    drink(game)
    # Drink turn: phase skipped, enemy has not moved.
    assert enemy.position == (7, 5)
    assert any("Adrenaline!" in line for line in game.log)
    game.wait()  # phase runs: enemy closes in
    assert enemy.position == (6, 5)
    game.wait()  # skipped again
    assert enemy.position == (6, 5)


def test_refresh_follows_status_rules_and_never_stacks():
    game = open_game()
    give(game, "adrenaline_draught", 2)
    assert game.use_consumable("adrenaline_draught")
    assert game.use_consumable("adrenaline_draught")
    statuses = [
        s for s in game.player.statuses if s.key == "adrenaline"
    ]
    assert len(statuses) == 1
    # Refreshed to full, then the second drink turn ticked once.
    assert statuses[0].turns_remaining == ADRENALINE_TURNS - 1


# -- the crash ----------------------------------------------------------------


def _run_out_adrenaline(game):
    """Wait until adrenaline expires into fatigue."""
    for _ in range(ADRENALINE_TURNS):
        if get_status(game.player, "fatigue") is not None:
            return
        game.wait()
    raise AssertionError("fatigue never arrived")


def test_expiry_crashes_into_fatigue_with_defense_penalty():
    game = open_game()
    base_defense = game.player.effective_defense
    drink(game)
    _run_out_adrenaline(game)
    assert get_status(game.player, "adrenaline") is None
    fatigue = get_status(game.player, "fatigue")
    assert fatigue is not None
    # Applied after the tick that expired adrenaline: full duration.
    assert fatigue.turns_remaining == FATIGUE_TURNS
    assert game.player.defense_modifier == -FATIGUE_DEFENSE_PENALTY
    assert game.player.effective_defense == (
        base_defense - FATIGUE_DEFENSE_PENALTY
    )
    assert any("adrenaline wears off" in line for line in game.log)
    assert any("fatigue sets in" in line for line in game.log)


def test_fatigue_expires_cleanly_and_only_once():
    game = open_game()
    base_defense = game.player.effective_defense
    drink(game)
    _run_out_adrenaline(game)
    for _ in range(FATIGUE_TURNS):
        game.wait()
    assert get_status(game.player, "fatigue") is None
    assert game.player.defense_modifier == 0
    assert game.player.effective_defense == base_defense
    crashes = [
        line for line in game.log if "fatigue sets in" in line
    ]
    assert len(crashes) == 1


def test_drink_while_fatigued_stacks_the_moment_not_the_numbers():
    game = open_game()
    drink(game)
    _run_out_adrenaline(game)
    drink(game)  # second draught, mid-crash
    assert get_status(game.player, "adrenaline") is not None
    assert get_status(game.player, "fatigue") is not None
    # One fatigue, one -2: the crash never doubles up.
    fatigues = [s for s in game.player.statuses if s.key == "fatigue"]
    assert len(fatigues) == 1
    assert game.player.defense_modifier == -FATIGUE_DEFENSE_PENALTY


def test_fatigue_refresh_reasserts_never_stacks_delta():
    hero = open_game().player
    apply_status(hero, status_template("fatigue"))
    apply_status(hero, status_template("fatigue"))
    fatigues = [s for s in hero.statuses if s.key == "fatigue"]
    assert len(fatigues) == 1
    assert fatigues[0].defense_delta == -FATIGUE_DEFENSE_PENALTY


def test_ward_turns_the_draught_aside():
    game = open_game()
    give(game, "ward_charm")
    assert game.use_consumable("ward_charm")
    assert game.player.warded
    drink(game)
    assert get_status(game.player, "adrenaline") is None
    assert any("ward turns aside" in line for line in game.log)
    for _ in range(ADRENALINE_TURNS + 2):
        game.wait()
    assert get_status(game.player, "fatigue") is None


# -- status UI ------------------------------------------------------------------


def test_statuses_show_in_hud_and_inventory_pips():
    game = open_game()
    drink(game)
    hud = "\n".join(game.hud_lines())
    assert "ADRENALINE (foes half pace," in hud
    inventory = "\n".join(game.inventory_lines())
    assert "Adrenaline (4 turns left) [####]" in inventory
    _run_out_adrenaline(game)
    hud = "\n".join(game.hud_lines())
    assert "FATIGUED (-2 defense," in hud
    inventory = "\n".join(game.inventory_lines())
    assert "Fatigue (4 turns left) [####]" in inventory


def test_use_item_overlay_lists_it_with_its_trade():
    game = open_game()
    give(game, "adrenaline_draught")
    lines = game.use_item_lines()
    assert any(
        "Adrenaline Draught x1" in line and "fatigue" in line
        for line in lines
    )


# -- saves ------------------------------------------------------------------------


def test_save_roundtrip_mid_buff():
    game = open_game()
    enemy = foe((7, 5))
    game.enemies = [enemy]
    drink(game)
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    status = get_status(loaded.player, "adrenaline")
    assert status is not None
    assert status.turns_remaining == ADRENALINE_TURNS - 1
    assert status.foes_half_pace
    assert loaded._adrenaline_parity == game._adrenaline_parity
    # The cadence survives the trip: over two waits the foe
    # closes exactly one step (one phase ran, one was skipped).
    loaded_enemy = loaded.enemies[0]
    before = loaded_enemy.position
    loaded.wait()
    loaded.wait()
    moved = abs(loaded_enemy.position[0] - before[0]) + abs(
        loaded_enemy.position[1] - before[1]
    )
    assert moved == 1


def test_save_roundtrip_mid_fatigue_keeps_the_penalty():
    game = open_game()
    drink(game)
    _run_out_adrenaline(game)
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    fatigue = get_status(loaded.player, "fatigue")
    assert fatigue is not None
    assert fatigue.defense_delta == -FATIGUE_DEFENSE_PENALTY
    assert loaded.player.defense_modifier == -FATIGUE_DEFENSE_PENALTY
    assert loaded.player.effective_defense == (
        game.player.effective_defense
    )


def test_old_save_without_adrenaline_fields_loads_clear():
    game = open_game()
    data = game.to_save_data()
    data.pop("adrenaline_parity")
    for entry in data["player"]["statuses"]:
        entry.pop("foes_half_pace", None)
        entry.pop("defense_delta", None)
    loaded = Game.from_save_data(data)
    assert loaded._adrenaline_parity is False
    assert loaded.player.defense_modifier == 0
