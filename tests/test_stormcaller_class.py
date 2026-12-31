"""Fifth hero class: Stormcaller profile and chain lightning.

The Stormcaller pays for its signature in staying power (defense
1 and 36 HP, both below the Wanderer) and gets chain lightning:
when its bow shot or melee hit kills an enemy, lightning arcs to
the nearest other enemy within 2 tiles for half the hit's damage
(round down, minimum 1), once per kill, never chaining further.
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.chain_lightning import (
    CHAIN_ARC_RANGE,
    apply_arc_damage,
    arc_damage,
    find_arc_target,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.hero_classes import (
    HERO_CLASS_ORDER,
    HERO_CLASSES,
)
from aetherfall.core.i18n import translate
from aetherfall.core.records import load_class_records, update_record
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, handle_key, parse_cli_args


def _fighter(name, position, hp=30, **overrides):
    values = {
        "name": name,
        "hp": hp,
        "max_hp": hp,
        "attack": 5,
        "defense": 0,
        "speed": 5,
        "position": position,
        "key": "cave_bat",
    }
    values.update(overrides)
    return Fighter(**values)


def _storm_game(*enemies):
    """A Stormcaller run whose floor holds exactly ``enemies``."""
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    game.enemies = list(enemies)
    for enemy in enemies:
        game.grid[enemy.position[1]][enemy.position[0]] = 0  # FLOOR
    game._update_fov()
    return game


def _east(game, tiles):
    return (game.player.position[0] + tiles, game.player.position[1])


# -- profile -------------------------------------------------------


def test_stormcaller_profile_trades_defense_and_hp_for_the_arc():
    storm = HERO_CLASSES["stormcaller"]
    wanderer = HERO_CLASSES["wanderer"]
    assert HERO_CLASS_ORDER == (
        "wanderer", "warden", "pyromancer", "shadow", "stormcaller",
        "ranger", "paladin",
    )
    # The signature is paid for: thinner skin and fewer HP than
    # the Wanderer, in exchange for duelist speed and full attack.
    assert storm.max_hp == 36 < wanderer.max_hp
    assert storm.defense == 1 < wanderer.defense
    assert storm.attack == wanderer.attack == 8
    assert storm.speed == 11
    assert storm.chain_arc_divisor == 2
    assert storm.starting_inventory == {
        "health_potion": 1,
        "short_bow": 1,
        "arrows": 12,
    }
    assert storm.trait_text == "kills arc half damage within 2 tiles"
    for key, settings in HERO_CLASSES.items():
        if key != "stormcaller":
            assert settings.chain_arc_divisor == 0


def test_stormcaller_starting_state_and_flavor():
    game = Game(seed=1, hero_class="stormcaller")
    hero = game.player
    assert (hero.hp, hero.max_hp, hero.attack, hero.defense, hero.speed) == (
        36, 36, 8, 1, 11,
    )
    assert game.inventory == {
        "health_potion": 1,
        "short_bow": 1,
        "arrows": 12,
    }
    assert game.ability_name("dash") == "Storm Step"
    assert game.ability_name("whirlwind") == "Tempest Cyclone"
    # i18n follows the other classes: en mirrors the class table,
    # pt carries the flavor in Portuguese.
    settings = HERO_CLASSES["stormcaller"]
    assert translate("class.stormcaller", "en") == "Stormcaller"
    assert translate("class.stormcaller.desc", "en") == settings.description
    assert translate("class.stormcaller.trait", "en") == settings.trait_text
    assert translate("class.stormcaller", "pt") == "Invocador de Raios"
    assert translate("class.stormcaller.desc", "pt") != settings.description


def test_menu_key_8_picks_stormcaller_then_difficulty_starts_it():
    game = Game(seed=1234, choosing_difficulty=True)
    lines = game.difficulty_menu_lines()
    assert any("8. Stormcaller" in line for line in lines)
    assert any("4-9 class" in line for line in lines)
    handle_key(pygame.K_8, game)
    assert game.hero_class == "stormcaller"
    assert game.choosing_difficulty
    assert any(
        "Stormcaller [selected]" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_2, game)
    assert not game.choosing_difficulty
    assert game.difficulty == "normal"
    assert game.player.hp == 36
    # Class cannot change mid-run.
    handle_key(pygame.K_4, game)
    assert game.hero_class == "stormcaller"


# -- arc math (pure) -----------------------------------------------


def test_arc_damage_is_half_rounded_down_with_minimum_one():
    assert arc_damage(8, 2) == 4
    assert arc_damage(7, 2) == 3
    assert arc_damage(2, 2) == 1
    assert arc_damage(1, 2) == 1  # minimum 1: a glancing kill crackles
    assert arc_damage(0, 2) == 0
    assert arc_damage(8, 0) == 0  # no trait, no arc
    assert CHAIN_ARC_RANGE == 2


def test_find_arc_target_range_nearest_and_tiebreak():
    victim = _fighter("Victim", (5, 5), hp=0)
    near = _fighter("Near", (5, 7))  # distance 2: in range
    far = _fighter("Far", (5, 8))  # distance 3: out of range
    assert find_arc_target([victim, far], victim) is None
    assert find_arc_target([victim, far, near], victim) is near
    # The dead are never candidates, and neither is the victim.
    corpse = _fighter("Corpse", (5, 6), hp=0)
    assert find_arc_target([victim, corpse], victim) is None
    # Equidistant ties break by position, deterministically.
    west = _fighter("West", (4, 5))
    east = _fighter("East", (6, 5))
    assert find_arc_target([victim, east, west], victim) is west
    assert find_arc_target([victim, west, east], victim) is west


def test_apply_arc_damage_shield_absorbs_first():
    target = _fighter("Bulwark", (0, 0), shield_hp=3, shield_max=3)
    hp_damage, absorbed = apply_arc_damage(target, 5)
    assert (hp_damage, absorbed) == (2, 3)
    assert target.hp == 28 and target.shield_hp == 0
    assert target.shield_regen_delay == 2
    plain = _fighter("Plain", (0, 0))
    assert apply_arc_damage(plain, 4) == (4, 0)
    assert plain.hp == 26
    # Lethal arcs clamp at 0 like every other damage source.
    frail = _fighter("Frail", (0, 0), hp=3)
    assert apply_arc_damage(frail, 9) == (3, 0)
    assert frail.hp == 0 and not frail.is_alive


# -- arc in play ---------------------------------------------------


def test_melee_kill_arcs_to_foe_within_two_tiles():
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    victim = _fighter("Victim", _east(game, 1), hp=8)
    bystander = _fighter("Bystander", _east(game, 3), hp=30)
    game = _storm_game(victim, bystander)
    game.player_move(1, 0)
    assert not victim.is_alive
    # Melee hit dealt 8 (attack 8, defense 0): the arc is half.
    assert bystander.hp == 30 - 4
    assert any(
        "Lightning arcs from the Victim to Bystander for 4 damage."
        in line
        for line in game.log
    )
    assert game.enemies_defeated == 1


def test_arc_counts_overkill_only_once_removed():
    # A 5-HP victim felled by an 8-damage hit dealt 5 damage:
    # the arc is half of what the hit actually removed.
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    victim = _fighter("Victim", _east(game, 1), hp=5)
    bystander = _fighter("Bystander", _east(game, 3), hp=30)
    game = _storm_game(victim, bystander)
    game.player_move(1, 0)
    assert not victim.is_alive
    assert bystander.hp == 30 - 2


def test_no_arc_without_a_kill_or_in_range():
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    victim = _fighter("Victim", _east(game, 1), hp=30)
    bystander = _fighter("Bystander", _east(game, 3), hp=30)
    game = _storm_game(victim, bystander)
    game.player_move(1, 0)
    assert victim.hp == 30 - 8  # plain hit, no kill
    assert bystander.hp == 30
    assert not any("Lightning arcs" in line for line in game.log)
    # Out of range: a kill arcs nowhere when the nearest foe is
    # 3 tiles from the slain enemy.
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    victim = _fighter("Victim", _east(game, 1), hp=8)
    distant = _fighter("Distant", _east(game, 4), hp=30)
    game = _storm_game(victim, distant)
    game.player_move(1, 0)
    assert not victim.is_alive
    assert distant.hp == 30
    assert not any("Lightning arcs" in line for line in game.log)


def test_other_classes_do_not_arc():
    game = Game(seed=7, hero_class="wanderer", companion=False)
    victim = _fighter("Victim", _east(game, 1), hp=8)
    bystander = _fighter("Bystander", _east(game, 3), hp=30)
    game.enemies = [victim, bystander]
    for enemy in (victim, bystander):
        game.grid[enemy.position[1]][enemy.position[0]] = 0
    game._update_fov()
    game.player_move(1, 0)
    assert not victim.is_alive
    assert bystander.hp == 30
    assert not any("Lightning arcs" in line for line in game.log)


def test_bow_kill_arcs_and_the_arc_kill_counts():
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    victim = _fighter("Victim", _east(game, 3), hp=5)
    bystander = _fighter("Bystander", _east(game, 5), hp=2)
    game = _storm_game(victim, bystander)
    # Carve the corridor so the shot has a clear line; the
    # victim is the nearer target, so the bow picks it first.
    row = game.player.position[1]
    for x in range(game.player.position[0], bystander.position[0] + 1):
        game.grid[row][x] = 0  # FLOOR
    game._update_fov()
    assert game.bow_targets()[0] is victim
    game.shoot()
    assert not victim.is_alive
    # Bow hit dealt 5 (bow damage 5, defense 0): arc is 2, and
    # the 2-HP bystander falls to it — counted like any kill.
    assert not bystander.is_alive
    assert game.enemies_defeated == 2
    assert any("Lightning arcs" in line for line in game.log)


def test_arc_never_chains():
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    victim = _fighter("Victim", _east(game, 1), hp=8)
    second = _fighter("Second", _east(game, 3), hp=4)
    third = _fighter("Third", _east(game, 5), hp=30)
    game = _storm_game(victim, second, third)
    game.player_move(1, 0)
    assert not victim.is_alive
    assert not second.is_alive  # felled by the 4-damage arc
    # The arc's own kill does not arc: Third, 2 tiles past
    # Second, is untouched, and exactly one arc was logged.
    assert third.hp == 30
    assert sum("Lightning arcs" in line for line in game.log) == 1
    assert game.enemies_defeated == 2


def test_arc_respects_the_shield_funnel():
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    victim = _fighter("Victim", _east(game, 1), hp=8)
    bulwark = _fighter(
        "Bulwark Knight", _east(game, 3), hp=30,
        key="bulwark_knight", shield_hp=3, shield_max=3,
    )
    game = _storm_game(victim, bulwark)
    game.player_move(1, 0)
    assert not victim.is_alive
    # Arc of 4: the shield eats 3 and shatters, 1 gets through.
    assert bulwark.shield_hp == 0
    assert bulwark.hp == 29
    assert any(
        "The shield absorbs 3 and shatters!" in line
        for line in game.log
    )


def test_arc_can_trigger_the_gravefrost_phase():
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    victim = _fighter("Victim", _east(game, 1), hp=8)
    revenant = _fighter(
        "Rime Revenant", _east(game, 2), hp=22,
        key="frost_revenant", is_boss=True, attack=7, ranged_attack=5,
    )
    revenant.max_hp = 46
    game = _storm_game(victim, revenant)
    # Drive the arc and the boss funnel directly (no enemy phase,
    # so no soft-enrage stack muddies the gravefrost numbers).
    game._chain_lightning(victim, 8)
    game._check_boss_defeat()
    # The 4-damage arc leaves the Revenant alive at 18/46 — past
    # half — so its shell shatters through the same funnel a
    # direct hit uses: phase flag set, attacks up, aim broken.
    assert revenant.hp == 18 and revenant.is_alive
    assert revenant.boss_phase_triggered
    assert revenant.attack == 9 and revenant.ranged_attack == 7
    assert any("gravefrost shell shatters" in line for line in game.log)


def test_whirlwind_kills_arc_once_each():
    game = Game(seed=7, hero_class="stormcaller", companion=False)
    hero = game.player.position
    victim_a = _fighter("Victim A", (hero[0] + 1, hero[1]), hp=8)
    victim_b = _fighter("Victim B", (hero[0], hero[1] + 1), hp=8)
    third = _fighter("Third", (hero[0] + 3, hero[1]), hp=30)
    game = _storm_game(victim_a, victim_b, third)
    assert game.whirlwind()
    assert not victim_a.is_alive and not victim_b.is_alive
    # Third is 2 tiles from Victim A (one arc of 4) and 4 from
    # Victim B (no second arc reaches it).
    assert third.hp == 30 - 4
    assert sum("Lightning arcs" in line for line in game.log) == 1


# -- records and saves ----------------------------------------------


def test_stormcaller_records_history_and_cli(tmp_path):
    path = tmp_path / "records.json"
    update = update_record(
        path, "normal", depth=3, kills=8, hero_class="stormcaller"
    )
    assert update.is_new_class_best
    assert load_class_records(path)["normal"]["stormcaller"].depth == 3
    assert parse_cli_args(["--class", "stormcaller"]).hero_class == (
        "stormcaller"
    )
    game = Game(seed=11, hero_class="stormcaller")
    assert "Normal Stormcaller" in game.share_summary_line()
    assert any("Stormcaller:" in line for line in game.records_lines())


def test_save_round_trip_and_old_saves_load_unchanged():
    game = Game(seed=5, hero_class="stormcaller")
    data = game.to_save_data()
    assert data["hero_class"] == "stormcaller"
    loaded = Game.from_save_data(json.loads(json.dumps(data)))
    assert loaded.hero_class == "stormcaller"
    assert loaded.class_settings.chain_arc_divisor == 2
    assert (loaded.player.max_hp, loaded.player.defense) == (36, 1)
    # Saves written before the Stormcaller existed carry one of
    # the original classes and load exactly as they were.
    for key in ("wanderer", "warden", "pyromancer", "shadow"):
        old = Game(seed=5, hero_class=key).to_save_data()
        loaded = Game.from_save_data(json.loads(json.dumps(old)))
        assert loaded.hero_class == key
        assert loaded.class_settings.chain_arc_divisor == 0
    # An unknown class in a save is still rejected, not guessed.
    data["hero_class"] = "necromancer"
    with pytest.raises(SaveError, match="hero_class"):
        Game.from_save_data(data)
