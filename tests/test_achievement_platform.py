"""Platform-ready achievement ids, progress, timestamps, export."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta, timezone

import pytest

from aetherfall.core.achievement_platform import (
    CATALOG,
    CATALOG_BY_ID,
    CATALOG_BY_PLATFORM_ID,
    EXPORT_FORMAT,
    EXPORT_VERSION,
    STAT_PLATFORM_IDS,
    AchievementPlatformState,
    export_document,
    export_json,
    load_achievement_state,
    merge_states,
    normalize_timestamp,
    save_achievement_timestamps,
    steam_manifest,
    write_export,
)
from aetherfall.main import main, parse_cli_args

WHEN = "2026-12-19T20:12:46Z"


def _state(**kwargs) -> AchievementPlatformState:
    return AchievementPlatformState(**kwargs)


# -- catalog invariants ---------------------------------------------------


def test_catalog_ids_and_platform_ids_are_unique_and_well_formed():
    assert len({item.id for item in CATALOG}) == len(CATALOG)
    assert len({item.platform_id for item in CATALOG}) == len(CATALOG)
    for item in CATALOG:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", item.id)
        # Frozen store API names: ACH_ prefix, upper snake case.
        assert re.fullmatch(r"ACH_[A-Z0-9_]+", item.platform_id)
        assert item.platform_id == "ACH_" + item.id.upper()
        assert item.name and item.description
        assert item.threshold >= 1
        assert item.stat in STAT_PLATFORM_IDS
    assert set(CATALOG_BY_ID) == {item.id for item in CATALOG}
    assert set(CATALOG_BY_PLATFORM_ID) == {
        item.platform_id for item in CATALOG
    }


def test_catalog_matches_the_in_game_achievement_set():
    # Same ids/stats/thresholds the game tracks, in the same order,
    # so the platform layer can never drift from the unlock rules.
    assert [(item.id, item.stat, item.threshold) for item in CATALOG] == [
        ("first_blood", "total_kills", 1),
        ("first_descent", "descents", 1),
        ("depth_5", "best_depth", 5),
        ("depth_10", "best_depth", 10),
        ("depth_15", "best_depth", 15),
        ("elite_slayer", "elite_kills", 1),
        ("elite_hunter", "elite_kills", 10),
        ("boss_slayer", "boss_kills", 1),
        ("boss_slayer_3", "boss_kills", 3),
        ("century", "total_kills", 100),
        ("rampage", "best_run_kills", 25),
        ("daily_finisher", "daily_runs_finished", 1),
        ("no_potion_floor", "no_potion_floors", 1),
        ("floor_cleared", "floors_cleared", 1),
        ("hard_depth_5", "best_hard_depth", 5),
        ("veteran", "runs_finished", 10),
    ]


def test_stat_platform_ids_are_unique_and_well_formed():
    assert len(set(STAT_PLATFORM_IDS.values())) == len(STAT_PLATFORM_IDS)
    for stat, platform_id in STAT_PLATFORM_IDS.items():
        assert platform_id == "STAT_" + stat.upper()


def test_progress_math_caps_at_threshold():
    century = CATALOG_BY_ID["century"]
    assert century.is_progress
    assert not CATALOG_BY_ID["first_blood"].is_progress
    assert century.progress_current({"total_kills": 37}) == 37
    assert century.progress_percent({"total_kills": 37}) == 37
    assert century.progress_current({"total_kills": 250}) == 100
    assert century.progress_percent({"total_kills": 250}) == 100
    assert century.progress_current({}) == 0
    assert century.is_earned({"total_kills": 100})
    assert not century.is_earned({"total_kills": 99})


# -- timestamps -----------------------------------------------------------


def test_normalize_timestamp_canonicalizes_to_utc_z():
    assert normalize_timestamp(WHEN) == WHEN
    assert normalize_timestamp("2026-12-19T15:12:46-05:00") == WHEN
    assert normalize_timestamp("2026-12-19 20:12:46") == WHEN  # naive = UTC
    moment = datetime(2026, 12, 19, 20, 12, 46, 999999, tzinfo=UTC)
    assert normalize_timestamp(moment) == WHEN
    eastern = timezone(timedelta(hours=-5))
    assert (
        normalize_timestamp(datetime(2026, 12, 19, 15, 12, 46, tzinfo=eastern))
        == WHEN
    )


def test_normalize_timestamp_rejects_garbage():
    for bad in (None, 123, 4.5, "", "yesterday", "2026-13-40T99:99:99Z", []):
        assert normalize_timestamp(bad) is None


def test_record_unlocks_stamps_and_keeps_earliest():
    state = _state()
    newly = state.record_unlocks(["first_blood", "nope", "first_descent"], WHEN)
    assert newly == ["first_blood", "first_descent"]
    assert state.unlocked_at == {"first_blood": WHEN, "first_descent": WHEN}
    # Re-recording never re-fires and never moves a stamp later...
    assert state.record_unlocks(["first_blood"], "2027-01-01T00:00:00Z") == []
    assert state.unlocked_at["first_blood"] == WHEN
    # ...but an earlier known time (e.g. from another device) wins.
    state.record_unlocks(["first_blood"], "2026-12-01T00:00:00Z")
    assert state.unlocked_at["first_blood"] == "2026-12-01T00:00:00Z"


def test_record_unlocks_with_bad_time_records_without_stamp():
    state = _state()
    assert state.record_unlocks(["first_blood"], "not a time") == ["first_blood"]
    assert state.unlocked == ["first_blood"]
    assert state.unlocked_at == {}


# -- loading --------------------------------------------------------------


def test_from_data_reads_records_file_section():
    state = AchievementPlatformState.from_data(
        {
            "format": "aetherfall-records",
            "version": 1,
            "records": {"hard": {"depth": 4}},
            "achievements": {
                "unlocked": ["first_blood", "first_blood", "future_thing", 7],
                "unlocked_at": {
                    "first_blood": "2026-12-19T15:12:46-05:00",
                    "depth_5": WHEN,  # orphan stamp: dropped
                    "future_thing": WHEN,
                },
                "stats": {
                    "total_kills": 37,
                    "best_depth": 4,
                    "descents": -2,  # invalid: skipped
                    "runs_finished": True,  # bool is not a counter
                    "custom_counter": 3,
                },
            },
        }
    )
    assert state.unlocked == ["first_blood"]
    assert state.unlocked_at == {"first_blood": WHEN}
    assert state.stats == {
        "total_kills": 37,
        "best_depth": 4,
        "custom_counter": 3,
    }
    assert state.ignored_ids == ("future_thing",)


def test_from_data_legacy_section_without_timestamps():
    state = AchievementPlatformState.from_data(
        {"unlocked": ["first_blood"], "stats": {"total_kills": 1}}
    )
    assert state.unlocked == ["first_blood"]
    assert state.unlocked_at == {}


def test_from_data_never_raises_on_junk():
    for junk in (None, 42, "x", [], {"achievements": "x"},
                 {"achievements": {"unlocked": "first_blood",
                                   "unlocked_at": [1], "stats": [2]}}):
        state = AchievementPlatformState.from_data(junk)
        assert state.unlocked == []
        assert state.stats == {}


def test_load_achievement_state_missing_and_corrupt(tmp_path):
    assert load_achievement_state(None).unlocked == []
    assert load_achievement_state(tmp_path / "absent.json").unlocked == []
    corrupt = tmp_path / "records.json"
    corrupt.write_bytes(b"\xff\xfe not json")
    assert load_achievement_state(corrupt).unlocked == []
    nested = tmp_path / "nested.json"
    nested.write_text("[" * 5000 + "]" * 5000, encoding="utf-8")
    assert load_achievement_state(nested).unlocked == []


# -- unlock sources / merge -----------------------------------------------


def test_earned_by_stats_counts_as_unlocked_but_unrecorded():
    state = _state(stats={"total_kills": 100, "best_depth": 5})
    assert state.unlock_source(CATALOG_BY_ID["century"]) == "stats"
    assert state.unlock_source(CATALOG_BY_ID["first_blood"]) == "stats"
    assert state.unlock_source(CATALOG_BY_ID["depth_5"]) == "stats"
    assert state.unlock_source(CATALOG_BY_ID["depth_10"]) is None
    assert state.unlocked_count == 3
    state.record_unlocks(["century"], WHEN)
    assert state.unlock_source(CATALOG_BY_ID["century"]) == "recorded"


def test_merge_states_unions_earliest_stamp_and_max_counters():
    first = _state(
        unlocked=["first_blood"],
        unlocked_at={"first_blood": WHEN},
        stats={"total_kills": 37, "best_depth": 4},
    )
    second = _state(
        unlocked=["first_descent", "first_blood"],
        unlocked_at={
            "first_blood": "2026-12-01T00:00:00Z",
            "first_descent": WHEN,
        },
        stats={"total_kills": 12, "best_depth": 9},
        ignored_ids=("future_thing",),
    )
    merged = merge_states(first, second)
    assert merged.unlocked == ["first_blood", "first_descent"]
    assert merged.unlocked_at == {
        "first_blood": "2026-12-01T00:00:00Z",
        "first_descent": WHEN,
    }
    assert merged.stats == {"total_kills": 37, "best_depth": 9}
    assert merged.ignored_ids == ("future_thing",)
    # Inputs are not mutated.
    assert first.unlocked == ["first_blood"]
    assert second.stats["best_depth"] == 9


# -- export ---------------------------------------------------------------


def _sample_state() -> AchievementPlatformState:
    return _state(
        unlocked=["first_blood", "first_descent"],
        unlocked_at={"first_blood": WHEN},
        stats={"total_kills": 37, "descents": 2, "best_depth": 4},
    )


def test_export_document_shape_and_values():
    document = export_document(
        _sample_state(), exported_at=WHEN, game_version="0.26.0"
    )
    assert document["format"] == EXPORT_FORMAT
    assert document["version"] == EXPORT_VERSION
    assert document["exported_at"] == WHEN
    assert document["game"] == {"name": "Aetherfall", "version": "0.26.0"}
    assert document["summary"] == {
        "total": 16,
        "unlocked": 2,
        "locked": 14,
        "percent_unlocked": 12,
    }
    assert document["counters"]["total_kills"] == {
        "value": 37,
        "platform_stat_id": "STAT_TOTAL_KILLS",
    }
    # Every known counter exports, zero-filled, in sorted order.
    assert list(document["counters"]) == sorted(document["counters"])
    assert document["counters"]["boss_kills"]["value"] == 0

    by_id = {entry["id"]: entry for entry in document["achievements"]}
    assert [entry["id"] for entry in document["achievements"]] == [
        item.id for item in CATALOG
    ]
    first_blood = by_id["first_blood"]
    assert first_blood["platform_id"] == "ACH_FIRST_BLOOD"
    assert first_blood["unlocked"] is True
    assert first_blood["unlock_source"] == "recorded"
    assert first_blood["unlocked_at"] == WHEN
    assert first_blood["unlocked_at_unix"] == int(
        datetime(2026, 12, 19, 20, 12, 46, tzinfo=UTC).timestamp()
    )
    # Recorded without a stamp: time stays honestly unknown.
    assert by_id["first_descent"]["unlocked_at"] is None
    assert by_id["first_descent"]["unlocked_at_unix"] is None
    century = by_id["century"]
    assert century["unlocked"] is False
    assert century["unlock_source"] is None
    assert century["progress"] == {
        "current": 37,
        "target": 100,
        "percent": 37,
        "is_progress": True,
    }
    assert century["platform_stat_id"] == "STAT_TOTAL_KILLS"


def test_export_is_deterministic_and_json_round_trips():
    state = _sample_state()
    text = export_json(state, exported_at=WHEN, game_version="0.26.0")
    assert text == export_json(state, exported_at=WHEN, game_version="0.26.0")
    assert text.endswith("\n")
    reimported = AchievementPlatformState.from_data(json.loads(text))
    assert reimported.unlocked == state.unlocked
    assert reimported.unlocked_at == state.unlocked_at
    for stat, value in state.stats.items():
        assert reimported.stats[stat] == value
    # Re-exporting the re-import is byte-identical.
    assert (
        export_json(reimported, exported_at=WHEN, game_version="0.26.0")
        == text
    )


def test_export_empty_state_is_all_locked():
    document = export_document(_state(), exported_at=WHEN)
    assert document["summary"]["unlocked"] == 0
    assert all(not entry["unlocked"] for entry in document["achievements"])
    assert document["game"]["version"] is None


def test_steam_manifest_covers_catalog_with_progress_bindings():
    manifest = steam_manifest()
    assert [entry["api_name"] for entry in manifest] == [
        item.platform_id for item in CATALOG
    ]
    by_name = {entry["api_name"]: entry for entry in manifest}
    assert by_name["ACH_FIRST_BLOOD"]["progress_stat_api_name"] is None
    assert by_name["ACH_FIRST_BLOOD"]["progress_max"] is None
    assert by_name["ACH_CENTURY"]["progress_stat_api_name"] == (
        "STAT_TOTAL_KILLS"
    )
    assert by_name["ACH_CENTURY"]["progress_max"] == 100
    assert all(entry["hidden"] is False for entry in manifest)
    assert all(entry["display_name"] and entry["description"]
               for entry in manifest)


def test_write_export_atomic_and_failure_is_false(tmp_path):
    target = tmp_path / "deep" / "achievements.json"
    assert write_export(target, _sample_state(), exported_at=WHEN)
    assert json.loads(target.read_text(encoding="utf-8"))["format"] == (
        EXPORT_FORMAT
    )
    assert not target.with_suffix(".json.tmp").exists()
    blocker = tmp_path / "blocker"
    blocker.write_text("file, not a directory", encoding="utf-8")
    assert not write_export(blocker / "x.json", _sample_state())


# -- timestamp persistence --------------------------------------------------


def test_save_achievement_timestamps_preserves_everything_else(tmp_path):
    path = tmp_path / "records.json"
    original = {
        "format": "aetherfall-records",
        "version": 1,
        "records": {"hard": {"depth": 4, "kills": 9}},
        "achievements": {
            "unlocked": ["first_blood"],
            "stats": {"total_kills": 37},
            "unlocked_at": {"first_blood": "2026-12-01T00:00:00Z"},
        },
    }
    path.write_text(json.dumps(original), encoding="utf-8")
    state = _state(
        unlocked=["first_blood", "first_descent"],
        unlocked_at={"first_blood": WHEN, "first_descent": WHEN},
    )
    assert save_achievement_timestamps(path, state)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["records"] == original["records"]
    # Stamped ids union into the recorded unlocks, order preserved.
    assert saved["achievements"]["unlocked"] == [
        "first_blood",
        "first_descent",
    ]
    assert saved["achievements"]["stats"] == {"total_kills": 37}
    # Earlier stamp already on disk wins; the new one is added.
    assert saved["achievements"]["unlocked_at"] == {
        "first_blood": "2026-12-01T00:00:00Z",
        "first_descent": WHEN,
    }
    assert load_achievement_state(path).unlocked_at["first_descent"] == WHEN


def test_save_achievement_timestamps_missing_or_corrupt_file(tmp_path):
    path = tmp_path / "sub" / "records.json"
    state = _state(unlocked=["first_blood"], unlocked_at={"first_blood": WHEN})
    assert save_achievement_timestamps(path, state)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["format"] == "aetherfall-records"
    assert saved["achievements"]["unlocked_at"] == {"first_blood": WHEN}

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_bytes(b"not json")
    assert save_achievement_timestamps(corrupt, state)
    assert load_achievement_state(corrupt).unlocked_at == {
        "first_blood": WHEN
    }


# -- CLI --------------------------------------------------------------------


def _write_records(tmp_path) -> object:
    path = tmp_path / "records.json"
    path.write_text(
        json.dumps(
            {
                "format": "aetherfall-records",
                "version": 1,
                "records": {},
                "achievements": {
                    "unlocked": ["first_blood"],
                    "unlocked_at": {"first_blood": WHEN},
                    "stats": {"total_kills": 37},
                },
            }
        ),
        encoding="utf-8",
    )
    return path


def test_cli_flag_parsing():
    assert parse_cli_args([]).export_achievements is None
    assert parse_cli_args(["--export-achievements"]).export_achievements == "-"
    assert (
        parse_cli_args(["--export-achievements", "out.json"])
        .export_achievements
        == "out.json"
    )


def test_cli_export_to_stdout(tmp_path, monkeypatch, capsys):
    records = _write_records(tmp_path)
    monkeypatch.setenv("AETHERFALL_RECORDS", str(records))
    main(["--export-achievements"])
    document = json.loads(capsys.readouterr().out)
    assert document["format"] == EXPORT_FORMAT
    assert document["summary"]["unlocked"] == 1
    assert document["game"]["version"]
    # Export is read-only: the records file is untouched.
    assert json.loads(records.read_text(encoding="utf-8"))["achievements"][
        "stats"
    ] == {"total_kills": 37}


def test_cli_export_to_file_and_missing_records(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFALL_RECORDS", str(tmp_path / "absent.json"))
    target = tmp_path / "export.json"
    main(["--export-achievements", str(target)])
    document = json.loads(target.read_text(encoding="utf-8"))
    assert document["summary"] == {
        "total": 16,
        "unlocked": 0,
        "locked": 16,
        "percent_unlocked": 0,
    }


def test_cli_export_unwritable_target_exits_with_message(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("AETHERFALL_RECORDS", str(tmp_path / "absent.json"))
    blocker = tmp_path / "blocker"
    blocker.write_text("file, not a directory", encoding="utf-8")
    with pytest.raises(SystemExit, match="could not write"):
        main(["--export-achievements", str(blocker / "x.json")])
