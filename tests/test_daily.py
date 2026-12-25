"""Daily-run seed (#34): derivation, menu/CLI entry, naming, save/load."""

import copy
import os
from datetime import date

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.seeds import MAX_SEED, daily_seed
from aetherfall.keybindings import apply_keybinding_overrides
from aetherfall.main import Game, handle_key, launch_seed, parse_cli_args


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


@pytest.mark.parametrize(
    "day,expected",
    [
        (date(2026, 12, 19), 20261219),
        (date(2026, 1, 1), 20260101),  # month/year start, zero-padded
        (date(2026, 12, 31), 20261231),  # year end
        (date(2027, 1, 1), 20270101),  # next year, next seed
        (date(2024, 2, 29), 20240229),  # leap day
        (date(2026, 3, 5), 20260305),  # single-digit month and day
    ],
)
def test_daily_seed_is_yyyymmdd(day, expected):
    assert daily_seed(day) == expected
    # Always a valid entered seed, so a daily run can be re-entered.
    assert 0 <= expected <= MAX_SEED


def test_daily_seed_defaults_to_today():
    assert daily_seed() == daily_seed(date.today())


def floor_signature(game):
    return (
        game.grid,
        game.stairs,
        [(e.key, e.position) for e in game.enemies],
        [(i.key, i.position) for i in game.items],
    )


def test_start_daily_names_seed_and_reproduces_floor():
    game = Game(seed=7, choosing_difficulty=True)
    message = game.start_daily(date(2026, 12, 19))
    assert message == (
        "Daily seed: 20261219. Challenge: Dry Run — no healing potions."
    )
    assert game.daily and game.seed == 20261219
    assert game.choosing_difficulty  # difficulty still to pick
    assert "Daily seed: 20261219" in game.difficulty_menu_lines()
    assert any("D daily seed" in line for line in game.difficulty_menu_lines())
    handle_key(pygame.K_2, game)  # Normal
    assert game.daily  # choosing a difficulty keeps the daily flag
    assert "Daily seed: 20261219" in game.log[0]
    assert any("Daily run" in line for line in game.log)
    assert "Daily seed 20261219" in game.hud_lines()[0]
    # 2026-12-19 is a Dry Run day: the floor is exactly the
    # entered-seed floor (only potion drinking is blocked).
    assert floor_signature(game) == floor_signature(
        Game(seed=20261219, difficulty="normal")
    )
    # Death records name the seed like any run (share line/history).
    assert "seed 20261219" in game.run_summary()
    assert "seed 20261219" in game.share_summary_line()


def test_daily_only_from_menu_and_manual_seed_clears_it():
    game = Game(seed=7)
    assert "run-start menu" in game.start_daily(date(2026, 12, 19))
    assert game.seed == 7 and not game.daily

    menu = Game(seed=7, choosing_difficulty=True)
    menu.start_daily(date(2026, 12, 19))
    # Typing the same digits by hand is not a daily run.
    menu.enter_seed("20261219")
    assert menu.seed == 20261219 and not menu.daily
    assert "Seed: 20261219" in menu.difficulty_menu_lines()
    # An invalid entry (random fallback) clears it too.
    menu.start_daily(date(2026, 12, 19))
    menu.enter_seed("abc")
    assert not menu.daily and menu.seed_message is not None


def test_menu_d_key_is_fixed_and_d_still_moves_in_game():
    game = Game(seed=7, choosing_difficulty=True)
    handle_key(pygame.K_d, game)
    assert game.daily and game.seed == daily_seed()
    assert game.choosing_difficulty
    handle_key(pygame.K_2, game)
    before = game.player.position
    handle_key(pygame.K_d, game)  # move_right again in game
    assert game.daily  # moving never clears the flag
    assert game.turn_count == 1 or game.player.position != before

    # A remap onto D cannot steal the menu key: help on D (with
    # move_right remapped off D first) still loses to daily on the
    # menu, and works in game.
    bindings, errors = apply_keybinding_overrides(
        {"move_right": "right", "help": "d"}
    )
    assert errors == []
    menu = Game(seed=7, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_d, menu)
    assert menu.daily and menu.overlay is None
    menu.choose_difficulty("normal")
    handle_key(pygame.K_d, menu)
    assert menu.overlay == "help"


def test_daily_cli_flag_overrides_seed():
    assert parse_cli_args([]).daily is False
    assert parse_cli_args(["--daily"]).daily is True
    args = parse_cli_args(["--daily", "--seed", "1234"])
    assert launch_seed(args, date(2026, 12, 19)) == (20261219, None, True)
    args = parse_cli_args(["--seed", "1234"])
    assert launch_seed(args, date(2026, 12, 19)) == (1234, None, False)
    seed, message, daily = launch_seed(
        parse_cli_args([]), date(2026, 12, 19)
    )
    assert message is None and not daily and 0 <= seed <= MAX_SEED


def test_daily_survives_save_load_and_old_saves_are_not_daily():
    game = Game(seed=20261219, daily=True)
    data = game.to_save_data()
    assert data["daily"] is True
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.daily and loaded.seed == 20261219
    assert "Daily seed 20261219" in loaded.hud_lines()[0]

    legacy = copy.deepcopy(data)
    del legacy["daily"]  # pre-0.14.0 save: no daily field
    assert Game.from_save_data(legacy).daily is False

    corrupt = copy.deepcopy(data)
    corrupt["daily"] = "yes"
    with pytest.raises(ValueError, match="daily"):
        Game.from_save_data(corrupt)


def test_restart_rolls_random_non_daily_run():
    game = Game(seed=20261219, daily=True)
    fresh = handle_key(pygame.K_r, game)
    assert fresh.choosing_difficulty and not fresh.daily
    assert "Daily seed" not in fresh.difficulty_menu_lines()[1]
