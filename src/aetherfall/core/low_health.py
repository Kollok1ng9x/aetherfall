"""Low-health vignette + pickup sparkle math (issues #45/#43).

Pure and headless: presentation only, no rules/save/RNG impact.
The vignette appears at <=25% HP, deepens as HP falls, pulses at
~1.1 Hz (well under the 2 Hz accessibility ceiling), and is steady
under reduced motion. Meaning is never color alone: the renderer
pairs edge darkening with corner brackets and a "LOW HP" plate,
and the numeric HP/HP bar already carry the exact value.
"""

from __future__ import annotations

import math

LOW_HP_FRACTION = 0.25
PULSE_PERIOD_MS = 900  # ~1.1 Hz
MAX_EDGE_ALPHA = 150
EDGE_DEPTH_PX = 96


def hp_fraction(hp: int, max_hp: int) -> float:
    if max_hp <= 0:
        return 0.0
    return max(0.0, min(1.0, hp / max_hp))


def is_low_health(hp: int, max_hp: int) -> bool:
    """Alive and at or below the 25% threshold."""
    return max_hp > 0 and hp > 0 and hp_fraction(hp, max_hp) <= LOW_HP_FRACTION


def severity(hp: int, max_hp: int) -> float:
    """0 at the threshold, 1 at (near) death; 0 when not low."""
    if not is_low_health(hp, max_hp):
        return 0.0
    fraction = hp_fraction(hp, max_hp)
    return max(0.0, min(1.0, (LOW_HP_FRACTION - fraction) / LOW_HP_FRACTION))


def pulse(now_ms: int, *, reduced_motion: bool = False) -> float:
    """0.72..1.0 breathing multiplier; steady 0.86 if reduced."""
    if reduced_motion:
        return 0.86
    angle = 2.0 * math.pi * (now_ms % PULSE_PERIOD_MS) / PULSE_PERIOD_MS
    return 0.86 + 0.14 * math.sin(angle)


def intensity(
    hp: int,
    max_hp: int,
    now_ms: int = 0,
    *,
    reduced_motion: bool = False,
) -> float:
    """Overall vignette strength 0..1 (0 = draw nothing).

    A floor of 0.45 the moment HP crosses the threshold so the cue
    is unmistakable, rising to 1.0 as HP approaches zero.
    """
    if not is_low_health(hp, max_hp):
        return 0.0
    base = 0.45 + 0.55 * severity(hp, max_hp)
    return base * pulse(now_ms, reduced_motion=reduced_motion)


def edge_alpha(step_px: int, strength: float, depth: int = EDGE_DEPTH_PX) -> int:
    """Alpha ``step_px`` in from the board edge (quadratic falloff).

    Zero at ``depth`` px, so the board center is never touched.
    """
    if depth <= 0 or step_px < 0 or step_px >= depth or strength <= 0:
        return 0
    fraction = 1.0 - step_px / depth
    return round(MAX_EDGE_ALPHA * min(1.0, strength) * fraction * fraction)
