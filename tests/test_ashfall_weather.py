"""Headless tests for the Ashfall mote layer (Ember Halls).

The Ashfall is a second weather layer over the Ember Halls' ash
fall: slow warm-grey motes drifting mostly sideways, appended
after the flakes in ``core/weather.py``. Presentation only, like
all weather here — there are no gameplay effects for any weather
kind in this codebase, and the Ashfall invents none. These tests
pin the binding (Ember Halls key only, so the Pyreheart endgame
return shares it), the mote look and drift, the renderer in both
modes/palettes, and — against hashes captured from the
pre-Ashfall code — that every other biome's marks are
byte-identical and the flakes themselves are an untouched prefix.
Weather is derived from the biome key alone, so saves carry no
weather field; a round-trip test pins that too.
"""

from __future__ import annotations

import hashlib
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.lore import lore_text
from aetherfall.core.weather import (
    ASHFALL_BIOME_KEY,
    ASHFALL_COUNT,
    MAX_ALPHA,
    weather_marks,
)
from aetherfall.main import Game
from aetherfall.weather_render import draw_weather, weather_color

HERO = (22, 14)
OTHER_BIOMES = (
    "stone_crypt", "mossy_depths", "frost_vault",
    "aether_deep", "verdant_deep",
)

# weather_marks() output hashes captured from the code BEFORE
# the Ashfall layer existed (hero (22, 14), default settings).
# Non-Ember biomes must still match exactly; for the Ember
# Halls the hash covers the pre-existing flake prefix only.
_BASELINE = {
    ("stone_crypt", 0): (0, "2e38e77b22c314a4"),
    ("stone_crypt", 1500): (0, "2e38e77b22c314a4"),
    ("stone_crypt", 5000): (0, "2e38e77b22c314a4"),
    ("stone_crypt", 12345): (0, "2e38e77b22c314a4"),
    ("mossy_depths", 0): (27, "2ccab5c26495b8c5"),
    ("mossy_depths", 1500): (28, "2ccdba61d56daba4"),
    ("mossy_depths", 5000): (27, "f40c31b7f88c46b9"),
    ("mossy_depths", 12345): (26, "18b5993859f05d83"),
    ("ember_halls", 0): (30, "2e815fd7013b4ac2"),
    ("ember_halls", 1500): (30, "e0c64292dc2a3547"),
    ("ember_halls", 5000): (30, "00308c6093d0e38a"),
    ("ember_halls", 12345): (30, "b904f4f6f2af2fbd"),
    ("frost_vault", 0): (10, "7308de95400f9617"),
    ("frost_vault", 1500): (13, "49ec16f478ff9dd5"),
    ("frost_vault", 5000): (13, "05d8fae38167677c"),
    ("frost_vault", 12345): (13, "960fafe67079352f"),
    ("aether_deep", 0): (3, "a2964008c9f62854"),
    ("aether_deep", 1500): (3, "89a876ef8a27691c"),
    ("aether_deep", 5000): (3, "6f7b4913427e5523"),
    ("aether_deep", 12345): (3, "84fb3aea9ff83e55"),
    ("verdant_deep", 0): (0, "2e38e77b22c314a4"),
    ("verdant_deep", 1500): (0, "2e38e77b22c314a4"),
    ("verdant_deep", 5000): (0, "2e38e77b22c314a4"),
    ("verdant_deep", 12345): (0, "2e38e77b22c314a4"),
}


def _hash(marks) -> str:
    return hashlib.sha256(repr(marks).encode()).hexdigest()[:16]


def _motes(biome="ember_halls", now_ms=5_000, **kwargs):
    return tuple(
        mark
        for mark in weather_marks(biome, now_ms, HERO, **kwargs)
        if mark.kind == "ash_mote"
    )


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def test_differential_selection_unchanged_outside_ember():
    """Pre-Ashfall marks survive byte-identically.

    Every non-Ember biome's full mark tuple hashes to its
    captured baseline; the Ember Halls keep their flakes as an
    exact prefix, with only motes appended after them.
    """
    for (biome, now_ms), (count, digest) in _BASELINE.items():
        marks = weather_marks(biome, now_ms, HERO)
        if biome == ASHFALL_BIOME_KEY:
            assert len(marks) == count + ASHFALL_COUNT
            assert _hash(marks[:count]) == digest
        else:
            assert len(marks) == count, (biome, now_ms)
            assert _hash(marks) == digest, (biome, now_ms)


