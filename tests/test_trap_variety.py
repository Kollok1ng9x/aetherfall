"""Trap variety: dart (telegraphed), alarm (aggro), teleport."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.i18n import translate as ui_text
from aetherfall.core.map_gen import FLOOR, WALL, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.traps import dart_threatens, place_traps
from aetherfall.main import Game, draw, load_trap_templates


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 24 for _ in range(14)]
    game.rooms = [Room(x=1, y=1, width=22, height=12)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.shrines = []
    game.doors = []
    game.stairs = (22, 12)
    game.explored = set()
    game._update_fov()
    return game


def make_trap(key, position=(6, 5)):
    template = load_trap_templates()[key]
    from aetherfall.core.traps import trap_from_template

    return trap_from_template(key, template, position)


def enemy(position, **kw):
    return Fighter(
        name="Goblin", hp=10, max_hp=10, attack=3, defense=0, speed=5,
        position=position, **kw,
    )


# -- placement gating / weights ------------------------------------------


@pytest.mark.parametrize(
    ("level", "allowed"),
    [
        (1, {"spike_trap", "snare_trap"}),
        (2, {"spike_trap", "snare_trap", "dart_trap"}),
        (3, {"spike_trap", "snare_trap", "dart_trap", "alarm_trap"}),
    ],
)
def test_new_traps_are_level_gated(level, allowed):
    grid = [[FLOOR] * 30 for _ in range(20)]
    rooms = [Room(0, 0, 5, 5), Room(6, 0, 23, 19)]
    for seed in range(20):
        traps = place_traps(
            grid, rooms, load_trap_templates(),
            seed=seed, level=level, occupied=set(),
        )
        assert {t.key for t in traps} <= allowed


def test_deep_floors_can_place_every_kind_and_stay_deterministic():
    grid = [[FLOOR] * 30 for _ in range(20)]
    rooms = [Room(0, 0, 5, 5), Room(6, 0, 23, 19)]
    seen = set()
    for seed in range(60):
        traps = place_traps(
            grid, rooms, load_trap_templates(),
            seed=seed, level=10, occupied=set(),
        )
        again = place_traps(
            grid, rooms, load_trap_templates(),
            seed=seed, level=10, occupied=set(),
        )
        assert [(t.key, t.position) for t in traps] == [
            (t.key, t.position) for t in again
        ]
        seen.update(t.key for t in traps)
    assert seen == {
        "spike_trap", "snare_trap", "dart_trap",
        "alarm_trap", "teleport_trap",
    }


# -- dart trap ------------------------------------------------------------


def test_dart_arms_without_damage_then_hits_if_hero_stays():
    game = open_game()
    game.traps = [make_trap("dart_trap")]
    hp = game.player.hp
    game.player_move(1, 0)  # step on it: click, no damage yet
    assert game.player.hp == hp
    assert game.traps[0].armed and game.traps[0].revealed
    assert any("off the line" in line for line in game.log)
    game.wait()  # staying on the line: dart fires
    assert game.player.hp == hp - 4
    assert not game.traps[0].armed
    game.wait()  # spent: no second shot
    assert game.player.hp == hp - 4


def test_dart_misses_when_hero_moves_off_the_line():
    game = open_game()
    game.traps = [make_trap("dart_trap")]
    hp = game.player.hp
    game.player_move(1, 0)
    game.player_move(0, 1)  # step down off the row
    assert game.player.hp == hp
    assert any("whistles past" in line for line in game.log)


def test_dart_still_hits_along_the_row_within_range():
    game = open_game()
    game.traps = [make_trap("dart_trap")]
    hp = game.player.hp
    game.player_move(1, 0)
    game.player_move(1, 0)  # still in the row, range 4
    assert game.player.hp == hp - 4


def test_dart_threatens_rules():
    game = open_game()
    trap = make_trap("dart_trap", (6, 5))
    assert dart_threatens(trap, (6, 5), game.grid)  # on it
    assert dart_threatens(trap, (10, 5), game.grid)  # range edge
    assert not dart_threatens(trap, (11, 5), game.grid)  # out of range
    assert not dart_threatens(trap, (6, 6), game.grid)  # column is safe
    game.grid[5][8] = WALL
    assert not dart_threatens(trap, (10, 5), game.grid)  # wall blocks


def test_revealed_dart_is_spotted_like_other_traps():
    game = open_game()
    game.traps = [make_trap("dart_trap")]
    game._update_fov()
    game._spot_traps()
    assert game.traps[0].revealed
    # Hidden traps never appear on the minimap; revealed ones do.
    game.explored.add((6, 5))
    assert ((6, 5), False) in game.minimap_markers()["traps"]


# -- alarm trap -----------------------------------------------------------


def test_alarm_alerts_nearby_non_boss_enemies_only():
    game = open_game()
    near = enemy((14, 5))  # beyond aggro range 12 from hero after step
    far = enemy((23, 13))
    boss = enemy((8, 5), is_boss=True)
    game.enemies = [near, far, boss]
    game.traps = [make_trap("alarm_trap")]
    game.player_move(1, 0)
    assert near.alerted_turns > 0
    assert far.alerted_turns == 0
    assert boss.alerted_turns == 0
    assert any("alerted to you" in line for line in game.log)


def test_alerted_enemy_hunts_beyond_aggro_range_then_expires():
    game = open_game()
    hunter = enemy((20, 5))  # 15 from hero: normally idle
    game.enemies = [hunter]
    game.wait()
    assert hunter.position == (20, 5)
    hunter.alerted_turns = 2
    game.wait()
    assert hunter.position[0] < 20  # moved toward hero
    game.wait()
    game.wait()  # alert expired (2 turns), back to idle if far
    if abs(hunter.position[0] - game.player.position[0]) > 12:
        before = hunter.position
        game.wait()
        assert hunter.position == before


def test_alarm_with_nothing_nearby_is_harmless():
    game = open_game()
    game.traps = [make_trap("alarm_trap")]
    hp = game.player.hp
    game.player_move(1, 0)
    assert game.player.hp == hp
    assert any("nothing nearby hears" in line for line in game.log)


def test_alarm_radius_boundary_is_exact_and_deals_no_damage():
    game = open_game()
    at_edge = enemy((16, 5))  # Chebyshev 10 from the trap: the radius
    diagonal_edge = enemy((16, 13))  # Chebyshev 10 diagonally
    just_outside = enemy((17, 5))  # Chebyshev 11: out of earshot
    game.enemies = [at_edge, diagonal_edge, just_outside]
    game.traps = [make_trap("alarm_trap")]
    hp = game.player.hp
    game.player_move(1, 0)
    assert at_edge.alerted_turns > 0
    assert diagonal_edge.alerted_turns > 0
    assert just_outside.alerted_turns == 0
    # The bell itself never hurts the hero who springs it.
    assert game.player.hp == hp
    assert any("2 enemies are alerted" in line for line in game.log)


def test_alarm_sound_travels_through_walls():
    game = open_game()
    for y in range(14):
        game.grid[y][10] = WALL  # a solid wall between trap and enemy
    behind_wall = enemy((16, 5))
    game.enemies = [behind_wall]
    game.traps = [make_trap("alarm_trap")]
    game.player_move(1, 0)
    # No line of sight at all, but sound carries: still alerted.
    assert behind_wall.alerted_turns > 0


def test_alarm_ignores_dead_enemies():
    game = open_game()
    corpse = enemy((10, 5))
    corpse.hp = 0
    game.enemies = [corpse]
    game.traps = [make_trap("alarm_trap")]
    game.player_move(1, 0)
    assert corpse.alerted_turns == 0
    assert any("nothing nearby hears" in line for line in game.log)


def test_alarm_is_one_shot():
    game = open_game()
    hunter = enemy((20, 5))
    game.enemies = [hunter]
    game.traps = [make_trap("alarm_trap")]
    game.player_move(1, 0)  # spring it
    assert game.traps[0].triggered
    hunter.alerted_turns = 0  # pretend the alert already wore off
    game.player_move(-1, 0)  # step off
    game.player_move(1, 0)  # step on the spent trap again
    assert hunter.alerted_turns == 0
    bells = [line for line in game.log if "bell rings out" in line]
    assert len(bells) == 1


def test_revealed_alarm_is_spotted_like_other_traps():
    game = open_game()
    game.traps = [make_trap("alarm_trap")]
    game.explored.add((6, 5))
    # Hidden traps never appear on the minimap, even when explored.
    assert game.minimap_markers()["traps"] == []
    game._update_fov()
    game._spot_traps()
    assert game.traps[0].revealed
    assert ((6, 5), False) in game.minimap_markers()["traps"]


def test_triggered_alarm_trap_stays_spent_after_save_load():
    game = Game(seed=42)
    game.traps = [make_trap("alarm_trap", game.traps[0].position)]
    game.traps[0].revealed = True
    game.traps[0].triggered = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.traps == game.traps
    assert loaded.traps[0].triggered and loaded.traps[0].revealed
    log_lines = len(loaded.log)
    loaded._trigger_trap(loaded.traps[0])  # spent: a no-op
    assert len(loaded.log) == log_lines


def test_alarm_log_lines_translated_in_all_languages():
    for lang in ("pt", "es"):
        line = ui_text(
            "trap.alarm.many", lang,
            name="Alarm Trap", count=3, duration=6,
        )
        assert "3" in line and "6" in line
        assert "bell rings out" not in line  # genuinely translated
        quiet = ui_text("trap.alarm.none", lang, name="Alarm Trap")
        assert "nothing nearby hears" not in quiet
    game = open_game()
    game.lang = "es"
    game.traps = [make_trap("alarm_trap")]
    game.player_move(1, 0)
    assert any("campana" in line for line in game.log)


# -- teleport trap --------------------------------------------------------


def test_teleport_moves_hero_to_safe_tile_deterministically():
    results = []
    for _ in range(2):
        game = open_game()
        game.enemies = [enemy((10, 10))]
        game.traps = [make_trap("teleport_trap")]
        hp = game.player.hp
        game.player_move(1, 0)
        assert game.player.hp == hp
        assert game.player.position != (6, 5)
        assert game.player.position != game.stairs
        assert game.player.position != (10, 10)
        results.append(game.player.position)
    assert results[0] == results[1]


def test_teleport_never_lands_on_traps_items_or_shrines():
    for seed in range(10):
        game = open_game()
        game.seed = seed
        game.traps = [
            make_trap("teleport_trap"),
            make_trap("spike_trap", (7, 5)),
            make_trap("alarm_trap", (8, 5)),
        ]
        game.player_move(1, 0)
        assert game.player.position not in {(6, 5), (7, 5), (8, 5)}


# -- save / load ----------------------------------------------------------


def test_save_load_preserves_new_trap_state_and_alert():
    game = Game(seed=42)
    game.traps = [
        make_trap("dart_trap", game.traps[0].position),
        make_trap("alarm_trap", game.traps[1].position),
    ]
    game.traps[0].revealed = True
    game.traps[0].triggered = True
    game.traps[0].armed = True
    game.traps[0].armed_at_turn = 3
    if game.enemies:
        game.enemies[0].alerted_turns = 4
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.traps == game.traps
    if game.enemies:
        assert loaded.enemies[0].alerted_turns == 4


def test_old_save_without_new_fields_loads():
    game = Game(seed=42)
    data = copy.deepcopy(game.to_save_data())
    for trap in data["traps"]:
        for field in ("effect", "range", "radius", "duration",
                      "armed", "armed_at_turn"):
            trap.pop(field, None)
    for foe in data.get("enemies", []):
        foe.pop("alerted_turns", None)
    loaded = Game.from_save_data(data)
    assert all(t.effect == "" and not t.armed for t in loaded.traps)


def test_unknown_trap_effect_in_save_is_rejected():
    data = copy.deepcopy(Game(seed=42).to_save_data())
    data["traps"][0]["effect"] = "lava"
    with pytest.raises(SaveError):
        Game.from_save_data(data)


# -- rendering ------------------------------------------------------------


def test_new_traps_draw_in_both_renderers_and_palettes():
    game = open_game()
    game.traps = [
        make_trap("dart_trap", (6, 5)),
        make_trap("alarm_trap", (7, 5)),
        make_trap("teleport_trap", (8, 5)),
    ]
    for trap in game.traps:
        trap.revealed = True
    game.traps[0].armed = True
    game.explored |= {(6, 5), (7, 5), (8, 5)}
    game._update_fov()
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            game.renderer = renderer
            game.palette = palette
            screen = pygame.Surface((1200, 900))
            draw(screen, game, pygame.font.Font(None, 20))


def test_trap_templates_fallback_matches_data_keys():
    templates = load_trap_templates()
    assert set(templates) == {
        "spike_trap", "snare_trap", "dart_trap",
        "alarm_trap", "teleport_trap",
    }
    glyphs = [t["glyph"] for t in templates.values()]
    assert len(set(glyphs)) == len(glyphs)
