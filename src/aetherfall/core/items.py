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
  ranged-weapon lookup can never mistake a sword for a bow. A
  weapon may also carry ``reach`` (tiles, default 1): a reach-2
  spear strikes an enemy two tiles away in a straight cardinal
  line through the normal melee funnel (see
  :func:`weapon_gear_score` for how reach counts when comparing
  weapons, and the game layer's ``player_move`` for the strike).
* ``amulet`` — equippable in the single amulet slot; ``passive``
  names the effect it grants while worn (rules in
  ``core/amulets.py``; see :func:`aetherfall.core.amulets.equip_amulet`).
* ``bomb`` — throwable; ``range`` is its throw range and
  ``status_on_hit`` names the status it inflicts (stun/frost bombs).
  A crafted tempest bomb also carries ``secondary_status_on_hit``
  (frozen), applied after the primary status.
* ``key`` — carried consumable that unlocks one locked door
  (``core/doors.py``); the game layer spends it on the bump-unlock.
* ``scroll`` — readable consumable; ``effect`` names what reading it
  does (``blink`` teleports the hero — destination rules live in
  ``core/blink.py`` and the game layer applies them, since they need
  the map). Scrolls are carried and counted like potions/bombs.
* ``relic`` — rare passive in the single relic slot (definitions in
  ``core/relics.py`` / ``data/relics.json``, not items.json); the game
  layer owns equip/swap, this module only carries the floor item.

* ``consumable`` — item-wave-2 tradeoff consumables (haste, stone
  skin, ward, feast; rules in ``core/consumables.py``); ``effect``
  names the buff, ``duration`` its hero turns, and ``heal`` /
  ``cures_status`` apply to the feast. Used from the use-item
  overlay, never by the heal key, so a feast is never drunk by
  accident. Coated ``ammo`` (poison arrows) carries
  ``status_on_hit`` plus a ``damage_delta`` trade.


  the map; the crafted ``vanish`` scroll also leaves smoke behind,
  ``smoke_turns`` phases of it). Scrolls are carried and counted
  like potions/bombs.

* ``smoke`` — a smoke bomb; ``smoke_turns`` is how many enemy phases
  ranged aim stays suppressed after use (rules in ``core/smoke.py``;
  the game layer owns the counter). Carried and counted like bombs,
  but used on the hero's own tile, never thrown at a target.

