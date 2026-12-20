"""Enemy spawn-in / reveal animation math (presentation only).

An enemy entering the hero's field of view used to pop onto the
board at full opacity in a single frame. Now the first reveal
materializes over ~200ms: the fighter fades in while rising a
few pixels into place and scaling up to full size, an expanding
ring marks the tile it appeared on, and a few motes converge
inward. Everything here is pure/headless: particle paths are
integer hashes of the fighter's key/name/tile and the caller
supplies the timestamps, never an RNG stream, so a frame renders
identically in tests and in play and no gameplay randomness
(layout, spawns, combat) can ever shift. Nothing is saved; the
logical tile, rules, and saves are untouched.

Accessibility contract:

* Reduced motion means *instant*: there is no animation at all
  (``resolve_spawn`` returns ``None``), the enemy simply appears
  exactly as before. It is not a slower or shorter fade.
* Effects intensity scales only the particle count (pure juice:
  0 means no motes); the fade/rise/ring always play, so the
  reveal cue itself never depends on the intensity setting.
* Meaning is never color alone: the ring's *shape* carries the
  tier — a circle for a normal enemy, a diamond for an elite, a
  double octagon for a boss — on top of the existing elite star /
  ``BOSS`` label, and the renderer derives colors from the
  palette so the colorblind remap carries through. The shapes
  fallback gets the same fade/rise/ring (particles are sprites
  only, matching the death-dissolve convention).
* The fade never starts invisible: the first frame is already
  well over a third opaque with the ring around it, so a newly
  revealed threat is readable immediately, and callers only ever
  resolve a state for a currently visible enemy (see
  :func:`is_first_reveal`), so nothing unseen is ever animated
  or revealed early.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

# ~200ms: long enough to read as materializing, short enough to
# never delay reading the board (input is never blocked anyway).
SPAWN_MS = 200
# Motes at full intensity (half at 50, none at 0); elite/boss
# reveals get a few more, matching their bigger ring.
MAX_SPAWN_PARTICLES = 10
MAX_SPAWN_PARTICLES_SPECIAL = 14
# Fade floor: the first frame is already plainly visible.
MIN_ALPHA = 110
# The fighter starts sunk this many px below its tile centre and
# rises into place, scaling from MIN_SCALE to full size.
SINK_PX = 6
MIN_SCALE = 0.78
# Ring radius as a fraction of the tile, expanding as it fades.
RING_START_FRACTION = 0.20
RING_END_FRACTION = 0.54
# Boss inner ring, as a fraction of the outer ring's radius.
BOSS_INNER_RING = 0.72


@dataclass(frozen=True)
class SpawnState:
    """One enemy's reveal resolved for one frame."""

    position: tuple[int, int]
    name: str
    key: str
    is_elite: bool
    is_boss: bool
    color: tuple[int, int, int]  # data-file color; palette maps it
    ring_kind: str  # "circle" | "diamond" | "octagon"
    progress: float  # 0 at reveal, 1 when settled
    alpha: int  # fighter alpha MIN_ALPHA..255
    scale: float  # fighter scale MIN_SCALE -> 1
    y_offset_px: int  # sunk below centre, SINK_PX -> 0
    ring_radius_fraction: float  # of tile size
    ring_alpha: int
    ring_width_px: int
    seed: int  # stable per-fighter hash for particles
    # (dx_px, dy_px, size_px, alpha) motes relative to tile center.
    particles: tuple[tuple[int, int, int, int], ...] = ()


def spawn_seed(key: str, name: str, position: tuple[int, int]) -> int:
    """Stable hash of who appeared where (never ``id()``/RNG).

    Same fighter revealed on the same tile always materializes
    the same way; a different species or tile converges
    differently.
    """
    value = 0x811C9DC5
    for char in f"spawn|{key}|{name}|{position[0]},{position[1]}":
        value = ((value ^ ord(char)) * 0x01000193) & 0xFFFFFFFF
    return value


