"""Seeded property tests for generation, pathfinding, combat, and saves.

No hypothesis dependency: every "random" case comes from a fixed-seed
``random.Random``, so a failure reproduces exactly from the seed named
in the test. The properties are the invariants the rest of the game
quietly relies on -- every floor tile connected, A* paths shortest and
walkable end to end, HP always inside [0, max_hp], statuses ticking
exactly their duration, and save data either loading into a sane state
or failing with ``SaveError`` (never another exception).
"""

import copy
import itertools
import os
import random
from collections import deque

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.doors import LockedDoor
from aetherfall.core.fov import compute_fov
from aetherfall.core.items import Item
from aetherfall.core.map_gen import FLOOR, WALL, Room, generate_dungeon, is_walkable
from aetherfall.core.pathfinding import astar
from aetherfall.core.ranged import can_ranged_attack, has_line_of_sight
from aetherfall.core.savegame import (
    SaveError,
    door_from_dict,
    door_to_dict,
    fighter_from_dict,
    fighter_to_dict,
    grid_from_rows,
    grid_to_rows,
    item_from_dict,
    item_to_dict,
    shrine_from_dict,
    shrine_to_dict,
    trap_from_dict,
    trap_to_dict,
)
from aetherfall.core.seeds import MAX_SEED, parse_seed
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import (
    StatusEffect,
    apply_status,
    consume_stun,
    cure_negative_statuses,
    get_status,
    tick_statuses,
)
from aetherfall.core.traps import Trap
from aetherfall.main import Game


def _reachable(grid, start):
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for neighbor in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if neighbor not in seen and is_walkable(grid, *neighbor):
                seen.add(neighbor)
                queue.append(neighbor)
    return seen


def _floors(grid):
    return {
        (x, y)
        for y, row in enumerate(grid)
        for x, tile in enumerate(row)
        if tile == FLOOR
    }


# -- dungeon generation -----------------------------------------------------


@pytest.mark.parametrize(
    "width,height,max_rooms,min_size,max_size",
    [(44, 28, 12, 4, 9), (30, 20, 8, 3, 6), (60, 40, 16, 4, 10), (20, 14, 6, 3, 5)],
)
def test_generated_dungeons_are_connected_and_well_formed(
    width, height, max_rooms, min_size, max_size
):
    for seed in range(40):
        grid, rooms = generate_dungeon(
            width=width,
            height=height,
            seed=seed * 7919 + width,
            max_rooms=max_rooms,
            min_room_size=min_size,
            max_room_size=max_size,
        )
        assert len(grid) == height
        assert all(len(row) == width for row in grid)
        assert all(tile in (FLOOR, WALL) for row in grid for tile in row)
        # Solid border: nothing ever spawns or paths off the edge.
        assert all(tile == WALL for tile in grid[0] + grid[-1])
        assert all(row[0] == WALL and row[-1] == WALL for row in grid)
        assert rooms, "a dungeon always has at least the spawn room"
        for room in rooms:
            assert min_size <= room.width <= max_size
            assert min_size <= room.height <= max_size
            assert 1 <= room.x and room.x + room.width < width
            assert 1 <= room.y and room.y + room.height < height
            for y in range(room.y, room.y + room.height):
                for x in range(room.x, room.x + room.width):
                    assert grid[y][x] == FLOOR
        for index, room in enumerate(rooms):
            for other in rooms[index + 1 :]:
                assert not room.intersects(other)
        # The big one: every floor tile is reachable from spawn, so
        # stairs/enemies/items placed on any floor tile can be reached.
        assert _reachable(grid, rooms[0].center) == _floors(grid)


def test_generation_is_deterministic_and_seed_sensitive():
    layouts = set()
    for seed in range(30):
        grid_a, rooms_a = generate_dungeon(seed=seed)
        grid_b, rooms_b = generate_dungeon(seed=seed)
        assert grid_a == grid_b
        assert rooms_a == rooms_b
        layouts.add(tuple(grid_to_rows(grid_a)))
    # Different seeds really do produce different dungeons.
    assert len(layouts) >= 28


