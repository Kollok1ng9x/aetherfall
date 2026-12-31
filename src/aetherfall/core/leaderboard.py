"""Local leaderboard: top finished runs on this machine.

Entries live in ``~/.aetherfall/leaderboard.json`` (or the file
named by ``$AETHERFALL_LEADERBOARD``; beside a custom
``$AETHERFALL_RECORDS`` file when only that is set) as plain,
inspectable JSON::

    {
      "format": "aetherfall-leaderboard",
      "version": 1,
      "last_name": "Luiz",
      "entries": [
        {"name": "Luiz", "score": 4075, "depth": 5, "kills": 3,
         "turns": 210, "seed": 1234, "difficulty": "normal",
         "hero_class": "wanderer", "mode": "standard",
         "outcome": "fallen", "date": "2026-12-19"}
      ]
    }

This is additive and independent: best-run records and the
past-runs history (core/records.py) keep their formats untouched,
and a missing/corrupt leaderboard file can never crash the game
or block a run — loading yields whatever valid entries it holds.

Score is derived, never trusted from disk: ``(depth - 1) * 1000 +
kills * 25``, plus a 5000 victory bonus. The stored ``score``
field is for human readers; loading recomputes it, so a
hand-edited or imported file cannot inflate a run. Ranking is by
score, then depth, then kills, then fewer turns, then earlier
date, then name — fully deterministic, so exports merged on
another machine rank identically.

Modes: ``standard``, ``daily`` and ``weekly`` are what the game
produces today; ``expedition``/``endless`` are accepted so entries
written by a future run-modes build (or imported from one) need
no format change. Outcomes match the history file (``fallen``
today, ``victory``/``abandoned`` accepted).
"""

from __future__ import annotations

import datetime
import json
import os
from dataclasses import dataclass, replace
from pathlib import Path

from aetherfall.core.difficulty import DIFFICULTIES
from aetherfall.core.hero_classes import (
    DEFAULT_HERO_CLASS,
    HERO_CLASS_ORDER,
    HERO_CLASSES,
)
from aetherfall.core.records import default_records_path

LEADERBOARD_FORMAT = "aetherfall-leaderboard"
LEADERBOARD_VERSION = 1
# Entries kept on disk; the overlay shows the top DISPLAY_LIMIT.
LEADERBOARD_LIMIT = 25
LEADERBOARD_DISPLAY_LIMIT = 10
NAME_MAX_LENGTH = 16
DEFAULT_NAME = "Anonymous"

LEADERBOARD_MODES = ("standard", "daily", "weekly", "expedition", "endless")
MODE_LABELS = {
    "standard": "Standard",
    "daily": "Daily",
    "weekly": "Weekly",
    "expedition": "Expedition",
    "endless": "Endless",
}
LEADERBOARD_OUTCOMES = ("fallen", "victory", "abandoned")

VICTORY_BONUS = 5000
DEPTH_POINTS = 1000
KILL_POINTS = 25


def score_run(depth: int, kills: int, outcome: str = "fallen") -> int:
    """Derived score for a finished run (see module docstring)."""
    score = max(0, depth - 1) * DEPTH_POINTS + max(0, kills) * KILL_POINTS
    if outcome == "victory":
        score += VICTORY_BONUS
    return score


def sanitize_name(name: object) -> str:
    """A display-safe leaderboard name, or ``Anonymous``.

    Whitespace collapses, control/non-printable characters are
    dropped, and the result is capped so one name cannot break
    the overlay layout. Never raises for non-text input.
    """
    if not isinstance(name, str):
        return DEFAULT_NAME
    cleaned = " ".join(
        "".join(char for char in name if char.isprintable()).split()
    )
    cleaned = cleaned[:NAME_MAX_LENGTH].strip()
    return cleaned or DEFAULT_NAME


