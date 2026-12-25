"""The aether sprite companion: follow, zap, and fetch-hint rules.

A small floating sprite trails the hero. It is deliberately weak
and safe by construction:

- It **cannot die and cannot block**: it has no HP, enemies never
  target it, and hero/enemies/items share its tile freely (nothing
  in movement, pathfinding, or combat reads its position).
- It **zaps** the nearest visible enemy within range for
  ``ZAP_DAMAGE`` (1) once per ``ZAP_COOLDOWN`` hero turns. The zap
  ignores defense (it is a flat 1, like a dart trap) and never
  inflicts a status. Target choice is deterministic: nearest by
  Manhattan distance from the sprite, then position, then name,
  then key — never spawn order, never RNG.
- When the zap is ready but no enemy is in range, it occasionally
  **hints** at the nearest explored healing potion still on the
  floor ("darts toward a Health Potion to the northeast"), at most
  once per item tile per floor. Only explored tiles are hinted, so
  the sprite never reveals unseen layout or loot; there is no gold
  economy on main yet, so potions are the fetch target (when a
  gold system merges, gold drops join the same hint).
- It **follows** one tile per hero turn toward the hero, staying
  adjacent (Chebyshev distance 1) when it can. If it falls far
  behind (blink, teleport trap, a long corridor) or no floor path
  exists, it reappears beside the hero — an aether sprite is not
  stopped by doors. It only ever stands on floor tiles (or shares
  the hero's tile when every neighbour is wall).

The companion is on by default and toggleable (a persisted
preference, like lighting); toggling off dismisses it entirely —
no zap, no hint, no drawing — so a run with it off plays exactly
as before this feature. Its position/cooldown/hint memory are run
state, saved additively; older saves load with a fresh sprite
beside the hero. Generation, spawns, and seeds never read it.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, is_walkable
from aetherfall.core.pathfinding import astar

Point = tuple[int, int]

COMPANION_NAME = "Aether Sprite"
# Shapes-renderer glyph; distinct from every enemy/item/trap glyph
# in the data files (checked by tests against the live data).
COMPANION_GLYPH = "@"
ZAP_DAMAGE = 1
ZAP_RANGE = 4  # Manhattan tiles from the sprite
ZAP_COOLDOWN = 6  # hero turns between zaps/hints
# Beyond this Manhattan distance (or with no floor path) the sprite
# stops pathing and reappears beside the hero instead.
TELEPORT_DISTANCE = 9

# Deterministic neighbour order for reappearing beside the hero:
# cardinals first (north, east, south, west), then diagonals.
_NEIGHBOURS: tuple[Point, ...] = (
    (0, -1),
    (1, 0),
    (0, 1),
    (-1, 0),
    (1, -1),
    (1, 1),
    (-1, 1),
    (-1, -1),
)


def manhattan(a: Point, b: Point) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def chebyshev(a: Point, b: Point) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def direction_name(origin: Point, target: Point) -> str:
    """Compass word from ``origin`` to ``target`` (``here`` if same)."""
    dx = target[0] - origin[0]
    dy = target[1] - origin[1]
    if dx == 0 and dy == 0:
        return "here"
    vertical = "north" if dy < 0 else "south" if dy > 0 else ""
    horizontal = "east" if dx > 0 else "west" if dx < 0 else ""
    return vertical + horizontal


def beside_hero(grid: Grid, hero: Point) -> Point:
    """First walkable neighbour of the hero, else the hero's tile.

    Sharing the hero's tile is always safe: the sprite blocks
    nothing, so even a hero boxed in by walls keeps its companion.
    """
    for dx, dy in _NEIGHBOURS:
        candidate = (hero[0] + dx, hero[1] + dy)
        if is_walkable(grid, candidate[0], candidate[1]):
            return candidate
    return hero


def follow_step(grid: Grid, sprite: Point, hero: Point) -> Point:
    """The sprite's tile after one follow step toward the hero.

    Adjacent (or sharing) sprites stay put, so a hero fighting in
    place keeps the sprite at their shoulder. Otherwise the sprite
    takes one A* step over floor tiles; far behind or pathless, it
    reappears beside the hero. Pure and deterministic: the same
    grid/positions always give the same tile.
    """
    if chebyshev(sprite, hero) <= 1:
        return sprite
    if manhattan(sprite, hero) > TELEPORT_DISTANCE:
        return beside_hero(grid, hero)
    path = astar(grid, sprite, hero)
    if len(path) < 2:
        return beside_hero(grid, hero)
    return path[1]


@dataclass
class CompanionState:
    """Run state for the sprite; saved additively (see below)."""

    position: Point = (0, 0)
    # Hero turns until the next zap/hint; 0 means ready.
    cooldown: int = 0
    # Last hinted item tile + floor, so one potion is hinted at
    # most once per floor (a new floor may hint again).
    hint_level: int = 0
    hint_position: Point | None = None

    def tick_cooldown(self) -> bool:
        """Advance one hero turn; True when the sprite may act."""
        if self.cooldown > 0:
            self.cooldown -= 1
        return self.cooldown == 0

    def spend_cooldown(self) -> None:
        self.cooldown = ZAP_COOLDOWN


def companion_to_dict(state: CompanionState) -> dict:
    return {
        "position": list(state.position),
        "cooldown": state.cooldown,
        "hint_level": state.hint_level,
        "hint_position": (
            list(state.hint_position)
            if state.hint_position is not None
            else None
        ),
    }


def _point(value: object, field: str) -> Point:
    if not (
        isinstance(value, list)
        and len(value) == 2
        and all(
            isinstance(v, int) and not isinstance(v, bool) for v in value
        )
    ):
        raise ValueError(f"companion {field} must be an [x, y] pair")
    return (value[0], value[1])


def companion_from_dict(data: object) -> CompanionState:
    """Strictly validate a saved companion; ValueError if corrupt.

    Bounds/grid agreement is the caller's check (it owns the grid);
    this validates shape and ranges only. A cooldown above the
    maximum is clamped rather than rejected, so a future cooldown
    change never invalidates older saves.
    """
    if not isinstance(data, dict):
        raise ValueError("companion must be an object")  # noqa: TRY004 - caller converts ValueError to SaveError
    position = _point(data.get("position"), "position")
    cooldown = data.get("cooldown", 0)
    if (
        not isinstance(cooldown, int)
        or isinstance(cooldown, bool)
        or cooldown < 0
    ):
        raise ValueError("companion cooldown must be a non-negative integer")
    hint_level = data.get("hint_level", 0)
    if (
        not isinstance(hint_level, int)
        or isinstance(hint_level, bool)
        or hint_level < 0
    ):
        raise ValueError("companion hint_level must be a non-negative integer")
    raw_hint = data.get("hint_position")
    hint_position = (
        None if raw_hint is None else _point(raw_hint, "hint_position")
    )
    return CompanionState(
        position=position,
        cooldown=min(cooldown, ZAP_COOLDOWN),
        hint_level=hint_level,
        hint_position=hint_position,
    )
