"""Aether sprite companion: follow, zap, hint, toggle, save.

The sprite cannot die or block a tile, acts deterministically
(no RNG, visible/explored tiles only), and dismissing it makes
the run play exactly as without it. Its state is additive in
the run save; the on/off flag is a persisted front-end
preference like lighting.
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

pygame.init()
pygame.display.set_mode((64, 64))

from aetherfall.core.combat import Fighter
from aetherfall.core.companion import (
    COMPANION_GLYPH,
    COMPANION_NAME,
    ZAP_COOLDOWN,
    ZAP_DAMAGE,
    ZAP_RANGE,
    CompanionState,
    beside_hero,
    companion_from_dict,
    companion_to_dict,
    direction_name,
    follow_step,
    manhattan,
)
from aetherfall.core.items import Item
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.palette import (
    load_companion_preference,
    save_companion_preference,
    semantic_color,
)
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    SaveError,
    draw,
    handle_key,
    parse_cli_args,
)
from aetherfall.sprites import draw_companion


def open_game(**kwargs) -> Game:
    """A game on an empty all-floor board, fully visible."""
    game = Game(seed=42, **kwargs)
    game.grid = [[FLOOR] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    game.player.position = (10, 10)
    game.enemies = []
    game.items = []
    game.traps = []
    game.shrines = []
    game.doors = []
    game.pillars = set()
    game.decor = {}
    game.vault_tiles = set()
    game.visible = {
        (x, y) for x in range(GRID_WIDTH) for y in range(GRID_HEIGHT)
    }
    game.explored = set(game.visible)
    game.companion = CompanionState(position=(10, 9))
    return game


def enemy(position, *, hp=10, name="Cave Bat", key="cave_bat", speed=0):
    return Fighter(
        key=key, name=name, position=position, hp=hp, max_hp=hp,
        attack=1, defense=0, speed=speed, color=(150, 130, 200),
    )


def potion(position):
    return Item(
        key="health_potion", name="Health Potion", kind="potion",
        heal=15, position=position, color=(220, 80, 80),
    )


# -- pure follow / placement -------------------------------------------


def test_beside_hero_prefers_north_then_fixed_order():
    grid = [[FLOOR] * 5 for _ in range(5)]
    assert beside_hero(grid, (2, 2)) == (2, 1)
    grid[1][2] = WALL
    assert beside_hero(grid, (2, 2)) == (3, 2)
    walled = [[WALL] * 3 for _ in range(3)]
    walled[1][1] = FLOOR
    # Every neighbour is wall: it shares the hero's tile.
    assert beside_hero(walled, (1, 1)) == (1, 1)


def test_follow_stays_when_adjacent_and_steps_when_behind():
    grid = [[FLOOR] * 20 for _ in range(20)]
    assert follow_step(grid, (10, 9), (10, 10)) == (10, 9)
    assert follow_step(grid, (10, 10), (10, 10)) == (10, 10)
    stepped = follow_step(grid, (10, 5), (10, 10))
    assert manhattan(stepped, (10, 10)) == 4


def test_follow_reappears_beside_hero_when_far_or_cut_off():
    grid = [[FLOOR] * 30 for _ in range(30)]
    assert follow_step(grid, (0, 0), (20, 20)) == (20, 19)
    # A sealed pocket: no floor path, so it reappears.
    pocket = [[WALL] * 7 for _ in range(7)]
    for x in range(1, 6):
        pocket[3][x] = FLOOR
    pocket[1][1] = FLOOR
    assert manhattan(follow_step(pocket, (1, 1), (3, 3)), (3, 3)) <= 1


def test_direction_name_compass():
    assert direction_name((5, 5), (5, 5)) == "here"
    assert direction_name((5, 5), (5, 1)) == "north"
    assert direction_name((5, 5), (9, 9)) == "southeast"
    assert direction_name((5, 5), (1, 5)) == "west"


def test_state_dict_round_trip_and_validation():
    state = CompanionState(
        position=(3, 4), cooldown=2, hint_level=2, hint_position=(5, 5)
    )
    assert companion_from_dict(companion_to_dict(state)) == state
    assert companion_from_dict(
        {"position": [1, 1], "cooldown": 99}
    ).cooldown == ZAP_COOLDOWN  # clamped, forward compatible
    for bad in (
        None, [], {}, {"position": [1]}, {"position": ["a", 1]},
        {"position": [True, 1]}, {"position": [1, 1], "cooldown": -1},
        {"position": [1, 1], "cooldown": "x"},
        {"position": [1, 1], "hint_level": -1},
        {"position": [1, 1], "hint_position": [1]},
    ):
        with pytest.raises(ValueError):
            companion_from_dict(bad)


# -- zap ----------------------------------------------------------------


def test_zap_hits_nearest_visible_enemy_for_one_with_cooldown():
    game = open_game()
    near = enemy((10, 12), hp=10)
    far = enemy((10, 13), hp=10, name="Slime", key="slime")
    game.enemies = [far, near]
    game.wait()
    assert near.hp == 10 - ZAP_DAMAGE
    assert far.hp == 10
    assert game.companion.cooldown == ZAP_COOLDOWN
    assert any("zaps Cave Bat" in line for line in game.log)
    # Cooldown: no second zap until it ticks down.
    for _ in range(ZAP_COOLDOWN - 1):
        game.wait()
    assert near.hp == 10 - ZAP_DAMAGE
    game.wait()
    assert near.hp == 10 - 2 * ZAP_DAMAGE


def test_zap_range_and_visibility_limits():
    game = open_game()
    out_of_range = enemy((10, 9 + ZAP_RANGE + 1), hp=10)
    game.enemies = [out_of_range]
    game._companion_turn()
    assert out_of_range.hp == 10
    assert game.companion.cooldown == 0  # nothing spent
    hidden = enemy((10, 12), hp=10, name="Slime", key="slime")
    game.enemies = [hidden]
    game.visible.discard(hidden.position)
    game._companion_turn()
    assert hidden.hp == 10  # never reveals unseen enemies


def test_zap_tie_break_is_deterministic_not_spawn_order():
    results = []
    for order in (0, 1):
        game = open_game()
        a = enemy((9, 11), hp=10, name="Slime", key="slime")
        b = enemy((11, 11), hp=10, name="Cave Bat", key="cave_bat")
        game.enemies = [a, b] if order == 0 else [b, a]
        game._companion_turn()
        results.append((a.hp, b.hp))
    assert results[0] == results[1]


def test_zap_kill_credits_kill_counter_and_clears_floor():
    game = open_game()
    game.enemies = [enemy((10, 12), hp=1)]
    game.wait()
    assert game.enemies[0].hp == 0
    assert game.enemies_defeated == 1
    assert any("Floor cleared" in line for line in game.log)


def test_zap_ignores_defense():
    game = open_game()
    tank = enemy((10, 12), hp=10)
    tank.defense = 99
    game.enemies = [tank]
    game.wait()
    assert tank.hp == 9


# -- potion hint ----------------------------------------------------------


def test_hint_points_at_explored_potion_once_per_floor():
    game = open_game()
    game.items = [potion((14, 10))]
    game.wait()
    assert any("darts toward a Health Potion to the east" in line
               for line in game.log)
    assert game.companion.cooldown == ZAP_COOLDOWN
    for _ in range(ZAP_COOLDOWN):
        game.wait()
    hints = [line for line in game.log if "darts toward" in line]
    assert len(hints) == 1  # same tile never hinted twice


def test_hint_never_leaks_unexplored_potion():
    game = open_game()
    game.items = [potion((14, 10))]
    game.explored.discard((14, 10))
    game.visible.discard((14, 10))
    game.wait()
    assert not any("darts toward" in line for line in game.log)
    assert game.companion.cooldown == 0


def test_zap_takes_priority_over_hint():
    game = open_game()
    game.items = [potion((14, 10))]
    game.enemies = [enemy((10, 12), hp=10)]
    game.wait()
    assert any("sprite zaps" in line for line in game.log)
    assert not any("darts toward" in line for line in game.log)


# -- cannot die / block ---------------------------------------------------


def test_companion_tile_blocks_nothing():
    game = open_game()
    game.companion.position = (11, 10)
    game.player_move(1, 0)
    assert game.player.position == (11, 10)  # shares the tile
    # An enemy can move onto / through the sprite's tile too:
    # its position is never read by enemy movement.
    game2 = open_game()
    game2.companion.position = (12, 10)
    foe = enemy((13, 10), hp=50, speed=1)
    game2.enemies = [foe]
    game2.wait()
    assert foe.position != (13, 10)  # it advanced toward the hero


def test_companion_survives_everything_and_has_no_hp():
    game = open_game()
    game.enemies = [enemy((10, 11), hp=50)]
    for _ in range(5):
        game.wait()
    assert game.companion_enabled
    assert not hasattr(game.companion, "hp")


# -- toggle / preference / keys / CLI -------------------------------------


def test_toggle_is_free_persisted_and_dismissed_is_exact_noop(tmp_path):
    settings = tmp_path / "settings.json"
    game = open_game(palette_path=settings)
    game.enemies = [enemy((10, 12), hp=10)]
    turns = game.turn_count
    assert game.toggle_companion() is False
    assert game.turn_count == turns
    assert load_companion_preference(settings) is False
    game.wait()
    assert game.enemies[0].hp == 10  # no zap while dismissed
    assert not any("sprite zaps" in line for line in game.log)
    assert game.toggle_companion() is True
    assert load_companion_preference(settings) is True
    # Summoned beside the hero at once.
    assert manhattan(game.companion.position, game.player.position) <= 1


def test_preference_defaults_on_and_only_explicit_false_dismisses(tmp_path):
    settings = tmp_path / "settings.json"
    assert load_companion_preference(settings) is True
    settings.write_text(json.dumps({"palette": "default"}))
    assert load_companion_preference(settings) is True
    settings.write_text("not json")
    assert load_companion_preference(settings) is True
    assert save_companion_preference(False, settings)
    assert load_companion_preference(settings) is False
    # Other preferences survive the companion write.
    assert json.loads(settings.read_text())["companion"] is False


def test_default_key_menu_key_and_remap():
    assert DEFAULT_KEYBINDINGS["companion"] == (pygame.K_END,)
    menu = Game(seed=42, choosing_difficulty=True)
    menu = handle_key(pygame.K_END, menu)
    assert menu.companion_enabled is False
    assert any("Sprite: off (End toggles)" in line
               for line in menu.difficulty_menu_lines())
    game = open_game()
    game = handle_key(pygame.K_END, game)
    assert game.companion_enabled is False
    bindings, errors = apply_keybinding_overrides({"companion": "z"})
    assert errors == []
    game = open_game(keybindings=bindings)
    game = handle_key(pygame.K_END, game)
    assert game.companion_enabled is True  # old key inert in game
    game = handle_key(pygame.K_z, game)
    assert game.companion_enabled is False


def test_cli_flags():
    assert parse_cli_args([]).companion is None
    assert parse_cli_args(["--companion"]).companion is True
    assert parse_cli_args(["--no-companion"]).companion is False


def test_help_inventory_opening_log_advertise_companion():
    game = Game(seed=42)
    assert any("Aether sprite (@)" in line for line in game.help_lines())
    assert any("Aether sprite (@): zap ready (End toggles)" in line
               for line in game.inventory_lines())
    assert any("aether sprite companion on (End toggles" in line
               for line in game.log)
    off = Game(seed=42, companion=False)
    assert any("companion off" in line for line in off.log)
    assert any("dismissed" in line for line in off.inventory_lines())


# -- save / load ------------------------------------------------------------


def test_save_round_trip_additive_and_preference_not_saved():
    game = open_game(companion=False)
    game.companion = CompanionState(
        position=(12, 12), cooldown=3, hint_level=1,
        hint_position=(14, 10),
    )
    data = game.to_save_data()
    assert data["companion"] == {
        "position": [12, 12], "cooldown": 3,
        "hint_level": 1, "hint_position": [14, 10],
    }
    loaded = Game.from_save_data(data)
    assert loaded.companion == game.companion
    # On/off is front-end state: from_save defaults on, handle_key
    # reattaches the player's current choice.
    assert loaded.companion_enabled is True


def test_old_save_without_companion_loads_fresh_beside_hero():
    game = Game(seed=42)
    data = game.to_save_data()
    del data["companion"]
    loaded = Game.from_save_data(data)
    assert loaded.companion.cooldown == 0
    assert manhattan(
        loaded.companion.position, loaded.player.position
    ) <= 1


def test_corrupt_companion_save_rejected():
    game = Game(seed=42)
    for bad in (
        {"position": [0, 0]},  # wall/outside the floor
        {"position": [999, 999]},
        {"position": "x"},
        {"position": [game.player.position[0],
                      game.player.position[1]], "cooldown": -2},
        None,
    ):
        data = game.to_save_data()
        data["companion"] = bad
        with pytest.raises(SaveError):
            Game.from_save_data(data)


def test_generation_ignores_companion_state():
    plain = Game(seed=1234, companion=False)
    with_sprite = Game(seed=1234, companion=True)
    assert plain.grid == with_sprite.grid
    assert [e.position for e in plain.enemies] == [
        e.position for e in with_sprite.enemies
    ]
    assert [i.position for i in plain.items] == [
        i.position for i in with_sprite.items
    ]


def test_descend_repositions_sprite_and_clears_hint():
    game = Game(seed=42)
    game.companion.hint_level = game.level
    game.companion.hint_position = (1, 1)
    game.player.position = game.stairs
    game.descend()
    assert manhattan(
        game.companion.position, game.player.position
    ) <= 1
    assert game.companion.hint_position is None


# -- drawing ----------------------------------------------------------------


def _frame(game, *, renderer="sprites", now_ms=5_000):
    # An earlier suite test may have quit pygame; draw() flips the
    # display, so make sure a display and fonts exist.
    if not pygame.get_init():
        pygame.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((1056, 848))
    pygame.font.init()
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    draw(screen, game, pygame.font.SysFont(None, 20),
         renderer=renderer, now_ms=now_ms)
    return pygame.image.tobytes(screen, "RGB")


def test_draw_matrix_and_toggle_changes_frame():
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            on = Game(seed=42, palette=palette)
            off = Game(seed=42, palette=palette, companion=False)
            assert _frame(on, renderer=renderer) != _frame(
                off, renderer=renderer
            )
    # Reduced motion: static across time.
    still = Game(seed=42, reduced_motion=True)
    assert _frame(still, now_ms=1_000) == _frame(still, now_ms=9_000)


def test_draw_companion_direct_both_modes_palettes():
    pygame.font.init()  # an earlier suite test may have quit pygame
    screen = pygame.Surface((96, 96))
    font = pygame.font.SysFont(None, 20)
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            screen.fill((0, 0, 0))
            draw_companion(
                screen, (1, 1), font, tile=TILE_SIZE, mode=mode,
                palette=palette, now_ms=400,
            )
            colors = {
                screen.get_at((x, y))[:3]
                for x in range(96) for y in range(96)
            }
            assert semantic_color(palette, "companion") in colors


def test_glyph_is_distinct_from_traps_items_and_hero():
    from pathlib import Path

    from aetherfall.sprites import _ITEM_GLYPHS

    assert COMPANION_GLYPH == "@"
    assert COMPANION_GLYPH not in _ITEM_GLYPHS.values()
    assert COMPANION_NAME == "Aether Sprite"
    traps = json.loads(
        (Path(__file__).parents[1] / "data" / "traps.json").read_text()
    )
    assert COMPANION_GLYPH not in {
        trap["glyph"] for trap in traps.values()
    }
