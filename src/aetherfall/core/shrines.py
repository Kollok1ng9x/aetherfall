"""Healing shrine interactable: one meaningful heal, once per shrine.

Rules live in ``data/shrines.json`` (the ``healing_shrine`` entry) so
the heal amount and frequency are data, not code::

    {"healing_shrine": {"name": "Healing Shrine", "heal_fraction": 0.4,
                        "min_level": 2, "chance": 0.5, "glyph": "&",
                        "color": [95, 235, 170]}}

Design (kept small and predictable, like traps and locked doors):

* From ``min_level`` (2), each floor has a ``chance`` (50%) to hold
  one shrine — some floors, not every floor, so potions still matter.
  Placement uses its own floor-seeded RNG stream (level seed + 6,
  after enemies/items/traps/elites/doors) and runs last, on a tile
  nothing else claimed, so adding shrines never changes a seed's
  layout, enemy/item/trap/door spawns, or elites — only the shrine
  itself is new.
* Candidates are floor tiles in rooms beyond the hero's spawn room,
  excluding the stairs, hero spawn, locked-door tile and alcove,
  traps, enemies (including the boss), and every floor item
  (guaranteed items included), via the caller's ``occupied`` set.
  Normal rooms are all reachable without a key (the locked alcove
  is the only sealed tile and is never a candidate), so a shrine is
  always reachable without unlocking anything. On boss floors the
  stairs/boss room is also excluded: the shrine is a pre-boss
  breather elsewhere on the floor, never a heal inside the arena.
* Interaction is stepping onto the shrine tile, like pickups and
  traps — no new key to learn. While hurt, stepping on an unused
  shrine heals ``heal_fraction`` of max HP (rounded, at least 1,
  capped at max HP) and spends it; the move itself is the turn, so
  enemies still act afterwards. At full HP stepping on it spends
  nothing (the game logs a hint) — leave and step back on when
  hurt. A spent shrine is ordinary walkable floor: crossing it
  costs only the normal move, never an extra turn. Standing on a
  shrine and waiting does not use it; only stepping onto it does.
* The shrine tile stays floor in the grid, so field of view, line
  of sight, and enemy pathfinding treat it as passable with no
  special cases. Enemies may path over or stand on it; they never
  use it and it never heals them. Blink scrolls never land on a
  shrine (see ``core/blink.py``), so a blink cannot spend one by
  accident. Healing does not cure poison or any other status.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

DEFAULT_SHRINE_COLOR: Color = (95, 235, 170)


@dataclass(frozen=True)
class ShrineSettings:
    """Validated shrine tuning from ``data/shrines.json``."""

    key: str = "healing_shrine"
    name: str = "Healing Shrine"
    heal_fraction: float = 0.4
    min_level: int = 2
    chance: float = 0.5
    glyph: str = "&"
    color: Color = DEFAULT_SHRINE_COLOR


DEFAULT_SHRINE_SETTINGS = ShrineSettings()


@dataclass
class Shrine:
    """One placed healing shrine on the current floor."""

    key: str
    name: str
    position: Point
    heal_fraction: float = 0.4
    color: Color = DEFAULT_SHRINE_COLOR
    glyph: str = "&"
    spent: bool = False


def shrine_settings_from_template(
    key: str, template: object
) -> ShrineSettings:
    """Build settings from a data entry, safely.

    Missing or invalid fields fall back to the defaults field by
    field (mirroring elite settings), so a hand-edited
    ``data/shrines.json`` can tune shrines but never crash spawning
    or produce a shrine that heals nothing / more than full HP:
    ``heal_fraction`` is clamped to (0, 1] and ``chance`` to [0, 1].
    """
    if not isinstance(template, dict):
        return ShrineSettings(key=key)

    def _text(field: str, fallback: str) -> str:
        value = template.get(field, fallback)
        return value if isinstance(value, str) and value else fallback

    def _float(field: str, fallback: float) -> float:
        value = template.get(field, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return fallback
        return float(value)

    min_level = template.get("min_level", DEFAULT_SHRINE_SETTINGS.min_level)
    if isinstance(min_level, bool) or not isinstance(min_level, int):
        min_level = DEFAULT_SHRINE_SETTINGS.min_level
    glyph = _text("glyph", DEFAULT_SHRINE_SETTINGS.glyph)
    raw_color = template.get("color", DEFAULT_SHRINE_COLOR)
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
        color = DEFAULT_SHRINE_COLOR
    return ShrineSettings(
        key=key,
        name=_text("name", DEFAULT_SHRINE_SETTINGS.name),
        heal_fraction=min(
            1.0,
            max(
                0.01,
                _float(
                    "heal_fraction", DEFAULT_SHRINE_SETTINGS.heal_fraction
                ),
            ),
        ),
        min_level=max(1, min_level),
        chance=min(
            1.0, max(0.0, _float("chance", DEFAULT_SHRINE_SETTINGS.chance))
        ),
        glyph=glyph[:1],
        color=color,
    )


def shrine_from_settings(
    settings: ShrineSettings, position: Point
) -> Shrine:
    """Build a placed shrine from validated settings."""
    return Shrine(
        key=settings.key,
        name=settings.name,
        position=position,
        heal_fraction=settings.heal_fraction,
        color=settings.color,
        glyph=settings.glyph,
    )


def place_shrine(
    grid: Grid,
    rooms: list[Room],
    settings: ShrineSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Shrine | None:
    """Place this floor's shrine deterministically, or return None.

    ``occupied`` must include the hero spawn, the stairs, every
    enemy/item/trap tile, and any locked-door tile and alcove, so a
    shrine never replaces or shares a tile with any of them. The
    chance roll and the tile choice draw from one RNG seeded by the
    caller (the game passes level seed + 6), in that order, over
    sorted candidates — the same seed and level always produce the
    same shrine (or the same absence). Floors below ``min_level``,
    floors whose roll fails, and floors with no legal candidate
    simply have no shrine.
    """
    if level < settings.min_level or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= settings.chance:
        return None
    # Beyond the spawn room; on boss floors also outside the
    # stairs/boss room (the last room), so the heal is found before
    # the arena rather than inside it.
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
    return shrine_from_settings(settings, rng.choice(candidates))


def shrine_at(shrines: list[Shrine], position: Point) -> Shrine | None:
    for shrine in shrines:
        if shrine.position == position:
            return shrine
    return None


def shrine_healing(shrine: Shrine, hp: int, max_hp: int) -> int:
    """HP ``shrine`` would restore right now; 0 if spent or full.

    ``heal_fraction`` of max HP, rounded to the nearest whole HP and
    at least 1 for a hurt hero, capped at the missing HP so healing
    never exceeds max HP.
    """
    if shrine.spent or hp >= max_hp or hp <= 0:
        return 0
    amount = max(1, round(max_hp * shrine.heal_fraction))
    return min(amount, max_hp - hp)


def use_shrine(shrine: Shrine, fighter: Fighter) -> int:
    """Heal ``fighter`` from ``shrine`` once; returns HP restored.

    A spent shrine, a full-HP hero, and a dead hero all restore 0
    and leave the shrine's state untouched, so stepping on a shrine
    at full HP never wastes it.
    """
    healed = shrine_healing(shrine, fighter.hp, fighter.max_hp)
    if healed <= 0:
        return 0
    fighter.hp += healed
    shrine.spent = True
    return healed
