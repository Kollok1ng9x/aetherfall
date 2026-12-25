"""Speedrun timer/splits/PBs: pure core, Game hooks, save, overlay."""

import json

import pygame
import pytest

from aetherfall.core.palette import (
    load_speedrun_preference,
    save_speedrun_preference,
)
from aetherfall.core.savegame import SaveError
from aetherfall.core.speedrun import (
    SpeedrunTimer,
    format_delta,
    format_duration,
    load_pbs,
    pb_key,
    timer_from_data,
    update_pb,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    overlay_panel_rect,
    parse_cli_args,
)


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_format_duration_and_delta():
    assert format_duration(0) == "0:00.0"
    assert format_duration(83.45) == "1:23.4"
    assert format_duration(3723.26) == "1:02:03.3"
    assert format_duration(None) == "--:--.-"
    assert format_duration(-5) == "0:00.0"
    assert format_delta(-2.34) == "-0:02.3"
    assert format_delta(4.0) == "+0:04.0"
    assert format_delta(None) == "—"


def test_timer_pause_resume_splits_finish():
    timer = SpeedrunTimer()
    timer.start(100.0)
    assert timer.elapsed(160.0) == 60.0
    timer.pause(160.0)
    assert timer.elapsed(999.0) == 60.0
    timer.resume(200.0)
    split = timer.record_split(2, 230.0)
    assert (split.depth, split.elapsed, split.segment) == (2, 90.0, 90.0)
    assert timer.record_split(2, 231.0) is None  # duplicate
    assert timer.record_split(1, 231.0) is None  # out of order
    split = timer.record_split(3, 260.0)
    assert (split.elapsed, split.segment) == (120.0, 30.0)
    assert timer.finish(300.0) == 160.0
    assert timer.elapsed(9999.0) == 160.0
    assert timer.record_split(4, 300.0) is None  # finished


def test_timer_data_roundtrip_and_corrupt():
    timer = SpeedrunTimer()
    timer.start(0.0)
    timer.record_split(2, 50.0)
    data = timer.to_data(80.0)
    assert timer.elapsed(80.0) == 80.0  # snapshot does not mutate
    restored = timer_from_data(data)
    assert restored.elapsed(10**9) == 80.0  # paused
    assert [(s.depth, s.elapsed, s.segment) for s in restored.splits] == [
        (2, 50.0, 50.0)
    ]
    assert timer_from_data(None).elapsed(5.0) == 0.0  # old save
    for bad in (
        "nope",
        {"elapsed": -1},
        {"elapsed": float("inf")},
        {"elapsed": 10, "finished": "yes"},
        {"elapsed": 10, "splits": [[2, 20.0]]},  # split after total
        {"elapsed": 100, "splits": [[3, 50.0], [3, 60.0]]},
        {"elapsed": 100, "splits": [[1, 50.0]]},
        {"elapsed": 100, "splits": "x"},
    ):
        with pytest.raises(ValueError):
            timer_from_data(bad)


def test_pb_file_update_load_corrupt(tmp_path):
    path = tmp_path / "speedrun.json"
    assert load_pbs(path) == {}
    update = update_pb(path, "normal:wanderer", 2, 90.0)
    assert update.is_new_pb and update.previous is None and update.saved
    update = update_pb(path, "normal:wanderer", 2, 95.0)
    assert not update.is_new_pb and update.previous == 90.0
    update = update_pb(path, "normal:wanderer", 2, 80.0)
    assert update.is_new_pb and update.previous == 90.0
    update_pb(path, "hard:warden", 2, 70.0)  # other tables preserved
    assert load_pbs(path) == {
        "normal:wanderer": {2: 80.0},
        "hard:warden": {2: 70.0},
    }
    path.write_text("{corrupt", encoding="utf-8")
    assert load_pbs(path) == {}
    path.write_text(
        json.dumps(
            {"pbs": {"normal:wanderer": {"2": 50, "x": 1, "3": -4},
                     "junk": [1]}}
        ),
        encoding="utf-8",
    )
    assert load_pbs(path) == {"normal:wanderer": {2: 50.0}}


