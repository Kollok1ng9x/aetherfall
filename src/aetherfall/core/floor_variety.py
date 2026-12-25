"""Floor variety 2: runners, mosaics, drains, and bones.

Pure and headless (no pygame import), like the rest of ``core/``.
This is the second floor-dressing layer, beside the room-scale
rugs/banners/patches in ``core/room_decor.py`` and the per-tile
decals in ``core/tile_texture.py``:

* **Runner rugs** — narrow one-tile woven strips laid along a
  room's long axis (the wide centred rugs stay room_decor's),
  with striped long edges and fringe at both ends.
* **Mosaic medallions** — a 3x3 checkerboard inlay with the
  biome's motif at its centre, tiles chipping away with depth.
* **Drain grates** — a recessed iron grate set against a wall:
  root-choked in the Mossy Depths, slag-rimmed in the Ember
  Halls, ice-rimmed in the Frost Vault, rune-ticked in the
  Aether Deep, plain riveted iron in the Stone Crypt.
* **Bone piles** — a skull, rib arcs, and long bones scattered
  in a corner; mossy, charred, frost-pale, or aether-tinged by
  biome, and more common the deeper the floor.

``floor_variety_render.py`` draws what :func:`floor_variety`
resolves, right after the room dressing and under the vignette,
entities, and telegraphs.

Presentation only, by construction:

* No RNG stream is consumed and nothing is saved — placement is
  an integer hash of the level seed, room geometry, biome, and
  depth, so a seed's layout, spawns, items, traps, and saves
  can never shift because of dressing, and the same floor
  always dresses the same.
* Everything sits on unclaimed floor tiles: the caller excludes
  stairs, shrines, doors, wall torches, existing decor, and the
  room-decor rugs/patches, and the four kinds here never overlap
  each other, so dressing never competes with a marker or glyph.
  All of it draws under entities and telegraphs at capped
  strength, so the readable grid always wins.
* Identity is shape-led, never color alone: runners are strips,
  mosaics are checkerboards with the biome motif, drains are
  barred squares, bones are skull-and-ribs. The colorblind
  palette additionally remaps the hues; the shapes fallback and
  the high-contrast palette skip the layer entirely.
* Wear rises slowly with depth (``tile_texture.depth_wear``):
  mosaic tiles chip out, runners fray, and bones accumulate —
  all hard-capped, so deep floors look older, never busy.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.map_gen import FLOOR, WALL, Grid, Room
from aetherfall.core.room_decor import pattern_for_biome
from aetherfall.core.tile_texture import depth_wear

Color = tuple[int, int, int]
Point = tuple[int, int]

# The four kinds. ``kind`` on each element repeats its family so
# renderers/tests can switch on one field.
KIND_RUNNER = "runner"
KIND_MOSAIC = "mosaic"
KIND_DRAIN = "drain"
KIND_BONES = "bones"
KINDS = (KIND_RUNNER, KIND_MOSAIC, KIND_DRAIN, KIND_BONES)

# Per-biome, per-room chances (before depth wear). Each biome
# leans into its own story: the crypt keeps its dead and its
# mosaics, the mossy depths need drains, the ember halls char
# their bones and melt their grates, the frost vault preserves
# everything, and the aether deep inlays more than it buries.
_CHANCES: dict[str, dict[str, float]] = {
    "stone_crypt": {
        KIND_RUNNER: 0.34, KIND_MOSAIC: 0.30,
        KIND_DRAIN: 0.30, KIND_BONES: 0.42,
    },
    "mossy_depths": {
        KIND_RUNNER: 0.26, KIND_MOSAIC: 0.16,
        KIND_DRAIN: 0.52, KIND_BONES: 0.30,
    },
    "ember_halls": {
        KIND_RUNNER: 0.30, KIND_MOSAIC: 0.22,
        KIND_DRAIN: 0.40, KIND_BONES: 0.36,
    },
    "frost_vault": {
        KIND_RUNNER: 0.38, KIND_MOSAIC: 0.34,
        KIND_DRAIN: 0.34, KIND_BONES: 0.38,
    },
    "aether_deep": {
        KIND_RUNNER: 0.30, KIND_MOSAIC: 0.44,
        KIND_DRAIN: 0.26, KIND_BONES: 0.24,
    },
}

# Density caps per floor: dressing is an accent, never wallpaper.
RUNNER_MAX_PER_FLOOR = 3
MOSAIC_MAX_PER_FLOOR = 2
DRAIN_MAX_PER_FLOOR = 4
BONES_MAX_PER_FLOOR = 5
_CAPS = {
    KIND_RUNNER: RUNNER_MAX_PER_FLOOR,
    KIND_MOSAIC: MOSAIC_MAX_PER_FLOOR,
    KIND_DRAIN: DRAIN_MAX_PER_FLOOR,
    KIND_BONES: BONES_MAX_PER_FLOOR,
}

RUNNER_MIN_LENGTH = 3
RUNNER_MAX_LENGTH = 6
MOSAIC_SIZE = 3  # 3x3 medallion; centre carries the motif

# Strength caps (renderer alpha/255): well under opaque, so tile
# texture, lighting, and anything drawn above stay dominant.
# Bones/drains are small dark/pale details, so they may sit a
# little stronger than the broad cloth/stone fields.
MAX_RUNNER_STRENGTH = 0.55
MAX_MOSAIC_STRENGTH = 0.60
MAX_DRAIN_STRENGTH = 0.72
MAX_BONES_STRENGTH = 0.78

_BIOME_SALT = {
    "stone_crypt": 0xF001,
    "mossy_depths": 0xF002,
    "ember_halls": 0xF003,
    "frost_vault": 0xF004,
    "aether_deep": 0xF005,
}

# Mosaic stone (dark checker / light checker) per biome. Kept
# muted: an inlay under fighters must lose every contrast
# contest. The colorblind set is Okabe-Ito inspired and differs
# in brightness as well as hue; the checker + motif carry it.
_MOSAIC: dict[str, tuple[Color, Color]] = {
    "stone_crypt": ((58, 56, 72), (138, 130, 118)),
    "mossy_depths": ((40, 64, 48), (116, 146, 104)),
    "ember_halls": ((74, 44, 36), (162, 108, 66)),
    "frost_vault": ((44, 62, 88), (142, 182, 210)),
    "aether_deep": ((56, 44, 84), (146, 118, 192)),
}
_MOSAIC_COLORBLIND: dict[str, tuple[Color, Color]] = {
    "stone_crypt": ((62, 58, 92), (204, 178, 112)),
    "mossy_depths": ((0, 88, 80), (138, 198, 168)),
    "ember_halls": ((116, 62, 18), (228, 158, 0)),
    "frost_vault": ((28, 76, 126), (86, 180, 233)),
    "aether_deep": ((104, 46, 92), (228, 138, 188)),
}

# Drain iron (frame / recess) — near-neutral everywhere; the
# biome detail (roots, slag, ice, runes) is drawn from the
# accent table below, shape-coded in the renderer.
_DRAIN: tuple[Color, Color] = ((96, 98, 108), (26, 27, 34))
_DRAIN_COLORBLIND: tuple[Color, Color] = ((110, 116, 132), (22, 26, 40))

# Bone (pale / shadow) per biome: crypt ivory, moss-stained,
# ember-charred, frost-bleached, aether-tinged.
_BONE: dict[str, tuple[Color, Color]] = {
    "stone_crypt": ((206, 198, 178), (120, 112, 96)),
    "mossy_depths": ((186, 196, 168), (96, 118, 88)),
    "ember_halls": ((168, 150, 138), (74, 62, 58)),
    "frost_vault": ((222, 230, 238), (128, 150, 172)),
    "aether_deep": ((204, 192, 226), (118, 100, 152)),
}
_BONE_COLORBLIND: dict[str, tuple[Color, Color]] = {
    "stone_crypt": ((226, 214, 172), (128, 116, 84)),
    "mossy_depths": ((196, 224, 196), (0, 110, 96)),
    "ember_halls": ((216, 188, 150), (120, 66, 20)),
    "frost_vault": ((226, 238, 250), (86, 150, 210)),
    "aether_deep": ((228, 202, 232), (140, 70, 140)),
}

# Biome accent for drain detail / mosaic grout highlights.
_ACCENT: dict[str, Color] = {
    "stone_crypt": (150, 140, 120),
    "mossy_depths": (92, 156, 96),
    "ember_halls": (222, 122, 54),
    "frost_vault": (168, 220, 250),
    "aether_deep": (176, 132, 242),
}
_ACCENT_COLORBLIND: dict[str, Color] = {
    "stone_crypt": (210, 180, 110),
    "mossy_depths": (0, 170, 140),
    "ember_halls": (230, 159, 0),
    "frost_vault": (86, 180, 233),
    "aether_deep": (230, 140, 190),
}


@dataclass(frozen=True)
class Runner:
    """A one-tile-wide woven strip along a room's long axis.

    ``tiles`` runs end to end in order; ``horizontal`` says which
    way the strip lies. ``frayed`` end tiles wear away with
    depth and draw as bare floor. ``variant`` (0..3) flips the
    stripe phase.
    """

    kind: str
    tiles: tuple[Point, ...]
    horizontal: bool
    pattern: str
    variant: int
    frayed: tuple[Point, ...]
    strength: float


@dataclass(frozen=True)
class Mosaic:
    """A 3x3 checkerboard medallion; centre carries the motif.

    ``tiles`` is the inlay clipped to unclaimed floor and
    ``missing`` the chipped-out tiles (more with depth), drawn
    as bare floor. ``center`` always survives so the motif
    reads even on a worn medallion.
    """

    kind: str
    center: Point
    tiles: tuple[Point, ...]
    missing: tuple[Point, ...]
    pattern: str
    variant: int
    strength: float


@dataclass(frozen=True)
class FloorDetail:
    """One single-tile detail: a drain grate or a bone pile.

    ``variant`` (0..3) picks the bar count / scatter layout so
    repeats on one floor do not stamp identically.
    """

    kind: str
    position: Point
    variant: int
    strength: float


@dataclass(frozen=True)
class FloorVariety:
    """All second-layer dressing for one floor, in room order."""

    runners: tuple[Runner, ...] = ()
    mosaics: tuple[Mosaic, ...] = ()
    drains: tuple[FloorDetail, ...] = ()
    bones: tuple[FloorDetail, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.runners or self.mosaics or self.drains or self.bones)

    def tiles(self) -> frozenset[Point]:
        """Every floor tile this layer claims (for overlap tests)."""
        claimed: set[Point] = set()
        for runner in self.runners:
            claimed.update(runner.tiles)
        for mosaic in self.mosaics:
            claimed.update(mosaic.tiles)
        for detail in (*self.drains, *self.bones):
            claimed.add(detail.position)
        return frozenset(claimed)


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
        + _BIOME_SALT.get(biome_key, 0xF001) * 668265263
        + stream * 1597334677
    )
    return _mix(value)


def _unit(hashed: int) -> float:
    """Hash -> float in [0, 1)."""
    return (hashed >> 8) / float(1 << 24)


def kind_chance(biome_key: str, kind: str, depth: int) -> float:
    """Per-room chance for one kind; bones gather with depth.

    Runners/mosaics are kept furnishings, so they thin out a
    little as wear rises; drains are infrastructure and hold
    steady; the dead accumulate. All hard-capped.
    """
    base = _CHANCES.get(biome_key, _CHANCES["stone_crypt"]).get(kind, 0.0)
    wear = depth_wear(max(1, depth))
    if kind == KIND_BONES:
        return min(0.72, base + 0.34 * wear)
    if kind in (KIND_RUNNER, KIND_MOSAIC):
        return max(0.08, base - 0.10 * wear)
    return base


def mosaic_colors(biome_key: str, palette: str = "default") -> tuple[Color, Color]:
    """(dark checker, light checker) for mosaics in a palette."""
    table = _MOSAIC_COLORBLIND if palette == "colorblind" else _MOSAIC
    return table.get(biome_key, table["stone_crypt"])


def drain_colors(palette: str = "default") -> tuple[Color, Color]:
    """(iron frame, dark recess) for drain grates in a palette."""
    return _DRAIN_COLORBLIND if palette == "colorblind" else _DRAIN


def bone_colors(biome_key: str, palette: str = "default") -> tuple[Color, Color]:
    """(pale bone, bone shadow) for bone piles in a palette."""
    table = _BONE_COLORBLIND if palette == "colorblind" else _BONE
    return table.get(biome_key, table["stone_crypt"])


def accent_color(biome_key: str, palette: str = "default") -> Color:
    """Biome accent for drain detail in a palette."""
    table = _ACCENT_COLORBLIND if palette == "colorblind" else _ACCENT
    return table.get(biome_key, table["stone_crypt"])


def _is_floor(grid: Grid, x: int, y: int) -> bool:
    return 0 <= y < len(grid) and 0 <= x < len(grid[y]) and grid[y][x] == FLOOR


def _wall_neighbours(grid: Grid, x: int, y: int) -> int:
    """How many cardinal neighbours are wall (or off-grid)."""
    count = 0
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = x + dx, y + dy
        if not (0 <= ny < len(grid) and 0 <= nx < len(grid[ny])) or grid[ny][nx] == WALL:
            count += 1
    return count


def _runner_for_room(
    grid: Grid,
    room: Room,
    *,
    seed: int,
    biome_key: str,
    depth: int,
    claimed: frozenset[Point],
) -> Runner | None:
    if _unit(_hash(seed, room, biome_key, depth, 0)) >= kind_chance(
        biome_key, KIND_RUNNER, depth
    ):
        return None
    horizontal = room.width >= room.height
    long_side = room.width if horizontal else room.height
    short_side = room.height if horizontal else room.width
    if long_side < RUNNER_MIN_LENGTH + 2 or short_side < 3:
        return None
    hashed = _hash(seed, room, biome_key, depth, 1)
    length = min(
        RUNNER_MAX_LENGTH,
        RUNNER_MIN_LENGTH + hashed % (RUNNER_MAX_LENGTH - RUNNER_MIN_LENGTH + 1),
        long_side - 2,
    )
    # Candidate lanes across the short axis (inset from walls),
    # hash-ranked; the first lane whose whole strip is unclaimed
    # floor wins, so a runner never runs under a marker or rug.
    lanes = list(range(1, short_side - 1))
    lanes.sort(key=lambda lane: _mix(hashed ^ (lane * 73856093)))
    start_max = long_side - 1 - length
    for lane in lanes:
        for start in range(1, start_max + 1):
            tiles = tuple(
                (room.x + start + step, room.y + lane)
                if horizontal
                else (room.x + lane, room.y + start + step)
                for step in range(length)
            )
            if all(
                _is_floor(grid, x, y) and (x, y) not in claimed
                for x, y in tiles
            ):
                wear = depth_wear(depth)
                frayed = tuple(
                    tile for tile in (tiles[0], tiles[-1])
                    if _unit(_mix(
                        hashed ^ (tile[0] * 73856093) ^ (tile[1] * 19349663)
                    )) < 0.45 * wear
                )
                if len(tiles) - len(frayed) < RUNNER_MIN_LENGTH - 1:
                    frayed = ()
                return Runner(
                    kind=KIND_RUNNER,
                    tiles=tiles,
                    horizontal=horizontal,
                    pattern=pattern_for_biome(biome_key),
                    variant=hashed % 4,
                    frayed=frayed,
                    strength=round(min(
                        MAX_RUNNER_STRENGTH,
                        0.42 + 0.13 * _unit(_hash(seed, room, biome_key, depth, 2)),
                    ), 4),
                )
    return None


def _mosaic_for_room(
    grid: Grid,
    room: Room,
    *,
    seed: int,
    biome_key: str,
    depth: int,
    claimed: frozenset[Point],
) -> Mosaic | None:
    if room.width < MOSAIC_SIZE + 2 or room.height < MOSAIC_SIZE + 2:
        return None
    if _unit(_hash(seed, room, biome_key, depth, 10)) >= kind_chance(
        biome_key, KIND_MOSAIC, depth
    ):
        return None
    hashed = _hash(seed, room, biome_key, depth, 11)
    # Centre near the room centre, jittered by hash, inset so the
    # whole medallion sits inside the room.
    cx = room.x + 2 + hashed % (room.width - 4)
    cy = room.y + 2 + (hashed >> 8) % (room.height - 4)
    tiles = tuple(
        (cx + dx, cy + dy)
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
        if _is_floor(grid, cx + dx, cy + dy)
        and (cx + dx, cy + dy) not in claimed
    )
    if len(tiles) < 7 or (cx, cy) not in tiles:
        return None
    # Chips: non-centre tiles wear out with depth.
    wear = depth_wear(depth)
    missing = tuple(
        tile for tile in tiles
        if tile != (cx, cy)
        and _unit(_mix(hashed ^ (tile[0] * 73856093) ^ (tile[1] * 19349663)))
        < 0.38 * wear
    )
    if len(tiles) - len(missing) < 5:
        missing = ()
    return Mosaic(
        kind=KIND_MOSAIC,
        center=(cx, cy),
        tiles=tiles,
        missing=missing,
        pattern=pattern_for_biome(biome_key),
        variant=hashed % 4,
        strength=round(min(
            MAX_MOSAIC_STRENGTH,
            0.46 + 0.14 * _unit(_hash(seed, room, biome_key, depth, 12)),
        ), 4),
    )


def _detail_for_room(
    grid: Grid,
    room: Room,
    *,
    seed: int,
    biome_key: str,
    depth: int,
    kind: str,
    claimed: frozenset[Point],
) -> FloorDetail | None:
    stream = 20 if kind == KIND_DRAIN else 30
    if _unit(_hash(seed, room, biome_key, depth, stream)) >= kind_chance(
        biome_key, kind, depth
    ):
        return None
    # Drains sit against a wall (water runs to the edge); bones
    # gather in corners. Both prefer wall-adjacent floor, bones
    # more strongly, and neither takes the room's centre tile
    # where fights and markers concentrate.
    centre = (room.x + room.width // 2, room.y + room.height // 2)
    candidates = [
        (x, y)
        for y in range(room.y, room.y + room.height)
        for x in range(room.x, room.x + room.width)
        if _is_floor(grid, x, y)
        and (x, y) not in claimed
        and (x, y) != centre
        and _wall_neighbours(grid, x, y) >= 1
    ]
    if not candidates:
        return None
    hashed = _hash(seed, room, biome_key, depth, stream + 1)
    if kind == KIND_BONES:
        corners = [p for p in candidates if _wall_neighbours(grid, *p) >= 2]
        if corners and _unit(hashed) < 0.75:
            candidates = corners
    position = candidates[
        _mix(hashed ^ 0x5EED) % len(candidates)
    ]
    cap = MAX_DRAIN_STRENGTH if kind == KIND_DRAIN else MAX_BONES_STRENGTH
    base = 0.58 if kind == KIND_DRAIN else 0.62
    return FloorDetail(
        kind=kind,
        position=position,
        variant=hashed % 4,
        strength=round(min(
            cap,
            base + 0.14 * _unit(_hash(seed, room, biome_key, depth, stream + 2)),
        ), 4),
    )


def floor_variety(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    biome_key: str,
    depth: int,
    excluded: frozenset[Point] = frozenset(),
) -> FloorVariety:
    """All second-layer floor dressing, deterministically.

    A pure function of ``(grid, rooms, seed, biome_key, depth,
    excluded)`` — cheap enough to resolve every frame, and it
    consumes no RNG stream and needs no save field. ``excluded``
    is every tile already claimed by something that must stay
    readable (stairs, shrines, doors, wall torches, existing
    decor, room-decor rugs/patches). The spawn room may get a
    runner or mosaic (kept furnishings) but no drain or bones:
    the entrance reads clean.
    """
    depth = max(1, depth)
    claimed = set(excluded)
    runners: list[Runner] = []
    mosaics: list[Mosaic] = []
    drains: list[FloorDetail] = []
    bones: list[FloorDetail] = []
    buckets = {
        KIND_RUNNER: runners,
        KIND_MOSAIC: mosaics,
        KIND_DRAIN: drains,
        KIND_BONES: bones,
    }
    for index, room in enumerate(rooms):
        # Mosaics first (they need the most room), then runners,
        # then the single-tile details fill what is left.
        if len(mosaics) < _CAPS[KIND_MOSAIC]:
            mosaic = _mosaic_for_room(
                grid, room, seed=seed, biome_key=biome_key, depth=depth,
                claimed=frozenset(claimed),
            )
            if mosaic is not None:
                mosaics.append(mosaic)
                claimed.update(mosaic.tiles)
        if len(runners) < _CAPS[KIND_RUNNER]:
            runner = _runner_for_room(
                grid, room, seed=seed, biome_key=biome_key, depth=depth,
                claimed=frozenset(claimed),
            )
            if runner is not None:
                runners.append(runner)
                claimed.update(runner.tiles)
        if index == 0:
            continue  # entrance room: no drains, no dead
        for kind in (KIND_DRAIN, KIND_BONES):
            if len(buckets[kind]) >= _CAPS[kind]:
                continue
            detail = _detail_for_room(
                grid, room, seed=seed, biome_key=biome_key, depth=depth,
                kind=kind, claimed=frozenset(claimed),
            )
            if detail is not None:
                buckets[kind].append(detail)
                claimed.add(detail.position)
    return FloorVariety(
        runners=tuple(runners),
        mosaics=tuple(mosaics),
        drains=tuple(drains),
        bones=tuple(bones),
    )
