"""Headless tests for torch smoke wisps.

Presentation only: pure math in ``core/torch_smoke.py``, hash-
phased (no gameplay RNG stream), drawn below torches/entities/
telegraphs/markers and only from visible torches. These tests
pin determinism, alpha caps, intensity/flash scaling, reduced-
motion stillness, plume geometry, shapes/high-contrast
neutrality, frame wiring, and gameplay invariance.
"""

from __future__ import annotations

import itertools
import math
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

import aetherfall.main as main_module
from aetherfall.core.torch_smoke import (
    MAX_SMOKE_ALPHA,
    MAX_SMOKE_TORCHES,
    RISE_TILES,
    WISPS_PER_TORCH,
    resolve_torch_smoke,
    smoke_strength,
)
from aetherfall.main import Game, draw
from aetherfall.torch_smoke_render import draw_torch_smoke, smoke_color


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _visible(width=24, height=16):
    return {(x, y) for y in range(height) for x in range(width)}


def test_smoke_strength_follows_intensity_setting():
    assert smoke_strength(100) == 1.0
    assert smoke_strength(50) == 0.5
    assert smoke_strength(0) == 0.0
    assert smoke_strength("junk") == 1.0  # corrupt-means-default
    # Reduced motion stills motion, not opacity (shaft convention).
    assert smoke_strength(100, reduced_motion=True) == 1.0
    assert smoke_strength(0, reduced_motion=True) == 0.0


def test_wisps_deterministic_capped_and_visible_torches_only():
    visible = _visible()
    torches = [(14, 4), (6, 4), (6, 4)]  # unsorted + duplicate
    wisps = resolve_torch_smoke(torches, visible, 10_000)
    assert wisps == resolve_torch_smoke(torches, visible, 10_000)
    # Sorted sources, duplicates collapsed, full plume per torch.
    assert [w.source for w in wisps] == (
        [(6, 4)] * WISPS_PER_TORCH + [(14, 4)] * WISPS_PER_TORCH
    )
    for wisp in wisps:
        assert 0 < wisp.alpha <= MAX_SMOKE_ALPHA
        assert 0.0 <= wisp.age < 1.0
        # Plume hugs its torch: bounded rise and sideways drift.
        assert wisp.source[1] + 0.16 - RISE_TILES <= wisp.y
        assert wisp.y <= wisp.source[1] + 0.16
        assert abs(wisp.x - (wisp.source[0] + 0.5)) <= 0.4
    # Unseen torches smoke not at all, however long they burn.
    unseen = visible - {(6, 4)}
    sources = {
        w.source for w in resolve_torch_smoke(torches, unseen, 0)
    }
    assert sources == {(14, 4)}
    assert resolve_torch_smoke(torches, set(), 0) == ()
    assert resolve_torch_smoke([], visible, 0) == ()


def test_plume_rises_grows_and_fades_with_age():
    visible = _visible()
    wisps = resolve_torch_smoke([(6, 6)], visible, 3_000)
    assert len(wisps) == WISPS_PER_TORCH
    # Youngest first, ages spread across the whole rise (the
    # stagger holds because a plume shares one period).
    ages = [w.age for w in wisps]
    assert ages == sorted(ages)
    assert ages[0] < 0.25 and ages[-1] > 0.75
    for younger, older in itertools.pairwise(wisps):
        assert older.y < younger.y  # older puffs sit higher
        assert older.radius_tiles > younger.radius_tiles
    # The oldest puff has risen well clear of the flame tile and
    # faded back down; mid-life puffs are the most opaque.
    assert wisps[-1].y < wisps[-1].source[1] - 1.0
    assert wisps[-1].alpha < max(w.alpha for w in wisps)
    assert wisps[0].alpha < max(w.alpha for w in wisps)


def test_plume_rises_above_north_wall_into_darkness():
    # A torch hangs on a room's north wall: tiles above are
    # unseen wall interior. The plume still rises there (its
    # shape encodes nothing about those tiles), bounded by
    # RISE_TILES so it never wanders away from its torch.
    visible = {(6, 4)}
    wisps = resolve_torch_smoke([(6, 4)], visible, 1_000)
    assert len(wisps) == WISPS_PER_TORCH
    assert min(w.y for w in wisps) < 4 - 1.0
    assert all(w.y >= 4 + 0.16 - RISE_TILES for w in wisps)


def test_intensity_zero_removes_and_fifty_dims():
    visible = _visible()
    torches = [(6, 4), (14, 4)]
    assert resolve_torch_smoke(
        torches, visible, 5_000, intensity=0
    ) == ()
    full = resolve_torch_smoke(torches, visible, 5_000)
    half = resolve_torch_smoke(
        torches, visible, 5_000, intensity=50
    )
    assert len(full) == len(half)
    for bright, dim in zip(full, half, strict=True):
        assert 0 < dim.alpha < bright.alpha
        # Geometry unchanged; only opacity follows the setting.
        assert (dim.x, dim.y, dim.radius_tiles, dim.age) == (
            bright.x, bright.y, bright.radius_tiles, bright.age
        )


