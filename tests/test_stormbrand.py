"""Stormbrand: the lightning-arc proc weapon enchantment.

Covers the data definition and parser, the roll pool and depth
gate it shares with the Forge Shrine and the Tinker's reroll
pool, the pure proc math and arc targeting (nearest, radius
edge, no-target), the in-game proc through the bump and spear
reach funnels, and save round-trips.
"""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.chain_lightning import find_arc_target
from aetherfall.core.combat import Fighter
from aetherfall.core.enchantments import (
    STORM_STREAM_OFFSET,
    apply_enchantment,
    choose_enchantment,
    enchantment_by_key,
    enchantments_from_templates,
    roll_storm_proc,
)
from aetherfall.core.items import equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.tinker import choose_reroll_enchantment
from aetherfall.main import Game, load_enchantments, load_item_templates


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


def arm_stormbrand(game, key="sword", chance=None):
    """Equip a Stormbrand weapon through the real pickup path."""
    game.items = [gear_item(key, "stormbrand")]
    game._pick_up_items()
    assert game.player.weapon_enchant == "stormbrand"
    if chance is not None:
        game.player.weapon_storm_chance = chance


# -- definition, data, parser -------------------------------------------------


def test_stormbrand_definition_in_defaults_and_data():
    for enchantments in (load_enchantments(),):
        brand = enchantment_by_key(enchantments, "stormbrand")
        assert brand is not None
        assert brand.prefix == "Stormbrand"
        assert brand.kinds == ("melee_weapon",)
        assert brand.storm_chance == pytest.approx(0.20)
        assert brand.storm_damage == 4  # flat; never scales
        assert brand.storm_range == 3
        assert brand.weight == 2
        assert brand.score_bonus == 1
        # Same depth gate as its peer weapon traits.
        lifesteal = enchantment_by_key(enchantments, "lifesteal")
        frostbrand = enchantment_by_key(enchantments, "frostbrand")
        assert brand.min_level == lifesteal.min_level == 4
        assert brand.min_level == frostbrand.min_level
        assert "arc" in brand.description
        assert "4" in brand.description


def test_storm_fields_parsed_and_clamped():
    def parsed(**fields):
        data = {
            "enchantments": {
                "stormbrand": {"applies_to": ["melee_weapon"], **fields}
            }
        }
        return enchantment_by_key(
            enchantments_from_templates(data), "stormbrand"
        )

    brand = parsed(storm_chance=0.5, storm_damage=7, storm_range=5)
    assert brand.storm_chance == pytest.approx(0.5)
    assert brand.storm_damage == 7
    assert brand.storm_range == 5
    # Out-of-range numbers clamp to the trait's small bounds.
    brand = parsed(storm_chance=7, storm_damage=99, storm_range=99)
    assert brand.storm_chance == pytest.approx(1.0)
    assert brand.storm_damage == 10
    assert brand.storm_range == 6
    brand = parsed(storm_chance=-1, storm_damage=-3, storm_range=-2)
    assert brand.storm_chance == 0.0
    assert brand.storm_damage == 0
    assert brand.storm_range == 0
    # Non-numbers fall back to the built-in defaults, never crash.
    brand = parsed(storm_chance="zap", storm_damage=None, storm_range=True)
    assert brand.storm_chance == pytest.approx(0.20)
    assert brand.storm_damage == 4
    assert brand.storm_range == 3


# -- roll pool / depth gate -----------------------------------------------------


def test_roll_pool_membership_and_depth_gate():
    enchantments = load_enchantments()
    # Below the gate (levels 1-3) stormbrand never rolls for weapons.
    for level in (1, 2, 3):
        rng = random.Random(level)
        for _ in range(50):
            chosen = choose_enchantment(
                rng, enchantments, kind="melee_weapon", level=level
            )
            assert chosen is None or chosen.key != "stormbrand"
    # At the gate and beyond it is in the weapon pool...
    rng = random.Random(4)
    rolled = {
        choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=4
        ).key
        for _ in range(200)
    }
    assert "stormbrand" in rolled
    # ...but never on armor, at any depth.
    rng = random.Random(9)
    for _ in range(100):
        chosen = choose_enchantment(
            rng, enchantments, kind="armor", level=9
        )
        assert chosen is None or chosen.key != "stormbrand"


