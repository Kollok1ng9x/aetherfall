"""The Cartographer: a friendly NPC who charts the current floor.

Design (conservative, deterministic, additive — the merchant's
and tinker's family rules):

* The Cartographer is a friendly NPC on some floors from level 2
  (``data/cartographer.json`` tunes chance/prices), the first
  depth at which a Scroll of Mapping can spawn. Placement
  mirrors the merchant's and tinker's: its own RNG stream (the
  game passes level seed + 43, after every other stream), rooms
  beyond the spawn room, never on the stairs, a trap/door/shrine/
  item/enemy tile, the merchant's tile, or the tinker's tile, and
  outside the boss room on boss floors — so adding the
  Cartographer never moves a seed's layout or spawns, and he is
  always reachable without a key. The tile stays floor in the
  grid; the hero bumps into the Cartographer to open his choice
  overlay (like bumping the merchant or the tinker, the choice
  itself is free). Enemies never target or displace the
  Cartographer, and blink scrolls never land on his tile.
* One service, priced in gold like the forge shrine's imbue
  (30 + 10 per depth there) and the tinker's work:

  - **Chart this floor** (20 + 5 per depth): the whole floor's
    layout (walls and halls) joins the game's mapped set — the
    exact mechanism a Scroll of Mapping uses (see
    ``core/consumables.py``): geometry only, never explored
    memory, so no marker the map draws from explored tiles
    (stairs, doors, shrines, chests, the merchant) appears, no
    enemy is alerted, and hidden traps stay hidden. He sells the
    scroll's silence without spending the scroll.

* One service per Cartographer: after a charting he goes dormant
  for the floor (a spent shrine's "goes quiet" rule), so a
  floor's Cartographer is a single decision, not a map shop.
  When the floor is already fully charted — by a scroll, by his
  own earlier work, or by the hero's own exploring — he refuses
  plainly and free, exactly as a kept Scroll of Mapping does, and
  stays ready should the floor somehow be un-charted again.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

CARTOGRAPHER_NAME = "Cartographer"
CARTOGRAPHER_GLYPH = "¤"
DEFAULT_CARTOGRAPHER_COLOR: Color = (140, 195, 110)
# The placement stream: level seed + 43. Streams +39 (frost /
# gambler's chest), +40 (tinker reroll), +41 (portal pair) and
# +42 (stormbrand / mimic roll) are taken; +43 is the next free.
CARTOGRAPHER_STREAM_OFFSET = 43


@dataclass(frozen=True)
class CartographerSettings:
    """Validated cartographer tuning from ``data/cartographer.json``."""

    name: str = CARTOGRAPHER_NAME
    chance: float = 0.3
    min_level: int = 2
    glyph: str = CARTOGRAPHER_GLYPH
    color: Color = DEFAULT_CARTOGRAPHER_COLOR
    # Service price: base + per-level gold, like the forge
    # shrine's imbue (see :func:`cartographer_chart_cost`).
    chart_base_cost: int = 20
    chart_cost_per_level: int = 5


DEFAULT_CARTOGRAPHER_SETTINGS = CartographerSettings()


def _cost(template: dict, field: str, fallback: int, cap: int) -> int:
    value = template.get(field, fallback)
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return min(cap, max(0, value))


def cartographer_settings_from_template(
    template: object,
) -> CartographerSettings:
    """Build settings from a data entry, safely (merchant-style).

    Missing/invalid fields fall back field by field; ``chance``
    is clamped to [0, 1] and prices to small non-negative values,
    so a hand-edited ``data/cartographer.json`` can tune the
    Cartographer but never crash spawning or make the service
    cost a fortune.
    """
    defaults = DEFAULT_CARTOGRAPHER_SETTINGS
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
    return CartographerSettings(
        name=name,
        chance=min(1.0, max(0.0, float(chance))),
        min_level=max(1, min_level),
        glyph=glyph[:1],
        color=color,
        chart_base_cost=_cost(
            template, "chart_base_cost", defaults.chart_base_cost, 500
        ),
        chart_cost_per_level=_cost(
            template,
            "chart_cost_per_level",
            defaults.chart_cost_per_level,
            100,
        ),
    )


@dataclass
class Cartographer:
    """The friendly cartographer on the current floor, if any."""

    position: Point
    name: str = CARTOGRAPHER_NAME
    glyph: str = CARTOGRAPHER_GLYPH
    color: Color = DEFAULT_CARTOGRAPHER_COLOR
    # Dormant after one charting, like a spent shrine: the tile
    # stays floor and he stays drawn, but the table is closed.
    spent: bool = False


def place_cartographer(
    grid: Grid,
    rooms: list[Room],
    settings: CartographerSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Cartographer | None:
    """Place this floor's cartographer deterministically, or None.

    Mirrors ``core/tinker.place_tinker``: the chance roll and
    tile choice draw from one caller-seeded RNG (the game passes
    level seed + 43) over sorted candidates in rooms beyond the
    spawn room — outside the boss room on boss floors — excluding
    every ``occupied`` tile. Same seed and level, same
    cartographer (or same absence).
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
    return Cartographer(
        position=rng.choice(candidates),
        name=settings.name,
        glyph=settings.glyph,
        color=settings.color,
    )


def cartographer_chart_cost(
    settings: CartographerSettings, level: int
) -> int:
    """Gold price of charting the current floor at ``level``.

    Base + per-level, deliberately under the forge shrine's imbue
    (30 + 10 per depth) and near the merchant's flat 30-gold
    Scroll of Mapping: the chart is information, not power — 30
    gold at depth 2, 45 at depth 5, 70 at depth 10 with the
    shipped data.
    """
    return settings.chart_base_cost + settings.chart_cost_per_level * max(
        1, level
    )
