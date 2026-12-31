"""Cursed floors: one named penalty per floor, richer hoards.

From level 4, some non-boss floors roll exactly one curse —
Gloom (shorter sight), Frailty (-1 derived defense), or Thirst
(potions heal 25% less) — announced on entry, in exchange for
an extra chest and a boosted gold drop chance.
"""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from aetherfall import main as main_module
from aetherfall.core.cursed_floors import (
    CURSE_KEYS,
    DEFAULT_CURSED_FLOOR_SETTINGS,
    curse_for_key,
    cursed_floor_settings_from_template,
    cursed_potion_heal,
    place_curse_chest,
    roll_curse_chest_loot,
    roll_floor_curse,
)
from aetherfall.core.leveling import (
    ARMOR_TIERS,
    CHEST_ARROWS,
    CHEST_CONSUMABLES,
    SPEAR_TIERS,
    WEAPON_TIERS,
)
from aetherfall.core.map_gen import FLOOR, generate_dungeon, is_walkable
from aetherfall.core.merchant import DROP_CHANCE, gold_drop
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game

# Seeds whose level-4 floor rolls each curse (level seed =
# seed + (level - 1) * 7919), found from the roll itself.
CURSE_SEEDS = {"gloom": 5, "frailty": 32, "thirst": 2}


def game_at(seed, level):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def descend_to(game, level):
    """Walk the stairs down until ``game`` stands on ``level``."""
    while game.level < level:
        game.player.position = game.stairs
        game.descend()
    return game


# -- the roll (pure) --------------------------------------------------------


def test_no_curse_below_min_level_or_on_boss_floors():
    for seed in range(300):
        for level in (1, 2, 3):
            assert roll_floor_curse(seed + (level - 1) * 7919, level) is None
        for level in (5, 10, 15, 20):
            assert roll_floor_curse(seed + (level - 1) * 7919, level) is None


def test_roll_is_deterministic_and_occasional():
    counts = {key: 0 for key in CURSE_KEYS}
    total = 0
    for seed in range(500):
        for level in (4, 6, 7, 8, 9, 11):
            curse = roll_floor_curse(seed + (level - 1) * 7919, level)
            again = roll_floor_curse(seed + (level - 1) * 7919, level)
            assert curse == again
            total += 1
            if curse is not None:
                counts[curse.key] += 1
    rolled = sum(counts.values())
    assert 0.2 < rolled / total < 0.4
    assert all(count > 0 for count in counts.values())


def test_exactly_one_curse_with_only_its_own_knobs():
    gloom = curse_for_key("gloom")
    assert gloom is not None
    assert gloom.fov_radius == DEFAULT_CURSED_FLOOR_SETTINGS.gloom_fov_radius
    assert gloom.defense_delta == 0
    assert gloom.potion_heal_fraction == 1.0

    frailty = curse_for_key("frailty")
    assert frailty is not None
    assert frailty.fov_radius is None
    assert frailty.defense_delta == -1
    assert frailty.potion_heal_fraction == 1.0

    thirst = curse_for_key("thirst")
    assert thirst is not None
    assert thirst.fov_radius is None
    assert thirst.defense_delta == 0
    assert thirst.potion_heal_fraction == pytest.approx(0.75)

    # Every curse carries the same richer-hoards compensation.
    for curse in (gloom, frailty, thirst):
        assert curse.gold_drop_chance == pytest.approx(
            DROP_CHANCE + DEFAULT_CURSED_FLOOR_SETTINGS.drop_chance_bonus
        )
        assert curse.announcement.startswith("This floor is cursed: ")
        assert curse.name in curse.announcement
        assert "Its hoards are richer." in curse.announcement
        assert curse.banner.startswith("Cursed floor: ")


def test_curse_for_key_rejects_unknown_keys():
    assert curse_for_key(None) is None
    assert curse_for_key("meteor_shower") is None
    assert curse_for_key(4) is None


def test_settings_from_template_falls_back_and_clamps():
    assert cursed_floor_settings_from_template(None) == (
        DEFAULT_CURSED_FLOOR_SETTINGS
    )
    assert cursed_floor_settings_from_template("junk") == (
        DEFAULT_CURSED_FLOOR_SETTINGS
    )
    tuned = cursed_floor_settings_from_template(
        {
            "chance": 7.5,
            "min_level": 0,
            "thirst_heal_fraction": 0,
            "drop_chance_bonus": -1,
            "frailty_defense_penalty": "lots",
        }
    )
    assert tuned.chance == 1.0
    assert tuned.min_level == 1
    assert tuned.thirst_heal_fraction == pytest.approx(0.05)
    assert tuned.drop_chance_bonus == 0.0
    assert tuned.frailty_defense_penalty == (
        DEFAULT_CURSED_FLOOR_SETTINGS.frailty_defense_penalty
    )


# -- thirst math and the gold boost (pure) ----------------------------------


