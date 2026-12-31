"""Wishing Well: placement, the wish choice, blessings, saves."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.minimap import (
    MARKER_SHAPES,
    MINIMAP_LEGEND_LINES,
    marker_points,
)
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.run_stats import stats_from_data
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import get_status
from aetherfall.core.wishing_well import (
    BLESSING_STATUS_KEYS,
    BLESSING_WEIGHTS,
    BLESSINGS,
    WELL_ARROWS,
    WELL_CHANCE,
    WELL_HEAL,
    WELL_MIN_LEVEL,
    WishingWell,
    place_wishing_well,
    wishing_well_cost,
)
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


def well(position=(6, 5), **kw):
    values = {
        "position": position,
        "cost": 50,
        "blessing": "healing",
    }
    values.update(kw)
    return WishingWell(**values)


def armed_game(blessing="healing", gold=500, cost=50):
    """A game with an unspent well one step east of the hero."""
    game = open_game()
    game.wishing_well = well(blessing=blessing, cost=cost)
    game.gold = gold
    game.player_move(1, 0)  # step onto the well: the offer opens
    assert game.overlay == "wishing_well"
    return game


# -- cost and pool math --------------------------------------------------------


def test_cost_follows_the_forge_family_curve():
    # 25 + 5 per depth — one rung under the forge shrine's imbue.
    assert wishing_well_cost(3) == 40
    assert wishing_well_cost(5) == 50
    assert wishing_well_cost(10) == 75
    assert wishing_well_cost(15) == 100


def test_blessing_weights_sum_to_100_and_match_the_table():
    assert sum(weight for _key, weight in BLESSING_WEIGHTS) == 100
    assert [key for key, _w in BLESSING_WEIGHTS] == list(BLESSINGS)
    weights = dict(BLESSING_WEIGHTS)
    assert weights == {
        "healing": 25,
        "regeneration": 20,
        "adrenaline": 15,
        "thorns": 15,
        "arrows": 15,
        "charting": 10,
    }
    # The status blessings are exactly the pool's status entries,
    # each naming a real status in data/status_effects.json.
    assert set(BLESSING_STATUS_KEYS) == {
        "regeneration",
        "adrenaline",
        "thorns",
    }
    assert set(BLESSING_STATUS_KEYS.values()) == set(
        BLESSING_STATUS_KEYS
    )


# -- placement (core) ----------------------------------------------------------


def _rooms():
    return [
        Room(x=1, y=1, width=4, height=4),
        Room(x=6, y=1, width=4, height=4),
        Room(x=6, y=7, width=4, height=4),
    ]


def test_place_wishing_well_rules(monkeypatch):
    grid = [[FLOOR] * 12 for _ in range(12)]
    # Below min level and on boss floors: nothing, even at 100%.
    monkeypatch.setattr(
        "aetherfall.core.wishing_well.WELL_CHANCE", 1.0
    )
    assert (
        place_wishing_well(
            grid, _rooms(), seed=1, level=WELL_MIN_LEVEL - 1,
            occupied=set(),
        )
        is None
    )
    assert (
        place_wishing_well(
            grid, _rooms(), seed=1, level=5, occupied=set(),
            boss_floor=True,
        )
        is None
    )
    placed = place_wishing_well(
        grid, _rooms(), seed=1, level=4, occupied=set()
    )
    assert placed is not None
    assert placed.cost == wishing_well_cost(4)
    assert placed.blessing in BLESSINGS
    assert not placed.spent
    # Never in the spawn room (rooms[0]).
    spawn_tiles = {
        (x, y)
        for y in range(1, 5)
        for x in range(1, 5)
    }
    assert placed.position not in spawn_tiles
    # Deterministic: same seed, same tile, cost, and blessing.
    again = place_wishing_well(
        grid, _rooms(), seed=1, level=4, occupied=set()
    )
    assert (again.position, again.cost, again.blessing) == (
        placed.position,
        placed.cost,
        placed.blessing,
    )
    # Occupied tiles are never claimed.
    for seed in range(30):
        other = place_wishing_well(
            grid, _rooms(), seed=seed, level=6,
            occupied={placed.position},
        )
        assert other is None or other.position != placed.position


def test_placement_chance_is_one_floor_in_four():
    assert WELL_CHANCE == 0.25
    grid = [[FLOOR] * 12 for _ in range(12)]
    placed = sum(
        place_wishing_well(
            grid, _rooms(), seed=seed, level=4, occupied=set()
        )
        is not None
        for seed in range(200)
    )
    # Seeded and deterministic: roughly one floor in four.
    assert 25 <= placed <= 80


def test_blessing_distribution_matches_the_weights():
    grid = [[FLOOR] * 12 for _ in range(12)]
    counts = dict.fromkeys(BLESSINGS, 0)
    total = 0
    for seed in range(4000):
        placed = place_wishing_well(
            grid, _rooms(), seed=seed, level=4, occupied=set()
        )
        if placed is not None:
            counts[placed.blessing] += 1
            total += 1
    assert total > 500
    for key, weight in BLESSING_WEIGHTS:
        share = counts[key] / total
        assert abs(share - weight / 100) < 0.045, (key, share)


# -- placement differential (game level) ---------------------------------------


def _floor_snapshot(game):
    return (
        tuple(tuple(row) for row in game.grid),
        game.player.position,
        game.stairs,
        tuple(sorted((e.position, e.name) for e in game.enemies)),
        tuple(sorted(i.position for i in game.items)),
        tuple(sorted(t.position for t in game.traps)),
        tuple(sorted(s.position for s in game.shrines)),
        (
            game.gamblers_chest.position
            if game.gamblers_chest is not None
            else None
        ),
        (
            game.portals.positions()
            if game.portals is not None
            else None
        ),
        (
            game.aether_font.position
            if game.aether_font is not None
            else None
        ),
    )


def test_enabling_the_well_moves_nothing_else(monkeypatch):
    """With the well's placement stubbed off, every seeded
    floor is byte-identical to the same floor with it on —
    the well only ever claims a tile nothing else wanted."""
    import aetherfall.main as main_module

    real_place = main_module.place_wishing_well
    snapshots_on = {}
    snapshots_off = {}
    for seed in range(40):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        snapshots_on[seed] = _floor_snapshot(game)
    monkeypatch.setattr(
        main_module, "place_wishing_well", lambda *a, **k: None
    )
    for seed in range(40):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        assert game.wishing_well is None
        snapshots_off[seed] = _floor_snapshot(game)
    monkeypatch.setattr(main_module, "place_wishing_well", real_place)
    assert snapshots_on == snapshots_off


def test_generated_floors_respect_the_gates():
    # Real generation: the well appears on some level-3+
    # floors, never on a boss floor (5) and never below 3.
    seen = 0
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        if game.wishing_well is not None:
            seen += 1
            assert game.wishing_well.position not in {
                game.stairs,
                game.player.position,
            }
            if game.gamblers_chest is not None:
                assert (
                    game.wishing_well.position
                    != game.gamblers_chest.position
                )
            if game.portals is not None:
                assert (
                    game.wishing_well.position
                    not in game.portals.positions()
                )
    assert seen > 0
    for seed in range(30):
        game = Game(seed=seed)
        game.level = 5  # boss floor
        game._generate_level()
        assert game.wishing_well is None
        game.level = 2  # below min level
        game._generate_level()
        assert game.wishing_well is None


# -- the wish at game level ----------------------------------------------------


def test_step_on_opens_the_offer_and_names_the_price():
    game = armed_game()
    lines = game.wishing_well_lines()
    text = "\n".join(lines)
    assert "Wishing Well" in text
    assert "50" in text  # the price, in plain words
    assert game.gold == 500  # opening the offer costs nothing


def test_walk_away_leaves_the_well_live_and_reofferable():
    game = armed_game(blessing="arrows")
    assert game.decline_wishing_well()
    assert game.overlay is None
    assert not game.wishing_well.spent
    assert game.gold == 500
    assert game.run_stats.wishes_made == 0
    # Step off and back on: the offer opens again, and the
    # blessing drawn at placement is unchanged.
    game.player_move(-1, 0)
    assert game.overlay is None
    game.player_move(1, 0)
    assert game.overlay == "wishing_well"
    assert game.wishing_well.blessing == "arrows"


def test_unaffordable_price_refuses_and_spends_nothing():
    game = armed_game(gold=49)  # one short of the 50 price
    assert not game.choose_wishing_well()
    assert game.gold == 49
    assert not game.wishing_well.spent
    assert game.run_stats.wishes_made == 0
    # The refusal is explained and the choice stays open.
    assert any("49" in line for line in game.log)
    assert game.overlay == "wishing_well"


def test_healing_blessing_restores_a_potions_worth():
    game = armed_game(blessing="healing")
    game.player.hp = game.player.max_hp - 30
    assert game.choose_wishing_well()
    # A health potion's heal (15), capped at max HP.
    assert game.player.hp == game.player.max_hp - 30 + WELL_HEAL
    assert game.gold == 450
    assert game.wishing_well.spent
    assert game.overlay is None
    assert game.run_stats.wishes_made == 1


def test_healing_blessing_caps_at_max_hp():
    game = armed_game(blessing="healing")
    game.player.hp = game.player.max_hp - 5
    assert game.choose_wishing_well()
    assert game.player.hp == game.player.max_hp


@pytest.mark.parametrize(
    "blessing,status_key,field,value",
    [
        ("regeneration", "regeneration", "healing_per_turn", 2),
        ("adrenaline", "adrenaline", "foes_half_pace", True),
        ("thorns", "thorns", "reflect_damage", 2),
    ],
)
def test_status_blessings_apply_the_real_status(
    blessing, status_key, field, value
):
    game = armed_game(blessing=blessing)
    assert get_status(game.player, status_key) is None
    assert game.choose_wishing_well()
    status = get_status(game.player, status_key)
    assert status is not None
    # The existing status at its data values, via apply_status.
    assert getattr(status, field) == value
    assert status.turns_remaining == 5
    assert game.gold == 450
    assert game.wishing_well.spent


def test_arrows_blessing_fills_the_quiver():
    game = armed_game(blessing="arrows")
    before = game.inventory.get("arrows", 0)
    assert game.choose_wishing_well()
    assert game.inventory["arrows"] == before + WELL_ARROWS
    assert game.gold == 450


def test_charting_blessing_charts_the_floor():
    game = armed_game(blessing="charting")
    assert not game._floor_fully_charted()
    assert game.choose_wishing_well()
    # The Scroll of Mapping's mechanism: the whole grid joins
    # the mapped set (geometry only — explored is untouched).
    assert game._floor_fully_charted()
    assert game.gold == 450


def test_spent_well_is_dry_and_never_reoffers():
    game = armed_game(blessing="arrows")
    assert game.choose_wishing_well()
    gold_after = game.gold
    arrows_after = game.inventory["arrows"]
    # Standing on it, stepping off and back on: no new offer.
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert game.overlay is None
    assert game.gold == gold_after
    assert game.inventory["arrows"] == arrows_after
    assert game.run_stats.wishes_made == 1
    # And a direct second wish is refused.
    game.overlay = "wishing_well"
    assert not game.choose_wishing_well()
    assert game.gold == gold_after


# -- minimap and rendering -----------------------------------------------------


def test_minimap_marks_the_well_until_spent():
    game = open_game()
    game.wishing_well = well()
    game.explored = {(6, 5)}
    assert game.minimap_markers()["wishing_well"] == ((6, 5), False)
    game.wishing_well.spent = True
    assert game.minimap_markers()["wishing_well"] == ((6, 5), True)
    # Unexplored: no marker, like every other feature.
    game.wishing_well.spent = False
    game.explored = set()
    assert game.minimap_markers()["wishing_well"] is None


def test_well_marker_shape_is_a_droplet_and_in_the_legend():
    assert MARKER_SHAPES["wishing_well"] == "droplet_outline"
    # Every silhouette stays distinct — the map's whole point.
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    points = marker_points("wishing_well", (10, 10), 5)
    assert len(points) == 7
    assert points[0] == (10, 5)  # the drop's point rides on top
    legend = " ".join(MINIMAP_LEGEND_LINES).lower()
    assert "drop" in legend and "well" in legend


def test_wishing_well_draws_in_both_modes_and_palettes():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    for mode in (sprites.RENDERER_SPRITES, sprites.RENDERER_SHAPES):
        for palette in (
            PALETTE_DEFAULT,
            PALETTE_COLORBLIND,
            PALETTE_HIGH_CONTRAST,
        ):
            for spent in (False, True):
                sprites.draw_wishing_well(
                    screen,
                    well(spent=spent),
                    font,
                    tile=32,
                    mode=mode,
                    palette=palette,
                )
    # Its colors resolve in every palette.
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "wishing_well")
        assert semantic_color(palette, "minimap_wishing_well")
    assert well().glyph == "°"


# -- saves ---------------------------------------------------------------------


def _game_with_well():
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        if game.wishing_well is not None:
            return game
    raise AssertionError("no wishing well in 200 seeded floors")


def test_save_round_trip_unspent_well():
    game = _game_with_well()
    before = game.wishing_well
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    after = loaded.wishing_well
    assert after is not None
    assert (after.position, after.cost, after.blessing) == (
        before.position,
        before.cost,
        before.blessing,
    )
    assert not after.spent
    # The draw survives the round trip exactly: wishing at the
    # loaded well grants the blessing placed with the floor,
    # never a re-roll.
    loaded.player.position = after.position
    loaded.gold = after.cost
    arrows_before = loaded.inventory.get("arrows", 0)
    hp_before = loaded.player.hp
    loaded._offer_wishing_well()
    assert loaded.choose_wishing_well()
    if after.blessing == "arrows":
        assert loaded.inventory["arrows"] == arrows_before + WELL_ARROWS
    elif after.blessing == "healing":
        assert loaded.player.hp >= hp_before
    elif after.blessing in BLESSING_STATUS_KEYS:
        assert (
            get_status(loaded.player, after.blessing) is not None
        )
    elif after.blessing == "charting":
        assert loaded._floor_fully_charted()


def test_save_round_trip_spent_well_and_counter():
    game = open_game()
    game.wishing_well = well(blessing="arrows")
    game.gold = 500
    game.player.position = (6, 5)
    game._offer_wishing_well()
    assert game.choose_wishing_well()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.wishing_well is not None
    assert loaded.wishing_well.spent
    assert loaded.wishing_well.blessing == "arrows"
    assert loaded.run_stats.wishes_made == 1
    assert loaded.gold == game.gold


def test_old_saves_without_the_well_load():
    game = _game_with_well()
    data = copy.deepcopy(game.to_save_data())
    data.pop("wishing_well", None)
    loaded = Game.from_save_data(data)
    assert loaded.wishing_well is None
    # Old run-stats data without the counter loads it as zero.
    stats = stats_from_data({"floors": [], "items": {}})
    assert stats is not None and stats.wishes_made == 0


def test_corrupt_well_saves_are_rejected():
    game = _game_with_well()
    data = copy.deepcopy(game.to_save_data())
    data["wishing_well"]["blessing"] = "jackpot"
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["wishing_well"]["cost"] = 10**9
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    # A well on the stairs is a tile placement never claims.
    data = copy.deepcopy(game.to_save_data())
    data["wishing_well"]["position"] = list(game.stairs)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


# -- summary -------------------------------------------------------------------


def test_summary_counts_wishes_made():
    game = open_game()
    assert not any(
        "Wishes made" in line for line in game.summary_lines()
    )
    game.run_stats.wishes_made = 2
    game._sync_run_stats()
    assert any(
        "Wishes made: 2" in line for line in game.summary_lines()
    )
