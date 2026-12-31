"""The Wishing Well: a floor feature that sells a sure blessing.

Headless placement and blessing rules, applied by the game
layer late in floor generation with their own RNG stream
(level seed + 49), so a seed's layout and spawns are exactly
what they were before this feature — only a tile nothing else
claimed can gain the well:

* From ``min_level`` (3), some non-boss floors hold one
  Wishing Well (``chance`` 25%): a stone ring with water in
  it (glyph ``°``) on a plain room tile beyond the hero's
  spawn room. Boss floors are excluded, like the Gambler's
  Chest, so a boss floor keeps its own rhythm; cursed floors
  may hold one (the well has its own minimap marker, so it
  never competes with the cursed chest's slot).
* Stepping onto it opens a choice (the gambler's chest's
  pattern): toss the well's price in gold, or walk away free.
  Walking away spends nothing and the well stays ready —
  step back on to reconsider. The price follows the forge
  family's depth curve (``cost = 25 + 5 * level``), cheaper
  than a forge imbue: a blessing is a kindness, not a craft.
* The blessing is drawn at placement from the same stream
  (after the tile) and stored in the save, like the gambler's
  chest's roll and the Aether Font's boon: the gift belongs
  to the floor, not to the moment, so saving and reloading
  can never re-roll it. One wish per well — after the toss
  the well is dry (spent scenery). A hero who cannot afford
  the price is refused plainly and spends nothing.
* The pool holds only effects the game already has, each
  applied through its real system by the game layer: a
  health potion's worth of healing (15 HP), the Regeneration,
  Adrenaline, and Thorns statuses at their data values
  (``data/status_effects.json``, through the normal status
  path), a bundle of 8 arrows, and a charting of the whole
  floor (the Scroll of Mapping's mechanism). No new
  mechanics, no new numbers beyond the pool itself.
* It is NOT a gamble. The Gambler's Chest can keep your
  stake, pay a fortune, or curse you — the well never does
  any of that: the gold always buys a blessing, and only
  the blessing's kind is unknown until the coin lands.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

# The front end places the well on the level-seed + 49 stream.
# Taken: +39 frost / gambler's chest, +40 tinker re-roll,
# +41 portal pair, +42 stormbrand / mimic roll, +43 venombrand
# / cartographer, +44 voidbrand / alchemist, +45 dawnbrand /
# transmutation draw, +46 beastmaster, +47 riftbrand /
# jeweler, +48 jeweler re-cut — +49 is the next free stream.
# The blessing rides the same stream, drawn after the tile,
# so no second stream is needed.
WISHING_WELL_STREAM_OFFSET = 49

WELL_MIN_LEVEL = 3
WELL_CHANCE = 0.25

# The price is the forge family's depth curve, one rung under
# the forge shrine's imbue: 25 + 5 per level (40 at level 3,
# 75 at level 10, 100 at level 15).
COST_BASE = 25
COST_PER_LEVEL = 5

DEFAULT_WELL_COLOR: Color = (70, 170, 225)
WELL_GLYPH = "°"
WELL_NAME = "Wishing Well"

# The blessing table, in roll order: (key, weight of 100).
# Every entry is an effect the game already has, applied by
# the game layer through that effect's real system. The
# weights favour the plain kindnesses (healing,
# regeneration) over the exotic ones (a charted floor).
BLESSING_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("healing", 25),
    ("regeneration", 20),
    ("adrenaline", 15),
    ("thorns", 15),
    ("arrows", 15),
    ("charting", 10),
)
BLESSINGS = tuple(key for key, _weight in BLESSING_WEIGHTS)

# Blessings that are an existing status from
# data/status_effects.json, applied through the normal
# status path at the template's own values.
BLESSING_STATUS_KEYS: dict[str, str] = {
    "regeneration": "regeneration",
    "adrenaline": "adrenaline",
    "thorns": "thorns",
}

# The healing blessing is a health potion's worth of HP
# (data/items.json: health_potion heals 15), granted directly
# rather than as a bottle.
WELL_HEAL = 15

# The arrows blessing is a bundle of 8, between the arena
# breather's 6 and a vault's 12.
WELL_ARROWS = 8


def wishing_well_cost(level: int) -> int:
    """The price of a wish at ``level``: 25 + 5 per depth."""
    return COST_BASE + COST_PER_LEVEL * max(1, level)


@dataclass
class WishingWell:
    """One placed Wishing Well on the current floor.

    ``blessing`` is drawn at placement and saved with the
    well, so the gift is fixed the moment the floor is
    generated. ``cost`` is copied from the level at
    placement, so a save keeps the exact price the floor
    offered even if the tuning changes afterwards.
    """

    position: Point
    cost: int
    blessing: str
    name: str = WELL_NAME
    glyph: str = WELL_GLYPH
    color: Color = DEFAULT_WELL_COLOR
    spent: bool = False


def place_wishing_well(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
    occupied: set[Point] | frozenset[Point] = frozenset(),
    boss_floor: bool = False,
) -> WishingWell | None:
    """Place this floor's Wishing Well deterministically.

    ``occupied`` must include every tile another system
    claimed (hero spawn, stairs, enemies, items, traps,
    doors, shrines, the font, the chest, the portals, ...),
    so the well never shares or replaces a tile. Candidates
    are walkable tiles in rooms beyond the spawn room. The
    chance roll, the tile choice, and the blessing draw
    draw from the one stream in that order, so the same seed
    and level always produce the same well (or the same
    absence) with the same blessing waiting in it. Boss
    floors and floors below ``min_level`` never hold one.
    """
    if boss_floor or level < WELL_MIN_LEVEL or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= WELL_CHANCE:
        return None
    candidates = sorted(
        {
            (x, y)
            for room in rooms[1:]
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    if not candidates:
        return None
    position = rng.choice(candidates)
    blessing = rng.choices(
        [key for key, _weight in BLESSING_WEIGHTS],
        weights=[weight for _key, weight in BLESSING_WEIGHTS],
    )[0]
    return WishingWell(
        position=position,
        cost=wishing_well_cost(level),
        blessing=blessing,
    )


def wishing_well_at(
    well: WishingWell | None, position: Point
) -> WishingWell | None:
    if well is not None and well.position == position:
        return well
    return None
