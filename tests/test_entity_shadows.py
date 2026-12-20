"""Headless tests for dynamic soft entity shadows.

Presentation only: pure math in ``core/entity_shadows.py`` steers
each fighter's shadow away from the nearest visible torches,
grates, and the hero's torchlight (vector-blended, so it never
pops), drawn under the entity in place of the classic fixed drop
shadow. These tests pin direction/blending, caps, boss/elite
scale, flicker stability, intensity/reduced-motion handling,
shapes/high-contrast neutrality, and gameplay invariance.
"""

from __future__ import annotations

import math
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.entity_shadows import (
    AMBIENT_ALPHA,
    BASE_LENGTH,
    MAX_LENGTH,
    MAX_OFFSET,
    MAX_SHADOW_ALPHA,
    grate_light,
    hero_light,
    resolve_entity_shadow,
    shadow_scale,
    torch_light,
)
from aetherfall.entity_shadows_render import draw_entity_shadow
from aetherfall.main import Game, draw


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _magnitude(shadow):
    return math.hypot(*shadow.offset)


def test_shadow_points_away_from_single_source():
    # Torch west of the entity throws the shadow east, and so on
    # for every cardinal direction (ambient only nudges it).
    cases = [
        ((11, 10), [torch_light((10, 10))], (1, 0)),
        ((9, 10), [torch_light((10, 10))], (-1, 0)),
        ((10, 11), [torch_light((10, 10))], (0, 1)),
        ((10, 9), [torch_light((10, 10))], (0, -1)),
    ]
    for position, lights, away in cases:
        shadow = resolve_entity_shadow(position, lights, 5_000)
        dot = shadow.offset[0] * away[0] + shadow.offset[1] * away[1]
        assert dot > 0.15, (position, shadow)
        assert shadow.dominant_kind == "torch"
        assert shadow.source_count == 1
        # Angle agrees with the offset direction.
        assert math.cos(shadow.angle) == pytest.approx(
            shadow.offset[0] / _magnitude(shadow), abs=1e-6
        )


def test_nearer_light_darker_longer_and_farther_thrown():
    lights = [torch_light((10, 10))]
    near = resolve_entity_shadow((11, 10), lights, 5_000)
    mid = resolve_entity_shadow((12.5, 10), lights, 5_000)
    far = resolve_entity_shadow((14, 10), lights, 5_000)
    assert near.alpha > mid.alpha > far.alpha >= AMBIENT_ALPHA
    assert near.length > mid.length > far.length >= BASE_LENGTH
    assert _magnitude(near) > _magnitude(mid) > _magnitude(far)
    assert near.width < far.width  # stretch narrows the ellipse


def test_no_source_in_reach_is_ambient_contact_shadow():
    for lights in ([], [torch_light((30, 30))], [hero_light((30, 10))]):
        shadow = resolve_entity_shadow((10, 10), lights, 5_000)
        assert shadow.illumination == 0.0
        assert shadow.source_count == 0
        assert shadow.dominant_kind is None
        assert shadow.alpha == AMBIENT_ALPHA
        # Classic upper-left light: small down-right offset.
        assert 0 < shadow.offset[0] < shadow.offset[1] < 0.1
        assert shadow.length == pytest.approx(BASE_LENGTH)


def test_opposing_torches_cancel_into_soft_pool():
    single = resolve_entity_shadow((10, 10), [torch_light((8, 10))], 5_000)
    opposed = resolve_entity_shadow(
        (10, 10), [torch_light((8, 10)), torch_light((12, 10))], 5_000
    )
    # Direction mostly cancels (short offset, near-base length)
    # while the doubled light still deepens the pool.
    assert _magnitude(opposed) < _magnitude(single) / 2
    assert opposed.length < single.length
    assert opposed.alpha > single.alpha
    assert opposed.source_count == 2


def test_direction_blends_without_popping_between_torches():
    lights = [torch_light((6, 8)), torch_light((14, 8))]
    previous = None
    for step in range(41):
        x = 8.0 + step * 0.1  # glide across the midpoint
        shadow = resolve_entity_shadow((x, 10), lights, 5_000)
        if previous is not None:
            jump = math.hypot(
                shadow.offset[0] - previous.offset[0],
                shadow.offset[1] - previous.offset[1],
            )
            assert jump < 0.05, (x, previous, shadow)
        previous = shadow


