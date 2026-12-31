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
An additive ``"achievements"`` section may share the file (see
:mod:`aetherfall.core.achievements`); record writes preserve it
verbatim, and older files without it load exactly as before.
An additive ``ascension_records`` mapping likewise keeps the best run per
difficulty *and* ascension tier (see ``core/ascension.py``); a
legacy overall best counts as the tier-0 best.

Additive ``mode_records`` (best per difficulty *and* run mode,
ranked by score) and ``victories`` (won Expedition runs per
difficulty) sit beside those; older files load with none, and a
file written without them is byte-identical to the old format.

An additive ``daily_records`` mapping beside ``records`` keeps the
best daily-challenge run per calendar date (a victory outranks any
depth, then depth, then kills, plus the difficulty/class/modifier
it was set under), capped to the most recent
``DAILY_RECORDS_LIMIT`` dates. The ``victory`` flag is additive
too: older daily entries load as not won.

An additive ``weekly_records`` mapping beside ``daily_records``
keeps the best weekly-challenge run per ISO week (keyed
``YYYY-Www``, ranked exactly like the daily bests), capped to the
most recent ``WEEKLY_RECORDS_LIMIT`` weeks; older files load with
none.

An additive ``ironman_records`` mapping likewise keeps the best
ironman run per difficulty (see ``core/ironman.py``), ranked by
score like the mode bests; older files load with none.

An additive ``hall_of_fame`` list beside those remembers the most
recent ``HALL_OF_FAME_LIMIT`` *victorious* runs (hero class and
level, difficulty, depth, score, the relic carried at the end, the
date, and the mode marks — run mode, ascension tier, ironman, daily
modifier). Only runs that end in victory are offered (see
:func:`append_hall_of_fame`); deaths never enter the hall, record
writes preserve the section, and older files load with an empty
hall.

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
from typing import TypeGuard

from aetherfall.core.ascension import MAX_ASCENSION
from aetherfall.core.daily_challenges import (
    DAILY_MODIFIER_KEYS,
    modifier_for_key,
)
from aetherfall.core.difficulty import DIFFICULTIES
from aetherfall.core.hero_classes import DEFAULT_HERO_CLASS, HERO_CLASSES
from aetherfall.core.run_modes import DEFAULT_RUN_MODE, RUN_MODES
from aetherfall.core.weekly_challenges import (
    WEEKLY_MODIFIER_KEYS,
    week_from_key,
    weekly_modifier_for_key,
)

RECORDS_FORMAT = "aetherfall-records"
RECORDS_VERSION = 1

HISTORY_FORMAT = "aetherfall-history"
HISTORY_VERSION = 1
HISTORY_LIMIT = 20
# Daily bests kept, newest dates first when pruning.
DAILY_RECORDS_LIMIT = 60
# Victorious runs remembered in the Hall of Fame, newest first.
HALL_OF_FAME_LIMIT = 20
# Weekly bests kept, newest weeks first when pruning.
WEEKLY_RECORDS_LIMIT = 26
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
    # Additive run-mode fields: pre-mode records load with 0/False.
    score: int = 0
    victory: bool = False

    def beats(self, other: BestRecord | None) -> bool:
        """True if this run replaces ``other`` (deeper, then more kills)."""
        if other is None:
            return True
        return (self.depth, self.kills) > (other.depth, other.kills)

    def beats_by_score(self, other: BestRecord | None) -> bool:
        """Mode-best ranking: score first, then depth, then kills."""
        if other is None:
            return True
        return (self.score, self.depth, self.kills) > (
            other.score, other.depth, other.kills
        )

    def describe(self) -> str:
        enemy_word = "kill" if self.kills == 1 else "kills"
        text = f"depth {self.depth}, {self.kills} {enemy_word}"
        if self.score:
            text += f", {self.score} pts"
        if self.victory:
            text += ", won"
        return text


@dataclass(frozen=True)
class DailyRecord:
    """The best daily-challenge run for one calendar date."""

    date: str  # ISO YYYY-MM-DD, the daily seed's date
    modifier: str  # daily_challenges key
    difficulty: str
    hero_class: str
    depth: int
    kills: int
    turns: int = 0
    seed: int | None = None
    # Additive: daily entries written before victories were tracked
    # load as not won.
    victory: bool = False

    def beats(self, other: DailyRecord | None) -> bool:
        """True if this run replaces ``other``.

        A victory outranks any depth — winning the day is the
        headline result — then deeper, then more kills.
        """
        if other is None:
            return True
        return (self.victory, self.depth, self.kills) > (
            other.victory, other.depth, other.kills
        )

    def describe(self) -> str:
        enemy_word = "kill" if self.kills == 1 else "kills"
        text = f"depth {self.depth}, {self.kills} {enemy_word}"
        if self.victory:
            text += ", won"
        return text


@dataclass(frozen=True)
class HallOfFameEntry:
    """One victorious run remembered in the Hall of Fame.

    Only runs that end in victory are entered (see
    :func:`append_hall_of_fame`); a run that banks a win and later
    falls is a death, and deaths never enter the hall. The hero
    carries a single relic slot, so ``relics`` holds at most one
    name today — the names (not keys) are stored so the hall stays
    readable even if relic data is retuned later.
    """

    date: str  # ISO YYYY-MM-DD, the day the run was won
    hero_class: str
    hero_level: int
    difficulty: str
    depth: int
    kills: int
    turns: int = 0
    score: int = 0
    mode: str = DEFAULT_RUN_MODE
    relics: tuple[str, ...] = ()
    # Mode marks: the ascension tier (0 = none), the ironman flag,
    # and the daily modifier key ("" for non-daily runs).
    ascension: int = 0
    ironman: bool = False
    daily_modifier: str = ""

    def describe(
        self, difficulty_label: str, hero_class_label: str | None = None
    ) -> str:
        """One-line hall entry for the records overlay."""
        enemy_word = "kill" if self.kills == 1 else "kills"
        class_text = hero_class_label or self.hero_class
        text = (
            f"{self.date} {class_text} Lv {self.hero_level} "
            f"({difficulty_label}): depth {self.depth}, "
            f"{self.kills} {enemy_word}, {self.score} pts"
        )
        marks = ""
        if self.mode != DEFAULT_RUN_MODE:
            marks += f", {RUN_MODES[self.mode].label}"
        if self.ascension:
            marks += f", A{self.ascension}"
        if self.ironman:
            marks += ", Ironman"
        if self.daily_modifier:
            modifier = modifier_for_key(self.daily_modifier)
            if modifier is not None:
                marks += f", daily {modifier.label}"
        text += marks
        if self.relics:
            text += f" · {', '.join(self.relics)}"
        return text


