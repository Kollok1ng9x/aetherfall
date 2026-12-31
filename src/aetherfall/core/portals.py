"""Portal pairs: two linked gates that fold a floor in half.

Headless placement rules, applied by the game layer late in
floor generation with their own RNG stream (level seed + 41),
so a seed's layout and spawns are exactly what they were before
this feature — only tiles nothing else claimed can gain a gate:

* From ``min_level`` (3), some non-boss floors hold one portal
  pair (``chance`` 30%): two gates on plain room tiles in two
  *different* rooms beyond the hero's spawn room, so a pair
  always links two places, never two corners of one room.
* Stepping onto a gate moves the hero to its twin in the same
  move. The move is the turn, exactly like stepping on a
  teleport trap: enemies act afterwards. The pair is two-way
  and permanent for the floor — no charges, no spent state.
* The exit must be free. The teleport trap's precedent is that
  a teleport never lands the hero on an occupied tile (its
  destination picker excludes enemy tiles outright, and fizzles
  when nowhere is safe); a portal's exit is fixed, so when
  something stands on the twin — an enemy, a wanderer, the
  partner — the portal refuses with a plain log line and the
  hero stays on the gate they stepped onto. Fighters are never
  stacked onto one tile.
* Portals are hero-only. Enemies never trigger them: the step
  check lives in the hero's move, and an enemy standing on a
  gate is just standing on a floor tile.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

# The front end places the pair on the level-seed + 41 stream;
# +39 is shared by frost/gambler/tinker draws, +40 is the
# tinker's re-roll. The pair's two tiles draw from the one
# stream in room order, so no second stream is needed.
PORTAL_STREAM_OFFSET = 41

PORTAL_MIN_LEVEL = 3
PORTAL_CHANCE = 0.30

DEFAULT_PORTAL_COLOR: Color = (64, 224, 208)
PORTAL_GLYPH = "Θ"
PORTAL_NAME = "Portal"


@dataclass
class PortalPair:
    """One linked pair of portal gates on the current floor.

    Both ends wear the same glyph and color — the pair reads as
    a pair at a glance, on the board and on the minimap. There
    is no state beyond the two tiles: a portal never spends.
    """

    first: Point
    second: Point
    name: str = PORTAL_NAME
    glyph: str = PORTAL_GLYPH
    color: Color = DEFAULT_PORTAL_COLOR

    def exit_for(self, position: Point) -> Point | None:
        """The twin of ``position``, or None if it is no gate."""
        if position == self.first:
            return self.second
        if position == self.second:
            return self.first
        return None

    def positions(self) -> tuple[Point, Point]:
        return (self.first, self.second)


def place_portals(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
    occupied: set[Point] | frozenset[Point] = frozenset(),
    boss_floor: bool = False,
) -> PortalPair | None:
    """Place this floor's portal pair deterministically.

    ``occupied`` must include every tile another system claimed
    (hero spawn, stairs, enemies, items, traps, doors, shrines,
    the font, the vault, secret tiles, decor, ...), so a gate
    never shares or replaces a tile. Candidates are walkable
    tiles in rooms beyond the spawn room, grouped by room; the
    chance roll and the two room/tile picks draw from the one
    stream in that order, so the same seed and level always
    produce the same pair (or the same absence). The two gates
    always land in different rooms. Boss floors and floors
    below ``min_level`` never hold a pair, and a floor with
    fewer than two candidate rooms holds none either.
    """
    if boss_floor or level < PORTAL_MIN_LEVEL or len(rooms) < 3:
        return None
    rng = random.Random(seed)
    if rng.random() >= PORTAL_CHANCE:
        return None
    by_room: list[list[Point]] = []
    for room in rooms[1:]:
        candidates = sorted(
            {
                (x, y)
                for y in range(room.y, room.y + room.height)
                for x in range(room.x, room.x + room.width)
                if (x, y) not in occupied and is_walkable(grid, x, y)
            }
        )
        if candidates:
            by_room.append(candidates)
    if len(by_room) < 2:
        return None
    first_room, second_room = rng.sample(by_room, 2)
    return PortalPair(
        first=rng.choice(first_room),
        second=rng.choice(second_room),
    )


def portal_exit(
    pair: PortalPair | None, position: Point
) -> Point | None:
    """The twin gate for a hero standing on ``position``."""
    if pair is None:
        return None
    return pair.exit_for(position)
