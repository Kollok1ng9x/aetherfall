"""The Alchemist: a friendly NPC who transmutes potions.

Design (conservative, deterministic, additive — the merchant's,
tinker's, and cartographer's family rules):

* The Alchemist is a friendly NPC on some floors from level 3
  (``data/alchemist.json`` tunes chance/prices), once the hero's
  pack can plausibly hold spare drinkables. Placement mirrors
  the cartographer's: its own RNG stream (the game passes level
  seed + 44, after every other stream), rooms beyond the spawn
  room, never on the stairs, a trap/door/shrine/item/enemy tile,
  the merchant's, tinker's, or cartographer's tile, and outside
  the boss room on boss floors — so adding the Alchemist never
  moves a seed's layout or spawns, and he is always reachable
  without a key. The tile stays floor in the grid; the hero
  bumps into the Alchemist to open his choice overlay (like
  bumping the merchant, the choice itself is free). Enemies
  never target or displace the Alchemist, and blink scrolls
  never land on his tile.
* One service, priced in gold like the forge shrine's imbue
  (30 + 10 per depth there) and the tinker's work:

  - **Transmute** (10 + 2 per depth, plus two drinkables): the
    hero offers ANY TWO carried drinkables — item templates of
    kind ``potion`` or ``consumable``: the health, greater
    health, vigor, regeneration, antidote, and sunblood
    potions, the hearty feast, and the haste, stone skin,
    adrenaline, ward, and briar draughts. The two need not
    match; offering the same kind twice simply needs two of it
    in the pack. In return the Alchemist brews ONE fine draught
    drawn from :data:`TRANSMUTE_POOL` — the rarer drinkables,
    weighted toward the broadly useful ones. The pool holds no
    plain health potion and no antidote (the two commons), so
    the result is always a step up in rarity from the cheapest
    possible inputs. The draw rides its own seeded stream (the
    game passes level seed + 45, the tinker's-reroll mechanism):
    the result is fixed for the floor and does not depend on
    which drinkables are offered, so declining, reopening, or
    save/reloading can never fish for a better brew.

* One service per Alchemist: after a transmutation his bench
  goes dormant for the floor (a spent shrine's "goes quiet"
  rule), so a floor's Alchemist is a single decision, not a
  brewery. A hero carrying fewer than two drinkables is refused
  plainly and free, as is one who cannot pay the fee when the
  second offering is made — refusals consume nothing and he
  stays ready.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

ALCHEMIST_NAME = "Alchemist"
ALCHEMIST_GLYPH = "Æ"
DEFAULT_ALCHEMIST_COLOR: Color = (178, 120, 230)
# The placement stream: level seed + 44. Streams +39 (frost /
# gambler's chest), +40 (tinker reroll), +41 (portal pair), +42
# (stormbrand / mimic roll) and +43 (cartographer placement /
# venombrand proc) are taken; +44 is the next free.
ALCHEMIST_STREAM_OFFSET = 44
# The transmutation draw stream: level seed + 45, seeded fresh
# at the moment of the service exactly like the tinker's reroll
# stream (+40), so the brew is fixed for the floor.
TRANSMUTE_STREAM_OFFSET = 45

# Item template kinds the Alchemist accepts as offerings: the
# drinkables. Scrolls, bombs, smoke, ammo, and gear are not
# potions and cannot be brewed.
BREWABLE_KINDS = ("potion", "consumable")

# Canonical offering order for the choice overlay: the order the
# carried drinkables are listed (and numbered) in, so the menu
# is stable from floor to floor. Any data-driven drinkable not
# listed here still brews — it sorts after these, by key.
ALCHEMIST_INPUT_ORDER = (
    "health_potion",
    "greater_health_potion",
    "elixir_of_vigor",
    "regeneration_potion",
    "antidote",
    "sunblood_tonic",
    "hearty_feast",
    "haste_draught",
    "stone_skin_elixir",
    "adrenaline_draught",
    "ward_charm",
    "briar_draught",
)

# The fine brews a transmutation can yield, weighted: broadly
# useful draughts weigh most, the two strongest (the full-heal
# elixir of vigor, the ward charm) are the rare prizes. No plain
# health potion and no antidote — the commons never come back.
TRANSMUTE_POOL: tuple[tuple[str, int], ...] = (
    ("greater_health_potion", 3),
    ("regeneration_potion", 2),
    ("sunblood_tonic", 2),
    ("hearty_feast", 2),
    ("haste_draught", 2),
    ("stone_skin_elixir", 2),
    ("adrenaline_draught", 2),
    ("briar_draught", 2),
    ("elixir_of_vigor", 1),
    ("ward_charm", 1),
)


@dataclass(frozen=True)
class AlchemistSettings:
    """Validated alchemist tuning from ``data/alchemist.json``."""

    name: str = ALCHEMIST_NAME
    chance: float = 0.3
    min_level: int = 3
    glyph: str = ALCHEMIST_GLYPH
    color: Color = DEFAULT_ALCHEMIST_COLOR
    # Service price: base + per-level gold, like the forge
    # shrine's imbue (see :func:`alchemist_transmute_cost`).
    transmute_base_cost: int = 10
    transmute_cost_per_level: int = 2


DEFAULT_ALCHEMIST_SETTINGS = AlchemistSettings()


def _cost(template: dict, field: str, fallback: int, cap: int) -> int:
    value = template.get(field, fallback)
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return min(cap, max(0, value))


def alchemist_settings_from_template(
    template: object,
) -> AlchemistSettings:
    """Build settings from a data entry, safely (merchant-style).

    Missing/invalid fields fall back field by field; ``chance``
    is clamped to [0, 1] and prices to small non-negative values,
    so a hand-edited ``data/alchemist.json`` can tune the
    Alchemist but never crash spawning or make the service cost
    a fortune.
    """
    defaults = DEFAULT_ALCHEMIST_SETTINGS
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
    return AlchemistSettings(
        name=name,
        chance=min(1.0, max(0.0, float(chance))),
        min_level=max(1, min_level),
        glyph=glyph[:1],
        color=color,
        transmute_base_cost=_cost(
            template, "transmute_base_cost", defaults.transmute_base_cost, 500
        ),
        transmute_cost_per_level=_cost(
            template,
            "transmute_cost_per_level",
            defaults.transmute_cost_per_level,
            100,
        ),
    )


@dataclass
class Alchemist:
    """The friendly alchemist on the current floor, if any."""

    position: Point
    name: str = ALCHEMIST_NAME
    glyph: str = ALCHEMIST_GLYPH
    color: Color = DEFAULT_ALCHEMIST_COLOR
    # Dormant after one transmutation, like a spent shrine: the
    # tile stays floor and he stays drawn, but the bench is closed.
    spent: bool = False


def place_alchemist(
    grid: Grid,
    rooms: list[Room],
    settings: AlchemistSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Alchemist | None:
    """Place this floor's alchemist deterministically, or None.

    Mirrors ``core/cartographer.place_cartographer``: the chance
    roll and tile choice draw from one caller-seeded RNG (the
    game passes level seed + 44) over sorted candidates in rooms
    beyond the spawn room — outside the boss room on boss
    floors — excluding every ``occupied`` tile. Same seed and
    level, same alchemist (or same absence).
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
    return Alchemist(
        position=rng.choice(candidates),
        name=settings.name,
        glyph=settings.glyph,
        color=settings.color,
    )


