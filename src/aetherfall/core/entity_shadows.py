"""Dynamic soft entity shadows cast by nearby light sources.

Pure and headless (no pygame import), like the rest of ``core/``.
Presentation only: a shadow is a deterministic function of the
entity's drawn position, the visible light sources, and the
animation clock — no RNG stream is consumed, nothing is saved,
and gameplay/FOV/spawns can never shift because a shadow exists.

How it works
------------
Every light source pushes the shadow directly away from itself,
weighted by strength and a smooth distance falloff. The pushes
are summed as vectors (plus a faint ambient push matching the
classic upper-left light), so the shadow direction blends
continuously as the hero/enemy glides or as the nearest torch
changes — it never pops from one source to another, and two
opposing torches mostly cancel into a short, soft pool under the
entity instead of two competing shadows. Stronger, more coherent
light throws the shadow a little farther and stretches it along
its direction; darkness eases back to the ambient contact shadow
that grounds every sprite. Offset and stretch are hard-capped so
the shadow stays under its own tile's neighbourhood and can never
be mistaken for a telegraph, marker, or another entity.

Safety/readability rules, matching the other atmosphere layers:

* The caller passes only *visible* sources (wall torches, grates,
  the hero's torchlight), so a shadow can never reveal or mark
  unseen layout. The hero's own light is excluded for the hero —
  a carried torch does not throw its bearer across the floor;
  wall torches still shape the hero's shadow.
* Alpha is hard-capped (``MAX_SHADOW_ALPHA``) and the *dynamic*
  part (direction, stretch, extra darkness) is scaled by the
  effects-intensity setting: 50% blends halfway back to the
  ambient contact shadow, 0% resolves to ``None`` and the caller
  keeps the classic fixed drop shadow exactly as before.
* Flicker-stable: geometry (offset/length/width/angle) is a pure
  function of positions and never depends on the clock. Only the
  alpha breathes, by at most ``FLICKER_AMPLITUDE`` (2%) on a slow
  per-source phase — far below strobing — and reduced motion
  pins it to the steady mean.
* The shapes fallback and high-contrast palette never resolve a
  dynamic shadow (the caller guards on mode/palette, and the
  renderer no-ops there too), so those paths keep the exact
  classic shadow; identity never depends on shadow direction.
* Bosses/elites cast proportionally larger shadows
  (:func:`shadow_scale`), matching their larger silhouettes and
  spawn rings; the caps still apply to offset/alpha.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

Point = tuple[float, float]

# Hard caps so a shadow can never compete with the entity,
# telegraphs, or markers drawn above it. Alpha is the peak
# darkness at the shadow's centre (the renderer feathers it).
MAX_SHADOW_ALPHA = 128
# Ambient contact shadow: the floor every lit entity keeps, even
# far from any source, so sprites never float. Slightly softer
# than the classic fixed shadow (alpha 110) because the dynamic
# layer feathers its edge instead of ending in a hard ellipse.
AMBIENT_ALPHA = 78
# Offset cap in tiles: the shadow centre never leaves the
# entity's tile neighbourhood, however strong the light.
MAX_OFFSET = 0.34
# Base ellipse radii in tiles (before stretch/scale). Length is
# the radius along the shadow direction, width across it.
BASE_LENGTH = 0.37
BASE_WIDTH = 0.15
MAX_LENGTH = 0.60
MIN_WIDTH = 0.105
# Alpha breathing cap: ±2% on a slow wave (see module docstring).
FLICKER_AMPLITUDE = 0.02
_FLICKER_PERIOD_MS = 2800.0

# Ambient light comes from the upper left (matching the extruded
# wall faces and the classic drop shadow), so the ambient push
# points down-right. Its weight is what real sources must beat
# before they visibly steer the shadow.
_AMBIENT_DIRECTION = (0.45, 0.893)  # ~unit, down-right
_AMBIENT_WEIGHT = 0.16

# Per-kind source parameters: (strength, radius in tiles). The
# hero's torch reaches as far as the torch-lighting falloff;
# wall torches steer shadows a little beyond their light pool;
# grates are high, steep, and weak, so they mostly deepen the
# pool under an entity rather than throwing it sideways.
_KIND_PARAMS = {
    "hero": (0.9, 8.0),
    "torch": (1.0, 4.5),
    "grate": (0.55, 4.5),
}


@dataclass(frozen=True)
class ShadowLight:
    """One light source in tile-index coordinates.

    Positions use the same convention as
    ``VisualEffects.visual_position``: integer coordinates are a
    tile, fractions are glide offsets within/between tiles. Use
    the ``*_light`` constructors so flame/vent heights land where
    the sprites draw them.
    """

    x: float
    y: float
    kind: str  # "hero" | "torch" | "grate"
    strength: float
    radius: float


@dataclass(frozen=True)
class EntityShadow:
    """One resolved shadow for one frame.

    ``offset`` is the shadow centre relative to the entity's
    ground anchor, in tiles; ``length``/``width`` are ellipse
    radii in tiles along/across ``angle`` (radians, screen
    coordinates, pointing away from the dominant light).
    ``alpha`` is already intensity-scaled, flicker-adjusted, and
    capped. ``illumination``/``source_count``/``dominant_kind``
    describe what shaped it (for tests/debugging; the renderer
    needs only the geometry and alpha).
    """

    offset: Point
    length: float
    width: float
    angle: float
    alpha: int
    illumination: float
    source_count: int
    dominant_kind: str | None


def hero_light(position: Point) -> ShadowLight:
    """The hero's carried torchlight at its drawn position."""
    strength, radius = _KIND_PARAMS["hero"]
    return ShadowLight(position[0], position[1], "hero", strength, radius)


