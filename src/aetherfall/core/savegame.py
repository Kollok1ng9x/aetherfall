"""Versioned JSON save format for a run in progress.

The format is deliberately plain JSON so players and contributors can
inspect it, and every field is validated on load: a corrupt or hand-edited
save raises :class:`SaveError` with a readable reason instead of crashing
the game or producing an impossible state (a hero inside a wall, negative
arrows, HP above max, and so on).

Layout (version 1)::

    {
      "format": "aetherfall-save",
      "version": 1,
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
      // "daily" (daily-run flag), "smoke_turns" (active smoke),
      // fighter
      // "is_elite"/"elite_drop"/"elite_drop_claimed" and the elite
      // affix fields ("elite_affix", "affix_*"), item
      // "effect" (scrolls), and status "breaks_on_damage" (frozen)
      // are likewise additive optional fields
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

from aetherfall.core.combat import Fighter
from aetherfall.core.doors import LockedDoor
from aetherfall.core.items import Item
from aetherfall.core.map_gen import FLOOR, WALL, Grid, Room
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import StatusEffect
from aetherfall.core.traps import Trap

SAVE_FORMAT = "aetherfall-save"
SAVE_VERSION = 1

# Generous sanity caps (real saves are ~15 KB on a 44x28 grid): a
# corrupt or hostile file must fail with SaveError, not exhaust memory
# building a million-tile grid or entity list.
MAX_GRID_DIMENSION = 256
MAX_ROOMS = 1024
MAX_STATUSES = 64

_ITEM_KINDS = (
    "potion", "weapon", "ammo", "armor", "bomb", "melee_weapon", "scroll",
    "key", "smoke",
)


class SaveError(ValueError):
    """Raised when save data is missing, corrupt, or from another version."""


# -- serialization ---------------------------------------------------------


def status_to_dict(status: StatusEffect) -> dict:
    return {
        "key": status.key,
        "name": status.name,
        "damage_per_turn": status.damage_per_turn,
        "healing_per_turn": status.healing_per_turn,
        "turns_remaining": status.turns_remaining,
        "skips_turn": status.skips_turn,
        "breaks_on_damage": status.breaks_on_damage,
    }


def fighter_to_dict(fighter: Fighter) -> dict:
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
        "alerted_turns": fighter.alerted_turns,
        "is_boss": fighter.is_boss,
        "is_elite": fighter.is_elite,
        "elite_drop": fighter.elite_drop,
        "elite_drop_claimed": fighter.elite_drop_claimed,
        "elite_affix": fighter.elite_affix,
        "affix_marker": fighter.affix_marker,
        "affix_drain_fraction": fighter.affix_drain_fraction,
        "affix_thorns_damage": fighter.affix_thorns_damage,
        "affix_extra_steps": fighter.affix_extra_steps,
        "affix_blast_damage": fighter.affix_blast_damage,
        "affix_blast_radius": fighter.affix_blast_radius,
        "affix_fuse_turns": fighter.affix_fuse_turns,
        "affix_fuse": fighter.affix_fuse,
        "affix_primed_turn": fighter.affix_primed_turn,
        "stun_immunity": fighter.stun_immunity,
        "armor_bonus": fighter.armor_bonus,
        "armor_key": fighter.armor_key,
        "armor_name": fighter.armor_name,
        "weapon_bonus": fighter.weapon_bonus,
        "weapon_key": fighter.weapon_key,
        "weapon_name": fighter.weapon_name,
    }


def item_to_dict(item: Item) -> dict:
    return {
        "key": item.key,
        "name": item.name,
        "kind": item.kind,
        "heal": item.heal,
        "damage": item.damage,
        "range": item.range,
        "amount": item.amount,
        "status_on_hit": item.status_on_hit,
        "cures_status": item.cures_status,
        "grants_status": item.grants_status,
        "defense_bonus": item.defense_bonus,
        "attack_bonus": item.attack_bonus,
        "effect": item.effect,
        "smoke_turns": item.smoke_turns,
        "color": list(item.color),
        "position": list(item.position),
    }


def trap_to_dict(trap: Trap) -> dict:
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
        "effect": trap.effect,
        "range": trap.range,
        "radius": trap.radius,
        "duration": trap.duration,
        "armed": trap.armed,
        "armed_at_turn": trap.armed_at_turn,
    }


def door_to_dict(door: LockedDoor) -> dict:
    return {
        "position": list(door.position),
        "alcove": list(door.alcove),
        "locked": door.locked,
    }


def shrine_to_dict(shrine: Shrine) -> dict:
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
        _require(value >= minimum, f"Save field '{field}' must be >= {minimum}.")
    return value  # type: ignore[return-value]


def _as_str(value: object, field: str) -> str:
    _require(isinstance(value, str) and bool(value), f"Save field '{field}' must be text.")
    return value  # type: ignore[return-value]


def _as_bool(value: object, field: str) -> bool:
    _require(isinstance(value, bool), f"Save field '{field}' must be true or false.")
    return value  # type: ignore[return-value]


def _as_position(value: object, field: str) -> tuple[int, int]:
    _require(
        isinstance(value, list) and len(value) == 2,
        f"Save field '{field}' must be an [x, y] pair.",
    )
    return (
        _as_int(value[0], field, minimum=0),  # type: ignore[index]
        _as_int(value[1], field, minimum=0),  # type: ignore[index]
    )


def _as_color(value: object, field: str) -> tuple[int, int, int]:
    _require(
        isinstance(value, list) and len(value) == 3,
        f"Save field '{field}' must be an [r, g, b] triple.",
    )
    channels = tuple(_as_int(channel, field, minimum=0) for channel in value)  # type: ignore[union-attr]
    _require(all(channel <= 255 for channel in channels), f"Save field '{field}' is out of range.")
    return channels  # type: ignore[return-value]


def _status_from_dict(data: object, field: str) -> StatusEffect:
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
    )


def fighter_from_dict(data: object, field: str) -> Fighter:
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
    elite_drop = data.get("elite_drop", "")  # type: ignore[union-attr]
    _require(isinstance(elite_drop, str), f"Save field '{field}.elite_drop' must be text.")
    is_boss = _as_bool(data.get("is_boss", False), f"{field}.is_boss")  # type: ignore[union-attr]
    is_elite = _as_bool(data.get("is_elite", False), f"{field}.is_elite")  # type: ignore[union-attr]
    _require(
        not (is_boss and is_elite),
        f"Save field '{field}' is both boss and elite.",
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
    # Caps keep a hand-edited save from priming a floor-wide blast
    # or a hundred-step enemy; real affixes are far below these.
    for affix_field, cap in (
        ("affix_thorns_damage", 99),
        ("affix_extra_steps", 3),
        ("affix_blast_damage", 99),
        ("affix_blast_radius", 3),
        ("affix_fuse_turns", 9),
        ("affix_fuse", 9),
    ):
        value = data.get(affix_field, 0)  # type: ignore[union-attr]
        _require(
            isinstance(value, int) and not isinstance(value, bool)
            and value <= cap,
            f"Save field '{field}.{affix_field}' must be <= {cap}.",
        )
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
        alerted_turns=_as_int(data.get("alerted_turns", 0), f"{field}.alerted_turns", minimum=0),  # type: ignore[union-attr]
        is_boss=is_boss,
        is_elite=is_elite,
        elite_drop=elite_drop,
        elite_drop_claimed=_as_bool(
            data.get("elite_drop_claimed", False), f"{field}.elite_drop_claimed"  # type: ignore[union-attr]
        ),
        elite_affix=elite_affix,
        affix_marker=affix_marker,
        affix_drain_fraction=float(affix_drain),
        affix_thorns_damage=_as_int(
            data.get("affix_thorns_damage", 0),  # type: ignore[union-attr]
            f"{field}.affix_thorns_damage", minimum=0,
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
    )


def item_from_dict(data: object, field: str) -> Item:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    kind = _as_str(data.get("kind"), f"{field}.kind")  # type: ignore[union-attr]
    _require(kind in _ITEM_KINDS, f"Save field '{field}.kind' is not a known item kind.")
    for optional in ("status_on_hit", "cures_status", "grants_status"):
        value = data.get(optional)  # type: ignore[union-attr]
        _require(
            value is None or (isinstance(value, str) and bool(value)),
            f"Save field '{field}.{optional}' must be text or null.",
        )
    effect = data.get("effect", "")  # type: ignore[union-attr]
    _require(isinstance(effect, str), f"Save field '{field}.effect' must be text.")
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
        cures_status=data.get("cures_status"),  # type: ignore[union-attr]
        grants_status=data.get("grants_status"),  # type: ignore[union-attr]
        defense_bonus=_as_int(
            data.get("defense_bonus", 0), f"{field}.defense_bonus", minimum=0  # type: ignore[union-attr]
        ),
        attack_bonus=_as_int(
            data.get("attack_bonus", 0), f"{field}.attack_bonus", minimum=0  # type: ignore[union-attr]
        ),
        effect=effect,
        # Additive: older saves have no smoke_turns and load as 0.
        smoke_turns=_as_int(
            data.get("smoke_turns", 0), f"{field}.smoke_turns", minimum=0
        ),
    )


def trap_from_dict(data: object, field: str) -> Trap:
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
        effect=effect,  # type: ignore[arg-type]
        range=_as_int(data.get("range", 4), f"{field}.range", minimum=1),  # type: ignore[union-attr]
        radius=_as_int(data.get("radius", 10), f"{field}.radius", minimum=1),  # type: ignore[union-attr]
        duration=_as_int(data.get("duration", 6), f"{field}.duration", minimum=1),  # type: ignore[union-attr]
        armed=_as_bool(data.get("armed", False), f"{field}.armed"),  # type: ignore[union-attr]
        armed_at_turn=_as_int(data.get("armed_at_turn", -1), f"{field}.armed_at_turn", minimum=-1),  # type: ignore[union-attr]
    )


def door_from_dict(data: object, field: str) -> LockedDoor:
    _require(isinstance(data, dict), f"Save field '{field}' must be an object.")
    return LockedDoor(
        position=_as_position(data.get("position"), f"{field}.position"),  # type: ignore[union-attr]
        alcove=_as_position(data.get("alcove"), f"{field}.alcove"),  # type: ignore[union-attr]
        locked=_as_bool(data.get("locked", True), f"{field}.locked"),  # type: ignore[union-attr]
    )


def shrine_from_dict(data: object, field: str) -> Shrine:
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
        effect in ("heal", "ward"),
        f"Save field '{field}.effect' must be 'heal' or 'ward'.",
    )
    ward_turns = data.get("ward_turns", 3 if effect == "ward" else 0)  # type: ignore[union-attr]
    _require(
        isinstance(ward_turns, int)
        and not isinstance(ward_turns, bool)
        and 0 <= ward_turns <= 5,
        f"Save field '{field}.ward_turns' must be an integer in [0, 5].",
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
    )


def grid_from_rows(rows: object) -> Grid:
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


def rooms_from_data(data: object, grid: Grid) -> list[Room]:
    _require(
        isinstance(data, list) and bool(data),
        "Save field 'rooms' must be a non-empty list.",
    )
    _require(len(data) <= MAX_ROOMS, "Save field 'rooms' has too many entries.")  # type: ignore[arg-type]
    rooms = []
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
