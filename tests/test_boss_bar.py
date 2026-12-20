"""Boss health bar + intro banner: presentation only, seen-gated."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.boss_bar import (
    BANNER_DURATION_MS,
    BossBarTracker,
    banner_motion,
    banner_rect,
    bar_label,
    bar_rect,
    filled_px,
    hp_fraction,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw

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


def observe(tracker, *, visible, now_ms=0, hp=48, level=5, reduced=False):
    return tracker.observe(
        level=level,
        boss_key="aether_warden",
        boss_name="Aether Warden",
        hp=hp,
        max_hp=48,
        boss_visible=visible,
        now_ms=now_ms,
        reduced_motion=reduced,
    )


def test_unseen_boss_reveals_nothing():
    tracker = BossBarTracker()
    view = observe(tracker, visible=False, now_ms=1000)
    assert not view.visible
    assert view.name == "" and view.label == ""
    assert not view.banner_visible
    assert not tracker.seen


def test_first_sighting_banners_then_bar_latches_out_of_view():
    tracker = BossBarTracker()
    observe(tracker, visible=False, now_ms=0)
    view = observe(tracker, visible=True, now_ms=1000)
    assert view.visible and view.banner_visible
    assert view.banner_title == "BOSS — Aether Warden"
    assert view.label == "BOSS — Aether Warden   HP 48/48"
    # Banner ends, but the bar persists while the boss lives --
    # even out of view (name/HP only, never a position).
    later = observe(tracker, visible=False, now_ms=1000 + BANNER_DURATION_MS)
    assert later.visible and not later.banner_visible
    hurt = observe(tracker, visible=False, now_ms=99999, hp=12)
    assert hurt.fraction == 0.25
    assert hurt.label.endswith("HP 12/48")


def test_dead_or_new_boss_clears_latch():
    tracker = BossBarTracker()
    observe(tracker, visible=True, now_ms=0)
    assert not observe(tracker, visible=True, now_ms=100, hp=0).visible
    assert not tracker.seen
    # Next boss floor: unseen again until sighted, then re-banners.
    assert not observe(tracker, visible=False, now_ms=200, level=10).visible
    view = observe(tracker, visible=True, now_ms=300, level=10)
    assert view.visible and view.banner_visible


def test_banner_motion_and_reduced_motion_steady():
    assert banner_motion(-1) == (0, 0)
    assert banner_motion(BANNER_DURATION_MS) == (0, 0)
    alpha, offset = banner_motion(0)
    assert 0 < alpha < 255 and offset < 0  # slides/fades in, but shows
    assert banner_motion(1000) == (255, 0)  # settled
    fading, _ = banner_motion(BANNER_DURATION_MS - 100)
    assert 0 < fading < 255
    # Reduced motion: steady full alpha, no offset, whole duration.
    for elapsed in (0, 100, 1000, BANNER_DURATION_MS - 1):
        assert banner_motion(elapsed, reduced_motion=True) == (255, 0)


def test_labels_fill_and_layout():
    assert bar_label("Pyre Tyrant", 0, 54) == "BOSS — Pyre Tyrant   HP 0/54"
    assert hp_fraction(60, 48) == 1.0 and hp_fraction(5, 0) == 0.0
    assert filled_px(100, 48, 48) == 100
    assert filled_px(100, 24, 48) == 50
    assert 0 < filled_px(600, 1, 48) < 20  # living sliver
    assert filled_px(100, 0, 48) == 0

    bar = bar_rect(BOARD_W)
    assert bar[1] == 8 and bar[0] + bar[2] <= BOARD_W
    assert bar_rect(BOARD_W, large_text=True)[3] > bar[3]
    # Drops clear of the low-HP plate instead of covering it.
    assert bar_rect(BOARD_W, low_hp_plate=True)[1] > bar[1] + bar[3]
    banner = banner_rect(BOARD_W)
    assert banner[1] >= bar[1] + bar[3]
    assert banner[0] >= 0 and banner[0] + banner[2] <= BOARD_W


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
    assert not game.boss_bar.seen
    bar = bar_rect(BOARD_W)
    unseen_pixel = screen.get_at((bar[0] + 1, bar[1] + 1))[:3]

    game.visible.add(boss.position)
    draw(screen, game, font, now_ms=2000)
    assert game.boss_bar.seen
    # Panel border (accent) now paints the bar's top-left corner.
    assert screen.get_at((bar[0] + 1, bar[1] + 1))[:3] != unseen_pixel
    banner = banner_rect(BOARD_W, offset_y=-18)
    assert screen.get_at((banner[0] + 1, banner[1] + 20))[:3] != (12, 12, 20)

    # Out of view after the banner: bar stays, banner goes.
    game.visible.discard(boss.position)
    draw(screen, game, font, now_ms=2000 + BANNER_DURATION_MS + 100)
    assert screen.get_at((bar[0] + 1, bar[1] + 1))[:3] != unseen_pixel

    # Dead boss: bar hides.
    boss.hp = 0
    draw(screen, game, font, now_ms=99999)
    assert not game.boss_bar.seen

    # Presentation only: nothing about the bar reaches the save.
    assert "boss_bar" not in game.to_save_data()


def test_draw_both_renderers_palettes_large_and_reduced(screen, font):
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            game, boss = _boss_game()
            game.visible.add(boss.position)
            game.large_text = True
            game.reduced_motion = True
            game.player.hp = 4  # low-HP plate + boss bar must coexist
            draw(
                screen, game, font,
                renderer=renderer, palette=palette, now_ms=500,
            )
            assert game.boss_bar.seen
            bar = bar_rect(BOARD_W, large_text=True, low_hp_plate=True)
            row = [
                screen.get_at((x, bar[1] + 1))[:3]
                for x in range(bar[0], bar[0] + bar[2])
            ]
            assert any(px != (12, 12, 20) for px in row)
