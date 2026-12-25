"""Trailer/GIF capture tool (tools/capture_trailer.py).

Locks the contract: the shot list is complete and ordered, the
dependency-free GIF encoder produces valid deterministic bytes, the
scripted demo runs capture every shot through the real game, and the
MP4 path degrades cleanly without ffmpeg.
"""

import hashlib
import importlib.util
import io
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

_spec = importlib.util.spec_from_file_location(
    "capture_trailer",
    Path(__file__).resolve().parents[1] / "tools" / "capture_trailer.py",
)
capture_trailer = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = capture_trailer
_spec.loader.exec_module(capture_trailer)


def test_shot_list_is_complete_and_ordered():
    names = [shot.name for shot in capture_trailer.SHOT_LIST]
    assert names == ["title", "intro", "explore", "combat", "biome", "boss"]
    text = capture_trailer.shot_list_text()
    for shot in capture_trailer.SHOT_LIST:
        assert shot.name in text
        assert shot.caption in text


def test_quantize_rgb_known_values():
    # Pure red/green/blue/white/black in 3-3-2.
    rgb = bytes(
        [
            255, 0, 0,
            0, 255, 0,
            0, 0, 255,
            255, 255, 255,
            0, 0, 0,
        ]
    )
    assert capture_trailer.quantize_rgb(rgb) == bytes(
        [0b11100000, 0b00011100, 0b00000011, 0xFF, 0x00]
    )
    assert capture_trailer.quantize_rgb(b"") == b""


def test_encode_gif_structure_and_determinism():
    frames = [bytes([index] * 16) for index in (0, 85, 170, 255)]
    data = capture_trailer.encode_gif(frames, 4, 4, fps=10)
    assert data == capture_trailer.encode_gif(frames, 4, 4, fps=10)
    assert data.startswith(b"GIF89a")
    assert data.endswith(b"\x3b")
    assert b"NETSCAPE2.0" in data  # loops forever
    # One graphic-control extension per frame, 10cs delay at 10 fps.
    assert data.count(b"\x21\xf9\x04\x00\x0a\x00\x00\x00") == 4
    # pygame can decode it back at the right size.
    pygame.init()
    try:
        surface = pygame.image.load(io.BytesIO(data))
        assert surface.get_size() == (4, 4)
    finally:
        pygame.quit()


def test_encode_gif_rejects_bad_frames():
    with pytest.raises(ValueError):
        capture_trailer.encode_gif([], 4, 4, fps=10)
    with pytest.raises(ValueError):
        capture_trailer.encode_gif([b"\x00" * 3], 4, 4, fps=10)


def test_capture_plays_every_shot_deterministically():
    frames, counts = capture_trailer.capture_trailer(seed=1234, scale=0.25)
    assert set(counts) == {shot.name for shot in capture_trailer.SHOT_LIST}
    assert all(count > 0 for count in counts.values())
    assert sum(counts.values()) == len(frames)
    assert frames[0].get_size() == (264, 212)
    # Frames are real renders, not blank: many distinct colours overall.
    colours = set()
    for frame in frames[::17]:
        colours.update(
            pygame.image.tobytes(frame, "RGB")[index : index + 3]
            for index in range(0, 264 * 212 * 3, 3 * 997)
        )
    assert len(colours) > 20
    again, again_counts = capture_trailer.capture_trailer(
        seed=1234, scale=0.25
    )
    assert again_counts == counts
    digest = hashlib.sha256(
        b"".join(pygame.image.tobytes(frame, "RGB") for frame in frames)
    ).hexdigest()
    again_digest = hashlib.sha256(
        b"".join(pygame.image.tobytes(frame, "RGB") for frame in again)
    ).hexdigest()
    assert digest == again_digest


def test_write_gif_and_frames(tmp_path):
    pygame.init()
    try:
        frames = []
        for colour in ((200, 30, 30), (30, 200, 30)):
            surface = pygame.Surface((16, 12))
            surface.fill(colour)
            frames.append(surface)
        gif_path = tmp_path / "out.gif"
        size = capture_trailer.write_gif(frames, gif_path, fps=10)
        assert size == gif_path.stat().st_size > 0
        assert gif_path.read_bytes().startswith(b"GIF89a")
        frames_dir = capture_trailer.write_frames(frames, tmp_path / "frames")
        assert sorted(p.name for p in frames_dir.glob("*.png")) == [
            "frame-0000.png",
            "frame-0001.png",
        ]
    finally:
        pygame.quit()


def test_write_mp4_without_ffmpeg_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(capture_trailer.shutil, "which", lambda _: None)
    assert (
        capture_trailer.write_mp4(tmp_path, tmp_path / "out.mp4", fps=10)
        is None
    )


def test_cli_shot_list_and_validation(capsys):
    assert capture_trailer.main(["--shot-list"]) == 0
    out = capsys.readouterr().out
    assert "title" in out and "boss" in out
    with pytest.raises(SystemExit):
        capture_trailer.main(["--fps", "0"])
    with pytest.raises(SystemExit):
        capture_trailer.main(["--no-gif"])
