"""Touch/mouse controls: tap-to-move/attack/inspect + buttons.

Pointer play must mirror keyboard rules exactly: same turns spent,
explored-floor-only pathing (no layout leak), free inspect/overlay
close, and auto-walk interrupts when new danger appears.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.menu import menu_layout, row_rect, text_max_width, wrap_line
from aetherfall.core.touch import (
    BUTTON_ACTIONS,
    button_at,
    button_layout,
    enemy_click_action,
    explored_path,
    tile_at_pixel,
)
from aetherfall.core.traps import Trap
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    load_enemy_templates,
    status_template,
)

BOARD_W = GRID_WIDTH * TILE_SIZE
BOARD_H = GRID_HEIGHT * TILE_SIZE


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((BOARD_W, BOARD_H + HUD_HEIGHT))
    yield
    # No pygame.quit(): later modules rely on the display mode.


def pixel(tile):
    return tile[0] * TILE_SIZE + TILE_SIZE // 2, tile[1] * TILE_SIZE + 12


def open_game(**kwargs):
    """Game with the hero in open floor and the floor fully explored.

    Enemies/traps are cleared so each test places exactly the
    actors it means to; explored=all floor is the state a player
    who has walked the floor would legitimately have.
    """
    game = Game(seed=42, **kwargs)
    game.enemies = []
    game.traps = []
    game.doors = []
    for y in range(1, GRID_HEIGHT - 1):
        for x in range(1, GRID_WIDTH - 1):
            if all(
                game.grid[y + dy][x + dx] == 0
                for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1),
                               (2, 0), (3, 0), (4, 0))
            ):
                game.player.position = (x, y)
                game.explored = {
                    (tx, ty)
                    for ty, row in enumerate(game.grid)
                    for tx, tile in enumerate(row)
                    if tile == 0
                }
                game._update_fov()
                return game
    raise AssertionError("no open tile found")


def make_enemy(game, position, hp=30):
    template = load_enemy_templates()["goblin_skirmisher"]
    enemy = Fighter(
        name=template["name"],
        hp=hp,
        max_hp=hp,
        attack=template["attack"],
        defense=template["defense"],
        speed=template["speed"],
        position=position,
        color=tuple(template["color"]),
        key="goblin_skirmisher",
        inflicts_status=status_template(template.get("status_on_hit")),
    )
    game.enemies = [enemy]
    game.visible.add(position)
    return enemy


def button_center(action):
    for button in button_layout(BOARD_W, BOARD_H):
        if button.action == action:
            left, top, width, height = button.rect
            return left + width // 2, top + height // 2
    raise AssertionError(action)


# -- pure geometry / pathing -------------------------------------------------


def test_tile_at_pixel_board_only():
    assert tile_at_pixel(0, 0, tile_size=24, grid_width=44, grid_height=28) == (0, 0)
    assert tile_at_pixel(1055, 671, tile_size=24, grid_width=44, grid_height=28) == (43, 27)
    # HUD and off-window pixels are not board tiles.
    assert tile_at_pixel(100, 672, tile_size=24, grid_width=44, grid_height=28) is None
    assert tile_at_pixel(-1, 10, tile_size=24, grid_width=44, grid_height=28) is None
    assert tile_at_pixel(1056, 10, tile_size=24, grid_width=44, grid_height=28) is None


def test_button_layout_inside_board_and_hit_tested():
    buttons = button_layout(BOARD_W, BOARD_H)
    assert [b.action for b in buttons] == list(BUTTON_ACTIONS)
    for button in buttons:
        left, top, width, height = button.rect
        assert 0 <= left and left + width <= BOARD_W
        assert 0 <= top and top + height <= BOARD_H
        assert width >= 44 and height >= 36  # finger-sized
        assert button_at(
            left + width // 2, top + height // 2,
            board_width=BOARD_W, board_height=BOARD_H,
        ) == button.action
    assert button_at(4, 4, board_width=BOARD_W, board_height=BOARD_H) is None


def test_explored_path_never_routes_through_unexplored():
    floor = {(x, 0) for x in range(6)}
    explored = {(0, 0), (1, 0), (2, 0)}
    # Goal unexplored: no path, even though floor connects.
    assert explored_path(
        (0, 0), (5, 0), explored=explored, walkable=floor
    ) == []
    # Explored goal behind an unexplored gap: still no path.
    assert explored_path(
        (0, 0), (2, 0), explored={(0, 0), (2, 0)}, walkable=floor
    ) == []
    assert explored_path(
        (0, 0), (2, 0), explored=explored, walkable=floor
    ) == [(0, 0), (1, 0), (2, 0)]


def test_explored_path_routes_around_blocked_and_approaches_blocked_goal():
    floor = {(x, y) for x in range(4) for y in range(3)}
    path = explored_path(
        (0, 1), (3, 1), explored=floor, walkable=floor,
        blocked={(1, 1), (2, 1)},
    )
    assert path[0] == (0, 1) and path[-1] == (3, 1)
    assert (1, 1) not in path and (2, 1) not in path
    # Blocked goal (an enemy): end beside it, never on it.
    path = explored_path(
        (0, 1), (3, 1), explored=floor, walkable=floor, blocked={(3, 1)}
    )
    assert path[-1] in {(2, 1), (3, 0), (3, 2)}


# -- tap to move --------------------------------------------------------------


def test_tap_adjacent_floor_walks_one_turn():
    game = open_game()
    start = game.player.position
    target = (start[0] + 1, start[1])
    assert game.handle_pointer(*pixel(target))
    assert game.touch_path == [target]
    assert game.turn_count == 0  # queued, not yet stepped
    assert game.advance_touch_path(0)
    assert game.player.position == target
    assert game.turn_count == 1
    assert game.touch_path == []


def test_click_to_move_multi_step_respects_interval():
    game = open_game()
    start = game.player.position
    target = (start[0] + 3, start[1])
    assert game.handle_pointer(*pixel(target))
    assert game.advance_touch_path(1000)
    assert not game.advance_touch_path(1001)  # too soon for step 2
    assert game.advance_touch_path(1200)
    assert game.advance_touch_path(1400)
    assert game.player.position == target
    assert game.turn_count == 3


def test_tap_unexplored_wall_and_hud_spend_nothing():
    game = Game(seed=42)
    game.enemies = []
    unexplored = next(
        (x, y)
        for y, row in enumerate(game.grid)
        for x, tile in enumerate(row)
        if tile == 0 and (x, y) not in game.explored
    )
    log_before = list(game.log)
    assert not game.handle_pointer(*pixel(unexplored))
    assert not game.handle_pointer(*pixel((0, 0)))  # border wall
    assert not game.handle_pointer(100, BOARD_H + 40)  # HUD
    assert game.turn_count == 0
    assert game.log == log_before
    assert game.touch_path == []


def test_tap_own_tile_waits_and_cancels_walk_first():
    game = open_game()
    game.companion_enabled = False  # log tail is the wait line
    assert game.handle_pointer(*pixel(game.player.position))
    assert game.turn_count == 1
    assert "You wait." in game.log[-1]
    target = (game.player.position[0] + 2, game.player.position[1])
    assert game.handle_pointer(*pixel(target))
    assert game.touch_path
    assert game.handle_pointer(*pixel(game.player.position))
    assert game.touch_path == []
    assert game.turn_count == 1  # cancelling is free


def test_keyboard_input_cancels_queued_walk():
    game = open_game()
    target = (game.player.position[0] + 3, game.player.position[1])
    assert game.handle_pointer(*pixel(target))
    handle_key(pygame.K_SPACE, game)
    assert game.touch_path == []
    assert game.turn_count == 1  # the wait, not a walk step


def test_auto_walk_stops_when_new_enemy_seen():
    game = open_game()
    target = (game.player.position[0] + 3, game.player.position[1])
    assert game.handle_pointer(*pixel(target))
    make_enemy(game, (game.player.position[0] + 2, game.player.position[1] - 1))
    assert not game.advance_touch_path(0)
    assert game.touch_path == []
    assert game.turn_count == 0
    assert any("in sight" in line for line in game.log)


def test_auto_walk_stops_after_trap_damage():
    game = open_game()
    start = game.player.position
    step = (start[0] + 1, start[1])
    game.traps = [
        Trap(key="spike_trap", name="Spike Trap", position=step, damage=3)
    ]
    assert game.handle_pointer(*pixel((start[0] + 3, start[1])))
    hp_before = game.player.hp
    assert game.advance_touch_path(0)
    assert game.player.hp < hp_before
    assert game.touch_path == []


def test_revealed_trap_is_routed_around():
    game = open_game()
    start = game.player.position
    game.traps = [
        Trap(
            key="spike_trap", name="Spike Trap",
            position=(start[0] + 1, start[1]), damage=3, revealed=True,
        )
    ]
    assert game.handle_pointer(*pixel((start[0] + 2, start[1])))
    assert (start[0] + 1, start[1]) not in game.touch_path


# -- tap enemy: attack / shoot / inspect --------------------------------------


def test_tap_adjacent_enemy_bump_attacks():
    game = open_game()
    enemy = make_enemy(
        game, (game.player.position[0] + 1, game.player.position[1])
    )
    hp_before = enemy.hp
    assert game.handle_pointer(*pixel(enemy.position))
    assert enemy.hp < hp_before
    assert game.turn_count == 1
    assert game.touch_path == []


def test_enemy_click_action_mapping():
    # Adjacency always bump-attacks, even for a legal bow target.
    assert (
        enemy_click_action(
            adjacent=True,
            in_bow_targets=True,
            targeting=True,
            already_selected=True,
        )
        == "bump_attack"
    )
    # First click on a legal bow target only selects it.
    assert (
        enemy_click_action(
            adjacent=False,
            in_bow_targets=True,
            targeting=False,
            already_selected=False,
        )
        == "select_target"
    )
    # Targeting a different enemy switches the selection.
    assert (
        enemy_click_action(
            adjacent=False,
            in_bow_targets=True,
            targeting=True,
            already_selected=False,
        )
        == "select_target"
    )
    # Only a click on the already-selected target confirms.
    assert (
        enemy_click_action(
            adjacent=False,
            in_bow_targets=True,
            targeting=True,
            already_selected=True,
        )
        == "confirm_shot"
    )
    # No legal shot (no bow/arrows/range): walk up and attack.
    assert (
        enemy_click_action(
            adjacent=False,
            in_bow_targets=False,
            targeting=True,
            already_selected=True,
        )
        == "walk_to_attack"
    )


def test_tap_enemy_in_bow_range_selects_target_without_shooting():
    game = open_game()
    enemy = make_enemy(
        game, (game.player.position[0] + 3, game.player.position[1])
    )
    assert enemy in game.bow_targets()
    arrows_before = game.arrow_count()
    hp_before = enemy.hp
    assert game.handle_pointer(*pixel(enemy.position))
    # Selecting is free, like Tab: no arrow, no turn, no damage.
    assert game.targeting_mode
    assert game.selected_target is enemy
    assert game.arrow_count() == arrows_before
    assert enemy.hp == hp_before
    assert game.turn_count == 0


def test_second_tap_on_selected_target_shoots_it():
    game = open_game()
    enemy = make_enemy(
        game, (game.player.position[0] + 3, game.player.position[1])
    )
    assert game.handle_pointer(*pixel(enemy.position))
    arrows_before = game.arrow_count()
    hp_before = enemy.hp
    assert game.handle_pointer(*pixel(enemy.position))
    assert game.arrow_count() == arrows_before - 1
    assert enemy.hp < hp_before
    assert game.turn_count == 1
    assert not game.targeting_mode


def test_tap_other_enemy_while_targeting_switches_selection():
    game = open_game()
    first = make_enemy(
        game, (game.player.position[0] + 3, game.player.position[1])
    )
    second = make_enemy(
        game, (game.player.position[0], game.player.position[1] + 3)
    )
    game.enemies = [first, second]
    assert first in game.bow_targets()
    assert second in game.bow_targets()
    arrows_before = game.arrow_count()
    assert game.handle_pointer(*pixel(first.position))
    assert game.selected_target is first
    assert game.handle_pointer(*pixel(second.position))
    assert game.targeting_mode
    assert game.selected_target is second
    assert game.arrow_count() == arrows_before
    assert game.turn_count == 0


def test_mouse_selected_target_cancels_like_keyboard():
    game = open_game()
    enemy = make_enemy(
        game, (game.player.position[0] + 3, game.player.position[1])
    )
    assert game.handle_pointer(*pixel(enemy.position))
    assert game.targeting_mode
    arrows_before = game.arrow_count()
    assert game.cancel_targeting()
    assert not game.targeting_mode
    assert game.selected_target is None
    assert game.arrow_count() == arrows_before
    assert game.turn_count == 0


def test_tap_far_enemy_without_arrows_walks_up_and_attacks(monkeypatch):
    game = open_game()
    game.inventory["arrows"] = 0
    enemy = make_enemy(
        game, (game.player.position[0] + 3, game.player.position[1])
    )
    # Isolate the walk from enemy movement; arrival attack is the
    # behavior under test.
    monkeypatch.setattr(game, "_enemy_turns", lambda: None)
    hp_before = enemy.hp
    assert game.handle_pointer(*pixel(enemy.position))
    assert game.touch_path
    now = 0
    while game.touch_path:
        assert game.advance_touch_path(now)
        now += 200
    assert enemy.hp < hp_before


def test_right_tap_enemy_inspects_for_free():
    game = open_game()
    enemy = make_enemy(
        game, (game.player.position[0] + 2, game.player.position[1])
    )
    assert game.handle_pointer(*pixel(enemy.position), button=3)
    assert game.overlay == "inspect"
    assert game.inspected is enemy
    assert game.turn_count == 0
    # Any tap closes the overlay, free.
    assert game.handle_pointer(10, 10)
    assert game.overlay is None
    assert game.turn_count == 0


def test_tap_unseen_enemy_tile_does_not_reveal_it():
    game = Game(seed=42)
    unseen = next(
        enemy for enemy in game.enemies
        if enemy.position not in game.visible
    )
    assert not game.handle_pointer(*pixel(unseen.position))
    assert game.turn_count == 0
    assert game.overlay is None


# -- on-screen buttons ----------------------------------------------------------


def test_potion_and_wait_buttons_spend_turns_like_keys():
    game = open_game()
    game.player.hp = game.player.max_hp - 10
    potions_before = game.potion_count()
    assert game.handle_pointer(*button_center("potion"))
    assert game.potion_count() == potions_before - 1
    assert game.player.hp > game.player.max_hp - 10
    assert game.turn_count == 1
    assert game.handle_pointer(*button_center("wait"))
    assert game.turn_count == 2


def test_bow_button_without_target_spends_nothing():
    game = open_game()
    assert game.handle_pointer(*button_center("bow"))
    assert game.turn_count == 0
    assert any("no enemy in bow range" in line.lower() for line in game.log)


def test_inspect_button_opens_overlay_free():
    game = open_game()
    make_enemy(game, (game.player.position[0] + 2, game.player.position[1]))
    assert game.handle_pointer(*button_center("inspect"))
    assert game.overlay == "inspect"
    assert game.turn_count == 0


def test_descend_button_only_on_stairs():
    game = open_game()
    assert game.handle_pointer(*button_center("descend"))
    assert game.level == 1
    assert game.turn_count == 0
    game.player.position = game.stairs
    game.explored.add(game.stairs)
    assert game.handle_pointer(*button_center("descend"))
    assert game.level == 2
    assert game.touch_path == []


def test_button_states_carry_counts_and_enabled_flags():
    game = open_game()
    states = {action: (label, enabled)
              for action, label, enabled in game.touch_button_states()}
    assert states["potion"] == (f"Potion {game.potion_count()}", True)
    assert states["bow"][0] == f"Bow {game.arrow_count()}"
    assert states["bow"][1] is False  # no target in sight
    assert states["descend"][1] is False  # not on the stairs
    assert states["wait"][1] is True


# -- menu taps ------------------------------------------------------------------


def menu_row_center(game, line_index):
    lines = game.difficulty_menu_lines()
    class_start = 2 + (1 if game.seed_message else 0)
    selected = class_start + ["wanderer", "warden", "pyromancer"].index(
        game.hero_class
    )
    font = pygame.font.SysFont(None, 24 if game.large_text else 20,
                               bold=game.large_text)
    bold = pygame.font.SysFont(None, 24 if game.large_text else 20, bold=True)
    visual, spans = [], {}
    for index, line in enumerate(lines):
        row_font = bold if index in (0, selected) else font
        rows = wrap_line(line, text_max_width(game.large_text),
                         lambda s, f=row_font: f.size(s)[0])
        spans[index] = len(rows)
        visual.extend([index] * len(rows))
    layout = menu_layout(BOARD_W, BOARD_H, len(visual),
                         large_text=game.large_text)
    start = visual.index(line_index)
    rect = row_rect(layout, start, spans[line_index])
    return rect[0] + rect[2] // 2, rect[1] + rect[3] // 2


@pytest.mark.parametrize("large_text", [False, True])
def test_menu_taps_pick_class_then_difficulty(large_text):
    game = Game(seed=42, choosing_difficulty=True, large_text=large_text)
    class_start = 2 + (1 if game.seed_message else 0)
    assert game.handle_pointer(*menu_row_center(game, class_start + 1))
    assert game.hero_class == "warden"
    assert game.choosing_difficulty  # menu stays open for difficulty
    difficulty_start = class_start + 5  # five classes since Stormcaller
    assert game.handle_pointer(*menu_row_center(game, difficulty_start + 1))
    assert not game.choosing_difficulty
    assert game.difficulty == "normal"


def test_menu_tap_elsewhere_does_nothing():
    game = Game(seed=42, choosing_difficulty=True)
    assert not game.handle_pointer(4, 4)
    assert game.choosing_difficulty


# -- state hygiene / rendering ---------------------------------------------------


def test_touch_path_is_transient_across_save_load():
    game = open_game()
    target = (game.player.position[0] + 2, game.player.position[1])
    assert game.handle_pointer(*pixel(target))
    loaded = Game.from_save_data(game.to_save_data())
    assert loaded.touch_path == []
    assert loaded.touch_destination is None
    assert loaded.player.position == game.player.position


def test_help_advertises_touch_and_fits():
    game = open_game()
    assert any("Tap/click" in line for line in game.help_lines())


@pytest.mark.parametrize("renderer", ["sprites", "shapes"])
@pytest.mark.parametrize("palette", ["default", "colorblind", "high_contrast"])
@pytest.mark.parametrize("large_text", [False, True])
def test_draw_buttons_and_route(renderer, palette, large_text):
    game = open_game(large_text=large_text)
    target = (game.player.position[0] + 3, game.player.position[1])
    assert game.handle_pointer(*pixel(target))
    screen = pygame.display.get_surface()
    draw(screen, game, pygame.font.SysFont(None, 20),
         renderer=renderer, palette=palette)
    # Button chips are drawn: the wait chip center is not board bg.
    x, y = button_center("wait")
    assert screen.get_at((x, y))[:3] != (12, 12, 20)
