"""Damage-direction chevron + death dissolve (presentation only).

Pure core math (``core/damage_direction.py``,
``core/death_dissolve.py``), the ``VisualEffects`` tracking, the
game's explicit attacker attribution, and rendering in both
renderers/palettes. No gameplay, save, or RNG impact: the same
seed + inputs produce the same run, only pixels differ.
"""

import math
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.damage_direction import (
    EDGE_INSET_PX,
    INDICATOR_MS,
    MAX_INDICATORS,
    REDUCED_INDICATOR_MS,
    direction_vector,
    edge_anchor,
    indicator_alpha,
    indicator_size_px,
    resolve_indicator,
    sector_name,
)
from aetherfall.core.death_dissolve import (
    DISSOLVE_COLS,
    DISSOLVE_MS,
    DISSOLVE_ROWS,
    REDUCED_DISSOLVE_MS,
    cell_threshold,
    cell_visible,
    dissolve_alpha,
    dissolve_particles,
    dissolve_progress,
    dissolve_rise_px,
    dissolve_scale,
    dissolve_seed,
    particle_count,
    resolve_dissolve,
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


def fighter(name="Goblin", hp=10, position=(23, 14), **kwargs):
    return Fighter(
        name, hp, max(hp, 10), 3, 0, 10, position=position, **kwargs
    )


# -- direction math ---------------------------------------------------


def test_direction_vector_and_sectors():
    cases = {
        (1, 0): "east",
        (1, 1): "south-east",
        (0, 1): "south",
        (-1, 1): "south-west",
        (-1, 0): "west",
        (-1, -1): "north-west",
        (0, -1): "north",
        (1, -1): "north-east",
        (5, -1): "east",  # mostly east still reads east
        (1, -5): "north",
    }
    for (dx, dy), sector in cases.items():
        unit = direction_vector(HERO, (HERO[0] + dx, HERO[1] + dy))
        assert unit is not None
        assert math.hypot(*unit) == pytest.approx(1.0)
        assert sector_name(unit) == sector
    # Same tile: no direction, never a guessed one.
    assert direction_vector(HERO, HERO) is None


def test_edge_anchor_lands_on_attacker_side():
    center = (BOARD[0] / 2, BOARD[1] / 2)
    east = edge_anchor(center, (1.0, 0.0), BOARD)
    assert east == (BOARD[0] - EDGE_INSET_PX, center[1])
    north = edge_anchor(center, (0.0, -1.0), BOARD)
    assert north == (center[0], EDGE_INSET_PX)
    diag = edge_anchor(center, direction_vector(HERO, (30, 6)), BOARD)
    assert diag[1] == EDGE_INSET_PX and diag[0] > center[0]
    # Always inside the inset rectangle, wherever the hero stands.
    for hero in ((0, 0), (43, 27), (0, 27), (43, 0)):
        for attacker in ((0, 0), (43, 27), (22, 0), (0, 14)):
            unit = direction_vector(hero, attacker)
            if unit is None:
                continue
            anchor = edge_anchor(
                (hero[0] * 24 + 12, hero[1] * 24 + 12), unit, BOARD
            )
            assert EDGE_INSET_PX <= anchor[0] <= BOARD[0] - EDGE_INSET_PX
            assert EDGE_INSET_PX <= anchor[1] <= BOARD[1] - EDGE_INSET_PX


def test_chevron_tip_points_at_attacker():
    for attacker in ((30, 14), (22, 4), (12, 22), (30, 22)):
        state = resolve_indicator(
            HERO, attacker, 0, 300, board_size_px=BOARD, damage=4
        )
        assert state is not None
        outer, inner = state.chevrons
        # Outer tip is the anchor, furthest along the direction.
        assert outer[1] == state.anchor
        for wing in (outer[0], outer[2], inner[1]):
            along_tip = (
                state.anchor[0] * state.unit[0]
                + state.anchor[1] * state.unit[1]
            )
            along_wing = wing[0] * state.unit[0] + wing[1] * state.unit[1]
            assert along_tip > along_wing
        # Arc sits behind the tip (toward the board center).
        for point in state.arc:
            assert (
                point[0] * state.unit[0] + point[1] * state.unit[1]
                < state.anchor[0] * state.unit[0]
                + state.anchor[1] * state.unit[1]
            )


def test_indicator_alpha_envelope_and_intensity_floor():
    assert indicator_alpha(-1) == 0
    assert indicator_alpha(INDICATOR_MS) == 0
    assert indicator_alpha(0) > 0  # visible on the first frame
    assert indicator_alpha(300) == 255
    assert 0 < indicator_alpha(INDICATOR_MS - 50) < 255  # fading out
    # Intensity scales but never hides: this is information.
    alphas = [indicator_alpha(300, intensity=i) for i in (0, 50, 100)]
    assert 0 < alphas[0] < alphas[1] < alphas[2] == 255
    sizes = [indicator_size_px(4, intensity=i) for i in (0, 50, 100)]
    assert sizes[0] < sizes[1] < sizes[2]
    # Bigger hits point bigger, capped.
    assert indicator_size_px(1) < indicator_size_px(10)
    assert indicator_size_px(10) == indicator_size_px(99)


def test_indicator_reduced_motion_steady_and_short():
    alphas = {
        indicator_alpha(t, reduced_motion=True)
        for t in range(0, REDUCED_INDICATOR_MS, 25)
    }
    assert len(alphas) == 1 and alphas.pop() > 0  # perfectly steady
    assert indicator_alpha(REDUCED_INDICATOR_MS, reduced_motion=True) == 0
    assert REDUCED_INDICATOR_MS < INDICATOR_MS
    # No slide-in: the anchor is at the edge from the first frame.
    early = resolve_indicator(
        HERO, (30, 14), 0, 0, board_size_px=BOARD, reduced_motion=True
    )
    late = resolve_indicator(
        HERO, (30, 14), 0, 400, board_size_px=BOARD, reduced_motion=True
    )
    assert early.anchor == late.anchor
    # Full motion slides the last pixels outward.
    sliding = resolve_indicator(HERO, (30, 14), 0, 0, board_size_px=BOARD)
    settled = resolve_indicator(HERO, (30, 14), 0, 300, board_size_px=BOARD)
    assert sliding.anchor[0] < settled.anchor[0]


# -- VisualEffects tracking --------------------------------------------


def test_note_materialises_merges_caps_and_expires():
    effects = VisualEffects()
    hero = fighter("Hero", 40, HERO)
    effects.observe([(hero, True, True)], 0)
    assert effects.damage_indicators(0, board_size_px=BOARD) == ()
    assert effects.note_hero_damage(HERO, (30, 14), 3)
    assert effects.note_hero_damage(HERO, (31, 13), 7)  # same sector
    assert effects.note_hero_damage(HERO, HERO, 5) is False
    assert effects.note_hero_damage(HERO, (30, 14), 0) is False
    effects.observe([(hero, True, True)], 100)
    indicators = effects.damage_indicators(200, board_size_px=BOARD)
    assert len(indicators) == 1
    assert indicators[0].sector == "east"
    assert indicators[0].damage == 7  # bigger hit keeps its size
    # Expires on its own; nothing lingers or blocks.
    effects.observe([(hero, True, True)], 100 + INDICATOR_MS + 1)
    assert effects.damage_indicators(5000, board_size_px=BOARD) == ()

    crowded = VisualEffects()
    crowded.observe([(hero, True, True)], 0)
    for attacker in ((30, 14), (22, 4), (14, 14), (22, 24)):
        crowded.note_hero_damage(HERO, attacker, 2)
    crowded.observe([(hero, True, True)], 100)
    assert (
        len(crowded.damage_indicators(200, board_size_px=BOARD))
        == MAX_INDICATORS
    )


def test_no_indicator_without_explicit_note():
    # Trap/poison-style HP loss: shake/floater happen, but no
    # chevron blames a bystander enemy.
    effects = VisualEffects()
    hero = fighter("Hero", 40, HERO)
    bystander = fighter(position=(23, 14))
    entries = [(hero, True, True), (bystander, False, True)]
    effects.observe(entries, 0)
    hero.hp -= 5
    effects.observe(entries, 100)
    assert effects.damage_indicators(150, board_size_px=BOARD) == ()
    assert effects.floaters(150)  # the paired cue still shows
    # Reset (new floor/load) drops a noted-but-undrawn hit.
    effects.note_hero_damage(HERO, (30, 14), 4)
    effects.reset()
    effects.observe(entries, 200)
    assert effects.damage_indicators(250, board_size_px=BOARD) == ()


def test_game_attributes_melee_and_ranged_hits(screen, font):
    game = Game(seed=1234)
    draw(screen, game, font, now_ms=0)
    enemy = game.enemies[0]
    enemy.position = (game.player.position[0] + 1, game.player.position[1])
    enemy.ranged_range = 0
    enemy.attack = 30  # guaranteed damage through defense
    for other in game.enemies[1:]:
        other.hp = 0
    game.visible.add(enemy.position)
    hp_before = game.player.hp
    game._enemy_turns()
    assert game.player.hp < hp_before
    draw(screen, game, font, now_ms=100)
    indicators = game.visual_effects.damage_indicators(
        200, board_size_px=BOARD
    )
    assert [i.sector for i in indicators] == ["east"]
    # An unseen attacker is never pointed at.
    game2 = Game(seed=1234)
    draw(screen, game2, font, now_ms=0)
    hidden = game2.enemies[0]
    hidden.position = (game2.player.position[0] + 1, game2.player.position[1])
    game2.visible.discard(hidden.position)
    game2._note_hero_damage(hidden, game2.player.hp + 5)
    draw(screen, game2, font, now_ms=100)
    assert game2.visual_effects.damage_indicators(
        200, board_size_px=BOARD
    ) == ()


# -- death dissolve -----------------------------------------------------


def test_dissolve_cells_break_up_bottom_first():
    seed = dissolve_seed("slime", "Slime", (5, 5))
    assert seed == dissolve_seed("slime", "Slime", (5, 5))
    assert seed != dissolve_seed("slime", "Slime", (6, 5))
    thresholds = [
        cell_threshold(seed, col, row)
        for row in range(DISSOLVE_ROWS)
        for col in range(DISSOLVE_COLS)
    ]
    assert all(0 < t < 1 for t in thresholds)
    # Whole at progress 0, gone by progress 1, monotonic between.
    counts = [
        sum(
            cell_visible(seed, col, row, progress)
            for row in range(DISSOLVE_ROWS)
            for col in range(DISSOLVE_COLS)
        )
        for progress in (0.0, 0.25, 0.5, 0.75, 1.0)
    ]
    assert counts[0] == DISSOLVE_COLS * DISSOLVE_ROWS
    assert counts[-1] == 0
    assert counts == sorted(counts, reverse=True)
    # Bottom rows vanish earlier on average than top rows.
    top = sum(cell_threshold(seed, c, 0) for c in range(DISSOLVE_COLS))
    bottom = sum(
        cell_threshold(seed, c, DISSOLVE_ROWS - 1)
        for c in range(DISSOLVE_COLS)
    )
    assert bottom < top
    # Reduced motion: no breakup at any progress.
    assert all(
        cell_visible(seed, c, r, 0.99, reduced_motion=True)
        for r in range(DISSOLVE_ROWS)
        for c in range(DISSOLVE_COLS)
    )


def test_dissolve_progress_alpha_scale_rise():
    assert dissolve_progress(100, 99) is None
    assert dissolve_progress(100, 100) == 0.0
    assert dissolve_progress(100, 100 + DISSOLVE_MS) is None
    assert dissolve_progress(0, REDUCED_DISSOLVE_MS, reduced_motion=True) is None
    assert dissolve_alpha(0) > dissolve_alpha(0.5) > dissolve_alpha(1) == 0
    assert dissolve_scale(0) == 1.0
    assert dissolve_scale(1) < dissolve_scale(0.5) < 1.0
    assert dissolve_scale(0.5, reduced_motion=True) == 1.0
    assert dissolve_rise_px(0) == 0 < dissolve_rise_px(1)
    assert dissolve_rise_px(0.5, reduced_motion=True) == 0


def test_dissolve_particles_deterministic_and_scaled():
    seed = dissolve_seed("goblin_skirmisher", "Goblin", (9, 9))
    assert particle_count(0) == 0
    assert particle_count(50) == particle_count(100) // 2
    full = dissolve_particles(seed, 0.6, intensity=100)
    assert full and full == dissolve_particles(seed, 0.6, intensity=100)
    assert len(dissolve_particles(seed, 0.6, intensity=50)) <= len(full)
    assert dissolve_particles(seed, 0.6, intensity=0) == ()
    assert dissolve_particles(seed, 0.6, reduced_motion=True) == ()
    assert dissolve_particles(seed, 0.0) == ()
    assert dissolve_particles(seed, 1.0) == ()
    for dx, dy, size, alpha in full:
        assert -20 <= dx <= 20 and -24 <= dy <= 12
        assert 2 <= size <= 4 and 0 < alpha <= 255
    # Chunks rise as the dissolve proceeds.
    early = dissolve_particles(seed, 0.3)
    late = dissolve_particles(seed, 0.85)
    assert sum(p[1] for p in late) / len(late) < sum(
        p[1] for p in early
    ) / len(early)


def test_visual_effects_dissolves_visible_deaths_only():
    effects = VisualEffects()
    hero = fighter("Hero", 40, HERO)
    enemy = fighter(
        position=(23, 14), key="goblin_skirmisher", color=(80, 200, 80)
    )
    entries = [(hero, True, True), (enemy, False, True)]
    effects.observe(entries, 0)
    enemy.hp = 0
    effects.observe(entries, 100)
    dissolves = effects.dissolves(300)
    assert len(dissolves) == 1
    state = dissolves[0]
    assert (state.name, state.key, state.is_hero) == (
        "Goblin",
        "goblin_skirmisher",
        False,
    )
    assert state.color == (80, 200, 80)
    assert 0 < state.progress < 1 and state.particles
    # Ghosts API still reports the same death (compat).
    assert [g[1] for g in effects.ghosts(300)] == ["Goblin"]
    # Reduced motion: short plain fade, no chunks/rise/shrink.
    reduced = effects.dissolves(200, reduced_motion=True)
    assert reduced and reduced[0].particles == ()
    assert reduced[0].rise_px == 0 and reduced[0].scale == 1.0
    assert effects.dissolves(100 + REDUCED_DISSOLVE_MS, reduced_motion=True) == ()
    assert effects.dissolves(100 + DISSOLVE_MS) == ()
    # Unseen death never dissolves on screen.
    hidden = VisualEffects()
    other = fighter(position=(9, 9))
    hidden.observe([(other, False, False)], 0)
    other.hp = 0
    hidden.observe([(other, False, False)], 100)
    assert hidden.dissolves(200) == ()


def test_resolve_dissolve_none_outside_window():
    args = ((5, 5), "Slime", "slime", False, (90, 220, 190))
    assert resolve_dissolve(*args, 100, 50) is None
    assert resolve_dissolve(*args, 100, 100 + DISSOLVE_MS) is None
    assert resolve_dissolve(*args, 100, 200) is not None


# -- rendering ----------------------------------------------------------


def test_render_both_renderers_palettes_and_reduced(screen, font):
    for palette in ("default", "colorblind"):
        for renderer in ("sprites", "shapes"):
            for reduced in (False, True):
                game = Game(seed=1234, palette=palette, reduced_motion=reduced)
                draw(screen, game, font, renderer=renderer, now_ms=0)
                enemy = game.enemies[0]
                enemy.position = (
                    game.player.position[0] + 1,
                    game.player.position[1],
                )
                game.visible.add(enemy.position)
                draw(screen, game, font, renderer=renderer, now_ms=16)
                enemy.hp = 0
                game.visual_effects.note_hero_damage(
                    game.player.position,
                    (game.player.position[0] + 4, game.player.position[1] - 4),
                    6,
                )
                for now in (100, 250, 500):
                    draw(screen, game, font, renderer=renderer, now_ms=now)
                # Save state carries no trace of either effect.
                save = game.to_save_data()
                assert "damage_direction" not in str(save)
                assert "dissolve" not in str(save)


def test_indicator_draws_pixels_at_board_edge(screen, font):
    screen.fill((0, 0, 0))
    state = resolve_indicator(HERO, (30, 14), 0, 300, board_size_px=BOARD)
    sprites.draw_damage_direction(screen, [state], palette="colorblind")
    # Aim-colored (vermillion) pixels near the east edge, none in
    # the HUD strip below the board.
    aim = (240, 110, 30)
    found = any(
        screen.get_at((x, y))[:3] == aim
        for x in range(BOARD[0] - 60, BOARD[0])
        for y in range(BOARD[1] // 2 - 40, BOARD[1] // 2 + 40)
    )
    assert found
    hud_pixels = {
        screen.get_at((x, BOARD[1] + 10))[:3] for x in range(0, BOARD[0], 37)
    }
    assert hud_pixels == {(0, 0, 0)}


def test_dissolve_draws_blocks_then_vanishes(screen, font):
    position = (10, 10)
    center = (position[0] * TILE_SIZE + 12, position[1] * TILE_SIZE + 12)
    early = resolve_dissolve(
        position, "Slime", "slime", False, (90, 220, 190), 0, 60
    )
    screen.fill((0, 0, 0))
    sprites.draw_death_dissolve(
        screen, early, font, tile=TILE_SIZE, mode="sprites"
    )
    lit_early = sum(
        screen.get_at((x, y))[:3] != (0, 0, 0)
        for x in range(center[0] - 16, center[0] + 16)
        for y in range(center[1] - 16, center[1] + 16)
    )
    assert lit_early > 100
    late = resolve_dissolve(
        position, "Slime", "slime", False, (90, 220, 190), 0, 700
    )
    screen.fill((0, 0, 0))
    sprites.draw_death_dissolve(
        screen, late, font, tile=TILE_SIZE, mode="sprites"
    )
    lit_late = sum(
        screen.get_at((x, y))[:3] != (0, 0, 0)
        for x in range(center[0] - 16, center[0] + 16)
        for y in range(center[1] - 16, center[1] + 16)
    )
    assert lit_late < lit_early
