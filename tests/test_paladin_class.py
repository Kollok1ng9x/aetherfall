"""Paladin class (core/hero_classes.py, core/combat.py).

The Paladin is the seventh hero class: the shielded guardian.
Its passive, Aegis, SETS the hero's ordinary Fighter shield pool
(``shield_hp`` / ``shield_max`` — the shield-bearer pool that
absorbs melee and arc damage in ``resolve_attack`` /
``apply_arc_damage``) to ``5 + (depth - 1) // 5`` at the start of
every floor. A new floor refreshes to the formula value; the
pool never stacks with itself across floors. The class is picked
from the run-start menu like the others — every digit key is a
fixed menu key (0 tutorial, 1/2/3 difficulty, 4-9 the first six
classes), so the seventh row is the cursor/tap row "10. Paladin".
"""

from __future__ import annotations

import json

import pygame
import pytest

from aetherfall.core.abilities import ability_settings
from aetherfall.core.chain_lightning import apply_arc_damage
from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.hero_classes import (
    HERO_CLASS_ORDER,
    HERO_CLASSES,
    aegis_shield_amount,
    hero_class_settings,
)
from aetherfall.core.i18n import STRINGS
from aetherfall.core.records import load_class_records, update_record
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, handle_key, parse_cli_args


def test_paladin_profile_is_the_tanky_guardian():
    assert HERO_CLASS_ORDER == (
        "wanderer", "warden", "pyromancer", "shadow", "stormcaller",
        "ranger", "paladin",
    )
    paladin = HERO_CLASSES["paladin"]
    warden = HERO_CLASSES["warden"]
    # Tankiest line of the seven: the best base defense and the
    # second-deepest HP pool, paid for with modest attack and
    # the slowest speed — and the Aegis pool lifts its effective
    # staying power past even the Warden's 46 HP.
    assert (paladin.max_hp, paladin.attack) == (44, 7)
    assert (paladin.defense, paladin.speed) == (3, 8)
    assert warden.max_hp == 46 > paladin.max_hp
    assert paladin.max_hp + paladin.aegis_base > warden.max_hp
    assert paladin.defense > max(
        settings.defense
        for key, settings in HERO_CLASSES.items()
        if key != "paladin"
    )
    assert paladin.attack < HERO_CLASSES["wanderer"].attack
    assert paladin.speed == min(c.speed for c in HERO_CLASSES.values())
    # Not strictly best anywhere it matters: every other class
    # out-attacks or out-runs it.
    assert paladin.aegis_base == 5
    assert all(
        settings.aegis_base == 0
        for key, settings in HERO_CLASSES.items()
        if key != "paladin"
    )
    # The kit: a potion, a short bow with arrows, and the ward
    # charm — the shield-adjacent consumable the kit system has.
    assert paladin.starting_inventory == {
        "health_potion": 1,
        "short_bow": 1,
        "arrows": 8,
        "ward_charm": 1,
    }
    assert paladin.trait_text == (
        "aegis: 5 shield/floor, +1 per 5 depths"
    )
    # Unknown keys still fall back to the Wanderer, never guess.
    assert hero_class_settings("necromancer") is HERO_CLASSES["wanderer"]


def test_aegis_formula_scales_every_five_depths():
    paladin = HERO_CLASSES["paladin"]
    expected = {1: 5, 5: 5, 6: 6, 10: 6, 11: 7, 15: 7, 16: 8, 40: 12}
    for level, amount in expected.items():
        assert aegis_shield_amount(paladin, level) == amount
    # Garbage depths clamp to the floor-1 grant, never negative.
    assert aegis_shield_amount(paladin, 0) == 5
    assert aegis_shield_amount(paladin, -3) == 5
    # No other class has an Aegis to grant.
    for key, settings in HERO_CLASSES.items():
        if key != "paladin":
            assert aegis_shield_amount(settings, 40) == 0


def test_paladin_starting_state_and_flavor():
    game = Game(seed=1234, hero_class="paladin")
    paladin = HERO_CLASSES["paladin"]
    assert game.player.hp == game.player.max_hp == paladin.max_hp
    assert game.player.defense == paladin.defense
    assert game.player.speed == paladin.speed
    assert game.inventory == paladin.starting_inventory
    # Ability flavor follows the class (abilities.py pattern).
    assert ability_settings("dash").name_for("paladin") == "Aegis Rush"
    assert (
        ability_settings("whirlwind").name_for("paladin")
        == "Radiant Sweep"
    )
    assert game.ability_name("dash") == "Aegis Rush"
    # English i18n mirrors the table exactly (the test_i18n pin).
    assert STRINGS["en"]["class.paladin"] == "Paladin"
    assert STRINGS["en"]["class.paladin.desc"] == paladin.description
    assert STRINGS["en"]["class.paladin.trait"] == paladin.trait_text
    assert STRINGS["pt"]["class.paladin"] == "Paladino"
    assert STRINGS["es"]["class.paladin"] == "Paladín"
    for lang in ("en", "pt", "es"):
        assert "aegis_shield" in STRINGS[lang]


def test_aegis_granted_at_floor_start():
    game = Game(seed=1234, hero_class="paladin")
    assert game.player.shield_hp == 5
    assert game.player.shield_max == 5
    assert "Aegis: a holy shield (5) guards you." in game.log
    # A co-op Paladin in the second seat is shielded too.
    coop = Game(
        seed=1234, hero_class="wanderer", hero_class_2="paladin"
    )
    assert coop.heroes[0].shield_hp == 0
    assert coop.heroes[1].shield_hp == 5


