"""Low-health vignette (#45) + pickup sparkle (#43): presentation only."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.low_health import (
    EDGE_DEPTH_PX,
    PULSE_PERIOD_MS,
    edge_alpha,
    intensity,
    is_low_health,
    pulse,
    severity,
)
from aetherfall.core.visuals import VisualEffects
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw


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


def test_threshold_and_severity():
    assert not is_low_health(11, 40)  # 27.5%
    assert is_low_health(10, 40)  # exactly 25%
    assert is_low_health(1, 40)
    assert not is_low_health(0, 40)  # dead: death banner instead
    assert not is_low_health(5, 0)
    assert severity(10, 40) == 0.0
    assert 0.0 < severity(5, 40) < severity(1, 40) <= 1.0
    assert severity(40, 40) == 0.0


def test_intensity_scales_and_pulses_slowly():
    assert intensity(40, 40, 0) == 0.0
    assert intensity(11, 40, 0) == 0.0
    low = intensity(10, 40, 0, reduced_motion=True)
    critical = intensity(1, 40, 0, reduced_motion=True)
    assert 0.0 < low < critical <= 1.0
    # Pulse period keeps frequency under the 2 Hz ceiling.
    assert 1000 / PULSE_PERIOD_MS < 2.0
    values = {round(pulse(t), 3) for t in range(0, PULSE_PERIOD_MS, 50)}
    assert len(values) > 5 and max(values) <= 1.0 and min(values) >= 0.72
    # Reduced motion: perfectly steady at any clock.
    assert pulse(0, reduced_motion=True) == pulse(123456, reduced_motion=True)
    assert intensity(2, 40, 0, reduced_motion=True) == intensity(
        2, 40, 99999, reduced_motion=True
    )


def test_edge_alpha_never_reaches_center():
    assert edge_alpha(0, 1.0) > edge_alpha(EDGE_DEPTH_PX // 2, 1.0) > 0
    assert edge_alpha(EDGE_DEPTH_PX, 1.0) == 0
    assert edge_alpha(EDGE_DEPTH_PX + 50, 1.0) == 0
    assert edge_alpha(0, 0.0) == 0
    assert edge_alpha(-1, 1.0) == 0


def _game_at_hp(hp):
    game = Game(seed=1234)
    game.choosing_difficulty = False
    game.player.hp = hp
    return game


def test_vignette_darkens_edges_not_center(screen, font):
    healthy = _game_at_hp(40)
    draw(screen, healthy, font, now_ms=0)
    center_before = screen.get_at(
        (GRID_WIDTH * TILE_SIZE // 2, GRID_HEIGHT * TILE_SIZE // 2)
    )[:3]
    corner_before = screen.get_at((2, 2))[:3]

    hurt = _game_at_hp(4)
    draw(screen, hurt, font, now_ms=0)
    center_after = screen.get_at(
        (GRID_WIDTH * TILE_SIZE // 2, GRID_HEIGHT * TILE_SIZE // 2)
    )[:3]
    corner_after = screen.get_at((2, 2))[:3]
    assert center_after == center_before
    assert sum(corner_after) != sum(corner_before)


def test_vignette_both_renderers_and_palettes(screen, font):
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            game = _game_at_hp(2)
            game.reduced_motion = True
            draw(screen, game, font, renderer=renderer, palette=palette, now_ms=0)
            # LOW HP plate near top-center: some non-background pixels.
            row = [
                screen.get_at((x, 14))[:3]
                for x in range(GRID_WIDTH * TILE_SIZE // 2 - 60,
                               GRID_WIDTH * TILE_SIZE // 2 + 60)
            ]
            assert any(px != (12, 12, 20) for px in row)


def test_no_vignette_when_dead_or_menu(screen, font):
    game = _game_at_hp(0)
    draw(screen, game, font, now_ms=0)  # death banner, no crash
    game = _game_at_hp(2)
    game.choosing_difficulty = True
    draw(screen, game, font, now_ms=0)


def test_pickup_sparkle_particles():
    effects = VisualEffects()
    effects.queue_burst("pickup", (3, 3))
    game = Game(seed=1234)
    effects.observe([(game.player, True, True)], 1000)
    particles = effects.particles(1100)
    assert particles and all(kind == "pickup" for *_, kind in particles)
    assert all(pos == (3, 3) for pos, *_ in particles)
    # Reduced motion: no sparkle at all.
    assert effects.particles(1100, reduced_motion=True) == []
    # Expires.
    assert effects.particles(5000) == []


def test_pickup_queues_sparkle_without_gameplay_change(screen, font):
    game = _game_at_hp(40)
    game.enemies = []
    item = game.items[0]
    game.player.position = item.position
    before_hp = game.player.hp
    game._pick_up_items()
    assert game.player.hp == before_hp
    draw(screen, game, font, now_ms=1000)
    particles = game.visual_effects.particles(1100)
    assert any(kind == "pickup" for *_, kind in particles)
