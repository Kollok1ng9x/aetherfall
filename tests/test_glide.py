"""Headless tests for smooth tile glides (core/glide.py).

On top of the 0.19.0 slides: ease-in-out spread across the 30fps
frames, double-steps between frames glide instead of teleporting,
blinks snap even one tile away, a small hop arc lifts the fighter
off its shadow, and light/markers/depth-sort anchor to the visual
(fractional) position. Presentation only throughout: logical
positions, FOV, turn order, and saves are asserted unchanged, and
reduced motion (F3) is instant everywhere.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.glide import (
    GLIDE_HOP_PX,
    GLIDE_MS,
    ease_in_out_cubic,
    glide_duration_ms,
    glide_hop_px,
    glide_offset,
    glide_visual_position,
    is_glideable_step,
    step_tiles,
    visual_position,
)
from aetherfall.core.motion import ease_out_cubic
from aetherfall.core.visuals import VisualEffects, bob_offset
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


def hero(position=(2, 2)):
    return Fighter(
        name="Hero", hp=40, max_hp=40, attack=8, defense=2, speed=10,
        position=position, color=(240, 220, 120),
    )


# -- pure math ------------------------------------------------------------


def test_ease_in_out_endpoints_symmetry_monotonic():
    assert ease_in_out_cubic(0.0) == 0.0
    assert ease_in_out_cubic(1.0) == 1.0
    assert ease_in_out_cubic(0.5) == 0.5
    assert ease_in_out_cubic(-1.0) == 0.0  # clamped
    assert ease_in_out_cubic(2.0) == 1.0
    samples = [ease_in_out_cubic(i / 40) for i in range(41)]
    assert samples == sorted(samples)
    # Spread across the ~4 frames of a 120ms glide at 30fps: the
    # old ease-out was ~88% arrived by frame two (a smear-teleport);
    # ease-in-out is still travelling at every intermediate frame.
    for frame_ms in (33, 66, 99):
        progress = ease_in_out_cubic(frame_ms / GLIDE_MS)
        assert 0.0 < progress < 1.0
    assert ease_in_out_cubic(66 / GLIDE_MS) < ease_out_cubic(66 / GLIDE_MS)


def test_glideable_steps_and_durations():
    assert step_tiles((2, 2), (4, 3)) == 2
    assert is_glideable_step((2, 2), (3, 2))  # single step
    assert is_glideable_step((2, 2), (4, 2))  # double-step between frames
    assert is_glideable_step((2, 2), (4, 4))
    assert not is_glideable_step((2, 2), (2, 2))  # no move
    assert not is_glideable_step((2, 2), (5, 2))  # teleport
    assert glide_duration_ms(0) == 0
    assert glide_duration_ms(1) == GLIDE_MS == 120
    assert glide_duration_ms(2) == 240
    assert glide_duration_ms(9) == 240  # capped


def test_glide_position_offset_hop_and_reduced_motion():
    # Exact endpoints, halfway at half time, deterministic.
    assert glide_visual_position((2.0, 2.0), (3, 2), 0, 0) == (2.0, 2.0)
    assert glide_visual_position((2.0, 2.0), (3, 2), 0, 60) == (2.5, 2.0)
    assert glide_visual_position((2.0, 2.0), (3, 2), 0, GLIDE_MS) == (3.0, 2.0)
    assert glide_offset((2.0, 2.0), (4, 2), 0, 0, duration_ms=240) == (
        -2 * TILE_SIZE, 0,
    )
    assert glide_offset((2.0, 2.0), (4, 2), 0, 120, duration_ms=240) == (
        -TILE_SIZE, 0,
    )
    # Hop: grounded at both ends, peak mid-flight, never reduced.
    assert glide_hop_px(0, 0) == 0
    assert glide_hop_px(0, GLIDE_MS) == 0
    assert glide_hop_px(0, GLIDE_MS // 2) == GLIDE_HOP_PX
    assert glide_hop_px(0, 60, reduced_motion=True) == 0
    # Reduced motion is the destination at every instant.
    for now in (0, 30, 60, 119):
        assert glide_visual_position(
            (2.0, 2.0), (3, 2), 0, now, reduced_motion=True
        ) == (3.0, 2.0)
        assert glide_offset((2.0, 2.0), (3, 2), 0, now, reduced_motion=True) == (0, 0)
    assert visual_position((3, 2), (-12, 6)) == (2.5, 2.25)


# -- observer integration ---------------------------------------------------


def test_double_step_between_frames_glides_over_240ms():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    fighter.position = (4, 2)  # two steps, one rendered frame
    effects.observe([(fighter, True, True)], 100)
    assert effects.slide_offset(fighter, 100) == (-2 * TILE_SIZE, 0)
    assert effects.slide_offset(fighter, 220) == (-TILE_SIZE, 0)
    assert effects.slide_offset(fighter, 300) != (0, 0)  # still travelling
    assert effects.slide_offset(fighter, 340) == (0, 0)
    # A 3-tile jump still snaps (teleport), hop and all.
    fighter.position = (7, 2)
    effects.observe([(fighter, True, True)], 500)
    assert effects.slide_offset(fighter, 500) == (0, 0)
    assert effects.slide_hop(fighter, 560) == 0


def test_snap_makes_one_tile_teleport_instant():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    fighter.position = (3, 2)  # blink landing one tile away
    effects.snap(fighter)
    effects.observe([(fighter, True, True)], 100)
    assert effects.slide_offset(fighter, 100) == (0, 0)
    assert effects.visual_position(fighter, 100) == (3.0, 2.0)
    # Snap also kills a glide already in flight, and a later real
    # step still glides from the snapped tile.
    fighter.position = (4, 2)
    effects.observe([(fighter, True, True)], 200)
    assert effects.slide_offset(fighter, 200) != (0, 0)
    effects.snap(fighter)
    assert effects.slide_offset(fighter, 200) == (0, 0)
    fighter.position = (5, 2)
    effects.observe([(fighter, True, True)], 300)
    assert effects.slide_offset(fighter, 300) == (-TILE_SIZE, 0)


def test_visual_position_and_hop_follow_the_glide():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    assert effects.visual_position(fighter, 0) == (2.0, 2.0)  # at rest
    fighter.position = (3, 2)
    effects.observe([(fighter, True, True)], 100)
    # Mid-glide the anchor (light/markers/depth) is between tiles;
    # reduced motion anchors exactly on the logical tile.
    assert effects.visual_position(fighter, 160) == (2.5, 2.0)
    assert effects.visual_position(fighter, 160, reduced_motion=True) == (3.0, 2.0)
    assert effects.visual_position(fighter, 220) == (3.0, 2.0)
    # Hop lifts the fighter above its shadow (slide-only) offset.
    assert effects.slide_hop(fighter, 160) == GLIDE_HOP_PX
    offset, _flash = effects.fighter_offset(fighter, 160)
    slide = effects.slide_offset(fighter, 160)
    phase = 3 * 31 + 2 * 17 + sum(ord(c) for c in "Hero")
    bob = bob_offset(160, phase)
    assert offset == (slide[0] + bob[0], slide[1] + bob[1] - GLIDE_HOP_PX)
    still, _ = effects.fighter_offset(fighter, 160, reduced_motion=True)
    assert still == (0, 0)


# -- game integration -------------------------------------------------------


def _legal_steps(game):
    x, y = game.player.position
    steps = [
        (dx, dy)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        if game.grid[y + dy][x + dx] == 0
        and game.enemy_at((x + dx, y + dy)) is None
    ]
    assert steps
    return steps[0]


def test_blink_snaps_in_game(screen, font):
    game = Game(seed=1234)
    game.inventory["blink_scroll"] = 1
    draw(screen, game, font, now_ms=0)
    assert game.use_blink_scroll()
    draw(screen, game, font, now_ms=16)
    # Wherever it landed, the hero is drawn on the destination tile
    # immediately — no glide across the floor.
    assert game.visual_effects.slide_offset(game.player, 16) == (0, 0)
    assert game.visual_effects.visual_position(game.player, 16) == (
        float(game.player.position[0]),
        float(game.player.position[1]),
    )


def test_double_move_glide_never_changes_rules_or_saves(screen, font):
    animated = Game(seed=1234)
    plain = Game(seed=1234)
    step = _legal_steps(animated)
    draw(screen, animated, font, now_ms=0)
    # Two moves before the next frame: one observed 2-tile jump.
    animated.player_move(*step)
    animated.player_move(-step[0], -step[1])
    animated.player_move(*step)
    for now in (16, 80, 160, 400):
        draw(screen, animated, font, now_ms=now)
        draw(screen, animated, font, renderer="shapes", now_ms=now)
    plain.player_move(*step)
    plain.player_move(-step[0], -step[1])
    plain.player_move(*step)
    assert animated.turn_count == plain.turn_count == 3
    assert animated.player.position == plain.player.position
    assert animated.visible == plain.visible
    assert animated.to_save_data() == plain.to_save_data()
    # Loading snaps: no glide state survives a save.
    loaded = Game.from_save_data(animated.to_save_data())
    assert loaded.visual_effects.visual_position(loaded.player, 16) == (
        float(loaded.player.position[0]),
        float(loaded.player.position[1]),
    )
