"""Lifetime achievements, persisted beside the best-run records.

Achievements live additively in the records file
(``~/.aetherfall/records.json``, see :mod:`aetherfall.core.records`)
under an ``"achievements"`` key, so an older records file without
the key loads as "nothing unlocked yet" and older builds simply
ignore the extra key::

    {
      "format": "aetherfall-records",
      "version": 1,
      "records": {"hard": {"depth": 4, "kills": 9, ...}},
      "achievements": {
        "unlocked": ["first_blood", "first_descent"],
        "stats": {"total_kills": 37, "best_depth": 4, ...}
      }
    }

Every achievement is data: an id, a name, a description, the
lifetime stat it watches, and the threshold that unlocks it.
Unlocking is therefore a pure, deterministic function of
:class:`LifetimeStats` — the same stats always unlock the same
achievements in the same (definition) order, with no randomness,
clock, or gameplay effect. Achievements never change balance,
spawns, or saves; they only observe events the game already
tracks (kills, descents, finished runs) and toast when one lands.

Loading never raises, like the records/history loaders: a missing,
corrupt, or hand-edited section yields whatever valid part it
contains (unknown achievement ids and invalid stats are skipped).
Writes are atomic and preserve every other key in the file, so
saving achievements can never wipe the best-run records (and
``records.update_record`` preserves this section in return).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass
class LifetimeStats:
    """Counters achievements watch, accumulated across every run.

    All fields are plain non-negative counts/maxima so a hand-edited
    file can be validated field by field. ``best_*`` fields are
    maxima (deepest depth, most kills in one run); the rest only
    ever grow. Nothing here feeds back into gameplay.
    """

    total_kills: int = 0
    elite_kills: int = 0
    boss_kills: int = 0
    descents: int = 0
    best_depth: int = 0
    best_hard_depth: int = 0
    best_run_kills: int = 0
    runs_finished: int = 0
    daily_runs_finished: int = 0
    no_potion_floors: int = 0
    floors_cleared: int = 0

    def to_data(self) -> dict[str, int]:
        return {item.name: getattr(self, item.name) for item in fields(self)}

    @classmethod
    def from_data(cls, data: object) -> LifetimeStats:
        """Stats from parsed JSON; invalid fields fall back to 0."""
        stats = cls()
        if not isinstance(data, dict):
            return stats
        for item in fields(cls):
            value = data.get(item.name, 0)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                setattr(stats, item.name, value)
        return stats


@dataclass(frozen=True)
class Achievement:
    """One unlockable: ``stats.<stat> >= threshold`` earns it."""

    id: str
    name: str
    description: str
    stat: str
    threshold: int

    def progress(self, stats: LifetimeStats) -> int:
        """Current value of the watched stat, capped at the goal."""
        return min(getattr(stats, self.stat), self.threshold)

    def is_earned(self, stats: LifetimeStats) -> bool:
        return getattr(stats, self.stat) >= self.threshold

    def describe(self, stats: LifetimeStats, *, unlocked: bool) -> str:
        """One overlay line: marker, name, goal, and progress."""
        marker = "[x]" if unlocked else "[ ]"
        line = f"{marker} {self.name} — {self.description}"
        if self.threshold > 1:
            line += f" ({self.progress(stats)}/{self.threshold})"
        return line


# Definition order is display order and unlock-toast order, so a
# single event earning several achievements always announces them
# the same way. Every stat is one the game already tracks: kills
# funnel through Game._record_kills, descents through descend(),
# finished runs through the death announcement.
ACHIEVEMENTS: tuple[Achievement, ...] = (
    Achievement(
        "first_blood", "First Blood",
        "Defeat your first enemy.", "total_kills", 1,
    ),
    Achievement(
        "first_descent", "First Descent",
        "Descend to level 2.", "descents", 1,
    ),
    Achievement(
        "depth_5", "Into the Deep",
        "Reach depth 5.", "best_depth", 5,
    ),
    Achievement(
        "depth_10", "Abyss Walker",
        "Reach depth 10.", "best_depth", 10,
    ),
    Achievement(
        "depth_15", "Heart of Aetherfall",
        "Reach depth 15.", "best_depth", 15,
    ),
    Achievement(
        "elite_slayer", "Elite Slayer",
        "Defeat a star-marked elite.", "elite_kills", 1,
    ),
    Achievement(
        "elite_hunter", "Elite Hunter",
        "Defeat 10 elites.", "elite_kills", 10,
    ),
    Achievement(
        "boss_slayer", "Warden Breaker",
        "Defeat the Aether Warden.", "boss_kills", 1,
    ),
    Achievement(
        "boss_slayer_3", "Warden's Bane",
        "Defeat the Aether Warden 3 times.", "boss_kills", 3,
    ),
    Achievement(
        "century", "Century",
        "Defeat 100 enemies in total.", "total_kills", 100,
    ),
    Achievement(
        "rampage", "Rampage",
        "Defeat 25 enemies in one run.", "best_run_kills", 25,
    ),
    Achievement(
        "daily_finisher", "Daily Devotee",
        "Finish a daily run.", "daily_runs_finished", 1,
    ),
    Achievement(
        "no_potion_floor", "Dry Run",
        "Descend a floor without drinking a potion.",
        "no_potion_floors", 1,
    ),
    Achievement(
        "floor_cleared", "Clean Sweep",
        "Descend after clearing a floor of enemies.",
        "floors_cleared", 1,
    ),
    Achievement(
        "hard_depth_5", "Hard Descent",
        "Reach depth 5 on Hard.", "best_hard_depth", 5,
    ),
    Achievement(
        "veteran", "Veteran",
        "Finish 10 runs.", "runs_finished", 10,
    ),
)

ACHIEVEMENTS_BY_ID: dict[str, Achievement] = {
    achievement.id: achievement for achievement in ACHIEVEMENTS
}


@dataclass
class AchievementState:
    """Unlocked ids (in unlock order) plus the lifetime stats."""

    unlocked: list[str] = field(default_factory=list)
    stats: LifetimeStats = field(default_factory=LifetimeStats)

    def is_unlocked(self, achievement_id: str) -> bool:
        return achievement_id in self.unlocked

    @property
    def unlocked_count(self) -> int:
        return len(self.unlocked)

    def check(self) -> list[Achievement]:
        """Unlock everything the stats have earned; return the new ones.

        Idempotent and deterministic: already-unlocked achievements
        never re-fire, and newly earned ones come back in definition
        order however the stats got there.
        """
        newly: list[Achievement] = []
        for achievement in ACHIEVEMENTS:
            if achievement.id in self.unlocked:
                continue
            if achievement.is_earned(self.stats):
                self.unlocked.append(achievement.id)
                newly.append(achievement)
        return newly

    def lines(self) -> list[str]:
        """Overlay text: one line per achievement, definition order."""
        return [
            achievement.describe(
                self.stats, unlocked=self.is_unlocked(achievement.id)
            )
            for achievement in ACHIEVEMENTS
        ]

    def to_data(self) -> dict:
        return {
            "unlocked": list(self.unlocked),
            "stats": self.stats.to_data(),
        }

    @classmethod
    def from_data(cls, data: object) -> AchievementState:
        """State from parsed JSON; unknown ids/invalid parts skipped.

        Duplicate ids collapse to their first occurrence so a
        hand-edited file cannot double-count the unlocked total.
        """
        if not isinstance(data, dict):
            return cls()
        unlocked: list[str] = []
        raw_unlocked = data.get("unlocked", [])
        if isinstance(raw_unlocked, list):
            for entry in raw_unlocked:
                if (
                    isinstance(entry, str)
                    and entry in ACHIEVEMENTS_BY_ID
                    and entry not in unlocked
                ):
                    unlocked.append(entry)
        return cls(
            unlocked=unlocked,
            stats=LifetimeStats.from_data(data.get("stats")),
        )


def unlock_message(achievement: Achievement) -> str:
    """Log/toast line for a fresh unlock."""
    return (
        f"Achievement unlocked: {achievement.name} — "
        f"{achievement.description}"
    )


def load_achievements(path: Path | None) -> AchievementState:
    """Achievement state from the records file; never raises.

    A missing file, a corrupt file, or an older records file with
    no ``"achievements"`` key all yield a fresh state.
    """
    if path is None:
        return AchievementState()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return AchievementState()
    if not isinstance(data, dict):
        return AchievementState()
    return AchievementState.from_data(data.get("achievements"))


def save_achievements(path: Path, state: AchievementState) -> bool:
    """Write the achievements section, preserving the rest of the file.

    The best-run records (and any other top-level keys) already in
    the file are kept verbatim; a missing/corrupt file is replaced
    with a fresh records wrapper holding just this section. Atomic
    (temp file, then replace); returns False instead of raising
    when the target is unwritable.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {
            "format": "aetherfall-records",
            "version": 1,
            "records": {},
        }
    data["achievements"] = state.to_data()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(path)
    except OSError:
        return False
    return True