@dataclass(frozen=True)
class WeeklyRecord:
    """The best weekly-challenge run for one ISO week."""

    week: str  # ISO YYYY-Www, the weekly seed's week
    modifier: str  # weekly_challenges key
    difficulty: str
    hero_class: str
    depth: int
    kills: int
    turns: int = 0
    seed: int | None = None
    # Additive, like the daily entries: written before victories
    # were tracked would load as not won.
    victory: bool = False

    def beats(self, other: WeeklyRecord | None) -> bool:
        """True if this run replaces ``other``.

        Ranked exactly like the daily bests: a victory outranks
        any depth — winning the week is the headline result —
        then deeper, then more kills.
        """
        if other is None:
            return True
        return (self.victory, self.depth, self.kills) > (
            other.victory, other.depth, other.kills
        )

    def describe(self) -> str:
        enemy_word = "kill" if self.kills == 1 else "kills"
        text = f"depth {self.depth}, {self.kills} {enemy_word}"
        if self.victory:
            text += ", won"
        return text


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
    # Per-ascension-tier best for the same run (only when a tier
    # above 0 was given; tier 0 is the overall best itself).
    is_new_ascension_best: bool = False
    previous_ascension: BestRecord | None = None
    # Per-mode best for the same run (only when a mode was given).
    is_new_mode_best: bool = False
    previous_mode: BestRecord | None = None
    victories: int = 0
    # Daily-challenge best for the run's date (only for daily
    # runs that named their date + modifier).
    is_new_daily_best: bool = False
    previous_daily: DailyRecord | None = None
    # Weekly-challenge best for the run's week (only for weekly
    # runs that named their week + modifier).
    is_new_weekly_best: bool = False
    previous_weekly: WeeklyRecord | None = None
    # Ironman best for the run's difficulty (only for ironman
    # runs; ranked by score like the mode bests).
    is_new_ironman_best: bool = False
    previous_ironman: BestRecord | None = None



def default_records_path() -> Path:
    """Where best-run records live, overridable for tests/portable runs."""
    override = os.environ.get("AETHERFALL_RECORDS")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "records.json"


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _record_from_data(data: object) -> BestRecord | None:
    if not isinstance(data, dict):
        return None
    depth = data.get("depth")
    kills = data.get("kills")
    turns = data.get("turns", 0)
    seed = data.get("seed")
    score = data.get("score", 0)
    victory = data.get("victory", False)
    if not (_is_int(score) and score >= 0):  # type: ignore[operator]
        return None
    if not isinstance(victory, bool):
        return None
    if not (_is_int(depth) and depth >= 1):
        return None
    if not (_is_int(kills) and kills >= 0):
        return None
    if not (_is_int(turns) and turns >= 0):  # type: ignore[operator]
        return None
    if seed is not None and not _is_int(seed):
        return None
    return BestRecord(  # type: ignore[arg-type]
        depth=depth, kills=kills, turns=turns, seed=seed,
        score=score, victory=victory,
    )


def _nested_records(
    data: dict, field: str, valid_keys: dict
) -> dict[str, dict[str, BestRecord]]:
    """Per-difficulty nested bests (class/mode), invalid skipped."""
    nested: dict[str, dict[str, BestRecord]] = {}
    entries = data.get(field)
    if isinstance(entries, dict):
        for difficulty, per_key in entries.items():
            if difficulty not in DIFFICULTIES or not isinstance(
                per_key, dict
            ):
                continue
            valid: dict[str, BestRecord] = {}
            for key, entry in per_key.items():
                if key not in valid_keys:
                    continue
                record = _record_from_data(entry)
                if record is not None:
                    valid[key] = record
            if valid:
                nested[difficulty] = valid
    return nested


def _daily_record_from_data(
    day: object, data: object
) -> DailyRecord | None:
    if not isinstance(day, str) or not isinstance(data, dict):
        return None
    try:
        datetime.date.fromisoformat(day)
    except ValueError:
        return None
    modifier = data.get("modifier")
    difficulty = data.get("difficulty")
    hero_class = data.get("hero_class", DEFAULT_HERO_CLASS)
    record = _record_from_data(data)
    if (
        modifier not in DAILY_MODIFIER_KEYS
        or difficulty not in DIFFICULTIES
        or hero_class not in HERO_CLASSES
        or record is None
    ):
        return None
    return DailyRecord(
        date=day,
        modifier=modifier,  # type: ignore[arg-type]
        difficulty=difficulty,  # type: ignore[arg-type]
        hero_class=hero_class,  # type: ignore[arg-type]
        depth=record.depth,
        kills=record.kills,
        turns=record.turns,
        seed=record.seed,
        victory=record.victory,
    )


