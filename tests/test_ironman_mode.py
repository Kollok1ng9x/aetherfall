"""Ironman mode: opt-in stakes for a run.

The shipped rule, pinned here: saving works normally, but a
*successful* load consumes the save — the file and its rotated
backups are deleted the moment the run loads — and when an
ironman run ends (death or finishing at the win screen) any save
it still has is deleted too, so death is final. In return the
run's score counts double everywhere, ironman runs are scored
even in the default Expedition mode, and a per-difficulty
ironman best is kept on the records screen.
"""

import json

import pygame
import pytest

from aetherfall.core.ironman import (
    IRONMAN_SCORE_MULTIPLIER,
    ironman_score,
    normalize_ironman,
)
from aetherfall.core.records import load_ironman_records, update_record
from aetherfall.core.run_modes import VICTORY_DEPTH, run_score
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, handle_key, parse_cli_args


def make_game(tmp_path, **kwargs):
    kwargs.setdefault("records_path", tmp_path / "records.json")
    kwargs.setdefault("history_path", tmp_path / "history.json")
    kwargs.setdefault("save_path", tmp_path / "save.json")
    return Game(**kwargs)


def test_ironman_helpers():
    assert IRONMAN_SCORE_MULTIPLIER == 2
    assert normalize_ironman(True) is True
    # Only a real True opts in; truthy lookalikes never do.
    assert normalize_ironman(1) is False
    assert normalize_ironman("yes") is False
    assert normalize_ironman(None) is False
    assert ironman_score(120, True) == 240
    assert ironman_score(120, False) == 120
    assert ironman_score(-5, True) == 0


def test_flag_defaults_off_and_is_set_at_construction(tmp_path):
    assert make_game(tmp_path).ironman is False
    assert make_game(tmp_path, ironman=True).ironman is True


def test_toggle_only_at_the_menu(tmp_path):
    game = make_game(tmp_path, choosing_difficulty=True)
    assert game.choosing_difficulty
    assert game.toggle_ironman() is True
    assert game.ironman is True
    assert game.toggle_ironman() is False
    # Mid-run the stakes are locked: the toggle is refused.
    game.toggle_ironman()
    game.choosing_difficulty = False
    assert game.toggle_ironman() is True
    assert game.ironman is True


def test_menu_key_b_toggles_and_menu_line_names_the_stakes(tmp_path):
    game = make_game(tmp_path, choosing_difficulty=True)
    lines = game.difficulty_menu_lines()
    assert any(
        line.startswith("Ironman: off") and "consumes it" in line
        for line in lines
    )
    assert handle_key(pygame.K_b, game) is game
    assert game.ironman is True
    assert any(
        line.startswith("Ironman: on")
        for line in game.difficulty_menu_lines()
    )


def test_cli_flag(tmp_path):
    assert parse_cli_args(["--ironman"]).ironman is True
    assert parse_cli_args([]).ironman is False


def test_score_counts_double_including_the_victory_bonus(tmp_path):
    plain = make_game(tmp_path, seed=7)
    iron = make_game(tmp_path, seed=7, ironman=True)
    for game in (plain, iron):
        game.level = 6
        game.enemies_defeated = 17
    base = run_score(6, 17, victory=False)
    assert plain.score == base
    assert iron.score == base * IRONMAN_SCORE_MULTIPLIER
    for game in (plain, iron):
        game.victory_achieved = True
    won = run_score(6, 17, victory=True)
    assert plain.score == won
    assert iron.score == won * IRONMAN_SCORE_MULTIPLIER


def test_save_carries_the_flag_additively(tmp_path):
    game = make_game(tmp_path, seed=7, ironman=True)
    data = game.to_save_data()
    assert data["ironman"] is True
    restored = Game.from_save_data(data)
    assert restored.ironman is True


def test_old_save_without_the_flag_loads_non_ironman(tmp_path):
    game = make_game(tmp_path, seed=7, ironman=True)
    data = game.to_save_data()
    del data["ironman"]
    restored = Game.from_save_data(data)
    assert restored.ironman is False


def test_save_with_a_non_bool_flag_is_rejected(tmp_path):
    game = make_game(tmp_path, seed=7)
    data = game.to_save_data()
    data["ironman"] = "yes"
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_successful_load_consumes_the_ironman_save(tmp_path):
    save = tmp_path / "save.json"
    game = make_game(tmp_path, seed=7, ironman=True)
    game.save_to_file()
    backup = tmp_path / "save.json.bak1"
    backup.write_text("older copy", encoding="utf-8")
    assert save.exists() and backup.exists()
    loaded = Game.load_from_file(save)
    assert loaded.ironman is True
    # The save and its whole chain are gone: no reload, and no
    # resurrection through the recovery prompt's backups.
    assert not save.exists()
    assert not backup.exists()


