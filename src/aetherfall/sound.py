"""Sound effects playback (front end only; never imported by core).

Sounds are small WAV files in assets/sfx/, generated procedurally by
tools/generate_sfx.py — no external audio assets. Playback degrades
gracefully: if the mixer cannot initialize (no audio device, headless
CI) or a file is missing, the game simply runs silent. A muted bank
(the **M** toggle, persisted in the settings file) plays nothing;
unmuting resumes playback without reloading. A master volume and
per-cue volumes (the low-HP warning is deliberately quiet) scale
each playback channel; volume 0 is silence without touching mute.
"""

from __future__ import annotations

from pathlib import Path

import pygame

SOUND_NAMES = (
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

# Per-cue playback volume (0..1), multiplied by the bank's master
# volume. Unlisted cues play at full volume. The low-HP warning is
# a subtle pulse, not an alarm, so it sits well under combat cues.
SOUND_VOLUMES = {
    "low_hp": 0.45,
    "shrine": 0.85,
    "boss_seal": 0.9,
    "aim": 0.8,
    "target": 0.8,
}


class SoundBank:
    """Loads and plays named sound effects, silently if unavailable."""

    def __init__(
        self,
        sfx_dir: Path | None = None,
        *,
        muted: bool = False,
        volume: float = 1.0,
    ) -> None:
        self.muted = bool(muted)
        self.volume = _clamp_volume(volume)
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        if sfx_dir is None:
            sfx_dir = Path(__file__).resolve().parents[2] / "assets" / "sfx"
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
        except pygame.error:
            return  # No audio device: run silent.
        for name in SOUND_NAMES:
            path = sfx_dir / f"{name}.wav"
            if path.is_file():
                try:
                    self._sounds[name] = pygame.mixer.Sound(str(path))
                except pygame.error:
                    pass

    @property
    def loaded(self) -> list[str]:
        return sorted(self._sounds)

    def set_muted(self, muted: bool) -> bool:
        """Silence or restore playback; returns the new state."""
        self.muted = bool(muted)
        return self.muted

    def set_volume(self, volume: float) -> float:
        """Set the master volume (clamped 0..1); returns it."""
        self.volume = _clamp_volume(volume)
        return self.volume

    def play(self, name: str) -> None:
        if self.muted or self.volume <= 0:
            return
        sound = self._sounds.get(name)
        if sound is None:
            return
        channel = sound.play()
        if channel is not None:
            channel.set_volume(self.volume * SOUND_VOLUMES.get(name, 1.0))


def _clamp_volume(volume: float) -> float:
    try:
        value = float(volume)
    except (TypeError, ValueError):
        return 1.0
    return max(0.0, min(1.0, value))
