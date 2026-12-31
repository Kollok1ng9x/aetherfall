"""Run replay recording: seed + difficulty + canonical inputs.

A finished run is saved as plain, inspectable JSON under
``~/.aetherfall/replays/`` (or the directory named by
``$AETHERFALL_REPLAYS``)::

    {
      "format": "aetherfall-replay",
      "version": 1,
      "game_version": "0.23.0",
      "seed": 1234,
      "difficulty": "normal",
      "daily": false,
      "weekly": false,
      "date": "2026-12-19",
      "actions": ["move_right", "wait", "heal"],
      "result": {
        "outcome": "fallen", "depth": 3, "kills": 9, "turns": 87,
        "hero_hp": 0, "hero_position": [12, 7]
      }
    }

Only canonical gameplay action names are recorded — never raw key
codes — so a replay plays back identically whatever the player's
keybindings are, and presentation-only inputs (overlays, palette,
mute, fullscreen, ...) are omitted because they cannot change the
run. Gameplay is deterministic for a given seed + difficulty (every
RNG derives from the seed, including blink), so feeding the actions
back through the same input dispatch reproduces the run exactly;
``result`` is the recorded end state a headless verification
(``aetherfall --replay FILE``) checks the playback against.

Loading is strict but readable: a corrupt, truncated, or
hand-mangled file raises :class:`ReplayError` with a plain message
instead of crashing, and size/action caps keep a hostile file from
forcing unbounded work. Unknown extra fields are ignored so a
future format addition stays readable here.
"""

from __future__ import annotations

import datetime
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from aetherfall.core.difficulty import DIFFICULTIES

REPLAY_FORMAT = "aetherfall-replay"
REPLAY_VERSION = 1

# Canonical actions that can change run state, in keybindings order.
# Targeting/cancel are free but change which enemy a shot hits, so
# they are recorded too; overlays and display/sound toggles are not.
REPLAY_ACTIONS = (
    "move_up",
    "move_down",
    "move_left",
    "move_right",
    "target",
    "shoot",
    "stun",
    "frost",
    "smoke",
    "heal",
    "regen",
    "blink",
    "disarm",
    "wait",
    "descend",
    "cancel",
)
_REPLAY_ACTION_SET = frozenset(REPLAY_ACTIONS)

REPLAY_OUTCOMES = ("fallen", "alive")

# Generous caps: a real run is a few thousand inputs at most, so
# these only stop hostile or accidental giant files.
MAX_REPLAY_BYTES = 8 * 1024 * 1024
MAX_REPLAY_ACTIONS = 1_000_000


class ReplayError(ValueError):
    """A replay file that cannot be loaded or trusted."""


def default_replay_dir() -> Path:
    """Where finished-run replays live, overridable for tests."""
    override = os.environ.get("AETHERFALL_REPLAYS")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "replays"


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class ReplayResult:
    """End state a replay playback is verified against."""

    outcome: str
    depth: int
    kills: int
    turns: int
    hero_hp: int
    hero_position: tuple[int, int]

    def to_data(self) -> dict:
        return {
            "outcome": self.outcome,
            "depth": self.depth,
            "kills": self.kills,
            "turns": self.turns,
            "hero_hp": self.hero_hp,
            "hero_position": list(self.hero_position),
        }

    def describe(self) -> str:
        kill_word = "kill" if self.kills == 1 else "kills"
        turn_word = "turn" if self.turns == 1 else "turns"
        return (
            f"depth {self.depth}, {self.kills} {kill_word}, "
            f"{self.turns} {turn_word}, hero HP {self.hero_hp} "
            f"at {self.hero_position}, {self.outcome}"
        )


@dataclass(frozen=True)
class Replay:
    """One recorded run: everything needed to reproduce it."""

    seed: int
    difficulty: str
    actions: tuple[str, ...] = ()
    daily: bool = False
    game_version: str = ""
    date: str = ""
    result: ReplayResult | None = None
    # Additive: replays written before the weekly challenge load
    # as the non-weekly runs they were.
    weekly: bool = False

    def to_data(self) -> dict:
        data: dict = {
            "format": REPLAY_FORMAT,
            "version": REPLAY_VERSION,
            "game_version": self.game_version,
            "seed": self.seed,
            "difficulty": self.difficulty,
            "daily": self.daily,
            "weekly": self.weekly,
            "date": self.date,
            "actions": list(self.actions),
        }
        if self.result is not None:
            data["result"] = self.result.to_data()
        return data


@dataclass
class ReplayRecorder:
    """Collects canonical inputs for the run in progress."""

    seed: int
    difficulty: str
    daily: bool = False
    weekly: bool = False
    game_version: str = ""
    actions: list[str] = field(default_factory=list)

    def record(self, action: str) -> bool:
        """Note one input; presentation-only actions are ignored."""
        if action not in _REPLAY_ACTION_SET:
            return False
        self.actions.append(action)
        return True

    def to_replay(
        self,
        result: ReplayResult | None = None,
        *,
        date: str | None = None,
    ) -> Replay:
        return Replay(
            seed=self.seed,
            difficulty=self.difficulty,
            actions=tuple(self.actions),
            daily=self.daily,
            weekly=self.weekly,
            game_version=self.game_version,
            date=(
                date
                if date is not None
                else datetime.date.today().isoformat()
            ),
            result=result,
        )


