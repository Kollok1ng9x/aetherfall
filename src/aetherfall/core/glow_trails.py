"""Movement glow trails + dash afterimages (presentation only).

A gliding fighter (``core/glide.py``) leaves a short comet tail:
a few soft ghosts sampled from where the fighter *was* a frame or
two ago along its own glide path, shrinking and fading behind it.
The hero's dash — explicitly noted by the game, never guessed
from a two-tile jump, which a fast double-step also produces —
gets a longer, brighter streak of elongated afterimages instead.

Everything here is pure/headless and deterministic: ghost
positions are the glide easing evaluated at lagged timestamps, so
the same frame renders identically in tests and in play, no RNG
stream is consumed, and nothing is saved. The logical tile stays
the truth; trails never feed back into rules, FOV, or input.

Accessibility contract:

* Reduced motion: no ghosts at all — the glide itself already
  collapses to the destination tile, so there is no path to trail.
* Effects intensity scales the ghost count and alpha (pure
  juice): 0 means no trail, 50 a shorter/fainter one. Unlike the
  damage-direction chevron this carries no information, so it is
  allowed to vanish entirely.
* Meaning is never color alone: the hero's ghosts are filled
  diamonds, enemies are hollow rings (circle / elite diamond /
  boss octagon, the spawn-reveal shape language), and a dash
  streak is elongated along its travel direction. Color derives
  from the palette fighter color at draw time, so the colorblind
  and high-contrast remaps carry through unchanged.
* Tasteful at 24px: alpha caps low, radii stay inside the tile
  (only the dash streak's length reaches past it, faintly), and
  the caller draws trails under entities and telegraphs, so a
  trail can never hide a fighter, trap, or marker. Unseen
  fighters never trail — the observer only records visible
  steps, exactly like the glide itself.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity
from aetherfall.core.glide import glide_visual_position

# Ghosts at full intensity. A normal step is a whisper (3); the
# dash is the hero's signature move and earns a real streak (5).
MAX_MOVE_GHOSTS = 3
MAX_DASH_GHOSTS = 5
# Lag between successive ghosts: ~one frame at the game's 30fps,
# so the tail is a sampled path, not a smear of overlapping blobs.
MOVE_GHOST_SPACING_MS = 36
DASH_GHOST_SPACING_MS = 34
# Alpha of the newest ghost (older ones decay geometrically).
# Kept low: this sits over lit floors and under everything that
# must stay readable.
MOVE_GHOST_ALPHA = 64
DASH_GHOST_ALPHA = 118
GHOST_ALPHA_DECAY = 0.62
# Radius of the newest ghost in px at a 24px tile, shrinking with
# age. Inside the tile, so a trail never paints over a neighbour
# the fighter did not cross.
MOVE_GHOST_RADIUS_PX = 7
DASH_GHOST_RADIUS_PX = 9
MIN_GHOST_RADIUS_PX = 3


@dataclass(frozen=True)
class TrailGhost:
    """One trail ghost resolved for one frame.

    ``position`` is fractional tile coordinates (the glide path
    sampled at a lagged time); the renderer centres it in its
    tile. ``index`` 0 is the newest ghost (closest to the
    fighter), higher indices are older/fainter/smaller.
    ``direction`` is the unit travel vector, used to elongate
    dash streaks; ``shape``/``filled`` carry hero-vs-enemy by
    silhouette, never color alone.
    """

    position: tuple[float, float]
    index: int
    alpha: int
    radius_px: int
    shape: str  # "diamond" | "circle" | "octagon" | "streak"
    filled: bool
    is_hero: bool
    key: str
    name: str
    color: tuple[int, int, int]  # data-file color; palette maps it
    dash: bool
    direction: tuple[float, float]


def ghost_count(
    intensity: object = 100,
    *,
    dash: bool = False,
    reduced_motion: bool = False,
) -> int:
    """Ghost count for an intensity (move 0/2/3, dash 0/3/5).

    Reduced motion and intensity 0 both mean no trail at all;
    50 keeps a shorter tail rather than the same tail fainter
    only, so the setting reads at a glance.
    """
    if reduced_motion:
        return 0
    maximum = MAX_DASH_GHOSTS if dash else MAX_MOVE_GHOSTS
    normalized = normalize_effects_intensity(intensity)
    # Ceil, not round: half of 5 dash ghosts is 3, not banker's 2.
    return -(-maximum * normalized // 100)


def ghost_spacing_ms(*, dash: bool = False) -> int:
    """Lag between successive ghosts, in ms."""
    return DASH_GHOST_SPACING_MS if dash else MOVE_GHOST_SPACING_MS


def trail_life_ms(
    glide_duration_ms: int,
    *,
    dash: bool = False,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> int:
    """How long a trail can outlive its glide start, in ms.

    The oldest ghost is sampled ``count * spacing`` behind the
    fighter and is dropped once its sample time reaches the
    destination, so the tail shrinks ghost by ghost after
    arrival instead of popping out whole. Zero when the trail
    is disabled (reduced motion / intensity 0), letting the
    observer prune the slide as soon as the glide itself ends.
    """
    count = ghost_count(
        intensity, dash=dash, reduced_motion=reduced_motion
    )
    if count <= 0 or glide_duration_ms <= 0:
        return 0
    return glide_duration_ms + count * ghost_spacing_ms(dash=dash)


def ghost_alpha(
    index: int,
    *,
    dash: bool = False,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> int:
    """Alpha of ghost ``index`` (0 = newest), 0 when disabled.

    Geometric decay with age; intensity scales alpha as well as
    count, but with a floor factor so 50% ghosts stay visible
    rather than double-dimming into nothing.
    """
    if reduced_motion or index < 0:
        return 0
    normalized = normalize_effects_intensity(intensity)
    if normalized <= 0:
        return 0
    base = DASH_GHOST_ALPHA if dash else MOVE_GHOST_ALPHA
    factor = 0.55 + 0.45 * normalized / 100
    return round(base * factor * GHOST_ALPHA_DECAY**index)


def ghost_radius_px(index: int, *, dash: bool = False) -> int:
    """Radius of ghost ``index``: newest largest, shrinking back."""
    base = DASH_GHOST_RADIUS_PX if dash else MOVE_GHOST_RADIUS_PX
    return max(MIN_GHOST_RADIUS_PX, base - max(0, index))


def trail_shape(
    *,
    is_hero: bool,
    is_elite: bool = False,
    is_boss: bool = False,
    dash: bool = False,
) -> tuple[str, bool]:
    """``(shape, filled)`` for one fighter's ghosts.

    Mirrors the spawn-reveal tiers (circle / elite diamond /
    boss octagon) as hollow rings for enemies; the hero is a
    filled diamond, and a dash streak is a filled elongated
    diamond whatever the tier — hero-vs-enemy and dash-vs-step
    both read in grayscale.
    """
    if dash:
        return ("streak", True)
    if is_hero:
        return ("diamond", True)
    if is_boss:
        return ("octagon", False)
    if is_elite:
        return ("diamond", False)
    return ("circle", False)


def travel_direction(
    from_position: tuple[float, float],
    to_position: tuple[int, int],
) -> tuple[float, float]:
    """Unit vector of travel, or ``(0, 0)`` for no travel."""
    dx = to_position[0] - from_position[0]
    dy = to_position[1] - from_position[1]
    length = math.hypot(dx, dy)
    if length <= 0:
        return (0.0, 0.0)
    return (dx / length, dy / length)


def resolve_trail(
    from_position: tuple[float, float],
    to_position: tuple[int, int],
    start_ms: int,
    now_ms: int,
    *,
    glide_duration_ms: int,
    is_hero: bool,
    key: str = "",
    name: str = "",
    color: tuple[int, int, int] = (255, 255, 255),
    is_elite: bool = False,
    is_boss: bool = False,
    dash: bool = False,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> tuple[TrailGhost, ...]:
    """All live ghosts for one glide this frame, oldest first.

    Ghost ``index`` is the fighter's glide position sampled
    ``(index + 1) * spacing`` ms in the past. A ghost whose
    sample time has not reached the glide start is not emitted
    yet (no blob stacked on the origin tile), and one whose
    sample time has reached the destination has arrived and is
    dropped — so after the fighter lands, the tail visibly
    catches up and vanishes ghost by ghost. Empty under reduced
    motion, at intensity 0, before the glide, and once the
    oldest ghost would have arrived.
    """
    count = ghost_count(
        intensity, dash=dash, reduced_motion=reduced_motion
    )
    if count <= 0 or glide_duration_ms <= 0 or now_ms <= start_ms:
        return ()
    spacing = ghost_spacing_ms(dash=dash)
    shape, filled = trail_shape(
        is_hero=is_hero, is_elite=is_elite, is_boss=is_boss, dash=dash
    )
    direction = travel_direction(from_position, to_position)
    ghosts = []
    for index in range(count):
        sample_ms = now_ms - (index + 1) * spacing
        if sample_ms <= start_ms:
            continue  # not emitted yet; older ghosts even less so
        if sample_ms >= start_ms + glide_duration_ms:
            continue  # this ghost has arrived; younger ones may not
        alpha = ghost_alpha(
            index, dash=dash, intensity=intensity,
            reduced_motion=reduced_motion,
        )
        if alpha <= 0:
            continue
        ghosts.append(
            TrailGhost(
                position=glide_visual_position(
                    from_position,
                    to_position,
                    start_ms,
                    sample_ms,
                    duration_ms=glide_duration_ms,
                ),
                index=index,
                alpha=alpha,
                radius_px=ghost_radius_px(index, dash=dash),
                shape=shape,
                filled=filled,
                is_hero=is_hero,
                key=key,
                name=name,
                color=color,
                dash=dash,
                direction=direction,
            )
        )
    # Oldest first, so the renderer paints the faintest ghost
    # under the brighter ones nearer the fighter.
    ghosts.reverse()
    return tuple(ghosts)
