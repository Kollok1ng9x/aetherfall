"""Save migration framework: versioned upgrades, backup rotation,
and corruption recovery prompt data.

The promises pinned here: v1 saves load through the chain without
the caller's data being mutated, future/corrupt versions still fail
with readable SaveError, saving rotates at most three backups (and
quarantines a corrupt previous file instead of evicting good
backups), and a failed load carries prompt data naming a backup
that really loads -- without ever loading it implicitly.
"""

import copy
import json

import pygame
import pytest

from aetherfall.core.save_migration import (
    BACKUP_COUNT,
    MIGRATION_STEPS,
    MIGRATIONS,
    backup_path,
    build_save_recovery_prompt,
    corrupt_path,
    inspect_save_candidate,
    migrate_save_data,
    rotate_save_backups,
)
from aetherfall.core.savegame import SAVE_VERSION, SaveError
from aetherfall.main import Game, handle_key, main, parse_cli_args


def v2_data(seed=42):
    return Game(seed=seed).to_save_data()


def v1_data(seed=42):
    """A v1 save as an older build wrote it: additive fields absent."""
    data = v2_data(seed)
    data["version"] = 1
    for field in (
        "daily",
        "tutorial_active",
        "tutorial_step",
        "smoke_turns",
        "ability_ready_turn",
        "difficulty",
        "hero_class",
        "floor_event",
        "enemies_defeated",
        "traps",
        "doors",
        "shrines",
        "pillars",
        "decor",
        "vault_tiles",
        "explored",
        "floor_cleared_announced",
        "death_announced",
        "boss_reward_claimed",
        "new_record_note",
    ):
        data.pop(field, None)
    for fighter in [data["player"], *data["enemies"]]:
        for field in (
            "key",
            "aiming",
            "alerted_turns",
            "is_boss",
            "is_elite",
            "elite_drop",
            "elite_affix",
            "stun_immunity",
            "armor_bonus",
            "weapon_bonus",
        ):
            fighter.pop(field, None)
    return data


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# -- versioned upgrades ----------------------------------------------------


def test_current_version_is_2_and_chain_covers_it():
    assert SAVE_VERSION == 2
    assert set(MIGRATIONS) == set(MIGRATION_STEPS) == {1}
    assert MIGRATION_STEPS[1].to_version == SAVE_VERSION


def test_v1_save_migrates_with_explicit_defaults():
    result = migrate_save_data(v1_data())
    assert result.migrated
    assert (result.from_version, result.to_version) == (1, 2)
    assert result.summary() == "Save migrated 1 -> 2."
    data = result.data
    assert data["version"] == 2
    assert data["migrated_from_version"] == 1
    assert data["daily"] is False
    assert data["difficulty"] == "normal"
    assert data["hero_class"] == "wanderer"
    assert data["floor_event"] is None
    assert data["traps"] == data["doors"] == data["shrines"] == []
    assert data["player"]["is_boss"] is False
    assert data["player"]["elite_affix"] == ""


def test_migration_never_mutates_the_callers_data():
    original = v1_data()
    snapshot = copy.deepcopy(original)
    migrate_save_data(original)
    assert original == snapshot


def test_migration_preserves_present_values():
    data = v1_data()
    data["daily"] = True
    data["difficulty"] = "hard"
    data["turn_count"] = 99
    result = migrate_save_data(data)
    assert result.data["daily"] is True
    assert result.data["difficulty"] == "hard"
    assert result.data["turn_count"] == 99


def test_current_save_is_a_no_op_migration():
    result = migrate_save_data(v2_data())
    assert not result.migrated
    assert result.steps == ()
    assert "already version 2" in result.summary()


