"""Sprite animation pass 2 (presentation only).

Walk cycles, attack arcs, boss intro, and per-species death
particles: pure core math (``core/sprite_animation.py``), the
``VisualEffects`` tracking (glide poses, noted attacks, first
boss sighting), and rendering in both renderers/palettes.
No gameplay/save/RNG impact; unseen attackers/bosses are never
animated or revealed early, and reduced motion stills poses
and arcs while the boss plate stays as a steady cue.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.death_dissolve import (
    dissolve_particles,
    particle_count,
    resolve_dissolve,
)
from aetherfall.core.sprite_animation import (
    ARC_SHAPES,
    ATTACK_ARC_MS,
    BOSS_INTRO_MS,
    DEATH_PROFILES,
    GAITS,
    REDUCED_BOSS_INTRO_MS,
    arc_shape_for,
    boss_intro_shape,
    death_particle_profile,
    gait_for,
    resolve_attack_arc,
    resolve_boss_intro,
    walk_pose,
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

ENEMY_KEYS = [
    "cave_bat", "goblin_skirmisher", "slime", "skeleton_archer",
    "cultist", "ember_imp", "frost_wraith", "obsidian_golem",
    "venom_viper", "aether_warden", "pyre_tyrant",
]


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
    return Fighter(name, hp, max(hp, 10), 3, 0, 10,
                   position=position, **kwargs)


# -- walk cycles ---------------------------------------------------------


def test_every_species_has_gait_arc_and_death_profile():
    for key in ENEMY_KEYS:
        assert key in GAITS and key in ARC_SHAPES
        assert key in DEATH_PROFILES
    assert gait_for("", is_hero=True) == "stride"
    assert gait_for("modded_thing") == "stride"
    assert arc_shape_for("", is_hero=True) == "slash"
    assert arc_shape_for("modded_thing") == "slash"
    assert death_particle_profile("modded_thing").shape == "square"
    assert death_particle_profile("", is_hero=True).motion == "rise"


def test_walk_pose_frames_feet_alternate_and_rest_is_none():
    poses = [walk_pose("", p, (1, 0), is_hero=True)
             for p in (0.1, 0.35, 0.6, 0.85)]
    assert [pose.frame for pose in poses] == [0, 1, 2, 3]
    # Feet swap forward/back across the cycle.
    assert poses[0].foot_left[0] > poses[1].foot_left[0]
    assert poses[0].foot_right[0] < poses[1].foot_right[0]
    for progress in (0.0, 1.0, -0.5, 2.0):
        assert walk_pose("", progress, (1, 0), is_hero=True) is None
    assert walk_pose("", 0.5, (0, 0), is_hero=True) is None
    assert walk_pose(
        "", 0.5, (1, 0), is_hero=True, reduced_motion=True) is None


def test_walk_gaits_differ_per_species():
    flutter = walk_pose("cave_bat", 0.3, (1, 0))
    assert flutter.gait == "flutter" and flutter.wing_px > 0
    assert flutter.foot_left == (0, 0)
    ooze = walk_pose("slime", 0.2, (0, 1))
    assert ooze.gait == "ooze" and ooze.scale_x != ooze.scale_y
    slither = walk_pose("venom_viper", 0.2, (1, 0))
    assert slither.gait == "slither" and slither.sway_px != 0
    glide = walk_pose("frost_wraith", 0.2, (1, 0))
    assert glide.gait == "glide" and glide.foot_left == (0, 0)
    stomp = [walk_pose("obsidian_golem", p, (1, 0))
             for p in (0.1, 0.35)]
    assert stomp[0].gait == "stomp"
    assert stomp[1].body_y_px > stomp[0].body_y_px  # heavy plant


def test_visual_effects_walk_pose_rides_the_glide():
    hero = fighter("Hero", 40, (5, 5))
    effects = VisualEffects()
    effects.observe([(hero, True, True)], 0)
    assert effects.walk_pose(hero, 50) is None  # at rest
    hero.position = (6, 5)
    effects.observe([(hero, True, True)], 100)
    pose = effects.walk_pose(hero, 160)
    assert pose is not None and pose.direction == (1, 0)
    assert effects.walk_pose(hero, 160, reduced_motion=True) is None
    assert effects.walk_pose(hero, 100 + 500) is None  # settled
    # Unseen glide: no pose (never reveals out-of-sight action).
    effects.observe([(hero, True, False)], 200)
    assert effects.walk_pose(hero, 210) is None


# -- attack arcs ---------------------------------------------------------


def test_attack_arc_window_shapes_and_ranged_streak():
    melee = resolve_attack_arc(
        (5, 5), (6, 5), "Hero", "", True, (240, 220, 120), 100, 180)
    assert melee is not None and not melee.ranged
    assert melee.shape == "slash" and melee.center_angle_deg == 0.0
    assert 0 < melee.alpha <= 235
    ranged = resolve_attack_arc(
        (5, 5), (9, 5), "Skeleton Archer", "skeleton_archer", False,
        (225, 220, 200), 100, 180)
    assert ranged is not None and ranged.ranged
    assert ranged.shape == "arrow"
    boss = resolve_attack_arc(
        (5, 5), (6, 5), "Pyre Tyrant", "pyre_tyrant", False,
        (235, 70, 40), 100, 180)
    assert boss.sweep_deg > melee.sweep_deg
    assert boss.radius_fraction > melee.radius_fraction
    args = ((5, 5), (6, 5), "Hero", "", True, (1, 2, 3), 100)
    assert resolve_attack_arc(*args, 99) is None
    assert resolve_attack_arc(*args, 100 + ATTACK_ARC_MS) is None
    assert resolve_attack_arc(
        (5, 5), (5, 5), "Hero", "", True, (1, 2, 3), 100, 150) is None


def test_attack_arc_reduced_motion_and_intensity():
    args = ((5, 5), (6, 5), "Goblin", "goblin_skirmisher", False,
            (80, 200, 80), 0)
    assert resolve_attack_arc(*args, 100, reduced_motion=True) is None
    assert resolve_attack_arc(*args, 100, intensity=0) is None
    full = resolve_attack_arc(*args, 200, intensity=100)
    half = resolve_attack_arc(*args, 200, intensity=50)
    assert half.alpha < full.alpha
    assert 0 < len(half.particles) <= len(full.particles)
    # Sparks only burst on impact (second half).
    assert resolve_attack_arc(*args, 40).particles == ()
    assert resolve_attack_arc(*args, 200).particles


def test_noted_attacks_materialise_and_cap():
    hero = fighter("Hero", 40, (5, 5))
    goblin = fighter(key="goblin_skirmisher", position=(6, 5))
    effects = VisualEffects()
    effects.observe([(hero, True, True), (goblin, False, True)], 0)
    assert effects.attack_arcs(50) == ()
    assert effects.note_attack(hero, goblin, attacker_is_hero=True)
    assert not effects.note_attack(hero, hero)
    effects.observe([(hero, True, True), (goblin, False, True)], 100)
    arcs = effects.attack_arcs(180)
    assert len(arcs) == 1 and arcs[0].is_hero
    assert effects.attack_arcs(180, reduced_motion=True) == ()
    assert effects.attack_arcs(100 + ATTACK_ARC_MS) == ()
    # A whirlwind-sized burst caps instead of wallpapering.
    for _ in range(10):
        effects.note_attack(hero, goblin, attacker_is_hero=True)
    effects.observe([(hero, True, True), (goblin, False, True)], 1000)
    assert len(effects.attack_arcs(1080)) == 6


# -- boss intro ----------------------------------------------------------


def test_boss_intro_window_plate_ring_and_shapes():
    args = ((8, 5), "Aether Warden", "aether_warden", (230, 80, 220), 0)
    early = resolve_boss_intro(*args, 100)
    late = resolve_boss_intro(*args, 800)
    assert early.shape == "diamond" and early.ray_count == 8
    assert late.ring_radius_fraction > early.ring_radius_fraction
    assert late.ring_alpha < early.ring_alpha
    assert early.plate_alpha > 0 and early.scale_pulse > 1.0
    assert early.particles
    assert resolve_boss_intro(*args, -1) is None
    assert resolve_boss_intro(*args, BOSS_INTRO_MS) is None
    tyrant = resolve_boss_intro(
        (8, 5), "Pyre Tyrant", "pyre_tyrant", (235, 70, 40), 0, 300)
    assert tyrant.shape == "flame" and tyrant.ray_count == 12
    assert boss_intro_shape("modded_boss") == "star"
    # Intensity scales rays/particles only; plate+ring always show.
    quiet = resolve_boss_intro(*args, 300, intensity=0)
    assert quiet.ray_alpha == 0 and quiet.particles == ()
    assert quiet.plate_alpha > 0 and quiet.ring_alpha > 0


def test_boss_intro_reduced_motion_is_steady_plate():
    state = resolve_boss_intro(
        (8, 5), "Aether Warden", "aether_warden", (230, 80, 220),
        0, 150, reduced_motion=True)
    assert state is not None and state.reduced_motion
    assert state.ray_count == 0 and state.particles == ()
    assert state.scale_pulse == 1.0 and state.plate_alpha > 0
    assert resolve_boss_intro(
        (8, 5), "Aether Warden", "aether_warden", (230, 80, 220),
        0, REDUCED_BOSS_INTRO_MS, reduced_motion=True) is None


def test_boss_intro_first_sight_only_and_never_unseen():
    hero = fighter("Hero", 40, (5, 5))
    boss = fighter("Aether Warden", 48, (8, 5),
                   key="aether_warden", is_boss=True)
    effects = VisualEffects()
    # Unseen boss: no intro, nothing revealed.
    effects.observe([(hero, True, True), (boss, False, False)], 0)
    assert effects.boss_intros(50) == ()
    # First sighting plays it (even on a baseline-style frame).
    effects.observe([(hero, True, True), (boss, False, True)], 100)
    intros = effects.boss_intros(300)
    assert len(intros) == 1 and intros[0].name == "Aether Warden"
    assert effects.boss_intro_state(boss, 300) is not None
    # Leaving and re-entering view never replays it.
    effects.observe([(hero, True, True), (boss, False, False)], 2000)
    effects.observe([(hero, True, True), (boss, False, True)], 2100)
    assert effects.boss_intros(2200) == ()
    # Reset (new floor) re-arms it; death mid-intro cancels.
    effects.reset()
    effects.observe([(hero, True, True), (boss, False, True)], 3000)
    assert effects.boss_intros(3200)
    boss.hp = 0
    effects.observe([(hero, True, True), (boss, False, True)], 3300)
    assert effects.boss_intros(3400) == ()


# -- death particles per species -----------------------------------------


def test_death_profiles_shape_motion_and_counts():
    slime = resolve_dissolve(
        (5, 5), "Slime", "slime", False, (90, 220, 190), 0, 300)
    assert slime.particle_shape == "drop"
    assert slime.particle_motion == "fall"
    imp = resolve_dissolve(
        (5, 5), "Ember Imp", "ember_imp", False, (255, 120, 60), 0, 300)
    assert imp.particle_shape == "ember"
    assert imp.particle_motion == "rise"
    # Bosses shed more chunks; intensity 0 / reduced shed none.
    assert particle_count(100, key="aether_warden") > particle_count(100)
    assert particle_count(0, key="aether_warden") == 0
    assert dissolve_particles(
        7, 0.5, key="slime", reduced_motion=True) == ()


def test_death_motion_fall_vs_rise_diverge():
    # Same seed/progress: falling drops end lower than rising embers.
    fall = dissolve_particles(42, 0.8, key="slime")
    rise = dissolve_particles(42, 0.8, key="ember_imp")
    assert fall and rise
    assert max(dy for _, dy, _, _ in fall) > max(
        dy for _, dy, _, _ in rise)
    # Deterministic: same inputs, same chunks.
    assert dissolve_particles(42, 0.8, key="slime") == fall


# -- rendering -----------------------------------------------------------


def _lit_pixels(surface, center, radius=30):
    return sum(
        surface.get_at((x, y))[:3] != (0, 0, 0)
        for x in range(max(0, center[0] - radius), center[0] + radius)
        for y in range(max(0, center[1] - radius), center[1] + radius)
    )


def test_attack_arc_and_boss_intro_draw_both_renderers(screen, font):
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            arc = resolve_attack_arc(
                (10, 10), (11, 10), "Hero", "", True,
                (240, 220, 120), 0, 150)
            screen.fill((0, 0, 0))
            sprites.draw_attack_arc(
                screen, arc, tile=TILE_SIZE, mode=mode, palette=palette)
            center = (10 * TILE_SIZE + 12, 10 * TILE_SIZE + 12)
            assert _lit_pixels(screen, center) > 20
            intro = resolve_boss_intro(
                (10, 10), "Pyre Tyrant", "pyre_tyrant",
                (235, 70, 40), 0, 350)
            screen.fill((0, 0, 0))
            sprites.draw_boss_intro(
                screen, intro, font, tile=TILE_SIZE, mode=mode,
                palette=palette)
            assert _lit_pixels(screen, center, radius=45) > 60
    # Melee shapes differ from each other (shape, not color alone).
    images = []
    for key in ("cave_bat", "slime", "obsidian_golem", "cultist"):
        arc = resolve_attack_arc(
            (10, 10), (11, 10), key, key, False, (200, 200, 200), 0, 200)
        screen.fill((0, 0, 0))
        sprites.draw_attack_arc(
            screen, arc, tile=TILE_SIZE, mode="shapes")
        images.append(pygame.image.tobytes(screen, "RGB"))
    assert len(set(images)) == len(images)


def test_walk_marks_and_squash_draw(screen, font):
    slime = fighter("Slime", 14, (10, 10), key="slime",
                    color=(90, 220, 190))
    pose = walk_pose("slime", 0.2, (1, 0))
    for mode in ("sprites", "shapes"):
        screen.fill((0, 0, 0))
        sprites.draw_fighter(
            screen, slime, font, tile=TILE_SIZE, mode=mode)
        plain = pygame.image.tobytes(screen, "RGB")
        screen.fill((0, 0, 0))
        sprites.draw_fighter(
            screen, slime, font, tile=TILE_SIZE, mode=mode,
            scale=pose.scale_x, scale_y=pose.scale_y, walk=pose)
        assert pygame.image.tobytes(screen, "RGB") != plain
    bat = fighter("Cave Bat", 6, (10, 10), key="cave_bat",
                  color=(150, 130, 200))
    screen.fill((0, 0, 0))
    sprites.draw_fighter(
        screen, bat, font, tile=TILE_SIZE, mode="sprites",
        walk=walk_pose("cave_bat", 0.3, (1, 0)))
    center = (10 * TILE_SIZE + 12, 10 * TILE_SIZE + 12)
    assert _lit_pixels(screen, center) > 40  # wings + body


def test_death_chunks_draw_shaped(screen, font):
    images = []
    for key, name in (("slime", "Slime"), ("frost_wraith", "Frost Wraith"),
                      ("obsidian_golem", "Obsidian Golem")):
        state = resolve_dissolve(
            (10, 10), name, key, False, (200, 200, 200), 0, 350)
        screen.fill((0, 0, 0))
        sprites.draw_death_dissolve(
            screen, state, font, tile=TILE_SIZE, mode="sprites")
        images.append(pygame.image.tobytes(screen, "RGB"))
        assert _lit_pixels(
            screen, (10 * TILE_SIZE + 12, 10 * TILE_SIZE + 12)) > 20
    assert len(set(images)) == 3


# -- end to end ----------------------------------------------------------


def test_game_attack_notes_arc_and_boss_intro_draws(screen, font):
    game = Game(seed=1234)
    draw(screen, game, font, now_ms=0)
    enemy = next(e for e in game.enemies if e.is_alive)
    enemy.position = (game.player.position[0] + 1,
                      game.player.position[1])
    game.visible.add(enemy.position)
    hp_before = enemy.hp
    game.player_move(1, 0)  # bump attack
    assert enemy.hp < hp_before
    draw(screen, game, font, now_ms=100)
    arcs = game.visual_effects.attack_arcs(180)
    assert arcs and arcs[0].is_hero and not arcs[0].ranged
    # Boss intro: place a boss in view on a fresh game.
    game = Game(seed=1234)
    draw(screen, game, font, now_ms=0)
    boss = game.enemies[0]
    boss.is_boss = True
    boss.key = "aether_warden"
    boss.name = "Aether Warden"
    boss.position = (game.player.position[0] + 3,
                     game.player.position[1])
    game.visible.add(boss.position)
    before = (boss.position, boss.hp, game.player.hp, game.turn_count)
    draw(screen, game, font, now_ms=100)
    assert game.visual_effects.boss_intros(300)
    draw(screen, game, font, now_ms=300)
    draw(screen, game, font, now_ms=100 + BOSS_INTRO_MS)
    assert game.visual_effects.boss_intros(100 + BOSS_INTRO_MS) == ()
    # Presentation only: state and save carry no animation data.
    assert (boss.position, boss.hp, game.player.hp,
            game.turn_count) == before
    assert "intro" not in str(game.to_save_data())
    assert "attack_arc" not in str(game.to_save_data())


def test_game_unseen_enemy_attack_notes_no_arc(screen, font):
    game = Game(seed=1234)
    draw(screen, game, font, now_ms=0)
    enemy = next(e for e in game.enemies if e.is_alive)
    enemy.position = (game.player.position[0] + 5,
                      game.player.position[1])
    game.visible.discard(enemy.position)
    game._note_attack(enemy, game.player)
    draw(screen, game, font, now_ms=100)
    assert game.visual_effects.attack_arcs(180) == ()
