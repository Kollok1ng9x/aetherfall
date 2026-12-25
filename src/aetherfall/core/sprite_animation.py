"""Sprite animation pass 2 math (presentation only).

Walk cycles, attack arcs, boss introductions, and per-species
death-particle profiles. Everything here is pure/headless: the
caller (``core/visuals.VisualEffects``) supplies timestamps and
positions, profiles are keyed by the data-file enemy key, and no
RNG stream is ever consumed — a frame renders identically in
tests and in play, and layout/spawns/combat/saves cannot shift.

Accessibility contract (shared with the other animation modules):

* Reduced motion stills walk poses and attack arcs outright
  (the hit flash + floating number still mark the hit), and the
  boss intro becomes a short steady name plate with no expanding
  ring, rays, or particles.
* Effects intensity 0 removes attack arcs and intro/death
  particles (pure juice); 50 halves their alpha/count. The boss
  name plate and ring always show, like the spawn reveal cue.
* Meaning is never color alone: gaits, arc shapes, intro ray
  shapes, and death-particle shapes differ per species, and the
  renderer derives colors from the palette fighter color so the
  colorblind remap carries through. Unknown/modded keys fall
  back to the generic stride/slash/square profile.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

# --- walk cycles -----------------------------------------------------------
# A glide is ~120ms per tile (core/glide.py); four pose frames over
# that window read as two steps. The pose never moves the logical
# tile — feet/wing marks and a 1px lean ride the existing slide.
WALK_FRAMES = 4

# key -> gait. Hero is keyed "" in data terms; callers pass is_hero.
GAITS = {
    "cave_bat": "flutter",
    "goblin_skirmisher": "stride",
    "slime": "ooze",
    "skeleton_archer": "stride",
    "cultist": "glide",
    "ember_imp": "flutter",
    "frost_wraith": "glide",
    "obsidian_golem": "stomp",
    "venom_viper": "slither",
    "aether_warden": "stomp",
    "pyre_tyrant": "stomp",
    "murk_splitter": "ooze",
    "bulwark_knight": "stomp",
    "rift_caller": "glide",
    "null_sovereign": "glide",

}


@dataclass(frozen=True)
class WalkPose:
    """One fighter's walk pose for one frame of its glide."""

    gait: str
    frame: int  # 0..WALK_FRAMES-1
    progress: float  # glide progress 0..1
    direction: tuple[int, int]  # sign vector of travel
    lean_px: tuple[int, int]  # body lean into the step
    body_y_px: int  # extra vertical bob/dip (down positive)
    scale_x: float  # squash/stretch, 1 at rest
    scale_y: float
    foot_left: tuple[int, int]  # foot marks rel. tile centre (px)
    foot_right: tuple[int, int]
    wing_px: int  # wing-flap lift for flutter gaits, else 0
    sway_px: int  # lateral sway for slither/glide gaits, else 0


def gait_for(key: str, *, is_hero: bool = False) -> str:
    """Walk gait for a species key (hero/unknown = ``"stride"``)."""
    if is_hero:
        return "stride"
    return GAITS.get(key, "stride")


