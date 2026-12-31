"""Sixth hero class: Ranger profile and the Deadeye trait.

The Ranger is the bow specialist: it pays for its signature in
staying power (defense 1 and 36 HP, both below the Wanderer) and
a soft melee hit (attack 7), and gets Deadeye — +1 bow damage
(the Pyromancer's ``bow_damage_bonus`` field) and +1 bow range
(a new ``bow_range_bonus`` applied in ``Game.bow`` beside the
Longshot talent, so target lists and target cycling agree) —
plus the deepest quiver of any class (20 arrows).
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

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


def _corridor_game(hero_class, target_tiles):
    """A run whose only enemy sits ``target_tiles`` east, in the open."""
    game = Game(seed=7, hero_class=hero_class, companion=False)
    target = _fighter("Target", _east(game, target_tiles))
    game.enemies = [target]
    row = game.player.position[1]
    for x in range(game.player.position[0], target.position[0] + 1):
        game.grid[row][x] = 0  # FLOOR
    game._update_fov()
    return game, target


def _east(game, tiles):
    return (game.player.position[0] + tiles, game.player.position[1])


# -- profile -------------------------------------------------------


def test_ranger_profile_trades_melee_and_hide_for_the_bow():
    ranger = HERO_CLASSES["ranger"]
    wanderer = HERO_CLASSES["wanderer"]
    assert HERO_CLASS_ORDER == (
        "wanderer", "warden", "pyromancer", "shadow", "stormcaller",
        "ranger", "paladin",
    )
    # The signature is paid for: thinner skin, fewer HP, and a
    # softer melee hit than the Wanderer, in exchange for
    # duelist speed and the deepest quiver.
    assert ranger.max_hp == 36 < wanderer.max_hp
    assert ranger.defense == 1 < wanderer.defense
    assert ranger.attack == 7 < wanderer.attack
    assert ranger.speed == 11
    assert ranger.bow_damage_bonus == 1
    assert ranger.bow_range_bonus == 1
    assert ranger.starting_inventory == {
        "health_potion": 1,
        "short_bow": 1,
        "arrows": 20,
    }
    assert ranger.trait_text == "deadeye: +1 bow damage, +1 bow range"
    for key, settings in HERO_CLASSES.items():
        if key != "ranger":
            assert settings.bow_range_bonus == 0


def test_ranger_starting_state_and_flavor():
    game = Game(seed=1, hero_class="ranger")
    hero = game.player
    assert (hero.hp, hero.max_hp, hero.attack, hero.defense, hero.speed) == (
        36, 36, 7, 1, 11,
    )
    assert game.inventory == {
        "health_potion": 1,
        "short_bow": 1,
        "arrows": 20,
    }
    assert game.ability_name("dash") == "Fleet Dash"
    assert game.ability_name("whirlwind") == "Thorn Cyclone"
    # i18n follows the other classes: en mirrors the class table,
    # pt/es carry the flavor in their own words.
    settings = HERO_CLASSES["ranger"]
    assert translate("class.ranger", "en") == "Ranger"
    assert translate("class.ranger.desc", "en") == settings.description
    assert translate("class.ranger.trait", "en") == settings.trait_text
    assert translate("class.ranger", "pt") == "Patrulheiro"
    assert translate("class.ranger.desc", "pt") != settings.description
    assert translate("class.ranger", "es") == "Explorador"
    assert translate("class.ranger.desc", "es") != settings.description


def test_menu_key_9_picks_ranger_then_difficulty_starts_it():
    game = Game(seed=1234, choosing_difficulty=True)
    lines = game.difficulty_menu_lines()
    assert any("9. Ranger" in line for line in lines)
    assert any("4-9 class" in line for line in lines)
    handle_key(pygame.K_9, game)
    assert game.hero_class == "ranger"
    assert game.choosing_difficulty
    assert any(
        "Ranger [selected]" in line
        for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_2, game)
    assert not game.choosing_difficulty
    assert game.difficulty == "normal"
    assert game.player.hp == 36
    # Class cannot change mid-run.
    handle_key(pygame.K_4, game)
    assert game.hero_class == "ranger"


# -- Deadeye in play -------------------------------------------------


def test_deadeye_bow_shots_hit_harder_than_the_wanderers():
    damages = {}
    for hero_class in ("wanderer", "ranger"):
        game, target = _corridor_game(hero_class, 3)
        game.shoot()
        damages[hero_class] = 30 - target.hp
        # The hit itself (before the bow's poison tick, which is
        # the same for every class): short bow 5, Deadeye +1.
        hit = 5 if hero_class == "wanderer" else 6
        assert any(
            f"shoots Target for {hit} damage" in line
            for line in game.log
        )
    assert damages["ranger"] == damages["wanderer"] + 1


def test_deadeye_extends_bow_range_by_one_tile():
    # The short bow reaches 6 tiles; at 7 only the Ranger's
    # Deadeye reach makes the shot legal.
    game, target = _corridor_game("wanderer", 7)
    assert game.bow().range == 6
    assert game.bow_targets() == []
    game, target = _corridor_game("ranger", 7)
    assert game.bow().range == 7
    assert game.bow_targets() == [target]
    game.shoot()
    # ...and the +1 damage rides along on the long shot.
    assert any(
        "shoots Target for 6 damage" in line for line in game.log
    )
    assert target.hp < 30
    # Eight tiles is beyond even the Ranger.
    game, target = _corridor_game("ranger", 8)
    assert game.bow_targets() == []


def test_deadeye_does_not_touch_melee():
    # Melee is unchanged by the trait: the Ranger's bump hit
    # uses its own soft attack of 7, with no Deadeye bonus.
    game, target = _corridor_game("ranger", 1)
    game.player_move(1, 0)  # bump: melee for attack 7, defense 0
    assert target.hp == 30 - 7


# -- records and saves ----------------------------------------------


def test_ranger_records_history_and_cli(tmp_path):
    path = tmp_path / "records.json"
    update = update_record(
        path, "normal", depth=3, kills=8, hero_class="ranger"
    )
    assert update.is_new_class_best
    assert load_class_records(path)["normal"]["ranger"].depth == 3
    assert parse_cli_args(["--class", "ranger"]).hero_class == "ranger"
    game = Game(seed=11, hero_class="ranger")
    assert "Normal Ranger" in game.share_summary_line()
    assert any("Ranger:" in line for line in game.records_lines())


def test_save_round_trip_and_old_saves_load_unchanged():
    game = Game(seed=5, hero_class="ranger")
    data = game.to_save_data()
    assert data["hero_class"] == "ranger"
    loaded = Game.from_save_data(json.loads(json.dumps(data)))
    assert loaded.hero_class == "ranger"
    assert loaded.class_settings.bow_damage_bonus == 1
    assert loaded.class_settings.bow_range_bonus == 1
    assert (loaded.player.max_hp, loaded.player.defense) == (36, 1)
    # Saves written before the Ranger existed carry one of the
    # original classes and load exactly as they were.
    for key in ("wanderer", "warden", "pyromancer", "shadow",
                "stormcaller"):
        old = Game(seed=5, hero_class=key).to_save_data()
        loaded = Game.from_save_data(json.loads(json.dumps(old)))
        assert loaded.hero_class == key
        assert loaded.class_settings.bow_range_bonus == 0
    # An unknown class in a save is still rejected, not guessed.
    data["hero_class"] = "necromancer"
    with pytest.raises(SaveError, match="hero_class"):
        Game.from_save_data(data)
