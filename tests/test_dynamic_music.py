"""Dynamic music layers: intensity model, biome voicings, playback.

Ported from the deferred feat/dynamic-music branch, adapted to the
merged ambient-music system: the pure intensity/gain model, the
biome voicings, and the rendered layer loops came over unchanged;
the branch's preference system (float volume, F8 level cycle) did
not — the ambient system's percent volume and F8 toggle own that
(see tests/test_music.py). The SoundBank plays the pulse and
per-biome arpeggio layers over its ambient/boss bed.
"""

import hashlib
import os
import struct
import wave
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.biomes import BIOMES, DEEP_BIOMES
from aetherfall.core.music import (
    BIOME_MUSIC,
    LAYERS,
    LOOP_SECONDS,
    SAMPLE_RATE,
    MusicState,
    biome_music,
    intensity,
    intensity_level,
    layer_filename,
    layer_gains,
    music_filenames,
    render_layer,
    smooth_gains,
)
from aetherfall.main import Game
from aetherfall.sound import SoundBank

ROOT = Path(__file__).resolve().parents[1]
MUSIC_DIR = ROOT / "assets" / "music"


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((320, 240))
    yield


# -- intensity and gains ------------------------------------------------------


def test_calm_state_is_silent_except_the_pad_bed():
    gains = layer_gains(MusicState(calm=True, boss_visible=True))
    assert intensity(MusicState(calm=True, visible_enemies=5)) == 0.0
    assert gains["pulse"] == 0.0
    assert gains["boss"] == 0.0  # calm never sounds the boss layer
    assert gains["pad"] > 0.5


def test_intensity_is_monotonic_in_every_input():
    base = intensity(MusicState(visible_enemies=1))
    assert 0.0 < base < 1.0
    assert intensity(MusicState(visible_enemies=2)) > base
    assert intensity(MusicState(visible_enemies=4)) > intensity(
        MusicState(visible_enemies=2)
    )
    assert intensity(
        MusicState(visible_enemies=2, aiming_enemies=1)
    ) > intensity(MusicState(visible_enemies=2))
    assert intensity(
        MusicState(visible_enemies=1, hp_fraction=0.2)
    ) > base
    # Low HP alone, with nothing visible to hurt you, stays calm.
    assert intensity(MusicState(hp_fraction=0.1)) == 0.0
    assert intensity(
        MusicState(visible_enemies=1, boss_visible=True)
    ) >= 0.78
    assert intensity_level(MusicState()) == 0
    assert intensity_level(MusicState(visible_enemies=1)) == 1
    assert (
        intensity_level(
            MusicState(visible_enemies=3, aiming_enemies=1)
        )
        == 2
    )
    assert (
        intensity_level(MusicState(visible_enemies=1, boss_visible=True))
        == 3
    )


def test_boss_layer_never_leaks_an_unseen_boss():
    unseen = layer_gains(MusicState(visible_enemies=3))
    assert unseen["boss"] == 0.0
    seen = layer_gains(
        MusicState(visible_enemies=1, boss_visible=True)
    )
    assert seen["boss"] >= 0.55


def test_pulse_and_arp_fade_in_with_intensity():
    calm = layer_gains(MusicState())
    tense = layer_gains(MusicState(visible_enemies=1))
    combat = layer_gains(
        MusicState(visible_enemies=4, aiming_enemies=2, hp_fraction=0.2)
    )
    assert calm["pulse"] == 0.0
    assert 0.0 < tense["pulse"] < combat["pulse"]
    assert calm["arp"] < tense["arp"] < combat["arp"]
    assert all(0.0 <= gain <= 1.0 for gain in combat.values())


def test_smooth_gains_never_overshoots_and_ignores_junk_dt():
    current = {layer: 0.0 for layer in LAYERS}
    target = {layer: 1.0 for layer in LAYERS}
    stepped = smooth_gains(current, target, 0.5)
    assert all(0.0 < gain < 1.0 for gain in stepped.values())
    settled = stepped
    for _ in range(100):
        settled = smooth_gains(settled, target, 0.5)
    assert settled == target
    assert smooth_gains(current, target, 0) == current
    assert smooth_gains(current, target, float("nan")) == current
    assert smooth_gains(current, target, "soon") == current  # type: ignore[arg-type]


