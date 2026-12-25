"""Run replay recording and headless playback verification."""

from __future__ import annotations

import json

import pygame
import pytest

from aetherfall.core import replay as replay_core
from aetherfall.core.replay import (
    Replay,
    ReplayError,
    ReplayRecorder,
    ReplayResult,
    default_replay_dir,
    load_replay,
    replay_from_data,
    save_replay,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
from aetherfall.main import (
    Game,
    handle_key,
    main,
    parse_cli_args,
    run_replay,
    verify_replay,
)


def fallen_result(**overrides):
    values = {
        "outcome": "fallen",
        "depth": 3,
        "kills": 9,
        "turns": 87,
        "hero_hp": 0,
        "hero_position": (12, 7),
    }
    values.update(overrides)
    return ReplayResult(**values)


def test_recorder_keeps_only_gameplay_actions():
    recorder = ReplayRecorder(seed=1, difficulty="normal")
    for action in ("move_up", "palette", "inventory", "save", "wait"):
        recorder.record(action)
    assert recorder.actions == ["move_up", "wait"]


def test_replay_round_trip_and_collision_suffix(tmp_path):
    replay = Replay(
        seed=1234,
        difficulty="hard",
        actions=("move_right", "wait"),
        daily=True,
        game_version="0.23.0",
        date="2026-12-19",
        result=fallen_result(),
    )
    first = save_replay(replay, tmp_path / "replays")
    second = save_replay(replay, tmp_path / "replays")
    assert first.name == "aetherfall-2026-12-19-seed1234-hard-87t.json"
    assert second.name.endswith("-2.json")
    assert load_replay(first) == replay
    assert not list((tmp_path / "replays").glob("*.tmp"))


def test_default_replay_dir_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFALL_REPLAYS", str(tmp_path / "elsewhere"))
    assert default_replay_dir() == tmp_path / "elsewhere"


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"format": "other", "version": 1},
        {"format": "aetherfall-replay", "version": True},
        {"format": "aetherfall-replay", "version": 99},
        {
            "format": "aetherfall-replay",
            "version": 1,
            "seed": True,
            "difficulty": "normal",
            "actions": [],
        },
        {
            "format": "aetherfall-replay",
            "version": 1,
            "seed": 1,
            "difficulty": "nightmare",
            "actions": [],
        },
        {
            "format": "aetherfall-replay",
            "version": 1,
            "seed": 1,
            "difficulty": "normal",
            "actions": ["teleport"],
        },
        {
            "format": "aetherfall-replay",
            "version": 1,
            "seed": 1,
            "difficulty": "normal",
            "actions": [],
            "result": {"outcome": "fallen"},
        },
    ],
)
def test_replay_from_data_rejects_mangled_files(data):
    with pytest.raises(ReplayError):
        replay_from_data(data)


def test_replay_extra_fields_ignored_and_action_cap(monkeypatch):
    data = Replay(seed=1, difficulty="normal").to_data()
    data["future_field"] = {"anything": True}
    assert replay_from_data(data).seed == 1
    monkeypatch.setattr(replay_core, "MAX_REPLAY_ACTIONS", 2)
    data["actions"] = ["wait", "wait", "wait"]
    with pytest.raises(ReplayError, match="too many actions"):
        replay_from_data(data)