def _hall_entry_from_data(data: object) -> HallOfFameEntry | None:
    if not isinstance(data, dict):
        return None
    date = data.get("date", "")
    if not isinstance(date, str):
        return None
    if date:
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            return None
    hero_class = data.get("hero_class", DEFAULT_HERO_CLASS)
    if not isinstance(hero_class, str) or hero_class not in HERO_CLASSES:
        return None
    difficulty = data.get("difficulty")
    if not isinstance(difficulty, str) or difficulty not in DIFFICULTIES:
        return None
    hero_level = data.get("hero_level", 1)
    if not (_is_int(hero_level) and 1 <= hero_level <= 999):
        return None
    depth = data.get("depth")
    kills = data.get("kills")
    turns = data.get("turns", 0)
    score = data.get("score", 0)
    if not (_is_int(depth) and depth >= 1):
        return None
    if not (_is_int(kills) and kills >= 0):
        return None
    if not (_is_int(turns) and turns >= 0):  # type: ignore[operator]
        return None
    if not (_is_int(score) and score >= 0):  # type: ignore[operator]
        return None
    mode = data.get("mode", DEFAULT_RUN_MODE)
    if mode not in RUN_MODES:
        return None
    relics = data.get("relics", [])
    if not isinstance(relics, list) or not all(
        isinstance(name, str) and 0 < len(name) <= 80 for name in relics
    ):
        return None
    ascension = data.get("ascension", 0)
    if not (_is_int(ascension) and 0 <= ascension <= MAX_ASCENSION):
        return None
    ironman = data.get("ironman", False)
    if not isinstance(ironman, bool):
        return None
    daily_modifier = data.get("daily_modifier", "")
    if daily_modifier != "" and daily_modifier not in DAILY_MODIFIER_KEYS:
        return None
    return HallOfFameEntry(
        date=date,
        hero_class=hero_class,  # type: ignore[arg-type]
        hero_level=hero_level,  # type: ignore[arg-type]
        difficulty=difficulty,
        depth=depth,
        kills=kills,
        turns=turns,  # type: ignore[arg-type]
        score=score,  # type: ignore[arg-type]
        mode=mode,  # type: ignore[arg-type]
        relics=tuple(relics[:8]),
        ascension=ascension,  # type: ignore[arg-type]
        ironman=ironman,
        daily_modifier=daily_modifier,  # type: ignore[arg-type]
    )


def _weekly_record_from_data(
    week: object, data: object
) -> WeeklyRecord | None:
    if not isinstance(week, str) or not isinstance(data, dict):
        return None
    if week_from_key(week) is None:
        return None
    modifier = data.get("modifier")
    difficulty = data.get("difficulty")
    hero_class = data.get("hero_class", DEFAULT_HERO_CLASS)
    record = _record_from_data(data)
    if (
        modifier not in WEEKLY_MODIFIER_KEYS
        or difficulty not in DIFFICULTIES
        or hero_class not in HERO_CLASSES
        or record is None
    ):
        return None
    return WeeklyRecord(
        week=week,
        modifier=modifier,  # type: ignore[arg-type]
        difficulty=difficulty,  # type: ignore[arg-type]
        hero_class=hero_class,  # type: ignore[arg-type]
        depth=record.depth,
        kills=record.kills,
        turns=record.turns,
        seed=record.seed,
        victory=record.victory,
    )


def _load_records_data(
    path: Path | None = None,
) -> tuple[
    dict[str, BestRecord],
    dict[str, dict[str, BestRecord]],
    dict[str, dict[int, BestRecord]],
    dict[str, dict[str, BestRecord]],
    dict[str, int],
    dict[str, DailyRecord],
    dict[str, BestRecord],
    list[HallOfFameEntry],
    dict[str, WeeklyRecord],
]:
    """(overall, per-class, per-tier, per-mode, victories, daily,
    ironman, hall of fame, weekly)."""
    target = path if path is not None else default_records_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}, {}, {}, {}, {}, {}, {}, [], {}
    if not isinstance(data, dict):
        return {}, {}, {}, {}, {}, {}, {}, [], {}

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
    ascension_records: dict[str, dict[int, BestRecord]] = {}
    ascension_entries = data.get("ascension_records")
    if isinstance(ascension_entries, dict):
        for difficulty, per_tier in ascension_entries.items():
            if difficulty not in DIFFICULTIES or not isinstance(
                per_tier, dict
            ):
                continue
            valid_tiers: dict[int, BestRecord] = {}
            for tier_text, entry in per_tier.items():
                try:
                    tier = int(tier_text)
                except (TypeError, ValueError):
                    continue
                if not 1 <= tier <= MAX_ASCENSION:
                    continue
                record = _record_from_data(entry)
                if record is not None:
                    valid_tiers[tier] = record
            if valid_tiers:
                ascension_records[difficulty] = valid_tiers
    mode_records = _nested_records(data, "mode_records", RUN_MODES)
    victories: dict[str, int] = {}
    victory_entries = data.get("victories")
    if isinstance(victory_entries, dict):
        for difficulty, count in victory_entries.items():
            if difficulty in DIFFICULTIES and _is_int(count) and count > 0:
                victories[difficulty] = count
    daily_records: dict[str, DailyRecord] = {}
    daily_entries = data.get("daily_records")
    if isinstance(daily_entries, dict):
        for day, entry in daily_entries.items():
            daily_record = _daily_record_from_data(day, entry)
            if daily_record is not None:
                daily_records[day] = daily_record
    ironman_records: dict[str, BestRecord] = {}
    ironman_entries = data.get("ironman_records")
    if isinstance(ironman_entries, dict):
        for key, entry in ironman_entries.items():
            if key not in DIFFICULTIES:
                continue
            record = _record_from_data(entry)
            if record is not None:
                ironman_records[key] = record
    hall_of_fame: list[HallOfFameEntry] = []
    hall_entries = data.get("hall_of_fame")
    if isinstance(hall_entries, list):
        hall_of_fame = [
            entry
            for entry in (
                _hall_entry_from_data(entry) for entry in hall_entries
            )
            if entry is not None
        ][:HALL_OF_FAME_LIMIT]
    weekly_records: dict[str, WeeklyRecord] = {}
    weekly_entries = data.get("weekly_records")
    if isinstance(weekly_entries, dict):
        for week, entry in weekly_entries.items():
            weekly_record = _weekly_record_from_data(week, entry)
            if weekly_record is not None:
                weekly_records[week] = weekly_record
    return (records, class_records, ascension_records, mode_records,
            victories, daily_records, ironman_records, hall_of_fame,
            weekly_records)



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


