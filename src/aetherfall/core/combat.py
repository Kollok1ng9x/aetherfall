"""Turn-based combat resolution."""

from __future__ import annotations

from dataclasses import dataclass, field

from aetherfall.core.status import StatusEffect, apply_status, break_on_damage


@dataclass
class Fighter:
    """A combatant: the player or an enemy loaded from data/enemies.json."""

    name: str
    hp: int
    max_hp: int
    attack: int
    defense: int
    speed: int
    position: tuple[int, int] = (0, 0)
    color: tuple[int, int, int] = (255, 255, 255)
    # Stable data-file key for enemies ("skeleton_archer"); empty for hero.
    key: str = ""
    # Ranged profile: range 0 means melee-only. ``ranged_attack`` falls
    # back to the melee ``attack`` value when not set in the data file.
    ranged_range: int = 0
    ranged_attack: int | None = None
    # Status template applied by this fighter's successful attacks
    # (for example a slime's poison), plus statuses currently afflicting it.
    inflicts_status: StatusEffect | None = None
    statuses: list[StatusEffect] = field(default_factory=list)
    # Ranged telegraph: an archer spends one turn aiming (visible to the
    # player) before it may fire, so the shot can be answered.
    aiming: bool = False
    # Alarm-trap alert: turns left hunting the hero beyond aggro range.
    alerted_turns: int = 0
    # Bosses guard the stairs on every fifth level; identity is saved so
    # stair blocking and the one-time reward survive save/load.
    is_boss: bool = False
    # Elite variant (see core/elites.py): scaled stats, prefixed name,
    # star marker, and a guaranteed drop. ``elite_drop`` names the item
    # key dropped on death; ``elite_drop_claimed`` makes the drop
    # exactly-once across save/load. A fighter is never both boss and
    # elite.
    is_elite: bool = False
    elite_drop: str = ""
    elite_drop_claimed: bool = False
    # Elite affix (see core/elites.py): key/marker for naming and the
    # shape badge, plus the mechanical parameters snapshotted at
    # spawn (all zero for plain elites and everyone else).
    # ``affix_fuse`` > 0 means an explosive corpse is primed and will
    # burst when the fuse reaches 0; ``affix_primed_turn`` is the
    # turn it was primed, so the fuse only ticks on later player
    # turns (the hero always gets a chance to move clear).
    elite_affix: str = ""
    affix_marker: str = ""
    affix_drain_fraction: float = 0.0
    affix_thorns_damage: int = 0
    affix_extra_steps: int = 0
    affix_blast_damage: int = 0
    affix_blast_radius: int = 0
    affix_fuse_turns: int = 0
    affix_fuse: int = 0
    affix_primed_turn: int = 0
    # Turns of stun immunity left after recovering from stun; prevents
    # repeated stuns from locking a fighter out of the game.
    stun_immunity: int = 0
    # Equipped armor (one slot): bonus added to base defense.
    armor_bonus: int = 0
    armor_key: str = ""
    armor_name: str = ""
    # Equipped melee weapon (one slot): bonus added to base attack for
    # melee only; ranged damage values are passed explicitly and never
    # include it.
    weapon_bonus: int = 0
    weapon_key: str = ""
    weapon_name: str = ""

    @property
    def effective_defense(self) -> int:
        """Base defense plus equipped armor bonus."""
        return self.defense + self.armor_bonus

    @property
    def effective_attack(self) -> int:
        """Base attack plus equipped melee weapon bonus."""
        return self.attack + self.weapon_bonus

    @property
    def is_alive(self) -> bool:
        return self.hp > 0

    @property
    def effective_ranged_attack(self) -> int:
        return self.attack if self.ranged_attack is None else self.ranged_attack


def resolve_attack(
    attacker: Fighter,
    defender: Fighter,
    *,
    damage_value: int | None = None,
    status_effect: StatusEffect | None = None,
    verb: str = "hits",
) -> str:
    """Apply one attack from ``attacker`` to ``defender``.

    Damage is the attack value minus effective defense (base + armor),
    with a minimum of 1 so
    heavily armored targets can always eventually be worn down. Ranged
    attacks pass ``damage_value`` (the bow's or archer's ranged attack)
    and never add the melee weapon bonus; melee uses
    ``attacker.effective_attack`` (base + equipped weapon). A status effect from the weapon or
    item takes precedence over the attacker's innate ``inflicts_status``,
    and is only applied if the defender survives the hit. Returns a log
    message (which may contain a second sentence for the status).
    """
    attack_value = (
        attacker.effective_attack if damage_value is None else damage_value
    )
    damage = max(1, attack_value - defender.effective_defense)
    defender.hp = max(0, defender.hp - damage)
    message = f"{attacker.name} {verb} {defender.name} for {damage} damage."
    if not defender.is_alive:
        message += f" {defender.name} is defeated!"
    # Elite affixes (core/elites.py), parameter-driven: a vampiric
    # attacker heals for a fraction of the damage dealt (even on a
    # killing blow, never above max HP); a thorned defender reflects
    # flat damage to a *melee* attacker only (``damage_value`` is
    # None exactly for melee), even if the blow killed it — ranged
    # attacks are the safe answer to thorns. Both are named in the
    # log so the affix is never a silent number change.
    if attacker.affix_drain_fraction > 0 and attacker.is_alive:
        drained = min(
            attacker.max_hp - attacker.hp,
            max(1, int(damage * attacker.affix_drain_fraction)),
        )
        if drained > 0:
            attacker.hp += drained
            message += f" {attacker.name} drains {drained} HP."
    if (
        defender.affix_thorns_damage > 0
        and damage_value is None
        and attacker.is_alive
    ):
        attacker.hp = max(0, attacker.hp - defender.affix_thorns_damage)
        message += (
            f" Thorns bite {attacker.name} "
            f"for {defender.affix_thorns_damage} damage."
        )
        if not attacker.is_alive:
            message += f" {attacker.name} is defeated!"
    if not defender.is_alive:
        return message
    # Damage shatters frozen before any new status from this hit is
    # applied, so a frost-inflicting hit could still freeze afresh.
    for break_message in break_on_damage(defender):
        message += f" {break_message}"
    effect = status_effect if status_effect is not None else attacker.inflicts_status
    if effect is not None:
        status_message = apply_status(defender, effect)
        if status_message:
            message += f" {status_message}"
    return message
