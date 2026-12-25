#!/usr/bin/env python3
"""Generate Aetherfall key art (icons, logo, capsules) headlessly.

All art is composed in code from the game's own sprite tiles (see
``aetherfall.key_art_render``) — original geometry, no external
assets. Output is deterministic on a given machine (system-font
glyphs may vary slightly across systems, like the README
screenshot); rerun and commit whenever the sprites/title change.

Usage (from the repository root)::

    python tools/generate_key_art.py
    python tools/generate_key_art.py --output-dir docs/images/key-art
    python tools/generate_key_art.py --list
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Headless: must be set before pygame is imported.
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pygame

from aetherfall.core.key_art import asset_specs
from aetherfall.key_art_render import export_all

DEFAULT_OUTPUT_DIR = Path("docs/images/key-art")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Export code-generated Aetherfall key art: game icons "
            "(16-512px), transparent title logo, Steam-style "
            "capsules, and an itch.io cover, all rendered from the "
            "game's own sprites."
        )
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"directory for PNGs (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="list the assets that would be written, then exit",
    )
    args = parser.parse_args(argv)
    if args.list:
        for spec in asset_specs():
            print(f"{spec.filename}  {spec.width}x{spec.height}  {spec.kind}")
        return 0
    pygame.init()
    try:
        # A display surface is required for font/image work headlessly.
        pygame.display.set_mode((1, 1))
        written = export_all(args.output_dir)
    finally:
        pygame.quit()
    for path in written:
        print(f"Wrote {path} ({path.stat().st_size // 1024} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
