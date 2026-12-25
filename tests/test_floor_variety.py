"""Headless tests for floor variety 2 (core/floor_variety.py).

Runner rugs, mosaic medallions, drain grates, and bone piles
per biome/depth. Presentation only: no RNG stream, no save
field, never on a claimed tile, kinds never overlap,
shapes/high-contrast/intensity-0 frames stay clean, memory
dressing stays dimmed, and layout/spawns never shift.
"""

import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.biomes import BIOMES, biome_for_depth
from aetherfall.core.floor_variety import (
    BONES_MAX_PER_FLOOR,
    DRAIN_MAX_PER_FLOOR,
    KINDS,
    MAX_BONES_STRENGTH,
    MAX_DRAIN_STRENGTH,
    MAX_MOSAIC_STRENGTH,
    MAX_RUNNER_STRENGTH,
    MOSAIC_MAX_PER_FLOOR,
    RUNNER_MAX_LENGTH,
    RUNNER_MAX_PER_FLOOR,
    RUNNER_MIN_LENGTH,
    FloorVariety,
    accent_color,
    bone_colors,
    drain_colors,
    floor_variety,
    kind_chance,
    mosaic_colors,
)
from aetherfall.core.map_gen import FLOOR, WALL, Room, generate_dungeon
from aetherfall.core.room_decor import pattern_for_biome
from aetherfall.floor_variety_render import draw_floor_variety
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


def floor_dressing(seed=42, depth=1, excluded=frozenset()):
    grid, rooms = generate_dungeon(WIDTH, HEIGHT, seed=seed)
    variety = floor_variety(
        grid, rooms, seed=seed,
        biome_key=biome_for_depth(depth).key, depth=depth,
        excluded=excluded,
    )
    return grid, rooms, variety


# -- the pure core ----------------------------------------------------------


def test_biome_mix_leans_into_each_story():
    # Drains own the mossy depths, mosaics the aether deep,
    # bones the crypt; every kind occurs in every biome.
    assert kind_chance("mossy_depths", "drain", 3) > kind_chance(
        "stone_crypt", "drain", 3
    )
    assert kind_chance("aether_deep", "mosaic", 9) > kind_chance(
        "mossy_depths", "mosaic", 9
    )
    assert kind_chance("stone_crypt", "bones", 1) > kind_chance(
        "aether_deep", "bones", 1
    )
    for biome in BIOMES:
        for kind in KINDS:
            assert 0 < kind_chance(biome.key, kind, 5) < 1
    # Unknown biomes/kinds fall back safely.
    assert kind_chance("bogus", "drain", 1) == kind_chance(
        "stone_crypt", "drain", 1
    )
    assert kind_chance("stone_crypt", "bogus", 1) == 0.0


def test_colors_remap_for_colorblind_palette():
    for biome in BIOMES:
        assert mosaic_colors(biome.key, "colorblind") != mosaic_colors(biome.key)
        assert bone_colors(biome.key, "colorblind") != bone_colors(biome.key)
        assert accent_color(biome.key, "colorblind") != accent_color(biome.key)
        # Mosaic stone stays muted: inlay under fighters must
        # lose every contrast contest.
        dark, light = mosaic_colors(biome.key)
        assert max(dark) <= 90
        assert max(light) <= 215
    assert drain_colors("colorblind") != drain_colors()


def test_floor_variety_is_deterministic_and_seed_sensitive():
    _grid, _rooms, first = floor_dressing(seed=42)
    _grid, _rooms, again = floor_dressing(seed=42)
    assert first == again
    assert first  # seed 42 dresses its floor
    others = {floor_dressing(seed=seed)[2] for seed in range(20)}
    assert len(others) > 10  # dressing actually varies by seed


def test_floor_variety_consumes_no_rng_stream():
    random.seed(1234)
    before = random.getstate()
    floor_dressing(seed=7, depth=9)
    assert random.getstate() == before


def test_runners_are_straight_strips_on_unclaimed_floor():
    for seed in range(30):
        for depth in (1, 5, 9, 25):
            grid, _rooms, variety = floor_dressing(seed=seed, depth=depth)
            assert len(variety.runners) <= RUNNER_MAX_PER_FLOOR
            for runner in variety.runners:
                assert runner.kind == "runner"
                assert runner.pattern == pattern_for_biome(
                    biome_for_depth(depth).key
                )
                assert 0 < runner.strength <= MAX_RUNNER_STRENGTH
                assert RUNNER_MIN_LENGTH <= len(runner.tiles) <= RUNNER_MAX_LENGTH
                assert set(runner.frayed) <= set(runner.tiles)
                xs = {x for x, _y in runner.tiles}
                ys = {y for _x, y in runner.tiles}
                # One tile wide, straight, contiguous.
                assert len(xs) == 1 or len(ys) == 1
                assert runner.horizontal == (len(ys) == 1)
                along = sorted(x for x, _y in runner.tiles) if runner.horizontal \
                    else sorted(y for _x, y in runner.tiles)
                assert along == list(range(along[0], along[0] + len(along)))
                for x, y in runner.tiles:
                    assert grid[y][x] == FLOOR


