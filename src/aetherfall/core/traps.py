"""Data-driven trap tiles: hidden until spotted or stepped on.

Trap definitions live in ``data/traps.json`` (``spike_trap`` deals flat
damage, ``snare_trap`` inflicts stun). Placement is deterministic for
a given floor seed and avoids the hero's spawn room, the stairs, enemy
and item spawns, and other traps, so a floor's layout, enemies, and
items are exactly what they were before traps existed — traps only
occupy tiles nothing else claimed.

Rules (kept small and predictable, like status effects):

* A trap is hidden until the hero steps on it or spots it from an
  adjacent visible tile; once revealed it stays revealed (and marked
  on the minimap once its tile is explored), even from memory.
* A revealed trap is still dangerous: stepping on it triggers it.
  Walking around a spotted trap is the intended counterplay.
* Each trap triggers exactly once, only for the hero. A triggered
  trap is spent and safe to stand on afterwards.
* Spike damage is flat: armor does not reduce it. Snare stun uses the
  normal stun rules, including stun immunity — a steadied hero shakes
  the snare off, but the trap is still spent.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

# Traps per floor grow slowly with depth, capped so late floors stay
# readable: 2 on level 1, +1 every two levels, at most 6.
BASE_TRAP_COUNT = 2
MAX_TRAP_COUNT = 6


@dataclass
class Trap:
    """One placed trap tile on the current floor."""

    key: str
    name: str
    position: tuple[int, int]
    damage: int = 0
    status_key: str | None = None
    color: tuple[int, int, int] = (255, 255, 255)
    glyph: str = "^"
    revealed: bool = False
    triggered: bool = False


def trap_from_template(
    key: str, template: dict, position: tuple[int, int]
) -> Trap:
    """Build a placed trap from a ``data/traps.json`` entry."""
    return Trap(
        key=key,
        name=template["name"],
        position=position,
        damage=int(template.get("damage", 0)),
        status_key=template.get("status_on_hit"),
        color=tuple(template.get("color", (255, 255, 255))),
        glyph=str(template.get("glyph", "^"))[:1] or "^",
    )


def trap_count(level: int) -> int:
    """How many traps a floor of ``level`` tries to place."""
    return min(BASE_TRAP_COUNT + max(0, level - 1) // 2, MAX_TRAP_COUNT)


def place_traps(
    grid: Grid,
    rooms: list[Room],
    templates: dict,
    *,
    seed: int,
    level: int,
    occupied: set[tuple[int, int]],
) -> list[Trap]:
    """Place this floor's traps deterministically.

    Candidates are floor tiles in rooms beyond the hero's spawn room
    (``rooms[0]``) that nothing else occupies — ``occupied`` must
    include the hero spawn, the stairs, and every enemy/item spawn.
    Candidates are shuffled with a floor-seeded RNG and taken greedily
    with no two traps adjacent, so the same seed and level always
    produce the same traps. Trap types cycle through the data file
    (shuffled), so both kinds appear whenever at least two are placed.
    Fewer traps are placed when a floor has too few candidate tiles.
    """
    if not templates or len(rooms) < 2:
        return []
    candidates = sorted(
        {
            (x, y)
            for room in rooms[1:]
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    rng = random.Random(seed)
    rng.shuffle(candidates)
    positions: list[tuple[int, int]] = []
    for position in candidates:
        if len(positions) >= trap_count(level):
            break
        if any(
            max(abs(position[0] - other[0]), abs(position[1] - other[1])) <= 1
            for other in positions
        ):
            continue
        positions.append(position)
    keys = sorted(templates)
    plan = [keys[index % len(keys)] for index in range(len(positions))]
    rng.shuffle(plan)
    return [
        trap_from_template(key, templates[key], position)
        for key, position in zip(plan, positions, strict=True)
    ]


def trap_at(traps: list[Trap], position: tuple[int, int]) -> Trap | None:
    for trap in traps:
        if trap.position == position:
            return trap
    return None


def reveal_adjacent_traps(
    traps: list[Trap],
    hero_position: tuple[int, int],
    visible: set[tuple[int, int]],
) -> list[Trap]:
    """Reveal hidden traps the hero can spot from an adjacent tile.

    Spotting needs the trap tile to be currently visible, so a trap
    diagonally adjacent through a wall corner is not revealed through
    the wall. Returns the newly revealed traps (for log messages);
    already-revealed traps stay revealed forever.
    """
    spotted = []
    for trap in traps:
        if trap.revealed:
            continue
        dx = abs(trap.position[0] - hero_position[0])
        dy = abs(trap.position[1] - hero_position[1])
        if max(dx, dy) <= 1 and trap.position in visible:
            trap.revealed = True
            spotted.append(trap)
    return spotted
