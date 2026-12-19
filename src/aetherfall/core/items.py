"""Items: pickups defined in data/items.json and their effects.

The core only knows what an item *does*; where items spawn and how the
player carries them lives in the front end. Effects are deliberately
simple and data-driven so contributors can add items by editing JSON.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.combat import Fighter


@dataclass
class Item:
    """An item lying on the dungeon floor, ready to be picked up."""

    key: str
    name: str
    kind: str
    heal: int
    color: tuple[int, int, int] = (220, 80, 80)
    position: tuple[int, int] = (0, 0)


def item_from_template(key: str, template: dict, position: tuple[int, int]) -> Item:
    """Build an :class:`Item` from a data/items.json entry."""
    return Item(
        key=key,
        name=template["name"],
        kind=template.get("kind", "potion"),
        heal=template.get("heal", 0),
        color=tuple(template.get("color", [220, 80, 80])),
        position=position,
    )


def use_item(fighter: Fighter, item: Item) -> str:
    """Apply ``item`` to ``fighter`` and return a log message.

    Healing never raises HP above ``max_hp``; drinking a potion at full
    health is allowed but wasteful, and the message says so.
    """
    if item.kind == "potion" and item.heal > 0:
        healed = min(item.heal, fighter.max_hp - fighter.hp)
        fighter.hp += healed
        if healed == 0:
            return f"{fighter.name} drinks a {item.name}, but is already at full health."
        return f"{fighter.name} drinks a {item.name} and recovers {healed} HP."
    return f"{fighter.name} uses the {item.name}. Nothing happens."
