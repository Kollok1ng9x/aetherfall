"""Tests for the clean HUD (feat/hud-clean) and leveling feedback.

Luiz's playtest complaints, pinned: the HUD carried settings
states, gear prose, and a full controls line (too much
information, didn't look good), and leveling "was not working" —
XP applied but the XP bar fell off the bottom of the HUD in
large-text mode and no feedback showed when XP was gained.
"""

import pygame
import pytest

from aetherfall.core.leveling import xp_to_next
from aetherfall.core.palette import semantic_color
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    minimap_bar_stack,
)
from aetherfall.sprites import minimap_rect

BOARD = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
HUD_TOP = GRID_HEIGHT * TILE_SIZE


@pytest.fixture(autouse=True, scope="module")
def _pygame():
    pygame.init()
    pygame.display.set_mode((1, 1))
    yield
    pygame.quit()


def kill(game, enemy):
    enemy.hp = 0
    game._record_kills()


# -- clean HUD structure -------------------------------------------------------


@pytest.mark.parametrize("large_text", [False, True])
def test_hud_is_three_lines_at_both_text_sizes(large_text):
    game = Game(seed=42, large_text=large_text)
    lines = game.hud_lines()
    assert len(lines) == 3
    run, supplies, status = lines
    assert "Level 1" in run and "Normal" in run and "Wanderer" in run
    assert "Foes:" in run
    assert supplies.startswith("Heal ")
    for label in ("Regen", "Stun", "Frost", "Blink", "Smoke",
                  "Arrows", "Keys"):
        assert f"{label} " in supplies
    assert supplies.endswith("F1 help")
    assert "Dash ready / Whirl ready" in status


@pytest.mark.parametrize("large_text", [False, True])
def test_hud_drops_settings_gear_and_controls_prose(large_text):
    game = Game(seed=42, large_text=large_text)
    joined = "\n".join(game.hud_lines())
    for clutter in ("Fullscreen", "Sound:", "Palette:", "Armor:",
                    "Weapon:", "choose a target", "quick shot"):
        assert clutter not in joined
    # Everything removed still lives somewhere reachable: settings
    # states in the menu, gear in the inventory overlay, full
    # controls in the help (asserted by their own test modules).
    menu = Game(seed=42, choosing_difficulty=True)
    menu_text = "\n".join(menu.difficulty_menu_lines())
    assert "Fullscreen:" in menu_text and "Sound:" in menu_text
    assert "Palette:" in menu_text and "Large text:" in menu_text
    inventory = "\n".join(game.inventory_lines())
    assert "Equipped:" in inventory and "Armor:" in inventory


@pytest.mark.parametrize("large_text", [False, True])
def test_hud_lines_fit_beside_minimap(large_text):
    game = Game(seed=42, large_text=large_text)
    game.smoke_turns = 3
    font = pygame.font.SysFont(None, 24 if large_text else 20,
                               bold=large_text)
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, BOARD[0], HUD_TOP,
        large_text=large_text,
    )[0]
    for line in game.hud_lines():
        assert font.size(line)[0] < minimap_left - 16, line


# -- XP bar always inside the HUD ----------------------------------------------


@pytest.mark.parametrize("large_text", [False, True])
def test_xp_bar_rect_inside_hud_at_both_text_sizes(large_text):
    minimap = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, BOARD[0], HUD_TOP,
        large_text=large_text,
    )
    bar_rect, xp_label_y, xp_bar_rect = minimap_bar_stack(
        minimap, HUD_TOP
    )
    assert bar_rect[1] > minimap[1] + minimap[3]  # below the panel
    assert xp_label_y > bar_rect[1]
    assert xp_bar_rect[1] > xp_label_y
    # The regression: the XP bar's bottom edge is inside the HUD.
    assert xp_bar_rect[1] + xp_bar_rect[3] <= HUD_TOP + HUD_HEIGHT


