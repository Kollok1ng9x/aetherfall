"""Headless tests for the pickup fly-to-HUD animation.

Presentation only: pure math in ``core/pickup_fly.py`` (kind
shape, eased arc, trail, arrival ring, stagger, deterministic
from key/tile/clock — no gameplay RNG, no save fields),
rendering in ``pickup_fly_render.py``, wired in ``main.draw``
over the HUD. These tests pin the shape code, arc/easing, HUD
landing lines (normal + large text), reduced-motion instant /
intensity-0 removal / intensity-50 dimming, the shapes diamond
fallback, and that a real pickup still just picks the item up.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.items import Item
from aetherfall.core.pickup_fly import (
    ARRIVAL_MS,
    FLY_MS,
    KIND_SHAPES,
    MAX_MOTES,
    STAGGER_MS,
    PickupFlyTracker,
    ease_in_out_cubic,
    fly_position,
    hud_target_px,
    shape_for_kind,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw
from aetherfall.pickup_fly_render import draw_pickup_flies

BOARD_W = GRID_WIDTH * TILE_SIZE
HUD_TOP = GRID_HEIGHT * TILE_SIZE


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((BOARD_W, HUD_TOP + HUD_HEIGHT))
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def _item(key="health_potion", kind="potion", position=(20, 10), **kwargs):
    return Item(key=key, name=key, kind=kind, position=position, **kwargs)


def _target(kind):
    return hud_target_px(BOARD_W, HUD_TOP, kind=kind)


def _tracker(*items):
    tracker = PickupFlyTracker()
    for item in items:
        assert tracker.queue(item)
    return tracker


def test_shape_encodes_kind_not_color():
    # Every real item kind has its own silhouette; unknown/gold
    # fall back to the diamond.
    assert len(set(KIND_SHAPES.values())) == len(KIND_SHAPES)
    assert shape_for_kind("potion") == "circle"
    assert shape_for_kind("ammo") == "triangle"
    assert shape_for_kind("bomb") == "square"
    assert shape_for_kind("smoke") == "hexagon"
    assert shape_for_kind("scroll") == "bar"
    assert shape_for_kind("key") == "ring"
    assert shape_for_kind("armor") == "shield"
    assert shape_for_kind("melee_weapon") == "blade"
    assert shape_for_kind("weapon") == "chevron"
    assert shape_for_kind("gold") == "diamond"
    assert shape_for_kind("mystery") == "diamond"
    assert shape_for_kind(None) == "diamond"


def test_easing_and_arc_endpoints_and_lift():
    assert ease_in_out_cubic(0.0) == 0.0
    assert ease_in_out_cubic(1.0) == 1.0
    assert ease_in_out_cubic(-1.0) == 0.0
    assert ease_in_out_cubic(2.0) == 1.0
    samples = [ease_in_out_cubic(t / 10) for t in range(11)]
    assert samples == sorted(samples)
    # Gentle at both ends, fastest in the middle.
    assert samples[1] - samples[0] < samples[5] - samples[4]
    assert samples[10] - samples[9] < samples[5] - samples[4]

    start, target = (492.0, 252.0), (112.0, 708.0)
    assert fly_position(start, target, 0.0) == start
    assert fly_position(start, target, 1.0) == target
    mid_x, mid_y = fly_position(start, target, 0.5)
    # The arc lifts the mote above the straight lerp midpoint.
    assert mid_y < (start[1] + target[1]) / 2 - 20
    assert start[0] > mid_x > target[0]
    # Bow direction mirrors the sideways curve deterministically.
    left = fly_position(start, target, 0.5, bow=-1.0)
    right = fly_position(start, target, 0.5, bow=1.0)
    assert left[0] < right[0]
    assert left[1] == right[1]


def test_hud_target_lands_on_counting_line():
    inventory = hud_target_px(BOARD_W, HUD_TOP)
    equipment = hud_target_px(BOARD_W, HUD_TOP, kind="armor")
    # Equipment lands on the line above the inventory counts.
    assert equipment[1] < inventory[1]
    assert hud_target_px(BOARD_W, HUD_TOP, kind="melee_weapon") == equipment
    assert hud_target_px(BOARD_W, HUD_TOP, kind="potion") == inventory
    # Large text keeps the same ordering on its taller rows.
    large_inv = hud_target_px(BOARD_W, HUD_TOP, large_text=True)
    large_eq = hud_target_px(
        BOARD_W, HUD_TOP, kind="armor", large_text=True
    )
    assert large_eq[1] < large_inv[1]
    # Always inside the HUD strip, left of the minimap column.
    for x, y in (inventory, equipment, large_inv, large_eq):
        assert 0 < x < BOARD_W // 2
        assert HUD_TOP < y < HUD_TOP + HUD_HEIGHT


def test_flight_trail_arrival_and_prune():
    tracker = _tracker(_item(color=(220, 80, 80)))
    (frame,) = tracker.frames(1000, tile_size=TILE_SIZE, target=_target)
    # Launches from the pickup tile centre.
    assert (frame.x, frame.y) == (20.5 * TILE_SIZE, 10.5 * TILE_SIZE)
    assert frame.progress == 0.0 and frame.shape == "circle"
    assert frame.target == _target("potion")

    (frame,) = tracker.frames(
        1000 + FLY_MS // 2, tile_size=TILE_SIZE, target=_target
    )
    assert 0.4 < frame.progress < 0.6
    assert frame.alpha == 255
    assert len(frame.trail) >= 5
    # Trail samples fade and shrink behind the mote.
    alphas = [point.alpha for point in frame.trail]
    assert alphas == sorted(alphas, reverse=True)
    assert frame.ring_alpha == 0

    (landed,) = tracker.frames(
        1000 + FLY_MS, tile_size=TILE_SIZE, target=_target
    )
    assert landed.progress == 1.0
    assert (landed.x, landed.y) == landed.target
    assert landed.ring_alpha > 0 and landed.ring_radius_px > 0
    (ring,) = tracker.frames(
        1000 + FLY_MS + ARRIVAL_MS // 2,
        tile_size=TILE_SIZE,
        target=_target,
    )
    # Ring expands and fades; the wake dissolves with it.
    assert ring.ring_radius_px > landed.ring_radius_px
    assert ring.ring_alpha < landed.ring_alpha
    assert ring.trail[0].alpha < frame.trail[0].alpha

    # Finished motes prune themselves.
    assert tracker.frames(
        1000 + FLY_MS + ARRIVAL_MS, tile_size=TILE_SIZE, target=_target
    ) == ()
    assert tracker.active_count == 0


def test_multi_pickup_staggers_in_queue_order():
    tracker = _tracker(
        _item(),
        _item("arrows", "ammo"),
        _item("brass_key", "key"),
    )
    frames = tracker.frames(500, tile_size=TILE_SIZE, target=_target)
    # Only the first launches immediately; the rest wait their beat.
    assert [frame.key for frame in frames] == ["health_potion"]
    frames = tracker.frames(
        500 + STAGGER_MS, tile_size=TILE_SIZE, target=_target
    )
    assert [frame.key for frame in frames] == ["health_potion", "arrows"]
    assert frames[0].progress > frames[1].progress
    frames = tracker.frames(
        500 + 2 * STAGGER_MS, tile_size=TILE_SIZE, target=_target
    )
    assert [frame.shape for frame in frames] == [
        "circle",
        "triangle",
        "ring",
    ]


def test_reduced_motion_and_intensity_zero_are_instant():
    for kwargs in ({"reduced_motion": True}, {"intensity": 0}):
        tracker = _tracker(_item())
        assert tracker.frames(
            1000, tile_size=TILE_SIZE, target=_target, **kwargs
        ) == ()
        assert tracker.pending_count == 0
        assert tracker.active_count == 0
    # Toggling mid-flight stills the screen at once.
    tracker = _tracker(_item())
    assert tracker.frames(1000, tile_size=TILE_SIZE, target=_target)
    assert tracker.frames(
        1200, tile_size=TILE_SIZE, target=_target, reduced_motion=True
    ) == ()
    assert tracker.active_count == 0


def test_intensity_50_dims_and_thins_trail():
    full = _tracker(_item())
    half = _tracker(_item())
    at = 1000 + FLY_MS // 2
    full.frames(1000, tile_size=TILE_SIZE, target=_target)
    half.frames(1000, tile_size=TILE_SIZE, target=_target, intensity=50)
    (full_frame,) = full.frames(at, tile_size=TILE_SIZE, target=_target)
    (half_frame,) = half.frames(
        at, tile_size=TILE_SIZE, target=_target, intensity=50
    )
    assert half_frame.alpha < full_frame.alpha
    assert 0 < len(half_frame.trail) < len(full_frame.trail)
    # Same path either way: intensity never moves the mote.
    assert (half_frame.x, half_frame.y) == (full_frame.x, full_frame.y)


def test_cap_determinism_junk_and_clock_rewind():
    tracker = PickupFlyTracker()
    for index in range(MAX_MOTES + 5):
        tracker.queue(_item(f"item_{index}", "potion", (index, 1)))
    assert tracker.pending_count == MAX_MOTES
    tracker.frames(1000, tile_size=TILE_SIZE, target=_target)
    frames = tracker.frames(
        1000 + (MAX_MOTES - 1) * STAGGER_MS,
        tile_size=TILE_SIZE,
        target=_target,
    )
    assert len(frames) == MAX_MOTES

    # Identical inputs resolve identically (no RNG anywhere).
    first = _tracker(_item(), _item("arrows", "ammo"))
    second = _tracker(_item(), _item("arrows", "ammo"))
    for now in (0, 200, 700, 900):
        assert first.frames(
            now, tile_size=TILE_SIZE, target=_target
        ) == second.frames(now, tile_size=TILE_SIZE, target=_target)

    # Junk duck-typed items degrade to a diamond, never raise.
    class Junk:
        pass

    tracker = PickupFlyTracker()
    assert tracker.queue(Junk())
    (frame,) = tracker.frames(0, tile_size=TILE_SIZE, target=_target)
    assert frame.shape == "diamond" and len(frame.color) == 3

    # A rewound clock restarts flights instead of freezing them.
    tracker = _tracker(_item())
    tracker.frames(5000, tile_size=TILE_SIZE, target=_target)
    (frame,) = tracker.frames(100, tile_size=TILE_SIZE, target=_target)
    assert frame.progress == 0.0


def _lit_pixels(surface):
    return sum(
        1
        for x in range(0, surface.get_width(), 2)
        for y in range(0, surface.get_height(), 2)
        if surface.get_at((x, y))[:3] != (0, 0, 0)
    )


def test_render_all_shapes_modes_and_palettes(screen):
    kinds = list(KIND_SHAPES) + ["mystery"]
    tracker = _tracker(
        *[
            _item(f"item_{kind}", kind, (4 + index * 4, 6))
            for index, kind in enumerate(kinds)
        ]
    )
    tracker.frames(0, tile_size=TILE_SIZE, target=_target)
    # Last mote launches at (n-1)*STAGGER; the first lands and
    # prunes at FLY+ARRIVAL, so sample in the overlap window
    # where every kind is airborne at once.
    frames = tracker.frames(
        (len(kinds) - 1) * STAGGER_MS + 50,
        tile_size=TILE_SIZE,
        target=_target,
    )
    assert len(frames) == len(kinds)
    for mode, palette in (
        ("sprites", "default"),
        ("sprites", "colorblind"),
        ("sprites", "high_contrast"),
        ("shapes", "default"),  # simple diamond motes
        ("shapes", "colorblind"),
    ):
        surface = pygame.Surface(screen.get_size())
        surface.fill((0, 0, 0))
        draw_pickup_flies(surface, frames, mode=mode, palette=palette)
        assert _lit_pixels(surface) > 20, (mode, palette)
    # Empty input is a no-op.
    surface = pygame.Surface(screen.get_size())
    surface.fill((0, 0, 0))
    draw_pickup_flies(surface, (), mode="sprites", palette="default")
    assert _lit_pixels(surface) == 0


def test_real_pickup_queues_mote_and_still_counts(screen, font):
    game = Game(seed=42)
    potion = _item(position=game.player.position)
    game.items = [potion]
    before = game.inventory.get("health_potion", 0)
    game._pick_up_items()
    # Gameplay is untouched: the count lands instantly, item gone.
    assert game.inventory["health_potion"] == before + 1
    assert game.items == []
    assert game.pickup_fly.pending_count == 1
    # Drawing launches and flies the mote without side effects.
    inventory_before = dict(game.inventory)
    for now in (1000, 1300, 1700, 2200):
        draw(screen, game, font, now_ms=now)
    assert game.inventory == inventory_before
    assert game.pickup_fly.active_count == 0  # landed and pruned

    # Equipment pickups fly too (to the armor/weapon HUD line).
    game = Game(seed=42)
    armor = _item(
        "plate_armor", "armor", game.player.position, defense_bonus=9
    )
    game.items = [armor]
    game._pick_up_items()
    assert game.pickup_fly.pending_count == 1
    draw(screen, game, font, now_ms=1000)
    assert game.pickup_fly.active_count == 1

    # Reduced motion: pickup counts, no mote ever shows.
    game = Game(seed=42, reduced_motion=True)
    game.items = [_item(position=game.player.position)]
    before = game.inventory.get("health_potion", 0)
    game._pick_up_items()
    draw(screen, game, font, now_ms=1000)
    assert game.inventory["health_potion"] == before + 1
    assert game.pickup_fly.pending_count == 0
    assert game.pickup_fly.active_count == 0