def walk_pose(
    key: str,
    progress: float,
    direction: tuple[int, int],
    *,
    is_hero: bool = False,
    reduced_motion: bool = False,
) -> WalkPose | None:
    """Walk pose at glide ``progress``, or ``None`` at rest.

    ``None`` outside the glide window (progress <= 0 or >= 1),
    for a zero direction, and always under reduced motion — the
    fighter simply slides (or, reduced, stands) as before.
    Feet alternate along the travel direction, offset to either
    side; flutter gaits flap instead of stepping, ooze squashes,
    slither sways side to side, stomp dips heavily, and glide
    gaits hover with a slow sway and no foot marks.
    """
    if reduced_motion or direction == (0, 0):
        return None
    if progress <= 0.0 or progress >= 1.0:
        return None
    gait = gait_for(key, is_hero=is_hero)
    frame = min(WALK_FRAMES - 1, int(progress * WALK_FRAMES))
    dx, dy = direction
    # Two steps per tile: phase runs two full alternations.
    phase = math.sin(progress * 4.0 * math.pi)
    step = round(4 * phase)  # foot reach along travel, px
    lean = (dx if abs(phase) > 0.3 else 0, dy if abs(phase) > 0.3 else 0)
    # Feet sit side by side under the sprite and alternate
    # forward/back along the travel direction.
    foot_left = (-4 + dx * step, 9 + dy * step)
    foot_right = (4 - dx * step, 9 - dy * step)
    body_y = -abs(round(2 * phase))  # rise on each step
    scale_x = scale_y = 1.0
    wing = 0
    sway = 0
    if gait == "flutter":
        wing = round(5 * abs(phase))
        body_y = -2 - wing // 2
        foot_left = foot_right = (0, 0)
    elif gait == "ooze":
        squash = 0.16 * phase
        scale_x = 1.0 + squash
        scale_y = 1.0 - squash
        body_y = round(2 * phase)
        foot_left = (-6, 10)
        foot_right = (6, 10)
    elif gait == "slither":
        sway = round(3 * phase)
        body_y = 0
        foot_left = foot_right = (0, 0)
    elif gait == "glide":
        sway = round(2 * math.sin(progress * 2.0 * math.pi))
        body_y = -2 + round(math.sin(progress * 2.0 * math.pi))
        foot_left = foot_right = (0, 0)
    elif gait == "stomp":
        body_y = 2 if frame in (1, 3) else -1  # heavy plant, then lift
        foot_left = (-5 + dx * step, 10 + dy * step)
        foot_right = (5 - dx * step, 10 - dy * step)
    return WalkPose(
        gait=gait,
        frame=frame,
        progress=progress,
        direction=direction,
        lean_px=lean,
        body_y_px=body_y,
        scale_x=scale_x,
        scale_y=scale_y,
        foot_left=foot_left,
        foot_right=foot_right,
        wing_px=wing,
        sway_px=sway,
    )


# --- attack arcs -----------------------------------------------------------
ATTACK_ARC_MS = 280
MAX_ATTACK_ARCS = 6
MAX_ARC_PARTICLES = 8

# key -> arc shape. Ranged attacks (distance > 1) draw as a streak
# in the same shape language; see resolve_attack_arc.
ARC_SHAPES = {
    "cave_bat": "wing",
    "goblin_skirmisher": "dagger",
    "slime": "splat",
    "skeleton_archer": "arrow",
    "cultist": "sigil",
    "ember_imp": "ember",
    "frost_wraith": "frost",
    "obsidian_golem": "slam",
    "venom_viper": "fang",
    "aether_warden": "boss_arc",
    "pyre_tyrant": "boss_arc",
    "murk_splitter": "splat",
    "bulwark_knight": "slam",
    "rift_caller": "sigil",
    "null_sovereign": "boss_arc",

}


@dataclass(frozen=True)
class AttackArcState:
    """One attack arc/streak resolved for one frame."""

    attacker_position: tuple[int, int]
    victim_position: tuple[int, int]
    name: str
    key: str
    is_hero: bool
    color: tuple[int, int, int]  # data-file color; palette maps it
    shape: str
    ranged: bool
    progress: float
    alpha: int
    # Melee arc geometry (degrees, screen coords: 0 = east,
    # positive clockwise because y grows downward).
    center_angle_deg: float
    sweep_deg: float  # total sweep; drawn portion = sweep*progress
    radius_fraction: float  # of tile size, around the attacker
    # (dx_px, dy_px, size_px, alpha) sparks rel. victim tile centre.
    particles: tuple[tuple[int, int, int, int], ...] = ()


def arc_shape_for(key: str, *, is_hero: bool = False) -> str:
    """Arc shape for a species key (hero/unknown = ``"slash"``)."""
    if is_hero:
        return "slash"
    return ARC_SHAPES.get(key, "slash")


def _hash01(seed: int, index: int) -> float:
    value = (seed ^ (index * 0x9E3779B1)) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 0x85EBCA6B) & 0xFFFFFFFF
    value = (value ^ (value >> 16)) & 0xFFFFFFFF
    return value / 0xFFFFFFFF


def _seed(*parts: object) -> int:
    value = 0x811C9DC5
    for char in "|".join(str(part) for part in parts):
        value = ((value ^ ord(char)) * 0x01000193) & 0xFFFFFFFF
    return value


