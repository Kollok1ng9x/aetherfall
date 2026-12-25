"""Sound polish: distinct shrine/boss-seal/low-HP cues and volume.

Pickup and descend already had their own cues; shrines reused the
regen shimmer and the boss ward reused the boss pulse. They now
have dedicated procedural WAVs, and a subtle low-HP warning plays
once per dip into the HP bar's low band. Master/per-cue volume and
mute both gate playback in the bank.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from aetherfall.main import Game
from aetherfall.sound import SOUND_VOLUMES, SoundBank


class FakeSounds:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


class FakeChannel:
    def __init__(self):
        self.volume = None

    def set_volume(self, volume):
        self.volume = volume


class FakeSound:
    def __init__(self):
        self.channel = FakeChannel()
        self.plays = 0
        self.volume = None

    def play(self):
        self.plays += 1
        return self.channel

    def set_volume(self, volume):
        self.volume = volume


def bank_with(name, **kwargs):
    bank = SoundBank(**kwargs)
    sound = FakeSound()
    bank._sounds[name] = sound
    return bank, sound


# -- volume ---------------------------------------------------------------


def test_master_and_per_cue_volume_scale_channel():
    bank, sound = bank_with("low_hp", volume=0.5)
    bank.play("low_hp")
    assert sound.plays == 1
    assert sound.channel.volume == 0.5 * SOUND_VOLUMES["low_hp"]
    assert sound.channel.volume < 0.25  # subtle, not an alarm


def test_unlisted_cue_plays_at_master_volume():
    bank, sound = bank_with("hit", volume=0.7)
    bank.play("hit")
    assert sound.channel.volume == 0.7


def test_volume_clamps_and_zero_is_silence():
    bank, sound = bank_with("hit", volume=5)
    assert bank.volume == 1.0
    assert bank.set_volume(-1) == 0.0
    bank.play("hit")
    assert sound.plays == 0
    assert bank.set_volume("loud") == 1.0  # bogus input: full volume
    bank.play("hit")
    assert sound.plays == 1


def test_mute_still_gates_new_cues():
    bank, sound = bank_with("shrine", muted=True)
    bank.play("shrine")
    assert sound.plays == 0
    bank.set_muted(False)
    bank.play("shrine")
    assert sound.plays == 1


# -- cue wiring -------------------------------------------------------------


def test_boss_seal_cue_when_ward_blocks_descend():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    game.sounds = FakeSounds()
    game.player.position = game.stairs
    game.descend()
    assert game.level == 5
    assert game.sounds.played == ["boss_seal"]


def test_low_hp_warns_once_per_dip_and_rearms_after_heal():
    game = Game(seed=42)
    game.sounds = FakeSounds()
    game.player.hp = 11  # above the 25% band of 40 max
    game._check_low_hp()
    assert game.sounds.played == []
    game.player.hp = 10  # exactly 25%: low band
    game._check_low_hp()
    game._check_low_hp()  # staying low never repeats
    assert game.sounds.played == ["low_hp"]
    game.player.hp = 30  # healed above the band: re-arm
    game._check_low_hp()
    game.player.hp = 5
    game._check_low_hp()
    assert game.sounds.played == ["low_hp", "low_hp"]


def test_low_hp_silent_when_dead_or_muted():
    game = Game(seed=42)
    game.sounds = FakeSounds()
    game.player.hp = 0
    game._check_low_hp()
    assert game.sounds.played == []
    game.player.hp = 5
    game.muted = True
    game._check_low_hp()
    assert game.sounds.played == []


def test_low_hp_fires_after_enemy_phase_damage():
    game = Game(seed=42)
    game.sounds = FakeSounds()
    game.enemies = []
    game.player.hp = 8
    game.wait()  # turn ends, enemy phase runs, warning checks
    assert "low_hp" in game.sounds.played
