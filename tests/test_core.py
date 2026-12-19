"""Tests for the headless core: map generation, pathfinding, combat."""

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.map_gen import FLOOR, WALL, generate_dungeon, is_walkable
from aetherfall.core.pathfinding import astar


def test_dungeon_generation_is_deterministic():
    grid_a, rooms_a = generate_dungeon(seed=42)
    grid_b, rooms_b = generate_dungeon(seed=42)
    assert grid_a == grid_b
    assert rooms_a == rooms_b
    assert len(rooms_a) > 1


def test_dungeon_has_floor_and_walls():
    grid, rooms = generate_dungeon(seed=42)
    tiles = {tile for row in grid for tile in row}
    assert tiles == {FLOOR, WALL}
    for room in rooms:
        assert is_walkable(grid, *room.center)


def test_all_rooms_are_reachable():
    grid, rooms = generate_dungeon(seed=7)
    start = rooms[0].center
    for room in rooms[1:]:
        assert astar(grid, start, room.center), f"no path to {room}"


def test_astar_finds_shortest_path():
    grid = [
        [FLOOR, FLOOR, FLOOR],
        [WALL, WALL, FLOOR],
        [FLOOR, FLOOR, FLOOR],
    ]
    path = astar(grid, (0, 0), (0, 2))
    assert path[0] == (0, 0)
    assert path[-1] == (0, 2)
    assert len(path) == 7  # forced around the wall


def test_astar_returns_empty_when_goal_is_walled_off():
    grid = [
        [FLOOR, WALL, FLOOR],
        [FLOOR, WALL, FLOOR],
        [FLOOR, WALL, FLOOR],
    ]
    assert astar(grid, (0, 0), (2, 0)) == []
    assert astar(grid, (0, 0), (1, 0)) == []  # goal inside a wall


def make_fighter(name="Hero", hp=40, attack=8, defense=2):
    return Fighter(
        name=name, hp=hp, max_hp=hp, attack=attack, defense=defense, speed=10
    )


def test_combat_damage_is_reduced_by_defense():
    attacker = make_fighter(attack=8)
    defender = make_fighter(name="Golem", hp=30, defense=3)
    message = resolve_attack(attacker, defender)
    assert defender.hp == 25
    assert "5 damage" in message


def test_combat_damage_has_minimum_of_one():
    attacker = make_fighter(attack=2)
    defender = make_fighter(name="Golem", hp=30, defense=10)
    resolve_attack(attacker, defender)
    assert defender.hp == 29


def test_combat_can_defeat_defender():
    attacker = make_fighter(attack=50)
    defender = make_fighter(name="Goblin", hp=10, defense=0)
    message = resolve_attack(attacker, defender)
    assert defender.hp == 0
    assert not defender.is_alive
    assert "defeated" in message