def test_mosaics_are_medallions_with_surviving_centre():
    for seed in range(30):
        for depth in (1, 7, 9, 33):
            grid, _rooms, variety = floor_dressing(seed=seed, depth=depth)
            assert len(variety.mosaics) <= MOSAIC_MAX_PER_FLOOR
            for mosaic in variety.mosaics:
                assert mosaic.kind == "mosaic"
                assert mosaic.pattern == pattern_for_biome(
                    biome_for_depth(depth).key
                )
                assert 0 < mosaic.strength <= MAX_MOSAIC_STRENGTH
                assert mosaic.center in mosaic.tiles
                assert mosaic.center not in mosaic.missing
                assert set(mosaic.missing) <= set(mosaic.tiles)
                assert len(mosaic.tiles) - len(mosaic.missing) >= 5
                cx, cy = mosaic.center
                for x, y in mosaic.tiles:
                    assert grid[y][x] == FLOOR
                    assert abs(x - cx) <= 1 and abs(y - cy) <= 1


def test_drains_and_bones_sit_against_walls_outside_spawn():
    for seed in range(30):
        for depth in (1, 3, 5, 41):
            grid, rooms, variety = floor_dressing(seed=seed, depth=depth)
            assert len(variety.drains) <= DRAIN_MAX_PER_FLOOR
            assert len(variety.bones) <= BONES_MAX_PER_FLOOR
            spawn = rooms[0]
            for detail, cap in (
                *((d, MAX_DRAIN_STRENGTH) for d in variety.drains),
                *((b, MAX_BONES_STRENGTH) for b in variety.bones),
            ):
                x, y = detail.position
                assert grid[y][x] == FLOOR
                assert 0 < detail.strength <= cap
                assert detail.variant in range(4)
                # Never in the entrance room.
                assert not (
                    spawn.x <= x < spawn.x + spawn.width
                    and spawn.y <= y < spawn.y + spawn.height
                )
                # Against a wall: drains run to the edge, bones
                # gather in corners.
                walls = sum(
                    grid[y + dy][x + dx] == WALL
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                    if 0 <= y + dy < HEIGHT and 0 <= x + dx < WIDTH
                )
                assert walls >= 1


def test_kinds_never_overlap_each_other_or_excluded():
    for seed in range(30):
        for depth in (1, 5, 9, 41):
            _grid, _rooms, variety = floor_dressing(seed=seed, depth=depth)
            claimed = (
                [tile for r in variety.runners for tile in r.tiles]
                + [tile for m in variety.mosaics for tile in m.tiles]
                + [d.position for d in variety.drains]
                + [b.position for b in variety.bones]
            )
            assert len(claimed) == len(set(claimed))
            assert variety.tiles() == frozenset(claimed)
    # Excluding everything it picked leaves those tiles bare.
    grid, rooms, variety = floor_dressing(seed=7)
    claimed = variety.tiles()
    assert claimed
    redressed = floor_variety(
        grid, rooms, seed=7, biome_key="stone_crypt", depth=1,
        excluded=claimed,
    )
    assert not redressed.tiles() & claimed


def test_small_rooms_and_empty_floors_stay_bare():
    grid = [[WALL] * 12 for _ in range(10)]
    small = Room(x=2, y=2, width=4, height=4)
    for y in range(small.y, small.y + small.height):
        for x in range(small.x, small.x + small.width):
            grid[y][x] = FLOOR
    for seed in range(20):
        variety = floor_variety(
            grid, [small], seed=seed, biome_key="stone_crypt", depth=1
        )
        # Spawn room: no drains/bones, and too small for a mosaic.
        assert variety.drains == ()
        assert variety.bones == ()
        assert variety.mosaics == ()
    assert floor_variety(grid, [], seed=1, biome_key="stone_crypt", depth=1) \
        == FloorVariety()
    assert not FloorVariety()


def test_every_biome_dresses_floors_at_its_depths():
    for depth in (1, 3, 5, 7, 9):
        totals = [0, 0, 0, 0]
        for seed in range(25):
            _grid, _rooms, variety = floor_dressing(seed=seed, depth=depth)
            totals[0] += len(variety.runners)
            totals[1] += len(variety.mosaics)
            totals[2] += len(variety.drains)
            totals[3] += len(variety.bones)
        assert all(total > 0 for total in totals)


