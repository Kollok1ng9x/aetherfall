"""The Tinker: a friendly NPC who reworks weapon enchantments.

Design (conservative, deterministic, additive — the merchant's
family rules, the forge shrine's sibling):

* The Tinker is a friendly NPC on some floors from level 3
  (``data/tinker.json`` tunes chance/prices), the first depth at
  which a weapon can carry an enchantment at all. Placement
  mirrors the merchant's: its own RNG stream (the game passes
  level seed + 39, after every other stream), rooms beyond the
  spawn room, never on the stairs, a trap/door/shrine/item/enemy
  tile, the merchant's tile, and outside the boss room on boss
  floors — so adding the Tinker never moves a seed's layout or
  spawns, and he is always reachable without a key. The tile stays
  floor in the grid; the hero bumps into the Tinker to open his
  choice overlay (like bumping the merchant, and like the forge
  shrine the choice itself is free). Enemies never target or
  displace the Tinker, and blink scrolls never land on his tile.
* Two services, both priced in gold like the forge shrine's
  imbue (30 + 10 per depth there):

  - **Strip** (15 + 5 per depth): remove the equipped weapon's
    enchantment entirely, refunding nothing — the point is
    clearing a bad imbue so the weapon can be imbued afresh.
  - **Reroll** (40 + 10 per depth): replace the enchantment with
    a different one, rolled from the same weapon-legal pool the
    forge shrine offers at this depth
    (:func:`aetherfall.core.enchantments.choose_enchantment`),
    excluding the carried one — a reroll never hands back the
    enchantment you paid to lose. When no other enchantment is
    legal at this depth, the reroll is refused plainly and free.

* One service per Tinker: after a strip or a reroll he goes
  dormant for the floor (a spent shrine's "goes quiet" rule), so
  a floor's Tinker is a single decision, not a workshop. With no
  melee weapon equipped, or a weapon carrying no enchantment,
  both services refuse plainly and cost nothing, and the Tinker
  stays ready — there is nothing for him to work on.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.enchantments import Enchantment, choose_enchantment
from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

TINKER_NAME = "Tinker"
TINKER_GLYPH = "¶"
DEFAULT_TINKER_COLOR: Color = (215, 155, 95)


@dataclass(frozen=True)
class TinkerSettings:
    """Validated tinker tuning from ``data/tinker.json``."""

    name: str = TINKER_NAME
    chance: float = 0.3
    min_level: int = 3
    glyph: str = TINKER_GLYPH
    color: Color = DEFAULT_TINKER_COLOR
    # Service prices: base + per-level gold, like the forge
    # shrine's imbue (see :func:`tinker_remove_cost`).
    remove_base_cost: int = 15
    remove_cost_per_level: int = 5
    reroll_base_cost: int = 40
    reroll_cost_per_level: int = 10


DEFAULT_TINKER_SETTINGS = TinkerSettings()


def _cost(template: dict, field: str, fallback: int, cap: int) -> int:
    value = template.get(field, fallback)
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return min(cap, max(0, value))


def tinker_settings_from_template(template: object) -> TinkerSettings:
    """Build settings from a data entry, safely (merchant-style).

    Missing/invalid fields fall back field by field; ``chance``
    is clamped to [0, 1] and prices to small non-negative values,
    so a hand-edited ``data/tinker.json`` can tune the Tinker but
    never crash spawning or make a service cost a fortune.
    """
    defaults = DEFAULT_TINKER_SETTINGS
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
    return TinkerSettings(
        name=name,
        chance=min(1.0, max(0.0, float(chance))),
        min_level=max(1, min_level),
        glyph=glyph[:1],
        color=color,
        remove_base_cost=_cost(
            template, "remove_base_cost", defaults.remove_base_cost, 500
        ),
        remove_cost_per_level=_cost(
            template,
            "remove_cost_per_level",
            defaults.remove_cost_per_level,
            100,
        ),
        reroll_base_cost=_cost(
            template, "reroll_base_cost", defaults.reroll_base_cost, 500
        ),
        reroll_cost_per_level=_cost(
            template,
            "reroll_cost_per_level",
            defaults.reroll_cost_per_level,
            100,
        ),
    )


@dataclass
class Tinker:
    """The friendly tinker on the current floor, if any."""

    position: Point
    name: str = TINKER_NAME
    glyph: str = TINKER_GLYPH
    color: Color = DEFAULT_TINKER_COLOR
    # Dormant after one service, like a spent shrine: the tile
    # stays floor and he stays drawn, but the bench is closed.
    spent: bool = False


def place_tinker(
    grid: Grid,
    rooms: list[Room],
    settings: TinkerSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Tinker | None:
    """Place this floor's tinker deterministically, or return None.

    Mirrors ``core/merchant.place_merchant``: the chance roll and
    tile choice draw from one caller-seeded RNG (the game passes
    level seed + 39) over sorted candidates in rooms beyond the
    spawn room — outside the boss room on boss floors — excluding
    every ``occupied`` tile. Same seed and level, same tinker (or
    same absence).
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
    return Tinker(
        position=rng.choice(candidates),
        name=settings.name,
        glyph=settings.glyph,
        color=settings.color,
    )


def tinker_remove_cost(settings: TinkerSettings, level: int) -> int:
    """Gold price of stripping an enchantment at ``level``.

    Base + per-level, deliberately under the forge shrine's imbue
    (30 + 10 per depth): stripping only destroys, so it costs
    about half an imbue — 30 gold at depth 3, 40 at depth 5,
    65 at depth 10 with the shipped data.
    """
    return settings.remove_base_cost + settings.remove_cost_per_level * max(
        1, level
    )


def tinker_reroll_cost(settings: TinkerSettings, level: int) -> int:
    """Gold price of rerolling an enchantment at ``level``.

    Base + per-level, a little above the forge shrine's imbue
    (30 + 10 per depth): a reroll targets a weapon that already
    carries an enchantment and guarantees a different one, so it
    costs 70 gold at depth 3, 90 at depth 5, 140 at depth 10 with
    the shipped data.
    """
    return settings.reroll_base_cost + settings.reroll_cost_per_level * max(
        1, level
    )


def choose_reroll_enchantment(
    rng: random.Random,
    enchantments: tuple[Enchantment, ...],
    *,
    kind: str,
    level: int,
    exclude_key: str,
) -> Enchantment | None:
    """Weighted pick among legal enchantments except ``exclude_key``.

    The reroll pool is exactly the forge shrine's offer pool for
    ``kind``/``level`` minus the carried enchantment, so a reroll
    can land on anything an imbue could — except the enchantment
    being replaced. None when nothing else is legal at this depth
    (at depth 3, say, where ``plus_one`` is the only weapon
    enchantment and the weapon already carries it).
    """
    pool = tuple(
        enchantment
        for enchantment in enchantments
        if enchantment.key != exclude_key
    )
    return choose_enchantment(rng, pool, kind=kind, level=level)
