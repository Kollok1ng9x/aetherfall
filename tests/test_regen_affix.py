"""Regenerating elite affix: start-of-turn mending, held shut by poison.

Regenerating is the seventh affix (core/elites.py): the elite
mends 2 HP at the start of its own turn, capped at max HP, never
on the turn it spawns (a one-tick spawn grace snapshotted at
apply time), and suppressed while a damaging status — poison or
venom, the game's damage-over-time statuses — is in its veins.
A mend that restores nothing (full HP) produces no log line and
no heal floater. The affix joins the roll pool on peer terms:
equal weight, the conservative affixed stat trade, a distinct
cross badge.
"""

import copy
import math
import os
import random
from dataclasses import replace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.elites import (
    DEFAULT_AFFIXES,
    affix_regen_tick,
    affixes_from_template,
    apply_elite,
    roll_affix,
)
from aetherfall.core.i18n import STRINGS
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import StatusEffect, apply_status
from aetherfall.core.visuals import VisualEffects
from aetherfall.main import (
    Game,
    load_affix_settings,
    load_elite_settings,
    status_template,
)

AFFIXES = {affix.key: affix for affix in load_affix_settings()}
REGENERATING = AFFIXES["regenerating"]


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((240, 240))
    yield


def make_enemy(**overrides):
    fields = {
        "name": "Goblin Skirmisher", "hp": 10, "max_hp": 10, "attack": 4,
        "defense": 1, "speed": 12, "position": (6, 5),
        "key": "goblin_skirmisher",
    }
    fields.update(overrides)
    return Fighter(**fields)


def affixed(key, **overrides):
    enemy = make_enemy(**overrides)
    apply_elite(enemy, load_elite_settings(), AFFIXES[key])
    return enemy


def mender(hp=10, **overrides):
    """A regenerating elite past its spawn grace, at ``hp`` HP."""
    enemy = affixed("regenerating", **overrides)
    enemy.hp = hp
    enemy.affix_regen_delay = 0
    return enemy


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
    game.companion_enabled = False
    game._update_fov()
    return game


# -- data, roll, apply -------------------------------------------------------


def test_regenerating_loads_from_data_with_peer_terms():
    assert REGENERATING.name == "Regenerating"
    assert REGENERATING.marker == "cross"
    assert REGENERATING.regen_per_turn == 2
    # Same eligibility terms as its peers: equal weight, same trade.
    for affix in AFFIXES.values():
        assert affix.weight == REGENERATING.weight == 1.0
        assert affix.hp_multiplier == REGENERATING.hp_multiplier == 1.6
        assert affix.attack_bonus == REGENERATING.attack_bonus == 1
        assert affix.ranged_attack_bonus == 1


def test_regenerating_rolls_from_the_pool():
    only_regen = tuple(
        replace(a, weight=1.0 if a.key == "regenerating" else 0.0)
        for a in DEFAULT_AFFIXES
    )
    assert roll_affix(random.Random(0), only_regen).key == "regenerating"
    rng = random.Random(7)
    seen = {roll_affix(rng).key for _ in range(300)}
    assert "regenerating" in seen
    assert seen <= set(AFFIXES)


def test_apply_regenerating_snapshots_regen_and_spawn_grace():
    enemy = affixed("regenerating")
    assert enemy.elite_affix == "regenerating"
    assert enemy.affix_marker == "cross"
    assert enemy.name == "Regenerating Elite Goblin Skirmisher"
    assert enemy.affix_regen_per_turn == 2
    # The spawn grace: the first tick of its life mends nothing.
    assert enemy.affix_regen_delay == 1
    # The conservative affixed stat trade, like every peer.
    assert enemy.max_hp == math.ceil(10 * 1.6)
    assert enemy.attack == 5
    # Every other affix snapshots no mending and no grace.
    for key in AFFIXES:
        if key == "regenerating":
            continue
        other = affixed(key)
        assert other.affix_regen_per_turn == 0, key
        assert other.affix_regen_delay == 0, key


def test_template_parses_and_clamps_regen_per_turn():
    custom = affixes_from_template(
        {"mending": {"name": "Mending", "regen_per_turn": 3}}
    )
    assert custom[0].regen_per_turn == 3
    clamped = affixes_from_template(
        {"mending": {"name": "Mending", "regen_per_turn": 500}}
    )
    assert clamped[0].regen_per_turn == 99
    clamped = affixes_from_template(
        {"mending": {"name": "Mending", "regen_per_turn": -4}}
    )
    assert clamped[0].regen_per_turn == 0