def _hash01(seed: int, index: int) -> float:
    """Deterministic 0..1 hash of (seed, index)."""
    value = (seed ^ (index * 0x9E3779B1)) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 0x85EBCA6B) & 0xFFFFFFFF
    value = (value ^ (value >> 16)) & 0xFFFFFFFF
    return value / 0xFFFFFFFF


def _ease_out(progress: float) -> float:
    progress = max(0.0, min(1.0, progress))
    return 1.0 - (1.0 - progress) ** 3


def is_first_reveal(
    *,
    is_hero: bool,
    alive: bool,
    visible: bool,
    previously_visible: bool | None,
    already_revealed: bool,
    had_baseline: bool,
) -> bool:
    """True when this frame should start a reveal animation.

    Only a living enemy's *first* appearance animates: an enemy
    that was seen unseen and is now visible, or a brand-new
    fighter appearing in sight after the observer has baselined
    a frame (a mid-floor spawn). Enemies already visible on the
    very first observed frame (floor entry, load) only set the
    baseline — no mass fade-in — and leaving/re-entering view
    never re-animates. Unseen, dead, and hero fighters never
    animate, so the effect can never reveal anything early.
    """
    if is_hero or not alive or not visible or already_revealed:
        return False
    if previously_visible is False:
        return True
    return previously_visible is None and had_baseline


def ring_kind(*, is_elite: bool = False, is_boss: bool = False) -> str:
    """Ring shape for a tier: boss octagon, elite diamond, else circle.

    Shape first, color second: the tiers stay distinct in
    grayscale, in the shapes fallback, and in both palettes. (A
    fighter is never both boss and elite; boss wins if asked.)
    """
    if is_boss:
        return "octagon"
    if is_elite:
        return "diamond"
    return "circle"


def ring_points(
    kind: str, radius_px: float
) -> tuple[tuple[float, float], ...]:
    """Ring outline points relative to the tile centre.

    A 20-gon reads as a circle at 24px tiles; the diamond points
    up/down/left/right and the octagon is flat-topped, so all
    three silhouettes differ at a glance. Unknown kinds fall
    back to the circle.
    """
    sides = {"diamond": 4, "octagon": 8}.get(kind, 20)
    # Diamond/octagon vertices start at the top; the octagon is
    # rotated half a step so it presents flat top/bottom edges.
    start = -math.pi / 2
    if kind == "octagon":
        start += math.pi / sides
    return tuple(
        (
            radius_px * math.cos(start + 2.0 * math.pi * index / sides),
            radius_px * math.sin(start + 2.0 * math.pi * index / sides),
        )
        for index in range(sides)
    )


def spawn_progress(
    start_ms: int, now_ms: int, *, reduced_motion: bool = False
) -> float | None:
    """0..1 progress, or ``None`` before/after (or reduced motion).

    Reduced motion is instant — no window at all — rather than
    a shortened one.
    """
    if reduced_motion:
        return None
    elapsed = now_ms - start_ms
    if elapsed < 0 or elapsed >= SPAWN_MS:
        return None
    return elapsed / SPAWN_MS


def spawn_alpha(progress: float) -> int:
    """Fighter alpha: MIN_ALPHA at reveal, easing to full 255."""
    eased = _ease_out(progress)
    return round(MIN_ALPHA + (255 - MIN_ALPHA) * eased)


def spawn_scale(progress: float) -> float:
    """Fighter scale MIN_SCALE -> 1, easing out as it settles."""
    return MIN_SCALE + (1.0 - MIN_SCALE) * _ease_out(progress)


def spawn_y_offset_px(progress: float) -> int:
    """Sink below tile centre in px: SINK_PX -> 0 (the rise)."""
    return round(SINK_PX * (1.0 - _ease_out(progress)))


def ring_radius_fraction(progress: float) -> float:
    """Ring radius as a tile fraction, expanding as it fades."""
    eased = _ease_out(progress)
    return RING_START_FRACTION + (
        RING_END_FRACTION - RING_START_FRACTION
    ) * eased


