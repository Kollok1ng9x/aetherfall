"""Frame-time benchmark tool + render-cache pixel identity.

``tools/frame_time.py`` renders menu/floor/effects scenes headlessly
through the real ``draw``. These tests lock the statistics math, that
the scenes build and measure, and that the caches added from its
profile (pure color math, AO strips, vignette overlay, unseen-tile
early-out) render pixel-identically on repeat draws.
"""

import importlib.util
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.biomes import apply_tint, biome_for_depth
from aetherfall.core.palette import semantic_color
from aetherfall.core.visuals import floor_bevel, shade, wall_faces
from aetherfall.main import Game, draw

_spec = importlib.util.spec_from_file_location(
    "frame_time",
    Path(__file__).resolve().parents[1] / "tools" / "frame_time.py",
)
frame_time = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = frame_time  # dataclasses resolve via sys.modules
_spec.loader.exec_module(frame_time)


def test_percentile_nearest_rank():
    values = [float(n) for n in range(1, 101)]
    assert frame_time.percentile(values, 0.95) == 95.0
    assert frame_time.percentile(values, 0.5) == 50.0
    assert frame_time.percentile([7.0], 0.95) == 7.0
    with pytest.raises(ValueError):
        frame_time.percentile([], 0.95)


def test_summarize_reports_mean_median_p95_max():
    stats = frame_time.summarize("floor", [10.0, 20.0, 30.0, 40.0])
    assert stats.frames == 4
    assert stats.mean_ms == 25.0
    assert stats.median_ms == 25.0
    assert stats.p95_ms == 40.0
    assert stats.max_ms == 40.0
    assert stats.mean_fps == 40.0
    assert stats.as_dict()["scene"] == "floor"
    with pytest.raises(ValueError):
        frame_time.summarize("floor", [])


def test_scenes_build_and_benchmark_headlessly():
    scenes = frame_time.build_scenes(1234)
    assert [scene.name for scene in scenes] == ["menu", "floor", "effects"]
    assert scenes[0].game.choosing_difficulty
    assert scenes[2].before_frame is not None
    pygame.init()
    try:
        screen = pygame.display.set_mode(
            (frame_time.WINDOW_WIDTH, frame_time.WINDOW_HEIGHT)
        )
        font = pygame.font.SysFont(None, 20)
        for scene in scenes:
            stats = frame_time.benchmark_scene(
                scene, screen, font, frames=3, warmup=2
            )
            assert stats.frames == 3
            assert stats.mean_ms > 0
            assert stats.max_ms >= stats.p95_ms >= stats.median_ms > 0
        with pytest.raises(ValueError):
            frame_time.benchmark_scene(scenes[0], screen, font, frames=0)
    finally:
        pygame.quit()


def test_cached_color_math_matches_the_formulas():
    # The lru_cached helpers must return exactly what the uncached
    # formulas did, including clamping and repeat (cache-hit) calls.
    for color, factor in [((10, 200, 255), 1.45), ((0, 0, 0), 0.5),
                          ((250, 128, 3), 2.0), ((90, 90, 90), 1.0)]:
        expected = tuple(
            max(0, min(255, round(channel * factor))) for channel in color
        )
        assert shade(color, factor) == expected
        assert shade(color, factor) == expected
    base = (100, 120, 140)
    assert wall_faces(base) == (shade(base, 1.45), base, shade(base, 0.62))
    assert floor_bevel(base) == (shade(base, 1.35), shade(base, 0.55))
    tint = (1.1, 0.9, 0.8)
    assert apply_tint(base, tint) == tuple(
        max(0, min(255, round(c * f))) for c, f in zip(base, tint, strict=True)
    )
    assert sprites.dim(base) == tuple(channel // 3 for channel in base)
    assert biome_for_depth(5).name == "Ember Halls"
    assert semantic_color("default", "floor") == semantic_color(
        "default", "floor"
    )


def _frame_bytes(game, now_ms=1000):
    pygame.init()
    try:
        screen = pygame.display.set_mode(
            (frame_time.WINDOW_WIDTH, frame_time.WINDOW_HEIGHT)
        )
        font = pygame.font.SysFont(None, 20)
        draw(screen, game, font, renderer="sprites", now_ms=now_ms)
        return pygame.image.tobytes(screen, "RGB")
    finally:
        pygame.quit()


def test_repeat_frames_are_pixel_identical_with_warm_caches():
    # Fully explored floor exercises memory-tile shades, AO strips,
    # and the vignette overlay; the second draw hits every cache and
    # must not drift by a single pixel. A mostly-unseen floor covers
    # the unseen-tile early-out the same way.
    explored = Game(seed=1234)
    explored.level = 5
    explored.explored = {(x, y) for y in range(28) for x in range(44)}
    assert _frame_bytes(explored) == _frame_bytes(explored)

    unseen = Game(seed=1234)
    assert _frame_bytes(unseen) == _frame_bytes(unseen)
    # Unseen tiles really are the flat unseen color, not tinted.
    pygame.init()
    try:
        screen = pygame.display.set_mode(
            (frame_time.WINDOW_WIDTH, frame_time.WINDOW_HEIGHT)
        )
        font = pygame.font.SysFont(None, 20)
        draw(screen, unseen, font, renderer="sprites", now_ms=1000)
        far = next(
            (x, y)
            for y in range(28)
            for x in range(44)
            if (x, y) not in unseen.explored
        )
        assert screen.get_at((far[0] * 24 + 12, far[1] * 24 + 12))[:3] == (
            sprites.COLOR_UNSEEN
        )
    finally:
        pygame.quit()
