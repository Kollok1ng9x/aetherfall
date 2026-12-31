"""Tests for hero progression: XP, levels, ranks, boss chests."""

import copy

import pygame
import pytest

from aetherfall.core.leveling import (
    BOSS_XP,
    choose_chest_loot,
    growth_for_level,
    rank_for_level,
    xp_for_kill,
    xp_fraction,
    xp_to_next,
)
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, draw


def game_on_level(level, seed=42):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def kill(game, enemy):
    enemy.hp = 0
    game._record_kills()


# -- pure rules ---------------------------------------------------------------


def test_xp_scales_by_tier_elite_and_boss():
    assert xp_for_kill(1) == 10
    assert xp_for_kill(2) == 25
    assert xp_for_kill(3) == 60
    assert xp_for_kill(2, is_elite=True) == 50
    assert xp_for_kill(3, is_boss=True) == BOSS_XP == 150
    assert xp_for_kill(None) == 10  # data-only enemy, unknown tier
    assert xp_for_kill("junk") == 10


def test_level_curve_and_rank_thresholds():
    assert xp_to_next(1) == 40
    assert xp_to_next(2) == 70
    assert xp_to_next(5) == 160
    assert [rank_for_level(level) for level in (1, 2, 3, 5, 8, 11, 15, 30)] == [
        "E", "E", "D", "C", "B", "A", "S", "S",
    ]
    assert growth_for_level(2) == (4, 0, 0)
    assert growth_for_level(3) == (4, 1, 0)
    assert growth_for_level(4) == (4, 0, 1)
    assert growth_for_level(12) == (4, 1, 1)
    assert xp_fraction(20, 1) == 0.5
    assert xp_fraction(999, 1) == 1.0


def test_chest_loot_is_deterministic_and_scales_with_depth():
    first = choose_chest_loot(1234, 5)
    assert first == choose_chest_loot(1234, 5)
    assert first["gear_key"] in (
        "sword", "axe", "chainmail", "plate_armor", "spear", "war_spear",
    )
    assert first["consumables"] == [
        "greater_health_potion", "regeneration_potion",
    ]
    assert first["arrows"] == 6
    deep = choose_chest_loot(1234, 15)
    assert deep["gear_key"] in ("axe", "plate_armor", "war_spear")
    # First boss never pays the weakest tier: base tier is index 1.
    for seed in range(20):
        loot = choose_chest_loot(seed, 5)
        assert loot["gear_key"] in (
            "sword", "axe", "chainmail", "plate_armor",
            "spear", "war_spear",
        )


# -- XP and level-ups in the game ----------------------------------------------


def test_kills_grant_xp_by_tier_and_count_once():
    game = Game(seed=42)
    bat = next(e for e in game.enemies if e.key == "cave_bat")
    kill(game, bat)
    assert game.hero_xp == 10
    kill(game, bat)  # already counted: no double XP
    assert game.hero_xp == 10
    archer = next(
        (e for e in game.enemies if e.key == "skeleton_archer"), None
    )
    if archer is not None:
        kill(game, archer)
        assert game.hero_xp == 35


def test_level_up_growth_heal_and_log():
    game = Game(seed=42)
    game.player.hp = 10
    max_before = game.player.max_hp
    attack_before = game.player.attack
    game.hero_xp = xp_to_next(1) - 10
    bat = next(e for e in game.enemies if e.key == "cave_bat")
    kill(game, bat)
    assert game.hero_level == 2
    assert game.hero_xp == 0
    assert game.player.max_hp == max_before + 4
    assert game.player.hp == 10 + 4  # healed by the gain only
    assert game.player.attack == attack_before  # attack lands at 3
    assert any("Level up!" in m and "hero level 2" in m for m in game.log)


def test_rank_up_gets_its_own_log_line():
    game = Game(seed=42)
    game.hero_level = 2
    game.hero_xp = xp_to_next(2) - 10
    bat = next(e for e in game.enemies if e.key == "cave_bat")
    kill(game, bat)
    assert game.hero_level == 3
    assert game.hero_rank() == "D"
    assert any("Rank up: D" in m for m in game.log)
    assert "Hero level 3 (Rank D)" in game.run_summary()


def test_boss_kill_grants_large_xp_chunk():
    game = game_on_level(5)
    boss = game.living_boss()
    xp_before = game.hero_xp
    kill(game, boss)
    assert game.hero_xp + sum(
        xp_to_next(level)
        for level in range(1, game.hero_level)
    ) >= xp_before + BOSS_XP


def test_tutorial_kills_grant_no_xp():
    game = Game(seed=42, tutorial=True)
    dummy = game.enemies[0]
    kill(game, dummy)
    assert game.hero_xp == 0
    assert game.hero_level == 1