def test_load_replay_corrupt_and_missing(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff\xfe not json")
    with pytest.raises(ReplayError):
        load_replay(bad)
    with pytest.raises(ReplayError):
        load_replay(tmp_path / "missing.json")


def test_handle_key_records_canonical_actions_only(tmp_path):
    bindings = dict(DEFAULT_KEYBINDINGS)
    bindings["move_right"] = (pygame.K_n,)  # remapped movement
    game = Game(
        seed=1234,
        keybindings=bindings,
        replay_dir=tmp_path,
    )
    handle_key(pygame.K_n, game)  # move_right via the remap
    handle_key(pygame.K_c, game)  # palette: presentation only
    handle_key(pygame.K_i, game)  # inventory overlay opens
    handle_key(pygame.K_RIGHT, game)  # swallowed by the overlay
    handle_key(pygame.K_ESCAPE, game)  # closes overlay, not recorded
    handle_key(pygame.K_SPACE, game)  # wait
    assert game.replay_recorder is not None
    assert game.replay_recorder.actions == ["move_right", "wait"]


def test_menu_seed_and_difficulty_are_what_gets_recorded(tmp_path):
    game = Game(seed=1, choosing_difficulty=True, replay_dir=tmp_path)
    handle_key(pygame.K_s, game)
    for key in (pygame.K_4, pygame.K_2):
        handle_key(key, game)
    handle_key(pygame.K_RETURN, game)  # confirm seed 42
    handle_key(pygame.K_3, game)  # Hard
    handle_key(pygame.K_SPACE, game)
    recorder = game.replay_recorder
    assert recorder is not None
    assert (recorder.seed, recorder.difficulty) == (42, "hard")
    assert recorder.actions == ["wait"]


def test_playback_reproduces_recorded_run(tmp_path):
    game = Game(seed=1234, difficulty="hard", replay_dir=tmp_path)
    for key in (
        pygame.K_RIGHT,
        pygame.K_RIGHT,
        pygame.K_DOWN,
        pygame.K_TAB,
        pygame.K_ESCAPE,
        pygame.K_SPACE,
        pygame.K_q,
        pygame.K_LEFT,
        pygame.K_UP,
    ):
        handle_key(key, game)
    assert game.replay_recorder is not None
    replay = game.replay_recorder.to_replay(game.replay_result())
    played, mismatches = verify_replay(replay)
    assert mismatches == []
    assert played.replay_result() == game.replay_result()
    assert played.log == game.log
    # Playback is side-effect free: nothing attached to persist to.
    assert played.records_path is None
    assert played.history_path is None
    assert played.replay_dir is None
    assert played.replay_recorder is None


def test_death_saves_replay_and_banner_notes_it(tmp_path):
    # Seed 42: waiting in place is fatal within ~30 turns, so the
    # whole run (and its replay) is produced by real inputs.
    game = Game(seed=42, replay_dir=tmp_path / "replays")
    for _ in range(200):
        if not game.player.is_alive:
            break
        handle_key(pygame.K_SPACE, game)
    assert not game.player.is_alive
    assert game.replay_path is not None
    assert game.replay_path.is_file()
    assert game.replay_note == "Replay saved."
    assert "Replay saved." in game.death_banner_lines()[2]
    assert any(
        line.startswith("Replay saved: ") for line in game.log
    )
    replay = load_replay(game.replay_path)
    assert replay.seed == 42
    assert replay.difficulty == "normal"
    assert set(replay.actions) == {"wait"}
    assert replay.result is not None
    assert replay.result.outcome == "fallen"
    # Headless verification of the saved file, end to end.
    assert main(["--replay", str(game.replay_path)]) == 0


def test_death_without_replay_dir_notes_nothing(tmp_path):
    game = Game(seed=42)
    game.player.hp = 0
    game._announce_death()
    assert game.replay_path is None
    assert "Replay" not in game.death_banner_lines()[2]
    assert list(tmp_path.iterdir()) == []


def test_death_replay_save_failure_never_crashes(tmp_path):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    game = Game(seed=42, replay_dir=blocker)
    game.player.hp = 0
    game._announce_death()
    assert game.replay_path is None
    assert game.replay_note == "Replay not saved."
    assert "Replay not saved." in game.death_banner_lines()[2]


def test_loaded_run_does_not_record(tmp_path):
    game = Game(seed=1234, replay_dir=tmp_path / "replays")
    handle_key(pygame.K_SPACE, game)
    save_path = tmp_path / "save.json"
    game.save_to_file(save_path)
    loaded = Game.load_from_file(save_path)
    loaded.replay_dir = tmp_path / "replays"
    handle_key(pygame.K_SPACE, loaded)
    assert loaded.replay_recorder is None
    loaded.player.hp = 0
    loaded._announce_death()
    assert loaded.replay_path is None
    assert not (tmp_path / "replays").exists()


def test_restart_carries_replay_dir_to_next_run(tmp_path):
    game = Game(seed=42, replay_dir=tmp_path)
    fresh = handle_key(pygame.K_r, game)
    assert fresh.choosing_difficulty
    assert fresh.replay_dir == tmp_path
    handle_key(pygame.K_2, fresh)
    assert fresh.replay_recorder is not None
    assert fresh.replay_recorder.seed == fresh.seed


def test_cli_replay_mismatch_and_corrupt_exit_1(tmp_path, capsys):
    replay = Replay(
        seed=1234,
        difficulty="normal",
        actions=("wait",),
        result=fallen_result(turns=999),
    )
    path = save_replay(replay, tmp_path)
    assert main(["--replay", str(path)]) == 1
    assert "Mismatch" in capsys.readouterr().err
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    assert main(["--replay", str(bad)]) == 1
    assert main(["--replay", str(tmp_path / "missing.json")]) == 1


def test_cli_replay_without_result_still_plays(tmp_path, capsys):
    path = save_replay(
        Replay(seed=1234, difficulty="normal", actions=("wait",)),
        tmp_path,
    )
    assert main(["--replay", str(path)]) == 0
    out = capsys.readouterr().out
    assert "Replay: seed 1234" in out
    assert "Result:" in out
    assert parse_cli_args(["--replay", "x.json"]).replay == "x.json"
    assert parse_cli_args([]).replay is None


def test_run_replay_uses_recorded_difficulty_and_daily():
    replay = Replay(
        seed=20261219, difficulty="story", daily=True, actions=()
    )
    game = run_replay(replay)
    assert game.difficulty == "story"
    assert game.daily is True
    assert game.seed == 20261219
    # The replay JSON itself stays plain and inspectable.
    assert json.loads(json.dumps(replay.to_data()))["daily"] is True
