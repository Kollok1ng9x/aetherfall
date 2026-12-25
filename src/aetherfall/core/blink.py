"""Blink scroll destination rules (headless, deterministic).

Reading a blink scroll teleports the hero to a random *visible* floor
tile. The destination rules are deliberately conservative so a blink is
an escape, never a punishment the player could not see coming:

* the tile is currently visible (in the hero's field of view) and is
  floor — never a wall, never unexplored darkness;
* it is not the hero's current tile (a blink always moves you);
* no living enemy stands there, and it is not the stairs;
* no trap (hidden, revealed, or spent), no floor item, and no
  healing shrine (ready or spent) sits there, so blinking never
  springs a trap, silently picks up / equips / drops equipment, or
  spends a shrine by accident, and no friendly wanderer stands
  there — landing next to one is still
  possible, and the usual adjacency spotting applies after the blink.

Destinations are returned sorted, and the choice is ``rng.choice`` over
that sorted list, so a seeded RNG reproduces the exact destination in
tests and bug reports. When no tile qualifies the caller must fail
gracefully: the game logs that there is nowhere to blink and spends
neither the scroll nor the turn (like a failed shot or throw).
"""

from __future__ import annotations

import random
from collections.abc import Iterable

from aetherfall.core.map_gen import Grid, is_walkable

Point = tuple[int, int]


def blink_destinations(
    grid: Grid,
    visible: Iterable[Point],
    *,
    hero_position: Point,
    stairs: Point,
    enemy_positions: Iterable[Point] = (),
    trap_positions: Iterable[Point] = (),
    item_positions: Iterable[Point] = (),
    shrine_positions: Iterable[Point] = (),
    npc_positions: Iterable[Point] = (),
) -> list[Point]:
    """Every legal blink destination, sorted for determinism."""
    blocked = {hero_position, stairs}
    blocked.update(enemy_positions)
    blocked.update(trap_positions)
    blocked.update(item_positions)
    blocked.update(shrine_positions)
    blocked.update(npc_positions)
    return sorted(
        position
        for position in set(visible)
        if position not in blocked
        and is_walkable(grid, position[0], position[1])
    )


def choose_blink_destination(
    grid: Grid,
    visible: Iterable[Point],
    *,
    hero_position: Point,
    stairs: Point,
    enemy_positions: Iterable[Point] = (),
    trap_positions: Iterable[Point] = (),
    item_positions: Iterable[Point] = (),
    shrine_positions: Iterable[Point] = (),
    npc_positions: Iterable[Point] = (),
    rng: random.Random,
) -> Point | None:
    """One uniformly chosen legal destination, or None if there is none."""
    destinations = blink_destinations(
        grid,
        visible,
        hero_position=hero_position,
        stairs=stairs,
        enemy_positions=enemy_positions,
        trap_positions=trap_positions,
        item_positions=item_positions,
        shrine_positions=shrine_positions,
        npc_positions=npc_positions,
    )
    if not destinations:
        return None
    return rng.choice(destinations)
