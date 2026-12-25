"""Wall-face variety: cracks, vines, pennants, and sconces.

Pure and headless (no pygame import), like the rest of ``core/``.
This is the dressing layer for the extruded *front face* of a
wall — the band above a known floor tile — complementing the
per-tile decals in ``core/tile_texture.py`` (small wear at the
base corners) and the room-scale cloth in ``core/room_decor.py``
(rugs, wide banners, floor patches). Here a sparse hash picks
some front faces to carry one larger, readable feature:

* a branching **crack** splitting the brick courses,
* **vines** (or frost ivy / aether tendrils) climbing from the
  floor line with leaf lobes,
* a narrow **pennant** — a hanging banner strip with a
  biome emblem, distinct from room decor's wide banners, or
* an iron **sconce**: bracket, cup, and candle stub (unlit, so
  it never competes with the decorative wall torches, which
  keep their light pools and smoke).

Presentation only, by construction:

* No RNG stream is consumed and nothing is saved — placement is
  an integer hash of the level seed, tile, biome, and depth, so
  a seed's layout, spawns, items, traps, and saves can never
  shift because a wall is dressed, and the same floor always
  dresses the same.
* Only explored front faces resolve: the wall tile and the
  floor below it must both be explored, exactly like the
  extruded face in ``sprites.draw_tile``, so dressing can never
  reveal unseen layout. Explored-but-unseen dressing is dimmed
  memory in the renderer, never brightened.
* Tiles the caller claims — wall torches, grates, doors,
  pillars, room-decor banners, stairs/shrines below — are
  excluded, and picked faces keep a one-tile gap from each
  other, so dressing stays an accent and never crowds a marker.
  Everything draws under vignette/entities/telegraphs at capped
  strength, so fighters and warnings always win.
* Kind mix is biome-led (vines own the Mossy Depths, cracks the
  Ember Halls, pennants the Frost Vault...) and every kind has
  a distinct *shape*, so the theme never reads by color alone;
  the colorblind palette remaps the hues. The shapes fallback
  and high-contrast skip the layer entirely (renderer guard).
* Density and wear (crack length, vine height, pennant tears)
  rise slowly with depth via ``tile_texture.depth_wear``,
  hard-capped so deep floors look older, not busier. Alpha
  follows the effects-intensity setting: 50% halves strength,
  0% removes the layer.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity
from aetherfall.core.map_gen import FLOOR, WALL, Grid
from aetherfall.core.tile_texture import depth_wear

Color = tuple[int, int, int]
Point = tuple[int, int]

KIND_CRACK = "wall_crack"
KIND_VINES = "wall_vines"
KIND_PENNANT = "wall_pennant"
KIND_SCONCE = "wall_sconce"
WALL_KINDS = (KIND_CRACK, KIND_VINES, KIND_PENNANT, KIND_SCONCE)

# Kind weights per biome (need not sum to 1; normalized when
# picking). Every biome can show every kind except the dry
# Stone Crypt, which grows no vines — the mix, not an exclusive
# kind, is the biome signature, like the parallax silhouettes.
_WEIGHTS_BY_BIOME: dict[str, tuple[tuple[str, float], ...]] = {
    "stone_crypt": (
        (KIND_CRACK, 0.45), (KIND_PENNANT, 0.25), (KIND_SCONCE, 0.30),
    ),
    "mossy_depths": (
        (KIND_VINES, 0.50), (KIND_CRACK, 0.20),
        (KIND_PENNANT, 0.15), (KIND_SCONCE, 0.15),
    ),
    "ember_halls": (
        (KIND_CRACK, 0.45), (KIND_SCONCE, 0.30),
        (KIND_PENNANT, 0.20), (KIND_VINES, 0.05),
    ),
    "frost_vault": (
        (KIND_CRACK, 0.35), (KIND_PENNANT, 0.30),
        (KIND_SCONCE, 0.20), (KIND_VINES, 0.15),
    ),
    "aether_deep": (
        (KIND_VINES, 0.30), (KIND_CRACK, 0.30),
        (KIND_PENNANT, 0.20), (KIND_SCONCE, 0.20),
    ),
}
_DEFAULT_WEIGHTS = _WEIGHTS_BY_BIOME["stone_crypt"]

# Density: probability an eligible front face is a candidate,
# before the one-tile spacing rule thins neighbours out. Rises
# with depth wear to a hard cap.
_BASE_DENSITY = 0.22
_MAX_DENSITY = 0.38
MAX_DRESSING_PER_FLOOR = 36

# Strength caps (renderer alpha/255) per kind: cracks are wear
# and stay faint; cloth and ironwork read a little stronger,
# still well under opaque so brick courses show through.
_STRENGTH_CAPS = {
    KIND_CRACK: 0.60,
    KIND_VINES: 0.75,
    KIND_PENNANT: 0.82,
    KIND_SCONCE: 0.85,
}
MAX_WALL_STRENGTH = max(_STRENGTH_CAPS.values())

# (primary, secondary) colors per kind/biome. Primary is the
# body (crack shadow, vine stem, pennant cloth, sconce iron);
# secondary is the accent (crack lip light, leaf, emblem/trim,
# candle/ember). Deliberately muted: dressing loses every
# contrast contest against fighters and markers.
_COLORS: dict[str, dict[str, tuple[Color, Color]]] = {
    KIND_CRACK: {
        "stone_crypt": ((52, 50, 66), (150, 145, 160)),
        "mossy_depths": ((40, 52, 44), (120, 150, 110)),
        "ember_halls": ((46, 30, 28), (255, 140, 60)),
        "frost_vault": ((44, 58, 78), (170, 220, 250)),
        "aether_deep": ((48, 38, 72), (190, 140, 255)),
    },
    KIND_VINES: {
        "stone_crypt": ((52, 76, 52), (96, 140, 84)),
        "mossy_depths": ((40, 92, 52), (96, 176, 96)),
        "ember_halls": ((66, 54, 36), (150, 110, 64)),
        "frost_vault": ((62, 96, 104), (160, 214, 228)),
        "aether_deep": ((74, 52, 110), (178, 138, 235)),
    },
    KIND_PENNANT: {
        "stone_crypt": ((84, 56, 72), (168, 144, 104)),
        "mossy_depths": ((48, 76, 52), (138, 172, 108)),
        "ember_halls": ((96, 50, 40), (196, 128, 70)),
        "frost_vault": ((54, 70, 96), (156, 194, 222)),
        "aether_deep": ((68, 52, 98), (168, 138, 212)),
    },
    KIND_SCONCE: {
        "stone_crypt": ((58, 56, 68), (214, 196, 160)),
        "mossy_depths": ((54, 62, 56), (206, 192, 152)),
        "ember_halls": ((62, 50, 48), (255, 176, 92)),
        "frost_vault": ((56, 64, 78), (220, 228, 236)),
        "aether_deep": ((60, 54, 78), (216, 188, 240)),
    },
}
# Colorblind: Okabe-Ito inspired hues, differing in brightness
# as well as hue; shape carries identity regardless.
_COLORS_COLORBLIND: dict[str, tuple[Color, Color]] = {
    KIND_CRACK: ((64, 70, 92), (170, 180, 200)),
    KIND_VINES: ((0, 110, 96), (0, 200, 150)),
    KIND_PENNANT: ((110, 64, 120), (230, 190, 110)),
    KIND_SCONCE: ((70, 72, 84), (240, 228, 66)),
}

_BIOME_SALT = {
    "stone_crypt": 0xE001,
    "mossy_depths": 0xE002,
    "ember_halls": 0xE003,
    "frost_vault": 0xE004,
    "aether_deep": 0xE005,
}


@dataclass(frozen=True)
class WallDressing:
    """One dressed front face for one frame.

    ``variant`` (0..3) flips geometry (crack lean, vine side,
    pennant emblem phase, sconce candle height); ``wear`` is
    the depth weathering 0..1 the renderer uses for crack
    length / vine height / pennant tears; ``strength`` is the
    capped, intensity-scaled alpha fraction; ``visible`` is
    False for explored memory (renderer dims it).
    """

    kind: str
    position: Point
    variant: int
    wear: float
    strength: float
    visible: bool


def _mix(value: int) -> int:
    """32-bit integer avalanche (murmur-style finalizer)."""
    value &= 0xFFFFFFFF
    value ^= value >> 16
    value = (value * 0x7FEB352D) & 0xFFFFFFFF
    value ^= value >> 15
    value = (value * 0x846CA68B) & 0xFFFFFFFF
    value ^= value >> 16
    return value


def _hash(seed: int, x: int, y: int, biome_key: str, depth: int,
          stream: int) -> int:
    """Deterministic hash for one tile/stream; no RNG is consumed."""
    value = (
        seed * 2654435761
        + x * 374761393
        + y * 668265263
        + depth * 2246822519
        + _BIOME_SALT.get(biome_key, 0xE001) * 3266489917
        + stream * 1597334677
    )
    return _mix(value)


def _unit(hashed: int) -> float:
    """Hash -> float in [0, 1)."""
    return (hashed >> 8) / float(1 << 24)


def wall_density(depth: int) -> float:
    """Candidate probability per eligible front face at ``depth``."""
    return min(_MAX_DENSITY, _BASE_DENSITY + 0.18 * depth_wear(depth))


def kind_weights(biome_key: str) -> tuple[tuple[str, float], ...]:
    """(kind, weight) mix for a biome; unknown keys use the crypt."""
    return _WEIGHTS_BY_BIOME.get(biome_key, _DEFAULT_WEIGHTS)


def wall_colors(
    kind: str, biome_key: str, palette: str = "default"
) -> tuple[Color, Color]:
    """(primary, secondary) colors for one dressing kind."""
    if palette == "colorblind":
        return _COLORS_COLORBLIND.get(kind, _COLORS_COLORBLIND[KIND_CRACK])
    table = _COLORS.get(kind, _COLORS[KIND_CRACK])
    return table.get(biome_key, table["stone_crypt"])


def _pick_kind(biome_key: str, roll: float) -> str:
    weights = kind_weights(biome_key)
    total = sum(weight for _kind, weight in weights)
    target = roll * total
    for kind, weight in weights:
        target -= weight
        if target < 0:
            return kind
    return weights[-1][0]


def resolve_wall_dressing(
    grid: Grid,
    explored,
    visible,
    *,
    seed: int = 0,
    biome_key: str = "stone_crypt",
    depth: int = 1,
    intensity: object = 100,
    excluded: frozenset[Point] = frozenset(),
) -> tuple[WallDressing, ...]:
    """All dressed front faces for one frame, in board order.

    A pure function of ``(grid, explored, visible, seed,
    biome_key, depth, intensity, excluded)`` — cheap enough to
    resolve every frame, consuming no RNG stream and needing no
    save field. A face is eligible only when the wall tile and
    the floor below it are both explored (the front-face rule),
    neither is caller-excluded, and its hash roll beats
    :func:`wall_density`; hash-ranked picks then keep a
    one-tile gap from each other under the per-floor cap.
    Intensity 0 resolves to no dressing.
    """
    strength_scale = normalize_effects_intensity(intensity) / 100.0
    if strength_scale <= 0.0:
        return ()
    depth = max(1, depth)
    density = wall_density(depth)
    wear = depth_wear(depth)
    explored_set = set(explored)
    visible_set = set(visible)
    candidates: list[tuple[int, Point]] = []
    for y, row in enumerate(grid):
        if y + 1 >= len(grid):
            break
        below = grid[y + 1]
        for x, tile_value in enumerate(row):
            if tile_value != WALL or x >= len(below) or below[x] != FLOOR:
                continue
            if (x, y) not in explored_set or (x, y + 1) not in explored_set:
                continue
            if (x, y) in excluded or (x, y + 1) in excluded:
                continue
            hashed = _hash(seed, x, y, biome_key, depth, 0)
            if _unit(hashed) >= density:
                continue
            candidates.append((hashed, (x, y)))
    # Hash-ranked greedy pick with a one-tile gap (Chebyshev),
    # so dressing accents a wall instead of wallpapering it and
    # the cap, when hit, keeps the same faces every frame.
    candidates.sort()
    picked: list[Point] = []
    for _hashed, position in candidates:
        if len(picked) >= MAX_DRESSING_PER_FLOOR:
            break
        if any(
            max(abs(position[0] - other[0]), abs(position[1] - other[1])) < 2
            for other in picked
        ):
            continue
        picked.append(position)
    dressing = []
    for x, y in sorted(picked, key=lambda point: (point[1], point[0])):
        kind = _pick_kind(
            biome_key, _unit(_hash(seed, x, y, biome_key, depth, 1))
        )
        cap = _STRENGTH_CAPS[kind]
        strength = cap * (
            0.90 + 0.10 * _unit(_hash(seed, x, y, biome_key, depth, 2))
        )
        dressing.append(
            WallDressing(
                kind=kind,
                position=(x, y),
                variant=_hash(seed, x, y, biome_key, depth, 3) % 4,
                wear=round(wear, 4),
                strength=round(strength * strength_scale, 4),
                visible=(x, y) in visible_set,
            )
        )
    return tuple(dressing)
