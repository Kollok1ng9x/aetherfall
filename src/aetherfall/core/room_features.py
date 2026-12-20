"""Room variety: pillars, an open vault alcove, and biome decor.

Headless placement rules, applied by the game layer *after* every
spawn (enemies/items/traps/shrines/doors) with their own RNG streams
(level seed + 8/+9/+10), so a seed's layout and spawns are exactly
what they were before this feature — only previously-empty floor
gains character:

* **Pillars** are solid cover in larger rooms: the tile becomes
  ``WALL`` in the grid, so movement, field of view, ranged line of
  sight, and enemy pathfinding all treat it as solid with no
  special cases (the locked-door trick). A pillar is only kept if
  every floor tile reachable before it is still reachable after
  it, so pillars can never seal off the stairs, loot, or a room.
* **The vault** is the open counterpart of the locked-door alcove:
  a 2x2 dead-end chamber carved into wall beside a room, holding
  one bonus item. By construction its only floor neighbour outside
  the chamber is the room tile it faces, so it is never a shortcut
  and never gates progress.
* **Decor** is walkable, non-hazardous biome dressing (puddles,
  ember cracks, ice, crystals, rubble): presentation only, never
  on a claimed tile, and named in the help overlay so it is never
  mistaken for a trap or hazard.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import FLOOR, WALL, Grid, Room

Point = tuple[int, int]

_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))

# Decor kind per biome key (core/biomes.py). Every kind is drawn
# with a distinct shape, never by color alone.
DECOR_BY_BIOME: dict[str, str] = {
    "stone_crypt": "rubble",
    "mossy_depths": "puddle",
    "ember_halls": "ember_crack",
    "frost_vault": "ice_patch",
    "aether_deep": "crystal",
}
DECOR_KINDS = frozenset(DECOR_BY_BIOME.values())

DECOR_NAMES: dict[str, str] = {
    "rubble": "rubble",
    "puddle": "shallow puddles",
    "ember_crack": "glowing ember cracks",
    "ice_patch": "ice patches",
    "crystal": "aether crystals",
}

PILLAR_ROOM_CHANCE = 0.55
PILLAR_MIN_ROOM = 6
VAULT_CHANCE = 0.45
DECOR_MAX_TILES = 10


@dataclass(frozen=True)
class Vault:
    """A carved 2x2 treasure chamber and its loot tile."""

    tiles: tuple[Point, ...]
    loot: Point
    entry: Point  # the pre-existing room tile the vault faces


def reachable_floor(grid: Grid, start: Point) -> set[Point]:
    """Every floor tile reachable from ``start`` (4-directional)."""
    if not (0 <= start[1] < len(grid) and 0 <= start[0] < len(grid[0])):
        return set()
    if grid[start[1]][start[0]] != FLOOR:
        return set()
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for dx, dy in _DIRECTIONS:
            nxt = (x + dx, y + dy)
            if (
                nxt not in seen
                and 0 <= nxt[1] < len(grid)
                and 0 <= nxt[0] < len(grid[nxt[1]])
                and grid[nxt[1]][nxt[0]] == FLOOR
            ):
                seen.add(nxt)
                stack.append(nxt)
    return seen


def _pillar_patterns(room: Room) -> list[tuple[Point, ...]]:
    """Symmetric interior pillar layouts for a large enough room."""
    xs = (room.x + 2, room.x + room.width - 3)
    ys = (room.y + 2, room.y + room.height - 3)
    corners = tuple((x, y) for y in ys for x in xs)
    return [
        corners,  # four, one near each corner
        (corners[0], corners[3]),  # diagonal pair
        (corners[1], corners[2]),  # other diagonal
        ((xs[0], room.center[1]), (xs[1], room.center[1])),  # flanking
    ]


def place_pillars(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    occupied: set[Point],
    start: Point,
) -> set[Point]:
    """Solid pillars in some large rooms; mutates ``grid`` to WALL.

    ``occupied`` tiles (hero, stairs, spawns, doors, shrines) are
    never claimed, the hero's spawn room stays clear, and each
    pillar must preserve full reachability from ``start``.
    """
    rng = random.Random(seed)
    baseline = reachable_floor(grid, start)
    pillars: set[Point] = set()
    for room in rooms[1:]:
        if room.width < PILLAR_MIN_ROOM or room.height < PILLAR_MIN_ROOM:
            continue
        if rng.random() >= PILLAR_ROOM_CHANCE:
            continue
        pattern = rng.choice(_pillar_patterns(room))
        # Whole pattern or none: a half-pattern reads as a mistake.
        if any(
            position in occupied
            or position in pillars
            or grid[position[1]][position[0]] != FLOOR
            for position in pattern
        ):
            continue
        for position in pattern:
            x, y = position
            grid[y][x] = WALL
            if baseline - pillars - {position} <= reachable_floor(
                grid, start
            ):
                pillars.add(position)
            else:
                grid[y][x] = FLOOR  # would disconnect something
    return pillars


def vault_candidates(
    grid: Grid, rooms: list[Room]
) -> list[tuple[tuple[Point, ...], Point]]:
    """Legal (2x2 tiles, entry) vault placements, sorted.

    The block is all wall with a one-tile grid margin, exactly one
    external neighbour is floor, and that neighbour belongs to a
    room beyond the hero's spawn room.
    """
    height = len(grid)
    width = len(grid[0]) if grid else 0
    room_tiles = {
        (x, y)
        for room in rooms[1:]
        for y in range(room.y, room.y + room.height)
        for x in range(room.x, room.x + room.width)
        if grid[y][x] == FLOOR
    }
    candidates: list[tuple[tuple[Point, ...], Point]] = []
    for top in range(1, height - 2):
        for left in range(1, width - 2):
            tiles = (
                (left, top),
                (left + 1, top),
                (left, top + 1),
                (left + 1, top + 1),
            )
            if any(grid[y][x] != WALL for x, y in tiles):
                continue
            external = {
                (x + dx, y + dy)
                for x, y in tiles
                for dx, dy in _DIRECTIONS
            } - set(tiles)
            floor_neighbors = [
                tile for tile in external if grid[tile[1]][tile[0]] == FLOOR
            ]
            if len(floor_neighbors) == 1 and floor_neighbors[0] in room_tiles:
                candidates.append((tiles, floor_neighbors[0]))
    return candidates


def place_vault(
    grid: Grid, rooms: list[Room], *, seed: int
) -> Vault | None:
    """Carve one open vault alcove (sometimes); mutates ``grid``."""
    rng = random.Random(seed)
    if rng.random() >= VAULT_CHANCE:
        return None
    candidates = vault_candidates(grid, rooms)
    if not candidates:
        return None
    tiles, entry = rng.choice(candidates)
    for x, y in tiles:
        grid[y][x] = FLOOR
    loot = max(
        tiles,
        key=lambda tile: abs(tile[0] - entry[0]) + abs(tile[1] - entry[1]),
    )
    return Vault(tiles=tiles, loot=loot, entry=entry)


def place_decor(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    biome_key: str,
    occupied: set[Point],
) -> dict[Point, str]:
    """Walkable biome decor clusters on unclaimed room floor."""
    kind = DECOR_BY_BIOME.get(biome_key)
    if kind is None or not rooms:
        return {}
    rng = random.Random(seed)
    decor: dict[Point, str] = {}
    room_tiles = [
        [
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if grid[y][x] == FLOOR and (x, y) not in occupied
        ]
        for room in rooms
    ]
    room_tiles = [tiles for tiles in room_tiles if tiles]
    if not room_tiles:
        return {}
    for _cluster in range(rng.randint(2, 4)):
        tiles = rng.choice(room_tiles)
        frontier = [rng.choice(tiles)]
        target = rng.randint(2, 4)
        grown = 0
        while frontier and grown < target and len(decor) < DECOR_MAX_TILES:
            position = frontier.pop(rng.randrange(len(frontier)))
            if position in decor or position in occupied:
                continue
            if grid[position[1]][position[0]] != FLOOR:
                continue
            decor[position] = kind
            grown += 1
            frontier.extend(
                (position[0] + dx, position[1] + dy)
                for dx, dy in _DIRECTIONS
                if (position[0] + dx, position[1] + dy) in tiles
            )
    return decor
