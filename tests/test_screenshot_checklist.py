"""Screenshot checklist tool (tools/screenshot_checklist.py)."""

from __future__ import annotations

import importlib.util
import json
import struct
import sys
import zlib
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "screenshot_checklist",
    Path(__file__).resolve().parents[1] / "tools" / "screenshot_checklist.py",
)
screenshot_checklist = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = screenshot_checklist
_spec.loader.exec_module(screenshot_checklist)

check = screenshot_checklist.check
scan = screenshot_checklist.scan
PROFILES = screenshot_checklist.PROFILES


def write_png(path: Path, width: int, height: int) -> None:
    """Write a minimal valid PNG header (IHDR only is enough here)."""
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr = (
        struct.pack(">I", len(ihdr_data))
        + b"IHDR"
        + ihdr_data
        + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data))
    )
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ihdr)


def fill(directory: Path, count: int, width: int, height: int) -> None:
    for index in range(count):
        write_png(directory / f"shot-{index}.png", width, height)


def test_steam_profile_passes_with_five_1080p_shots(tmp_path):
    fill(tmp_path, 5, 1920, 1080)
    result = check(scan(tmp_path), PROFILES["steam"])
    assert result.passed, result.problems


def test_steam_profile_rejects_native_frame_size(tmp_path):
    # The game's native frame (1056x848) is honest but not Steam-sized.
    fill(tmp_path, 5, 1056, 848)
    result = check(scan(tmp_path), PROFILES["steam"])
    assert not result.passed
    assert any("below 1920x1080" in problem for problem in result.problems)
    assert any("not 16:9" in problem for problem in result.problems)


def test_steam_profile_needs_five_shots(tmp_path):
    fill(tmp_path, 4, 1920, 1080)
    result = check(scan(tmp_path), PROFILES["steam"])
    assert not result.passed
    assert any("at least 5" in problem for problem in result.problems)


def test_itch_profile_accepts_native_frames_and_warns_over_five(tmp_path):
    fill(tmp_path, 6, 1056, 848)
    result = check(scan(tmp_path), PROFILES["itch"])
    assert result.passed, result.problems
    assert any("at most 5" in warning for warning in result.warnings)


def test_press_profile_needs_1280_wide(tmp_path):
    fill(tmp_path, 5, 1056, 848)
    result = check(scan(tmp_path), PROFILES["press"])
    assert not result.passed
    fill(tmp_path, 5, 1600, 900)
    result = check(scan(tmp_path), PROFILES["press"])
    assert result.passed, result.problems


def test_unreadable_image_is_a_problem_not_a_crash(tmp_path):
    fill(tmp_path, 5, 1920, 1080)
    (tmp_path / "broken.png").write_bytes(b"not really a png")
    infos = scan(tmp_path)
    assert any(info.error for info in infos)
    result = check(infos, PROFILES["steam"])
    assert not result.passed
    assert any("broken.png" in problem for problem in result.problems)


def test_gif_and_jpeg_headers(tmp_path):
    gif = tmp_path / "anim.gif"
    gif.write_bytes(b"GIF89a" + struct.pack("<HH", 640, 480) + b"\x00" * 8)
    assert screenshot_checklist.image_size(gif) == (640, 480)

    jpeg = tmp_path / "photo.jpg"
    jpeg.write_bytes(
        b"\xff\xd8"  # SOI
        + b"\xff\xe0\x00\x10" + b"\x00" * 14  # APP0 segment
        + b"\xff\xc0\x00\x11\x08"
        + struct.pack(">HH", 1080, 1920)
        + b"\x00" * 10
    )
    assert screenshot_checklist.image_size(jpeg) == (1920, 1080)


def test_main_exit_codes_and_json(tmp_path, capsys):
    fill(tmp_path, 5, 1920, 1080)
    assert screenshot_checklist.main([str(tmp_path), "--profile", "steam"]) == 0
    out = capsys.readouterr().out
    assert "Profile: steam -- PASS" in out
    assert "01-core-loop" in out

    assert (
        screenshot_checklist.main(
            [str(tmp_path), "--profile", "steam", "--json"]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["results"][0]["passed"] is True
    assert len(payload["images"]) == 5

    empty = tmp_path / "empty"
    empty.mkdir()
    assert screenshot_checklist.main([str(empty)]) == 1