def test_aegis_refreshes_on_descend_never_stacks():
    game = Game(seed=1234, hero_class="paladin")
    # A half-spent shield is topped back to the formula, not added.
    game.player.shield_hp = 1
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.player.shield_hp == 5
    assert game.player.shield_max == 5
    # A shield that survived intact does not double either.
    game.player.position = game.stairs
    game.descend()
    assert game.level == 3
    assert game.player.shield_hp == 5


def test_aegis_scales_and_caps_down_at_depth():
    game = Game(seed=1234, hero_class="paladin")
    # A bigger pool from another source is SET to the formula at
    # the next floor, never kept or added to.
    game.player.shield_hp = 99
    game.player.shield_max = 99
    game.level = 6
    game._generate_level()
    assert game.player.shield_hp == 6
    assert game.player.shield_max == 6
    game.level = 11
    game._generate_level()
    assert game.player.shield_hp == 7


def test_aegis_absent_for_other_classes():
    for key in HERO_CLASS_ORDER:
        if key == "paladin":
            continue
        game = Game(seed=1234, hero_class=key)
        assert game.player.shield_hp == 0
        assert game.player.shield_max == 0
        game.player.position = game.stairs
        game.descend()
        assert game.player.shield_hp == 0


def test_aegis_shield_absorbs_melee_and_arc_damage():
    game = Game(seed=1234, hero_class="paladin")
    hero = game.player
    foe = Fighter(
        name="Foe", hp=20, max_hp=20, attack=10, defense=0, speed=5,
        position=(0, 0),
    )
    # A 7-damage hit (10 attack - 3 defense) is fully absorbed by
    # the 5-point pool except the 2 that get through.
    message = resolve_attack(foe, hero)
    assert "shield absorbs 5" in message
    assert hero.shield_hp == 0
    assert hero.hp == hero.max_hp - 2
    # Arc damage rides the same pool.
    hero.shield_hp = hero.shield_max = 5
    hp_damage, absorbed = apply_arc_damage(hero, 4)
    assert (hp_damage, absorbed) == (0, 4)
    assert hero.shield_hp == 1
    assert hero.hp == hero.max_hp - 2


def test_menu_lists_paladin_as_row_ten_and_cursor_selects_it():
    game = Game(seed=1234, choosing_difficulty=True)
    lines = game.difficulty_menu_lines()
    assert any(line.startswith("4. Wanderer") for line in lines)
    assert any(line.startswith("10. Paladin") for line in lines)
    paladin_line = next(
        line for line in lines if line.startswith("10. Paladin")
    )
    assert "44 HP" in paladin_line
    assert "aegis: 5 shield/floor" in paladin_line
    # The digits are all fixed menu keys: 9 still picks the
    # Ranger, and no digit shortcut reaches the Paladin — the
    # arrow-key cursor (or a tap) does.
    handle_key(pygame.K_9, game)
    assert game.hero_class == "ranger"
    fresh = Game(seed=1234, choosing_difficulty=True)
    for _ in range(6):
        handle_key(pygame.K_DOWN, fresh)
    assert fresh.hero_class == "paladin"
    assert fresh.choosing_difficulty  # browsing never starts the run
    handle_key(pygame.K_2, fresh)
    assert not fresh.choosing_difficulty
    assert fresh.difficulty == "normal"
    assert fresh.hero_class == "paladin"


def test_cli_accepts_paladin():
    args = parse_cli_args(["--class", "paladin"])
    assert args.hero_class == "paladin"
    args = parse_cli_args(["--class2", "paladin"])
    assert args.hero_class_2 == "paladin"


def test_class_records_cover_paladin(tmp_path):
    path = tmp_path / "records.json"
    update = update_record(
        path, "normal", depth=12, kills=40, hero_class="paladin"
    )
    assert update.is_new_class_best
    best = load_class_records(path)["normal"]["paladin"]
    assert best.depth == 12
    assert best.kills == 40
    game = Game(seed=1, hero_class="paladin", records_path=path)
    assert "Normal Paladin" in game.share_summary_line()
    assert any("Paladin:" in line for line in game.records_lines())


def test_paladin_save_round_trip_mid_floor():
    game = Game(seed=1234, hero_class="paladin")
    # Mid-floor: part of the pool spent, part remaining.
    game.player.shield_hp = 3
    data = json.loads(json.dumps(game.to_save_data()))
    assert data["player"]["shield_hp"] == 3
    assert data["player"]["shield_max"] == 5
    loaded = Game.from_save_data(data)
    assert loaded.hero_class == "paladin"
    assert loaded.player.shield_hp == 3
    assert loaded.player.shield_max == 5
    # Saves of the six older classes still load exactly as played
    # (their shield fields ride along at zero).
    for key in HERO_CLASS_ORDER:
        if key == "paladin":
            continue
        old = Game(seed=5, hero_class=key).to_save_data()
        reloaded = Game.from_save_data(json.loads(json.dumps(old)))
        assert reloaded.hero_class == key
        assert reloaded.player.shield_hp == 0
    # An unknown class in a save is still rejected, not guessed.
    data["hero_class"] = "necromancer"
    with pytest.raises(SaveError, match="hero_class"):
        Game.from_save_data(data)
