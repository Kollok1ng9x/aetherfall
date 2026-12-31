"""Headless tests for per-biome ambient atmosphere.

Presentation only: pure math in ``core/ambient.py``, hash-scattered
(no RNG stream), drawn below entities/telegraphs/markers and only
on visible tiles. These tests pin determinism, alpha caps,
reduced-motion stillness, Stone Crypt identity with the 0.21.0
dust motes, shapes-fallback neutrality, and gameplay invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.ambient_render import draw_ambient_particles, draw_color_grade
from aetherfall.core.ambient import (
    ATMOSPHERES,
    MAX_GRADE_ALPHA,
    MAX_PARTICLE_ALPHA,
    ambient_particles,
    atmosphere_for_biome,
    color_grade,
)
from aetherfall.core.biomes import BIOMES, VERDANT_DEEP
from aetherfall.core.visuals import dust_motes
from aetherfall.main import Game, draw

HERO = (20, 14)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def test_every_biome_has_a_distinct_atmosphere():
    # The five lap biomes plus the Verdant Deep (deep cycle only,
    # so it is not in BIOMES; see core/biomes.py DEEP_BIOMES).
    assert [a.biome_key for a in ATMOSPHERES] == [
        b.key for b in BIOMES
    ] + [VERDANT_DEEP.key]
    kinds = [a.kind for a in ATMOSPHERES]
    assert kinds == ["dust", "spores", "embers", "snow", "aether", "drizzle"]
    assert len({a.color for a in ATMOSPHERES}) == len(ATMOSPHERES)
    assert atmosphere_for_biome("nope").kind == "dust"  # safe fallback


def test_stone_crypt_is_exactly_the_021_dust_motes():
    for now_ms in (0, 5_000, 60_000):
        for reduced in (False, True):
            particles = ambient_particles(
                "stone_crypt", now_ms, HERO, reduced_motion=reduced
            )
            motes = dust_motes(now_ms, HERO, reduced_motion=reduced)
            assert [p[:4] for p in particles] == list(motes)
            assert {p[4] for p in particles} == {(255, 226, 170)}
    assert color_grade("stone_crypt")[1] == 0  # neutral grade


def test_particles_deterministic_bounded_and_capped():
    for atmosphere in ATMOSPHERES:
        particles = ambient_particles(atmosphere.biome_key, 10_000, HERO)
        assert particles == ambient_particles(
            atmosphere.biome_key, 10_000, HERO
        )
        assert 0 < len(particles) <= atmosphere.count
        for x_tiles, y_tiles, alpha, radius, color in particles:
            distance = (
                (x_tiles - HERO[0] - 0.5) ** 2
                + (y_tiles - HERO[1] - 0.5) ** 2
            ) ** 0.5
            assert distance <= 6.5
            assert 0 < alpha <= MAX_PARTICLE_ALPHA
            assert radius in (1, 2, 3)
            assert color == atmosphere.color


def test_particles_move_unless_reduced_motion():
    for atmosphere in ATMOSPHERES:
        key = atmosphere.biome_key
        assert ambient_particles(key, 0, HERO) != ambient_particles(
            key, 7_000, HERO
        ), key
        still_a = ambient_particles(key, 0, HERO, reduced_motion=True)
        still_b = ambient_particles(key, 60_000, HERO, reduced_motion=True)
        assert still_a == still_b, key
        assert still_a  # the cue stays, the motion goes


def test_ember_and_snow_drift_in_opposite_directions():
    # Mean y over a long window: embers sit above their scatter
    # points (rising), snow below (falling) — checked against the
    # reduced-motion (zero-offset) baseline.
    for key, sign in (("ember_halls", -1), ("frost_vault", 1)):
        still = ambient_particles(key, 0, HERO, reduced_motion=True)
        moving = [
            ambient_particles(key, now, HERO)
            for now in range(0, 20_000, 2_000)
        ]
        still_mean_y = sum(p[1] for p in still) / len(still)
        moving_mean_y = sum(
            p[1] for frame in moving for p in frame
        ) / sum(len(frame) for frame in moving)
        assert (moving_mean_y - still_mean_y) * sign > 0.05, key


def test_color_grades_are_subtle_and_biome_specific():
    grades = {a.biome_key: color_grade(a.biome_key) for a in ATMOSPHERES}
    for color, alpha in grades.values():
        assert 0 <= alpha <= MAX_GRADE_ALPHA < 32
        assert all(0 <= channel <= 255 for channel in color)
    # Every non-crypt atmosphere grades in its own color: the
    # four lap biomes plus the Verdant Deep.
    assert len({c for c, a in grades.values() if a}) == 5


def test_grade_and_particles_draw_sprites_only():
    particles = ambient_particles("ember_halls", 10_000, HERO)
    for mode in ("sprites", "shapes"):
        surface = pygame.Surface((1056, 672))
        surface.fill((10, 10, 10))
        draw_color_grade(
            surface, 1056, 672, color_grade("ember_halls"), mode=mode
        )
        draw_ambient_particles(surface, particles, tile=24, mode=mode)
        changed = pygame.image.tobytes(surface, "RGB") != bytes(
            [10, 10, 10]
        ) * (1056 * 672)
        assert changed == (mode == "sprites"), mode
    # Neutral grade draws nothing even in sprites mode.
    surface = pygame.Surface((96, 96))
    surface.fill((10, 10, 10))
    draw_color_grade(surface, 96, 96, color_grade("stone_crypt"), mode="sprites")
    assert surface.get_at((48, 48))[:3] == (10, 10, 10)


def _render(game, mode="sprites", now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, now_ms=now_ms)
    return surface


def test_deep_biome_frame_differs_and_shapes_unaffected():
    game = Game(seed=1234)
    game.level = 5  # Ember Halls
    ember = _render(game)
    game.level = 1  # Stone Crypt, same layout/hero
    crypt = _render(game)
    assert pygame.image.tobytes(ember, "RGB") != pygame.image.tobytes(
        crypt, "RGB"
    )
    # Shapes fallback neutrality of grade/particles is pinned
    # directly in test_grade_and_particles_draw_sprites_only;
    # a shapes frame still renders cleanly in a deep biome.
    game.level = 5
    _render(game, mode="shapes")


def test_rendering_never_mutates_gameplay_state():
    game = Game(seed=1234)
    game.level = 7  # Frost Vault
    before = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        game.turns if hasattr(game, "turns") else None,
        sorted(game.explored),
        sorted(game.visible),
    )
    _render(game)
    _render(game, now_ms=20_000)
    after = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp) for e in game.enemies],
        game.turns if hasattr(game, "turns") else None,
        sorted(game.explored),
        sorted(game.visible),
    )
    assert before == after
