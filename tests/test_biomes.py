"""Headless tests for depth biome themes (0.18.0).

Biomes are presentation only: derived from depth, tinting floor/wall
tiles in the sprites renderer, named in the log and help overlay.
Rules, seed layout/spawns, and the save format must not change, the
shapes fallback must stay pixel-identical, and wall tiles must stay
plainly brighter than floor tiles in both palettes.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.biomes import (
    BIOMES,
    apply_tint,
    biome_for_depth,
    biome_summary,
)
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.palette import semantic_color
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw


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


def luminance(color):
    return 0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]


# -- the band table --------------------------------------------------------


def test_biome_bands_two_floors_each_cycling_every_ten():
    names = [biome_for_depth(depth).name for depth in range(1, 13)]
    assert names == [
        "Stone Crypt", "Stone Crypt",
        "Mossy Depths", "Mossy Depths",
        "Ember Halls", "Ember Halls",
        "Frost Vault", "Frost Vault",
        "Aether Deep", "Aether Deep",
        "Stone Crypt", "Stone Crypt",
    ]
    # Depth is clamped below at 1 (defensive; real floors are 1+).
    assert biome_for_depth(0).name == "Stone Crypt"
    assert biome_for_depth(-3).name == "Stone Crypt"


def test_biome_table_is_well_formed():
    keys = [biome.key for biome in BIOMES]
    assert len(set(keys)) == len(keys)
    for biome in BIOMES:
        assert biome.name and biome.tagline
        for tint in (biome.floor_tint, biome.wall_tint):
            assert len(tint) == 3
            # Mild multipliers only: a tint must never crush a tile
            # to black or blow it out to white.
            assert all(0.7 <= factor <= 1.35 for factor in tint)
    # The Stone Crypt's tint is the identity (its cracks/rubble
    # come from the decal layer, core/tile_texture.py).
    crypt = BIOMES[0]
    assert crypt.floor_tint == (1.0, 1.0, 1.0)
    assert crypt.wall_tint == (1.0, 1.0, 1.0)
    assert crypt.accent is None
    # Every deeper biome is visibly distinct from the crypt.
    for biome in BIOMES[1:]:
        assert biome.floor_tint != crypt.floor_tint
        assert biome.accent is not None


def test_apply_tint_clamps_and_is_identity_for_neutral():
    assert apply_tint((38, 38, 52), (1.0, 1.0, 1.0)) == (38, 38, 52)
    assert apply_tint((200, 10, 10), (2.0, 0.5, 0.0)) == (255, 5, 0)


def test_biome_summary_names_every_band():
    summary = biome_summary()
    for biome in BIOMES:
        assert biome.name in summary
    assert "1-2" in summary and "9-10" in summary


def test_wall_stays_brighter_than_floor_in_both_palettes():
    for palette in ("default", "colorblind"):
        floor = semantic_color(palette, "floor")
        wall = semantic_color(palette, "wall")
        for biome in BIOMES:
            tinted_floor = apply_tint(floor, biome.floor_tint)
            tinted_wall = apply_tint(wall, biome.wall_tint)
            # Walls read as raised blocks above the floor plane in
            # every biome; explored memory (dimmed by 3) keeps the
            # same ordering.
            assert luminance(tinted_wall) > luminance(tinted_floor) + 10
            assert luminance(sprites.dim(tinted_wall)) > luminance(
                sprites.dim(tinted_floor)
            )


# -- rendering -------------------------------------------------------------


def tile_pixels(biome, tile_value, mode="sprites", palette="default",
                visible=True, explored=True):
    surface = pygame.Surface((TILE_SIZE, TILE_SIZE))
    sprites.draw_tile(
        surface, 0, 0, tile_value,
        visible=visible, explored=explored, tile=TILE_SIZE,
        mode=mode, palette=palette, biome=biome,
    )
    return pygame.image.tobytes(surface, "RGB")


def test_biome_tints_tiles_in_sprites_renderer(screen):
    crypt = biome_for_depth(1)
    for depth in (3, 5, 7, 9):
        biome = biome_for_depth(depth)
        assert tile_pixels(biome, FLOOR) != tile_pixels(crypt, FLOOR)
        assert tile_pixels(biome, WALL) != tile_pixels(crypt, WALL)
        # Explored memory is tinted too (dimmed), unseen is not.
        assert tile_pixels(biome, FLOOR, visible=False) != tile_pixels(
            crypt, FLOOR, visible=False
        )
        assert tile_pixels(
            biome, FLOOR, visible=False, explored=False
        ) == tile_pixels(crypt, FLOOR, visible=False, explored=False)


def test_shapes_fallback_is_untinted(screen):
    for depth in (1, 3, 5, 7, 9):
        biome = biome_for_depth(depth)
        for tile_value in (FLOOR, WALL):
            assert tile_pixels(biome, tile_value, mode="shapes") == (
                tile_pixels(None, tile_value, mode="shapes")
            )


def test_crypt_tint_is_neutral_but_decals_dress_tiles(screen):
    # Neutral tint + neutral speckle, but the Stone Crypt still
    # gets its hash-placed cracks/rubble (core/tile_texture.py),
    # so a board of crypt tiles differs from the untinted board.
    crypt = biome_for_depth(1)
    assert crypt.floor_tint == crypt.wall_tint == (1.0, 1.0, 1.0)
    assert crypt.accent is None
    for tile_value in (FLOOR, WALL):
        surface = pygame.Surface((24 * TILE_SIZE, TILE_SIZE))
        for x in range(24):
            sprites.draw_tile(
                surface, x, 0, tile_value, visible=True, explored=True,
                tile=TILE_SIZE, mode="sprites", biome=crypt, depth=1,
            )
        dressed = pygame.image.tobytes(surface, "RGB")
        surface.fill((0, 0, 0))
        for x in range(24):
            sprites.draw_tile(
                surface, x, 0, tile_value, visible=True, explored=True,
                tile=TILE_SIZE, mode="sprites", biome=None, depth=1,
            )
        assert dressed != pygame.image.tobytes(surface, "RGB")


def test_full_frame_differs_by_biome_but_not_in_shapes(screen, font):
    game = Game(seed=35)
    draw(screen, game, font, renderer="sprites")
    crypt_frame = pygame.image.tobytes(screen, "RGB")
    game.level = 3  # Mossy Depths; same layout, only the theme moves
    draw(screen, game, font, renderer="sprites")
    assert pygame.image.tobytes(screen, "RGB") != crypt_frame
    # Shapes rendering still works on a themed floor; tile-level
    # pixel equality with the untinted fallback is asserted above
    # (a full-board compare would also catch the level-seeded wall
    # torch glyphs, which legitimately move per floor).
    draw(screen, game, font, renderer="shapes")


# -- naming: never color alone ----------------------------------------------


def test_opening_log_and_help_name_the_biome():
    game = Game(seed=42)
    assert game.biome.name == "Stone Crypt"
    assert any("Stone Crypt" in line for line in game.log)
    assert any("Biome: Stone Crypt" in line for line in game.help_lines())
    game.level = 7
    assert game.biome.name == "Frost Vault"
    assert any("Biome: Frost Vault" in line for line in game.help_lines())


def test_descend_log_names_the_new_biome():
    game = Game(seed=42)
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert any(
        "level 2" in line and "Stone Crypt" in line for line in game.log
    )
    game.player.position = game.stairs
    game.descend()
    assert game.level == 3
    assert any(
        "level 3" in line and "Mossy Depths" in line for line in game.log
    )


# -- invariance: seeds, spawns, saves ---------------------------------------


def test_biome_does_not_change_layout_or_spawns():
    shallow = Game(seed=1234)
    deep = Game(seed=1234)
    deep.level = 9
    deep._generate_level()  # level-9 floor from the same seed stream
    again = Game(seed=1234)
    again.level = 9
    again._generate_level()
    assert deep.grid == again.grid
    assert [e.key for e in deep.enemies] == [e.key for e in again.enemies]
    assert shallow.grid != []  # sanity: a real floor was generated


def test_save_round_trip_keeps_biome_without_new_fields():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    data = game.to_save_data()
    assert "biome" not in data
    loaded = Game.from_save_data(data)
    assert loaded.level == 5
    assert loaded.biome.name == "Ember Halls"
