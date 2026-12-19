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
* ``armor`` — equippable in the single armor slot; ``defense_bonus`` is
  added to the wearer's base defense (see :func:`equip_armor`).
* ``melee_weapon`` — equippable in the single weapon slot;
  ``attack_bonus`` is added to melee attack only, never to bow shots
  (see :func:`equip_weapon`). Distinct from ``weapon`` (the bow) so
  ranged-weapon lookup can never mistake a sword for a bow.
* ``bomb`` — throwable; ``range`` is its throw range and
  ``status_on_hit`` names the status it inflicts (stun/frost bombs).
* ``key`` — carried consumable that unlocks one locked door
  (``core/doors.py``); the game layer spends it on the bump-unlock.
* ``scroll`` — readable consumable; ``effect`` names what reading it
  does (``blink`` teleports the hero — destination rules live in
  ``core/blink.py`` and the game layer applies them, since they need
  the map). Scrolls are carried and counted like potions/bombs.
* ``smoke`` — a smoke bomb; ``smoke_turns`` is how many enemy phases
  ranged aim stays suppressed after use (rules in ``core/smoke.py``;
  the game layer owns the counter). Carried and counted like bombs,
  but used on the hero's own tile, never thrown at a target.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.smoke import smoke_turns_from_template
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
    defense_bonus: int = 0
    attack_bonus: int = 0
    # Scroll effect key ("blink"); empty for every other kind.
    effect: str = ""
    # Smoke duration in enemy phases; 0 for every other kind.
    smoke_turns: int = 0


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
        defense_bonus=template.get("defense_bonus", 0),
        attack_bonus=template.get("attack_bonus", 0),
        effect=template.get("effect", ""),
        smoke_turns=(
            smoke_turns_from_template(template)
            if template.get("kind") == "smoke"
            else 0
        ),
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


def equip_armor(fighter: Fighter, item: Item) -> tuple[bool, str, str]:
    """Try to equip ``item`` in ``fighter``'s single armor slot.

    Only a strictly better armor replaces the current one, so a weaker
    or equal find is never silently swapped in and the better armor is
    never destroyed. Returns ``(equipped, message, replaced_key)``;
    ``replaced_key`` names the armor taken off ("" if none), which the
    game layer drops back on the floor.
    """
    if item.kind != "armor" or item.defense_bonus <= 0:
        return False, f"The {item.name} cannot be worn as armor.", ""
    if item.defense_bonus <= fighter.armor_bonus:
        worn = fighter.armor_name or "current armor"
        return (
            False,
            (
                f"You leave the {item.name} (+{item.defense_bonus} defense); "
                f"your {worn} (+{fighter.armor_bonus}) is as good or better."
            ),
            "",
        )
    replaced_key = fighter.armor_key
    replaced_name = fighter.armor_name
    fighter.armor_bonus = item.defense_bonus
    fighter.armor_key = item.key
    fighter.armor_name = item.name
    message = (
        f"You equip the {item.name} (+{item.defense_bonus} defense; "
        f"total defense {fighter.effective_defense})."
    )
    if replaced_name:
        message += f" You drop the {replaced_name}."
    return True, message, replaced_key


def equip_weapon(fighter: Fighter, item: Item) -> tuple[bool, str, str]:
    """Try to equip ``item`` in ``fighter``'s single melee weapon slot.

    Mirrors :func:`equip_armor`: only a strictly better weapon replaces
    the current one, so a weaker or equal find is never silently swapped
    in and the better weapon is never destroyed. Returns
    ``(equipped, message, replaced_key)``; ``replaced_key`` names the
    weapon taken off ("" if none), which the game layer drops back on
    the floor. The bonus applies to melee attack only.
    """
    if item.kind != "melee_weapon" or item.attack_bonus <= 0:
        return False, f"The {item.name} cannot be wielded as a melee weapon.", ""
    if item.attack_bonus <= fighter.weapon_bonus:
        wielded = fighter.weapon_name or "current weapon"
        return (
            False,
            (
                f"You leave the {item.name} (+{item.attack_bonus} attack); "
                f"your {wielded} (+{fighter.weapon_bonus}) is as good or better."
            ),
            "",
        )
    replaced_key = fighter.weapon_key
    replaced_name = fighter.weapon_name
    fighter.weapon_bonus = item.attack_bonus
    fighter.weapon_key = item.key
    fighter.weapon_name = item.name
    message = (
        f"You equip the {item.name} (+{item.attack_bonus} attack; "
        f"total attack {fighter.effective_attack})."
    )
    if replaced_name:
        message += f" You drop the {replaced_name}."
    return True, message, replaced_key
