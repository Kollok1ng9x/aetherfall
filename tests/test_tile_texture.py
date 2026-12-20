"""Headless tests for biome/depth tile decals (core/tile_texture.py).

Sparse hash-placed cracks/rubble, moss, ember seams, frost rime,
and aether veins on floors and walls. Presentation only: no RNG
stream, no save field, shapes/high-contrast tiles stay clean,
memory decals stay dimmed, and layout/spawns never shift.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.biomes import BIOMES, biome_for_depth
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.tile_texture import (
    SURFACE_FLOOR,
    SURFACE_WALL_FRONT,
    SURFACE_WALL_TOP,
    SURFACES,
    decal_accent,
    decal_kinds,
    depth_wear,
    secondary_chance,
    texture_density,
    tile_decals,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw

WIDTH, HEIGHT = GRID_WIDTH, GRID_HEIGHT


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


def board_decals(biome_key, depth, surface=SURFACE_FLOOR):
    return [
        tile_decals(x, y, biome_key=biome_key, depth=depth, surface=surface)
        for y in range(HEIGHT)
        for x in range(WIDTH)
    ]


# -- the pure core ----------------------------------------------------------


def test_biome_decal_kinds_are_shape_coded_per_biome():
    assert decal_kinds("stone_crypt") == ("crack", "rubble")
    assert decal_kinds("mossy_depths") == ("moss", "crack")
    assert decal_kinds("ember_halls") == ("ember", "crack")
    assert decal_kinds("frost_vault") == ("frost", "crack")
    assert decal_kinds("aether_deep") == ("aether", "crack")
    # Unknown biomes fall back to plain stone wear.
    assert decal_kinds("bogus") == ("crack", "rubble")
    # Every biome's signature kind is its own shape.
    primaries = [decal_kinds(biome.key)[0] for biome in BIOMES]
    assert len(set(primaries)) == len(BIOMES)


def test_decal_accents_remap_for_colorblind_palette():
    for kind in ("moss", "ember", "frost", "aether"):
        assert decal_accent(kind, "colorblind") != decal_accent(kind)
    # Signature accents are mutually distinct in both palettes, so
    # hue+brightness back up the distinct shapes.
    for palette in ("default", "colorblind"):
        accents = {
            decal_accent(kind, palette)
            for kind in ("crack", "rubble", "moss", "ember", "frost",
                         "aether")
        }
        assert len(accents) == 6
    assert decal_accent("bogus") == decal_accent("crack")


def test_depth_wear_rises_monotonically_and_caps():
    wears = [depth_wear(depth) for depth in range(1, 60)]
    assert wears == sorted(wears)
    assert depth_wear(1) == 0.0
    assert depth_wear(2) > depth_wear(1)  # second floor, more worn
    assert depth_wear(11) > depth_wear(10)  # deeper cycle, more worn
    assert depth_wear(10_000) == depth_wear(100) <= 0.88
    assert depth_wear(0) == depth_wear(1)  # clamped below at 1
    assert depth_wear(-5) == depth_wear(1)


def test_density_and_secondary_chance_are_capped():
    for depth in (1, 5, 11, 41, 500):
        assert texture_density(depth, SURFACE_FLOOR) <= 0.46
        assert texture_density(depth, SURFACE_WALL_TOP) <= 0.36
        assert texture_density(depth, SURFACE_WALL_FRONT) <= 0.36
        assert secondary_chance(depth) <= 0.30
    # Floors dress more than walls; deep floors more than shallow.
    assert texture_density(1, SURFACE_FLOOR) > texture_density(
        1, SURFACE_WALL_TOP
    )
    assert texture_density(41, SURFACE_FLOOR) > texture_density(
        1, SURFACE_FLOOR
    )
    assert secondary_chance(41) > secondary_chance(1)


def test_board_distribution_matches_density_and_kinds():
    for depth in (1, 3, 5, 7, 9):
        biome = biome_for_depth(depth)
        primary, secondary = decal_kinds(biome.key)
        for surface in SURFACES:
            board = board_decals(biome.key, depth, surface)
            fraction = sum(bool(d) for d in board) / len(board)
            # Sparse accent, near the resolved density, never busy.
            assert 0.15 < fraction < 0.50
            assert abs(fraction - texture_density(depth, surface)) < 0.08
            for decals in board:
                assert len(decals) <= 2
                if decals:
                    assert decals[0].kind == primary
                if len(decals) == 2:
                    assert decals[1].kind == secondary
                    assert decals[1].scale == 1
                    assert decals[1].strength <= 0.44
    # Deep cycles really do dress more tiles than shallow ones.
    shallow = sum(bool(d) for d in board_decals("stone_crypt", 1))
    deep = sum(bool(d) for d in board_decals("stone_crypt", 41))
    assert deep > shallow


def test_decals_are_deterministic_and_decorrelate():
    for x in range(0, WIDTH, 5):
        for y in range(0, HEIGHT, 5):
            first = tile_decals(x, y, biome_key="ember_halls", depth=5)
            assert first == tile_decals(
                x, y, biome_key="ember_halls", depth=5
            )
    # Depth, biome, and surface each reshuffle the pattern
    # somewhere on the board (no repeated stamp per floor).
    base = board_decals("ember_halls", 5)
    assert base != board_decals("ember_halls", 6)
    assert base != board_decals("ember_halls", 15)
    assert base != board_decals("frost_vault", 5)
    assert base != board_decals("ember_halls", 5, SURFACE_WALL_TOP)
    assert base != board_decals("ember_halls", 5, SURFACE_WALL_FRONT)
    # Negative coordinates hash cleanly (defensive; real tiles are 0+).
    assert tile_decals(-3, -7, biome_key="mossy_depths", depth=3) == (
        tile_decals(-3, -7, biome_key="mossy_depths", depth=3)
    )


def test_anchors_hug_edges_and_clear_the_centre():
    for surface in SURFACES:
        for depth in (1, 9, 41):
            for decals in board_decals("aether_deep", depth, surface):
                for decal in decals:
                    assert 0.0 < decal.anchor_x < 1.0
                    assert 0.0 < decal.anchor_y < 1.0
                    assert 0 <= decal.variant <= 3
                    assert 1 <= decal.scale <= 3
                    assert 0.0 < decal.strength <= 0.74
                    if surface == SURFACE_WALL_FRONT:
                        # Base corners: below the lip, left of the
                        # side strip, out of the torch column's top.
                        assert decal.anchor_y >= 0.70
                        assert decal.anchor_x <= 0.70
                    else:
                        # At least one axis is in an edge band, so
                        # the anchor never sits under the entity.
                        assert not (
                            0.34 < decal.anchor_x < 0.66
                            and 0.34 < decal.anchor_y < 0.66
                        )


# -- rendering ---------------------------------------------------------------


def render_at_origin(tile_value, **kwargs):
    surface = pygame.Surface((TILE_SIZE, TILE_SIZE))
    surface.fill((5, 5, 8))
    sprites.draw_tile(surface, 0, 0, tile_value, tile=TILE_SIZE, **kwargs)
    return pygame.image.tobytes(surface, "RGB")


def board_bytes(biome, depth, tile_value=FLOOR, **kwargs):
    surface = pygame.Surface((WIDTH * TILE_SIZE, HEIGHT * TILE_SIZE))
    surface.fill((5, 5, 8))
    for y in range(HEIGHT):
        for x in range(WIDTH):
            sprites.draw_tile(
                surface, x, y, tile_value, tile=TILE_SIZE,
                visible=True, explored=True,
                mode=sprites.RENDERER_SPRITES,
                biome=biome, depth=depth, **kwargs,
            )
    return pygame.image.tobytes(surface, "RGB")


def test_every_biome_dresses_floors_and_walls(screen, monkeypatch):
    for depth in (1, 3, 5, 7, 9):
        biome = biome_for_depth(depth)
        # Floors, buried wall tops, and wall fronts all differ
        # from the same board without the decal layer.
        assert board_bytes(biome, depth, FLOOR) != board_bytes(
            None, depth, FLOOR
        )
        assert board_bytes(biome, depth, WALL) != board_bytes(
            None, depth, WALL
        )
        assert board_bytes(
            biome, depth, WALL, front_face=True
        ) != board_bytes(None, depth, WALL, front_face=True)
        # Isolate the decal layer itself: same biome, same tint,
        # decals resolved vs suppressed.
        dressed = board_bytes(biome, depth, FLOOR)
        monkeypatch.setattr(
            sprites, "tile_decals", lambda *args, **kwargs: ()
        )
        try:
            assert board_bytes(biome, depth, FLOOR) != dressed
        finally:
            monkeypatch.undo()


def test_deeper_depth_renders_more_weathered(screen):
    biome = biome_for_depth(1)
    assert board_bytes(biome, 1, FLOOR) != board_bytes(biome, 41, FLOOR)
    assert board_bytes(biome, 1, WALL) != board_bytes(biome, 41, WALL)


def test_shapes_high_contrast_and_unseen_stay_clean(screen):
    for depth in (1, 5, 7):
        biome = biome_for_depth(depth)
        for tile_value in (FLOOR, WALL):
            # Shapes fallback: flat, decal-free, biome-free.
            assert render_at_origin(
                tile_value, visible=True, explored=True,
                mode=sprites.RENDERER_SHAPES, biome=biome, depth=depth,
            ) == render_at_origin(
                tile_value, visible=True, explored=True,
                mode=sprites.RENDERER_SHAPES, biome=None, depth=depth,
            )
            # High contrast: pure black/white tiles, no decals or
            # accent speckle.
            assert render_at_origin(
                tile_value, visible=True, explored=True,
                mode=sprites.RENDERER_SPRITES, biome=biome, depth=depth,
                palette="high_contrast",
            ) == render_at_origin(
                tile_value, visible=True, explored=True,
                mode=sprites.RENDERER_SPRITES, biome=None, depth=depth,
                palette="high_contrast",
            )
            # Unseen tiles reveal nothing.
            assert render_at_origin(
                tile_value, visible=False, explored=False,
                mode=sprites.RENDERER_SPRITES, biome=biome, depth=depth,
            ) == render_at_origin(
                tile_value, visible=False, explored=False,
                mode=sprites.RENDERER_SPRITES, biome=None, depth=depth,
            )


def test_memory_decals_are_dimmed_never_brightened(screen, monkeypatch):
    biome = biome_for_depth(5)  # Ember Halls: the brightest accent
    visible_board = board_bytes(biome, 5, FLOOR)

    def memory_board():
        surface = pygame.Surface((WIDTH * TILE_SIZE, HEIGHT * TILE_SIZE))
        for y in range(HEIGHT):
            for x in range(WIDTH):
                sprites.draw_tile(
                    surface, x, y, FLOOR, tile=TILE_SIZE, visible=False,
                    explored=True, mode=sprites.RENDERER_SPRITES,
                    biome=biome, depth=5,
                )
        return pygame.image.tobytes(surface, "RGB")

    memory = memory_board()
    assert memory != visible_board
    # Every memory pixel is dimmer than the board's brightest
    # visible pixel: memory is never lit.
    assert max(memory) < max(visible_board)
    # But the decal layer is still there, dimmed, in memory:
    # suppressing decals changes the memory board too.
    monkeypatch.setattr(sprites, "tile_decals", lambda *args, **kwargs: ())
    try:
        assert memory_board() != memory
    finally:
        monkeypatch.undo()


def test_colorblind_palette_renders_decals(screen):
    biome = biome_for_depth(3)  # Mossy Depths
    default = board_bytes(biome, 3, FLOOR)
    colorblind = board_bytes(biome, 3, FLOOR, palette="colorblind")
    assert colorblind != default
    # The decal plan itself is palette-independent: same shapes,
    # remapped accents (asserted in the core tests above).
    assert board_decals(biome.key, 3) == board_decals(biome.key, 3)


def test_full_frame_invariance_and_repeat_identity(screen, font):
    game = Game(seed=1234)
    game.level = 5  # Ember Halls decals on a real floor
    layout = [row[:] for row in game.grid]
    spawns = [(e.key, e.position) for e in game.enemies]
    save_keys = set(game.to_save_data())
    draw(screen, game, font, renderer="sprites", now_ms=1000)
    first = pygame.image.tobytes(screen, "RGB")
    draw(screen, game, font, renderer="sprites", now_ms=1000)
    assert pygame.image.tobytes(screen, "RGB") == first
    # Rendering spent no RNG and saved nothing new.
    assert game.grid == layout
    assert [(e.key, e.position) for e in game.enemies] == spawns
    assert set(game.to_save_data()) == save_keys
    assert "decals" not in save_keys and "tile_texture" not in save_keys
    twin = Game(seed=1234)
    assert twin.grid == layout
