#!/usr/bin/env python3
"""Check store/press screenshots against size/count profiles.

Pure standard library: PNG, JPEG, and GIF dimensions are read from
file headers, so no image library is needed. This tool only *checks*
files you already captured; it never captures, edits, upscales, or
uploads anything. Screenshots must be honest frames of the real game
(see docs/distribution/SCREENSHOTS.md) -- passing this checklist
means the files fit a store's slots, not that the shots are good.

Profiles (re-check the store docs before a real submission; sizes
change):

- ``steam``: at least 5 screenshots, each at least 1920x1080 and
  16:9 (Steamworks store graphical assets).
- ``itch``: 3-5 screenshots recommended, any size, each at most
  3 MB (itch.io creator guidance).
- ``press``: at least 5 screenshots, each at least 1280 px wide
  (this project's own press-kit bar, not a store rule).

Usage (from the repository root)::

    python tools/screenshot_checklist.py docs/images
    python tools/screenshot_checklist.py shots/ --profile steam
    python tools/screenshot_checklist.py shots/ --profile itch --json

Exit code is 0 when every checked profile passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif"}
ITCH_MAX_BYTES = 3 * 1024 * 1024

# The shot list every profile should cover, in display order. The
# first screenshot is the one most people see, so it leads with the
# core loop rather than a menu.
SHOT_LIST: tuple[tuple[str, str], ...] = (
    ("01-core-loop", "Torch-lit room, hero + 2-3 enemies, telegraph or loot visible"),
    ("02-biome", "A later biome (Ember Halls / Frost Vault / Aether Deep)"),
    ("03-boss", "Boss floor: intro banner or named health bar in the fight"),
    ("04-systems", "Inventory / inspect / records overlay over real gameplay"),
    ("05-menu", "Title menu with class + difficulty choice"),
    ("06-accessibility", "Colorblind or large-text mode in play (press kit extra)"),
)


@dataclass(frozen=True)
class Profile:
    name: str
    min_count: int
    max_count: int | None  # None = no upper bound
    min_width: int
    min_height: int
    aspect: tuple[int, int] | None  # required (w, h) ratio, if any
    max_bytes: int | None


PROFILES: dict[str, Profile] = {
    "steam": Profile("steam", 5, None, 1920, 1080, (16, 9), None),
    "itch": Profile("itch", 3, 5, 0, 0, None, ITCH_MAX_BYTES),
    "press": Profile("press", 5, None, 1280, 0, None, None),
}


@dataclass
class ImageInfo:
    path: str
    width: int | None
    height: int | None
    size_bytes: int
    error: str | None = None


@dataclass
class ProfileResult:
    profile: str
    passed: bool
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _gif_size(data: bytes) -> tuple[int, int]:
    if len(data) < 10 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError("not a GIF file")
    width, height = struct.unpack("<HH", data[6:10])
    return width, height


def _jpeg_size(data: bytes) -> tuple[int, int]:
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG file")
    pos = 2
    # Start-of-frame markers that carry dimensions (excludes DHT/JPG/DAC).
    sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
           0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker in sof:
            if pos + 9 > len(data):
                break
            height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
            return width, height
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        if length < 2:
            break
        pos += 2 + length
    raise ValueError("no JPEG start-of-frame marker found")


def image_size(path: Path) -> tuple[int, int]:
    """Return (width, height) read from the file header."""
    data = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix == ".png":
        return _png_size(data)
    if suffix == ".gif":
        return _gif_size(data)
    if suffix in (".jpg", ".jpeg"):
        return _jpeg_size(data)
    raise ValueError(f"unsupported image type: {suffix or '(none)'}")


def scan(directory: Path) -> list[ImageInfo]:
    """Inspect every image file directly inside ``directory``."""
    infos: list[ImageInfo] = []
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        try:
            width, height = image_size(path)
            infos.append(ImageInfo(path.name, width, height, path.stat().st_size))
        except (OSError, ValueError) as exc:
            infos.append(
                ImageInfo(path.name, None, None, path.stat().st_size, str(exc))
            )
    return infos


def check(infos: list[ImageInfo], profile: Profile) -> ProfileResult:
    """Validate scanned images against one profile."""
    problems: list[str] = []
    warnings: list[str] = []
    usable = [info for info in infos if info.error is None]
    for info in infos:
        if info.error is not None:
            problems.append(f"{info.path}: unreadable ({info.error})")
    if len(usable) < profile.min_count:
        problems.append(
            f"need at least {profile.min_count} screenshots, "
            f"found {len(usable)}"
        )
    if profile.max_count is not None and len(usable) > profile.max_count:
        warnings.append(
            f"{len(usable)} screenshots; {profile.name} recommends "
            f"at most {profile.max_count} -- pick the strongest"
        )
    for info in usable:
        assert info.width is not None and info.height is not None
        if info.width < profile.min_width or info.height < profile.min_height:
            problems.append(
                f"{info.path}: {info.width}x{info.height} is below "
                f"{profile.min_width}x{profile.min_height}"
            )
        if profile.aspect is not None:
            want_w, want_h = profile.aspect
            # Exact ratio, allowing 1px of rounding either way.
            if abs(info.width * want_h - info.height * want_w) > want_w:
                problems.append(
                    f"{info.path}: {info.width}x{info.height} is not "
                    f"{want_w}:{want_h}"
                )
        if profile.max_bytes is not None and info.size_bytes > profile.max_bytes:
            problems.append(
                f"{info.path}: {info.size_bytes} bytes exceeds "
                f"{profile.max_bytes} byte limit"
            )
    return ProfileResult(profile.name, not problems, problems, warnings)


def render_text(infos: list[ImageInfo], results: list[ProfileResult]) -> str:
    lines = ["Screenshot checklist", "====================", ""]
    if infos:
        lines.append("Files found:")
        for info in infos:
            if info.error is not None:
                lines.append(f"  {info.path}: ERROR {info.error}")
            else:
                lines.append(
                    f"  {info.path}: {info.width}x{info.height}, "
                    f"{info.size_bytes} bytes"
                )
    else:
        lines.append("Files found: none")
    lines += ["", "Shot list to cover (name files with these prefixes):"]
    for slug, description in SHOT_LIST:
        covered = any(info.path.startswith(slug) for info in infos)
        mark = "x" if covered else " "
        lines.append(f"  [{mark}] {slug} -- {description}")
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        lines += ["", f"Profile: {result.profile} -- {status}"]
        for problem in result.problems:
            lines.append(f"  FAIL: {problem}")
        for warning in result.warnings:
            lines.append(f"  warn: {warning}")
        if result.passed and not result.warnings:
            lines.append("  all checks passed")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Check store/press screenshots against size and count "
            "profiles (steam / itch / press). Checks files only; "
            "never captures, edits, or uploads anything."
        )
    )
    parser.add_argument("directory", type=Path, help="folder of screenshots")
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILES),
        action="append",
        dest="profiles",
        help="profile to check (repeatable; default: all)",
    )
    parser.add_argument(
        "--json", action="store_true", help="emit machine-readable JSON"
    )
    args = parser.parse_args(argv)
    if not args.directory.is_dir():
        parser.error(f"not a directory: {args.directory}")

    infos = scan(args.directory)
    names = args.profiles or sorted(PROFILES)
    results = [check(infos, PROFILES[name]) for name in names]

    if args.json:
        payload = {
            "directory": str(args.directory),
            "images": [asdict(info) for info in infos],
            "shot_list": [
                {"slug": slug, "description": description}
                for slug, description in SHOT_LIST
            ],
            "results": [asdict(result) for result in results],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(render_text(infos, results))
    return 0 if all(result.passed for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
