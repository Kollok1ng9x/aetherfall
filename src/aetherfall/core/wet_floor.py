"""Wet-floor sheen and specular reflections (presentation only).

Pure and headless (no pygame import), like the rest of ``core/``.
Some floor tiles are damp: a deterministic hash of the tile, the
level seed, and the depth decides which ones, with a per-biome
density (the Mossy Depths drip, the Ember Halls are nearly dry,
the Frost Vault glazes) that grows slowly as the descent deepens.
No RNG stream is consumed, nothing is saved, and gameplay, FOV,
spawns, and saves can never shift because a tile looks wet.

Two layers, both resolved here and drawn by
``wet_floor_render`` above the floor (and room dressing) but
below torches, entities, telegraphs, and markers:

* ``wet_tiles`` — damp tiles as either a shallow ``puddle``
  (a flat ellipse with a pale rim) or a ``sheen`` (short broken
  horizontal streaks). Shape, not color alone, tells them apart,
  so the colorblind palette loses nothing. Only *visible* floor
  tiles resolve, excluded tiles (stairs, shrines, doors, traps,
  items, decor) stay dry, and every ellipse is inset inside its
  own tile, so sheen can never spill onto a wall, a marker, or
  unseen layout.
* ``reflection_streaks`` — where a hero, enemy, or wall torch
  stands near damp stone, its light smears downward across the
  wet tile as broken horizontal ripple segments in the source's
  own (palette-resolved) color. A streak exists only on a wet,
  visible floor tile, so reflections never mark unseen layout
  or invent a second copy of an entity.

Safety/readability rules, matching the light-shaft layer: alpha
is hard-capped and scaled by the effects-intensity setting
(50% halves it, 0% removes the whole layer); reduced motion
stills the shimmer/ripple at its steady mean rather than
removing the damp stone; the shapes fallback and high-contrast
palette draw nothing (the renderer guards on mode/palette).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

Point = tuple[int, int]
Color = tuple[int, int, int]

# Hard caps so sheen can never compete with entities, telegraphs,
# or markers drawn above it, or wash out the 24px grid.
MAX_PUDDLE_ALPHA = 54
MAX_STREAK_ALPHA = 96
MAX_REFLECTIONS = 24
# A reflection reaches at most this many tiles below its source
# (torches hang on walls, so their smear falls further).
_ENTITY_REACH = 1
_TORCH_REACH = 3
# Ripple segments per streak: broken, never a solid mirror bar.
SEGMENTS_PER_STREAK = 4


@dataclass(frozen=True)
class WetnessProfile:
    """One biome's dampness: how many tiles, and how glossy."""

    biome_key: str
    density: float  # fraction of eligible floor tiles that are damp
    gloss: float  # 0..1 specular strength multiplier


# Density by biome: moss drips, ember dries out, frost glazes,
# aether condenses, the crypt is merely damp. Unknown keys fall
# back to the crypt, like the ambient atmosphere table.
PROFILES: tuple[WetnessProfile, ...] = (
    WetnessProfile(biome_key="stone_crypt", density=0.11, gloss=0.8),
    WetnessProfile(biome_key="mossy_depths", density=0.23, gloss=1.0),
    WetnessProfile(biome_key="ember_halls", density=0.04, gloss=0.55),
    WetnessProfile(biome_key="frost_vault", density=0.17, gloss=1.0),
    WetnessProfile(biome_key="aether_deep", density=0.15, gloss=0.9),
)

_BY_KEY = {profile.biome_key: profile for profile in PROFILES}


def wetness_profile(biome_key: str) -> WetnessProfile:
    """The wetness profile for a biome key; unknown gets the crypt's."""
    return _BY_KEY.get(biome_key, PROFILES[0])


def depth_factor(depth: int) -> float:
    """Dampness multiplier for a 1-based depth, capped at 1.5x.

    Deeper floors are wetter (groundwater, condensation) within
    every biome, but the cap keeps even depth 50 from turning
    the whole board into a mirror.
    """
    return 1.0 + min(0.5, max(0, depth - 1) * 0.03)


def wet_strength(
    intensity: object = 100,
    *,
    reduced_motion: bool = False,
) -> float:
    """Sheen strength 0..1 from the effects-intensity setting.

    0 removes the layer, 50 halves it. Reduced motion does not
    zero the strength — it stills shimmer and ripple instead
    (the dust-mote / light-shaft convention), so the parameter
    is accepted for a uniform call shape.
    """
    del reduced_motion  # stills motion, not brightness (see above)
    return normalize_effects_intensity(intensity) / 100.0


