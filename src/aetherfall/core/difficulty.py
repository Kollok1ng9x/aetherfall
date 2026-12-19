"""Difficulty settings: one documented scaling table, Normal = classic.

Difficulty only scales knobs that already existed (enemy stat growth,
extra spawns, healing-potion availability, descend healing, and boss
stat growth). It never changes the rules of combat, status effects,
armor, targeting, or the boss ward, so a Story or Hard run plays by
exactly the same rules as Normal — just with different numbers.

Normal is test-locked to the pre-0.6.0 balance.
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

    def enemy_hp_bonus(self, level: int) -> int:
        return (level - 1) * self.enemy_hp_per_level

    def enemy_attack_bonus(self, level: int) -> int:
        return (level - 1) * self.enemy_attack_numerator // (
            self.enemy_attack_denominator
        )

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
    ),
    "normal": DifficultySettings(
        key="normal",
        label="Normal",
        description="The classic Aetherfall balance.",
        enemy_hp_per_level=3,
        enemy_attack_numerator=1,
        enemy_attack_denominator=2,
        extra_spawn_level=3,
        healing_potions=2,
        descend_heal=5,
        boss_hp_per_floor=8,
        boss_attack_base=0,
        boss_attack_denominator=1,
    ),
    "hard": DifficultySettings(
        key="hard",
        label="Hard",
        description="Tougher, more numerous enemies; less healing.",
        enemy_hp_per_level=4,
        enemy_attack_numerator=2,
        enemy_attack_denominator=3,
        extra_spawn_level=2,
        healing_potions=1,
        descend_heal=3,
        boss_hp_per_floor=12,
        boss_attack_base=1,
        boss_attack_denominator=1,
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
    if key in DIFFICULTIES:
        return DIFFICULTIES[key]  # type: ignore[index]
    return DIFFICULTIES[DEFAULT_DIFFICULTY]
