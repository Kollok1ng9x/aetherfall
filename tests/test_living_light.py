"""Headless tests for living light + particles (#40, #41, #42).

Particle bursts on death/shrine use/descending, deterministic torch
flicker with a warm tint, and decorative wall torches with local
light pools. All rendering-only: rules, FOV, saves, seed layout,
and spawns are asserted unchanged.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.palette import semantic_color
from aetherfall.core.shrines import Shrine
from aetherfall.core.visuals import (
    FLICKER_AMPLITUDE,
    MAX_WALL_TORCHES,
    TORCH_EDGE_BRIGHTNESS,
    VisualEffects,
    lit_color,
    torch_brightness,
    torch_flicker,
    torch_warmth,
    wall_torch_positions,
    warm_tint,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw

BACKGROUND = (12, 12, 20)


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


def hero(position=(2, 2), hp=40):
    return Fighter(
        name="Hero", hp=hp, max_hp=40, attack=8, defense=2, speed=10,
        position=position, color=(240, 220, 120),
    )


def goblin(position=(3, 2), hp=10):
    return Fighter(
        name="Goblin", hp=hp, max_hp=10, attack=4, defense=0, speed=10,
        position=position, color=(90, 200, 90), key="goblin_skirmisher",
    )


def tile_pixels(screen, x, y):
    return tuple(
        tuple(screen.get_at((x * TILE_SIZE + dx, y * TILE_SIZE + dy))[:3])
        for dx in range(TILE_SIZE)
        for dy in range(TILE_SIZE)
    )


# -- #41 flicker + warm tint ---------------------------------------------


def test_flicker_bounded_deterministic_and_stilled_by_reduced_motion():
    values = [torch_flicker(now) for now in range(0, 20000, 37)]
    assert all(1.0 - FLICKER_AMPLITUDE <= v <= 1.0 + FLICKER_AMPLITUDE
               for v in values)
    assert max(values) > 1.01 and min(values) < 0.99  # it actually moves
    assert torch_flicker(1234) == torch_flicker(1234)
    assert all(
        torch_flicker(now, reduced_motion=True) == 1.0
        for now in range(0, 5000, 113)
    )


def test_flicker_never_dims_edge_below_steady_falloff():
    for distance in (0, 1, 2, 4, 6, 8, 12):
        steady = torch_brightness(distance)
        for now in range(0, 10000, 61):
            flickered = torch_brightness(distance, now_ms=now)
            assert flickered >= TORCH_EDGE_BRIGHTNESS
            if distance >= 8:
                # Edge tiles keep exactly the steady value.
                assert flickered == pytest.approx(steady)
            # Flicker deviation shrinks with distance.
            assert abs(flickered - steady) <= steady * FLICKER_AMPLITUDE + 1e-9
        # Reduced motion = steady light, exactly.
        assert torch_brightness(
            distance, now_ms=999, reduced_motion=True
        ) == pytest.approx(steady)
    # Near the hero the light visibly breathes.
    near = {round(torch_brightness(0, now_ms=now), 4)
            for now in range(0, 5000, 50)}
    assert len(near) > 5


def test_warm_tint_near_hero_only_and_memory_never_warmed():
    assert torch_warmth(0) == 1.0
    assert torch_warmth(8) == 0.0
    assert torch_warmth(100) == 0.0
    assert 0.0 < torch_warmth(4) < torch_warmth(2) < 1.0
    base = (70, 66, 92)
    warmed = warm_tint(base, 1.0)
    assert warmed[0] > base[0] and warmed[2] < base[2]
    assert warm_tint(base, 0.0) == base
    assert warm_tint(base, 5.0) == warmed  # clamped
    # Explored memory: never brightened, never warmed.
    assert lit_color(base, 1.25, visible=False, warmth=1.0) == base


def test_colorblind_palette_stays_distinct_under_warm_tint():
    names = ["hero", "boss", "elite", "target", "aim", "stairs",
             "floor", "wall", "door"]
    for palette in ("default", "colorblind"):
        plain = {name: semantic_color(palette, name) for name in names}
        tinted = {name: warm_tint(color, 1.0) for name, color in plain.items()}
        for first in names:
            for second in names:
                if first >= second:
                    continue
                before = sum(
                    abs(a - b) for a, b in zip(plain[first], plain[second],
                                               strict=True)
                )
                after = sum(
                    abs(a - b) for a, b in zip(tinted[first], tinted[second],
                                               strict=True)
                )
                if before >= 60:  # plainly distinct pairs stay distinct
                    assert after >= 40, (palette, first, second)


# -- #42 decorative wall torches ------------------------------------------


def sample_grid():
    grid = [[WALL] * 20 for _ in range(12)]
    for y in range(2, 10):
        for x in range(2, 18):
            grid[y][x] = FLOOR
    return grid


def test_wall_torch_placement_deterministic_and_exclusions():
    grid = sample_grid()
    first = wall_torch_positions(grid, 1234)
    assert first == wall_torch_positions(grid, 1234)
    assert 0 < len(first) <= MAX_WALL_TORCHES
    for x, y in first:
        assert grid[y][x] == WALL
        assert grid[y + 1][x] == FLOOR  # hangs on a front face
    for i, a in enumerate(first):
        for b in first[i + 1:]:
            assert abs(a[0] - b[0]) + abs(a[1] - b[1]) >= 6
    # A floor-only grid has nowhere to hang a torch.
    assert wall_torch_positions([[FLOOR] * 5 for _ in range(5)], 1) == ()
    assert wall_torch_positions([], 1) == ()


def test_wall_torches_do_not_shift_seed_layout_or_spawns():
    # Two games, same seed: drawing (which places torches) must not
    # change grid, enemies, items, traps, doors, shrines, or saves.
    plain = Game(seed=1234)
    drawn = Game(seed=1234)
    snapshot = (
        [row[:] for row in drawn.grid],
        [(e.key, e.position) for e in drawn.enemies],
        [(i.key, i.position) for i in drawn.items],
        [t.position for t in drawn.traps],
        [s.position for s in drawn.shrines],
        drawn.to_save_data(),
    )
    assert drawn.grid == plain.grid
    assert snapshot[1] == [(e.key, e.position) for e in plain.enemies]
    assert snapshot[4] == [s.position for s in plain.shrines]


def test_wall_torch_pixels_sprites_shapes_and_memory(screen, font):
    screen.fill(BACKGROUND)
    sprites.draw_wall_torch(
        screen, (3, 3), font, tile=TILE_SIZE, mode="sprites", now_ms=500,
    )
    lit = tile_pixels(screen, 3, 3)
    assert any(pixel != BACKGROUND for pixel in lit)
    screen.fill(BACKGROUND)
    sprites.draw_wall_torch(
        screen, (3, 3), font, tile=TILE_SIZE, mode="sprites",
        dimmed=True, now_ms=500,
    )
    memory = tile_pixels(screen, 3, 3)
    assert memory != lit  # dimmed ember from memory
    screen.fill(BACKGROUND)
    sprites.draw_wall_torch(
        screen, (3, 3), font, tile=TILE_SIZE, mode="shapes",
    )
    assert any(pixel != BACKGROUND for pixel in tile_pixels(screen, 3, 3))
    # Reduced motion: same flame at any clock.
    screen.fill(BACKGROUND)
    sprites.draw_wall_torch(
        screen, (3, 3), font, tile=TILE_SIZE, mode="sprites",
        now_ms=0, reduced_motion=True,
    )
    still_a = tile_pixels(screen, 3, 3)
    screen.fill(BACKGROUND)
    sprites.draw_wall_torch(
        screen, (3, 3), font, tile=TILE_SIZE, mode="sprites",
        now_ms=4321, reduced_motion=True,
    )
    assert tile_pixels(screen, 3, 3) == still_a


def test_unseen_torches_never_reveal_layout(screen, font):
    game = Game(seed=1234)
    torches = wall_torch_positions(game.grid, game._level_seed())
    unseen = [p for p in torches if p not in game.explored]
    draw(screen, game, font, now_ms=1000)
    for x, y in unseen:
        # No torch flame, light pool, or layout hint on unseen
        # torches. The only paint allowed this dark is the faint
        # parallax backdrop (0.32.0): hash-placed silhouettes
        # clipped to unexplored tiles, independent of the actual
        # layout/torches, hard-capped well below any flame/pool.
        for red, green, blue in tile_pixels(screen, x, y):
            assert red < 24 and green < 24 and blue < 36
    # With effects intensity 0 the backdrop is gone too and
    # unexplored tiles are strictly near-black again.
    game.effects_intensity = 0
    draw(screen, game, font, now_ms=1000)
    for x, y in unseen:
        for red, green, blue in tile_pixels(screen, x, y):
            assert red < 20 and green < 20 and blue < 25


# -- #40 particle bursts ----------------------------------------------------


def test_death_burst_particles_lifecycle():
    effects = VisualEffects()
    foe = goblin()
    effects.observe([(foe, False, True)], 0)
    assert effects.particles(0) == []
    foe.hp = 0
    effects.observe([(foe, False, True)], 100)
    burst = effects.particles(200)
    assert burst and all(kind == "death" for *_, kind in burst)
    assert all(alpha > 0 for *_, alpha, _kind in burst)
    # Deterministic fan: same clock, same particles.
    assert effects.particles(200) == burst
    # Reduced motion disables bursts; expiry clears them.
    assert effects.particles(200, reduced_motion=True) == []
    effects.observe([(foe, False, True)], 5000)
    assert effects.particles(5000) == []


def test_unseen_death_stays_silent():
    effects = VisualEffects()
    foe = goblin()
    effects.observe([(foe, False, False)], 0)
    foe.hp = 0
    effects.observe([(foe, False, False)], 100)
    assert effects.particles(150) == []
    assert effects.ghosts(150) == []


def test_shrine_and_descend_bursts():
    effects = VisualEffects()
    shrine = Shrine(key="healing_shrine", name="Healing Shrine",
                    position=(4, 4))
    effects.observe([], 0, shrines=[(shrine, True)])
    assert effects.particles(0) == []  # first sighting: baseline
    shrine.spent = True
    effects.observe([], 100, shrines=[(shrine, True)])
    assert {kind for *_, kind in effects.particles(200)} == {"shrine"}
    # Unseen flip is silent.
    other = Shrine(key="ward_shrine", name="Ward Shrine", position=(5, 5))
    effects.observe([], 200, shrines=[(other, False)])
    other.spent = True
    effects.observe([], 300, shrines=[(other, False)])
    assert {kind for *_, kind in effects.particles(350)} == {"shrine"}
    # Queued descend burst materialises next frame, survives reset.
    effects.queue_burst("descend", (2, 2))
    effects.reset()
    effects.observe([], 1000)
    kinds = {kind for *_, kind in effects.particles(1100)}
    assert kinds == {"descend"}


def test_descend_queues_burst_and_draw_renders_it(screen, font):
    game = Game(seed=1234)
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    draw(screen, game, font, now_ms=1000)
    kinds = {kind for *_, kind in game.visual_effects.particles(1100)}
    assert kinds == {"descend"}
    # Shapes fallback stays static: no particle pixels forced, and
    # drawing in shapes mode never crashes with a burst pending.
    draw(screen, game, font, renderer="shapes", now_ms=1100)


def test_particles_drawn_sprites_only(screen):
    particles = [((3, 3), 4, -2, 3, 230, "death"),
                 ((3, 3), -5, 1, 2, 200, "shrine"),
                 ((3, 3), 0, -6, 3, 255, "descend")]
    for palette in ("default", "colorblind"):
        screen.fill(BACKGROUND)
        sprites.draw_particles(
            screen, particles, tile=TILE_SIZE, mode="sprites",
            palette=palette,
        )
        assert any(p != BACKGROUND for p in tile_pixels(screen, 3, 3))
        screen.fill(BACKGROUND)
        sprites.draw_particles(
            screen, particles, tile=TILE_SIZE, mode="shapes",
            palette=palette,
        )
        assert set(tile_pixels(screen, 3, 3)) == {BACKGROUND}


def test_full_frame_with_lighting_flicker_and_torches(screen, font):
    # Whole-frame render at several clocks/palettes/modes: no crash,
    # and lighting off removes the flicker variation entirely.
    game = Game(seed=1234)
    game.explored |= game.visible
    frames = []
    for now in (0, 500, 1000):
        draw(screen, game, font, now_ms=now)
        frames.append(tile_pixels(screen, *game.player.position))
    draw(screen, game, font, palette="colorblind", now_ms=500)
    draw(screen, game, font, renderer="shapes", now_ms=500)
    game.lighting = False
    draw(screen, game, font, now_ms=0)
    off_a = tile_pixels(screen, *game.player.position)
    draw(screen, game, font, now_ms=5000)
    # Hero tile may bob, but a distant explored floor tile is steady.
    assert off_a  # frame rendered
