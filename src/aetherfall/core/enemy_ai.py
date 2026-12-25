"""Enemy behavior variety: pack, coward, and keeper movement rules.

Pure decision helpers only: no pygame, no randomness, no mutation of
game state. ``Game._enemy_turns`` asks these helpers where an enemy
wants to go and applies the move/attack itself, so telegraphs, status
ticks, and aggro range keep their existing priority:

1. status ticks / stun skip (unchanged),
2. aggro range gate (unchanged),
3. ranged telegraph aim/fire (unchanged — behaviors never interrupt
   or bypass an aim; the three behavior kinds are melee-only),
4. behavior movement (this module),
5. plain chase-and-melee fallback.

Behaviors are data-driven via the ``behavior`` field in
``data/enemies.json``:

- ``pack`` (Cave Bat): with a living packmate of the same kind
  nearby, path to the hero-adjacent tile that best flanks the hero
  relative to those packmates instead of queueing behind them. Alone,
  a pack enemy chases exactly like a plain enemy. No stat bonus.
- ``coward`` (Goblin Skirmisher): at or below 30% HP it flees,
  stepping to the neighboring tile farthest from the hero. Cornered
  (no step increases the distance) it fights like a plain enemy, so
  backing it into a dead end is the counterplay. Elites and bosses
  never flee.
- ``keeper`` (Cultist): holds a preferred range of 2 tiles. Further
  away it approaches; at range 2 it holds position (chanting);
  adjacent, it steps back to range 2 when a retreat tile exists and
  only strikes when cornered or when the hero is stunned/frozen and
  cannot answer. Cornering it, or shooting it, is the counterplay.

Every choice is deterministic: candidates are scored with explicit
tie-breakers ending in the tile position, never iteration order or
an RNG.
"""

from __future__ import annotations

from aetherfall.core.map_gen import Grid, is_walkable
from aetherfall.core.pathfinding import astar

Point = tuple[int, int]

BEHAVIORS = ("", "pack", "coward", "keeper")
AI_STATES = ("", "fleeing", "holding")

# A coward breaks at or below this fraction of its max HP.
COWARD_HP_FRACTION = 0.30
# A packmate counts for flanking within this Manhattan distance.
PACK_RADIUS = 6
# A keeper tries to stay exactly this many tiles from the hero.
KEEPER_PREFERRED_RANGE = 2

_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def normalize_behavior(value: object) -> str:
    """A known behavior name, or ``""`` (plain chase) for anything else."""
    return value if isinstance(value, str) and value in BEHAVIORS else ""


def manhattan(a: Point, b: Point) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def is_fleeing(
    *,
    behavior: str,
    hp: int,
    max_hp: int,
    is_boss: bool = False,
    is_elite: bool = False,
) -> bool:
    """Whether a coward has broken and should run instead of fight."""
    if behavior != "coward" or is_boss or is_elite:
        return False
    return hp > 0 and hp <= max_hp * COWARD_HP_FRACTION


def retreat_step(
    grid: Grid,
    position: Point,
    hero: Point,
    occupied: set[Point],
) -> Point | None:
    """Neighbor tile farthest from the hero, or ``None`` if cornered.

    Only a step that strictly increases the Manhattan distance to the
    hero counts; ties break toward the smallest tile position so the
    choice never depends on direction iteration order.
    """
    current = manhattan(position, hero)
    candidates = [
        (position[0] + dx, position[1] + dy) for dx, dy in _DIRECTIONS
    ]
    candidates = [
        tile
        for tile in candidates
        if tile != hero
        and tile not in occupied
        and is_walkable(grid, tile[0], tile[1])
        and manhattan(tile, hero) > current
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda tile: (-manhattan(tile, hero), tile))


def packmates(
    position: Point,
    key: str,
    others: list[tuple[str, Point, bool]],
) -> list[Point]:
    """Positions of living same-kind pack allies within ``PACK_RADIUS``.

    ``others`` is ``(key, position, is_alive)`` for every other enemy;
    the caller excludes the acting enemy itself.
    """
    return [
        other_position
        for other_key, other_position, alive in others
        if alive
        and other_key == key
        and manhattan(position, other_position) <= PACK_RADIUS
    ]


def flank_step(
    grid: Grid,
    position: Point,
    hero: Point,
    ally_positions: list[Point],
    occupied: set[Point],
) -> Point | None:
    """First step toward the best flanking tile beside the hero.

    Candidates are the walkable, unoccupied tiles adjacent to the
    hero. The best candidate maximizes the distance to the nearest
    packmate (so packmates spread around the hero instead of lining
    up), then minimizes the path length to reach it, then breaks
    ties by tile position. Returns ``None`` when no candidate is
    reachable, so the caller falls back to a plain chase.
    """
    if not ally_positions:
        return None
    best: tuple[tuple[int, int, Point], Point] | None = None
    for dx, dy in _DIRECTIONS:
        tile = (hero[0] + dx, hero[1] + dy)
        if tile == position or tile in occupied:
            continue
        if not is_walkable(grid, tile[0], tile[1]):
            continue
        # Path around the hero and other combatants, never through
        # them: a flank route that queues behind a packmate is not
        # a flank at all.
        path = astar(grid, position, tile, blocked=occupied | {hero})
        if len(path) < 2:
            continue
        separation = min(manhattan(tile, ally) for ally in ally_positions)
        score = (-separation, len(path), tile)
        if best is None or score < best[0]:
            best = (score, path[1])
    return best[1] if best is not None else None


def keeper_action(
    *,
    distance: int,
    hero_disabled: bool,
    can_retreat: bool,
) -> str:
    """What a keeper does this turn: approach/hold/retreat/attack.

    ``hero_disabled`` means the hero will lose their next action
    (stunned or frozen): the one moment a keeper willingly closes in
    and strikes, which keeps its stun-on-hit threatening without
    letting it trade blows fairly.
    """
    if distance > KEEPER_PREFERRED_RANGE:
        return "approach"
    if distance == KEEPER_PREFERRED_RANGE:
        return "approach" if hero_disabled else "hold"
    # Adjacent (or, defensively, closer than adjacent).
    if hero_disabled or not can_retreat:
        return "attack"
    return "retreat"
