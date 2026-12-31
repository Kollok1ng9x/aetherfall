"""Scroll of Mapping: geometry-only floor charting.

The Scroll of Reveal already maps a floor the loud way — the
whole floor joins explored memory (so stairs/shrines/doors mark
on the minimap) and every foe is alerted. The Scroll of Mapping
is the quiet counterpart: the layout is charted into a separate
``mapped_tiles`` memory that only the minimap's tile painter
reads, so no marker can surface from it, nothing is alerted,
and true explored memory (board dimming, click-to-move,
companion hints) is never touched.
"""

import copy
import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.consumables import (
    CONSUMABLE_ORDER,
    CONSUMABLES,
    USABLE_CONSUMABLES,
    spawn_keys,
)
from aetherfall.core.doors import LockedDoor
from aetherfall.core.items import item_from_template
from aetherfall.core.lore import item_flavor
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.merchant import sell_price, stock_for_level
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.traps import Trap
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    load_item_templates,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


def open_game(**kwargs):
    """A bare 20x12 all-floor room, hero mid-floor, nothing else."""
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
    game.mapped_tiles = set()
    game._update_fov()
    return game


def foe(position, name="Goblin", **kwargs):
    defaults = {
        "hp": 30, "max_hp": 30, "attack": 5, "defense": 1,
        "speed": 10, "position": position, "key": "goblin_skirmisher",
    }
    defaults.update(kwargs)
    return Fighter(name=name, **defaults)


def give(game, key, count=1):
    game.inventory[key] = game.inventory.get(key, 0) + count


def whole_floor(game):
    return {
        (x, y)
        for y, row in enumerate(game.grid)
        for x in range(len(row))
    }


# -- catalog / availability ----------------------------------------------


def test_catalog_appends_without_moving_existing_numbers():
    # Appended last in its wave: every earlier entry keeps its
    # overlay number and rotation index (the adrenaline pin from
    # its own wave). Throwing knives appended after it in 0.49.0,
    # and the Briar Draught after them; mapping's index is unmoved.
    assert CONSUMABLE_ORDER[-3] == "mapping_scroll"
    assert CONSUMABLE_ORDER.index("mapping_scroll") == 7
    assert CONSUMABLE_ORDER.index("reveal_scroll") == 2
    assert spawn_keys(4, 2) == ["adrenaline_draught"]
    assert "mapping_scroll" in USABLE_CONSUMABLES
    spec = CONSUMABLES["mapping_scroll"]
    template = load_item_templates()["mapping_scroll"]
    assert template["name"] == spec.name == "Scroll of Mapping"
    assert template["kind"] == spec.kind == "scroll"
    assert template["effect"] == spec.effect == "mapping"


def test_floor_spawn_rotation_reaches_it_from_level_2():
    assert spawn_keys(5, 2) == ["mapping_scroll"]
    game = Game(seed=5)
    game.level = 2
    game._generate_level()
    assert any(item.key == "mapping_scroll" for item in game.items)


def test_merchant_stocks_it_from_level_3_at_30_gold():
    assert "mapping_scroll" not in [
        entry.key for entry in stock_for_level(2)
    ]
    entries = {e.key: e for e in stock_for_level(3)}
    assert entries["mapping_scroll"].price == 30
    assert entries["mapping_scroll"].quantity == 1
    merchant_data = json.loads((DATA_DIR / "merchant.json").read_text())
    assert merchant_data["merchant"]["prices"]["mapping_scroll"] == 30
    # Stocked, so buy-back values it at half like any stocked good.
    assert sell_price("mapping_scroll", "scroll") == 15


# -- the chart itself ------------------------------------------------------


def test_use_charts_whole_floor_geometry_only():
    game = open_game()
    far = foe((18, 1), name="Far Goblin")
    game.enemies = [far]
    assert (19, 0) not in game.explored
    assert (19, 0) not in game.minimap_markers()["explored"]
    visible_before = set(game.visible)
    give(game, "mapping_scroll")
    assert game.use_consumable("mapping_scroll")
    assert game.consumable_count("mapping_scroll") == 0
    # The chart covers the floor, and the minimap paints it...
    assert game.mapped_tiles == whole_floor(game)
    assert game.minimap_markers()["explored"] == whole_floor(game)
    # ...but true explored memory gained nothing beyond sight,
    # sight itself is unchanged, and nobody was alerted.
    assert (19, 0) not in game.explored
    assert game.stairs not in game.explored
    assert game.visible == visible_before
    assert far.alerted_turns == 0
    assert any(
        "charted on your map" in line for line in game.log
    )