def load_ascension_records(
    path: Path | None = None,
) -> dict[str, dict[int, BestRecord]]:
    """Best record per difficulty and ascension tier (additive).

    Older records files have no ``ascension_records`` and yield
    ``{}``; invalid difficulty/tier/record entries are skipped
    like the overall records. Never raises.
    """
    return _load_records_data(path)[2]


def load_mode_records(
    path: Path | None = None,
) -> dict[str, dict[str, BestRecord]]:
    """Best record per difficulty and run mode (additive field).

    Older records files have no ``mode_records`` and yield ``{}``.
    Never raises.
    """
    return _load_records_data(path)[3]


def load_ironman_records(
    path: Path | None = None,
) -> dict[str, BestRecord]:
    """Best ironman record per difficulty (additive field).

    Older records files have no ``ironman_records`` and yield
    ``{}``; invalid difficulty/record entries are skipped like
    the overall records. Never raises.
    """
    return _load_records_data(path)[6]


def load_hall_of_fame(
    path: Path | None = None,
) -> list[HallOfFameEntry]:
    """Victorious runs in the Hall of Fame, newest first (additive).

    Older records files have no ``hall_of_fame`` and yield ``[]``;
    individually invalid entries are skipped like the past-runs
    history, and the result is capped at ``HALL_OF_FAME_LIMIT``
    even if the file holds more. Never raises.
    """
    return _load_records_data(path)[7]


def ascension_best(
    records: dict[str, BestRecord],
    ascension_records: dict[str, dict[int, BestRecord]],
    difficulty: str,
    tier: int,
) -> BestRecord | None:
    """Stored tier best; tier 0 is the overall best itself."""
    if tier <= 0:
        return records.get(difficulty)
    return ascension_records.get(difficulty, {}).get(tier)

def load_victories(path: Path | None = None) -> dict[str, int]:
    """Won Expedition runs per difficulty (additive field)."""
    return _load_records_data(path)[4]


def mode_best(
    records: dict[str, BestRecord],
    mode_records: dict[str, dict[str, BestRecord]],
    difficulty: str,
    mode: str,
) -> BestRecord | None:
    """Stored mode best, with the legacy Expedition fallback.

    Runs before run modes existed had exactly the Expedition
    goal, so a legacy overall best with no mode entry is that
    mode's best too (its score is unknown, hence 0).
    """
    record = mode_records.get(difficulty, {}).get(mode)
    if record is None and mode == DEFAULT_RUN_MODE:
        return records.get(difficulty)
    return record



def load_daily_records(
    path: Path | None = None,
) -> dict[str, DailyRecord]:
    """Best daily-challenge run per ISO date (additive field).

    Older records files have no ``daily_records`` and yield ``{}``;
    invalid date/modifier/record entries are skipped like the
    overall records. Never raises.
    """
    return _load_records_data(path)[5]


def load_weekly_records(
    path: Path | None = None,
) -> dict[str, WeeklyRecord]:
    """Best weekly-challenge run per ISO week key (additive field).

    Older records files have no ``weekly_records`` and yield
    ``{}``; invalid week/modifier/record entries are skipped
    like the daily ones. Never raises.
    """
    return _load_records_data(path)[8]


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
    data = {
        "depth": record.depth,
        "kills": record.kills,
        "turns": record.turns,
        "seed": record.seed,
    }
    # Additive: omitted when unset, keeping old files byte-identical.
    if record.score:
        data["score"] = record.score
    if record.victory:
        data["victory"] = True
    return data


def _nested_to_data(
    nested: dict[str, dict[str, BestRecord]],
) -> dict:
    return {
        difficulty: {
            key: _record_to_data(record)
            for key, record in sorted(per_key.items())
        }
        for difficulty, per_key in sorted(nested.items())
        if per_key
    }


def _hall_entry_to_data(entry: HallOfFameEntry) -> dict:
    data = {
        "date": entry.date,
        "hero_class": entry.hero_class,
        "hero_level": entry.hero_level,
        "difficulty": entry.difficulty,
        "depth": entry.depth,
        "kills": entry.kills,
        "turns": entry.turns,
    }
    # Additive: omitted when unset, keeping old files byte-identical.
    if entry.score:
        data["score"] = entry.score
    if entry.mode != DEFAULT_RUN_MODE:
        data["mode"] = entry.mode
    if entry.relics:
        data["relics"] = list(entry.relics)
    if entry.ascension:
        data["ascension"] = entry.ascension
    if entry.ironman:
        data["ironman"] = True
    if entry.daily_modifier:
        data["daily_modifier"] = entry.daily_modifier
    return data


