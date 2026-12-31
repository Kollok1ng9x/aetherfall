"""Gambler's Chest: placement, wager choice, payouts, curse, saves."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.gambling_chest import (
    CURSE_STATUS_KEY,
    GAMBLER_CHANCE,
    GAMBLER_MIN_LEVEL,
    OUTCOME_WEIGHTS,
    OUTCOMES,
    GamblersChest,
    gamble_payout,
    gamblers_chest_stake,
    place_gamblers_chest,
)
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.run_stats import stats_from_data
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import get_status
from aetherfall.main import Game


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def open_game():
    game = Game(seed=42)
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


def chest(position=(6, 5), **kw):
    values = {
        "position": position,
        "stake": 60,
        "outcome": "win",
    }
    values.update(kw)
    return GamblersChest(**values)


def armed_game(outcome="win", gold=500, stake=60):
    """A game with an unplayed chest one step east of the hero."""
    game = open_game()
    game.gamblers_chest = chest(outcome=outcome, stake=stake)
    game.gold = gold
    game.player_move(1, 0)  # step onto the chest: the offer opens
    assert game.overlay == "gamblers_chest"
    return game


# -- stake and payout math ---------------------------------------------------


def test_stake_follows_the_forge_shrine_price_curve():
    # 30 + 10 per depth — the Forge Shrine's formula, depth for depth.
    assert gamblers_chest_stake(2) == 50
    assert gamblers_chest_stake(3) == 60
    assert gamblers_chest_stake(5) == 80
    assert gamblers_chest_stake(10) == 130
    assert gamblers_chest_stake(15) == 180


def test_payout_table():
    assert gamble_payout("jackpot", 60) == 180
    assert gamble_payout("win", 60) == 90
    # 1.5x rounds down: half a coin is the house's.
    assert gamble_payout("win", 55) == 82
    assert gamble_payout("push", 60) == 60
    assert gamble_payout("loss", 60) == 0
    assert gamble_payout("cursed", 60) == 0
    assert gamble_payout("bogus", 60) == 0


def test_outcome_weights_sum_to_100_and_match_the_table():
    assert sum(weight for _key, weight in OUTCOME_WEIGHTS) == 100
    assert [key for key, _w in OUTCOME_WEIGHTS] == list(OUTCOMES)
    weights = dict(OUTCOME_WEIGHTS)
    assert weights == {
        "jackpot": 5,
        "win": 25,
        "push": 20,
        "loss": 42,
        "cursed": 8,
    }
    # The house edge is real: expected payout is 0.725x the stake.
    expected = sum(
        weight * gamble_payout(key, 100)
        for key, weight in OUTCOME_WEIGHTS
    )
    assert expected == 7250  # per 100 plays at a 100 stake, in %


# -- placement (core) ----------------------------------------------------------


def _rooms():
    return [
        Room(x=1, y=1, width=4, height=4),
        Room(x=6, y=1, width=4, height=4),
        Room(x=6, y=7, width=4, height=4),
    ]


def test_place_gamblers_chest_rules(monkeypatch):
    grid = [[FLOOR] * 12 for _ in range(12)]
    # Below min level and on boss floors: nothing, even at 100%.
    monkeypatch.setattr(
        "aetherfall.core.gambling_chest.GAMBLER_CHANCE", 1.0
    )
    assert (
        place_gamblers_chest(
            grid, _rooms(), seed=1, level=GAMBLER_MIN_LEVEL - 1,
            occupied=set(),
        )
        is None
    )
    assert (
        place_gamblers_chest(
            grid, _rooms(), seed=1, level=5, occupied=set(),
            boss_floor=True,
        )
        is None
    )
    placed = place_gamblers_chest(
        grid, _rooms(), seed=1, level=3, occupied=set()
    )
    assert placed is not None
    assert placed.stake == gamblers_chest_stake(3)
    assert placed.outcome in OUTCOMES
    assert not placed.played
    # Never in the spawn room (rooms[0]).
    spawn_tiles = {
        (x, y)
        for y in range(1, 5)
        for x in range(1, 5)
    }
    assert placed.position not in spawn_tiles
    # Deterministic: same seed, same tile, stake, and roll.
    again = place_gamblers_chest(
        grid, _rooms(), seed=1, level=3, occupied=set()
    )
    assert (again.position, again.stake, again.outcome) == (
        placed.position,
        placed.stake,
        placed.outcome,
    )
    # Occupied tiles are never claimed.
    for seed in range(30):
        other = place_gamblers_chest(
            grid, _rooms(), seed=seed, level=6,
            occupied={placed.position},
        )
        assert other is None or other.position != placed.position


def test_placement_chance_is_rare():
    assert GAMBLER_CHANCE == 0.18
    grid = [[FLOOR] * 12 for _ in range(12)]
    placed = sum(
        place_gamblers_chest(
            grid, _rooms(), seed=seed, level=4, occupied=set()
        )
        is not None
        for seed in range(200)
    )
    # Seeded and deterministic: roughly one floor in five, never
    # most floors and never almost none.
    assert 15 <= placed <= 60


def test_outcome_distribution_matches_the_weights():
    grid = [[FLOOR] * 12 for _ in range(12)]
    counts = dict.fromkeys(OUTCOMES, 0)
    total = 0
    for seed in range(4000):
        placed = place_gamblers_chest(
            grid, _rooms(), seed=seed, level=4, occupied=set()
        )
        if placed is not None:
            counts[placed.outcome] += 1
            total += 1
    assert total > 500
    for key, weight in OUTCOME_WEIGHTS:
        share = counts[key] / total
        assert abs(share - weight / 100) < 0.045, (key, share)


# -- the wager at game level ---------------------------------------------------


def test_step_on_opens_the_offer_and_names_the_stake():
    game = armed_game()
    lines = game.gamblers_chest_lines()
    text = "\n".join(lines)
    assert "Gambler's Chest" in text
    assert "60" in text  # the stake, in plain words
    assert game.gold == 500  # opening the offer costs nothing


def test_walk_away_leaves_the_chest_live_and_reofferable():
    game = armed_game()
    assert game.decline_gamblers_chest()
    assert game.overlay is None
    assert not game.gamblers_chest.played
    assert game.gold == 500
    assert game.run_stats.gambles_played == 0
    # Step off and back on: the offer opens again, unchanged.
    game.player_move(-1, 0)
    assert game.overlay is None
    game.player_move(1, 0)
    assert game.overlay == "gamblers_chest"
    assert game.gamblers_chest.outcome == "win"


def test_unaffordable_stake_refuses_and_spends_nothing():
    game = armed_game(gold=59)  # one short of the 60 stake
    assert not game.choose_gamblers_chest()
    assert game.gold == 59
    assert not game.gamblers_chest.played
    assert game.run_stats.gambles_played == 0
    # The refusal is explained and the choice stays open.
    assert any("59" in line for line in game.log)
    assert game.overlay == "gamblers_chest"


@pytest.mark.parametrize(
    "outcome,net",
    [
        ("jackpot", 120),  # -60 stake, +180 back
        ("win", 30),  # -60 stake, +90 back
        ("push", 0),  # -60 stake, +60 back
        ("loss", -60),  # -60 stake, nothing back
        ("cursed", -60),  # -60 stake, nothing back, plus the curse
    ],
)
def test_playing_settles_the_roll(outcome, net):
    game = armed_game(outcome=outcome, gold=500)
    assert game.choose_gamblers_chest()
    assert game.gold == 500 + net
    assert game.gamblers_chest.played
    assert game.overlay is None
    assert game.run_stats.gambles_played == 1
    # Payouts count as gold earned; a loss earns nothing.
    assert game.run_stats.gold_earned == gamble_payout(outcome, 60)


def test_played_chest_is_spent_and_never_reoffers():
    game = armed_game(outcome="push")
    assert game.choose_gamblers_chest()
    gold_after = game.gold
    # Standing on it, stepping off and back on: no new offer.
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert game.overlay is None
    assert game.gold == gold_after
    assert game.run_stats.gambles_played == 1
    # And a direct second play is refused.
    game.overlay = "gamblers_chest"
    assert not game.choose_gamblers_chest()
    assert game.gold == gold_after


def test_cursed_outcome_applies_the_real_fatigue_curse():
    game = armed_game(outcome="cursed")
    assert get_status(game.player, CURSE_STATUS_KEY) is None
    defense_before = game.player.effective_defense
    assert game.choose_gamblers_chest()
    curse = get_status(game.player, CURSE_STATUS_KEY)
    assert curse is not None
    # The existing Fatigue status from data/status_effects.json:
    # -2 defense for 4 turns, via the normal status machinery.
    assert curse.defense_delta == -2
    assert curse.turns_remaining == 4
    # The derived defense modifier folds the status in at the
    # next buff refresh, exactly as a draught's fatigue does.
    game._refresh_buff_modifiers()
    assert game.player.effective_defense == defense_before - 2
    assert game.gold == 440


def test_non_cursed_outcomes_apply_no_status():
    for outcome in ("jackpot", "win", "push", "loss"):
        game = armed_game(outcome=outcome)
        assert game.choose_gamblers_chest()
        assert game.player.statuses == []


# -- never a mimic -------------------------------------------------------------


def test_gamblers_chest_is_never_a_mimic():
    # The dataclass has no mimic field at all: mimics belong to
    # the secret-room system alone, and this chest can never be
    # claimed by it.
    placed = chest()
    assert not hasattr(placed, "mimic")
    # Placement respects the occupied set the secret-room system
    # claims through, so the two never share a tile: with every
    # candidate but one claimed by a "secret chest", the chest
    # takes the free tile or none.
    grid = [[FLOOR] * 12 for _ in range(12)]
    rooms = _rooms()
    all_tiles = {
        (x, y)
        for room in rooms[1:]
        for y in range(room.y, room.y + room.height)
        for x in range(room.x, room.x + room.width)
    }
    free = (7, 2)
    taken = all_tiles - {free}
    for seed in range(50):
        other = place_gamblers_chest(
            grid, rooms, seed=seed, level=4, occupied=taken
        )
        assert other is None or other.position == free


def test_generated_floors_respect_the_gates():
    # Real generation: the chest appears on some level-2+ floors,
    # never on a boss floor (5) and never on a cursed floor.
    seen = 0
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        if game.gamblers_chest is not None:
            seen += 1
            assert game.floor_curse is None
            assert game.gamblers_chest.position not in {
                game.stairs,
                game.player.position,
            }
    assert seen > 0
    for seed in range(30):
        game = Game(seed=seed)
        game.level = 5  # boss floor
        game._generate_level()
        assert game.gamblers_chest is None
        game.level = 1  # below min level
        game._generate_level()
        assert game.gamblers_chest is None


# -- minimap and rendering -----------------------------------------------------


def test_minimap_marks_the_chest_until_played():
    game = open_game()
    game.gamblers_chest = chest()
    game.explored = {(6, 5)}
    assert game.minimap_markers()["chest"] == (6, 5)
    game.gamblers_chest.played = True
    assert game.minimap_markers()["chest"] is None
    # Unexplored: no marker, like every other chest.
    game.gamblers_chest.played = False
    game.explored = set()
    assert game.minimap_markers()["chest"] is None


def test_gamblers_chest_draws_in_both_modes_and_palettes():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    for mode in (sprites.RENDERER_SPRITES, sprites.RENDERER_SHAPES):
        for palette in (
            PALETTE_DEFAULT,
            PALETTE_COLORBLIND,
            PALETTE_HIGH_CONTRAST,
        ):
            for played in (False, True):
                sprites.draw_gamblers_chest(
                    screen,
                    chest(played=played),
                    font,
                    tile=32,
                    mode=mode,
                    palette=palette,
                )
    # Its color is its own in every palette, distinct from loot.
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "gamblers_chest") != semantic_color(
            palette, "chest"
        )
    # The glyph collides with no item/trap glyph on the board.
    assert chest().glyph == "¢"


# -- saves ---------------------------------------------------------------------


def _game_with_chest():
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        if game.gamblers_chest is not None:
            return game
    raise AssertionError("no gambler's chest in 200 seeded floors")


def test_save_round_trip_unplayed_chest():
    game = _game_with_chest()
    before = game.gamblers_chest
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    after = loaded.gamblers_chest
    assert after is not None
    assert (after.position, after.stake, after.outcome) == (
        before.position,
        before.stake,
        before.outcome,
    )
    assert not after.played
    # The roll survives the round trip exactly: playing the
    # loaded chest pays what the placed roll says.
    loaded.player.position = after.position
    loaded.gold = after.stake
    loaded._offer_gamblers_chest()
    assert loaded.choose_gamblers_chest()
    assert loaded.gold == gamble_payout(after.outcome, after.stake)


def test_save_round_trip_played_chest_and_counter():
    game = open_game()
    game.gamblers_chest = chest(outcome="jackpot")
    game.gold = 500
    game.player.position = (6, 5)
    game._offer_gamblers_chest()
    assert game.choose_gamblers_chest()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.gamblers_chest is not None
    assert loaded.gamblers_chest.played
    assert loaded.gamblers_chest.outcome == "jackpot"
    assert loaded.run_stats.gambles_played == 1
    assert loaded.gold == game.gold


def test_old_saves_without_the_chest_load():
    game = _game_with_chest()
    data = copy.deepcopy(game.to_save_data())
    data.pop("gamblers_chest", None)
    loaded = Game.from_save_data(data)
    assert loaded.gamblers_chest is None
    # Old run-stats data without the counter loads it as zero.
    stats = stats_from_data({"floors": [], "items": {}})
    assert stats is not None and stats.gambles_played == 0


def test_corrupt_chest_saves_are_rejected():
    game = _game_with_chest()
    data = copy.deepcopy(game.to_save_data())
    data["gamblers_chest"]["outcome"] = "rigged"
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["gamblers_chest"]["stake"] = 10**9
    with pytest.raises(SaveError):
        Game.from_save_data(data)


# -- summary -------------------------------------------------------------------


def test_summary_counts_gambles_played():
    game = open_game()
    assert not any(
        "Gambler's chests played" in line
        for line in game.summary_lines()
    )
    game.run_stats.gambles_played = 3
    game._sync_run_stats()
    assert any(
        "Gambler's chests played: 3" in line
        for line in game.summary_lines()
    )