def test_cursed_potion_heal_math():
    thirst = curse_for_key("thirst")
    assert cursed_potion_heal(15, thirst) == 11
    assert cursed_potion_heal(30, thirst) == 22
    assert cursed_potion_heal(20, thirst) == 15
    assert cursed_potion_heal(1, thirst) == 1  # a potion always helps
    # The full-heal sentinel is untouched, like the relic delta.
    assert cursed_potion_heal(999, thirst) == 999
    # No curse, or a curse that is not thirst: full strength.
    assert cursed_potion_heal(15, None) == 15
    assert cursed_potion_heal(15, curse_for_key("gloom")) == 15
    assert cursed_potion_heal(15, curse_for_key("frailty")) == 15


def test_gold_drop_boost_pays_more_often():
    base = [gold_drop(level=4, seed=s) for s in range(2000)]
    boosted = [
        gold_drop(level=4, seed=s, drop_chance=0.5) for s in range(2000)
    ]
    # The default parameter is exactly the historical behavior.
    assert base == [
        gold_drop(level=4, seed=s, drop_chance=DROP_CHANCE)
        for s in range(2000)
    ]
    assert sum(d > 0 for d in boosted) > sum(d > 0 for d in base)
    # Boosted drops are a superset in amount per seed: a seed that
    # paid at the base chance pays the same coins when boosted.
    for plain, rich in zip(base, boosted):
        if plain:
            assert rich == plain
    # Elites and bosses ignore the chance entirely.
    assert gold_drop(level=4, is_boss=True, seed=1, drop_chance=0.0) == 40
    assert gold_drop(level=4, is_elite=True, seed=1, drop_chance=0.0) >= 16


# -- the chest (pure) --------------------------------------------------------


def test_curse_chest_loot_follows_boss_chest_rules():
    loot = roll_curse_chest_loot(seed=1234, level=4)
    assert loot == roll_curse_chest_loot(seed=1234, level=4)
    assert loot["gear_key"] in WEAPON_TIERS + ARMOR_TIERS + SPEAR_TIERS
    assert loot["consumables"] == list(CHEST_CONSUMABLES)
    assert loot["arrows"] == CHEST_ARROWS
    # Depth-4 gear is never the weakest tier (the first boss's band).
    for seed in range(200):
        gear = roll_curse_chest_loot(seed=seed, level=4)["gear_key"]
        assert gear not in (WEAPON_TIERS[0], ARMOR_TIERS[0], SPEAR_TIERS[0])


def test_place_curse_chest_rules():
    grid, rooms = generate_dungeon(width=24, height=16, seed=7)
    spawn_tiles = {
        (x, y)
        for y in range(rooms[0].y, rooms[0].y + rooms[0].height)
        for x in range(rooms[0].x, rooms[0].x + rooms[0].width)
    }
    position = place_curse_chest(grid, rooms, seed=99, occupied=set())
    assert position is not None
    assert position == place_curse_chest(grid, rooms, seed=99, occupied=set())
    assert is_walkable(grid, *position)
    assert position not in spawn_tiles
    # Occupied tiles are never taken.
    elsewhere = place_curse_chest(
        grid, rooms, seed=99, occupied={position}
    )
    assert elsewhere != position
    # No candidates (or no second room) means no chest, never a crash.
    everything = {
        (x, y)
        for y, row in enumerate(grid)
        for x, tile in enumerate(row)
        if tile == FLOOR
    }
    assert place_curse_chest(grid, rooms, seed=99, occupied=everything) is None
    assert place_curse_chest(grid, rooms[:1], seed=99, occupied=set()) is None


# -- game wiring -------------------------------------------------------------


def test_game_rolls_the_named_curse_and_its_chest():
    for key, seed in CURSE_SEEDS.items():
        game = game_at(seed, 4)
        assert game.floor_curse is not None
        assert game.floor_curse.key == key
        assert game.floor_curse.tag in " ".join(game.hud_lines())
        chest = game.cursed_chest
        assert chest is not None
        assert chest["opened"] is False
        x, y = chest["position"]
        assert game.grid[y][x] == FLOOR
        assert chest["position"] != game.stairs
        assert chest["position"] != game.player.position
        if game.aether_font is not None:
            assert chest["position"] != game.aether_font.position
        assert chest["gear_key"]
        assert chest["arrows"] == CHEST_ARROWS


def test_curse_never_shifts_a_seeds_spawns(monkeypatch):
    seed = CURSE_SEEDS["frailty"]
    cursed = game_at(seed, 4)
    assert cursed.floor_curse is not None
    monkeypatch.setattr(main_module, "roll_floor_curse", lambda *a, **k: None)
    plain = game_at(seed, 4)
    assert plain.floor_curse is None
    assert plain.cursed_chest is None
    assert [(e.key, e.position) for e in cursed.enemies] == [
        (e.key, e.position) for e in plain.enemies
    ]
    assert [(i.key, i.position) for i in cursed.items] == [
        (i.key, i.position) for i in plain.items
    ]
    assert cursed.grid == plain.grid
    assert cursed.stairs == plain.stairs


