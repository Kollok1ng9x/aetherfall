"""Headless tests for parallax background silhouettes.

Presentation only: pure math in ``core/parallax.py``, hash-placed
(no gameplay RNG stream, grid never consulted), clipped by the
renderer to unexplored darkness. These tests pin determinism,
alpha/count caps, intensity scaling, offset direction/caps,
reduced-motion stillness, explored-tile clipping,
shapes/high-contrast neutrality, and gameplay invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.parallax import (
    MAX_PARALLAX_ALPHA,
    MAX_SILHOUETTES,
    parallax_offset,
    parallax_strength,
    resolve_parallax,
)
from aetherfall.main import Game, draw
from aetherfall.parallax_render import draw_parallax, silhouette_colors

W, H = 44, 28


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _resolve(**overrides):
    args = {"seed": 1234, "biome_key": "stone_crypt"}
    args.update(overrides)
    hero_x = args.pop("hero_x", W / 2)
    hero_y = args.pop("hero_y", H / 2)
    return resolve_parallax(W, H, hero_x, hero_y, **args)


def test_strength_follows_intensity_setting():
    assert parallax_strength(100) == 1.0
    assert parallax_strength(50) == 0.5
    assert parallax_strength(0) == 0.0
    assert parallax_strength("junk") == 1.0  # corrupt-means-default
    assert _resolve(intensity=0) == ()


def test_deterministic_capped_and_layered():
    first = _resolve()
    assert first == _resolve()
    assert 0 < len(first) <= MAX_SILHOUETTES
    assert {s.layer for s in first} == {"far", "near"}
    # Far layer resolves (and draws) before near.
    layers = [s.layer for s in first]
    assert layers == sorted(layers, key=lambda layer: layer != "far")
    for silhouette in first:
        assert 0 < silhouette.alpha <= MAX_PARALLAX_ALPHA
        assert silhouette.polygons
        assert silhouette.width > 0 and silhouette.height > 0
    # Near shapes are stronger than far shapes.
    far = max(s.alpha for s in first if s.layer == "far")
    near = max(s.alpha for s in first if s.layer == "near")
    assert near > far
    # Intensity 50 roughly halves alpha, same shapes.
    half = _resolve(intensity=50)
    assert [s.kind for s in half] == [s.kind for s in first]
    assert all(
        h.alpha <= f.alpha for h, f in zip(half, first, strict=True)
    )


def test_seed_and_biome_change_the_backdrop():
    assert _resolve(seed=1) != _resolve(seed=2)
    kinds = {
        biome: {s.kind for s in _resolve(seed=7, biome_key=biome)}
        for biome in (
            "stone_crypt", "mossy_depths", "ember_halls",
            "frost_vault", "aether_deep",
        )
    }
    # Every biome resolves shapes; unknown keys fall back, never crash.
    assert all(kinds.values())
    assert _resolve(biome_key="junk") == _resolve(biome_key="stone_crypt")
    # Crystal/stalagmite kinds only appear in their biomes' sets.
    for seed in range(20):
        stone = {s.kind for s in _resolve(seed=seed)}
        assert stone <= {"arch", "pillar", "tower"}


def test_offset_moves_against_hero_and_is_capped():
    # Board centre: no shift. Hero right/below centre: backdrop
    # drifts left/up; hero left/above: the opposite.
    assert parallax_offset(W / 2, H / 2, W, H) == (0.0, 0.0)
    dx, dy = parallax_offset(W - 2, H - 2, W, H, "near")
    assert dx < 0 and dy < 0
    dx, dy = parallax_offset(2, 2, W, H, "near")
    assert dx > 0 and dy > 0
    # Near travels twice the far layer, both capped under a
    # fifth of a tile even for a hero far outside the board.
    far_dx, _ = parallax_offset(W - 2, H / 2, W, H, "far")
    near_dx, _ = parallax_offset(W - 2, H / 2, W, H, "near")
    assert near_dx == pytest.approx(2 * far_dx)
    for hero in ((-100, -100), (1000, 1000)):
        for layer in ("far", "near"):
            dx, dy = parallax_offset(*hero, W, H, layer)
            assert abs(dx) <= 0.18 and abs(dy) <= 0.18
    # Vertical travel is gentler than horizontal for equal
    # displacement from centre.
    dx, _ = parallax_offset(W / 2 + 10, H / 2, W, H, "near")
    _, dy = parallax_offset(W / 2, H / 2 + 10, W, H, "near")
    assert abs(dy) < abs(dx)


def test_reduced_motion_is_static():
    for hero in ((0, 0), (W / 2, H / 2), (W, H), (3.5, 20.25)):
        assert parallax_offset(
            *hero, W, H, "near", reduced_motion=True
        ) == (0.0, 0.0)
    # Whole backdrop is hero-position independent when reduced.
    assert _resolve(hero_x=2, hero_y=2, reduced_motion=True) == _resolve(
        hero_x=W - 2, hero_y=H - 2, reduced_motion=True
    )
    # ...but still present (static, not removed).
    assert _resolve(reduced_motion=True)


def test_hero_movement_shifts_polygons_subtly():
    centre = _resolve()
    right = _resolve(hero_x=W - 2)
    assert len(centre) == len(right)
    for a, b in zip(centre, right, strict=True):
        shift = b.polygons[0][0][0] - a.polygons[0][0][0]
        assert -0.18 <= shift < 0  # against the hero, capped


def _draw_overlay(mode="sprites", palette="default", explored=()):
    surface = pygame.Surface((W * 24, H * 24))
    surface.fill((12, 12, 20))
    draw_parallax(
        surface,
        _resolve(),
        tile=24,
        mode=mode,
        palette=palette,
        biome_key="stone_crypt",
        explored=set(explored),
        board_width=W,
        board_height=H,
    )
    return surface


def _changed(surface):
    return pygame.image.tobytes(surface, "RGB") != bytes(
        [12, 12, 20]
    ) * (W * 24 * H * 24)


def test_renderer_clips_to_unexplored_and_respects_modes():
    assert _changed(_draw_overlay())
    # Everything explored: backdrop fully clipped away.
    explored = {(x, y) for x in range(W) for y in range(H)}
    assert not _changed(_draw_overlay(explored=explored))
    # Shapes and high-contrast stay pixel-identical.
    assert not _changed(_draw_overlay(mode="shapes"))
    assert not _changed(_draw_overlay(palette="high_contrast"))
    # Colorblind still draws (shape-led, remapped tints).
    assert _changed(_draw_overlay(palette="colorblind"))


def test_explored_tiles_never_painted():
    explored = {(x, y) for x in range(0, W, 2) for y in range(H)}
    surface = _draw_overlay(explored=explored)
    for x, y in explored:
        for px, py in ((x * 24 + 12, y * 24 + 12), (x * 24, y * 24)):
            assert surface.get_at((px, py))[:3] == (12, 12, 20)


def test_colors_muted_and_distinct_per_layer():
    for biome in (
        "stone_crypt", "mossy_depths", "ember_halls",
        "frost_vault", "aether_deep", "junk",
    ):
        far, near = silhouette_colors(biome, "default")
        assert far != near
        # Muted backdrop tints: never bright enough to compete
        # with explored tiles or markers.
        assert max(far) <= 160 and max(near) <= 160
    far, near = silhouette_colors("stone_crypt", "colorblind")
    assert far != near


def _render(game, mode="sprites", palette=None, now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, palette=palette, now_ms=now_ms)
    return surface


def test_frame_backdrop_follows_intensity():
    game = Game(seed=1234)
    game.effects_intensity = 100
    full = _render(game)
    game.effects_intensity = 0
    none = _render(game)
    assert pygame.image.tobytes(full, "RGB") != pygame.image.tobytes(
        none, "RGB"
    )
    # High-contrast: intensity must not change the backdrop
    # (other intensity layers may differ only near the hero, so
    # compare a far corner of unexplored dark instead).
    game.effects_intensity = 100
    hc_full = _render(game, palette="high_contrast")
    game.effects_intensity = 0
    hc_none = _render(game, palette="high_contrast")
    corner = pygame.Rect(0, 0, 5 * 24, 5 * 24)
    assert pygame.image.tobytes(
        hc_full.subsurface(corner), "RGB"
    ) == pygame.image.tobytes(hc_none.subsurface(corner), "RGB")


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
