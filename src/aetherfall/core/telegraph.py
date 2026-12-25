"""Pure telegraph-clarity math: pulse, hatching, brackets, dashes.

Telegraphed ranged attacks are Aetherfall's core hook, so their
markers must read at a glance over torch lighting, glow, and biome
tints — by shape and pattern, never color alone (Claude advisor
consultation, 2026-12-19). Everything here is headless and
deterministic (no pygame, no RNG): the same clock always yields the
same geometry, so frames render identically in tests and in play,
and no gameplay randomness is ever consumed.

Presentation only: an aiming enemy still fires on exactly the same
turn, for the same damage, whatever these functions return. Reduced
motion collapses the pulse to a steady mid-strength and freezes the
dash march, so the marker is fully readable with no animation at
all. The pulse period is 1000ms (1Hz, under the 2Hz accessibility
ceiling) and it only modulates brightness/alpha — the shapes
themselves never blink in or out.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# One full bright-dim cycle per second: noticeable urgency without
# strobing. Never shorten below 500ms (2Hz) — see module docstring.
PULSE_PERIOD_MS = 1000
# Steady strength under reduced motion (and the pulse midpoint).
STEADY_STRENGTH = 0.65
# Aim-line dash pattern: long dashes with clear gaps read as
# "incoming trajectory" even in grayscale or the colorblind palette.
DASH_PX = 7
GAP_PX = 5
# Dashes march toward the hero slowly (one full pattern per ~1.2s),
# reinforcing direction; reduced motion freezes the march.
DASH_MARCH_MS = 1200
# Countdown pips above an aiming enemy: one filled diamond per turn
# until the shot lands, capped so the marker stays compact. A held
# aim fires on the next enemy phase, so in practice this is 1.
MAX_PIPS = 3

Point = tuple[float, float]
Segment = tuple[Point, Point]


def pulse_strength(now_ms: int, *, reduced_motion: bool = False) -> float:
    """Telegraph brightness/alpha factor in 0..1 at ``now_ms``.

    A smooth 1Hz sine between 0.35 and 0.95 — the marker never
    disappears at the trough, it only breathes. Reduced motion
    returns the steady midpoint at every instant.
    """
    if reduced_motion:
        return STEADY_STRENGTH
    phase = (now_ms % PULSE_PERIOD_MS) / PULSE_PERIOD_MS
    return STEADY_STRENGTH + 0.30 * math.sin(phase * 2.0 * math.pi)


def hatch_segments(tile: int, *, spacing: int = 6) -> list[Segment]:
    """Diagonal hatch lines filling a ``tile`` x ``tile`` square.

    Coordinates are tile-local (0..tile on both axes), clipped to the
    square. Drawn on the hero's tile while any enemy aims at them:
    a hatched tile reads as "danger zone" by pattern alone, in any
    palette, over any lighting.
    """
    if tile <= 0 or spacing <= 0:
        return []
    segments: list[Segment] = []
    # Lines of constant (x - y) = offset, stepped by spacing.
    for offset in range(-tile + spacing, tile, spacing):
        # Intersect y = x - offset with the square [0, tile]^2.
        x1 = max(0, offset)
        x2 = min(tile, tile + offset)
        if x2 - x1 < 2:
            continue
        segments.append(((float(x1), float(x1 - offset)),
                         (float(x2), float(x2 - offset))))
    return segments


def corner_brackets(
    tile: int, *, arm: int = 7, inset: int = 1
) -> list[Segment]:
    """Four L-shaped corner brackets framing a tile (tile-local).

    Brackets mark *which* tiles matter (the aiming enemy, the
    threatened hero) without covering the sprite, and their shape
    survives colorblind remapping and grayscale.
    """
    if tile <= 0:
        return []
    lo = float(inset)
    hi = float(tile - 1 - inset)
    a = float(max(2, min(arm, tile // 2)))
    return [
        ((lo, lo + a), (lo, lo)), ((lo, lo), (lo + a, lo)),
        ((hi - a, lo), (hi, lo)), ((hi, lo), (hi, lo + a)),
        ((hi, hi - a), (hi, hi)), ((hi, hi), (hi - a, hi)),
        ((lo + a, hi), (lo, hi)), ((lo, hi), (lo, hi - a)),
    ]


def dash_segments(
    start: Point,
    end: Point,
    now_ms: int = 0,
    *,
    dash: int = DASH_PX,
    gap: int = GAP_PX,
    reduced_motion: bool = False,
) -> list[Segment]:
    """Dashed-line segments from ``start`` to ``end`` (pixel coords).

    Dashes march from the archer toward the hero (direction of the
    incoming shot); reduced motion freezes them at phase zero. The
    first and last dashes always touch the endpoints, so the line
    unambiguously connects shooter and target.
    """
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length = math.hypot(dx, dy)
    if length == 0 or dash <= 0 or gap < 0:
        return []
    ux, uy = dx / length, dy / length
    period = dash + gap
    if reduced_motion:
        phase = 0.0
    else:
        phase = (now_ms % DASH_MARCH_MS) / DASH_MARCH_MS * period
    segments: list[Segment] = []
    # Start one period early so a marching dash enters from the
    # shooter instead of popping in mid-line; clip to [0, length].
    pos = -period + phase
    while pos < length:
        seg_start = max(0.0, pos)
        seg_end = min(length, pos + dash)
        if seg_end - seg_start >= 1.0:
            segments.append((
                (start[0] + ux * seg_start, start[1] + uy * seg_start),
                (start[0] + ux * seg_end, start[1] + uy * seg_end),
            ))
        pos += period
    # Guarantee both endpoints are touched whatever the march phase:
    # a terminal dash at each end (merging with a neighbour dash is
    # visually harmless).
    def at(distance: float) -> Point:
        return (start[0] + ux * distance, start[1] + uy * distance)

    if not segments or segments[0][0] != start:
        segments.insert(0, (start, at(min(float(dash), length))))
    if segments[-1][1] != end:
        segments.append((at(max(0.0, length - dash)), end))
    return segments


def countdown_pips(turns_until_shot: int) -> int:
    """Filled countdown pips for a held aim (1..MAX_PIPS).

    One pip per turn until the shot lands; a held aim fires next
    enemy phase, so this is 1 in current gameplay. Values below 1
    still show a single pip — an aiming enemy is never unmarked.
    """
    return max(1, min(MAX_PIPS, turns_until_shot))


def pip_centers(
    center_x: float, top_y: float, count: int, *, spacing: int = 9
) -> list[Point]:
    """Centers for ``count`` pips in a row centered on ``center_x``."""
    if count <= 0:
        return []
    first = center_x - (count - 1) * spacing / 2.0
    return [(first + i * spacing, float(top_y)) for i in range(count)]


@dataclass(frozen=True)
class TelegraphStyle:
    """Stroke/alpha weights for one palette's telegraph overlay.

    ``pulse_floor`` is the weakest brightness factor the pulse may
    reach; ``hatch_alpha`` is the danger-zone hatch opacity at
    full strength (scaled by pulse strength in normal palettes).
    """

    pulse_floor: float
    hatch_alpha: int
    dash_width: int
    bracket_width: int
    backing_width: int
    marker_border: int


def telegraph_style(*, high_contrast: bool = False) -> TelegraphStyle:
    """Style weights, audited for the high-contrast palette.

    Audit (2026-12-19): the aim red (255, 0, 0) itself is fine --
    WCAG contrast ~5.3:1 on the black high-contrast floor and
    ~4.0:1 on white walls, with a near-black backing underlay
    under every stroke. What failed was the pulse: at its trough
    the hatch alpha fell to ~52/255, so the danger zone nearly
    vanished over a white wall exactly when it mattered, and the
    1-2px strokes were thin against maximum-contrast tiles. High
    contrast therefore never dims below full aim color, hatches
    near-opaque, and strokes one pixel heavier throughout. The
    shapes (dash/bracket/hatch/pips) are unchanged in every
    palette, so the marker never reads by color alone.
    """
    if high_contrast:
        return TelegraphStyle(
            pulse_floor=1.0,
            hatch_alpha=235,
            dash_width=3,
            bracket_width=3,
            backing_width=5,
            marker_border=2,
        )
    return TelegraphStyle(
        pulse_floor=0.0,
        hatch_alpha=150,
        dash_width=2,
        bracket_width=2,
        backing_width=4,
        marker_border=1,
    )


def styled_strength(
    now_ms: int, style: TelegraphStyle, *, reduced_motion: bool = False
) -> float:
    """Pulse strength with the style's floor applied.

    High contrast floors at 1.0: the marker is steady at full
    strength (urgency still reads from the shape language and
    countdown pips), like reduced motion but brighter.
    """
    return max(
        style.pulse_floor,
        pulse_strength(now_ms, reduced_motion=reduced_motion),
    )
