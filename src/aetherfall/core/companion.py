"""The companions: the aether sprite and the moss pup.

Two companions can travel with the hero, never both at once;
the player picks one (or neither) in the companion choice
overlay (see ``Game.open_companion_choice`` in main.py). Both
follow the same safe-by-construction rules: they **cannot die
and cannot block** — no HP, enemies never target them, and
hero/enemies/items share their tiles freely (nothing in
movement, pathfinding, or combat reads their position). Both
**follow** one tile per hero turn toward the hero, staying
adjacent (Chebyshev distance 1) when they can, and reappear
beside the hero when left far behind. They differ in what they
do once they have followed:

- The **aether sprite** **zaps** the nearest visible enemy
  within range for ``ZAP_DAMAGE`` (1) once per ``ZAP_COOLDOWN``
  hero turns. The zap ignores defense (it is a flat 1, like a
  dart trap) and never inflicts a status. Target choice is
  deterministic: nearest by Manhattan distance from the sprite,
  then position, then name, then key — never spawn order, never
  RNG. When the zap is ready but no enemy is in range, it
  occasionally **hints** at the nearest explored healing potion
  still on the floor ("darts toward a Health Potion to the
  northeast"), at most once per item tile per floor. Only
  explored tiles are hinted, so the sprite never reveals unseen
  layout or loot; there is no gold economy on main yet, so
  potions are the fetch target (when a gold system merges, gold
  drops join the same hint).
- The **moss pup** never attacks. After a fight — at least one
  enemy defeated on this floor and none visible now — it
  **fetches** one supply, once per floor: a health potion when
  the hero carries fewer than ``FETCH_POTION_THRESHOLD``, else
  a bundle of ``FETCH_ARROW_BUNDLE`` arrows when the hero
  carries fewer than ``FETCH_ARROW_THRESHOLD``, else nothing
  (a well-stocked hero is never spammed). The choice is the
  pure ``fetch_supply`` rule below: no RNG anywhere.

A **beastmaster** (see ``core/beastmaster.py``) can train the
travelling companion for the rest of the run: the training is
recorded per kind in ``CompanionState.empowered_kind`` — a
trained sprite's zap deals ``ZAP_DAMAGE + ZAP_EMPOWER_BONUS``,
and a trained pup's fetch also restores ``FETCH_HEAL`` of the
hero's health on delivery. The field is saved additively;
older saves load untrained.

The companion is on by default and toggleable (a persisted
preference, like lighting); toggling off dismisses it entirely
— no zap, no hint, no fetch, no drawing — so a run with it off
plays exactly as before the companion existed. The chosen kind
is likewise a persisted preference, and it is also run state:
it is saved additively in the run save, so a saved run keeps
the companion it was saved with. Position/cooldown/hint memory
are run state, saved additively; older saves load with a fresh
sprite beside the hero. Generation, spawns, and seeds never
read any of it.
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
PUP_NAME = "Moss Pup"
# The pup's shapes-renderer glyph, distinct like the sprite's.
PUP_GLYPH = "&"
# The companions the player can choose between (exactly one at a
# time). "sprite" is the default and the pre-choice behaviour.
COMPANION_KINDS = ("sprite", "pup")
DEFAULT_COMPANION_KIND = "sprite"
ZAP_DAMAGE = 1
# A beastmaster-trained sprite zaps harder: its zap deals
# ZAP_DAMAGE + ZAP_EMPOWER_BONUS for the rest of the run.
ZAP_EMPOWER_BONUS = 1
ZAP_RANGE = 4  # Manhattan tiles from the sprite
ZAP_COOLDOWN = 6  # hero turns between zaps/hints/fetches
# The pup fetches a health potion when the hero carries fewer
# than this many, else arrows when the hero carries fewer than
# the arrow threshold, else nothing. The bundle matches the
# campfire fletch yield, so a fetch is worth having, not hoarding.
FETCH_POTION_THRESHOLD = 2
FETCH_ARROW_THRESHOLD = 8
FETCH_ARROW_BUNDLE = 6
# A beastmaster-trained pup's fetch also restores this much of
# the hero's health on delivery (never above max HP).
FETCH_HEAL = 3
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


def normalize_companion_kind(value: object) -> str:
    """A valid companion kind; anything unknown means the sprite.

    Used for constructor arguments and the persisted preference,
    where a hand-edited or future value must never break the
    game. (The run save is stricter: see Game.from_save_data.)
    """
    return value if value in COMPANION_KINDS else DEFAULT_COMPANION_KIND


def fetch_supply(potions: int, arrows: int) -> str | None:
    """What the moss pup fetches, from carried supply counts.

    A health potion when the hero carries fewer than
    ``FETCH_POTION_THRESHOLD`` (survival first), else arrows
    when the hero carries fewer than ``FETCH_ARROW_THRESHOLD``,
    else None — a well-stocked hero is brought nothing. Pure
    and deterministic: the pup never rolls dice.
    """
    if potions < FETCH_POTION_THRESHOLD:
        return "health_potion"
    if arrows < FETCH_ARROW_THRESHOLD:
        return "arrows"
    return None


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
    """Run state for the companion; saved additively (see below)."""

    position: Point = (0, 0)
    # Hero turns until the next zap/hint/fetch; 0 means ready.
    cooldown: int = 0
    # Last hinted item tile + floor, so one potion is hinted at
    # most once per floor (a new floor may hint again).
    hint_level: int = 0
    hint_position: Point | None = None
    # Floor level of the pup's last fetch (0 = never); the pup
    # fetches at most once per floor. Sprite runs never set it.
    fetch_level: int = 0
    # The companion kind the beastmaster has trained this run
    # ("" = none trained). The boost is per kind: a trained
    # sprite zaps harder, a trained pup's fetch also heals;
    # swapping to the other kind leaves it untrained.
    empowered_kind: str = ""

    def tick_cooldown(self) -> bool:
        """Advance one hero turn; True when the sprite may act."""
        if self.cooldown > 0:
            self.cooldown -= 1
        return self.cooldown == 0

    def spend_cooldown(self) -> None:
        self.cooldown = ZAP_COOLDOWN


def companion_to_dict(state: CompanionState) -> dict:
    data = {
        "position": list(state.position),
        "cooldown": state.cooldown,
        "hint_level": state.hint_level,
        "hint_position": (
            list(state.hint_position)
            if state.hint_position is not None
            else None
        ),
    }
    # Additive: the fetch marker is written only once the pup
    # has fetched, so a sprite run's save keeps its old shape.
    if state.fetch_level > 0:
        data["fetch_level"] = state.fetch_level
    # Additive: the beastmaster's training is written only once
    # a companion has been trained, so an untrained run's save
    # keeps its old shape.
    if state.empowered_kind:
        data["empowered_kind"] = state.empowered_kind
    return data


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
    fetch_level = data.get("fetch_level", 0)
    if (
        not isinstance(fetch_level, int)
        or isinstance(fetch_level, bool)
        or fetch_level < 0
    ):
        raise ValueError(
            "companion fetch_level must be a non-negative integer"
        )
    empowered_kind = data.get("empowered_kind", "")
    if empowered_kind not in ("", *COMPANION_KINDS):
        raise ValueError(
            "companion empowered_kind must be a companion kind or empty"
        )
    return CompanionState(
        position=position,
        cooldown=min(cooldown, ZAP_COOLDOWN),
        hint_level=hint_level,
        hint_position=hint_position,
        fetch_level=fetch_level,
        empowered_kind=empowered_kind,
    )
