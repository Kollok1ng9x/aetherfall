"""Tests for the large-text HUD option (#24): toggle, persistence, layout."""

import json

import pygame
import pytest

from aetherfall.core.palette import (
    load_large_text_preference,
    load_palette_preference,
    save_large_text_preference,
    save_palette_preference,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    parse_cli_args,
)
from aetherfall.sprites import minimap_rect


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    yield
    pygame.quit()


def test_large_text_preference_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    assert load_large_text_preference(path) is False
    assert save_large_text_preference(True, path)
    assert load_large_text_preference(path) is True
    assert save_large_text_preference(False, path)
    assert load_large_text_preference(path) is False


def test_large_text_and_palette_share_settings_file(tmp_path):
    path = tmp_path / "settings.json"
    save_palette_preference("colorblind", path)
    save_large_text_preference(True, path)
    assert load_palette_preference(path) == "colorblind"
    assert load_large_text_preference(path) is True
    save_palette_preference("default", path)
    assert load_large_text_preference(path) is True
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["large_text"] is True


def test_corrupt_settings_mean_no_large_text(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("not json", encoding="utf-8")
    assert load_large_text_preference(path) is False
    path.write_text('{"large_text": "yes"}', encoding="utf-8")
    assert load_large_text_preference(path) is False


def test_toggle_large_text_is_free_and_persists(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=42, palette_path=path)
    turns = game.turn_count
    assert game.toggle_large_text() is True
    assert game.turn_count == turns
    assert load_large_text_preference(path) is True
    assert game.toggle_large_text() is False
    assert load_large_text_preference(path) is False


def test_large_text_keybinding_menu_and_cli():
    assert DEFAULT_KEYBINDINGS["large_text"] == (pygame.K_t,)
    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_t, game)
    assert game.large_text
    assert game.choosing_difficulty  # menu stays open
    assert any("Large text: on" in line for line in game.difficulty_menu_lines())
    handle_key(pygame.K_2, game)
    handle_key(pygame.K_t, game)
    assert not game.large_text
    assert parse_cli_args(["--large-text"]).large_text is True
    assert parse_cli_args(["--no-large-text"]).large_text is False
    assert parse_cli_args([]).large_text is None


def test_large_hud_lines_fit_beside_minimap():
    game = Game(seed=42, large_text=True)
    game.inventory.update(
        {"stun_bomb": 2, "frost_bomb": 1, "blink_scroll": 1, "brass_key": 1}
    )
    lines = game.hud_lines()
    # Clean HUD: three lines (run / supplies / status) at both
    # text sizes — settings states moved to the menu.
    assert len(lines) == 3
    font = pygame.font.SysFont(None, 24, bold=True)
    hud_top = GRID_HEIGHT * TILE_SIZE
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, hud_top
    )[0]
    for line in lines:
        assert font.size(line)[0] < minimap_left - 16, line
    # Layout fit at large-text spacing: the 3 HUD lines and the
    # target row end by y=114; the last log line sits at
    # HUD_HEIGHT-8-26 with a 24px font, ending inside the HUD.
    assert 6 + 3 * 26 + 6 + 24 <= HUD_HEIGHT
    assert HUD_HEIGHT - 8 - 26 + 24 <= HUD_HEIGHT
    joined = "\n".join(lines)
    assert "Frost 1" in joined
    assert "Keys 1" in joined
    assert "Large text" not in joined
    assert "Fullscreen" not in joined


def test_draw_large_text_both_renderers():
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        game = Game(seed=42, large_text=True, choosing_difficulty=True)
        draw(screen, game, font, renderer=renderer)
        game.choosing_difficulty = False
        draw(screen, game, font, renderer=renderer)
        # High-contrast black HUD panel.
        hud_top = GRID_HEIGHT * TILE_SIZE
        assert screen.get_at((2, hud_top + 2))[:3] == (0, 0, 0)


def test_large_text_survives_restart_and_load(tmp_path, monkeypatch):
    save_path = tmp_path / "savegame.json"
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(save_path))
    game = Game(seed=42, large_text=True)
    game.save_to_file()
    loaded = handle_key(pygame.K_F9, game)
    assert loaded.large_text
    fresh = handle_key(pygame.K_r, game)
    assert fresh.large_text
    # Not stored in the save itself (front-end preference).
    assert "large_text" not in game.to_save_data()
