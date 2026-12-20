"""Difficulty settings (#11): scaling table, menu, save/load."""

import copy

import pygame
import pytest

from aetherfall.core.difficulty import DIFFICULTIES, difficulty_settings
from aetherfall.main import Game, handle_key


@pytest.fixture(autouse=True)
def _pygame():
    pygame.init()
    yield


def game_at_level(difficulty: str, level: int, seed: int = 42) -> Game:
    game = Game(seed=seed, difficulty=difficulty)
    game.level = level
    game._generate_level()
    return game


def test_normal_balance_after_0130_early_pressure_pass():
    # 0.13.0 deliberately retired the pre-0.6.0 classic Normal lock
    # after a playtest found it "super easy" on levels 1-2: flat
    # base bonuses bite from level 1, growth is faster, extra spawns
    # start a level earlier, and descend healing is smaller. The
    # simulation evidence lives in tests/test_balance.py.
    normal = difficulty_settings("normal")
    # Flat +2 HP / +1 attack from level 1, then +4 HP/level and
    # +2 attack every three levels.
    assert [normal.enemy_hp_bonus(level) for level in (1, 2, 3, 5)] == [
        2, 6, 10, 18,
    ]
    assert [normal.enemy_attack_bonus(level) for level in (1, 2, 3, 4, 5)] == [
        1,
        1,
        2,
        3,
        3,
    ]
    # Extra spawns from level 2, every other room.
    assert not normal.extra_spawns(1, 0)
    assert normal.extra_spawns(2, 0)
    assert not normal.extra_spawns(2, 1)
    assert normal.extra_spawns(3, 2)
    # Two healing potions (unchanged), +3 HP on descend.
    assert normal.healing_potions == 2
    assert normal.descend_heal == 3
    # Boss: 48 HP base, first Warden +1 attack, +10 HP and +1 more
    # attack per additional boss floor.
    assert [normal.boss_hp_bonus(n) for n in (1, 2, 3)] == [0, 10, 20]
    assert [normal.boss_attack_bonus(n) for n in (1, 2, 3)] == [1, 2, 3]


def test_story_keeps_classic_numbers_exactly():
    # Story is the accessible on-ramp and did not move in 0.13.0.
    story = difficulty_settings("story")
    assert story.enemy_hp_base == 0 and story.enemy_attack_base == 0
    assert [story.enemy_hp_bonus(level) for level in (1, 2, 3, 5)] == [
        0, 2, 4, 8,
    ]
    assert [story.enemy_attack_bonus(level) for level in (1, 4, 7)] == [0, 1, 2]
    assert story.extra_spawn_level == 5
    assert story.healing_potions == 3
    assert story.descend_heal == 8
    assert [story.boss_hp_bonus(n) for n in (1, 2, 3)] == [0, 5, 10]
    assert [story.boss_attack_bonus(n) for n in (1, 2, 3)] == [0, 0, 1]


def test_story_is_gentler_and_hard_is_tougher():
    story, normal, hard = (DIFFICULTIES[key] for key in ("story", "normal", "hard"))
    for level in (2, 3, 5, 10):
        assert story.enemy_hp_bonus(level) < normal.enemy_hp_bonus(level)
        assert hard.enemy_hp_bonus(level) > normal.enemy_hp_bonus(level)
    assert story.enemy_attack_bonus(7) < normal.enemy_attack_bonus(7)
    assert hard.enemy_attack_bonus(7) > normal.enemy_attack_bonus(7)
    assert story.extra_spawn_level > normal.extra_spawn_level > hard.extra_spawn_level
    assert story.healing_potions > normal.healing_potions > hard.healing_potions
    assert story.descend_heal > normal.descend_heal > hard.descend_heal
    assert story.boss_hp_bonus(3) < normal.boss_hp_bonus(3) < hard.boss_hp_bonus(3)
    assert hard.boss_attack_bonus(1) > normal.boss_attack_bonus(1)


def test_same_seed_enemy_stats_scale_with_difficulty():
    # Same seed/level => same rooms and enemy choices; only stats and
    # counts differ.
    story = game_at_level("story", 5)
    normal = game_at_level("normal", 5)
    hard = game_at_level("hard", 5)
    assert story.grid == normal.grid == hard.grid
    normal_by_pos = {e.position: e for e in normal.enemies if not e.is_boss}
    for enemy in story.enemies:
        if enemy.is_boss:
            continue
        twin = normal_by_pos[enemy.position]
        assert enemy.key == twin.key
        assert enemy.max_hp == twin.max_hp - 10  # story +8 vs normal +18 at level 5
        assert enemy.attack <= twin.attack
    # Hard spawns at least as many enemies as Normal on level 5, and
    # Story no more than Normal (extra-spawn thresholds 1/2/5).
    assert len(hard.enemies) >= len(normal.enemies) >= len(story.enemies)


