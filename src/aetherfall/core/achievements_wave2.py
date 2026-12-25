"""Achievements wave 2: sixteen more, table-ready for unmerged systems.

The base achievements system (``feat/achievements``: sixteen
data-driven unlocks in the records file's ``"achievements"``
section, plus ``feat/steam-achievements-prep``'s frozen platform
ids) is not on main yet, and neither are several systems these
achievements celebrate (arena, crafting, relics, hotseat co-op,
seasonal events, speedrun). This module is therefore built to
merge cleanly in any order:

* It is a **separate module** with its own catalog, so it never
  textually conflicts with ``core/achievements.py`` or
  ``core/achievement_platform.py``. When those merge, the
  integrator appends :data:`ACHIEVEMENTS_WAVE2` to their catalogs
  (ids/platform ids here are already frozen in the same
  ``ACH_<ID>`` / ``STAT_<STAT>`` scheme) and can delete the
  persistence below in favour of theirs.
* State persists additively in the records file under its own
  top-level ``"achievements_wave2"`` key, so the base system's
  save (which rewrites only ``"achievements"``) and
  ``records.update_record`` both preserve it untouched, and older
  builds simply ignore the extra key.
* Systems that are not merged yet report through one generic
  event hook — ``Game.note_achievement_event(stat, amount)`` /
  :meth:`Wave2State.note` — so an arena/crafting/relic/co-op/
  seasonal/speedrun branch needs a one-line call at its existing
  exactly-once funnel (wave clear, craft, equip, run finish,
  offering claim, PB) and nothing else. Achievements whose
  systems *are* on main (whirlwind multi-kills, affixed-elite
  kills, tutorial completion, finishing runs as each class) are
  hooked directly in ``main.py``.

Like wave 1, every achievement is data — id, name, description,
watched lifetime stat, threshold — and unlocking is a pure,
deterministic function of the stats: same stats, same unlocks,
same (definition) order, no randomness, clock, or gameplay
effect. Loading never raises; writes are atomic and preserve
every other key in the file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from pathlib import Path

# Top-level records-file key this module owns (see module docstring).
WAVE2_KEY = "achievements_wave2"


@dataclass
class Wave2Stats:
    """Lifetime counters wave-2 achievements watch.

    Plain non-negative counts/maxima, validated field by field on
    load. ``best_*`` fields are maxima (deepest arena wave, most
    whirlwind kills in one swing); the rest only ever grow.
    ``classes_finished`` is a distinct count maintained by
    :meth:`Wave2State.note_class_finished`, never incremented
    blindly. Nothing here feeds back into gameplay.
    """

    arena_waves_cleared: int = 0
    best_arena_wave: int = 0
    crafts_made: int = 0
    relics_equipped: int = 0
    coop_runs_finished: int = 0
    seasonal_offerings_claimed: int = 0
    speedrun_pbs: int = 0
    best_speedrun_depth: int = 0
    best_whirlwind_kills: int = 0
    affixed_elite_kills: int = 0
    classes_finished: int = 0
    tutorial_completions: int = 0

    def to_data(self) -> dict[str, int]:
        return {item.name: getattr(self, item.name) for item in fields(self)}

    @classmethod
    def from_data(cls, data: object) -> Wave2Stats:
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
class Wave2Achievement:
    """One unlockable: ``stats.<stat> >= threshold`` earns it.

    ``platform_id`` is the frozen store API name (``ACH_<ID>``,
    matching the steam-prep catalog scheme): append, never rename.
    ``source`` names the system that reports the stat — ``"main"``
    for systems already merged and hooked in ``main.py``, otherwise
    the branch that should call the event hook when it lands. It
    is documentation for the integrator, never read by rules.
    """

    id: str
    name: str
    description: str
    stat: str
    threshold: int
    source: str = "main"

    @property
    def platform_id(self) -> str:
        return f"ACH_{self.id.upper()}"

    @property
    def is_progress(self) -> bool:
        """Threshold > 1 maps to a store progress achievement."""
        return self.threshold > 1

    def progress(self, stats: Wave2Stats) -> int:
        """Current value of the watched stat, capped at the goal."""
        return min(getattr(stats, self.stat), self.threshold)

    def progress_percent(self, stats: Wave2Stats) -> int:
        """Whole-percent progress toward the threshold (0-100)."""
        return self.progress(stats) * 100 // self.threshold

    def is_earned(self, stats: Wave2Stats) -> bool:
        return getattr(stats, self.stat) >= self.threshold

    def describe(self, stats: Wave2Stats, *, unlocked: bool) -> str:
        """One overlay line: marker, name, goal, and progress."""
        marker = "[x]" if unlocked else "[ ]"
        line = f"{marker} {self.name} — {self.description}"
        if self.threshold > 1:
            line += f" ({self.progress(stats)}/{self.threshold})"
        return line


# Definition order is display order and unlock-toast order, so a
# single event earning several achievements always announces them
# the same way. Ids are frozen once shipped (see module docstring).
ACHIEVEMENTS_WAVE2: tuple[Wave2Achievement, ...] = (
    Wave2Achievement(
        "arena_debut", "Arena Debut",
        "Clear your first arena wave.", "arena_waves_cleared", 1,
        source="feat/arena-mode",
    ),
    Wave2Achievement(
        "arena_contender", "Arena Contender",
        "Reach arena wave 5.", "best_arena_wave", 5,
        source="feat/arena-mode",
    ),
    Wave2Achievement(
        "arena_champion", "Arena Champion",
        "Reach arena wave 10.", "best_arena_wave", 10,
        source="feat/arena-mode",
    ),
    Wave2Achievement(
        "first_craft", "Alchemist's Apprentice",
        "Craft your first item.", "crafts_made", 1,
        source="feat/crafting",
    ),
    Wave2Achievement(
        "master_crafter", "Master Crafter",
        "Craft 25 items in total.", "crafts_made", 25,
        source="feat/crafting",
    ),
    Wave2Achievement(
        "first_relic", "Relic Bearer",
        "Equip your first relic.", "relics_equipped", 1,
        source="feat/relics",
    ),
    Wave2Achievement(
        "relic_collector", "Relic Collector",
        "Equip 8 relics in total.", "relics_equipped", 8,
        source="feat/relics",
    ),
    Wave2Achievement(
        "better_together", "Better Together",
        "Finish a co-op run.", "coop_runs_finished", 1,
        source="feat/hotseat",
    ),
    Wave2Achievement(
        "festival_offering", "Festival Offering",
        "Claim a seasonal offering.", "seasonal_offerings_claimed", 1,
        source="feat/seasonal-events",
    ),
    Wave2Achievement(
        "seasoned", "Seasoned",
        "Claim 4 seasonal offerings.", "seasonal_offerings_claimed", 4,
        source="feat/seasonal-events",
    ),
    Wave2Achievement(
        "against_the_clock", "Against the Clock",
        "Set a speedrun personal best.", "speedrun_pbs", 1,
        source="feat/speedrun",
    ),
    Wave2Achievement(
        "swift_descent", "Swift Descent",
        "Set a speedrun split at depth 10.", "best_speedrun_depth", 10,
        source="feat/speedrun",
    ),
    Wave2Achievement(
        "cyclone", "Cyclone",
        "Defeat 3 enemies with one whirlwind.",
        "best_whirlwind_kills", 3,
    ),
    Wave2Achievement(
        "affix_breaker", "Affix Breaker",
        "Defeat 5 affixed elites.", "affixed_elite_kills", 5,
    ),
    Wave2Achievement(
        "three_paths", "Three Paths",
        "Finish a run as each hero class.", "classes_finished", 3,
    ),
    Wave2Achievement(
        "graduate", "Graduate",
        "Complete the guided tutorial.", "tutorial_completions", 1,
    ),
)

ACHIEVEMENTS_WAVE2_BY_ID: dict[str, Wave2Achievement] = {
    achievement.id: achievement for achievement in ACHIEVEMENTS_WAVE2
}

# Frozen store stat names, same scheme as the steam-prep catalog:
# append, never rename. ``best_*`` merge across devices by max,
# the rest by max as well (they only grow), so sync is uniform.
STAT_PLATFORM_IDS_WAVE2: dict[str, str] = {
    item.name: f"STAT_{item.name.upper()}" for item in fields(Wave2Stats)
}

# Stats reported as maxima rather than increments. ``note`` takes
# an explicit mode, but this set lets callers (and tests) check
# which reporting style a stat expects.
MAX_STATS: frozenset[str] = frozenset(
    {"best_arena_wave", "best_speedrun_depth", "best_whirlwind_kills"}
)


@dataclass
class Wave2State:
    """Unlocked ids (in unlock order), stats, and class history."""

    unlocked: list[str] = field(default_factory=list)
    stats: Wave2Stats = field(default_factory=Wave2Stats)
    classes_finished_keys: list[str] = field(default_factory=list)
    # True when stats/unlocks changed since load/last save, so the
    # game persists progress (not just unlocks) without rewriting
    # the records file on every no-op event.
    dirty: bool = field(default=False, repr=False, compare=False)

    def is_unlocked(self, achievement_id: str) -> bool:
        return achievement_id in self.unlocked

    @property
    def unlocked_count(self) -> int:
        return len(self.unlocked)

    def check(self) -> list[Wave2Achievement]:
        """Unlock everything the stats have earned; return the new ones.

        Idempotent and deterministic: already-unlocked achievements
        never re-fire, and newly earned ones come back in
        definition order however the stats got there.
        """
        newly: list[Wave2Achievement] = []
        for achievement in ACHIEVEMENTS_WAVE2:
            if achievement.id in self.unlocked:
                continue
            if achievement.is_earned(self.stats):
                self.unlocked.append(achievement.id)
                newly.append(achievement)
        return newly

    def note(
        self, stat: str, amount: int = 1, *, mode: str = "add"
    ) -> list[Wave2Achievement]:
        """Report an event; return achievements it newly unlocked.

        ``mode="add"`` increments a counter by ``amount``;
        ``mode="max"`` raises a maximum to ``amount`` if higher.
        Unknown stats, non-positive amounts, and unknown modes are
        ignored (returning ``[]``) rather than raising, so a
        reporting system can never crash the game by misreporting.
        ``classes_finished`` is distinct-counted: report it through
        :meth:`note_class_finished`, not here.
        """
        if stat not in STAT_PLATFORM_IDS_WAVE2 or stat == "classes_finished":
            return []
        if not isinstance(amount, int) or isinstance(amount, bool):
            return []
        if amount <= 0:
            return []
        if mode == "add":
            setattr(self.stats, stat, getattr(self.stats, stat) + amount)
        elif mode == "max":
            if amount <= getattr(self.stats, stat):
                return []
            setattr(self.stats, stat, amount)
        else:
            return []
        self.dirty = True
        return self.check()

    def note_class_finished(
        self, hero_class: str
    ) -> list[Wave2Achievement]:
        """Record a finished run's class (distinct-counted)."""
        if not isinstance(hero_class, str) or not hero_class:
            return []
        if hero_class in self.classes_finished_keys:
            return []
        self.classes_finished_keys.append(hero_class)
        self.stats.classes_finished = len(self.classes_finished_keys)
        self.dirty = True
        return self.check()

    def lines(self) -> list[str]:
        """Overlay text: one line per achievement, definition order."""
        return [
            achievement.describe(
                self.stats, unlocked=self.is_unlocked(achievement.id)
            )
            for achievement in ACHIEVEMENTS_WAVE2
        ]

    def summary_line(self) -> str:
        """One-line progress summary for the records overlay."""
        return (
            f"Achievements (wave 2): {self.unlocked_count}/"
            f"{len(ACHIEVEMENTS_WAVE2)} unlocked."
        )

    def to_data(self) -> dict:
        return {
            "unlocked": list(self.unlocked),
            "stats": self.stats.to_data(),
            "classes_finished_keys": list(self.classes_finished_keys),
        }

    @classmethod
    def from_data(cls, data: object) -> Wave2State:
        """State from parsed JSON; unknown ids/invalid parts skipped.

        Duplicate ids collapse to their first occurrence so a
        hand-edited file cannot double-count the unlocked total.
        The distinct class count is recomputed from the stored
        keys, so a hand-edited ``classes_finished`` stat cannot
        inflate it.
        """
        if not isinstance(data, dict):
            return cls()
        unlocked: list[str] = []
        raw_unlocked = data.get("unlocked", [])
        if isinstance(raw_unlocked, list):
            for entry in raw_unlocked:
                if (
                    isinstance(entry, str)
                    and entry in ACHIEVEMENTS_WAVE2_BY_ID
                    and entry not in unlocked
                ):
                    unlocked.append(entry)
        keys: list[str] = []
        raw_keys = data.get("classes_finished_keys", [])
        if isinstance(raw_keys, list):
            for entry in raw_keys:
                if isinstance(entry, str) and entry and entry not in keys:
                    keys.append(entry)
        stats = Wave2Stats.from_data(data.get("stats"))
        stats.classes_finished = len(keys)
        return cls(
            unlocked=unlocked, stats=stats, classes_finished_keys=keys
        )


def unlock_message(achievement: Wave2Achievement) -> str:
    """Log/toast line for a fresh unlock (wave-1 wording)."""
    return (
        f"Achievement unlocked: {achievement.name} — "
        f"{achievement.description}"
    )


def load_wave2(path: Path | None) -> Wave2State:
    """Wave-2 state from the records file; never raises.

    A missing file, a corrupt file (including deeply nested
    JSON), or a records file with no wave-2 section all yield a
    fresh state.
    """
    if path is None:
        return Wave2State()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return Wave2State()
    if not isinstance(data, dict):
        return Wave2State()
    return Wave2State.from_data(data.get(WAVE2_KEY))


def save_wave2(path: Path, state: Wave2State) -> bool:
    """Write the wave-2 section, preserving the rest of the file.

    Best-run records, the base ``"achievements"`` section, and
    any other top-level keys already in the file are kept
    verbatim; a missing/corrupt file is replaced with a fresh
    records wrapper holding just this section. Atomic (temp file,
    then replace); returns False instead of raising when the
    target is unwritable.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        data = {
            "format": "aetherfall-records",
            "version": 1,
            "records": {},
        }
    data[WAVE2_KEY] = state.to_data()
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
