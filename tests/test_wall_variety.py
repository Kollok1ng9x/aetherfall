"""Headless tests for wall-face variety (core/wall_variety.py).

Cracks, vines, pennants, and sconces on explored wall front
faces, mixed by biome and weathering with depth. Presentation
only: no RNG stream, no save field, never on an unexplored or
claimed face, shapes/high-contrast frames stay clean, memory
dressing stays dimmed, and layout/spawns never shift.
"""

from __future__ import annotations

import os
from collections import Counter

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.map_gen import FLOOR, WALL, generate_dungeon
from aetherfall.core.wall_variety import (
    KIND_CRACK,
    KIND_VINES,
    MAX_DRESSING_PER_FLOOR,
    MAX_WALL_STRENGTH,
    WALL_KINDS,
    kind_weights,
    resolve_wall_dressing,
    wall_colors,
    wall_density,
)
from aetherfall.main import Game, draw
from aetherfall.wall_variety_render import draw_wall_dressing

BIOMES = (
    "stone_crypt", "mossy_depths", "ember_halls",
    "frost_vault", "aether_deep",
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _stripes(width=44, height=28):
    """Alternating wall/floor rows: every wall row is front faces."""
    return [
        [WALL if y % 2 == 0 else FLOOR for _x in range(width)]
        for y in range(height)
    ]


def _all_tiles(grid):
    return {(x, y) for y, row in enumerate(grid) for x in range(len(row))}


def _resolve(grid=None, explored=None, visible=None, **overrides):
    grid = _stripes() if grid is None else grid
    explored = _all_tiles(grid) if explored is None else explored
    visible = explored if visible is None else visible
    args = {"seed": 1234, "biome_key": "stone_crypt", "depth": 1}
    args.update(overrides)
    return resolve_wall_dressing(grid, explored, visible, **args)


def test_deterministic_capped_spaced_and_strength_bounded():
    first = _resolve()
    assert first == _resolve()
    assert 0 < len(first) <= MAX_DRESSING_PER_FLOOR
    positions = [item.position for item in first]
    assert len(set(positions)) == len(positions)
    # One-tile gap: no two dressed faces touch, even diagonally.
    for index, (x, y) in enumerate(positions):
        for other_x, other_y in positions[index + 1:]:
            assert max(abs(x - other_x), abs(y - other_y)) >= 2
    for item in first:
        assert item.kind in WALL_KINDS
        assert 0 <= item.variant <= 3
        assert 0.0 < item.strength <= MAX_WALL_STRENGTH
        assert item.visible
    # Board order, so frames and caps are stable.
    assert positions == sorted(positions, key=lambda p: (p[1], p[0]))


def test_only_explored_front_faces_resolve():
    grid = _stripes()
    # Nothing explored: nothing dresses, however dense.
    assert _resolve(grid, explored=set(), visible=set()) == ()
    # Wall explored but floor below unknown: no front face.
    walls_only = {(x, y) for y in range(0, 28, 2) for x in range(44)}
    assert _resolve(grid, explored=walls_only, visible=walls_only) == ()
    # Floor explored but wall unknown: also bare.
    floors_only = {(x, y) for y in range(1, 28, 2) for x in range(44)}
    assert _resolve(grid, explored=floors_only, visible=floors_only) == ()
    # Every resolved face is a wall over explored floor.
    explored = _all_tiles(grid)
    for item in _resolve(grid, explored=explored):
        x, y = item.position
        assert grid[y][x] == WALL and grid[y + 1][x] == FLOOR
    # Memory faces resolve but report not visible (dimmed draw).
    memory = _resolve(grid, explored=explored, visible=set())
    assert memory and not any(item.visible for item in memory)
    assert [item.position for item in memory] == [
        item.position for item in _resolve(grid, explored=explored)
    ]


def test_excluded_faces_and_floors_below_stay_bare():
    grid = _stripes()
    baseline = _resolve(grid)
    assert baseline
    victim = baseline[0].position
    # Excluding the wall itself (torch/grate/banner claim)...
    without = _resolve(grid, excluded=frozenset({victim}))
    assert victim not in {item.position for item in without}
    # ...and excluding the floor below it (stairs/shrine claim).
    below = (victim[0], victim[1] + 1)
    without_below = _resolve(grid, excluded=frozenset({below}))
    assert victim not in {item.position for item in without_below}
    # Excluding everything leaves the walls plain.
    assert _resolve(grid, excluded=frozenset(_all_tiles(grid))) == ()


def test_intensity_scales_strength_and_zero_removes():
    full = _resolve(intensity=100)
    half = _resolve(intensity=50)
    assert [item.position for item in half] == [
        item.position for item in full
    ]
    assert all(
        h.strength == pytest.approx(f.strength / 2, abs=0.001)
        for h, f in zip(half, full, strict=True)
    )
    assert _resolve(intensity=0) == ()
    # Junk intensity means the default, like other settings.
    assert _resolve(intensity="junk") == full


def test_density_and_wear_rise_with_depth_capped():
    densities = [wall_density(depth) for depth in (1, 2, 5, 10, 30, 200)]
    assert densities == sorted(densities)
    assert densities[0] < densities[-1] <= 0.38
    shallow = _resolve(depth=1)
    deep = _resolve(depth=30)
    assert all(item.wear == 0.0 for item in shallow)
    assert all(item.wear > 0.5 for item in deep)
    # Same seed/biome: deeper floors dress more faces in
    # aggregate (spacing can shuffle individual picks; a small
    # grid keeps the per-floor cap from saturating both).
    small = _stripes(width=20, height=10)
    shallow_total = sum(
        len(_resolve(small, seed=s, depth=1)) for s in range(30)
    )
    deep_total = sum(
        len(_resolve(small, seed=s, depth=30)) for s in range(30)
    )
    assert deep_total > shallow_total


def test_biome_mix_is_shape_led_and_distinct():
    counts = {}
    for biome in BIOMES:
        counter = Counter()
        for seed in range(30):
            counter.update(
                item.kind
                for item in _resolve(seed=seed, biome_key=biome, depth=6)
            )
        counts[biome] = counter
        assert counter, biome
    # The dry crypt grows no vines; the mossy depths are vine-led.
    assert counts["stone_crypt"][KIND_VINES] == 0
    assert counts["mossy_depths"].most_common(1)[0][0] == KIND_VINES
    # Ember cracks lead; frost pennants outnumber crypt pennants'
    # share; every biome shows at least three kinds.
    assert counts["ember_halls"].most_common(1)[0][0] == KIND_CRACK
    for biome in BIOMES:
        assert len(counts[biome]) >= 3, biome
    # Unknown biome falls back to the crypt mix, never crashes.
    assert kind_weights("junk") == kind_weights("stone_crypt")
    assert _resolve(biome_key="junk") == _resolve(biome_key="stone_crypt")
    # Seed changes the dressing.
    assert _resolve(seed=1) != _resolve(seed=2)


def test_colors_muted_distinct_and_colorblind_remapped():
    for kind in WALL_KINDS:
        for biome in BIOMES + ("junk",):
            primary, secondary = wall_colors(kind, biome)
            assert primary != secondary
            # Muted dressing: never a marker-bright color.
            assert max(primary) <= 110
        cb_primary, cb_secondary = wall_colors(kind, "stone_crypt",
                                               "colorblind")
        assert cb_primary != cb_secondary
    # Ember crack accent glows hotter than the crypt's stone lip.
    assert wall_colors(KIND_CRACK, "ember_halls")[1][0] > 200
    assert wall_colors(KIND_CRACK, "stone_crypt")[1][0] < 200
    # Unknown kind falls back to crack colors.
    assert wall_colors("junk", "stone_crypt") == wall_colors(
        KIND_CRACK, "stone_crypt"
    )


def _draw_overlay(mode="sprites", palette="default", biome="mossy_depths"):
    surface = pygame.Surface((44 * 24, 28 * 24))
    surface.fill((12, 12, 20))
    draw_wall_dressing(
        surface,
        _resolve(biome_key=biome, depth=6),
        tile=24,
        mode=mode,
        palette=palette,
        biome_key=biome,
    )
    return surface


def _changed(surface):
    return pygame.image.tobytes(surface, "RGB") != bytes(
        [12, 12, 20]
    ) * (44 * 24 * 28 * 24)


def test_renderer_draws_each_biome_and_respects_modes():
    for biome in BIOMES:
        assert _changed(_draw_overlay(biome=biome)), biome
    # Shapes and high-contrast stay pixel-identical.
    assert not _changed(_draw_overlay(mode="shapes"))
    assert not _changed(_draw_overlay(palette="high_contrast"))
    # Colorblind still draws (shape-led, remapped hues).
    assert _changed(_draw_overlay(palette="colorblind"))
    # Empty dressing is a no-op.
    surface = pygame.Surface((96, 96))
    surface.fill((12, 12, 20))
    draw_wall_dressing(
        surface, (), tile=24, mode="sprites", palette="default",
        biome_key="stone_crypt",
    )
    assert pygame.image.tobytes(surface, "RGB") == bytes(
        [12, 12, 20]
    ) * (96 * 96)


def test_renderer_stays_inside_front_face_band():
    # Dressing paints only within its tile's front-face band:
    # below the top-face lip, above the floor line, and clear
    # of the shaded side strip on the right.
    surface = _draw_overlay()
    dressing = _resolve(biome_key="mossy_depths", depth=6)
    dressed = {item.position for item in dressing}
    for x, y in dressed:
        for px in range(x * 24, x * 24 + 24):
            for py in (y * 24, y * 24 + 3, y * 24 + 23):
                assert surface.get_at((px, py))[:3] == (12, 12, 20)
        for py in range(y * 24, y * 24 + 24):
            assert surface.get_at((x * 24 + 22, py))[:3] == (12, 12, 20)


def test_real_dungeon_faces_are_front_faces():
    grid, _rooms = generate_dungeon(44, 28, seed=42)
    explored = _all_tiles(grid)
    dressing = resolve_wall_dressing(
        grid, explored, explored, seed=42,
        biome_key="mossy_depths", depth=4,
    )
    assert dressing
    for item in dressing:
        x, y = item.position
        assert grid[y][x] == WALL and grid[y + 1][x] == FLOOR


def _render(game, mode="sprites", palette=None, now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, palette=palette, now_ms=now_ms)
    return surface


def test_frame_dressing_follows_intensity():
    game = Game(seed=1234)
    # Reveal the floor so front faces exist to dress.
    game.explored = _all_tiles(game.grid)
    game.visible = set(game.explored)
    game.effects_intensity = 100
    full = _render(game)
    game.effects_intensity = 0
    none = _render(game)
    assert pygame.image.tobytes(full, "RGB") != pygame.image.tobytes(
        none, "RGB"
    )


def test_rendering_never_mutates_gameplay_state():
    game = Game(seed=99)
    before = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
    )
    _render(game)
    game.reduced_motion = True
    _render(game, now_ms=25_000)
    after = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
    )
    assert before == after
