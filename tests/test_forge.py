"""Forge rooms: rare anvils tempering weapon/armor for items or gold."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.forge import (
    FORGE_MAX_TIER,
    Forge,
    gold_cost,
    item_cost,
    plan_sacrifice,
    sacrifice_text,
)
from aetherfall.core.minimap import MARKER_SHAPES, marker_points
from aetherfall.core.palette import PALETTES, semantic_color
from aetherfall.core.savegame import SaveError
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    overlay_panel_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def game_at_forge(**kwargs):
    """A quiet game standing on a ready forge with a stocked pack."""
    game = Game(seed=42, **kwargs)
    game.enemies = []
    game.forge = Forge(position=game.player.position)
    game.explored.add(game.forge.position)
    game.inventory.update(
        {"arrows": 12, "health_potion": 2, "brass_key": 1}
    )
    return game


def test_costs_grow_with_tier():
    assert [gold_cost(t) for t in (1, 2, 3)] == [25, 50, 75]
    assert [item_cost(t) for t in (1, 2, 3)] == [2, 3, 4]


def test_sacrifice_plan_weakest_first_and_never_brass():
    inventory = {
        "arrows": 13, "health_potion": 1, "smoke_bomb": 1,
        "elixir_of_vigor": 1, "brass_key": 3,
    }
    before = dict(inventory)
    plan = plan_sacrifice(inventory, 3)
    assert plan == {"arrows": 12, "health_potion": 1}
    assert inventory == before  # preview never mutates
    assert sacrifice_text(plan) == "12 arrows, 1 health potion"
    # Brass keys are not fuel: short pack stays short.
    assert plan_sacrifice({"brass_key": 9}, 1) is None
    assert plan_sacrifice({"arrows": 5}, 1) is None  # bundle is 6


def test_placement_rare_deterministic_and_never_claimed():
    found = 0
    for seed in range(80):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        again = Game(seed=seed)
        again.level = 3
        again._generate_level()
        assert (game.forge is None) == (again.forge is None)
        if game.forge is None:
            continue
        found += 1
        assert game.forge.position == again.forge.position
        claimed = {game.player.position, game.stairs}
        claimed.update(e.position for e in game.enemies)
        claimed.update(i.position for i in game.items)
        claimed.update(t.position for t in game.traps)
        claimed.update(s.position for s in game.shrines)
        claimed.update(game.pillars)
        claimed.update(game.decor)
        claimed.update(game.vault_tiles)
        for door in game.doors:
            claimed.add(door.position)
            claimed.add(door.alcove)
        assert game.forge.position not in claimed
        spawn = game.rooms[0]
        x, y = game.forge.position
        assert not (
            spawn.x <= x < spawn.x + spawn.width
            and spawn.y <= y < spawn.y + spawn.height
        )
    assert 5 <= found <= 40  # rare, but real (~22%)


def test_no_forge_below_level_3_or_in_boss_room():
    for seed in range(30):
        game = Game(seed=seed)
        game.level = 2
        game._generate_level()
        assert game.forge is None
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        if game.forge is None:
            continue
        boss_room = game.rooms[-1]
        x, y = game.forge.position
        assert not (
            boss_room.x <= x < boss_room.x + boss_room.width
            and boss_room.y <= y < boss_room.y + boss_room.height
        )


def test_stepping_on_opens_after_turn_and_esc_declines_free():
    game = game_at_forge()
    # Step off and back on: the arriving turn resolves first.
    game.forge.position = (
        game.player.position[0] + 1, game.player.position[1]
    )
    game.grid[game.forge.position[1]][game.forge.position[0]] = 0  # FLOOR
    turns = game.turn_count
    game.player_move(1, 0)
    assert game.overlay == "forge"
    assert game.turn_count == turns + 1
    # Stray keys wait; Esc declines free and leaves it ready.
    handle_key(pygame.K_x, game)
    assert game.overlay == "forge"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert not game.forge.spent
    assert game.turn_count == turns + 1
    # Waiting on the anvil reconsiders (and costs the wait turn).
    game.wait()
    assert game.overlay == "forge"
    assert game.turn_count == turns + 2


def test_temper_weapon_for_items_burns_exactly_and_costs_turn():
    game = game_at_forge()
    game._maybe_open_forge()
    assert game.overlay == "forge"
    attack = game.player.effective_attack
    turns = game.turn_count
    assert game.choose_forge(1)
    assert game.player.forge_weapon_bonus == 1
    assert game.player.effective_attack == attack + 1
    assert game.inventory["arrows"] == 0  # 12 arrows = 2 offerings
    assert game.inventory["health_potion"] == 2
    assert game.inventory["brass_key"] == 1
    assert game.forge.spent and game.forge.choice == "weapon"
    assert game.overlay is None
    assert game.turn_count == turns + 1
    # One tempering per forge.
    game.overlay = "forge"
    assert not game.choose_forge(2)
    assert game.player.forge_armor_bonus == 0


def test_temper_armor_for_gold_and_gold_refusals():
    game = game_at_forge()
    game.gold = 100
    game._maybe_open_forge()
    assert any("Gold: 100" in line for line in game.forge_lines())
    defense = game.player.effective_defense
    assert game.choose_forge(4)
    assert game.gold == 75
    assert game.player.forge_armor_bonus == 1
    assert game.player.effective_defense == defense + 1

    poor = game_at_forge()
    poor.gold = 10
    poor._maybe_open_forge()
    assert not poor.choose_forge(3)
    assert poor.gold == 10 and not poor.forge.spent
    assert poor.overlay == "forge"  # can still pay items instead
    assert poor.choose_forge(1)

    purse_less = game_at_forge()
    purse_less._maybe_open_forge()
    # In the merged game the gold purse always exists (merchant);
    # an empty purse refuses with the balance shown instead.
    assert purse_less.gold == 0
    assert any("(you have 0)" in line for line in purse_less.forge_lines())
    assert not purse_less.choose_forge(3)
    assert not purse_less.forge.spent


def test_short_pack_and_max_tier_refuse_without_spending():
    game = game_at_forge()
    game.inventory = {"brass_key": 2}
    game._maybe_open_forge()
    turns = game.turn_count
    assert not game.choose_forge(1)
    assert game.inventory == {"brass_key": 2}
    assert not game.forge.spent and game.turn_count == turns

    maxed = game_at_forge()
    maxed.player.forge_weapon_bonus = FORGE_MAX_TIER
    maxed._maybe_open_forge()
    assert any("already tier 3 (max)" in line for line in maxed.forge_lines())
    assert not maxed.choose_forge(1)
    assert maxed.choose_forge(2)  # armor still open


def test_forge_tiers_survive_equipment_swaps():
    game = game_at_forge()
    game.player.forge_weapon_bonus = 2
    game.player.weapon_bonus = 3
    assert game.player.effective_attack == game.player.attack + 5
    game.player.weapon_bonus = 1  # swapped to a weaker weapon
    assert game.player.effective_attack == game.player.attack + 3
    assert "forge +2" in game.weapon_text()


def test_save_round_trip_legacy_and_corrupt():
    game = game_at_forge()
    game.player.forge_weapon_bonus = 2
    game.forge.spent = True
    game.forge.choice = "weapon"
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.forge == game.forge
    assert loaded.player.forge_weapon_bonus == 2

    legacy = game.to_save_data()
    del legacy["forge"]
    del legacy["player"]["forge_weapon_bonus"]
    del legacy["player"]["forge_armor_bonus"]
    loaded = Game.from_save_data(copy.deepcopy(legacy))
    assert loaded.forge is None
    assert loaded.player.forge_weapon_bonus == 0

    for mutate in (
        lambda d: d["forge"].update(choice="shield"),
        lambda d: d["forge"].update(spent=False),  # choice without spent
        lambda d: d["player"].update(forge_weapon_bonus=4),
        lambda d: d["forge"].update(position=list(d["stairs"])),
    ):
        data = copy.deepcopy(game.to_save_data())
        mutate(data)
        with pytest.raises(SaveError):
            Game.from_save_data(data)


def test_hud_minimap_help_opening_and_marker_shape():
    game = game_at_forge()
    assert any("FORGE F READY" in line for line in game.hud_lines())
    assert game.minimap_markers()["forges"] == [
        (game.forge.position, False)
    ]
    game.forge.spent = True
    game.forge.choice = "armor"
    assert any("FORGE F SPENT" in line for line in game.hud_lines())
    assert any("Forges (F, rare" in line for line in game.help_lines())
    assert any("forge rooms (F" in line for line in game.log)
    # Unexplored forge never leaks.
    hidden = game_at_forge()
    hidden.explored.discard(hidden.forge.position)
    assert hidden.minimap_markers()["forges"] == []
    assert not any("FORGE" in line for line in hidden.hud_lines())
    assert MARKER_SHAPES["forge"] == "hexagon_outline"
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    assert len(marker_points("forge", (10, 10), 5)) == 6
    for palette in PALETTES:
        assert semantic_color(palette, "forge")
        assert semantic_color(palette, "minimap_forge")


def test_overlay_fits_and_draws_both_renderers_all_palettes():
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    for large_text in (False, True):
        game = game_at_forge(large_text=large_text)
        game.gold = 100
        game._maybe_open_forge()
        lines = game.forge_lines()
        font = pygame.font.SysFont(None, 24 if large_text else 20,
                                   bold=large_text)
        (_l, top, width, height), _s = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert top + height <= GRID_HEIGHT * TILE_SIZE
        for line in lines:
            assert font.size(line)[0] <= width - 48, line
        help_lines = game.help_lines()
        (_l, top, width, height), _s = overlay_panel_rect(
            help_lines, large_text=large_text
        )
        assert top + height <= GRID_HEIGHT * TILE_SIZE
        for line in help_lines:
            assert font.size(line)[0] <= width - 48, line
        for renderer in ("sprites", "shapes"):
            for palette in PALETTES:
                draw(screen, game, font, renderer=renderer,
                     palette=palette)
