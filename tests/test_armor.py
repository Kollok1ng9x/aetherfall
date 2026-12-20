"""Tests for data-driven armor equipment."""

import copy

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.items import Item, equip_armor, item_from_template
from aetherfall.core.map_gen import Room
from aetherfall.main import Game, load_item_templates


def hero(defense=2):
    return Fighter(
        name="Hero", hp=40, max_hp=40, attack=8, defense=defense, speed=10
    )


def armor_item(key="chainmail", bonus=2, position=(5, 5)):
    template = load_item_templates()[key]
    return item_from_template(key, template, position)


def open_game():
    game = Game(seed=42)
    game.grid = [[0] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def test_armor_templates_are_data_driven():
    templates = load_item_templates()
    for key, bonus in (
        ("leather_armor", 1),
        ("chainmail", 2),
        ("plate_armor", 3),
    ):
        assert templates[key]["kind"] == "armor"
        assert templates[key]["defense_bonus"] == bonus
        item = armor_item(key, bonus)
        assert item.defense_bonus == bonus


def test_equip_armor_adds_to_effective_defense():
    fighter = hero()
    equipped, message, replaced = equip_armor(fighter, armor_item())
    assert equipped
    assert replaced == ""
    assert fighter.armor_bonus == 2
    assert fighter.armor_name == "Chainmail"
    assert fighter.effective_defense == 4
    assert "total defense 4" in message


def test_armor_reduces_melee_and_ranged_damage_with_minimum_one():
    fighter = hero()
    equip_armor(fighter, armor_item("plate_armor", 3))  # total defense 5
    goblin = Fighter(
        name="Goblin", hp=10, max_hp=10, attack=7, defense=0, speed=10
    )
    resolve_attack(goblin, fighter)  # melee 7 - 5 = 2
    assert fighter.hp == 38
    archer = Fighter(
        name="Skeleton Archer", hp=12, max_hp=12, attack=6, defense=1, speed=9
    )
    resolve_attack(archer, fighter, damage_value=6, verb="shoots")  # 6-5=1
    assert fighter.hp == 37
    weak = Fighter(
        name="Cave Bat", hp=6, max_hp=6, attack=3, defense=0, speed=16
    )
    resolve_attack(weak, fighter)  # minimum damage still applies
    assert fighter.hp == 36


def test_only_strictly_better_armor_replaces_and_old_is_returned():
    fighter = hero()
    equip_armor(fighter, armor_item("chainmail", 2))
    equipped, message, replaced = equip_armor(
        fighter, armor_item("leather_armor", 1)
    )
    assert not equipped
    assert replaced == ""
    assert fighter.armor_name == "Chainmail"
    assert "as good or better" in message
    equipped, message, replaced = equip_armor(fighter, armor_item("chainmail", 2))
    assert not equipped  # equal armor does not swap
    equipped, message, replaced = equip_armor(
        fighter, armor_item("plate_armor", 3)
    )
    assert equipped
    assert replaced == "chainmail"
    assert fighter.armor_name == "Plate Armor"
    assert "drop the Chainmail" in message


def test_non_armor_cannot_be_equipped():
    fighter = hero()
    potion = Item(key="health_potion", name="Health Potion", kind="potion", heal=15)
    equipped, _, _ = equip_armor(fighter, potion)
    assert not equipped
    assert fighter.armor_bonus == 0


def test_armor_spawns_every_level_and_improves_with_depth():
    expected = {1: "leather_armor", 2: "leather_armor", 3: "chainmail",
                5: "chainmail", 6: "plate_armor", 10: "plate_armor"}
    for level, key in expected.items():
        game = Game(seed=42)
        game.level = level
        game._generate_level()
        armors = [item for item in game.items if item.kind == "armor"]
        assert len(armors) == 1, level
        assert armors[0].key == key, level
        positions = [item.position for item in game.items]
        assert len(positions) == len(set(positions))


def test_pickup_equips_better_armor_and_drops_old_on_floor():
    game = open_game()
    game.items = [armor_item("leather_armor", 1)]
    game._pick_up_items()
    assert game.player.armor_name == "Leather Armor"
    assert game.items == []
    assert any("equip the Leather Armor" in m for m in game.log)
    game.items = [armor_item("chainmail", 2)]
    game._pick_up_items()
    assert game.player.armor_name == "Chainmail"
    assert game.player.effective_defense == 4
    # Old armor is on the floor, not destroyed.
    assert [item.key for item in game.items] == ["leather_armor"]
    # Stepping on the worse armor leaves it there with a clear log line.
    game._pick_up_items()
    assert game.player.armor_name == "Chainmail"
    assert [item.key for item in game.items] == ["leather_armor"]
    assert any("leave the Leather Armor" in m for m in game.log)


def test_inventory_shows_armor_and_total_defense():
    game = open_game()
    assert "Armor: none, defense 2" in "\n".join(game.inventory_lines())
    game.items = [armor_item("chainmail", 2)]
    game._pick_up_items()
    assert "Armor: Chainmail (+2), defense 4" in "\n".join(
        game.inventory_lines()
    )
    # The HUD supplies row stays compact: short labels only.
    assert "Stun " in game.hud_lines()[1]


def test_armor_save_load_round_trip():
    game = open_game()
    game.items = [armor_item("plate_armor", 3), armor_item("leather_armor", 1, (7, 5))]
    game._pick_up_items()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player.armor_key == "plate_armor"
    assert loaded.player.armor_name == "Plate Armor"
    assert loaded.player.armor_bonus == 3
    assert loaded.player.effective_defense == 5
    floor_armor = [item for item in loaded.items if item.kind == "armor"]
    assert len(floor_armor) == 1
    assert floor_armor[0].defense_bonus == 1
    assert loaded.player == game.player
