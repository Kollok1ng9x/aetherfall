"""Dynamic music layers: intensity, layer gains, procedural loops.

Pure and headless (no pygame import), like the rest of ``core/``.
The loops below are rendered ahead of time to ``assets/music/``
by ``tools/generate_music.py`` (like the sound effects, so there
is no synthesis hitch at startup); the front end (``SoundBank``)
loads the reactive layers and crossfades their channel volumes.
Every decision about *how loud each layer should be* and *what
the loops contain* lives here so it can be unit-tested without
an audio device.

Four synchronized layers share one 8-second loop (four 2-second
chords, i–VI–III–VII in a minor key):

* ``pad`` — slow chord pad, always present; the calm bed.
* ``pulse`` — low heartbeat/kick pulse; fades in as danger rises.
* ``arp`` — sparse plucked arpeggio; fades in for real combat.
* ``boss`` — low dissonant drone + war toms; audible **only** while
  a boss is actually visible, so the music never reveals an unseen
  boss (the same no-leak rule as inspection and the minimap).

How the layers meet the shipped playback: the game's calm bed
and boss track are the ambient system's own 24-second loops
(``SoundBank`` crossfades ``ambient``/``boss``, latching the boss
track on sight), so the bank plays only the two *reactive*
layers from this module — ``pulse`` and the per-biome ``arp`` —
on dedicated channels, with gains from ``layer_gains`` smoothed
by ``smooth_gains``. The ``pad``/``boss`` gains still describe
the full mix (and the renderer below still renders those loops)
so the intensity model stays complete and testable.

Each biome re-voices the pad/arp layers (different root,
instrument harmonics, arpeggio density/octave — see
``BIOME_MUSIC``), so descending into a new biome audibly changes
the score while the chord progression and loop length stay fixed,
which keeps every layer sample-synchronized.

Intensity is derived only from what the hero can already see
(visible enemy count, held aims, a visible boss) plus the hero's
own HP fraction. It never reads unseen enemies, spawn tables, or
the seed, and it is presentation only: generation, rules, and
saves never depend on it.

Two refinements keep the score steady instead of twitchy. A
boss *fight*, once joined, counts as combat for as long as the
boss lives (``boss_engaged``), even when the boss steps out of
view for a turn — only the boss *layer* stays sight-keyed, so
the drone still never sounds for a boss the hero has not met.
And the ``IntensityDirector`` latches engagement: after the
last visible threat leaves, the score holds its combat level
for ``ENGAGEMENT_HOLD_SECONDS`` of quiet before calming, so an
enemy blinking around a corner cannot flap the music.

Ported from the deferred ``feat/dynamic-music`` branch: its
preference system (float volume, F8 level cycle, palette helpers)
was *not* ported — the merged ambient-music system already owns
the music preference (percent volume, F8 toggle) — only the
intensity model, the biome voicings, the reactive layers, and
their generator came over.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

LAYERS = ("pad", "pulse", "arp", "boss")

# The committed loops are 11025 Hz mono: every voice here is low
# (pad roots ~100 Hz, arpeggio fundamentals under ~1.1 kHz), so
# this halves the asset size with no audible loss, and pygame
# resamples on load like it does for the 22050 Hz effects.
SAMPLE_RATE = 11025
LOOP_SECONDS = 8.0
CHORD_SECONDS = LOOP_SECONDS / 4

# Chord roots relative to the biome root, in semitones, with the
# third's quality: i (minor), VI (major), III (major), VII (major).
_PROGRESSION = ((0, 3), (-4, 4), (3, 4), (-2, 4))


@dataclass(frozen=True)
class BiomeMusic:
    """One biome's voicing: root pitch, instrument, arp shape."""

    key: str
    instrument: str
    root_midi: int
    # Harmonic amplitudes (fundamental first) for pad/arp voices.
    harmonics: tuple[float, ...]
    # Arpeggio steps (of 16 eighth-notes) that sound, and the
    # octave lift applied to the arpeggio voice.
    arp_steps: tuple[int, ...]
    arp_octave: int = 2


