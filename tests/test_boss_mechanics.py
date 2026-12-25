"""Tests for boss mechanics wave 2: phases, specials, adds, enrage."""

import copy

import pytest

from aetherfall.core.boss_mechanics import (
    charge_tiles,
    danger_tiles,
    enrage_stacks,
    phase_for_hp,
    slam_tiles,
)
from aetherfall.core.map_gen import FLOOR
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status
from aetherfall.main import Game, status_template


def boss_game(level=5, seed=42):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None
    # Open arena so placement/lanes are exact; mechanics only.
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


def test_phase_thresholds_and_enrage_curve():
    assert phase_for_hp(48, 48) == 1
    assert phase_for_hp(33, 48) == 1
    assert phase_for_hp(32, 48) == 2
    assert phase_for_hp(17, 48) == 2
    assert phase_for_hp(16, 48) == 3
    assert enrage_stacks(24) == 0
    assert enrage_stacks(25) == 1
    assert enrage_stacks(34) == 1
    assert enrage_stacks(35) == 2
    assert enrage_stacks(500) == 3


def test_danger_tile_geometry():
    assert len(slam_tiles((5, 5))) == 9
    assert (5, 5) in slam_tiles((5, 5))
    assert charge_tiles((2, 5), (6, 5)) == [(3, 5), (4, 5), (5, 5), (6, 5)]
    assert charge_tiles((2, 5), (6, 6)) == []
    assert danger_tiles("", (2, 5), (6, 5)) == []


def test_phase_transition_summons_adds_and_consumes_turn():
    game, boss = boss_game()
    attack_before = boss.attack
    boss.hp = boss.max_hp * 2 // 3
    assert game._boss_mechanics_turn(boss) is True
    assert boss.boss_phase == 2
    assert boss.attack == attack_before + 1
    adds = [e for e in game.enemies if not e.is_boss]
    assert [e.key for e in adds] == ["cave_bat", "cave_bat"]
    assert all(e.is_alive and not e.is_elite for e in adds)
    positions = [e.position for e in game.enemies] + [game.player.position]
    assert len(positions) == len(set(positions))
    assert any("phase 2" in line for line in game.log)
    # Same HP again: no re-trigger, no extra adds.
    boss.boss_special_cooldown = 99
    assert game._boss_mechanics_turn(boss) is False
    assert len([e for e in game.enemies if not e.is_boss]) == 2


def test_phase3_adds_and_ranged_bonus_and_tyrant_adds():
    game, boss = boss_game(level=10)
    assert boss.key == "pyre_tyrant"
    ranged_before = boss.ranged_attack
    boss.hp = 1  # both thresholds crossed at once
    assert game._boss_mechanics_turn(boss) is True
    assert boss.boss_phase == 3
    assert boss.ranged_attack == ranged_before + 1
    keys = [e.key for e in game.enemies if not e.is_boss]
    assert keys == [
        "goblin_skirmisher", "goblin_skirmisher",
        "ember_imp", "goblin_skirmisher",
    ]


def test_slam_windup_then_hit_and_miss():
    game, boss = boss_game()
    boss.position = (11, 10)  # adjacent: slam range
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True
    assert boss.boss_telegraph_kind == "slam"
    assert game.player.position in game.boss_danger_tiles()
    assert game.player.hp == hp_before  # wind-up deals no damage
    # Hero stays: slam lands for attack + 2 - defense.
    assert game._boss_mechanics_turn(boss) is True
    expected = max(1, boss.attack + 2 - game.player.effective_defense)
    assert game.player.hp == hp_before - expected
    assert boss.boss_telegraph_kind == ""
    assert boss.boss_special_cooldown == 5  # phase 1
    # Wind up again, hero steps out of the 3x3: clean miss.
    boss.boss_special_cooldown = 0
    assert game._boss_mechanics_turn(boss) is True
    game.player.position = (10, 5)
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True
    assert game.player.hp == hp_before
    assert any("empty floor" in line for line in game.log)


def test_charge_windup_hit_moves_boss_adjacent_and_miss_rushes_past():
    game, boss = boss_game()  # boss (14,10), hero (10,10): lane of 4
    assert game._boss_mechanics_turn(boss) is True
    assert boss.boss_telegraph_kind == "charge"
    assert game.boss_danger_tiles() == [(13, 10), (12, 10), (11, 10), (10, 10)]
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True
    expected = max(1, boss.attack + 1 - game.player.effective_defense)
    assert game.player.hp == hp_before - expected
    assert boss.position == (11, 10)  # stopped adjacent to the hero
    # Again from range; hero sidesteps: boss rushes to the marked
    # tile and deals nothing.
    boss.position = (14, 10)
    boss.boss_special_cooldown = 0
    assert game._boss_mechanics_turn(boss) is True
    game.player.position = (10, 8)
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True
    assert game.player.hp == hp_before
    assert boss.position == (10, 10)


