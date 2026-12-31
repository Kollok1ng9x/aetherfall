"""The victory loop: win at 15, then choose again every 15 depths.

Claiming the victory at the depth-15 offer ends the run exactly
as before. Descending into the loop banks the win, raises the
run's loop counter, and re-arms the same offer at depth 30, then
45 — each target a boss floor whose boss seals the stairs until
it falls. Falling in a loop records the run as a victory with the
loop reached and the final depth; the summary screen names the
loop. Old saves load unlooped.
"""

from aetherfall.core.records import load_history, load_victories
from aetherfall.core.run_modes import VICTORY_DEPTH, run_score
from aetherfall.core.victory_loop import (
    LOOP_SPAN,
    loop_target_depth,
    normalize_loop_count,
)
from aetherfall.main import Game

SECOND_TARGET = VICTORY_DEPTH + LOOP_SPAN  # 30


def arrive_at(game, depth):
    """Descend onto ``depth`` (no offer fires on arrival)."""
    game.level = depth - 1
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == depth
    assert not game.victory_pending


def clear_floor(game):
    """Fell the current floor's boss and take its stairs."""
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 0
    game.player.position = game.stairs
    game.descend()
    if game.pending_talents:
        assert game.choose_talent(0)


def win_first(game):
    arrive_at(game, VICTORY_DEPTH)
    clear_floor(game)
    assert game.victory_pending and game.victory_achieved
    assert game.level == VICTORY_DEPTH and game.loop_count == 0


def reach_loop_offer(game, target):
    """Travel to ``target`` and clear it: the loop offer fires."""
    arrive_at(game, target)
    clear_floor(game)
    assert game.victory_pending and game.victory_achieved
    assert game.level == target


def make_game(tmp_path, **kwargs):
    return Game(
        seed=7,
        records_path=tmp_path / "records.json",
        history_path=tmp_path / "history.json",
        **kwargs,
    )


# -- pure rules ---------------------------------------------------------


def test_loop_target_depths():
    assert loop_target_depth(None, 0) is None
    assert loop_target_depth(None, 3) is None
    assert loop_target_depth(VICTORY_DEPTH, 0) == VICTORY_DEPTH
    assert loop_target_depth(VICTORY_DEPTH, 1) == SECOND_TARGET
    assert loop_target_depth(VICTORY_DEPTH, 2) == VICTORY_DEPTH + 30
    assert loop_target_depth(VICTORY_DEPTH, -2) == VICTORY_DEPTH


def test_normalize_loop_count():
    assert normalize_loop_count(0) == 0
    assert normalize_loop_count(4) == 4
    assert normalize_loop_count(-1) == 0
    assert normalize_loop_count(True) == 0
    assert normalize_loop_count("2") == 0
    assert normalize_loop_count(None) == 0


# -- the choice at the first offer --------------------------------------


