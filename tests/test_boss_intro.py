"""Boss intro cinematic: presentation only, seen-gated, skippable."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.boss_intro import (
    INTRO_DURATION_MS,
    MAX_BAR_PX,
    BossIntroTracker,
    banner_rect,
    diamond_centers,
    hatch_xs,
    intro_lines,
    intro_motion,
    max_bar_px,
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


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((BOARD_W, BOARD_H + HUD_HEIGHT))
    # No pygame.quit(): later modules reuse this display mode.
    yield surface


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def observe(tracker, *, visible, now_ms=0, level=5, reduced=False,
            intensity=100, large=False, name="Aether Warden"):
    return tracker.observe(
        level=level,
        boss_key="aether_warden",
        boss_name=name,
        boss_visible=visible,
        now_ms=now_ms,
        board_width=BOARD_W,
        board_height=BOARD_H,
        reduced_motion=reduced,
        intensity=intensity,
        large_text=large,
    )


def test_unseen_boss_reveals_nothing():
    tracker = BossIntroTracker()
    view = observe(tracker, visible=False, now_ms=1000)
    assert not view.visible
    assert view.name == "" and view.title == ""
    assert view.bar_height_px == 0 and view.banner_alpha == 0
    assert not tracker.seen and not tracker.active


def test_first_sighting_plays_once_then_expires():
    tracker = BossIntroTracker()
    observe(tracker, visible=False, now_ms=0)
    first = observe(tracker, visible=True, now_ms=1000)
    assert first.visible and tracker.active
    assert first.title == "BOSS — Aether Warden"
    assert first.skip_hint == "Press any key to skip."
    mid = observe(tracker, visible=True, now_ms=1600)
    assert mid.bar_height_px == MAX_BAR_PX
    assert mid.banner_alpha == 255
    # Out of view mid-intro: the cinematic still finishes on time.
    assert observe(tracker, visible=False, now_ms=1900).visible
    done = observe(tracker, visible=True, now_ms=1000 + INTRO_DURATION_MS)
    assert not done.visible and not tracker.active
    # Never replays for the same encounter.
    assert not observe(tracker, visible=True, now_ms=99999).visible


def test_new_encounter_rearms_and_absent_boss_resets():
    tracker = BossIntroTracker()
    observe(tracker, visible=True, now_ms=0)
    assert tracker.skip(100)
    assert not observe(tracker, visible=True, now_ms=200).visible
    # A later boss floor plays afresh.
    assert observe(tracker, visible=True, now_ms=300, level=10).visible
    # No living boss clears the latch entirely.
    assert not observe(tracker, visible=True, now_ms=400, name="").visible
    assert not tracker.seen
    assert observe(tracker, visible=True, now_ms=500).visible


def test_skip_consumes_once_and_expired_skip_lets_key_through():
    tracker = BossIntroTracker()
    assert not tracker.skip(0)  # nothing playing
    observe(tracker, visible=True, now_ms=1000)
    assert tracker.skip(1300)
    assert not tracker.active
    assert not observe(tracker, visible=True, now_ms=1400).visible
    assert not tracker.skip(1500)  # already skipped

    expired = BossIntroTracker()
    observe(expired, visible=True, now_ms=0)
    assert not expired.skip(INTRO_DURATION_MS + 50)
    assert not expired.active


def test_intensity_zero_no_intro_and_no_replay():
    tracker = BossIntroTracker()
    view = observe(tracker, visible=True, now_ms=0, intensity=0)
    assert not view.visible and tracker.seen and not tracker.active
    # Raising intensity mid-fight does not replay it.
    assert not observe(tracker, visible=True, now_ms=300).visible
    # Dropping to 0 mid-intro ends it immediately.
    playing = BossIntroTracker()
    assert observe(playing, visible=True, now_ms=0).visible
    assert not observe(
        playing, visible=True, now_ms=300, intensity=0
    ).visible
    assert not observe(playing, visible=True, now_ms=400).visible
    # Intensity 0 before the sighting does not burn the intro.
    later = BossIntroTracker()
    observe(later, visible=False, now_ms=0, intensity=0)
    assert observe(later, visible=True, now_ms=100).visible


def test_intensity_fifty_halves_bars_banner_full():
    tracker = BossIntroTracker()
    observe(tracker, visible=True, now_ms=0, intensity=50)
    mid = observe(tracker, visible=True, now_ms=600, intensity=50)
    assert mid.bar_height_px == MAX_BAR_PX // 2
    assert mid.banner_alpha == 255
    assert max_bar_px(BOARD_H, 100) == MAX_BAR_PX
    assert max_bar_px(BOARD_H, 0) == 0
    assert max_bar_px(100, 100) == 20  # capped at a fifth of board
    assert max_bar_px(0, 100) == 0


def test_reduced_motion_static_banner_no_bars():
    tracker = BossIntroTracker()
    for elapsed in (0, 300, 600, INTRO_DURATION_MS - 1):
        view = observe(
            tracker, visible=True, now_ms=elapsed, reduced=True
        )
        assert view.visible and view.reduced_motion
        assert view.bar_height_px == 0
        assert view.banner_alpha == 255
        assert view.banner_rect == banner_rect(BOARD_W, BOARD_H)
    assert intro_motion(600, reduced_motion=True) == (0.0, 255, 0)


def test_motion_envelope():
    assert intro_motion(-1) == (0.0, 0, 0)
    assert intro_motion(INTRO_DURATION_MS) == (0.0, 0, 0)
    bar, alpha, offset = intro_motion(0)
    assert bar == 0.0 and alpha == 1 and offset > 0
    bar, alpha, offset = intro_motion(600)
    assert (bar, alpha, offset) == (1.0, 255, 0)
    # Bars/banner leave together at the end.
    bar, alpha, _ = intro_motion(INTRO_DURATION_MS - 100)
    assert 0.0 < bar < 1.0 and 0 < alpha < 255


def test_geometry_and_pattern_accents():
    rect = banner_rect(BOARD_W, BOARD_H)
    assert 0 <= rect[0] and rect[0] + rect[2] <= BOARD_W
    assert 0 <= rect[1] and rect[1] + rect[3] <= BOARD_H
    assert rect[1] + rect[3] // 2 == BOARD_H // 2  # centered
    large = banner_rect(BOARD_W, BOARD_H, large_text=True)
    assert large[3] > rect[3]
    xs = hatch_xs(BOARD_W)
    assert xs and all(0 <= x < BOARD_W for x in xs)
    assert hatch_xs(0) == ()
    centers = diamond_centers(rect)
    assert len(centers) == 5
    assert all(rect[0] < x < rect[0] + rect[2] for x, _ in centers)
    assert intro_lines("Pyre Tyrant")[0] == "BOSS — Pyre Tyrant"


def _boss_game():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None
    return game, boss


def test_draw_gates_on_sight_and_never_saves_tracker(screen, font):
    game, boss = _boss_game()
    game.visible.discard(boss.position)
    draw(screen, game, font, now_ms=1000)
    assert not game.boss_intro.seen
    unseen_top = screen.get_at((10, 30))[:3]

    game.visible.add(boss.position)
    draw(screen, game, font, now_ms=2000)
    draw(screen, game, font, now_ms=2600)  # bars fully in
    assert game.boss_intro.seen and game.boss_intro.active
    assert screen.get_at((10, 30))[:3] == (4, 4, 8)  # letterbox
    assert screen.get_at((10, BOARD_H - 30))[:3] == (4, 4, 8)
    assert screen.get_at((10, 30))[:3] != unseen_top
    rect = banner_rect(BOARD_W, BOARD_H)
    assert screen.get_at((rect[0] + 1, rect[1] + 1))[:3] != (12, 12, 20)

    # After the cinematic the bars are gone for good.
    draw(screen, game, font, now_ms=2000 + INTRO_DURATION_MS + 100)
    assert not game.boss_intro.active
    assert screen.get_at((10, 30))[:3] != (4, 4, 8)

    # Presentation only: nothing about the intro reaches the save.
    assert "boss_intro" not in game.to_save_data()


def test_any_key_skips_without_spending_a_turn(screen, font):
    game, boss = _boss_game()
    game.visible.add(boss.position)
    now = pygame.time.get_ticks()
    draw(screen, game, font, now_ms=now)
    assert game.boss_intro.active
    position, turn = game.player.position, game.turn_count
    handle_key(pygame.K_RIGHT, game)
    assert not game.boss_intro.active
    assert game.player.position == position
    assert game.turn_count == turn
    # The next key acts normally again (no sticky consumption).
    handle_key(pygame.K_RIGHT, game)
    assert game.turn_count != turn or game.player.position != position


def test_draw_reduced_intensity_zero_renderers_palettes(screen, font):
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            game, boss = _boss_game()
            game.visible.add(boss.position)
            game.large_text = True
            game.reduced_motion = True
            draw(screen, game, font, renderer=renderer,
                 palette=palette, now_ms=1000)
            draw(screen, game, font, renderer=renderer,
                 palette=palette, now_ms=1600)
            # Static banner, no letterbox bars.
            assert screen.get_at((10, 30))[:3] != (4, 4, 8)
            rect = banner_rect(BOARD_W, BOARD_H, large_text=True)
            assert screen.get_at(
                (rect[0] + 1, rect[1] + 1)
            )[:3] != (12, 12, 20)

    game, boss = _boss_game()
    game.visible.add(boss.position)
    game.effects_intensity = 0
    draw(screen, game, font, now_ms=1000)
    draw(screen, game, font, now_ms=1600)
    assert game.boss_intro.seen and not game.boss_intro.active
    assert screen.get_at((10, 30))[:3] != (4, 4, 8)
    rect = banner_rect(BOARD_W, BOARD_H)
    # No banner border at the cinematic rect either.
    assert screen.get_at((rect[0] + 1, rect[1] + 1))[:3] != (230, 80, 220)