@dataclass(frozen=True)
class LeaderboardEntry:
    """One finished run on the local leaderboard."""

    name: str
    depth: int
    kills: int
    turns: int = 0
    seed: int | None = None
    difficulty: str = "normal"
    hero_class: str = DEFAULT_HERO_CLASS
    mode: str = "standard"
    outcome: str = "fallen"
    date: str = ""

    @property
    def score(self) -> int:
        return score_run(self.depth, self.kills, self.outcome)

    def sort_key(self) -> tuple:
        """Ranking key: best first (see module docstring)."""
        return (
            -self.score,
            -self.depth,
            -self.kills,
            self.turns,
            self.date or "9999-12-31",
            self.name.lower(),
        )

    def with_name(self, name: str) -> LeaderboardEntry:
        return replace(self, name=sanitize_name(name))

    def describe(self, rank: int) -> str:
        """One overlay row: rank, name, score, depth, mode, class."""
        difficulty = DIFFICULTIES.get(self.difficulty)
        difficulty_label = difficulty.label if difficulty else self.difficulty
        hero_class = HERO_CLASSES.get(self.hero_class)
        class_label = hero_class.label if hero_class else self.hero_class
        mode_label = MODE_LABELS.get(self.mode, self.mode)
        won = " WON" if self.outcome == "victory" else ""
        return (
            f"{rank}. {self.name} — {self.score} pts, "
            f"depth {self.depth}, {self.kills} kills, "
            f"{difficulty_label} {class_label}, {mode_label}{won}"
        )


def default_leaderboard_path() -> Path:
    """Where the leaderboard lives, overridable for tests/portable runs."""
    override = os.environ.get("AETHERFALL_LEADERBOARD")
    if override:
        return Path(override)
    # Beside a custom records file, so a portable records folder
    # keeps the whole local profile together.
    return default_records_path().with_name("leaderboard.json")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _entry_from_data(data: object) -> LeaderboardEntry | None:
    if not isinstance(data, dict):
        return None
    depth = data.get("depth")
    kills = data.get("kills")
    turns = data.get("turns", 0)
    seed = data.get("seed")
    difficulty = data.get("difficulty", "normal")
    hero_class = data.get("hero_class", DEFAULT_HERO_CLASS)
    mode = data.get("mode", "standard")
    outcome = data.get("outcome", "fallen")
    date = data.get("date", "")
    if not (_is_int(depth) and depth >= 1):  # type: ignore[operator]
        return None
    if not (_is_int(kills) and kills >= 0):  # type: ignore[operator]
        return None
    if not (_is_int(turns) and turns >= 0):  # type: ignore[operator]
        return None
    if seed is not None and not _is_int(seed):
        return None
    if difficulty not in DIFFICULTIES:
        return None
    if hero_class not in HERO_CLASSES:
        return None
    if mode not in LEADERBOARD_MODES:
        return None
    if outcome not in LEADERBOARD_OUTCOMES:
        return None
    if not isinstance(date, str):
        return None
    if date:
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            return None
    # ``score`` in the file is deliberately not read: it is
    # derived from depth/kills/outcome (see module docstring).
    return LeaderboardEntry(
        name=sanitize_name(data.get("name")),
        depth=depth,  # type: ignore[arg-type]
        kills=kills,  # type: ignore[arg-type]
        turns=turns,  # type: ignore[arg-type]
        seed=seed,
        difficulty=difficulty,  # type: ignore[arg-type]
        hero_class=hero_class,  # type: ignore[arg-type]
        mode=mode,  # type: ignore[arg-type]
        outcome=outcome,  # type: ignore[arg-type]
        date=date,
    )


def rank_entries(
    entries: list[LeaderboardEntry],
) -> list[LeaderboardEntry]:
    """Sorted best-first and capped at ``LEADERBOARD_LIMIT``."""
    return sorted(entries, key=LeaderboardEntry.sort_key)[
        :LEADERBOARD_LIMIT
    ]


def merge_entries(
    *groups: list[LeaderboardEntry],
) -> list[LeaderboardEntry]:
    """Union of entry lists, exact duplicates removed, ranked."""
    seen: set[LeaderboardEntry] = set()
    merged: list[LeaderboardEntry] = []
    for group in groups:
        for entry in group:
            if entry not in seen:
                seen.add(entry)
                merged.append(entry)
    return rank_entries(merged)


def load_leaderboard_state(
    path: Path | None = None,
) -> tuple[list[LeaderboardEntry], str]:
    """(ranked entries, last used name); never raises.

    A bare list of entries (no format wrapper) is also accepted,
    which is what a hand-trimmed export might look like.
    """
    target = path if path is not None else default_leaderboard_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return [], ""
    if isinstance(data, dict):
        raw_entries = data.get("entries")
        last_name = data.get("last_name", "")
    else:
        raw_entries = data
        last_name = ""
    if not isinstance(raw_entries, list):
        return [], ""
    entries = [
        entry
        for entry in (_entry_from_data(item) for item in raw_entries)
        if entry is not None
    ]
    name = sanitize_name(last_name) if last_name else ""
    if name == DEFAULT_NAME and not last_name:
        name = ""
    return rank_entries(entries), name


