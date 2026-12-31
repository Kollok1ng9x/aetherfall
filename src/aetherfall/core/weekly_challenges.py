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

Every modifier reuses an existing system; none adds a mechanic.
The modifier is a pure function of the week's Monday
(``monday.toordinal() // 7`` modulo the rotation length), so
consecutive weeks always differ, the rotation covers the whole
set every six weeks, and any past week's modifier can be
recomputed from its week alone. It is also stored additively in
the run save, so a loaded weekly keeps its modifier even if the
rotation is ever retuned, and older saves (weekly or not) load
with no modifier, exactly as played.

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


# Rotation order is part of the weekly contract: the index is
# ``monday.toordinal() // 7 % len(WEEKLY_MODIFIERS)``, so
# reordering this tuple would change every past/future week's
# modifier.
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

    Pure rotation over the week's Monday: consecutive weeks
    always differ, and every block of six consecutive weeks
    covers the whole set exactly once.
    """
    index = monday_of(on).toordinal() // 7 % len(WEEKLY_MODIFIERS)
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
