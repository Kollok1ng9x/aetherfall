"""Fullscreen toggle (#36): setting, F11 free action, SCALED display."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.palette import (
    load_fullscreen_preference,
    load_large_text_preference,
    load_muted_preference,
    load_palette_preference,
    save_fullscreen_preference,
    save_large_text_preference,
    save_muted_preference,
    save_palette_preference,
)
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import apply_status, get_status
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    apply_display_mode,
    display_flags,
    draw,
    handle_key,
    parse_cli_args,
    status_template,
)
from aetherfall.sprites import minimap_rect

LOGICAL_SIZE = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(LOGICAL_SIZE)
    yield
    # Restore a plain windowed mode for later modules.
    pygame.display.set_mode(LOGICAL_SIZE)


# -- persistence ---------------------------------------------------------------


def test_fullscreen_preference_round_trip(tmp_path):
    path = tmp_path / "nested" / "settings.json"
    assert load_fullscreen_preference(path) is False  # missing: windowed
    assert save_fullscreen_preference(True, path) is True
    assert load_fullscreen_preference(path) is True
    assert json.loads(path.read_text(encoding="utf-8"))["fullscreen"] is True
    assert not path.with_suffix(".json.tmp").exists()
    assert save_fullscreen_preference(False, path) is True
    assert load_fullscreen_preference(path) is False


def test_fullscreen_shares_settings_file_with_other_preferences(tmp_path):
    path = tmp_path / "settings.json"
    save_palette_preference("colorblind", path)
    save_large_text_preference(True, path)
    save_muted_preference(True, path)
    save_fullscreen_preference(True, path)
    assert load_palette_preference(path) == "colorblind"
    assert load_large_text_preference(path) is True
    assert load_muted_preference(path) is True
    assert load_fullscreen_preference(path) is True
    # Each toggle preserves the other three settings.
    save_fullscreen_preference(False, path)
    assert load_palette_preference(path) == "colorblind"
    assert load_large_text_preference(path) is True
    assert load_muted_preference(path) is True
    save_palette_preference("default", path)
    save_large_text_preference(False, path)
    save_muted_preference(False, path)
    assert load_fullscreen_preference(path) is False


def test_corrupt_settings_mean_windowed(tmp_path):
    path = tmp_path / "settings.json"
    for text in ("{not json", "[]", '{"fullscreen": "yes"}',
                 '{"fullscreen": 1}', ""):
        path.write_text(text, encoding="utf-8")
        assert load_fullscreen_preference(path) is False
    path.write_text('{"fullscreen": true}', encoding="utf-8")
    assert load_fullscreen_preference(path) is True
    path.write_text("{corrupt", encoding="utf-8")
    assert save_fullscreen_preference(True, path) is True
    assert load_fullscreen_preference(path) is True


# -- toggling is a free action ---------------------------------------------------


def test_toggle_fullscreen_is_free_persists_and_names_state(tmp_path):
    path = tmp_path / "settings.json"
    save_palette_preference("colorblind", path)
    game = Game(seed=42, palette_path=path, palette="colorblind")
    apply_status(game.player, status_template("frozen"))
    turns, hp = game.turn_count, game.player.hp
    assert game.toggle_fullscreen() is True
    assert "Fullscreen: on (F11 toggles)." in game.log[-1]
    assert load_fullscreen_preference(path) is True
    assert load_palette_preference(path) == "colorblind"  # preserved
    assert game.turn_count == turns and game.player.hp == hp
    assert get_status(game.player, "frozen").turns_remaining == 2
    assert "Fullscreen: on (F11 toggles)" in "\n".join(
        game.difficulty_menu_lines()
    )
    assert "Fullscreen" not in "\n".join(game.hud_lines())
    assert game.toggle_fullscreen() is False
    assert "Fullscreen: off, windowed (F11 toggles)." in game.log[-1]
    assert "Fullscreen: off (F11 toggles)" in "\n".join(
        game.difficulty_menu_lines()
    )
    # The frozen recovery is still there to spend afterwards.
    game.wait()
    assert get_status(game.player, "frozen").turns_remaining == 1


def test_f11_works_on_menu_in_game_overlay_and_seed_entry():
    game = Game(seed=42, choosing_difficulty=True)
    assert any(
        "Fullscreen: off (F11 toggles" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_F11, game)
    assert game.fullscreen and game.choosing_difficulty
    assert any(
        "Fullscreen: on (F11 toggles" in line
        for line in game.difficulty_menu_lines()
    )
    # During seed entry F11 still toggles and entry survives.
    handle_key(pygame.K_s, game)
    handle_key(pygame.K_1, game)
    handle_key(pygame.K_F11, game)
    assert not game.fullscreen and game.entering_seed
    assert game.seed_entry == "1"
    handle_key(pygame.K_ESCAPE, game)
    handle_key(pygame.K_2, game)  # run start still works
    assert not game.choosing_difficulty
    # In game and with an overlay open: free, overlay stays open.
    turns = game.turn_count
    handle_key(pygame.K_F11, game)
    assert game.fullscreen and game.turn_count == turns
    handle_key(pygame.K_i, game)
    assert game.overlay == "inventory"
    handle_key(pygame.K_F11, game)
    assert not game.fullscreen and game.overlay == "inventory"
    assert game.turn_count == turns
    assert any("F11 full, F12 shot" in line for line in game.help_lines())


def test_fullscreen_cli_flags_and_survives_restart_and_load(
    tmp_path, monkeypatch
):
    assert parse_cli_args([]).fullscreen is None
    assert parse_cli_args(["--fullscreen"]).fullscreen is True
    assert parse_cli_args(["--windowed"]).fullscreen is False
    assert parse_cli_args(["--no-fullscreen"]).fullscreen is False

    save_path = tmp_path / "savegame.json"
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(save_path))
    game = Game(seed=42, fullscreen=True)
    game.save_to_file()
    assert "fullscreen" not in game.to_save_data()  # preference, not run
    loaded = handle_key(pygame.K_F9, game)
    assert loaded.fullscreen
    fresh = handle_key(pygame.K_r, game)
    assert fresh.fullscreen and fresh.choosing_difficulty
    assert any(
        "Fullscreen: on" in line for line in fresh.difficulty_menu_lines()
    )


# -- display mode ------------------------------------------------------------------


def test_display_flags_always_scaled():
    assert display_flags(False) == pygame.SCALED
    assert display_flags(True) == pygame.SCALED | pygame.FULLSCREEN


def test_apply_display_mode_keeps_logical_size_both_modes():
    font = pygame.font.SysFont(None, 20)
    for fullscreen in (False, True, False):
        screen = apply_display_mode(fullscreen)
        # SCALED: the logical size never changes, so HUD/overlay/
        # minimap layout is identical windowed and fullscreen.
        assert screen.get_size() == LOGICAL_SIZE
        for large_text in (False, True):
            game = Game(
                seed=42, large_text=large_text, fullscreen=fullscreen,
                choosing_difficulty=True,
            )
            draw(screen, game, font)
            game.choosing_difficulty = False
            game.overlay = "help"
            draw(screen, game, font)


def test_hud_names_fullscreen_and_fits_beside_minimap():
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE,
        GRID_HEIGHT * TILE_SIZE,
    )[0]
    for large_text in (False, True):
        game = Game(
            seed=20261219, daily=True, large_text=large_text,
            fullscreen=True,
        )
        game.inventory.update(
            {"stun_bomb": 2, "frost_bomb": 1, "blink_scroll": 1,
             "smoke_bomb": 1, "brass_key": 1}
        )
        game.smoke_turns = 2
        # Worst case: smoke + both explored shrine tags + every
        # preference tag must still fit beside the minimap.
        game.shrines = [
            Shrine(
                key="healing_shrine", name="Healing Shrine",
                position=(1, 1),
            ),
            Shrine(
                key="ward_shrine", name="Ward Shrine", position=(2, 2),
                effect="ward", glyph="§",
            ),
        ]
        game.explored.update({(1, 1), (2, 2)})
        lines = game.hud_lines()
        # Fullscreen state is named in the menu, never the HUD.
        assert not any("Fullscreen" in line for line in lines)
        assert any(
            "Fullscreen: on" in line
            for line in game.difficulty_menu_lines()
        )
        font = pygame.font.SysFont(
            None, 24 if large_text else 20, bold=large_text
        )
        for line in lines:
            assert font.size(line)[0] + 8 < minimap_left, line
