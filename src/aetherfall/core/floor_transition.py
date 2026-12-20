"""Floor-descent transition timing/geometry (pure, headless).

When the hero takes the stairs, ``Game.descend`` swaps the floor
immediately (rules, saves, and RNG never wait on presentation) and
queues a ``FloorTransition`` for the renderer: darkness irises in
around the hero over the old floor's snapshot, a "Depth N — biome"
banner fades in during the dark hold, then the iris opens on the
new floor. Everything here is deterministic math on millisecond
timestamps — no pygame, no RNG — so a frame renders identically in
tests and in play, like ``core/motion.py``.

Accessibility contract (mirrors the other juice settings):

- Effects intensity 0: ``MODE_INSTANT`` — no transition is queued
  at all; the floor simply cuts, exactly as before this feature.
- Reduced motion: ``MODE_FADE`` — a quick (~240ms) fade to black
  and back with the banner, no iris motion. (Reduced motion wins
  over intensity 50/100 for the *shape* of the effect, but an
  explicit intensity 0 still means instant.)
- The banner names depth and biome in text, never color alone,
  and its font sizes follow the large-text HUD setting.

Input contract: the transition is presentation only and lasts at
most ``IRIS_DURATION_MS``; any keypress skips it (``skip()``), so
it can never block input longer than the animation itself.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from aetherfall.core.motion import clamp01, ease_out_cubic

TransitionMode = Literal["iris", "fade", "instant"]

MODE_IRIS: TransitionMode = "iris"
MODE_FADE: TransitionMode = "fade"
MODE_INSTANT: TransitionMode = "instant"

# Iris timeline (~600ms total): close over the old floor, hold in
# darkness while the banner settles, open on the new floor.
IRIS_DURATION_MS = 600
IRIS_CLOSE_MS = 240
IRIS_HOLD_END_MS = 360
# The iris never quite seals: a small torch-glow hole stays around
# the hero through the hold, like light in a stairwell shaft.
IRIS_MIN_RADIUS_PX = 20.0
# Banner fade windows on the iris timeline.
_BANNER_IN_START_MS = 120
_BANNER_IN_END_MS = 300
_BANNER_OUT_START_MS = 420
_BANNER_OUT_END_MS = IRIS_DURATION_MS

# Reduced-motion fade timeline (~240ms): quick dip to black with
# the banner, no moving geometry.
FADE_DURATION_MS = 240
FADE_IN_MS = 100
FADE_HOLD_END_MS = 140
_FADE_BANNER_IN_START_MS = 60
_FADE_BANNER_IN_END_MS = 110

# Concentric stairwell-shaft rings shown while the iris closes and
# holds: (radius as a fraction of the cover radius, peak alpha).
# They contract slightly as the darkness closes in.
_SHAFT_RINGS: tuple[tuple[float, int], ...] = (
    (0.16, 70),
    (0.30, 52),
    (0.46, 38),
)


def transition_mode(
    *, reduced_motion: bool, effects_intensity: int
) -> TransitionMode:
    """Which transition the current settings ask for.

    Intensity 0 is an instant cut even under reduced motion (the
    player explicitly turned effects off); reduced motion with
    effects on gets the quick fade instead of the iris.
    """
    if effects_intensity <= 0:
        return MODE_INSTANT
    if reduced_motion:
        return MODE_FADE
    return MODE_IRIS


def duration_ms(mode: TransitionMode) -> int:
    """Total animation length for ``mode`` (0 for an instant cut)."""
    if mode == MODE_IRIS:
        return IRIS_DURATION_MS
    if mode == MODE_FADE:
        return FADE_DURATION_MS
    return 0


def banner_text(depth: int, biome_name: str) -> str:
    """Banner title, e.g. ``Depth 3 — Mossy Depths``."""
    return f"Depth {max(1, depth)} — {biome_name}"


def banner_font_size(large_text: bool) -> int:
    """Banner title size; follows the large-text HUD setting."""
    return 42 if large_text else 32


def banner_subtitle_font_size(large_text: bool) -> int:
    """Banner tagline size; follows the large-text HUD setting."""
    return 26 if large_text else 20


def cover_radius(
    center: tuple[float, float], width: int, height: int
) -> float:
    """Radius from ``center`` that covers the whole ``width``x``height``.

    The farthest corner decides, so an iris at this radius leaves
    no dark corner behind when fully open (or fully closed-in
    reverse at the first closing frame).
    """
    cx, cy = center
    return max(
        math.hypot(cx - x, cy - y)
        for x in (0.0, float(width))
        for y in (0.0, float(height))
    )


def ease_in_cubic(fraction: float) -> float:
    """Ease-in cubic: gentle start, accelerating close, exact ends."""
    fraction = clamp01(fraction)
    return fraction**3


def _banner_alpha_iris(elapsed_ms: int) -> float:
    if elapsed_ms < _BANNER_IN_START_MS:
        return 0.0
    if elapsed_ms < _BANNER_IN_END_MS:
        span = _BANNER_IN_END_MS - _BANNER_IN_START_MS
        return clamp01((elapsed_ms - _BANNER_IN_START_MS) / span)
    if elapsed_ms < _BANNER_OUT_START_MS:
        return 1.0
    span = _BANNER_OUT_END_MS - _BANNER_OUT_START_MS
    return 1.0 - clamp01((elapsed_ms - _BANNER_OUT_START_MS) / span)


@dataclass(frozen=True)
class TransitionFrame:
    """One resolved animation frame; the renderer only paints it."""

    # "closing" / "hold" / "opening" (iris), "fading_in" /
    # "fading_out" (fade; the hold rides the end of fading_in),
    # or "done".
    phase: str
    # Overall progress 0..1 across the mode's duration.
    progress: float
    # Darkness opacity 0..1. Iris mode is 1 outside the hole (the
    # geometry carries the effect); fade mode ramps this instead.
    darkness_alpha: float
    # Iris hole radius in px, or None when there is no iris
    # (fade mode, or finished).
    iris_radius_px: float | None
    # Depth banner opacity 0..1.
    banner_alpha: float
    # True while the old floor's snapshot should be painted under
    # the darkness (closing / fading in), False once the new
    # floor is being revealed.
    show_snapshot: bool
    done: bool


_DONE_FRAME = TransitionFrame(
    phase="done",
    progress=1.0,
    darkness_alpha=0.0,
    iris_radius_px=None,
    banner_alpha=0.0,
    show_snapshot=False,
    done=True,
)


class FloorTransition:
    """A queued descent transition; transient, never saved.

    ``Game.descend`` creates it (unless the mode is instant) and
    the first drawn frame stamps ``start`` with the real clock, so
    headless logic tests never need a clock and the animation
    cannot be half-over before its first frame. ``skip`` ends it
    immediately — any keypress during the animation calls it.
    """

    def __init__(
        self,
        *,
        depth: int,
        biome_name: str,
        tagline: str = "",
        mode: TransitionMode = MODE_IRIS,
    ) -> None:
        self.depth = max(1, depth)
        self.biome_name = biome_name
        self.tagline = tagline
        self.mode = mode
        self._started_ms: int | None = None
        self._skipped = False

    @property
    def title(self) -> str:
        return banner_text(self.depth, self.biome_name)

    @property
    def started(self) -> bool:
        return self._started_ms is not None

    def start(self, now_ms: int) -> None:
        """Stamp the animation clock on the first drawn frame."""
        if self._started_ms is None:
            self._started_ms = now_ms

    def skip(self) -> None:
        """End the transition now (any keypress skips it)."""
        self._skipped = True

    def is_done(self, now_ms: int) -> bool:
        """True once finished/skipped/instant at ``now_ms``.

        An unstarted transition is not done: it has not had its
        first frame yet, so a keypress still counts as a skip.
        """
        if self._skipped or self.mode == MODE_INSTANT:
            return True
        if self._started_ms is None:
            return False
        return now_ms - self._started_ms >= duration_ms(self.mode)

    def frame(
        self,
        now_ms: int,
        *,
        center: tuple[float, float],
        width: int,
        height: int,
    ) -> TransitionFrame:
        """Resolve the frame at ``now_ms`` for a ``width``x``height`` view.

        Before ``start`` this resolves as elapsed 0 (the opening
        frame), so callers can peek without stamping the clock.
        """
        if self._skipped or self.mode == MODE_INSTANT:
            return _DONE_FRAME
        elapsed = (
            0 if self._started_ms is None else now_ms - self._started_ms
        )
        elapsed = max(0, elapsed)
        if self.mode == MODE_FADE:
            return self._fade_frame(elapsed)
        return self._iris_frame(elapsed, center, width, height)

    def shaft_rings(
        self, now_ms: int, *, cover_radius_px: float
    ) -> tuple[tuple[float, int], ...]:
        """Stairwell-shaft rings: ``(radius_px, alpha)`` pairs.

        Visible while the iris closes and holds, contracting as
        the darkness comes in; empty for fade/instant/opening, so
        reduced motion never sees moving geometry.
        """
        if self.mode != MODE_IRIS or self._skipped:
            return ()
        elapsed = (
            0 if self._started_ms is None else now_ms - self._started_ms
        )
        if elapsed < 0 or elapsed >= IRIS_HOLD_END_MS:
            return ()
        close = clamp01(elapsed / IRIS_CLOSE_MS)
        contract = 1.0 - 0.35 * ease_in_cubic(close)
        # Rings brighten as the floor darkens, then hold.
        alpha_scale = 0.35 + 0.65 * close
        return tuple(
            (cover_radius_px * fraction * contract, round(alpha * alpha_scale))
            for fraction, alpha in _SHAFT_RINGS
        )

    def _iris_frame(
        self,
        elapsed: int,
        center: tuple[float, float],
        width: int,
        height: int,
    ) -> TransitionFrame:
        if elapsed >= IRIS_DURATION_MS:
            return _DONE_FRAME
        cover = cover_radius(center, width, height)
        span = cover - IRIS_MIN_RADIUS_PX
        if elapsed < IRIS_CLOSE_MS:
            phase = "closing"
            radius = IRIS_MIN_RADIUS_PX + span * (
                1.0 - ease_in_cubic(elapsed / IRIS_CLOSE_MS)
            )
            show_snapshot = True
        elif elapsed < IRIS_HOLD_END_MS:
            phase = "hold"
            radius = IRIS_MIN_RADIUS_PX
            show_snapshot = False
        else:
            phase = "opening"
            open_span = IRIS_DURATION_MS - IRIS_HOLD_END_MS
            radius = IRIS_MIN_RADIUS_PX + span * ease_out_cubic(
                (elapsed - IRIS_HOLD_END_MS) / open_span
            )
            show_snapshot = False
        return TransitionFrame(
            phase=phase,
            progress=elapsed / IRIS_DURATION_MS,
            darkness_alpha=1.0,
            iris_radius_px=radius,
            banner_alpha=_banner_alpha_iris(elapsed),
            show_snapshot=show_snapshot,
            done=False,
        )

    def _fade_frame(self, elapsed: int) -> TransitionFrame:
        if elapsed >= FADE_DURATION_MS:
            return _DONE_FRAME
        if elapsed < FADE_IN_MS:
            phase = "fading_in"
            darkness = ease_out_cubic(elapsed / FADE_IN_MS)
            show_snapshot = True
        elif elapsed < FADE_HOLD_END_MS:
            phase = "fading_in"
            darkness = 1.0
            show_snapshot = True
        else:
            phase = "fading_out"
            span = FADE_DURATION_MS - FADE_HOLD_END_MS
            darkness = 1.0 - clamp01((elapsed - FADE_HOLD_END_MS) / span)
            show_snapshot = False
        if elapsed < _FADE_BANNER_IN_START_MS:
            banner = 0.0
        elif elapsed < _FADE_BANNER_IN_END_MS:
            span = _FADE_BANNER_IN_END_MS - _FADE_BANNER_IN_START_MS
            banner = clamp01((elapsed - _FADE_BANNER_IN_START_MS) / span)
        elif elapsed < FADE_HOLD_END_MS:
            banner = 1.0
        else:
            span = FADE_DURATION_MS - FADE_HOLD_END_MS
            banner = 1.0 - clamp01((elapsed - FADE_HOLD_END_MS) / span)
        return TransitionFrame(
            phase=phase,
            progress=elapsed / FADE_DURATION_MS,
            darkness_alpha=darkness,
            iris_radius_px=None,
            banner_alpha=banner,
            show_snapshot=show_snapshot,
            done=False,
        )
