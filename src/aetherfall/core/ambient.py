"""Per-biome ambient atmosphere: particles + color grade.

Pure and headless (no pygame import), like the rest of ``core/``.
Presentation only: placement is a hash of the particle index (no
RNG stream is consumed, so seeds/spawns/saves never shift), the
caller draws particles only on visible tiles with torch lighting
on (so they never mark unseen layout), and everything sits below
entities/telegraphs/markers in the draw order. Reduced motion
stills every particle in place and removes flicker/twinkle.

Builds on 0.21.0 dust motes: the Stone Crypt keeps that exact
look (same scatter, drift, alpha, color — delegated to
``core.visuals.dust_motes``), while deeper biomes get their own
particle kind and motion, plus a subtle full-board color grade
per biome (the Stone Crypt grade is neutral, alpha 0).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.visuals import DUST_RADIUS_TILES, dust_motes

Color = tuple[int, int, int]

# Particle tuple: (x_tiles, y_tiles, alpha, radius_px, color).
Particle = tuple[float, float, int, int, Color]

# Hard caps so atmosphere can never compete with enemies,
# telegraphs, or markers drawn above it.
MAX_PARTICLE_ALPHA = 90
MAX_GRADE_ALPHA = 26
AMBIENT_RADIUS_TILES = DUST_RADIUS_TILES


@dataclass(frozen=True)
class Atmosphere:
    """One biome's ambient particle kind and color grade."""

    biome_key: str
    kind: str  # "dust" | "spores" | "embers" | "snow" | "aether" | "drizzle"
    color: Color
    count: int
    grade_color: Color
    grade_alpha: int  # 0 = neutral (Stone Crypt, original look)


ATMOSPHERES: tuple[Atmosphere, ...] = (
    Atmosphere(
        biome_key="stone_crypt", kind="dust", color=(255, 226, 170),
        count=26, grade_color=(0, 0, 0), grade_alpha=0,
    ),
    Atmosphere(
        biome_key="mossy_depths", kind="spores", color=(150, 230, 140),
        count=30, grade_color=(30, 90, 40), grade_alpha=20,
    ),
    Atmosphere(
        biome_key="ember_halls", kind="embers", color=(255, 150, 70),
        count=34, grade_color=(120, 40, 10), grade_alpha=24,
    ),
    Atmosphere(
        biome_key="frost_vault", kind="snow", color=(210, 235, 255),
        count=36, grade_color=(40, 80, 130), grade_alpha=22,
    ),
    Atmosphere(
        biome_key="aether_deep", kind="aether", color=(195, 150, 255),
        count=30, grade_color=(70, 30, 120), grade_alpha=26,
    ),
    Atmosphere(
        # The Verdant Deep (deep cycle only, core/biomes.py):
        # slow drips falling through a green-teal grade.
        biome_key="verdant_deep", kind="drizzle", color=(130, 225, 195),
        count=34, grade_color=(16, 66, 54), grade_alpha=22,
    ),
)

_BY_KEY = {atmosphere.biome_key: atmosphere for atmosphere in ATMOSPHERES}


def atmosphere_for_biome(biome_key: str) -> Atmosphere:
    """The atmosphere for a biome key; unknown keys get the crypt's."""
    return _BY_KEY.get(biome_key, ATMOSPHERES[0])


def _scatter(index: int, count: int, hero: tuple[int, int]):
    """Golden-angle disc scatter around the hero (as dust motes)."""
    angle = index * 2.399963
    radius = AMBIENT_RADIUS_TILES * math.sqrt((index + 0.5) / count)
    jitter = ((index * 2654435761) & 0xFFFF) / 0xFFFF - 0.5
    base_x = hero[0] + 0.5 + math.cos(angle) * radius + jitter * 0.6
    base_y = hero[1] + 0.5 + math.sin(angle) * radius - jitter * 0.6
    fade = max(0.0, 1.0 - radius / AMBIENT_RADIUS_TILES)
    return base_x, base_y, fade


