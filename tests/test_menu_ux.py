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
