"""Unified settings screen (PageUp): rows, in-place toggles, fit."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.settings_screen import (
    SettingRow,
    on_off,
    settings_lines,
)
from aetherfall.keybindings import apply_keybinding_overrides
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    overlay_panel_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield
    # No pygame.quit(): later modules rely on the display mode.


def test_pure_formatting():
    assert on_off(True) == "on" and on_off(False) == "off"
    row = SettingRow("Palette", "Default", "C", "palette")
    lines = settings_lines([row], "footer")
    assert lines[0].startswith("Settings")
    assert "Palette" in lines[1] and "Default" in lines[1]
    assert "[C]" in lines[1]
    assert lines[-1] == "footer"


def test_rows_cover_every_toggle_with_value_and_key():
    game = Game(seed=42)
    rows = {row.label: row for row in game.settings_rows()}
    for label in (
        "Palette", "Large text", "Sound", "Torch lighting",
        "Motion", "Effects intensity", "Brightness",
        "Animation speed", "Lore / flavor text", "Fullscreen",
        "Language", "Renderer",
    ):
        assert label in rows, label
        assert rows[label].value and rows[label].key_text
    assert rows["Palette"].key_text == "C"
    assert rows["Torch lighting"].key_text == "F2"
    assert rows["Brightness"].key_text == "F6"
    assert "volume 100%" in rows["Sound"].value
    # Merged build: the optional systems are all present.
    assert "Seasonal events" in rows
    assert "Speedrun timer" in rows
    assert "Companion" in rows


def test_rows_reflect_live_values_and_remaps():
    bindings, errors = apply_keybinding_overrides({"lighting": "z"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings, lighting=False,
                brightness="vivid", muted=True)
    rows = {row.label: row for row in game.settings_rows()}
    assert rows["Torch lighting"].value == "off"
    assert rows["Torch lighting"].key_text == "Z"
    assert rows["Brightness"].value == "vivid"
    assert rows["Sound"].value.startswith("off")


def test_optional_systems_appear_when_present():
    game = Game(seed=42)
    game.seasonal_events = True
    game.companion_enabled = False
    rows = {row.label: row for row in game.settings_rows()}
    assert rows["Seasonal events"].value == "on"
    assert rows["Companion"].value == "off"


def test_f8_opens_everywhere_and_is_free():
    for kwargs in ({}, {"choosing_difficulty": True}):
        game = Game(seed=42, **kwargs)
        turn = game.turn_count
        handle_key(pygame.K_PAGEUP, game)
        assert game.overlay == "settings"
        assert game.turn_count == turn
        handle_key(pygame.K_PAGEUP, game)
        assert game.overlay is None
    game = Game(seed=42, choosing_difficulty=True)
    game.entering_seed = True
    handle_key(pygame.K_PAGEUP, game)
    assert game.overlay == "settings"


def test_toggle_keys_apply_in_place_and_stay_open():
    game = Game(seed=42)
    handle_key(pygame.K_PAGEUP, game)
    turn = game.turn_count
    handle_key(pygame.K_F2, game)  # lighting off
    assert game.lighting is False and game.overlay == "settings"
    handle_key(pygame.K_F6, game)  # brightness cycles
    assert game.brightness != "normal"
    handle_key(pygame.K_F7, game)  # lore flips, no page switch
    assert game.lore is False and game.overlay == "settings"
    handle_key(pygame.K_c, game)  # palette cycles
    assert game.overlay == "settings"
    assert game.turn_count == turn  # all free
    # Non-toggle keys wait; Esc closes.
    handle_key(pygame.K_w, game)
    assert game.overlay == "settings" and game.turn_count == turn
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None


def test_switches_with_other_overlays():
    game = Game(seed=42)
    handle_key(pygame.K_F1, game)
    assert game.overlay == "help"
    handle_key(pygame.K_PAGEUP, game)
    assert game.overlay == "settings"
    handle_key(pygame.K_i, game)
    assert game.overlay == "inventory"


def test_advertised_in_help_and_menu():
    game = Game(seed=42, choosing_difficulty=True)
    assert any("PageUp settings" in line for line in game.help_lines())
    assert any(
        "PageUp settings" in line
        for line in game.difficulty_menu_lines()
    )


@pytest.mark.parametrize("large_text", [False, True])
def test_settings_lines_fit_panel(large_text):
    game = Game(seed=42, large_text=large_text)
    game.seasonal_events = True
    game.speedrun = True
    game.companion = True
    lines = game.settings_lines()
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    (left, top, width, height), spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
    assert height >= 40 + len(lines) * spacing
    for line in lines:
        assert font.size(line)[0] <= width - 48, line


def test_draw_settings_both_renderers():
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        game = Game(seed=42)
        game.overlay = "settings"
        draw(screen, game, font, renderer=renderer)