@dataclass(frozen=True)
class WetTile:
    """One damp floor tile for one frame.

    ``radius_x``/``radius_y`` are ellipse radii in tile units,
    always inset within the tile. ``alpha`` is already
    intensity-scaled, shimmer-applied, and capped. ``phase`` is
    the tile's stable shimmer phase (0..1) for the renderer.
    """

    position: Point
    kind: str  # "puddle" | "sheen"
    wetness: float  # 0..1, hash-derived depth of the damp
    alpha: int
    radius_x: float
    radius_y: float
    phase: float


@dataclass(frozen=True)
class ReflectionSegment:
    """One broken ripple segment of a streak, in tile units.

    ``dx``/``dy`` offset the segment centre from the streak
    centre; ``half_width`` is its horizontal half-length.
    """

    dx: float
    dy: float
    half_width: float
    alpha: int


@dataclass(frozen=True)
class ReflectionStreak:
    """One source's specular smear across one wet tile.

    ``center`` is in board tile coordinates (fractional), inside
    the wet tile; ``color`` is the source's palette-resolved
    color as passed by the caller, so colorblind/high-contrast
    handling stays with the palette tables.
    """

    kind: str  # "hero" | "enemy" | "torch"
    source: Point
    tile: Point  # the wet tile carrying the streak
    center: tuple[float, float]
    color: Color
    alpha: int  # brightest segment; segments carry their own
    segments: tuple[ReflectionSegment, ...]


def _hash01(x: int, y: int, salt: int) -> float:
    """Deterministic 0..1 hash of a tile + salt (no RNG stream)."""
    value = (
        x * 374761393 + y * 668265263 + salt * 1442695041
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 0xFFFF) / 0xFFFF


def _shimmer(
    phase: float, now_ms: int, *, reduced_motion: bool
) -> float:
    """Gentle specular breathing 0.85..1.0; steady mean if reduced.

    Slow (well under 1 Hz) and shallow, per-tile phase so a room
    of puddles never pulses in lockstep.
    """
    if reduced_motion:
        return 0.925
    wave = math.sin(now_ms / 1400.0 + phase * 6.283185307)
    return 0.925 + 0.075 * wave