@pytest.mark.parametrize(
    "kwargs",
    [
        {"width": 10},  # narrower than the largest room plus border
        {"height": 10},
        {"width": 0},
        {"height": -3},
        {"max_rooms": 0},
        {"max_rooms": -1},
        {"min_room_size": 0},
        {"min_room_size": 9, "max_room_size": 4},
    ],
)
def test_generation_rejects_impossible_parameters(kwargs):
    with pytest.raises(ValueError, match="generate_dungeon"):
        generate_dungeon(seed=1, **kwargs)


def test_room_center_and_intersects_properties():
    rng = random.Random(11)
    for _ in range(300):
        room = Room(
            x=rng.randint(0, 30),
            y=rng.randint(0, 30),
            width=rng.randint(1, 10),
            height=rng.randint(1, 10),
        )
        cx, cy = room.center
        assert room.x <= cx < room.x + room.width
        assert room.y <= cy < room.y + room.height
        other = Room(
            x=rng.randint(0, 30),
            y=rng.randint(0, 30),
            width=rng.randint(1, 10),
            height=rng.randint(1, 10),
        )
        assert room.intersects(other) == other.intersects(room)
        assert room.intersects(room)


# -- pathfinding ------------------------------------------------------------


def _bfs_distance(grid, start, goal):
    if not (is_walkable(grid, *start) and is_walkable(grid, *goal)):
        return None
    distances = {start: 0}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        if (x, y) == goal:
            return distances[(x, y)]
        for neighbor in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if neighbor not in distances and is_walkable(grid, *neighbor):
                distances[neighbor] = distances[(x, y)] + 1
                queue.append(neighbor)
    return None


def test_astar_matches_bfs_oracle_on_random_grids():
    rng = random.Random(20261219)
    for _ in range(250):
        width, height = rng.randint(4, 18), rng.randint(4, 14)
        grid = [
            [
                FLOOR if rng.random() < 0.72 else WALL
                for _ in range(width)
            ]
            for _ in range(height)
        ]
        start = (rng.randrange(width), rng.randrange(height))
        goal = (rng.randrange(width), rng.randrange(height))
        path = astar(grid, start, goal)
        distance = _bfs_distance(grid, start, goal)
        if distance is None:
            assert path == []
            continue
        assert path[0] == start
        assert path[-1] == goal
        assert len(path) - 1 == distance  # shortest, like the oracle
        assert len(set(path)) == len(path)  # never revisits a tile
        for tile in path:
            assert is_walkable(grid, *tile)
        for (x1, y1), (x2, y2) in itertools.pairwise(path):
            assert abs(x1 - x2) + abs(y1 - y2) == 1  # 4-directional steps
        # Shortest-path length is symmetric even if the route differs.
        assert len(astar(grid, goal, start)) == len(path)


def test_astar_rejects_unwalkable_endpoints():
    grid = [
        [FLOOR, WALL, FLOOR],
        [FLOOR, FLOOR, FLOOR],
    ]
    assert astar(grid, (0, 0), (0, 0)) == [(0, 0)]
    assert astar(grid, (1, 0), (2, 0)) == []  # start inside a wall
    assert astar(grid, (1, 0), (1, 0)) == []  # start == goal, still a wall
    assert astar(grid, (-1, 0), (0, 0)) == []  # start out of bounds
    assert astar(grid, (0, 0), (99, 99)) == []  # goal out of bounds
    assert astar([], (0, 0), (0, 0)) == []
    assert astar([[]], (0, 0), (0, 0)) == []


# -- field of view and line of sight ----------------------------------------


