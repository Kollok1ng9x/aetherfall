"""Daily challenge modifiers: one rotating twist per calendar date.

The daily run already shares a seed (``core/seeds.daily_seed``);
this adds a shared *modifier* for that date, so everyone playing
today's daily faces the same extra rule on top of the same dungeon:

* **Fragile** — the hero's max HP is halved (rounded up).
* **Dry Run** — healing potions cannot be drunk (regeneration
  potions and shrines still work; the potion stays in the pack).
* **Elite Surge** — elite chance is doubled (capped), stacking
  with a haunted floor's own boost.
* **Swarm** — every spawn room holds one extra enemy.

The modifier is a pure function of the date (``date.toordinal()``
modulo the rotation length), so consecutive days always differ and
any past daily's modifier can be recomputed from its date alone.
It is also stored additively in the run save, so a loaded daily
keeps its modifier even if the rotation is ever retuned, and older
saves (daily or not) load with no modifier, exactly as played.

Modifiers never touch the seed streams: layout and traps
for a seed are unchanged (Swarm item tiles may shift around
the extra spawns; item kinds do not). Swarm adds spawns and Elite Surge
re-rolls which spawns are elite, so those two days' floors differ
from the plain entered-seed floor by design — that is the point
of a challenge day — while Fragile and Dry Run floors are
identical to the plain seed's.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import date

from aetherfall.core.elites import EliteSettings

# Elite Surge cap: doubled chance never exceeds a coin flip, even
# stacked on a haunted floor.
ELITE_SURGE_CHANCE_CAP = 0.5


@dataclass(frozen=True)
class DailyModifier:
    """One daily challenge rule, named in menu/HUD/log text."""

    key: str
    label: str
    description: str
    # Hero max HP multiplier at run start (Fragile).
    max_hp_fraction: float = 1.0
    # Healing potions (the Q action) are blocked (Dry Run).
    potions_blocked: bool = False
    # Elite chance multiplier (Elite Surge).
    elite_chance_multiplier: float = 1.0
    # Extra enemies per spawn room (Swarm).
    extra_enemies_per_room: int = 0

    @property
    def hud_tag(self) -> str:
        """Short HUD effects tag, e.g. ``DRY RUN``."""
        return self.label.upper()

    def describe(self) -> str:
        """One-line menu/log wording: ``Dry Run — no healing potions``."""
        return f"{self.label} — {self.description}"


# Rotation order is part of the daily contract: index is
# ``date.toordinal() % len(DAILY_MODIFIERS)``, so reordering this
# tuple would change every past/future day's modifier.
DAILY_MODIFIERS: tuple[DailyModifier, ...] = (
    DailyModifier(
        key="fragile",
        label="Fragile",
        description="half max HP",
        max_hp_fraction=0.5,
    ),
    DailyModifier(
        key="dry_run",
        label="Dry Run",
        description="no healing potions",
        potions_blocked=True,
    ),
    DailyModifier(
        key="elite_surge",
        label="Elite Surge",
        description="double elite chance",
        elite_chance_multiplier=2.0,
    ),
    DailyModifier(
        key="swarm",
        label="Swarm",
        description="one extra enemy per room",
        extra_enemies_per_room=1,
    ),
)

DAILY_MODIFIER_KEYS: tuple[str, ...] = tuple(
    modifier.key for modifier in DAILY_MODIFIERS
)


def modifier_for_date(on: date) -> DailyModifier:
    """The challenge modifier for a calendar date (pure rotation)."""
    return DAILY_MODIFIERS[on.toordinal() % len(DAILY_MODIFIERS)]


def modifier_for_key(key: object) -> DailyModifier | None:
    """Look a modifier up by key; unknown/None yields ``None``."""
    for modifier in DAILY_MODIFIERS:
        if modifier.key == key:
            return modifier
    return None


def date_from_daily_seed(seed: object) -> date | None:
    """Recover the date a daily seed encodes, or ``None``.

    A daily seed is ``YYYYMMDD``; anything that is not a real
    calendar date in that shape (a random or hand-entered seed)
    yields ``None``, so callers never invent a daily date.
    """
    if not isinstance(seed, int) or isinstance(seed, bool):
        return None
    year, remainder = divmod(seed, 10000)
    month, day = divmod(remainder, 100)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def modifier_max_hp(base_max_hp: int, modifier: DailyModifier | None) -> int:
    """Hero max HP under a modifier (never below 1)."""
    if modifier is None or modifier.max_hp_fraction >= 1.0:
        return base_max_hp
    return max(1, math.ceil(base_max_hp * modifier.max_hp_fraction))


def elite_settings_for_modifier(
    settings: EliteSettings, modifier: DailyModifier | None
) -> EliteSettings:
    """Elite settings adjusted by the daily modifier (surge only)."""
    if modifier is None or modifier.elite_chance_multiplier == 1.0:
        return settings
    return replace(
        settings,
        chance=min(
            ELITE_SURGE_CHANCE_CAP,
            settings.chance * modifier.elite_chance_multiplier,
        ),
    )
