"""Portal pairs: placement, two-way travel, blocked exits, saves."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, WALL, Room
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.portals import (
    PORTAL_CHANCE,
    PORTAL_MIN_LEVEL,
    PortalPair,
    place_portals,
    portal_exit,
)
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def open_game(**kw):
    game = Game(seed=42, **kw)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def pair(first=(6, 5), second=(15, 8)):
    return PortalPair(first=first, second=second)


def enemy(position, **kw):
    return Fighter(
        name="Goblin", hp=10, max_hp=10, attack=3, defense=0,
        speed=5, position=position, **kw,
    )


def three_room_floor():
    grid = [[FLOOR] * 30 for _ in range(20)]
    rooms = [
        Room(x=1, y=1, width=5, height=5),
        Room(x=8, y=1, width=8, height=8),
        Room(x=20, y=10, width=8, height=8),
    ]
    return grid, rooms


def room_index(rooms, position):
    for index, room in enumerate(rooms):
        if (
            room.x <= position[0] < room.x + room.width
            and room.y <= position[1] < room.y + room.height
        ):
            return index
    return None


# -- placement (core) --------------------------------------------------------


def test_placement_gates_on_level_and_boss_floors():
    grid, rooms = three_room_floor()
    for seed in range(60):
        assert (
            place_portals(
                grid, rooms, seed=seed, level=PORTAL_MIN_LEVEL - 1
            )
            is None
        )
        assert (
            place_portals(
                grid, rooms, seed=seed, level=6, boss_floor=True
            )
            is None
        )


def test_placement_is_deterministic_and_links_two_rooms():
    grid, rooms = three_room_floor()
    placed = 0
    for seed in range(120):
        first = place_portals(grid, rooms, seed=seed, level=6)
        second = place_portals(grid, rooms, seed=seed, level=6)
        assert (first is None) == (second is None)
        if first is None:
            continue
        placed += 1
        assert first.positions() == second.positions()
        # Never in the spawn room, never two gates in one room.
        assert room_index(rooms, first.first) not in (0, None)
        assert room_index(rooms, first.second) not in (0, None)
        assert room_index(rooms, first.first) != room_index(
            rooms, first.second
        )
        assert first.first != first.second
    # 30% of 120 seeds: the pair is uncommon but not rare.
    assert 15 < placed < 60


def test_placement_avoids_occupied_tiles():
    grid, rooms = three_room_floor()
    blocked = {(10, 4), (23, 13)}
    for seed in range(120):
        placed_pair = place_portals(
            grid, rooms, seed=seed, level=6, occupied=blocked
        )
        if placed_pair is not None:
            assert placed_pair.first not in blocked
            assert placed_pair.second not in blocked


def test_placement_needs_two_candidate_rooms():
    grid = [[FLOOR] * 20 for _ in range(12)]
    rooms = [Room(x=1, y=1, width=5, height=5), Room(x=8, y=1, width=8, height=8)]
    for seed in range(40):
        assert place_portals(grid, rooms, seed=seed, level=6) is None


def test_portal_exit_helper():
    placed_pair = pair()
    assert portal_exit(placed_pair, (6, 5)) == (15, 8)
    assert portal_exit(placed_pair, (15, 8)) == (6, 5)
    assert portal_exit(placed_pair, (0, 0)) is None
    assert portal_exit(None, (6, 5)) is None
    assert PORTAL_CHANCE == 0.30
    assert PORTAL_MIN_LEVEL == 3


# -- placement (game layer) ---------------------------------------------------


def _floor_snapshot(game):
    return (
        [row[:] for row in game.grid],
        [(r.x, r.y, r.width, r.height) for r in game.rooms],
        game.player.position,
        game.stairs,
        [(e.key, e.position) for e in game.enemies],
        [(i.key, i.position) for i in game.items],
        [(t.key, t.position) for t in game.traps],
        [(s.key, s.position) for s in game.shrines],
        (
            game.merchant.position
            if game.merchant is not None
            else None
        ),
    )


def test_portal_placement_never_changes_a_seeds_floor(monkeypatch):
    # The pair rides its own stream and claims only its own
    # tiles: removing it leaves the layout, spawns, shrines, and
    # the merchant exactly as they were.
    import aetherfall.main as main_module

    for seed in (1, 7, 42, 1234):
        for level in (3, 4, 6, 10):
            with_portals = Game(seed=seed)
            with_portals.level = level
            with_portals._generate_level()
            monkeypatch.setattr(
                main_module, "place_portals", lambda *a, **k: None
            )
            without = Game(seed=seed)
            without.level = level
            without._generate_level()
            monkeypatch.undo()
            assert without.portals is None
            assert _floor_snapshot(without) == _floor_snapshot(
                with_portals
            )


def test_game_floors_gate_portals_by_level():
    for seed in range(40):
        for level in (1, 2, 5):  # too shallow, too shallow, boss
            game = Game(seed=seed)
            game.level = level
            game._generate_level()
            assert game.portals is None
    present = 0
    for seed in range(100):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        if game.portals is not None:
            present += 1
            first, second = game.portals.positions()
            assert first != second
            assert first != game.stairs and second != game.stairs
            assert first != game.player.position
            assert second != game.player.position
            trap_tiles = {t.position for t in game.traps}
            assert first not in trap_tiles
            assert second not in trap_tiles
    assert present > 0  # 30% of 100 seeds: some floors have a pair


# -- travel -------------------------------------------------------------------


def test_stepping_through_a_portal_moves_the_hero_to_its_twin():
    game = open_game()
    game.portals = pair()
    game.player_move(1, 0)  # step east onto the first gate
    assert game.player.position == (15, 8)
    assert any("step into the portal" in line for line in game.log)


def test_portals_are_two_way():
    game = open_game()
    game.portals = pair()
    game.player_move(1, 0)
    assert game.player.position == (15, 8)
    game.player_move(-1, 0)  # step off the twin
    assert game.player.position == (14, 8)
    game.player_move(1, 0)  # step back on: home again
    assert game.player.position == (6, 5)


def test_portal_travel_costs_the_turn():
    game = open_game()
    game.portals = pair()
    turns = game.turn_count
    game.player_move(1, 0)
    assert game.player.position == (15, 8)
    # The move is the turn, exactly like a normal step or a
    # teleport trap: one turn spent, no more, no less.
    assert game.turn_count == turns + 1


def test_blocked_exit_refuses_and_the_hero_stays_on_the_gate():
    game = open_game()
    game.portals = pair()
    game.enemies = [enemy((15, 8))]
    game.player_move(1, 0)
    assert game.player.position == (6, 5)
    assert any("twin is blocked" in line for line in game.log)
    # The refused trip still spent the move's turn.
    assert game.turn_count == 1


def test_enemies_never_use_portals():
    game = open_game()
    game.portals = pair()
    # Wall off the diagonals so the goblin's only step toward
    # the hero is west, onto the gate at (6, 5).
    game.grid[4][6] = WALL
    game.grid[6][6] = WALL
    goblin = enemy((7, 5))
    game.enemies = [goblin]
    game._update_fov()
    game._enemy_turns()
    # It stepped onto the gate and stayed there: no folding.
    assert goblin.position == (6, 5)


def test_portal_lines_are_localized():
    game = open_game(lang="es")
    game.portals = pair()
    game.player_move(1, 0)
    assert game.player.position == (15, 8)
    assert any("gemelo" in line for line in game.log)
    game_pt = open_game(lang="pt")
    game_pt.portals = pair()
    game_pt.enemies = [enemy((15, 8))]
    game_pt.player_move(1, 0)
    assert game_pt.player.position == (6, 5)
    assert any("gêmeo" in line for line in game_pt.log)


# -- minimap ------------------------------------------------------------------


def test_minimap_marks_gates_only_once_explored():
    game = open_game()
    game.portals = pair()
    game.explored = set()
    assert game.minimap_markers()["portals"] == []
    game.explored = {(6, 5)}
    assert game.minimap_markers()["portals"] == [(6, 5)]
    game.explored = {(6, 5), (15, 8)}
    assert game.minimap_markers()["portals"] == [(6, 5), (15, 8)]
    game.portals = None
    assert game.minimap_markers()["portals"] == []


# -- saves --------------------------------------------------------------------


def test_save_round_trip_keeps_the_pair():
    game = open_game()
    game.portals = pair()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.portals is not None
    assert loaded.portals.positions() == ((6, 5), (15, 8))
    assert loaded.portals.glyph == "Θ"


def test_old_saves_without_portals_load_with_none():
    game = open_game()
    game.portals = pair()
    data = copy.deepcopy(game.to_save_data())
    data.pop("portals", None)
    loaded = Game.from_save_data(data)
    assert loaded.portals is None


def test_corrupt_portal_saves_are_rejected():
    game = open_game()
    game.portals = pair()
    data = copy.deepcopy(game.to_save_data())
    data["portals"]["second"] = data["portals"]["first"]
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["portals"]["first"] = list(game.stairs)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


# -- rendering ----------------------------------------------------------------


def test_portal_draws_in_both_modes_and_palettes():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    placed_pair = pair()
    for mode in (sprites.RENDERER_SPRITES, sprites.RENDERER_SHAPES):
        for palette in (
            PALETTE_DEFAULT,
            PALETTE_COLORBLIND,
            PALETTE_HIGH_CONTRAST,
        ):
            for position in placed_pair.positions():
                sprites.draw_portal(
                    screen,
                    placed_pair,
                    position,
                    font,
                    tile=32,
                    mode=mode,
                    palette=palette,
                )
    # Both gates share one color in every palette: the pair
    # reads as a pair, and the color is the portal's own.
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "portal") == semantic_color(
            palette, "minimap_portal"
        )
        assert semantic_color(palette, "portal") != semantic_color(
            palette, "gamblers_chest"
        )
