"""Enemy death-dissolve math (presentation only).

A defeated fighter used to leave only a fading ghost ellipse.
Now the silhouette breaks into deterministic blocks that vanish
bottom-first while chunk particles drift up and out — a
dissolve, not a pop. Everything here is pure/headless: cell
thresholds and particle paths are integer hashes of the
fighter's key/name/tile, never an RNG stream, so a frame
renders identically in tests and in play and no gameplay
randomness (layout, spawns, combat) can ever shift.

Accessibility contract:

* Reduced motion: no rise, no shrink, no particles, and a
  shorter plain fade — the death still registers (with the
  floating number and log), nothing travels.
* Effects intensity scales the particle count (pure juice:
  0 means no chunks); the fading silhouette itself always
  plays, like the ghost it replaces.
* Meaning is never color alone: the species glyph rides the
  dissolving silhouette and the log/floater name the kill; the
  renderer derives chunk color from the palette fighter color.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity
from aetherfall.core.sprite_animation import death_particle_profile

# Slightly longer than the old 650ms ghost so the block breakup
# has time to read; still well under a second.
DISSOLVE_MS = 750
REDUCED_DISSOLVE_MS = 350
# Silhouette block grid: 8x8 cells over the tile (3px at 24px).
DISSOLVE_COLS = 8
DISSOLVE_ROWS = 8
# Chunk particles at full intensity (half at 50, none at 0).
MAX_DISSOLVE_PARTICLES = 16
# How far the silhouette rises/shrinks over the dissolve.
RISE_PX = 8
MIN_SCALE = 0.72


@dataclass(frozen=True)
class DissolveState:
    """One fighter's dissolve resolved for one frame."""

    position: tuple[int, int]
    name: str
    key: str
    is_hero: bool
    color: tuple[int, int, int]  # data-file color; palette maps it
    progress: float  # 0 at death, 1 when gone
    alpha: int  # silhouette alpha 0..255
    scale: float  # silhouette scale, 1 -> MIN_SCALE
    rise_px: int
    seed: int  # stable per-fighter hash for cells/particles
    # (dx_px, dy_px, size_px, alpha) chunks relative to tile center.
    particles: tuple[tuple[int, int, int, int], ...] = ()
    # Per-species chunk shape/motion (core/sprite_animation.py):
    # slime drops fall, imp embers rise, wraith snow flutters...
    particle_shape: str = "square"
    particle_motion: str = "rise"


def dissolve_seed(
    key: str, name: str, position: tuple[int, int]
) -> int:
    """Stable hash of who died where (never ``id()``/RNG).

    Same fighter on the same tile always dissolves the same
    way; a different species or tile breaks up differently.
    """
    value = 0x811C9DC5
    for char in f"{key}|{name}|{position[0]},{position[1]}":
        value = ((value ^ ord(char)) * 0x01000193) & 0xFFFFFFFF
    return value


def _hash01(seed: int, index: int) -> float:
    """Deterministic 0..1 hash of (seed, index)."""
    value = (seed ^ (index * 0x9E3779B1)) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 0x85EBCA6B) & 0xFFFFFFFF
    value = (value ^ (value >> 16)) & 0xFFFFFFFF
    return value / 0xFFFFFFFF


def dissolve_duration_ms(*, reduced_motion: bool = False) -> int:
    """Dissolve lifetime; reduced motion is a short plain fade."""
    return REDUCED_DISSOLVE_MS if reduced_motion else DISSOLVE_MS


def dissolve_progress(
    start_ms: int, now_ms: int, *, reduced_motion: bool = False
) -> float | None:
    """0..1 progress, or ``None`` before/after the dissolve."""
    duration = dissolve_duration_ms(reduced_motion=reduced_motion)
    elapsed = now_ms - start_ms
    if elapsed < 0 or elapsed >= duration:
        return None
    return elapsed / duration


def dissolve_alpha(progress: float) -> int:
    """Silhouette alpha: near-solid early, melting away late.

    Holds most of its presence while blocks start breaking up,
    then fades with the remaining cells so the last specks do
    not pop out of existence.
    """
    progress = max(0.0, min(1.0, progress))
    return round(215 * (1.0 - progress) ** 1.35)


def dissolve_scale(progress: float, *, reduced_motion: bool = False) -> float:
    """Silhouette scale 1 -> MIN_SCALE; reduced motion stays 1."""
    if reduced_motion:
        return 1.0
    progress = max(0.0, min(1.0, progress))
    eased = 1.0 - (1.0 - progress) ** 2
    return 1.0 - (1.0 - MIN_SCALE) * eased


def dissolve_rise_px(progress: float, *, reduced_motion: bool = False) -> int:
    """Upward drift in px; reduced motion never rises."""
    if reduced_motion:
        return 0
    progress = max(0.0, min(1.0, progress))
    return round(RISE_PX * (1.0 - (1.0 - progress) ** 2))


