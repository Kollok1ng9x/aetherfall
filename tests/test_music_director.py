"""Dynamic music, second layer: engagement hold and the toggle.

The base system (bed crossfade, pulse/arp layers, the pure
intensity model) is covered by tests/test_music.py and
tests/test_dynamic_music.py. This file covers what this wave
added: a boss *fight* counting as combat for its whole length
(``MusicState.boss_engaged``), the ``IntensityDirector``
hysteresis that holds the combat level through a few quiet
seconds so the score cannot flap with the field of view, and
the player's dynamic-music preference (settings file, Game
toggle, CLI) that pins the layers to their calm mix when off.
"""

import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.music import (
    ENGAGEMENT_HOLD_SECONDS,
    IntensityDirector,
    MusicState,
    intensity,
    is_engaged,
    layer_gains,
)
from aetherfall.core.palette import (
    load_dynamic_music_preference,
    load_music_preference,
    save_dynamic_music_preference,
)
from aetherfall.main import Game, parse_cli_args
from aetherfall.sound import SoundBank

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((320, 240))
    yield


COMBAT = MusicState(visible_enemies=3, aiming_enemies=1)
QUIET = MusicState()


# -- boss fights are combat ---------------------------------------------------


def test_boss_engaged_is_combat_even_out_of_view():
    # No foe on screen, but a joined boss fight still floors the
    # intensity at the boss level.
    state = MusicState(boss_engaged=True)
    assert intensity(state) >= 0.78
    assert is_engaged(state)
    gains = layer_gains(state)
    assert gains["pulse"] > 0.5
    assert gains["arp"] > 0.5
    # ...but the boss *layer* stays sight-keyed: the drone never
    # sounds for a boss that is not on screen right now.
    assert gains["boss"] == 0.0
    assert layer_gains(MusicState(boss_visible=True))["boss"] > 0.0


def test_engagement_definition():
    assert not is_engaged(MusicState())
    assert is_engaged(MusicState(visible_enemies=1))
    assert is_engaged(MusicState(boss_visible=True))
    assert is_engaged(MusicState(boss_engaged=True))
    # Calm never engages, whatever the floor holds.
    assert not is_engaged(MusicState(calm=True, visible_enemies=5))


# -- the director's hysteresis --------------------------------------------------


def test_director_passes_engagement_through_untouched():
    director = IntensityDirector()
    assert director.update(COMBAT, 0.05) == COMBAT
    assert director.holding  # latched for the coming quiet
    assert director.update(QUIET, 0.05).visible_enemies == 3


def test_director_holds_then_releases_after_the_hold():
    assert ENGAGEMENT_HOLD_SECONDS == 4.0
    director = IntensityDirector()
    director.update(COMBAT, 0.05)
    # 3.9 quiet seconds in, the fight still reads as combat...
    held = director.update(QUIET, 3.9)
    assert held.visible_enemies == 3
    assert held.aiming_enemies == 1
    assert director.holding
    # ...and once the full hold has elapsed, the score may calm.
    released = director.update(QUIET, 0.2)
    assert released == QUIET
    assert not director.holding


def test_director_never_flaps_on_a_blinking_enemy():
    director = IntensityDirector()
    # An enemy ducking around a corner twice a second for ten
    # seconds: the effective snapshot never drops to quiet.
    for _ in range(20):
        assert director.update(COMBAT, 0.25).visible_enemies == 3
        assert director.update(QUIET, 0.25).visible_enemies == 3


def test_director_calm_clears_the_latch_at_once():
    director = IntensityDirector()
    director.update(COMBAT, 0.05)
    # Death/menu: calm immediately, and no combat holdover after.
    assert director.update(MusicState(calm=True), 0.05).calm
    assert not director.holding
    assert director.update(QUIET, 0.05) == QUIET


def test_director_hold_keeps_biome_and_hp_live():
    director = IntensityDirector()
    director.update(
        MusicState(
            biome_key="stone_crypt", visible_enemies=2, hp_fraction=0.9
        ),
        0.05,
    )
    held = director.update(
        MusicState(biome_key="ember_halls", hp_fraction=0.3), 1.0
    )
    assert held.biome_key == "ember_halls"  # re-voice follows now
    assert held.hp_fraction == 0.3  # HP is live, not held
    assert held.visible_enemies == 2  # danger is what is held


def test_director_hold_never_fakes_a_visible_boss():
    director = IntensityDirector()
    director.update(MusicState(boss_visible=True), 0.05)
    held = director.update(QUIET, 1.0)
    # Intensity persists through the held enemy count, but the
    # boss layer's sight rule is not overridden by the hold.
    assert held.boss_visible is False
    assert layer_gains(held)["boss"] == 0.0


def test_director_ignores_junk_dt_and_resets():
    director = IntensityDirector()
    director.update(COMBAT, 0.05)
    assert director.update(QUIET, float("nan")).visible_enemies == 3
    assert director.update(QUIET, -1.0).visible_enemies == 3
    assert director.update(QUIET, "soon").visible_enemies == 3
    director.reset()
    assert not director.holding
    assert director.update(QUIET, 0.05) == QUIET


