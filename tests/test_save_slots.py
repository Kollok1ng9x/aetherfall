"""Tests for multiple save slots (3) with menu/CLI selection."""

import json
import os
from datetime import datetime

import pygame
import pytest

from aetherfall.core.palette import (
    load_save_slot_preference,
    save_save_slot_preference,
)
from aetherfall.core.save_slots import (
    list_save_slots,
    next_save_slot,
    normalize_save_slot,
    read_save_slot_info,
    save_slot_path,
    slot_from_path,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, apply_keybinding_overrides
from aetherfall.main import Game, handle_key, parse_cli_args


def test_slot_paths_slot1_is_the_historical_file(tmp_path):
    base = tmp_path / "savegame.json"
    assert save_slot_path(base, 1) == base
    assert save_slot_path(base, 2) == tmp_path / "savegame-slot2.json"
    assert save_slot_path(base, 3) == tmp_path / "savegame-slot3.json"
    # Custom base names keep their slots beside them.
    custom = tmp_path / "my-run.json"
    assert save_slot_path(custom, 2) == tmp_path / "my-run-slot2.json"
    assert slot_from_path(base) == (base, 1)
    assert slot_from_path(tmp_path / "savegame-slot3.json") == (base, 3)
    assert slot_from_path(custom) == (custom, 1)


def test_normalize_and_cycle_slots():
    assert [normalize_save_slot(v) for v in (1, 2, 3, "2")] == [1, 2, 3, 2]
    for junk in (0, 4, -1, None, True, 2.0, "x", [], {}):
        assert normalize_save_slot(junk) == 1
    assert [next_save_slot(s) for s in (1, 2, 3)] == [2, 3, 1]


def test_empty_and_corrupt_slot_metadata(tmp_path):
    base = tmp_path / "savegame.json"
    infos = list_save_slots(base)
    assert [info.slot for info in infos] == [1, 2, 3]
    assert all(not info.exists for info in infos)
    assert infos[0].describe(selected=True) == "Save slot 1: empty [selected]"

    (tmp_path / "savegame-slot2.json").write_text("{nope", encoding="utf-8")
    (tmp_path / "savegame-slot3.json").write_text(
        json.dumps({"format": "other-game"}), encoding="utf-8"
    )
    infos = list_save_slots(base)
    assert infos[1].exists and infos[1].summary() == "corrupt save"
    assert infos[2].exists and infos[2].summary() == "corrupt save"


def test_slot_metadata_depth_date_class(tmp_path):
    base = tmp_path / "savegame.json"
    game = Game(seed=42, difficulty="hard", save_path=base, save_slot=2)
    game.level = 4
    game.player.hp = 17
    game.save_to_file()
    # Class is an additive field from the hero-classes work; a save
    # carrying it names it, older saves read as the classic hero.
    path = tmp_path / "savegame-slot2.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["hero_class"] = "pyromancer"
    path.write_text(json.dumps(data), encoding="utf-8")
    stamp = datetime(2026, 12, 19, 19, 31).timestamp()
    os.utime(path, (stamp, stamp))

    info = read_save_slot_info(base, 2)
    assert info.exists and info.error is None
    assert info.level == 4
    assert info.difficulty_label == "Hard"
    assert info.hero_class == "Pyromancer"
    assert info.summary() == (
        "Depth 4, Hard, Pyromancer, HP 17/40, 2026-12-19 19:31"
    )
    assert not (tmp_path / "savegame.json").exists()

    game.save_slot = 1
    game.save_to_file()
    assert read_save_slot_info(base, 1).hero_class == "Wanderer"


def test_slots_are_independent_and_slot1_backward_compatible(tmp_path):
    base = tmp_path / "savegame.json"
    first = Game(seed=11, save_path=base)  # slot 1 by default
    first.wait()
    first.save_to_file()
    # Slot 1 wrote exactly the historical file, loadable the old way.
    assert base.exists()
    assert Game.load_from_file(base).seed == 11

    second = Game(seed=22, save_path=base, save_slot=2)
    second.level = 3
    second.save_to_file()
    assert Game.load_from_file(base).seed == 11  # slot 1 untouched
    loaded = Game.load_from_file(tmp_path / "savegame-slot2.json")
    assert loaded.seed == 22 and loaded.level == 3
    # The loaded game remembers its slot/base for the next save.
    assert loaded.save_slot == 2 and loaded.save_path == base
    loaded.save_to_file()
    assert Game.load_from_file(base).seed == 11


def test_load_from_file_slot_keyword_uses_env_base(tmp_path, monkeypatch):
    base = tmp_path / "savegame.json"
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(base))
    Game(seed=33, save_path=base, save_slot=3).save_to_file()
    loaded = Game.load_from_file(slot=3)
    assert loaded.seed == 33 and loaded.save_slot == 3
    with pytest.raises(Exception, match="No saved game"):
        Game.load_from_file(slot=2)


