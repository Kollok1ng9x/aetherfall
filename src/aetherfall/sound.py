"""Sound effects and ambient music playback (front end only).

Sounds are small WAV files in assets/sfx/ and the music loops live in
assets/music/; both are generated procedurally by
tools/generate_sfx.py — no external audio assets. Playback degrades
gracefully: if the mixer cannot initialize (no audio device, headless
CI) or a file is missing, the game simply runs silent. A muted bank
(the **M** toggle, persisted in the settings file) plays nothing;
unmuting resumes playback without reloading. A master volume and
per-cue volumes (the low-HP warning is deliberately quiet) scale
each playback channel; volume 0 is silence without touching mute.
unmuting resumes playback without reloading.

Music is a seamless 24-second loop on its own pair of mixer channels
(so the ambient/boss tracks can crossfade), quieter than the effects
by default, and independently toggleable (**F8**, persisted). The
master ``volume`` scales effects and music alike; ``music_volume``
scales music alone. Muting pauses the music rather than stopping it,
so unmuting picks the loop back up where it left off.

On top of that bed, the dynamic layers (``core/music.py``) add two
reactive loops on their own dedicated channels: a heartbeat pulse
and a per-biome arpeggio whose volumes follow the visible danger
(``update_music_layers``, fed a ``MusicState`` by the main loop each
frame). They share the music preference exactly — same toggle,
mute, and volumes — and, like everything here, degrade to silence
when their files or the mixer are missing. The bank runs each
snapshot through an ``IntensityDirector`` first, so the layers
hold their combat level for a few seconds after the last visible
threat leaves instead of flapping with the field of view; the
player's separate dynamic-music preference pins the layers to
their calm mix when off (the bed still crossfades as always).
Beyond the original combat cues, every enemy type has a distinct
procedural "voice" (bat chirp, slime blub, golem thud, ...), each
boss has a longer roar for its floor-arrival warning, footsteps
change timbre per biome, and menu/overlay actions click, confirm,
or cancel. The frequent cues (voices, footsteps, UI) sit well under
combat volume and are rate-limited per cue, so a pack of goblins
attacking in one enemy phase cannot stack the same sample into a
clip; distinct cues still layer, each already quiet.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from pathlib import Path

import pygame

from aetherfall.core.music import (
    BIOME_MUSIC,
    LAYERS,
    IntensityDirector,
    MusicState,
    biome_music,
    layer_filename,
    layer_gains,
    smooth_gains,
)
from aetherfall.resources import resource_root

_BASE_SOUND_NAMES = (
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
)

# One distinct voice per enemy type in data/enemies.json, keyed by
# the enemy's stable data key. Played when a visible enemy attacks
# or takes aim, so the player can learn who is acting by ear.
# Unknown (modded) enemy keys map to None and stay voiceless rather
# than borrowing another type's voice.
ENEMY_VOICE_CUES = {
    "cave_bat": "voice_cave_bat",
    "goblin_skirmisher": "voice_goblin_skirmisher",
    "slime": "voice_slime",
    "skeleton_archer": "voice_skeleton_archer",
    "cultist": "voice_cultist",
    "ember_imp": "voice_ember_imp",
    "frost_wraith": "voice_frost_wraith",
    "obsidian_golem": "voice_obsidian_golem",
    "venom_viper": "voice_venom_viper",
    "aether_warden": "voice_aether_warden",
    "pyre_tyrant": "voice_pyre_tyrant",
    "thornback_beetle": "voice_thornback_beetle",
    "murk_splitter": "voice_murk_splitter",
    "bulwark_knight": "voice_bulwark_knight",
    "rift_caller": "voice_rift_caller",
    "frost_revenant": "voice_frost_revenant",
    "gloom_herald": "voice_gloom_herald",
    "null_sovereign": "voice_null_sovereign",
}

# Longer arrival roars, one per boss, for the descend warning that
# a boss guards the floor (the short voice above is for its
# attacks, so a roar never repeats every turn).
BOSS_ROAR_CUES = {
    "aether_warden": "roar_aether_warden",
    "pyre_tyrant": "roar_pyre_tyrant",
    "frost_revenant": "roar_frost_revenant",
    "gloom_herald": "roar_gloom_herald",
    "null_sovereign": "roar_null_sovereign",
}

# Footstep timbre per biome key (core/biomes.py): stone tap, moss
# hush, ember crunch, frost crackle, aether chime-step.
FOOTSTEP_CUES = {
    "stone_crypt": "step_stone_crypt",
    "mossy_depths": "step_mossy_depths",
    "ember_halls": "step_ember_halls",
    "frost_vault": "step_frost_vault",
    "aether_deep": "step_aether_deep",
}

# Menu/overlay feedback: a neutral click for opening/switching, a
# rising confirm for starting a run, a falling cancel for closing.
UI_CUES = ("ui_click", "ui_confirm", "ui_cancel")

SOUND_NAMES = (
    _BASE_SOUND_NAMES
    + tuple(ENEMY_VOICE_CUES.values())
    + tuple(BOSS_ROAR_CUES.values())
    + tuple(FOOTSTEP_CUES.values())
    + UI_CUES
)

# Per-cue playback volume (0..1), multiplied by the bank's master
# volume. Unlisted cues play at full volume. The low-HP warning is
# a subtle pulse, not an alarm, so it sits well under combat cues;
# voices, footsteps, and UI clicks are frequent, so they sit lower
# still and can layer without clipping.
SOUND_VOLUMES = {
    "low_hp": 0.45,
    "shrine": 0.85,
    "boss_seal": 0.9,
    "aim": 0.8,
    "target": 0.8,
    **{cue: 0.5 for cue in ENEMY_VOICE_CUES.values()},
    "voice_obsidian_golem": 0.6,
    "voice_aether_warden": 0.65,
    "voice_pyre_tyrant": 0.65,
    **{cue: 0.8 for cue in BOSS_ROAR_CUES.values()},
    **{cue: 0.22 for cue in FOOTSTEP_CUES.values()},
    "ui_click": 0.35,
    "ui_confirm": 0.45,
    "ui_cancel": 0.35,
}

# Minimum seconds between repeats of the same frequent cue. An
# enemy phase resolves instantly, so without this five goblins
# would fire five identical voices in the same frame.
_RATE_LIMITED_PREFIXES = ("voice_", "step_", "ui_", "roar_")
_CUE_COOLDOWN = 0.09


def enemy_voice_cue(enemy_key: str) -> str | None:
    """The voice cue for an enemy data key, or None if unknown."""
    return ENEMY_VOICE_CUES.get(enemy_key)


def boss_roar_cue(enemy_key: str) -> str | None:
    """The arrival roar for a boss data key, or None if not a boss."""
    return BOSS_ROAR_CUES.get(enemy_key)


def footstep_cue(biome_key: str) -> str:
    """The footstep cue for a biome key (stone for unknown biomes)."""
    return FOOTSTEP_CUES.get(biome_key, FOOTSTEP_CUES["stone_crypt"])


MUSIC_NAMES = ("ambient", "boss")
DEFAULT_MUSIC_VOLUME = 0.35
MUSIC_FADE_MS = 800


def _clamp_volume(value: object, default: float) -> float:
    """A volume in [0, 1] for any input; junk means ``default``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if not math.isfinite(value):
        return default
    return max(0.0, min(1.0, float(value)))