def alchemist_transmute_cost(
    settings: AlchemistSettings, level: int
) -> int:
    """Gold fee of a transmutation at ``level`` (plus two potions).

    Base + per-level, deliberately the family's cheapest service
    — the real price is the two drinkables handed over: 16 gold
    at depth 3, 20 at depth 5, 30 at depth 10 with the shipped
    data.
    """
    return settings.transmute_base_cost + settings.transmute_cost_per_level * max(
        1, level
    )


def carried_brewables(
    inventory: dict[str, int],
    templates: dict,
) -> list[tuple[str, int]]:
    """Carried drinkables as ``(key, count)``, in canonical order.

    A drinkable is an item template of kind ``potion`` or
    ``consumable`` (see :data:`BREWABLE_KINDS`). The canonical
    order is :data:`ALCHEMIST_INPUT_ORDER`; any data-driven
    drinkable outside it still brews, sorted after by key, so
    the overlay's numbering is stable and total.
    """
    brewable = {
        key: count
        for key, count in inventory.items()
        if count > 0
        and templates.get(key, {}).get("kind") in BREWABLE_KINDS
    }
    ordered = [
        (key, brewable[key])
        for key in ALCHEMIST_INPUT_ORDER
        if key in brewable
    ]
    ordered.extend(
        sorted(
            (key, count)
            for key, count in brewable.items()
            if key not in ALCHEMIST_INPUT_ORDER
        )
    )
    return ordered


def choose_transmutation(rng: random.Random) -> str:
    """Draw the brew a transmutation yields from ``rng``.

    A weighted walk over :data:`TRANSMUTE_POOL` in pool order.
    The game seeds ``rng`` fresh from the floor's own stream
    (level seed + 45) at the moment of the service — the
    tinker's-reroll mechanism — so the first draw, and therefore
    the brew, is the same every time it is asked for on a floor:
    declining, reopening, and save/reloading cannot fish, and
    the result never depends on which drinkables were offered.
    """
    total = sum(weight for _key, weight in TRANSMUTE_POOL)
    draw = rng.random() * total
    for key, weight in TRANSMUTE_POOL:
        draw -= weight
        if draw < 0:
            return key
    return TRANSMUTE_POOL[-1][0]