def test_fov_is_bounded_monotonic_and_contains_origin():
    for seed in range(15):
        grid, rooms = generate_dungeon(seed=seed * 31)
        origin = rooms[0].center
        previous = set()
        for radius in range(11):
            visible = compute_fov(grid, origin, radius)
            assert origin in visible
            assert previous <= visible  # bigger radius never sees less
            for x, y in visible:
                assert (x - origin[0]) ** 2 + (y - origin[1]) ** 2 <= radius**2
                assert 0 <= y < len(grid) and 0 <= x < len(grid[y])
            previous = visible
    assert compute_fov([[FLOOR]], (0, 0), -1) == {(0, 0)}


def test_fov_in_open_room_is_exactly_the_disc():
    grid = [[FLOOR] * 25 for _ in range(25)]
    for radius in range(10):
        expected = {
            (x, y)
            for y in range(25)
            for x in range(25)
            if (x - 12) ** 2 + (y - 12) ** 2 <= radius**2
        }
        assert compute_fov(grid, (12, 12), radius) == expected


def test_line_of_sight_is_symmetric_and_ranged_range_monotonic():
    rng = random.Random(7)
    for seed in range(12):
        grid, _rooms = generate_dungeon(seed=seed * 101)
        floors = sorted(_floors(grid))
        for _ in range(120):
            start, end = rng.choice(floors), rng.choice(floors)
            assert has_line_of_sight(grid, start, end) == has_line_of_sight(
                grid, end, start
            )
            legal = [
                can_ranged_attack(grid, start, end, max_range)
                for max_range in range(11)
            ]
            # Once a shot is legal at some range it stays legal beyond it.
            assert legal == sorted(legal)


# -- combat and statuses -----------------------------------------------------


def _fighter(rng, name, **overrides):
    max_hp = rng.randint(1, 60)
    fields = {
        "name": name,
        "hp": rng.randint(0, max_hp),
        "max_hp": max_hp,
        "attack": rng.randint(0, 30),
        "defense": rng.randint(0, 20),
        "speed": rng.randint(1, 15),
        "weapon_bonus": rng.randint(0, 6),
        "armor_bonus": rng.randint(0, 6),
    }
    fields.update(overrides)
    return Fighter(**fields)


def test_combat_damage_formula_and_hp_bounds():
    rng = random.Random(99)
    for _ in range(600):
        attacker = _fighter(rng, "Attacker", hp=50, max_hp=50)
        defender = _fighter(rng, "Defender")
        hp_before = defender.hp
        message = resolve_attack(attacker, defender)
        expected = max(
            1, attacker.effective_attack - defender.effective_defense
        )
        assert defender.hp == max(0, hp_before - expected)
        assert f"{expected} damage" in message
        assert 0 <= defender.hp <= defender.max_hp
        assert defender.is_alive == (defender.hp > 0)
        if hp_before > 0 and defender.hp == 0:
            assert "defeated" in message


def test_combat_affixes_never_break_hp_bounds():
    rng = random.Random(1234)
    for _ in range(600):
        attacker = _fighter(
            rng,
            "Attacker",
            affix_drain_fraction=rng.choice([0.0, 0.25, 0.5, 1.0]),
        )
        defender = _fighter(
            rng, "Defender", affix_thorns_damage=rng.randint(0, 12)
        )
        damage_value = rng.choice([None, 0, 3, 25, 500])
        resolve_attack(attacker, defender, damage_value=damage_value)
        assert 0 <= attacker.hp <= attacker.max_hp
        assert 0 <= defender.hp <= defender.max_hp


def test_more_attack_never_deals_less_and_more_defense_never_takes_more():
    rng = random.Random(5)
    for _ in range(200):
        base_attack = rng.randint(0, 25)
        defense = rng.randint(0, 20)
        damages = []
        for bonus in range(6):
            defender = Fighter(
                "D", hp=500, max_hp=500, attack=0, defense=defense, speed=10
            )
            attacker = Fighter(
                "A",
                hp=10,
                max_hp=10,
                attack=base_attack,
                defense=0,
                speed=10,
                weapon_bonus=bonus,
            )
            resolve_attack(attacker, defender)
            damages.append(500 - defender.hp)
        assert damages == sorted(damages)
        taken = []
        for armor in range(6):
            defender = Fighter(
                "D",
                hp=500,
                max_hp=500,
                attack=0,
                defense=defense,
                speed=10,
                armor_bonus=armor,
            )
            attacker = Fighter(
                "A", hp=10, max_hp=10, attack=base_attack, defense=0, speed=10
            )
            resolve_attack(attacker, defender)
            taken.append(500 - defender.hp)
        assert taken == sorted(taken, reverse=True)


