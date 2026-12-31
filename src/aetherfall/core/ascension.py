"""Ascension levels: post-victory difficulty tiers that stack.

Ascension is an opt-in ladder above the chosen difficulty, in the
spirit of post-victory challenge tiers: tier 0 is the classic game,
and each higher tier adds one more modifier on top of all the ones
below it. The modifiers only move numbers that already exist
(enemy/boss scaling, healing availability and potency, elite
chance, extra spawns), so an ascension run plays by exactly the
same rules — and
the same seed still generates the same dungeon layout, spawns, and
loot; only the scaling numbers change. Tier 7's modifier is the
exception that proves the rule's wording: it moves the hero's
vision radius, a number the field-of-view pass already computes
per floor, and still leaves generation untouched. Tier 8 is the
second exception of the same kind: it moves the merchant's stock
prices, numbers the shop already bakes into the placed merchant,
and likewise leaves generation (and every other price in the
game) untouched.

Tiers unlock from the player's best recorded depth (the victory
depth of the expedition mode is 15, so tier 3 is the first truly
post-victory tier; earlier tiers reward reaching each boss floor).
The run-start menu only offers unlocked tiers; an explicit
``--ascension`` launch flag is a deliberate override. Best runs are
recorded per difficulty *and* tier (additive ``ascension_records``
in the records file), so a tier-0 best is never overwritten by a
tier-5 run or vice versa.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from aetherfall.core.difficulty import DifficultySettings, difficulty_settings

MAX_ASCENSION = 8

# Best recorded depth that unlocks each tier (tier 0 is always open).
UNLOCK_DEPTHS = {1: 5, 2: 10, 3: 15, 4: 20, 5: 25, 6: 30, 7: 35, 8: 40}


@dataclass(frozen=True)
class AscensionTier:
    """One rung of the ladder: its name and the modifier it adds."""

    level: int
    name: str
    description: str


ASCENSION_TIERS: tuple[AscensionTier, ...] = (
    AscensionTier(0, "Classic", "No ascension modifiers."),
    AscensionTier(1, "Thick Hides", "Enemies have +2 HP."),
    AscensionTier(
        2,
        "Scarce Mercy",
        "Descending heals 1 less; one fewer guaranteed healing potion.",
    ),
    AscensionTier(3, "Elite Surge", "Elites are more common (+8%)."),
    AscensionTier(
        4, "Heavy Blows", "Enemies and bosses hit for +1 damage."
    ),
    AscensionTier(
        5,
        "Sovereign Deep",
        "Bosses have +20% HP; extra spawns start a level earlier.",
    ),
    AscensionTier(
        6,
        "Bitter Draughts",
        "Healing potions restore 20% less.",
    ),
    AscensionTier(
        7,
        "Fading Light",
        "Your vision radius is 1 less.",
    ),
    AscensionTier(
        8,
        "Gilded Chains",
        "Merchant prices are 50% higher.",
    ),
)


@dataclass(frozen=True)
class AscensionModifiers:
    """Cumulative numeric deltas for a tier (all zero at tier 0)."""

    enemy_hp_flat: int = 0
    descend_heal_delta: int = 0
    healing_potions_delta: int = 0
    elite_chance_bonus: float = 0.0
    enemy_attack_flat: int = 0
    boss_attack_flat: int = 0
    boss_hp_fraction: float = 0.0
    extra_spawn_level_delta: int = 0
    potion_heal_fraction: float = 1.0
    vision_radius_delta: int = 0
    merchant_price_fraction: float = 1.0


def normalize_ascension(value: object) -> int:
    """Clamp ``value`` to a valid tier; junk becomes tier 0."""
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, min(MAX_ASCENSION, value))


def ascension_modifiers(level: int) -> AscensionModifiers:
    """Stacked modifiers for ``level`` (each tier adds its own)."""
    level = normalize_ascension(level)
    return AscensionModifiers(
        enemy_hp_flat=2 if level >= 1 else 0,
        descend_heal_delta=-1 if level >= 2 else 0,
        healing_potions_delta=-1 if level >= 2 else 0,
        elite_chance_bonus=0.08 if level >= 3 else 0.0,
        enemy_attack_flat=1 if level >= 4 else 0,
        boss_attack_flat=1 if level >= 4 else 0,
        boss_hp_fraction=0.20 if level >= 5 else 0.0,
        extra_spawn_level_delta=-1 if level >= 5 else 0,
        potion_heal_fraction=0.8 if level >= 6 else 1.0,
        vision_radius_delta=-1 if level >= 7 else 0,
        merchant_price_fraction=1.5 if level >= 8 else 1.0,
    )


# The item heal value that means "all of it" (kept in step with
# core/cursed_floors.FULL_HEAL_SENTINEL); a fraction of it would
# still overheal any real wound, so fractions leave it untouched.
_FULL_HEAL_SENTINEL = 999


def ascension_potion_heal(heal: int, level: int) -> int:
    """A potion's heal amount at ascension ``level`` (tier 6+).

    Full strength below tier 6; at tier 6 the fraction of the
    heal, truncated like the game's other heal math and floored
    at 1 so a potion always does something. Derived at drink
    time (like the Thirst curse's fraction), so it never touches
    the saved item, and it stacks with that curse's fraction.
    """
    fraction = ascension_modifiers(level).potion_heal_fraction
    if fraction >= 1.0:
        return heal
    if heal >= _FULL_HEAL_SENTINEL:
        return heal
    return max(1, int(heal * fraction))


# The smallest sight Fading Light can leave the hero with: even
# stacked under every darkness cap in the game, the hero is never
# blind — the tiles underfoot and one step out stay visible.
MIN_VISION_RADIUS = 2


def ascension_vision_radius(capped_radius: int, level: int) -> int:
    """Vision radius with Fading Light (tier 7) folded in.

    ``capped_radius`` is the radius after the Aether Sight talent
    bonus and after any darkness cap has been applied with
    ``min()`` — the Darkness depth event's cap, the Gloom curse's
    cap, and the darkness Eternal Night (the weekly modifier)
    forces on every floor all arrive here already folded into that
    one number. Fading Light subtracts *after* those caps, so it
    stacks with darkness instead of being swallowed by it: a
    darkness floor (cap 5) is seen at radius 4 on tier 7, not 5.
    The result is floored at :data:`MIN_VISION_RADIUS`, so the
    hero is never blind. Below tier 7 the radius passes through
    unchanged. The Aether Lens relic applies after this in
    ``Game._update_fov``, so it still pierces Fading Light
    exactly as it pierces the darkness caps.
    """
    delta = ascension_modifiers(level).vision_radius_delta
    if delta == 0:
        return capped_radius
    return max(MIN_VISION_RADIUS, capped_radius + delta)


def ascension_merchant_price(price: int, level: int) -> int:
    """A merchant stock price at ascension ``level`` (tier 8+).

    Full price below tier 8; at tier 8 (Gilded Chains) the price
    is scaled by the tier's fraction (1.5) and rounded *up*, so
    the surcharge is never diluted by truncation — a 15-gold
    knife costs 23, not 22. Derived at placement time, exactly
    once, when the floor's merchant is placed and its stock is
    baked (``Game._spawn_merchant``), so the scaled prices are
    what the shop shows, what ``buy`` charges, and what the save
    stores; a loaded run never re-scales them.

    The multiplier touches the merchant's stock prices and
    nothing else. Buy-back sell prices are computed separately
    from the unscaled catalog (core/merchant.py's
    ``sell_price``), so what the merchant pays the hero is
    unchanged; and the service NPCs — the forge shrine, the
    Tinker, the Cartographer, the Alchemist, the Beastmaster —
    price their own fees from their own data and never pass
    through the merchant's pricing, so their fees are unchanged
    too.
    """
    fraction = ascension_modifiers(level).merchant_price_fraction
    if fraction <= 1.0:
        return price
    return math.ceil(price * fraction)


def effective_settings(
    difficulty: str | None,
    ascension: int,
    base: DifficultySettings | None = None,
) -> DifficultySettings:
    """Difficulty settings with the ascension deltas folded in.

    Tier 0 returns the plain difficulty settings unchanged, so the
    classic game is byte-for-byte the old numbers. Healing floors
    are kept: descending never heals negative, and at least one
    healing potion stays guaranteed per floor.
    """
    settings = base if base is not None else difficulty_settings(difficulty)
    mods = ascension_modifiers(ascension)
    if normalize_ascension(ascension) == 0:
        return settings
    return replace(
        settings,
        enemy_hp_base=settings.enemy_hp_base + mods.enemy_hp_flat,
        enemy_attack_base=(
            settings.enemy_attack_base + mods.enemy_attack_flat
        ),
        descend_heal=max(0, settings.descend_heal + mods.descend_heal_delta),
        healing_potions=max(
            1, settings.healing_potions + mods.healing_potions_delta
        ),
        boss_attack_base=settings.boss_attack_base + mods.boss_attack_flat,
        extra_spawn_level=max(
            1, settings.extra_spawn_level + mods.extra_spawn_level_delta
        ),
    )


def ascension_label(level: int) -> str:
    """``Ascension 3 — Elite Surge`` (tier 0: ``Ascension 0``)."""
    level = normalize_ascension(level)
    if level == 0:
        return "Ascension 0"
    return f"Ascension {level} — {ASCENSION_TIERS[level].name}"


def ascension_stack_text(level: int) -> str:
    """Every active modifier, for the menu/help/log (tier 0: none)."""
    level = normalize_ascension(level)
    if level == 0:
        return "Classic rules, no ascension modifiers."
    return " ".join(
        ASCENSION_TIERS[tier].description for tier in range(1, level + 1)
    )


def unlocked_ascension(best_depth: int) -> int:
    """Highest tier a best recorded depth has unlocked."""
    unlocked = 0
    for tier, depth in sorted(UNLOCK_DEPTHS.items()):
        if best_depth >= depth:
            unlocked = tier
    return unlocked


def next_unlock_text(best_depth: int) -> str:
    """What the next locked tier needs, or that all are open."""
    unlocked = unlocked_ascension(best_depth)
    if unlocked >= MAX_ASCENSION:
        return "All ascension tiers unlocked."
    tier = unlocked + 1
    return (
        f"Ascension {tier} unlocks at best depth "
        f"{UNLOCK_DEPTHS[tier]} (best so far: {best_depth})."
    )


_SHORT_PARTS = (
    "+2 enemy HP",
    "heal/potions -1",
    "elites +8%",
    "foes +1 dmg",
    "boss +20% HP, spawns earlier",
    "potions heal -20%",
    "vision -1",
    "merchant prices +50%",
)


def ascension_short_text(level: int) -> str:
    """Compact stacked-modifier list for the menu line."""
    level = normalize_ascension(level)
    if level == 0:
        return "classic rules"
    return ", ".join(_SHORT_PARTS[:level])
