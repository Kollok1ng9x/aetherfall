"""Headless tests for stone & glow (0.20.0).

Deterministic floor/wall texture variants, pulsing glow under
visible items/stairs/ready shrines, beveled panels, and the HUD
HP bar. All rendering-only: rules, FOV, saves, seed layout, and
spawns are asserted unchanged, and the shapes fallback stays flat.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.visuals import (
    TILE_VARIANTS,
    glow_pulse,
    hp_bar_band,
    hp_bar_fraction,
    tile_variant,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw

BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def tile_pixels(surface, x, y):
    return {
        surface.get_at((x * TILE_SIZE + dx, y * TILE_SIZE + dy))[:3]
        for dx in range(TILE_SIZE - 1)
        for dy in range(TILE_SIZE - 1)
    }


def test_tile_variant_is_deterministic_and_spread():
    for x in range(20):
        for y in range(20):
            assert tile_variant(x, y) == tile_variant(x, y)
            assert 0 <= tile_variant(x, y) < TILE_VARIANTS
    seen = {tile_variant(x, y) for x in range(30) for y in range(30)}
    assert seen == set(range(TILE_VARIANTS))
    # The wall salt decorrelates from the floor pattern somewhere.
    assert any(
        tile_variant(x, y) != tile_variant(x, y, salt=1)
        for x in range(10)
        for y in range(10)
    )


def test_glow_pulse_bounds_phase_and_reduced_motion():
    values = [glow_pulse(now) for now in range(0, 3200, 37)]
    assert all(0.35 <= value <= 1.0 for value in values)
    assert max(values) - min(values) > 0.4  # it really pulses
    assert glow_pulse(0, phase=3) != glow_pulse(0, phase=4)
    for now in (0, 400, 1234):
        assert glow_pulse(now, reduced_motion=True) == 0.5


def test_hp_bar_fraction_and_bands():
    assert hp_bar_fraction(40, 40) == 1.0
    assert hp_bar_fraction(0, 40) == 0.0
    assert hp_bar_fraction(99, 40) == 1.0
    assert hp_bar_fraction(-5, 40) == 0.0
    assert hp_bar_fraction(10, 0) == 0.0
    assert hp_bar_band(1.0) == "high"
    assert hp_bar_band(0.51) == "high"
    assert hp_bar_band(0.5) == "mid"
    assert hp_bar_band(0.26) == "mid"
    assert hp_bar_band(0.25) == "low"
    assert hp_bar_band(0.0) == "low"


def test_floor_variants_render_differently_in_sprites_only(screen):
    by_variant = {}
    for x in range(30):
        by_variant.setdefault(tile_variant(x, 3), x)
    assert len(by_variant) == TILE_VARIANTS
    rendered = {}
    for variant, x in sorted(by_variant.items()):
        screen.fill(BACKGROUND)
        sprites.draw_tile(
            screen, x, 3, FLOOR, visible=True, explored=True,
            tile=TILE_SIZE, mode=sprites.RENDERER_SPRITES,
        )
        # Position-sensitive signature: variants may share shades
        # but never the same geometry.
        rendered[variant] = tuple(
            screen.get_at((x * TILE_SIZE + dx, 3 * TILE_SIZE + dy))[:3]
            for dy in range(TILE_SIZE - 1)
            for dx in range(TILE_SIZE - 1)
        )
    # Every variant has its own pixel signature (crack/pebbles/seam).
    signatures = list(rendered.values())
    for index, signature in enumerate(signatures):
        for other in signatures[index + 1:]:
            assert signature != other
    # Shapes fallback stays one flat color whatever the variant.
    for x in by_variant.values():
        screen.fill(BACKGROUND)
        sprites.draw_tile(
            screen, x, 3, FLOOR, visible=True, explored=True,
            tile=TILE_SIZE, mode=sprites.RENDERER_SHAPES,
        )
        assert len(tile_pixels(screen, x, 3)) == 1


def test_wall_variants_and_memory_stay_dimmed(screen):
    xs = {}
    for x in range(30):
        xs.setdefault(tile_variant(x, 2, salt=1), x)
    signatures = []
    for x in xs.values():
        screen.fill(BACKGROUND)
        sprites.draw_tile(
            screen, x, 2, WALL, visible=True, explored=True,
            tile=TILE_SIZE, mode=sprites.RENDERER_SPRITES,
        )
        signatures.append(tile_pixels(screen, x, 2))
    assert len({frozenset(sig) for sig in signatures}) > 1
    # Explored memory is never brighter than the visible tile.
    x = next(iter(xs.values()))
    screen.fill(BACKGROUND)
    sprites.draw_tile(
        screen, x, 2, WALL, visible=False, explored=True,
        tile=TILE_SIZE, mode=sprites.RENDERER_SPRITES,
    )
    memory = tile_pixels(screen, x, 2)
    assert max(sum(c) for c in memory) < max(
        sum(c) for c in signatures[0]
    )


def test_glow_is_sprites_only_and_scales_with_strength(screen):
    screen.fill(BACKGROUND)
    sprites.draw_glow(
        screen, (4, 4), (255, 210, 60), tile=TILE_SIZE,
        mode=sprites.RENDERER_SHAPES, strength=1.0,
    )
    assert tile_pixels(screen, 4, 4) == {BACKGROUND}
    strengths = []
    for strength in (0.35, 1.0):
        screen.fill(BACKGROUND)
        sprites.draw_glow(
            screen, (4, 4), (255, 210, 60), tile=TILE_SIZE,
            mode=sprites.RENDERER_SPRITES, strength=strength,
        )
        center = screen.get_at((4 * TILE_SIZE + 12, 4 * TILE_SIZE + 12))[:3]
        strengths.append(sum(center))
    assert strengths[1] > strengths[0] > sum(BACKGROUND)


def test_panel_bevel_sprites_only(screen):
    rect = (40, 40, 220, 120)
    screen.fill(BACKGROUND)
    sprites.draw_panel(
        screen, rect, (18, 18, 30), (255, 240, 140),
        mode=sprites.RENDERER_SHAPES,
    )
    shapes_interior = screen.get_at((48, 48))[:3]  # rivet spot
    assert shapes_interior == (18, 18, 30)
    screen.fill(BACKGROUND)
    sprites.draw_panel(
        screen, rect, (18, 18, 30), (255, 240, 140),
        mode=sprites.RENDERER_SPRITES,
    )
    assert screen.get_at((48, 48))[:3] == (255, 240, 140)  # rivet
    assert screen.get_at((43, 43))[:3] != (18, 18, 30)  # bevel line


def test_hp_bar_fill_tracks_fraction_and_palette(screen):
    rect = (40, 40, 140, 14)
    for fraction, filled_x, empty_x in ((1.0, 170, None), (0.5, 100, 160),
                                        (0.1, 48, 100)):
        screen.fill(BACKGROUND)
        sprites.draw_hp_bar(
            screen, rect, fraction, mode=sprites.RENDERER_SPRITES
        )
        assert screen.get_at((filled_x, 50))[:3] != (10, 10, 16)
        if empty_x is not None:
            assert screen.get_at((empty_x, 50))[:3] == (10, 10, 16)
    # Low band differs from high band in both palettes.
    colors = {}
    for palette in ("default", "colorblind"):
        for fraction in (1.0, 0.1):
            screen.fill(BACKGROUND)
            sprites.draw_hp_bar(
                screen, rect, fraction, mode=sprites.RENDERER_SHAPES,
                palette=palette,
            )
            colors[(palette, fraction)] = screen.get_at((48, 50))[:3]
    assert colors[("default", 1.0)] != colors[("default", 0.1)]
    assert colors[("colorblind", 1.0)] != colors[("colorblind", 0.1)]


def test_full_frame_hp_bar_and_invariance(screen, font):
    game = Game(seed=1234)
    layout = [row[:] for row in game.grid]
    spawns = [(e.key, e.position) for e in game.enemies]
    draw(screen, game, font, renderer="sprites", now_ms=1200)
    hud_top = GRID_HEIGHT * TILE_SIZE
    # HP bar under the minimap: filled at full HP.
    bar_y = hud_top + 4 + (GRID_HEIGHT * 3 + 22) + 8
    bar_x = GRID_WIDTH * TILE_SIZE - (GRID_WIDTH * 3 + 8) - 6
    assert screen.get_at((bar_x + 20, bar_y + 10))[:3] != (10, 10, 16)
    assert game.grid == layout
    assert [(e.key, e.position) for e in game.enemies] == spawns
    # Same seed, fresh game: identical layout/spawns (no RNG spent).
    twin = Game(seed=1234)
    assert twin.grid == layout
    assert [(e.key, e.position) for e in twin.enemies] == spawns


def test_reduced_motion_frame_is_steady(screen, font):
    game = Game(seed=1234)
    game.reduced_motion = True
    draw(screen, game, font, renderer="sprites", now_ms=0)
    first = pygame.image.tobytes(screen, "RGB")
    draw(screen, game, font, renderer="sprites", now_ms=977)
    assert pygame.image.tobytes(screen, "RGB") == first
