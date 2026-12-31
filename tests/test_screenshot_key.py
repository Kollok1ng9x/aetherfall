"""Screenshot key: F12 (keyboard) and R3 (gamepad) save a PNG.

Presentation only: the capture is a free action in every state,
never spends a turn, never disturbs what is on screen, and a
failed write is reported in the log instead of raising. F12 held
the plain-text log export until this feature; the export's
``export_log`` action moved to the Menu key (see keybindings.py),
and these tests pin both halves of that swap.
"""

import os
import re
from datetime import datetime
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.i18n import STRINGS, translate
from aetherfall.core.screenshot import (
    default_screenshots_dir,
    screenshot_filename,
    unique_screenshot_path,
)
from aetherfall.gamepad import GamepadIntent, GamepadState
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
)
from aetherfall.main import Game, draw, handle_gamepad, handle_key

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
NAME_PATTERN = re.compile(
    r"^aetherfall-\d{8}-\d{6}-depth\d+(-\d+)?\.png$"
)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((1056, 848))
    yield surface
    pygame.quit()


def _drawn_game(tmp_path, **kwargs):
    """A game whose current frame has been drawn to the display."""
    game = Game(seed=42, screenshots_dir=tmp_path, **kwargs)
    font = pygame.font.Font(None, 16)
    draw(pygame.display.get_surface(), game, font)
    return game


def _captures(directory):
    return sorted(directory.glob("*.png"))


# -- the key ---------------------------------------------------------------


def test_f12_saves_a_real_png(screen, tmp_path):
    game = _drawn_game(tmp_path)
    turns = game.turn_count
    assert handle_key(pygame.K_F12, game) is game
    assert game.turn_count == turns  # a capture is free
    captures = _captures(tmp_path)
    assert len(captures) == 1
    assert NAME_PATTERN.match(captures[0].name)
    assert "-depth1" in captures[0].name  # run-aware: seed 42 starts at 1
    data = captures[0].read_bytes()
    assert data.startswith(PNG_MAGIC)
    assert game.log[-1] == f"Screenshot saved: {captures[0].name}"


def test_f12_works_on_the_menu_and_keeps_state(screen, tmp_path):
    game = _drawn_game(tmp_path, choosing_difficulty=True)
    handle_key(pygame.K_F12, game)
    assert len(_captures(tmp_path)) == 1
    assert game.choosing_difficulty  # the menu is undisturbed


def test_remapped_screenshot_action_also_captures(screen, tmp_path):
    bindings, errors = apply_keybinding_overrides({"screenshot": "z"})
    assert errors == []
    game = _drawn_game(tmp_path, keybindings=bindings)
    handle_key(pygame.K_z, game)
    assert len(_captures(tmp_path)) == 1


def test_screenshot_is_the_f12_default_and_export_moved():
    assert DEFAULT_KEYBINDINGS["screenshot"] == (pygame.K_F12,)
    assert DEFAULT_KEYBINDINGS["export_log"] == (pygame.K_MENU,)


# -- naming / collisions -----------------------------------------------------


def test_filename_is_timestamped_and_run_aware():
    moment = datetime(2026, 12, 31, 23, 59, 59)
    assert screenshot_filename(moment, 12) == (
        "aetherfall-20261231-235959-depth12.png"
    )
    # A non-run depth still yields a sane, sanitized name.
    assert screenshot_filename(moment, -3).endswith("-depth0.png")


def test_unique_path_never_overwrites(tmp_path):
    moment = datetime(2026, 12, 31, 23, 59, 59)
    first = unique_screenshot_path(tmp_path, moment, 12)
    first.write_bytes(b"one")
    second = unique_screenshot_path(tmp_path, moment, 12)
    assert second.name == "aetherfall-20261231-235959-depth12-2.png"
    second.write_bytes(b"two")
    third = unique_screenshot_path(tmp_path, moment, 12)
    assert third.name == "aetherfall-20261231-235959-depth12-3.png"
    assert first.read_bytes() == b"one"


def test_two_captures_in_game_make_two_files(screen, tmp_path):
    game = _drawn_game(tmp_path)
    game.save_screenshot()
    game.save_screenshot()
    assert len(_captures(tmp_path)) == 2


