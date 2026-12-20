"""Local best-run records, one per difficulty.

Records live in ``~/.aetherfall/records.json`` (or the file named by
``$AETHERFALL_RECORDS``) as plain, inspectable JSON::

    {
      "format": "aetherfall-records",
      "version": 1,
      "records": {
        "hard": {"depth": 4, "kills": 9, "turns": 37, "seed": 1234}
      }
    }

A run beats the stored record for its difficulty by reaching a deeper
level, or the same depth with more kills; turns and seed are kept for
display and reproduction but never break a tie. Loading never raises:
a missing, corrupt, or hand-edited file yields whatever valid entries
it contains (possibly none), so a bad records file can never crash
the game or block a run. Writes are atomic (temp file, then replace)
and happen only when a record is actually beaten.

An additive ``class_records`` mapping beside ``records`` keeps the
best run per difficulty *and* hero class; older files load with
none, and a legacy overall best counts as the Wanderer class best
(the pre-class hero is exactly the Wanderer profile).

Beside it, ``~/.aetherfall/history.json`` (or ``$AETHERFALL_HISTORY``)
keeps a short past-runs history: every finished run (difficulty,
depth, kills, turns, seed, date, outcome), newest first, capped at
``HISTORY_LIMIT`` entries. It follows the same rules — loading never
raises, invalid entries are skipped, writes are atomic — and it is
independent of the best-run records, which it never changes.
"""

from __future__ import annotations

import datetime
import json
import os
from dataclasses import dataclass
from pathlib import Path

from aetherfall.core.difficulty import DIFFICULTIES
from aetherfall.core.hero_classes import DEFAULT_HERO_CLASS, HERO_CLASSES

RECORDS_FORMAT = "aetherfall-records"
RECORDS_VERSION = 1

HISTORY_FORMAT = "aetherfall-history"
HISTORY_VERSION = 1
HISTORY_LIMIT = 20
# Outcomes a finished run can have. Only "fallen" happens today;
# the others are accepted so a future victory/abandon flow (or a
# hand-edited file) needs no format change.
HISTORY_OUTCOMES = ("fallen", "victory", "abandoned")


@dataclass(frozen=True)
class BestRecord:
    """The best finished run on one difficulty."""

    depth: int
    kills: int
    turns: int = 0
    seed: int | None = None

    def beats(self, other: BestRecord | None) -> bool:
        """True if this run replaces ``other`` (deeper, then more kills)."""
        if other is None:
            return True
        return (self.depth, self.kills) > (other.depth, other.kills)

    def describe(self) -> str:
        enemy_word = "kill" if self.kills == 1 else "kills"
        return f"depth {self.depth}, {self.kills} {enemy_word}"


@dataclass(frozen=True)
class RecordUpdate:
    """Outcome of offering a finished run to the records file."""

    is_new_best: bool
    previous: BestRecord | None
    current: BestRecord
    # False when the run was a new best but the file could not be
    # written (read-only home, full disk); the game carries on either
    # way and the death summary still notes the achievement.
    saved: bool
    # Per-class best for the same run (only when a class was given).
    is_new_class_best: bool = False
    previous_class: BestRecord | None = None


def default_records_path() -> Path:
    """Where best-run records live, overridable for tests/portable runs."""
    override = os.environ.get("AETHERFALL_RECORDS")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "records.json"


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _record_from_data(data: object) -> BestRecord | None:
    if not isinstance(data, dict):
        return None
    depth = data.get("depth")
    kills = data.get("kills")
    turns = data.get("turns", 0)
    seed = data.get("seed")
    if not (_is_int(depth) and depth >= 1):  # type: ignore[operator]
        return None
    if not (_is_int(kills) and kills >= 0):  # type: ignore[operator]
        return None
    if not (_is_int(turns) and turns >= 0):  # type: ignore[operator]
        return None
    if seed is not None and not _is_int(seed):
        return None
    return BestRecord(depth=depth, kills=kills, turns=turns, seed=seed)  # type: ignore[arg-type]


