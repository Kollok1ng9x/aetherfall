"""Tests for stun: core rules, hero/enemy turns, bombs, cultists, saves."""

import copy

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.map_gen import Room
from aetherfall.core.status import (
    apply_status,
    consume_stun,
    get_status,
    is_stunned,
    tick_statuses,
)
from aetherfall.main import Game, status_template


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
    """A game on a bare floor with hero at (5, 5) and no enemies."""
    game = Game(seed=42)
    game.grid = [[0] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def test_stun_template_is_data_driven():
    stun = status_template("stun")
    assert stun is not None
    assert stun.skips_turn
    assert stun.turns_remaining == 1
    assert stun.damage_per_turn == 0
    assert stun.healing_per_turn == 0


def test_stun_refreshes_instead_of_stacking_and_skips_once():
    goblin = fighter()
    assert "is stunned" in apply_status(goblin, status_template("stun"))
    assert "refreshed" in apply_status(goblin, status_template("stun"))
    assert len(goblin.statuses) == 1
    assert get_status(goblin, "stun").turns_remaining == 1
    # Ticking does not spend the stun; consuming does, exactly once.
    tick_statuses(goblin)
    assert is_stunned(goblin)
    assert consume_stun(goblin)
    assert not is_stunned(goblin)
    assert not consume_stun(goblin)


def test_recovering_grants_one_turn_of_stun_immunity():
    goblin = fighter()
    apply_status(goblin, status_template("stun"))
    consume_stun(goblin)
    assert goblin.stun_immunity == 1
    message = apply_status(goblin, status_template("stun"))
    assert "shakes off" in message
    assert not is_stunned(goblin)
    # One full turn tick later the immunity is gone and stun lands again.
    tick_statuses(goblin)
    assert goblin.stun_immunity == 0
    apply_status(goblin, status_template("stun"))
    assert is_stunned(goblin)


def test_regeneration_and_poison_tick_before_stun_is_consumed():
    hero = fighter(name="Hero", hp=10, max_hp=40)
    apply_status(hero, status_template("poison"))
    apply_status(hero, status_template("regeneration"))
    apply_status(hero, status_template("stun"))
    messages = tick_statuses(hero)
    # Regen (+2) before poison (-1); stun still pending afterwards.
    assert hero.hp == 11
    assert messages[0].startswith("Regeneration")
    assert messages[1].startswith("Poison")
    assert is_stunned(hero)
    assert consume_stun(hero)


def test_poison_can_kill_a_stunned_fighter_before_it_recovers():
    hero = fighter(name="Hero", hp=1, max_hp=40)
    apply_status(hero, status_template("poison"))
    apply_status(hero, status_template("stun"))
    tick_statuses(hero)
    assert not hero.is_alive
    assert not consume_stun(hero)


def test_stunned_enemy_loses_its_turn_and_its_aim():
    game = open_game()
    archer = fighter(
        name="Skeleton Archer",
        position=(9, 5),
        ranged_range=6,
        ranged_attack=6,
        aiming=True,
    )
    game.enemies = [archer]
    game._update_fov()
    hp_before = game.player.hp
    apply_status(archer, status_template("stun"))
    game.wait()  # hero waits; archer's turn is lost to stun
    assert game.player.hp == hp_before
    assert not archer.aiming  # aim cancelled, must re-aim next turn
    assert not is_stunned(archer)
    assert any("loses its turn" in message for message in game.log)
    # Next round the archer only re-aims (telegraph), still no damage.
    game.wait()
    assert archer.aiming
    assert game.player.hp == hp_before


def test_stunned_boss_loses_turn_and_aim():
    game = open_game()
    game.level = 5
    boss = fighter(
        name="Aether Warden",
        hp=48,
        max_hp=48,
        position=(9, 5),
        ranged_range=6,
        ranged_attack=7,
        aiming=True,
        is_boss=True,
    )
    game.enemies = [boss]
    game._update_fov()
    apply_status(boss, status_template("stun"))
    game.wait()
    assert game.player.hp == game.player.max_hp
    assert not boss.aiming
    assert any("Aether Warden is stunned" in message for message in game.log)


def test_stun_bomb_throw_costs_bomb_and_turn_only_when_legal():
    game = open_game()
    goblin = fighter(position=(8, 5))
    game.enemies = [goblin]
    game._update_fov()
    game.inventory["stun_bomb"] = 1
    turn_before = game.turn_count
    game.throw_stun_bomb()
    assert game.stun_bomb_count() == 0
    assert game.turn_count == turn_before + 1
    # The goblin lost the enemy turn right after the throw.
    assert not is_stunned(goblin)
    assert goblin.stun_immunity == 1
    assert any("Stun Bomb" in message for message in game.log)
    # No bombs left: failed throw spends no turn.
    game.throw_stun_bomb()
    assert game.turn_count == turn_before + 1
    assert any("no stun bombs" in message for message in game.log)


def test_stun_bomb_respects_selected_target_and_walls():
    game = open_game()
    near = fighter(name="Near", position=(7, 5))
    far = fighter(name="Far", position=(10, 5))
    game.enemies = [near, far]
    game._update_fov()
    game.inventory["stun_bomb"] = 1
    game.cycle_target()
    game.cycle_target()  # select Far
    assert game.selected_target is far
    game.throw_stun_bomb()
    assert far.stun_immunity == 1  # was stunned, lost its turn
    assert near.stun_immunity == 0
    # Behind a wall there is no legal throw and nothing is spent.
    game2 = open_game()
    game2.grid[5][7] = 1
    hidden = fighter(position=(9, 5))
    game2.enemies = [hidden]
    game2._update_fov()
    game2.inventory["stun_bomb"] = 1
    turn_before = game2.turn_count
    game2.throw_stun_bomb()
    assert game2.stun_bomb_count() == 1
    assert game2.turn_count == turn_before


def test_stun_bomb_spawns_from_level_two_and_boss_rewards_one():
    game = Game(seed=42)
    assert all(item.key != "stun_bomb" for item in game.items)
    game.level = 2
    game._generate_level()
    assert any(item.key == "stun_bomb" for item in game.items)
    # Pickup adds it to the inventory.
    bomb = next(item for item in game.items if item.key == "stun_bomb")
    game.player.position = bomb.position
    game._pick_up_items()
    assert game.stun_bomb_count() == 1


def test_cultist_melee_stuns_hero_and_next_action_is_lost():
    game = open_game()
    cultist = fighter(
        name="Cultist",
        hp=16,
        attack=7,
        position=(6, 5),
        inflicts_status=status_template("stun"),
    )
    game.enemies = [cultist]
    game._update_fov()
    game.wait()  # cultist hits and stuns the hero
    assert is_stunned(game.player)
    assert any("STUNNED" in line for line in game.hud_lines())
    position_before = game.player.position
    turn_before = game.turn_count
    game.player_move(-1, 0)  # this action is lost to stun
    assert game.player.position == position_before
    assert game.turn_count == turn_before + 1
    assert not is_stunned(game.player)
    assert game.player.stun_immunity == 1
    assert any("lose your turn" in message for message in game.log)
    # The cultist acted during the lost turn but could not re-stun:
    # immunity prevented an infinite lockout.
    assert not is_stunned(game.player)
    # Hero can act again immediately after.
    game.player_move(-1, 0)
    assert game.player.position == (position_before[0] - 1, position_before[1])


def test_free_actions_do_not_consume_stunned_recovery():
    game = open_game()
    goblin = fighter(position=(8, 5))
    game.enemies = [goblin]
    game._update_fov()
    apply_status(game.player, status_template("stun"))
    turn_before = game.turn_count
    assert game.cycle_target() is None  # targeting refused, no turn spent
    assert game.turn_count == turn_before
    assert is_stunned(game.player)
    game.cancel_targeting()
    assert game.turn_count == turn_before
    game.wait()  # Space is the recovery action
    assert not is_stunned(game.player)
    assert game.turn_count == turn_before + 1


def test_hero_stun_ticks_regen_and_poison_first():
    game = open_game()
    game.player.hp = 20
    apply_status(game.player, status_template("regeneration"))
    apply_status(game.player, status_template("poison"))
    apply_status(game.player, status_template("stun"))
    game.wait()
    assert game.player.hp == 21  # +2 regen, -1 poison, then stun consumed
    assert not is_stunned(game.player)


def test_stun_save_load_round_trip_and_old_save_defaults():
    game = open_game()
    goblin = fighter(position=(8, 5))
    game.enemies = [goblin]
    game.inventory["stun_bomb"] = 2
    apply_status(game.player, status_template("stun"))
    apply_status(goblin, status_template("stun"))
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert is_stunned(loaded.player)
    assert is_stunned(loaded.enemies[0])
    assert loaded.stun_bomb_count() == 2
    assert any("STUNNED" in line for line in loaded.hud_lines())
    # A 0.4.0 save has no skips_turn/stun_immunity/armor fields.
    data = copy.deepcopy(game.to_save_data())
    for fighter_data in [data["player"], *data["enemies"]]:
        fighter_data.pop("stun_immunity", None)
        fighter_data.pop("armor_bonus", None)
        fighter_data.pop("armor_key", None)
        fighter_data.pop("armor_name", None)
        for status in fighter_data["statuses"]:
            status.pop("skips_turn", None)
        if fighter_data["inflicts_status"]:
            fighter_data["inflicts_status"].pop("skips_turn", None)
    for item in data["items"]:
        item.pop("defense_bonus", None)
    loaded_old = Game.from_save_data(data)
    assert loaded_old.player.armor_bonus == 0
    assert loaded_old.player.stun_immunity == 0


def test_resolve_attack_applies_stun_only_to_survivor():
    cultist = fighter(
        name="Cultist", attack=7, inflicts_status=status_template("stun")
    )
    hero = fighter(name="Hero", hp=40, max_hp=40, defense=2)
    message = resolve_attack(cultist, hero)
    assert "is stunned" in message
    assert is_stunned(hero)
    frail = fighter(name="Frail", hp=3)
    resolve_attack(cultist, frail)
    assert not frail.is_alive
    assert not is_stunned(frail)