def test_menu_cycle_and_metadata_line(tmp_path):
    base = tmp_path / "savegame.json"
    Game(seed=5, save_path=base, save_slot=2).save_to_file()
    game = Game(
        seed=42, choosing_difficulty=True, save_path=base,
        palette_path=tmp_path / "settings.json",
    )
    assert any(
        "Save slot 1/3: empty (ScrollLock cycles" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_SCROLLLOCK, game)
    assert game.save_slot == 2 and game.choosing_difficulty
    assert any(
        "Save slot 2/3: Depth 1, Normal, Wanderer" in line
        for line in game.difficulty_menu_lines()
    )
    # Selection persisted to the shared settings file.
    assert load_save_slot_preference(tmp_path / "settings.json") == 2
    handle_key(pygame.K_SCROLLLOCK, game)
    handle_key(pygame.K_SCROLLLOCK, game)
    assert game.save_slot == 1  # wraps


def test_in_game_cycle_save_load_keys_use_active_slot(tmp_path):
    base = tmp_path / "savegame.json"
    game = Game(seed=42, save_path=base)
    handle_key(pygame.K_SCROLLLOCK, game)  # -> slot 2, free action
    assert game.save_slot == 2 and game.turn_count == 0
    handle_key(pygame.K_F5, game)
    assert (tmp_path / "savegame-slot2.json").exists()
    assert not base.exists()
    assert game.log[-1] == "Game saved to slot 2."
    game.level = 9
    loaded = handle_key(pygame.K_F9, game)
    assert loaded is not game and loaded.level == 1
    assert loaded.save_slot == 2 and loaded.save_path == base
    assert loaded.log[-1] == "Game loaded from slot 2."
    # Restart keeps the slot selection.
    fresh = handle_key(pygame.K_r, loaded)
    assert fresh.save_slot == 2 and fresh.save_path == base


def test_save_slot_action_is_remappable():
    assert DEFAULT_KEYBINDINGS["save_slot"] == (pygame.K_SCROLLLOCK,)
    bindings, errors = apply_keybinding_overrides({"save_slot": "z"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_SCROLLLOCK, game)
    assert game.save_slot == 1  # remapped away in game
    handle_key(pygame.K_z, game)
    assert game.save_slot == 2
    assert any("Z slot" in line for line in game.help_lines())


def test_records_overlay_lists_all_slots(tmp_path):
    base = tmp_path / "savegame.json"
    Game(seed=5, save_path=base, save_slot=3).save_to_file()
    game = Game(seed=42, save_path=base, save_slot=3)
    lines = game.records_lines()
    assert "Save slot 1: empty" in lines
    assert "Save slot 2: empty" in lines
    assert any(
        line.startswith("Save slot 3: Depth 1") and "[selected]" in line
        for line in lines
    )
    assert lines[-1].startswith("P or Esc closes")


def test_slot_preference_round_trip_and_corrupt(tmp_path):
    path = tmp_path / "settings.json"
    assert load_save_slot_preference(path) == 1
    assert save_save_slot_preference(3, path)
    assert load_save_slot_preference(path) == 3
    data = json.loads(path.read_text(encoding="utf-8"))
    data["palette"] = "colorblind"  # other keys preserved on rewrite
    path.write_text(json.dumps(data), encoding="utf-8")
    assert save_save_slot_preference(2, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["save_slot"] == 2 and data["palette"] == "colorblind"
    path.write_text("{corrupt", encoding="utf-8")
    assert load_save_slot_preference(path) == 1


def test_cli_slot_selection():
    assert parse_cli_args([]).slot is None
    assert parse_cli_args(["--slot", "2"]).slot == 2
    with pytest.raises(SystemExit):
        parse_cli_args(["--slot", "4"])


def test_slot_selection_never_in_run_save(tmp_path):
    game = Game(seed=42, save_path=tmp_path / "savegame.json", save_slot=3)
    assert "save_slot" not in game.to_save_data()
    loaded = Game.from_save_data(game.to_save_data())
    assert loaded.save_slot == 1  # slot is file location, not run state