def test_tinker_reroll_pool_includes_stormbrand():
    # The reroll pool is the forge offer pool minus the carried
    # enchantment, so stormbrand is rerollable-to like any brand.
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
    assert "stormbrand" in rolled
    # Below the gate the reroll pool has no stormbrand either.
    for seed in range(40):
        chosen = choose_reroll_enchantment(
            random.Random(seed),
            enchantments,
            kind="melee_weapon",
            level=3,
            exclude_key="plus_one",
        )
        assert chosen is None or chosen.key != "stormbrand"


def test_apply_enchantment_sets_item_fields_idempotently():
    item = gear_item("sword", "stormbrand")
    assert item.name == "Stormbrand Sword"
    assert item.enchant == "stormbrand"
    assert item.storm_chance == pytest.approx(0.20)
    assert item.storm_damage == 4
    assert item.storm_range == 3
    assert item.enchant_score == 1
    # Re-applying never stacks or double-names (replaced-gear path).
    apply_enchantment(
        item, enchantment_by_key(load_enchantments(), "stormbrand")
    )
    assert item.name == "Stormbrand Sword"
    assert item.storm_chance == pytest.approx(0.20)
    # Non-gear stays untouched.
    potion = gear_item("health_potion")
    apply_enchantment(
        potion, enchantment_by_key(load_enchantments(), "stormbrand")
    )
    assert potion.enchant == "" and potion.storm_chance == 0.0


def test_equip_snapshots_fields_and_replacement_clears_them():
    game = open_game()
    arm_stormbrand(game)
    assert game.player.weapon_storm_chance == pytest.approx(0.20)
    assert game.player.weapon_storm_damage == 4
    assert game.player.weapon_storm_range == 3
    # A strictly better plain-trait weapon replaces it and the
    # storm fields go with the old blade (axe +1 scores 4 > 3).
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "plus_one")
    )
    assert equipped
    assert game.player.weapon_enchant == "plus_one"
    assert game.player.weapon_storm_chance == 0.0
    assert game.player.weapon_storm_damage == 0
    assert game.player.weapon_storm_range == 0


# -- pure proc math (seeded) ----------------------------------------------------


def test_roll_storm_proc_seeded_sequence():
    # Python's Random(42) stream against the 20% threshold.
    expected = [
        False, True, False, False, False,
        False, False, True, False, True,
    ]
    rng = random.Random(42)
    assert [roll_storm_proc(rng, 0.20) for _ in range(10)] == expected
    # The extremes are exact, not statistical, and inputs clamp.
    rng = random.Random(1)
    assert all(roll_storm_proc(rng, 1.0) for _ in range(20))
    rng = random.Random(1)
    assert all(roll_storm_proc(rng, 2.0) for _ in range(20))
    rng = random.Random(1)
    assert not any(roll_storm_proc(rng, 0.0) for _ in range(20))
    rng = random.Random(1)
    assert not any(roll_storm_proc(rng, -0.5) for _ in range(20))


# -- arc targeting (pure) -------------------------------------------------------


def test_arc_target_is_the_nearest_other_enemy():
    struck = enemy(position=(6, 5))
    near = enemy(position=(7, 5), name="Near")
    far = enemy(position=(9, 5), name="Far")
    target = find_arc_target([struck, far, near], struck, radius=3)
    assert target is near


def test_arc_target_radius_edge():
    struck = enemy(position=(6, 5))
    at_edge = enemy(position=(9, 5), name="Edge")  # distance 3
    beyond = enemy(position=(10, 5), name="Beyond")  # distance 4
    assert find_arc_target([struck, at_edge], struck, radius=3) is at_edge
    assert find_arc_target([struck, beyond], struck, radius=3) is None