def _result_from_data(data: object) -> ReplayResult:
    if not isinstance(data, dict):
        raise ReplayError("Replay result must be a JSON object.")
    outcome = data.get("outcome")
    if outcome not in REPLAY_OUTCOMES:
        raise ReplayError(f"Unknown replay outcome {outcome!r}.")
    values: dict[str, int] = {}
    for key, minimum in (
        ("depth", 1),
        ("kills", 0),
        ("turns", 0),
        ("hero_hp", 0),
    ):
        value = data.get(key)
        if not _is_int(value) or value < minimum:  # type: ignore[operator]
            raise ReplayError(
                f"Replay result {key!r} must be a whole number "
                f">= {minimum}."
            )
        values[key] = value  # type: ignore[assignment]
    position = data.get("hero_position")
    if (
        not isinstance(position, list)
        or len(position) != 2
        or not all(_is_int(part) for part in position)
    ):
        raise ReplayError(
            "Replay result 'hero_position' must be [x, y] whole numbers."
        )
    return ReplayResult(
        outcome=outcome,  # type: ignore[arg-type]
        depth=values["depth"],
        kills=values["kills"],
        turns=values["turns"],
        hero_hp=values["hero_hp"],
        hero_position=(position[0], position[1]),
    )


def replay_from_data(data: object) -> Replay:
    """Validate decoded JSON into a :class:`Replay` or raise."""
    if not isinstance(data, dict):
        raise ReplayError("Replay file must contain a JSON object.")
    if data.get("format") != REPLAY_FORMAT:
        raise ReplayError("Not an Aetherfall replay file.")
    version = data.get("version")
    if not _is_int(version) or version != REPLAY_VERSION:
        raise ReplayError(
            f"Unsupported replay version {version!r}; "
            f"this build reads version {REPLAY_VERSION}."
        )
    seed = data.get("seed")
    if not _is_int(seed):
        raise ReplayError("Replay seed must be a whole number.")
    difficulty = data.get("difficulty")
    if difficulty not in DIFFICULTIES:
        raise ReplayError(f"Unknown replay difficulty {difficulty!r}.")
    daily = data.get("daily", False)
    if not isinstance(daily, bool):
        raise ReplayError("Replay 'daily' must be true or false.")
    weekly = data.get("weekly", False)
    if not isinstance(weekly, bool):
        raise ReplayError("Replay 'weekly' must be true or false.")
    game_version = data.get("game_version", "")
    if not isinstance(game_version, str):
        raise ReplayError("Replay 'game_version' must be text.")
    date = data.get("date", "")
    if not isinstance(date, str):
        raise ReplayError("Replay 'date' must be text.")
    if date:
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            raise ReplayError(
                f"Replay date {date!r} is not a calendar date."
            ) from None
    actions = data.get("actions")
    if not isinstance(actions, list):
        raise ReplayError("Replay 'actions' must be a list.")
    if len(actions) > MAX_REPLAY_ACTIONS:
        raise ReplayError(
            f"Replay has too many actions ({len(actions)} > "
            f"{MAX_REPLAY_ACTIONS})."
        )
    for action in actions:
        if action not in _REPLAY_ACTION_SET:
            raise ReplayError(f"Unknown replay action {action!r}.")
    result = data.get("result")
    return Replay(
        seed=seed,  # type: ignore[arg-type]
        difficulty=difficulty,  # type: ignore[arg-type]
        actions=tuple(actions),
        daily=daily,
        weekly=weekly,
        game_version=game_version,
        date=date,
        result=_result_from_data(result) if result is not None else None,
    )


def load_replay(path: Path) -> Replay:
    """Load and validate one replay file; raises :class:`ReplayError`."""
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ReplayError(
            f"Could not read replay {path}: {error.strerror or error}"
        ) from None
    if len(raw) > MAX_REPLAY_BYTES:
        raise ReplayError(
            f"Replay {path} is too large ({len(raw)} bytes > "
            f"{MAX_REPLAY_BYTES})."
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ReplayError(f"Replay {path} is not UTF-8 text.") from None
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as error:
        detail = getattr(error, "msg", "nested too deeply")
        raise ReplayError(
            f"Replay {path} is not valid JSON ({detail})."
        ) from None
    return replay_from_data(data)


def replay_filename(replay: Replay) -> str:
    """Stable, sortable file name for one recorded run."""
    date = replay.date or "undated"
    turns = replay.result.turns if replay.result is not None else 0
    return (
        f"aetherfall-{date}-seed{replay.seed}-"
        f"{replay.difficulty}-{turns}t.json"
    )


def save_replay(replay: Replay, directory: Path) -> Path:
    """Write ``replay`` into ``directory`` atomically; return its path.

    An existing file with the same name (same day/seed/difficulty/
    length) is never overwritten: ``-2``, ``-3``, ... is appended,
    so every finished run keeps its own replay.
    """
    directory.mkdir(parents=True, exist_ok=True)
    name = replay_filename(replay)
    target = directory / name
    suffix = 2
    while target.exists():
        target = directory / f"{name[:-5]}-{suffix}.json"
        suffix += 1
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        json.dumps(replay.to_data(), indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)
    return target
