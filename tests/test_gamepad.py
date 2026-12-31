"""Gamepad support: intents, repeat timing, dispatch, hotplug.

All headless: fake events are SimpleNamespace duck types with the
attributes dispatch_gamepad_event reads, and repeat timing uses a
fake clock, so no real pad (or SDL joystick) is involved.
"""

import os
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.gamepad import (
    BUTTON_INTENTS,
    REPEAT_DELAY_MS,
    REPEAT_INTERVAL_MS,
    GamepadIntent,
    GamepadState,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    dispatch_gamepad_event,
    handle_gamepad,
    handle_key,
    load_enemy_templates,
    open_gamepads,
    status_template,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


def button_event(button, instance_id=7):
    return SimpleNamespace(
        type=pygame.JOYBUTTONDOWN, button=button, instance_id=instance_id
    )


def hat_event(value, instance_id=7, hat=0):
    return SimpleNamespace(
        type=pygame.JOYHATMOTION, hat=hat, value=value,
        instance_id=instance_id,
    )


def axis_event(axis, value, instance_id=7):
    return SimpleNamespace(
        type=pygame.JOYAXISMOTION, axis=axis, value=value,
        instance_id=instance_id,
    )


# -- button mapping ----------------------------------------------------------


def test_button_mapping_covers_required_actions():
    state = GamepadState()
    # The console-standard arrangement mirrors the keyboard
    # contract: A=Enter, B=Esc, X=Tab, Y=Space, LB=I, Back=F1,
    # Start=the settings menu (the pad's pause).
    assert state.button_down(0) == GamepadIntent("confirm")
    assert state.button_down(1) == GamepadIntent("cancel")
    assert state.button_down(2) == GamepadIntent("target")
    assert state.button_down(3) == GamepadIntent("wait")
    assert state.button_down(4) == GamepadIntent("inventory")
    assert state.button_down(5) == GamepadIntent("bow")
    assert state.button_down(6) == GamepadIntent("help")
    assert state.button_down(7) == GamepadIntent("pause")
    assert state.button_down(8) == GamepadIntent("potion")
    # R3 is the fixed screenshot button (not a remappable intent);
    # buttons past it stay unmapped, never errors.
    assert state.button_down(9) == GamepadIntent("screenshot")
    assert state.button_down(99) is None
    assert set(BUTTON_INTENTS.values()) == {
        "confirm", "cancel", "target", "wait", "inventory",
        "bow", "help", "pause", "potion",
    }


# -- dpad / stick direction + repeat -----------------------------------------


def test_dpad_moves_immediately_and_repeats_after_delay():
    state = GamepadState()
    assert state.hat_motion((1, 0), 1000) == GamepadIntent("move", 1, 0)
    # Held: nothing until the initial delay, then steady repeats.
    assert state.poll(1000 + REPEAT_DELAY_MS - 1) is None
    assert state.poll(1000 + REPEAT_DELAY_MS) == GamepadIntent("move", 1, 0)
    assert state.poll(1000 + REPEAT_DELAY_MS + REPEAT_INTERVAL_MS - 1) is None
    assert state.poll(
        1000 + REPEAT_DELAY_MS + REPEAT_INTERVAL_MS
    ) == GamepadIntent("move", 1, 0)
    # Release stops repeats.
    assert state.hat_motion((0, 0), 5000) is None
    assert state.poll(9000) is None


def test_dpad_y_is_up_positive_and_direction_change_is_immediate():
    state = GamepadState()
    assert state.hat_motion((0, 1), 0) == GamepadIntent("move", 0, -1)
    assert state.hat_motion((0, -1), 50) == GamepadIntent("move", 0, 1)
    # Same direction reported again: no extra move, repeat timer kept.
    assert state.hat_motion((0, -1), 60) is None
    assert state.poll(50 + REPEAT_DELAY_MS) == GamepadIntent("move", 0, 1)


def test_dpad_diagonal_uses_most_recent_component():
    state = GamepadState()
    assert state.hat_motion((0, 1), 0) == GamepadIntent("move", 0, -1)
    # Adding right while holding up turns right.
    assert state.hat_motion((1, 1), 100) == GamepadIntent("move", 1, 0)
    # Releasing right falls back to the still-held up.
    assert state.hat_motion((0, 1), 200) == GamepadIntent("move", 0, -1)


def test_stick_deadzone_dominant_axis_and_release():
    state = GamepadState()
    assert state.axis_motion(0, 0.4, 0) is None  # inside deadzone
    assert state.axis_motion(0, 0.9, 10) == GamepadIntent("move", 1, 0)
    # Pushing down harder than right switches to vertical.
    assert state.axis_motion(1, 0.95, 20) == GamepadIntent("move", 0, 1)
    # Easing back inside the deadzone releases.
    assert state.axis_motion(1, 0.1, 30) == GamepadIntent("move", 1, 0)
    assert state.axis_motion(0, 0.0, 40) is None
    assert state.poll(5000) is None
    # Triggers / right stick never move the hero.
    assert state.axis_motion(2, 1.0, 50) is None
    assert state.axis_motion(5, -1.0, 50) is None


def test_dpad_wins_over_stick_and_reset_clears_held():
    state = GamepadState()
    assert state.axis_motion(0, -0.9, 0) == GamepadIntent("move", -1, 0)
    assert state.hat_motion((1, 0), 10) == GamepadIntent("move", 1, 0)
    # Stick wiggle while dpad held changes nothing.
    assert state.axis_motion(0, 0.9, 20) is None
    assert state.axis_motion(0, -0.9, 25) is None
    # Releasing the dpad falls back to the deflected stick.
    assert state.hat_motion((0, 0), 30) == GamepadIntent("move", -1, 0)
    state.reset()
    assert state.poll(10000) is None


def test_poll_never_bursts_after_long_frame():
    state = GamepadState()
    state.hat_motion((1, 0), 0)
    assert state.poll(60_000) == GamepadIntent("move", 1, 0)
    # Next repeat is a full interval after the late poll, not queued.
    assert state.poll(60_001) is None


# -- dispatch through game states ---------------------------------------------


def open_game(**kwargs):
    """Game with the hero in open floor and the floor fully explored.

    Same setup as the touch-controls tests: enemies/traps cleared
    so each test places exactly the actors it means to.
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


def test_menu_confirm_starts_and_other_buttons_wait():
    game = Game(seed=42, choosing_difficulty=True)
    pads = {}
    for button in (3, 2, 5, 8, 1):  # wait/target/bow/potion/cancel
        game = dispatch_gamepad_event(button_event(button), game, pads, 0)
        assert game.choosing_difficulty and game.turn_count == 0
    game = dispatch_gamepad_event(button_event(0), game, pads, 0)  # A
    assert not game.choosing_difficulty
    assert game.difficulty == "normal"
    assert game.turn_count == 0


def test_menu_overlays_open_and_close_without_soft_lock():
    game = Game(seed=42, choosing_difficulty=True)
    pads = {}
    game = dispatch_gamepad_event(button_event(6), game, pads, 0)  # Back
    assert game.overlay == "help" and game.choosing_difficulty
    # Move/wait presses wait while the overlay is open.
    game = dispatch_gamepad_event(hat_event((1, 0)), game, pads, 0)
    game = dispatch_gamepad_event(button_event(3), game, pads, 0)  # Y
    assert game.overlay == "help" and game.turn_count == 0
    game = dispatch_gamepad_event(button_event(4), game, pads, 0)  # LB switch
    assert game.overlay == "inventory"
    game = dispatch_gamepad_event(button_event(1), game, pads, 0)  # B close
    assert game.overlay is None and game.choosing_difficulty
    # Start opens the settings menu over run start, and closes it.
    game = dispatch_gamepad_event(button_event(7), game, pads, 0)
    assert game.overlay == "settings" and game.choosing_difficulty
    game = dispatch_gamepad_event(button_event(7), game, pads, 0)
    assert game.overlay is None and game.choosing_difficulty
    game = dispatch_gamepad_event(button_event(0), game, pads, 0)
    assert not game.choosing_difficulty


def test_seed_entry_confirm_and_cancel():
    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_s, game)
    handle_key(pygame.K_1, game)
    handle_key(pygame.K_2, game)
    game = handle_gamepad(GamepadIntent("cancel"), game)
    assert game.choosing_difficulty and not game.entering_seed
    handle_key(pygame.K_s, game)
    handle_key(pygame.K_1, game)
    handle_key(pygame.K_2, game)
    game = handle_gamepad(GamepadIntent("confirm"), game)
    # Like Enter in seed entry: seed set, menu still open for 1/2/3/A.
    assert game.seed == 12 and not game.entering_seed
    assert game.choosing_difficulty
    game = handle_gamepad(GamepadIntent("confirm"), game)
    assert not game.choosing_difficulty and game.seed == 12


def test_in_game_wait_potion_and_overlays():
    game = Game(seed=42)
    pads = {}
    game = dispatch_gamepad_event(button_event(3), game, pads, 0)  # Y
    assert game.turn_count == 1
    # Left-stick click drinks a potion when hurt and carrying one.
    game.player.hp = 10
    potions = game.potion_count()
    assert potions > 0
    game = dispatch_gamepad_event(button_event(8), game, pads, 0)
    assert game.player.hp > 10
    assert game.potion_count() == potions - 1
    # Overlays are free actions on the pad too.
    turns = game.turn_count
    game = dispatch_gamepad_event(button_event(4), game, pads, 0)  # LB
    assert game.overlay == "inventory" and game.turn_count == turns
    game = dispatch_gamepad_event(button_event(0), game, pads, 0)  # A closes
    assert game.overlay is None and game.turn_count == turns


def test_dpad_and_stick_move_the_hero():
    game = Game(seed=42)
    pads = {}
    start = game.player.position
    # Find a direction that is not a wall by trying the pad itself:
    # a bump into a wall spends no turn, a step does.
    for value in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        game = dispatch_gamepad_event(hat_event(value), game, pads, 0)
        game = dispatch_gamepad_event(hat_event((0, 0)), game, pads, 0)
        if game.player.position != start:
            break
    assert game.player.position != start
    assert game.turn_count == 1


def test_confirm_descends_and_bow_without_target_spends_nothing():
    game = Game(seed=42)
    # A away from the stairs: same message as Enter, no turn spent.
    game = handle_gamepad(GamepadIntent("confirm"), game)
    assert game.turn_count == 0
    assert any("no stairs here" in m for m in game.log)
    # On the stairs, A descends.
    game.player.position = game.stairs
    game = handle_gamepad(GamepadIntent("confirm"), game)
    assert game.level == 2
    # RB with no legal shot spends no arrow and no turn.
    arrows, turns = game.arrow_count(), game.turn_count
    game.enemies = []
    game = handle_gamepad(GamepadIntent("bow"), game)
    assert game.arrow_count() == arrows and game.turn_count == turns


def test_target_and_cancel_are_free():
    game = Game(seed=42)
    game.enemies = []
    game = handle_gamepad(GamepadIntent("target"), game)
    assert not game.targeting_mode and game.turn_count == 0
    game.targeting_mode = True
    game = handle_gamepad(GamepadIntent("cancel"), game)
    assert not game.targeting_mode and game.turn_count == 0


def test_pad_targeting_selects_then_confirm_shoots():
    game = open_game()
    enemy = make_enemy(
        game, (game.player.position[0] + 3, game.player.position[1])
    )
    assert enemy in game.bow_targets()
    arrows, hp = game.arrow_count(), enemy.hp
    # X only selects, like Tab: no arrow, no turn, no damage.
    game = handle_gamepad(GamepadIntent("target"), game)
    assert game.targeting_mode and game.selected_target is enemy
    assert game.arrow_count() == arrows and enemy.hp == hp
    assert game.turn_count == 0
    # B cancels targeting for free.
    game = handle_gamepad(GamepadIntent("cancel"), game)
    assert not game.targeting_mode and game.selected_target is None
    assert game.turn_count == 0
    # X again, then A confirms the shot at the selected target.
    game = handle_gamepad(GamepadIntent("target"), game)
    game = handle_gamepad(GamepadIntent("confirm"), game)
    assert game.arrow_count() == arrows - 1 and enemy.hp < hp
    assert game.turn_count == 1 and not game.targeting_mode


def test_start_is_the_pad_pause_menu():
    game = Game(seed=42)
    game = handle_gamepad(GamepadIntent("pause"), game)
    assert game.overlay == "settings" and game.turn_count == 0
    # Other pad input waits while the menu is open; Start closes it.
    game = handle_gamepad(GamepadIntent("move", 1, 0), game)
    assert game.overlay == "settings" and game.turn_count == 0
    game = handle_gamepad(GamepadIntent("pause"), game)
    assert game.overlay is None and game.turn_count == 0


# -- hotplug -------------------------------------------------------------------


def test_disconnect_drops_held_direction():
    game = Game(seed=42)
    pads = {}
    game = dispatch_gamepad_event(hat_event((1, 0)), game, pads, 0)
    assert 7 in pads
    removed = SimpleNamespace(type=pygame.JOYDEVICEREMOVED, instance_id=7)
    game = dispatch_gamepad_event(removed, game, pads, 100)
    assert pads == {}
    # Removing an unknown pad and non-joystick events are harmless.
    game = dispatch_gamepad_event(removed, game, pads, 100)
    other = SimpleNamespace(type=pygame.KEYDOWN, key=pygame.K_SPACE)
    turns = game.turn_count
    game = dispatch_gamepad_event(other, game, pads, 100)
    assert game.turn_count == turns


def test_connect_with_no_real_device_never_crashes():
    game = Game(seed=42)
    pads = {}
    added = SimpleNamespace(type=pygame.JOYDEVICEADDED, device_index=99)
    game = dispatch_gamepad_event(added, game, pads, 0)
    assert pads == {}  # no such device headless; ignored, no crash
    assert open_gamepads() == {}  # no pads attached in the test env


def test_two_pads_track_independently():
    game = Game(seed=42)
    pads = {}
    game = dispatch_gamepad_event(hat_event((1, 0), instance_id=1), game, pads, 0)
    game = dispatch_gamepad_event(hat_event((0, 1), instance_id=2), game, pads, 0)
    assert set(pads) == {1, 2}
    removed = SimpleNamespace(type=pygame.JOYDEVICEREMOVED, instance_id=1)
    game = dispatch_gamepad_event(removed, game, pads, 0)
    assert set(pads) == {2}
    # Pad 2's held direction still repeats on schedule.
    assert pads[2].poll(REPEAT_DELAY_MS) == GamepadIntent("move", 0, -1)


def test_help_documents_gamepad():
    text = "\n".join(Game(seed=42).help_lines())
    assert "Gamepad: dpad/stick move (hold to repeat);" in text
    assert "A confirm/descend, B cancel, X target, Y wait," in text
    assert "LB inventory, RB bow, Back help, Start menu," in text
    assert "L3 potion, R3 screenshot." in text
