"""Venombrand: the poison-proc weapon enchantment.

Covers the data definition and parser, the roll pool and depth
gate it shares with the Forge Shrine and the Tinker's reroll
pool, the pure proc math, the in-game proc through the bump and
spear reach funnels, the status system's own rules it rides
(poison applied via apply_status, wards refuse it, reapplying
refreshes instead of stacking), the Tinker write-back clearing
the venom chance on strip/reroll, and save round-trips.
"""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.enchantments import (
    DEFAULT_ENCHANTMENTS,
    VENOM_STREAM_OFFSET,
    apply_enchantment,
    choose_enchantment,
    enchantment_by_key,
    enchantments_from_templates,
    roll_venom_proc,
)
from aetherfall.core.items import equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import apply_status, get_status, has_status
from aetherfall.core.tinker import Tinker, choose_reroll_enchantment
from aetherfall.main import (
    Game,
    load_enchantments,
    load_item_templates,
    status_template,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((200, 200))
    yield


def gear_item(key, enchant_key="", position=(5, 5)):
    item = item_from_template(key, load_item_templates()[key], position)
    if enchant_key:
        apply_enchantment(
            item, enchantment_by_key(load_enchantments(), enchant_key)
        )
    return item


def open_game(level=1, seed=42):
    game = Game(seed=seed)
    game.level = level
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.shrines = []
    game.doors = []
    game.merchant = None
    game.tinker = None
    game.stairs = (18, 10)
    game.explored = set()
    game.companion_enabled = False  # no sprite zaps muddying the math
    game._update_fov()
    return game


def enemy(position=(6, 5), hp=30, **overrides):
    fields = {
        "name": "Goblin", "hp": hp, "max_hp": hp, "attack": 4,
        "defense": 1, "speed": 10, "position": position,
        "key": "goblin_skirmisher",
    }
    fields.update(overrides)
    return Fighter(**fields)


def arm_venombrand(game, key="sword", chance=None):
    """Equip a Venombrand weapon through the real pickup path."""
    game.items = [gear_item(key, "venombrand")]
    game._pick_up_items()
    assert game.player.weapon_enchant == "venombrand"
    if chance is not None:
        game.player.weapon_venom_chance = chance


# -- definition, data, parser -------------------------------------------------


def test_venombrand_definition_in_defaults_and_data():
    for enchantments in (load_enchantments(), DEFAULT_ENCHANTMENTS):
        brand = enchantment_by_key(enchantments, "venombrand")
        assert brand is not None
        assert brand.prefix == "Venombrand"
        assert brand.kinds == ("melee_weapon",)
        assert brand.venom_chance == pytest.approx(0.30)
        assert brand.weight == 2
        assert brand.score_bonus == 1
        # Same depth gate as its peer weapon traits.
        lifesteal = enchantment_by_key(enchantments, "lifesteal")
        frostbrand = enchantment_by_key(enchantments, "frostbrand")
        stormbrand = enchantment_by_key(enchantments, "stormbrand")
        assert brand.min_level == lifesteal.min_level == 4
        assert brand.min_level == frostbrand.min_level
        assert brand.min_level == stormbrand.min_level
        assert "poison" in brand.description
        assert "30%" in brand.description


def test_venom_chance_parsed_and_clamped():
    def parsed(value):
        data = {
            "enchantments": {
                "venombrand": {
                    "applies_to": ["melee_weapon"],
                    "venom_chance": value,
                }
            }
        }
        return enchantment_by_key(
            enchantments_from_templates(data), "venombrand"
        ).venom_chance

    assert parsed(0.5) == pytest.approx(0.5)
    assert parsed(7) == pytest.approx(1.0)  # clamped to 1
    assert parsed(-1) == pytest.approx(0.0)  # clamped to 0


# -- pools: drops, Forge Shrine, Tinker reroll ---------------------------------


def test_roll_pool_membership_and_depth_gate():
    enchantments = load_enchantments()
    # Below the gate (levels 1-3) venombrand never rolls for weapons.
    for level in (1, 2, 3):
        rng = random.Random(level)
        for _ in range(50):
            chosen = choose_enchantment(
                rng, enchantments, kind="melee_weapon", level=level
            )
            assert chosen is None or chosen.key != "venombrand"
    # At the gate and beyond it is in the weapon pool...
    rng = random.Random(4)
    rolled = {
        choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=4
        ).key
        for _ in range(200)
    }
    assert "venombrand" in rolled
    # ...but never on armor, at any depth.
    rng = random.Random(9)
    for _ in range(100):
        chosen = choose_enchantment(
            rng, enchantments, kind="armor", level=9
        )
        assert chosen is None or chosen.key != "venombrand"


