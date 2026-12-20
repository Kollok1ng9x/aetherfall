"""Depth events: deterministic floor modifiers (darkness/rich/haunted/quiet)."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from aetherfall import main as main_module
from aetherfall.core.depth_events import (
    EVENT_KEYS,
    elite_settings_for_event,
    event_for_key,
    quiet_removal_count,
    roll_floor_event,
)
from aetherfall.core.elites import DEFAULT_ELITE_SETTINGS
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game

# Seeds whose level-2 floor rolls each event (level seed = seed + 7919).
EVENT_SEEDS = {"darkness": 4, "rich_veins": 1, "haunted": 10, "quiet": 2}


def game_at(seed, level):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def test_no_event_on_level_one_or_boss_floors():
    for seed in range(300):
        assert roll_floor_event(seed, 1) is None
        for level in (5, 10, 15):
            assert roll_floor_event(seed + (level - 1) * 7919, level) is None


def test_roll_is_deterministic_and_occasional():
    counts = {key: 0 for key in EVENT_KEYS}
    total = 0
    for seed in range(500):
        for level in (2, 3, 4, 6, 7, 8, 9):
            event = roll_floor_event(seed + (level - 1) * 7919, level)
            again = roll_floor_event(seed + (level - 1) * 7919, level)
            assert event == again
            total += 1
            if event is not None:
                counts[event.key] += 1
    rolled = sum(counts.values())
    assert 0.25 < rolled / total < 0.45
    assert all(count > 0 for count in counts.values())


def test_event_seeds_roll_the_named_event():
    for key, seed in EVENT_SEEDS.items():
        game = game_at(seed, 2)
        assert game.floor_event is not None
        assert game.floor_event.key == key
        assert game.floor_event.tag in " ".join(game.hud_lines())


def test_darkness_shrinks_field_of_view(monkeypatch):
    dark = game_at(EVENT_SEEDS["darkness"], 2)
    monkeypatch.setattr(main_module, "roll_floor_event", lambda s, l: None)
    lit = game_at(EVENT_SEEDS["darkness"], 2)
    assert lit.floor_event is None
    assert dark.visible < lit.visible
    # Explored memory still accumulates from the smaller sight.
    assert dark.visible <= dark.explored


def test_rich_veins_adds_two_non_healing_items(monkeypatch):
    rich = game_at(EVENT_SEEDS["rich_veins"], 2)
    monkeypatch.setattr(main_module, "roll_floor_event", lambda s, l: None)
    plain = game_at(EVENT_SEEDS["rich_veins"], 2)
    assert len(rich.items) == len(plain.items) + 2
    plain_tiles = {(item.key, item.position) for item in plain.items}
    bonus = [
        item
        for item in rich.items
        if (item.key, item.position) not in plain_tiles
    ]
    assert len(bonus) == 2
    assert all("potion" not in item.key for item in bonus)
    # Bonus loot never shares a tile with anything else.
    tiles = [item.position for item in rich.items]
    assert len(tiles) == len(set(tiles))


def test_quiet_floor_has_fewer_enemies(monkeypatch):
    quiet = game_at(EVENT_SEEDS["quiet"], 2)
    monkeypatch.setattr(main_module, "roll_floor_event", lambda s, l: None)
    plain = game_at(EVENT_SEEDS["quiet"], 2)
    removed = quiet_removal_count(len(plain.enemies), quiet.floor_event)
    assert removed >= 1
    assert len(quiet.enemies) == len(plain.enemies) - removed
    remaining = {(e.key, e.position) for e in quiet.enemies}
    assert remaining <= {(e.key, e.position) for e in plain.enemies}


def test_haunted_raises_elite_chance_and_lowers_min_level():
    haunted = event_for_key("haunted")
    settings = elite_settings_for_event(DEFAULT_ELITE_SETTINGS, haunted)
    assert settings.chance == pytest.approx(
        DEFAULT_ELITE_SETTINGS.chance * 2.5
    )
    assert settings.min_level == 2
    # Other events leave elite settings untouched.
    for key in ("darkness", "rich_veins", "quiet"):
        assert (
            elite_settings_for_event(
                DEFAULT_ELITE_SETTINGS, event_for_key(key)
            )
            == DEFAULT_ELITE_SETTINGS
        )
    assert elite_settings_for_event(DEFAULT_ELITE_SETTINGS, None) == (
        DEFAULT_ELITE_SETTINGS
    )


def test_haunted_floors_can_spawn_elites_at_level_two():
    elites = 0
    floors = 0
    for seed in range(200):
        game = game_at(seed, 2)
        if game.floor_event and game.floor_event.key == "haunted":
            floors += 1
            elites += sum(e.is_elite for e in game.enemies)
    assert floors > 0
    assert elites > 0


def test_descend_announces_the_event():
    game = Game(seed=EVENT_SEEDS["darkness"])
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert any(
        line.startswith("Darkness:") for line in game.log
    )


def test_save_round_trip_old_save_and_corrupt_event():
    game = game_at(EVENT_SEEDS["haunted"], 2)
    data = game.to_save_data()
    assert data["floor_event"] == "haunted"
    loaded = Game.from_save_data(data)
    assert loaded.floor_event == game.floor_event

    old = dict(data)
    del old["floor_event"]
    assert Game.from_save_data(old).floor_event is None

    bad = dict(data, floor_event="meteor_shower")
    with pytest.raises(SaveError):
        Game.from_save_data(bad)


def test_help_names_the_events():
    game = Game(seed=1)
    text = "\n".join(game.help_lines())
    assert "darkness/rich/haunted/quiet" in text
