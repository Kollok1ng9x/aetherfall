"""Per-biome weather visuals (presentation only).

Pure and headless (no pygame import), like the rest of ``core/``.
Each biome below the Stone Crypt has its own weather, distinct in
*shape* from the ambient particle layer (``core/ambient.py``) so
the two never blur together:

* Mossy Depths — rain drips: short falling streaks that land as
  expanding splash rings on the stone.
* Ember Halls — ash fall: pale grey flakes (a few still warm)
  drifting down and sideways, unlike the rising orange embers.
  Layered over it, the Ashfall: slow warm-grey motes that drift
  more sideways than down, hanging in the air of the halls (and
  their Pyreheart endgame return, which shares the key). The
  flakes are untouched — the motes are appended after them, so
  every pre-Ashfall mark is byte-identical.
* Frost Vault — frost breath: a periodic exhale of soft puffs
  from the hero, over low mist wisps hugging the floor.
* Aether Deep — aurora: slow wavy ribbons of teal/violet light
  overhead, clipped to visible tiles by the renderer.
* Stone Crypt — none; the original dust-mote look is unchanged.

Placement is a hash of the mark index around the hero (no RNG
stream is consumed, so seeds/spawns/saves never shift), the
caller draws only marks on visible tiles with torch lighting on
(so weather never marks unseen layout), and everything sits
below torches/entities/telegraphs/markers in the draw order.
Alpha is hard-capped per kind and scaled by the
effects-intensity setting (50% halves it, 0% removes the whole
layer). Reduced motion freezes every cycle at a fixed phase and
dims it — weather remains as a still, faint dressing with no
falling, drifting, pulsing, or flashing (all periods are slow,
well under 1 Hz, even in full motion).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

Color = tuple[int, int, int]

# Weather reaches about as far as the ambient particles: the
# torchlit area around the hero, never the whole board.
WEATHER_RADIUS_TILES = 6.5
# Aurora ribbons span a little wider than the particle disc;
# the renderer clips each segment to visible tiles.
AURORA_SPAN_TILES = 7.0
AURORA_SEGMENTS = 28

# Hard alpha caps per mark kind so weather can never compete
# with entities, telegraphs, or markers drawn above it.
MAX_ALPHA = {
    "drip_streak": 150,
    "splash_ring": 95,
    "ash_flake": 132,
    "ash_mote": 96,
    "breath_puff": 82,
    "mist_wisp": 40,
    "aurora_band": 48,
}
MAX_WEATHER_ALPHA = max(MAX_ALPHA.values())

# Reduced motion keeps the dressing but still and fainter.
_REDUCED_ALPHA_SCALE = 0.65


@dataclass(frozen=True)
class WeatherProfile:
    """One biome's weather kind, mark count, and base color."""

    biome_key: str
    kind: str  # "none" | "rain_drips" | "ash_fall" |
    #            "frost_breath" | "aurora"
    count: int
    color: Color


PROFILES: tuple[WeatherProfile, ...] = (
    WeatherProfile(
        biome_key="stone_crypt", kind="none", count=0,
        color=(255, 226, 170),
    ),
    WeatherProfile(
        biome_key="mossy_depths", kind="rain_drips", count=26,
        color=(170, 215, 235),
    ),
    WeatherProfile(
        biome_key="ember_halls", kind="ash_fall", count=30,
        color=(218, 212, 206),
    ),
    WeatherProfile(
        biome_key="frost_vault", kind="frost_breath", count=10,
        color=(225, 240, 250),
    ),
    WeatherProfile(
        biome_key="aether_deep", kind="aurora", count=3,
        color=(90, 230, 200),
    ),
)

_BY_KEY = {profile.biome_key: profile for profile in PROFILES}

# Cooling-ash tint for every fifth flake; aurora ribbon colors
# alternate teal / violet / pale green down the stack.
_ASH_WARM = (214, 172, 138)

# The Ashfall: a second, slower mote layer over the Ember Halls'
# ash fall. It binds by biome key like every other weather, so
# the Pyreheart Halls (the endgame return of the same key) get it
# too, and no other biome's marks change. Warm grey motes, every
# sixth still glowing faintly from the coals below.
ASHFALL_BIOME_KEY = "ember_halls"
ASHFALL_COUNT = 18
_ASHFALL_BASE = (208, 192, 174)
_ASHFALL_GLOW = (238, 164, 108)
_AURORA_COLORS: tuple[Color, ...] = (
    (90, 230, 200),
    (172, 132, 255),
    (140, 240, 170),
)


