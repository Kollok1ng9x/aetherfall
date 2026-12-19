"""Smoke bombs: break ranged telegraphs for a few turns.

A smoke bomb is the answer to a held aim you cannot outrun: using
one clears every enemy's current aim/telegraph immediately, and
while the smoke lasts ranged enemies cannot acquire a new aim.
Melee is unaffected — a smoked archer that wants to hurt you must
close in and swing like everyone else, and the boss's ranged aim
is suppressed exactly like an archer's.

Turn counting (the contract ``Game`` implements): using a bomb
sets the remaining smoke to the item's ``smoke_turns`` (refreshing
an already-active smoke to that value, never stacking). The smoke
then covers that many enemy phases — the phase right after the
bomb is used counts as the first — and the counter decrements at
the *end* of each enemy phase, so with ``smoke_turns: 3`` the HUD
shows 2 remaining on the hero's next turn, then 1, and ranged
enemies may aim again in the enemy phase after it reaches 0.
Descending keeps the smoke (it clings to the hero); a stunned
hero's lost action still lets an enemy phase pass, so it ticks
down then too.

This module is headless: it resolves the data-file duration and
clears aims; ``main.Game`` owns the counter and turn flow.
"""

from __future__ import annotations

DEFAULT_SMOKE_TURNS = 3
MAX_SMOKE_TURNS = 10


def smoke_turns_from_template(template: dict | None) -> int:
    """Smoke duration from a data entry, clamped to a sane range.

    Missing/invalid values fall back to the default, so a
    hand-edited ``data/items.json`` can never make a smoke bomb
    that does nothing (0) or suppresses aim forever.
    """
    if not isinstance(template, dict):
        return DEFAULT_SMOKE_TURNS
    value = template.get("smoke_turns", DEFAULT_SMOKE_TURNS)
    if not isinstance(value, int) or isinstance(value, bool):
        return DEFAULT_SMOKE_TURNS
    return max(1, min(MAX_SMOKE_TURNS, value))


def clear_aims(enemies) -> list[str]:
    """Cancel every living enemy's held aim; return their names.

    Deterministic: names come back in the order enemies are given.
    Dead enemies hold no aim worth reporting.
    """
    cleared = []
    for enemy in enemies:
        if enemy.is_alive and enemy.aiming:
            enemy.aiming = False
            cleared.append(enemy.name)
    return cleared


def aim_suppressed(smoke_turns: int) -> bool:
    """True while smoke prevents ranged enemies acquiring aim."""
    return smoke_turns > 0
