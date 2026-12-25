"""Hotseat co-op: alternating turns, shared floor, both must fall."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.hotseat import (
    first_living,
    nearest_hero_index,
    next_after,
    party_defeated,
    revive_hp,
)
from aetherfall.core.savegame import SaveError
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


def coop_game(**kwargs):
    return Game(seed=42, coop=True, **kwargs)


def test_pure_turn_order_rules():
    assert next_after(0, [True, True]) == 1
    assert next_after(1, [True, True]) is None
    assert next_after(0, [True, False]) is None
    assert first_living([False, True]) == 1
    assert first_living([False, False]) is None
    assert party_defeated([True, False]) is False
    assert party_defeated([False, False]) is True
    assert revive_hp(40) == 10
    assert revive_hp(3) == 1
    # Nearest hero, ties to P1, dead never targeted.
    assert nearest_hero_index((5, 5), [(5, 7), (5, 3)], [True, True]) == 0
    assert nearest_hero_index((5, 5), [(5, 9), (5, 6)], [True, True]) == 1
    assert nearest_hero_index((5, 5), [(5, 6), (5, 9)], [False, True]) == 1
    assert nearest_hero_index((5, 5), [(5, 6), (5, 9)], [False, False]) is None


def test_single_player_default_unchanged():
    game = Game(seed=42)
    assert game.coop is False
    assert game.player.name == "Hero"
    assert "coop" not in game.to_save_data()
    game.wait()
    assert game.turn_count == 1
    # Arrows still move solo (classic bindings).
    game2 = Game(seed=42)
    start = game2.player.position
    handle_key(pygame.K_RIGHT, game2)
    assert game2.player.position == (start[0] + 1, start[1])


def test_coop_spawns_beside_p1_same_floor_as_solo():
    solo = Game(seed=42)
    game = coop_game()
    assert [hero.name for hero in game.heroes] == ["P1", "P2"]
    assert game.heroes[0].position == solo.player.position
    assert game.heroes[1].position != game.heroes[0].position
    # Generation is player-count independent.
    assert game.grid == solo.grid
    assert [e.position for e in game.enemies] == [
        e.position for e in solo.enemies
    ]
    assert [i.position for i in game.items] == [
        i.position for i in solo.items
    ]
    assert game.active_label == "P1"
    assert game.player is game.heroes[0]


def test_alternating_turns_enemies_act_once_per_round():
    game = coop_game()
    enemy = game.enemies[0]
    enemy.position = (game.heroes[0].position[0] + 3, game.heroes[0].position[1])
    start = enemy.position
    game.wait()  # P1
    assert game.active_label == "P2"
    assert game.turn_count == 0
    assert enemy.position == start  # foes have not acted yet
    game.wait()  # P2, then foes
    assert game.active_label == "P1"
    assert game.turn_count == 1
    assert enemy.position != start  # hunted one step closer


def test_input_split_wasd_p1_arrows_numpad_p2():
    game = coop_game()
    p1_start = game.heroes[0].position
    handle_key(pygame.K_RIGHT, game)  # arrow on P1 turn: ignored
    assert game.heroes[0].position == p1_start
    assert game.active_label == "P1"
    handle_key(pygame.K_d, game)  # WASD moves P1
    assert game.heroes[0].position == (p1_start[0] + 1, p1_start[1])
    assert game.active_label == "P2"
    p2_start = game.heroes[1].position
    handle_key(pygame.K_w, game)  # letter move on P2 turn: ignored
    assert game.heroes[1].position == p2_start
    assert game.active_label == "P2"
    handle_key(pygame.K_KP6, game)  # numpad moves P2 (into P1 tile ok)
    assert game.active_label == "P1"
    assert game.turn_count == 1
    # P2 wait/heal keys.
    handle_key(pygame.K_SPACE, game)
    game.heroes[1].hp = 10
    handle_key(pygame.K_KP1, game)  # P2 drinks own potion
    assert game.heroes[1].hp == 25
    assert game.inventories[1]["health_potion"] == 0
    assert game.inventories[0]["health_potion"] == 1


def test_separate_inventories_and_classes():
    game = coop_game(hero_class="wanderer", hero_class_2="warden")
    assert game.heroes[1].max_hp == 46
    assert game.inventories[1]["arrows"] == 8
    game.wait()
    assert game.hero_class == "warden"
    assert game.inventory is game.inventories[1]
    game.wait()
    assert game.hero_class == "wanderer"


def test_menu_toggle_and_p2_class_keys():
    menu = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_h, menu)
    assert menu.coop is True
    assert any("Co-op ON" in line for line in menu.difficulty_menu_lines())
    handle_key(pygame.K_9, menu)  # P2 pyromancer
    assert menu.hero_classes == ["wanderer", "pyromancer"]
    handle_key(pygame.K_5, menu)  # P1 warden
    assert menu.hero_classes == ["warden", "pyromancer"]
    handle_key(pygame.K_h, menu)
    assert menu.coop is False


def test_one_fallen_partner_fights_on_both_must_die():
    game = coop_game()
    game.heroes[0].hp = 1
    # Enemy beside P1 kills them in the enemy phase.
    foe = game.enemies[0]
    foe.position = (game.heroes[0].position[0] + 1, game.heroes[0].position[1])
    foe.attack = 50
    for other in game.enemies[1:]:
        other.position = (1, 1)
    game.wait()  # P1
    game.wait()  # P2, then foes kill P1
    assert not game.heroes[0].is_alive
    assert game.party_defeated is False
    assert game.active_label == "P2"  # P1 skipped, P2 opens rounds
    assert any("P1 has fallen" in line for line in game.log)
    assert not any("Both heroes have fallen" in line for line in game.log)
    # Solo-speed rounds now: one action, foes act, still P2.
    turns = game.turn_count
    game.wait()
    assert game.active_label == "P2"
    assert game.turn_count == turns + 1
    # Kill P2 too: only now defeat + banner.
    game.heroes[1].hp = 1
    foe.position = (game.heroes[1].position[0] + 1, game.heroes[1].position[1])
    game.wait()
    assert game.party_defeated is True
    assert game.death_banner_lines()[0] == "Both heroes have fallen"
    assert "hotseat co-op" in game.share_summary_line()


def test_descend_brings_partner_and_revives_fallen():
    game = coop_game()
    game.heroes[1].hp = 0
    game.heroes[0].hp = 20
    game.heroes[0].position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.heroes[1].is_alive
    assert game.heroes[1].hp == revive_hp(game.heroes[1].max_hp)
    assert any("P2 revives" in line for line in game.log)
    # Descender was P1, so P2 acts first on the new floor.
    assert game.active_label == "P2"
    assert game.heroes[0].position == game.rooms[0].center
    assert game.heroes[1].position != game.heroes[0].position


def test_p2_can_descend_and_round_completes():
    game = coop_game()
    game.wait()  # to P2
    game.heroes[1].position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.active_label == "P1"
    assert game.turn_count == 1


def test_enemies_hunt_nearest_hero_and_telegraph_retargets():
    game = coop_game()
    archer = next(e for e in game.enemies if e.ranged_range) \
        if any(e.ranged_range for e in game.enemies) else game.enemies[0]
    archer.ranged_range = 6
    archer.ranged_attack = 5
    # P2 much closer to the archer than P1, same row, clear sight.
    game.heroes[0].position = (2, 2)
    game.heroes[1].position = (10, 10)
    archer.position = (13, 10)
    for other in game.enemies:
        if other is not archer:
            other.position = (1, 1)
            other.hp = 0
    game.grid = [[0] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    game._update_fov()
    game.wait()
    game.wait()  # enemy phase: aims at P2
    assert archer.aiming is True
    assert archer.aiming_at == 1
    assert any("takes aim at P2" in line for line in game.log)
    hp = game.heroes[1].hp
    game.wait()
    game.wait()  # fires at P2
    assert game.heroes[1].hp < hp
    assert game.heroes[0].hp == game.heroes[0].max_hp


def test_save_load_round_trip_and_old_solo_save():
    game = coop_game(hero_class_2="warden")
    game.wait()  # P2 to move
    game.heroes[1].hp = 17
    game.inventories[0]["arrows"] = 3
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.coop is True
    assert loaded.active_label == "P2"
    assert [hero.hp for hero in loaded.heroes] == [40, 17]
    assert loaded.hero_classes == ["wanderer", "warden"]
    assert loaded.inventories[0]["arrows"] == 3
    assert loaded.inventory is loaded.inventories[1]
    # Corrupt coop fields are rejected, not silently soloed.
    bad = copy.deepcopy(game.to_save_data())
    bad["active_player"] = 5
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(game.to_save_data())
    bad["heroes"] = bad["heroes"][:1]
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    # A classic solo save still loads solo.
    solo = Game(seed=7)
    loaded_solo = Game.from_save_data(copy.deepcopy(solo.to_save_data()))
    assert loaded_solo.coop is False
    assert loaded_solo.player.name == "Hero"


def test_hud_help_minimap_name_both_heroes():
    game = coop_game()
    game.wait()
    header = game.hud_lines()[0]
    assert header.startswith("P2 to move")
    assert "P1 HP 40/40" in header and "P2 HP 40/40" in header
    assert any("arrows/numpad" in line for line in game.help_lines())
    markers = game.minimap_markers()
    assert markers["hero"] == game.heroes[1].position
    assert markers["partner"] == game.heroes[0].position
    large = coop_game(large_text=True)
    # Merged HUD is the clean 3-line layout at both text sizes
    # (the branch's 6-line large-text HUD was superseded).
    assert len(large.hud_lines()) == 3
    assert large.hud_lines()[0].startswith("P1 to move")


def test_cli_flags():
    args = parse_cli_args(["--coop", "--class2", "warden"])
    assert args.coop is True
    assert args.hero_class_2 == "warden"
    assert parse_cli_args(["--players", "2"]).players == 2
    assert parse_cli_args([]).coop is False


def test_draw_both_heroes_both_renderers():
    pygame.init()
    pygame.display.set_mode((10, 10))
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            game = coop_game(palette=palette)
            game.heroes[1].hp = 0  # fallen marker path
            draw(screen, game, font, renderer=renderer, now_ms=1000)
            game2 = coop_game(palette=palette, large_text=True)
            draw(screen, game2, font, renderer=renderer, now_ms=1000)
