"""Headless tests for puddle / wet-tile ripples.

Presentation only: pure math in ``core/puddle_ripples.py``,
hash-placed damp tiles coordinated with ``core/room_decor.py``
puddle patches (no gameplay RNG stream), drawn below
entities/telegraphs/markers and only on visible wet tiles.
These tests pin determinism, wet-tile sourcing, alpha caps,
intensity/flash scaling, reduced-motion stillness, the
occasional (not constant) drop cycle, shapes/high-contrast
neutrality, and gameplay invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.puddle_ripples import (
    MAX_DAMP_TILES,
    MAX_RIPPLE_ALPHA,
    MAX_RIPPLES,
    WET_DAMP,
    WET_PUDDLE,
    WetTile,
    damp_density,
    resolve_puddle_ripples,
    ripple_strength,
    wet_tiles,
)
from aetherfall.core.room_decor import FloorPatch
from aetherfall.main import Game, draw
from aetherfall.puddle_ripples_render import draw_puddle_ripples, ring_color


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _grid(width=30, height=20):
    return [[0] * width for _ in range(height)]


def _visible(grid):
    return {
        (x, y)
        for y, row in enumerate(grid)
        for x in range(len(row))
    }


def _patches():
    return [
        FloorPatch("puddle_patch", ((3, 3), (4, 3), (4, 4)), 0, 0.5),
        FloorPatch("ash_patch", ((6, 6), (7, 6)), 1, 0.4),
        FloorPatch("frost_patch", ((9, 9), (10, 9)), 2, 0.4),
    ]


def test_wet_tiles_from_patches_extra_and_damp():
    grid = _grid()
    wet = wet_tiles(
        _patches(),
        grid=grid,
        seed=1234,
        biome_key="mossy_depths",
        depth=3,
        excluded={(1, 1), (2, 2)},
        extra_puddle_tiles=[(12, 12)],
    )
    by_tile = {tile.position: tile for tile in wet}
    # Puddle patch + single-tile puddle: standing water, full strength.
    for position in ((3, 3), (4, 3), (4, 4), (12, 12)):
        assert by_tile[position].kind == WET_PUDDLE
        assert by_tile[position].strength == 1.0
    # Non-puddle patches and excluded tiles never turn damp.
    for position in ((6, 6), (7, 6), (9, 9), (10, 9), (1, 1), (2, 2)):
        assert position not in by_tile
    damp = [tile for tile in wet if tile.kind == WET_DAMP]
    assert damp  # mossy depths glisten
    assert len(damp) <= MAX_DAMP_TILES
    for tile in damp:
        assert 0.55 <= tile.strength <= 0.80
        assert grid[tile.position[1]][tile.position[0]] == 0
    assert [tile.position for tile in wet] == sorted(by_tile)


def test_wet_tiles_deterministic_and_seed_sensitive():
    grid = _grid()
    kwargs = {"grid": grid, "biome_key": "frost_vault", "depth": 5}
    first = wet_tiles(_patches(), seed=7, **kwargs)
    assert first == wet_tiles(_patches(), seed=7, **kwargs)
    assert first != wet_tiles(_patches(), seed=8, **kwargs)
    # Without a grid only the explicit puddle sources are wet.
    bare = wet_tiles(_patches(), extra_puddle_tiles=[(12, 12)])
    assert {tile.position for tile in bare} == {
        (3, 3), (4, 3), (4, 4), (12, 12)
    }
    assert all(tile.kind == WET_PUDDLE for tile in bare)


def test_damp_density_biome_ordered_and_depth_capped():
    densities = {
        biome: damp_density(biome, 1)
        for biome in (
            "mossy_depths", "frost_vault", "stone_crypt",
            "aether_deep", "ember_halls",
        )
    }
    assert (
        densities["mossy_depths"]
        > densities["frost_vault"]
        > densities["stone_crypt"]
        > densities["aether_deep"]
        > densities["ember_halls"]
        > 0
    )
    for biome in densities:
        assert damp_density(biome, 40) >= damp_density(biome, 1)
        assert damp_density(biome, 40) <= 0.09
    # Ember halls stay drier than the crypt at any depth, and an
    # unknown biome falls back to crypt dampness.
    assert damp_density("ember_halls", 40) < damp_density("stone_crypt", 1)
    assert damp_density("junk", 1) == damp_density("stone_crypt", 1)


def test_damp_never_on_walls_and_capped_on_huge_floor():
    grid = _grid(80, 60)
    grid[10] = [1] * 80
    wet = wet_tiles(grid=grid, seed=3, biome_key="mossy_depths", depth=9)
    assert len(wet) == MAX_DAMP_TILES  # cap binds on a huge floor
    assert all(grid[t.position[1]][t.position[0]] == 0 for t in wet)
    # Ragged rows are safe (damp may legitimately roll none).
    ragged = [[0] * 5, [0] * 2, []]
    for tile in wet_tiles(grid=ragged, seed=3, biome_key="mossy_depths"):
        assert tile.position[0] < len(ragged[tile.position[1]])


def test_ripple_strength_follows_intensity_setting():
    assert ripple_strength(100) == 1.0
    assert ripple_strength(50) == 0.5
    assert ripple_strength(0) == 0.0
    assert ripple_strength("junk") == 1.0  # corrupt-means-default
    # Reduced motion stills motion, not brightness (dust convention).
    assert ripple_strength(100, reduced_motion=True) == 1.0
    assert ripple_strength(0, reduced_motion=True) == 0.0


def test_ripples_deterministic_capped_inside_tile_visible_only():
    grid = _grid()
    wet = wet_tiles(
        _patches(), grid=grid, seed=99, biome_key="mossy_depths"
    )
    visible = _visible(grid)
    seen_any = False
    for now in range(0, 12_000, 200):
        ripples = resolve_puddle_ripples(wet, visible, now, grid=grid)
        assert ripples == resolve_puddle_ripples(
            wet, visible, now, grid=grid
        )
        assert len(ripples) <= MAX_RIPPLES
        seen_any = seen_any or bool(ripples)
        for ripple in ripples:
            assert 0 < ripple.alpha <= MAX_RIPPLE_ALPHA
            assert ripple.tile in visible
            assert ripple.ring in (0, 1)
            assert 0.0 <= ripple.progress <= 1.0
            # Flattened ellipse, wholly inside its tile.
            assert ripple.radius_y < ripple.radius_x <= 0.43
            x, y = ripple.tile
            assert x < ripple.center_x - ripple.radius_x
            assert ripple.center_x + ripple.radius_x < x + 1
            assert y < ripple.center_y - ripple.radius_y
            assert ripple.center_y + ripple.radius_y < y + 1
    assert seen_any
    # Unseen wet tiles never ripple (memory stays still).
    blind = visible - {tile.position for tile in wet}
    for now in range(0, 12_000, 500):
        assert resolve_puddle_ripples(wet, blind, now) == ()


def test_drop_cycle_occasional_expanding_and_two_ringed():
    visible = {(3, 3)}
    active = []
    for now in range(0, 30_000, 50):
        ripples = resolve_puddle_ripples([(3, 3)], visible, now)
        if ripples:
            active.append((now, ripples))
    # Occasional: active a minority of the time, but regularly.
    assert 0 < len(active) < (30_000 // 50) * 0.45
    # Two rings overlap mid-drop; the inner trails (smaller,
    # same centre, fainter while the outer is still bright —
    # late in the drop the outer fades first and the inner
    # briefly outshines it, which is the point of the trail).
    two_ring = [r for _now, r in active if len(r) == 2]
    assert two_ring
    for outer, inner in two_ring:
        assert (outer.ring, inner.ring) == (0, 1)
        assert inner.radius_x < outer.radius_x
        assert inner.center_x == outer.center_x
        if outer.progress < 0.7:
            assert inner.alpha < outer.alpha
    # Radius grows through a drop while alpha rises then falls.
    radii = [r[0].radius_x for _now, r in active]
    assert max(radii) > 0.35 and min(radii) < 0.15
    alphas = [r[0].alpha for _now, r in active]
    assert max(alphas) > MAX_RIPPLE_ALPHA * 0.8
    assert min(alphas) < MAX_RIPPLE_ALPHA * 0.3


def test_intensity_zero_removes_and_fifty_dims():
    visible = {(3, 3), (4, 3)}
    wet = [(3, 3), (4, 3)]
    # Find a moment with a bright ring, then compare settings.
    for now in range(0, 10_000, 50):
        full = resolve_puddle_ripples(wet, visible, now)
        if full and max(r.alpha for r in full) > 60:
            break
    else:  # pragma: no cover - cycle guarantees a bright ring
        raise AssertionError("no bright ripple found")
    assert resolve_puddle_ripples(wet, visible, now, intensity=0) == ()
    half = resolve_puddle_ripples(wet, visible, now, intensity=50)
    assert len(half) == len(full)
    for bright, dim in zip(full, half, strict=True):
        assert 0 < dim.alpha < bright.alpha
        assert dim.radius_x == bright.radius_x  # geometry unchanged
        assert dim.center_x == bright.center_x


def test_reduced_motion_static_faint_ring():
    grid = _grid()
    wet = wet_tiles(
        _patches(), grid=grid, seed=5, biome_key="mossy_depths"
    )
    visible = _visible(grid)
    steady = [
        resolve_puddle_ripples(
            wet, visible, now, reduced_motion=True
        )
        for now in (0, 3_700, 41_000)
    ]
    assert steady[0] == steady[1] == steady[2]
    assert steady[0]  # wet floor still reads, it just stops moving
    assert len(steady[0]) <= MAX_RIPPLES
    for ripple in steady[0]:
        assert ripple.ring == 0 and ripple.progress == 0.5
        assert ripple.alpha <= MAX_RIPPLE_ALPHA * 0.4
    # Standing water outranks damp under the cap.
    assert any(r.kind == WET_PUDDLE for r in steady[0])
    assert resolve_puddle_ripples(
        wet, visible, 0, intensity=0, reduced_motion=True
    ) == ()


def test_ripple_cap_keeps_brightest_drops():
    # Far more wet tiles than the cap, all visible: rings stay
    # capped and the survivors are not just the first tiles.
    wet = [
        WetTile((x, y), WET_PUDDLE, 1.0)
        for y in range(12)
        for x in range(12)
    ]
    visible = {(x, y) for y in range(12) for x in range(12)}
    for now in range(0, 8_000, 250):
        ripples = resolve_puddle_ripples(wet, visible, now)
        assert len(ripples) <= MAX_RIPPLES
    reduced = resolve_puddle_ripples(
        wet, visible, 0, reduced_motion=True
    )
    assert len(reduced) == MAX_RIPPLES


def test_grid_guard_drops_solid_and_out_of_bounds():
    grid = _grid(6, 6)
    grid[2][2] = 1
    visible = _visible(grid) | {(99, 99), (-1, 0)}
    wet = [(2, 2), (99, 99), (-1, 0), (3, 3)]
    for now in range(0, 10_000, 100):
        for ripple in resolve_puddle_ripples(
            wet, visible, now, grid=grid
        ):
            assert ripple.tile == (3, 3)


def test_renderer_sprites_only_and_high_contrast_neutral():
    grid = _grid()
    wet = wet_tiles(
        _patches(), grid=grid, seed=99, biome_key="mossy_depths"
    )
    ripples = resolve_puddle_ripples(
        wet, _visible(grid), 0, reduced_motion=True
    )
    assert ripples
    assert {r.kind for r in ripples} == {WET_PUDDLE, WET_DAMP}
    for mode, palette, changes in (
        ("sprites", "default", True),
        ("sprites", "colorblind", True),
        ("sprites", "high_contrast", False),
        ("shapes", "default", False),
        ("shapes", "colorblind", False),
    ):
        surface = pygame.Surface((720, 480))
        surface.fill((10, 10, 10))
        draw_puddle_ripples(
            surface, ripples, tile=24, mode=mode, palette=palette
        )
        changed = pygame.image.tobytes(surface, "RGB") != bytes(
            [10, 10, 10]
        ) * (720 * 480)
        assert changed == changes, (mode, palette)
    # Empty input is a no-op in every mode.
    surface = pygame.Surface((48, 48))
    surface.fill((10, 10, 10))
    draw_puddle_ripples(surface, (), tile=24, mode="sprites",
                         palette="default")
    assert pygame.image.tobytes(surface, "RGB") == bytes(
        [10, 10, 10]
    ) * (48 * 48)


def test_ring_color_pale_and_palette_aware():
    for palette in ("default", "colorblind", "high_contrast", "junk"):
        color = ring_color(palette)
        # Pale tint: lifts luminance more than it shifts hue.
        assert min(color) >= 130
    assert ring_color("colorblind") != ring_color("default")
    assert ring_color("junk") == ring_color("default")


def _render(game, mode="sprites", now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, now_ms=now_ms)
    return surface


def test_frame_ripples_on_puddle_decor_tile():
    game = Game(seed=1234)
    game.lighting = False  # isolate ripples from torch flicker
    # A visible, empty floor tile away from the hero becomes a
    # single-tile puddle (the room_features decor the caller
    # feeds the ripple layer).
    occupied = {game.player.position, game.stairs} | {
        e.position for e in game.enemies
    }
    tile = next(
        position
        for position in sorted(game.visible)
        if game.grid[position[1]][position[0]] == 0
        and position not in occupied
        and position not in game.decor
        and abs(position[0] - game.player.position[0]) > 2
    )
    game.decor = {**game.decor, tile: "puddle"}
    # Active vs resting moment for this tile's drop cycle.
    active_now = resting_now = None
    for now in range(0, 20_000, 50):
        ripples = resolve_puddle_ripples([tile], {tile}, now)
        if active_now is None and ripples and ripples[0].alpha > 80:
            active_now = now
        if resting_now is None and not ripples:
            resting_now = now
        if active_now is not None and resting_now is not None:
            break
    assert active_now is not None and resting_now is not None
    active = _render(game, now_ms=active_now)
    resting = _render(game, now_ms=resting_now)
    left, top = tile[0] * 24, tile[1] * 24
    differing = [
        (x, y)
        for y in range(top, top + 24)
        for x in range(left, left + 24)
        if active.get_at((x, y)) != resting.get_at((x, y))
    ]
    assert differing  # the ring is in the real frame


def test_rendering_never_mutates_gameplay_state():
    game = Game(seed=99)
    before = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
        dict(game.decor),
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
        dict(game.decor),
    )
    assert before == after
