"""Room dressing: rugs, wall banners, and floor patches.

Pure and headless (no pygame import), like the rest of ``core/``.
This is the room-scale layer above the per-tile decals in
``core/tile_texture.py`` and the single-tile clusters in
``core/room_features.py``: a woven rug centred in some larger
rooms, cloth banners hanging on the north wall's front face, and
one larger worn patch (puddle, rubble, ash, frost, aether) pooled
on a room's floor. ``room_decor_render.py`` draws what
:func:`room_decor` resolves, right after the tiles and under the
vignette, entities, and telegraphs.

Presentation only, by construction:

* No RNG stream is consumed and nothing is saved — placement is an
  integer hash of the level seed, room geometry, biome, and depth,
  so a seed's layout, spawns, items, traps, and saves can never
  shift because of dressing, and the same floor always dresses
  the same. (The caller passes the level seed, so each floor of a
  run dresses differently.)
* Rugs and patches only ever cover floor tiles and banners only
  hang on a wall tile with floor below it (the extruded front
  face); tiles the caller claims — stairs, shrines, doors, wall
  torches, existing decor — are excluded, so dressing never
  competes with a marker or glyph. Everything draws under
  entities and telegraphs at capped strength, so the readable
  grid, fighters, and warnings always win.
* Every biome has a distinct rug *pattern*, banner *emblem*, and
  patch *shape* (diamond / leaf / chevron / snowflake / star),
  so the theme never reads by color alone; the colorblind palette
  additionally remaps the cloth hues, and the biome is named in
  the log/help by the caller. The shapes fallback and the
  high-contrast palette skip dressing entirely.
* Wear rises slowly with depth (``tile_texture.depth_wear``):
  rugs fray at the corners, banners tear, and floor patches get
  a little more common — all hard-capped, so deep floors look
  older without ever getting busy.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from aetherfall.core.map_gen import (
    FLOOR,
    WALL,
    Grid,
    Room,
    grid_fingerprint,
)
from aetherfall.core.tile_texture import depth_wear

Color = tuple[int, int, int]
Point = tuple[int, int]

# Rug motif / banner emblem per biome: one shape family each, so
# pattern + emblem + patch shape agree and none is color-coded.
PATTERN_DIAMOND = "diamond"  # Stone Crypt
PATTERN_LEAF = "leaf"  # Mossy Depths
PATTERN_CHEVRON = "chevron"  # Ember Halls
PATTERN_SNOWFLAKE = "snowflake"  # Frost Vault
PATTERN_STAR = "star"  # Aether Deep
PATTERNS = (
    PATTERN_DIAMOND,
    PATTERN_LEAF,
    PATTERN_CHEVRON,
    PATTERN_SNOWFLAKE,
    PATTERN_STAR,
)

# Larger pooled floor patches. The crypt alternates rubble/crack
# and the frost vault frost/meltwater by hash; the rest are fixed.
PATCH_RUBBLE = "rubble_patch"
PATCH_CRACK = "crack_patch"
PATCH_PUDDLE = "puddle_patch"
PATCH_ASH = "ash_patch"
PATCH_FROST = "frost_patch"
PATCH_AETHER = "aether_patch"
PATCH_KINDS = (
    PATCH_RUBBLE,
    PATCH_CRACK,
    PATCH_PUDDLE,
    PATCH_ASH,
    PATCH_FROST,
    PATCH_AETHER,
)

_PATTERN_BY_BIOME: dict[str, str] = {
    "stone_crypt": PATTERN_DIAMOND,
    "mossy_depths": PATTERN_LEAF,
    "ember_halls": PATTERN_CHEVRON,
    "frost_vault": PATTERN_SNOWFLAKE,
    "aether_deep": PATTERN_STAR,
    # The Verdant Deep weaves the moss's leaf into its rugs;
    # its cloth colors below are what set the wing apart.
    "verdant_deep": PATTERN_LEAF,
}
_PATCHES_BY_BIOME: dict[str, tuple[str, ...]] = {
    "stone_crypt": (PATCH_RUBBLE, PATCH_CRACK),
    "mossy_depths": (PATCH_PUDDLE,),
    "ember_halls": (PATCH_ASH,),
    "frost_vault": (PATCH_FROST, PATCH_PUDDLE),
    "aether_deep": (PATCH_AETHER,),
    "verdant_deep": (PATCH_PUDDLE,),
}

# Cloth (rug field / banner body) and trim (border / emblem) per
# biome. Deliberately dark and desaturated: dressing sits under
# fighters and markers, so it must lose every contrast contest.
# The colorblind set is Okabe-Ito inspired and differs in
# brightness as well as hue; shape carries identity regardless.
_CLOTH: dict[str, tuple[Color, Color]] = {
    "stone_crypt": ((74, 52, 66), (150, 128, 96)),
    "mossy_depths": ((44, 66, 48), (120, 150, 96)),
    "ember_halls": ((82, 46, 38), (176, 116, 64)),
    "frost_vault": ((48, 62, 84), (140, 176, 204)),
    "aether_deep": ((60, 46, 86), (150, 122, 196)),
    "verdant_deep": ((36, 60, 50), (104, 158, 116)),
}
_CLOTH_COLORBLIND: dict[str, tuple[Color, Color]] = {
    "stone_crypt": ((70, 60, 96), (210, 180, 110)),
    "mossy_depths": ((0, 92, 84), (140, 200, 170)),
    "ember_halls": ((120, 66, 20), (230, 159, 0)),
    "frost_vault": ((30, 80, 130), (86, 180, 233)),
    "aether_deep": ((110, 50, 96), (230, 140, 190)),
    "verdant_deep": ((0, 96, 104), (140, 205, 185)),
}

# Patch accent per kind (renderer blends at capped strength).
_PATCH_ACCENTS: dict[str, Color] = {
    PATCH_RUBBLE: (150, 145, 160),
    PATCH_CRACK: (70, 68, 86),
    PATCH_PUDDLE: (70, 110, 150),
    PATCH_ASH: (96, 88, 84),
    PATCH_FROST: (170, 220, 250),
    PATCH_AETHER: (150, 110, 220),
}
_PATCH_ACCENTS_COLORBLIND: dict[str, Color] = {
    PATCH_RUBBLE: (165, 170, 185),
    PATCH_CRACK: (84, 92, 116),
    PATCH_PUDDLE: (40, 120, 190),
    PATCH_ASH: (140, 128, 110),
    PATCH_FROST: (86, 180, 233),
    PATCH_AETHER: (230, 140, 190),
}

# Density caps: dressing is an accent, never wallpaper. At most
# one rug and one patch per room, two banners in a wide room, and
# a floor-wide patch ceiling however many rooms rolled one.
RUG_MIN_ROOM = 5  # both dimensions; smaller rooms stay bare
RUG_CHANCE = 0.55
RUG_SPAWN_CHANCE = 0.85  # the entrance room usually feels kept
BANNER_CHANCE = 0.6
BANNER_WIDE_ROOM = 8  # width at which a second banner may hang
PATCH_MAX_PER_FLOOR = 8
PATCH_MAX_TILES = 5

# Strength caps (renderer alpha/255): well under opaque, so tile
# texture, lighting, and anything drawn above stay dominant.
MAX_RUG_STRENGTH = 0.62
MAX_BANNER_STRENGTH = 0.78
MAX_PATCH_STRENGTH = 0.5

_BIOME_SALT = {
    "stone_crypt": 0xD001,
    "mossy_depths": 0xD002,
    "ember_halls": 0xD003,
    "frost_vault": 0xD004,
    "aether_deep": 0xD005,
    "verdant_deep": 0xD006,
}


@dataclass(frozen=True)
class Rug:
    """A woven rug: tile rect, motif, and frayed (missing) tiles.

    ``tiles`` is the rect clipped to unclaimed floor, so pillars
    and stairs punch clean holes instead of being carpeted over.
    ``frayed`` tiles are worn away with depth and drawn as bare
    floor. ``variant`` (0..3) flips the motif phase.
    """

    x: int
    y: int
    width: int
    height: int
    pattern: str
    variant: int
    tiles: tuple[Point, ...]
    frayed: tuple[Point, ...]
    strength: float


@dataclass(frozen=True)
class Banner:
    """Cloth banner on a wall tile's front face (floor below it).

    ``torn`` banners (more common deeper) lose a bottom corner.
    """

    position: Point
    emblem: str
    variant: int
    torn: bool
    strength: float


@dataclass(frozen=True)
class FloorPatch:
    """One pooled patch of worn floor, 2..5 connected tiles."""

    kind: str
    tiles: tuple[Point, ...]
    variant: int
    strength: float


@dataclass(frozen=True)
class RoomDecor:
    """All dressing for one floor, in room order."""

    rugs: tuple[Rug, ...] = ()
    banners: tuple[Banner, ...] = ()
    patches: tuple[FloorPatch, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.rugs or self.banners or self.patches)


def _mix(value: int) -> int:
    """32-bit integer avalanche (murmur-style finalizer)."""
    value &= 0xFFFFFFFF
    value ^= value >> 16
    value = (value * 0x7FEB352D) & 0xFFFFFFFF
    value ^= value >> 15
    value = (value * 0x846CA68B) & 0xFFFFFFFF
    value ^= value >> 16
    return value


def _hash(seed: int, room: Room, biome_key: str, depth: int,
          stream: int) -> int:
    """Deterministic hash for one room/stream; no RNG is consumed."""
    value = (
        seed * 2654435761
        + room.x * 374761393
        + room.y * 668265263
        + room.width * 2246822519
        + room.height * 3266489917
        + depth * 1442695041
        + _BIOME_SALT.get(biome_key, 0xD001) * 668265263
        + stream * 1597334677
    )
    return _mix(value)


def _unit(hashed: int) -> float:
    """Hash -> float in [0, 1)."""
    return (hashed >> 8) / float(1 << 24)


def pattern_for_biome(biome_key: str) -> str:
    """Rug motif / banner emblem shape for a biome key."""
    return _PATTERN_BY_BIOME.get(biome_key, PATTERN_DIAMOND)


def patch_kinds(biome_key: str) -> tuple[str, ...]:
    """Floor-patch kinds a biome pools (hash picks among them)."""
    return _PATCHES_BY_BIOME.get(biome_key, _PATCHES_BY_BIOME["stone_crypt"])


def cloth_colors(biome_key: str, palette: str = "default") -> tuple[Color, Color]:
    """(cloth, trim) colors for rugs/banners in a palette."""
    table = _CLOTH_COLORBLIND if palette == "colorblind" else _CLOTH
    return table.get(biome_key, table["stone_crypt"])


def patch_accent(kind: str, palette: str = "default") -> Color:
    """Accent color for a floor-patch kind in a palette."""
    table = (
        _PATCH_ACCENTS_COLORBLIND if palette == "colorblind"
        else _PATCH_ACCENTS
    )
    return table.get(kind, table[PATCH_RUBBLE])


def patch_chance(depth: int) -> float:
    """Probability a room pools a floor patch; rises with wear."""
    return min(0.62, 0.34 + 0.30 * depth_wear(depth))


def _is_floor(grid: Grid, x: int, y: int) -> bool:
    return 0 <= y < len(grid) and 0 <= x < len(grid[y]) and grid[y][x] == FLOOR


def _rug_for_room(
    grid: Grid,
    room: Room,
    *,
    seed: int,
    biome_key: str,
    depth: int,
    spawn_room: bool,
    excluded: frozenset[Point],
) -> Rug | None:
    if room.width < RUG_MIN_ROOM or room.height < RUG_MIN_ROOM:
        return None
    chance = RUG_SPAWN_CHANCE if spawn_room else RUG_CHANCE
    if _unit(_hash(seed, room, biome_key, depth, 0)) >= chance:
        return None
    # Inset one tile from the walls (corridor mouths stay bare),
    # then shrink a little by hash so rugs are not all room-sized.
    shrink_x = _hash(seed, room, biome_key, depth, 1) % 2
    shrink_y = _hash(seed, room, biome_key, depth, 2) % 2
    width = room.width - 2 - shrink_x
    height = room.height - 2 - shrink_y
    if width < 3 or height < 3:
        return None
    x = room.x + 1 + (room.width - 2 - width) // 2
    y = room.y + 1 + (room.height - 2 - height) // 2
    tiles = tuple(
        (tx, ty)
        for ty in range(y, y + height)
        for tx in range(x, x + width)
        if _is_floor(grid, tx, ty) and (tx, ty) not in excluded
    )
    if len(tiles) < 6:
        return None
    # Fray: corner/edge tiles wear away as depth wear grows.
    wear = depth_wear(depth)
    frayed = []
    for tx, ty in tiles:
        on_edge = tx in (x, x + width - 1) or ty in (y, y + height - 1)
        if not on_edge:
            continue
        roll = _unit(_mix(
            _hash(seed, room, biome_key, depth, 3) ^ (tx * 73856093)
            ^ (ty * 19349663)
        ))
        if roll < 0.35 * wear:
            frayed.append((tx, ty))
    if len(tiles) - len(frayed) < 6:
        frayed = []
    strength = 0.48 + 0.14 * _unit(_hash(seed, room, biome_key, depth, 4))
    return Rug(
        x=x,
        y=y,
        width=width,
        height=height,
        pattern=pattern_for_biome(biome_key),
        variant=_hash(seed, room, biome_key, depth, 5) % 4,
        tiles=tiles,
        frayed=tuple(frayed),
        strength=round(min(MAX_RUG_STRENGTH, strength), 4),
    )


def _banners_for_room(
    grid: Grid,
    room: Room,
    *,
    seed: int,
    biome_key: str,
    depth: int,
    excluded: frozenset[Point],
) -> tuple[Banner, ...]:
    if _unit(_hash(seed, room, biome_key, depth, 10)) >= BANNER_CHANCE:
        return ()
    # North wall front faces: wall tile with room floor below it,
    # clear of corners, doors, and wall torches (caller-excluded).
    candidates = [
        x
        for x in range(room.x + 1, room.x + room.width - 1)
        if 0 <= room.y - 1 < len(grid)
        and 0 <= x < len(grid[room.y - 1])
        and grid[room.y - 1][x] == WALL
        and _is_floor(grid, x, room.y)
        and (x, room.y - 1) not in excluded
    ]
    if not candidates:
        return ()
    # Hash-ranked picks, kept at least 3 tiles apart so a pair
    # reads as a deliberate hanging, not a row of laundry.
    ranked = sorted(
        candidates,
        key=lambda x: _mix(
            _hash(seed, room, biome_key, depth, 11) ^ (x * 73856093)
        ),
    )
    want = 2 if room.width >= BANNER_WIDE_ROOM else 1
    picked: list[int] = []
    for x in ranked:
        if all(abs(x - other) >= 3 for other in picked):
            picked.append(x)
        if len(picked) >= want:
            break
    wear = depth_wear(depth)
    banners = []
    for x in sorted(picked):
        hashed = _mix(
            _hash(seed, room, biome_key, depth, 12) ^ (x * 19349663)
        )
        banners.append(Banner(
            position=(x, room.y - 1),
            emblem=pattern_for_biome(biome_key),
            variant=hashed % 4,
            torn=_unit(hashed) < 0.15 + 0.45 * wear,
            strength=round(
                min(
                    MAX_BANNER_STRENGTH,
                    0.66 + 0.12 * _unit(_mix(hashed ^ 0xBEEF)),
                ),
                4,
            ),
        ))
    return tuple(banners)


def _patch_for_room(
    grid: Grid,
    room: Room,
    *,
    seed: int,
    biome_key: str,
    depth: int,
    excluded: frozenset[Point],
    rug_tiles: frozenset[Point],
) -> FloorPatch | None:
    if _unit(_hash(seed, room, biome_key, depth, 20)) >= patch_chance(depth):
        return None
    # Pool on bare room floor: never on a rug (cloth over cloth
    # muddles both) and never on a claimed tile.
    bare = [
        (x, y)
        for y in range(room.y, room.y + room.height)
        for x in range(room.x, room.x + room.width)
        if _is_floor(grid, x, y)
        and (x, y) not in excluded
        and (x, y) not in rug_tiles
    ]
    if len(bare) < 2:
        return None
    bare_set = set(bare)
    hashed = _hash(seed, room, biome_key, depth, 21)
    start = bare[hashed % len(bare)]
    target = 2 + hashed % (PATCH_MAX_TILES - 1)
    # Deterministic flood: neighbours join in hash order, so the
    # blob is connected and identical every frame.
    tiles = [start]
    frontier = [start]
    while frontier and len(tiles) < target:
        cx, cy = frontier.pop(0)
        neighbours = [
            (cx + dx, cy + dy)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if (cx + dx, cy + dy) in bare_set
            and (cx + dx, cy + dy) not in tiles
        ]
        neighbours.sort(
            key=lambda p: _mix(hashed ^ (p[0] * 73856093) ^ (p[1] * 19349663))
        )
        for position in neighbours:
            if len(tiles) >= target:
                break
            tiles.append(position)
            frontier.append(position)
    if len(tiles) < 2:
        return None
    kinds = patch_kinds(biome_key)
    return FloorPatch(
        kind=kinds[_hash(seed, room, biome_key, depth, 22) % len(kinds)],
        tiles=tuple(sorted(tiles)),
        variant=_hash(seed, room, biome_key, depth, 23) % 4,
        strength=round(
            min(
                MAX_PATCH_STRENGTH,
                0.34 + 0.16 * _unit(_hash(seed, room, biome_key, depth, 24)),
            ),
            4,
        ),
    )


def room_decor(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    biome_key: str,
    depth: int,
    excluded: frozenset[Point] = frozenset(),
) -> RoomDecor:
    """All room dressing for a floor, deterministically.

    A pure function of ``(grid, rooms, seed, biome_key, depth,
    excluded)``; it consumes no RNG stream and needs no save
    field. ``excluded`` is every tile already claimed by
    something that must stay readable (stairs, shrines, doors,
    wall torches, single-tile decor); rugs/patches avoid those
    floor tiles and banners avoid those wall tiles. Resolved
    once per floor behind a fingerprint cache (perf pass 2):
    the renderer asks every frame, the answer only changes
    with the floor.
    """
    return _room_decor_cached(
        grid_fingerprint(grid),
        tuple((room.x, room.y, room.width, room.height) for room in rooms),
        seed, biome_key, depth, frozenset(excluded),
    )


@lru_cache(maxsize=32)
def _room_decor_cached(
    grid, room_rects, seed, biome_key, depth, excluded
) -> RoomDecor:
    rooms = [Room(*rect) for rect in room_rects]
    depth = max(1, depth)
    rugs: list[Rug] = []
    banners: list[Banner] = []
    patches: list[FloorPatch] = []
    for index, room in enumerate(rooms):
        rug = _rug_for_room(
            grid, room, seed=seed, biome_key=biome_key, depth=depth,
            spawn_room=index == 0, excluded=excluded,
        )
        if rug is not None:
            rugs.append(rug)
        banners.extend(_banners_for_room(
            grid, room, seed=seed, biome_key=biome_key, depth=depth,
            excluded=excluded,
        ))
        if len(patches) < PATCH_MAX_PER_FLOOR:
            patch = _patch_for_room(
                grid, room, seed=seed, biome_key=biome_key, depth=depth,
                excluded=excluded,
                rug_tiles=frozenset(rug.tiles) if rug else frozenset(),
            )
            if patch is not None:
                patches.append(patch)
    return RoomDecor(
        rugs=tuple(rugs), banners=tuple(banners), patches=tuple(patches)
    )
