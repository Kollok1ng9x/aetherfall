"""Best-run records (#16): persistence, beating rules, corrupt fallback."""

import json

from aetherfall.core.records import (
    BestRecord,
    best_text,
    default_records_path,
    load_records,
    new_best_note,
    update_record,
)
from aetherfall.main import Game


def test_first_record_is_created_and_loaded(tmp_path):
    path = tmp_path / "nested" / "records.json"
    update = update_record(path, "hard", depth=4, kills=9, turns=37, seed=1234)
    assert update.is_new_best and update.saved and update.previous is None
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["format"] == "aetherfall-records"
    assert data["records"]["hard"] == {
        "depth": 4, "kills": 9, "turns": 37, "seed": 1234,
    }
    assert load_records(path) == {
        "hard": BestRecord(depth=4, kills=9, turns=37, seed=1234)
    }
    assert not path.with_suffix(".json.tmp").exists()


def test_only_deeper_or_same_depth_more_kills_beats_record(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=4, kills=9, turns=37, seed=1)
    before = path.read_text(encoding="utf-8")
    for depth, kills in [(3, 99), (4, 9), (4, 8)]:
        update = update_record(path, "normal", depth=depth, kills=kills)
        assert not update.is_new_best and not update.saved
        assert path.read_text(encoding="utf-8") == before  # untouched
    # Same depth, more kills beats it; turns/seed never break a tie.
    update = update_record(path, "normal", depth=4, kills=10, turns=1, seed=2)
    assert update.is_new_best
    assert update.previous == BestRecord(depth=4, kills=9, turns=37, seed=1)
    assert load_records(path)["normal"].kills == 10
    # Deeper beats it even with fewer kills.
    update = update_record(path, "normal", depth=5, kills=0)
    assert update.is_new_best
    assert load_records(path)["normal"].depth == 5


def test_records_are_per_difficulty(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "story", depth=8, kills=20)
    update = update_record(path, "hard", depth=2, kills=1)
    assert update.is_new_best  # Hard has no record yet
    records = load_records(path)
    assert records["story"].depth == 8
    assert records["hard"].depth == 2
    assert "normal" not in records
    assert best_text(records, "story") == "best: depth 8, 20 kills"
    assert best_text(records, "normal") == "no best yet"


def test_missing_and_corrupt_records_never_crash(tmp_path):
    assert load_records(tmp_path / "missing.json") == {}
    path = tmp_path / "records.json"
    for text in ["{not json", "[]", '"text"', '{"records": []}', ""]:
        path.write_text(text, encoding="utf-8")
        assert load_records(path) == {}
    # A corrupt file is replaced by the next beaten record.
    update = update_record(path, "normal", depth=2, kills=3)
    assert update.is_new_best and update.saved
    assert load_records(path)["normal"].depth == 2


def test_invalid_entries_are_skipped_valid_ones_kept(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(json.dumps({
        "format": "aetherfall-records",
        "version": 1,
        "records": {
            "story": {"depth": 3, "kills": 5},
            "normal": {"depth": 0, "kills": 5},
            "hard": {"depth": "deep", "kills": 5},
            "nightmare": {"depth": 9, "kills": 9},
        },
    }), encoding="utf-8")
    assert load_records(path) == {"story": BestRecord(depth=3, kills=5)}
    # Beating another difficulty preserves the valid entry.
    update_record(path, "hard", depth=2, kills=1)
    records = load_records(path)
    assert records["story"].depth == 3
    assert records["hard"].depth == 2
    assert "normal" not in records


def test_bare_mapping_records_are_accepted(tmp_path):
    path = tmp_path / "records.json"
    path.write_text('{"hard": {"depth": 4, "kills": 9}}', encoding="utf-8")
    assert load_records(path)["hard"] == BestRecord(depth=4, kills=9)


def test_unwritable_records_still_report_new_best(tmp_path):
    update = update_record(tmp_path, "normal", depth=2, kills=3)
    assert update.is_new_best
    assert not update.saved


def test_default_records_path_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFALL_RECORDS", str(tmp_path / "r.json"))
    assert default_records_path() == tmp_path / "r.json"
    monkeypatch.delenv("AETHERFALL_RECORDS")
    assert default_records_path().name == "records.json"
    assert default_records_path().parent.name == ".aetherfall"


def test_new_best_note_wording(tmp_path):
    path = tmp_path / "records.json"
    first = update_record(path, "hard", depth=4, kills=9)
    assert new_best_note(first, "Hard") == "New best depth on Hard!"
    kills = update_record(path, "hard", depth=4, kills=12)
    assert new_best_note(kills, "Hard") == "New best kills at depth 4 on Hard!"
    beaten = update_record(path, "hard", depth=2, kills=1)
    assert new_best_note(beaten, "Hard") == ""


def die(game):
    game.player.hp = 0
    game._announce_death()
    # The run summary is second-to-last; the copy-friendly share
    # line is the last log line (see test_run_summary.py).
    return game.log[-2]


def test_death_updates_record_and_summary_notes_it(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=1234, difficulty="hard", records_path=path)
    game.level, game.enemies_defeated, game.turn_count = 4, 9, 37
    summary = die(game)
    assert "New best depth on Hard!" in summary
    assert game.share_summary_line() in game.hud_lines()[2]
    assert game.log[-1] == game.share_summary_line()
    assert load_records(path)["hard"] == BestRecord(
        depth=4, kills=9, turns=37, seed=1234
    )
    assert game.records["hard"].depth == 4
    # The run-start menu shows the record for the next run.
    fresh = Game(seed=7, choosing_difficulty=True, records_path=path)
    assert any(
        "Hard" in line and "best: depth 4, 9 kills" in line
        for line in fresh.difficulty_menu_lines()
    )


def test_death_without_beating_record_notes_nothing(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "hard", depth=6, kills=20)
    before = path.read_text(encoding="utf-8")
    game = Game(seed=5, difficulty="hard", records_path=path)
    game.level, game.enemies_defeated = 4, 9
    summary = die(game)
    assert "New best" not in summary
    # The best-run records are untouched; only the additive
    # achievements section records the finished run.
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["records"] == json.loads(before)["records"]
    assert data["achievements"]["stats"]["runs_finished"] == 1
    # Best records are untouched; only wave-2 achievement
    # progress (first finished run as this class) is added.
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["records"] == json.loads(before)["records"]
    assert after["achievements_wave2"]["classes_finished_keys"]


def test_death_with_corrupt_records_file_recovers(tmp_path):
    path = tmp_path / "records.json"
    path.write_text("{corrupt", encoding="utf-8")
    game = Game(seed=5, difficulty="normal", records_path=path)
    game.level, game.enemies_defeated = 3, 4
    assert "New best depth on Normal!" in die(game)
    assert load_records(path)["normal"].depth == 3