def _load_records_data(
    path: Path | None = None,
) -> tuple[dict[str, BestRecord], dict[str, dict[str, BestRecord]]]:
    """(overall, per-class) bests; missing/corrupt data yields empties."""
    target = path if path is not None else default_records_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, {}
    if not isinstance(data, dict):
        return {}, {}
    entries = data.get("records", data)
    records: dict[str, BestRecord] = {}
    if isinstance(entries, dict):
        for key, entry in entries.items():
            if key not in DIFFICULTIES:
                continue
            record = _record_from_data(entry)
            if record is not None:
                records[key] = record
    class_records: dict[str, dict[str, BestRecord]] = {}
    class_entries = data.get("class_records")
    if isinstance(class_entries, dict):
        for difficulty, per_class in class_entries.items():
            if difficulty not in DIFFICULTIES or not isinstance(
                per_class, dict
            ):
                continue
            valid: dict[str, BestRecord] = {}
            for hero_class, entry in per_class.items():
                if hero_class not in HERO_CLASSES:
                    continue
                record = _record_from_data(entry)
                if record is not None:
                    valid[hero_class] = record
            if valid:
                class_records[difficulty] = valid
    return records, class_records


def load_records(path: Path | None = None) -> dict[str, BestRecord]:
    """Best record per difficulty; missing/corrupt data yields ``{}``.

    Individually invalid entries are skipped so one hand-edited
    difficulty cannot wipe the others. A bare ``{difficulty: record}``
    mapping (no format wrapper) is also accepted.
    """
    return _load_records_data(path)[0]


def load_class_records(
    path: Path | None = None,
) -> dict[str, dict[str, BestRecord]]:
    """Best record per difficulty and hero class (additive field).

    Older records files have no ``class_records`` and yield ``{}``;
    invalid difficulty/class/record entries are skipped like the
    overall records. Never raises.
    """
    return _load_records_data(path)[1]


def class_best(
    records: dict[str, BestRecord],
    class_records: dict[str, dict[str, BestRecord]],
    difficulty: str,
    hero_class: str,
) -> BestRecord | None:
    """Stored class best, with the legacy Wanderer fallback.

    Runs before hero classes existed were played by exactly the
    Wanderer profile, so a legacy overall best with no class entry
    is that class's best too.
    """
    record = class_records.get(difficulty, {}).get(hero_class)
    if record is None and hero_class == DEFAULT_HERO_CLASS:
        return records.get(difficulty)
    return record


def _record_to_data(record: BestRecord) -> dict:
    return {
        "depth": record.depth,
        "kills": record.kills,
        "turns": record.turns,
        "seed": record.seed,
    }


def records_to_data(
    records: dict[str, BestRecord],
    class_records: dict[str, dict[str, BestRecord]] | None = None,
) -> dict:
    data: dict = {
        "format": RECORDS_FORMAT,
        "version": RECORDS_VERSION,
        "records": {
            key: _record_to_data(record)
            for key, record in sorted(records.items())
        },
    }
    # Additive: omitted entirely when empty, so a file written
    # without class records is byte-identical to the old format.
    if class_records:
        data["class_records"] = {
            difficulty: {
                hero_class: _record_to_data(record)
                for hero_class, record in sorted(per_class.items())
            }
            for difficulty, per_class in sorted(class_records.items())
            if per_class
        }
    return data


def update_record(
    path: Path,
    difficulty: str,
    *,
    depth: int,
    kills: int,
    turns: int = 0,
    seed: int | None = None,
    hero_class: str | None = None,
) -> RecordUpdate:
    """Offer a finished run; persist it only if it beats a record.

    The overall per-difficulty best always competes; when
    ``hero_class`` names a valid class, the per-class best for that
    difficulty competes too, and the file is written when either
    is beaten (a class best can improve without beating the
    overall best). Never raises for a corrupt existing file or an
    unwritable target: the result reports what was beaten and
    whether it was saved, and the caller decides what to tell
    the player.
    """
    current = BestRecord(depth=depth, kills=kills, turns=turns, seed=seed)
    records, class_records = _load_records_data(path)
    previous = records.get(difficulty)
    valid_class = hero_class if hero_class in HERO_CLASSES else None
    previous_class = (
        class_best(records, class_records, difficulty, valid_class)
        if valid_class is not None
        else None
    )
    if difficulty not in DIFFICULTIES:
        return RecordUpdate(
            is_new_best=False, previous=previous, current=current, saved=False
        )
    is_new_best = current.beats(previous)
    is_new_class_best = valid_class is not None and current.beats(
        previous_class
    )
    if not is_new_best and not is_new_class_best:
        return RecordUpdate(
            is_new_best=False,
            previous=previous,
            current=current,
            saved=False,
            is_new_class_best=False,
            previous_class=previous_class,
        )
    if is_new_best:
        records[difficulty] = current
    if is_new_class_best and valid_class is not None:
        class_records.setdefault(difficulty, {})[valid_class] = current
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(records_to_data(records, class_records), indent=2)
            + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError:
        return RecordUpdate(
            is_new_best=is_new_best,
            previous=previous,
            current=current,
            saved=False,
            is_new_class_best=is_new_class_best,
            previous_class=previous_class,
        )
    return RecordUpdate(
        is_new_best=is_new_best,
        previous=previous,
        current=current,
        saved=True,
        is_new_class_best=is_new_class_best,
        previous_class=previous_class,
    )


