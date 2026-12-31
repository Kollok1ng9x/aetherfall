"""Barbed elite affix: fraction reflection of melee damage taken.

Barbed is the sixth affix (core/elites.py): half the HP damage a
melee hit deals to the elite is reflected back at the attacker,
capped per hit before armor, then blunted by the attacker's
effective defense like any attack. Ranged hits are the safe
answer, a shield pool's absorbed damage reflects nothing, a
dashing attacker cannot be caught, and — following the flat
Thorned precedent — the barbs bite even on the killing blow.
"""

import copy
import math
import os
import random
from dataclasses import replace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.elites import (
    DEFAULT_AFFIXES,
    affixes_from_template,
    apply_elite,
    roll_affix,
)
from aetherfall.core.i18n import STRINGS
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, load_affix_settings, load_elite_settings

AFFIXES = {affix.key: affix for affix in load_affix_settings()}
BARBED = AFFIXES["barbed"]


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((240, 240))
    yield


def make_enemy(**overrides):
    fields = {
        "name": "Goblin Skirmisher", "hp": 10, "max_hp": 10, "attack": 4,
        "defense": 1, "speed": 12, "position": (6, 5),
        "key": "goblin_skirmisher",
    }
    fields.update(overrides)
    return Fighter(**fields)


def affixed(key, **overrides):
    enemy = make_enemy(**overrides)
    apply_elite(enemy, load_elite_settings(), AFFIXES[key])
    return enemy


