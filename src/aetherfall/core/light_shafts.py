"""Volumetric-style light shafts from wall torches and grates.

Pure and headless (no pygame import), like the rest of ``core/``.
Presentation only: beams are a deterministic function of the
source tile and the animation clock — no RNG stream is consumed
(grate placement uses its own seed stream, exactly like wall
torches), nothing is saved, and gameplay/FOV/spawns can never
shift because a beam exists.

Two sources, told apart by shape and angle, never by color alone
(so the colorblind palette loses nothing):

* Wall torches throw a warm, shallow diagonal beam down into the
  room from the flame, leaning left or right by tile hash.
* Decorative wall grates (slatted vents high on a wall front
  face) drop a cooler, steeper shaft, as if light falls through
  from a floor above.

Safety/readability rules, matching the ambient atmosphere layer:

* The caller passes only *visible* sources, and each beam is
  clipped where its axis would enter an unseen or solid tile, so
  a shaft can never reveal or mark unseen layout. Dust motes
  inside the beam obey the same visible-floor rule.
* Alpha is hard-capped (``MAX_SHAFT_ALPHA``) and scaled by the
  effects-intensity (flash) setting: 50% halves it, 0% removes
  shafts entirely. Beams draw below entities/telegraphs/markers.
* Reduced motion stills everything: the flicker factor becomes
  its steady mean and motes hang at their hash positions instead
  of drifting — the same convention as dust motes and glow, so a
  steady faint beam remains rather than a shimmering one.
* The shapes fallback never draws shafts or grates (the renderer
  guards on mode), and high-contrast suppresses them with the
  rest of torch lighting in ``main.draw``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from functools import lru_cache

from aetherfall.core.effects import normalize_effects_intensity
from aetherfall.core.map_gen import grid_fingerprint

Point = tuple[int, int]
FloatPoint = tuple[float, float]

# Hard caps so beams can never compete with entities, telegraphs,
# or markers drawn above them. Alpha is the additive strength the
# renderer bakes into the beam color (see light_shafts_render).
MAX_SHAFT_ALPHA = 46
MAX_MOTE_ALPHA = 110
MAX_SHAFTS = 8
MAX_GRATES = 4
GRATE_SPACING = 8
MOTES_PER_SHAFT = 7

# Beam geometry in tile units. Torches lean shallow (light thrown
# sideways-down from a flame); grates fall steep (light from
# above). Widths widen along the beam like a soft cone.
_TORCH_LENGTH = 3.4
_TORCH_SLOPE = 0.45  # horizontal tiles per vertical tile
_TORCH_WIDTH = (0.30, 0.95)  # (at source, at end), full width
_GRATE_LENGTH = 4.2
_GRATE_SLOPE = 0.30
_GRATE_WIDTH = (0.55, 0.85)
# A beam clipped shorter than this reads as a smudge; drop it.
_MIN_LENGTH = 0.9
# Axis sampling step for occlusion clipping, in tiles.
_CLIP_STEP = 0.2

# Own RNG stream for grate placement: XORed into the level seed so
# decoration can never shift layout, spawns, items, traps, doors,
# shrines, elites, or wall torches for a seed.
_GRATE_STREAM = 0x6A7E


@dataclass(frozen=True)
class ShaftMote:
    """One dust mote inside a beam, in board tile coordinates."""

    x: float
    y: float
    alpha: int
    radius: int  # px, 1-2


@dataclass(frozen=True)
class LightShaft:
    """One resolved beam for one frame.

    ``polygon``/``core_polygon`` are quad corners in board tile
    coordinates (fractional): the soft outer cone and a narrower,
    brighter core the renderer layers for a feathered edge.
    ``alpha`` is already intensity-scaled and capped.
    """

    source: Point
    kind: str  # "torch" | "grate"
    polygon: tuple[FloatPoint, ...]
    core_polygon: tuple[FloatPoint, ...]
    alpha: int
    motes: tuple[ShaftMote, ...]
    lean: int  # -1 beams down-left, +1 down-right
    length: float  # tiles, after occlusion clipping


def grate_positions(
    grid,
    level_seed: int,
    *,
    exclude=(),
) -> tuple[Point, ...]:
    """Cached wrapper; see :func:`_grate_positions`."""
    return _grate_positions(
        grid_fingerprint(grid), level_seed, frozenset(exclude)
    )


@lru_cache(maxsize=32)
def _grate_positions(grid, level_seed: int, exclude) -> tuple[Point, ...]:
    """Decorative wall-grate tiles for one floor, deterministically.

    Candidates are wall tiles with a floor tile directly below
    (the extruded front face a vent can sit on), minus ``exclude``
    (torches, doors, pillars — the caller knows those). Placement
    draws from its own RNG stream derived from ``level_seed``, so
    it can never shift anything else. Decoration only: callers
    draw grates only on explored tiles (dimmed from memory, shaft
    only while visible), so they never reveal unseen layout. The
    same grid + seed + exclude always yields the same grates, in
    sorted order.
    """
    excluded = set(exclude)
    height = len(grid)
    candidates = [
        (x, y)
        for y in range(height - 1)
        for x, tile in enumerate(grid[y])
        if tile != 0
        and grid[y + 1][x] == 0
        and (x, y) not in excluded
    ]
    rng = random.Random(level_seed ^ _GRATE_STREAM)
    rng.shuffle(candidates)
    chosen: list[Point] = []
    for position in candidates:
        if len(chosen) >= MAX_GRATES:
            break
        if all(
            abs(position[0] - other[0]) + abs(position[1] - other[1])
            >= GRATE_SPACING
            for other in chosen
        ):
            chosen.append(position)
    return tuple(sorted(chosen))


def shaft_strength(
    intensity: object = 100,
    *,
    reduced_motion: bool = False,
) -> float:
    """Beam strength 0..1 from the effects-intensity setting.

    The flash/intensity preference owns brightness: 0 removes
    shafts, 50 halves them. Reduced motion does not zero the
    strength — it stills flicker and mote drift instead (the dust
    mote / glow convention), so the parameter is accepted for a
    uniform call shape and deliberately does not change strength.
    """
    del reduced_motion  # stills motion, not brightness (see above)
    return normalize_effects_intensity(intensity) / 100.0


def _hash01(x: int, y: int, salt: int) -> float:
    """Deterministic 0..1 hash of a tile + salt (no RNG stream)."""
    value = (
        x * 374761393 + y * 668265263 + salt * 1442695041
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 0xFFFF) / 0xFFFF


def _lean(source: Point, kind: str) -> int:
    """Beam lean -1/+1, hashed per source so rooms vary."""
    salt = 11 if kind == "torch" else 23
    return 1 if _hash01(source[0], source[1], salt) < 0.5 else -1


def _flicker(
    source: Point, kind: str, now_ms: int, *, reduced_motion: bool
) -> float:
    """Gentle beam breathing 0.82..1.0; steady mean if reduced.

    Slower and shallower than the flame flicker so beams feel
    volumetric rather than strobing; per-source phase keeps a
    room of torches out of lockstep.
    """
    if reduced_motion:
        return 0.91
    phase = _hash01(source[0], source[1], 37 if kind == "torch" else 41)
    wave = math.sin(now_ms / 900.0 + phase * 6.283185307)
    return 0.91 + 0.09 * wave


def _clipped_length(
    origin: FloatPoint,
    direction: FloatPoint,
    length: float,
    grid,
    visible,
    source: Point,
) -> float:
    """Beam length clipped at the first unseen/solid axis tile.

    The origin tile itself (the wall the source hangs on) is
    exempt; every sampled tile after it must be visible floor, so
    the beam stops at walls and at the edge of sight instead of
    painting over memory or darkness.
    """
    steps = int(length / _CLIP_STEP)
    for step in range(1, steps + 1):
        distance = step * _CLIP_STEP
        tile = (
            int(origin[0] + direction[0] * distance),
            int(origin[1] + direction[1] * distance),
        )
        if tile == source:
            continue  # the wall the source hangs on never clips it
        if tile not in visible:
            return (step - 1) * _CLIP_STEP
        if not (0 <= tile[1] < len(grid)) or not (
            0 <= tile[0] < len(grid[tile[1]])
        ):
            return (step - 1) * _CLIP_STEP
        if grid[tile[1]][tile[0]] != 0:
            return (step - 1) * _CLIP_STEP
    return length


def _quad(
    origin: FloatPoint,
    direction: FloatPoint,
    length: float,
    widths: tuple[float, float],
    scale: float,
) -> tuple[FloatPoint, ...]:
    """Beam quad corners: origin edge, then widened end edge."""
    # Perpendicular to the beam axis, for width offsets.
    perp = (-direction[1], direction[0])
    end = (
        origin[0] + direction[0] * length,
        origin[1] + direction[1] * length,
    )
    half_start = widths[0] * scale / 2.0
    half_end = widths[1] * scale / 2.0
    return (
        (origin[0] - perp[0] * half_start, origin[1] - perp[1] * half_start),
        (origin[0] + perp[0] * half_start, origin[1] + perp[1] * half_start),
        (end[0] + perp[0] * half_end, end[1] + perp[1] * half_end),
        (end[0] - perp[0] * half_end, end[1] - perp[1] * half_end),
    )


def _motes(
    source: Point,
    kind: str,
    origin: FloatPoint,
    direction: FloatPoint,
    length: float,
    widths: tuple[float, float],
    grid,
    visible,
    now_ms: int,
    *,
    strength: float,
    reduced_motion: bool,
) -> tuple[ShaftMote, ...]:
    """Dust motes suspended inside one beam.

    Hash-scattered along the beam (no RNG stream), drifting slowly
    down-axis and wrapping, swaying inside the cone width. A mote
    is emitted only on a visible floor tile, so motes never mark
    unseen layout even where the soft cone edge overlaps a wall.
    Reduced motion hangs them at their hash positions.
    """
    perp = (-direction[1], direction[0])
    motes = []
    for index in range(MOTES_PER_SHAFT):
        salt = 101 + index * 7 + (0 if kind == "torch" else 500)
        along = _hash01(source[0], source[1], salt)
        if not reduced_motion:
            # Slow fall along the beam, wrapping end to start;
            # per-mote speed keeps them from marching in step.
            speed = 0.012 + 0.010 * _hash01(source[0], source[1], salt + 1)
            along = (along + now_ms / 1000.0 * speed) % 1.0
        lateral = _hash01(source[0], source[1], salt + 2) - 0.5
        if not reduced_motion:
            lateral += 0.08 * math.sin(
                now_ms / 1700.0 + index * 2.1 + source[0]
            )
        width = widths[0] + (widths[1] - widths[0]) * along
        distance = along * length
        x = (
            origin[0]
            + direction[0] * distance
            + perp[0] * lateral * width
        )
        y = (
            origin[1]
            + direction[1] * distance
            + perp[1] * lateral * width
        )
        tile = (int(x), int(y))
        if tile not in visible:
            continue
        if not (0 <= tile[1] < len(grid)) or not (
            0 <= tile[0] < len(grid[tile[1]])
        ):
            continue
        if grid[tile[1]][tile[0]] != 0:
            continue
        # Fade at both ends of the beam and toward its edges, so
        # motes melt in/out instead of popping at the wrap.
        end_fade = math.sin(math.pi * min(1.0, max(0.0, along)))
        edge_fade = 1.0 - abs(lateral) * 1.2
        alpha = round(
            MAX_MOTE_ALPHA * strength * end_fade * max(0.0, edge_fade)
        )
        if alpha <= 0:
            continue
        motes.append(
            ShaftMote(x=x, y=y, alpha=alpha, radius=1 + index % 2)
        )
    return tuple(motes)


def resolve_light_shafts(
    torches,
    grates,
    grid,
    visible,
    now_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> tuple[LightShaft, ...]:
    """All light shafts for one frame, from visible sources only.

    ``torches``/``grates`` are source tile iterables (the caller
    passes every placed source; unseen ones are dropped here),
    ``grid`` is the tile grid (0 = floor), and ``visible`` is the
    currently-visible tile set. Intensity 0 resolves to no shafts
    at all. At most ``MAX_SHAFTS`` beams, torches first (they are
    the warmer, nearer light), each kind in sorted tile order so
    the same frame always resolves identically.
    """
    strength = shaft_strength(intensity, reduced_motion=reduced_motion)
    if strength <= 0.0:
        return ()
    sources = [(p, "torch") for p in sorted(torches) if p in visible]
    sources += [(p, "grate") for p in sorted(grates) if p in visible]
    shafts = []
    for source, kind in sources[:MAX_SHAFTS]:
        if kind == "torch":
            length, slope, widths = _TORCH_LENGTH, _TORCH_SLOPE, _TORCH_WIDTH
            # Flame sits low on the wall front face.
            origin = (source[0] + 0.5, source[1] + 0.62)
            base_alpha = MAX_SHAFT_ALPHA
        else:
            length, slope, widths = _GRATE_LENGTH, _GRATE_SLOPE, _GRATE_WIDTH
            # Vent sits high on the wall front face.
            origin = (source[0] + 0.5, source[1] + 0.30)
            base_alpha = round(MAX_SHAFT_ALPHA * 0.8)
        lean = _lean(source, kind)
        norm = math.hypot(slope, 1.0)
        direction = (lean * slope / norm, 1.0 / norm)
        clipped = _clipped_length(
            origin, direction, length, grid, visible, source
        )
        if clipped < _MIN_LENGTH:
            continue
        # Shorter (clipped) beams are dimmer, so a beam stopped by
        # a nearby wall does not glare at full strength.
        alpha = round(
            base_alpha
            * strength
            * _flicker(source, kind, now_ms, reduced_motion=reduced_motion)
            * (0.55 + 0.45 * clipped / length)
        )
        if alpha <= 0:
            continue
        shafts.append(
            LightShaft(
                source=source,
                kind=kind,
                polygon=_quad(origin, direction, clipped, widths, 1.0),
                core_polygon=_quad(origin, direction, clipped, widths, 0.45),
                alpha=min(MAX_SHAFT_ALPHA, alpha),
                motes=_motes(
                    source, kind, origin, direction, clipped, widths,
                    grid, visible, now_ms,
                    strength=strength,
                    reduced_motion=reduced_motion,
                ),
                lean=lean,
                length=clipped,
            )
        )
    return tuple(shafts)
