"""Headless tests for title-screen menu polish.

Presentation only: pure math in ``core/menu.py`` (hash-scattered,
no RNG stream), drawing in ``menu_render.py``. These tests pin
layout bounds at both text sizes, selection-marker geometry,
particle drift bounds, reduced-motion stillness, balanced wrap,
and gameplay/save invariance. Menu text and input are unchanged.
"""

from __future__ import annotations

import itertools
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.menu import (
    MAX_GLOW_ALPHA,
    MAX_PARTICLE_ALPHA,
    PARTICLE_COUNT,
    death_layout,
    gradient_bands,
    menu_layout,
    menu_particles,
    row_rect,
    selection_marker,
    text_max_width,
    title_bob,
    title_glow,
    wrap_line,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)

BOARD = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
PANEL = (98, 100, 860, 472)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def test_layout_fits_board_at_both_text_sizes():
    for large in (False, True):
        for rows in (12, 13, 14):  # +seed message, +wrapped line
            layout = menu_layout(*BOARD, rows, large_text=large)
            left, top, width, height = layout.panel
            assert 0 <= left and left + width <= BOARD[0]
            assert 0 <= top and top + height <= BOARD[1]
            assert layout.title_center[0] == left + width // 2
            assert top < layout.rule_y < layout.rows_top
            last = row_rect(layout, rows - 1)
            assert last[1] + last[3] <= top + height
    # Large text gets the wider panel, taller rows, bigger title.
    normal = menu_layout(*BOARD, 12)
    large = menu_layout(*BOARD, 12, large_text=True)
    assert large.panel[2] > normal.panel[2]
    assert large.row_spacing > normal.row_spacing
    assert large.title_font_size > normal.title_font_size


def test_row_rects_tile_without_overlap_inside_panel():
    layout = menu_layout(*BOARD, 12, large_text=True)
    rects = [row_rect(layout, index) for index in range(12)]
    for rect in rects:
        assert layout.panel[0] < rect[0]
        assert rect[0] + rect[2] < layout.panel[0] + layout.panel[2]
    for upper, lower in itertools.pairwise(rects):
        assert upper[1] + upper[3] <= lower[1]
    # A wrapped (span-2) row is two pitches tall, minus the gap.
    assert row_rect(layout, 0, span=2)[3] == 2 * layout.row_spacing - 2


def test_selection_marker_is_a_gutter_triangle():
    layout = menu_layout(*BOARD, 12)
    rect = row_rect(layout, 3)
    marker = selection_marker(rect)
    assert len(marker) == 3
    xs = [point[0] for point in marker]
    ys = [point[1] for point in marker]
    # Fully in the gutter left of the text, inside the row band,
    # tip pointing right at the text, vertically centered.
    assert rect[0] <= min(xs) < max(xs) < layout.text_left
    assert rect[1] < min(ys) < max(ys) < rect[1] + rect[3]
    tip = max(marker, key=lambda point: point[0])
    assert tip[1] == rect[1] + rect[3] // 2


def test_particles_bounded_deterministic_and_capped():
    for now_ms in (0, 5_000, 60_000, 3_600_000):
        particles = menu_particles(now_ms, PANEL)
        assert particles == menu_particles(now_ms, PANEL)
        assert 0 < len(particles) <= PARTICLE_COUNT
        assert {kind for *_, kind in particles} == {0, 1}
        for x, y, alpha, radius, _kind in particles:
            assert PANEL[0] < x < PANEL[0] + PANEL[2]
            assert PANEL[1] < y < PANEL[1] + PANEL[3]
            assert 0 < alpha <= MAX_PARTICLE_ALPHA
            assert radius in (1, 2)


def test_particles_move_but_reduced_motion_is_static():
    early = menu_particles(1_000, PANEL)
    later = menu_particles(9_000, PANEL)
    assert early != later  # embers rise, dust sways
    still = menu_particles(1_000, PANEL, reduced_motion=True)
    assert still == menu_particles(999_999, PANEL, reduced_motion=True)
    assert len(still) == PARTICLE_COUNT  # nothing fades out


def test_title_glow_and_bob_bounded_and_static_when_reduced():
    for now_ms in range(0, 20_000, 733):
        radius, alpha = title_glow(now_ms)
        assert 2 <= radius <= 3
        assert 0 < alpha <= MAX_GLOW_ALPHA
        assert -2 <= title_bob(now_ms) <= 2
    assert title_glow(0, reduced_motion=True) == title_glow(
        999_999, reduced_motion=True
    )
    assert title_bob(12_345, reduced_motion=True) == 0


def test_gradient_bands_fade_monotonically_to_zero():
    bands = gradient_bands()
    assert bands[0][0] == 0.0
    alphas = [alpha for _, alpha in bands]
    assert alphas == sorted(alphas, reverse=True)
    assert alphas[-1] == 0  # panel base stays the flat background
    assert gradient_bands(0) == ()


