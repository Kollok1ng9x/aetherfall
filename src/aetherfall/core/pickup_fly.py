"""Item pickup fly-to-HUD animation (presentation only).

When the hero picks something up, a small mote in the item's
kind-shape arcs from the pickup tile down to the HUD line that
counts it (the inventory-counts line, or the armor/weapon line
for equipment), trailing a soft wake and landing with a brief
arrival ring. The inventory count itself changes instantly, as
before — the mote is pure feedback that says *where the thing
went*, so a pickup never feels like it vanished.

Kind is encoded by shape, never color alone, so the colorblind
palette loses nothing:

* ``potion`` circle, ``ammo`` triangle, ``bomb`` square,
  ``smoke`` hexagon, ``scroll`` vertical bar, ``key`` ring,
  ``armor`` shield (pentagon), ``melee_weapon`` blade (tall
  diamond), ``weapon`` chevron, ``gold``/unknown diamond.

The turn that picks an item up has no render clock, so pickups
are *queued* during the turn (like ``VisualEffects.queue_burst``)
and materialise on the next drawn frame, staggered a beat apart
when several items are grabbed in one step. Everything is
deterministic from item key/kind/tile and the animation clock:
no gameplay RNG is consumed, nothing is saved, and the tracker
never feeds back into rules, FOV, or input.

Accessibility contract:

* Reduced motion is instant: no arc, no trail, no ring — the
  pickup simply lands in the HUD as it always has.
* Effects intensity 0 removes the animation entirely; 50 dims
  alpha and thins the trail.
* The renderer (``pickup_fly_render.py``) collapses the shapes
  fallback to a simple diamond mote for every kind and remaps
  colors through ``core/palette.item_color`` (Okabe-Ito under
  the colorblind palette, bright primaries in high contrast).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from aetherfall.core.effects import normalize_effects_intensity

# Flight time for one mote: long enough to follow across the
# board, short enough that the next turn never waits on it
# (input never waits regardless — this is render-only).
FLY_MS = 650
# Arrival ring lifetime once the mote lands on the HUD line.
ARRIVAL_MS = 240
# Gap between motes queued in the same step, so a stack of
# pickups reads as a little procession instead of one blob.
STAGGER_MS = 80
# Hard cap on simultaneous motes; a hoard step drops the oldest
# pending motes rather than flooding the screen.
MAX_MOTES = 12
# Trail samples behind the mote (full intensity; halved at 50).
TRAIL_POINTS = 7
# Each trail sample sits this fraction of the flight behind the
# one ahead of it, along the same arc.
TRAIL_STEP = 0.045

KIND_SHAPES = {
    "potion": "circle",
    "ammo": "triangle",
    "bomb": "square",
    "smoke": "hexagon",
    "scroll": "bar",
    "key": "ring",
    "armor": "shield",
    "melee_weapon": "blade",
    "weapon": "chevron",
    "gold": "diamond",
}
DEFAULT_SHAPE = "diamond"
# Kinds counted on the HUD armor/weapon line instead of the
# inventory-counts line; their motes land there.
EQUIPMENT_KINDS = frozenset({"armor", "melee_weapon", "weapon"})

_DEFAULT_COLOR = (240, 220, 120)


def shape_for_kind(kind: object) -> str:
    """Mote silhouette for an item kind (diamond when unknown)."""
    return KIND_SHAPES.get(str(kind or ""), DEFAULT_SHAPE)


def hud_target_px(
    board_width_px: int,
    hud_top_px: int,
    *,
    kind: object = "",
    large_text: bool = False,
) -> tuple[float, float]:
    """Where a mote lands: on the HUD line that counts the item.

    Mirrors ``main.draw``'s HUD layout (normal text: equipment
    line at ``hud_top + 6``, inventory counts one 20px row
    below; large text: 21px rows from ``hud_top + 4`` with the
    counts on the third row). The x sits over the left-hand
    counts, clear of the minimap/HP-bar column on the right, in
    both text sizes — the mote never covers the minimap.
    """
    x = float(max(24, min(112, board_width_px - 24)))
    if str(kind or "") in EQUIPMENT_KINDS:
        y = hud_top_px + (37 if large_text else 16)
    else:
        y = hud_top_px + (58 if large_text else 36)
    return (x, float(y))


def ease_in_out_cubic(t: float) -> float:
    """Smooth accelerate-then-settle easing, clamped to 0..1."""
    t = max(0.0, min(1.0, t))
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def _bow_sign(key: str, position: tuple[int, int]) -> float:
    """Deterministic arc bow direction (+1/-1) from key + tile.

    A stable hash (no RNG) so two motes from the same tile bow
    apart slightly instead of tracing the identical path.
    """
    seed = position[0] * 374761393 + position[1] * 668265263
    for char in key:
        seed = seed * 31 + ord(char)
    return 1.0 if seed % 2 else -1.0


def fly_position(
    start: tuple[float, float],
    target: tuple[float, float],
    t: float,
    *,
    bow: float = 1.0,
) -> tuple[float, float]:
    """Mote centre at flight fraction ``t`` (0 at tile, 1 at HUD).

    Travel is eased (gentle lift-off, settle into the HUD) and
    lifted by a sine arc whose height grows with distance —
    capped so a pickup at the bottom of the board still arcs
    visibly and one at the top never leaves the screen — plus a
    small sideways bow so the path curves like a tossed coin
    rather than sliding down a ruler.
    """
    t = max(0.0, min(1.0, t))
    eased = ease_in_out_cubic(t)
    dx = target[0] - start[0]
    dy = target[1] - start[1]
    distance = math.hypot(dx, dy)
    arc = max(26.0, min(110.0, distance * 0.18))
    lift = math.sin(math.pi * t) * arc
    # Sideways bow, perpendicular-ish (horizontal here, since
    # flights are mostly downward), fading at both ends.
    bow_px = math.sin(math.pi * t) * min(36.0, distance * 0.06) * bow
    return (
        start[0] + dx * eased + bow_px,
        start[1] + dy * eased - lift,
    )


def _clean_color(color: object) -> tuple[int, int, int]:
    """An RGB triple from item data; junk means the default gold."""
    if isinstance(color, (tuple, list)) and len(color) == 3:
        cleaned = []
        for channel in color:
            if isinstance(channel, bool) or not isinstance(
                channel, (int, float)
            ):
                return _DEFAULT_COLOR
            cleaned.append(max(0, min(255, round(channel))))
        return (cleaned[0], cleaned[1], cleaned[2])
    return _DEFAULT_COLOR


@dataclass(frozen=True)
class TrailPoint:
    """One fading wake sample behind a flying mote."""

    x: float
    y: float
    alpha: int
    radius_px: float


@dataclass(frozen=True)
class PickupFlyFrame:
    """One mote resolved for one frame (pixel space)."""

    key: str
    kind: str
    shape: str
    color: tuple[int, int, int]
    x: float
    y: float
    # Flight fraction 0..1 (1.0 throughout the arrival ring).
    progress: float
    # Mote size multiplier: pops up on lift-off, shrinks as it
    # settles into the HUD line.
    scale: float
    alpha: int
    trail: tuple[TrailPoint, ...]
    # Arrival ring at the HUD target (0 alpha while flying).
    ring_radius_px: float
    ring_alpha: int
    target: tuple[float, float]


@dataclass
class _Mote:
    key: str
    kind: str
    color: tuple[int, int, int]
    position: tuple[int, int]
    bow: float
    start_ms: int | None = None  # set on the first drawn frame


@dataclass
class PickupFlyTracker:
    """Queued + flying pickup motes (transient, never saved).

    ``queue`` is called by the game during the pickup turn;
    ``frames`` is called by ``draw`` with the animation clock
    and resolves (and prunes) everything for that frame.
    """

    _pending: list[_Mote] = field(default_factory=list)
    _active: list[_Mote] = field(default_factory=list)
    _last_ms: int | None = None

    def reset(self) -> None:
        """Drop every mote (new floor / load / restart)."""
        self._pending.clear()
        self._active.clear()
        self._last_ms = None

    def queue(self, item: object) -> bool:
        """Queue a mote for a picked-up item (duck-typed).

        Reads ``key``/``kind``/``color``/``position`` off the
        item; anything missing degrades to a plain diamond from
        the origin tile rather than raising mid-turn. Returns
        False only when the cap dropped this mote.
        """
        position = getattr(item, "position", (0, 0))
        if not (
            isinstance(position, (tuple, list)) and len(position) == 2
        ):
            position = (0, 0)
        tile = (int(position[0]), int(position[1]))
        key = str(getattr(item, "key", "") or "")
        mote = _Mote(
            key=key,
            kind=str(getattr(item, "kind", "") or ""),
            color=_clean_color(getattr(item, "color", None)),
            position=tile,
            bow=_bow_sign(key, tile),
        )
        self._pending.append(mote)
        # Cap the total: oldest pending motes go first (they are
        # the stalest news); active flights always finish.
        while len(self._pending) + len(self._active) > MAX_MOTES:
            if len(self._pending) <= 1:
                self._pending.pop()
                return False
            self._pending.pop(0)
        return True

    def frames(
        self,
        now_ms: int,
        *,
        tile_size: int,
        target,
        intensity: object = 100,
        reduced_motion: bool = False,
    ) -> tuple[PickupFlyFrame, ...]:
        """Resolve every mote for one frame, pruning finished ones.

        ``target`` is the HUD landing point in pixels, or a
        callable ``kind -> (x, y)`` when equipment and inventory
        motes land on different HUD lines (see
        :func:`hud_target_px`). Reduced motion and intensity 0
        are instant: everything is dropped and nothing resolves,
        so toggling either mid-flight stills the screen at once.
        """
        level = normalize_effects_intensity(intensity)
        if reduced_motion or level == 0:
            self.reset()
            return ()
        if self._last_ms is not None and now_ms < self._last_ms:
            # Clock went backwards (tests, new session): restart
            # active flights from now instead of freezing them.
            for mote in self._active:
                mote.start_ms = now_ms
        self._last_ms = now_ms
        # Materialise queued pickups, staggered in queue order
        # behind anything already waiting to launch.
        launch = now_ms
        for mote in self._active:
            if mote.start_ms is not None and mote.start_ms >= launch:
                launch = mote.start_ms + STAGGER_MS
        for mote in self._pending:
            mote.start_ms = launch
            launch += STAGGER_MS
            self._active.append(mote)
        self._pending.clear()

        alpha_factor = level / 100.0
        trail_points = TRAIL_POINTS if level >= 100 else TRAIL_POINTS // 2
        resolved: list[PickupFlyFrame] = []
        still_active: list[_Mote] = []
        for mote in self._active:
            assert mote.start_ms is not None
            age = now_ms - mote.start_ms
            if age < 0:
                still_active.append(mote)  # staggered, not launched
                continue
            if age >= FLY_MS + ARRIVAL_MS:
                continue  # landed and ring faded: done
            still_active.append(mote)
            landing = target(mote.kind) if callable(target) else target
            landing = (float(landing[0]), float(landing[1]))
            start = (
                (mote.position[0] + 0.5) * tile_size,
                (mote.position[1] + 0.5) * tile_size,
            )
            progress = min(1.0, age / FLY_MS)
            x, y = fly_position(start, landing, progress, bow=mote.bow)
            # Pop on lift-off, shrink into the HUD line.
            scale = 0.75 + 0.45 * math.sin(math.pi * min(1.0, progress * 1.15))
            scale *= 1.0 - 0.35 * ease_in_out_cubic(progress)
            # Fade in fast (no pop at the tile), hold, then ease
            # out over the last stretch so arrival is a settle,
            # not a vanish; the ring carries the landing beat.
            fade_in = min(1.0, progress / 0.08) if progress else 0.0
            fade_out = 1.0 - max(0.0, (progress - 0.85) / 0.15) * 0.55
            alpha = round(255 * fade_in * fade_out * alpha_factor)
            # During the arrival ring the wake dissolves with
            # the mote instead of hanging frozen along the arc.
            arrival_t = (
                max(0.0, (age - FLY_MS) / ARRIVAL_MS)
                if age >= FLY_MS
                else 0.0
            )
            trail: list[TrailPoint] = []
            for index in range(1, trail_points + 1):
                past = progress - index * TRAIL_STEP
                if past <= 0:
                    break
                tx, ty = fly_position(start, landing, past, bow=mote.bow)
                trail.append(
                    TrailPoint(
                        x=tx,
                        y=ty,
                        alpha=round(
                            120
                            * (1.0 - index / (trail_points + 1))
                            * (1.0 - arrival_t)
                            * alpha_factor
                        ),
                        radius_px=max(1.0, 4.5 - index * 0.45),
                    )
                )
            ring_radius = 0.0
            ring_alpha = 0
            if age >= FLY_MS:
                ring_t = (age - FLY_MS) / ARRIVAL_MS
                ring_radius = 6.0 + 16.0 * ease_in_out_cubic(ring_t)
                ring_alpha = round(200 * (1.0 - ring_t) * alpha_factor)
                alpha = round(alpha * (1.0 - ring_t))
            resolved.append(
                PickupFlyFrame(
                    key=mote.key,
                    kind=mote.kind,
                    shape=shape_for_kind(mote.kind),
                    color=mote.color,
                    x=x,
                    y=y,
                    progress=progress,
                    scale=scale,
                    alpha=max(0, min(255, alpha)),
                    trail=tuple(trail),
                    ring_radius_px=ring_radius,
                    ring_alpha=max(0, min(255, ring_alpha)),
                    target=landing,
                )
            )
        self._active = still_active
        return tuple(resolved)

    @property
    def pending_count(self) -> int:
        """Motes queued but not yet launched (tests/diagnostics)."""
        return len(self._pending)

    @property
    def active_count(self) -> int:
        """Motes launched and not yet pruned (tests/diagnostics)."""
        return len(self._active)
