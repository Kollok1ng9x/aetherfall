"""The Cartographer: placement, charting service, saves, minimap."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.cartographer import (
    CARTOGRAPHER_STREAM_OFFSET,
    Cartographer,
    cartographer_chart_cost,
    cartographer_settings_from_template,
    place_cartographer,
)
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.minimap import MARKER_SHAPES, marker_points
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, load_cartographer_settings


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.merchant = None
    game.tinker = None
    game.cartographer = None
    game.stairs = (18, 10)
    game.explored = set()
    game.mapped_tiles = set()
    game._update_fov()
    return game


def give(game, key, count=1):
    game.inventory[key] = game.inventory.get(key, 0) + count


def table(position=(6, 5), **kw):
    values = {"position": position}
    values.update(kw)
    return Cartographer(**values)


def chart_at(level):
    return cartographer_chart_cost(load_cartographer_settings(), level)


def whole_floor(game):
    return {
        (x, y)
        for y, row in enumerate(game.grid)
        for x in range(len(row))
    }


# -- data and cost math ------------------------------------------------------


def test_cartographer_data_and_settings_are_data_driven():
    settings = load_cartographer_settings()
    assert settings.name == "Cartographer"
    assert settings.min_level == 2
    assert settings.chance == 0.3
    assert settings.glyph == "¤"
    # Chart 20 + 5/depth (forge imbue is 30 + 10/depth, the
    # merchant's own Scroll of Mapping a flat 30 gold).
    assert (chart_at(2), chart_at(5), chart_at(10)) == (30, 45, 70)
    assert CARTOGRAPHER_STREAM_OFFSET == 43


def test_cartographer_settings_validation_falls_back_safely():
    settings = cartographer_settings_from_template(
        {
            "chance": 7,
            "min_level": -2,
            "glyph": "toolong",
            "color": [999, 0, 0],
            "chart_base_cost": -50,
            "chart_cost_per_level": "lots",
        }
    )
    assert settings.chance == 1.0
    assert settings.min_level == 1
    assert settings.glyph == "t"
    assert settings.color == (140, 195, 110)
    assert settings.chart_base_cost == 0
    assert settings.chart_cost_per_level == 5
    assert cartographer_settings_from_template(None).name == "Cartographer"
    assert cartographer_settings_from_template("junk").chance == 0.3


# -- placement -----------------------------------------------------------------


def test_place_cartographer_rules():
    grid = [[FLOOR] * 20 for _ in range(12)]
    rooms = [
        Room(x=1, y=1, width=8, height=10),
        Room(x=11, y=1, width=8, height=10),
    ]
    settings = load_cartographer_settings()
    # Below min level: never.
    assert (
        place_cartographer(
            grid, rooms, settings, seed=1, level=1, occupied=set()
        )
        is None
    )
    # Deterministic: same seed, same tile (or same absence).
    first = place_cartographer(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    second = place_cartographer(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    assert (first is None) == (second is None)
    if first is not None:
        assert first.position == second.position
    # Occupied tiles and the spawn room are never chosen.
    placed = 0
    for seed in range(60):
        cartographer = place_cartographer(
            grid,
            rooms,
            settings,
            seed=seed,
            level=6,
            occupied={(15, 5)},
        )
        if cartographer is None:
            continue
        placed += 1
        assert cartographer.position != (15, 5)
        assert cartographer.position[0] >= 11  # beyond the spawn room
        assert not cartographer.spent
    assert placed > 0  # 30% of 60 seeds: some floors have one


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
        (
            game.tinker.position
            if game.tinker is not None
            else None
        ),
        [(f.position, f.spent) for f in game.campfires],
        (
            game.god_shrine.position
            if game.god_shrine is not None
            else None
        ),
        [npc.position for npc in game.npcs],
    )


def test_cartographer_placement_never_changes_a_seeds_floor(monkeypatch):
    # The cartographer has his own stream and claims only his own
    # tile: removing him leaves the layout, spawns, shrines, the
    # merchant, the tinker, fires, altars, and wanderers exactly
    # as they were.
    for seed in (1, 7, 42, 1234):
        for level in (2, 5, 6, 10):
            with_cartographer = Game(seed=seed)
            with_cartographer.level = level
            with_cartographer._generate_level()
            monkeypatch.setattr(
                Game, "_spawn_cartographer", lambda self: None
            )
            without = Game(seed=seed)
            without.level = level
            without._generate_level()
            monkeypatch.undo()
            assert without.cartographer is None
            assert _floor_snapshot(without) == _floor_snapshot(
                with_cartographer
            )


def test_cartographer_appears_on_some_floors_from_level_2():
    present = 0
    for seed in range(100):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        if game.cartographer is not None:
            present += 1
            # Never on a claimed tile.
            assert game.cartographer.position != game.stairs
            assert game.cartographer.position != game.player.position
            if game.merchant is not None:
                assert (
                    game.cartographer.position
                    != game.merchant.position
                )
            if game.tinker is not None:
                assert (
                    game.cartographer.position != game.tinker.position
                )
            assert all(
                game.cartographer.position != s.position
                for s in game.shrines
            )
            if game.aether_font is not None:
                assert (
                    game.cartographer.position
                    != game.aether_font.position
                )
            if game.gamblers_chest is not None:
                assert (
                    game.cartographer.position
                    != game.gamblers_chest.position
                )
            if game.portals is not None:
                assert (
                    game.cartographer.position
                    not in game.portals.positions()
                )
    # 30% chance: some floors, not every floor.
    assert 10 <= present <= 60
    # Never on level 1.
    for seed in range(20):
        game = Game(seed=seed)
        game.level = 1
        game._generate_level()
        assert game.cartographer is None


# -- bumping and the choice ----------------------------------------------------


def test_bumping_the_cartographer_opens_the_table_for_free():
    game = open_game()
    game.level = 5
    game.cartographer = table()
    game.gold = 200
    turns = game.turn_count
    game.player_move(1, 0)
    # The bump spends no turn and the hero does not move onto him.
    assert game.player.position == (5, 5)
    assert game.turn_count == turns
    assert game.overlay == "cartographer"
    assert any("Cartographer (¤)" in m for m in game.log)
    lines = game.cartographer_lines()
    assert any("Cartographer" in line for line in lines)
    # The service is named with its depth-scaled price.
    assert any("chart this floor" in line for line in lines)
    assert any("45 gold" in line for line in lines)


def test_decline_is_free_and_the_cartographer_stays_ready():
    game = open_game()
    game.level = 5
    game.cartographer = table()
    game.gold = 200
    game.player_move(1, 0)
    assert game.decline_cartographer()
    assert game.overlay is None
    assert game.gold == 200
    assert not game.cartographer.spent
    assert game.mapped_tiles == set()
    # And the table can be opened again.
    assert game.open_cartographer()
    assert game.overlay == "cartographer"


# -- charting --------------------------------------------------------------------


def test_charting_charts_the_floor_and_spends_the_table():
    game = open_game()
    game.level = 5
    game.cartographer = table()
    game.gold = 200
    game.player_move(1, 0)
    assert game.choose_cartographer_chart()
    # The whole floor's geometry is charted — the mapped set the
    # Scroll of Mapping fills, never explored memory.
    assert game.mapped_tiles == whole_floor(game)
    assert game.gold == 200 - chart_at(5)
    assert game.cartographer.spent
    assert game.overlay is None
    assert any("charts the floor" in m for m in game.log)


def test_charting_matches_the_scroll_of_mapping_result():
    # Same floor, same starting memory: paying the cartographer
    # and reading a Scroll of Mapping land on the identical
    # mapped set.
    via_table = open_game()
    via_table.level = 5
    via_table.cartographer = table()
    via_table.gold = 200
    via_table.player_move(1, 0)
    assert via_table.choose_cartographer_chart()

    via_scroll = open_game()
    via_scroll.level = 5
    give(via_scroll, "mapping_scroll")
    assert via_scroll.use_consumable("mapping_scroll")
    assert via_table.mapped_tiles == via_scroll.mapped_tiles
    assert via_table.explored == via_scroll.explored


def test_charting_reveals_no_markers_and_alerts_no_foe():
    game = open_game()
    game.level = 5
    game.cartographer = table()
    game.gold = 200
    game.player_move(1, 0)
    assert game.choose_cartographer_chart()
    markers = game.minimap_markers()
    # Charted geometry paints on the map...
    assert markers["explored"] == whole_floor(game)
    # ...but markers gate on true explored alone: the stairs are
    # charted, not explored, so they stay unmarked.
    assert game.stairs not in game.explored
    assert markers["stairs"] is None
    assert markers["chest"] is None
    assert markers["merchant"] is None


def test_an_already_charted_floor_is_refused_plainly_and_free():
    game = open_game()
    game.level = 5
    game.cartographer = table()
    game.gold = 200
    give(game, "mapping_scroll")
    assert game.use_consumable("mapping_scroll")
    game.player_move(1, 0)
    assert game.overlay == "cartographer"
    lines = game.cartographer_lines()
    assert any("already fully charted" in line for line in lines)
    assert not game.choose_cartographer_chart()
    assert game.gold == 200
    assert not game.cartographer.spent
    assert any("already fully charted" in m for m in game.log)


def test_a_fully_explored_floor_is_refused_too():
    game = open_game()
    game.level = 5
    game.cartographer = table()
    game.gold = 200
    game.explored = whole_floor(game)
    game.player_move(1, 0)
    assert not game.choose_cartographer_chart()
    assert game.gold == 200
    assert not game.cartographer.spent


def test_one_service_per_cartographer():
    game = open_game()
    game.level = 6
    game.cartographer = table()
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_cartographer_chart()
    # The chart is rolled away: bumping him again opens nothing.
    game.player.position = (5, 5)
    assert not game.open_cartographer()
    assert game.overlay is None
    assert any("rolled away" in m for m in game.log)
    assert not game.choose_cartographer_chart()
    assert game.gold == 500 - chart_at(6)


def test_too_little_gold_refuses_and_spends_nothing():
    game = open_game()
    game.level = 5
    game.cartographer = table()
    game.gold = chart_at(5) - 1
    game.player_move(1, 0)
    assert not game.choose_cartographer_chart()
    assert game.mapped_tiles == set()
    assert game.gold == chart_at(5) - 1
    assert not game.cartographer.spent
    assert any("wants" in m and "gold" in m for m in game.log)


# -- minimap, HUD, rendering ------------------------------------------------------


def test_minimap_marks_the_cartographer_only_once_explored():
    game = open_game()
    game.cartographer = table()
    game.explored = set()
    assert game.minimap_markers()["cartographer"] is None
    game.explored = {(6, 5)}
    assert game.minimap_markers()["cartographer"] == ((6, 5), False)
    game.cartographer.spent = True
    assert game.minimap_markers()["cartographer"] == ((6, 5), True)
    # The compass silhouette is its own shape.
    assert MARKER_SHAPES["cartographer"] == "compass_outline"
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    points = marker_points("cartographer", (10, 10), 5)
    assert len(points) == 8
    assert len(set(points)) == 8


def test_cartographer_colors_in_every_palette():
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "cartographer")
        assert semantic_color(palette, "minimap_cartographer")


def test_hud_names_an_explored_cartographer():
    game = open_game()
    game.cartographer = table()
    game.explored = set()
    assert not any(
        "CARTOGRAPHER" in line for line in game.hud_lines()
    )
    game.explored = {(6, 5)}
    assert any(
        "CARTOGRAPHER ¤ READY" in line for line in game.hud_lines()
    )
    game.cartographer.spent = True
    assert any(
        "CARTOGRAPHER ¤ SPENT" in line for line in game.hud_lines()
    )


def test_draw_cartographer_renders_in_both_modes():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    for mode in ("sprites", "shapes"):
        for spent in (False, True):
            sprites.draw_cartographer(
                screen, table(position=(0, 0), spent=spent),
                font, tile=32, mode=mode,
            )
    # A ready cartographer paints his tile (table, chart, keeper).
    screen.fill((0, 0, 0))
    sprites.draw_cartographer(
        screen, table(position=(0, 0)), font, tile=32, mode="sprites"
    )
    pixels = {
        screen.get_at((x, y))[:3]
        for x in range(32)
        for y in range(32)
    }
    assert len(pixels) > 2


# -- saves ------------------------------------------------------------------------


def _game_with_cartographer():
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        if game.cartographer is not None:
            return game
    raise AssertionError("no cartographer in 200 seeded level-5 floors")


def test_save_load_preserves_the_cartographer_and_his_state():
    game = _game_with_cartographer()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.cartographer == game.cartographer
    assert not loaded.cartographer.spent
    game.cartographer.spent = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.cartographer == game.cartographer
    assert loaded.cartographer.spent


def test_save_load_after_a_charting_keeps_the_chart_and_spent_table():
    game = open_game()
    game.level = 5
    game.cartographer = table()
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_cartographer_chart()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.mapped_tiles == game.mapped_tiles
    assert loaded.gold == game.gold
    assert loaded.cartographer is not None and loaded.cartographer.spent


def test_old_saves_without_a_cartographer_load_with_none():
    game = _game_with_cartographer()
    data = copy.deepcopy(game.to_save_data())
    data.pop("cartographer", None)
    loaded = Game.from_save_data(data)
    assert loaded.cartographer is None


def test_a_cartographer_on_an_impossible_tile_is_rejected():
    game = _game_with_cartographer()
    data = copy.deepcopy(game.to_save_data())
    data["cartographer"]["position"] = list(game.stairs)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    if game.merchant is not None:
        data = copy.deepcopy(game.to_save_data())
        data["cartographer"]["position"] = list(game.merchant.position)
        with pytest.raises(SaveError):
            Game.from_save_data(data)
    if game.tinker is not None:
        data = copy.deepcopy(game.to_save_data())
        data["cartographer"]["position"] = list(game.tinker.position)
        with pytest.raises(SaveError):
            Game.from_save_data(data)


# -- localization -------------------------------------------------------------------


def test_bump_log_and_help_table_explain_the_cartographer():
    game = open_game()
    game.cartographer = table()
    game.player_move(1, 0)
    assert any(
        "Cartographer (¤)" in m and "chart" in m for m in game.log
    )
    assert (
        "The Cartographer — chart this floor"
        in game.cartographer_lines()
    )
    assert "charts" in game.t("help_cartographer", glyph="¤")
