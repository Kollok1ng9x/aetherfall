"""Past-runs history (#30): cap, ordering, corrupt recovery, overlay."""

import datetime
import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.records import (
    HISTORY_LIMIT,
    PastRun,
    append_history,
    default_history_path,
    load_history,
    load_records,
    update_record,
)
from aetherfall.core.status import apply_status, get_status
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, apply_keybinding_overrides
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    overlay_panel_rect,
    status_template,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield
    # No pygame.quit(): later modules rely on the display mode.


def die(game):
    game.player.hp = 0
    game._announce_death()
    return game


# -- core history storage ---------------------------------------------------------


def test_append_and_load_newest_first(tmp_path):
    path = tmp_path / "nested" / "history.json"
    runs, saved = append_history(
        path, "normal", depth=3, kills=5, turns=40, seed=111,
        date="2026-12-18",
    )
    assert saved and len(runs) == 1
    runs, saved = append_history(
        path, "hard", depth=4, kills=9, turns=37, seed=1234,
        date="2026-12-19",
    )
    assert saved
    assert [run.seed for run in runs] == [1234, 111]  # newest first
    assert load_history(path) == runs
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["format"] == "aetherfall-history"
    assert data["runs"][0] == {
        "difficulty": "hard", "depth": 4, "kills": 9, "turns": 37,
        "seed": 1234, "date": "2026-12-19", "outcome": "fallen",
        "hero_class": "wanderer",
        "damage_dealt": 0, "damage_taken": 0, "items_used": 0,
        "duration_seconds": 0,
    }
    assert not path.with_suffix(".json.tmp").exists()  # atomic write
    assert runs[0].describe("Hard") == (
        "2026-12-19 Hard: depth 4, 9 kills, 37 turns, "
        "seed 1234, fallen"
    )


def test_history_is_capped_at_twenty(tmp_path):
    path = tmp_path / "history.json"
    for seed in range(25):
        runs, saved = append_history(
            path, "normal", depth=1, kills=seed, seed=seed,
            date="2026-12-19",
        )
        assert saved
    assert len(runs) == HISTORY_LIMIT == 20
    assert [run.seed for run in runs] == list(range(24, 4, -1))
    assert load_history(path) == runs
    # A hand-grown file over the cap is capped on load too.
    data = json.loads(path.read_text(encoding="utf-8"))
    data["runs"] = data["runs"] * 2
    path.write_text(json.dumps(data), encoding="utf-8")
    assert len(load_history(path)) == 20


def test_missing_and_corrupt_history_never_crashes(tmp_path):
    assert load_history(tmp_path / "missing.json") == []
    path = tmp_path / "history.json"
    for text in ("{not json", "[]", '"text"', '{"runs": []}',
                 '{"runs": {}}', ""):
        path.write_text(text, encoding="utf-8")
        assert load_history(path) == []
    # A corrupt file is replaced by the next finished run.
    runs, saved = append_history(
        path, "story", depth=2, kills=3, seed=7, date="2026-12-19"
    )
    assert saved and len(runs) == 1
    assert load_history(path)[0].difficulty == "story"


