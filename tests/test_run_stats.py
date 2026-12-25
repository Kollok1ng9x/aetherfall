"""Run statistics: observer sync, overlay, death, save, history."""

from __future__ import annotations

import json

import pygame
import pytest

from aetherfall.core.records import append_history, load_history
from aetherfall.core.run_stats import (
    RunStats,
    format_duration,
    stats_from_data,
    stats_lines,
)
from aetherfall.main import Game, SaveError, handle_key


def test_observer_counts_only_decreases():
    stats = RunStats()
    stats.reset_baseline(
        hero_hp=40, enemy_hp={1: 16, 2: 10},
        inventory={"health_potion": 1, "arrows": 12}, kills=0, turns=0,
    )
    # Heal + pickup + new enemy: baseline only, nothing counted.
    stats.sync(
        depth=1, hero_hp=40, enemy_hp={1: 16, 2: 10, 3: 99},
        inventory={"health_potion": 2, "arrows": 12}, kills=0, turns=1,
    )
    assert stats.damage_dealt == stats.damage_taken == 0
    assert stats.items_used == 0
    stats.sync(
        depth=1, hero_hp=35, enemy_hp={1: 9, 2: 10, 3: 99},
        inventory={"health_potion": 1, "arrows": 11}, kills=1, turns=3,
    )
    assert (stats.damage_dealt, stats.damage_taken) == (7, 5)
    assert stats.items == {"health_potion": 1, "arrows": 1}
    assert stats.kills == 1
    assert stats.floors[1].turns == 3


def test_stats_data_round_trip_and_rejection():
    stats = RunStats(elapsed_seconds=65.5)
    stats.floor(2).damage_dealt = 12
    stats.items["arrows"] = 3
    restored = stats_from_data(stats.to_data())
    assert restored is not None
    assert restored.damage_dealt == 12
    assert restored.items == {"arrows": 3}
    assert restored.elapsed_seconds == 65.5
    assert stats_from_data(None) == RunStats()
    assert stats_from_data({"floors": [{"depth": 0}]}) is None
    assert stats_from_data({"floors": [{"depth": 1}, {"depth": 1}]}) is None
    assert stats_from_data({"items": {"arrows": -1}}) is None
    assert stats_from_data({"elapsed_seconds": "soon"}) is None
    assert stats_from_data([1, 2]) is None


def test_lines_bars_and_duration():
    stats = RunStats()
    stats.floor(1).damage_dealt = 20
    stats.floor(1).damage_taken = 10
    stats.floor(2).damage_dealt = 5
    lines = stats_lines(
        stats, depth=2, turns=9, elapsed_seconds=3661,
        item_names={"arrows": "Arrows"},
    )
    assert "time 1:01:01" in lines[1]
    assert "Damage dealt 25 · taken 10" in lines[2]
    assert "#" * 18 in lines[4]
    assert format_duration(65) == "1:05"
    assert format_duration(-3) == "0:00"


def test_gameplay_attribution_and_overlay_free():
    game = Game(seed=1234)
    enemy = next(e for e in game.enemies if e.is_alive)
    enemy.position = (game.player.position[0] + 1, game.player.position[1])
    before = enemy.hp
    game.player_move(1, 0)
    assert game.run_stats.damage_dealt == before - enemy.hp
    turns = game.turn_count
    game = handle_key(pygame.K_QUOTE, game)
    assert game.overlay == "stats"
    assert game.turn_count == turns
    assert any("Per floor" in line for line in game.overlay_lines())
    game = handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    # Potion use counts as an item.
    game.player.hp = 20
    game._reset_stats_baseline()
    game.use_potion()
    assert game.run_stats.items.get("health_potion") == 1


def test_descend_attributes_to_old_floor():
    game = Game(seed=1234)
    game.player.hp -= 4
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.run_stats.floors[1].damage_taken >= 4


def test_save_round_trip_old_save_and_corrupt():
    game = Game(seed=1234)
    game.enemies[0].hp -= 6
    game._sync_run_stats()
    data = game.to_save_data()
    assert data["run_stats"]["floors"][0]["damage_dealt"] == 6
    loaded = Game.from_save_data(json.loads(json.dumps(data)))
    assert loaded.run_stats.damage_dealt == 6
    # Loading must not recount the damaged enemy.
    loaded._sync_run_stats()
    assert loaded.run_stats.damage_dealt == 6
    old = json.loads(json.dumps(data))
    del old["run_stats"]
    assert Game.from_save_data(old).run_stats.damage_dealt == 0
    bad = json.loads(json.dumps(data))
    bad["run_stats"] = {"floors": "nope"}
    with pytest.raises(SaveError):
        Game.from_save_data(bad)


def test_death_mini_summary_and_history_totals(tmp_path):
    history = tmp_path / "history.json"
    game = Game(seed=1234, history_path=history)
    game.enemies[0].hp -= 8
    game.player.hp = 1
    game._sync_run_stats()
    game.player.hp = 0
    game._announce_death()
    banner = game.death_banner_lines()
    assert len(banner) == 3
    assert "Dmg 8/" in banner[2]
    assert game.history[0].damage_dealt == 8
    assert load_history(history)[0].damage_dealt == 8
    # Time freezes at death.
    assert game.stats_elapsed() == game.run_stats.elapsed_seconds


def test_history_additive_old_and_corrupt(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(json.dumps({
        "format": "aetherfall-history", "version": 1,
        "runs": [{"difficulty": "normal", "depth": 3, "kills": 2,
                  "turns": 10, "seed": 7, "date": "2026-12-19",
                  "outcome": "fallen"}],
    }), encoding="utf-8")
    runs = load_history(path)
    assert runs[0].damage_dealt == 0  # old entry, zeroed
    runs, saved = append_history(
        path, "normal", depth=4, kills=5, turns=20, seed=8,
        damage_dealt=30, damage_taken=12, items_used=2,
        duration_seconds=95,
    )
    assert saved and runs[0].duration_seconds == 95
    assert "dmg 30/12" in runs[0].describe("Normal")
    # Corrupt stat field invalidates only that entry.
    data = json.loads(path.read_text(encoding="utf-8"))
    data["runs"][0]["damage_dealt"] = "lots"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert len(load_history(path)) == 1


def test_stats_overlay_draws_both_modes():
    pygame.init()
    pygame.display.set_mode((1056, 848))
    from aetherfall.main import draw

    for large in (False, True):
        game = Game(seed=1234, large_text=large)
        game.enemies[0].hp -= 10
        game.toggle_overlay("stats")
        screen = pygame.Surface((1056, 848))
        draw(screen, game, pygame.font.SysFont(None, 20))
    # Help/menu advertise the key.
    assert any("stats '" in line for line in Game(seed=1).help_lines())
    menu = Game(seed=1, choosing_difficulty=True)
    assert any("' stats" in line for line in menu.difficulty_menu_lines())
    menu = handle_key(pygame.K_QUOTE, menu)
    assert menu.overlay == "stats"
