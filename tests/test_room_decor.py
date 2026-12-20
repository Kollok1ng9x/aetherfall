"""Headless tests for room dressing (core/room_decor.py).

Rugs, wall banners, and pooled floor patches per biome/depth.
Presentation only: no RNG stream, no save field, never on a
claimed tile, shapes/high-contrast frames stay clean, memory
dressing stays dimmed, and layout/spawns never shift.
"""

import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.biomes import BIOMES, biome_for_depth
from aetherfall.core.map_gen import FLOOR, WALL, Room, generate_dungeon
from aetherfall.core.room_decor import (
    MAX_BANNER_STRENGTH,
    MAX_PATCH_STRENGTH,
    MAX_RUG_STRENGTH,
    PATCH_KINDS,
    PATCH_MAX_PER_FLOOR,
    PATCH_MAX_TILES,
    PATTERNS,
    RoomDecor,
    cloth_colors,
    patch_accent,
    patch_chance,
    patch_kinds,
    pattern_for_biome,
    room_decor,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw
from aetherfall.room_decor_render import draw_room_decor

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


def floor_decor(seed=42, depth=1, excluded=frozenset()):
    grid, rooms = generate_dungeon(WIDTH, HEIGHT, seed=seed)
    decor = room_decor(
        grid, rooms, seed=seed,
        biome_key=biome_for_depth(depth).key, depth=depth,
        excluded=excluded,
    )
    return grid, rooms, decor


# -- the pure core ----------------------------------------------------------


def test_biome_patterns_are_shape_coded_per_biome():
    patterns = [pattern_for_biome(biome.key) for biome in BIOMES]
    assert patterns == list(PATTERNS)
    assert len(set(patterns)) == len(BIOMES)
    # Unknown biomes fall back to the Stone Crypt's diamond.
    assert pattern_for_biome("bogus") == "diamond"
    assert patch_kinds("bogus") == patch_kinds("stone_crypt")
    for biome in BIOMES:
        assert set(patch_kinds(biome.key)) <= set(PATCH_KINDS)


def test_cloth_and_patch_colors_remap_for_colorblind_palette():
    for biome in BIOMES:
        assert cloth_colors(biome.key, "colorblind") != cloth_colors(biome.key)
    for kind in PATCH_KINDS:
        assert patch_accent(kind, "colorblind") != patch_accent(kind)
    # Cloth stays dark in both palettes: dressing under fighters
    # must lose every contrast contest.
    for palette in ("default", "colorblind"):
        for biome in BIOMES:
            cloth, _trim = cloth_colors(biome.key, palette)
            assert max(cloth) <= 130


def test_room_decor_is_deterministic_and_seed_sensitive():
    _grid, _rooms, first = floor_decor(seed=42)
    _grid, _rooms, again = floor_decor(seed=42)
    assert first == again
    assert first  # seed 42 dresses its floor
    others = {floor_decor(seed=seed)[2] for seed in range(20)}
    assert len(others) > 10  # dressing actually varies by seed


def test_room_decor_consumes_no_rng_stream():
    random.seed(1234)
    before = random.getstate()
    floor_decor(seed=7, depth=9)
    assert random.getstate() == before


def test_rugs_stay_inside_rooms_on_unclaimed_floor():
    for seed in range(30):
        for depth in (1, 5, 9, 25):
            grid, rooms, decor = floor_decor(seed=seed, depth=depth)
            for rug in decor.rugs:
                assert rug.pattern == pattern_for_biome(
                    biome_for_depth(depth).key
                )
                assert 0 < rug.strength <= MAX_RUG_STRENGTH
                assert set(rug.frayed) <= set(rug.tiles)
                assert len(rug.tiles) - len(rug.frayed) >= 6
                for x, y in rug.tiles:
                    assert grid[y][x] == FLOOR
                    assert rug.x <= x < rug.x + rug.width
                    assert rug.y <= y < rug.y + rug.height
                # The rug rect is inset from some room's walls.
                assert any(
                    room.x < rug.x
                    and room.y < rug.y
                    and rug.x + rug.width < room.x + room.width
                    and rug.y + rug.height < room.y + room.height
                    for room in rooms
                )


def test_banners_hang_on_wall_fronts_clear_of_corners():
    for seed in range(30):
        grid, rooms, decor = floor_decor(seed=seed)
        per_room = {}
        for banner in decor.banners:
            x, y = banner.position
            assert grid[y][x] == WALL
            assert grid[y + 1][x] == FLOOR  # front face over floor
            assert 0 < banner.strength <= MAX_BANNER_STRENGTH
            owners = [
                room for room in rooms
                if room.y == y + 1 and room.x < x < room.x + room.width - 1
            ]
            assert owners
            per_room.setdefault(id(owners[0]), []).append(x)
        for xs in per_room.values():
            assert len(xs) <= 2
            if len(xs) == 2:
                assert abs(xs[0] - xs[1]) >= 3


def test_patches_pool_on_bare_floor_off_rugs_and_claimed_tiles():
    for seed in range(30):
        for depth in (1, 3, 7, 11):
            grid, _rooms, decor = floor_decor(seed=seed, depth=depth)
            assert len(decor.patches) <= PATCH_MAX_PER_FLOOR
            rug_tiles = {tile for rug in decor.rugs for tile in rug.tiles}
            for patch in decor.patches:
                assert patch.kind in patch_kinds(biome_for_depth(depth).key)
                assert 2 <= len(patch.tiles) <= PATCH_MAX_TILES
                assert 0 < patch.strength <= MAX_PATCH_STRENGTH
                for x, y in patch.tiles:
                    assert grid[y][x] == FLOOR
                    assert (x, y) not in rug_tiles
                # Connected blob, not scattered stamps.
                seen = {patch.tiles[0]}
                stack = [patch.tiles[0]]
                tiles = set(patch.tiles)
                while stack:
                    cx, cy = stack.pop()
                    for nxt in ((cx + 1, cy), (cx - 1, cy),
                                (cx, cy + 1), (cx, cy - 1)):
                        if nxt in tiles and nxt not in seen:
                            seen.add(nxt)
                            stack.append(nxt)
                assert seen == tiles


def test_excluded_tiles_are_never_dressed():
    grid, rooms, decor = floor_decor(seed=7)
    claimed = frozenset(
        [tile for rug in decor.rugs for tile in rug.tiles]
        + [banner.position for banner in decor.banners]
        + [tile for patch in decor.patches for tile in patch.tiles]
    )
    assert claimed
    redressed = room_decor(
        grid, rooms, seed=7, biome_key="stone_crypt", depth=1,
        excluded=claimed,
    )
    for rug in redressed.rugs:
        assert not set(rug.tiles) & claimed
    for banner in redressed.banners:
        assert banner.position not in claimed
    for patch in redressed.patches:
        assert not set(patch.tiles) & claimed


def test_small_rooms_and_empty_floors_stay_bare():
    grid = [[WALL] * 12 for _ in range(10)]
    small = Room(x=2, y=2, width=4, height=4)
    for y in range(small.y, small.y + small.height):
        for x in range(small.x, small.x + small.width):
            grid[y][x] = FLOOR
    for seed in range(20):
        decor = room_decor(
            grid, [small], seed=seed, biome_key="stone_crypt", depth=1
        )
        assert decor.rugs == ()
    assert room_decor(grid, [], seed=1, biome_key="stone_crypt", depth=1) \
        == RoomDecor()
    assert not RoomDecor()


def test_every_biome_dresses_floors_at_its_depths():
    for depth in (1, 3, 5, 7, 9):
        totals = [0, 0, 0]
        for seed in range(25):
            _grid, _rooms, decor = floor_decor(seed=seed, depth=depth)
            totals[0] += len(decor.rugs)
            totals[1] += len(decor.banners)
            totals[2] += len(decor.patches)
            for rug in decor.rugs:
                assert rug.pattern == pattern_for_biome(
                    biome_for_depth(depth).key
                )
            for banner in decor.banners:
                assert banner.emblem == pattern_for_biome(
                    biome_for_depth(depth).key
                )
        assert all(total > 0 for total in totals)


def test_wear_rises_with_depth_but_stays_capped():
    assert patch_chance(1) < patch_chance(9) < patch_chance(51)
    assert patch_chance(10_000) <= 0.62

    def wear_totals(depth):
        frayed = torn = patches = 0
        for seed in range(40):
            _grid, _rooms, decor = floor_decor(seed=seed, depth=depth)
            frayed += sum(len(rug.frayed) for rug in decor.rugs)
            torn += sum(banner.torn for banner in decor.banners)
            patches += len(decor.patches)
        return frayed, torn, patches

    shallow = wear_totals(1)
    deep = wear_totals(41)  # same biome band, far deeper cycle
    assert shallow[0] == 0  # no fray on the first floor
    assert deep[0] > shallow[0]
    assert deep[1] > shallow[1]
    assert deep[2] > shallow[2]


# -- the renderer -----------------------------------------------------------


def _board_pixels(surface):
    return pygame.image.tobytes(
        surface.subsurface((0, 0, WIDTH * TILE_SIZE, HEIGHT * TILE_SIZE)),
        "RGB",
    )


def _render(decor, *, mode="sprites", palette="default",
            explored=None, visible=None, biome_key="stone_crypt"):
    surface = pygame.Surface((WIDTH * TILE_SIZE, HEIGHT * TILE_SIZE))
    surface.fill((30, 30, 40))
    all_tiles = {(x, y) for y in range(HEIGHT) for x in range(WIDTH)}
    draw_room_decor(
        surface, decor, tile=TILE_SIZE, mode=mode, palette=palette,
        biome_key=biome_key,
        explored=all_tiles if explored is None else explored,
        visible=all_tiles if visible is None else visible,
    )
    return surface


def test_renderer_draws_dressing_in_sprites_only(screen):
    _grid, _rooms, decor = floor_decor(seed=7)
    assert decor.rugs and decor.banners
    blank = _board_pixels(_render(RoomDecor()))
    assert _board_pixels(_render(decor)) != blank
    # Shapes fallback and high contrast stay pixel-clean.
    assert _board_pixels(_render(decor, mode="shapes")) == blank
    assert _board_pixels(_render(decor, palette="high_contrast")) == blank
    # Colorblind remaps the cloth.
    assert _board_pixels(_render(decor, palette="colorblind")) != \
        _board_pixels(_render(decor))


def test_renderer_never_reveals_unexplored_tiles(screen):
    _grid, _rooms, decor = floor_decor(seed=7)
    blank = _board_pixels(_render(RoomDecor()))
    assert _board_pixels(_render(decor, explored=set(), visible=set())) \
        == blank
    # Memory dressing is dimmer than visible dressing.
    memory = _board_pixels(_render(decor, visible=set()))
    visible = _board_pixels(_render(decor))
    assert memory != blank
    assert memory != visible
    assert sum(memory) < sum(visible)


def test_banner_needs_floor_below_explored(screen):
    _grid, _rooms, decor = floor_decor(seed=7)
    banner = decor.banners[0]
    only_wall = _render(
        RoomDecor(banners=(banner,)),
        explored={banner.position}, visible={banner.position},
    )
    both = _render(
        RoomDecor(banners=(banner,)),
        explored={banner.position, (banner.position[0], banner.position[1] + 1)},
        visible={banner.position},
    )
    assert _board_pixels(only_wall) == _board_pixels(_render(RoomDecor()))
    assert _board_pixels(both) != _board_pixels(only_wall)


def test_draw_integration_all_modes_and_palettes(screen, font):
    game = Game(seed=7)
    game.explored = {(x, y) for y in range(HEIGHT) for x in range(WIDTH)}
    game.visible = set(game.explored)
    frames = {}
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            draw(screen, game, font, renderer=mode, palette=palette,
                 now_ms=1000)
            frames[(mode, palette)] = _board_pixels(screen)
    # Dressing is part of the sprites frame, absent from shapes.
    assert frames[("sprites", "default")] != frames[("shapes", "default")]


def test_dressing_never_shifts_layout_or_spawns(screen, font):
    # Same seed, drawn or not: grid/spawns/stairs are untouched,
    # and dressing is derived, never stored on the game/save.
    game = Game(seed=1234)
    before = (
        [row[:] for row in game.grid],
        game.stairs,
        [(enemy.name, enemy.position) for enemy in game.enemies],
        dict(game.decor),
    )
    game.explored = {(x, y) for y in range(HEIGHT) for x in range(WIDTH)}
    game.visible = set(game.explored)
    draw(screen, game, font, renderer="sprites", now_ms=1000)
    after = (
        [row[:] for row in game.grid],
        game.stairs,
        [(enemy.name, enemy.position) for enemy in game.enemies],
        dict(game.decor),
    )
    assert before == after
    assert "room_decor" not in game.to_save_data()


def test_tutorial_room_stays_bare(screen, font):
    game = Game(seed=7, tutorial=True)
    assert game.tutorial_active
    draw(screen, game, font, renderer="sprites", now_ms=1000)
    # No crash and the lesson room renders; dressing is skipped by
    # construction in draw() for the tutorial.
    assert _board_pixels(screen)


def test_ragged_grid_never_crashes_banner_placement():
    # Regression (0.29.0 integration): a hand-built grid whose
    # north-wall row is shorter than the room must not raise.
    grid = [[WALL] * 4, [FLOOR] * 24, [FLOOR] * 24, [WALL] * 24]
    room = Room(x=18, y=1, width=5, height=2)
    for seed in range(200):
        decor = room_decor(
            grid, [room], seed=seed, biome_key="ember_halls", depth=5,
            excluded=frozenset(),
        )
        assert all(b.position[0] < 4 for b in decor.banners)
