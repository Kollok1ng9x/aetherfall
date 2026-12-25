"""Platform-ready achievement IDs, progress, timestamps, and export.

This is the distribution-prep layer for achievements: it gives every
achievement a frozen platform API name (the string a store backend
such as Steamworks is configured with), derives progress counters
from the lifetime stats, tracks when each achievement unlocked, and
exports the whole picture as one versioned JSON document. There is
deliberately **no platform SDK here** — nothing imports Steamworks,
talks to a network, or needs an app id. A future integration reads
:func:`export_document` (or the ``--export-achievements`` CLI) and
pushes ``platform_id`` unlocks / ``platform_stat_id`` counters to
whatever backend exists then.

The catalog mirrors the in-game achievements (same ids, names,
descriptions, watched stats, and thresholds, in the same order) and
adds the platform fields beside them. The in-game ``id`` is the
stable local key; ``platform_id`` is the stable store key. **Neither
may ever be renamed once shipped** — a rename orphans every unlock
already recorded against the old string, locally and on the store.
New achievements append to the catalog; retired ones stay listed.

State is read from the records file's additive ``"achievements"``
section, exactly as the game writes it, plus one additive key this
module owns::

    {
      "achievements": {
        "unlocked": ["first_blood", "first_descent"],
        "unlocked_at": {"first_blood": "2026-12-19T20:12:46Z"},
        "stats": {"total_kills": 37, "best_depth": 4}
      }
    }

Older files have no ``unlocked_at`` (timestamps export as ``null`` —
an unknown unlock time is never fabricated) and older builds ignore
the extra key. An achievement whose watched stat has reached its
threshold counts as unlocked even if it is missing from
``"unlocked"`` (``unlock_source: "stats"``), so an export taken
between earning and the game's next unlock check still syncs
correctly; ``"recorded"`` means the game itself listed it.

Loading never raises, like the records/history loaders: a missing,
corrupt, or hand-edited file yields whatever valid part it contains
(unknown ids, invalid counters, and unparseable timestamps are
skipped, and the skipped ids are reported for diagnostics).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeGuard

EXPORT_FORMAT = "aetherfall-achievements-export"
EXPORT_VERSION = 1


@dataclass(frozen=True)
class PlatformAchievement:
    """One achievement plus its frozen platform identity.

    ``stat``/``threshold`` define progress exactly as in game:
    ``stats[stat] >= threshold`` earns it. ``hidden`` is the store
    "hidden achievement" flag (description concealed until earned);
    everything currently ships visible.
    """

    id: str
    platform_id: str
    name: str
    description: str
    stat: str
    threshold: int
    hidden: bool = False

    @property
    def is_progress(self) -> bool:
        """Whether stores should show a progress bar for this one.

        Single-step achievements (threshold 1) are plain unlocks;
        anything larger maps to a store progress achievement whose
        current value is the watched counter, capped at the goal.
        """
        return self.threshold > 1

    def progress_current(self, stats: dict[str, int]) -> int:
        """Watched counter value, capped at the threshold."""
        return min(stats.get(self.stat, 0), self.threshold)

    def progress_percent(self, stats: dict[str, int]) -> int:
        """Whole-percent progress toward the threshold (0-100)."""
        return self.progress_current(stats) * 100 // self.threshold

    def is_earned(self, stats: dict[str, int]) -> bool:
        return stats.get(self.stat, 0) >= self.threshold


# Definition order matches the in-game achievement order, so exports
# and store configuration list achievements the way the game does.
# Platform ids are ACH_<ID> and frozen: append, never rename.
CATALOG: tuple[PlatformAchievement, ...] = (
    PlatformAchievement(
        "first_blood", "ACH_FIRST_BLOOD", "First Blood",
        "Defeat your first enemy.", "total_kills", 1,
    ),
    PlatformAchievement(
        "first_descent", "ACH_FIRST_DESCENT", "First Descent",
        "Descend to level 2.", "descents", 1,
    ),
    PlatformAchievement(
        "depth_5", "ACH_DEPTH_5", "Into the Deep",
        "Reach depth 5.", "best_depth", 5,
    ),
    PlatformAchievement(
        "depth_10", "ACH_DEPTH_10", "Abyss Walker",
        "Reach depth 10.", "best_depth", 10,
    ),
    PlatformAchievement(
        "depth_15", "ACH_DEPTH_15", "Heart of Aetherfall",
        "Reach depth 15.", "best_depth", 15,
    ),
    PlatformAchievement(
        "elite_slayer", "ACH_ELITE_SLAYER", "Elite Slayer",
        "Defeat a star-marked elite.", "elite_kills", 1,
    ),
    PlatformAchievement(
        "elite_hunter", "ACH_ELITE_HUNTER", "Elite Hunter",
        "Defeat 10 elites.", "elite_kills", 10,
    ),
    PlatformAchievement(
        "boss_slayer", "ACH_BOSS_SLAYER", "Warden Breaker",
        "Defeat the Aether Warden.", "boss_kills", 1,
    ),
    PlatformAchievement(
        "boss_slayer_3", "ACH_BOSS_SLAYER_3", "Warden's Bane",
        "Defeat the Aether Warden 3 times.", "boss_kills", 3,
    ),
    PlatformAchievement(
        "century", "ACH_CENTURY", "Century",
        "Defeat 100 enemies in total.", "total_kills", 100,
    ),
    PlatformAchievement(
        "rampage", "ACH_RAMPAGE", "Rampage",
        "Defeat 25 enemies in one run.", "best_run_kills", 25,
    ),
    PlatformAchievement(
        "daily_finisher", "ACH_DAILY_FINISHER", "Daily Devotee",
        "Finish a daily run.", "daily_runs_finished", 1,
    ),
    PlatformAchievement(
        "no_potion_floor", "ACH_NO_POTION_FLOOR", "Dry Run",
        "Descend a floor without drinking a potion.",
        "no_potion_floors", 1,
    ),
    PlatformAchievement(
        "floor_cleared", "ACH_FLOOR_CLEARED", "Clean Sweep",
        "Descend after clearing a floor of enemies.",
        "floors_cleared", 1,
    ),
    PlatformAchievement(
        "hard_depth_5", "ACH_HARD_DEPTH_5", "Hard Descent",
        "Reach depth 5 on Hard.", "best_hard_depth", 5,
    ),
    PlatformAchievement(
        "veteran", "ACH_VETERAN", "Veteran",
        "Finish 10 runs.", "runs_finished", 10,
    ),
)

CATALOG_BY_ID: dict[str, PlatformAchievement] = {
    achievement.id: achievement for achievement in CATALOG
}
CATALOG_BY_PLATFORM_ID: dict[str, PlatformAchievement] = {
    achievement.platform_id: achievement for achievement in CATALOG
}

# Lifetime counters achievements watch, with the frozen store stat
# name each one syncs to. ``best_*`` counters are maxima, the rest
# only ever grow; both merge across devices by taking the max.
STAT_PLATFORM_IDS: dict[str, str] = {
    "total_kills": "STAT_TOTAL_KILLS",
    "elite_kills": "STAT_ELITE_KILLS",
    "boss_kills": "STAT_BOSS_KILLS",
    "descents": "STAT_DESCENTS",
    "best_depth": "STAT_BEST_DEPTH",
    "best_hard_depth": "STAT_BEST_HARD_DEPTH",
    "best_run_kills": "STAT_BEST_RUN_KILLS",
    "runs_finished": "STAT_RUNS_FINISHED",
    "daily_runs_finished": "STAT_DAILY_RUNS_FINISHED",
    "no_potion_floors": "STAT_NO_POTION_FLOORS",
    "floors_cleared": "STAT_FLOORS_CLEARED",
}


def normalize_timestamp(value: object) -> str | None:
    """Canonical UTC ISO-8601 (``...Z``, second precision) or None.

    Accepts a :class:`datetime` or an ISO-8601 string. A naive value
    is read as UTC (the game only ever writes UTC); an offset value
    is converted. Anything unparseable yields ``None`` so a
    hand-edited file degrades to "unlock time unknown", never a
    crash and never an invented time.
    """
    moment: datetime | None = None
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str):
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    moment = moment.astimezone(UTC).replace(microsecond=0)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _timestamp_unix(normalized: str) -> int:
    """Epoch seconds for a normalized timestamp (store backends
    commonly want unix time beside the ISO string)."""
    moment = datetime.strptime(normalized, "%Y-%m-%dT%H:%M:%SZ")
    return int(moment.replace(tzinfo=UTC).timestamp())


def _is_counter(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


@dataclass
class AchievementPlatformState:
    """Recorded unlocks, their timestamps, and lifetime counters.

    ``unlocked`` is what the game itself recorded, in unlock order.
    Achievements earned by the counters but not yet recorded still
    count as unlocked for export/sync (see :meth:`unlock_source`);
    they join ``unlocked`` only when the game records them.
    ``ignored_ids`` collects unknown ids skipped while loading, for
    diagnostics — they never reach an export.
    """

    unlocked: list[str] = field(default_factory=list)
    unlocked_at: dict[str, str] = field(default_factory=dict)
    stats: dict[str, int] = field(default_factory=dict)
    ignored_ids: tuple[str, ...] = ()

    def counter(self, stat: str) -> int:
        return self.stats.get(stat, 0)

    def is_recorded(self, achievement_id: str) -> bool:
        return achievement_id in self.unlocked

    def unlock_source(self, achievement: PlatformAchievement) -> str | None:
        """``"recorded"``, ``"stats"`` (earned, unrecorded), or None."""
        if achievement.id in self.unlocked:
            return "recorded"
        if achievement.is_earned(self.stats):
            return "stats"
        return None

    def is_unlocked(self, achievement: PlatformAchievement) -> bool:
        return self.unlock_source(achievement) is not None

    @property
    def unlocked_count(self) -> int:
        return sum(1 for item in CATALOG if self.is_unlocked(item))

    def record_unlocks(
        self,
        achievement_ids: list[str] | tuple[str, ...],
        when: datetime | str | None = None,
    ) -> list[str]:
        """Record fresh unlocks with a timestamp; return the new ids.

        This is the hook the game calls when achievements land: ids
        are appended in the given order, stamped with ``when``
        (default: now, UTC), and already-recorded ids keep their
        original — earliest — timestamp. Unknown ids are ignored.
        An unparseable ``when`` records the unlock without a stamp
        rather than inventing one.
        """
        stamp = normalize_timestamp(when if when is not None else datetime.now(UTC))
        newly: list[str] = []
        for achievement_id in achievement_ids:
            if achievement_id not in CATALOG_BY_ID:
                continue
            if achievement_id in self.unlocked:
                existing = self.unlocked_at.get(achievement_id)
                if stamp is not None and (existing is None or stamp < existing):
                    self.unlocked_at[achievement_id] = stamp
                continue
            self.unlocked.append(achievement_id)
            if stamp is not None:
                self.unlocked_at[achievement_id] = stamp
            newly.append(achievement_id)
        return newly

    @classmethod
    def from_data(cls, data: object) -> AchievementPlatformState:
        """State from parsed JSON; never raises.

        Accepts a whole records file, its ``"achievements"`` section,
        or a previous :func:`export_document` (so an export can be
        re-imported/merged on another machine). Invalid parts are
        skipped field by field.
        """
        if not isinstance(data, dict):
            return cls()
        if data.get("format") == EXPORT_FORMAT:
            return cls._from_export(data)
        section = data.get("achievements", data)
        if not isinstance(section, dict):
            return cls()
        unlocked: list[str] = []
        ignored: list[str] = []
        raw_unlocked = section.get("unlocked", [])
        if isinstance(raw_unlocked, list):
            for entry in raw_unlocked:
                if not isinstance(entry, str):
                    continue
                if entry not in CATALOG_BY_ID:
                    if entry not in ignored:
                        ignored.append(entry)
                elif entry not in unlocked:
                    unlocked.append(entry)
        unlocked_at: dict[str, str] = {}
        raw_stamps = section.get("unlocked_at", {})
        if isinstance(raw_stamps, dict):
            for key, value in raw_stamps.items():
                # A stamp only means something for a recorded unlock;
                # orphan stamps (locked/unknown ids) are dropped.
                if key in unlocked:
                    stamp = normalize_timestamp(value)
                    if stamp is not None:
                        unlocked_at[key] = stamp
        stats: dict[str, int] = {}
        raw_stats = section.get("stats", {})
        if isinstance(raw_stats, dict):
            for key, value in raw_stats.items():
                if isinstance(key, str) and _is_counter(value):
                    stats[key] = value
        return cls(
            unlocked=unlocked,
            unlocked_at=unlocked_at,
            stats=stats,
            ignored_ids=tuple(ignored),
        )

    @classmethod
    def _from_export(cls, data: dict) -> AchievementPlatformState:
        unlocked: list[str] = []
        ignored: list[str] = []
        unlocked_at: dict[str, str] = {}
        entries = data.get("achievements", [])
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict) or not entry.get("unlocked"):
                    continue
                achievement_id = entry.get("id")
                if not isinstance(achievement_id, str):
                    continue
                if achievement_id not in CATALOG_BY_ID:
                    if achievement_id not in ignored:
                        ignored.append(achievement_id)
                    continue
                if achievement_id not in unlocked:
                    unlocked.append(achievement_id)
                stamp = normalize_timestamp(entry.get("unlocked_at"))
                if stamp is not None:
                    existing = unlocked_at.get(achievement_id)
                    if existing is None or stamp < existing:
                        unlocked_at[achievement_id] = stamp
        stats: dict[str, int] = {}
        counters = data.get("counters", {})
        if isinstance(counters, dict):
            for key, value in counters.items():
                # Export counters are {"value": n, ...}; accept a
                # bare number too so hand-trimmed exports still load.
                raw = value.get("value") if isinstance(value, dict) else value
                if isinstance(key, str) and _is_counter(raw):
                    stats[key] = raw
        return cls(
            unlocked=unlocked,
            unlocked_at=unlocked_at,
            stats=stats,
            ignored_ids=tuple(ignored),
        )


def merge_states(
    first: AchievementPlatformState, second: AchievementPlatformState
) -> AchievementPlatformState:
    """Union of two states, as a cross-device sync would compute it.

    Unlocks union (first state's order, then the second's extras),
    each keeping its earliest known timestamp; counters take the
    max (they only grow, and ``best_*`` counters are maxima), so a
    merge can never un-earn or rewind anything.
    """
    unlocked = list(first.unlocked)
    for achievement_id in second.unlocked:
        if achievement_id not in unlocked:
            unlocked.append(achievement_id)
    unlocked_at: dict[str, str] = {}
    for achievement_id in unlocked:
        stamps = [
            state.unlocked_at[achievement_id]
            for state in (first, second)
            if achievement_id in state.unlocked_at
        ]
        if stamps:
            unlocked_at[achievement_id] = min(stamps)
    stats = dict(first.stats)
    for key, value in second.stats.items():
        stats[key] = max(stats.get(key, 0), value)
    ignored = tuple(
        dict.fromkeys([*first.ignored_ids, *second.ignored_ids])
    )
    return AchievementPlatformState(
        unlocked=unlocked,
        unlocked_at=unlocked_at,
        stats=stats,
        ignored_ids=ignored,
    )


def load_achievement_state(path: Path | None) -> AchievementPlatformState:
    """Achievement state from a records (or export) file; never raises."""
    if path is None:
        return AchievementPlatformState()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return AchievementPlatformState()
    return AchievementPlatformState.from_data(data)


def save_achievement_timestamps(
    path: Path, state: AchievementPlatformState
) -> bool:
    """Persist unlock timestamps into the records file, additively.

    Only the ``"achievements"`` section is touched: stats, best-run
    records, and every other key already in the file are preserved
    verbatim, and a missing/corrupt file gains a fresh records
    wrapper. A stamp implies a recorded unlock, so stamped ids are
    unioned into ``unlocked`` (existing order kept) — otherwise the
    stamp would load back as an orphan and be dropped. Stamps
    already in the file win when earlier, so saving can never move
    an unlock time later. Atomic; returns False instead of raising
    when the target is unwritable.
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
    section = data.get("achievements")
    if not isinstance(section, dict):
        section = {}
        data["achievements"] = section
    existing = section.get("unlocked_at")
    merged: dict[str, str] = {}
    if isinstance(existing, dict):
        for key, value in existing.items():
            stamp = normalize_timestamp(value)
            if isinstance(key, str) and stamp is not None:
                merged[key] = stamp
    for key, stamp in state.unlocked_at.items():
        if key not in merged or stamp < merged[key]:
            merged[key] = stamp
    section["unlocked_at"] = merged
    recorded = section.get("unlocked")
    unlocked = (
        [entry for entry in recorded if isinstance(entry, str)]
        if isinstance(recorded, list)
        else []
    )
    for achievement_id in state.unlocked:
        if achievement_id in merged and achievement_id not in unlocked:
            unlocked.append(achievement_id)
    for achievement_id in merged:
        if achievement_id not in unlocked:
            unlocked.append(achievement_id)
    section["unlocked"] = unlocked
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


