"""Ironman mode: an opt-in run modifier for players who want stakes.

Ironman is a flag on a run, chosen before it starts (menu key B
or ``--ironman``) and never changeable mid-run. It changes no
generation, spawns, scaling, or items — the same seed, difficulty,
class, and mode produce the same dungeon — only what a save is
worth and what a finished run scores:

- **One life, honestly enforced.** An ironman run's save file is
  *consumed* by loading: a successful load deletes the file (and
  its rotated backups), so the run continues in memory only, and
  the next save the player writes will be consumed the same way.
  When an ironman run ends — death, or finishing at the win
  screen — any save it still has on disk is deleted too, so a
  lost run can never be resurrected from an earlier save. Saving
  itself works exactly as usual; quitting mid-run and loading
  once later is the intended way to pause an ironman run.
- **Double score.** The run's score (``core/run_modes.run_score``)
  counts twice, so an ironman best is a real achievement and not
  just a deeper grave. Ironman runs also keep their own per-
  difficulty best (additive ``ironman_records`` in the records
  file, ranked by score like the mode bests).

The flag is saved additively (``"ironman"``); older saves load as
the non-ironman runs they were.
"""

from __future__ import annotations

# The compensation for one-life stakes: every point the run earns
# counts twice. Applied in Game.score, the one place run scores
# are derived, so records, the summary screen, and the share line
# all agree.
IRONMAN_SCORE_MULTIPLIER = 2


def normalize_ironman(value: object) -> bool:
    """The flag as a bool; only a real ``True`` opts in."""
    return value is True


def ironman_score(score: int, ironman: bool) -> int:
    """``score`` with the ironman multiplier folded in.

    A plain (non-ironman) run returns its score unchanged, and a
    negative score (hand-edited state) is never amplified.
    """
    if not ironman:
        return score
    return max(0, score) * IRONMAN_SCORE_MULTIPLIER