def test_wrap_line_fits_balances_and_preserves_words():
    assert wrap_line("short line", 100, len) == ["short line"]
    rows = wrap_line("aaa bbb ccc ddd eee fff", 7, len)
    assert rows == ["aaa bbb", "ccc ddd", "eee fff"]
    # No orphan: a just-too-wide line splits near the middle.
    text = "one two three four five six seven"
    rows = wrap_line(text, 20, len)
    assert len(rows) == 2
    assert all(len(row) <= 20 for row in rows)
    assert " ".join(rows) == text
    assert min(len(row) for row in rows) >= 12


def test_menu_lines_fit_or_wrap_at_both_text_sizes():
    for large in (False, True):
        game = Game(seed=1234, choosing_difficulty=True, large_text=large)
        font = (
            pygame.font.SysFont(None, 24, bold=True)
            if large
            else pygame.font.SysFont(None, 20)
        )
        for line in game.difficulty_menu_lines():
            rows = wrap_line(
                line, text_max_width(large), lambda s, f=font: f.size(s)[0]
            )
            for row in rows:
                assert font.size(row)[0] <= text_max_width(large), row
        if not large:
            # Normal size: every line renders unwrapped, as before.
            assert all(
                font.size(line)[0] <= text_max_width(False)
                for line in game.difficulty_menu_lines()
            )


def _frame(game, *, renderer="sprites", now_ms=5_000):
    screen = pygame.Surface((BOARD[0], BOARD[1] + HUD_HEIGHT))
    draw(screen, game, pygame.font.SysFont(None, 20),
         renderer=renderer, now_ms=now_ms)
    return pygame.image.tobytes(screen, "RGB")


def test_draw_menu_all_modes_and_state_invariance():
    for large in (False, True):
        for palette in ("default", "colorblind"):
            for renderer in ("sprites", "shapes"):
                game = Game(
                    seed=1234, choosing_difficulty=True,
                    large_text=large, palette=palette,
                )
                before = (
                    game.turn_count, game.player.hp,
                    game.player.position, game.seed,
                    game.choosing_difficulty,
                )
                _frame(game, renderer=renderer)
                assert before == (
                    game.turn_count, game.player.hp,
                    game.player.position, game.seed,
                    game.choosing_difficulty,
                )
    # Seed entry marks its row instead of the recommended one.
    game = Game(seed=1234, choosing_difficulty=True)
    game.entering_seed = True
    game.seed_entry = "42"
    _frame(game)
    # A seed message shifts the difficulty rows down one.
    game = Game(seed=1234, choosing_difficulty=True,
                seed_message="Invalid seed.")
    _frame(game)


def test_reduced_motion_frame_is_static_animated_frame_moves():
    still = Game(seed=1234, choosing_difficulty=True, reduced_motion=True)
    assert _frame(still, now_ms=1_000) == _frame(still, now_ms=9_000)
    animated = Game(seed=1234, choosing_difficulty=True)
    assert _frame(animated, now_ms=1_000) != _frame(animated, now_ms=9_000)
    # Shapes fallback drops the atmosphere but keeps the menu.
    assert _frame(animated, renderer="shapes") != _frame(animated)


def test_death_layout_fits_board_and_orders_rows():
    for large in (False, True):
        for content in (200, 640, 5_000):  # incl. pathological save
            layout = death_layout(*BOARD, content, large_text=large)
            left, top, width, height = layout.panel
            assert 0 <= left and left + width <= BOARD[0]
            assert 0 <= top and top + height <= BOARD[1]
            assert layout.title_center[0] == left + width // 2
            assert top < layout.title_center[1] < layout.rule_y
            assert layout.rule_y < layout.share_rect[1]
            share_bottom = layout.share_rect[1] + layout.share_rect[3]
            assert share_bottom < layout.footer_center[1] < top + height
            assert left < layout.share_rect[0]
            assert (layout.share_rect[0] + layout.share_rect[2]
                    < left + width)
    normal = death_layout(*BOARD, 640)
    large = death_layout(*BOARD, 640, large_text=True)
    assert large.title_font_size > normal.title_font_size
    assert large.panel[3] > normal.panel[3]


def test_draw_death_and_overlay_all_modes_invariance():
    for large in (False, True):
        for palette in ("default", "colorblind"):
            for renderer in ("sprites", "shapes"):
                game = Game(
                    seed=1234, large_text=large, palette=palette,
                )
                game.player.hp = 0
                before = (game.turn_count, game.seed, game.level)
                _frame(game, renderer=renderer)
                assert before == (game.turn_count, game.seed, game.level)
                # Overlay header rule path (help panel).
                game.overlay = "help"
                _frame(game, renderer=renderer)
    # Reduced-motion death frame is static; animated specks move.
    still = Game(seed=1234, reduced_motion=True)
    still.player.hp = 0
    assert _frame(still, now_ms=1_000) == _frame(still, now_ms=9_000)
