"""Dawnbrand: the on-kill heal-proc weapon enchantment.

Covers the data definition and parser, the roll pool and depth
gate it shares with the Forge Shrine and the Tinker's reroll
pool, the pure proc math, the in-game heal through the bump and
spear reach funnels' kill site (the hook lifesteal hangs on),
the heal's cap behavior (capped at max HP, silent at full HP),
the non-melee kill boundary (bow, whirlwind, poison ticks, and
thorns reflect never proc it — the boundary lifesteal keeps),
the Tinker write-back clearing the dawn fields on strip/reroll,
and save round-trips.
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
    DAWN_STREAM_OFFSET,
    DEFAULT_ENCHANTMENTS,
    apply_enchantment,
    choose_enchantment,
    enchantment_by_key,
    enchantments_from_templates,
    roll_dawn_proc,
)
from aetherfall.core.items import equip_armor, equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import apply_status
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
        "name": "Goblin", "hp": hp, "max_hp": hp, "attack": 6,
        "defense": 1, "speed": 10, "position": position,
        "key": "goblin_skirmisher",
    }
    fields.update(overrides)
    return Fighter(**fields)


def arm_dawnbrand(game, key="sword", chance=None):
    """Equip a Dawnbrand weapon through the real pickup path."""
    game.items = [gear_item(key, "dawnbrand")]
    game._pick_up_items()
    assert game.player.weapon_enchant == "dawnbrand"
    if chance is not None:
        game.player.weapon_dawn_chance = chance


def hurt(game, amount=10):
    game.player.hp = game.player.max_hp - amount


# -- definition, data, parser -------------------------------------------------


def test_dawnbrand_definition_in_defaults_and_data():
    for enchantments in (load_enchantments(), DEFAULT_ENCHANTMENTS):
        brand = enchantment_by_key(enchantments, "dawnbrand")
        assert brand is not None
        assert brand.prefix == "Dawnbrand"
        assert brand.kinds == ("melee_weapon",)
        assert brand.dawn_chance == pytest.approx(0.35)
        assert brand.dawn_heal == 2
        assert brand.weight == 2
        assert brand.score_bonus == 1
        # Same depth gate as its peer weapon traits.
        lifesteal = enchantment_by_key(enchantments, "lifesteal")
        frostbrand = enchantment_by_key(enchantments, "frostbrand")
        voidbrand = enchantment_by_key(enchantments, "voidbrand")
        assert brand.min_level == lifesteal.min_level == 4
        assert brand.min_level == frostbrand.min_level
        assert brand.min_level == voidbrand.min_level
        assert "kill" in brand.description
        assert "35%" in brand.description
        assert "2 HP" in brand.description


def test_dawn_fields_parsed_and_clamped():
    def parsed(chance, heal):
        data = {
            "enchantments": {
                "dawnbrand": {
                    "applies_to": ["melee_weapon"],
                    "dawn_chance": chance,
                    "dawn_heal": heal,
                }
            }
        }
        return enchantment_by_key(
            enchantments_from_templates(data), "dawnbrand"
        )

    brand = parsed(0.5, 3)
    assert brand.dawn_chance == pytest.approx(0.5)
    assert brand.dawn_heal == 3
    assert parsed(7, 99).dawn_chance == pytest.approx(1.0)  # clamped to 1
    assert parsed(7, 99).dawn_heal == 4  # clamped to the nudge cap
    assert parsed(-1, -2).dawn_chance == pytest.approx(0.0)  # clamped to 0
    assert parsed(-1, -2).dawn_heal == 0


# -- pools: drops, Forge Shrine, Tinker reroll ---------------------------------


def test_roll_pool_membership_and_depth_gate():
    enchantments = load_enchantments()
    # Below the gate (levels 1-3) dawnbrand never rolls for weapons.
    for level in (1, 2, 3):
        rng = random.Random(level)
        for _ in range(50):
            chosen = choose_enchantment(
                rng, enchantments, kind="melee_weapon", level=level
            )
            assert chosen is None or chosen.key != "dawnbrand"
    # At the gate and beyond it is in the weapon pool...
    rng = random.Random(4)
    rolled = {
        choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=4
        ).key
        for _ in range(200)
    }
    assert "dawnbrand" in rolled
    # ...but never on armor, at any depth.
    rng = random.Random(9)
    for _ in range(100):
        chosen = choose_enchantment(
            rng, enchantments, kind="armor", level=9
        )
        assert chosen is None or chosen.key != "dawnbrand"


def test_tinker_reroll_pool_includes_dawnbrand():
    # The reroll pool is the forge offer pool minus the carried
    # enchantment, so dawnbrand is rerollable-to like any brand.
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
    assert "dawnbrand" in rolled
    # Below the gate the reroll pool has no dawnbrand either.
    for seed in range(40):
        chosen = choose_reroll_enchantment(
            random.Random(seed),
            enchantments,
            kind="melee_weapon",
            level=3,
            exclude_key="plus_one",
        )
        assert chosen is None or chosen.key != "dawnbrand"


def test_forge_shrine_imbues_dawnbrand():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword")
    )
    assert equipped
    altar = Shrine(
        key="forge_shrine", name="Forge Shrine", position=(6, 5),
        color=(255, 150, 70), glyph="†", effect="forge",
        offered_enchant="dawnbrand",
    )
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)  # step onto the shrine: the choice opens
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "dawnbrand"
    assert game.player.weapon_dawn_chance == pytest.approx(0.35)
    assert game.player.weapon_dawn_heal == 2
    assert game.player.weapon_name == "Dawnbrand Sword"
    assert altar.spent


# -- item / fighter plumbing ----------------------------------------------------


def test_apply_enchantment_sets_item_fields_idempotently():
    item = gear_item("sword", "dawnbrand")
    assert item.name == "Dawnbrand Sword"
    assert item.enchant == "dawnbrand"
    assert item.dawn_chance == pytest.approx(0.35)
    assert item.dawn_heal == 2
    assert item.enchant_score == 1
    # Re-applying never stacks or double-names (replaced-gear path).
    apply_enchantment(
        item, enchantment_by_key(load_enchantments(), "dawnbrand")
    )
    assert item.name == "Dawnbrand Sword"
    assert item.dawn_chance == pytest.approx(0.35)
    assert item.dawn_heal == 2
    # Non-gear stays untouched.
    potion = gear_item("health_potion")
    apply_enchantment(
        potion, enchantment_by_key(load_enchantments(), "dawnbrand")
    )
    assert potion.enchant == "" and potion.dawn_chance == 0.0


def test_equip_snapshots_fields_and_replacement_clears_them():
    game = open_game()
    arm_dawnbrand(game)
    assert game.player.weapon_dawn_chance == pytest.approx(0.35)
    assert game.player.weapon_dawn_heal == 2
    # A strictly better plain-trait weapon replaces it and the
    # dawn fields go with the old blade (axe +1 scores 4 > 3).
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "plus_one")
    )
    assert equipped
    assert game.player.weapon_enchant == "plus_one"
    assert game.player.weapon_dawn_chance == 0.0
    assert game.player.weapon_dawn_heal == 0


# -- pure proc math (seeded) ----------------------------------------------------


def test_roll_dawn_proc_seeded_sequence():
    rng = random.Random(7)
    draws = [rng.random() for _ in range(20)]
    rng = random.Random(7)
    assert [roll_dawn_proc(rng, 0.35) for _ in range(20)] == [
        draw < 0.35 for draw in draws
    ]
    # The chance clamps to 0..1 like the other brand rolls.
    assert roll_dawn_proc(random.Random(1), 2.0) is True
    assert roll_dawn_proc(random.Random(1), -1.0) is False
    assert roll_dawn_proc(random.Random(1), 0.0) is False


def test_proc_roll_is_the_documented_seeded_stream():
    # The roll for a kill is a pure function of the level seed, the
    # turn count, and the slain tile (the documented formula), so
    # reloading before the blow can never re-roll it: tiles whose
    # stream value sits under the 35% threshold heal, others don't.
    game = open_game()
    arm_dawnbrand(game, chance=0.35)
    hurt(game)
    hp_before = game.player.hp
    seed = (
        game._level_seed() + DAWN_STREAM_OFFSET + game.turn_count * 131
    )

    def roll_at(x, y):
        return random.Random(seed + x * 17 + y).random()

    under = next((x, 5) for x in range(3, 18) if roll_at(x, 5) < 0.35)
    over = next((x, 5) for x in range(3, 18) if roll_at(x, 5) >= 0.35)
    for tile, expect_heal in ((under, True), (over, False)):
        foe = enemy(position=tile, hp=0)  # the funnel calls post-kill
        game.enemies = [foe]
        game._dawnbrand_proc(foe)
        healed = game.player.hp - hp_before
        assert healed == (2 if expect_heal else 0)
        hp_before = game.player.hp


# -- the heal through the funnel ---------------------------------------------------


def test_bump_kill_heals_the_flat_amount():
    game = open_game()
    arm_dawnbrand(game, chance=1.0)
    hurt(game)
    hp_before = game.player.hp
    foe = enemy(hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    # The flat data heal (2 HP) — it does not scale with the
    # blow, the foe, or the depth.
    assert game.player.hp == hp_before + 2
    assert any("dawnlight: +2 HP" in m for m in game.log)


def test_heal_caps_at_max_hp():
    game = open_game()
    arm_dawnbrand(game, chance=1.0)
    hurt(game, amount=1)  # only 1 HP missing: the heal caps there
    foe = enemy(hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    assert game.player.hp == game.player.max_hp
    assert any("dawnlight: +1 HP" in m for m in game.log)


def test_kill_at_full_hp_heals_nothing_and_logs_nothing():
    game = open_game()
    arm_dawnbrand(game, chance=1.0)
    assert game.player.hp == game.player.max_hp
    foe = enemy(hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    assert game.player.hp == game.player.max_hp
    # No wasted proc line on a full-HP kill (lifesteal's rule).
    assert not any("dawnlight" in m for m in game.log)


def test_surviving_hit_never_heals():
    # Dawnbrand is the on-kill brand: a hit that leaves the foe
    # standing never rolls, even at a 100% proc chance.
    game = open_game()
    arm_dawnbrand(game, chance=1.0)
    hurt(game)
    hp_before = game.player.hp
    foe = enemy(hp=30)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert foe.is_alive
    # The foe's counterattack may chip the hero, but nothing may
    # have healed him: HP never rises, and a proc would have
    # logged its dawnlight line (the hero is hurt, so it could
    # not have been swallowed by the full-HP silence).
    assert game.player.hp <= hp_before
    assert not any("dawnlight" in m for m in game.log)


def test_reach_strike_kill_heals_too():
    game = open_game()
    arm_dawnbrand(game, key="spear", chance=1.0)
    hurt(game)
    hp_before = game.player.hp
    foe = enemy(position=(7, 5), hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)  # bump toward the foe two tiles away
    assert any("Reach strike!" in m for m in game.log)
    assert game.player.position == (5, 5)  # struck in place
    assert not foe.is_alive
    assert game.player.hp == hp_before + 2


def test_no_proc_without_the_brand():
    game = open_game()
    game.items = [gear_item("sword")]  # plain sword
    game._pick_up_items()
    assert game.player.weapon_dawn_chance == 0.0
    hurt(game)
    hp_before = game.player.hp
    foe = enemy(hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    assert game.player.hp == hp_before


# -- the non-melee kill boundary ---------------------------------------------------


def test_bow_kill_never_procs():
    game = open_game()
    arm_dawnbrand(game, chance=1.0)
    hurt(game)
    hp_before = game.player.hp
    assert game.bow() is not None  # the hero starts with a bow
    game.inventory["arrows"] = game.inventory.get("arrows", 0) + 5
    foe = enemy(position=(8, 5), hp=1, defense=0)
    game.enemies = [foe]
    game.visible.add(foe.position)
    game.shoot()
    assert not foe.is_alive
    assert game.player.hp == hp_before
    assert not any("dawnlight" in m for m in game.log)


def test_whirlwind_kill_never_procs():
    # Whirlwind resolves through its own ability path, not the
    # bump/reach funnel, so its kills never feed the brand —
    # the same boundary the per-hit brands and lifesteal keep.
    game = open_game()
    arm_dawnbrand(game, chance=1.0)
    hurt(game)
    hp_before = game.player.hp
    foe = enemy(hp=1)
    game.enemies = [foe]
    assert game.whirlwind()
    assert not foe.is_alive
    assert game.player.hp == hp_before
    assert not any("dawnlight" in m for m in game.log)


def test_poison_tick_kill_never_procs():
    game = open_game()
    arm_dawnbrand(game, chance=1.0)
    hurt(game)
    hp_before = game.player.hp
    foe = enemy(hp=1)
    game.enemies = [foe]
    apply_status(foe, status_template("poison"))
    game.wait()  # the tick lands at the start of the foe's turn
    assert not foe.is_alive
    assert game.player.hp == hp_before
    assert not any("dawnlight" in m for m in game.log)


def test_thorns_reflect_kill_never_procs():
    game = open_game()
    arm_dawnbrand(game, chance=1.0)
    equipped, _message, _replaced = equip_armor(
        game.player, gear_item("chainmail", "thorns")
    )
    assert equipped
    assert game.player.armor_thorns == 1
    hurt(game)
    hp_before = game.player.hp
    foe = enemy(hp=1)  # its own blow kills it on the reflect
    game.enemies = [foe]
    game.wait()  # the foe strikes the hero and dies to the thorns
    assert not foe.is_alive
    # The hero took the hit and gained nothing back from the brand.
    assert game.player.hp < hp_before
    assert not any("dawnlight" in m for m in game.log)


# -- the Tinker write-back --------------------------------------------------------


def test_tinker_strip_clears_the_dawn_fields():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword", "dawnbrand")
    )
    assert equipped
    assert game.player.weapon_dawn_chance == pytest.approx(0.35)
    game.tinker = Tinker(position=(6, 5))
    game.gold = 200
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_remove()
    assert game.player.weapon_enchant == ""
    assert game.player.weapon_dawn_chance == 0.0
    assert game.player.weapon_dawn_heal == 0
    assert game.player.weapon_name == "Sword"
    assert game.tinker.spent


def test_tinker_reroll_clears_the_dawn_fields():
    game = open_game(level=8)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "dawnbrand")
    )
    assert equipped
    game.tinker = Tinker(position=(6, 5))
    game.gold = 300
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_reroll()
    # The reroll lands on a different enchantment, and the dawn
    # fields follow the new trait — they never linger from the old.
    assert game.player.weapon_enchant != "dawnbrand"
    assert game.player.weapon_enchant != ""
    assert game.player.weapon_dawn_chance == 0.0
    assert game.player.weapon_dawn_heal == 0
    assert game.tinker.spent


# -- saves ------------------------------------------------------------------------


def test_save_round_trip_keeps_dawn_fields():
    game = open_game(level=6)
    game.items = [
        gear_item("sword", "dawnbrand"),
        gear_item("axe", "dawnbrand", position=(8, 5)),
    ]
    game._pick_up_items()
    assert game.player.weapon_dawn_chance == pytest.approx(0.35)
    assert game.player.weapon_dawn_heal == 2
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player == game.player
    floor_axe = [i for i in loaded.items if i.key == "axe"]
    assert floor_axe[0].dawn_chance == pytest.approx(0.35)
    assert floor_axe[0].dawn_heal == 2
    assert floor_axe[0].name == "Dawnbrand Axe"


def test_old_save_without_dawn_fields_loads_at_zero():
    game = open_game(level=6)
    game.items = [gear_item("sword", "dawnbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    # Strip the additive fields the way a pre-Dawnbrand save looks.
    def strip(node):
        if isinstance(node, dict):
            for field in (
                "weapon_dawn_chance", "weapon_dawn_heal",
                "dawn_chance", "dawn_heal",
            ):
                node.pop(field, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)

    strip(data)
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_dawn_chance == 0.0
    assert loaded.player.weapon_dawn_heal == 0


def test_save_rejects_out_of_range_dawn_chance():
    game = open_game(level=6)
    game.items = [gear_item("sword", "dawnbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_dawn_chance"] = 1.5
    with pytest.raises(SaveError):
        Game.from_save_data(data)
