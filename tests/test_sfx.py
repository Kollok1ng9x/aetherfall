"""Tests that the committed sound effects exist and are valid WAV files."""

import wave
from pathlib import Path

from aetherfall.sound import SOUND_NAMES, SOUND_VOLUMES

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
    "shrine",
    "boss_seal",
    "low_hp",
}


def test_all_sound_effects_present_and_valid():
    for name in EXPECTED:
        path = SFX_DIR / f"{name}.wav"
        assert path.is_file(), f"missing {path}"
        with wave.open(str(path), "rb") as wav:
            assert wav.getnchannels() == 1
            assert wav.getframerate() == 22050
            assert wav.getnframes() > 0


def test_expected_matches_sound_bank_names():
    # The bank, the committed WAVs, and this list stay in sync;
    # tools/generate_sfx.py regenerates exactly these files.
    assert EXPECTED == set(SOUND_NAMES)
    assert set(SOUND_VOLUMES) <= EXPECTED
    assert all(0 < volume <= 1 for volume in SOUND_VOLUMES.values())