def test_status_ticks_exactly_its_duration():
    rng = random.Random(42)
    for _ in range(200):
        duration = rng.randint(1, 8)
        per_turn = rng.randint(1, 5)
        fighter = Fighter(
            "Hero", hp=500, max_hp=500, attack=0, defense=0, speed=10
        )
        apply_status(
            fighter,
            StatusEffect("poison", "Poison", per_turn, duration),
        )
        ticks = 0
        while get_status(fighter, "poison") is not None:
            tick_statuses(fighter)
            ticks += 1
            assert ticks <= duration
        assert ticks == duration
        assert fighter.hp == 500 - per_turn * duration


def test_status_refresh_takes_the_stronger_longer_effect():
    rng = random.Random(3)
    for _ in range(200):
        fighter = Fighter(
            "Hero", hp=100, max_hp=100, attack=0, defense=0, speed=10
        )
        first = StatusEffect(
            "poison", "Poison", rng.randint(0, 5), rng.randint(1, 6)
        )
        second = StatusEffect(
            "poison", "Poison", rng.randint(0, 5), rng.randint(1, 6)
        )
        apply_status(fighter, first)
        apply_status(fighter, second)
        active = [s for s in fighter.statuses if s.key == "poison"]
        assert len(active) == 1  # refresh, never stack
        assert active[0].damage_per_turn == max(
            first.damage_per_turn, second.damage_per_turn
        )
        assert active[0].turns_remaining == max(
            first.turns_remaining, second.turns_remaining
        )


def test_healing_ticks_before_poison_and_never_overheals():
    rng = random.Random(8)
    for _ in range(200):
        max_hp = rng.randint(10, 60)
        fighter = Fighter(
            "Hero",
            hp=rng.randint(1, max_hp),
            max_hp=max_hp,
            attack=0,
            defense=0,
            speed=10,
        )
        apply_status(
            fighter,
            StatusEffect(
                "poison", "Poison", rng.randint(1, 6), rng.randint(1, 5)
            ),
        )
        apply_status(
            fighter,
            StatusEffect(
                "regen",
                "Regeneration",
                0,
                rng.randint(1, 5),
                healing_per_turn=rng.randint(1, 6),
            ),
        )
        for _ in range(10):
            if not fighter.is_alive:
                break
            tick_statuses(fighter)
            assert 0 <= fighter.hp <= max_hp


def test_stun_immunity_prevents_lockout():
    fighter = Fighter("Hero", hp=50, max_hp=50, attack=0, defense=0, speed=10)
    stun = StatusEffect("stun", "Stun", 0, 1, skips_turn=True)
    for _ in range(10):
        message = apply_status(fighter, stun)
        assert message is not None
        if consume_stun(fighter):
            # Recovering grants immunity: the immediate re-stun fails...
            assert "shakes off" in apply_status(fighter, stun)
            tick_statuses(fighter)  # ...which then expires after a turn.
        else:
            tick_statuses(fighter)
    cured = Fighter(
        "Hero", hp=50, max_hp=50, attack=0, defense=0, speed=10
    )
    apply_status(cured, StatusEffect("poison", "Poison", 2, 3))
    apply_status(
        cured,
        StatusEffect("regen", "Regeneration", 0, 3, healing_per_turn=2),
    )
    assert cure_negative_statuses(cured) == ["Poison"]
    assert get_status(cured, "regen") is not None  # healing survives a ward


# -- seeds -------------------------------------------------------------------


