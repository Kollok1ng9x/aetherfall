"""Data-driven status effects (currently poison).

A status definition lives in ``data/status_effects.json``. The front end
turns a definition into a :class:`StatusEffect` template; applying it copies
that template onto a fighter, so the remaining duration can tick down
without mutating the shared definition.

Rules are intentionally small and predictable:

* Reapplying the same status refreshes it instead of stacking. The longer
  remaining duration and the stronger damage-per-turn win.
* A status ticks at the start of the afflicted combatant's turn. The game
  layer decides exactly when that is for the hero and for enemies.
* Poison damage ignores defense. If a tick defeats the fighter, later
  statuses do not tick and the fighter does not act that turn.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aetherfall.core.combat import Fighter


@dataclass
class StatusEffect:
    """One active (or template) status effect."""

    key: str
    name: str
    damage_per_turn: int
    turns_remaining: int

    def copy(self) -> StatusEffect:
        return replace(self)


def status_from_template(key: str, template: dict) -> StatusEffect:
    """Build a status template from a ``data/status_effects.json`` entry."""
    return StatusEffect(
        key=key,
        name=template["name"],
        damage_per_turn=int(template["damage_per_turn"]),
        turns_remaining=int(template["duration"]),
    )


def get_status(fighter: Fighter, key: str) -> StatusEffect | None:
    """Return ``fighter``'s active status with ``key``, if any."""
    for status in fighter.statuses:
        if status.key == key:
            return status
    return None


def has_status(fighter: Fighter, key: str) -> bool:
    return get_status(fighter, key) is not None


def apply_status(fighter: Fighter, template: StatusEffect) -> str | None:
    """Apply or refresh ``template`` on ``fighter``.

    Returns a log message, or ``None`` when the fighter is already defeated
    (a killing blow should not also poison the corpse).
    """
    if not fighter.is_alive:
        return None
    existing = get_status(fighter, template.key)
    if existing is None:
        fighter.statuses.append(template.copy())
        return f"{fighter.name} is {template.name.lower()}ed!"
    existing.damage_per_turn = max(
        existing.damage_per_turn, template.damage_per_turn
    )
    existing.turns_remaining = max(
        existing.turns_remaining, template.turns_remaining
    )
    return f"{fighter.name}'s {template.name.lower()} is refreshed!"


def cure_status(fighter: Fighter, key: str) -> bool:
    """Remove one status by key. Returns True if one was removed."""
    before = len(fighter.statuses)
    fighter.statuses = [status for status in fighter.statuses if status.key != key]
    return len(fighter.statuses) != before


def tick_statuses(fighter: Fighter) -> list[str]:
    """Tick every active status once and return log messages.

    Statuses whose duration reaches zero are removed after dealing that
    turn's damage, so a duration-3 poison ticks exactly three times.
    """
    messages: list[str] = []
    if not fighter.is_alive:
        return messages
    remaining: list[StatusEffect] = []
    for index, status in enumerate(fighter.statuses):
        if status.damage_per_turn > 0:
            damage = min(status.damage_per_turn, fighter.hp)
            fighter.hp -= damage
            messages.append(
                f"{status.name} burns {fighter.name} for {damage} damage."
            )
        status.turns_remaining -= 1
        if not fighter.is_alive:
            messages.append(f"{fighter.name} succumbs to {status.name.lower()}!")
            # Keep unexpired statuses on the body for save/load fidelity,
            # but do not tick anything else this turn.
            if status.turns_remaining > 0:
                remaining.append(status)
            remaining.extend(fighter.statuses[index + 1 :])
            break
        if status.turns_remaining > 0:
            remaining.append(status)
        else:
            messages.append(f"The {status.name.lower()} wears off {fighter.name}.")
    fighter.statuses = remaining
    return messages
