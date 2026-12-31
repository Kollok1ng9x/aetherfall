"""Run modes: Expedition (a win at depth 15) and Endless score attack.

Expedition is the default and preserves the classic open-ended
descent until the victory depth: clearing depth
:data:`VICTORY_DEPTH` — defeating its boss and taking the stairs
down — wins the run, after which the player may finish there or
bank the win and descend into the victory loop
(``core/victory_loop.py``), which re-arms the same offer every 15
depths.
Endless (score attack) skips the victory interruption entirely;
the run is scored from the first floor and ends only in death.

Neither mode changes generation, spawns, scaling, or items: the
same seed, difficulty, and class produce the same dungeon in both.
Only the goal, the score readout, and the records differ.
"""

from __future__ import annotations

from dataclasses import dataclass

VICTORY_DEPTH = 15
# Score weights: a floor is worth far more than any plausible kill
# count on it, so depth always dominates; kills separate runs that
# reached the same depth. Turns never subtract, so careful play is
# never punished. The victory bonus makes a won Expedition run
# outscore an identical unwon one.
DEPTH_SCORE = 1000
KILL_SCORE = 25
VICTORY_BONUS = 5000


@dataclass(frozen=True)
class RunMode:
    """One selectable run goal."""

    key: str
    label: str
    description: str
    # Depth that wins the run, or None for no victory interruption.
    victory_depth: int | None


RUN_MODES: dict[str, RunMode] = {
    "expedition": RunMode(
        key="expedition",
        label="Expedition",
        description=f"clear depth {VICTORY_DEPTH} to win, then descend on",
        victory_depth=VICTORY_DEPTH,
    ),
    "endless": RunMode(
        key="endless",
        label="Endless",
        description="score attack; no victory, descend until you fall",
        victory_depth=None,
    ),
}

DEFAULT_RUN_MODE = "expedition"
RUN_MODE_ORDER = ("expedition", "endless")


def normalize_run_mode(key: object) -> str:
    """A valid mode key for ``key`` (Expedition when unknown)."""
    if isinstance(key, str) and key in RUN_MODES:
        return key
    return DEFAULT_RUN_MODE


def run_mode_settings(key: str | None) -> RunMode:
    """Settings for ``key``; unknown/missing keys fall back."""
    return RUN_MODES[normalize_run_mode(key)]


def next_run_mode(key: str) -> str:
    """The other mode (menu toggle cycles the two)."""
    index = RUN_MODE_ORDER.index(normalize_run_mode(key))
    return RUN_MODE_ORDER[(index + 1) % len(RUN_MODE_ORDER)]


def run_score(depth: int, kills: int, *, victory: bool = False) -> int:
    """Score for a run at ``depth`` with ``kills`` defeated.

    Pure and monotonic in both inputs; depth 1 with no kills is 0.
    Negative inputs (hand-edited state) clamp to zero rather than
    producing a negative score.
    """
    score = max(0, depth - 1) * DEPTH_SCORE + max(0, kills) * KILL_SCORE
    if victory:
        score += VICTORY_BONUS
    return score
