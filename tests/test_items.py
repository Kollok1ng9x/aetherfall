"""Tests for item effects."""

from aetherfall.core.combat import Fighter
from aetherfall.core.items import Item, item_from_template, use_item


def make_hero(hp=20, max_hp=40):
    return Fighter(
        name="Hero", hp=hp, max_hp=max_hp, attack=8, defense=2, speed=10
    )


def test_potion_heals():
    hero = make_hero(hp=20)
    potion = Item(key="health_potion", name="Health Potion", kind="potion", heal=15)
    message = use_item(hero, potion)
    assert hero.hp == 35
    assert "recovers 15 HP" in message


def test_healing_is_capped_at_max_hp():
    hero = make_hero(hp=38)
    elixir = Item(key="elixir", name="Elixir of Vigor", kind="potion", heal=999)
    use_item(hero, elixir)
    assert hero.hp == 40


def test_potion_at_full_health_heals_nothing():
    hero = make_hero(hp=40)
    potion = Item(key="health_potion", name="Health Potion", kind="potion", heal=15)
    message = use_item(hero, potion)
    assert hero.hp == 40
    assert "full health" in message


def test_item_from_template():
    template = {"name": "Health Potion", "kind": "potion", "heal": 15,
                "color": [220, 80, 80]}
    item = item_from_template("health_potion", template, (3, 4))
    assert item.name == "Health Potion"
    assert item.heal == 15
    assert item.position == (3, 4)
    assert item.color == (220, 80, 80)
