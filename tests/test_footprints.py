"""Footprint / scuff trails (presentation only).

Visible steps leave alternating boot prints (hero), claw pads
(enemies), and dash scuffs in the biome's ground material.
Headless/deterministic: unseen steps are never recorded, prints
are never drawn from explored memory, teleports leave nothing,
memory is capped, reduced motion steps the fade, intensity 0
removes prints, and nothing is saved.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.footprints import (
    MAX_PRINTS,
    MAX_PRINTS_PER_OWNER,
    MAX_VISIBLE_PRINTS,
    PRINT_ALPHA,
    FootprintTracker,
    material_for_biome,
    print_alpha,
    print_colors,
    print_life_ms,
    print_marks,
    print_scale,
    print_shape,
    step_print_tiles,
)
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.visuals import VisualEffects
from aetherfall.footprints_render import draw_footprints
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)

ALL_TILES = {(x, y) for x in range(30) for y in range(30)}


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


def goblin(position=(3, 2), **kwargs):
    return Fighter(
        name="Goblin", hp=30, max_hp=30, attack=4, defense=0, speed=10,
        position=position, color=(90, 200, 90), key="goblin_skirmisher",
        **kwargs,
    )


def walked(owner=1, steps=5, *, is_hero=True, biome="stone_crypt", **kw):
    tracker = FootprintTracker()
    for index in range(steps):
        tracker.note_step(
            owner, (index, 2), (index + 1, 2), index * 1000,
            is_hero=is_hero, biome_key=biome, **kw,
        )
    return tracker


# -- materials / shapes ---------------------------------------------------


def test_biome_materials_and_fallback():
    assert material_for_biome("stone_crypt").key == "dust"
    assert material_for_biome("mossy_depths").key == "moss"
    assert material_for_biome("ember_halls").key == "ash"
    assert material_for_biome("frost_vault").key == "frost"
    assert material_for_biome("aether_deep").key == "aether"
    # Unknown / junk biomes degrade to dust, never raise.
    assert material_for_biome("future_biome").key == "dust"
    assert material_for_biome(None).key == "dust"
    assert material_for_biome(42).key == "dust"
    # Frost holds a print longest, loose dust shortest.
    lives = {
        key: print_life_ms(material_for_biome(key))
        for key in ("stone_crypt", "ember_halls", "frost_vault")
    }
    assert lives["frost_vault"] > lives["ember_halls"] > lives["stone_crypt"]


def test_shape_and_scale_read_without_color():
    assert print_shape(is_hero=True) == "boot"
    assert print_shape(is_hero=False) == "claw"
    assert print_shape(is_hero=True, dash=True) == "scuff"
    assert print_scale(is_hero=True, is_boss=True) == 1.0
    assert print_scale(is_hero=False) == 1.0
    assert print_scale(is_hero=False, is_elite=True) > 1.0
    assert (
        print_scale(is_hero=False, is_boss=True)
        > print_scale(is_hero=False, is_elite=True)
    )


def test_print_colors_per_palette():
    frost = material_for_biome("frost_vault")
    for palette in ("default", "colorblind", "high_contrast", "junk"):
        fill, accent = print_colors(
            frost, palette, is_hero=True, color=(240, 220, 120)
        )
        assert all(0 <= channel <= 255 for channel in fill + accent)
    # High contrast uses the fighter color outright, white accent.
    fill, accent = print_colors(
        frost, "high_contrast", is_hero=False,
        key="goblin_skirmisher", color=(90, 200, 90),
    )
    assert accent == (255, 255, 255)
    assert fill != frost.base_color
    # Material still shows in the default palette: frost prints
    # are paler/bluer than ash prints for the same fighter.
    frost_fill, _ = print_colors(frost, "default", is_hero=True)
    ash_fill, _ = print_colors(
        material_for_biome("ember_halls"), "default", is_hero=True
    )
    assert frost_fill[2] > ash_fill[2]


# -- step tiles / tracker -------------------------------------------------


def test_step_print_tiles():
    assert step_print_tiles((2, 2), (3, 2)) == ((3, 2),)
    assert step_print_tiles((2, 2), (3, 3)) == ((3, 3),)
    # Straight / diagonal double-step prints midpoint + landing.
    assert step_print_tiles((2, 2), (4, 2)) == ((3, 2), (4, 2))
    assert step_print_tiles((2, 2), (4, 4)) == ((3, 3), (4, 4))
    assert step_print_tiles((4, 2), (2, 2)) == ((3, 2), (2, 2))
    # Knight-ish: landing only, never invent the corner path.
    assert step_print_tiles((2, 2), (4, 3)) == ((4, 3),)
    # No step / teleport: nothing.
    assert step_print_tiles((2, 2), (2, 2)) == ()
    assert step_print_tiles((2, 2), (6, 2)) == ()
    assert step_print_tiles((2, 2), (5, 5)) == ()


def test_tracker_alternates_feet_and_orders_oldest_first():
    tracker = walked(steps=4)
    prints = tracker.resolve(3500, visible=ALL_TILES)
    assert [p.position for p in prints] == [(1, 2), (2, 2), (3, 2), (4, 2)]
    assert [p.side for p in prints] == [-1, 1, -1, 1]
    assert all(p.shape == "boot" and p.is_hero for p in prints)
    # Newest is brightest: travel direction reads at a glance.
    alphas = [p.alpha for p in prints]
    assert alphas == sorted(alphas)
    assert alphas[-1] <= PRINT_ALPHA


def test_tracker_enemy_claw_and_dash_scuff():
    tracker = FootprintTracker()
    tracker.note_step(7, (3, 5), (3, 4), 0, is_hero=False, key="goblin")
    tracker.note_step(
        1, (2, 2), (4, 2), 0, is_hero=True, dash=True,
        biome_key="ember_halls",
    )
    prints = tracker.resolve(500, visible=ALL_TILES)
    claw = [p for p in prints if not p.is_hero]
    scuffs = [p for p in prints if p.shape == "scuff"]
    assert len(claw) == 1 and claw[0].shape == "claw"
    assert [p.position for p in scuffs] == [(3, 2), (4, 2)]
    assert all(p.material.key == "ash" for p in scuffs)


def test_tracker_restep_refreshes_instead_of_stacking():
    tracker = FootprintTracker()
    tracker.note_step(1, (2, 2), (3, 2), 0, is_hero=True)
    tracker.note_step(1, (3, 2), (4, 2), 1000, is_hero=True)
    tracker.note_step(1, (4, 2), (3, 2), 2000, is_hero=True)  # back
    prints = tracker.resolve(2500, visible=ALL_TILES)
    assert [p.position for p in prints] == [(4, 2), (3, 2)]
    assert prints[-1].direction == (-1, 0)  # refreshed, newest last
    # A different owner on the same tile coexists.
    tracker.note_step(2, (2, 2), (3, 2), 2600, is_hero=False)
    assert len(tracker.resolve(2700, visible=ALL_TILES)) == 3


def test_tracker_caps_bound_memory():
    tracker = FootprintTracker()
    # One owner pacing forever: per-owner cap holds.
    for index in range(MAX_PRINTS_PER_OWNER * 4):
        tracker.note_step(
            1, (index, 2), (index + 1, 2), index * 100, is_hero=True
        )
    assert len(tracker) == MAX_PRINTS_PER_OWNER
    # Many owners: global cap holds, newest survive.
    for owner in range(2, 40):
        for index in range(10):
            tracker.note_step(
                owner, (index, owner), (index + 1, owner),
                100_000 + owner * 100 + index, is_hero=False,
            )
    assert len(tracker) <= MAX_PRINTS
    resolved = tracker.resolve(200_000, visible=ALL_TILES)
    assert len(resolved) <= MAX_VISIBLE_PRINTS
    # Stride parity prunes to live owners.
    tracker.prune_owners({1})
    made = tracker.note_step(99, (0, 0), (1, 0), 200_100, is_hero=False)
    assert made[0].side == -1  # fresh owner starts on the left foot


def test_tracker_expiry_and_reset():
    tracker = walked(steps=3, biome="stone_crypt")
    life = print_life_ms(material_for_biome("stone_crypt"))
    assert tracker.resolve(life - 1, visible=ALL_TILES)
    assert tracker.resolve(life + 2000, visible=ALL_TILES) == ()
    assert len(tracker) == 0  # resolve prunes expired memory
    tracker = walked(steps=3)
    tracker.reset()
    assert len(tracker) == 0
    assert tracker.resolve(500, visible=ALL_TILES) == ()


# -- visibility: never reveal unseen enemies ------------------------------


def test_resolve_withholds_prints_outside_current_view():
    tracker = FootprintTracker()
    tracker.note_step(7, (8, 8), (9, 8), 0, is_hero=False, key="goblin")
    tracker.note_step(1, (2, 2), (3, 2), 0, is_hero=True)
    # Enemy print tile no longer watched: withheld even though it
    # was visible when stepped (no reporting from memory).
    visible = {(2, 2), (3, 2)}
    prints = tracker.resolve(500, visible=visible)
    assert [p.position for p in prints] == [(3, 2)]
    assert tracker.resolve(500, visible=set()) == ()
    # It is withheld, not deleted: watching again shows it.
    assert len(tracker.resolve(600, visible=ALL_TILES)) == 2


def observed(effects, fighter, is_hero, now, *, visible=True, **kw):
    effects.observe([(fighter, is_hero, visible)], now, **kw)


def test_observer_records_only_visible_steps():
    # Visible enemy step prints; hero step prints.
    effects = VisualEffects()
    enemy = goblin()
    observed(effects, enemy, False, 0)
    enemy.position = (4, 2)
    observed(effects, enemy, False, 100)
    prints = effects.footprints(600, visible=ALL_TILES)
    assert [(p.position, p.shape) for p in prints] == [((4, 2), "claw")]

    # Unseen enemy movement is never recorded.
    effects = VisualEffects()
    enemy = goblin()
    observed(effects, enemy, False, 0, visible=False)
    enemy.position = (4, 2)
    observed(effects, enemy, False, 100, visible=False)
    assert effects.footprints(600, visible=ALL_TILES) == ()
    # Stepping into view: origin unseen, so no print either.
    enemy.position = (5, 2)
    observed(effects, enemy, False, 200, visible=True)
    assert effects.footprints(600, visible=ALL_TILES) == ()
    # Stepping out of view: landing unseen, no print.
    enemy.position = (6, 2)
    observed(effects, enemy, False, 300, visible=False)
    assert effects.footprints(600, visible=ALL_TILES) == ()
    # Now a fully visible step prints.
    enemy.position = (7, 2)
    observed(effects, enemy, False, 400, visible=False)
    enemy.position = (8, 2)
    observed(effects, enemy, False, 500, visible=True)
    assert effects.footprints(600, visible=ALL_TILES) == ()
    enemy.position = (9, 2)
    observed(effects, enemy, False, 600, visible=True)
    prints = effects.footprints(900, visible=ALL_TILES)
    assert [p.position for p in prints] == [(9, 2)]


def test_observer_first_sighting_teleport_death_and_reset():
    effects = VisualEffects()
    fighter = hero()
    observed(effects, fighter, True, 0)  # baseline only
    assert effects.footprints(500, visible=ALL_TILES) == ()
    fighter.position = (7, 2)  # teleport
    observed(effects, fighter, True, 100)
    assert effects.footprints(500, visible=ALL_TILES) == ()
    fighter.position = (8, 2)  # real step
    observed(effects, fighter, True, 200)
    assert len(effects.footprints(500, visible=ALL_TILES)) == 1
    # Death leaves the existing print to fade; no new print.
    fighter.hp = 0
    fighter.position = (9, 2)
    observed(effects, fighter, True, 300)
    assert len(effects.footprints(500, visible=ALL_TILES)) == 1
    effects.reset()
    assert effects.footprints(500, visible=ALL_TILES) == ()


def test_observer_dash_scuffs_but_double_step_prints():
    fighter = hero()
    effects = VisualEffects()
    observed(effects, fighter, True, 0)
    fighter.position = (4, 2)  # fast double-step, no note
    observed(effects, fighter, True, 100)
    prints = effects.footprints(600, visible=ALL_TILES)
    assert [p.shape for p in prints] == ["boot", "boot"]

    fighter = hero()
    effects = VisualEffects()
    observed(effects, fighter, True, 0)
    assert effects.note_dash(fighter, (2, 2), (4, 2))
    fighter.position = (4, 2)
    observed(effects, fighter, True, 100, biome_key="frost_vault")
    prints = effects.footprints(600, visible=ALL_TILES)
    assert [p.shape for p in prints] == ["scuff", "scuff"]
    assert all(p.material.key == "frost" for p in prints)
    # The dash note is still consumed for the glow trail.
    assert effects.trails(340) and all(t.dash for t in effects.trails(340))


def test_observer_snap_blink_leaves_no_print():
    fighter = hero()
    effects = VisualEffects()
    observed(effects, fighter, True, 0)
    fighter.position = (3, 2)
    effects.snap(fighter)  # blink one tile: re-baselined
    observed(effects, fighter, True, 100)
    assert effects.footprints(500, visible=ALL_TILES) == ()


# -- fade / intensity / reduced motion ------------------------------------


def test_print_alpha_curve():
    dust = material_for_biome("stone_crypt")
    life = print_life_ms(dust)
    assert print_alpha(-1, dust) == 0
    assert print_alpha(life, dust) == 0
    assert print_alpha(500, dust, intensity=0) == 0
    fresh = print_alpha(500, dust)
    mid = print_alpha(life // 2, dust)
    old = print_alpha(life - 500, dust)
    assert fresh > mid > old > 0
    # Rank fade: oldest in a trail is dimmer at the same age.
    assert print_alpha(500, dust, rank_fraction=1.0) < fresh
    # Intensity 50 is fainter but present.
    assert 0 < print_alpha(500, dust, intensity=50) < fresh


def test_reduced_motion_steps_the_fade():
    dust = material_for_biome("stone_crypt")
    life = print_life_ms(dust)
    # No fade-in, and steady within a band.
    assert print_alpha(0, dust, reduced_motion=True) > 0
    band = print_alpha(100, dust, reduced_motion=True)
    assert print_alpha(life // 4, dust, reduced_motion=True) == band
    assert print_alpha(life // 2, dust, reduced_motion=True) < band
    assert (
        print_alpha(life - 100, dust, reduced_motion=True)
        < print_alpha(life // 2, dust, reduced_motion=True)
    )
    assert print_alpha(life, dust, reduced_motion=True) == 0


def test_intensity_and_reduced_motion_thin_the_trail():
    tracker = walked(steps=10)
    full = tracker.resolve(9500, visible=ALL_TILES)
    half = tracker.resolve(9500, visible=ALL_TILES, intensity=50)
    reduced = tracker.resolve(9500, visible=ALL_TILES, reduced_motion=True)
    assert len(full) == 10
    assert len(half) == 5 and len(reduced) == 5
    # The newest prints survive thinning.
    assert half[-1].position == full[-1].position == (10, 2)
    assert tracker.resolve(9500, visible=ALL_TILES, intensity=0) == ()


# -- geometry -------------------------------------------------------------


def test_print_marks_stay_inside_tile_and_encode_shape():
    for biome in (
        "stone_crypt", "mossy_depths", "ember_halls",
        "frost_vault", "aether_deep",
    ):
        for is_hero, dash, boss in (
            (True, False, False), (True, True, False),
            (False, False, False), (False, False, True),
        ):
            for dx, dy in (
                (x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y
            ):
                tracker = FootprintTracker()
                tracker.note_step(
                    1, (5, 5),
                    (5 + dx * (2 if dash else 1), 5 + dy * (2 if dash else 1)),
                    0, is_hero=is_hero, is_boss=boss,
                    biome_key=biome, dash=dash,
                )
                for resolved in tracker.resolve(500, visible=ALL_TILES):
                    for mark in print_marks(resolved, tile=TILE_SIZE):
                        for x, y in mark.points:
                            assert abs(x) <= TILE_SIZE / 2
                            assert abs(y) <= TILE_SIZE / 2
    # Boot = sole + heel; claw = pad + three toe ticks; scuff is
    # longer than a boot sole.
    boot = walked(steps=1).resolve(500, visible=ALL_TILES)[0]
    boot_marks = print_marks(boot)
    assert [m.role for m in boot_marks] == ["soft", "fill", "accent"]
    claw_tracker = FootprintTracker()
    claw_tracker.note_step(2, (2, 2), (3, 2), 0, is_hero=False)
    claw = claw_tracker.resolve(500, visible=ALL_TILES)[0]
    claw_marks = print_marks(claw)
    assert sum(1 for m in claw_marks if m.kind == "line") == 3
    # Left and right feet offset to opposite sides of the stride.
    tracker = walked(steps=2)
    left, right = tracker.resolve(1500, visible=ALL_TILES)
    left_y = print_marks(left)[1].points[0][1]
    right_y = print_marks(right)[1].points[0][1]
    assert (left_y < 0) != (right_y < 0)


# -- renderer + game ------------------------------------------------------


def _painted_pixels(surface, background=(0, 0, 0)):
    width, height = surface.get_size()
    return sum(
        1
        for x in range(width)
        for y in range(height)
        if surface.get_at((x, y))[:3] != background
    )


def test_draw_footprints_paints_in_both_renderers_and_palettes(screen):
    tracker = walked(steps=4, biome="frost_vault")
    tracker.note_step(9, (2, 5), (3, 5), 3000, is_hero=False, key="goblin")
    prints = tracker.resolve(3500, visible=ALL_TILES)
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            surface = pygame.Surface((10 * TILE_SIZE, 8 * TILE_SIZE))
            surface.fill((0, 0, 0))
            draw_footprints(
                surface, prints, tile=TILE_SIZE, mode=mode, palette=palette
            )
            assert _painted_pixels(surface) > 20, (mode, palette)
    surface = pygame.Surface((100, 100))
    surface.fill((0, 0, 0))
    draw_footprints(surface, (), tile=TILE_SIZE, mode="sprites")
    assert _painted_pixels(surface) == 0


def open_game(**kwargs):
    game = Game(seed=42, **kwargs)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def test_game_hero_leaves_prints_without_touching_save(screen, font):
    game = open_game()
    draw(screen, game, font, now_ms=0)
    assert game.visual_effects.footprints(
        0, visible=game.visible
    ) == ()
    game.player.position = (6, 5)
    game._update_fov()
    draw(screen, game, font, now_ms=1000)
    prints = game.visual_effects.footprints(1500, visible=game.visible)
    assert [(p.position, p.shape) for p in prints] == [((6, 5), "boot")]
    # Presentation only: no print state in the save, and the
    # frame renders in shapes/colorblind and reduced motion.
    assert not any("footprint" in key or "print" in key
                   for key in game.to_save_data())
    draw(screen, game, font, renderer="shapes",
         palette="colorblind", now_ms=1600)
    game.reduced_motion = True
    draw(screen, game, font, now_ms=1700)
    game.reduced_motion = False
    game.effects_intensity = 0
    draw(screen, game, font, now_ms=1800)
    assert game.visual_effects.footprints(
        1800, visible=game.visible, intensity=0
    ) == ()
