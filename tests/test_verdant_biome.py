"""Headless tests for the Verdant Deep biome (deep cycle band).

The Verdant Deep is a sixth biome band that only the deep cycle
(depth 31+) reaches, woven in after the five endgame bands. It is
presentation only — palette tints, parallax silhouettes, ambient
drizzle, tile decals, room decor, a music voicing, and lore — and
carries no biome mechanic. The load-bearing promise is that no
existing floor changed theme: the deep cycle opens on a lap
boundary whose first five bands coincide with the old cycle's, so
depths 1-40 resolve exactly as they did before this biome existed
(pinned below against the pre-change sequence), and the Verdant
Deep first surfaces at depths 41-42.
"""

import os
import wave
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.ambient import (
    MAX_GRADE_ALPHA,
    ambient_particles,
    atmosphere_for_biome,
    color_grade,
)
from aetherfall.core.biome_mechanics import FEATURE_BY_BIOME
from aetherfall.core.biomes import (
    BIOMES,
    DEEP_BIOMES,
    DEEP_DEPTH,
    ENDGAME_BIOMES,
    VERDANT_DEEP,
    apply_tint,
    biome_for_depth,
    biome_summary,
)
from aetherfall.core.floor_transition import banner_text
from aetherfall.core.lore import LORE, biome_lore, lore_text
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.music import (
    SAMPLE_RATE,
    biome_music,
    layer_filename,
    music_filenames,
    render_layer,
)
from aetherfall.core.palette import PALETTES, semantic_color
from aetherfall.core.parallax import resolve_parallax
from aetherfall.core.room_decor import pattern_for_biome
from aetherfall.core.tile_texture import decal_kinds
from aetherfall.main import TILE_SIZE, Game

MUSIC_DIR = (
    Path(__file__).resolve().parents[1] / "assets" / "music"
)

# The pre-change biome sequence for depths 1-40, captured from
# biome_for_depth before the deep cycle existed (five bands of two
# floors, endgame names from depth 16). The differential test
# below pins every one of these depths to this exact sequence.
_OLD_SEQUENCE = [
    ("stone_crypt", "Stone Crypt"), ("stone_crypt", "Stone Crypt"),
    ("mossy_depths", "Mossy Depths"), ("mossy_depths", "Mossy Depths"),
    ("ember_halls", "Ember Halls"), ("ember_halls", "Ember Halls"),
    ("frost_vault", "Frost Vault"), ("frost_vault", "Frost Vault"),
    ("aether_deep", "Aether Deep"), ("aether_deep", "Aether Deep"),
    ("stone_crypt", "Stone Crypt"), ("stone_crypt", "Stone Crypt"),
    ("mossy_depths", "Mossy Depths"), ("mossy_depths", "Mossy Depths"),
    ("ember_halls", "Ember Halls"), ("ember_halls", "Pyreheart Halls"),
    ("frost_vault", "Rimebound Vault"), ("frost_vault", "Rimebound Vault"),
    ("aether_deep", "Unbound Aether"), ("aether_deep", "Unbound Aether"),
    ("stone_crypt", "Shattered Crypt"), ("stone_crypt", "Shattered Crypt"),
    ("mossy_depths", "Thornwild Depths"), ("mossy_depths", "Thornwild Depths"),
    ("ember_halls", "Pyreheart Halls"), ("ember_halls", "Pyreheart Halls"),
    ("frost_vault", "Rimebound Vault"), ("frost_vault", "Rimebound Vault"),
    ("aether_deep", "Unbound Aether"), ("aether_deep", "Unbound Aether"),
    ("stone_crypt", "Shattered Crypt"), ("stone_crypt", "Shattered Crypt"),
    ("mossy_depths", "Thornwild Depths"), ("mossy_depths", "Thornwild Depths"),
    ("ember_halls", "Pyreheart Halls"), ("ember_halls", "Pyreheart Halls"),
    ("frost_vault", "Rimebound Vault"), ("frost_vault", "Rimebound Vault"),
    ("aether_deep", "Unbound Aether"), ("aether_deep", "Unbound Aether"),
]


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((64, 64))
    yield surface
    pygame.quit()


def luminance(color):
    return 0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]


# -- the differential: old floors keep their themes -------------------------


