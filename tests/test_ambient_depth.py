"""Headless tests for ambient depth (0.21.0).

Ambient occlusion + dust motes are presentation only: pure math in
``core/visuals.py``, no RNG stream, nothing saved. These tests pin
the invariants that matter — occlusion only toward known walls,
capped alpha so wall-adjacent tiles stay readable, motes bounded
around the hero and stilled by reduced motion, and gameplay/save
state untouched by rendering.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.visuals import (
    AO_DEPTH_PX,
    AO_EDGE_ALPHA,
    DUST_RADIUS_TILES,
    ao_edges,
    ao_strip_alpha,
    dust_motes,
)
from aetherfall.main import Game, draw
from aetherfall.sprites import draw_dust_motes, draw_tile


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def test_ao_edges_only_known_walls_in_stable_order():
    assert ao_edges() == ()
    assert ao_edges(north=True) == ("north",)
    assert ao_edges(south=True, east=True, north=True, west=True) == (
        "north",
        "south",
        "west",
        "east",
    )


def test_ao_strip_alpha_falls_off_and_is_capped():
    alphas = [ao_strip_alpha(step) for step in range(AO_DEPTH_PX)]
    assert alphas[0] == AO_EDGE_ALPHA
    assert alphas == sorted(alphas, reverse=True)
    # Capped well under half black: wall-adjacent traps/doors/items
    # must stay plainly readable in both palettes.
    assert AO_EDGE_ALPHA < 128
    assert ao_strip_alpha(AO_DEPTH_PX) == 0
    assert ao_strip_alpha(-1) == 0


def test_dust_motes_bounded_deterministic_and_faded():
    motes = dust_motes(10_000, (20, 14))
    assert motes == dust_motes(10_000, (20, 14))
    assert 0 < len(motes) <= 26
    for x_tiles, y_tiles, alpha, radius in motes:
        distance = ((x_tiles - 20.5) ** 2 + (y_tiles - 14.5) ** 2) ** 0.5
        assert distance <= DUST_RADIUS_TILES + 0.5
        assert 0 < alpha <= 70
        assert radius in (1, 2)


def test_dust_motes_drift_unless_reduced_motion():
    assert dust_motes(0, (5, 5)) != dust_motes(5_000, (5, 5))
    still_a = dust_motes(0, (5, 5), reduced_motion=True)
    still_b = dust_motes(60_000, (5, 5), reduced_motion=True)
    assert still_a == still_b
    assert still_a  # the cue stays, the motion goes


def _tile_surface(ao):
    surface = pygame.Surface((24, 24))
    surface.fill((0, 0, 0))
    draw_tile(
        surface, 0, 0, 0, visible=True, explored=True, tile=24,
        mode="sprites", ao=ao,
    )
    return surface


def test_occluded_floor_darkens_toward_wall_only():
    plain = _tile_surface(())
    north = _tile_surface(("north",))
    # Top rows darken; the far side is untouched.
    assert north.get_at((12, 1))[:3] < plain.get_at((12, 1))[:3]
    assert north.get_at((12, 22))[:3] == plain.get_at((12, 22))[:3]
    corner = _tile_surface(("north", "west"))
    assert corner.get_at((2, 2))[:3] < north.get_at((2, 2))[:3]


def test_shapes_and_unseen_tiles_ignore_occlusion():
    for mode, visible, explored in (
        ("shapes", True, True),
        ("sprites", False, False),
    ):
        with_ao = pygame.Surface((24, 24))
        without = pygame.Surface((24, 24))
        for surface, ao in ((with_ao, ("north", "west")), (without, ())):
            draw_tile(
                surface, 0, 0, 0, visible=visible, explored=explored,
                tile=24, mode=mode, ao=ao,
            )
        assert pygame.image.tobytes(with_ao, "RGB") == pygame.image.tobytes(
            without, "RGB"
        )


def test_dust_motes_draw_sprites_only():
    surface = pygame.Surface((96, 96))
    surface.fill((0, 0, 0))
    draw_dust_motes(
        surface, [(1.5, 1.5, 200, 2)], tile=24, mode="shapes"
    )
    assert surface.get_at((36, 36))[:3] == (0, 0, 0)
    draw_dust_motes(
        surface, [(1.5, 1.5, 200, 2)], tile=24, mode="sprites"
    )
    assert surface.get_at((36, 36))[:3] != (0, 0, 0)


def test_rendering_never_changes_game_state():
    game = Game(seed=1234)
    before = (
        game.player.position,
        game.player.hp,
        tuple(enemy.position for enemy in game.enemies),
        game.turn if hasattr(game, "turn") else None,
    )
    screen = pygame.Surface((44 * 24, 28 * 24 + 176))
    font = pygame.font.SysFont(None, 20)
    for now_ms in (0, 5_000, 60_000):
        draw(screen, game, font, now_ms=now_ms)
        draw(screen, game, font, renderer="shapes", now_ms=now_ms)
    after = (
        game.player.position,
        game.player.hp,
        tuple(enemy.position for enemy in game.enemies),
        game.turn if hasattr(game, "turn") else None,
    )
    assert before == after
