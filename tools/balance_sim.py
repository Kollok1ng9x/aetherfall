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

Auto-play bots (``--bots``) complement the duel model: two scripted
policies play *real* runs through the public ``Game`` API — moving,
bump-attacking, shooting, drinking potions, using bombs/smoke,
unlocking doors, stepping on shrines, and descending — so traps,
telegraphs, aggro, healing economy, and boss wards all count. The
bots are deliberately fair: they only use explored tiles for
navigation and visible enemies/items for decisions, exactly the
information a human has (plus perfect memory of explored items).
They are still bots, not humans: no mistakes, no misclicks, perfect
telegraph discipline, but also no clever kiting or corner play, so
read their survival/depth numbers as comparisons between
difficulty/class/policy cells, not as human win-rate predictions.

* ``cautious`` heals early, retreats at low HP, shoots aiming
  enemies, spends smoke/bombs to break up danger, detours for
  loot and healing shrines, and explores a floor before descending
  (unless hurt, when the descend heal wins).
* ``aggressive`` heals late, never retreats, rushes melee, saves
  arrows for aiming/elite/boss targets, ignores most loot, and
  descends as soon as the stairs are found.

Modes are run objectives for the harness: ``expedition`` wins on
reaching the target depth (default 15, mirroring the victory
design); ``endless`` plays until death or the depth cap (default
20) and reports survival to the cap. Generation and rules are
identical either way.
"""

from __future__ import annotations

import argparse
import heapq
import json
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
from aetherfall.core.hero_classes import HERO_CLASS_ORDER
from aetherfall.core.map_gen import is_walkable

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


# ---------------------------------------------------------------------------
# Auto-play bots: full runs through the real Game API.
# ---------------------------------------------------------------------------

Point = tuple[int, int]
_DIRECTIONS: tuple[Point, ...] = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass(frozen=True)
class BotPolicy:
    """One scripted play style; fractions are of max HP."""

    key: str
    label: str
    heal_at: float  # drink a healing potion at/below this HP fraction
    regen_at: float  # drink a regeneration potion at/below this
    retreat_at: float  # step away from adjacent enemies at/below this
    shrine_at: float  # detour to a healing shrine at/below this
    arrow_reserve: int  # arrows kept back for aiming/elite/boss targets
    explore_floor: bool  # clear/explore before descending when healthy
    seek_loot: bool  # detour for remembered floor items


POLICIES: dict[str, BotPolicy] = {
    "cautious": BotPolicy(
        key="cautious",
        label="Cautious",
        heal_at=0.50,
        regen_at=0.70,
        retreat_at=0.30,
        shrine_at=0.85,
        arrow_reserve=3,
        explore_floor=True,
        seek_loot=True,
    ),
    "aggressive": BotPolicy(
        key="aggressive",
        label="Aggressive",
        heal_at=0.25,
        regen_at=0.40,
        retreat_at=0.0,  # never retreats
        shrine_at=0.55,
        arrow_reserve=0,
        explore_floor=False,
        seek_loot=False,
    ),
}

# Run objectives for the harness (generation/rules are identical).
MODES = ("expedition", "endless")
DEFAULT_TARGET_DEPTH = {"expedition": 15, "endless": 20}


@dataclass(frozen=True)
class RunResult:
    seed: int
    difficulty: str
    hero_class: str
    policy: str
    mode: str
    depth_reached: int
    died: bool
    won: bool  # reached the expedition target / endless cap alive
    stuck: bool  # gave up: no progress (should not happen; reported)
    turns: int
    kills: int
    damage_taken: int  # gross HP lost, summed per action
    potions_used: int
    hp_remaining: int


def _manhattan(a: Point, b: Point) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


class _Bot:
    """Drives one ``Game`` with one policy, fair-information only."""

    def __init__(self, game, policy: BotPolicy) -> None:
        self.game = game
        self.policy = policy
        # Item templates are read from disk by Game's count helpers;
        # cache them once so a bot turn never re-reads data files.
        self._templates = game_main.load_item_templates()
        # Floor items the hero stepped on and left (gear no better
        # than equipped): never path back to them this floor.
        self._ignored_loot: set[Point] = set()
        self._loot_level = game.level
        # Committed path: following one plan to its goal prevents
        # oscillation when danger costs make the cheapest first
        # step flip back and forth between two tiles.
        self._plan: list[Point] = []
        self._plan_goals: frozenset[Point] = frozenset()
        self._plan_level = game.level
        # Consecutive retreat steps: capped, because a pursuer who
        # matches the hero's speed would otherwise be kited forever
        # between two tiles without the hero ever fighting back.
        self._retreat_streak = 0
        # Chase futility: a keeper-behavior enemy kites the bot in
        # circles without ever being hit; if the engaged enemy's HP
        # has not dropped for many consecutive engage turns, the bot
        # breaks off and goes back to exploring/descending.
        self._chase_key: int | None = None
        self._chase_hp = 0
        self._chase_turns = 0
        # Unexplored tiles the bot bumped into and found solid,
        # learned the fair way; reset each floor.
        self._blocked_unknown: set[Point] = set()
        self._unknown_level = game.level

    def _count(self, predicate) -> int:
        return sum(
            count
            for key, count in self.game.inventory.items()
            if count > 0 and predicate(self._templates.get(key, {}))
        )

    def potion_count(self) -> int:
        return self._count(
            lambda tpl: tpl.get("kind") == "potion" and tpl.get("heal", 0) > 0
        )

    def regeneration_potion_count(self) -> int:
        return self._count(
            lambda tpl: tpl.get("grants_status") == "regeneration"
        )

    # -- navigation ---------------------------------------------------
    def _passable_set(
        self, *, avoid_traps: bool, allow_unknown: bool = False
    ) -> set[Point]:
        """Explored tiles the bot may step on, computed once per plan."""
        game = self.game
        # Only visible enemies block a plan: an unseen enemy in a
        # corridor is discovered by walking into it (bump-attack),
        # exactly as a human would find it. Blocking on every
        # enemy's true position would also leak information and
        # can seal a one-tile corridor forever.
        blocked = {e.position for e in game.visible_enemies()}
        # Friendly wanderers block their tile (bump = talk, no
        # turn spent); route around the ones the bot can see.
        # They drift every third turn, so a corridor wanderer
        # clears the way instead of sealing it.
        blocked |= {
            npc.position
            for npc in game.npcs
            if npc.position in game.visible
        }
        # The merchant, the tinker, the cartographer, the
        # alchemist, the beastmaster, and the jeweler block
        # their tiles the
        # same way (bump =
        # shop/bench/table, no turn spent, and none of them ever
        # moves). They are stationary, so once the bot has seen
        # one it remembers the tile as blocked, like the
        # remembered shrines it paths to: blocking only on sight
        # lets the planner keep routing through a service NPC
        # standing in a one-tile corridor whenever he is out of
        # view, and the replan on approach dead-ends instead of
        # taking the real detour.
        for friendly in (
            game.merchant,
            game.tinker,
            game.cartographer,
            game.alchemist,
            game.beastmaster,
            game.jeweler,
        ):
            if (
                friendly is not None
                and friendly.position in game.explored
            ):
                blocked.add(friendly.position)
        if avoid_traps:
            blocked |= {
                trap.position
                for trap in game.traps
                if trap.revealed and not trap.triggered
            }
        tiles = {
            pos
            for pos in game.explored
            if pos not in blocked
            and is_walkable(game.grid, pos[0], pos[1])
        }
        if allow_unknown:
            # Explored regions can be disconnected by an unexplored
            # corridor bend (seen across a room, never walked).
            # The fallback assumes unknown tiles are passable and
            # learns otherwise by bumping, like a human would.
            if game.level != self._unknown_level:
                self._unknown_level = game.level
                self._blocked_unknown.clear()
            height = len(game.grid)
            width = len(game.grid[0]) if height else 0
            tiles |= {
                (x, y)
                for y in range(height)
                for x in range(width)
                if (x, y) not in game.explored
                and (x, y) not in blocked
                and (x, y) not in self._blocked_unknown
            }
        if game.key_count() > 0:
            tiles |= {
                door.position
                for door in game.doors
                if door.locked and door.position in game.explored
            }
        tiles.add(game.player.position)
        return tiles

    def _plan_path(self, goals: set[Point]) -> list[Point]:
        """Cheapest explored path to any goal (Dijkstra).

        Tiles next to a visible enemy cost extra for the cautious
        bot so it routes around danger when a detour exists.
        Revealed traps are avoided unless no trap-free path exists.
        """
        game = self.game
        start = game.player.position
        if start in goals:
            return []
        danger: set[Point] = set()
        if self.policy.key == "cautious":
            for enemy in game.visible_enemies():
                for dx, dy in _DIRECTIONS:
                    danger.add(
                        (enemy.position[0] + dx, enemy.position[1] + dy)
                    )
        for avoid_traps, allow_unknown in (
            (True, False),
            (False, False),
            (False, True),
        ):
            passable = self._passable_set(
                avoid_traps=avoid_traps, allow_unknown=allow_unknown
            )
            dist: dict[Point, int] = {start: 0}
            came_from: dict[Point, Point] = {}
            heap: list[tuple[int, int, Point]] = [(0, 0, start)]
            counter = 0
            found: Point | None = None
            while heap:
                cost, _, pos = heapq.heappop(heap)
                if cost > dist.get(pos, cost):
                    continue
                if pos in goals and pos != start:
                    found = pos
                    break
                for dx, dy in _DIRECTIONS:
                    nxt = (pos[0] + dx, pos[1] + dy)
                    if nxt not in passable:
                        continue
                    new_cost = (
                        cost
                        + 1
                        + (3 if nxt in danger else 0)
                        + (6 if nxt not in game.explored else 0)
                    )
                    if new_cost < dist.get(nxt, 1 << 30):
                        dist[nxt] = new_cost
                        came_from[nxt] = pos
                        counter += 1
                        heapq.heappush(heap, (new_cost, counter, nxt))
            if found is not None:
                path = [found]
                while path[-1] != start:
                    path.append(came_from[path[-1]])
                path.reverse()
                return path[1:]
        return []

    def _move_toward(self, goals: set[Point]) -> bool:
        game = self.game
        pos = game.player.position
        if pos in goals:
            self._plan = []
            return False
        goal_key = frozenset(goals)
        if (
            game.level != self._plan_level
            or goal_key != self._plan_goals
            or not self._plan
            or _manhattan(self._plan[0], pos) != 1
            or self._plan[0] not in self._passable_set(avoid_traps=False)
        ):
            self._plan = self._plan_path(goals)
            self._plan_goals = goal_key
            self._plan_level = game.level
        # Consecutive retreat steps: capped, because a pursuer who
        # matches the hero's speed would otherwise be kited forever
        # between two tiles without the hero ever fighting back.
        self._retreat_streak = 0
        for _ in range(8):
            if not self._plan:
                return False
            step = self._plan.pop(0)
            turns_before = game.turn_count
            game.player_move(step[0] - pos[0], step[1] - pos[1])
            if game.player.position != pos or game.turn_count != turns_before:
                # Moved, or bump-attacked an unseen enemy: either
                # way the turn was spent.
                return True
            # Bumped something solid in the unknown: learn and
            # replan within the same turn (a wall bump is free).
            # An unseen wanderer opens dialogue instead; leave it.
            if game.overlay == "dialogue":
                game.close_overlay()
            self._blocked_unknown.add(step)
            self._plan = self._plan_path(goals)
            pos = game.player.position
        return False

    def _frontier_goals(self) -> set[Point]:
        """Explored walkable tiles bordering the unexplored."""
        game = self.game
        height = len(game.grid)
        width = len(game.grid[0]) if height else 0
        goals = set()
        for x, y in game.explored:
            if not is_walkable(game.grid, x, y):
                continue
            for dx, dy in _DIRECTIONS:
                nx, ny = x + dx, y + dy
                if (
                    0 <= nx < width
                    and 0 <= ny < height
                    and (nx, ny) not in game.explored
                ):
                    goals.add((x, y))
                    break
        goals.discard(game.player.position)
        return goals

    # -- decisions ------------------------------------------------------
    def _hp_fraction(self) -> float:
        player = self.game.player
        return player.hp / player.max_hp if player.max_hp else 0.0

    def _poisoned(self) -> bool:
        return any(
            status.key == "poison" for status in self.game.player.statuses
        )

    def _ability_ready(self, key: str) -> bool:
        return self.game.ability_cooldown(key) == 0

    def _surrounding(self, visible) -> list:
        """Visible enemies on any of the 8 surrounding tiles."""
        pos = self.game.player.position
        return [
            e
            for e in visible
            if max(abs(e.position[0] - pos[0]), abs(e.position[1] - pos[1]))
            == 1
        ]

    def _dash_away(self, visible) -> bool:
        """Dash to the explored landing tile farthest from foes.

        Fair information only: both dash tiles must already be
        explored, walkable, free of visible enemies, and the
        landing tile must not hold a revealed trap. Returns True
        when a dash was actually spent.
        """
        game = self.game
        if not self._ability_ready("dash"):
            return False
        pos = game.player.position
        enemy_tiles = {e.position for e in visible}
        trap_tiles = {
            trap.position
            for trap in game.traps
            if trap.revealed and not trap.triggered
        }
        best: tuple[int, int, int] | None = None
        for dx, dy in _DIRECTIONS:
            mid = (pos[0] + dx, pos[1] + dy)
            dest = (pos[0] + 2 * dx, pos[1] + 2 * dy)
            if mid not in game.explored or dest not in game.explored:
                continue
            if not is_walkable(game.grid, mid[0], mid[1]):
                continue
            if not is_walkable(game.grid, dest[0], dest[1]):
                continue
            if dest in enemy_tiles or dest in trap_tiles:
                continue
            if any(
                door.locked and door.position in (mid, dest)
                for door in game.doors
            ):
                continue
            nearest = min(
                (_manhattan(dest, e.position) for e in visible),
                default=99,
            )
            candidate = (nearest, dx, dy)
            if best is None or candidate > best:
                best = candidate
        if best is None:
            return False
        turns_before = game.turn_count
        game.dash(best[1], best[2])
        return game.turn_count != turns_before

    def _shoot_at(self, target) -> None:
        self.game.targeting_mode = True
        self.game.selected_target = target
        self.game.shoot()

    def _throw_at(self, target, *, frost: bool) -> None:
        self.game.targeting_mode = True
        self.game.selected_target = target
        if frost:
            self.game.throw_frost_bomb()
        else:
            self.game.throw_stun_bomb()

    def _dash_away(self, visible) -> bool:
        """Dash 2 tiles to explored floor farther from every foe.

        Fair information only: the landing tile must already be
        explored and passable, so the bot never dashes into the
        unknown a human could not have judged either. Returns
        True only when the dash actually spent the turn.
        """
        game = self.game
        if game.ability_cooldown("dash") > 0:
            return False
        pos = game.player.position
        current = min(
            (_manhattan(e.position, pos) for e in visible), default=99
        )
        passable = self._passable_set(avoid_traps=True)
        best: tuple[int, int, int] | None = None
        for dx, dy in _DIRECTIONS:
            landing = (pos[0] + 2 * dx, pos[1] + 2 * dy)
            middle = (pos[0] + dx, pos[1] + dy)
            if landing not in passable or landing not in game.explored:
                continue
            if middle not in game.explored:
                continue
            nearest = min(
                (_manhattan(e.position, landing) for e in visible),
                default=99,
            )
            if nearest <= current:
                continue
            candidate = (nearest, dx, dy)
            if best is None or candidate > best:
                best = candidate
        if best is None:
            return False
        return game.dash(best[1], best[2])

    def act(self) -> None:
        """Take exactly one turn (or a free action that leads to one)."""
        game = self.game
        policy = self.policy
        if game.overlay is not None:
            # Movement side effects open overlays the bot never uses
            # (campfire rest, forge, shop, shrine patron, quest page):
            # dismiss them for free instead of freezing forever.
            # A pending talent offer must be answered, so take the
            # first offer; a patron choice is declined.
            if game.overlay == "talents" and game.pending_talents:
                game.choose_talent(0)
            elif game.overlay == "god" and game.decline_patron():
                pass
            else:
                game.close_overlay()
            # No return: dismissal is free, and standing still on
            # the trigger tile (a god shrine re-prompts on wait)
            # would loop forever — play the turn and step away.
        player = game.player
        frac = self._hp_fraction()
        visible = game.visible_enemies()
        adjacent = [
            e for e in visible if _manhattan(e.position, player.position) == 1
        ]
        aiming = [e for e in visible if e.aiming]

        # Healing first: a potion also cures poison, so poison lowers
        # the cautious bot's threshold further.
        heal_at = policy.heal_at + (0.15 if self._poisoned() else 0.0)
        if frac <= heal_at and self.potion_count() > 0:
            game.use_potion()
            return
        if (
            frac <= policy.regen_at
            and self.regeneration_potion_count() > 0
            and (self.potion_count() == 0 or frac > policy.heal_at)
        ):
            game.use_regeneration_potion()
            return

        if (
            policy.key == "cautious"
            and frac <= 0.20
            and self.potion_count() == 0
            and any(
                _manhattan(e.position, player.position) == 1
                for e in visible
            )
            and game.blink_scroll_count() > 0
        ):
            game.use_blink_scroll()
            return

        # Smoke breaks up multiple telegraphed shots at once.
        if (
            policy.key == "cautious"
            and len(aiming) >= 2
            and game.smoke_bomb_count() > 0
        ):
            game.use_smoke_bomb()
            return

        # Whirlwind when surrounded: it hits all 8 surrounding
        # tiles, so two or more foes there beat a single bump.
        # The campfire truce refuses it free inside the safe zone,
        # so only take the branch when it actually fires — falling
        # through lets the safe-zone escape below step out first.
        if (
            len(self._surrounding(visible)) >= 2
            and self._ability_ready("whirlwind")
            and game.whirlwind()
        ):
            return

        # Dash answers a telegraph: i-frames make the held shot
        # miss, and two tiles usually break the line as well. The
        # cautious bot always takes it; the aggressive bot only
        # when hurt, so it does not spend its approach turns fleeing.
        if (
            aiming
            and (policy.key == "cautious" or frac < 0.5)
            and self._dash_away(visible)
        ):
            return

        if adjacent and game.hero_in_safe_zone():
            # The campfire truce blocks the bot's bump attacks, so
            # an enemy camping the firelight's edge would freeze
            # the run in a no-op bump loop. Step out of the zone
            # and re-engage from outside the firelight.
            goals = self._frontier_goals()
            if game.stairs in game.explored:
                goals = goals | {game.stairs}
            if goals and self._move_toward(goals):
                return
        if adjacent:
            # Never retreat from an enemy one melee hit would kill.
            killable = [
                e
                for e in adjacent
                if max(1, player.effective_attack - e.effective_defense)
                >= e.hp
            ]
            if (
                frac <= policy.retreat_at
                and not killable
                and self._retreat_streak < 4
            ):
                # A dash covers two tiles and dodges telegraphs;
                # prefer it over a single retreat step when ready.
                if self._dash_away(visible):
                    self._retreat_streak += 1
                    return
                step = self._retreat_step(visible)
                if step is not None:
                    self._retreat_streak += 1
                    game.player_move(
                        step[0] - player.position[0],
                        step[1] - player.position[1],
                    )
                    return
            self._retreat_streak = 0
            # Whirlwind hits every surrounding foe (diagonals too)
            # for full melee damage: strictly better than a single
            # bump-attack once two or more foes are in reach, and
            # it spends no consumable. A crowd of 3+ still prefers
            # a stun/frost bomb below when one is carried, because
            # denying the whole enemy phase beats damaging it.
            surrounding = [
                e
                for e in visible
                if max(
                    abs(e.position[0] - player.position[0]),
                    abs(e.position[1] - player.position[1]),
                )
                == 1
            ]
            if (
                len(surrounding) >= 2
                and game.ability_cooldown("whirlwind") == 0
                and not (
                    len(adjacent) >= 3
                    and (
                        game.stun_bomb_count() > 0
                        or game.frost_bomb_count() > 0
                    )
                )
            ) and game.whirlwind():
                return
            # Bombs for crowds and for a boss who is winning the trade.
            boss_adjacent = [e for e in adjacent if e.is_boss]
            if len(adjacent) >= 3 or (boss_adjacent and frac < 0.5):
                target = (boss_adjacent or adjacent)[0]
                if game.stun_bomb_count() > 0 and (
                    target in game.stun_bomb_targets()
                ):
                    self._throw_at(target, frost=False)
                    return
                if game.frost_bomb_count() > 0 and (
                    target in game.frost_bomb_targets()
                ):
                    self._throw_at(target, frost=True)
                    return
            # Focus fire: boss first for aggressive, otherwise the
            # weakest adjacent enemy (fewest incoming attacks soonest).
            if policy.key == "aggressive" and boss_adjacent:
                target = boss_adjacent[0]
            else:
                target = min(
                    adjacent, key=lambda e: (e.hp, e.position, e.name)
                )
            game.player_move(
                target.position[0] - player.position[0],
                target.position[1] - player.position[1],
            )
            return

        # Ranged: answer telegraphs, soften elites/bosses, and (for
        # the cautious bot) take free shots while enemies approach.
        if visible and game.arrow_count() > 0:
            nearest = min(
                _manhattan(e.position, player.position) for e in visible
            )
            priority_visible = any(
                e.aiming or e.is_boss or e.is_elite for e in visible
            )
            might_shoot = priority_visible or (
                policy.key == "cautious"
                and nearest >= 2
                and game.arrow_count() > policy.arrow_reserve
            ) or (policy.key == "aggressive" and nearest >= 5)
            targets = game.bow_targets() if might_shoot else []
            if targets:
                priority = [e for e in targets if e.aiming] or [
                    e for e in targets if e.is_boss or e.is_elite
                ]
                if priority or might_shoot:
                    target = priority[0] if priority else min(
                        targets, key=lambda e: (e.hp, e.position, e.name)
                    )
                    self._shoot_at(target)
                    return

        if policy.key == "cautious" and frac < 0.65:
            threats = [
                e for e in visible if e.is_boss or e.is_elite
            ]
            for threat in threats:
                if game.stun_bomb_count() > 0 and (
                    threat in game.stun_bomb_targets()
                ):
                    self._throw_at(threat, frost=False)
                    return
                if game.frost_bomb_count() > 0 and (
                    threat in game.frost_bomb_targets()
                ):
                    self._throw_at(threat, frost=True)
                    return

        # A visible enemy is the next job unless we are leaving.
        stairs_known = game.stairs in game.explored
        boss = game.living_boss()
        want_descend = stairs_known and boss is None and (
            not policy.explore_floor
            or frac < 0.60
            or (self.potion_count() == 0 and frac < 0.75)
            or not self._frontier_goals()
        )
        engage = [
            e
            for e in visible
            if policy.key == "aggressive"
            or e.is_boss
            or e.aiming
            or _manhattan(e.position, player.position) <= 4
        ]
        if player.position == game.stairs and boss is None:
            # Already standing on the stairs: leaving now only
            # chases keeper-behavior enemies in circles around the
            # stairwell without ever finishing them or descending.
            game.descend()
            return
        if engage and not want_descend:
            # Path to a tile next to the nearest engaged enemy; the
            # bump-attack happens when we arrive adjacent.
            enemy = min(
                engage,
                key=lambda e: (
                    _manhattan(e.position, player.position),
                    e.hp,
                    e.position,
                ),
            )
            if id(enemy) == self._chase_key and enemy.hp >= self._chase_hp:
                self._chase_turns += 1
            else:
                self._chase_key = id(enemy)
                self._chase_hp = enemy.hp
                self._chase_turns = 0
            goals = {
                (enemy.position[0] + dx, enemy.position[1] + dy)
                for dx, dy in _DIRECTIONS
            }
            if self._chase_turns >= 12:
                # Kited for too long (keeper/stun dances): spend
                # arrows on the chase target instead of walking in
                # circles; with no shot available, fall through to
                # exploring/descending as before.
                if (
                    game.arrow_count() > policy.arrow_reserve
                    and enemy in game.bow_targets()
                ):
                    self._shoot_at(enemy)
                    return
            elif self._move_toward(goals):
                return
            # Enemy unreachable through explored tiles (behind a
            # locked door we cannot open): fall through to exploring.

        if player.position == game.stairs and boss is None:
            game.descend()
            return
        if want_descend and self._move_toward({game.stairs}):
            return

        # Healing shrine detour.
        if frac <= policy.shrine_at:
            shrines = {
                s.position
                for s in game.shrines
                if not s.spent
                and s.effect == "heal"
                and s.position in game.explored
            }
            if shrines and self._move_toward(shrines):
                return

        # Ward shrine detour when afflicted: it cures statuses
        # and steadies against stun/freeze for a stretch.
        if any(
            status.key in ("poison", "stun", "frozen")
            for status in player.statuses
        ):
            wards = {
                s.position
                for s in game.shrines
                if not s.spent
                and s.effect == "ward"
                and s.position in game.explored
            }
            if wards and self._move_toward(wards):
                return

        # Loot detour (remembered items only, and only gear that
        # beats the equipped piece — the game leaves worse gear on
        # the floor, and pathing back to it would loop forever).
        if game.level != self._loot_level:
            self._loot_level = game.level
            self._ignored_loot.clear()
        for item in game.items:
            if item.position == player.position:
                self._ignored_loot.add(item.position)
        if policy.seek_loot or frac < 0.5:
            loot = set()
            for item in game.items:
                if (
                    item.position not in game.explored
                    or item.position in self._ignored_loot
                ):
                    continue
                if item.kind in ("potion", "key", "ammo") or (
                    item.kind == "armor"
                    and item.defense_bonus > player.armor_bonus
                ) or (
                    item.kind == "melee_weapon"
                    and item.attack_bonus > player.weapon_bonus
                ):
                    loot.add(item.position)
            loot.discard(player.position)
            if loot and self._move_toward(loot):
                return

        # Explore, then descend when the floor is known.
        frontier = self._frontier_goals()
        if frontier and self._move_toward(frontier):
            return
        if stairs_known and boss is None:
            if player.position == game.stairs:
                game.descend()
            elif not self._move_toward({game.stairs}):
                game.wait()
            return
        game.wait()

    def _retreat_step(self, visible) -> Point | None:
        game = self.game
        pos = game.player.position
        current = min(
            (_manhattan(e.position, pos) for e in visible), default=99
        )
        best: Point | None = None
        best_score: tuple[int, int] | None = None
        for dx, dy in _DIRECTIONS:
            nxt = (pos[0] + dx, pos[1] + dy)
            if nxt not in self._passable_set(avoid_traps=True):
                continue
            nearest = min(
                (_manhattan(e.position, nxt) for e in visible), default=99
            )
            # Prefer more distance; break ties toward explored depth
            # (more explored neighbours = less likely a dead end).
            openness = sum(
                (nxt[0] + ox, nxt[1] + oy) in game.explored
                for ox, oy in _DIRECTIONS
            )
            score = (nearest, openness)
            if nearest > current and (
                best_score is None or score > best_score
            ):
                best, best_score = nxt, score
        return best


def simulate_run(
    seed: int,
    *,
    difficulty: str = "normal",
    hero_class: str = "wanderer",
    policy: str = "cautious",
    mode: str = "expedition",
    target_depth: int | None = None,
    max_turns: int = 8000,
) -> RunResult:
    """Play one full bot run and report how it ended.

    Deterministic: same seed/cell always produces the same result.
    ``damage_taken`` sums per-action HP drops, so a turn that both
    heals and takes damage slightly undercounts gross damage.
    """
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}")
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    target = target_depth or DEFAULT_TARGET_DEPTH[mode]
    game = game_main.Game(
        seed=seed, difficulty=difficulty, hero_class=hero_class
    )
    bot = _Bot(game, POLICIES[policy])
    damage_taken = 0
    potions_used = 0
    depth_reached = game.level
    stuck = False
    no_progress = 0
    progress_marker = (game.level, game.enemies_defeated, len(game.explored))
    turns_since_progress = 0
    while game.player.is_alive and game.turn_count < max_turns:
        if game.level >= target:
            break
        hp_before = game.player.hp
        potions_before = bot.potion_count()
        state_before = (
            game.turn_count,
            game.player.position,
            game.level,
            sum(e.hp for e in game.enemies if e.is_alive),
        )
        bot.act()
        damage_taken += max(0, hp_before - game.player.hp)
        potions_used += max(0, potions_before - bot.potion_count())
        depth_reached = max(depth_reached, game.level)
        state_after = (
            game.turn_count,
            game.player.position,
            game.level,
            sum(e.hp for e in game.enemies if e.is_alive),
        )
        marker = (game.level, game.enemies_defeated, len(game.explored))
        if marker != progress_marker:
            progress_marker = marker
            turns_since_progress = 0
        else:
            turns_since_progress += 1
            if turns_since_progress > 400:
                stuck = True
                break
        if state_after == state_before:
            no_progress += 1
            if no_progress > 25:
                stuck = True
                break
            game.wait()  # never spin on a free/no-op action
        else:
            no_progress = 0
    won = game.player.is_alive and depth_reached >= target
    return RunResult(
        seed=seed,
        difficulty=difficulty,
        hero_class=hero_class,
        policy=policy,
        mode=mode,
        depth_reached=depth_reached,
        died=not game.player.is_alive,
        won=won,
        stuck=stuck,
        turns=game.turn_count,
        kills=game.enemies_defeated,
        damage_taken=damage_taken,
        potions_used=potions_used,
        hp_remaining=max(0, game.player.hp),
    )


@dataclass(frozen=True)
class RunAggregate:
    runs: int
    mean_depth: float
    median_depth: float
    win_rate: float
    death_rate: float
    stuck_rate: float
    mean_damage: float
    mean_kills: float
    mean_turns: float
    mean_potions: float


def aggregate_runs(results: list[RunResult]) -> RunAggregate:
    if not results:
        raise ValueError("no runs to aggregate")
    return RunAggregate(
        runs=len(results),
        mean_depth=statistics.fmean(r.depth_reached for r in results),
        median_depth=statistics.median(r.depth_reached for r in results),
        win_rate=statistics.fmean(1.0 if r.won else 0.0 for r in results),
        death_rate=statistics.fmean(
            1.0 if r.died else 0.0 for r in results
        ),
        stuck_rate=statistics.fmean(
            1.0 if r.stuck else 0.0 for r in results
        ),
        mean_damage=statistics.fmean(r.damage_taken for r in results),
        mean_kills=statistics.fmean(r.kills for r in results),
        mean_turns=statistics.fmean(r.turns for r in results),
        mean_potions=statistics.fmean(r.potions_used for r in results),
    )


def simulate_matrix(
    *,
    seeds: range,
    difficulties: tuple[str, ...] = ("story", "normal", "hard"),
    hero_classes: tuple[str, ...] = HERO_CLASS_ORDER,
    policies: tuple[str, ...] = ("cautious", "aggressive"),
    mode: str = "expedition",
    target_depth: int | None = None,
    max_turns: int = 8000,
) -> dict[tuple[str, str, str], RunAggregate]:
    """Bot aggregates keyed by (difficulty, hero_class, policy)."""
    matrix: dict[tuple[str, str, str], RunAggregate] = {}
    for difficulty in difficulties:
        for hero_class in hero_classes:
            for policy in policies:
                results = [
                    simulate_run(
                        seed,
                        difficulty=difficulty,
                        hero_class=hero_class,
                        policy=policy,
                        mode=mode,
                        target_depth=target_depth,
                        max_turns=max_turns,
                    )
                    for seed in seeds
                ]
                matrix[(difficulty, hero_class, policy)] = aggregate_runs(
                    results
                )
    return matrix


def _print_bot_matrix(args) -> None:
    difficulties = (
        (args.difficulty,) if args.difficulty else ("story", "normal", "hard")
    )
    hero_classes = (
        (args.hero_class,) if args.hero_class else HERO_CLASS_ORDER
    )
    policies = (args.policy,) if args.policy else ("cautious", "aggressive")
    target = args.target_depth or DEFAULT_TARGET_DEPTH[args.mode]
    matrix = simulate_matrix(
        seeds=range(args.seeds),
        difficulties=difficulties,
        hero_classes=hero_classes,
        policies=policies,
        mode=args.mode,
        target_depth=target,
        max_turns=args.max_turns,
    )
    if args.json:
        print(
            json.dumps(
                {
                    "/".join(key): vars(value)
                    for key, value in matrix.items()
                },
                indent=2,
                sort_keys=True,
            )
        )
        return
    print(
        f"Auto-play bots, {args.seeds} seeds per cell, mode={args.mode} "
        f"(target depth {target}); fair-information policies, "
        "see module docstring:"
    )
    header = (
        "difficulty".ljust(12)
        + "class".ljust(12)
        + "policy".ljust(12)
        + "depth mean/med".rjust(16)
        + "win".rjust(7)
        + "death".rjust(7)
        + "dmg".rjust(8)
        + "kills".rjust(8)
        + "turns".rjust(8)
        + "potions".rjust(9)
    )
    print(header)
    for (difficulty, hero_class, policy), agg in matrix.items():
        print(
            difficulty.ljust(12)
            + hero_class.ljust(12)
            + policy.ljust(12)
            + f"{agg.mean_depth:.1f}/{agg.median_depth:.0f}".rjust(16)
            + f"{agg.win_rate:.0%}".rjust(7)
            + f"{agg.death_rate:.0%}".rjust(7)
            + f"{agg.mean_damage:.0f}".rjust(8)
            + f"{agg.mean_kills:.0f}".rjust(8)
            + f"{agg.mean_turns:.0f}".rjust(8)
            + f"{agg.mean_potions:.1f}".rjust(9)
            + (f"  STUCK {agg.stuck_rate:.0%}" if agg.stuck_rate else "")
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, default=40)
    parser.add_argument(
        "--bots",
        action="store_true",
        help="play full bot runs instead of the greedy-duel model",
    )
    parser.add_argument(
        "--difficulty", choices=tuple(DIFFICULTIES), default=None
    )
    parser.add_argument(
        "--class", dest="hero_class", choices=HERO_CLASS_ORDER, default=None
    )
    parser.add_argument(
        "--policy", choices=tuple(POLICIES), default=None
    )
    parser.add_argument("--mode", choices=MODES, default="expedition")
    parser.add_argument("--target-depth", type=int, default=None)
    parser.add_argument("--max-turns", type=int, default=8000)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.bots:
        _print_bot_matrix(args)
        return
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