def test_use_surfaces_no_markers_and_keeps_traps_hidden():
    game = open_game()
    door = LockedDoor(position=(15, 5), alcove=(16, 5))
    shrine = Shrine(
        key="healing_shrine", name="Healing Shrine", position=(14, 3)
    )
    trap = Trap(
        key="spike_trap", name="Spike Trap", position=(12, 5),
        damage=6, glyph="^",
    )
    potion = item_from_template(
        "health_potion", load_item_templates()["health_potion"], (16, 8)
    )
    game.doors = [door]
    game.shrines = [shrine]
    game.traps = [trap]
    game.items = [potion]
    game.enemies = [foe((17, 2))]
    give(game, "mapping_scroll")
    assert game.use_consumable("mapping_scroll")
    markers = game.minimap_markers()
    # Geometry is charted; not one feature marker surfaces.
    assert markers["explored"] == whole_floor(game)
    assert markers["stairs"] is None
    assert markers["doors"] == []
    assert markers["shrines"] == []
    assert markers["chest"] is None
    assert markers["merchant"] is None
    assert markers["boss"] is None
    assert markers["npcs"] == []
    # The hidden trap stays hidden and unmarked, and the floor
    # item/enemy are exactly as (in)visible as before.
    assert markers["traps"] == []
    assert trap.revealed is False
    assert potion.position not in game.explored
    assert (17, 2) not in game.explored


def test_use_costs_a_turn():
    game = open_game()
    give(game, "mapping_scroll")
    before = game.turn_count
    assert game.use_consumable("mapping_scroll")
    assert game.turn_count == before + 1


def test_second_scroll_on_a_charted_floor_is_kept():
    game = open_game()
    give(game, "mapping_scroll", count=2)
    assert game.use_consumable("mapping_scroll")
    assert not game.use_consumable("mapping_scroll")
    assert game.consumable_count("mapping_scroll") == 1


def test_reveal_still_works_after_mapping_and_mapping_refused_after_reveal():
    game = open_game()
    give(game, "mapping_scroll")
    give(game, "reveal_scroll")
    assert game.use_consumable("mapping_scroll")
    # Mapping is not exploring: the loud scroll still has
    # something to add (markers + the alert), so it is not refused.
    assert game.use_consumable("reveal_scroll")
    assert game.stairs in game.explored
    # And once truly mapped, a mapping scroll has nothing to add.
    give(game, "mapping_scroll")
    assert not game.use_consumable("mapping_scroll")
    assert game.consumable_count("mapping_scroll") == 1


def test_chart_is_one_floor_only():
    game = open_game()
    give(game, "mapping_scroll")
    assert game.use_consumable("mapping_scroll")
    assert game.mapped_tiles
    game.level = 2
    game._generate_level()
    assert game.mapped_tiles == set()


# -- saves -------------------------------------------------------------------


def test_save_round_trip_keeps_the_chart():
    game = open_game()
    give(game, "mapping_scroll")
    assert game.use_consumable("mapping_scroll")
    data = game.to_save_data()
    assert data["mapped_tiles"] == sorted(
        list(position) for position in whole_floor(game)
    )
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.mapped_tiles == game.mapped_tiles
    # The loaded chart still paints geometry without markers.
    markers = loaded.minimap_markers()
    assert markers["explored"] == whole_floor(loaded)
    assert markers["stairs"] is None


def test_old_save_without_mapped_tiles_loads_uncharted():
    game = open_game()
    data = game.to_save_data()
    del data["mapped_tiles"]
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.mapped_tiles == set()


def test_corrupt_mapped_tiles_are_rejected():
    game = open_game()
    data = game.to_save_data()
    data["mapped_tiles"] = "not-a-list"
    with pytest.raises(SaveError):
        Game.from_save_data(copy.deepcopy(data))
    data = game.to_save_data()
    data["mapped_tiles"] = [[9999, 0]]
    with pytest.raises(SaveError):
        Game.from_save_data(copy.deepcopy(data))


# -- codex / text --------------------------------------------------------------


def test_codex_entry_and_use_overlay_describe_the_trade():
    game = Game(seed=42)
    game.codex.discover_item("mapping_scroll")
    game.codex_page = "items"
    text = "\n".join(game.codex_lines())
    assert "Scroll of Mapping" in text
    assert "no markers, no alarm" in text
    give(game, "mapping_scroll")
    overlay = "\n".join(game.use_item_lines())
    assert "Scroll of Mapping" in overlay
    assert "geometry only" in overlay


def test_item_flavor_in_all_three_languages():
    english = item_flavor("mapping_scroll", "en")
    portuguese = item_flavor("mapping_scroll", "pt")
    spanish = item_flavor("mapping_scroll", "es")
    assert english and portuguese and spanish
    assert spanish != english
    assert portuguese != english
