"""Map generation variety: cave / ring arena / corridor maze floors.

Every layout shares the classic contract — spawn in ``rooms[0]``,
stairs in ``rooms[-1]`` at ``(x + 1, y + 1)``, non-overlapping
zones, wall border, and every floor tile reachable from the spawn —
so enemies, items, traps, shrines, doors, pillars, vaults, and
decor keep working without layout special cases.
"""

import copy
import os
from collections import deque

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from aetherfall.core.map_gen import (
    FLOOR,
    LAYOUT_ANNOUNCEMENTS,
    LAYOUT_CLASSIC,
    LAYOUTS,
    WALL,
    generate_dungeon,
    layout_for_level,
)
from aetherfall.core.pathfinding import astar
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game

VARIANTS = ("cave", "ring", "maze")
# Seeds whose level-2 floor rolls each layout (level seed = seed + 7919).
LAYOUT_SEEDS = {"classic": 0, "cave": 2, "maze": 8, "ring": 25}


def reachable(grid, start):
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (x + dx, y + dy)
            if (
                nxt not in seen
                and 0 <= nxt[1] < len(grid)
                and 0 <= nxt[0] < len(grid[nxt[1]])
                and grid[nxt[1]][nxt[0]] == FLOOR
            ):
                seen.add(nxt)
                queue.append(nxt)
    return seen


def floor_tiles(grid):
    return {
        (x, y)
        for y, row in enumerate(grid)
        for x, tile in enumerate(row)
        if tile == FLOOR
    }


def game_at(seed, level):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


@pytest.mark.parametrize("layout", LAYOUTS)
def test_layout_generation_is_deterministic(layout):
    grid_a, rooms_a = generate_dungeon(seed=9153, layout=layout)
    grid_b, rooms_b = generate_dungeon(seed=9153, layout=layout)
    assert grid_a == grid_b
    assert rooms_a == rooms_b
    assert len(rooms_a) >= 4


def test_classic_layout_is_the_default_and_unchanged():
    # The default call must stay byte-identical to the classic
    # generator: level 1 and every classic roll depend on it.
    for seed in (42, 1234, 9153):
        assert generate_dungeon(seed=seed) == generate_dungeon(
            seed=seed, layout=LAYOUT_CLASSIC
        )


def test_unknown_layout_is_rejected():
    with pytest.raises(ValueError, match="unknown layout"):
        generate_dungeon(seed=1, layout="spiral")


@pytest.mark.parametrize("layout", VARIANTS)
def test_variant_contract_over_many_seeds(layout):
    for seed in range(40):
        grid, rooms = generate_dungeon(
            seed=seed * 7919 + 1234, layout=layout
        )
        assert len(grid) == 28
        assert all(len(row) == 44 for row in grid)
        # Wall border, spawn/stairs tiles are floor.
        assert all(tile == WALL for tile in grid[0])
        assert all(tile == WALL for tile in grid[-1])
        assert all(row[0] == WALL and row[-1] == WALL for row in grid)
        spawn = rooms[0].center
        stairs = (rooms[-1].x + 1, rooms[-1].y + 1)
        assert grid[spawn[1]][spawn[0]] == FLOOR
        assert grid[stairs[1]][stairs[0]] == FLOOR
        for room in rooms:
            assert grid[room.center[1]][room.center[0]] == FLOOR
            # Every zone holds enough floor to spawn into.
            zone_floor = sum(
                grid[y][x] == FLOOR
                for y in range(room.y, room.y + room.height)
                for x in range(room.x, room.x + room.width)
            )
            assert zone_floor >= 6
        # Zones never overlap (one-tile gap, like classic rooms).
        for index, room in enumerate(rooms):
            for other in rooms[index + 1 :]:
                assert not room.intersects(other)
        # The strong guarantee: every floor tile is reachable.
        assert reachable(grid, spawn) == floor_tiles(grid)
        assert astar(grid, spawn, stairs)
        # Floor area stays in a playable band near classic's.
        assert 220 <= len(floor_tiles(grid)) <= 520


@pytest.mark.parametrize("layout", VARIANTS)
def test_variant_spans_the_floor(layout):
    for seed in range(25):
        grid, _rooms = generate_dungeon(
            seed=seed * 7919 + 1234, layout=layout
        )
        tiles = floor_tiles(grid)
        span_x = max(x for x, _y in tiles) - min(x for x, _y in tiles) + 1
        span_y = max(y for _x, y in tiles) - min(y for _x, y in tiles) + 1
        assert span_x >= 30
        assert span_y >= 18