Armor and melee weapons may also carry an enchantment (``enchant``,
from ``data/enchantments.json``; rules in ``core/enchantments.py``):
+1 bonus, lifesteal, or thorns. Enchanted variants are the same
kinds with the trait baked into the item, never separate kinds.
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
    # Crafted bombs only (tempest): second status, applied after
    # the primary. None for every plain item.
    secondary_status_on_hit: str | None = None
    cures_status: str | None = None
    grants_status: str | None = None
    defense_bonus: int = 0
    attack_bonus: int = 0
    # Amulet passive key (see core/amulets.py); empty for every
    # other kind.
    passive: str = ""
    # Melee reach in tiles (spears: 2); 1 for every ordinary item.
    reach: int = 1
    # Scroll effect key ("blink"); empty for every other kind.
    effect: str = ""
    # Smoke duration in enemy phases; 0 for every other kind.
    smoke_turns: int = 0
    # Enchantment (see core/enchantments.py): key into
    # data/enchantments.json, empty when unenchanted. ``enchant_score``
    # is the auto-equip value of the trait beyond the item bonus
    # (lifesteal/thorns score 1; +1 needs none, it is in the bonus).
    enchant: str = ""
    enchant_score: int = 0
    lifesteal: int = 0
    thorns: int = 0
    # Frostbrand proc chance (0..1) copied from the enchantment;
    # 0 for every unenchanted or non-frostbrand item.
    frost_chance: float = 0.0
    # Stormbrand proc (copied from the enchantment): chance (0..1)
    # per melee hit, the flat arc damage, and the arc radius in
    # tiles; all 0 for unenchanted or non-stormbrand items.
    storm_chance: float = 0.0
    storm_damage: int = 0
    storm_range: int = 0
    # Venombrand proc chance (0..1) copied from the enchantment;
    # 0 for every unenchanted or non-venombrand item.
    venom_chance: float = 0.0
    # Voidbrand proc chance (0..1) copied from the enchantment;
    # 0 for every unenchanted or non-voidbrand item.
    void_chance: float = 0.0
    # Dawnbrand on-kill proc (copied from the enchantment): chance
    # (0..1) per melee kill and the flat HP it restores; both 0
    # for unenchanted or non-dawnbrand items.
    dawn_chance: float = 0.0
    dawn_heal: int = 0
    # Riftbrand proc (copied from the enchantment): chance (0..1)
    # per melee hit and the radius in tiles the struck foe may be
    # rifted across; both 0 for unenchanted or non-riftbrand items.
    rift_chance: float = 0.0
    rift_range: int = 0
    # Reaperbrand proc (copied from the enchantment): chance
    # (0..1) per melee hit to execute a surviving target left at
    # or under ``reaper_threshold`` (a fraction of its max HP);
    # both 0 for unenchanted or non-reaperbrand items.
    reaper_chance: float = 0.0
    reaper_threshold: float = 0.0

    # Consumable buff duration in hero turns; 0 for other kinds.
    duration: int = 0
    # Coated-ammo direct-damage trade (poison arrows: -1).
    damage_delta: int = 0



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
        secondary_status_on_hit=template.get("secondary_status_on_hit"),
        cures_status=template.get("cures_status"),
        grants_status=template.get("grants_status"),
        defense_bonus=template.get("defense_bonus", 0),
        attack_bonus=template.get("attack_bonus", 0),
        passive=template.get("passive", ""),
        reach=template.get("reach", 1),
        effect=template.get("effect", ""),
        # Smoke bombs always carry a duration; a scroll only when
        # its template says so (the vanishing scroll), so a plain
        # blink scroll never gains smoke by default.
        smoke_turns=(
            smoke_turns_from_template(template)
            if template.get("kind") == "smoke"
            or (
                template.get("kind") == "scroll"
                and "smoke_turns" in template
            )
            else 0
        ),
        duration=template.get("duration", 0),
        damage_delta=template.get("damage_delta", 0),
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
    if item.kind == "potion" and (
        item.heal > 0 or item.grants_status or item.cures_status
    ):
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
        article = "an" if item.name[:1].lower() in "aeiou" else "a"
        if healed == 0 and cured is None and granted_message is None:
            return (
                f"{fighter.name} drinks {article} {item.name}, "
                "but is already at full health."
            )
        message = f"{fighter.name} drinks {article} {item.name}"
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
    never destroyed. "Better" is the gear score (bonus + enchant
    score, see core/enchantments.py), so Thorned Chainmail (+2,
    score 3) replaces plain Chainmail (+2) but ties Plate Armor
    (+3) and is left where it lies. Returns ``(equipped, message,
    replaced_key)``; ``replaced_key`` names the armor taken off (""
    if none), which the game layer drops back on the floor,
    re-applying the replaced enchantment it snapshot before the swap.
    """
    if item.kind != "armor" or item.defense_bonus <= 0:
        return False, f"The {item.name} cannot be worn as armor.", ""
    if (
        item.defense_bonus + item.enchant_score
        <= fighter.armor_bonus + fighter.armor_enchant_score
    ):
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
    fighter.armor_enchant = item.enchant
    fighter.armor_enchant_score = item.enchant_score
    fighter.armor_thorns = item.thorns
    message = (
        f"You equip the {item.name} (+{item.defense_bonus} defense; "
        f"total defense {fighter.effective_defense})."
    )
    if replaced_name:
        message += f" You drop the {replaced_name}."
    return True, message, replaced_key


def weapon_gear_score(attack_bonus: int, enchant_score: int, reach: int) -> int:
    """Auto-equip value of a melee weapon: bonus + trait + reach.

    Reach counts +1 per tile beyond the first, the same way an
    enchantment's trait counts in its score: a Spear (+1 attack,
    reach 2) scores 2 like a Sword, so neither silently replaces
    the other, while a War Spear (+2, reach 2) scores 3 like an
    Axe. Damage is what the score is *not*: the spear pays for
    its reach with the lower bonus (see core/leveling.py).
    """
    return attack_bonus + enchant_score + max(0, reach - 1)


def equip_weapon(fighter: Fighter, item: Item) -> tuple[bool, str, str]:
    """Try to equip ``item`` in ``fighter``'s single melee weapon slot.

    Mirrors :func:`equip_armor`: only a strictly better weapon replaces
    the current one, so a weaker or equal find is never silently swapped
    in and the better weapon is never destroyed. Gear score (bonus +
    enchant score + reach, see :func:`weapon_gear_score`) decides, so
    a Vampiric Sword (+2, score 3) replaces a plain Sword but ties
    an Axe (+3) — and a Spear (score 2) ties a Sword the same way.
    Returns ``(equipped, message, replaced_key)``; ``replaced_key``
    names the weapon taken off ("" if none), which the game layer
    drops back on the floor. The bonus applies to melee attack only.
    """
    if item.kind != "melee_weapon" or item.attack_bonus <= 0:
        return False, f"The {item.name} cannot be wielded as a melee weapon.", ""
    if weapon_gear_score(
        item.attack_bonus, item.enchant_score, item.reach
    ) <= weapon_gear_score(
        fighter.weapon_bonus, fighter.weapon_enchant_score, fighter.weapon_reach
    ):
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
    fighter.weapon_reach = item.reach
    fighter.weapon_enchant = item.enchant
    fighter.weapon_enchant_score = item.enchant_score
    fighter.weapon_lifesteal = item.lifesteal
    fighter.weapon_frost_chance = item.frost_chance
    fighter.weapon_storm_chance = item.storm_chance
    fighter.weapon_storm_damage = item.storm_damage
    fighter.weapon_storm_range = item.storm_range
    fighter.weapon_venom_chance = item.venom_chance
    fighter.weapon_void_chance = item.void_chance
    fighter.weapon_dawn_chance = item.dawn_chance
    fighter.weapon_dawn_heal = item.dawn_heal
    fighter.weapon_rift_chance = item.rift_chance
    fighter.weapon_rift_range = item.rift_range
    fighter.weapon_reaper_chance = item.reaper_chance
    fighter.weapon_reaper_threshold = item.reaper_threshold
    message = (
        f"You equip the {item.name} (+{item.attack_bonus} attack; "
        f"total attack {fighter.effective_attack})."
    )
    if item.reach > 1:
        message = (
            f"You equip the {item.name} (+{item.attack_bonus} attack, "
            f"Reach {item.reach}; total attack {fighter.effective_attack})."
        )
    if replaced_name:
        message += f" You drop the {replaced_name}."
    return True, message, replaced_key