def test_reduced_motion_steady_full_motion_rises():
    visible = _visible()
    torches = [(6, 4), (14, 4)]
    steady = [
        resolve_torch_smoke(
            torches, visible, now, reduced_motion=True
        )
        for now in (0, 3_700, 41_000)
    ]
    assert steady[0] == steady[1] == steady[2]
    assert steady[0]  # plume remains, it just stops moving
    frames = {
        tuple(
            (round(w.x, 3), round(w.y, 3))
            for w in resolve_torch_smoke(torches, visible, now)
        )
        for now in range(0, 8_000, 1_000)
    }
    assert len(frames) > 1  # puffs rise/drift at full motion
    # Negative / huge clocks stay deterministic and bounded.
    for now in (-5_000, 10**9):
        wisps = resolve_torch_smoke(torches, visible, now)
        assert wisps == resolve_torch_smoke(torches, visible, now)
        assert all(0 < w.alpha <= MAX_SMOKE_ALPHA for w in wisps)
        assert all(math.isfinite(w.x) and math.isfinite(w.y)
                   for w in wisps)


def test_torch_count_capped():
    visible = _visible(width=80)
    torches = [(x, 4) for x in range(2, 80, 4)]
    wisps = resolve_torch_smoke(torches, visible, 0)
    assert len({w.source for w in wisps}) == MAX_SMOKE_TORCHES
    assert len(wisps) == MAX_SMOKE_TORCHES * WISPS_PER_TORCH


def test_resolving_consumes_no_rng():
    random.seed(1234)
    before = random.getstate()
    resolve_torch_smoke([(6, 4)], _visible(), 10_000)
    resolve_torch_smoke([(6, 4)], _visible(), 0, reduced_motion=True)
    assert random.getstate() == before


def test_renderer_sprites_only_and_high_contrast_neutral():
    wisps = resolve_torch_smoke([(6, 6)], _visible(), 1_000)
    assert wisps
    for mode, palette, changes in (
        ("sprites", "default", True),
        ("sprites", "colorblind", True),
        ("sprites", "high_contrast", False),
        ("shapes", "default", False),
    ):
        surface = pygame.Surface((576, 384))
        surface.fill((10, 10, 10))
        draw_torch_smoke(
            surface, wisps, tile=24, mode=mode, palette=palette
        )
        changed = pygame.image.tobytes(surface, "RGB") != bytes(
            [10, 10, 10]
        ) * (576 * 384)
        assert changed == changes, (mode, palette)
    # Empty plume draws nothing even in sprites mode.
    surface = pygame.Surface((576, 384))
    surface.fill((10, 10, 10))
    draw_torch_smoke(
        surface, (), tile=24, mode="sprites", palette="default"
    )
    assert pygame.image.tobytes(surface, "RGB") == bytes(
        [10, 10, 10]
    ) * (576 * 384)


def test_smoke_color_is_neutral_gray_in_every_palette():
    for palette in ("default", "colorblind", "high_contrast", "junk"):
        color = smoke_color(palette)
        # Near-neutral: identity is shape/rise, never hue, so the
        # colorblind palette reads the same plume.
        assert max(color) - min(color) <= 16
        assert 150 <= min(color) <= max(color) <= 230


def _render(game, mode="sprites", now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, now_ms=now_ms)
    return surface


def test_frame_wiring_smoke_only_in_sprites_lit_path(monkeypatch):
    game = Game(seed=1234)  # two visible wall torches on floor 1
    game.effects_intensity = 100
    with_smoke = _render(game)
    # Remove only the smoke layer: the frame must change, which
    # proves main.draw resolves and draws wisps for this seed.
    monkeypatch.setattr(
        main_module, "draw_torch_smoke", lambda *a, **k: None
    )
    without_smoke = _render(game)
    assert pygame.image.tobytes(with_smoke, "RGB") != (
        pygame.image.tobytes(without_smoke, "RGB")
    )
    # Shapes fallback and high-contrast: no smoke, pixel-identical
    # with the layer present or stubbed out.
    shapes_stubbed = _render(game, mode="shapes")
    monkeypatch.undo()
    assert pygame.image.tobytes(shapes_stubbed, "RGB") == (
        pygame.image.tobytes(_render(game, mode="shapes"), "RGB")
    )
    game.palette = "high_contrast"
    contrast = _render(game)
    monkeypatch.setattr(
        main_module, "draw_torch_smoke", lambda *a, **k: None
    )
    assert pygame.image.tobytes(contrast, "RGB") == (
        pygame.image.tobytes(_render(game), "RGB")
    )
    # Intensity 0 removes smoke from the real frame too.
    monkeypatch.undo()
    game.palette = "default"
    game.effects_intensity = 0
    zero = _render(game)
    monkeypatch.setattr(
        main_module, "draw_torch_smoke", lambda *a, **k: None
    )
    assert pygame.image.tobytes(zero, "RGB") == (
        pygame.image.tobytes(_render(game), "RGB")
    )


def test_rendering_never_mutates_gameplay_state():
    game = Game(seed=1234)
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
