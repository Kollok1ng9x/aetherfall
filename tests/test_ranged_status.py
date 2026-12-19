"""Tests for ranged geometry, poison status, and their game integration."""

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.ranged import can_ranged_attack, has_line_of_sight
from aetherfall.core.status import (
    StatusEffect,
    apply_status,
    cure_status,
    get_status,
    tick_statuses,
)
from aetherfall.main import Game


def open_grid(width=15, height=11):
    return [[FLOOR] * width for _ in range(height)]


def fighter(name="Goblin", hp=20, attack=4, defense=0, position=(8, 5), **kwargs):
    return Fighter(
        name=name,
        hp=hp,
        max_hp=hp,
        attack=attack,
        defense=defense,
        speed=10,
        position=position,
        **kwargs,
    )


def poison():
    return StatusEffect(key="poison", name="Poison", damage_per_turn=1,
                        turns_remaining=3)


def arena_game():
    """A Game on an empty floor so combat geometry is exact."""
    game = Game(seed=42)
    game.grid = open_grid()
    game.player.position = (2, 5)
    game.enemies = []
    game.items = []
    game.stairs = (14, 10)
    game._update_fov()
    return game


# -- line of sight / range ------------------------------------------------


def test_line_of_sight_straight_and_diagonal():
    grid = open_grid()
    assert has_line_of_sight(grid, (2, 5), (8, 5))
    assert has_line_of_sight(grid, (2, 2), (8, 8))
    grid[5][5] = WALL
    assert not has_line_of_sight(grid, (2, 5), (8, 5))
    assert not has_line_of_sight(grid, (2, 2), (8, 8))  # crosses (5, 5)
    assert has_line_of_sight(grid, (2, 10), (7, 5))  # offset diagonal clear


def test_arrows_cannot_slip_through_wall_corner():
    grid = open_grid()
    grid[4][5] = WALL
    grid[5][4] = WALL
    # Diagonal shot through the corner shared by both walls is blocked.
    assert not has_line_of_sight(grid, (4, 4), (6, 6))


def test_ranged_attack_range_rules():
    grid = open_grid()
    assert can_ranged_attack(grid, (2, 5), (8, 5), max_range=6)  # exactly 6
    assert not can_ranged_attack(grid, (2, 5), (9, 5), max_range=6)  # too far
    assert not can_ranged_attack(grid, (2, 5), (3, 5), max_range=6)  # adjacent
    assert not can_ranged_attack(grid, (2, 5), (2, 5), max_range=6)  # same tile


# -- status effects --------------------------------------------------------


def test_poison_ticks_for_its_duration_then_expires():
    hero = fighter(name="Hero", hp=20)
    message = apply_status(hero, poison())
    assert "poisoned" in message
    for expected_hp in (19, 18, 17):
        tick_statuses(hero)
        assert hero.hp == expected_hp
    assert get_status(hero, "poison") is None
    assert tick_statuses(hero) == []
    assert hero.hp == 17


def test_reapplying_poison_refreshes_instead_of_stacking():
    hero = fighter(name="Hero", hp=20)
    apply_status(hero, poison())
    tick_statuses(hero)
    tick_statuses(hero)
    assert get_status(hero, "poison").turns_remaining == 1
    apply_status(hero, poison())
    assert len(hero.statuses) == 1
    assert get_status(hero, "poison").turns_remaining == 3


def test_poison_can_kill_and_cure_removes_it():
    hero = fighter(name="Hero", hp=2)
    apply_status(hero, poison())
    tick_statuses(hero)
    assert hero.hp == 1
    messages = tick_statuses(hero)
    assert not hero.is_alive
    assert any("succumbs" in message for message in messages)

    other = fighter(name="Hero", hp=20)
    apply_status(other, poison())
    assert cure_status(other, "poison")
    assert not cure_status(other, "poison")
    assert tick_statuses(other) == []
    assert other.hp == 20


def test_status_not_applied_to_defeated_defender():
    attacker = fighter(name="Slime", attack=50, inflicts_status=poison())
    defender = fighter(name="Hero", hp=10)
    resolve_attack(attacker, defender)
    assert not defender.is_alive
    assert defender.statuses == []


