"""Auto-play bot balance harness (tools/balance_sim.py --bots).

The bots play real runs through the Game API with fair information
(explored tiles, visible enemies). These tests lock the harness
contract — determinism, both policies and modes run, aggregates
add up, and the difficulty/policy ordering the numbers are read
for — without asserting human win rates, which bots cannot prove.
"""

import importlib.util
import os
import statistics
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

_spec = importlib.util.spec_from_file_location(
    "balance_sim",
    Path(__file__).resolve().parents[1] / "tools" / "balance_sim.py",
)
balance_sim = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = balance_sim  # dataclasses resolve via sys.modules
_spec.loader.exec_module(balance_sim)


def test_bot_run_is_deterministic():
    first = balance_sim.simulate_run(1234, policy="cautious")
    second = balance_sim.simulate_run(1234, policy="cautious")
    assert first == second
    assert first.depth_reached >= 2
    assert first.kills > 0
    assert not first.stuck


def test_both_policies_and_classes_run():
    for policy in ("cautious", "aggressive"):
        for hero_class in ("wanderer", "warden", "pyromancer"):
            result = balance_sim.simulate_run(
                7,
                difficulty="story",
                hero_class=hero_class,
                policy=policy,
                target_depth=3,
            )
            assert result.policy == policy
            assert result.hero_class == hero_class
            assert result.depth_reached >= 1
            assert not result.stuck
            # A run ends by winning, dying, or hitting the turn cap.
            assert result.won or result.died or result.turns >= 8000


def test_expedition_win_and_endless_cap():
    won = balance_sim.simulate_run(
        8, difficulty="story", policy="cautious", target_depth=2
    )
    assert won.won and not won.died and won.depth_reached >= 2
    capped = balance_sim.simulate_run(
        8,
        difficulty="story",
        policy="cautious",
        mode="endless",
        target_depth=2,
    )
    assert capped.mode == "endless"
    assert capped.won and capped.depth_reached >= 2


def test_unknown_policy_and_mode_rejected():
    with pytest.raises(ValueError):
        balance_sim.simulate_run(1, policy="reckless")
    with pytest.raises(ValueError):
        balance_sim.simulate_run(1, mode="speedrun")


def test_aggregate_runs_math():
    results = [
        balance_sim.simulate_run(seed, difficulty="story", target_depth=3)
        for seed in range(3)
    ]
    agg = balance_sim.aggregate_runs(results)
    assert agg.runs == 3
    assert agg.mean_depth == pytest.approx(
        statistics.fmean(r.depth_reached for r in results)
    )
    assert 0.0 <= agg.win_rate <= 1.0
    assert 0.0 <= agg.death_rate <= 1.0
    assert agg.stuck_rate == 0.0
    with pytest.raises(ValueError):
        balance_sim.aggregate_runs([])


def _open_bot_game(policy="cautious"):
    """A bot on an empty open floor, ready for staged encounters."""
    from aetherfall.core.combat import Fighter
    from aetherfall.core.map_gen import FLOOR, Room

    game = balance_sim.game_main.Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = {(x, y) for x in range(20) for y in range(12)}
    game._update_fov()
    bot = balance_sim._Bot(game, balance_sim.POLICIES[policy])

    def add_enemy(position, **kwargs):
        foe = Fighter(
            name="Goblin",
            hp=30,
            max_hp=30,
            attack=4,
            defense=0,
            speed=10,
            position=position,
            key="goblin",
            **kwargs,
        )
        game.enemies.append(foe)
        game._update_fov()
        return foe

    return game, bot, add_enemy


def test_bot_whirlwinds_when_surrounded():
    game, bot, add_enemy = _open_bot_game()
    first = add_enemy((6, 5))
    second = add_enemy((5, 6))  # diagonal counts for whirlwind
    bot.act()
    assert first.hp < 30 and second.hp < 30
    assert game.ability_cooldown("whirlwind") > 0


def test_bot_dashes_out_of_telegraphed_shot():
    game, bot, add_enemy = _open_bot_game()
    # Below the dash threshold but above the potion threshold.
    game.player.hp = int(game.player.max_hp * 0.55)
    archer = add_enemy((9, 5))
    archer.aiming = True
    bot.act()
    assert game.player.position != (5, 5)
    assert game.ability_cooldown("dash") > 0


def test_bot_dash_away_respects_cooldown_and_traps():
    game, bot, add_enemy = _open_bot_game()
    foe = add_enemy((6, 5))
    assert bot._dash_away([foe])
    # Cooling down: a second dash is refused, position unchanged.
    pos = game.player.position
    assert not bot._dash_away([foe])
    assert game.player.position == pos


def test_cautious_outlives_aggressive_and_story_is_gentlest():
    # Small seed set, depth-capped so the test stays fast: the
    # cautious policy should reach at least as deep on average,
    # and Story should be gentler than Hard for the same policy.
    def mean_depth(difficulty, policy):
        return statistics.fmean(
            balance_sim.simulate_run(
                seed,
                difficulty=difficulty,
                policy=policy,
                target_depth=6,
            ).depth_reached
            for seed in range(6)
        )

    assert mean_depth("story", "cautious") >= mean_depth(
        "story", "aggressive"
    )
    assert mean_depth("story", "cautious") > mean_depth(
        "hard", "cautious"
    )


def _open_game():
    from aetherfall.core.map_gen import FLOOR, Room

    game = balance_sim.game_main.Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def _foe(position, **kwargs):
    from aetherfall.core.combat import Fighter

    return Fighter(
        name="Goblin", hp=30, max_hp=30, attack=4, defense=0,
        speed=10, position=position, key="goblin", **kwargs,
    )


def test_bot_whirlwinds_when_surrounded():
    game = _open_game()
    game.enemies = [_foe((6, 5)), _foe((5, 6))]
    game._update_fov()
    bot = balance_sim._Bot(game, balance_sim.POLICIES["cautious"])
    bot.act()
    # Both foes took melee damage in one turn: whirlwind, not a
    # single bump-attack.
    assert all(e.hp < 30 for e in game.enemies)
    assert game.ability_cooldown("whirlwind") > 0


def test_bot_dashes_away_from_telegraph():
    game = _open_game()
    archer = _foe((9, 5))
    archer.aiming = True
    game.enemies = [archer]
    game._update_fov()
    bot = balance_sim._Bot(game, balance_sim.POLICIES["cautious"])
    bot.act()
    # Dashed two tiles to explored floor farther from the archer.
    assert game.player.position != (5, 5)
    assert abs(game.player.position[0] - 5) + abs(
        game.player.position[1] - 5
    ) == 2
    assert game.ability_cooldown("dash") > 0
