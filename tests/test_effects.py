"""Headless tests for hit-stop + effects intensity.

Presentation only: the intensity setting (0/50/100, F4 /
``--effects-intensity``, persisted in the settings file) scales
the board shake, hit flash, and hit-stop freeze; reduced motion
overrides it to 0. Hit-stop freezes only the animation clock for
40-70ms on impactful hits — input, turns, seeds, and saves are
asserted untouched.
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.effects import (
    HITSTOP_MAX_MS,
    HITSTOP_MIN_MS,
    HITSTOP_TOTAL_CAP_MS,
    HitStopClock,
    cycle_effects_intensity,
    effective_intensity,
    hitstop_duration_ms,
    normalize_effects_intensity,
    scale_flash,
    scale_shake,
)
from aetherfall.core.palette import (
    load_effects_intensity_preference,
    load_palette_preference,
    save_effects_intensity_preference,
    save_palette_preference,
)
from aetherfall.core.visuals import VisualEffects
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    parse_cli_args,
)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def fighter(name="Goblin", position=(3, 2), hp=20):
    return Fighter(
        name=name, hp=hp, max_hp=hp, attack=5, defense=0, speed=10,
        color=(0, 200, 0), position=position,
    )


# -- intensity setting math -------------------------------------------


def test_normalize_snaps_and_defaults():
    assert normalize_effects_intensity(0) == 0
    assert normalize_effects_intensity(50) == 50
    assert normalize_effects_intensity(100) == 100
    assert normalize_effects_intensity(24) == 0
    assert normalize_effects_intensity(25) == 50  # ties round up
    assert normalize_effects_intensity(80) == 100
    assert normalize_effects_intensity(10_000) == 100
    for junk in (None, "50", True, [50], object()):
        assert normalize_effects_intensity(junk) == 100


def test_cycle_steps_down_then_wraps():
    assert cycle_effects_intensity(100) == 50
    assert cycle_effects_intensity(50) == 0
    assert cycle_effects_intensity(0) == 100


def test_reduced_motion_overrides_intensity_to_zero():
    assert effective_intensity(100) == 100
    assert effective_intensity(100, reduced_motion=True) == 0
    assert effective_intensity(50, reduced_motion=True) == 0


def test_intensity_zero_means_no_shake_no_flash():
    assert scale_shake((3, -2), 0) == (0, 0)
    assert scale_shake((3, -2), 100, reduced_motion=True) == (0, 0)
    assert scale_flash(1.0, 0) == 0.0
    assert scale_flash(1.0, 100, reduced_motion=True) == 0.0
    assert scale_shake((3, -2), 100) == (3, -2)
    assert scale_flash(0.8, 100) == pytest.approx(0.8)
    half_shake = scale_shake((3, -2), 50)
    assert half_shake == (2, -1)  # halved, rounded
    assert scale_flash(0.8, 50) == pytest.approx(0.4)
    assert scale_flash(2.0, 100) == 1.0  # clamped


# -- hit-stop duration -------------------------------------------------


def test_hitstop_only_on_impactful_hits():
    assert hitstop_duration_ms(0) == 0
    assert hitstop_duration_ms(4) == 0  # chip damage: no freeze
    assert hitstop_duration_ms(5) == HITSTOP_MIN_MS
    assert hitstop_duration_ms(10) == HITSTOP_MIN_MS + 15
    assert hitstop_duration_ms(999) == HITSTOP_MAX_MS
    # A killing blow always stops time, even a small one.
    assert hitstop_duration_ms(1, killed=True) == HITSTOP_MAX_MS
    assert hitstop_duration_ms(0, killed=True) == 0


def test_hitstop_scales_with_intensity_and_reduced_motion():
    full = hitstop_duration_ms(10, intensity=100)
    assert hitstop_duration_ms(10, intensity=50) == round(full / 2)
    assert hitstop_duration_ms(10, intensity=0) == 0
    assert hitstop_duration_ms(10, reduced_motion=True) == 0
    assert (
        hitstop_duration_ms(999, killed=True, intensity=50)
        == HITSTOP_MAX_MS // 2
    )


# -- hit-stop clock ----------------------------------------------------


def test_clock_freezes_then_resumes_without_jump():
    clock = HitStopClock()
    assert clock.animation_ms(1000) == 1000
    assert clock.trigger(1000, 60)
    assert clock.frozen
    # Animation time holds still while real time flows.
    assert clock.animation_ms(1030) == 1000
    assert clock.animation_ms(1059) == 1000
    # At expiry it resumes from the frozen value, lagging by 60.
    assert clock.animation_ms(1060) == 1000
    assert not clock.frozen
    assert clock.animation_ms(1100) == 1040
    assert clock.animation_ms(2000) == 1940


def test_clock_timers_expire_and_retrigger_is_capped():
    clock = HitStopClock()
    assert not clock.trigger(0, 0)
    assert not clock.trigger(0, -10)
    assert clock.animation_ms(0) == 0
    assert clock.trigger(0, HITSTOP_MAX_MS)
    # A second hit mid-freeze extends, but the total freeze is
    # capped so chained hits cannot lock the animation.
    assert clock.trigger(50, HITSTOP_MAX_MS)
    assert clock.animation_ms(HITSTOP_TOTAL_CAP_MS - 1) == 0
    assert clock.animation_ms(HITSTOP_TOTAL_CAP_MS) == 0
    assert clock.animation_ms(HITSTOP_TOTAL_CAP_MS + 10) == 10


def test_clock_disable_mid_freeze_settles_without_jump():
    clock = HitStopClock()
    clock.trigger(1000, 70)
    assert clock.animation_ms(1010) == 1000
    # Intensity cycled to 0 mid-freeze: continue from frozen value.
    assert clock.animation_ms(1020, enabled=False) == 1000
    assert clock.animation_ms(1100, enabled=False) == 1080


def test_clock_backwards_real_time_resets():
    clock = HitStopClock()
    clock.trigger(5000, 70)
    assert clock.animation_ms(5010) == 5000
    assert clock.animation_ms(100) == 100  # new session clock
    assert clock.animation_ms(200) == 200


# -- observer integration ----------------------------------------------


def test_observe_reports_impacts_and_intensity_scales_effects():
    effects = VisualEffects()
    hero = fighter("Hero", position=(2, 2), hp=40)
    goblin = fighter()
    entries = [(hero, True, True), (goblin, False, True)]
    assert effects.observe(entries, 0) == []  # baselines only
    goblin.hp -= 6
    hero.hp -= 8
    impacts = effects.observe(entries, 100)
    assert sorted(impacts) == [(6, False, False), (8, True, False)]
    # Flash scales with intensity; 0 (or reduced) means none.
    _, flash_full = effects.fighter_offset(goblin, 120, intensity=100)
    _, flash_half = effects.fighter_offset(goblin, 120, intensity=50)
    _, flash_zero = effects.fighter_offset(goblin, 120, intensity=0)
    _, flash_reduced = effects.fighter_offset(
        goblin, 120, intensity=100, reduced_motion=True
    )
    assert flash_full > 0
    assert flash_half == pytest.approx(flash_full / 2)
    assert flash_zero == 0 and flash_reduced == 0
    # Shake likewise: some frame in the window shakes at full,
    # never at zero intensity or under reduced motion.
    shakes = [
        effects.screen_shake(t, intensity=100) for t in range(100, 280, 7)
    ]
    assert any(shake != (0, 0) for shake in shakes)
    for t in range(100, 280, 7):
        assert effects.screen_shake(t, intensity=0) == (0, 0)
        assert effects.screen_shake(t, reduced_motion=True) == (0, 0)
    # A killing blow is reported as killed; unseen hits are not.
    goblin.hp = 0
    assert effects.observe(entries, 1000) == [(14, False, True)]
    hero.hp -= 5
    unseen = [(hero, True, False), (goblin, False, False)]
    assert effects.observe(unseen, 2000) == []


# -- settings persistence ----------------------------------------------


def test_intensity_preference_roundtrip_and_corrupt(tmp_path):
    path = tmp_path / "settings.json"
    assert load_effects_intensity_preference(path) == 100  # missing
    assert save_effects_intensity_preference(50, path)
    assert load_effects_intensity_preference(path) == 50
    # Other preferences sharing the file are preserved.
    assert save_palette_preference("colorblind", path)
    assert load_effects_intensity_preference(path) == 50
    assert load_palette_preference(path) == "colorblind"
    path.write_text("{not json", encoding="utf-8")
    assert load_effects_intensity_preference(path) == 100
    path.write_text(
        json.dumps({"effects_intensity": "loud"}), encoding="utf-8"
    )
    assert load_effects_intensity_preference(path) == 100
    path.write_text(
        json.dumps({"effects_intensity": 0}), encoding="utf-8"
    )
    assert load_effects_intensity_preference(path) == 0


# -- game wiring --------------------------------------------------------


def test_game_cycles_intensity_free_and_persisted(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=1234, palette_path=path)
    assert game.effects_intensity == 100
    turn = game.turn_count
    assert game.cycle_effects_intensity() == 50
    assert load_effects_intensity_preference(path) == 50
    assert game.cycle_effects_intensity() == 0
    assert game.cycle_effects_intensity() == 100
    assert game.turn_count == turn  # free action, never a turn
    assert any("Effects intensity" in line for line in game.log)


def test_f4_cycles_on_menu_and_in_game():
    assert DEFAULT_KEYBINDINGS["effects_intensity"] == (pygame.K_F4,)
    menu = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_F4, menu)
    assert menu.effects_intensity == 50
    assert menu.choosing_difficulty  # still on the menu
    game = Game(seed=1234)
    handle_key(pygame.K_F4, game)
    assert game.effects_intensity == 50
    handle_key(pygame.K_F4, game)
    assert game.effects_intensity == 0


def test_cli_effects_intensity():
    assert parse_cli_args([]).effects_intensity is None
    assert parse_cli_args(["--effects-intensity", "0"]).effects_intensity == 0
    assert (
        parse_cli_args(["--effects-intensity", "50"]).effects_intensity
        == 50
    )
    with pytest.raises(SystemExit):
        parse_cli_args(["--effects-intensity", "75"])


def test_draw_hitstop_freezes_animation_not_input(screen, font):
    game = Game(seed=1234)
    draw(screen, game, font, now_ms=1000)  # baselines
    assert not game.hit_stop.frozen
    # An impactful visible hit freezes the animation clock.
    enemy = game.enemies[0]
    game.visible.add(enemy.position)
    draw(screen, game, font, now_ms=1100)  # enemy baseline, visible
    enemy.hp -= 8
    draw(screen, game, font, now_ms=1200)
    assert game.hit_stop.frozen
    frozen_at = game.hit_stop.animation_ms(1200)
    assert game.hit_stop.animation_ms(1230) == frozen_at
    # Input during the freeze acts immediately (free toggle here,
    # and a move would too): nothing waits on the clock.
    handle_key(pygame.K_F4, game)
    assert game.effects_intensity == 50
    # After the freeze window the clock runs again, lagging behind.
    draw(screen, game, font, now_ms=2000)
    assert not game.hit_stop.frozen
    assert game.hit_stop.animation_ms(2000) < 2000


def test_draw_no_hitstop_at_zero_intensity_or_reduced(screen, font):
    for kwargs in ({"effects_intensity": 0}, {"reduced_motion": True}):
        game = Game(seed=1234, **kwargs)
        draw(screen, game, font, now_ms=1000)
        enemy = game.enemies[0]
        game.visible.add(enemy.position)
        draw(screen, game, font, now_ms=1100)
        enemy.hp -= 20
        draw(screen, game, font, now_ms=1200)
        assert not game.hit_stop.frozen
        assert game.hit_stop.animation_ms(1200) == 1200