def test_explicit_surface_is_captured(screen, tmp_path):
    game = Game(seed=42, screenshots_dir=tmp_path)
    frame = pygame.Surface((64, 48))
    frame.fill((200, 30, 30))
    path = game.save_screenshot(frame)
    assert path is not None and path.exists()
    loaded = pygame.image.load(str(path))
    assert loaded.get_size() == (64, 48)
    assert loaded.get_at((0, 0))[:3] == (200, 30, 30)


# -- failure paths never raise -------------------------------------------------


def test_blocked_folder_reports_instead_of_raising(screen, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory")
    game = Game(seed=42, screenshots_dir=blocker / "shots")
    assert game.save_screenshot() is None
    assert game.log[-1].startswith("Could not save the screenshot:")


def test_no_display_surface_reports_instead_of_raising(tmp_path):
    game = Game(seed=42, screenshots_dir=tmp_path)
    with mock.patch.object(
        pygame.display, "get_surface", return_value=None
    ):
        assert game.save_screenshot() is None
    assert game.log[-1].startswith("Could not save the screenshot:")
    assert _captures(tmp_path) == []


def test_f12_without_a_display_never_crashes(tmp_path):
    # No display surface in this test's game state: the key must
    # still be a harmless, logged no-op.
    game = Game(seed=42, screenshots_dir=tmp_path)
    with mock.patch.object(
        pygame.display, "get_surface", return_value=None
    ):
        assert handle_key(pygame.K_F12, game) is game
    assert game.log[-1].startswith("Could not save the screenshot:")


# -- destination -----------------------------------------------------------------


def test_default_dir_sits_beside_the_other_user_files(monkeypatch):
    monkeypatch.delenv("AETHERFALL_SCREENSHOTS_DIR", raising=False)
    directory = default_screenshots_dir()
    assert directory.name == "screenshots"
    assert directory.parent.name == ".aetherfall"


def test_default_dir_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("AETHERFALL_SCREENSHOTS_DIR", str(tmp_path))
    assert default_screenshots_dir() == tmp_path


def test_folder_is_created_on_demand(screen, tmp_path):
    target = tmp_path / "deep" / "shots"
    game = _drawn_game(target)
    handle_key(pygame.K_F12, game)
    assert target.is_dir()
    assert len(_captures(target)) == 1


# -- gamepad ---------------------------------------------------------------------


def test_r3_is_the_pad_screenshot_button():
    state = GamepadState()
    assert state.button_down(9) == GamepadIntent("screenshot")


def test_a_remap_onto_r3_wins_over_screenshot():
    # R3 is the remap system's free button: binding an intent to
    # it claims the button, and the screenshot gives way.
    state = GamepadState({0: "confirm", 9: "potion"})
    assert state.button_down(9) == GamepadIntent("potion")


def test_pad_screenshot_captures(screen, tmp_path):
    game = _drawn_game(tmp_path)
    assert handle_gamepad(GamepadIntent("screenshot"), game) is game
    assert len(_captures(tmp_path)) == 1


# -- i18n ------------------------------------------------------------------------


def test_screenshot_lines_exist_in_all_languages():
    for language in ("en", "pt", "es"):
        assert "screenshot_saved" in STRINGS[language]
        assert "screenshot_failed" in STRINGS[language]
        saved = translate(language, "screenshot_saved", name="x.png")
        assert "x.png" in saved
        failed = translate(language, "screenshot_failed", error="boom")
        assert "boom" in failed
    # The pt/es lines are real translations, not copied English.
    assert translate("pt", "screenshot_saved", name="x") != translate(
        "en", "screenshot_saved", name="x"
    )
    assert translate("es", "screenshot_saved", name="x") != translate(
        "en", "screenshot_saved", name="x"
    )


def test_screenshot_log_line_is_localized(screen, tmp_path):
    game = _drawn_game(tmp_path, lang="es")
    handle_key(pygame.K_F12, game)
    captures = _captures(tmp_path)
    assert game.log[-1] == (
        f"Captura de pantalla guardada: {captures[0].name}"
    )