# -- the mend ----------------------------------------------------------------


def test_mends_two_hp_at_the_start_of_its_turn():
    enemy = mender(hp=10)
    line = affix_regen_tick(enemy)
    assert enemy.hp == 12
    assert line == "Regenerating Elite Goblin Skirmisher regenerates 2 HP."


def test_mend_never_exceeds_max_hp():
    enemy = mender(hp=15)
    assert enemy.max_hp == 16
    line = affix_regen_tick(enemy)
    assert enemy.hp == 16
    assert line.endswith("regenerates 1 HP.")


def test_no_mend_at_full_hp_and_no_line():
    enemy = mender(hp=16)
    assert affix_regen_tick(enemy) == ""
    assert enemy.hp == 16


def test_no_mend_on_the_turn_it_spawns():
    enemy = affixed("regenerating")
    enemy.hp = 10  # wounded by the hero's first action of the floor
    assert affix_regen_tick(enemy) == ""
    assert enemy.hp == 10
    assert enemy.affix_regen_delay == 0  # grace spent by that tick
    # From its second turn on, the mending flows.
    assert affix_regen_tick(enemy) != ""
    assert enemy.hp == 12


def test_poison_suppresses_the_mend():
    enemy = mender(hp=10)
    apply_status(enemy, status_template("poison"))
    assert affix_regen_tick(enemy) == ""
    assert enemy.hp == 10


def test_venom_suppresses_the_mend():
    enemy = mender(hp=10)
    apply_status(enemy, status_template("venom"))
    assert affix_regen_tick(enemy) == ""
    assert enemy.hp == 10


def test_any_damaging_status_suppresses_not_just_named_ones():
    enemy = mender(hp=10)
    enemy.statuses.append(
        StatusEffect(
            key="ember_rot", name="Ember Rot",
            damage_per_turn=1, turns_remaining=2,
        )
    )
    assert affix_regen_tick(enemy) == ""
    assert enemy.hp == 10


def test_a_dose_expiring_this_turn_still_suppresses():
    # The front end ticks statuses before resolving the mend, so
    # a dose that deals its final tick and expires at the start of
    # this turn is reported through ``dosed`` — and still holds
    # that turn's mending shut.
    enemy = mender(hp=10)
    assert affix_regen_tick(enemy, dosed=True) == ""
    assert enemy.hp == 10
    assert affix_regen_tick(enemy, dosed=False) != ""
    assert enemy.hp == 12


def test_mend_resumes_once_the_dose_is_gone():
    enemy = mender(hp=10)
    apply_status(enemy, status_template("poison"))
    assert affix_regen_tick(enemy) == ""
    enemy.statuses.clear()  # cured / worn off
    assert affix_regen_tick(enemy) != ""
    assert enemy.hp == 12


def test_non_damaging_statuses_do_not_suppress():
    # Stun costs the elite its action (consumed by the game layer
    # after the tick), but — like the shield-bearer's regen — the
    # mending itself is not a damaging-status interaction.
    enemy = mender(hp=10)
    apply_status(enemy, status_template("stun"))
    assert affix_regen_tick(enemy) != ""
    assert enemy.hp == 12


def test_dead_bearer_never_mends():
    enemy = mender(hp=0)
    assert affix_regen_tick(enemy) == ""
    assert enemy.hp == 0


def test_plain_and_other_affixes_never_mend():
    plain = make_enemy(hp=30, max_hp=30)
    apply_elite(plain, load_elite_settings())
    plain.hp = 10
    assert affix_regen_tick(plain) == ""
    assert plain.hp == 10
    vampire = affixed("vampiric")
    vampire.hp = 5
    assert affix_regen_tick(vampire) == ""
    assert vampire.hp == 5


def test_mend_amount_follows_the_snapshot_not_the_data():
    custom = affixes_from_template(
        {"mending": {"name": "Mending", "regen_per_turn": 3}}
    )[0]
    enemy = make_enemy()
    apply_elite(enemy, load_elite_settings(), custom)
    enemy.hp = 5
    enemy.affix_regen_delay = 0
    assert affix_regen_tick(enemy).endswith("regenerates 3 HP.")
    assert enemy.hp == 8


# -- floater -----------------------------------------------------------------


