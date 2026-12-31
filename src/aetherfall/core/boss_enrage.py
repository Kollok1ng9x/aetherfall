"""One-time boss enrage at half HP (the last-stand rage).

Every boss except the Rime Revenant flies into a rage the first
time it is left alive at half HP or less: +2 attack (melee and
ranged — every boss buff in this game covers both) and +1 defense
for the rest of the fight. The Revenant is the exception: its
gravefrost shell (core/bosses.py) already shatters at the same
threshold for the same +2 attack, so it has no second rage to fly
into.

This is distinct from the two escalations in
core/boss_mechanics.py: the HP phase transitions (at 2/3 and 1/3
HP) and the soft, time-based ``boss_enrage`` stacks that punish
stalling. The rage here is a single moment keyed to the boss's own
HP, announced in the log (localized) with a burst at the boss's
tile, and the enrage moment itself deals no damage.

Fairness rule: a telegraphed special already in flight completes
exactly as promised. If the threshold is crossed while a slam or
charge is wound up, gloom marks are laid, or a ranged aim is held,
the rage still *triggers* (flag set, log line shown — the moment
is never silent) but the stat buff is *deferred*: it lands at the
start of the boss's next mechanics turn, once nothing is in
flight, so the pending special resolves with the pre-rage numbers.
The enrage never clears a telegraph or a held aim itself.

Trigger rule: any HP loss that leaves the boss alive at half HP
or less counts — a melee blow, a bow shot, chain lightning, a
blast, thorns, or a damage-over-time tick at the start of the
boss's own turn. The caller checks from the same funnels as the
gravefrost check, including the status-tick funnel. A blow that
kills outright never triggers it — there is nothing left to rage.

The cadence alternative (+2 attack and a faster action cadence)
was audited and rejected: ``Fighter.speed`` drives no action
economy in this game — every enemy acts exactly once per enemy
phase and moves one step — so there is no clean cadence knob to
turn. The buff is attack/defense instead.

State lives on the boss ``Fighter`` (``boss_enrage_triggered``,
``boss_enrage_pending``) and is saved additively; the applied buff
is baked into attack/defense, so a loaded boss can neither
re-trigger nor double-apply.
"""

from __future__ import annotations

from aetherfall.core.bosses import FROST_REVENANT_KEY
from aetherfall.core.combat import Fighter

ENRAGE_ATTACK_BONUS = 2
ENRAGE_DEFENSE_BONUS = 1


def telegraph_in_flight(fighter: Fighter) -> bool:
    """Whether a promised attack is already wound up.

    A wound-up slam/charge, laid gloom marks, kindled ember
    zones, or a held ranged aim all resolve with the stats the
    boss had when they were readied.
    """
    return bool(
        fighter.boss_telegraph_kind
        or fighter.herald_marks
        or fighter.ember_marks
        or fighter.aiming
    )


def enrage_ready(fighter: Fighter) -> bool:
    """Whether ``fighter``'s half-HP rage should trigger now."""
    return (
        fighter.is_boss
        and fighter.is_alive
        and fighter.key != FROST_REVENANT_KEY
        and not fighter.boss_enrage_triggered
        and fighter.hp * 2 <= fighter.max_hp
    )


def _apply_buff(fighter: Fighter) -> None:
    fighter.attack += ENRAGE_ATTACK_BONUS
    if fighter.ranged_attack is not None:
        fighter.ranged_attack += ENRAGE_ATTACK_BONUS
    fighter.defense += ENRAGE_DEFENSE_BONUS


def trigger_enrage(fighter: Fighter) -> bool:
    """Fly into the rage once; True if it happened now.

    The flag is always set (so the moment can never repeat), but
    while a telegraphed special is in flight the buff is deferred
    (``boss_enrage_pending``) instead of applied, so the special
    resolves with the pre-rage numbers.
    """
    if not enrage_ready(fighter):
        return False
    fighter.boss_enrage_triggered = True
    if telegraph_in_flight(fighter):
        fighter.boss_enrage_pending = True
    else:
        _apply_buff(fighter)
    return True


def apply_pending_enrage(fighter: Fighter) -> bool:
    """Land a deferred rage buff once nothing is in flight.

    Called at the start of the boss's mechanics turn; True when
    the buff landed now. Never re-triggers and never applies
    twice: the pending flag is spent as the buff lands.
    """
    if (
        fighter.boss_enrage_pending
        and fighter.boss_enrage_triggered
        and fighter.is_alive
        and not telegraph_in_flight(fighter)
    ):
        fighter.boss_enrage_pending = False
        _apply_buff(fighter)
        return True
    return False
