"""Screen effects: chromatic flash, damage arc, heal glow.

Presentation only: pure core math (``core/screen_effects.py``),
the ``VisualEffects`` tracking, the backquote chromatic option with its
persisted preference, and rendering in both renderers/palettes.
No gameplay, save, or RNG impact.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.palette import (
    load_chromatic_flash_preference,
    save_chromatic_flash_preference,
)
from aetherfall.core.screen_effects import (
    ARC_MS,
    ARC_REDUCED_MS,
    CHROMATIC_MAX_ALPHA,
    CHROMATIC_MAX_OFFSET_PX,
    CHROMATIC_MS,
    HEAL_MS,
    arc_points,
    resolve_chromatic,
    resolve_damage_arc,
    resolve_heal_glow,
)
from aetherfall.core.visuals import VisualEffects
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
)
from aetherfall.screen_effects_render import (
    apply_chromatic_flash,
    draw_damage_arcs,
    draw_heal_glow,
)

BOARD = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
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


def hero(hp=40):
    return Fighter("Hero", hp, 40, 8, 1, 10, position=HERO)


# --- chromatic flash core -------------------------------------------


def test_chromatic_decays_and_caps():
    first = resolve_chromatic(0, damage=8)
    assert first is not None
    assert first.offset_px <= CHROMATIC_MAX_OFFSET_PX
    assert first.alpha <= CHROMATIC_MAX_ALPHA
    later = resolve_chromatic(CHROMATIC_MS - 30, damage=8)
    assert later is None or later.alpha < first.alpha
    assert resolve_chromatic(CHROMATIC_MS, damage=8) is None
    assert resolve_chromatic(-1, damage=8) is None
    # Bigger hits split wider, capped.
    small = resolve_chromatic(0, damage=1)
    huge = resolve_chromatic(0, damage=99)
    assert small.offset_px < first.offset_px <= huge.offset_px
    assert huge.offset_px <= CHROMATIC_MAX_OFFSET_PX


def test_chromatic_gates():
    # Option off, intensity 0, reduced motion: each removes it.
    assert resolve_chromatic(0, damage=5, enabled=False) is None
    assert resolve_chromatic(0, damage=5, intensity=0) is None
    assert resolve_chromatic(0, damage=5, reduced_motion=True) is None
    assert resolve_chromatic(0, damage=0) is None
    half = resolve_chromatic(0, damage=8, intensity=50)
    full = resolve_chromatic(0, damage=8, intensity=100)
    assert half.alpha < full.alpha
    assert half.offset_px < full.offset_px


# --- damage arc core -------------------------------------------------


def test_arc_points_hug_attacker_edge():
    east = arc_points((1.0, 0.0), BOARD)
    assert all(x > BOARD[0] * 0.8 for x, _ in east)
    north = arc_points((0.0, -1.0), BOARD)
    assert all(y < BOARD[1] * 0.2 for _, y in north)
    west = arc_points((-1.0, 0.0), BOARD)
    assert all(x < BOARD[0] * 0.2 for x, _ in west)


def test_damage_arc_life_thickness_and_floor():
    arc = resolve_damage_arc(
        HERO, (30, 14), 0, 200, board_size_px=BOARD, damage=6
    )
    assert arc is not None and arc.sector == "east"
    assert arc.alpha > 0 and arc.thickness_px > 5
    assert (
        resolve_damage_arc(HERO, (30, 14), 0, ARC_MS, board_size_px=BOARD)
        is None
    )
    # Same tile: no direction, no arc.
    assert resolve_damage_arc(HERO, HERO, 0, 0, board_size_px=BOARD) is None
    # Information floor: intensity 0 still shows, fainter.
    faint = resolve_damage_arc(
        HERO, (30, 14), 0, 200, board_size_px=BOARD, damage=6, intensity=0
    )
    assert faint is not None and 0 < faint.alpha < arc.alpha
    # Reduced motion: steady alpha, base thickness, short life.
    reduced_a = resolve_damage_arc(
        HERO, (30, 14), 0, 10, board_size_px=BOARD,
        damage=9, reduced_motion=True,
    )
    reduced_b = resolve_damage_arc(
        HERO, (30, 14), 0, ARC_REDUCED_MS - 10, board_size_px=BOARD,
        damage=9, reduced_motion=True,
    )
    assert reduced_a.alpha == reduced_b.alpha
    assert reduced_a.thickness_px == reduced_b.thickness_px == 5.0
    assert (
        resolve_damage_arc(
            HERO, (30, 14), 0, ARC_REDUCED_MS,
            board_size_px=BOARD, reduced_motion=True,
        )
        is None
    )


# --- heal glow core --------------------------------------------------


def test_heal_glow_life_and_scaling():
    glow = resolve_heal_glow(200, amount=10)
    assert glow is not None
    assert glow.edge_alpha > 0 and glow.ring_alpha > 0
    assert resolve_heal_glow(HEAL_MS, amount=10) is None
    assert resolve_heal_glow(0, amount=0) is None
    small = resolve_heal_glow(200, amount=1)
    assert small.ring_alpha < glow.ring_alpha
    # Ring expands over the life (full motion).
    early = resolve_heal_glow(60, amount=10)
    late = resolve_heal_glow(500, amount=10)
    assert late.ring_radius_px > early.ring_radius_px
    # Intensity floor + reduced-motion static ring.
    faint = resolve_heal_glow(200, amount=10, intensity=0)
    assert faint is not None and faint.ring_alpha < glow.ring_alpha
    reduced_a = resolve_heal_glow(10, amount=10, reduced_motion=True)
    reduced_b = resolve_heal_glow(300, amount=10, reduced_motion=True)
    assert reduced_a.ring_radius_px == reduced_b.ring_radius_px
    assert reduced_a.ring_alpha == reduced_b.ring_alpha


# --- VisualEffects tracking ------------------------------------------


def test_observer_tracks_hero_hit_and_heal_only():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    fighter.hp -= 6
    effects.observe([(fighter, True, True)], 100)
    assert effects.chromatic_flash(100) is not None
    assert effects.chromatic_flash(100, enabled=False) is None
    assert effects.heal_glow(100) is None
    fighter.hp += 10
    effects.observe([(fighter, True, True)], 300)
    assert effects.heal_glow(300) is not None
    # Enemy damage/heal never raises screen cues.
    enemy = Fighter("Goblin", 10, 10, 3, 0, 10, position=(23, 14))
    effects.observe([(fighter, True, True), (enemy, False, True)], 1400)
    enemy.hp -= 5
    effects.observe([(fighter, True, True), (enemy, False, True)], 1500)
    assert effects.chromatic_flash(1500) is None
    enemy.hp += 3
    effects.observe([(fighter, True, True), (enemy, False, True)], 1600)
    assert effects.heal_glow(1600) is None


def test_arcs_ride_noted_attackers_only():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    # Unattributed damage (trap/poison): chromatic yes, arc no.
    fighter.hp -= 4
    effects.observe([(fighter, True, True)], 100)
    assert effects.damage_arcs(100, board_size_px=BOARD) == ()
    assert effects.chromatic_flash(100) is not None
    # Noted attacker: arc appears on that side.
    assert effects.note_hero_damage(HERO, (30, 14), damage=6)
    effects.observe([(fighter, True, True)], 200)
    arcs = effects.damage_arcs(250, board_size_px=BOARD)
    assert len(arcs) == 1 and arcs[0].sector == "east"


def test_reset_clears_screen_effects():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    fighter.hp -= 6
    effects.observe([(fighter, True, True)], 100)
    effects.note_hero_damage(HERO, (30, 14), damage=6)
    effects.observe([(fighter, True, True)], 150)
    effects.reset()
    assert effects.chromatic_flash(150) is None
    assert effects.damage_arcs(150, board_size_px=BOARD) == ()
    assert effects.heal_glow(150) is None


# --- option, preference, keys ----------------------------------------


def test_chromatic_preference_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    assert load_chromatic_flash_preference(path) is True
    assert save_chromatic_flash_preference(False, path)
    assert load_chromatic_flash_preference(path) is False
    assert save_chromatic_flash_preference(True, path)
    assert load_chromatic_flash_preference(path) is True


def test_f8_toggles_free_and_persists(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=1234, palette_path=path)
    assert game.chromatic_flash is True
    turns = game.turn_count
    handle_key(pygame.K_BACKQUOTE, game)
    assert game.chromatic_flash is False
    assert game.turn_count == turns
    assert load_chromatic_flash_preference(path) is False
    handle_key(pygame.K_BACKQUOTE, game)
    assert game.chromatic_flash is True
    # Menu fixed key works too.
    menu = Game(seed=1234, choosing_difficulty=True)
    handle_key(pygame.K_BACKQUOTE, menu)
    assert menu.chromatic_flash is False
    assert menu.choosing_difficulty
    # Help advertises it.
    assert any("chroma" in line for line in game.help_lines())


def test_restart_and_load_carry_chromatic():
    game = Game(seed=1234, chromatic_flash=False)
    fresh = handle_key(pygame.K_r, game)
    assert fresh.chromatic_flash is False


# --- rendering --------------------------------------------------------


def test_renderers_draw_and_gate(screen):
    screen.fill((20, 20, 30))
    state = resolve_chromatic(0, damage=8)
    apply_chromatic_flash(screen, BOARD, state)
    # Shapes / high-contrast / no state: untouched.
    before = pygame.image.tobytes(screen, "RGB")
    apply_chromatic_flash(screen, BOARD, state, mode="shapes")
    apply_chromatic_flash(
        screen, BOARD, state, palette="high_contrast"
    )
    apply_chromatic_flash(screen, BOARD, None)
    assert pygame.image.tobytes(screen, "RGB") == before

    arc = resolve_damage_arc(
        HERO, (30, 14), 0, 200, board_size_px=BOARD, damage=8
    )
    draw_damage_arcs(screen, (arc,))
    draw_damage_arcs(screen, ())  # no-op, no crash
    glow = resolve_heal_glow(200, amount=12)
    for palette in ("default", "colorblind", "high_contrast"):
        draw_heal_glow(screen, BOARD, (528, 348), glow, palette=palette)
    draw_heal_glow(screen, BOARD, (528, 348), None)


def test_full_frame_with_hit_and_heal(screen, font):
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            game = Game(seed=1234, palette=palette)
            draw(screen, game, font, renderer=renderer, now_ms=0)
            game.player.hp -= 7
            game.visual_effects.note_hero_damage(
                game.player.position,
                (game.player.position[0] + 5, game.player.position[1]),
                damage=7,
            )
            draw(screen, game, font, renderer=renderer, now_ms=100)
            game.player.hp += 7
            draw(screen, game, font, renderer=renderer, now_ms=300)
            # Option off + intensity 0 + reduced motion all draw clean.
            game.chromatic_flash = False
            game.effects_intensity = 0
            game.reduced_motion = True
            game.player.hp -= 3
            draw(screen, game, font, renderer=renderer, now_ms=400)


def test_gameplay_unchanged_by_option():
    on = Game(seed=1234, chromatic_flash=True)
    off = Game(seed=1234, chromatic_flash=False)
    assert on.player.position == off.player.position
    assert [e.position for e in on.enemies] == [
        e.position for e in off.enemies
    ]
    assert on.to_save_data() == off.to_save_data()
