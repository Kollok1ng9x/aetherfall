"""Achievements: definitions, unlocks, persistence, overlay, toasts."""

import copy
import dataclasses
import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.achievements import (
    ACHIEVEMENTS,
    AchievementState,
    LifetimeStats,
    load_achievements,
    save_achievements,
    unlock_message,
)
from aetherfall.core.records import BestRecord, load_records, update_record
from aetherfall.core.savegame import SaveError
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    overlay_panel_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


def kill_one(game, **flags):
    enemy = game.enemies[0]
    for name, value in flags.items():
        setattr(enemy, name, value)
    enemy.hp = 0
    game._record_kills()
    return enemy


def unlock_lines(game):
    return [line for line in game.log if line.startswith("Achievement unlocked:")]


# -- definitions and pure unlock logic --------------------------------------


def test_definitions_are_well_formed():
    assert len(ACHIEVEMENTS) >= 12
    ids = [achievement.id for achievement in ACHIEVEMENTS]
    assert len(ids) == len(set(ids))
    stat_names = {item.name for item in dataclasses.fields(LifetimeStats)}
    for achievement in ACHIEVEMENTS:
        assert achievement.stat in stat_names
        assert achievement.threshold >= 1
        assert achievement.name and achievement.description


@pytest.mark.parametrize(
    "achievement", ACHIEVEMENTS, ids=[a.id for a in ACHIEVEMENTS]
)
def test_each_achievement_unlocks_exactly_at_its_threshold(achievement):
    state = AchievementState()
    setattr(state.stats, achievement.stat, achievement.threshold - 1)
    assert achievement.id not in [a.id for a in state.check()]
    setattr(state.stats, achievement.stat, achievement.threshold)
    assert achievement.id in [a.id for a in state.check()]
    assert state.is_unlocked(achievement.id)


def test_check_is_idempotent_and_deterministic():
    def build():
        state = AchievementState()
        state.stats.total_kills = 100
        state.stats.best_depth = 10
        state.stats.boss_kills = 1
        return state

    first, second = build(), build()
    newly = first.check()
    assert [a.id for a in newly] == [a.id for a in second.check()]
    # Definition order, however the stats were reached.
    order = [a.id for a in ACHIEVEMENTS]
    assert [a.id for a in newly] == sorted(
        (a.id for a in newly), key=order.index
    )
    assert first.check() == []  # never double-unlocks
    assert first.unlocked_count == len(newly)


def test_progress_lines_show_marker_goal_and_progress():
    state = AchievementState()
    state.stats.total_kills = 37
    state.check()
    lines = state.lines()
    assert len(lines) == len(ACHIEVEMENTS)
    assert any(
        line.startswith("[x] First Blood") for line in lines
    )
    assert any(
        line.startswith("[ ] Century") and "(37/100)" in line
        for line in lines
    )
    assert unlock_message(ACHIEVEMENTS[0]).startswith(
        "Achievement unlocked: First Blood"
    )


# -- persistence in the records file -----------------------------------------


def test_round_trip_preserves_records_and_vice_versa(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "hard", depth=4, kills=9, turns=37, seed=1234)
    state = AchievementState()
    state.stats.total_kills = 42
    state.check()
    assert save_achievements(path, state)
    # Records survive the achievements write...
    assert load_records(path) == {
        "hard": BestRecord(depth=4, kills=9, turns=37, seed=1234)
    }
    loaded = load_achievements(path)
    assert loaded.unlocked == state.unlocked
    assert loaded.stats.total_kills == 42
    # ...and achievements survive a later record write.
    update_record(path, "hard", depth=6, kills=1)
    assert load_achievements(path).stats.total_kills == 42
    assert load_records(path)["hard"].depth == 6
    assert not path.with_suffix(".json.tmp").exists()


