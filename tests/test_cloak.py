"""Hero cloak cloth trail (presentation only).

Verlet-segmented ribbon pinned at the hero's shoulders: lags
glides, streams on a noted dash, sways in deterministic wind at
idle. Reduced motion dampens to a near-static drape, intensity
0 removes it, teleports re-seed, palettes remap the colors, and
nothing is saved.
"""

import math
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.cloak import (
    CLOAK_SEGMENT_PX,
    CLOAK_SEGMENTS,
    CloakSim,
    cloak_colors,
    segment_alpha,
    segment_half_width_px,
    wind_vector,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
)
from aetherfall.core.visuals import VisualEffects
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)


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


def hero(position=(2, 2), hp=40):
    return Fighter(
        name="Hero", hp=hp, max_hp=40, attack=8, defense=2, speed=10,
        position=position, color=(240, 220, 120),
    )


def run(sim, anchors, **kwargs):
    """Step ``sim`` through ``(now_ms, anchor)`` frames."""
    segments = ()
    for now_ms, anchor in anchors:
        segments = sim.step(anchor, now_ms, **kwargs)
    return segments


def idle_frames(seconds=4, anchor=(120.0, 120.0)):
    return [(t, anchor) for t in range(0, seconds * 1000, 33)]


def glide_frames(distance=24.0, duration=120, start=(100.0, 100.0)):
    frames = [(0, start)]
    for t in range(33, 1500, 33):
        moved = min(distance, distance * t / duration)
        frames.append((t, (start[0] + moved, start[1])))
    return frames


# -- pure math -------------------------------------------------------


def test_wind_is_deterministic_bounded_and_stilled_by_reduced_motion():
    assert wind_vector(1234) == wind_vector(1234)
    for t in range(0, 10000, 137):
        wind_x, wind_y = wind_vector(t)
        assert -1.0 <= wind_x <= 1.0
        assert -0.35 <= wind_y <= 0.35
        assert wind_vector(t, reduced_motion=True) == (0.0, 0.0)


def test_cloak_colors_match_sprite_and_palettes():
    # Default/colorblind base matches the hero sprite's cloak body.
    assert cloak_colors(PALETTE_DEFAULT)[0] == (70, 90, 200)
    assert cloak_colors(PALETTE_COLORBLIND)[0] == (0, 114, 178)
    # Trim ties to the hero color per palette; junk means default.
    assert cloak_colors(PALETTE_COLORBLIND)[1] == (240, 228, 66)
    assert cloak_colors(PALETTE_HIGH_CONTRAST)[1] == (255, 255, 0)
    assert cloak_colors("junk") == cloak_colors(PALETTE_DEFAULT)


def test_alpha_and_width_taper_toward_hem():
    alphas = [segment_alpha(i) for i in range(CLOAK_SEGMENTS)]
    assert alphas == sorted(alphas, reverse=True)
    assert alphas[0] > alphas[-1] > 0
    widths = [
        segment_half_width_px(i) for i in range(CLOAK_SEGMENTS + 1)
    ]
    assert widths == sorted(widths, reverse=True)
    # Shoulder width stays inside the hero tile.
    assert widths[0] * 2 < TILE_SIZE


def test_intensity_scales_alpha_and_zero_removes():
    assert segment_alpha(0, intensity=0) == 0
    assert 0 < segment_alpha(0, intensity=50) < segment_alpha(0)
    assert segment_half_width_px(0, intensity=50) < (
        segment_half_width_px(0)
    )
    # Reduced motion keeps a steady drape even at intensity 0.
    assert segment_alpha(0, intensity=0, reduced_motion=True) > 0


# -- simulation ------------------------------------------------------


def test_idle_cloak_hangs_and_sways_in_wind():
    sim = CloakSim()
    tails = []
    for now_ms, anchor in idle_frames():
        segments = sim.step(anchor, now_ms)
        tails.append(sim.points[-1])
    assert len(segments) == CLOAK_SEGMENTS
    # Hangs below the shoulders, hem swaying side to side.
    assert all(tail[1] > 140 for tail in tails)
    sway = max(t[0] for t in tails) - min(t[0] for t in tails)
    assert 3 < sway < 16
    # Segment lengths hold exactly (distance constraints).
    for index in range(CLOAK_SEGMENTS):
        length = math.hypot(
            sim.points[index + 1][0] - sim.points[index][0],
            sim.points[index + 1][1] - sim.points[index][1],
        )
        assert length == pytest.approx(CLOAK_SEGMENT_PX, abs=0.01)


def test_cloak_lags_behind_a_glide_then_settles():
    sim = CloakSim()
    frames = glide_frames()
    # Mid/just after the 120ms glide the hem is still well
    # behind (west of) the shoulders.
    run(sim, [frame for frame in frames if frame[0] <= 165])
    assert sim.points[-1][0] < sim.points[0][0] - 12
    # Long after arrival it drapes down-trailing, not stretched.
    run(sim, [frame for frame in frames if frame[0] > 165])
    assert sim.points[-1][1] > sim.points[0][1] + 20
    assert sim.points[-1][0] < sim.points[0][0]


def test_dash_streams_cloth_horizontally_behind():
    sim = CloakSim()
    sim.step((100.0, 100.0), 0)
    for t in range(33, 300, 33):
        moved = min(48.0, 48.0 * t / 240)
        sim.step(
            (100.0 + moved, 100.0), t,
            dash=True, dash_direction=(1.0, 0.0),
        )
    # Streamed out behind: hem far west, near shoulder height,
    # unlike the hanging idle drape.
    assert sim.points[-1][0] < sim.points[0][0] - 20
    assert abs(sim.points[-1][1] - sim.points[0][1]) < 12


