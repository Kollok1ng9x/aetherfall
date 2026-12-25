"""A* pathfinding over the dungeon grid (4-directional movement)."""

from __future__ import annotations

import heapq

from aetherfall.core.map_gen import Grid, is_walkable

Point = tuple[int, int]


def _heuristic(a: Point, b: Point) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def astar(
    grid: Grid,
    start: Point,
    goal: Point,
    blocked: frozenset[Point] | set[Point] = frozenset(),
) -> list[Point]:
    """Return the shortest path from ``start`` to ``goal``.

    The path includes both endpoints. Returns an empty list when no path
    exists (for example, either endpoint is inside a wall or out of
    bounds, or the goal is walled off). Every tile of a returned path
    is walkable, including the start.
    """
    if not is_walkable(grid, start[0], start[1]):
        return []
    if start == goal:
        return [start]
    if goal in blocked or not is_walkable(grid, goal[0], goal[1]):
        return []

    open_heap: list[tuple[int, int, Point]] = []
    counter = 0
    heapq.heappush(open_heap, (_heuristic(start, goal), counter, start))
    came_from: dict[Point, Point] = {}
    cost_so_far: dict[Point, int] = {start: 0}

    while open_heap:
        _, _, current = heapq.heappop(open_heap)
        if current == goal:
            path = [current]
            while current in came_from:
                current = came_from[current]
                path.append(current)
            path.reverse()
            return path

        cx, cy = current
        for neighbor in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if neighbor in blocked:
                continue
            if not is_walkable(grid, neighbor[0], neighbor[1]):
                continue
            new_cost = cost_so_far[current] + 1
            if neighbor not in cost_so_far or new_cost < cost_so_far[neighbor]:
                cost_so_far[neighbor] = new_cost
                counter += 1
                priority = new_cost + _heuristic(neighbor, goal)
                heapq.heappush(open_heap, (priority, counter, neighbor))
                came_from[neighbor] = current

    return []
