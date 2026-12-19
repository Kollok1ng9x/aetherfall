"""Elite enemy variants: rarer, tougher, guaranteed potion drop.

Modifiers live in ``data/elites.json`` (one ``elite`` entry) so the
numbers are data, not code::

    {"elite": {"name_prefix": "Elite", "min_level": 3, "chance": 0.12,
               "hp_multiplier": 2.0, "attack_bonus": 2,
               "ranged_attack_bonus": 2, "drop_item": "health_potion",
               "marker": "star"}}

Rules:

* From ``min_level`` (3) on, each normally spawned enemy independently
  rolls ``chance`` (12%) to spawn elite. The roll uses its own
  floor-seeded RNG stream in the front end, so elite rolls never change
  a seed's layout, enemy types, positions, items, or traps — only which
  already-spawned enemies are elite. The same seed + difficulty +
  level therefore always produces the same elites.
* An elite's HP (current and max, scaled after difficulty bonuses) is
  multiplied and rounded up; melee and ranged attack each gain the
  configured bonus. Defense, speed, tier, and status-on-hit are
  unchanged, so an elite is recognizably its base enemy, just harder.
* The name gains the prefix (``Elite Goblin Skirmisher``) everywhere
  names are shown (log, targeting, HUD), and both renderers draw a
  star marker + ring, so elites never rely on color alone.
* The boss is never elite: boss spawns skip the roll entirely.
* Defeating an elite guarantees a ``drop_item`` (health potion) on its
  tile, exactly once, however it died (melee, bow, or poison). The
  front end drops it when the kill is recorded; ``elite_drop_claimed``
  on the fighter (saved) makes double-drops impossible.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter


@dataclass(frozen=True)
class EliteSettings:
    """Validated elite modifiers from ``data/elites.json``."""

    name_prefix: str = "Elite"
    min_level: int = 3
    chance: float = 0.12
    hp_multiplier: float = 2.0
    attack_bonus: int = 2
    ranged_attack_bonus: int = 2
    drop_item: str = "health_potion"
    marker: str = "star"


DEFAULT_ELITE_SETTINGS = EliteSettings()


def elite_settings_from_template(template: object) -> EliteSettings:
    """Build settings from the ``elite`` data entry, safely.

    Missing or invalid fields fall back to the defaults field by field,
    so a hand-edited ``data/elites.json`` can tune elites but never
    crash spawning. ``chance`` is clamped to [0, 1] and the HP
    multiplier to at least 1 (an elite is never weaker than its base).
    """
    if not isinstance(template, dict):
        return DEFAULT_ELITE_SETTINGS

    def _text(key: str, fallback: str) -> str:
        value = template.get(key, fallback)
        return value if isinstance(value, str) and value else fallback

    def _int(key: str, fallback: int, minimum: int) -> int:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, int):
            return fallback
        return max(minimum, value)

    def _float(key: str, fallback: float) -> float:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return fallback
        return float(value)

    return EliteSettings(
        name_prefix=_text("name_prefix", DEFAULT_ELITE_SETTINGS.name_prefix),
        min_level=_int("min_level", DEFAULT_ELITE_SETTINGS.min_level, 1),
        chance=min(1.0, max(0.0, _float("chance", DEFAULT_ELITE_SETTINGS.chance))),
        hp_multiplier=max(
            1.0, _float("hp_multiplier", DEFAULT_ELITE_SETTINGS.hp_multiplier)
        ),
        attack_bonus=_int(
            "attack_bonus", DEFAULT_ELITE_SETTINGS.attack_bonus, 0
        ),
        ranged_attack_bonus=_int(
            "ranged_attack_bonus",
            DEFAULT_ELITE_SETTINGS.ranged_attack_bonus,
            0,
        ),
        drop_item=_text("drop_item", DEFAULT_ELITE_SETTINGS.drop_item),
        marker=_text("marker", DEFAULT_ELITE_SETTINGS.marker),
    )


def should_spawn_elite(
    rng: random.Random,
    *,
    level: int,
    settings: EliteSettings = DEFAULT_ELITE_SETTINGS,
    is_boss: bool = False,
) -> bool:
    """One elite roll. Bosses and shallow floors never roll elite.

    The RNG is only drawn from when a roll actually happens, keeping
    the elite stream aligned to eligible enemies in spawn order.
    """
    if is_boss or level < settings.min_level or settings.chance <= 0:
        return False
    return rng.random() < settings.chance


def apply_elite(fighter: Fighter, settings: EliteSettings) -> Fighter:
    """Turn a freshly spawned enemy elite, in place; returns it.

    Idempotent: applying twice never stacks the scaling or the name
    prefix. Call at spawn time (full HP), after difficulty scaling.
    """
    if fighter.is_elite or fighter.is_boss:
        return fighter
    fighter.is_elite = True
    fighter.elite_drop = settings.drop_item
    prefix = f"{settings.name_prefix} "
    if not fighter.name.startswith(prefix):
        fighter.name = prefix + fighter.name
    fighter.max_hp = math.ceil(fighter.max_hp * settings.hp_multiplier)
    fighter.hp = math.ceil(fighter.hp * settings.hp_multiplier)
    fighter.attack += settings.attack_bonus
    if fighter.ranged_attack is not None:
        fighter.ranged_attack += settings.ranged_attack_bonus
    return fighter
