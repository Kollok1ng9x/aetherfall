"""Procedural sound expansion: enemy voices, boss roars, biome
footsteps, and UI clicks.

Every enemy type in data/enemies.json has a distinct quiet voice,
each boss a longer arrival roar, footsteps change timbre per
biome, and menu/overlay actions click/confirm/cancel. Frequent
cues are volume-capped in the generator, scaled down per cue, and
rate-limited in the bank so a pack acting in one phase cannot
stack identical samples. Mute gates everything, as before.
"""

import hashlib
import importlib.util
import json
import os
import struct
import wave
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from aetherfall.core.biomes import BIOMES
from aetherfall.core.combat import Fighter
from aetherfall.main import Game
from aetherfall.sound import (
    BOSS_ROAR_CUES,
    ENEMY_VOICE_CUES,
    FOOTSTEP_CUES,
    SOUND_NAMES,
    SOUND_VOLUMES,
    UI_CUES,
    SoundBank,
    boss_roar_cue,
    enemy_voice_cue,
    footstep_cue,
)

ROOT = Path(__file__).resolve().parents[1]
SFX_DIR = ROOT / "assets" / "sfx"
NEW_CUES = (
    tuple(ENEMY_VOICE_CUES.values())
    + tuple(BOSS_ROAR_CUES.values())
    + tuple(FOOTSTEP_CUES.values())
    + UI_CUES
)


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

    def play(self):
        self.plays += 1
        return self.channel


def wav_stats(name):
    with wave.open(str(SFX_DIR / f"{name}.wav"), "rb") as wav:
        frames = wav.readframes(wav.getnframes())
        rate = wav.getframerate()
    samples = struct.unpack(f"<{len(frames) // 2}h", frames)
    peak = max(abs(sample) for sample in samples) / 32767
    return peak, len(samples) / rate


# -- catalog ---------------------------------------------------------------


def test_every_enemy_type_has_a_distinct_voice():
    enemies = json.loads((ROOT / "data" / "enemies.json").read_text())
    assert set(ENEMY_VOICE_CUES) == set(enemies)
    assert len(set(ENEMY_VOICE_CUES.values())) == len(enemies)
    bosses = {key for key, data in enemies.items() if data.get("boss")}
    assert set(BOSS_ROAR_CUES) == bosses
    assert len(set(BOSS_ROAR_CUES.values())) == len(bosses)


def test_every_biome_has_a_distinct_footstep():
    assert set(FOOTSTEP_CUES) == {biome.key for biome in BIOMES}
    assert len(set(FOOTSTEP_CUES.values())) == len(BIOMES)


def test_new_cues_registered_unique_and_quiet():
    assert len(SOUND_NAMES) == len(set(SOUND_NAMES))
    assert set(NEW_CUES) <= set(SOUND_NAMES)
    for cue in NEW_CUES:
        assert 0 < SOUND_VOLUMES[cue] <= 0.8
    for cue in FOOTSTEP_CUES.values():
        assert SOUND_VOLUMES[cue] <= 0.25  # heard every move: keep soft
    for cue in UI_CUES:
        assert SOUND_VOLUMES[cue] <= 0.45


def test_cue_lookup_helpers():
    assert enemy_voice_cue("slime") == "voice_slime"
    assert enemy_voice_cue("modded_thing") is None
    assert boss_roar_cue("pyre_tyrant") == "roar_pyre_tyrant"
    assert boss_roar_cue("slime") is None
    assert footstep_cue("frost_vault") == "step_frost_vault"
    assert footstep_cue("unknown_biome") == "step_stone_crypt"


