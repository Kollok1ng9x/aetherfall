"""Mute toggle (#28): setting, free action, menu safety, playback gate."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.palette import (
    load_large_text_preference,
    load_muted_preference,
    load_palette_preference,
    save_large_text_preference,
    save_muted_preference,
    save_palette_preference,
)
from aetherfall.core.status import apply_status, get_status
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, apply_keybinding_overrides
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    handle_key,
    parse_cli_args,
    status_template,
)
from aetherfall.sound import SoundBank


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield
    # No pygame.quit(): later modules rely on the display mode.


class FakeSounds:
    def __init__(self):
        self.played = []
        self.muted = False

    def play(self, name):
        self.played.append(name)

    def set_muted(self, muted):
        self.muted = muted
        return muted


# -- persistence -------------------------------------------------------------


def test_muted_preference_round_trip(tmp_path):
    path = tmp_path / "nested" / "settings.json"
    assert load_muted_preference(path) is False  # missing: sound on
    assert save_muted_preference(True, path) is True
    assert load_muted_preference(path) is True
    assert json.loads(path.read_text(encoding="utf-8"))["muted"] is True
    assert not path.with_suffix(".json.tmp").exists()
    assert save_muted_preference(False, path) is True
    assert load_muted_preference(path) is False


def test_muted_shares_settings_file_with_palette_and_large_text(tmp_path):
    path = tmp_path / "settings.json"
    save_palette_preference("colorblind", path)
    save_large_text_preference(True, path)
    save_muted_preference(True, path)
    assert load_palette_preference(path) == "colorblind"
    assert load_large_text_preference(path) is True
    assert load_muted_preference(path) is True
    # Each toggle preserves the other two settings.
    save_muted_preference(False, path)
    assert load_palette_preference(path) == "colorblind"
    assert load_large_text_preference(path) is True
    save_palette_preference("default", path)
    save_large_text_preference(False, path)
    assert load_muted_preference(path) is False


def test_corrupt_settings_mean_sound_on(tmp_path):
    path = tmp_path / "settings.json"
    for text in ("{not json", "[]", '{"muted": "yes"}', '{"muted": 1}', ""):
        path.write_text(text, encoding="utf-8")
        assert load_muted_preference(path) is False
    path.write_text('{"muted": true}', encoding="utf-8")  # bare mapping
    assert load_muted_preference(path) is True
    # Saving over a corrupt file recovers it.
    path.write_text("{corrupt", encoding="utf-8")
    assert save_muted_preference(True, path) is True
    assert load_muted_preference(path) is True


# -- toggling is a free action -------------------------------------------------


def test_toggle_mute_is_free_persists_and_names_state(tmp_path):
    path = tmp_path / "settings.json"
    save_palette_preference("colorblind", path)
    game = Game(seed=42, palette_path=path, palette="colorblind")
    apply_status(game.player, status_template("frozen"))
    turns, hp = game.turn_count, game.player.hp
    assert game.toggle_mute() is True
    assert "Sound: off (muted)." in game.log[-1]
    assert load_muted_preference(path) is True
    assert load_palette_preference(path) == "colorblind"  # preserved
    assert game.turn_count == turns and game.player.hp == hp
    assert get_status(game.player, "frozen").turns_remaining == 2
    assert "Sound: off (M toggles)" in "\n".join(
        game.difficulty_menu_lines()
    )
    assert "Sound:" not in "\n".join(game.hud_lines())
    assert game.toggle_mute() is False
    assert "Sound: on." in game.log[-1]
    assert "Sound: on (M toggles)" in "\n".join(
        game.difficulty_menu_lines()
    )
    # The frozen recovery is still there to spend afterwards.
    game.wait()
    assert get_status(game.player, "frozen").turns_remaining == 1


def test_mute_silences_playback_and_unmute_restores():
    game = Game(seed=42)
    sounds = FakeSounds()
    game.sounds = sounds
    game._play("hit")
    assert sounds.played == ["hit"]
    game.toggle_mute()
    assert sounds.muted is True
    game._play("hit")
    assert sounds.played == ["hit"]  # silenced
    game.toggle_mute()
    assert sounds.muted is False
    game._play("hit")
    assert sounds.played == ["hit", "hit"]
    # Even a bank attached while muted (load/restart) stays silent:
    # Game._play gates on the preference itself.
    game.muted = True
    game.sounds = FakeSounds()
    game._play("hit")
    assert game.sounds.played == []


def test_sound_bank_muted_flag_gates_play():
    bank = SoundBank(muted=True)
    played = []

    class FakeSound:
        def play(self):
            played.append(True)

    bank._sounds["hit"] = FakeSound()
    bank.play("hit")
    assert played == []
    assert bank.set_muted(False) is False
    bank.play("hit")
    assert played == [True]
    assert bank.set_muted(True) is True
    bank.play("hit")
    assert played == [True]


def test_mute_on_menu_and_in_game_cannot_soft_lock():
    game = Game(seed=42, choosing_difficulty=True)
    assert any(
        "Sound: on (M toggles" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_m, game)
    assert game.muted and game.choosing_difficulty  # menu stays open
    assert any(
        "Sound: off (M toggles" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_2, game)  # run start still works, mute kept
    assert not game.choosing_difficulty and game.muted
    turns = game.turn_count
    handle_key(pygame.K_m, game)
    assert not game.muted and game.turn_count == turns


def test_mute_action_is_remappable_and_menu_key_fixed():
    assert DEFAULT_KEYBINDINGS["mute"] == (pygame.K_m,)
    bindings, errors = apply_keybinding_overrides({"mute": "n"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_m, game)  # old key no longer toggles in game
    assert not game.muted
    handle_key(pygame.K_n, game)
    assert game.muted
    # The menu names the state (its fixed M key toggles there).
    assert "Sound: off (M toggles)" in "\n".join(
        game.difficulty_menu_lines()
    )
    # On the menu the fixed M still toggles, so run start is safe
    # whatever the remap; a mute remap onto 1 cannot steal Story.
    menu = Game(seed=42, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_m, menu)
    assert menu.muted and menu.choosing_difficulty
    bindings, errors = apply_keybinding_overrides({"mute": "1"})
    assert errors == []
    menu = Game(seed=42, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_1, menu)
    assert not menu.choosing_difficulty and menu.difficulty == "story"
    assert not menu.muted
    # Binding another action onto M reports the duplicate as usual.
    bindings, errors = apply_keybinding_overrides({"wait": "m"})
    assert bindings["wait"] == DEFAULT_KEYBINDINGS["wait"]
    assert len(errors) == 1 and "mute" in errors[0]


def test_mute_cli_flag_and_survives_restart_and_load(tmp_path, monkeypatch):
    assert parse_cli_args([]).mute is None
    assert parse_cli_args(["--mute"]).mute is True
    assert parse_cli_args(["--no-mute"]).mute is False

    save_path = tmp_path / "savegame.json"
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(save_path))
    game = Game(seed=42, muted=True)
    game.save_to_file()
    assert "muted" not in game.to_save_data()  # preference, not run state
    loaded = handle_key(pygame.K_F9, game)
    assert loaded.muted
    fresh = handle_key(pygame.K_r, game)
    assert fresh.muted and fresh.choosing_difficulty
    assert any(
        "Sound: off" in line for line in fresh.difficulty_menu_lines()
    )


def test_large_text_hud_fits_and_sound_lives_in_menu():
    from aetherfall.sprites import minimap_rect

    game = Game(seed=42, large_text=True, muted=True)
    lines = game.hud_lines()
    assert not any("Sound:" in line for line in lines)
    assert any(
        "Sound: off" in line for line in game.difficulty_menu_lines()
    )
    font = pygame.font.SysFont(None, 24, bold=True)
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )[0]
    for line in lines:
        assert font.size(line)[0] < minimap_left - 16, line
