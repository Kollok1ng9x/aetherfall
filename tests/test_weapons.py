"""Tests for data-driven melee weapons and the Ember Imp."""

import copy

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.items import Item, equip_weapon, item_from_template
from aetherfall.core.map_gen import Room
from aetherfall.main import Game, load_enemy_templates, load_item_templates


def hero(attack=8):
    return Fighter(name="Hero", hp=40, max_hp=40, attack=attack, defense=2, speed=10)


def weapon_item(key="sword", position=(5, 5)):
    return item_from_template(key, load_item_templates()[key], position)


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


def test_weapon_templates_are_data_driven():
    templates = load_item_templates()
    for key, bonus in (("dagger", 1), ("sword", 2), ("axe", 3)):
        assert templates[key]["kind"] == "melee_weapon"
        assert templates[key]["attack_bonus"] == bonus
        assert weapon_item(key).attack_bonus == bonus


def test_equip_weapon_adds_to_melee_only_not_bow():
    fighter = hero()
    equipped, message, replaced = equip_weapon(fighter, weapon_item())
    assert equipped and replaced == ""
    assert fighter.effective_attack == 10
    assert "total attack 10" in message
    goblin = Fighter(name="Goblin", hp=30, max_hp=30, attack=4, defense=1, speed=10)
    resolve_attack(fighter, goblin)  # melee 10 - 1 = 9
    assert goblin.hp == 21
    resolve_attack(fighter, goblin, damage_value=5, verb="shoots")  # bow 5-1
    assert goblin.hp == 17


def test_only_strictly_better_weapon_replaces_and_old_returned():
    fighter = hero()
    equip_weapon(fighter, weapon_item("sword"))
    equipped, message, replaced = equip_weapon(fighter, weapon_item("dagger"))
    assert not equipped and replaced == ""
    assert fighter.weapon_name == "Sword"
    assert "as good or better" in message
    equipped, _, _ = equip_weapon(fighter, weapon_item("sword"))
    assert not equipped  # equal does not swap
    equipped, message, replaced = equip_weapon(fighter, weapon_item("axe"))
    assert equipped and replaced == "sword"
    assert fighter.weapon_name == "Axe"
    assert "drop the Sword" in message


def test_non_weapon_cannot_be_equipped_and_bow_is_not_melee():
    fighter = hero()
    bow = weapon_item("short_bow")
    equipped, _, _ = equip_weapon(fighter, bow)
    assert not equipped and fighter.weapon_bonus == 0
    potion = Item(key="health_potion", name="Health Potion", kind="potion", heal=15)
    assert not equip_weapon(fighter, potion)[0]


def test_weapon_spawns_every_level_and_improves_with_depth():
    # The floor's one weapon is the band's classic, or its spear
    # (same band, rolled on the spear stream — see core/leveling.py).
    expected = {
        1: ("dagger", "short_spear"), 2: ("dagger", "short_spear"),
        3: ("sword", "spear"), 5: ("sword", "spear"),
        6: ("axe", "war_spear"), 10: ("axe", "war_spear"),
    }
    for level, keys in expected.items():
        game = Game(seed=42)
        game.level = level
        game._generate_level()
        weapons = [i for i in game.items if i.kind == "melee_weapon"]
        assert len(weapons) == 1 and weapons[0].key in keys, level
        positions = [i.position for i in game.items]
        assert len(positions) == len(set(positions))


def test_pickup_equips_better_weapon_and_drops_old():
    game = open_game()
    game.items = [weapon_item("dagger")]
    game._pick_up_items()
    assert game.player.weapon_name == "Dagger" and game.items == []
    game.items = [weapon_item("sword")]
    game._pick_up_items()
    assert game.player.weapon_name == "Sword"
    assert [i.key for i in game.items] == ["dagger"]
    game._pick_up_items()  # worse weapon stays, clear log
    assert game.player.weapon_name == "Sword"
    assert [i.key for i in game.items] == ["dagger"]
    assert any("leave the Dagger" in m for m in game.log)


def test_inventory_shows_weapon_and_total_attack():
    game = open_game()
    assert "Weapon: none, attack 8" in "\n".join(game.inventory_lines())
    game.items = [weapon_item("axe")]
    game._pick_up_items()
    assert "Weapon: Axe (+3), attack 11" in "\n".join(
        game.inventory_lines()
    )


def test_weapon_save_load_and_old_save_unarmed():
    game = open_game()
    game.items = [weapon_item("axe"), weapon_item("dagger", (7, 5))]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_key == "axe"
    assert loaded.player.effective_attack == 11
    floor = [i for i in loaded.items if i.kind == "melee_weapon"]
    assert len(floor) == 1 and floor[0].attack_bonus == 1
    # 0.6.0 save: no weapon fields anywhere loads unarmed.
    old = copy.deepcopy(data)
    for field in ("weapon_bonus", "weapon_key", "weapon_name"):
        old["player"].pop(field)
    for item in old["items"]:
        item.pop("attack_bonus", None)
    old.pop("enemies_defeated", None)
    loaded_old = Game.from_save_data(old)
    assert loaded_old.player.weapon_bonus == 0
    assert loaded_old.enemies_defeated == 0


def test_ember_imp_spawns_in_normal_pool_with_profile():
    templates = load_enemy_templates()
    assert templates["ember_imp"]["status_on_hit"] == "poison"
    seen = False
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        for enemy in game.enemies:
            if enemy.key == "ember_imp":
                seen = True
                assert enemy.ranged_range == 5
                assert enemy.inflicts_status is not None
                assert enemy.inflicts_status.key == "poison"
                assert not enemy.is_boss
    assert seen, "ember imp never spawned in 60 seeded level-3 floors"
