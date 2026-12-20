"""Pure tile-glide interpolation: how a fighter travels between tiles.

Headless and deterministic (no pygame, no RNG, no clock reads):
callers pass timestamps in, so the same frame renders identically
in tests and in play and no gameplay randomness is ever consumed.

Presentation only. The logical tile is the truth — rules, field of
view, pathfinding, turn order, and saves only ever see it. A glide
is a fractional *visual* position between where the fighter was
drawn last frame and its logical tile, resolved per frame by
``core/visuals.VisualEffects`` (which owns the per-fighter state)
and drawn by ``main.draw``. Reduced motion (F3) collapses every
function here to the destination tile: instant, no hop.

Why ease-in-out rather than ease-out: at the game's 30fps the
120ms glide is ~4 frames, and an ease-out cubic is already ~88%
arrived by the second frame, which reads as a teleport with a
smear. Ease-in-out spreads the travel across all four frames —
gentle departure, gentle arrival, exact endpoints — so the eye
can follow hero and enemies tile to tile.
"""

from __future__ import annotations

import math

# One tile glides over ~120ms: long enough to read as motion,
# short enough that rapid key presses retarget it instead of
# feeling queued behind it. Input is never delayed by a glide.
GLIDE_MS = 120
# Two steps can land between rendered frames (fast double-tap, a
# hitched frame): that observed jump still glides, over twice the
# time, instead of teleporting. Anything further is a teleport
# (blink/descend/load) and must snap — the game layer also snaps
# blinks explicitly (``VisualEffects.snap``), so even a one-tile
# blink never glides across the floor.
MAX_GLIDE_TILES = 2
# Peak of the little hop arc mid-glide, in pixels. The ground
# shadow stays on the glide path, so the fighter lifts off it
# slightly and settles back — motion reads at 24px without
# leaving the tile grid.
GLIDE_HOP_PX = 2


def clamp01(fraction: float) -> float:
    """``fraction`` clamped to 0..1."""
    return max(0.0, min(1.0, fraction))


def ease_in_out_cubic(fraction: float) -> float:
    """Ease-in-out cubic: gentle start and arrival, exact endpoints.

    Monotonic on 0..1, symmetric (``f(0.5) == 0.5``), inputs
    outside the range clamp.
    """
    fraction = clamp01(fraction)
    if fraction < 0.5:
        return 4.0 * fraction**3
    return 1.0 - ((-2.0 * fraction + 2.0) ** 3) / 2.0


def glide_fraction(start_ms: int, now_ms: int, duration_ms: int) -> float:
    """Raw (uneased) progress of a glide started at ``start_ms``."""
    if duration_ms <= 0:
        return 1.0
    return clamp01((now_ms - start_ms) / duration_ms)


def step_tiles(
    previous: tuple[int, int], current: tuple[int, int]
) -> int:
    """Chebyshev distance of an observed jump, in tiles."""
    return max(
        abs(current[0] - previous[0]), abs(current[1] - previous[1])
    )


def is_glideable_step(
    previous: tuple[int, int], current: tuple[int, int]
) -> bool:
    """True for a 1- or 2-tile observed jump (worth gliding).

    A zero step is not a glide; 3+ tiles is a teleport and snaps.
    """
    return 0 < step_tiles(previous, current) <= MAX_GLIDE_TILES


def glide_duration_ms(tiles: int) -> int:
    """Glide time for an observed jump of ``tiles`` tiles.

    120ms per tile, capped at ``MAX_GLIDE_TILES`` tiles' worth;
    a zero-tile jump takes no time.
    """
    if tiles <= 0:
        return 0
    return GLIDE_MS * min(tiles, MAX_GLIDE_TILES)


def glide_visual_position(
    from_position: tuple[float, float],
    to_position: tuple[int, int],
    start_ms: int,
    now_ms: int,
    *,
    duration_ms: int = GLIDE_MS,
    reduced_motion: bool = False,
) -> tuple[float, float]:
    """Visual tile position (fractional) of a gliding fighter.

    Starts exactly at ``from_position`` (which may itself be
    fractional when a new step interrupts a glide mid-flight, so
    retargeting never snaps back) and arrives exactly at
    ``to_position`` once the duration elapses. Reduced motion is
    always exactly at the destination.
    """
    if reduced_motion:
        return (float(to_position[0]), float(to_position[1]))
    eased = ease_in_out_cubic(glide_fraction(start_ms, now_ms, duration_ms))
    return (
        from_position[0] + (to_position[0] - from_position[0]) * eased,
        from_position[1] + (to_position[1] - from_position[1]) * eased,
    )


def glide_offset(
    from_position: tuple[float, float],
    to_position: tuple[int, int],
    start_ms: int,
    now_ms: int,
    *,
    tile_size: int = 24,
    duration_ms: int = GLIDE_MS,
    reduced_motion: bool = False,
) -> tuple[int, int]:
    """Pixel offset from the logical tile for a gliding fighter.

    Zero at rest (before a glide exists, after it finishes, and
    always under reduced motion); at the first frame it points
    back toward the tile the fighter just left.
    """
    visual_x, visual_y = glide_visual_position(
        from_position,
        to_position,
        start_ms,
        now_ms,
        duration_ms=duration_ms,
        reduced_motion=reduced_motion,
    )
    return (
        round((visual_x - to_position[0]) * tile_size),
        round((visual_y - to_position[1]) * tile_size),
    )


def glide_hop_px(
    start_ms: int,
    now_ms: int,
    *,
    duration_ms: int = GLIDE_MS,
    reduced_motion: bool = False,
) -> int:
    """Upward hop (px) mid-glide: 0 at both ends, peak mid-flight.

    A sine arc over the raw progress, so the fighter lifts off
    its shadow and settles onto the destination tile. Reduced
    motion never hops.
    """
    if reduced_motion or duration_ms <= 0:
        return 0
    fraction = glide_fraction(start_ms, now_ms, duration_ms)
    if fraction <= 0.0 or fraction >= 1.0:
        return 0
    return round(GLIDE_HOP_PX * math.sin(math.pi * fraction))


def visual_position(
    logical: tuple[int, int],
    offset_px: tuple[int, int],
    *,
    tile_size: int = 24,
) -> tuple[float, float]:
    """Fractional tile position from a logical tile + pixel offset.

    For anchors that should travel with the sprite — torch
    light, vignette, depth sorting, target/boss markers — instead
    of snapping to the logical tile a frame ahead of the fighter.
    """
    return (
        logical[0] + offset_px[0] / tile_size,
        logical[1] + offset_px[1] / tile_size,
    )
