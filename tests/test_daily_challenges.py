"""Daily challenge modifiers: rotation, effects, best, save/load."""

import copy
import itertools
import json
import os
from datetime import date, timedelta

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.daily_challenges import (
    DAILY_MODIFIERS,
    date_from_daily_seed,
    elite_settings_for_modifier,
    modifier_for_date,
    modifier_for_key,
    modifier_max_hp,
)
from aetherfall.core.elites import EliteSettings
from aetherfall.core.records import (
    load_daily_records,
    load_history,
    update_record,
)
from aetherfall.main import Game, SaveError, draw, handle_key

# Rotation anchors (ordinal % 4): fragile, dry, surge, swarm.
FRAGILE_DAY = date(2026, 12, 18)
DRY_DAY = date(2026, 12, 19)
SURGE_DAY = date(2026, 12, 20)
SWARM_DAY = date(2026, 12, 21)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def daily_game(day, **kwargs):
    game = Game(seed=7, choosing_difficulty=True, **kwargs)
    game.start_daily(day)
    return game


def test_rotation_is_pure_and_consecutive_days_differ():
    assert modifier_for_date(FRAGILE_DAY).key == "fragile"
    assert modifier_for_date(DRY_DAY).key == "dry_run"
    assert modifier_for_date(SURGE_DAY).key == "elite_surge"
    assert modifier_for_date(SWARM_DAY).key == "swarm"
    keys = [
        modifier_for_date(date(2026, 1, 1) + timedelta(days=i)).key
        for i in range(60)
    ]
    assert all(a != b for a, b in itertools.pairwise(keys))
    assert set(keys) == {m.key for m in DAILY_MODIFIERS}
    # Same date next cycle of the rotation, leap years included.
    assert modifier_for_date(DRY_DAY + timedelta(days=4)).key == "dry_run"


def test_date_from_daily_seed_round_trip_and_rejects_plain_seeds():
    assert date_from_daily_seed(20261219) == DRY_DAY
    assert date_from_daily_seed(20240229) == date(2024, 2, 29)
    for bad in (42, 20261301, 20260230, -20261219, "20261219", True, None):
        assert date_from_daily_seed(bad) is None
    assert modifier_for_key("nope") is None
    assert modifier_for_key(None) is None


def test_menu_previews_challenge_and_best(tmp_path):
    path = tmp_path / "records.json"
    update_record(
        path, "normal", depth=3, kills=9, seed=20261219,
        hero_class="wanderer",
        daily_date=DRY_DAY.isoformat(), daily_modifier="dry_run",
    )
    game = Game(seed=7, choosing_difficulty=True, records_path=path)
    game.start_daily(DRY_DAY)
    lines = game.difficulty_menu_lines()
    assert any(
        "Daily challenge (D): Dry Run — no healing potions. "
        "Best today: best: depth 3, 9 kills (Dry Run)." in line
        for line in lines
    )
    # Preview exists before D is pressed too (today's challenge).
    fresh = Game(seed=7, choosing_difficulty=True, records_path=path)
    assert any("Daily challenge (D):" in line
               for line in fresh.difficulty_menu_lines())
    # Menu lines still fit unwrapped at normal text size.
    font = pygame.font.SysFont(None, 20)
    for line in lines:
        assert font.size(line)[0] <= 804, line


def test_fragile_halves_max_hp_for_every_class():
    for hero_class, base in (
        ("wanderer", 40), ("warden", 46), ("pyromancer", 36)
    ):
        game = daily_game(FRAGILE_DAY, hero_class=hero_class)
        assert game.player.max_hp == base // 2
        assert game.player.hp == base // 2
        assert any(f"{base // 2} HP" in line
                   for line in game.difficulty_menu_lines())
        game.choose_difficulty("normal")
        assert game.player.max_hp == base // 2  # not double-halved
    assert modifier_max_hp(41, modifier_for_key("fragile")) == 21
    assert modifier_max_hp(40, None) == 40
    # Manual seed entry restores the full hero.
    game = daily_game(FRAGILE_DAY)
    game.enter_seed("1234")
    assert game.player.max_hp == 40 and game.daily_modifier is None


