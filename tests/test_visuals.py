"""Headless tests for the pseudo-3D visual pass (#37, #38, #39).

Phase 1: extruded walls + drop shadows. Phase 2: torch lighting +
vignette with a persisted toggle. Phase 3: sprite animation with a
persisted reduced-motion option. All rendering-only: rules, FOV,
saves, and determinism are asserted unchanged.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.palette import (
    load_lighting_preference,
    load_reduced_motion_preference,
    save_lighting_preference,
    save_palette_preference,
    save_reduced_motion_preference,
)
from aetherfall.core.visuals import (
    VisualEffects,
    bob_offset,
    floor_bevel,
    lit_color,
    shade,
    torch_brightness,
    wall_faces,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, apply_keybinding_overrides
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    parse_cli_args,
)

BACKGROUND = (12, 12, 20)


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


def goblin(position=(3, 2), hp=10):
    return Fighter(
        name="Goblin", hp=hp, max_hp=10, attack=4, defense=0, speed=10,
        position=position, color=(90, 200, 90), key="goblin_skirmisher",
    )


def tile_pixels(screen, x, y):
    return tuple(
        tuple(screen.get_at((x * TILE_SIZE + dx, y * TILE_SIZE + dy))[:3])
        for dx in range(TILE_SIZE)
        for dy in range(TILE_SIZE)
    )


# -- phase 1: depth shading math ----------------------------------------


def test_wall_faces_top_lit_front_base_side_shaded():
    base = (70, 66, 92)
    top, front, side = wall_faces(base)
    assert front == base
    assert all(t > b for t, b in zip(top, base, strict=True))
    assert all(s < b for s, b in zip(side, base, strict=True))


def test_floor_bevel_and_shade_clamp():
    lit, shadow = floor_bevel((38, 38, 52))
    assert all(edge > base for edge, base in zip(lit, (38, 38, 52), strict=True))
    assert all(
        edge < base for edge, base in zip(shadow, (38, 38, 52), strict=True)
    )
    assert shade((250, 10, 0), 2.0) == (255, 20, 0)
    assert shade((250, 10, 0), 0.0) == (0, 0, 0)


def test_extruded_wall_front_face_differs_from_buried_wall(screen):
    for palette in ("default", "colorblind"):
        screen.fill(BACKGROUND)
        sprites.draw_tile(
            screen, 1, 1, WALL, visible=True, explored=True,
            tile=TILE_SIZE, mode="sprites", palette=palette, front_face=True,
        )
        front = tile_pixels(screen, 1, 1)
        screen.fill(BACKGROUND)
        sprites.draw_tile(
            screen, 1, 1, WALL, visible=True, explored=True,
            tile=TILE_SIZE, mode="sprites", palette=palette, front_face=False,
        )
        buried = tile_pixels(screen, 1, 1)
        assert front != buried, palette
        # Top face is the lightest band on a front-face wall.
        top_row = screen.get_at((TILE_SIZE + 4, TILE_SIZE + 2))[:3]
        assert sum(top_row) > sum(front[4 * TILE_SIZE + 18])


def test_shapes_tiles_stay_flat(screen):
    screen.fill(BACKGROUND)
    sprites.draw_tile(
        screen, 1, 1, WALL, visible=True, explored=True,
        tile=TILE_SIZE, mode="shapes", front_face=True, brightness=1.25,
    )
    pixels = set(tile_pixels(screen, 1, 1))
    # Flat: one wall color (plus the 1px grid gap showing background).
    assert len(pixels - {BACKGROUND}) == 1


def test_drop_shadow_under_fighter_item_and_shrine(screen, font):
    from aetherfall.core.items import item_from_template
    from aetherfall.core.shrines import Shrine
    from aetherfall.main import load_item_templates

    def shadow_present(draw_fn):
        screen.fill((38, 38, 52))
        draw_fn("sprites")
        lit = tile_pixels(screen, 2, 2)
        screen.fill((38, 38, 52))
        draw_fn("shapes")
        flat = tile_pixels(screen, 2, 2)
        return lit, flat

    fighter = hero()
    lit, flat = shadow_present(
        lambda mode: sprites.draw_fighter(
            screen, fighter, font, tile=TILE_SIZE, mode=mode, is_hero=True
        )
    )
    assert lit != flat
    # Shadow pixels are darker than the floor they fall on.
    assert any(sum(pixel) < sum((38, 38, 52)) for pixel in lit)

    item = item_from_template(
        "health_potion", load_item_templates()["health_potion"], (2, 2)
    )
    lit, _ = shadow_present(
        lambda mode: sprites.draw_item(
            screen, item, font, tile=TILE_SIZE, mode=mode
        )
    )
    assert any(sum(pixel) < sum((38, 38, 52)) for pixel in lit)

    shrine = Shrine(
        key="healing_shrine", name="Healing Shrine", glyph="&",
        color=(95, 235, 170), position=(2, 2),
    )
    lit, _ = shadow_present(
        lambda mode: sprites.draw_shrine(
            screen, shrine, font, tile=TILE_SIZE, mode=mode
        )
    )
    assert any(sum(pixel) < sum((38, 38, 52)) for pixel in lit)


def test_explored_memory_wall_dimmed_and_never_brightened(screen):
    screen.fill(BACKGROUND)
    sprites.draw_tile(
        screen, 1, 1, WALL, visible=False, explored=True,
        tile=TILE_SIZE, mode="sprites", front_face=True, brightness=1.25,
    )
    memory = tile_pixels(screen, 1, 1)
    screen.fill(BACKGROUND)
    sprites.draw_tile(
        screen, 1, 1, WALL, visible=True, explored=True,
        tile=TILE_SIZE, mode="sprites", front_face=True, brightness=1.25,
    )
    visible = tile_pixels(screen, 1, 1)
    assert max(sum(p) for p in memory) < max(sum(p) for p in visible)
    # lit_color refuses to brighten a memory tile at all.
    assert lit_color((90, 90, 90), 1.25, visible=False) == (90, 90, 90)
    assert lit_color((90, 90, 90), 0.5, visible=False) == (45, 45, 45)


# -- phase 2: torch lighting ---------------------------------------------


def test_torch_brightness_falloff_is_pure_and_bounded():
    assert torch_brightness(0) == pytest.approx(1.25)
    assert torch_brightness(8) == pytest.approx(0.68)
    assert torch_brightness(100) == pytest.approx(0.68)  # never darker
    samples = [torch_brightness(d / 2) for d in range(17)]
    assert samples == sorted(samples, reverse=True)  # monotonic falloff
    assert torch_brightness(4) == torch_brightness(4)  # deterministic


def test_lighting_toggle_persists_and_preserves_other_settings(tmp_path):
    path = tmp_path / "settings.json"
    assert load_lighting_preference(path) is True  # default on
    assert load_reduced_motion_preference(path) is False
    save_palette_preference("colorblind", path)
    assert save_lighting_preference(False, path)
    assert save_reduced_motion_preference(True, path)
    assert load_lighting_preference(path) is False
    assert load_reduced_motion_preference(path) is True
    from aetherfall.core.palette import load_palette_preference

    assert load_palette_preference(path) == "colorblind"
    # Corrupt settings: lighting on, full motion, never a crash.
    path.write_text("not json", encoding="utf-8")
    assert load_lighting_preference(path) is True
    assert load_reduced_motion_preference(path) is False


def test_lighting_and_motion_toggles_are_free_actions(tmp_path):
    game = Game(seed=42, palette_path=tmp_path / "settings.json")
    turn = game.turn_count
    handle_key(pygame.K_F2, game)
    assert game.lighting is False
    handle_key(pygame.K_F3, game)
    assert game.reduced_motion is True
    assert game.turn_count == turn
    assert load_lighting_preference(tmp_path / "settings.json") is False
    assert load_reduced_motion_preference(tmp_path / "settings.json") is True
    # Menu fixed keys work too, and the menu names both states.
    menu = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_F2, menu)
    handle_key(pygame.K_F3, menu)
    assert menu.lighting is False and menu.reduced_motion is True
    lines = "\n".join(menu.difficulty_menu_lines())
    assert "Torch lighting: off (F2 toggles" in lines
    assert "Motion: reduced (F3 toggles" in lines
    assert "F2 lighting" in "\n".join(game.help_lines())


def test_lighting_actions_are_remappable():
    assert DEFAULT_KEYBINDINGS["lighting"] == (pygame.K_F2,)
    assert DEFAULT_KEYBINDINGS["reduced_motion"] == (pygame.K_F3,)
    bindings, errors = apply_keybinding_overrides(
        {"lighting": "j", "reduced_motion": "n"}
    )
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_j, game)
    assert game.lighting is False
    handle_key(pygame.K_n, game)
    assert game.reduced_motion is True
    # A pre-0.15.0 remap onto F2/F3 now reports the duplicate.
    bindings, errors = apply_keybinding_overrides({"shoot": "f2"})
    assert bindings["shoot"] == DEFAULT_KEYBINDINGS["shoot"]
    assert len(errors) == 1 and "lighting" in errors[0]


def test_cli_lighting_and_reduced_motion_flags():
    assert parse_cli_args([]).lighting is None
    assert parse_cli_args(["--lighting"]).lighting is True
    assert parse_cli_args(["--no-lighting"]).lighting is False
    assert parse_cli_args([]).reduced_motion is None
    assert parse_cli_args(["--reduced-motion"]).reduced_motion is True
    assert parse_cli_args(["--no-reduced-motion"]).reduced_motion is False


def test_draw_lighting_changes_pixels_but_not_game_state(screen, font):
    game = Game(seed=1234)
    before = (game.turn_count, game.player.hp, game.player.position,
              frozenset(game.visible), frozenset(game.explored))
    draw(screen, game, font, now_ms=0)
    lit = tile_pixels(screen, game.player.position[0], game.player.position[1])
    game.lighting = False
    draw(screen, game, font, now_ms=0)
    unlit = tile_pixels(screen, game.player.position[0], game.player.position[1])
    assert lit != unlit
    after = (game.turn_count, game.player.hp, game.player.position,
             frozenset(game.visible), frozenset(game.explored))
    assert before == after
    # Shapes renderer ignores lighting entirely (flat + static).
    game.lighting = True
    draw(screen, game, font, renderer="shapes", now_ms=0)
    shapes_lit = tile_pixels(
        screen, game.player.position[0], game.player.position[1]
    )
    game.lighting = False
    draw(screen, game, font, renderer="shapes", now_ms=0)
    shapes_unlit = tile_pixels(
        screen, game.player.position[0], game.player.position[1]
    )
    assert shapes_lit == shapes_unlit


def test_markers_draw_above_lighting(screen, font):
    game = Game(seed=1234)
    enemy = game.enemies[0]
    enemy.position = (game.player.position[0] + 1, game.player.position[1])
    game.visible.add(enemy.position)
    enemy.aiming = True
    game.selected_target = enemy
    game.targeting_mode = True
    draw(screen, game, font, now_ms=0)
    pixels = {
        tuple(screen.get_at((x, y))[:3])
        for x in range(GRID_WIDTH * TILE_SIZE)
        for y in range(GRID_HEIGHT * TILE_SIZE)
    }
    # Aim red and target yellow survive at full strength.
    assert (240, 90, 90) in pixels
    assert (255, 240, 140) in pixels


# -- phase 3: animation ----------------------------------------------------


def test_bob_offset_cycles_and_reduced_motion_stills_it():
    offsets = {bob_offset(ms, phase=3) for ms in range(0, 1200, 100)}
    assert len(offsets) > 1
    assert all(dx == 0 and dy in (-1, 0, 1) for dx, dy in offsets)
    assert bob_offset(300, phase=3, reduced_motion=True) == (0, 0)
    assert bob_offset(300, phase=3) == bob_offset(300, phase=3)


def test_visual_effects_hit_flash_lunge_recoil_and_floater():
    effects = VisualEffects()
    attacker, victim = hero(), goblin()
    entries = [(attacker, True, True), (victim, False, True)]
    effects.observe(entries, 0)
    assert effects.floaters(0) == []
    victim.hp -= 4
    effects.observe(entries, 100)
    offset, flash = effects.fighter_offset(victim, 160)
    assert flash > 0
    assert offset[0] > 0  # recoils away from the hero on its left
    attacker_offset, attacker_flash = effects.fighter_offset(attacker, 160)
    assert attacker_flash == 0
    assert attacker_offset[0] > 0  # lunges toward the victim
    floaters = effects.floaters(160)
    assert [(text, heal) for _pos, text, heal, _r, _a in floaters] == [
        ("-4", False)
    ]
    # Reduced motion: no offsets, floater stays put, and the
    # effects intensity is overridden to 0, so no flash either
    # (the floating number above still marks the hit).
    still_offset, still_flash = effects.fighter_offset(
        victim, 160, reduced_motion=True
    )
    assert still_offset == (0, 0) and still_flash == 0
    assert effects.floaters(160, reduced_motion=True)[0][3] == 0
    # Effects expire; nothing blocks or lingers.
    effects.observe(entries, 5000)
    assert effects.floaters(5000) == []
    assert effects.fighter_offset(victim, 5000)[1] == 0


def test_visual_effects_heal_death_and_unseen_changes():
    effects = VisualEffects()
    fighter, enemy = hero(hp=20), goblin()
    effects.observe([(fighter, True, True), (enemy, False, True)], 0)
    fighter.hp += 6
    effects.observe([(fighter, True, True), (enemy, False, True)], 50)
    assert effects.floaters(50)[0][1:3] == ("+6", True)
    enemy.hp = 0
    effects.observe([(fighter, True, True), (enemy, False, True)], 100)
    ghosts = effects.ghosts(150)
    assert len(ghosts) == 1 and ghosts[0][1] == "Goblin"
    assert effects.ghosts(150, reduced_motion=True)[0][3] == 0
    # A death out of sight never ghosts (no unseen information).
    hidden = VisualEffects()
    other = goblin(position=(9, 9))
    hidden.observe([(other, False, False)], 0)
    other.hp = 0
    hidden.observe([(other, False, False)], 100)
    assert hidden.ghosts(150) == []
    # Reset forgets baselines (new floor never ghosts the old one).
    effects.reset()
    assert effects.ghosts(150) == [] and effects.floaters(150) == []


def test_animation_never_changes_rules_or_saves(screen, font):
    game = Game(seed=1234)
    draw(screen, game, font, now_ms=0)
    enemy = game.enemies[0]
    enemy.position = (game.player.position[0] + 1, game.player.position[1])
    game.visible.add(enemy.position)
    draw(screen, game, font, now_ms=16)
    save_before = game.to_save_data()
    enemy.hp -= 3
    for now in (32, 120, 300, 900):
        draw(screen, game, font, now_ms=now)
    assert game.turn_count == 0
    save_after = game.to_save_data()
    # Only the HP change itself differs; animation adds no save state.
    assert save_after["enemies"][0]["hp"] == save_before["enemies"][0]["hp"] - 3
    save_after["enemies"][0]["hp"] = save_before["enemies"][0]["hp"]
    assert save_after == save_before
    assert "lighting" not in save_after and "reduced_motion" not in save_after


def test_preferences_survive_restart_and_load(tmp_path, monkeypatch):
    save_path = tmp_path / "savegame.json"
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(save_path))
    game = Game(seed=42, lighting=False, reduced_motion=True)
    game.save_to_file()
    loaded = handle_key(pygame.K_F9, game)
    assert loaded.lighting is False and loaded.reduced_motion is True
    fresh = handle_key(pygame.K_r, game)
    assert fresh.lighting is False and fresh.reduced_motion is True
    # A 0.14.0 save (no visual fields, there are none) still loads.
    assert Game.from_save_data(game.to_save_data()).lighting is True


def test_draw_all_modes_and_palettes_with_animation(screen, font):
    for palette in ("default", "colorblind"):
        for renderer in ("sprites", "shapes"):
            for large_text in (False, True):
                game = Game(
                    seed=1234, palette=palette, large_text=large_text,
                    choosing_difficulty=True,
                )
                draw(screen, game, font, renderer=renderer, now_ms=600)
                game.choosing_difficulty = False
                game.enemies[0].hp -= 2
                draw(screen, game, font, renderer=renderer, now_ms=700)
                game.enemies[0].hp = 0
                draw(screen, game, font, renderer=renderer, now_ms=800)
    # Floor tile sanity: the hero stands on a beveled floor.
    assert game.grid[game.player.position[1]][game.player.position[0]] == FLOOR
