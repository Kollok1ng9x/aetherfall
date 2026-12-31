"""Thorns status: the general, drinkable version of gear thorns.

Thorns began as one-off plumbing (thorned armor, the Briar
Amulet, a thorn relic, the Thorned/Barbed elite affixes). As a
status (``data/status_effects.json``) any fighter can carry it:
while it lasts, a melee attacker takes a flat 2 damage back,
resolved in ``resolve_attack`` beside the affix thorns under the
flat-reflect rules every source follows — defense and shield
pools do not blunt it, it bites even on the killing blow, and
ranged/status/trap damage never triggers it. Reflected damage
is a direct HP subtraction, never an attack, so it cannot
chain. The in-game source is the Briar Draught, a status-driven
consumable in the Adrenaline Draught's mold; the status stacks
with gear reflects (amulet + draught returns 3) and never with
itself.
"""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.consumables import (
    CONSUMABLE_ORDER,
    THORNS_REFLECT,
    THORNS_TURNS,
    spawn_keys,
)
from aetherfall.core.hud_polish import NEUTRAL, status_chips
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.merchant import stock_for_level
from aetherfall.core.savegame import fighter_from_dict, fighter_to_dict
from aetherfall.core.status import (
    apply_status,
    get_status,
    has_status,
    status_reflect_damage,
    tick_statuses,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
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


def fighter(name="Fighter", **overrides):
    fields = {
        "name": name, "hp": 30, "max_hp": 30, "attack": 6,
        "defense": 1, "speed": 10, "position": (5, 5),
    }
    fields.update(overrides)
    return Fighter(**fields)


def thorned(**overrides):
    """A fighter carrying the thorns status from the data template."""
    target = fighter(**overrides)
    apply_status(target, status_template("thorns"))
    return target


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


# -- the status itself ---------------------------------------------------


def test_template_and_constants_agree():
    template = status_template("thorns")
    assert template is not None
    assert template.name == "Thorns"
    assert template.reflect_damage == THORNS_REFLECT == 2
    assert template.turns_remaining == THORNS_TURNS == 5
    assert load_status_templates()["thorns"] == {
        "name": "Thorns", "duration": 5, "reflect_damage": 2,
    }
    # A plain buff: no tick damage, no heal, no turn skip — so the
    # ward charm's cure never strips it, like regeneration.
    assert template.damage_per_turn == 0
    assert template.healing_per_turn == 0
    assert not template.skips_turn


def test_melee_hit_reflects_flat_two():
    defender = thorned(name="Hero")
    attacker = fighter(name="Goblin", hp=20)
    message = resolve_attack(attacker, defender)
    assert attacker.hp == 20 - THORNS_REFLECT
    assert "Hero's thorns bite Goblin for 2 damage." in message


def test_reflect_ignores_attacker_defense_and_shield():
    # The flat-reflect rule (Briar Amulet, thorned armor, thorn
    # relic, affix thorns): direct HP loss, so neither the
    # attacker's defense nor a shield-bearer pool blunts it.
    defender = thorned(name="Hero")
    attacker = fighter(name="Bulwark", hp=20, defense=10, shield_hp=5)
    resolve_attack(attacker, defender)
    assert attacker.hp == 20 - THORNS_REFLECT
    assert attacker.shield_hp == 5


def test_ranged_hit_never_reflects():
    defender = thorned(name="Hero")
    attacker = fighter(name="Archer", hp=20)
    resolve_attack(attacker, defender, damage_value=5, verb="shoots")
    assert attacker.hp == 20


def test_reflect_bites_even_on_the_killing_blow():
    defender = thorned(name="Hero", hp=3)
    attacker = fighter(name="Goblin", hp=20, attack=20)
    resolve_attack(attacker, defender)
    assert not defender.is_alive
    assert attacker.hp == 20 - THORNS_REFLECT


def test_reflect_can_defeat_the_attacker():
    defender = thorned(name="Hero")
    attacker = fighter(name="Goblin", hp=THORNS_REFLECT)
    message = resolve_attack(attacker, defender)
    assert not attacker.is_alive
    assert "Goblin is defeated!" in message


def test_reflection_never_chains():
    # Both fighters thorned: the attacker's own thorns must not
    # answer the reflection — reflected damage is not an attack.
    defender = thorned(name="Defender", hp=40, max_hp=40)
    attacker = thorned(name="Attacker", hp=40, max_hp=40, attack=6)
    resolve_attack(attacker, defender)
    hit = max(1, 6 - defender.effective_defense)
    assert defender.hp == 40 - hit  # the hit, and nothing bounced back
    assert attacker.hp == 40 - THORNS_REFLECT  # exactly one reflection


def test_no_reflect_without_the_status():
    defender = fighter(name="Hero")
    attacker = fighter(name="Goblin", hp=20)
    resolve_attack(attacker, defender)
    assert attacker.hp == 20
    assert status_reflect_damage(defender) == 0


def test_refresh_never_stacks_reflect():
    target = thorned()
    target.statuses[0].turns_remaining = 1
    apply_status(target, status_template("thorns"))
    assert len(target.statuses) == 1
    assert status_reflect_damage(target) == THORNS_REFLECT
    assert get_status(target, "thorns").turns_remaining == THORNS_TURNS


def test_duration_expires_after_five_ticks():
    target = thorned()
    for _ in range(THORNS_TURNS - 1):
        tick_statuses(target)
        assert has_status(target, "thorns")
    messages = tick_statuses(target)
    assert not has_status(target, "thorns")
    assert any("wears off" in message for message in messages)
    # And an expired thorn reflects nothing.
    attacker = fighter(hp=20)
    resolve_attack(attacker, target)
    assert attacker.hp == 20


def test_ward_turns_the_status_aside():
    warded = fighter(warded=True)
    message = apply_status(warded, status_template("thorns"))
    assert not has_status(warded, "thorns")
    assert "ward turns aside" in message


def test_hud_chip_names_the_reflect():
    chips = status_chips(thorned().statuses)
    assert len(chips) == 1
    chip = chips[0]
    assert chip.key == "thorns"
    assert chip.label == "THORNS"
    assert chip.sign == NEUTRAL  # a buff-side ward, not a debuff
    assert chip.detail == "reflects 2 to melee"
    assert chip.turns == THORNS_TURNS


# -- saves -----------------------------------------------------------------


def test_status_save_round_trip_keeps_reflect():
    target = thorned()
    target.statuses[0].turns_remaining = 3
    data = fighter_to_dict(target)
    assert data["statuses"][0]["reflect_damage"] == THORNS_REFLECT
    loaded = fighter_from_dict(copy.deepcopy(data), "fighter")
    status = get_status(loaded, "thorns")
    assert status is not None
    assert status.reflect_damage == THORNS_REFLECT
    assert status.turns_remaining == 3


def test_old_save_without_reflect_damage_loads_inert():
    target = thorned()
    data = fighter_to_dict(target)
    for entry in data["statuses"]:
        entry.pop("reflect_damage", None)
    loaded = fighter_from_dict(data, "fighter")
    status = get_status(loaded, "thorns")
    assert status is not None
    assert status.reflect_damage == 0
    assert status_reflect_damage(loaded) == 0


def test_game_save_round_trip_mid_thorns():
    game = open_game()
    give(game, "briar_draught")
    assert game.use_consumable("briar_draught")
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    status = get_status(loaded.player, "thorns")
    assert status is not None
    assert status.reflect_damage == THORNS_REFLECT
    assert status.turns_remaining == THORNS_TURNS - 1  # drink cost a turn


# -- the Briar Draught source ----------------------------------------------


def test_draught_is_a_catalog_consumable_matching_data():
    templates = load_item_templates()
    assert len(templates) == 39  # the codex count grows by one
    template = templates["briar_draught"]
    assert template["name"] == "Briar Draught"
    assert template["kind"] == "consumable"
    assert template["effect"] == "thorns"
    assert "briar_draught" in CONSUMABLE_ORDER


def test_draught_joins_spawn_rotation_and_merchant_stock():
    seen = set()
    for seed in range(30):
        for level in range(2, 14):
            seen.update(spawn_keys(seed, level))
    assert "briar_draught" in seen
    stock = stock_for_level(
        3, available_keys=set(load_item_templates())
    )
    entries = {entry.key: entry for entry in stock}
    assert entries["briar_draught"].price == 35
    # Level-gated like its draught sibling: not stocked at level 2.
    low = stock_for_level(2, available_keys=set(load_item_templates()))
    assert "briar_draught" not in {entry.key for entry in low}


def test_drinking_applies_thorns_and_spends_the_draught():
    game = open_game()
    give(game, "briar_draught")
    assert game.use_consumable("briar_draught")
    assert game.consumable_count("briar_draught") == 0
    status = get_status(game.player, "thorns")
    assert status is not None
    assert status.reflect_damage == THORNS_REFLECT
    assert any("briars bristle" in line for line in game.log)


def test_enemy_melee_takes_the_reflect_in_game():
    game = open_game()
    give(game, "briar_draught")
    assert game.use_consumable("briar_draught")
    attacker = foe((6, 5), hp=10)
    game.enemies = [attacker]
    game.wait()  # adjacent enemy melee-attacks; thorns bite back
    assert attacker.hp == 10 - THORNS_REFLECT
    assert any("'s thorns bite" in line for line in game.log)


def test_status_stacks_with_briar_amulet():
    # The stacking rule: gear reflects and the status are separate
    # sources and add, exactly as thorned armor + Briar Amulet do.
    game = open_game()
    game.items = [
        item_from_template(
            "briar_amulet", load_item_templates()["briar_amulet"], (5, 5)
        )
    ]
    game._pick_up_items()
    assert game.player.amulet_key == "briar_amulet"
    give(game, "briar_draught")
    assert game.use_consumable("briar_draught")
    attacker = foe((6, 5), hp=10)
    game.enemies = [attacker]
    game.wait()
    assert attacker.hp == 10 - 1 - THORNS_REFLECT  # amulet 1 + status 2


def test_thorned_enemy_reflects_onto_the_hero():
    game = open_game()
    enemy = foe((6, 5), hp=2)  # the hero's hit kills it...
    apply_status(enemy, status_template("thorns"))
    game.enemies = [enemy]
    hp_before = game.player.hp
    game.player_move(1, 0)  # bump attack through the melee funnel
    assert not enemy.is_alive
    # ...but its thorns still bite on the killing blow.
    assert game.player.hp == hp_before - THORNS_REFLECT