def test_depths_1_to_40_keep_their_pre_verdant_biomes():
    actual = [
        (biome.key, biome.name)
        for biome in (biome_for_depth(d) for d in range(1, 41))
    ]
    assert actual == _OLD_SEQUENCE


def test_biome_choice_is_seed_independent():
    # The picker reads depth alone: any seed at a given level sees
    # the same theme, so no seed's floors were re-themed either.
    for seed in range(25):
        game = Game(seed=seed)
        assert game.biome.key == "stone_crypt"
        game.level = 41
        assert game.biome.key == "verdant_deep"
        game.level = 40
        assert game.biome.key == "aether_deep"


def test_lap_tables_unchanged_and_deep_table_well_formed():
    assert [b.key for b in BIOMES] == [
        "stone_crypt", "mossy_depths", "ember_halls",
        "frost_vault", "aether_deep",
    ]
    assert [b.key for b in ENDGAME_BIOMES] == [b.key for b in BIOMES]
    assert [b.key for b in DEEP_BIOMES] == [
        b.key for b in ENDGAME_BIOMES
    ] + ["verdant_deep"]
    assert DEEP_DEPTH == 31
    assert VERDANT_DEEP.endgame is True
    assert VERDANT_DEEP.name and VERDANT_DEEP.tagline
    assert VERDANT_DEEP.accent is not None
    for tint in (VERDANT_DEEP.floor_tint, VERDANT_DEEP.wall_tint):
        assert len(tint) == 3
        assert all(0.7 <= factor <= 1.35 for factor in tint)
    # Visibly distinct from the identity crypt, like every biome.
    assert VERDANT_DEEP.floor_tint != (1.0, 1.0, 1.0)


# -- reachability ------------------------------------------------------------


def test_verdant_deep_first_surfaces_at_41_and_recurs():
    assert biome_for_depth(41).key == "verdant_deep"
    assert biome_for_depth(42).key == "verdant_deep"
    assert biome_for_depth(43).key == "stone_crypt"  # lap restarts
    verdant = {
        depth
        for depth in range(DEEP_DEPTH, 201)
        if biome_for_depth(depth).key == "verdant_deep"
    }
    expected = {
        depth
        for depth in range(41, 201)
        if (depth - 41) % 12 in (0, 1)
    }
    assert verdant == expected


def test_verdant_deep_has_no_biome_mechanic():
    # Presentation only: no terrain feature is ever placed for it
    # (the Stone Crypt is the other mechanic-free biome).
    assert "verdant_deep" not in FEATURE_BY_BIOME


# -- naming: banner, help, summary, lore -------------------------------------


def test_banner_and_help_name_the_verdant_deep():
    assert banner_text(41, biome_for_depth(41).name) == (
        "Depth 41 — The Verdant Deep"
    )
    game = Game(seed=42)
    game.level = 41
    assert any(
        "Biome: The Verdant Deep" in line for line in game.help_lines()
    )
    assert "The Verdant Deep" in biome_summary()
    assert "41" in biome_summary()


def test_verdant_lore_in_all_three_languages():
    for lang in ("en", "pt", "es"):
        for variant in (1, 2):
            key = f"biome.verdant_deep.{variant}"
            assert key in LORE[lang]
            assert lore_text(key, lang)
    # Variant rotation reaches both lines at verdant depths.
    assert biome_lore("verdant_deep", 41, "en") == LORE["en"][
        "biome.verdant_deep.1"
    ]
    assert biome_lore("verdant_deep", 53, "en") == LORE["en"][
        "biome.verdant_deep.2"
    ]
    # The translations are real translations, not copies.
    assert LORE["pt"]["biome.verdant_deep.1"] != LORE["en"][
        "biome.verdant_deep.1"
    ]
    assert LORE["es"]["biome.verdant_deep.1"] != LORE["en"][
        "biome.verdant_deep.1"
    ]


# -- palette citizenship -------------------------------------------------------


def test_wall_stays_brighter_than_floor_in_all_three_palettes():
    for palette in PALETTES:
        floor = semantic_color(palette, "floor")
        wall = semantic_color(palette, "wall")
        tinted_floor = apply_tint(floor, VERDANT_DEEP.floor_tint)
        tinted_wall = apply_tint(wall, VERDANT_DEEP.wall_tint)
        assert luminance(tinted_wall) > luminance(tinted_floor) + 10
        assert luminance(sprites.dim(tinted_wall)) > luminance(
            sprites.dim(tinted_floor)
        )


