"""Blink scroll consumable (#20): rules, spawning, use, save/load."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.blink import blink_destinations, choose_blink_destination
from aetherfall.core.combat import Fighter
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, WALL, Room
from aetherfall.core.status import apply_status, is_stunned
from aetherfall.core.traps import Trap
from aetherfall.keybindings import apply_keybinding_overrides, controls_text
from aetherfall.main import Game, handle_key, load_item_templates, status_template

BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


class FakeSounds:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


def open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def enemy(position, name="Goblin Skirmisher"):
    return Fighter(
        name=name, hp=10, max_hp=10, attack=4, defense=0, speed=12,
        position=position, key="goblin_skirmisher",
    )


# -- core destination rules ------------------------------------------------


def test_destinations_exclude_walls_hero_stairs_enemies_traps_items():
    grid = [[FLOOR] * 6 for _ in range(6)]
    grid[1][1] = WALL
    visible = {(x, y) for x in range(6) for y in range(6)} - {(0, 0)}
    destinations = blink_destinations(
        grid,
        visible,
        hero_position=(2, 2),
        stairs=(5, 5),
        enemy_positions=[(3, 2)],
        trap_positions=[(2, 3), (4, 4)],
        item_positions=[(3, 3)],
    )
    for blocked in [(1, 1), (2, 2), (5, 5), (3, 2), (2, 3), (4, 4), (3, 3), (0, 0)]:
        assert blocked not in destinations
    assert destinations == sorted(destinations)
    assert (2, 1) in destinations  # adjacent visible floor is legal


def test_choose_destination_is_seeded_and_deterministic():
    grid = [[FLOOR] * 10 for _ in range(10)]
    visible = {(x, y) for x in range(10) for y in range(10)}
    kwargs = {"hero_position": (5, 5), "stairs": (9, 9)}
    first = choose_blink_destination(
        grid, visible, rng=random.Random(7), **kwargs
    )
    again = choose_blink_destination(
        grid, visible, rng=random.Random(7), **kwargs
    )
    assert first == again
    assert first in blink_destinations(grid, visible, **kwargs)
    # Every seeded choice over many seeds stays legal.
    for seed in range(50):
        choice = choose_blink_destination(
            grid, visible, rng=random.Random(seed), **kwargs
        )
        assert choice in blink_destinations(grid, visible, **kwargs)


def test_choose_destination_none_when_nowhere_legal():
    grid = [[FLOOR] * 3 for _ in range(3)]
    assert choose_blink_destination(
        grid, {(1, 1)}, hero_position=(1, 1), stairs=(2, 2),
        rng=random.Random(0),
    ) is None
    assert blink_destinations(
        grid, set(), hero_position=(1, 1), stairs=(2, 2)
    ) == []


# -- spawning and pickup ---------------------------------------------------


@pytest.mark.parametrize("seed", [1, 7, 42, 1234])
def test_blink_scroll_spawns_from_level_two(seed):
    game = Game(seed=seed)
    assert not [i for i in game.items if i.key == "blink_scroll"]
    game.level = 2
    game._generate_level()
    scrolls = [i for i in game.items if i.key == "blink_scroll"]
    assert len(scrolls) == 1
    assert scrolls[0].kind == "scroll"
    assert scrolls[0].effect == "blink"
    occupied = {game.player.position, game.stairs}
    occupied.update(e.position for e in game.enemies)
    assert scrolls[0].position not in occupied


def test_pickup_and_hud_count():
    game = open_game()
    template = load_item_templates()["blink_scroll"]
    game.items = [item_from_template("blink_scroll", template, (5, 5))]
    game._pick_up_items()
    assert game.blink_scroll_count() == 1
    assert any("pick up a Blink Scroll" in m for m in game.log)
    assert "Blink scrolls: 1" in game.hud_lines()[1]
    # Scrolls are not potions and never inflate the potion count.
    assert game.potion_count() == 1


# -- using the scroll ------------------------------------------------------


def test_blink_success_consumes_scroll_and_turn():
    game = open_game()
    game.enemies = [enemy((7, 5))]
    game.traps = [
        Trap(key="spike_trap", name="Spike Trap", position=(6, 5), damage=6)
    ]
    game.inventory["blink_scroll"] = 2
    game.sounds = FakeSounds()
    expected = choose_blink_destination(
        game.grid,
        game.visible,
        hero_position=game.player.position,
        stairs=game.stairs,
        enemy_positions=[(7, 5)],
        trap_positions=[(6, 5)],
        item_positions=[],
        rng=random.Random(7),
    )
    turns = game.turn_count
    assert game.use_blink_scroll(random.Random(7)) is True
    assert game.player.position == expected
    assert game.player.position != (5, 5)
    assert game.blink_scroll_count() == 1
    assert game.turn_count == turns + 1
    assert game.player.position in game.visible  # FOV recomputed
    assert game.visible <= game.explored
    assert any("blink to a new spot" in m for m in game.log)
    assert "descend" in game.sounds.played  # reused sound, no new asset


def test_blink_never_lands_on_blocked_tiles_in_real_floors():
    for seed in (1, 7, 42, 99):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        game.inventory["blink_scroll"] = 30
        game.player.hp = game.player.max_hp = 999  # survive enemy turns
        for attempt in range(20):
            # Destination legality is the point here, not status
            # luck: a cultist/frost hit between blinks must not
            # turn the next attempt into a lost stunned action.
            game.player.statuses = [
                s for s in game.player.statuses if not s.skips_turn
            ]
            was_visible = set(game.visible)
            assert game.use_blink_scroll(random.Random(attempt)) is True
            position = game.player.position
            assert position in was_visible
            assert game.grid[position[1]][position[0]] == FLOOR
            assert position != game.stairs
            assert position not in {
                e.position for e in game.enemies if e.is_alive
            }
            assert position not in {t.position for t in game.traps}
            assert position not in {i.position for i in game.items}


def test_blink_without_scroll_spends_nothing():
    game = open_game()
    turns = game.turn_count
    assert game.use_blink_scroll() is False
    assert game.turn_count == turns
    assert game.player.position == (5, 5)
    assert "no blink scrolls" in game.log[-1]


def test_blink_nowhere_to_go_keeps_scroll_and_turn():
    game = open_game()
    game.inventory["blink_scroll"] = 1
    game.visible = {game.player.position}  # only the hero's own tile
    turns = game.turn_count
    assert game.use_blink_scroll(random.Random(0)) is False
    assert game.blink_scroll_count() == 1  # scroll kept, documented
    assert game.turn_count == turns
    assert game.player.position == (5, 5)
    assert "nowhere visible to blink" in game.log[-1]
    assert "Scroll kept" in game.log[-1]


def test_blink_while_stunned_loses_turn_but_keeps_scroll():
    game = open_game()
    game.inventory["blink_scroll"] = 1
    apply_status(game.player, status_template("stun"))
    turns = game.turn_count
    assert game.use_blink_scroll(random.Random(0)) is False
    assert game.blink_scroll_count() == 1
    assert game.player.position == (5, 5)
    assert game.turn_count == turns + 1  # the stunned action is lost
    assert not is_stunned(game.player)


def test_blink_default_rng_is_deterministic_across_save_load():
    game = Game(seed=42)
    game.level = 2
    game._generate_level()
    game.inventory["blink_scroll"] = 1
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert game.use_blink_scroll() is True
    assert loaded.use_blink_scroll() is True
    assert loaded.player.position == game.player.position


def test_blink_cancels_targeting_and_spots_adjacent_traps():
    game = open_game()
    game.enemies = [enemy((8, 5))]
    game.inventory["blink_scroll"] = 1
    game._update_fov()
    assert game.cycle_target() is not None
    # Force the only legal destination next to a hidden trap.
    game.visible = {(5, 5), (6, 5)}
    game.traps = [
        Trap(key="spike_trap", name="Spike Trap", position=(7, 5), damage=6)
    ]
    assert game.use_blink_scroll(random.Random(0)) is True
    assert game.player.position == (6, 5)
    assert not game.targeting_mode and game.selected_target is None
    assert game.traps[0].revealed  # spotted from the landing tile
    assert not game.traps[0].triggered  # never landed on


# -- keybinding, rendering, save/load --------------------------------------


def test_blink_keybinding_default_and_remappable():
    game = open_game()
    game.inventory["blink_scroll"] = 1
    handle_key(pygame.K_b, game)
    assert game.blink_scroll_count() == 0
    assert game.turn_count == 1

    bindings, errors = apply_keybinding_overrides({"blink": "n"})
    assert errors == []
    assert "N blink" in controls_text(bindings)
    game = Game(seed=42, keybindings=bindings)
    game.inventory["blink_scroll"] = 1
    handle_key(pygame.K_b, game)  # old key no longer blinks
    assert game.blink_scroll_count() == 1
    handle_key(pygame.K_n, game)
    assert game.blink_scroll_count() == 0


def test_scroll_sprite_and_shapes_glyph():
    pygame.display.set_mode((200, 200))
    font = pygame.font.SysFont(None, 20)
    screen = pygame.display.get_surface()
    scroll = item_from_template(
        "blink_scroll", load_item_templates()["blink_scroll"], (1, 1)
    )
    potion = item_from_template(
        "health_potion", load_item_templates()["health_potion"], (1, 1)
    )
    for mode in ("sprites", "shapes"):
        signatures = {}
        for name, item in (("scroll", scroll), ("potion", potion)):
            screen.fill(BACKGROUND)
            sprites.draw_item(screen, item, font, tile=24, mode=mode)
            signatures[name] = tuple(
                tuple(screen.get_at((x, y))[:3])
                for x in range(48)
                for y in range(48)
            )
            assert any(px != BACKGROUND for px in signatures[name])
        assert signatures["scroll"] != signatures["potion"], mode
    assert sprites._ITEM_GLYPHS["scroll"] == "%"


def test_scroll_survives_save_load_and_old_saves_load():
    game = Game(seed=42)
    game.level = 2
    game._generate_level()
    game.inventory["blink_scroll"] = 3
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.blink_scroll_count() == 3
    floor_scrolls = [i for i in loaded.items if i.key == "blink_scroll"]
    assert floor_scrolls and floor_scrolls[0].effect == "blink"
    assert loaded.items == game.items

    # Older saves have no item "effect" field; it defaults to "".
    data = copy.deepcopy(game.to_save_data())
    for item in data["items"]:
        item.pop("effect", None)
    legacy = Game.from_save_data(data)
    assert all(item.effect == "" for item in legacy.items)