# -- boss chest -----------------------------------------------------------------


def defeat_boss(game):
    boss = game.living_boss()
    boss.hp = 0
    game._check_boss_defeat()
    return boss


def test_boss_drops_chest_on_its_tile_and_announces_it():
    game = game_on_level(5)
    boss = defeat_boss(game)
    assert game.boss_chest is not None
    assert game.boss_chest["position"] == boss.position
    assert game.boss_chest["opened"] is False
    assert any("dropped a chest" in m for m in game.log)
    # Bombs drop as floor items on the same tile.
    dropped = {item.key for item in game.items if item.position == boss.position}
    assert {"stun_bomb", "frost_bomb", "smoke_bomb"} <= dropped


def test_opening_chest_grants_gear_and_consumables_once():
    game = game_on_level(5)
    defeat_boss(game)
    chest = game.boss_chest
    game.player.position = chest["position"]
    game._pick_up_items()
    assert chest["opened"] is True
    assert game.inventory["greater_health_potion"] >= 1
    assert game.inventory["regeneration_potion"] >= 1
    assert game.arrow_count() >= 6
    # Gear was equipped or left as a floor item on the chest tile.
    gear_key = chest["gear_key"]
    equipped = (
        game.player.armor_key == gear_key or game.player.weapon_key == gear_key
    )
    on_floor = any(
        item.key == gear_key and item.position == chest["position"]
        for item in game.items
    )
    assert equipped or on_floor
    assert any("You open the boss chest" in m for m in game.log)
    potions = game.inventory["greater_health_potion"]
    game._pick_up_items()
    assert game.inventory["greater_health_potion"] == potions


def test_chest_gear_equips_when_better():
    game = game_on_level(10)
    defeat_boss(game)
    chest = game.boss_chest
    # Force the weakest current gear so the chest piece must equip.
    game.player.armor_bonus = 0
    game.player.armor_key = ""
    game.player.weapon_bonus = 0
    game.player.weapon_key = ""
    game.player.position = chest["position"]
    game._pick_up_items()
    gear_key = chest["gear_key"]
    assert (
        game.player.armor_key == gear_key or game.player.weapon_key == gear_key
    )


def test_chest_minimap_marker_explored_only():
    game = game_on_level(5)
    boss = defeat_boss(game)
    assert game.minimap_markers()["chest"] is None
    game.explored.add(boss.position)
    assert game.minimap_markers()["chest"] == boss.position
    game.player.position = boss.position
    game._pick_up_items()
    game.explored.add(boss.position)
    assert game.minimap_markers()["chest"] is None


# -- save / load ------------------------------------------------------------------


def test_progression_and_chest_survive_save_load():
    game = game_on_level(5)
    defeat_boss(game)
    game.hero_level = 4
    game.hero_xp = 33
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.hero_level == 4
    assert loaded.hero_xp == 33
    assert loaded.hero_rank() == "D"
    assert loaded.boss_chest is not None
    assert loaded.boss_chest["position"] == game.boss_chest["position"]
    assert loaded.boss_chest["gear_key"] == game.boss_chest["gear_key"]
    assert loaded.boss_chest["opened"] is False


def test_legacy_save_loads_as_level_one_no_chest():
    game = Game(seed=42)
    data = game.to_save_data()
    for field in ("hero_level", "hero_xp", "boss_chest"):
        data.pop(field, None)
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.hero_level == 1
    assert loaded.hero_xp == 0
    assert loaded.boss_chest is None


def test_corrupt_progression_fields_are_rejected():
    game = game_on_level(5)
    defeat_boss(game)
    data = game.to_save_data()
    bad = copy.deepcopy(data)
    bad["hero_level"] = 0
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(data)
    bad["hero_xp"] = -5
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(data)
    bad["boss_chest"]["gear_key"] = "nope"
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(data)
    bad["boss_chest"]["position"] = [0, 0]  # a wall on every floor
    with pytest.raises(SaveError):
        Game.from_save_data(bad)


# -- rendering ---------------------------------------------------------------------


def test_draw_with_chest_and_xp_bar_both_renderers():
    pygame.init()
    pygame.display.set_mode((1, 1))
    game = game_on_level(5)
    boss = defeat_boss(game)
    game.hero_level = 3
    game.hero_xp = 25
    game.explored.add(boss.position)
    game._update_fov()
    font = pygame.font.SysFont(None, 20)
    screen = pygame.Surface((1056, 848))
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            draw(screen, game, font, renderer=renderer, palette=palette, now_ms=0)
    # XP text rides the HUD lines' column via draw: the label is
    # rendered from hero state (asserted through the summary too).
    assert game.hero_rank() == "D"
