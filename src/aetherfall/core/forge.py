"""Forge rooms: rare anvils that temper weapon or armor by one tier.

Design (kept small and predictable, like shrines):

* From level 3, each floor has a 22% chance to hold one forge —
  rare enough that finding one is an event, common enough that a
  deep run meets a few. Placement uses its own RNG stream (level
  seed + 26) and runs truly last, on a tile nothing else claimed
  (decor included), so adding forges never changes a seed's layout,
  spawns, shrines, pillars, vault, or decor — only the forge itself
  is new. The anvil sits near the centre of a room beyond the spawn
  room (never the boss room on boss floors), so the room reads as a
  forge room rather than a stray tile.
* Stepping onto a ready forge (or dash-landing, or waiting on it)
  opens a choice overlay after that turn resolves, so grabbing an
  upgrade mid-fight is never free. The hero tempers **weapon**
  (+1 melee attack tier) or **armor** (+1 defense tier), each capped
  at tier 3, and pays one of two ways — the tradeoff is the point:

  - **Items:** sacrifice consumables, weakest first (a bundle of 6
    arrows counts as one offering, then health potions, smoke,
    regeneration, stun, frost, blink, greater, elixir; brass keys
    are never taken). The overlay names exactly what will burn.
    Cost grows with the tier being bought: 2/3/4 offerings.
  - **Gold:** 25/50/75 gold for tiers 1/2/3, when a gold purse
    exists (``game.gold``; the merchant economy owns earning it —
    this module only spends it, so the forge works before and
    after that economy merges).

* Choosing costs a turn (hammering is loud work); declining with
  Esc is free and leaves the forge ready. One tempering per forge:
  afterwards it is cold, ordinary floor. Tiers live on the hero
  (``forge_weapon_bonus`` / ``forge_armor_bonus``), survive weapon
  and armor swaps, and are saved additively.
* The anvil tile stays floor in the grid, so FOV, line of sight,
  and enemy pathfinding treat it as passable. Enemies never use
  it. Blink and teleport destinations exclude it, so a teleport
  cannot spend or trigger one by accident.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]

FORGE_MIN_LEVEL = 3
FORGE_CHANCE = 0.22
FORGE_MAX_TIER = 3
FORGE_GLYPH = "F"
FORGE_CHOICES = ("weapon", "armor")

# Sacrifice order, weakest first: (inventory key, count per
# offering, display label). Arrows burn in bundles of six so a
# quiver is one offering, not six. Brass keys are never listed:
# a key is a door, not fuel.
SACRIFICE_ORDER: tuple[tuple[str, int, str], ...] = (
    ("arrows", 6, "arrows"),
    ("health_potion", 1, "health potion"),
    ("smoke_bomb", 1, "smoke bomb"),
    ("regeneration_potion", 1, "regeneration potion"),
    ("stun_bomb", 1, "stun bomb"),
    ("frost_bomb", 1, "frost bomb"),
    ("blink_scroll", 1, "blink scroll"),
    ("greater_health_potion", 1, "greater health potion"),
    ("elixir_of_vigor", 1, "elixir of vigor"),
)

_LABELS = {key: label for key, _per, label in SACRIFICE_ORDER}


@dataclass
class Forge:
    """One placed forge (anvil) on the current floor."""

    position: Point
    spent: bool = False
    # "weapon" / "armor" once tempered; "" while ready.
    choice: str = ""


def gold_cost(next_tier: int) -> int:
    """Gold price of buying tier ``next_tier`` (1..3): 25/50/75."""
    return 25 * max(1, next_tier)


def item_cost(next_tier: int) -> int:
    """Offerings needed to buy tier ``next_tier`` (1..3): 2/3/4."""
    return max(1, next_tier) + 1


def plan_sacrifice(
    inventory: dict[str, int], offerings: int
) -> dict[str, int] | None:
    """Weakest-first sacrifice plan, or None if the pack is short.

    Returns ``{key: count}`` to remove. Pure: the inventory is
    never mutated here, so the overlay can preview the exact cost
    and the game applies it only on a confirmed choice.
    """
    if offerings <= 0:
        return {}
    plan: dict[str, int] = {}
    remaining = offerings
    for key, per_offering, _label in SACRIFICE_ORDER:
        if remaining <= 0:
            break
        available = inventory.get(key, 0)
        if not isinstance(available, int) or isinstance(available, bool):
            continue
        units = available // per_offering
        take = min(units, remaining)
        if take:
            plan[key] = take * per_offering
            remaining -= take
    if remaining > 0:
        return None
    return plan


def apply_sacrifice(
    inventory: dict[str, int], plan: dict[str, int]
) -> None:
    """Remove a planned sacrifice from ``inventory`` in place."""
    for key, count in plan.items():
        inventory[key] = inventory.get(key, 0) - count


def sacrifice_text(plan: dict[str, int]) -> str:
    """Human list of a sacrifice, e.g. '6 arrows, 1 health potion'."""
    parts = []
    for key, _per, _label in SACRIFICE_ORDER:
        count = plan.get(key, 0)
        if count:
            label = _LABELS[key]
            if count != 1 and not label.endswith("s"):
                label += "s"
            parts.append(f"{count} {label}")
    return ", ".join(parts)


def place_forge(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Forge | None:
    """Place this floor's forge deterministically, or return None.

    ``occupied`` must include every tile anything else claimed
    (hero, stairs, enemies, items, traps, doors, shrines, pillars,
    vault, decor). The chance roll and room choice draw from one
    RNG seeded by the caller (the game passes level seed + 26);
    the anvil then takes the unclaimed floor tile nearest that
    room's centre, so it anchors the room. Floors below the
    minimum level, failed rolls, and rooms with no legal tile
    simply have no forge.
    """
    if level < FORGE_MIN_LEVEL or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= FORGE_CHANCE:
        return None
    candidate_rooms = rooms[1:-1] if boss_floor else rooms[1:]
    rooms_with_tiles: list[tuple[Room, list[Point]]] = []
    for room in candidate_rooms:
        tiles = [
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        ]
        if tiles:
            rooms_with_tiles.append((room, tiles))
    if not rooms_with_tiles:
        return None
    room, tiles = rng.choice(rooms_with_tiles)
    center = room.center
    position = min(
        tiles,
        key=lambda tile: (
            abs(tile[0] - center[0]) + abs(tile[1] - center[1]),
            tile,
        ),
    )
    return Forge(position=position)
