"""Aether Font: placement, channeling, boons, saves, draw.

The font is an optional floor objective: stand on it and wait to
channel for 3 turns while foes act; damage breaks the channel;
finishing grants one run-long boon rolled at generation.
"""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.aether_font import (
    DEFAULT_AETHER_FONT_SETTINGS,
    FONT_BOONS,
    AetherFont,
    AetherFontSettings,
    aether_font_settings_from_template,
    apply_font_boon,
    place_aether_font,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, Room, generate_dungeon
from aetherfall.core.palette import PALETTES
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, draw
from aetherfall.sprites import draw_aether_font


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


ALWAYS = AetherFontSettings(chance=1.0)


def hero(position=(5, 5), **kw):
    values = {
        "name": "Hero", "hp": 30, "max_hp": 30, "attack": 6,
        "defense": 1, "speed": 10, "position": position, "key": "hero",
    }
    values.update(kw)
    return Fighter(**values)


def open_game(boon="attack"):
    """A hand-built open floor with a font under the hero."""
    game = Game(seed=42)
    game.grid = [[FLOOR] * 24 for _ in range(14)]
    game.rooms = [Room(x=1, y=1, width=22, height=12)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.campfires = []
    game.aether_font = AetherFont(position=(5, 5), boon=boon)
    game.stairs = (22, 12)
    game.explored = set()
    game._update_fov()
    return game


def foe(position, **kw):
    values = {
        "name": "Goblin", "hp": 10, "max_hp": 10, "attack": 5,
        "defense": 0, "speed": 12, "position": position,
        "key": "goblin_skirmisher",
    }
    values.update(kw)
    return Fighter(**values)


# -- settings ---------------------------------------------------------------


def test_settings_from_template_defaults_and_clamps():
    assert aether_font_settings_from_template(None) == (
        DEFAULT_AETHER_FONT_SETTINGS
    )
    assert aether_font_settings_from_template("junk") == (
        DEFAULT_AETHER_FONT_SETTINGS
    )
    tuned = aether_font_settings_from_template(
        {"min_level": 4, "chance": 2.5, "channel_turns": 0,
         "attack_bonus": 2, "glyph": "!", "color": [1, 2, 3]}
    )
    assert tuned.min_level == 4
    assert tuned.chance == 1.0  # clamped
    assert tuned.channel_turns == 1  # clamped up from 0
    assert tuned.attack_bonus == 2
    assert tuned.glyph == "!"
    assert tuned.color == (1, 2, 3)
    bad = aether_font_settings_from_template(
        {"chance": "high", "color": [1, 2], "max_hp_bonus": -5}
    )
    assert bad.chance == DEFAULT_AETHER_FONT_SETTINGS.chance
    assert bad.color == DEFAULT_AETHER_FONT_SETTINGS.color
    assert bad.max_hp_bonus >= 1


# -- placement --------------------------------------------------------------


def test_placement_deterministic_and_gated():
    grid, rooms = generate_dungeon(seed=7)
    first = place_aether_font(
        grid, rooms, ALWAYS, seed=7 + 30, level=3, occupied=set()
    )
    grid2, rooms2 = generate_dungeon(seed=7)
    second = place_aether_font(
        grid2, rooms2, ALWAYS, seed=7 + 30, level=3, occupied=set()
    )
    assert first is not None
    assert first == second  # same seed: same tile, same boon
    assert first.boon in FONT_BOONS
    # Level gate and boss floors never hold one.
    assert place_aether_font(
        grid, rooms, ALWAYS, seed=1, level=1, occupied=set()
    ) is None
    assert place_aether_font(
        grid, rooms, ALWAYS, seed=1, level=5, occupied=set(),
        boss_floor=True,
    ) is None


def test_placement_chance_and_spawn_room_exclusion():
    grid = [[FLOOR] * 44 for _ in range(28)]
    rooms = [
        Room(x=1, y=1, width=10, height=10),
        Room(x=15, y=1, width=10, height=10),
        Room(x=30, y=1, width=10, height=10),
    ]
    placed = [
        place_aether_font(grid, rooms, seed=s, level=3, occupied=set())
        for s in range(200)
    ]
    again = [
        place_aether_font(grid, rooms, seed=s, level=3, occupied=set())
        for s in range(200)
    ]
    assert placed == again
    found = [font for font in placed if font is not None]
    assert 40 <= len(found) <= 120  # ~40% of floors
    spawn_tiles = {
        (x, y)
        for y in range(rooms[0].y, rooms[0].y + rooms[0].height)
        for x in range(rooms[0].x, rooms[0].x + rooms[0].width)
    }
    for font in found:
        assert font.position not in spawn_tiles  # never the spawn room


def test_placement_respects_occupied_and_walkable():
    grid, rooms = generate_dungeon(seed=11)
    room_tiles = {
        (x, y)
        for room in rooms[1:]
        for y in range(room.y, room.y + room.height)
        for x in range(room.x, room.x + room.width)
    }
    font = place_aether_font(
        grid, rooms, ALWAYS, seed=41, level=4, occupied=set(room_tiles)
    )
    assert font is None  # every candidate claimed: no font
    font = place_aether_font(
        grid, rooms, ALWAYS, seed=41, level=4, occupied=set()
    )
    assert font is not None
    assert grid[font.position[1]][font.position[0]] == FLOOR


def test_generated_font_claims_no_other_tile():
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        font = game.aether_font
        if font is None:
            continue
        claimed = {game.player.position, game.stairs}
        claimed.update(e.position for e in game.enemies)
        claimed.update(i.position for i in game.items)
        claimed.update(t.position for t in game.traps)
        claimed.update(s.position for s in game.shrines)
        claimed.update(game.pillars)
        claimed.update(game.vault_tiles)
        claimed.update(game.decor)
        claimed.update(f.position for f in game.biome_features)
        claimed.update(fire.position for fire in game.campfires)
        claimed.update(npc.position for npc in game.npcs)
        for door in game.doors:
            claimed.add(door.position)
            claimed.add(door.alcove)
        if game.forge is not None:
            claimed.add(game.forge.position)
        if game.god_shrine is not None:
            claimed.add(game.god_shrine.position)
        if game.merchant is not None:
            claimed.add(game.merchant.position)
        if game.sealed_vault is not None:
            claimed.add(game.sealed_vault.door)
            claimed.update(game.sealed_vault.tiles)
        assert font.position not in claimed
        spawn = game.rooms[0]
        assert not (
            spawn.x <= font.position[0] < spawn.x + spawn.width
            and spawn.y <= font.position[1] < spawn.y + spawn.height
        )
    # Boss floors never generate one.
    for seed in range(20):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        assert game.aether_font is None


# -- boons ------------------------------------------------------------------


def test_boon_attack_and_defense_apply_exactly_once():
    fighter = hero()
    base_attack = fighter.effective_attack
    base_defense = fighter.effective_defense
    font = AetherFont(position=(5, 5), boon="attack")
    summary = apply_font_boon(font, fighter)
    assert summary is not None and "+1 attack" in summary
    assert font.spent
    assert fighter.font_attack_bonus == 1
    assert fighter.effective_attack == base_attack + 1
    assert apply_font_boon(font, fighter) is None  # exactly once
    assert fighter.font_attack_bonus == 1

    font = AetherFont(position=(5, 5), boon="defense")
    assert apply_font_boon(font, fighter) is not None
    assert fighter.font_defense_bonus == 1
    assert fighter.effective_defense == base_defense + 1


def test_boon_vigor_raises_max_hp_and_heals_the_gain():
    fighter = hero(hp=12, max_hp=30)
    font = AetherFont(position=(5, 5), boon="vigor")
    assert apply_font_boon(font, fighter) is not None
    assert fighter.max_hp == 40
    assert fighter.hp == 22  # hurt hero keeps the same missing HP
    full = hero(hp=30, max_hp=30)
    apply_font_boon(AetherFont(position=(5, 5), boon="vigor"), full)
    assert (full.hp, full.max_hp) == (40, 40)  # never overheals


# -- channeling -------------------------------------------------------------


def test_channel_completes_in_exactly_three_uninterrupted_waits():
    game = open_game(boon="attack")
    base_attack = game.player.effective_attack
    game.wait()
    assert game.font_channel == 1
    assert not game.aether_font.spent
    assert game.player.effective_attack == base_attack
    game.wait()
    assert game.font_channel == 2
    assert not game.aether_font.spent
    game.wait()
    assert game.font_channel == 0  # resolved and reset
    assert game.aether_font.spent
    assert game.player.font_attack_bonus == 1
    assert game.player.effective_attack == base_attack + 1
    assert any("answers" in line for line in game.log)
    # A fourth wait is a plain wait: no second gift.
    game.log.clear()
    game.wait()
    assert game.player.font_attack_bonus == 1
    assert any(line == "You wait." for line in game.log)


def test_channel_damage_from_a_foe_interrupts_and_loses_progress():
    game = open_game()
    game.enemies = [foe((6, 5))]  # adjacent: it will strike
    game.wait()
    # The foe's blow during the first channel turn breaks it.
    assert game.font_channel == 0
    assert not game.aether_font.spent
    assert game.player.font_attack_bonus == 0
    assert any("shatters the channel" in line for line in game.log)
    # The font stays ready: move the foe away and channel cleanly.
    game.enemies = []
    for _ in range(3):
        game.wait()
    assert game.aether_font.spent
    assert game.player.font_attack_bonus == 1


def test_channel_damage_on_the_final_turn_still_interrupts():
    game = open_game()
    game.wait()
    game.wait()
    assert game.font_channel == 2
    game.enemies = [foe((6, 5))]
    hp = game.player.hp
    game.wait()
    assert game.player.hp < hp  # the blow landed
    assert game.font_channel == 0
    assert not game.aether_font.spent  # no gift for a broken channel


def test_stepping_off_the_font_breaks_the_channel():
    game = open_game()
    game.wait()
    assert game.font_channel == 1
    game.player_move(1, 0)  # step off: a non-channel turn
    assert game.player.position == (6, 5)
    assert game.font_channel == 0
    assert any("break off the channel" in line for line in game.log)
    # Stepping back on only hints; progress restarts from zero.
    game.player_move(-1, 0)
    assert game.player.position == (5, 5)
    assert any("step onto the Aether Font" in line for line in game.log)
    game.wait()
    assert game.font_channel == 1


def test_waiting_off_the_font_is_a_plain_wait():
    game = open_game()
    game.player.position = (8, 5)
    game.wait()
    assert game.font_channel == 0
    assert not game.aether_font.spent


# -- saves ------------------------------------------------------------------


def test_save_round_trip_mid_channel_restores_progress():
    game = open_game(boon="defense")
    game.wait()
    assert game.font_channel == 1
    data = game.to_save_data()
    assert data["aether_font"]["boon"] == "defense"
    assert data["font_channel"] == 1
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.aether_font == game.aether_font
    assert loaded.font_channel == 1
    # The restored channel can finish: two more clean waits.
    loaded.wait()
    assert loaded.font_channel == 2
    loaded.wait()
    assert loaded.aether_font.spent
    assert loaded.player.font_defense_bonus == 1


def test_save_round_trip_keeps_granted_boons():
    game = open_game(boon="vigor")
    base_max_hp = game.player.max_hp
    for _ in range(3):
        game.wait()
    assert game.player.max_hp == base_max_hp + 10
    data = game.to_save_data()
    assert data["player"]["font_attack_bonus"] == 0
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.player.max_hp == base_max_hp + 10
    assert loaded.aether_font.spent


def test_legacy_save_without_font_fields_loads():
    game = open_game()
    for _ in range(3):
        game.wait()
    data = game.to_save_data()
    legacy = copy.deepcopy(data)
    del legacy["aether_font"]
    del legacy["font_channel"]
    del legacy["player"]["font_attack_bonus"]
    del legacy["player"]["font_defense_bonus"]
    loaded = Game.from_save_data(legacy)
    assert loaded.aether_font is None
    assert loaded.font_channel == 0
    assert loaded.player.font_attack_bonus == 0
    assert loaded.player.font_defense_bonus == 0


def test_corrupt_font_saves_are_rejected():
    game = open_game()
    data = game.to_save_data()
    for mutate in (
        lambda d: d["aether_font"].update(boon="bogus"),
        lambda d: d["aether_font"].update(attack_bonus=500),
        lambda d: d["aether_font"].update(position=list(game.stairs)),
        lambda d: d.update(font_channel=-1),
        lambda d: d["player"].update(font_attack_bonus=-1),
        lambda d: d["player"].update(font_defense_bonus=10_000),
    ):
        bad = copy.deepcopy(data)
        mutate(bad)
        with pytest.raises(SaveError):
            Game.from_save_data(bad)


def test_saved_channel_off_the_font_loads_as_no_channel():
    game = open_game()
    game.wait()
    assert game.font_channel == 1
    data = game.to_save_data()
    # A hand-edited save claiming progress while the hero stands
    # elsewhere cannot bank it.
    data["player"]["position"] = [9, 5]
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.font_channel == 0


# -- rendering ----------------------------------------------------------------


def test_draw_aether_font_both_modes_palettes_and_pips():
    screen = pygame.Surface((96, 96))
    pygame_font = pygame.font.Font(None, 16)
    for mode in ("sprites", "shapes"):
        for palette in PALETTES:
            for spent in (False, True):
                font = AetherFont(
                    position=(1, 1), boon="attack", spent=spent
                )
                draw_aether_font(
                    screen, font, pygame_font, tile=24, mode=mode,
                    palette=palette, channel=2,
                )
    game = open_game()
    game.explored.add((5, 5))
    game.font_channel = 2
    board = pygame.Surface((24 * 32, 14 * 32 + 96))
    draw(board, game, pygame_font)  # full-board draw must not raise


def test_step_on_hint_names_the_gift():
    game = open_game(boon="vigor")
    game.player.position = (4, 5)
    game.log.clear()
    game.player_move(1, 0)
    assert game.player.position == (5, 5)
    assert any(
        "Aether Vigor" in line and "channel" in line
        for line in game.log
    )
