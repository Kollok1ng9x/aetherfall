"""Amulets: a third equipment slot, worn for one passive effect.

Armor and melee weapons are stat sticks — a bigger number wins and
the equip rule is "strictly better replaces". An amulet is a
different kind of gear: it grants one *passive* while worn, and the
passives are deliberately incomparable (more health, more defense,
richer gold drops, thorns). They still follow the house equip rule
— each passive carries a gear score and only a strictly better
score replaces the worn amulet — so a find is never silently
swapped in and the worn piece is never destroyed: a replaced
amulet drops back on the floor, exactly like armor and weapons.

Definitions live in ``data/items.json`` (kind ``amulet``, with a
``passive`` field naming a row of the table below); the passive
rules live here in code, like enchantments and relic effects, so a
data edit can rename or recolor an amulet but never invent a new
effect. The worn amulet's hook amounts are snapshotted onto the
fighter at equip time (the enchantment contract), so retuning this
table never rewrites a worn amulet mid-run.

Amulets join the guaranteed floor plan the way later gear families
did: from level 2, a per-floor chance rolled on its own RNG stream
(level seed + 38) appends at most one amulet, last in the plan, so
every earlier guaranteed item keeps its tile for a seed and a
floor without an amulet is exactly the floor it always was. Gear
is never merchant stock in this game, so amulets are not sold or
bought back at the merchant either — they are found, worn, and
swapped. The one exception is the Jeweler, a specialist NPC who
reworks the worn amulet itself (see ``core/jeweler.py``): his
re-cut swaps through :func:`force_equip_amulet` and his
appraisal sells through :func:`unequip_amulet`, so even his
services follow the normal equip/unequip rules below.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.items import Item


@dataclass(frozen=True)
class AmuletPassive:
    """One passive an amulet can carry: score plus hook amounts."""

    key: str
    summary: str  # plain-words effect text for logs, codex, guide
    score: int  # equip gear score; only a higher score replaces
    max_hp: int = 0
    defense: int = 0
    thorns: int = 0
    gold_percent: int = 0


PASSIVES: dict[str, AmuletPassive] = {
    passive.key: passive
    for passive in (
        AmuletPassive(
            key="vitality",
            summary="+5 max HP while worn",
            score=2,
            max_hp=5,
        ),
        AmuletPassive(
            key="ward",
            summary="+1 defense while worn",
            score=2,
            defense=1,
        ),
        AmuletPassive(
            key="greed",
            summary="foes drop 10% more gold while worn",
            score=1,
            gold_percent=10,
        ),
        AmuletPassive(
            key="briar",
            summary="melee attackers take 1 damage while worn",
            score=2,
            thorns=1,
        ),
    )
}

# The amulet items in data/items.json, in plan-append order for the
# floor roll. One key per passive.
AMULET_KEYS: tuple[str, ...] = (
    "vitality_amulet",
    "wardstone_amulet",
    "gilded_amulet",
    "briar_amulet",
)

# Floor-plan generation: one amulet on some floors from level 2,
# rolled on its own stream (level seed + 38; generation streams
# +1..+15, relics +21..+23, campfire +24, vault +28, font +30,
# curse +31, spears +33/+34, bounty +35, forge shrine +36/+37).
AMULET_MIN_LEVEL = 2
AMULET_CHANCE = 0.30
AMULET_RNG_OFFSET = 38


def passive_for(key: str) -> AmuletPassive | None:
    """The passive named ``key``, or None for an unknown key."""
    return PASSIVES.get(key)


def amulet_gear_score(passive_key: str) -> int:
    """Auto-equip value of an amulet passive; 0 for an unknown one."""
    passive = PASSIVES.get(passive_key)
    return passive.score if passive is not None else 0


def floor_amulet_key(level: int, level_seed: int) -> str | None:
    """The amulet the guaranteed floor plan appends, or None.

    Pure function of the level seed on its own stream (+38), so
    the roll is fixed before anything is placed and no other
    spawn moves — a floor whose roll fails is exactly the floor
    it was before amulets existed.
    """
    if level < AMULET_MIN_LEVEL:
        return None
    rng = random.Random(level_seed + AMULET_RNG_OFFSET)
    if rng.random() >= AMULET_CHANCE:
        return None
    return rng.choice(AMULET_KEYS)


def _apply_passive(fighter: Fighter, passive: AmuletPassive) -> None:
    """Turn ``passive`` on: snapshot its hooks onto the fighter.

    Vitality moves max HP directly (there is no derived max-HP
    property to fold into): wearing it grants the health, the
    level-growth rule — HP rises by the gain — so the hero is
    never left relatively worse off for putting it on.
    """
    fighter.amulet_defense = passive.defense
    fighter.amulet_thorns = passive.thorns
    fighter.amulet_gold_percent = passive.gold_percent
    if passive.max_hp:
        fighter.max_hp = max(1, fighter.max_hp + passive.max_hp)
        fighter.hp += passive.max_hp


def _revert_passive(fighter: Fighter, passive: AmuletPassive) -> None:
    """Turn ``passive`` off; HP clamps into the reduced maximum."""
    fighter.amulet_defense = 0
    fighter.amulet_thorns = 0
    fighter.amulet_gold_percent = 0
    if passive.max_hp:
        fighter.max_hp = max(1, fighter.max_hp - passive.max_hp)
        fighter.hp = min(fighter.hp, fighter.max_hp)


def unequip_amulet(fighter: Fighter) -> str:
    """Remove the worn amulet, reverting its passive; return its key.

    Returns "" when no amulet is worn. The game layer's swap path
    drops the returned key back on the floor, like replaced armor.
    """
    if not fighter.amulet_key:
        return ""
    passive = PASSIVES.get(fighter.amulet_passive)
    if passive is not None:
        _revert_passive(fighter, passive)
    removed = fighter.amulet_key
    fighter.amulet_key = ""
    fighter.amulet_name = ""
    fighter.amulet_passive = ""
    fighter.amulet_score = 0
    return removed


def equip_amulet(fighter: Fighter, item: Item) -> tuple[bool, str, str]:
    """Try to equip ``item`` in ``fighter``'s single amulet slot.

    Mirrors :func:`aetherfall.core.items.equip_armor`: only a
    strictly better amulet (by passive gear score) replaces the
    worn one, so an equal or weaker find is left where it lies and
    the worn amulet is never destroyed. Returns ``(equipped,
    message, replaced_key)``; ``replaced_key`` names the amulet
    taken off ("" if none), which the game layer drops back on
    the floor.
    """
    passive = PASSIVES.get(item.passive) if item.kind == "amulet" else None
    if passive is None:
        return False, f"The {item.name} cannot be worn as an amulet.", ""
    if passive.score <= fighter.amulet_score:
        worn = fighter.amulet_name or "current amulet"
        return (
            False,
            (
                f"You leave the {item.name} ({passive.summary}); "
                f"your {worn} is as good or better."
            ),
            "",
        )
    replaced_name = fighter.amulet_name
    replaced_key = unequip_amulet(fighter)
    fighter.amulet_key = item.key
    fighter.amulet_name = item.name
    fighter.amulet_passive = passive.key
    fighter.amulet_score = passive.score
    _apply_passive(fighter, passive)
    message = f"You equip the {item.name} ({passive.summary})."
    if replaced_name:
        message += f" You drop the {replaced_name}."
    return True, message, replaced_key


def force_equip_amulet(fighter: Fighter, item: Item) -> tuple[bool, str]:
    """Equip ``item`` in the amulet slot, replacing regardless of score.

    The Jeweler's re-cut path (see ``core/jeweler.py``): unlike
    :func:`equip_amulet`, whose strictly-better rule protects a
    worn amulet from a casual floor find, a paid re-cut always
    lands — the replacement was guaranteed *different*, not
    better. The swap itself is the normal one: the worn amulet
    comes off through :func:`unequip_amulet` (its passive
    reverts, Vitality's max-HP loss clamping current HP down)
    and the new one goes on through the same snapshot
    :func:`equip_amulet` applies (Vitality raising max HP and
    healing with it), so every hook updates exactly as a normal
    amulet change. The replaced key is NOT returned for a floor
    drop — the Jeweler consumes the old piece in the re-cutting;
    the game layer simply leaves it behind. Returns ``(equipped,
    replaced_key)``; ``(False, "")`` when ``item`` is no amulet.
    """
    passive = PASSIVES.get(item.passive) if item.kind == "amulet" else None
    if passive is None:
        return False, ""
    replaced_key = unequip_amulet(fighter)
    fighter.amulet_key = item.key
    fighter.amulet_name = item.name
    fighter.amulet_passive = passive.key
    fighter.amulet_score = passive.score
    _apply_passive(fighter, passive)
    return True, replaced_key


def gold_bonus(fighter: Fighter, dropped: int) -> int:
    """Extra gold the worn amulet adds to one foe's gold drop.

    The greed passive pays its percent rounded up, so even a
    3-gold drop gains a coin; a drop of 0 stays 0 (the amulet
    enriches finds, it never creates them). Deterministic in the
    drop amount and the snapshotted percent — the underlying
    ``gold_drop`` roll is untouched, so a seed's drops pay the
    same base amounts they always did.
    """
    percent = fighter.amulet_gold_percent
    if dropped <= 0 or percent <= 0:
        return 0
    return (dropped * percent + 99) // 100
