"""The Gloom Herald: a boss whose threat is positioning, not numbers.

The Herald is the fourth boss in the fifth-level rotation (data
``boss_cycle`` 3, after the Warden, Tyrant, and Revenant; the Null
Sovereign still holds every twentieth depth instead). Its signature
trick is fully telegraphed, like every boss special:

* **Gloom marks** — every few engaged turns the Herald spends its
  action marking a small set of floor tiles around the hero's
  current position: the hero's own tile plus up to two neighbours.
  The marked tiles hatch exactly like a slam/charge telegraph.
* **Eruption** — at the start of the Herald's next turn the marked
  tiles erupt. A hero standing on one takes a hit; a hero who
  stepped clear takes nothing. The marks are then spent and the
  Herald cools down before marking again.

Fairness is structural, not tuned: :func:`choose_marks` always
leaves one steppable neighbour of the hero unmarked (the *escape
tile*) whenever such a tile exists, so a hero who can move at all
can always dodge. Stunning the Herald cancels pending marks, the
same answer that cancels a wound-up slam or charge. A phase
transition cancels them too.

Everything here is pure and deterministic — no RNG anywhere. The
mark pattern rotates by a salt taken from the boss's engaged-turn
count, so the same fight state always marks the same tiles and no
spawn stream ever shifts. Pending marks live on the boss ``Fighter``
(``herald_marks``) and are saved additively; older saves load with
no marks pending.
"""

from __future__ import annotations

from collections.abc import Set as AbstractSet

GLOOM_HERALD_KEY = "gloom_herald"

# Tiles marked per wind-up, hero's tile included: enough to force
# a step, never enough to surround.
MARK_COUNT = 3
# Engaged turns the Herald waits after an eruption before it may
# mark again (the wind-up and eruption turns sit outside this).
MARK_COOLDOWN = 3
# Eruption damage is the boss's attack plus this bonus, run through
# the normal attack funnel (defense applies, minimum 1).
ERUPTION_DAMAGE_BONUS = 2
# Corrupt-state guard for save validation: marks can never exceed
# the 3x3 block around a hero tile.
MAX_MARKS = 9

# Fixed scan order around the hero (clockwise from north-west), so
# the pattern is stable and readable; the salt rotates the start.
_NEIGHBOUR_OFFSETS = (
    (-1, -1), (0, -1), (1, -1),
    (1, 0), (1, 1), (0, 1),
    (-1, 1), (-1, 0),
)


def choose_marks(
    hero: tuple[int, int],
    walkable: AbstractSet[tuple[int, int]],
    blocked: AbstractSet[tuple[int, int]],
    salt: int,
) -> tuple[tuple[int, int], ...]:
    """Pick the tiles the Herald marks around ``hero``.

    ``walkable`` is the set of floor tiles the hero could stand on;
    ``blocked`` holds tiles occupied by other creatures (the hero
    cannot step there, so they are never the escape and are never
    worth marking). The hero's own tile is always marked. Up to
    ``MARK_COUNT - 1`` steppable neighbours join it, chosen in scan
    order rotated by ``salt`` — but one steppable neighbour, the
    escape tile, is always left unmarked when any steppable
    neighbour exists. Returns the marks sorted, as an immutable
    tuple, so the same inputs always yield the same marks.
    """
    neighbours = [
        (hero[0] + dx, hero[1] + dy) for dx, dy in _NEIGHBOUR_OFFSETS
    ]
    steppable = [
        tile for tile in neighbours
        if tile in walkable and tile not in blocked
    ]
    if not steppable:
        # Nowhere to step to: mark only the hero's tile. The hero
        # is cornered by geometry, not by the marks.
        return (hero,)
    escape = steppable[salt % len(steppable)]
    rotated = steppable[salt % len(steppable):] + steppable[:salt % len(steppable)]
    marks = [hero]
    for tile in rotated:
        if len(marks) >= MARK_COUNT:
            break
        if tile == escape:
            continue
        marks.append(tile)
    return tuple(sorted(marks))
