"""Locked doors guarding a loot alcove (headless placement rules).

From level 2 a floor may contain one locked door. The door is carved
into a wall beside a room (never the hero's spawn room) with a
one-tile alcove behind it holding loot; a brass key is guaranteed to
spawn on the reachable part of the floor (the game layer plans it).

The construction is what makes the fairness invariant hold by
design rather than by search:

* The door tile stays ``WALL`` in the grid while locked, so field of
  view, ranged line of sight, and enemy pathfinding all treat it as
  solid with no special cases. Unlocking flips it to ``FLOOR``.
* The alcove is newly carved floor whose only non-wall neighbor is
  the door, and the door's only floor neighbors are the room tile it
  faces and the alcove. The alcove is therefore a dead end: it can
  never be a shortcut, and removing it (or never unlocking) cannot
  disconnect any original tile — the stairs stay reachable without
  the key, always.
* Placement is deterministic: candidates are collected in sorted
  order and shuffled with the floor's door RNG stream (level seed
  + 5, after enemies/items/traps/elites), so the same seed and level
  always produce the same door. A floor with no legal candidate
  simply has no door (and no key or loot is spawned for it).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import FLOOR, WALL, Grid, Room

Point = tuple[int, int]

# Locked doors start appearing on this dungeon level.
DOOR_MIN_LEVEL = 2

_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass
class LockedDoor:
    """One locked door and the loot alcove behind it."""

    position: Point
    alcove: Point
    locked: bool = True


def _neighbors(position: Point) -> list[Point]:
    return [
        (position[0] + dx, position[1] + dy) for dx, dy in _DIRECTIONS
    ]


def _is_wall(grid: Grid, position: Point) -> bool:
    x, y = position
    return (
        0 <= y < len(grid)
        and 0 <= x < len(grid[y])
        and grid[y][x] == WALL
    )


def door_candidates(
    grid: Grid, rooms: list[Room]
) -> list[tuple[Point, Point]]:
    """Every legal (door, alcove) pair, in sorted deterministic order.

    A candidate faces a room beyond the hero's spawn room: the door
    is a wall tile adjacent to that room, the alcove is the next tile
    in the same direction, and every other neighbor of both tiles is
    wall (see module docstring for why that guarantees fairness).
    The alcove keeps a one-tile margin from the grid edge.
    """
    candidates: set[tuple[Point, Point]] = set()
    height = len(grid)
    width = len(grid[0]) if grid else 0
    for room in rooms[1:]:
        room_tiles = {
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if grid[y][x] == FLOOR
        }
        for entry in room_tiles:
            for dx, dy in _DIRECTIONS:
                door = (entry[0] + dx, entry[1] + dy)
                alcove = (door[0] + dx, door[1] + dy)
                if not _is_wall(grid, door) or not _is_wall(grid, alcove):
                    continue
                if not (1 <= alcove[0] < width - 1):
                    continue
                if not (1 <= alcove[1] < height - 1):
                    continue
                door_walls = [
                    neighbor
                    for neighbor in _neighbors(door)
                    if neighbor not in (entry, alcove)
                ]
                alcove_walls = [
                    neighbor
                    for neighbor in _neighbors(alcove)
                    if neighbor != door
                ]
                if all(_is_wall(grid, tile) for tile in door_walls) and all(
                    _is_wall(grid, tile) for tile in alcove_walls
                ):
                    candidates.add((door, alcove))
    return sorted(candidates)


def place_locked_door(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
) -> LockedDoor | None:
    """Carve one locked-door alcove into ``grid``, or return None.

    Mutates the grid: the alcove becomes floor; the door tile stays
    wall until :func:`unlock_door`. Call before spawning enemies,
    items, and traps so nothing else claims the alcove (spawns only
    use room tiles, but the loot item is placed by the caller).
    """
    if level < DOOR_MIN_LEVEL or len(rooms) < 2:
        return None
    candidates = door_candidates(grid, rooms)
    if not candidates:
        return None
    rng = random.Random(seed)
    door_position, alcove = rng.choice(candidates)
    grid[alcove[1]][alcove[0]] = FLOOR
    return LockedDoor(position=door_position, alcove=alcove)


def unlock_door(grid: Grid, door: LockedDoor) -> bool:
    """Open ``door``: its tile becomes walkable floor. False if open."""
    if not door.locked:
        return False
    door.locked = False
    grid[door.position[1]][door.position[0]] = FLOOR
    return True


def door_at(
    doors: list[LockedDoor], position: Point
) -> LockedDoor | None:
    for door in doors:
        if door.position == position:
            return door
    return None
