"""Enemy death-dissolve biome motes + elite/boss ring.

Pure math in ``core/death_dissolve.py`` (hash-deterministic, no
gameplay RNG, no save field), ``VisualEffects`` capture of
tier/biome at death, and ``death_dissolve_render.py`` painting
under the telegraph layer. The block silhouette itself is pinned
in ``tests/test_damage_direction.py``.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.biomes import BIOMES
from aetherfall.core.combat import Fighter
from aetherfall.core.death_dissolve import (
    BIOME_MOTE_PROFILES,
    MAX_BOSS_MOTES,
    MAX_ELITE_MOTES,
    MAX_MOTES,
    REDUCED_MAX_MOTES,
    biome_mote_profile,
    dissolve_motes,
    dissolve_ring,
    dissolve_seed,
    mote_count,
    resolve_dissolve,
)
from aetherfall.core.visuals import VisualEffects
from aetherfall.death_dissolve_render import draw_death_dissolve_motes

SEED = dissolve_seed("ember_imp", "Ember Imp", (7, 7))


def test_biome_profiles_cover_every_biome_with_distinct_kinds():
    assert {b.key for b in BIOMES} == set(BIOME_MOTE_PROFILES)
    kinds = [kind for kind, _ in BIOME_MOTE_PROFILES.values()]
    assert kinds == ["ash", "spore", "ember", "frost", "aether"]
    for _kind, colors in BIOME_MOTE_PROFILES.values():
        assert len(colors) >= 2
        assert all(
            len(c) == 3 and all(0 <= v <= 255 for v in c) for c in colors
        )
    # Unknown biome keys fall back to ash, never crash.
    assert biome_mote_profile("nowhere") == BIOME_MOTE_PROFILES["stone_crypt"]


def test_motes_deterministic_bounded_and_biome_tinted():
    for biome_key, (kind, colors) in BIOME_MOTE_PROFILES.items():
        motes = dissolve_motes(SEED, 0.6, biome_key=biome_key)
        assert motes
        assert motes == dissolve_motes(SEED, 0.6, biome_key=biome_key)
        assert len(motes) <= MAX_MOTES
        assert all(m.kind == kind for m in motes)
        assert all(0 <= m.color_index < len(colors) for m in motes)
        assert all(0 < m.alpha <= 255 and 1 <= m.size <= 3 for m in motes)
    # A different tile dissolves differently.
    other = dissolve_seed("ember_imp", "Ember Imp", (8, 7))
    assert dissolve_motes(other, 0.6) != dissolve_motes(SEED, 0.6)
    # Nothing before the death or after the dissolve.
    assert dissolve_motes(SEED, 0.0) == ()
    assert dissolve_motes(SEED, 1.0) == ()


def test_motes_drift_up_and_fade():
    early = dissolve_motes(SEED, 0.35, biome_key="ember_halls")
    late = dissolve_motes(SEED, 0.9, biome_key="ember_halls")
    assert early and late
    assert sum(m.dy for m in late) / len(late) < sum(
        m.dy for m in early
    ) / len(early)
    assert max(m.alpha for m in late) < max(m.alpha for m in early)


def test_tier_burst_sizes_and_ring():
    assert mote_count(100) == MAX_MOTES
    assert mote_count(100, is_elite=True) == MAX_ELITE_MOTES
    assert mote_count(100, is_boss=True) == MAX_BOSS_MOTES
    normal = dissolve_motes(SEED, 0.6)
    elite = dissolve_motes(SEED, 0.6, is_elite=True)
    boss = dissolve_motes(SEED, 0.6, is_boss=True)
    assert len(normal) < len(elite) < len(boss) <= MAX_BOSS_MOTES
    # Ring: elite/boss only, expanding and fading; boss wider.
    assert dissolve_ring(0.5) is None
    elite_ring = dissolve_ring(0.5, is_elite=True)
    boss_ring = dissolve_ring(0.5, is_boss=True)
    assert elite_ring and boss_ring
    assert boss_ring[0] > elite_ring[0] and boss_ring[2] > elite_ring[2]
    assert dissolve_ring(0.2, is_boss=True)[0] < boss_ring[0]
    assert dissolve_ring(0.9, is_boss=True)[1] < boss_ring[1]


def test_intensity_zero_and_scaling():
    assert mote_count(0, is_boss=True) == 0
    assert dissolve_motes(SEED, 0.6, intensity=0, is_boss=True) == ()
    assert dissolve_ring(0.5, intensity=0, is_boss=True) is None
    assert mote_count(50) == MAX_MOTES // 2
    assert len(dissolve_motes(SEED, 0.6, intensity=50)) <= len(
        dissolve_motes(SEED, 0.6, intensity=100)
    )


def test_reduced_motion_fewer_static_motes():
    assert mote_count(100, is_boss=True, reduced_motion=True) == (
        REDUCED_MAX_MOTES
    )
    early = dissolve_motes(SEED, 0.3, reduced_motion=True, is_boss=True)
    late = dissolve_motes(SEED, 0.8, reduced_motion=True, is_boss=True)
    assert 0 < len(late) <= REDUCED_MAX_MOTES < MAX_BOSS_MOTES
    # Static: same positions, only alpha fades.
    assert [(m.dx, m.dy) for m in early] == [(m.dx, m.dy) for m in late]
    assert all(a.alpha > b.alpha for a, b in zip(early, late, strict=True))
    # Ring holds a fixed radius under reduced motion.
    ring_a = dissolve_ring(0.3, reduced_motion=True, is_elite=True)
    ring_b = dissolve_ring(0.8, reduced_motion=True, is_elite=True)
    assert ring_a[0] == ring_b[0] and ring_a[1] > ring_b[1]
    # Intensity 0 still wins over reduced motion.
    assert dissolve_motes(
        SEED, 0.5, intensity=0, reduced_motion=True
    ) == ()


def test_resolve_dissolve_enemy_only_motes():
    args = ((7, 7), "Ember Imp", "ember_imp", False, (240, 120, 40))
    state = resolve_dissolve(
        *args, 0, 400, biome_key="ember_halls", is_elite=True
    )
    assert state.motes and state.ring is not None
    assert state.is_elite and not state.is_boss
    assert state.biome_key == "ember_halls"
    assert all(m.kind == "ember" for m in state.motes)
    hero = resolve_dissolve(
        (7, 7), "Hero", "hero", True, (255, 255, 255), 0, 400,
        biome_key="ember_halls", is_boss=True,
    )
    assert hero.motes == () and hero.ring is None
    assert not hero.is_boss and not hero.is_elite


def _fighter(name="Goblin", hp=10, position=(9, 9), **kwargs):
    return Fighter(name, hp, max(hp, 10), 3, 0, 10,
                   position=position, **kwargs)


def test_visual_effects_capture_tier_biome_and_visible_only():
    effects = VisualEffects()
    boss = _fighter(
        name="Pyre Tyrant", key="pyre_tyrant", is_boss=True,
        color=(220, 60, 30),
    )
    entries = [(boss, False, True)]
    effects.observe(entries, 0, biome_key="frost_vault")
    boss.hp = 0
    effects.observe(entries, 100, biome_key="frost_vault")
    states = effects.dissolves(400, visible={(9, 9)})
    assert len(states) == 1
    state = states[0]
    assert state.is_boss and state.biome_key == "frost_vault"
    assert state.motes and all(m.kind == "frost" for m in state.motes)
    assert state.ring is not None
    # Tile leaves view mid-dissolve: nothing paints.
    assert effects.dissolves(400, visible={(1, 1)}) == ()
    # Intensity 0: silhouette state remains, motes/ring gone.
    off = effects.dissolves(400, intensity=0, visible={(9, 9)})
    assert off and off[0].motes == () and off[0].ring is None


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.Surface((24 * 20, 24 * 16))
    yield surface
    pygame.quit()


def _lit(surface):
    return sum(
        surface.get_at((x, y))[:3] != (0, 0, 0)
        for x in range(24 * 5, 24 * 10)
        for y in range(24 * 4, 24 * 9)
    )


def test_render_motes_ring_and_flat_outline(screen):
    args = ((7, 7), "Pyre Tyrant", "pyre_tyrant", False, (220, 60, 30))
    state = resolve_dissolve(
        *args, 0, 400, biome_key="ember_halls", is_boss=True
    )
    for mode, palette in (
        ("sprites", "default"),
        ("sprites", "colorblind"),
        ("shapes", "default"),
        ("sprites", "high_contrast"),
        ("shapes", "high_contrast"),
    ):
        screen.fill((0, 0, 0))
        draw_death_dissolve_motes(
            screen, state, tile=24, mode=mode, palette=palette
        )
        assert _lit(screen) > 0, (mode, palette)
    # Flat modes draw an outline only: far fewer lit pixels than
    # the full mote burst + double ring.
    screen.fill((0, 0, 0))
    draw_death_dissolve_motes(screen, state, tile=24, mode="sprites")
    full = _lit(screen)
    screen.fill((0, 0, 0))
    draw_death_dissolve_motes(screen, state, tile=24, mode="shapes")
    assert 0 < _lit(screen) < full
    # Intensity 0 state paints nothing in sprites mode.
    off = resolve_dissolve(
        *args, 0, 400, intensity=0, biome_key="ember_halls",
        is_boss=True,
    )
    screen.fill((0, 0, 0))
    draw_death_dissolve_motes(screen, off, tile=24, mode="sprites")
    assert _lit(screen) == 0
