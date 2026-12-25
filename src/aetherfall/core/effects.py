"""Hit-stop and effects-intensity settings (presentation only).

Two related pieces of combat feel, both pure/headless so they can
be unit-tested without a display and can never change a run:

* Effects intensity: a persisted 0 / 50 / 100 preference scaling
  the hero-damage board shake and the hit flash (see
  ``core/visuals.VisualEffects``). Reduced motion overrides the
  setting to an effective 0 — shake and flash both go away, the
  floating damage number remains as the paired cue.
* Hit-stop: on an impactful hit the *animation clock* freezes for
  40-70ms (scaled by intensity), so slides/bob/lunge/flash hold
  for a beat at the moment of impact. Only the clock the renderer
  reads pauses — the event loop, input, and turn processing never
  wait, so a key pressed during hit-stop acts immediately and its
  animation simply starts from the frozen frame.

Nothing here is saved in a run; the intensity preference shares
the settings file (``core/palette.py``) with the other display
toggles, additively.
"""

from __future__ import annotations

# The only intensity values the setting takes (percent).
EFFECTS_INTENSITIES = (0, 50, 100)
DEFAULT_EFFECTS_INTENSITY = 100

# Hit-stop window at full intensity: long enough to feel the
# impact, short enough to never read as a stutter. A hit is
# "impactful" at IMPACT_DAMAGE or more, or when it kills.
HITSTOP_MIN_MS = 40
HITSTOP_MAX_MS = 70
IMPACT_DAMAGE = 5
# Retriggers during a freeze may extend it, but never past this
# total, so a crowded enemy phase cannot lock the animation.
HITSTOP_TOTAL_CAP_MS = 90


