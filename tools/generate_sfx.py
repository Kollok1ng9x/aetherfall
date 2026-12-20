"""Generate Aetherfall's sound effects procedurally.

No external audio assets: each effect is a small synthesized WAV written
to assets/sfx/. Run from the repo root:

    python tools/generate_sfx.py

The generated files are committed to the repo, so players do not need to
run this; it exists so the sounds are reproducible and tweakable.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 22050
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "assets" / "sfx"


def _tone(
    frequency_start: float,
    frequency_end: float,
    duration: float,
    volume: float = 0.5,
    noise: float = 0.0,
    seed: int = 0,
) -> list[float]:
    """A sine sweep with an exponential decay envelope, optional noise mix."""
    rng = random.Random(seed)
    samples = []
    total = int(SAMPLE_RATE * duration)
    phase = 0.0
    for index in range(total):
        fraction = index / total
        frequency = frequency_start + (frequency_end - frequency_start) * fraction
        phase += 2 * math.pi * frequency / SAMPLE_RATE
        envelope = math.exp(-4 * fraction)
        value = math.sin(phase) * (1 - noise) + rng.uniform(-1, 1) * noise
        samples.append(value * envelope * volume)
    return samples


def _write_wav(path: Path, samples: list[float]) -> None:
    frames = b"".join(
        struct.pack("<h", int(max(-1.0, min(1.0, sample)) * 32767))
        for sample in samples
    )
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(frames)


SOUNDS = {
    # Short downward thump with a little noise: a landed blow.
    "hit": lambda: _tone(220, 90, 0.12, volume=0.6, noise=0.35, seed=1),
    # Lower, longer version for damage taken by the hero.
    "player_hurt": lambda: _tone(160, 60, 0.2, volume=0.6, noise=0.25, seed=2),
    # Descending sweep as an enemy collapses.
    "enemy_death": lambda: _tone(400, 50, 0.35, volume=0.55, noise=0.15, seed=3),
    # Bright two-note chirp for picking something up.
    "pickup": lambda: _tone(660, 660, 0.07, volume=0.4) + _tone(990, 990, 0.1, volume=0.4),
    # Soft glug: low sine wobble for drinking a potion.
    "potion": lambda: _tone(300, 520, 0.18, volume=0.45),
    # Quick rising twang for a bow shot.
    "shoot": lambda: _tone(180, 720, 0.14, volume=0.45, noise=0.2, seed=4),
    # Short warning tick when an archer takes aim (the telegraph).
    "aim": lambda: _tone(880, 880, 0.06, volume=0.35) + _tone(880, 880, 0.06, volume=0.35),
    # Soft lock-on blip for manual bow targeting.
    "target": lambda: _tone(1046, 1046, 0.06, volume=0.32)
    + _tone(1568, 1568, 0.08, volume=0.32),
    # Gentle rising shimmer for regeneration.
    "regen": lambda: _tone(523, 784, 0.22, volume=0.38)
    + _tone(784, 1046, 0.18, volume=0.34),
    # Low warning pulse for the boss ward.
    "boss": lambda: _tone(98, 73, 0.28, volume=0.58, noise=0.08, seed=5)
    + _tone(98, 73, 0.28, volume=0.58, noise=0.08, seed=6),
    # Electric crackle-pop for a stun bomb / stun landing.
    "stun": lambda: _tone(1400, 300, 0.16, volume=0.42, noise=0.55, seed=7)
    + _tone(900, 180, 0.14, volume=0.36, noise=0.45, seed=8),
    # Metallic clink-clunk for equipping armor.
    "equip": lambda: _tone(1180, 1180, 0.06, volume=0.34, noise=0.3, seed=9)
    + _tone(740, 520, 0.12, volume=0.4, noise=0.2, seed=10),
    # Warm bell arpeggio for a shrine spending its blessing.
    "shrine": lambda: _tone(523, 523, 0.14, volume=0.36)
    + _tone(659, 659, 0.14, volume=0.36)
    + _tone(784, 784, 0.26, volume=0.38),
    # Heavy metallic clang for the boss ward sealing the stairs.
    "boss_seal": lambda: _tone(196, 98, 0.3, volume=0.55, noise=0.3, seed=11)
    + _tone(147, 73, 0.34, volume=0.5, noise=0.18, seed=12),
    # Subtle double heartbeat pulse for low HP (kept quiet on
    # purpose; SOUND_VOLUMES scales it down further).
    "low_hp": lambda: _tone(110, 82, 0.16, volume=0.34)
    + _tone(98, 73, 0.2, volume=0.3),
    # Deep descending tones for going down the stairs.
    "descend": lambda: _tone(330, 330, 0.12, volume=0.45)
    + _tone(247, 247, 0.12, volume=0.45)
    + _tone(165, 165, 0.22, volume=0.5),
}


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, generate in SOUNDS.items():
        path = OUTPUT_DIR / f"{name}.wav"
        _write_wav(path, generate())
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