def descend_game(clock, tmp_path=None, **kwargs):
    game = Game(
        seed=1234,
        speedrun=True,
        time_source=clock,
        records_path=(tmp_path / "records.json") if tmp_path else None,
        **kwargs,
    )
    game.player.position = game.stairs
    # Clear any boss ward so descend is legal on floor 1 regardless.
    game.enemies = [e for e in game.enemies if not e.is_boss]
    return game


def test_descend_records_split_and_pb(tmp_path):
    clock = FakeClock()
    game = descend_game(clock, tmp_path)
    assert game.speedrun_eligible
    clock.advance(65.0)
    game.descend()
    assert game.level == 2
    assert [(s.depth, s.elapsed) for s in game.speedrun_timer.splits] == [
        (2, 65.0)
    ]
    assert any("Split depth 2: 1:05.0" in m and "New PB" in m
               for m in game.log)
    assert load_pbs(tmp_path / "speedrun.json") == {
        pb_key("normal", "wanderer"): {2: 65.0}
    }
    # A slower second run reports the delta and keeps the PB.
    clock2 = FakeClock()
    game2 = descend_game(clock2, tmp_path)
    clock2.advance(80.0)
    game2.descend()
    assert any("PB +0:15.0" in m for m in game2.log)
    assert load_pbs(tmp_path / "speedrun.json")[
        pb_key("normal", "wanderer")
    ][2] == 65.0


def test_mode_off_no_hud_no_pb_but_overlay_readable(tmp_path):
    clock = FakeClock()
    game = Game(
        seed=1234, time_source=clock,
        records_path=tmp_path / "records.json",
    )
    assert not game.speedrun_enabled and not game.speedrun_eligible
    assert "TIME" not in " ".join(game.hud_lines())
    game.player.position = game.stairs
    game.enemies = [e for e in game.enemies if not e.is_boss]
    clock.advance(30.0)
    game.descend()
    assert game.speedrun_timer.splits  # tracked for the overlay
    assert not (tmp_path / "speedrun.json").exists()  # but no PB
    assert not any(m.startswith("Split depth") for m in game.log)
    lines = game.speedrun_lines()
    assert any("Mode off" in line for line in lines)
    assert any("Depth 2: 0:30.0" in line for line in lines)


def test_mid_run_enable_is_not_pb_eligible(tmp_path):
    clock = FakeClock()
    game = Game(
        seed=1234, time_source=clock,
        records_path=tmp_path / "records.json",
    )
    game.toggle_speedrun()  # mid-run: HUD only
    assert game.speedrun_enabled and not game.speedrun_eligible
    assert "TIME 0:00.0" in " ".join(game.hud_lines())
    game.player.position = game.stairs
    game.enemies = [e for e in game.enemies if not e.is_boss]
    clock.advance(40.0)
    game.descend()
    assert not (tmp_path / "speedrun.json").exists()
    assert any("Mode on mid-run" in line for line in game.speedrun_lines())


def test_menu_toggle_and_run_start_eligibility(tmp_path):
    clock = FakeClock()
    settings = tmp_path / "settings.json"
    game = Game(
        seed=42, choosing_difficulty=True, time_source=clock,
        palette_path=settings,
    )
    assert "Pause speedrun off" in " ".join(game.difficulty_menu_lines())
    clock.advance(600.0)  # menu time never counts
    handle_key(pygame.K_PAUSE, game)
    assert game.speedrun_enabled and game.choosing_difficulty
    assert load_speedrun_preference(settings) is True
    handle_key(pygame.K_2, game)  # start Normal
    assert game.speedrun_eligible
    clock.advance(12.0)
    assert game.speedrun_elapsed() == 12.0
    assert "TIME 0:12.0" in " ".join(game.hud_lines())


