"""Menu clarity pass: step-by-step start menu + arrow-key cursor.

The menu must read as STEP 1 hero, STEP 2 difficulty, STEP 3
Enter, with a short HOW TO PLAY block and the secondary settings
grouped under MORE OPTIONS. Up/Down move a visible highlight
(landing on a row selects it), Left/Right cycle within a section,
Enter starts on the highlighted difficulty, and the old shortcut
keys (4/5/6 class, 1/2/3 difficulty, S seed, D daily) keep
working. Presentation/navigation only: no gameplay or save
changes.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.menu import menu_layout, text_max_width, wrap_line
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
)

BOARD = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def test_menu_reads_as_three_steps_with_how_to_play():
    game = Game(seed=1234, choosing_difficulty=True)
    lines = game.difficulty_menu_lines()
    text = "\n".join(lines)
    step1 = lines.index("STEP 1 — CHOOSE YOUR HERO")
    step2 = lines.index("STEP 2 — CHOOSE DIFFICULTY")
    step3 = lines.index("STEP 3 — PRESS ENTER TO START")
    assert step1 < step2 < step3
    # Class rows sit inside step 1, difficulty rows inside step 2.
    assert any("Wanderer" in line for line in lines[step1:step2])
    assert any("Hard" in line for line in lines[step2:step3])
    # Plain-language how-to and grouped secondary options.
    assert "Find the stairs" in text
    assert "walk into an enemy to attack it" in text
    assert "every 5 floors" in text
    more = lines.index("MORE OPTIONS — S seed, D daily seed")
    assert more > step3
    assert any("Palette:" in line for line in lines[more:])
    # Each option carries a plain description right on its row.
    assert any("Balanced delver" in line and "40 HP" in line for line in lines)
    assert any("Gentler enemies" in line for line in lines)
    assert any("Tougher, more numerous" in line for line in lines)


def test_menu_structure_rows_match_lines():
    game = Game(seed=1234, choosing_difficulty=True)
    lines, options, headers, selected = game._menu_build()
    assert lines == game.difficulty_menu_lines()
    assert len(options) == 10  # 7 classes + 3 difficulties
    assert lines[selected] == lines[options[0]]  # cursor starts on Wanderer
    for index in headers:
        assert (
            lines[index].startswith(("STEP", "HOW TO PLAY", "MORE OPTIONS"))
        )


def test_arrow_keys_move_highlight_and_select():
    game = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_DOWN, game)
    assert game.hero_class == "warden"  # landing on a class selects it
    handle_key(pygame.K_DOWN, game)
    assert game.hero_class == "pyromancer"
    handle_key(pygame.K_DOWN, game)
    assert game.hero_class == "shadow"
    handle_key(pygame.K_DOWN, game)
    assert game.hero_class == "stormcaller"
    handle_key(pygame.K_DOWN, game)
    assert game.hero_class == "ranger"
    handle_key(pygame.K_DOWN, game)
    assert game.hero_class == "paladin"
    handle_key(pygame.K_DOWN, game)
    assert game.menu_difficulty == "story"  # first difficulty row
    handle_key(pygame.K_DOWN, game)
    assert game.menu_difficulty == "normal"
    assert game.choosing_difficulty  # browsing never starts the run
    handle_key(pygame.K_UP, game)
    assert game.menu_difficulty == "story"
    # Wrap-around from the top lands on the last difficulty.
    for _ in range(8):  # story -> paladin -> ... -> wanderer -> hard
        game.menu_move_cursor(-1)
    assert game.menu_difficulty == "hard"


def test_left_right_cycle_within_section():
    game = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_RIGHT, game)
    assert game.hero_class == "warden"
    handle_key(pygame.K_LEFT, game)
    assert game.hero_class == "wanderer"
    game.menu_move_cursor(8)  # onto the Normal difficulty row
    assert game.menu_difficulty == "normal"
    handle_key(pygame.K_RIGHT, game)
    assert game.menu_difficulty == "hard"
    handle_key(pygame.K_LEFT, game)
    assert game.menu_difficulty == "normal"


def test_enter_starts_on_highlighted_difficulty():
    game = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_5, game)  # shortcut still picks the class
    assert game.hero_class == "warden"
    game.menu_move_cursor(8)  # cursor: warden row -> Hard row
    assert game.menu_difficulty == "hard"
    handle_key(pygame.K_RETURN, game)
    assert not game.choosing_difficulty
    assert game.difficulty == "hard"
    assert game.hero_class == "warden"
    # Plain Enter with no browsing still starts on Normal.
    fresh = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_RETURN, fresh)
    assert not fresh.choosing_difficulty and fresh.difficulty == "normal"


def test_number_shortcuts_still_start_immediately():
    game = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_3, game)
    assert not game.choosing_difficulty and game.difficulty == "hard"


def test_menu_state_is_never_saved():
    game = Game(seed=1234, choosing_difficulty=True)
    game.menu_move_cursor(2)
    data = game.to_save_data()
    assert "menu_cursor" not in data
    assert "menu_difficulty" not in data


def test_menu_fits_panel_at_both_text_sizes():
    for large in (False, True):
        game = Game(seed=1234, choosing_difficulty=True, large_text=large)
        font = pygame.font.SysFont(None, 24, bold=True) if large else (
            pygame.font.SysFont(None, 20)
        )
        visual_rows = 0
        for line in game.difficulty_menu_lines():
            rows = wrap_line(
                line, text_max_width(large), lambda s, f=font: f.size(s)[0]
            )
            visual_rows += len(rows)
            for row in rows:
                assert font.size(row)[0] <= text_max_width(large), row
        if not large:
            assert visual_rows == len(game.difficulty_menu_lines())
        layout = menu_layout(
            BOARD[0], BOARD[1], visual_rows, large_text=large
        )
        bottom = layout.rows_top + visual_rows * layout.row_spacing
        assert bottom <= layout.panel[1] + layout.panel[3], (large, bottom)


def test_draw_menu_all_palettes_and_renderers():
    screen = pygame.Surface(BOARD)
    font = pygame.font.SysFont(None, 20)
    for large in (False, True):
        for palette in ("default", "colorblind", "high_contrast"):
            for renderer in ("sprites", "shapes"):
                game = Game(
                    seed=1234, choosing_difficulty=True,
                    large_text=large, palette=palette,
                )
                game.menu_move_cursor(3)
                before = (game.turn_count, game.seed, game.hero_class)
                draw(screen, game, font, renderer=renderer, now_ms=5000)
                assert (game.turn_count, game.seed, game.hero_class) == before


# -- visual hierarchy: the settings block reads quieter, never unreadable ----


def test_secondary_start_is_the_last_heading():
    from aetherfall.core.menu import secondary_start

    game = Game(seed=1234, choosing_difficulty=True)
    lines, _options, headers, _selected = game._menu_build()
    start = secondary_start(headers)
    assert start == max(headers)
    assert lines[start].startswith("MORE OPTIONS")
    assert secondary_start(()) is None


@pytest.mark.parametrize(
    "body",
    [(230, 230, 235), (255, 255, 255), (200, 200, 210), (170, 170, 180)],
)
def test_secondary_text_keeps_aa_contrast_and_never_brightens(body):
    from aetherfall.core.menu import MIN_SECONDARY_CONTRAST, secondary_text_color
    from aetherfall.core.minimap import contrast_ratio

    background = (18, 18, 30)  # the menu panel fill
    dimmed = secondary_text_color(body, background)
    assert all(d <= b for d, b in zip(dimmed, body, strict=True))
    assert contrast_ratio(dimmed, background) >= min(
        MIN_SECONDARY_CONTRAST, contrast_ratio(body, background)
    )


def test_secondary_text_is_a_real_step_dimmer_for_normal_text():
    from aetherfall.core.menu import secondary_text_color

    body = (230, 230, 235)
    assert secondary_text_color(body, (18, 18, 30)) != body


def test_large_text_menu_is_never_dimmed():
    from aetherfall.core.menu import secondary_text_color

    # Large text is the high-contrast mode: full white stays full white.
    assert secondary_text_color(
        (255, 255, 255), (0, 0, 0), large_text=True
    ) == (255, 255, 255)


def test_unreadable_body_color_is_returned_unchanged():
    from aetherfall.core.menu import secondary_text_color

    # Already below AA on this background: dimming could only make it worse.
    assert secondary_text_color((40, 40, 50), (18, 18, 30)) == (40, 40, 50)


def test_sound_music_fullscreen_sprite_settings_are_separated():
    game = Game(seed=1234, choosing_difficulty=True)
    line = next(
        row for row in game.difficulty_menu_lines()
        if row.startswith("Sound:")
    )
    # Regression: a stray blank line between two f-strings once glued
    # these together as "(F11 toggles)Sprite: ...".
    assert "(F11 toggles)  Sprite:" in line
    assert "toggles)Sprite" not in line


@pytest.mark.parametrize("large_text", [False, True])
def test_menu_still_draws_with_hierarchy(large_text):
    game = Game(seed=1234, choosing_difficulty=True)
    if large_text:
        game.toggle_large_text()
    screen = pygame.Surface(BOARD)
    draw(screen, game, pygame.font.SysFont(None, 20), renderer="sprites")
    assert screen.get_at((BOARD[0] // 2, 60)) != (0, 0, 0, 255)


# -- cached static backdrop: faster, pixel-identical ----------------------


@pytest.mark.parametrize("sprites_mode", [True, False])
def test_cached_backdrop_layer_is_pixel_identical_to_direct_paint(
    sprites_mode,
):
    from aetherfall import menu_render
    from aetherfall.core.palette import (
        PALETTE_COLORBLIND,
        PALETTE_DEFAULT,
        PALETTE_HIGH_CONTRAST,
    )
    from aetherfall.core.title_backdrop import backdrop_tiles

    size = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    tiles = backdrop_tiles(*size)
    for palette in (PALETTE_DEFAULT, PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST):
        direct = pygame.Surface(size)
        menu_render._paint_backdrop_tiles(
            direct, tiles, board_size=size, palette=palette,
            sprites_mode=sprites_mode,
        )
        cached = menu_render._static_backdrop(
            tiles, board_size=size, palette=palette,
            sprites_mode=sprites_mode,
        )
        assert pygame.image.tobytes(cached, "RGB") == pygame.image.tobytes(
            direct, "RGB"
        )
        # Built once, then reused (that is the whole speedup).
        assert menu_render._static_backdrop(
            tiles, board_size=size, palette=palette,
            sprites_mode=sprites_mode,
        ) is cached


def test_menu_frame_is_identical_with_cold_and_warm_caches():
    from aetherfall import menu_render

    font = pygame.font.SysFont(None, 20)
    game = Game(seed=1234, choosing_difficulty=True)
    cold, warm = pygame.Surface(BOARD), pygame.Surface(BOARD)
    menu_render._STATIC_LAYERS.clear()
    draw(cold, game, font, renderer="sprites", now_ms=4321)
    assert menu_render._STATIC_LAYERS  # the first frame filled the cache
    draw(warm, game, font, renderer="sprites", now_ms=4321)
    assert pygame.image.tobytes(cold, "RGB") == pygame.image.tobytes(
        warm, "RGB"
    )


def test_static_layer_cache_stays_bounded():
    from aetherfall import menu_render

    menu_render._STATIC_LAYERS.clear()
    for index in range(menu_render._STATIC_LAYER_CAP * 3):
        menu_render._cached_layer(
            ("probe", index), lambda: pygame.Surface((2, 2))
        )
        assert len(menu_render._STATIC_LAYERS) <= menu_render._STATIC_LAYER_CAP
    menu_render._STATIC_LAYERS.clear()
