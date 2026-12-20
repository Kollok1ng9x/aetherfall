"""Headless tests for elite/boss ground aura rings.

Presentation only: pure math in ``core/elite_aura.py``, drawn
under entities/telegraphs and only under visible living elites
and bosses. These tests pin the shape-per-tier language, pulse
determinism, reduced-motion stillness, intensity scaling,
unseen/dead/normal exclusion, shapes-fallback readability, and
gameplay invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.elite_aura import (
    BOSS_FILL_ALPHA,
    BOSS_INNER_FRACTION,
    BOSS_PULSE_PERIOD_MS,
    BOSS_RADIUS,
    BOSS_RING_ALPHA,
    ELITE_FILL_ALPHA,
    ELITE_PULSE_PERIOD_MS,
    ELITE_RADIUS,
    ELITE_RING_ALPHA,
    GROUND_SQUASH,
    aura_pulse,
    aura_tier,
    resolve_aura,
    resolve_auras,
)
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import PALETTES, semantic_color
from aetherfall.elite_aura_render import aura_color, draw_elite_auras
from aetherfall.main import Game, draw


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def make_fighter(position=(6, 5), **overrides):
    fields = {
        "name": "Elite Goblin Skirmisher", "hp": 20, "max_hp": 20,
        "attack": 6, "defense": 1, "speed": 9, "position": position,
        "key": "goblin_skirmisher", "is_elite": True,
    }
    fields.update(overrides)
    return Fighter(**fields)


def elite_aura(now_ms=10_000, **overrides):
    kwargs = {
        "position": (6, 5), "key": "goblin_skirmisher",
        "name": "Elite Goblin Skirmisher", "is_elite": True,
        "now_ms": now_ms,
    }
    kwargs.update(overrides)
    return resolve_aura(**kwargs)


def boss_aura(now_ms=10_000, **overrides):
    kwargs = {
        "position": (6, 5), "key": "aether_warden",
        "name": "Aether Warden", "is_boss": True, "now_ms": now_ms,
    }
    kwargs.update(overrides)
    return resolve_aura(**kwargs)


# -- tier / shape language ---------------------------------------------------


def test_tier_resolution_boss_wins_and_normal_is_none():
    assert aura_tier(is_elite=True, is_boss=False) == "elite"
    assert aura_tier(is_elite=False, is_boss=True) == "boss"
    assert aura_tier(is_elite=True, is_boss=True) == "boss"
    assert aura_tier(is_elite=False, is_boss=False) is None


def test_elite_diamond_boss_double_octagon_distinct_by_shape():
    elite, boss = elite_aura(), boss_aura()
    assert (elite.tier, elite.shape) == ("elite", "diamond")
    assert (boss.tier, boss.shape) == ("boss", "double_octagon")
    # Vertex counts name the tier without any color at all.
    assert [len(ring) for ring in elite.rings] == [4]
    assert [len(ring) for ring in boss.rings] == [8, 8]
    assert len(elite.pips) == 4 and len(boss.pips) == 8
    assert elite.pips == elite.rings[0]
    assert boss.pips == boss.rings[0]
    # Boss is wider and its inner ring is a fixed fraction.
    assert boss.radius > elite.radius
    inner = max(abs(dx) for dx, _ in boss.rings[1])
    outer = max(abs(dx) for dx, _ in boss.rings[0])
    assert inner == pytest.approx(outer * BOSS_INNER_FRACTION)
    # Ground squash: rings lie flat, wider than tall, near 1 tile.
    for aura in (elite, boss):
        xs = [dx for dx, _ in aura.rings[0]]
        ys = [dy for _, dy in aura.rings[0]]
        assert max(xs) - min(xs) == pytest.approx(2 * aura.radius)
        assert max(ys) - min(ys) == pytest.approx(
            2 * aura.radius * GROUND_SQUASH
        )
        assert aura.radius <= 0.68


def test_aura_colors_follow_palette_semantics():
    for palette in PALETTES:
        assert aura_color(palette, "elite") == semantic_color(
            palette, "elite"
        )
        assert aura_color(palette, "boss") == semantic_color(
            palette, "boss"
        )


# -- exclusion: never reveal, never ring the wrong fighter -------------------


def test_no_aura_for_normal_dead_unseen_or_intensity_zero():
    assert elite_aura(is_elite=False) is None
    assert elite_aura(alive=False) is None
    assert elite_aura(visible=False) is None
    assert boss_aura(visible=False) is None
    assert elite_aura(intensity=0) is None
    assert boss_aura(intensity=0, reduced_motion=True) is None


def test_resolve_auras_filters_by_visibility_and_life():
    elite = make_fighter((6, 5))
    unseen_boss = make_fighter(
        (9, 5), name="Aether Warden", key="aether_warden",
        is_elite=False, is_boss=True,
    )
    dead_elite = make_fighter((7, 5), hp=0)
    normal = make_fighter((8, 5), is_elite=False, name="Goblin")
    entries = [
        (fighter, (float(fighter.position[0]), float(fighter.position[1])))
        for fighter in (elite, unseen_boss, dead_elite, normal)
    ]
    visible = {(6, 5), (7, 5), (8, 5)}  # boss tile unseen
    auras = resolve_auras(entries, visible, 10_000)
    assert [aura.position for aura in auras] == [(6, 5)]
    # Once seen, the boss rings too; order follows entry order.
    auras = resolve_auras(entries, visible | {(9, 5)}, 10_000)
    assert [aura.tier for aura in auras] == ["elite", "boss"]
    assert resolve_auras(entries, visible | {(9, 5)}, 10_000,
                         intensity=0) == ()


def test_visual_position_travels_with_glide_default_is_tile():
    aura = elite_aura(visual=(6.4, 5.2))
    assert aura.position == (6, 5)
    assert aura.visual == (6.4, 5.2)
    assert elite_aura().visual == (6.0, 5.0)


# -- pulse / determinism / accessibility -------------------------------------


def test_pulse_deterministic_bounded_and_periodic():
    for tier, period in (
        ("elite", ELITE_PULSE_PERIOD_MS),
        ("boss", BOSS_PULSE_PERIOD_MS),
    ):
        values = [
            aura_pulse(tier, "goblin_skirmisher", "Elite Goblin", now)
            for now in range(0, 20_000, 137)
        ]
        assert all(0.0 <= value <= 1.0 for value in values)
        assert len(set(values)) > 10  # it really breathes
        base = aura_pulse(tier, "goblin_skirmisher", "Elite Goblin", 1234)
        assert base == aura_pulse(
            tier, "goblin_skirmisher", "Elite Goblin", 1234 + period
        )
    # Same fighter, same frame: identical aura, every time.
    assert elite_aura(4321) == elite_aura(4321)
    assert boss_aura(4321) == boss_aura(4321)
    # Different species breathe out of step (phase from identity).
    phases = {
        aura_pulse("elite", key, key, 0)
        for key in ("cave_bat", "slime", "cultist", "ember_imp")
    }
    assert len(phases) > 1


def test_reduced_motion_steady_ring_at_every_timestamp():
    steady = [elite_aura(now, reduced_motion=True)
              for now in (0, 3_700, 41_000, 999_999)]
    assert steady[0] is not None  # ring remains, it just stills
    assert all(aura == steady[0] for aura in steady)
    assert steady[0].pulse == 0.5
    low, high = ELITE_RADIUS
    assert steady[0].radius == pytest.approx((low + high) / 2)
    boss_steady = [boss_aura(now, reduced_motion=True)
                   for now in (0, 5_500, 88_000)]
    assert all(aura == boss_steady[0] for aura in boss_steady)
    low, high = BOSS_RADIUS
    assert boss_steady[0].radius == pytest.approx((low + high) / 2)
    # Full motion really does change radius and alpha over time.
    radii = {elite_aura(now).radius for now in range(0, 10_000, 211)}
    alphas = {elite_aura(now).ring_alpha for now in range(0, 10_000, 211)}
    assert len(radii) > 5 and len(alphas) > 3


def test_intensity_scales_alpha_only_geometry_unchanged():
    full, half = elite_aura(intensity=100), elite_aura(intensity=50)
    assert half.rings == full.rings and half.pips == full.pips
    assert half.radius == full.radius
    assert 0 < half.ring_alpha < full.ring_alpha
    assert 0 < half.fill_alpha < full.fill_alpha
    # Corrupt-means-default, like every other intensity consumer.
    assert elite_aura(intensity="junk") == full
    assert elite_aura(intensity=True) == full


def test_alpha_and_radius_caps_hold_at_all_times():
    for now in range(0, 30_000, 173):
        elite, boss = elite_aura(now), boss_aura(now)
        assert 0 < elite.ring_alpha <= ELITE_RING_ALPHA
        assert 0 <= elite.fill_alpha <= ELITE_FILL_ALPHA
        assert ELITE_RADIUS[0] <= elite.radius <= ELITE_RADIUS[1]
        assert 0 < boss.ring_alpha <= BOSS_RING_ALPHA
        assert 0 <= boss.fill_alpha <= BOSS_FILL_ALPHA
        assert BOSS_RADIUS[0] <= boss.radius <= BOSS_RADIUS[1]
        # The ring never blinks out at the pulse trough.
        assert elite.ring_alpha >= ELITE_RING_ALPHA * 0.5
        assert boss.ring_alpha >= BOSS_RING_ALPHA * 0.5


# -- renderer -----------------------------------------------------------------


def _drawn(mode, palette, auras):
    surface = pygame.Surface((192, 192))
    surface.fill((10, 10, 10))
    draw_elite_auras(surface, auras, tile=24, mode=mode, palette=palette)
    return surface


def _changed(surface):
    return sum(
        1
        for y in range(surface.get_height())
        for x in range(surface.get_width())
        if surface.get_at((x, y))[:3] != (10, 10, 10)
    )


def test_renderer_draws_both_tiers_in_both_modes_and_palettes():
    auras = (elite_aura(), boss_aura())
    for mode in ("sprites", "shapes"):
        for palette in PALETTES:
            assert _changed(_drawn(mode, palette, auras)) > 40, (
                mode, palette,
            )
    # Empty (intensity 0 / no elites) is a strict no-op.
    assert _changed(_drawn("sprites", "default", ())) == 0
    assert _changed(_drawn("shapes", "default", ())) == 0


def test_shapes_keeps_outline_without_fill_wash():
    # A pixel inside the ring but off the outline: washed in
    # sprites, untouched in shapes (flat fallback), while the
    # outline itself draws in both.
    aura = elite_aura(reduced_motion=True)
    sprites = _drawn("sprites", "default", (aura,))
    shapes = _drawn("shapes", "default", (aura,))
    # Ground centre of tile (6,5) at tile=24, dropped to the feet.
    cx, cy = round(6.5 * 24), round((5.5 + 0.22) * 24)
    assert sprites.get_at((cx, cy))[:3] != (10, 10, 10)
    assert shapes.get_at((cx, cy))[:3] == (10, 10, 10)
    assert 0 < _changed(shapes) < _changed(sprites)


def test_boss_ring_paints_more_than_elite_ring():
    elite = _changed(_drawn("shapes", "default", (elite_aura(),)))
    boss = _changed(_drawn("shapes", "default", (boss_aura(),)))
    assert boss > elite  # wider, double ring, more pips


# -- full-frame integration ---------------------------------------------------


def _open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def _render(game, mode="shapes", now_ms=10_000):
    surface = pygame.Surface((1056, 848))
    font = pygame.font.SysFont(None, 20)
    draw(surface, game, font, renderer=mode, now_ms=now_ms)
    return surface


def _region(surface, tile_xy):
    x, y = tile_xy[0] * 24, tile_xy[1] * 24
    return pygame.image.tobytes(
        surface.subsurface((x - 24, y - 24, 72, 72)), "RGB"
    )


def test_frame_aura_follows_intensity_and_visibility():
    game = _open_game()
    elite = make_fighter((8, 5))
    game.enemies = [elite]
    game._update_fov()
    assert elite.position in game.visible
    game.effects_intensity = 100
    with_aura = _render(game)
    game.effects_intensity = 0
    without_aura = _render(game)
    # Shapes mode: the aura outline is the only intensity-driven
    # change around the elite (cloak stays by the hero at (5,5)).
    assert _region(with_aura, (8, 5)) != _region(without_aura, (8, 5))
    # Reduced motion keeps a steady ring: identical elite region
    # at two timestamps, and still different from intensity 0.
    game.effects_intensity = 100
    game.reduced_motion = True
    steady_a = _render(game, now_ms=10_000)
    steady_b = _render(game, now_ms=37_000)
    assert _region(steady_a, (8, 5)) == _region(steady_b, (8, 5))
    assert _region(steady_a, (8, 5)) != _region(without_aura, (8, 5))


def test_frame_unseen_elite_never_rings():
    game = _open_game()
    elite = make_fighter((19, 11))  # far outside the hero's sight
    game.enemies = [elite]
    game._update_fov()
    assert elite.position not in game.visible
    game.effects_intensity = 100
    unseen = _render(game)
    game.effects_intensity = 0
    no_effects = _render(game)
    assert _region(unseen, (17, 10)) == _region(no_effects, (17, 10))


def test_rendering_auras_never_mutates_gameplay_state():
    game = _open_game()
    game.enemies = [
        make_fighter((8, 5)),
        make_fighter(
            (9, 6), name="Aether Warden", key="aether_warden",
            is_elite=False, is_boss=True,
        ),
    ]
    game._update_fov()
    before = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp, e.is_elite, e.is_boss) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
    )
    _render(game, mode="sprites")
    _render(game, mode="sprites", now_ms=25_000)
    game.reduced_motion = True
    _render(game, now_ms=30_000)
    after = (
        game.player.position,
        game.player.hp,
        [(e.position, e.hp, e.is_elite, e.is_boss) for e in game.enemies],
        sorted(game.explored),
        sorted(game.visible),
        [row[:] for row in game.grid],
    )
    assert before == after
