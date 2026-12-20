"""Remappable controls (#10): defaults, overrides, errors, dispatch."""

import json

import pygame
import pytest

from aetherfall.keybindings import (
    ACTIONS,
    DEFAULT_KEYBINDINGS,
    action_for_key,
    apply_keybinding_overrides,
    controls_text,
    load_keybindings,
    parse_key_name,
)
from aetherfall.main import Game, handle_key


@pytest.fixture(autouse=True)
def _pygame():
    pygame.init()
    yield


def test_defaults_reproduce_classic_controls():
    assert DEFAULT_KEYBINDINGS["move_up"] == (pygame.K_UP, pygame.K_w)
    assert DEFAULT_KEYBINDINGS["move_down"] == (pygame.K_DOWN, pygame.K_s)
    assert DEFAULT_KEYBINDINGS["move_left"] == (pygame.K_LEFT, pygame.K_a)
    assert DEFAULT_KEYBINDINGS["move_right"] == (pygame.K_RIGHT, pygame.K_d)
    assert DEFAULT_KEYBINDINGS["target"] == (pygame.K_TAB,)
    assert DEFAULT_KEYBINDINGS["shoot"] == (pygame.K_f,)
    assert DEFAULT_KEYBINDINGS["stun"] == (pygame.K_g,)
    assert DEFAULT_KEYBINDINGS["heal"] == (pygame.K_q, pygame.K_h)
    assert DEFAULT_KEYBINDINGS["regen"] == (pygame.K_e,)
    assert DEFAULT_KEYBINDINGS["blink"] == (pygame.K_b,)
    assert DEFAULT_KEYBINDINGS["palette"] == (pygame.K_c,)
    assert DEFAULT_KEYBINDINGS["wait"] == (pygame.K_SPACE,)
    assert DEFAULT_KEYBINDINGS["descend"] == (
        pygame.K_GREATER,
        pygame.K_PERIOD,
        pygame.K_RETURN,
        pygame.K_KP_ENTER,
    )
    assert DEFAULT_KEYBINDINGS["cancel"] == (pygame.K_ESCAPE,)
    assert DEFAULT_KEYBINDINGS["save"] == (pygame.K_F5,)
    assert DEFAULT_KEYBINDINGS["load"] == (pygame.K_F9,)
    assert DEFAULT_KEYBINDINGS["restart"] == (pygame.K_r,)
    # No key is bound twice by default.
    all_codes = [code for codes in DEFAULT_KEYBINDINGS.values() for code in codes]
    assert len(all_codes) == len(set(all_codes))
    assert set(DEFAULT_KEYBINDINGS) == set(ACTIONS)


def test_missing_config_file_means_defaults(tmp_path):
    bindings, errors = load_keybindings(tmp_path / "nope.json")
    assert bindings == DEFAULT_KEYBINDINGS
    assert errors == []


def test_env_override_path(tmp_path, monkeypatch):
    config = tmp_path / "keys.json"
    config.write_text(json.dumps({"shoot": "j"}), encoding="utf-8")
    monkeypatch.setenv("AETHERFALL_KEYBINDINGS", str(config))
    bindings, errors = load_keybindings()
    assert errors == []
    assert bindings["shoot"] == (pygame.K_j,)


def test_override_string_and_list_forms():
    bindings, errors = apply_keybinding_overrides(
        {"shoot": "j", "heal": ["u", "h"], "move_up": ["up", "k"]}
    )
    assert errors == []
    assert bindings["shoot"] == (pygame.K_j,)
    assert bindings["heal"] == (pygame.K_u, pygame.K_h)
    assert bindings["move_up"] == (pygame.K_UP, pygame.K_k)
    # Untouched actions keep defaults.
    assert bindings["stun"] == DEFAULT_KEYBINDINGS["stun"]


def test_aliases_parse():
    assert parse_key_name("esc") == pygame.K_ESCAPE
    assert parse_key_name("enter") == pygame.K_RETURN
    assert parse_key_name("greater") == pygame.K_GREATER
    assert parse_key_name("period") == pygame.K_PERIOD
    assert parse_key_name("spacebar") == pygame.K_SPACE
    assert parse_key_name(" F5 ") == pygame.K_F5
    assert parse_key_name("not_a_key") is None
    assert parse_key_name(42) is None
    assert parse_key_name("") is None


