#!/usr/bin/env python3
"""Capture a deterministic Aetherfall trailer/GIF from scripted demo runs.

The trailer is a fixed shot list (see ``SHOT_LIST`` / ``--shot-list``)
played through the real game: the title menu, the lore intro, a walk
toward the stairs, a bot-driven fight, a deeper biome floor, and a boss
floor. Movement/combat go through ``Game.player_move`` (pathfound with
the same ``core.pathfinding.astar`` the enemies use), so field of view,
explored memory, telegraphs, and the log are what a player would see.
The biome/boss shots stage the depth (``game.level`` + regenerate) the
way a screenshot setup would; everything on those floors is then real
generation and real rules. Nothing is revealed beyond normal play.

Determinism: fixed seed, fixed animation clock steps, dummy SDL
drivers. The same seed/options produce byte-identical GIF output on the
same machine (font rendering may differ across systems, as with
``tools/render_screenshot.py``).

Outputs (all optional except at least one):
  * GIF — encoded by a small dependency-free GIF89a writer below
    (3-3-2 uniform palette), so no Pillow install is needed.
  * MP4 — via ``ffmpeg`` when it is on PATH (H.264, yuv420p); without
    ffmpeg the tool says so and still writes the GIF/frames.
  * PNG frame sequence — for editing in external tools.

Usage (from the repository root)::

    python tools/capture_trailer.py                 # build/trailer/aetherfall.gif
    python tools/capture_trailer.py --mp4 --frames  # + MP4 + PNG frames
    python tools/capture_trailer.py --shot-list     # print the shot list
    python tools/capture_trailer.py --seed 35 --scale 1.0 --fps 12
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass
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
DEFAULT_FPS = 10
DEFAULT_SCALE = 0.5
DEFAULT_OUTPUT_DIR = Path("build/trailer")
WINDOW_WIDTH = GRID_WIDTH * TILE_SIZE
WINDOW_HEIGHT = GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT
# Animation-clock advance per captured frame (ms). Fixed, so idle bob,
# torch flicker, slides, and particles replay identically every run.
FRAME_MS = 100


@dataclass(frozen=True)
class Shot:
    """One trailer shot: what it shows and how it is staged."""

    name: str
    caption: str
    staging: str


SHOT_LIST: tuple[Shot, ...] = (
    Shot(
        "title",
        "Title menu over the animated dungeon backdrop",
        "Game(choosing_difficulty=True), clock held frames",
    ),
    Shot(
        "intro",
        "Lore intro page",
        "Game(show_intro=True), clock held frames",
    ),
    Shot(
        "explore",
        "First steps: torchlight, FOV, explored memory, minimap",
        "Walk toward the stairs through player_move (astar route)",
    ),
    Shot(
        "combat",
        "Bot-driven fight: telegraphs, hit feedback, floating numbers",
        "Same run; move toward nearest visible enemy and bump-attack",
    ),
    Shot(
        "biome",
        "A deeper biome floor (Mossy Depths dressing/particles)",
        "Staged depth 3 floor, then walk toward the stairs",
    ),
    Shot(
        "boss",
        "Boss floor: sealed stairs, boss bar, telegraphed ranged aim",
        "Staged depth 5 floor, then walk toward the stairs/boss",
    ),
)


def shot_list_text() -> str:
    lines = ["Aetherfall trailer shot list (in order):"]
    for index, shot in enumerate(SHOT_LIST, start=1):
        lines.append(f"{index}. {shot.name} — {shot.caption}")
        lines.append(f"   staging: {shot.staging}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Dependency-free GIF89a writer (uniform 3-3-2 palette + LZW)
# ---------------------------------------------------------------------------

_PALETTE = bytes(
    component
    for index in range(256)
    for component in (
        ((index >> 5) & 0x7) * 255 // 7,
        ((index >> 2) & 0x7) * 255 // 7,
        (index & 0x3) * 255 // 3,
    )
)


def quantize_rgb(rgb: bytes) -> bytes:
    """Map packed RGB bytes to 3-3-2 palette indices.

    Done with big-integer shifts/masks (C-speed) instead of a per-pixel
    Python loop: each channel plane is shifted into its bit field and
    masked back to byte boundaries so bits never bleed between pixels.
    """
    count = len(rgb) // 3
    if count == 0:
        return b""
    red = int.from_bytes(rgb[0::3], "little")
    green = int.from_bytes(rgb[1::3], "little")
    blue = int.from_bytes(rgb[2::3], "little")
    mask_red = int.from_bytes(b"\xe0" * count, "little")
    mask_green = int.from_bytes(b"\x1c" * count, "little")
    mask_blue = int.from_bytes(b"\x03" * count, "little")
    indices = (
        (red & mask_red)
        | ((green >> 3) & mask_green)
        | ((blue >> 6) & mask_blue)
    )
    return indices.to_bytes(count, "little")


def _lzw_encode(indices: bytes, min_code_size: int = 8) -> bytes:
    """GIF LZW-compress palette indices into data sub-blocks."""
    clear = 1 << min_code_size
    end = clear + 1
    code_size = min_code_size + 1
    # Keyed by (prefix_code << 8) | next_index for speed.
    table: dict[int, int] = {}
    next_code = end + 1
    out = bytearray()
    bit_buffer = 0
    bit_count = 0

    def emit(code: int) -> None:
        nonlocal bit_buffer, bit_count
        bit_buffer |= code << bit_count
        bit_count += code_size
        while bit_count >= 8:
            out.append(bit_buffer & 0xFF)
            bit_buffer >>= 8
            bit_count -= 8

    emit(clear)
    prefix = indices[0]
    for index in indices[1:]:
        key = (prefix << 8) | index
        known = table.get(key)
        if known is not None:
            prefix = known
            continue
        emit(prefix)
        if next_code < 4096:
            table[key] = next_code
            next_code += 1
            if next_code - 1 >= (1 << code_size) and code_size < 12:
                code_size += 1
        else:
            emit(clear)
            table = {}
            next_code = end + 1
            code_size = min_code_size + 1
        prefix = index
    emit(prefix)
    emit(end)
    if bit_count:
        out.append(bit_buffer & 0xFF)
    # Split into <=255-byte sub-blocks, terminated by a zero block.
    blocks = bytearray()
    for start in range(0, len(out), 255):
        chunk = out[start : start + 255]
        blocks.append(len(chunk))
        blocks.extend(chunk)
    blocks.append(0)
    return bytes(blocks)


def encode_gif(
    frames: list[bytes], width: int, height: int, fps: int
) -> bytes:
    """Encode quantized frames (palette indices) as an animated GIF.

    Loops forever; per-frame delay is ``100 // fps`` centiseconds
    (minimum 2, the smallest delay browsers honour reliably).
    """
    if not frames:
        raise ValueError("encode_gif needs at least one frame")
    expected = width * height
    for frame in frames:
        if len(frame) != expected:
            raise ValueError(
                f"frame has {len(frame)} pixels, expected {expected}"
            )
    delay = max(2, round(100 / fps))
    out = bytearray()
    out += b"GIF89a"
    out += struct.pack("<HH", width, height)
    out += bytes([0xF7, 0, 0])  # 256-colour global palette
    out += _PALETTE
    # NETSCAPE2.0 looping extension (loop count 0 = forever).
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
    for frame in frames:
        # Graphic control extension: delay, no transparency/disposal.
        out += b"\x21\xf9\x04\x00" + struct.pack("<H", delay) + b"\x00\x00"
        out += b"\x2c" + struct.pack("<HHHH", 0, 0, width, height)
        out += bytes([0, 8])  # no local palette; LZW min code size 8
        out += _lzw_encode(frame)
    out += b"\x3b"
    return bytes(out)


# ---------------------------------------------------------------------------
# Scripted demo runs
# ---------------------------------------------------------------------------


class Capture:
    """Collects scaled frames from real ``draw`` calls at a fixed clock."""

    def __init__(self, screen: pygame.Surface, font, scale: float) -> None:
        self.screen = screen
        self.font = font
        self.width = max(2, round(WINDOW_WIDTH * scale))
        self.height = max(2, round(WINDOW_HEIGHT * scale))
        self.now_ms = 0
        self.frames: list[pygame.Surface] = []

    def frame(self, game: Game, advance_ms: int = FRAME_MS) -> None:
        draw(
            self.screen,
            game,
            self.font,
            renderer="sprites",
            now_ms=self.now_ms,
        )
        self.now_ms += advance_ms
        scaled = pygame.transform.smoothscale(
            self.screen, (self.width, self.height)
        )
        self.frames.append(scaled)

    def hold(self, game: Game, count: int) -> None:
        for _ in range(count):
            self.frame(game)


def _step_toward(game: Game, target: tuple[int, int]) -> bool:
    """One real move along the astar route to ``target`` (False if none)."""
    if not game.player.is_alive:
        return False
    path = astar(game.grid, game.player.position, target)
    if len(path) < 2:
        return False
    next_x, next_y = path[1]
    hero_x, hero_y = game.player.position
    game.player_move(next_x - hero_x, next_y - hero_y)
    return True


def _walk_shot(
    capture: Capture, game: Game, moves: int, *, fight: bool
) -> None:
    """Walk (and optionally fight) for ``moves`` actions, 2 frames each."""
    for _ in range(moves):
        if not game.player.is_alive:
            break
        target = game.stairs
        if fight:
            visible = game.visible_enemies()
            if visible:
                hero_x, hero_y = game.player.position
                nearest = min(
                    visible,
                    key=lambda e: (
                        abs(e.position[0] - hero_x)
                        + abs(e.position[1] - hero_y),
                        e.position,
                    ),
                )
                target = nearest.position
        if target == game.stairs and game.player.position == game.stairs:
            break
        if not _step_toward(game, target):
            break
        # Two frames per action so tile slides/hit feedback read.
        capture.frame(game, advance_ms=FRAME_MS // 2)
        capture.frame(game, advance_ms=FRAME_MS // 2)


def capture_trailer(
    seed: int = DEFAULT_SEED, scale: float = DEFAULT_SCALE
) -> tuple[list[pygame.Surface], dict[str, int]]:
    """Play the shot list; return (frames, frames-per-shot counts)."""
    pygame.init()
    try:
        screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
        font = pygame.font.SysFont(None, 20)
        capture = Capture(screen, font, scale)
        counts: dict[str, int] = {}

        def mark(name: str, before: int) -> None:
            counts[name] = len(capture.frames) - before

        before = len(capture.frames)
        capture.hold(Game(seed=seed, choosing_difficulty=True), 12)
        mark("title", before)

        before = len(capture.frames)
        capture.hold(Game(seed=seed, show_intro=True), 8)
        mark("intro", before)

        game = Game(seed=seed)
        before = len(capture.frames)
        capture.hold(game, 2)
        _walk_shot(capture, game, 12, fight=False)
        mark("explore", before)

        before = len(capture.frames)
        _walk_shot(capture, game, 16, fight=True)
        mark("combat", before)

        for name, level, moves in (("biome", 3, 10), ("boss", 5, 12)):
            staged = Game(seed=seed)
            staged.level = level
            staged._generate_level()
            before = len(capture.frames)
            capture.hold(staged, 2)
            _walk_shot(capture, staged, moves, fight=(name == "boss"))
            mark(name, before)

        return capture.frames, counts
    finally:
        pygame.quit()


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------


def write_frames(frames: list[pygame.Surface], directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for index, frame in enumerate(frames):
        pygame.image.save(frame, str(directory / f"frame-{index:04d}.png"))
    return directory


def write_gif(
    frames: list[pygame.Surface], path: Path, fps: int
) -> int:
    width, height = frames[0].get_size()
    quantized = [
        quantize_rgb(pygame.image.tobytes(frame, "RGB"))
        for frame in frames
    ]
    data = encode_gif(quantized, width, height, fps)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data)


def write_mp4(
    frames_dir: Path, path: Path, fps: int
) -> int | None:
    """Encode the PNG sequence with ffmpeg; None when ffmpeg is absent."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-framerate",
        str(fps),
        "-i",
        str(frames_dir / "frame-%04d.png"),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        # Even dimensions for yuv420p at any --scale.
        "-vf",
        "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-movflags",
        "+faststart",
        str(path),
    ]
    result = subprocess.run(
        command, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg failed ({result.returncode}): "
            f"{result.stderr.strip().splitlines()[-1] if result.stderr else ''}"
        )
    return path.stat().st_size


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Capture a deterministic Aetherfall trailer (GIF, optional "
            "MP4/PNG frames) from scripted demo runs through the real "
            "game rules."
        )
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS)
    parser.add_argument(
        "--scale",
        type=float,
        default=DEFAULT_SCALE,
        help=f"output scale vs native window (default: {DEFAULT_SCALE})",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR
    )
    parser.add_argument(
        "--gif",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="write aetherfall.gif (default: on)",
    )
    parser.add_argument(
        "--mp4",
        action="store_true",
        help="also write aetherfall.mp4 (needs ffmpeg on PATH)",
    )
    parser.add_argument(
        "--frames",
        action="store_true",
        help="also keep the PNG frame sequence",
    )
    parser.add_argument(
        "--shot-list",
        action="store_true",
        help="print the shot list and exit",
    )
    args = parser.parse_args(argv)
    if args.shot_list:
        print(shot_list_text())
        return 0
    if args.fps < 1:
        parser.error("--fps must be 1 or more")
    if not 0 < args.scale <= 2:
        parser.error("--scale must be in (0, 2]")
    if not (args.gif or args.mp4 or args.frames):
        parser.error("nothing to write: enable --gif, --mp4, or --frames")

    frames, counts = capture_trailer(seed=args.seed, scale=args.scale)
    width, height = frames[0].get_size()
    print(
        f"Captured {len(frames)} frames at {width}x{height} "
        f"(seed {args.seed}, {args.fps} fps, "
        f"{len(frames) / args.fps:.1f}s): "
        + ", ".join(f"{name} {count}" for name, count in counts.items())
    )
    if args.gif:
        gif_path = args.output_dir / "aetherfall.gif"
        size = write_gif(frames, gif_path, args.fps)
        print(f"Wrote {gif_path} ({size:,} bytes)")
    frames_dir = args.output_dir / "frames"
    if args.frames or args.mp4:
        write_frames(frames, frames_dir)
        total = sum(p.stat().st_size for p in frames_dir.glob("*.png"))
        print(
            f"Wrote {len(frames)} PNG frames to {frames_dir} "
            f"({total:,} bytes total)"
        )
    if args.mp4:
        mp4_path = args.output_dir / "aetherfall.mp4"
        size = write_mp4(frames_dir, mp4_path, args.fps)
        if size is None:
            print(
                "ffmpeg not found on PATH — MP4 skipped "
                "(GIF/frames still written)."
            )
        else:
            print(f"Wrote {mp4_path} ({size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
