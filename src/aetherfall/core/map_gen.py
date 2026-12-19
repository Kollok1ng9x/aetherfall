"""Seeded procedural dungeon generation.

The dungeon is a grid of tiles: ``FLOOR`` (0) is walkable, ``WALL`` (1) is
not. Generation is fully deterministic for a given seed so tests (and bug
reports) can reproduce a layout exactly.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

FLOOR = 0
WALL = 1

Grid = list[list[int]]


@dataclass(frozen=True)
class Room:
    """An axis-aligned rectangular room carved into the grid."""

    x: int
    y: int
    width: int
    height: int

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def intersects(self, other: Room) -> bool:
        return (
            self.x <= other.x + other.width
            and other.x <= self.x + self.width
            and self.y <= other.y + other.height
            and other.y <= self.y + self.height
        )


def _carve_room(grid: Grid, room: Room) -> None:
    for y in range(room.y, room.y + room.height):
        for x in range(room.x, room.x + room.width):
            grid[y][x] = FLOOR


def _carve_corridor(
    grid: Grid, start: tuple[int, int], end: tuple[int, int], rng: random.Random
) -> None:
    """Carve an L-shaped corridor between two points."""
    x1, y1 = start
    x2, y2 = end
    if rng.random() < 0.5:
        _carve_horizontal(grid, x1, x2, y1)
        _carve_vertical(grid, y1, y2, x2)
    else:
        _carve_vertical(grid, y1, y2, x1)
        _carve_horizontal(grid, x1, x2, y2)


def _carve_horizontal(grid: Grid, x1: int, x2: int, y: int) -> None:
    for x in range(min(x1, x2), max(x1, x2) + 1):
        grid[y][x] = FLOOR


def _carve_vertical(grid: Grid, y1: int, y2: int, x: int) -> None:
    for y in range(min(y1, y2), max(y1, y2) + 1):
        grid[y][x] = FLOOR


def generate_dungeon(
    width: int = 44,
    height: int = 28,
    seed: int = 42,
    max_rooms: int = 12,
    min_room_size: int = 4,
    max_room_size: int = 9,
) -> tuple[Grid, list[Room]]:
    """Generate a dungeon grid and the list of rooms carved into it.

    Rooms never overlap (with a one-tile gap) and consecutive rooms are
    joined by corridors, so every room is reachable from every other.
    """
    rng = random.Random(seed)
    grid: Grid = [[WALL] * width for _ in range(height)]
    rooms: list[Room] = []

    for _ in range(max_rooms):
        room_width = rng.randint(min_room_size, max_room_size)
        room_height = rng.randint(min_room_size, max_room_size)
        x = rng.randint(1, width - room_width - 1)
        y = rng.randint(1, height - room_height - 1)
        room = Room(x=x, y=y, width=room_width, height=room_height)
        if any(room.intersects(existing) for existing in rooms):
            continue
        _carve_room(grid, room)
        if rooms:
            _carve_corridor(grid, rooms[-1].center, room.center, rng)
        rooms.append(room)

    return grid, rooms


def is_walkable(grid: Grid, x: int, y: int) -> bool:
    """Return True if tile (x, y) is inside the grid and is floor."""
    if not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
        return False
    return grid[y][x] == FLOOR
