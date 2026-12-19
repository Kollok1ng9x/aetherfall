"""Turn-based combat resolution."""

from __future__ import annotations

from dataclasses import dataclass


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

    @property
    def is_alive(self) -> bool:
        return self.hp > 0


def resolve_attack(attacker: Fighter, defender: Fighter) -> str:
    """Apply one attack from ``attacker`` to ``defender``.

    Damage is attack minus defense, with a minimum of 1 so heavily armored
    targets can always eventually be worn down. Returns a log message.
    """
    damage = max(1, attacker.attack - defender.defense)
    defender.hp = max(0, defender.hp - damage)
    message = f"{attacker.name} hits {defender.name} for {damage} damage."
    if not defender.is_alive:
        message += f" {defender.name} is defeated!"
    return message
