"""Voidbrand: the weaken-proc weapon enchantment.

Covers the data definition and parser, the new ``weakened``
status it rides (attack -2 for 3 turns, added to
data/status_effects.json because no attack-down status existed),
the roll pool and depth gate it shares with the Forge Shrine
and the Tinker's reroll pool, the pure proc math, the in-game
proc through the bump and spear reach funnels, the status
system's own rules it rides (applied via apply_status, wards
refuse it, reapplying refreshes instead of stacking), the
Tinker write-back clearing the void chance on strip/reroll,
the modding validator accepting an attack_delta status, and
save round-trips.
"""

import copy
import json
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.enchantments import (
    DEFAULT_ENCHANTMENTS,
    VOID_STREAM_OFFSET,
    apply_enchantment,
    choose_enchantment,
    enchantment_by_key,
    enchantments_from_templates,
    roll_void_proc,
)
from aetherfall.core.items import equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.modding import validate_data_dir
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import (
    apply_status,
    get_status,
    has_status,
    status_attack_delta,
    tick_statuses,
)
from aetherfall.core.tinker import Tinker, choose_reroll_enchantment
from aetherfall.main import (
    Game,
    load_enchantments,
    load_item_templates,
    load_status_templates,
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


def arm_voidbrand(game, key="sword", chance=None):
    """Equip a Voidbrand weapon through the real pickup path."""
    game.items = [gear_item(key, "voidbrand")]
    game._pick_up_items()
    assert game.player.weapon_enchant == "voidbrand"
    if chance is not None:
        game.player.weapon_void_chance = chance


# -- definition, data, parser -------------------------------------------------


def test_voidbrand_definition_in_defaults_and_data():
    for enchantments in (load_enchantments(), DEFAULT_ENCHANTMENTS):
        brand = enchantment_by_key(enchantments, "voidbrand")
        assert brand is not None
        assert brand.prefix == "Voidbrand"
        assert brand.kinds == ("melee_weapon",)
        assert brand.void_chance == pytest.approx(0.20)
        assert brand.weight == 2
        assert brand.score_bonus == 1
        # Same depth gate as its peer weapon traits.
        lifesteal = enchantment_by_key(enchantments, "lifesteal")
        frostbrand = enchantment_by_key(enchantments, "frostbrand")
        stormbrand = enchantment_by_key(enchantments, "stormbrand")
        venombrand = enchantment_by_key(enchantments, "venombrand")
        assert brand.min_level == lifesteal.min_level == 4
        assert brand.min_level == frostbrand.min_level
        assert brand.min_level == stormbrand.min_level
        assert brand.min_level == venombrand.min_level
        assert "weaken" in brand.description
        assert "20%" in brand.description


def test_weakened_status_definition_in_data_and_fallback():
    # The weaken source is the new ``weakened`` status: no
    # attack-down status existed in the data (fatigue cuts
    # defense, not attack), so the brand's wave added one —
    # attack -2 for 3 turns. The data file and the front end's
    # no-data fallback table carry the same entry.
    assert load_status_templates()["weakened"] == {
        "name": "Weakened",
        "duration": 3,
        "attack_delta": -2,
    }
    template = status_template("weakened")
    assert template is not None
    assert template.attack_delta == -2
    assert template.turns_remaining == 3
    assert template.damage_per_turn == 0
    assert not template.skips_turn


def test_void_chance_parsed_and_clamped():
    def parsed(value):
        data = {
            "enchantments": {
                "voidbrand": {
                    "applies_to": ["melee_weapon"],
                    "void_chance": value,
                }
            }
        }
        return enchantment_by_key(
            enchantments_from_templates(data), "voidbrand"
        ).void_chance

    assert parsed(0.5) == pytest.approx(0.5)
    assert parsed(7) == pytest.approx(1.0)  # clamped to 1
    assert parsed(-1) == pytest.approx(0.0)  # clamped to 0


# -- pools: drops, Forge Shrine, Tinker reroll ---------------------------------


def test_roll_pool_membership_and_depth_gate():
    enchantments = load_enchantments()
    # Below the gate (levels 1-3) voidbrand never rolls for weapons.
    for level in (1, 2, 3):
        rng = random.Random(level)
        for _ in range(50):
            chosen = choose_enchantment(
                rng, enchantments, kind="melee_weapon", level=level
            )
            assert chosen is None or chosen.key != "voidbrand"
    # At the gate and beyond it is in the weapon pool...
    rng = random.Random(4)
    rolled = {
        choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=4
        ).key
        for _ in range(200)
    }
    assert "voidbrand" in rolled
    # ...but never on armor, at any depth.
    rng = random.Random(9)
    for _ in range(100):
        chosen = choose_enchantment(
            rng, enchantments, kind="armor", level=9
        )
        assert chosen is None or chosen.key != "voidbrand"