# -- the bank obeys the hold ----------------------------------------------------


def _settle(bank, state, seconds, step=0.05):
    for _ in range(int(seconds / step)):
        bank.update_music_layers(state, step)


def test_bank_layers_hold_combat_through_a_quiet_gap():
    bank = SoundBank()
    _settle(bank, COMBAT, 10)
    combat_pulse = bank.current_layer_gains["pulse"]
    assert combat_pulse > 0.5
    # Two quiet seconds (inside the 4s hold): gains do not move.
    _settle(bank, QUIET, 2)
    assert bank.current_layer_gains["pulse"] == pytest.approx(
        combat_pulse
    )
    # Past the hold, the usual smoothing settles the layers calm.
    _settle(bank, QUIET, 8)
    assert bank.current_layer_gains["pulse"] == pytest.approx(0.0)
    assert bank.current_layer_gains["arp"] == pytest.approx(
        layer_gains(QUIET)["arp"]
    )


def test_bank_layers_follow_a_boss_fight_out_of_view():
    bank = SoundBank()
    _settle(bank, MusicState(boss_engaged=True), 10)
    gains = bank.current_layer_gains
    assert gains["pulse"] > 0.5
    assert gains["arp"] > 0.5


# -- the game's snapshot ---------------------------------------------------------


def test_music_state_reports_a_joined_boss_fight():
    game = Game(seed=42)
    for enemy in game.enemies:
        game.visible.discard(enemy.position)
    assert game.music_state().boss_engaged is False
    boss = game.enemies[0]
    boss.is_boss = True
    game.visible.add(boss.position)
    # Meeting the boss latches the fight (the bed's rule too).
    assert game.desired_music_track() == "boss"
    # The boss steps out of view: no longer visible, still engaged.
    game.visible.discard(boss.position)
    state = game.music_state()
    assert state.boss_visible is False
    assert state.boss_engaged is True
    # The boss falls: the fight is over.
    boss.hp = 0
    assert game.music_state().boss_engaged is False


# -- the dynamic-music preference -------------------------------------------------


def test_dynamic_music_preference_defaults_on_and_round_trips(tmp_path):
    path = tmp_path / "settings.json"
    assert load_dynamic_music_preference(path) is True  # missing: on
    assert save_dynamic_music_preference(False, path) is True
    assert load_dynamic_music_preference(path) is False
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["dynamic_music"] is False
    assert load_music_preference(path) is True  # neighbour preserved
    for text in ("{not json", "[]", '{"dynamic_music": "off"}', ""):
        path.write_text(text, encoding="utf-8")
        assert load_dynamic_music_preference(path) is True


class FakeLayerBank:
    def __init__(self):
        self.calls = []

    def play(self, name):
        pass

    def update_music_layers(self, state, dt_seconds):
        self.calls.append(state)


def test_toggle_dynamic_music_is_free_and_persists(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=42, palette_path=path)
    assert game.dynamic_music is True
    turns = game.turn_count
    assert game.toggle_dynamic_music() is False
    assert "Dynamic music: off" in game.log[-1]
    assert load_dynamic_music_preference(path) is False
    assert game.turn_count == turns  # free action
    assert "dynamic_music" not in game.to_save_data()  # preference
    assert game.toggle_dynamic_music() is True
    assert load_dynamic_music_preference(path) is True


def test_dynamic_music_off_feeds_the_bank_a_calm_snapshot():
    game = Game(seed=42, dynamic_music=False)
    bank = FakeLayerBank()
    game.sounds = bank
    game.update_music_layers(0.033)
    (state,) = bank.calls
    assert state.calm is True
    assert state.biome_key == game.music_state().biome_key
    # With the preference on, the live snapshot passes through.
    game = Game(seed=42)
    bank = FakeLayerBank()
    game.sounds = bank
    game.update_music_layers(0.033)
    assert bank.calls[0] == game.music_state()


def test_dynamic_music_off_keeps_a_real_bank_calm_in_combat():
    game = Game(seed=42, dynamic_music=False)
    bank = SoundBank()
    game.sounds = bank
    for _ in range(200):
        game.update_music_layers(0.05)
        # Force a fight the layers would normally answer.
        game.visible.update(
            enemy.position for enemy in game.enemies[:3]
        )
    gains = bank.current_layer_gains
    assert gains["pulse"] == 0.0
    assert gains["arp"] == pytest.approx(layer_gains(MusicState())["arp"])


def test_settings_screen_lists_dynamic_music(tmp_path):
    game = Game(seed=42, palette_path=tmp_path / "settings.json")
    lines = game.settings_lines()
    assert any(
        line.startswith("Dynamic music") and "on" in line
        for line in lines
    )
    game.toggle_dynamic_music()
    assert any(
        line.startswith("Dynamic music") and "off" in line
        for line in game.settings_lines()
    )


def test_cli_dynamic_music_flags():
    assert parse_cli_args([]).dynamic_music is None
    assert parse_cli_args(["--dynamic-music"]).dynamic_music is True
    assert parse_cli_args(["--no-dynamic-music"]).dynamic_music is False
