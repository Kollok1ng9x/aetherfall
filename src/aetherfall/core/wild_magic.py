"""Wild magic surges: deep floors make scrolls unpredictable.

From depth :data:`WILD_MIN_DEPTH` the aether runs thick enough
that reading a scroll can tear a little extra magic loose. The
risk is *telegraphed*, never hidden: the descend log warns on
entering a wild floor, the HUD carries a ``WILD MAGIC n%`` tag
for as long as the hero stands on one, and the help/inventory
text names the rule — so reading a scroll deep down is always an
informed gamble, and saving the scroll for a shallower floor (or
spending it anyway, hoping for the good half of the table) is a
real decision.

The chance grows with depth — 15% at depth 6, +5 points per
further depth, capped at 40% — and a surge is as likely to help
as to hinder: the weighted table below is roughly 55% beneficial
(healing bloom, a nova, an echoed scroll…) and 45% chaotic
(backlash, a position swap, an alarm…). Two fairness floors hold
whatever rolls:

* a surge never kills the hero outright (backlash leaves 1 HP);
* a surge never strands the hero — swaps/scatters only ever use
  tiles the blink rules already proved safe and visible.

This module is headless and pure: it owns the depth/chance math,
the surge table, and the deterministic roll. ``main.Game`` owns
applying each surge's effect (healing, damage, teleports…) and
the additive save fields (surge count + last surge key), so a
loaded run's next roll is exactly the roll it would have made
without saving — the roll derives from seed/level/turn/count,
the same contract the blink destination already uses.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

# First depth where scrolls can surge. Depth 6 is the second
# Ember Halls floor: deep enough that the player has scrolls to
# spare and a feel for the game, shallow enough to matter.
WILD_MIN_DEPTH = 6
# Chance at WILD_MIN_DEPTH, growth per extra depth, and the cap.
WILD_BASE_CHANCE = 0.15
WILD_CHANCE_PER_DEPTH = 0.05
WILD_MAX_CHANCE = 0.40

BENEFICIAL = "beneficial"
CHAOTIC = "chaotic"


@dataclass(frozen=True)
class Surge:
    """One wild-magic outcome: identity, flavor, and table weight."""

    key: str
    name: str
    kind: str  # BENEFICIAL or CHAOTIC
    weight: int
    description: str


# The surge table. Weights sum to 100 so each weight reads as a
# percentage of surges (not of scroll reads — multiply by the
# depth chance for that). Beneficial total 55, chaotic 45.
SURGES: tuple[Surge, ...] = (
    Surge(
        "aether_bloom",
        "Aether Bloom",
        BENEFICIAL,
        12,
        "heals 10 HP and grants regeneration",
    ),
    Surge(
        "nova",
        "Nova",
        BENEFICIAL,
        12,
        "blasts every visible enemy for 5 damage",
    ),
    Surge(
        "echo_scroll",
        "Echo Scroll",
        BENEFICIAL,
        10,
        "the scroll echoes back into your pack, plus one more",
    ),
    Surge(
        "overcharge",
        "Overcharge",
        BENEFICIAL,
        11,
        "abilities ready at once and +6 arrows",
    ),
    Surge(
        "wardwind",
        "Wardwind",
        BENEFICIAL,
        10,
        "clears enemy aim and smoke hides you for 3 turns",
    ),
    Surge(
        "backlash",
        "Backlash",
        CHAOTIC,
        11,
        "raw aether scorches you for 4 damage (never lethal)",
    ),
    Surge(
        "swap",
        "Swap",
        CHAOTIC,
        9,
        "you trade places with the nearest visible enemy",
    ),
    Surge(
        "scatter",
        "Scatter",
        CHAOTIC,
        9,
        "the blink rebounds to a second random safe tile",
    ),
    Surge(
        "alarm",
        "Alarm",
        CHAOTIC,
        8,
        "every visible enemy is alerted and hunts you",
    ),
    Surge(
        "gravity",
        "Gravity Well",
        CHAOTIC,
        8,
        "visible enemies are dragged a tile toward you",
    ),
)

SURGES_BY_KEY: dict[str, Surge] = {surge.key: surge for surge in SURGES}


def is_wild_depth(level: int) -> bool:
    """True when scrolls read at ``level`` can surge."""
    return isinstance(level, int) and not isinstance(level, bool) and (
        level >= WILD_MIN_DEPTH
    )


def surge_chance(level: int) -> float:
    """Probability (0.0–0.40) that a scroll read at ``level`` surges.

    Zero above the wild depths, then linear growth to the cap;
    junk levels (bool, non-int, below 1) are simply not wild.
    """
    if not is_wild_depth(level):
        return 0.0
    chance = WILD_BASE_CHANCE + WILD_CHANCE_PER_DEPTH * (
        level - WILD_MIN_DEPTH
    )
    return min(WILD_MAX_CHANCE, chance)


def surge_percent(level: int) -> int:
    """Whole-percent surge chance for HUD/log telegraphs."""
    return round(surge_chance(level) * 100)


def choose_surge(rng: random.Random) -> Surge:
    """Pick one surge from the weighted table using ``rng``."""
    total = sum(surge.weight for surge in SURGES)
    roll = rng.randrange(total)
    for surge in SURGES:
        roll -= surge.weight
        if roll < 0:
            return surge
    return SURGES[-1]  # pragma: no cover - weights sum to total


def roll_surge(level: int, rng: random.Random) -> Surge | None:
    """Roll for a surge at ``level``; ``None`` when the aether holds.

    Consumes no randomness above the wild depths, so shallow
    scroll reads never perturb any other deterministic stream.
    """
    chance = surge_chance(level)
    if chance <= 0.0:
        return None
    if rng.random() >= chance:
        return None
    return choose_surge(rng)


def surge_for_key(key: object) -> Surge | None:
    """Resolve a saved surge key; ``None`` for none/unknown/junk."""
    if not isinstance(key, str):
        return None
    return SURGES_BY_KEY.get(key)


def wild_warning(level: int) -> str:
    """Telegraph line for entering a wild floor ('' when not wild)."""
    if not is_wild_depth(level):
        return ""
    return (
        f"Wild magic crackles here: reading a scroll has a "
        f"{surge_percent(level)}% chance to surge — help or harm."
    )