def weather_profile(biome_key: str) -> WeatherProfile:
    """The weather profile for a biome key; unknown gets none."""
    return _BY_KEY.get(biome_key, PROFILES[0])


def weather_strength(
    intensity: object = 100,
    *,
    reduced_motion: bool = False,
) -> float:
    """Weather strength 0..1 from the effects-intensity setting.

    0 removes the layer, 50 halves it. Reduced motion does not
    zero the strength — it freezes and dims instead (the
    dust-mote / wet-floor convention), so the parameter is
    accepted for a uniform call shape.
    """
    del reduced_motion  # freezes/dims, not brightness (see above)
    return normalize_effects_intensity(intensity) / 100.0


@dataclass(frozen=True)
class WeatherMark:
    """One weather mark for one frame, in board tile units.

    ``x``/``y`` is the mark centre (fractional tiles). ``size``
    is per kind: drip streak length, splash/mist horizontal
    radius, ash flake or mote radius, breath puff radius, or
    aurora wave amplitude — all in tiles. ``phase`` is the
    mark's 0..1 cycle phase (ash uses it as flake rotation). ``alpha``
    is already intensity-scaled and capped.
    """

    kind: str
    x: float
    y: float
    alpha: int
    size: float
    phase: float
    color: Color


def _hash01(index: int, salt: int) -> float:
    """Deterministic 0..1 hash of a mark index + salt."""
    value = (index * 2654435761 + salt * 1442695041) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 0xFFFF) / 0xFFFF


def _scatter(index: int, count: int, hero: tuple[int, int]):
    """Golden-angle disc scatter around the hero (as ambient)."""
    angle = index * 2.399963
    radius = WEATHER_RADIUS_TILES * math.sqrt((index + 0.5) / count)
    jitter = _hash01(index, 11) - 0.5
    base_x = hero[0] + 0.5 + math.cos(angle) * radius + jitter * 0.8
    base_y = hero[1] + 0.5 + math.sin(angle) * radius - jitter * 0.8
    fade = max(0.0, 1.0 - radius / WEATHER_RADIUS_TILES)
    return base_x, base_y, fade


def _alpha(kind: str, scale: float, strength: float,
           reduced_motion: bool) -> int:
    """Capped, scaled alpha for one mark (0 = do not draw)."""
    if reduced_motion:
        scale *= _REDUCED_ALPHA_SCALE
    alpha = round(MAX_ALPHA[kind] * strength * scale)
    return max(0, min(MAX_ALPHA[kind], alpha))


def _rain_marks(profile, hero, t, strength, reduced_motion):
    marks = []
    for index in range(profile.count):
        base_x, landing_y, fade = _scatter(index, profile.count, hero)
        # Each drip falls on its own slow cycle (0.9-1.4s),
        # phase-offset by hash so the room never drips in sync.
        period = 0.9 + 0.5 * _hash01(index, 21)
        phase = (t / period + _hash01(index, 22)) % 1.0
        fall = 1.1  # tiles travelled per cycle
        y = landing_y - (1.0 - phase) * fall
        # Streak fades in, brightens as it falls, and hands off
        # to the splash ring in the last fifth of the cycle.
        streak_scale = (0.35 + 0.65 * fade) * math.sin(math.pi * min(1.0, phase * 1.15))
        alpha = _alpha(
            "drip_streak", streak_scale, strength, reduced_motion
        )
        if alpha > 0:
            marks.append(WeatherMark(
                kind="drip_streak", x=base_x, y=y, alpha=alpha,
                size=0.42 + 0.20 * phase, phase=phase,
                color=profile.color,
            ))
        if phase >= 0.82:
            splash = (phase - 0.82) / 0.18
            alpha = _alpha(
                "splash_ring", (0.35 + 0.65 * fade) * (1.0 - splash),
                strength, reduced_motion,
            )
            if alpha > 0:
                marks.append(WeatherMark(
                    kind="splash_ring", x=base_x, y=landing_y,
                    alpha=alpha, size=0.10 + 0.26 * splash,
                    phase=splash, color=profile.color,
                ))
    return marks