BIOME_MUSIC: dict[str, BiomeMusic] = {
    profile.key: profile
    for profile in (
        BiomeMusic(
            key="stone_crypt",
            instrument="stone organ",
            root_midi=45,  # A2
            harmonics=(1.0, 0.35, 0.12),
            arp_steps=(0, 4, 8, 12),
        ),
        BiomeMusic(
            key="mossy_depths",
            instrument="wood flute",
            root_midi=43,  # G2
            harmonics=(1.0, 0.18, 0.05),
            arp_steps=(0, 3, 6, 8, 11, 14),
        ),
        BiomeMusic(
            key="ember_halls",
            instrument="ember brass",
            root_midi=41,  # F2
            harmonics=(1.0, 0.5, 0.28, 0.12),
            arp_steps=(0, 4, 7, 8, 12),
            arp_octave=1,
        ),
        BiomeMusic(
            key="frost_vault",
            instrument="glass bells",
            root_midi=48,  # C3
            harmonics=(1.0, 0.6, 0.3, 0.15),
            arp_steps=(0, 2, 5, 8, 10, 13),
            arp_octave=3,
        ),
        BiomeMusic(
            key="aether_deep",
            instrument="aether choir",
            root_midi=46,  # Bb2
            harmonics=(1.0, 0.42, 0.2, 0.08),
            arp_steps=(0, 3, 7, 8, 11, 15),
        ),
        BiomeMusic(
            # The Verdant Deep (core/biomes.py DEEP_BIOMES): a
            # drowned harp whose arpeggio runs in an even cascade,
            # drip after drip, over a soft, watery harmonic stack.
            key="verdant_deep",
            instrument="drowned harp",
            root_midi=44,  # G#2
            harmonics=(1.0, 0.3, 0.1, 0.04),
            arp_steps=(0, 2, 4, 6, 8, 10, 12, 14),
        ),
    )
}

_DEFAULT_PROFILE = BIOME_MUSIC["stone_crypt"]


def biome_music(biome_key: object) -> BiomeMusic:
    """The voicing for ``biome_key``; unknown keys get the crypt's."""
    if isinstance(biome_key, str):
        return BIOME_MUSIC.get(biome_key, _DEFAULT_PROFILE)
    return _DEFAULT_PROFILE


@dataclass(frozen=True)
class MusicState:
    """What the score may react to — visible facts only."""

    biome_key: str = "stone_crypt"
    visible_enemies: int = 0
    aiming_enemies: int = 0
    boss_visible: bool = False
    # A boss fight is underway: the boss has been seen on this
    # floor and still lives. Combat intensity holds for the whole
    # fight, even while the boss is briefly out of view; only the
    # boss *layer* keys off ``boss_visible`` (see layer_gains).
    boss_engaged: bool = False
    hp_fraction: float = 1.0
    # Menu/tutorial/death: calm bed only, whatever the floor holds.
    calm: bool = False


def intensity(state: MusicState) -> float:
    """Danger intensity 0..1 from visible foes, aims, boss, HP.

    Monotonic in every input: more visible enemies, more held
    aims, a visible boss, or lower HP can only raise it. A calm
    state (menu, tutorial, death) is always 0.
    """
    if state.calm:
        return 0.0
    foes = max(0, state.visible_enemies)
    aiming = max(0, min(state.aiming_enemies, foes)) if foes else 0
    hp = state.hp_fraction
    if not isinstance(hp, (int, float)) or isinstance(hp, bool):
        hp = 1.0
    hp = max(0.0, min(1.0, float(hp))) if math.isfinite(hp) else 1.0
    score = 0.0
    if foes:
        # First foe is the big step; each extra foe adds less.
        score += 0.34 + 0.12 * min(foes - 1, 3)
        score += 0.10 * min(aiming, 2)
        # Low HP only bites while something can actually hurt you.
        if hp <= 0.5:
            score += 0.22 * (0.5 - hp) / 0.5
    if state.boss_visible or state.boss_engaged:
        # A boss fight is combat for its whole length, not only
        # while the boss happens to be on screen.
        score = max(score, 0.78)
        if hp <= 0.25:
            score += 0.12
    return max(0.0, min(1.0, score))


def intensity_level(state: MusicState) -> int:
    """Coarse 0 calm / 1 tense / 2 combat / 3 danger band."""
    value = intensity(state)
    if value >= 0.75:
        return 3
    if value >= 0.45:
        return 2
    if value > 0.0:
        return 1
    return 0


def _ramp(value: float, start: float, full: float) -> float:
    """0 below ``start``, 1 at/above ``full``, linear between."""
    if value <= start:
        return 0.0
    if value >= full:
        return 1.0
    return (value - start) / (full - start)


