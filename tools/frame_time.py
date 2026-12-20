#!/usr/bin/env python3
"""Headless frame-time benchmark for Aetherfall rendering.

Renders representative scenes through the real ``aetherfall.main.draw``
with dummy SDL drivers and reports mean/median/p95/max frame times in
milliseconds, so visual work can be checked against the game's frame
budget (the main loop caps at 30 FPS, i.e. 33.3 ms per frame) instead
of guessed at. Scenes:

- ``menu``: run-start difficulty menu over the first floor, exactly
  what the game draws before a run starts.
- ``floor``: a normal floor mid-exploration (hero walked toward the
  stairs through the real move rules, normal field of view).
- ``effects``: a busy late floor — fully explored (minimap/memory
  tiles), Ember Halls ambient particles and color grade, aiming
  telegraphs, and particle bursts / hit flashes / floating numbers /
  board shake re-triggered throughout, so effects stay alive for the
  whole measurement instead of expiring after the first frames.

The animation clock advances 33 ms per frame (one 30 FPS tick), so
torch flicker, idle bob, glow pulses, and particles animate as they
would in play. Warmup frames (font/sprite caches filling) are
rendered but not measured. Numbers are machine-dependent: compare
before/after on the same machine, and treat the dummy driver's
``pygame.display.flip()`` as free — this measures draw cost, not
compositor/vsync cost on a real display.

Usage (from the repository root)::

    python tools/frame_time.py
    python tools/frame_time.py --frames 600 --json
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

# Headless by default: must be set before pygame is imported. A
# caller-provided driver wins, so a real-display run stays possible.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pygame

from aetherfall.core.pathfinding import astar
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw

DEFAULT_SEED = 1234
DEFAULT_FRAMES = 300
DEFAULT_WARMUP = 30
FRAME_STEP_MS = 33  # one tick of the game's 30 FPS cap
WINDOW_WIDTH = GRID_WIDTH * TILE_SIZE
WINDOW_HEIGHT = GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT


@dataclass(frozen=True)
class Scene:
    """One benchmark scene: a prepared game plus a per-frame hook.

    ``before_frame(game, frame_index)`` runs untimed before each
    measured frame; the effects scene uses it to keep bursts and
    flashes alive. It must not do rendering work itself.
    """

    name: str
    game: Game
    before_frame: Callable[[Game, int], None] | None = None


@dataclass(frozen=True)
class FrameStats:
    """Summary of one scene's measured frame times, in milliseconds."""

    scene: str
    frames: int
    mean_ms: float
    median_ms: float
    p95_ms: float
    max_ms: float

    @property
    def mean_fps(self) -> float:
        return 1000.0 / self.mean_ms if self.mean_ms > 0 else float("inf")

    def as_dict(self) -> dict:
        return {
            "scene": self.scene,
            "frames": self.frames,
            "mean_ms": round(self.mean_ms, 3),
            "median_ms": round(self.median_ms, 3),
            "p95_ms": round(self.p95_ms, 3),
            "max_ms": round(self.max_ms, 3),
            "mean_fps": round(self.mean_fps, 1),
        }