def test_gloom_shrinks_field_of_view(monkeypatch):
    gloom = game_at(CURSE_SEEDS["gloom"], 4)
    monkeypatch.setattr(main_module, "roll_floor_curse", lambda *a, **k: None)
    lit = game_at(CURSE_SEEDS["gloom"], 4)
    assert lit.floor_curse is None
    assert gloom.visible < lit.visible
    assert gloom.visible <= gloom.explored


def test_frailty_lowers_derived_defense(monkeypatch):
    frail = game_at(CURSE_SEEDS["frailty"], 4)
    assert frail.player.defense_modifier == -1
    monkeypatch.setattr(main_module, "roll_floor_curse", lambda *a, **k: None)
    plain = game_at(CURSE_SEEDS["frailty"], 4)
    assert plain.player.defense_modifier == 0
    assert frail.player.effective_defense == plain.player.effective_defense - 1


def test_frailty_clears_on_descend():
    game = game_at(CURSE_SEEDS["frailty"], 4)
    assert game.player.defense_modifier == -1
    game.player.position = game.stairs
    game.descend()
    assert game.level == 5  # a boss floor: never cursed
    assert game.floor_curse is None
    assert game.cursed_chest is None
    assert game.player.defense_modifier == 0


def test_thirst_reduces_potion_healing_in_play(monkeypatch):
    def drink(game):
        game.enemies = []
        game.player.hp = game.player.max_hp - 20
        game.inventory = {"health_potion": 1}
        before = game.player.hp
        game.use_potion()
        return game.player.hp - before

    thirsty = game_at(CURSE_SEEDS["thirst"], 4)
    assert drink(thirsty) == 11  # 15 HP potion at 75%
    monkeypatch.setattr(main_module, "roll_floor_curse", lambda *a, **k: None)
    plain = game_at(CURSE_SEEDS["thirst"], 4)
    assert drink(plain) == 15


def test_descend_announces_the_curse_on_log_and_banner():
    game = Game(seed=CURSE_SEEDS["thirst"])
    descend_to(game, 4)
    curse = game.floor_curse
    assert curse is not None and curse.key == "thirst"
    assert curse.announcement in game.log
    assert curse.tag in " ".join(game.hud_lines())
    transition = game.floor_transition
    assert transition is not None
    assert transition.tagline == curse.banner


def test_cursed_chest_opens_by_stepping_on_it():
    game = game_at(CURSE_SEEDS["gloom"], 4)
    chest = game.cursed_chest
    assert chest is not None
    arrows_before = game.inventory.get("arrows", 0)
    game.player.position = chest["position"]
    game._pick_up_items()
    assert chest["opened"] is True
    assert game.inventory.get("arrows", 0) == arrows_before + CHEST_ARROWS
    for key in CHEST_CONSUMABLES:
        assert game.inventory.get(key, 0) >= 1
    assert any(
        line.startswith("You open the cursed chest:") for line in game.log
    )
    # Exactly once: stepping again grants nothing more.
    arrows_after = game.inventory.get("arrows", 0)
    game._pick_up_items()
    assert game.inventory.get("arrows", 0) == arrows_after


# -- saves -------------------------------------------------------------------


def test_save_round_trip_keeps_curse_and_chest():
    game = game_at(CURSE_SEEDS["frailty"], 4)
    assert game.player.defense_modifier == -1
    data = game.to_save_data()
    assert data["floor_curse"] == "frailty"
    assert data["cursed_chest"]["gear_key"] == game.cursed_chest["gear_key"]
    assert data["cursed_chest"]["position"] == list(
        game.cursed_chest["position"]
    )
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.floor_curse == game.floor_curse
    assert loaded.cursed_chest == game.cursed_chest
    # Frailty is re-derived on load, not stored on the fighter.
    assert loaded.player.defense_modifier == -1


def test_old_save_without_curse_fields_loads_curse_free():
    game = game_at(CURSE_SEEDS["gloom"], 4)
    data = game.to_save_data()
    legacy = copy.deepcopy(data)
    del legacy["floor_curse"]
    del legacy["cursed_chest"]
    loaded = Game.from_save_data(legacy)
    assert loaded.floor_curse is None
    assert loaded.cursed_chest is None
    assert loaded.player.defense_modifier == 0


def test_corrupt_curse_saves_are_rejected():
    game = game_at(CURSE_SEEDS["thirst"], 4)
    data = game.to_save_data()

    bad_key = copy.deepcopy(data)
    bad_key["floor_curse"] = "meteor_shower"
    with pytest.raises(SaveError):
        Game.from_save_data(bad_key)

    orphan_chest = copy.deepcopy(data)
    orphan_chest["floor_curse"] = None
    with pytest.raises(SaveError):
        Game.from_save_data(orphan_chest)

    bad_gear = copy.deepcopy(data)
    bad_gear["cursed_chest"]["gear_key"] = "excalibur"
    with pytest.raises(SaveError):
        Game.from_save_data(bad_gear)
