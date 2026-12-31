"""Throwing Knives: a stackable ranged consumable for melee builds.

Using the stack from the use-item overlay opens targeting for
free; confirming (shoot key/button, or a second click on the
selected target — all paths route through ``Game.shoot``) throws
one knife for a flat 6 damage through the normal ranged path:
defense reduces it, minimum 1, no bow and no arrows involved.

Miss precedent, from the bow: this game has no accuracy roll and
no firing at tiles — targeted ranged attacks only ever confirm
on a legal target and always connect, while every failed or
cancelled attempt (no legal target, a selection that died, moved,
or lost line of sight) spends neither ammunition nor turn. The
knife follows that precedent exactly, and the tests below pin
the failure side as the "miss" case.
"""

import copy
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
    KNIFE_BUNDLE,
    KNIFE_DAMAGE,
    KNIFE_RANGE,
    USABLE_CONSUMABLES,
    spawn_keys,
)
from aetherfall.core.items import item_from_template
from aetherfall.core.lore import item_flavor
from aetherfall.core.map_gen import FLOOR, WALL, Room
from aetherfall.core.merchant import catalog_price, sell_price, stock_for_level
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


def aim(game, target):
    """Use the knife stack; targeting opens on ``target``."""
    assert game.use_consumable("throwing_knives")
    assert game.knife_targeting and game.targeting_mode
    assert game.selected_target is target


# -- catalog / availability ----------------------------------------------


def test_catalog_appends_without_moving_existing_numbers():
    # Appended last: every earlier entry keeps its overlay number
    # and rotation index (the pins the earlier waves set). The
    # wave-5 Briar Draught appended after the knives in its turn;
    # the knives' own positions are unmoved.
    assert CONSUMABLE_ORDER[-1] == "briar_draught"
    assert CONSUMABLE_ORDER[-2] == "throwing_knives"
    assert CONSUMABLE_ORDER[-3] == "mapping_scroll"
    assert CONSUMABLE_ORDER.index("haste_draught") == 0
    assert CONSUMABLE_ORDER.index("reveal_scroll") == 2
    assert CONSUMABLE_ORDER.index("adrenaline_draught") == 6
    assert "throwing_knives" in USABLE_CONSUMABLES
    spec = CONSUMABLES["throwing_knives"]
    template = load_item_templates()["throwing_knives"]
    assert template["name"] == spec.name == "Throwing Knives"
    assert template["kind"] == spec.kind == "ammo"
    assert template["effect"] == spec.effect == "throwing_knives"
    # The template's numbers are the catalog constants, so data
    # and rules can never disagree about the throw.
    assert template["amount"] == KNIFE_BUNDLE == 3
    assert template["damage"] == KNIFE_DAMAGE == 6
    assert template["range"] == KNIFE_RANGE == 5


def test_floor_spawn_rotation_reaches_knives_from_level_2():
    assert spawn_keys(6, 2) == ["throwing_knives"]
    # The earlier waves' rotation pins survive the longer catalog.
    assert spawn_keys(5, 2) == ["mapping_scroll"]
    assert spawn_keys(4, 2) == ["adrenaline_draught"]
    game = Game(seed=6)
    game.level = 2
    game._generate_level()
    assert any(item.key == "throwing_knives" for item in game.items)


def test_merchant_stocks_bundles_and_never_buys_single_knives_back():
    entries = {entry.key: entry for entry in stock_for_level(2)}
    assert entries["throwing_knives"].price == 15
    assert entries["throwing_knives"].quantity == 2
    assert "throwing_knives" not in {
        entry.key for entry in stock_for_level(1)
    }
    assert catalog_price("throwing_knives") == 15
    # Ammunition-kind, like arrows: no buy-back, so a bundle can
    # never be resold blade by blade for more than it cost.
    assert sell_price("throwing_knives", "ammo") is None


def test_pickup_and_purchase_grant_the_bundle():
    template = load_item_templates()["throwing_knives"]
    item = item_from_template("throwing_knives", template, (0, 0))
    # Both grants read the template amount (the generic pickup
    # and shop paths), so one find is a usable stack of 3.
    assert item.amount == KNIFE_BUNDLE


# -- the throw -------------------------------------------------------------


def test_throw_damage_is_flat_and_reduced_by_defense():
    game = open_game()
    target = foe((8, 5), defense=2)
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 3)
    aim(game, target)
    assert game.knife_forecast(target).damage == KNIFE_DAMAGE - 2
    turns = game.turn_count
    game.shoot()
    assert target.hp == 30 - (KNIFE_DAMAGE - 2)
    assert game.consumable_count("throwing_knives") == 2
    assert game.turn_count == turns + 1
    assert not game.knife_targeting and not game.targeting_mode


def test_throw_damage_never_drops_below_one():
    game = open_game()
    target = foe((8, 5), defense=KNIFE_DAMAGE + 10)
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 1)
    aim(game, target)
    game.shoot()
    assert target.hp == 29


def test_throw_can_kill():
    game = open_game()
    target = foe((7, 5), hp=4, max_hp=4, defense=0)
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 1)
    aim(game, target)
    game.shoot()
    assert not target.is_alive
    assert game.consumable_count("throwing_knives") == 0


def test_throw_works_with_no_bow_and_no_arrows():
    game = open_game()
    # The niche: a melee build with no ranged weapon at all.
    game.inventory.pop("short_bow", None)
    game.inventory.pop("arrows", None)
    assert game.bow() is None
    target = foe((8, 5), defense=0)
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 2)
    aim(game, target)
    game.shoot()
    assert target.hp == 30 - KNIFE_DAMAGE


