"""Headless tests for movement/combat juice (0.19.0).

Tile slides, hero-damage board shake, capped floating numbers.
All presentation-only: rules, FOV, seeds, saves, and input timing
are asserted unchanged; reduced motion collapses every offset to
the identity (numbers appear statically), and the shapes fallback
gets the same offsets/flash/numbers as sprites.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.motion import (
    MAX_FLOATERS,
    MAX_SHAKE_PX,
    SHAKE_MS,
    SLIDE_MS,
    cap_floaters,
    ease_out_cubic,
    floater_rise_alpha,
    is_slideable_step,
    shake_offset,
    slide_offset,
    slide_visual_position,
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


def goblin(position=(3, 2), hp=30):
    return Fighter(
        name="Goblin", hp=hp, max_hp=30, attack=4, defense=0, speed=10,
        position=position, color=(90, 200, 90), key="goblin_skirmisher",
    )


# -- pure math ------------------------------------------------------------


def test_ease_out_cubic_endpoints_bounds_monotonic():
    assert ease_out_cubic(0.0) == 0.0
    assert ease_out_cubic(1.0) == 1.0
    assert ease_out_cubic(-2.0) == 0.0  # clamped
    assert ease_out_cubic(5.0) == 1.0
    samples = [ease_out_cubic(i / 20) for i in range(21)]
    assert samples == sorted(samples)
    assert all(0.0 <= value <= 1.0 for value in samples)
    # Ease-out: more than half the distance in the first half.
    assert ease_out_cubic(0.5) > 0.5


def test_slide_offset_starts_at_old_tile_ends_at_zero():
    # Stepping right: first frame is a full tile left of the logical
    # tile, then it glides in and rests exactly on it.
    assert slide_offset((2.0, 2.0), (3, 2), 1000, 1000) == (-TILE_SIZE, 0)
    mid = slide_offset((2.0, 2.0), (3, 2), 1000, 1000 + SLIDE_MS // 2)
    assert -TILE_SIZE < mid[0] < 0 and mid[1] == 0
    assert slide_offset((2.0, 2.0), (3, 2), 1000, 1000 + SLIDE_MS) == (0, 0)
    assert slide_offset((2.0, 2.0), (3, 2), 1000, 99999) == (0, 0)
    # Vertical and diagonal steps offset on the right axes.
    assert slide_offset((2.0, 3.0), (2, 2), 0, 0) == (0, TILE_SIZE)
    assert slide_offset((2.0, 2.0), (3, 3), 0, 0) == (-TILE_SIZE, -TILE_SIZE)
    # Reduced motion is the identity at every instant.
    for now in (1000, 1060, 1120):
        assert slide_offset(
            (2.0, 2.0), (3, 2), 1000, now, reduced_motion=True
        ) == (0, 0)
    assert slide_visual_position((2.0, 2.0), (3, 2), 0, 0) == (2.0, 2.0)
    assert slide_visual_position((2.0, 2.0), (3, 2), 0, SLIDE_MS) == (3.0, 2.0)


def test_only_single_tile_steps_slide():
    assert is_slideable_step((2, 2), (3, 2))
    assert is_slideable_step((2, 2), (3, 3))
    assert not is_slideable_step((2, 2), (2, 2))  # no move
    assert not is_slideable_step((2, 2), (5, 2))  # blink/teleport
    assert not is_slideable_step((2, 2), (2, 6))


def test_shake_is_capped_decaying_deterministic_and_stillable():
    assert shake_offset(None, 100) == (0, 0)
    assert shake_offset(1000, 999) == (0, 0)  # before the hit
    assert shake_offset(1000, 1000 + SHAKE_MS) == (0, 0)
    assert shake_offset(1000, 99999) == (0, 0)
    offsets = [shake_offset(1000, 1000 + ms) for ms in range(SHAKE_MS)]
    assert any(offset != (0, 0) for offset in offsets)  # it does shake
    assert all(
        abs(dx) <= MAX_SHAKE_PX and abs(dy) <= MAX_SHAKE_PX
        for dx, dy in offsets
    )
    # Amplitude decays: late offsets never exceed early ones.
    early = max(max(abs(dx), abs(dy)) for dx, dy in offsets[:40])
    late = max(max(abs(dx), abs(dy)) for dx, dy in offsets[-40:])
    assert late <= early
    assert shake_offset(1000, 1030) == shake_offset(1000, 1030)
    for ms in range(0, SHAKE_MS, 10):
        assert shake_offset(1000, 1000 + ms, reduced_motion=True) == (0, 0)


def test_floater_rise_alpha_and_cap():
    rise, alpha = floater_rise_alpha(0, 0, 750)
    assert rise == 0 and alpha == 255
    rise, alpha = floater_rise_alpha(0, 375, 750)
    assert 0 < rise <= 14 and 0 < alpha < 255
    assert floater_rise_alpha(0, 750, 750) == (14, 0)  # expired
    # Reduced motion: static number, fade only.
    rise, alpha = floater_rise_alpha(0, 375, 750, reduced_motion=True)
    assert rise == 0 and 0 < alpha < 255
    items = list(range(20))
    assert cap_floaters(items) == items[-MAX_FLOATERS:]
    assert cap_floaters(items, limit=0) == []
    assert cap_floaters([1, 2]) == [1, 2]


# -- observer integration ---------------------------------------------------


def test_hero_and_enemy_slide_then_rest():
    effects = VisualEffects()
    fighter, enemy = hero(), goblin()
    entries = [(fighter, True, True), (enemy, False, True)]
    effects.observe(entries, 0)
    assert effects.slide_offset(fighter, 0) == (0, 0)  # baseline, no slide
    fighter.position = (3, 2)
    enemy.position = (3, 3)
    effects.observe(entries, 100)
    # First frame still drawn on the tile each just left.
    assert effects.slide_offset(fighter, 100) == (-TILE_SIZE, 0)
    assert effects.slide_offset(enemy, 100) == (0, -TILE_SIZE)
    mid = effects.slide_offset(fighter, 100 + SLIDE_MS // 2)
    assert -TILE_SIZE < mid[0] < 0
    # fighter_offset carries the slide; reduced motion zeroes it.
    offset, _flash = effects.fighter_offset(fighter, 160)
    assert offset[0] < 0
    still, _ = effects.fighter_offset(fighter, 160, reduced_motion=True)
    assert still == (0, 0)
    # At rest after the duration, and pruned on the next frame.
    assert effects.slide_offset(fighter, 100 + SLIDE_MS) == (0, 0)
    effects.observe(entries, 5000)
    assert effects.slide_offset(fighter, 5000) == (0, 0)


def test_slide_retargets_mid_flight_without_snapping():
    effects = VisualEffects()
    fighter = hero()
    effects.observe([(fighter, True, True)], 0)
    fighter.position = (3, 2)
    effects.observe([(fighter, True, True)], 100)
    # 60ms in, the hero steps again (input never waits for animation).
    before = effects.slide_offset(fighter, 160)
    fighter.position = (4, 2)
    effects.observe([(fighter, True, True)], 160)
    after = effects.slide_offset(fighter, 160)
    # Visual position is continuous across the retarget: the offset
    # grows by exactly the new tile, no snap back to (3, 2) or (2, 2).
    assert after[0] == before[0] - TILE_SIZE
    assert effects.slide_offset(fighter, 160 + SLIDE_MS) == (0, 0)


def test_teleport_unseen_and_reset_never_slide():
    effects = VisualEffects()
    fighter, enemy = hero(), goblin(position=(8, 8))
    effects.observe([(fighter, True, True), (enemy, False, False)], 0)
    fighter.position = (9, 9)  # blink-style teleport
    enemy.position = (8, 7)  # unseen step
    effects.observe([(fighter, True, True), (enemy, False, False)], 100)
    assert effects.slide_offset(fighter, 100) == (0, 0)
    assert effects.slide_offset(enemy, 100) == (0, 0)
    # Becoming visible after moving unseen: baseline only, no slide
    # revealing where it came from.
    enemy.position = (8, 6)
    effects.observe([(fighter, True, True), (enemy, False, True)], 200)
    assert effects.slide_offset(enemy, 200) == (0, 0)
    # Reset (new floor / load) forgets slides and shake outright.
    fighter.position = (9, 8)
    effects.observe([(fighter, True, True)], 300)
    assert effects.slide_offset(fighter, 300) != (0, 0)
    effects.reset()
    assert effects.slide_offset(fighter, 300) == (0, 0)
    assert effects.screen_shake(300) == (0, 0)


def test_shake_only_on_hero_damage():
    effects = VisualEffects()
    fighter, enemy = hero(), goblin()
    entries = [(fighter, True, True), (enemy, False, True)]
    effects.observe(entries, 0)
    enemy.hp -= 5
    effects.observe(entries, 100)
    assert effects.screen_shake(130) == (0, 0)  # enemy hit: no shake
    fighter.hp -= 4
    effects.observe(entries, 200)
    assert effects.screen_shake(200) != (0, 0)
    assert effects.screen_shake(200, reduced_motion=True) == (0, 0)
    assert effects.screen_shake(200 + SHAKE_MS) == (0, 0)
    # Healing the hero never shakes.
    fighter.hp += 2
    effects.observe(entries, 1000)
    assert effects.screen_shake(1000) == (0, 0)


def test_floaters_capped_signed_and_expire():
    effects = VisualEffects()
    crowd = [goblin(position=(x, 2)) for x in range(2, 2 + MAX_FLOATERS + 4)]
    entries = [(fighter, False, True) for fighter in crowd]
    effects.observe(entries, 0)
    for index, fighter in enumerate(crowd):
        fighter.hp -= index + 1
    effects.observe(entries, 100)
    floaters = effects.floaters(100)
    assert len(floaters) == MAX_FLOATERS
    # Oldest dropped: the surviving texts are the newest hits.
    assert floaters[-1][1] == f"-{len(crowd)}"
    assert all(text.startswith("-") and not heal
               for _pos, text, heal, _r, _a in floaters)
    # Heal is a plus sign, not color alone; reduced motion is static.
    crowd[0].hp += 6
    effects.observe(entries, 200)
    heal = [f for f in effects.floaters(200) if f[2]]
    assert heal and heal[0][1] == "+6"
    assert effects.floaters(200, reduced_motion=True)[-1][3] == 0
    effects.observe(entries, 5000)
    assert effects.floaters(5000) == []


# -- rendering parity -------------------------------------------------------


def _pixels(surface, rect):
    x0, y0, width, height = rect
    return tuple(
        tuple(surface.get_at((x0 + dx, y0 + dy))[:3])
        for dx in range(width)
        for dy in range(height)
    )


def test_shapes_get_flash_offset_and_floater(screen, font):
    fighter = goblin(position=(2, 2))
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            screen.fill((12, 12, 20))
            sprites.draw_fighter(
                screen, fighter, font, tile=TILE_SIZE, mode=mode,
                palette=palette,
            )
            plain = _pixels(screen, (2 * TILE_SIZE, 2 * TILE_SIZE, TILE_SIZE, TILE_SIZE))
            screen.fill((12, 12, 20))
            sprites.draw_fighter(
                screen, fighter, font, tile=TILE_SIZE, mode=mode,
                palette=palette, flash=1.0,
            )
            flashed = _pixels(
                screen,
                (2 * TILE_SIZE, 2 * TILE_SIZE, TILE_SIZE, TILE_SIZE),
            )
            assert flashed != plain, (mode, palette)
            # Offset moves the fighter in shapes mode too.
            screen.fill((12, 12, 20))
            sprites.draw_fighter(
                screen, fighter, font, tile=TILE_SIZE, mode=mode,
                palette=palette, offset=(-12, 0),
            )
            shifted = _pixels(
                screen,
                (2 * TILE_SIZE, 2 * TILE_SIZE, TILE_SIZE, TILE_SIZE),
            )
            assert shifted != plain, (mode, palette)
            # Floating number draws in both modes (sign, not color).
            screen.fill((12, 12, 20))
            sprites.draw_floater(
                screen, (2, 2), "-4", font, tile=TILE_SIZE, mode=mode,
                palette=palette,
            )
            assert any(
                pixel != (12, 12, 20)
                for pixel in _pixels(
                    screen, (2 * TILE_SIZE, 0, TILE_SIZE, 2 * TILE_SIZE)
                )
            ), (mode, palette)


def test_shake_moves_board_not_hud(screen, font):
    games = []
    for reduced in (False, True):
        game = Game(seed=1234, reduced_motion=reduced)
        draw(screen, game, font, now_ms=0)
        game.player.hp -= 4
        games.append(game)
    hud_top = GRID_HEIGHT * TILE_SIZE
    hud = (0, hud_top, GRID_WIDTH * TILE_SIZE, HUD_HEIGHT)
    board = (0, 0, GRID_WIDTH * TILE_SIZE, hud_top)
    rendered = []
    for game in games:
        draw(screen, game, font, now_ms=1000)
        rendered.append((_pixels(screen, board), _pixels(screen, hud)))
    assert rendered[0][1] == rendered[1][1]  # HUD identical, shaken or not
    assert rendered[0][0] != rendered[1][0]  # board did move


def test_large_text_floater_renders(screen, font):
    game = Game(seed=1234, large_text=True)
    draw(screen, game, font, now_ms=0)
    enemy = game.enemies[0]
    enemy.position = (game.player.position[0] + 1, game.player.position[1])
    game.visible.add(enemy.position)
    draw(screen, game, font, now_ms=16)
    enemy.hp -= 3
    draw(screen, game, font, now_ms=32)
    assert game.visual_effects.floaters(32)
    draw(screen, game, font, renderer="shapes", now_ms=48)


# -- rules / save invariance --------------------------------------------------


def _legal_step(game):
    x, y = game.player.position
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if game.grid[y + dy][x + dx] == 0 and game.enemy_at((x + dx, y + dy)) is None:
            return dx, dy
    raise AssertionError("no legal step from hero start")


def test_animation_ticks_never_change_rules_or_saves(screen, font):
    animated = Game(seed=1234)
    plain = Game(seed=1234)
    step = _legal_step(animated)
    # Animated game: frames before, during, and after the move,
    # including a mid-slide second input (back the way it came).
    draw(screen, animated, font, now_ms=0)
    animated.player_move(*step)
    draw(screen, animated, font, now_ms=16)
    assert animated.visual_effects.slide_offset(animated.player, 16) != (0, 0)
    animated.player_move(-step[0], -step[1])  # input not delayed
    for now in (32, 90, 200, 900):
        draw(screen, animated, font, now_ms=now)
    # Plain game: identical inputs, never rendered.
    plain.player_move(*step)
    plain.player_move(-step[0], -step[1])
    assert animated.turn_count == plain.turn_count == 2
    assert animated.player.position == plain.player.position
    assert animated.player.hp == plain.player.hp
    assert animated.to_save_data() == plain.to_save_data()


def test_save_load_has_no_motion_state(screen, font):
    game = Game(seed=1234)
    draw(screen, game, font, now_ms=0)
    game.player_move(*_legal_step(game))
    draw(screen, game, font, now_ms=16)
    assert game.visual_effects.slide_offset(game.player, 16) != (0, 0)
    data = game.to_save_data()
    assert not any(
        key in data
        for key in ("slide", "shake", "floaters", "visual_effects", "motion")
    )
    loaded = Game.from_save_data(data)
    assert loaded.visual_effects.slide_offset(loaded.player, 16) == (0, 0)
    assert loaded.visual_effects.screen_shake(16) == (0, 0)
    assert loaded.to_save_data() == data
