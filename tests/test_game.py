"""Headless tests for game flow (no display needed: Game never opens one)."""

from aetherfall.main import Game


def test_new_game_starts_on_level_one_with_potion():
    game = Game(seed=42)
    assert game.level == 1
    assert game.player.is_alive
    assert game.potion_count() == 1
    assert game.enemies
    assert game.player.position in game.visible


def test_descend_requires_stairs():
    game = Game(seed=42)
    game.descend()
    assert game.level == 1


def test_descend_advances_level_and_scales_enemies():
    game = Game(seed=42)
    level_one_max_hp = max(e.max_hp for e in game.enemies)
    game.player.position = game.stairs
    game.player.hp = 20
    game.descend()
    assert game.level == 2
    assert game.player.hp == 23  # +3 HP on descent (0.13.0 Normal)
    assert game.player.position == game.rooms[0].center
    # Same seed family, deeper level: enemies are at least as tough.
    game.player.position = game.stairs
    game.descend()
    game.player.position = game.stairs
    game.descend()
    assert game.level == 4
    assert max(e.max_hp for e in game.enemies) > level_one_max_hp


def test_pickup_and_drink_potion():
    game = Game(seed=42)
    assert game.items
    game.player.position = game.items[0].position
    game._pick_up_items()
    assert game.potion_count() == 2
    game.player.hp = 10
    game.use_potion()
    assert game.player.hp == 25
    assert game.potion_count() == 1


def test_explored_tiles_are_remembered():
    game = Game(seed=42)
    start_visible = set(game.visible)
    assert start_visible <= game.explored
    # Move somewhere walkable and confirm explored only grows.
    for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
        game.player_move(dx, dy)
    assert start_visible <= game.explored