@pytest.mark.parametrize("large_text", [False, True])
def test_xp_bar_actually_paints_at_both_text_sizes(large_text):
    game = Game(seed=42, large_text=large_text)
    game.hero_xp = 20  # half of the level-1 curve: visible fill
    screen = pygame.Surface(BOARD)
    font = pygame.font.SysFont(None, 20)
    draw(screen, game, font)
    minimap = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, BOARD[0], HUD_TOP,
        large_text=large_text,
    )
    _, _, xp_bar_rect = minimap_bar_stack(minimap, HUD_TOP)
    fill = semantic_color("default", "xp")
    left, top, width, height = xp_bar_rect
    painted = any(
        tuple(screen.get_at((x, y)))[:3] == fill
        for x in range(left + 2, left + width - 2)
        for y in range(top + 1, top + height - 1)
    )
    assert painted, "XP bar fill must be visible inside the HUD"


# -- leveling feedback ----------------------------------------------------------


def test_kill_awards_xp_with_floater_and_level_up_growth():
    game = Game(seed=42)
    game.player.hp = 10
    max_before = game.player.max_hp
    game.hero_xp = xp_to_next(1) - 10
    bat = next(e for e in game.enemies if e.key == "cave_bat")
    kill(game, bat)
    # XP landed and the level-up applied its growth.
    assert game.hero_level == 2
    assert game.hero_xp == 0
    assert game.player.max_hp == max_before + 4
    assert game.player.hp == 14
    # The award floater materialises on the next drawn frame at
    # the slain enemy's tile, in the XP channel (not damage/heal).
    screen = pygame.Surface(BOARD)
    font = pygame.font.SysFont(None, 20)
    draw(screen, game, font, now_ms=1000)
    xp_floaters = game.visual_effects.xp_floaters(1000)
    assert xp_floaters
    position, text, heal, *_ = xp_floaters[-1]
    assert position == bat.position
    assert text == "+10 XP"
    assert heal is False
    assert game.visual_effects.floaters(1000) == [
        f for f in game.visual_effects.floaters(1000)
        if f[1] != "+10 XP"
    ]


def test_xp_floater_suppressed_under_reduced_motion_log_carries_it():
    game = Game(seed=42, reduced_motion=True)
    bat = next(e for e in game.enemies if e.key == "cave_bat")
    kill(game, bat)
    assert game.hero_xp == 10
    screen = pygame.Surface(BOARD)
    font = pygame.font.SysFont(None, 20)
    draw(screen, game, font, now_ms=1000)
    assert game.visual_effects.xp_floaters(
        1000, reduced_motion=True
    ) == []
    assert any("+10 XP from the" in m for m in game.log)


def test_level_up_banner_shows_rank_and_dismisses():
    game = Game(seed=42)
    game.hero_xp = xp_to_next(1) - 10
    bat = next(e for e in game.enemies if e.key == "cave_bat")
    kill(game, bat)
    assert game.level_banner is not None
    title, subtitle = game.level_banner
    assert title == "LEVEL UP!"
    assert "Lv 2" in subtitle and "Rank E" in subtitle
    screen = pygame.Surface(BOARD)
    font = pygame.font.SysFont(None, 20)
    draw(screen, game, font, now_ms=1000)
    assert game.level_banner_started_ms == 1000
    # Any key dismisses it without being consumed by the banner.
    handle_key(pygame.K_F1, game)
    assert game.level_banner is None
    assert game.overlay == "help"  # the F1 press still worked


def test_rank_up_banner_headlines_the_promotion():
    game = Game(seed=42)
    game.hero_level = 2
    game.hero_xp = xp_to_next(2) - 10
    bat = next(e for e in game.enemies if e.key == "cave_bat")
    kill(game, bat)
    assert game.hero_level == 3
    assert game.level_banner is not None
    title, subtitle = game.level_banner
    assert title == "RANK UP: D!"
    assert "Lv 3" in subtitle and "Rank D" in subtitle


def test_level_banner_fades_out_on_its_own():
    game = Game(seed=42)
    game.hero_xp = xp_to_next(1) - 10
    bat = next(e for e in game.enemies if e.key == "cave_bat")
    kill(game, bat)
    screen = pygame.Surface(BOARD)
    font = pygame.font.SysFont(None, 20)
    draw(screen, game, font, now_ms=1000)
    assert game.level_banner is not None
    draw(screen, game, font, now_ms=2500)  # past the ~1s life
    assert game.level_banner is None
