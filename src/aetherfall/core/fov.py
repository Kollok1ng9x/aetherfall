"""Field-of-view computation (recursive shadowcasting).

Given a dungeon grid and a viewer position, :func:`compute_fov` returns the
set of tiles the viewer can currently see. Walls block sight but are
themselves visible, so the player sees the face of a wall, not through it.

The algorithm is the classic recursive shadowcasting used by many
roguelikes: the area around the viewer is split into eight octants, and
each octant is scanned row by row while tracking the angular span that is
still lit. When a wall is found it casts a shadow over the tiles behind it.
"""

from __future__ import annotations

from aetherfall.core.map_gen import FLOOR, Grid

Point = tuple[int, int]

# Octant transform multipliers (xx, xy, yx, yy), one row per octant.
_OCTANTS = (
    (1, 0, 0, 1),
    (0, 1, 1, 0),
    (0, -1, 1, 0),
    (-1, 0, 0, 1),
    (-1, 0, 0, -1),
    (0, -1, -1, 0),
    (0, 1, -1, 0),
    (1, 0, 0, -1),
)


def _is_opaque(grid: Grid, x: int, y: int) -> bool:
    """Return True if tile (x, y) blocks sight (walls and out of bounds)."""
    if not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
        return True
    return grid[y][x] != FLOOR


def compute_fov(grid: Grid, origin: Point, radius: int = 8) -> set[Point]:
    """Return the set of tiles visible from ``origin`` within ``radius``.

    The origin tile is always included. Tiles beyond ``radius`` (Euclidean
    distance) are never included, even with a clear line of sight.
    """
    visible: set[Point] = {origin}
    if radius <= 0:
        return visible
    for xx, xy, yx, yy in _OCTANTS:
        _cast_light(grid, origin, radius, 1, 1.0, 0.0, xx, xy, yx, yy, visible)
    return visible


def _cast_light(
    grid: Grid,
    origin: Point,
    radius: int,
    row: int,
    start_slope: float,
    end_slope: float,
    xx: int,
    xy: int,
    yx: int,
    yy: int,
    visible: set[Point],
) -> None:
    """Scan one octant, recursing into the lit span behind each wall."""
    if start_slope < end_slope:
        return
    radius_squared = radius * radius
    for distance in range(row, radius + 1):
        dx = -distance - 1
        dy = -distance
        blocked = False
        new_start_slope = start_slope
        while dx <= 0:
            dx += 1
            x = origin[0] + dx * xx + dy * xy
            y = origin[1] + dx * yx + dy * yy
            left_slope = (dx - 0.5) / (dy + 0.5)
            right_slope = (dx + 0.5) / (dy - 0.5)
            if start_slope < right_slope:
                continue
            if end_slope > left_slope:
                break
            if dx * dx + dy * dy <= radius_squared and _in_bounds(grid, x, y):
                visible.add((x, y))
            if blocked:
                if _is_opaque(grid, x, y):
                    new_start_slope = right_slope
                    continue
                blocked = False
                start_slope = new_start_slope
            elif _is_opaque(grid, x, y) and distance < radius:
                blocked = True
                _cast_light(
                    grid,
                    origin,
                    radius,
                    distance + 1,
                    start_slope,
                    left_slope,
                    xx,
                    xy,
                    yx,
                    yy,
                    visible,
                )
                new_start_slope = right_slope
        if blocked:
            break


def _in_bounds(grid: Grid, x: int, y: int) -> bool:
    return 0 <= y < len(grid) and 0 <= x < len(grid[y])