# -- biome voicing and rendered loops -----------------------------------------


def test_every_biome_has_a_distinct_voicing():
    # Every reachable biome key has a voicing: the lap biomes plus
    # the deep cycle's extra band (the Verdant Deep).
    assert set(BIOME_MUSIC) == {biome.key for biome in BIOMES} | {
        biome.key for biome in DEEP_BIOMES
    }
    instruments = [profile.instrument for profile in BIOME_MUSIC.values()]
    assert len(set(instruments)) == len(instruments)
    roots = [profile.root_midi for profile in BIOME_MUSIC.values()]
    assert len(set(roots)) == len(roots)
    assert biome_music("nope").key == "stone_crypt"
    assert biome_music(None).key == "stone_crypt"


def test_render_layer_is_deterministic_bounded_and_seamless():
    for layer in LAYERS:
        first = render_layer("frost_vault", layer, sample_rate=8000, seconds=2.0)
        second = render_layer("frost_vault", layer, sample_rate=8000, seconds=2.0)
        assert first == second
        assert len(first) == 16000
        peak = max(abs(sample) for sample in first)
        assert 0.3 < peak <= 0.75
        # The loop join must not click: last and first samples are
        # close (pad/boss crossfade over the join by design).
        assert abs(first[-1] - first[0]) < 0.08
    with pytest.raises(ValueError):
        render_layer("stone_crypt", "kazoo")


def test_biomes_render_different_pad_and_arp():
    pads = {
        key: render_layer(key, "pad", sample_rate=8000, seconds=1.0)
        for key in BIOME_MUSIC
    }
    assert len({tuple(samples) for samples in pads.values()}) == len(pads)
    arps = {
        key: render_layer(key, "arp", sample_rate=8000, seconds=1.0)
        for key in BIOME_MUSIC
    }
    assert len({tuple(samples) for samples in arps.values()}) == len(arps)


