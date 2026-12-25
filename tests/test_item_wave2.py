"""Item wave 2: six tradeoff consumables (core/consumables.py)."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.consumables import (
    CONSUMABLE_ORDER,
    CONSUMABLES,
    attack_modifier,
    defense_modifier,
    spawn_keys,
    validate_counter,
)
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status, get_status
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, controls_text
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    load_item_templates,
    load_status_templates,
    status_template,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


def open_game(**kwargs):
    game = Game(seed=42, **kwargs)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def foe(position, name="Goblin", **kwargs):
    defaults = {
        "hp": 30, "max_hp": 30, "attack": 5, "defense": 1,
        "speed": 10, "position": position, "key": "goblin_skirmisher",
    }
    defaults.update(kwargs)
    return Fighter(name=name, **defaults)


def give(game, key, count=1):
    game.inventory[key] = game.inventory.get(key, 0) + count


# -- catalog / data sync -------------------------------------------------


def test_catalog_matches_data_file_and_fallback():
    templates = load_item_templates()
    for key in CONSUMABLE_ORDER:
        spec = CONSUMABLES[key]
        template = templates[key]
        assert template["name"] == spec.name
        assert template["kind"] == spec.kind
        assert template["effect"] == spec.effect
    assert load_status_templates()["venom"] == {
        "name": "Venom", "damage_per_turn": 2, "duration": 4,
    }


def test_spawn_rotation():
    assert spawn_keys(1234, 1) == []
    for level in (2, 3):
        assert len(spawn_keys(1234, level)) == 1
    for level in (4, 5, 9):
        keys = spawn_keys(1234, level)
        assert len(keys) == 2 and keys[0] != keys[1]
    seen = {spawn_keys(7, level)[0] for level in range(2, 14)}
    assert seen == set(CONSUMABLE_ORDER)
    assert spawn_keys(7, 4) == spawn_keys(7, 4)  # deterministic


def test_modifier_math_stacks_and_nets():
    assert attack_modifier() == 0
    assert defense_modifier() == 0
    assert defense_modifier(haste_turns=3) == -2
    assert defense_modifier(stone_skin_turns=3) == 3
    assert defense_modifier(haste_turns=3, stone_skin_turns=3) == 1
    assert attack_modifier(stone_skin_turns=3, feast_turns=2) == -3
    assert defense_modifier(feast_turns=2) == -1


def test_validate_counter_rejects_junk():
    assert validate_counter(0, "x") == 0
    for bad in (-1, True, "3", None, 1.5):
        with pytest.raises(ValueError):
            validate_counter(bad, "x")


def test_floor_spawns_wave2_from_level_2():
    game = Game(seed=1234)
    assert not [
        item for item in game.items if item.key in CONSUMABLE_ORDER
    ]
    game.level = 2
    game._generate_level()
    spawned = [
        item.key for item in game.items if item.key in CONSUMABLE_ORDER
    ]
    assert spawned == spawn_keys(1234, 2)


# -- haste ----------------------------------------------------------------


def test_haste_skips_alternate_enemy_phases_and_costs_defense():
    game = open_game()
    enemy = foe((7, 5))
    game.enemies = [enemy]
    give(game, "haste_draught")
    base_defense = game.player.effective_defense
    assert game.use_consumable("haste_draught")
    # Drink turn: phase skipped, enemy has not moved.
    assert enemy.position == (7, 5)
    assert game.haste_turns == 5
    assert game.player.effective_defense == base_defense - 2
    assert any("Haste!" in line for line in game.log)
    game.wait()  # phase runs: enemy closes in
    assert enemy.position == (6, 5)
    game.wait()  # skipped again
    assert enemy.position == (6, 5)
    for _ in range(3):
        game.wait()
    assert game.haste_turns == 0
    assert game.player.effective_defense == base_defense
    assert any("haste fades" in line for line in game.log)


def test_haste_refresh_never_stacks():
    game = open_game()
    give(game, "haste_draught", 2)
    game.use_consumable("haste_draught")
    game.use_consumable("haste_draught")
    assert game.haste_turns == 5  # refreshed to 6, drink turn ticked
    assert game.player.defense_modifier == -2


# -- stone skin / feast ---------------------------------------------------


def test_stone_skin_defense_for_melee_attack():
    game = open_game()
    give(game, "stone_skin_elixir")
    base_attack = game.player.effective_attack
    base_defense = game.player.effective_defense
    assert game.use_consumable("stone_skin_elixir")
    assert game.player.effective_defense == base_defense + 3
    assert game.player.effective_attack == base_attack - 2
    for _ in range(7):
        game.wait()
    assert game.stone_skin_turns == 0
    assert game.player.effective_defense == base_defense
    assert game.player.effective_attack == base_attack


def test_feast_heals_cures_and_drowses():
    game = open_game()
    game.player.hp = 10
    apply_status(game.player, status_template("poison"))
    give(game, "hearty_feast")
    assert game.use_consumable("hearty_feast")
    assert game.player.hp == 28
    assert get_status(game.player, "poison") is None
    assert game.player.attack_modifier == -1
    assert game.player.defense_modifier == -1
    assert game.feast_turns == 5


def test_feast_refused_at_full_health_unpoisoned():
    game = open_game()
    give(game, "hearty_feast")
    turns = game.turn_count
    assert not game.use_consumable("hearty_feast")
    assert game.consumable_count("hearty_feast") == 1
    assert game.turn_count == turns


def test_feast_never_drunk_by_heal_key():
    game = open_game()
    game.player.hp = 10
    game.inventory = {"hearty_feast": 1}
    game.use_potion()
    assert game.player.hp == 10
    assert game.consumable_count("hearty_feast") == 1
    assert game.potion_count() == 0


# -- reveal ---------------------------------------------------------------


def test_reveal_maps_floor_and_alerts_every_foe():
    game = open_game()
    near = foe((7, 5))
    far = foe((18, 1), name="Far Goblin")
    game.enemies = [near, far]
    assert (19, 0) not in game.explored
    give(game, "reveal_scroll")
    assert game.use_consumable("reveal_scroll")
    assert (0, 0) in game.explored and (19, 11) in game.explored
    assert game.stairs in game.explored
    assert near.alerted_turns > 0 and far.alerted_turns > 0
    # Second scroll on a mapped floor is refused, not wasted.
    give(game, "reveal_scroll")
    assert not game.use_consumable("reveal_scroll")
    assert game.consumable_count("reveal_scroll") == 1


# -- ward -----------------------------------------------------------------


def test_ward_clears_and_blocks_all_statuses_including_regen():
    game = open_game()
    apply_status(game.player, status_template("poison"))
    give(game, "ward_charm")
    assert game.use_consumable("ward_charm")
    assert get_status(game.player, "poison") is None
    assert game.player.warded
    message = apply_status(game.player, status_template("poison"))
    assert "ward turns aside" in message
    assert get_status(game.player, "poison") is None
    # The tradeoff: regeneration is turned aside too.
    give(game, "regeneration_potion")
    game.use_regeneration_potion()
    assert get_status(game.player, "regeneration") is None
    assert any("ward turns aside" in line for line in game.log)


def test_ward_expires_and_statuses_land_again():
    game = open_game()
    give(game, "ward_charm")
    game.use_consumable("ward_charm")
    for _ in range(9):
        game.wait()
    assert game.ward_turns == 0
    assert not game.player.warded
    apply_status(game.player, status_template("poison"))
    assert get_status(game.player, "poison") is not None


# -- poison arrows --------------------------------------------------------


def test_poison_arrows_spent_first_with_venom_and_damage_trade():
    game = open_game()
    target = foe((9, 5), hp=30, max_hp=30, defense=0)
    game.enemies = [target]
    game.inventory["arrows"] = 3
    give(game, "poison_arrows", 2)
    bow_damage = game.bow().damage + game.class_settings.bow_damage_bonus
    game.shoot()
    assert game.poison_arrow_count() == 1
    assert game.arrow_count() == 3  # plain arrows untouched
    # Direct hit minus coating trade, then venom ticks 2 in the
    # enemy phase that follows the shot.
    assert target.hp == 30 - (bow_damage - 1) - 2
    venom = get_status(target, "venom")
    assert venom is not None
    assert venom.damage_per_turn == 2
    assert any("poison arrow" in line for line in game.log)


def test_plain_arrows_after_coated_run_out_and_total_ammo():
    game = open_game()
    target = foe((9, 5), hp=60, max_hp=60, defense=0)
    game.enemies = [target]
    game.inventory["arrows"] = 0
    give(game, "poison_arrows", 1)
    assert game.total_arrow_count() == 1
    game.shoot()  # coated, even with zero plain arrows
    assert game.total_arrow_count() == 0
    game.shoot()  # out of everything: no turn spent
    assert any("out of arrows" in line for line in game.log)


def test_poison_arrow_pickup_adds_bundle():
    game = open_game()
    template = load_item_templates()["poison_arrows"]
    item = item_from_template(
        "poison_arrows", template, game.player.position
    )
    assert item.amount == 6 and item.damage_delta == -1
    game.items = [item]
    game._pick_up_items()
    assert game.poison_arrow_count() == 6


# -- overlay / keys -------------------------------------------------------


def test_use_item_overlay_numbering_and_digit_use():
    game = open_game()
    give(game, "haste_draught")
    give(game, "hearty_feast")
    give(game, "poison_arrows", 6)
    game = handle_key(pygame.K_u, game)
    assert game.overlay == "use_item"
    lines = game.overlay_lines()
    text = "\n".join(lines)
    assert "1 Haste Draught x1" in text
    assert "5 Hearty Feast x1" in text
    assert "Poison Arrows x6" in text
    turns = game.turn_count
    game = handle_key(pygame.K_1, game)
    assert game.overlay is None
    assert game.haste_turns == 5
    assert game.turn_count == turns + 1


def test_use_item_overlay_digit_without_item_waits():
    game = open_game()
    give(game, "haste_draught")
    game = handle_key(pygame.K_u, game)
    turns = game.turn_count
    game = handle_key(pygame.K_2, game)  # no stone skin carried
    assert game.overlay == "use_item"
    assert game.turn_count == turns
    game = handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.turn_count == turns


def test_use_item_keybinding_and_controls_text():
    assert DEFAULT_KEYBINDINGS["use_item"] == (pygame.K_u,)
    assert "U use" in controls_text(dict(DEFAULT_KEYBINDINGS))
    game = open_game()
    assert "U" in "\n".join(game.help_lines())


def test_use_consumable_refusals_spend_nothing():
    game = open_game()
    turns = game.turn_count
    assert not game.use_consumable("haste_draught")  # none carried
    assert not game.use_consumable("poison_arrows")  # ammunition
    assert not game.use_consumable("nonsense")
    assert game.turn_count == turns


def test_stunned_use_keeps_item_and_loses_action():
    game = open_game()
    give(game, "haste_draught")
    apply_status(game.player, status_template("stun"))
    assert not game.use_consumable("haste_draught")
    assert game.consumable_count("haste_draught") == 1
    assert game.haste_turns == 0


# -- HUD / inventory ------------------------------------------------------


def test_hud_and_inventory_name_active_buffs_and_trades():
    game = open_game()
    give(game, "stone_skin_elixir")
    game.use_consumable("stone_skin_elixir")
    hud = "\n".join(game.hud_lines())
    assert "STONE SKIN" in hud
    inventory = "\n".join(game.inventory_lines())
    assert "Stone skin" in inventory
    give(game, "ward_charm")
    inventory = "\n".join(game.inventory_lines())
    assert "Ward Charm x1" in inventory
    assert "regeneration included" in inventory


# -- save / load ----------------------------------------------------------


def test_save_load_roundtrip_buffs_and_parity():
    game = open_game()
    give(game, "haste_draught")
    give(game, "ward_charm")
    game.use_consumable("haste_draught")  # parity flips, phase skipped
    game.use_consumable("ward_charm")  # phase runs under haste
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.haste_turns == game.haste_turns
    assert loaded.ward_turns == game.ward_turns
    assert loaded._haste_parity == game._haste_parity
    assert loaded.player.defense_modifier == -2
    assert loaded.player.warded


def test_old_save_without_buff_fields_loads_clear():
    game = open_game()
    data = game.to_save_data()
    for field in (
        "haste_turns", "stone_skin_turns", "ward_turns",
        "feast_turns", "haste_parity",
    ):
        data.pop(field)
    loaded = Game.from_save_data(data)
    assert loaded.haste_turns == 0 and not loaded.player.warded


def test_corrupt_buff_counter_rejected():
    game = open_game()
    data = game.to_save_data()
    data["haste_turns"] = -3
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    data = game.to_save_data()
    data["haste_parity"] = "yes"
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_floor_item_save_roundtrip_keeps_duration():
    game = open_game()
    template = load_item_templates()["ward_charm"]
    game.items = [
        item_from_template("ward_charm", template, (8, 5))
    ]
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    item = next(i for i in loaded.items if i.key == "ward_charm")
    assert item.duration == 10 and item.effect == "ward"


# -- combat integration ---------------------------------------------------


def test_modifiers_flow_through_resolve_attack():
    hero = Fighter(
        name="Hero", hp=40, max_hp=40, attack=8, defense=2, speed=10
    )
    hero.defense_modifier = -2  # hasted
    goblin = foe((1, 0), attack=6, defense=0)
    resolve_attack(goblin, hero)
    assert hero.hp == 40 - 6  # defense 0 after penalty
    hero.attack_modifier = -2  # stone skin
    resolve_attack(hero, goblin)
    assert goblin.hp == 30 - 6


def test_draw_both_renderers_with_buffs_and_items():
    game = open_game()
    templates = load_item_templates()
    game.items = [
        item_from_template(key, templates[key], (7 + index, 5))
        for index, key in enumerate(CONSUMABLE_ORDER)
    ]
    give(game, "haste_draught")
    game.use_consumable("haste_draught")
    screen = pygame.display.get_surface()
    font = pygame.font.Font(None, 20)
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            draw(screen, game, font, renderer=mode, palette=palette)
    game.toggle_overlay("use_item")
    draw(screen, game, font, renderer="sprites")
