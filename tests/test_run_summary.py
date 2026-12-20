"""Tests for kill counting and the death run summary."""

import copy

import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status
from aetherfall.main import Game, status_template


def open_game(difficulty="normal"):
    game = Game(seed=1234, difficulty=difficulty)
    game.grid = [[0] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def enemy(name="Goblin", hp=5, position=(6, 5), **kw):
    return Fighter(name=name, hp=hp, max_hp=hp, attack=1, defense=0,
                   speed=10, position=position, **kw)


def test_melee_kill_counted_exactly_once():
    game = open_game()
    game.enemies = [enemy(hp=5)]
    game.player_move(1, 0)  # bump attack kills (8 damage)
    assert game.enemies_defeated == 1
    game.wait()
    game._record_kills()
    assert game.enemies_defeated == 1


def test_bow_kill_counted_once():
    game = open_game()
    game.enemies = [enemy(hp=4, position=(8, 5))]
    game._update_fov()
    game.shoot()  # bow 5 damage kills
    assert game.enemies_defeated == 1
    game.wait()
    assert game.enemies_defeated == 1


def test_poison_kill_counted_once():
    game = open_game()
    foe = enemy(hp=1, position=(15, 5))
    apply_status(foe, status_template("poison"))
    game.enemies = [foe]
    game.wait()  # poison ticks at enemy turn start and kills
    assert not foe.is_alive
    assert game.enemies_defeated == 1
    game.wait()
    assert game.enemies_defeated == 1


def test_boss_kill_counted_once_and_reward_once():
    game = open_game()
    game.level = 5
    boss = enemy(name="Aether Warden", hp=5, is_boss=True)
    game.enemies = [boss]
    arrows_before = game.arrow_count()
    game.player_move(1, 0)
    assert game.enemies_defeated == 1
    # The reward waits in the boss chest on the boss's tile;
    # stepping onto it pays the arrows exactly once.
    assert game.boss_chest is not None
    game.player_move(1, 0)
    assert game.arrow_count() == arrows_before + 6
    game.wait()
    assert game.enemies_defeated == 1
    assert game.arrow_count() == arrows_before + 6


def test_kills_accumulate_across_floors_without_recount():
    game = open_game()
    game.enemies = [enemy(hp=5)]
    game.player_move(1, 0)
    assert game.enemies_defeated == 1
    game.level += 1
    game._generate_level()  # new floor, counter persists
    assert game.enemies_defeated == 1
    game._record_kills()
    assert game.enemies_defeated == 1


def test_death_summary_in_log_and_hud_not_overwritten():
    game = open_game(difficulty="hard")
    game.level = 4
    game.turn_count = 37
    game.enemies_defeated = 9
    game.player.hp = 0
    game._announce_death()
    assert "You have fallen on level 4" in game.log[-3]
    summary = game.log[-2]
    for text in ("Hard", "depth 4", "37 turns", "9 enemies defeated",
                 "seed 1234"):
        assert text in summary
    # The copy-friendly share line is last and heads the HUD.
    share = game.log[-1]
    assert share == game.share_summary_line()
    assert share in game.hud_lines()[2]
    game._announce_death()  # never duplicated/overwritten
    assert game.log[-1] == share
    assert game.log[-2] == summary
    assert sum("Run summary" in m for m in game.log) == 1


def test_summary_survives_save_load_and_counter_not_recounted():
    game = open_game()
    game.enemies = [enemy(hp=5)]
    game.player_move(1, 0)
    assert game.enemies_defeated == 1
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.enemies_defeated == 1
    loaded.wait()
    loaded._record_kills()
    assert loaded.enemies_defeated == 1  # dead goblin in save not recounted


def test_invalid_kill_counter_rejected():
    game = open_game()
    data = game.to_save_data()
    data["enemies_defeated"] = -1
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    data["enemies_defeated"] = True
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_restart_via_difficulty_choice_resets_counter():
    game = Game(seed=7, choosing_difficulty=True)
    game.enemies_defeated = 12
    assert game.choose_difficulty("story")
    assert game.enemies_defeated == 0
    assert game.turn_count == 0


# -- copy-friendly share line (#33) -----------------------------------------


def test_share_line_exact_format_from_records_formatter():
    from aetherfall.core.records import run_summary_line

    assert run_summary_line(
        "0.13.0", "Hard", seed=1234, depth=4, kills=9, turns=37
    ) == (
        "Aetherfall 0.13.0 | Hard | seed 1234 | depth 4 | "
        "9 kills | 37 turns | fallen"
    )
    # Singulars read correctly.
    assert run_summary_line(
        "0.13.0", "Story", seed=7, depth=1, kills=1, turns=1
    ) == (
        "Aetherfall 0.13.0 | Story | seed 7 | depth 1 | "
        "1 kill | 1 turn | fallen"
    )


@pytest.mark.parametrize(
    "difficulty,label",
    [("story", "Story"), ("normal", "Normal"), ("hard", "Hard")],
)
def test_share_line_per_difficulty_on_death(difficulty, label):
    from aetherfall import __version__

    game = open_game(difficulty=difficulty)
    game.level = 4
    game.turn_count = 37
    game.enemies_defeated = 9
    game.player.hp = 0
    game._announce_death()
    expected = (
        f"Aetherfall {__version__} | {label} Wanderer | seed 1234 | depth 4 | "
        "9 kills | 37 turns | fallen"
    )
    assert game.share_summary_line() == expected
    assert game.log[-1] == expected
    assert expected in game.hud_lines()[2]
    assert game.death_banner_lines()[1] == expected


def test_share_line_fits_large_text_hud_beside_minimap():
    import pygame

    from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, TILE_SIZE
    from aetherfall.sprites import minimap_rect

    pygame.init()
    game = open_game(difficulty="hard")
    game.large_text = True
    game.level = 4
    game.turn_count = 37
    game.enemies_defeated = 9
    game.player.hp = 0
    game._announce_death()
    lines = game.hud_lines()
    assert game.share_summary_line() in lines
    font = pygame.font.SysFont(None, 24, bold=True)
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE,
        GRID_HEIGHT * TILE_SIZE,
    )[0]
    for line in lines:
        assert font.size(line)[0] < minimap_left - 16, line


