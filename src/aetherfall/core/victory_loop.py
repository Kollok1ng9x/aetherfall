"""The victory loop: win, then choose to descend again.

Pure and headless (no pygame import), like the rest of ``core/``.

Expedition's first victory lands at the mode's victory depth (15):
defeat its boss, take the stairs, and the run is won. The win
screen then offers the classic choice — claim the victory and end
the run, or **descend into the loop**: the win is banked, the run's
loop counter rises by one, and the same victory offer re-arms
:data:`LOOP_SPAN` depths deeper (30, 45, 60, ...), each time for
the loop just entered. Claiming at any offer ends the run as a
victory at that depth; falling in a loop still records the run as
a victory (the first win already happened), with the loop reached
and the final depth.

Nothing here changes generation, spawns, or scaling — a loop is
just the ordinary descent past 15, where the existing rules already
run unbounded:

* Enemy stats grow linearly forever: ``enemy_hp_bonus`` and
  ``enemy_attack_bonus`` in ``core/difficulty.py`` are per-depth
  formulas with no cap, and extra room spawns already apply.
* Boss floors hold every 5 depths, scaling by boss-floor count.
  The four cycle bosses rotate by *non-final* boss-floor count
  (the Gloom Herald lands on depths 25, 50, ...), and the final
  boss (Null Sovereign) holds every multiple of 20 instead.
* From depth 16 the endgame biome variants and champion enemies
  apply (``core/endgame.py``); from depth 31 the deep biome cycle
  runs, with the Verdant Deep woven in (first at depths 41-42).

Score needs no loop term of its own: ``run_score`` already pays
1000 points per depth past the first, so a loop run's deeper
descent scores more through the existing funnel, and the one-time
victory bonus stays one-time (banked once, at the first win).
"""

from __future__ import annotations

# Depths between one loop's victory floor and the next: the first
# win is at the mode's victory depth, the next one LOOP_SPAN later.
LOOP_SPAN = 15


def normalize_loop_count(value: object) -> int:
    """A valid loop count for ``value`` (0 when unusable).

    Only a genuine non-negative ``int`` counts — bools (an int
    subclass) and hand-edited junk both read as an unlooped run.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, value)


def loop_target_depth(
    victory_depth: int | None, loop_count: int
) -> int | None:
    """The depth whose clear offers the victory for ``loop_count``.

    ``None`` when the mode has no victory depth (Endless): no
    offer ever arms there. Loop 0 targets the mode's victory depth
    itself; each entered loop pushes the target one
    :data:`LOOP_SPAN` deeper.
    """
    if victory_depth is None:
        return None
    return victory_depth + LOOP_SPAN * normalize_loop_count(loop_count)
