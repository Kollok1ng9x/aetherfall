"""Headless tests for the telegraph clarity overlay.

Dashed trajectory, corner brackets, hatched hero danger zone, "!"
plate + countdown pips — drawn above lighting/glow, readable by
shape/pattern in both palettes and both renderers. All
presentation-only: aiming state, rules, and saves are asserted
unchanged; reduced motion steadies the pulse and freezes the dash
march without ever hiding the marker.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.palette import semantic_color
from aetherfall.core.telegraph import (
    MAX_PIPS,
    PULSE_PERIOD_MS,
    STEADY_STRENGTH,
    corner_brackets,
    countdown_pips,
    dash_segments,
    hatch_segments,
    pip_centers,
    pulse_strength,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)
from aetherfall.telegraph import BACKING, draw_telegraphs


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def _pixels(surface, rect):
    x, y, width, height = rect
    return [
        tuple(surface.get_at((x + dx, y + dy)))[:3]
        for dy in range(height)
        for dx in range(width)
    ]


def _aiming_game(**kwargs):
    """Seed-1234 game with one visible archer holding aim at the hero."""
    game = Game(seed=1234, **kwargs)
    hero_x, hero_y = game.player.position
    archer = Fighter(
        name="Skeleton Archer", hp=14, max_hp=14, attack=4, defense=0,
        speed=10, position=(hero_x + 4, hero_y), color=(200, 200, 210),
        key="skeleton_archer", aiming=True,
    )
    game.enemies = [archer]
    game.visible.add(archer.position)
    game.explored.add(archer.position)
    return game, archer


# -- pure math ---------------------------------------------------------------


def test_pulse_is_bounded_slow_and_never_vanishes():
    assert PULSE_PERIOD_MS >= 500  # <= 2Hz accessibility ceiling
    samples = [pulse_strength(ms) for ms in range(0, PULSE_PERIOD_MS, 25)]
    assert all(0.3 <= value <= 1.0 for value in samples)
    assert max(samples) > min(samples)  # it does breathe
    # Periodic and deterministic.
    assert pulse_strength(123) == pulse_strength(123 + PULSE_PERIOD_MS)
    # Reduced motion: steady at every instant.
    for ms in (0, 250, 500, 999, 5000):
        assert pulse_strength(ms, reduced_motion=True) == STEADY_STRENGTH


def test_hatch_segments_stay_inside_tile_and_cover_it():
    segments = hatch_segments(TILE_SIZE)
    assert len(segments) >= 4
    for (x1, y1), (x2, y2) in segments:
        for x, y in ((x1, y1), (x2, y2)):
            assert 0 <= x <= TILE_SIZE and 0 <= y <= TILE_SIZE
        assert x1 != x2 and y1 != y2  # diagonal, not a grid
    assert hatch_segments(0) == []
    assert hatch_segments(TILE_SIZE, spacing=0) == []


def test_corner_brackets_frame_all_four_corners():
    segments = corner_brackets(TILE_SIZE)
    assert len(segments) == 8
    points = {point for segment in segments for point in segment}
    lo, hi = 1.0, float(TILE_SIZE - 2)
    for corner in ((lo, lo), (hi, lo), (hi, hi), (lo, hi)):
        assert corner in points
    # Arms stay inside the tile and shorter than half of it.
    for (x1, y1), (x2, y2) in segments:
        assert abs(x2 - x1) + abs(y2 - y1) <= TILE_SIZE // 2
    assert corner_brackets(0) == []


def test_dash_segments_touch_endpoints_and_leave_gaps():
    start, end = (0.0, 0.0), (96.0, 0.0)
    segments = dash_segments(start, end, 0, reduced_motion=True)
    assert segments[0][0] == start
    assert segments[-1][1] == end
    # Gaps exist between dashes (pattern, not a solid line).
    covered = sum(seg[1][0] - seg[0][0] for seg in segments)
    assert covered < 96.0
    # Marching shifts the pattern; reduced motion freezes it.
    assert dash_segments(start, end, 0) != dash_segments(start, end, 300)
    assert dash_segments(
        start, end, 0, reduced_motion=True
    ) == dash_segments(start, end, 9999, reduced_motion=True)
    assert dash_segments(start, start, 0) == []


def test_countdown_pips_clamp_and_center():
    assert countdown_pips(1) == 1  # held aim fires next enemy phase
    assert countdown_pips(0) == 1  # never unmarked
    assert countdown_pips(99) == MAX_PIPS
    centers = pip_centers(100.0, 50.0, 3)
    assert [c[0] for c in centers] == [91.0, 100.0, 109.0]
    assert pip_centers(100.0, 50.0, 0) == []


# -- overlay drawing ---------------------------------------------------------


def test_overlay_reads_over_bright_background(font):
    # Worst case for washout: a near-white board (bright glow/tint).
    board = pygame.Surface((12 * TILE_SIZE, 6 * TILE_SIZE))
    board.fill((250, 245, 230))
    draw_telegraphs(
        board, [(8, 3)], (3, 3), font, tile=TILE_SIZE, now_ms=0,
        reduced_motion=True,
    )
    pixels = _pixels(board, (0, 0, 12 * TILE_SIZE, 6 * TILE_SIZE))
    assert BACKING in pixels  # dark underlay/plate present
    aim = semantic_color("default", "aim")
    # Aim-colored (pulse-scaled) pixels present along the trajectory.
    assert any(
        abs(p[0] - aim[0]) < 60 and p[1] < 140 and p[2] < 140
        for p in pixels
    )
    # Hero tile is hatched: backing pixels inside it.
    hero_pixels = _pixels(
        board, (3 * TILE_SIZE, 3 * TILE_SIZE, TILE_SIZE, TILE_SIZE)
    )
    assert BACKING in hero_pixels


def test_overlay_colorblind_uses_vermillion_and_same_shapes(font):
    boards = {}
    for palette in ("default", "colorblind"):
        board = pygame.Surface((12 * TILE_SIZE, 6 * TILE_SIZE))
        board.fill((30, 30, 40))
        draw_telegraphs(
            board, [(8, 3)], (3, 3), font, tile=TILE_SIZE,
            palette=palette, now_ms=0, reduced_motion=True,
        )
        boards[palette] = _pixels(
            board, (0, 0, 12 * TILE_SIZE, 6 * TILE_SIZE)
        )
    vermillion = semantic_color("colorblind", "aim")
    assert vermillion != semantic_color("default", "aim")
    assert any(
        abs(p[0] - vermillion[0]) < 60 and p[1] < 150
        for p in boards["colorblind"]
    )
    # Same shapes: identical backing-pixel footprint in both palettes.
    assert [p == BACKING for p in boards["default"]] == [
        p == BACKING for p in boards["colorblind"]
    ]


def test_overlay_no_aim_draws_nothing(font):
    board = pygame.Surface((6 * TILE_SIZE, 4 * TILE_SIZE))
    board.fill((30, 30, 40))
    before = _pixels(board, (0, 0, 6 * TILE_SIZE, 4 * TILE_SIZE))
    draw_telegraphs(board, [], (2, 2), font, tile=TILE_SIZE, now_ms=0)
    assert _pixels(board, (0, 0, 6 * TILE_SIZE, 4 * TILE_SIZE)) == before


def test_overlay_reduced_motion_is_time_invariant(font):
    frames = []
    for now in (0, 333, 777, 5000):
        board = pygame.Surface((12 * TILE_SIZE, 6 * TILE_SIZE))
        board.fill((30, 30, 40))
        draw_telegraphs(
            board, [(8, 3)], (3, 3), font, tile=TILE_SIZE, now_ms=now,
            reduced_motion=True,
        )
        frames.append(_pixels(board, (0, 0, 12 * TILE_SIZE, 6 * TILE_SIZE)))
    assert all(frame == frames[0] for frame in frames)
    # Animated pulse does change brightness over time.
    board = pygame.Surface((12 * TILE_SIZE, 6 * TILE_SIZE))
    board.fill((30, 30, 40))
    draw_telegraphs(board, [(8, 3)], (3, 3), font, tile=TILE_SIZE, now_ms=250)
    assert _pixels(board, (0, 0, 12 * TILE_SIZE, 6 * TILE_SIZE)) != frames[0]


# -- full-frame integration --------------------------------------------------


def test_aiming_frame_differs_in_both_renderers_and_palettes(screen, font):
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            game, archer = _aiming_game()
            draw(screen, game, font, renderer=renderer, palette=palette,
                 now_ms=0)
            aiming = _pixels(
                screen, (0, 0, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
            )
            archer.aiming = False
            draw(screen, game, font, renderer=renderer, palette=palette,
                 now_ms=0)
            calm = _pixels(
                screen, (0, 0, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
            )
            assert aiming != calm, (renderer, palette)
            assert BACKING in aiming, (renderer, palette)


def test_unseen_aiming_enemy_draws_no_telegraph(screen, font):
    game, archer = _aiming_game()
    game.visible.discard(archer.position)
    draw(screen, game, font, now_ms=0)
    unseen = _pixels(
        screen, (0, 0, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
    )
    archer.aiming = False
    draw(screen, game, font, now_ms=0)
    calm = _pixels(
        screen, (0, 0, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
    )
    assert unseen == calm  # telegraph never reveals unseen layout


def test_telegraph_rendering_never_changes_rules_or_saves(screen, font):
    rendered, _ = _aiming_game()
    plain, _ = _aiming_game()
    for now in (0, 120, 500, 999, 4000):
        draw(screen, rendered, font, now_ms=now)
        draw(screen, rendered, font, renderer="shapes",
             palette="colorblind", now_ms=now)
    assert rendered.enemies[0].aiming is True
    assert rendered.turn_count == plain.turn_count
    assert rendered.player.hp == plain.player.hp
    assert rendered.to_save_data() == plain.to_save_data()
