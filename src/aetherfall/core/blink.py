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

The Riftbrand enchantment reuses the same legality rules for its
teleport, scoped to a radius around the *target* instead of the
hero's field of view: :func:`rift_destinations` collects the
walkable, unblocked tiles within range of the struck foe (never
its own tile), and :func:`choose_rift_destination` picks one with
the caller's seeded RNG — or returns None, and the foe stays put.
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


def rift_destinations(
    grid: Grid,
    origin: Point,
    *,
    radius: int,
    blocked: Iterable[Point] = (),
) -> list[Point]:
    """Every legal Riftbrand destination around ``origin``, sorted.

    The teleport rules the blink scroll and teleport traps use,
    scoped to a neighbourhood: a tile within ``radius`` (Manhattan)
    of the rifted fighter's tile that is walkable floor, is not
    the origin tile itself (a rift always moves its target), and
    is not in ``blocked`` — the caller passes every occupied tile
    (living fighters) plus the stairs/trap/item/shrine/NPC tiles
    the teleport precedent excludes, so a rift never lands a foe
    on another creature or spends a floor feature by accident.
    Sorted, so a seeded RNG reproduces the exact destination.
    """
    blocked_set = set(blocked)
    blocked_set.add(origin)
    return sorted(
        (x, y)
        for y, row in enumerate(grid)
        for x in range(len(row))
        if abs(x - origin[0]) + abs(y - origin[1]) <= radius
        and (x, y) not in blocked_set
        and is_walkable(grid, x, y)
    )


def choose_rift_destination(
    grid: Grid,
    origin: Point,
    *,
    radius: int,
    blocked: Iterable[Point] = (),
    rng: random.Random,
) -> Point | None:
    """One uniformly chosen legal rift destination, or None.

    None means the neighbourhood holds no legal tile (the target
    is walled in or every tile in range is spoken for); the
    caller then leaves the target where it stands.
    """
    destinations = rift_destinations(
        grid, origin, radius=radius, blocked=blocked
    )
    if not destinations:
        return None
    return rng.choice(destinations)
