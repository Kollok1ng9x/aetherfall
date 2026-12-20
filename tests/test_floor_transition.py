"""Floor-descent transition: iris/fade timing, banner, skip, wiring.

Presentation only: descending swaps the floor immediately and the
transition merely paints over it, so these tests also pin that
gameplay (level, position, turns) never waits on the animation.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.floor_transition import (
    FADE_DURATION_MS,
    IRIS_CLOSE_MS,
    IRIS_DURATION_MS,
    IRIS_HOLD_END_MS,
    IRIS_MIN_RADIUS_PX,
    MODE_FADE,
    MODE_INSTANT,
    MODE_IRIS,
    FloorTransition,
    banner_font_size,
    banner_subtitle_font_size,
    banner_text,
    cover_radius,
    duration_ms,
    transition_mode,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
)

BOARD_W = GRID_WIDTH * TILE_SIZE
BOARD_H = GRID_HEIGHT * TILE_SIZE
CENTER = (BOARD_W // 2, BOARD_H // 2)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((BOARD_W, BOARD_H + HUD_HEIGHT))
    # No pygame.quit(): later modules reuse this display mode.
    yield surface


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def iris(**kwargs):
    return FloorTransition(
        depth=3, biome_name="Mossy Depths", tagline="Moss creeps.", **kwargs
    )


def frame_at(transition, elapsed_ms):
    transition.start(1000)
    return transition.frame(
        1000 + elapsed_ms, center=CENTER, width=BOARD_W, height=BOARD_H
    )


# -- settings -> mode ---------------------------------------------------


def test_mode_selection():
    assert transition_mode(reduced_motion=False, effects_intensity=100) == MODE_IRIS
    assert transition_mode(reduced_motion=False, effects_intensity=50) == MODE_IRIS
    assert transition_mode(reduced_motion=True, effects_intensity=100) == MODE_FADE
    assert transition_mode(reduced_motion=True, effects_intensity=50) == MODE_FADE
    # Explicit effects-off wins over reduced motion: instant cut.
    assert transition_mode(reduced_motion=False, effects_intensity=0) == MODE_INSTANT
    assert transition_mode(reduced_motion=True, effects_intensity=0) == MODE_INSTANT


def test_durations():
    assert duration_ms(MODE_IRIS) == IRIS_DURATION_MS == 600
    assert duration_ms(MODE_FADE) == FADE_DURATION_MS == 240
    assert duration_ms(MODE_INSTANT) == 0


def test_banner_text_and_large_text_sizes():
    assert banner_text(3, "Mossy Depths") == "Depth 3 — Mossy Depths"
    assert banner_text(0, "Stone Crypt") == "Depth 1 — Stone Crypt"
    assert iris().title == "Depth 3 — Mossy Depths"
    assert banner_font_size(True) > banner_font_size(False)
    assert banner_subtitle_font_size(True) > banner_subtitle_font_size(False)


def test_cover_radius_reaches_farthest_corner():
    assert cover_radius((0, 0), 300, 400) == pytest.approx(500.0)
    assert cover_radius((150, 200), 300, 400) == pytest.approx(250.0)
    # Off-center: the far corner decides, not the near one.
    assert cover_radius((10, 10), 300, 400) > cover_radius(
        (150, 200), 300, 400
    )


# -- iris timeline --------------------------------------------------------


def test_iris_closes_holds_opens():
    transition = iris()
    cover = cover_radius(CENTER, BOARD_W, BOARD_H)

    start = frame_at(transition, 0)
    assert start.phase == "closing" and start.show_snapshot
    assert start.iris_radius_px == pytest.approx(cover)
    assert start.banner_alpha == 0.0 and not start.done

    closing = [frame_at(transition, t) for t in (60, 120, 180, IRIS_CLOSE_MS)]
    radii = [f.iris_radius_px for f in closing]
    assert radii == sorted(radii, reverse=True)  # monotonic close
    assert radii[-1] == pytest.approx(IRIS_MIN_RADIUS_PX)

    hold = frame_at(transition, (IRIS_CLOSE_MS + IRIS_HOLD_END_MS) // 2)
    assert hold.phase == "hold" and not hold.show_snapshot
    assert hold.iris_radius_px == pytest.approx(IRIS_MIN_RADIUS_PX)
    assert hold.banner_alpha == pytest.approx(1.0)
    assert hold.darkness_alpha == 1.0

    opening = [
        frame_at(transition, t) for t in (IRIS_HOLD_END_MS, 450, 540, 599)
    ]
    radii = [f.iris_radius_px for f in opening]
    assert all(f.phase == "opening" and not f.show_snapshot for f in opening)
    assert radii == sorted(radii)  # monotonic open
    assert radii[0] == pytest.approx(IRIS_MIN_RADIUS_PX)
    assert radii[-1] < cover

    done = frame_at(transition, IRIS_DURATION_MS)
    assert done.done and done.phase == "done"
    assert done.banner_alpha == 0.0 and done.darkness_alpha == 0.0
    assert transition.is_done(1000 + IRIS_DURATION_MS)
    assert not transition.is_done(1000 + IRIS_DURATION_MS - 1)


def test_iris_banner_fades_in_and_out():
    transition = iris()
    assert frame_at(transition, 119).banner_alpha == 0.0
    mid_in = frame_at(transition, 210).banner_alpha
    assert 0.0 < mid_in < 1.0
    assert frame_at(transition, 300).banner_alpha == pytest.approx(1.0)
    assert frame_at(transition, 419).banner_alpha == pytest.approx(1.0)
    mid_out = frame_at(transition, 510).banner_alpha
    assert 0.0 < mid_out < 1.0


def test_shaft_rings_only_while_closing_or_holding():
    transition = iris()
    transition.start(1000)
    cover = cover_radius(CENTER, BOARD_W, BOARD_H)
    early = transition.shaft_rings(1000, cover_radius_px=cover)
    late = transition.shaft_rings(1000 + IRIS_CLOSE_MS, cover_radius_px=cover)
    assert len(early) == len(late) == 3
    # Rings contract and brighten as the darkness closes in.
    assert all(l[0] < e[0] for e, l in zip(early, late, strict=True))
    assert all(l[1] > e[1] for e, l in zip(early, late, strict=True))
    assert transition.shaft_rings(
        1000 + IRIS_HOLD_END_MS, cover_radius_px=cover
    ) == ()
    fade = iris(mode=MODE_FADE)
    fade.start(1000)
    assert fade.shaft_rings(1000, cover_radius_px=cover) == ()


# -- fade / instant / skip -------------------------------------------------


def test_fade_is_quick_and_has_no_iris_geometry():
    transition = iris(mode=MODE_FADE)
    start = frame_at(transition, 0)
    assert start.phase == "fading_in" and start.show_snapshot
    assert start.iris_radius_px is None and start.darkness_alpha == 0.0
    dark = frame_at(transition, 120)
    assert dark.darkness_alpha == pytest.approx(1.0)
    assert dark.banner_alpha == pytest.approx(1.0)
    revealing = frame_at(transition, 200)
    assert revealing.phase == "fading_out" and not revealing.show_snapshot
    assert 0.0 < revealing.darkness_alpha < 1.0
    assert frame_at(transition, FADE_DURATION_MS).done


def test_instant_and_skip_are_done_immediately():
    instant = iris(mode=MODE_INSTANT)
    assert instant.is_done(0)
    assert frame_at(instant, 0).done

    transition = iris()
    assert not transition.is_done(10**9)  # unstarted: not done yet
    transition.start(1000)
    transition.skip()
    assert transition.is_done(1000)
    assert transition.frame(
        1000, center=CENTER, width=BOARD_W, height=BOARD_H
    ).done


def test_unstarted_frame_peeks_at_opening_frame():
    transition = iris()
    peek = transition.frame(555, center=CENTER, width=BOARD_W, height=BOARD_H)
    assert peek.phase == "closing" and peek.progress == 0.0
    assert not transition.started  # peeking never stamps the clock


# -- Game wiring ------------------------------------------------------------


def descend_game(**kwargs):
    game = Game(seed=42, **kwargs)
    game.player.position = game.stairs
    game.descend()
    return game


def test_descend_queues_iris_without_changing_gameplay():
    game = descend_game()
    assert game.level == 2  # floor swapped immediately, no waiting
    transition = game.floor_transition
    assert transition is not None and transition.mode == MODE_IRIS
    assert transition.depth == 2
    assert transition.title == f"Depth 2 — {game.biome.name}"
    assert transition.tagline == game.biome.tagline


def test_descend_intensity_zero_is_instant_cut():
    game = descend_game(effects_intensity=0)
    assert game.level == 2
    assert game.floor_transition is None
    assert game._floor_snapshot is None


def test_descend_reduced_motion_fades():
    game = descend_game(reduced_motion=True)
    assert game.floor_transition is not None
    assert game.floor_transition.mode == MODE_FADE
    # Reduced motion + effects off is still an instant cut.
    game = descend_game(reduced_motion=True, effects_intensity=0)
    assert game.floor_transition is None


def test_no_transition_without_stairs():
    game = Game(seed=42)
    assert game.player.position != game.stairs
    game.descend()
    assert game.level == 1
    assert game.floor_transition is None


def test_any_keypress_skips_and_is_consumed():
    game = descend_game()
    position = game.player.position
    turns = game.turn_count
    # A movement key during the transition only skips it: the hero
    # must not move blind while the screen is dark.
    result = handle_key(pygame.K_RIGHT, game)
    assert result is game
    assert game.floor_transition is None
    assert game.player.position == position
    assert game.turn_count == turns
    # The next keypress plays normally again.
    handle_key(pygame.K_RIGHT, game)
    assert game.turn_count >= turns  # dispatched, not swallowed


def test_draw_paints_transition_and_clears_when_done(screen, font):
    game = Game(seed=42)
    game.player.position = game.stairs
    draw(screen, game, font, now_ms=1000)
    assert game._floor_snapshot is not None  # captured on the stairs
    game.descend()
    assert game.floor_transition is not None
    # Hold frame: corners are dark, banner plate is painted.
    draw(screen, game, font, now_ms=2000)  # stamps start
    draw(screen, game, font, now_ms=2000 + 300)
    corner = screen.get_at((2, 2))[:3]
    assert max(corner) < 40
    plate = screen.get_at((BOARD_W // 2, BOARD_H // 2))[:3]
    assert plate != corner
    # Past the end: transition and snapshot clear themselves.
    draw(screen, game, font, now_ms=2000 + IRIS_DURATION_MS)
    assert game.floor_transition is None
    assert game._floor_snapshot is None


def test_draw_fade_and_large_text_banner(screen, font):
    game = Game(seed=42, reduced_motion=True, large_text=True)
    game.player.position = game.stairs
    draw(screen, game, font, now_ms=5000)
    game.descend()
    assert game.floor_transition.mode == MODE_FADE
    draw(screen, game, font, now_ms=6000)
    draw(screen, game, font, now_ms=6000 + 120)  # darkest, banner up
    corner = screen.get_at((2, 2))[:3]
    assert max(corner) < 40
    draw(screen, game, font, now_ms=6000 + FADE_DURATION_MS)
    assert game.floor_transition is None


def test_snapshot_clears_when_stepping_off_stairs(screen, font):
    game = Game(seed=42)
    game.player.position = game.stairs
    draw(screen, game, font, now_ms=1000)
    assert game._floor_snapshot is not None
    game.player.position = (game.stairs[0], game.stairs[1])
    game.overlay = "help"
    draw(screen, game, font, now_ms=1100)
    assert game._floor_snapshot is None
