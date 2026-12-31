"""Data-driven status effects (poison, regeneration, stun, frozen).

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
* Four fields carry game-layer mechanics instead of tick effects:
  ``foes_half_pace`` (adrenaline) makes the afflicted hero's foes act
  only every other hero turn — the game's speed model is relative
  action cadence, and this is its status-driven form —
  ``defense_delta`` (fatigue, negative) folds into the hero's derived
  defense modifier, ``reflect_damage`` (thorns) is the flat
  damage a melee attacker takes back, resolved in
  :func:`aetherfall.core.combat.resolve_attack` beside the affix
  thorns, and ``attack_delta`` (weakened, negative) folds into the
  fighter's effective attack (see :func:`status_attack_delta`). All
  four ride the status so they save, tick, refresh, and expire
  exactly like every other status.
* Poison damage ignores defense and regeneration never exceeds max HP.
  If a tick defeats the fighter, later statuses do not tick and the
  fighter does not act that turn.
* Turn-skipping effects (``skips_turn``: stun, frozen) are not
  decremented by :func:`tick_statuses`. After regeneration/poison
  tick, the game layer calls :func:`consume_stun`; the victim loses
  exactly that action per remaining turn. Recovering grants one turn
  of immunity to turn-skipping effects, so repeated applications
  cannot lock a fighter out forever: skip, one free action, then a
  skip may land again.
* Frozen also has ``breaks_on_damage``: any damage that reaches the
  victim (a weapon hit, a trap, or a poison tick) shatters the ice
  early and grants the same one turn of immunity. Order within a
  turn is therefore regeneration, then poison (which may break
  frozen), then the turn-skip is consumed only if still active.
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
    skips_turn: bool = False
    breaks_on_damage: bool = False
    # Game-layer mechanics carried by the status (see module
    # docstring): adrenaline's half-pace foes, fatigue's defense cut,
    # thorns' flat melee reflection, weakened's attack cut.
    foes_half_pace: bool = False
    defense_delta: int = 0
    reflect_damage: int = 0
    attack_delta: int = 0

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
        skips_turn=bool(template.get("skips_turn", False)),
        breaks_on_damage=bool(template.get("breaks_on_damage", False)),
        foes_half_pace=bool(template.get("foes_half_pace", False)),
        defense_delta=int(template.get("defense_delta", 0)),
        reflect_damage=int(template.get("reflect_damage", 0)),
        attack_delta=int(template.get("attack_delta", 0)),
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
    if getattr(fighter, "warded", False):
        # Ward charm (core/consumables.py): every status is turned
        # aside, healing ones included — the tradeoff is the point.
        return f"The ward turns aside the {template.name.lower()}!"
    if template.skips_turn and getattr(fighter, "stun_immunity", 0) > 0:
        return f"{fighter.name} shakes off the {template.name.lower()}!"
    existing = get_status(fighter, template.key)
    if existing is None:
        fighter.statuses.append(template.copy())
        if template.skips_turn:
            adjective = {"stun": "stunned"}.get(
                template.key, template.name.lower()
            )
            return f"{fighter.name} is {adjective}!"
        if template.healing_per_turn > 0 and template.damage_per_turn == 0:
            return f"{fighter.name} gains {template.name.lower()}!"
        # Most status names take a plain "-ed" ("poison" ->
        # "poisoned"); a name that already ends in "-ed" names its
        # own adjective instead.
        adjective = {"weakened": "weakened"}.get(
            template.key, f"{template.name.lower()}ed"
        )
        return f"{fighter.name} is {adjective}!"
    existing.damage_per_turn = max(
        existing.damage_per_turn, template.damage_per_turn
    )
    existing.healing_per_turn = max(
        existing.healing_per_turn, template.healing_per_turn
    )
    existing.skips_turn = existing.skips_turn or template.skips_turn
    existing.breaks_on_damage = (
        existing.breaks_on_damage or template.breaks_on_damage
    )
    existing.foes_half_pace = (
        existing.foes_half_pace or template.foes_half_pace
    )
    existing.reflect_damage = max(
        existing.reflect_damage, template.reflect_damage
    )
    if template.defense_delta != 0:
        # A refresh reasserts the template's delta; it never stacks.
        existing.defense_delta = template.defense_delta
    if template.attack_delta != 0:
        # A refresh reasserts the template's delta; it never stacks.
        existing.attack_delta = template.attack_delta
    existing.turns_remaining = max(
        existing.turns_remaining, template.turns_remaining
    )
    return f"{fighter.name}'s {template.name.lower()} is refreshed!"


def status_reflect_damage(fighter: Fighter) -> int:
    """Flat damage ``fighter``'s statuses reflect to a melee attacker.

    The strongest active reflect wins; reflects never stack across
    statuses (reapplying thorns refreshes it instead — see
    :func:`apply_status`). Gear reflects (thorned armor, the Briar
    Amulet, a thorn relic) are separate sources and *do* stack with
    this one, exactly as they stack with each other. Resolution
    lives in :func:`aetherfall.core.combat.resolve_attack`: a flat
    HP subtraction like the affix thorns, so defense and shield
    pools do not blunt it — and because reflected damage is never
    itself an attack, it can never trigger thorns in return.
    """
    return max(
        (status.reflect_damage for status in fighter.statuses),
        default=0,
    )


def status_attack_delta(fighter: Fighter) -> int:
    """Net attack shift ``fighter``'s statuses impose (weakened: -2).

    Folded into :attr:`aetherfall.core.combat.Fighter.effective_attack`,
    so a weakened fighter — hero or foe — hits softer with melee
    attacks for exactly as long as the status rides them. Deltas
    from *different* statuses would add; reapplying the same status
    never stacks (see :func:`apply_status`, which reasserts the
    template's delta on refresh, exactly like ``defense_delta``).
    """
    return sum(status.attack_delta for status in fighter.statuses)


def is_stunned(fighter: Fighter) -> bool:
    """True while a turn-skipping status (stun) is active."""
    return any(status.skips_turn for status in fighter.statuses)


def consume_stun(fighter: Fighter) -> bool:
    """Spend one stunned action. Returns True if the fighter was stunned.

    Call after :func:`tick_statuses` so regeneration and poison resolve
    first. When the last stunned turn is spent the fighter gains one
    turn of stun immunity (see module docstring), preventing lockouts.
    """
    if not fighter.is_alive:
        return False
    for status in list(fighter.statuses):
        if not status.skips_turn:
            continue
        status.turns_remaining -= 1
        if status.turns_remaining <= 0:
            fighter.statuses.remove(status)
            fighter.stun_immunity = max(fighter.stun_immunity, 1)
        return True
    return False


def break_on_damage(fighter: Fighter) -> list[str]:
    """Shatter damage-breaking statuses (frozen) after damage lands.

    Callers invoke this only when damage actually reached the fighter
    and it survived. Breaking grants one turn of immunity to
    turn-skipping effects, mirroring stun recovery, so the freed
    fighter cannot be immediately re-frozen before acting.
    """
    messages: list[str] = []
    for status in list(fighter.statuses):
        if not status.breaks_on_damage:
            continue
        fighter.statuses.remove(status)
        fighter.stun_immunity = max(fighter.stun_immunity, 1)
        messages.append(
            f"The {status.name.lower()} ice on {fighter.name} shatters!"
            if status.key == "frozen"
            else f"{fighter.name} breaks free of the {status.name.lower()}!"
        )
    return messages


def negative_statuses(fighter: Fighter) -> list[StatusEffect]:
    """Active harmful statuses: damaging or turn-skipping ones.

    Regeneration (healing, never harmful) is not negative, so a ward
    that clears negative statuses never strips the hero's healing.
    """
    return [
        status
        for status in fighter.statuses
        if status.damage_per_turn > 0 or status.skips_turn
    ]


def cure_negative_statuses(fighter: Fighter) -> list[str]:
    """Remove every negative status; return their names, in order."""
    cured = [status.name for status in negative_statuses(fighter)]
    if cured:
        fighter.statuses = [
            status
            for status in fighter.statuses
            if not (status.damage_per_turn > 0 or status.skips_turn)
        ]
    return cured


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
    # Stun is consumed separately (consume_stun) after these ticks, so
    # it is carried through untouched here.
    carried = [status for status in fighter.statuses if status.skips_turn]
    ordered = sorted(
        (status for status in fighter.statuses if not status.skips_turn),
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
            if fighter.is_alive and damage > 0:
                messages.extend(break_on_damage(fighter))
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
    # A poison tick may have shattered a carried frozen status;
    # only carry turn-skips that are still active on the fighter.
    fighter.statuses = remaining + [
        status for status in carried if status in fighter.statuses
    ]
    if fighter.is_alive and fighter.stun_immunity > 0:
        fighter.stun_immunity -= 1
    return messages