def percentile(values: list[float], fraction: float) -> float:
    """Nearest-rank percentile of ``values`` (``fraction`` in 0..1)."""
    if not values:
        raise ValueError("percentile of no values")
    ordered = sorted(values)
    rank = max(1, -(-int(fraction * 100) * len(ordered) // 100))
    return ordered[min(rank, len(ordered)) - 1]


def summarize(scene: str, samples_ms: list[float]) -> FrameStats:
    if not samples_ms:
        raise ValueError("no frame samples to summarize")
    return FrameStats(
        scene=scene,
        frames=len(samples_ms),
        mean_ms=statistics.fmean(samples_ms),
        median_ms=statistics.median(samples_ms),
        p95_ms=percentile(samples_ms, 0.95),
        max_ms=max(samples_ms),
    )


def _walk_toward_stairs(game: Game, steps: int) -> None:
    """Walk through the real move rules, as render_screenshot does."""
    for _ in range(steps):
        if not game.player.is_alive:
            break
        path = astar(game.grid, game.player.position, game.stairs)
        if len(path) < 2 or path[1] == game.stairs:
            break
        next_x, next_y = path[1]
        hero_x, hero_y = game.player.position
        game.player_move(next_x - hero_x, next_y - hero_y)


def build_scenes(seed: int = DEFAULT_SEED) -> list[Scene]:
    """Prepare the three representative scenes for ``seed``."""
    menu = Game(seed=seed, choosing_difficulty=True)

    floor = Game(seed=seed)
    _walk_toward_stairs(floor, 18)

    effects = Game(seed=seed)
    _walk_toward_stairs(effects, 18)
    # Busy late floor: Ember Halls (ambient embers + color grade),
    # everything explored so memory tiles and the minimap draw in
    # full, and visible enemies telegraphing.
    effects.level = 5
    effects.explored = {
        (x, y) for y in range(GRID_HEIGHT) for x in range(GRID_WIDTH)
    }
    visible_enemies = [
        enemy
        for enemy in effects.enemies
        if enemy.is_alive and enemy.position in effects.visible
    ]
    for enemy in visible_enemies[:3]:
        enemy.aiming = True
    burst_tiles = [effects.player.position] + [
        enemy.position for enemy in visible_enemies[:5]
    ]

    def keep_effects_alive(game: Game, frame_index: int) -> None:
        # Bursts/flashes/floaters live 420-750 ms (~13-23 frames);
        # re-trigger every 10 frames so the scene stays effects-heavy
        # for the whole run. Hero HP oscillates to retrigger the
        # board shake and hit flash without killing the hero.
        if frame_index % 10:
            return
        for tile in burst_tiles:
            game.visual_effects.queue_burst("death", tile)
        hero = game.player
        hero.hp = hero.max_hp - 1 if hero.hp >= hero.max_hp else hero.max_hp
        for enemy in visible_enemies:
            enemy.hp = enemy.max_hp - 1 if enemy.hp >= enemy.max_hp else enemy.max_hp

    return [
        Scene("menu", menu),
        Scene("floor", floor),
        Scene("effects", effects, keep_effects_alive),
    ]


def benchmark_scene(
    scene: Scene,
    screen: pygame.Surface,
    font: pygame.font.Font,
    *,
    frames: int = DEFAULT_FRAMES,
    warmup: int = DEFAULT_WARMUP,
) -> FrameStats:
    """Render ``scene`` headlessly and summarize measured frame times."""
    if frames < 1:
        raise ValueError("frames must be 1 or more")
    samples: list[float] = []
    for frame_index in range(warmup + frames):
        if scene.before_frame is not None:
            scene.before_frame(scene.game, frame_index)
        now_ms = frame_index * FRAME_STEP_MS
        start = time.perf_counter()
        draw(screen, scene.game, font, renderer="sprites", now_ms=now_ms)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if frame_index >= warmup:
            samples.append(elapsed_ms)
    return summarize(scene.name, samples)


def run_benchmark(
    seed: int = DEFAULT_SEED,
    frames: int = DEFAULT_FRAMES,
    warmup: int = DEFAULT_WARMUP,
) -> list[FrameStats]:
    pygame.init()
    try:
        screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
        font = pygame.font.SysFont(None, 20)
        return [
            benchmark_scene(scene, screen, font, frames=frames, warmup=warmup)
            for scene in build_scenes(seed)
        ]
    finally:
        pygame.quit()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark Aetherfall frame times headlessly "
            "(menu / normal floor / effects-heavy scenes)."
        )
    )
    parser.add_argument(
        "--seed", type=int, default=DEFAULT_SEED,
        help=f"dungeon seed for the scenes (default: {DEFAULT_SEED})",
    )
    parser.add_argument(
        "--frames", type=int, default=DEFAULT_FRAMES,
        help=f"measured frames per scene (default: {DEFAULT_FRAMES})",
    )
    parser.add_argument(
        "--warmup", type=int, default=DEFAULT_WARMUP,
        help=f"unmeasured warmup frames per scene (default: {DEFAULT_WARMUP})",
    )
    parser.add_argument(
        "--json", action="store_true", help="print results as JSON",
    )
    args = parser.parse_args(argv)
    if args.frames < 1:
        parser.error("--frames must be 1 or more")
    if args.warmup < 0:
        parser.error("--warmup must be 0 or more")

    results = run_benchmark(args.seed, args.frames, args.warmup)
    if args.json:
        print(json.dumps([result.as_dict() for result in results], indent=2))
    else:
        print(
            f"Aetherfall frame times (seed {args.seed}, "
            f"{args.frames} frames/scene, {WINDOW_WIDTH}x{WINDOW_HEIGHT}, "
            "budget 33.3 ms @ 30 FPS)"
        )
        print(f"{'scene':<9} {'mean':>8} {'median':>8} {'p95':>8} {'max':>8} {'mean fps':>9}")
        for result in results:
            print(
                f"{result.scene:<9} {result.mean_ms:>7.2f}m "
                f"{result.median_ms:>7.2f}m {result.p95_ms:>7.2f}m "
                f"{result.max_ms:>7.2f}m {result.mean_fps:>9.1f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
