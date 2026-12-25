"""i18n scaffolding + pt-BR: table, fallback, persistence, layout."""

import json
import os
import re

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.i18n import (
    STRINGS,
    coverage,
    normalize_language,
    translate,
)
from aetherfall.core.menu import text_max_width, wrap_line
from aetherfall.core.palette import (
    load_language_preference,
    load_palette_preference,
    save_language_preference,
    save_palette_preference,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, controls_text
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    overlay_panel_rect,
    parse_cli_args,
)
from aetherfall.sprites import minimap_rect


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def test_normalize_language():
    assert normalize_language("pt") == "pt"
    assert normalize_language("pt-BR") == "pt"
    assert normalize_language("EN_us") == "en"
    assert normalize_language("fr") == "en"
    assert normalize_language(None) == "en"
    assert normalize_language(42) == "en"


def test_string_table_parity_and_placeholders():
    assert set(STRINGS["pt"]) == set(STRINGS["en"])
    assert coverage("pt") == 1.0
    assert coverage("en") == 1.0
    placeholder = re.compile(r"\{(\w+)\}")
    for key, english in STRINGS["en"].items():
        assert placeholder.findall(english) == placeholder.findall(
            STRINGS["pt"][key]
        ), key


def test_translate_fallbacks(monkeypatch):
    assert translate("pt", "menu_choose") == "Escolha a dificuldade"
    assert translate("xx", "menu_choose") == "Choose difficulty"
    assert translate("pt", "no_such_key") == "no_such_key"
    # A key missing from pt falls back to English, never blank.
    monkeypatch.delitem(STRINGS["pt"], "menu_choose")
    assert translate("pt", "menu_choose") == "Choose difficulty"
    # Missing placeholder value degrades to the template.
    assert translate("pt", "seed") == "Semente: {seed}"
    assert translate("pt", "seed", seed=7) == "Semente: 7"


def test_language_preference_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    assert load_language_preference(path) == "en"
    assert save_palette_preference("colorblind", path)
    assert save_language_preference("pt-BR", path)
    assert load_language_preference(path) == "pt"
    # Other preferences sharing the file are preserved.
    assert load_palette_preference(path) == "colorblind"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["language"] == "pt"
    path.write_text("{corrupt", encoding="utf-8")
    assert load_language_preference(path) == "en"


def test_cli_lang():
    assert parse_cli_args(["--lang", "pt"]).lang == "pt"
    assert parse_cli_args(["--lang", "en"]).lang == "en"
    assert parse_cli_args([]).lang is None
    with pytest.raises(SystemExit):
        parse_cli_args(["--lang", "fr"])


def test_portuguese_surfaces():
    game = Game(seed=1234, choosing_difficulty=True, lang="pt")
    menu = game.difficulty_menu_lines()
    assert menu[0] == "PASSO 1 — ESCOLHA SEU HERÓI"
    assert any("Semente: 1234" in line for line in menu)
    assert any("Idioma: Português" in line for line in menu)
    hud = "\n".join(game.hud_lines())
    assert "Nv. 1" in hud and "Inim.:" in hud
    assert "Cura: 1" in hud
    help_text = "\n".join(game.help_lines())
    assert "Ajuda — controles e regras" in help_text
    assert "Objetivo: ache a escada" in help_text
    assert game.inventory_lines()[0].startswith("Inventário")
    assert game.records_lines()[0].startswith("Recordes")
    assert game.death_banner_lines()[0] == "Você caiu"
    assert game.log[0].startswith("Você desce em Aetherfall")
    assert "mira" in controls_text(dict(DEFAULT_KEYBINDINGS), "pt")
    # English default is unchanged.
    english = Game(seed=1234, choosing_difficulty=True)
    assert english.difficulty_menu_lines()[0] == (
        "STEP 1 — CHOOSE YOUR HERO"
    )
    assert "Heal 1" in "\n".join(english.hud_lines())


def test_language_not_saved_in_run(tmp_path):
    game = Game(seed=1234, lang="pt")
    assert "lang" not in game.to_save_data()
    assert "language" not in game.to_save_data()
    path = tmp_path / "save.json"
    game.save_to_file(path)
    loaded = Game.load_from_file(path)
    assert loaded.lang == "en"  # front end reapplies the preference


@pytest.mark.parametrize("large_text", [False, True])
def test_portuguese_layout_fits_both_text_sizes(large_text):
    game = Game(
        seed=1234,
        choosing_difficulty=True,
        lang="pt",
        large_text=large_text,
    )
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    # Menu lines fit or wrap inside the menu panel text width.
    for line in game.difficulty_menu_lines():
        rows = wrap_line(
            line, text_max_width(large_text), lambda s: font.size(s)[0]
        )
        for row in rows:
            assert font.size(row)[0] <= text_max_width(large_text), row
    if not large_text:
        assert all(
            font.size(line)[0] <= text_max_width(False)
            for line in game.difficulty_menu_lines()
        )
    # Help/inventory overlays fit their panel.
    for lines in (game.help_lines(), game.inventory_lines()):
        (left, top, width, height), _spacing = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
        assert 0 <= top and top + height <= (
            GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT
        )
        for line in lines:
            assert font.size(line)[0] <= width - 48, line
    # HUD lines fit beside the minimap.
    game.inventory.update(
        {"stun_bomb": 2, "frost_bomb": 1, "blink_scroll": 1,
         "brass_key": 1}
    )
    minimap_left = minimap_rect(
        GRID_WIDTH,
        GRID_HEIGHT,
        GRID_WIDTH * TILE_SIZE,
        GRID_HEIGHT * TILE_SIZE,
    )[0]
    for line in game.hud_lines():
        assert font.size(line)[0] < minimap_left - 16, line


def test_draw_portuguese_menu_and_hud():
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for large_text in (False, True):
        game = Game(
            seed=1234,
            choosing_difficulty=True,
            lang="pt",
            large_text=large_text,
        )
        draw(screen, game, font, now_ms=5_000)
        game.choosing_difficulty = False
        game.overlay = "help"
        draw(screen, game, font, now_ms=5_000)