def test_share_line_agrees_with_past_runs_history(tmp_path):
    from aetherfall.core.records import load_history
    from aetherfall.main import Game

    history_path = tmp_path / "history.json"
    game = Game(
        seed=1234, difficulty="hard", history_path=history_path
    )
    game.level = 4
    game.turn_count = 37
    game.enemies_defeated = 9
    game.player.hp = 0
    game._announce_death()
    runs = load_history(history_path)
    assert len(runs) == 1
    run = runs[0]
    # Every history field appears in the share line with same value.
    share = game.share_summary_line()
    assert run.difficulty == "hard" and "Hard" in share
    assert f"seed {run.seed}" in share
    assert f"depth {run.depth}" in share
    assert f"{run.kills} kills" in share
    assert f"{run.turns} turns" in share
    assert share.endswith(run.outcome)


def test_death_banner_renders_and_hides_behind_overlay():
    import os

    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame

    from aetherfall.main import (
        GRID_HEIGHT,
        GRID_WIDTH,
        HUD_HEIGHT,
        TILE_SIZE,
        draw,
    )

    pygame.init()
    pygame.display.set_mode((10, 10))
    font = pygame.font.SysFont(None, 20)
    size = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    game = open_game(difficulty="hard")
    game.level = 4
    game.turn_count = 37
    game.enemies_defeated = 9
    alive = pygame.Surface(size)
    draw(alive, game, font, renderer="sprites")
    game.player.hp = 0
    game._announce_death()
    dead = pygame.Surface(size)
    draw(dead, game, font, renderer="sprites")
    assert pygame.image.tobytes(dead, "RGB") != pygame.image.tobytes(
        alive, "RGB"
    )
    # Banner lines are testable data and fit the panel at 24pt bold.
    banner_font = pygame.font.SysFont(None, 24, bold=True)
    for line in game.death_banner_lines():
        assert banner_font.size(line)[0] < GRID_WIDTH * TILE_SIZE - 80
