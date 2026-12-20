"""Headless tests for loot rarity beams.

Presentation only: pure math in ``core/loot_beams.py`` (tier
derived from item stats, deterministic from position/key/clock,
no RNG stream, no save field), rendering in
``loot_beams_render.py``, drawn over floor/decor but under
entities/telegraphs and only on visible tiles. These tests pin
tier derivation (including future gold/rarity hooks), monotonic
height/alpha/ring/motes, pulse vs reduced-motion stillness,
intensity scaling, visible-only filtering, shapes/high-contrast
outline-only rendering, and gameplay invariance.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.items import Item
from aetherfall.core.loot_beams import (
    BEAM_ALPHA,
    BEAM_HEIGHT_TILES,
    MOTE_COUNTS,
    RING_RADIUS_TILES,
    RING_SHAPES,
    TIER_NAMES,
    beam_for_item,
    item_value_score,
    mote_count,
    pulse_value,
    rarity_name,
    rarity_tier,
    resolve_loot_beams,
)
from aetherfall.loot_beams_render import draw_loot_beams, tier_color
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


def _item(key="health_potion", kind="potion", position=(3, 3), **kwargs):
    return Item(key=key, name=key, kind=kind, position=position, **kwargs)


def test_tier_derivation_from_existing_item_stats():
    assert rarity_tier(_item(heal=15)) == 0  # health potion
    assert rarity_tier(_item("arrows", "ammo", amount=6)) == 0
    assert rarity_tier(_item("leather_armor", "armor", defense_bonus=1)) == 0
    assert rarity_tier(_item("dagger", "melee_weapon", attack_bonus=1)) == 0
    assert rarity_tier(_item("greater_health_potion", heal=30)) == 1
    assert rarity_tier(_item("chainmail", "armor", defense_bonus=2)) == 1
    assert rarity_tier(_item("sword", "melee_weapon", attack_bonus=2)) == 1
    assert rarity_tier(_item("stun_bomb", "bomb")) == 1
    assert rarity_tier(_item("brass_key", "key")) == 1
    assert rarity_tier(
        _item("regeneration_potion", grants_status="regeneration")
    ) == 1
    assert rarity_tier(_item("plate_armor", "armor", defense_bonus=3)) == 2
    assert rarity_tier(_item("axe", "melee_weapon", attack_bonus=3)) == 2
    assert rarity_tier(_item("short_bow", "weapon", damage=5)) == 2
    assert rarity_tier(_item("blink_scroll", "scroll")) == 2
    assert rarity_tier(_item("elixir_of_vigor", heal=999)) == 3
    assert rarity_name(_item("elixir_of_vigor", heal=999)) == "epic"
    assert item_value_score(_item("elixir_of_vigor", heal=999)) >= 3.5


def test_gold_and_explicit_rarity_hooks():
    # No gold exists yet; when it lands, pile size drives the tier.
    assert rarity_tier(_item("gold_pile", "gold", amount=5)) == 0
    assert rarity_tier(_item("gold_pile", "gold", amount=10)) == 1
    assert rarity_tier(_item("gold_pile", "gold", amount=30)) == 2
    assert rarity_tier(_item("gold_pile", "gold", amount=75)) == 3

    class Rare(_item().__class__):
        rarity = "rare"

    assert rarity_tier(Rare(key="x", name="x", kind="potion")) == 2

    class Junk(_item().__class__):
        rarity = "mythic"

    # Junk rarity falls back to derivation, never crashes/hides.
    assert rarity_tier(Junk(key="x", name="x", kind="potion", heal=15)) == 0


def test_tier_channels_are_monotonic():
    assert list(BEAM_HEIGHT_TILES) == sorted(BEAM_HEIGHT_TILES)
    assert list(BEAM_ALPHA) == sorted(BEAM_ALPHA)
    assert list(RING_RADIUS_TILES) == sorted(RING_RADIUS_TILES)
    assert list(MOTE_COUNTS) == sorted(MOTE_COUNTS)
    assert len(set(RING_SHAPES)) == 4  # shape encodes tier alone
    assert len(set(TIER_NAMES)) == 4
    beams = [
        beam_for_item(_item(position=(i, 3), heal=heal), 0)
        for i, heal in enumerate((15, 30, 45, 999))
    ]
    # Same position-phase family: taller/brighter/wider per tier.
    assert [b.tier for b in beams] == [0, 1, 2, 3]
    assert [b.height_tiles for b in beams] == sorted(
        b.height_tiles for b in beams
    )
    assert beams[-1].height_tiles > beams[0].height_tiles * 2


def test_deterministic_and_pulse_varies():
    item = _item("axe", "melee_weapon", attack_bonus=3)
    first = beam_for_item(item, 1000)
    assert first == beam_for_item(item, 1000)
    pulses = {pulse_value((3, 3), "axe", t) for t in range(0, 2400, 200)}
    assert len(pulses) > 4
    assert all(0.0 <= p <= 1.0 for p in pulses)
    # Neighbouring tiles do not pulse in unison.
    assert pulse_value((3, 3), "axe", 0) != pulse_value((4, 3), "axe", 0)


def test_reduced_motion_static_beam_no_motes():
    item = _item("elixir_of_vigor", heal=999)
    still_a = beam_for_item(item, 0, reduced_motion=True)
    still_b = beam_for_item(item, 9999, reduced_motion=True)
    assert still_a is not None  # tier signal stays
    assert still_a == still_b
    assert still_a.pulse == 0.5
    assert still_a.motes == ()
    assert mote_count(3, reduced_motion=True) == 0


def test_intensity_zero_off_fifty_dimmer():
    item = _item("elixir_of_vigor", heal=999)
    assert beam_for_item(item, 0, intensity=0) is None
    assert resolve_loot_beams([item], {(3, 3)}, 0, intensity=0) == ()
    full = beam_for_item(item, 0, intensity=100)
    half = beam_for_item(item, 0, intensity=50)
    assert 0 < half.alpha < full.alpha
    assert 0 < half.ring_alpha < full.ring_alpha
    assert half.height_tiles == full.height_tiles  # tier code intact
    assert 0 < len(half.motes) < len(full.motes)
    # Junk intensity means full, matching settings conventions.
    assert beam_for_item(item, 0, intensity="junk").alpha == full.alpha


def test_visible_tiles_only_and_sort_order():
    common = _item(position=(1, 1), heal=15)
    epic = _item("elixir_of_vigor", position=(2, 1), heal=999)
    hidden = _item("axe", "melee_weapon", position=(9, 9), attack_bonus=3)
    beams = resolve_loot_beams(
        [epic, hidden, common], {(1, 1), (2, 1)}, 500
    )
    assert [b.tier for b in beams] == [0, 3]  # common painted first
    assert all(b.position != (9, 9) for b in beams)
    assert resolve_loot_beams([common], set(), 0) == ()


def test_motes_rise_inside_beam():
    item = _item("elixir_of_vigor", heal=999)
    for now in range(0, 1800, 150):
        beam = beam_for_item(item, now)
        assert len(beam.motes) == MOTE_COUNTS[3]
        for mote in beam.motes:
            assert -beam.height_tiles - 0.01 <= mote.dy <= 0.0
            assert abs(mote.dx) <= beam.half_width_tiles
            assert 0 <= mote.alpha <= 255


def test_tier_colors_distinct_per_palette():
    for palette in ("default", "colorblind", "high_contrast"):
        colors = [tier_color(palette, tier) for tier in range(4)]
        assert len(set(colors)) == 4, palette
    assert tier_color("junk", 99) == tier_color("default", 3)


def _blank():
    surface = pygame.Surface((240, 240))
    surface.fill((0, 0, 0))
    return surface


def _lit_pixels(surface):
    return sum(
        1
        for x in range(surface.get_width())
        for y in range(surface.get_height())
        if surface.get_at((x, y))[:3] != (0, 0, 0)
    )


def test_renderer_draws_beam_above_tile(screen):
    item = _item("elixir_of_vigor", position=(5, 5), heal=999)
    beams = resolve_loot_beams([item], {(5, 5)}, 0)
    surface = _blank()
    draw_loot_beams(
        surface, beams, tile=TILE_SIZE, mode="sprites", palette="default"
    )
    cx = round(5.5 * TILE_SIZE)
    ground_y = round(5.78 * TILE_SIZE)
    # Beam column lit well above the tile, ring lit at the ground.
    assert surface.get_at((cx, ground_y - TILE_SIZE))[:3] != (0, 0, 0)
    assert _lit_pixels(surface) > 100
    # Empty beams draw nothing.
    blank = _blank()
    draw_loot_beams(
        blank, (), tile=TILE_SIZE, mode="sprites", palette="default"
    )
    assert _lit_pixels(blank) == 0


def test_shapes_and_high_contrast_outline_only(screen):
    item = _item("elixir_of_vigor", position=(5, 5), heal=999)
    beams = resolve_loot_beams([item], {(5, 5)}, 0)
    cx = round(5.5 * TILE_SIZE)
    ground_y = round(5.78 * TILE_SIZE)
    for mode, palette in (
        ("shapes", "default"),
        ("sprites", "high_contrast"),
        ("shapes", "colorblind"),
    ):
        surface = _blank()
        draw_loot_beams(
            surface, beams, tile=TILE_SIZE, mode=mode, palette=palette
        )
        # No beam column above the tile...
        assert surface.get_at((cx, ground_y - TILE_SIZE))[:3] == (0, 0, 0)
        # ...but the tier-shaped ground outline still shows.
        assert _lit_pixels(surface) > 10


def test_draw_integration_and_gameplay_invariance(screen, font):
    game = Game(seed=42)
    assert game.items  # seeded floor has loot
    before = [(i.key, i.position) for i in game.items]
    visible_before = set(game.visible)
    for kwargs in (
        {},
        {"renderer": "shapes"},
        {"palette": "colorblind"},
        {"palette": "high_contrast"},
    ):
        draw(screen, game, font, now_ms=1000, **kwargs)
    game.effects_intensity = 0
    draw(screen, game, font, now_ms=1000)  # classic glow path
    game.effects_intensity = 100
    game.reduced_motion = True
    draw(screen, game, font, now_ms=1000)  # static beams
    assert [(i.key, i.position) for i in game.items] == before
    assert game.visible == visible_before