def test_heal_floater_only_on_a_real_mend():
    enemy = mender(hp=10)
    effects = VisualEffects()
    effects.observe([(enemy, False, True)], 0)  # baseline frame
    assert affix_regen_tick(enemy) != ""
    effects.observe([(enemy, False, True)], 50)
    floaters = effects.floaters(50)
    assert [(text, heal) for _pos, text, heal, _r, _a in floaters] == [
        ("+2", True)
    ]
    # At full HP the tick restores nothing: no HP change reaches
    # the observer, so no floater is ever queued.
    full = mender(hp=16)
    effects = VisualEffects()
    effects.observe([(full, False, True)], 0)
    assert affix_regen_tick(full) == ""
    effects.observe([(full, False, True)], 50)
    assert effects.floaters(50) == []


# -- in game -----------------------------------------------------------------


def test_regen_mends_in_game_after_its_spawn_turn():
    game = open_game()
    elite = affixed("regenerating", position=(9, 5))
    elite.hp = 10
    game.enemies = [elite]
    game.wait()  # the turn it spawned: grace spent, no mend
    assert elite.hp == 10
    assert not any("regenerates 2 HP" in m for m in game.log)
    game.wait()  # its second turn: the mending lands, logged
    assert elite.hp == 12
    assert any("regenerates 2 HP" in m for m in game.log)


def test_poison_holds_the_mend_shut_in_game():
    game = open_game()
    elite = affixed("regenerating", position=(9, 5))
    elite.hp = 12
    game.enemies = [elite]
    game.wait()  # spawn turn: grace spent
    apply_status(elite, status_template("poison"))
    game.wait()  # poison ticks 1; the mend stays shut
    assert elite.hp == 11
    game.wait()
    assert elite.hp == 10
    game.wait()  # third tick: the dose expires
    assert elite.hp == 9
    assert not any("regenerates 2 HP" in m for m in game.log)
    game.wait()  # veins clear: the mending resumes
    assert elite.hp == 11
    assert any("regenerates 2 HP" in m for m in game.log)


def test_inspect_names_regenerating_and_the_counterplay():
    game = open_game()
    enemy = affixed("regenerating", position=(8, 5))
    game.enemies = [enemy]
    game.inspected = enemy
    text = "\n".join(game.inspect_lines())
    assert "Regenerating Elite Goblin Skirmisher" in text
    assert "Affix: Regenerating (cross badge on its ring)" in text
    assert "Mends 2 HP at the start of its turn." in text
    assert "Poison or venom" in text


def test_affix_name_in_all_three_languages():
    assert STRINGS["en"]["affix.regenerating"] == "Regenerating"
    assert STRINGS["pt"]["affix.regenerating"] == "Regenerante"
    assert STRINGS["es"]["affix.regenerating"] == "Regenerante"


# -- save/load ---------------------------------------------------------------


def test_regen_state_survives_save_load():
    game = open_game()
    elite = affixed("regenerating", hp=30, max_hp=30)
    game.enemies = [elite]
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    restored = loaded.enemies[0]
    assert restored.elite_affix == "regenerating"
    assert restored.affix_regen_per_turn == 2
    # Saved mid-grace: the spawn turn is still protected after load.
    assert restored.affix_regen_delay == 1
    restored.hp = 40
    assert affix_regen_tick(restored) == ""
    assert affix_regen_tick(restored) != ""
    assert restored.hp == 42


def test_old_save_without_regen_fields_loads_unmended():
    game = open_game()
    game.enemies = [affixed("regenerating", hp=30, max_hp=30)]
    data = copy.deepcopy(game.to_save_data())
    for field in ("affix_regen_per_turn", "affix_regen_delay"):
        data["enemies"][0].pop(field)
    loaded = Game.from_save_data(data)
    restored = loaded.enemies[0]
    assert restored.elite_affix == "regenerating"
    assert restored.affix_regen_per_turn == 0
    assert restored.affix_regen_delay == 0
    assert affix_regen_tick(restored) == ""


def test_save_with_oversized_regen_is_rejected():
    game = open_game()
    game.enemies = [affixed("regenerating", hp=30, max_hp=30)]
    data = copy.deepcopy(game.to_save_data())
    data["enemies"][0]["affix_regen_per_turn"] = 500
    with pytest.raises(SaveError, match="affix_regen_per_turn"):
        Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["enemies"][0]["affix_regen_delay"] = 50
    with pytest.raises(SaveError, match="affix_regen_delay"):
        Game.from_save_data(data)
