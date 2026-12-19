#!/usr/bin/env python3
"""Deterministic balance simulation for the difficulty table.

Why this exists: the 0.13.0 balance pass (Normal up, Hard up further,
Story unchanged) was driven by a real playtest that found classic
Normal "super easy" on levels 1-2. Rather than raising numbers
blindly, this harness measures the change: for many seeds and depths
it generates the real floor composition (same rooms, tier pools,
elites, and boss the game spawns) under a given difficulty table,
then runs a scripted greedy hero through sequential duels against
that composition and records gross damage taken.

The duel model is an approximation, documented so its numbers are
read as comparisons, not predictions of a human run:

* The hero has 40 HP and the guaranteed equipment for the depth
  (dagger/leather on levels 1-2, sword/chainmail on 3-5, axe/plate
  from 6), i.e. attack 9/10/11 and defense 3/4/5. That is an
  upper-bound hero who found the floor's gear.
* Enemies are fought one at a time in spawn order. Each round the
  hero strikes first (melee, minimum 1 damage); a surviving enemy
  retaliates for its melee attack, or its ranged attack if it has
  one — except a ranged enemy's first retaliation is its telegraphed
  aim turn and deals no damage.
* Status-on-hit applies on retaliation: poison ticks 1 HP at the
  start of each hero round for 3 rounds (refreshing, not stacking);
  stun/frozen skip hero strikes with the game's anti-lock immunity
  (one steadied turn after recovery, frozen shatters on damage).
* No potions, shrines, traps, kiting, or descend healing: gross
  damage taken is the metric, so healing availability differences
  between difficulties are *in addition* to what is measured here.
  A hero who would die stops taking damage (the killing blow counts
  in full), and survival is reported separately.

Usage: ``python tools/balance_sim.py [--seeds N]`` prints mean damage
taken per difficulty and depth, including classic (pre-0.13.0)
Normal for the before/after comparison. ``tests/test_balance.py``
imports the same functions and asserts the ordering
Story < Normal < Hard and that new Normal's early pressure exceeds
classic Normal's.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aetherfall import main as game_main
from aetherfall.core.difficulty import (
    DIFFICULTIES,
    DifficultySettings,
)

# Pre-0.13.0 Normal, kept only as the simulation's "before" baseline.
CLASSIC_NORMAL = DifficultySettings(
    key="normal",
    label="Normal (classic, pre-0.13.0)",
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
    enemy_hp_base=0,
    enemy_attack_base=0,
)

HERO_MAX_HP = 40


def hero_profile(level: int) -> tuple[int, int]:
    """(attack, defense) with the depth's guaranteed equipment."""
    if level >= 6:
        return 8 + 3, 2 + 3  # axe, plate armor
    if level >= 3:
        return 8 + 2, 2 + 2  # sword, chainmail
    return 8 + 1, 2 + 1  # dagger, leather armor


@dataclass(frozen=True)
class FloorResult:
    damage_taken: int
    enemies: int
    kills: int
    died: bool

    @property
    def hp_remaining(self) -> int:
        return max(0, HERO_MAX_HP - self.damage_taken)


def _floor_enemies(seed: int, level: int, settings: DifficultySettings):
    """The real spawned composition for a seed/depth/table.

    ``Game`` resolves difficulty through ``main.difficulty_settings``;
    swapping it lets the harness generate floors under a table that
    is not in ``DIFFICULTIES`` (classic Normal) without touching the
    game's own numbers.
    """
    original = game_main.difficulty_settings
    game_main.difficulty_settings = lambda key=None: settings
    try:
        game = game_main.Game(seed=seed, difficulty=settings.key)
        game.level = level
        game._generate_level()
        return list(game.enemies)
    finally:
        game_main.difficulty_settings = original