def tile_pixels(tile_value, mode="sprites", palette="default"):
    surface = pygame.Surface((TILE_SIZE, TILE_SIZE))
    sprites.draw_tile(
        surface, 0, 0, tile_value,
        visible=True, explored=True, tile=TILE_SIZE,
        mode=mode, palette=palette, biome=VERDANT_DEEP,
    )
    return pygame.image.tobytes(surface, "RGB")


def test_verdant_tints_tiles_and_shapes_fallback_stays_flat(screen):
    crypt = biome_for_depth(1)
    for tile_value in (FLOOR, WALL):
        surface = pygame.Surface((TILE_SIZE, TILE_SIZE))
        sprites.draw_tile(
            surface, 0, 0, tile_value,
            visible=True, explored=True, tile=TILE_SIZE,
            mode="sprites", palette="default", biome=crypt,
        )
        assert tile_pixels(tile_value) != pygame.image.tobytes(
            surface, "RGB"
        )
        # The shapes fallback never tints, verdant included.
        untinted = pygame.Surface((TILE_SIZE, TILE_SIZE))
        sprites.draw_tile(
            untinted, 0, 0, tile_value,
            visible=True, explored=True, tile=TILE_SIZE,
            mode="shapes", palette="default", biome=None,
        )
        assert tile_pixels(tile_value, mode="shapes") == (
            pygame.image.tobytes(untinted, "RGB")
        )


# -- atmosphere, parallax, decals, decor --------------------------------------


def test_verdant_atmosphere_is_drizzle_and_capped():
    atmosphere = atmosphere_for_biome("verdant_deep")
    assert atmosphere.kind == "drizzle"
    particles = ambient_particles("verdant_deep", 10_000, (20, 14))
    assert particles == ambient_particles("verdant_deep", 10_000, (20, 14))
    assert 0 < len(particles) <= atmosphere.count
    assert {p[4] for p in particles} == {atmosphere.color}
    color, alpha = color_grade("verdant_deep")
    assert color == atmosphere.grade_color
    assert 0 < alpha <= MAX_GRADE_ALPHA


def test_verdant_parallax_and_surface_citizenship():
    silhouettes = resolve_parallax(
        44, 28, 20, 14, seed=7, biome_key="verdant_deep"
    )
    assert silhouettes
    assert {s.kind for s in silhouettes} <= {
        "stalagmite", "arch", "pillar",
    }
    assert decal_kinds("verdant_deep") == ("moss", "rubble")
    assert pattern_for_biome("verdant_deep") == "leaf"


# -- music citizenship ----------------------------------------------------------


def test_verdant_music_profile_and_committed_loop():
    profile = biome_music("verdant_deep")
    assert profile.instrument == "drowned harp"
    assert profile.root_midi == 44
    filename = layer_filename("verdant_deep", "arp")
    assert filename == "arp_verdant_deep.wav"
    assert filename in music_filenames()
    path = MUSIC_DIR / filename
    assert path.is_file()
    with wave.open(str(path), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == SAMPLE_RATE
        assert wav.getnframes() == int(8.0 * SAMPLE_RATE)
    # Deterministic render: the profile renders identically twice
    # and audibly differs from its mossy neighbour.
    first = render_layer("verdant_deep", "arp", sample_rate=8000, seconds=1.0)
    second = render_layer("verdant_deep", "arp", sample_rate=8000, seconds=1.0)
    assert first == second
    assert first != render_layer(
        "mossy_depths", "arp", sample_rate=8000, seconds=1.0
    )


# -- saves: derived, never stored -----------------------------------------------


def test_save_round_trip_at_verdant_depth_keeps_theme():
    game = Game(seed=42)
    game.level = 41
    game._generate_level()
    data = game.to_save_data()
    assert "biome" not in data
    loaded = Game.from_save_data(data)
    assert loaded.level == 41
    assert loaded.biome.key == "verdant_deep"
    assert loaded.biome.name == "The Verdant Deep"
