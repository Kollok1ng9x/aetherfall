"""Headless tests for the animated title-screen backdrop.

Presentation only: pure layout math in ``core/title_backdrop.py``
(hash-placed, no RNG stream), drawing in ``menu_render.py``.
These tests pin tile coverage/mix, torch placement outside the
panel, fog/torch alpha caps, reduced-motion stillness, the
contrast/readability guard for the interior trace, and
gameplay/save invariance. Menu text and input are unchanged.
"""

from __future__ import annotations

import math
import os
import random
from collections import Counter

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.menu import menu_layout
from aetherfall.core.minimap import contrast_ratio
from aetherfall.core.palette import semantic_color
from aetherfall.core.title_backdrop import (
    BACKDROP_TILE,
    FOG_COUNT,
    INTERIOR_ALPHAS,
    MAX_FOG_ALPHA,
    MAX_TORCH_GLOW_ALPHA,
    MAX_TORCHES,
    TORCH_SPACING,
    backdrop_tiles,
    blend,
    interior_worst_case,
    title_backdrop,
)
from aetherfall.core.visuals import shade
from aetherfall.main import (
    COLOR_TEXT,
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)
from aetherfall.menu_render import _draw_backdrop_interior

BOARD = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
PANEL_BG = (18, 18, 30)  # menu panel background, normal text


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _panel(large=False):
    return menu_layout(*BOARD, 12, large_text=large).panel