def layer_gains(state: MusicState) -> dict[str, float]:
    """Target volume (0..1, before master/music volume) per layer.

    The pad never fully leaves; pulse and arp fade in with
    intensity; the boss layer is exactly 0 unless a boss is
    visible, so it cannot leak an unseen boss.
    """
    value = intensity(state)
    return {
        "pad": 0.62 - 0.17 * value,
        "pulse": 0.75 * _ramp(value, 0.10, 0.55),
        "arp": 0.08 + 0.62 * _ramp(value, 0.25, 0.85),
        "boss": (
            0.55 + 0.35 * _ramp(value, 0.78, 1.0)
            if state.boss_visible and not state.calm
            else 0.0
        ),
    }


def smooth_gains(
    current: dict[str, float],
    target: dict[str, float],
    dt_seconds: float,
    *,
    rise_per_second: float = 0.45,
    fall_per_second: float = 0.30,
) -> dict[str, float]:
    """Move ``current`` gains toward ``target`` without overshoot.

    Crossfades take roughly 2-3 seconds end to end, so layers
    swell in as a fight starts and settle after it, instead of
    snapping on every turn. Non-positive/junk ``dt`` is a no-op.
    """
    try:
        dt = float(dt_seconds)
    except (TypeError, ValueError):
        dt = 0.0
    if not math.isfinite(dt) or dt <= 0:
        return {layer: current.get(layer, 0.0) for layer in LAYERS}
    result = {}
    for layer in LAYERS:
        now = current.get(layer, 0.0)
        goal = target.get(layer, 0.0)
        step = (rise_per_second if goal > now else fall_per_second) * dt
        if abs(goal - now) <= step:
            result[layer] = goal
        else:
            result[layer] = now + math.copysign(step, goal - now)
    return result


# -- engagement latch ---------------------------------------------------

# Seconds of *no visible threat* the score sits out before it
# believes the fight is over. Long enough that an enemy stepping
# around a corner (or the boss crossing a doorway) cannot flap
# the layers, short enough that a finished fight still settles
# while the player loots the room. The gain smoothing in
# ``smooth_gains`` then takes a few more seconds to fully calm.
ENGAGEMENT_HOLD_SECONDS = 4.0


def is_engaged(state: MusicState) -> bool:
    """True while ``state`` shows a live threat to react to.

    A visible enemy, a visible boss, or a boss fight in progress
    all engage the score; a calm state (menu, tutorial, death)
    never does, whatever the floor holds.
    """
    if state.calm:
        return False
    return (
        state.visible_enemies > 0
        or state.boss_visible
        or state.boss_engaged
    )


class IntensityDirector:
    """Feeds the layer gains a flap-proof danger snapshot.

    Stateful wrapper over the pure model above: each frame the
    front end hands it the hero's ``MusicState`` and a frame
    delta, and it returns the state whose ``layer_gains`` should
    be targeted. While a threat is visible the snapshot passes
    through untouched. When the last threat leaves, the most
    recent engaged snapshot's danger (enemy/aim counts and boss
    engagement) is held for ``hold_seconds`` of quiet, then
    released — the hysteresis that keeps an enemy blinking in
    and out of view from pumping the pulse/arp layers.

    The held merge is conservative: ``calm`` and the biome always
    come from the *current* state (menus and death calm the score
    at once, and a descent re-voices immediately), HP stays live,
    and ``boss_visible`` is never held — the boss layer sounds
    only for a boss on screen right now, hold or no hold.
    """

    def __init__(
        self, hold_seconds: float = ENGAGEMENT_HOLD_SECONDS
    ) -> None:
        try:
            hold = float(hold_seconds)
        except (TypeError, ValueError):
            hold = ENGAGEMENT_HOLD_SECONDS
        if not math.isfinite(hold) or hold < 0:
            hold = ENGAGEMENT_HOLD_SECONDS
        self.hold_seconds = hold
        self._held: MusicState | None = None
        self._quiet_seconds = 0.0

    @property
    def holding(self) -> bool:
        """True while a past engagement is being sat out."""
        return self._held is not None

    def reset(self) -> None:
        """Forget any engagement (music toggled off, new bank)."""
        self._held = None
        self._quiet_seconds = 0.0

    def update(
        self, state: MusicState, dt_seconds: float
    ) -> MusicState:
        """The effective snapshot for this frame's gain targets."""
        if state.calm:
            # Menus, the tutorial, and death calm the score at
            # once; no holdover from the fight that just ended.
            self.reset()
            return state
        if is_engaged(state):
            self._held = state
            self._quiet_seconds = 0.0
            return state
        if self._held is None:
            return state
        try:
            dt = float(dt_seconds)
        except (TypeError, ValueError):
            dt = 0.0
        if math.isfinite(dt) and dt > 0:
            self._quiet_seconds += dt
        if self._quiet_seconds >= self.hold_seconds:
            self.reset()
            return state
        held = self._held
        return replace(
            state,
            visible_enemies=held.visible_enemies,
            aiming_enemies=held.aiming_enemies,
            boss_engaged=state.boss_engaged or held.boss_engaged,
        )


