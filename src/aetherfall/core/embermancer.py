"""The Embermancer: a boss whose threat is the floor set alight.

The Embermancer is the fifth boss in the fifth-level rotation
(``boss_cycle`` 4, after the Warden, Tyrant, Revenant, and Herald;
the Null Sovereign still holds every twentieth depth instead). It
is defined here in code — stats included — rather than in
``data/enemies.json``: that file's roster is the contributor
good-first-issue surface (issue #56), so the Embermancer's template
lives with its mechanics and is merged into the loaded templates
by ``load_enemy_templates`` (a data/mod entry of the same key, if
one ever appears, wins over this built-in).

Its signature trick is fully telegraphed, like every boss special:

* **Ember zones** — every few engaged turns the Embermancer spends
  its action kindling a cross of floor tiles around the hero's
  current position: the hero's own tile plus the walkable cardinal
  neighbours. The marked tiles hatch exactly like a slam/charge
  telegraph.
* **Eruption** — at the start of the Embermancer's next turn the
  kindled tiles erupt. A hero standing on one takes a hit; a hero
  who stepped clear takes nothing. The zones are then spent and
  the Embermancer cools down before kindling again.

Fairness is structural, not tuned: :func:`choose_ember_zones`
always leaves one steppable neighbour of the hero unkindled (the
*escape tile*) whenever such a tile exists, so a hero who can move
at all can always dodge — and since only cardinal tiles are ever
kindled, an open diagonal is an escape too. Stunning the
Embermancer cancels pending zones, the same answer that cancels a
wound-up slam or charge. A phase transition cancels them too.

The Embermancer has no second half-HP event of its own: the
shared boss enrage (core/boss_enrage.py) applies to it normally,
and pending ember zones count as a telegraph in flight there, so
the rage buff defers until the zones have erupted as promised.

Everything here is pure and deterministic — no RNG anywhere. The
pattern rotates by a salt taken from the boss's engaged-turn
count, so the same fight state always kindles the same tiles and
no spawn stream ever shifts. Pending zones live on the boss
``Fighter`` (``ember_marks``) and are saved additively; older
saves load with no zones pending.
"""

from __future__ import annotations

from collections.abc import Set as AbstractSet

EMBERMANCER_KEY = "embermancer"

# The Embermancer's stats, in the enemies.json template shape.
# Base numbers sit in the cycle-boss family (Warden 48/8/1,
# Tyrant 44/9/2, Revenant 46/7/1, Herald 50/7/2): the deepest
# cycle boss is the joint-tankiest and hits at the Warden's
# weight, paid for with the Herald's shorter telegraph game —
# its threat is the cross of ember zones, not its shot, so the
# ranged hit is the joint-lightest of the cycle bosses and it
# inflicts no status on hit.
EMBERMANCER_TEMPLATE: dict = {
    "name": "Embermancer",
    "hp": 52,
    "attack": 8,
    "defense": 2,
    "speed": 7,
    "tier": 3,
    "color": [255, 140, 40],
    "ranged_range": 6,
    "ranged_attack": 6,
    "boss": True,
    "boss_cycle": 4,
}

# Tiles kindled per wind-up at most: the hero's tile plus the
# four cardinal neighbours — enough to force a considered step,
# never enough to surround.
ZONE_COUNT = 5
# Engaged turns the Embermancer waits after an eruption before it
# may kindle again (the wind-up and eruption turns sit outside
# this).
ZONE_COOLDOWN = 3
# Eruption damage is the boss's attack plus this bonus, run
# through the normal attack funnel (defense applies, minimum 1).
ERUPTION_DAMAGE_BONUS = 2
# Corrupt-state guard for save validation: zones can never exceed
# the cross around a hero tile.
MAX_ZONES = 5

# Fixed scan order around the hero (clockwise from north-west),
# so the pattern is stable and readable; the salt rotates the
# escape choice.
_NEIGHBOUR_OFFSETS = (
    (-1, -1), (0, -1), (1, -1),
    (1, 0), (1, 1), (0, 1),
    (-1, 1), (-1, 0),
)
_CARDINAL_OFFSETS = ((0, -1), (1, 0), (0, 1), (-1, 0))


def choose_ember_zones(
    hero: tuple[int, int],
    walkable: AbstractSet[tuple[int, int]],
    blocked: AbstractSet[tuple[int, int]],
    salt: int,
) -> tuple[tuple[int, int], ...]:
    """Pick the tiles the Embermancer kindles around ``hero``.

    ``walkable`` is the set of floor tiles the hero could stand
    on; ``blocked`` holds tiles occupied by other creatures (the
    hero cannot step there, so they are never the escape and are
    never worth kindling). The hero's own tile is always kindled.
    The walkable cardinal neighbours join it — but one steppable
    neighbour, the escape tile, is always left unkindled when any
    steppable neighbour exists (the escape rotates by ``salt``
    through the steppable list, so it is not always the same
    tile). Diagonal neighbours are never kindled. Returns the
    zones sorted, as an immutable tuple, so the same inputs
    always yield the same zones.
    """
    neighbours = [
        (hero[0] + dx, hero[1] + dy) for dx, dy in _NEIGHBOUR_OFFSETS
    ]
    steppable = [
        tile for tile in neighbours
        if tile in walkable and tile not in blocked
    ]
    if not steppable:
        # Nowhere to step to: kindle only the hero's tile. The
        # hero is cornered by geometry, not by the zones.
        return (hero,)
    escape = steppable[salt % len(steppable)]
    zones = [hero]
    for dx, dy in _CARDINAL_OFFSETS:
        tile = (hero[0] + dx, hero[1] + dy)
        if tile == escape:
            continue
        if tile in walkable and tile not in blocked:
            zones.append(tile)
    return tuple(sorted(zones))
