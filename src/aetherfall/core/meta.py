"""Meta-progression: lifetime profile stats and starting perks.

Finished runs feed a small lifetime profile (runs, kills, turns,
deepest depth, and per-difficulty / per-class run counts) kept in
``~/.aetherfall/profile.json`` (or ``$AETHERFALL_PROFILE``), beside
the best-run records and past-runs history. Crossing a lifetime
threshold unlocks a *starting perk*: one small, deliberately
conservative bonus (an extra potion, a few arrows, +2 max HP...)
chosen before a run starts.

Balance contract, so perks can never snowball a run:

* Exactly **one** perk may be selected at a time — perks never
  stack, and every perk is a one-off starting nudge, not a
  permanent stat ladder.
* Perks are **optional**: selecting "off" (or ``--no-meta-perks``)
  plays the classic game, byte for byte.
* Generation, spawns, enemy scaling, and difficulty numbers never
  depend on the profile: the same seed is the same dungeon with
  or without a perk; only the hero who enters it differs, exactly
  like hero classes.
* Unlocks are a pure function of lifetime totals (plus any unlock
  already stored, so raising a threshold later never re-locks a
  perk a player earned).

The profile file is additive and independent: older installs have
no ``profile.json``, so the first load *derives* a starting
profile from the past-runs history and best records already on
disk (history is capped, so derived totals are a floor, not an
exact lifetime count) and the first finished run or perk change
persists it. Loading never raises — a missing, corrupt, or
hand-edited file yields whatever valid fields it contains — and
writes are atomic (temp file, then replace), like records.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from aetherfall.core.difficulty import DIFFICULTIES
from aetherfall.core.hero_classes import HERO_CLASSES
from aetherfall.core.records import BestRecord, PastRun

PROFILE_FORMAT = "aetherfall-profile"
PROFILE_VERSION = 1


@dataclass(frozen=True)
class Perk:
    """One unlockable starting bonus (exactly one may be active)."""

    key: str
    label: str
    description: str
    # Lifetime metric that unlocks it: "runs", "kills", or "deepest".
    metric: str
    threshold: int
    # The bonus itself; at most one family is non-zero per perk.
    item_key: str = ""
    item_count: int = 0
    max_hp_bonus: int = 0
    attack_bonus: int = 0
    stun_immunity: int = 0

    @property
    def requirement_text(self) -> str:
        """Human wording for the unlock threshold."""
        if self.metric == "runs":
            word = "run" if self.threshold == 1 else "runs"
            return f"finish {self.threshold} {word}"
        if self.metric == "kills":
            return f"defeat {self.threshold} enemies in total"
        return f"reach depth {self.threshold}"


# Menu/profile order. Thresholds are first guesses sized so the
# first perk lands after the very first fall and the last is a
# long-term goal; every bonus is smaller than a class trait.
PERKS: dict[str, Perk] = {
    "trail_rations": Perk(
        key="trail_rations",
        label="Trail Rations",
        description="Start with +1 health potion.",
        metric="runs",
        threshold=1,
        item_key="health_potion",
        item_count=1,
    ),
    "sturdy_frame": Perk(
        key="sturdy_frame",
        label="Sturdy Frame",
        description="Start with +2 max HP.",
        metric="deepest",
        threshold=3,
        max_hp_bonus=2,
    ),
    "deep_quiver": Perk(
        key="deep_quiver",
        label="Deep Quiver",
        description="Start with +6 arrows.",
        metric="kills",
        threshold=25,
        item_key="arrows",
        item_count=6,
    ),
    "smoke_pouch": Perk(
        key="smoke_pouch",
        label="Smoke Pouch",
        description="Start with +1 smoke bomb.",
        metric="runs",
        threshold=5,
        item_key="smoke_bomb",
        item_count=1,
    ),
    "keen_edge": Perk(
        key="keen_edge",
        label="Keen Edge",
        description="Start with +1 melee attack.",
        metric="deepest",
        threshold=5,
        attack_bonus=1,
    ),
    "ward_charm": Perk(
        key="ward_charm",
        label="Ward Charm",
        description="Start steadied: first stun/freeze fails.",
        metric="kills",
        threshold=100,
        stun_immunity=1,
    ),
}
PERK_ORDER = tuple(PERKS)


@dataclass(frozen=True)
class ProfileStats:
    """Lifetime totals plus the player's perk selection.

    ``unlocked`` stores every perk ever earned (so a future
    threshold change cannot re-lock one); ``selected_perk`` is
    the one chosen for the next run, and ``perks_enabled`` is
    the master toggle — off keeps the selection remembered but
    inactive, which is the classic game.
    """

    runs: int = 0
    kills: int = 0
    turns: int = 0
    deepest: int = 0
    difficulty_runs: dict[str, int] = field(default_factory=dict)
    class_runs: dict[str, int] = field(default_factory=dict)
    unlocked: tuple[str, ...] = ()
    selected_perk: str | None = None
    perks_enabled: bool = True

    def __post_init__(self) -> None:
        # Canonical form: stored unlocks always include earned
        # ones (in profile order), and a locked selection is
        # cleared, so equality and persistence never depend on
        # which path built the profile.
        known = set(self.unlocked) | set(earned_perks(self))
        object.__setattr__(
            self,
            "unlocked",
            tuple(key for key in PERK_ORDER if key in known),
        )
        if self.selected_perk is not None and (
            self.selected_perk not in self.unlocked
        ):
            object.__setattr__(self, "selected_perk", None)

    def metric_value(self, metric: str) -> int:
        if metric == "runs":
            return self.runs
        if metric == "kills":
            return self.kills
        return self.deepest


def earned_perks(profile: ProfileStats) -> tuple[str, ...]:
    """Perks the lifetime totals have earned, in profile order."""
    return tuple(
        key
        for key in PERK_ORDER
        if profile.metric_value(PERKS[key].metric) >= PERKS[key].threshold
    )


def unlocked_perks(profile: ProfileStats) -> tuple[str, ...]:
    """Stored unlocks union earned ones, in profile order."""
    known = set(profile.unlocked) | set(earned_perks(profile))
    return tuple(key for key in PERK_ORDER if key in known)


def is_unlocked(profile: ProfileStats, key: str) -> bool:
    return key in unlocked_perks(profile)


def active_perk(profile: ProfileStats) -> Perk | None:
    """The perk a new run would start with, or None when off."""
    if not profile.perks_enabled or profile.selected_perk is None:
        return None
    if not is_unlocked(profile, profile.selected_perk):
        return None
    return PERKS[profile.selected_perk]


def perk_progress(profile: ProfileStats, key: str) -> tuple[int, int]:
    """(current, threshold) toward one perk, current capped."""
    perk = PERKS[key]
    return (
        min(profile.metric_value(perk.metric), perk.threshold),
        perk.threshold,
    )


def with_run(
    profile: ProfileStats,
    *,
    depth: int,
    kills: int,
    turns: int = 0,
    difficulty: str | None = None,
    hero_class: str | None = None,
) -> tuple[ProfileStats, tuple[str, ...]]:
    """Fold one finished run into the profile.

    Returns the new profile and the perks this run newly
    unlocked (empty when none), so the death summary can name
    them. Pure and deterministic: the same profile and run
    always produce the same result.
    """
    before = set(unlocked_perks(profile))
    difficulty_runs = dict(profile.difficulty_runs)
    if difficulty in DIFFICULTIES:
        difficulty_runs[difficulty] = difficulty_runs.get(difficulty, 0) + 1
    class_runs = dict(profile.class_runs)
    if hero_class in HERO_CLASSES:
        class_runs[hero_class] = class_runs.get(hero_class, 0) + 1
    updated = replace(
        profile,
        runs=profile.runs + 1,
        kills=profile.kills + max(0, kills),
        turns=profile.turns + max(0, turns),
        deepest=max(profile.deepest, depth),
        difficulty_runs=difficulty_runs,
        class_runs=class_runs,
    )
    unlocked = unlocked_perks(updated)
    updated = replace(updated, unlocked=unlocked)
    newly = tuple(key for key in unlocked if key not in before)
    return updated, newly


def select_perk(
    profile: ProfileStats, key: str | None
) -> ProfileStats | None:
    """Select ``key`` for the next run (None = off).

    Selecting a perk also enables perks; selecting off keeps
    the master toggle state but clears the choice. Returns
    None when ``key`` is unknown or still locked, so callers
    can report it instead of silently changing nothing.
    """
    if key is None:
        return replace(profile, selected_perk=None)
    if key not in PERKS or not is_unlocked(profile, key):
        return None
    return replace(
        profile,
        selected_perk=key,
        perks_enabled=True,
        unlocked=unlocked_perks(profile),
    )


def set_perks_enabled(
    profile: ProfileStats, enabled: bool
) -> ProfileStats:
    """Flip the master toggle, remembering the selection."""
    return replace(profile, perks_enabled=bool(enabled))


def apply_perk_to_inventory(
    perk: Perk | None, inventory: dict[str, int]
) -> dict[str, int]:
    """A copy of ``inventory`` with the perk's item added."""
    result = dict(inventory)
    if perk is not None and perk.item_key and perk.item_count:
        result[perk.item_key] = result.get(perk.item_key, 0) + perk.item_count
    return result