def test_arc_target_excludes_the_struck_and_the_dead():
    struck = enemy(position=(6, 5))
    corpse = enemy(position=(7, 5), hp=0, name="Corpse")
    # The struck enemy itself is never its own arc target, and a
    # corpse in radius is skipped: no target at all here.
    assert find_arc_target([struck, corpse], struck, radius=3) is None
    assert find_arc_target([struck], struck, radius=3) is None
    assert find_arc_target([], struck, radius=3) is None


# -- the proc in game -----------------------------------------------------------


def test_bump_hit_arcs_to_nearby_foe_for_flat_damage():
    game = open_game()
    arm_stormbrand(game, chance=1.0)
    struck = enemy()
    # High defense proves the arc is flat secondary damage:
    # defense does not reduce it (the arc/shield path).
    bystander = enemy(position=(8, 5), name="Imp", defense=9)
    game.enemies = [struck, bystander]
    game.player_move(1, 0)
    assert struck.is_alive  # the melee hit alone never deals 4 extra
    assert bystander.hp == bystander.max_hp - 4
    assert any(
        "Lightning arcs from the Goblin to Imp for 4 damage." in m
        for m in game.log
    )


def test_proc_with_no_second_foe_arcs_nothing_and_logs_nothing():
    game = open_game()
    arm_stormbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    hp_before = foe.hp
    game.player_move(1, 0)
    assert foe.hp < hp_before  # the melee hit itself landed
    assert not any("Lightning arcs" in m for m in game.log)


def test_proc_beyond_radius_arcs_nothing():
    game = open_game()
    arm_stormbrand(game, chance=1.0)
    struck = enemy()
    distant = enemy(position=(10, 5), name="Imp")  # 4 from the struck foe
    game.enemies = [struck, distant]
    game.player_move(1, 0)
    assert distant.hp == distant.max_hp
    assert not any("Lightning arcs" in m for m in game.log)


def test_proc_at_radius_edge_arcs():
    game = open_game()
    arm_stormbrand(game, chance=1.0)
    struck = enemy()
    edge = enemy(position=(9, 5), name="Imp")  # exactly 3 from struck
    game.enemies = [struck, edge]
    game.player_move(1, 0)
    assert edge.hp == edge.max_hp - 4


def test_killing_hit_still_procs():
    game = open_game()
    arm_stormbrand(game, chance=1.0)
    struck = enemy(hp=1)  # the melee hit kills it outright
    bystander = enemy(position=(7, 5), name="Imp")
    game.enemies = [struck, bystander]
    game.player_move(1, 0)
    assert not struck.is_alive
    assert bystander.hp == bystander.max_hp - 4
    assert any("Lightning arcs" in m for m in game.log)


def test_arc_can_kill_and_the_kill_is_counted():
    game = open_game()
    arm_stormbrand(game, chance=1.0)
    struck = enemy()
    frail = enemy(position=(7, 5), hp=4, name="Imp")
    game.enemies = [struck, frail]
    kills_before = game.run_stats.kills
    game.player_move(1, 0)
    assert not frail.is_alive
    assert any("Imp is defeated!" in m for m in game.log)
    assert game.run_stats.kills == kills_before + 1


def test_reach_strike_procs_too():
    game = open_game()
    arm_stormbrand(game, key="spear", chance=1.0)
    struck = enemy(position=(7, 5))
    bystander = enemy(position=(9, 5), name="Imp")
    game.enemies = [struck, bystander]
    game.player_move(1, 0)  # bump toward the foe two tiles away
    assert any("Reach strike!" in m for m in game.log)
    assert game.player.position == (5, 5)  # struck in place
    assert bystander.hp == bystander.max_hp - 4


def test_no_proc_without_the_brand():
    game = open_game()
    game.items = [gear_item("sword")]  # plain sword
    game._pick_up_items()
    assert game.player.weapon_storm_chance == 0.0
    struck = enemy()
    bystander = enemy(position=(7, 5), name="Imp")
    game.enemies = [struck, bystander]
    game.player_move(1, 0)
    assert bystander.hp == bystander.max_hp
    assert not any("Lightning arcs" in m for m in game.log)


