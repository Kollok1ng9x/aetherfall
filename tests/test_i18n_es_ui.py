"""Spanish (es) UI table: full coverage of the i18n string table.

Lore/main-quest Spanish shipped earlier (``test_i18n_es.py``), but
the UI table in ``core/i18n.py`` only had en/pt, so a player who
picked Español got Spanish lore over an English UI. This file pins
the completed table: exact key parity with en/pt, placeholder
parity, Spanish plural rules and count formatting, and real
Spanish surfaces (menu/HUD/help) at both text sizes.
"""

import os
import re

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.i18n import (
    LANGUAGE_LABELS,
    LANGUAGES,
    STRINGS,
    coverage,
    format_count,
    normalize_language,
    plural_category,
    translate,
    translate_plural,
)
from aetherfall.core.menu import text_max_width, wrap_line
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, controls_text
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    overlay_panel_rect,
)
from aetherfall.sprites import minimap_rect


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def test_spanish_ui_table_parity_and_coverage():
    assert "es" in LANGUAGES
    assert set(STRINGS) == set(LANGUAGES) == {"en", "pt", "es"}
    assert set(STRINGS["es"]) == set(STRINGS["en"]) == set(STRINGS["pt"])
    assert all(value.strip() for value in STRINGS["es"].values())
    assert coverage("es") == 1.0
    assert coverage("es-ES") == 1.0
    assert coverage("es_MX") == 1.0
    assert LANGUAGE_LABELS["es"] == "Español"


def test_spanish_placeholders_match_english():
    placeholder = re.compile(r"\{(\w+)\}")
    for key, english in STRINGS["en"].items():
        assert placeholder.findall(english) == placeholder.findall(
            STRINGS["es"][key]
        ), key


def test_spanish_is_a_real_translation():
    # Only "normal" (brightness/animation labels) is spelled the
    # same in both languages; everything else must differ, so a
    # copied English table can never pass as Spanish.
    differing = sum(
        1 for key in STRINGS["en"] if STRINGS["es"][key] != STRINGS["en"][key]
    )
    assert differing >= len(STRINGS["en"]) - 2


def test_spanish_normalize_and_fallbacks(monkeypatch):
    assert normalize_language("es") == "es"
    assert normalize_language("es-ES") == "es"
    assert normalize_language("ES_mx") == "es"
    assert normalize_language("fr") == "en"
    assert translate("es", "menu_choose") == "Elige la dificultad"
    assert translate("menu_choose", "es") == "Elige la dificultad"
    assert translate("es", "no_such_key") == "no_such_key"
    # A key missing from es falls back to English, never blank.
    monkeypatch.delitem(STRINGS["es"], "menu_choose")
    assert translate("es", "menu_choose") == "Choose difficulty"
    # Missing placeholder value degrades to the template.
    assert translate("es", "seed") == "Semilla: {seed}"
    assert translate("es", "seed", seed=7) == "Semilla: 7"


def test_spanish_plural_rules_and_count_format():
    # Spanish cardinals: "one" only at exactly 1, like English.
    assert [plural_category("es", n) for n in (0, 1, 2, 11)] == [
        "other",
        "one",
        "other",
        "other",
    ]
    assert plural_category("es", -1) == "other"
    assert plural_category("es", "1") == "other"
    assert plural_category("es", True) == "other"
    assert translate_plural("count.enemies", "es", 0) == "0 enemigos"
    assert translate_plural("count.enemies", "es", 1) == "1 enemigo"
    assert translate_plural("count.enemies", "es", 2) == "2 enemigos"
    assert translate_plural("count.potions", "es", 3) == "3 pociones"
    assert format_count("es", 1234567) == "1.234.567"
    assert (
        translate_plural("count.kills", "es", 1234)
        == "1.234 enemigos derrotados"
    )
    # Every count phrase ships both categories in Spanish too.
    bases = {
        key.rsplit(".", 1)[0]
        for key in STRINGS["en"]
        if key.startswith("count.")
    }
    for base in bases:
        assert f"{base}.one" in STRINGS["es"]
        assert f"{base}.other" in STRINGS["es"]


def test_spanish_surfaces():
    game = Game(seed=1234, choosing_difficulty=True, lang="es")
    menu = game.difficulty_menu_lines()
    assert menu[0] == "PASO 1 — ELIGE TU HÉROE"
    assert any("Semilla: 1234" in line for line in menu)
    assert any("Idioma: Español" in line for line in menu)
    hud = "\n".join(game.hud_lines())
    assert "Nv. 1" in hud and "Enem.:" in hud
    assert "Cura: 1" in hud
    help_text = "\n".join(game.help_lines())
    assert "Ayuda — controles y reglas" in help_text
    assert "Objetivo: encuentra las escaleras" in help_text
    assert game.inventory_lines()[0].startswith("Inventario")
    assert game.records_lines()[0].startswith("Récords")
    assert game.death_banner_lines()[0] == "Has caído"
    assert game.log[0].startswith("Bajas a Aetherfall")
    assert "apuntar" in controls_text(dict(DEFAULT_KEYBINDINGS), "es")
    # Tutorial prompts come from the same table.
    tutorial = Game(seed=1234, tutorial=True, lang="es")
    assert "Bienvenido a Aetherfall" in tutorial.log[0]
    assert tutorial.log[-1].startswith("Lección 1/5: Muévete con")
    # English default is unchanged.
    english = Game(seed=1234, choosing_difficulty=True)
    assert english.difficulty_menu_lines()[0] == (
        "STEP 1 — CHOOSE YOUR HERO"
    )


@pytest.mark.parametrize("large_text", [False, True])
def test_spanish_layout_fits_both_text_sizes(large_text):
    game = Game(
        seed=1234,
        choosing_difficulty=True,
        lang="es",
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


def test_draw_spanish_menu_and_hud():
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for large_text in (False, True):
        game = Game(
            seed=1234,
            choosing_difficulty=True,
            lang="es",
            large_text=large_text,
        )
        draw(screen, game, font, now_ms=5_000)
        game.choosing_difficulty = False
        game.overlay = "help"
        draw(screen, game, font, now_ms=5_000)
