"""Headless tests for volumetric light shafts (torches + grates).

Presentation only: pure math in ``core/light_shafts.py``, hash-
placed (no gameplay RNG stream), drawn below entities/telegraphs/
markers and only from visible sources, clipped at unseen/solid
tiles. These tests pin determinism, alpha caps, intensity/flash
scaling, reduced-motion stillness, occlusion, shapes/high-contrast
neutrality, and gameplay invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.light_shafts import (
    GRATE_SPACING,
    MAX_GRATES,
    MAX_MOTE_ALPHA,
    MAX_SHAFT_ALPHA,
    MAX_SHAFTS,
    grate_positions,
    resolve_light_shafts,
    shaft_strength,
)
from aetherfall.light_shafts_render import (
    beam_colors,
    draw_grate,
    draw_light_shafts,
)
from aetherfall.main import Game, draw


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _room(width=24, height=16, wall_row=2):
    """Open room: one wall row sources can hang on, floor elsewhere."""
    grid = [[0] * width for _ in range(height)]
    grid[wall_row] = [1] * width
    visible = {(x, y) for y in range(height) for x in range(width)}
    return grid, visible


def test_grate_placement_deterministic_spaced_and_excluding():
    grid, _ = _room()
    first = grate_positions(grid, 1234)
    assert first == grate_positions(grid, 1234)
    assert 0 < len(first) <= MAX_GRATES
    assert list(first) == sorted(first)
    for x, y in first:
        assert grid[y][x] != 0 and grid[y + 1][x] == 0
    for i, a in enumerate(first):
        for b in first[i + 1:]:
            assert abs(a[0] - b[0]) + abs(a[1] - b[1]) >= GRATE_SPACING
    excluded = grate_positions(grid, 1234, exclude=set(first))
    assert not set(excluded) & set(first)


def test_shaft_strength_follows_intensity_setting():
    assert shaft_strength(100) == 1.0
    assert shaft_strength(50) == 0.5
    assert shaft_strength(0) == 0.0
    assert shaft_strength("junk") == 1.0  # corrupt-means-default
    # Reduced motion stills motion, not brightness (dust convention).
    assert shaft_strength(100, reduced_motion=True) == 1.0
    assert shaft_strength(0, reduced_motion=True) == 0.0


def test_shafts_deterministic_capped_and_visible_only():
    grid, visible = _room()
    torches = [(4, 2), (12, 2), (20, 2)]
    grates = [(8, 2)]
    shafts = resolve_light_shafts(torches, grates, grid, visible, 10_000)
    assert shafts == resolve_light_shafts(
        torches, grates, grid, visible, 10_000
    )
    assert {s.kind for s in shafts} == {"torch", "grate"}
    for shaft in shafts:
        assert 0 < shaft.alpha <= MAX_SHAFT_ALPHA
        assert shaft.lean in (-1, 1)
        assert len(shaft.polygon) == len(shaft.core_polygon) == 4
        # Beam falls downward into the room from its source.
        assert max(y for _, y in shaft.polygon) > shaft.source[1] + 1
        for mote in shaft.motes:
            assert 0 < mote.alpha <= MAX_MOTE_ALPHA
            assert mote.radius in (1, 2)
            tile = (int(mote.x), int(mote.y))
            assert tile in visible and grid[tile[1]][tile[0]] == 0
    # Unseen sources cast nothing.
    unseen = visible - {(4, 2), (8, 2)}
    sources = {
        s.source
        for s in resolve_light_shafts(torches, grates, grid, unseen, 0)
    }
    assert (4, 2) not in sources and (8, 2) not in sources


def test_intensity_zero_removes_and_fifty_dims():
    grid, visible = _room()
    torches, grates = [(6, 2)], [(14, 2)]
    assert resolve_light_shafts(
        torches, grates, grid, visible, 5_000, intensity=0
    ) == ()
    full = resolve_light_shafts(torches, grates, grid, visible, 5_000)
    half = resolve_light_shafts(
        torches, grates, grid, visible, 5_000, intensity=50
    )
    assert len(full) == len(half) == 2
    for bright, dim in zip(full, half, strict=True):
        assert 0 < dim.alpha < bright.alpha
        assert dim.polygon == bright.polygon  # geometry unchanged


def test_reduced_motion_steady_full_motion_breathes():
    grid, visible = _room()
    torches = [(6, 2), (14, 2)]
    steady = [
        resolve_light_shafts(
            torches, [], grid, visible, now, reduced_motion=True
        )
        for now in (0, 3_700, 41_000)
    ]
    assert steady[0] == steady[1] == steady[2]
    assert steady[0]  # beam remains, it just stops shimmering
    alphas = {
        resolve_light_shafts(torches, [], grid, visible, now)[0].alpha
        for now in range(0, 20_000, 500)
    }
    assert len(alphas) > 1  # gentle flicker at full motion
    assert max(alphas) <= MAX_SHAFT_ALPHA


def test_beam_clips_at_walls_and_edge_of_sight():
    grid, visible = _room()
    # Wall band two rows below the source stops the beam short.
    grid[5] = [1] * len(grid[5])
    (shaft,) = resolve_light_shafts([(6, 2)], [], grid, visible, 0)
    assert shaft.length < 3.4
    assert max(y for _, y in shaft.polygon) < 5.6
    # Sight ending below the source clips the same way, and a
    # source with almost no visible floor below casts nothing.
    grid, visible = _room()
    shallow = {(x, y) for (x, y) in visible if y <= 4}
    (clipped,) = resolve_light_shafts([(6, 2)], [], grid, shallow, 0)
    assert clipped.length < 3.4
    blind = {(x, y) for (x, y) in visible if y <= 2}
    assert resolve_light_shafts([(6, 2)], [], grid, blind, 0) == ()


def test_grate_shaft_steeper_and_longer_than_torch():
    grid, visible = _room(height=20)
    (torch,) = resolve_light_shafts([(6, 2)], [], grid, visible, 0)
    (grate,) = resolve_light_shafts([], [(6, 2)], grid, visible, 0)
    assert grate.length > torch.length

    def slope(shaft):
        xs = [x for x, _ in shaft.polygon]
        ys = [y for _, y in shaft.polygon]
        return (max(xs) - min(xs)) / (max(ys) - min(ys))

    assert slope(grate) < slope(torch)


def test_shaft_count_capped_torches_first():
    grid, visible = _room(width=60)
    torches = [(x, 2) for x in range(2, 60, 4)]
    grates = [(x, 2) for x in range(4, 60, 4)]
    shafts = resolve_light_shafts(torches, grates, grid, visible, 0)
    assert len(shafts) == MAX_SHAFTS
    assert all(s.kind == "torch" for s in shafts)


def test_renderer_sprites_only_and_high_contrast_neutral():
    grid, visible = _room()
    shafts = resolve_light_shafts([(6, 2)], [(14, 2)], grid, visible, 0)
    assert shafts
    for mode, palette, changes in (
        ("sprites", "default", True),
        ("sprites", "colorblind", True),
        ("sprites", "high_contrast", False),
        ("shapes", "default", False),
    ):
        surface = pygame.Surface((576, 384))
        surface.fill((10, 10, 10))
        # Shafts only here: the grate itself still draws in
        # high-contrast (like a torch), only its beam is suppressed.
        draw_light_shafts(
            surface, shafts, tile=24, mode=mode, palette=palette
        )
        changed = pygame.image.tobytes(surface, "RGB") != bytes(
            [10, 10, 10]
        ) * (576 * 384)
        assert changed == changes, (mode, palette)
    for mode, changes in (("sprites", True), ("shapes", False)):
        surface = pygame.Surface((576, 384))
        surface.fill((10, 10, 10))
        draw_grate(surface, (14, 2), tile=24, mode=mode)
        changed = pygame.image.tobytes(surface, "RGB") != bytes(
            [10, 10, 10]
        ) * (576 * 384)
        assert changed == changes, mode


def test_beam_colors_pale_and_distinct_per_palette():
    for palette in ("default", "colorblind", "high_contrast", "junk"):
        torch, grate = beam_colors(palette)
        assert torch != grate
        # Pale tints: every channel high enough that the capped
        # additive beam lifts luminance more than it shifts hue.
        assert min(torch) >= 100 and min(grate) >= 100


def _render(game, mode="sprites", now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, now_ms=now_ms)
    return surface


def test_frame_shafts_follow_intensity_and_shapes_unaffected():
    game = Game(seed=1234)  # two visible wall torches on floor 1
    game.effects_intensity = 100
    lit_frame = _render(game)
    game.effects_intensity = 0
    dark_frame = _render(game)
    assert pygame.image.tobytes(lit_frame, "RGB") != pygame.image.tobytes(
        dark_frame, "RGB"
    )
    # Shapes fallback: no beams, no grates, glyphs untouched.
    # Since 0.29.0 the hero cloak ribbon also follows intensity
    # in shapes mode, so the only differing pixels may sit in
    # the cloak's drape around the hero tile.
    game.effects_intensity = 100
    shapes_full = _render(game, mode="shapes")
    game.effects_intensity = 0
    shapes_zero = _render(game, mode="shapes")
    hx, hy = game.player.position
    for y in range(shapes_full.get_height()):
        for x in range(shapes_full.get_width()):
            if shapes_full.get_at((x, y)) != shapes_zero.get_at((x, y)):
                assert abs(x // 24 - hx) <= 2 and abs(y // 24 - hy) <= 2, (x, y)


def test_rendering_never_mutates_gameplay_state():
    game = Game(seed=99)  # visible torch + grate on floor 1
    before = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
    )
    _render(game)
    _render(game, now_ms=25_000)
    game.reduced_motion = True
    _render(game, now_ms=30_000)
    after = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
    )
    assert before == after