def resolve_attack_arc(
    attacker_position: tuple[int, int],
    victim_position: tuple[int, int],
    name: str,
    key: str,
    is_hero: bool,
    color: tuple[int, int, int],
    start_ms: int,
    now_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> AttackArcState | None:
    """Attack arc for one noted attack, or ``None``.

    ``None`` outside the window, under reduced motion, at
    intensity 0, and when attacker and victim share a tile
    (nothing to swing at). Melee (adjacent) sweeps an arc around
    the attacker toward the victim; ranged draws a streak whose
    head travels attacker -> victim (``progress`` is the head).
    Boss arcs sweep wider and reach further. Sparks burst at the
    victim on impact (second half), count scaled by intensity.
    """
    if reduced_motion or attacker_position == victim_position:
        return None
    factor = normalize_effects_intensity(intensity)
    if factor == 0:
        return None
    elapsed = now_ms - start_ms
    if elapsed < 0 or elapsed >= ATTACK_ARC_MS:
        return None
    progress = elapsed / ATTACK_ARC_MS
    dx = victim_position[0] - attacker_position[0]
    dy = victim_position[1] - attacker_position[1]
    ranged = max(abs(dx), abs(dy)) > 1
    shape = arc_shape_for(key, is_hero=is_hero)
    boss = shape == "boss_arc"
    # Fade in fast, out over the back half.
    alpha = round(235 * math.sin(math.pi * min(1.0, progress * 1.15)) ** 0.8)
    alpha = round(alpha * factor / 100)
    particles = []
    if progress > 0.45:
        count = round(MAX_ARC_PARTICLES * factor / 100)
        seed = _seed("arc", key, name, attacker_position, victim_position)
        local = (progress - 0.45) / 0.55
        for index in range(count):
            angle = _hash01(seed, index) * 2.0 * math.pi
            reach = (4.0 + 8.0 * _hash01(seed, 100 + index)) * local
            spark_alpha = round(220 * (1.0 - local))
            if spark_alpha > 0:
                particles.append((
                    round(math.cos(angle) * reach),
                    round(math.sin(angle) * reach * 0.8 - 3.0 * local),
                    1 + int(_hash01(seed, 200 + index) * 2),
                    spark_alpha,
                ))
    return AttackArcState(
        attacker_position=attacker_position,
        victim_position=victim_position,
        name=name,
        key=key,
        is_hero=is_hero,
        color=color,
        shape=shape,
        ranged=ranged,
        progress=progress,
        alpha=alpha,
        center_angle_deg=math.degrees(math.atan2(dy, dx)),
        sweep_deg=170.0 if boss else 130.0,
        radius_fraction=0.95 if boss else 0.78,
        particles=tuple(particles),
    )


# --- boss intro ------------------------------------------------------------
BOSS_INTRO_MS = 950
REDUCED_BOSS_INTRO_MS = 400
MAX_INTRO_PARTICLES = 18


@dataclass(frozen=True)
class BossIntroState:
    """One boss's first-sight introduction for one frame."""

    position: tuple[int, int]
    name: str
    key: str
    color: tuple[int, int, int]
    shape: str  # diamond/flame/crown per boss | "star" generic
    progress: float
    plate_alpha: int  # name plate; steady-ish, fades at the end
    ring_radius_fraction: float  # of tile, expanding past the tile
    ring_alpha: int
    ray_count: int
    ray_alpha: int
    scale_pulse: float  # fighter scale multiplier, settles to 1
    reduced_motion: bool = False
    # (dx_px, dy_px, size_px, alpha) motes rel. tile centre.
    particles: tuple[tuple[int, int, int, int], ...] = ()


def boss_intro_shape(key: str) -> str:
    """Intro ray shape per boss (unknown bosses get a star)."""
    return {
        "aether_warden": "diamond",
        "pyre_tyrant": "flame",
        "null_sovereign": "crown",
    }.get(
        key, "star"
    )


def boss_intro_duration_ms(*, reduced_motion: bool = False) -> int:
    return REDUCED_BOSS_INTRO_MS if reduced_motion else BOSS_INTRO_MS


def resolve_boss_intro(
    position: tuple[int, int],
    name: str,
    key: str,
    color: tuple[int, int, int],
    start_ms: int,
    now_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> BossIntroState | None:
    """Boss intro state, or ``None`` outside its window.

    Full motion: a double ring expands well past the tile, rays
    flare and fade, motes burst outward, the fighter pulses
    slightly larger then settles, and the name plate holds then
    fades. Reduced motion: a short steady plate + static ring,
    no rays/particles/pulse. Intensity scales rays/particles
    only — plate and ring always announce the boss.
    """
    duration = boss_intro_duration_ms(reduced_motion=reduced_motion)
    elapsed = now_ms - start_ms
    if elapsed < 0 or elapsed >= duration:
        return None
    progress = elapsed / duration
    factor = normalize_effects_intensity(intensity)
    plate_alpha = round(255 * min(1.0, progress * 6.0) * (1.0 - max(0.0, progress - 0.75) * 4.0))
    if reduced_motion:
        return BossIntroState(
            position=position, name=name, key=key, color=color,
            shape=boss_intro_shape(key), progress=progress,
            plate_alpha=max(0, plate_alpha),
            ring_radius_fraction=0.62, ring_alpha=170,
            ray_count=0, ray_alpha=0, scale_pulse=1.0,
            reduced_motion=True,
        )
    eased = 1.0 - (1.0 - progress) ** 3
    particles = []
    count = round(MAX_INTRO_PARTICLES * factor / 100)
    seed = _seed("boss-intro", key, name, position)
    for index in range(count):
        angle = _hash01(seed, index) * 2.0 * math.pi
        reach = (8.0 + 26.0 * _hash01(seed, 100 + index)) * eased
        alpha = round(230 * (1.0 - progress) ** 1.2)
        if alpha > 0:
            particles.append((
                round(math.cos(angle) * reach),
                round(math.sin(angle) * reach * 0.75 - 8.0 * progress),
                1 + int(_hash01(seed, 200 + index) * 3),
                alpha,
            ))
    return BossIntroState(
        position=position, name=name, key=key, color=color,
        shape=boss_intro_shape(key), progress=progress,
        plate_alpha=max(0, plate_alpha),
        ring_radius_fraction=0.35 + 1.15 * eased,
        ring_alpha=round(240 * (1.0 - progress) ** 1.3),
        ray_count=12 if key == "pyre_tyrant" else 8,
        ray_alpha=round(200 * math.sin(math.pi * progress) * factor / 100),
        scale_pulse=1.0 + 0.14 * math.sin(math.pi * min(1.0, progress * 1.4)),
        particles=tuple(particles),
    )


# --- death particles per species -------------------------------------------
@dataclass(frozen=True)
class DeathParticleProfile:
    """How one species' death chunks look and move."""

    shape: str  # square|diamond|triangle|drop|shard|cross|ember|snow
    motion: str  # rise|fall|scatter|spiral|flutter
    count_scale: float = 1.0
    size_bonus: int = 0


DEATH_PROFILES = {
    "cave_bat": DeathParticleProfile("triangle", "flutter", 0.9),
    "goblin_skirmisher": DeathParticleProfile("square", "scatter"),
    "slime": DeathParticleProfile("drop", "fall", 1.25, 1),
    "skeleton_archer": DeathParticleProfile("shard", "fall"),
    "cultist": DeathParticleProfile("cross", "spiral"),
    "ember_imp": DeathParticleProfile("ember", "rise", 1.15),
    "frost_wraith": DeathParticleProfile("snow", "flutter", 1.1),
    "obsidian_golem": DeathParticleProfile("square", "fall", 1.3, 2),
    "venom_viper": DeathParticleProfile("diamond", "scatter", 0.9),
    "aether_warden": DeathParticleProfile("diamond", "spiral", 1.5, 1),
    "pyre_tyrant": DeathParticleProfile("ember", "rise", 1.5, 1),
    "murk_splitter": DeathParticleProfile("drop", "scatter", 1.2),
    "bulwark_knight": DeathParticleProfile("shard", "fall", 1.2, 1),
    "rift_caller": DeathParticleProfile("diamond", "spiral", 1.1),
    "null_sovereign": DeathParticleProfile("snow", "spiral", 1.5, 1),

}
_HERO_DEATH_PROFILE = DeathParticleProfile("diamond", "rise", 1.2)
_GENERIC_DEATH_PROFILE = DeathParticleProfile("square", "rise")


def death_particle_profile(
    key: str, *, is_hero: bool = False
) -> DeathParticleProfile:
    """Death-particle profile for a species (generic fallback)."""
    if is_hero:
        return _HERO_DEATH_PROFILE
    return DEATH_PROFILES.get(key, _GENERIC_DEATH_PROFILE)
