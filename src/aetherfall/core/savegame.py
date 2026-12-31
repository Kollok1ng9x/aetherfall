"""Versioned JSON save format for a run in progress.

The format is deliberately plain JSON so players and contributors can
inspect it, and every field is validated on load: a corrupt or hand-edited
save raises :class:`SaveError` with a readable reason instead of crashing
the game or producing an impossible state (a hero inside a wall, negative
arrows, HP above max, and so on).

Layout (version 2; version 1 saves are upgraded by
:mod:`aetherfall.core.save_migration` before validation)::

    {
      "format": "aetherfall-save",
      "version": 2,
      "game_version": "0.3.0",
      "seed": 42, "daily": false, "smoke_turns": 0,
      "level": 2, "turn_count": 37,
      "grid": ["####", "#..#", "####"],   // '#' wall, '.' floor
      "rooms": [{"x": 1, "y": 1, "width": 2, "height": 1}],
      "stairs": [x, y],
      "player": { ...fighter... },
      "enemies": [ ...fighter... ],
      "items": [ ...item... ],
      "traps": [ ...trap... ],   // additive; older saves load with none
      "doors": [ ...door... ],   // additive; older saves load with none
      "shrines": [ ...shrine... ], // additive; older saves load with none
      "gold": 0, "merchant": null,   // additive; older saves: 0 / none
      "tinker": null,   // additive; older saves load with none
      "cartographer": null,   // additive; older saves load with none
      "alchemist": null,   // additive; older saves load with none
      "beastmaster": null,   // additive; older saves load with none
      "jeweler": null,   // additive; older saves load with none

      "campfires": [ ...campfire... ], // additive; older saves load with none


      "god_shrine": {...} | null, "patron": "kaelith" | null, // additive

      // "daily" (daily-run flag), "weekly" (weekly-challenge
      // flag), "ironman" (ironman-run flag),
      // "smoke_turns" (active smoke),
      // fighter
      // "is_elite"/"elite_drop"/"elite_drop_claimed" and the elite
      // affix fields ("elite_affix", "affix_*"), the fighter
      // "is_bounty" mark (bounty floor quest), fighter
      // "behavior"/"ai_state" (enemy AI), item
      // "effect" (scrolls), status "breaks_on_damage" (frozen) and
      // status "reflect_damage" (thorns), and
      // the enchanted-gear fields (item "enchant"/"enchant_score"/
      // "lifesteal"/"thorns", fighter "armor_enchant"/"weapon_enchant"
      // and friends) are likewise additive optional fields
      "inventory": {"health_potion": 1, "short_bow": 1, "arrows": 9},
      "explored": [[x, y], ...],
      "log": ["..."],
      "floor_cleared_announced": false,
      "death_announced": false
    }

Visible tiles are not stored; they are recomputed from the hero position
on load, which keeps the save honest if view rules ever change.
"""

from __future__ import annotations

from typing import Any, cast

from aetherfall.core.aether_font import FONT_BOONS, AetherFont
from aetherfall.core.alchemist import Alchemist
from aetherfall.core.beastmaster import Beastmaster
from aetherfall.core.boss_mechanics import ENRAGE_MAX_STACKS, TELEGRAPH_KINDS
from aetherfall.core.campfire import CAMPFIRE_CHOICES, Campfire
from aetherfall.core.cartographer import Cartographer
from aetherfall.core.combat import Fighter
from aetherfall.core.doors import LockedDoor
from aetherfall.core.embermancer import MAX_ZONES as EMBER_MAX_ZONES
from aetherfall.core.enemy_ai import AI_STATES, BEHAVIORS
from aetherfall.core.enemy_wave2 import BEHAVIORS as WAVE2_BEHAVIORS
from aetherfall.core.forge import FORGE_CHOICES, FORGE_MAX_TIER, Forge
from aetherfall.core.gambling_chest import OUTCOMES, GamblersChest
from aetherfall.core.gloom_herald import MAX_MARKS as HERALD_MAX_MARKS
from aetherfall.core.gods import GodShrine, validate_offered
from aetherfall.core.items import Item
from aetherfall.core.jeweler import Jeweler
from aetherfall.core.leveling import (
    ARMOR_TIERS,
    CHEST_CONSUMABLES,
    WEAPON_TIERS,
)
from aetherfall.core.map_gen import FLOOR, WALL, Grid, Room
from aetherfall.core.merchant import Merchant, StockEntry
from aetherfall.core.npcs import (
    PERSONAS_BY_KEY,
    QUEST_KINDS,
    Npc,
    NpcQuest,
)
from aetherfall.core.portals import PortalPair
from aetherfall.core.sealed_vault import SealedVault
from aetherfall.core.secret_rooms import SecretRoom
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import StatusEffect
from aetherfall.core.tinker import Tinker
from aetherfall.core.traps import Trap
from aetherfall.core.wishing_well import BLESSINGS, WishingWell

# A parsed JSON object: what every *_to_dict returns and every
# *_from_dict consumes.  Values are Any on purpose -- the _as_*
# validators below narrow them at runtime, raising SaveError with
# a readable message for anything unexpected.
JsonObject = dict[str, Any]

SAVE_FORMAT = "aetherfall-save"
SAVE_VERSION = 2

# Generous sanity caps (real saves are ~15 KB on a 44x28 grid): a
# corrupt or hostile file must fail with SaveError, not exhaust memory
# building a million-tile grid or entity list.
MAX_GRID_DIMENSION = 256
MAX_ROOMS = 1024
MAX_STATUSES = 64

_ITEM_KINDS = (
    "potion", "weapon", "ammo", "armor", "bomb", "melee_weapon", "scroll",
    "key", "smoke", "relic", "consumable", "amulet",
)


class SaveError(ValueError):
    """Raised when save data is missing, corrupt, or from another version.

    ``recovery_prompt``/``recovery_candidates`` are attached by the
    file loader when backup inspection was possible (see
    :mod:`aetherfall.core.save_migration`); they are prompt *data*
    for a UI to offer an explicit backup load, never an implicit one.
    """

    recovery_prompt: object | None = None
    recovery_candidates: tuple = ()


# -- serialization ---------------------------------------------------------


def status_to_dict(status: StatusEffect) -> JsonObject:
    return {
        "key": status.key,
        "name": status.name,
        "damage_per_turn": status.damage_per_turn,
        "healing_per_turn": status.healing_per_turn,
        "turns_remaining": status.turns_remaining,
        "skips_turn": status.skips_turn,
        "breaks_on_damage": status.breaks_on_damage,
        "foes_half_pace": status.foes_half_pace,
        "defense_delta": status.defense_delta,
        "reflect_damage": status.reflect_damage,
        "attack_delta": status.attack_delta,
    }


def fighter_to_dict(fighter: Fighter) -> JsonObject:
    return {
        "name": fighter.name,
        "key": fighter.key,
        "hp": fighter.hp,
        "max_hp": fighter.max_hp,
        "attack": fighter.attack,
        "defense": fighter.defense,
        "speed": fighter.speed,
        "position": list(fighter.position),
        "color": list(fighter.color),
        "ranged_range": fighter.ranged_range,
        "ranged_attack": fighter.ranged_attack,
        "inflicts_status": (
            status_to_dict(fighter.inflicts_status)
            if fighter.inflicts_status is not None
            else None
        ),
        "statuses": [status_to_dict(status) for status in fighter.statuses],
        "aiming": fighter.aiming,
        "aiming_at": fighter.aiming_at,
        "alerted_turns": fighter.alerted_turns,
        "is_boss": fighter.is_boss,
        "boss_phase": fighter.boss_phase,
        "boss_telegraph_kind": fighter.boss_telegraph_kind,
        "boss_telegraph_target": list(fighter.boss_telegraph_target),
        "boss_special_cooldown": fighter.boss_special_cooldown,
        "boss_fight_turns": fighter.boss_fight_turns,
        "boss_enrage": fighter.boss_enrage,
        "boss_phase_triggered": fighter.boss_phase_triggered,
        # Additive (half-HP enrage); older saves omit both and load
        # with the rage untriggered and nothing deferred.
        "boss_enrage_triggered": fighter.boss_enrage_triggered,
        "boss_enrage_pending": fighter.boss_enrage_pending,
        "herald_marks": [list(tile) for tile in fighter.herald_marks],
        "ember_marks": [list(tile) for tile in fighter.ember_marks],
        # Additive (floor-chest mimics); older saves omit it and
        # load as no chest held.
        "chest_mimic": fighter.chest_mimic,
        "is_elite": fighter.is_elite,
        "elite_drop": fighter.elite_drop,
        "elite_drop_claimed": fighter.elite_drop_claimed,
        # Additive (bounty quest); older saves omit it and load
        # unmarked.
        "is_bounty": fighter.is_bounty,
        "elite_affix": fighter.elite_affix,
        "affix_marker": fighter.affix_marker,
        "affix_drain_fraction": fighter.affix_drain_fraction,
        "affix_thorns_damage": fighter.affix_thorns_damage,
        "affix_thorns_fraction": fighter.affix_thorns_fraction,
        "affix_thorns_cap": fighter.affix_thorns_cap,
        "affix_extra_steps": fighter.affix_extra_steps,
        "affix_blast_damage": fighter.affix_blast_damage,
        "affix_blast_radius": fighter.affix_blast_radius,
        "affix_fuse_turns": fighter.affix_fuse_turns,
        "affix_fuse": fighter.affix_fuse,
        "affix_primed_turn": fighter.affix_primed_turn,
        # Additive (regenerating affix); older saves omit both
        # and load with no mending and no spawn grace.
        "affix_regen_per_turn": fighter.affix_regen_per_turn,
        "affix_regen_delay": fighter.affix_regen_delay,
        "is_champion": fighter.is_champion,
        "champion_drop": fighter.champion_drop,
        "champion_drop_claimed": fighter.champion_drop_claimed,
        "stun_immunity": fighter.stun_immunity,
        "armor_bonus": fighter.armor_bonus,
        "armor_key": fighter.armor_key,
        "armor_name": fighter.armor_name,
        "weapon_bonus": fighter.weapon_bonus,
        "weapon_key": fighter.weapon_key,
        "weapon_name": fighter.weapon_name,
        # Additive (spears); older saves omit it and load reach 1.
        "weapon_reach": fighter.weapon_reach,
        # Additive (amulet slot); older saves omit these and load
        # with no amulet worn.
        "amulet_key": fighter.amulet_key,
        "amulet_name": fighter.amulet_name,
        "amulet_passive": fighter.amulet_passive,
        "amulet_score": fighter.amulet_score,
        "amulet_defense": fighter.amulet_defense,
        "amulet_thorns": fighter.amulet_thorns,
        "amulet_gold_percent": fighter.amulet_gold_percent,
        "behavior": fighter.behavior,
        "ai_state": fighter.ai_state,
        # Enemy wave 2 behavior state (additive; older saves omit
        # these and load as plain fighters).
        "uid": fighter.uid,
        "shield_hp": fighter.shield_hp,
        "shield_max": fighter.shield_max,
        "shield_regen_delay": fighter.shield_regen_delay,
        "split_generation": fighter.split_generation,
        "summon_cooldown": fighter.summon_cooldown,
        "summons_made": fighter.summons_made,
        "is_summoned": fighter.is_summoned,
        "summon_owner_uid": fighter.summon_owner_uid,
        "arrival_delay_turns": fighter.arrival_delay_turns,

        # Additive enchanted-gear fields; older saves omit them and
        # load as unenchanted.
        "armor_enchant": fighter.armor_enchant,
        "armor_enchant_score": fighter.armor_enchant_score,
        "armor_thorns": fighter.armor_thorns,
        "weapon_enchant": fighter.weapon_enchant,
        "weapon_enchant_score": fighter.weapon_enchant_score,
        "weapon_lifesteal": fighter.weapon_lifesteal,
        "weapon_frost_chance": fighter.weapon_frost_chance,
        "weapon_storm_chance": fighter.weapon_storm_chance,
        "weapon_storm_damage": fighter.weapon_storm_damage,
        "weapon_storm_range": fighter.weapon_storm_range,
        "weapon_venom_chance": fighter.weapon_venom_chance,
        "weapon_void_chance": fighter.weapon_void_chance,
        "weapon_dawn_chance": fighter.weapon_dawn_chance,
        "weapon_dawn_heal": fighter.weapon_dawn_heal,
        "weapon_rift_chance": fighter.weapon_rift_chance,
        "weapon_rift_range": fighter.weapon_rift_range,
        "weapon_reaper_chance": fighter.weapon_reaper_chance,
        "weapon_reaper_threshold": fighter.weapon_reaper_threshold,


        # Additive (forge rooms); older saves omit both and load 0.
        "forge_weapon_bonus": fighter.forge_weapon_bonus,
        "forge_armor_bonus": fighter.forge_armor_bonus,


        # Additive campfire bonuses; older saves omit both (0).
        "sharpen_bonus": fighter.sharpen_bonus,
        "arrow_bonus": fighter.arrow_bonus,

        # Additive aether-font boons; older saves omit both (0).
        "font_attack_bonus": fighter.font_attack_bonus,
        "font_defense_bonus": fighter.font_defense_bonus,

    }