def _ash_marks(profile, hero, t, strength, reduced_motion):
    marks = []
    for index in range(profile.count):
        base_x, base_y, fade = _scatter(index, profile.count, hero)
        # Ash sinks slowly (6-9s per 2.4-tile column) and
        # sways sideways; wrap keeps flakes near their scatter
        # point so the disc around the hero stays even.
        period = 6.0 + 3.0 * _hash01(index, 31)
        phase = (t / period + _hash01(index, 32)) % 1.0
        y = base_y - 1.2 + phase * 2.4
        x = base_x + 0.22 * math.sin(
            t * 0.5 + index * 1.7
        ) if not reduced_motion else base_x
        edge_fade = math.sin(math.pi * phase)
        alpha = _alpha(
            "ash_flake", (0.4 + 0.6 * fade) * (0.35 + 0.65 * edge_fade),
            strength, reduced_motion,
        )
        if alpha <= 0:
            continue
        marks.append(WeatherMark(
            kind="ash_flake", x=x, y=y, alpha=alpha,
            size=0.09 + 0.07 * _hash01(index, 33),
            # Rotation for the renderer; frozen when reduced
            # because t is pinned at 0 upstream.
            phase=(t * 0.08 + _hash01(index, 34)) % 1.0,
            color=_ASH_WARM if index % 5 == 4 else profile.color,
        ))
    return marks


def _ashfall_motes(hero, t, strength, reduced_motion):
    """Drifting ash motes for the Ashfall layer (Ember Halls).

    Motes hang in the air: over one slow cycle (11-17s) each
    drifts sideways up to a tile and sinks only a little,
    swelling and thinning as it goes — ash that has forgotten
    how to land, distinct from the ash fall's sinking flakes.
    """
    marks = []
    for index in range(ASHFALL_COUNT):
        base_x, base_y, fade = _scatter(index, ASHFALL_COUNT, hero)
        # Motes drift up to a tile sideways, so their scatter
        # disc is pulled in — drift included, they stay inside
        # the same radius every other weather keeps.
        base_x = hero[0] + 0.5 + (base_x - hero[0] - 0.5) * 0.8
        base_y = hero[1] + 0.5 + (base_y - hero[1] - 0.5) * 0.8
        period = 11.0 + 6.0 * _hash01(index, 51)
        phase = (t / period + _hash01(index, 52)) % 1.0
        swing = math.sin(phase * 2.0 * math.pi)
        x = base_x + 0.9 * swing
        y = base_y - 0.3 + phase * 0.6
        envelope = 0.45 + 0.55 * math.sin(math.pi * phase)
        alpha = _alpha(
            "ash_mote", (0.4 + 0.6 * fade) * envelope,
            strength, reduced_motion,
        )
        if alpha <= 0:
            continue
        marks.append(WeatherMark(
            kind="ash_mote", x=x, y=y, alpha=alpha,
            size=0.035 + 0.035 * _hash01(index, 53),
            # Slow spin for the renderer, as with the flakes.
            phase=(t * 0.05 + _hash01(index, 54)) % 1.0,
            color=(
                _ASHFALL_GLOW if index % 6 == 5 else _ASHFALL_BASE
            ),
        ))
    return marks


def _frost_marks(profile, hero, t, strength, reduced_motion):
    marks = []
    # Low mist wisps: wide, faint ellipses drifting slowly
    # across the floor around the hero.
    for index in range(profile.count):
        base_x, base_y, fade = _scatter(index, profile.count, hero)
        drift = (
            0.35 * math.sin(t * 0.22 + index * 2.3)
            if not reduced_motion else 0.0
        )
        breathe = (
            0.75 + 0.25 * math.sin(t * 0.4 + index * 1.9)
            if not reduced_motion else 0.85
        )
        alpha = _alpha(
            "mist_wisp", (0.35 + 0.65 * fade) * breathe, strength, reduced_motion
        )
        if alpha > 0:
            marks.append(WeatherMark(
                kind="mist_wisp", x=base_x + drift, y=base_y + 0.25,
                alpha=alpha,
                size=0.7 + 0.5 * _hash01(index, 41),
                phase=_hash01(index, 42), color=profile.color,
            ))
    # Frost breath: one exhale every 3.6s — three puffs leave
    # the hero's head, drifting up-right, growing and thinning.
    # The rest of the cycle is the inhale (nothing drawn).
    # Reduced motion holds one faint, still puff instead.
    if reduced_motion:
        puffs = [(0.45, 0.8)]
    else:
        cycle = (t % 3.6) / 3.6
        puffs = []
        for puff in range(3):
            progress = (cycle - puff * 0.07) / 0.5
            if 0.0 <= progress <= 1.0:
                puffs.append((progress, 1.0 - puff * 0.18))
    for progress, weight in puffs:
        alpha = _alpha(
            "breath_puff",
            weight * math.sin(math.pi * min(1.0, progress * 1.1)),
            strength, reduced_motion,
        )
        if alpha <= 0:
            continue
        marks.append(WeatherMark(
            kind="breath_puff",
            x=hero[0] + 0.72 + 0.55 * progress,
            y=hero[1] + 0.28 - 0.30 * progress,
            alpha=alpha, size=0.18 + 0.30 * progress,
            phase=progress, color=profile.color,
        ))
    return marks