def test_seed_parsing_round_trips_and_rejects_junk():
    rng = random.Random(2026)
    for _ in range(300):
        seed = rng.randint(0, MAX_SEED)
        assert parse_seed(seed) == seed
        assert parse_seed(str(seed)) == seed
        assert parse_seed(f"  {seed:012d} ") == seed
    for junk in ["", " ", "-1", "+1", "1.0", "1_000", "12a", "a12", "1 2"]:
        with pytest.raises(ValueError):
            parse_seed(junk)
    for junk in [None, True, 1.5, -1, MAX_SEED + 1, [], {}]:
        with pytest.raises(ValueError):
            parse_seed(junk)


# -- save serialization -------------------------------------------------------


def test_grid_rows_round_trip_random_grids():
    rng = random.Random(17)
    for _ in range(200):
        width, height = rng.randint(1, 30), rng.randint(1, 30)
        grid = [
            [rng.choice([FLOOR, WALL]) for _ in range(width)]
            for _ in range(height)
        ]
        assert grid_from_rows(grid_to_rows(grid)) == grid
    for rows in [[], [""], ["#.", "#"], ["#x"], ["."] * 300, "not-a-list"]:
        with pytest.raises(SaveError):
            grid_from_rows(rows)


def test_entity_dicts_round_trip():
    rng = random.Random(23)
    for _ in range(150):
        fighter = _fighter(
            rng,
            f"Fighter {rng.randint(0, 999)}",
            position=(rng.randint(0, 43), rng.randint(0, 27)),
            color=tuple(rng.randint(0, 255) for _ in range(3)),
            key=rng.choice(["", "slime", "skeleton_archer"]),
            ranged_range=rng.randint(0, 8),
            ranged_attack=rng.choice([None, rng.randint(0, 12)]),
            statuses=[
                StatusEffect("poison", "Poison", 2, rng.randint(1, 5)),
                StatusEffect(
                    "regen", "Regeneration", 0, 3, healing_per_turn=2
                ),
            ],
            is_elite=rng.random() < 0.3,
        )
        if fighter.is_elite:
            fighter.elite_drop = "greater_health_potion"
        assert fighter_from_dict(fighter_to_dict(fighter), "fighter") == fighter

        item = Item(
            key="health_potion",
            name="Health Potion",
            kind=rng.choice(["potion", "bomb", "scroll", "smoke", "key"]),
            heal=rng.randint(0, 30),
            color=tuple(rng.randint(0, 255) for _ in range(3)),
            position=(rng.randint(0, 43), rng.randint(0, 27)),
            amount=rng.randint(1, 12),
            smoke_turns=rng.randint(0, 6),
        )
        assert item_from_dict(item_to_dict(item), "item") == item

        trap = Trap(
            key="spike_trap",
            name="Spike Trap",
            position=(rng.randint(0, 43), rng.randint(0, 27)),
            damage=rng.randint(0, 10),
            revealed=rng.random() < 0.5,
            triggered=rng.random() < 0.5,
        )
        assert trap_from_dict(trap_to_dict(trap), "trap") == trap

        door = LockedDoor(
            position=(rng.randint(0, 43), rng.randint(0, 27)),
            alcove=(rng.randint(0, 43), rng.randint(0, 27)),
            locked=rng.random() < 0.5,
        )
        assert door_from_dict(door_to_dict(door), "door") == door

        shrine = Shrine(
            key="healing_shrine",
            name="Healing Shrine",
            position=(rng.randint(0, 43), rng.randint(0, 27)),
            heal_fraction=rng.choice([0.25, 0.4, 0.5, 1.0]),
            spent=rng.random() < 0.5,
        )
        assert shrine_from_dict(shrine_to_dict(shrine), "shrine") == shrine


def _all_paths(data, prefix=()):
    if isinstance(data, dict):
        for key, value in data.items():
            yield prefix + (key,)
            yield from _all_paths(value, prefix + (key,))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            yield prefix + (index,)
            yield from _all_paths(value, prefix + (index,))


