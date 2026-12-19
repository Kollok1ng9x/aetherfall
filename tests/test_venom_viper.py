"""Venom viper enemy (#31): data, spawning, sprite, poison flow."""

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
from aetherfall.core.status import get_status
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


def viper(position=(6, 5), **kwargs):
    template = load_enemy_templates()["venom_viper"]
    return Fighter(
        name=template["name"],
        hp=template["hp"],
        max_hp=template["hp"],
        attack=template["attack"],
        defense=template["defense"],
        speed=template["speed"],
        position=position,
        color=tuple(template["color"]),
        key="venom_viper",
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
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def test_venom_viper_is_fast_fragile_melee_poisoner_from_data():
    templates = load_enemy_templates()
    template = templates["venom_viper"]
    assert template["name"] == "Venom Viper"
    assert template["tier"] == 2
    assert template["status_on_hit"] == "poison"
    # Melee only: distinct from the ranged ember imp / warden, and
    # from the slow, tanky slime it shares poison with.
    assert not template.get("ranged_range")
    assert template["speed"] > templates["ember_imp"]["speed"]
    assert template["speed"] > templates["slime"]["speed"] * 2
    assert template["hp"] < templates["slime"]["hp"]
    assert template["defense"] == 0
    # Two hero hits (8 base attack) kill it: kite/cure room exists.
    assert 8 < template["hp"] <= 16
    assert not template.get("boss", False)


def test_venom_viper_spawns_through_tier_pool_deterministically():
    def composition(seed, level):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        return [(enemy.key, enemy.position) for enemy in game.enemies]

    assert composition(1234, 2) == composition(1234, 2)
    seen = 0
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3  # elites join from level 3
        game._generate_level()
        for enemy in game.enemies:
            if enemy.key == "venom_viper":
                seen += 1
                assert enemy.inflicts_status is not None
                assert enemy.inflicts_status.key == "poison"
                assert enemy.ranged_range == 0
    assert seen > 0, "venom viper never spawned in 60 seeded level-3 floors"


def test_venom_viper_sprite_glyph_and_colorblind_color(screen, font):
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
    assert initials.count("V") == 1
    # Colorblind color is its own, distinct from every other enemy.
    colors = {
        key: fighter_color(
            PALETTE_COLORBLIND, key=key,
            default_color=tuple(template["color"]),
        )
        for key, template in templates.items()
    }
    assert len(set(colors.values())) == len(colors)


def test_viper_bite_poisons_and_poison_ticks():
    enemy = viper()  # adjacent to the hero
    game = open_game(enemy)
    game.wait()  # viper bites: 5 attack - 2 defense, plus poison
    assert game.player.hp == 37
    poison = get_status(game.player, "poison")
    assert poison is not None and poison.turns_remaining == 3
    assert any("is poisoned" in message for message in game.log)
    assert any("POISONED (3 turns" in line for line in game.hud_lines())
    # Hero kills it in two hits; poison keeps ticking meanwhile.
    game.player_move(1, 0)
    assert enemy.hp == 3
    game.player_move(1, 0)
    assert not enemy.is_alive
    assert game.enemies_defeated == 1


def test_inspection_shows_viper_poison_profile():
    enemy = viper(position=(8, 5))
    game = open_game(enemy)
    game.inspected = enemy
    text = "\n".join(game.inspect_lines())
    assert "Venom Viper" in text
    assert "Tier 2." in text
    assert "Melee only; no ranged attack." in text
    assert "Hits inflict Poison (1 damage/turn for 3 turns)." in text


def test_elite_venom_viper_keeps_poison_and_scales():
    enemy = viper()
    apply_elite(enemy, elite_settings_from_template(None))
    assert enemy.name == "Elite Venom Viper"
    assert enemy.max_hp == 22
    assert enemy.attack == 7
    assert enemy.inflicts_status is not None
    assert enemy.inflicts_status.key == "poison"


def test_venom_viper_survives_save_round_trip():
    game = open_game(viper())
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded_viper = loaded.enemies[0]
    assert loaded_viper.key == "venom_viper"
    assert loaded_viper.inflicts_status is not None
    assert loaded_viper.inflicts_status.key == "poison"
