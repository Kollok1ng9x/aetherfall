"""Victory at depth 15: clear the floor, then choose.

The Expedition win fires exactly when the hero defeats the
depth-15 boss and takes the stairs down from depth 15 — not on
arriving at the floor. Finishing records the run as a victory;
continuing endless banks the win and suppresses any re-offer.
Wins are recorded separately from deaths, on every difficulty,
and a run already past depth 15 (an old save) is never
retroactively won.
"""

import pytest

from aetherfall.core.records import (
    load_records,
    load_victories,
    update_record,
)
from aetherfall.core.run_modes import VICTORY_DEPTH
from aetherfall.main import Game


def arrive_at_victory_depth(game):
    game.level = VICTORY_DEPTH - 1
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == VICTORY_DEPTH


def clear_victory_floor(game):
    """Fell the depth-15 boss and take its stairs."""
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 0
    game.player.position = game.stairs
    game.descend()
    if game.pending_talents:
        assert game.choose_talent(0)


def win(game):
    arrive_at_victory_depth(game)
    clear_victory_floor(game)
    assert game.victory_pending and game.victory_achieved
    assert game.level == VICTORY_DEPTH


def descend_from(game, level):
    game.level = level
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == level + 1


def test_arrival_alone_does_not_win_and_boss_seals_stairs():
    game = Game(seed=7)
    arrive_at_victory_depth(game)
    assert not game.victory_achieved and not game.victory_pending
    # The living boss seals the stairs: no descent, no victory.
    turns = game.turn_count
    game.player.position = game.stairs
    game.descend()
    assert game.level == VICTORY_DEPTH and game.turn_count == turns
    assert not game.victory_pending
    assert any("seals the stairs" in line for line in game.log)


@pytest.mark.parametrize("difficulty", ["story", "normal", "hard"])
def test_victory_on_every_difficulty(difficulty):
    game = Game(seed=7, difficulty=difficulty)
    win(game)
    summary = game.run_summary()
    assert game.difficulty_label in summary
    assert f"depth {VICTORY_DEPTH}" in summary
    assert "seed 7" in summary and "(won)" in summary
    assert "Victory" in game.victory_banner_lines()[0]
    assert "victory" in game.share_summary_line()


def test_endless_choice_suppresses_reoffer():
    game = Game(seed=7)
    win(game)
    assert game.continue_endless()
    assert not game.continue_endless()  # the offer is spent
    for level in (VICTORY_DEPTH, VICTORY_DEPTH + 1, 19, 24):
        descend_from(game, level)
        assert game.victory_achieved and not game.victory_pending


def test_finish_records_win_separately_from_deaths(tmp_path):
    records = tmp_path / "records.json"
    # An existing deeper best, set by a run that fell at depth 20.
    update_record(
        records, "normal", depth=20, kills=50, turns=900, seed=3
    )
    game = Game(
        seed=7,
        records_path=records,
        history_path=tmp_path / "history.json",
    )
    win(game)
    assert game.finish_victory()
    # The win is counted as a win...
    assert load_victories(records) == {"normal": 1}
    # ...and the deeper death best is not corrupted by it.
    best = load_records(records)["normal"]
    assert best.depth == 20 and best.kills == 50 and not best.victory
    # A later death adds no victory.
    fallen = Game(
        seed=8,
        records_path=records,
        history_path=tmp_path / "history.json",
    )
    fallen.player.hp = 0
    fallen._announce_death()
    assert load_victories(records) == {"normal": 1}


def test_old_save_past_victory_depth_never_triggers(tmp_path):
    game = Game(
        seed=7,
        records_path=tmp_path / "records.json",
        history_path=tmp_path / "history.json",
    )
    win(game)
    assert game.continue_endless()
    descend_from(game, VICTORY_DEPTH)
    descend_from(game, VICTORY_DEPTH + 1)
    assert game.level == VICTORY_DEPTH + 2
    data = game.to_save_data()
    # A pre-feature save has none of the victory fields.
    for field in (
        "run_mode", "victory_achieved", "victory_pending",
        "run_finished", "run_recorded",
    ):
        data.pop(field)
    loaded = Game.from_save_data(data)
    assert loaded.level == VICTORY_DEPTH + 2
    assert not loaded.victory_achieved and not loaded.victory_pending
    # Descending further never retroactively offers the win.
    descend_from(loaded, VICTORY_DEPTH + 2)
    assert not loaded.victory_achieved and not loaded.victory_pending


def test_pending_victory_survives_save_round_trip():
    game = Game(seed=7)
    win(game)
    loaded = Game.from_save_data(game.to_save_data())
    assert loaded.victory_pending and loaded.victory_achieved
    assert loaded.level == VICTORY_DEPTH
    assert loaded.finish_victory() and loaded.run_finished
