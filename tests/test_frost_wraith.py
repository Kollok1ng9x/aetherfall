"""Frost wraith enemy (#25): data, spawning, sprite, hero freeze flow."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.elites import apply_elite, elite_settings_from_template
from aetherfall.core.map_gen import Room
from aetherfall.core.palette import PALETTE_COLORBLIND, fighter_color
from aetherfall.core.status import apply_status, get_status, is_stunned
from aetherfall.main import Game, load_enemy_templates, status_template

BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((200, 200))
    yield surface
    # No pygame.quit(): later modules rely on the display mode
    # staying set (draw() flips the display).


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def wraith(position=(9, 5), **kwargs):
    template = load_enemy_templates()["frost_wraith"]
    return Fighter(
        name=template["name"],
        hp=template["hp"],
        max_hp=template["hp"],
        attack=template["attack"],
        defense=template["defense"],
        speed=template["speed"],
        position=position,
        color=tuple(template["color"]),
        key="frost_wraith",
        ranged_range=template["ranged_range"],
        ranged_attack=template["ranged_attack"],
        inflicts_status=status_template(template["status_on_hit"]),
        **kwargs,
    )


def open_game(enemy):
    game = Game(seed=42)
    game.grid = [[0] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = [enemy]
    game.items = []
    game.traps = []
    game.doors = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def test_frost_wraith_is_tier_three_ranged_freezer_from_data():
    templates = load_enemy_templates()
    wraith_template = templates["frost_wraith"]
    assert wraith_template["name"] == "Frost Wraith"
    assert wraith_template["tier"] == 3
    assert wraith_template["status_on_hit"] == "frozen"
    assert wraith_template["ranged_range"] == 5
    # Modest ranged damage for a two-action freeze: softer than the
    # skeleton archer's shot, and far frailer than the tier-3 golem.
    assert wraith_template["ranged_attack"] < templates["skeleton_archer"][
        "ranged_attack"
    ]
    assert (
        templates["ember_imp"]["hp"]
        < wraith_template["hp"]
        < templates["obsidian_golem"]["hp"]
    )
    assert not wraith_template.get("boss", False)


def test_frost_wraith_spawns_through_tier_pool_deterministically():
    def composition(seed):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        return [(enemy.key, enemy.position) for enemy in game.enemies]

    # Same seed + level reproduces the exact enemy composition.
    assert composition(1234) == composition(1234)
    seen = 0
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        for enemy in game.enemies:
            if enemy.key == "frost_wraith":
                seen += 1
                assert enemy.inflicts_status is not None
                assert enemy.inflicts_status.key == "frozen"
                assert enemy.ranged_range == 5
    assert seen > 0, "frost wraith never spawned in 60 seeded level-3 floors"


def test_frost_wraith_sprite_glyph_and_colorblind_color(screen, font):
    def signature(fighter, mode):
        screen.fill(BACKGROUND)
        sprites.draw_fighter(screen, fighter, font, tile=24, mode=mode)
        return tuple(
            tuple(screen.get_at((x, y))[:3])
            for x in range(48)
            for y in range(48)
        )

    templates = load_enemy_templates()
    for mode in ("sprites", "shapes"):
        signatures = {}
        for key, template in templates.items():
            fighter = Fighter(
                name=template["name"], hp=template["hp"],
                max_hp=template["hp"], attack=template["attack"],
                defense=template["defense"], speed=template["speed"],
                position=(1, 1), color=tuple(template["color"]), key=key,
            )
            signatures[key] = signature(fighter, mode)
        # Distinct silhouette/glyph rendering from every other enemy.
        assert len(set(signatures.values())) == len(signatures), mode
    # Shapes glyph is the species initial, unique among enemies.
    initials = [t["name"][:1] for t in templates.values()]
    assert initials.count("F") == 1
    # Colorblind color is its own, distinct from every other enemy.
    colors = {
        key: fighter_color(
            PALETTE_COLORBLIND, key=key,
            default_color=tuple(template["color"]),
        )
        for key, template in templates.items()
    }
    assert len(set(colors.values())) == len(colors)


def test_ranged_wraith_telegraphs_then_freezes_hero_without_locking():
    enemy = wraith()
    game = open_game(enemy)
    # First enemy turn only aims: the telegraph is the counterplay.
    game.wait()
    assert enemy.aiming
    assert get_status(game.player, "frozen") is None
    assert any("takes aim" in message for message in game.log)
    # Second turn fires: modest damage plus frozen, named in the HUD.
    hp_before = game.player.hp
    game.wait()
    assert game.player.hp == hp_before - 3  # ranged 5 - defense 2
    frozen = get_status(game.player, "frozen")
    assert frozen is not None and frozen.turns_remaining == 2
    assert any("FROZEN (2 turns [##])" in line for line in game.hud_lines())
    # Two lost actions; the wraith aims, then fires into the
    # anti-lock immunity instead of refreezing.
    game.wait()
    assert get_status(game.player, "frozen").turns_remaining == 1
    assert any("1 turn of frozen remain" in m for m in game.log)
    game.wait()
    assert get_status(game.player, "frozen") is None
    assert game.player.stun_immunity == 1
    assert any("shakes off the frozen" in m for m in game.log)
    # The hero acts freely again — no freeze-lock.
    game.player_move(1, 0)
    assert game.player.position == (6, 5)


def test_melee_wraith_freezes_and_damage_shatters_without_refreeze():
    enemy = wraith(position=(6, 5))
    game = open_game(enemy)
    game.wait()  # adjacent: melee hit freezes the hero
    assert is_stunned(game.player)
    assert any("is frozen" in message for message in game.log)
    # Hero loses an action; the wraith's next hit shatters the ice,
    # and the immunity granted by breaking blocks an instant refreeze.
    game.wait()
    assert get_status(game.player, "frozen") is None
    assert any("shatters" in message for message in game.log)
    assert any("shakes off the frozen" in message for message in game.log)
    game.player_move(0, 1)
    assert game.player.position == (5, 6)


def test_elite_frost_wraith_keeps_freeze_and_scales():
    enemy = wraith()
    apply_elite(enemy, elite_settings_from_template(None))
    assert enemy.name == "Elite Frost Wraith"
    assert enemy.max_hp == 36
    assert enemy.ranged_attack == 7
    assert enemy.inflicts_status is not None
    assert enemy.inflicts_status.key == "frozen"


def test_frost_wraith_and_frozen_hero_survive_save_round_trip():
    enemy = wraith()
    game = open_game(enemy)
    apply_status(game.player, status_template("frozen"))
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded_wraith = loaded.enemies[0]
    assert loaded_wraith.key == "frost_wraith"
    assert loaded_wraith.inflicts_status is not None
    assert loaded_wraith.inflicts_status.key == "frozen"
    assert loaded_wraith.inflicts_status.breaks_on_damage
    assert get_status(loaded.player, "frozen") is not None