def test_first_offer_names_the_loop_choice(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    banner = game.victory_banner_lines()
    assert "Victory" in banner[0]
    assert "loop 1" in banner[2]
    assert "claim victory" in banner[2] or "finish run" in banner[2]
    assert any("loop 1" in line for line in game.log)


def test_claim_at_first_offer_unchanged(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    assert game.finish_victory()
    assert game.run_finished and game.loop_count == 0
    assert load_victories(tmp_path / "records.json") == {"normal": 1}
    history = load_history(tmp_path / "history.json")
    assert len(history) == 1
    assert history[0].outcome == "victory"
    assert history[0].depth == VICTORY_DEPTH
    assert history[0].loop_count == 0
    assert not any(
        "Loop reached" in line for line in game.summary_lines()
    )


def test_descend_into_loop_banks_and_counts(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    assert game.descend_into_loop()
    assert game.loop_count == 1
    assert not game.victory_pending and not game.run_finished
    # The offer is spent: neither choice answers twice.
    assert not game.descend_into_loop()
    assert not game.continue_endless()
    assert not game.finish_victory()
    # The banked win is not recorded yet — the run is still going.
    assert load_victories(tmp_path / "records.json") == {}
    assert load_history(tmp_path / "history.json") == []
    # A fresh descend takes the stairs for real, with no re-offer.
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == VICTORY_DEPTH + 1
    assert not game.victory_pending


# -- the re-armed offer ---------------------------------------------------


def test_second_victory_arms_exactly_at_plus_15(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    assert game.descend_into_loop()
    # No offer anywhere short of the new target: descend through
    # the loop's floors, arriving at 30 without one.
    for depth in (20, 25, SECOND_TARGET - 1):
        arrive_at(game, depth)
    # Depth 30's boss seals the stairs like any boss floor.
    game.player.position = game.stairs
    game.descend()
    assert game.level == SECOND_TARGET and not game.victory_pending
    # Fell it and take the stairs: the loop offer fires.
    clear_floor(game)
    assert game.victory_pending and game.level == SECOND_TARGET
    assert game.loop_count == 1  # rises only when the loop is chosen
    banner = game.victory_banner_lines()
    assert "loop 1" in banner[0]
    assert "loop 2" in banner[2]


def test_claim_in_loop_records_victory_with_loop(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    assert game.descend_into_loop()
    reach_loop_offer(game, SECOND_TARGET)
    assert game.finish_victory()
    assert game.run_finished and game.loop_count == 1
    assert load_victories(tmp_path / "records.json") == {"normal": 1}
    history = load_history(tmp_path / "history.json")
    assert len(history) == 1
    assert history[0].outcome == "victory"
    assert history[0].depth == SECOND_TARGET
    assert history[0].loop_count == 1
    assert "loop 1" in history[0].describe("Normal", "Wanderer")
    assert any(
        line == "Loop reached: 1" for line in game.summary_lines()
    )


def test_third_offer_arms_at_plus_30(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    assert game.descend_into_loop()
    reach_loop_offer(game, SECOND_TARGET)
    assert game.descend_into_loop()
    assert game.loop_count == 2
    reach_loop_offer(game, VICTORY_DEPTH + 2 * LOOP_SPAN)
    assert game.loop_count == 2


# -- death in a loop ------------------------------------------------------


def test_death_in_loop_records_victory_and_loop(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    assert game.descend_into_loop()
    reach_loop_offer(game, SECOND_TARGET)
    assert game.descend_into_loop()
    assert game.loop_count == 2
    game.player.hp = 0
    game._announce_death()
    game._announce_death()  # exactly-once recording
    assert load_victories(tmp_path / "records.json") == {"normal": 1}
    history = load_history(tmp_path / "history.json")
    assert len(history) == 1
    entry = history[0]
    assert entry.outcome == "fallen" and entry.victory
    assert entry.depth == SECOND_TARGET
    assert entry.loop_count == 2
    assert "won" in entry.describe("Normal", "Wanderer")
    assert "loop 2" in entry.describe("Normal", "Wanderer")
    summary = game.summary_lines()
    assert any(line == "Loop reached: 2" for line in summary)
    assert "(won)" in game.run_summary()


# -- score ------------------------------------------------------------------


def test_loop_scores_through_depth(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    first_score = game.score
    assert first_score == run_score(
        VICTORY_DEPTH, game.enemies_defeated, victory=True
    )
    assert game.descend_into_loop()
    # The counter itself adds nothing; depth pays through the
    # existing formula (1000 per depth past the first).
    assert game.score == first_score
    arrive_at(game, SECOND_TARGET)
    assert game.score == run_score(
        SECOND_TARGET, game.enemies_defeated, victory=True
    )
    assert game.score > first_score


# -- modes and saves --------------------------------------------------------


def test_endless_mode_never_loops(tmp_path):
    game = make_game(tmp_path, run_mode="endless")
    arrive_at(game, VICTORY_DEPTH)
    clear_floor(game)
    assert not game.victory_pending and game.loop_count == 0
    assert not game.descend_into_loop()


def test_loop_save_round_trip(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    assert game.descend_into_loop()
    arrive_at(game, 20)
    data = game.to_save_data()
    assert data["loop_count"] == 1
    loaded = Game.from_save_data(data)
    assert loaded.loop_count == 1
    assert loaded.victory_achieved
    # The loaded run's offer still arms at depth 30.
    reach_loop_offer(loaded, SECOND_TARGET)


def test_old_save_loads_unlooped(tmp_path):
    game = make_game(tmp_path)
    win_first(game)
    assert game.descend_into_loop()
    data = game.to_save_data()
    data.pop("loop_count")
    loaded = Game.from_save_data(data)
    assert loaded.loop_count == 0


def test_loop_strings_render_in_spanish(tmp_path):
    game = make_game(tmp_path, lang="es")
    win_first(game)
    assert game.descend_into_loop()
    reach_loop_offer(game, SECOND_TARGET)
    assert any("Bucle 1" in line for line in game.log)
    assert game.finish_victory()
    assert any(
        line == "Bucle alcanzado: 1" for line in game.summary_lines()
    )
