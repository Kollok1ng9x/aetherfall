"""Enemy wave 2 behaviors: splitter, shield-bearer, summoner.

Three data-driven mechanics (``"behavior"`` in ``data/enemies.json``),
kept parameter-driven like the elite affixes: any enemy whose template
names a behavior gets it, and malformed values clamp to safe defaults
instead of crashing spawning.

* **Splitter** (Murk Splitter, tier 2) — on death a generation-0
  splitter bursts into two smaller copies of itself on free adjacent
  tiles. Children are generation 1 and never split again, are never
  elite (no drop farming), and sit out the first enemy phase
  (``arrival_delay_turns``) so the burst is answerable. Killing the
  parent still counts once; each child counts when it falls.
* **Shield-bearer** (Bulwark Knight, tier 3) — a shield pool absorbs
  post-defense damage before HP; status effects and frozen-shatter
  only apply to damage that gets through, so the counterplay is to
  break the shield first. The shield regains 1 point at the start of
  its turn after two turns without absorbing a hit, so kiting away
  and coming back is punished but steady pressure is not.
* **Summoner** (Rift Caller, tier 3) — every few turns, while the
  hero is in sight at mid range, it spends its turn calling a cave
  bat onto a free adjacent tile instead of aiming/moving. Caps keep
  it bounded: at most two of its summons alive at once and four
  summons per caller per floor. Summons sit out their first enemy
  phase and are marked ``is_summoned`` with the caller's ``uid``.

All state lives on the fighter and is saved additively (older saves
load with no behavior). Placement is deterministic: fixed neighbour
order, no RNG stream consumed, so seeds/layouts never shift.
"""

from __future__ import annotations

import math

from aetherfall.core.combat import Fighter
from aetherfall.core.enemy_ai import BEHAVIORS as AI_BEHAVIORS
from aetherfall.core.map_gen import is_walkable

BEHAVIOR_SPLITTER = "splitter"
BEHAVIOR_SHIELD = "shield"
BEHAVIOR_SUMMONER = "summoner"
BEHAVIORS = (BEHAVIOR_SPLITTER, BEHAVIOR_SHIELD, BEHAVIOR_SUMMONER)

SPLIT_CHILDREN = 2
SHIELD_REGEN_DELAY = 2
SHIELD_REGEN_PER_TURN = 1
SUMMON_COOLDOWN = 4
SUMMON_INITIAL_COOLDOWN = 3
SUMMON_MAX_ALIVE = 2
SUMMON_MAX_TOTAL = 4
SUMMON_MIN_RANGE = 3
SUMMON_MAX_RANGE = 7
SUMMON_KEY = "cave_bat"

# Fixed neighbour order (cardinals first) so split/summon placement
# is identical for a given board state, run after run.
NEIGHBOUR_ORDER = (
    (0, -1), (1, 0), (0, 1), (-1, 0),
    (1, -1), (1, 1), (-1, 1), (-1, -1),
)


def _clamped_int(value: object, fallback: int, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return max(low, min(high, value))


def apply_behavior(fighter: Fighter, template: object) -> Fighter:
    """Snapshot a template's behavior fields onto ``fighter``.

    Unknown/absent behavior means a plain enemy. Numeric knobs clamp
    to sane ranges so a hand-edited data file cannot create an
    unkillable shield or a summon hose.
    """
    if not isinstance(template, dict):
        return fighter
    behavior = template.get("behavior", "")
    # One shared ``behavior`` field, two vocabularies: wave-2's
    # splitter/shield/summoner and core/enemy_ai.py's
    # pack/coward/keeper. Anything else is a plain chase.
    fighter.behavior = (
        behavior
        if behavior in BEHAVIORS or behavior in AI_BEHAVIORS
        else ""
    )
    if fighter.behavior == BEHAVIOR_SHIELD:
        fighter.shield_max = _clamped_int(
            template.get("shield_hp"), 8, 1, 30
        )
        fighter.shield_hp = fighter.shield_max
    elif fighter.behavior == BEHAVIOR_SUMMONER:
        fighter.summon_cooldown = _clamped_int(
            template.get("summon_initial_cooldown"),
            SUMMON_INITIAL_COOLDOWN, 0, 9,
        )
    return fighter


def free_adjacent_tiles(grid, center, occupied) -> list[tuple[int, int]]:
    """Walkable, unoccupied neighbours of ``center``, fixed order."""
    tiles = []
    for dx, dy in NEIGHBOUR_ORDER:
        tile = (center[0] + dx, center[1] + dy)
        if tile not in occupied and is_walkable(grid, tile[0], tile[1]):
            tiles.append(tile)
    return tiles


def split_children(parent: Fighter, tiles) -> list[Fighter]:
    """Generation-1 copies of a dead splitter on ``tiles``.

    Smaller and weaker (a third of the parent's max HP, -1 attack,
    no defense), never elite/boss, no status on hit, and delayed one
    enemy phase. The parent's own tile is used first when free, so
    the burst reads as the body dividing where it fell.
    """
    hp = max(1, math.ceil(parent.max_hp / 3))
    children = []
    for tile in list(tiles)[:SPLIT_CHILDREN]:
        children.append(
            Fighter(
                name=parent.name.removeprefix("Elite "),
                hp=hp,
                max_hp=hp,
                attack=max(1, parent.attack - 1),
                defense=0,
                speed=parent.speed,
                position=tile,
                color=parent.color,
                key=parent.key,
                behavior=BEHAVIOR_SPLITTER,
                split_generation=1,
                arrival_delay_turns=1,
            )
        )
    return children


def shield_regen_tick(fighter: Fighter) -> str:
    """Start-of-turn shield recovery; returns a log line or ``""``.

    Only once the post-hit delay has fully elapsed, and never above
    the shield maximum. The caller logs the line only when the
    bearer is visible, so it cannot leak an unseen enemy.
    """
    if fighter.behavior != BEHAVIOR_SHIELD or not fighter.is_alive:
        return ""
    if fighter.shield_regen_delay > 0:
        fighter.shield_regen_delay -= 1
        return ""
    if fighter.shield_hp >= fighter.shield_max:
        return ""
    fighter.shield_hp = min(
        fighter.shield_max, fighter.shield_hp + SHIELD_REGEN_PER_TURN
    )
    return (
        f"{fighter.name}'s shield knits back together "
        f"({fighter.shield_hp}/{fighter.shield_max})."
    )


def behavior_inspect_line(fighter: Fighter) -> str:
    """One inspect-overlay line naming the behavior, or ``""``."""
    if fighter.behavior == BEHAVIOR_SPLITTER:
        if fighter.split_generation:
            return "Splitter spawn: too small to divide again."
        return (
            "Splitter: on death it bursts into two smaller copies "
            "that sit out a turn."
        )
    if fighter.behavior == BEHAVIOR_SHIELD:
        return (
            f"Shield-bearer: shield {fighter.shield_hp}/"
            f"{fighter.shield_max} absorbs damage before HP and "
            "blocks status; it regrows if left alone."
        )
    if fighter.behavior == BEHAVIOR_SUMMONER:
        return (
            "Summoner: every few turns it calls a cave bat beside "
            f"itself (cooldown {fighter.summon_cooldown}, "
            f"{fighter.summons_made}/{SUMMON_MAX_TOTAL} called)."
        )
    if fighter.is_summoned:
        return "Summoned minion: it vanishes with the floor."
    return ""