def wet_tiles(
    grid,
    visible,
    *,
    biome_key: str,
    depth: int = 1,
    seed: int = 0,
    excluded=(),
    now_ms: int = 0,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> tuple[WetTile, ...]:
    """Damp tiles for one frame, visible floor only.

    Placement is a hash of (tile, seed, depth): the same floor
    is damp in the same places on every visit and every machine,
    a different seed/depth reshuffles it, and no gameplay RNG
    stream is touched. ``excluded`` tiles (markers, decor) stay
    dry. Intensity 0 resolves to no wet tiles at all. Returned
    in sorted tile order so a frame always resolves identically.
    Neighbouring damp tiles pool: a puddle beside other damp
    stone spreads a little wider (still inset in its tile).
    """
    strength = wet_strength(intensity, reduced_motion=reduced_motion)
    if strength <= 0.0:
        return ()
    profile = wetness_profile(biome_key)
    density = min(0.45, profile.density * depth_factor(depth))
    salt = (seed ^ (depth * 0x9E3779B1)) & 0x7FFFFFFF
    excluded_set = set(excluded)
    damp: dict[Point, float] = {}
    for position in sorted(visible):
        x, y = position
        if position in excluded_set:
            continue
        if not (0 <= y < len(grid)) or not (0 <= x < len(grid[y])):
            continue
        if grid[y][x] != 0:
            continue
        roll = _hash01(x, y, salt)
        if roll >= density:
            continue
        # Wetness from a second hash so the wettest tiles are
        # not simply the lowest rolls (which would clump).
        damp[position] = 0.35 + 0.65 * _hash01(x, y, salt + 101)
    tiles = []
    for position in sorted(damp):
        x, y = position
        wetness = damp[position]
        neighbours = sum(
            (x + dx, y + dy) in damp
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        )
        # Deep damp pools into a puddle; shallow damp is sheen.
        kind = "puddle" if wetness >= 0.62 else "sheen"
        spread = 1.0 + 0.07 * neighbours
        radius_x = min(0.46, (0.30 + 0.16 * wetness) * spread)
        radius_y = min(0.30, (0.16 + 0.10 * wetness) * spread)
        phase = _hash01(x, y, salt + 202)
        alpha = round(
            MAX_PUDDLE_ALPHA
            * strength
            * profile.gloss
            * (0.45 + 0.55 * wetness)
            * _shimmer(phase, now_ms, reduced_motion=reduced_motion)
        )
        if alpha <= 0:
            continue
        tiles.append(
            WetTile(
                position=position,
                kind=kind,
                wetness=wetness,
                alpha=min(MAX_PUDDLE_ALPHA, alpha),
                radius_x=radius_x,
                radius_y=radius_y,
                phase=phase,
            )
        )
    return tuple(tiles)


def reflection_streaks(
    sources,
    wet,
    grid,
    visible,
    now_ms: int = 0,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> tuple[ReflectionStreak, ...]:
    """Specular streaks from hero/enemy/torch sources on wet stone.

    ``sources`` is an iterable of ``(kind, position, color)``
    with kind ``"hero"``/``"enemy"``/``"torch"`` and the
    palette-resolved color; unseen sources cast nothing. Each
    source smears onto the nearest wet tiles at or below it
    (its own tile and up to ``_ENTITY_REACH`` rows down for
    fighters, ``_TORCH_REACH`` for wall torches, one column to
    either side), brightest nearest, fading with distance and
    lateral offset. At most ``MAX_REFLECTIONS`` streaks, hero
    first, then torches, then enemies, each in sorted tile
    order. Ripple segments jitter sideways slowly; reduced
    motion holds them at their hash positions.
    """
    strength = wet_strength(intensity, reduced_motion=reduced_motion)
    if strength <= 0.0:
        return ()
    wet_by_tile = {tile.position: tile for tile in wet}
    if not wet_by_tile:
        return ()
    priority = {"hero": 0, "torch": 1, "enemy": 2}
    ordered = sorted(
        (
            (kind, position, color)
            for kind, position, color in sources
            if kind in priority and position in visible
        ),
        key=lambda source: (priority[source[0]], source[1]),
    )
    streaks: list[ReflectionStreak] = []
    for kind, position, color in ordered:
        reach = _TORCH_REACH if kind == "torch" else _ENTITY_REACH
        candidates = []
        for dy in range(reach + 1):
            for dx in (-1, 0, 1):
                tile_position = (position[0] + dx, position[1] + dy)
                tile = wet_by_tile.get(tile_position)
                if tile is None or tile_position not in visible:
                    continue
                if not (0 <= tile_position[1] < len(grid)) or not (
                    0 <= tile_position[0] < len(grid[tile_position[1]])
                ):
                    continue
                if grid[tile_position[1]][tile_position[0]] != 0:
                    continue
                # A fighter's own tile reflects strongest; a
                # torch (on a wall) never has a wet own tile.
                falloff = (1.0 - 0.28 * dy) * (1.0 - 0.35 * abs(dx))
                candidates.append((falloff, tile))
        # Brightest first, at most two tiles per source so one
        # torch cannot paint the whole room.
        candidates.sort(key=lambda item: (-item[0], item[1].position))
        for falloff, tile in candidates[:2]:
            if len(streaks) >= MAX_REFLECTIONS:
                return tuple(streaks)
            base = (
                MAX_STREAK_ALPHA
                * strength
                * falloff
                * (0.5 + 0.5 * tile.wetness)
                * _shimmer(
                    tile.phase, now_ms, reduced_motion=reduced_motion
                )
            )
            if round(base) <= 0:
                continue
            segments = []
            for index in range(SEGMENTS_PER_STREAK):
                salt = 700 + index * 13 + priority[kind] * 300
                jitter = _hash01(
                    tile.position[0], tile.position[1], salt
                ) - 0.5
                if not reduced_motion:
                    jitter += 0.05 * math.sin(
                        now_ms / 900.0 + index * 1.7 + tile.phase * 6.28
                    )
                # Segments stack downward, narrowing and fading
                # like a reflection breaking up on ripples.
                taper = 1.0 - 0.18 * index
                segment_alpha = round(base * taper)
                if segment_alpha <= 0:
                    continue
                segments.append(
                    ReflectionSegment(
                        dx=jitter * 0.22,
                        dy=(index - (SEGMENTS_PER_STREAK - 1) / 2) * 0.13,
                        half_width=min(
                            0.42, tile.radius_x * taper
                        ),
                        alpha=min(MAX_STREAK_ALPHA, segment_alpha),
                    )
                )
            if not segments:
                continue
            streaks.append(
                ReflectionStreak(
                    kind=kind,
                    source=position,
                    tile=tile.position,
                    center=(
                        tile.position[0] + 0.5,
                        tile.position[1] + 0.58,
                    ),
                    color=color,
                    alpha=max(segment.alpha for segment in segments),
                    segments=tuple(segments),
                )
            )
    return tuple(streaks)
