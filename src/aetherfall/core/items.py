"""Items: pickups defined in data/items.json and their effects.

The core only knows what an item *does*; where items spawn and how the
player carries them lives in the front end. Effects are deliberately
simple and data-driven so contributors can add items by editing JSON.

Item kinds:

* ``potion`` — drinkable; ``heal`` HP, and ``cures_status`` names a status
  key it also removes (health potions cure poison).
* ``weapon`` — a ranged weapon such as the short bow; ``damage`` and
  ``range`` describe its shots and ``status_on_hit`` optionally names a
  status its ammunition inflicts.
* ``ammo`` — ammunition bundles; ``amount`` is how many shots one pickup
  adds to the inventory.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.status import cure_status, get_status


@dataclass
class Item:
    """An item lying on the dungeon floor, ready to be picked up."""

    key: str
    name: str
    kind: str
    heal: int = 0
    color: tuple[int, int, int] = (220, 80, 80)
    position: tuple[int, int] = (0, 0)
    damage: int = 0
    range: int = 0
    amount: int = 1
    status_on_hit: str | None = None
    cures_status: str | None = None


def item_from_template(key: str, template: dict, position: tuple[int, int]) -> Item:
    """Build an :class:`Item` from a data/items.json entry."""
    return Item(
        key=key,
        name=template["name"],
        kind=template.get("kind", "potion"),
        heal=template.get("heal", 0),
        color=tuple(template.get("color", [220, 80, 80])),
        position=position,
        damage=template.get("damage", 0),
        range=template.get("range", 0),
        amount=template.get("amount", 1),
        status_on_hit=template.get("status_on_hit"),
        cures_status=template.get("cures_status"),
    )


def use_item(fighter: Fighter, item: Item) -> str:
    """Apply ``item`` to ``fighter`` and return a log message.

    Healing never raises HP above ``max_hp``; drinking a potion at full
    health is allowed but wasteful, and the message says so — unless the
    potion also cures an active status, which is never wasteful.
    """
    if item.kind == "potion" and item.heal > 0:
        healed = min(item.heal, fighter.max_hp - fighter.hp)
        fighter.hp += healed
        cured = None
        if item.cures_status and get_status(fighter, item.cures_status):
            status = get_status(fighter, item.cures_status)
            cure_status(fighter, item.cures_status)
            cured = status.name.lower() if status else item.cures_status
        if healed == 0 and cured is None:
            return f"{fighter.name} drinks a {item.name}, but is already at full health."
        message = f"{fighter.name} drinks a {item.name}"
        if healed:
            message += f" and recovers {healed} HP"
        if cured:
            message += f" and cures the {cured}"
        return message + "."
    return f"{fighter.name} uses the {item.name}. Nothing happens."
