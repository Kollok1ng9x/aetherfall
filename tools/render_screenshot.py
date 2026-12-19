#!/usr/bin/env python3
"""Render the README screenshot headlessly from the real game.

The frame is an honest in-play moment, not a staged reveal: a fresh
``Game`` is created for the seed and the hero is walked toward the
stairs through the normal ``Game.player_move`` rules (pathfound with
the same ``core.pathfinding.astar`` the enemies use), so field of
view, explored memory, combat, pickups, and the log are exactly what
a player walking that route would see. Nothing is marked explored
artificially and no tiles are revealed beyond normal play. The walk
stops before stepping onto the stairs, if the hero dies, or if no
path exists.

Rendering uses dummy SDL drivers (set before pygame is imported) and
a fixed animation clock (``--now-ms``), so the same seed and step
count always produce the same image on the same machine. Font
rendering may differ slightly across systems, which is fine: rerun
this tool and commit the result whenever the look changes.

Usage (from the repository root)::

    python tools/render_screenshot.py
    python tools/render_screenshot.py --seed 1234 --steps 18 \\
        --output docs/images/aetherfall.png
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Headless: must be set before pygame (imported via aetherfall.main).
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pygame

from aetherfall.core.pathfinding import astar
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)

DEFAULT_SEED = 1234
DEFAULT_STEPS = 18
DEFAULT_NOW_MS = 1200
DEFAULT_OUTPUT = Path("docs/images/aetherfall.png")

# Native window size: the same logical size the game itself uses.
WINDOW_WIDTH = GRID_WIDTH * TILE_SIZE
WINDOW_HEIGHT = GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT


def walk_toward_stairs(game: Game, steps: int) -> int:
    """Walk the hero toward the stairs through the real move rules.

    Returns how many moves were actually made. Stops early before
    stepping onto the stairs (the screenshot shows the floor, not the
    descent), when no path exists, or if the hero falls.
    """
    made = 0
    for _ in range(steps):
        if not game.player.is_alive:
            break
        path = astar(game.grid, game.player.position, game.stairs)
        if len(path) < 2 or path[1] == game.stairs:
            break
        next_x, next_y = path[1]
        hero_x, hero_y = game.player.position
        game.player_move(next_x - hero_x, next_y - hero_y)
        made += 1
    return made


def render(seed: int, steps: int, now_ms: int, output: Path) -> Game:
    """Render one deterministic frame of ``seed`` to ``output`` (PNG)."""
    pygame.init()
    try:
        screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
        font = pygame.font.SysFont(None, 20)
        game = Game(seed=seed)
        walk_toward_stairs(game, steps)
        draw(screen, game, font, renderer="sprites", now_ms=now_ms)
        output.parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(screen, str(output))
        return game
    finally:
        pygame.quit()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Render a deterministic headless screenshot of Aetherfall "
            "by walking the hero toward the stairs through the real "
            "move rules (normal field of view and explored memory)."
        )
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"dungeon seed to render (default: {DEFAULT_SEED})",
    )
    parser.add_argument(
        "--steps",
        type=int,
        default=DEFAULT_STEPS,
        help=(
            "moves to walk toward the stairs before rendering "
            f"(default: {DEFAULT_STEPS})"
        ),
    )
    parser.add_argument(
        "--now-ms",
        type=int,
        default=DEFAULT_NOW_MS,
        help=(
            "fixed animation clock in milliseconds, for a "
            f"deterministic frame (default: {DEFAULT_NOW_MS})"
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"PNG file to write (default: {DEFAULT_OUTPUT})",
    )
    args = parser.parse_args(argv)
    if args.steps < 0:
        parser.error("--steps must be 0 or more")

    game = render(args.seed, args.steps, args.now_ms, args.output)
    print(
        f"Wrote {args.output} ({WINDOW_WIDTH}x{WINDOW_HEIGHT}) — "
        f"seed {args.seed}, level {game.level}, "
        f"hero HP {game.player.hp}/{game.player.max_hp}, "
        f"{len(game.explored)} tiles explored."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