def test_overlay_pauses_timer_and_j_toggles_free():
    clock = FakeClock()
    game = Game(seed=42, speedrun=True, time_source=clock)
    clock.advance(20.0)
    turn = game.turn_count
    handle_key(pygame.K_PAUSE, game)
    assert game.overlay == "speedrun" and game.turn_count == turn
    clock.advance(500.0)  # reading splits is free
    assert game.speedrun_elapsed() == 20.0
    assert "Time 0:20.0 (paused)" in " ".join(game.overlay_lines())
    handle_key(pygame.K_i, game)  # switch overlay, still paused
    assert game.overlay == "inventory"
    clock.advance(500.0)
    assert game.speedrun_elapsed() == 20.0
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    clock.advance(5.0)
    assert game.speedrun_elapsed() == 25.0


def test_death_finishes_timer():
    clock = FakeClock()
    game = Game(seed=42, speedrun=True, time_source=clock)
    clock.advance(33.0)
    game.player.hp = 0
    game._announce_death()
    clock.advance(999.0)
    assert game.speedrun_elapsed() == 33.0
    assert "final" in " ".join(game.speedrun_lines())


def test_save_roundtrip_old_and_corrupt(tmp_path):
    clock = FakeClock()
    game = descend_game(clock, tmp_path)
    clock.advance(50.0)
    game.descend()
    clock.advance(10.0)
    data = game.to_save_data()
    assert data["speedrun"]["elapsed"] == 60.0
    assert data["speedrun"]["eligible"] is True
    loaded = Game.from_save_data(json.loads(json.dumps(data)))
    assert loaded.speedrun_eligible
    assert [(s.depth, s.elapsed) for s in loaded.speedrun_timer.splits] == [
        (2, 50.0)
    ]
    assert loaded.speedrun_elapsed() >= 60.0  # resumed on load
    # Old save: no speedrun field at all.
    old = json.loads(json.dumps(data))
    del old["speedrun"]
    loaded_old = Game.from_save_data(old)
    assert not loaded_old.speedrun_eligible
    assert loaded_old.speedrun_timer.splits == []
    # Corrupt speedrun fields are rejected, never silently zeroed.
    for bad in (
        {"elapsed": -1, "splits": [], "eligible": True},
        {"elapsed": 10, "splits": [[2, 99.0]], "eligible": True},
        {"elapsed": 10, "splits": [], "eligible": "yes"},
    ):
        corrupt = json.loads(json.dumps(data))
        corrupt["speedrun"] = bad
        with pytest.raises(SaveError):
            Game.from_save_data(corrupt)


def test_generation_identical_on_off():
    on = Game(seed=777, speedrun=True, time_source=FakeClock())
    off = Game(seed=777, time_source=FakeClock())
    assert on.grid == off.grid and on.stairs == off.stairs
    assert [e.position for e in on.enemies] == [
        e.position for e in off.enemies
    ]


def test_preference_and_cli(tmp_path):
    settings = tmp_path / "settings.json"
    assert load_speedrun_preference(settings) is False
    assert save_speedrun_preference(True, settings)
    assert load_speedrun_preference(settings) is True
    assert parse_cli_args([]).speedrun is None
    assert parse_cli_args(["--speedrun"]).speedrun is True
    assert parse_cli_args(["--no-speedrun"]).speedrun is False


@pytest.mark.parametrize("large_text", [False, True])
def test_overlay_and_hud_fit_and_draw(large_text):
    pygame.init()
    clock = FakeClock()
    game = Game(
        seed=1234, speedrun=True, large_text=large_text,
        time_source=clock,
    )
    # Fabricate a deep split list: latest-10 cap keeps panel in window.
    for depth in range(2, 22):
        clock.advance(30.0)
        game.speedrun_timer.record_split(depth, clock.now)
    game.level = 21
    lines = game.speedrun_lines()
    assert any("latest 10 of 20 splits" in line for line in lines)
    font = pygame.font.SysFont(None, 24 if large_text else 20,
                                bold=large_text)
    (left, top, width, height), _spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
    for line in lines:
        assert font.size(line)[0] <= width - 48, line
    assert "TIME" in " ".join(game.hud_lines())
    assert "speedrun" in " ".join(game.help_lines())
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    game.overlay = "speedrun"
    for renderer in ("sprites", "shapes"):
        draw(screen, game, pygame.font.SysFont(None, 20),
             renderer=renderer)
