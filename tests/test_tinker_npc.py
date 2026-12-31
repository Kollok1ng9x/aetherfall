"""The Tinker: placement, strip/reroll services, saves, minimap."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.enchantments import (
    apply_enchantment,
    enchantment_by_key,
)
from aetherfall.core.items import equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.minimap import MARKER_SHAPES, marker_points
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.savegame import SaveError
from aetherfall.core.tinker import (
    Tinker,
    choose_reroll_enchantment,
    place_tinker,
    tinker_remove_cost,
    tinker_reroll_cost,
    tinker_settings_from_template,
)
from aetherfall.main import (
    Game,
    load_enchantments,
    load_item_templates,
    load_tinker_settings,
)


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
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def bench(position=(6, 5), **kw):
    values = {"position": position}
    values.update(kw)
    return Tinker(**values)


def gear(key, enchant_key="", position=(5, 5)):
    item = item_from_template(key, load_item_templates()[key], position)
    if enchant_key:
        apply_enchantment(
            item, enchantment_by_key(load_enchantments(), enchant_key)
        )
    return item


def arm(game, key="sword", enchant_key=""):
    equipped, _message, _replaced = equip_weapon(
        game.player, gear(key, enchant_key)
    )
    assert equipped


def remove_at(level):
    return tinker_remove_cost(load_tinker_settings(), level)


def reroll_at(level):
    return tinker_reroll_cost(load_tinker_settings(), level)


# -- data and cost math ------------------------------------------------------


def test_tinker_data_and_settings_are_data_driven():
    settings = load_tinker_settings()
    assert settings.name == "Tinker"
    assert settings.min_level == 3
    assert settings.chance == 0.3
    assert settings.glyph == "¶"
    # Strip 15 + 5/depth; reroll 40 + 10/depth (forge imbue is
    # 30 + 10/depth: stripping is cheaper, rerolling a little more).
    assert (remove_at(3), remove_at(5), remove_at(10)) == (30, 40, 65)
    assert (reroll_at(3), reroll_at(5), reroll_at(10)) == (70, 90, 140)


def test_tinker_settings_validation_falls_back_safely():
    settings = tinker_settings_from_template(
        {
            "chance": 7,
            "min_level": -2,
            "glyph": "toolong",
            "color": [999, 0, 0],
            "remove_base_cost": -50,
            "reroll_cost_per_level": "lots",
        }
    )
    assert settings.chance == 1.0
    assert settings.min_level == 1
    assert settings.glyph == "t"
    assert settings.color == (215, 155, 95)
    assert settings.remove_base_cost == 0
    assert settings.reroll_cost_per_level == 10
    assert tinker_settings_from_template(None).name == "Tinker"
    assert tinker_settings_from_template("junk").chance == 0.3


# -- placement -----------------------------------------------------------------


def test_place_tinker_rules():
    grid = [[FLOOR] * 20 for _ in range(12)]
    rooms = [
        Room(x=1, y=1, width=8, height=10),
        Room(x=11, y=1, width=8, height=10),
    ]
    settings = load_tinker_settings()
    # Below min level: never.
    assert (
        place_tinker(
            grid, rooms, settings, seed=1, level=2, occupied=set()
        )
        is None
    )
    # Deterministic: same seed, same tile (or same absence).
    first = place_tinker(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    second = place_tinker(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    assert (first is None) == (second is None)
    if first is not None:
        assert first.position == second.position
    # Occupied tiles and the spawn room are never chosen.
    placed = 0
    for seed in range(60):
        tinker = place_tinker(
            grid,
            rooms,
            settings,
            seed=seed,
            level=6,
            occupied={(15, 5)},
        )
        if tinker is None:
            continue
        placed += 1
        assert tinker.position != (15, 5)
        assert tinker.position[0] >= 11  # beyond the spawn room
        assert not tinker.spent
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
    )


def test_tinker_placement_never_changes_a_seeds_floor(monkeypatch):
    # The tinker has its own stream and claims only its own tile:
    # removing him leaves the layout, spawns, shrines, and the
    # merchant exactly as they were.
    for seed in (1, 7, 42, 1234):
        for level in (3, 5, 6, 10):
            with_tinker = Game(seed=seed)
            with_tinker.level = level
            with_tinker._generate_level()
            monkeypatch.setattr(
                Game, "_spawn_tinker", lambda self: None
            )
            without = Game(seed=seed)
            without.level = level
            without._generate_level()
            monkeypatch.undo()
            assert without.tinker is None
            assert _floor_snapshot(without) == _floor_snapshot(
                with_tinker
            )


def test_tinker_appears_on_some_floors_from_level_3():
    present = 0
    for seed in range(100):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        if game.tinker is not None:
            present += 1
            # Never on a claimed tile.
            assert game.tinker.position != game.stairs
            assert game.tinker.position != game.player.position
            if game.merchant is not None:
                assert (
                    game.tinker.position != game.merchant.position
                )
            assert all(
                game.tinker.position != s.position
                for s in game.shrines
            )
    # 30% chance: some floors, not every floor.
    assert 10 <= present <= 60
    # Never on level 2.
    for seed in range(20):
        game = Game(seed=seed)
        game.level = 2
        game._generate_level()
        assert game.tinker is None


# -- bumping and the choice ----------------------------------------------------


def test_bumping_the_tinker_opens_the_bench_for_free():
    game = open_game()
    game.level = 5
    arm(game, "sword", "lifesteal")
    game.tinker = bench()
    turns = game.turn_count
    game.player_move(1, 0)
    # The bump spends no turn and the hero does not move onto him.
    assert game.player.position == (5, 5)
    assert game.turn_count == turns
    assert game.overlay == "tinker"
    assert any("Tinker (¶)" in m for m in game.log)
    lines = game.tinker_lines()
    assert any("Tinker" in line for line in lines)
    # Both services are named with their depth-scaled prices.
    assert any("strip" in line and "40 gold" in line for line in lines)
    assert any("reroll" in line and "90 gold" in line for line in lines)
    assert any("Vampiric" in line for line in lines)


def test_decline_is_free_and_the_tinker_stays_ready():
    game = open_game()
    game.level = 5
    arm(game, "sword", "lifesteal")
    game.tinker = bench()
    game.gold = 200
    game.player_move(1, 0)
    assert game.decline_tinker()
    assert game.overlay is None
    assert game.gold == 200
    assert not game.tinker.spent
    assert game.player.weapon_enchant == "lifesteal"
    # And the bench can be opened again.
    assert game.open_tinker()
    assert game.overlay == "tinker"


# -- strip ---------------------------------------------------------------------


def test_strip_removes_the_enchantment_and_spends_the_bench():
    game = open_game()
    game.level = 5
    arm(game, "sword", "lifesteal")
    game.tinker = bench()
    game.gold = 200
    game.player_move(1, 0)
    assert game.choose_tinker_remove()
    assert game.player.weapon_enchant == ""
    assert game.player.weapon_lifesteal == 0
    assert game.player.weapon_name == "Sword"
    assert game.gold == 200 - remove_at(5)
    assert game.tinker.spent
    assert game.overlay is None
    assert any("strips" in m for m in game.log)


def test_strip_plus_one_restores_the_base_bonus():
    game = open_game()
    game.level = 3
    arm(game, "sword", "plus_one")
    base = game.player.weapon_bonus
    game.tinker = bench()
    game.gold = 100
    game.player_move(1, 0)
    assert game.choose_tinker_remove()
    assert game.player.weapon_bonus == base - 1
    assert game.player.weapon_name == "Sword"
    assert game.gold == 100 - remove_at(3)


# -- reroll --------------------------------------------------------------------


def test_reroll_swaps_for_a_different_enchantment():
    game = open_game()
    game.level = 8
    arm(game, "axe", "lifesteal")
    game.tinker = bench()
    game.gold = 300
    game.player_move(1, 0)
    assert game.choose_tinker_reroll()
    # The melee pool at level 8 is plus_one/lifesteal/frostbrand/
    # stormbrand/venombrand/voidbrand/dawnbrand/riftbrand/reaperbrand;
    # carrying lifesteal, the reroll lands on one of the others.
    assert game.player.weapon_enchant in (
        "plus_one", "frostbrand", "stormbrand", "venombrand", "voidbrand",
        "dawnbrand", "riftbrand", "reaperbrand",
    )
    assert game.player.weapon_lifesteal == 0
    if game.player.weapon_enchant == "plus_one":
        assert game.player.weapon_name == "Axe +1"
    assert game.gold == 300 - reroll_at(8)
    assert game.tinker.spent
    assert game.overlay is None


def test_reroll_never_returns_the_carried_enchantment():
    enchantments = load_enchantments()
    for level in (3, 4, 6, 10):
        for seed in range(40):
            for carried in ("plus_one", "lifesteal"):
                result = choose_reroll_enchantment(
                    random.Random(seed),
                    enchantments,
                    kind="melee_weapon",
                    level=level,
                    exclude_key=carried,
                )
                if carried == "plus_one" and level < 4:
                    # Nothing else is legal at depth 3.
                    assert result is None
                else:
                    assert result is not None
                    assert result.key != carried
                    assert result.applies_to("melee_weapon", level)


def test_reroll_with_an_empty_pool_refuses_free():
    game = open_game()
    game.level = 3
    arm(game, "sword", "plus_one")
    game.tinker = bench()
    game.gold = 500
    game.player_move(1, 0)
    lines = game.tinker_lines()
    assert any("no other enchantment" in line for line in lines)
    assert not game.choose_tinker_reroll()
    assert game.player.weapon_enchant == "plus_one"
    assert game.gold == 500
    assert not game.tinker.spent
    # Stripping is still on the table.
    assert game.choose_tinker_remove()
    assert game.player.weapon_enchant == ""


def test_declining_first_never_changes_the_reroll():
    # The roll draws from the floor's own stream, so closing and
    # reopening the bench cannot fish for a better result.
    outcomes = []
    for decline_first in (False, True):
        game = open_game()
        game.level = 9
        # Seed 34: the reroll lands on lifesteal with reaperbrand
        # in the pool (seed 10 drew reaperbrand once it joined;
        # seed 1 drew lifesteal in the dawnbrand era before that).
        game.seed = 34
        arm(game, "axe", "plus_one")
        game.tinker = bench()
        game.gold = 500
        game.player_move(1, 0)
        if decline_first:
            assert game.decline_tinker()
            assert game.open_tinker()
        assert game.choose_tinker_reroll()
        outcomes.append(game.player.weapon_enchant)
    assert outcomes[0] == outcomes[1] == "lifesteal"


# -- one service, refusals -------------------------------------------------------


def test_one_service_per_tinker():
    game = open_game()
    game.level = 6
    arm(game, "sword", "lifesteal")
    game.tinker = bench()
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_tinker_remove()
    # The bench is packed away: bumping him again opens nothing.
    game.player.position = (5, 5)
    assert not game.open_tinker()
    assert game.overlay is None
    assert any("packed away" in m for m in game.log)
    assert not game.choose_tinker_reroll()
    assert game.gold == 500 - remove_at(6)


def test_unenchanted_weapon_refuses_both_services_free():
    game = open_game()
    game.level = 5
    arm(game)  # plain sword, no enchantment
    game.tinker = bench()
    game.gold = 200
    game.player_move(1, 0)
    assert game.overlay == "tinker"
    lines = game.tinker_lines()
    assert any("carries no enchantment" in line for line in lines)
    assert not game.choose_tinker_remove()
    assert not game.choose_tinker_reroll()
    assert game.gold == 200
    assert not game.tinker.spent


def test_no_weapon_refuses_both_services_free():
    game = open_game()
    game.level = 5
    game.player.weapon_key = ""
    game.player.weapon_enchant = ""
    game.tinker = bench()
    game.gold = 200
    game.player_move(1, 0)
    lines = game.tinker_lines()
    assert any("no melee weapon" in line for line in lines)
    assert not game.choose_tinker_remove()
    assert not game.choose_tinker_reroll()
    assert game.gold == 200
    assert not game.tinker.spent


def test_too_little_gold_refuses_and_spends_nothing():
    game = open_game()
    game.level = 5
    arm(game, "sword", "lifesteal")
    game.tinker = bench()
    game.gold = remove_at(5) - 1
    game.player_move(1, 0)
    assert not game.choose_tinker_remove()
    assert game.player.weapon_enchant == "lifesteal"
    assert game.gold == remove_at(5) - 1
    assert not game.tinker.spent
    assert any("wants" in m and "gold" in m for m in game.log)


# -- minimap, HUD, rendering ------------------------------------------------------


def test_minimap_marks_the_tinker_only_once_explored():
    game = open_game()
    game.tinker = bench()
    game.explored = set()
    assert game.minimap_markers()["tinker"] is None
    game.explored = {(6, 5)}
    assert game.minimap_markers()["tinker"] == ((6, 5), False)
    game.tinker.spent = True
    assert game.minimap_markers()["tinker"] == ((6, 5), True)
    # The hammer silhouette is its own shape.
    assert MARKER_SHAPES["tinker"] == "hammer_outline"
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    points = marker_points("tinker", (10, 10), 5)
    assert len(points) == 8
    assert len(set(points)) == 8


def test_tinker_colors_in_every_palette():
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "tinker")
        assert semantic_color(palette, "minimap_tinker")


def test_hud_names_an_explored_tinker():
    game = open_game()
    game.tinker = bench()
    game.explored = set()
    assert not any("TINKER" in line for line in game.hud_lines())
    game.explored = {(6, 5)}
    assert any(
        "TINKER ¶ READY" in line for line in game.hud_lines()
    )
    game.tinker.spent = True
    assert any(
        "TINKER ¶ SPENT" in line for line in game.hud_lines()
    )


def test_draw_tinker_renders_in_both_modes():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    for mode in ("sprites", "shapes"):
        for spent in (False, True):
            sprites.draw_tinker(
                screen, bench(position=(0, 0), spent=spent),
                font, tile=32, mode=mode,
            )
    # A ready tinker paints his tile (bench, anvil, keeper).
    screen.fill((0, 0, 0))
    sprites.draw_tinker(
        screen, bench(position=(0, 0)), font, tile=32, mode="sprites"
    )
    pixels = {
        screen.get_at((x, y))[:3]
        for x in range(32)
        for y in range(32)
    }
    assert len(pixels) > 2


# -- saves ------------------------------------------------------------------------


def _game_with_tinker():
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        if game.tinker is not None:
            return game
    raise AssertionError("no tinker in 200 seeded level-5 floors")


def test_save_load_preserves_the_tinker_and_his_state():
    game = _game_with_tinker()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.tinker == game.tinker
    assert not loaded.tinker.spent
    game.tinker.spent = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.tinker == game.tinker
    assert loaded.tinker.spent


def test_save_load_after_a_service_keeps_weapon_and_spent_bench():
    game = open_game()
    game.level = 8
    arm(game, "axe", "lifesteal")
    game.tinker = bench()
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_tinker_reroll()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player.weapon_enchant == game.player.weapon_enchant
    assert loaded.player.weapon_enchant != "lifesteal"
    assert loaded.player.weapon_name == game.player.weapon_name
    assert loaded.gold == game.gold
    assert loaded.tinker is not None and loaded.tinker.spent


def test_old_saves_without_a_tinker_load_with_none():
    game = _game_with_tinker()
    data = copy.deepcopy(game.to_save_data())
    data.pop("tinker", None)
    loaded = Game.from_save_data(data)
    assert loaded.tinker is None


def test_a_tinker_on_an_impossible_tile_is_rejected():
    game = _game_with_tinker()
    data = copy.deepcopy(game.to_save_data())
    data["tinker"]["position"] = list(game.stairs)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    if game.merchant is not None:
        data = copy.deepcopy(game.to_save_data())
        data["tinker"]["position"] = list(game.merchant.position)
        with pytest.raises(SaveError):
            Game.from_save_data(data)


# -- localization -------------------------------------------------------------------


def test_bump_log_and_help_table_explain_the_tinker():
    game = open_game()
    arm(game, "sword", "lifesteal")
    game.tinker = bench()
    game.player_move(1, 0)
    assert any(
        "Tinker (¶)" in m and "reroll" in m for m in game.log
    )
    assert (
        "The Tinker — rework your weapon's enchantment"
        in game.tinker_lines()
    )
    assert "strip" in game.t("help_tinker", glyph="¶")
