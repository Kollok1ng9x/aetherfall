"""Post-victory endgame content: champions and the final boss.

Pure and headless (no pygame import), like the rest of ``core/``.

The expedition's victory depth is 15 (see the endless-mode work);
everything here is the content *past* it, keyed off depth alone so
it composes with any run mode:

* From ``ENDGAME_DEPTH`` (16) the biome cycle turns into its
  endgame variant (``core/biomes.py``) and **champion** enemies
  join the spawn rolls: crown-marked, tougher than elites, with a
  guaranteed Greater Health Potion drop. Champion rolls use their
  own floor-seeded RNG stream in the front end (level seed + 20),
  in spawn order over the non-elite, non-boss enemies, capped per
  floor — so a seed's layout, enemy types, positions, items, traps,
  and elites are exactly as before; only which already-spawned
  enemies are champions is new. The same seed + difficulty + level
  therefore always produces the same champions.
* At ``FINAL_BOSS_DEPTH`` (20, and every 20 after) the boss floor
  is held by the final boss (``FINAL_BOSS_KEY``) instead of the
  alternating cycle boss, unless the player opted out
  (``--no-final-boss``). The final boss is a normal boss in every
  other respect: it seals the stairs, is telegraphed, and pays the
  usual one-time reward.

Numbers are conservative first values for human playtesting:
champions are rarer and stronger than elites (HP x2.5 / +3 attack
/ +1 defense against the plain elite's x2.0 / +2), capped at two
per floor, and never stack with an elite affix.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter

# First depth past the victory floor: endgame biome variants and
# champion rolls start here.
ENDGAME_DEPTH = 16
# The final boss holds this depth (and every multiple of it).
FINAL_BOSS_DEPTH = 20
FINAL_BOSS_KEY = "null_sovereign"


def is_endgame_depth(depth: int) -> bool:
    """True at/after the first post-victory depth."""
    return depth >= ENDGAME_DEPTH


def is_final_boss_depth(depth: int) -> bool:
    """True where the final boss replaces the cycle boss."""
    return depth >= FINAL_BOSS_DEPTH and depth % FINAL_BOSS_DEPTH == 0


@dataclass(frozen=True)
class ChampionSettings:
    """Champion modifiers (code constants; elites stay data-driven)."""

    name_prefix: str = "Champion"
    min_level: int = ENDGAME_DEPTH
    chance: float = 0.08
    max_per_floor: int = 2
    hp_multiplier: float = 2.5
    attack_bonus: int = 3
    ranged_attack_bonus: int = 3
    defense_bonus: int = 1
    drop_item: str = "greater_health_potion"
    marker: str = "crown"


DEFAULT_CHAMPION_SETTINGS = ChampionSettings()


def should_spawn_champion(
    rng: random.Random,
    *,
    level: int,
    settings: ChampionSettings = DEFAULT_CHAMPION_SETTINGS,
    is_boss: bool = False,
    is_elite: bool = False,
    champions_so_far: int = 0,
) -> bool:
    """One champion roll. Bosses, elites, and shallow floors never roll.

    The RNG is only drawn from when a roll actually happens, keeping
    the champion stream aligned to eligible enemies in spawn order.
    The per-floor cap is checked before rolling, so a capped floor
    stops drawing (later enemies are simply not champions).
    """
    if (
        is_boss
        or is_elite
        or level < settings.min_level
        or settings.chance <= 0
        or champions_so_far >= settings.max_per_floor
    ):
        return False
    return rng.random() < settings.chance


def apply_champion(
    fighter: Fighter,
    settings: ChampionSettings = DEFAULT_CHAMPION_SETTINGS,
) -> Fighter:
    """Turn a freshly spawned enemy into a champion, in place.

    Idempotent and never stacks with boss/elite scaling: applying
    to a boss, an elite, or an existing champion is a no-op. Call
    at spawn time (full HP), after difficulty scaling.
    """
    if fighter.is_champion or fighter.is_boss or fighter.is_elite:
        return fighter
    fighter.is_champion = True
    fighter.champion_drop = settings.drop_item
    prefix = f"{settings.name_prefix} "
    if not fighter.name.startswith(prefix):
        fighter.name = prefix + fighter.name
    fighter.max_hp = math.ceil(fighter.max_hp * settings.hp_multiplier)
    fighter.hp = math.ceil(fighter.hp * settings.hp_multiplier)
    fighter.attack += settings.attack_bonus
    if fighter.ranged_attack is not None:
        fighter.ranged_attack += settings.ranged_attack_bonus
    fighter.defense += settings.defense_bonus
    return fighter


def crown_marker_shapes(
    cx: float, cy: float, r: float
) -> list[tuple[str, tuple]]:
    """Crown badge geometry centered at (cx, cy), like the affix badges.

    Returns ``(kind, points)`` shapes — ``"polygon"`` (filled) and
    ``"circle"`` ((cx, cy, radius)) — so the renderer only
    strokes/fills and tests can assert the crown reads as a
    different silhouette from the elite star in either palette.
    """
    crown = (
        (cx - r, cy + r * 0.8),
        (cx - r, cy - r * 0.55),
        (cx - r * 0.45, cy + r * 0.05),
        (cx, cy - r),
        (cx + r * 0.45, cy + r * 0.05),
        (cx + r, cy - r * 0.55),
        (cx + r, cy + r * 0.8),
    )
    return [
        ("polygon", crown),
        ("circle", (cx, cy - r * 1.15, r * 0.22)),
    ]
