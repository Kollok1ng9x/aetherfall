"""Difficulty settings: one documented scaling table.

Difficulty only scales knobs that already existed (enemy stat growth,
extra spawns, healing-potion availability, descend healing, and boss
stat growth). It never changes the rules of combat, status effects,
armor, targeting, or the boss ward, so a Story or Hard run plays by
exactly the same rules as Normal — just with different numbers.

Balance history: through 0.12.0 Normal was test-locked to the
pre-0.6.0 "classic" balance. A first real playtest (2026-12-19,
seed 1234) found that balance "super easy" — the hero finished
levels 1-2 at level 1-2 with 12/40 HP — because classic Normal had
no flat enemy bonus on level 1, no extra spawns until level 3, and
generous descend healing, so the early game barely bit. In 0.13.0
Normal deliberately moved up (flat base bonuses from level 1, so
the pressure is early and not only deep scaling), Hard moved up
further to preserve the gap, and Story is unchanged from classic
Story so it stays the accessible on-ramp. The numbers below are
validated by the deterministic encounter simulation in
``tools/balance_sim.py`` (asserted in ``tests/test_balance.py``):
across seeds and depths, simulated damage taken orders
Story < Normal < Hard, and new Normal's level-1/2 pressure
measurably exceeds classic Normal's. Changing any number here is a
deliberate, test-updating balance change.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DifficultySettings:
    """Scaling numbers for one difficulty."""

    key: str
    label: str
    description: str
    # Enemy growth per dungeon level beyond the first.
    enemy_hp_per_level: int
    enemy_attack_numerator: int
    enemy_attack_denominator: int
    # First level where every other room gets a second enemy.
    extra_spawn_level: int
    # Healing potions guaranteed in the item plan each floor.
    healing_potions: int
    # HP restored when descending.
    descend_heal: int
    # Boss growth per additional boss floor (level 10, 15, ...), plus a
    # flat attack adjustment so Hard's first Warden already bites more.
    boss_hp_per_floor: int
    boss_attack_base: int
    boss_attack_denominator: int
    # Flat enemy bonuses from level 1 (0.13.0): early-game pressure
    # that does not wait for per-level growth to accumulate. Story
    # keeps 0/0, exactly its classic numbers.
    enemy_hp_base: int = 0
    enemy_attack_base: int = 0

    def enemy_hp_bonus(self, level: int) -> int:
        return self.enemy_hp_base + (level - 1) * self.enemy_hp_per_level

    def enemy_attack_bonus(self, level: int) -> int:
        return self.enemy_attack_base + (level - 1) * (
            self.enemy_attack_numerator
        ) // (self.enemy_attack_denominator)

    def extra_spawns(self, level: int, room_index: int) -> bool:
        """Whether this room gets a second enemy on ``level``."""
        return level >= self.extra_spawn_level and room_index % 2 == 0

    def boss_hp_bonus(self, boss_number: int) -> int:
        return (boss_number - 1) * self.boss_hp_per_floor

    def boss_attack_bonus(self, boss_number: int) -> int:
        return self.boss_attack_base + (boss_number - 1) // (
            self.boss_attack_denominator
        )


DIFFICULTIES: dict[str, DifficultySettings] = {
    "story": DifficultySettings(
        key="story",
        label="Story",
        description="Gentler enemies, more healing, softer boss growth.",
        enemy_hp_per_level=2,
        enemy_attack_numerator=1,
        enemy_attack_denominator=3,
        extra_spawn_level=5,
        healing_potions=3,
        descend_heal=8,
        boss_hp_per_floor=5,
        boss_attack_base=0,
        boss_attack_denominator=2,
        enemy_hp_base=0,
        enemy_attack_base=0,
    ),
    "normal": DifficultySettings(
        key="normal",
        label="Normal",
        description="The intended challenge; early floors bite.",
        enemy_hp_per_level=4,
        enemy_attack_numerator=2,
        enemy_attack_denominator=3,
        extra_spawn_level=2,
        healing_potions=2,
        descend_heal=3,
        boss_hp_per_floor=10,
        boss_attack_base=1,
        boss_attack_denominator=1,
        enemy_hp_base=2,
        enemy_attack_base=1,
    ),
    "hard": DifficultySettings(
        key="hard",
        label="Hard",
        description="Tougher, more numerous enemies; less healing.",
        enemy_hp_per_level=5,
        enemy_attack_numerator=1,
        enemy_attack_denominator=1,
        extra_spawn_level=1,
        healing_potions=1,
        descend_heal=2,
        boss_hp_per_floor=14,
        boss_attack_base=2,
        boss_attack_denominator=1,
        enemy_hp_base=4,
        enemy_attack_base=2,
    ),
}

DEFAULT_DIFFICULTY = "normal"
# Menu order for the run-start selection screen.
DIFFICULTY_ORDER = ("story", "normal", "hard")


def difficulty_settings(key: str | None) -> DifficultySettings:
    """Settings for ``key``; unknown/missing keys fall back to Normal.

    Save loading validates the stored value separately, so this
    fallback only guards in-memory callers.
    """
    if isinstance(key, str) and key in DIFFICULTIES:
        return DIFFICULTIES[key]
    return DIFFICULTIES[DEFAULT_DIFFICULTY]