# -- procedural loop rendering ----------------------------------------


def _frequency(midi: float) -> float:
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


# Sine lookup table: rendering four 8-second layers in pure
# Python must stay a fraction of a second, and table lookup is
# several times faster than math.sin per harmonic per sample.
_SINE_TABLE = tuple(
    math.sin(2.0 * math.pi * index / 4096) for index in range(4096)
)


def _add_note(
    samples: list[float],
    start: float,
    duration: float,
    midi: float,
    amplitude: float,
    harmonics: tuple[float, ...],
    *,
    sample_rate: int,
    attack: float = 0.02,
    decay: float = 3.0,
) -> None:
    """Add one enveloped harmonic note; wraps past the loop end.

    The envelope starts and ends at zero, so notes never click and
    the rendered loop joins seamlessly. ``decay`` is the
    exponential falloff rate; 0 keeps a sustained (pad) shape with
    only the attack/release ramps.
    """
    total = len(samples)
    first = int(start * sample_rate) % total
    count = int(duration * sample_rate)
    frequency = _frequency(midi)
    # Phase increments in table-index units, one per harmonic.
    harmonics = tuple(
        weight
        for index, weight in enumerate(harmonics)
        if frequency * (index + 1) < sample_rate * 0.46
    ) or harmonics[:1]
    increments = tuple(
        frequency * (index + 1) * 4096 / sample_rate
        for index in range(len(harmonics))
    )
    harmonic_total = sum(harmonics) or 1.0
    scale = amplitude / harmonic_total
    phases = [0.0] * len(harmonics)
    table = _SINE_TABLE
    attack_samples = max(1, int(attack * sample_rate))
    release_samples = max(1, int(0.08 * sample_rate))
    release_start = count - release_samples
    for offset in range(count):
        if offset < attack_samples:
            envelope = offset / attack_samples
        elif offset > release_start:
            envelope = max(0.0, (count - offset) / release_samples)
        else:
            envelope = 1.0
        if decay:
            envelope *= math.exp(-decay * offset / count)
        value = 0.0
        for index, weight in enumerate(harmonics):
            phase = phases[index] + increments[index]
            if phase >= 4096.0:
                phase %= 4096.0
            phases[index] = phase
            value += weight * table[int(phase)]
        position = first + offset
        if position >= total:
            position -= total
            if position >= total:
                position %= total
        samples[position] += scale * envelope * value


def _add_kick(
    samples: list[float],
    start: float,
    amplitude: float,
    *,
    sample_rate: int,
    pitch: float = 110.0,
) -> None:
    """A soft low thump: pitch-dropping sine with a fast decay."""
    total = len(samples)
    first = int(start * sample_rate)
    count = int(0.28 * sample_rate)
    phase = 0.0
    for offset in range(count):
        t = offset / sample_rate
        frequency = pitch * (0.55 + 0.45 * math.exp(-18.0 * t))
        phase += 2.0 * math.pi * frequency / sample_rate
        envelope = min(1.0, t / 0.005) * math.exp(-11.0 * t)
        samples[(first + offset) % total] += (
            amplitude * envelope * math.sin(phase)
        )


def _normalize(samples: list[float], peak: float) -> list[float]:
    loudest = max((abs(sample) for sample in samples), default=0.0)
    if loudest <= 0:
        return samples
    scale = peak / loudest
    return [sample * scale for sample in samples]


