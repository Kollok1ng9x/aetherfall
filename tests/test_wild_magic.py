"""Wild magic surges: deep-floor scroll risk, telegraphed + fair."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import get_status
from aetherfall.core.wild_magic import (
    BENEFICIAL,
    CHAOTIC,
    SURGES,
    WILD_MIN_DEPTH,
    choose_surge,
    is_wild_depth,
    roll_surge,
    surge_chance,
    surge_for_key,
    surge_percent,
    wild_warning,
)
from aetherfall.main import Game, draw


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def open_game(level=8):
    game = Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.level = level
    game.explored = set()
    game._update_fov()
    return game


def enemy(position, hp=10, name="Goblin Skirmisher"):
    return Fighter(
        name=name, hp=hp, max_hp=hp, attack=4, defense=0, speed=12,
        position=position, key="goblin_skirmisher",
    )


def apply(game, key):
    game._apply_wild_surge(surge_for_key(key))


# -- pure table / chance ----------------------------------------------------


def test_chance_curve_and_telegraph_percent():
    assert surge_chance(1) == 0.0
    assert surge_chance(WILD_MIN_DEPTH - 1) == 0.0
    assert surge_chance(6) == pytest.approx(0.15)
    assert surge_chance(8) == pytest.approx(0.25)
    assert surge_chance(11) == pytest.approx(0.40)
    assert surge_chance(30) == pytest.approx(0.40)  # capped
    assert surge_percent(8) == 25
    assert is_wild_depth(6) and not is_wild_depth(5)
    assert not is_wild_depth(True) and not is_wild_depth("8")
    assert "25%" in wild_warning(8)
    assert wild_warning(5) == ""


def test_table_weights_and_kinds():
    assert sum(surge.weight for surge in SURGES) == 100
    beneficial = sum(s.weight for s in SURGES if s.kind == BENEFICIAL)
    chaotic = sum(s.weight for s in SURGES if s.kind == CHAOTIC)
    assert beneficial == 55 and chaotic == 45
    keys = [surge.key for surge in SURGES]
    assert len(set(keys)) == len(keys)
    assert surge_for_key("nova").name == "Nova"
    assert surge_for_key("nope") is None
    assert surge_for_key(None) is None
    assert surge_for_key(3) is None


def test_roll_is_deterministic_and_shallow_never_surges():
    rng = random.Random(7)
    assert roll_surge(5, rng) is None
    # Shallow rolls consume no randomness.
    assert rng.random() == random.Random(7).random()
    first = [roll_surge(10, random.Random(n)) for n in range(50)]
    again = [roll_surge(10, random.Random(n)) for n in range(50)]
    assert first == again
    assert any(surge is not None for surge in first)
    assert all(
        surge in SURGES for surge in first if surge is not None
    )
    picked = {choose_surge(random.Random(n)).key for n in range(200)}
    assert picked == {surge.key for surge in SURGES}


# -- telegraphs --------------------------------------------------------------


def test_hud_help_and_inventory_telegraph_the_risk():
    game = open_game(level=8)
    assert any("WILD MAGIC 25% scroll surge" in line
               for line in game.hud_lines())
    assert "scrolls surge" in "\n".join(game.help_lines())
    game.inventory["blink_scroll"] = 1
    assert any("25% surge chance" in line
               for line in game.inventory_lines())
    shallow = open_game(level=5)
    assert not any("WILD MAGIC" in line for line in shallow.hud_lines())


def test_descend_into_wild_depth_warns():
    game = open_game(level=5)
    game.player.position = game.stairs
    game.descend()
    assert game.level == 6
    assert any("Wild magic crackles" in line and "15%" in line
               for line in game.log)


# -- surge effects -----------------------------------------------------------


def test_bloom_heals_capped_and_regenerates():
    game = open_game()
    game.player.hp = game.player.max_hp - 3
    apply(game, "aether_bloom")
    assert game.player.hp == game.player.max_hp
    assert get_status(game.player, "regeneration") is not None


def test_nova_hits_visible_only_and_counts_kills():
    game = open_game()
    near = enemy((6, 5), hp=5, name="Near")
    far = enemy((19, 11), hp=10, name="Far")
    game.enemies = [near, far]
    game._update_fov()
    assert near.position in game.visible
    assert far.position not in game.visible
    apply(game, "nova")
    assert not near.is_alive
    assert far.hp == 10
    assert game.enemies_defeated == 1


def test_echo_overcharge_and_wardwind():
    game = open_game()
    game.inventory["blink_scroll"] = 0
    apply(game, "echo_scroll")
    assert game.inventory["blink_scroll"] == 2
    game.ability_ready_turn = {"dash": 99}
    arrows = game.inventory.get("arrows", 0)
    apply(game, "overcharge")
    assert game.ability_ready_turn == {}
    assert game.inventory["arrows"] == arrows + 6
    foe = enemy((6, 5))
    foe.aiming = True
    game.enemies = [foe]
    apply(game, "wardwind")
    assert not foe.aiming
    assert game.smoke_turns == 3


def test_backlash_never_kills():
    game = open_game()
    game.player.hp = 3
    apply(game, "backlash")
    assert game.player.hp == 1
    apply(game, "backlash")
    assert game.player.hp == 1
    assert game.player.is_alive


def test_swap_trades_with_nearest_visible():
    game = open_game()
    near = enemy((7, 5), name="Near")
    far = enemy((9, 5), name="Far")
    game.enemies = [far, near]
    game._update_fov()
    apply(game, "swap")
    assert game.player.position == (7, 5)
    assert near.position == (5, 5)
    assert far.position == (9, 5)


def test_scatter_lands_on_safe_visible_tile():
    game = open_game()
    before = game.player.position
    apply(game, "scatter")
    assert game.player.position != before
    assert game.player.position in game.visible
    assert game.player.position != game.stairs


def test_alarm_and_gravity():
    game = open_game()
    foe = enemy((8, 5))
    game.enemies = [foe]
    game._update_fov()
    apply(game, "alarm")
    assert foe.alerted_turns == 6
    apply(game, "gravity")
    assert foe.position == (7, 5)
    apply(game, "gravity")
    assert foe.position == (6, 5)


def test_surge_with_no_visible_enemies_is_harmless():
    game = open_game()
    for key in ("nova", "swap", "alarm", "gravity"):
        apply(game, key)  # logs only, never crashes
    assert game.player.is_alive


# -- integration with scroll use --------------------------------------------


def test_maybe_surge_deterministic_for_run_state():
    outcomes = []
    for _ in range(2):
        game = open_game(level=11)
        game.turn_count = 17
        outcomes.append(game._maybe_wild_surge())
    assert outcomes[0] == outcomes[1]


def test_blink_scroll_can_surge_deep_but_never_shallow():
    surged = False
    for turn in range(40):
        game = open_game(level=11)
        game.turn_count = turn
        game.inventory["blink_scroll"] = 1
        assert game.use_blink_scroll(random.Random(turn)) is True
        if game.wild_magic_surges:
            surged = True
            assert game.wild_magic_last in {
                surge.key for surge in SURGES
            }
            assert any("Wild magic surges" in line for line in game.log)
            break
    assert surged
    for turn in range(20):
        game = open_game(level=5)
        game.turn_count = turn
        game.inventory["blink_scroll"] = 1
        assert game.use_blink_scroll(random.Random(turn)) is True
        assert game.wild_magic_surges == 0


def test_tutorial_never_surges():
    game = open_game(level=11)
    game.tutorial_active = True
    for turn in range(20):
        game.turn_count = turn
        assert game._maybe_wild_surge() is None
    assert not any("WILD MAGIC" in line for line in game.hud_lines())


# -- save additive ------------------------------------------------------------


def test_save_round_trip_legacy_and_corrupt():
    game = open_game(level=8)
    game.wild_magic_surges = 2
    game.wild_magic_last = "nova"
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.wild_magic_surges == 2
    assert loaded.wild_magic_last == "nova"

    legacy = copy.deepcopy(data)
    del legacy["wild_magic_surges"], legacy["wild_magic_last"]
    loaded = Game.from_save_data(legacy)
    assert loaded.wild_magic_surges == 0
    assert loaded.wild_magic_last is None

    for bad in (
        dict(data, wild_magic_surges=-1),
        dict(data, wild_magic_surges=True),
        dict(data, wild_magic_last="meteor"),
        dict(data, wild_magic_surges=0),  # last still set: disagree
        dict(data, wild_magic_last=None),  # count still 2: disagree
    ):
        with pytest.raises(SaveError):
            Game.from_save_data(copy.deepcopy(bad))


def test_draw_both_renderers_on_wild_floor():
    game = open_game(level=8)
    screen = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        draw(screen, game, font, renderer=renderer)
