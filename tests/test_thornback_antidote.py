"""Thornback beetle (#46) and antidote (#47): data, spawn, use, save."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import Room
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    fighter_color,
    item_color,
)
from aetherfall.core.status import apply_status, get_status
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, action_for_key
from aetherfall.main import (
    Game,
    item_from_template,
    load_enemy_templates,
    load_item_templates,
    status_template,
)

BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((200, 200))
    yield surface


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def open_game():
    game = Game(seed=42)
    game.grid = [[0] * 20 for _ in range(12)]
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


def test_thornback_beetle_is_sturdy_slow_melee_from_data():
    templates = load_enemy_templates()
    beetle = templates["thornback_beetle"]
    assert beetle["name"] == "Thornback Beetle"
    assert beetle["tier"] == 2
    assert not beetle.get("ranged_range")
    assert not beetle.get("status_on_hit")
    assert not beetle.get("boss", False)
    # Sturdy and slow: tankier than the cultist, slower than the
    # slime's peers, but below the tier-3 golem so it never walls
    # a level-2 hero (8 base attack vs defense 2 = 6/hit, 4 hits).
    assert beetle["hp"] > templates["cultist"]["hp"]
    assert beetle["hp"] < templates["obsidian_golem"]["hp"]
    assert beetle["defense"] == 2
    assert beetle["speed"] < templates["cultist"]["speed"]
    assert beetle["attack"] <= templates["cultist"]["attack"]


def test_thornback_beetle_spawns_through_tier_pool_deterministically():
    def composition(seed, level):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        return [(enemy.key, enemy.position) for enemy in game.enemies]

    assert composition(1234, 2) == composition(1234, 2)
    seen = 0
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        for enemy in game.enemies:
            if enemy.key == "thornback_beetle":
                seen += 1
                assert enemy.ranged_range == 0
                assert enemy.inflicts_status is None
    assert seen > 0, "thornback beetle never spawned in 60 seeded floors"


def test_thornback_beetle_sprite_glyph_and_colorblind_color(screen, font):
    def signature(fighter, mode, palette="default"):
        screen.fill(BACKGROUND)
        sprites.draw_fighter(
            screen, fighter, font, tile=24, mode=mode, palette=palette
        )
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
        beetle_sig = signatures.pop("thornback_beetle")
        assert beetle_sig not in signatures.values(), mode
    color = fighter_color(
        PALETTE_COLORBLIND, key="thornback_beetle",
        default_color=(150, 110, 60), is_hero=False,
    )
    others = {
        fighter_color(
            PALETTE_COLORBLIND, key=key,
            default_color=tuple(t["color"]), is_hero=False,
        )
        for key, t in templates.items() if key != "thornback_beetle"
    }
    assert color not in others


def test_antidote_is_cure_only_potion_from_data():
    template = load_item_templates()["antidote"]
    assert template["name"] == "Antidote"
    assert template["kind"] == "potion"
    assert template["heal"] == 0
    assert template["cures_status"] == "poison"
    assert not template.get("grants_status")
    color = item_color(
        PALETTE_COLORBLIND, key="antidote", kind="potion",
        default_color=tuple(template["color"]),
    )
    potion_colors = {
        item_color(
            PALETTE_COLORBLIND, key=key, kind=t["kind"],
            default_color=tuple(t["color"]),
        )
        for key, t in load_item_templates().items()
        if t["kind"] == "potion" and key != "antidote"
    }
    assert color not in potion_colors


def test_antidote_key_binding_is_bracket_and_remappable():
    # [ rather than the branch's O: O is dash in the merged keymap.
    assert action_for_key(DEFAULT_KEYBINDINGS, pygame.K_LEFTBRACKET) == "antidote"


def test_antidote_cures_poison_costs_turn_and_is_spent():
    game = open_game()
    game.inventory["antidote"] = 1
    apply_status(game.player, status_template("poison"))
    hp_before = game.player.hp
    turns_before = game.turn_count
    game.use_antidote()
    assert get_status(game.player, "poison") is None
    assert game.antidote_count() == 0
    assert game.player.hp == hp_before  # cure only, no heal
    assert game.turn_count == turns_before + 1
    assert any("cures the poison" in line for line in game.log)


def test_antidote_not_spent_when_not_poisoned():
    game = open_game()
    game.inventory["antidote"] = 1
    turns_before = game.turn_count
    game.use_antidote()
    assert game.antidote_count() == 1
    assert game.turn_count == turns_before
    assert any("not poisoned" in line for line in game.log)


def test_antidote_does_not_count_as_healing_potion():
    game = open_game()
    game.inventory = {"antidote": 2}
    assert game.potion_count() == 0
    assert game.antidote_count() == 2
    game.use_potion()
    assert game.antidote_count() == 2  # Q never spends antidotes


def test_antidote_spawns_from_level_two_deterministically():
    def floor_items(seed, level):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        return [(item.key, item.position) for item in game.items]

    assert floor_items(1234, 2) == floor_items(1234, 2)
    assert any(key == "antidote" for key, _ in floor_items(1234, 2))
    for seed in range(20):
        assert all(
            key != "antidote" for key, _ in floor_items(seed, 1)
        )


def test_antidote_hud_and_inventory_text():
    game = open_game()
    game.inventory["antidote"] = 3
    hud = "\n".join(game.hud_lines())
    assert "Antidote 3" in hud
    game.large_text = True
    assert "Antidote 3" in "\n".join(game.hud_lines())
    game.large_text = False
    lines = game.inventory_lines()
    antidote = [line for line in lines if "Antidote" in line]
    assert antidote and "cure poison" in antidote[0]
    assert "[" in antidote[0]


def test_antidote_item_sprite_distinct(screen, font):
    def signature(item):
        screen.fill(BACKGROUND)
        sprites.draw_item(screen, item, font, tile=24, mode="sprites")
        return tuple(
            tuple(screen.get_at((x, y))[:3])
            for x in range(48)
            for y in range(48)
        )

    templates = load_item_templates()
    signatures = {}
    for key in ("health_potion", "regeneration_potion", "antidote"):
        item = item_from_template(key, templates[key], (1, 1))
        signatures[key] = signature(item)
    assert len(set(signatures.values())) == 3


def test_beetle_and_antidote_survive_save_round_trip(tmp_path):
    game = open_game()
    template = load_enemy_templates()["thornback_beetle"]
    game.enemies = [
        Fighter(
            name=template["name"], hp=template["hp"],
            max_hp=template["hp"], attack=template["attack"],
            defense=template["defense"], speed=template["speed"],
            position=(7, 5), color=tuple(template["color"]),
            key="thornback_beetle",
        )
    ]
    game.inventory["antidote"] = 2
    game.items = [
        item_from_template(
            "antidote", load_item_templates()["antidote"], (8, 5)
        )
    ]
    path = tmp_path / "save.json"
    game.save_to_file(path)
    loaded = Game.load_from_file(path)
    assert loaded.enemies[0].key == "thornback_beetle"
    assert loaded.antidote_count() == 2
    assert loaded.items[0].key == "antidote"
    assert loaded.items[0].cures_status == "poison"
