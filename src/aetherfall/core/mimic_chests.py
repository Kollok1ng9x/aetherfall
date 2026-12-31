"""Mimic treasure chests: the floor's ordinary chests can bite.

Secret-room caches have always had mimics (``core/secret_rooms.py``,
a 35% roll on the secret stream). The ordinary treasure chests —
the boss chest and a cursed floor's extra chest, the two that
share the chest dict shape and ``choose_chest_loot``'s contents
rules — now carry the same risk, at gentler odds:

* From ``MIMIC_CHEST_MIN_LEVEL`` (5), each such chest is a mimic
  with probability ``MIMIC_CHEST_CHANCE`` (8%), rolled as a pure
  function of the level seed on its own stream (level seed + 42),
  so the roll is fixed before the floor is even entered, consumes
  no other system's draws, and no seed's layout, spawns, or loot
  ever move — only the chest's ``mimic`` flag differs. The flag
  is stored in the chest dict and saved with it (additive; older
  saves load with no mimic, the pre-feature behaviour).
* A mimic chest looks identical to a real one until the hero
  steps onto it. Opening then starts combat instead of paying
  out: the chest wakes as a Mimic enemy on the chest tile and
  knocks the hero back to a free neighbouring tile (if the hero
  is somehow boxed in with no free neighbour, the chest simply
  opens — a mimic with nowhere to shove its opener cannot
  wake). The
  mimic gets its enemy turn like anything else: stepping on
  the chest was the hero's move.
* The mimic's stats scale modestly with depth (see
  :func:`floor_mimic_stats`): tougher than the secret-room
  original by the time boss chests are paying tier-3 gear,
  never boss-like.
* Killing it pays the chest's would-be loot in full: the chest
  dict keeps its gear/consumables/arrows while the mimic lives
  (held, unclaimable), and the mimic's death puts the chest
  back — unopened, no longer a mimic — on the tile where it
  fell, to be claimed by stepping onto it as usual. Fleeing
  the floor leaves the loot with the mimic, like leaving any
  chest unopened.

The Gambler's Chest is never a mimic (it has no mimic field at
all — the wager is its own gamble), and secret-room mimics are
untouched: their placement, stats, and drop work exactly as
before. The mimic enemy itself is defined here in code (the
``MIMIC_TEMPLATE`` below, merged into the loaded enemy
templates by ``load_enemy_templates`` like the Embermancer's)
rather than in ``data/enemies.json``: that file's roster is the
contributor good-first-issue surface (issue #56), and the
template carries ``no_spawn`` so the random spawn pools (which
pick by tier) never field one — a mimic only ever comes from
a chest. The template has no ``tier``, so a mimic kill pays
the same default XP a template-less secret-room mimic always
has; its reward is the loot.
"""

from __future__ import annotations

import random

from aetherfall.core.map_gen import Grid, is_walkable

Point = tuple[int, int]

MIMIC_KEY = "mimic"

# The roll rides the level-seed + 42 stream; +41 is the portal
# pair, +39 the gambler's chest/tinker/frostbrand draws, +40 a
# floor stream in the game layer. Nothing else draws here, so
# the flag can never shift another system's sequence.
MIMIC_CHEST_STREAM_OFFSET = 42

# Treasure-chest mimics start appearing at this depth — the
# first boss floor — and on this share of chests.
MIMIC_CHEST_MIN_LEVEL = 5
MIMIC_CHEST_CHANCE = 0.08

# The mimic enemy's base numbers, in the enemies.json template
# shape (depth-5 values; deeper mimics scale per
# floor_mimic_stats). Colour matches the secret-room mimic's
# hand-built fighter, so both mimics read the same on the board.
MIMIC_TEMPLATE: dict = {
    "name": "Mimic",
    "hp": 18,
    "attack": 6,
    "defense": 1,
    "speed": 9,
    "color": [200, 150, 70],
    # Never a random spawn, an arena wave, or a vault guardian:
    # a mimic only ever wakes from a chest. The spawn pools
    # honour this flag alongside the boss exclusion.
    "no_spawn": True,
}

# Knockback / squeeze-out scan order: cardinals first, then
# diagonals, so the hero is shoved straight back when possible.
_NEIGHBOUR_OFFSETS = (
    (0, -1), (1, 0), (0, 1), (-1, 0),
    (-1, -1), (1, -1), (1, 1), (-1, 1),
)


def roll_chest_mimic(level_seed: int, level: int) -> bool:
    """Whether this floor's treasure chest is a mimic.

    A pure function of the level seed and depth: below
    ``MIMIC_CHEST_MIN_LEVEL`` never; otherwise an
    ``MIMIC_CHEST_CHANCE`` draw on the level-seed + 42 stream.
    Both chest sites (the cursed chest at generation, the boss
    chest when the boss falls) ask the same question and get
    the same answer — a floor only ever holds one of the two.
    """
    if level < MIMIC_CHEST_MIN_LEVEL:
        return False
    rng = random.Random(level_seed + MIMIC_CHEST_STREAM_OFFSET)
    return rng.random() < MIMIC_CHEST_CHANCE


def floor_mimic_stats(level: int, hp_bonus: int, attack_bonus: int) -> dict:
    """A floor-chest mimic's combat numbers, scaled with depth.

    The secret-room mimic's frame (18 HP, attack 6, defense 1,
    speed 9) grown modestly as depths — and chest payouts —
    rise: +2 HP per depth past 5 and +1 attack per five depths
    past 5, plus the difficulty's own enemy bonuses, exactly
    as the secret-room original takes them. At depth 5 that is
    18 HP / attack 6; depth 10: 28 / 7; depth 15: 38 / 8;
    depth 20: 48 / 9 (before difficulty bonuses). Tough enough
    that waking one at low HP is a real decision, never a boss.
    """
    past = max(0, level - MIMIC_CHEST_MIN_LEVEL)
    hp = 18 + 2 * past + hp_bonus
    return {
        "name": "Mimic",
        "hp": hp,
        "max_hp": hp,
        "attack": 6 + past // 5 + attack_bonus,
        "defense": 1,
        "speed": 9,
        "color": (200, 150, 70),
    }


def reveal_tiles(
    grid: Grid,
    chest: Point,
    blocked: set[Point] | frozenset[Point],
) -> tuple[Point, Point] | None:
    """Where the mimic and the hero stand when a chest wakes.

    Returns ``(mimic_tile, hero_tile)``. The mimic takes its
    chest tile and knocks the hero to the first free neighbour
    in scan order. ``blocked`` holds tiles the hero may not be
    placed on (living creatures); the chest tile itself is the
    hero's current tile, so it is never a knockback candidate.
    None when the hero has no free neighbour at all — the
    chest cannot wake and opens normally instead.
    """
    free = [
        (chest[0] + dx, chest[1] + dy)
        for dx, dy in _NEIGHBOUR_OFFSETS
        if (chest[0] + dx, chest[1] + dy) not in blocked
        and is_walkable(grid, chest[0] + dx, chest[1] + dy)
    ]
    if not free:
        return None
    return chest, free[0]
