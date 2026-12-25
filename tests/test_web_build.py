"""Web (pygbag) feasibility guards: platform, loop shape, staging."""

from __future__ import annotations

import asyncio
import inspect
import os
import shutil
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import build_web

from aetherfall.core.web_platform import is_web_platform
from aetherfall.main import display_flags, main, run_game


def test_is_web_platform():
    assert is_web_platform("emscripten")
    assert not is_web_platform("linux")
    assert not is_web_platform("win32")
    assert not is_web_platform("darwin")
    # Default reads the real platform (desktop in CI).
    assert is_web_platform() == (sys.platform == "emscripten")


def test_display_flags_drop_fullscreen_on_web_only():
    assert display_flags(False, platform="linux") == pygame.SCALED
    assert (
        display_flags(True, platform="linux")
        == pygame.SCALED | pygame.FULLSCREEN
    )
    assert display_flags(True, platform="emscripten") == pygame.SCALED
    assert display_flags(False, platform="emscripten") == pygame.SCALED


def test_run_game_is_async_and_main_is_sync_entry():
    # pygbag needs a coroutine loop that yields per frame; the
    # desktop console script must stay a plain callable.
    assert inspect.iscoroutinefunction(run_game)
    assert not inspect.iscoroutinefunction(main)


def test_staging_layout_mirrors_repo(tmp_path):
    out = tmp_path / "web"
    staged = build_web.stage_web_app(ROOT, out)
    relative = {p.relative_to(out).as_posix() for p in staged}
    assert "main.py" in relative
    assert "src/aetherfall/main.py" in relative
    assert "src/aetherfall/core/web_platform.py" in relative
    assert "data/enemies.json" in relative
    assert any(name.startswith("assets/sfx/") for name in relative)
    assert not any("__pycache__" in name for name in relative)
    entry = (out / "main.py").read_text(encoding="utf-8")
    assert "asyncio.run(main())" in entry
    assert "run_game" in entry
    # Data resolution from the staged package must land on staged
    # data/ exactly as on desktop (parents[2] of main.py).
    staged_main = out / "src" / "aetherfall" / "main.py"
    assert (staged_main.parents[2] / "data" / "enemies.json").is_file()
    assert (staged_main.parents[2] / "assets" / "sfx").is_dir()


def test_staging_refuses_source_tree(tmp_path):
    with pytest.raises(ValueError):
        build_web.stage_web_app(ROOT, ROOT)
    with pytest.raises(ValueError):
        build_web.stage_web_app(ROOT, ROOT / "data" / "web")


def test_staged_entry_compiles(tmp_path):
    out = tmp_path / "web"
    build_web.stage_web_app(ROOT, out)
    source = (out / "main.py").read_text(encoding="utf-8")
    compile(source, "main.py", "exec")  # syntax only; never executed


def test_sound_bank_accepts_ogg_transcodes(tmp_path):
    # pygbag transcodes .wav to .ogg when packing; the bank must
    # still find cues under their new names.
    from aetherfall.sound import SoundBank

    pygame.init()
    shutil.copy(ROOT / "assets" / "sfx" / "hit.wav", tmp_path / "hit.ogg")
    bank = SoundBank(sfx_dir=tmp_path)
    assert bank.loaded == ["hit"]


def test_asyncio_sleep_zero_yield_exists_in_loop():
    # The one line the browser depends on; guard against removal.
    source = inspect.getsource(run_game)
    assert "await asyncio.sleep(0)" in source
    assert asyncio.iscoroutinefunction(run_game)
