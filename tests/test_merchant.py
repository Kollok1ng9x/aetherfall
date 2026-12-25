"""Gold economy + merchant: drops, placement, shop, saves, rendering."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.merchant import (
    Merchant,
    MerchantSettings,
    StockEntry,
    buy,
    gold_drop,
    merchant_settings_from_template,
    place_merchant,
    stock_for_level,
)
from aetherfall.core.savegame import SaveError
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    load_merchant_settings,
    overlay_panel_rect,
)
from aetherfall.sprites import minimap_rect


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
    # Stand beside the merchant on a floor tile.
    mx, my = game.merchant.position
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        pos = (mx + dx, my + dy)
        if game.grid[pos[1]][pos[0]] == 0:  # FLOOR
            game.player.position = pos
            break
    game._update_fov()
    return game


# -- core: drops ---------------------------------------------------------


def test_gold_drop_deterministic_and_conservative():
    drops = [gold_drop(level=3, seed=s) for s in range(400)]
    assert drops == [gold_drop(level=3, seed=s) for s in range(400)]
    paid = [d for d in drops if d]
    assert 0.25 < len(paid) / len(drops) < 0.45
    assert all(4 <= d <= 8 for d in paid)  # 3..7 + level//2
    # Typical floor income stays well under a potion's price.
    assert sum(drops) / len(drops) * 8 < 30


def test_gold_drop_elite_and_boss_always_pay():
    assert all(gold_drop(level=3, is_elite=True, seed=s) >= 15 for s in range(50))
    assert gold_drop(level=5, is_boss=True, seed=1) == 40


def test_stock_level_gated_and_filtered():
    keys2 = [e.key for e in stock_for_level(2)]
    assert "health_potion" in keys2 and "greater_health_potion" not in keys2
    keys5 = [e.key for e in stock_for_level(5, available_keys={"health_potion"})]
    assert keys5 == ["health_potion"]
    # Antidote is stocked only once the item exists in data.
    assert "antidote" in keys2
    assert "antidote" not in [
        e.key for e in stock_for_level(2, available_keys={"arrows"})
    ]


def test_settings_from_template_safe():
    settings = merchant_settings_from_template(
        {"chance": 5, "min_level": "x", "prices": {"arrows": 9, "bad": -1}}
    )
    assert settings.chance == 1.0
    assert settings.min_level == 2
    assert settings.prices == {"arrows": 9}
    assert merchant_settings_from_template(None).chance == 0.4
    assert load_merchant_settings().chance == 0.4


def test_buy_core_outcomes():
    merchant = Merchant(
        position=(1, 1),
        stock=[StockEntry("arrows", 12, 1), StockEntry("health_potion", 30, 0)],
    )
    assert buy(merchant, 0, 5).reason == "cannot_afford"
    assert merchant.stock[0].quantity == 1
    assert buy(merchant, 1, 100).reason == "sold_out"
    assert buy(merchant, 9, 100).reason == "no_such_entry"
    purchase = buy(merchant, 0, 12)
    assert purchase.ok and merchant.stock[0].quantity == 0


# -- placement -----------------------------------------------------------


def test_merchant_placement_deterministic_and_legal():
    seen = 0
    for seed in range(30):
        game = Game(seed=seed)
        assert game.merchant is None  # level 1: never
        game.level = 3
        game._generate_level()
        again = Game(seed=seed)
        again.level = 3
        again._generate_level()
        assert (game.merchant is None) == (again.merchant is None)
        if game.merchant is None:
            continue
        seen += 1
        assert game.merchant.position == again.merchant.position
        pos = game.merchant.position
        assert pos != game.stairs and pos != game.player.position
        assert pos not in {e.position for e in game.enemies}
        assert pos not in {i.position for i in game.items}
        assert pos not in {t.position for t in game.traps}
        assert pos not in {s.position for s in game.shrines}
        # Beyond the spawn room.
        spawn = game.rooms[0]
        assert not (
            spawn.x <= pos[0] < spawn.x + spawn.width
            and spawn.y <= pos[1] < spawn.y + spawn.height
        )
    assert 5 < seen < 25  # some floors, not every floor


def test_merchant_never_in_boss_room():
    for seed in range(40):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        if game.merchant is None:
            continue
        last = game.rooms[-1]
        pos = game.merchant.position
        assert not (
            last.x <= pos[0] < last.x + last.width
            and last.y <= pos[1] < last.y + last.height
        )


def test_place_merchant_respects_chance_and_level():
    game = Game(seed=4)
    settings = MerchantSettings(chance=0.0)
    assert (
        place_merchant(
            game.grid, game.rooms, settings,
            seed=1, level=3, occupied=set(),
        )
        is None
    )


# -- gold from kills ------------------------------------------------------


def test_kill_gold_exactly_once_and_logged():
    game = Game(seed=42)
    enemy = game.enemies[0]
    enemy.hp = 0
    enemy.is_elite = True
    game._record_kills()
    gold_after = game.gold
    assert gold_after >= 13
    assert any("drops" in line and "gold" in line for line in game.log)
    game._record_kills()
    assert game.gold == gold_after  # never paid twice


def test_boss_gold():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.boss_enemy()
    boss.hp = 0
    game._check_boss_defeat()
    assert game.gold >= 40


# -- shop interaction -----------------------------------------------------


def test_shop_keybinding_and_open_rules():
    assert DEFAULT_KEYBINDINGS["shop"] == (pygame.K_RIGHTBRACKET,)
    game = _game_with_merchant()
    turns = game.turn_count
    handle_key(pygame.K_RIGHTBRACKET, game)
    assert game.overlay == "shop"
    assert game.turn_count == turns  # free
    lines = game.shop_lines()
    assert any("100 gold" in line for line in lines)
    assert any("1. Health Potion — 30 gold" in line for line in lines)
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None


def test_shop_refused_from_afar_and_without_merchant():
    game = _game_with_merchant()
    game.player.position = game.rooms[0].center
    assert not game.open_shop()
    assert game.overlay is None
    game.merchant = None
    assert not game.open_shop()
    assert any("no merchant" in line for line in game.log)


def test_bump_merchant_opens_shop_without_turn():
    game = _game_with_merchant()
    mx, my = game.merchant.position
    px, py = game.player.position
    turns = game.turn_count
    game.player_move(mx - px, my - py)
    assert game.overlay == "shop"
    assert game.turn_count == turns
    assert game.player.position == (px, py)


def test_buy_with_number_key():
    game = _game_with_merchant(gold=100)
    potions = game.inventory.get("health_potion", 0)
    handle_key(pygame.K_RIGHTBRACKET, game)
    handle_key(pygame.K_1, game)  # health potion, 30 gold
    assert game.gold == 70
    assert game.inventory["health_potion"] == potions + 1
    assert game.overlay == "shop"  # stays open
    arrows = game.inventory.get("arrows", 0)
    handle_key(pygame.K_2, game)  # arrows bundle x6, 12 gold
    assert game.gold == 58
    assert game.inventory["arrows"] == arrows + 6
    assert game.turn_count == 0


def test_buy_failures_spend_nothing():
    game = _game_with_merchant(gold=10)
    handle_key(pygame.K_RIGHTBRACKET, game)
    handle_key(pygame.K_1, game)
    assert game.gold == 10
    assert any("costs 30 gold" in line for line in game.log)
    game.gold = 500
    game.merchant.stock[0].quantity = 0
    assert not game.buy_from_merchant(0)
    assert game.gold == 500
    assert any("sold out" in line for line in game.log)
    assert "SOLD OUT" in "\n".join(game.shop_lines())


def test_hud_and_inventory_show_gold():
    game = Game(seed=42)
    game.gold = 37
    assert "Gold: 37" in game.hud_lines()[1]
    assert any("Gold: 37" in line for line in game.inventory_lines())
    large = Game(seed=42, large_text=True)
    large.gold = 37
    assert any("Gold: 37" in line for line in large.hud_lines())


def test_hud_lines_fit_beside_minimap_with_gold():
    for large in (False, True):
        game = Game(seed=42, large_text=large)
        game.gold = 1234
        game.inventory.update(
            {"stun_bomb": 2, "frost_bomb": 1, "blink_scroll": 1,
             "brass_key": 1, "smoke_bomb": 1, "regeneration_potion": 1}
        )
        font = pygame.font.SysFont(None, 24 if large else 20, bold=large)
        minimap_left = minimap_rect(
            GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE,
            GRID_HEIGHT * TILE_SIZE,
        )[0]
        gold_line = next(
            line for line in game.hud_lines() if "Gold:" in line
        )
        assert font.size(gold_line)[0] < minimap_left - 16, gold_line


def test_shop_lines_fit_panel_both_text_sizes():
    game = _game_with_merchant(level=5, seed=3, gold=10)
    for large in (False, True):
        lines = game.shop_lines()
        (_left, top, width, height), _spacing = overlay_panel_rect(
            lines, large_text=large
        )
        font = pygame.font.SysFont(None, 24 if large else 20, bold=large)
        assert top + height <= GRID_HEIGHT * TILE_SIZE
        for line in lines:
            assert font.size(line)[0] <= width - 48, line


# -- minimap / rendering ---------------------------------------------------


def test_minimap_merchant_only_when_explored():
    game = _game_with_merchant()
    assert game.minimap_markers()["merchant"] == game.merchant.position
    game.explored.discard(game.merchant.position)
    assert game.minimap_markers()["merchant"] is None


def test_draw_merchant_both_renderers_palettes():
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            game = _game_with_merchant()
            game.palette = palette
            draw(screen, game, font, renderer=renderer)
            game.overlay = "shop"
            draw(screen, game, font, renderer=renderer)
            # Memory draw: explored but not visible.
            game.overlay = None
            game.player.position = game.rooms[0].center
            game._update_fov()
            draw(screen, game, font, renderer=renderer)


# -- saves -----------------------------------------------------------------


def test_save_round_trip_gold_and_merchant():
    game = _game_with_merchant(gold=77)
    game.merchant.stock[0].quantity = 1
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.gold == 77
    assert loaded.merchant is not None
    assert loaded.merchant.position == game.merchant.position
    assert loaded.merchant.stock[0].quantity == 1
    assert loaded.merchant.stock[0].price == 30


def test_old_save_without_gold_or_merchant_loads():
    game = Game(seed=42)
    data = game.to_save_data()
    del data["gold"]
    del data["merchant"]
    loaded = Game.from_save_data(data)
    assert loaded.gold == 0
    assert loaded.merchant is None


def test_corrupt_gold_and_merchant_rejected():
    game = _game_with_merchant()
    for mutate in (
        lambda d: d.update(gold=-1),
        lambda d: d.update(gold="lots"),
        lambda d: d.update(merchant={"position": [0, 0], "stock": []}),
        lambda d: d["merchant"].update(
            stock=[{"key": "arrows", "price": 0, "quantity": 1}]
        ),
        lambda d: d["merchant"].update(position=list(game.stairs)),
    ):
        data = copy.deepcopy(game.to_save_data())
        mutate(data)
        with pytest.raises(SaveError):
            Game.from_save_data(data)