def _set_path(data, path, value):
    target = data
    for step in path[:-1]:
        # An earlier mutation in the same round may have replaced
        # an intermediate node with junk (a string, a number): the
        # path no longer resolves, so skip this mutation instead
        # of crashing the harness itself.
        if not isinstance(target, (dict, list)):
            return
        try:
            target = target[step]
        except (IndexError, KeyError, TypeError):
            return
    # The same guard for the final step: an earlier mutation may
    # have replaced the parent with a list while this path still
    # names a dict key (or vice versa) — skip, don't crash.
    if isinstance(target, dict):
        target[path[-1]] = value
    elif isinstance(target, list) and isinstance(path[-1], int):
        try:
            target[path[-1]] = value
        except IndexError:
            return


def test_random_save_mutations_load_sane_or_raise_save_error():
    """Multi-field corruption fuzz: no crash type but SaveError, ever.

    A mutation that still loads must produce a state the game can
    actually run: hero and enemies on floor tiles, HP in bounds,
    inventory counts non-negative.
    """
    rng = random.Random(0xAE7E)
    base = Game(seed=42).to_save_data()
    paths = [path for path in _all_paths(base) if path]
    junk = [
        None, True, False, 0, -1, 1, 999, 1.5, "", "x", [], [0, 0],
        [999, 999], {}, {"hp": 1}, "####", ["...."], 10**12,
    ]
    loaded_count = 0
    for _ in range(250):
        data = copy.deepcopy(base)
        for _ in range(rng.randint(1, 4)):
            _set_path(data, rng.choice(paths), copy.deepcopy(rng.choice(junk)))
        try:
            game = Game.from_save_data(data)
        except SaveError:
            continue
        loaded_count += 1
        assert is_walkable(game.grid, *game.player.position)
        assert is_walkable(game.grid, *game.stairs)
        assert 0 <= game.player.hp <= game.player.max_hp
        for enemy in game.enemies:
            assert is_walkable(game.grid, *enemy.position)
            assert 0 <= enemy.hp <= enemy.max_hp
        assert all(count >= 0 for count in game.inventory.values())
        assert game.level >= 1
        assert game.turn_count >= 0
    # The fuzz must actually exercise the loading path sometimes,
    # otherwise the invariants above prove nothing.
    assert loaded_count > 0


def test_save_round_trip_across_seeds_and_difficulties():
    for seed in (0, 1, 42, 1234, 20261219, MAX_SEED):
        for difficulty in ("story", "normal", "hard"):
            game = Game(seed=seed, difficulty=difficulty)
            game.wait()
            loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
            assert loaded.seed == game.seed
            assert loaded.difficulty == game.difficulty
            assert loaded.grid == game.grid
            assert loaded.player == game.player
            assert loaded.enemies == game.enemies
            assert loaded.inventory == game.inventory
            # Continuing both copies stays in lockstep (determinism
            # survives the save boundary).
            game.wait()
            loaded.wait()
            assert loaded.player.hp == game.player.hp
            assert [e.position for e in loaded.enemies] == [
                e.position for e in game.enemies
            ]


# -- difficulty, keybindings, records (coverage-gap properties) --------------