def test_dry_run_blocks_healing_potions_for_free():
    game = daily_game(DRY_DAY)
    game.choose_difficulty("normal")
    game.player.hp = 10
    potions = game.inventory["health_potion"]
    turns = game.turn_count
    game.use_potion()
    assert game.player.hp == 10
    assert game.inventory["health_potion"] == potions
    assert game.turn_count == turns
    assert "Dry Run" in game.log[-1]
    assert "DRY RUN" in game.hud_lines()[2]
    # Regeneration potions and shrines are not healing potions.
    game.inventory["regeneration_potion"] = 1
    game.use_regeneration_potion()
    assert game.turn_count == turns + 1


def test_elite_surge_doubles_chance_capped():
    base = EliteSettings(chance=0.12)
    surged = elite_settings_for_modifier(
        base, modifier_for_key("elite_surge")
    )
    assert surged.chance == pytest.approx(0.24)
    hot = elite_settings_for_modifier(
        EliteSettings(chance=0.4), modifier_for_key("elite_surge")
    )
    assert hot.chance == 0.5
    assert elite_settings_for_modifier(base, None) is base
    assert elite_settings_for_modifier(
        base, modifier_for_key("swarm")
    ) is base
    # In game: surge floors spawn at least as many elites over seeds.
    def elites(modifier):
        total = 0
        for seed in range(40):
            game = Game(
                seed=seed, daily=True, daily_modifier=modifier,
                daily_date=SURGE_DAY,
            )
            game.level = 4
            game._generate_level()
            total += sum(e.is_elite for e in game.enemies)
        return total
    assert elites("elite_surge") > elites("dry_run")


def test_swarm_adds_one_enemy_per_spawn_room():
    plain = Game(seed=20261221, difficulty="normal")
    swarm = daily_game(SWARM_DAY)
    swarm.choose_difficulty("normal")
    assert swarm.seed == plain.seed
    assert len(swarm.enemies) > len(plain.enemies)
    # Layout/traps are the plain seed's; only spawns grew (item
    # tiles may shift around the extra enemies, kinds do not).
    assert swarm.grid == plain.grid
    assert swarm.stairs == plain.stairs
    assert sorted(i.key for i in swarm.items) == sorted(
        i.key for i in plain.items
    )


def test_daily_best_record_lifecycle(tmp_path):
    path = tmp_path / "records.json"
    first = update_record(
        path, "normal", depth=3, kills=9, turns=50, seed=20261219,
        hero_class="wanderer",
        daily_date="2026-12-19", daily_modifier="dry_run",
    )
    assert first.is_new_daily_best and first.saved
    worse = update_record(
        path, "hard", depth=2, kills=99, seed=20261219,
        daily_date="2026-12-19", daily_modifier="dry_run",
    )
    assert not worse.is_new_daily_best
    better_kills = update_record(
        path, "hard", depth=3, kills=10, seed=20261219,
        hero_class="warden",
        daily_date="2026-12-19", daily_modifier="dry_run",
    )
    assert better_kills.is_new_daily_best
    records = load_daily_records(path)
    assert records["2026-12-19"].kills == 10
    assert records["2026-12-19"].difficulty == "hard"
    # A different date is its own best; overall bests still compete.
    other = update_record(
        path, "normal", depth=1, kills=0, seed=20261220,
        daily_date="2026-12-20", daily_modifier="elite_surge",
    )
    assert other.is_new_daily_best
    assert set(load_daily_records(path)) == {"2026-12-19", "2026-12-20"}
    # Junk daily claims never compete or crash.
    junk = update_record(
        path, "normal", depth=9, kills=9,
        daily_date="not-a-date", daily_modifier="dry_run",
    )
    assert not junk.is_new_daily_best
    junk = update_record(
        path, "normal", depth=9, kills=9,
        daily_date="2026-12-19", daily_modifier="nope",
    )
    assert not junk.is_new_daily_best