def test_invalid_history_entries_are_skipped(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(json.dumps({
        "format": "aetherfall-history",
        "version": 1,
        "runs": [
            {"difficulty": "hard", "depth": 4, "kills": 9,
             "turns": 37, "seed": 1, "date": "2026-12-19",
             "outcome": "fallen"},
            {"difficulty": "nightmare", "depth": 9, "kills": 9},
            {"difficulty": "normal", "depth": 0, "kills": 1},
            {"difficulty": "normal", "depth": 2, "kills": -1},
            {"difficulty": "normal", "depth": 2, "kills": 1,
             "date": "not-a-date"},
            {"difficulty": "normal", "depth": 2, "kills": 1,
             "outcome": "rage-quit"},
            "junk",
            {"difficulty": "story", "depth": 1, "kills": 0},
        ],
    }), encoding="utf-8")
    runs = load_history(path)
    assert [run.difficulty for run in runs] == ["hard", "story"]
    # A bare list of runs is accepted, like bare records.
    path.write_text(
        '[{"difficulty": "hard", "depth": 4, "kills": 9}]',
        encoding="utf-8",
    )
    assert load_history(path) == [
        PastRun(difficulty="hard", depth=4, kills=9)
    ]


def test_append_history_defaults_and_rejections(tmp_path):
    path = tmp_path / "history.json"
    runs, saved = append_history(path, "normal", depth=1, kills=0)
    assert saved
    # Date defaults to today (ISO), outcome to fallen.
    assert runs[0].date == datetime.date.today().isoformat()
    assert runs[0].outcome == "fallen"
    # Unknown difficulty/outcome records nothing.
    for kwargs in ({"difficulty": "nightmare"}, {"outcome": "rage-quit"}):
        runs, saved = append_history(
            path, kwargs.get("difficulty", "normal"),
            depth=1, kills=0, outcome=kwargs.get("outcome", "fallen"),
        )
        assert not saved and len(runs) == 1
    assert len(load_history(path)) == 1


def test_unwritable_history_still_returns_run(tmp_path):
    runs, saved = append_history(
        tmp_path, "normal", depth=2, kills=3, seed=5,
        date="2026-12-19",
    )
    assert not saved
    assert len(runs) == 1 and runs[0].seed == 5


def test_default_history_path_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFALL_HISTORY", str(tmp_path / "h.json"))
    assert default_history_path() == tmp_path / "h.json"
    monkeypatch.delenv("AETHERFALL_HISTORY")
    assert default_history_path().name == "history.json"
    assert default_history_path().parent.name == ".aetherfall"


# -- game integration: exactly once per finished run -------------------------------


def test_death_appends_history_exactly_once(tmp_path):
    records_path = tmp_path / "records.json"
    game = Game(seed=1234, difficulty="hard", records_path=records_path)
    # History lives beside the best-run records by default.
    assert game.history_path == tmp_path / "history.json"
    game.level, game.enemies_defeated, game.turn_count = 4, 9, 37
    die(game)
    history = load_history(tmp_path / "history.json")
    assert len(history) == 1
    run = history[0]
    assert (run.difficulty, run.depth, run.kills, run.turns, run.seed) == (
        "hard", 4, 9, 37, 1234,
    )
    assert run.outcome == "fallen"
    assert run.date == datetime.date.today().isoformat()
    assert game.history == history
    # Best-run records work exactly as before.
    assert load_records(records_path)["hard"].depth == 4
    # Redraws, repeated death handling, and menu re-entry (restart)
    # never duplicate the entry.
    game._announce_death()
    game.hud_lines()
    game.overlay_lines()
    # The leaderboard name prompt is up (this run qualifies);
    # Esc skips signing, then restart works as before.
    assert game.entering_name
    handle_key(pygame.K_ESCAPE, game)
    fresh = handle_key(pygame.K_r, game)
    assert fresh.choosing_difficulty
    assert len(fresh.history) == 1
    assert len(load_history(tmp_path / "history.json")) == 1
    # The records overlay on the fresh menu shows the run.
    handle_key(pygame.K_p, fresh)
    text = "\n".join(fresh.overlay_lines())
    assert "Hard: best: depth 4, 9 kills" in text
    assert "Hard Wanderer: depth 4, 9 kills, 37 turns, seed 1234, fallen" in text


def test_history_appends_even_without_new_best(tmp_path):
    records_path = tmp_path / "records.json"
    update_record(records_path, "hard", depth=6, kills=20)
    before = records_path.read_text(encoding="utf-8")
    game = Game(seed=5, difficulty="hard", records_path=records_path)
    game.level, game.enemies_defeated = 4, 9
    die(game)
    # Best-run records untouched; achievements note the finished run.
    data = json.loads(records_path.read_text(encoding="utf-8"))
    assert data["records"] == json.loads(before)["records"]
    assert data["achievements"]["stats"]["runs_finished"] == 1
    # Best records are untouched; only wave-2 achievement
    # progress (first finished run as this class) is added.
    after = json.loads(records_path.read_text(encoding="utf-8"))
    assert after["records"] == json.loads(before)["records"]
    assert after["achievements_wave2"]["classes_finished_keys"]
    assert len(load_history(tmp_path / "history.json")) == 1


def test_corrupt_history_never_breaks_menu_or_run_start(tmp_path):
    history_path = tmp_path / "history.json"
    history_path.write_text("{corrupt", encoding="utf-8")
    game = Game(
        seed=42, choosing_difficulty=True, history_path=history_path
    )
    assert game.history == []
    handle_key(pygame.K_p, game)  # records overlay still opens
    assert "No finished runs yet" in "\n".join(game.overlay_lines())
    handle_key(pygame.K_ESCAPE, game)
    handle_key(pygame.K_2, game)  # run start works
    assert not game.choosing_difficulty
    die(game)  # and death replaces the corrupt file with one run
    assert len(load_history(history_path)) == 1


def test_explicit_history_path_and_no_path_disables(tmp_path):
    history_path = tmp_path / "elsewhere" / "runs.json"
    game = Game(seed=1, history_path=history_path)
    die(game)
    assert len(load_history(history_path)) == 1
    # Direct construction without paths touches no files.
    game = Game(seed=1)
    assert game.history_path is None and game.history == []
    die(game)
    assert game.history == []


def test_loaded_dead_run_does_not_duplicate_history(tmp_path, monkeypatch):
    records_path = tmp_path / "records.json"
    save_path = tmp_path / "savegame.json"
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(save_path))
    game = Game(seed=9, records_path=records_path)
    die(game)
    game.save_to_file()
    assert "history" not in game.to_save_data()
    loaded = handle_key(pygame.K_F9, game)
    assert len(loaded.history) == 1
    loaded._announce_death()  # already announced in the save
    assert len(load_history(tmp_path / "history.json")) == 1


