"""Parallax background silhouettes looming in the darkness.

Pure and headless (no pygame import), like the rest of ``core/``.
Presentation only: placement is a deterministic hash of the level
seed, biome, and slot — no RNG stream is consumed, nothing is
saved, and gameplay/FOV/spawns can never shift because a distant
arch exists.

Two depth layers of large, faint architecture (arches, pillars,
broken towers, stalagmites, crystals, by biome) stand in the
unexplored dark beyond the walls. As the hero moves, each layer
shifts a few pixels *against* the hero's offset from board
centre — the near layer more than the far — so the darkness
reads as a cavern with depth behind the explored rooms instead
of flat black. The board itself never scrolls; the offset is
capped under a fifth of a tile.

Safety/readability rules, matching the other atmosphere layers:

* Silhouettes are clipped to *unexplored* tiles by the renderer,
  so they never paint over explored floor, walls, entities,
  telegraphs, or markers, and exploring a tile reveals the real
  tile exactly as before. Placement depends only on seed/biome/
  slot — never on the grid — so a silhouette's shape or position
  cannot encode or reveal unseen layout; the only edge it can
  show is the explored boundary the player already sees.
* Alpha is hard-capped (``MAX_PARALLAX_ALPHA``) and scaled by
  the effects-intensity setting: 50% halves it, 0% removes the
  layer entirely. Identity is shape-led (arch vs pillar vs
  crystal), never color alone, so the colorblind palette loses
  nothing.
* Reduced motion is static: the parallax offset is exactly
  zero at every hero position, leaving a still backdrop.
* The shapes fallback and high-contrast draw nothing (the
  renderer guards on mode/palette), and the tutorial room stays
  bare (the caller gates on it).
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

FloatPoint = tuple[float, float]
Polygon = tuple[FloatPoint, ...]

# Hard caps so the backdrop can never compete with the explored
# board drawn beside it. Alpha is baked into the silhouette color
# by the renderer (see parallax_render).
MAX_PARALLAX_ALPHA = 48
_FAR_ALPHA = 30
_NEAR_ALPHA = MAX_PARALLAX_ALPHA
MAX_SILHOUETTES = 24

# Parallax travel, in tiles per tile the hero sits from board
# centre, and the absolute cap. At the board edge the near layer
# shifts ~0.18 tile (~4px at 24px tiles) — felt, not seen.
_FAR_FACTOR = 0.004
_NEAR_FACTOR = 0.008
_MAX_OFFSET = 0.18
# Vertical travel is halved: the pseudo-3D board already reads
# depth vertically, so a full vertical shift would swim.
_VERTICAL_SCALE = 0.5

# Slot spacing in tiles per layer; one candidate silhouette per
# slot, hash-jittered inside it, some slots left empty.
_FAR_SLOT = 5.5
_NEAR_SLOT = 7.5
_FAR_PRESENCE = 0.85
_NEAR_PRESENCE = 0.7

# Silhouette kinds per biome. Unknown keys fall back to the
# Stone Crypt set, like other biome-keyed presentation tables.
_BIOME_KINDS: dict[str, tuple[str, ...]] = {
    "stone_crypt": ("arch", "pillar", "tower"),
    "mossy_depths": ("arch", "pillar", "stalagmite"),
    "ember_halls": ("pillar", "tower", "stalagmite"),
    "frost_vault": ("crystal", "pillar", "arch"),
    "aether_deep": ("crystal", "arch", "tower"),
    # The Verdant Deep: drowned ruins — broken stalagmites and
    # arches standing in black water.
    "verdant_deep": ("stalagmite", "arch", "pillar"),
}
_DEFAULT_KINDS = _BIOME_KINDS["stone_crypt"]


@dataclass(frozen=True)
class Silhouette:
    """One resolved background shape for one frame.

    ``polygons`` are board tile coordinates (fractional, parallax
    offset already applied); a shape is several polygons (arch
    legs + band, tower body + merlons). ``alpha`` is already
    intensity-scaled and capped. ``base`` is the ground point
    (centre x, base y) for the renderer's soft ground mound.
    """

    kind: str
    layer: str  # "far" | "near"
    polygons: tuple[Polygon, ...]
    alpha: int
    base: FloatPoint
    width: float  # tiles
    height: float  # tiles


def parallax_strength(intensity: object = 100) -> float:
    """Backdrop strength 0..1 from the effects-intensity setting.

    0 removes the layer, 50 halves its alpha. Reduced motion
    does not change strength — it zeroes the offset instead
    (see :func:`parallax_offset`), leaving a static backdrop.
    """
    return normalize_effects_intensity(intensity) / 100.0


def parallax_offset(
    hero_x: float,
    hero_y: float,
    width: int,
    height: int,
    layer: str = "near",
    *,
    reduced_motion: bool = False,
) -> FloatPoint:
    """Layer shift in tiles for a hero at fractional board coords.

    The backdrop moves against the hero's offset from board
    centre (hero right of centre -> silhouettes drift left),
    near layer twice the far, capped at ``_MAX_OFFSET`` tiles.
    Exactly ``(0.0, 0.0)`` at board centre and under reduced
    motion at every position.
    """
    if reduced_motion:
        return (0.0, 0.0)
    factor = _FAR_FACTOR if layer == "far" else _NEAR_FACTOR
    dx = -(hero_x - width / 2.0) * factor
    dy = -(hero_y - height / 2.0) * factor * _VERTICAL_SCALE
    cap = _MAX_OFFSET if layer != "far" else _MAX_OFFSET / 2.0
    return (
        max(-cap, min(cap, dx)),
        max(-cap, min(cap, dy)),
    )


def _hash01(seed: int, slot: int, salt: int) -> float:
    """Deterministic 0..1 hash of seed + slot + salt (no RNG)."""
    value = (
        (seed & 0xFFFFFFFF) * 2654435761
        + slot * 374761393
        + salt * 1442695041
    ) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 0xFFFF) / 0xFFFF


def _rect(x0: float, y0: float, x1: float, y1: float) -> Polygon:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _shape(kind: str, w: float, h: float, variant: float) -> tuple[Polygon, ...]:
    """Local polygons for one silhouette, origin top-left, base ``h``.

    ``variant`` (0..1 hash) picks small structural differences —
    a missing merlon, a taller side shard — so repeated kinds do
    not stamp identically.
    """
    if kind == "arch":
        # Two legs and an arched band; the opening stays dark.
        band = (
            (0.0, 0.30 * h), (0.08 * w, 0.12 * h), (0.30 * w, 0.02 * h),
            (0.70 * w, 0.02 * h), (0.92 * w, 0.12 * h), (w, 0.30 * h),
            (0.78 * w, 0.30 * h), (0.62 * w, 0.16 * h),
            (0.38 * w, 0.16 * h), (0.22 * w, 0.30 * h),
        )
        return (
            band,
            _rect(0.0, 0.28 * h, 0.22 * w, h),
            _rect(0.78 * w, 0.28 * h, w, h),
        )
    if kind == "pillar":
        shaft = (
            (0.34 * w, 0.12 * h), (0.66 * w, 0.12 * h),
            (0.74 * w, 0.92 * h), (0.26 * w, 0.92 * h),
        )
        return (
            _rect(0.12 * w, 0.0, 0.88 * w, 0.12 * h),  # capital
            shaft,
            _rect(0.08 * w, 0.92 * h, 0.92 * w, h),  # plinth
        )
    if kind == "tower":
        body = (
            (0.14 * w, 0.10 * h), (0.86 * w, 0.10 * h),
            (0.96 * w, h), (0.04 * w, h),
        )
        merlons = [
            _rect(0.10 * w, 0.0, 0.32 * w, 0.10 * h),
            _rect(0.68 * w, 0.0, 0.90 * w, 0.10 * h),
        ]
        if variant < 0.6:  # sometimes the middle merlon has fallen
            merlons.append(_rect(0.39 * w, 0.0, 0.61 * w, 0.10 * h))
        return (body, *merlons)
    if kind == "crystal":
        main = (
            (0.50 * w, 0.0), (0.72 * w, 0.38 * h),
            (0.62 * w, h), (0.38 * w, h), (0.28 * w, 0.38 * h),
        )
        side_h = 0.45 + 0.3 * variant
        side = (
            (0.16 * w, (1.0 - side_h) * h), (0.30 * w, 0.72 * h),
            (0.26 * w, h), (0.06 * w, h),
        )
        return (main, side)
    # stalagmite: a cluster of ground spikes.
    spikes = []
    for index, (cx, spike_w, spike_h) in enumerate(
        ((0.30, 0.42, 0.75), (0.62, 0.5, 1.0), (0.86, 0.3, 0.55))
    ):
        height = spike_h * (0.85 + 0.3 * ((variant + index * 0.37) % 1.0))
        spikes.append((
            (cx * w - spike_w * w / 2, h),
            (cx * w, h - height * h),
            (cx * w + spike_w * w / 2, h),
        ))
    return tuple(spikes)


def resolve_parallax(
    width: int,
    height: int,
    hero_x: float,
    hero_y: float,
    *,
    seed: int = 0,
    biome_key: str = "stone_crypt",
    intensity: object = 100,
    reduced_motion: bool = False,
) -> tuple[Silhouette, ...]:
    """All background silhouettes for one frame, far layer first.

    Placement is a pure function of ``seed``/``biome_key``/slot
    and board size — the grid is never consulted, so silhouettes
    cannot encode unseen layout. The renderer clips them to
    unexplored tiles. Intensity 0 resolves to no silhouettes.
    The same inputs always resolve identically, and under
    reduced motion the result is hero-position independent.
    """
    strength = parallax_strength(intensity)
    if strength <= 0.0 or width <= 0 or height <= 0:
        return ()
    kinds = _BIOME_KINDS.get(biome_key, _DEFAULT_KINDS)
    silhouettes: list[Silhouette] = []
    for layer, slot_width, presence, base_alpha in (
        ("far", _FAR_SLOT, _FAR_PRESENCE, _FAR_ALPHA),
        ("near", _NEAR_SLOT, _NEAR_PRESENCE, _NEAR_ALPHA),
    ):
        offset_x, offset_y = parallax_offset(
            hero_x, hero_y, width, height, layer,
            reduced_motion=reduced_motion,
        )
        alpha = round(base_alpha * strength)
        if alpha <= 0:
            continue
        layer_salt = 0 if layer == "far" else 5000
        slots = int(width / slot_width) + 2
        for slot in range(slots):
            if _hash01(seed, slot, layer_salt + 1) >= presence:
                continue
            kind = kinds[
                int(_hash01(seed, slot, layer_salt + 2) * len(kinds))
                % len(kinds)
            ]
            # Far shapes are taller and narrower (distance), near
            # shapes shorter and broader; bases scatter down the
            # board so the dark reads as layered ruins, and some
            # run off the bottom edge like a foreground skyline.
            if layer == "far":
                shape_w = 2.0 + 1.4 * _hash01(seed, slot, layer_salt + 3)
                shape_h = 5.0 + 3.5 * _hash01(seed, slot, layer_salt + 4)
            else:
                shape_w = 2.4 + 1.6 * _hash01(seed, slot, layer_salt + 3)
                shape_h = 3.6 + 2.3 * _hash01(seed, slot, layer_salt + 4)
            x = (
                slot * slot_width
                - slot_width / 2.0
                + _hash01(seed, slot, layer_salt + 5) * (slot_width - shape_w)
            )
            base_y = (
                height * 0.30
                + _hash01(seed, slot, layer_salt + 6) * (height * 0.78)
            )
            top = base_y - shape_h
            variant = _hash01(seed, slot, layer_salt + 7)
            polygons = tuple(
                tuple(
                    (x + px + offset_x, top + py + offset_y)
                    for px, py in polygon
                )
                for polygon in _shape(kind, shape_w, shape_h, variant)
            )
            silhouettes.append(
                Silhouette(
                    kind=kind,
                    layer=layer,
                    polygons=polygons,
                    alpha=min(MAX_PARALLAX_ALPHA, alpha),
                    base=(x + shape_w / 2.0 + offset_x, base_y + offset_y),
                    width=shape_w,
                    height=shape_h,
                )
            )
    return tuple(silhouettes[:MAX_SILHOUETTES])
