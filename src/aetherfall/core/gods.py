"""God shrines: choose one patron per run, boon and bane together.

A god shrine is a rare altar (level 2+, 30% of floors, at most one
per floor) offering a choice of three patrons.  The hero may carry
exactly one patron at a time; stepping on a later god shrine offers
the other three, so switching is possible but always trades the old
boon *and* bane for the new pair — there is no patron without a
price, and no stacking.

Placement mirrors the healing/ward shrines: its own floor-seeded RNG
stream (the game passes level seed + 25), placed last on a tile
nothing else claimed, beyond the spawn room and outside the boss
room, so adding god shrines never changes a seed's layout or spawns.
The three offered patrons are drawn from the same stream after the
tile, excluding the patron already carried when the floor was
generated, so the offer is deterministic for a seed/level/patron.

Effects split two ways, like relics/talents on sibling branches:

* Baked deltas (melee attack, defense, max HP) fold into the hero
  fighter on choosing and revert exactly on switching; HP clamps to
  a lowered max, and shedding a max-HP penalty never heals.
* Derived deltas (bow damage, potion healing, descend healing,
  heal-on-kill) are read from the carried patron at the point of
  use, so a save/load can never double-apply them.  The patron key
  itself is the only run state saved (additive ``patron`` field).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

GOD_SHRINE_MIN_LEVEL = 2
GOD_SHRINE_CHANCE = 0.3
GOD_SHRINE_GLYPH = "Ω"
GOD_SHRINE_COLOR: Color = (240, 200, 90)


@dataclass(frozen=True)
class Patron:
    """One god: a run-long boon welded to a run-long bane."""

    key: str
    name: str
    title: str
    glyph: str
    color: Color
    boon_text: str
    bane_text: str
    attack_delta: int = 0
    defense_delta: int = 0
    max_hp_delta: int = 0
    bow_damage_delta: int = 0
    potion_heal_delta: int = 0
    descend_heal_delta: int = 0
    kill_heal: int = 0

    @property
    def summary(self) -> str:
        return f"{self.boon_text}; {self.bane_text}"


PATRONS: dict[str, Patron] = {
    patron.key: patron
    for patron in (
        Patron(
            key="kaelith",
            name="Kaelith",
            title="the War Saint",
            glyph="K",
            color=(235, 90, 70),
            boon_text="+2 melee attack",
            bane_text="-4 max HP",
            attack_delta=2,
            max_hp_delta=-4,
        ),
        Patron(
            key="sylune",
            name="Sylune",
            title="the Moon Huntress",
            glyph="S",
            color=(150, 200, 255),
            boon_text="+2 bow damage",
            bane_text="-1 defense",
            defense_delta=-1,
            bow_damage_delta=2,
        ),
        Patron(
            key="morvain",
            name="Morvain",
            title="the Grave Shepherd",
            glyph="M",
            color=(170, 140, 230),
            boon_text="heal 1 HP whenever a foe falls",
            bane_text="healing potions restore 5 less HP",
            potion_heal_delta=-5,
            kill_heal=1,
        ),
        Patron(
            key="thessa",
            name="Thessa",
            title="the Deep Mother",
            glyph="T",
            color=(110, 220, 170),
            boon_text="+2 defense",
            bane_text="descending restores 3 less HP",
            defense_delta=2,
            descend_heal_delta=-3,
        ),
    )
}
PATRON_ORDER = tuple(PATRONS)


def patron_for_key(key: object) -> Patron | None:
    """The patron named by ``key``, or None for none/unknown."""
    if isinstance(key, str):
        return PATRONS.get(key)
    return None


@dataclass
class GodShrine:
    """One placed god shrine and the patrons it offers."""

    position: Point
    offered: tuple[str, ...]
    spent: bool = False
    glyph: str = GOD_SHRINE_GLYPH
    color: Color = GOD_SHRINE_COLOR


def place_god_shrine(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
    patron_key: str | None = None,
) -> GodShrine | None:
    """Place this floor's god shrine deterministically, or None.

    ``occupied`` must include every claimed tile (hero, stairs,
    enemies, items, traps, doors/alcove, other shrines).  The chance
    roll, tile choice, and patron offer draw from one RNG seeded by
    the caller, in that order, over sorted candidates.
    """
    if level < GOD_SHRINE_MIN_LEVEL or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= GOD_SHRINE_CHANCE:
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
    position = rng.choice(candidates)
    pool = [key for key in PATRON_ORDER if key != patron_key]
    offered = tuple(rng.sample(pool, 3))
    return GodShrine(position=position, offered=offered)


def god_shrine_at(
    shrine: GodShrine | None, position: Point
) -> GodShrine | None:
    if shrine is not None and shrine.position == position:
        return shrine
    return None


def apply_patron(fighter: Fighter, patron: Patron) -> None:
    """Fold ``patron``'s baked deltas into ``fighter``."""
    fighter.attack += patron.attack_delta
    fighter.defense += patron.defense_delta
    fighter.max_hp = max(1, fighter.max_hp + patron.max_hp_delta)
    fighter.hp = min(fighter.hp, fighter.max_hp)


def revert_patron(fighter: Fighter, patron: Patron) -> None:
    """Undo :func:`apply_patron` exactly; never heals."""
    fighter.attack -= patron.attack_delta
    fighter.defense -= patron.defense_delta
    fighter.max_hp = max(1, fighter.max_hp - patron.max_hp_delta)
    fighter.hp = min(fighter.hp, fighter.max_hp)


def switch_patron(
    fighter: Fighter,
    current_key: str | None,
    new_key: str,
) -> Patron:
    """Revert the old patron (if any) and apply ``new_key``."""
    current = patron_for_key(current_key)
    if current is not None:
        revert_patron(fighter, current)
    new = PATRONS[new_key]
    apply_patron(fighter, new)
    return new


def validate_offered(value: object) -> tuple[str, ...] | None:
    """A saved offer: exactly three distinct known patron keys."""
    if (
        isinstance(value, list)
        and len(value) == 3
        and all(isinstance(key, str) and key in PATRONS for key in value)
        and len(set(value)) == 3
    ):
        return tuple(value)
    return None