def test_layouts_actually_differ():
    grids = {
        layout: generate_dungeon(seed=9153, layout=layout)[0]
        for layout in LAYOUTS
    }
    layouts = list(grids)
    for index, layout in enumerate(layouts):
        for other in layouts[index + 1 :]:
            assert grids[layout] != grids[other]


def test_small_grids_fall_back_to_classic():
    for layout in VARIANTS:
        assert generate_dungeon(
            width=20, height=14, seed=7, layout=layout
        ) == generate_dungeon(width=20, height=14, seed=7)


def test_level_one_is_always_classic():
    for seed in range(300):
        assert layout_for_level(seed, 1) == LAYOUT_CLASSIC


def test_layout_roll_is_deterministic_and_mixed():
    counts = {layout: 0 for layout in LAYOUTS}
    total = 0
    for seed in range(400):
        for level in (2, 3, 4, 6, 7, 8, 9):
            level_seed = seed + (level - 1) * 7919
            layout = layout_for_level(level_seed, level)
            assert layout == layout_for_level(level_seed, level)
            counts[layout] += 1
            total += 1
    # Classic stays the plurality; every variant shows up often.
    assert counts[LAYOUT_CLASSIC] / total > 0.35
    for layout in VARIANTS:
        assert counts[layout] / total > 0.08


def test_boss_floors_favor_the_ring_arena():
    counts = {layout: 0 for layout in LAYOUTS}
    for seed in range(400):
        counts[layout_for_level(seed + 4 * 7919, 5)] += 1
    assert counts["ring"] > counts[LAYOUT_CLASSIC]
    assert counts["cave"] == 0
    assert counts["maze"] == 0


@pytest.mark.parametrize("layout,seed", LAYOUT_SEEDS.items())
def test_game_floor_rolls_the_named_layout(layout, seed):
    game = game_at(seed, 2)
    assert game.floor_layout == layout
    assert game.player.position == game.rooms[0].center
    assert game.stairs == (game.rooms[-1].x + 1, game.rooms[-1].y + 1)
    # Everything is reachable except a locked door's loot alcove,
    # which is sealed by design until the brass key opens it.
    alcoves = {door.alcove for door in game.doors if door.locked}
    assert reachable(game.grid, game.player.position) >= {
        game.stairs,
        *(enemy.position for enemy in game.enemies),
        *(item.position for item in game.items),
    } - alcoves
    assert game.enemies
    assert game.items


def test_boss_floor_ring_arena_hosts_the_boss():
    game = game_at(0, 5)
    assert game.floor_layout == "ring"
    boss = game.living_boss()
    assert boss is not None
    last = game.rooms[-1]
    assert last.x <= boss.position[0] < last.x + last.width
    assert last.y <= boss.position[1] < last.y + last.height


def test_descend_announces_the_layout():
    game = Game(seed=LAYOUT_SEEDS["cave"])
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.floor_layout == "cave"
    assert LAYOUT_ANNOUNCEMENTS["cave"] in game.log


def test_help_names_the_layout():
    game = game_at(LAYOUT_SEEDS["maze"], 2)
    assert any("layout: Maze" in line for line in game.help_lines())


def test_floor_layout_save_round_trip():
    game = game_at(LAYOUT_SEEDS["ring"], 2)
    data = game.to_save_data()
    assert data["floor_layout"] == "ring"
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.floor_layout == "ring"
    assert loaded.grid == game.grid
    assert loaded.rooms == game.rooms


def test_old_save_without_layout_loads_as_classic():
    game = Game(seed=42)
    data = game.to_save_data()
    del data["floor_layout"]
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.floor_layout == LAYOUT_CLASSIC


def test_corrupt_floor_layout_is_rejected():
    game = Game(seed=42)
    for bad in ("spiral", 7, ["cave"], None):
        data = game.to_save_data()
        data["floor_layout"] = bad
        with pytest.raises(SaveError, match="floor_layout"):
            Game.from_save_data(copy.deepcopy(data))


def test_tutorial_floor_is_classic():
    game = Game(seed=2, tutorial=True)
    assert game.floor_layout == LAYOUT_CLASSIC