# -- hero bow --------------------------------------------------------------


def test_hero_shoot_consumes_arrow_poisons_and_costs_turn():
    game = arena_game()
    target = fighter(position=(7, 5), hp=20)
    game.enemies = [target]
    game._update_fov()
    arrows_before = game.arrow_count()
    game.shoot()
    assert game.arrow_count() == arrows_before - 1
    assert game.turn_count == 1
    # Bow damage 5, then poison ticks for 1 at the start of its turn.
    assert target.hp == 14
    assert get_status(target, "poison").turns_remaining == 2


def test_failed_shot_spends_no_arrow_or_turn():
    game = arena_game()
    game.enemies = [fighter(position=(13, 5))]  # beyond bow range / sight
    game._update_fov()
    arrows_before = game.arrow_count()
    game.shoot()
    assert game.arrow_count() == arrows_before
    assert game.turn_count == 0

    game.enemies = [fighter(position=(7, 5))]
    game._update_fov()
    game.inventory["arrows"] = 0
    game.shoot()
    assert game.turn_count == 0
    assert any("out of arrows" in message for message in game.log)


def test_shot_blocked_by_wall():
    game = arena_game()
    game.grid[5][5] = WALL
    target = fighter(position=(7, 5))
    game.enemies = [target]
    game._update_fov()
    game.shoot()
    assert target.hp == target.max_hp
    assert game.turn_count == 0


# -- skeleton archer telegraph ---------------------------------------------


def archer(position=(7, 5)):
    return fighter(
        name="Skeleton Archer", hp=12, attack=6, defense=1,
        position=position, key="skeleton_archer",
        ranged_range=6, ranged_attack=6,
    )


def test_archer_aims_one_turn_then_fires():
    game = arena_game()
    enemy = archer()
    game.enemies = [enemy]
    hp_before = game.player.hp
    game.wait()
    assert enemy.aiming
    assert game.player.hp == hp_before  # telegraph turn: no damage yet
    assert any("takes aim" in message for message in game.log)
    game.wait()
    assert not enemy.aiming
    assert game.player.hp == hp_before - 4  # ranged 6 - hero defense 2


def test_breaking_line_of_sight_cancels_aimed_shot():
    game = arena_game()
    enemy = archer()
    game.enemies = [enemy]
    game.wait()
    assert enemy.aiming
    game.grid[5][5] = WALL  # hero ducks behind a wall
    hp_before = game.player.hp
    game.wait()
    assert game.player.hp == hp_before
    assert not enemy.aiming


def test_adjacent_archer_uses_melee_not_bow():
    game = arena_game()
    enemy = archer(position=(3, 5))
    game.enemies = [enemy]
    hp_before = game.player.hp
    game.wait()
    assert not enemy.aiming
    assert game.player.hp == hp_before - 4  # melee 6 - defense 2


# -- poison in the game loop ------------------------------------------------


def test_slime_poisons_hero_and_potion_cures():
    game = arena_game()
    slime = fighter(
        name="Slime", hp=14, attack=3, defense=1, position=(3, 5),
        key="slime", inflicts_status=poison(),
    )
    game.enemies = [slime]
    game.wait()
    assert get_status(game.player, "poison") is not None
    hp_after_bite = game.player.hp
    game.enemies = []  # isolate the cure from further bites
    game.use_potion()
    assert get_status(game.player, "poison") is None
    assert game.player.hp > hp_after_bite
    assert any("cures the poison" in message for message in game.log)


def test_hero_poison_ticks_after_action_and_can_kill():
    game = arena_game()
    game.player.hp = 1
    apply_status(game.player, poison())
    game.wait()
    assert not game.player.is_alive
    assert any("fallen" in message for message in game.log)


def test_arrow_pickup_adds_bundle_amount():
    game = arena_game()
    from aetherfall.core.items import item_from_template
    from aetherfall.main import load_item_templates

    templates = load_item_templates()
    game.items = [
        item_from_template("arrows", templates["arrows"], game.player.position)
    ]
    before = game.arrow_count()
    game._pick_up_items()
    assert game.arrow_count() == before + templates["arrows"]["amount"]
    assert game.potion_count() == 1  # arrows/bow are not potions
