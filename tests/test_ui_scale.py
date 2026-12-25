"""Tests for the UI text scale setting: 100/125/150% HUD/menu text."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.palette import (
    load_large_text_preference,
    load_palette_preference,
    load_ui_scale_preference,
    save_large_text_preference,
    save_palette_preference,
    save_ui_scale_preference,
)
from aetherfall.core.ui_scale import (
    hud_height,
    next_ui_scale,
    normalize_ui_scale,
    ui_font_size,
    wrap_line,
    wrap_lines,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    TILE_SIZE,
    Game,
    _scaled_panel,
    draw,
    handle_key,
    logical_size,
    parse_cli_args,
)
from aetherfall.sprites import minimap_rect


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(logical_size(100))
    yield
    pygame.display.set_mode(logical_size(100))


def test_normalize_and_cycle():
    assert normalize_ui_scale(100) == 100
    assert normalize_ui_scale(125) == 125
    assert normalize_ui_scale(150.0) == 150
    assert normalize_ui_scale("125") == 125
    for bad in (None, True, 0, 110, 200, "big", [125]):
        assert normalize_ui_scale(bad) == 100
    assert next_ui_scale(100) == 125
    assert next_ui_scale(125) == 150
    assert next_ui_scale(150) == 100
    assert next_ui_scale("junk") == 125


def test_font_size_and_large_text_cap():
    assert [ui_font_size(s) for s in (100, 125, 150)] == [20, 25, 30]
    # Large text floors at 24px bold and caps at 30px, never 36px.
    assert [ui_font_size(s, large_text=True) for s in (100, 125, 150)] == [
        24,
        25,
        30,
    ]
    assert hud_height(100) == 176
    assert hud_height(125) > hud_height(100)
    assert hud_height(150) > hud_height(125)
    # Board size never changes; only the HUD strip grows.
    assert logical_size(100) == (GRID_WIDTH * TILE_SIZE, 672 + 176)
    assert logical_size(150)[0] == GRID_WIDTH * TILE_SIZE
    assert logical_size(150)[1] == 672 + hud_height(150)


def test_preference_round_trip_and_sharing(tmp_path):
    path = tmp_path / "settings.json"
    assert load_ui_scale_preference(path) == 100
    assert save_ui_scale_preference(150, path)
    assert load_ui_scale_preference(path) == 150
    save_palette_preference("colorblind", path)
    save_large_text_preference(True, path)
    assert load_ui_scale_preference(path) == 150
    assert load_palette_preference(path) == "colorblind"
    assert load_large_text_preference(path) is True
    assert json.loads(path.read_text(encoding="utf-8"))["ui_scale"] == 150
    path.write_text('{"ui_scale": 999}', encoding="utf-8")
    assert load_ui_scale_preference(path) == 100
    path.write_text("not json", encoding="utf-8")
    assert load_ui_scale_preference(path) == 100


def test_cycle_is_free_and_persists(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=42, palette_path=path)
    turns = game.turn_count
    assert game.cycle_ui_scale() == 125
    assert game.turn_count == turns
    assert load_ui_scale_preference(path) == 125
    assert game.cycle_ui_scale() == 150
    assert game.cycle_ui_scale() == 100
    assert "UI scale: 100%" in game.log[-1]


def test_f7_menu_game_and_cli():
    assert DEFAULT_KEYBINDINGS["ui_scale"] == (pygame.K_INSERT,)
    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_INSERT, game)
    assert game.ui_scale == 125
    assert game.choosing_difficulty  # menu stays open
    assert any(
        "UI scale: 125%" in line for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_2, game)
    turns = game.turn_count
    handle_key(pygame.K_INSERT, game)
    assert game.ui_scale == 150
    assert game.turn_count == turns  # free action in game too
    assert parse_cli_args(["--ui-scale", "150"]).ui_scale == 150
    assert parse_cli_args([]).ui_scale is None
    with pytest.raises(SystemExit):
        parse_cli_args(["--ui-scale", "110"])


def test_wrap_line_and_lines():
    measure = len  # 1 unit per character
    assert wrap_line("one two three", 7, measure) == ["one two", "three"]
    assert wrap_line("short", 10, measure) == ["short"]
    assert wrap_line("", 10, measure) == [""]
    # A word wider than the column hard-splits instead of overflowing.
    assert wrap_line("abcdefghij", 4, measure) == ["abcd", "efgh", "ij"]
    rows = wrap_lines(["aa bb", "cc"], 3, measure)
    assert rows == [("aa", 0), ("bb", 0), ("cc", 1)]


@pytest.mark.parametrize("scale", [125, 150])
@pytest.mark.parametrize("large_text", [False, True])
def test_scaled_hud_rows_fit_beside_minimap(scale, large_text):
    game = Game(seed=1234, ui_scale=scale, large_text=large_text)
    font = pygame.font.SysFont(
        None, ui_font_size(scale, large_text=large_text), bold=large_text
    )
    lines = game.hud_lines()
    kept = lines[:-2] if large_text else lines[:-1]
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE,
        GRID_HEIGHT * TILE_SIZE,
    )[0]
    rows = wrap_lines(
        kept + ["TARGET: Skeleton Archer — 5.0 tiles, HP 10/10"]
        + game.log[-1:],
        minimap_left - 24,
        lambda text: font.size(text)[0],
    )
    for row, _source in rows:
        assert font.size(row)[0] <= minimap_left - 24, row
    spacing = round(ui_font_size(scale, large_text=large_text) * 0.88)
    assert 6 + len(rows) * spacing <= hud_height(scale)


@pytest.mark.parametrize("scale", [100, 125, 150])
@pytest.mark.parametrize("large_text", [False, True])
def test_draw_all_scales_both_renderers(scale, large_text):
    screen = pygame.Surface(logical_size(scale))
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            game = Game(
                seed=1234, ui_scale=scale, large_text=large_text,
                choosing_difficulty=True, palette=palette,
            )
            draw(screen, game, font, renderer=renderer)
            game.choosing_difficulty = False
            draw(screen, game, font, renderer=renderer)
            game.overlay = "help"
            draw(screen, game, font, renderer=renderer)
            game.overlay = None
            game.player.hp = 0
            draw(screen, game, font, renderer=renderer)


@pytest.mark.parametrize("scale", [125, 150])
@pytest.mark.parametrize("large_text", [False, True])
def test_scaled_panels_fit_window(scale, large_text):
    game = Game(
        seed=1234, ui_scale=scale, large_text=large_text,
        choosing_difficulty=True,
    )
    screen_height = logical_size(scale)[1]
    for lines in (
        game.difficulty_menu_lines(),
        game.help_lines(),
        game.inventory_lines(),
        game.death_banner_lines(),
    ):
        _font, rows, (_l, top, _width, height), _spacing = _scaled_panel(
            lines, game, screen_height,
            width=GRID_WIDTH * TILE_SIZE - 32,
            spacing_extra=6, height_pad=56,
        )
        assert top >= 0
        assert top + height <= screen_height
        # Wrapping loses no words: every source word survives.
        assert " ".join(row for row, _s in rows).split() == (
            " ".join(lines).split()
        )


def test_scale_survives_restart_and_load(tmp_path, monkeypatch):
    save_path = tmp_path / "savegame.json"
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(save_path))
    game = Game(seed=42, ui_scale=150)
    game.save_to_file()
    loaded = handle_key(pygame.K_F9, game)
    assert loaded.ui_scale == 150
    fresh = handle_key(pygame.K_r, game)
    assert fresh.ui_scale == 150
    # Front-end preference: never stored in the run save.
    assert "ui_scale" not in game.to_save_data()