def _committed_samples(path):
    with wave.open(str(path), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == SAMPLE_RATE
        frames = wav.readframes(wav.getnframes())
    return struct.unpack(f"<{len(frames) // 2}h", frames)


def test_committed_layer_loops_exist_valid_and_reproducible():
    names = music_filenames()
    assert len(names) == 7  # six biome arpeggios + the shared pulse
    assert len(set(names)) == 7
    hashes = set()
    for name in names:
        path = MUSIC_DIR / name
        assert path.is_file(), f"missing {path}"
        hashes.add(hashlib.sha256(path.read_bytes()).hexdigest())
        samples = _committed_samples(path)
        assert len(samples) == int(LOOP_SECONDS * SAMPLE_RATE)
        # The committed WAV is exactly what the generator renders.
        if name == "pulse.wav":
            rendered = render_layer(None, "pulse")
        else:
            biome_key = name.removeprefix("arp_").removesuffix(".wav")
            rendered = render_layer(biome_key, "arp")
        expected = tuple(
            int(max(-1.0, min(1.0, sample)) * 32767)
            for sample in rendered
        )
        assert samples == expected
    assert len(hashes) == len(names)  # every loop sounds different
    assert layer_filename("ember_halls", "arp") == "arp_ember_halls.wav"
    assert layer_filename("ember_halls", "boss") == "boss.wav"
    with pytest.raises(ValueError):
        layer_filename("ember_halls", "kazoo")


# -- playback in the sound bank -----------------------------------------------

COMBAT = MusicState(
    visible_enemies=4, aiming_enemies=2, hp_fraction=0.2
)


def _settle(bank, state, frames=200):
    for _ in range(frames):
        bank.update_music_layers(state, 0.05)


def test_bank_loads_layers_without_touching_the_bed():
    bank = SoundBank()
    assert bank.loaded_music == ["ambient", "boss"]
    assert bank.loaded_layers == sorted(music_filenames())


def test_layers_follow_visible_danger():
    bank = SoundBank()
    _settle(bank, MusicState())
    gains = bank.current_layer_gains
    assert gains["pulse"] == 0.0
    assert gains["arp"] == pytest.approx(layer_gains(MusicState())["arp"])
    _settle(bank, COMBAT)
    targets = layer_gains(COMBAT)
    gains = bank.current_layer_gains
    assert gains["pulse"] == pytest.approx(targets["pulse"])
    assert gains["arp"] == pytest.approx(targets["arp"])
    # Channel volumes are the gains scaled by master x music volume
    # (SDL quantizes channel volumes to 1/128 steps).
    level = bank.volume * bank.music_volume
    pulse_channel = bank._layer_channels["pulse"]
    arp_channel = bank._layer_channels["arp"]
    assert pulse_channel.get_volume() == pytest.approx(
        targets["pulse"] * level, abs=1 / 128
    )
    assert arp_channel.get_volume() == pytest.approx(
        targets["arp"] * level, abs=1 / 128
    )
    assert pulse_channel.get_busy()
    assert arp_channel.get_busy()


def test_layers_revoice_arp_with_the_biome():
    bank = SoundBank()
    _settle(bank, MusicState(biome_key="stone_crypt"), frames=5)
    assert bank.layer_biome == "stone_crypt"
    _settle(bank, MusicState(biome_key="ember_halls"), frames=5)
    assert bank.layer_biome == "ember_halls"
    _settle(bank, MusicState(biome_key="nowhere"), frames=5)
    assert bank.layer_biome == "stone_crypt"  # unknown: crypt voicing


def test_layers_stop_with_music_and_decay_while_disabled():
    bank = SoundBank()
    _settle(bank, COMBAT)
    assert bank.current_layer_gains["pulse"] > 0.5
    bank.set_music_enabled(False)
    assert bank._layers_started is False
    assert not bank._layer_channels["pulse"].get_busy()
    _settle(bank, COMBAT)
    assert bank.current_layer_gains["pulse"] == 0.0
    assert bank._layers_started is False  # never restarts while off


def test_muted_bank_never_starts_layers():
    bank = SoundBank(muted=True)
    _settle(bank, COMBAT)
    assert bank._layers_started is False
    assert not bank._layer_channels["pulse"].get_busy()


def test_bank_without_layer_files_stays_silent_not_broken(tmp_path):
    bank = SoundBank(music_dir=tmp_path)
    assert bank.loaded_layers == []
    assert bank.loaded_music == []
    _settle(bank, COMBAT)  # no crash, nothing to play
    assert bank.current_layer_gains["pulse"] > 0.5  # gains still track


# -- the game's snapshot --------------------------------------------------------


def test_music_state_counts_only_visible_enemies():
    game = Game(seed=42)
    assert game.music_state().calm is False
    # Hide every enemy: nothing visible, nothing counted.
    for enemy in game.enemies:
        game.visible.discard(enemy.position)
    state = game.music_state()
    assert state.visible_enemies == 0
    assert state.boss_visible is False
    # Reveal one enemy and mark it a boss: counted exactly once.
    enemy = game.enemies[0]
    enemy.is_boss = True
    enemy.aiming = True
    game.visible.add(enemy.position)
    state = game.music_state()
    assert state.visible_enemies == 1
    assert state.aiming_enemies == 1
    assert state.boss_visible is True
    assert state.biome_key == game.biome.key
    # Menu and death are calm even with a boss in view.
    game.choosing_difficulty = True
    assert game.music_state().calm is True
    game.choosing_difficulty = False
    game.player.hp = 0
    assert game.music_state().calm is True


class FakeLayerBank:
    def __init__(self):
        self.calls = []

    def update_music_layers(self, state, dt_seconds):
        self.calls.append((state, dt_seconds))


def test_game_feeds_layers_and_tolerates_plain_banks():
    game = Game(seed=42)
    bank = FakeLayerBank()
    game.sounds = bank
    game.update_music_layers(0.033)
    assert len(bank.calls) == 1
    state, dt_seconds = bank.calls[0]
    assert dt_seconds == 0.033
    assert state == game.music_state()

    class NoLayers:
        def play(self, name):
            pass

    game.sounds = NoLayers()
    game.update_music_layers(0.033)  # skipped, no crash
