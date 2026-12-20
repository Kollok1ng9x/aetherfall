"""Movement glow trails + dash afterimages (presentation only).

Lag-sampled ghosts along each visible fighter's glide path, with
a brighter elongated streak for an explicitly noted dash. All
headless/deterministic: reduced motion and effects intensity 0
remove trails entirely, unseen steps never trail, a fast
double-step never streaks, and nothing is saved.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.glow_trails import (
    DASH_GHOST_ALPHA,
    MAX_DASH_GHOSTS,
    MAX_MOVE_GHOSTS,
    MOVE_GHOST_ALPHA,
    ghost_alpha,
    ghost_count,
    ghost_radius_px,
    resolve_trail,
    trail_life_ms,
    trail_shape,
    travel_direction,
)
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.visuals import VisualEffects
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)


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


def move_trail(now=1120, **kwargs):
    return resolve_trail(
        (2.0, 2.0), (3, 2), 1000, now, glide_duration_ms=120,
        is_hero=True, **kwargs,
    )


def dash_trail(now=1240, **kwargs):
    return resolve_trail(
        (2.0, 2.0), (4, 2), 1000, now, glide_duration_ms=240,
        is_hero=True, dash=True, **kwargs,
    )


# -- pure math ------------------------------------------------------------


def test_ghost_count_scales_with_intensity_and_kind():
    assert ghost_count(100) == MAX_MOVE_GHOSTS == 3
    assert ghost_count(50) == 2
    assert ghost_count(0) == 0
    assert ghost_count(100, dash=True) == MAX_DASH_GHOSTS == 5
    assert ghost_count(50, dash=True) == 3
    assert ghost_count(0, dash=True) == 0
    # Reduced motion removes the trail at any intensity.
    assert ghost_count(100, reduced_motion=True) == 0
    assert ghost_count(100, dash=True, reduced_motion=True) == 0
    # Junk intensity means the default (full), like the settings file.
    assert ghost_count("loud") == MAX_MOVE_GHOSTS
    assert ghost_count(None, dash=True) == MAX_DASH_GHOSTS


def test_ghost_alpha_and_radius_decay_with_age_and_stay_tasteful():
    alphas = [ghost_alpha(i) for i in range(MAX_MOVE_GHOSTS)]
    assert alphas[0] == MOVE_GHOST_ALPHA
    assert alphas == sorted(alphas, reverse=True)
    assert all(0 < alpha <= 64 for alpha in alphas)
    dash_alphas = [ghost_alpha(i, dash=True) for i in range(MAX_DASH_GHOSTS)]
    assert dash_alphas[0] == DASH_GHOST_ALPHA > MOVE_GHOST_ALPHA
    assert dash_alphas == sorted(dash_alphas, reverse=True)
    # 50% is fainter but still visible; 0 / reduced motion is none.
    assert 0 < ghost_alpha(0, intensity=50) < ghost_alpha(0)
    assert ghost_alpha(0, intensity=0) == 0
    assert ghost_alpha(0, reduced_motion=True) == 0
    radii = [ghost_radius_px(i) for i in range(MAX_MOVE_GHOSTS)]
    assert radii == sorted(radii, reverse=True)
    # Inside the 24px tile: a trail never paints a neighbour tile.
    assert max(radii) < TILE_SIZE // 2
    assert ghost_radius_px(0, dash=True) > ghost_radius_px(0)


def test_trail_shape_carries_hero_enemy_and_dash_without_color():
    assert trail_shape(is_hero=True) == ("diamond", True)
    assert trail_shape(is_hero=False) == ("circle", False)
    assert trail_shape(is_hero=False, is_elite=True) == ("diamond", False)
    assert trail_shape(is_hero=False, is_boss=True) == ("octagon", False)
    assert trail_shape(is_hero=True, dash=True) == ("streak", True)
    assert travel_direction((2.0, 2.0), (4, 2)) == (1.0, 0.0)
    dx, dy = travel_direction((2.0, 2.0), (3, 3))
    assert dx == pytest.approx(dy) and dx**2 + dy**2 == pytest.approx(1.0)
    assert travel_direction((2.0, 2.0), (2, 2)) == (0.0, 0.0)


def test_resolve_trail_samples_the_glide_path_behind_the_fighter():
    assert move_trail(now=1000) == ()  # glide just started
    assert move_trail(now=999) == ()  # before it
    ghosts = move_trail(now=1120)  # arrival frame
    assert len(ghosts) == MAX_MOVE_GHOSTS
    # Oldest first (paint order): alpha/radius ascend toward the
    # fighter, positions advance along the path toward (3, 2).
    assert [g.index for g in ghosts] == [2, 1, 0]
    assert [g.alpha for g in ghosts] == sorted(g.alpha for g in ghosts)
    xs = [g.position[0] for g in ghosts]
    assert xs == sorted(xs) and 2.0 <= xs[0] and xs[-1] <= 3.0
    assert all(g.position[1] == 2.0 for g in ghosts)
    assert all(g.shape == "diamond" and g.filled for g in ghosts)
    # Deterministic: same inputs, same ghosts, every call.
    assert move_trail(now=1120) == ghosts


def test_trail_tail_catches_up_ghost_by_ghost_then_expires():
    # After arrival the oldest ghost reaches the destination and
    # drops first; the tail shrinks instead of popping out whole.
    counts = [len(move_trail(now=now)) for now in (1120, 1160, 1200, 1230)]
    assert counts == [3, 2, 1, 0]
    assert trail_life_ms(120) == 120 + 3 * 36
    assert move_trail(now=1000 + trail_life_ms(120)) == ()
    assert trail_life_ms(120, intensity=0) == 0
    assert trail_life_ms(120, reduced_motion=True) == 0
    assert trail_life_ms(0) == 0


def test_dash_trail_is_longer_brighter_and_elongated():
    ghosts = dash_trail()
    assert len(ghosts) == MAX_DASH_GHOSTS
    assert all(g.shape == "streak" and g.dash for g in ghosts)
    assert all(g.direction == (1.0, 0.0) for g in ghosts)
    assert ghosts[-1].alpha == DASH_GHOST_ALPHA
    # The streak spans the intermediate tile the dash leapt over.
    xs = [g.position[0] for g in ghosts]
    assert xs[0] < 3.0 < xs[-1] <= 4.0
    assert trail_life_ms(240, dash=True) > trail_life_ms(240)
    assert len(dash_trail(intensity=50)) == 3
    assert dash_trail(intensity=0) == ()
    assert dash_trail(reduced_motion=True) == ()


def test_resolve_trail_honours_settings_and_identity():
    assert move_trail(intensity=0) == ()
    assert move_trail(reduced_motion=True) == ()
    assert len(move_trail(intensity=50)) == 2
    enemy = resolve_trail(
        (3.0, 2.0), (3, 3), 0, 120, glide_duration_ms=120,
        is_hero=False, key="goblin_skirmisher", name="Goblin",
        color=(90, 200, 90),
    )
    assert enemy and all(
        g.shape == "circle" and not g.filled and not g.is_hero
        and g.key == "goblin_skirmisher" and g.color == (90, 200, 90)
        for g in enemy
    )


# -- observer -------------------------------------------------------------


def observed_step(fighter, is_hero, destination, *, visible=True):
    effects = VisualEffects()
    effects.observe([(fighter, is_hero, visible)], 0)
    fighter.position = destination
    effects.observe([(fighter, is_hero, visible)], 100)
    return effects


def test_observer_trails_visible_hero_and_enemy_steps():
    effects = observed_step(hero(), True, (3, 2))
    trails = effects.trails(220)
    assert len(trails) == MAX_MOVE_GHOSTS
    assert all(t.is_hero and t.shape == "diamond" for t in trails)
    assert effects.trails(220, reduced_motion=True) == ()
    assert effects.trails(220, intensity=0) == ()
    assert len(effects.trails(220, intensity=50)) == 2
    # Lingers past the 120ms glide, then expires for good.
    assert effects.trails(300)
    effects.observe([(hero(), True, True)], 100)  # other fighter: no-op
    enemy_effects = observed_step(goblin(), False, (3, 3))
    enemy_trails = enemy_effects.trails(220)
    assert enemy_trails and all(
        t.shape == "circle" and not t.filled for t in enemy_trails
    )
    elite = observed_step(goblin(is_elite=True), False, (4, 2))
    assert {t.shape for t in elite.trails(220)} == {"diamond"}
    boss = observed_step(goblin(is_boss=True), False, (4, 2))
    assert {t.shape for t in boss.trails(220)} == {"octagon"}


def test_unseen_first_sighting_and_teleport_never_trail():
    unseen = observed_step(goblin(), False, (3, 3), visible=False)
    assert unseen.trails(220) == ()
    # First sighting only baselines.
    effects = VisualEffects()
    effects.observe([(hero((3, 2)), True, True)], 100)
    assert effects.trails(220) == ()
    # A 3+ tile jump is a teleport: it snaps, no trail across.
    teleported = observed_step(hero(), True, (6, 2))
    assert teleported.trails(220) == ()


def test_double_step_is_not_a_dash_but_noted_dash_streaks():
    # Two tiles between frames without a note: ordinary trail.
    effects = observed_step(hero(), True, (4, 2))
    trails = effects.trails(340)
    assert trails and all(
        t.shape == "diamond" and not t.dash for t in trails
    )
    assert len(trails) == MAX_MOVE_GHOSTS
    # The same jump with an explicit note: the streak.
    fighter = hero()
    noted = VisualEffects()
    noted.observe([(fighter, True, True)], 0)
    assert noted.note_dash(fighter, (2, 2), (4, 2))
    fighter.position = (4, 2)
    noted.observe([(fighter, True, True)], 100)
    streak = noted.trails(340)
    assert len(streak) == MAX_DASH_GHOSTS
    assert all(t.shape == "streak" and t.dash for t in streak)


def test_note_dash_validation_and_stale_notes_expire():
    fighter = hero()
    effects = VisualEffects()
    effects.observe([(fighter, True, True)], 0)
    assert not effects.note_dash(fighter, (2, 2), (3, 2))  # one tile
    assert not effects.note_dash(fighter, (2, 2), (4, 4))  # diagonal
    assert not effects.note_dash(fighter, (2, 2), (2, 2))  # nowhere
    # A note whose jump never materialises expires on the next
    # frame and cannot streak a later unrelated double-step.
    assert effects.note_dash(fighter, (2, 2), (4, 2))
    effects.observe([(fighter, True, True)], 100)  # no move happened
    fighter.position = (4, 2)
    effects.observe([(fighter, True, True)], 200)
    assert all(not t.dash for t in effects.trails(440))


def test_snap_reset_and_death_clear_trails():
    fighter = hero()
    effects = VisualEffects()
    effects.observe([(fighter, True, True)], 0)
    assert effects.note_dash(fighter, (2, 2), (4, 2))
    effects.snap(fighter)  # blink: note and glide voided
    fighter.position = (4, 2)
    effects.observe([(fighter, True, True)], 100)
    assert all(not t.dash for t in effects.trails(340))
    effects.reset()
    assert effects.trails(340) == ()
    # Dying mid-trail ends it: the death dissolve owns the tile.
    dying = hero()
    effects = observed_step(dying, True, (3, 2))
    assert effects.trails(220)
    dying.hp = 0
    effects.observe([(dying, True, True)], 230)
    assert effects.trails(240) == ()


# -- renderer + game ------------------------------------------------------


def _painted_pixels(surface, background=(0, 0, 0)):
    width, height = surface.get_size()
    return sum(
        1
        for x in range(width)
        for y in range(height)
        if surface.get_at((x, y))[:3] != background
    )


def test_draw_glow_trails_paints_in_both_renderers_and_palettes(screen):
    ghosts = dash_trail()
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            surface = pygame.Surface((GRID_WIDTH * TILE_SIZE, 5 * TILE_SIZE))
            surface.fill((0, 0, 0))
            sprites.draw_glow_trails(
                surface, ghosts, tile=TILE_SIZE, mode=mode, palette=palette
            )
            assert _painted_pixels(surface) > 20, (mode, palette)
    # No ghosts is a clean no-op.
    surface = pygame.Surface((100, 100))
    surface.fill((0, 0, 0))
    sprites.draw_glow_trails(
        surface, (), tile=TILE_SIZE, mode="sprites"
    )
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


def test_game_dash_streaks_and_step_trails_without_touching_save(
    screen, font
):
    game = open_game()
    draw(screen, game, font, now_ms=0)
    assert game.begin_dash() and game.dash(1, 0)
    assert game.player.position == (7, 5)
    draw(screen, game, font, now_ms=1000)
    draw(screen, game, font, now_ms=1240)
    streak = game.visual_effects.trails(1240)
    assert len(streak) == MAX_DASH_GHOSTS
    assert all(t.shape == "streak" for t in streak)
    # Presentation only: the save carries no trail state and a
    # reduced-motion frame resolves no ghosts.
    assert not any("trail" in key for key in game.to_save_data())
    assert game.visual_effects.trails(1240, reduced_motion=True) == ()
    game.reduced_motion = True
    draw(screen, game, font, now_ms=1260)  # still renders cleanly
    # Shapes + colorblind keep the silhouette streak.
    game.reduced_motion = False
    draw(screen, game, font, renderer="shapes",
         palette="colorblind", now_ms=1280)