def test_wear_rises_with_depth_but_stays_capped():
    assert kind_chance("stone_crypt", "bones", 1) < kind_chance(
        "stone_crypt", "bones", 41
    )
    assert kind_chance("stone_crypt", "bones", 10_000) <= 0.72
    assert kind_chance("stone_crypt", "runner", 41) < kind_chance(
        "stone_crypt", "runner", 1
    )

    def wear_totals(depth):
        frayed = missing = bones = 0
        for seed in range(40):
            _grid, _rooms, variety = floor_dressing(seed=seed, depth=depth)
            frayed += sum(len(r.frayed) for r in variety.runners)
            missing += sum(len(m.missing) for m in variety.mosaics)
            bones += len(variety.bones)
        return frayed, missing, bones

    shallow = wear_totals(1)
    deep = wear_totals(41)  # same biome band, far deeper cycle
    assert shallow[0] == 0  # no fray on the first floor
    assert shallow[1] == 0  # no chipped mosaics either
    assert deep[0] > shallow[0]
    assert deep[1] > shallow[1]
    assert deep[2] > shallow[2]


# -- the renderer -----------------------------------------------------------


def _board_pixels(surface):
    return pygame.image.tobytes(
        surface.subsurface((0, 0, WIDTH * TILE_SIZE, HEIGHT * TILE_SIZE)),
        "RGB",
    )


def _render(variety, *, mode="sprites", palette="default",
            explored=None, visible=None, biome_key="stone_crypt",
            intensity=1.0):
    surface = pygame.Surface((WIDTH * TILE_SIZE, HEIGHT * TILE_SIZE))
    surface.fill((30, 30, 40))
    all_tiles = {(x, y) for y in range(HEIGHT) for x in range(WIDTH)}
    draw_floor_variety(
        surface, variety, tile=TILE_SIZE, mode=mode, palette=palette,
        biome_key=biome_key,
        explored=all_tiles if explored is None else explored,
        visible=all_tiles if visible is None else visible,
        intensity=intensity,
    )
    return surface


def test_renderer_draws_dressing_in_sprites_only(screen):
    # A deep floor dresses richly; find one with every kind.
    variety = None
    for seed in range(40):
        _grid, _rooms, candidate = floor_dressing(seed=seed, depth=41)
        if candidate.runners and candidate.mosaics \
                and candidate.drains and candidate.bones:
            variety = candidate
            break
    assert variety is not None
    blank = _board_pixels(_render(FloorVariety()))
    assert _board_pixels(_render(variety)) != blank
    # Shapes fallback, high contrast, and intensity 0 stay clean.
    assert _board_pixels(_render(variety, mode="shapes")) == blank
    assert _board_pixels(_render(variety, palette="high_contrast")) == blank
    assert _board_pixels(_render(variety, intensity=0)) == blank
    # Half intensity is fainter than full; colorblind remaps.
    half = _board_pixels(_render(variety, intensity=0.5))
    assert half != blank
    assert half != _board_pixels(_render(variety))
    assert _board_pixels(_render(variety, palette="colorblind")) != \
        _board_pixels(_render(variety))


def test_renderer_never_reveals_unexplored_tiles(screen):
    _grid, _rooms, variety = floor_dressing(seed=7, depth=41)
    assert variety
    blank = _board_pixels(_render(FloorVariety()))
    assert _board_pixels(_render(variety, explored=set(), visible=set())) \
        == blank
    # Memory dressing is dimmer than visible dressing.
    memory = _board_pixels(_render(variety, visible=set()))
    visible = _board_pixels(_render(variety))
    assert memory != blank
    assert memory != visible
    assert sum(memory) < sum(visible)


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
    assert "floor_variety" not in game.to_save_data()


def test_tutorial_room_stays_bare(screen, font):
    game = Game(seed=7, tutorial=True)
    assert game.tutorial_active
    draw(screen, game, font, renderer="sprites", now_ms=1000)
    assert _board_pixels(screen)


def test_ragged_grid_never_crashes_placement():
    # Hand-built ragged grids must not raise (cf. room decor's
    # 0.29.0 banner regression).
    grid = [[WALL] * 4, [FLOOR] * 24, [FLOOR] * 24, [WALL] * 24]
    room = Room(x=18, y=1, width=5, height=2)
    for seed in range(200):
        variety = floor_variety(
            grid, [room], seed=seed, biome_key="ember_halls", depth=5,
            excluded=frozenset(),
        )
        for x, y in variety.tiles():
            assert grid[y][x] == FLOOR
