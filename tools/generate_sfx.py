"""Generate Aetherfall's sound effects and ambient music procedurally.

No external audio assets: each effect is a small synthesized WAV written
to assets/sfx/, and the two seamless music loops (ambient + boss) are
synthesized into assets/music/. Run from the repo root:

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
MUSIC_DIR = Path(__file__).resolve().parents[1] / "assets" / "music"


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


def _voice(
    frequency_start: float,
    frequency_end: float,
    duration: float,
    volume: float = 0.4,
    noise: float = 0.0,
    seed: int = 0,
    harmonic: float = 0.0,
    wobble_rate: float = 0.0,
    wobble_depth: float = 0.0,
) -> list[float]:
    """A creature-voice sweep: sine + optional harmonic, vibrato AM.

    ``harmonic`` adds a second partial at twice the frequency (a
    nasal/chanting timbre); ``wobble_rate``/``wobble_depth`` pulse
    the amplitude (bat chirps, slime blubs, wraith moans). Peak
    amplitude stays at or below ``volume``.
    """
    rng = random.Random(seed)
    samples = []
    total = int(SAMPLE_RATE * duration)
    phase = 0.0
    for index in range(total):
        fraction = index / total
        frequency = frequency_start + (frequency_end - frequency_start) * fraction
        phase += 2 * math.pi * frequency / SAMPLE_RATE
        envelope = math.exp(-3 * fraction)
        wobble = 1.0 - wobble_depth * (
            0.5 + 0.5 * math.sin(2 * math.pi * wobble_rate * index / SAMPLE_RATE)
        )
        tone = (math.sin(phase) + harmonic * math.sin(2 * phase)) / (
            1 + harmonic
        )
        value = tone * (1 - noise) + rng.uniform(-1, 1) * noise
        samples.append(value * envelope * wobble * volume)
    return samples


def _filtered_noise(
    duration: float,
    volume: float = 0.35,
    seed: int = 0,
    alpha: float = 0.5,
) -> list[float]:
    """One-pole low-passed noise burst (footsteps, hisses, rattles).

    ``alpha`` near 0 is a muffled hush (moss), near 1 a crisp
    crackle (frost, ember grit). Normalized so the peak is at most
    ``volume`` however the random walk lands.
    """
    rng = random.Random(seed)
    total = int(SAMPLE_RATE * duration)
    samples = []
    state = 0.0
    for index in range(total):
        state += alpha * (rng.uniform(-1, 1) - state)
        envelope = math.exp(-6 * index / total)
        samples.append(state * envelope)
    peak = max((abs(sample) for sample in samples), default=0.0)
    if peak > 0:
        samples = [sample / peak * volume for sample in samples]
    return samples


def _layer(*tracks: list[float], peak: float = 0.6) -> list[float]:
    """Mix tracks sample-wise, scaling down so the peak is capped."""
    total = max((len(track) for track in tracks), default=0)
    mixed = [0.0] * total
    for track in tracks:
        for index, sample in enumerate(track):
            mixed[index] += sample
    loudest = max((abs(sample) for sample in mixed), default=0.0)
    if loudest > peak:
        mixed = [sample / loudest * peak for sample in mixed]
    return mixed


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
    # -- enemy voices: one distinct timbre per type in enemies.json,
    # played when a visible enemy attacks or takes aim. All short
    # and quiet (SOUND_VOLUMES scales them further); a pack acting
    # in one phase is rate-limited in the bank, not stacked.
    # Cave bat: fast high chirp, fluttering amplitude.
    "voice_cave_bat": lambda: _voice(
        2600, 1700, 0.14, volume=0.32, seed=21,
        wobble_rate=45, wobble_depth=0.6,
    ),
    # Goblin: nasal double grunt.
    "voice_goblin_skirmisher": lambda: _voice(
        540, 390, 0.1, volume=0.42, noise=0.15, seed=22, harmonic=0.7
    )
    + _voice(480, 340, 0.12, volume=0.42, noise=0.15, seed=23, harmonic=0.7),
    # Slime: slow wet blub, deep amplitude wobble.
    "voice_slime": lambda: _voice(
        190, 95, 0.3, volume=0.45, noise=0.08, seed=24,
        wobble_rate=9, wobble_depth=0.55,
    ),
    # Skeleton archer: dry bone rattle over a hollow tick.
    "voice_skeleton_archer": lambda: _layer(
        _filtered_noise(0.18, volume=0.34, seed=25, alpha=0.85),
        _voice(920, 700, 0.12, volume=0.25, seed=26, harmonic=0.3),
    ),
    # Cultist: rising chant with a strong harmonic.
    "voice_cultist": lambda: _voice(
        220, 335, 0.34, volume=0.42, seed=27, harmonic=0.9,
        wobble_rate=6, wobble_depth=0.3,
    ),
    # Ember imp: crackling giggle-sweep upward.
    "voice_ember_imp": lambda: _layer(
        _voice(720, 1180, 0.18, volume=0.34, seed=28, harmonic=0.4,
               wobble_rate=30, wobble_depth=0.5),
        _filtered_noise(0.18, volume=0.2, seed=29, alpha=0.7),
    ),
    # Frost wraith: airy descending moan.
    "voice_frost_wraith": lambda: _voice(
        1250, 780, 0.42, volume=0.34, noise=0.22, seed=30,
        wobble_rate=5, wobble_depth=0.45,
    ),
    # Obsidian golem: deep grinding thud.
    "voice_obsidian_golem": lambda: _layer(
        _voice(95, 55, 0.4, volume=0.55, noise=0.3, seed=31, harmonic=0.5),
        _filtered_noise(0.3, volume=0.3, seed=32, alpha=0.25),
    ),
    # Venom viper: bright hiss.
    "voice_venom_viper": lambda: _filtered_noise(
        0.28, volume=0.34, seed=33, alpha=0.95
    ),
    # Aether Warden (boss attack voice): resonant rising hum.
    "voice_aether_warden": lambda: _voice(
        165, 250, 0.4, volume=0.48, seed=34, harmonic=0.8,
        wobble_rate=7, wobble_depth=0.25,
    ),
    # Pyre Tyrant (boss attack voice): low growl.
    "voice_pyre_tyrant": lambda: _voice(
        120, 78, 0.4, volume=0.5, noise=0.35, seed=35, harmonic=0.6,
        wobble_rate=18, wobble_depth=0.4,
    ),
    # Thornback beetle: dry chitin clicks over a low tick.
    "voice_thornback_beetle": lambda: _layer(
        _filtered_noise(0.16, volume=0.3, seed=41, alpha=0.6),
        _voice(300, 210, 0.14, volume=0.3, seed=42, harmonic=0.4),
    ),
    # Murk splitter: two wet blubs, higher and shorter than slime.
    "voice_murk_splitter": lambda: _voice(
        260, 150, 0.16, volume=0.42, noise=0.1, seed=43,
        wobble_rate=14, wobble_depth=0.5,
    )
    + _voice(230, 130, 0.14, volume=0.38, noise=0.1, seed=44,
             wobble_rate=14, wobble_depth=0.5),
    # Bulwark knight: muffled helm clang-bark.
    "voice_bulwark_knight": lambda: _layer(
        _voice(380, 260, 0.2, volume=0.44, noise=0.2, seed=45,
               harmonic=0.85),
        _filtered_noise(0.12, volume=0.22, seed=46, alpha=0.4),
    ),
    # Rift caller: warbling summon chant, rising and unstable.
    "voice_rift_caller": lambda: _voice(
        480, 760, 0.36, volume=0.4, seed=47, harmonic=0.55,
        wobble_rate=26, wobble_depth=0.65,
    ),
    # Rime Revenant (boss attack voice): deep airy moan.
    "voice_frost_revenant": lambda: _voice(
        340, 170, 0.45, volume=0.44, noise=0.28, seed=48,
        wobble_rate=4, wobble_depth=0.5,
    ),
    # Gloom Herald (boss attack voice): a muffled bell toll under
    # a low funereal hum — struck metal, not a throat.
    "voice_gloom_herald": lambda: _layer(
        _voice(196, 147, 0.42, volume=0.4, seed=57, harmonic=0.9,
               wobble_rate=2, wobble_depth=0.15),
        _voice(392, 294, 0.3, volume=0.22, seed=58, harmonic=0.4),
    ),
    # Null Sovereign (final boss attack voice): a hollow tone
    # collapsing into the void — low, thin, slowly detuning.
    "voice_null_sovereign": lambda: _voice(
        220, 55, 0.42, volume=0.46, seed=52, harmonic=0.3,
        wobble_rate=3, wobble_depth=0.6,
    ),
    # -- boss arrival roars: longer, layered, peak-capped by _layer.
    "roar_aether_warden": lambda: _layer(
        _voice(140, 300, 0.9, volume=0.5, seed=36, harmonic=0.9,
               wobble_rate=8, wobble_depth=0.3),
        _voice(70, 150, 0.9, volume=0.45, seed=37, harmonic=0.5),
        peak=0.62,
    ),
    "roar_pyre_tyrant": lambda: _layer(
        _voice(150, 65, 0.9, volume=0.52, noise=0.4, seed=38,
               harmonic=0.7, wobble_rate=22, wobble_depth=0.45),
        _filtered_noise(0.7, volume=0.3, seed=39, alpha=0.35),
        peak=0.62,
    ),
    # Rime Revenant roar: a long frozen wail over wind noise.
    "roar_frost_revenant": lambda: _layer(
        _voice(420, 140, 0.95, volume=0.5, noise=0.25, seed=49,
               harmonic=0.5, wobble_rate=5, wobble_depth=0.55),
        _filtered_noise(0.8, volume=0.28, seed=50, alpha=0.9),
        peak=0.62,
    ),
    # Null Sovereign roar: a sub-bass seal-break groan under
    # dead air — the quietest, lowest roar in the bank.
    "roar_null_sovereign": lambda: _layer(
        _voice(90, 40, 0.95, volume=0.5, seed=53, harmonic=0.4,
               wobble_rate=3, wobble_depth=0.5),
        _filtered_noise(0.85, volume=0.26, seed=54, alpha=0.2),
        peak=0.62,
    ),
    # Gloom Herald roar: three slow bell tolls sinking in pitch
    # over a bed of dead air — an arrival you count, not hear.
    "roar_gloom_herald": lambda: _layer(
        _voice(196, 98, 0.95, volume=0.48, seed=59, harmonic=0.9,
               wobble_rate=2, wobble_depth=0.12),
        _voice(294, 147, 0.8, volume=0.3, seed=60, harmonic=0.5),
        _filtered_noise(0.8, volume=0.18, seed=61, alpha=0.3),
        peak=0.62,
    ),
    # -- footsteps by biome: very short, quiet, distinct texture.
    # Stone crypt: hard tap with a low thud.
    "step_stone_crypt": lambda: _layer(
        _filtered_noise(0.09, volume=0.3, seed=41, alpha=0.55),
        _tone(140, 90, 0.08, volume=0.28, seed=42),
    ),
    # Mossy depths: muffled hush.
    "step_mossy_depths": lambda: _filtered_noise(
        0.14, volume=0.3, seed=43, alpha=0.12
    ),
    # Ember halls: gritty crunch.
    "step_ember_halls": lambda: _filtered_noise(
        0.12, volume=0.32, seed=44, alpha=0.75
    ),
    # Frost vault: crisp ice crackle, brighter than ember.
    "step_frost_vault": lambda: _layer(
        _filtered_noise(0.1, volume=0.3, seed=45, alpha=0.95),
        _tone(2100, 1600, 0.05, volume=0.14, seed=46),
    ),
    # Aether deep: soft step with a faint chime tail.
    "step_aether_deep": lambda: _layer(
        _filtered_noise(0.1, volume=0.24, seed=47, alpha=0.3),
        _tone(1320, 1760, 0.16, volume=0.16),
    ),
    # -- UI feedback: click / confirm / cancel.
    "ui_click": lambda: _tone(1250, 1250, 0.045, volume=0.3, noise=0.2, seed=51),
    "ui_confirm": lambda: _tone(784, 784, 0.07, volume=0.34)
    + _tone(1175, 1175, 0.12, volume=0.36),
    "ui_cancel": lambda: _tone(880, 880, 0.07, volume=0.32)
    + _tone(587, 587, 0.12, volume=0.32),
}


# -- ambient music -----------------------------------------------------------
# Two 24-second seamless loops: a sparse dark-dungeon drone/arpeggio for
# ordinary floors and a denser, tenser variant for boss fights. The loop
# is seamless by construction, not by crossfade luck:
#
# * every oscillator frequency is quantized to a whole number of cycles
#   per loop (multiples of 1/24 Hz), so its phase wraps exactly;
# * chord swells are raised-cosine windows over each 6-second chord
#   block, zero at block boundaries, wrapping around the loop point;
# * arpeggio bells and low pulses are added modulo the loop length, so
#   a note ringing past the end continues at the start sample-exactly.
#
# Rendering is pure math with fixed note tables: no randomness at all,
# so re-running this script reproduces both WAVs byte-identically.

MUSIC_DURATION = 24.0  # seconds per loop, both tracks
_CHORD_SECONDS = 6.0  # four chords per loop
# (root, chord tones) as MIDI notes. Ambient: Dm - Bb - F - A, a slow
# descent that resolves back to Dm. Boss: Dm - Eb - A - Dm, leaning on
# the Eb/A tritone colour for tension.
_AMBIENT_CHORDS = (
    (38, (50, 53, 57, 62)),  # Dm: D F A D
    (34, (46, 50, 53, 58)),  # Bb: Bb D F Bb
    (41, (53, 57, 60, 65)),  # F:  F A C F
    (33, (45, 49, 52, 57)),  # A:  A C# E A
)
_BOSS_CHORDS = (
    (38, (50, 53, 57, 62)),  # Dm
    (39, (51, 55, 58, 63)),  # Eb: Eb G Bb Eb
    (33, (45, 49, 52, 57)),  # A
    (38, (50, 53, 57, 62)),  # Dm
)
# Arpeggio patterns index into the chord tones; None is a rest. The
# ambient pattern breathes (a bell every 0.75 s with rests); the boss
# pattern drives twice as fast with no rests and an octave-up accent.
_AMBIENT_PATTERN = (0, None, 2, 1, 3, None, 2, 1)
_BOSS_PATTERN = (0, 2, 1, 2, 3, 2, 1, 2)


def _midi_frequency(midi: int) -> float:
    """Equal-tempered frequency, quantized to whole cycles per loop."""
    frequency = 440.0 * 2 ** ((midi - 69) / 12)
    return round(frequency * MUSIC_DURATION) / MUSIC_DURATION


def _add_bell(
    samples: list[float],
    start: float,
    midi: int,
    volume: float,
    decay: float,
) -> None:
    """Add one decaying bell note, wrapping past the loop point."""
    total = len(samples)
    length = int(SAMPLE_RATE * decay * 4)
    fundamental = _midi_frequency(midi)
    # Inharmonic partials give the bell its hollow, struck-metal tone;
    # quantized like the fundamental so the wrap stays seamless.
    partials = (
        (fundamental, 1.0),
        (round(fundamental * 2.76 * MUSIC_DURATION) / MUSIC_DURATION, 0.35),
        (round(fundamental * 5.4 * MUSIC_DURATION) / MUSIC_DURATION, 0.12),
    )
    offset = int(start * SAMPLE_RATE)
    for index in range(length):
        t = index / SAMPLE_RATE
        envelope = (1 - math.exp(-t / 0.008)) * math.exp(-t / decay)
        value = sum(
            gain * math.sin(2 * math.pi * freq * t) for freq, gain in partials
        )
        samples[(offset + index) % total] += value * envelope * volume


def _add_pulse(
    samples: list[float], start: float, midi: int, volume: float
) -> None:
    """Add one low heartbeat-like sine pulse, wrapping at the loop."""
    total = len(samples)
    length = int(SAMPLE_RATE * 1.2)
    frequency = _midi_frequency(midi)
    offset = int(start * SAMPLE_RATE)
    for index in range(length):
        t = index / SAMPLE_RATE
        envelope = (1 - math.exp(-t / 0.02)) * math.exp(-t / 0.3)
        value = math.sin(2 * math.pi * frequency * t)
        value += 0.4 * math.sin(4 * math.pi * frequency * t)
        samples[(offset + index) % total] += value * envelope * volume


def _render_music(*, boss: bool) -> list[float]:
    """Synthesize one seamless loop; ``boss`` picks the tense variant."""
    total = int(SAMPLE_RATE * MUSIC_DURATION)
    samples = [0.0] * total
    chords = _BOSS_CHORDS if boss else _AMBIENT_CHORDS
    pattern = _BOSS_PATTERN if boss else _AMBIENT_PATTERN
    step = 0.375 if boss else 0.75  # seconds between arpeggio slots

    # Drone: root + fifth + octave per chord, swelling in and out over
    # each 6-second block, with a slow tremolo (whole cycles per loop).
    for block, (root, _tones) in enumerate(chords):
        voices = (
            (root, 0.30),
            (root + 7, 0.16),
            (root + 12, 0.12),
            (root + 19, 0.05),
        )
        if boss:
            # A detuned shadow root thickens the boss drone; quantized
            # separately, so it still wraps exactly.
            voices += ((root, 0.10),)
        frequencies = [_midi_frequency(midi) for midi, _ in voices]
        if boss:
            frequencies[-1] = (
                round(frequencies[-1] * 1.004 * MUSIC_DURATION)
                / MUSIC_DURATION
            )
        start = int(block * _CHORD_SECONDS * SAMPLE_RATE)
        length = int(_CHORD_SECONDS * SAMPLE_RATE)
        for index in range(length):
            t = (start + index) / SAMPLE_RATE
            local = index / length
            swell = math.sin(math.pi * local) ** 1.5
            tremolo = 0.85 + 0.15 * math.sin(2 * math.pi * 3 * t / MUSIC_DURATION)
            value = sum(
                gain * math.sin(2 * math.pi * freq * t)
                for freq, (_midi, gain) in zip(frequencies, voices)
            )
            samples[start + index] += value * swell * tremolo

    # Arpeggio bells over the chord of the moment.
    slots = int(MUSIC_DURATION / step)
    for slot in range(slots):
        choice = pattern[slot % len(pattern)]
        if choice is None:
            continue
        at = slot * step
        _root, tones = chords[int(at // _CHORD_SECONDS) % len(chords)]
        midi = tones[choice] + 12
        if boss and slot % 16 == 14:
            midi += 1  # chromatic stab against the chord, twice a loop
        _add_bell(
            samples,
            at,
            midi,
            volume=0.16 if boss else 0.20,
            decay=0.35 if boss else 0.55,
        )

    # Low pulses on the chord root: sparse heartbeat normally, a
    # driving double-time throb under the boss.
    pulse_step = 0.75 if boss else 3.0
    pulses = int(MUSIC_DURATION / pulse_step)
    for pulse in range(pulses):
        at = pulse * pulse_step
        root, _tones = chords[int(at // _CHORD_SECONDS) % len(chords)]
        _add_pulse(samples, at, root, volume=0.34 if boss else 0.26)

    # Normalize to a fixed peak so both loops sit at a known level
    # under the sound effects; deterministic, like everything above.
    peak = max(abs(sample) for sample in samples) or 1.0
    target = 0.80 if boss else 0.72
    return [sample * target / peak for sample in samples]


def render_music_track(name: str) -> list[float]:
    """Samples for one music loop (``"ambient"`` or ``"boss"``)."""
    if name == "ambient":
        return _render_music(boss=False)
    if name == "boss":
        return _render_music(boss=True)
    raise ValueError(f"unknown music track: {name!r}")


MUSIC_TRACKS = ("ambient", "boss")


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, generate in SOUNDS.items():
        path = OUTPUT_DIR / f"{name}.wav"
        _write_wav(path, generate())
        print(f"wrote {path}")
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    for name in MUSIC_TRACKS:
        path = MUSIC_DIR / f"{name}.wav"
        _write_wav(path, render_music_track(name))
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
