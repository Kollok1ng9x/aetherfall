"""Soft bloom halos around torches, items, and magic.

Pure and headless (no pygame import), like the rest of ``core/``.
Presentation only: a halo is a deterministic function of its
source tile/kind and the animation clock — no RNG stream is
consumed, nothing is saved, and gameplay/FOV/spawns can never
shift because a halo exists.

Bloom is the wide, faint outer falloff that sits *around* the
tighter 0.20.0 item/stair/shrine glow (``core.visuals.glow_pulse``
+ ``sprites.draw_glow``), and gives wall torches, grates, the
hero's carried light, and magic-bearing enemies (cultist, ember
imp, frost wraith, elites, bosses) the same soft spill. It is
deliberately not a post-process blur of the whole frame: sources
are named, capped, and resolved here, so the renderer only blits
pre-rendered radial sprites (``bloom_render.py``) — no full-screen
surface, no per-frame allocation in steady state.

Safety/readability rules, matching the other atmosphere layers:

* The caller passes candidate sources; a source whose tile is not
  currently visible resolves to nothing, so bloom can never mark
  unseen layout (explored memory never blooms).
* Alpha and radius are hard-capped per kind and overall
  (``MAX_BLOOM_ALPHA`` / ``MAX_BLOOM_RADIUS``), scaled by the
  effects-intensity setting (50% halves, 0% removes bloom) and
  gently by the brightness preference. Halos draw below
  entities/telegraphs/markers, so identity never depends on them.
* Reduced motion stills the pulse at its steady mean — the halo
  remains, the breathing goes (the glow/dust convention), and the
  resolved frame is identical at any timestamp.
* Source count is capped (``MAX_BLOOM_SOURCES``) by a fixed
  priority (boss > shrine/stairs > magic > torch > item), so a
  crowded floor degrades to the most important halos instead of
  costing unbounded blits. Ties break by tile, deterministically.
* The shapes fallback and high-contrast palette draw no bloom
  (the renderer guards on mode/palette), keeping those paths
  pixel-identical.

This module also owns the vignette falloff curve
(:func:`vignette_alpha`): a smoothstep feather that starts just
inside the torch radius, so the pool of light melts into the
dark instead of ending at a visible ring, capped so the corners
never crush explored memory to black.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.brightness import normalize_brightness
from aetherfall.core.effects import normalize_effects_intensity

Color = tuple[int, int, int]

# Hard caps so halos can never compete with entities, telegraphs,
# or markers drawn above them, and never cost unbounded blits.
MAX_BLOOM_ALPHA = 64
MAX_BLOOM_RADIUS = 2.6  # tiles
MAX_BLOOM_SOURCES = 28

# Per-kind (radius_tiles, peak_alpha, priority, pulse_period_ms).
# Radii are the wide outer falloff; the tight core glow already
# exists for items/stairs/shrines. Priorities only decide which
# halos survive the source cap on a crowded floor.
_PROFILES: dict[str, tuple[float, int, int, int]] = {
    "boss": (1.9, 64, 90, 2100),
    "shrine": (1.6, 58, 80, 2400),
    "stairs": (1.5, 52, 78, 2400),
    "magic": (1.35, 54, 70, 1800),
    "magic_item": (1.45, 56, 66, 2000),
    "hero": (2.4, 44, 64, 2600),
    "torch": (1.9, 64, 60, 1500),
    "grate": (1.25, 36, 50, 3200),
    "item": (1.15, 42, 40, 2000),
}

BLOOM_KINDS = tuple(_PROFILES)

# Brightness preference nudges bloom with the rest of the
# lighting: dimmer board, gentler halos; vivid, a little more
# spill. Kept narrow so the alpha cap stays the real bound.
_BRIGHTNESS_SCALE = {
    "dim": 0.82,
    "normal": 1.0,
    "bright": 1.08,
    "vivid": 1.16,
}

# Enemy keys whose sprites carry visible magic (sigils, ember
# pupils, frost) and so spill a halo; elites/bosses of any type
# qualify through their flags in the caller. Future data-file
# enemies simply get no halo until named here — presentation
# only, never a gameplay difference.
MAGIC_ENEMY_KEYS = frozenset({"cultist", "ember_imp", "frost_wraith"})

# Item kinds that read as magic rather than mundane gear.
MAGIC_ITEM_KINDS = frozenset({"potion", "scroll", "bomb", "smoke"})


@dataclass(frozen=True)
class BloomInput:
    """One candidate halo source from the caller.

    ``x``/``y`` are board tile coordinates of the light centre
    (fractional: a torch flame sits high on its wall tile, the
    hero glides between tiles). ``color`` is already palette-
    resolved by the caller. Unknown kinds resolve to nothing.
    """

    kind: str
    x: float
    y: float
    color: Color


@dataclass(frozen=True)
class BloomHalo:
    """One resolved halo for one frame.

    ``alpha`` is the peak (centre) additive strength, already
    intensity/brightness/pulse scaled and capped; the renderer
    bakes it into a cached radial sprite. ``radius`` is in tiles.
    """

    kind: str
    x: float
    y: float
    color: Color
    radius: float
    alpha: int


def bloom_strength(intensity: object = 100) -> float:
    """Halo strength 0..1 from the effects-intensity setting.

    0 removes bloom, 50 halves it; junk means the default (100),
    matching the settings file's corrupt-means-default rule.
    Reduced motion stills the pulse instead of dimming (see
    :func:`resolve_bloom`), so it is not a parameter here.
    """
    return normalize_effects_intensity(intensity) / 100.0


def _hash01(x: int, y: int, salt: int) -> float:
    """Deterministic 0..1 hash of a tile + salt (no RNG stream)."""
    value = (
        x * 374761393 + y * 668265263 + salt * 1442695041
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 0xFFFF) / 0xFFFF


def _pulse(
    kind: str, x: float, y: float, now_ms: int, *, reduced_motion: bool
) -> float:
    """Gentle breathing 0.78..1.0; steady mean if reduced.

    Per-source phase (tile hash + kind salt) keeps a room of
    torches/items out of lockstep; periods are slow enough that
    nothing strobes. Reduced motion returns the exact mean, so
    the resolved halo is timestamp-independent.
    """
    if reduced_motion:
        return 0.89
    period = _PROFILES[kind][3]
    phase = _hash01(int(x), int(y), 61 + len(kind) * 7)
    wave = math.sin(
        2.0 * math.pi * (now_ms / period) + phase * 2.0 * math.pi
    )
    return 0.89 + 0.11 * wave


def resolve_bloom(
    sources,
    visible,
    now_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
    brightness: object = "normal",
) -> tuple[BloomHalo, ...]:
    """All bloom halos for one frame, from visible sources only.

    ``sources`` is an iterable of :class:`BloomInput`; ``visible``
    is the currently-visible tile set. Intensity 0 resolves to no
    halos at all. At most ``MAX_BLOOM_SOURCES`` halos survive,
    highest priority first (ties by tile, then kind), returned in
    a stable draw order (row, column, kind) so the same frame
    always resolves identically.
    """
    strength = bloom_strength(intensity)
    if strength <= 0.0:
        return ()
    scale = strength * _BRIGHTNESS_SCALE[normalize_brightness(brightness)]
    candidates: list[tuple[int, BloomHalo]] = []
    for source in sources:
        profile = _PROFILES.get(source.kind)
        if profile is None:
            continue
        if (int(source.x), int(source.y)) not in visible:
            continue
        radius, peak, priority, _period = profile
        alpha = round(
            peak
            * scale
            * _pulse(
                source.kind, source.x, source.y, now_ms,
                reduced_motion=reduced_motion,
            )
        )
        if alpha <= 0:
            continue
        candidates.append((
            priority,
            BloomHalo(
                kind=source.kind,
                x=source.x,
                y=source.y,
                color=tuple(
                    max(0, min(255, int(channel)))
                    for channel in source.color
                ),  # type: ignore[arg-type]
                radius=min(MAX_BLOOM_RADIUS, radius),
                alpha=min(MAX_BLOOM_ALPHA, alpha),
            ),
        ))
    candidates.sort(
        key=lambda entry: (
            -entry[0], entry[1].y, entry[1].x, entry[1].kind,
        )
    )
    kept = [halo for _priority, halo in candidates[:MAX_BLOOM_SOURCES]]
    kept.sort(key=lambda halo: (halo.y, halo.x, halo.kind))
    return tuple(kept)


# Vignette tuning: the feather starts just inside the torch
# radius (so there is no hard ring where the falloff begins) and
# reaches its cap well past it. The cap keeps explored memory in
# the corners dim-but-legible instead of crushed to black.
VIGNETTE_FEATHER_START = 0.82  # fraction of the torch radius
VIGNETTE_FULL = 2.4  # fraction of the torch radius at full alpha
VIGNETTE_MAX_ALPHA = 84


def vignette_alpha(distance_fraction: float, strength: float = 1.0) -> int:
    """Vignette alpha at ``distance_fraction`` of the torch radius.

    0 inside the feather start, smoothstepping to
    ``VIGNETTE_MAX_ALPHA * strength`` at ``VIGNETTE_FULL`` and
    flat beyond. ``strength`` is the brightness preference's
    inverse scale (``core.brightness.vignette_strength``); junk
    or negative strength means no vignette, and the result is
    always a valid 0..255 alpha.
    """
    if not isinstance(strength, (int, float)) or isinstance(strength, bool):
        return 0
    if strength <= 0 or distance_fraction <= VIGNETTE_FEATHER_START:
        return 0
    span = VIGNETTE_FULL - VIGNETTE_FEATHER_START
    fraction = min(1.0, (distance_fraction - VIGNETTE_FEATHER_START) / span)
    eased = fraction * fraction * (3.0 - 2.0 * fraction)
    return max(0, min(255, round(VIGNETTE_MAX_ALPHA * strength * eased)))