def item_to_dict(item: Item) -> JsonObject:
    return {
        "key": item.key,
        "name": item.name,
        "kind": item.kind,
        "heal": item.heal,
        "damage": item.damage,
        "range": item.range,
        "amount": item.amount,
        "status_on_hit": item.status_on_hit,
        "secondary_status_on_hit": item.secondary_status_on_hit,
        "cures_status": item.cures_status,
        "grants_status": item.grants_status,
        "defense_bonus": item.defense_bonus,
        "attack_bonus": item.attack_bonus,
        # Additive (amulets); older saves omit it and load "".
        "passive": item.passive,
        # Additive (spears); older saves omit it and load reach 1.
        "reach": item.reach,
        "effect": item.effect,
        "smoke_turns": item.smoke_turns,
        # Additive enchanted-gear fields; older saves omit them and
        # load as unenchanted. The saved name/bonus already include
        # the enchantment, so loading never re-applies it.
        "enchant": item.enchant,
        "enchant_score": item.enchant_score,
        "lifesteal": item.lifesteal,
        "thorns": item.thorns,
        "frost_chance": item.frost_chance,
        "storm_chance": item.storm_chance,
        "storm_damage": item.storm_damage,
        "storm_range": item.storm_range,
        "venom_chance": item.venom_chance,
        "void_chance": item.void_chance,
        "dawn_chance": item.dawn_chance,
        "dawn_heal": item.dawn_heal,
        "rift_chance": item.rift_chance,
        "rift_range": item.rift_range,
        "reaper_chance": item.reaper_chance,
        "reaper_threshold": item.reaper_threshold,

        "duration": item.duration,
        "damage_delta": item.damage_delta,

        "color": list(item.color),
        "position": list(item.position),
    }


def trap_to_dict(trap: Trap) -> JsonObject:
    return {
        "key": trap.key,
        "name": trap.name,
        "position": list(trap.position),
        "damage": trap.damage,
        "status_key": trap.status_key,
        "color": list(trap.color),
        "glyph": trap.glyph,
        "revealed": trap.revealed,
        "triggered": trap.triggered,
        "disarmed": trap.disarmed,
        "effect": trap.effect,
        "range": trap.range,
        "radius": trap.radius,
        "duration": trap.duration,
        "armed": trap.armed,
        "armed_at_turn": trap.armed_at_turn,
        "armed_by": trap.armed_by,
    }


def door_to_dict(door: LockedDoor) -> JsonObject:
    return {
        "position": list(door.position),
        "alcove": list(door.alcove),
        "locked": door.locked,
    }


def secret_to_dict(secret: SecretRoom) -> JsonObject:
    return {
        "door": list(secret.door),
        "entry": list(secret.entry),
        "tiles": [list(tile) for tile in secret.tiles],
        "chest": list(secret.chest),
        "mimic": secret.mimic,
        "revealed": secret.revealed,
        "opened": secret.opened,
        "chest_opened": secret.chest_opened,
        "hinted": secret.hinted,
    }


def sealed_vault_to_dict(vault: SealedVault) -> JsonObject:
    return {
        "door": list(vault.door),
        "entry": list(vault.entry),
        "tiles": [list(tile) for tile in vault.tiles],
        "chest": list(vault.chest),
        "guardian": list(vault.guardian),
        "gear_key": vault.gear_key,
        "consumables": list(vault.consumables),
        "arrows": vault.arrows,
        "opened": vault.opened,
        "chest_opened": vault.chest_opened,
    }


def shrine_to_dict(shrine: Shrine) -> JsonObject:
    return {
        "key": shrine.key,
        "name": shrine.name,
        "position": list(shrine.position),
        "heal_fraction": shrine.heal_fraction,
        "color": list(shrine.color),
        "glyph": shrine.glyph,
        "spent": shrine.spent,
        # Additive in 0.13.0 (ward shrines); older saves omit both
        # and load as healing shrines.
        "effect": shrine.effect,
        "ward_turns": shrine.ward_turns,
        # Additive with forge shrines: the standing imbue offer
        # and whether its one-time re-roll has been resolved.
        # Older saves omit both; non-forge shrines carry the
        # inert defaults.
        "offered_enchant": shrine.offered_enchant,
        "offer_rerolled": shrine.offer_rerolled,
    }


def forge_to_dict(forge: Forge | None) -> JsonObject | None:
    if forge is None:
        return None
    return {
        "position": list(forge.position),
        "spent": forge.spent,
        "choice": forge.choice,
    }


def merchant_to_dict(merchant: Merchant) -> JsonObject:
    return {
        "name": merchant.name,
        "position": list(merchant.position),
        "glyph": merchant.glyph,
        "color": list(merchant.color),
        "stock": [
            {"key": entry.key, "price": entry.price, "quantity": entry.quantity}
            for entry in merchant.stock
        ],

    }


def tinker_to_dict(tinker: Tinker) -> JsonObject:
    return {
        "name": tinker.name,
        "position": list(tinker.position),
        "glyph": tinker.glyph,
        "color": list(tinker.color),
        "spent": tinker.spent,
    }


def cartographer_to_dict(cartographer: Cartographer) -> JsonObject:
    return {
        "name": cartographer.name,
        "position": list(cartographer.position),
        "glyph": cartographer.glyph,
        "color": list(cartographer.color),
        "spent": cartographer.spent,
    }


def alchemist_to_dict(alchemist: Alchemist) -> JsonObject:
    return {
        "name": alchemist.name,
        "position": list(alchemist.position),
        "glyph": alchemist.glyph,
        "color": list(alchemist.color),
        "spent": alchemist.spent,
    }


def beastmaster_to_dict(beastmaster: Beastmaster) -> JsonObject:
    return {
        "name": beastmaster.name,
        "position": list(beastmaster.position),
        "glyph": beastmaster.glyph,
        "color": list(beastmaster.color),
        "spent": beastmaster.spent,
    }


def jeweler_to_dict(jeweler: Jeweler) -> JsonObject:
    return {
        "name": jeweler.name,
        "position": list(jeweler.position),
        "glyph": jeweler.glyph,
        "color": list(jeweler.color),
        "spent": jeweler.spent,
    }


def campfire_to_dict(campfire: Campfire) -> JsonObject:
    return {
        "position": list(campfire.position),
        "spent": campfire.spent,
        "choice": campfire.choice,

    }


def god_shrine_to_dict(shrine: GodShrine | None) -> JsonObject | None:
    if shrine is None:
        return None
    return {
        "position": list(shrine.position),
        "offered": list(shrine.offered),
        "spent": shrine.spent,

    }


def npc_to_dict(npc: Npc) -> JsonObject:
    # Additive: older saves omit "npcs"/"npc_quest"/"npc_offer"
    # and load with no wanderer and no errand.
    return {"key": npc.key, "position": list(npc.position)}


def quest_to_dict(quest: NpcQuest | None) -> JsonObject | None:
    if quest is None:
        return None
    return {
        "kind": quest.kind,
        "target_key": quest.target_key,
        "target_name": quest.target_name,
        "needed": quest.needed,
        "progress": quest.progress,
        "reward_key": quest.reward_key,
        "reward_name": quest.reward_name,
        "reward_amount": quest.reward_amount,
        "giver_name": quest.giver_name,
        "accepted_level": quest.accepted_level,

    }


def grid_to_rows(grid: Grid) -> list[str]:
    return [
        "".join("." if tile == FLOOR else "#" for tile in row) for row in grid
    ]


# -- validation helpers ----------------------------------------------------


def _fail(message: str) -> None:
    raise SaveError(message)


def _require(condition: bool, message: str) -> None:
    if not condition:
        _fail(message)


def _as_int(value: object, field: str, *, minimum: int | None = None) -> int:
    _require(
        isinstance(value, int) and not isinstance(value, bool),
        f"Save field '{field}' must be an integer.",
    )
    if minimum is not None:
        _require(
            cast(int, value) >= minimum,
            f"Save field '{field}' must be >= {minimum}.",
        )
    return cast(int, value)


