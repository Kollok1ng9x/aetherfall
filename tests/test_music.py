"""Ambient music: seamless loops, playback, toggle, boss variant."""

import hashlib
import importlib.util
import itertools
import json
import math
import os
import struct
import wave
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.palette import (
    load_music_preference,
    load_music_volume_preference,
    load_muted_preference,
    normalize_music_volume,
    save_music_preference,
    save_music_volume_preference,
    save_muted_preference,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, apply_keybinding_overrides
from aetherfall.main import Game, handle_key, parse_cli_args
from aetherfall.sound import MUSIC_NAMES, SoundBank

ROOT = Path(__file__).resolve().parents[1]
MUSIC_DIR = ROOT / "assets" / "music"


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((320, 240))
    yield


def _samples(name):
    with wave.open(str(MUSIC_DIR / f"{name}.wav"), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 22050
        frames = wav.readframes(wav.getnframes())
    return struct.unpack(f"<{len(frames) // 2}h", frames)


def _generator():
    spec = importlib.util.spec_from_file_location(
        "generate_sfx", ROOT / "tools" / "generate_sfx.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# -- the loops themselves ------------------------------------------------------


def test_music_loops_present_full_length_and_not_clipping():
    for name in MUSIC_NAMES:
        path = MUSIC_DIR / f"{name}.wav"
        assert path.is_file(), f"missing {path}"
        samples = _samples(name)
        assert len(samples) == 22050 * 24  # 24-second loop
        peak = max(abs(sample) for sample in samples) / 32767
        assert 0.6 < peak < 0.85  # normalized, with headroom
        rms = math.sqrt(
            sum(sample * sample for sample in samples) / len(samples)
        ) / 32767
        assert rms > 0.08  # a real loop, not near-silence


def test_music_loops_seam_is_no_worse_than_any_other_step():
    for name in MUSIC_NAMES:
        samples = _samples(name)
        steps = [
            abs(b - a) for a, b in itertools.pairwise(samples)
        ]
        seam_step = abs(samples[0] - samples[-1])
        # Seamless by construction: wrapping clicks no more than the
        # steepest ordinary sample-to-sample step inside the loop.
        assert seam_step <= max(steps)


def test_boss_loop_is_denser_than_ambient():
    def rms(name):
        samples = _samples(name)
        return math.sqrt(
            sum(sample * sample for sample in samples) / len(samples)
        )

    assert rms("boss") > rms("ambient") * 1.15


def test_music_generation_is_deterministic():
    generator = _generator()
    for name in MUSIC_NAMES:
        first = generator.render_music_track(name)
        second = generator.render_music_track(name)
        assert first == second
        digest = hashlib.sha256(
            b"".join(
                struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767))
                for s in first
            )
        ).hexdigest()
        committed = _samples(name)
        committed_digest = hashlib.sha256(
            struct.pack(f"<{len(committed)}h", *committed)
        ).hexdigest()
        assert digest == committed_digest  # committed WAV is reproducible


# -- playback ------------------------------------------------------------------


def test_bank_loads_and_plays_music_and_crossfades_to_boss():
    bank = SoundBank()
    try:
        assert bank.loaded_music == ["ambient", "boss"]
        assert not bank.music_playing
        assert bank.set_music_track("ambient") == "ambient"
        assert bank.music_playing
        bank.set_music_track("ambient")  # idempotent per-frame sync
        assert bank.music_playing
        assert bank.set_music_track("boss") == "boss"
        assert bank.music_track == "boss"
        assert bank.music_playing
        assert bank.set_music_track("nonsense") == "ambient"  # safe
    finally:
        bank.stop_music()
    assert not bank.music_playing


def test_mute_pauses_music_and_unmute_resumes():
    bank = SoundBank()
    try:
        bank.set_music_track("boss")
        assert bank.music_playing
        bank.set_muted(True)
        assert not bank.music_playing
        bank.play("hit")  # effects gated too, as before
        bank.set_muted(False)
        assert bank.music_playing
        assert bank.music_track == "boss"  # remembered across mute
    finally:
        bank.stop_music()


def test_music_toggle_and_volume_are_independent_of_effects():
    bank = SoundBank(music_volume=0.35)
    try:
        bank.set_music_track("ambient")
        assert bank.music_playing
        assert bank.set_music_enabled(False) is False
        assert not bank.music_playing
        bank.set_music_track("boss")  # remembered while off
        assert not bank.music_playing
        assert bank.set_music_enabled(True) is True
        assert bank.music_playing
        assert bank.music_track == "boss"
        # Volume: music-only and master both clamp and apply.
        assert bank.set_music_volume(0.5) == 0.5
        assert bank.set_music_volume(7) == 1.0
        assert bank.set_music_volume("loud") == 0.35
        assert bank.set_volume(0.5) == 0.5
        assert bank.set_volume(-2) == 0.0
        assert bank.set_volume(float("nan")) == 1.0
        channel = bank._music_channels[bank._active_music_channel]
        # SDL quantizes channel volume to 1/128 steps.
        assert channel.get_volume() == pytest.approx(0.35, abs=0.01)
    finally:
        bank.stop_music()


def test_bank_without_music_files_stays_silent_not_broken(tmp_path):
    bank = SoundBank(music_dir=tmp_path)
    assert bank.loaded_music == []
    assert bank.set_music_track("boss") == "boss"
    assert not bank.music_playing
    bank.set_muted(True)
    bank.set_muted(False)
    bank.set_music_enabled(False)
    bank.set_music_enabled(True)
    assert not bank.music_playing


# -- preference + toggle --------------------------------------------------------


def test_music_preference_defaults_on_and_round_trips(tmp_path):
    path = tmp_path / "settings.json"
    assert load_music_preference(path) is True  # missing: music on
    assert load_music_volume_preference(path) == 35
    save_muted_preference(True, path)
    assert save_music_preference(False, path) is True
    assert save_music_volume_preference(60, path) is True
    assert load_music_preference(path) is False
    assert load_music_volume_preference(path) == 60
    assert load_muted_preference(path) is True  # neighbours preserved
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["music"] is False
    assert data["music_volume"] == 60
    for text in ("{not json", "[]", '{"music": "off"}', ""):
        path.write_text(text, encoding="utf-8")
        assert load_music_preference(path) is True
        assert load_music_volume_preference(path) == 35
    assert normalize_music_volume(250) == 100
    assert normalize_music_volume(-5) == 0
    assert normalize_music_volume(True) == 35
    assert normalize_music_volume("60") == 35


class FakeMusicBank:
    def __init__(self):
        self.track = None
        self.enabled = None
        self.muted = False

    def play(self, name):
        pass

    def set_muted(self, muted):
        self.muted = muted
        return muted

    def set_music_enabled(self, enabled):
        self.enabled = enabled
        return enabled

    def set_music_track(self, track):
        self.track = track
        return track


def test_toggle_music_is_free_persists_and_drives_bank(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=42, palette_path=path)
    bank = FakeMusicBank()
    game.sounds = bank
    turns = game.turn_count
    assert game.toggle_music() is False
    assert bank.enabled is False
    assert "Music: off" in game.log[-1]
    assert load_music_preference(path) is False
    assert game.turn_count == turns
    assert any(
        "Music: off (F8 toggles" in line
        for line in game.difficulty_menu_lines()
    )
    assert game.toggle_music() is True
    assert bank.enabled is True
    assert bank.track == "ambient"  # sync on toggle
    assert "music" not in game.to_save_data()  # preference, not run state


def test_music_key_menu_fixed_and_remappable():
    assert DEFAULT_KEYBINDINGS["music"] == (pygame.K_F8,)
    menu = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_F8, menu)
    assert not menu.music_enabled and menu.choosing_difficulty
    handle_key(pygame.K_2, menu)  # run start still works
    assert not menu.choosing_difficulty and not menu.music_enabled
    turns = menu.turn_count
    handle_key(pygame.K_F8, menu)
    assert menu.music_enabled and menu.turn_count == turns

    bindings, errors = apply_keybinding_overrides({"music": "n"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_F8, game)  # old key no longer toggles in game
    assert game.music_enabled
    handle_key(pygame.K_n, game)
    assert not game.music_enabled
    assert any("music N" in line for line in game.help_lines())


def test_boss_track_latches_on_sight_and_releases_on_kill():
    game = Game(seed=42)
    bank = FakeMusicBank()
    game.sounds = bank
    assert game.sync_music() == "ambient"
    # A boss on the floor but unseen must not leak through the music.
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None
    game.visible = set()
    assert game.sync_music() == "ambient"
    # Seen once: tense track, latched even if it leaves sight.
    game.visible = {boss.position}
    assert game.sync_music() == "boss"
    game.visible = set()
    assert game.sync_music() == "boss"
    assert bank.track == "boss"
    # It falls: ambient returns. Descending also clears the latch.
    boss.hp = 0
    assert game.sync_music() == "ambient"
    game.level = 10
    game._generate_level()
    assert game.sync_music() == "ambient"


def test_music_cli_flags():
    assert parse_cli_args([]).music is None
    assert parse_cli_args([]).music_volume is None
    assert parse_cli_args(["--music"]).music is True
    assert parse_cli_args(["--no-music"]).music is False
    assert parse_cli_args(["--music-volume", "60"]).music_volume == 60
