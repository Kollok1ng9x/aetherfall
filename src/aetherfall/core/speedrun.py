"""Optional speedrun timer, per-depth splits, and PB records.

Presentation/records only: nothing here is read by generation,
spawns, combat, or any other rule, and the same seed plays the
same dungeon with the timer on or off. The clock is injected
(``now`` arguments, seconds from any monotonic source) so the
whole module is deterministic under test.

The timer pauses while the run-start menu, the tutorial, or any
overlay is open (the front end drives :meth:`SpeedrunTimer.pause`
/ :meth:`SpeedrunTimer.resume`), so reading help or the splits
themselves never costs time. Death finishes the timer.

Personal bests are the fastest *arrival* time at each depth,
kept per difficulty + hero class in ``~/.aetherfall/speedrun.json``
(or ``$AETHERFALL_SPEEDRUN``) as plain JSON::

    {"format": "aetherfall-speedrun", "version": 1,
     "pbs": {"normal:wanderer": {"2": 83.4, "3": 171.0}}}

Loading never raises (missing/corrupt/hand-edited files yield
whatever valid entries they contain); writes are atomic and only
happen when a split actually beats the stored PB.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

SPEEDRUN_FORMAT = "aetherfall-speedrun"
SPEEDRUN_VERSION = 1
# Sanity caps for hand-edited/corrupt data: a week of seconds and
# a depth no real run reaches. Values beyond them are rejected,
# never clamped into a fake PB.
MAX_ELAPSED_SECONDS = 7 * 24 * 60 * 60
MAX_SPLIT_DEPTH = 999


def _valid_elapsed(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    seconds = float(value)
    if not math.isfinite(seconds) or not 0 <= seconds <= MAX_ELAPSED_SECONDS:
        return None
    return seconds


def format_duration(seconds: float | None) -> str:
    """``83.45`` -> ``"1:23.4"``; hours appear only when needed."""
    if seconds is None:
        return "--:--.-"
    total_tenths = round(max(0.0, seconds) * 10)
    tenths = total_tenths % 10
    total_seconds = total_tenths // 10
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}.{tenths}"
    return f"{minutes}:{secs:02d}.{tenths}"


def format_delta(seconds: float | None) -> str:
    """Signed split delta vs PB: ``-2.3`` ahead, ``+4.0`` behind."""
    if seconds is None:
        return "—"
    sign = "-" if seconds < 0 else "+"
    return f"{sign}{format_duration(abs(seconds))}"


@dataclass(frozen=True)
class Split:
    """Arrival at ``depth``: total elapsed and this floor's segment."""

    depth: int
    elapsed: float
    segment: float


@dataclass
class SpeedrunTimer:
    """Accumulating timer with pause/resume and depth splits."""

    accumulated: float = 0.0
    running_since: float | None = None
    splits: list[Split] = field(default_factory=list)
    finished: bool = False

    @property
    def running(self) -> bool:
        return self.running_since is not None

    def start(self, now: float) -> None:
        """Reset to zero and start running (a fresh run begins)."""
        self.accumulated = 0.0
        self.splits = []
        self.finished = False
        self.running_since = now

    def pause(self, now: float) -> None:
        if self.running_since is not None:
            self.accumulated += max(0.0, now - self.running_since)
            self.running_since = None

    def resume(self, now: float) -> None:
        if self.running_since is None and not self.finished:
            self.running_since = now

    def finish(self, now: float) -> float:
        """Stop for good (death); returns the final elapsed time."""
        self.pause(now)
        self.finished = True
        return self.accumulated

    def elapsed(self, now: float) -> float:
        if self.running_since is None:
            return self.accumulated
        return self.accumulated + max(0.0, now - self.running_since)

    def record_split(self, depth: int, now: float) -> Split | None:
        """Note arrival at ``depth``; duplicates/out-of-order ignored."""
        if depth < 2 or depth > MAX_SPLIT_DEPTH or self.finished:
            return None
        if self.splits and depth <= self.splits[-1].depth:
            return None
        total = self.elapsed(now)
        previous = self.splits[-1].elapsed if self.splits else 0.0
        split = Split(depth=depth, elapsed=total, segment=total - previous)
        self.splits.append(split)
        return split

    def to_data(self, now: float) -> dict:
        """Save snapshot; reading the clock never mutates the timer."""
        return {
            "elapsed": round(self.elapsed(now), 3),
            "finished": self.finished,
            "splits": [
                [split.depth, round(split.elapsed, 3)]
                for split in self.splits
            ],
        }


