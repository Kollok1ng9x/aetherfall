"""Damage-direction indicator math (presentation only).

When an enemy hits the hero, a brief double chevron plus arc
appears at the edge of the board, pointing outward toward the
attacker, so a hit from off to one side (especially a ranged
shot) reads at a glance instead of only in the log. Everything
here is pure/headless and deterministic: no pygame, no RNG, no
gameplay/save state — the same tiles and timestamps always
resolve to the same pixels.

Shape first, never color alone: direction is carried by where
on the board edge the chevron sits and which way its tip
points; the renderer only adds a palette color (the ``aim``
semantic, remapped for the colorblind palette) plus a dark
outline and pale hairline on top of that shape.

Accessibility contract, matching the rest of the effects:

* Effects intensity (0/50/100) scales alpha and size, but never
  to invisibility — like the floating damage number, this is
  information, so intensity 0 keeps a smaller, fainter chevron
  while shake/flash/hit-stop (pure juice) still go away.
* Reduced motion makes it steady and short: no slide-in, no
  fade envelope, fixed alpha for ``REDUCED_INDICATOR_MS``, then
  gone. It never pulses.
* Attribution is explicit: the game notes the actual attacker
  (``VisualEffects.note_hero_damage``); trap/poison damage with
  no attacker produces no indicator rather than blaming the
  nearest enemy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

# How long the chevron lives. Long enough to glance at after a
# crowded enemy phase, short enough to never wallpaper the edge.
INDICATOR_MS = 900
# Reduced motion: steady, then gone — about half the full life.
REDUCED_INDICATOR_MS = 450
# A crowded enemy phase can hit from several sides; keep the
# newest few directions (same-sector hits merge, see visuals).
MAX_INDICATORS = 3
# Chevron tip sits this far inside the board edge so the whole
# marker (arc included) stays on the board, clear of the HUD.
EDGE_INSET_PX = 26
# Base chevron half-length (tip to wing, along the direction).
BASE_SIZE_PX = 17.0
# Slide-in distance at full motion (starts this far inward).
SLIDE_PX = 12.0
SLIDE_MS = 160

_SECTORS = (
    "east",
    "south-east",
    "south",
    "south-west",
    "west",
    "north-west",
    "north",
    "north-east",
)


@dataclass(frozen=True)
class IndicatorState:
    """One resolved chevron for one frame, in board pixels."""

    sector: str
    unit: tuple[float, float]  # hero -> attacker, normalized
    anchor: tuple[float, float]  # chevron tip, board pixels
    alpha: int  # 0..255
    size_px: float
    # Two nested chevron polylines (wing, tip, wing), outer first.
    chevrons: tuple[
        tuple[tuple[float, float], ...],
        tuple[tuple[float, float], ...],
    ]
    # Arc polyline behind the chevrons (toward the board center),
    # bulging toward the attacker like a ``)`` rotated to point.
    arc: tuple[tuple[float, float], ...]
    damage: int = 1


def direction_vector(
    hero: tuple[int, int], attacker: tuple[int, int]
) -> tuple[float, float] | None:
    """Unit vector hero -> attacker in tile space, or ``None``.

    ``None`` when both share a tile (no meaningful direction);
    callers draw nothing rather than pointing somewhere false.
    Screen coordinates: +x east, +y south.
    """
    dx = attacker[0] - hero[0]
    dy = attacker[1] - hero[1]
    if dx == 0 and dy == 0:
        return None
    length = math.hypot(dx, dy)
    return (dx / length, dy / length)


def sector_name(unit: tuple[float, float]) -> str:
    """8-way compass name for a unit vector (``"north-east"``...).

    Used to merge same-direction hits and to name the direction
    in tests/log-free diagnostics; the drawn cue is the chevron.
    """
    angle = math.atan2(unit[1], unit[0])  # 0 = east, +y = south
    index = round(angle / (math.pi / 4)) % 8
    return _SECTORS[index]


def indicator_duration_ms(*, reduced_motion: bool = False) -> int:
    """Indicator lifetime; reduced motion is short and steady."""
    return REDUCED_INDICATOR_MS if reduced_motion else INDICATOR_MS


def _intensity_factor(intensity: object) -> float:
    """Alpha/size scale for an intensity, with an info floor.

    100 -> 1.0, 50 -> 0.725, 0 -> 0.45: gentler, never invisible
    (see module docstring). Junk intensity normalizes to 100,
    matching ``core/effects``.
    """
    return 0.45 + 0.55 * normalize_effects_intensity(intensity) / 100


def indicator_alpha(
    elapsed_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> int:
    """Chevron alpha ``elapsed_ms`` after the hit (0 = draw none).

    Full motion: quick fade-in, hold, fade out over the last
    40%. Reduced motion: one steady alpha for the whole short
    life (no envelope to track), scaled by the same info floor.
    """
    duration = indicator_duration_ms(reduced_motion=reduced_motion)
    if elapsed_ms < 0 or elapsed_ms >= duration:
        return 0
    factor = _intensity_factor(intensity)
    if reduced_motion:
        return round(235 * factor)
    fraction = elapsed_ms / duration
    # Starts already visible on the first frame (the hit just
    # happened), then settles to full — no invisible first beat.
    fade_in = 0.4 + 0.6 * min(1.0, elapsed_ms / 80)
    fade_out = 1.0 if fraction < 0.6 else (1.0 - fraction) / 0.4
    return round(255 * factor * fade_in * fade_out)


def indicator_size_px(
    damage: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> float:
    """Chevron half-length: bigger hits point bigger, capped.

    Damage grows the chevron by 2% per point up to +20%, so a
    boss slam reads larger than a bat nip without ever covering
    the board edge; intensity scales it with the same floor as
    alpha, and reduced motion keeps the plain base size.
    """
    if reduced_motion:
        return BASE_SIZE_PX
    growth = 1.0 + 0.02 * max(0, min(10, damage))
    scale = 0.7 + 0.3 * normalize_effects_intensity(intensity) / 100
    return BASE_SIZE_PX * growth * scale


def edge_anchor(
    center_px: tuple[float, float],
    unit: tuple[float, float],
    board_size_px: tuple[int, int],
    *,
    inset_px: int = EDGE_INSET_PX,
) -> tuple[float, float]:
    """Point where the hero->attacker ray meets the inset board edge.

    The chevron tip lands on the rectangle ``inset_px`` inside
    the board, on the side the attacker is on — top edge for a
    northern attacker, corner region for a diagonal one — so
    position alone already says where the hit came from.
    """
    width, height = board_size_px
    min_x, max_x = inset_px, max(inset_px, width - inset_px)
    min_y, max_y = inset_px, max(inset_px, height - inset_px)
    # Ray parameter to each inset edge the unit vector heads for.
    candidates = []
    if unit[0] > 0:
        candidates.append((max_x - center_px[0]) / unit[0])
    elif unit[0] < 0:
        candidates.append((min_x - center_px[0]) / unit[0])
    if unit[1] > 0:
        candidates.append((max_y - center_px[1]) / unit[1])
    elif unit[1] < 0:
        candidates.append((min_y - center_px[1]) / unit[1])
    travel = min(candidates) if candidates else 0.0
    travel = max(0.0, travel)
    return (
        min(max_x, max(min_x, center_px[0] + unit[0] * travel)),
        min(max_y, max(min_y, center_px[1] + unit[1] * travel)),
    )


def chevron_polylines(
    anchor: tuple[float, float],
    unit: tuple[float, float],
    size_px: float,
) -> tuple[
    tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]
]:
    """Double-chevron polylines with the tip at ``anchor``.

    Each chevron is (wing, tip, wing): wings trail inward
    (against ``unit``) and spread perpendicular, so the tip
    unambiguously points at the attacker. The inner chevron is
    smaller and set back, the classic ``>>`` read.
    """
    perp = (-unit[1], unit[0])
    chevrons = []
    for scale, setback in ((1.0, 0.0), (0.62, 0.55)):
        size = size_px * scale
        tip = (
            anchor[0] - unit[0] * size_px * setback,
            anchor[1] - unit[1] * size_px * setback,
        )
        back = (
            tip[0] - unit[0] * size,
            tip[1] - unit[1] * size,
        )
        spread = size * 0.85
        chevrons.append(
            (
                (back[0] + perp[0] * spread, back[1] + perp[1] * spread),
                tip,
                (back[0] - perp[0] * spread, back[1] - perp[1] * spread),
            )
        )
    return (chevrons[0], chevrons[1])


def arc_points(
    anchor: tuple[float, float],
    unit: tuple[float, float],
    size_px: float,
    *,
    segments: int = 10,
) -> tuple[tuple[float, float], ...]:
    """Arc behind the chevrons, opening toward the board center.

    Centered inward of the tip with radius ~1.35x the chevron,
    spanning about 100 degrees around the direction axis, so
    the marker reads as a directional bracket ``)>>`` rather
    than two stray ticks. Pure geometry; the renderer strokes it.
    """
    radius = size_px * 1.35
    center = (
        anchor[0] - unit[0] * (size_px * 1.5),
        anchor[1] - unit[1] * (size_px * 1.5),
    )
    base_angle = math.atan2(unit[1], unit[0])
    span = math.radians(100)
    return tuple(
        (
            center[0]
            + radius * math.cos(base_angle - span / 2 + span * step / segments),
            center[1]
            + radius * math.sin(base_angle - span / 2 + span * step / segments),
        )
        for step in range(segments + 1)
    )


def resolve_indicator(
    hero: tuple[int, int],
    attacker: tuple[int, int],
    start_ms: int,
    now_ms: int,
    *,
    board_size_px: tuple[int, int],
    tile_size: int = 24,
    damage: int = 1,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> IndicatorState | None:
    """Full chevron state for one hit this frame, or ``None``.

    ``None`` when expired, not yet started, or the attacker
    shares the hero's tile. Full motion slides the marker the
    last ``SLIDE_PX`` outward to the edge (ease-out) as it
    fades in; reduced motion places it at the edge immediately
    and holds it steady.
    """
    unit = direction_vector(hero, attacker)
    if unit is None:
        return None
    elapsed = now_ms - start_ms
    alpha = indicator_alpha(
        elapsed, intensity=intensity, reduced_motion=reduced_motion
    )
    if alpha <= 0:
        return None
    hero_center = (
        hero[0] * tile_size + tile_size / 2,
        hero[1] * tile_size + tile_size / 2,
    )
    anchor = edge_anchor(hero_center, unit, board_size_px)
    if not reduced_motion and elapsed < SLIDE_MS:
        fraction = elapsed / SLIDE_MS
        eased = 1.0 - (1.0 - fraction) ** 3
        back = SLIDE_PX * (1.0 - eased)
        anchor = (anchor[0] - unit[0] * back, anchor[1] - unit[1] * back)
    size = indicator_size_px(
        damage, intensity=intensity, reduced_motion=reduced_motion
    )
    return IndicatorState(
        sector=sector_name(unit),
        unit=unit,
        anchor=anchor,
        alpha=alpha,
        size_px=size,
        chevrons=chevron_polylines(anchor, unit, size),
        arc=arc_points(anchor, unit, size),
        damage=damage,
    )