def derive_profile(
    records: dict[str, BestRecord],
    history: list[PastRun],
) -> ProfileStats:
    """Starting profile from pre-meta records/history on disk.

    History is capped at twenty runs, so derived runs/kills/
    turns are a floor; deepest also considers the best records,
    which are never capped. A records file with no history
    still proves at least one finished run.
    """
    difficulty_runs: dict[str, int] = {}
    class_runs: dict[str, int] = {}
    for run in history:
        difficulty_runs[run.difficulty] = (
            difficulty_runs.get(run.difficulty, 0) + 1
        )
        class_runs[run.hero_class] = class_runs.get(run.hero_class, 0) + 1
    deepest = max(
        [run.depth for run in history]
        + [record.depth for record in records.values()]
        + [0]
    )
    profile = ProfileStats(
        runs=max(len(history), 1 if records else 0),
        kills=sum(run.kills for run in history),
        turns=sum(run.turns for run in history),
        deepest=deepest,
        difficulty_runs=difficulty_runs,
        class_runs=class_runs,
    )
    return replace(profile, unlocked=unlocked_perks(profile))


def default_profile_path() -> Path:
    """Where the lifetime profile lives, beside the records."""
    override = os.environ.get("AETHERFALL_PROFILE")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "profile.json"


def _non_negative_int(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return max(0, value)
    return 0


def _counts_from_data(data: object, valid: dict) -> dict[str, int]:
    if not isinstance(data, dict):
        return {}
    return {
        key: _non_negative_int(count)
        for key, count in data.items()
        if key in valid and _non_negative_int(count) > 0
    }


def profile_from_data(data: object) -> ProfileStats | None:
    """Parse a profile mapping; None when it is not one at all.

    Individual bad fields degrade to zero/empty (like records),
    unknown perk keys are dropped, and a selection that is not
    unlocked is cleared rather than honoured.
    """
    if not isinstance(data, dict):
        return None
    entries = data.get("profile", data)
    if not isinstance(entries, dict):
        return None
    unlocked_raw = entries.get("unlocked", [])
    unlocked = (
        tuple(
            key
            for key in PERK_ORDER
            if isinstance(unlocked_raw, list) and key in unlocked_raw
        )
    )
    selected = entries.get("selected_perk")
    if selected not in PERKS:
        selected = None
    enabled = entries.get("perks_enabled", True)
    profile = ProfileStats(
        runs=_non_negative_int(entries.get("runs")),
        kills=_non_negative_int(entries.get("kills")),
        turns=_non_negative_int(entries.get("turns")),
        deepest=_non_negative_int(entries.get("deepest")),
        difficulty_runs=_counts_from_data(
            entries.get("difficulty_runs"), DIFFICULTIES
        ),
        class_runs=_counts_from_data(entries.get("class_runs"), HERO_CLASSES),
        unlocked=unlocked,
        selected_perk=selected,
        perks_enabled=enabled if isinstance(enabled, bool) else True,
    )
    profile = replace(profile, unlocked=unlocked_perks(profile))
    if profile.selected_perk is not None and not is_unlocked(
        profile, profile.selected_perk
    ):
        profile = replace(profile, selected_perk=None)
    return profile


def profile_to_data(profile: ProfileStats) -> dict:
    return {
        "format": PROFILE_FORMAT,
        "version": PROFILE_VERSION,
        "profile": {
            "runs": profile.runs,
            "kills": profile.kills,
            "turns": profile.turns,
            "deepest": profile.deepest,
            "difficulty_runs": dict(sorted(profile.difficulty_runs.items())),
            "class_runs": dict(sorted(profile.class_runs.items())),
            "unlocked": list(unlocked_perks(profile)),
            "selected_perk": profile.selected_perk,
            "perks_enabled": profile.perks_enabled,
        },
    }


def load_profile(
    path: Path | None = None,
    *,
    records: dict[str, BestRecord] | None = None,
    history: list[PastRun] | None = None,
) -> ProfileStats:
    """Lifetime profile; missing/corrupt data derives or empties.

    When no usable profile file exists, the profile is derived
    from ``records``/``history`` when given (pre-meta installs),
    so earned perks are available immediately. Never raises.
    """
    target = path if path is not None else default_profile_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        data = None
    profile = profile_from_data(data)
    if profile is not None:
        return profile
    return derive_profile(records or {}, history or [])


def save_profile(path: Path, profile: ProfileStats) -> bool:
    """Persist the profile atomically; False when unwritable."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(profile_to_data(profile), indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError:
        return False
    return True
