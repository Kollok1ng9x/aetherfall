"""The Beastmaster: a friendly NPC who trains or recruits companions.

Design (conservative, deterministic, additive — the merchant's,
tinker's, cartographer's, and alchemist's family rules):

* The Beastmaster is a friendly NPC on some floors from level 2
  (``data/beastmaster.json`` tunes chance/prices), once the
  companion system is in play. Placement mirrors the
  alchemist's: its own RNG stream (the game passes level
  seed + 46, after every other stream), rooms beyond the spawn
  room, never on the stairs, a trap/door/shrine/item/enemy tile,
  the merchant's, tinker's, cartographer's, or alchemist's
  tile, and outside the boss room on boss floors — so adding
  the Beastmaster never moves a seed's layout or spawns, and
  she is always reachable without a key. The tile stays floor
  in the grid; the hero bumps into the Beastmaster to open her
  choice overlay (like bumping the merchant, the choice itself
  is free). Enemies never target or displace the Beastmaster,
  and blink scrolls never land on her tile.
* She serves the hero's companion (see ``core/companion.py``),
  in one of two ways, priced in gold on the family's
  depth-scaled curves:

  - **Train** (25 + 5 per depth) — when a companion travels
    with the hero, she empowers THAT companion for the rest of
    the run. The boost is one per companion kind: the aether
    sprite's zap strikes for ``ZAP_DAMAGE`` + 1, and the moss
    pup's fetch also restores ``FETCH_HEAL`` of the hero's
    health on delivery. The training is recorded on the
    companion's run state (``CompanionState.empowered_kind``),
    so it is saved with the run and survives save/load; the
    other kind, if the hero later swaps to it, is untrained.
  - **Recruit** (50 + 10 per depth) — when the hero travels
    ALONE (no companion, or one dismissed), she instead offers
    to recruit either companion on the spot at the steeper
    fee. Recruiting reuses the companion choice's machinery
    exactly: the kind is set, the companion is summoned beside
    the hero, and the choice is persisted as a preference,
    exactly as answering the companion choice overlay does.
    A recruited companion arrives untrained.

* One service per Beastmaster: after a training or a
  recruitment her camp goes dormant for the floor (a spent
  shrine's "goes quiet" rule), so a floor's Beastmaster is a
  single decision. A companion already trained by kind, or a
  hero who cannot pay, is refused plainly and free — refusals
  consume nothing and she stays ready. Declining is free.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

BEASTMASTER_NAME = "Beastmaster"
BEASTMASTER_GLYPH = "Þ"
DEFAULT_BEASTMASTER_COLOR: Color = (198, 102, 55)
# The placement stream: level seed + 46. Streams +39 (frost /
# gambler's chest), +40 (tinker reroll), +41 (portal pair), +42
# (stormbrand / mimic roll), +43 (cartographer placement /
# venombrand proc), +44 (alchemist placement / voidbrand proc)
# and +45 (alchemist transmutation draw) are taken; +46 is the
# next free.
BEASTMASTER_STREAM_OFFSET = 46


@dataclass(frozen=True)
class BeastmasterSettings:
    """Validated beastmaster tuning from ``data/beastmaster.json``."""

    name: str = BEASTMASTER_NAME
    chance: float = 0.3
    min_level: int = 2
    glyph: str = BEASTMASTER_GLYPH
    color: Color = DEFAULT_BEASTMASTER_COLOR
    # Service prices: base + per-level gold, like the forge
    # shrine's imbue (see :func:`beastmaster_empower_cost` and
    # :func:`beastmaster_recruit_cost`).
    empower_base_cost: int = 25
    empower_cost_per_level: int = 5
    recruit_base_cost: int = 50
    recruit_cost_per_level: int = 10


DEFAULT_BEASTMASTER_SETTINGS = BeastmasterSettings()


def _cost(template: dict, field: str, fallback: int, cap: int) -> int:
    value = template.get(field, fallback)
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return min(cap, max(0, value))


def beastmaster_settings_from_template(
    template: object,
) -> BeastmasterSettings:
    """Build settings from a data entry, safely (merchant-style).

    Missing/invalid fields fall back field by field; ``chance``
    is clamped to [0, 1] and prices to small non-negative values,
    so a hand-edited ``data/beastmaster.json`` can tune the
    Beastmaster but never crash spawning or make a service cost
    a fortune.
    """
    defaults = DEFAULT_BEASTMASTER_SETTINGS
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
    return BeastmasterSettings(
        name=name,
        chance=min(1.0, max(0.0, float(chance))),
        min_level=max(1, min_level),
        glyph=glyph[:1],
        color=color,
        empower_base_cost=_cost(
            template, "empower_base_cost", defaults.empower_base_cost, 500
        ),
        empower_cost_per_level=_cost(
            template,
            "empower_cost_per_level",
            defaults.empower_cost_per_level,
            100,
        ),
        recruit_base_cost=_cost(
            template, "recruit_base_cost", defaults.recruit_base_cost, 500
        ),
        recruit_cost_per_level=_cost(
            template,
            "recruit_cost_per_level",
            defaults.recruit_cost_per_level,
            100,
        ),
    )


@dataclass
class Beastmaster:
    """The friendly beastmaster on the current floor, if any."""

    position: Point
    name: str = BEASTMASTER_NAME
    glyph: str = BEASTMASTER_GLYPH
    color: Color = DEFAULT_BEASTMASTER_COLOR
    # Dormant after one service, like a spent shrine: the tile
    # stays floor and she stays drawn, but the camp is closed.
    spent: bool = False


def place_beastmaster(
    grid: Grid,
    rooms: list[Room],
    settings: BeastmasterSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Beastmaster | None:
    """Place this floor's beastmaster deterministically, or None.

    Mirrors ``core/alchemist.place_alchemist``: the chance roll
    and tile choice draw from one caller-seeded RNG (the game
    passes level seed + 46) over sorted candidates in rooms
    beyond the spawn room — outside the boss room on boss
    floors — excluding every ``occupied`` tile. Same seed and
    level, same beastmaster (or same absence).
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
    return Beastmaster(
        position=rng.choice(candidates),
        name=settings.name,
        glyph=settings.glyph,
        color=settings.color,
    )


def beastmaster_empower_cost(
    settings: BeastmasterSettings, level: int
) -> int:
    """Gold fee to train the current companion at ``level``.

    Base + per-level, the cartographer's curve: 35 gold at
    depth 2, 50 at depth 5, 75 at depth 10 with the shipped
    data.
    """
    return settings.empower_base_cost + settings.empower_cost_per_level * max(
        1, level
    )


def beastmaster_recruit_cost(
    settings: BeastmasterSettings, level: int
) -> int:
    """Gold fee to recruit a companion mid-run at ``level``.

    Base + per-level on the forge shrine's steeper curve —
    a whole companion is worth more than a training: 70 gold
    at depth 2, 100 at depth 5, 150 at depth 10 with the
    shipped data.
    """
    return settings.recruit_base_cost + settings.recruit_cost_per_level * max(
        1, level
    )