def test_old_and_corrupt_files_load_as_fresh(tmp_path):
    path = tmp_path / "records.json"
    assert load_achievements(path).unlocked == []  # missing
    assert load_achievements(None).unlocked == []
    # Pre-achievements records file: records load, achievements fresh.
    update_record(path, "normal", depth=3, kills=5)
    assert "achievements" not in json.loads(path.read_text())
    assert load_achievements(path).stats == LifetimeStats()
    # Bare-mapping records file likewise.
    path.write_text('{"hard": {"depth": 4, "kills": 9}}', encoding="utf-8")
    assert load_achievements(path).unlocked == []
    assert load_records(path)["hard"].depth == 4
    # Corrupt / wrong-shaped files never raise.
    for text in ["{not json", "[]", '"text"', '{"achievements": 7}', ""]:
        path.write_text(text, encoding="utf-8")
        assert load_achievements(path).unlocked == []


def test_invalid_entries_are_skipped_valid_ones_kept(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(json.dumps({
        "format": "aetherfall-records",
        "version": 1,
        "records": {"hard": {"depth": 4, "kills": 9}},
        "achievements": {
            "unlocked": ["first_blood", "nope", "first_blood", 7],
            "stats": {
                "total_kills": 12,
                "elite_kills": -3,
                "boss_kills": True,
                "descents": "many",
                "unknown_stat": 99,
            },
        },
    }), encoding="utf-8")
    state = load_achievements(path)
    assert state.unlocked == ["first_blood"]
    assert state.stats.total_kills == 12
    assert state.stats.elite_kills == 0
    assert state.stats.boss_kills == 0
    assert state.stats.descents == 0


def test_unwritable_save_reports_false(tmp_path):
    assert not save_achievements(tmp_path, AchievementState())


# -- in-game earning ----------------------------------------------------------


def test_kill_unlocks_toasts_persists_and_never_repeats(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=42, records_path=path)
    kill_one(game)
    assert unlock_lines(game) == [
        "Achievement unlocked: First Blood — Defeat your first enemy."
    ]
    assert load_achievements(path).unlocked == ["first_blood"]
    assert load_achievements(path).stats.total_kills == 1
    game._record_kills()  # same corpse: no recount, no re-toast
    assert len(unlock_lines(game)) == 1
    assert game.achievements.stats.total_kills == 1
    # A fresh game on the same file keeps the unlock.
    fresh = Game(seed=7, records_path=path)
    assert fresh.achievements.is_unlocked("first_blood")


def test_elite_and_boss_kills_count_separately():
    game = Game(seed=42)
    kill_one(game, is_elite=True, elite_drop="health_potion")
    assert game.achievements.is_unlocked("elite_slayer")
    assert game.achievements.stats.elite_kills == 1
    boss_game = Game(seed=42)
    kill_one(boss_game, is_boss=True)
    assert boss_game.achievements.is_unlocked("boss_slayer")
    assert boss_game.achievements.stats.boss_kills == 1
    assert any("Warden Breaker" in line for line in unlock_lines(boss_game))


def test_century_and_rampage_from_lifetime_and_run_kills():
    game = Game(seed=42)
    game.achievements.stats.total_kills = 99
    game.enemies_defeated = 24
    kill_one(game)
    assert game.achievements.is_unlocked("century")
    assert game.achievements.is_unlocked("rampage")


def test_descend_unlocks_first_descent_dry_run_and_clean_sweep():
    game = Game(seed=42)
    for enemy in game.enemies:
        enemy.hp = 0
    game._record_kills()
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    for achievement_id in ("first_descent", "no_potion_floor", "floor_cleared"):
        assert game.achievements.is_unlocked(achievement_id)
    assert game.achievements.stats.descents == 1


def test_potion_floor_earns_no_dry_run():
    game = Game(seed=42)
    game.player.hp = 20
    game.use_potion()
    assert game._potions_used_this_floor
    game.player.position = game.stairs
    game.descend()
    assert game.achievements.is_unlocked("first_descent")
    assert not game.achievements.is_unlocked("no_potion_floor")
    # The next floor starts dry again.
    assert not game._potions_used_this_floor
    game.player.position = game.stairs
    game.descend()
    assert game.achievements.is_unlocked("no_potion_floor")


def test_regeneration_potion_also_counts_as_a_potion():
    game = Game(seed=42)
    game.inventory["regeneration_potion"] = 1
    game.use_regeneration_potion()
    assert game._potions_used_this_floor


def test_reaching_depth_5_on_hard_unlocks_both_depth_achievements():
    game = Game(seed=42, difficulty="hard")
    game.level = 4
    game._generate_level()
    game.player.position = game.stairs
    game.descend()
    assert game.level == 5
    assert game.achievements.is_unlocked("depth_5")
    assert game.achievements.is_unlocked("hard_depth_5")
    assert game.achievements.stats.best_hard_depth == 5


def test_daily_death_unlocks_and_share_line_stays_last(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=20261219, daily=True, records_path=path)
    game.player.hp = 0
    game._announce_death()
    assert game.achievements.is_unlocked("daily_finisher")
    assert game.achievements.stats.runs_finished == 1
    assert game.achievements.stats.daily_runs_finished == 1
    assert any("Daily Devotee" in line for line in unlock_lines(game))
    assert game.log[-1] == game.share_summary_line()
    game._announce_death()  # already announced: no double count
    assert game.achievements.stats.runs_finished == 1
    assert load_achievements(path).stats.runs_finished == 1


def test_same_seed_same_kill_same_unlocks():
    games = [Game(seed=1234), Game(seed=1234)]
    for game in games:
        kill_one(game)
    assert unlock_lines(games[0]) == unlock_lines(games[1])
    assert games[0].achievements.to_data() == games[1].achievements.to_data()


# -- save compatibility -------------------------------------------------------


def test_potion_flag_is_additive_in_saves():
    game = Game(seed=42)
    game.player.hp = 20
    game.use_potion()
    data = game.to_save_data()
    assert data["potions_used_this_floor"] is True
    assert "achievements" not in data  # lifetime state, not run state
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded._potions_used_this_floor is True
    # Older save without the field loads as a dry floor.
    del data["potions_used_this_floor"]
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded._potions_used_this_floor is False
    data["potions_used_this_floor"] = "yes"
    with pytest.raises(SaveError):
        Game.from_save_data(copy.deepcopy(data))


def test_restart_keeps_achievements_even_if_file_vanished(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=42, records_path=path)
    kill_one(game)
    path.unlink()
    fresh = handle_key(pygame.K_r, game)
    assert fresh.choosing_difficulty
    assert fresh.achievements.is_unlocked("first_blood")
    assert fresh.achievements.stats.total_kills == 1


# -- overlay, menu, keys -------------------------------------------------------


def test_achievements_overlay_from_menu_and_in_game_is_free():
    assert DEFAULT_KEYBINDINGS["achievements"] == (pygame.K_COMMA,)
    game = Game(seed=42, choosing_difficulty=True)
    assert any(
        "O achievements" in line for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_o, game)
    assert game.overlay == "achievements" and game.choosing_difficulty
    text = "\n".join(game.overlay_lines())
    assert "Achievements — 0 of" in text
    assert "[ ] First Blood" in text
    assert ", or Esc closes" in text
    handle_key(pygame.K_o, game)
    assert game.overlay is None
    handle_key(pygame.K_2, game)  # run start still works
    turns = game.turn_count
    handle_key(pygame.K_COMMA, game)
    assert game.overlay == "achievements"
    handle_key(pygame.K_i, game)  # switch overlays, still free
    assert game.overlay == "inventory"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None and game.turn_count == turns


def test_achievements_key_is_remappable_and_in_help():
    bindings, errors = apply_keybinding_overrides({"achievements": "y"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_COMMA, game)  # old key no longer opens it
    assert game.overlay is None
    handle_key(pygame.K_y, game)
    assert game.overlay == "achievements"
    assert any("Achievements Y" in line for line in game.help_lines())
    assert any("Achievements ," in line for line in Game(seed=42).help_lines())


@pytest.mark.parametrize("large_text", [False, True])
def test_achievements_lines_fit_panel_and_render(large_text):
    game = Game(seed=42, large_text=large_text)
    game.achievements.stats.total_kills = 100
    game.achievements.check()
    lines = game.achievements_lines()
    font = pygame.font.SysFont(None, 24 if large_text else 20, bold=large_text)
    (left, top, width, height), spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
    assert height >= 40 + len(lines) * spacing
    for line in lines:
        assert font.size(line)[0] <= width - 48, line
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    game.overlay = "achievements"
    draw(screen, game, pygame.font.SysFont(None, 20))