def _as_chance(value: object, field: str) -> float:
    """Validate an additive 0..1 chance field (older saves omit it)."""
    _require(
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0.0 <= value <= 1.0,
        f"Save field '{field}' must be 0..1.",
    )
    return float(value)  # type: ignore[arg-type]


def _as_str(value: object, field: str) -> str:
    _require(isinstance(value, str) and bool(value), f"Save field '{field}' must be text.")
    return cast(str, value)


def _as_bool(value: object, field: str) -> bool:
    _require(isinstance(value, bool), f"Save field '{field}' must be true or false.")
    return cast(bool, value)


def _as_position(value: object, field: str) -> tuple[int, int]:
    _require(
        isinstance(value, list) and len(value) == 2,
        f"Save field '{field}' must be an [x, y] pair.",
    )
    pair = cast("list[Any]", value)
    return (
        _as_int(pair[0], field, minimum=0),
        _as_int(pair[1], field, minimum=0),
    )


def _as_color(value: object, field: str) -> tuple[int, int, int]:
    _require(
        isinstance(value, list) and len(value) == 3,
        f"Save field '{field}' must be an [r, g, b] triple.",
    )
    channels = tuple(
        _as_int(channel, field, minimum=0)
        for channel in cast("list[Any]", value)
    )
    _require(all(channel <= 255 for channel in channels), f"Save field '{field}' is out of range.")
    return cast("tuple[int, int, int]", channels)


def _status_from_dict(data: JsonObject, field: str) -> StatusEffect:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    return StatusEffect(
        key=_as_str(data.get("key"), f"{field}.key"),  # type: ignore[union-attr]
        name=_as_str(data.get("name"), f"{field}.name"),  # type: ignore[union-attr]
        damage_per_turn=_as_int(
            data.get("damage_per_turn", 0), f"{field}.damage_per_turn", minimum=0  # type: ignore[union-attr]
        ),
        turns_remaining=_as_int(
            data.get("turns_remaining"), f"{field}.turns_remaining", minimum=1  # type: ignore[union-attr]
        ),
        healing_per_turn=_as_int(
            data.get("healing_per_turn", 0), f"{field}.healing_per_turn", minimum=0  # type: ignore[union-attr]
        ),
        skips_turn=_as_bool(data.get("skips_turn", False), f"{field}.skips_turn"),  # type: ignore[union-attr]
        breaks_on_damage=_as_bool(
            data.get("breaks_on_damage", False), f"{field}.breaks_on_damage"  # type: ignore[union-attr]
        ),
        # Additive: saves written before adrenaline/fatigue existed
        # simply omit both fields and load with the inert defaults.
        foes_half_pace=_as_bool(
            data.get("foes_half_pace", False), f"{field}.foes_half_pace"  # type: ignore[union-attr]
        ),
        defense_delta=_as_int(
            data.get("defense_delta", 0), f"{field}.defense_delta", minimum=-99  # type: ignore[union-attr]
        ),
        # Additive: saves written before the thorns status existed
        # simply omit the field and load with the inert default.
        reflect_damage=_as_int(
            data.get("reflect_damage", 0), f"{field}.reflect_damage", minimum=0  # type: ignore[union-attr]
        ),
        # Additive: saves written before the weakened status existed
        # simply omit the field and load with the inert default.
        attack_delta=_as_int(
            data.get("attack_delta", 0), f"{field}.attack_delta", minimum=-99  # type: ignore[union-attr]
        ),
    )


