"""Items: pickups defined in data/items.json and their effects.

The core only knows what an item *does*; where items spawn and how the
player carries them lives in the front end. Effects are deliberately
simple and data-driven so contributors can add items by editing JSON.

Item kinds:

* ``potion`` — drinkable; ``heal`` HP, ``cures_status`` names a status
  key it also removes (health potions cure poison), and
  ``grants_status`` names a status it applies (regeneration potions).
* ``weapon`` — a ranged weapon such as the short bow; ``damage`` and
  ``range`` describe its shots and ``status_on_hit`` optionally names a
  status its ammunition inflicts.
* ``ammo`` — ammunition bundles; ``amount`` is how many shots one pickup
  adds to the inventory.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.status import StatusEffect, apply_status, cure_status, get_status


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
    grants_status: str | None = None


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
        grants_status=template.get("grants_status"),
    )


def use_item(
    fighter: Fighter,
    item: Item,
    *,
    granted_status: StatusEffect | None = None,
) -> str:
    """Apply ``item`` to ``fighter`` and return a log message.

    Healing never raises HP above ``max_hp``; drinking a healing potion
    at full health is allowed but wasteful, and the message says so —
    unless it also cures an active status, which is never wasteful.
    A status-granting potion needs the resolved ``granted_status``
    template from the game layer, keeping data-file loading out of core.
    """
    if item.kind == "potion" and (item.heal > 0 or item.grants_status):
        healed = min(item.heal, fighter.max_hp - fighter.hp)
        fighter.hp += healed
        cured = None
        if item.cures_status and get_status(fighter, item.cures_status):
            status = get_status(fighter, item.cures_status)
            cure_status(fighter, item.cures_status)
            cured = status.name.lower() if status else item.cures_status
        granted_message = None
        if item.grants_status and granted_status is not None:
            granted_message = apply_status(fighter, granted_status)
        if healed == 0 and cured is None and granted_message is None:
            return f"{fighter.name} drinks a {item.name}, but is already at full health."
        message = f"{fighter.name} drinks a {item.name}"
        if healed:
            message += f" and recovers {healed} HP"
        if cured:
            message += f" and cures the {cured}"
        message += "."
        if granted_message:
            message += f" {granted_message}"
        return message
    return f"{fighter.name} uses the {item.name}. Nothing happens."