def test_tinker_reroll_pool_includes_venombrand():
    # The reroll pool is the forge offer pool minus the carried
    # enchantment, so venombrand is rerollable-to like any brand.
    enchantments = load_enchantments()
    rolled = {
        choose_reroll_enchantment(
            random.Random(seed),
            enchantments,
            kind="melee_weapon",
            level=8,
            exclude_key="lifesteal",
        ).key
        for seed in range(60)
    }
    assert "venombrand" in rolled
    # Below the gate the reroll pool has no venombrand either.
    for seed in range(40):
        chosen = choose_reroll_enchantment(
            random.Random(seed),
            enchantments,
            kind="melee_weapon",
            level=3,
            exclude_key="plus_one",
        )
        assert chosen is None or chosen.key != "venombrand"


def test_forge_shrine_imbues_venombrand():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword")
    )
    assert equipped
    altar = Shrine(
        key="forge_shrine", name="Forge Shrine", position=(6, 5),
        color=(255, 150, 70), glyph="†", effect="forge",
        offered_enchant="venombrand",
    )
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)  # step onto the shrine: the choice opens
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "venombrand"
    assert game.player.weapon_venom_chance == pytest.approx(0.30)
    assert game.player.weapon_name == "Venombrand Sword"
    assert altar.spent


# -- item / fighter plumbing ----------------------------------------------------


def test_apply_enchantment_sets_item_fields_idempotently():
    item = gear_item("sword", "venombrand")
    assert item.name == "Venombrand Sword"
    assert item.enchant == "venombrand"
    assert item.venom_chance == pytest.approx(0.30)
    assert item.enchant_score == 1
    # Re-applying never stacks or double-names (replaced-gear path).
    apply_enchantment(
        item, enchantment_by_key(load_enchantments(), "venombrand")
    )
    assert item.name == "Venombrand Sword"
    assert item.venom_chance == pytest.approx(0.30)
    # Non-gear stays untouched.
    potion = gear_item("health_potion")
    apply_enchantment(
        potion, enchantment_by_key(load_enchantments(), "venombrand")
    )
    assert potion.enchant == "" and potion.venom_chance == 0.0


def test_equip_snapshots_chance_and_replacement_clears_it():
    game = open_game()
    arm_venombrand(game)
    assert game.player.weapon_venom_chance == pytest.approx(0.30)
    # A strictly better plain-trait weapon replaces it and the
    # venom chance goes with the old blade (axe +1 scores 4 > 3).
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "plus_one")
    )
    assert equipped
    assert game.player.weapon_enchant == "plus_one"
    assert game.player.weapon_venom_chance == 0.0


# -- pure proc math (seeded) ----------------------------------------------------


def test_roll_venom_proc_seeded_sequence():
    rng = random.Random(7)
    draws = [rng.random() for _ in range(20)]
    rng = random.Random(7)
    assert [roll_venom_proc(rng, 0.30) for _ in range(20)] == [
        draw < 0.30 for draw in draws
    ]
    # The chance clamps to 0..1 like the frost and storm rolls.
    assert roll_venom_proc(random.Random(1), 2.0) is True
    assert roll_venom_proc(random.Random(1), -1.0) is False
    assert roll_venom_proc(random.Random(1), 0.0) is False


def test_proc_roll_is_the_documented_seeded_stream():
    # The roll for a hit is a pure function of the level seed, the
    # turn count, and the struck tile (the documented formula), so
    # reloading before the hit can never re-roll it: tiles whose
    # stream value sits under the 30% threshold poison, others don't.
    game = open_game()
    arm_venombrand(game, chance=0.30)
    seed = (
        game._level_seed() + VENOM_STREAM_OFFSET + game.turn_count * 131
    )

    def roll_at(x, y):
        return random.Random(seed + x * 17 + y).random()

    under = next((x, 5) for x in range(3, 18) if roll_at(x, 5) < 0.30)
    over = next((x, 5) for x in range(3, 18) if roll_at(x, 5) >= 0.30)
    for tile, expect_poison in ((under, True), (over, False)):
        foe = enemy(position=tile)
        game.enemies = [foe]
        game._venombrand_proc(foe)
        assert has_status(foe, "poison") is expect_poison


# -- the proc through the status system ------------------------------------------


def test_proc_applies_the_existing_poison_at_its_data_strength():
    game = open_game()
    arm_venombrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    game._venombrand_proc(foe)
    poison = get_status(foe, "poison")
    assert poison is not None
    # The existing poison status, at its data duration/strength:
    # 1 damage per turn for 3 turns, from data/status_effects.json.
    template = status_template("poison")
    assert poison.damage_per_turn == template.damage_per_turn == 1
    assert poison.turns_remaining == template.turns_remaining == 3
    assert any("is poisoned" in m for m in game.log)


