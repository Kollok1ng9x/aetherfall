"""Elite/boss ground aura rings (presentation only).

A subtle pulsing ring on the ground under a *visible* elite enemy
or boss, so the two dangerous tiers read at a glance in a crowded
room before the eye reaches the elite star / ``BOSS`` label. Pure
and headless like the rest of ``core/``: the aura is a deterministic
function of the fighter's identity and the animation clock — no RNG
stream is consumed, nothing is saved, and gameplay/FOV/spawns can
never shift because a ring exists.

Tier is carried by shape, never color alone (the spawn-reveal /
glow-trail shape language, squashed onto the ground plane):

* Elite: one ground diamond (4 vertices) with a small diamond pip
  on each vertex.
* Boss: a double ground octagon (8 vertices, inner ring at
  ``BOSS_INNER_FRACTION``) with a pip on each outer vertex — wider,
  slower-breathing, and double-ringed, so it cannot be mistaken
  for an elite in grayscale, in the colorblind palette, or in the
  shapes fallback.

Accessibility contract:

* Reduced motion: the ring stays but stops breathing — radius and
  alpha hold their steady mean at every timestamp. The tier cue
  itself is information, so stilling it beats removing it.
* Effects intensity scales alpha only: 50% is fainter with the
  same geometry, 0% removes the aura entirely (the elite star /
  affix badge / ``BOSS`` label still carry the tier).
* The caller passes the *raw* intensity preference, not the
  reduced-motion-overridden effective intensity, exactly like the
  light shafts and damage-direction chevrons: reduced motion
  stills the pulse here instead of deleting the ring.
* Only currently visible, living elites/bosses resolve an aura;
  an unseen or dead fighter never gets one, so the ring can never
  reveal or mark a tile the hero cannot see. Normal enemies and
  the hero never get one either.
* Alpha and radius are hard-capped and the ring stays within
  about one tile, drawn by the caller under every entity and
  telegraph, so it can never hide a fighter, trap, or marker.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

# Pulse periods: slow breathing, well under any flash concern.
# The boss breathes slower — grander, and out of step with elites.
ELITE_PULSE_PERIOD_MS = 1600
BOSS_PULSE_PERIOD_MS = 2200

# Ring radius in tile units (centre to vertex), breathing between
# the pair. Wider than the sprite/marker ring so the ground ring
# peeks out past the body at the sides and feet; the boss ring is
# wider still. Spill past the tile edge is a few faint pixels.
ELITE_RADIUS = (0.52, 0.60)
BOSS_RADIUS = (0.60, 0.68)
# Inner octagon radius as a fraction of the outer (boss only).
BOSS_INNER_FRACTION = 0.72
# Vertical squash: the ring lies on the ground plane under the
# pseudo-3D sprites, so its height is this fraction of its width.
GROUND_SQUASH = 0.50
# The ring centres under the fighter's feet, this many tiles
# below the tile centre, rather than around its waist.
GROUND_DROP = 0.22

# Alpha caps: subtle by design. The fill wash is a whisper under
# the fighter; the outline carries the shape. Intensity scales
# both, so these are the full-intensity ceilings.
ELITE_RING_ALPHA = 150
BOSS_RING_ALPHA = 180
ELITE_FILL_ALPHA = 26
BOSS_FILL_ALPHA = 34
# At the pulse trough the ring keeps this fraction of its alpha,
# so it breathes without ever blinking out.
_PULSE_ALPHA_FLOOR = 0.62

# Vertex pip half-size in tile units (a tiny diamond on each
# vertex, reinforcing the vertex count that names the tier).
PIP_RADIUS = 0.055


@dataclass(frozen=True)
class Aura:
    """One elite/boss ground aura resolved for one frame.

    ``position`` is the fighter's logical tile (the visibility
    truth); ``visual`` is the fractional tile position it is drawn
    at (mid-glide included), so the ring travels with the sprite
    instead of snapping a tile ahead of it. ``rings`` are polygons
    of ``(dx, dy)`` offsets in tile units from the ground centre
    (already squashed), ``pips`` the vertex-pip centres in the
    same units. Alphas are final (intensity- and pulse-scaled,
    capped); ``pulse`` is the 0..1 breathing phase value (0.5
    steady under reduced motion).
    """

    tier: str  # "elite" | "boss"
    shape: str  # "diamond" | "double_octagon"
    position: tuple[int, int]
    visual: tuple[float, float]
    rings: tuple[tuple[tuple[float, float], ...], ...]
    pips: tuple[tuple[float, float], ...]
    radius: float  # outer radius, tile units
    ring_alpha: int
    fill_alpha: int
    width_px: int
    pulse: float


def aura_tier(*, is_elite: bool, is_boss: bool) -> str | None:
    """``"boss"``/``"elite"``/``None`` for a fighter's flags.

    Boss wins if both are somehow set (the game never spawns a
    boss elite, but the ring must still pick one shape).
    """
    if is_boss:
        return "boss"
    if is_elite:
        return "elite"
    return None


def _phase(key: str, name: str) -> float:
    """Stable 0..1 pulse phase from fighter identity (no RNG).

    Keyed on who the fighter is, not where it stands, so stepping
    to a new tile never makes the ring jump mid-breath; two
    different species (or an affixed name) breathe out of step.
    """
    value = 0x811C9DC5
    for char in f"aura|{key}|{name}":
        value = ((value ^ ord(char)) * 0x01000193) & 0xFFFFFFFF
    return (value & 0xFFFF) / 0xFFFF


def aura_pulse(
    tier: str,
    key: str,
    name: str,
    now_ms: int,
    *,
    reduced_motion: bool = False,
) -> float:
    """Breathing value 0..1 for one fighter at ``now_ms``.

    A sine over the tier's period with a per-fighter phase; the
    steady mean 0.5 under reduced motion, at every timestamp.
    """
    if reduced_motion:
        return 0.5
    period = BOSS_PULSE_PERIOD_MS if tier == "boss" else ELITE_PULSE_PERIOD_MS
    angle = 2.0 * math.pi * ((now_ms % period) / period + _phase(key, name))
    return 0.5 + 0.5 * math.sin(angle)


def _ring_points(
    vertices: int, radius: float
) -> tuple[tuple[float, float], ...]:
    """Ground-squashed regular polygon, one vertex pointing up.

    The elite diamond's vertices land on the cardinal directions;
    the boss octagon's land every 45 degrees. ``y`` is squashed
    by ``GROUND_SQUASH`` so the ring lies flat under the sprite.
    """
    points = []
    for index in range(vertices):
        angle = -math.pi / 2 + 2.0 * math.pi * index / vertices
        points.append((
            radius * math.cos(angle),
            radius * GROUND_SQUASH * math.sin(angle),
        ))
    return tuple(points)


def resolve_aura(
    *,
    position: tuple[int, int],
    visual: tuple[float, float] | None = None,
    key: str = "",
    name: str = "",
    is_elite: bool = False,
    is_boss: bool = False,
    alive: bool = True,
    visible: bool = True,
    now_ms: int = 0,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> Aura | None:
    """One fighter's aura for this frame, or ``None`` for none.

    ``None`` for normal fighters, the dead, the unseen, and at
    effects intensity 0. Reduced motion keeps a steady ring (see
    the module contract); pass the raw intensity preference.
    """
    tier = aura_tier(is_elite=is_elite, is_boss=is_boss)
    if tier is None or not alive or not visible:
        return None
    normalized = normalize_effects_intensity(intensity)
    if normalized <= 0:
        return None
    boss = tier == "boss"
    pulse = aura_pulse(
        tier, key, name, now_ms, reduced_motion=reduced_motion
    )
    low, high = BOSS_RADIUS if boss else ELITE_RADIUS
    radius = low + (high - low) * pulse
    alpha_factor = (
        (_PULSE_ALPHA_FLOOR + (1.0 - _PULSE_ALPHA_FLOOR) * pulse)
        * normalized
        / 100.0
    )
    ring_cap = BOSS_RING_ALPHA if boss else ELITE_RING_ALPHA
    fill_cap = BOSS_FILL_ALPHA if boss else ELITE_FILL_ALPHA
    ring_alpha = max(1, round(ring_cap * alpha_factor))
    fill_alpha = round(fill_cap * alpha_factor)
    rings: tuple[tuple[tuple[float, float], ...], ...]
    if boss:
        outer = _ring_points(8, radius)
        rings = (outer, _ring_points(8, radius * BOSS_INNER_FRACTION))
        shape = "double_octagon"
    else:
        outer = _ring_points(4, radius)
        rings = (outer,)
        shape = "diamond"
    return Aura(
        tier=tier,
        shape=shape,
        position=position,
        visual=visual if visual is not None else (
            float(position[0]), float(position[1])
        ),
        rings=rings,
        pips=outer,
        radius=radius,
        ring_alpha=min(ring_cap, ring_alpha),
        fill_alpha=min(fill_cap, fill_alpha),
        width_px=2,
        pulse=pulse,
    )


def resolve_auras(
    entries,
    visible,
    now_ms: int = 0,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> tuple[Aura, ...]:
    """All auras for one frame, in entry order.

    ``entries`` is an iterable of ``(fighter, visual)`` pairs —
    the fighter duck-typed on ``position``/``key``/``name``/
    ``is_elite``/``is_boss``/``is_alive``, ``visual`` its
    fractional drawn tile position — and ``visible`` the
    currently-visible tile set. Unseen, dead, and normal fighters
    resolve to nothing here, so a caller cannot accidentally ring
    a tile the hero cannot see even if it passes every enemy.
    """
    auras = []
    for fighter, visual in entries:
        aura = resolve_aura(
            position=fighter.position,
            visual=visual,
            key=fighter.key,
            name=fighter.name,
            is_elite=fighter.is_elite,
            is_boss=fighter.is_boss,
            alive=fighter.is_alive,
            visible=fighter.position in visible,
            now_ms=now_ms,
            intensity=intensity,
            reduced_motion=reduced_motion,
        )
        if aura is not None:
            auras.append(aura)
    return tuple(auras)