def fighter_from_dict(data: JsonObject, field: str) -> Fighter:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    max_hp = _as_int(data.get("max_hp"), f"{field}.max_hp", minimum=1)  # type: ignore[union-attr]
    hp = _as_int(data.get("hp"), f"{field}.hp", minimum=0)  # type: ignore[union-attr]
    _require(hp <= max_hp, f"Save field '{field}.hp' exceeds max HP.")
    ranged_attack = data.get("ranged_attack")  # type: ignore[union-attr]
    if ranged_attack is not None:
        ranged_attack = _as_int(ranged_attack, f"{field}.ranged_attack", minimum=0)
    inflicts = data.get("inflicts_status")  # type: ignore[union-attr]
    statuses_data = data.get("statuses", [])  # type: ignore[union-attr]
    _require(isinstance(statuses_data, list), f"Save field '{field}.statuses' must be a list.")
    _require(
        len(statuses_data) <= MAX_STATUSES,
        f"Save field '{field}.statuses' has too many entries.",
    )
    statuses = [
        _status_from_dict(entry, f"{field}.statuses[{index}]")
        for index, entry in enumerate(statuses_data)
    ]
    _require(
        len({status.key for status in statuses}) == len(statuses),
        f"Save field '{field}.statuses' has duplicate statuses.",
    )
    key = data.get("key", "")  # type: ignore[union-attr]
    _require(isinstance(key, str), f"Save field '{field}.key' must be text.")
    armor_key = data.get("armor_key", "")  # type: ignore[union-attr]
    armor_name = data.get("armor_name", "")  # type: ignore[union-attr]
    _require(isinstance(armor_key, str), f"Save field '{field}.armor_key' must be text.")
    _require(
        isinstance(armor_name, str), f"Save field '{field}.armor_name' must be text."
    )
    # Additive (amulet slot); older saves omit these and load bare.
    amulet_key = data.get("amulet_key", "")  # type: ignore[union-attr]
    amulet_name = data.get("amulet_name", "")  # type: ignore[union-attr]
    amulet_passive = data.get("amulet_passive", "")  # type: ignore[union-attr]
    _require(isinstance(amulet_key, str), f"Save field '{field}.amulet_key' must be text.")
    _require(
        isinstance(amulet_name, str), f"Save field '{field}.amulet_name' must be text."
    )
    _require(
        isinstance(amulet_passive, str),
        f"Save field '{field}.amulet_passive' must be text.",
    )
    elite_drop = data.get("elite_drop", "")  # type: ignore[union-attr]
    _require(isinstance(elite_drop, str), f"Save field '{field}.elite_drop' must be text.")
    is_boss = _as_bool(data.get("is_boss", False), f"{field}.is_boss")  # type: ignore[union-attr]
    is_elite = _as_bool(data.get("is_elite", False), f"{field}.is_elite")  # type: ignore[union-attr]
    _require(
        not (is_boss and is_elite),
        f"Save field '{field}' is both boss and elite.",
    )
    # Bounty marks are additive: older saves load unmarked. Only
    # an elite may carry one (the quest marks a spawned elite).
    is_bounty = _as_bool(data.get("is_bounty", False), f"{field}.is_bounty")  # type: ignore[union-attr]
    _require(
        is_elite or not is_bounty,
        f"Save field '{field}' has a bounty mark but is not elite.",
    )
    # Additive: older saves load with the boss phase untriggered.
    boss_phase_triggered = _as_bool(
        data.get("boss_phase_triggered", False),  # type: ignore[union-attr]
        f"{field}.boss_phase_triggered",
    )
    _require(
        is_boss or not boss_phase_triggered,
        f"Save field '{field}' has a boss phase but is not a boss.",
    )
    # Additive: older saves load with the half-HP enrage
    # untriggered. Only a boss may carry either flag, and a
    # deferred (pending) buff implies the rage already triggered.
    boss_enrage_triggered = _as_bool(
        data.get("boss_enrage_triggered", False),  # type: ignore[union-attr]
        f"{field}.boss_enrage_triggered",
    )
    boss_enrage_pending = _as_bool(
        data.get("boss_enrage_pending", False),  # type: ignore[union-attr]
        f"{field}.boss_enrage_pending",
    )
    _require(
        is_boss or not (boss_enrage_triggered or boss_enrage_pending),
        f"Save field '{field}' has a boss enrage but is not a boss.",
    )
    _require(
        boss_enrage_triggered or not boss_enrage_pending,
        f"Save field '{field}' defers a boss enrage that never triggered.",
    )
    # Gloom Herald marks are additive: older saves load with no
    # marks pending. Only a boss may carry them.
    raw_marks = data.get("herald_marks", [])  # type: ignore[union-attr]
    _require(
        isinstance(raw_marks, list) and len(raw_marks) <= HERALD_MAX_MARKS,
        f"Save field '{field}.herald_marks' must be a short list.",
    )
    herald_marks: list[tuple[int, int]] = []
    for entry in raw_marks:  # type: ignore[union-attr]
        _require(
            isinstance(entry, list)
            and len(entry) == 2
            and all(
                isinstance(value, int) and not isinstance(value, bool)
                and -1 <= value <= MAX_GRID_DIMENSION
                for value in entry
            ),
            f"Save field '{field}.herald_marks' must hold [x, y] tiles.",
        )
        herald_marks.append((entry[0], entry[1]))
    _require(
        len(set(herald_marks)) == len(herald_marks),
        f"Save field '{field}.herald_marks' has duplicate tiles.",
    )
    _require(
        is_boss or not herald_marks,
        f"Save field '{field}' has gloom marks but is not a boss.",
    )
    # Embermancer zones are additive: older saves load with no
    # zones pending. Only a boss may carry them.
    raw_zones = data.get("ember_marks", [])  # type: ignore[union-attr]
    _require(
        isinstance(raw_zones, list) and len(raw_zones) <= EMBER_MAX_ZONES,
        f"Save field '{field}.ember_marks' must be a short list.",
    )
    ember_marks: list[tuple[int, int]] = []
    for entry in raw_zones:  # type: ignore[union-attr]
        _require(
            isinstance(entry, list)
            and len(entry) == 2
            and all(
                isinstance(value, int) and not isinstance(value, bool)
                and -1 <= value <= MAX_GRID_DIMENSION
                for value in entry
            ),
            f"Save field '{field}.ember_marks' must hold [x, y] tiles.",
        )
        ember_marks.append((entry[0], entry[1]))
    _require(
        len(set(ember_marks)) == len(ember_marks),
        f"Save field '{field}.ember_marks' has duplicate tiles.",
    )
    _require(
        is_boss or not ember_marks,
        f"Save field '{field}' has ember zones but is not a boss.",
    )
    # Floor-chest mimics are additive: older saves omit the flag
    # and load as holding no chest. Only a mimic may carry it,
    # and never alongside a boss/elite/champion identity.
    chest_mimic = _as_bool(
        data.get("chest_mimic", False),  # type: ignore[union-attr]
        f"{field}.chest_mimic",
    )
    _require(
        not chest_mimic or (key == "mimic" and not (is_boss or is_elite)),
        f"Save field '{field}' holds a chest but is not a mimic.",
    )
    # Champion fields are additive: older saves load with no
    # champions. A champion is never also boss or elite.
    is_champion = _as_bool(data.get("is_champion", False), f"{field}.is_champion")  # type: ignore[union-attr]
    champion_drop = data.get("champion_drop", "")  # type: ignore[union-attr]
    _require(
        isinstance(champion_drop, str),
        f"Save field '{field}.champion_drop' must be text.",
    )
    _require(
        not (is_champion and (is_boss or is_elite)),
        f"Save field '{field}' is champion and boss/elite.",
    )
    _require(
        is_champion or not champion_drop,
        f"Save field '{field}' has a champion drop but is not a champion.",
    )
    weapon_key = data.get("weapon_key", "")  # type: ignore[union-attr]
    weapon_name = data.get("weapon_name", "")  # type: ignore[union-attr]
    _require(isinstance(weapon_key, str), f"Save field '{field}.weapon_key' must be text.")
    _require(
        isinstance(weapon_name, str), f"Save field '{field}.weapon_name' must be text."
    )
    # Elite affix fields are additive: older saves load as plain
    # elites (no affix, all parameters zero, no primed blast).
    elite_affix = data.get("elite_affix", "")  # type: ignore[union-attr]
    affix_marker = data.get("affix_marker", "")  # type: ignore[union-attr]
    _require(
        isinstance(elite_affix, str),
        f"Save field '{field}.elite_affix' must be text.",
    )
    _require(
        isinstance(affix_marker, str),
        f"Save field '{field}.affix_marker' must be text.",
    )
    _require(
        is_elite or not elite_affix,
        f"Save field '{field}' has an elite affix but is not elite.",
    )
    affix_drain = data.get("affix_drain_fraction", 0.0)  # type: ignore[union-attr]
    _require(
        isinstance(affix_drain, (int, float))
        and not isinstance(affix_drain, bool)
        and 0.0 <= affix_drain <= 1.0,
        f"Save field '{field}.affix_drain_fraction' must be 0..1.",
    )
    affix_thorns_fraction = data.get("affix_thorns_fraction", 0.0)  # type: ignore[union-attr]
    _require(
        isinstance(affix_thorns_fraction, (int, float))
        and not isinstance(affix_thorns_fraction, bool)
        and 0.0 <= affix_thorns_fraction <= 1.0,
        f"Save field '{field}.affix_thorns_fraction' must be 0..1.",
    )
    # Caps keep a hand-edited save from priming a floor-wide blast
    # or a hundred-step enemy; real affixes are far below these.
    for affix_field, cap in (
        ("affix_thorns_damage", 99),
        ("affix_thorns_cap", 99),
        ("affix_extra_steps", 3),
        ("affix_blast_damage", 99),
        ("affix_blast_radius", 3),
        ("affix_fuse_turns", 9),
        ("affix_fuse", 9),
        ("affix_regen_per_turn", 99),
        ("affix_regen_delay", 9),
    ):
        value = data.get(affix_field, 0)  # type: ignore[union-attr]
        _require(
            isinstance(value, int) and not isinstance(value, bool)
            and value <= cap,
            f"Save field '{field}.{affix_field}' must be <= {cap}.",
        )
    # Behavior fields are additive: older saves load as plain chase
    # and Game.from_save_data backfills from the enemy template.
    behavior = data.get("behavior", "")  # type: ignore[union-attr]
    _require(
        behavior in BEHAVIORS or behavior in WAVE2_BEHAVIORS,
        f"Save field '{field}.behavior' is not a known behavior.",
    )
    ai_state = data.get("ai_state", "")  # type: ignore[union-attr]
    _require(
        ai_state in AI_STATES,
        f"Save field '{field}.ai_state' is not a known AI state.",
    )
    # Enemy wave 2 numeric fields are capped (mirrors
    # core/enemy_wave2.py) so a hand-edited save cannot mint an
    # unkillable shield/summon hose.
    for behavior_field, cap in (
        ("shield_hp", 30),
        ("shield_max", 30),
        ("shield_regen_delay", 9),
        ("split_generation", 1),
        ("summon_cooldown", 9),
        ("summons_made", 4),
        ("arrival_delay_turns", 9),
    ):
        value = data.get(behavior_field, 0)  # type: ignore[union-attr]
        _require(
            isinstance(value, int) and not isinstance(value, bool)
            and 0 <= value <= cap,
            f"Save field '{field}.{behavior_field}' must be 0..{cap}.",
        )
    _require(
        data.get("shield_hp", 0) <= data.get("shield_max", 0),  # type: ignore[union-attr]
        f"Save field '{field}.shield_hp' exceeds shield max.",
    )
    # Boss-mechanics fields are additive: older saves load as a
    # phase-1 boss with no pending special. Only a boss may carry
    # non-default values.
    boss_phase = _as_int(data.get("boss_phase", 1), f"{field}.boss_phase", minimum=1)  # type: ignore[union-attr]
    _require(boss_phase <= 3, f"Save field '{field}.boss_phase' must be 1..3.")
    boss_telegraph_kind = data.get("boss_telegraph_kind", "")  # type: ignore[union-attr]
    _require(
        boss_telegraph_kind in TELEGRAPH_KINDS,
        f"Save field '{field}.boss_telegraph_kind' is not a known special.",
    )
    raw_target = data.get("boss_telegraph_target", [-1, -1])  # type: ignore[union-attr]
    _require(
        isinstance(raw_target, list)
        and len(raw_target) == 2
        and all(
            isinstance(value, int) and not isinstance(value, bool)
            and -1 <= value <= MAX_GRID_DIMENSION
            for value in raw_target
        ),
        f"Save field '{field}.boss_telegraph_target' must be [x, y].",
    )
    boss_telegraph_target = (raw_target[0], raw_target[1])
    _require(
        bool(boss_telegraph_kind) == (boss_telegraph_target != (-1, -1)),
        f"Save field '{field}' has a boss special without a marked tile.",
    )
    boss_special_cooldown = _as_int(
        data.get("boss_special_cooldown", 3),  # type: ignore[union-attr]
        f"{field}.boss_special_cooldown", minimum=0,
    )
    _require(
        boss_special_cooldown <= 99,
        f"Save field '{field}.boss_special_cooldown' must be <= 99.",
    )
    boss_fight_turns = _as_int(
        data.get("boss_fight_turns", 0), f"{field}.boss_fight_turns", minimum=0  # type: ignore[union-attr]
    )
    boss_enrage = _as_int(
        data.get("boss_enrage", 0), f"{field}.boss_enrage", minimum=0  # type: ignore[union-attr]
    )
    _require(
        boss_enrage <= ENRAGE_MAX_STACKS,
        f"Save field '{field}.boss_enrage' must be <= {ENRAGE_MAX_STACKS}.",
    )
    _require(
        is_boss
        or (
            boss_phase == 1
            and not boss_telegraph_kind
            and boss_fight_turns == 0
            and boss_enrage == 0
        ),
        f"Save field '{field}' has boss mechanics but is not a boss.",

    )
    # Additive enchanted-gear fields; older saves omit them.
    armor_enchant = data.get("armor_enchant", "")  # type: ignore[union-attr]
    weapon_enchant = data.get("weapon_enchant", "")  # type: ignore[union-attr]
    _require(
        isinstance(armor_enchant, str),
        f"Save field '{field}.armor_enchant' must be text.",
    )
    _require(
        isinstance(weapon_enchant, str),
        f"Save field '{field}.weapon_enchant' must be text.",

    )

    # Campfire bonuses are additive (older saves: 0) and capped:
    # a hand-edited save cannot sharpen past the campfire cap.
    for bonus_field in ("sharpen_bonus", "arrow_bonus"):
        value = data.get(bonus_field, 0)  # type: ignore[union-attr]
        _require(
            isinstance(value, int) and not isinstance(value, bool)
            and 0 <= value <= 3,
            f"Save field '{field}.{bonus_field}' must be an integer in [0, 3].",
        )

    # Aether-font boons are additive (older saves: 0) and uncapped
    # by design — one +1 per font channeled — but a corrupt or
    # hand-edited save still cannot go negative or absurd.
    for bonus_field in ("font_attack_bonus", "font_defense_bonus"):
        value = data.get(bonus_field, 0)  # type: ignore[union-attr]
        _require(
            isinstance(value, int) and not isinstance(value, bool)
            and 0 <= value <= 999,
            f"Save field '{field}.{bonus_field}' must be an integer in [0, 999].",
        )

    aiming_at = _as_int(data.get("aiming_at", 0), f"{field}.aiming_at", minimum=0)  # type: ignore[union-attr]
    _require(aiming_at <= 1, f"Save field '{field}.aiming_at' must be 0 or 1.")
    return Fighter(
        name=_as_str(data.get("name"), f"{field}.name"),  # type: ignore[union-attr]
        hp=hp,
        max_hp=max_hp,
        attack=_as_int(data.get("attack"), f"{field}.attack", minimum=0),  # type: ignore[union-attr]
        defense=_as_int(data.get("defense"), f"{field}.defense", minimum=0),  # type: ignore[union-attr]
        speed=_as_int(data.get("speed"), f"{field}.speed", minimum=1),  # type: ignore[union-attr]
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        color=_as_color(data.get("color"), f"{field}.color"),  # type: ignore[union-attr]
        key=key,
        ranged_range=_as_int(
            data.get("ranged_range", 0), f"{field}.ranged_range", minimum=0  # type: ignore[union-attr]
        ),
        ranged_attack=ranged_attack,
        inflicts_status=(
            _status_from_dict(inflicts, f"{field}.inflicts_status")
            if inflicts is not None
            else None
        ),
        statuses=statuses,
        aiming=_as_bool(data.get("aiming", False), f"{field}.aiming"),  # type: ignore[union-attr]
        aiming_at=aiming_at,
        alerted_turns=_as_int(data.get("alerted_turns", 0), f"{field}.alerted_turns", minimum=0),  # type: ignore[union-attr]
        is_boss=is_boss,
        boss_phase=boss_phase,
        boss_telegraph_kind=boss_telegraph_kind,
        boss_telegraph_target=boss_telegraph_target,
        boss_special_cooldown=boss_special_cooldown,
        boss_fight_turns=boss_fight_turns,
        boss_enrage=boss_enrage,
        boss_phase_triggered=boss_phase_triggered,
        boss_enrage_triggered=boss_enrage_triggered,
        boss_enrage_pending=boss_enrage_pending,
        herald_marks=tuple(herald_marks),
        ember_marks=tuple(ember_marks),
        chest_mimic=chest_mimic,
        is_elite=is_elite,
        elite_drop=elite_drop,
        elite_drop_claimed=_as_bool(
            data.get("elite_drop_claimed", False), f"{field}.elite_drop_claimed"  # type: ignore[union-attr]
        ),
        is_bounty=is_bounty,
        elite_affix=elite_affix,
        affix_marker=affix_marker,
        affix_drain_fraction=float(affix_drain),
        affix_thorns_damage=_as_int(
            data.get("affix_thorns_damage", 0),  # type: ignore[union-attr]
            f"{field}.affix_thorns_damage", minimum=0,
        ),
        affix_thorns_fraction=float(affix_thorns_fraction),
        affix_thorns_cap=_as_int(
            data.get("affix_thorns_cap", 0),  # type: ignore[union-attr]
            f"{field}.affix_thorns_cap", minimum=0,
        ),
        affix_extra_steps=_as_int(
            data.get("affix_extra_steps", 0),  # type: ignore[union-attr]
            f"{field}.affix_extra_steps", minimum=0,
        ),
        affix_blast_damage=_as_int(
            data.get("affix_blast_damage", 0),  # type: ignore[union-attr]
            f"{field}.affix_blast_damage", minimum=0,
        ),
        affix_blast_radius=_as_int(
            data.get("affix_blast_radius", 0),  # type: ignore[union-attr]
            f"{field}.affix_blast_radius", minimum=0,
        ),
        affix_fuse_turns=_as_int(
            data.get("affix_fuse_turns", 0),  # type: ignore[union-attr]
            f"{field}.affix_fuse_turns", minimum=0,
        ),
        affix_fuse=_as_int(
            data.get("affix_fuse", 0), f"{field}.affix_fuse", minimum=0  # type: ignore[union-attr]
        ),
        affix_primed_turn=_as_int(
            data.get("affix_primed_turn", 0),  # type: ignore[union-attr]
            f"{field}.affix_primed_turn", minimum=0,
        ),
        affix_regen_per_turn=_as_int(
            data.get("affix_regen_per_turn", 0),  # type: ignore[union-attr]
            f"{field}.affix_regen_per_turn", minimum=0,
        ),
        affix_regen_delay=_as_int(
            data.get("affix_regen_delay", 0),  # type: ignore[union-attr]
            f"{field}.affix_regen_delay", minimum=0,
        ),
        is_champion=is_champion,
        champion_drop=champion_drop,
        champion_drop_claimed=_as_bool(
            data.get("champion_drop_claimed", False),  # type: ignore[union-attr]
            f"{field}.champion_drop_claimed",
        ),
        stun_immunity=_as_int(
            data.get("stun_immunity", 0), f"{field}.stun_immunity", minimum=0  # type: ignore[union-attr]
        ),
        armor_bonus=_as_int(
            data.get("armor_bonus", 0), f"{field}.armor_bonus", minimum=0  # type: ignore[union-attr]
        ),
        armor_key=armor_key,
        armor_name=armor_name,
        weapon_bonus=_as_int(
            data.get("weapon_bonus", 0), f"{field}.weapon_bonus", minimum=0  # type: ignore[union-attr]
        ),
        weapon_key=weapon_key,
        weapon_name=weapon_name,
        weapon_reach=_as_int(
            data.get("weapon_reach", 1), f"{field}.weapon_reach", minimum=1  # type: ignore[union-attr]
        ),
        amulet_key=amulet_key,
        amulet_name=amulet_name,
        amulet_passive=amulet_passive,
        amulet_score=_as_int(
            data.get("amulet_score", 0), f"{field}.amulet_score", minimum=0  # type: ignore[union-attr]
        ),
        amulet_defense=_as_int(
            data.get("amulet_defense", 0), f"{field}.amulet_defense", minimum=0  # type: ignore[union-attr]
        ),
        amulet_thorns=_as_int(
            data.get("amulet_thorns", 0), f"{field}.amulet_thorns", minimum=0  # type: ignore[union-attr]
        ),
        amulet_gold_percent=_as_int(
            data.get("amulet_gold_percent", 0),  # type: ignore[union-attr]
            f"{field}.amulet_gold_percent", minimum=0,
        ),
        behavior=behavior,
        ai_state=ai_state,
        uid=_as_int(data.get("uid", 0), f"{field}.uid", minimum=0),  # type: ignore[union-attr]
        shield_hp=_as_int(
            data.get("shield_hp", 0), f"{field}.shield_hp", minimum=0  # type: ignore[union-attr]
        ),
        shield_max=_as_int(
            data.get("shield_max", 0), f"{field}.shield_max", minimum=0  # type: ignore[union-attr]
        ),
        shield_regen_delay=_as_int(
            data.get("shield_regen_delay", 0),  # type: ignore[union-attr]
            f"{field}.shield_regen_delay", minimum=0,
        ),
        split_generation=_as_int(
            data.get("split_generation", 0),  # type: ignore[union-attr]
            f"{field}.split_generation", minimum=0,
        ),
        summon_cooldown=_as_int(
            data.get("summon_cooldown", 0),  # type: ignore[union-attr]
            f"{field}.summon_cooldown", minimum=0,
        ),
        summons_made=_as_int(
            data.get("summons_made", 0), f"{field}.summons_made", minimum=0  # type: ignore[union-attr]
        ),
        is_summoned=_as_bool(
            data.get("is_summoned", False), f"{field}.is_summoned"  # type: ignore[union-attr]
        ),
        summon_owner_uid=_as_int(
            data.get("summon_owner_uid", 0),  # type: ignore[union-attr]
            f"{field}.summon_owner_uid", minimum=0,
        ),
        arrival_delay_turns=_as_int(
            data.get("arrival_delay_turns", 0),  # type: ignore[union-attr]
            f"{field}.arrival_delay_turns", minimum=0,

        ),
        armor_enchant=armor_enchant,
        armor_enchant_score=_as_int(
            data.get("armor_enchant_score", 0),  # type: ignore[union-attr]
            f"{field}.armor_enchant_score",
            minimum=0,
        ),
        armor_thorns=_as_int(
            data.get("armor_thorns", 0), f"{field}.armor_thorns", minimum=0  # type: ignore[union-attr]
        ),
        weapon_enchant=weapon_enchant,
        weapon_enchant_score=_as_int(
            data.get("weapon_enchant_score", 0),  # type: ignore[union-attr]
            f"{field}.weapon_enchant_score",
            minimum=0,
        ),
        weapon_lifesteal=_as_int(
            data.get("weapon_lifesteal", 0),  # type: ignore[union-attr]
            f"{field}.weapon_lifesteal",
            minimum=0,

        ),
        weapon_frost_chance=_as_chance(
            data.get("weapon_frost_chance", 0.0),  # type: ignore[union-attr]
            f"{field}.weapon_frost_chance",
        ),
        weapon_storm_chance=_as_chance(
            data.get("weapon_storm_chance", 0.0),  # type: ignore[union-attr]
            f"{field}.weapon_storm_chance",
        ),
        weapon_storm_damage=_as_int(
            data.get("weapon_storm_damage", 0),  # type: ignore[union-attr]
            f"{field}.weapon_storm_damage",
            minimum=0,
        ),
        weapon_storm_range=_as_int(
            data.get("weapon_storm_range", 0),  # type: ignore[union-attr]
            f"{field}.weapon_storm_range",
            minimum=0,
        ),
        weapon_venom_chance=_as_chance(
            data.get("weapon_venom_chance", 0.0),  # type: ignore[union-attr]
            f"{field}.weapon_venom_chance",
        ),
        weapon_void_chance=_as_chance(
            data.get("weapon_void_chance", 0.0),  # type: ignore[union-attr]
            f"{field}.weapon_void_chance",
        ),
        weapon_dawn_chance=_as_chance(
            data.get("weapon_dawn_chance", 0.0),  # type: ignore[union-attr]
            f"{field}.weapon_dawn_chance",
        ),
        weapon_dawn_heal=_as_int(
            data.get("weapon_dawn_heal", 0),  # type: ignore[union-attr]
            f"{field}.weapon_dawn_heal",
            minimum=0,
        ),
        weapon_rift_chance=_as_chance(
            data.get("weapon_rift_chance", 0.0),  # type: ignore[union-attr]
            f"{field}.weapon_rift_chance",
        ),
        weapon_rift_range=_as_int(
            data.get("weapon_rift_range", 0),  # type: ignore[union-attr]
            f"{field}.weapon_rift_range",
            minimum=0,
        ),
        weapon_reaper_chance=_as_chance(
            data.get("weapon_reaper_chance", 0.0),  # type: ignore[union-attr]
            f"{field}.weapon_reaper_chance",
        ),
        weapon_reaper_threshold=_as_chance(
            data.get("weapon_reaper_threshold", 0.0),  # type: ignore[union-attr]
            f"{field}.weapon_reaper_threshold",
        ),
        forge_weapon_bonus=_as_forge_tier(
            data.get("forge_weapon_bonus", 0),  # type: ignore[union-attr]
            f"{field}.forge_weapon_bonus",
        ),
        forge_armor_bonus=_as_forge_tier(
            data.get("forge_armor_bonus", 0),  # type: ignore[union-attr]
            f"{field}.forge_armor_bonus",

        ),

        sharpen_bonus=data.get("sharpen_bonus", 0),  # type: ignore[union-attr]
        arrow_bonus=data.get("arrow_bonus", 0),  # type: ignore[union-attr]

        font_attack_bonus=data.get("font_attack_bonus", 0),  # type: ignore[union-attr]
        font_defense_bonus=data.get("font_defense_bonus", 0),  # type: ignore[union-attr]

    )


