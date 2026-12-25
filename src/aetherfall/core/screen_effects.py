"""Screen-space combat effects math (presentation only).

Three board-edge cues that complement the existing ones
(damage-direction chevron, low-HP vignette, hit flash/shake):

* **Chromatic hit flash** — a brief red/cyan channel-split ghost
  of the board when the hero takes damage, offset decaying to
  zero in ~220ms. Pure juice, so it is the most gated effect in
  the game: its own persisted option (F8, default on) *and*
  effects intensity *and* reduced motion all control it, and
  the renderer skips it in shapes/high-contrast. Turning it off
  loses no information — the chevron, arc, shake, flash, and
  floating number still mark the hit.
* **Damage-direction arc** — a wide arc segment hugging the
  board edge on the attacker's side, thickness growing with
  damage. Where the chevron (``core/damage_direction.py``)
  points precisely, the arc reads in peripheral vision during
  a crowded enemy phase. Like the chevron it is information:
  intensity scales it with a floor, reduced motion makes it
  steady and short, and it only ever appears for a noted
  attacker (trap/poison damage raises no arc).
* **Heal glow** — a soft edge glow plus a rising ring around
  the hero when HP comes back (potion, shrine, regen tick), sized by the amount healed. The ``+N``
  floater carries the number; the glow carries the *feeling*
  and confirms the heal landed even if the eye was elsewhere.
  Intensity scales it with a floor (it is confirmation, not
  just juice); reduced motion is a steady, shorter glow with
  a static ring.

Everything here is pure/headless and deterministic: no pygame,
no RNG, no gameplay/save state.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.damage_direction import direction_vector, sector_name
from aetherfall.core.effects import (
    effective_intensity,
    normalize_effects_intensity,
)

# Chromatic flash: short and sharp. Offset is the channel-split
# distance at the first frame (full intensity, solid hit).
CHROMATIC_MS = 220
CHROMATIC_MAX_OFFSET_PX = 4.0
CHROMATIC_MAX_ALPHA = 56

# Damage arc: lives as long as the chevron it backs up.
ARC_MS = 900
ARC_REDUCED_MS = 450
ARC_SPAN_DEGREES = 44.0
ARC_INSET_PX = 10
ARC_BASE_THICKNESS_PX = 5.0
ARC_MAX_THICKNESS_PX = 13.0

# Heal glow: a breath, not a flash.
HEAL_MS = 750
HEAL_REDUCED_MS = 400
HEAL_MAX_EDGE_ALPHA = 115


@dataclass(frozen=True)
class ChromaticState:
    """One resolved channel-split ghost for one frame."""

    offset_px: float  # red shifts +x, cyan -x, by this much
    alpha: int  # 0..255 ghost opacity (already capped low)
    damage: int = 1


@dataclass(frozen=True)
class DamageArcState:
    """One resolved board-edge arc for one frame, board pixels."""

    sector: str
    unit: tuple[float, float]
    points: tuple[tuple[float, float], ...]
    alpha: int
    thickness_px: float
    damage: int = 1


@dataclass(frozen=True)
class HealGlowState:
    """One resolved heal glow for one frame."""

    edge_alpha: int  # soft glow strength at the board edge
    ring_radius_px: float  # ring around the hero tile center
    ring_alpha: int
    amount: int = 1


def _info_factor(intensity: object) -> float:
    """Alpha scale with an information floor (never invisible).

    100 -> 1.0, 50 -> 0.7, 0 -> 0.4, matching the chevron's
    contract that directional/heal confirmation survives
    intensity 0 while pure juice (shake/flash/chromatic) goes.
    """
    return 0.4 + 0.6 * normalize_effects_intensity(intensity) / 100


def _envelope(elapsed_ms: int, duration_ms: int) -> float:
    """Fade-in/hold/fade-out envelope, 0 outside the life."""
    if elapsed_ms < 0 or elapsed_ms >= duration_ms:
        return 0.0
    fraction = elapsed_ms / duration_ms
    fade_in = 0.45 + 0.55 * min(1.0, elapsed_ms / 70)
    fade_out = 1.0 if fraction < 0.55 else (1.0 - fraction) / 0.45
    return fade_in * fade_out


def resolve_chromatic(
    elapsed_ms: int,
    *,
    damage: int = 1,
    enabled: bool = True,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> ChromaticState | None:
    """Channel-split ghost ``elapsed_ms`` after a hero hit.

    ``None`` when the option is off, reduced motion is on, the
    effective intensity is 0, or the flash has expired. Offset
    and alpha decay together (ease-out) and grow modestly with
    damage, capped so a boss slam is stronger than a bat nip
    without ever smearing the board unreadable.
    """
    if not enabled or damage <= 0:
        return None
    factor = effective_intensity(intensity, reduced_motion=reduced_motion)
    if factor == 0 or elapsed_ms < 0 or elapsed_ms >= CHROMATIC_MS:
        return None
    fraction = elapsed_ms / CHROMATIC_MS
    decay = (1.0 - fraction) ** 1.6
    heft = 0.65 + 0.35 * min(1.0, damage / 8)
    scale = factor / 100 * heft * decay
    offset = CHROMATIC_MAX_OFFSET_PX * scale
    alpha = round(CHROMATIC_MAX_ALPHA * scale)
    if offset < 0.35 or alpha <= 0:
        return None
    return ChromaticState(offset_px=offset, alpha=alpha, damage=damage)


def arc_points(
    unit: tuple[float, float],
    board_size_px: tuple[int, int],
    *,
    span_degrees: float = ARC_SPAN_DEGREES,
    inset_px: int = ARC_INSET_PX,
    segments: int = 18,
) -> tuple[tuple[float, float], ...]:
    """Ellipse arc hugging the board edge toward ``unit``.

    Centered on the board, radii inset from the edges, spanning
    ``span_degrees`` around the attacker direction — so a hit
    from the east lights the right edge, a diagonal hit lights
    the corner. Pure geometry; the renderer strokes it thick.
    """
    width, height = board_size_px
    center = (width / 2, height / 2)
    radius_x = max(1.0, width / 2 - inset_px)
    radius_y = max(1.0, height / 2 - inset_px)
    base = math.atan2(unit[1], unit[0])
    span = math.radians(span_degrees)
    return tuple(
        (
            center[0]
            + radius_x * math.cos(base - span / 2 + span * step / segments),
            center[1]
            + radius_y * math.sin(base - span / 2 + span * step / segments),
        )
        for step in range(segments + 1)
    )


def resolve_damage_arc(
    hero: tuple[int, int],
    attacker: tuple[int, int],
    start_ms: int,
    now_ms: int,
    *,
    board_size_px: tuple[int, int],
    damage: int = 1,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> DamageArcState | None:
    """Full arc state for one noted hit, or ``None``.

    ``None`` when expired or the attacker shares the hero's
    tile (no direction to point). Thickness grows with damage
    (capped); reduced motion keeps base thickness, one steady
    alpha, and the short life — no envelope to track.
    """
    unit = direction_vector(hero, attacker)
    if unit is None or damage <= 0:
        return None
    elapsed = now_ms - start_ms
    duration = ARC_REDUCED_MS if reduced_motion else ARC_MS
    factor = _info_factor(intensity)
    if reduced_motion:
        if elapsed < 0 or elapsed >= duration:
            return None
        alpha = round(200 * factor)
        thickness = ARC_BASE_THICKNESS_PX
    else:
        envelope = _envelope(elapsed, duration)
        if envelope <= 0:
            return None
        alpha = round(230 * factor * envelope)
        growth = min(
            ARC_MAX_THICKNESS_PX,
            ARC_BASE_THICKNESS_PX + 0.8 * damage,
        )
        thickness = growth * (0.75 + 0.25 * normalize_effects_intensity(
            intensity
        ) / 100)
    if alpha <= 0:
        return None
    return DamageArcState(
        sector=sector_name(unit),
        unit=unit,
        points=arc_points(unit, board_size_px),
        alpha=alpha,
        thickness_px=thickness,
        damage=damage,
    )


def resolve_heal_glow(
    elapsed_ms: int,
    *,
    amount: int = 1,
    intensity: object = 100,
    reduced_motion: bool = False,
    tile_size: int = 24,
) -> HealGlowState | None:
    """Heal glow ``elapsed_ms`` after HP came back, or ``None``.

    Edge glow and hero ring rise and fall together; the ring
    expands from the hero's tile outward (static under reduced
    motion). Bigger heals glow stronger and wider, capped.
    """
    if amount <= 0:
        return None
    duration = HEAL_REDUCED_MS if reduced_motion else HEAL_MS
    if elapsed_ms < 0 or elapsed_ms >= duration:
        return None
    factor = _info_factor(intensity)
    heft = 0.6 + 0.4 * min(1.0, amount / 12)
    if reduced_motion:
        envelope = 0.8
        radius = tile_size * 0.9
    else:
        envelope = _envelope(elapsed_ms, duration)
        if envelope <= 0:
            return None
        fraction = elapsed_ms / duration
        eased = 1.0 - (1.0 - fraction) ** 2
        radius = tile_size * (0.55 + 1.15 * eased) * (0.85 + 0.3 * heft)
    edge_alpha = round(HEAL_MAX_EDGE_ALPHA * factor * heft * envelope)
    ring_alpha = round(215 * factor * heft * envelope)
    if edge_alpha <= 0 and ring_alpha <= 0:
        return None
    return HealGlowState(
        edge_alpha=edge_alpha,
        ring_radius_px=radius,
        ring_alpha=ring_alpha,
        amount=amount,
    )
