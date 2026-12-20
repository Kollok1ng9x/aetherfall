"""Smoke bomb (#35): aim clearing/suppression, spawning, save/load."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import item_color
from aetherfall.core.smoke import (
    aim_suppressed,
    clear_aims,
    smoke_turns_from_template,
)
from aetherfall.core.status import apply_status, is_stunned
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
    controls_text,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    load_item_templates,
    status_template,
)

BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


def open_game(**kwargs):
    game = Game(seed=42, **kwargs)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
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


def archer(position, name="Skeleton Archer", **kwargs):
    return Fighter(
        name=name, hp=12, max_hp=12, attack=4, defense=0, speed=10,
        position=position, key="skeleton_archer",
        ranged_range=6, ranged_attack=6, **kwargs,
    )


def goblin(position):
    return Fighter(
        name="Goblin Skirmisher", hp=10, max_hp=10, attack=4, defense=0,
        speed=12, position=position, key="goblin_skirmisher",
    )


# -- core rules ---------------------------------------------------------------


def test_smoke_duration_from_data_is_clamped():
    template = load_item_templates()["smoke_bomb"]
    assert template["kind"] == "smoke" and template["smoke_turns"] == 3
    assert smoke_turns_from_template(template) == 3
    assert smoke_turns_from_template(None) == 3
    assert smoke_turns_from_template({}) == 3
    assert smoke_turns_from_template({"smoke_turns": 0}) == 1
    assert smoke_turns_from_template({"smoke_turns": 99}) == 10
    assert smoke_turns_from_template({"smoke_turns": "3"}) == 3
    assert smoke_turns_from_template({"smoke_turns": True}) == 3
    assert aim_suppressed(1) and not aim_suppressed(0)


def test_clear_aims_only_living_aiming_enemies():
    aiming, idle, dead = archer((8, 5)), archer((9, 5)), archer((10, 5))
    aiming.aiming = dead.aiming = True
    dead.hp = 0
    assert clear_aims([aiming, idle, dead]) == ["Skeleton Archer"]
    assert not aiming.aiming


# -- using the bomb -------------------------------------------------------------


def test_smoke_clears_aim_and_suppresses_for_exactly_three_phases():
    game = open_game()
    enemy = archer((10, 5))
    enemy.aiming = True
    game.enemies = [enemy]
    game.inventory["smoke_bomb"] = 1
    hp = game.player.hp
    assert game.use_smoke_bomb() is True
    assert game.smoke_bomb_count() == 0
    assert game.turn_count == 1
    assert not enemy.aiming  # held aim cancelled at once
    assert game.player.hp == hp  # no shot was fired
    # The phase right after use counts: 3 -> 2 shown on hero's turn,
    # and the archer closes in instead of aiming.
    assert game.smoke_turns == 2
    assert enemy.position == (9, 5)
    assert any("cannot aim for 3 turns" in m for m in game.log)
    assert any("loses the shot" in m for m in game.log)
    game.wait()
    assert game.smoke_turns == 1 and not enemy.aiming
    game.wait()
    assert game.smoke_turns == 0 and not enemy.aiming
    assert any("smoke clears" in m for m in game.log)
    # After expiry the archer may aim again (still in range/sight).
    game.wait()
    assert enemy.aiming
    assert game.player.hp == hp


def test_smoke_melee_unaffected_and_boss_aim_blocked():
    game = open_game()
    melee = goblin((6, 5))
    boss = archer((10, 5), name="Aether Warden", is_boss=True)
    boss.key = "aether_warden"
    boss.aiming = True
    game.enemies = [melee, boss]
    game.inventory["smoke_bomb"] = 1
    hp = game.player.hp
    assert game.use_smoke_bomb() is True
    assert not boss.aiming
    # The adjacent goblin still swings; the boss does not shoot.
    assert game.player.hp < hp
    assert boss.position == (9, 5)  # closed in instead of aiming


def test_smoke_without_bombs_spends_nothing_and_refresh_never_stacks():
    game = open_game()
    assert game.use_smoke_bomb() is False
    assert game.turn_count == 0 and game.smoke_turns == 0
    assert "no smoke bombs" in game.log[-1]
    game.inventory["smoke_bomb"] = 1
    game.smoke_turns = 1
    assert game.use_smoke_bomb() is True
    # Refreshed to 3, then the covered enemy phase ticks it to 2.
    assert game.smoke_turns == 2


def test_smoke_while_stunned_loses_turn_keeps_bomb_and_ticks():
    game = open_game()
    game.inventory["smoke_bomb"] = 1
    game.smoke_turns = 2
    apply_status(game.player, status_template("stun"))
    assert game.use_smoke_bomb() is False
    assert game.smoke_bomb_count() == 1  # bomb kept
    assert game.turn_count == 1  # the stunned action is lost
    assert not is_stunned(game.player)
    assert game.smoke_turns == 1  # that enemy phase still counted


def test_smoke_persists_down_the_stairs():
    game = open_game()
    game.player.position = game.stairs
    game.smoke_turns = 2
    game.descend()
    assert game.level == 2
    assert game.smoke_turns == 2  # new floor gets no free enemy phase


# -- spawning, pickup, boss reward ----------------------------------------------


@pytest.mark.parametrize("seed", [1, 7, 42, 1234])
def test_smoke_bomb_spawns_from_level_two_appended_last(seed):
    game = Game(seed=seed)
    assert not [i for i in game.items if i.key == "smoke_bomb"]
    game.level = 2
    game._generate_level()
    smoke = [i for i in game.items if i.key == "smoke_bomb"]
    assert len(smoke) == 1
    assert smoke[0].kind == "smoke" and smoke[0].smoke_turns == 3
    # Appended after every earlier guaranteed item in the spawn
    # plan, so their tiles for a seed are unchanged (the locked-
    # door alcove loot is added to the floor afterwards).
    keys = [i.key for i in game.items]
    for earlier in ("blink_scroll", "brass_key", "stun_bomb"):
        if earlier in keys:
            assert keys.index(earlier) < keys.index("smoke_bomb")
    occupied = {game.player.position, game.stairs}
    occupied.update(e.position for e in game.enemies)
    assert smoke[0].position not in occupied


def test_pickup_hud_inventory_help_and_inspect_name_smoke():
    game = open_game()
    template = load_item_templates()["smoke_bomb"]
    game.items = [item_from_template("smoke_bomb", template, (5, 5))]
    game._pick_up_items()
    assert game.smoke_bomb_count() == 1
    assert any("pick up a Smoke Bomb" in m for m in game.log)
    assert "Smoke bombs: 1" in game.hud_lines()[1]
    large = open_game(large_text=True)
    large.inventory["smoke_bomb"] = 2
    assert "Smoke: 2" in "\n".join(large.hud_lines())
    text = "\n".join(game.inventory_lines())
    assert "Smoke Bomb x1 — V use: clear enemy aim" in text
    assert "cannot aim for 3 turns" in text
    assert any("smoke bomb V" in line for line in game.help_lines())
    # Active smoke is named in HUD, inventory, and inspect.
    enemy = archer((8, 5))
    game.enemies = [enemy]
    game._update_fov()
    game.smoke_turns = 2
    assert any("SMOKE (2 turns [##])" in line for line in game.hud_lines())
    assert "Smoke (2 turns [##]; ranged aim suppressed)" in "\n".join(
        game.inventory_lines()
    )
    game.inspected = enemy
    game.overlay = "inspect"
    assert any(
        "smoke suppresses aiming (2 turns left [##])" in line
        for line in game.inspect_lines()
    )


def test_boss_reward_includes_smoke_bomb():
    game = open_game()
    boss = archer((10, 5), name="Aether Warden", is_boss=True)
    boss.hp = 0
    game.enemies = [boss]
    game._check_boss_defeat()
    # The bomb bundle now drops as floor items on the boss tile;
    # stepping onto the tile picks the smoke bomb up as usual.
    assert any(
        item.key == "smoke_bomb" and item.position == boss.position
        for item in game.items
    )
    game.player.position = boss.position
    game._pick_up_items()
    assert game.smoke_bomb_count() == 1


# -- keybinding, rendering, palette, save/load -----------------------------------


def test_smoke_keybinding_default_and_remappable():
    assert DEFAULT_KEYBINDINGS["smoke"] == (pygame.K_v,)
    assert "V smoke" in controls_text(dict(DEFAULT_KEYBINDINGS))
    game = open_game()
    game.inventory["smoke_bomb"] = 1
    handle_key(pygame.K_v, game)
    assert game.smoke_bomb_count() == 0 and game.turn_count == 1

    bindings, errors = apply_keybinding_overrides({"smoke": "n"})
    assert errors == []
    game = open_game(keybindings=bindings)
    game.inventory["smoke_bomb"] = 1
    handle_key(pygame.K_v, game)  # old key no longer smokes
    assert game.smoke_bomb_count() == 1
    handle_key(pygame.K_n, game)
    assert game.smoke_bomb_count() == 0
    # Binding another action onto V reports the duplicate as usual.
    bindings, errors = apply_keybinding_overrides({"wait": "v"})
    assert bindings["wait"] == DEFAULT_KEYBINDINGS["wait"]
    assert len(errors) == 1 and "smoke" in errors[0]


def test_smoke_sprite_glyph_and_palette():
    screen = pygame.display.get_surface()
    font = pygame.font.SysFont(None, 20)
    smoke = item_from_template(
        "smoke_bomb", load_item_templates()["smoke_bomb"], (1, 1)
    )
    stun = item_from_template(
        "stun_bomb", load_item_templates()["stun_bomb"], (1, 1)
    )
    for mode in ("sprites", "shapes"):
        signatures = {}
        for name, item in (("smoke", smoke), ("stun", stun)):
            screen.fill(BACKGROUND)
            sprites.draw_item(screen, item, font, tile=24, mode=mode)
            signatures[name] = tuple(
                tuple(screen.get_at((x, y))[:3])
                for x in range(48)
                for y in range(48)
            )
            assert any(px != BACKGROUND for px in signatures[name])
        assert signatures["smoke"] != signatures["stun"], mode
    assert sprites._ITEM_GLYPHS["smoke"] == "~"
    assert item_color(
        "colorblind", key="smoke_bomb", kind="smoke",
        default_color=smoke.color,
    ) == (165, 165, 175)
    assert item_color(
        "default", key="smoke_bomb", kind="smoke",
        default_color=smoke.color,
    ) == smoke.color
    # Active smoke draws around the hero in both renderers.
    for mode in ("sprites", "shapes"):
        game = open_game()
        game.smoke_turns = 2
        draw(screen, game, font, renderer=mode)


def test_smoke_survives_save_load_and_old_saves_load():
    game = Game(seed=42)
    game.level = 2
    game._generate_level()
    game.inventory["smoke_bomb"] = 2
    game.smoke_turns = 2
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.smoke_bomb_count() == 2
    assert loaded.smoke_turns == 2
    floor_smoke = [i for i in loaded.items if i.key == "smoke_bomb"]
    assert floor_smoke and floor_smoke[0].smoke_turns == 3
    assert loaded.items == game.items

    # Pre-0.14.0 saves have no smoke fields at all.
    data = copy.deepcopy(game.to_save_data())
    del data["smoke_turns"]
    for item in data["items"]:
        item.pop("smoke_turns", None)
    legacy = Game.from_save_data(data)
    assert legacy.smoke_turns == 0
    assert all(item.smoke_turns == 0 for item in legacy.items)

    corrupt = copy.deepcopy(game.to_save_data())
    corrupt["smoke_turns"] = -1
    with pytest.raises(ValueError, match="smoke_turns"):
        Game.from_save_data(corrupt)
