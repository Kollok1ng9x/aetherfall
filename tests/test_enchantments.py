"""Enchanted gear: data definitions, equip scores, drops, traits, saves."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.elites import apply_elite
from aetherfall.core.enchantments import (
    DEFAULT_ENCHANTMENTS,
    apply_enchantment,
    choose_enchantment,
    drop_settings_from_template,
    enchantment_by_key,
    enchantments_from_templates,
    gear_base_key,
)
from aetherfall.core.items import equip_armor, equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import PALETTE_COLORBLIND
from aetherfall.core.savegame import SaveError
from aetherfall.main import (
    Game,
    load_elite_settings,
    load_enchant_drop_settings,
    load_enchantments,
    load_item_templates,
)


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
    game._update_fov()
    return game


def enemy(position=(6, 5), hp=5, **overrides):
    fields = {
        "name": "Goblin Skirmisher", "hp": hp, "max_hp": max(hp, 10),
        "attack": 6, "defense": 0, "speed": 10, "position": position,
        "key": "goblin_skirmisher",
    }
    fields.update(overrides)
    return Fighter(**fields)


# -- data definitions --------------------------------------------------------


def test_enchantments_load_from_data_file():
    enchantments = load_enchantments()
    assert [e.key for e in enchantments] == [
        "lifesteal", "plus_one", "thorns",
    ] or {e.key for e in enchantments} == {
        "plus_one", "lifesteal", "thorns", "frostbrand", "stormbrand",
        "venombrand", "voidbrand", "dawnbrand", "riftbrand", "reaperbrand",
    }
    by_key = {e.key: e for e in enchantments}
    assert by_key["plus_one"].bonus == 1
    assert by_key["plus_one"].suffix == "+1"
    assert by_key["lifesteal"].lifesteal == 1
    assert by_key["lifesteal"].kinds == ("melee_weapon",)
    assert by_key["thorns"].thorns == 1
    assert by_key["thorns"].kinds == ("armor",)
    settings = load_enchant_drop_settings()
    assert settings.elite_chance == pytest.approx(0.25)
    assert settings.elite_min_level == 3
    assert settings.vault_chance == pytest.approx(0.3)
    assert settings.vault_min_level == 5


def test_invalid_enchantment_data_falls_back_safely():
    assert enchantments_from_templates(None) == DEFAULT_ENCHANTMENTS
    assert enchantments_from_templates({}) == DEFAULT_ENCHANTMENTS
    assert enchantments_from_templates({"enchantments": []}) == (
        DEFAULT_ENCHANTMENTS
    )
    parsed = enchantments_from_templates(
        {"enchantments": {"plus_one": {"bonus": 99, "weight": 0}}}
    )
    assert parsed[0].bonus == 2  # clamped: a nudge, not a power curve
    assert parsed[0].weight == 1
    assert parsed[0].suffix == "+1"  # field-level fallback
    settings = drop_settings_from_template(
        {"drops": {"elite_chance": 7, "vault_min_level": "deep"}}
    )
    assert settings.elite_chance == 1.0
    assert settings.vault_min_level == 5


def test_apply_enchantment_names_and_bonuses():
    sword = gear_item("sword", "plus_one")
    assert sword.name == "Sword +1"
    assert sword.attack_bonus == 3
    assert sword.enchant == "plus_one"
    vampiric = gear_item("sword", "lifesteal")
    assert vampiric.name == "Vampiric Sword"
    assert vampiric.attack_bonus == 2
    assert vampiric.lifesteal == 1
    assert vampiric.enchant_score == 1
    thorned = gear_item("chainmail", "thorns")
    assert thorned.name == "Thorned Chainmail"
    assert thorned.defense_bonus == 2
    assert thorned.thorns == 1
    # Idempotent: re-applying never stacks name or bonus.
    apply_enchantment(
        sword, enchantment_by_key(load_enchantments(), "plus_one")
    )
    assert sword.name == "Sword +1" and sword.attack_bonus == 3
    # Non-gear is untouched.
    potion = item_from_template(
        "health_potion", load_item_templates()["health_potion"], (0, 0)
    )
    apply_enchantment(
        potion, enchantment_by_key(load_enchantments(), "plus_one")
    )
    assert potion.enchant == "" and potion.name == "Health Potion"


def test_choose_enchantment_respects_kind_and_level():
    rng = random.Random(7)
    enchantments = load_enchantments()
    # Level 3 weapons: only plus_one is legal (lifesteal needs 4).
    for _ in range(20):
        chosen = choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=3
        )
        assert chosen.key == "plus_one"
    # Armor never rolls lifesteal; weapons never roll thorns.
    for _ in range(50):
        assert choose_enchantment(
            rng, enchantments, kind="armor", level=9
        ).key in ("plus_one", "thorns")
        assert choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=9
        ).key in (
            "plus_one", "lifesteal", "frostbrand", "stormbrand",
            "venombrand", "voidbrand", "dawnbrand", "riftbrand",
            "reaperbrand",
        )
    assert choose_enchantment(rng, enchantments, kind="armor", level=1) is None
    assert gear_base_key("armor", 2) == "leather_armor"
    assert gear_base_key("armor", 5) == "chainmail"
    assert gear_base_key("armor", 6) == "plate_armor"
    assert gear_base_key("melee_weapon", 2) == "dagger"
    assert gear_base_key("melee_weapon", 5) == "sword"
    assert gear_base_key("melee_weapon", 6) == "axe"


# -- equip gear scores --------------------------------------------------------


def test_enchanted_gear_replaces_plain_equal_but_ties_sidegrade():
    fighter = hero()
    equip_weapon(fighter, gear_item("sword"))
    equipped, _, replaced = equip_weapon(fighter, gear_item("sword", "lifesteal"))
    assert equipped and replaced == "sword"
    assert fighter.weapon_name == "Vampiric Sword"
    assert fighter.weapon_lifesteal == 1
    # Axe (+3) ties Vampiric Sword (score 3): no auto-swap either way.
    equipped, message, _ = equip_weapon(fighter, gear_item("axe"))
    assert not equipped
    assert fighter.weapon_name == "Vampiric Sword"
    assert "as good or better" in message
    # Sword +1 (bonus 3) does replace the Vampiric Sword? Score 3
    # ties 3, so it is left too; an Axe +1 (bonus 4) wins outright.
    equipped, _, _ = equip_weapon(fighter, gear_item("sword", "plus_one"))
    assert not equipped
    equipped, _, replaced = equip_weapon(fighter, gear_item("axe", "plus_one"))
    assert equipped and replaced == "sword"
    assert fighter.weapon_bonus == 4
    assert fighter.weapon_lifesteal == 0  # trait left with the old weapon


def test_thorned_armor_equip_and_plate_tie():
    fighter = hero()
    equip_armor(fighter, gear_item("chainmail"))
    equipped, _, _ = equip_armor(fighter, gear_item("chainmail", "thorns"))
    assert equipped
    assert fighter.armor_name == "Thorned Chainmail"
    assert fighter.armor_thorns == 1
    assert fighter.effective_defense == 4
    equipped, _, _ = equip_armor(fighter, gear_item("plate_armor"))
    assert not equipped  # score 3 ties score 3
    equipped, _, _ = equip_armor(fighter, gear_item("plate_armor", "plus_one"))
    assert equipped
    assert fighter.armor_bonus == 4
    assert fighter.armor_thorns == 0


def test_replaced_enchanted_gear_drops_with_trait_intact():
    game = open_game()
    game.items = [gear_item("sword", "lifesteal")]
    game._pick_up_items()
    assert game.player.weapon_name == "Vampiric Sword"
    game.items = [gear_item("axe", "plus_one")]
    game._pick_up_items()
    assert game.player.weapon_name == "Axe +1"
    dropped = [i for i in game.items if i.key == "sword"]
    assert len(dropped) == 1
    assert dropped[0].name == "Vampiric Sword"
    assert dropped[0].enchant == "lifesteal"
    assert dropped[0].lifesteal == 1


# -- traits in combat ---------------------------------------------------------


def test_lifesteal_heals_on_melee_kill_only():
    game = open_game()
    game.player.hp = 30
    game.items = [gear_item("sword", "lifesteal")]
    game._pick_up_items()
    game.enemies = [enemy(hp=1)]
    game.player_move(1, 0)  # melee kill
    assert game.player.hp == 31
    assert any("drinks deep: +1 HP" in m for m in game.log)
    # No heal on a non-killing hit (the enemy counterattacks, so HP
    # only falls; crucially no lifesteal log line appears).
    game.enemies = [enemy(position=(7, 5), hp=30, max_hp=30)]
    game.player.position = (6, 5)
    log_before = len(game.log)
    game.player_move(1, 0)
    assert game.player.hp <= 31
    assert not any("drinks deep" in m for m in game.log[log_before:])
    # No heal past max HP, and no log line when nothing healed.
    game.player.hp = game.player.max_hp
    game.enemies = [enemy(position=(8, 5), hp=1)]
    game.player.position = (7, 5)
    log_before = len(game.log)
    game.player_move(1, 0)
    assert game.player.hp == game.player.max_hp
    assert not any(
        "drinks deep" in m for m in game.log[log_before:]
    )


def test_thorns_reflects_melee_only_and_can_kill():
    game = open_game()
    game.items = [gear_item("chainmail", "thorns")]
    game._pick_up_items()
    attacker = enemy(hp=10)
    game.enemies = [attacker]
    game.wait()  # adjacent enemy melee-attacks; thorns prick back
    assert attacker.hp == 9
    assert any("Thorns on your Thorned Chainmail prick" in m for m in game.log)
    # A 1-HP attacker dies to thorns and the kill is recorded.
    game.enemies = [enemy(hp=1)]
    kills_before = game.enemies_defeated
    game.wait()
    assert not game.enemies[0].is_alive
    assert game.enemies_defeated == kills_before + 1
    # Ranged shots do not trigger thorns.
    game = open_game()
    game.items = [gear_item("chainmail", "thorns")]
    game._pick_up_items()
    archer = enemy(
        position=(9, 5), hp=12, max_hp=12, name="Skeleton Archer",
        key="skeleton_archer", ranged_range=6, ranged_attack=6,
    )
    archer.aiming = True
    game.enemies = [archer]
    game.wait()  # archer fires
    assert archer.hp == 12
    assert not any("Thorns" in m for m in game.log)


def test_thorns_does_not_reflect_when_wearer_dies():
    game = open_game()
    game.items = [gear_item("chainmail", "thorns")]
    game._pick_up_items()
    game.player.hp = 1
    attacker = enemy(hp=10, attack=20)
    game.enemies = [attacker]
    game.wait()
    assert not game.player.is_alive
    assert attacker.hp == 10


# -- drops --------------------------------------------------------------------


def test_boss_drops_guaranteed_enchanted_gear_once():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 1
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    game.enemies = [boss]
    game.player_move(1, 0)
    assert not boss.is_alive
    gear = [i for i in game.items if i.enchant]
    assert len(gear) == 1
    assert gear[0].position == boss.position
    assert gear[0].kind in ("armor", "melee_weapon")
    # Level 5 base tier: sword or chainmail.
    assert gear[0].key in ("sword", "chainmail")
    assert any("also drops a" in m and gear[0].name in m for m in game.log)
    game._check_boss_defeat()  # exactly once
    assert len([i for i in game.items if i.enchant]) == 1


def test_elite_enchanted_drop_roll_is_deterministic_and_additive():
    # Find a seed/level where the roll lands, then prove the same
    # setup always produces the same drop (and the potion still drops).
    found = None
    for seed in range(40):
        game = open_game(level=4, seed=seed)
        elite = enemy(hp=1)
        apply_elite(elite, load_elite_settings())
        elite.hp = 1
        game.enemies = [elite]
        game.player_move(1, 0)
        gear = [i for i in game.items if i.enchant]
        potions = [i for i in game.items if i.key == "health_potion"]
        assert len(potions) == 1  # guaranteed drop untouched
        if gear:
            found = (seed, gear[0].key, gear[0].enchant, gear[0].name)
            break
    assert found is not None, "elite enchanted drop never rolled in 40 seeds"
    seed, key, enchant, name = found
    game = open_game(level=4, seed=seed)
    elite = enemy(hp=1)
    apply_elite(elite, load_elite_settings())
    elite.hp = 1
    game.enemies = [elite]
    game.player_move(1, 0)
    gear = [i for i in game.items if i.enchant]
    assert [(g.key, g.enchant, g.name) for g in gear] == [(key, enchant, name)]
    game._record_kills()  # exactly once
    assert len([i for i in game.items if i.enchant]) == 1


def test_elite_below_min_level_never_drops_enchanted_gear():
    for seed in range(20):
        game = open_game(level=2, seed=seed)
        elite = enemy(hp=1)
        apply_elite(elite, load_elite_settings())
        elite.hp = 1
        game.enemies = [elite]
        game.player_move(1, 0)
        assert not [i for i in game.items if i.enchant]
        assert len([i for i in game.items if i.key == "health_potion"]) == 1


def test_vault_enchanted_loot_from_level_five():
    enchanted = 0
    consumable = 0
    relic = 0
    for seed in range(80):
        game = Game(seed=seed)
        game.level = 6
        game._generate_level()
        if not game.vault_tiles:
            continue
        loot = [i for i in game.items if i.position in game.vault_tiles]
        assert len(loot) == 1  # still exactly one vault item
        if loot[0].kind == "relic":
            # The relic roll (core/relics.py) outranks the gear
            # roll in the merged vault: also exactly one item.
            relic += 1
        elif loot[0].enchant:
            enchanted += 1
            assert loot[0].kind in ("armor", "melee_weapon")
            assert loot[0].key in (
                "axe", "plate_armor", "war_spear",
            )  # level 6 tier
        else:
            consumable += 1
            assert loot[0].key in ("arrows", "stun_bomb")
    assert enchanted > 0, "vault enchanted loot never rolled"
    assert consumable > 0, "vault consumable loot disappeared"
    # Below the minimum level the vault is always a consumable.
    for seed in range(40):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        loot = [i for i in game.items if i.position in game.vault_tiles]
        assert all(not i.enchant for i in loot)


def test_floor_gear_spawns_unenchanted():
    # Ordinary guaranteed gear is never enchanted: seeds/layouts and
    # the tuned gear curve are unchanged outside the drop sources.
    for level in (1, 3, 6, 10):
        game = Game(seed=1234)
        game.level = level
        game._generate_level()
        floor_gear = [
            i for i in game.items
            if i.kind in ("armor", "melee_weapon")
            and i.position not in game.vault_tiles
        ]
        assert floor_gear
        assert all(not i.enchant for i in floor_gear)


# -- inventory / help display ---------------------------------------------------


def test_inventory_names_enchantment_traits():
    game = open_game()
    game.items = [
        gear_item("chainmail", "thorns"),
        gear_item("sword", "lifesteal"),
    ]
    game._pick_up_items()
    text = "\n".join(game.inventory_lines())
    assert "Thorned Chainmail (+2)" in text
    assert "Vampiric Sword (+2)" in text
    assert "reflects 1 damage to melee attackers" in text
    assert "heals 1 HP on a melee kill" in text
    assert any("enchanted gear" in line for line in game.help_lines())


# -- save/load ------------------------------------------------------------------


def test_enchanted_gear_survives_save_load():
    game = open_game(level=6)
    game.items = [
        gear_item("plate_armor", "thorns"),
        gear_item("axe", "lifesteal"),
        gear_item("sword", "plus_one", position=(8, 5)),
    ]
    game._pick_up_items()
    assert game.player.armor_enchant == "thorns"
    assert game.player.weapon_enchant == "lifesteal"
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player == game.player
    assert loaded.items == game.items
    floor_sword = [i for i in loaded.items if i.key == "sword"]
    assert floor_sword[0].name == "Sword +1"
    assert floor_sword[0].attack_bonus == 3  # not re-applied on load


def test_old_save_without_enchant_fields_loads_unenchanted():
    game = Game(seed=42)
    data = copy.deepcopy(game.to_save_data())
    for fighter in [data["player"], *data["enemies"]]:
        for field in (
            "armor_enchant", "armor_enchant_score", "armor_thorns",
            "weapon_enchant", "weapon_enchant_score", "weapon_lifesteal",
        ):
            fighter.pop(field, None)
    for item in data["items"]:
        for field in ("enchant", "enchant_score", "lifesteal", "thorns"):
            item.pop(field, None)
    loaded = Game.from_save_data(data)
    assert loaded.player.armor_enchant == ""
    assert loaded.player.weapon_lifesteal == 0
    assert all(not i.enchant for i in loaded.items)


def test_corrupt_enchant_fields_are_rejected():
    game = Game(seed=42)
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_lifesteal"] = -1
    with pytest.raises(SaveError, match="weapon_lifesteal"):
        Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["items"][0]["enchant"] = 42
    with pytest.raises(SaveError, match="enchant"):
        Game.from_save_data(data)


# -- rendering ------------------------------------------------------------------


def _render_item(item, mode, palette="default"):
    screen = pygame.Surface((48, 48))
    screen.fill((12, 12, 20))
    font = pygame.font.SysFont(None, 20)
    sprites.draw_item(screen, item, font, tile=24, mode=mode, palette=palette)
    return pygame.image.tobytes(screen, "RGB")


def test_enchanted_marker_draws_in_both_renderers_and_palettes():
    plain = gear_item("sword", position=(1, 1))
    enchanted = gear_item("sword", "lifesteal", position=(1, 1))
    for mode in ("sprites", "shapes"):
        for palette in ("default", PALETTE_COLORBLIND):
            assert _render_item(plain, mode, palette) != _render_item(
                enchanted, mode, palette
            ), (mode, palette)
    # Sword +1 keeps the sword silhouette (sparkle aside), not an axe.
    plus_one = gear_item("sword", "plus_one", position=(1, 1))
    axe = gear_item("axe", position=(1, 1))
    assert _render_item(plus_one, "sprites") != _render_item(axe, "sprites")
