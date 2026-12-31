"""Depth events: occasional deterministic floor modifiers.

From level 2 on, some floors roll one modifier (never on boss
floors, so an event never stacks with a boss fight):

* ``darkness`` — the hero's field of view shrinks (radius 8 -> 5).
  Explored memory still works; only sight is shorter.
* ``rich_veins`` — two bonus non-healing items (arrows/bombs/
  scrolls) join the floor's loot. Non-healing on purpose, like
  the vault chamber, so the difficulty-tuned healing economy is
  untouched. (There is no gold on main yet; when a gold economy
  merges, this is the hook for bonus gold.)
* ``haunted`` — elites are likelier (chance x2.5, capped) and may
  appear from level 2 instead of 3. The boss is still never elite.
* ``quiet`` — about a third of the normally spawned enemies are
  absent. A breather floor; the boss (never on an event floor)
  is unaffected by construction.
* ``blood_moon`` — from level 3, both edges sharp: foes gain a
  bonus phase every other hero turn (the inverse of haste's
  halving, driven through the same ``_enemy_phase`` funnel), and
  the loot is richer — normal enemies pay gold at the cursed
  floors' boosted chance and may drop a health potion or an
  arrow bundle. Telegraph fairness is structural: a telegraph
  raised during a hero turn (an archer's aim, a boss's wound-up
  slam/charge, the Herald's marks) is *held* through the bonus
  phase, never resolved in it, so the hero always gets a full
  turn between a telegraph and its landing.

Precedence: the Blood Moon is the one event that yields to a
floor curse (core/cursed_floors.py). Its faster cadence must
never compound with a second floor-wide modifier, so when both
roll, the curse wins and the moon does not rise — no
announcement, no HUD tag, no cadence, no richer drops. The
suppression happens in the game layer right after the curse
roll; the moon's knobs are generation-inert (no elite, removal,
or bonus-item hooks), so standing it down changes no spawns.
Other events coexist with curses by design (their knobs combine
by min/sum).

The roll uses its own floor-seeded RNG stream (level seed + 12;
enemies +1, items +2, traps +3, elites +4, doors +5, shrines
+6/+7, pillars +8, vault +9, decor +10, merchant +11 on its
branch), so the same seed + level always rolls the same event,
and floors without an event generate exactly as before. The
event is announced in the descend log and tagged in the HUD
effects line; it is saved additively as ``floor_event`` (older
saves load with no event).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace

from aetherfall.core.elites import EliteSettings
from aetherfall.core.merchant import DROP_CHANCE

EVENT_CHANCE = 0.35
EVENT_MIN_LEVEL = 2
DARKNESS_FOV_RADIUS = 5
HAUNTED_ELITE_MULTIPLIER = 2.5
HAUNTED_ELITE_CHANCE_CAP = 0.35
RICH_VEINS_BONUS_ITEMS = 2
QUIET_REMOVED_FRACTION = 1 / 3
BLOOD_MOON_MIN_LEVEL = 3
# The moon's richer hoards match the cursed floors' boost: the
# same +0.15 over the base gold drop chance.
BLOOD_MOON_GOLD_BONUS = 0.15
# A slain normal enemy's chance to also drop a supply (a health
# potion or an arrow bundle, even odds) under the Blood Moon.
# Elites and bosses keep their own guaranteed drops instead.
BLOOD_MOON_BONUS_DROP_CHANCE = 0.2


@dataclass(frozen=True)
class FloorEvent:
    """One floor modifier: identity plus its mechanical knobs."""

    key: str
    name: str
    tag: str
    announcement: str
    fov_radius: int | None = None
    elite_chance_multiplier: float = 1.0
    elite_min_level: int | None = None
    bonus_items: int = 0
    removed_enemy_fraction: float = 0.0
    # First level this event may roll on (the Blood Moon waits
    # until level 3; the rest share EVENT_MIN_LEVEL).
    min_level: int = EVENT_MIN_LEVEL
    # Blood Moon only: foes gain a bonus phase every other hero
    # turn (see the module docstring for the telegraph hold).
    extra_foe_phase: bool = False
    # Blood Moon only: normal enemies pay gold at this chance
    # (``None`` = the base chance), like a cursed floor's boost.
    gold_drop_chance: float | None = None
    # Blood Moon only: a slain normal enemy's chance to also
    # drop a supply (see roll_bonus_drop); 0 = no such drops.
    bonus_drop_chance: float = 0.0


EVENTS: dict[str, FloorEvent] = {
    event.key: event
    for event in (
        FloorEvent(
            key="darkness",
            name="Darkness",
            tag="DARKNESS",
            announcement=(
                "Darkness pools here — your sight reaches less far."
            ),
            fov_radius=DARKNESS_FOV_RADIUS,
        ),
        FloorEvent(
            key="rich_veins",
            name="Rich Veins",
            tag="RICH VEINS",
            announcement=(
                "Rich veins glint in the walls — extra loot lies "
                "on this floor."
            ),
            bonus_items=RICH_VEINS_BONUS_ITEMS,
        ),
        FloorEvent(
            key="haunted",
            name="Haunted",
            tag="HAUNTED",
            announcement=(
                "A haunted hush — star-marked elites stalk this floor."
            ),
            elite_chance_multiplier=HAUNTED_ELITE_MULTIPLIER,
            elite_min_level=2,
        ),
        FloorEvent(
            key="quiet",
            name="Quiet",
            tag="QUIET",
            announcement=(
                "An unnatural quiet — fewer foes stir on this floor."
            ),
            removed_enemy_fraction=QUIET_REMOVED_FRACTION,
        ),
        FloorEvent(
            key="blood_moon",
            name="Blood Moon",
            tag="BLOOD MOON",
            announcement=(
                "A blood moon rises — your foes move faster, "
                "and their pockets are richer."
            ),
            min_level=BLOOD_MOON_MIN_LEVEL,
            extra_foe_phase=True,
            gold_drop_chance=min(
                1.0, DROP_CHANCE + BLOOD_MOON_GOLD_BONUS
            ),
            bonus_drop_chance=BLOOD_MOON_BONUS_DROP_CHANCE,
        ),
    )
}

EVENT_KEYS = tuple(sorted(EVENTS))


def event_for_key(key: object) -> FloorEvent | None:
    """Look up an event by saved key; unknown/None means no event."""
    if isinstance(key, str):
        return EVENTS.get(key)
    return None


def roll_floor_event(level_seed: int, level: int) -> FloorEvent | None:
    """Deterministic event roll for one floor.

    No event on level 1 (the gentle start) or boss floors (every
    5th level); otherwise ``EVENT_CHANCE`` of floors get one of
    the modifiers, chosen uniformly among those whose
    ``min_level`` the floor has reached (the Blood Moon joins
    from level 3; at level 2 the candidate list is exactly the
    original four, so level-2 rolls are unchanged).
    """
    if level < EVENT_MIN_LEVEL or level % 5 == 0:
        return None
    rng = random.Random(level_seed + 12)
    if rng.random() >= EVENT_CHANCE:
        return None
    keys = tuple(
        key for key in EVENT_KEYS if level >= EVENTS[key].min_level
    )
    return EVENTS[rng.choice(keys)]


def event_yields_to_curse(event: FloorEvent | None, *, cursed: bool) -> bool:
    """True when ``event`` must stand down because a curse rolled.

    Only the Blood Moon yields: its faster foe cadence is the one
    event effect that must never compound with a second
    floor-wide modifier, so when both roll, the curse wins and
    the moon does not rise (see the module docstring). Every
    other event returns False — they already coexist with curses
    by design.
    """
    return (
        cursed and event is not None and event.key == "blood_moon"
    )


def roll_bonus_drop(*, seed: int, chance: float) -> str | None:
    """The Blood Moon's bonus supply drop for one slain enemy.

    Pure and deterministic in ``seed`` (the game derives it like
    the gold seed — level seed, tile, kill count — salted apart
    so the two rolls never correlate). On success the drop is a
    health potion or an arrow bundle, even odds. Elites and
    bosses keep their own guaranteed drops and never roll here;
    the game layer enforces that.
    """
    if chance <= 0:
        return None
    rng = random.Random(seed)
    if rng.random() >= chance:
        return None
    return "health_potion" if rng.random() < 0.5 else "arrows"


def elite_settings_for_event(
    settings: EliteSettings, event: FloorEvent | None
) -> EliteSettings:
    """Elite settings adjusted by the floor event (haunted only)."""
    if event is None or event.elite_chance_multiplier == 1.0:
        return settings
    return replace(
        settings,
        chance=min(
            HAUNTED_ELITE_CHANCE_CAP,
            settings.chance * event.elite_chance_multiplier,
        ),
        min_level=(
            settings.min_level
            if event.elite_min_level is None
            else min(settings.min_level, event.elite_min_level)
        ),
    )


def quiet_removal_count(enemy_count: int, event: FloorEvent | None) -> int:
    """How many normally spawned enemies a quiet floor omits."""
    if event is None or event.removed_enemy_fraction <= 0:
        return 0
    return int(enemy_count * event.removed_enemy_fraction)
