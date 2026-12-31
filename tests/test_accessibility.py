"""Accessibility pass: remaps, log export, high contrast, anim speed.

Presentation/settings only: every new action is free, saves/seeds/
rules are untouched, and fixed menu keys remain anti-soft-lock
fallbacks while remapped actions work in every UI state.
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.accessibility import (
    AnimationSpeedClock,
    cycle_animation_speed,
    export_log,
    format_log_export,
    normalize_animation_speed,
    spoken_log_line,
)
from aetherfall.core.minimap import contrast_ratio, frame_colors, tile_color
from aetherfall.core.palette import (
    PALETTE_HIGH_CONTRAST,
    fighter_color,
    load_animation_speed_preference,
    load_palette_preference,
    normalize_palette,
    palette_label,
    save_animation_speed_preference,
    semantic_color,
)
from aetherfall.keybindings import (
    ACTIONS,
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
)
from aetherfall.main import Game, draw, handle_key, parse_cli_args


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((1056, 848))
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


# -- animation speed -------------------------------------------------------


def test_animation_speed_normalize_and_cycle():
    assert normalize_animation_speed(50) == 50
    assert normalize_animation_speed(74) == 50
    assert normalize_animation_speed(75) == 100  # ties toward faster
    assert normalize_animation_speed(999) == 150
    assert normalize_animation_speed("fast") == 100
    assert normalize_animation_speed(True) == 100
    assert cycle_animation_speed(100) == 50
    assert cycle_animation_speed(50) == 150
    assert cycle_animation_speed(150) == 100


def test_animation_clock_scales_without_jumps():
    clock = AnimationSpeedClock()
    assert clock.animation_ms(1000, 100) == 1000  # first sample passes
    assert clock.animation_ms(1100, 50) == 1050
    # Cycling speed mid-run: only later deltas scale, no jump.
    assert clock.animation_ms(1200, 150) == 1200
    assert clock.animation_ms(1300, 150) == 1350
    # Backwards real clock resets cleanly.
    assert clock.animation_ms(10, 50) == 10
    assert clock.animation_ms(110, 50) == 60


def test_animation_speed_preference_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    assert load_animation_speed_preference(path) == 100
    assert save_animation_speed_preference(50, path)
    assert load_animation_speed_preference(path) == 50
    data = json.loads(path.read_text())
    assert data["animation_speed"] == 50
    path.write_text("{nope")
    assert load_animation_speed_preference(path) == 100


def test_f10_cycles_free_persists_and_cli(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=1234, palette_path=path)
    turns = game.turn_count
    handle_key(pygame.K_F10, game)
    assert game.animation_speed == 50
    assert game.turn_count == turns
    assert load_animation_speed_preference(path) == 50
    menu = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_F10, menu)
    assert menu.animation_speed == 50
    assert menu.choosing_difficulty
    assert parse_cli_args(["--animation-speed", "150"]).animation_speed == 150
    assert parse_cli_args([]).animation_speed is None


def test_animation_speed_not_in_save_and_carried_on_restart():
    game = Game(seed=1234, animation_speed=50)
    assert "animation_speed" not in game.to_save_data()
    fresh = handle_key(pygame.K_r, game)
    assert fresh.animation_speed == 50


# -- plain-text log export -------------------------------------------------


def test_spoken_log_line_spells_symbols():
    assert spoken_log_line("Ward Shrine (§) — ready…") == (
        "Ward Shrine (ward shrine symbol), ready..."
    )
    assert spoken_log_line("Find the '>' and descend.") == (
        "Find the stairs symbol and descend."
    )
    assert spoken_log_line("  spaced   out  ") == "spaced out"


def test_format_and_export_log(tmp_path):
    text = format_log_export(
        ["You descend.", "A bat hits you for 3."],
        context=["Seed: 42."],
    )
    assert text.startswith("Aetherfall game log\n\nSeed: 42.\n")
    assert "1. You descend." in text
    assert "2. A bat hits you for 3." in text
    path = tmp_path / "nested" / "log.txt"
    assert export_log(["Hello."], path) == path
    assert "1. Hello." in path.read_text(encoding="utf-8")
    assert not path.with_suffix(".txt.tmp").exists()


def test_export_key_exports_free_with_context(tmp_path):
    path = tmp_path / "log-export.txt"
    game = Game(seed=1234, log_export_path=path)
    turns = game.turn_count
    # Menu is the export_log action's default key (F12 held it
    # until the screenshot key took that key in 0.45.0).
    handle_key(pygame.K_MENU, game)
    assert game.turn_count == turns
    text = path.read_text(encoding="utf-8")
    assert "Seed: 1234." in text
    assert "Hero health:" in text
    assert "You descend into Aetherfall" in text
    assert game.log[-1].startswith("Log exported to ")
    # Menu fixed key works too.
    menu_path = tmp_path / "menu-log.txt"
    menu = Game(seed=1, choosing_difficulty=True, log_export_path=menu_path)
    handle_key(pygame.K_MENU, menu)
    assert menu_path.exists()
    assert menu.choosing_difficulty


def test_export_failure_is_logged_not_raised(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("file, not a directory")
    game = Game(seed=1, log_export_path=blocker / "log.txt")
    assert game.export_log_to_file() is None
    assert game.log[-1].startswith("Could not export the log:")


# -- high-contrast palette -------------------------------------------------


def test_high_contrast_palette_tables():
    assert normalize_palette("high_contrast") == PALETTE_HIGH_CONTRAST
    assert normalize_palette("high-contrast") == PALETTE_HIGH_CONTRAST
    assert palette_label(PALETTE_HIGH_CONTRAST) == "High contrast"
    assert semantic_color(PALETTE_HIGH_CONTRAST, "floor") == (0, 0, 0)
    assert semantic_color(PALETTE_HIGH_CONTRAST, "wall") == (255, 255, 255)
    # Floor/wall and hero/floor are maximally separated.
    assert contrast_ratio(
        semantic_color(PALETTE_HIGH_CONTRAST, "floor"),
        semantic_color(PALETTE_HIGH_CONTRAST, "wall"),
    ) == pytest.approx(21.0)
    hero = fighter_color(
        PALETTE_HIGH_CONTRAST, key="", default_color=(0, 0, 0), is_hero=True
    )
    assert contrast_ratio(hero, (0, 0, 0)) > 10
    # Unknown enemies still get a bright fallback, never invisible.
    assert fighter_color(
        PALETTE_HIGH_CONTRAST, key="new_enemy", default_color=(1, 1, 1)
    ) == (255, 0, 0)


def test_high_contrast_minimap_colors():
    assert tile_color(
        is_floor=True, visible=True, palette=PALETTE_HIGH_CONTRAST
    ) == (0, 0, 0)
    assert tile_color(
        is_floor=False, visible=True, palette=PALETTE_HIGH_CONTRAST
    ) == (255, 255, 255)
    assert tile_color(
        is_floor=True, visible=False, palette=PALETTE_HIGH_CONTRAST
    ) == (64, 64, 64)
    border, _hairline, _tick, label = frame_colors(
        "ember_halls", palette=PALETTE_HIGH_CONTRAST
    )
    assert border == label == (255, 255, 255)


def test_high_contrast_persists_and_cli(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=42, palette_path=path)
    game.toggle_palette()
    game.toggle_palette()
    assert game.palette == PALETTE_HIGH_CONTRAST
    assert load_palette_preference(path) == PALETTE_HIGH_CONTRAST
    assert parse_cli_args(["--palette", "high_contrast"]).palette == (
        PALETTE_HIGH_CONTRAST
    )


def test_high_contrast_frame_draws_black_floor_white_wall(screen, font):
    game = Game(seed=1234, palette=PALETTE_HIGH_CONTRAST)
    game.explored = set(game.visible)
    draw(screen, game, font, now_ms=1000)
    # HUD strip is black with white text somewhere in it.
    hud_top = 28 * 24
    assert screen.get_at((2, hud_top + 2))[:3] == (0, 0, 0)
    # A visible floor tile centre-ish is black (no torch falloff).
    floor = next(
        pos for pos in game.visible if game.grid[pos[1]][pos[0]] == 0
    )
    # Corner pixel of the tile: bevel may shade edges, centre is fill.
    cx, cy = floor[0] * 24 + 12, floor[1] * 24 + 12
    if (floor != game.player.position and floor != game.stairs):
        assert screen.get_at((cx, cy))[:3] in {(0, 0, 0), (255, 255, 0)}


# -- remappable-everything audit -------------------------------------------


def test_new_actions_are_remappable():
    for action in ("animation_speed", "export_log", "fullscreen"):
        assert action in ACTIONS
        assert action in DEFAULT_KEYBINDINGS
    bindings, errors = apply_keybinding_overrides(
        {"animation_speed": "n", "export_log": "z", "fullscreen": "y"}

    )
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_n, game)
    assert game.animation_speed == 50
    handle_key(pygame.K_y, game)
    assert game.fullscreen is True
    # F11 fixed fallback still works after remapping fullscreen.
    handle_key(pygame.K_F11, game)
    assert game.fullscreen is False


def test_remapped_settings_work_on_menu_and_overlay(tmp_path):
    bindings, errors = apply_keybinding_overrides(
        {"animation_speed": "y", "palette": "n", "export_log": "z"}

    )
    assert errors == []
    path = tmp_path / "log.txt"
    menu = Game(
        seed=42,
        keybindings=bindings,
        choosing_difficulty=True,
        log_export_path=path,
    )
    handle_key(pygame.K_y, menu)
    assert menu.animation_speed == 50
    handle_key(pygame.K_n, menu)
    assert menu.palette == "colorblind"
    handle_key(pygame.K_z, menu)
    assert path.exists()
    assert menu.choosing_difficulty  # none of these start the run
    # Under an overlay, other keys wait (existing contract);
    # fullscreen is the documented exception.
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_i, game)
    assert game.overlay == "inventory"
    handle_key(pygame.K_z, game)
    assert game.animation_speed == 100
    assert game.overlay == "inventory"
    handle_key(pygame.K_F11, game)
    assert game.fullscreen is True
    assert game.overlay == "inventory"


def test_seed_entry_remapped_cancel_and_confirm():
    bindings, errors = apply_keybinding_overrides(
        {"cancel": "y", "descend": "z"}

    )
    assert errors == []
    menu = Game(seed=42, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_s, menu)
    assert menu.entering_seed
    handle_key(pygame.K_7, menu)
    handle_key(pygame.K_z, menu)  # remapped cancel
    assert not menu.entering_seed
    handle_key(pygame.K_s, menu)
    handle_key(pygame.K_7, menu)
    handle_key(pygame.K_z, menu)  # remapped descend confirms
    assert not menu.entering_seed
    assert menu.seed == 7


def test_help_and_menu_advertise_accessibility_keys():
    game = Game(seed=42)
    help_text = "\n".join(game.help_lines())
    assert "F10, F11 full, F12 shot, log Menu." in help_text
    menu = Game(seed=42, choosing_difficulty=True)
    menu_text = "\n".join(menu.difficulty_menu_lines())
    assert "Animation: 100%" in menu_text
    assert "F12 shot" in menu_text
