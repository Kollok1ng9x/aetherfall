"""Crafting: combine 2 consumables into a stronger variant.

Recipes are pure core rules (``core/crafting.py``); the front end
owns the overlay (K, digits 1-6), the turn cost (free on a ready
shrine), and weakest-first use of the crafted variants.
"""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.crafting import (
    RECIPES,
    apply_craft,
    can_craft,
    missing_ingredients,
    recipe_for_key,
)
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_HIGH_CONTRAST,
    item_color,
)
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import apply_status, get_status
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    load_item_templates,
    overlay_panel_rect,
    status_template,
)

CRAFTED = (
    "sunblood_tonic",
    "tempest_bomb",
    "vanishing_scroll",
    "dense_smoke_bomb",
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield
    # No pygame.quit(): later modules rely on the display mode.


def open_game(**kwargs):
    game = Game(seed=42, **kwargs)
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


def goblin(position=(8, 5)):
    return Fighter(
        name="Goblin Skirmisher", hp=10, max_hp=10, attack=4, defense=0,
        speed=12, position=position, key="goblin_skirmisher",
    )


# -- pure recipe rules -------------------------------------------------------


def test_recipes_are_two_consumables_in_one_stronger_out():
    templates = load_item_templates()
    assert len(RECIPES) == 6
    assert len({recipe.key for recipe in RECIPES}) == 6
    for recipe in RECIPES:
        assert recipe.input_count == 2, recipe.key
        assert recipe.output_count == 1
        assert recipe.output in templates, recipe.key
        for item_key, _count in recipe.inputs:
            assert item_key in templates, item_key
            # Never equipment, ammunition, or keys.
            assert templates[item_key]["kind"] in (
                "potion", "bomb", "scroll", "smoke",
            ), item_key
    # The healing chain is exact: 15 + 15 = 30, then full heal.
    assert templates["health_potion"]["heal"] * 2 == (
        templates["greater_health_potion"]["heal"]
    )
    assert templates["elixir_of_vigor"]["heal"] >= 999
    # Crafted variants are strictly stronger than their inputs.
    assert templates["dense_smoke_bomb"]["smoke_turns"] > (
        templates["smoke_bomb"]["smoke_turns"]
    )
    assert templates["sunblood_tonic"]["heal"] > (
        templates["health_potion"]["heal"]
    )
    assert templates["tempest_bomb"]["secondary_status_on_hit"] == "frozen"


def test_apply_craft_is_pure_and_never_partial():
    recipe = recipe_for_key("sunblood_tonic")
    pack = {"health_potion": 1, "regeneration_potion": 1, "arrows": 6}
    result = apply_craft(pack, recipe)
    assert result == {
        "health_potion": 0, "regeneration_potion": 0,
        "arrows": 6, "sunblood_tonic": 1,
    }
    assert pack == {
        "health_potion": 1, "regeneration_potion": 1, "arrows": 6,
    }  # input untouched
    short = {"health_potion": 1}
    assert not can_craft(short, recipe)
    assert missing_ingredients(short, recipe) == {
        "regeneration_potion": 1,
    }
    assert apply_craft(short, recipe) is None
    assert short == {"health_potion": 1}
    # Junk counts never crash or go negative.
    assert missing_ingredients(
        {"health_potion": -3, "regeneration_potion": "x"}, recipe
    ) == {"health_potion": 1, "regeneration_potion": 1}
    assert recipe_for_key("nope") is None
    assert recipe_for_key(None) is None
    assert recipe_for_key(["x"]) is None


def test_crafted_items_never_spawn_on_floors():
    for seed in range(20):
        for level in (1, 2, 5, 10):
            game = Game(seed=seed)
            game.level = level
            game._generate_level()
            assert not [
                item for item in game.items if item.key in CRAFTED
            ], (seed, level)


# -- overlay + turn cost -----------------------------------------------------


def test_crafting_overlay_lists_recipes_ready_and_missing():
    game = open_game()
    game.inventory = {"health_potion": 3}
    handle_key(pygame.K_k, game)
    assert game.overlay == "crafting"
    assert game.turn_count == 0  # reading is free
    text = "\n".join(game.crafting_lines())
    assert "1. Greater Health Potion <- 2x Health Potion[3]" in text
    assert "[ready]" in text
    assert "2. Elixir of Vigor" in text
    assert "[missing: 2x Greater Health Potion]" in text
    assert "6. Dense Smoke Bomb" in text
    assert "on a ready shrine it is free" in text
    handle_key(pygame.K_k, game)  # same key closes, still free
    assert game.overlay is None and game.turn_count == 0
    # Switches with other overlays like the rest.
    handle_key(pygame.K_i, game)
    handle_key(pygame.K_k, game)
    assert game.overlay == "crafting"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None


def test_digit_crafts_and_spends_a_turn():
    game = open_game()
    game.inventory = {"health_potion": 2}
    handle_key(pygame.K_k, game)
    handle_key(pygame.K_1, game)
    assert game.inventory["health_potion"] == 0
    assert game.inventory["greater_health_potion"] == 1
    assert game.crafts_made == 1
    assert game.turn_count == 1  # enemies got their phase
    assert game.overlay is None  # closed so the turn reads clearly
    assert any(
        "craft a Greater Health Potion" in line for line in game.log
    )


def test_missing_ingredients_spend_nothing():
    game = open_game()
    game.inventory = {"health_potion": 1}
    handle_key(pygame.K_k, game)
    handle_key(pygame.K_1, game)
    assert game.inventory == {"health_potion": 1}
    assert game.turn_count == 0 and game.crafts_made == 0
    assert game.overlay == "crafting"  # stays open to pick another
    assert any("missing 1x Health Potion" in line for line in game.log)


def test_crafting_on_ready_shrine_is_free_and_shrine_unspent():
    game = open_game()
    game.inventory = {"smoke_bomb": 4}
    shrine = Shrine(
        key="healing_shrine", name="Healing Shrine",
        position=game.player.position,
    )
    game.shrines = [shrine]
    assert game.on_ready_shrine()
    handle_key(pygame.K_k, game)
    handle_key(pygame.K_6, game)
    assert game.inventory["dense_smoke_bomb"] == 1
    assert game.turn_count == 0  # free
    assert not shrine.spent  # shrine not consumed by crafting
    assert game.overlay == "crafting"  # may craft again
    handle_key(pygame.K_6, game)
    assert game.inventory["dense_smoke_bomb"] == 2
    assert game.crafts_made == 2 and game.turn_count == 0
    # A spent shrine is ordinary floor: crafting costs a turn.
    shrine.spent = True
    game.inventory["smoke_bomb"] = 2
    handle_key(pygame.K_6, game)
    assert game.turn_count == 1


def test_crafting_while_stunned_loses_the_action_keeps_ingredients():
    game = open_game()
    game.inventory = {"health_potion": 2}
    apply_status(game.player, status_template("stun"))
    handle_key(pygame.K_k, game)
    handle_key(pygame.K_1, game)
    assert game.inventory == {"health_potion": 2}
    assert game.crafts_made == 0
    assert get_status(game.player, "stun") is None  # skip spent
    assert game.overlay is None


def test_menu_and_seed_entry_preview_only():
    game = Game(seed=42, choosing_difficulty=True)
    game.inventory = {"health_potion": 2}
    handle_key(pygame.K_k, game)
    assert game.overlay == "crafting" and game.choosing_difficulty
    assert any("preview only" in line for line in game.crafting_lines())
    handle_key(pygame.K_1, game)  # digits wait on the menu
    assert game.inventory == {"health_potion": 2}
    assert game.crafts_made == 0 and game.choosing_difficulty
    handle_key(pygame.K_ESCAPE, game)
    handle_key(pygame.K_s, game)
    handle_key(pygame.K_k, game)
    assert game.overlay == "crafting" and game.entering_seed
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None and game.entering_seed


def test_craft_key_is_remappable():
    assert DEFAULT_KEYBINDINGS["craft"] == (pygame.K_k,)
    # U belongs to use_item in the merged keymap; use a free key.
    bindings, errors = apply_keybinding_overrides({"craft": "backspace"})
    assert errors == []
    game = open_game(keybindings=bindings)
    handle_key(pygame.K_k, game)
    assert game.overlay is None
    handle_key(pygame.K_BACKSPACE, game)
    assert game.overlay == "crafting"
    assert any("Craft Backspace:" in line for line in game.help_lines())


def test_help_inventory_menu_and_log_advertise_crafting():
    game = open_game()
    assert any("Craft K:" in line for line in game.help_lines())
    assert any(
        "Crafting K: combine 2 consumables" in line
        for line in game.inventory_lines()
    )
    menu = Game(seed=42, choosing_difficulty=True)
    assert any("K crafting" in line for line in menu.difficulty_menu_lines())
    assert any("K crafts" in line for line in game.log)


# -- crafted variants in use (weakest first) ---------------------------------


def test_sunblood_tonic_heals_cures_and_regenerates():
    game = open_game()
    game.inventory = {"sunblood_tonic": 1}
    game.player.hp = 10
    apply_status(game.player, status_template("poison"))
    game.use_potion()
    assert game.inventory["sunblood_tonic"] == 0
    assert game.player.hp == 32  # 10 + 20 heal + 2 regen tick; poison cured
    assert get_status(game.player, "poison") is None
    assert get_status(game.player, "regeneration") is not None


def test_plain_potions_are_drunk_before_crafted_ones():
    game = open_game()
    game.inventory = {
        "health_potion": 1, "sunblood_tonic": 1,
        "regeneration_potion": 1,
    }
    game.player.hp = 5
    game.use_potion()  # weakest heal first: plain health potion
    assert game.inventory["health_potion"] == 0
    assert game.inventory["sunblood_tonic"] == 1
    game.use_regeneration_potion()  # plain regen before sunblood
    assert game.inventory["regeneration_potion"] == 0
    assert game.inventory["sunblood_tonic"] == 1


def test_tempest_bomb_stuns_and_freezes_from_either_key():
    for throw in ("throw_stun_bomb", "throw_frost_bomb"):
        game = open_game()
        game.inventory = {"tempest_bomb": 1}
        enemy = goblin()
        game.enemies = [enemy]
        game._update_fov()
        assert game.stun_bomb_count() == 1
        assert game.frost_bomb_count() == 1
        getattr(game, throw)()
        assert game.inventory["tempest_bomb"] == 0
        # The stun is spent in the enemy phase right after the
        # throw; the freeze (2 actions) is still holding.
        assert get_status(enemy, "frozen") is not None
        assert any("is stunned" in line for line in game.log)
        assert any("is frozen" in line for line in game.log)
        assert not enemy.aiming


def test_plain_bombs_are_thrown_before_tempest():
    game = open_game()
    game.inventory = {"stun_bomb": 1, "tempest_bomb": 1}
    enemy = goblin()
    game.enemies = [enemy]
    game._update_fov()
    game.throw_stun_bomb()
    assert game.inventory["stun_bomb"] == 0
    assert game.inventory["tempest_bomb"] == 1
    assert get_status(enemy, "frozen") is None


def test_dense_smoke_lasts_six_and_plain_is_used_first():
    game = open_game()
    game.inventory = {"smoke_bomb": 1, "dense_smoke_bomb": 1}
    assert game.smoke_bomb_count() == 2
    assert game.use_smoke_bomb()
    assert game.inventory["smoke_bomb"] == 0
    assert game.inventory["dense_smoke_bomb"] == 1
    game.smoke_turns = 0
    assert game.use_smoke_bomb()
    assert game.inventory["dense_smoke_bomb"] == 0
    # 6 set, one enemy phase already ticked.
    assert game.smoke_turns == 5


def test_vanishing_scroll_blinks_under_smoke_plain_first():
    game = open_game()
    game.inventory = {"blink_scroll": 1, "vanishing_scroll": 1}
    assert game.blink_scroll_count() == 2
    assert game.use_blink_scroll()
    assert game.inventory["blink_scroll"] == 0
    assert game.inventory["vanishing_scroll"] == 1
    assert game.smoke_turns == 0
    archer = Fighter(
        name="Skeleton Archer", hp=12, max_hp=12, attack=4, defense=0,
        speed=10, position=(8, 5), key="skeleton_archer",
        ranged_range=6, ranged_attack=6,
    )
    archer.aiming = True
    game.enemies = [archer]
    game._update_fov()
    assert game.use_blink_scroll()
    assert game.inventory["vanishing_scroll"] == 0
    assert not archer.aiming  # smoke cleared the held aim
    assert game.smoke_turns == 2  # 3 set, enemy phase ticked


# -- save / determinism / rendering ------------------------------------------


def test_crafts_and_crafted_items_survive_save_roundtrip():
    game = open_game()
    game.inventory = {"health_potion": 2, "tempest_bomb": 1}
    assert game.craft("greater_health_potion")
    template = load_item_templates()["tempest_bomb"]
    game.items = [item_from_template("tempest_bomb", template, (6, 5))]
    data = copy.deepcopy(game.to_save_data())
    assert data["crafts_made"] == 1
    loaded = Game.from_save_data(data)
    assert loaded.crafts_made == 1
    assert loaded.inventory["greater_health_potion"] == 1
    assert loaded.inventory["tempest_bomb"] == 1
    assert loaded.items[0].secondary_status_on_hit == "frozen"
    # Older saves: no crafts_made, no secondary status.
    del data["crafts_made"]
    del data["items"][0]["secondary_status_on_hit"]
    loaded = Game.from_save_data(data)
    assert loaded.crafts_made == 0
    assert loaded.items[0].secondary_status_on_hit is None
    # Corrupt values are rejected, never silently accepted.
    for bad in (-1, "two", True):
        data = copy.deepcopy(game.to_save_data())
        data["crafts_made"] = bad
        with pytest.raises(SaveError):
            Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["items"][0]["secondary_status_on_hit"] = 7
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_crafting_never_changes_the_dungeon():
    plain = Game(seed=1234)
    crafted = Game(seed=1234)
    crafted.inventory = {"health_potion": 4}
    assert crafted.craft("greater_health_potion")
    assert crafted.grid == plain.grid
    assert [e.position for e in crafted.enemies] == [
        e.position for e in plain.enemies
    ]
    assert crafted.stairs == plain.stairs


def test_crafting_overlay_and_full_inventory_fit_both_text_sizes():
    for large_text in (False, True):
        game = open_game(large_text=large_text)
        game.inventory = {
            key: 2 for key in load_item_templates()
        }
        font = pygame.font.SysFont(
            None, 24 if large_text else 20, bold=large_text
        )
        for lines in (game.crafting_lines(), game.inventory_lines()):
            (left, top, width, height), spacing = overlay_panel_rect(
                lines, large_text=large_text
            )
            assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
            assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
            assert height >= 40 + len(lines) * spacing
            for line in lines:
                assert font.size(line)[0] <= width - 48, line
        # Crafted items describe themselves in the inventory.
        text = "\n".join(game.inventory_lines())
        assert "Sunblood Tonic x2" in text and "heal 20 HP" in text
        assert "Tempest Bomb x2" in text and "Frozen" in text
        assert "Vanishing Scroll x2" in text and "smoke" in text
        assert "Dense Smoke Bomb x2" in text and "6 turns" in text


def test_draw_crafting_overlay_both_renderers_and_palettes():
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    templates = load_item_templates()
    for renderer in ("sprites", "shapes"):
        for palette in (
            "default", PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST,
        ):
            game = open_game()
            game.inventory = {"health_potion": 2, "smoke_bomb": 2}
            game.items = [
                item_from_template(key, templates[key], (6 + i, 5))
                for i, key in enumerate(CRAFTED)
            ]
            game.overlay = "crafting"
            draw(screen, game, font, renderer=renderer, palette=palette)
    # Crafted colors are distinct in the colorblind palette.
    colors = {
        item_color(
            PALETTE_COLORBLIND, key=key,
            kind=templates[key]["kind"],
            default_color=tuple(templates[key]["color"]),
        )
        for key in CRAFTED
    }
    assert len(colors) == len(CRAFTED)
