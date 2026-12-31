"""Frostbrand: the freeze-proc weapon enchantment.

Covers the data definition and parser, the roll pool and depth
gate it shares with the Forge Shrine, the pure proc math (boss
resistance included), the in-game proc through the bump and spear
reach funnels, the anti-lock rules (thaw immunity, shatter on
damage), and save round-trips.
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
    FROST_STREAM_OFFSET,
    apply_enchantment,
    choose_enchantment,
    enchantment_by_key,
    enchantments_from_templates,
    frost_proc_chance,
    roll_frost_proc,
)
from aetherfall.core.items import equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import apply_status, get_status, has_status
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


def arm_frostbrand(game, key="sword", chance=None):
    """Equip a Frostbrand weapon through the real pickup path."""
    game.items = [gear_item(key, "frostbrand")]
    game._pick_up_items()
    assert game.player.weapon_enchant == "frostbrand"
    if chance is not None:
        game.player.weapon_frost_chance = chance


# -- definition, data, parser -------------------------------------------------


def test_frostbrand_definition_in_defaults_and_data():
    for enchantments in (load_enchantments(),):
        brand = enchantment_by_key(enchantments, "frostbrand")
        assert brand is not None
        assert brand.prefix == "Frostbrand"
        assert brand.kinds == ("melee_weapon",)
        assert brand.frost_chance == pytest.approx(0.25)
        assert brand.weight == 2
        assert brand.score_bonus == 1
        # Same depth gate as lifesteal, its peer weapon trait.
        lifesteal = enchantment_by_key(enchantments, "lifesteal")
        assert brand.min_level == lifesteal.min_level == 4
        assert "freeze" in brand.description


def test_frost_chance_parsed_and_clamped():
    def parsed(value):
        data = {
            "enchantments": {
                "frostbrand": {
                    "applies_to": ["melee_weapon"],
                    "frost_chance": value,
                }
            }
        }
        return enchantment_by_key(
            enchantments_from_templates(data), "frostbrand"
        ).frost_chance

    assert parsed(0.5) == pytest.approx(0.5)
    assert parsed(7) == pytest.approx(1.0)  # clamped to 1
    assert parsed(-1) == pytest.approx(0.0)  # clamped to 0
    # A non-number falls back to the built-in default, never crashes.
    assert parsed("cold") == pytest.approx(0.25)
    assert parsed(True) == pytest.approx(0.25)


# -- roll pool / depth gate -----------------------------------------------------


def test_roll_pool_membership_and_depth_gate():
    enchantments = load_enchantments()
    # Below the gate (levels 1-3) frostbrand never rolls for weapons.
    for level in (1, 2, 3):
        rng = random.Random(level)
        for _ in range(50):
            chosen = choose_enchantment(
                rng, enchantments, kind="melee_weapon", level=level
            )
            assert chosen is None or chosen.key != "frostbrand"
    # At the gate and beyond it is in the weapon pool...
    rng = random.Random(4)
    rolled = {
        choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=4
        ).key
        for _ in range(200)
    }
    assert "frostbrand" in rolled
    # ...but never on armor, at any depth.
    rng = random.Random(9)
    for _ in range(100):
        chosen = choose_enchantment(
            rng, enchantments, kind="armor", level=9
        )
        assert chosen is None or chosen.key != "frostbrand"


def test_apply_enchantment_sets_item_fields_idempotently():
    item = gear_item("sword", "frostbrand")
    assert item.name == "Frostbrand Sword"
    assert item.enchant == "frostbrand"
    assert item.frost_chance == pytest.approx(0.25)
    assert item.enchant_score == 1
    # Re-applying never stacks or double-names (replaced-gear path).
    apply_enchantment(
        item, enchantment_by_key(load_enchantments(), "frostbrand")
    )
    assert item.name == "Frostbrand Sword"
    assert item.frost_chance == pytest.approx(0.25)
    # Non-gear stays untouched.
    potion = gear_item("health_potion")
    apply_enchantment(
        potion, enchantment_by_key(load_enchantments(), "frostbrand")
    )
    assert potion.enchant == "" and potion.frost_chance == 0.0


def test_equip_snapshots_chance_and_replacement_clears_it():
    game = open_game()
    arm_frostbrand(game)
    assert game.player.weapon_frost_chance == pytest.approx(0.25)
    # A strictly better plain-trait weapon replaces it and the
    # freeze chance goes with the old blade (axe +1 scores 4 > 3).
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "plus_one")
    )
    assert equipped
    assert game.player.weapon_enchant == "plus_one"
    assert game.player.weapon_frost_chance == 0.0


# -- pure proc math (seeded) ----------------------------------------------------


def test_frost_proc_chance_math_and_boss_resistance():
    assert frost_proc_chance(0.25, is_boss=False) == pytest.approx(0.25)
    assert frost_proc_chance(0.25, is_boss=True) == pytest.approx(0.125)
    assert frost_proc_chance(1.0, is_boss=True) == pytest.approx(0.5)
    assert frost_proc_chance(0.0, is_boss=True) == 0.0
    # Out-of-range inputs clamp before halving.
    assert frost_proc_chance(2.0, is_boss=False) == pytest.approx(1.0)
    assert frost_proc_chance(-0.5, is_boss=False) == 0.0


def test_roll_frost_proc_seeded_sequence():
    # Python's Random(42) stream against the 25% threshold; the
    # boss roll at double the listed chance must match it exactly,
    # because bosses halve the effective chance.
    expected = [
        False, True, False, True, False,
        False, False, True, False, True,
    ]
    rng = random.Random(42)
    assert [
        roll_frost_proc(rng, 0.25, is_boss=False) for _ in range(10)
    ] == expected
    rng = random.Random(42)
    assert [
        roll_frost_proc(rng, 0.5, is_boss=True) for _ in range(10)
    ] == expected
    # The extremes are exact, not statistical.
    rng = random.Random(1)
    assert all(roll_frost_proc(rng, 1.0, is_boss=False) for _ in range(20))
    rng = random.Random(1)
    assert not any(roll_frost_proc(rng, 0.0, is_boss=False) for _ in range(20))


# -- the proc in game -----------------------------------------------------------


def test_proc_applies_frozen_for_the_data_duration():
    game = open_game()
    arm_frostbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    game._frostbrand_proc(foe)
    frozen = get_status(foe, "frozen")
    assert frozen is not None
    # The existing frozen status, at its data duration/strength.
    template = status_template("frozen")
    assert frozen.turns_remaining == template.turns_remaining == 2
    assert frozen.skips_turn and frozen.breaks_on_damage
    assert any("is frozen" in m for m in game.log)


def test_proc_never_freezes_a_corpse():
    game = open_game()
    arm_frostbrand(game, chance=1.0)
    foe = enemy(hp=0)
    log_before = len(game.log)
    game._frostbrand_proc(foe)
    assert foe.statuses == []
    assert not any("frozen" in m for m in game.log[log_before:])


def test_bump_hit_freezes_surviving_enemy():
    game = open_game()
    arm_frostbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    game.player_move(1, 0)
    assert foe.is_alive
    assert has_status(foe, "frozen")
    assert any("is frozen" in m for m in game.log)


def test_reach_strike_freezes_too():
    game = open_game()
    arm_frostbrand(game, key="spear", chance=1.0)
    foe = enemy(position=(7, 5))
    game.enemies = [foe]
    game.player_move(1, 0)  # bump toward the foe two tiles away
    assert any("Reach strike!" in m for m in game.log)
    assert game.player.position == (5, 5)  # struck in place
    assert has_status(foe, "frozen")


def test_no_proc_without_the_brand():
    game = open_game()
    game.items = [gear_item("sword")]  # plain sword
    game._pick_up_items()
    assert game.player.weapon_frost_chance == 0.0
    foe = enemy()
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not has_status(foe, "frozen")


def test_boss_resistance_halves_the_roll_in_game():
    # Find tiles where the proc stream (the documented formula)
    # lands between the halved and full thresholds, and one where
    # it lands under both: the boss and the plain foe must differ
    # exactly where the halving says they do.
    game = open_game()
    arm_frostbrand(game, chance=0.5)
    seed = game._level_seed() + FROST_STREAM_OFFSET + game.turn_count * 131

    def roll_at(x, y):
        return random.Random(seed + x * 17 + y).random()

    between = next(
        (x, 5) for x in range(3, 18) if 0.25 <= roll_at(x, 5) < 0.5
    )
    under = next((x, 5) for x in range(3, 18) if roll_at(x, 5) < 0.25)

    plain = enemy(position=between)
    game._frostbrand_proc(plain)
    assert has_status(plain, "frozen")  # 0.5 threshold: roll < 0.5

    boss = enemy(position=between, is_boss=True, name="Boss")
    game._frostbrand_proc(boss)
    assert not has_status(boss, "frozen")  # halved to 0.25: roll >= 0.25

    boss = enemy(position=under, is_boss=True, name="Boss")
    game._frostbrand_proc(boss)
    assert has_status(boss, "frozen")  # under even the halved threshold


# -- anti-lock ------------------------------------------------------------------


def test_thawed_target_is_immune_during_stun_immunity():
    game = open_game()
    arm_frostbrand(game, chance=1.0)
    foe = enemy()
    foe.stun_immunity = 1  # just thawed: the status system's grant
    game._frostbrand_proc(foe)
    assert not has_status(foe, "frozen")
    assert any("shakes off the frozen" in m for m in game.log)


def test_hit_on_frozen_enemy_shatters_instead_of_refreezing():
    game = open_game()
    arm_frostbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    apply_status(foe, status_template("frozen"))
    assert has_status(foe, "frozen")
    game.player_move(1, 0)  # the hit lands on the ice
    # Damage shatters frozen (breaks_on_damage), and the thaw
    # immunity refuses the same hit's re-freeze: no stun-lock.
    assert foe.is_alive
    assert not has_status(foe, "frozen")
    assert any("shatters" in m for m in game.log)


def test_freeze_expires_and_target_acts_before_any_refreeze():
    # The full status cycle Frostbrand rides on: frozen spends its
    # turns, recovery grants immunity, and only after the freed
    # fighter's next action can a new freeze land.
    from aetherfall.core.status import consume_stun, tick_statuses

    foe = enemy()
    apply_status(foe, status_template("frozen"))
    assert consume_stun(foe)  # first frozen turn spent
    assert has_status(foe, "frozen")
    assert consume_stun(foe)  # second frozen turn spent: thawed
    assert not has_status(foe, "frozen")
    assert foe.stun_immunity == 1
    # A proc during the immunity window is refused...
    game = open_game()
    arm_frostbrand(game, chance=1.0)
    game._frostbrand_proc(foe)
    assert not has_status(foe, "frozen")
    # ...the fighter ticks (its free action) and immunity lapses...
    tick_statuses(foe)
    assert foe.stun_immunity == 0
    # ...and only then can the brand freeze it again.
    game._frostbrand_proc(foe)
    assert has_status(foe, "frozen")


# -- Forge Shrine -----------------------------------------------------------------


def test_forge_shrine_imbues_frostbrand():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword")
    )
    assert equipped
    altar = Shrine(
        key="forge_shrine", name="Forge Shrine", position=(6, 5),
        color=(255, 150, 70), glyph="†", effect="forge",
        offered_enchant="frostbrand",
    )
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)  # step onto the shrine: the choice opens
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "frostbrand"
    assert game.player.weapon_frost_chance == pytest.approx(0.25)
    assert game.player.weapon_name == "Frostbrand Sword"
    assert altar.spent


# -- saves ------------------------------------------------------------------------


def test_save_round_trip_keeps_frost_fields():
    game = open_game(level=6)
    game.items = [
        gear_item("sword", "frostbrand"),
        gear_item("axe", "frostbrand", position=(8, 5)),
    ]
    game._pick_up_items()
    assert game.player.weapon_frost_chance == pytest.approx(0.25)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player == game.player
    assert loaded.player.weapon_frost_chance == pytest.approx(0.25)
    floor_axe = [i for i in loaded.items if i.key == "axe"]
    assert floor_axe[0].frost_chance == pytest.approx(0.25)
    assert floor_axe[0].name == "Frostbrand Axe"


def test_old_save_without_frost_fields_loads_at_zero():
    game = open_game(level=6)
    game.items = [gear_item("sword", "frostbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    # Strip the additive fields the way a pre-Frostbrand save looks.
    def strip(node):
        if isinstance(node, dict):
            node.pop("weapon_frost_chance", None)
            node.pop("frost_chance", None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)

    strip(data)
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_frost_chance == 0.0


def test_save_rejects_out_of_range_frost_chance():
    game = open_game(level=6)
    game.items = [gear_item("sword", "frostbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_frost_chance"] = 1.5
    with pytest.raises(SaveError):
        Game.from_save_data(data)
