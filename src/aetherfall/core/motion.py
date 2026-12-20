"""Pure movement/combat-juice math (0.19.0): slides, shake, floaters.

Everything here is headless and deterministic (no pygame, no RNG):
the same timestamps always produce the same pixel offsets, so a
frame renders identically in tests and in play, and no gameplay
randomness is ever consumed. ``core/visuals.VisualEffects`` tracks
*when* things happened; this module resolves *where* they are drawn.

All of it is presentation only. A slide is a pixel offset from the
fighter's real (logical) tile toward where it was a moment ago;
rules, field of view, pathfinding, turn order, and saves only ever
see the logical tile. Reduced motion collapses every function here
to the identity: no slide, no shake, no rising text.
"""

from __future__ import annotations

import math

from aetherfall.core.glide import (
    GLIDE_MS,
    glide_fraction,
    glide_offset,
    glide_visual_position,
    is_glideable_step,
)

# A one-tile step slides over ~120ms (see core/glide.py, which owns
# the interpolation math; this module keeps the slide names the
# rest of the game already imports, plus shake/floaters below).
SLIDE_MS = GLIDE_MS
# Hero-damage screen shake: a few pixels, decaying to zero quickly.
SHAKE_MS = 180
MAX_SHAKE_PX = 3
# Floating combat numbers: capped so a crowded enemy phase cannot
# wallpaper the board or hide telegraphs/markers drawn above them.
MAX_FLOATERS = 8
FLOATER_RISE_PX = 14


def clamp01(fraction: float) -> float:
    """``fraction`` clamped to 0..1."""
    return max(0.0, min(1.0, fraction))


def ease_out_cubic(fraction: float) -> float:
    """Ease-out cubic: fast start, gentle arrival, exact endpoints.

    Monotonic on 0..1 with ``ease_out_cubic(0) == 0`` and
    ``ease_out_cubic(1) == 1``; inputs outside the range clamp.
    """
    fraction = clamp01(fraction)
    return 1.0 - (1.0 - fraction) ** 3


def slide_fraction(start_ms: int, now_ms: int, duration_ms: int = SLIDE_MS) -> float:
    """Raw (uneased) progress of a slide started at ``start_ms``."""
    return glide_fraction(start_ms, now_ms, duration_ms)


def is_slideable_step(
    previous: tuple[int, int], current: tuple[int, int]
) -> bool:
    """True for a 1- or 2-tile observed jump (the moves worth sliding).

    Two steps can land between rendered frames and still glide;
    teleports jump further (and blinks snap explicitly via
    ``VisualEffects.snap``), so they appear instantly on the
    destination tile, never glide across walls. A zero step is
    not a slide either.
    """
    return is_glideable_step(previous, current)


def slide_visual_position(
    from_position: tuple[float, float],
    to_position: tuple[int, int],
    start_ms: int,
    now_ms: int,
    *,
    duration_ms: int = SLIDE_MS,
    reduced_motion: bool = False,
) -> tuple[float, float]:
    """Visual tile position (fractional) of a sliding fighter.

    Ease-in-out (see core/glide.py): starts exactly at
    ``from_position`` — fractional when a new step interrupts a
    slide mid-flight, so retargeting never snaps back — and
    arrives exactly at ``to_position``. Reduced motion is always
    exactly at the destination.
    """
    return glide_visual_position(
        from_position,
        to_position,
        start_ms,
        now_ms,
        duration_ms=duration_ms,
        reduced_motion=reduced_motion,
    )


def slide_offset(
    from_position: tuple[float, float],
    to_position: tuple[int, int],
    start_ms: int,
    now_ms: int,
    *,
    tile_size: int = 24,
    duration_ms: int = SLIDE_MS,
    reduced_motion: bool = False,
) -> tuple[int, int]:
    """Pixel offset from the logical tile for a sliding fighter.

    Zero at rest (before a slide exists, after it finishes, and
    always under reduced motion); at the first frame it points back
    toward the tile the fighter just left.
    """
    return glide_offset(
        from_position,
        to_position,
        start_ms,
        now_ms,
        tile_size=tile_size,
        duration_ms=duration_ms,
        reduced_motion=reduced_motion,
    )


def shake_offset(
    start_ms: int | None,
    now_ms: int,
    *,
    duration_ms: int = SHAKE_MS,
    reduced_motion: bool = False,
) -> tuple[int, int]:
    """Decaying screen-shake offset for hero damage.

    Deterministic damped oscillation (no RNG): at most
    ``MAX_SHAKE_PX`` on either axis, exactly zero before the hit,
    at/after ``duration_ms``, and always under reduced motion. The
    caller shakes the board only, never the HUD.
    """
    if start_ms is None or reduced_motion or duration_ms <= 0:
        return (0, 0)
    elapsed = now_ms - start_ms
    if elapsed < 0 or elapsed >= duration_ms:
        return (0, 0)
    fraction = elapsed / duration_ms
    amplitude = MAX_SHAKE_PX * (1.0 - fraction) ** 2
    # Two incommensurate oscillations so the board judders rather
    # than sliding in one direction; both are pure functions of time.
    dx = amplitude * math.sin(elapsed / 17.0)
    dy = amplitude * 0.7 * math.sin(elapsed / 23.0 + 1.3)
    return (round(dx), round(dy))


def floater_rise_alpha(
    start_ms: int,
    now_ms: int,
    duration_ms: int,
    *,
    reduced_motion: bool = False,
) -> tuple[int, int]:
    """(rise_px, alpha) for one floating combat number.

    Rises ``FLOATER_RISE_PX`` with an ease-out while fading; under
    reduced motion the number appears statically (rise 0) and only
    fades. Expired floaters report alpha 0.
    """
    if duration_ms <= 0:
        return (0, 0)
    fraction = clamp01((now_ms - start_ms) / duration_ms)
    if now_ms - start_ms >= duration_ms:
        return (0 if reduced_motion else FLOATER_RISE_PX, 0)
    rise = 0 if reduced_motion else round(FLOATER_RISE_PX * ease_out_cubic(fraction))
    return (rise, round(255 * (1.0 - fraction)))


def cap_floaters(floaters: list, limit: int = MAX_FLOATERS) -> list:
    """Keep only the newest ``limit`` floaters, oldest dropped first."""
    if limit <= 0:
        return []
    return floaters[-limit:]