def records_to_data(
    records: dict[str, BestRecord],
    class_records: dict[str, dict[str, BestRecord]] | None = None,
    ascension_records: dict[str, dict[int, BestRecord]] | None = None,
    mode_records: dict[str, dict[str, BestRecord]] | None = None,
    victories: dict[str, int] | None = None,
    daily_records: dict[str, DailyRecord] | None = None,
    ironman_records: dict[str, BestRecord] | None = None,
    hall_of_fame: list[HallOfFameEntry] | None = None,
    weekly_records: dict[str, WeeklyRecord] | None = None,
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
        data["class_records"] = _nested_to_data(class_records)
    if mode_records:
        data["mode_records"] = _nested_to_data(mode_records)
    # Additive: omitted entirely when empty, like mode_records.
    if ironman_records:
        data["ironman_records"] = {
            key: _record_to_data(record)
            for key, record in sorted(ironman_records.items())
        }
    if victories:
        data["victories"] = {
            difficulty: count
            for difficulty, count in sorted(victories.items())
            if count > 0
        }
    # Additive: omitted entirely when empty, like class_records.
    if ascension_records:
        data["ascension_records"] = {
            difficulty: {
                str(tier): _record_to_data(record)
                for tier, record in sorted(per_tier.items())
            }
            for difficulty, per_tier in sorted(
                ascension_records.items()
            )
            if per_tier
        }
    if daily_records:
        recent = sorted(daily_records.items())[-DAILY_RECORDS_LIMIT:]
        data["daily_records"] = {
            day: {
                "modifier": record.modifier,
                "difficulty": record.difficulty,
                "hero_class": record.hero_class,
                **_record_to_data(
                    BestRecord(
                        record.depth, record.kills,
                        record.turns, record.seed,
                        victory=record.victory,
                    )
                ),
            }
            for day, record in recent
        }
    # Additive: omitted entirely when empty, like the other
    # sections; record writes pass the loaded hall through so a
    # best-run update never wipes the remembered victories.
    if hall_of_fame:
        data["hall_of_fame"] = [
            _hall_entry_to_data(entry)
            for entry in hall_of_fame[:HALL_OF_FAME_LIMIT]
        ]
    if weekly_records:
        recent_weeks = sorted(weekly_records.items())[
            -WEEKLY_RECORDS_LIMIT:
        ]
        data["weekly_records"] = {
            week: {
                "modifier": record.modifier,
                "difficulty": record.difficulty,
                "hero_class": record.hero_class,
                **_record_to_data(
                    BestRecord(
                        record.depth, record.kills,
                        record.turns, record.seed,
                        victory=record.victory,
                    )
                ),
            }
            for week, record in recent_weeks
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
    ascension: int = 0,
    mode: str | None = None,
    score: int = 0,
    victory: bool = False,
    daily_date: str | None = None,
    daily_modifier: str | None = None,
    weekly_week: str | None = None,
    weekly_modifier: str | None = None,
    ironman: bool = False,
) -> RecordUpdate:
    """Offer a finished run; persist it only if it beats a record.

    The overall per-difficulty best always competes; when
    ``hero_class``/``mode`` name valid values, the per-class and
    per-mode (score-ranked) bests compete too, and an ``ironman``
    run competes for the per-difficulty ironman best (also
    score-ranked). A run naming a ``daily_date``/``weekly_week``
    and its modifier also competes for that date's/week's
    challenge best. The file is written when any best is beaten.
    A ``victory`` run also increments the difficulty's victory
    count and forces a write. Callers must offer each finished
    run exactly once. Never raises for a corrupt existing file
    or an unwritable target.
    """
    # Overall/class records keep their pre-mode shape; only the
    # mode record carries score/victory.
    current = BestRecord(depth=depth, kills=kills, turns=turns, seed=seed)
    mode_current = BestRecord(
        depth=depth, kills=kills, turns=turns, seed=seed,
        score=max(0, score), victory=bool(victory),
    )
    (
        records, class_records, ascension_records, mode_records,
        victories, daily_records, ironman_records, hall_of_fame,
        weekly_records,
    ) = _load_records_data(path)
    valid_tier = (
        ascension
        if isinstance(ascension, int)
        and not isinstance(ascension, bool)
        and 1 <= ascension <= MAX_ASCENSION
        else 0
    )
    previous_ascension = (
        ascension_best(records, ascension_records, difficulty, valid_tier)
        if valid_tier
        else None

    )
    previous = records.get(difficulty)
    valid_class = hero_class if hero_class in HERO_CLASSES else None
    previous_class = (
        class_best(records, class_records, difficulty, valid_class)
        if valid_class is not None
        else None
    )
    valid_mode = mode if mode in RUN_MODES else None
    previous_mode = (
        mode_best(records, mode_records, difficulty, valid_mode)
        if valid_mode is not None
        else None
    )
    # Ironman best: only ironman runs compete, ranked by score
    # like the mode bests (the offered score already carries the
    # ironman multiplier — see core/ironman.py).
    previous_ironman = ironman_records.get(difficulty)
    # Daily best competes only when the run names a real date and
    # a known modifier; anything else is simply not a daily best.
    daily_current: DailyRecord | None = None
    previous_daily: DailyRecord | None = None
    if daily_date is not None and daily_modifier in DAILY_MODIFIER_KEYS:
        try:
            datetime.date.fromisoformat(daily_date)
        except ValueError:
            pass
        else:
            daily_current = DailyRecord(
                date=daily_date,
                modifier=daily_modifier,
                difficulty=difficulty,
                hero_class=valid_class or DEFAULT_HERO_CLASS,
                depth=depth,
                kills=kills,
                turns=turns,
                seed=seed,
                victory=bool(victory),
            )
            previous_daily = daily_records.get(daily_date)
    # Weekly best competes only when the run names a real ISO
    # week and a known modifier, exactly like the daily best.
    weekly_current: WeeklyRecord | None = None
    previous_weekly: WeeklyRecord | None = None
    if (
        weekly_week is not None
        and weekly_modifier in WEEKLY_MODIFIER_KEYS
        and week_from_key(weekly_week) is not None
    ):
        weekly_current = WeeklyRecord(
            week=weekly_week,
            modifier=weekly_modifier,
            difficulty=difficulty,
            hero_class=valid_class or DEFAULT_HERO_CLASS,
            depth=depth,
            kills=kills,
            turns=turns,
            seed=seed,
            victory=bool(victory),
        )
        previous_weekly = weekly_records.get(weekly_week)
    victory_count = victories.get(difficulty, 0)
    if difficulty not in DIFFICULTIES:
        return RecordUpdate(
            is_new_best=False, previous=previous, current=current,
            saved=False, victories=victory_count,
        )
    is_new_best = current.beats(previous)
    is_new_class_best = valid_class is not None and current.beats(
        previous_class
    )
    is_new_ascension_best = bool(valid_tier) and current.beats(
        previous_ascension
    )
    is_new_daily_best = daily_current is not None and daily_current.beats(
        previous_daily
    )
    is_new_weekly_best = (
        weekly_current is not None
        and weekly_current.beats(previous_weekly)
    )
    explicit_mode = (
        mode_records.get(difficulty, {}).get(valid_mode)
        if valid_mode is not None
        else None
    )
    if valid_mode is None:
        is_new_mode_best = False
    elif explicit_mode is not None:
        is_new_mode_best = mode_current.beats_by_score(explicit_mode)
    elif valid_mode == DEFAULT_RUN_MODE and previous is not None:
        # Legacy overall best has no score; compare depth/kills.
        is_new_mode_best = current.beats(previous)
    else:
        is_new_mode_best = True
    is_new_ironman_best = bool(ironman) and mode_current.beats_by_score(
        previous_ironman
    )
    if victory:
        victory_count += 1
        victories[difficulty] = victory_count
    if not (
        is_new_best or is_new_class_best or is_new_ascension_best
        or is_new_mode_best or victory or is_new_daily_best
        or is_new_ironman_best or is_new_weekly_best

    ):
        return RecordUpdate(
            is_new_best=False,
            previous=previous,
            current=current,
            saved=False,
            is_new_class_best=False,
            previous_class=previous_class,
            is_new_ascension_best=False,
            previous_ascension=previous_ascension,
            is_new_mode_best=False,
            previous_mode=previous_mode,
            is_new_daily_best=False,
            previous_daily=previous_daily,
            is_new_weekly_best=False,
            previous_weekly=previous_weekly,
            is_new_ironman_best=False,
            previous_ironman=previous_ironman,
            victories=victory_count,

        )
    if is_new_best:
        records[difficulty] = current
    if is_new_class_best and valid_class is not None:
        class_records.setdefault(difficulty, {})[valid_class] = current
    if is_new_ascension_best:
        ascension_records.setdefault(difficulty, {})[valid_tier] = current
    if is_new_mode_best and valid_mode is not None:
        mode_records.setdefault(difficulty, {})[valid_mode] = mode_current
    if is_new_daily_best and daily_current is not None:
        daily_records[daily_current.date] = daily_current
    if is_new_weekly_best and weekly_current is not None:
        weekly_records[weekly_current.week] = weekly_current
    if is_new_ironman_best:
        ironman_records[difficulty] = mode_current
    data = records_to_data(
        records, class_records, ascension_records, mode_records,
        victories, daily_records=daily_records,
        ironman_records=ironman_records, hall_of_fame=hall_of_fame,
        weekly_records=weekly_records,
    )
    # Preserve the additive achievements sections sharing this
    # file (core/achievements.py, core/achievements_wave2.py);
    # a record write must never wipe them.
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        existing = None
    if isinstance(existing, dict):
        for section in ("achievements", "achievements_wave2"):
            if section in existing:
                data[section] = existing[section]
    saved = True

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, indent=2) + "\n",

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
            is_new_ascension_best=is_new_ascension_best,
            previous_ascension=previous_ascension,
            is_new_mode_best=is_new_mode_best,
            previous_mode=previous_mode,
            is_new_daily_best=is_new_daily_best,
            previous_daily=previous_daily,
            is_new_weekly_best=is_new_weekly_best,
            previous_weekly=previous_weekly,
            is_new_ironman_best=is_new_ironman_best,
            previous_ironman=previous_ironman,
            victories=victory_count,
        )

    return RecordUpdate(
        is_new_best=is_new_best,
        previous=previous,
        current=current,
        saved=saved,
        is_new_class_best=is_new_class_best,
        previous_class=previous_class,
        is_new_ascension_best=is_new_ascension_best,
        previous_ascension=previous_ascension,
        is_new_mode_best=is_new_mode_best,
        previous_mode=previous_mode,
        is_new_daily_best=is_new_daily_best,
        previous_daily=previous_daily,
        is_new_weekly_best=is_new_weekly_best,
        previous_weekly=previous_weekly,
        is_new_ironman_best=is_new_ironman_best,
        previous_ironman=previous_ironman,
        victories=victory_count,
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
    ascension: int = 0,
    mode_label: str | None = None,
    score: int | None = None,
    daily_modifier_label: str | None = None,
    weekly_modifier_label: str | None = None,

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
    ascension_text = f" A{ascension}" if ascension else ""
    mode_text = f" | {mode_label}" if mode_label else ""
    score_text = f" | {score} pts" if score is not None else ""
    daily_text = (
        f" | daily {daily_modifier_label}"
        if daily_modifier_label else ""
    )
    weekly_text = (
        f" | weekly {weekly_modifier_label}"
        if weekly_modifier_label else ""
    )
    return (
        f"Aetherfall {version} | {difficulty_label}{class_text}"
        f"{ascension_text}{mode_text} | "

        f"seed {seed} | "
        f"depth {depth} | {kills} {kill_word} | {turns} {turn_word}"
        f"{score_text} | "
        f"{outcome}{daily_text}{weekly_text}"
    )


def new_best_note(
    update: RecordUpdate,
    difficulty_label: str,
    hero_class_label: str | None = None,
    ascension: int = 0,
    mode_label: str | None = None,
    daily_modifier_label: str | None = None,
    weekly_modifier_label: str | None = None,
) -> str:
    """Death-summary note for a new best, or ``""`` when not beaten.

    An overall best is named first; a class-only best (the run did
    not beat the overall record for its difficulty) names the
    class instead, so the achievement is never silent. A daily
    best appends to whichever note the run already earned, and a
    weekly best appends the same way.
    """
    note = ""
    if update.is_new_best:
        previous = update.previous
        if previous is not None and update.current.depth == previous.depth:
            note = (
                f"New best kills at depth {update.current.depth} "
                f"on {difficulty_label}!"
            )
        else:
            note = f"New best depth on {difficulty_label}!"
    elif update.is_new_class_best and hero_class_label:
        previous = update.previous_class
        if previous is not None and update.current.depth == previous.depth:
            note = (
                f"New {hero_class_label} best kills at depth "
                f"{update.current.depth} on {difficulty_label}!"
            )
        else:
            note = (
                f"New {hero_class_label} best depth on {difficulty_label}!"
            )
    elif update.is_new_ascension_best and ascension:
        note = (
            f"New Ascension {ascension} best depth "
            f"on {difficulty_label}!"
        )
    elif update.is_new_mode_best and mode_label:
        note = f"New {mode_label} best score on {difficulty_label}!"
    elif update.is_new_ironman_best:
        note = f"New Ironman best score on {difficulty_label}!"
    if update.is_new_daily_best and daily_modifier_label:
        daily_note = f"New daily best ({daily_modifier_label})!"
        note = f"{note} {daily_note}" if note else daily_note
    if update.is_new_weekly_best and weekly_modifier_label:
        weekly_note = f"New weekly best ({weekly_modifier_label})!"
        note = f"{note} {weekly_note}" if note else weekly_note
    return note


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


def ascension_best_text(
    records: dict[str, BestRecord],
    ascension_records: dict[str, dict[int, BestRecord]],
    difficulty: str,
    tier: int,
) -> str:
    """Records text for one tier best (readable when absent)."""
    record = ascension_best(records, ascension_records, difficulty, tier)
    if record is None:
        return "no best yet"
    return f"best: {record.describe()}"


def mode_best_text(
    mode_records: dict[str, dict[str, BestRecord]],
    difficulty: str,
    mode: str,
    records: dict[str, BestRecord] | None = None,
) -> str:
    """Records text for one mode best (readable when absent)."""
    record = mode_best(records or {}, mode_records, difficulty, mode)
    if record is None:
        return "no best yet"
    return f"best: {record.describe()}"


def ironman_best_text(
    ironman_records: dict[str, BestRecord],
    difficulty: str,
) -> str:
    """Records text for one ironman best (readable when absent)."""
    record = ironman_records.get(difficulty)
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
    # Additive run-stats totals; older history loads with zeroes.
    damage_dealt: int = 0
    damage_taken: int = 0
    items_used: int = 0
    duration_seconds: int = 0
    # Additive run-mode fields: pre-mode history loads as an
    # unscored Expedition run.
    mode: str = DEFAULT_RUN_MODE
    score: int = 0
    victory: bool = False
    # Additive: "" for non-daily runs and pre-challenge history.
    daily_modifier: str = ""
    # Additive victory-loop count (core/victory_loop.py): 0 for
    # unlooped runs and pre-loop history.
    loop_count: int = 0
    # Additive: "" for non-weekly runs and pre-weekly history.
    weekly_modifier: str = ""


    def describe(
        self, difficulty_label: str, hero_class_label: str | None = None
    ) -> str:
        """One-line history entry for the records overlay."""
        enemy_word = "kill" if self.kills == 1 else "kills"
        seed_text = "seed ?" if self.seed is None else f"seed {self.seed}"
        date_text = f"{self.date} " if self.date else ""
        class_text = f" {hero_class_label}" if hero_class_label else ""
        mode_text = ""
        if self.mode != DEFAULT_RUN_MODE:
            mode_text = f", {RUN_MODES[self.mode].label}"
        if self.score:
            mode_text += f", {self.score} pts"
        if self.victory and self.outcome != "victory":
            mode_text += ", won"
        if self.daily_modifier:
            modifier = modifier_for_key(self.daily_modifier)
            if modifier is not None:
                mode_text += f", daily {modifier.label}"
        if self.loop_count:
            mode_text += f", loop {self.loop_count}"
        if self.weekly_modifier:
            weekly = weekly_modifier_for_key(self.weekly_modifier)
            if weekly is not None:
                mode_text += f", weekly {weekly.label}"
        text = (

            f"{date_text}{difficulty_label}{class_text}: "
            f"depth {self.depth}, "
            f"{self.kills} {enemy_word}, {self.turns} turns, "
            f"{seed_text}, {self.outcome}{mode_text}"
        )
        if self.damage_dealt or self.damage_taken or self.items_used:
            text += (
                f" · dmg {self.damage_dealt}/{self.damage_taken}"
                f" · items {self.items_used}"
            )
        return text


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
    if not isinstance(hero_class, str) or hero_class not in HERO_CLASSES:
        return None
    stat_values = {}
    for name in ("damage_dealt", "damage_taken", "items_used",
                 "duration_seconds"):
        value = data.get(name, 0)
        if not (_is_int(value) and 0 <= value <= 10**9):
            return None
        stat_values[name] = value
    mode = data.get("mode", DEFAULT_RUN_MODE)
    if mode not in RUN_MODES:
        return None
    score = data.get("score", 0)
    if not (_is_int(score) and score >= 0):  # type: ignore[operator]
        return None
    victory = data.get("victory", False)
    if not isinstance(victory, bool):
        return None
    daily_modifier = data.get("daily_modifier", "")
    if daily_modifier != "" and daily_modifier not in DAILY_MODIFIER_KEYS:
        return None
    loop_count = data.get("loop_count", 0)
    if not (_is_int(loop_count) and loop_count >= 0):
        return None
    weekly_modifier = data.get("weekly_modifier", "")
    if weekly_modifier != "" and weekly_modifier not in WEEKLY_MODIFIER_KEYS:
        return None

    if not isinstance(difficulty, str) or difficulty not in DIFFICULTIES:
        return None
    if not (_is_int(depth) and depth >= 1):
        return None
    if not (_is_int(kills) and kills >= 0):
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
        depth=depth,
        kills=kills,
        turns=turns,  # type: ignore[arg-type]
        seed=seed,
        date=date,
        outcome=outcome,  # type: ignore[arg-type]
        hero_class=hero_class,  # type: ignore[arg-type]
        **stat_values,  # type: ignore[arg-type]
        mode=mode,  # type: ignore[arg-type]
        score=score,  # type: ignore[arg-type]
        victory=victory,
        daily_modifier=daily_modifier,  # type: ignore[arg-type]
        loop_count=loop_count,  # type: ignore[arg-type]
        weekly_modifier=weekly_modifier,  # type: ignore[arg-type]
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
    except (OSError, ValueError, RecursionError):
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


def _past_run_to_data(run: PastRun) -> dict:
    data = {
        "difficulty": run.difficulty,
        "depth": run.depth,
        "kills": run.kills,
        "turns": run.turns,
        "seed": run.seed,
        "date": run.date,
        "outcome": run.outcome,
        "hero_class": run.hero_class,
    }
    if run.mode != DEFAULT_RUN_MODE:
        data["mode"] = run.mode
    if run.score:
        data["score"] = run.score
    if run.victory:
        data["victory"] = True
    if run.daily_modifier:
        data["daily_modifier"] = run.daily_modifier
    if run.loop_count:
        data["loop_count"] = run.loop_count
    if run.weekly_modifier:
        data["weekly_modifier"] = run.weekly_modifier
    data["damage_dealt"] = run.damage_dealt
    data["damage_taken"] = run.damage_taken
    data["items_used"] = run.items_used
    data["duration_seconds"] = run.duration_seconds
    return data


def history_to_data(runs: list[PastRun]) -> dict:
    return {
        "format": HISTORY_FORMAT,
        "version": HISTORY_VERSION,
        "runs": [
            _past_run_to_data(run) for run in runs[:HISTORY_LIMIT]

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
    damage_dealt: int = 0,
    damage_taken: int = 0,
    items_used: int = 0,
    duration_seconds: int = 0,
    mode: str = DEFAULT_RUN_MODE,
    score: int = 0,
    victory: bool = False,
    daily_modifier: str = "",
    loop_count: int = 0,
    weekly_modifier: str = "",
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
        not isinstance(difficulty, str)
        or difficulty not in DIFFICULTIES
        or outcome not in HISTORY_OUTCOMES
        or not isinstance(hero_class, str)
        or hero_class not in HERO_CLASSES
        or mode not in RUN_MODES
        or (
            daily_modifier != ""
            and daily_modifier not in DAILY_MODIFIER_KEYS
        )
        or (
            weekly_modifier != ""
            and weekly_modifier not in WEEKLY_MODIFIER_KEYS
        )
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
        damage_dealt=max(0, damage_dealt),
        damage_taken=max(0, damage_taken),
        items_used=max(0, items_used),
        duration_seconds=max(0, duration_seconds),
        mode=mode,
        score=max(0, score),
        victory=bool(victory),
        daily_modifier=daily_modifier,
        loop_count=max(0, loop_count),
        weekly_modifier=weekly_modifier,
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


# -- hall of fame -----------------------------------------------------------


def append_hall_of_fame(
    path: Path,
    difficulty: str,
    *,
    depth: int,
    kills: int,
    hero_class: str = DEFAULT_HERO_CLASS,
    hero_level: int = 1,
    turns: int = 0,
    score: int = 0,
    mode: str = DEFAULT_RUN_MODE,
    relics: tuple[str, ...] | list[str] = (),
    ascension: int = 0,
    ironman: bool = False,
    daily_modifier: str = "",
    date: str | None = None,
) -> tuple[list[HallOfFameEntry], bool]:
    """Prepend one *victorious* run to the Hall of Fame.

    Returns the new hall (newest first, capped at
    ``HALL_OF_FAME_LIMIT``) and whether it was saved. Callers offer
    only runs that ended in victory — deaths never enter the hall.
    The write replaces just the ``hall_of_fame`` key of the records
    file, preserving every other section verbatim (the
    :func:`aetherfall.core.achievements.save_achievements`
    pattern), and record writes pass the section through, so the
    hall survives best-run updates in either order. Never raises:
    a corrupt existing file is replaced by a fresh wrapper holding
    just this hall, and an unwritable target still returns the
    in-memory hall so the records overlay can show the win this
    session. An unknown difficulty/class/mode/modifier records
    nothing.
    """
    existing = load_hall_of_fame(path)
    if (
        not isinstance(difficulty, str)
        or difficulty not in DIFFICULTIES
        or not isinstance(hero_class, str)
        or hero_class not in HERO_CLASSES
        or mode not in RUN_MODES
        or (
            daily_modifier != ""
            and daily_modifier not in DAILY_MODIFIER_KEYS
        )
    ):
        return existing, False
    names = tuple(
        name.strip()
        for name in relics
        if isinstance(name, str) and name.strip()
    )[:8]
    entry = HallOfFameEntry(
        date=date if date is not None else datetime.date.today().isoformat(),
        hero_class=hero_class,
        hero_level=min(999, max(1, hero_level)),
        difficulty=difficulty,
        depth=max(1, depth),
        kills=max(0, kills),
        turns=max(0, turns),
        score=max(0, score),
        mode=mode,
        relics=names,
        ascension=(
            ascension
            if isinstance(ascension, int)
            and not isinstance(ascension, bool)
            and 0 <= ascension <= MAX_ASCENSION
            else 0
        ),
        ironman=bool(ironman),
        daily_modifier=daily_modifier,
    )
    entries = [entry, *existing][:HALL_OF_FAME_LIMIT]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {
            "format": RECORDS_FORMAT,
            "version": RECORDS_VERSION,
            "records": {},
        }
    data["hall_of_fame"] = [
        _hall_entry_to_data(item) for item in entries
    ]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError:
        return entries, False
    return entries, True
