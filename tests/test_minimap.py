"""Explored-tile minimap (#12): reveal rules and headless rendering."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.aether_font import AetherFont
from aetherfall.core.biomes import BIOMES, biome_for_depth
from aetherfall.core.minimap import (
    COLOR_BORDER,
    COLOR_PANEL,
    HERO_PULSE_PERIOD_MS,
    HERO_RADIUS_MAX,
    HERO_RADIUS_STEADY,
    MARKER_SHAPES,
    biome_border_color,
    contrast_ratio,
    hero_marker_radius,
    layout,
    marker_points,
    minimap_label,
    relative_luminance,
    tile_color,
)
from aetherfall.core.palette import semantic_color
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw
from aetherfall.sprites import (
    COLOR_MINIMAP_BOSS,
    COLOR_MINIMAP_HERO,
    COLOR_MINIMAP_PANEL,
    COLOR_MINIMAP_STAIRS,
    MINIMAP_SCALE,
    draw_minimap,
    minimap_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def make_screen():
    return pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )


def minimap_pixel(screen, game, position):
    """Center pixel of one tile on the drawn minimap."""
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    x = rect[0] + 4 + position[0] * MINIMAP_SCALE + MINIMAP_SCALE // 2
    y = rect[1] + 18 + position[1] * MINIMAP_SCALE + MINIMAP_SCALE // 2
    return screen.get_at((x, y))[:3]


def test_markers_only_reveal_explored_stairs():
    game = Game(seed=42)
    markers = game.minimap_markers()
    assert markers["hero"] == game.player.position
    assert markers["explored"] == game.explored
    if game.stairs not in game.explored:
        assert markers["stairs"] is None
    game.explored.add(game.stairs)
    assert game.minimap_markers()["stairs"] == game.stairs
    # No enemy/item markers exist at all; traps mark only once
    # revealed and explored (none are revealed at spawn), and
    # shrines only once explored (none spawn on level 1).
    assert set(markers) == {
        "explored", "visible", "hero", "stairs", "boss", "bounty",
        "traps", "doors",
        "shrines", "ward_shrines", "forge_shrines", "chest", "features", "secrets",
        "seasonal",

        "forges",

        "merchant",

        "tinker",

        "cartographer",

        "alchemist",

        "beastmaster",

        "jeweler",

        "portals",

        "campfires",

        "god_shrines",

        "aether_font",

        "wishing_well",

        "npcs",
    }
    assert markers["chest"] is None
    assert markers["secrets"] == []
    assert markers["npcs"] == []

    assert markers["traps"] == []
    assert markers["shrines"] == []
    assert markers["ward_shrines"] == []
    assert markers["forge_shrines"] == []
    assert markers["features"] == []  # Stone Crypt has none

    assert markers["god_shrines"] == []

    # Fonts start at level 2: no marker on the first floor.
    assert markers["aether_font"] is None

    # No bounty quest on the first floor: no crosshair.
    assert markers["bounty"] is None

    # No seasonal event by default: no offering marker.
    assert markers["seasonal"] == []


def test_boss_marker_rules():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None
    # Unexplored boss room: no marker, no leak.
    game.explored = {game.player.position}
    game.visible = {game.player.position}
    assert game.minimap_markers()["boss"] is None
    # Stairs explored but boss unseen: mark the boss room (stairs),
    # not the boss's exact tile.
    game.explored.add(game.stairs)
    if boss.position not in game.visible:
        assert game.minimap_markers()["boss"] == game.stairs
    # Boss currently visible: exact tile.
    game.visible.add(boss.position)
    game.explored.add(boss.position)
    assert game.minimap_markers()["boss"] == boss.position
    # Dead boss: no marker.
    boss.hp = 0
    assert game.minimap_markers()["boss"] is None


def test_unexplored_tiles_stay_dark_and_explored_tiles_draw():
    game = Game(seed=42)
    font = pygame.font.SysFont(None, 20)
    unseen = next(
        (x, y)
        for y in range(GRID_HEIGHT)
        for x in range(GRID_WIDTH)
        if (x, y) not in game.explored
    )
    for mode in ("sprites", "shapes"):
        screen = make_screen()
        draw(screen, game, font, renderer=mode)
        assert minimap_pixel(screen, game, unseen) == COLOR_MINIMAP_PANEL
        explored_floor = next(
            pos for pos in game.explored if pos != game.player.position
        )
        assert minimap_pixel(screen, game, explored_floor) != COLOR_MINIMAP_PANEL


def test_hero_stairs_boss_markers_render_in_both_modes():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    # Reveal stairs + boss so all markers are eligible.
    game.explored.update({game.stairs, boss.position})
    game.visible.update({game.stairs, boss.position})
    font = pygame.font.SysFont(None, 20)
    for mode in ("sprites", "shapes"):
        screen = make_screen()
        draw(screen, game, font, renderer=mode)
        assert minimap_pixel(screen, game, game.player.position) == COLOR_MINIMAP_HERO
        rect = minimap_rect(
            GRID_WIDTH,
            GRID_HEIGHT,
            GRID_WIDTH * TILE_SIZE,
            GRID_HEIGHT * TILE_SIZE,
        )
        # Stairs ">" chevron vertex is white (boss star may overlay
        # the stairs tile only when the boss stands there; it does
        # not).
        if game.stairs != boss.position:
            sx = (
                rect[0] + 4 + game.stairs[0] * MINIMAP_SCALE
                + MINIMAP_SCALE // 2
            )
            sy = (
                rect[1] + 18 + game.stairs[1] * MINIMAP_SCALE
                + MINIMAP_SCALE // 2
            )
            assert screen.get_at((sx + 4, sy))[:3] == COLOR_MINIMAP_STAIRS
        # Boss star: a pixel 6px above the boss center (top point).
        cx = rect[0] + 4 + boss.position[0] * MINIMAP_SCALE + MINIMAP_SCALE // 2
        cy = rect[1] + 18 + boss.position[1] * MINIMAP_SCALE + MINIMAP_SCALE // 2
        assert screen.get_at((cx, cy - 6))[:3] == COLOR_MINIMAP_BOSS


def test_minimap_rect_fits_hud_without_covering_log():
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    left, top, width, height = rect
    assert left + width <= GRID_WIDTH * TILE_SIZE
    assert top + height <= GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT
    # Log lines start at x=8 on the left; the panel stays right.
    assert left > GRID_WIDTH * TILE_SIZE // 2


def test_draw_minimap_ignores_out_of_bounds_explored():
    game = Game(seed=42)
    font = pygame.font.SysFont(None, 20)
    screen = make_screen()
    markers = game.minimap_markers()
    markers["explored"] = set(markers["explored"]) | {(999, 999), (-1, 0)}
    draw_minimap(
        screen,
        game.grid,
        markers,
        font,
        rect=minimap_rect(
            GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
        ),
        mode="sprites",
    )


# -- minimap polish: shape markers, framed panel, pulse ----------------


def test_marker_shapes_are_all_distinct():
    # Identity by silhouette, never color alone: no two marker
    # kinds share a shape name.
    assert len(set(MARKER_SHAPES.values())) == len(MARKER_SHAPES)
    assert MARKER_SHAPES["hero"] == "filled_diamond"
    assert MARKER_SHAPES["stairs"] == "chevron_right"
    assert MARKER_SHAPES["boss"] == "star_outline"


def test_marker_points_geometry():
    center = (20, 20)
    hero = marker_points("hero", center, 4)
    assert hero == ((20, 16), (24, 20), (20, 24), (16, 20))
    stairs = marker_points("stairs", center, 4)
    # ">" chevron: vertex rightmost, arms trailing left.
    assert stairs[1] == (24, 20)
    assert stairs[0][0] < stairs[1][0] and stairs[2][0] < stairs[1][0]
    assert stairs[0][1] < 20 < stairs[2][1]
    door = marker_points("door", center, 3)
    assert door == ((17, 17), (23, 17), (23, 23), (17, 23))
    shrine = marker_points("shrine", center, 4)
    ward = marker_points("ward_shrine", center, 4)
    assert shrine[0] == (20, 16)  # apex up
    assert ward[0] == (20, 24)  # apex down: kinds differ by shape
    boss = marker_points("boss", center, 6)
    assert len(boss) == 16  # eight-point star, hollow
    assert boss[0] == (20, 14)
    assert center not in boss
    trap = marker_points("trap", center, 2)
    assert trap == ((18, 18), (22, 22), (18, 22), (22, 18))
    assert marker_points("trap_spent", center, 2) == (center,)
    with pytest.raises(ValueError):
        marker_points("enemy", center, 3)


def test_hero_pulse_is_slow_bounded_and_steady_under_reduced_motion():
    assert HERO_PULSE_PERIOD_MS >= 1000  # at most 1 Hz
    radii = [hero_marker_radius(t) for t in range(0, 4801, 25)]
    assert set(radii) <= {HERO_RADIUS_STEADY, HERO_RADIUS_MAX}
    assert HERO_RADIUS_MAX in radii and HERO_RADIUS_STEADY in radii
    # Deterministic and periodic: same clock, same radius.
    for t in (0, 137, 400, 999, 1600):
        assert hero_marker_radius(t) == hero_marker_radius(
            t + HERO_PULSE_PERIOD_MS
        )
    # Reduced motion pins the steady radius at every clock value.
    assert {
        hero_marker_radius(t, reduced_motion=True)
        for t in range(0, 10000, 137)
    } == {HERO_RADIUS_STEADY}


def test_biome_border_tint_preserves_panel_contrast():
    for palette in ("default", "colorblind"):
        colors = {
            biome_border_color(biome, palette=palette) for biome in BIOMES
        }
        # Every biome's frame is its own hue...
        assert len(colors) == len(BIOMES)
        for biome in BIOMES:
            normal = biome_border_color(biome, palette=palette)
            large = biome_border_color(
                biome, palette=palette, large_text=True
            )
            # ...at the same strength against the panel, brighter
            # under large text, in both palettes.
            assert contrast_ratio(normal, COLOR_PANEL) >= 2.6
            assert contrast_ratio(large, COLOR_PANEL) >= 4.5
            assert relative_luminance(large) > relative_luminance(normal)
    # Stone Crypt is the neutral frame, pixel for pixel.
    assert biome_border_color(biome_for_depth(1)) == COLOR_BORDER
    assert biome_border_color(None) == COLOR_BORDER
    # Colorblind frames stay nearer the neutral border than the
    # default tint does (never confusable with a marker hue).
    for biome in BIOMES[1:]:
        def distance(color):
            return sum(
                abs(a - b) for a, b in zip(color, COLOR_BORDER, strict=True)
            )

        assert distance(
            biome_border_color(biome, palette="colorblind")
        ) < distance(biome_border_color(biome, palette="default"))


def test_minimap_label_names_the_biome_and_fits_both_text_sizes():
    assert minimap_label(None) == "MAP"
    assert minimap_label("nonsense") == "MAP"
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    for biome in BIOMES:
        label = minimap_label(biome)
        assert label.startswith("MAP·") and len(label) > 4
        normal = pygame.font.SysFont(None, 20)
        large = pygame.font.SysFont(None, 24, bold=True)
        assert normal.size(label)[0] <= rect[2] - 8
        assert large.size(label)[0] <= rect[2] - 8


def test_tile_color_luminance_ladder_and_large_text_gap():
    for large_text in (False, True):
        ladder = [
            COLOR_PANEL,
            tile_color(is_floor=True, visible=False, large_text=large_text),
            tile_color(is_floor=False, visible=False, large_text=large_text),
            tile_color(is_floor=True, visible=True, large_text=large_text),
            tile_color(is_floor=False, visible=True, large_text=large_text),
        ]
        luminances = [relative_luminance(color) for color in ladder]
        # Panel < explored floor < explored wall < visible floor
        # < visible wall: memory and current view never swap.
        assert luminances == sorted(luminances)
        assert len(set(luminances)) == len(luminances)
    # Large text widens the explored/visible floor gap.
    def floor_gap(large_text):
        return relative_luminance(
            tile_color(is_floor=True, visible=True, large_text=large_text)
        ) - relative_luminance(
            tile_color(is_floor=True, visible=False, large_text=large_text)
        )

    assert floor_gap(True) > floor_gap(False)


def test_layout_frame_clears_tiles_and_large_text_grows_down_only():
    hud_top = GRID_HEIGHT * TILE_SIZE
    normal = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, hud_top
    )
    large = minimap_rect(
        GRID_WIDTH,
        GRID_HEIGHT,
        GRID_WIDTH * TILE_SIZE,
        hud_top,
        large_text=True,
    )
    # Same left edge/width (HUD text clearance unchanged), taller
    # panel, and the HP bar below it still fits the HUD strip.
    assert large[0] == normal[0] and large[2] == normal[2]
    assert large[3] > normal[3]
    assert large[1] + large[3] + 8 + 14 + 20 <= hud_top + HUD_HEIGHT
    for rect, large_text in ((normal, False), (large, True)):
        panel = layout(rect, GRID_WIDTH, GRID_HEIGHT, large_text=large_text)
        inner = panel.inner_rect
        tiles = panel.tile_area
        # Hairline frame surrounds the tile field without painting
        # over explored geometry.
        assert inner[0] < tiles[0] and inner[1] < tiles[1]
        assert inner[0] + inner[2] > tiles[0] + tiles[2]
        assert inner[1] + inner[3] > tiles[1] + tiles[3]
        assert panel.frame_width == (3 if large_text else 2)
        assert len(panel.corner_ticks) == 8


def _synthetic_markers():
    explored = {
        (x, y) for y in range(GRID_HEIGHT) for x in range(GRID_WIDTH)
    }
    return {
        "explored": explored,
        "visible": set(explored),
        "hero": (5, 5),
        "stairs": (12, 5),
        "boss": (19, 5),
        "traps": [((26, 5), False), ((33, 5), True)],
        "doors": [((5, 14), True), ((12, 14), False)],
        "shrines": [((19, 14), False), ((26, 14), True)],
        "ward_shrines": [((33, 14), False)],
    }


def _center(rect, position, large_text=False):
    panel = layout(rect, GRID_WIDTH, GRID_HEIGHT, large_text=large_text)
    origin = panel.tile_origin
    return (
        origin[0] + position[0] * MINIMAP_SCALE + MINIMAP_SCALE // 2,
        origin[1] + position[1] * MINIMAP_SCALE + MINIMAP_SCALE // 2,
    )


def test_all_marker_shapes_render_in_both_palettes_and_modes():
    grid = [[0] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    font = pygame.font.SysFont(None, 20)
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    markers = _synthetic_markers()
    for palette in ("default", "colorblind"):
        for mode in ("sprites", "shapes"):
            screen = make_screen()
            draw_minimap(
                screen,
                grid,
                markers,
                font,
                rect=rect,
                mode=mode,
                palette=palette,
                biome=biome_for_depth(5),  # Ember Halls
                now_ms=400,  # hero pulse crest
            )

            def pixel(position, dx=0, dy=0, screen=screen):
                cx, cy = _center(rect, position)
                return screen.get_at((cx + dx, cy + dy))[:3]

            # Hero filled diamond: center and shoulder are hero color.
            hero = semantic_color(palette, "minimap_hero")
            assert pixel(markers["hero"]) == hero
            assert pixel(markers["hero"], dx=2) == hero
            # Stairs chevron vertex, boss star top point.
            assert pixel(markers["stairs"], dx=4) == semantic_color(
                palette, "minimap_stairs"
            )
            assert pixel(markers["boss"], dy=-6) == semantic_color(
                palette, "minimap_boss"
            )
            # Live trap X center; door square corner; shrine apex
            # up, ward apex down.
            assert pixel((26, 5)) == semantic_color(palette, "minimap_trap")
            assert pixel((5, 14), dx=-3, dy=-3) == semantic_color(
                palette, "minimap_door"
            )
            assert pixel((19, 14), dy=-5) == semantic_color(
                palette, "minimap_shrine"
            )
            assert pixel((33, 14), dy=5) == semantic_color(
                palette, "minimap_ward_shrine"
            )
            # Biome-tinted frame on the panel's top edge.
            border = biome_border_color(
                biome_for_depth(5), palette=palette
            )
            assert screen.get_at((rect[0] + rect[2] // 2, rect[1]))[:3] == border
            assert border != COLOR_BORDER  # Ember tint, not neutral


def test_reduced_motion_minimap_is_steady_and_pulse_moves_hero():
    grid = [[0] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    font = pygame.font.SysFont(None, 20)
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    markers = _synthetic_markers()

    def frame(now_ms, reduced_motion):
        screen = make_screen()
        draw_minimap(
            screen,
            grid,
            markers,
            font,
            rect=rect,
            mode="sprites",
            biome=biome_for_depth(3),
            now_ms=now_ms,
            reduced_motion=reduced_motion,
        )
        return pygame.image.tobytes(screen, "RGB")

    # Reduced motion: identical frame at trough and crest clocks.
    assert frame(1200, True) == frame(400, True)
    # Full motion: the hero diamond breathes between the two.
    assert frame(1200, False) != frame(400, False)


def test_large_text_minimap_frame_and_full_draw_fit_hud():
    game = Game(seed=1234)
    game.large_text = True
    game.level = 9  # Aether Deep: longest label tag
    game._generate_level()
    font = pygame.font.SysFont(None, 20)
    for mode in ("sprites", "shapes"):
        screen = make_screen()
        draw(screen, game, font, renderer=mode, now_ms=400)
    rect = minimap_rect(
        GRID_WIDTH,
        GRID_HEIGHT,
        GRID_WIDTH * TILE_SIZE,
        GRID_HEIGHT * TILE_SIZE,
        large_text=True,
    )
    # Panel + HP bar + HP label stay inside the HUD strip.
    assert rect[1] + rect[3] + 8 + 14 + 20 <= (
        GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT
    )
    # Thicker large-text frame: third row in is still border.
    screen = make_screen()
    draw(screen, game, font, renderer="sprites", now_ms=400)
    border = biome_border_color(game.biome, large_text=True)
    assert screen.get_at((rect[0] + rect[2] // 2, rect[1] + 2))[:3] == border


def test_seasonal_markers_render_ready_and_claimed():
    """Seasonal offering markers draw in both states.

    Regression: the claimed branch once passed six arguments to
    pygame.draw.polygon (a TypeError at draw time) and the ready
    branch did not exist, so a ready offering drew nothing.
    """
    grid = [[0] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    font = pygame.font.SysFont(None, 20)
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    markers = _synthetic_markers()
    ready_position = (40, 5)
    claimed_position = (40, 14)
    markers["seasonal"] = [(ready_position, False), (claimed_position, True)]

    def region_has_color(screen, position, color):
        cx, cy = _center(rect, position)
        return any(
            screen.get_at((cx + dx, cy + dy))[:3] == color
            for dx in range(-6, 7)
            for dy in range(-6, 7)
        )

    for palette in ("default", "colorblind"):
        for mode in ("sprites", "shapes"):
            screen = make_screen()
            draw_minimap(
                screen,
                grid,
                markers,
                font,
                rect=rect,
                mode=mode,
                palette=palette,
                biome=biome_for_depth(5),
                now_ms=400,
            )
            assert region_has_color(
                screen,
                ready_position,
                semantic_color(palette, "minimap_seasonal"),
            )
            assert region_has_color(
                screen,
                claimed_position,
                semantic_color(palette, "minimap_seasonal_spent"),
            )


def test_aether_font_marker_gates_on_explored_and_unspent():
    """Font parity with the other one-use features: the marker
    appears once the font's tile is explored and only while the
    font is unspent; a spent font is inert scenery and, like an
    opened chest, drops off the map entirely."""
    game = Game(seed=42)
    # Level 1 never holds a font.
    assert game.minimap_markers()["aether_font"] is None
    position = (5, 5)
    assert position != game.player.position
    game.aether_font = AetherFont(position=position, boon="attack")
    # Unexplored font tile: no marker, no leak.
    game.explored = {game.player.position}
    game.visible = {game.player.position}
    assert game.minimap_markers()["aether_font"] is None
    # Explored and unspent: marked at the font's tile.
    game.explored.add(position)
    assert game.minimap_markers()["aether_font"] == position
    # Spent: unmarked, even though the tile stays explored.
    game.aether_font.spent = True
    assert game.minimap_markers()["aether_font"] is None


def test_aether_font_basin_geometry_is_a_bowl():
    # Wide rim, narrow foot — and not the door's square.
    points = marker_points("aether_font", (50, 50), 5)
    xs = [point[0] for point in points]
    top = [point for point in points if point[1] == 45]
    bottom = [point for point in points if point[1] == 55]
    assert max(xs) - min(xs) == 10
    assert max(point[0] for point in top) - min(
        point[0] for point in top
    ) > max(point[0] for point in bottom) - min(
        point[0] for point in bottom
    )
    assert points != marker_points("door", (50, 50), 5)


def test_aether_font_marker_renders_in_both_palettes_and_modes():
    grid = [[0] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    font = pygame.font.SysFont(None, 20)
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    markers = _synthetic_markers()
    position = (40, 5)
    markers["aether_font"] = position

    def region_has_color(screen, position, color):
        cx, cy = _center(rect, position)
        return any(
            screen.get_at((cx + dx, cy + dy))[:3] == color
            for dx in range(-6, 7)
            for dy in range(-6, 7)
        )

    for palette in ("default", "colorblind", "high_contrast"):
        for mode in ("sprites", "shapes"):
            screen = make_screen()
            draw_minimap(
                screen,
                grid,
                markers,
                font,
                rect=rect,
                mode=mode,
                palette=palette,
                biome=biome_for_depth(5),
                now_ms=400,
            )
            assert region_has_color(
                screen,
                position,
                semantic_color(palette, "minimap_aether_font"),
            )
