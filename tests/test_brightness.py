"""Brightness/gamma setting: levels, ambient floor, persistence.

Presentation only: cycling is a free action, saves/seeds/rules are
untouched, and the minimum ambient floor keeps visible threats at
or above the torch-edge readability guarantee at every level.
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.brightness import (
    BRIGHTNESS_LEVELS,
    MAX_BRIGHTNESS,
    MIN_AMBIENT,
    apply_brightness,
    brightness_factor,
    next_brightness,
    normalize_brightness,
    vignette_strength,
)
from aetherfall.core.palette import (
    load_brightness_preference,
    load_lighting_preference,
    save_brightness_preference,
    save_lighting_preference,
)
from aetherfall.core.visuals import TORCH_EDGE_BRIGHTNESS, torch_brightness
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
from aetherfall.main import Game, handle_key, parse_cli_args


def test_levels_cycle_and_normalize():
    assert BRIGHTNESS_LEVELS == ("dim", "normal", "bright", "vivid")
    seen = []
    level = "dim"
    for _ in range(4):
        seen.append(level)
        level = next_brightness(level)
    assert seen == list(BRIGHTNESS_LEVELS)
    assert level == "dim"  # wraps
    assert normalize_brightness("bogus") == "normal"
    assert normalize_brightness(None) == "normal"
    assert brightness_factor("normal") == 1.0
    factors = [brightness_factor(name) for name in BRIGHTNESS_LEVELS]
    assert factors == sorted(factors)


def test_ambient_floor_and_cap():
    # Dimming never drops a visible tile below the floor.
    assert apply_brightness(0.68, "dim") == MIN_AMBIENT
    assert apply_brightness(0.1, "dim") == MIN_AMBIENT
    assert MIN_AMBIENT == TORCH_EDGE_BRIGHTNESS
    # Vivid lifts but is capped against blow-out.
    assert apply_brightness(1.25, "vivid") > 1.25
    assert apply_brightness(10.0, "vivid") == MAX_BRIGHTNESS
    # Normal is identity inside the bounds.
    assert apply_brightness(1.0, "normal") == 1.0


def test_torch_brightness_respects_floor_at_every_level():
    for level in BRIGHTNESS_LEVELS:
        for distance in (0, 2, 4, 8, 100):
            for now in (None, 0, 12345):
                value = torch_brightness(
                    distance, now_ms=now, brightness_level=level
                )
                assert value >= MIN_AMBIENT
                assert value <= MAX_BRIGHTNESS
    # Brighter level, brighter pool; edge stays floored when dim.
    assert torch_brightness(0, brightness_level="vivid") > torch_brightness(0)
    assert torch_brightness(100, brightness_level="dim") == MIN_AMBIENT
    # Default unchanged from the pre-setting falloff.
    assert torch_brightness(0) == pytest.approx(1.25)
    assert torch_brightness(8) == pytest.approx(0.68)


def test_vignette_strength_inverse():
    assert vignette_strength("normal") == 1.0
    assert vignette_strength("vivid") < 1.0
    assert vignette_strength("dim") > 1.0


def test_preference_round_trip_and_corrupt(tmp_path):
    path = tmp_path / "settings.json"
    assert load_brightness_preference(path) == "normal"  # missing
    assert save_brightness_preference("bright", path)
    assert load_brightness_preference(path) == "bright"
    # Additive: other settings keys survive.
    assert save_lighting_preference(False, path)
    assert load_brightness_preference(path) == "bright"
    assert load_lighting_preference(path) is False
    data = json.loads(path.read_text())
    assert data["brightness"] == "bright"
    # Corrupt / unknown values mean normal, never a crash.
    path.write_text("{nope")
    assert load_brightness_preference(path) == "normal"
    assert save_brightness_preference("bogus", path)
    assert load_brightness_preference(path) == "normal"


def test_f6_cycles_free_and_persists(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=1234, palette_path=path)
    assert game.brightness == "normal"
    turns = game.turn_count
    handle_key(pygame.K_F6, game)
    assert game.brightness == "bright"
    assert game.turn_count == turns  # free action
    assert load_brightness_preference(path) == "bright"
    # Menu fixed key works too.
    menu = Game(seed=1234, palette_path=path, choosing_difficulty=True)
    menu.brightness = "bright"
    handle_key(pygame.K_F6, menu)
    assert menu.brightness == "vivid"
    assert menu.choosing_difficulty  # menu stays open
    assert DEFAULT_KEYBINDINGS["brightness"] == (pygame.K_F6,)


def test_cli_flag():
    assert parse_cli_args(["--brightness", "vivid"]).brightness == "vivid"
    assert parse_cli_args([]).brightness is None
    with pytest.raises(SystemExit):
        parse_cli_args(["--brightness", "bogus"])
