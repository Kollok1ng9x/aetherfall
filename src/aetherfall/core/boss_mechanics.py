"""Boss fight mechanics wave 2: phases, specials, adds, enrage.

Pure and deterministic — no RNG anywhere. A boss fight escalates in
three phases keyed to HP fraction (phase 2 at <= 2/3 HP, phase 3 at
<= 1/3 HP); each transition is announced, strengthens the boss a
little, and summons a fixed pair of adds beside it. Between normal
attacks the boss periodically winds up a telegraphed special the
hero gets a full turn to step out of:

- **Slam** (hero within Chebyshev distance 2): the 3x3 block around
  the hero's tile at wind-up is hatched; staying in it takes heavy
  damage, stepping out avoids it entirely.
- **Charge** (hero aligned cardinally 3-6 tiles away with a clear
  lane): the lane to the hero's tile is hatched; staying in it takes
  damage and the boss ends adjacent, stepping out lets it rush past
  to the marked tile harmlessly.

A soft enrage punishes stalling: after ``ENRAGE_START_TURNS``
engaged turns (boss within aggro range or visible) the boss gains
+1 attack/ranged every ``ENRAGE_INTERVAL_TURNS``, capped at
``ENRAGE_MAX_STACKS``, with a warning ``ENRAGE_WARN_TURNS`` before
the first stack. Nothing here is a hard timer — a careful hero can
always finish, just against a slowly stronger boss.

State lives on the boss ``Fighter`` (``boss_phase``,
``boss_telegraph_kind``/target, ``boss_special_cooldown``,
``boss_fight_turns``, ``boss_enrage``) and is saved additively.
"""

from __future__ import annotations

PHASE2_FRACTION = 2.0 / 3.0
PHASE3_FRACTION = 1.0 / 3.0
MAX_PHASE = 3

SLAM = "slam"
CHARGE = "charge"
TELEGRAPH_KINDS = ("", SLAM, CHARGE)
# Slam reaches the 3x3 around the hero's marked tile.
SLAM_RADIUS = 1
SLAM_TRIGGER_DISTANCE = 2  # Chebyshev distance boss -> hero
SLAM_DAMAGE_BONUS = 2
CHARGE_MIN_DISTANCE = 3
CHARGE_MAX_DISTANCE = 6
CHARGE_DAMAGE_BONUS = 1
# Engaged turns before the first wind-up, and the cooldown after a
# special resolves, by phase: later phases special more often.
INITIAL_COOLDOWN = 3
COOLDOWN_BY_PHASE = {1: 5, 2: 4, 3: 3}

ENRAGE_WARN_TURNS = 20
ENRAGE_START_TURNS = 25
ENRAGE_INTERVAL_TURNS = 10
ENRAGE_MAX_STACKS = 3

# Fixed add pairs per boss/phase (deterministic; unknown boss keys —
# e.g. a future data-file boss — fall back to goblins). Adds are
# ordinary enemies: no elite roll, no boss flag, normal scaling.
ADD_KEYS: dict[tuple[str, int], tuple[str, str]] = {
    ("aether_warden", 2): ("cave_bat", "cave_bat"),
    ("aether_warden", 3): ("skeleton_archer", "cave_bat"),
    ("pyre_tyrant", 2): ("goblin_skirmisher", "goblin_skirmisher"),
    ("pyre_tyrant", 3): ("ember_imp", "goblin_skirmisher"),
    # The Gloom Herald's congregation: bats it has marked the dark
    # with, then its chanting cultists and a bone usher.
    ("gloom_herald", 2): ("cave_bat", "cultist"),
    ("gloom_herald", 3): ("cultist", "skeleton_archer"),
    # The Embermancer's kindling: its own imps first, then an imp
    # and a cultist to chant over the pyre.
    ("embermancer", 2): ("ember_imp", "ember_imp"),
    ("embermancer", 3): ("ember_imp", "cultist"),
}
FALLBACK_ADDS = ("goblin_skirmisher", "goblin_skirmisher")
# Never flood the floor: phase adds are skipped while this many
# enemies (boss included) are already alive.
MAX_LIVING_FOR_ADDS = 10


def phase_for_hp(hp: int, max_hp: int) -> int:
    """Fight phase for an HP total: 1 above 2/3, 2 above 1/3, else 3."""
    if max_hp <= 0 or hp <= 0:
        return MAX_PHASE
    fraction = hp / max_hp
    if fraction <= PHASE3_FRACTION:
        return 3
    if fraction <= PHASE2_FRACTION:
        return 2
    return 1


def cooldown_for_phase(phase: int) -> int:
    return COOLDOWN_BY_PHASE.get(max(1, min(MAX_PHASE, phase)), 5)


def enrage_stacks(fight_turns: int) -> int:
    """Soft-enrage stacks earned after ``fight_turns`` engaged turns."""
    if fight_turns < ENRAGE_START_TURNS:
        return 0
    stacks = 1 + (fight_turns - ENRAGE_START_TURNS) // ENRAGE_INTERVAL_TURNS
    return min(ENRAGE_MAX_STACKS, stacks)


def add_keys(boss_key: str, phase: int) -> tuple[str, str]:
    return ADD_KEYS.get((boss_key, phase), FALLBACK_ADDS)


def slam_tiles(target: tuple[int, int]) -> list[tuple[int, int]]:
    """The 3x3 danger block around the marked hero tile."""
    return [
        (target[0] + dx, target[1] + dy)
        for dy in range(-SLAM_RADIUS, SLAM_RADIUS + 1)
        for dx in range(-SLAM_RADIUS, SLAM_RADIUS + 1)
    ]


def charge_direction(
    boss: tuple[int, int], target: tuple[int, int]
) -> tuple[int, int] | None:
    """Cardinal direction boss -> target, or None if not aligned."""
    dx = target[0] - boss[0]
    dy = target[1] - boss[1]
    if dx == 0 and dy != 0:
        return (0, 1 if dy > 0 else -1)
    if dy == 0 and dx != 0:
        return (1 if dx > 0 else -1, 0)
    return None


def charge_tiles(
    boss: tuple[int, int], target: tuple[int, int]
) -> list[tuple[int, int]]:
    """Lane tiles from just past the boss through the marked tile."""
    direction = charge_direction(boss, target)
    if direction is None:
        return []
    tiles = []
    position = boss
    while position != target:
        position = (position[0] + direction[0], position[1] + direction[1])
        tiles.append(position)
        if len(tiles) > CHARGE_MAX_DISTANCE + 2:  # corrupt-state guard
            break
    return tiles


def danger_tiles(
    kind: str,
    boss: tuple[int, int],
    target: tuple[int, int],
) -> list[tuple[int, int]]:
    """Hatched tiles for a pending telegraph (empty when none)."""
    if kind == SLAM:
        return slam_tiles(target)
    if kind == CHARGE:
        return charge_tiles(boss, target)
    return []
