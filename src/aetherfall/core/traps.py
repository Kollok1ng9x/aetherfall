"""Data-driven trap tiles: hidden until spotted or stepped on.

Trap definitions live in ``data/traps.json`` (``spike_trap`` deals flat
damage, ``snare_trap`` inflicts stun, ``dart_trap`` telegraphs a shot
down its row, ``alarm_trap`` alerts nearby enemies, and
``teleport_trap`` relocates the hero to a safe tile). New kinds are
level-gated (``min_level``) and weighted (``weight``) so early floors
stay spike/snare and the classics remain the most common. Placement is deterministic for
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
* A dart trap only *arms* when stepped on (a loud click, no damage).
  At the end of the hero's next turn it fires once if the hero is
  still in its row within ``range`` with clear sight —
  moving off the line (or behind a wall) is the counterplay, and the
  trap is spent either way. Dart damage is flat and conservative.
* An alarm trap deals no damage: living non-boss enemies within
  ``radius`` become alerted for ``duration`` turns and hunt the hero
  even beyond normal aggro range; the alert then expires.
* A teleport trap deals no damage: the hero is moved to a random
  safe floor tile (never stairs/enemy/item/trap/shrine/door tiles),
  deterministically for the run state.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable
from aetherfall.core.ranged import has_line_of_sight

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
    # Additive variety fields (older saves load with the defaults):
    # effect "" is the classic damage/status behaviour.
    effect: str = ""
    range: int = 4
    radius: int = 10
    duration: int = 6
    armed: bool = False
    armed_at_turn: int = -1
    # Hotseat co-op: which hero armed a dart trap (0 solo/P1); it
    # fires at the end of that hero's next action, not the partner's.
    armed_by: int = 0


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
        effect=str(template.get("effect", "")),
        range=max(1, int(template.get("range", 4))),
        radius=max(1, int(template.get("radius", 10))),
        duration=max(1, int(template.get("duration", 6))),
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
    produce the same traps. Trap types are drawn from a weighted bag
    of the kinds unlocked at this level (``min_level``/``weight`` in
    the data file), shuffled with the same RNG, so classics stay most
    common and new kinds phase in with depth. Fewer traps are placed
    when a floor has too few candidate tiles.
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
    bag: list[str] = []
    for key in sorted(templates):
        template = templates[key]
        if level < int(template.get("min_level", 1)):
            continue
        bag.extend([key] * max(1, int(template.get("weight", 1))))
    if not bag:  # every kind gated above this level: fall back to all
        bag = sorted(templates)
    rng.shuffle(bag)
    # Greedy no-repeat-adjacent draw so a floor mixes kinds (floor 1
    # always gets one spike and one snare) while weights still govern
    # the overall mix on deeper floors.
    plan: list[str] = []
    pool = list(bag)
    while len(plan) < len(positions):
        if not pool:
            pool = list(bag)
            rng.shuffle(pool)
        pick = next(
            (key for key in pool if not plan or key != plan[-1]), pool[0]
        )
        pool.remove(pick)
        plan.append(pick)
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


def dart_threatens(
    trap: Trap, hero_position: tuple[int, int], grid: Grid
) -> bool:
    """True if an armed dart trap's shot would hit the hero now.

    The dart travels along the trap's row up to ``range`` tiles;
    standing on the trap itself counts, walls block the shot. Row
    only (not column) so stepping up or down always dodges it.
    """
    if hero_position[1] != trap.position[1]:
        return False
    if abs(hero_position[0] - trap.position[0]) > trap.range:
        return False
    return has_line_of_sight(grid, trap.position, hero_position)
