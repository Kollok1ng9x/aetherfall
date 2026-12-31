"""The Alchemist: placement, transmutation service, saves, minimap."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.alchemist import (
    ALCHEMIST_STREAM_OFFSET,
    TRANSMUTE_POOL,
    TRANSMUTE_STREAM_OFFSET,
    Alchemist,
    alchemist_settings_from_template,
    alchemist_transmute_cost,
    carried_brewables,
    choose_transmutation,
    place_alchemist,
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
from aetherfall.main import Game, load_alchemist_settings, load_item_templates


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
    game.alchemist = None
    game.alchemist_offer = None
    game.stairs = (18, 10)
    game.explored = set()
    game.mapped_tiles = set()
    game.inventory = {}
    game._update_fov()
    return game


def give(game, key, count=1):
    game.inventory[key] = game.inventory.get(key, 0) + count


def bench(position=(6, 5), **kw):
    values = {"position": position}
    values.update(kw)
    return Alchemist(**values)


def fee_at(level):
    return alchemist_transmute_cost(load_alchemist_settings(), level)


def expected_brew(game):
    return choose_transmutation(
        random.Random(game._level_seed() + TRANSMUTE_STREAM_OFFSET)
    )


# -- data and cost math ------------------------------------------------------


def test_alchemist_data_and_settings_are_data_driven():
    settings = load_alchemist_settings()
    assert settings.name == "Alchemist"
    assert settings.min_level == 3
    assert settings.chance == 0.3
    assert settings.glyph == "Æ"
    # Transmute fee 10 + 2/depth (forge imbue is 30 + 10/depth;
    # the real price is the two drinkables handed over).
    assert (fee_at(3), fee_at(5), fee_at(10)) == (16, 20, 30)
    assert ALCHEMIST_STREAM_OFFSET == 44
    assert TRANSMUTE_STREAM_OFFSET == 45


def test_alchemist_settings_validation_falls_back_safely():
    settings = alchemist_settings_from_template(
        {
            "chance": 7,
            "min_level": -2,
            "glyph": "toolong",
            "color": [999, 0, 0],
            "transmute_base_cost": -50,
            "transmute_cost_per_level": "lots",
        }
    )
    assert settings.chance == 1.0
    assert settings.min_level == 1
    assert settings.glyph == "t"
    assert settings.color == (178, 120, 230)
    assert settings.transmute_base_cost == 0
    assert settings.transmute_cost_per_level == 2
    assert alchemist_settings_from_template(None).name == "Alchemist"
    assert alchemist_settings_from_template("junk").chance == 0.3


# -- the brew rules ------------------------------------------------------------


def test_carried_brewables_counts_only_drinkables_in_order():
    templates = load_item_templates()
    inventory = {
        "briar_draught": 1,
        "health_potion": 2,
        "blink_scroll": 3,
        "stun_bomb": 1,
        "antidote": 0,
        "sword": 1,
    }
    # Potions and consumables only (no scrolls, bombs, or gear),
    # zero counts excluded, canonical order (health before briar).
    assert carried_brewables(inventory, templates) == [
        ("health_potion", 2),
        ("briar_draught", 1),
    ]
    # A data-driven drinkable outside the canonical order still
    # brews, sorted after the known ones.
    templates = dict(templates)
    templates["moon_tea"] = {"kind": "potion", "name": "Moon Tea"}
    inventory["moon_tea"] = 1
    assert carried_brewables(inventory, templates)[-1] == ("moon_tea", 1)


def test_transmutation_pool_is_rare_drinkables_only():
    pool_keys = {key for key, _weight in TRANSMUTE_POOL}
    templates = load_item_templates()
    # Every prize is a real drinkable template...
    for key in pool_keys:
        assert templates[key]["kind"] in ("potion", "consumable")
    # ...and the two commons never come back.
    assert "health_potion" not in pool_keys
    assert "antidote" not in pool_keys
    # The draw is deterministic and always lands in the pool.
    for seed in range(200):
        first = choose_transmutation(random.Random(seed))
        second = choose_transmutation(random.Random(seed))
        assert first == second
        assert first in pool_keys
    # Over many seeds every prize in the pool can come up.
    seen = {choose_transmutation(random.Random(seed)) for seed in range(500)}
    assert seen == pool_keys


# -- placement -----------------------------------------------------------------


def test_place_alchemist_rules():
    grid = [[FLOOR] * 20 for _ in range(12)]
    rooms = [
        Room(x=1, y=1, width=8, height=10),
        Room(x=11, y=1, width=8, height=10),
    ]
    settings = load_alchemist_settings()
    # Below min level: never.
    assert (
        place_alchemist(grid, rooms, settings, seed=1, level=2, occupied=set())
        is None
    )
    # Deterministic: same seed, same tile (or same absence).
    first = place_alchemist(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    second = place_alchemist(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    assert (first is None) == (second is None)
    if first is not None:
        assert first.position == second.position
    # Occupied tiles and the spawn room are never chosen.
    placed = 0
    for seed in range(60):
        alchemist = place_alchemist(
            grid, rooms, settings, seed=seed, level=6, occupied={(15, 5)}
        )
        if alchemist is None:
            continue
        placed += 1
        assert alchemist.position != (15, 5)
        assert alchemist.position[0] >= 11  # beyond the spawn room
        assert not alchemist.spent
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
        (game.merchant.position if game.merchant is not None else None),
        (game.tinker.position if game.tinker is not None else None),
        (
            game.cartographer.position
            if game.cartographer is not None
            else None
        ),
        [(f.position, f.spent) for f in game.campfires],
        (game.god_shrine.position if game.god_shrine is not None else None),
        [npc.position for npc in game.npcs],
    )


def test_alchemist_placement_never_changes_a_seeds_floor(monkeypatch):
    # The alchemist has his own stream and claims only his own
    # tile: removing him leaves the layout, spawns, shrines, the
    # merchant, the tinker, the cartographer, fires, altars, and
    # wanderers exactly as they were.
    for seed in (1, 7, 42, 1234):
        for level in (3, 5, 6, 10):
            with_alchemist = Game(seed=seed)
            with_alchemist.level = level
            with_alchemist._generate_level()
            monkeypatch.setattr(Game, "_spawn_alchemist", lambda self: None)
            without = Game(seed=seed)
            without.level = level
            without._generate_level()
            monkeypatch.undo()
            assert without.alchemist is None
            assert _floor_snapshot(without) == _floor_snapshot(with_alchemist)


def test_alchemist_appears_on_some_floors_from_level_3():
    present = 0
    for seed in range(100):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        if game.alchemist is not None:
            present += 1
            # Never on a claimed tile.
            assert game.alchemist.position != game.stairs
            assert game.alchemist.position != game.player.position
            for other in (game.merchant, game.tinker, game.cartographer):
                if other is not None:
                    assert game.alchemist.position != other.position
            assert all(
                game.alchemist.position != s.position for s in game.shrines
            )
            if game.aether_font is not None:
                assert game.alchemist.position != game.aether_font.position
            if game.gamblers_chest is not None:
                assert (
                    game.alchemist.position != game.gamblers_chest.position
                )
            if game.portals is not None:
                assert game.alchemist.position not in game.portals.positions()
    # 30% chance: some floors, not every floor.
    assert 10 <= present <= 60
    # Never below level 3.
    for seed in range(20):
        for level in (1, 2):
            game = Game(seed=seed)
            game.level = level
            game._generate_level()
            assert game.alchemist is None


# -- bumping and the choice ----------------------------------------------------


def test_bumping_the_alchemist_opens_the_bench_for_free():
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 2)
    game.gold = 200
    turns = game.turn_count
    game.player_move(1, 0)
    # The bump spends no turn and the hero does not move onto him.
    assert game.player.position == (5, 5)
    assert game.turn_count == turns
    assert game.overlay == "alchemist"
    assert any("Alchemist (Æ)" in m for m in game.log)
    lines = game.alchemist_lines()
    assert any("transmute" in line for line in lines)
    # The service is named with its depth-scaled fee.
    assert any("20 gold" in line for line in lines)
    # The carried drinkables are numbered for the digit keys.
    assert any(line.startswith("1. Health Potion") for line in lines)


def test_decline_is_free_and_the_alchemist_stays_ready():
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 2)
    game.gold = 200
    game.player_move(1, 0)
    # A first offering can be named and then abandoned freely.
    assert game.choose_alchemist_offering(0)
    assert game.alchemist_offer == "health_potion"
    assert game.decline_alchemist()
    assert game.overlay is None
    assert game.alchemist_offer is None
    assert game.gold == 200
    assert game.inventory["health_potion"] == 2
    assert not game.alchemist.spent
    # And the bench can be opened again.
    assert game.open_alchemist()
    assert game.overlay == "alchemist"
    assert game.alchemist_offer is None


# -- transmutation ---------------------------------------------------------------


def test_transmutation_consumes_two_and_brews_one():
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 1)
    give(game, "antidote", 1)
    game.gold = 200
    brew = expected_brew(game)
    game.player_move(1, 0)
    # First press names the offering; nothing is spent yet.
    assert game.choose_alchemist_offering(0)
    assert game.inventory["health_potion"] == 1
    assert game.gold == 200
    # Second press settles: both inputs and the fee are gone,
    # the brew is in the pack, the bench is spent.
    choices = game._alchemist_choices()
    antidote_index = [key for key, _count in choices].index("antidote")
    assert game.choose_alchemist_offering(antidote_index)
    assert game.inventory["health_potion"] == 0
    assert game.inventory["antidote"] == 0
    assert game.inventory[brew] == 1
    assert game.gold == 200 - fee_at(5)
    assert game.alchemist.spent
    assert game.overlay is None
    assert any("hands you" in m for m in game.log)


def test_transmutation_same_kind_twice_needs_two_copies():
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 2)
    game.gold = 200
    brew = expected_brew(game)
    game.player_move(1, 0)
    assert game.choose_alchemist_offering(0)
    # One copy remains selectable, and choosing it settles.
    assert game._alchemist_choices() == [("health_potion", 1)]
    assert game.choose_alchemist_offering(0)
    assert game.inventory["health_potion"] == 0
    assert game.inventory[brew] == 1

    # With a single copy, the kind cannot be offered twice.
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 1)
    give(game, "antidote", 1)
    game.player_move(1, 0)
    assert game.choose_alchemist_offering(0)
    assert game._alchemist_choices() == [("antidote", 1)]


def test_the_brew_is_fixed_for_the_floor_and_cannot_be_fished():
    results = []
    for inputs in (
        ("health_potion", "antidote"),
        ("haste_draught", "ward_charm"),
        ("health_potion", "health_potion"),
    ):
        game = open_game()
        game.level = 5
        game.alchemist = bench()
        for key in inputs:
            give(game, key)
        game.gold = 500
        game.player_move(1, 0)
        # Decline and reopen first: the brew must not change.
        assert game.decline_alchemist()
        assert game.open_alchemist()
        assert game.choose_alchemist_offering(0)
        assert game.choose_alchemist_offering(0)
        results.append(expected_brew(game))
        brewed = [
            key
            for key, count in game.inventory.items()
            if count > 0 and key not in inputs
        ]
        assert brewed == [expected_brew(game)]
    # Same floor, any inputs, same brew.
    assert len(set(results)) == 1


def test_fewer_than_two_drinkables_is_refused_plainly_and_free():
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 1)
    give(game, "blink_scroll", 2)  # scrolls are not drinkables
    game.gold = 200
    game.player_move(1, 0)
    assert game.overlay == "alchemist"
    lines = game.alchemist_lines()
    assert any("fewer than two drinkables" in line for line in lines)
    # No digit settles anything; nothing is spent.
    assert not game.choose_alchemist_offering(0)
    assert game.inventory["health_potion"] == 1
    assert game.gold == 200
    assert not game.alchemist.spent


def test_too_little_gold_at_the_second_offering_refuses_and_spends_nothing():
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 2)
    game.gold = fee_at(5) - 1
    game.player_move(1, 0)
    assert game.choose_alchemist_offering(0)
    assert not game.choose_alchemist_offering(0)
    assert game.inventory["health_potion"] == 2
    assert game.gold == fee_at(5) - 1
    assert not game.alchemist.spent
    assert any("wants" in m and "gold" in m for m in game.log)


def test_one_service_per_alchemist():
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 4)
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_alchemist_offering(0)
    assert game.choose_alchemist_offering(0)
    gold_after = game.gold
    # The flasks are stoppered: bumping him again opens nothing.
    game.player.position = (5, 5)
    assert not game.open_alchemist()
    assert game.overlay is None
    assert any("stoppered" in m for m in game.log)
    assert not game.choose_alchemist_offering(0)
    assert game.gold == gold_after
    assert game.inventory["health_potion"] == 2


# -- minimap, HUD, rendering ------------------------------------------------------


def test_minimap_marks_the_alchemist_only_once_explored():
    game = open_game()
    game.alchemist = bench()
    game.explored = set()
    assert game.minimap_markers()["alchemist"] is None
    game.explored = {(6, 5)}
    assert game.minimap_markers()["alchemist"] == ((6, 5), False)
    game.alchemist.spent = True
    assert game.minimap_markers()["alchemist"] == ((6, 5), True)
    # The flask silhouette is its own shape.
    assert MARKER_SHAPES["alchemist"] == "flask_outline"
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    points = marker_points("alchemist", (10, 10), 5)
    assert len(points) == 6
    assert len(set(points)) == 6


def test_alchemist_colors_in_every_palette():
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "alchemist")
        assert semantic_color(palette, "minimap_alchemist")


def test_hud_names_an_explored_alchemist():
    game = open_game()
    game.alchemist = bench()
    game.explored = set()
    assert not any("ALCHEMIST" in line for line in game.hud_lines())
    game.explored = {(6, 5)}
    assert any("ALCHEMIST Æ READY" in line for line in game.hud_lines())
    game.alchemist.spent = True
    assert any("ALCHEMIST Æ SPENT" in line for line in game.hud_lines())


def test_draw_alchemist_renders_in_both_modes():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    for mode in ("sprites", "shapes"):
        for spent in (False, True):
            sprites.draw_alchemist(
                screen, bench(position=(0, 0), spent=spent),
                font, tile=32, mode=mode,
            )
    # A ready alchemist paints his tile (bench, flasks, keeper).
    screen.fill((0, 0, 0))
    sprites.draw_alchemist(
        screen, bench(position=(0, 0)), font, tile=32, mode="sprites"
    )
    pixels = {
        screen.get_at((x, y))[:3]
        for x in range(32)
        for y in range(32)
    }
    assert len(pixels) > 2


# -- saves ------------------------------------------------------------------------


def _game_with_alchemist():
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        if game.alchemist is not None:
            return game
    raise AssertionError("no alchemist in 200 seeded level-5 floors")


def test_save_load_preserves_the_alchemist_and_his_state():
    game = _game_with_alchemist()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.alchemist == game.alchemist
    assert not loaded.alchemist.spent
    game.alchemist.spent = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.alchemist == game.alchemist
    assert loaded.alchemist.spent


def test_save_load_after_a_transmutation_keeps_the_pack_and_spent_bench():
    game = open_game()
    game.level = 5
    game.alchemist = bench()
    give(game, "health_potion", 2)
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_alchemist_offering(0)
    assert game.choose_alchemist_offering(0)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.inventory == game.inventory
    assert loaded.gold == game.gold
    assert loaded.alchemist is not None and loaded.alchemist.spent


def test_old_saves_without_an_alchemist_load_with_none():
    game = _game_with_alchemist()
    data = copy.deepcopy(game.to_save_data())
    data.pop("alchemist", None)
    loaded = Game.from_save_data(data)
    assert loaded.alchemist is None


def test_an_alchemist_on_an_impossible_tile_is_rejected():
    game = _game_with_alchemist()
    data = copy.deepcopy(game.to_save_data())
    data["alchemist"]["position"] = list(game.stairs)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    for other in (game.merchant, game.tinker, game.cartographer):
        if other is not None:
            data = copy.deepcopy(game.to_save_data())
            data["alchemist"]["position"] = list(other.position)
            with pytest.raises(SaveError):
                Game.from_save_data(data)


# -- localization -------------------------------------------------------------------


def test_bump_log_and_help_table_explain_the_alchemist():
    game = open_game()
    game.alchemist = bench()
    give(game, "health_potion", 2)
    game.player_move(1, 0)
    assert any(
        "Alchemist (Æ)" in m and "transmute" in m for m in game.log
    )
    assert (
        "The Alchemist — transmute two potions"
        in game.alchemist_lines()
    )
    assert "transmutes" in game.t("help_alchemist", glyph="Æ")