def test_throw_never_consumes_arrows():
    game = open_game()
    target = foe((8, 5), defense=0)
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 1)
    give(game, "poison_arrows", 1)
    arrows = game.inventory["arrows"]
    aim(game, target)
    game.shoot()
    assert game.inventory["arrows"] == arrows
    assert game.inventory["poison_arrows"] == 1


# -- range / line of sight -------------------------------------------------


def test_no_target_in_range_refuses_and_keeps_the_knife():
    game = open_game()
    far = foe((11, 5))  # 6 tiles: bow reach, past knife range.
    game.enemies = [far]
    game._update_fov()
    give(game, "throwing_knives", 2)
    turns = game.turn_count
    assert not game.use_consumable("throwing_knives")
    assert not game.knife_targeting and not game.targeting_mode
    assert game.consumable_count("throwing_knives") == 2
    assert game.turn_count == turns
    assert "No enemy in knife range" in game.log[-1]


def test_wall_blocks_the_throw():
    game = open_game()
    game.grid[5][7] = WALL  # between hero (5, 5) and foe (8, 5)
    target = foe((8, 5))
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 1)
    assert not game.use_consumable("throwing_knives")
    assert game.consumable_count("throwing_knives") == 1


def test_adjacent_foe_is_a_melee_problem_not_a_throw():
    game = open_game()
    target = foe((6, 5))  # distance 1 < MIN_RANGED_DISTANCE
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 1)
    assert not game.use_consumable("throwing_knives")
    assert game.consumable_count("throwing_knives") == 1


def test_edge_of_range_is_legal():
    game = open_game()
    target = foe((10, 5))  # exactly KNIFE_RANGE tiles away
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 1)
    aim(game, target)


# -- the "miss" precedent: failed attempts spend nothing -------------------


def test_cancelled_throw_spends_nothing():
    game = open_game()
    target = foe((8, 5))
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 2)
    aim(game, target)
    turns = game.turn_count
    assert game.cancel_targeting()
    assert not game.knife_targeting
    assert game.consumable_count("throwing_knives") == 2
    assert game.turn_count == turns


def test_target_moved_out_of_range_spends_nothing():
    game = open_game()
    target = foe((8, 5))
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 2)
    aim(game, target)
    target.position = (14, 5)  # steps out of knife range
    game._update_fov()
    turns = game.turn_count
    game.shoot()
    assert target.hp == 30
    assert game.consumable_count("throwing_knives") == 2
    assert game.turn_count == turns
    assert not game.knife_targeting and not game.targeting_mode
    assert "no longer a legal throw" in game.log[-1]


def test_target_killed_before_the_throw_spends_nothing():
    game = open_game()
    target = foe((8, 5))
    game.enemies = [target]
    game._update_fov()
    give(game, "throwing_knives", 1)
    aim(game, target)
    target.hp = 0
    turns = game.turn_count
    game.shoot()
    assert game.consumable_count("throwing_knives") == 1
    assert game.turn_count == turns


def test_cycle_target_stays_inside_knife_range():
    game = open_game()
    near = foe((8, 5), name="Near Goblin")
    far = foe((11, 5), name="Far Goblin")  # bow-legal, knife-illegal
    game.enemies = [near, far]
    game._update_fov()
    assert far in game.bow_targets()
    give(game, "throwing_knives", 3)
    aim(game, near)
    # Tab cycling a pending throw never offers the far foe.
    assert game.cycle_target() is near
    assert game.selected_target is near


# -- saves -------------------------------------------------------------------


def test_save_round_trip_keeps_the_stack():
    game = open_game()
    give(game, "throwing_knives", 5)
    data = game.to_save_data()
    assert data["inventory"]["throwing_knives"] == 5
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.consumable_count("throwing_knives") == 5
    # Targeting is transient UI state: a loaded game never
    # resumes mid-aim with a knife it may no longer hold.
    assert not loaded.knife_targeting and not loaded.targeting_mode


# -- text: overlay, codex, localization -------------------------------------


def test_use_overlay_lists_knives_at_their_catalog_number():
    game = open_game()
    give(game, "throwing_knives", 2)
    lines = game.use_item_lines()
    number = USABLE_CONSUMABLES.index("throwing_knives") + 1
    assert any(
        line.startswith(f"{number} Throwing Knives x2")
        for line in lines
    )


def test_codex_entry_describes_the_throw():
    game = Game(seed=42)
    game.codex.discover_item("throwing_knives")
    game.codex_page = "items"
    text = "\n".join(game.codex_lines())
    assert "/39 items" in text
    assert "Throwing Knives" in text
    assert "no bow needed" in text


def test_item_description_names_damage_range_and_the_missing_bow():
    game = open_game()
    template = load_item_templates()["throwing_knives"]
    from aetherfall.main import load_status_templates

    text = game._item_description(template, load_status_templates())
    assert f"{KNIFE_DAMAGE} damage" in text
    assert f"range {KNIFE_RANGE}" in text
    assert "no bow needed" in text


def test_localized_aim_refusal_and_flavor():
    game = open_game()
    give(game, "throwing_knives", 1)
    game.lang = "es"
    assert not game.use_consumable("throwing_knives")
    assert "Ningún enemigo al alcance del cuchillo" in game.log[-1]
    target = foe((8, 5))
    game.enemies = [target]
    game._update_fov()
    aim(game, target)
    assert "Apuntando un cuchillo a Goblin" in game.log[-1]
    game.cancel_targeting(log=False)
    game.lang = "pt"
    assert game.use_consumable("throwing_knives")
    assert "Mirando uma faca em Goblin" in game.log[-1]
    assert item_flavor("throwing_knives", "en")
    assert "arco" in item_flavor("throwing_knives", "pt")
    assert "arco" in item_flavor("throwing_knives", "es")
    assert item_flavor("throwing_knives", "pt") != item_flavor(
        "throwing_knives", "en"
    )
