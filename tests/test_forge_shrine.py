"""Forge shrine: placement, imbue choice, re-roll, saves, minimap."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.enchantments import (
    apply_enchantment,
    enchantment_by_key,
)
from aetherfall.core.items import equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.minimap import MARKER_SHAPES, marker_points
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
    shrine_color,
)
from aetherfall.core.run_stats import stats_from_data
from aetherfall.core.shrines import (
    Shrine,
    ShrineSettings,
    forge_offer_state,
    forge_shrine_cost,
    place_forge_shrine,
    resolve_forge_offer,
    shrine_settings_from_template,
)
from aetherfall.main import (
    Game,
    load_enchantments,
    load_enemy_templates,
    load_item_templates,
    load_shrine_settings,
    load_shrine_templates,
    load_trap_templates,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


class FakeSounds:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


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


def forge(position=(6, 5), **kw):
    values = {
        "key": "forge_shrine",
        "name": "Forge Shrine",
        "position": position,
        "color": (255, 150, 70),
        "glyph": "†",
        "effect": "forge",
        "offered_enchant": "plus_one",
    }
    values.update(kw)
    return Shrine(**values)


def gear(key, enchant_key="", position=(5, 5)):
    item = item_from_template(key, load_item_templates()[key], position)
    if enchant_key:
        apply_enchantment(
            item, enchantment_by_key(load_enchantments(), enchant_key)
        )
    return item


def arm(game, key="sword", enchant_key=""):
    equipped, _message, _replaced = equip_weapon(
        game.player, gear(key, enchant_key)
    )
    assert equipped


def cost_at(level):
    return forge_shrine_cost(load_shrine_settings("forge_shrine"), level)


# -- data and cost math ------------------------------------------------------


def test_forge_shrine_data_and_settings_are_data_driven():
    templates = load_shrine_templates()
    entry = templates["forge_shrine"]
    assert entry["name"] == "Forge Shrine"
    assert entry["effect"] == "forge"
    assert entry["min_level"] == 3
    assert entry["chance"] == 0.3
    assert entry["forge_base_cost"] == 30
    assert entry["forge_cost_per_level"] == 10
    settings = load_shrine_settings("forge_shrine")
    assert settings.effect == "forge"
    assert settings.glyph == "†"
    assert settings.forge_base_cost == 30
    assert settings.forge_cost_per_level == 10
    # The glyph collides with nothing else on the board.
    used = set(sprites._ITEM_GLYPHS.values())
    used.update(t["glyph"] for t in load_trap_templates().values())
    used.update({"+", ">", "H", "&", "§", "Ω", "F", "c", "g", "@"})
    used.update(
        t["name"][:1].upper() for t in load_enemy_templates().values()
    )
    assert settings.glyph not in used
    # A template without the cost fields falls back to the defaults.
    bare = shrine_settings_from_template(
        "forge_shrine", {"effect": "forge"}
    )
    assert bare.forge_base_cost == 30
    assert bare.forge_cost_per_level == 10
    # A non-forge kind never carries forge prices.
    heal = shrine_settings_from_template("healing_shrine", None)
    assert heal.forge_base_cost == 0 and heal.forge_cost_per_level == 0


def test_forge_cost_scales_with_depth():
    settings = load_shrine_settings("forge_shrine")
    # 30 + 10 per depth, from the data file.
    assert forge_shrine_cost(settings, 3) == 60
    assert forge_shrine_cost(settings, 5) == 80
    assert forge_shrine_cost(settings, 10) == 130
    assert forge_shrine_cost(settings, 15) == 180
    # The formula is data-driven, not hardcoded.
    custom = ShrineSettings(
        key="forge_shrine",
        effect="forge",
        forge_base_cost=50,
        forge_cost_per_level=5,
    )
    assert forge_shrine_cost(custom, 4) == 70


# -- placement (core) ----------------------------------------------------------


def _rooms():
    return [
        Room(x=1, y=1, width=4, height=4),
        Room(x=6, y=1, width=4, height=4),
        Room(x=6, y=7, width=4, height=4),
    ]


def test_place_forge_shrine_rules():
    grid = [[FLOOR] * 12 for _ in range(12)]
    settings = ShrineSettings(
        key="forge_shrine",
        effect="forge",
        min_level=3,
        chance=1.0,
        forge_base_cost=30,
        forge_cost_per_level=10,
    )
    enchantments = load_enchantments()
    # Below min level: nothing.
    assert (
        place_forge_shrine(
            grid, _rooms(), settings, seed=1, level=2,
            occupied=set(), enchantments=enchantments,
        )
        is None
    )
    placed = place_forge_shrine(
        grid, _rooms(), settings, seed=1, level=3,
        occupied=set(), enchantments=enchantments,
    )
    assert placed is not None and placed.effect == "forge"
    # At level 3 only +1 is a legal weapon enchantment.
    assert placed.offered_enchant == "plus_one"
    # Deterministic: same seed, same tile and offer.
    again = place_forge_shrine(
        grid, _rooms(), settings, seed=1, level=3,
        occupied=set(), enchantments=enchantments,
    )
    assert (again.position, again.offered_enchant) == (
        placed.position,
        placed.offered_enchant,
    )
    # Occupied tiles are never claimed.
    for seed in range(30):
        shrine = place_forge_shrine(
            grid, _rooms(), settings, seed=seed, level=6,
            occupied={placed.position}, enchantments=enchantments,
        )
        assert shrine is None or shrine.position != placed.position
    # At higher depths the lifesteal and frostbrand offers join.
    offers = {
        place_forge_shrine(
            grid, _rooms(), settings, seed=seed, level=6,
            occupied=set(), enchantments=enchantments,
        ).offered_enchant
        for seed in range(40)
    }
    assert offers == {
        "plus_one", "lifesteal", "frostbrand", "stormbrand", "venombrand",
        "voidbrand", "dawnbrand", "riftbrand", "reaperbrand",
    }
    # No legal enchantment at all: no shrine, rather than a dead one.
    assert (
        place_forge_shrine(
            grid, _rooms(), settings, seed=1, level=9,
            occupied=set(), enchantments=(),
        )
        is None
    )


def test_resolve_forge_offer_rerolls_once_and_sticks():
    enchantments = load_enchantments()
    shrine = forge(offered_enchant="plus_one")
    # Carrying something else (or nothing): the offer stands.
    assert (
        resolve_forge_offer(
            shrine, "lifesteal", enchantments,
            level=6, rng=random.Random(1),
        )
        == "plus_one"
    )
    assert not shrine.offer_rerolled
    # Carrying the offered enchantment: one re-roll, excluding it.
    # (Seed 7: the draw lands on lifesteal with riftbrand in the
    # pool; seed 9 drew riftbrand once riftbrand joined, and seed
    # 7 had drawn lifesteal in the dawnbrand era before that.)
    assert (
        resolve_forge_offer(
            shrine, "plus_one", enchantments,
            level=6, rng=random.Random(7),
        )
        == "lifesteal"
    )
    assert shrine.offer_rerolled and shrine.offered_enchant == "lifesteal"
    # A second resolution never re-rolls again.
    assert (
        resolve_forge_offer(
            shrine, "lifesteal", enchantments,
            level=6, rng=random.Random(2),
        )
        == "lifesteal"
    )
    # At level 3 nothing else is legal: the offer stands (void).
    low = forge(offered_enchant="plus_one")
    assert (
        resolve_forge_offer(
            low, "plus_one", enchantments,
            level=3, rng=random.Random(1),
        )
        == "plus_one"
    )
    assert low.offer_rerolled


# -- generation -----------------------------------------------------------------


def test_generation_forge_shrines_from_level_three():
    for seed in range(30):
        for level in (1, 2):
            game = Game(seed=seed)
            game.level = level
            game._generate_level()
            assert not any(
                s.effect == "forge" for s in game.shrines
            )
    present = 0
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        forges = [s for s in game.shrines if s.effect == "forge"]
        assert len(forges) <= 1
        if forges:
            present += 1
            # The offer is always a legal weapon enchantment here.
            assert forges[0].offered_enchant in (
                "plus_one",
                "lifesteal",
                "frostbrand",
                "stormbrand",
                "venombrand",
                "voidbrand",
                "dawnbrand",
                "riftbrand",
                "reaperbrand",
            )
    # 30% chance: some floors, not every floor.
    assert 30 <= present <= 90


def _floor_snapshot(game):
    return (
        [row[:] for row in game.grid],
        [(r.x, r.y, r.width, r.height) for r in game.rooms],
        game.player.position,
        game.stairs,
        [(e.key, e.position) for e in game.enemies],
        [(i.key, i.position) for i in game.items],
        [(t.key, t.position) for t in game.traps],
        [
            (s.key, s.position)
            for s in game.shrines
            if s.effect != "forge"
        ],
    )


def test_forge_placement_never_changes_a_seeds_floor(monkeypatch):
    # The forge shrine has its own stream and claims only its own
    # tile: removing it leaves the layout, spawns, and the other
    # shrines exactly as they were.
    for seed in (1, 7, 42, 1234):
        for level in (3, 5, 6, 10):
            with_forge = Game(seed=seed)
            with_forge.level = level
            with_forge._generate_level()
            monkeypatch.setattr(
                Game,
                "_spawn_forge_shrine",
                lambda self, healing=None, ward=None: None,
            )
            without = Game(seed=seed)
            without.level = level
            without._generate_level()
            monkeypatch.undo()
            assert not any(
                s.effect == "forge" for s in without.shrines
            )
            assert _floor_snapshot(without) == _floor_snapshot(
                with_forge
            )


# -- stepping on and the choice -------------------------------------------------


def test_stepping_on_forge_shrine_opens_choice_and_costs_the_turn():
    game = open_game()
    game.level = 5
    arm(game)
    altar = forge()
    game.shrines = [altar]
    game.sounds = FakeSounds()
    turns = game.turn_count
    game.player_move(1, 0)
    assert game.player.position == (6, 5)
    assert game.overlay == "forge_shrine"
    assert game.turn_count == turns + 1
    assert not altar.spent and game.gold == 0
    assert "shrine" in game.sounds.played
    lines = game.forge_shrine_lines()
    assert any("Forge Shrine" in line for line in lines)
    # The offer names the enchantment and its price in plain words.
    assert any("+1" in line and "80 gold" in line for line in lines)
    assert any("carries no enchantment" in line for line in lines)


def test_imbue_applies_a_real_enchantment_and_spends_the_shrine():
    game = open_game()
    game.level = 5
    arm(game)
    altar = forge()
    game.shrines = [altar]
    game.gold = 200
    base_bonus = game.player.weapon_bonus
    game.player_move(1, 0)
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "plus_one"
    # +1 is a real enchantment: the bonus and the name move.
    assert game.player.weapon_bonus == base_bonus + 1
    assert game.player.weapon_name == "Sword +1"
    assert game.gold == 200 - cost_at(5)
    assert altar.spent
    assert game.run_stats.forge_imbues == 1
    assert game.overlay is None
    assert any("imbues" in m for m in game.log)


def test_imbue_lifesteal_sets_the_lifesteal_flag():
    game = open_game()
    game.level = 8
    arm(game, "axe")
    altar = forge(offered_enchant="lifesteal")
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "lifesteal"
    assert game.player.weapon_lifesteal == 1
    assert "Vampiric" in game.player.weapon_name


def test_replace_requires_confirm_and_decline_is_free():
    game = open_game()
    game.level = 6
    arm(game, "sword", "lifesteal")
    altar = forge(offered_enchant="plus_one")
    game.shrines = [altar]
    game.gold = 300
    game.player_move(1, 0)
    lines = game.forge_shrine_lines()
    # Both enchantments are named before any gold moves.
    assert any(
        "replace Vampiric with +1" in line for line in lines
    )
    assert any("carries Vampiric" in line for line in lines)
    # Declining keeps the old enchantment and costs nothing.
    assert game.decline_forge_shrine()
    assert game.player.weapon_enchant == "lifesteal"
    assert game.player.weapon_lifesteal == 1
    assert game.gold == 300 and not altar.spent
    assert game.run_stats.forge_imbues == 0
    # Stepping off and back on reopens the same offer; confirming
    # now replaces — the old trait is gone, not stacked.
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert game.overlay == "forge_shrine"
    assert altar.offered_enchant == "plus_one"
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "plus_one"
    assert game.player.weapon_lifesteal == 0
    assert game.gold == 300 - cost_at(6)


def test_duplicate_offer_rerolls_on_step_and_sticks():
    game = open_game()
    game.level = 6
    arm(game, "sword", "plus_one")
    altar = forge(offered_enchant="plus_one")
    game.shrines = [altar]
    game.gold = 300
    game.player_move(1, 0)
    # The forge re-rolled its offer once, to a different legal
    # weapon enchantment (stormbrand, with the current pool and
    # the game's seeded stream; it was venombrand before
    # dawnbrand joined the pool).
    assert altar.offer_rerolled
    assert altar.offered_enchant == "stormbrand"
    # Closing and reopening never re-rolls or changes the offer.
    assert game.decline_forge_shrine()
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert altar.offered_enchant == "stormbrand"
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "stormbrand"


def test_void_offer_when_nothing_else_is_legal():
    game = open_game()
    game.level = 3  # only plus_one is legal at this depth
    arm(game, "sword", "plus_one")
    altar = forge(offered_enchant="plus_one")
    game.shrines = [altar]
    game.gold = 300
    game.player_move(1, 0)
    assert altar.offer_rerolled
    assert altar.offered_enchant == "plus_one"
    assert forge_offer_state(altar, game.player) == "void"
    lines = game.forge_shrine_lines()
    assert any("nothing new" in line for line in lines)
    # Nothing can be bought; nothing is spent; the shrine stays.
    assert not game.choose_forge_shrine()
    assert game.gold == 300 and not altar.spent
    assert game.player.weapon_enchant == "plus_one"
    assert game.run_stats.forge_imbues == 0


def test_no_weapon_and_no_gold_refuse_without_spending():
    game = open_game()
    game.level = 5
    altar = forge()
    game.shrines = [altar]
    game.gold = 300
    # No melee weapon equipped: the forge has nothing to work on.
    game.player_move(1, 0)
    assert game.overlay == "forge_shrine"
    assert forge_offer_state(altar, game.player) == "no_weapon"
    assert any(
        "no melee weapon" in line for line in game.forge_shrine_lines()
    )
    assert not game.choose_forge_shrine()
    assert game.gold == 300 and not altar.spent
    assert game.decline_forge_shrine()
    # Armed but short of the price: refused, gold untouched.
    arm(game)
    game.gold = cost_at(5) - 1
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert not game.choose_forge_shrine()
    assert game.gold == cost_at(5) - 1 and not altar.spent
    assert game.player.weapon_enchant == ""
    assert any("wants" in m and "gold" in m for m in game.log)


def test_one_imbue_per_shrine_then_ordinary_floor():
    game = open_game()
    game.level = 5
    arm(game)
    altar = forge()
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_forge_shrine()
    # Stepping off and back onto the spent shrine opens nothing.
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert game.overlay is None
    assert any("spent and quiet" in m for m in game.log)
    assert game.run_stats.forge_imbues == 1
    assert game.gold == 500 - cost_at(5)


def test_forge_choice_is_free_and_step_is_the_turn():
    game = open_game()
    game.level = 5
    arm(game)
    altar = forge()
    game.shrines = [altar]
    game.gold = 200
    game.player_move(1, 0)
    turns = game.turn_count
    # Reading, declining, and confirming never consume a turn.
    game.forge_shrine_lines()
    assert game.turn_count == turns
    assert game.choose_forge_shrine()
    assert game.turn_count == turns


# -- run summary ------------------------------------------------------------------


def test_run_summary_counts_forge_imbues():
    game = open_game()
    game.run_stats.forge_imbues = 2
    game.player.hp = 0
    game._announce_death()
    lines = game.summary_lines()
    assert any(
        line == "Forge Shrine imbues: 2" for line in lines
    )
    # Zero imbues: no row (the summary only names what happened).
    game2 = open_game()
    game2.player.hp = 0
    game2._announce_death()
    assert not any("imbues" in line for line in game2.summary_lines())
    # The counter round-trips through the run-stats blob.
    stats = stats_from_data(game.run_stats.to_data())
    assert stats is not None and stats.forge_imbues == 2


# -- minimap ----------------------------------------------------------------------


def test_minimap_marks_forge_shrine_under_its_own_key():
    game = open_game()
    altar = forge()
    game.shrines = [altar]
    # Unexplored: unmarked.
    game.explored = set()
    assert game.minimap_markers()["forge_shrines"] == []
    game.explored = {altar.position}
    markers = game.minimap_markers()
    assert markers["forge_shrines"] == [(altar.position, False)]
    # Never under the healing key.
    assert markers["shrines"] == []
    assert markers["ward_shrines"] == []
    altar.spent = True
    assert game.minimap_markers()["forge_shrines"] == [
        (altar.position, True)
    ]
    # The anvil silhouette is its own shape.
    assert MARKER_SHAPES["forge_shrine"] == "anvil_outline"
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    points = marker_points("forge_shrine", (10, 10), 5)
    assert len(points) == 8
    assert len(set(points)) == 8


def test_forge_shrine_colors_in_every_palette():
    for palette in (
        PALETTE_DEFAULT,
        PALETTE_COLORBLIND,
        PALETTE_HIGH_CONTRAST,
    ):
        assert semantic_color(palette, "minimap_forge_shrine")
    # Board color: the data color by default, the Okabe-Ito orange
    # under colorblind, and the high-contrast orange.
    assert shrine_color(
        PALETTE_DEFAULT, key="forge_shrine", default_color=(255, 150, 70)
    ) == (255, 150, 70)
    assert shrine_color(
        PALETTE_COLORBLIND, key="forge_shrine", default_color=(1, 2, 3)
    ) == (230, 159, 0)
    assert shrine_color(
        PALETTE_HIGH_CONTRAST, key="forge_shrine", default_color=(1, 2, 3)
    ) == (255, 128, 0)


# -- rendering smoke ----------------------------------------------------------------


def test_draw_shrine_forge_variants_render():
    screen = pygame.Surface((64, 64))
    font = pygame.font.SysFont(None, 16)
    for mode in ("sprites", "shapes"):
        for spent in (False, True):
            altar = forge(spent=spent)
            sprites.draw_shrine(
                screen, altar, font, tile=32, mode=mode
            )
    # A ready forge shrine paints its tile (anvil + flame).
    screen.fill((0, 0, 0))
    sprites.draw_shrine(
        screen, forge(position=(0, 0)), font, tile=32, mode="sprites"
    )
    pixels = {
        screen.get_at((x, y))[:3]
        for x in range(32)
        for y in range(32)
    }
    assert len(pixels) > 2


# -- saves ---------------------------------------------------------------------------


def _game_with_forge():
    for seed in range(100):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        if any(s.effect == "forge" for s in game.shrines):
            return game
    raise AssertionError("no forge shrine in 100 seeded level-4 floors")


def test_save_load_preserves_forge_shrine_offer_and_state():
    game = _game_with_forge()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.shrines == game.shrines
    altar = next(s for s in loaded.shrines if s.effect == "forge")
    assert altar.offered_enchant in (
        "plus_one", "lifesteal", "frostbrand", "stormbrand", "venombrand",
        "voidbrand", "dawnbrand", "riftbrand", "reaperbrand",
    )
    assert not altar.spent and not altar.offer_rerolled


def test_save_load_after_imbue_keeps_weapon_and_dormant_shrine():
    game = open_game()
    game.level = 8
    arm(game, "axe")
    altar = forge(offered_enchant="lifesteal")
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)
    assert game.choose_forge_shrine()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player.weapon_enchant == "lifesteal"
    assert loaded.player.weapon_lifesteal == 1
    assert "Vampiric" in loaded.player.weapon_name
    assert loaded.gold == game.gold
    assert loaded.run_stats.forge_imbues == 1
    shrine = next(s for s in loaded.shrines if s.effect == "forge")
    assert shrine.spent and shrine.offered_enchant == "lifesteal"


def test_old_saves_without_forge_fields_load():
    game = _game_with_forge()
    data = copy.deepcopy(game.to_save_data())
    # Strip every forge-era field: the save must still load, with
    # the offer simply unrecorded.
    for entry in data["shrines"]:
        entry.pop("offered_enchant", None)
        entry.pop("offer_rerolled", None)
    loaded = Game.from_save_data(data)
    altar = next(s for s in loaded.shrines if s.effect == "forge")
    assert altar.offered_enchant == "" and not altar.offer_rerolled
    # A pre-shrine-kinds save (no effect at all) still loads too.
    data2 = copy.deepcopy(game.to_save_data())
    for entry in data2["shrines"]:
        entry.pop("effect", None)
        entry.pop("ward_turns", None)
        entry.pop("offered_enchant", None)
        entry.pop("offer_rerolled", None)
    loaded2 = Game.from_save_data(data2)
    assert all(s.effect == "heal" for s in loaded2.shrines)


def test_step_on_log_and_help_table_explain_forge_shrine():
    # The help overlay's panel is at its line budget (a seasonal
    # event's lines fill the last slot), so the forge shrine is
    # explained where it matters: the step-on log line, the
    # overlay itself, and the localized help strings in the table.
    game = open_game()
    arm(game)
    game.shrines = [forge()]
    game.player_move(1, 0)
    assert any(
        "Forge Shrine (†)" in m and "imbue" in m for m in game.log
    )
    assert "Forge Shrine — imbue your weapon" in game.forge_shrine_lines()
    assert "imbue" in game.t("help_forge_shrine", glyph="†")