def render_layer(
    biome_key: object,
    layer: str,
    *,
    sample_rate: int = SAMPLE_RATE,
    seconds: float = LOOP_SECONDS,
) -> list[float]:
    """Render one synchronized music loop as mono float samples.

    Deterministic (no RNG): the same biome/layer always renders
    byte-identical audio. Every layer is exactly
    ``seconds * sample_rate`` samples so channels started together
    stay in sync forever. Unknown layers raise ``ValueError``;
    unknown biomes fall back to the Stone Crypt voicing.
    """
    if layer not in LAYERS:
        raise ValueError(f"unknown music layer {layer!r}")
    profile = biome_music(biome_key)
    rate = max(8000, int(sample_rate))
    total = int(seconds * rate)
    samples = [0.0] * total
    chord_seconds = seconds / len(_PROGRESSION)
    root = profile.root_midi

    if layer == "pad":
        for index, (offset, third) in enumerate(_PROGRESSION):
            start = index * chord_seconds
            # Root, third, fifth, and a soft octave; each voice is
            # a sustained note whose envelope crossfades chords.
            for interval, amp in (
                (0, 0.50),
                (third, 0.30),
                (7, 0.34),
                (12, 0.16),
            ):
                _add_note(
                    samples,
                    start,
                    chord_seconds + 0.35,
                    root + offset + interval,
                    amp,
                    profile.harmonics,
                    sample_rate=rate,
                    attack=0.45,
                    decay=0.0,
                )
        return _normalize(samples, 0.50)

    if layer == "pulse":
        # Heartbeat on each second, softer echo a half-beat later;
        # biome-independent so the pulse never restarts on descend.
        beats = int(seconds)
        for beat in range(beats):
            _add_kick(samples, float(beat), 0.85, sample_rate=rate)
            _add_kick(
                samples, beat + 0.5, 0.38, sample_rate=rate, pitch=92.0
            )
        return _normalize(samples, 0.72)

    if layer == "arp":
        steps = 16
        step_seconds = seconds / steps
        # Chord-tone pattern walked per sounding step.
        pattern = (0, 7, 12, 7, 3, 12, 7, 15)
        for step in profile.arp_steps:
            if not 0 <= step < steps:
                continue
            chord = _PROGRESSION[min(step // 4, len(_PROGRESSION) - 1)]
            interval = pattern[step % len(pattern)]
            if interval == 3:
                interval = chord[1]
            _add_note(
                samples,
                step * step_seconds,
                step_seconds * 1.8,
                root + chord[0] + interval + 12 * profile.arp_octave,
                0.55,
                profile.harmonics,
                sample_rate=rate,
                attack=0.008,
                decay=3.2,
            )
        return _normalize(samples, 0.45)

    # Boss layer: root drone an octave down with a tritone shadow,
    # plus war toms on a 3+3+2 rhythm. Only ever audible while a
    # boss is visible (see layer_gains), but always looped in sync.
    for index, (offset, _third) in enumerate(_PROGRESSION):
        start = index * chord_seconds
        _add_note(
            samples,
            start,
            chord_seconds + 0.3,
            root + offset - 12,
            0.62,
            (1.0, 0.45, 0.2),
            sample_rate=rate,
            attack=0.3,
            decay=0.0,
        )
        _add_note(
            samples,
            start,
            chord_seconds + 0.3,
            root + offset - 6,  # tritone above the drone root
            0.20,
            (1.0, 0.3),
            sample_rate=rate,
            attack=0.6,
            decay=0.0,
        )
    for hit in (0.0, 1.5, 3.0, 4.0, 5.5, 7.0):
        if hit < seconds:
            _add_kick(
                samples, hit, 0.9, sample_rate=rate, pitch=82.0
            )
    return _normalize(samples, 0.65)


def layer_filename(biome_key: object, layer: str) -> str:
    """Committed loop file for a layer (see tools/generate_music.py).

    Pad and arpeggio are voiced per biome; pulse and boss are
    shared across biomes so they never restart on descend.
    """
    if layer not in LAYERS:
        raise ValueError(f"unknown music layer {layer!r}")
    if layer in ("pad", "arp"):
        return f"{layer}_{biome_music(biome_key).key}.wav"
    return f"{layer}.wav"


def music_filenames() -> tuple[str, ...]:
    """The committed reactive-layer loop files, in generation order.

    Only the layers the ``SoundBank`` plays (see the module
    docstring): the per-biome arpeggios and the shared pulse.
    The pad/boss beds are the ambient system's own loops, whose
    files (``ambient.wav``/``boss.wav``) are generated by
    ``tools/generate_sfx.py`` instead.
    """
    names = []
    for biome_key in BIOME_MUSIC:
        names.append(layer_filename(biome_key, "arp"))
    names.append(layer_filename(None, "pulse"))
    return tuple(names)
