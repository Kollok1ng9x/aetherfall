"""Spears: the reach weapon family (one per tier band).

A spear strikes an enemy exactly two tiles away in a straight
cardinal line when the tile between is passable and empty — the
bump becomes a strike in place, through the ordinary melee
funnel. Reach is the premium: damage sits below the band's
classic weapon, and the equip gear score counts reach as +1 so
a spear and its band's classic are sidegrades.
"""

import copy
import random

from aetherfall.core.combat import Fighter
from aetherfall.core.items import (
    Item,
    equip_weapon,
    item_from_template,
    weapon_gear_score,
)
from aetherfall.core.leveling import (
    SPEAR_TIERS,
    WEAPON_TIERS,
    choose_chest_loot,
    floor_weapon_key,
    spear_substitute,
)
from aetherfall.core.map_gen import FLOOR, WALL, Room
from aetherfall.core.merchant import DEFAULT_STOCK
from aetherfall.main import Game, load_item_templates


def hero(attack=8, defense=2):
    return Fighter(
        name="Hero", hp=40, max_hp=40, attack=attack,
        defense=defense, speed=10,
    )


def weapon_item(key, position=(5, 5)):
    return item_from_template(key, load_item_templates()[key], position)


def make_enemy(position, hp=30, defense=1, **overrides):
    fields = {
        "name": "Goblin", "hp": hp, "max_hp": hp, "attack": 4,
        "defense": defense, "speed": 10, "position": position,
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
    game.companion_enabled = False  # exact damage math: no sprite zaps
    game._update_fov()
    return game


def equip(game, key):
    game.items = [weapon_item(key)]
    game._pick_up_items()
    assert game.player.weapon_key == key


# -- data ---------------------------------------------------------------------


def test_spear_templates_carry_reach_and_band_damage():
    templates = load_item_templates()
    expected = {"short_spear": 1, "spear": 1, "war_spear": 2}
    for key, bonus in expected.items():
        template = templates[key]
        assert template["kind"] == "melee_weapon"
        assert template["attack_bonus"] == bonus
        assert template["reach"] == 2
        item = weapon_item(key)
        assert item.attack_bonus == bonus and item.reach == 2
    # The classics have no reach, and spear damage trails the band:
    for classic, spear in zip(WEAPON_TIERS, SPEAR_TIERS):
        assert "reach" not in templates[classic]
        assert weapon_item(classic).reach == 1
        assert (
            templates[spear]["attack_bonus"]
            <= templates[classic]["attack_bonus"]
        )
    # Bands 2 and 3 pay strictly for reach (band 1 is the floor:
    # a +0 weapon could never be equipped at all).
    assert templates["spear"]["attack_bonus"] < templates["sword"]["attack_bonus"]
    assert (
        templates["war_spear"]["attack_bonus"]
        < templates["axe"]["attack_bonus"]
    )


# -- equip rules ----------------------------------------------------------------


def test_reach_counts_in_the_gear_score():
    assert weapon_gear_score(1, 0, 2) == 2  # Short Spear / Spear
    assert weapon_gear_score(2, 0, 2) == 3  # War Spear
    assert weapon_gear_score(2, 0, 1) == 2  # Sword
    assert weapon_gear_score(1, 0, 1) == 1  # Dagger


def test_spear_and_classic_are_sidegrades_never_silent_swaps():
    fighter = hero()
    equipped, message, _ = equip_weapon(fighter, weapon_item("spear"))
    assert equipped and fighter.weapon_reach == 2
    assert "Reach 2" in message
    # Sword (score 2) ties the Spear (score 2): no swap either way.
    equipped, _, _ = equip_weapon(fighter, weapon_item("sword"))
    assert not equipped and fighter.weapon_key == "spear"
    fighter = hero()
    equip_weapon(fighter, weapon_item("sword"))
    equipped, _, _ = equip_weapon(fighter, weapon_item("spear"))
    assert not equipped and fighter.weapon_key == "sword"
    # A Spear still beats a Dagger outright, and a War Spear
    # (score 3) replaces a Sword but only ties an Axe.
    fighter = hero()
    equip_weapon(fighter, weapon_item("dagger"))
    equipped, _, replaced = equip_weapon(fighter, weapon_item("spear"))
    assert equipped and replaced == "dagger"
    equipped, _, replaced = equip_weapon(fighter, weapon_item("war_spear"))
    assert equipped and replaced == "spear" and fighter.weapon_reach == 2
    equipped, _, _ = equip_weapon(fighter, weapon_item("axe"))
    assert not equipped and fighter.weapon_key == "war_spear"
    # Swapping away from a spear restores ordinary reach.
    equipped, _, _ = equip_weapon(fighter, weapon_item("axe", (0, 0)))
    assert not equipped  # tie again — score 3 vs 3
    fighter = hero()
    equip_weapon(fighter, weapon_item("war_spear"))
    item = weapon_item("axe")
    item.enchant_score = 1  # an enchanted axe wins the tie
    equipped, _, replaced = equip_weapon(fighter, item)
    assert equipped and replaced == "war_spear"
    assert fighter.weapon_reach == 1


# -- loot pools -----------------------------------------------------------------


def test_floor_weapon_key_rolls_the_band_spear_sometimes():
    for level, band in ((1, 0), (2, 0), (4, 1), (5, 1), (6, 2), (9, 2)):
        seen = {floor_weapon_key(level, seed) for seed in range(300)}
        assert seen == {WEAPON_TIERS[band], SPEAR_TIERS[band]}, level
        assert floor_weapon_key(level, 7) == floor_weapon_key(level, 7)


def test_spear_substitute_maps_tiers_and_spares_armor():
    for tier_index in range(3):
        outcomes = {
            spear_substitute(WEAPON_TIERS[tier_index], tier_index, random.Random(s))
            for s in range(200)
        }
        assert outcomes == {WEAPON_TIERS[tier_index], SPEAR_TIERS[tier_index]}
    rng = random.Random(3)
    assert spear_substitute("chainmail", 1, rng) == "chainmail"
    # Armor never consumes the roll: the stream is untouched.
    assert rng.random() == random.Random(3).random()


def test_boss_chests_can_pay_a_spear_at_the_rolled_tier():
    gears = {choose_chest_loot(seed, 5)["gear_key"] for seed in range(200)}
    assert "spear" in gears and "war_spear" in gears
    assert "short_spear" not in gears  # first boss never pays tier 1
    deep = {choose_chest_loot(seed, 15)["gear_key"] for seed in range(200)}
    assert "war_spear" in deep and "spear" not in deep


def test_merchant_sells_no_weapons_spears_included():
    # The merchant pool carries no melee weapons at all, so spears
    # match the classics exactly: drops and chests only.
    stock_keys = {key for key, *_rest in DEFAULT_STOCK}
    assert not stock_keys & (set(WEAPON_TIERS) | set(SPEAR_TIERS))


def test_floor_spawns_spears_in_the_world():
    found = set()
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        found.update(
            i.key for i in game.items if i.kind == "melee_weapon"
        )
    assert "spear" in found and "sword" in found


# -- reach geometry -------------------------------------------------------------


def test_reach_strike_hits_two_tiles_away_without_moving():
    game = open_game()
    equip(game, "spear")
    enemy = make_enemy((7, 5))
    game.enemies = [enemy]
    game.player_move(1, 0)
    # 8 base + 1 spear bonus - 1 defense = 8 damage, in place.
    assert enemy.hp == 30 - 8
    assert game.player.position == (5, 5)
    assert any("Reach strike!" in m for m in game.log)


def test_without_a_spear_the_same_bump_just_steps_closer():
    game = open_game()
    equip(game, "sword")
    enemy = make_enemy((7, 5))
    game.enemies = [enemy]
    game.player_move(1, 0)
    assert enemy.hp == 30
    assert game.player.position == (6, 5)


def test_reach_never_works_diagonally():
    game = open_game()
    equip(game, "spear")
    enemy = make_enemy((7, 7))
    game.enemies = [enemy]
    assert game._reach_target(1, 1) is None
    game.player_move(1, 1)
    assert enemy.hp == 30
    assert game.player.position == (6, 6)


def test_reach_is_blocked_by_a_wall_between():
    game = open_game()
    equip(game, "spear")
    game.grid[5][6] = WALL
    enemy = make_enemy((7, 5))
    game.enemies = [enemy]
    turns = game.turn_count
    game.player_move(1, 0)
    assert enemy.hp == 30
    assert game.player.position == (5, 5)
    assert game.turn_count == turns  # a wall bump spends nothing


def test_reach_is_blocked_by_an_enemy_between_who_takes_the_bump():
    game = open_game()
    equip(game, "spear")
    front = make_enemy((6, 5))
    back = make_enemy((7, 5))
    game.enemies = [front, back]
    game.player_move(1, 0)
    assert front.hp == 30 - 8  # the ordinary adjacent bump
    assert back.hp == 30
    assert not any("Reach strike!" in m for m in game.log)


def test_enemy_three_tiles_away_is_out_of_reach():
    game = open_game()
    equip(game, "spear")
    enemy = make_enemy((8, 5))
    game.enemies = [enemy]
    game.player_move(1, 0)
    assert enemy.hp == 30
    assert game.player.position == (6, 5)  # stepped closer instead


def test_adjacent_bump_with_a_spear_is_an_ordinary_hit():
    game = open_game()
    equip(game, "spear")
    enemy = make_enemy((6, 5))
    game.enemies = [enemy]
    game.player_move(1, 0)
    assert enemy.hp == 30 - 8
    assert game.player.position == (5, 5)
    assert not any("Reach strike!" in m for m in game.log)


def test_enemies_never_gain_reach():
    # Reach reads only the hero's equipped weapon; a fresh enemy
    # fighter carries the default reach of 1 and the strike helper
    # keys off the hero alone.
    enemy = make_enemy((7, 5))
    assert enemy.weapon_reach == 1
    game = open_game()
    game.enemies = [enemy]
    assert game._reach_target(1, 0) is None  # hero is unarmed


# -- the damage funnel ------------------------------------------------------------


def test_barbed_reflects_a_reach_strike_like_any_melee_hit():
    game = open_game()
    equip(game, "spear")
    enemy = make_enemy(
        (7, 5), hp=8, defense=1,
        elite_affix="barbed", affix_thorns_fraction=0.5, affix_thorns_cap=5,
    )
    game.enemies = [enemy]
    game.player_move(1, 0)
    assert not enemy.is_alive  # 9 attack - 1 defense = 8, exactly lethal
    # Reflected: min(5, 8 * 0.5) = 4 raw, blunted by hero defense 2.
    assert game.player.hp == 40 - 2
    assert any("Barbs reflect 2 damage" in m for m in game.log)
    assert any("Reach strike!" in m for m in game.log)


def test_bow_still_answers_barbed_from_range_without_reflection():
    # The funnel distinction reach relies on: damage_value is set
    # for ranged hits, so they reflect nothing (core contract,
    # pinned here at the spear's own affix neighbour).
    from aetherfall.core.combat import resolve_attack

    attacker = hero()
    defender = make_enemy(
        (7, 5), hp=30, defense=1,
        elite_affix="barbed", affix_thorns_fraction=0.5, affix_thorns_cap=5,
    )
    resolve_attack(attacker, defender, damage_value=6, verb="shoots")
    assert attacker.hp == 40


# -- presentation -----------------------------------------------------------------


def test_inspect_and_weapon_text_name_the_reach():
    game = open_game()
    templates = load_item_templates()
    text = game._item_description(templates["spear"], {})
    assert "Reach 2" in text
    assert "two tiles away" in text
    assert "Reach" not in game._item_description(templates["sword"], {})
    equip(game, "war_spear")
    assert "Reach 2" in game.weapon_text()


# -- saves ------------------------------------------------------------------------


def test_spear_survives_save_load_equipped_and_on_the_floor():
    game = open_game()
    equip(game, "spear")
    game.items = [weapon_item("war_spear", (7, 5))]
    data = copy.deepcopy(game.to_save_data())
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_key == "spear"
    assert loaded.player.weapon_reach == 2
    assert loaded.player.effective_attack == game.player.effective_attack
    floor = [i for i in loaded.items if i.key == "war_spear"]
    assert len(floor) == 1 and floor[0].reach == 2
    # A pre-spear save (no reach fields anywhere) loads at reach 1.
    old = copy.deepcopy(data)
    old["player"].pop("weapon_reach")
    for item in old["items"]:
        item.pop("reach", None)
    loaded = Game.from_save_data(old)
    assert loaded.player.weapon_reach == 1
    assert all(i.reach == 1 for i in loaded.items)


def test_spear_item_is_a_plain_item_for_mods_and_saves():
    item = weapon_item("spear")
    assert isinstance(item, Item) and item.kind == "melee_weapon"