def cell_threshold(seed: int, col: int, row: int) -> float:
    """Progress at which silhouette cell (col, row) vanishes.

    Hash-scattered so the breakup looks organic, biased so
    lower rows go first (the fighter crumbles from the feet
    up, chunks drifting up from where cells vanished). Every
    threshold is in (0, 1): at progress 0 the silhouette is
    whole, by progress 1 every cell is gone.
    """
    scatter = _hash01(seed, row * DISSOLVE_COLS + col)
    row_bias = 0.35 * (1.0 - row / max(1, DISSOLVE_ROWS - 1))
    return 0.08 + 0.84 * (0.65 * scatter + row_bias)


def cell_visible(
    seed: int, col: int, row: int, progress: float,
    *, reduced_motion: bool = False,
) -> bool:
    """True while cell (col, row) is still part of the silhouette.

    Reduced motion keeps every cell (a plain fade, no breakup).
    """
    if reduced_motion:
        return True
    return progress < cell_threshold(seed, col, row)


def particle_count(
    intensity: object = 100, *, key: str = "", is_hero: bool = False
) -> int:
    """Chunk count for an intensity, scaled per species.

    Generic species: 0/50/100 -> 0/8/16. Bulky/boss profiles
    shed more chunks, slight ones fewer (see
    ``core/sprite_animation.DEATH_PROFILES``).
    """
    profile = death_particle_profile(key, is_hero=is_hero)
    return round(
        MAX_DISSOLVE_PARTICLES
        * normalize_effects_intensity(intensity)
        / 100
        * profile.count_scale
    )


def dissolve_particles(
    seed: int,
    progress: float,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
    key: str = "",
    is_hero: bool = False,
) -> tuple[tuple[int, int, int, int], ...]:
    """Chunk particles ``(dx, dy, size, alpha)`` from tile center.

    Each chunk is born staggered over the first half of the
    dissolve (as its part of the silhouette breaks), drifts
    outward on a hashed heading, and fades. Motion is per
    species (``core/sprite_animation``): embers/diamonds rise,
    slime drops and golem rubble fall under gravity, cultist/
    warden motes spiral, bat/wraith scraps flutter sideways,
    goblin/viper bits scatter wide. Pure functions of
    (seed, index, progress): no RNG stream, same frame every
    time. Reduced motion and intensity 0 mean no chunks at all.
    """
    if reduced_motion:
        return ()
    profile = death_particle_profile(key, is_hero=is_hero)
    count = particle_count(intensity, key=key, is_hero=is_hero)
    if count <= 0 or progress <= 0.0 or progress >= 1.0:
        return ()
    particles = []
    for index in range(count):
        birth = 0.45 * _hash01(seed, 1000 + index)
        if progress <= birth:
            continue
        local = min(1.0, (progress - birth) / (1.0 - birth))
        angle = _hash01(seed, 2000 + index) * 2.0 * math.pi
        speed = 6.0 + 9.0 * _hash01(seed, 3000 + index)
        if profile.motion == "scatter":
            speed *= 1.45
        elif profile.motion == "spiral":
            angle += 2.2 * local
        eased = 1.0 - (1.0 - local) ** 2
        dx = round(math.cos(angle) * speed * eased)
        dy = round(
            math.sin(angle) * speed * 0.6 * eased - 13.0 * local
        )
        if profile.motion == "fall":
            # Gravity wins: chunks arc out, then drop below centre.
            dy = round(
                math.sin(angle) * speed * 0.35 * eased
                - 6.0 * local
                + 17.0 * local * local
            )
        elif profile.motion == "flutter":
            dx += round(4.0 * math.sin(local * 9.0 + index * 1.7))
            dy = round(dy * 0.55 + 4.0 * local)
        elif profile.motion == "rise":
            dy -= round(6.0 * local)
        size = (
            2
            + int(_hash01(seed, 4000 + index) * 3)
            + profile.size_bonus
        )  # 2..4px + species bulk
        alpha = round(230 * (1.0 - local) ** 1.2)
        if alpha > 0:
            particles.append((dx, dy, size, alpha))
    return tuple(particles)


def resolve_dissolve(
    position: tuple[int, int],
    name: str,
    key: str,
    is_hero: bool,
    color: tuple[int, int, int],
    start_ms: int,
    now_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> DissolveState | None:
    """Full dissolve state for one death this frame, or ``None``."""
    progress = dissolve_progress(
        start_ms, now_ms, reduced_motion=reduced_motion
    )
    if progress is None:
        return None
    seed = dissolve_seed(key, name, position)
    return DissolveState(
        position=position,
        name=name,
        key=key,
        is_hero=is_hero,
        color=color,
        progress=progress,
        alpha=dissolve_alpha(progress),
        scale=dissolve_scale(progress, reduced_motion=reduced_motion),
        rise_px=dissolve_rise_px(progress, reduced_motion=reduced_motion),
        seed=seed,
        particles=dissolve_particles(
            seed,
            progress,
            intensity=intensity,
            reduced_motion=reduced_motion,
            key=key,
            is_hero=is_hero,
        ),
        particle_shape=death_particle_profile(
            key, is_hero=is_hero
        ).shape,
        particle_motion=death_particle_profile(
            key, is_hero=is_hero
        ).motion,
    )
