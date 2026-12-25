"""Generate Aetherfall's dynamic music layer loops procedurally.

No external audio assets: each layer loop is synthesized by
``aetherfall.core.music.render_layer`` and written to
assets/music/ (arpeggio voiced per biome, pulse shared). Run
from the repo root:

    python tools/generate_music.py

The generated files are committed to the repo, so players do not
need to run this; it exists so the music is reproducible and
tweakable, exactly like tools/generate_sfx.py for effects.

Only the reactive layers are generated here: the pad/boss beds
are the ambient system's 24-second loops, rendered by
tools/generate_sfx.py (``render_music_track``) into the same
folder, and this tool never overwrites them.
"""

from __future__ import annotations

import struct
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aetherfall.core.music import (
    BIOME_MUSIC,
    LAYERS,
    SAMPLE_RATE,
    layer_filename,
    render_layer,
)

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "assets" / "music"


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


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [
        (biome_key, "arp") for biome_key in BIOME_MUSIC
    ] + [(None, "pulse")]
    for biome_key, layer in jobs:
        assert layer in LAYERS
        path = OUTPUT_DIR / layer_filename(biome_key, layer)
        _write_wav(path, render_layer(biome_key, layer))
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