def test_tiles_cover_board_with_wall_frame_and_mix():
    tiles = backdrop_tiles(*BOARD)
    assert tiles == backdrop_tiles(*BOARD)  # deterministic
    cols = math.ceil(BOARD[0] / BACKDROP_TILE)
    rows = math.ceil(BOARD[1] / BACKDROP_TILE)
    assert len(tiles) == cols * rows
    covered = set()
    for tile in tiles:
        x, y, width, height = tile.rect
        assert 0 <= x < BOARD[0] and 0 <= y < BOARD[1]
        assert x + width <= BOARD[0] and y + height <= BOARD[1]
        assert tile.shade_index in (0, 1, 2)
        assert tile.detail in (0, 1, 2)
        for px in range(x, x + width, BACKDROP_TILE // 2):
            for py in range(y, y + height, BACKDROP_TILE // 2):
                assert (px, py) not in covered  # no overlaps
                covered.add((px, py))
        col, row = x // BACKDROP_TILE, y // BACKDROP_TILE
        if col in (0, cols - 1) or row in (0, rows - 1):
            assert tile.kind == "wall"  # the frame
    kinds = Counter(tile.kind for tile in tiles)
    assert set(kinds) == {"wall", "floor", "pillar"}
    # A silhouette, not a solid block or an empty room.
    assert 0.3 < kinds["wall"] / len(tiles) < 0.7
    assert kinds["pillar"] < kinds["floor"] // 4
    assert backdrop_tiles(0, 100) == ()
    assert backdrop_tiles(100, -1) == ()


def test_tiles_clock_independent_and_no_rng_consumed():
    panel = _panel()
    early = title_backdrop(BOARD, panel, 0)
    later = title_backdrop(BOARD, panel, 3_600_000)
    assert early.tiles == later.tiles
    state = random.getstate()
    title_backdrop(BOARD, panel, 12_345)
    assert random.getstate() == state


def test_torches_outside_panel_spaced_and_capped():
    for large in (False, True):
        panel = _panel(large)
        left, top, width, height = panel
        for now_ms in range(0, 60_000, 3_733):
            backdrop = title_backdrop(BOARD, panel, now_ms)
            assert 0 < len(backdrop.torches) <= MAX_TORCHES
            centers = [torch.center for torch in backdrop.torches]
            for torch in backdrop.torches:
                cx, cy = torch.center
                # Never behind the panel (glow clipped by it).
                assert not (
                    left - 16 <= cx < left + width + 16
                    and top - 16 <= cy < top + height + 16
                )
                assert 0 < torch.glow_alpha <= MAX_TORCH_GLOW_ALPHA
                assert 40 <= torch.glow_radius <= 62
                assert 0 < torch.flame_alpha <= 255
                assert 8 <= torch.flame_height <= 14
            for index, center in enumerate(centers):
                for other in centers[index + 1:]:
                    assert math.dist(center, other) >= TORCH_SPACING


def test_fog_drifts_capped_and_reduced_motion_is_static():
    panel = _panel()
    early = title_backdrop(BOARD, panel, 1_000)
    later = title_backdrop(BOARD, panel, 21_000)
    assert early != later  # fog drifts, torches breathe
    assert [bank.center for bank in early.fog] != [
        bank.center for bank in later.fog
    ]
    assert len(early.fog) == FOG_COUNT
    for now_ms in range(0, 180_000, 7_919):
        for bank in title_backdrop(BOARD, panel, now_ms).fog:
            assert 0 < bank.alpha <= MAX_FOG_ALPHA
            assert bank.radii[0] > bank.radii[1] > 0
    still = title_backdrop(BOARD, panel, 1_000, reduced_motion=True)
    assert still == title_backdrop(
        BOARD, panel, 999_999, reduced_motion=True
    )


def test_interior_trace_contrast_guard_both_palettes():
    # Alpha caps themselves stay very low.
    assert max(INTERIOR_ALPHAS.values()) <= 40
    assert MAX_FOG_ALPHA <= 20
    assert MAX_TORCH_GLOW_ALPHA <= 48
    for palette in ("default", "colorblind"):
        wall = semantic_color(palette, "wall")
        floor = semantic_color(palette, "floor")
        worst = interior_worst_case(
            PANEL_BG,
            {"wall": wall, "floor": floor, "pillar": wall},
        )
        # Worst blended panel color stays near-black...
        assert max(worst) <= 48
        # ...so every menu text color keeps strong contrast:
        # body and title at AAA-ish levels, dimmed subtitle AA+.
        assert contrast_ratio(worst, COLOR_TEXT) >= 10.0
        title = semantic_color(palette, "target")
        assert contrast_ratio(worst, title) >= 7.0
        subtitle = shade(COLOR_TEXT, 0.72)
        assert contrast_ratio(worst, subtitle) >= 4.5
        # The trace is a whisper: barely lifts the panel at all.
        assert contrast_ratio(worst, PANEL_BG) < 1.35
    assert blend((255, 255, 255), (0, 0, 0), 0) == (0, 0, 0)
    assert blend((255, 255, 255), (0, 0, 0), 255) == (255, 255, 255)
    assert interior_worst_case(PANEL_BG, {}) == PANEL_BG


def test_rendered_interior_pixels_stay_dim():
    # The renderer really uses the capped alphas: paint the
    # interior trace alone over the panel background and check
    # the brightest resulting pixel against body text.
    panel = _panel()
    for palette in ("default", "colorblind"):
        screen = pygame.Surface(BOARD)
        screen.fill(PANEL_BG)
        backdrop = title_backdrop(BOARD, panel, 5_000)
        _draw_backdrop_interior(screen, backdrop, panel, palette=palette)
        brightest = (0, 0, 0)
        left, top, width, height = panel
        for x in range(left, left + width, 7):
            for y in range(top, top + height, 7):
                pixel = screen.get_at((x, y))[:3]
                if sum(pixel) > sum(brightest):
                    brightest = pixel
        assert brightest != PANEL_BG  # trace is actually drawn
        assert contrast_ratio(brightest, COLOR_TEXT) >= 10.0


def _frame(game, *, renderer="sprites", now_ms=5_000):
    screen = pygame.Surface((BOARD[0], BOARD[1] + HUD_HEIGHT))
    draw(screen, game, pygame.font.SysFont(None, 20),
         renderer=renderer, now_ms=now_ms)
    return pygame.image.tobytes(screen, "RGB")


def test_draw_title_all_modes_and_state_save_invariance():
    for large in (False, True):
        for palette in ("default", "colorblind"):
            for renderer in ("sprites", "shapes"):
                game = Game(
                    seed=1234, choosing_difficulty=True,
                    large_text=large, palette=palette,
                )
                before = game.to_save_data()
                _frame(game, renderer=renderer)
                assert game.to_save_data() == before
                assert game.choosing_difficulty


def test_title_frames_animate_reduce_and_shapes_flat():
    animated = Game(seed=1234, choosing_difficulty=True)
    assert _frame(animated, now_ms=1_000) != _frame(
        animated, now_ms=21_000
    )
    still = Game(seed=1234, choosing_difficulty=True, reduced_motion=True)
    assert _frame(still, now_ms=1_000) == _frame(still, now_ms=21_000)
    # Shapes backdrop is flat/static (no fog/glow/flicker) but
    # still drawn, and differs from the sprites treatment.
    # (Board rows only: the HUD minimap pulses in every mode.)
    board = slice(0, BOARD[0] * BOARD[1] * 3)
    assert _frame(animated, renderer="shapes", now_ms=1_000)[board] == (
        _frame(animated, renderer="shapes", now_ms=21_000)[board]
    )
    assert _frame(animated, renderer="shapes") != _frame(animated)
    # Backdrop replaces the live board behind the menu: the same
    # title board area for a different seed underneath (the HUD
    # below still shows its own seed, so compare board rows only;
    # the seed line inside the panel differs too, hence the
    # frame margin above the panel).
    other = Game(seed=777, choosing_difficulty=True)
    stride = BOARD[0] * 3
    margin = slice(0, stride * 90)
    assert _frame(other)[margin] == _frame(animated)[margin]