def steam_manifest() -> list[dict]:
    """Store-configuration manifest: one entry per achievement.

    This is the checklist a Steamworks (or similar) backend is
    configured from — API name, display text, hidden flag, and for
    progress achievements the stat API name and goal a progress bar
    binds to. Pure data; configuring a store stays a manual,
    reviewed step outside the game.
    """
    manifest = []
    for achievement in CATALOG:
        manifest.append(
            {
                "api_name": achievement.platform_id,
                "display_name": achievement.name,
                "description": achievement.description,
                "hidden": achievement.hidden,
                "progress_stat_api_name": (
                    STAT_PLATFORM_IDS[achievement.stat]
                    if achievement.is_progress
                    else None
                ),
                "progress_max": (
                    achievement.threshold if achievement.is_progress else None
                ),
            }
        )
    return manifest


def export_document(
    state: AchievementPlatformState,
    *,
    exported_at: datetime | str | None = None,
    game_version: str | None = None,
) -> dict:
    """The versioned export document for ``state`` (pure, JSON-ready).

    Deterministic for a given state and ``exported_at``: catalog
    order for achievements, sorted counters, canonical timestamps.
    Unknown unlock times export as ``null`` — never fabricated.
    """
    stamp = normalize_timestamp(
        exported_at if exported_at is not None else datetime.now(UTC)
    )
    achievements = []
    for achievement in CATALOG:
        source = state.unlock_source(achievement)
        unlocked_at = (
            state.unlocked_at.get(achievement.id)
            if source == "recorded"
            else None
        )
        achievements.append(
            {
                "id": achievement.id,
                "platform_id": achievement.platform_id,
                "name": achievement.name,
                "description": achievement.description,
                "hidden": achievement.hidden,
                "stat": achievement.stat,
                "platform_stat_id": STAT_PLATFORM_IDS[achievement.stat],
                "progress": {
                    "current": achievement.progress_current(state.stats),
                    "target": achievement.threshold,
                    "percent": achievement.progress_percent(state.stats),
                    "is_progress": achievement.is_progress,
                },
                "unlocked": source is not None,
                "unlock_source": source,
                "unlocked_at": unlocked_at,
                "unlocked_at_unix": (
                    _timestamp_unix(unlocked_at)
                    if unlocked_at is not None
                    else None
                ),
            }
        )
    unlocked_count = state.unlocked_count
    counters = {
        stat: {
            "value": state.counter(stat),
            "platform_stat_id": STAT_PLATFORM_IDS.get(stat),
        }
        for stat in sorted({*STAT_PLATFORM_IDS, *state.stats})
    }
    return {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "exported_at": stamp,
        "game": {"name": "Aetherfall", "version": game_version},
        "summary": {
            "total": len(CATALOG),
            "unlocked": unlocked_count,
            "locked": len(CATALOG) - unlocked_count,
            "percent_unlocked": unlocked_count * 100 // len(CATALOG),
        },
        "counters": counters,
        "achievements": achievements,
        "platform": {"steam": {"achievements": steam_manifest()}},
    }


def export_json(
    state: AchievementPlatformState,
    *,
    exported_at: datetime | str | None = None,
    game_version: str | None = None,
) -> str:
    """The export document as indented JSON text, newline-terminated."""
    document = export_document(
        state, exported_at=exported_at, game_version=game_version
    )
    return json.dumps(document, indent=2) + "\n"


def write_export(
    path: Path,
    state: AchievementPlatformState,
    *,
    exported_at: datetime | str | None = None,
    game_version: str | None = None,
) -> bool:
    """Write the export JSON to ``path`` atomically; False on failure."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            export_json(
                state, exported_at=exported_at, game_version=game_version
            ),
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError:
        return False
    return True