def run_summary_line(
    version: str,
    difficulty_label: str,
    *,
    seed: int,
    depth: int,
    kills: int,
    turns: int,
    outcome: str = "fallen",
    hero_class_label: str | None = None,
) -> str:
    """Copy-friendly one-line run summary for sharing a finished run.

    ``Aetherfall 0.13.0 | Hard | seed 1234 | depth 4 | 9 kills |
    37 turns | fallen`` — every field the past-runs history keeps
    (difficulty, seed, depth, kills, turns, outcome) plus the game
    version, in one line a player can paste anywhere. Pure data, so
    the death screen, HUD, and tests all show the identical line.
    """
    kill_word = "kill" if kills == 1 else "kills"
    turn_word = "turn" if turns == 1 else "turns"
    class_text = f" {hero_class_label}" if hero_class_label else ""
    return (
        f"Aetherfall {version} | {difficulty_label}{class_text} | "
        f"seed {seed} | "
        f"depth {depth} | {kills} {kill_word} | {turns} {turn_word} | "
        f"{outcome}"
    )


def new_best_note(
    update: RecordUpdate,
    difficulty_label: str,
    hero_class_label: str | None = None,
) -> str:
    """Death-summary note for a new best, or ``""`` when not beaten.

    An overall best is named first; a class-only best (the run did
    not beat the overall record for its difficulty) names the
    class instead, so the achievement is never silent.
    """
    if update.is_new_best:
        previous = update.previous
        if previous is not None and update.current.depth == previous.depth:
            return (
                f"New best kills at depth {update.current.depth} "
                f"on {difficulty_label}!"
            )
        return f"New best depth on {difficulty_label}!"
    if update.is_new_class_best and hero_class_label:
        previous = update.previous_class
        if previous is not None and update.current.depth == previous.depth:
            return (
                f"New {hero_class_label} best kills at depth "
                f"{update.current.depth} on {difficulty_label}!"
            )
        return (
            f"New {hero_class_label} best depth on {difficulty_label}!"
        )
    return ""


def best_text(records: dict[str, BestRecord], difficulty: str) -> str:
    """Menu text for one difficulty's record (readable when absent)."""
    record = records.get(difficulty)
    if record is None:
        return "no best yet"
    return f"best: {record.describe()}"


def class_best_text(
    records: dict[str, BestRecord],
    class_records: dict[str, dict[str, BestRecord]],
    difficulty: str,
    hero_class: str,
) -> str:
    """Menu/records text for one class best (readable when absent)."""
    record = class_best(records, class_records, difficulty, hero_class)
    if record is None:
        return "no best yet"
    return f"best: {record.describe()}"

# -- past-runs history ------------------------------------------------------


@dataclass(frozen=True)
class PastRun:
    """One finished run in the past-runs history."""

    difficulty: str
    depth: int
    kills: int
    turns: int = 0
    seed: int | None = None
    date: str = ""
    outcome: str = "fallen"
    # Additive: history written before hero classes loads as the
    # Wanderer those runs were played by.
    hero_class: str = DEFAULT_HERO_CLASS

    def describe(
        self, difficulty_label: str, hero_class_label: str | None = None
    ) -> str:
        """One-line history entry for the records overlay."""
        enemy_word = "kill" if self.kills == 1 else "kills"
        seed_text = "seed ?" if self.seed is None else f"seed {self.seed}"
        date_text = f"{self.date} " if self.date else ""
        class_text = f" {hero_class_label}" if hero_class_label else ""
        return (
            f"{date_text}{difficulty_label}{class_text}: "
            f"depth {self.depth}, "
            f"{self.kills} {enemy_word}, {self.turns} turns, "
            f"{seed_text}, {self.outcome}"
        )