def test_reduced_motion_dampens_to_static_drape():
    sim = CloakSim()
    tails = []
    for now_ms, anchor in idle_frames():
        segments = sim.step(anchor, now_ms, reduced_motion=True)
        tails.append(sim.points[-1])
    assert len(segments) == CLOAK_SEGMENTS  # dampened, not removed
    sway = max(t[0] for t in tails) - min(t[0] for t in tails)
    assert sway < 0.5
    # A dash does not stream it either: hem stays hanging below
    # the shoulders instead of flying out horizontally.
    sim = CloakSim()
    sim.step((100.0, 100.0), 0, reduced_motion=True)
    for t in range(33, 300, 33):
        moved = min(48.0, 48.0 * t / 240)
        sim.step(
            (100.0 + moved, 100.0), t,
            dash=True, dash_direction=(1.0, 0.0),
            reduced_motion=True,
        )
    assert sim.points[-1][1] > sim.points[0][1] + 15


def test_intensity_zero_draws_nothing_but_keeps_sim_warm():
    sim = CloakSim()
    assert run(sim, idle_frames(1), intensity=0) == ()
    # Re-enabling resumes from the warm chain, no pop to origin.
    segments = sim.step((120.0, 120.0), 1100)
    assert len(segments) == CLOAK_SEGMENTS
    assert sim.points[0] == (120.0, 120.0)


def test_teleport_reseeds_instead_of_streaking():
    sim = CloakSim()
    run(sim, idle_frames(1))
    sim.step((400.0, 300.0), 1100)  # blink across the board
    assert sim.points[0] == (400.0, 300.0)
    assert all(point[0] > 370 for point in sim.points)


def test_same_frame_redraw_holds_cloth_still():
    sim = CloakSim()
    run(sim, idle_frames(1))
    before = list(sim.points)
    sim.step((120.0, 120.0), 990)
    assert sim.points == before


def test_simulation_is_deterministic():
    frames = glide_frames() + idle_frames(1, anchor=(124.0, 100.0))
    first, second = CloakSim(), CloakSim()
    run(first, frames)
    run(second, frames)
    assert first.points == second.points


def test_ribbon_quads_taper_and_shade():
    sim = CloakSim()
    segments = run(sim, idle_frames(1))
    assert [s.index for s in segments] == list(range(CLOAK_SEGMENTS))
    assert segments[0].alpha > segments[-1].alpha
    assert segments[0].shade > segments[-1].shade
    for segment in segments:
        assert len(segment.polygon) == 4


# -- VisualEffects integration ---------------------------------------


def test_visual_effects_cloak_follows_hero_and_dash():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    segments = effects.hero_cloak(fighter, 0)
    assert len(segments) == CLOAK_SEGMENTS
    # Noted dash + two-tile jump: cloth streams behind.
    effects.note_dash(fighter, (2, 2), (4, 2))
    fighter.position = (4, 2)
    effects.observe([(fighter, True, True)], 33)
    for t in range(66, 400, 33):
        segments = effects.hero_cloak(fighter, t)
    assert segments
    anchor_x = segments[0].polygon[0][0]
    hem_x = segments[-1].polygon[2][0]
    assert hem_x < anchor_x


def test_visual_effects_snap_and_reset_redrape_cloak():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    effects.hero_cloak(fighter, 100)
    fighter.position = (10, 10)  # blink
    effects.snap(fighter)
    segments = effects.hero_cloak(fighter, 133)
    # Re-draped at the destination tile, nothing near the origin.
    assert all(
        point[0] > 9 * TILE_SIZE
        for segment in segments
        for point in segment.polygon
    )
    effects.reset()
    assert effects.hero_cloak(fighter, 200)


def test_dead_hero_wears_no_cloak():
    effects = VisualEffects()
    fighter = hero(hp=0)
    assert effects.hero_cloak(fighter, 0) == ()


# -- rendering --------------------------------------------------------


def test_draw_hero_cloak_paints_in_all_modes_and_palettes(screen):
    sim = CloakSim()
    segments = run(sim, idle_frames(1))
    for mode in (sprites.RENDERER_SPRITES, sprites.RENDERER_SHAPES):
        for palette in (
            PALETTE_DEFAULT, PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST,
        ):
            screen.fill((0, 0, 0))
            sprites.draw_hero_cloak(
                screen, segments, tile=TILE_SIZE, mode=mode,
                palette=palette,
            )
            painted = sum(
                1
                for x in range(90, 160, 2)
                for y in range(110, 170, 2)
                if screen.get_at((x, y))[:3] != (0, 0, 0)
            )
            assert painted > 20, (mode, palette)
    # Empty segments are a no-op.
    screen.fill((0, 0, 0))
    sprites.draw_hero_cloak(
        screen, (), tile=TILE_SIZE, mode=sprites.RENDERER_SPRITES,
    )
    assert screen.get_at((120, 130))[:3] == (0, 0, 0)


def test_game_draw_includes_cloak_without_crashing(screen, font):
    game = Game(seed=1234)
    for t in range(0, 1000, 33):
        draw(screen, game, font, now_ms=t)
    # Reduced motion + intensity 0 + shapes + colorblind all draw.
    game.reduced_motion = True
    draw(screen, game, font, renderer="shapes",
         palette=PALETTE_COLORBLIND, now_ms=1100)
    game.reduced_motion = False
    game.effects_intensity = 0
    draw(screen, game, font, now_ms=1200)