def test_load_keeps_a_non_ironman_save(tmp_path):
    save = tmp_path / "save.json"
    game = make_game(tmp_path, seed=7)
    game.save_to_file()
    loaded = Game.load_from_file(save)
    assert loaded.ironman is False
    assert save.exists()


def test_death_deletes_the_ironman_save(tmp_path):
    save = tmp_path / "save.json"
    game = make_game(tmp_path, seed=7, ironman=True)
    game.save_to_file()
    assert save.exists()
    game.player.hp = 0
    game._announce_death()
    assert any("You have fallen" in line for line in game.log)
    assert not save.exists()


def test_death_keeps_a_non_ironman_save(tmp_path):
    save = tmp_path / "save.json"
    game = make_game(tmp_path, seed=7)
    game.save_to_file()
    game.player.hp = 0
    game._announce_death()
    assert any("You have fallen" in line for line in game.log)
    assert save.exists()


def test_finishing_at_the_win_screen_deletes_the_ironman_save(tmp_path):
    save = tmp_path / "save.json"
    game = make_game(tmp_path, seed=7, ironman=True)
    game.save_to_file()
    # Clear the victory floor the way a real run does: fell its
    # boss, then take the stairs.
    game.level = VICTORY_DEPTH - 1
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == VICTORY_DEPTH
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 0
    game.player.position = game.stairs
    game.descend()
    assert game.victory_pending
    if game.pending_talents:
        assert game.choose_talent(0)
    assert save.exists()
    assert game.finish_victory()
    assert not save.exists()


def test_records_keep_a_score_ranked_ironman_best(tmp_path):
    path = tmp_path / "records.json"
    first = update_record(
        path, "normal", depth=5, kills=10, turns=100, seed=1,
        score=100, ironman=True,
    )
    assert first.is_new_ironman_best
    assert load_ironman_records(path)["normal"].score == 100
    weaker = update_record(
        path, "normal", depth=9, kills=30, turns=100, seed=2,
        score=50, ironman=True,
    )
    assert not weaker.is_new_ironman_best
    assert load_ironman_records(path)["normal"].score == 100
    stronger = update_record(
        path, "normal", depth=3, kills=4, turns=100, seed=3,
        score=150, ironman=True,
    )
    assert stronger.is_new_ironman_best
    assert load_ironman_records(path)["normal"].score == 150


def test_non_ironman_runs_write_no_ironman_section(tmp_path):
    path = tmp_path / "records.json"
    update_record(
        path, "normal", depth=5, kills=10, turns=100, seed=1,
        score=100, victory=True,
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "ironman_records" not in data
    assert load_ironman_records(path) == {}


def test_ironman_death_records_the_doubled_best(tmp_path):
    records = tmp_path / "records.json"
    # Pre-seed every older category with an unbeatable mark, so
    # the ironman best is the only new note this death can earn.
    update_record(
        records, "normal", depth=9, kills=0, turns=0, seed=1,
        hero_class="wanderer", mode="expedition", score=10**9,
    )
    game = make_game(tmp_path, seed=7, ironman=True)
    game.level = 4
    game.enemies_defeated = 9
    game.player.hp = 0
    game._announce_death()
    best = load_ironman_records(records)["normal"]
    assert best.score == game.score
    assert best.score == run_score(4, 9) * IRONMAN_SCORE_MULTIPLIER
    assert game.ironman_records["normal"].score == best.score
    assert game._new_record_note == (
        "New Ironman best score on Normal!"
    )


def test_summary_marks_ironman_and_scores_a_default_mode_run(tmp_path):
    game = make_game(tmp_path, seed=7, ironman=True)
    lines = game.summary_lines()
    assert any("Ironman run" in line for line in lines)
    assert any(
        line.startswith("Score:") for line in lines
    ), "an ironman Expedition run is scored, unlike a plain one"
    assert "Ironman" in game.run_summary()
    assert game.share_summary_line().endswith("| ironman")


def test_plain_default_mode_summary_has_no_score_row(tmp_path):
    game = make_game(tmp_path, seed=7)
    assert not any(
        line.startswith("Score:") for line in game.summary_lines()
    )
    assert "ironman" not in game.share_summary_line()


def test_records_screen_shows_the_ironman_best(tmp_path):
    game = make_game(tmp_path, seed=7, ironman=True)
    game.player.hp = 0
    game._announce_death()
    lines = game.records_lines()
    assert any(
        line.startswith("Ironman best (Normal): best:")
        for line in lines
    )


def test_arena_attempt_clears_the_flag(tmp_path):
    game = make_game(
        tmp_path, seed=7, ironman=True, choosing_difficulty=True
    )
    assert game.start_arena()
    assert game.ironman is False