def test_difficulty_scaling_is_ordered_and_monotonic():
    from aetherfall.core.difficulty import DIFFICULTIES, difficulty_settings

    story, normal, hard = (DIFFICULTIES[k] for k in ("story", "normal", "hard"))
    for level in range(1, 31):
        assert (
            story.enemy_hp_bonus(level)
            <= normal.enemy_hp_bonus(level)
            <= hard.enemy_hp_bonus(level)
        )
        assert (
            story.enemy_attack_bonus(level)
            <= normal.enemy_attack_bonus(level)
            <= hard.enemy_attack_bonus(level)
        )
        for settings in (story, normal, hard):
            assert settings.enemy_hp_bonus(level + 1) >= settings.enemy_hp_bonus(
                level
            )
            assert settings.enemy_attack_bonus(
                level + 1
            ) >= settings.enemy_attack_bonus(level)
    for boss_number in range(1, 8):
        assert (
            story.boss_hp_bonus(boss_number)
            <= normal.boss_hp_bonus(boss_number)
            <= hard.boss_hp_bonus(boss_number)
        )
        assert (
            story.boss_attack_bonus(boss_number)
            <= normal.boss_attack_bonus(boss_number)
            <= hard.boss_attack_bonus(boss_number)
        )
    # Healing generosity runs the other way.
    assert story.healing_potions >= normal.healing_potions >= hard.healing_potions
    assert story.descend_heal >= normal.descend_heal >= hard.descend_heal
    # Unknown keys fall back to Normal, never crash.
    assert difficulty_settings("nightmare") is normal
    assert difficulty_settings(None) is normal


def test_keybinding_overrides_always_yield_complete_unique_table():
    import pygame

    pygame.init()  # key_code lookups warn/misbehave before init
    from aetherfall.keybindings import (
        ACTIONS,
        DEFAULT_KEYBINDINGS,
        action_for_key,
        apply_keybinding_overrides,
        parse_key_name,
    )

    rng = random.Random(0xB1D)
    key_names = [
        "a", "b", "q", "w", "space", "escape", "f1", "f12", "up", "down",
        "1", "9", "not-a-key", "", "  ", None, 42, True, ["a"], {"a": 1},
    ]
    for _ in range(300):
        overrides = {}
        for _ in range(rng.randint(0, 6)):
            action = rng.choice([*ACTIONS, "bogus_action", "", "heal"])
            value = rng.choice(
                [
                    rng.choice(key_names),
                    [rng.choice(key_names) for _ in range(rng.randint(0, 3))],
                    rng.randint(0, 200),
                    None,
                ]
            )
            overrides[action] = value
        bindings, errors = apply_keybinding_overrides(overrides)
        assert set(bindings) == set(DEFAULT_KEYBINDINGS)
        assert all(bindings[action] for action in ACTIONS)  # never unbound
        codes = [code for keys in bindings.values() for code in keys]
        assert len(codes) == len(set(codes))  # duplicate-free
        assert all(isinstance(error, str) and error for error in errors)
        for action, keys in bindings.items():
            for code in keys:
                assert action_for_key(bindings, code) == action
    # Non-dict overrides are one error and the defaults, untouched.
    for junk in (None, [], "heal", 42):
        bindings, errors = apply_keybinding_overrides(junk)
        assert bindings == DEFAULT_KEYBINDINGS
        assert len(errors) == 1
    # Key names parse case/space-insensitively; junk never parses.
    assert parse_key_name(" A ") == parse_key_name("a")
    for junk in (None, "", "  ", "not-a-key", 42, ["a"]):
        assert parse_key_name(junk) is None


def test_records_best_is_monotonic_under_random_runs(tmp_path):
    from aetherfall.core.records import load_records, update_record

    rng = random.Random(0x12EC)
    path = tmp_path / "records.json"
    best_depth = 0
    for _ in range(120):
        depth, kills = rng.randint(1, 20), rng.randint(0, 80)
        update = update_record(
            path, "normal", depth=depth, kills=kills, turns=rng.randint(0, 900)
        )
        records = load_records(path)
        assert records["normal"].depth >= best_depth  # never goes backwards
        best_depth = records["normal"].depth
        if depth > best_depth:
            raise AssertionError("record depth fell behind an offered run")
        if update.is_new_best:
            assert update.saved
            assert records["normal"].depth == depth
    # A corrupt records file is treated as empty, not a crash, and the
    # next update rewrites it cleanly.
    path.write_text("{corrupt", encoding="utf-8")
    assert load_records(path) == {}
    update = update_record(path, "hard", depth=3, kills=5)
    assert update.is_new_best and update.saved
    assert load_records(path)["hard"].depth == 3
