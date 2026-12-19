"""Seeded run entry (#17): parsing, CLI/menu entry, determinism."""

import random

import pygame
import pytest

from aetherfall.core.seeds import MAX_SEED, parse_seed, resolve_seed
from aetherfall.main import Game, handle_key, parse_cli_args


@pytest.fixture(autouse=True)
def _pygame():
    pygame.init()
    yield


@pytest.mark.parametrize(
    "value,expected",
    [(0, 0), (42, 42), ("0", 0), ("42", 42), (" 0042 ", 42),
     (str(MAX_SEED), MAX_SEED)],
)
def test_parse_seed_accepts_whole_numbers(value, expected):
    assert parse_seed(value) == expected


@pytest.mark.parametrize(
    "value",
    ["", "   ", "abc", "-1", "+1", "1_000", "1.5", "4 2",
     str(MAX_SEED + 1), "9" * 30, True, 1.5, None, -1],
)
def test_parse_seed_rejects_invalid_with_readable_message(value):
    with pytest.raises(ValueError, match="seed|Seed"):
        parse_seed(value)


def test_resolve_seed_random_and_invalid_fallback():
    seed, message = resolve_seed(None, rng=random.Random(0))
    assert seed == random.Random(0).randint(0, MAX_SEED)
    assert message is None
    seed, message = resolve_seed("abc", rng=random.Random(0))
    assert seed == random.Random(0).randint(0, MAX_SEED)
    assert "Invalid seed 'abc'" in message
    assert f"Using random seed {seed}." in message
    assert resolve_seed("1234") == (1234, None)


def test_cli_seed_flag_parsing():
    assert parse_cli_args([]).seed is None
    assert parse_cli_args(["--seed", "1234"]).seed == "1234"
    # Invalid CLI seeds stay text so main can reject them readably
    # and roll a random seed instead of exiting with an error.
    args = parse_cli_args(["--seed", "abc"])
    seed, message = resolve_seed(args.seed, rng=random.Random(1))
    assert 0 <= seed <= MAX_SEED
    assert "Invalid seed" in message


def floor_signature(game):
    return (
        game.grid,
        game.rooms,
        game.stairs,
        game.player.position,
        [(e.key, e.position, e.hp, e.attack) for e in game.enemies],
        [(i.key, i.position) for i in game.items],
        [(t.key, t.position) for t in game.traps],
    )


def test_same_seed_and_difficulty_reproduce_floor_one():
    first = Game(seed=1234, difficulty="hard")
    second = Game(seed=1234, difficulty="hard")
    assert floor_signature(first) == floor_signature(second)
    # Same seed, another difficulty: same layout, scaled spawns.
    story = Game(seed=1234, difficulty="story")
    assert story.grid == first.grid
    assert story.rooms == first.rooms


def test_seed_is_visible_in_log_hud_and_menu():
    game = Game(seed=1234, choosing_difficulty=True)
    assert "Seed: 1234" in game.log[0]
    assert "Seed 1234" in game.hud_lines()[0]
    assert "Seed: 1234" in game.difficulty_menu_lines()
    # The death summary seed is the one to share/re-enter.
    game.choose_difficulty("normal")
    assert "seed 1234" in game.run_summary()


def test_seed_rejection_message_in_opening_log_and_menu():
    game = Game(
        seed=99,
        choosing_difficulty=True,
        seed_message="Invalid seed 'abc': digits only. Using random seed 99.",
    )
    assert any("Invalid seed" in line for line in game.log)
    assert any("Invalid seed" in line for line in game.difficulty_menu_lines())


def test_menu_seed_entry_reproduces_shared_run():
    game = Game(seed=7, choosing_difficulty=True)
    handle_key(pygame.K_s, game)
    assert game.entering_seed
    for key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_9):
        handle_key(key, game)
    handle_key(pygame.K_BACKSPACE, game)  # fix the typo: 123
    handle_key(pygame.K_4, game)
    assert game.seed_entry == "1234"
    handle_key(pygame.K_RETURN, game)
    assert not game.entering_seed
    assert game.choosing_difficulty  # difficulty still to pick
    assert game.seed == 1234
    handle_key(pygame.K_3, game)  # Hard
    assert game.difficulty == "hard"
    assert floor_signature(game) == floor_signature(
        Game(seed=1234, difficulty="hard")
    )


def test_menu_seed_entry_cancel_and_invalid():
    game = Game(seed=7, choosing_difficulty=True)
    handle_key(pygame.K_s, game)
    handle_key(pygame.K_5, game)
    handle_key(pygame.K_ESCAPE, game)  # cancel: seed unchanged
    assert not game.entering_seed and game.choosing_difficulty
    assert game.seed == 7
    # Confirming an empty entry is invalid: random seed + message,
    # never a crash, and the menu stays open.
    handle_key(pygame.K_s, game)
    handle_key(pygame.K_RETURN, game)
    assert game.choosing_difficulty
    assert game.seed_message is not None
    assert "Invalid seed" in game.seed_message
    assert 0 <= game.seed <= MAX_SEED
    assert any("Invalid seed" in line for line in game.difficulty_menu_lines())


def test_enter_seed_only_at_run_start():
    game = Game(seed=7)
    assert "run start" in game.enter_seed("1234")
    assert game.seed == 7