def test_boss_stats_scale_but_ward_rules_unchanged():
    story = game_at_level("story", 5)
    normal = game_at_level("normal", 5)
    hard = game_at_level("hard", 5)
    assert normal.living_boss().max_hp == 48
    assert story.living_boss().max_hp == 48
    assert hard.living_boss().max_hp == 48
    # First Warden attack: Story 8, Normal 9, Hard 10.
    assert story.living_boss().attack == 8
    assert normal.living_boss().attack == 9
    assert hard.living_boss().attack == normal.living_boss().attack + 1
    # Level 10 alternates to the Pyre Tyrant (44 base HP).
    deep_hard = game_at_level("hard", 10)
    deep_normal = game_at_level("normal", 10)
    assert deep_normal.living_boss().key == "pyre_tyrant"
    assert deep_normal.living_boss().max_hp == 54  # 44 + 10
    assert deep_hard.living_boss().max_hp == 58  # 44 + 14
    # The ward still seals the stairs on every difficulty.
    for game in (story, normal, hard):
        game.player.position = game.stairs
        game.descend()
        assert game.level == 5


def test_healing_potion_availability_scales():
    def healing_count(game):
        return sum(
            1 for item in game.items if item.kind == "potion" and item.heal > 0
        )

    # Level 1: plan is healing potions + one more from the pool.
    assert healing_count(game_at_level("story", 1)) == 4
    assert healing_count(game_at_level("normal", 1)) == 3
    assert healing_count(game_at_level("hard", 1)) == 2


def test_descend_heal_scales():
    for difficulty, expected in (("story", 8), ("normal", 3), ("hard", 2)):
        game = Game(seed=42, difficulty=difficulty)
        game.player.hp = 10
        game.player.position = game.stairs
        game.descend()
        assert game.level == 2
        assert game.player.hp == 10 + expected


def test_menu_selection_keys():
    game = Game(seed=42, choosing_difficulty=True)
    assert game.choosing_difficulty
    handle_key(pygame.K_1, game)
    assert game.difficulty == "story"
    assert not game.choosing_difficulty
    assert "Story" in game.hud_lines()[0]

    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_3, game)
    assert game.difficulty == "hard"

    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_RETURN, game)
    assert game.difficulty == "normal"

    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_ESCAPE, game)
    assert game.difficulty == "normal"


def test_menu_ignores_game_keys_and_cannot_change_mid_run():
    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_w, game)  # movement does nothing in the menu
    assert game.choosing_difficulty
    assert game.turn_count == 0
    game.choose_difficulty("hard")
    # Once chosen, difficulty is locked for the run.
    assert not game.choose_difficulty("story")
    assert game.difficulty == "hard"
    handle_key(pygame.K_1, game)
    assert game.difficulty == "hard"


def test_restart_reopens_menu_with_same_bindings():
    game = Game(seed=42, difficulty="hard")
    fresh = handle_key(pygame.K_r, game)
    assert fresh is not game
    assert fresh.choosing_difficulty
    handle_key(pygame.K_2, fresh)
    assert fresh.difficulty == "normal"
    assert fresh.level == 1


def test_difficulty_in_hud_and_log():
    game = Game(seed=42, difficulty="hard")
    assert "Hard" in game.hud_lines()[0]
    assert any("Difficulty: Hard" in message for message in game.log)


def test_save_load_preserves_difficulty():
    game = game_at_level("hard", 3)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.difficulty == "hard"
    assert not loaded.choosing_difficulty


def test_old_save_without_difficulty_defaults_to_normal():
    game = Game(seed=42, difficulty="story")
    data = copy.deepcopy(game.to_save_data())
    del data["difficulty"]
    loaded = Game.from_save_data(data)
    assert loaded.difficulty == "normal"


def test_invalid_difficulty_in_save_rejected():
    game = Game(seed=42)
    data = copy.deepcopy(game.to_save_data())
    data["difficulty"] = "nightmare"
    with pytest.raises(Exception, match="difficulty"):
        Game.from_save_data(data)