def _motion(
    kind: str, index: int, now_ms: int, reduced_motion: bool
) -> tuple[float, float, float]:
    """(dx, dy, alpha_scale) for one particle at ``now_ms``.

    All motion is slow and small (<= ~0.35 tiles) so particles
    read as atmosphere, never as movement cues. Flicker/twinkle
    periods stay well under 2 Hz. Reduced motion: no offset, no
    alpha modulation.
    """
    if reduced_motion:
        return 0.0, 0.0, 1.0
    t = now_ms / 1000.0
    if kind == "embers":
        # Rise and sway; wrap within a 0.7-tile column via frac.
        rise = (t * 0.11 + index * 0.37) % 0.7
        sway = 0.10 * math.sin(t * 1.3 + index * 2.1)
        flicker = 0.75 + 0.25 * math.sin(t * 2.2 + index * 3.7)
        return sway, -rise, flicker
    if kind == "snow":
        fall = (t * 0.07 + index * 0.53) % 0.7
        sway = 0.14 * math.sin(t * 0.8 + index * 1.9)
        twinkle = 0.7 + 0.3 * math.sin(t * 1.6 + index * 4.3)
        return sway, fall, twinkle
    if kind == "drizzle":
        # Drips fall straighter and a touch faster than snow,
        # with barely any sway: water off unseen stone above.
        fall = (t * 0.11 + index * 0.61) % 0.7
        sway = 0.03 * math.sin(t * 0.6 + index * 2.3)
        twinkle = 0.75 + 0.25 * math.sin(t * 1.3 + index * 3.7)
        return sway, fall, twinkle
    if kind == "spores":
        drift_x = 0.18 * math.sin(t * 0.35 + index * 1.3)
        drift_y = 0.12 * math.sin(t * 0.27 + index * 2.9)
        pulse = 0.8 + 0.2 * math.sin(t * 0.9 + index * 2.2)
        return drift_x, drift_y, pulse
    if kind == "aether":
        # Slow orbit around the scatter point.
        orbit = t * 0.45 + index * 2.4
        return 0.16 * math.cos(orbit), 0.16 * math.sin(orbit), (
            0.75 + 0.25 * math.sin(t * 1.1 + index * 3.1)
        )
    return 0.0, 0.0, 1.0


def ambient_particles(
    biome_key: str,
    now_ms: int,
    hero: tuple[int, int],
    *,
    reduced_motion: bool = False,
) -> tuple[Particle, ...]:
    """Ambient particles around the hero for ``biome_key``.

    Deterministic in (biome, now_ms, hero): same inputs, same
    particles, on every machine. The Stone Crypt delegates to the
    0.21.0 dust motes unchanged, just tagged with their color.
    """
    atmosphere = atmosphere_for_biome(biome_key)
    if atmosphere.kind == "dust":
        return tuple(
            (x, y, alpha, radius, atmosphere.color)
            for x, y, alpha, radius in dust_motes(
                now_ms, hero, reduced_motion=reduced_motion
            )
        )
    particles = []
    for index in range(atmosphere.count):
        base_x, base_y, fade = _scatter(index, atmosphere.count, hero)
        dx, dy, alpha_scale = _motion(
            atmosphere.kind, index, now_ms, reduced_motion
        )
        alpha = round(80 * fade * fade * alpha_scale)
        alpha = max(0, min(MAX_PARTICLE_ALPHA, alpha))
        if alpha <= 0:
            continue
        # Spores/aether read soft and round; embers/snow are specks.
        radius = 2 if atmosphere.kind in ("spores", "aether") else 1
        if index % 5 == 0:
            radius += 1
        particles.append(
            (base_x + dx, base_y + dy, alpha, radius, atmosphere.color)
        )
    return tuple(particles)


def color_grade(biome_key: str) -> tuple[Color, int]:
    """(overlay color, alpha) grading the board for ``biome_key``.

    Alpha is capped at MAX_GRADE_ALPHA so the grade tints tiles
    without ever washing out enemies or markers (which draw above
    it anyway); the Stone Crypt is neutral.
    """
    atmosphere = atmosphere_for_biome(biome_key)
    return atmosphere.grade_color, min(
        atmosphere.grade_alpha, MAX_GRADE_ALPHA
    )
