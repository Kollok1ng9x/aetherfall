"""Tests for locked doors and keys (#23): placement, unlock, saves."""

import copy
from collections import deque

from aetherfall.core.doors import door_candidates, place_locked_door, unlock_door
from aetherfall.core.map_gen import FLOOR, WALL, generate_dungeon
from aetherfall.core.pathfinding import astar
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, Game


def reachable(grid, start):
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for neighbor in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            nx, ny = neighbor
            if (
                neighbor not in seen
                and 0 <= ny < len(grid)
                and 0 <= nx < len(grid[ny])
                and grid[ny][nx] == FLOOR
            ):
                seen.add(neighbor)
                queue.append(neighbor)
    return seen


def test_door_placement_is_deterministic_and_never_blocks_stairs():
    for seed in range(40):
        for level in (2, 3, 5):
            game = Game(seed=seed)
            game.level = level
            game._generate_level()
            assert len(game.doors) == 1, (seed, level)
            door = game.doors[0]
            assert door.locked
            # Locked door tile is wall; alcove is sealed floor.
            assert game.grid[door.position[1]][door.position[0]] == WALL
            assert game.grid[door.alcove[1]][door.alcove[0]] == FLOOR
            # Stairs and key reachable without unlocking; alcove not.
            seen = reachable(game.grid, game.player.position)
            assert game.stairs in seen
            assert door.alcove not in seen
            keys = [i for i in game.items if i.key == "brass_key"]
            assert len(keys) == 1
            assert keys[0].position in seen
            loot = [i for i in game.items if i.position == door.alcove]
            assert len(loot) == 1
            # Same seed/level reproduces the same door.
            again = Game(seed=seed)
            again.level = level
            again._generate_level()
            assert again.doors[0].position == door.position
            assert again.doors[0].alcove == door.alcove


def test_no_door_on_level_1():
    game = Game(seed=42)
    assert game.level == 1
    assert game.doors == []
    assert not any(item.key == "brass_key" for item in game.items)


def test_place_locked_door_core_rules():
    grid, rooms = generate_dungeon(seed=7)
    assert door_candidates(grid, rooms)
    door = place_locked_door(grid, rooms, seed=99, level=2)
    assert door is not None
    assert grid[door.position[1]][door.position[0]] == WALL
    assert unlock_door(grid, door)
    assert grid[door.position[1]][door.position[0]] == FLOOR
    assert not unlock_door(grid, door)
    grid, rooms = generate_dungeon(seed=7)
    assert place_locked_door(grid, rooms, seed=99, level=1) is None


def _game_beside_door():
    game = Game(seed=42)
    game.level = 2
    game._generate_level()
    door = game.doors[0]
    # Stand on the room tile facing the door.
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        tile = (door.position[0] + dx, door.position[1] + dy)
        if (
            tile != door.alcove
            and game.grid[tile[1]][tile[0]] == FLOOR
        ):
            game.player.position = tile
            return game, door, (-dx, -dy)
    raise AssertionError("door has no entry tile")


def test_locked_door_bump_without_key_spends_no_turn():
    game, door, step = _game_beside_door()
    game.enemies = []
    turns = game.turn_count
    game.player_move(*step)
    assert game.turn_count == turns
    assert door.locked
    assert any("locked door" in m for m in game.log)


def test_key_unlocks_door_and_loot_is_reachable():
    game, door, step = _game_beside_door()
    game.enemies = []
    game.inventory["brass_key"] = 1
    game.player_move(*step)
    assert not door.locked
    assert game.key_count() == 0
    assert game.player.position == door.position
    assert any("unlock the door" in m for m in game.log)
    # Walk into the alcove and pick the loot up.
    dx = door.alcove[0] - door.position[0]
    dy = door.alcove[1] - door.position[1]
    game.player_move(dx, dy)
    assert game.player.position == door.alcove
    assert not any(i.position == door.alcove for i in game.items)


def test_enemies_cannot_path_through_locked_door():
    game, door, _step = _game_beside_door()
    assert astar(game.grid, game.player.position, door.alcove) == []


def test_door_minimap_marker_only_once_explored():
    game, door, _step = _game_beside_door()
    game.explored = {game.player.position}
    assert game.minimap_markers()["doors"] == []
    game.explored.add(door.position)
    assert game.minimap_markers()["doors"] == [(door.position, True)]


def test_door_save_round_trip_and_old_saves_load():
    game, door, _step = _game_beside_door()
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert len(loaded.doors) == 1
    assert loaded.doors[0].position == door.position
    assert loaded.doors[0].locked
    # Older saves have no doors field.
    del data["doors"]
    loaded = Game.from_save_data(data)
    assert loaded.doors == []
    # Unlocked state round-trips too.
    game.inventory["brass_key"] = 1
    dx = door.position[0] - game.player.position[0]
    dy = door.position[1] - game.player.position[1]
    game.player_move(dx, dy)
    loaded = Game.from_save_data(game.to_save_data())
    assert not loaded.doors[0].locked
    assert (
        loaded.grid[door.position[1]][door.position[0]] == FLOOR
    )


def test_grid_dimensions_unchanged_by_door_carving():
    game = Game(seed=3)
    game.level = 4
    game._generate_level()
    assert len(game.grid) == GRID_HEIGHT
    assert all(len(row) == GRID_WIDTH for row in game.grid)