def test_v1_save_loads_through_the_game():
    loaded = Game.from_save_data(v1_data(seed=7))
    assert loaded.seed == 7
    assert loaded.hero_class == "wanderer"
    assert loaded.save_migration_report.migrated
    # Re-saving writes the current version.
    assert loaded.to_save_data()["version"] == SAVE_VERSION


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data.update(version=0),
        lambda data: data.update(version=3),
        lambda data: data.update(version=999),
        lambda data: data.update(version=True),
        lambda data: data.update(version=1.0),
        lambda data: data.update(version="1"),
        lambda data: data.pop("version"),
        lambda data: data.update(format="other-game"),
    ],
)
def test_unsupported_versions_are_rejected(mutate):
    data = v2_data()
    mutate(data)
    with pytest.raises(SaveError):
        migrate_save_data(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_future_version_error_says_update_the_game():
    data = v2_data()
    data["version"] = SAVE_VERSION + 1
    with pytest.raises(SaveError, match="newer than this game"):
        migrate_save_data(data)


def test_migration_does_not_bless_corrupt_values():
    data = v1_data()
    data["daily"] = "yes"  # present but wrong type: loader must reject
    result = migrate_save_data(data)
    assert result.data["daily"] == "yes"
    with pytest.raises(SaveError, match="daily"):
        Game.from_save_data(data)


def test_non_save_data_is_rejected():
    for junk in (None, [], "save", 42):
        with pytest.raises(SaveError):
            migrate_save_data(junk)


# -- backup rotation -------------------------------------------------------


def test_save_rotates_three_backups(tmp_path):
    path = tmp_path / "savegame.json"
    game = Game(seed=42)
    for turn in range(5):
        game.turn_count = turn
        game.save_to_file(path)
    turns = [
        json.loads(candidate.read_text(encoding="utf-8"))["turn_count"]
        for candidate in (
            path,
            backup_path(path, 1),
            backup_path(path, 2),
            backup_path(path, 3),
        )
    ]
    assert turns == [4, 3, 2, 1]
    assert not backup_path(path, BACKUP_COUNT + 1).exists()


def test_first_save_creates_no_backup(tmp_path):
    path = tmp_path / "savegame.json"
    Game(seed=42).save_to_file(path)
    assert path.is_file()
    assert not backup_path(path, 1).exists()


def test_identical_save_does_not_rotate(tmp_path):
    path = tmp_path / "savegame.json"
    game = Game(seed=42)
    game.save_to_file(path)
    game.turn_count = 1
    game.save_to_file(path)
    first_backup = backup_path(path, 1).read_bytes()
    game.save_to_file(path)  # byte-identical: rotation must not shift
    assert backup_path(path, 1).read_bytes() == first_backup
    assert not backup_path(path, 2).exists()


def test_backup_already_holding_current_bytes_does_not_shift(tmp_path):
    path = write_json(tmp_path / "savegame.json", v2_data())
    rotate_save_backups(path)
    rotate_save_backups(path)  # same current bytes again
    assert backup_path(path, 1).is_file()
    assert not backup_path(path, 2).exists()


def test_corrupt_previous_save_is_quarantined_not_rotated(tmp_path):
    path = tmp_path / "savegame.json"
    game = Game(seed=42)
    game.save_to_file(path)
    game.turn_count = 1
    game.save_to_file(path)  # bak1 = turn 0, a good backup
    good_backup = backup_path(path, 1).read_bytes()
    path.write_text("{corrupt", encoding="utf-8")
    game.turn_count = 2
    game.save_to_file(path)
    # The corrupt file was quarantined; the good backup survived.
    assert corrupt_path(path).read_text(encoding="utf-8") == "{corrupt"
    assert backup_path(path, 1).read_bytes() == good_backup
    assert Game.load_from_file(path).turn_count == 2
    assert Game.load_from_file(backup_path(path, 1)).turn_count == 0


def test_rotation_failure_does_not_block_saving(tmp_path, monkeypatch):
    path = tmp_path / "savegame.json"
    game = Game(seed=42)
    game.save_to_file(path)

    def refuse(*args, **kwargs):
        raise OSError("disk says no")

    monkeypatch.setattr(
        "aetherfall.main.rotate_save_backups", refuse
    )
    game.turn_count = 3
    game.save_to_file(path)
    assert Game.load_from_file(path).turn_count == 3
    assert "disk says no" in game.last_save_backup_error


# -- recovery prompt data --------------------------------------------------


def saved_with_backups(tmp_path):
    path = tmp_path / "savegame.json"
    game = Game(seed=42)
    for turn in range(3):
        game.turn_count = turn
        game.save_to_file(path)
    return path


def test_prompt_for_healthy_save_recommends_current(tmp_path):
    path = saved_with_backups(tmp_path)
    prompt = Game.save_recovery_prompt(path)
    assert prompt.title == "Saved game found"
    assert prompt.recommended_option.action == "load_current"
    assert [c.status for c in prompt.candidates] == ["ok", "ok", "ok"]
    assert all(c.validated for c in prompt.candidates)
    assert prompt.candidates[0].turn_count == 2


def test_prompt_for_corrupt_save_recommends_newest_backup(tmp_path):
    path = saved_with_backups(tmp_path)
    path.write_text("{corrupt", encoding="utf-8")
    prompt = Game.save_recovery_prompt(path)
    assert prompt.title == "Saved game could not be loaded"
    assert prompt.has_recovery
    option = prompt.recommended_option
    assert option.action == "load_backup"
    assert option.path == backup_path(path, 1)
    assert "turn 1" in option.detail
    actions = [o.action for o in prompt.options]
    assert actions == ["load_backup", "load_backup", "start_new", "cancel"]
    # The recommended backup really loads.
    assert Game.load_from_file(option.path).turn_count == 1


def test_prompt_skips_semantically_corrupt_backups(tmp_path):
    path = saved_with_backups(tmp_path)
    path.write_text("{corrupt", encoding="utf-8")
    broken = v2_data()
    broken["grid"] = ["###", "#x#", "###"]  # valid JSON, impossible save
    write_json(backup_path(path, 1), broken)
    prompt = Game.save_recovery_prompt(path)
    statuses = {c.backup_index: c.status for c in prompt.candidates}
    assert statuses[1] == "corrupt"
    assert prompt.recommended_option.path == backup_path(path, 2)


def test_prompt_without_any_usable_save(tmp_path):
    path = tmp_path / "savegame.json"
    path.write_text("not json", encoding="utf-8")
    prompt = Game.save_recovery_prompt(path)
    assert not prompt.has_recovery
    assert prompt.recommended_option.action == "start_new"
    assert "No usable backup" in prompt.message


def test_prompt_for_missing_save_with_backup(tmp_path):
    path = saved_with_backups(tmp_path)
    path.unlink()
    prompt = Game.save_recovery_prompt(path)
    assert prompt.title == "No saved game found"
    assert prompt.candidates[0].status == "missing"
    assert prompt.recommended_option.action == "load_backup"


def test_prompt_inspection_never_writes(tmp_path):
    path = saved_with_backups(tmp_path)
    path.write_text("{corrupt", encoding="utf-8")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    Game.save_recovery_prompt(path)
    after = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert before == after


def test_failed_load_carries_prompt_data(tmp_path):
    path = saved_with_backups(tmp_path)
    path.write_text("{corrupt", encoding="utf-8")
    with pytest.raises(SaveError) as caught:
        Game.load_from_file(path)
    prompt = caught.value.recovery_prompt
    assert prompt is not None and prompt.has_recovery
    assert caught.value.recovery_candidates == prompt.candidates
    # The corrupt file is untouched and nothing was loaded implicitly.
    assert path.read_text(encoding="utf-8") == "{corrupt"


def test_v1_backup_is_offered_as_migratable(tmp_path):
    path = tmp_path / "savegame.json"
    path.write_text("{corrupt", encoding="utf-8")
    write_json(backup_path(path, 1), v1_data(seed=9))
    prompt = Game.save_recovery_prompt(path)
    backup = prompt.candidates[1]
    assert backup.status == "migratable"
    assert "will migrate" in backup.detail()
    assert Game.load_from_file(backup.path).seed == 9


def test_future_version_backup_is_unsupported_not_offered(tmp_path):
    path = tmp_path / "savegame.json"
    path.write_text("{corrupt", encoding="utf-8")
    future = v2_data()
    future["version"] = SAVE_VERSION + 1
    write_json(backup_path(path, 1), future)
    prompt = Game.save_recovery_prompt(path)
    assert prompt.candidates[1].status == "unsupported"
    assert not prompt.has_recovery


def test_unvalidated_inspection_is_honest(tmp_path):
    path = write_json(tmp_path / "savegame.json", v2_data())
    candidate = inspect_save_candidate(path)
    assert candidate.status == "ok"
    assert candidate.validated is False
    assert "not fully checked" in candidate.detail()
    prompt = build_save_recovery_prompt(path)
    assert prompt.recommended_option.action == "load_current"


def test_handle_key_load_failure_keeps_prompt_and_logs_backup(
    tmp_path, monkeypatch
):
    path = saved_with_backups(tmp_path)
    path.write_text("{corrupt", encoding="utf-8")
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(path))
    game = Game(seed=1)
    result = handle_key(pygame.K_F9, game)
    assert result is game  # nothing loaded implicitly
    assert game.pending_save_recovery_prompt is not None
    assert game.pending_save_recovery_prompt.has_recovery
    assert any(
        "Backup save available" in line for line in game.log
    )


# -- CLI -------------------------------------------------------------------


def test_check_save_cli_reports_and_exits_zero(tmp_path, capsys):
    path = saved_with_backups(tmp_path)
    path.write_text("{corrupt", encoding="utf-8")
    with pytest.raises(SystemExit) as caught:
        main(["--check-save", str(path)])
    assert caught.value.code == 0
    out = capsys.readouterr().out
    assert "Saved game could not be loaded" in out
    assert "Load backup 1" in out


def test_check_save_cli_exits_one_when_nothing_loads(tmp_path, capsys):
    path = tmp_path / "savegame.json"
    path.write_text("junk", encoding="utf-8")
    with pytest.raises(SystemExit) as caught:
        main(["--check-save", str(path)])
    assert caught.value.code == 1
    assert "No usable backup" in capsys.readouterr().out


def test_check_save_flag_parsing():
    assert parse_cli_args([]).check_save is None
    assert parse_cli_args(["--check-save"]).check_save == ""
    assert parse_cli_args(["--check-save", "x.json"]).check_save == "x.json"