def item_from_dict(data: JsonObject, field: str) -> Item:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    kind = _as_str(data.get("kind"), f"{field}.kind")  # type: ignore[union-attr]
    _require(kind in _ITEM_KINDS, f"Save field '{field}.kind' is not a known item kind.")
    for optional in (
        "status_on_hit", "secondary_status_on_hit",
        "cures_status", "grants_status",
    ):
        value = data.get(optional)  # type: ignore[union-attr]
        _require(
            value is None or (isinstance(value, str) and bool(value)),
            f"Save field '{field}.{optional}' must be text or null.",
        )
    effect = data.get("effect", "")  # type: ignore[union-attr]
    _require(isinstance(effect, str), f"Save field '{field}.effect' must be text.")
    # Additive amulet field; older saves omit it and load "".
    passive = data.get("passive", "")  # type: ignore[union-attr]
    _require(isinstance(passive, str), f"Save field '{field}.passive' must be text.")
    # Additive enchanted-gear field; older saves omit it.
    enchant = data.get("enchant", "")  # type: ignore[union-attr]
    _require(isinstance(enchant, str), f"Save field '{field}.enchant' must be text.")
    return Item(
        key=_as_str(data.get("key"), f"{field}.key"),  # type: ignore[union-attr]
        name=_as_str(data.get("name"), f"{field}.name"),  # type: ignore[union-attr]
        kind=kind,
        heal=_as_int(data.get("heal", 0), f"{field}.heal", minimum=0),  # type: ignore[union-attr]
        color=_as_color(data.get("color"), f"{field}.color"),  # type: ignore[union-attr]
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        damage=_as_int(data.get("damage", 0), f"{field}.damage", minimum=0),  # type: ignore[union-attr]
        range=_as_int(data.get("range", 0), f"{field}.range", minimum=0),  # type: ignore[union-attr]
        amount=_as_int(data.get("amount", 1), f"{field}.amount", minimum=1),  # type: ignore[union-attr]
        status_on_hit=data.get("status_on_hit"),  # type: ignore[union-attr]
        # Additive: older saves omit it and load as a plain item.
        secondary_status_on_hit=data.get("secondary_status_on_hit"),  # type: ignore[union-attr]
        cures_status=data.get("cures_status"),  # type: ignore[union-attr]
        grants_status=data.get("grants_status"),  # type: ignore[union-attr]
        defense_bonus=_as_int(
            data.get("defense_bonus", 0), f"{field}.defense_bonus", minimum=0  # type: ignore[union-attr]
        ),
        attack_bonus=_as_int(
            data.get("attack_bonus", 0), f"{field}.attack_bonus", minimum=0  # type: ignore[union-attr]
        ),
        passive=passive,
        reach=_as_int(
            data.get("reach", 1), f"{field}.reach", minimum=1  # type: ignore[union-attr]
        ),
        effect=effect,
        # Additive: older saves have no smoke_turns and load as 0.
        smoke_turns=_as_int(
            data.get("smoke_turns", 0), f"{field}.smoke_turns", minimum=0
        ),
        enchant=enchant,
        enchant_score=_as_int(
            data.get("enchant_score", 0), f"{field}.enchant_score", minimum=0  # type: ignore[union-attr]
        ),
        lifesteal=_as_int(
            data.get("lifesteal", 0), f"{field}.lifesteal", minimum=0  # type: ignore[union-attr]
        ),
        thorns=_as_int(
            data.get("thorns", 0), f"{field}.thorns", minimum=0  # type: ignore[union-attr]

        ),
        frost_chance=_as_chance(
            data.get("frost_chance", 0.0), f"{field}.frost_chance"  # type: ignore[union-attr]
        ),
        storm_chance=_as_chance(
            data.get("storm_chance", 0.0), f"{field}.storm_chance"  # type: ignore[union-attr]
        ),
        storm_damage=_as_int(
            data.get("storm_damage", 0), f"{field}.storm_damage", minimum=0  # type: ignore[union-attr]
        ),
        storm_range=_as_int(
            data.get("storm_range", 0), f"{field}.storm_range", minimum=0  # type: ignore[union-attr]
        ),
        venom_chance=_as_chance(
            data.get("venom_chance", 0.0), f"{field}.venom_chance"  # type: ignore[union-attr]
        ),
        void_chance=_as_chance(
            data.get("void_chance", 0.0), f"{field}.void_chance"  # type: ignore[union-attr]
        ),
        dawn_chance=_as_chance(
            data.get("dawn_chance", 0.0), f"{field}.dawn_chance"  # type: ignore[union-attr]
        ),
        dawn_heal=_as_int(
            data.get("dawn_heal", 0), f"{field}.dawn_heal", minimum=0  # type: ignore[union-attr]
        ),
        rift_chance=_as_chance(
            data.get("rift_chance", 0.0), f"{field}.rift_chance"  # type: ignore[union-attr]
        ),
        rift_range=_as_int(
            data.get("rift_range", 0), f"{field}.rift_range", minimum=0  # type: ignore[union-attr]
        ),
        reaper_chance=_as_chance(
            data.get("reaper_chance", 0.0), f"{field}.reaper_chance"  # type: ignore[union-attr]
        ),
        reaper_threshold=_as_chance(
            data.get("reaper_threshold", 0.0), f"{field}.reaper_threshold"  # type: ignore[union-attr]
        ),
        # Additive (item wave 2): older saves load as 0/0.
        duration=_as_int(
            data.get("duration", 0), f"{field}.duration", minimum=0
        ),
        damage_delta=_as_int(
            data.get("damage_delta", 0), f"{field}.damage_delta"

        ),
    )


