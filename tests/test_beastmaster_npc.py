"""The Beastmaster: placement, training/recruitment, saves, minimap."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.beastmaster import (
    BEASTMASTER_STREAM_OFFSET,
    Beastmaster,
    beastmaster_empower_cost,
    beastmaster_recruit_cost,
    beastmaster_settings_from_template,
    place_beastmaster,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.companion import FETCH_HEAL, ZAP_DAMAGE, ZAP_EMPOWER_BONUS
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.minimap import MARKER_SHAPES, marker_points
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, load_beastmaster_settings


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
    game.stairs = (18, 10)
    game.explored = set()
    game.mapped_tiles = set()
    game.inventory = {}
    game._update_fov()
    return game


def camp(position=(6, 5), **kw):
    values = {"position": position}
    values.update(kw)
    return Beastmaster(**values)


def empower_fee_at(level):
    return beastmaster_empower_cost(load_beastmaster_settings(), level)


def recruit_fee_at(level):
    return beastmaster_recruit_cost(load_beastmaster_settings(), level)


def enemy(position, *, hp=10, name="Cave Bat", key="cave_bat"):
    return Fighter(
        key=key, name=name, position=position, hp=hp, max_hp=hp,
        attack=1, defense=0, speed=0, color=(150, 130, 200),
    )


# -- data and cost math ------------------------------------------------------


def test_beastmaster_data_and_settings_are_data_driven():
    settings = load_beastmaster_settings()
    assert settings.name == "Beastmaster"
    assert settings.min_level == 2
    assert settings.chance == 0.3
    assert settings.glyph == "Þ"
    # Train fee 25 + 5/depth (the cartographer's curve);
    # recruit fee 50 + 10/depth (the forge shrine's curve).
    assert (empower_fee_at(2), empower_fee_at(5), empower_fee_at(10)) == (
        35, 50, 75,
    )
    assert (recruit_fee_at(2), recruit_fee_at(5), recruit_fee_at(10)) == (
        70, 100, 150,
    )
    assert BEASTMASTER_STREAM_OFFSET == 46


def test_beastmaster_settings_validation_falls_back_safely():
    settings = beastmaster_settings_from_template(
        {
            "chance": 7,
            "min_level": -2,
            "glyph": "toolong",
            "color": [999, 0, 0],
            "empower_base_cost": -50,
            "recruit_cost_per_level": "lots",
        }
    )
    assert settings.chance == 1.0
    assert settings.min_level == 1
    assert settings.glyph == "t"
    assert settings.color == (198, 102, 55)
    assert settings.empower_base_cost == 0
    assert settings.recruit_cost_per_level == 10
    assert beastmaster_settings_from_template(None).name == "Beastmaster"
    assert beastmaster_settings_from_template("junk").chance == 0.3


# -- placement -----------------------------------------------------------------


def test_place_beastmaster_rules():
    grid = [[FLOOR] * 20 for _ in range(12)]
    rooms = [
        Room(x=1, y=1, width=8, height=10),
        Room(x=11, y=1, width=8, height=10),
    ]
    settings = load_beastmaster_settings()
    # Below min level: never.
    assert (
        place_beastmaster(grid, rooms, settings, seed=1, level=1, occupied=set())
        is None
    )
    # Deterministic: same seed, same tile (or same absence).
    first = place_beastmaster(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    second = place_beastmaster(
        grid, rooms, settings, seed=5, level=5, occupied=set()
    )
    assert (first is None) == (second is None)
    if first is not None:
        assert first.position == second.position
    # Occupied tiles and the spawn room are never chosen.
    placed = 0
    for seed in range(60):
        beastmaster = place_beastmaster(
            grid, rooms, settings, seed=seed, level=6, occupied={(15, 5)}
        )
        if beastmaster is None:
            continue
        placed += 1
        assert beastmaster.position != (15, 5)
        assert beastmaster.position[0] >= 11  # beyond the spawn room
        assert not beastmaster.spent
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
        [(f.position, f.spent) for f in game.campfires],
        (game.god_shrine.position if game.god_shrine is not None else None),
        [npc.position for npc in game.npcs],
    )


def test_beastmaster_placement_never_changes_a_seeds_floor(monkeypatch):
    # The beastmaster has her own stream and claims only her own
    # tile: removing her leaves the layout, spawns, shrines, the
    # merchant, the tinker, the cartographer, the alchemist,
    # fires, altars, and wanderers exactly as they were.
    for seed in (1, 7, 42, 1234):
        for level in (2, 5, 6, 10):
            with_beastmaster = Game(seed=seed)
            with_beastmaster.level = level
            with_beastmaster._generate_level()
            monkeypatch.setattr(Game, "_spawn_beastmaster", lambda self: None)
            without = Game(seed=seed)
            without.level = level
            without._generate_level()
            monkeypatch.undo()
            assert without.beastmaster is None
            assert _floor_snapshot(without) == _floor_snapshot(with_beastmaster)


def test_beastmaster_appears_on_some_floors_from_level_2():
    present = 0
    for seed in range(100):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        if game.beastmaster is not None:
            present += 1
            # Never on a claimed tile.
            assert game.beastmaster.position != game.stairs
            assert game.beastmaster.position != game.player.position
            for other in (
                game.merchant,
                game.tinker,
                game.cartographer,
                game.alchemist,
            ):
                if other is not None:
                    assert game.beastmaster.position != other.position
            assert all(
                game.beastmaster.position != s.position for s in game.shrines
            )
            if game.aether_font is not None:
                assert game.beastmaster.position != game.aether_font.position
            if game.gamblers_chest is not None:
                assert (
                    game.beastmaster.position != game.gamblers_chest.position
                )
            if game.portals is not None:
                assert game.beastmaster.position not in game.portals.positions()
    # 30% chance: some floors, not every floor.
    assert 10 <= present <= 60
    # Never below level 2.
    for seed in range(20):
        game = Game(seed=seed)
        game.level = 1
        game._generate_level()
        assert game.beastmaster is None


# -- bumping and the choice ----------------------------------------------------


def test_bumping_the_beastmaster_opens_the_camp_for_free():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = 200
    turns = game.turn_count
    game.player_move(1, 0)
    # The bump spends no turn and the hero does not move onto her.
    assert game.player.position == (5, 5)
    assert game.turn_count == turns
    assert game.overlay == "beastmaster"
    assert any("Beastmaster (Þ)" in m for m in game.log)
    lines = game.beastmaster_lines()
    assert any("train your Aether Sprite" in line for line in lines)
    # The service is named with its depth-scaled fee.
    assert any("50 gold" in line for line in lines)
    # The sprite's boost is spelled out.
    assert any("2 damage" in line for line in lines)


def test_decline_is_free_and_the_beastmaster_stays_ready():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = 200
    game.player_move(1, 0)
    assert game.decline_beastmaster()
    assert game.overlay is None
    assert game.gold == 200
    assert not game.beastmaster.spent
    assert game.companion.empowered_kind == ""
    # And the camp can be opened again.
    assert game.open_beastmaster()
    assert game.overlay == "beastmaster"


# -- training --------------------------------------------------------------------


def test_training_the_sprite_makes_its_zap_strike_harder():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = 200
    game.player_move(1, 0)
    assert game.choose_beastmaster_empower()
    assert game.gold == 200 - empower_fee_at(5)
    assert game.companion.empowered_kind == "sprite"
    assert game.companion_trained()
    assert game.beastmaster.spent
    assert game.overlay is None
    assert any("trains your Aether Sprite" in m for m in game.log)
    # End to end: the trained sprite's zap deals ZAP_DAMAGE + 1.
    game.companion.position = (5, 4)
    game.companion.cooldown = 0
    target = enemy((5, 2), hp=10)
    game.enemies = [target]
    game.visible = {(5, 2), (5, 4), (5, 5)}
    game._companion_turn()
    assert target.hp == 10 - (ZAP_DAMAGE + ZAP_EMPOWER_BONUS)


def test_an_untrained_sprite_zaps_for_the_plain_damage():
    game = open_game()
    game.companion.position = (5, 4)
    game.companion.cooldown = 0
    target = enemy((5, 2), hp=10)
    game.enemies = [target]
    game.visible = {(5, 2), (5, 4), (5, 5)}
    game._companion_turn()
    assert target.hp == 10 - ZAP_DAMAGE


def _fetch_setup(game):
    """A pup ready to fetch: fight over, stocks low, hero hurt."""
    game.companion_kind = "pup"
    game.companion.position = (5, 4)
    game.companion.cooldown = 0
    game.companion.fetch_level = 0
    game._counted_kills = {1}
    game.enemies = []
    game.visible = {(5, 5)}
    game.inventory = {}
    game.player.hp = game.player.max_hp - 10


def test_training_the_pup_makes_its_fetch_also_heal():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.companion_kind = "pup"
    game.gold = 200
    game.player_move(1, 0)
    lines = game.beastmaster_lines()
    # The pup's boost is spelled out in the offer.
    assert any("restore 3 of" in line for line in lines)
    assert game.choose_beastmaster_empower()
    assert game.companion.empowered_kind == "pup"
    # End to end: the trained pup's fetch brings a potion AND
    # restores FETCH_HEAL health on delivery.
    _fetch_setup(game)
    hp_before = game.player.hp
    game._companion_turn()
    assert game.inventory.get("health_potion") == 1
    assert game.player.hp == hp_before + FETCH_HEAL
    assert any("restores 3" in m for m in game.log)


def test_an_untrained_pups_fetch_does_not_heal():
    game = open_game()
    _fetch_setup(game)
    hp_before = game.player.hp
    game._companion_turn()
    assert game.inventory.get("health_potion") == 1
    assert game.player.hp == hp_before


def test_a_trained_pups_fetch_at_full_health_just_delivers():
    game = open_game()
    game.companion_kind = "pup"
    game.companion.empowered_kind = "pup"
    _fetch_setup(game)
    game.player.hp = game.player.max_hp
    game._companion_turn()
    assert game.inventory.get("health_potion") == 1
    assert game.player.hp == game.player.max_hp
    assert not any("restores" in m for m in game.log)


def test_training_is_per_kind_swapping_companions_leaves_it_behind():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_beastmaster_empower()
    assert game.companion_trained()
    # Swap to the pup through the companion choice: the pup
    # travels untrained, the sprite's training stays recorded.
    game.overlay = "companion"
    assert game.choose_companion("pup")
    assert game.companion_kind == "pup"
    assert not game.companion_trained()
    assert game.companion.empowered_kind == "sprite"


def test_an_already_trained_companion_is_refused_plainly_and_free():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.companion.empowered_kind = "sprite"
    game.gold = 200
    game.player_move(1, 0)
    lines = game.beastmaster_lines()
    assert any("already carries" in line for line in lines)
    assert not game.choose_beastmaster_empower()
    assert game.gold == 200
    assert not game.beastmaster.spent


def test_too_little_gold_for_training_refuses_and_spends_nothing():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = empower_fee_at(5) - 1
    game.player_move(1, 0)
    assert not game.choose_beastmaster_empower()
    assert game.gold == empower_fee_at(5) - 1
    assert game.companion.empowered_kind == ""
    assert not game.beastmaster.spent
    assert any("wants" in m and "gold" in m for m in game.log)


def test_one_service_per_beastmaster():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_beastmaster_empower()
    gold_after = game.gold
    # The camp is quiet: bumping her again opens nothing.
    game.player.position = (5, 5)
    assert not game.open_beastmaster()
    assert game.overlay is None
    assert any("camp is quiet" in m for m in game.log)
    assert not game.choose_beastmaster_empower()
    assert game.gold == gold_after


# -- recruitment (travelling alone) ----------------------------------------------


def test_recruiting_a_sprite_for_a_lone_hero():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.companion_enabled = False
    game.gold = 500
    game.player_move(1, 0)
    lines = game.beastmaster_lines()
    assert any("travel alone" in line for line in lines)
    assert any(line.startswith("1 ") and "Sprite" in line for line in lines)
    assert any(line.startswith("2 ") and "Pup" in line for line in lines)
    assert game.choose_beastmaster_recruit("sprite")
    assert game.gold == 500 - recruit_fee_at(5)
    assert game.companion_enabled
    assert game.companion_kind == "sprite"
    # Summoned beside the hero, like the companion choice.
    assert max(
        abs(game.companion.position[0] - game.player.position[0]),
        abs(game.companion.position[1] - game.player.position[1]),
    ) <= 1
    # A recruited companion arrives untrained.
    assert game.companion.empowered_kind == ""
    assert game.beastmaster.spent
    assert game.overlay is None
    assert any("Aether Sprite joins you" in m for m in game.log)


def test_recruiting_a_pup_for_a_lone_hero():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.companion_enabled = False
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_beastmaster_recruit("pup")
    assert game.companion_enabled
    assert game.companion_kind == "pup"
    assert game.gold == 500 - recruit_fee_at(5)
    assert any("Moss Pup joins you" in m for m in game.log)


def test_recruitment_and_training_refuse_the_wrong_company_state():
    # With a companion travelling, recruitment is not on offer.
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = 500
    game.player_move(1, 0)
    assert game.companion_enabled
    assert not game.choose_beastmaster_recruit("sprite")
    assert game.gold == 500
    assert not game.beastmaster.spent
    # Travelling alone, training is not on offer.
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.companion_enabled = False
    game.gold = 500
    game.player_move(1, 0)
    assert not game.choose_beastmaster_empower()
    assert game.gold == 500
    assert not game.beastmaster.spent


def test_too_little_gold_for_recruitment_refuses_and_spends_nothing():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.companion_enabled = False
    game.gold = recruit_fee_at(5) - 1
    game.player_move(1, 0)
    assert not game.choose_beastmaster_recruit("pup")
    assert game.gold == recruit_fee_at(5) - 1
    assert not game.companion_enabled
    assert not game.beastmaster.spent


# -- minimap, HUD, rendering ------------------------------------------------------


def test_minimap_marks_the_beastmaster_only_once_explored():
    game = open_game()
    game.beastmaster = camp()
    game.explored = set()
    assert game.minimap_markers()["beastmaster"] is None
    game.explored = {(6, 5)}
    assert game.minimap_markers()["beastmaster"] == ((6, 5), False)
    game.beastmaster.spent = True
    assert game.minimap_markers()["beastmaster"] == ((6, 5), True)
    # The claw silhouette is its own shape.
    assert MARKER_SHAPES["beastmaster"] == "claw_outline"
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    points = marker_points("beastmaster", (10, 10), 5)
    assert len(points) == 6
    assert len(set(points)) == 6


def test_beastmaster_colors_in_every_palette():
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "beastmaster")
        assert semantic_color(palette, "minimap_beastmaster")


def test_hud_names_an_explored_beastmaster():
    game = open_game()
    game.beastmaster = camp()
    game.explored = set()
    assert not any("BEASTMASTER" in line for line in game.hud_lines())
    game.explored = {(6, 5)}
    assert any("BEASTMASTER Þ READY" in line for line in game.hud_lines())
    game.beastmaster.spent = True
    assert any("BEASTMASTER Þ SPENT" in line for line in game.hud_lines())


def test_draw_beastmaster_renders_in_both_modes():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    for mode in ("sprites", "shapes"):
        for spent in (False, True):
            sprites.draw_beastmaster(
                screen, camp(position=(0, 0), spent=spent),
                font, tile=32, mode=mode,
            )
    # A ready beastmaster paints her tile (keeper, hound).
    screen.fill((0, 0, 0))
    sprites.draw_beastmaster(
        screen, camp(position=(0, 0)), font, tile=32, mode="sprites"
    )
    pixels = {
        screen.get_at((x, y))[:3]
        for x in range(32)
        for y in range(32)
    }
    assert len(pixels) > 2


# -- saves ------------------------------------------------------------------------


def _game_with_beastmaster():
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        if game.beastmaster is not None:
            return game
    raise AssertionError("no beastmaster in 200 seeded level-5 floors")


def test_save_load_preserves_the_beastmaster_and_her_state():
    game = _game_with_beastmaster()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.beastmaster == game.beastmaster
    assert not loaded.beastmaster.spent
    game.beastmaster.spent = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.beastmaster == game.beastmaster
    assert loaded.beastmaster.spent


def test_save_load_after_training_keeps_the_boost_and_spent_camp():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_beastmaster_empower()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.companion.empowered_kind == "sprite"
    assert loaded.companion_trained()
    assert loaded.gold == game.gold
    assert loaded.beastmaster is not None and loaded.beastmaster.spent


def test_save_load_after_recruitment_keeps_the_companion():
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.companion_enabled = False
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_beastmaster_recruit("pup")
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.companion_enabled
    assert loaded.companion_kind == "pup"
    assert loaded.beastmaster is not None and loaded.beastmaster.spent


def test_old_saves_load_unboosted_and_without_a_beastmaster():
    game = _game_with_beastmaster()
    data = copy.deepcopy(game.to_save_data())
    data.pop("beastmaster", None)
    loaded = Game.from_save_data(data)
    assert loaded.beastmaster is None
    # A companion dict written before the training existed has
    # no empowered_kind: the run loads untrained.
    game = open_game()
    game.level = 5
    game.beastmaster = camp()
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_beastmaster_empower()
    data = copy.deepcopy(game.to_save_data())
    assert data["companion"]["empowered_kind"] == "sprite"
    data["companion"].pop("empowered_kind")
    loaded = Game.from_save_data(data)
    assert loaded.companion.empowered_kind == ""
    assert not loaded.companion_trained()


def test_a_corrupt_empowered_kind_is_rejected():
    game = open_game()
    data = copy.deepcopy(game.to_save_data())
    data["companion"]["empowered_kind"] = "dragon"
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_a_beastmaster_on_an_impossible_tile_is_rejected():
    game = _game_with_beastmaster()
    data = copy.deepcopy(game.to_save_data())
    data["beastmaster"]["position"] = list(game.stairs)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    for other in (
        game.merchant,
        game.tinker,
        game.cartographer,
        game.alchemist,
    ):
        if other is not None:
            data = copy.deepcopy(game.to_save_data())
            data["beastmaster"]["position"] = list(other.position)
            with pytest.raises(SaveError):
                Game.from_save_data(data)


# -- localization -------------------------------------------------------------------


def test_bump_log_and_help_table_explain_the_beastmaster():
    game = open_game()
    game.beastmaster = camp()
    game.player_move(1, 0)
    assert any(
        "Beastmaster (Þ)" in m and "train" in m for m in game.log
    )
    assert (
        "The Beastmaster — train or recruit a companion"
        in game.beastmaster_lines()
    )
    assert "trains" in game.t("help_beastmaster", glyph="Þ")
