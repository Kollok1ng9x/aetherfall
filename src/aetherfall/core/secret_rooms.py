"""Secret rooms behind a fake wall, with a treasure cache or mimic.

Headless placement rules, applied by the game layer *after* every
spawn (enemies/items/traps/shrines/doors/pillars/vault/decor) with
their own RNG stream (level seed + 16), so a seed's layout and
spawns are exactly what they were before this feature — only wall
mass nobody claimed gains a hidden room:

* From level 2, some floors hide one secret room: a 2x3 chamber
  carved into wall beside a room beyond the hero's spawn room,
  entered through a fake wall tile (the "secret door"). The door
  tile stays ``WALL`` in the grid until opened, so field of view,
  ranged line of sight, and enemy pathfinding all treat it as
  solid with no special cases (the locked-door trick). The
  chamber's only floor neighbour outside itself is the room tile
  the door faces, so it is a dead end by construction: never a
  shortcut, and never finding it cannot disconnect the stairs.
* Discovery is by hand, never by marker: bumping the fake wall
  (walking into it) reveals and opens it, and inspecting (the
  inspect overlay key) while standing beside it reveals the
  cracks for free so the next bump opens it. A one-time draft
  clue when the hero first stands beside it says a secret is
  near without naming the tile. Until revealed, nothing draws
  the door, the chamber, or the chest — no minimap marker, no
  glow, no log line at generation.
* The chest at the chamber's far end is the risk/reward: most
  hold a treasure cache (bonus consumables, better than the open
  vault's because searching costs effort), but some are mimics
  that wake when bumped open and fight for the loot they guard.
  Which one a floor rolled is fixed at placement by the same
  stream, so a seed always hides the same secret.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import FLOOR, WALL, Grid, Room

Point = tuple[int, int]

# Secret rooms start appearing on this dungeon level.
SECRET_MIN_LEVEL = 2
# Chance a qualifying floor hides one (candidate permitting).
SECRET_CHANCE = 0.55
# Chance the chest is a mimic instead of a cache.
MIMIC_CHANCE = 0.35

_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass
class SecretRoom:
    """One hidden chamber, its fake-wall door, and its chest."""

    door: Point  # fake wall; WALL in the grid until opened
    entry: Point  # the pre-existing room tile the door faces
    tiles: tuple[Point, ...]  # carved chamber floor (door excluded)
    chest: Point  # far-centre tile holding the chest
    mimic: bool = False  # the chest wakes and fights when opened
    revealed: bool = False  # cracks found (inspect or bump)
    opened: bool = False  # door tile flipped to FLOOR
    chest_opened: bool = False  # cache claimed / mimic woken
    hinted: bool = False  # the one-time draft clue was logged


def _is_wall(grid: Grid, position: Point) -> bool:
    x, y = position
    return (
        0 <= y < len(grid)
        and 0 <= x < len(grid[y])
        and grid[y][x] == WALL
    )


def secret_candidates(
    grid: Grid,
    rooms: list[Room],
    *,
    occupied: set[Point] | frozenset[Point] = frozenset(),
) -> list[tuple[Point, Point, tuple[Point, ...], Point]]:
    """Every legal (door, entry, chamber tiles, chest), sorted.

    The door faces a room beyond the hero's spawn room; the 2x3
    chamber behind it (two rows of three, chest at the far
    centre) and the door are all wall now, keep a one-tile grid
    margin, claim no ``occupied`` tile, and every neighbour of
    door/chamber except the entry tile and the chamber itself is
    wall — the dead-end guarantee in the module docstring.
    """
    height = len(grid)
    width = len(grid[0]) if grid else 0
    candidates: set[tuple[Point, Point, tuple[Point, ...], Point]] = set()
    for room in rooms[1:]:
        room_tiles = {
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if grid[y][x] == FLOOR
        }
        for entry in room_tiles:
            for dx, dy in _DIRECTIONS:
                door = (entry[0] + dx, entry[1] + dy)
                perp = (dy, dx)
                tiles = tuple(
                    (
                        door[0] + dx * depth + perp[0] * side,
                        door[1] + dy * depth + perp[1] * side,
                    )
                    for depth in (1, 2)
                    for side in (-1, 0, 1)
                )
                chest = (door[0] + dx * 2, door[1] + dy * 2)
                block = {door, *tiles}
                if block & occupied:
                    continue
                if not all(_is_wall(grid, tile) for tile in block):
                    continue
                if not all(
                    1 <= tile[0] < width - 1
                    and 1 <= tile[1] < height - 1
                    for tile in tiles
                ):
                    continue
                external = {
                    (x + ndx, y + ndy)
                    for x, y in block
                    for ndx, ndy in _DIRECTIONS
                } - block - {entry}
                if all(_is_wall(grid, tile) for tile in external):
                    candidates.add((door, entry, tiles, chest))
    return sorted(candidates)


def place_secret_room(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
    occupied: set[Point] | frozenset[Point] = frozenset(),
) -> SecretRoom | None:
    """Carve one secret chamber into ``grid``, or return None.

    Mutates the grid: chamber tiles become floor; the door tile
    stays wall until :func:`open_secret_door`. The chance roll,
    the candidate pick, and the mimic roll all come from the one
    stream in that order, so a seed/level always hides the same
    secret (or the same absence).
    """
    if level < SECRET_MIN_LEVEL or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= SECRET_CHANCE:
        return None
    candidates = secret_candidates(grid, rooms, occupied=occupied)
    if not candidates:
        return None
    door, entry, tiles, chest = rng.choice(candidates)
    mimic = rng.random() < MIMIC_CHANCE
    for x, y in tiles:
        grid[y][x] = FLOOR
    return SecretRoom(
        door=door, entry=entry, tiles=tiles, chest=chest, mimic=mimic
    )


def reveal_secret(secret: SecretRoom) -> bool:
    """Mark the fake wall found. False if it was already known."""
    if secret.revealed:
        return False
    secret.revealed = True
    return True


def open_secret_door(grid: Grid, secret: SecretRoom) -> bool:
    """Open the fake wall: its tile becomes floor. False if open."""
    if secret.opened:
        return False
    secret.revealed = True
    secret.opened = True
    grid[secret.door[1]][secret.door[0]] = FLOOR
    return True


def secret_at_door(
    secrets: list[SecretRoom], position: Point
) -> SecretRoom | None:
    for secret in secrets:
        if secret.door == position:
            return secret
    return None


def secret_at_chest(
    secrets: list[SecretRoom], position: Point
) -> SecretRoom | None:
    for secret in secrets:
        if secret.chest == position and not secret.chest_opened:
            return secret
    return None


def cache_loot_keys(level: int) -> tuple[str, str]:
    """The two consumables a real cache holds, by depth.

    Better than the open vault's single non-healing item: the
    search is the price, so the cache may heal. The second item
    rotates through escape/utility consumables as depth grows.
    """
    main = "elixir_of_vigor" if level >= 6 else "greater_health_potion"
    second = (
        "arrows"
        if level < 3
        else "stun_bomb"
        if level < 5
        else "blink_scroll"
        if level < 7
        else "frost_bomb"
    )
    return main, second


def mimic_stats(level: int, hp_bonus: int, attack_bonus: int) -> dict:
    """Mimic combat numbers, scaled like a tier-2/3 enemy.

    Tough enough that waking one at low HP is a real decision,
    never boss-like: it guards one cache, not the stairs.
    """
    hp = 18 + hp_bonus
    return {
        "name": "Mimic",
        "hp": hp,
        "max_hp": hp,
        "attack": 6 + attack_bonus,
        "defense": 1,
        "speed": 9,
        "color": (200, 150, 70),
    }
