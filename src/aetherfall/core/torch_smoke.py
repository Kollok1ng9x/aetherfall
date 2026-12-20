"""Soft smoke wisps rising from decorative wall torches.

Pure and headless (no pygame import), like the rest of ``core/``.
Presentation only: each wisp is a deterministic function of its
torch tile, its index, and the animation clock — no RNG stream
is consumed, nothing is saved, and gameplay/FOV/spawns can never
shift because smoke exists. (Unrelated to ``core/smoke.py``,
the smoke-bomb item; this is only the look of a burning torch.)

A plume is a handful of puffs cycling upward from the flame:
each puff is born small and faint at the flame tip, grows and
drifts sideways on a per-torch draft as it rises about
``RISE_TILES`` up the wall face, and melts away at the top, so
the wrap back to the flame never pops. Per-torch/per-puff hash
phases keep a room of torches out of lockstep.

Safety/readability rules, matching the light-shaft layer:

* Only *visible* torches smoke. The plume itself rises up the
  wall face above the flame — necessarily over tiles that are
  usually unseen, since a torch hangs on a room's north wall
  with the wall interior above it. Unlike a light shaft, whose
  length traces floor geometry and so clips at the edge of
  sight, a plume's shape is a fixed function of the (visible)
  torch alone: it encodes nothing about the tiles behind it,
  so painting its faint haze over darkness or explored memory
  reveals no layout. The rise is capped (``RISE_TILES``) so the
  plume stays hugging its torch.
* Alpha is hard-capped (``MAX_SMOKE_ALPHA``) and scaled by the
  effects-intensity (flash) setting: 50% halves it, 0% removes
  smoke entirely. Wisps draw below torches/entities/telegraphs/
  markers, so the readable grid always wins.
* Reduced motion stills the plume: every puff hangs at its
  hash age instead of rising/drifting — the same convention as
  shaft motes, so a steady faint plume remains rather than a
  moving one.
* The shapes fallback never draws smoke and high-contrast
  suppresses it with the rest of torch lighting (the renderer
  and ``main.draw`` guard on mode/palette). Smoke identity is
  carried by shape and rise, never colour, so the colorblind
  palette loses nothing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

Point = tuple[int, int]

# Hard caps so smoke can never compete with entities, telegraphs,
# or markers drawn above it. Alpha is the per-puff strength the
# renderer bakes into its soft layered ellipse.
MAX_SMOKE_ALPHA = 52
MAX_SMOKE_TORCHES = 10  # matches core.visuals.MAX_WALL_TORCHES
WISPS_PER_TORCH = 6

# Plume geometry in tile units. The flame tip sits near the top
# of the torch tile (see sprites.draw_wall_torch), so puffs are
# born at the tip and rise up the wall face above.
RISE_TILES = 1.55
_ORIGIN_Y = 0.16  # within the torch tile, at the flame tip
_RADIUS_TILES = (0.09, 0.27)  # (at birth, at top), soft puff
_DRAFT_TILES = 0.20  # sideways drift over a puff's life
_SWAY_TILES = 0.13  # curl amplitude, growing with age
# One puff's full rise, hashed per torch: every puff in a plume
# shares it, so the staggered ages (and the plume's even spread
# up the wall) hold forever instead of bunching as faster puffs
# lap slower ones, while neighbouring torches still differ.
_PERIOD_MS = (5_600, 7_200)


@dataclass(frozen=True)
class SmokeWisp:
    """One resolved smoke puff for one frame.

    ``x``/``y`` are board tile coordinates (fractional), ``age``
    is the puff's life fraction 0..1 (0 at the flame, 1 at the
    top of the plume), ``radius_tiles`` grows with age, and
    ``alpha`` is already intensity-scaled and capped.
    """

    source: Point
    x: float
    y: float
    alpha: int
    radius_tiles: float
    age: float


def smoke_strength(
    intensity: object = 100,
    *,
    reduced_motion: bool = False,
) -> float:
    """Smoke strength 0..1 from the effects-intensity setting.

    The flash/intensity preference owns opacity: 0 removes
    smoke, 50 halves it. Reduced motion does not zero the
    strength — it stills the rise/drift instead (the shaft-mote
    convention), so the parameter is accepted for a uniform call
    shape and deliberately does not change strength.
    """
    del reduced_motion  # stills motion, not opacity (see above)
    return normalize_effects_intensity(intensity) / 100.0


def _hash01(x: int, y: int, salt: int) -> float:
    """Deterministic 0..1 hash of a tile + salt (no RNG stream)."""
    value = (
        x * 374761393 + y * 668265263 + salt * 1442695041
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 0xFFFF) / 0xFFFF


def _draft(source: Point) -> int:
    """Sideways draft -1/+1, hashed per torch so rooms vary."""
    return 1 if _hash01(source[0], source[1], 61) < 0.5 else -1


def resolve_torch_smoke(
    torches,
    visible,
    now_ms: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> tuple[SmokeWisp, ...]:
    """All torch-smoke wisps for one frame, from visible torches.

    ``torches`` is the placed wall-torch iterable (unseen and
    duplicate tiles are dropped here) and ``visible`` is the
    currently-visible tile set. Intensity 0 resolves to no smoke
    at all. At most ``MAX_SMOKE_TORCHES`` plumes in sorted tile
    order, each puff oldest-last, so the same frame always
    resolves identically.
    """
    strength = smoke_strength(intensity, reduced_motion=reduced_motion)
    if strength <= 0.0:
        return ()
    sources = sorted({p for p in torches if p in visible})
    wisps = []
    for source in sources[:MAX_SMOKE_TORCHES]:
        draft = _draft(source)
        period = _PERIOD_MS[0] + (
            _PERIOD_MS[1] - _PERIOD_MS[0]
        ) * _hash01(source[0], source[1], 67)
        plume = []
        for index in range(WISPS_PER_TORCH):
            salt = 211 + index * 13
            # Stagger births evenly, then hash-jitter the phase so
            # plumes look organic rather than metronomic. The
            # jitter stays under a quarter stagger step, so ages
            # remain spread across the whole rise.
            phase = (index + 0.5) / WISPS_PER_TORCH
            phase += (
                _hash01(source[0], source[1], salt) - 0.5
            ) * 0.5 / WISPS_PER_TORCH
            if reduced_motion:
                age = phase % 1.0
            else:
                age = (phase + now_ms / period) % 1.0
            # Rise eases out: puffs leave the flame briskly, then
            # slow as they cool and spread at the top.
            rise = RISE_TILES * (1.0 - (1.0 - age) ** 2)
            curl = _hash01(source[0], source[1], salt + 2)
            x = (
                source[0]
                + 0.5
                + draft * _DRAFT_TILES * age * age
                + _SWAY_TILES
                * age
                * math.sin(age * 8.2 + curl * 6.283185307)
            )
            y = source[1] + _ORIGIN_Y - rise
            # Fade in off the flame and out at the top (sine
            # envelope), so neither birth nor wrap ever pops.
            envelope = math.sin(math.pi * age) ** 0.8
            alpha = round(MAX_SMOKE_ALPHA * strength * envelope)
            if alpha <= 0:
                continue
            plume.append(
                SmokeWisp(
                    source=source,
                    x=x,
                    y=y,
                    alpha=min(MAX_SMOKE_ALPHA, alpha),
                    radius_tiles=_RADIUS_TILES[0]
                    + (_RADIUS_TILES[1] - _RADIUS_TILES[0]) * age,
                    age=age,
                )
            )
        # Youngest (at the flame) first: the renderer paints in
        # order, so older, larger puffs layer over younger ones.
        wisps.extend(sorted(plume, key=lambda wisp: wisp.age))
    return tuple(wisps)
