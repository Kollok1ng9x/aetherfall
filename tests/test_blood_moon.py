"""Blood Moon: a depth event with a faster foe cadence and richer loot.

From level 3, some non-boss floors rise under a Blood Moon: foes
gain a bonus phase every other hero turn (the inverse of haste's
halving) and slain normal enemies pay gold more often and may
drop a supply. A telegraph raised during a hero turn is held
through the bonus phase, never resolved in it. A floor curse
outranks the moon: when both roll, the curse wins.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import main as main_module
from aetherfall.core.combat import Fighter
from aetherfall.core.cursed_floors import curse_for_key
from aetherfall.core.depth_events import (
    BLOOD_MOON_BONUS_DROP_CHANCE,
    event_for_key,
    event_yields_to_curse,
    roll_bonus_drop,
    roll_floor_event,
)
from aetherfall.core.i18n import translate as ui_text
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.merchant import DROP_CHANCE, gold_drop
from aetherfall.core.savegame import SaveError
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
)

# Seeds whose floor rolls a Blood Moon (level seed = seed +
# (level - 1) * 7919), found from the roll itself.
MOON_SEEDS = {3: 24, 4: 17, 6: 1}
# Level 4, seed 39 rolls a Blood Moon AND a frailty curse.
COLLISION_SEED = 39


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


def game_at(seed, level):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def descend_to(game, level):
    while game.level < level:
        game.player.position = game.stairs
        game.descend()
    return game


def open_game():
    """A bare open-floor game (the adrenaline tests' arena)."""
    game = Game(seed=42)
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
    game.floor_event = None
    game.floor_curse = None
    game._blood_moon_parity = False
    game._update_fov()
    return game


def moon_game():
    """An open-floor game under a Blood Moon."""
    game = open_game()
    game.floor_event = event_for_key("blood_moon")
    return game


def foe(position, name="Goblin", **kwargs):
    defaults = {
        "hp": 30, "max_hp": 30, "attack": 5, "defense": 1,
        "speed": 10, "position": position, "key": "goblin_skirmisher",
    }
    defaults.update(kwargs)
    return Fighter(name=name, **defaults)


# -- the roll (pure) --------------------------------------------------------


def test_blood_moon_knobs():
    moon = event_for_key("blood_moon")
    assert moon is not None
    assert moon.min_level == 3
    assert moon.extra_foe_phase
    assert moon.gold_drop_chance == pytest.approx(DROP_CHANCE + 0.15)
    assert moon.bonus_drop_chance == BLOOD_MOON_BONUS_DROP_CHANCE > 0
    # Every other event keeps the historical knobs.
    for key in ("darkness", "rich_veins", "haunted", "quiet"):
        other = event_for_key(key)
        assert other is not None
        assert not other.extra_foe_phase
        assert other.gold_drop_chance is None
        assert other.bonus_drop_chance == 0.0


def test_no_blood_moon_before_level_three():
    for seed in range(500):
        for level in (1, 2):
            event = roll_floor_event(seed + (level - 1) * 7919, level)
            assert event is None or event.key != "blood_moon"
        for level in (5, 10, 15):
            assert (
                roll_floor_event(seed + (level - 1) * 7919, level) is None
            )


def test_blood_moon_rolls_from_level_three_deterministically():
    for level, seed in MOON_SEEDS.items():
        level_seed = seed + (level - 1) * 7919
        event = roll_floor_event(level_seed, level)
        assert event is not None and event.key == "blood_moon"
        assert roll_floor_event(level_seed, level) == event


def test_level_two_rolls_are_unchanged():
    # The pre-Blood-Moon level-2 pins (tests/test_depth_events.py)
    # still roll the same events: the moon never joins at level 2.
    for key, seed in {
        "darkness": 4, "rich_veins": 1, "haunted": 10, "quiet": 2,
    }.items():
        event = roll_floor_event(seed + 7919, 2)
        assert event is not None and event.key == key


# -- curse precedence (pure + generation) -----------------------------------


def test_event_yields_to_curse_truth_table():
    moon = event_for_key("blood_moon")
    assert event_yields_to_curse(moon, cursed=True)
    assert not event_yields_to_curse(moon, cursed=False)
    assert not event_yields_to_curse(None, cursed=True)
    # Other events coexist with curses by design.
    for key in ("darkness", "rich_veins", "haunted", "quiet"):
        assert not event_yields_to_curse(
            event_for_key(key), cursed=True
        )


def test_generation_curse_wins_a_natural_collision():
    game = game_at(COLLISION_SEED, 4)
    assert game.floor_curse is not None
    assert game.floor_curse.key == "frailty"
    # The moon stood down: no event, no moon tag on the HUD.
    assert game.floor_event is None
    hud = " ".join(game.hud_lines())
    assert game.floor_curse.tag in hud
    assert "BLOOD MOON" not in hud


def test_generation_precedence_with_forced_rolls(monkeypatch):
    moon = event_for_key("blood_moon")
    curse = curse_for_key("gloom")
    monkeypatch.setattr(
        main_module, "roll_floor_event", lambda s, l: moon
    )
    monkeypatch.setattr(
        main_module, "roll_floor_curse", lambda *a, **k: curse
    )
    game = game_at(7, 4)
    assert game.floor_event is None
    assert game.floor_curse is curse
    # No curse: the moon rises as rolled.
    monkeypatch.setattr(
        main_module, "roll_floor_curse", lambda *a, **k: None
    )
    game = game_at(7, 4)
    assert game.floor_event is moon
    assert game.floor_curse is None


# -- announcement and HUD ----------------------------------------------------


def test_moon_floor_is_tagged_and_named_in_all_languages():
    game = game_at(MOON_SEEDS[3], 3)
    assert game.floor_event is not None
    assert game.floor_event.key == "blood_moon"
    assert game.floor_event.tag in " ".join(game.hud_lines())
    assert ui_text("event.blood_moon.name", "en") == "Blood Moon"
    assert ui_text("event.blood_moon.name", "pt") == "Lua de Sangue"
    assert ui_text("event.blood_moon.name", "es") == "Luna de Sangre"
    for lang in ("en", "pt", "es"):
        announcement = ui_text("event.blood_moon.announcement", lang)
        assert announcement != "event.blood_moon.announcement"


def test_descend_announces_the_blood_moon():
    game = descend_to(Game(seed=MOON_SEEDS[4]), 4)
    assert game.floor_event is not None
    assert game.floor_event.key == "blood_moon"
    assert any(line.startswith("Blood Moon:") for line in game.log)


# -- the cadence -------------------------------------------------------------


def test_foes_gain_a_bonus_phase_every_other_turn():
    game = moon_game()
    enemy = foe((11, 5))
    game.enemies = [enemy]
    # Turn 1 is always a normal phase: one step.
    game.wait()
    assert enemy.position == (10, 5)
    # Turn 2 adds the bonus phase: two steps.
    game.wait()
    assert enemy.position == (8, 5)
    assert any("blood moon quickens" in line for line in game.log)
    # Turn 3 normal, turn 4 doubled again — the foe closes in and
    # lands a bonus-phase blow the control hero never takes.
    game.wait()
    assert enemy.position == (7, 5)
    game.wait()
    assert enemy.position == (6, 5)
    assert game.player.hp < game.player.max_hp


def test_no_moon_no_bonus_phase():
    game = open_game()
    enemy = foe((11, 5))
    game.enemies = [enemy]
    for _ in range(4):
        game.wait()
    assert enemy.position == (7, 5)
    assert game.player.hp == game.player.max_hp


def test_cursed_state_blocks_the_cadence_even_if_a_moon_is_set():
    # Hand-built both-modifiers state (generation can no longer
    # produce it): the curse still wins at the cadence check.
    game = moon_game()
    game.floor_curse = curse_for_key("gloom")
    assert not game._blood_moon_risen()
    enemy = foe((11, 5))
    game.enemies = [enemy]
    game.wait()
    game.wait()
    assert enemy.position == (9, 5)


def test_descending_leaves_the_moon_behind(monkeypatch):
    game = game_at(MOON_SEEDS[3], 3)
    assert game._blood_moon_risen()
    game._blood_moon_parity = True
    monkeypatch.setattr(
        main_module, "roll_floor_event", lambda s, l: None
    )
    monkeypatch.setattr(
        main_module, "roll_floor_curse", lambda *a, **k: None
    )
    game.player.position = game.stairs
    game.descend()
    assert game.floor_event is None
    assert not game._blood_moon_risen()
    # The alternation restarts on the next floor either way.
    assert game._blood_moon_parity is False


# -- telegraph fairness -------------------------------------------------------


def bonus_turn_game():
    """A moon game whose next hero turn includes the bonus phase."""
    game = moon_game()
    game._blood_moon_parity = True  # flips to False: bonus runs
    return game


def test_archer_aim_is_held_through_the_bonus_phase():
    game = bonus_turn_game()
    archer = foe(
        (11, 5), name="Skeleton Archer", key="skeleton_archer",
        ranged_range=6, ranged_attack=6,
    )
    game.enemies = [archer]
    game.log.clear()
    game.wait()
    # The archer aimed in the normal phase; the bonus phase held
    # the telegraph instead of firing it — no shot, no damage,
    # and the archer did not even move.
    assert archer.aiming
    assert archer.position == (11, 5)
    assert game.player.hp == game.player.max_hp
    assert any("takes aim" in line for line in game.log)
    assert not any(" shoots " in line for line in game.log)
    # The next hero turn resolves the aim in its normal phase —
    # exactly one shot, after the hero had a full turn to answer.
    game.log.clear()
    game.wait()
    assert game.player.hp < game.player.max_hp
    assert sum(" shoots " in line for line in game.log) == 1


def test_boss_slam_windup_is_held_through_the_bonus_phase():
    game = bonus_turn_game()
    boss = foe(
        (7, 5), name="Aether Warden", key="aether_warden",
        hp=48, max_hp=48, attack=8, defense=2,
        is_boss=True, boss_special_cooldown=0,
    )
    game.enemies = [boss]
    game.log.clear()
    game.wait()
    # Wound up in the normal phase; the bonus phase did not land
    # it on the same hero turn.
    assert boss.boss_telegraph_kind == "slam"
    assert boss.position == (7, 5)
    assert game.player.hp == game.player.max_hp
    assert any("rears back" in line for line in game.log)
    # Next turn the slam resolves — once, telegraph spent.
    game._blood_moon_parity = True
    game.wait()
    assert boss.boss_telegraph_kind == ""
    assert game.player.hp < game.player.max_hp


def test_herald_marks_are_held_through_the_bonus_phase():
    game = bonus_turn_game()
    herald = foe(
        (9, 5), name="Gloom Herald", key="gloom_herald",
        hp=50, max_hp=50, attack=7, defense=2,
        is_boss=True, boss_special_cooldown=0,
    )
    game.enemies = [herald]
    game.log.clear()
    game.wait()
    # Marks were laid in the normal phase (the hero's own tile is
    # among them) but did not erupt in the bonus phase.
    assert herald.herald_marks
    assert game.player.position in herald.herald_marks
    assert game.player.hp == game.player.max_hp
    assert not any("erupts" in line for line in game.log)


# -- richer drops -------------------------------------------------------------


def test_roll_bonus_drop_math():
    assert roll_bonus_drop(seed=1, chance=0.0) is None
    for seed in range(200):
        assert roll_bonus_drop(seed=seed, chance=1.0) in (
            "health_potion", "arrows",
        )
        assert roll_bonus_drop(seed=seed, chance=0.2) == (
            roll_bonus_drop(seed=seed, chance=0.2)
        )
    drops = [
        roll_bonus_drop(seed=seed, chance=BLOOD_MOON_BONUS_DROP_CHANCE)
        for seed in range(2000)
    ]
    landed = [drop for drop in drops if drop is not None]
    assert 0.15 < len(landed) / len(drops) < 0.25
    # Even odds between the two supplies.
    potions = landed.count("health_potion")
    assert 0.4 < potions / len(landed) < 0.6


def test_event_gold_chance_pays_more_often_than_base():
    moon = event_for_key("blood_moon")
    assert moon is not None and moon.gold_drop_chance is not None
    base = [gold_drop(level=4, seed=s) for s in range(2000)]
    boosted = [
        gold_drop(level=4, seed=s, drop_chance=moon.gold_drop_chance)
        for s in range(2000)
    ]
    assert sum(1 for gold in boosted if gold) > sum(
        1 for gold in base if gold
    )


def kill_normal_enemies(game, count):
    """Slay ``count`` fresh normal enemies through the kill funnel.

    The corpses stay in ``game.enemies``: the funnel dedupes by
    identity, and a dropped reference could be recycled by the
    next Fighter, silently swallowing a kill.
    """
    for index in range(count):
        enemy = foe((3 + index % 14, 3 + (index // 14) % 8))
        enemy.hp = 0
        game.enemies.append(enemy)
        game._record_kills()


def test_moon_kills_drop_supplies_and_more_gold():
    moon = moon_game()
    kill_normal_enemies(moon, 60)
    supplies = [
        item for item in moon.items
        if item.key in ("health_potion", "arrows")
    ]
    assert supplies  # ~12 expected at a 20% chance; seeds are fixed

    plain = open_game()
    kill_normal_enemies(plain, 60)
    assert not [
        item for item in plain.items
        if item.key in ("health_potion", "arrows")
    ]
    # Same kill sequence, same seeds: the moon's boosted gold
    # chance pays strictly more in total.
    assert moon.gold > plain.gold


def test_elites_never_roll_the_moon_supply_drop():
    moon = moon_game()
    plain = open_game()
    for game in (moon, plain):
        elite = foe((6, 5), name="Star Goblin", is_elite=True)
        elite.hp = 0
        game.enemies = [elite]
        game._record_kills()
    # Whatever the elite's own drop machinery produced, the moon
    # added nothing on top of it.
    assert [item.key for item in moon.items] == [
        item.key for item in plain.items
    ]


# -- saves ---------------------------------------------------------------------


def test_save_round_trip_keeps_event_and_parity():
    game = game_at(MOON_SEEDS[3], 3)
    game._blood_moon_parity = True
    data = game.to_save_data()
    assert data["floor_event"] == "blood_moon"
    assert data["blood_moon_parity"] is True
    loaded = Game.from_save_data(data)
    assert loaded.floor_event == game.floor_event
    assert loaded._blood_moon_parity is True


def test_old_save_without_moon_fields_loads():
    game = game_at(MOON_SEEDS[3], 3)
    data = game.to_save_data()
    del data["blood_moon_parity"]
    loaded = Game.from_save_data(data)
    assert loaded._blood_moon_parity is False
    assert loaded.floor_event is not None
    assert loaded.floor_event.key == "blood_moon"

    no_event = dict(data)
    del no_event["floor_event"]
    assert Game.from_save_data(no_event).floor_event is None


def test_corrupt_blood_moon_parity_is_rejected():
    game = game_at(MOON_SEEDS[3], 3)
    bad = dict(game.to_save_data(), blood_moon_parity="yes")
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