def test_daily_records_preserved_and_pruned(tmp_path):
    path = tmp_path / "records.json"
    for i in range(70):
        day = date(2026, 1, 1) + timedelta(days=i)
        update_record(
            path, "normal", depth=2, kills=1,
            daily_date=day.isoformat(),
            daily_modifier=modifier_for_date(day).key,
        )
    records = load_daily_records(path)
    assert len(records) == 60
    assert min(records) == "2026-01-11"
    # A plain (non-daily) record write preserves daily bests.
    update_record(path, "hard", depth=8, kills=8)
    assert len(load_daily_records(path)) == 60
    # Corrupt daily entries are skipped, valid ones kept.
    data = json.loads(path.read_text())
    data["daily_records"]["2026-02-01"] = {"modifier": "nope"}
    data["daily_records"]["bogus"] = data["daily_records"]["2026-03-01"]
    path.write_text(json.dumps(data))
    assert "2026-02-01" not in load_daily_records(path)
    assert load_daily_records(path)


def test_death_records_daily_best_history_and_share_line(tmp_path):
    path = tmp_path / "records.json"
    game = daily_game(DRY_DAY, records_path=path)
    game.choose_difficulty("normal")
    game.level = 4
    game.enemies_defeated = 7
    game.player.hp = 0
    game._announce_death()
    record = load_daily_records(path)["2026-12-19"]
    assert (record.depth, record.kills, record.modifier) == (
        4, 7, "dry_run"
    )
    assert "New daily best (Dry Run)!" in game.run_summary()
    assert game.share_summary_line().endswith("| daily Dry Run")
    history = load_history(tmp_path / "history.json")
    assert history[0].daily_modifier == "dry_run"
    assert "daily Dry Run" in history[0].describe("Normal", "Wanderer")
    assert any("Daily best 2026-12-19 (Dry Run): depth 4, 7 kills"
               in line for line in game.records_lines())


def test_save_load_modifier_and_old_saves(tmp_path):
    game = daily_game(FRAGILE_DAY)
    game.choose_difficulty("normal")
    data = game.to_save_data()
    assert data["daily_modifier"] == "fragile"
    assert data["daily_date"] == "2026-12-18"
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.daily_modifier.key == "fragile"
    assert loaded.daily_date == FRAGILE_DAY
    assert loaded.player.max_hp == 20
    # Pre-challenge daily save: no modifier, exactly as played.
    legacy = copy.deepcopy(data)
    del legacy["daily_modifier"], legacy["daily_date"]
    loaded = Game.from_save_data(legacy)
    assert loaded.daily and loaded.daily_modifier is None
    # Unknown modifier / bad date are corrupt saves.
    corrupt = copy.deepcopy(data)
    corrupt["daily_modifier"] = "nope"
    with pytest.raises(SaveError, match="daily_modifier"):
        Game.from_save_data(corrupt)
    corrupt = copy.deepcopy(data)
    corrupt["daily_date"] = "18/12/2026"
    with pytest.raises(SaveError, match="daily_date"):
        Game.from_save_data(corrupt)
    # Modifier without the daily flag is ignored, not a free twist.
    plain = copy.deepcopy(data)
    plain["daily"] = False
    loaded = Game.from_save_data(plain)
    assert not loaded.daily and loaded.daily_modifier is None


def test_cli_daily_derives_modifier_from_seed():
    game = Game(seed=20261220, daily=True, choosing_difficulty=True)
    assert game.daily_date == SURGE_DAY
    assert game.daily_modifier.key == "elite_surge"
    # A plain seed never invents a challenge.
    game = Game(seed=20261220, choosing_difficulty=True)
    assert game.daily_modifier is None and game.daily_date is None


def test_restart_and_load_keep_daily_records(tmp_path):
    path = tmp_path / "records.json"
    game = daily_game(DRY_DAY, records_path=path)
    game.choose_difficulty("normal")
    fresh = handle_key(pygame.K_r, game)
    assert not fresh.daily and fresh.daily_modifier is None
    assert fresh.daily_records == game.daily_records
    assert any("Daily challenge (D):" in line
               for line in fresh.difficulty_menu_lines())


def test_draw_daily_menu_and_game():
    screen = pygame.display.set_mode((1056, 848))
    font = pygame.font.SysFont(None, 20)
    for day in (FRAGILE_DAY, DRY_DAY, SURGE_DAY, SWARM_DAY):
        for large in (False, True):
            game = daily_game(day, large_text=large)
            draw(screen, game, font, now_ms=5000)
            game.choose_difficulty("normal")
            draw(screen, game, font, now_ms=5000)
            assert game.daily_modifier.hud_tag in " ".join(
                game.hud_lines()
            )
