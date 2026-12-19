"""Tests that the committed sound effects exist and are valid WAV files."""

import wave
from pathlib import Path

SFX_DIR = Path(__file__).resolve().parents[1] / "assets" / "sfx"
EXPECTED = {
    "hit",
    "player_hurt",
    "enemy_death",
    "pickup",
    "potion",
    "descend",
    "shoot",
    "aim",
    "target",
    "regen",
    "boss",
    "stun",
    "equip",
}


def test_all_sound_effects_present_and_valid():
    for name in EXPECTED:
        path = SFX_DIR / f"{name}.wav"
        assert path.is_file(), f"missing {path}"
        with wave.open(str(path), "rb") as wav:
            assert wav.getnchannels() == 1
            assert wav.getframerate() == 22050
            assert wav.getnframes() > 0
