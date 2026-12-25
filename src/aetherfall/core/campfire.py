"""Campfire rest sites: one choice, once per floor, in a safe zone.

A campfire is a rare floor feature (25% of floors from level 2, at
most one per floor) placed last on its own RNG stream (level seed
+ 24) on a tile nothing else claimed, so adding campfires never
changes a seed's layout, spawns, items, traps, doors, shrines,
pillars, vault, or decor — only the campfire itself is new. Like a
shrine it avoids the spawn room and, on boss floors, the boss room,
so it is a breather found on the way, never inside the arena.

Stepping onto a ready campfire opens a free choice overlay (the
move that stepped there is the turn; choosing costs one more turn,
declining with Esc is free and leaves the fire ready — step off
and back on, or wait on the tile, to reconsider):

1. **Rest** — heal 35% of max HP and cure poison.
2. **Fletch arrows** — gain 6 arrows and +1 bow damage for the
   rest of the run (capped at +3; at the cap the arrows still
   come, so the choice is never a dead pick).
3. **Sharpen weapon** — +1 melee attack for the rest of the run
   (capped at +3; at the cap the choice is refused, never wasted).

Rest is refused at full HP with no poison to cure, exactly like a
healing shrine at full HP: a choice that would do nothing never
spends the fire. The sharpen/arrow bonuses live on the hero
(``sharpen_bonus`` / ``arrow_bonus``), survive equipping a better
weapon, and save additively.

Safe zone: while the fire is ready, the campfire tile and its
eight neighbours are a firelight truce. Enemies will not step into
the zone, cannot aim at or attack a hero standing in it (held aim
is cleared), and the hero cannot attack out of it either (melee,
bow, bombs, and whirlwind are refused for free — step out to
fight), so the zone can never be a sniping perch. The truce also
covers the enemy phase of the turn spent choosing, so resting is
never punished; once the choice is made the fire dies to embers
and the zone ends. A spent campfire is ordinary walkable floor.
The tile stays floor in the grid, so FOV and pathfinding need no
special cases beyond the truce checks in the front end. Blink and
teleport traps never land on the campfire tile.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import Grid, Room, is_walkable
from aetherfall.core.status import cure_status, get_status

Point = tuple[int, int]
Color = tuple[int, int, int]

CAMPFIRE_MIN_LEVEL = 2
CAMPFIRE_CHANCE = 0.25
CAMPFIRE_GLYPH = "c"
CAMPFIRE_COLOR: Color = (255, 150, 60)
REST_HEAL_FRACTION = 0.35
FLETCH_ARROWS = 6
MAX_CAMPFIRE_BONUS = 3
CAMPFIRE_CHOICES = ("rest", "fletch", "sharpen")


@dataclass
class Campfire:
    """One placed campfire on the current floor."""

    position: Point
    spent: bool = False
    # What was chosen ("rest"/"fletch"/"sharpen"); "" while ready.
    # Saved so a spent fire remembers how it was used.
    choice: str = ""


def place_campfire(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Campfire | None:
    """Place this floor's campfire deterministically, or None.

    ``occupied`` must include every tile another system claimed
    (hero, stairs, enemies, items, traps, doors, shrines, pillars,
    vault, decor). The chance roll and tile choice draw from one
    RNG seeded by the caller (level seed + 24) over sorted
    candidates beyond the spawn room — and outside the boss room
    on boss floors — so the same seed and level always produce the
    same campfire (or the same absence).
    """
    if level < CAMPFIRE_MIN_LEVEL or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= CAMPFIRE_CHANCE:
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
    return Campfire(position=rng.choice(candidates))


def campfire_at(
    campfires: list[Campfire], position: Point
) -> Campfire | None:
    for campfire in campfires:
        if campfire.position == position:
            return campfire
    return None


def safe_tiles(campfire: Campfire) -> set[Point]:
    """The firelight truce zone: the fire and its eight neighbours."""
    x, y = campfire.position
    return {
        (x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
    }


def in_safe_zone(campfire: Campfire, position: Point) -> bool:
    return position in safe_tiles(campfire)


def rest_healing(fighter: Fighter) -> int:
    """HP resting would restore now; 0 at full HP or when dead."""
    if not fighter.is_alive or fighter.hp >= fighter.max_hp:
        return 0
    amount = max(1, round(fighter.max_hp * REST_HEAL_FRACTION))
    return min(amount, fighter.max_hp - fighter.hp)


def choice_available(choice: str, fighter: Fighter) -> bool:
    """Whether ``choice`` would do anything for ``fighter`` now.

    Rest needs missing HP or poison to cure; sharpen needs room
    under the bonus cap; fletching always yields arrows. An
    unavailable choice is refused, never spent.
    """
    if choice == "rest":
        return rest_healing(fighter) > 0 or (
            fighter.is_alive
            and get_status(fighter, "poison") is not None
        )
    if choice == "fletch":
        return fighter.is_alive
    if choice == "sharpen":
        return (
            fighter.is_alive
            and fighter.sharpen_bonus < MAX_CAMPFIRE_BONUS
        )
    return False


@dataclass(frozen=True)
class CampfireOutcome:
    """Result of a campfire choice (``spent`` False = refused)."""

    spent: bool
    choice: str = ""
    healed: int = 0
    cured_poison: bool = False
    arrows_gained: int = 0
    arrow_bonus: int = 0  # hero's total after the choice
    sharpen_bonus: int = 0  # hero's total after the choice


def apply_campfire_choice(
    campfire: Campfire,
    fighter: Fighter,
    inventory: dict[str, int],
    choice: str,
) -> CampfireOutcome:
    """Apply one campfire choice exactly once; refuse no-ops.

    A spent fire, an unknown choice, a dead hero, and a choice
    with no benefit (see ``choice_available``) all return
    ``spent=False`` and change nothing.
    """
    if (
        campfire.spent
        or choice not in CAMPFIRE_CHOICES
        or not choice_available(choice, fighter)
    ):
        return CampfireOutcome(spent=False)
    healed = 0
    cured = False
    arrows = 0
    if choice == "rest":
        healed = rest_healing(fighter)
        fighter.hp += healed
        cured = cure_status(fighter, "poison")
    elif choice == "fletch":
        arrows = FLETCH_ARROWS
        inventory["arrows"] = inventory.get("arrows", 0) + arrows
        fighter.arrow_bonus = min(
            MAX_CAMPFIRE_BONUS, fighter.arrow_bonus + 1
        )
    else:  # sharpen
        fighter.sharpen_bonus = min(
            MAX_CAMPFIRE_BONUS, fighter.sharpen_bonus + 1
        )
    campfire.spent = True
    campfire.choice = choice
    return CampfireOutcome(
        spent=True,
        choice=choice,
        healed=healed,
        cured_poison=cured,
        arrows_gained=arrows,
        arrow_bonus=fighter.arrow_bonus,
        sharpen_bonus=fighter.sharpen_bonus,
    )