def normalize_effects_intensity(value: object) -> int:
    """``value`` snapped to 0/50/100; junk means the default (100).

    Exact values pass through; other numbers snap to the nearest
    step (ties round up, toward more effect); booleans, strings,
    and anything non-numeric fall back to full intensity, matching
    the settings file's corrupt-means-default convention.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_EFFECTS_INTENSITY
    return min(
        EFFECTS_INTENSITIES,
        key=lambda step: (abs(step - value), -step),
    )


def cycle_effects_intensity(current: object) -> int:
    """Next intensity when cycling: 100 -> 50 -> 0 -> 100.

    Stepping down first means one press always makes effects
    gentler; the wrap back to full is the deliberate third press.
    """
    normalized = normalize_effects_intensity(current)
    index = EFFECTS_INTENSITIES.index(normalized)
    return EFFECTS_INTENSITIES[(index - 1) % len(EFFECTS_INTENSITIES)]


def effective_intensity(
    intensity: object, *, reduced_motion: bool = False
) -> int:
    """Intensity actually applied: reduced motion overrides to 0."""
    if reduced_motion:
        return 0
    return normalize_effects_intensity(intensity)


def scale_shake(
    offset: tuple[int, int],
    intensity: object,
    *,
    reduced_motion: bool = False,
) -> tuple[int, int]:
    """Board-shake offset scaled by the effective intensity.

    Intensity 0 (or reduced motion) is exactly ``(0, 0)`` — the
    board never moves — and 50 halves each axis (rounded), so the
    judder keeps its shape at lower amplitude.
    """
    factor = effective_intensity(intensity, reduced_motion=reduced_motion)
    if factor == 0:
        return (0, 0)
    if factor == 100:
        return offset
    return (
        round(offset[0] * factor / 100),
        round(offset[1] * factor / 100),
    )


def scale_flash(
    flash: float,
    intensity: object,
    *,
    reduced_motion: bool = False,
) -> float:
    """Hit-flash strength 0..1 scaled by the effective intensity.

    Intensity 0 (or reduced motion) means no flash at all; the
    floating damage number still marks the hit.
    """
    factor = effective_intensity(intensity, reduced_motion=reduced_motion)
    clamped = max(0.0, min(1.0, flash))
    return clamped * factor / 100


def hitstop_duration_ms(
    damage: int,
    *,
    killed: bool = False,
    intensity: object = DEFAULT_EFFECTS_INTENSITY,
    reduced_motion: bool = False,
) -> int:
    """Freeze length for one hit, or 0 for no hit-stop.

    Only impactful hits stop time: ``IMPACT_DAMAGE``+ damage, or a
    killing blow of any size. At full intensity the freeze grows
    from ``HITSTOP_MIN_MS`` with damage, capped at
    ``HITSTOP_MAX_MS`` (a kill always takes the cap); 50% intensity
    halves it; 0% or reduced motion disables it entirely.
    """
    factor = effective_intensity(intensity, reduced_motion=reduced_motion)
    if factor == 0 or damage <= 0:
        return 0
    if not killed and damage < IMPACT_DAMAGE:
        return 0
    if killed:
        base = HITSTOP_MAX_MS
    else:
        base = min(
            HITSTOP_MAX_MS,
            HITSTOP_MIN_MS + 3 * (damage - IMPACT_DAMAGE),
        )
    return round(base * factor / 100)


class HitStopClock:
    """Maps real time to animation time, freezing on hit-stop.

    The renderer asks :meth:`animation_ms` for the clock every
    effect reads (slides, bob, flash, floaters, flicker); when a
    hit lands it calls :meth:`trigger`, and animation time holds
    still for the freeze while real time — input, turns, the
    event loop — flows on untouched. After the freeze, animation
    time resumes from the frozen value, lagging real time by the
    stopped total; nothing ever jumps or rewinds.
    """

    def __init__(self) -> None:
        self._reset_state()

    def _reset_state(self) -> None:
        self._offset_ms = 0  # total real time spent frozen
        self._stop_start_real: int | None = None
        self._stop_until_real: int | None = None
        self._frozen_anim_ms: int | None = None
        self._last_real_ms: int | None = None

    def reset(self) -> None:
        """Forget all stopped time (new session / clock restart)."""
        self._reset_state()

    @property
    def frozen(self) -> bool:
        """True while a freeze is in effect."""
        return self._stop_until_real is not None

    def trigger(self, real_ms: int, duration_ms: int) -> bool:
        """Freeze animation time for ``duration_ms`` from ``real_ms``.

        Returns False (no freeze) for a non-positive duration.
        Triggering during a freeze extends it to cover the new
        hit, capped at ``HITSTOP_TOTAL_CAP_MS`` from the original
        freeze start, so chained hits cannot lock the animation.
        """
        if duration_ms <= 0:
            return False
        if self._stop_until_real is not None and real_ms < self._stop_until_real:
            start = self._stop_start_real
            cap = (start if start is not None else real_ms) + (
                HITSTOP_TOTAL_CAP_MS
            )
            self._stop_until_real = min(
                cap, max(self._stop_until_real, real_ms + duration_ms)
            )
            return True
        self._settle(real_ms)
        self._stop_start_real = real_ms
        self._stop_until_real = real_ms + duration_ms
        self._frozen_anim_ms = real_ms - self._offset_ms
        return True

    def animation_ms(self, real_ms: int, *, enabled: bool = True) -> int:
        """Animation-clock time for real time ``real_ms``.

        ``enabled=False`` (intensity cycled to 0 / reduced motion
        switched on mid-freeze) ends any freeze immediately,
        continuing from the frozen value with no jump. A real
        clock going backwards resets the mapping cleanly.
        """
        if self._last_real_ms is not None and real_ms < self._last_real_ms:
            self.reset()
        self._last_real_ms = real_ms
        if not enabled and self._stop_until_real is not None:
            # Settle as if the freeze ended right now: animation
            # time continues from the frozen value.
            frozen = self._frozen_anim_ms
            self._offset_ms = real_ms - (
                frozen if frozen is not None else real_ms
            )
            self._stop_start_real = None
            self._stop_until_real = None
            self._frozen_anim_ms = None
        self._settle(real_ms)
        if (
            self._stop_until_real is not None
            and self._frozen_anim_ms is not None
            and real_ms < self._stop_until_real
        ):
            return self._frozen_anim_ms
        return real_ms - self._offset_ms

    def _settle(self, real_ms: int) -> None:
        """Fold a finished freeze into the accumulated offset."""
        if (
            self._stop_until_real is not None
            and self._stop_start_real is not None
            and real_ms >= self._stop_until_real
        ):
            self._offset_ms += self._stop_until_real - self._stop_start_real
            self._stop_start_real = None
            self._stop_until_real = None
            self._frozen_anim_ms = None
