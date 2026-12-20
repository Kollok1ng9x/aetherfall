"""Hero progression: XP, hero levels, hunter ranks, boss chests.

Inspired by the weak-to-strong hunter progression fantasy: the hero
starts as the weakest hunter in the dungeon and grows — kills grant
experience, experience raises the hero level, and the hero level maps
to a letter rank (E, D, C, B, A, S) that frames how far they have
come. All names, ranks-as-letters, and numbers here are this game's
own; nothing is copied from any existing work.

Design rules:

* **Deterministic.** XP is a pure function of the kill (enemy tier,
  elite, boss) — no RNG is rolled and no RNG stream is consumed, so
  a seed's layouts, spawns, and outcomes never shift because the
  hero earned XP. Boss-chest loot is derived from the level seed
  with its own ``random.Random`` (offset +27, unused by generation),
  rolled once when the boss falls and then stored in the save.
* **Modest growth.** Every hero level grants +4 max HP (and heals
  by that gain). Every 3rd level grants +1 base attack, every 4th
  +1 base defense. A hero who clears every floor reaches roughly
  level 8-10 by the first boss and the low teens by depth 15 —
  meaningful growth that does not collapse the tuned Normal
  difficulty (see docs in the module tests for the math).
* **Presentation never reads this module's state back into rules**
  beyond the stat growth itself: ranks are labels, the XP bar is a
  display of ``hero_xp`` / ``xp_to_next``.
"""

from __future__ import annotations

import random

# XP per kill by enemy tier (data/enemies.json ``tier``). Unknown or
# missing tiers pay the tier-1 rate so data-only enemies still count.
XP_BY_TIER: dict[int, int] = {1: 10, 2: 25, 3: 60}
XP_DEFAULT = 10
# Elites pay double their tier rate; bosses pay a flat large chunk
# (they are tier 3 by data, but the flat rate names the reward).
ELITE_XP_MULTIPLIER = 2
BOSS_XP = 150

# Rank thresholds: hero level at which each rank is earned. The
# hero starts at E (level 1) and can reach S at level 15.
RANKS: tuple[tuple[int, str], ...] = (
    (1, "E"),
    (3, "D"),
    (5, "C"),
    (8, "B"),
    (11, "A"),
    (15, "S"),
)

# Stat growth per hero level gained (see module docstring).
LEVEL_HP_GAIN = 4
LEVEL_ATTACK_EVERY = 3
LEVEL_DEFENSE_EVERY = 4

# Boss chest loot (rolled once at boss death, stored in the save).
CHEST_RNG_OFFSET = 27
WEAPON_TIERS: tuple[str, ...] = ("dagger", "sword", "axe")
ARMOR_TIERS: tuple[str, ...] = (
    "leather_armor",
    "chainmail",
    "plate_armor",
)
CHEST_CONSUMABLES: tuple[str, ...] = (
    "greater_health_potion",
    "regeneration_potion",
)
CHEST_ARROWS = 6
# The boss's old bomb bundle now drops as loose floor items on the
# boss tile instead of going straight to the inventory.
BOSS_DROP_ITEMS: tuple[str, ...] = (
    "stun_bomb",
    "frost_bomb",
    "smoke_bomb",
)


def xp_for_kill(tier: object, *, is_elite: bool = False, is_boss: bool = False) -> int:
    """XP granted for one kill — a pure function of the victim."""
    if is_boss:
        return BOSS_XP
    base = XP_BY_TIER.get(tier, XP_DEFAULT) if isinstance(tier, int) else XP_DEFAULT
    if is_elite:
        return base * ELITE_XP_MULTIPLIER
    return base


def xp_to_next(level: int) -> int:
    """XP needed to go from ``level`` to ``level + 1``.

    Linear curve: 40 at level 1, +30 per level (70, 100, 130, ...).
    """
    return 40 + max(0, level - 1) * 30


def rank_for_level(level: int) -> str:
    """Hunter rank letter for a hero level (E..S)."""
    rank = RANKS[0][1]
    for threshold, letter in RANKS:
        if level >= threshold:
            rank = letter
    return rank


def growth_for_level(level: int) -> tuple[int, int, int]:
    """Stat growth granted when *reaching* ``level``.

    Returns ``(max_hp_gain, attack_gain, defense_gain)``: every
    level +4 max HP, every 3rd level +1 attack, every 4th +1
    defense.
    """
    return (
        LEVEL_HP_GAIN,
        1 if level % LEVEL_ATTACK_EVERY == 0 else 0,
        1 if level % LEVEL_DEFENSE_EVERY == 0 else 0,
    )


def xp_fraction(xp: int, level: int) -> float:
    """Progress toward the next level, 0..1 (for the HUD XP bar)."""
    needed = xp_to_next(level)
    if needed <= 0:
        return 1.0
    return max(0.0, min(1.0, xp / needed))


def choose_chest_loot(level_seed: int, depth: int) -> dict:
    """Deterministic boss-chest contents for a boss floor.

    ``depth`` is the boss floor's level (5, 10, 15, ...). The gear
    tier scales with the boss number: the first boss pays tier 1-2
    gear, the second tier 2-3, later bosses tier 3, with the exact
    tier and the weapon-vs-armor choice rolled from the level seed
    (offset +27). Contents are rolled once, when the boss falls,
    and stored in the save — never re-rolled on load.
    """
    rng = random.Random(level_seed + CHEST_RNG_OFFSET)
    boss_number = max(1, depth // 5)
    # First boss pays tier index 1-2 (never the weakest tier),
    # later bosses tier 2; the roll may add one tier, capped.
    base_tier = min(len(WEAPON_TIERS) - 1, boss_number)
    tier_index = min(
        len(WEAPON_TIERS) - 1, base_tier + (1 if rng.random() < 0.5 else 0)
    )
    gear_key = rng.choice((WEAPON_TIERS, ARMOR_TIERS))[tier_index]
    return {
        "gear_key": gear_key,
        "consumables": list(CHEST_CONSUMABLES),
        "arrows": CHEST_ARROWS,
    }