def test_tinker_reroll_pool_includes_voidbrand():
    # The reroll pool is the forge offer pool minus the carried
    # enchantment, so voidbrand is rerollable-to like any brand.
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
    assert "voidbrand" in rolled
    # Below the gate the reroll pool has no voidbrand either.
    for seed in range(40):
        chosen = choose_reroll_enchantment(
            random.Random(seed),
            enchantments,
            kind="melee_weapon",
            level=3,
            exclude_key="plus_one",
        )
        assert chosen is None or chosen.key != "voidbrand"


def test_forge_shrine_imbues_voidbrand():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword")
    )
    assert equipped
    altar = Shrine(
        key="forge_shrine", name="Forge Shrine", position=(6, 5),
        color=(255, 150, 70), glyph="†", effect="forge",
        offered_enchant="voidbrand",
    )
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)  # step onto the shrine: the choice opens
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "voidbrand"
    assert game.player.weapon_void_chance == pytest.approx(0.20)
    assert game.player.weapon_name == "Voidbrand Sword"
    assert altar.spent


# -- item / fighter plumbing ----------------------------------------------------


def test_apply_enchantment_sets_item_fields_idempotently():
    item = gear_item("sword", "voidbrand")
    assert item.name == "Voidbrand Sword"
    assert item.enchant == "voidbrand"
    assert item.void_chance == pytest.approx(0.20)
    assert item.enchant_score == 1
    # Re-applying never stacks or double-names (replaced-gear path).
    apply_enchantment(
        item, enchantment_by_key(load_enchantments(), "voidbrand")
    )
    assert item.name == "Voidbrand Sword"
    assert item.void_chance == pytest.approx(0.20)
    # Non-gear stays untouched.
    potion = gear_item("health_potion")
    apply_enchantment(
        potion, enchantment_by_key(load_enchantments(), "voidbrand")
    )
    assert potion.enchant == "" and potion.void_chance == 0.0


def test_equip_snapshots_chance_and_replacement_clears_it():
    game = open_game()
    arm_voidbrand(game)
    assert game.player.weapon_void_chance == pytest.approx(0.20)
    # A strictly better plain-trait weapon replaces it and the
    # void chance goes with the old blade (axe +1 scores 4 > 3).
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "plus_one")
    )
    assert equipped
    assert game.player.weapon_enchant == "plus_one"
    assert game.player.weapon_void_chance == 0.0


# -- pure proc math (seeded) ----------------------------------------------------


def test_roll_void_proc_seeded_sequence():
    rng = random.Random(7)
    draws = [rng.random() for _ in range(20)]
    rng = random.Random(7)
    assert [roll_void_proc(rng, 0.20) for _ in range(20)] == [
        draw < 0.20 for draw in draws
    ]
    # The chance clamps to 0..1 like the frost/storm/venom rolls.
    assert roll_void_proc(random.Random(1), 2.0) is True
    assert roll_void_proc(random.Random(1), -1.0) is False
    assert roll_void_proc(random.Random(1), 0.0) is False


def test_proc_roll_is_the_documented_seeded_stream():
    # The roll for a hit is a pure function of the level seed, the
    # turn count, and the struck tile (the documented formula), so
    # reloading before the hit can never re-roll it: tiles whose
    # stream value sits under the 20% threshold weaken, others don't.
    game = open_game()
    arm_voidbrand(game, chance=0.20)
    seed = (
        game._level_seed() + VOID_STREAM_OFFSET + game.turn_count * 131
    )

    def roll_at(x, y):
        return random.Random(seed + x * 17 + y).random()

    under = next((x, 5) for x in range(3, 18) if roll_at(x, 5) < 0.20)
    over = next((x, 5) for x in range(3, 18) if roll_at(x, 5) >= 0.20)
    for tile, expect_weaken in ((under, True), (over, False)):
        foe = enemy(position=tile)
        game.enemies = [foe]
        game._voidbrand_proc(foe)
        assert has_status(foe, "weakened") is expect_weaken


# -- the proc through the status system ------------------------------------------


