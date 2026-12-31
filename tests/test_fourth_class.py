"""Fourth hero class: Shadow profile, first strike, class quest."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.hero_classes import HERO_CLASS_ORDER, HERO_CLASSES
from aetherfall.core.menu import menu_layout, text_max_width, wrap_line
from aetherfall.core.records import load_class_records, update_record
from aetherfall.core.savegame import SaveError
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    parse_cli_args,
)


def _adjacent_enemy(game, hp=30, defense=0):
    enemy = game.enemies[0]
    enemy.position = (game.player.position[0] + 1, game.player.position[1])
    game.grid[enemy.position[1]][enemy.position[0]] = 0  # FLOOR
    enemy.hp = enemy.max_hp = hp
    enemy.defense = defense
    enemy.armor_bonus = 0
    game._update_fov()
    return enemy


def test_shadow_profile_is_frail_with_blink_start():
    shadow = HERO_CLASSES["shadow"]
    assert HERO_CLASS_ORDER == (
        "wanderer", "warden", "pyromancer", "shadow", "stormcaller",
        "ranger", "paladin",
    )
    # Frailest hero, few arrows: first strike is not a free upgrade.
    assert shadow.max_hp < HERO_CLASSES["pyromancer"].max_hp
    assert shadow.defense == 1
    assert shadow.starting_inventory == {
        "health_potion": 1,
        "short_bow": 1,
        "arrows": 8,
        "blink_scroll": 1,
    }
    assert shadow.first_strike_bonus == 3
    assert shadow.quest_goal == 3
    game = Game(seed=1, hero_class="shadow")
    assert (game.player.hp, game.player.max_hp) == (32, 32)
    assert game.blink_scroll_count() == 1
    assert game.first_strike_ready
    assert game.class_quest_progress == 0
    assert any("Class quest:" in line for line in game.log)
    assert any("FIRST STRIKE READY" in line for line in game.hud_lines())
    assert any("Quest 0/3" in line for line in game.inventory_lines())
    assert game.ability_name("dash") == "Shadow Step"
    assert game.ability_name("whirlwind") == "Umbral Cyclone"


def test_menu_key_7_picks_shadow_then_difficulty_starts_it():
    game = Game(seed=1234, choosing_difficulty=True)
    lines = game.difficulty_menu_lines()
    assert any("7. Shadow" in line for line in lines)
    assert any("4-9 class" in line for line in lines)
    handle_key(pygame.K_7, game)
    assert game.hero_class == "shadow"
    assert game.choosing_difficulty
    assert any(
        "Shadow [selected]" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_2, game)
    assert not game.choosing_difficulty
    assert game.hero_class == "shadow"
    assert game.player.hp == 32
    # Class cannot change mid-run.
    handle_key(pygame.K_4, game)
    assert game.hero_class == "shadow"


def test_menu_with_four_classes_fits_both_text_sizes():
    pygame.init()
    for large in (False, True):
        game = Game(
            seed=1234, choosing_difficulty=True, large_text=large,
            hero_class="shadow",
        )
        font = pygame.font.SysFont(
            None, 24 if large else 20, bold=large
        )
        rows = []
        for line in game.difficulty_menu_lines():
            rows.extend(
                wrap_line(
                    line, text_max_width(large),
                    lambda s, f=font: f.size(s)[0],
                )
            )
        for row in rows:
            assert font.size(row)[0] <= text_max_width(large), row
        panel = menu_layout(
            GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE,
            len(rows), large_text=large,
        ).panel
        assert panel[1] >= 8
        assert panel[1] + panel[3] <= GRID_HEIGHT * TILE_SIZE - 8
        if not large:
            assert len(rows) == len(game.difficulty_menu_lines())


def test_first_strike_bonus_once_per_floor():
    game = Game(seed=7, hero_class="shadow", companion=False)
    enemy = _adjacent_enemy(game)
    game.player_move(1, 0)
    # Attack 8 + 3 first strike, defense 0.
    assert enemy.hp == 30 - 11
    assert not game.first_strike_ready
    assert any("First strike!" in line for line in game.log)
    assert not any(
        "FIRST STRIKE READY" in line for line in game.hud_lines()
    )
    # Second bump on the same floor is a plain hit.
    enemy.position = (game.player.position[0] + 1, game.player.position[1])
    game.player_move(1, 0)
    assert enemy.hp == 30 - 11 - 8
    # Descending re-arms it.
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.first_strike_ready


def test_first_strike_not_spent_by_bow_or_whirlwind():
    game = Game(seed=7, hero_class="shadow")
    enemy = _adjacent_enemy(game)
    enemy.position = (game.player.position[0] + 2, game.player.position[1])
    game.grid[enemy.position[1]][enemy.position[0]] = 0
    game._update_fov()
    game.shoot()
    assert game.first_strike_ready
    enemy.position = (game.player.position[0] + 1, game.player.position[1])
    game.whirlwind()
    assert game.first_strike_ready


def test_other_classes_have_no_first_strike():
    game = Game(seed=7, hero_class="wanderer", companion=False)
    enemy = _adjacent_enemy(game)
    game.player_move(1, 0)
    assert enemy.hp == 30 - 8
    assert not any("First strike" in line for line in game.log)
    assert not any("Class quest" in line for line in game.log)


def test_bonus_damage_still_counts_as_melee_for_thorns():
    attacker = Fighter(
        name="Hero", hp=32, max_hp=32, attack=8, defense=1, speed=11
    )
    defender = Fighter(
        name="Thorned", hp=30, max_hp=30, attack=5, defense=2, speed=5,
        affix_thorns_damage=2,
    )
    message = resolve_attack(attacker, defender, bonus_damage=3)
    assert defender.hp == 30 - (8 + 3 - 2)
    assert attacker.hp == 30  # thorns bit back
    assert "Thorns bite" in message


def test_class_quest_rewards_blink_scroll_exactly_once():
    game = Game(seed=7, hero_class="shadow")
    assert game.blink_scroll_count() == 1
    for expected in (1, 2, 3):
        game.first_strike_ready = True
        enemy = _adjacent_enemy(game, hp=5)
        game.player_move(1, 0)
        assert not enemy.is_alive
        assert game.class_quest_progress == expected
    assert game.blink_scroll_count() == 2
    assert any("Class quest complete" in line for line in game.log)
    # Further first-strike kills never re-grant the reward.
    game.first_strike_ready = True
    enemy = _adjacent_enemy(game, hp=5)
    game.player_move(1, 0)
    assert game.class_quest_progress == 3
    assert game.blink_scroll_count() == 2


def test_quest_progress_only_counts_first_strike_kills():
    game = Game(seed=7, hero_class="shadow")
    # Plain kill after the strike is spent: no progress.
    game.first_strike_ready = False
    enemy = _adjacent_enemy(game, hp=5)
    game.player_move(1, 0)
    assert not enemy.is_alive
    assert game.class_quest_progress == 0
    # Bow kill with the strike ready: no progress, strike kept.
    game.first_strike_ready = True
    enemy = _adjacent_enemy(game, hp=5)
    enemy.position = (game.player.position[0] + 2, game.player.position[1])
    game.grid[enemy.position[1]][enemy.position[0]] = 0
    game._update_fov()
    game.shoot()
    assert game.class_quest_progress == 0
    assert game.first_strike_ready


def test_save_round_trip_old_and_corrupt():
    game = Game(seed=5, hero_class="shadow")
    game.first_strike_ready = False
    game.class_quest_progress = 2
    data = game.to_save_data()
    assert data["hero_class"] == "shadow"
    assert data["first_strike_ready"] is False
    assert data["class_quest_progress"] == 2
    loaded = Game.from_save_data(json.loads(json.dumps(data)))
    assert loaded.hero_class == "shadow"
    assert not loaded.first_strike_ready
    assert loaded.class_quest_progress == 2
    # Additive: pre-Shadow saves load ready with no progress.
    del data["first_strike_ready"], data["class_quest_progress"]
    loaded = Game.from_save_data(data)
    assert loaded.first_strike_ready
    assert loaded.class_quest_progress == 0
    for field, bad in (
        ("first_strike_ready", "yes"),
        ("class_quest_progress", -1),
        ("class_quest_progress", True),
        ("class_quest_progress", "two"),
    ):
        data[field] = bad
        with pytest.raises(SaveError, match=field):
            Game.from_save_data(data)
        del data[field]


def test_shadow_records_history_and_cli(tmp_path):
    path = tmp_path / "records.json"
    update = update_record(
        path, "normal", depth=3, kills=8, hero_class="shadow"
    )
    assert update.is_new_class_best
    assert load_class_records(path)["normal"]["shadow"].depth == 3
    assert parse_cli_args(["--class", "shadow"]).hero_class == "shadow"
    game = Game(seed=11, hero_class="shadow")
    assert "Normal Shadow" in game.share_summary_line()
    assert any(
        "Shadow:" in line for line in game.records_lines()
    )


def test_same_seed_same_dungeon_and_draw_shadow():
    pygame.init()
    pygame.display.set_mode((64, 64))
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    wanderer = Game(seed=99)
    shadow = Game(seed=99, hero_class="shadow")
    assert shadow.grid == wanderer.grid
    assert shadow.stairs == wanderer.stairs
    assert [e.name for e in shadow.enemies] == [
        e.name for e in wanderer.enemies
    ]
    for large in (False, True):
        for renderer in ("sprites", "shapes"):
            game = Game(
                seed=1234, hero_class="shadow", large_text=large,
                choosing_difficulty=True,
            )
            draw(screen, game, font, renderer=renderer, now_ms=5000)
            game.choose_difficulty("normal")
            draw(screen, game, font, renderer=renderer, now_ms=5000)
            game.overlay = "records"
            draw(screen, game, font, renderer=renderer, now_ms=5000)
            game.overlay = "inventory"
            draw(screen, game, font, renderer=renderer, now_ms=5000)
