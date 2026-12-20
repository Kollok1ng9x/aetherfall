"""Headless tests for wet-floor sheen and specular reflections.

Presentation only: pure math in ``core/wet_floor.py``, hash-placed
(no gameplay RNG stream, no save field), drawn above the floor
but below entities/telegraphs/markers and only on visible floor.
These tests pin determinism, biome/depth density, alpha caps,
intensity scaling, reduced-motion stillness, visible-only
clipping, shapes/high-contrast neutrality, and gameplay
invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.wet_floor import (
    MAX_PUDDLE_ALPHA,
    MAX_REFLECTIONS,
    MAX_STREAK_ALPHA,
    SEGMENTS_PER_STREAK,
    depth_factor,
    reflection_streaks,
    wet_strength,
    wet_tiles,
    wetness_profile,
)
from aetherfall.main import Game, draw
from aetherfall.wet_floor_render import draw_wet_floor, wet_colors


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _room(width=44, height=28):
    grid = [[0] * width for _ in range(height)]
    visible = {(x, y) for y in range(height) for x in range(width)}
    return grid, visible


def _wet(grid, visible, biome="mossy_depths", **kwargs):
    kwargs.setdefault("depth", 3)
    kwargs.setdefault("seed", 1234)
    return wet_tiles(grid, visible, biome_key=biome, **kwargs)


def test_profiles_density_order_and_unknown_fallback():
    densities = {
        key: wetness_profile(key).density
        for key in (
            "stone_crypt", "mossy_depths", "ember_halls",
            "frost_vault", "aether_deep",
        )
    }
    # Moss drips most, ember is driest, frost/aether between.
    assert densities["mossy_depths"] == max(densities.values())
    assert densities["ember_halls"] == min(densities.values())
    assert (
        densities["ember_halls"]
        < densities["stone_crypt"]
        < densities["aether_deep"]
        < densities["frost_vault"]
        < densities["mossy_depths"]
    )
    assert wetness_profile("junk") == wetness_profile("stone_crypt")
    for profile_density in densities.values():
        assert 0.0 < profile_density < 0.45


def test_depth_factor_grows_and_caps():
    assert depth_factor(1) == 1.0
    assert depth_factor(0) == 1.0  # clamped below
    assert depth_factor(6) > depth_factor(2) > depth_factor(1)
    assert depth_factor(50) == depth_factor(500) == 1.5


def test_wet_tiles_deterministic_capped_and_inset():
    grid, visible = _room()
    first = _wet(grid, visible)
    assert first == _wet(grid, visible)
    assert first  # mossy depth 3 is plainly damp
    assert [t.position for t in first] == sorted(
        t.position for t in first
    )
    assert {t.kind for t in first} == {"puddle", "sheen"}
    for damp in first:
        assert damp.position in visible
        assert grid[damp.position[1]][damp.position[0]] == 0
        assert 0 < damp.alpha <= MAX_PUDDLE_ALPHA
        assert 0.0 < damp.wetness <= 1.0
        # Inset inside its own 24px tile: never spills.
        assert 0 < damp.radius_x <= 0.46
        assert 0 < damp.radius_y <= 0.30
        assert 0.0 <= damp.phase <= 1.0
    # A different seed reshuffles the damp stone.
    assert _wet(grid, visible, seed=99) != first


def test_biome_and_depth_density_in_practice():
    grid, visible = _room()
    counts = {
        biome: len(_wet(grid, visible, biome=biome, depth=1))
        for biome in (
            "stone_crypt", "mossy_depths", "ember_halls",
            "frost_vault", "aether_deep",
        )
    }
    assert counts["ember_halls"] < counts["stone_crypt"]
    assert counts["stone_crypt"] < counts["mossy_depths"]
    assert counts["frost_vault"] > counts["stone_crypt"]
    shallow = len(_wet(grid, visible, biome="stone_crypt", depth=1))
    deep = len(_wet(grid, visible, biome="stone_crypt", depth=11))
    assert deep > shallow


def test_visible_only_excluded_and_walls_stay_dry():
    grid, visible = _room()
    grid[5] = [1] * len(grid[5])  # a wall row is never damp
    wet = _wet(grid, visible)
    assert all(damp.position[1] != 5 for damp in wet)
    excluded = {damp.position for damp in wet[:10]}
    kept = _wet(grid, visible, excluded=excluded)
    assert not {damp.position for damp in kept} & excluded
    # Unseen tiles resolve nothing, even if damp in full view.
    half = {(x, y) for (x, y) in visible if x < 10}
    assert all(
        damp.position in half for damp in _wet(grid, half)
    )
    assert _wet(grid, set()) == ()


def test_strength_and_intensity_scaling():
    assert wet_strength(100) == 1.0
    assert wet_strength(50) == 0.5
    assert wet_strength(0) == 0.0
    assert wet_strength("junk") == 1.0  # corrupt-means-default
    assert wet_strength(100, reduced_motion=True) == 1.0
    grid, visible = _room()
    assert _wet(grid, visible, intensity=0) == ()
    full = _wet(grid, visible, now_ms=5_000)
    half = _wet(grid, visible, now_ms=5_000, intensity=50)
    assert [t.position for t in full] == [t.position for t in half]
    for bright, dim in zip(full, half, strict=True):
        assert 0 < dim.alpha <= bright.alpha
        assert dim.radius_x == bright.radius_x  # geometry unchanged
    assert any(
        dim.alpha < bright.alpha
        for bright, dim in zip(full, half, strict=True)
    )


def test_reduced_motion_steady_full_motion_shimmers():
    grid, visible = _room()
    steady = [
        _wet(grid, visible, now_ms=now, reduced_motion=True)
        for now in (0, 3_700, 41_000)
    ]
    assert steady[0] == steady[1] == steady[2]
    assert steady[0]  # damp stone remains, it just stops shimmering
    alphas = {
        _wet(grid, visible, now_ms=now)[0].alpha
        for now in range(0, 20_000, 500)
    }
    assert len(alphas) > 1
    assert max(alphas) <= MAX_PUDDLE_ALPHA


def _sources_on_wet(wet):
    hero_tile = wet[0].position
    enemy_tile = wet[len(wet) // 2].position
    torch_tile = wet[-1].position
    return [
        ("hero", hero_tile, (240, 220, 120)),
        ("enemy", enemy_tile, (200, 80, 80)),
        # Torch hangs two rows above its wet tile (on a wall).
        ("torch", (torch_tile[0], torch_tile[1] - 2), (255, 210, 140)),
    ]


def test_reflections_deterministic_capped_on_wet_visible_only():
    grid, visible = _room()
    wet = _wet(grid, visible)
    sources = _sources_on_wet(wet)
    streaks = reflection_streaks(sources, wet, grid, visible, 10_000)
    assert streaks == reflection_streaks(
        sources, wet, grid, visible, 10_000
    )
    assert {s.kind for s in streaks} == {"hero", "enemy", "torch"}
    wet_positions = {damp.position for damp in wet}
    for streak in streaks:
        assert streak.tile in wet_positions
        assert streak.tile in visible
        assert grid[streak.tile[1]][streak.tile[0]] == 0
        # At or below the source, within reach.
        assert 0 <= streak.tile[1] - streak.source[1] <= 3
        assert abs(streak.tile[0] - streak.source[0]) <= 1
        assert 0 < streak.alpha <= MAX_STREAK_ALPHA
        assert 0 < len(streak.segments) <= SEGMENTS_PER_STREAK
        for segment in streak.segments:
            assert 0 < segment.alpha <= MAX_STREAK_ALPHA
            assert 0 < segment.half_width <= 0.42
    # Hero streaks resolve first.
    assert streaks[0].kind == "hero"
    # Unseen sources and dry floors cast nothing.
    unseen = visible - {position for _, position, _ in sources}
    assert reflection_streaks(sources, wet, grid, unseen, 0) == ()
    assert reflection_streaks(sources, (), grid, visible, 0) == ()
    assert reflection_streaks(
        sources, wet, grid, visible, 0, intensity=0
    ) == ()


def test_reflection_falloff_and_count_cap():
    grid, visible = _room()
    wet = _wet(grid, visible)
    # Many enemies standing on damp stone: capped, hero first.
    sources = [("hero", wet[0].position, (240, 220, 120))] + [
        ("enemy", damp.position, (200, 80, 80)) for damp in wet
    ]
    streaks = reflection_streaks(sources, wet, grid, visible, 0)
    assert len(streaks) == MAX_REFLECTIONS
    assert streaks[0].kind == "hero"
    # Own-tile reflection outshines the tile below it.
    tile = wet[0].position
    own = reflection_streaks(
        [("hero", tile, (240, 220, 120))], wet, grid, visible, 0,
        reduced_motion=True,
    )
    assert own and own[0].tile == tile
    half = reflection_streaks(
        [("hero", tile, (240, 220, 120))], wet, grid, visible, 0,
        intensity=50, reduced_motion=True,
    )
    assert half and half[0].alpha < own[0].alpha


def test_reflection_reduced_motion_steady():
    grid, visible = _room()
    wet = _wet(grid, visible, reduced_motion=True)
    sources = _sources_on_wet(wet)
    steady = [
        reflection_streaks(
            sources, wet, grid, visible, now, reduced_motion=True
        )
        for now in (0, 3_700, 41_000)
    ]
    assert steady[0] == steady[1] == steady[2]
    assert steady[0]


def test_renderer_sprites_only_and_high_contrast_neutral():
    grid, visible = _room()
    wet = _wet(grid, visible)
    streaks = reflection_streaks(
        _sources_on_wet(wet), wet, grid, visible, 0
    )
    assert wet and streaks
    for mode, palette, changes in (
        ("sprites", "default", True),
        ("sprites", "colorblind", True),
        ("sprites", "high_contrast", False),
        ("shapes", "default", False),
    ):
        surface = pygame.Surface((44 * 24, 28 * 24))
        surface.fill((10, 10, 10))
        draw_wet_floor(
            surface, wet, streaks, tile=24, mode=mode, palette=palette
        )
        changed = pygame.image.tobytes(surface, "RGB") != bytes(
            [10, 10, 10]
        ) * (44 * 24 * 28 * 24)
        assert changed == changes, (mode, palette)
    # Empty layer draws nothing even in sprites mode.
    surface = pygame.Surface((96, 96))
    surface.fill((10, 10, 10))
    draw_wet_floor(
        surface, (), (), tile=24, mode="sprites", palette="default"
    )
    assert pygame.image.tobytes(surface, "RGB") == bytes(
        [10, 10, 10]
    ) * (96 * 96)


def test_wet_colors_pale_highlight_dark_body_per_palette():
    for palette in ("default", "colorblind", "high_contrast", "junk"):
        body, highlight = wet_colors(palette)
        assert body != highlight
        # Luminance-led: highlight plainly brighter than the body
        # in every channel, so no hue cue is required.
        assert all(h > b + 80 for h, b in zip(highlight, body, strict=True))


def _render(game, mode="sprites", now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, now_ms=now_ms)
    return surface


def test_frame_wet_layer_follows_intensity_and_shapes_unaffected():
    game = Game(seed=1234)
    game.effects_intensity = 100
    damp_frame = _render(game)
    game.effects_intensity = 0
    dry_frame = _render(game)
    assert pygame.image.tobytes(damp_frame, "RGB") != pygame.image.tobytes(
        dry_frame, "RGB"
    )
    # Shapes/high-contrast neutrality is pinned at the renderer
    # level above (other intensity-scaled effects legitimately
    # differ between frames in shapes mode).


def test_rendering_never_mutates_gameplay_state():
    game = Game(seed=99)
    before = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
        game.level,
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
        game.level,
    )
    assert before == after