def test_proc_applies_weakened_at_its_data_strength():
    game = open_game()
    arm_voidbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    attack_before = foe.effective_attack
    game._voidbrand_proc(foe)
    weakened = get_status(foe, "weakened")
    assert weakened is not None
    # The weakened status at its data values: attack -2 for
    # 3 turns, from data/status_effects.json.
    template = status_template("weakened")
    assert weakened.attack_delta == template.attack_delta == -2
    assert weakened.turns_remaining == template.turns_remaining == 3
    # The delta folds into the fighter's effective attack.
    assert status_attack_delta(foe) == -2
    assert foe.effective_attack == attack_before - 2
    assert any("is weakened" in m for m in game.log)
    assert not any("weakeneded" in m for m in game.log)


def test_weakened_lowers_the_foes_own_hit():
    # End to end: a weakened foe's melee hit through
    # resolve_attack lands for 2 less than an unweakened one's.
    from aetherfall.core.combat import resolve_attack

    hero = enemy(name="Hero", position=(5, 5), defense=0)
    foe = enemy()
    resolve_attack(foe, hero)
    damage = hero.max_hp - hero.hp
    apply_status(foe, status_template("weakened"))
    hero.hp = hero.max_hp
    resolve_attack(foe, hero)
    assert hero.max_hp - hero.hp == damage - 2


def test_weakened_hud_chip_names_the_attack_cut():
    # The graphical HUD chip spells the carried delta, never
    # color alone — the thorns chip's "reflects N to melee"
    # precedent, on the attack side.
    from aetherfall.core.hud_polish import status_chips

    foe = enemy()
    apply_status(foe, status_template("weakened"))
    chips = [c for c in status_chips(foe.statuses) if c.key == "weakened"]
    assert len(chips) == 1
    assert chips[0].label == "WEAKENED"
    assert chips[0].detail == "-2 attack"
    assert chips[0].turns == 3


def test_weakened_expires_and_attack_recovers():
    foe = enemy()
    apply_status(foe, status_template("weakened"))
    assert foe.effective_attack == 4  # 6 - 2 while it rides
    for _ in range(3):
        tick_statuses(foe)
    assert not has_status(foe, "weakened")
    assert status_attack_delta(foe) == 0
    assert foe.effective_attack == 6


def test_reapplication_refreshes_instead_of_stacking():
    # The status system's own rule: reapplying weakened refreshes —
    # the longer remaining duration wins and the attack delta is
    # reasserted; durations and deltas never add.
    foe = enemy()
    template = status_template("weakened")
    apply_status(foe, template)
    weakened = get_status(foe, "weakened")
    weakened.turns_remaining = 1  # nearly worn off
    message = apply_status(foe, template)
    assert message is not None and "refreshed" in message
    assert len([s for s in foe.statuses if s.key == "weakened"]) == 1
    assert weakened.turns_remaining == 3  # max(1, 3), not 1 + 3
    assert weakened.attack_delta == -2  # reasserted, not -4
    assert foe.effective_attack == 4


def test_proc_reapplication_through_the_brand_refreshes():
    game = open_game()
    arm_voidbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    game._voidbrand_proc(foe)
    weakened = get_status(foe, "weakened")
    weakened.turns_remaining = 1
    game._voidbrand_proc(foe)
    assert len([s for s in foe.statuses if s.key == "weakened"]) == 1
    assert weakened.turns_remaining == 3
    assert weakened.attack_delta == -2
    assert any("refreshed" in m for m in game.log)


def test_ward_turns_the_weaken_aside():
    game = open_game()
    arm_voidbrand(game, chance=1.0)
    foe = enemy(warded=True)
    game.enemies = [foe]
    game._voidbrand_proc(foe)
    assert not has_status(foe, "weakened")
    assert foe.effective_attack == 6
    assert any("ward turns aside" in m for m in game.log)


def test_proc_never_weakens_a_corpse():
    game = open_game()
    arm_voidbrand(game, chance=1.0)
    foe = enemy(hp=0)
    log_before = len(game.log)
    game._voidbrand_proc(foe)
    assert foe.statuses == []
    assert not any("weakened" in m for m in game.log[log_before:])


def test_bump_hit_weakens_surviving_enemy():
    game = open_game()
    arm_voidbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    game.player_move(1, 0)
    assert foe.is_alive
    assert has_status(foe, "weakened")
    assert foe.effective_attack == 4
    assert any("is weakened" in m for m in game.log)


def test_reach_strike_weakens_too():
    game = open_game()
    arm_voidbrand(game, key="spear", chance=1.0)
    foe = enemy(position=(7, 5))
    game.enemies = [foe]
    game.player_move(1, 0)  # bump toward the foe two tiles away
    assert any("Reach strike!" in m for m in game.log)
    assert game.player.position == (5, 5)  # struck in place
    assert has_status(foe, "weakened")


