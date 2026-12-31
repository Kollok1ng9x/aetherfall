"""Boss-specific mechanics beyond the shared stair-ward rules.

The five fifth-level bosses rotate by ``boss_cycle`` (Aether
Warden, Pyre Tyrant, Rime Revenant, Gloom Herald — the Herald's
gloom marks live in core/gloom_herald.py — and the Embermancer,
defined in code in core/embermancer.py, whose ember zones live
there too). The Warden poisons from range
and the Tyrant stuns up close; the Revenant is the long-range freezer
(range 7, lighter shot) with one extra, fully telegraphed trick:

* **Gravefrost shell** — the first time the Revenant is left alive at
  half HP or less, its ice shell shatters. Poison is shed, it is
  steadied against the next stun/freeze for two turns, any held aim
  is cancelled (so the phase never converts a telegraph into a
  surprise shot), and its attack and ranged attack each rise by 2
  for the rest of the fight. It happens exactly once: the
  ``boss_phase_triggered`` flag is saved with the fighter, so a
  save/load can neither re-trigger nor lose the phase. A blow that
  kills outright never triggers it — there is no shell left to
  shatter. The inspect overlay states the rule before it happens
  and the log names it when it does, so it is never a silent number
  change.
"""

from __future__ import annotations

from aetherfall.core.combat import Fighter

FROST_REVENANT_KEY = "frost_revenant"

# Gravefrost tuning: conservative first values. The +2s bring the
# phase-two Revenant roughly level with the other bosses' late-fight
# pressure without out-hitting the Tyrant's melee.
GRAVEFROST_ATTACK_BONUS = 2
GRAVEFROST_STEADY_TURNS = 2


def gravefrost_ready(fighter: Fighter) -> bool:
    """Whether ``fighter``'s gravefrost shell should shatter now."""
    return (
        fighter.key == FROST_REVENANT_KEY
        and fighter.is_boss
        and fighter.is_alive
        and not fighter.boss_phase_triggered
        and fighter.hp * 2 <= fighter.max_hp
    )


def trigger_gravefrost(fighter: Fighter) -> bool:
    """Shatter the Revenant's shell once; True if it happened now.

    Poison is shed (the shell takes it with it); a held stun/freeze
    is *not* cleared — instead the Revenant is steadied so the next
    one cannot take hold, which keeps a well-timed bomb meaningful.
    Held aim is cancelled, so the hero always gets a fresh telegraph
    before the stronger shot can fire.
    """
    if not gravefrost_ready(fighter):
        return False
    fighter.boss_phase_triggered = True
    fighter.attack += GRAVEFROST_ATTACK_BONUS
    if fighter.ranged_attack is not None:
        fighter.ranged_attack += GRAVEFROST_ATTACK_BONUS
    fighter.statuses = [
        status for status in fighter.statuses if status.key != "poison"
    ]
    fighter.stun_immunity = max(
        fighter.stun_immunity, GRAVEFROST_STEADY_TURNS
    )
    fighter.aiming = False
    return True