def test_invalid_entries_report_and_keep_defaults():
    bindings, errors = apply_keybinding_overrides(
        {
            "fly": "x",  # unknown action
            "shoot": "not_a_key",  # unknown key
            "heal": 42,  # wrong type
            "regen": [],  # empty
            "stun": "n",  # valid override still applies
        }
    )
    assert bindings["shoot"] == DEFAULT_KEYBINDINGS["shoot"]
    assert bindings["heal"] == DEFAULT_KEYBINDINGS["heal"]
    assert bindings["regen"] == DEFAULT_KEYBINDINGS["regen"]
    assert bindings["stun"] == (pygame.K_n,)
    assert len(errors) == 4
    assert any("fly" in error for error in errors)
    assert any("not_a_key" in error for error in errors)


def test_non_object_config_falls_back():
    bindings, errors = apply_keybinding_overrides(["shoot"])
    assert bindings == DEFAULT_KEYBINDINGS
    assert len(errors) == 1


def test_invalid_json_file_falls_back(tmp_path):
    config = tmp_path / "keys.json"
    config.write_text("{not json", encoding="utf-8")
    bindings, errors = load_keybindings(config)
    assert bindings == DEFAULT_KEYBINDINGS
    assert len(errors) == 1
    assert "not valid JSON" in errors[0]


def test_duplicate_against_default_is_rejected():
    # G is stun by default; binding shoot to G must not steal it.
    bindings, errors = apply_keybinding_overrides({"shoot": "g"})
    assert bindings["shoot"] == DEFAULT_KEYBINDINGS["shoot"]
    assert bindings["stun"] == DEFAULT_KEYBINDINGS["stun"]
    assert len(errors) == 1
    assert "duplicates" in errors[0] and "stun" in errors[0]


def test_duplicate_between_overrides_first_wins():
    # Canonical order: shoot is applied before stun, so shoot keeps J
    # and the stun override is rejected, keeping its default.
    bindings, errors = apply_keybinding_overrides({"shoot": "j", "stun": "j"})
    assert bindings["shoot"] == (pygame.K_j,)
    assert bindings["stun"] == DEFAULT_KEYBINDINGS["stun"]
    assert len(errors) == 1


def test_freeing_a_key_allows_reuse():
    # Move stun off G first (canonical order applies shoot before
    # stun, so instead free F by moving shoot, then bind stun to F is
    # still a conflict at shoot's turn... verify the documented rule:
    # overrides are checked against the current table in action order.
    bindings, errors = apply_keybinding_overrides({"stun": "n", "heal": "g"})
    # heal is applied after stun, and G was freed, so this works.
    assert errors == []
    assert bindings["stun"] == (pygame.K_n,)
    assert bindings["heal"] == (pygame.K_g,)


def test_controls_text_uses_active_bindings():
    default_text = controls_text(dict(DEFAULT_KEYBINDINGS))
    # Compact line (fits beside the minimap); help spells it out.
    assert "Arrows/WASD" in default_text
    assert "Tab target" in default_text
    assert "F shoot" in default_text
    assert "V smoke" in default_text
    assert "Q heal" in default_text
    assert "B blink" in default_text
    assert "> down" in default_text
    assert "F5/F9 save/load" in default_text

    bindings, errors = apply_keybinding_overrides({"shoot": "j", "wait": "z"})
    assert errors == []
    text = controls_text(bindings)
    assert "J shoot" in text
    assert "Z > down" in text  # remapped wait key, compact label
    assert "Space" not in text
    assert "F shoot" not in text


def test_hud_and_log_use_active_bindings():
    bindings, _ = apply_keybinding_overrides({"shoot": "j"})
    game = Game(seed=42, keybindings=bindings)
    assert any("shoot J" in line for line in game.help_lines())
    assert any("J shoots" in message for message in game.log)


def test_handle_key_dispatches_through_bindings():
    bindings, _ = apply_keybinding_overrides({"wait": "z", "shoot": "j"})
    game = Game(seed=42, keybindings=bindings)
    # Old wait key no longer waits; new one does.
    assert handle_key(pygame.K_SPACE, game) is game
    assert game.turn_count == 0
    handle_key(pygame.K_z, game)
    assert game.turn_count == 1
    # Movement still works through defaults.
    start = game.player.position
    handle_key(pygame.K_UP, game)
    assert game.player.position != start or game.turn_count == 2


def test_action_for_key():
    assert action_for_key(dict(DEFAULT_KEYBINDINGS), pygame.K_TAB) == "target"
    assert action_for_key(dict(DEFAULT_KEYBINDINGS), pygame.K_x) == "frost"
    assert action_for_key(dict(DEFAULT_KEYBINDINGS), pygame.K_z) is None