def hero(**overrides):
    fields = {
        "name": "Hero", "hp": 40, "max_hp": 40, "attack": 12,
        "defense": 0, "speed": 10, "position": (5, 5),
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
    game._update_fov()
    return game


# -- data, roll, apply -------------------------------------------------------


def test_barbed_loads_from_data_with_peer_terms():
    assert BARBED.name == "Barbed"
    assert BARBED.marker == "barbs"
    assert BARBED.thorns_fraction == 0.5
    assert BARBED.thorns_cap == 5
    # Same eligibility terms as its peers: equal weight, same trade.
    for affix in AFFIXES.values():
        assert affix.weight == BARBED.weight == 1.0
        assert affix.hp_multiplier == BARBED.hp_multiplier == 1.6
        assert affix.attack_bonus == BARBED.attack_bonus == 1


def test_barbed_rolls_from_the_pool():
    only_barbed = tuple(
        replace(a, weight=1.0 if a.key == "barbed" else 0.0)
        for a in DEFAULT_AFFIXES
    )
    assert roll_affix(random.Random(0), only_barbed).key == "barbed"
    rng = random.Random(7)
    seen = {roll_affix(rng).key for _ in range(200)}
    assert "barbed" in seen
    assert seen <= set(AFFIXES)


def test_apply_barbed_snapshots_fraction_and_cap():
    enemy = affixed("barbed")
    assert enemy.elite_affix == "barbed"
    assert enemy.affix_marker == "barbs"
    assert enemy.name == "Barbed Elite Goblin Skirmisher"
    assert enemy.affix_thorns_fraction == 0.5
    assert enemy.affix_thorns_cap == 5
    # The conservative affixed stat trade, like every peer.
    assert enemy.max_hp == math.ceil(10 * 1.6)
    assert enemy.attack == 5


def test_template_parses_and_clamps_fraction_and_cap():
    custom = affixes_from_template(
        {"spiky": {"name": "Spiky", "thorns_fraction": 0.25,
                   "thorns_cap": 3}}
    )
    assert custom[0].thorns_fraction == 0.25
    assert custom[0].thorns_cap == 3
    clamped = affixes_from_template(
        {"spiky": {"name": "Spiky", "thorns_fraction": 7,
                   "thorns_cap": 500}}
    )
    assert clamped[0].thorns_fraction == 1.0
    assert clamped[0].thorns_cap == 99


# -- reflection math ---------------------------------------------------------


def test_reflects_half_the_damage_taken():
    elite = affixed("barbed", hp=30, max_hp=30)
    attacker = hero()
    # Attack 12 - defense 1 = 11 dealt; half is 5 (under the cap);
    # the attacker has no armor, so 5 comes back.
    message = resolve_attack(attacker, elite)
    assert elite.hp == 48 - 11
    assert attacker.hp == 35
    assert "Barbs reflect 5 damage back at Hero." in message


def test_reflection_rounds_down():
    elite = affixed("barbed", hp=30, max_hp=30)
    attacker = hero(attack=8)
    resolve_attack(attacker, elite)  # 7 dealt -> int(3.5) = 3 back
    assert attacker.hp == 37


def test_reflection_is_capped_per_hit():
    elite = affixed("barbed", hp=30, max_hp=30)
    attacker = hero(attack=60)
    resolve_attack(attacker, elite)  # 59 dealt -> raw 29 -> cap 5
    assert attacker.hp == 35


def test_reflection_minimum_one_on_a_small_hit():
    elite = affixed("barbed", hp=30, max_hp=30)
    attacker = hero(attack=2)
    resolve_attack(attacker, elite)  # 1 dealt -> max(1, 0) = 1 back
    assert attacker.hp == 39


def test_defense_blunts_the_reflection():
    elite = affixed("barbed", hp=30, max_hp=30)
    attacker = hero(defense=3)
    resolve_attack(attacker, elite)  # raw 5 - defense 3 = 2 back
    assert attacker.hp == 38
    # Armor bonus counts too: it is part of effective defense.
    elite = affixed("barbed", hp=30, max_hp=30)
    armored = hero(armor_bonus=2)
    resolve_attack(armored, elite)  # raw 5 - 2 armor = 3 back
    assert armored.hp == 37


def test_bow_shots_are_the_safe_answer():
    elite = affixed("barbed", hp=30, max_hp=30)
    attacker = hero()
    message = resolve_attack(
        attacker, elite, damage_value=12, verb="shoots"
    )
    assert elite.hp < 48  # the shot itself still lands
    assert attacker.hp == 40
    assert "Barbs" not in message


def test_shield_absorbed_damage_reflects_nothing():
    elite = affixed("barbed", hp=30, max_hp=30)
    elite.shield_hp = 50
    attacker = hero()
    message = resolve_attack(attacker, elite)  # fully absorbed
    assert attacker.hp == 40
    assert "Barbs reflect" not in message
    # Partial absorb: only the HP damage that got through counts.
    elite = affixed("barbed", hp=30, max_hp=30)
    elite.shield_hp = 4
    attacker = hero()
    resolve_attack(attacker, elite)  # 11 hit, 4 absorbed, 7 through
    assert attacker.hp == 37  # int(7 * 0.5) = 3 back


def test_barbs_bite_even_on_the_killing_blow():
    # The flat-Thorned precedent: the affix is visible, the blow
    # was the attacker's choice, so death does not disarm it.
    elite = affixed("barbed", hp=5, max_hp=30)
    attacker = hero()
    message = resolve_attack(attacker, elite)
    assert not elite.is_alive
    assert attacker.hp == 35
    assert "Barbs reflect 5 damage back at Hero." in message


def test_reflection_can_kill_the_attacker():
    elite = affixed("barbed", hp=30, max_hp=30)
    frail = hero(hp=3)
    message = resolve_attack(frail, elite)
    assert not frail.is_alive
    assert "Hero is defeated!" in message


def test_dashing_attacker_cannot_be_caught():
    elite = affixed("barbed", hp=30, max_hp=30)
    attacker = hero()
    message = resolve_attack(attacker, elite, attacker_dashing=True)
    assert elite.hp == 48 - 11  # the hit itself still lands
    assert attacker.hp == 40
    assert "Barbs slash at Hero" in message
    assert "carries them clear" in message


def test_plain_and_flat_thorned_enemies_do_not_fraction_reflect():
    plain = make_enemy(hp=30, max_hp=30)
    apply_elite(plain, load_elite_settings())
    attacker = hero()
    message = resolve_attack(attacker, plain)
    assert attacker.hp == 40
    assert "Barbs" not in message
    # The older flat affix still reflects exactly its flat 1.
    thorned = affixed("thorns", hp=48, max_hp=48)
    attacker = hero()
    resolve_attack(attacker, thorned)
    assert attacker.hp == 39


# -- in game -----------------------------------------------------------------


def test_barbs_bite_in_game_melee_and_whirlwind():
    game = open_game()
    game.enemies = [affixed("barbed", hp=30, max_hp=30)]
    hp_before = game.player.hp
    game.player_move(1, 0)  # bump attack
    assert any("Barbs reflect" in m for m in game.log)
    assert game.player.hp < hp_before

    game = open_game()
    game.companion_enabled = False
    game.enemies = [affixed("barbed", hp=30, max_hp=30)]
    hp_before = game.player.hp
    assert game.whirlwind()
    assert any("Barbs reflect" in m for m in game.log)
    assert game.player.hp < hp_before


def test_barbs_cannot_catch_a_dashing_hero_in_game():
    game = open_game()
    elite = affixed("barbed", hp=1, max_hp=48)
    game.enemies = [elite]
    game._dash_i_frames = True
    hp_before = game.player.hp
    game.player_move(1, 0)  # killing bump, mid-dash
    assert not elite.is_alive
    assert any("carries them clear" in m for m in game.log)
    assert game.player.hp == hp_before
    # Control: the same blow standing still costs the reflection.
    game = open_game()
    game.enemies = [affixed("barbed", hp=1, max_hp=48)]
    hp_before = game.player.hp
    game.player_move(1, 0)
    assert game.player.hp < hp_before


def test_inspect_names_barbed_and_the_ranged_counterplay():
    game = open_game()
    enemy = affixed("barbed", position=(8, 5))
    game.enemies = [enemy]
    game.inspected = enemy
    text = "\n".join(game.inspect_lines())
    assert "Barbed Elite Goblin Skirmisher" in text
    assert "Affix: Barbed (barbs badge on its ring)" in text
    assert "Half the damage it takes from melee hits" in text
    assert "Ranged attacks are safe." in text


def test_affix_name_in_all_three_languages():
    assert STRINGS["en"]["affix.barbed"] == "Barbed"
    assert STRINGS["pt"]["affix.barbed"] == "Farpado"
    assert STRINGS["es"]["affix.barbed"] == "Con púas"


# -- save/load ---------------------------------------------------------------


def test_barbed_state_survives_save_load():
    game = open_game()
    game.enemies = [affixed("barbed", hp=30, max_hp=30)]
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    elite = loaded.enemies[0]
    assert elite.elite_affix == "barbed"
    assert elite.affix_thorns_fraction == 0.5
    assert elite.affix_thorns_cap == 5


def test_save_with_oversized_reflection_is_rejected():
    game = open_game()
    game.enemies = [affixed("barbed", hp=30, max_hp=30)]
    data = copy.deepcopy(game.to_save_data())
    data["enemies"][0]["affix_thorns_cap"] = 500
    with pytest.raises(SaveError, match="affix_thorns_cap"):
        Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["enemies"][0]["affix_thorns_fraction"] = 1.5
    with pytest.raises(SaveError, match="affix_thorns_fraction"):
        Game.from_save_data(data)
