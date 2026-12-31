"""Chain lightning: the Stormcaller's signature arc.

When a Stormcaller's bow shot or melee hit kills an enemy,
lightning arcs from the slain enemy to the nearest other living
enemy within ``CHAIN_ARC_RANGE`` tiles (Manhattan), dealing a
fixed fraction of the killing hit's damage: the hit's damage
divided by the class's ``chain_arc_divisor`` (2 for the
Stormcaller — half), rounded down, with a minimum of 1 so a
glancing kill still crackles. The arc fires once per kill and
never chains: an enemy felled by the arc does not arc further.

The arc's damage follows the same funnel rules as a normal hit
where they apply to flat damage: a shield-bearer's shield absorbs
it before HP (exactly as in ``core/combat.py``), and the game
layer routes the outcome through the usual boss-phase and
kill-counting checks, so an arc that leaves the Rime Revenant at
half HP shatters its gravefrost shell like any other hit, and an
arc kill counts, pays XP, and drops loot like any other kill.

Everything here is pure and deterministic: no RNG, no pygame.
Target choice is nearest-first with a stable tie-break (distance,
then position, then name, then key), mirroring the companion
sprite's zap targeting, so the same floor state always arcs to
the same foe.
"""

from __future__ import annotations

from aetherfall.core.combat import Fighter

# Manhattan tiles from the slain enemy the arc can reach.
CHAIN_ARC_RANGE = 2


def arc_damage(hit_damage: int, divisor: int) -> int:
    """Arc damage for a killing hit of ``hit_damage``.

    Half at the Stormcaller's divisor of 2, rounded down, with a
    minimum of 1. A class without the trait (divisor 0) and a
    hit that dealt nothing both arc for 0 — no arc at all.
    """
    if divisor <= 0 or hit_damage <= 0:
        return 0
    return max(1, hit_damage // divisor)


def find_arc_target(
    enemies: list[Fighter],
    victim: Fighter,
    radius: int = CHAIN_ARC_RANGE,
) -> Fighter | None:
    """The living enemy the arc jumps to from ``victim``, if any.

    The nearest other living enemy within ``radius`` tiles
    (Manhattan) of the origin enemy's tile — the slain enemy for
    the Stormcaller's kill arc (the default ``CHAIN_ARC_RANGE``),
    the struck enemy for the Stormbrand enchantment's proc
    (radius 3, and the origin is still standing). The origin
    itself and the already-dead are never candidates.
    """
    origin = victim.position
    candidates = [
        enemy
        for enemy in enemies
        if enemy is not victim
        and enemy.is_alive
        and abs(enemy.position[0] - origin[0])
        + abs(enemy.position[1] - origin[1])
        <= radius
    ]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda enemy: (
            abs(enemy.position[0] - origin[0])
            + abs(enemy.position[1] - origin[1]),
            enemy.position,
            enemy.name,
            enemy.key,
        ),
    )


def apply_arc_damage(target: Fighter, amount: int) -> tuple[int, int]:
    """Apply flat arc damage to ``target``; return (hp_damage, absorbed).

    A shield-bearer's shield absorbs first, exactly as in
    ``resolve_attack``: only damage that gets through can kill.
    No status rides the arc and no defense applies — the amount
    is already the post-defense fraction of the killing hit.
    """
    absorbed = min(target.shield_hp, amount)
    if absorbed:
        target.shield_hp -= absorbed
        target.shield_regen_delay = 2
    hp_damage = min(target.hp, amount - absorbed)
    target.hp = max(0, target.hp - hp_damage)
    return hp_damage, absorbed
