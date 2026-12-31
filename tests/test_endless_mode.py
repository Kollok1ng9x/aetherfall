"""Endless/score-attack mode + Expedition victory at depth 15."""

import json

import pygame
import pytest

from aetherfall.core.records import (
    BestRecord,
    load_history,
    load_mode_records,
    load_records,
    load_victories,
    records_to_data,
    update_record,
)
from aetherfall.core.run_modes import (
    VICTORY_DEPTH,
    normalize_run_mode,
    run_score,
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


def descend_to(game, level):
    game.level = level - 1
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == level


def win_at_victory_depth(game):
    """Clear the victory floor: fell its boss, then take the stairs.

    The victory offer fires on that stairs attempt, with the hero
    still standing on the victory depth.
    """
    descend_to(game, VICTORY_DEPTH)
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 0
    game.player.position = game.stairs
    game.descend()
    assert game.victory_pending and game.level == VICTORY_DEPTH
    # The boss's XP may open a level-up talent choice, which the
    # player answers before the win screen; resolve it so callers
    # face the win screen directly.
    if game.pending_talents:
        assert game.choose_talent(0)


def test_score_is_pure_monotonic_and_clamped():
    assert run_score(1, 0) == 0
    assert run_score(15, 0) == 14_000
    assert run_score(15, 10, victory=True) == 19_250
    assert run_score(0, -5) == 0
    assert normalize_run_mode("bogus") == "expedition"
    assert normalize_run_mode(None) == "expedition"


def test_menu_toggle_and_cli():
    game = Game(seed=1, choosing_difficulty=True)
    assert game.run_mode == "expedition"
    assert any(
        "Mode: Expedition" in line and "depth 15" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_e, game)
    assert game.run_mode == "endless"
    assert any(
        "Mode: Endless" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_e, game)
    assert game.run_mode == "expedition"
    handle_key(pygame.K_2, game)
    assert not game.choosing_difficulty
    # Locked once the run starts.
    assert game.toggle_run_mode() == "expedition"
    assert parse_cli_args(["--mode", "endless"]).run_mode == "endless"
    assert parse_cli_args(["--endless"]).run_mode == "endless"
    assert parse_cli_args([]).run_mode is None


def test_mode_never_changes_generation():
    expedition = Game(seed=99)
    endless = Game(seed=99, run_mode="endless")
    assert expedition.grid == endless.grid
    assert [e.position for e in expedition.enemies] == [
        e.position for e in endless.enemies
    ]
    assert expedition.stairs == endless.stairs


def test_expedition_victory_at_depth_15_and_continue():
    game = Game(seed=7)
    descend_to(game, VICTORY_DEPTH)
    # Arriving at depth 15 wins nothing yet: its boss still stands
    # between the hero and the stairs, and seals them.
    assert not game.victory_achieved and not game.victory_pending
    game.player.position = game.stairs
    game.descend()
    assert not game.victory_pending and game.level == VICTORY_DEPTH
    # Fell the boss and take the stairs: the offer fires, and the
    # hero is still on depth 15 while it is pending.
    game.living_boss().hp = 0
    game.descend()
    assert game.victory_achieved and game.victory_pending
    assert game.level == VICTORY_DEPTH
    assert game.enemies_defeated == 1  # the boss itself
    assert game.score == run_score(15, 1, victory=True)
    assert "Victory!" in game.log[-1]
    lines = game.victory_banner_lines()
    assert "Victory" in lines[0]
    assert "Expedition" in lines[1] and "victory" in lines[1]
    assert "descend into loop 1" in lines[2]
    # Input waits on the win screen.
    position, turns = game.player.position, game.turn_count
    handle_key(pygame.K_d, game)
    game.player_move(1, 0)
    game.descend()
    assert game.player.position == position
    assert game.turn_count == turns and game.level == 15
    # The boss's XP bought a level-up talent choice, answered
    # before the win screen (the overlay takes input precedence).
    if game.pending_talents:
        assert game.choose_talent(0)
    # Enter banks the victory and play resumes endless.
    handle_key(pygame.K_RETURN, game)
    assert not game.victory_pending and game.victory_achieved
    assert any("WON" in line for line in game.hud_lines())
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == 16 and not game.victory_pending


def test_finish_at_win_screen_records_victory_once(tmp_path):
    records = tmp_path / "records.json"
    game = Game(
        seed=7,
        records_path=records,
        history_path=tmp_path / "history.json",
    )
    win_at_victory_depth(game)
    game.enemies_defeated = 30
    # R finishes the run at the win screen; the end-of-run
    # summary rises over it first (test_run_summary_screen.py).
    same = handle_key(pygame.K_r, game)
    assert same is game and game._summary_showing
    assert game.run_finished and not game.victory_pending
    assert load_victories(records) == {"normal": 1}
    mode_best = load_mode_records(records)["normal"]["expedition"]
    assert mode_best.depth == 15 and mode_best.victory
    assert mode_best.score == run_score(15, 30, victory=True)
    history = load_history(tmp_path / "history.json")
    assert history[0].outcome == "victory" and history[0].victory
    assert history[0].score == mode_best.score
    # The next R dismisses the summary and restarts, as the win
    # screen's restart always did.
    fresh = handle_key(pygame.K_r, game)
    assert fresh is not game and fresh.choosing_difficulty
    assert fresh.run_mode == "expedition"
    # Recording again is a no-op.
    game.finish_victory()
    game._record_finished_run("victory")
    assert load_victories(records) == {"normal": 1}
    assert len(load_history(tmp_path / "history.json")) == 1


def test_won_run_that_later_falls_records_victory_once(tmp_path):
    records = tmp_path / "records.json"
    game = Game(
        seed=7,
        records_path=records,
        history_path=tmp_path / "history.json",
    )
    win_at_victory_depth(game)
    assert game.continue_endless()
    game.player.hp = 0
    game._announce_death()
    game._announce_death()
    assert load_victories(records) == {"normal": 1}
    history = load_history(tmp_path / "history.json")
    assert len(history) == 1
    assert history[0].outcome == "fallen" and history[0].victory
    assert "won" in history[0].describe("Normal", "Wanderer")


def test_endless_has_no_victory_interruption(tmp_path):
    records = tmp_path / "records.json"
    game = Game(
        seed=7,
        run_mode="endless",
        records_path=records,
        history_path=tmp_path / "history.json",
    )
    assert any("SCORE 0" in line for line in game.hud_lines())
    descend_to(game, VICTORY_DEPTH)
    assert not game.victory_achieved and not game.victory_pending
    assert game.score == 14_000
    game.player.hp = 0
    game._announce_death()
    assert load_victories(records) == {}
    best = load_mode_records(records)["normal"]["endless"]
    assert best.score == 14_000 and not best.victory
    history = load_history(tmp_path / "history.json")
    assert history[0].mode == "endless" and history[0].score == 14_000
    assert "Endless" in game.share_summary_line()


def test_mode_records_rank_by_score_and_stay_additive(tmp_path):
    path = tmp_path / "records.json"
    update_record(
        path, "normal", depth=10, kills=0, mode="endless", score=9000
    )
    update = update_record(
        path, "normal", depth=9, kills=100, mode="endless", score=10500
    )
    assert update.is_new_mode_best
    assert load_mode_records(path)["normal"]["endless"].depth == 9
    # Overall best still ranks by depth.
    assert load_records(path)["normal"].depth == 10
    # No mode/class/victory data: byte-identical old format.
    plain = records_to_data({"normal": BestRecord(depth=3, kills=2)})
    assert set(plain) == {"format", "version", "records"}
    assert set(plain["records"]["normal"]) == {
        "depth", "kills", "turns", "seed",
    }
    # Older file loads with empty mode data.
    path.write_text(json.dumps(plain), encoding="utf-8")
    assert load_mode_records(path) == {}
    assert load_victories(path) == {}


def test_save_round_trip_and_old_save(tmp_path):
    game = Game(seed=7, run_mode="endless")
    descend_to(game, 3)
    data = game.to_save_data()
    loaded = Game.from_save_data(data)
    assert loaded.run_mode == "endless"
    assert not loaded.victory_achieved

    won = Game(seed=7)
    win_at_victory_depth(won)
    loaded = Game.from_save_data(won.to_save_data())
    assert loaded.victory_achieved and loaded.victory_pending

    old = dict(data)
    for field in (
        "run_mode", "victory_achieved", "victory_pending",
        "run_finished", "run_recorded",
    ):
        old.pop(field)
    loaded = Game.from_save_data(old)
    assert loaded.run_mode == "expedition"
    assert not loaded.victory_achieved

    corrupt = dict(data, run_mode="turbo")
    with pytest.raises(SaveError, match="run_mode"):
        Game.from_save_data(corrupt)
    corrupt = dict(data, victory_pending="yes")
    with pytest.raises(SaveError, match="victory_pending"):
        Game.from_save_data(corrupt)


def test_records_lines_show_mode_bests_and_victories(tmp_path):
    records = tmp_path / "records.json"
    update_record(
        records, "normal", depth=15, kills=10,
        mode="expedition", score=19250, victory=True,
    )
    game = Game(seed=1, records_path=records)
    text = "\n".join(game.records_lines())
    assert "Expedition on Normal (victories: 1):" in text
    assert "19250 pts" in text
    assert "Endless on Normal: no best yet" in text


def test_draw_victory_screen_all_modes():
    pygame.init()
    pygame.display.set_mode((64, 64))
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for large in (False, True):
        for renderer in ("sprites", "shapes"):
            game = Game(seed=7, large_text=large)
            win_at_victory_depth(game)
            before = (game.level, game.turn_count, game.victory_pending)
            draw(screen, game, font, renderer=renderer, now_ms=5000)
            assert (game.level, game.turn_count, game.victory_pending) == before