def ring_alpha(progress: float) -> int:
    """Ring alpha: strong at reveal, gone as the fighter settles."""
    progress = max(0.0, min(1.0, progress))
    return round(235 * (1.0 - progress) ** 1.2)


def particle_count(
    intensity: object = 100, *, special: bool = False
) -> int:
    """Mote count for an effects intensity (0/50/100 -> 0/half/full)."""
    maximum = MAX_SPAWN_PARTICLES_SPECIAL if special else MAX_SPAWN_PARTICLES
    return round(maximum * normalize_effects_intensity(intensity) / 100)


def spawn_particles(
    seed: int,
    progress: float,
    *,
    intensity: object = 100,
    special: bool = False,
    reduced_motion: bool = False,
) -> tuple[tuple[int, int, int, int], ...]:
    """Converging motes ``(dx, dy, size, alpha)`` from tile center.

    Each mote starts out near the ring on a hashed heading and
    drifts inward and slightly up as the fighter materializes,
    fading as it arrives — the reverse of the death dissolve's
    outward chunks. Pure functions of (seed, index, progress):
    no RNG stream, same frame every time. Reduced motion and
    intensity 0 mean no motes at all.
    """
    if reduced_motion:
        return ()
    count = particle_count(intensity, special=special)
    if count <= 0 or progress <= 0.0 or progress >= 1.0:
        return ()
    particles = []
    for index in range(count):
        # Slight stagger so motes do not arrive in lockstep.
        birth = 0.25 * _hash01(seed, 1000 + index)
        if progress <= birth:
            continue
        local = min(1.0, (progress - birth) / (1.0 - birth))
        angle = _hash01(seed, 2000 + index) * 2.0 * math.pi
        start_radius = 12.0 + 4.0 * _hash01(seed, 3000 + index)
        radius = start_radius + (3.5 - start_radius) * _ease_out(local)
        dx = round(math.cos(angle) * radius)
        dy = round(math.sin(angle) * radius * 0.75 - 3.0 * local)
        size = 1 + int(_hash01(seed, 4000 + index) * 2)  # 1..2px
        alpha = round(220 * math.sin(math.pi * min(1.0, local)) ** 0.7)
        if alpha > 0:
            particles.append((dx, dy, size, alpha))
    return tuple(particles)


def resolve_spawn(
    position: tuple[int, int],
    name: str,
    key: str,
    start_ms: int,
    now_ms: int,
    *,
    is_elite: bool = False,
    is_boss: bool = False,
    color: tuple[int, int, int] = (255, 255, 255),
    seed: int | None = None,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> SpawnState | None:
    """Full reveal state for one enemy this frame, or ``None``.

    ``position`` is where the fighter is drawn *now* (it may
    have stepped during the 200ms; the ring follows it), while
    ``seed`` — hashed from the reveal tile by the caller when
    the fighter has since moved — keeps the motes stable.
    Reduced motion and times outside the window return ``None``:
    the enemy is simply there, at full opacity.
    """
    progress = spawn_progress(
        start_ms, now_ms, reduced_motion=reduced_motion
    )
    if progress is None:
        return None
    special = bool(is_elite or is_boss)
    if seed is None:
        seed = spawn_seed(key, name, position)
    return SpawnState(
        position=position,
        name=name,
        key=key,
        is_elite=bool(is_elite),
        is_boss=bool(is_boss),
        color=color,
        ring_kind=ring_kind(is_elite=is_elite, is_boss=is_boss),
        progress=progress,
        alpha=spawn_alpha(progress),
        scale=spawn_scale(progress),
        y_offset_px=spawn_y_offset_px(progress),
        ring_radius_fraction=ring_radius_fraction(progress),
        ring_alpha=ring_alpha(progress),
        ring_width_px=3 if special else 2,
        seed=seed,
        particles=spawn_particles(
            seed,
            progress,
            intensity=intensity,
            special=special,
            reduced_motion=reduced_motion,
        ),
    )
