"""Cursed floors: a floor-wide risk/reward modifier.

From ``min_level`` (4), some non-boss floors are cursed with
exactly one curse from a fixed set of three — a clear penalty,
announced in plain words the moment the floor is entered, in
exchange for richer hoards:

* ``gloom`` — the hero's field of view shrinks (the same radius
  lever the Darkness depth event uses).
* ``frailty`` — the hero's derived defense is -1 while on the
  floor (folded into ``Fighter.defense_modifier`` by the game
  layer's buff refresh, the derived-modifier pattern — derived
  at floor entry/load, never saved on the fighter).
* ``thirst`` — healing potions restore a fraction (75%) of
  their usual amount while on the floor, applied at drink time
  like the relic/patron heal deltas, never saved on the item.

Compensation, rolled with the curse: one extra chest on the
floor (the boss chest's contents rules and dict shape — gear
tier scaled to depth, the chest consumables, arrows — placed
by the aether font's placement rules on a tile nothing else
claimed, opened by stepping onto it) and a modest boost to
the normal-enemy gold drop chance.

The roll uses its own RNG stream (level seed + 31; the chest
draws on + 32), so a seed's layout and spawns are exactly what
they were before this feature — cursed floors change rules and
add a chest, never tiles or spawns. The curse applies only to
its floor: descending re-rolls, so leaving clears it. Saves are
additive (``floor_curse`` key + ``cursed_chest``); older saves
load curse-free. Tuning lives in ``data/cursed_floors.json``
(one ``cursed_floor`` entry), mirroring
``data/aether_font.json``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.leveling import (
    ARMOR_TIERS,
    CHEST_ARROWS,
    CHEST_CONSUMABLES,
    WEAPON_TIERS,
    spear_substitute,
)
from aetherfall.core.map_gen import Grid, Room, is_walkable
from aetherfall.core.merchant import DROP_CHANCE

Point = tuple[int, int]

# The front end rolls the curse on the level-seed + 31 stream
# and draws the chest (tile, then loot) on + 32; the aether
# font's notes reserve +30, and +28/+29 are the sealed vault
# and its guardian.
CURSE_STREAM_OFFSET = 31
CURSE_CHEST_STREAM_OFFSET = 32

# Full-heal sentinel (the elixir's 999): a fraction of it still
# over-heals any real wound, and the relic delta skips it too,
# so thirst leaves it untouched.
FULL_HEAL_SENTINEL = 999


@dataclass(frozen=True)
class CursedFloorSettings:
    """Validated cursed-floor tuning from ``data/cursed_floors.json``."""

    min_level: int = 4
    chance: float = 0.3
    gloom_fov_radius: int = 5
    frailty_defense_penalty: int = 1
    thirst_heal_fraction: float = 0.75
    drop_chance_bonus: float = 0.15


DEFAULT_CURSED_FLOOR_SETTINGS = CursedFloorSettings()


def cursed_floor_settings_from_template(
    template: object,
) -> CursedFloorSettings:
    """Build settings from the ``cursed_floor`` data entry, safely.

    Missing or invalid fields fall back to the defaults field by
    field, so a hand-edited ``data/cursed_floors.json`` can tune
    curses but never crash generation: ``chance`` and
    ``drop_chance_bonus`` are clamped to sane ranges, the thirst
    fraction to (0, 1], and the magnitudes to small positives.
    """
    if not isinstance(template, dict):
        return DEFAULT_CURSED_FLOOR_SETTINGS

    def _int(key: str, fallback: int, minimum: int, maximum: int) -> int:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, int):
            return fallback
        return min(maximum, max(minimum, value))

    def _float(
        key: str, fallback: float, minimum: float, maximum: float
    ) -> float:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return fallback
        return min(maximum, max(minimum, float(value)))

    return CursedFloorSettings(
        min_level=_int(
            "min_level", DEFAULT_CURSED_FLOOR_SETTINGS.min_level, 1, 99
        ),
        chance=_float(
            "chance", DEFAULT_CURSED_FLOOR_SETTINGS.chance, 0.0, 1.0
        ),
        gloom_fov_radius=_int(
            "gloom_fov_radius",
            DEFAULT_CURSED_FLOOR_SETTINGS.gloom_fov_radius,
            1,
            99,
        ),
        frailty_defense_penalty=_int(
            "frailty_defense_penalty",
            DEFAULT_CURSED_FLOOR_SETTINGS.frailty_defense_penalty,
            0,
            5,
        ),
        thirst_heal_fraction=_float(
            "thirst_heal_fraction",
            DEFAULT_CURSED_FLOOR_SETTINGS.thirst_heal_fraction,
            0.05,
            1.0,
        ),
        drop_chance_bonus=_float(
            "drop_chance_bonus",
            DEFAULT_CURSED_FLOOR_SETTINGS.drop_chance_bonus,
            0.0,
            0.65,
        ),
    )


@dataclass(frozen=True)
class FloorCurse:
    """One floor's curse: identity plus its mechanical knobs.

    The magnitudes are copied from the settings when the curse
    is built (at the roll, or on load via :func:`curse_for_key`),
    so the object the game holds is the whole contract: the FOV
    cap (``None`` = no cap), the derived defense delta, the
    potion-heal fraction (1.0 = full), and the boosted
    normal-enemy gold drop chance (``None`` = the base chance).
    """

    key: str
    name: str
    tag: str
    announcement: str
    banner: str
    fov_radius: int | None = None
    defense_delta: int = 0
    potion_heal_fraction: float = 1.0
    gold_drop_chance: float | None = None


def _build_curse(
    key: str, settings: CursedFloorSettings
) -> FloorCurse:
    """The canonical curse for ``key`` under ``settings``."""
    drop_chance = min(1.0, DROP_CHANCE + settings.drop_chance_bonus)
    if key == "gloom":
        return FloorCurse(
            key="gloom",
            name="Gloom",
            tag="CURSED: GLOOM",
            announcement=(
                "This floor is cursed: Gloom — your light shrinks "
                "and sight reaches less far. Its hoards are richer."
            ),
            banner="Cursed floor: Gloom — your light shrinks.",
            fov_radius=settings.gloom_fov_radius,
            gold_drop_chance=drop_chance,
        )
    if key == "frailty":
        delta = -settings.frailty_defense_penalty
        return FloorCurse(
            key="frailty",
            name="Frailty",
            tag="CURSED: FRAILTY",
            announcement=(
                "This floor is cursed: Frailty — your guard is "
                f"weaker here ({delta:+d} defense). "
                "Its hoards are richer."
            ),
            banner=(
                f"Cursed floor: Frailty — your guard is weaker "
                f"({delta:+d} defense)."
            ),
            defense_delta=delta,
            gold_drop_chance=drop_chance,
        )
    # thirst
    percent_less = round((1.0 - settings.thirst_heal_fraction) * 100)
    return FloorCurse(
        key="thirst",
        name="Thirst",
        tag="CURSED: THIRST",
        announcement=(
            "This floor is cursed: Thirst — potions restore "
            f"{percent_less}% less here. Its hoards are richer."
        ),
        banner="Cursed floor: Thirst — potions restore less.",
        potion_heal_fraction=settings.thirst_heal_fraction,
        gold_drop_chance=drop_chance,
    )


CURSE_KEYS = tuple(sorted(("gloom", "frailty", "thirst")))


def curse_for_key(
    key: object,
    settings: CursedFloorSettings = DEFAULT_CURSED_FLOOR_SETTINGS,
) -> FloorCurse | None:
    """Look up a curse by saved key; unknown/None means no curse."""
    if isinstance(key, str) and key in CURSE_KEYS:
        return _build_curse(key, settings)
    return None


def roll_floor_curse(
    level_seed: int,
    level: int,
    settings: CursedFloorSettings = DEFAULT_CURSED_FLOOR_SETTINGS,
) -> FloorCurse | None:
    """Deterministic curse roll for one floor.

    No curse below ``min_level`` or on boss floors (every 5th
    level — a curse never stacks with a boss fight); otherwise
    ``chance`` of floors draw one of the three curses uniformly
    from the level-seed + 31 stream, so the same seed and level
    always roll the same curse (or the same absence).
    """
    if level < settings.min_level or level % 5 == 0:
        return None
    rng = random.Random(level_seed + CURSE_STREAM_OFFSET)
    if rng.random() >= settings.chance:
        return None
    return _build_curse(rng.choice(CURSE_KEYS), settings)


def forced_floor_curse(
    level_seed: int,
    level: int,
    settings: CursedFloorSettings = DEFAULT_CURSED_FLOOR_SETTINGS,
) -> FloorCurse | None:
    """The curse a floor *must* carry (the weekly Cursed Depths).

    Same eligibility as :func:`roll_floor_curse` — never below
    ``min_level``, never on a boss floor — but the chance draw
    always succeeds. The kind comes from the same +31 stream,
    consuming the chance draw first, so on a floor where the
    natural roll would have fired, the forced curse is the very
    curse that roll would have picked.
    """
    if level < settings.min_level or level % 5 == 0:
        return None
    rng = random.Random(level_seed + CURSE_STREAM_OFFSET)
    rng.random()  # the chance draw, consumed so the kind matches
    return _build_curse(rng.choice(CURSE_KEYS), settings)


def cursed_potion_heal(heal: int, curse: FloorCurse | None) -> int:
    """A potion's heal amount under ``curse`` (thirst only).

    Full-strength (the value unchanged) with no curse or a
    fraction of 1.0; otherwise the fraction of the heal,
    truncated like the game's other heal math and floored at 1
    so a potion always does something. The full-heal sentinel
    (999) is left untouched, like the relic heal delta leaves
    it: a fraction of it would still overheal any real wound,
    and the sentinel's meaning is "all of it".
    """
    if curse is None or curse.potion_heal_fraction >= 1.0:
        return heal
    if heal >= FULL_HEAL_SENTINEL:
        return heal
    return max(1, int(heal * curse.potion_heal_fraction))


def place_curse_chest(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    occupied: set[Point] | frozenset[Point] = frozenset(),
) -> Point | None:
    """Place a cursed floor's extra chest deterministically.

    The aether font's placement rules: a walkable tile in a
    room beyond the spawn room that nothing else claimed
    (``occupied``), drawn from the chest stream (level seed
    + 32). Returns None when no candidate tile exists — a
    cursed floor can, in principle, have no room for its chest,
    and the curse itself is unaffected.
    """
    if len(rooms) < 2:
        return None
    candidates = sorted(
        {
            (x, y)
            for room in rooms[1:]
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    if not candidates:
        return None
    return random.Random(seed).choice(candidates)


def roll_curse_chest_loot(*, seed: int, level: int) -> dict:
    """Deterministic cursed-chest contents for one floor.

    The boss chest's rules (core/leveling.py's
    ``choose_chest_loot``) on the chest stream: one gear piece
    whose tier scales with depth — the floor's boss-number
    equivalent, so a depth-4 chest pays like the first boss's —
    plus the chest consumables and arrows. Rolled once at
    generation and stored in the save with the chest, so a
    reload never re-rolls it.
    """
    rng = random.Random(seed)
    boss_number = max(1, level // 5)
    base_tier = min(len(WEAPON_TIERS) - 1, boss_number)
    tier_index = min(
        len(WEAPON_TIERS) - 1, base_tier + (1 if rng.random() < 0.5 else 0)
    )
    gear_key = rng.choice((WEAPON_TIERS, ARMOR_TIERS))[tier_index]
    gear_key = spear_substitute(gear_key, tier_index, rng)
    return {
        "gear_key": gear_key,
        "consumables": list(CHEST_CONSUMABLES),
        "arrows": CHEST_ARROWS,
    }
