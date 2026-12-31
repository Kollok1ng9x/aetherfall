"""Biome/depth tile decals: cracks, rubble, moss, ember, frost.

Pure and headless (no pygame import), like the rest of ``core/``.
This is the sparse, biome-specific layer above the generic
per-tile stone variants in ``core/visuals.py``: a hash of the tile
coordinates, surface, biome, and depth decides whether a floor or
wall carries one (occasionally two) small decals, and where.

Presentation only, by construction:

* No RNG stream is consumed — placement is an integer hash, so a
  seed's layout, spawns, items, traps, and saves can never shift
  because of texture, and the same tile always renders the same.
* Decals are anchored toward tile edges/corners, never the centre,
  so fighters, items, glyphs, and markers drawn above the tile
  keep a clear, readable grid at the approved 24px size.
* Every biome's decal has a distinct *shape* (branching crack,
  angular rubble, lobed moss, jagged ember seam, branching frost
  rime, diamond aether vein), so the theme never reads by color
  alone; the colorblind palette additionally remaps the accent
  hues. The biome is also named in the log/help by the caller.
* Density and wear rise slowly with depth (the second floor of a
  band, then each deeper ten-floor cycle) but are hard-capped, so
  deep floors look more weathered without ever getting busy.

``sprites.py`` renders what :func:`tile_decals` resolves; the
shapes fallback and the high-contrast palette skip decals
entirely, and explored memory draws them dimmed.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

Color = tuple[int, int, int]

# Surfaces the renderer can ask about. A wall buried in wall mass
# shows only its top face; a wall above a known floor shows the
# extruded front face, whose right strip is the shaded side.
SURFACE_FLOOR = "floor"
SURFACE_WALL_TOP = "wall_top"
SURFACE_WALL_FRONT = "wall_front"
SURFACES = (SURFACE_FLOOR, SURFACE_WALL_TOP, SURFACE_WALL_FRONT)

# Decal kinds, shape-coded per biome (see module docstring).
KIND_CRACK = "crack"
KIND_RUBBLE = "rubble"
KIND_MOSS = "moss"
KIND_EMBER = "ember"
KIND_FROST = "frost"
KIND_AETHER = "aether"
DECAL_KINDS = (
    KIND_CRACK,
    KIND_RUBBLE,
    KIND_MOSS,
    KIND_EMBER,
    KIND_FROST,
    KIND_AETHER,
)

# Primary (biome signature) and secondary (generic wear) kind per
# biome key. Unknown keys fall back to the Stone Crypt's stone
# wear, mirroring ``core/ambient.atmosphere_for_biome``.
_KINDS_BY_BIOME: dict[str, tuple[str, str]] = {
    "stone_crypt": (KIND_CRACK, KIND_RUBBLE),
    "mossy_depths": (KIND_MOSS, KIND_CRACK),
    "ember_halls": (KIND_EMBER, KIND_CRACK),
    "frost_vault": (KIND_FROST, KIND_CRACK),
    "aether_deep": (KIND_AETHER, KIND_CRACK),
    # The Verdant Deep: moss is its signature growth, worn down
    # to drowned rubble where the water stands deepest.
    "verdant_deep": (KIND_MOSS, KIND_RUBBLE),
}

# Accent hue per kind. The colorblind set is Okabe-Ito inspired
# (bluish green / orange / sky blue / reddish purple) and differs
# in brightness as well as hue; shape carries identity regardless.
# Crack/rubble stay neutral stone in both palettes.
_ACCENTS: dict[str, Color] = {
    KIND_CRACK: (96, 94, 112),
    KIND_RUBBLE: (150, 145, 160),
    KIND_MOSS: (70, 140, 80),
    KIND_EMBER: (255, 140, 60),
    KIND_FROST: (170, 220, 250),
    KIND_AETHER: (190, 140, 255),
}
_ACCENTS_COLORBLIND: dict[str, Color] = {
    KIND_CRACK: (110, 118, 140),
    KIND_RUBBLE: (165, 170, 185),
    KIND_MOSS: (0, 190, 140),
    KIND_EMBER: (230, 159, 0),
    KIND_FROST: (86, 180, 233),
    KIND_AETHER: (230, 140, 190),
}

# Density caps: at most ~46% of floors and ~36% of walls carry a
# primary decal, even in the deepest cycles, and a secondary
# fleck only ever joins a primary. The generic stone variant
# underneath already textures every tile; this layer is accent.
_MAX_FLOOR_DENSITY = 0.46
_MAX_WALL_DENSITY = 0.36
_MAX_SECONDARY_CHANCE = 0.30

# Hash salts so surfaces/biomes/depths decorrelate: the same
# coordinates do not repeat the same decal on the next floor, in
# the next biome, or on the wall above a decorated floor.
_SURFACE_SALT = {
    SURFACE_FLOOR: 0xF100,
    SURFACE_WALL_TOP: 0xA110,
    SURFACE_WALL_FRONT: 0xB220,
}
_BIOME_SALT = {
    "stone_crypt": 0xC001,
    "mossy_depths": 0xC002,
    "ember_halls": 0xC003,
    "frost_vault": 0xC004,
    "aether_deep": 0xC005,
    "verdant_deep": 0xC006,
}


@dataclass(frozen=True)
class TileDecal:
    """One resolved decal: what to draw, where, and how strongly.

    ``anchor_x``/``anchor_y`` are fractions of the tile (0..1),
    always toward an edge or corner and clear of the centre.
    ``variant`` (0..3) picks a geometry rotation/flip, ``scale``
    is a size tier (1 small, 2 medium, 3 large), and ``strength``
    (0..1) is how far the renderer blends the accent color over
    the tile color — capped well below 1 so decals stay texture,
    never a competing foreground element.
    """

    kind: str
    anchor_x: float
    anchor_y: float
    variant: int
    scale: int
    strength: float


def _mix(value: int) -> int:
    """32-bit integer avalanche (murmur-style finalizer)."""
    value &= 0xFFFFFFFF
    value ^= value >> 16
    value = (value * 0x7FEB352D) & 0xFFFFFFFF
    value ^= value >> 15
    value = (value * 0x846CA68B) & 0xFFFFFFFF
    value ^= value >> 16
    return value


def _hash(x: int, y: int, depth: int, biome_key: str, surface: str,
          stream: int) -> int:
    """Deterministic hash for one tile/stream; no RNG is consumed."""
    value = (
        x * 374761393
        + y * 668265263
        + depth * 2246822519
        + _BIOME_SALT.get(biome_key, 0xC001) * 3266489917
        + _SURFACE_SALT.get(surface, 0xF100) * 668265263
        + stream * 1442695041
    )
    return _mix(value)


def _unit(hashed: int) -> float:
    """Hash -> float in [0, 1)."""
    return (hashed >> 8) / float(1 << 24)


def depth_wear(depth: int) -> float:
    """Weathering 0..1 for a 1-based depth (clamped below at 1).

    Wear rises monotonically with the descent: each two-floor
    biome band is a little more weathered than the last, the
    second floor of a band slightly more than the first, capped
    so endless descent stays readable instead of getting busy.
    """
    depth = max(1, depth)
    band = (depth - 1) // 2
    within_band = (depth - 1) % 2
    return min(0.88, band * 0.06 + within_band * 0.03)


def texture_density(depth: int, surface: str) -> float:
    """Probability a tile of ``surface`` carries a primary decal.

    Floors carry more dressing than walls (walls already read as
    raised blocks), and both rise with :func:`depth_wear` to a
    hard cap. Unknown surfaces get the floor density.
    """
    wear = depth_wear(depth)
    if surface == SURFACE_FLOOR:
        return min(_MAX_FLOOR_DENSITY, 0.32 + 0.14 * wear)
    return min(_MAX_WALL_DENSITY, 0.24 + 0.12 * wear)


def secondary_chance(depth: int) -> float:
    """Probability a decorated tile also gets a small second decal."""
    return min(_MAX_SECONDARY_CHANCE, 0.14 + 0.16 * depth_wear(depth))


def decal_kinds(biome_key: str) -> tuple[str, str]:
    """(primary, secondary) decal kinds for a biome key."""
    return _KINDS_BY_BIOME.get(biome_key, _KINDS_BY_BIOME["stone_crypt"])


def decal_accent(kind: str, palette: str = "default") -> Color:
    """Accent color for a decal kind in a palette.

    Unknown kinds get the neutral crack stone. The renderer
    blends this over the (already lit/dimmed) tile color, so
    torch falloff, biome tint, and memory dimming carry through.
    """
    if palette == "colorblind":
        return _ACCENTS_COLORBLIND.get(kind, _ACCENTS_COLORBLIND[KIND_CRACK])
    return _ACCENTS.get(kind, _ACCENTS[KIND_CRACK])


def _anchor(hashed: int, surface: str, *, secondary: bool) -> tuple[float, float]:
    """Edge-biased anchor fractions, clear of the tile centre.

    One axis sits in an edge band (0.14-0.30 or 0.70-0.86) and
    the other ranges wider, so decals hug corners/edges where
    they read as wear on the stone rather than an object on it.
    Wall fronts keep anchors left of the shaded side strip and
    below the top-face lip; secondaries sit in the opposite
    corner region from primaries by construction of their hash.
    """
    if surface == SURFACE_WALL_FRONT:
        # Base corners of the front face: below the top-face lip,
        # left of the shaded side strip, and clear of the centre
        # column where a decorative wall torch hangs. The
        # secondary mirrors to the opposite base corner.
        left_side = hashed & 1 == 0
        anchor_x = 0.15 + 0.13 * _unit(_mix(hashed ^ 0xA11CE))
        if not left_side:
            anchor_x += 0.42
        anchor_y = 0.70 + 0.15 * _unit(_mix(hashed ^ 0xB0B5))
        if secondary:
            anchor_x = 0.85 - anchor_x
        return (round(anchor_x, 4), round(anchor_y, 4))
    edge_first = hashed & 1 == 0
    low = (hashed >> 1) & 1 == 0
    edge = 0.14 + 0.16 * _unit(_mix(hashed ^ 0xA11CE))
    if not low:
        edge = 1.0 - edge
    wide = 0.16 + 0.68 * _unit(_mix(hashed ^ 0xB0B5))
    anchor_x, anchor_y = (edge, wide) if edge_first else (wide, edge)
    if secondary:
        anchor_x = 1.0 - anchor_x
        anchor_y = 1.0 - anchor_y
    return (round(anchor_x, 4), round(anchor_y, 4))


@lru_cache(maxsize=8192)
def tile_decals(
    x: int,
    y: int,
    *,
    biome_key: str,
    depth: int,
    surface: str = SURFACE_FLOOR,
) -> tuple[TileDecal, ...]:
    """Decals for one tile: 0, 1, or (rarely) 2, deterministically.

    A pure function of ``(x, y, biome_key, depth, surface)`` —
    cached because every explored tile re-resolves each frame.
    The primary decal is the biome signature kind; a secondary,
    when present, is generic wear (rubble in the crypt, cracks
    elsewhere) at the opposite corner, smaller and fainter.
    """
    depth = max(1, depth)
    if surface not in SURFACES:
        surface = SURFACE_FLOOR
    primary_kind, secondary_kind = decal_kinds(biome_key)
    roll = _unit(_hash(x, y, depth, biome_key, surface, 0))
    if roll >= texture_density(depth, surface):
        return ()
    wear = depth_wear(depth)
    hashed = _hash(x, y, depth, biome_key, surface, 1)
    anchor_x, anchor_y = _anchor(hashed, surface, secondary=False)
    # Scale tier: mostly small/medium; large only as depth wear
    # grows, so shallow floors stay lightly dressed.
    scale_roll = _unit(_hash(x, y, depth, biome_key, surface, 2))
    if scale_roll < 0.45 - 0.25 * wear:
        scale = 1
    elif scale_roll < 0.88 - 0.10 * wear:
        scale = 2
    else:
        scale = 3
    strength = 0.34 + 0.30 * _unit(
        _hash(x, y, depth, biome_key, surface, 3)
    ) + 0.10 * wear
    decals = [
        TileDecal(
            kind=primary_kind,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
            variant=hashed % 4,
            scale=scale,
            strength=round(min(0.74, strength), 4),
        )
    ]
    second_roll = _unit(_hash(x, y, depth, biome_key, surface, 4))
    if second_roll < secondary_chance(depth):
        hashed2 = _hash(x, y, depth, biome_key, surface, 5)
        anchor2_x, anchor2_y = _anchor(hashed2, surface, secondary=True)
        decals.append(
            TileDecal(
                kind=secondary_kind,
                anchor_x=anchor2_x,
                anchor_y=anchor2_y,
                variant=hashed2 % 4,
                scale=1,
                strength=round(
                    0.26
                    + 0.18 * _unit(_hash(x, y, depth, biome_key, surface, 6)),
                    4,
                ),
            )
        )
    return tuple(decals)
