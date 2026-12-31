"""Mimic treasure chests: the ordinary chests can bite back.

From level 5, 8% of the ordinary treasure chests (the boss
chest and a cursed floor's extra chest — the dict-shape chest
family) are mimics, rolled purely from the level seed on their
own stream. Stepping onto one wakes the mimic instead of
paying out; killing it leaves the real chest, with the full
would-be loot, where it fell. The Gambler's Chest is never a
mimic, and secret-room cache mimics are unchanged.
"""

import copy
import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from aetherfall import main as main_module
from aetherfall.core.cursed_floors import roll_curse_chest_loot
from aetherfall.core.difficulty import difficulty_settings
from aetherfall.core.gambling_chest import (
    GamblersChest,
    place_gamblers_chest,
)
from aetherfall.core.leveling import (
    CHEST_ARROWS,
    CHEST_CONSUMABLES,
    choose_chest_loot,
)
from aetherfall.core.map_gen import FLOOR, WALL, generate_dungeon
from aetherfall.core.mimic_chests import (
    MIMIC_CHEST_CHANCE,
    MIMIC_CHEST_MIN_LEVEL,
    MIMIC_KEY,
    MIMIC_TEMPLATE,
    floor_mimic_stats,
    reveal_tiles,
    roll_chest_mimic,
)
from aetherfall.core.savegame import SaveError
from aetherfall.core.secret_rooms import (
    MIMIC_CHANCE as SECRET_MIMIC_CHANCE,
)
from aetherfall.core.secret_rooms import (
    mimic_stats as secret_mimic_stats,
)
from aetherfall.core.secret_rooms import (
    place_secret_room,
)
from aetherfall.main import Game, load_enemy_templates

DATA_ENEMIES = Path(__file__).resolve().parents[1] / "data" / "enemies.json"


def game_at(seed, level):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def level_seed(seed, level):
    return seed + (level - 1) * 7919


def find_mimic_cursed_game():
    """First seed whose level-6 floor is cursed, chested, mimic."""
    for seed in range(600):
        if not roll_chest_mimic(level_seed(seed, 6), 6):
            continue
        game = game_at(seed, 6)
        if game.floor_curse is not None and game.cursed_chest is not None:
            return game
    raise AssertionError("no mimic cursed floor found")


def find_mimic_boss_seed():
    """First seed whose level-5 boss chest rolls as a mimic."""
    for seed in range(600):
        if roll_chest_mimic(level_seed(seed, 5), 5):
            return seed
    raise AssertionError("no mimic boss-chest seed found")


def defeat_boss(game):
    boss = game.living_boss()
    boss.hp = 0
    game._check_boss_defeat()
    return boss


def chest_mimics(game):
    return [
        enemy
        for enemy in game.enemies
        if enemy.key == MIMIC_KEY and enemy.chest_mimic
    ]


# -- the roll (pure) ----------------------------------------------------------


def test_roll_never_fires_below_min_level():
    assert MIMIC_CHEST_MIN_LEVEL == 5
    for level in range(1, MIMIC_CHEST_MIN_LEVEL):
        for seed in range(200):
            assert roll_chest_mimic(seed, level) is False


def test_roll_is_deterministic_and_occasional():
    hits = 0
    for seed in range(2000):
        first = roll_chest_mimic(seed, 5)
        assert roll_chest_mimic(seed, 5) is first
        hits += first
    fraction = hits / 2000
    # The stated 8%, with generous sampling slack either way.
    assert MIMIC_CHEST_CHANCE == 0.08
    assert 0.04 < fraction < 0.12


def test_stats_scale_modestly_with_depth():
    assert floor_mimic_stats(5, 0, 0) == {
        "name": "Mimic",
        "hp": 18,
        "max_hp": 18,
        "attack": 6,
        "defense": 1,
        "speed": 9,
        "color": (200, 150, 70),
    }
    assert floor_mimic_stats(10, 0, 0)["hp"] == 28
    assert floor_mimic_stats(10, 0, 0)["attack"] == 7
    assert floor_mimic_stats(15, 0, 0)["hp"] == 38
    assert floor_mimic_stats(15, 0, 0)["attack"] == 8
    assert floor_mimic_stats(20, 0, 0)["hp"] == 48
    assert floor_mimic_stats(20, 0, 0)["attack"] == 9
    # Difficulty bonuses ride on top, like the secret original's.
    assert floor_mimic_stats(5, 4, 2)["hp"] == 22
    assert floor_mimic_stats(5, 4, 2)["attack"] == 8


