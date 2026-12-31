"""The Sealed Vault: an optional risk/reward room with a guardian.

Headless placement rules, applied by the game layer late in floor
generation (after secrets) with their own RNG stream (level seed
+ 28), so a seed's layout and spawns are exactly what they were
before this feature — only wall mass nobody claimed can gain a
vault:

* From ``min_level`` (3), some non-boss floors seal one vault: a
  2x3 chamber carved into wall beside a room beyond the hero's
  spawn room, entered through a sealed door. The door tile stays
  ``WALL`` in the grid until the seal is broken, so field of view,
  ranged line of sight, and enemy pathfinding all treat it as
  solid with no special cases (the locked-door trick). The
  chamber's only floor neighbour outside itself is the room tile
  the door faces, so it is a dead end by construction: never a
  shortcut, and the stairs are never inside it — a run can ignore
  the vault completely and lose nothing but the gamble.
* The seal is wax and ward, not a lock: bumping the door breaks
  it (no key economy to disturb). The real price is inside — one
  **elite guardian** (front end spawn, always elite, never a
  boss) stands in the chamber with the chest.
* The chest holds above-tier loot, rolled once at placement from
  the same stream and stored in the save: a gear piece one tier
  band ahead of what the floor's own boss would pay (the boss
  chest's math, shifted one boss early — see
  ``core/leveling.py``), plus the boss chest's consumable pair
  and arrows. Stepping onto the chest claims it, exactly like
  the boss chest; the guardian is a threat, not a lock, so a
  fast hero can grab and run — under fire.
* Which floors roll a vault, where it sits, who guards it, and
  what the chest holds are all fixed at placement by the one
  stream, so a seed always seals the same vault.

Tuning lives in ``data/sealed_vault.json`` (one ``sealed_vault``
entry), mirroring ``data/elites.json``::

    {"sealed_vault": {"min_level": 3, "chance": 0.35,
                      "guardian_min_tier": 2}}
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.leveling import (
    ARMOR_TIERS,
    CHEST_ARROWS,
    CHEST_CONSUMABLES,
    WEAPON_TIERS,
    spear_substitute,
)
from aetherfall.core.map_gen import FLOOR, WALL, Grid, Room

Point = tuple[int, int]

# The front end places vaults on the level-seed + 28 stream and
# picks the guardian's template on + 29 (see main.py); +27 is the
# boss chest's loot stream, +26 the forge, +30 is unused.
VAULT_STREAM_OFFSET = 28
GUARDIAN_STREAM_OFFSET = 29

_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass(frozen=True)
class SealedVaultSettings:
    """Validated sealed-vault tuning from ``data/sealed_vault.json``."""

    min_level: int = 3
    chance: float = 0.35
    guardian_min_tier: int = 2


DEFAULT_SEALED_VAULT_SETTINGS = SealedVaultSettings()


def sealed_vault_settings_from_template(
    template: object,
) -> SealedVaultSettings:
    """Build settings from the ``sealed_vault`` data entry, safely.

    Missing or invalid fields fall back to the defaults field by
    field, so a hand-edited ``data/sealed_vault.json`` can tune
    vaults but never crash generation. ``chance`` is clamped to
    [0, 1].
    """
    if not isinstance(template, dict):
        return DEFAULT_SEALED_VAULT_SETTINGS

    def _int(key: str, fallback: int, minimum: int) -> int:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, int):
            return fallback
        return max(minimum, value)

    def _float(key: str, fallback: float) -> float:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return fallback
        return float(value)

    return SealedVaultSettings(
        min_level=_int(
            "min_level", DEFAULT_SEALED_VAULT_SETTINGS.min_level, 1
        ),
        chance=min(
            1.0,
            max(
                0.0,
                _float("chance", DEFAULT_SEALED_VAULT_SETTINGS.chance),
            ),
        ),
        guardian_min_tier=_int(
            "guardian_min_tier",
            DEFAULT_SEALED_VAULT_SETTINGS.guardian_min_tier,
            1,
        ),
    )


@dataclass
class SealedVault:
    """One sealed chamber, its door, guardian tile, and chest.

    ``chest``/``chest_opened`` deliberately match the renderer's
    chest-bearer protocol (see ``sprites.draw_chest``), so the
    vault chest draws exactly like the secret-room and boss
    chests. The loot fields are the boss chest's shape: rolled
    once at placement, stored in the save, never re-rolled.
    """

    door: Point  # sealed door; WALL in the grid until opened
    entry: Point  # the pre-existing room tile the door faces
    tiles: tuple[Point, ...]  # carved chamber floor (door excluded)
    chest: Point  # far-centre tile holding the chest
    guardian: Point  # far-corner tile the elite guardian spawns on
    gear_key: str  # the chest's above-tier gear piece
    consumables: tuple[str, ...] = CHEST_CONSUMABLES
    arrows: int = CHEST_ARROWS
    opened: bool = False  # seal broken; door tile flipped to FLOOR
    chest_opened: bool = False  # loot claimed


def _is_wall(grid: Grid, position: Point) -> bool:
    x, y = position
    return (
        0 <= y < len(grid)
        and 0 <= x < len(grid[y])
        and grid[y][x] == WALL
    )


def sealed_vault_candidates(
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
    wall — the dead-end guarantee in the module docstring. The
    same geometry as the secret room (``core/secret_rooms.py``):
    the vault is the secret room's loud, honest cousin.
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


def _roll_chest_loot(
    rng: random.Random, level: int
) -> tuple[str, tuple[str, ...], int]:
    """Above-tier chest contents, rolled on the placement stream.

    The gear band is the boss chest's, one boss early: where the
    boss of depth 5 pays base tier 1, a vault pays base tier 1
    from its first floor, and the band climbs one tier per five
    depths, with the same coin-flip chance of one tier more
    (capped at the top tier). Consumables and arrows match the
    boss chest's, so the vault is a small boss chest behind an
    elite instead of a boss.
    """
    base_tier = min(len(WEAPON_TIERS) - 1, (level - 1) // 5 + 1)
    tier_index = min(
        len(WEAPON_TIERS) - 1, base_tier + (1 if rng.random() < 0.5 else 0)
    )
    gear_key = rng.choice((WEAPON_TIERS, ARMOR_TIERS))[tier_index]
    # Loot is the placement stream's last roll, so the spear
    # substitution cannot move the vault's placement or guardian.
    gear_key = spear_substitute(gear_key, tier_index, rng)
    return gear_key, CHEST_CONSUMABLES, CHEST_ARROWS


def place_sealed_vault(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    level: int,
    occupied: set[Point] | frozenset[Point] = frozenset(),
    settings: SealedVaultSettings = DEFAULT_SEALED_VAULT_SETTINGS,
    boss_floor: bool = False,
) -> SealedVault | None:
    """Carve one sealed vault into ``grid``, or return None.

    Mutates the grid: chamber tiles become floor; the door tile
    stays wall until :func:`open_sealed_vault`. Boss floors and
    floors below ``min_level`` never seal one, and the stairs
    (in the last room, never carved into) cannot end up inside:
    the chamber is new floor in old wall, off a non-spawn room.
    The chance roll, candidate pick, guardian-corner pick, and
    loot rolls all come from the one stream in that order, so a
    seed/level always seals the same vault (or the same absence).
    """
    if boss_floor or level < settings.min_level or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= settings.chance:
        return None
    candidates = sealed_vault_candidates(grid, rooms, occupied=occupied)
    if not candidates:
        return None
    door, entry, tiles, chest = rng.choice(candidates)
    # Far row (tiles[3:]) minus the chest: the guardian's corners.
    corners = sorted(tile for tile in tiles[3:] if tile != chest)
    guardian = rng.choice(corners)
    gear_key, consumables, arrows = _roll_chest_loot(rng, level)
    for x, y in tiles:
        grid[y][x] = FLOOR
    return SealedVault(
        door=door,
        entry=entry,
        tiles=tiles,
        chest=chest,
        guardian=guardian,
        gear_key=gear_key,
        consumables=consumables,
        arrows=arrows,
    )


def open_sealed_vault(grid: Grid, vault: SealedVault) -> bool:
    """Break the seal: the door tile becomes floor. False if open."""
    if vault.opened:
        return False
    vault.opened = True
    grid[vault.door[1]][vault.door[0]] = FLOOR
    return True


def sealed_vault_at_door(
    vault: SealedVault | None, position: Point
) -> SealedVault | None:
    if vault is not None and vault.door == position:
        return vault
    return None


def sealed_vault_at_chest(
    vault: SealedVault | None, position: Point
) -> SealedVault | None:
    if (
        vault is not None
        and vault.chest == position
        and not vault.chest_opened
    ):
        return vault
    return None
