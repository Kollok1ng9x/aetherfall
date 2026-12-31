"""Tests for the Gloom Herald: rotation slot, gloom marks, fairness."""

import copy

import pytest

from aetherfall.core.gloom_herald import (
    MARK_COOLDOWN,
    MARK_COUNT,
    choose_marks,
)
from aetherfall.core.map_gen import FLOOR
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game

# The 3x3 block around a hero at (10, 10), as a walkable set.
BLOCK = {(x, y) for y in range(9, 12) for x in range(9, 12)}
NEIGHBOURS = BLOCK - {(10, 10)}


def herald_game(level=25, seed=42):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None and boss.key == "gloom_herald"
    # Open arena so placement is exact; mechanics only.
    game.grid = [[FLOOR] * 44 for _ in range(28)]
    game.enemies = [boss]
    game.doors = []
    game.traps = []
    game.shrines = []
    game.secrets = []
    game.items = []
    game.player.position = (10, 10)
    boss.position = (14, 10)
    game.stairs = (28, 18)
    game.visible = {(x, y) for y in range(28) for x in range(44)}
    game.explored = set(game.visible)
    boss.boss_special_cooldown = 0
    return game, boss


# -- rotation ---------------------------------------------------------------


def test_herald_holds_level_25_and_opted_out_level_20():
    _game, boss = herald_game(25)
    assert boss.name == "Gloom Herald"
    assert boss.is_boss and not boss.is_elite
    # With the final boss opted out, depth 20 is a cycle floor and
    # the fourth slot lands there instead.
    opted = Game(seed=42, final_boss=False)
    opted.level = 20
    opted._generate_level()
    assert opted.living_boss().key == "gloom_herald"


# -- choose_marks (pure) -----------------------------------------------------


def test_marks_include_hero_tile_and_stay_small():
    for salt in range(16):
        marks = choose_marks((10, 10), BLOCK, set(), salt)
        assert (10, 10) in marks
        assert len(marks) == MARK_COUNT
        assert set(marks) <= BLOCK


def test_marks_always_leave_an_unmarked_steppable_neighbour():
    # The fairness invariant: whenever the hero has any steppable
    # neighbour, at least one of them is never marked, for every
    # rotation of the pattern.
    for salt in range(64):
        marks = set(choose_marks((10, 10), BLOCK, set(), salt))
        assert NEIGHBOURS - marks, salt
    # Same with half the block walled off: the remaining steppable
    # tiles still keep an escape.
    walkable = {(10, 10), (11, 10), (10, 11), (11, 11)}
    for salt in range(16):
        marks = set(choose_marks((10, 10), walkable, set(), salt))
        assert (walkable - {(10, 10)}) - marks, salt


def test_marks_never_use_blocked_tiles_and_cornered_hero():
    blocked = {(11, 10), (10, 11)}
    for salt in range(16):
        marks = set(choose_marks((10, 10), BLOCK, blocked, salt))
        assert not marks & blocked
        assert (NEIGHBOURS - blocked) - marks, salt
    # No steppable neighbour at all: only the hero's tile is marked
    # (the hero is cornered by geometry, not by the marks).
    assert choose_marks((10, 10), {(10, 10)}, set(), 3) == ((10, 10),)


def test_marks_are_deterministic_and_rotate_with_salt():
    first = choose_marks((10, 10), BLOCK, set(), 5)
    assert first == choose_marks((10, 10), BLOCK, set(), 5)
    patterns = {choose_marks((10, 10), BLOCK, set(), salt)
                for salt in range(8)}
    assert len(patterns) > 1


# -- game flow -----------------------------------------------------------------


def test_wind_up_telegraphs_before_any_damage():
    game, boss = herald_game()
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True
    assert boss.herald_marks
    assert game.player.position in boss.herald_marks
    assert game.player.hp == hp_before
    assert game.boss_danger_tiles() == list(boss.herald_marks)
    assert any("hatched tiles" in line for line in game.log)


def test_eruption_damages_only_a_hero_on_a_marked_tile():
    game, boss = herald_game()
    game._boss_mechanics_turn(boss)  # wind-up: hero tile is marked
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True  # eruption
    expected = max(
        1, boss.attack + 2 - game.player.effective_defense
    )
    assert game.player.hp == hp_before - expected
    assert boss.herald_marks == ()
    assert boss.boss_special_cooldown == MARK_COOLDOWN
    assert game.boss_danger_tiles() == []

    game, boss = herald_game()
    game._boss_mechanics_turn(boss)  # wind-up
    marks = set(boss.herald_marks)
    escape = next(tile for tile in NEIGHBOURS if tile not in marks)
    game.player.position = escape
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True  # eruption
    assert game.player.hp == hp_before
    assert any("empty floor" in line for line in game.log)


def test_marks_recur_only_after_the_cooldown():
    game, boss = herald_game()
    game._boss_mechanics_turn(boss)  # wind-up
    game._boss_mechanics_turn(boss)  # eruption
    for _ in range(MARK_COOLDOWN):
        assert game._boss_mechanics_turn(boss) is False
        assert boss.herald_marks == ()
    assert game._boss_mechanics_turn(boss) is True
    assert boss.herald_marks


def test_phase_transition_and_telegraph_clear_cancel_marks():
    game, boss = herald_game()
    game._boss_mechanics_turn(boss)  # wind-up
    assert boss.herald_marks
    boss.hp = boss.max_hp * 2 // 3
    assert game._boss_mechanics_turn(boss) is True  # phase change
    assert boss.boss_phase == 2
    assert boss.herald_marks == ()
    # The stun funnel clears through the same helper.
    boss.herald_marks = ((10, 10),)
    game._clear_boss_telegraph(boss)
    assert boss.herald_marks == ()


def test_herald_phase_adds_are_its_congregation():
    game, boss = herald_game()
    boss.hp = boss.max_hp * 2 // 3
    assert game._boss_mechanics_turn(boss) is True
    adds = [e for e in game.enemies if not e.is_boss]
    assert [e.key for e in adds] == ["cave_bat", "cultist"]


def test_marks_are_deterministic_for_a_fixed_fight_state():
    marks = []
    for _ in range(2):
        game, boss = herald_game()
        game._boss_mechanics_turn(boss)
        marks.append(boss.herald_marks)
    assert marks[0] == marks[1]


# -- save / load -----------------------------------------------------------------


def test_herald_marks_save_roundtrip_legacy_and_corrupt():
    game, boss = herald_game()
    game._boss_mechanics_turn(boss)  # wind-up: marks pending
    data = copy.deepcopy(game.to_save_data())
    loaded = Game.from_save_data(copy.deepcopy(data))
    loaded_boss = loaded.living_boss()
    assert loaded_boss.herald_marks == boss.herald_marks
    assert loaded.boss_danger_tiles() == game.boss_danger_tiles()

    # Legacy save: the field absent loads as no marks pending.
    legacy = copy.deepcopy(data)
    for enemy in legacy["enemies"]:
        enemy.pop("herald_marks", None)
    loaded = Game.from_save_data(legacy)
    assert loaded.living_boss().herald_marks == ()

    # Corrupt: a non-boss (the hero) carrying marks is rejected.
    corrupt = copy.deepcopy(data)
    corrupt["player"]["herald_marks"] = [[10, 10]]
    with pytest.raises(SaveError):
        Game.from_save_data(corrupt)


def test_inspect_describes_the_gloom_marks():
    game, boss = herald_game()
    boss.position = (11, 10)
    game._boss_mechanics_turn(boss)
    lines = game.inspect_lines()
    assert any("Gloom marks" in line for line in lines)
    assert any("erupt next turn" in line for line in lines)
