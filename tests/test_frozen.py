"""Tests for frozen (#22): core rules, breaking, bombs, saves, HUD."""

import copy

import pygame

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.map_gen import Room
from aetherfall.core.status import (
    apply_status,
    break_on_damage,
    consume_stun,
    get_status,
    is_stunned,
    tick_statuses,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, controls_text
from aetherfall.main import Game, handle_key, status_template


def fighter(name="Goblin", hp=20, position=(8, 5), **kwargs):
    return Fighter(
        name=name,
        hp=hp,
        max_hp=kwargs.pop("max_hp", 20),
        attack=kwargs.pop("attack", 4),
        defense=kwargs.pop("defense", 0),
        speed=10,
        position=position,
        **kwargs,
    )


def open_game():
    game = Game(seed=42)
    game.grid = [[0] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def test_frozen_template_is_data_driven():
    frozen = status_template("frozen")
    assert frozen is not None
    assert frozen.skips_turn
    assert frozen.breaks_on_damage
    assert frozen.turns_remaining == 2


def test_frozen_skips_two_actions_then_grants_immunity():
    goblin = fighter()
    assert "is frozen" in apply_status(goblin, status_template("frozen"))
    tick_statuses(goblin)
    assert is_stunned(goblin)
    assert consume_stun(goblin)
    assert is_stunned(goblin)  # one frozen turn remains
    assert consume_stun(goblin)
    assert not is_stunned(goblin)
    assert goblin.stun_immunity == 1
    # Anti-lock: an immediate refreeze is shaken off.
    assert "shakes off" in apply_status(goblin, status_template("frozen"))
    assert not is_stunned(goblin)


def test_weapon_damage_shatters_frozen():
    hero = fighter(name="Hero", attack=8)
    goblin = fighter()
    apply_status(goblin, status_template("frozen"))
    message = resolve_attack(hero, goblin)
    assert "shatters" in message
    assert not is_stunned(goblin)
    assert goblin.stun_immunity == 1


def test_poison_tick_shatters_frozen_before_skip_is_consumed():
    goblin = fighter()
    apply_status(goblin, status_template("frozen"))
    apply_status(goblin, status_template("poison"))
    messages = tick_statuses(goblin)
    assert any("shatters" in message for message in messages)
    assert get_status(goblin, "frozen") is None
    assert not consume_stun(goblin)  # freed: it acts this turn


def test_break_on_damage_ignores_other_statuses():
    goblin = fighter()
    apply_status(goblin, status_template("stun"))
    apply_status(goblin, status_template("poison"))
    assert break_on_damage(goblin) == []
    assert is_stunned(goblin)
    assert get_status(goblin, "poison") is not None


def test_frost_bomb_freezes_enemy_and_cancels_aim():
    game = open_game()
    archer = fighter(name="Skeleton Archer", position=(8, 5))
    archer.aiming = True
    game.enemies = [archer]
    game.inventory["frost_bomb"] = 1
    game.throw_frost_bomb()
    assert game.frost_bomb_count() == 0
    # The enemy turn after the throw consumed one frozen action.
    assert any("is frozen and loses its turn" in m for m in game.log)
    assert not archer.aiming


def test_frost_bomb_spawns_from_level_3():
    game = Game(seed=42)
    game.level = 3
    game._generate_level()
    assert any(item.key == "frost_bomb" for item in game.items)


def test_frozen_hero_loses_actions_and_hud_names_it():
    game = open_game()
    apply_status(game.player, status_template("frozen"))
    assert any("FROZEN (2 turns [##])" in line for line in game.hud_lines())
    start = game.player.position
    game.player_move(1, 0)
    assert game.player.position == start
    assert any("You are frozen and lose your turn" in m for m in game.log)
    game.wait()
    assert not is_stunned(game.player)


def test_poison_breaks_hero_freeze_and_hero_acts_same_turn():
    game = open_game()
    apply_status(game.player, status_template("frozen"))
    apply_status(game.player, status_template("poison"))
    hp_before = game.player.hp
    game.player_move(1, 0)
    # Poison ticked once, ice shattered, and the move went through.
    assert game.player.position == (6, 5)
    assert game.player.hp == hp_before - 1
    assert any("ice breaks" in m for m in game.log)


def test_frozen_survives_save_round_trip_and_old_saves_load():
    game = open_game()
    apply_status(game.player, status_template("frozen"))
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    frozen = get_status(loaded.player, "frozen")
    assert frozen is not None
    assert frozen.breaks_on_damage
    # Older saves have no breaks_on_damage field: defaults to False.
    for status in data["player"]["statuses"]:
        status.pop("breaks_on_damage", None)
    loaded = Game.from_save_data(data)
    assert get_status(loaded.player, "frozen") is not None


def test_frost_keybinding_and_controls_text():
    assert DEFAULT_KEYBINDINGS["frost"] == (pygame.K_x,)
    assert "X frost" in controls_text(dict(DEFAULT_KEYBINDINGS))
    game = open_game()
    game.enemies = [fighter(position=(8, 5))]
    game.inventory["frost_bomb"] = 1
    handle_key(pygame.K_x, game)
    assert game.frost_bomb_count() == 0
