"""Hero abilities: dash + whirlwind, cooldowns, i-frames, save."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.abilities import (
    ABILITIES,
    adjacent_tiles,
    cooldown_remaining,
    dash_tiles,
    ready_turn_for_use,
    validate_ready_turns,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.doors import LockedDoor
from aetherfall.core.glide import glide_visual_position
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, WALL, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status
from aetherfall.core.traps import Trap
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
)
from aetherfall.main import Game, handle_key, load_item_templates, status_template


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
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


def enemy(position, name="Goblin", hp=30, attack=4, defense=0, **kwargs):
    return Fighter(
        name=name, hp=hp, max_hp=hp, attack=attack, defense=defense,
        speed=10, position=position, key="goblin", **kwargs,
    )


# -- core arithmetic -------------------------------------------------------


def test_cooldown_math_waits_exactly_the_cooldown():
    # Used on turn 10 with cooldown 5: ready again on turn 16, so
    # the hero waits through 5 actions and the count reads 5 first.
    ready = {"dash": ready_turn_for_use("dash", 10)}
    assert ready["dash"] == 16
    assert cooldown_remaining(ready, "dash", 11) == 5
    assert cooldown_remaining(ready, "dash", 15) == 1
    assert cooldown_remaining(ready, "dash", 16) == 0
    # Never used / pre-ability save: ready.
    assert cooldown_remaining({}, "whirlwind", 99) == 0
    assert ABILITIES["whirlwind"].cooldown > ABILITIES["dash"].cooldown


def test_dash_tiles_cardinal_only_and_adjacent_reading_order():
    assert dash_tiles((5, 5), 1, 0) == ((6, 5), (7, 5))
    assert dash_tiles((5, 5), 0, -1) == ((5, 4), (5, 3))
    with pytest.raises(ValueError):
        dash_tiles((5, 5), 1, 1)
    with pytest.raises(ValueError):
        dash_tiles((5, 5), 0, 0)
    tiles = adjacent_tiles((5, 5))
    assert len(tiles) == 8 and tiles == tuple(sorted(tiles, key=lambda t: (t[1], t[0])))


def test_validate_ready_turns():
    assert validate_ready_turns(None) == {}
    assert validate_ready_turns({"dash": 3}) == {"dash": 3}
    for bad in ({"fly": 1}, {"dash": -1}, {"dash": True}, {"dash": "3"}):
        with pytest.raises(ValueError):
            validate_ready_turns(bad)
    with pytest.raises(TypeError):
        validate_ready_turns([("dash", 3)])


def test_class_flavored_names_same_mechanics():
    expected = {
        "wanderer": ("Road Dash", "Trail Whirl"),
        "warden": ("Bulwark Rush", "Warden Sweep"),
        "pyromancer": ("Ember Step", "Cinder Cyclone"),
    }
    for hero_class, (dash_name, whirl_name) in expected.items():
        game = open_game(hero_class=hero_class)
        assert game.ability_name("dash") == dash_name
        assert game.ability_name("whirlwind") == whirl_name
        assert dash_name in game.ability_text()
        assert whirl_name in " ".join(game.help_lines())
        assert dash_name in " ".join(game.inventory_lines())


# -- dash ------------------------------------------------------------------


def test_dash_moves_two_tiles_costs_turn_starts_cooldown():
    game = open_game()
    assert game.begin_dash() and game.dash_mode
    assert game.turn_count == 0  # aiming is free
    assert game.dash(1, 0)
    assert game.player.position == (7, 5)
    assert game.turn_count == 1
    assert not game.dash_mode
    assert game.ability_cooldown("dash") == 5
    assert "O Road Dash [#####]5" in game.ability_text()
    # The HUD status row is compact: label + exact turns left.
    assert any("Dash 5" in line for line in game.hud_lines())


def test_dash_cooldown_counts_down_and_blocks_until_ready():
    game = open_game()
    game.dash(1, 0)
    assert not game.begin_dash()  # cooling: no aiming, no turn
    assert not game.dash_mode and game.turn_count == 1
    assert "cooling down (5 turns [#####])" in game.log[-1]
    for expected in (4, 3, 2, 1, 0):
        game.wait()
        assert game.ability_cooldown("dash") == expected
    assert game.dash(-1, 0)
    assert game.player.position == (5, 5)


def test_dash_leaps_intermediate_enemy_trap_and_item():
    game = open_game()
    leapt = enemy((6, 5), name="Leapt")
    game.enemies = [leapt]
    game.traps = [Trap(key="spikes", name="Spike Trap",
                       position=(6, 5), damage=9)]
    template = load_item_templates()["arrows"]
    game.items = [item_from_template("arrows", template, (6, 5))]
    arrows = game.arrow_count()
    assert game.dash(1, 0)
    assert game.player.position == (7, 5)
    assert not game.traps[0].triggered  # leapt, not stepped on
    assert game.arrow_count() == arrows  # not picked up mid-leap
    assert leapt.hp == 30


def test_dash_landing_resolves_trap_and_pickup():
    game = open_game()
    game.traps = [Trap(key="spikes", name="Spike Trap",
                       position=(7, 5), damage=3)]
    template = load_item_templates()["arrows"]
    game.items = [item_from_template("arrows", template, (7, 5))]
    hp, arrows = game.player.hp, game.arrow_count()
    assert game.dash(1, 0)
    assert game.traps[0].triggered
    assert game.player.hp == hp - 3
    assert game.arrow_count() > arrows


@pytest.mark.parametrize("setup", ["wall", "enemy", "door"])
def test_blocked_dash_is_free_and_keeps_aiming(setup):
    game = open_game()
    if setup == "wall":
        game.grid[5][7] = WALL
    elif setup == "enemy":
        game.enemies = [enemy((7, 5), name="Blocker")]
    else:
        game.doors = [LockedDoor(position=(6, 5), alcove=(7, 5))]
        game.grid[5][6] = WALL
    assert game.begin_dash()
    assert not game.dash(1, 0)
    assert game.player.position == (5, 5)
    assert game.turn_count == 0
    assert game.ability_cooldown("dash") == 0
    assert game.dash_mode  # pick another direction
    assert game.dash(0, 1)
    assert game.player.position == (5, 7)


def test_dash_cancel_and_stray_keys_are_free():
    game = open_game()
    handle_key(pygame.K_o, game)
    assert game.dash_mode
    handle_key(pygame.K_SPACE, game)  # swallowed while aiming
    assert game.dash_mode and game.turn_count == 0
    handle_key(pygame.K_ESCAPE, game)
    assert not game.dash_mode and game.turn_count == 0
    handle_key(pygame.K_o, game)
    handle_key(pygame.K_RIGHT, game)
    assert game.player.position == (7, 5) and game.turn_count == 1


def test_dash_i_frames_make_telegraphed_shot_miss():
    game = open_game()
    archer = enemy((10, 5), name="Archer", ranged_range=6,
                   ranged_attack=9)
    archer.aiming = True
    game.enemies = [archer]
    hp = game.player.hp
    assert game.dash(1, 0)  # still in line of sight and range
    assert game.player.hp == hp
    assert not archer.aiming  # the shot was spent
    assert any("whistles past your dash" in m for m in game.log)
    # Control: waiting in the same spot takes the shot.
    control = open_game()
    archer2 = enemy((10, 5), name="Archer", ranged_range=6,
                    ranged_attack=9)
    archer2.aiming = True
    control.enemies = [archer2]
    control.wait()
    assert control.player.hp < hp


def test_dash_i_frames_make_armed_dart_miss():
    game = open_game()
    game.traps = [Trap(key="dart", name="Dart Trap", position=(9, 5),
                       damage=6, effect="dart", range=4,
                       armed=True, armed_at_turn=-1)]
    hp = game.player.hp
    assert game.dash(1, 0)  # lands on the dart's row, in range
    assert game.player.hp == hp
    assert not game.traps[0].armed
    assert any("whistles past your dash" in m for m in game.log)


def test_dash_i_frames_do_not_stop_melee():
    game = open_game()
    game.enemies = [enemy((8, 5), name="Brute", attack=5)]
    hp = game.player.hp
    assert game.dash(1, 0)  # lands beside the brute
    assert game.player.hp == hp - (5 - game.player.effective_defense)


def test_dash_while_stunned_loses_the_action():
    game = open_game()
    apply_status(game.player, status_template("stun"))
    assert not game.begin_dash()  # warns, does not waste recovery
    assert game.turn_count == 0 and not game.dash_mode
    assert not game.dash(1, 0)  # the attempt is the lost action
    assert game.player.position == (5, 5)
    assert game.turn_count == 1
    assert game.ability_cooldown("dash") == 0


def test_dash_reduced_motion_is_instant():
    game = open_game(reduced_motion=True)
    assert game.dash(1, 0)
    assert game.player.position == (7, 5)
    # The glide collapses to the destination under reduced motion.
    assert glide_visual_position(
        (5.0, 5.0), (7, 5), 0, 1, duration_ms=240, reduced_motion=True
    ) == (7.0, 5.0)


# -- whirlwind ---------------------------------------------------------------


def test_whirlwind_hits_all_adjacent_including_diagonals():
    game = open_game()
    game.companion_enabled = False  # exact damage math: no sprite zaps
    foes = [enemy((5, 4), name="North"), enemy((6, 6), name="Diag"),
            enemy((4, 5), name="West"), enemy((8, 5), name="Far")]
    game.enemies = foes
    assert game.whirlwind()
    damage = game.player.effective_attack  # defense 0
    assert [foe.hp for foe in foes] == [30 - damage] * 3 + [30]
    assert game.turn_count == 1
    assert game.ability_cooldown("whirlwind") == 8
    # Reading order: North (row 4) before West (row 5) before Diag.
    hits = [m for m in game.log if "strikes" in m]
    assert [m.split()[2] for m in hits] == ["North", "West", "Diag"]


def test_whirlwind_no_adjacent_is_free():
    game = open_game()
    game.enemies = [enemy((8, 5))]
    assert not game.whirlwind()
    assert game.turn_count == 0
    assert game.ability_cooldown("whirlwind") == 0
    assert "only air" in game.log[-1]


def test_whirlwind_cooldown_blocks_reuse():
    game = open_game()
    game.enemies = [enemy((6, 5), hp=100)]
    assert game.whirlwind()
    hp = game.enemies[0].hp
    assert not game.whirlwind()
    assert game.enemies[0].hp == hp and game.turn_count == 1
    assert "cooling down (8 turns" in game.log[-1]
    for _ in range(8):
        game.wait()
    assert game.ability_cooldown("whirlwind") == 0


def test_whirlwind_kills_count_and_boss_defeat_checked():
    game = open_game()
    game.enemies = [enemy((6, 5), name="Weak", hp=1),
                    enemy((4, 4), name="Weak2", hp=1)]
    assert game.whirlwind()
    assert game.enemies_defeated == 2


# -- keys, HUD, save ---------------------------------------------------------


def test_ability_keys_default_and_remappable():
    assert DEFAULT_KEYBINDINGS["dash"] == (pygame.K_o,)
    assert DEFAULT_KEYBINDINGS["whirlwind"] == (pygame.K_SEMICOLON,)
    bindings, errors = apply_keybinding_overrides(
        {"dash": "y", "whirlwind": "z"}

    )
    assert errors == []
    game = open_game(keybindings=bindings)
    game.enemies = [enemy((6, 5))]
    handle_key(pygame.K_z, game)
    assert game.ability_cooldown("whirlwind") == 8
    handle_key(pygame.K_y, game)
    assert game.dash_mode
    # Duplicates against the defaults are rejected as usual.
    _bindings, errors = apply_keybinding_overrides({"shoot": "o"})
    assert errors and "dash" in errors[0]


def test_ability_keys_do_nothing_on_menu():
    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_o, game)
    handle_key(pygame.K_SEMICOLON, game)
    assert game.choosing_difficulty and not game.dash_mode
    assert game.turn_count == 0


def test_hud_pips_normal_and_large_text():
    game = open_game()
    game.dash(1, 0)
    assert any("Dash 5 / Whirl ready" in line for line in game.hud_lines())
    large = open_game(large_text=True)
    large.dash(1, 0)
    large.smoke_turns = 2  # effects active: compact names
    assert any("Dash 5" in line for line in large.hud_lines())
    assert any("SMOKE (2 turns [##])" in line for line in large.hud_lines())


def test_save_roundtrip_and_old_save_defaults():
    game = open_game()
    game.dash(1, 0)
    game.enemies = [enemy((8, 5))]
    game.whirlwind()
    data = game.to_save_data()
    assert data["ability_ready_turn"] == {"dash": 6, "whirlwind": 10}
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.ability_ready_turn == {"dash": 6, "whirlwind": 10}
    assert loaded.ability_cooldown("dash") == game.ability_cooldown("dash")
    assert not loaded.dash_mode
    # Pre-ability save: field absent, both ready.
    old = copy.deepcopy(data)
    del old["ability_ready_turn"]
    loaded_old = Game.from_save_data(old)
    assert loaded_old.ability_cooldown("dash") == 0
    assert loaded_old.ability_cooldown("whirlwind") == 0


@pytest.mark.parametrize(
    "bad", [{"fly": 1}, {"dash": -1}, {"dash": True}, "soon"]
)
def test_corrupt_ability_save_rejected(bad):
    game = open_game()
    data = game.to_save_data()
    data["ability_ready_turn"] = bad
    with pytest.raises(SaveError, match="ability_ready_turn"):
        Game.from_save_data(data)


def test_cooldown_ticks_on_descend_and_determinism():
    game = open_game()
    game.dash(1, 0)
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.ability_cooldown("dash") == 4  # descend spent a turn

    def scripted():
        run = open_game()
        run.enemies = [enemy((6, 5)), enemy((5, 4))]
        run.whirlwind()
        run.dash(0, 1)
        run.wait()
        return run.player.position, run.player.hp, list(run.log)

    assert scripted() == scripted()
