"""Ranged-combat geometry: range checks and line of sight.

Movement is four-directional, but arrows travel in straight lines, so range
uses Euclidean distance (matching the field-of-view radius) and sight uses
a grid traversal of the segment between tile centers. A wall tile crossed
by that segment blocks the shot; the shooter's and target's own tiles never
block it. When the segment passes exactly through a grid corner, either
orthogonally adjacent wall blocks the shot, so arrows cannot slip through
the diagonal gap between two walls.
"""

from __future__ import annotations

import math

from aetherfall.core.map_gen import FLOOR, Grid

Point = tuple[int, int]

# Archers need a little room: adjacent targets are a melee problem.
MIN_RANGED_DISTANCE = 2


def distance(a: Point, b: Point) -> float:
    """Euclidean distance between two tile centers."""
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _is_wall(grid: Grid, x: int, y: int) -> bool:
    if not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
        return True
    return grid[y][x] != FLOOR


def has_line_of_sight(grid: Grid, start: Point, end: Point) -> bool:
    """Return True if no wall blocks the segment between tile centers."""
    if start == end:
        return True
    x, y = start
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    step_x = 1 if dx > 0 else -1
    step_y = 1 if dy > 0 else -1

    # Parametric distance to the first vertical/horizontal grid boundary,
    # and between successive boundaries (Amanatides & Woo voxel traversal).
    if dx == 0:
        t_max_x = math.inf
        t_delta_x = math.inf
    else:
        t_max_x = 0.5 / abs(dx)
        t_delta_x = 1.0 / abs(dx)
    if dy == 0:
        t_max_y = math.inf
        t_delta_y = math.inf
    else:
        t_max_y = 0.5 / abs(dy)
        t_delta_y = 1.0 / abs(dy)

    epsilon = 1e-9
    while (x, y) != end:
        if t_max_x < t_max_y - epsilon:
            x += step_x
            t_max_x += t_delta_x
        elif t_max_y < t_max_x - epsilon:
            y += step_y
            t_max_y += t_delta_y
        else:
            # The segment passes through a corner. Either wall sharing
            # that corner blocks the shot; otherwise step diagonally.
            if _is_wall(grid, x + step_x, y) or _is_wall(grid, x, y + step_y):
                return False
            x += step_x
            y += step_y
            t_max_x += t_delta_x
            t_max_y += t_delta_y
        if (x, y) != end and _is_wall(grid, x, y):
            return False
    return True


def can_ranged_attack(
    grid: Grid, start: Point, end: Point, max_range: int
) -> bool:
    """Return True if a shot from ``start`` to ``end`` is legal.

    Legal means: not the same tile, at least ``MIN_RANGED_DISTANCE`` away,
    within ``max_range`` (Euclidean), and with a clear line of sight.
    """
    if max_range < MIN_RANGED_DISTANCE:
        return False
    shot_distance = distance(start, end)
    if shot_distance < MIN_RANGED_DISTANCE or shot_distance > max_range:
        return False
    return has_line_of_sight(grid, start, end)
