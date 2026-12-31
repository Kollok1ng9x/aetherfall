"""Merchant buy-back: selling carried consumables at half value."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.merchant import (
    CATALOG_VALUES,
    catalog_price,
    sell_price,
    sellable_entries,
)
from aetherfall.main import (
    GRID_HEIGHT,
    TILE_SIZE,
    Game,
    handle_key,
    load_item_templates,
    overlay_panel_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _game_with_merchant(seed=4, level=3, gold=100):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    assert game.merchant is not None
    game.gold = gold
    mx, my = game.merchant.position
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        pos = (mx + dx, my + dy)
        if game.grid[pos[1]][pos[0]] == 0:  # FLOOR
            game.player.position = pos
            break
    game._update_fov()
    return game


def _open_sell_mode(game):
    handle_key(pygame.K_RIGHTBRACKET, game)
    assert game.overlay == "shop"
    assert not game.shop_selling  # always opens in buy mode
    handle_key(pygame.K_TAB, game)
    assert game.shop_selling


# -- core: prices ----------------------------------------------------------


def test_sell_price_is_half_rounded_down():
    templates = load_item_templates()
    cases = {
        "health_potion": 15,        # 30 // 2
        "stun_bomb": 12,            # 25 // 2 rounds down
        "antidote": 10,             # 20 // 2
        "greater_health_potion": 27,  # 55 // 2
        "blink_scroll": 20,         # 40 // 2
    }
    for key, expected in cases.items():
        kind = templates[key]["kind"]
        assert sell_price(key, kind) == expected, key


def test_sell_price_catalog_values_for_unstocked_consumables():
    templates = load_item_templates()
    # None of these are merchant stock; each sells at half its
    # catalog value.
    for key, value in CATALOG_VALUES.items():
        assert key in templates
        assert catalog_price(key) == value
        assert sell_price(key, templates[key]["kind"]) == max(1, value // 2)
    assert sell_price("elixir_of_vigor", "potion") == 40
    assert sell_price("haste_draught", "consumable") == 17  # 35 // 2


def test_sell_price_overrides_and_floor():
    # A data-file price override beats stock and catalog values.
    assert sell_price("health_potion", "potion", {"health_potion": 10}) == 5
    assert sell_price("elixir_of_vigor", "potion", {"elixir_of_vigor": 9}) == 4
    # An override can value a key nobody stocks or catalogs.
    assert sell_price("tonic_x", "potion", {"tonic_x": 7}) == 3
    # A sale always pays at least 1 gold.
    assert sell_price("health_potion", "potion", {"health_potion": 1}) == 1


def test_sell_price_refuses_gear_relics_ammo_keys_and_unknowns():
    templates = load_item_templates()
    for key in (
        "short_bow",      # weapon
        "sword",          # melee weapon
        "plate_armor",    # armor
        "arrows",         # ammo
        "poison_arrows",  # ammo
        "brass_key",      # key
    ):
        assert sell_price(key, templates[key]["kind"]) is None, key
    assert sell_price("relic_of_power", "relic") is None
    # A sellable kind with no known value still cannot be sold.
    assert sell_price("mystery_potion", "potion") is None
    assert sell_price("health_potion", None) is None


def test_sellable_entries_lists_only_sellable_carried_consumables():
    templates = load_item_templates()
    inventory = {
        "health_potion": 2,
        "stun_bomb": 1,
        "elixir_of_vigor": 1,
        "short_bow": 1,
        "arrows": 12,
        "brass_key": 1,
        "smoke_bomb": 0,  # zero counts are not carried
    }
    entries = sellable_entries(inventory, templates)
    assert [(e.key, e.count, e.price) for e in entries] == [
        ("health_potion", 2, 15),
        ("stun_bomb", 1, 12),
        ("elixir_of_vigor", 1, 40),
    ]
    # A relic sitting in a synthetic catalog/inventory is refused.
    fake = dict(templates)
    fake["relic_of_power"] = {"name": "Relic", "kind": "relic"}
    entries = sellable_entries({"relic_of_power": 1}, fake)
    assert entries == []


# -- shop interaction --------------------------------------------------------


def test_sell_with_number_key_credits_gold_and_removes_item():
    game = _game_with_merchant(gold=10)
    potions = game.inventory.get("health_potion", 0)
    turns = game.turn_count
    _open_sell_mode(game)
    handle_key(pygame.K_1, game)  # health potion, sells for 15
    assert game.inventory["health_potion"] == potions - 1
    assert game.gold == 25
    assert game.turn_count == turns  # free action
    assert game.overlay == "shop"  # stays open for another sale
    assert any("sell a Health Potion for 15 gold" in line for line in game.log)


def test_sell_mode_lists_only_consumables():
    game = _game_with_merchant()
    game.inventory.update(
        {"stun_bomb": 2, "elixir_of_vigor": 1, "brass_key": 1, "sword": 1}
    )
    _open_sell_mode(game)
    text = "\n".join(game.shop_lines())
    assert "1. Health Potion — sells for 15 gold (you carry 1)" in text
    assert "2. Stun Bomb — sells for 12 gold (you carry 2)" in text
    assert "3. Elixir of Vigor — sells for 40 gold (you carry 1)" in text
    # Gear, keys, and arrows are never listed, so they cannot sell.
    assert "Brass Key" not in text
    assert "Sword" not in text
    assert "Arrows" not in text
    assert "Short Bow" not in text
    # Pressing a digit past the list sells nothing.
    gold = game.gold
    handle_key(pygame.K_9, game)
    assert game.gold == gold


def test_sell_last_one_removes_the_entry():
    game = _game_with_merchant(gold=0)
    game.inventory = {"health_potion": 1}
    _open_sell_mode(game)
    assert "Health Potion" in "\n".join(game.shop_lines())
    handle_key(pygame.K_1, game)
    assert game.inventory["health_potion"] == 0
    assert game.gold == 15
    assert "nothing the merchant will buy back" in "\n".join(game.shop_lines())
    # Nothing left to sell: digits are inert.
    assert not game.sell_to_merchant(0)
    assert game.gold == 15


def test_sold_items_do_not_join_merchant_stock():
    game = _game_with_merchant(gold=0)
    game.inventory = {"health_potion": 2}
    stock_before = [(e.key, e.quantity) for e in game.merchant.stock]
    _open_sell_mode(game)
    handle_key(pygame.K_1, game)
    assert [(e.key, e.quantity) for e in game.merchant.stock] == stock_before


def test_sell_refused_from_afar():
    game = _game_with_merchant(gold=0)
    game.inventory = {"health_potion": 1}
    game.player.position = game.rooms[0].center  # far from the merchant
    assert not game.sell_to_merchant(0)
    assert game.gold == 0
    assert game.inventory["health_potion"] == 1
    assert any("too far from the merchant to sell" in line for line in game.log)


def test_shop_reopens_in_buy_mode():
    game = _game_with_merchant()
    _open_sell_mode(game)
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    handle_key(pygame.K_RIGHTBRACKET, game)
    assert game.overlay == "shop"
    assert not game.shop_selling
    assert "supplies for gold" in game.shop_lines()[0]


def test_sale_gold_is_not_run_gold_earned():
    game = _game_with_merchant(gold=5)
    game.inventory = {"health_potion": 2, "stun_bomb": 1}
    game.run_stats.gold_earned = 33  # from kills/quests earlier
    _open_sell_mode(game)
    handle_key(pygame.K_1, game)  # +15 sale gold
    handle_key(pygame.K_1, game)  # health potion again? list re-sorts
    assert game.gold > 5
    assert game.run_stats.gold_earned == 33


# -- saves -------------------------------------------------------------------


def test_save_round_trip_after_sale():
    game = _game_with_merchant(gold=0)
    game.inventory = {"health_potion": 2, "elixir_of_vigor": 1}
    _open_sell_mode(game)
    handle_key(pygame.K_1, game)  # sell one health potion
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.gold == game.gold == 15
    assert loaded.inventory.get("health_potion") == 1
    assert loaded.inventory.get("elixir_of_vigor") == 1
    # Sell mode is transient UI state: a loaded game starts in buy mode.
    assert loaded.shop_selling is False


# -- i18n surfaces -----------------------------------------------------------


@pytest.mark.parametrize("lang", ["en", "pt", "es"])
def test_sell_mode_lines_localized(lang):
    game = _game_with_merchant()
    game.lang = lang
    game.inventory = {"health_potion": 2}
    _open_sell_mode(game)
    lines = game.shop_lines()
    title = {
        "en": "Merchant — sell supplies",
        "pt": "Mercador — vender suprimentos",
        "es": "Mercader — vender suministros",
    }[lang]
    assert lines[0].startswith(title)
    assert any("Health Potion" in line and "15" in line for line in lines)
    assert game.sell_to_merchant(0)
    sold_line = {
        "en": "You sell a Health Potion for 15 gold.",
        "pt": "Você vende um Health Potion por 15 de ouro.",
        "es": "Vendes un Health Potion por 15 de oro.",
    }[lang]
    assert sold_line in game.log[-1]


@pytest.mark.parametrize("lang", ["en", "pt", "es"])
@pytest.mark.parametrize("large", [False, True])
def test_sell_lines_fit_panel_all_languages(lang, large):
    game = _game_with_merchant(level=5, seed=3)
    game.lang = lang
    game.large_text = large
    # A stuffed pack: every sellable consumable in the catalog.
    game.inventory = {
        key: 3
        for key, template in load_item_templates().items()
        if template.get("kind")
        in ("potion", "scroll", "bomb", "smoke", "consumable")
    }
    game.shop_selling = True
    lines = game.shop_lines()
    (_left, top, width, height), _spacing = overlay_panel_rect(
        lines, large_text=large
    )
    font = pygame.font.SysFont(None, 24 if large else 20, bold=large)
    assert top + height <= GRID_HEIGHT * TILE_SIZE
    for line in lines:
        assert font.size(line)[0] <= width - 48, line