def default_history_path() -> Path:
    """Where the past-runs history lives, beside the best records."""
    override = os.environ.get("AETHERFALL_HISTORY")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "history.json"


def _past_run_from_data(data: object) -> PastRun | None:
    if not isinstance(data, dict):
        return None
    difficulty = data.get("difficulty")
    depth = data.get("depth")
    kills = data.get("kills")
    turns = data.get("turns", 0)
    seed = data.get("seed")
    date = data.get("date", "")
    outcome = data.get("outcome", "fallen")
    hero_class = data.get("hero_class", DEFAULT_HERO_CLASS)
    if hero_class not in HERO_CLASSES:
        return None
    if difficulty not in DIFFICULTIES:
        return None
    if not (_is_int(depth) and depth >= 1):  # type: ignore[operator]
        return None
    if not (_is_int(kills) and kills >= 0):  # type: ignore[operator]
        return None
    if not (_is_int(turns) and turns >= 0):  # type: ignore[operator]
        return None
    if seed is not None and not _is_int(seed):
        return None
    if not isinstance(date, str):
        return None
    if date:
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            return None
    if outcome not in HISTORY_OUTCOMES:
        return None
    return PastRun(
        difficulty=difficulty,  # type: ignore[arg-type]
        depth=depth,  # type: ignore[arg-type]
        kills=kills,  # type: ignore[arg-type]
        turns=turns,  # type: ignore[arg-type]
        seed=seed,
        date=date,
        outcome=outcome,  # type: ignore[arg-type]
        hero_class=hero_class,  # type: ignore[arg-type]
    )


def load_history(path: Path | None = None) -> list[PastRun]:
    """Past runs, newest first; missing/corrupt data yields ``[]``.

    Individually invalid entries are skipped so one hand-edited run
    cannot wipe the rest, and the result is capped at
    ``HISTORY_LIMIT`` even if the file holds more. A bare list of
    runs (no format wrapper) is also accepted. Never raises.
    """
    target = path if path is not None else default_history_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = data.get("runs") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return []
    runs = [
        run
        for run in (_past_run_from_data(entry) for entry in entries)
        if run is not None
    ]
    return runs[:HISTORY_LIMIT]


def history_to_data(runs: list[PastRun]) -> dict:
    return {
        "format": HISTORY_FORMAT,
        "version": HISTORY_VERSION,
        "runs": [
            {
                "difficulty": run.difficulty,
                "depth": run.depth,
                "kills": run.kills,
                "turns": run.turns,
                "seed": run.seed,
                "date": run.date,
                "outcome": run.outcome,
                "hero_class": run.hero_class,
            }
            for run in runs[:HISTORY_LIMIT]
        ],
    }


def append_history(
    path: Path,
    difficulty: str,
    *,
    depth: int,
    kills: int,
    turns: int = 0,
    seed: int | None = None,
    date: str | None = None,
    outcome: str = "fallen",
    hero_class: str = DEFAULT_HERO_CLASS,
) -> tuple[list[PastRun], bool]:
    """Prepend one finished run, capped, written atomically.

    Returns the new history (newest first) and whether it was saved.
    Never raises: a corrupt existing file is replaced by just this
    run, and an unwritable target still returns the in-memory
    history so the records overlay can show the run this session.
    An unknown difficulty/outcome records nothing.
    """
    existing = load_history(path)
    if (
        difficulty not in DIFFICULTIES
        or outcome not in HISTORY_OUTCOMES
        or hero_class not in HERO_CLASSES
    ):
        return existing, False
    run = PastRun(
        difficulty=difficulty,
        depth=depth,
        kills=kills,
        turns=turns,
        seed=seed,
        date=date if date is not None else datetime.date.today().isoformat(),
        outcome=outcome,
        hero_class=hero_class,
    )
    runs = [run, *existing][:HISTORY_LIMIT]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(history_to_data(runs), indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError:
        return runs, False
    return runs, True