def trap_from_dict(data: JsonObject, field: str) -> Trap:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    status_key = data.get("status_key")  # type: ignore[union-attr]
    _require(
        status_key is None or (isinstance(status_key, str) and bool(status_key)),
        f"Save field '{field}.status_key' must be text or null.",
    )
    effect = data.get("effect", "")  # type: ignore[union-attr]
    _require(
        isinstance(effect, str)
        and effect in ("", "dart", "alarm", "teleport"),
        f"Save field '{field}.effect' must be a known trap effect.",
    )
    armed_by = _as_int(data.get("armed_by", 0), f"{field}.armed_by", minimum=0)  # type: ignore[union-attr]
    _require(armed_by <= 1, f"Save field '{field}.armed_by' must be 0 or 1.")
    glyph = data.get("glyph", "^")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    return Trap(
        key=_as_str(data.get("key"), f"{field}.key"),  # type: ignore[union-attr]
        name=_as_str(data.get("name"), f"{field}.name"),  # type: ignore[union-attr]
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        damage=_as_int(data.get("damage", 0), f"{field}.damage", minimum=0),  # type: ignore[union-attr]
        status_key=status_key,
        color=_as_color(data.get("color", [255, 255, 255]), f"{field}.color"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        revealed=_as_bool(data.get("revealed", False), f"{field}.revealed"),  # type: ignore[union-attr]
        triggered=_as_bool(data.get("triggered", False), f"{field}.triggered"),  # type: ignore[union-attr]
        # Additive: saves from before disarming load as never disarmed.
        disarmed=_as_bool(data.get("disarmed", False), f"{field}.disarmed"),  # type: ignore[union-attr]
        effect=effect,  # type: ignore[arg-type]
        range=_as_int(data.get("range", 4), f"{field}.range", minimum=1),  # type: ignore[union-attr]
        radius=_as_int(data.get("radius", 10), f"{field}.radius", minimum=1),  # type: ignore[union-attr]
        duration=_as_int(data.get("duration", 6), f"{field}.duration", minimum=1),  # type: ignore[union-attr]
        armed=_as_bool(data.get("armed", False), f"{field}.armed"),  # type: ignore[union-attr]
        armed_at_turn=_as_int(data.get("armed_at_turn", -1), f"{field}.armed_at_turn", minimum=-1),  # type: ignore[union-attr]
        armed_by=armed_by,
    )


def door_from_dict(data: JsonObject, field: str) -> LockedDoor:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    return LockedDoor(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        alcove=_as_position(data.get("alcove"), f"{field}.alcove"),  # type: ignore[union-attr]
        locked=_as_bool(data.get("locked", True), f"{field}.locked"),  # type: ignore[union-attr]
    )


def secret_from_dict(data: JsonObject, field: str) -> SecretRoom:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    tiles_data = data.get("tiles")  # type: ignore[union-attr]
    _require(
        isinstance(tiles_data, list) and len(tiles_data) == 6,
        f"Save field '{field}.tiles' must list the 6 chamber tiles.",
    )
    tiles = tuple(
        _as_position(entry, f"{field}.tiles[{index}]")
        for index, entry in enumerate(tiles_data)  # type: ignore[arg-type]
    )
    _require(
        len(set(tiles)) == len(tiles),
        f"Save field '{field}.tiles' has a duplicate tile.",
    )
    secret = SecretRoom(
        door=_as_position(data.get("door"), f"{field}.door"),  # type: ignore[union-attr]
        entry=_as_position(data.get("entry"), f"{field}.entry"),  # type: ignore[union-attr]
        tiles=tiles,
        chest=_as_position(data.get("chest"), f"{field}.chest"),  # type: ignore[union-attr]
        mimic=_as_bool(data.get("mimic", False), f"{field}.mimic"),  # type: ignore[union-attr]
        revealed=_as_bool(data.get("revealed", False), f"{field}.revealed"),  # type: ignore[union-attr]
        opened=_as_bool(data.get("opened", False), f"{field}.opened"),  # type: ignore[union-attr]
        chest_opened=_as_bool(  # type: ignore[union-attr]
            data.get("chest_opened", False), f"{field}.chest_opened"
        ),
        hinted=_as_bool(data.get("hinted", False), f"{field}.hinted"),  # type: ignore[union-attr]
    )
    # State the game itself can never produce is a corrupt save:
    # opening reveals, and the chest waits behind the door.
    _require(
        not secret.opened or secret.revealed,
        f"Save field '{field}' is open but never revealed.",
    )
    _require(
        not secret.chest_opened or secret.opened,
        f"Save field '{field}' has an opened chest behind a shut door.",
    )
    _require(
        secret.chest in secret.tiles,
        f"Save field '{field}.chest' is outside the chamber.",
    )
    _require(
        secret.door not in secret.tiles
        and secret.entry not in secret.tiles
        and secret.door != secret.entry,
        f"Save field '{field}' has overlapping door/entry/chamber tiles.",
    )
    _require(
        abs(secret.door[0] - secret.entry[0])
        + abs(secret.door[1] - secret.entry[1])
        == 1,
        f"Save field '{field}.door' does not face its entry tile.",
    )
    return secret


def sealed_vault_from_dict(data: JsonObject, field: str) -> SealedVault:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    tiles_data = data.get("tiles")  # type: ignore[union-attr]
    _require(
        isinstance(tiles_data, list) and len(tiles_data) == 6,
        f"Save field '{field}.tiles' must list the 6 chamber tiles.",
    )
    tiles = tuple(
        _as_position(entry, f"{field}.tiles[{index}]")
        for index, entry in enumerate(tiles_data)  # type: ignore[arg-type]
    )
    _require(
        len(set(tiles)) == len(tiles),
        f"Save field '{field}.tiles' has a duplicate tile.",
    )
    gear_key = data.get("gear_key")  # type: ignore[union-attr]
    _require(
        gear_key in WEAPON_TIERS or gear_key in ARMOR_TIERS,
        f"Save field '{field}.gear_key' is unknown: {gear_key!r}.",
    )
    consumables_data = data.get("consumables", list(CHEST_CONSUMABLES))  # type: ignore[union-attr]
    _require(
        isinstance(consumables_data, list)
        and all(key in CHEST_CONSUMABLES for key in consumables_data),
        f"Save field '{field}.consumables' must be known item keys.",
    )
    vault = SealedVault(
        door=_as_position(data.get("door"), f"{field}.door"),  # type: ignore[union-attr]
        entry=_as_position(data.get("entry"), f"{field}.entry"),  # type: ignore[union-attr]
        tiles=tiles,
        chest=_as_position(data.get("chest"), f"{field}.chest"),  # type: ignore[union-attr]
        guardian=_as_position(data.get("guardian"), f"{field}.guardian"),  # type: ignore[union-attr]
        gear_key=gear_key,  # type: ignore[arg-type]
        consumables=tuple(consumables_data),
        arrows=_as_int(data.get("arrows", 0), f"{field}.arrows", minimum=0),  # type: ignore[union-attr]
        opened=_as_bool(data.get("opened", False), f"{field}.opened"),  # type: ignore[union-attr]
        chest_opened=_as_bool(  # type: ignore[union-attr]
            data.get("chest_opened", False), f"{field}.chest_opened"
        ),
    )
    # State the game itself can never produce is a corrupt save:
    # the chest waits behind the sealed door, and both the chest
    # and the guardian stand inside the chamber.
    _require(
        not vault.chest_opened or vault.opened,
        f"Save field '{field}' has an opened chest behind a sealed door.",
    )
    _require(
        vault.chest in vault.tiles,
        f"Save field '{field}.chest' is outside the chamber.",
    )
    _require(
        vault.guardian in vault.tiles and vault.guardian != vault.chest,
        f"Save field '{field}.guardian' is outside the chamber "
        "or on the chest.",
    )
    _require(
        vault.door not in vault.tiles
        and vault.entry not in vault.tiles
        and vault.door != vault.entry,
        f"Save field '{field}' has overlapping door/entry/chamber tiles.",
    )
    _require(
        abs(vault.door[0] - vault.entry[0])
        + abs(vault.door[1] - vault.entry[1])
        == 1,
        f"Save field '{field}.door' does not face its entry tile.",
    )
    return vault


def shrine_from_dict(data: JsonObject, field: str) -> Shrine:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    heal_fraction = data.get("heal_fraction", 0.4)  # type: ignore[union-attr]
    _require(
        isinstance(heal_fraction, (int, float))
        and not isinstance(heal_fraction, bool)
        and 0 < heal_fraction <= 1,
        f"Save field '{field}.heal_fraction' must be in (0, 1].",
    )
    glyph = data.get("glyph", "&")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    effect = data.get("effect", "heal")  # type: ignore[union-attr]
    _require(
        effect in ("heal", "ward", "forge"),
        f"Save field '{field}.effect' must be 'heal', 'ward', or 'forge'.",
    )
    ward_turns = data.get("ward_turns", 3 if effect == "ward" else 0)  # type: ignore[union-attr]
    _require(
        isinstance(ward_turns, int)
        and not isinstance(ward_turns, bool)
        and 0 <= ward_turns <= 5,
        f"Save field '{field}.ward_turns' must be an integer in [0, 5].",
    )
    offered_enchant = data.get("offered_enchant", "")  # type: ignore[union-attr]
    _require(
        isinstance(offered_enchant, str),
        f"Save field '{field}.offered_enchant' must be a string.",
    )
    return Shrine(
        key=_as_str(data.get("key"), f"{field}.key"),  # type: ignore[union-attr]
        name=_as_str(data.get("name"), f"{field}.name"),  # type: ignore[union-attr]
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        heal_fraction=float(heal_fraction),  # type: ignore[arg-type]
        color=_as_color(data.get("color", [95, 235, 170]), f"{field}.color"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
        effect=effect,  # type: ignore[arg-type]
        ward_turns=ward_turns,  # type: ignore[arg-type]
        offered_enchant=offered_enchant,  # type: ignore[arg-type]
        offer_rerolled=_as_bool(
            data.get("offer_rerolled", False),  # type: ignore[union-attr]
            f"{field}.offer_rerolled",
        ),
    )


def _as_forge_tier(value: object, field: str) -> int:
    _require(
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= FORGE_MAX_TIER,
        f"Save field '{field}' must be an integer in [0, {FORGE_MAX_TIER}].",
    )
    return cast(int, value)


def aether_font_to_dict(font: AetherFont) -> JsonObject:
    return {
        "position": list(font.position),
        "boon": font.boon,
        "name": font.name,
        "glyph": font.glyph,
        "color": list(font.color),
        "channel_turns": font.channel_turns,
        "attack_bonus": font.attack_bonus,
        "defense_bonus": font.defense_bonus,
        "max_hp_bonus": font.max_hp_bonus,
        "spent": font.spent,
    }


def aether_font_from_dict(
    data: JsonObject | None, field: str = "aether_font"
) -> AetherFont | None:
    """This floor's Aether Font, or None (additive: older saves omit it).

    The boon must be one of the fixed set and the magnitudes in
    the same ranges the settings loader allows, so a hand-edited
    save cannot mint a font with an unknown gift or a huge one.
    """
    if data is None:
        return None
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    boon = data.get("boon")  # type: ignore[union-attr]
    _require(
        boon in FONT_BOONS,
        f"Save field '{field}.boon' is unknown: {boon!r}.",
    )
    glyph = data.get("glyph", "Ω")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    for capped, cap in (
        ("channel_turns", 10),
        ("attack_bonus", 99),
        ("defense_bonus", 99),
        ("max_hp_bonus", 999),
    ):
        value = data.get(capped)  # type: ignore[union-attr]
        if value is not None:
            _require(
                isinstance(value, int)
                and not isinstance(value, bool)
                and value <= cap,
                f"Save field '{field}.{capped}' must be an integer "
                f"no greater than {cap}.",
            )
    return AetherFont(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        boon=boon,  # type: ignore[arg-type]
        name=_as_str(data.get("name", "Aether Font"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [140, 220, 255]), f"{field}.color"),  # type: ignore[union-attr]
        channel_turns=_as_int(  # type: ignore[union-attr]
            data.get("channel_turns", 3), f"{field}.channel_turns", minimum=1
        ),
        attack_bonus=_as_int(  # type: ignore[union-attr]
            data.get("attack_bonus", 1), f"{field}.attack_bonus", minimum=0
        ),
        defense_bonus=_as_int(  # type: ignore[union-attr]
            data.get("defense_bonus", 1), f"{field}.defense_bonus", minimum=0
        ),
        max_hp_bonus=_as_int(  # type: ignore[union-attr]
            data.get("max_hp_bonus", 10), f"{field}.max_hp_bonus", minimum=1
        ),
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
    )


def gamblers_chest_to_dict(chest: GamblersChest) -> JsonObject:
    return {
        "position": list(chest.position),
        "stake": chest.stake,
        "outcome": chest.outcome,
        "name": chest.name,
        "glyph": chest.glyph,
        "color": list(chest.color),
        "played": chest.played,
    }


def gamblers_chest_from_dict(
    data: JsonObject | None, field: str = "gamblers_chest"
) -> GamblersChest | None:
    """This floor's Gambler's Chest, or None (additive field).

    The outcome must be one of the fixed table and the stake in
    a sane range, so a hand-edited save cannot mint a chest with
    an unknown roll or a fortune-sized stake.
    """
    if data is None:
        return None
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    outcome = data.get("outcome")  # type: ignore[union-attr]
    _require(
        outcome in OUTCOMES,
        f"Save field '{field}.outcome' is unknown: {outcome!r}.",
    )
    glyph = data.get("glyph", "¢")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    stake = data.get("stake", 0)  # type: ignore[union-attr]
    if stake is not None:
        _require(
            isinstance(stake, int)
            and not isinstance(stake, bool)
            and stake <= 10000,
            f"Save field '{field}.stake' must be an integer "
            "no greater than 10000.",
        )
    return GamblersChest(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        stake=_as_int(stake, f"{field}.stake", minimum=1),  # type: ignore[arg-type]
        outcome=outcome,  # type: ignore[arg-type]
        name=_as_str(data.get("name", "Gambler's Chest"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [190, 90, 230]), f"{field}.color"),  # type: ignore[union-attr]
        played=_as_bool(data.get("played", False), f"{field}.played"),  # type: ignore[union-attr]
    )


def wishing_well_to_dict(well: WishingWell) -> JsonObject:
    return {
        "position": list(well.position),
        "cost": well.cost,
        "blessing": well.blessing,
        "name": well.name,
        "glyph": well.glyph,
        "color": list(well.color),
        "spent": well.spent,
    }


def wishing_well_from_dict(
    data: JsonObject | None, field: str = "wishing_well"
) -> WishingWell | None:
    """This floor's Wishing Well, or None (additive field).

    The blessing must be one of the fixed pool and the cost
    in a sane range, so a hand-edited save cannot mint a
    well with an unknown gift or a fortune-sized price.
    """
    if data is None:
        return None
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    blessing = data.get("blessing")  # type: ignore[union-attr]
    _require(
        blessing in BLESSINGS,
        f"Save field '{field}.blessing' is unknown: {blessing!r}.",
    )
    glyph = data.get("glyph", "°")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    cost = data.get("cost", 0)  # type: ignore[union-attr]
    if cost is not None:
        _require(
            isinstance(cost, int)
            and not isinstance(cost, bool)
            and cost <= 10000,
            f"Save field '{field}.cost' must be an integer "
            "no greater than 10000.",
        )
    return WishingWell(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        cost=_as_int(cost, f"{field}.cost", minimum=1),  # type: ignore[arg-type]
        blessing=blessing,  # type: ignore[arg-type]
        name=_as_str(data.get("name", "Wishing Well"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [70, 170, 225]), f"{field}.color"),  # type: ignore[union-attr]
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
    )


def portal_pair_to_dict(pair: PortalPair) -> JsonObject:
    return {
        "first": list(pair.first),
        "second": list(pair.second),
        "name": pair.name,
        "glyph": pair.glyph,
        "color": list(pair.color),
    }


def portal_pair_from_dict(
    data: JsonObject | None, field: str = "portals"
) -> PortalPair | None:
    """This floor's portal pair, or None (additive field).

    The two gates must be distinct tiles, so a hand-edited save
    cannot fold the pair into a single self-linked gate.
    """
    if data is None:
        return None
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    glyph = data.get("glyph", "Θ")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    first = _as_position(data.get("first"), f"{field}.first")  # type: ignore[union-attr]
    second = _as_position(data.get("second"), f"{field}.second")  # type: ignore[union-attr]
    _require(
        first != second,
        f"Save field '{field}' must name two distinct tiles.",
    )
    return PortalPair(
        first=first,  # type: ignore[arg-type]
        second=second,  # type: ignore[arg-type]
        name=_as_str(data.get("name", "Portal"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [64, 224, 208]), f"{field}.color"),  # type: ignore[union-attr]
    )


def forge_from_dict(data: JsonObject | None, field: str = "forge") -> Forge | None:
    """This floor's forge, or None (additive: older saves omit it)."""
    if data is None:
        return None
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    spent = _as_bool(data.get("spent", False), f"{field}.spent")  # type: ignore[union-attr]
    choice = data.get("choice", "")  # type: ignore[union-attr]
    _require(
        choice == "" or choice in FORGE_CHOICES,
        f"Save field '{field}.choice' is unknown: {choice!r}.",
    )
    _require(
        spent == bool(choice),
        f"Save field '{field}' is spent without a choice (or vice versa).",
    )
    return Forge(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        spent=spent,
        choice=choice,  # type: ignore[arg-type]
    )


def campfire_from_dict(data: JsonObject, field: str) -> Campfire:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    spent = _as_bool(data.get("spent", False), f"{field}.spent")  # type: ignore[union-attr]
    choice = data.get("choice", "")  # type: ignore[union-attr]
    _require(
        choice == "" or choice in CAMPFIRE_CHOICES,
        f"Save field '{field}.choice' is unknown: {choice!r}.",
    )
    _require(
        spent == bool(choice),
        f"Save field '{field}' is spent without a choice (or vice versa).",
    )
    return Campfire(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        spent=spent,
        choice=choice,  # type: ignore[arg-type]
    )
def merchant_from_dict(data: JsonObject, field: str) -> Merchant:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    glyph = data.get("glyph", "$")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    stock_data = data.get("stock", [])  # type: ignore[union-attr]
    _require(
        isinstance(stock_data, list) and len(stock_data) <= 16,
        f"Save field '{field}.stock' must be a list of at most 16 entries.",
    )
    stock = []
    for index, entry in enumerate(stock_data):  # type: ignore[union-attr]
        entry_field = f"{field}.stock[{index}]"
        _require(
            isinstance(entry, dict),
            f"Save field '{entry_field}' must be an object.",
        )
        stock.append(
            StockEntry(
                key=_as_str(entry.get("key"), f"{entry_field}.key"),
                price=_as_int(entry.get("price"), f"{entry_field}.price", minimum=1),
                quantity=_as_int(
                    entry.get("quantity", 1), f"{entry_field}.quantity", minimum=0
                ),
            )
        )
    return Merchant(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        stock=stock,
        name=_as_str(data.get("name", "Merchant"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [245, 205, 80]), f"{field}.color"),  # type: ignore[union-attr]

    )




def tinker_from_dict(data: JsonObject, field: str) -> Tinker:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    glyph = data.get("glyph", "¶")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    return Tinker(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        name=_as_str(data.get("name", "Tinker"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [215, 155, 95]), f"{field}.color"),  # type: ignore[union-attr]
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
    )


def cartographer_from_dict(data: JsonObject, field: str) -> Cartographer:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    glyph = data.get("glyph", "¤")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    return Cartographer(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        name=_as_str(data.get("name", "Cartographer"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [140, 195, 110]), f"{field}.color"),  # type: ignore[union-attr]
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
    )


def alchemist_from_dict(data: JsonObject, field: str) -> Alchemist:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    glyph = data.get("glyph", "Æ")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    return Alchemist(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        name=_as_str(data.get("name", "Alchemist"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [178, 120, 230]), f"{field}.color"),  # type: ignore[union-attr]
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
    )


def beastmaster_from_dict(data: JsonObject, field: str) -> Beastmaster:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    glyph = data.get("glyph", "Þ")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    return Beastmaster(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        name=_as_str(data.get("name", "Beastmaster"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [198, 102, 55]), f"{field}.color"),  # type: ignore[union-attr]
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
    )


def jeweler_from_dict(data: JsonObject, field: str) -> Jeweler:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    glyph = data.get("glyph", "◊")  # type: ignore[union-attr]
    _require(
        isinstance(glyph, str) and len(glyph) == 1,
        f"Save field '{field}.glyph' must be a single character.",
    )
    return Jeweler(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        name=_as_str(data.get("name", "Jeweler"), f"{field}.name"),  # type: ignore[union-attr]
        glyph=glyph,  # type: ignore[arg-type]
        color=_as_color(data.get("color", [232, 84, 130]), f"{field}.color"),  # type: ignore[union-attr]
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
    )


def god_shrine_from_dict(data: JsonObject | None, field: str) -> GodShrine | None:
    """A saved god shrine, or None; corrupt offers are rejected."""
    if data is None:
        return None
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    offered = validate_offered(data.get("offered"))  # type: ignore[union-attr]
    _require(
        offered is not None,
        f"Save field '{field}.offered' must name three distinct patrons.",
    )
    return GodShrine(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        offered=offered,  # type: ignore[arg-type]
        spent=_as_bool(data.get("spent", False), f"{field}.spent"),  # type: ignore[union-attr]
    )




def npc_from_dict(data: JsonObject, field: str) -> Npc:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    key = data.get("key")  # type: ignore[union-attr]
    _require(
        isinstance(key, str) and key in PERSONAS_BY_KEY,
        f"Save field '{field}.key' is not a known wanderer.",
    )
    return Npc(
        key=key,  # type: ignore[arg-type]
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
    )


def quest_from_dict(data: JsonObject | None, field: str) -> NpcQuest | None:
    """An active/offered errand, or None; corrupt data raises."""
    if data is None:
        return None
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    kind = data.get("kind")  # type: ignore[union-attr]
    _require(
        kind in QUEST_KINDS,
        f"Save field '{field}.kind' must be 'fetch' or 'slay'.",
    )
    needed = _as_int(data.get("needed"), f"{field}.needed", minimum=1)  # type: ignore[union-attr]
    _require(needed <= 99, f"Save field '{field}.needed' is out of range.")
    progress = _as_int(  # type: ignore[union-attr]
        data.get("progress", 0), f"{field}.progress", minimum=0
    )
    _require(
        progress <= needed,
        f"Save field '{field}.progress' exceeds the quest goal.",
    )
    reward_amount = _as_int(  # type: ignore[union-attr]
        data.get("reward_amount"), f"{field}.reward_amount", minimum=1
    )
    _require(
        reward_amount <= 99,
        f"Save field '{field}.reward_amount' is out of range.",
    )
    return NpcQuest(
        kind=kind,  # type: ignore[arg-type]
        target_key=_as_str(data.get("target_key"), f"{field}.target_key"),  # type: ignore[union-attr]
        target_name=_as_str(data.get("target_name"), f"{field}.target_name"),  # type: ignore[union-attr]
        needed=needed,
        progress=progress,
        reward_key=_as_str(data.get("reward_key"), f"{field}.reward_key"),  # type: ignore[union-attr]
        reward_name=_as_str(data.get("reward_name"), f"{field}.reward_name"),  # type: ignore[union-attr]
        reward_amount=reward_amount,
        giver_name=_as_str(data.get("giver_name"), f"{field}.giver_name"),  # type: ignore[union-attr]
        accepted_level=_as_int(  # type: ignore[union-attr]
            data.get("accepted_level"), f"{field}.accepted_level", minimum=1
        ),
    )



def grid_from_rows(rows: list[Any]) -> Grid:
    _require(
        isinstance(rows, list) and bool(rows),
        "Save field 'grid' must be a non-empty list of rows.",
    )
    _require(
        all(isinstance(row, str) and row for row in rows),  # type: ignore[union-attr]
        "Save field 'grid' rows must be non-empty text.",
    )
    _require(
        len(rows) <= MAX_GRID_DIMENSION,  # type: ignore[arg-type]
        "Save field 'grid' has too many rows.",
    )
    width = len(rows[0])  # type: ignore[index]
    _require(
        width <= MAX_GRID_DIMENSION,
        "Save field 'grid' rows are too wide.",
    )
    _require(
        all(len(row) == width for row in rows),  # type: ignore[union-attr]
        "Save field 'grid' rows must all have the same width.",
    )
    _require(
        all(set(row) <= {"#", "."} for row in rows),  # type: ignore[union-attr]
        "Save field 'grid' may only contain '#' and '.'.",
    )
    return [[FLOOR if tile == "." else WALL for tile in row] for row in rows]  # type: ignore[union-attr]


def rooms_from_data(data: list[Any], grid: Grid) -> list[Room]:
    _require(
        isinstance(data, list) and bool(data),
        "Save field 'rooms' must be a non-empty list.",
    )
    _require(len(data) <= MAX_ROOMS, "Save field 'rooms' has too many entries.")  # type: ignore[arg-type]
    rooms: list[Room] = []
    height = len(grid)
    width = len(grid[0])
    for index, entry in enumerate(data):  # type: ignore[union-attr]
        field = f"rooms[{index}]"
        _require(isinstance(entry, dict), f"Save field '{field}' must be an object.")
        room = Room(
            x=_as_int(entry.get("x"), f"{field}.x", minimum=0),
            y=_as_int(entry.get("y"), f"{field}.y", minimum=0),
            width=_as_int(entry.get("width"), f"{field}.width", minimum=1),
            height=_as_int(entry.get("height"), f"{field}.height", minimum=1),
        )
        _require(
            room.x + room.width <= width and room.y + room.height <= height,
            f"Save field '{field}' extends outside the grid.",
        )
        rooms.append(room)
    return rooms


def require_floor(grid: Grid, position: tuple[int, int], field: str) -> None:
    x, y = position
    _require(
        0 <= y < len(grid) and 0 <= x < len(grid[y]),
        f"Save field '{field}' is outside the grid.",
    )
    _require(grid[y][x] == FLOOR, f"Save field '{field}' is inside a wall.")


def require_in_bounds(grid: Grid, position: tuple[int, int], field: str) -> None:
    x, y = position
    _require(
        0 <= y < len(grid) and 0 <= x < len(grid[y]),
        f"Save field '{field}' is outside the grid.",
    )
