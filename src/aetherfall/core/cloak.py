"""Hero cloak/scarf cloth trail (presentation only).

A short segmented ribbon pinned at the hero's shoulders and
simulated with verlet integration + distance constraints: it lags
behind movement, streams out on a dash, and sways gently in a
deterministic wind while idle. Everything here is pure/headless
(no pygame, no RNG stream): the same anchor positions and
timestamps always produce the same cloth, so a frame renders
identically in tests and in play, and no gameplay randomness is
ever consumed. The state lives in ``core/visuals.VisualEffects``
(frame-to-frame, like the glides); nothing is saved, so saves are
untouched and a load simply re-seeds the drape where the hero
stands. Teleports (blink/descend/load) re-seed instead of
streaking cloth across the floor.

Accessibility contract:

* Reduced motion *dampens* rather than removes: the wind stops,
  the drape stiffens to a near-static hang behind the hero, and
  movement lag is heavily damped, so the silhouette stays but
  nothing flutters.
* Effects intensity 0 removes the trail (pure juice; the hero
  sprite's own cloak body remains, so no information is lost);
  50 narrows/fades it. Reduced motion overrides intensity 0 with
  the static drape, matching "dampen, don't remove".
* Color derives from the palette (the hero sprite's cloak blue,
  with a gold/yellow trim tying it to the hero), so the
  colorblind and high-contrast remaps carry through; identity
  never relies on color alone — the ribbon hangs from the hero
  and the ``H`` glyph / silhouette are unchanged.
* Tasteful at 24px: the ribbon tapers from shoulder width to a
  point, alpha fades toward the hem, total length is ~1.25
  tiles, and the caller draws it under every entity and
  telegraph, so it can never hide a fighter, trap, or marker.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from aetherfall.core.effects import normalize_effects_intensity
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_HIGH_CONTRAST,
    normalize_palette,
)

Color = tuple[int, int, int]
Point = tuple[float, float]

# Chain shape at the approved 24px tile: 6 segments of 5px is a
# 30px ribbon — long enough to stream behind a dash into the
# tile just left, short enough to never wallpaper the board.
CLOAK_SEGMENTS = 6
CLOAK_SEGMENT_PX = 5.0
# Ribbon half-widths taper shoulder -> hem (full width ~9px at
# the shoulders, inside the hero sprite's cloak body).
CLOAK_BASE_HALF_WIDTH_PX = 5.5
CLOAK_TIP_HALF_WIDTH_PX = 1.4
# Alpha at the shoulders, fading toward the hem; intensity 50
# scales it down further (see ``segment_alpha``).
CLOAK_BASE_ALPHA = 235
CLOAK_TIP_ALPHA = 80

# Fixed simulation step: frame time is quantised to whole 1/60s
# steps (at most 4, so a hitched frame cannot explode the cloth),
# keeping the sim deterministic for a given timestamp sequence.
_STEP_MS = 1000.0 / 60.0
_MAX_STEPS = 4
# Anchor jumps beyond this are teleports, not movement: re-seed.
_SNAP_TILES = 2.5
# Anchor speed (px/s) above which the hero counts as moving and
# the facing (hence the rest drape direction) follows travel.
_FACING_SPEED_PX_S = 40.0
_MAX_ANCHOR_SPEED_PX_S = 700.0


def cloak_colors(palette: str) -> tuple[Color, Color]:
    """``(base, trim)`` cloak colors for a palette.

    Matches the hero sprite's cloak body exactly (default blue,
    Okabe-Ito blue for colorblind) with a gold/yellow trim that
    ties the ribbon to the hero's own palette color; high
    contrast brightens both so the drape reads on black floors.
    """
    normalized = normalize_palette(palette)
    if normalized == PALETTE_COLORBLIND:
        return (0, 114, 178), (240, 228, 66)
    if normalized == PALETTE_HIGH_CONTRAST:
        return (64, 156, 255), (255, 255, 0)
    return (70, 90, 200), (240, 200, 90)


def wind_vector(
    now_ms: int, *, reduced_motion: bool = False
) -> Point:
    """Deterministic idle wind, roughly -1..1 on each axis.

    Two incommensurate sines (no RNG), mostly horizontal with a
    smaller vertical lift, so the hem wanders instead of
    metronoming. Exactly ``(0, 0)`` under reduced motion.
    """
    if reduced_motion:
        return (0.0, 0.0)
    return (
        0.7 * math.sin(now_ms / 640.0)
        + 0.3 * math.sin(now_ms / 271.0 + 1.3),
        0.35 * math.sin(now_ms / 530.0 + 0.6),
    )


def segment_alpha(
    index: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> int:
    """Alpha of ribbon segment ``index`` (0 = shoulders).

    Fades toward the hem; intensity 50 fades the whole ribbon,
    intensity 0 removes it — unless reduced motion is on, where
    the static drape stays at a steady, gentler alpha.
    """
    fraction = index / max(1, CLOAK_SEGMENTS - 1)
    alpha = CLOAK_BASE_ALPHA + (CLOAK_TIP_ALPHA - CLOAK_BASE_ALPHA) * fraction
    if reduced_motion:
        return round(alpha * 0.85)
    normalized = normalize_effects_intensity(intensity)
    if normalized <= 0:
        return 0
    return round(alpha * (0.6 + 0.4 * normalized / 100))


def segment_half_width_px(
    index: int,
    *,
    tile_size: int = 24,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> float:
    """Half-width of segment ``index``: shoulder-wide, pointed hem."""
    fraction = index / max(1, CLOAK_SEGMENTS)
    width = CLOAK_BASE_HALF_WIDTH_PX + (
        CLOAK_TIP_HALF_WIDTH_PX - CLOAK_BASE_HALF_WIDTH_PX
    ) * fraction
    if not reduced_motion and normalize_effects_intensity(intensity) <= 50:
        width *= 0.8
    return width * tile_size / 24.0


@dataclass(frozen=True)
class CloakSegment:
    """One ribbon quad resolved for one frame.

    ``polygon`` is ``(left_i, right_i, right_{i+1}, left_{i+1})``
    in board pixels; ``shade`` darkens toward the hem so the
    cloth reads as folded fabric under the upper-left light.
    """

    polygon: tuple[Point, Point, Point, Point]
    index: int
    alpha: int
    shade: float


def _unit(vector: Point, fallback: Point = (0.0, 1.0)) -> Point:
    length = math.hypot(vector[0], vector[1])
    if length <= 1e-9:
        return fallback
    return (vector[0] / length, vector[1] / length)


@dataclass
class CloakSim:
    """Verlet cloth chain pinned at the hero's shoulders.

    Feed it the drawn shoulder anchor (board pixels) once per
    rendered frame; it returns the ribbon quads for that frame.
    State is presentation-only and disposable: ``reset`` (new
    floor/load/blink) re-seeds the drape at the next anchor.
    """

    points: list[Point] = field(default_factory=list)
    _previous: list[Point] = field(default_factory=list)
    _last_ms: int | None = None
    _last_anchor: Point | None = None
    facing: Point = (0.0, 1.0)

    def reset(self) -> None:
        self.points.clear()
        self._previous.clear()
        self._last_ms = None
        self._last_anchor = None
        self.facing = (0.0, 1.0)

    def _rest_direction(self) -> Point:
        """Where the cloth hangs at rest: down, trailing facing."""
        # Slight left bias: the scarf hangs over one shoulder,
        # so at idle it peeks beside the sprite instead of
        # dropping straight down its centre like a tail.
        return _unit(
            (-self.facing[0] * 0.55 - 0.3, 1.0 - self.facing[1] * 0.35)
        )

    def _seed(self, anchor: Point, segment_px: float) -> None:
        rest = self._rest_direction()
        self.points = [
            (
                anchor[0] + rest[0] * segment_px * index,
                anchor[1] + rest[1] * segment_px * index,
            )
            for index in range(CLOAK_SEGMENTS + 1)
        ]
        self._previous = list(self.points)

    def step(
        self,
        anchor: Point,
        now_ms: int,
        *,
        tile_size: int = 24,
        dash: bool = False,
        dash_direction: Point | None = None,
        reduced_motion: bool = False,
        intensity: object = 100,
    ) -> tuple[CloakSegment, ...]:
        """Advance the cloth to ``now_ms``; return ribbon quads.

        ``anchor`` is the shoulder pin in board pixels (it rides
        the hero's glide/bob, so the cloth follows movement and
        dash automatically); ``dash`` adds flutter and lift while
        a noted dash glide is active. Empty at intensity 0
        (unless reduced motion keeps the static drape).
        """
        if (
            not reduced_motion
            and normalize_effects_intensity(intensity) <= 0
        ):
            # Keep the chain warm so re-enabling does not pop,
            # but draw nothing.
            self._advance(
                anchor, now_ms, tile_size=tile_size, dash=dash,
                dash_direction=dash_direction,
                reduced_motion=reduced_motion,
            )
            return ()
        self._advance(
            anchor, now_ms, tile_size=tile_size, dash=dash,
            dash_direction=dash_direction,
            reduced_motion=reduced_motion,
        )
        return self._ribbon(
            tile_size=tile_size, intensity=intensity,
            reduced_motion=reduced_motion,
        )

    def _advance(
        self,
        anchor: Point,
        now_ms: int,
        *,
        tile_size: int,
        dash: bool,
        dash_direction: Point | None,
        reduced_motion: bool,
    ) -> None:
        segment_px = CLOAK_SEGMENT_PX * tile_size / 24.0
        if (
            not self.points
            or self._last_ms is None
            or self._last_anchor is None
            or now_ms < self._last_ms
            or math.hypot(
                anchor[0] - self._last_anchor[0],
                anchor[1] - self._last_anchor[1],
            )
            > _SNAP_TILES * tile_size
        ):
            # First frame, clock restart, or teleport: drape
            # fresh where the hero stands, never streak.
            if dash_direction is not None:
                self.facing = _unit(dash_direction, self.facing)
            self._seed(anchor, segment_px)
            self._last_ms = now_ms
            self._last_anchor = anchor
            return
        dt_ms = now_ms - self._last_ms
        if dt_ms <= 0:
            # Same frame re-drawn (tests, hit-stop freeze): the
            # cloth holds still; only the pin follows the anchor.
            self._pin(anchor, segment_px)
            self._last_anchor = anchor
            return
        # Anchor velocity drives facing + the air the cloth feels.
        velocity = (
            (anchor[0] - self._last_anchor[0]) * 1000.0 / dt_ms,
            (anchor[1] - self._last_anchor[1]) * 1000.0 / dt_ms,
        )
        speed = math.hypot(velocity[0], velocity[1])
        if speed > _MAX_ANCHOR_SPEED_PX_S:
            scale = _MAX_ANCHOR_SPEED_PX_S / speed
            velocity = (velocity[0] * scale, velocity[1] * scale)
            speed = _MAX_ANCHOR_SPEED_PX_S
        if dash and dash_direction is not None:
            self.facing = _unit(dash_direction, self.facing)
        elif speed > _FACING_SPEED_PX_S:
            self.facing = _unit(velocity, self.facing)
        steps = max(1, min(_MAX_STEPS, round(dt_ms / _STEP_MS)))
        for step_index in range(steps):
            # Interpolate the pin across substeps so a fast glide
            # drags the cloth smoothly instead of teleporting it.
            fraction = (step_index + 1) / steps
            pin = (
                self._last_anchor[0]
                + (anchor[0] - self._last_anchor[0]) * fraction,
                self._last_anchor[1]
                + (anchor[1] - self._last_anchor[1]) * fraction,
            )
            self._substep(
                pin,
                now_ms - dt_ms + dt_ms * fraction,
                segment_px=segment_px,
                velocity=velocity,
                dash=dash,
                reduced_motion=reduced_motion,
            )
        self._last_ms = now_ms
        self._last_anchor = anchor

    def _pin(self, anchor: Point, segment_px: float) -> None:
        if not self.points:
            self._seed(anchor, segment_px)
            return
        self.points[0] = anchor
        self._previous[0] = anchor
        self._constrain(segment_px)

    def _substep(
        self,
        anchor: Point,
        now_ms: float,
        *,
        segment_px: float,
        velocity: Point,
        dash: bool,
        reduced_motion: bool,
    ) -> None:
        h = _STEP_MS / 1000.0
        wind = wind_vector(int(now_ms), reduced_motion=reduced_motion)
        # Damping: reduced motion is stiff (cloth tracks the
        # drape), full motion is loose enough to lag and flutter.
        damping = math.exp(-(14.0 if reduced_motion else 9.0) * h)
        gravity = 700.0
        if dash and not reduced_motion:
            gravity *= 0.3  # the dash lifts the cloth
        new_points: list[Point] = [anchor]
        for index in range(1, len(self.points)):
            point = self.points[index]
            previous = self._previous[index]
            hem = index / CLOAK_SEGMENTS
            # Air drag opposite travel, growing toward the hem:
            # this is what streams the cloth behind a glide/dash.
            drag = (0.5 if dash else 0.22) * hem
            accel_x = -velocity[0] * drag
            accel_y = gravity - velocity[1] * drag
            new_points.append((
                point[0]
                + (point[0] - previous[0]) * damping
                + accel_x * h * h,
                point[1]
                + (point[1] - previous[1]) * damping
                + accel_y * h * h,
            ))
        self._previous = self.points
        self.points = new_points
        self._constrain(segment_px)
        # Shape blend toward the drape target (position-based
        # dynamics): pure verlet forces at 24px whip like a rigid
        # pendulum, so each point eases a fraction of the way to
        # where cloth would hang — down-trailing at rest, swayed
        # by wind at idle, streamed horizontal with flutter on a
        # dash. The fraction is small enough that a glide still
        # leaves the hem behind, large enough to settle in ~0.4s
        # without overswinging past the hero. Reduced motion
        # blends hard to a windless drape: near-static.
        if dash and not reduced_motion:
            flutter = 0.35 * math.sin(now_ms / 47.0)
            direction = _unit((
                -self.facing[0] - self.facing[1] * flutter,
                -self.facing[1] + 0.25 + self.facing[0] * flutter,
            ))
        else:
            direction = self._rest_direction()
        for index in range(1, len(self.points)):
            hem = index / CLOAK_SEGMENTS
            target = (
                anchor[0]
                + direction[0] * segment_px * index
                + wind[0] * (1.5 + 6.0 * hem) * hem,
                anchor[1]
                + direction[1] * segment_px * index
                + wind[1] * (1.0 + 3.0 * hem) * hem,
            )
            if reduced_motion:
                blend = 0.5
            elif dash:
                blend = 0.07 - 0.035 * hem
            else:
                blend = 0.11 - 0.055 * hem
            point = self.points[index]
            self.points[index] = (
                point[0] + (target[0] - point[0]) * blend,
                point[1] + (target[1] - point[1]) * blend,
            )
        self._constrain(segment_px)

    def _constrain(self, segment_px: float) -> None:
        """Enforce segment lengths, shoulders pinned (3 passes)."""
        for _ in range(3):
            for index in range(1, len(self.points)):
                head = self.points[index - 1]
                point = self.points[index]
                dx = point[0] - head[0]
                dy = point[1] - head[1]
                length = math.hypot(dx, dy)
                if length <= 1e-9:
                    rest = self._rest_direction()
                    self.points[index] = (
                        head[0] + rest[0] * segment_px,
                        head[1] + rest[1] * segment_px,
                    )
                    continue
                scale = segment_px / length
                self.points[index] = (
                    head[0] + dx * scale,
                    head[1] + dy * scale,
                )

    def _ribbon(
        self,
        *,
        tile_size: int,
        intensity: object,
        reduced_motion: bool,
    ) -> tuple[CloakSegment, ...]:
        if len(self.points) < 2:
            return ()
        # Left/right edge points from each chain point's tangent.
        left: list[Point] = []
        right: list[Point] = []
        for index, point in enumerate(self.points):
            if index == 0:
                tangent = (
                    self.points[1][0] - point[0],
                    self.points[1][1] - point[1],
                )
            elif index == len(self.points) - 1:
                tangent = (
                    point[0] - self.points[index - 1][0],
                    point[1] - self.points[index - 1][1],
                )
            else:
                tangent = (
                    self.points[index + 1][0]
                    - self.points[index - 1][0],
                    self.points[index + 1][1]
                    - self.points[index - 1][1],
                )
            unit = _unit(tangent)
            normal = (-unit[1], unit[0])
            half = segment_half_width_px(
                index, tile_size=tile_size, intensity=intensity,
                reduced_motion=reduced_motion,
            )
            left.append((
                point[0] + normal[0] * half,
                point[1] + normal[1] * half,
            ))
            right.append((
                point[0] - normal[0] * half,
                point[1] - normal[1] * half,
            ))
        segments = []
        for index in range(len(self.points) - 1):
            alpha = segment_alpha(
                index, intensity=intensity,
                reduced_motion=reduced_motion,
            )
            if alpha <= 0:
                continue
            segments.append(CloakSegment(
                polygon=(
                    left[index], right[index],
                    right[index + 1], left[index + 1],
                ),
                index=index,
                alpha=alpha,
                # Fold shading: darker toward the hem, with a
                # slight alternating fold so segments read as
                # cloth panels, not a flat ribbon.
                shade=(1.0 - 0.38 * index / CLOAK_SEGMENTS)
                * (0.94 if index % 2 else 1.0),
            ))
        return tuple(segments)
