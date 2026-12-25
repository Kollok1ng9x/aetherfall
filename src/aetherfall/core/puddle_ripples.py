"""Puddle / wet-tile ripples: expanding rings on standing water.

Pure and headless (no pygame import), like the rest of ``core/``.
Presentation only: which tiles are wet and when a ring expands are
deterministic hashes of the tile, level seed, biome, and depth —
no RNG stream is consumed, nothing is saved, and gameplay, FOV,
spawns, and saves can never shift because a ripple exists.
``puddle_ripples_render.py`` draws what
:func:`resolve_puddle_ripples` resolves, over the room dressing
and single-tile decor, under entities and telegraphs.

Wet tiles come from three coordinated sources, strongest first:

* ``puddle_patch`` floor patches from ``core/room_decor.py`` —
  the pooled water already drawn on the floor ripples in place.
* Single-tile ``puddle`` decor from ``core/room_features.py``
  (the caller passes those tiles as ``extra_puddle_tiles``).
* Sparse hash-placed *damp* floor tiles, so biomes without
  puddle patches still glisten occasionally. Density is
  biome-weighted (mossy depths wettest, ember halls almost dry)
  and rises a little with depth wear, hard-capped per floor.
  Damp tiles never land on claimed tiles (the caller excludes
  stairs/shrines/doors/torches/rugs) or on a non-puddle floor
  patch, so a ripple never rings over ash, frost, or cloth.

Safety/readability rules, matching the light-shaft layer:

* Only *visible* wet tiles ripple, so a ring can never mark or
  reveal unseen layout; explored memory stays still.
* Rings stay inside their tile (max radius < half a tile,
  flattened like water seen at the pseudo-3D angle), alpha is
  hard-capped, and both follow the effects-intensity setting:
  50% halves the alpha, 0% removes ripples entirely. They draw
  below entities/telegraphs/markers, so the grid always wins.
* Reduced motion stills the expansion: each wet tile shows one
  faint static ring instead of a growing one, the same
  still-don't-remove convention as dust motes and light shafts.
* The shapes fallback and high-contrast palette draw nothing
  (the renderer guards on mode/palette). Identity is the ring
  *shape*, never color alone, so the colorblind palette — which
  remaps the tint — loses nothing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity
from aetherfall.core.map_gen import FLOOR
from aetherfall.core.room_decor import PATCH_PUDDLE
from aetherfall.core.tile_texture import depth_wear

Point = tuple[int, int]

WET_PUDDLE = "puddle"  # standing water: patch or single-tile decor
WET_DAMP = "damp"  # hash-placed glistening floor
WET_KINDS = (WET_PUDDLE, WET_DAMP)

# Hard caps so ripples can never compete with entities,
# telegraphs, or markers drawn above them.
MAX_RIPPLE_ALPHA = 130
MAX_RIPPLES = 24  # rings per frame (two per drop)
MAX_DAMP_TILES = 36  # hash-placed damp tiles per floor

# One drop per wet tile per cycle: a hash-varied period with a
# short active window, so a puddle rings occasionally and then
# rests — never a metronome, never all tiles in lockstep.
_MIN_PERIOD_MS = 2_600
_PERIOD_SPAN_MS = 2_600
_ACTIVE_MS = 1_150
_INNER_DELAY_MS = 260  # trailing ring follows the outer one

# Ring geometry in tile units. Flattened (ry < rx) to match the
# pseudo-3D floor plane, and capped inside the tile so a ring
# never crosses into a neighbouring tile's glyph or marker.
_MIN_RADIUS_X = 0.07
_MAX_RADIUS_X = 0.43
_FLATTEN = 0.55
_STATIC_RADIUS_X = 0.30  # reduced-motion ring
_STATIC_ALPHA_FRACTION = 0.38

# Damp-tile density per floor tile, by biome: the mossy depths
# drip, the frost vault weeps meltwater, the ember halls are
# baked nearly dry. Unknown biomes get the crypt's damp stone.
_DAMP_DENSITY: dict[str, float] = {
    "stone_crypt": 0.025,
    "mossy_depths": 0.060,
    "ember_halls": 0.005,
    "frost_vault": 0.040,
    "aether_deep": 0.020,
}

_BIOME_SALT = {
    "stone_crypt": 0xE001,
    "mossy_depths": 0xE002,
    "ember_halls": 0xE003,
    "frost_vault": 0xE004,
    "aether_deep": 0xE005,
}


@dataclass(frozen=True)
class WetTile:
    """One tile that can ripple, and how strongly.

    ``kind`` is ``WET_PUDDLE`` (standing water, strength 1) or
    ``WET_DAMP`` (glistening floor, fainter). The renderer gives
    damp tiles a faint sheen under the ring; puddle tiles already
    have their pooled-water drawing underneath.
    """

    position: Point
    kind: str
    strength: float


@dataclass(frozen=True)
class PuddleRipple:
    """One resolved ring for one frame, in board tile coordinates.

    ``center_x``/``center_y`` are fractional (hash-offset inside
    the tile, clear of the edges), ``radius_x``/``radius_y`` the
    flattened ellipse radii in tiles, ``alpha`` already
    intensity-scaled and capped, ``progress`` 0..1 through the
    expansion (0.5 for the reduced-motion static ring), and
    ``ring`` 0 for the outer ring, 1 for the trailing inner one.
    """

    tile: Point
    kind: str
    center_x: float
    center_y: float
    radius_x: float
    radius_y: float
    alpha: int
    progress: float
    ring: int


def ripple_strength(
    intensity: object = 100,
    *,
    reduced_motion: bool = False,
) -> float:
    """Ripple strength 0..1 from the effects-intensity setting.

    The flash/intensity preference owns brightness: 0 removes
    ripples, 50 halves them. Reduced motion does not zero the
    strength — it stills the expansion instead (the dust-mote /
    light-shaft convention) — so the parameter is accepted for a
    uniform call shape and deliberately does not change strength.
    """
    del reduced_motion  # stills motion, not brightness (see above)
    return normalize_effects_intensity(intensity) / 100.0


def damp_density(biome_key: str, depth: int) -> float:
    """Probability a bare floor tile is damp, capped and biome-led.

    Rises slightly with depth wear (deeper floors weep more),
    mirroring ``tile_texture`` weathering, but the biome ordering
    never inverts: ember halls stay drier than the crypt at any
    depth.
    """
    base = _DAMP_DENSITY.get(biome_key, _DAMP_DENSITY["stone_crypt"])
    return min(0.09, base * (1.0 + 0.5 * depth_wear(depth)))


def _mix(value: int) -> int:
    """32-bit integer avalanche (murmur-style finalizer)."""
    value &= 0xFFFFFFFF
    value ^= value >> 16
    value = (value * 0x7FEB352D) & 0xFFFFFFFF
    value ^= value >> 15
    value = (value * 0x846CA68B) & 0xFFFFFFFF
    value ^= value >> 16
    return value


def _hash(seed: int, x: int, y: int, salt: int) -> int:
    return _mix(
        seed * 2654435761
        + x * 374761393
        + y * 668265263
        + salt * 1442695041
    )


def _unit(hashed: int) -> float:
    """Hash -> float in [0, 1)."""
    return (hashed >> 8) / float(1 << 24)


def _hash01(x: int, y: int, salt: int) -> float:
    """Deterministic 0..1 hash of a tile + salt (no RNG stream)."""
    return _unit(_hash(0, x, y, salt))


def wet_tiles(
    patches=(),
    *,
    grid=None,
    seed: int = 0,
    biome_key: str = "stone_crypt",
    depth: int = 1,
    excluded=(),
    extra_puddle_tiles=(),
) -> tuple[WetTile, ...]:
    """All wet tiles for one floor, deterministically, sorted.

    ``patches`` are ``core.room_decor.FloorPatch`` objects: their
    ``puddle_patch`` tiles are standing water, and their other
    tiles are kept dry (no damp over ash/frost/rubble). ``grid``
    (0 = floor) enables hash-placed damp tiles; without it only
    the explicit puddle sources are returned. ``excluded`` tiles
    never turn damp (stairs, shrines, doors, torches, rugs, and
    existing decor stay readable), but explicit puddle sources
    are honoured even if excluded — the caller claimed them
    *because* they are puddles. The same inputs always yield the
    same tiles; no RNG stream is consumed and nothing is saved.
    """
    depth = max(1, depth)
    wet: dict[Point, WetTile] = {}
    patch_tiles: set[Point] = set()
    for patch in patches:
        patch_tiles.update(patch.tiles)
        if patch.kind == PATCH_PUDDLE:
            for position in patch.tiles:
                wet[position] = WetTile(position, WET_PUDDLE, 1.0)
    for position in extra_puddle_tiles:
        wet[position] = WetTile(position, WET_PUDDLE, 1.0)
    if grid is not None:
        blocked = set(excluded) | patch_tiles | set(wet)
        density = damp_density(biome_key, depth)
        salt = _BIOME_SALT.get(biome_key, 0xE001) + depth * 131
        damp: list[tuple[int, Point]] = []
        for y, row in enumerate(grid):
            for x, tile_value in enumerate(row):
                if tile_value != FLOOR or (x, y) in blocked:
                    continue
                hashed = _hash(seed, x, y, salt)
                if _unit(hashed) < density:
                    damp.append((hashed, (x, y)))
        # Cap by hash rank, not position, so a huge floor keeps a
        # spread of damp tiles instead of a wet north-west corner.
        damp.sort()
        for hashed, position in damp[:MAX_DAMP_TILES]:
            strength = 0.55 + 0.25 * _unit(_mix(hashed ^ 0xDA99))
            wet[position] = WetTile(
                position, WET_DAMP, round(strength, 4)
            )
    return tuple(wet[position] for position in sorted(wet))


def _coerce(item) -> WetTile:
    """Accept a WetTile or a bare tile (treated as standing water)."""
    if isinstance(item, WetTile):
        return item
    return WetTile((item[0], item[1]), WET_PUDDLE, 1.0)


def _center(tile: Point) -> tuple[float, float]:
    """Drop centre inside the tile, hash-offset clear of the edges.

    The x band (0.44..0.56) is tighter than y (0.38..0.62)
    because the flattened ring is wider than tall: even the
    widest ring (radius_x 0.43) stays inside the tile.
    """
    return (
        tile[0] + 0.44 + 0.12 * _hash01(tile[0], tile[1], 61),
        tile[1] + 0.38 + 0.24 * _hash01(tile[0], tile[1], 67),
    )


def _ring(
    wet: WetTile,
    progress: float,
    ring: int,
    *,
    strength: float,
) -> PuddleRipple | None:
    """One expanding ring at ``progress``; None once faded out."""
    if not 0.0 <= progress <= 1.0:
        return None
    # Ease-out expansion (fast birth, slow settle) with a
    # sine alpha envelope, so rings melt in and out instead of
    # popping at either end of the drop.
    eased = 1.0 - (1.0 - progress) ** 2
    radius_x = _MIN_RADIUS_X + (_MAX_RADIUS_X - _MIN_RADIUS_X) * eased
    envelope = math.sin(math.pi * progress) ** 0.8
    alpha = round(
        MAX_RIPPLE_ALPHA
        * wet.strength
        * strength
        * envelope
        * (1.0 if ring == 0 else 0.55)
    )
    if alpha <= 2:
        return None
    center_x, center_y = _center(wet.position)
    return PuddleRipple(
        tile=wet.position,
        kind=wet.kind,
        center_x=round(center_x, 4),
        center_y=round(center_y, 4),
        radius_x=round(radius_x, 4),
        radius_y=round(radius_x * _FLATTEN, 4),
        alpha=min(MAX_RIPPLE_ALPHA, alpha),
        progress=round(progress, 4),
        ring=ring,
    )


def _static_ring(wet: WetTile, *, strength: float) -> PuddleRipple | None:
    """The reduced-motion ring: one faint, still ellipse per tile."""
    alpha = round(
        MAX_RIPPLE_ALPHA
        * _STATIC_ALPHA_FRACTION
        * wet.strength
        * strength
    )
    if alpha <= 2:
        return None
    center_x, center_y = _center(wet.position)
    return PuddleRipple(
        tile=wet.position,
        kind=wet.kind,
        center_x=round(center_x, 4),
        center_y=round(center_y, 4),
        radius_x=_STATIC_RADIUS_X,
        radius_y=round(_STATIC_RADIUS_X * _FLATTEN, 4),
        alpha=min(MAX_RIPPLE_ALPHA, alpha),
        progress=0.5,
        ring=0,
    )


def resolve_puddle_ripples(
    wet,
    visible,
    now_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
    grid=None,
) -> tuple[PuddleRipple, ...]:
    """All ripple rings for one frame, from visible wet tiles only.

    ``wet`` is :func:`wet_tiles` output (bare tiles are accepted
    and treated as standing water), ``visible`` the currently
    visible tile set, and ``now_ms`` the animation clock. Each
    tile drops on its own hash-varied cycle, so rings appear
    occasionally and out of lockstep; the same frame always
    resolves identically. Intensity 0 resolves to no rings at
    all, reduced motion to one static faint ring per tile. When
    more drops are active than the cap allows, the brightest
    survive (tile order breaks ties), so the cap never biases
    toward one corner of the room. ``grid``, when given, also
    drops wet tiles that are not floor (ragged/solid safety).
    """
    strength = ripple_strength(intensity, reduced_motion=reduced_motion)
    if strength <= 0.0:
        return ()
    # Dedupe by tile, standing water winning over damp.
    by_tile: dict[Point, WetTile] = {}
    for item in wet:
        tile = _coerce(item)
        existing = by_tile.get(tile.position)
        if existing is None or tile.strength > existing.strength:
            by_tile[tile.position] = tile
    candidates = []
    for position in sorted(by_tile):
        if position not in visible:
            continue
        if grid is not None:
            x, y = position
            if not (0 <= y < len(grid)) or not (0 <= x < len(grid[y])):
                continue
            if grid[y][x] != FLOOR:
                continue
        candidates.append(by_tile[position])

    drops: list[tuple[int, Point, tuple[PuddleRipple, ...]]] = []
    for tile in candidates:
        if reduced_motion:
            ring = _static_ring(tile, strength=strength)
            if ring is not None:
                drops.append((ring.alpha, tile.position, (ring,)))
            continue
        period = _MIN_PERIOD_MS + round(
            _PERIOD_SPAN_MS * _hash01(tile.position[0], tile.position[1], 71)
        )
        offset = round(
            period * _hash01(tile.position[0], tile.position[1], 73)
        )
        local = (now_ms + offset) % period
        if local > _ACTIVE_MS:
            continue  # resting between drops
        rings = tuple(
            ring
            for ring in (
                _ring(tile, local / _ACTIVE_MS, 0, strength=strength),
                _ring(
                    tile,
                    (local - _INNER_DELAY_MS) / _ACTIVE_MS,
                    1,
                    strength=strength,
                ),
            )
            if ring is not None
        )
        if rings:
            drops.append(
                (max(r.alpha for r in rings), tile.position, rings)
            )

    # Brightest drops survive the cap; output in tile order so a
    # frame is a deterministic function of its inputs.
    drops.sort(key=lambda drop: (-drop[0], drop[1]))
    kept = drops[: MAX_RIPPLES // 2] if not reduced_motion else drops[:MAX_RIPPLES]
    ripples = [ring for _alpha, _tile, rings in kept for ring in rings]
    ripples.sort(key=lambda ring: (ring.tile, ring.ring))
    return tuple(ripples[:MAX_RIPPLES])
