"""Headless tests for bloom halos + vignette tuning.

Presentation only: pure math in ``core/bloom.py``, cached radial
sprites in ``bloom_render.py``, drawn below entities/telegraphs/
markers and only from visible sources. These tests pin
determinism, alpha/radius/source caps, intensity/brightness
scaling, reduced-motion stillness, visible-only sources,
shapes/high-contrast neutrality, the vignette curve (including
the strength-keyed cache), cache reuse, and gameplay invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.bloom_render import (
    bloom_cache_size,
    clear_bloom_cache,
    draw_bloom,
)
from aetherfall.core.bloom import (
    BLOOM_KINDS,
    MAGIC_ENEMY_KEYS,
    MAGIC_ITEM_KINDS,
    MAX_BLOOM_ALPHA,
    MAX_BLOOM_RADIUS,
    MAX_BLOOM_SOURCES,
    VIGNETTE_FEATHER_START,
    VIGNETTE_FULL,
    VIGNETTE_MAX_ALPHA,
    BloomInput,
    bloom_strength,
    resolve_bloom,
    vignette_alpha,
)
from aetherfall.main import Game, draw

VISIBLE = {(x, y) for y in range(20) for x in range(30)}


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _sources():
    return [
        BloomInput("torch", 4.5, 3.3, (255, 196, 110)),
        BloomInput("item", 8.5, 6.5, (220, 80, 80)),
        BloomInput("magic_item", 10.5, 6.5, (90, 220, 230)),
        BloomInput("shrine", 12.5, 8.5, (120, 255, 170)),
        BloomInput("boss", 15.5, 9.5, (200, 120, 255)),
        BloomInput("hero", 6.5, 6.5, (255, 210, 140)),
    ]


def test_bloom_strength_follows_intensity_setting():
    assert bloom_strength(100) == 1.0
    assert bloom_strength(50) == 0.5
    assert bloom_strength(0) == 0.0
    assert bloom_strength("junk") == 1.0  # corrupt-means-default


def test_resolve_deterministic_capped_and_visible_only():
    halos = resolve_bloom(_sources(), VISIBLE, 10_000)
    assert halos == resolve_bloom(_sources(), VISIBLE, 10_000)
    assert {h.kind for h in halos} == {
        "torch", "item", "magic_item", "shrine", "boss", "hero",
    }
    for halo in halos:
        assert 0 < halo.alpha <= MAX_BLOOM_ALPHA
        assert 0 < halo.radius <= MAX_BLOOM_RADIUS
    # Magic spills wider/stronger than a mundane item.
    by_kind = {h.kind: h for h in halos}
    assert by_kind["magic_item"].radius > by_kind["item"].radius
    assert by_kind["boss"].alpha > by_kind["item"].alpha
    # Unseen sources bloom nothing; unknown kinds are ignored.
    unseen = VISIBLE - {(4, 3), (15, 9)}
    kinds = {
        h.kind for h in resolve_bloom(_sources(), unseen, 0)
    }
    assert "torch" not in kinds and "boss" not in kinds
    assert resolve_bloom(
        [BloomInput("lava", 5.5, 5.5, (255, 0, 0))], VISIBLE, 0
    ) == ()
    # Out-of-range colors clamp instead of crashing the frame.
    (halo,) = resolve_bloom(
        [BloomInput("item", 5.5, 5.5, (300, -5, 128))], VISIBLE, 0
    )
    assert halo.color == (255, 0, 128)


def test_intensity_zero_removes_and_fifty_dims():
    assert resolve_bloom(_sources(), VISIBLE, 5_000, intensity=0) == ()
    full = resolve_bloom(_sources(), VISIBLE, 5_000)
    half = resolve_bloom(_sources(), VISIBLE, 5_000, intensity=50)
    assert len(full) == len(half)
    for bright, dim in zip(full, half, strict=True):
        assert 0 < dim.alpha < bright.alpha
        assert dim.radius == bright.radius  # geometry unchanged


def test_brightness_nudges_alpha_within_cap():
    dim = resolve_bloom(_sources(), VISIBLE, 5_000, brightness="dim")
    vivid = resolve_bloom(_sources(), VISIBLE, 5_000, brightness="vivid")
    junk = resolve_bloom(_sources(), VISIBLE, 5_000, brightness="junk")
    normal = resolve_bloom(_sources(), VISIBLE, 5_000)
    assert junk == normal
    for d, n, v in zip(dim, normal, vivid, strict=True):
        assert d.alpha < n.alpha < v.alpha <= MAX_BLOOM_ALPHA


def test_reduced_motion_steady_full_motion_breathes():
    steady = [
        resolve_bloom(_sources(), VISIBLE, now, reduced_motion=True)
        for now in (0, 3_700, 41_000)
    ]
    assert steady[0] == steady[1] == steady[2]
    assert steady[0]  # halo remains, it just stops breathing
    alphas = {
        resolve_bloom(_sources(), VISIBLE, now)[0].alpha
        for now in range(0, 20_000, 250)
    }
    assert len(alphas) > 1
    assert max(alphas) <= MAX_BLOOM_ALPHA


def test_source_cap_keeps_highest_priority():
    crowded = [
        BloomInput("item", x + 0.5, 5.5, (220, 80, 80))
        for x in range(28)
    ] + [BloomInput("boss", 15.5, 9.5, (200, 120, 255))]
    halos = resolve_bloom(crowded, VISIBLE, 0)
    assert len(halos) == MAX_BLOOM_SOURCES
    assert any(h.kind == "boss" for h in halos)
    # Deterministic: same crowded frame, same survivors.
    assert halos == resolve_bloom(crowded, VISIBLE, 0)


def test_magic_tables_name_real_content():
    assert MAGIC_ENEMY_KEYS == {"cultist", "ember_imp", "frost_wraith"}
    assert "scroll" in MAGIC_ITEM_KINDS
    assert set(BLOOM_KINDS) >= {
        "torch", "grate", "hero", "item", "magic_item",
        "shrine", "stairs", "magic", "boss",
    }


def test_vignette_curve_feather_cap_and_strength():
    assert vignette_alpha(0.0) == 0
    assert vignette_alpha(VIGNETTE_FEATHER_START) == 0
    # Gentle just past the feather start, full at VIGNETTE_FULL,
    # flat (never darker) beyond it.
    assert 0 < vignette_alpha(1.0) < vignette_alpha(1.6)
    assert vignette_alpha(VIGNETTE_FULL) == VIGNETTE_MAX_ALPHA
    assert vignette_alpha(9.0) == VIGNETTE_MAX_ALPHA
    # Strength scales; junk/zero/negative means no vignette.
    assert vignette_alpha(9.0, 0.5) < VIGNETTE_MAX_ALPHA
    assert vignette_alpha(9.0, 0) == 0
    assert vignette_alpha(9.0, -1) == 0
    assert vignette_alpha(9.0, "junk") == 0
    assert vignette_alpha(9.0, True) == 0
    assert 0 <= vignette_alpha(9.0, 99) <= 255
    # Monotonic: farther never gets lighter.
    alphas = [vignette_alpha(f / 10) for f in range(40)]
    assert alphas == sorted(alphas)


def test_renderer_sprites_only_high_contrast_neutral_and_cached():
    halos = resolve_bloom(_sources(), VISIBLE, 0)
    assert halos
    for mode, palette, changes in (
        ("sprites", "default", True),
        ("sprites", "colorblind", True),
        ("sprites", "high_contrast", False),
        ("shapes", "default", False),
    ):
        surface = pygame.Surface((720, 480))
        surface.fill((10, 10, 10))
        draw_bloom(surface, halos, tile=24, mode=mode, palette=palette)
        changed = pygame.image.tobytes(surface, "RGB") != bytes(
            [10, 10, 10]
        ) * (720 * 480)
        assert changed == changes, (mode, palette)
    # Steady state allocates nothing: redrawing the same halos
    # (and pulse-neighbour alphas in the same bucket) reuses the
    # cached sprites.
    clear_bloom_cache()
    surface = pygame.Surface((720, 480))
    draw_bloom(surface, halos, tile=24, mode="sprites", palette="default")
    size = bloom_cache_size()
    assert 0 < size <= len(halos)
    draw_bloom(surface, halos, tile=24, mode="sprites", palette="default")
    assert bloom_cache_size() == size


def test_vignette_cache_keyed_by_strength():
    # Regression: the overlay cache used to ignore strength, so
    # cycling brightness served the previous level's corners.
    sprites._VIGNETTE_SURFACES.clear()
    dim = pygame.Surface((480, 336))
    dim.fill((200, 200, 200))
    sprites.draw_vignette(
        dim, 480, 336, mode="sprites", center=(240, 168),
        radius=96, strength=0.5,
    )
    strong = pygame.Surface((480, 336))
    strong.fill((200, 200, 200))
    sprites.draw_vignette(
        strong, 480, 336, mode="sprites", center=(240, 168),
        radius=96, strength=1.5,
    )
    # Corner darker under the stronger vignette; centre untouched.
    assert strong.get_at((2, 2))[0] < dim.get_at((2, 2))[0]
    assert strong.get_at((240, 168)) == dim.get_at((240, 168))
    # Shapes mode and a bogus radius draw nothing.
    flat = pygame.Surface((480, 336))
    flat.fill((200, 200, 200))
    sprites.draw_vignette(flat, 480, 336, mode="shapes")
    sprites.draw_vignette(flat, 480, 336, mode="sprites", radius=0)
    assert pygame.image.tobytes(flat, "RGB") == bytes(
        [200, 200, 200]
    ) * (480 * 336)


def _render(game, mode="sprites", now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, now_ms=now_ms)
    return surface


def test_frame_bloom_follows_intensity_and_shapes_unaffected():
    game = Game(seed=1234)  # visible torches + items on floor 1
    game.effects_intensity = 100
    lit_frame = _render(game)
    game.effects_intensity = 0
    dark_frame = _render(game)
    assert pygame.image.tobytes(lit_frame, "RGB") != pygame.image.tobytes(
        dark_frame, "RGB"
    )
    # Shapes fallback: no bloom. The hero cloak ribbon also
    # follows intensity in shapes mode, so differing pixels may
    # only sit in the cloak's drape around the hero tile.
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
    _render(game, now_ms=25_000)
    game.reduced_motion = True
    _render(game, now_ms=30_000)
    game.brightness = "vivid"
    _render(game, now_ms=35_000)
    after = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
    )
    assert before == after
