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

EVENT_CHANCE = 0.35
EVENT_MIN_LEVEL = 2
DARKNESS_FOV_RADIUS = 5
HAUNTED_ELITE_MULTIPLIER = 2.5
HAUNTED_ELITE_CHANCE_CAP = 0.35
RICH_VEINS_BONUS_ITEMS = 2
QUIET_REMOVED_FRACTION = 1 / 3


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
    the four modifiers, uniformly.
    """
    if level < EVENT_MIN_LEVEL or level % 5 == 0:
        return None
    rng = random.Random(level_seed + 12)
    if rng.random() >= EVENT_CHANCE:
        return None
    return EVENTS[rng.choice(EVENT_KEYS)]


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
