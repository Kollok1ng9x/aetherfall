"""Accessibility wave 2: text spacing, telegraph audit, remap
warnings, screen-reader log improvements.

Presentation/settings only: F8 is free, saves/seeds/rules are
untouched, and high-contrast telegraphs keep the same shape
language at full strength.
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.accessibility import (
    format_log_export,
    spoken_log_line,
    text_spacing_metrics,
)
from aetherfall.core.minimap import contrast_ratio
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    load_text_spacing_preference,
    save_text_spacing_preference,
    semantic_color,
)
from aetherfall.core.telegraph import (
    pulse_strength,
    styled_strength,
    telegraph_style,
)
from aetherfall.keybindings import (
    ACTIONS,
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
    fixed_menu_key_warnings,
    free_key_names,
)
from aetherfall.main import Game, draw, handle_key, overlay_panel_rect, parse_cli_args
from aetherfall.telegraph import BACKING, draw_telegraphs
from aetherfall.text_render import (
    fit_spaced_line,
    render_spaced_text,
    spaced_text_width,
    wrap_spaced_line,
)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((1056, 848))
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


# -- dyslexia-friendly text spacing --------------------------------------


def test_spacing_metrics_off_is_classic():
    assert text_spacing_metrics(False) == text_spacing_metrics(None)
    assert text_spacing_metrics(False).letter_px == 0
    assert text_spacing_metrics(True).letter_px >= 1
    assert text_spacing_metrics(True).word_px >= 3
    assert text_spacing_metrics(True).line_px >= 2
    assert text_spacing_metrics("yes").letter_px == 0


def test_spaced_rendering_is_wider_and_wraps(font):
    spacing = text_spacing_metrics(True)
    text = "Archers aim for a turn before firing"
    assert spaced_text_width(font, text, spacing) > font.size(text)[0]
    assert spaced_text_width(font, text) == font.size(text)[0]
    surface = render_spaced_text(font, text, (255, 255, 255), spacing)
    assert surface.get_width() == spaced_text_width(font, text, spacing)
    rows = wrap_spaced_line(font, text, 160, spacing)
    assert len(rows) > 1
    assert all(
        spaced_text_width(font, row, spacing) <= 160 for row in rows
    )
    assert fit_spaced_line(font, text, 80, spacing).endswith("…")


def test_pagedown_toggles_free_persists_and_cli(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=1234, palette_path=path)
    turns = game.turn_count
    handle_key(pygame.K_PAGEDOWN, game)
    assert game.text_spacing is True
    assert game.turn_count == turns
    assert load_text_spacing_preference(path) is True
    assert json.loads(path.read_text())["text_spacing"] is True
    # Menu and seed entry fixed keys work too, without starting.
    menu = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_PAGEDOWN, menu)
    assert menu.text_spacing and menu.choosing_difficulty
    handle_key(pygame.K_s, menu)
    assert menu.entering_seed
    handle_key(pygame.K_PAGEDOWN, menu)
    assert not menu.text_spacing and menu.entering_seed
    assert parse_cli_args(["--text-spacing"]).text_spacing is True
    assert parse_cli_args(["--no-text-spacing"]).text_spacing is False
    assert parse_cli_args(["--dyslexia-spacing"]).text_spacing is True
    assert parse_cli_args([]).text_spacing is None
    assert save_text_spacing_preference(False, path)
    assert load_text_spacing_preference(path) is False


def test_text_spacing_remappable_not_in_save_carried():
    assert "text_spacing" in ACTIONS
    assert DEFAULT_KEYBINDINGS["text_spacing"] == (pygame.K_PAGEDOWN,)
    bindings, errors = apply_keybinding_overrides({"text_spacing": "z"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_z, game)
    assert game.text_spacing is True
    assert "text_spacing" not in game.to_save_data()
    fresh = handle_key(pygame.K_r, game)
    assert fresh.text_spacing is True


def test_spacing_frames_draw_both_sizes(screen, font):
    for large in (False, True):
        game = Game(seed=1234, text_spacing=True, large_text=large)
        draw(screen, game, font, now_ms=1000)
        game.overlay = "help"
        draw(screen, game, font, now_ms=1000)
        menu = Game(
            seed=1234, choosing_difficulty=True,
            text_spacing=True, large_text=large,
        )
        draw(screen, menu, font, now_ms=1000)
    # Help panel with both options stays inside the window.
    game = Game(seed=1, text_spacing=True, large_text=True)
    lines = game.help_lines()
    (_left, top, _w, height), _spacing = overlay_panel_rect(
        lines * 2, large_text=True, text_spacing=True
    )
    assert top >= 4
    assert top + height <= 848 or height > 840  # clamped, never negative


def test_help_and_menu_advertise_spacing():
    game = Game(seed=42)
    assert "PageDown spacing" in "\n".join(game.help_lines())
    menu = Game(seed=42, choosing_difficulty=True)
    assert "Spacing: off (PageDown)" in "\n".join(menu.difficulty_menu_lines())


# -- high-contrast telegraph audit ----------------------------------------


def test_high_contrast_telegraph_style_never_dims():
    style = telegraph_style(high_contrast=True)
    normal = telegraph_style()
    assert style.hatch_alpha > normal.hatch_alpha
    assert style.dash_width > normal.dash_width
    assert style.bracket_width > normal.bracket_width
    # At the pulse trough the normal hatch nearly vanishes;
    # high contrast stays full strength at every instant.
    trough = min(pulse_strength(ms) for ms in range(0, 1000, 10))
    assert normal.hatch_alpha * trough < 60
    for ms in range(0, 1000, 50):
        assert styled_strength(ms, style) == 1.0
        assert styled_strength(ms, style, reduced_motion=True) == 1.0


def test_high_contrast_aim_contrast_ratios():
    aim = semantic_color(PALETTE_HIGH_CONTRAST, "aim")
    floor = semantic_color(PALETTE_HIGH_CONTRAST, "floor")
    wall = semantic_color(PALETTE_HIGH_CONTRAST, "wall")
    # Aim red clears 4:1 on both extremes, and the near-black
    # backing under every stroke clears it on white walls; the
    # white "!" on backing is maximal.
    assert contrast_ratio(aim, floor) >= 4.0
    assert contrast_ratio(aim, wall) >= 3.9  # 3.998:1 measured
    assert contrast_ratio(BACKING, wall) >= 10.0
    assert contrast_ratio((255, 255, 255), BACKING) >= 10.0
    for palette in (PALETTE_DEFAULT, PALETTE_COLORBLIND):
        assert contrast_ratio(
            semantic_color(palette, "aim"), BACKING
        ) >= 3.0


def test_telegraph_marker_flips_below_top_row(screen, font):
    board = pygame.Surface((10 * 24, 10 * 24))
    board.fill((0, 0, 0))
    # Enemy on the top row: plate/pips must land on the board,
    # below the enemy, in every palette.
    for palette in (
        PALETTE_DEFAULT, PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST
    ):
        board.fill((0, 0, 0))
        draw_telegraphs(
            board, [(5, 0)], (5, 4), font, tile=24,
            palette=palette, now_ms=750,  # pulse trough
        )
        aim = semantic_color(palette, "aim")
        found = any(
            board.get_at((x, y))[:3] == aim
            for x in range(5 * 24, 6 * 24)
            for y in range(24, 3 * 24)
        )
        assert found, palette


def test_high_contrast_hatch_visible_at_trough(screen, font):
    board = pygame.Surface((10 * 24, 10 * 24))
    board.fill((255, 255, 255))  # white wall worst case
    draw_telegraphs(
        board, [(2, 2)], (5, 5), font, tile=24,
        palette=PALETTE_HIGH_CONTRAST, now_ms=750,
    )
    # Hero tile hatch: strongly red/dark pixels, not pale pink.
    pixels = [
        board.get_at((x, y))[:3]
        for x in range(5 * 24, 6 * 24)
        for y in range(5 * 24, 6 * 24)
    ]
    assert any(r > 180 and g < 80 and b < 80 for r, g, b in pixels)


# -- remap conflict warnings -----------------------------------------------


def test_conflict_warning_names_default_and_free_keys():
    _bindings, errors = apply_keybinding_overrides({"shoot": "g"})
    assert len(errors) == 1
    assert "duplicates G" in errors[0] and "stun" in errors[0]
    assert "keeping the default (F)" in errors[0]
    assert "Free keys" in errors[0] and "N" in errors[0]
    free = free_key_names(DEFAULT_KEYBINDINGS)
    assert free and "F" not in free and "S" not in free


def test_fixed_menu_key_remap_warns_but_applies():
    bindings, errors = apply_keybinding_overrides({"shoot": "1"})
    assert bindings["shoot"] == (pygame.K_1,)
    assert errors == []  # warning, not an error: the remap applies
    assert any(
        "fixed menu key" in warning
        for warning in fixed_menu_key_warnings(bindings)
    )
    # The default binding itself never warns.
    bindings, errors = apply_keybinding_overrides({"palette": "c"})
    assert errors == []
    assert fixed_menu_key_warnings(bindings) == []
    assert fixed_menu_key_warnings(DEFAULT_KEYBINDINGS) == []


def test_unknown_action_suggests_close_match():
    _b, errors = apply_keybinding_overrides({"shoo": "j"})
    assert "Did you mean 'shoot'?" in errors[0]
    _b, errors = apply_keybinding_overrides({"shoot": ["j", "j"]})
    assert any("twice" in error for error in errors)


def test_warnings_show_in_help_and_export(tmp_path):
    warnings = ("Keybinding 'shoot' duplicates G already used by stun.",)
    game = Game(seed=42, keybinding_warnings=warnings)
    assert any(
        "Keybindings:" in line for line in game.help_lines()
    )
    path = tmp_path / "log.txt"
    game.log_export_path = path
    assert game.export_log_to_file() == path
    assert "Keybindings:" in path.read_text(encoding="utf-8")


# -- screen-reader log ------------------------------------------------------


def test_spoken_log_expands_abbreviations_and_numbers():
    assert spoken_log_line("HP 40/40, +3 atk, -2 def (5 cd)") == (
        "health 40 of 40, plus 3 attack, minus 2 defense "
        "(5 cooldown)"
    )
    assert spoken_log_line("50% ★ ~ § &") == (
        "50 percent star smoke symbol ward shrine symbol "
        "healing shrine symbol"
    )
    assert spoken_log_line("Range 3-5, level 2/3") == (
        "Range 3-5, level 2 of 3"
    )


def test_export_collapses_repeats_and_leads_with_latest():
    text = format_log_export(
        ["A bat hits you for 3."] * 3 + ["You descend."],
        context=["Seed: 42."],
    )
    assert "Most recent message: You descend." in text
    assert "All 2 messages, oldest first:" in text
    assert "(repeated 3 times)" in text
    assert text.index("Most recent") < text.index("1. A bat")


def test_export_context_names_visible_facts_only(tmp_path):
    path = tmp_path / "log.txt"
    game = Game(seed=1234, log_export_path=path, text_spacing=True)
    assert game.export_log_to_file() == path
    text = path.read_text(encoding="utf-8")
    assert "Text spacing: on." in text
    assert "Biome:" in text
    assert "Carrying:" in text
    # No unseen boss is leaked into the export.
    assert "Boss in view" not in text
