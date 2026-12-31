"""Gamepad remapping: config section, conflict rules, dispatch.

The pad half of keybindings.json: the "gamepad" section maps pad
intents to button names/numbers with the keyboard table's
report-and-reject rules. All headless, same fake-event style as
test_gamepad.py.
"""

import json
import os
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.gamepad import (
    BUTTON_INTENTS,
    DEFAULT_PAD_BINDINGS,
    PAD_ACTIONS,
    GamepadIntent,
    GamepadState,
    apply_gamepad_overrides,
    invert_pad_bindings,
    pad_button_name,
    parse_pad_button,
)
from aetherfall.keybindings import (
    load_gamepad_bindings,
    load_keybindings,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    dispatch_gamepad_event,
    load_enemy_templates,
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


# -- defaults and parsing ------------------------------------------------------


def test_defaults_are_the_fixed_layout():
    assert DEFAULT_PAD_BINDINGS == {
        "confirm": 0,
        "cancel": 1,
        "target": 2,
        "bow": 5,
        "wait": 3,
        "inventory": 4,
        "potion": 8,
        "help": 6,
        "pause": 7,
    }
    # Inverting the defaults reproduces the 0.39.0 button table.
    assert invert_pad_bindings(DEFAULT_PAD_BINDINGS) == BUTTON_INTENTS
    assert set(PAD_ACTIONS) == set(DEFAULT_PAD_BINDINGS)
    bindings, errors = apply_gamepad_overrides({})
    assert bindings == DEFAULT_PAD_BINDINGS and errors == []


def test_parse_pad_button_forms():
    assert parse_pad_button("a") == 0
    assert parse_pad_button(" RB ") == 5
    assert parse_pad_button("left-bumper") == 4
    assert parse_pad_button("right shoulder") == 5
    assert parse_pad_button("menu") == 7
    assert parse_pad_button("select") == 6
    assert parse_pad_button("stick_click") == 8
    assert parse_pad_button("r3") == 9
    assert parse_pad_button(9) == 9
    assert parse_pad_button("12") == 12
    # Rejected, never a crash: booleans are not numbers here.
    assert parse_pad_button(True) is None
    assert parse_pad_button(2.5) is None
    assert parse_pad_button(16) is None
    assert parse_pad_button(-1) is None
    assert parse_pad_button("banana") is None
    assert parse_pad_button("") is None
    assert parse_pad_button(None) is None
    assert parse_pad_button([5]) is None
    assert pad_button_name(0) == "A"
    assert pad_button_name(12) == "Button 12"


# -- loading -------------------------------------------------------------------


def test_old_config_without_section_loads_defaults(tmp_path):
    config = tmp_path / "keybindings.json"
    config.write_text(json.dumps({"shoot": "z"}), encoding="utf-8")
    bindings, errors = load_gamepad_bindings(config)
    assert bindings == DEFAULT_PAD_BINDINGS and errors == []
    # A missing file is defaults too, with nothing to report.
    bindings, errors = load_gamepad_bindings(tmp_path / "nope.json")
    assert bindings == DEFAULT_PAD_BINDINGS and errors == []


def test_gamepad_section_is_not_a_keyboard_error(tmp_path):
    config = tmp_path / "keybindings.json"
    config.write_text(
        json.dumps({"shoot": "z", "gamepad": {"potion": "r3"}}),
        encoding="utf-8",
    )
    bindings, errors = load_keybindings(config)
    assert errors == []
    assert bindings["shoot"] == (pygame.K_z,)
    pad_bindings, pad_errors = load_gamepad_bindings(config)
    assert pad_errors == []
    assert pad_bindings["potion"] == 9
    assert pad_bindings["confirm"] == DEFAULT_PAD_BINDINGS["confirm"]


def test_broken_file_falls_back_with_error(tmp_path):
    config = tmp_path / "keybindings.json"
    config.write_text("{not json", encoding="utf-8")
    bindings, errors = load_gamepad_bindings(config)
    assert bindings == DEFAULT_PAD_BINDINGS
    assert len(errors) == 1 and "not valid JSON" in errors[0]


# -- override rules --------------------------------------------------------------


def test_rebind_applies_and_frees_the_old_button():
    # Target moves to R3 first (canonical order), freeing X for
    # potion — the keyboard table's freeing rule, on the pad.
    bindings, errors = apply_gamepad_overrides(
        {"target": "r3", "potion": "x"}
    )
    assert errors == []
    assert bindings["target"] == 9
    assert bindings["potion"] == 2
    assert bindings["confirm"] == 0


def test_conflict_with_a_default_is_rejected():
    # B belongs to cancel by default; confirm cannot steal it.
    bindings, errors = apply_gamepad_overrides({"confirm": "b"})
    assert bindings == DEFAULT_PAD_BINDINGS
    assert len(errors) == 1
    assert "duplicates" in errors[0] and "cancel" in errors[0]


def test_conflict_between_overrides_first_in_order_wins():
    # Potion precedes pause in PAD_ACTIONS, so potion keeps R3
    # and the pause override is rejected, keeping Start.
    bindings, errors = apply_gamepad_overrides(
        {"potion": "r3", "pause": "r3"}
    )
    assert bindings["potion"] == 9
    assert bindings["pause"] == DEFAULT_PAD_BINDINGS["pause"]
    assert len(errors) == 1 and "potion" in errors[0]


def test_corrupt_values_fall_back_per_intent():
    bindings, errors = apply_gamepad_overrides(
        {
            "confirm": "banana",  # unknown button name
            "cancel": 42.5,  # not an int
            "target": True,  # booleans are not buttons
            "wait": [3],  # one button per intent, not a list
            "fly": "a",  # unknown intent
            "potion": "r3",  # the one valid override still applies
        }
    )
    assert bindings["potion"] == 9
    for intent in ("confirm", "cancel", "target", "wait"):
        assert bindings[intent] == DEFAULT_PAD_BINDINGS[intent]
    assert len(errors) == 5
    assert any("fly" in error for error in errors)


def test_non_object_section_falls_back():
    bindings, errors = apply_gamepad_overrides("a")
    assert bindings == DEFAULT_PAD_BINDINGS
    assert len(errors) == 1


def test_result_is_always_a_bijection():
    # Whatever the config says, every intent ends up on exactly
    # one button, no button is shared, and confirm/cancel are
    # distinct — targeting can never share a button with firing.
    nasty = [
        {"confirm": "b", "cancel": "a"},
        {"confirm": 0, "cancel": 0, "target": 0, "bow": 0},
        {"target": "a", "bow": "a", "confirm": "a"},
        {"pause": "x", "target": "start", "confirm": "start"},
        {"wait": "nope", "help": -3, "potion": "999"},
    ]
    for section in nasty:
        bindings, _ = apply_gamepad_overrides(section)
        assert set(bindings) == set(PAD_ACTIONS)
        assert len(set(bindings.values())) == len(PAD_ACTIONS)
        assert bindings["confirm"] != bindings["cancel"]
        assert bindings["target"] != bindings["bow"]
        assert bindings["target"] != bindings["confirm"]


# -- dispatch through the remapped map -------------------------------------------


def test_state_uses_the_remapped_map():
    bindings, errors = apply_gamepad_overrides({"wait": "r3"})
    assert errors == []
    state = GamepadState(invert_pad_bindings(bindings))
    assert state.button_down(9) == GamepadIntent("wait")
    # Y is unbound now (nothing took it), never an error.
    assert state.button_down(3) is None
    # Untouched buttons keep their default intents.
    assert state.button_down(0) == GamepadIntent("confirm")


def test_rebound_button_dispatches_end_to_end():
    bindings, errors = apply_gamepad_overrides({"wait": "r3"})
    assert errors == []
    intents = invert_pad_bindings(bindings)
    game = Game(seed=42, gamepad_bindings=bindings)
    pads = {}
    # R3 now waits a turn; Y does nothing at all.
    game = dispatch_gamepad_event(button_event(3), game, pads, 0, intents)
    assert game.turn_count == 0
    game = dispatch_gamepad_event(button_event(9), game, pads, 0, intents)
    assert game.turn_count == 1


def open_game(**kwargs):
    """Game with the hero in open floor, floor fully explored."""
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


def test_rebound_target_still_selects_then_confirm_shoots():
    # Targeting stays explicit under a remap: the rebound target
    # button only selects (no arrow, no turn); confirm still fires.
    bindings, errors = apply_gamepad_overrides({"target": "r3"})
    assert errors == []
    intents = invert_pad_bindings(bindings)
    game = open_game(gamepad_bindings=bindings)
    enemy = make_enemy(
        game, (game.player.position[0] + 3, game.player.position[1])
    )
    assert enemy in game.bow_targets()
    arrows, hp = game.arrow_count(), enemy.hp
    pads = {}
    game = dispatch_gamepad_event(button_event(9), game, pads, 0, intents)
    assert game.targeting_mode and game.selected_target is enemy
    assert game.arrow_count() == arrows and enemy.hp == hp
    assert game.turn_count == 0
    game = dispatch_gamepad_event(button_event(0), game, pads, 0, intents)
    assert game.arrow_count() == arrows - 1 and enemy.hp < hp
    assert game.turn_count == 1 and not game.targeting_mode


def test_help_names_the_rebound_buttons():
    bindings, errors = apply_gamepad_overrides({"target": "r3"})
    assert errors == []
    text = "\n".join(Game(seed=42, gamepad_bindings=bindings).help_lines())
    assert "R3 target" in text
    assert "A confirm/descend, B cancel" in text
    # A default game still documents the classic layout.
    default_text = "\n".join(Game(seed=42).help_lines())
    assert "X target" in default_text
