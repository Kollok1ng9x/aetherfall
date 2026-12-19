"""Balance simulation (0.13.0): difficulty ordering, early pressure.

The harness in ``tools/balance_sim.py`` generates real floors across
seeds/depths and runs a scripted greedy hero through sequential
duels (see its docstring for the model). These tests lock the
0.13.0 intent: Story < Normal < Hard in simulated damage taken at
every depth, and new Normal's level-1/2 pressure measurably above
classic (pre-0.13.0) Normal — the playtest complaint was that the
early game did not bite. Story must stay at classic early numbers.
"""

import importlib.util
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from aetherfall.core.difficulty import DIFFICULTIES

_spec = importlib.util.spec_from_file_location(
    "balance_sim",
    Path(__file__).resolve().parents[1] / "tools" / "balance_sim.py",
)
balance_sim = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = balance_sim  # dataclasses resolve via sys.modules
_spec.loader.exec_module(balance_sim)

SEEDS = range(40)
LEVELS = (1, 2, 3, 5)


@pytest.fixture(scope="module")
def results():
    tables = {
        "story": DIFFICULTIES["story"],
        "classic": balance_sim.CLASSIC_NORMAL,
        "normal": DIFFICULTIES["normal"],
        "hard": DIFFICULTIES["hard"],
    }
    return {
        label: balance_sim.simulate(settings, seeds=SEEDS, levels=LEVELS)
        for label, settings in tables.items()
    }


def test_simulated_damage_orders_story_normal_hard(results):
    for level in LEVELS:
        story = results["story"][level].mean_damage
        normal = results["normal"][level].mean_damage
        hard = results["hard"][level].mean_damage
        assert story < normal < hard, (level, story, normal, hard)
        # Survival (clearing the floor with no healing) orders too.
        assert (
            results["story"][level].survival_rate
            >= results["normal"][level].survival_rate
            >= results["hard"][level].survival_rate
        ), level


def test_normal_early_pressure_measurably_exceeds_classic(results):
    # Level 1: flat base bonuses alone (same enemy count) raise mean
    # simulated damage by at least a quarter over classic Normal.
    classic_1 = results["classic"][1].mean_damage
    normal_1 = results["normal"][1].mean_damage
    assert results["normal"][1].mean_enemies == pytest.approx(
        results["classic"][1].mean_enemies
    )
    assert normal_1 >= classic_1 * 1.25, (classic_1, normal_1)
    # Level 2: extra spawns join the stat bonuses; at least 40% up
    # and visibly more enemies per floor.
    classic_2 = results["classic"][2].mean_damage
    normal_2 = results["normal"][2].mean_damage
    assert normal_2 >= classic_2 * 1.4, (classic_2, normal_2)
    assert (
        results["normal"][2].mean_enemies
        > results["classic"][2].mean_enemies + 1.5
    )
    # Hard's level 1 already fields extra spawns and bites hardest.
    assert (
        results["hard"][1].mean_enemies
        > results["normal"][1].mean_enemies + 1.5
    )


def test_story_early_game_matches_classic(results):
    # Story did not move in 0.13.0: level-1 composition and stats are
    # classic, so simulated level-1 damage is identical, and level 2
    # stays within a few percent (gentler growth only).
    assert results["story"][1].mean_damage == pytest.approx(
        results["classic"][1].mean_damage
    )
    assert results["story"][2].mean_damage <= (
        results["classic"][2].mean_damage * 1.05
    )


def test_simulation_is_deterministic():
    settings = DIFFICULTIES["normal"]
    first = balance_sim.simulate_floor(1234, 2, settings)
    second = balance_sim.simulate_floor(1234, 2, settings)
    assert first == second
    # The playtest seed itself: new Normal level 1 bites harder than
    # classic, and level 2 fields more enemies.
    classic_1 = balance_sim.simulate_floor(
        1234, 1, balance_sim.CLASSIC_NORMAL
    )
    normal_1 = balance_sim.simulate_floor(1234, 1, settings)
    assert normal_1.damage_taken > classic_1.damage_taken
    classic_2 = balance_sim.simulate_floor(
        1234, 2, balance_sim.CLASSIC_NORMAL
    )
    normal_2 = balance_sim.simulate_floor(1234, 2, settings)
    assert normal_2.enemies > classic_2.enemies
