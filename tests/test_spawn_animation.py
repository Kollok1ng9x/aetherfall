"""Enemy spawn-in / reveal animation (presentation only).

Pure core math (``core/spawn_animation.py``), the
``VisualEffects`` first-reveal tracking, and rendering in both
renderers/palettes. No gameplay, save, or RNG impact: the same
seed + inputs produce the same run, only pixels differ, and an
unseen enemy is never animated or revealed early.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.spawn_animation import (
    MAX_SPAWN_PARTICLES,
    MAX_SPAWN_PARTICLES_SPECIAL,
    MIN_ALPHA,
    MIN_SCALE,
    SINK_PX,
    SPAWN_MS,
    is_first_reveal,
    particle_count,
    resolve_spawn,
    ring_alpha,
    ring_kind,
    ring_points,
    ring_radius_fraction,
    spawn_alpha,
    spawn_particles,
    spawn_progress,
    spawn_scale,
    spawn_seed,
    spawn_y_offset_px,
)
from aetherfall.core.visuals import VisualEffects
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)

HERO = (22, 14)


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


def fighter(name="Goblin", hp=10, position=(23, 14), **kwargs):
    return Fighter(
        name, hp, max(hp, 10), 3, 0, 10, position=position, **kwargs
    )


def reveal(effects, hero, enemy, *, start=100, reduced_motion=False):
    """Baseline frame with the enemy unseen, then reveal it."""
    effects.observe(
        [(hero, True, True), (enemy, False, False)],
        0,
        reduced_motion=reduced_motion,
    )
    effects.observe(
        [(hero, True, True), (enemy, False, True)],
        start,
        reduced_motion=reduced_motion,
    )


# -- core math ----------------------------------------------------------


def test_spawn_window_is_about_200ms_and_expires():
    assert SPAWN_MS == 200
    assert spawn_progress(100, 99) is None
    assert spawn_progress(100, 100) == 0.0
    assert spawn_progress(100, 100 + SPAWN_MS - 1) is not None
    assert spawn_progress(100, 100 + SPAWN_MS) is None
    assert spawn_progress(100, 10_000) is None
    args = ((5, 5), "Slime", "slime", 100)
    assert resolve_spawn(*args, 99) is None
    assert resolve_spawn(*args, 100) is not None
    assert resolve_spawn(*args, 100 + SPAWN_MS) is None


def test_reduced_motion_is_instant_not_a_shorter_fade():
    # No window at all under reduced motion, at any timestamp.
    for now in (0, 50, 100, 199):
        assert spawn_progress(0, now, reduced_motion=True) is None
        assert (
            resolve_spawn(
                (5, 5), "Slime", "slime", 0, now, reduced_motion=True
            )
            is None
        )
    seed = spawn_seed("slime", "Slime", (5, 5))
    assert spawn_particles(seed, 0.5, reduced_motion=True) == ()


def test_fade_rise_scale_and_ring_endpoints():
    # Never invisible: the first frame is already plainly visible.
    assert spawn_alpha(0) == MIN_ALPHA > 100
    assert spawn_alpha(0) < spawn_alpha(0.5) < spawn_alpha(1) == 255
    assert spawn_scale(0) == MIN_SCALE
    assert MIN_SCALE < spawn_scale(0.5) < spawn_scale(1) == 1.0
    # Starts sunk below centre and rises into place.
    assert spawn_y_offset_px(0) == SINK_PX > 0
    assert spawn_y_offset_px(0.5) < SINK_PX
    assert spawn_y_offset_px(1) == 0
    # Ring expands while fading out.
    assert ring_radius_fraction(0) < ring_radius_fraction(0.5)
    assert ring_radius_fraction(0.5) < ring_radius_fraction(1)
    assert ring_alpha(0) > ring_alpha(0.5) > ring_alpha(1) == 0


def test_ring_shape_carries_the_tier():
    assert ring_kind() == "circle"
    assert ring_kind(is_elite=True) == "diamond"
    assert ring_kind(is_boss=True) == "octagon"
    # Distinct silhouettes, readable without color.
    assert len(ring_points("circle", 10)) == 20
    diamond = ring_points("diamond", 10)
    assert len(diamond) == 4
    assert diamond[0] == pytest.approx((0.0, -10.0))  # points up
    octagon = ring_points("octagon", 10)
    assert len(octagon) == 8
    # Flat top edge: the two highest points share a y.
    top = sorted(point[1] for point in octagon)[:2]
    assert top[0] == pytest.approx(top[1])
    assert ring_points("bogus", 10) == ring_points("circle", 10)
    elite = resolve_spawn(
        (5, 5), "Elite Goblin", "goblin", 0, 50, is_elite=True
    )
    boss = resolve_spawn((5, 5), "Boss", "boss", 0, 50, is_boss=True)
    normal = resolve_spawn((5, 5), "Goblin", "goblin", 0, 50)
    assert (normal.ring_kind, elite.ring_kind, boss.ring_kind) == (
        "circle",
        "diamond",
        "octagon",
    )
    assert elite.ring_width_px > normal.ring_width_px
    assert boss.ring_width_px > normal.ring_width_px


def test_particles_deterministic_and_intensity_scaled():
    seed = spawn_seed("goblin_skirmisher", "Goblin", (9, 9))
    assert seed == spawn_seed("goblin_skirmisher", "Goblin", (9, 9))
    assert seed != spawn_seed("goblin_skirmisher", "Goblin", (10, 9))
    full = spawn_particles(seed, 0.6, intensity=100)
    assert full and full == spawn_particles(seed, 0.6, intensity=100)
    assert len(full) <= MAX_SPAWN_PARTICLES
    assert len(spawn_particles(seed, 0.6, intensity=50)) <= len(full)
    assert spawn_particles(seed, 0.6, intensity=0) == ()
    assert spawn_particles(seed, 0.0) == ()
    assert spawn_particles(seed, 1.0) == ()
    assert particle_count(0) == 0
    assert particle_count(50) == MAX_SPAWN_PARTICLES // 2
    assert particle_count(100) == MAX_SPAWN_PARTICLES
    assert (
        particle_count(100, special=True) == MAX_SPAWN_PARTICLES_SPECIAL
    )
    # Intensity scales only the motes: fade/ring play at 0 too.
    state = resolve_spawn((9, 9), "Goblin", "goblin", 0, 100, intensity=0)
    assert state is not None and state.particles == ()
    assert state.alpha > MIN_ALPHA and state.ring_alpha > 0
    # Motes converge inward as the fighter materializes.
    early = spawn_particles(seed, 0.35)
    late = spawn_particles(seed, 0.9)
    def mean_radius(particles):
        return sum(abs(dx) + abs(dy) for dx, dy, *_ in particles) / len(
            particles
        )

    assert mean_radius(late) < mean_radius(early)


def test_first_reveal_predicate_never_animates_unseen():
    base = {
        "is_hero": False,
        "alive": True,
        "visible": True,
        "previously_visible": False,
        "already_revealed": False,
        "had_baseline": True,
    }
    assert is_first_reveal(**base)
    # Unseen, dead, hero, and already-revealed never animate.
    assert not is_first_reveal(**{**base, "visible": False})
    assert not is_first_reveal(**{**base, "alive": False})
    assert not is_first_reveal(**{**base, "is_hero": True})
    assert not is_first_reveal(**{**base, "already_revealed": True})
    # Staying visible is not a reveal.
    assert not is_first_reveal(**{**base, "previously_visible": True})
    # A brand-new fighter in sight animates only after a baseline
    # frame exists (floor entry/load baselines silently).
    assert is_first_reveal(**{**base, "previously_visible": None})
    assert not is_first_reveal(
        **{**base, "previously_visible": None, "had_baseline": False}
    )


# -- VisualEffects tracking ---------------------------------------------


def test_unseen_enemy_is_never_animated():
    effects = VisualEffects()
    hero = fighter("Hero", 40, HERO)
    enemy = fighter(key="goblin_skirmisher")
    for now in (0, 100, 200, 500):
        effects.observe([(hero, True, True), (enemy, False, False)], now)
        assert effects.spawn_state(enemy, now) is None
        assert effects.spawns(now) == ()


def test_first_reveal_animates_then_expires():
    effects = VisualEffects()
    hero = fighter("Hero", 40, HERO)
    enemy = fighter(key="goblin_skirmisher", color=(80, 200, 80))
    reveal(effects, hero, enemy, start=100)
    state = effects.spawn_state(enemy, 150)
    assert state is not None
    assert (state.name, state.key, state.ring_kind) == (
        "Goblin",
        "goblin_skirmisher",
        "circle",
    )
    assert state.color == (80, 200, 80)
    assert 0 < state.progress < 1 and state.particles
    assert MIN_ALPHA < state.alpha < 255
    assert state.y_offset_px > 0 and state.scale < 1.0
    assert effects.spawns(150) == (state,)
    # Timer expires: settled at full opacity from SPAWN_MS on.
    assert effects.spawn_state(enemy, 100 + SPAWN_MS) is None
    assert effects.spawns(100 + SPAWN_MS) == ()
    # Logical state untouched by the animation.
    assert (enemy.position, enemy.hp) == ((23, 14), 10)


def test_reveal_only_once_and_not_on_first_frame():
    hero = fighter("Hero", 40, HERO)
    # Already visible on the first observed frame (floor entry /
    # load): baseline only, no mass fade-in.
    effects = VisualEffects()
    enemy = fighter(key="goblin_skirmisher")
    effects.observe([(hero, True, True), (enemy, False, True)], 0)
    assert effects.spawn_state(enemy, 50) is None
    # Leaving and re-entering view never re-animates.
    effects.observe([(hero, True, True), (enemy, False, False)], 100)
    effects.observe([(hero, True, True), (enemy, False, True)], 200)
    assert effects.spawn_state(enemy, 250) is None

    # Same for an enemy whose first reveal did animate.
    effects = VisualEffects()
    other = fighter(position=(24, 14), key="slime")
    reveal(effects, hero, other, start=100)
    assert effects.spawn_state(other, 150) is not None
    effects.observe([(hero, True, True), (other, False, False)], 400)
    effects.observe([(hero, True, True), (other, False, True)], 500)
    assert effects.spawn_state(other, 550) is None


def test_new_enemy_appearing_in_sight_animates_hero_and_dead_do_not():
    effects = VisualEffects()
    hero = fighter("Hero", 40, HERO)
    effects.observe([(hero, True, True)], 0)
    # A fighter spawned in sight after the baseline materializes.
    spawned = fighter(key="slime")
    effects.observe([(hero, True, True), (spawned, False, True)], 100)
    assert effects.spawn_state(spawned, 150) is not None
    # The hero never spawn-animates.
    assert effects.spawn_state(hero, 150) is None
    # A corpse first seen visible does not materialize.
    dead = fighter(position=(24, 14), hp=0, key="slime")
    effects.observe(
        [(hero, True, True), (spawned, False, True), (dead, False, True)],
        200,
    )
    assert effects.spawn_state(dead, 250) is None


def test_reduced_motion_reveal_is_instant_in_tracker():
    hero = fighter("Hero", 40, HERO)
    enemy = fighter(key="goblin_skirmisher")
    effects = VisualEffects()
    reveal(effects, hero, enemy, start=100, reduced_motion=True)
    assert effects.spawn_state(enemy, 150) is None
    assert effects.spawns(150) == ()
    # Toggling reduced motion on mid-animation also settles it.
    effects = VisualEffects()
    reveal(effects, hero, enemy, start=100)
    assert effects.spawn_state(enemy, 150) is not None
    assert effects.spawn_state(enemy, 150, reduced_motion=True) is None
    assert effects.spawns(150, reduced_motion=True) == ()


def test_elite_and_boss_reveals_get_shape_rings_and_more_motes():
    hero = fighter("Hero", 40, HERO)
    for kwargs, kind in (
        ({"is_elite": True}, "diamond"),
        ({"is_boss": True}, "octagon"),
    ):
        effects = VisualEffects()
        enemy = fighter(key="goblin_skirmisher", **kwargs)
        reveal(effects, hero, enemy, start=100)
        state = effects.spawn_state(enemy, 200, intensity=100)
        assert state is not None and state.ring_kind == kind
        # Intensity scales the motes in the tracker too.
        assert effects.spawn_state(enemy, 200, intensity=0).particles == ()
        half = effects.spawn_state(enemy, 200, intensity=50)
        assert len(half.particles) <= len(state.particles)


def test_spawn_follows_a_step_and_cancels_unseen_or_dead():
    hero = fighter("Hero", 40, HERO)
    enemy = fighter(key="goblin_skirmisher")
    effects = VisualEffects()
    reveal(effects, hero, enemy, start=100)
    enemy.position = (24, 14)
    effects.observe([(hero, True, True), (enemy, False, True)], 150)
    state = effects.spawn_state(enemy, 160)
    assert state is not None and state.position == (24, 14)
    # Going unseen mid-animation cancels it (never drawn unseen).
    effects.observe([(hero, True, True), (enemy, False, False)], 170)
    assert effects.spawn_state(enemy, 180) is None
    assert effects.spawns(180) == ()

    effects = VisualEffects()
    reveal(effects, hero, enemy, start=100)
    enemy.hp = 0
    effects.observe([(hero, True, True), (enemy, False, True)], 150)
    assert effects.spawn_state(enemy, 160) is None


def test_reset_rebaselines_reveals():
    hero = fighter("Hero", 40, HERO)
    enemy = fighter(key="goblin_skirmisher")
    effects = VisualEffects()
    reveal(effects, hero, enemy, start=100)
    assert effects.spawn_state(enemy, 150) is not None
    effects.reset()
    # First frame after reset (new floor/load) baselines silently
    # even though the same enemy object is visible.
    effects.observe([(hero, True, True), (enemy, False, True)], 1000)
    assert effects.spawn_state(enemy, 1050) is None


# -- rendering ------------------------------------------------------------


def _lit_pixels(surface, center, radius=18):
    return sum(
        surface.get_at((x, y))[:3] != (0, 0, 0)
        for x in range(center[0] - radius, center[0] + radius)
        for y in range(center[1] - radius, center[1] + radius)
    )


def test_spawn_ring_draws_in_both_renderers_and_palettes(screen, font):
    position = (10, 10)
    center = (position[0] * TILE_SIZE + 12, position[1] * TILE_SIZE + 12)
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            for kwargs in ({}, {"is_elite": True}, {"is_boss": True}):
                state = resolve_spawn(
                    position, "Goblin", "goblin_skirmisher", 0, 60,
                    color=(80, 200, 80), **kwargs,
                )
                screen.fill((0, 0, 0))
                sprites.draw_spawn_animation(
                    screen, state, tile=TILE_SIZE, mode=mode,
                    palette=palette,
                )
                # Ring (and motes in sprites) mark the tile even
                # in the shapes fallback: shape first, not color.
                assert _lit_pixels(screen, center) > 20
    # Elite diamond vs boss octagon vs circle draw differently.
    images = []
    for kwargs in ({}, {"is_elite": True}, {"is_boss": True}):
        state = resolve_spawn(
            position, "Goblin", "goblin_skirmisher", 0, 60,
            color=(80, 200, 80), **kwargs,
        )
        screen.fill((0, 0, 0))
        sprites.draw_spawn_animation(
            screen, state, tile=TILE_SIZE, mode="shapes"
        )
        images.append(pygame.image.tobytes(screen, "RGB"))
    assert len(set(images)) == 3


def test_fighter_alpha_scale_fades_and_shrinks(screen, font):
    enemy = fighter(position=(10, 10), key="goblin_skirmisher",
                    color=(80, 200, 80))
    center = (10 * TILE_SIZE + 12, 10 * TILE_SIZE + 12)
    for mode in ("sprites", "shapes"):
        screen.fill((0, 0, 0))
        sprites.draw_fighter(screen, enemy, font, tile=TILE_SIZE, mode=mode)
        full = pygame.image.tobytes(screen, "RGB")
        full_lit = _lit_pixels(screen, center)
        # Defaults are pixel-identical to an explicit full draw.
        screen.fill((0, 0, 0))
        sprites.draw_fighter(
            screen, enemy, font, tile=TILE_SIZE, mode=mode,
            alpha=255, scale=1.0,
        )
        assert pygame.image.tobytes(screen, "RGB") == full
        # Mid-reveal: fainter and smaller, but still plainly there.
        screen.fill((0, 0, 0))
        sprites.draw_fighter(
            screen, enemy, font, tile=TILE_SIZE, mode=mode,
            alpha=MIN_ALPHA, scale=MIN_SCALE, offset=(0, SINK_PX),
        )
        assert pygame.image.tobytes(screen, "RGB") != full
        assert 0 < _lit_pixels(screen, center) <= full_lit


def test_draw_reveal_end_to_end_and_reduced_motion(screen, font):
    for palette in ("default", "colorblind"):
        for renderer in ("sprites", "shapes"):
            game = Game(seed=1234, palette=palette)
            draw(screen, game, font, renderer=renderer, now_ms=0)
            enemy = next(
                e for e in game.enemies if e.position not in game.visible
            )
            enemy.position = (
                game.player.position[0] + 2,
                game.player.position[1],
            )
            game.visible.add(enemy.position)
            before = (enemy.position, enemy.hp, game.player.hp)
            draw(screen, game, font, renderer=renderer, now_ms=100)
            state = game.visual_effects.spawn_state(enemy, 150)
            assert state is not None and state.position == enemy.position
            draw(screen, game, font, renderer=renderer, now_ms=150)
            # Expired: settled, and nothing leaked into the save.
            draw(
                screen, game, font, renderer=renderer,
                now_ms=100 + SPAWN_MS,
            )
            assert game.visual_effects.spawn_state(
                enemy, 100 + SPAWN_MS
            ) is None
            assert (enemy.position, enemy.hp, game.player.hp) == before
            assert "spawn" not in str(game.to_save_data())

    # Reduced motion: the same reveal is instant in a full draw.
    game = Game(seed=1234, reduced_motion=True)
    draw(screen, game, font, now_ms=0)
    enemy = next(e for e in game.enemies if e.position not in game.visible)
    enemy.position = (game.player.position[0] + 2, game.player.position[1])
    game.visible.add(enemy.position)
    draw(screen, game, font, now_ms=100)
    assert game.visual_effects.spawn_state(enemy, 150) is None
    assert game.visual_effects.spawns(150) == ()
