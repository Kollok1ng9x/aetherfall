"""Weekly challenge modifiers: one rotating twist per ISO week.

The weekly challenge is the daily run's sibling at week scale.
Where the daily shares a seed (``core/seeds.daily_seed``) and a
modifier (``core/daily_challenges.py``) per calendar date, the
weekly shares a seed (``core/seeds.weekly_seed``) and a modifier
for a whole ISO week, so everyone playing this week's challenge
faces the same extra rule on the same dungeon all week long:

* **Blood Moon Rising** — a blood moon (``core/depth_events.py``)
  rises on every floor it may legally rise on.
* **Cursed Depths** — every eligible floor carries a curse
  (``core/cursed_floors.py``), with its richer hoards.
* **Eternal Night** — darkness (``core/depth_events.py``) pools
  on every floor it may legally fall on; sight reaches less far.
* **Golden Fever** — foes drop gold at twice the usual chance,
  through the same drop-chance funnel curses and the moon use.
* **Bitter Cup** — potions heal half, applied at drink time like
  the Thirst curse and ascension's Bitter Draughts fractions.
* **Swarm** — every spawn room holds one extra enemy, through
  the same spawn-count hook the daily's Swarm uses.
* **Glass Cannon** — the hero starts with +2 attack and
  -1 defense (never below 0), applied to the starting hero
  like the daily Fragile's max-HP cut.
* **Hoarder's Dream** — treasure-chest contents double: a boss
  or cursed chest's consumables and arrows are doubled at roll
  time (the gear piece stays singular; chests hold no gold —
  gold is Golden Fever's lever).
* **Swift Descent** — every enemy floor generation spawns
  (room spawns, the boss, the vault guardian) carries +1 speed.
* **Second Wind** — descending the stairs restores the hero
  to full HP, in place of the usual descend heal.

Every modifier reuses an existing system; none adds a mechanic.
The modifier is a pure function of the week's Monday, so
consecutive weeks always differ and any past week's modifier
can be recomputed from its week alone. The rotation is an
epoch contract, not a bare modulo: through 2026-W53 the index
was ``monday.toordinal() // 7 % 6`` over the original six
modifiers, and every week up to that Monday keeps the modifier
that formula gave it, recomputed by that very formula. From
2027-W01 (Monday 2027-01-04) the rotation covers all ten: the
expanded cycle starts at the first new modifier (Glass
Cannon, so the expansion debuts a new rule and never repeats
the previous week's Golden Fever) and advances one step a
week, covering the whole set every ten weeks. Only weeks not
yet played when the expansion landed change schedule — under
the old cycle they would have repeated the original six
forever and the new four would never have appeared. Recorded
runs are doubly safe: each weekly record stores its modifier
key, so no recorded week is ever reinterpreted. The modifier
is also stored additively in the run save, so a loaded weekly
keeps its modifier even if the rotation is ever retuned, and
older saves (weekly or not) load with no modifier, exactly as
played.

Modifiers never touch the seed streams: layout and traps for a
seed are unchanged. Swarm adds spawns, the forced event/curse
weeks stand their floors' usual rolls aside, and Golden Fever
rolls the same gold dice more often — those weeks' floors differ
from the plain entered-seed floor by design, which is the point
of a challenge week — while Bitter Cup floors are identical to
the plain seed's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from aetherfall.core.cursed_floors import FULL_HEAL_SENTINEL

# Golden Fever: the doubled gold drop chance never exceeds
# certainty, however the base chance was boosted first.
GOLD_CHANCE_CAP = 1.0

# Glass Cannon: the hero's defense never drops below this,
# however deep a future defense delta might cut.
MIN_HERO_DEFENSE = 0

# Rotation expansion: Mondays before EXPANSION_MONDAY keep the
# original six-modifier rotation (index modulo
# LEGACY_ROTATION_SIZE over the tuple's first six entries);
# from EXPANSION_MONDAY the rotation covers all ten, starting
# at EXPANSION_START_INDEX. See the module docstring.
LEGACY_ROTATION_SIZE = 6
EXPANSION_MONDAY = date(2027, 1, 4)  # Monday of 2027-W01
EXPANSION_START_INDEX = 6

_WEEK_KEY_PATTERN = re.compile(r"([0-9]{4})-W([0-9]{2})")


@dataclass(frozen=True)
class WeeklyModifier:
    """One weekly challenge rule, named in menu/HUD/log text."""

    key: str
    label: str
    description: str
    # A blood moon rises on every eligible floor (Blood Moon Rising).
    blood_moon_every_floor: bool = False
    # Darkness falls on every eligible floor (Eternal Night).
    darkness_every_floor: bool = False
    # Every eligible floor is cursed (Cursed Depths).
    curse_every_floor: bool = False
    # Gold drop chance multiplier (Golden Fever).
    gold_chance_multiplier: float = 1.0
    # Potion heal fraction at drink time (Bitter Cup).
    potion_heal_fraction: float = 1.0
    # Extra enemies per spawn room (Swarm).
    extra_enemies_per_room: int = 0
    # Hero attack bonus applied to the starting hero (Glass Cannon).
    hero_attack_bonus: int = 0
    # Hero defense delta applied to the starting hero, floored
    # at MIN_HERO_DEFENSE (Glass Cannon).
    hero_defense_delta: int = 0
    # Treasure-chest consumables and arrows double (Hoarder's Dream).
    chest_loot_doubled: bool = False
    # Speed bonus for floor-generation enemy spawns (Swift Descent).
    enemy_speed_bonus: int = 0
    # Descending restores the hero to full HP (Second Wind).
    full_heal_on_descend: bool = False

    @property
    def hud_tag(self) -> str:
        """Short HUD effects tag, e.g. ``BITTER CUP``."""
        return self.label.upper()

    def describe(self) -> str:
        """One-line menu/log wording: ``Bitter Cup — potions heal half``."""
        return f"{self.label} — {self.description}"

    def forced_event_key(self) -> str | None:
        """Depth-event key this modifier forces per floor, if any."""
        if self.blood_moon_every_floor:
            return "blood_moon"
        if self.darkness_every_floor:
            return "darkness"
        return None


# Rotation order is part of the weekly contract. The first six
# entries are the original rotation in its original order:
# legacy weeks index them with ``monday.toordinal() // 7 % 6``,
# so their positions can never move. The four appended entries
# joined with the 2027 expansion (see EXPANSION_MONDAY); never
# reorder or remove an entry — weekly records validate their
# stored modifier against these keys.
WEEKLY_MODIFIERS: tuple[WeeklyModifier, ...] = (
    WeeklyModifier(
        key="blood_moon",
        label="Blood Moon Rising",
        description="a blood moon rises on every floor",
        blood_moon_every_floor=True,
    ),
    WeeklyModifier(
        key="cursed_depths",
        label="Cursed Depths",
        description="every floor is cursed",
        curse_every_floor=True,
    ),
    WeeklyModifier(
        key="eternal_night",
        label="Eternal Night",
        description="darkness every floor — sight reaches less far",
        darkness_every_floor=True,
    ),
    WeeklyModifier(
        key="golden_fever",
        label="Golden Fever",
        description="foes drop gold twice as often",
        gold_chance_multiplier=2.0,
    ),
    WeeklyModifier(
        key="bitter_cup",
        label="Bitter Cup",
        description="potions heal half",
        potion_heal_fraction=0.5,
    ),
    WeeklyModifier(
        key="swarm",
        label="Swarm",
        description="one extra enemy per room",
        extra_enemies_per_room=1,
    ),
    WeeklyModifier(
        key="glass_cannon",
        label="Glass Cannon",
        description="hero damage +2, hero defense -1",
        hero_attack_bonus=2,
        hero_defense_delta=-1,
    ),
    WeeklyModifier(
        key="hoarders_dream",
        label="Hoarder's Dream",
        description="chest loot is doubled",
        chest_loot_doubled=True,
    ),
    WeeklyModifier(
        key="swift_descent",
        label="Swift Descent",
        description="foes gain +1 speed",
        enemy_speed_bonus=1,
    ),
    WeeklyModifier(
        key="second_wind",
        label="Second Wind",
        description="descending restores full HP",
        full_heal_on_descend=True,
    ),
)

WEEKLY_MODIFIER_KEYS: tuple[str, ...] = tuple(
    modifier.key for modifier in WEEKLY_MODIFIERS
)


def monday_of(on: date) -> date:
    """The Monday of the ISO week containing ``on``."""
    return on - timedelta(days=on.weekday())


def week_key(on: date) -> str:
    """The ISO week key for a date: ``YYYY-Www`` (e.g. ``2026-W53``).

    Keys sort chronologically as plain strings (zero-padded week,
    ISO week-numbering year), so records can keep the latest week
    with a plain ``max`` like the daily's ISO dates.
    """
    iso_year, iso_week, _weekday = on.isocalendar()
    return f"{iso_year:04d}-W{iso_week:02d}"


def week_from_key(key: object) -> tuple[int, int] | None:
    """Parse a week key to ``(iso_year, iso_week)``, or ``None``.

    Anything that is not a real ISO week in ``YYYY-Www`` shape
    yields ``None``, so callers never invent a weekly week.
    """
    if not isinstance(key, str):
        return None
    match = _WEEK_KEY_PATTERN.fullmatch(key)
    if match is None:
        return None
    year, week = int(match.group(1)), int(match.group(2))
    try:
        date.fromisocalendar(year, week, 1)
    except ValueError:
        return None
    return year, week


def modifier_for_week(on: date) -> WeeklyModifier:
    """The challenge modifier for the ISO week containing ``on``.

    Pure function of the week's Monday, in two epochs (see the
    module docstring): Mondays before ``EXPANSION_MONDAY`` use
    the original rotation, ``monday.toordinal() // 7`` modulo
    the legacy size over the tuple's first six entries, so every
    past week recomputes to the modifier it was played under.
    From ``EXPANSION_MONDAY`` the cycle covers all ten entries,
    starting at ``EXPANSION_START_INDEX`` and advancing one
    step per week. Consecutive weeks always differ, within each
    epoch and across the boundary (2026-W53 is Golden Fever,
    2027-W01 is Glass Cannon).
    """
    monday = monday_of(on)
    weeks = monday.toordinal() // 7
    if monday < EXPANSION_MONDAY:
        return WEEKLY_MODIFIERS[weeks % LEGACY_ROTATION_SIZE]
    offset = weeks - EXPANSION_MONDAY.toordinal() // 7
    index = (EXPANSION_START_INDEX + offset) % len(WEEKLY_MODIFIERS)
    return WEEKLY_MODIFIERS[index]


def weekly_modifier_for_key(key: object) -> WeeklyModifier | None:
    """Look a modifier up by key; unknown/None yields ``None``."""
    for modifier in WEEKLY_MODIFIERS:
        if modifier.key == key:
            return modifier
    return None


def week_from_weekly_seed(seed: object) -> date | None:
    """Recover a weekly seed's week (its Monday), or ``None``.

    A weekly seed is ``YYYYWW`` (ISO year and week); anything
    that is not a real ISO week in that shape (a random or
    hand-entered seed) yields ``None``, so callers never invent
    a weekly week.
    """
    if not isinstance(seed, int) or isinstance(seed, bool):
        return None
    year, week = divmod(seed, 100)
    try:
        return date.fromisocalendar(year, week, 1)
    except ValueError:
        return None


def weekly_potion_heal(heal: int, modifier: WeeklyModifier | None) -> int:
    """A potion's heal amount under ``modifier`` (Bitter Cup only).

    Full strength (the value unchanged) with no modifier or a
    fraction of 1.0; otherwise the fraction of the heal,
    truncated like the game's other heal math and floored at 1
    so a potion always does something. The full-heal sentinel
    is left untouched, exactly as the Thirst curse and ascension
    fractions leave it. Derived at drink time, so it never
    touches the saved item, and it stacks with those fractions.
    """
    if modifier is None or modifier.potion_heal_fraction >= 1.0:
        return heal
    if heal >= FULL_HEAL_SENTINEL:
        return heal
    return max(1, int(heal * modifier.potion_heal_fraction))


def golden_drop_chance(base: float, modifier: WeeklyModifier | None) -> float:
    """Gold drop chance under ``modifier`` (Golden Fever only).

    The base chance — already boosted by a curse or the moon
    when the floor carries one — is multiplied and capped at
    certainty; with no modifier (or a multiplier of 1.0) the
    base passes through unchanged.
    """
    if modifier is None or modifier.gold_chance_multiplier == 1.0:
        return base
    return min(GOLD_CHANCE_CAP, base * modifier.gold_chance_multiplier)


def weekly_hero_attack(attack: int, modifier: WeeklyModifier | None) -> int:
    """A starting hero's attack under ``modifier`` (Glass Cannon).

    Applied once, where the starting hero is built (the daily
    Fragile's ``modifier_max_hp`` point), so the bonus is baked
    into the hero's stats and saved with them — a loaded Glass
    Cannon run keeps exactly the attack it started with, and no
    other week's hero is touched.
    """
    if modifier is None or modifier.hero_attack_bonus == 0:
        return attack
    return attack + modifier.hero_attack_bonus


def weekly_hero_defense(
    defense: int, modifier: WeeklyModifier | None
) -> int:
    """A starting hero's defense under ``modifier`` (Glass Cannon).

    Same application point as :func:`weekly_hero_attack`. The
    result is floored at ``MIN_HERO_DEFENSE`` (0): the softest
    classes start at defense 1, so Glass Cannon takes them to
    exactly 0, never negative.
    """
    if modifier is None or modifier.hero_defense_delta == 0:
        return defense
    return max(MIN_HERO_DEFENSE, defense + modifier.hero_defense_delta)


def weekly_enemy_speed(speed: int, modifier: WeeklyModifier | None) -> int:
    """A spawned enemy's speed under ``modifier`` (Swift Descent).

    Applied at the floor-generation spawn funnels — room spawns,
    the boss, and the vault guardian — so every foe a floor
    starts with carries the bonus in its saved stats. Mid-floor
    spawns (boss summons, mimic reveals) are not generation
    spawns and keep their template speed; a split foe inherits
    its (already boosted) parent's speed.
    """
    if modifier is None or modifier.enemy_speed_bonus == 0:
        return speed
    return speed + modifier.enemy_speed_bonus


def hoarders_chest_loot(loot: dict, modifier: WeeklyModifier | None) -> dict:
    """Treasure-chest contents under ``modifier`` (Hoarder's Dream).

    The consumables list and the arrow count double; the gear
    piece stays singular (a chest holds one prize piece), and
    chests carry no gold, so nothing else can double. Applied
    where the boss and cursed chests roll their contents, so
    the doubled contents are what gets saved with the chest.
    With no modifier (or a non-hoarder one) the loot passes
    through unchanged — the very same dict, so other weeks'
    chests are byte-identical to before.
    """
    if modifier is None or not modifier.chest_loot_doubled:
        return loot
    doubled = dict(loot)
    doubled["consumables"] = list(loot["consumables"]) * 2
    doubled["arrows"] = loot["arrows"] * 2
    return doubled
