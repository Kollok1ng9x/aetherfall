"""The Jeweler: a friendly NPC who reworks the hero's amulet.

Design (conservative, deterministic, additive — the merchant's,
tinker's, cartographer's, alchemist's, and beastmaster's family
rules):

* The Jeweler is a friendly NPC on some floors from level 2
  (``data/jeweler.json`` tunes chance/prices), the first depth
  at which an amulet can be found at all. He is the Tinker's
  counterpart for the amulet slot: where the Tinker reworks a
  weapon's enchantment, the Jeweler reworks the worn amulet's
  passive. Placement mirrors the beastmaster's: its own RNG
  stream (the game passes level seed + 47, after every other
  stream), rooms beyond the spawn room, never on the stairs, a
  trap/door/shrine/item/enemy tile, the merchant's, tinker's,
  cartographer's, alchemist's, or beastmaster's tile, and
  outside the boss room on boss floors — so adding the Jeweler
  never moves a seed's layout or spawns, and he is always
  reachable without a key. The tile stays floor in the grid;
  the hero bumps into the Jeweler to open his choice overlay
  (like bumping the merchant, the choice itself is free).
  Enemies never target or displace the Jeweler, and blink
  scrolls never land on his tile.
* Two services, both working on the amulet the hero currently
  wears, priced in gold on the family's depth-scaled curves:

  - **Re-cut** (40 + 10 per depth, the Tinker reroll's curve):
    the Jeweler reworks the worn amulet into a DIFFERENT one —
    its passive becomes one of the other three, drawn
    deterministically from the floor's own stream (level
    seed + 48, seeded fresh at the moment of the service, the
    Tinker reroll's mechanism), so declining, reopening the
    overlay, or reloading a save can never fish for a better
    stone: for a given floor and a given worn amulet the
    result is fixed before the choice is made. The swap goes
    through the amulet equip machinery
    (:func:`aetherfall.core.amulets.force_equip_amulet`), so
    every passive hook updates exactly as a normal amulet
    change does — including the Vitality rule: losing Vitality
    removes its 5 max HP and clamps current HP down to the
    reduced maximum, and gaining Vitality raises max HP by 5
    and heals 5 with it, the level-growth rule a normal equip
    follows. The old amulet is consumed by the re-cutting; it
    does not drop.
  - **Appraise/sell** (20 + 5 per depth, the cartographer's
    curve): the Jeweler buys the worn amulet outright. The
    slot empties through the normal unequip path (its passive
    reverts, Vitality's HP clamp included) and the gold is
    credited. Amulets are otherwise never sold — gear is not
    merchant stock — so the Jeweler is the one buyer in the
    dungeon.

* One service per Jeweler: after a re-cut or a sale his bench
  goes dormant for the floor (a spent shrine's "goes quiet"
  rule), so a floor's Jeweler is a single decision. A hero
  wearing no amulet has nothing for either service to work
  on: both refuse plainly and free, and he stays ready.
  Declining is free.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.amulets import AMULET_KEYS
from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

JEWELER_NAME = "Jeweler"
JEWELER_GLYPH = "◊"
DEFAULT_JEWELER_COLOR: Color = (232, 84, 130)
# The placement stream: level seed + 47. Streams +39 (frost /
# gambler's chest), +40 (tinker reroll), +41 (portal pair),
# +42 (stormbrand / mimic roll), +43 (cartographer placement /
# venombrand proc), +44 (alchemist placement / voidbrand
# proc), +45 (alchemist transmutation draw / dawnbrand proc)
# and +46 (beastmaster placement) are taken; +47 is the next
# free.
JEWELER_STREAM_OFFSET = 47
# The re-cut draw stream: level seed + 48, seeded fresh at the
# moment of the service (the tinker reroll's +40 mechanism), so
# the stone a re-cut yields is fixed for the floor and the worn
# amulet before the choice is made.
RECUT_STREAM_OFFSET = 48


@dataclass(frozen=True)
class JewelerSettings:
    """Validated jeweler tuning from ``data/jeweler.json``."""

    name: str = JEWELER_NAME
    chance: float = 0.3
    min_level: int = 2
    glyph: str = JEWELER_GLYPH
    color: Color = DEFAULT_JEWELER_COLOR
    # Service prices: base + per-level gold, like the forge
    # shrine's imbue (see :func:`jeweler_recut_cost` and
    # :func:`jeweler_sell_value`).
    recut_base_cost: int = 40
    recut_cost_per_level: int = 10
    sell_base_value: int = 20
    sell_value_per_level: int = 5


DEFAULT_JEWELER_SETTINGS = JewelerSettings()


def _cost(template: dict, field: str, fallback: int, cap: int) -> int:
    value = template.get(field, fallback)
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return min(cap, max(0, value))


def jeweler_settings_from_template(
    template: object,
) -> JewelerSettings:
    """Build settings from a data entry, safely (merchant-style).

    Missing/invalid fields fall back field by field; ``chance``
    is clamped to [0, 1] and prices to small non-negative values,
    so a hand-edited ``data/jeweler.json`` can tune the Jeweler
    but never crash spawning or make a service cost a fortune.
    """
    defaults = DEFAULT_JEWELER_SETTINGS
    if not isinstance(template, dict):
        return defaults
    name = template.get("name", defaults.name)
    if not isinstance(name, str) or not name:
        name = defaults.name
    chance = template.get("chance", defaults.chance)
    if isinstance(chance, bool) or not isinstance(chance, (int, float)):
        chance = defaults.chance
    min_level = template.get("min_level", defaults.min_level)
    if isinstance(min_level, bool) or not isinstance(min_level, int):
        min_level = defaults.min_level
    glyph = template.get("glyph", defaults.glyph)
    if not isinstance(glyph, str) or not glyph:
        glyph = defaults.glyph
    raw_color = template.get("color", defaults.color)
    if (
        isinstance(raw_color, (list, tuple))
        and len(raw_color) == 3
        and all(
            isinstance(channel, int)
            and not isinstance(channel, bool)
            and 0 <= channel <= 255
            for channel in raw_color
        )
    ):
        color: Color = (raw_color[0], raw_color[1], raw_color[2])
    else:
        color = defaults.color
    return JewelerSettings(
        name=name,
        chance=min(1.0, max(0.0, float(chance))),
        min_level=max(1, min_level),
        glyph=glyph[:1],
        color=color,
        recut_base_cost=_cost(
            template, "recut_base_cost", defaults.recut_base_cost, 500
        ),
        recut_cost_per_level=_cost(
            template,
            "recut_cost_per_level",
            defaults.recut_cost_per_level,
            100,
        ),
        sell_base_value=_cost(
            template, "sell_base_value", defaults.sell_base_value, 500
        ),
        sell_value_per_level=_cost(
            template,
            "sell_value_per_level",
            defaults.sell_value_per_level,
            100,
        ),
    )


@dataclass
class Jeweler:
    """The friendly jeweler on the current floor, if any."""

    position: Point
    name: str = JEWELER_NAME
    glyph: str = JEWELER_GLYPH
    color: Color = DEFAULT_JEWELER_COLOR
    # Dormant after one service, like a spent shrine: the tile
    # stays floor and he stays drawn, but the bench is closed.
    spent: bool = False


def place_jeweler(
    grid: Grid,
    rooms: list[Room],
    settings: JewelerSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Jeweler | None:
    """Place this floor's jeweler deterministically, or None.

    Mirrors ``core/beastmaster.place_beastmaster``: the chance
    roll and tile choice draw from one caller-seeded RNG (the
    game passes level seed + 47) over sorted candidates in
    rooms beyond the spawn room — outside the boss room on
    boss floors — excluding every ``occupied`` tile. Same seed
    and level, same jeweler (or same absence).
    """
    if level < settings.min_level or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= settings.chance:
        return None
    candidate_rooms = rooms[1:-1] if boss_floor else rooms[1:]
    candidates = sorted(
        {
            (x, y)
            for room in candidate_rooms
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    if not candidates:
        return None
    return Jeweler(
        position=rng.choice(candidates),
        name=settings.name,
        glyph=settings.glyph,
        color=settings.color,
    )


def jeweler_recut_cost(settings: JewelerSettings, level: int) -> int:
    """Gold fee to re-cut the worn amulet at ``level``.

    Base + per-level on the tinker reroll's curve: a re-cut
    guarantees a different amulet, like a reroll guarantees a
    different enchantment — 60 gold at depth 2, 90 at depth 5,
    140 at depth 10 with the shipped data.
    """
    return settings.recut_base_cost + settings.recut_cost_per_level * max(
        1, level
    )


def jeweler_sell_value(settings: JewelerSettings, level: int) -> int:
    """Gold the Jeweler pays for the worn amulet at ``level``.

    Base + per-level on the cartographer's gentler curve —
    an appraisal, not a windfall: 30 gold at depth 2, 45 at
    depth 5, 70 at depth 10 with the shipped data.
    """
    return settings.sell_base_value + settings.sell_value_per_level * max(
        1, level
    )


def choose_recut_amulet(rng: random.Random, worn_key: str) -> str | None:
    """The amulet a re-cut yields: one of the others, never the worn.

    The pool is every amulet key except ``worn_key`` — a re-cut
    never hands back the amulet you paid to lose, the tinker
    reroll's rule. The caller seeds ``rng`` fresh from the
    floor's own stream (level seed + 48), so for a given floor
    and a given worn amulet the pick is already fixed: declining
    and choosing again, or reloading, draws the same stone.
    None only when the worn key is unknown and the pool is
    somehow empty.
    """
    pool = tuple(key for key in AMULET_KEYS if key != worn_key)
    if not pool:
        return None
    return rng.choice(pool)