def torch_light(tile: tuple[int, int]) -> ShadowLight:
    """A visible wall torch; the flame sits low on the front face."""
    strength, radius = _KIND_PARAMS["torch"]
    return ShadowLight(tile[0], tile[1] + 0.12, "torch", strength, radius)


def grate_light(tile: tuple[int, int]) -> ShadowLight:
    """A visible wall grate; the vent sits high on the front face."""
    strength, radius = _KIND_PARAMS["grate"]
    return ShadowLight(tile[0], tile[1] - 0.20, "grate", strength, radius)


def shadow_scale(*, is_boss: bool = False, is_elite: bool = False) -> float:
    """Shadow size multiplier for a fighter's rank.

    Bosses loom largest, elites a step up from normal fighters —
    the same ordering as their spawn rings/markers, so size reads
    as rank even before the sprite registers.
    """
    if is_boss:
        return 1.30
    if is_elite:
        return 1.15
    return 1.0


def _phase(light: ShadowLight) -> float:
    """Deterministic 0..1 flicker phase from the source position.

    Hash of the rounded tile (no RNG stream), so neighbouring
    torches breathe out of lockstep and the same frame always
    resolves identically.
    """
    x, y = round(light.x), round(light.y)
    salt = {"hero": 7, "torch": 37, "grate": 41}.get(light.kind, 13)
    value = (x * 374761393 + y * 668265263 + salt * 1442695041) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 0xFFFF) / 0xFFFF


def resolve_entity_shadow(
    position: Point,
    lights,
    now_ms: int,
    *,
    scale: float = 1.0,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> EntityShadow | None:
    """Dynamic shadow for an entity at ``position``, or ``None``.

    ``lights`` are the visible sources (see the constructors);
    sources beyond their radius contribute nothing. Intensity 0
    returns ``None`` — the caller keeps the classic fixed drop
    shadow, so opting out of effects restores the exact old look.
    Reduced motion keeps the directional shadow (it is position,
    not motion) but pins the alpha breathing to its steady mean.
    ``scale`` is :func:`shadow_scale` for the entity's rank.
    """
    factor = normalize_effects_intensity(intensity) / 100.0
    if factor <= 0.0:
        return None
    scale = max(0.5, min(1.6, scale))

    real_x = 0.0
    real_y = 0.0
    illumination = 0.0
    flicker_weighted = 0.0
    source_count = 0
    dominant_kind: str | None = None
    dominant_weight = 0.0
    for light in lights:
        dx = position[0] - light.x
        dy = position[1] - light.y
        distance = math.hypot(dx, dy)
        if distance >= light.radius or distance < 1e-6:
            # Out of reach, or standing in the source itself
            # (direction undefined; the ambient pool remains).
            continue
        # Smooth falloff: full beside the source, easing to zero
        # at the radius so sources fade in/out without a ring.
        reach = 1.0 - distance / light.radius
        weight = light.strength * reach * math.sqrt(reach)
        real_x += weight * dx / distance
        real_y += weight * dy / distance
        illumination += weight
        source_count += 1
        if weight > dominant_weight:
            dominant_weight = weight
            dominant_kind = light.kind
        if not reduced_motion:
            wave = math.sin(
                now_ms / _FLICKER_PERIOD_MS * 6.283185307
                + _phase(light) * 6.283185307
            )
            flicker_weighted += weight * wave

    # Intensity blends the real sources' steer toward the ambient
    # push, so 50% is halfway back to the classic shadow in
    # direction as well as darkness, not just a dimmer dynamic one.
    push_x = _AMBIENT_WEIGHT * _AMBIENT_DIRECTION[0] + factor * real_x
    push_y = _AMBIENT_WEIGHT * _AMBIENT_DIRECTION[1] + factor * real_y
    push = math.hypot(push_x, push_y)
    if push < 1e-9:  # opposing sources + ambient cancel exactly
        direction = _AMBIENT_DIRECTION
    else:
        direction = (push_x / push, push_y / push)
    # Directional strength 0..1: how hard real light is steering
    # beyond the ambient baseline. Coherence is implicit — the
    # vector sum already shrinks when sources oppose each other.
    steer = max(0.0, min(1.0, push - _AMBIENT_WEIGHT))

    offset_magnitude = min(
        MAX_OFFSET, (0.07 + 0.27 * steer) * (0.85 + 0.15 * scale)
    )
    length = min(
        MAX_LENGTH * scale,
        BASE_LENGTH * scale * (1.0 + 0.55 * steer),
    )
    width = max(MIN_WIDTH * scale, BASE_WIDTH * scale * (1.0 - 0.22 * steer))

    # Darkness follows illumination (near light = crisp shadow,
    # far = ambient pool), with the dynamic excess scaled by the
    # intensity setting. Bigger ranks sit slightly darker.
    lit_alpha = AMBIENT_ALPHA + (MAX_SHADOW_ALPHA - AMBIENT_ALPHA) * min(
        1.0, illumination
    )
    alpha = AMBIENT_ALPHA + (lit_alpha - AMBIENT_ALPHA) * factor
    alpha *= 0.96 + 0.04 * scale
    if not reduced_motion and illumination > 0.0:
        # Weighted mean wave in -1..1, capped at ±2%: a breath,
        # never a strobe, and geometry never moves with it.
        alpha *= 1.0 + FLICKER_AMPLITUDE * (flicker_weighted / illumination)
    alpha = max(1, min(MAX_SHADOW_ALPHA, round(alpha)))

    return EntityShadow(
        offset=(
            direction[0] * offset_magnitude,
            direction[1] * offset_magnitude,
        ),
        length=length,
        width=width,
        angle=math.atan2(direction[1], direction[0]),
        alpha=alpha,
        illumination=illumination,
        source_count=source_count,
        dominant_kind=dominant_kind,
    )