def load_leaderboard(
    path: Path | None = None,
) -> list[LeaderboardEntry]:
    """Ranked entries; missing/corrupt data yields ``[]``."""
    return load_leaderboard_state(path)[0]


def leaderboard_to_data(
    entries: list[LeaderboardEntry], last_name: str = ""
) -> dict:
    data: dict = {
        "format": LEADERBOARD_FORMAT,
        "version": LEADERBOARD_VERSION,
        "entries": [
            {
                "name": entry.name,
                "score": entry.score,
                "depth": entry.depth,
                "kills": entry.kills,
                "turns": entry.turns,
                "seed": entry.seed,
                "difficulty": entry.difficulty,
                "hero_class": entry.hero_class,
                "mode": entry.mode,
                "outcome": entry.outcome,
                "date": entry.date,
            }
            for entry in rank_entries(entries)
        ],
    }
    if last_name:
        data["last_name"] = sanitize_name(last_name)
    return data


def save_leaderboard(
    path: Path,
    entries: list[LeaderboardEntry],
    last_name: str = "",
) -> bool:
    """Write atomically; False (never raises) when unwritable."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(leaderboard_to_data(entries, last_name), indent=2)
            + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError:
        return False
    return True


def qualifies(
    entries: list[LeaderboardEntry], candidate: LeaderboardEntry
) -> bool:
    """True if ``candidate`` would make the kept table."""
    ranked = rank_entries(entries)
    if len(ranked) < LEADERBOARD_LIMIT:
        return True
    return candidate.sort_key() < ranked[-1].sort_key()


def add_entry(
    path: Path, entry: LeaderboardEntry
) -> tuple[list[LeaderboardEntry], int | None, bool]:
    """Offer a finished run; returns (entries, rank, saved).

    ``rank`` is 1-based, or None when the run did not make the
    kept table (nothing is written then). The entry's name
    becomes the remembered ``last_name`` for the next prompt.
    Never raises for a corrupt existing file or unwritable target.
    """
    entries, _last_name = load_leaderboard_state(path)
    if not qualifies(entries, entry):
        return entries, None, False
    merged = merge_entries(entries, [entry])
    if entry not in merged:
        return entries, None, False
    rank = merged.index(entry) + 1
    saved = save_leaderboard(path, merged, last_name=entry.name)
    return merged, rank, saved


def export_leaderboard(
    entries: list[LeaderboardEntry], last_name: str = ""
) -> str:
    """The export document as JSON text (same format as on disk)."""
    return json.dumps(leaderboard_to_data(entries, last_name), indent=2) + "\n"


def import_leaderboard(
    path: Path, source: Path
) -> tuple[list[LeaderboardEntry], int, bool]:
    """Merge an exported file into ``path``; (entries, added, saved).

    Exact duplicates are ignored, so importing the same export
    twice adds nothing the second time. A missing/corrupt source
    adds nothing and writes nothing. Never raises.
    """
    entries, last_name = load_leaderboard_state(path)
    incoming, _incoming_name = load_leaderboard_state(source)
    if not incoming:
        return entries, 0, False
    merged = merge_entries(entries, incoming)
    added = len([entry for entry in merged if entry not in entries])
    if added == 0:
        return entries, 0, False
    saved = save_leaderboard(path, merged, last_name=last_name)
    return merged, added, saved


# Overlay filters: all runs, then one per mode, then one per class.
LEADERBOARD_FILTERS = (
    "all",
    *LEADERBOARD_MODES,
    *HERO_CLASS_ORDER,
)


def filter_entries(
    entries: list[LeaderboardEntry], leaderboard_filter: str
) -> list[LeaderboardEntry]:
    """Entries for one overlay filter (``all``/mode/hero class)."""
    if leaderboard_filter in LEADERBOARD_MODES:
        return [e for e in entries if e.mode == leaderboard_filter]
    if leaderboard_filter in HERO_CLASSES:
        return [e for e in entries if e.hero_class == leaderboard_filter]
    return list(entries)


def filter_label(leaderboard_filter: str) -> str:
    if leaderboard_filter in MODE_LABELS:
        return MODE_LABELS[leaderboard_filter]
    hero_class = HERO_CLASSES.get(leaderboard_filter)
    if hero_class is not None:
        return hero_class.label
    return "All runs"