def test_generator_regenerates_exactly_the_bank_catalog():
    spec = importlib.util.spec_from_file_location(
        "generate_sfx", ROOT / "tools" / "generate_sfx.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert set(module.SOUNDS) == set(SOUND_NAMES)


# -- generated audio: distinct, short, volume-safe --------------------------


def test_new_wavs_are_distinct_and_peak_capped():
    hashes = {
        hashlib.sha256((SFX_DIR / f"{cue}.wav").read_bytes()).hexdigest()
        for cue in NEW_CUES
    }
    assert len(hashes) == len(NEW_CUES)  # no two cues share audio
    for cue in NEW_CUES:
        peak, _duration = wav_stats(cue)
        assert 0.05 < peak <= 0.65, cue  # audible but never hot


def test_new_wav_durations_fit_their_role():
    for cue in FOOTSTEP_CUES.values():
        assert wav_stats(cue)[1] < 0.25, cue
    for cue in UI_CUES:
        assert wav_stats(cue)[1] < 0.25, cue
    for cue in ENEMY_VOICE_CUES.values():
        assert wav_stats(cue)[1] < 0.5, cue
    for cue in BOSS_ROAR_CUES.values():
        assert 0.7 < wav_stats(cue)[1] < 1.1, cue  # a roar, not a chirp


# -- bank: rate limiting, volume, mute ---------------------------------------


def bank_with(names, **kwargs):
    bank = SoundBank(**kwargs)
    sounds = {}
    for name in names:
        sounds[name] = FakeSound()
        bank._sounds[name] = sounds[name]
    return bank, sounds


def test_same_voice_rate_limited_within_one_phase():
    now = [100.0]
    bank, sounds = bank_with(
        ["voice_goblin_skirmisher", "voice_slime", "hit"],
        clock=lambda: now[0],
    )
    bank.play("voice_goblin_skirmisher")
    bank.play("voice_goblin_skirmisher")  # pack-mate, same frame
    bank.play("voice_slime")  # a different voice still layers
    bank.play("hit")
    bank.play("hit")  # base combat cues are not rate-limited
    assert sounds["voice_goblin_skirmisher"].plays == 1
    assert sounds["voice_slime"].plays == 1
    assert sounds["hit"].plays == 2
    now[0] += 0.2  # next turn: the goblin may speak again
    bank.play("voice_goblin_skirmisher")
    assert sounds["voice_goblin_skirmisher"].plays == 2


def test_frequent_cues_scale_down_and_mute_gates():
    bank, sounds = bank_with(
        ["step_frost_vault", "ui_click", "roar_pyre_tyrant"], volume=0.5
    )
    bank.play("step_frost_vault")
    assert sounds["step_frost_vault"].channel.volume == 0.5 * 0.22
    bank.set_muted(True)
    bank.play("ui_click")
    bank.play("roar_pyre_tyrant")
    assert sounds["ui_click"].plays == 0
    assert sounds["roar_pyre_tyrant"].plays == 0


# -- wiring -------------------------------------------------------------------


def walkable_neighbor(game):
    x, y = game.player.position
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        target = (x + dx, y + dy)
        if game.grid[target[1]][target[0]] != "#" and (
            game.enemy_at(target) is None
        ):
            return dx, dy
    raise AssertionError("no walkable neighbor")


def test_footstep_matches_biome_and_wall_bump_is_silent():
    game = Game(seed=42)
    game.enemies = []
    game.sounds = FakeSounds()
    dx, dy = walkable_neighbor(game)
    game.player_move(dx, dy)
    assert game.sounds.played[0] == "step_stone_crypt"  # level 1
    game.level = 7  # Frost Vault band; grid itself is unchanged
    game.sounds.played.clear()
    dx, dy = walkable_neighbor(game)
    game.player_move(dx, dy)
    assert game.sounds.played[0] == "step_frost_vault"
    game.sounds.played.clear()
    game.player.position = (1, 1)
    game.player_move(-1, 0)  # border wall: no turn, no step
    assert game.sounds.played == []


def test_visible_enemy_voice_on_melee_attack():
    game = Game(seed=42)
    x, y = game.player.position
    goblin = Fighter(
        name="Goblin Skirmisher", hp=10, max_hp=10, attack=4,
        defense=0, speed=12, position=(x + 1, y),
        key="goblin_skirmisher",
    )
    game.enemies = [goblin]
    game._update_fov()
    game.sounds = FakeSounds()
    game.wait()
    assert "voice_goblin_skirmisher" in game.sounds.played
    assert game.sounds.played.index(
        "voice_goblin_skirmisher"
    ) < game.sounds.played.index("player_hurt")


def test_voice_never_reveals_unseen_or_unknown_enemy():
    game = Game(seed=42)
    game.sounds = FakeSounds()
    far = Fighter(
        name="Cave Bat", hp=6, max_hp=6, attack=3, defense=0,
        speed=16, position=(0, 0), key="cave_bat",
    )
    game._play_enemy_voice(far)  # in the border wall: not visible
    unknown = Fighter(
        name="Mod Thing", hp=6, max_hp=6, attack=3, defense=0,
        speed=16, position=game.player.position, key="mod_thing",
    )
    game._play_enemy_voice(unknown)
    assert game.sounds.played == []


def test_boss_roars_on_arrival_per_boss():
    game = Game(seed=42)
    game.sounds = FakeSounds()
    game.level = 4
    game._generate_level()
    game.player.position = game.stairs
    game.descend()  # level 5: Aether Warden
    assert "roar_aether_warden" in game.sounds.played
    game.sounds.played.clear()
    game.level = 9
    game._generate_level()
    game.player.position = game.stairs
    game.descend()  # level 10: Pyre Tyrant
    assert "roar_pyre_tyrant" in game.sounds.played


def test_ui_click_confirm_cancel():
    game = Game(seed=42, choosing_difficulty=True)
    game.sounds = FakeSounds()
    assert game.choose_hero_class("warden")
    assert game.toggle_overlay("help") == "help"
    assert game.toggle_overlay("help") is None
    assert game.close_overlay() is False  # nothing open: silent
    assert game.choose_difficulty("normal")
    assert game.sounds.played == [
        "ui_click",
        "ui_click",
        "ui_cancel",
        "ui_confirm",
    ]


def test_muted_game_plays_no_new_cues():
    game = Game(seed=42, muted=True)
    game.enemies = []
    game.sounds = FakeSounds()
    dx, dy = walkable_neighbor(game)
    game.player_move(dx, dy)
    game.toggle_overlay("inventory")
    assert game.sounds.played == []