def _aurora_marks(profile, hero, t, strength, reduced_motion):
    marks = []
    for index in range(profile.count):
        # Ribbons stack above and across the hero, brightest
        # nearest the top of the torchlight. The wave phase
        # crawls (a full cycle in ~25s); reduced motion pins
        # t at 0 upstream, so the ribbons hang still.
        alpha = _alpha(
            "aurora_band", 1.0 - index * 0.22,
            strength, reduced_motion,
        )
        if alpha <= 0:
            continue
        marks.append(WeatherMark(
            kind="aurora_band",
            x=hero[0] + 0.5,
            y=hero[1] + 0.5 - 3.4 + index * 1.5,
            alpha=alpha,
            size=0.34 - index * 0.06,  # wave amplitude, tiles
            phase=(t / 25.0 + index * 0.37) % 1.0,
            color=_AURORA_COLORS[index % len(_AURORA_COLORS)],
        ))
    return marks


_BUILDERS = {
    "rain_drips": _rain_marks,
    "ash_fall": _ash_marks,
    "frost_breath": _frost_marks,
    "aurora": _aurora_marks,
}


def weather_marks(
    biome_key: str,
    now_ms: int,
    hero: tuple[int, int],
    *,
    reduced_motion: bool = False,
    intensity: object = 100,
) -> tuple[WeatherMark, ...]:
    """Weather marks around the hero for ``biome_key``.

    Deterministic in (biome, now_ms, hero, settings): same
    inputs, same marks, on every machine. The Stone Crypt (and
    unknown keys) resolve to no marks at all, and intensity 0
    removes the layer. Reduced motion pins the clock at 0 —
    every cycle freezes at its hash phase — and dims the
    result, so the frame is identical at any ``now_ms``.

    The Ember Halls additionally carry the Ashfall mote layer,
    appended after the ash-fall flakes; every other biome's
    marks are exactly what they were before the layer existed.
    Weather is derived from the biome key alone — it is never
    stored in a save.
    """
    strength = weather_strength(
        intensity, reduced_motion=reduced_motion
    )
    if strength <= 0.0:
        return ()
    profile = weather_profile(biome_key)
    builder = _BUILDERS.get(profile.kind)
    if builder is None:
        return ()
    t = 0.0 if reduced_motion else now_ms / 1000.0
    marks = builder(profile, hero, t, strength, reduced_motion)
    if biome_key == ASHFALL_BIOME_KEY:
        marks = marks + _ashfall_motes(
            hero, t, strength, reduced_motion
        )
    return tuple(marks)


def aurora_points(
    mark: WeatherMark,
    *,
    span: float = AURORA_SPAN_TILES,
    segments: int = AURORA_SEGMENTS,
) -> tuple[tuple[float, float], ...]:
    """Polyline points (tile units) for one aurora ribbon.

    A slow double sine around the band's base line, centred on
    the hero (``mark.x``). Pure geometry so the renderer only
    clips segments to visible tiles and strokes them.
    """
    points = []
    for step in range(segments + 1):
        offset = -span + 2.0 * span * step / segments
        wave = (
            math.sin(offset * 0.85 + mark.phase * 6.283185307)
            + 0.45 * math.sin(offset * 1.9 - mark.phase * 6.283185307)
        )
        # Taper the wave at the ribbon ends so it settles into
        # the dark instead of ending mid-swing.
        taper = max(0.0, 1.0 - (offset / span) ** 2)
        points.append((
            mark.x + offset,
            mark.y + mark.size * wave * taper,
        ))
    return tuple(points)