def simulate_floor(
    seed: int, level: int, settings: DifficultySettings
) -> FloorResult:
    """Greedy sequential duels against one generated floor."""
    enemies = _floor_enemies(seed, level, settings)
    hero_attack, hero_defense = hero_profile(level)
    hero_hp = HERO_MAX_HP
    damage_taken = 0
    kills = 0
    poison_turns = 0
    skip_turns = 0
    skip_kind = ""
    immunity = 0
    for enemy in enemies:
        enemy_hp = enemy.max_hp
        aimed = False
        while enemy_hp > 0 and hero_hp > 0:
            immunity_at_start = immunity
            # Poison ticks at the start of the hero's round.
            if poison_turns > 0:
                poison_turns -= 1
                hero_hp -= 1
                damage_taken += 1
                if hero_hp <= 0:
                    break
            if skip_turns > 0:
                skip_turns -= 1
                if skip_turns == 0:
                    immunity = max(immunity, 1)
                    skip_kind = ""
            else:
                enemy_hp -= max(1, hero_attack - enemy.defense)
                if enemy_hp <= 0:
                    kills += 1
                    break
            # The surviving enemy retaliates (ranged: aim first).
            if enemy.ranged_range and not aimed:
                aimed = True
                continue
            attack = (
                enemy.effective_ranged_attack
                if enemy.ranged_range
                else enemy.attack
            )
            damage = max(1, attack - hero_defense)
            hero_hp -= damage
            damage_taken += damage
            if hero_hp <= 0:
                break
            # Damage shatters frozen before any new status applies.
            if skip_kind == "frozen" and skip_turns > 0:
                skip_turns = 0
                skip_kind = ""
                immunity = max(immunity, 1)
            status = enemy.inflicts_status
            if status is not None:
                if status.key == "poison":
                    poison_turns = max(poison_turns, status.turns_remaining)
                elif status.skips_turn and immunity <= 0:
                    skip_turns = status.turns_remaining
                    skip_kind = status.key
            if immunity_at_start > 0 and immunity > 0:
                immunity -= 1
        if hero_hp <= 0:
            break
    return FloorResult(
        damage_taken=damage_taken,
        enemies=len(enemies),
        kills=kills,
        died=hero_hp <= 0,
    )


@dataclass(frozen=True)
class Aggregate:
    mean_damage: float
    mean_enemies: float
    survival_rate: float
    floors: int


def simulate(
    settings: DifficultySettings,
    *,
    seeds: range,
    levels: tuple[int, ...],
) -> dict[int, Aggregate]:
    """Mean simulated damage per depth for one difficulty table."""
    results: dict[int, Aggregate] = {}
    for level in levels:
        floors = [simulate_floor(seed, level, settings) for seed in seeds]
        results[level] = Aggregate(
            mean_damage=statistics.fmean(f.damage_taken for f in floors),
            mean_enemies=statistics.fmean(f.enemies for f in floors),
            survival_rate=statistics.fmean(
                0.0 if f.died else 1.0 for f in floors
            ),
            floors=len(floors),
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, default=40)
    args = parser.parse_args()
    seeds = range(args.seeds)
    levels = (1, 2, 3, 5)
    tables = [
        ("Story", DIFFICULTIES["story"]),
        ("Normal (classic)", CLASSIC_NORMAL),
        ("Normal", DIFFICULTIES["normal"]),
        ("Hard", DIFFICULTIES["hard"]),
    ]
    print(
        f"Greedy-duel simulation, {args.seeds} seeds per cell; "
        "mean gross damage taken (40 HP hero, no healing):"
    )
    header = "difficulty".ljust(18) + "".join(
        f"depth {level}".rjust(22) for level in levels
    )
    print(header)
    for label, settings in tables:
        results = simulate(settings, seeds=seeds, levels=levels)
        cells = "".join(
            (
                f"{results[level].mean_damage:5.1f} dmg "
                f"({results[level].mean_enemies:.1f} foes, "
                f"{results[level].survival_rate:.0%} live)"
            ).rjust(22)
            for level in levels
        )
        print(label.ljust(18) + cells)


if __name__ == "__main__":
    main()