class SoundBank:
    """Loads and plays named effects plus the looping music tracks."""

    def __init__(
        self,
        sfx_dir: Path | None = None,
        *,
        muted: bool = False,
        volume: float = 1.0,
        music_enabled: bool = True,
        music_volume: float = DEFAULT_MUSIC_VOLUME,
        music_dir: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.muted = bool(muted)
        self.volume = _clamp_volume(volume, 1.0)
        self.music_enabled = bool(music_enabled)
        self.music_volume = _clamp_volume(
            music_volume, DEFAULT_MUSIC_VOLUME
        )
        self._clock = clock
        self._last_played: dict[str, float] = {}
        # The track the game wants playing, remembered even while
        # muted/disabled/unavailable so playback can resume on toggle.
        self.music_track = "ambient"
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        self._music: dict[str, pygame.mixer.Sound] = {}
        self._music_channels: list[pygame.mixer.Channel] = []
        self._active_music_channel = 0
        self._music_started = False
        # Dynamic layers (core/music.py): the pulse loop and the
        # per-biome arpeggio loops, keyed by layer_filename, plus
        # their dedicated channels just below the music pair. The
        # gains are the smoothed layer volumes (before the master/
        # music volume scaling applied at the channel).
        self._layer_sounds: dict[str, pygame.mixer.Sound] = {}
        self._layer_channels: dict[str, pygame.mixer.Channel] = {}
        self._layer_gains = {layer: 0.0 for layer in LAYERS}
        self._layer_biome: str | None = None
        self._layers_started = False
        # Engagement latch for the layer targets: holds the last
        # engaged snapshot through a few quiet seconds so the
        # layers never flap with the field of view.
        self._director = IntensityDirector()
        if sfx_dir is None:
            sfx_dir = resource_root() / "assets" / "sfx"
        if music_dir is None:
            music_dir = resource_root() / "assets" / "music"
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
        except pygame.error:
            return  # No audio device: run silent.
        for name in SOUND_NAMES:
            # Desktop ships .wav; pygbag transcodes audio to .ogg
            # when packing the web build, so accept either.
            for suffix in (".wav", ".ogg"):
                path = sfx_dir / f"{name}{suffix}"
                if path.is_file():
                    try:
                        sound = pygame.mixer.Sound(str(path))
                    except pygame.error:
                        continue
                    sound.set_volume(self.volume)
                    self._sounds[name] = sound
                    break
        for name in MUSIC_NAMES:
            path = music_dir / f"{name}.wav"
            if path.is_file():
                try:
                    self._music[name] = pygame.mixer.Sound(str(path))
                except pygame.error:
                    pass
        for filename in (
            [layer_filename(key, "arp") for key in BIOME_MUSIC]
            + [layer_filename(None, "pulse")]
        ):
            path = music_dir / filename
            if path.is_file():
                try:
                    self._layer_sounds[filename] = pygame.mixer.Sound(
                        str(path)
                    )
                except pygame.error:
                    pass
        # Two dedicated channels at the top of the mixer so effects
        # (which take the first free channel) never steal the music,
        # and track switches can crossfade instead of cutting. The
        # two dynamic-layer channels sit just below that pair.
        try:
            count = pygame.mixer.get_num_channels()
            if count < 12:
                pygame.mixer.set_num_channels(12)
                count = 12
            self._music_channels = [
                pygame.mixer.Channel(count - 2),
                pygame.mixer.Channel(count - 1),
            ]
            self._layer_channels = {
                "pulse": pygame.mixer.Channel(count - 4),
                "arp": pygame.mixer.Channel(count - 3),
            }
        except pygame.error:
            self._music_channels = []
            self._layer_channels = {}

    @property
    def loaded(self) -> list[str]:
        return sorted(self._sounds)

    @property
    def loaded_music(self) -> list[str]:
        return sorted(self._music)

    @property
    def loaded_layers(self) -> list[str]:
        return sorted(self._layer_sounds)

    @property
    def current_layer_gains(self) -> dict[str, float]:
        """Current (smoothed) dynamic-layer gains, before scaling."""
        return dict(self._layer_gains)

    @property
    def layer_biome(self) -> str | None:
        """Biome the arpeggio layer is currently voiced for."""
        return self._layer_biome

    @property
    def music_playing(self) -> bool:
        """True while a music channel is actually sounding."""
        if self.muted or not self.music_enabled or not self._music_started:
            return False
        return any(
            channel.get_busy() for channel in self._music_channels
        )

    def set_muted(self, muted: bool) -> bool:
        """Silence or restore playback; returns the new state.

        Music pauses in place when muted and resumes on unmute; if
        it never started (bank attached while muted), unmuting starts
        the remembered track.
        """
        self.muted = bool(muted)
        if self.muted:
            for channel in self._music_channels:
                channel.pause()
            for channel in self._layer_channels.values():
                channel.pause()
        else:
            for channel in self._music_channels:
                channel.unpause()
            for channel in self._layer_channels.values():
                channel.unpause()
            if self.music_enabled and not self._music_started:
                self._start_music(self.music_track, fade_ms=0)
        return self.muted

    def set_volume(self, volume: float) -> float:
        """Set the master volume (effects + music); returns it."""
        self.volume = _clamp_volume(volume, 1.0)
        for sound in self._sounds.values():
            sound.set_volume(self.volume)
        self._apply_music_volume()
        return self.volume

    def set_music_volume(self, volume: float) -> float:
        """Set the music-only volume; returns it."""
        self.music_volume = _clamp_volume(volume, DEFAULT_MUSIC_VOLUME)
        self._apply_music_volume()
        return self.music_volume

    def _apply_music_volume(self) -> None:
        level = self.volume * self.music_volume
        for channel in self._music_channels:
            channel.set_volume(level)
        self._apply_layer_volumes()

    # -- dynamic layers ------------------------------------------------

    def _apply_layer_volumes(self) -> None:
        level = self.volume * self.music_volume
        for layer, channel in self._layer_channels.items():
            channel.set_volume(self._layer_gains.get(layer, 0.0) * level)

    def _start_layers(self, biome_key: str) -> None:
        """Start the pulse/arp loops together on their channels."""
        pulse = self._layer_sounds.get(layer_filename(None, "pulse"))
        if pulse is not None:
            channel = self._layer_channels["pulse"]
            channel.set_volume(0.0)
            channel.play(pulse, loops=-1)
        self._layer_biome = None
        self._voice_arp(biome_key)
        self._layers_started = True
        self._apply_layer_volumes()

    def _voice_arp(self, biome_key: str) -> None:
        """(Re)voice the arpeggio loop for ``biome_key``.

        Crossing into a new biome swaps the loop on the arp
        channel; the smoothed gain carries over, so the new
        voicing fades in at whatever intensity the fight is at
        instead of restarting from silence.
        """
        key = biome_music(biome_key).key
        if key == self._layer_biome:
            return
        self._layer_biome = key
        sound = self._layer_sounds.get(layer_filename(key, "arp"))
        channel = self._layer_channels.get("arp")
        if sound is None or channel is None:
            return
        channel.play(sound, loops=-1)
        self._apply_layer_volumes()

    def update_music_layers(
        self, state: MusicState, dt_seconds: float
    ) -> None:
        """Ease the reactive layers toward ``state``'s targets.

        Called once per frame by the main loop with the visible-
        danger snapshot from ``Game.music_state``. Starts the
        loops on first use, re-voices the arpeggio on biome
        change, and smooths every gain (``core.music`` owns the
        targets and the smoothing); the snapshot first passes
        through the engagement director, which holds the combat
        level through ``ENGAGEMENT_HOLD_SECONDS`` of quiet so
        the layers never flap. Only the pulse/arp layers are
        played here; the pad/boss beds are the ambient system's
        own tracks. Layers respect the music preference through
        the shared setters: muted pauses them with the music,
        disabling music stops them, and both volumes scale them.
        """
        if not self._layer_channels:
            return
        state = self._director.update(state, dt_seconds)
        targets = layer_gains(state)
        if not self.music_enabled:
            targets = {layer: 0.0 for layer in LAYERS}
        self._layer_gains = smooth_gains(
            self._layer_gains, targets, dt_seconds
        )
        if not self._layers_started:
            if self.music_enabled and not self.muted:
                self._start_layers(state.biome_key)
            return
        self._voice_arp(state.biome_key)
        self._apply_layer_volumes()

    def set_music_enabled(self, enabled: bool) -> bool:
        """Turn the music loop on/off; returns the new state."""
        self.music_enabled = bool(enabled)
        if not self.music_enabled:
            for channel in self._music_channels:
                channel.stop()
            self._music_started = False
            for channel in self._layer_channels.values():
                channel.stop()
            self._layers_started = False
            self._layer_biome = None
            self._director.reset()
        elif not self.muted and not self._music_started:
            self._start_music(self.music_track, fade_ms=0)
        return self.music_enabled

    def set_music_track(self, track: str) -> str:
        """Point the loop at ``track`` ("ambient" or "boss").

        Crossfades when music is sounding; while muted or disabled
        the choice is only remembered, so the right track resumes
        when playback returns. Idempotent: asking for the track
        already playing (the main loop syncs every frame) is a no-op.
        """
        if track not in MUSIC_NAMES:
            track = "ambient"
        if track == self.music_track and self._music_started:
            return self.music_track
        self.music_track = track
        if self.music_enabled and not self.muted:
            self._start_music(
                track, fade_ms=MUSIC_FADE_MS if self._music_started else 0
            )
        return self.music_track

    def stop_music(self) -> None:
        """Stop the loop entirely (the track choice is remembered)."""
        for channel in self._music_channels:
            channel.stop()
        self._music_started = False

    def _start_music(self, track: str, *, fade_ms: int) -> None:
        sound = self._music.get(track)
        if sound is None or not self._music_channels:
            self._music_started = False
            return
        # Alternate channels: fade the old loop out while the new
        # one fades in, so boss fights swell instead of cutting.
        self._active_music_channel = 1 - self._active_music_channel
        channel = self._music_channels[self._active_music_channel]
        other = self._music_channels[1 - self._active_music_channel]
        if other.get_busy():
            other.fadeout(fade_ms)
        channel.set_volume(self.volume * self.music_volume)
        channel.play(sound, loops=-1, fade_ms=fade_ms)
        self._music_started = True

    def play(self, name: str) -> None:
        if self.muted or self.volume <= 0:
            return
        sound = self._sounds.get(name)
        if sound is None:
            return
        if name.startswith(_RATE_LIMITED_PREFIXES):
            now = self._clock()
            if now - self._last_played.get(name, -_CUE_COOLDOWN) < (
                _CUE_COOLDOWN
            ):
                return
            self._last_played[name] = now
        channel = sound.play()
        if channel is not None:
            channel.set_volume(self.volume * SOUND_VOLUMES.get(name, 1.0))
