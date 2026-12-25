"""Headless tests for the critical-hit floater pop.

Presentation only: heavy/noted damage numbers pop larger with a
starburst/ring/sparks and ``!``; normal numbers, rules, RNG, and
saves are untouched. Intensity 0 = classic numbers, reduced
motion = static larger text with no overshoot.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.crit_pop import (
    CRIT_DAMAGE,
    CRIT_OVERSHOOT_SCALE,
    CRIT_SCALE,
    POP_PEAK_MS,
    POP_SETTLE_MS,
    SPARK_COUNT,
    crit_label,
    is_crit_damage,
    resolve_crit_pop,
    starburst_points,
)
from aetherfall.core.palette import PALETTES
from aetherfall.core.visuals import FLOATER_MS, VisualEffects
from aetherfall.crit_pop_render import draw_crit_floater

TILE = 24


def goblin(position=(3, 3), hp=30):
    return Fighter(
        name="Goblin", position=position, hp=hp, max_hp=hp,
        attack=3, defense=0, speed=10, color=(90, 200, 90),
    )


# -- classification ---------------------------------------------------


def test_crit_threshold_and_noted():
    assert not is_crit_damage(CRIT_DAMAGE - 1)
    assert is_crit_damage(CRIT_DAMAGE)
    assert is_crit_damage(1, noted=True)
    assert not is_crit_damage(0, noted=True)
    assert not is_crit_damage(-5, noted=True)


def test_crit_label_idempotent():
    assert crit_label("-8") == "-8!"
    assert crit_label("-8!") == "-8!"


# -- pop curve --------------------------------------------------------


def test_pop_overshoots_then_settles_larger():
    start = resolve_crit_pop("-8", 0, 0, FLOATER_MS)
    peak = resolve_crit_pop("-8", 0, POP_PEAK_MS, FLOATER_MS)
    settled = resolve_crit_pop("-8", 0, POP_SETTLE_MS, FLOATER_MS)
    late = resolve_crit_pop("-8", 0, FLOATER_MS - 1, FLOATER_MS)
    assert start.active and start.label == "-8!"
    assert start.scale == pytest.approx(CRIT_SCALE)
    assert peak.scale == pytest.approx(CRIT_OVERSHOOT_SCALE)
    assert peak.scale > settled.scale > 1.0
    assert settled.scale == pytest.approx(CRIT_SCALE)
    assert late.scale == pytest.approx(CRIT_SCALE)
    # Never shrinks below the settled crit size while alive.
    for now in range(0, FLOATER_MS, 15):
        state = resolve_crit_pop("-8", 0, now, FLOATER_MS)
        assert CRIT_SCALE - 1e-9 <= state.scale <= CRIT_OVERSHOOT_SCALE


def test_pop_accents_expand_and_fade():
    early = resolve_crit_pop("-8", 0, 30, FLOATER_MS)
    mid = resolve_crit_pop("-8", 0, 200, FLOATER_MS)
    late = resolve_crit_pop("-8", 0, 500, FLOATER_MS)
    assert early.starburst_alpha > 0 and early.ring_alpha > 0
    assert mid.starburst_radius > early.starburst_radius
    assert mid.ring_radius > early.ring_radius
    assert len(early.sparks) == SPARK_COUNT
    assert all(alpha > 0 for *_xy, _r, alpha in early.sparks)
    # Sparks fly outward deterministically.
    early_reach = max(abs(dx) + abs(dy) for dx, dy, _r, _a in early.sparks)
    mid_reach = max(abs(dx) + abs(dy) for dx, dy, _r, _a in mid.sparks)
    assert mid_reach > early_reach
    assert late.starburst_alpha == 0
    assert late.ring_alpha == 0
    assert late.sparks == ()
    assert resolve_crit_pop("-8", 0, 30, FLOATER_MS) == early


def test_intensity_zero_is_classic_and_50_is_gentler():
    classic = resolve_crit_pop("-8", 0, POP_PEAK_MS, FLOATER_MS, intensity=0)
    assert not classic.active
    assert classic.scale == 1.0 and classic.label == "-8"
    assert classic.starburst_alpha == 0 and classic.sparks == ()
    half = resolve_crit_pop("-8", 0, POP_PEAK_MS, FLOATER_MS, intensity=50)
    full = resolve_crit_pop("-8", 0, POP_PEAK_MS, FLOATER_MS, intensity=100)
    assert 1.0 < half.scale < full.scale
    assert 0 < half.ring_alpha < full.ring_alpha


def test_reduced_motion_static_larger_no_overshoot():
    states = [
        resolve_crit_pop("-8", 0, now, FLOATER_MS, reduced_motion=True)
        for now in (0, POP_PEAK_MS, 300, FLOATER_MS - 1)
    ]
    assert all(state.active and state.label == "-8!" for state in states)
    assert {state.scale for state in states} == {CRIT_SCALE}
    assert all(state.ring_alpha == 0 and state.sparks == ()
               for state in states)
    assert all(state.starburst_radius == states[0].starburst_radius
               for state in states)
    # Intensity 0 still wins: classic numbers.
    classic = resolve_crit_pop(
        "-8", 0, 100, FLOATER_MS, intensity=0, reduced_motion=True
    )
    assert not classic.active and classic.scale == 1.0


def test_expired_and_unborn_are_classic():
    assert not resolve_crit_pop("-8", 100, 50, FLOATER_MS).active
    assert not resolve_crit_pop("-8", 0, FLOATER_MS, FLOATER_MS).active


def test_starburst_geometry():
    points = starburst_points((10, 10), 12)
    assert len(points) == 16
    assert points[0] == pytest.approx((10, -2))  # first spike up
    radii = [((x - 10) ** 2 + (y - 10) ** 2) ** 0.5 for x, y in points]
    assert max(radii) == pytest.approx(12)
    assert min(radii) < 12
    assert starburst_points((0, 0), 0) == ()


# -- observer wiring --------------------------------------------------


def test_heavy_hit_pops_normal_hit_unchanged():
    effects = VisualEffects()
    heavy, light = goblin((3, 3)), goblin((5, 3))
    entries = [(heavy, False, True), (light, False, True)]
    effects.observe(entries, 0)
    heavy.hp -= CRIT_DAMAGE
    light.hp -= 3
    effects.observe(entries, 100)
    crits = effects.crit_floaters(100 + POP_PEAK_MS)
    assert len(crits) == 1
    position, text, _rise, _alpha, state = crits[0]
    assert position == (3, 3) and text == f"-{CRIT_DAMAGE}"
    assert state.active and state.label == f"-{CRIT_DAMAGE}!"
    # Classic tuple API still sees both; renderer path excludes crit.
    assert len(effects.floaters(150)) == 2
    normal = effects.floaters(150, include_crit=False)
    assert [f[1] for f in normal] == ["-3"]
    # Heal never crits, however large.
    heavy.hp += 20
    effects.observe(entries, 300)
    assert all(f[1] != "+20" for f in effects.crit_floaters(300))


def test_noted_crit_pops_small_hit_and_expires_unmatched():
    effects = VisualEffects()
    target = goblin()
    entries = [(target, False, True)]
    effects.observe(entries, 0)
    assert effects.note_crit(target)
    target.hp -= 2
    effects.observe(entries, 100)
    crits = effects.crit_floaters(150)
    assert len(crits) == 1 and crits[0][1] == "-2"
    # An unmatched note must not pop a later unrelated hit.
    effects2 = VisualEffects()
    target2 = goblin()
    entries2 = [(target2, False, True)]
    effects2.observe(entries2, 0)
    effects2.note_crit(target2)
    effects2.observe(entries2, 100)  # no damage: note expires
    target2.hp -= 2
    effects2.observe(entries2, 200)
    assert effects2.crit_floaters(250) == []
    assert not effects2.note_crit(None)


def test_crit_floaters_intensity_zero_classic_state():
    effects = VisualEffects()
    target = goblin()
    entries = [(target, False, True)]
    effects.observe(entries, 0)
    target.hp -= 9
    effects.observe(entries, 100)
    crits = effects.crit_floaters(150, intensity=0)
    assert len(crits) == 1 and not crits[0][4].active
    reduced = effects.crit_floaters(150, reduced_motion=True)
    assert reduced[0][4].scale == CRIT_SCALE
    assert reduced[0][2] == 0  # static: no rise


# -- rendering --------------------------------------------------------


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((8 * TILE, 8 * TILE))
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def _ink(surface):
    return sum(
        1
        for x in range(surface.get_width())
        for y in range(surface.get_height())
        if surface.get_at((x, y))[:3] != (12, 12, 20)
    )


def test_render_crit_bigger_than_classic_both_modes_palettes(screen, font):
    state = resolve_crit_pop("-8", 0, POP_PEAK_MS, FLOATER_MS)
    for mode in (sprites.RENDERER_SPRITES, sprites.RENDERER_SHAPES):
        for palette in PALETTES:
            screen.fill((12, 12, 20))
            sprites.draw_floater(
                screen, (3, 3), "-8", font, tile=TILE, mode=mode,
                palette=palette,
            )
            classic_ink = _ink(screen)
            screen.fill((12, 12, 20))
            draw_crit_floater(
                screen, (3, 3), "-8", font, tile=TILE, mode=mode,
                state=state, palette=palette,
            )
            assert _ink(screen) > classic_ink, (mode, palette)


def test_render_inactive_state_matches_classic(screen, font):
    classic_state = resolve_crit_pop("-8", 0, 90, FLOATER_MS, intensity=0)
    screen.fill((12, 12, 20))
    sprites.draw_floater(screen, (3, 3), "-8", font, tile=TILE,
                         mode=sprites.RENDERER_SPRITES)
    expected = pygame.image.tobytes(screen, "RGB")
    screen.fill((12, 12, 20))
    draw_crit_floater(
        screen, (3, 3), "-8", font, tile=TILE,
        mode=sprites.RENDERER_SPRITES, state=classic_state,
    )
    assert pygame.image.tobytes(screen, "RGB") == expected


def test_render_reduced_and_large_text(screen, font):
    big = pygame.font.SysFont(None, 24, bold=True)
    state = resolve_crit_pop("-8", 0, 200, FLOATER_MS, reduced_motion=True)
    for mode in (sprites.RENDERER_SPRITES, sprites.RENDERER_SHAPES):
        screen.fill((12, 12, 20))
        draw_crit_floater(
            screen, (3, 3), "-8", big, tile=TILE, mode=mode, state=state,
        )
        assert _ink(screen) > 0