# -- records overlay -----------------------------------------------------------------


def test_records_lines_best_recent_and_display_cap(tmp_path):
    path = tmp_path / "history.json"
    for seed in range(15):
        append_history(
            path, "normal", depth=2, kills=seed, turns=10 + seed,
            seed=1000 + seed, date="2026-12-19",
        )
    update_record(tmp_path / "records.json", "normal", depth=5, kills=12)
    game = Game(
        seed=1,
        records_path=tmp_path / "records.json",
        history_path=path,
    )
    lines = game.records_lines()
    text = "\n".join(lines)
    assert "Story: no best yet" in text
    assert "Normal: best: depth 5, 12 kills" in text
    assert "Recent runs (newest first, 10 of 15 kept):" in text
    # Newest first, only ten shown.
    assert "seed 1014" in text and "seed 1005" in text
    assert "seed 1004" not in text
    assert lines[-1].startswith("P or Esc closes")


def test_records_overlay_is_free_and_menu_safe():
    game = Game(seed=42, choosing_difficulty=True)
    assert any(
        "P past runs" in line for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_p, game)
    assert game.overlay == "records" and game.choosing_difficulty
    handle_key(pygame.K_1, game)  # waits while open
    assert game.choosing_difficulty and game.overlay == "records"
    handle_key(pygame.K_p, game)  # same key closes
    assert game.overlay is None
    handle_key(pygame.K_2, game)
    assert not game.choosing_difficulty
    apply_status(game.player, status_template("frozen"))
    handle_key(pygame.K_p, game)
    handle_key(pygame.K_ESCAPE, game)
    assert game.turn_count == 0
    assert get_status(game.player, "frozen").turns_remaining == 2


def test_records_action_is_remappable():
    assert DEFAULT_KEYBINDINGS["records"] == (pygame.K_p,)
    bindings, errors = apply_keybinding_overrides({"records": "z"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_p, game)
    assert game.overlay is None
    handle_key(pygame.K_z, game)
    assert game.overlay == "records"
    assert "Z or Esc closes" in "\n".join(game.records_lines())
    bindings, errors = apply_keybinding_overrides({"wait": "p"})
    assert len(errors) == 1 and "records" in errors[0]


@pytest.mark.parametrize("large_text", [False, True])
def test_records_lines_fit_panel_and_window(tmp_path, large_text):
    path = tmp_path / "history.json"
    for seed in range(20):
        append_history(
            path, "hard", depth=12, kills=99, turns=999,
            seed=2147483647 - seed, date="2026-12-19",
        )
    game = Game(seed=1, history_path=path, large_text=large_text)
    lines = game.records_lines()
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    (left, top, width, height), spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
    assert height >= 40 + len(lines) * spacing
    for line in lines:
        assert font.size(line)[0] <= width - 48, line
    # And it draws, high-contrast under large text.
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    game.overlay = "records"
    draw(screen, game, pygame.font.SysFont(None, 20))
    if large_text:
        assert screen.get_at((left + 2, top + 2))[:3] == (0, 0, 0)


def test_hud_help_and_log_advertise_records():
    game = Game(seed=42)
    assert "P past runs" not in "\n".join(game.hud_lines())
    assert any("past runs P" in line for line in game.help_lines())
    assert any("shows best and" in m for m in game.log)
    large = Game(seed=42, large_text=True)
    assert "P past" not in "\n".join(large.hud_lines())
    assert any("past runs P" in line for line in large.help_lines())
