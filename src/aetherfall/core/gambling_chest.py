"""The Gambler's Chest: a rare chest that offers a wager.

Headless placement and payout rules, applied by the game layer
late in floor generation with their own RNG stream (level seed
+ 39), so a seed's layout and spawns are exactly what they were
before this feature — only a tile nothing else claimed can gain
the chest:

* From ``min_level`` (2), some non-boss, non-cursed floors hold
  one Gambler's Chest (``chance`` 18%): a visibly distinct chest
  (violet, glyph ``¢``) on a plain room tile beyond the hero's
  spawn room. Cursed floors are excluded so the chest never
  competes with the cursed floor's extra chest for the minimap's
  single chest marker, and boss floors keep their own chest.
* Stepping onto it opens a choice (the forge shrine's pattern):
  stake gold on one roll, or walk away free. Walking away spends
  nothing and the chest stays ready — step back on to reconsider.
  The stake follows the Forge Shrine's price exactly
  (``stake = 30 + 10 * level``), so a depth's gamble and its
  imbue cost the same.
* The outcome is rolled at placement from the same stream (after
  the tile) and stored in the save, like the Aether Font's boon
  and the forge's offer: the roll belongs to the floor, not to
  the moment, so saving and reloading can never re-roll it.
  Playing resolves the chest exactly once (it is then spent
  scenery); a hero who cannot afford the stake is refused
  plainly and spends nothing.
* The table (weights of 100): jackpot 5 pays 3x the stake back,
  win 25 pays 1.5x (rounded down), push 20 returns the stake,
  loss 42 pays nothing, and cursed 8 pays nothing and lays the
  existing Fatigue curse on the hero (defense -2 for 4 turns,
  ``data/status_effects.json``) — an expected return of 0.725x
  the stake, a real gamble with a house edge and a tail risk.
* It is never a mimic. Mimics in this game are the secret
  rooms' cache chests (rolled by the secret-room system on its
  own stream, ``core/secret_rooms.py``) and, from level 5, a
  share of the ordinary treasure chests (``core/mimic_chests.py``);
  the gambler's chest is a separate floor feature with no mimic
  field at all, and the secret-room placement claims its tiles
  through the caller's ``occupied`` set, so the two systems can
  never claim the same chest. The gamble is the game of
  chance — it never bites.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

# The front end places the chest on the level-seed + 39 stream;
# +35 is the bounty mark, +36 traps/forge, +37 the forge re-roll,
# +38 the amulet drop. The outcome rides the same stream, drawn
# after the tile, so no second stream is needed.
GAMBLERS_CHEST_STREAM_OFFSET = 39

GAMBLER_MIN_LEVEL = 2
GAMBLER_CHANCE = 0.18

# The stake is the Forge Shrine's price, depth for depth:
# 30 + 10 per level (50 at level 2, 180 at level 15).
STAKE_BASE = 30
STAKE_PER_LEVEL = 10

DEFAULT_GAMBLER_COLOR: Color = (190, 90, 230)
GAMBLER_GLYPH = "¢"
GAMBLER_NAME = "Gambler's Chest"

# The outcome table, in roll order: (key, weight of 100).
# Payouts are multiples of the stake; see gamble_payout.
OUTCOME_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("jackpot", 5),
    ("win", 25),
    ("push", 20),
    ("loss", 42),
    ("cursed", 8),
)
OUTCOMES = tuple(key for key, _weight in OUTCOME_WEIGHTS)

# The cursed outcome's curse: the existing Fatigue status
# (defense -2, 4 turns) from data/status_effects.json, applied
# through the normal status path — no new mechanics.
CURSE_STATUS_KEY = "fatigue"


def gamblers_chest_stake(level: int) -> int:
    """The stake at ``level``: the Forge Shrine's price curve."""
    return STAKE_BASE + STAKE_PER_LEVEL * max(1, level)


def gamble_payout(outcome: str, stake: int) -> int:
    """Gold the chest pays back for ``outcome`` at ``stake``.

    The stake itself is paid first (by the game layer), so a
    push returns exactly the stake, a win returns 1.5x it
    (rounded down), a jackpot 3x, and a loss or a curse nothing.
    Unknown outcomes pay nothing.
    """
    if outcome == "jackpot":
        return stake * 3
    if outcome == "win":
        return (stake * 3) // 2
    if outcome == "push":
        return stake
    return 0


@dataclass
class GamblersChest:
    """One placed Gambler's Chest on the current floor.

    ``outcome`` is rolled at placement and saved with the chest,
    so the roll is fixed the moment the floor is generated.
    ``stake`` is copied from the level at placement, so a save
    keeps the exact price the floor offered even if the tuning
    changes afterwards.
    """

    position: Point
    stake: int
    outcome: str
    name: str = GAMBLER_NAME
    glyph: str = GAMBLER_GLYPH
    color: Color = DEFAULT_GAMBLER_COLOR
    played: bool = False


def place_gamblers_chest(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
    occupied: set[Point] | frozenset[Point] = frozenset(),
    boss_floor: bool = False,
) -> GamblersChest | None:
    """Place this floor's Gambler's Chest deterministically.

    ``occupied`` must include every tile another system claimed
    (hero spawn, stairs, enemies, items, traps, doors, shrines,
    the font, the vault, decor, ...), so the chest never shares
    or replaces a tile. Candidates are walkable tiles in rooms
    beyond the spawn room. The chance roll, the tile choice, and
    the outcome roll draw from the one stream in that order, so
    the same seed and level always produce the same chest (or
    the same absence) with the same roll waiting inside. Boss
    floors and floors below ``min_level`` never hold one; the
    game layer also withholds it from cursed floors.
    """
    if boss_floor or level < GAMBLER_MIN_LEVEL or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= GAMBLER_CHANCE:
        return None
    candidates = sorted(
        {
            (x, y)
            for room in rooms[1:]
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    if not candidates:
        return None
    position = rng.choice(candidates)
    outcome = rng.choices(
        [key for key, _weight in OUTCOME_WEIGHTS],
        weights=[weight for _key, weight in OUTCOME_WEIGHTS],
    )[0]
    return GamblersChest(
        position=position,
        stake=gamblers_chest_stake(level),
        outcome=outcome,
    )


def gamblers_chest_at(
    chest: GamblersChest | None, position: Point
) -> GamblersChest | None:
    if chest is not None and chest.position == position:
        return chest
    return None