def test_caps_hold_under_many_strong_sources():
    lights = [
        torch_light((10 + dx, 10 + dy))
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
        if (dx, dy) != (0, 0)
    ] + [hero_light((9, 10)), grate_light((10, 9))]
    for scale in (1.0, shadow_scale(is_boss=True)):
        shadow = resolve_entity_shadow((10, 10), lights, 5_000, scale=scale)
        assert _magnitude(shadow) <= MAX_OFFSET
        assert shadow.alpha <= MAX_SHADOW_ALPHA
        assert shadow.length <= MAX_LENGTH * scale
        assert shadow.width > 0


def test_boss_and_elite_shadows_scale_up():
    assert shadow_scale() == 1.0
    assert shadow_scale(is_elite=True) > 1.0
    assert shadow_scale(is_boss=True) > shadow_scale(is_elite=True)
    assert shadow_scale(is_boss=True, is_elite=True) == shadow_scale(
        is_boss=True
    )
    lights = [torch_light((10, 10))]
    normal = resolve_entity_shadow((11, 10), lights, 5_000)
    elite = resolve_entity_shadow(
        (11, 10), lights, 5_000, scale=shadow_scale(is_elite=True)
    )
    boss = resolve_entity_shadow(
        (11, 10), lights, 5_000, scale=shadow_scale(is_boss=True)
    )
    assert normal.length < elite.length < boss.length
    assert normal.width < elite.width < boss.width
    assert boss.alpha >= normal.alpha


def test_source_kinds_strength_and_reach():
    # At the same distance a grate (high, weak) steers/darkens
    # less than a torch, and the hero's torch reaches farther
    # than a wall torch.
    torch = resolve_entity_shadow((12, 10), [torch_light((10, 10))], 5_000)
    grate = resolve_entity_shadow((12, 10), [grate_light((10, 10))], 5_000)
    assert grate.alpha < torch.alpha
    assert _magnitude(grate) < _magnitude(torch)
    assert grate.dominant_kind == "grate"
    distant_torch = resolve_entity_shadow(
        (16, 10), [torch_light((10, 10))], 5_000
    )
    distant_hero = resolve_entity_shadow(
        (16, 10), [hero_light((10, 10))], 5_000
    )
    assert distant_torch.illumination == 0.0
    assert distant_hero.illumination > 0.0
    assert distant_hero.dominant_kind == "hero"
    assert distant_hero.offset[0] > 0  # thrown away from the hero


def test_flicker_stable_geometry_and_tiny_alpha_breath():
    lights = [torch_light((10, 10)), hero_light((9, 12))]
    frames = [
        resolve_entity_shadow((11, 10), lights, now)
        for now in range(0, 20_000, 113)
    ]
    # Geometry never depends on the clock: no strobing, no sway.
    assert len({(f.offset, f.length, f.width, f.angle) for f in frames}) == 1
    alphas = [f.alpha for f in frames]
    assert max(alphas) - min(alphas) <= max(2, round(0.05 * max(alphas)))
    assert all(a <= MAX_SHADOW_ALPHA for a in alphas)


def test_reduced_motion_pins_alpha_keeps_direction():
    lights = [torch_light((10, 10))]
    steady = [
        resolve_entity_shadow((11, 10), lights, now, reduced_motion=True)
        for now in (0, 3_700, 41_000)
    ]
    assert steady[0] == steady[1] == steady[2]
    full = resolve_entity_shadow((11, 10), lights, 5_000)
    # Same directional shadow; only the breathing is stilled.
    assert steady[0].offset == full.offset
    assert steady[0].length == full.length
    assert abs(steady[0].alpha - full.alpha) <= 3


def test_intensity_zero_none_fifty_blends_junk_defaults():
    lights = [torch_light((10, 10))]
    assert resolve_entity_shadow((11, 10), lights, 0, intensity=0) is None
    full = resolve_entity_shadow((11, 10), lights, 5_000, intensity=100)
    half = resolve_entity_shadow((11, 10), lights, 5_000, intensity=50)
    ambient = resolve_entity_shadow((11, 10), [], 5_000)
    assert ambient.alpha < half.alpha < full.alpha
    assert _magnitude(ambient) < _magnitude(half) < _magnitude(full)
    assert ambient.length < half.length < full.length
    # Corrupt-means-default, like the other intensity consumers.
    assert resolve_entity_shadow(
        (11, 10), lights, 5_000, intensity="junk"
    ) == full