def test_ashfall_binds_to_ember_halls_only():
    assert ASHFALL_BIOME_KEY == "ember_halls"
    for biome in OTHER_BIOMES + ("junk",):
        assert _motes(biome) == (), biome
    # The full count rides at full intensity, at any time.
    for now_ms in (0, 1_500, 5_000, 12_345, 60_000):
        assert len(_motes(now_ms=now_ms)) == ASHFALL_COUNT


def test_motes_are_warm_grey_with_glowing_few():
    motes = _motes()
    assert {m.kind for m in motes} == {"ash_mote"}
    for mote in motes:
        assert 0 < mote.alpha <= MAX_ALPHA["ash_mote"]
        assert 0.035 <= mote.size <= 0.07
        red, green, blue = mote.color
        # Warm-leaning: channels always fall red >= green >=
        # blue — never the blue-grey of rain or frost.
        assert red >= green >= blue
    colors = [m.color for m in motes]
    glowing = [c for c in colors if c[0] - c[2] > 100]
    plain = [c for c in colors if c[0] - c[2] <= 40]
    assert glowing and plain
    assert len(glowing) < len(plain)


def test_motes_drift_sideways_more_than_down():
    start = _motes(now_ms=0)
    later = _motes(now_ms=4_000)
    assert start != later  # time animates the layer
    moved_x = sum(abs(a.x - b.x) for a, b in zip(start, later))
    moved_y = sum(abs(a.y - b.y) for a, b in zip(start, later))
    assert moved_x > moved_y
    # Motes stay inside the usual weather disc around the hero.
    for mote in start + later:
        assert abs(mote.x - (HERO[0] + 0.5)) <= 6.5
        assert abs(mote.y - (HERO[1] + 0.5)) <= 6.5


def test_motes_follow_intensity_and_reduced_motion():
    assert _motes(intensity=0) == ()
    half = _motes(intensity=50)
    assert half
    assert all(m.alpha <= MAX_ALPHA["ash_mote"] // 2 + 1 for m in half)
    frozen = [
        _motes(now_ms=now, reduced_motion=True)
        for now in (0, 3_700, 41_000)
    ]
    assert frozen[0] == frozen[1] == frozen[2]
    assert frozen[0]  # still dressing, just still and dimmer
    assert all(
        m.alpha <= MAX_ALPHA["ash_mote"] * 0.65 + 1 for m in frozen[0]
    )


def _surface_with(marks, visible, mode="sprites", palette="default"):
    surface = pygame.Surface((44 * 24, 28 * 24))
    surface.fill((10, 10, 10))
    draw_weather(
        surface, marks, tile=24, mode=mode, palette=palette,
        visible=visible,
    )
    return pygame.image.tobytes(surface, "RGB")


_BLANK = bytes([10, 10, 10]) * (44 * 24 * 28 * 24)
_ALL_VISIBLE = {(x, y) for y in range(28) for x in range(44)}


def test_motes_render_sprites_only_with_palette_entries():
    motes = _motes(now_ms=1_500)
    assert motes
    for mode, palette, changes in (
        ("sprites", "default", True),
        ("sprites", "colorblind", True),
        ("sprites", "high_contrast", False),
        ("shapes", "default", False),
    ):
        rendered = _surface_with(
            motes, _ALL_VISIBLE, mode=mode, palette=palette
        )
        assert (rendered != _BLANK) == changes, (mode, palette)
    # Nothing visible: nothing drawn.
    assert _surface_with(motes, set()) == _BLANK
    # Palette entries: default keeps the warm grey; colorblind
    # remaps to a dimmer neutral grey than the flakes' so the
    # two ash layers stay apart by luminance.
    for mote in motes:
        assert weather_color("default", mote) == mote.color
        assert weather_color("colorblind", mote) == (168, 168, 168)


def test_ashfall_name_in_lore_all_languages():
    english = lore_text("weather.ashfall", "en")
    assert "Ash" in english
    for lang in ("pt", "es"):
        text = lore_text("weather.ashfall", lang)
        assert text and text != english


def test_weather_is_derived_never_saved():
    game = Game(seed=42)
    game.level = 5  # Ember Halls
    game._generate_level()
    data = game.to_save_data()
    assert "weather" not in data
    loaded = Game.from_save_data(data)
    assert loaded.biome.key == "ember_halls"
    before = weather_marks(game.biome.key, 5_000, game.player.position)
    after = weather_marks(
        loaded.biome.key, 5_000, loaded.player.position
    )
    assert before == after
    assert any(m.kind == "ash_mote" for m in after)
