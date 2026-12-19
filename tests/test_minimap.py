"""Explored-tile minimap (#12): reveal rules and headless rendering."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw
from aetherfall.sprites import (
    COLOR_MINIMAP_BOSS,
    COLOR_MINIMAP_HERO,
    COLOR_MINIMAP_PANEL,
    COLOR_MINIMAP_STAIRS,
    MINIMAP_SCALE,
    draw_minimap,
    minimap_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def make_screen():
    return pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )


def minimap_pixel(screen, game, position):
    """Center pixel of one tile on the drawn minimap."""
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    x = rect[0] + 4 + position[0] * MINIMAP_SCALE + MINIMAP_SCALE // 2
    y = rect[1] + 18 + position[1] * MINIMAP_SCALE + MINIMAP_SCALE // 2
    return screen.get_at((x, y))[:3]


def test_markers_only_reveal_explored_stairs():
    game = Game(seed=42)
    markers = game.minimap_markers()
    assert markers["hero"] == game.player.position
    assert markers["explored"] == game.explored
    if game.stairs not in game.explored:
        assert markers["stairs"] is None
    game.explored.add(game.stairs)
    assert game.minimap_markers()["stairs"] == game.stairs
    # No enemy/item markers exist at all; traps mark only once
    # revealed and explored (none are revealed at spawn), and
    # shrines only once explored (none spawn on level 1).
    assert set(markers) == {
        "explored", "visible", "hero", "stairs", "boss", "traps", "doors",
        "shrines", "ward_shrines",
    }
    assert markers["traps"] == []
    assert markers["shrines"] == []
    assert markers["ward_shrines"] == []


def test_boss_marker_rules():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None
    # Unexplored boss room: no marker, no leak.
    game.explored = {game.player.position}
    game.visible = {game.player.position}
    assert game.minimap_markers()["boss"] is None
    # Stairs explored but boss unseen: mark the boss room (stairs),
    # not the boss's exact tile.
    game.explored.add(game.stairs)
    if boss.position not in game.visible:
        assert game.minimap_markers()["boss"] == game.stairs
    # Boss currently visible: exact tile.
    game.visible.add(boss.position)
    game.explored.add(boss.position)
    assert game.minimap_markers()["boss"] == boss.position
    # Dead boss: no marker.
    boss.hp = 0
    assert game.minimap_markers()["boss"] is None


def test_unexplored_tiles_stay_dark_and_explored_tiles_draw():
    game = Game(seed=42)
    font = pygame.font.SysFont(None, 20)
    unseen = next(
        (x, y)
        for y in range(GRID_HEIGHT)
        for x in range(GRID_WIDTH)
        if (x, y) not in game.explored
    )
    for mode in ("sprites", "shapes"):
        screen = make_screen()
        draw(screen, game, font, renderer=mode)
        assert minimap_pixel(screen, game, unseen) == COLOR_MINIMAP_PANEL
        explored_floor = next(
            pos for pos in game.explored if pos != game.player.position
        )
        assert minimap_pixel(screen, game, explored_floor) != COLOR_MINIMAP_PANEL


def test_hero_stairs_boss_markers_render_in_both_modes():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    # Reveal stairs + boss so all markers are eligible.
    game.explored.update({game.stairs, boss.position})
    game.visible.update({game.stairs, boss.position})
    font = pygame.font.SysFont(None, 20)
    for mode in ("sprites", "shapes"):
        screen = make_screen()
        draw(screen, game, font, renderer=mode)
        assert minimap_pixel(screen, game, game.player.position) == COLOR_MINIMAP_HERO
        # Stairs cross center is white (boss diamond may overlay the
        # stairs tile only when the boss stands there; it does not).
        if game.stairs != boss.position:
            assert minimap_pixel(screen, game, game.stairs) == COLOR_MINIMAP_STAIRS
        # Boss diamond ring: a pixel 5px above the boss center.
        rect = minimap_rect(
            GRID_WIDTH,
            GRID_HEIGHT,
            GRID_WIDTH * TILE_SIZE,
            GRID_HEIGHT * TILE_SIZE,
        )
        cx = rect[0] + 4 + boss.position[0] * MINIMAP_SCALE + MINIMAP_SCALE // 2
        cy = rect[1] + 18 + boss.position[1] * MINIMAP_SCALE + MINIMAP_SCALE // 2
        assert screen.get_at((cx, cy - 5))[:3] == COLOR_MINIMAP_BOSS


def test_minimap_rect_fits_hud_without_covering_log():
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    left, top, width, height = rect
    assert left + width <= GRID_WIDTH * TILE_SIZE
    assert top + height <= GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT
    # Log lines start at x=8 on the left; the panel stays right.
    assert left > GRID_WIDTH * TILE_SIZE // 2


def test_draw_minimap_ignores_out_of_bounds_explored():
    game = Game(seed=42)
    font = pygame.font.SysFont(None, 20)
    screen = make_screen()
    markers = game.minimap_markers()
    markers["explored"] = set(markers["explored"]) | {(999, 999), (-1, 0)}
    draw_minimap(
        screen,
        game.grid,
        markers,
        font,
        rect=minimap_rect(
            GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
        ),
        mode="sprites",
    )