def test_reapplication_refreshes_instead_of_stacking():
    # The status system's own rule: reapplying poison refreshes —
    # the longer remaining duration and the stronger damage win;
    # durations and damage never add.
    foe = enemy()
    template = status_template("poison")
    apply_status(foe, template)
    poison = get_status(foe, "poison")
    poison.turns_remaining = 1  # nearly worn off
    message = apply_status(foe, template)
    assert message is not None and "refreshed" in message
    assert len([s for s in foe.statuses if s.key == "poison"]) == 1
    assert poison.turns_remaining == 3  # max(1, 3), not 1 + 3
    assert poison.damage_per_turn == 1  # max(1, 1), not 2


def test_proc_reapplication_through_the_brand_refreshes():
    game = open_game()
    arm_venombrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    game._venombrand_proc(foe)
    poison = get_status(foe, "poison")
    poison.turns_remaining = 1
    game._venombrand_proc(foe)
    assert len([s for s in foe.statuses if s.key == "poison"]) == 1
    assert poison.turns_remaining == 3
    assert any("refreshed" in m for m in game.log)


def test_ward_turns_the_poison_aside():
    game = open_game()
    arm_venombrand(game, chance=1.0)
    foe = enemy(warded=True)
    game.enemies = [foe]
    game._venombrand_proc(foe)
    assert not has_status(foe, "poison")
    assert any("ward turns aside" in m for m in game.log)


def test_proc_never_poisons_a_corpse():
    game = open_game()
    arm_venombrand(game, chance=1.0)
    foe = enemy(hp=0)
    log_before = len(game.log)
    game._venombrand_proc(foe)
    assert foe.statuses == []
    assert not any("poison" in m for m in game.log[log_before:])


def test_bump_hit_poisons_surviving_enemy():
    game = open_game()
    arm_venombrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    game.player_move(1, 0)
    assert foe.is_alive
    assert has_status(foe, "poison")
    assert any("is poisoned" in m for m in game.log)


def test_reach_strike_poisons_too():
    game = open_game()
    arm_venombrand(game, key="spear", chance=1.0)
    foe = enemy(position=(7, 5))
    game.enemies = [foe]
    game.player_move(1, 0)  # bump toward the foe two tiles away
    assert any("Reach strike!" in m for m in game.log)
    assert game.player.position == (5, 5)  # struck in place
    assert has_status(foe, "poison")


def test_no_proc_without_the_brand():
    game = open_game()
    game.items = [gear_item("sword")]  # plain sword
    game._pick_up_items()
    assert game.player.weapon_venom_chance == 0.0
    foe = enemy()
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not has_status(foe, "poison")


def test_killing_hit_never_poisons():
    game = open_game()
    arm_venombrand(game, chance=1.0)
    foe = enemy(hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    assert foe.statuses == []


# -- the Tinker write-back --------------------------------------------------------


def test_tinker_strip_clears_the_venom_chance():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword", "venombrand")
    )
    assert equipped
    assert game.player.weapon_venom_chance == pytest.approx(0.30)
    game.tinker = Tinker(position=(6, 5))
    game.gold = 200
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_remove()
    assert game.player.weapon_enchant == ""
    assert game.player.weapon_venom_chance == 0.0
    assert game.player.weapon_name == "Sword"
    assert game.tinker.spent


def test_tinker_reroll_clears_the_venom_chance():
    game = open_game(level=8)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "venombrand")
    )
    assert equipped
    game.tinker = Tinker(position=(6, 5))
    game.gold = 300
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_reroll()
    # The reroll lands on a different enchantment, and the venom
    # chance follows the new trait — it never lingers from the old.
    assert game.player.weapon_enchant != "venombrand"
    assert game.player.weapon_enchant != ""
    assert game.player.weapon_venom_chance == 0.0
    assert game.tinker.spent


# -- saves ------------------------------------------------------------------------


def test_save_round_trip_keeps_venom_fields():
    game = open_game(level=6)
    game.items = [
        gear_item("sword", "venombrand"),
        gear_item("axe", "venombrand", position=(8, 5)),
    ]
    game._pick_up_items()
    assert game.player.weapon_venom_chance == pytest.approx(0.30)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player == game.player
    floor_axe = [i for i in loaded.items if i.key == "axe"]
    assert floor_axe[0].venom_chance == pytest.approx(0.30)
    assert floor_axe[0].name == "Venombrand Axe"


def test_old_save_without_venom_fields_loads_at_zero():
    game = open_game(level=6)
    game.items = [gear_item("sword", "venombrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    # Strip the additive fields the way a pre-Venombrand save looks.
    def strip(node):
        if isinstance(node, dict):
            for field in ("weapon_venom_chance", "venom_chance"):
                node.pop(field, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)

    strip(data)
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_venom_chance == 0.0


def test_save_rejects_out_of_range_venom_chance():
    game = open_game(level=6)
    game.items = [gear_item("sword", "venombrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_venom_chance"] = 1.5
    with pytest.raises(SaveError):
        Game.from_save_data(data)
