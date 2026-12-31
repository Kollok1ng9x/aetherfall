"""Trap disarming: the disarm action (default -), its chance rule,
turn cost, XP, failure springing the trap, saves, and remapping."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.i18n import translate as ui_text
from aetherfall.core.leveling import xp_for_kill
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.replay import REPLAY_ACTIONS
from aetherfall.core.status import is_stunned
from aetherfall.core.traps import (
    DISARM_STREAM_OFFSET,
    DISARM_XP,
    Trap,
    disarm_chance,
    disarmable_traps,
)
from aetherfall.keybindings import (
    ACTIONS,
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
)
from aetherfall.main import Game, draw, handle_key
from aetherfall.sprites import draw_trap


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


def spike(position=(6, 5), **kw):
    return Trap(key="spike_trap", name="Spike Trap", position=position,
                damage=6, glyph="^", **kw)


def snare(position=(6, 5), **kw):
    return Trap(key="snare_trap", name="Snare Trap", position=position,
                status_key="stun", glyph="o", **kw)


def predicted_roll(game, trap):
    """The disarm roll for the game's current state, replicated
    from the documented stream (level seed + stream offset + turn
    + tile) so tests can pick the outcome they exercise."""
    rng = random.Random(
        game._level_seed()
        + DISARM_STREAM_OFFSET
        + game.turn_count * 131
        + trap.position[0] * 17
        + trap.position[1]
    )
    return rng.random()


def rig_roll(game, trap, *, succeed):
    """Advance the turn counter until the next disarm attempt on
    ``trap`` lands on the wanted side of the chance rule."""
    chance = disarm_chance(game.hero_level)
    for _ in range(10_000):
        if (predicted_roll(game, trap) < chance) == succeed:
            return
        game.turn_count += 1
    raise AssertionError("no turn count produces the wanted roll")


# -- the chance rule -------------------------------------------------------


def test_disarm_chance_rule_math():
    assert disarm_chance(1) == pytest.approx(0.60)
    assert disarm_chance(2) == pytest.approx(0.63)
    assert disarm_chance(6) == pytest.approx(0.75)
    assert disarm_chance(11) == pytest.approx(0.90)
    # The cap binds from level 13 on and never reaches certainty.
    assert disarm_chance(13) == pytest.approx(0.95)
    assert disarm_chance(99) == pytest.approx(0.95)
    # Levels below 1 (corrupt state) still get the base chance.
    assert disarm_chance(0) == pytest.approx(0.60)


def test_disarm_xp_is_half_a_tier_one_kill():
    assert DISARM_XP == 5
    assert DISARM_XP * 2 == xp_for_kill(1)


# -- which traps can be attempted ------------------------------------------


def test_disarmable_traps_filters_and_orders():
    hero = (5, 5)
    near = spike((6, 5), revealed=True)
    diagonal = spike((4, 4), revealed=True)
    hidden = spike((5, 6))
    spent = spike((5, 4), revealed=True, triggered=True)
    far = spike((9, 5), revealed=True)
    traps = [near, diagonal, hidden, spent, far]
    # Reading order: the diagonal (row 4) sorts before the
    # same-row neighbour; hidden, spent, and far traps never list.
    assert disarmable_traps(traps, hero) == [diagonal, near]
    assert disarmable_traps([], hero) == []


def test_no_trap_beside_is_a_free_noop():
    game = open_game()
    turns = game.turn_count
    game.disarm_trap()
    assert game.turn_count == turns
    assert any("No spotted trap beside you" in line for line in game.log)


def test_hidden_trap_cannot_be_disarmed_blind():
    game = open_game()
    trap = spike()  # revealed=False
    game.traps = [trap]
    turns = game.turn_count
    game.disarm_trap()
    assert game.turn_count == turns
    assert not trap.triggered and not trap.disarmed
    assert any("No spotted trap beside you" in line for line in game.log)


def test_revealed_but_distant_trap_cannot_be_disarmed():
    game = open_game()
    trap = spike((10, 5), revealed=True)
    game.traps = [trap]
    turns = game.turn_count
    game.disarm_trap()
    assert game.turn_count == turns
    assert not trap.triggered and not trap.disarmed


# -- success and failure -----------------------------------------------------


def test_successful_disarm_spends_trap_and_pays_xp():
    game = open_game()
    trap = spike(revealed=True)
    game.traps = [trap]
    rig_roll(game, trap, succeed=True)
    hp, xp, turns = game.player.hp, game.hero_xp, game.turn_count
    game.disarm_trap()
    assert trap.disarmed and trap.triggered
    assert game.player.hp == hp  # the trap never fired
    assert game.hero_xp == xp + DISARM_XP
    assert game.turn_count == turns + 1  # the attempt cost a turn
    assert any(
        "You carefully disarm the Spike Trap. +5 XP." in line
        for line in game.log
    )
    # A disarmed trap is safe to stand on afterwards.
    game.player_move(1, 0)
    assert game.player.hp == hp
    assert game.player.position == (6, 5)


def test_failed_disarm_springs_spike_trap_on_the_hero():
    game = open_game()
    trap = spike(revealed=True)
    game.traps = [trap]
    rig_roll(game, trap, succeed=False)
    hp, xp, turns = game.player.hp, game.hero_xp, game.turn_count
    game.disarm_trap()
    assert trap.triggered and not trap.disarmed
    assert game.player.hp == hp - 6  # the trap's real flat damage
    assert game.hero_xp == xp  # no XP for a sprung trap
    assert game.turn_count == turns + 1
    assert any("Your hand slips" in line for line in game.log)
    assert any("You step on a Spike Trap!" in line for line in game.log)


def test_failed_disarm_springs_snare_and_stuns():
    game = open_game()
    trap = snare(revealed=True)
    game.traps = [trap]
    rig_roll(game, trap, succeed=False)
    game.disarm_trap()
    assert trap.triggered and not trap.disarmed
    assert is_stunned(game.player)


def test_disarm_turn_lets_enemies_act():
    game = open_game()
    trap = spike(revealed=True)
    game.traps = [trap]
    hunter = Fighter(
        name="Goblin", hp=10, max_hp=10, attack=3, defense=0,
        speed=5, position=(9, 5),
    )
    game.enemies = [hunter]
    game._update_fov()
    rig_roll(game, trap, succeed=True)
    game.disarm_trap()
    # The goblin used the hero's disarm turn to close in.
    assert hunter.position[0] < 9


def test_disarm_roll_is_deterministic_for_the_run_state():
    # Same seed + same state -> same outcome, twice; and a
    # save/load round-trip in between cannot re-roll it.
    outcomes = []
    for _ in range(2):
        game = open_game()
        trap = spike(revealed=True)
        game.traps = [trap]
        rig_roll(game, trap, succeed=True)
        game = Game.from_save_data(copy.deepcopy(game.to_save_data()))
        trap = game.traps[0]
        game.disarm_trap()
        outcomes.append((trap.disarmed, game.hero_xp))
    assert outcomes[0] == outcomes[1] == (True, DISARM_XP)


def test_higher_hero_level_disarms_more_often():
    # Across a spread of turns, a level-13 hero (95%) succeeds
    # strictly more often than a level-1 hero (60%) on the same
    # trap — the level bonus is real, not decorative.
    successes = {}
    for level in (1, 13):
        count = 0
        for turn in range(200):
            game = open_game()
            game.hero_level = level
            trap = spike(revealed=True)
            game.traps = [trap]
            game.turn_count = turn
            if predicted_roll(game, trap) < disarm_chance(level):
                count += 1
        successes[level] = count
    assert successes[13] > successes[1]
    assert 90 <= successes[1] <= 150  # ~60% of 200, generously wide
    assert successes[13] >= 170  # ~95% of 200


# -- input: keyboard, remapping, help ---------------------------------------


def test_disarm_default_key_and_dispatch():
    assert DEFAULT_KEYBINDINGS["disarm"] == (pygame.K_MINUS,)
    assert set(DEFAULT_KEYBINDINGS) == set(ACTIONS)
    game = open_game()
    trap = spike(revealed=True)
    game.traps = [trap]
    rig_roll(game, trap, succeed=True)
    game = handle_key(pygame.K_MINUS, game)
    assert trap.disarmed


def test_disarm_is_remappable():
    bindings, errors = apply_keybinding_overrides({"disarm": "z"})
    assert errors == []
    assert bindings["disarm"] == (pygame.K_z,)
    game = open_game()
    game.keybindings = bindings
    trap = spike(revealed=True)
    game.traps = [trap]
    rig_roll(game, trap, succeed=True)
    game = handle_key(pygame.K_z, game)
    assert trap.disarmed


def test_remap_onto_the_disarm_key_is_a_duplicate():
    # The default key is really claimed: moving another action
    # onto it is rejected like any other duplicate.
    bindings, errors = apply_keybinding_overrides({"shoot": "-"})
    assert bindings["shoot"] == DEFAULT_KEYBINDINGS["shoot"]
    assert any("disarm" in error for error in errors)


def test_disarm_is_a_recorded_replay_action():
    # Disarming changes run state, so replays must carry it.
    assert "disarm" in REPLAY_ACTIONS


def test_help_and_spot_text_explain_disarm():
    game = open_game()
    assert any(
        "Disarm - a spotted trap for XP" in line
        for line in game.help_lines()
    )
    trap = spike()
    game.traps = [trap]
    game._spot_traps()
    assert trap.revealed
    assert any(
        "or disarm it (-)" in line for line in game.log
    )


def test_disarm_log_lines_are_localized():
    assert ui_text(
        "es", "trap.disarm.success", name="Trampa de Pinchos", xp=5
    ) == "Desarmas una Trampa de Pinchos con cuidado. +5 XP."
    assert ui_text(
        "pt", "trap.disarm.fail", name="Spike Trap"
    ) == "Sua mão escorrega desarmando uma Spike Trap — ela dispara!"
    assert "No spotted trap" in ui_text("en", "trap.disarm.none")


# -- rendering ----------------------------------------------------------------


def test_disarmed_trap_renders_crossed_out():
    font = pygame.font.SysFont(None, 20)
    size = (24, 24)
    for mode in ("sprites", "shapes"):
        sprung = pygame.Surface(size)
        draw_trap(
            sprung,
            spike((0, 0), revealed=True, triggered=True),
            font, tile=24, mode=mode,
        )
        disarmed = pygame.Surface(size)
        draw_trap(
            disarmed,
            spike((0, 0), revealed=True, triggered=True,
                  disarmed=True),
            font, tile=24, mode=mode,
        )
        assert pygame.image.tobytes(disarmed, "RGB") != (
            pygame.image.tobytes(sprung, "RGB")
        ), mode


# -- saves ----------------------------------------------------------------------


def test_disarmed_state_survives_save_load():
    game = open_game()
    trap = spike(revealed=True)
    game.traps = [trap]
    rig_roll(game, trap, succeed=True)
    game.disarm_trap()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.traps == game.traps
    assert loaded.traps[0].disarmed and loaded.traps[0].triggered


def test_old_save_without_disarmed_field_loads():
    game = Game(seed=42)
    data = copy.deepcopy(game.to_save_data())
    for entry in data["traps"]:
        entry.pop("disarmed", None)
    loaded = Game.from_save_data(data)
    assert loaded.traps == game.traps
    assert all(not trap.disarmed for trap in loaded.traps)


def test_disarm_full_game_draw_smoke():
    # The crossed-out trap draws through the real frame path in
    # both renderers without error.
    font = pygame.font.SysFont(None, 20)
    game = open_game()
    game.traps = [spike(revealed=True, triggered=True, disarmed=True)]
    game.explored = {(6, 5)}
    for mode in ("sprites", "shapes"):
        screen = pygame.Surface((24 * 24, 14 * 24))
        draw(screen, game, font, renderer=mode)
