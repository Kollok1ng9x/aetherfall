"""Hero classes: starting profiles, menu choice, traits, records."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.hero_classes import (
    HERO_CLASS_ORDER,
    HERO_CLASSES,
    hero_class_settings,
)
from aetherfall.core.records import (
    BestRecord,
    append_history,
    class_best,
    load_class_records,
    load_history,
    load_records,
    update_record,
)
from aetherfall.core.savegame import SaveError
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    parse_cli_args,
)
from aetherfall.sprites import minimap_rect


def test_wanderer_is_exactly_the_classic_hero():
    game = Game(seed=1234)
    assert game.hero_class == "wanderer"
    hero = game.player
    assert (hero.hp, hero.max_hp, hero.attack, hero.defense, hero.speed) == (
        40,
        40,
        8,
        2,
        10,
    )
    assert game.inventory == {
        "health_potion": 1,
        "short_bow": 1,
        "arrows": 12,
    }
    assert hero.armor_bonus == 0 and hero.weapon_bonus == 0


def test_class_profiles_are_tradeoffs_not_upgrades():
    wanderer = HERO_CLASSES["wanderer"]
    warden = HERO_CLASSES["warden"]
    pyro = HERO_CLASSES["pyromancer"]
    # Warden: tougher, softer, fewer arrows.
    assert warden.max_hp > wanderer.max_hp
    assert warden.defense + warden.armor_bonus > wanderer.defense
    assert warden.attack < wanderer.attack
    assert warden.starting_inventory["arrows"] < 12
    # Pyromancer: fragile, stronger bow, deeper pack.
    assert pyro.max_hp < wanderer.max_hp
    assert pyro.defense < wanderer.defense
    assert pyro.bow_damage_bonus == 1
    assert pyro.starting_inventory["arrows"] > 12
    assert pyro.starting_inventory["smoke_bomb"] == 1
    # Unknown keys fall back to the Wanderer in memory.
    assert hero_class_settings("necromancer").key == "wanderer"
    assert Game(seed=1, hero_class="necromancer").hero_class == "wanderer"


def test_warden_and_pyromancer_starting_state():
    warden = Game(seed=1, hero_class="warden")
    assert (warden.player.hp, warden.player.max_hp) == (46, 46)
    assert warden.player.effective_defense == 3
    assert warden.player.armor_name == "Leather Armor"
    assert "leather_armor" not in warden.inventory  # worn, not carried
    assert warden.inventory["arrows"] == 8
    pyro = Game(seed=1, hero_class="pyromancer")
    assert (pyro.player.hp, pyro.player.defense) == (36, 1)
    assert pyro.inventory["arrows"] == 18
    assert pyro.inventory["smoke_bomb"] == 1


def test_menu_keys_pick_class_then_difficulty_starts_it():
    game = Game(seed=1234, choosing_difficulty=True)
    lines = game.difficulty_menu_lines()
    assert any("Wanderer [selected]" in line for line in lines)
    assert any("4-9 class" in line for line in lines)
    handle_key(pygame.K_5, game)
    assert game.hero_class == "warden"
    assert game.choosing_difficulty  # menu stays open
    assert any(
        "Warden [selected]" in line
        for line in game.difficulty_menu_lines()
    )
    assert game.player.max_hp == 46
    handle_key(pygame.K_2, game)
    assert not game.choosing_difficulty
    assert game.difficulty == "normal"
    assert game.hero_class == "warden"
    assert game.player.hp == 46
    # Class cannot change mid-run.
    assert not game.choose_hero_class("pyromancer")
    handle_key(pygame.K_6, game)
    assert game.hero_class == "warden"


def test_same_seed_same_dungeon_for_every_class():
    games = [Game(seed=99, hero_class=key) for key in HERO_CLASS_ORDER]
    first = games[0]
    for other in games[1:]:
        assert other.grid == first.grid
        assert other.stairs == first.stairs
        assert [e.name for e in other.enemies] == [
            e.name for e in first.enemies
        ]
        assert [(i.key, i.position) for i in other.items] == [
            (i.key, i.position) for i in first.items
        ]


def test_warden_descend_heal_bonus():
    for hero_class, expected in (("wanderer", 3), ("warden", 5)):
        game = Game(seed=7, hero_class=hero_class)
        game.player.position = game.stairs
        game.player.hp = 20
        game.descend()
        assert game.level == 2
        assert game.player.hp == 20 + expected


def test_pyromancer_ember_arrows_hit_harder():
    damages = {}
    for hero_class in ("wanderer", "pyromancer"):
        game = Game(seed=7, hero_class=hero_class)
        enemy = game.enemies[0]
        enemy.position = (
            game.player.position[0] + 2,
            game.player.position[1],
        )
        game.grid[enemy.position[1]][enemy.position[0]] = 0  # FLOOR
        game._update_fov()
        enemy.hp = enemy.max_hp = 30
        enemy.defense = 0
        enemy.armor_bonus = 0
        game.shoot()
        damages[hero_class] = 30 - enemy.hp
    assert damages["pyromancer"] == damages["wanderer"] + 1


def test_save_round_trip_and_old_save_defaults_to_wanderer():
    game = Game(seed=5, hero_class="pyromancer")
    data = game.to_save_data()
    assert data["hero_class"] == "pyromancer"
    loaded = Game.from_save_data(json.loads(json.dumps(data)))
    assert loaded.hero_class == "pyromancer"
    assert loaded.class_settings.bow_damage_bonus == 1
    # Additive: a pre-class save loads as the Wanderer.
    del data["hero_class"]
    assert Game.from_save_data(data).hero_class == "wanderer"
    # Corrupt class values are rejected, never guessed.
    data["hero_class"] = "necromancer"
    with pytest.raises(SaveError, match="hero_class"):
        Game.from_save_data(data)
    data["hero_class"] = 5
    with pytest.raises(SaveError, match="hero_class"):
        Game.from_save_data(data)


def test_class_records_are_per_difficulty_and_class(tmp_path):
    path = tmp_path / "records.json"
    update = update_record(
        path, "normal", depth=4, kills=9, hero_class="warden"
    )
    assert update.is_new_best and update.is_new_class_best
    assert load_records(path)["normal"].depth == 4
    assert load_class_records(path)["normal"]["warden"].depth == 4
    # A shallower Pyromancer run sets its class best without
    # touching the overall best.
    update = update_record(
        path, "normal", depth=2, kills=3, hero_class="pyromancer"
    )
    assert not update.is_new_best and update.is_new_class_best
    assert load_records(path)["normal"].depth == 4
    class_records = load_class_records(path)
    assert class_records["normal"]["pyromancer"].depth == 2
    assert class_records["normal"]["warden"].depth == 4
    # Beating neither writes nothing.
    before = path.read_text(encoding="utf-8")
    update = update_record(
        path, "normal", depth=2, kills=1, hero_class="pyromancer"
    )
    assert not update.is_new_best and not update.is_new_class_best
    assert path.read_text(encoding="utf-8") == before
    # Records without a class keep the old file shape.
    plain = tmp_path / "plain.json"
    update_record(plain, "hard", depth=3, kills=5)
    assert "class_records" not in json.loads(
        plain.read_text(encoding="utf-8")
    )


def test_legacy_overall_best_counts_as_wanderer_class_best(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "hard", depth=6, kills=20)  # pre-class era
    records = load_records(path)
    assert class_best(records, {}, "hard", "wanderer") == BestRecord(
        depth=6, kills=20
    )
    assert class_best(records, {}, "hard", "warden") is None
    # A shallower Wanderer death does not rewrite the file.
    before = path.read_text(encoding="utf-8")
    update = update_record(
        path, "hard", depth=4, kills=9, hero_class="wanderer"
    )
    assert not update.is_new_best and not update.is_new_class_best
    assert path.read_text(encoding="utf-8") == before


def test_corrupt_class_records_are_skipped(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(
        json.dumps(
            {
                "format": "aetherfall-records",
                "version": 1,
                "records": {"normal": {"depth": 3, "kills": 5}},
                "class_records": {
                    "normal": {
                        "warden": {"depth": 2, "kills": 4},
                        "necromancer": {"depth": 9, "kills": 9},
                        "pyromancer": {"depth": "deep", "kills": 1},
                    },
                    "nightmare": {"warden": {"depth": 9, "kills": 9}},
                },
            }
        ),
        encoding="utf-8",
    )
    assert load_class_records(path) == {
        "normal": {"warden": BestRecord(depth=2, kills=4)}
    }
    # Updating preserves the valid class entry.
    update_record(path, "normal", depth=5, kills=6, hero_class="wanderer")
    assert load_class_records(path)["normal"]["warden"].depth == 2


def test_death_records_class_best_history_and_summary(tmp_path):
    records_path = tmp_path / "records.json"
    update_record(records_path, "normal", depth=6, kills=20)
    game = Game(
        seed=11,
        hero_class="warden",
        records_path=records_path,
        history_path=tmp_path / "history.json",
    )
    game.level, game.enemies_defeated, game.turn_count = 3, 7, 40
    game.player.hp = 0
    game._announce_death()
    # Class-only best is announced; overall best untouched.
    assert "New Warden best depth on Normal!" in game.log[-2]
    assert load_records(records_path)["normal"].depth == 6
    assert load_class_records(records_path)["normal"]["warden"].depth == 3
    assert game.class_records["normal"]["warden"].depth == 3
    history = load_history(tmp_path / "history.json")
    assert history[0].hero_class == "warden"
    assert "Normal Warden" in game.share_summary_line()
    assert "Normal Warden" in game.run_summary()
    lines = game.records_lines()
    assert any("Class bests on Normal:" in line for line in lines)
    assert any("Warden: best: depth 3, 7 kills" in line for line in lines)
    assert any("Normal Warden:" in line for line in lines)


def test_history_without_class_loads_as_wanderer(tmp_path):
    path = tmp_path / "history.json"
    append_history(path, "hard", depth=4, kills=9, date="2026-12-19")
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["runs"][0]["hero_class"]  # pre-class history file
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_history(path)[0].hero_class == "wanderer"


def test_cli_class_flag():
    assert parse_cli_args([]).hero_class is None
    assert parse_cli_args(["--class", "warden"]).hero_class == "warden"
    with pytest.raises(SystemExit):
        parse_cli_args(["--class", "necromancer"])


def test_hud_and_menu_lines_fit_both_text_sizes():
    pygame.init()
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE,
        GRID_HEIGHT * TILE_SIZE,
    )[0]
    for hero_class in HERO_CLASS_ORDER:
        for large in (False, True):
            game = Game(
                seed=1234, hero_class=hero_class, large_text=large,
                choosing_difficulty=True,
            )
            font = pygame.font.SysFont(
                None, 24 if large else 20, bold=large
            )
            assert game.hero_class_label in game.hud_lines()[0]
            # The class-bearing status line fits beside the minimap
            # (the pre-existing controls line is 1px over in this
            # font and is not this feature's line to fix).
            assert font.size(game.hud_lines()[0])[0] < minimap_left - 16
            if not large:
                # Normal menu lines render unwrapped (panel text
                # width is 860 - 38 - 18 = 804 px).
                for line in game.difficulty_menu_lines():
                    assert font.size(line)[0] <= 804, line


def test_draw_menu_and_game_for_each_class():
    pygame.init()
    pygame.display.set_mode((64, 64))
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for hero_class in HERO_CLASS_ORDER:
        for large in (False, True):
            for renderer in ("sprites", "shapes"):
                game = Game(
                    seed=1234, hero_class=hero_class, large_text=large,
                    choosing_difficulty=True,
                )
                draw(screen, game, font, renderer=renderer, now_ms=5000)
                game.choose_difficulty("normal")
                draw(screen, game, font, renderer=renderer, now_ms=5000)
                game.overlay = "records"
                draw(screen, game, font, renderer=renderer, now_ms=5000)
