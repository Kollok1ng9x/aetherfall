"""The Jeweler: placement, re-cut/appraisal services, saves, minimap."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.amulets import (
    AMULET_KEYS,
    equip_amulet,
    force_equip_amulet,
    passive_for,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.items import item_from_template
from aetherfall.core.jeweler import (
    JEWELER_STREAM_OFFSET,
    RECUT_STREAM_OFFSET,
    Jeweler,
    choose_recut_amulet,
    jeweler_recut_cost,
    jeweler_sell_value,
    jeweler_settings_from_template,
    place_jeweler,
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
from aetherfall.main import Game, load_item_templates, load_jeweler_settings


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
    game.beastmaster = None
    game.jeweler = None
    game.stairs = (18, 10)
    game.explored = set()
    game.mapped_tiles = set()
    game.inventory = {}
    game._update_fov()
    return game


def bench(position=(6, 5), **kw):
    values = {"position": position}
    values.update(kw)
    return Jeweler(**values)


def recut_fee_at(level):
    return jeweler_recut_cost(load_jeweler_settings(), level)


def sell_value_at(level):
    return jeweler_sell_value(load_jeweler_settings(), level)


def wear(game, key):
    """Equip amulet ``key`` on the hero through the normal path."""
    item = item_from_template(
        key, load_item_templates()[key], game.player.position
    )
    equipped, _message, _replaced = equip_amulet(game.player, item)
    assert equipped
    assert game.player.amulet_key == key


def hero(**overrides):
    fields = {
        "name": "Hero", "hp": 40, "max_hp": 40, "attack": 8,
        "defense": 2, "speed": 10, "position": (5, 5),
    }
    fields.update(overrides)
    return Fighter(**fields)


# -- data and cost math ------------------------------------------------------


def test_jeweler_data_and_settings_are_data_driven():
    settings = load_jeweler_settings()
    assert settings.name == "Jeweler"
    assert settings.min_level == 2
    assert settings.chance == 0.3
    assert settings.glyph == "◊"
    # Re-cut fee 40 + 10/depth (the tinker reroll's curve);
    # sell value 20 + 5/depth (the cartographer's curve).
    assert (recut_fee_at(2), recut_fee_at(5), recut_fee_at(10)) == (
        60, 90, 140,
    )
    assert (sell_value_at(2), sell_value_at(5), sell_value_at(10)) == (
        30, 45, 70,
    )
    assert JEWELER_STREAM_OFFSET == 47
    assert RECUT_STREAM_OFFSET == 48


def test_jeweler_settings_validation_falls_back_safely():
    settings = jeweler_settings_from_template(
        {
            "chance": 7,
            "min_level": -2,
            "glyph": "toolong",
            "color": [999, 0, 0],
            "recut_base_cost": -50,
            "sell_value_per_level": "lots",
        }
    )
    assert settings.chance == 1.0
    assert settings.min_level == 1
    assert settings.glyph == "t"
    assert settings.color == (232, 84, 130)
    assert settings.recut_base_cost == 0
    assert settings.sell_value_per_level == 5
    assert jeweler_settings_from_template(None).name == "Jeweler"
    assert jeweler_settings_from_template("junk").chance == 0.3


# -- placement -----------------------------------------------------------------


def test_place_jeweler_rules():
    grid = [[FLOOR] * 20 for _ in range(12)]
    rooms = [
        Room(x=1, y=1, width=8, height=10),
        Room(x=11, y=1, width=8, height=10),
    ]
    settings = load_jeweler_settings()
    # Below min level: never.
    assert (
        place_jeweler(grid, rooms, settings, seed=1, level=1, occupied=set())
        is None
    )
    # Deterministic: same seed, same tile (or same absence).
    first = place_jeweler(grid, rooms, settings, seed=5, level=5, occupied=set())
    second = place_jeweler(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    assert (first is None) == (second is None)
    if first is not None:
        assert first.position == second.position
    # Occupied tiles and the spawn room are never chosen.
    placed = 0
    for seed in range(60):
        jeweler = place_jeweler(
            grid, rooms, settings, seed=seed, level=6, occupied={(15, 5)}
        )
        if jeweler is None:
            continue
        placed += 1
        assert jeweler.position != (15, 5)
        assert jeweler.position[0] >= 11  # beyond the spawn room
        assert not jeweler.spent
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
        (game.alchemist.position if game.alchemist is not None else None),
        (
            game.beastmaster.position
            if game.beastmaster is not None
            else None
        ),
        [(f.position, f.spent) for f in game.campfires],
        (game.god_shrine.position if game.god_shrine is not None else None),
        [npc.position for npc in game.npcs],
    )


def test_jeweler_placement_never_changes_a_seeds_floor(monkeypatch):
    # The jeweler has his own stream and claims only his own
    # tile: removing him leaves the layout, spawns, shrines, the
    # merchant, the tinker, the cartographer, the alchemist,
    # the beastmaster, fires, altars, and wanderers exactly as
    # they were.
    for seed in (1, 7, 42, 1234):
        for level in (2, 5, 6, 10):
            with_jeweler = Game(seed=seed)
            with_jeweler.level = level
            with_jeweler._generate_level()
            monkeypatch.setattr(Game, "_spawn_jeweler", lambda self: None)
            without = Game(seed=seed)
            without.level = level
            without._generate_level()
            monkeypatch.undo()
            assert without.jeweler is None
            assert _floor_snapshot(without) == _floor_snapshot(with_jeweler)


def test_jeweler_appears_on_some_floors_from_level_2():
    present = 0
    for seed in range(100):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        if game.jeweler is not None:
            present += 1
            # Never on a claimed tile.
            assert game.jeweler.position != game.stairs
            assert game.jeweler.position != game.player.position
            for other in (
                game.merchant,
                game.tinker,
                game.cartographer,
                game.alchemist,
                game.beastmaster,
            ):
                if other is not None:
                    assert game.jeweler.position != other.position
            assert all(
                game.jeweler.position != s.position for s in game.shrines
            )
            if game.aether_font is not None:
                assert game.jeweler.position != game.aether_font.position
            if game.gamblers_chest is not None:
                assert game.jeweler.position != game.gamblers_chest.position
            if game.portals is not None:
                assert game.jeweler.position not in game.portals.positions()
    # 30% chance: some floors, not every floor.
    assert 10 <= present <= 60
    # Never below level 2.
    for seed in range(20):
        game = Game(seed=seed)
        game.level = 1
        game._generate_level()
        assert game.jeweler is None


# -- bumping and the choice ----------------------------------------------------


def test_bumping_the_jeweler_opens_the_bench_for_free():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "wardstone_amulet")
    game.gold = 200
    turns = game.turn_count
    game.player_move(1, 0)
    # The bump spends no turn and the hero does not move onto him.
    assert game.player.position == (5, 5)
    assert game.turn_count == turns
    assert game.overlay == "jeweler"
    assert any("Jeweler (◊)" in m for m in game.log)
    lines = game.jeweler_lines()
    # The worn amulet and its passive are named.
    assert any("Wardstone Amulet" in line for line in lines)
    assert any("+1 defense" in line for line in lines)
    # Both services are named with their depth-scaled prices.
    assert any("90 gold" in line for line in lines)
    assert any("45 gold" in line for line in lines)
    assert any(line.startswith("1 ") for line in lines)
    assert any(line.startswith("2 ") for line in lines)


def test_decline_is_free_and_the_jeweler_stays_ready():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "briar_amulet")
    game.gold = 200
    game.player_move(1, 0)
    assert game.decline_jeweler()
    assert game.overlay is None
    assert game.gold == 200
    assert not game.jeweler.spent
    assert game.player.amulet_key == "briar_amulet"
    # And the bench can be opened again.
    assert game.open_jeweler()
    assert game.overlay == "jeweler"


# -- the re-cut draw -------------------------------------------------------------


def test_recut_draw_never_returns_the_worn_amulet():
    for seed in range(100):
        for worn in AMULET_KEYS:
            result = choose_recut_amulet(random.Random(seed), worn)
            assert result in AMULET_KEYS
            assert result != worn
    # Deterministic: same seed and worn amulet, same stone.
    assert choose_recut_amulet(random.Random(7), "briar_amulet") == (
        choose_recut_amulet(random.Random(7), "briar_amulet")
    )


def _expected_recut(game, worn_key):
    return choose_recut_amulet(
        random.Random(game._level_seed() + RECUT_STREAM_OFFSET), worn_key
    )


def test_recut_replaces_the_amulet_and_swaps_its_effects():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "briar_amulet")
    assert game.player.amulet_thorns == 1
    game.gold = 200
    game.player_move(1, 0)
    expected = _expected_recut(game, "briar_amulet")
    assert game.choose_jeweler_recut()
    # A different amulet — the one the floor's stream fixed.
    assert game.player.amulet_key == expected
    assert game.player.amulet_key != "briar_amulet"
    # The old passive's hooks are gone; the new one's are live.
    passive = passive_for(game.player.amulet_passive)
    assert game.player.amulet_thorns == passive.thorns
    assert game.player.amulet_defense == passive.defense
    assert game.player.amulet_gold_percent == passive.gold_percent
    assert game.gold == 200 - recut_fee_at(5)
    assert game.jeweler.spent
    assert game.overlay is None
    assert any("re-cuts your" in m for m in game.log)
    # The old amulet was consumed by the re-cutting: it is not
    # lying on the floor.
    assert all(item.key != "briar_amulet" for item in game.items)


def test_recut_cannot_be_fished_by_declining_or_reloading():
    results = []
    for _ in range(2):
        game = open_game()
        game.level = 5
        game.jeweler = bench()
        wear(game, "gilded_amulet")
        game.gold = 500
        game.player_move(1, 0)
        assert game.decline_jeweler()
        assert game.open_jeweler()
        assert game.choose_jeweler_recut()
        results.append(game.player.amulet_key)
    # Save/reload between opening and choosing changes nothing
    # either: the draw is re-seeded from the floor's stream.
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "gilded_amulet")
    game.gold = 500
    game.player_move(1, 0)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.jeweler is not None and not loaded.jeweler.spent
    assert loaded.open_jeweler()
    assert loaded.choose_jeweler_recut()
    results.append(loaded.player.amulet_key)
    assert results[0] == results[1] == results[2]
    assert results[0] != "gilded_amulet"


def test_recut_away_from_vitality_clamps_hp_to_the_reduced_max():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    base_max = game.player.max_hp
    wear(game, "vitality_amulet")
    assert game.player.max_hp == base_max + 5
    game.player.hp = game.player.max_hp  # full on the raised max
    game.gold = 200
    game.player_move(1, 0)
    assert game.choose_jeweler_recut()
    assert game.player.amulet_key != "vitality_amulet"
    # The normal unequip rule: max HP falls by 5 and current HP
    # clamps down to the reduced maximum.
    assert game.player.max_hp == base_max
    assert game.player.hp == base_max


def test_recut_into_vitality_raises_max_hp_and_heals_with_it():
    # Find a floor whose fixed draw turns a wardstone into the
    # vitality amulet, then play it end to end.
    game = None
    for seed in range(200):
        candidate = Game(seed=seed)
        candidate.level = 5
        candidate._generate_level()
        if _expected_recut(candidate, "wardstone_amulet") == (
            "vitality_amulet"
        ):
            game = candidate
            break
    assert game is not None, "no seed in 200 draws wardstone->vitality"
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.jeweler = bench()
    game.stairs = (18, 10)
    wear(game, "wardstone_amulet")
    base_max = game.player.max_hp
    hp_before = game.player.hp
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_jeweler_recut()
    assert game.player.amulet_key == "vitality_amulet"
    # The level-growth rule a normal equip follows: max HP
    # rises by the gain and HP rises with it.
    assert game.player.max_hp == base_max + 5
    assert game.player.hp == hp_before + 5


def test_force_equip_amulet_follows_the_normal_vitality_rule():
    fighter = hero()
    wear_item = item_from_template(
        "vitality_amulet", load_item_templates()["vitality_amulet"], (5, 5)
    )
    equipped, replaced = force_equip_amulet(fighter, wear_item)
    assert equipped and replaced == ""
    assert (fighter.max_hp, fighter.hp) == (45, 45)
    # Swapping away at full health clamps into the reduced max.
    ward_item = item_from_template(
        "wardstone_amulet", load_item_templates()["wardstone_amulet"], (5, 5)
    )
    equipped, replaced = force_equip_amulet(fighter, ward_item)
    assert equipped and replaced == "vitality_amulet"
    assert (fighter.max_hp, fighter.hp) == (40, 40)
    assert fighter.amulet_defense == 1
    # A non-amulet is refused.
    potion = item_from_template(
        "health_potion", load_item_templates()["health_potion"], (5, 5)
    )
    assert force_equip_amulet(fighter, potion) == (False, "")
    assert fighter.amulet_key == "wardstone_amulet"


def test_too_little_gold_for_a_recut_refuses_and_spends_nothing():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "wardstone_amulet")
    game.gold = recut_fee_at(5) - 1
    game.player_move(1, 0)
    assert not game.choose_jeweler_recut()
    assert game.gold == recut_fee_at(5) - 1
    assert game.player.amulet_key == "wardstone_amulet"
    assert not game.jeweler.spent
    assert any("wants" in m and "gold" in m for m in game.log)


def test_one_service_per_jeweler():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "wardstone_amulet")
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_jeweler_recut()
    gold_after = game.gold
    worn_after = game.player.amulet_key
    # The bench is still: bumping him again opens nothing.
    game.player.position = (5, 5)
    assert not game.open_jeweler()
    assert game.overlay is None
    assert any("bench is still" in m for m in game.log)
    assert not game.choose_jeweler_sell()
    assert game.gold == gold_after
    assert game.player.amulet_key == worn_after


# -- appraisal / sale ------------------------------------------------------------


def test_selling_the_amulet_credits_gold_and_empties_the_slot():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "gilded_amulet")
    assert game.player.amulet_gold_percent == 10
    game.gold = 100
    earned_before = game.run_stats.gold_earned
    game.player_move(1, 0)
    assert game.choose_jeweler_sell()
    assert game.gold == 100 + sell_value_at(5)
    # Sale gold is trade, not earnings (the buy-back rule).
    assert game.run_stats.gold_earned == earned_before
    # The slot is empty and the passive has reverted.
    assert game.player.amulet_key == ""
    assert game.player.amulet_name == ""
    assert game.player.amulet_gold_percent == 0
    assert game.jeweler.spent
    assert game.overlay is None
    assert any("buys your" in m for m in game.log)


def test_selling_a_vitality_amulet_clamps_hp_like_an_unequip():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    base_max = game.player.max_hp
    wear(game, "vitality_amulet")
    game.player.hp = game.player.max_hp
    game.gold = 0
    game.player_move(1, 0)
    assert game.choose_jeweler_sell()
    assert game.player.max_hp == base_max
    assert game.player.hp == base_max
    assert game.gold == sell_value_at(5)


# -- no amulet worn ----------------------------------------------------------------


def test_a_hero_without_an_amulet_is_refused_plainly_and_free():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    game.gold = 500
    game.player_move(1, 0)
    assert game.overlay == "jeweler"
    lines = game.jeweler_lines()
    assert any("wear no amulet" in line for line in lines)
    assert not game.choose_jeweler_recut()
    assert not game.choose_jeweler_sell()
    assert game.gold == 500
    assert not game.jeweler.spent
    assert any("wear no amulet" in m for m in game.log)


# -- minimap, HUD, rendering ------------------------------------------------------


def test_minimap_marks_the_jeweler_only_once_explored():
    game = open_game()
    game.jeweler = bench()
    game.explored = set()
    assert game.minimap_markers()["jeweler"] is None
    game.explored = {(6, 5)}
    assert game.minimap_markers()["jeweler"] == ((6, 5), False)
    game.jeweler.spent = True
    assert game.minimap_markers()["jeweler"] == ((6, 5), True)
    # The gem silhouette is its own shape.
    assert MARKER_SHAPES["jeweler"] == "gem_outline"
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    points = marker_points("jeweler", (10, 10), 5)
    assert len(points) == 5
    assert len(set(points)) == 5


def test_jeweler_colors_in_every_palette():
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "jeweler")
        assert semantic_color(palette, "minimap_jeweler")


def test_hud_names_an_explored_jeweler():
    game = open_game()
    game.jeweler = bench()
    game.explored = set()
    assert not any("JEWELER" in line for line in game.hud_lines())
    game.explored = {(6, 5)}
    assert any("JEWELER ◊ READY" in line for line in game.hud_lines())
    game.jeweler.spent = True
    assert any("JEWELER ◊ SPENT" in line for line in game.hud_lines())


def test_draw_jeweler_renders_in_both_modes():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    for mode in ("sprites", "shapes"):
        for spent in (False, True):
            sprites.draw_jeweler(
                screen, bench(position=(0, 0), spent=spent),
                font, tile=32, mode=mode,
            )
    # A ready jeweler paints his tile (cutter, bench, gem).
    screen.fill((0, 0, 0))
    sprites.draw_jeweler(
        screen, bench(position=(0, 0)), font, tile=32, mode="sprites"
    )
    pixels = {
        screen.get_at((x, y))[:3]
        for x in range(32)
        for y in range(32)
    }
    assert len(pixels) > 2


# -- saves ------------------------------------------------------------------------


def _game_with_jeweler():
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        if game.jeweler is not None:
            return game
    raise AssertionError("no jeweler in 200 seeded level-5 floors")


def test_save_load_preserves_the_jeweler_and_his_state():
    game = _game_with_jeweler()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.jeweler == game.jeweler
    assert not loaded.jeweler.spent
    game.jeweler.spent = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.jeweler == game.jeweler
    assert loaded.jeweler.spent


def test_save_load_after_a_recut_keeps_the_new_amulet_and_spent_bench():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "briar_amulet")
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_jeweler_recut()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player.amulet_key == game.player.amulet_key
    assert loaded.player.amulet_key != "briar_amulet"
    assert loaded.player.amulet_thorns == game.player.amulet_thorns
    assert loaded.player.amulet_defense == game.player.amulet_defense
    assert loaded.gold == game.gold
    assert loaded.jeweler is not None and loaded.jeweler.spent


def test_save_load_after_a_sale_keeps_the_empty_slot():
    game = open_game()
    game.level = 5
    game.jeweler = bench()
    wear(game, "gilded_amulet")
    game.gold = 100
    game.player_move(1, 0)
    assert game.choose_jeweler_sell()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player.amulet_key == ""
    assert loaded.gold == game.gold
    assert loaded.jeweler is not None and loaded.jeweler.spent


def test_old_saves_without_a_jeweler_load_with_none():
    game = _game_with_jeweler()
    data = copy.deepcopy(game.to_save_data())
    data.pop("jeweler", None)
    loaded = Game.from_save_data(data)
    assert loaded.jeweler is None


def test_a_jeweler_on_an_impossible_tile_is_rejected():
    game = _game_with_jeweler()
    data = copy.deepcopy(game.to_save_data())
    data["jeweler"]["position"] = list(game.stairs)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    for other in (
        game.merchant,
        game.tinker,
        game.cartographer,
        game.alchemist,
        game.beastmaster,
    ):
        if other is not None:
            data = copy.deepcopy(game.to_save_data())
            data["jeweler"]["position"] = list(other.position)
            with pytest.raises(SaveError):
                Game.from_save_data(data)


# -- localization -------------------------------------------------------------------


def test_bump_log_and_help_table_explain_the_jeweler():
    game = open_game()
    game.jeweler = bench()
    wear(game, "wardstone_amulet")
    game.player_move(1, 0)
    assert any(
        "Jeweler (◊)" in m and "re-cut" in m for m in game.log
    )
    assert (
        "The Jeweler — re-cut or sell your amulet"
        in game.jeweler_lines()
    )
    assert "re-cuts" in game.t("help_jeweler", glyph="◊")
