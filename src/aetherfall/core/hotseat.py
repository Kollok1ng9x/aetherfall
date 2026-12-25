"""Hotseat co-op turn order (pure rules, no pygame).

Two heroes share one floor and one keyboard. Player 1 acts, then
player 2, then the enemies act once — so a round is P1, P2, foes.
A fallen hero is skipped (their partner keeps playing solo) and the
run only ends when *both* heroes have fallen; descending revives a
fallen partner (see ``Game.descend``), so nobody spectates forever.

This module only decides *whose* action is next and how a round is
labelled. Movement, combat, inventories, and rendering stay in the
front end, which swaps its active-hero context to match. Single
player never consults this module: with one hero the classic
hero-then-enemies loop is byte-for-byte the old game.
"""

from __future__ import annotations

PLAYER_LABELS = ("P1", "P2")
# Distinct hero tints: P1 keeps the classic warm gold, P2 a cool
# cyan. Identity is never color alone — the board also labels each
# hero P1/P2 and rings the active one, and the HUD names the turn.
PLAYER_COLORS = ((240, 220, 120), (110, 220, 255))
# Fraction of max HP a fallen partner revives with on descend.
REVIVE_FRACTION = 0.25


def player_label(index: int) -> str:
    """``"P1"`` / ``"P2"`` for a hero index (clamped, never raises)."""
    return PLAYER_LABELS[max(0, min(index, len(PLAYER_LABELS) - 1))]


def living_indices(alive: list[bool]) -> list[int]:
    """Indices of heroes still standing, in turn order."""
    return [index for index, is_alive in enumerate(alive) if is_alive]


def first_living(alive: list[bool]) -> int | None:
    """Who opens a round: the first living hero, or None if all fell."""
    living = living_indices(alive)
    return living[0] if living else None


def next_after(active: int, alive: list[bool]) -> int | None:
    """Next hero to act after ``active`` within the same round.

    Returns the next living hero after ``active`` in turn order, or
    None when ``active`` was the last living hero of the round —
    meaning the enemy phase runs next and a fresh round opens with
    :func:`first_living`. A hero who fell mid-round is skipped, so
    with one hero standing every action is followed by foes, exactly
    like single player.
    """
    for index in range(active + 1, len(alive)):
        if alive[index]:
            return index
    return None


def party_defeated(alive: list[bool]) -> bool:
    """True only when every hero has fallen (both must die to lose)."""
    return bool(alive) and not any(alive)


def revive_hp(max_hp: int) -> int:
    """HP a fallen partner revives with on descend (at least 1)."""
    return max(1, round(max_hp * REVIVE_FRACTION))


def nearest_hero_index(
    enemy_position: tuple[int, int],
    hero_positions: list[tuple[int, int]],
    alive: list[bool],
) -> int | None:
    """Which living hero an enemy hunts: nearest, ties to P1.

    Deterministic (Manhattan distance, then turn order), so enemy
    behaviour never depends on spawn or iteration order. Dead heroes
    are never targeted; None means nobody is left to hunt.
    """
    best: int | None = None
    best_distance: int | None = None
    for index, position in enumerate(hero_positions):
        if index >= len(alive) or not alive[index]:
            continue
        distance = abs(enemy_position[0] - position[0]) + abs(
            enemy_position[1] - position[1]
        )
        if best_distance is None or distance < best_distance:
            best = index
            best_distance = distance
    return best
