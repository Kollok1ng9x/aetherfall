"""Pseudo-3D presentation math: depth shading, torch light, animation.

Everything here is pure and headless (no pygame import), so the
visual pass can be unit-tested without a display and can never
change a run: same seed + same inputs produce the same game, only
the pixels differ. ``sprites.py``/``main.py`` render what this
module resolves.

Three phases, all rendering-only:

* Depth (phase 1): walls get a lighter top face and a darker front
  face (extrusion inside the tile, so the 24px grid Luiz approved
  never shifts and nothing is hidden under a neighbouring tile),
  floors get a bevel, and fighters/items/shrines cast a soft drop
  shadow offset down-right, as if lit from the upper left.
* Torch lighting (phase 2): a radial falloff centred on the hero
  brightens nearby visible tiles slightly and dims toward the
  field-of-view edge, under a subtle vignette. Explored-but-unseen
  tiles are never brightened (callers only pass brightness for
  visible tiles, and :func:`lit_color` refuses to brighten a dimmed
  memory tile). Markers/telegraphs are drawn above the lighting in
  ``main.draw``, so they stay as readable as before. Toggleable
  (``lighting`` preference, F2) for anyone who finds it hurts
  readability.
* Animation (phase 3): a gentle idle bob, a short attacker lunge /
  victim recoil with a hit flash and floating damage/heal numbers,
  and a brief fade/rise ghost on death. :class:`VisualEffects`
  observes fighter HP/position/aliveness between frames and turns
  changes into timed effects; it never delays or blocks input and
  never feeds back into rules. A reduced-motion preference (F3)
  disables bobbing, lunges/recoil, and rising text/ghosts.
* Living light + particles (0.16.0): the torch falloff flickers
  deterministically and warms near the hero, decorative wall
  torches (placed from their own seed stream, decoration only)
  cast small local light pools, and deaths / shrine use /
  descending burst small particles. Flicker is weighted toward
  the hero so view-edge tiles never get darker than the steady
  falloff, and reduced motion stills flicker and bursts alike.
* Stone & glow (0.20.0): deterministic per-tile texture variants
  (cracks, pebbles, flagstone seams, chipped wall tops — pure
  functions of tile coordinates, no RNG stream, so layout/spawns
  never shift), a gentle pulsing glow under visible items, stairs,
  and ready shrines (steady under reduced motion, never drawn from
  memory, so nothing unseen is revealed), beveled UI panels, and
  an HP bar beside the numeric HP text. All shades derive from
  the tile/palette color, so biome tints, torch lighting, dimmed
  memory, and the colorblind palette carry through unchanged.
* Ambient depth (0.21.0): floor tiles darken toward known
  neighbouring walls (ambient occlusion — gradient strips on the
  wall side plus deeper corners where two walls meet), so rooms
  read as carved space instead of a flat checker, and faint dust
  motes drift in the hero's torchlight. Occlusion is computed by
  the caller from explored tiles only, so it can never reveal an
  unseen wall; motes are drawn only on visible tiles and only
  while torch lighting is on. Both are pure functions of tile
  coordinates / the animation clock — no RNG stream, nothing
  saved — and reduced motion stills the motes in place.
* Movement/combat juice (0.19.0, math in ``core/motion.py``):
  fighters slide between tiles over ~120ms instead of teleporting
  (a new step mid-slide retargets from the current visual position,
  so input is never queued behind animation), hero damage adds a
  brief decaying board shake (never the HUD), and floating combat
  numbers are capped. Teleports (blink/descend/load) and unseen
  moves never slide. Reduced motion stills slides/shake/rising
  text (numbers appear statically and fade); the shapes fallback
  gets the same slide/lunge/flash/numbers as sprites.
* Spawn-in reveal: an enemy's first appearance in view
  materializes over ~200ms — fade + rise + scale with an
  expanding shape ring (circle / elite diamond / boss double
  octagon) and converging motes (``core/spawn_animation.py``).
  First reveal only (re-entering view never re-animates, floor
  entry/load baselines silently), reduced motion is instant,
  intensity scales only the motes, and unseen enemies are never
  animated, so nothing is revealed early.
* Movement glow trails + dash afterimages: a gliding fighter
  leaves lag-sampled ghosts along its glide path (filled diamond
  for the hero, hollow tier rings for enemies), and an explicitly
  noted dash streaks brighter elongated afterimages
  (``core/glow_trails.py``). Reduced motion / intensity 0 remove
  them entirely; unseen steps never trail.
* Sprite animation pass 2 (``core/sprite_animation.py``): walk
  poses ride the glide (alternating feet, flutter/ooze/slither/
  stomp/glide gaits per species), explicitly noted attacks sweep
  a per-species arc (or ranged streak) with impact sparks, a
  boss's first sighting plays an intro (expanding ring, rays,
  name plate; steady plate under reduced motion), and death
  chunks take per-species shapes/motions (slime drops fall,
  imp embers rise, wraith snow flutters). Arcs are noted at the
  real attack site like the damage chevron, so trap/poison
  damage never swings a phantom weapon, and unseen attackers
  are never noted, so nothing is revealed early.
* Hero cloak cloth: a verlet-segmented ribbon pinned at the
  hero's shoulders lags behind glides, streams on a noted dash,
  and sways in deterministic wind at idle (``core/cloak.py``).
  Reduced motion dampens it to a near-static drape, intensity 0
  removes it, teleports re-seed it, and it draws under entities
  and telegraphs. Nothing saved; no RNG stream.
* Footprint / scuff trails: visible steps leave alternating
  boot prints (hero), claw pads (enemies), and dash scuffs in
  the biome's ground material — dust, moss, ash, frost, aether
  (``core/footprints.py``). Recorded only for steps visible at
  both ends and drawn only on currently visible tiles, so a
  trail never reports unseen movement; capped, fading, stepped
  under reduced motion, removed at intensity 0, nothing saved.
* Damage direction + death dissolve: an explicitly noted enemy
  hit on the hero raises an edge-of-board chevron pointing at
  the attacker (``core/damage_direction.py``; steady/short
  under reduced motion, intensity-scaled but never invisible,
  never attributed to a guessed attacker), and a death breaks
  the silhouette into hash-dissolving blocks with rising chunk
  particles (``core/death_dissolve.py``) instead of a plain
  ghost fade. Both deterministic, no RNG stream, nothing saved.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from functools import lru_cache
from typing import cast

from aetherfall.core.brightness import apply_brightness
from aetherfall.core.cloak import CloakSegment, CloakSim
from aetherfall.core.crit_pop import (
    CritPopState,
    is_crit_damage,
    resolve_crit_pop,
)
from aetherfall.core.damage_direction import (
    INDICATOR_MS,
    MAX_INDICATORS,
    IndicatorState,
    direction_vector,
    resolve_indicator,
    sector_name,
)
from aetherfall.core.death_dissolve import (
    DISSOLVE_MS,
    DissolveState,
    resolve_dissolve,
)
from aetherfall.core.effects import scale_flash, scale_shake
from aetherfall.core.footprints import FootprintTracker, ResolvedPrint
from aetherfall.core.glide import (
    glide_duration_ms,
    glide_hop_px,
    step_tiles,
)
from aetherfall.core.glide import visual_position as _visual_position
from aetherfall.core.glow_trails import (
    TrailGhost,
    resolve_trail,
    trail_life_ms,
)
from aetherfall.core.map_gen import grid_fingerprint
from aetherfall.core.motion import (
    MAX_FLOATERS,
    cap_floaters,
    floater_rise_alpha,
    is_slideable_step,
    shake_offset,
    slide_visual_position,
)
from aetherfall.core.motion import slide_offset as _slide_offset_px
from aetherfall.core.screen_effects import (
    CHROMATIC_MS,
    HEAL_MS,
    ChromaticState,
    DamageArcState,
    HealGlowState,
    resolve_chromatic,
    resolve_damage_arc,
    resolve_heal_glow,
)
from aetherfall.core.spawn_animation import (
    SPAWN_MS,
    SpawnState,
    is_first_reveal,
    resolve_spawn,
    spawn_seed,
)
from aetherfall.core.sprite_animation import (
    ATTACK_ARC_MS,
    MAX_ATTACK_ARCS,
    AttackArcState,
    BossIntroState,
    WalkPose,
    boss_intro_duration_ms,
    resolve_attack_arc,
    resolve_boss_intro,
)
from aetherfall.core.sprite_animation import walk_pose as _walk_pose

Color = tuple[int, int, int]

# Torch falloff: full brightness (plus a small warm boost) beside the
# hero, easing to EDGE_BRIGHTNESS at the view radius. The floor of
# the curve stays high enough that edge tiles, doors, traps, and
# shrines remain plainly readable in both palettes.
TORCH_RADIUS = 8.0
TORCH_NEAR_BOOST = 1.25
TORCH_EDGE_BRIGHTNESS = 0.68

BOB_PERIOD_MS = 1200
HIT_EFFECT_MS = 420
FLOATER_MS = 750
# Death dissolve (core/death_dissolve.py); ghosts() shares it.
DEATH_EFFECT_MS = DISSOLVE_MS
PARTICLE_MS = 600

# Flicker amplitude: at most ±3% beside the hero, fading to zero at
# the view edge, so edge readability never drops below the steady
# 0.15.0 falloff. Warm tint peaks beside the hero the same way.
FLICKER_AMPLITUDE = 0.03

# Decorative wall torches: at most this many per floor, kept apart
# so pools of light punctuate rooms instead of striping every wall.
MAX_WALL_TORCHES = 10
WALL_TORCH_SPACING = 6
# Own RNG stream for torch placement: XORed into the level seed so
# decoration can never shift layout, spawns, items, traps, doors,
# shrines, or elites for a seed.
_WALL_TORCH_STREAM = 0x70C4


@lru_cache(maxsize=8192)
def shade(color: Color, factor: float) -> Color:
    """``color`` scaled by ``factor``, clamped per channel.

    Cached: explored-memory tiles re-derive the same shades every
    frame (tools/frame_time.py profiled this as the top cost on a
    fully explored floor). Pure function, so pixels are identical.
    """
    return tuple(
        max(0, min(255, round(channel * factor))) for channel in color
    )  # type: ignore[return-value]


@lru_cache(maxsize=8192)
def wall_faces(base: Color) -> tuple[Color, Color, Color]:
    """(top, front, side) shades for an extruded wall tile.

    The top catches the light, the front is the base color, and the
    right side falls away — one consistent upper-left light source,
    matching the drop-shadow offset.
    """
    return shade(base, 1.45), base, shade(base, 0.62)


@lru_cache(maxsize=8192)
def floor_bevel(base: Color) -> tuple[Color, Color]:
    """(lit edge, shadow edge) for a beveled floor tile."""
    return shade(base, 1.35), shade(base, 0.55)


def torch_flicker(now_ms: int, *, reduced_motion: bool = False) -> float:
    """Deterministic flame flicker multiplier, 1 ± FLICKER_AMPLITUDE.

    A pure function of time (two incommensurate sines, no RNG), so
    the same frame always renders the same and outcomes never
    depend on it. Reduced motion means perfectly steady light.
    """
    if reduced_motion:
        return 1.0
    wave = (
        0.65 * math.sin(now_ms / 173.0)
        + 0.35 * math.sin(now_ms / 61.0 + 1.7)
    )
    return 1.0 + FLICKER_AMPLITUDE * wave


def torch_brightness(
    distance: float,
    radius: float = TORCH_RADIUS,
    *,
    now_ms: int | None = None,
    reduced_motion: bool = False,
    brightness_level: str = "normal",
) -> float:
    """Brightness multiplier for a visible tile ``distance`` away.

    Pure function of distance: 1.25 beside the hero (a warm pool of
    light), 1.0 a few tiles out, easing to 0.68 at the view edge
    and never below it, so nothing visible becomes unreadable.
    With ``now_ms`` the falloff flickers (see :func:`torch_flicker`),
    weighted by nearness: strongest beside the hero, exactly the
    steady value at the edge, so flicker can never make an edge
    tile, door, trap, or shrine dimmer than the steady falloff.
    """
    if radius <= 0:
        return 1.0
    fraction = max(0.0, min(1.0, distance / radius))
    # Smoothstep easing: gentle near the hero, steeper mid-range,
    # flattening at the edge instead of a hard ring.
    eased = fraction * fraction * (3.0 - 2.0 * fraction)
    brightness = (
        TORCH_NEAR_BOOST + (TORCH_EDGE_BRIGHTNESS - TORCH_NEAR_BOOST) * eased
    )
    if now_ms is not None:
        flicker = torch_flicker(now_ms, reduced_motion=reduced_motion)
        brightness *= 1.0 + (flicker - 1.0) * (1.0 - fraction)
    # Brightness/gamma preference scales the falloff, but the
    # ambient floor in apply_brightness keeps every visible tile
    # at or above the edge readability guarantee.
    return apply_brightness(
        max(TORCH_EDGE_BRIGHTNESS, brightness), brightness_level
    )


def torch_warmth(distance: float, radius: float = TORCH_RADIUS) -> float:
    """Warm-tint strength 0..1 for a tile ``distance`` from the hero.

    Full beside the hero, easing to zero at the view edge, so only
    the pool of light around the hero takes the warm cast and
    distant tiles keep their exact palette colors.
    """
    if radius <= 0:
        return 0.0
    fraction = max(0.0, min(1.0, distance / radius))
    return (1.0 - fraction) ** 2


def warm_tint(color: Color, strength: float) -> Color:
    """Shift ``color`` warm by ``strength`` (0..1): red up, blue down.

    Deliberately slight (at most +12% red / -14% blue at full
    strength) so palette colors — including the colorblind set —
    stay mutually distinct under the tint; shape/glyph markers
    above the lighting carry identity regardless.
    """
    strength = max(0.0, min(1.0, strength))
    if strength == 0.0:
        return color
    red, green, blue = color
    return (
        max(0, min(255, round(red * (1.0 + 0.12 * strength)))),
        max(0, min(255, round(green * (1.0 + 0.03 * strength)))),
        max(0, min(255, round(blue * (1.0 - 0.14 * strength)))),
    )


def lit_color(
    color: Color,
    brightness: float,
    *,
    visible: bool,
    warmth: float = 0.0,
) -> Color:
    """Apply torch ``brightness``/``warmth``; memory is never lit.

    Explored-but-unseen tiles are never brightened and never
    warmed, so remembered layout reads exactly as before.
    """
    if not visible:
        return shade(color, min(brightness, 1.0))
    return warm_tint(shade(color, brightness), warmth)


def wall_torch_positions(grid, level_seed: int) -> tuple[tuple[int, int], ...]:
    """Cached wrapper; see :func:`_wall_torch_positions`."""
    return _wall_torch_positions(grid_fingerprint(grid), level_seed)


@lru_cache(maxsize=32)
def _wall_torch_positions(grid, level_seed: int) -> tuple[tuple[int, int], ...]:
    """Decorative wall-torch tiles for one floor, deterministically.

    Candidates are wall tiles with a floor tile directly below
    (the extruded front face a torch can hang on); placement draws
    from its own RNG stream derived from ``level_seed``, so it can
    never shift layout, spawns, items, traps, doors, shrines, or
    elites. Torches are decoration only: no gameplay, FOV, or save
    state, and callers draw them only on explored tiles (dimmed
    from memory, light pool only while visible), so they never
    reveal unseen layout. The same grid + seed always yields the
    same torches, in sorted order.
    """
    height = len(grid)
    candidates = [
        (x, y)
        for y in range(height - 1)
        for x, tile in enumerate(grid[y])
        if tile != 0 and grid[y + 1][x] == 0
    ]
    rng = random.Random(level_seed ^ _WALL_TORCH_STREAM)
    rng.shuffle(candidates)
    chosen: list[tuple[int, int]] = []
    for position in candidates:
        if len(chosen) >= MAX_WALL_TORCHES:
            break
        if all(
            abs(position[0] - other[0]) + abs(position[1] - other[1])
            >= WALL_TORCH_SPACING
            for other in chosen
        ):
            chosen.append(position)
    return tuple(sorted(chosen))


def bob_offset(
    now_ms: int, phase: int = 0, *, reduced_motion: bool = False
) -> tuple[int, int]:
    """Idle bob: a 1px rise/fall, out of phase per fighter.

    ``phase`` is any stable per-fighter integer (position/key hash
    from the caller), so a crowd does not bob in lockstep and the
    same frame always renders the same. Reduced motion means still.
    """
    if reduced_motion:
        return (0, 0)
    angle = 2.0 * math.pi * ((now_ms + phase * 137) % BOB_PERIOD_MS) / BOB_PERIOD_MS
    return (0, round(math.sin(angle)))


# Stone & glow (0.20.0): texture variants and glow/HP-bar math.
TILE_VARIANTS = 4
GLOW_PERIOD_MS = 1600


def tile_variant(x: int, y: int, *, salt: int = 0) -> int:
    """Deterministic texture variant 0..TILE_VARIANTS-1 for a tile.

    A pure integer hash of the coordinates (plus a salt so floors
    and walls decorrelate): the same tile always renders the same
    crack/pebble/seam pattern, no RNG stream is consumed, and seed
    layout, spawns, and saves can never shift because of texture.
    """
    value = (
        x * 374761393 + y * 668265263 + salt * 1442695041
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return (value ^ (value >> 16)) % TILE_VARIANTS


def glow_pulse(
    now_ms: int, phase: int = 0, *, reduced_motion: bool = False
) -> float:
    """Pulsing-glow strength 0.35..1.0 for items/stairs/shrines.

    A pure sine of the animation clock, phase-shifted per tile so
    a room of loot does not throb in lockstep. Reduced motion
    means a steady mid-strength glow (the cue stays, the motion
    goes), matching the torch-flicker convention.
    """
    if reduced_motion:
        return 0.5
    angle = (
        2.0 * math.pi
        * ((now_ms + phase * 211) % GLOW_PERIOD_MS)
        / GLOW_PERIOD_MS
    )
    return 0.675 + 0.325 * math.sin(angle)


def hp_bar_fraction(hp: int, max_hp: int) -> float:
    """Hero HP as a clamped 0..1 bar fraction (0 if max is bogus)."""
    if max_hp <= 0:
        return 0.0
    return max(0.0, min(1.0, hp / max_hp))


def hp_bar_band(fraction: float) -> str:
    """HP-bar color band: ``"high"`` / ``"mid"`` / ``"low"``.

    Color is only a redundant cue — the numeric ``HP n/max`` text
    beside the bar always carries the exact value, in both
    palettes and both text sizes.
    """
    if fraction > 0.5:
        return "high"
    if fraction > 0.25:
        return "mid"
    return "low"


# Ambient depth (0.21.0): wall ambient occlusion + dust motes.
# Occlusion alphas stay modest: the darkest strip is under half
# black, so traps/doors/items on a wall-adjacent floor tile remain
# plainly readable in both palettes, visible or dimmed memory.
AO_EDGE_ALPHA = 105
AO_CORNER_ALPHA = 70
AO_DEPTH_PX = 7
DUST_MOTE_COUNT = 26
DUST_RADIUS_TILES = 6.0


def ao_edges(
    *,
    north: bool = False,
    south: bool = False,
    east: bool = False,
    west: bool = False,
) -> tuple[str, ...]:
    """Occluded floor edges, from known wall neighbours.

    The caller passes ``True`` only for neighbours that are both
    walls *and* explored, so occlusion never reveals unseen
    layout. Returns edge names in a stable order for the renderer.
    """
    edges = []
    if north:
        edges.append("north")
    if south:
        edges.append("south")
    if west:
        edges.append("west")
    if east:
        edges.append("east")
    return tuple(edges)


def ao_strip_alpha(step: int, depth: int = AO_DEPTH_PX) -> int:
    """Alpha of occlusion strip ``step`` px from the wall (0-based).

    Falls off quadratically from AO_EDGE_ALPHA at the wall to
    near-zero at ``depth`` px, so the gradient melts into the
    floor instead of ending in a hard line.
    """
    if depth <= 0 or step < 0 or step >= depth:
        return 0
    fraction = 1.0 - step / depth
    return round(AO_EDGE_ALPHA * fraction * fraction)


def dust_motes(
    now_ms: int,
    hero: tuple[int, int],
    *,
    reduced_motion: bool = False,
) -> tuple[tuple[float, float, int, int], ...]:
    """Dust motes drifting in the hero's torchlight.

    Each mote is ``(x_tiles, y_tiles, alpha, radius_px)`` in board
    tile coordinates (fractional). Placement is a pure hash of the
    mote index — no RNG stream — scattered in a disc of
    DUST_RADIUS_TILES around the hero; each mote slowly bobs and
    sways on incommensurate sines (stilled under reduced motion,
    where motes hang faint and static). Alpha fades toward the
    disc edge so motes never pop in at the view boundary. The
    caller draws a mote only when its tile is visible and torch
    lighting is on, so motes never reveal unseen layout.
    """
    motes = []
    for index in range(DUST_MOTE_COUNT):
        # Deterministic scatter: golden-angle spiral, hash-jittered.
        angle = index * 2.399963
        radius = DUST_RADIUS_TILES * math.sqrt(
            (index + 0.5) / DUST_MOTE_COUNT
        )
        jitter = ((index * 2654435761) & 0xFFFF) / 0xFFFF - 0.5
        base_x = hero[0] + 0.5 + math.cos(angle) * radius + jitter * 0.6
        base_y = hero[1] + 0.5 + math.sin(angle) * radius - jitter * 0.6
        if reduced_motion:
            drift_x = drift_y = 0.0
        else:
            drift_x = 0.16 * math.sin(now_ms / 2400.0 + index * 1.7)
            drift_y = 0.13 * math.sin(now_ms / 3100.0 + index * 2.3)
        fade = max(0.0, 1.0 - radius / DUST_RADIUS_TILES)
        alpha = round(70 * fade * fade)
        if alpha <= 0:
            continue
        motes.append(
            (base_x + drift_x, base_y + drift_y, alpha, 1 + index % 2)
        )
    return tuple(motes)


def _ease_out(fraction: float) -> float:
    fraction = max(0.0, min(1.0, fraction))
    return 1.0 - (1.0 - fraction) ** 2


@dataclass
class _Effect:
    kind: str  # "hit" | "floater" | "death"
    position: tuple[int, int]
    start_ms: int
    duration_ms: int
    text: str = ""
    heal: bool = False
    # XP award floater ("+10 XP"): kept apart from damage/heal
    # numbers so it can wear the XP violet and be suppressed
    # under reduced motion (see ``xp_floaters``).
    xp: bool = False
    fighter_key: str = ""
    name: str = ""
    is_hero: bool = False
    direction: tuple[int, int] = (0, 0)  # lunge/recoil direction, in px sign
    target_id: int = 0
    attacker_id: int = 0
    # Damage-direction: hero tile is ``position``; these carry the
    # explicitly noted attacker tile and the damage dealt.
    attacker_position: tuple[int, int] | None = None
    amount: int = 0
    # Death dissolve: data-file color (palette remaps at draw),
    # plus tier/biome snapshotted at death for the mote burst
    # and elite/boss ring (core/death_dissolve.py).
    color: tuple[int, int, int] = (255, 255, 255)
    is_elite: bool = False
    is_boss: bool = False
    biome_key: str = "stone_crypt"
    # Crit pop (core/crit_pop.py): heavy/noted damage floater.
    crit: bool = False
    # Attack arc: explicitly noted attacker identity (kind="attack";
    # ``position`` is the victim tile, ``attacker_position`` the
    # attacker's, ``fighter_key``/``name``/``is_hero``/``color``
    # describe the attacker).

    def fraction(self, now_ms: int) -> float:
        if self.duration_ms <= 0:
            return 1.0
        return max(0.0, min(1.0, (now_ms - self.start_ms) / self.duration_ms))


@dataclass
class _Seen:
    hp: int
    position: tuple[int, int]
    alive: bool
    visible: bool = True
    is_hero: bool = False


@dataclass
class _Slide:
    # Fractional tile position the slide starts from (fractional
    # when a step interrupts an earlier slide mid-flight).
    from_position: tuple[float, float]
    to_position: tuple[int, int]
    start_ms: int
    # 120ms per observed tile: a double-step between frames takes
    # twice as long as a single step (core/glide.py).
    duration_ms: int = 120
    # Glow-trail identity (core/glow_trails.py), snapshotted when
    # the step is observed so the tail keeps the fighter's shape
    # and palette color even if it is hit mid-glide. ``dash`` is
    # set only by an explicit note_dash, never guessed from a
    # two-tile jump (a fast double-step looks identical).
    is_hero: bool = False
    key: str = ""
    name: str = ""
    color: tuple[int, int, int] = (255, 255, 255)
    is_elite: bool = False
    is_boss: bool = False
    dash: bool = False


@dataclass
class _Spawn:
    # One enemy's first-reveal animation (core/spawn_animation.py).
    # ``position`` tracks the fighter's current tile so the ring
    # follows a step taken during the 200ms; ``seed`` stays hashed
    # from the reveal tile so the motes never jump.
    start_ms: int
    seed: int
    name: str
    key: str
    is_elite: bool
    is_boss: bool
    color: tuple[int, int, int]
    position: tuple[int, int]


@dataclass
class VisualEffects:
    """Frame-to-frame observer turning HP/death changes into effects.

    The front end calls :meth:`observe` once per rendered frame with
    the fighters it is about to draw (hero + enemies) and which of
    them are visible; effects are then read back as per-fighter
    offsets/flashes plus floating text and death ghosts. Nothing
    here is saved, and resetting (new floor/load/restart) forgets
    every baseline so a fresh floor never ghosts the previous one.
    """

    _seen: dict[int, _Seen] = field(default_factory=dict)
    _slides: dict[int, _Slide] = field(default_factory=dict)
    _shake_start_ms: int | None = None
    _effects: list[_Effect] = field(default_factory=list)
    _last_ms: int | None = None
    _shrines_seen: dict[int, bool] = field(default_factory=dict)
    _pending_bursts: list[tuple[str, tuple[int, int]]] = field(
        default_factory=list
    )
    # (tile, amount) XP awards noted during a turn, materialised
    # on the next observed frame like bursts.
    _pending_xp: list[tuple[tuple[int, int], int]] = field(
        default_factory=list
    )
    # (hero tile, attacker tile, damage) noted during a turn,
    # materialised on the next observed frame like bursts.
    _pending_indicators: list[
        tuple[tuple[int, int], tuple[int, int], int]
    ] = field(default_factory=list)
    # Spawn-in reveal: active animations by fighter id, plus the
    # ids already revealed this floor (first reveal only; reset
    # on a new floor/load re-baselines everyone silently).
    _spawns: dict[int, _Spawn] = field(default_factory=dict)
    _revealed: set[int] = field(default_factory=set)
    # (fighter id, origin, destination) dashes noted during a
    # turn, materialised on the next observed frame like bursts
    # and damage indicators (the turn has no render clock).
    _pending_dashes: list[
        tuple[int, tuple[int, int], tuple[int, int]]
    ] = field(default_factory=list)
    # Attack arcs noted during a turn, materialised next frame:
    # (attacker pos, victim pos, name, key, is_hero, color).
    _pending_attacks: list[tuple] = field(default_factory=list)
    # Victim tiles with an explicitly noted crit this turn
    # (core/crit_pop.py), matched to the damage floater the
    # observer creates next frame; heavy hits need no note.
    _pending_crits: set[tuple[int, int]] = field(default_factory=set)
    # Boss intro: active intro start per fighter id, plus ids
    # whose intro already played this floor (first sight only).
    _boss_intros: dict[int, tuple] = field(default_factory=dict)
    _boss_intro_seen: set[int] = field(default_factory=set)
    # Hero cloak cloth (core/cloak.py): one verlet chain for the
    # hero, advanced once per rendered frame by hero_cloak().
    _cloak: CloakSim = field(default_factory=CloakSim)
    _cloak_hero_id: int | None = None
    # Footprint/scuff trails (core/footprints.py): bounded memory
    # of recent visible steps, resolved per frame by footprints().
    _footprints: FootprintTracker = field(default_factory=FootprintTracker)

    def reset(self) -> None:
        self._seen.clear()
        self._slides.clear()
        self._shake_start_ms = None
        self._effects.clear()
        self._last_ms = None
        self._shrines_seen.clear()
        # A noted hit belongs to the floor it happened on; a new
        # floor/load must never point at the old floor's attacker.
        self._pending_indicators.clear()
        # A noted dash belongs to the floor it happened on; a new
        # floor/load must never streak across it.
        self._pending_dashes.clear()
        self._pending_attacks.clear()
        # An XP award belongs to the floor it was earned on.
        self._pending_xp.clear()
        self._pending_crits.clear()
        self._spawns.clear()
        self._revealed.clear()
        self._boss_intros.clear()
        self._boss_intro_seen.clear()
        # New floor/load: the cloak re-drapes where the hero
        # stands instead of streaking from the old floor.
        self._cloak.reset()
        self._cloak_hero_id = None
        # Prints belong to the floor they were stepped on; a new
        # floor/load starts with clean ground.
        self._footprints.reset()
        # Pending bursts survive a reset on purpose: descending
        # resets the observer for the new floor, then queues the
        # descend burst to materialise on the next rendered frame.

    def queue_burst(self, kind: str, position: tuple[int, int]) -> None:
        """Queue a particle burst for the next observed frame.

        For events the frame observer cannot see as a transition
        (descending replaces the whole floor). Rendering-only: the
        burst starts at the next frame's clock, never blocks input,
        and is dropped silently if no frame is ever drawn.
        """
        self._pending_bursts.append((kind, position))

    def queue_xp(
        self, position: tuple[int, int], amount: int
    ) -> None:
        """Queue a ``+N XP`` floater for the next observed frame.

        Called by the game at the kill site, so the number rises
        from the slain enemy's tile; rendering-only, like bursts.
        Non-positive awards queue nothing.
        """
        if amount > 0:
            self._pending_xp.append((position, amount))

    def note_hero_damage(
        self,
        hero_position: tuple[int, int],
        attacker_position: tuple[int, int],
        damage: int = 1,
    ) -> bool:
        """Note an enemy hit on the hero for the direction chevron.

        Called by the game at the actual attack site (melee and
        ranged), so attribution is exact — trap/poison damage,
        which never calls this, raises no chevron instead of
        blaming the nearest enemy. The chevron materialises on
        the next observed frame (the turn has no render clock),
        merges with a same-sector chevron already showing, and
        is capped at ``MAX_INDICATORS`` directions. Returns
        False when there is nothing to point at (same tile or
        no damage).
        """
        if damage <= 0 or direction_vector(hero_position, attacker_position) is None:
            return False
        self._pending_indicators.append(
            (hero_position, attacker_position, damage)
        )
        return True

    def note_dash(
        self,
        fighter,
        origin: tuple[int, int],
        destination: tuple[int, int],
    ) -> bool:
        """Note a successful dash for its afterimage streak.

        Called by the game at the dash site, so the streak marks
        a real dash — a two-tile jump observed between frames is
        just as often a fast double-step and only earns the
        ordinary movement trail. Materialises on the next
        observed frame, when the glide it decorates starts; a
        dash that kills the hero on landing never glides, so its
        note simply expires unmatched. Returns False for anything
        that is not a two-tile cardinal dash.
        """
        dx = destination[0] - origin[0]
        dy = destination[1] - origin[1]
        if (abs(dx), abs(dy)) not in ((2, 0), (0, 2)):
            return False
        self._pending_dashes.append((id(fighter), origin, destination))
        return True

    def note_attack(self, attacker, victim, *, attacker_is_hero=False) -> bool:
        """Note a real attack for its arc/streak animation.

        Called by the game at the actual attack site (hero melee/
        bow/whirlwind, enemy melee/ranged), so attribution is
        exact — trap/poison/bomb damage never calls this and
        never swings a phantom weapon. The caller only notes
        attacks it may show (an unseen enemy attacker is not
        noted, so the arc cannot reveal it). Materialises on
        the next observed frame; capped at ``MAX_ATTACK_ARCS``
        concurrent arcs, oldest dropped. Returns False for a
        same-tile non-attack.
        """
        if attacker.position == victim.position:
            return False
        self._pending_attacks.append((
            attacker.position,
            victim.position,
            attacker.name,
            getattr(attacker, "key", ""),
            bool(attacker_is_hero),
            tuple(getattr(attacker, "color", (255, 255, 255))),
        ))
        return True

    def note_crit(self, victim) -> bool:
        """Note a critical hit on ``victim`` for the crit pop.

        For a future crit mechanic to call at the real attack
        site; today heavy hits (core/crit_pop.CRIT_DAMAGE) pop
        without a note. The note matches the damage floater the
        observer creates on the next frame at the victim's tile
        and expires unmatched, so it can never pop a later,
        unrelated number. Returns False for a missing victim.
        """
        position = getattr(victim, "position", None)
        if position is None:
            return False
        self._pending_crits.add(tuple(position))
        return True

    def observe(
        self, entries, now_ms: int, *, shrines=(),
        reduced_motion: bool = False, biome_key: str = "stone_crypt",
    ):
        """Record one frame; return the hits seen this frame.

        ``entries`` is an iterable of ``(fighter, is_hero, visible)``.
        A fighter seen for the first time only sets a baseline (no
        effect), and changes that happen out of sight update the
        baseline silently, so effects never reveal unseen action.
        The one exception is an enemy's first reveal (unseen ->
        visible, or a new fighter appearing in sight after a
        baseline frame), which starts its spawn-in animation (see
        ``core/spawn_animation.py``) unless ``reduced_motion``
        makes the reveal instant. ``shrines`` is an iterable of
        ``(shrine, visible)``; a shrine flipping to spent while
        visible bursts particles, a first sighting or an unseen
        flip only sets the baseline.

        ``biome_key`` names the floor's ground material for
        footprint trails (``core/footprints.py``) and tints the
        death-dissolve motes; presentation only, never rules.

        The return value lists ``(damage, is_hero, killed)`` for
        each visible hit observed, so the front end can trigger
        hit-stop (``core/effects.py``) without re-deriving HP
        changes; callers that do not care may ignore it.
        """
        impacts: list[tuple[int, bool, bool]] = []
        if self._last_ms is not None and now_ms < self._last_ms:
            # Clock went backwards (tests, new session): start clean
            # rather than expiring everything oddly.
            self.reset()
        # A spawn-in only starts once a baseline frame exists, so
        # floor entry/load (first frame after a reset) never fades
        # in every visible enemy at once.
        had_baseline = self._last_ms is not None
        self._last_ms = now_ms
        for kind, position in self._pending_bursts:
            self._effects.append(
                _Effect(
                    kind="burst",
                    position=position,
                    start_ms=now_ms,
                    duration_ms=PARTICLE_MS,
                    name=kind,
                )
            )
        self._pending_bursts.clear()
        for position, amount in self._pending_xp:
            self._effects.append(
                _Effect(
                    kind="floater",
                    position=position,
                    start_ms=now_ms,
                    duration_ms=FLOATER_MS,
                    text=f"+{amount} XP",
                    xp=True,
                )
            )
        self._pending_xp.clear()
        for hero_pos, attacker_pos, damage in self._pending_indicators:
            unit = direction_vector(hero_pos, attacker_pos)
            if unit is None:
                continue
            sector = sector_name(unit)
            # Same direction again: refresh that chevron (keeping
            # the bigger hit's size) instead of stacking duplicates.
            for effect in self._effects:
                if (
                    effect.kind == "damage_direction"
                    and effect.attacker_position is not None
                    and sector_name(
                        direction_vector(
                            effect.position, effect.attacker_position
                        )
                        or (1.0, 0.0)
                    )
                    == sector
                ):
                    damage = max(damage, effect.amount)
            self._effects = [
                effect
                for effect in self._effects
                if not (
                    effect.kind == "damage_direction"
                    and effect.attacker_position is not None
                    and sector_name(
                        direction_vector(
                            effect.position, effect.attacker_position
                        )
                        or (1.0, 0.0)
                    )
                    == sector
                )
            ]
            self._effects.append(
                _Effect(
                    kind="damage_direction",
                    position=hero_pos,
                    start_ms=now_ms,
                    duration_ms=INDICATOR_MS,
                    attacker_position=attacker_pos,
                    amount=damage,
                )
            )
        self._pending_indicators.clear()
        for atk_pos, vic_pos, atk_name, atk_key, atk_hero, atk_color in (
            self._pending_attacks
        ):
            self._effects.append(
                _Effect(
                    kind="attack",
                    position=vic_pos,
                    start_ms=now_ms,
                    duration_ms=ATTACK_ARC_MS,
                    fighter_key=atk_key,
                    name=atk_name,
                    is_hero=atk_hero,
                    attacker_position=atk_pos,
                    color=atk_color,
                )
            )
        self._pending_attacks.clear()
        arcs = [e for e in self._effects if e.kind == "attack"]
        if len(arcs) > MAX_ATTACK_ARCS:
            keep = {id(e) for e in arcs[-MAX_ATTACK_ARCS:]}
            self._effects = [
                e for e in self._effects
                if e.kind != "attack" or id(e) in keep
            ]
        indicators = [
            e for e in self._effects if e.kind == "damage_direction"
        ]
        if len(indicators) > MAX_INDICATORS:
            keep = {id(e) for e in indicators[-MAX_INDICATORS:]}
            self._effects = [
                e
                for e in self._effects
                if e.kind != "damage_direction" or id(e) in keep
            ]
        for shrine, visible in shrines:
            spent = bool(getattr(shrine, "spent", False))
            previous_spent = self._shrines_seen.get(id(shrine))
            self._shrines_seen[id(shrine)] = spent
            if visible and previous_spent is False and spent:
                self._effects.append(
                    _Effect(
                        kind="burst",
                        position=shrine.position,
                        start_ms=now_ms,
                        duration_ms=PARTICLE_MS,
                        name="shrine",
                    )
                )
        entries = list(entries)
        by_id = {id(fighter): (fighter, is_hero) for fighter, is_hero, _ in entries}
        for fighter, is_hero, visible in entries:
            previous = self._seen.get(id(fighter))
            current = _Seen(
                fighter.hp, fighter.position, fighter.is_alive, visible,
                is_hero,
            )
            self._seen[id(fighter)] = current
            self._track_footprints(
                fighter, is_hero, previous, current, visible, now_ms,
                biome_key=biome_key,
            )
            self._track_slide(fighter, is_hero, previous, current, visible, now_ms)
            self._track_spawn(
                fighter, is_hero, previous, current, visible,
                now_ms, had_baseline=had_baseline,
                reduced_motion=reduced_motion,
            )
            self._track_boss_intro(fighter, is_hero, current, visible, now_ms)
            if previous is None or not visible:
                continue
            if previous.alive and not current.alive:
                self._effects.append(
                    _Effect(
                        kind="death",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=DEATH_EFFECT_MS,
                        fighter_key=getattr(fighter, "key", ""),
                        name=fighter.name,
                        is_hero=is_hero,
                        color=cast(
                            tuple[int, int, int],
                            tuple(
                                getattr(fighter, "color", (255, 255, 255))
                            ),
                        ),
                        is_elite=bool(
                            getattr(fighter, "is_elite", False)
                        ),
                        is_boss=bool(
                            getattr(fighter, "is_boss", False)
                        ),
                        biome_key=biome_key,
                    )
                )
                self._effects.append(
                    _Effect(
                        kind="burst",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=PARTICLE_MS,
                        name="death",
                    )
                )
            delta = current.hp - previous.hp
            if delta < 0 and previous.alive:
                impacts.append((-delta, is_hero, not current.alive))
                if is_hero:
                    # Board shake on hero damage only (see
                    # screen_shake); enemy hits never shake.
                    self._shake_start_ms = now_ms
                    # Chromatic flash source (core/screen_effects.py):
                    # any observed hero damage, trap/poison included
                    # (it claims no direction, unlike the arc).
                    self._effects.append(
                        _Effect(
                            kind="screen_hit",
                            position=current.position,
                            start_ms=now_ms,
                            duration_ms=CHROMATIC_MS,
                            amount=-delta,
                        )
                    )
                direction, attacker_id = self._attacker_direction(fighter, by_id)
                self._effects.append(
                    _Effect(
                        kind="hit",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=HIT_EFFECT_MS,
                        fighter_key=getattr(fighter, "key", ""),
                        name=fighter.name,
                        is_hero=is_hero,
                        direction=direction,
                        target_id=id(fighter),
                        attacker_id=attacker_id,
                    )
                )
                self._effects.append(
                    _Effect(
                        kind="floater",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=FLOATER_MS,
                        text=str(delta),
                        crit=is_crit_damage(
                            -delta,
                            noted=current.position in self._pending_crits,
                        ),
                    )
                )
            elif delta > 0 and current.alive:
                if is_hero:
                    # Heal glow (core/screen_effects.py): potion,
                    # shrine, regen — any observed
                    # hero HP gain. Enemy heals never glow.
                    self._effects.append(
                        _Effect(
                            kind="screen_heal",
                            position=current.position,
                            start_ms=now_ms,
                            duration_ms=HEAL_MS,
                            amount=delta,
                        )
                    )
                self._effects.append(
                    _Effect(
                        kind="floater",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=FLOATER_MS,
                        text=f"+{delta}",
                        heal=True,
                    )
                )
        self._effects = [
            effect
            for effect in self._effects
            if now_ms - effect.start_ms < effect.duration_ms
        ]
        self._trim_floaters()
        # A slide outlives its glide by the glow trail's tail
        # (core/glow_trails.py): the offset is already (0, 0) by
        # then, so keeping it only lets the ghosts catch up and
        # vanish one by one. The full-intensity life bounds the
        # retention; trails() itself honours the live setting.
        self._slides = {
            fighter_id: slide
            for fighter_id, slide in self._slides.items()
            if _slide_offset_px(
                slide.from_position, slide.to_position,
                slide.start_ms, now_ms,
                duration_ms=slide.duration_ms,
            ) != (0, 0)
            or now_ms - slide.start_ms < 1
            or now_ms - slide.start_ms
            < trail_life_ms(slide.duration_ms, dash=slide.dash)
        }
        # Spawn-ins expire on their own timer; reveal bookkeeping
        # is pruned to fighters still on the floor so a recycled
        # id can never suppress a future enemy's reveal.
        self._spawns = {
            fighter_id: spawn
            for fighter_id, spawn in self._spawns.items()
            if fighter_id in by_id
            and now_ms - spawn.start_ms < SPAWN_MS
        }
        self._revealed &= set(by_id)
        self._footprints.prune_owners(by_id)
        # Any dash note not matched to a glide this frame (lethal
        # landing, unseen, teleported) expires: it must never
        # streak a later, unrelated jump.
        self._pending_dashes.clear()
        # Unmatched crit notes expire with the frame, like dashes.
        self._pending_crits.clear()
        self._boss_intros = {
            fighter_id: intro
            for fighter_id, intro in self._boss_intros.items()
            if fighter_id in by_id
            and now_ms - intro[0]
            < boss_intro_duration_ms(reduced_motion=reduced_motion)
            + 600  # keep through a reduced->full toggle mid-intro
        }
        self._boss_intro_seen &= set(by_id)
        return impacts

    def _track_boss_intro(self, fighter, is_hero, current, visible, now_ms):
        """Start a boss's intro on its first sighting this floor.

        Unlike the spawn reveal, a boss visible on the baseline
        frame (descending into its room) still gets its intro —
        that arrival is the moment it exists for. Unseen or dead
        bosses never start one, leaving view does not replay it,
        and dying mid-intro cancels it (dissolve owns the tile).
        """
        fighter_id = id(fighter)
        if is_hero or not getattr(fighter, "is_boss", False):
            return
        if not current.alive:
            self._boss_intros.pop(fighter_id, None)
            return
        if visible and fighter_id not in self._boss_intro_seen:
            self._boss_intro_seen.add(fighter_id)
            self._boss_intros[fighter_id] = (
                now_ms, fighter.name, getattr(fighter, "key", ""),
                tuple(getattr(fighter, "color", (255, 255, 255))),
            )

    def boss_intro_state(
        self, fighter, now_ms: int, *, intensity: int = 100,
        reduced_motion: bool = False,
    ) -> BossIntroState | None:
        """``fighter``'s boss-intro state this frame, or ``None``."""
        intro = self._boss_intros.get(id(fighter))
        start = intro[0] if intro else None
        seen = self._seen.get(id(fighter))
        if start is None or seen is None:
            return None
        if not seen.visible or not seen.alive:
            return None
        return resolve_boss_intro(
            fighter.position, fighter.name,
            getattr(fighter, "key", ""),
            cast(
                tuple[int, int, int],
                tuple(getattr(fighter, "color", (255, 255, 255))),
            ),
            start, now_ms,
            intensity=intensity, reduced_motion=reduced_motion,
        )

    def boss_intros(
        self, now_ms: int, *, intensity: int = 100,
        reduced_motion: bool = False,
    ) -> tuple[BossIntroState, ...]:
        """All active boss intros (visible living bosses only).

        Resolved from the last observed frame's identity, so a
        boss that left view or died mid-intro drops out.
        """
        result = []
        for fighter_id, intro in list(self._boss_intros.items()):
            seen = self._seen.get(fighter_id)
            if seen is None or not seen.visible or not seen.alive:
                continue
            start, name, key, color = intro
            state = resolve_boss_intro(
                seen.position, name, key, color,
                start, now_ms,
                intensity=intensity, reduced_motion=reduced_motion,
            )
            if state is not None:
                result.append(state)
        return tuple(result)

    def attack_arcs(
        self, now_ms: int, *, intensity: int = 100,
        reduced_motion: bool = False,
    ) -> tuple[AttackArcState, ...]:
        """Active attack arcs/streaks from noted attacks.

        Reduced motion / intensity 0 resolve to none (flash +
        floater still mark the hit); expired arcs drop out.
        """
        result = []
        for effect in self._effects:
            if effect.kind != "attack" or effect.attacker_position is None:
                continue
            state = resolve_attack_arc(
                effect.attacker_position, effect.position,
                effect.name, effect.fighter_key, effect.is_hero,
                effect.color, effect.start_ms, now_ms,
                intensity=intensity, reduced_motion=reduced_motion,
            )
            if state is not None:
                result.append(state)
        return tuple(result)

    def walk_pose(
        self, fighter, now_ms: int, *, reduced_motion: bool = False,
    ) -> WalkPose | None:
        """``fighter``'s walk pose while it glides, else ``None``.

        Derived from the active slide: progress and travel
        direction feed the per-species gait (feet/flutter/ooze/
        slither/stomp/glide). At rest, unseen, dead, or under
        reduced motion there is no pose.
        """
        slide = self._slides.get(id(fighter))
        seen = self._seen.get(id(fighter))
        if slide is None or seen is None:
            return None
        if not seen.visible or not seen.alive:
            return None
        if slide.to_position != fighter.position or slide.duration_ms <= 0:
            return None
        progress = (now_ms - slide.start_ms) / slide.duration_ms
        dx = slide.to_position[0] - slide.from_position[0]
        dy = slide.to_position[1] - slide.from_position[1]
        direction = ((dx > 0) - (dx < 0), (dy > 0) - (dy < 0))
        return _walk_pose(
            getattr(fighter, "key", ""), progress, direction,
            is_hero=seen.is_hero,
            reduced_motion=reduced_motion,
        )

    def _track_spawn(
        self, fighter, is_hero, previous, current, visible,
        now_ms, *, had_baseline, reduced_motion,
    ):
        """Start/cancel one enemy's first-reveal animation.

        A reveal starts only per ``is_first_reveal`` (living
        enemy, first appearance in view, baseline frame exists);
        reduced motion records nothing, so the reveal is instant
        and toggling it off mid-window cannot resurrect a fade.
        Going unseen or dying mid-animation cancels it — the
        death dissolve owns the tile from there — and an active
        animation's tile follows the fighter if it steps.
        """
        fighter_id = id(fighter)
        if not visible or not current.alive:
            self._spawns.pop(fighter_id, None)
            return
        spawn = self._spawns.get(fighter_id)
        if spawn is not None:
            spawn.position = current.position
        if is_hero:
            return
        if is_first_reveal(
            is_hero=is_hero,
            alive=current.alive,
            visible=visible,
            previously_visible=(
                previous.visible if previous is not None else None
            ),
            already_revealed=fighter_id in self._revealed,
            had_baseline=had_baseline,
        ) and not reduced_motion:
            key = getattr(fighter, "key", "")
            self._spawns[fighter_id] = _Spawn(
                start_ms=now_ms,
                seed=spawn_seed(key, fighter.name, current.position),
                name=fighter.name,
                key=key,
                # Champions share the elite spawn ring / glow trail:
                # both are "special" tells, crown vs star separates them.
                is_elite=bool(
                    getattr(fighter, "is_elite", False)
                    or getattr(fighter, "is_champion", False)
                ),
                is_boss=bool(getattr(fighter, "is_boss", False)),
                color=tuple(getattr(fighter, "color", (255, 255, 255))),
                position=current.position,
            )
        self._revealed.add(fighter_id)

    def spawn_state(
        self, fighter, now_ms: int, *, intensity: int = 100,
        reduced_motion: bool = False,
    ) -> SpawnState | None:
        """``fighter``'s reveal state this frame, or ``None``.

        ``None`` means draw the fighter normally at full opacity:
        no reveal in progress, it expired, reduced motion makes
        the reveal instant, or the fighter is not currently
        visible/alive in the last observed frame (an unseen
        enemy is never animated). ``intensity`` is the raw
        0/50/100 preference and scales only the motes.
        """
        spawn = self._spawns.get(id(fighter))
        seen = self._seen.get(id(fighter))
        if spawn is None or seen is None:
            return None
        if not seen.visible or not seen.alive:
            return None
        state = resolve_spawn(
            fighter.position,
            spawn.name,
            spawn.key,
            spawn.start_ms,
            now_ms,
            is_elite=spawn.is_elite,
            is_boss=spawn.is_boss,
            color=spawn.color,
            seed=spawn.seed,
            intensity=intensity,
            reduced_motion=reduced_motion,
        )
        if state is None and now_ms - spawn.start_ms >= SPAWN_MS:
            self._spawns.pop(id(fighter), None)
        return state

    def spawns(
        self, now_ms: int, *, intensity: int = 100,
        reduced_motion: bool = False,
    ) -> tuple[SpawnState, ...]:
        """All active reveal states (visible living enemies only)."""
        result = []
        for fighter_id, spawn in list(self._spawns.items()):
            seen = self._seen.get(fighter_id)
            if seen is None or not seen.visible or not seen.alive:
                continue
            state = resolve_spawn(
                spawn.position,
                spawn.name,
                spawn.key,
                spawn.start_ms,
                now_ms,
                is_elite=spawn.is_elite,
                is_boss=spawn.is_boss,
                color=spawn.color,
                seed=spawn.seed,
                intensity=intensity,
                reduced_motion=reduced_motion,
            )
            if state is not None:
                result.append(state)
            elif now_ms - spawn.start_ms >= SPAWN_MS:
                self._spawns.pop(fighter_id, None)
        return tuple(result)

    def _track_slide(self, fighter, is_hero, previous, current, visible, now_ms):
        """Start/retarget/clear one fighter's tile slide.

        Only a visible 1- or 2-tile step by a living fighter slides:
        first sightings, unseen moves (which must not reveal action
        out of sight), teleports (blink), and deaths appear exactly
        on their tile. A step that interrupts a slide starts from
        the fighter's current visual position, so rapid moves chain
        smoothly and input is never delayed or snapped back.
        """
        fighter_id = id(fighter)
        if (
            previous is None
            or not visible
            or not previous.visible
            or not previous.alive
            or not current.alive
            or previous.position == current.position
        ):
            if (
                previous is not None
                and previous.position != current.position
            ) or not current.alive:
                self._slides.pop(fighter_id, None)
            return
        if not is_slideable_step(previous.position, current.position):
            self._slides.pop(fighter_id, None)
            return
        existing = self._slides.get(fighter_id)
        if existing is not None:
            from_position = slide_visual_position(
                existing.from_position,
                existing.to_position,
                existing.start_ms,
                now_ms,
                duration_ms=existing.duration_ms,
            )
        else:
            from_position = (
                float(previous.position[0]),
                float(previous.position[1]),
            )
        # A noted dash matching this exact jump upgrades the
        # ordinary trail to the afterimage streak; the note is
        # consumed either way once its destination is observed,
        # so a stale note can never streak a later double-step.
        dash = False
        remaining = []
        for noted_id, _origin, destination in self._pending_dashes:
            if noted_id == fighter_id and destination == current.position:
                dash = True
            elif noted_id != fighter_id:
                remaining.append((noted_id, _origin, destination))
        self._pending_dashes = remaining
        self._slides[fighter_id] = _Slide(
            from_position=from_position,
            to_position=current.position,
            start_ms=now_ms,
            duration_ms=glide_duration_ms(
                step_tiles(previous.position, current.position)
            ),
            is_hero=is_hero,
            key=getattr(fighter, "key", ""),
            name=fighter.name,
            color=tuple(getattr(fighter, "color", (255, 255, 255))),
            # Champions share the elite spawn ring / glow trail:
                # both are "special" tells, crown vs star separates them.
                is_elite=bool(
                    getattr(fighter, "is_elite", False)
                    or getattr(fighter, "is_champion", False)
                ),
            is_boss=bool(getattr(fighter, "is_boss", False)),
            dash=dash,
        )

    def _trim_floaters(self) -> None:
        """Cap concurrent floating numbers, oldest dropped first."""
        floaters = [e for e in self._effects if e.kind == "floater"]
        if len(floaters) <= MAX_FLOATERS:
            return
        keep = {id(effect) for effect in cap_floaters(floaters)}
        self._effects = [
            effect
            for effect in self._effects
            if effect.kind != "floater" or id(effect) in keep
        ]

    def slide_offset(
        self, fighter, now_ms: int, *, tile_size: int = 24,
        reduced_motion: bool = False,
    ) -> tuple[int, int]:
        """Pixel slide offset alone (for the ground shadow)."""
        slide = self._slides.get(id(fighter))
        if slide is None or slide.to_position != fighter.position:
            return (0, 0)
        return _slide_offset_px(
            slide.from_position,
            slide.to_position,
            slide.start_ms,
            now_ms,
            tile_size=tile_size,
            duration_ms=slide.duration_ms,
            reduced_motion=reduced_motion,
        )

    def snap(self, fighter) -> None:
        """Forget any glide and re-baseline ``fighter`` where it stands.

        For teleports the observer cannot distinguish from a step
        (a blink landing one or two tiles away): the game layer
        calls this right after moving the fighter, so the next
        frame draws it exactly on the destination tile instead of
        gliding there. HP/aliveness baselines are untouched, so
        hit effects that frame still register.
        """
        self._slides.pop(id(fighter), None)
        # A teleport also voids any noted dash for this fighter:
        # its streak must not attach to whatever step comes next.
        self._pending_dashes = [
            note for note in self._pending_dashes
            if note[0] != id(fighter)
        ]
        # A blink must not drag the cloak across the floor either:
        # it re-drapes at the destination on the next frame.
        if self._cloak_hero_id == id(fighter):
            self._cloak.reset()
            self._cloak_hero_id = None
        seen = self._seen.get(id(fighter))
        if seen is not None:
            seen.position = fighter.position

    def visual_position(
        self, fighter, now_ms: int, *, tile_size: int = 24,
        reduced_motion: bool = False,
    ) -> tuple[float, float]:
        """Fractional tile position where ``fighter`` is drawn now.

        The logical tile plus the glide offset: anchors that
        travel with the sprite (torch light, vignette, depth
        sorting, markers) use this so they never snap a tile
        ahead of the fighter. Exactly the logical tile at rest
        and under reduced motion.
        """
        return _visual_position(
            fighter.position,
            self.slide_offset(
                fighter, now_ms, tile_size=tile_size,
                reduced_motion=reduced_motion,
            ),
            tile_size=tile_size,
        )

    def slide_hop(
        self, fighter, now_ms: int, *, reduced_motion: bool = False,
    ) -> int:
        """Upward hop (px) of ``fighter``'s glide this frame, else 0."""
        slide = self._slides.get(id(fighter))
        if slide is None or slide.to_position != fighter.position:
            return 0
        return glide_hop_px(
            slide.start_ms, now_ms,
            duration_ms=slide.duration_ms,
            reduced_motion=reduced_motion,
        )

    def screen_shake(
        self, now_ms: int, *, reduced_motion: bool = False,
        intensity: int = 100,
    ) -> tuple[int, int]:
        """Board-shake offset from the latest hero damage.

        Scaled by the effects ``intensity`` (0/50/100); intensity 0
        or reduced motion means the board never moves.
        """
        return scale_shake(
            shake_offset(
                self._shake_start_ms, now_ms,
                reduced_motion=reduced_motion,
            ),
            intensity,
            reduced_motion=reduced_motion,
        )

    @staticmethod
    def _attacker_direction(victim, by_id) -> tuple[tuple[int, int], int]:
        """Sign vector from the nearest other living fighter to victim.

        Used for the victim's recoil (and, mirrored, it implies the
        attacker's lunge direction). (0, 0) when nobody is near —
        a trap or poison tick still flashes, it just does not shove.
        """
        best = None
        for other_id, (other, _is_hero) in by_id.items():
            if other is victim or not other.is_alive:
                continue
            dx = victim.position[0] - other.position[0]
            dy = victim.position[1] - other.position[1]
            dist = dx * dx + dy * dy
            if best is None or dist < best[0]:
                best = (dist, dx, dy, other_id)
        if best is None or best[0] > 25:  # beyond 5 tiles: no shove
            return (0, 0), 0
        _, dx, dy, attacker_id = best
        return ((dx > 0) - (dx < 0), (dy > 0) - (dy < 0)), attacker_id

    def fighter_offset(
        self, fighter, now_ms: int, *, tile_size: int = 24,
        reduced_motion: bool = False, intensity: int = 100,
    ) -> tuple[tuple[int, int], float]:
        """(pixel offset, hit-flash 0..1) for one fighter this frame.

        The offset combines the tile slide, idle bob, and
        lunge/recoil; reduced motion zeroes all three. The flash
        is scaled by the effects ``intensity`` (0/50/100), and
        reduced motion overrides the intensity to 0, so no flash
        either (the floating number still marks the hit). Same in
        both renderers: the caller applies it for sprites/shapes.
        """
        phase = (
            fighter.position[0] * 31
            + fighter.position[1] * 17
            + sum(ord(char) for char in getattr(fighter, "key", "") or fighter.name)
        )
        offset = bob_offset(now_ms, phase, reduced_motion=reduced_motion)
        slide = self.slide_offset(
            fighter, now_ms, tile_size=tile_size,
            reduced_motion=reduced_motion,
        )
        # The hop lifts the fighter off its ground shadow (which
        # follows the slide alone) and settles it on arrival.
        hop = self.slide_hop(fighter, now_ms, reduced_motion=reduced_motion)
        offset = (offset[0] + slide[0], offset[1] + slide[1] - hop)
        flash = 0.0
        for effect in self._effects:
            if effect.kind != "hit":
                continue
            is_victim = effect.target_id == id(fighter)
            is_attacker = effect.attacker_id == id(fighter)
            if not (is_victim or is_attacker):
                continue
            fraction = effect.fraction(now_ms)
            if is_victim:
                flash = max(flash, 1.0 - fraction)
            if not reduced_motion and effect.direction != (0, 0):
                # Attacker lunges toward the victim; the victim
                # recoils away. Both ease back and never move a
                # fighter between tiles or delay the next input.
                # Direction points attacker -> victim: the lunge
                # and the recoil travel the same way.
                shove = round(3 * math.sin(math.pi * min(1.0, fraction * 1.6)))
                offset = (
                    offset[0] + effect.direction[0] * shove,
                    offset[1] + effect.direction[1] * shove,
                )
        return offset, scale_flash(
            flash, intensity, reduced_motion=reduced_motion
        )

    def floaters(
        self, now_ms: int, *, reduced_motion: bool = False,
        include_crit: bool = True,
    ):
        """Active floating numbers: (position, text, heal, rise_px, alpha).

        Crit floaters are included by default (classic tuple, so
        existing callers/tests are unchanged); the renderer passes
        ``include_crit=False`` and draws :meth:`crit_floaters`
        instead, so a crit number is never drawn twice.
        """
        result = []
        for effect in self._effects:
            if effect.kind != "floater" or effect.xp:
                continue
            if effect.crit and not include_crit:
                continue
            rise, alpha = floater_rise_alpha(
                effect.start_ms,
                now_ms,
                effect.duration_ms,
                reduced_motion=reduced_motion,
            )
            if alpha <= 0:
                continue
            result.append(
                (effect.position, effect.text, effect.heal, rise, alpha)
            )
        return cap_floaters(result)

    def xp_floaters(self, now_ms: int, *, reduced_motion: bool = False):
        """Active ``+N XP`` floaters, same tuple shape as ``floaters``.

        Suppressed entirely under reduced motion — the log line
        carries the award there instead of a rising number.
        """
        if reduced_motion:
            return []
        result = []
        for effect in self._effects:
            if effect.kind != "floater" or not effect.xp:
                continue
            rise, alpha = floater_rise_alpha(
                effect.start_ms, now_ms, effect.duration_ms
            )
            if alpha <= 0:
                continue
            result.append(
                (effect.position, effect.text, effect.heal, rise, alpha)
            )
        return cap_floaters(result)

    def crit_floaters(
        self, now_ms: int, *, intensity: int = 100,
        reduced_motion: bool = False,
    ) -> list[tuple[tuple[int, int], str, int, int, CritPopState]]:
        """Active crit pops: (position, text, rise_px, alpha, state).

        Same rise/fade/cap as :meth:`floaters`; ``state`` carries
        the pop scale/starburst/ring/sparks (core/crit_pop.py).
        At intensity 0 the state is inactive/classic and the
        renderer delegates to the plain floater.
        """
        result = []
        for effect in self._effects:
            if effect.kind != "floater" or not effect.crit:
                continue
            rise, alpha = floater_rise_alpha(
                effect.start_ms,
                now_ms,
                effect.duration_ms,
                reduced_motion=reduced_motion,
            )
            if alpha <= 0:
                continue
            result.append((
                effect.position, effect.text, rise, alpha,
                resolve_crit_pop(
                    effect.text, effect.start_ms, now_ms,
                    effect.duration_ms, intensity=intensity,
                    reduced_motion=reduced_motion,
                ),
            ))
        return cap_floaters(result)

    def ghosts(self, now_ms: int, *, reduced_motion: bool = False):
        """Active death ghosts: (position, name, is_hero, rise_px, alpha)."""
        result = []
        for effect in self._effects:
            if effect.kind != "death":
                continue
            fraction = effect.fraction(now_ms)
            rise = 0 if reduced_motion else round(10 * _ease_out(fraction))
            result.append(
                (
                    effect.position,
                    effect.name,
                    effect.is_hero,
                    rise,
                    round(200 * (1.0 - fraction)),
                )
            )
        return result

    def damage_indicators(
        self,
        now_ms: int,
        *,
        board_size_px: tuple[int, int],
        tile_size: int = 24,
        intensity: int = 100,
        reduced_motion: bool = False,
    ) -> tuple[IndicatorState, ...]:
        """Active edge chevrons pointing at noted attackers.

        ``intensity`` is the raw 0/50/100 preference (not the
        reduced-motion-overridden effective value): the chevron
        is information, so intensity scales it with a floor and
        reduced motion makes it steady/short instead of hiding
        it (see ``core/damage_direction.py``). Empty when no
        enemy hit was noted — trap/poison damage never points.
        """
        result = []
        for effect in self._effects:
            if (
                effect.kind != "damage_direction"
                or effect.attacker_position is None
            ):
                continue
            state = resolve_indicator(
                effect.position,
                effect.attacker_position,
                effect.start_ms,
                now_ms,
                board_size_px=board_size_px,
                tile_size=tile_size,
                damage=effect.amount,
                intensity=intensity,
                reduced_motion=reduced_motion,
            )
            if state is not None:
                result.append(state)
        return tuple(result)

    def damage_arcs(
        self,
        now_ms: int,
        *,
        board_size_px: tuple[int, int],
        intensity: int = 100,
        reduced_motion: bool = False,
    ) -> tuple[DamageArcState, ...]:
        """Active board-edge arcs for noted attackers.

        Same noted hits as :meth:`damage_indicators` (exact
        attribution, capped, same-sector merged), resolved as
        the wide peripheral arc instead of the precise chevron
        (see ``core/screen_effects.py``). Raw intensity with an
        information floor; reduced motion steady/short.
        """
        result = []
        for effect in self._effects:
            if (
                effect.kind != "damage_direction"
                or effect.attacker_position is None
            ):
                continue
            state = resolve_damage_arc(
                effect.position,
                effect.attacker_position,
                effect.start_ms,
                now_ms,
                board_size_px=board_size_px,
                damage=effect.amount,
                intensity=intensity,
                reduced_motion=reduced_motion,
            )
            if state is not None:
                result.append(state)
        return tuple(result)

    def chromatic_flash(
        self,
        now_ms: int,
        *,
        enabled: bool = True,
        intensity: int = 100,
        reduced_motion: bool = False,
    ) -> ChromaticState | None:
        """Strongest live channel-split ghost, or ``None``.

        Pure juice: the F8 option, effective intensity 0, or
        reduced motion each remove it entirely (the resolver
        gates all three); the arc/chevron/shake still mark
        the hit.
        """
        best: ChromaticState | None = None
        for effect in self._effects:
            if effect.kind != "screen_hit":
                continue
            state = resolve_chromatic(
                now_ms - effect.start_ms,
                damage=effect.amount,
                enabled=enabled,
                intensity=intensity,
                reduced_motion=reduced_motion,
            )
            if state is not None and (
                best is None or state.alpha > best.alpha
            ):
                best = state
        return best

    def heal_glow(
        self,
        now_ms: int,
        *,
        intensity: int = 100,
        reduced_motion: bool = False,
        tile_size: int = 24,
    ) -> HealGlowState | None:
        """Strongest live heal glow, or ``None`` (see core module)."""
        best: HealGlowState | None = None
        for effect in self._effects:
            if effect.kind != "screen_heal":
                continue
            state = resolve_heal_glow(
                now_ms - effect.start_ms,
                amount=effect.amount,
                intensity=intensity,
                reduced_motion=reduced_motion,
                tile_size=tile_size,
            )
            if state is not None and (
                best is None or state.ring_alpha > best.ring_alpha
            ):
                best = state
        return best

    def dissolves(
        self,
        now_ms: int,
        *,
        intensity: int = 100,
        reduced_motion: bool = False,
        visible=None,
    ) -> tuple[DissolveState, ...]:
        """Active death dissolves (see ``core/death_dissolve.py``).

        Same deaths :meth:`ghosts` reports, resolved richer:
        block breakup, shrink/rise, chunk particles and biome
        motes (elite/boss ring included) scaled by the raw
        effects ``intensity``; reduced motion is a short plain
        fade with a few static motes. Unseen deaths never appear
        (the observer only records visible transitions), and when
        ``visible`` (the current visible-tile set) is given, a
        dissolve whose tile has left view drops out too.
        """
        result = []
        for effect in self._effects:
            if effect.kind != "death":
                continue
            if visible is not None and effect.position not in visible:
                continue
            state = resolve_dissolve(
                effect.position,
                effect.name,
                effect.fighter_key,
                effect.is_hero,
                effect.color,
                effect.start_ms,
                now_ms,
                intensity=intensity,
                reduced_motion=reduced_motion,
                biome_key=effect.biome_key,
                is_elite=effect.is_elite,
                is_boss=effect.is_boss,
            )
            if state is not None:
                result.append(state)
        return tuple(result)

    def particles(self, now_ms: int, *, reduced_motion: bool = False):
        """Active burst particles.

        Each is ``(position, dx_px, dy_px, radius_px, alpha, kind)``
        where kind is ``"death"`` / ``"shrine"`` / ``"descend"`` /
        ``"pickup"`` (a small rising sparkle, issue #43).
        Directions are a deterministic golden-angle fan (no RNG, so
        a frame renders identically every time), easing outward and
        drifting up as they fade. Reduced motion disables bursts
        entirely; bursts never delay input and are drawn under the
        telegraph/marker layer by the caller.
        """
        if reduced_motion:
            return []
        result = []
        for effect in self._effects:
            if effect.kind != "burst":
                continue
            fraction = effect.fraction(now_ms)
            if fraction >= 1.0:
                continue
            count = {"descend": 14, "pickup": 8}.get(effect.name, 10)
            spread = {"descend": 13.0, "pickup": 8.0}.get(effect.name, 10.0)
            rise = 11.0 if effect.name == "pickup" else 6.0
            for index in range(count):
                angle = index * 2.399963 + (index % 3) * 0.35
                distance = spread * _ease_out(fraction) * (0.55 + 0.15 * (index % 4))
                result.append(
                    (
                        effect.position,
                        round(math.cos(angle) * distance),
                        round(math.sin(angle) * distance - rise * fraction),
                        2 if index % 3 else 3,
                        round(230 * (1.0 - fraction)),
                        effect.name,
                    )
                )
        return result


    def trails(
        self,
        now_ms: int,
        *,
        intensity: int = 100,
        reduced_motion: bool = False,
    ) -> tuple[TrailGhost, ...]:
        """Active movement glow trails + dash afterimages.

        Resolved from the same observed glides that move the
        sprites (``core/glow_trails.py``), oldest ghost first so
        the caller paints faint-under-bright. ``intensity`` is
        the raw 0/50/100 preference; reduced motion or intensity
        0 means no ghosts at all (pure juice, no information
        lost). Only currently visible living fighters trail, so
        a tail can never reveal unseen movement, and a fighter
        that stepped again trails only its latest glide.
        """
        if reduced_motion:
            return ()
        result: list[TrailGhost] = []
        for fighter_id, slide in self._slides.items():
            seen = self._seen.get(fighter_id)
            if seen is None or not seen.visible or not seen.alive:
                continue
            if seen.position != slide.to_position:
                continue
            result.extend(
                resolve_trail(
                    slide.from_position,
                    slide.to_position,
                    slide.start_ms,
                    now_ms,
                    glide_duration_ms=slide.duration_ms,
                    is_hero=slide.is_hero,
                    key=slide.key,
                    name=slide.name,
                    color=slide.color,
                    is_elite=slide.is_elite,
                    is_boss=slide.is_boss,
                    dash=slide.dash,
                    intensity=intensity,
                    reduced_motion=reduced_motion,
                )
            )
        # Deterministic paint order across fighters: oldest
        # (faintest) ghosts under newer, brighter ones.
        result.sort(key=lambda ghost: (-ghost.index, ghost.name, ghost.key))
        return tuple(result)

    def _track_footprints(
        self, fighter, is_hero, previous, current, visible, now_ms,
        *, biome_key,
    ):
        """Record a print for one visible step (core/footprints.py).

        Mirrors the slide's visibility rules exactly: the fighter
        must be living and visible before *and* after the step,
        so unseen movement, first sightings, deaths, and
        teleports leave no print. Runs before ``_track_slide``
        consumes a noted dash, so a real dash scuffs while a fast
        double-step merely prints both tiles.
        """
        if (
            previous is None
            or not visible
            or not previous.visible
            or not previous.alive
            or not current.alive
            or previous.position == current.position
        ):
            return
        dash = any(
            noted_id == id(fighter) and destination == current.position
            for noted_id, _origin, destination in self._pending_dashes
        )
        self._footprints.note_step(
            id(fighter),
            previous.position,
            current.position,
            now_ms,
            is_hero=is_hero,
            key=getattr(fighter, "key", ""),
            name=fighter.name,
            color=tuple(getattr(fighter, "color", (255, 255, 255))),
            is_elite=bool(getattr(fighter, "is_elite", False)),
            is_boss=bool(getattr(fighter, "is_boss", False)),
            biome_key=biome_key,
            dash=dash,
        )

    def footprints(
        self,
        now_ms: int,
        *,
        visible,
        intensity: int = 100,
        reduced_motion: bool = False,
    ) -> tuple[ResolvedPrint, ...]:
        """Live footprint/scuff prints on visible tiles, oldest first.

        ``visible`` is the current FOV set: prints on tiles no
        longer watched are withheld, never drawn from explored
        memory, so a trail cannot report an enemy's passage
        through an unwatched room. Raw ``intensity`` like the
        glow trails (0 removes prints, 50 keeps the newest half
        fainter); reduced motion keeps a shorter trail with a
        stepped fade. Pure presentation: nothing saved, no RNG.
        """
        return self._footprints.resolve(
            now_ms,
            visible=visible,
            intensity=intensity,
            reduced_motion=reduced_motion,
        )

    def hero_cloak(
        self,
        fighter,
        now_ms: int,
        *,
        tile_size: int = 24,
        intensity: int = 100,
        reduced_motion: bool = False,
    ) -> tuple[CloakSegment, ...]:
        """Advance + resolve the hero's cloak ribbon for one frame.

        The shoulder pin rides the same drawn position as the
        sprite (glide + bob + lunge via :meth:`fighter_offset`),
        so the cloth lags movement and streams on a dash without
        the game layer noting anything new; the dash flutter keys
        off the explicitly noted dash slide, never a guessed
        double-step. Call once per rendered frame (a repeat call
        at the same ``now_ms`` holds the cloth still). Reduced
        motion dampens to a near-static drape; raw intensity 0
        removes the ribbon. A dead hero wears no cloak.
        """
        if not fighter.is_alive:
            self._cloak.reset()
            self._cloak_hero_id = None
            return ()
        if self._cloak_hero_id != id(fighter):
            self._cloak.reset()
            self._cloak_hero_id = id(fighter)
        offset, _flash = self.fighter_offset(
            fighter, now_ms, tile_size=tile_size,
            reduced_motion=reduced_motion, intensity=intensity,
        )
        anchor = (
            fighter.position[0] * tile_size
            + tile_size / 2
            + offset[0]
            - 3 * tile_size / 24,  # over the left shoulder
            fighter.position[1] * tile_size
            + tile_size / 2
            + offset[1]
            - 3 * tile_size / 24,  # shoulders, under the hood arc
        )
        dash = False
        dash_direction = None
        slide = self._slides.get(id(fighter))
        if (
            slide is not None
            and slide.dash
            and slide.to_position == fighter.position
            # Flutter through the glide and a short settle after.
            and now_ms - slide.start_ms < slide.duration_ms + 180
        ):
            dash = True
            dash_direction = (
                slide.to_position[0] - slide.from_position[0],
                slide.to_position[1] - slide.from_position[1],
            )
        return self._cloak.step(
            anchor,
            now_ms,
            tile_size=tile_size,
            dash=dash,
            dash_direction=dash_direction,
            reduced_motion=reduced_motion,
            intensity=intensity,
        )