def test_shield_absorbs_the_arc_first():
    game = open_game()
    arm_stormbrand(game, chance=1.0)
    struck = enemy()
    warded = enemy(position=(7, 5), name="Imp", shield_hp=3, shield_max=3)
    game.enemies = [struck, warded]
    game.player_move(1, 0)
    assert warded.shield_hp == 0
    assert warded.hp == warded.max_hp - 1  # 4 - 3 absorbed gets through
    assert any("shield absorbs 3 and shatters" in m for m in game.log)


def test_proc_roll_is_the_documented_seeded_stream():
    # The roll for a hit is a pure function of the level seed, the
    # turn count, and the struck tile (the documented formula), so
    # reloading before the hit can never re-roll it: tiles whose
    # stream value sits under the 20% threshold arc, others don't.
    game = open_game()
    arm_stormbrand(game, chance=0.20)
    seed = (
        game._level_seed() + STORM_STREAM_OFFSET + game.turn_count * 131
    )

    def roll_at(x, y):
        return random.Random(seed + x * 17 + y).random()

    under = next((x, 5) for x in range(3, 18) if roll_at(x, 5) < 0.20)
    over = next((x, 5) for x in range(3, 18) if roll_at(x, 5) >= 0.20)
    for tile, expect_arc in ((under, True), (over, False)):
        struck = enemy(position=tile)
        bystander = enemy(
            position=(tile[0] + 1, 5), name=f"Imp{tile[0]}"
        )
        game.enemies = [struck, bystander]
        game._stormbrand_proc(struck)
        if expect_arc:
            assert bystander.hp == bystander.max_hp - 4
        else:
            assert bystander.hp == bystander.max_hp


# -- Forge Shrine -----------------------------------------------------------------


def test_forge_shrine_imbues_stormbrand():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword")
    )
    assert equipped
    altar = Shrine(
        key="forge_shrine", name="Forge Shrine", position=(6, 5),
        color=(255, 150, 70), glyph="†", effect="forge",
        offered_enchant="stormbrand",
    )
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)  # step onto the shrine: the choice opens
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "stormbrand"
    assert game.player.weapon_storm_chance == pytest.approx(0.20)
    assert game.player.weapon_storm_damage == 4
    assert game.player.weapon_storm_range == 3
    assert game.player.weapon_name == "Stormbrand Sword"
    assert altar.spent


# -- saves ------------------------------------------------------------------------


def test_save_round_trip_keeps_storm_fields():
    game = open_game(level=6)
    game.items = [
        gear_item("sword", "stormbrand"),
        gear_item("axe", "stormbrand", position=(8, 5)),
    ]
    game._pick_up_items()
    assert game.player.weapon_storm_chance == pytest.approx(0.20)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player == game.player
    assert loaded.player.weapon_storm_damage == 4
    assert loaded.player.weapon_storm_range == 3
    floor_axe = [i for i in loaded.items if i.key == "axe"]
    assert floor_axe[0].storm_chance == pytest.approx(0.20)
    assert floor_axe[0].storm_damage == 4
    assert floor_axe[0].storm_range == 3
    assert floor_axe[0].name == "Stormbrand Axe"


def test_old_save_without_storm_fields_loads_at_zero():
    game = open_game(level=6)
    game.items = [gear_item("sword", "stormbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    # Strip the additive fields the way a pre-Stormbrand save looks.
    def strip(node):
        if isinstance(node, dict):
            for field in (
                "weapon_storm_chance",
                "weapon_storm_damage",
                "weapon_storm_range",
                "storm_chance",
                "storm_damage",
                "storm_range",
            ):
                node.pop(field, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)

    strip(data)
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_storm_chance == 0.0
    assert loaded.player.weapon_storm_damage == 0
    assert loaded.player.weapon_storm_range == 0


def test_save_rejects_out_of_range_storm_chance():
    game = open_game(level=6)
    game.items = [gear_item("sword", "stormbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_storm_chance"] = 1.5
    with pytest.raises(SaveError):
        Game.from_save_data(data)
