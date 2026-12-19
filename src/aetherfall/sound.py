"""Sound effects playback (front end only; never imported by core).

Sounds are small WAV files in assets/sfx/, generated procedurally by
tools/generate_sfx.py — no external audio assets. Playback degrades
gracefully: if the mixer cannot initialize (no audio device, headless
CI) or a file is missing, the game simply runs silent. A muted bank
(the **M** toggle, persisted in the settings file) plays nothing;
unmuting resumes playback without reloading.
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
)


class SoundBank:
    """Loads and plays named sound effects, silently if unavailable."""

    def __init__(
        self, sfx_dir: Path | None = None, *, muted: bool = False
    ) -> None:
        self.muted = bool(muted)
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

    def play(self, name: str) -> None:
        if self.muted:
            return
        sound = self._sounds.get(name)
        if sound is not None:
            sound.play()
