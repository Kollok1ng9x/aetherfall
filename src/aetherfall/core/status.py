"""Data-driven status effects (poison, regeneration).

A status definition lives in ``data/status_effects.json``. The front end
turns a definition into a :class:`StatusEffect` template; applying it copies
that template onto a fighter, so the remaining duration can tick down
without mutating the shared definition.

Rules are intentionally small and predictable:

* Reapplying the same status refreshes it instead of stacking. The longer
  remaining duration and the stronger damage/healing-per-turn win.
* A status ticks at the start of the afflicted combatant's turn. The game
  layer decides exactly when that is for the hero and for enemies.
* Healing effects tick before damaging effects. Regeneration can therefore
  keep a poisoned fighter alive, after which poison may still kill them.
* Poison damage ignores defense and regeneration never exceeds max HP.
  If a tick defeats the fighter, later statuses do not tick and the
  fighter does not act that turn.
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
    healing_per_turn: int = 0

    def copy(self) -> StatusEffect:
        return replace(self)


def status_from_template(key: str, template: dict) -> StatusEffect:
    """Build a status template from a ``data/status_effects.json`` entry."""
    return StatusEffect(
        key=key,
        name=template["name"],
        damage_per_turn=int(template.get("damage_per_turn", 0)),
        turns_remaining=int(template["duration"]),
        healing_per_turn=int(template.get("healing_per_turn", 0)),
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
        if template.healing_per_turn > 0 and template.damage_per_turn == 0:
            return f"{fighter.name} gains {template.name.lower()}!"
        return f"{fighter.name} is {template.name.lower()}ed!"
    existing.damage_per_turn = max(
        existing.damage_per_turn, template.damage_per_turn
    )
    existing.healing_per_turn = max(
        existing.healing_per_turn, template.healing_per_turn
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

    Healing effects tick before damaging effects, preserving application
    order within each group. Statuses whose duration reaches zero are
    removed after that turn's effect, so a duration-3 poison ticks exactly
    three times and duration-5 regeneration heals five times.
    """
    messages: list[str] = []
    if not fighter.is_alive:
        return messages
    ordered = sorted(
        fighter.statuses,
        key=lambda status: status.damage_per_turn > 0,
    )
    remaining: list[StatusEffect] = []
    for index, status in enumerate(ordered):
        if status.healing_per_turn > 0:
            healed = min(status.healing_per_turn, fighter.max_hp - fighter.hp)
            fighter.hp += healed
            if healed:
                messages.append(
                    f"{status.name} restores {healed} HP to {fighter.name}."
                )
            else:
                messages.append(
                    f"{status.name} mends {fighter.name}, "
                    "but HP is already full."
                )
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
            remaining.extend(ordered[index + 1 :])
            break
        if status.turns_remaining > 0:
            remaining.append(status)
        else:
            messages.append(f"The {status.name.lower()} wears off {fighter.name}.")
    fighter.statuses = remaining
    return messages
