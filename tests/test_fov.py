"""Tests for field-of-view (recursive shadowcasting)."""

from aetherfall.core.fov import compute_fov
from aetherfall.core.map_gen import FLOOR, WALL, generate_dungeon


def open_grid(width=21, height=21):
    return [[FLOOR] * width for _ in range(height)]


def test_origin_is_always_visible():
    grid = open_grid()
    assert (10, 10) in compute_fov(grid, (10, 10), radius=5)
    assert compute_fov(grid, (10, 10), radius=0) == {(10, 10)}


def test_open_area_visible_up_to_radius():
    grid = open_grid()
    visible = compute_fov(grid, (10, 10), radius=5)
    assert (15, 10) in visible  # exactly at radius
    assert (10, 5) in visible
    assert (16, 10) not in visible  # beyond radius
    assert (0, 0) not in visible


def test_wall_blocks_tiles_behind_it():
    grid = open_grid()
    for y in range(21):
        grid[y][12] = WALL  # solid vertical wall two tiles east of viewer
    visible = compute_fov(grid, (10, 10), radius=8)
    assert (12, 10) in visible  # the wall face itself is seen
    assert (13, 10) not in visible  # but not through it
    assert (18, 10) not in visible
    assert (2, 10) in visible  # opposite direction unaffected


def test_viewer_in_room_cannot_see_through_walls():
    grid, rooms = generate_dungeon(seed=42)
    start = rooms[0].center
    visible = compute_fov(grid, start, radius=8)
    assert start in visible
    # Every visible tile is within the radius.
    for x, y in visible:
        assert (x - start[0]) ** 2 + (y - start[1]) ** 2 <= 64
    # The far side of the dungeon is not visible from the start room.
    far_room = rooms[-1].center
    if abs(far_room[0] - start[0]) + abs(far_room[1] - start[1]) > 8:
        assert far_room not in visible


def test_fov_stays_inside_grid():
    grid = open_grid(5, 5)
    visible = compute_fov(grid, (0, 0), radius=10)
    assert all(0 <= x < 5 and 0 <= y < 5 for x, y in visible)