def test_deterministic_and_source_order_independent():
    lights = [torch_light((8, 9)), hero_light((12, 12)), grate_light((11, 8))]
    first = resolve_entity_shadow((10, 10), lights, 7_500)
    assert first == resolve_entity_shadow((10, 10), list(lights), 7_500)
    shuffled = resolve_entity_shadow((10, 10), lights[::-1], 7_500)
    assert shuffled.offset == pytest.approx(first.offset, abs=1e-9)
    assert shuffled.alpha == first.alpha
    # Standing in the source itself: direction undefined, the
    # ambient pool remains instead of a crash or a wild throw.
    inside = resolve_entity_shadow((10, 10), [hero_light((10, 10))], 0)
    assert inside.illumination == 0.0
    assert inside.alpha == AMBIENT_ALPHA


def test_renderer_sprites_only_and_high_contrast_neutral():
    shadow = resolve_entity_shadow((6, 6), [torch_light((5, 6))], 5_000)
    for mode, palette, changes in (
        ("sprites", "default", True),
        ("sprites", "colorblind", True),
        ("sprites", "high_contrast", False),
        ("shapes", "default", False),
    ):
        surface = pygame.Surface((288, 288))
        surface.fill((120, 120, 120))
        draw_entity_shadow(
            surface, (6, 6), shadow, tile=24, mode=mode, palette=palette
        )
        changed = pygame.image.tobytes(surface, "RGB") != bytes(
            [120, 120, 120]
        ) * (288 * 288)
        assert changed == changes, (mode, palette)
    # Colorblind reads identically: luminance only, no hue shift.
    frames = []
    for palette in ("default", "colorblind"):
        surface = pygame.Surface((288, 288))
        surface.fill((120, 110, 100))
        draw_entity_shadow(
            surface, (6, 6), shadow, tile=24, mode="sprites", palette=palette
        )
        frames.append(pygame.image.tobytes(surface, "RGB"))
    assert frames[0] == frames[1]
    # None / fully faded shadows draw nothing.
    for kwargs in ({"shadow": None}, {"shadow": shadow, "alpha": 0}):
        surface = pygame.Surface((288, 288))
        surface.fill((120, 120, 120))
        draw_entity_shadow(surface, (6, 6), tile=24, mode="sprites", **kwargs)
        assert pygame.image.tobytes(surface, "RGB") == bytes(
            [120, 120, 120]
        ) * (288 * 288)


def _render(game, mode="sprites", palette=None, now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, palette=palette, now_ms=now_ms)
    return surface


def test_frame_shadows_follow_intensity_and_shapes_unaffected():
    game = Game(seed=1234)  # visible wall torches on floor 1
    # An enemy beside the hero, lit by the hero's torchlight.
    enemy = game.enemies[0]
    enemy.position = (game.player.position[0] + 2, game.player.position[1])
    game._update_fov()
    game.effects_intensity = 100
    lit_frame = _render(game)
    game.effects_intensity = 0
    classic_frame = _render(game)
    assert pygame.image.tobytes(lit_frame, "RGB") != pygame.image.tobytes(
        classic_frame, "RGB"
    )
    # Shapes/high-contrast neutrality for the shadow layer
    # itself is pinned at the renderer level above (other
    # intensity-owned layers, e.g. the hero cloak, legitimately
    # differ between intensities in shapes). Here every
    # mode/palette/intensity combination must simply render.
    for palette in ("high_contrast", "colorblind"):
        for intensity in (0, 50, 100):
            game.effects_intensity = intensity
            _render(game, palette=palette)
    game.effects_intensity = 100
    game.reduced_motion = True
    _render(game)
    game.lighting = False
    _render(game)


def test_rendering_never_mutates_gameplay_state():
    game = Game(seed=99)
    before = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp, e.is_boss, e.is_elite) for e in game.enemies],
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
        [(e.position, e.hp, e.is_boss, e.is_elite) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
    )
    assert before == after
