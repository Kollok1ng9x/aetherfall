"""Performance pass 2 caches: pixel identity + cache behavior.

Profile (seed 1234, tools/frame_time.py): the effects scene sat
over the 33.3 ms budget because every one of the 1,232 board
tiles was fully redrawn each frame (decals included), the menu
rebuilt fonts/text/backdrop per frame, the HUD re-read item JSON
per frame, and per-floor decoration (torches/grates/room decor)
was re-resolved per frame. Pass 2 caches the static parts; these
tests lock that cached draws are pixel-identical to fresh draws
and that the caches key on everything the pixels depend on.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import menu_render, sprites
from aetherfall.core.biomes import biome_for_depth
from aetherfall.core.fov import compute_fov
from aetherfall.core.light_shafts import grate_positions
from aetherfall.core.map_gen import grid_fingerprint
from aetherfall.core.room_decor import room_decor
from aetherfall.core.title_backdrop import backdrop_tiles, title_backdrop
from aetherfall.core.visuals import wall_torch_positions
from aetherfall.main import Game, _load_data, draw, load_item_templates


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((1056, 848))
    yield
    pygame.quit()


def _bytes(surface):
    return pygame.image.tobytes(surface, "RGB")


def _tile_bytes(**kwargs):
    surface = pygame.Surface((24, 24))
    sprites.draw_tile(surface, 0, 0, kwargs.pop("tile_value", 0),
                      tile=24, mode=sprites.RENDERER_SPRITES, **kwargs)
    return _bytes(surface)


@pytest.mark.parametrize("kwargs", [
    # Unseen, explored memory floor/wall, neutral visible.
    {"visible": False, "explored": False},
    {"visible": False, "explored": True},
    {"visible": False, "explored": True, "tile_value": 1},
    {"visible": False, "explored": True, "tile_value": 1,
     "front_face": True},
    {"visible": True, "explored": True},
    {"visible": True, "explored": True, "tile_value": 1,
     "front_face": True, "ao": ("left", "top")},
    {"visible": False, "explored": True, "biome": biome_for_depth(5),
     "depth": 5},
    {"visible": False, "explored": True, "palette": "colorblind"},
])
def test_cached_tile_matches_fresh_draw(kwargs):
    sprites._clear_tile_cache()
    fresh = _tile_bytes(**kwargs)
    assert sprites._TILE_SURFACES  # first draw populated the cache
    assert _tile_bytes(**kwargs) == fresh  # hit is pixel-identical
    sprites._clear_tile_cache()
    assert _tile_bytes(**kwargs) == fresh


def test_lit_visible_tile_is_not_cached():
    sprites._clear_tile_cache()
    dim = _tile_bytes(visible=True, explored=True, brightness=0.6,
                      warmth=0.2)
    assert not sprites._TILE_SURFACES
    bright = _tile_bytes(visible=True, explored=True, brightness=1.1,
                         warmth=0.4)
    assert dim != bright  # flicker still moves the pixels


def test_memory_and_unseen_do_not_share_a_cache_entry():
    sprites._clear_tile_cache()
    unseen = _tile_bytes(visible=False, explored=False)
    memory = _tile_bytes(visible=False, explored=True)
    assert unseen != memory
    assert _tile_bytes(visible=False, explored=False) == unseen


def test_full_frame_repeat_draw_is_pixel_identical():
    game = Game(seed=1234)
    game.explored = {(x, y) for y in range(28) for x in range(44)}
    font = pygame.font.SysFont(None, 20)
    sprites._clear_tile_cache()
    first = pygame.Surface((1056, 848))
    draw(first, game, font, now_ms=5000)
    second = pygame.Surface((1056, 848))
    draw(second, game, font, now_ms=5000)
    assert _bytes(first) == _bytes(second)


def test_minimap_base_cache_tracks_explored():
    game = Game(seed=1234)
    font = pygame.font.SysFont(None, 20)
    rect = sprites.minimap_rect(44, 28, 44 * 24, 28 * 24)

    def render(explored):
        markers = game.minimap_markers()
        markers["explored"] = explored
        surface = pygame.Surface((1056, 848))
        sprites.draw_minimap(
            surface, game.grid, markers, font, rect=rect,
            mode=sprites.RENDERER_SPRITES, now_ms=5000,
        )
        return _bytes(surface)

    sprites._clear_tile_cache()
    one = render(set(game.explored))
    assert sprites._MINIMAP_BASES
    assert render(set(game.explored)) == one
    everything = {(x, y) for y in range(28) for x in range(44)}
    assert render(everything) != one


def test_cached_sys_font_survives_pygame_restart():
    font = sprites.cached_sys_font(20, bold=True)
    assert sprites.cached_sys_font(20, bold=True) is font
    pygame.quit()
    pygame.init()
    pygame.display.set_mode((1056, 848))
    rebuilt = sprites.cached_sys_font(20, bold=True)
    assert rebuilt is not font
    assert rebuilt.size("Aetherfall")[0] > 0
    text = sprites.cached_text(rebuilt, "Aetherfall", (255, 255, 255))
    assert sprites.cached_text(rebuilt, "Aetherfall",
                               (255, 255, 255)) is text
    assert sprites.cached_text_width(rebuilt, "Aetherfall") == \
        rebuilt.size("Aetherfall")[0]


def test_menu_repeat_draw_is_pixel_identical():
    game = Game(seed=1234, choosing_difficulty=True)
    font = pygame.font.SysFont(None, 20)
    frames = []
    for _ in range(2):
        surface = pygame.Surface((1056, 848))
        draw(surface, game, font, now_ms=5000)
        frames.append(_bytes(surface))
    assert frames[0] == frames[1]
    assert menu_render._ALPHA_SURFACES  # overlay/specks cached


def test_data_files_load_once():
    _load_data.cache_clear()
    first = _load_data("items.json")
    assert first is _load_data("items.json")
    assert load_item_templates()  # HUD path uses the cached parse
    assert _load_data("no-such-file.json") is None


def test_backdrop_tiles_cached_and_stable():
    assert backdrop_tiles(1056, 672) is backdrop_tiles(1056, 672)
    panel = (300, 100, 456, 400)
    one = title_backdrop((1056, 672), panel, 5000)
    two = title_backdrop((1056, 672), panel, 5000)
    assert one == two
    assert [t.center for t in one.torches] == \
        [t.center for t in two.torches]


def test_decor_resolution_cached_by_fingerprint():
    game = Game(seed=1234)
    torches = wall_torch_positions(game.grid, game._level_seed())
    assert wall_torch_positions(game.grid, game._level_seed()) is torches
    grates = grate_positions(game.grid, game._level_seed(),
                             exclude=torches)
    assert grate_positions(game.grid, game._level_seed(),
                           exclude=list(torches)) is grates
    decor = room_decor(game.grid, game.rooms, seed=game._level_seed(),
                       biome_key="crypt", depth=1)
    assert room_decor(game.grid, game.rooms, seed=game._level_seed(),
                      biome_key="crypt", depth=1) is decor
    # A changed grid is a different floor: no stale answers.
    changed = [row[:] for row in game.grid]
    changed[1][1] = 1 - changed[1][1]
    assert grid_fingerprint(changed) != grid_fingerprint(game.grid)


def test_fov_unchanged_on_sample_grids():
    open_grid = [[0] * 15 for _ in range(15)]
    visible = compute_fov(open_grid, (7, 7), 4)
    assert (7, 7) in visible and (7, 3) in visible
    assert (7, 2) not in visible  # beyond radius
    walled = [row[:] for row in open_grid]
    for y in range(15):
        walled[y][9] = 1
    visible = compute_fov(walled, (7, 7), 8)
    assert (9, 7) in visible       # the wall face itself
    assert (11, 7) not in visible  # shadowed behind it
    assert compute_fov([], (0, 0), 8) == {(0, 0)}