def test_charge_blocked_lane_and_unseen_boss_never_winds_up():
    game, boss = boss_game()
    from aetherfall.core.map_gen import WALL

    game.grid[10][12] = WALL
    assert game._boss_mechanics_turn(boss) is False
    assert boss.boss_telegraph_kind == ""
    game.grid[10][12] = FLOOR
    game.visible = {game.player.position}
    assert game._boss_mechanics_turn(boss) is False
    assert boss.boss_telegraph_kind == ""


def test_stun_cancels_windup_in_enemy_phase():
    game, boss = boss_game()
    boss.position = (11, 10)
    assert game._boss_mechanics_turn(boss) is True
    assert boss.boss_telegraph_kind == "slam"
    apply_status(boss, status_template("stun"))
    hp_before = game.player.hp
    game._enemy_turns()
    assert boss.boss_telegraph_kind == ""
    assert game.player.hp == hp_before


def test_soft_enrage_warns_then_stacks_once_each():
    game, boss = boss_game()
    boss.boss_special_cooldown = 99
    attack_before = boss.attack
    boss.boss_fight_turns = 19
    game._boss_mechanics_turn(boss)  # turn 20: warning only
    assert boss.boss_enrage == 0
    assert any("losing patience" in line for line in game.log)
    boss.boss_fight_turns = 24
    game._boss_mechanics_turn(boss)  # turn 25: first stack
    assert boss.boss_enrage == 1
    assert boss.attack == attack_before + 1
    game._boss_mechanics_turn(boss)  # turn 26: no double-apply
    assert boss.attack == attack_before + 1
    boss.boss_fight_turns = 200
    game._boss_mechanics_turn(boss)  # capped at 3 total
    assert boss.boss_enrage == 3
    assert boss.attack == attack_before + 3


def test_unengaged_boss_does_not_count_fight_turns():
    game, boss = boss_game()
    boss.position = (29, 0)
    game.visible = {game.player.position}
    assert game._boss_mechanics_turn(boss) is False
    assert boss.boss_fight_turns == 0


def test_adds_do_not_act_on_arrival_phase():
    game, boss = boss_game()
    boss.hp = boss.max_hp // 2
    boss.position = (11, 10)
    hp_before = game.player.hp
    game._enemy_turns()
    adds = [e for e in game.enemies if not e.is_boss]
    assert len(adds) == 2
    # Boss spent its action on the transition; adds sat out.
    assert game.player.hp == hp_before


def test_boss_mechanics_save_roundtrip_and_legacy_and_corrupt():
    game, boss = boss_game()
    boss.boss_phase = 2
    boss.boss_telegraph_kind = "slam"
    boss.boss_telegraph_target = game.player.position
    boss.boss_special_cooldown = 2
    boss.boss_fight_turns = 30
    boss.boss_enrage = 1
    data = copy.deepcopy(game.to_save_data())
    loaded = Game.from_save_data(copy.deepcopy(data))
    loaded_boss = loaded.living_boss()
    assert loaded_boss.boss_phase == 2
    assert loaded_boss.boss_telegraph_kind == "slam"
    assert loaded_boss.boss_telegraph_target == game.player.position
    assert loaded_boss.boss_special_cooldown == 2
    assert loaded_boss.boss_fight_turns == 30
    assert loaded_boss.boss_enrage == 1
    assert loaded.boss_danger_tiles() == game.boss_danger_tiles()

    # Legacy save: fields absent load as phase-1 defaults.
    legacy = copy.deepcopy(data)
    for enemy in legacy["enemies"]:
        for field in (
            "boss_phase", "boss_telegraph_kind", "boss_telegraph_target",
            "boss_special_cooldown", "boss_fight_turns", "boss_enrage",
        ):
            enemy.pop(field, None)
    loaded = Game.from_save_data(legacy)
    assert loaded.living_boss().boss_phase == 1
    assert loaded.living_boss().boss_telegraph_kind == ""

    # Corrupt: unknown special / non-boss carrying mechanics.
    corrupt = copy.deepcopy(data)
    for enemy in corrupt["enemies"]:
        if enemy["is_boss"]:
            enemy["boss_telegraph_kind"] = "meteor"
    with pytest.raises(SaveError):
        Game.from_save_data(corrupt)
    corrupt = copy.deepcopy(data)
    corrupt["player"]["boss_enrage"] = 2
    with pytest.raises(SaveError):
        Game.from_save_data(corrupt)


def test_inspect_names_phase_and_pending_special():
    game, boss = boss_game()
    boss.position = (11, 10)
    game._boss_mechanics_turn(boss)
    lines = game.inspect_lines()
    assert any("Phase 1 of 3" in line for line in lines)
    assert any("slam wound up" in line for line in lines)