def timer_from_data(data: object) -> SpeedrunTimer:
    """Rebuild a paused timer from :meth:`SpeedrunTimer.to_data`.

    Raises ValueError with a readable reason for corrupt data;
    the caller (save loading) turns that into a SaveError. A
    missing/``None`` value is an old save: a fresh zeroed timer.
    """
    if data is None:
        return SpeedrunTimer()
    if not isinstance(data, dict):
        raise ValueError(  # noqa: TRY004 - caller maps to SaveError
            "Save field 'speedrun' must be an object."
        )
    elapsed = _valid_elapsed(data.get("elapsed", 0))
    if elapsed is None:
        raise ValueError(
            "Save field 'speedrun.elapsed' must be a sane number "
            "of seconds."
        )
    finished = data.get("finished", False)
    if not isinstance(finished, bool):
        raise ValueError(  # noqa: TRY004 - caller maps to SaveError
            "Save field 'speedrun.finished' must be true or false."
        )
    raw_splits = data.get("splits", [])
    if not isinstance(raw_splits, list) or len(raw_splits) > MAX_SPLIT_DEPTH:
        raise ValueError("Save field 'speedrun.splits' must be a list.")
    splits: list[Split] = []
    previous_depth = 1
    previous_elapsed = 0.0
    for index, entry in enumerate(raw_splits):
        if not (isinstance(entry, list) and len(entry) == 2):
            raise ValueError(
                f"Save field 'speedrun.splits[{index}]' must be "
                "[depth, seconds]."
            )
        depth, split_elapsed = entry
        if (
            isinstance(depth, bool)
            or not isinstance(depth, int)
            or not previous_depth < depth <= MAX_SPLIT_DEPTH
        ):
            raise ValueError(
                f"Save field 'speedrun.splits[{index}]' has an "
                "impossible depth."
            )
        valid = _valid_elapsed(split_elapsed)
        if valid is None or valid < previous_elapsed or valid > elapsed:
            raise ValueError(
                f"Save field 'speedrun.splits[{index}]' has an "
                "impossible time."
            )
        splits.append(
            Split(
                depth=depth,
                elapsed=valid,
                segment=valid - previous_elapsed,
            )
        )
        previous_depth = depth
        previous_elapsed = valid
    return SpeedrunTimer(
        accumulated=elapsed, splits=splits, finished=finished
    )


def pb_key(difficulty: str, hero_class: str) -> str:
    """PB table key: one table per difficulty + hero class."""
    return f"{difficulty}:{hero_class}"


def default_speedrun_path() -> Path:
    override = os.environ.get("AETHERFALL_SPEEDRUN")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "speedrun.json"


def _pbs_from_data(data: object) -> dict[str, dict[int, float]]:
    if not isinstance(data, dict):
        return {}
    raw = data.get("pbs")
    if not isinstance(raw, dict):
        return {}
    pbs: dict[str, dict[int, float]] = {}
    for key, table in raw.items():
        if not isinstance(key, str) or not isinstance(table, dict):
            continue
        cleaned: dict[int, float] = {}
        for depth_text, seconds in table.items():
            try:
                depth = int(depth_text)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            valid = _valid_elapsed(seconds)
            if 2 <= depth <= MAX_SPLIT_DEPTH and valid is not None:
                cleaned[depth] = valid
        if cleaned:
            pbs[key] = cleaned
    return pbs


def load_pbs(path: Path | None = None) -> dict[str, dict[int, float]]:
    """All PB tables; missing/corrupt files yield ``{}``. Never raises."""
    target = path if path is not None else default_speedrun_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return _pbs_from_data(data)


@dataclass(frozen=True)
class PbUpdate:
    is_new_pb: bool
    previous: float | None
    saved: bool


def update_pb(
    path: Path, key: str, depth: int, elapsed: float
) -> PbUpdate:
    """Offer one split to the PB file; writes only on a new PB.

    The file is re-read first so another run's PBs (or a hand
    edit) are preserved; an unwritable target reports
    ``saved=False`` instead of crashing the descend.
    """
    valid = _valid_elapsed(elapsed)
    if valid is None or not 2 <= depth <= MAX_SPLIT_DEPTH:
        return PbUpdate(is_new_pb=False, previous=None, saved=False)
    pbs = load_pbs(path)
    previous = pbs.get(key, {}).get(depth)
    if previous is not None and valid >= previous:
        return PbUpdate(is_new_pb=False, previous=previous, saved=True)
    pbs.setdefault(key, {})[depth] = round(valid, 3)
    payload = {
        "format": SPEEDRUN_FORMAT,
        "version": SPEEDRUN_VERSION,
        "pbs": {
            table_key: {
                str(table_depth): seconds
                for table_depth, seconds in sorted(table.items())
            }
            for table_key, table in sorted(pbs.items())
        },
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(path)
    except OSError:
        return PbUpdate(is_new_pb=True, previous=previous, saved=False)
    return PbUpdate(is_new_pb=True, previous=previous, saved=True)
