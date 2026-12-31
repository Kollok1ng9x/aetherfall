"""Headless tests for per-biome weather visuals.

Presentation only: pure math in ``core/weather.py``, hash-placed
(no gameplay RNG stream, no save field), drawn above the floor
but below entities/telegraphs/markers and only on visible
tiles. These tests pin determinism, per-biome identity, alpha
caps, intensity scaling, reduced-motion stillness, visible-only
clipping, shapes/high-contrast neutrality, and gameplay
invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.weather import (
    AURORA_SEGMENTS,
    MAX_ALPHA,
    MAX_WEATHER_ALPHA,
    WEATHER_RADIUS_TILES,
    aurora_points,
    weather_marks,
    weather_profile,
    weather_strength,
)
from aetherfall.main import Game, draw
from aetherfall.weather_render import draw_weather, weather_color

HERO = (22, 14)
BIOMES = (
    "stone_crypt", "mossy_depths", "ember_halls",
    "frost_vault", "aether_deep",
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _marks(biome, now_ms=5_000, **kwargs):
    return weather_marks(biome, now_ms, HERO, **kwargs)


def test_profiles_per_biome_and_unknown_fallback():
    kinds = {key: weather_profile(key).kind for key in BIOMES}
    assert kinds == {
        "stone_crypt": "none",
        "mossy_depths": "rain_drips",
        "ember_halls": "ash_fall",
        "frost_vault": "frost_breath",
        "aether_deep": "aurora",
    }
    # Unknown keys get the crypt's (no) weather, never a guess.
    assert weather_profile("junk") == weather_profile("stone_crypt")
    assert _marks("stone_crypt") == ()
    assert _marks("junk") == ()


def test_marks_deterministic_capped_and_near_hero():
    for biome in BIOMES[1:]:
        first = _marks(biome)
        assert first == _marks(biome)
        assert first, biome
        for mark in first:
            assert 0 < mark.alpha <= MAX_ALPHA[mark.kind]
            assert mark.alpha <= MAX_WEATHER_ALPHA
            assert 0.0 <= mark.phase <= 1.0
            assert mark.size > 0
            # Weather hugs the torchlit disc around the hero
            # (aurora anchors on the hero; breath beside them).
            assert abs(mark.x - (HERO[0] + 0.5)) <= WEATHER_RADIUS_TILES
            assert abs(mark.y - (HERO[1] + 0.5)) <= WEATHER_RADIUS_TILES
    # Time actually animates the falling/drifting kinds.
    assert _marks("mossy_depths", 0) != _marks("mossy_depths", 700)
    assert _marks("ember_halls", 0) != _marks("ember_halls", 3_000)
    assert _marks("aether_deep", 0) != _marks("aether_deep", 6_000)


def test_rain_drips_land_as_splash_rings():
    seen_kinds = set()
    for now in range(0, 4_000, 100):
        marks = _marks("mossy_depths", now)
        seen_kinds |= {mark.kind for mark in marks}
        for mark in marks:
            if mark.kind == "splash_ring":
                # Rings only appear late in a drip cycle and
                # expand as they fade.
                assert 0.0 <= mark.phase <= 1.0
                assert 0.10 <= mark.size <= 0.36
            else:
                assert mark.kind == "drip_streak"
                assert 0.42 <= mark.size <= 0.62
    assert seen_kinds == {"drip_streak", "splash_ring"}


def test_ash_fall_grey_with_warm_cooling_flakes():
    marks = _marks("ember_halls")
    # The flakes proper (the Ashfall mote layer rides on top;
    # see test_ashfall_weather.py).
    flakes = [m for m in marks if m.kind == "ash_flake"]
    assert flakes
    colors = {mark.color for mark in flakes}
    # Mostly pale grey ash (near-neutral channels, unlike the
    # orange ambient embers), a few still-warm flakes.
    grey = [c for c in colors if max(c) - min(c) <= 16]
    warm = [c for c in colors if c[0] > c[1] > c[2] + 20]
    assert grey and warm


def test_frost_breath_exhales_periodically_over_mist():
    breath_counts = []
    for now in range(0, 7_200, 200):
        marks = _marks("frost_vault", now)
        kinds = {mark.kind for mark in marks}
        assert "mist_wisp" in kinds
        assert kinds <= {"mist_wisp", "breath_puff"}
        breath_counts.append(
            sum(mark.kind == "breath_puff" for mark in marks)
        )
        for mark in marks:
            if mark.kind == "breath_puff":
                # Puffs start at the hero's head and drift
                # up-right, growing as they thin.
                assert HERO[0] + 0.5 < mark.x < HERO[0] + 1.6
                assert HERO[1] - 0.2 < mark.y < HERO[1] + 0.6
                assert 0.18 <= mark.size <= 0.48
    # Exhale and inhale both occur within two cycles.
    assert max(breath_counts) == 3
    assert min(breath_counts) == 0


def test_aurora_bands_and_points_geometry():
    marks = _marks("aether_deep")
    assert len(marks) == 3
    assert {mark.kind for mark in marks} == {"aurora_band"}
    # Three distinct ribbon colors, stacked top to bottom,
    # brightest first.
    assert len({mark.color for mark in marks}) == 3
    assert [mark.y for mark in marks] == sorted(
        mark.y for mark in marks
    )
    assert marks[0].alpha > marks[-1].alpha
    for mark in marks:
        points = aurora_points(mark)
        assert len(points) == AURORA_SEGMENTS + 1
        # Centred on the hero, spanning both ways, waving
        # around the base line within the amplitude bound.
        assert points[0][0] < HERO[0] < points[-1][0]
        assert all(
            abs(y - mark.y) <= mark.size * 1.45 + 1e-9
            for _x, y in points
        )
        assert len({round(y, 3) for _x, y in points}) > 5


def test_strength_and_intensity_scaling():
    assert weather_strength(100) == 1.0
    assert weather_strength(50) == 0.5
    assert weather_strength(0) == 0.0
    assert weather_strength("junk") == 1.0  # corrupt-means-default
    assert weather_strength(100, reduced_motion=True) == 1.0
    for biome in BIOMES[1:]:
        assert _marks(biome, intensity=0) == ()
        full = _marks(biome, intensity=100)
        half = _marks(biome, intensity=50)
        # Same marks in the same places; the faintest may drop
        # out entirely when their alpha rounds to zero.
        full_by_place = {(m.kind, m.x, m.y): m for m in full}
        assert half
        for dim in half:
            bright = full_by_place[(dim.kind, dim.x, dim.y)]
            assert 0 < dim.alpha <= bright.alpha
            assert dim.size == bright.size  # geometry unchanged
        assert any(
            dim.alpha < full_by_place[(dim.kind, dim.x, dim.y)].alpha
            for dim in half
        )


def test_reduced_motion_frozen_and_dimmed():
    for biome in BIOMES[1:]:
        steady = [
            _marks(biome, now, reduced_motion=True)
            for now in (0, 3_700, 41_000)
        ]
        assert steady[0] == steady[1] == steady[2]
        assert steady[0], biome  # dressing remains, just still
        # Frozen marks are dimmer than their full-motion caps.
        assert all(
            mark.alpha <= MAX_ALPHA[mark.kind] * 0.65 + 1
            for mark in steady[0]
        )
    # Frost breath holds exactly one still puff when reduced.
    frost = _marks("frost_vault", 123_456, reduced_motion=True)
    assert sum(m.kind == "breath_puff" for m in frost) == 1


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


def test_renderer_sprites_only_and_high_contrast_neutral():
    for biome in BIOMES[1:]:
        marks = _marks(biome, 1_500)
        assert marks
        for mode, palette, changes in (
            ("sprites", "default", True),
            ("sprites", "colorblind", True),
            ("sprites", "high_contrast", False),
            ("shapes", "default", False),
        ):
            rendered = _surface_with(
                marks, _ALL_VISIBLE, mode=mode, palette=palette
            )
            assert (rendered != _BLANK) == changes, (biome, mode, palette)
    # Empty layer draws nothing even in sprites mode.
    assert _surface_with((), _ALL_VISIBLE) == _BLANK


def test_renderer_visible_only_clipping():
    for biome in BIOMES[1:]:
        marks = _marks(biome, 1_500)
        # Nothing visible: nothing drawn, aurora included.
        assert _surface_with(marks, set()) == _BLANK, biome
        # A visible patch far from the hero catches no weather.
        far = {(x, y) for y in range(4) for x in range(4)}
        assert _surface_with(marks, far) == _BLANK, biome


def test_weather_colors_colorblind_remap():
    for biome in BIOMES[1:]:
        for mark in _marks(biome, 1_500):
            assert weather_color("default", mark) == mark.color
            assert weather_color("junk", mark) == mark.color
            remapped = weather_color("colorblind", mark)
            assert len(remapped) == 3
    # Aurora ribbons alternate sky blue / yellow when remapped,
    # so adjacent bands never share a hue cue.
    aurora = _marks("aether_deep")
    remapped = {weather_color("colorblind", m) for m in aurora}
    assert remapped == {(86, 180, 233), (240, 228, 66)}


def _render(game, mode="sprites", now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, now_ms=now_ms)
    return surface


def test_frame_weather_follows_biome_and_intensity():
    # Depth 3 is Mossy Depths (rain); depth 1 the crypt (none).
    game = Game(seed=1234)
    game.level = 3
    game.effects_intensity = 100
    rainy = _render(game, now_ms=1_500)
    game.effects_intensity = 0
    dry = _render(game, now_ms=1_500)
    assert pygame.image.tobytes(rainy, "RGB") != pygame.image.tobytes(
        dry, "RGB"
    )
    # Lighting-off / shapes / high-contrast neutrality is
    # pinned at the renderer level above (other intensity-
    # scaled effects legitimately differ between frames).


def test_rendering_never_mutates_gameplay_state():
    game = Game(seed=99)
    game.level = 9  # Aether Deep: aurora overhead
    before = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
        game.level,
    )
    _render(game)
    _render(game, now_ms=25_000)
    game.reduced_motion = True
    _render(game, now_ms=30_000)
    after = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
        game.level,
    )
    assert before == after
