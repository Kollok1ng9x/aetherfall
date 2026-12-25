"""Critical-hit floating-number pop (presentation only).

A heavy hit's damage number pops larger than a normal floater,
with a brief scale overshoot, an eight-point starburst + expanding
ring behind it, a small radial spark burst, and a ``!`` suffix.
Meaning is shape/text first (starburst + ``!`` + bigger digits),
never color alone, so it reads in the colorblind palette and in
the shapes renderer alike.

There is no critical-hit *mechanic* in the rules yet, so nothing
here rolls or alters damage: a floater is crit-styled when the
observed damage reaches :data:`CRIT_DAMAGE` (a genuinely heavy
blow — hero attack is 7-8 before defense, most hits land 2-6),
or when the front end explicitly notes a crit via
``VisualEffects.note_crit`` (ready for a future crit mechanic to
call at the real attack site). Pure and deterministic: no pygame,
no RNG, no save fields; the same timestamps always resolve the
same pop.

Accessibility contract:

* Effects intensity 0 = classic numbers exactly (scale 1, no
  starburst/ring/sparks, no ``!``).
* Reduced motion = static larger text (settled scale for the
  whole floater life, steady starburst, ``!``) with no overshoot,
  no expanding ring, and no sparks.
* Intensity 50 halves the overshoot/alpha excursion toward the
  classic number; the settled size still reads as a crit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

# Damage at/above which a hit earns the crit pop. Deliberately
# above core.effects.IMPACT_DAMAGE (5, hit-stop) so the pop stays
# special: it takes a strong weapon/ability/elite blow to reach 7
# after defense.
CRIT_DAMAGE = 7

# Settled crit scale vs a normal floater, and the brief overshoot
# peak it springs through on arrival.
CRIT_SCALE = 1.45
CRIT_OVERSHOOT_SCALE = 1.8
# Pop timeline inside the floater's life (FLOATER_MS = 750).
POP_PEAK_MS = 90
POP_SETTLE_MS = 230
STARBURST_MS = 380
RING_MS = 320
SPARK_MS = 340
SPARK_COUNT = 8

@dataclass(frozen=True)
class CritPopState:
    """Resolved crit-pop presentation for one frame.

    ``active`` False is the classic floater (intensity 0, expired,
    or not a crit): scale 1, no accents, label unchanged. Sparks
    are ``(dx_px, dy_px, radius_px, alpha)`` offsets from the
    number's center; starburst/ring radii are px around it.
    """

    active: bool
    scale: float
    label: str
    starburst_radius: float
    starburst_alpha: int
    ring_radius: float
    ring_alpha: int
    sparks: tuple[tuple[float, float, float, int], ...]


def _classic(text: str) -> CritPopState:
    return CritPopState(
        active=False, scale=1.0, label=text,
        starburst_radius=0.0, starburst_alpha=0,
        ring_radius=0.0, ring_alpha=0, sparks=(),
    )


def is_crit_damage(amount: int, *, noted: bool = False) -> bool:
    """True when a damage floater earns the crit pop.

    ``noted`` is an explicit crit note from the attack site (any
    positive damage); otherwise the heavy-hit threshold applies.
    Heals/zero never crit.
    """
    if amount <= 0:
        return False
    return noted or amount >= CRIT_DAMAGE


def crit_label(text: str) -> str:
    """Damage text with the crit ``!`` (idempotent)."""
    return text if text.endswith("!") else f"{text}!"


def _ease_out(fraction: float) -> float:
    fraction = max(0.0, min(1.0, fraction))
    return 1.0 - (1.0 - fraction) ** 3


def _pop_scale(elapsed_ms: int, factor: float) -> float:
    """Scale curve: spring to the overshoot peak, settle, hold.

    Starts at the settled size (never smaller than the final
    crit, so the number is readable from its first frame), peaks
    at ``POP_PEAK_MS``, and is exactly ``CRIT_SCALE`` from
    ``POP_SETTLE_MS`` on. ``factor`` (intensity/100) shrinks the
    whole excursion toward 1.0.
    """
    if elapsed_ms <= 0:
        scale = CRIT_SCALE
    elif elapsed_ms < POP_PEAK_MS:
        t = elapsed_ms / POP_PEAK_MS
        scale = CRIT_SCALE + (CRIT_OVERSHOOT_SCALE - CRIT_SCALE) * math.sin(
            t * math.pi / 2
        )
    elif elapsed_ms < POP_SETTLE_MS:
        t = (elapsed_ms - POP_PEAK_MS) / (POP_SETTLE_MS - POP_PEAK_MS)
        # Cosine decay from peak to settled: smooth, no bounce
        # below the settled size (readability over wobble).
        scale = CRIT_SCALE + (CRIT_OVERSHOOT_SCALE - CRIT_SCALE) * (
            0.5 + 0.5 * math.cos(t * math.pi)
        )
    else:
        scale = CRIT_SCALE
    return 1.0 + (scale - 1.0) * factor


def resolve_crit_pop(
    text: str,
    start_ms: int,
    now_ms: int,
    duration_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> CritPopState:
    """Crit-pop state for a floater born at ``start_ms``.

    Intensity 0 (or an expired/not-yet-born floater) resolves to
    the classic number. Reduced motion keeps the settled larger
    size, a steady starburst, and the ``!`` for the whole life —
    no overshoot, ring, or sparks. Otherwise the pop springs,
    the starburst/ring expand and fade, and eight sparks fly
    radially (fixed angles, deterministic) and fade.
    """
    factor = normalize_effects_intensity(intensity) / 100
    elapsed = now_ms - start_ms
    if factor <= 0 or duration_ms <= 0 or elapsed < 0 or elapsed >= duration_ms:
        return _classic(text)
    label = crit_label(text)
    # Fade accents with the floater itself so nothing outlives it.
    life = 1.0 - elapsed / duration_ms
    if reduced_motion:
        return CritPopState(
            active=True,
            scale=1.0 + (CRIT_SCALE - 1.0) * factor,
            label=label,
            starburst_radius=13.0,
            starburst_alpha=round(150 * factor * min(1.0, life * 2)),
            ring_radius=0.0,
            ring_alpha=0,
            sparks=(),
        )
    star_t = _ease_out(elapsed / STARBURST_MS)
    starburst_radius = 6.0 + 11.0 * star_t
    starburst_alpha = round(
        190 * factor * (1.0 - elapsed / STARBURST_MS)
    ) if elapsed < STARBURST_MS else 0
    ring_t = _ease_out(elapsed / RING_MS)
    ring_radius = 4.0 + 17.0 * ring_t
    ring_alpha = round(
        220 * factor * (1.0 - elapsed / RING_MS)
    ) if elapsed < RING_MS else 0
    sparks: tuple[tuple[float, float, float, int], ...] = ()
    if elapsed < SPARK_MS:
        spark_t = _ease_out(elapsed / SPARK_MS)
        distance = 5.0 + 14.0 * spark_t
        alpha = round(235 * factor * (1.0 - elapsed / SPARK_MS))
        # Fixed radial fan (offset half a step so no spark hides
        # directly behind the digits' vertical stroke); alternate
        # sparks travel slightly less, star-like. No RNG.
        sparks = tuple(
            (
                math.cos(angle) * distance * reach,
                math.sin(angle) * distance * reach,
                2.0 - spark_t,
                alpha,
            )
            for index in range(SPARK_COUNT)
            for angle in (index * 2 * math.pi / SPARK_COUNT + math.pi / 8,)
            for reach in (1.0 if index % 2 == 0 else 0.72,)
        )
    return CritPopState(
        active=True,
        scale=_pop_scale(elapsed, factor),
        label=label,
        starburst_radius=starburst_radius,
        starburst_alpha=max(0, starburst_alpha),
        ring_radius=ring_radius,
        ring_alpha=max(0, ring_alpha),
        sparks=sparks,
    )


def starburst_points(
    center: tuple[float, float],
    radius: float,
    *,
    points: int = 8,
    inner_ratio: float = 0.55,
) -> tuple[tuple[float, float], ...]:
    """Vertices of an 8-point starburst around ``center``.

    Alternating outer/inner vertices, first spike pointing up.
    Pure geometry so the renderer (and tests) share one shape;
    ``radius`` <= 0 yields no points.
    """
    if radius <= 0 or points < 3:
        return ()
    inner = radius * max(0.0, min(1.0, inner_ratio))
    vertices = []
    for index in range(points * 2):
        angle = -math.pi / 2 + index * math.pi / points
        reach = radius if index % 2 == 0 else inner
        vertices.append((
            center[0] + math.cos(angle) * reach,
            center[1] + math.sin(angle) * reach,
        ))
    return tuple(vertices)
