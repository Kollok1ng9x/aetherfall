"""Amulets: the third equipment slot and its four passives.

An amulet grants one passive while worn (vitality +5 max HP, ward
+1 defense, greed +10% foe gold, briar 1 thorns), follows the
house equip rule (strictly better gear score replaces; the
replaced piece drops back), joins the guaranteed floor plan last
on its own RNG stream, and saves additively.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.amulets import (
    AMULET_KEYS,
    PASSIVES,
    amulet_gear_score,
    equip_amulet,
    floor_amulet_key,
    gold_bonus,
    passive_for,
    unequip_amulet,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.items import Item, item_from_template
from aetherfall.core.lore import lore_text
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import (
    fighter_from_dict,
    fighter_to_dict,
    item_from_dict,
    item_to_dict,
)
from aetherfall.main import Game, load_item_templates


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((200, 200))
    yield


def hero(**overrides):
    fields = {
        "name": "Hero", "hp": 40, "max_hp": 40, "attack": 8,
        "defense": 2, "speed": 10, "position": (5, 5),
    }
    fields.update(overrides)
    return Fighter(**fields)


def amulet_item(key, position=(5, 5)):
    return item_from_template(key, load_item_templates()[key], position)


def enemy(position=(6, 5), hp=30, **overrides):
    fields = {
        "name": "Goblin", "hp": hp, "max_hp": hp, "attack": 4,
        "defense": 1, "speed": 10, "position": position,
        "key": "goblin_skirmisher",
    }
    fields.update(overrides)
    return Fighter(**fields)


def open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.stairs = (18, 10)
    game.explored = set()
    game.first_strike_ready = False
    game.companion_enabled = False  # exact math: no sprite zaps
    game._update_fov()
    return game


def wear(game, key):
    game.items = [amulet_item(key)]
    game._pick_up_items()
    assert game.player.amulet_key == key


# -- data ---------------------------------------------------------------------


def test_amulet_templates_carry_known_passives():
    templates = load_item_templates()
    assert set(AMULET_KEYS) <= set(templates)
    for key in AMULET_KEYS:
        template = templates[key]
        assert template["kind"] == "amulet"
        assert template["passive"] in PASSIVES
        item = amulet_item(key)
        assert item.kind == "amulet"
        assert item.passive == template["passive"]


def test_amulet_flavor_exists_in_all_languages():
    for key in AMULET_KEYS:
        for language in ("en", "pt", "es"):
            assert lore_text(f"item.{key}", language), (key, language)
        # Real translations, not copies of the English line.
        assert lore_text(f"item.{key}", "es") != lore_text(f"item.{key}", "en")
        assert lore_text(f"item.{key}", "pt") != lore_text(f"item.{key}", "en")


def test_gear_scores_and_unknown_passives():
    assert amulet_gear_score("vitality") == 2
    assert amulet_gear_score("ward") == 2
    assert amulet_gear_score("briar") == 2
    assert amulet_gear_score("greed") == 1
    assert amulet_gear_score("nope") == 0
    assert passive_for("nope") is None


# -- passives on/off ------------------------------------------------------------


def test_vitality_raises_max_hp_and_grants_the_health():
    fighter = hero(hp=30)
    equipped, message, replaced = equip_amulet(fighter, amulet_item("vitality_amulet"))
    assert equipped and replaced == ""
    assert "Vitality Amulet" in message and "+5 max HP" in message
    assert fighter.max_hp == 45
    assert fighter.hp == 35  # rose by the gain, like a level-up
    assert fighter.amulet_key == "vitality_amulet"
    assert fighter.amulet_passive == "vitality"
    assert fighter.amulet_score == 2
    # Unequip reverts: max falls, HP clamps into it, slot clears.
    assert unequip_amulet(fighter) == "vitality_amulet"
    assert fighter.max_hp == 40
    assert fighter.hp == 35
    assert fighter.amulet_key == "" and fighter.amulet_score == 0
    assert unequip_amulet(fighter) == ""


def test_vitality_unequip_clamps_hp_to_the_reduced_max():
    fighter = hero()
    equip_amulet(fighter, amulet_item("vitality_amulet"))
    assert (fighter.hp, fighter.max_hp) == (45, 45)
    unequip_amulet(fighter)
    assert (fighter.hp, fighter.max_hp) == (40, 40)


def test_ward_adds_one_defense_only_while_worn():
    fighter = hero()
    base = fighter.effective_defense
    equip_amulet(fighter, amulet_item("wardstone_amulet"))
    assert fighter.amulet_defense == 1
    assert fighter.effective_defense == base + 1
    unequip_amulet(fighter)
    assert fighter.amulet_defense == 0
    assert fighter.effective_defense == base


def test_briar_sets_thorns_only_while_worn():
    fighter = hero()
    equip_amulet(fighter, amulet_item("briar_amulet"))
    assert fighter.amulet_thorns == 1
    assert fighter.amulet_defense == 0
    unequip_amulet(fighter)
    assert fighter.amulet_thorns == 0


def test_greed_gold_bonus_math():
    fighter = hero()
    assert gold_bonus(fighter, 25) == 0  # nothing worn
    equip_amulet(fighter, amulet_item("gilded_amulet"))
    assert fighter.amulet_gold_percent == 10
    assert gold_bonus(fighter, 0) == 0  # never creates gold
    assert gold_bonus(fighter, 3) == 1  # 10% rounded up
    assert gold_bonus(fighter, 10) == 1
    assert gold_bonus(fighter, 25) == 3
    assert gold_bonus(fighter, 100) == 10
    unequip_amulet(fighter)
    assert gold_bonus(fighter, 100) == 0


# -- slot exclusivity / swap ----------------------------------------------------


def test_only_strictly_better_score_replaces():
    fighter = hero()
    equip_amulet(fighter, amulet_item("vitality_amulet"))  # score 2
    # Lower score: left where it lies, worn amulet untouched.
    equipped, message, replaced = equip_amulet(fighter, amulet_item("gilded_amulet"))
    assert not equipped and replaced == ""
    assert "leave the Gilded Amulet" in message
    assert fighter.amulet_key == "vitality_amulet"
    assert fighter.max_hp == 45
    # Equal score: also left (passives are sidegrades at a tie).
    equipped, _, replaced = equip_amulet(fighter, amulet_item("wardstone_amulet"))
    assert not equipped and replaced == ""
    assert fighter.amulet_key == "vitality_amulet"
    assert fighter.amulet_defense == 0


def test_swap_reverts_the_old_passive_and_drops_it():
    fighter = hero()
    equip_amulet(fighter, amulet_item("gilded_amulet"))  # score 1
    assert fighter.amulet_gold_percent == 10
    equipped, message, replaced = equip_amulet(fighter, amulet_item("briar_amulet"))
    assert equipped and replaced == "gilded_amulet"
    assert "You drop the Gilded Amulet." in message
    assert fighter.amulet_key == "briar_amulet"
    assert fighter.amulet_gold_percent == 0  # greed fully off
    assert fighter.amulet_thorns == 1


def test_equip_rejects_non_amulets_and_unknown_passives():
    fighter = hero()
    sword = item_from_template("sword", load_item_templates()["sword"], (5, 5))
    equipped, _, _ = equip_amulet(fighter, sword)
    assert not equipped
    mystery = Item(
        key="mystery_amulet", name="Mystery Amulet", kind="amulet",
        passive="nope", position=(5, 5),
    )
    equipped, _, _ = equip_amulet(fighter, mystery)
    assert not equipped
    assert fighter.amulet_key == ""


# -- floor generation -----------------------------------------------------------


def test_floor_amulet_key_gating_and_determinism():
    for seed in range(50):
        assert floor_amulet_key(1, seed) is None  # level 1: never
    seen = {floor_amulet_key(6, seed) for seed in range(400)}
    assert seen == set(AMULET_KEYS) | {None}
    assert floor_amulet_key(6, 123) == floor_amulet_key(6, 123)


def test_spawn_plan_differential_without_amulets(monkeypatch):
    """With the amulet roll disabled, a floor's items are untouched;
    with it live, the only extra items are amulets (at most one)."""
    import aetherfall.main as main_module

    for seed, level in ((42, 3), (7, 6), (99, 10), (1234, 2)):
        monkeypatch.setattr(
            main_module, "floor_amulet_key", lambda lvl, sd: None
        )
        plain = Game(seed=seed)
        plain.level = level
        plain._generate_level()
        plain_items = [(item.key, item.position) for item in plain.items]
        monkeypatch.undo()
        live = Game(seed=seed)
        live.level = level
        live._generate_level()
        live_items = [(item.key, item.position) for item in live.items]
        amulets = [entry for entry in live_items if entry[0] in AMULET_KEYS]
        assert len(amulets) <= 1
        assert [e for e in live_items if e[0] not in AMULET_KEYS] == plain_items


# -- in-game flows ----------------------------------------------------------------


def test_pickup_equips_and_swap_drops_the_replaced_amulet():
    game = open_game()
    wear(game, "gilded_amulet")
    assert game.items == []  # consumed from the floor
    # A better-score amulet on the same tile swaps; the old one
    # drops back on the floor, intact.
    game.items = [amulet_item("vitality_amulet")]
    game._pick_up_items()
    assert game.player.amulet_key == "vitality_amulet"
    assert game.player.max_hp == 45
    assert [item.key for item in game.items] == ["gilded_amulet"]
    # An equal-score amulet is left on the floor.
    game.items = [amulet_item("wardstone_amulet", position=(5, 5))]
    game._pick_up_items()
    assert game.player.amulet_key == "vitality_amulet"
    assert [item.key for item in game.items] == ["wardstone_amulet"]


def test_briar_amulet_reflects_melee_and_stacks_with_thorned_armor():
    game = open_game()
    wear(game, "briar_amulet")
    attacker = enemy(hp=10)
    game.enemies = [attacker]
    game.wait()  # adjacent enemy melee-attacks; briars prick back
    assert attacker.hp == 9
    assert any("briars on your Briar Amulet prick" in m for m in game.log)
    # A 1-HP attacker dies to the briars and the kill is recorded.
    game.enemies = [enemy(hp=1)]
    kills_before = game.enemies_defeated
    game.wait()
    assert not game.enemies[0].is_alive
    assert game.enemies_defeated == kills_before + 1


def test_gilded_amulet_enriches_foe_gold_drops():
    def kill_elite(with_amulet):
        game = open_game()
        game.quest = None  # isolate the drop: no quest gold rewards
        if with_amulet:
            wear(game, "gilded_amulet")
        game.enemies = [enemy(hp=1, is_elite=True)]
        gold_before = game.gold
        game.player_move(1, 0)  # melee kill; elites always pay gold
        return game.gold - gold_before

    base = kill_elite(False)
    assert base > 0
    enriched = kill_elite(True)
    assert enriched == base + (base * 10 + 99) // 100
    assert enriched > base


def test_amulet_text_and_inventory_line_name_the_worn_amulet():
    game = open_game()
    assert game.amulet_text() == "Amulet: none"
    wear(game, "wardstone_amulet")
    assert game.amulet_text().startswith("Amulet: Wardstone Amulet")
    assert "+1 defense" in game.amulet_text()
    assert "Amulet: Wardstone Amulet" in "\n".join(game.inventory_lines())


def test_item_description_names_the_passive():
    game = open_game()
    template = load_item_templates()["briar_amulet"]
    text = game._item_description(template, {})
    assert "melee attackers take 1 damage" in text


# -- codex ------------------------------------------------------------------------


def test_codex_counts_and_names_amulets_once_discovered():
    game = Game(seed=42)
    text = "\n".join(game.codex_lines())
    assert "/38 items" in text
    game.codex.items.add("gilded_amulet")
    game.codex_page = "items"
    text = "\n".join(game.codex_lines())
    assert "Gilded Amulet" in text
    assert "foes drop 10% more gold" in text


# -- saves ------------------------------------------------------------------------


def test_fighter_save_round_trip_keeps_the_worn_amulet():
    fighter = hero(hp=30)
    equip_amulet(fighter, amulet_item("vitality_amulet"))
    data = fighter_to_dict(fighter)
    loaded = fighter_from_dict(data, "player")
    assert loaded.amulet_key == "vitality_amulet"
    assert loaded.amulet_name == "Vitality Amulet"
    assert loaded.amulet_passive == "vitality"
    assert loaded.amulet_score == 2
    assert (loaded.hp, loaded.max_hp) == (35, 45)
    # The loaded amulet still unequips cleanly.
    assert unequip_amulet(loaded) == "vitality_amulet"
    assert (loaded.hp, loaded.max_hp) == (35, 40)


def test_old_fighter_saves_load_with_an_empty_amulet_slot():
    fighter = hero()
    equip_amulet(fighter, amulet_item("wardstone_amulet"))
    data = fighter_to_dict(fighter)
    for key in [k for k in data if k.startswith("amulet_")]:
        del data[key]
    loaded = fighter_from_dict(data, "player")
    assert loaded.amulet_key == ""
    assert loaded.amulet_defense == 0
    assert loaded.amulet_score == 0


def test_floor_amulet_item_save_round_trip():
    item = amulet_item("gilded_amulet", position=(3, 4))
    loaded = item_from_dict(item_to_dict(item), "items[0]")
    assert loaded.key == "gilded_amulet"
    assert loaded.kind == "amulet"
    assert loaded.passive == "greed"
    assert loaded.position == (3, 4)
    # Older saves omit the passive field entirely.
    data = item_to_dict(item)
    del data["passive"]
    loaded = item_from_dict(data, "items[0]")
    assert loaded.passive == ""