# -- the template: codex yes, spawn pools no -----------------------------------


def test_mimic_template_is_code_side_and_never_spawns():
    templates = load_enemy_templates()
    assert templates[MIMIC_KEY]["name"] == "Mimic"
    assert templates[MIMIC_KEY]["no_spawn"] is True
    assert templates[MIMIC_KEY] is not MIMIC_TEMPLATE  # merged copy
    # Kept out of the contributor data file (issue #56).
    data = json.loads(DATA_ENEMIES.read_text(encoding="utf-8"))
    assert MIMIC_KEY not in data
    # No natural floor ever fields one as a random spawn.
    for seed in range(12):
        for level in (6, 11, 16, 21, 26):
            game = game_at(seed, level)
            assert all(e.key != MIMIC_KEY for e in game.enemies)


def test_reveal_tiles_knockback_rules():
    grid, _rooms = generate_dungeon(seed=7)
    floor_tiles = [
        (x, y)
        for y, row in enumerate(grid)
        for x, tile in enumerate(row)
        if tile == FLOOR
    ]
    chest = floor_tiles[len(floor_tiles) // 2]
    tiles = reveal_tiles(grid, chest, blocked=set())
    assert tiles is not None
    mimic_tile, hero_tile = tiles
    assert mimic_tile == chest
    assert hero_tile != chest
    assert max(abs(hero_tile[0] - chest[0]), abs(hero_tile[1] - chest[1])) == 1
    assert grid[hero_tile[1]][hero_tile[0]] == FLOOR
    # Blocked neighbours are skipped; all blocked means no wake.
    neighbours = {
        (chest[0] + dx, chest[1] + dy)
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
    } - {chest}
    assert reveal_tiles(grid, chest, blocked=neighbours) is None
    # A walled-in chest tile cannot wake either.
    walls = [[WALL] * 5 for _ in range(5)]
    walls[2][2] = FLOOR
    assert reveal_tiles(walls, (2, 2), blocked=set()) is None


# -- generation differential ----------------------------------------------------


def test_mimic_roll_never_shifts_a_floors_spawns(monkeypatch):
    game = find_mimic_cursed_game()
    assert game.cursed_chest["mimic"] is True
    monkeypatch.setattr(main_module, "roll_chest_mimic", lambda *a, **k: False)
    plain = game_at(game.seed, 6)
    assert plain.cursed_chest is not None
    assert plain.cursed_chest["mimic"] is False
    # Everything but the flag is byte-identical: tile, loot, spawns.
    for field in ("position", "gear_key", "consumables", "arrows", "opened"):
        assert plain.cursed_chest[field] == game.cursed_chest[field]
    assert [(e.key, e.position) for e in plain.enemies] == [
        (e.key, e.position) for e in game.enemies
    ]
    assert [(i.key, i.position) for i in plain.items] == [
        (i.key, i.position) for i in game.items
    ]
    assert plain.grid == game.grid
    assert plain.stairs == game.stairs
    # The loot itself still comes from the untouched loot roll.
    loot = roll_curse_chest_loot(seed=level_seed(game.seed, 6) + 32, level=6)
    assert game.cursed_chest["gear_key"] == loot["gear_key"]


# -- reveal: combat instead of loot ----------------------------------------------


def test_cursed_chest_mimic_wakes_instead_of_paying():
    game = find_mimic_cursed_game()
    chest = game.cursed_chest
    chest_tile = chest["position"]
    arrows_before = game.inventory.get("arrows", 0)
    game.player.position = chest_tile
    game._pick_up_items()
    # No payout: the chest is held, opened, and still flagged.
    assert chest["opened"] is True
    assert chest["mimic"] is True
    assert game.inventory.get("arrows", 0) == arrows_before
    assert not any(
        line.startswith("You open the cursed chest:") for line in game.log
    )
    assert any("sprouts teeth" in line for line in game.log)
    # The mimic stands on the chest tile; the hero was knocked back.
    mimics = chest_mimics(game)
    assert len(mimics) == 1
    mimic = mimics[0]
    assert mimic.position == chest_tile
    assert mimic.is_alive and not mimic.is_elite and not mimic.is_boss
    assert game.player.position != chest_tile
    assert max(
        abs(game.player.position[0] - chest_tile[0]),
        abs(game.player.position[1] - chest_tile[1]),
    ) == 1
    # Depth-scaled stats, difficulty bonuses included.
    settings = difficulty_settings(game.difficulty)
    expected = floor_mimic_stats(
        game.level,
        settings.enemy_hp_bonus(game.level),
        settings.enemy_attack_bonus(game.level),
    )
    assert mimic.max_hp == expected["hp"]
    assert mimic.attack == expected["attack"]
    assert mimic.defense == 1 and mimic.speed == 9


def test_boss_chest_mimic_wakes_and_pays_after_the_kill():
    seed = find_mimic_boss_seed()
    game = game_at(seed, 5)
    defeat_boss(game)
    chest = game.boss_chest
    assert chest is not None and chest["mimic"] is True
    # The loot rolled exactly as an honest chest's would.
    loot = choose_chest_loot(level_seed(seed, 5), 5)
    assert chest["gear_key"] == loot["gear_key"]
    assert chest["consumables"] == loot["consumables"]
    assert chest["arrows"] == loot["arrows"]
    game.player.position = chest["position"]
    game._pick_up_items()
    assert chest["opened"] is True  # held by the mimic
    assert len(chest_mimics(game)) == 1
    mimic = chest_mimics(game)[0]
    # Kill it: the chest returns where it fell, claimable, honest.
    mimic.hp = 0
    game._record_kills()
    assert chest["opened"] is False
    assert chest["mimic"] is False
    assert chest["position"] == mimic.position
    assert any("chest it was guarding" in line for line in game.log)
    arrows_before = game.inventory.get("arrows", 0)
    game.player.position = chest["position"]
    game._pick_up_items()
    assert chest["opened"] is True
    assert game.inventory.get("arrows", 0) == arrows_before + CHEST_ARROWS
    for key in CHEST_CONSUMABLES:
        assert game.inventory.get(key, 0) >= 1


def test_cursed_mimic_kill_restores_the_full_loot():
    game = find_mimic_cursed_game()
    chest = game.cursed_chest
    loot_before = {
        field: chest[field] for field in ("gear_key", "consumables", "arrows")
    }
    game.player.position = chest["position"]
    game._pick_up_items()
    mimic = chest_mimics(game)[0]
    mimic.hp = 0
    game._record_kills()
    assert chest["opened"] is False and chest["mimic"] is False
    assert chest["position"] == mimic.position
    for field, value in loot_before.items():
        assert chest[field] == value
    game.player.position = chest["position"]
    game._pick_up_items()
    assert chest["opened"] is True
    assert any(
        line.startswith("You open the cursed chest:") for line in game.log
    )


def test_non_mimic_chest_without_the_flag_claims_normally():
    # A pre-feature chest dict (no "mimic" key at all) opens as loot.
    game = game_at(42, 5)
    defeat_boss(game)
    chest = game.boss_chest
    chest.pop("mimic", None)
    game.player.position = chest["position"]
    game._pick_up_items()
    assert chest["opened"] is True
    assert chest_mimics(game) == []


# -- the other chest systems are untouched ---------------------------------------


def test_gamblers_chest_is_still_never_a_mimic():
    placed = place_gamblers_chest(
        *generate_dungeon(seed=3), seed=99, level=6, occupied=set()
    )
    assert not hasattr(GamblersChest, "mimic")
    if placed is not None:
        assert not hasattr(placed, "mimic")


def test_secret_room_mimics_are_unchanged():
    assert SECRET_MIMIC_CHANCE == 0.35
    assert secret_mimic_stats(3, 0, 0) == {
        "name": "Mimic",
        "hp": 18,
        "max_hp": 18,
        "attack": 6,
        "defense": 1,
        "speed": 9,
        "color": (200, 150, 70),
    }
    # Placement still rolls mimics on the secret stream alone.
    grid, rooms = generate_dungeon(seed=11)
    secret = place_secret_room(grid, rooms, seed=123, level=3)
    assert secret is not None  # this seed hides one; flag is its own roll
    assert isinstance(secret.mimic, bool)


def test_secret_mimic_is_not_a_chest_mimic():
    # The in-game secret mimic wakes with chest_mimic False, so
    # the chest-restore funnel never fires for it; its loot
    # rides elite_drop exactly as before (test_secret_rooms).
    for seed in range(200):
        game = game_at(seed, 3)
        if game.secrets and game.secrets[0].mimic:
            break
    else:
        raise AssertionError("no secret mimic floor found")
    secret = game.secrets[0]
    game.enemies = []
    game.player.position = secret.entry
    game._open_chest(secret)
    mimics = [e for e in game.enemies if e.key == MIMIC_KEY]
    assert len(mimics) == 1
    assert mimics[0].chest_mimic is False
    assert mimics[0].elite_drop  # the guarded cache item


# -- codex & inspect --------------------------------------------------------------


def test_codex_lists_the_mimic_without_spoiling_it():
    game = Game(seed=42)
    text = "\n".join(game.codex_lines())
    assert "/20 enemies" in text
    assert "Mimic" not in text  # undiscovered: no name leaks
    game.codex.enemies[MIMIC_KEY] = 2
    text = "\n".join(game.codex_lines())
    assert "Mimic" in text
    assert "2 kills" in text


def test_revealed_mimic_can_be_inspected():
    game = find_mimic_cursed_game()
    game.player.position = game.cursed_chest["position"]
    game._pick_up_items()
    mimic = chest_mimics(game)[0]
    game.inspected = mimic
    lines = game.inspect_lines()
    assert any("Mimic" in line for line in lines)


# -- saves -------------------------------------------------------------------------


def test_save_round_trip_keeps_the_mimic_flag():
    game = find_mimic_cursed_game()
    data = game.to_save_data()
    assert data["cursed_chest"]["mimic"] is True
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.cursed_chest == game.cursed_chest
    assert loaded.cursed_chest["mimic"] is True


def test_old_save_without_the_flag_loads_with_no_mimic():
    game = find_mimic_cursed_game()
    data = game.to_save_data()
    data["cursed_chest"].pop("mimic")
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.cursed_chest["mimic"] is False
    # And it opens as an honest chest — the pre-feature behaviour.
    chest = loaded.cursed_chest
    loaded.player.position = chest["position"]
    loaded._pick_up_items()
    assert chest["opened"] is True
    assert chest_mimics(loaded) == []


def test_save_mid_fight_keeps_the_held_chest_and_mimic():
    game = find_mimic_cursed_game()
    chest = game.cursed_chest
    game.player.position = chest["position"]
    game._pick_up_items()
    assert len(chest_mimics(game)) == 1
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    loaded_chest = loaded.cursed_chest
    assert loaded_chest["mimic"] is True
    assert loaded_chest["opened"] is True  # still held
    loaded_mimics = chest_mimics(loaded)
    assert len(loaded_mimics) == 1
    # The fight can finish after the reload: kill pays the chest.
    loaded_mimics[0].hp = 0
    loaded._record_kills()
    assert loaded_chest["opened"] is False
    assert loaded_chest["mimic"] is False
    assert loaded_chest["position"] == loaded_mimics[0].position


def test_corrupt_mimic_flag_is_rejected():
    game = find_mimic_cursed_game()
    data = game.to_save_data()
    data["cursed_chest"]["mimic"] = "yes"
    with pytest.raises(SaveError):
        Game.from_save_data(copy.deepcopy(data))
    # A fighter claiming a chest it cannot hold is rejected too:
    # the woken mimic relabelled as another enemy, flag still set.
    game.player.position = game.cursed_chest["position"]
    game._pick_up_items()
    data = game.to_save_data()
    for entry in data["enemies"]:
        if entry["key"] == MIMIC_KEY:
            entry["key"] = "slime"
    with pytest.raises(SaveError):
        Game.from_save_data(copy.deepcopy(data))
