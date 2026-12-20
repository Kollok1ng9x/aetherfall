"""Headless tests for sprite tiles and the shapes fallback."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.status import apply_status
from aetherfall.main import (
    Game,
    draw,
    load_enemy_templates,
    load_item_templates,
    status_template,
)

TILE = 24
BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((200, 200))
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def signature(surface, size=48):
    return tuple(
        tuple(surface.get_at((x, y))[:3]) for x in range(size) for y in range(size)
    )


def fighter_for(key, position=(1, 1)):
    template = load_enemy_templates()[key]
    return Fighter(
        name=template["name"],
        hp=template["hp"],
        max_hp=template["hp"],
        attack=template["attack"],
        defense=template["defense"],
        speed=template["speed"],
        position=position,
        color=tuple(template["color"]),
        key=key,
        is_boss=bool(template.get("boss")),
    )


def render_fighter(screen, font, fighter, mode="sprites", is_hero=False):
    screen.fill(BACKGROUND)
    sprites.draw_fighter(
        screen, fighter, font, tile=TILE, mode=mode, is_hero=is_hero
    )
    return signature(screen)


def test_resolve_renderer_modes_and_env(monkeypatch):
    monkeypatch.delenv("AETHERFALL_RENDERER", raising=False)
    assert sprites.resolve_renderer() == "sprites"
    assert sprites.resolve_renderer("shapes") == "shapes"
    monkeypatch.setenv("AETHERFALL_RENDERER", "shapes")
    assert sprites.resolve_renderer() == "shapes"
    assert sprites.resolve_renderer("sprites") == "sprites"  # explicit wins
    monkeypatch.setenv("AETHERFALL_RENDERER", "nonsense")
    assert sprites.resolve_renderer() == "sprites"  # never crashes


def test_every_enemy_and_hero_has_a_distinct_sprite(screen, font):
    signatures = {}
    hero = Fighter(
        name="Hero", hp=40, max_hp=40, attack=8, defense=2, speed=10,
        position=(1, 1), color=(240, 220, 120),
    )
    signatures["hero"] = render_fighter(screen, font, hero, is_hero=True)
    for key in load_enemy_templates():
        signatures[key] = render_fighter(screen, font, fighter_for(key))
    # Every silhouette differs from every other, and none is blank.
    assert len(set(signatures.values())) == len(signatures)
    for name, sig in signatures.items():
        assert any(pixel != BACKGROUND for pixel in sig), name


def test_richer_sprites_have_shading_and_glints(screen, font):
    # Detail pass: every fighter sprite uses several shades (rim
    # light, folds, features), not one flat fill, in both palettes;
    # signatures stay mutually distinct under the colorblind remap.
    for palette in ("default", "colorblind"):
        signatures = {}
        hero = Fighter(
            name="Hero", hp=40, max_hp=40, attack=8, defense=2, speed=10,
            position=(1, 1), color=(240, 220, 120),
        )
        screen.fill(BACKGROUND)
        sprites.draw_fighter(
            screen, hero, font, tile=TILE, mode="sprites",
            is_hero=True, palette=palette,
        )
        signatures["hero"] = signature(screen)
        for key in load_enemy_templates():
            screen.fill(BACKGROUND)
            sprites.draw_fighter(
                screen, fighter_for(key), font, tile=TILE,
                mode="sprites", palette=palette,
            )
            signatures[key] = signature(screen)
        assert len(set(signatures.values())) == len(signatures), palette
        for name, sig in signatures.items():
            colors = {pixel for pixel in sig if pixel != BACKGROUND}
            assert len(colors) >= 6, (palette, name, len(colors))
    # Items glint in sprites mode; shapes mode has no glint/shading.
    for key in ("health_potion", "sword", "brass_key", "plate_armor"):
        if key not in load_item_templates():
            continue
        item = item_from_template(key, load_item_templates()[key], (1, 1))
        screen.fill(BACKGROUND)
        sprites.draw_item(screen, item, font, tile=TILE, mode="sprites")
        assert sprites.COLOR_GLINT in signature(screen), key
        screen.fill(BACKGROUND)
        sprites.draw_item(screen, item, font, tile=TILE, mode="shapes")
        assert sprites.COLOR_GLINT not in signature(screen), key


def test_sprite_detail_is_deterministic(screen, font):
    for key in load_enemy_templates():
        first = render_fighter(screen, font, fighter_for(key))
        second = render_fighter(screen, font, fighter_for(key))
        assert first == second, key


def test_hero_armor_changes_sprite(screen, font):
    hero = Fighter(
        name="Hero", hp=40, max_hp=40, attack=8, defense=2, speed=10,
        position=(1, 1), color=(240, 220, 120),
    )
    bare = render_fighter(screen, font, hero, is_hero=True)
    hero.armor_bonus = 3
    hero.armor_name = "Plate Armor"
    armored = render_fighter(screen, font, hero, is_hero=True)
    assert bare != armored


def test_every_item_kind_has_a_distinct_sprite(screen, font):
    signatures = {}
    for key, template in load_item_templates().items():
        item = item_from_template(key, template, (1, 1))
        screen.fill(BACKGROUND)
        sprites.draw_item(screen, item, font, tile=TILE, mode="sprites")
        signatures[key] = signature(screen)
    assert len(set(signatures.values())) == len(signatures)


def test_shapes_fallback_differs_and_still_draws(screen, font):
    goblin = fighter_for("goblin_skirmisher")
    sprite_sig = render_fighter(screen, font, goblin, mode="sprites")
    shapes_sig = render_fighter(screen, font, goblin, mode="shapes")
    assert sprite_sig != shapes_sig
    assert any(pixel != BACKGROUND for pixel in shapes_sig)
    item = item_from_template(
        "stun_bomb", load_item_templates()["stun_bomb"], (1, 1)
    )
    screen.fill(BACKGROUND)
    sprites.draw_item(screen, item, font, tile=TILE, mode="shapes")
    assert any(pixel != BACKGROUND for pixel in signature(screen))


def test_sprite_failure_falls_back_to_shapes(screen, font, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("sprite exploded")

    monkeypatch.setitem(sprites._FIGHTER_SPRITES, "slime", boom)
    slime = fighter_for("slime")
    sig = render_fighter(screen, font, slime, mode="sprites")
    assert any(pixel != BACKGROUND for pixel in sig)  # circle fallback drawn
    monkeypatch.setattr(sprites, "_draw_item_sprite", boom)
    item = item_from_template(
        "chainmail", load_item_templates()["chainmail"], (1, 1)
    )
    screen.fill(BACKGROUND)
    sprites.draw_item(screen, item, font, tile=TILE, mode="sprites")
    assert any(pixel != BACKGROUND for pixel in signature(screen))


def test_unknown_enemy_key_gets_diamond_glyph(screen, font):
    mystery = fighter_for("goblin_skirmisher")
    mystery.key = "brand_new_enemy"
    sig = render_fighter(screen, font, mystery, mode="sprites")
    assert any(pixel != BACKGROUND for pixel in sig)
    assert sig != render_fighter(
        screen, font, fighter_for("goblin_skirmisher"), mode="sprites"
    )


def test_status_markers_visible_in_both_modes(screen, font):
    for mode in ("sprites", "shapes"):
        for status_key, color in (
            ("poison", sprites.COLOR_POISON),
            ("regeneration", sprites.COLOR_REGENERATION),
            ("stun", sprites.COLOR_STUN),
        ):
            goblin = fighter_for("goblin_skirmisher")
            plain = render_fighter(screen, font, goblin, mode=mode)
            apply_status(goblin, status_template(status_key))
            marked = render_fighter(screen, font, goblin, mode=mode)
            assert plain != marked, (mode, status_key)
            assert color in marked, (mode, status_key)


def test_tiles_and_stairs_dim_from_memory(screen, font):
    screen.fill(BACKGROUND)
    sprites.draw_tile(
        screen, 0, 0, WALL, visible=True, explored=True, tile=TILE,
        mode="sprites",
    )
    visible_wall = signature(screen, TILE)
    screen.fill(BACKGROUND)
    sprites.draw_tile(
        screen, 0, 0, WALL, visible=False, explored=True, tile=TILE,
        mode="sprites",
    )
    explored_wall = signature(screen, TILE)
    screen.fill(BACKGROUND)
    sprites.draw_tile(
        screen, 0, 0, WALL, visible=False, explored=False, tile=TILE,
        mode="sprites",
    )
    unseen_wall = signature(screen, TILE)
    assert visible_wall != explored_wall != unseen_wall
    screen.fill(BACKGROUND)
    sprites.draw_tile(
        screen, 0, 0, FLOOR, visible=True, explored=True, tile=TILE,
        mode="sprites",
    )
    assert signature(screen, TILE) != visible_wall
    screen.fill(BACKGROUND)
    sprites.draw_stairs(screen, (0, 0), font, tile=TILE, mode="sprites")
    bright = signature(screen, TILE)
    screen.fill(BACKGROUND)
    sprites.draw_stairs(
        screen, (0, 0), font, tile=TILE, mode="sprites", dimmed=True
    )
    assert signature(screen, TILE) != bright
    screen.fill(BACKGROUND)
    sprites.draw_stairs(screen, (0, 0), font, tile=TILE, mode="shapes")
    assert any(pixel != BACKGROUND for pixel in signature(screen, TILE))


def test_full_frame_draws_in_both_modes_with_boss_and_statuses(screen, font):
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None
    # Stage a readable scene: boss + cultist near hero, statuses on,
    # targeting on, armor worn, stun bomb on the floor.
    game.player.position = (5, 5)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    boss.position = (9, 5)
    boss.aiming = True
    cultist = fighter_for("cultist", position=(7, 5))
    game.enemies = [boss, cultist]
    game.items = [
        item_from_template(
            "stun_bomb", load_item_templates()["stun_bomb"], (6, 5)
        ),
        item_from_template(
            "plate_armor", load_item_templates()["plate_armor"], (6, 6)
        ),
    ]
    game.stairs = (11, 5)
    game.explored = {(x, y) for x in range(20) for y in range(12)}
    game.player.armor_bonus = 2
    game.player.armor_name = "Chainmail"
    apply_status(game.player, status_template("stun"))
    apply_status(cultist, status_template("poison"))
    apply_status(boss, status_template("regeneration"))
    game._update_fov()
    game.inventory["stun_bomb"] = 1
    # Targeting is refused while stunned; clear stun to select, then
    # re-apply for the marker. Selection state is what draw reads.
    game.player.statuses = [
        s for s in game.player.statuses if s.key != "stun"
    ]
    assert game.cycle_target() is not None
    apply_status(game.player, status_template("stun"))
    big = pygame.display.set_mode((44 * TILE, 28 * TILE + 156))
    for mode in ("sprites", "shapes"):
        draw(big, game, font, renderer=mode)
    # Env-selected fallback also draws a full frame.
    os.environ["AETHERFALL_RENDERER"] = "shapes"
    try:
        draw(big, game, font)
    finally:
        del os.environ["AETHERFALL_RENDERER"]