def test_no_proc_without_the_brand():
    game = open_game()
    game.items = [gear_item("sword")]  # plain sword
    game._pick_up_items()
    assert game.player.weapon_void_chance == 0.0
    foe = enemy()
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not has_status(foe, "weakened")


def test_killing_hit_never_weakens():
    game = open_game()
    arm_voidbrand(game, chance=1.0)
    foe = enemy(hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    assert foe.statuses == []


# -- the Tinker write-back --------------------------------------------------------


def test_tinker_strip_clears_the_void_chance():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword", "voidbrand")
    )
    assert equipped
    assert game.player.weapon_void_chance == pytest.approx(0.20)
    game.tinker = Tinker(position=(6, 5))
    game.gold = 200
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_remove()
    assert game.player.weapon_enchant == ""
    assert game.player.weapon_void_chance == 0.0
    assert game.player.weapon_name == "Sword"
    assert game.tinker.spent


def test_tinker_reroll_clears_the_void_chance():
    game = open_game(level=8)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "voidbrand")
    )
    assert equipped
    game.tinker = Tinker(position=(6, 5))
    game.gold = 300
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_reroll()
    # The reroll lands on a different enchantment, and the void
    # chance follows the new trait — it never lingers from the old.
    assert game.player.weapon_enchant != "voidbrand"
    assert game.player.weapon_enchant != ""
    assert game.player.weapon_void_chance == 0.0
    assert game.tinker.spent


# -- the modding validator ---------------------------------------------------------


def test_modding_validator_accepts_an_attack_delta_status(tmp_path):
    # A mod-added status whose only effect is an attack_delta is
    # a real status to the validator, like a defense_delta one.
    mod = tmp_path / "mod"
    mod.mkdir()
    (mod / "status_effects.json").write_text(
        json.dumps({
            "enfeeble": {
                "name": "Enfeeble", "duration": 2, "attack_delta": -1,
            }
        }),
        encoding="utf-8",
    )
    assert validate_data_dir(mod).ok


# -- saves ------------------------------------------------------------------------


def test_save_round_trip_keeps_void_fields():
    game = open_game(level=6)
    game.items = [
        gear_item("sword", "voidbrand"),
        gear_item("axe", "voidbrand", position=(8, 5)),
    ]
    game._pick_up_items()
    assert game.player.weapon_void_chance == pytest.approx(0.20)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player == game.player
    floor_axe = [i for i in loaded.items if i.key == "axe"]
    assert floor_axe[0].void_chance == pytest.approx(0.20)
    assert floor_axe[0].name == "Voidbrand Axe"


def test_save_round_trip_keeps_an_active_weaken():
    game = open_game(level=6)
    foe = enemy()
    game.enemies = [foe]
    apply_status(foe, status_template("weakened"))
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded_foe = loaded.enemies[0]
    weakened = get_status(loaded_foe, "weakened")
    assert weakened is not None
    assert weakened.attack_delta == -2
    assert weakened.turns_remaining == 3
    assert loaded_foe.effective_attack == foe.effective_attack == 4


def test_old_save_without_void_fields_loads_at_zero():
    game = open_game(level=6)
    game.items = [gear_item("sword", "voidbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    # Strip the additive fields the way a pre-Voidbrand save looks.
    def strip(node):
        if isinstance(node, dict):
            for field in ("weapon_void_chance", "void_chance"):
                node.pop(field, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)

    strip(data)
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_void_chance == 0.0


def test_old_save_status_without_attack_delta_loads_inert():
    game = open_game(level=6)
    foe = enemy()
    game.enemies = [foe]
    apply_status(foe, status_template("weakened"))
    data = copy.deepcopy(game.to_save_data())
    # A save written before statuses carried attack_delta omits it.
    def strip(node):
        if isinstance(node, dict):
            node.pop("attack_delta", None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)

    strip(data)
    loaded = Game.from_save_data(data)
    weakened = get_status(loaded.enemies[0], "weakened")
    assert weakened is not None
    assert weakened.attack_delta == 0
    assert status_attack_delta(loaded.enemies[0]) == 0


def test_save_rejects_out_of_range_void_chance():
    game = open_game(level=6)
    game.items = [gear_item("sword", "voidbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_void_chance"] = 1.5
    with pytest.raises(SaveError):
        Game.from_save_data(data)
