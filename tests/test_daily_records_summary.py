"""Daily run reporting: victory in daily records, the summary's
daily line, and the records screen's today status.

The daily seed/menu/CLI machinery itself is covered by
test_daily.py and test_daily_challenges.py; this file pins the
reporting layer added on top of it.
"""

import json
import os
from datetime import date, timedelta

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.records import (
    DailyRecord,
    append_history,
    load_daily_records,
    update_record,
)
from aetherfall.core.run_summary import RunSummary, run_summary_lines
from aetherfall.core.seeds import MAX_SEED, daily_seed
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    overlay_panel_rect,
)

DRY_DAY = date(2026, 12, 19)  # a Dry Run day (see test_daily_challenges)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


# -- seed derivation spot-check -------------------------------------


def test_daily_seed_range_spot_check():
    # Same date, same seed, every time; a year of consecutive days
    # never repeats a seed and always stays in the entered range.
    start = date(2026, 1, 1)
    seeds = [daily_seed(start + timedelta(days=i)) for i in range(365)]
    assert len(set(seeds)) == 365
    assert all(0 <= seed <= MAX_SEED for seed in seeds)
    assert daily_seed(DRY_DAY) == daily_seed(DRY_DAY) == 20261219


# -- daily records keep the victory ---------------------------------


def _offer_daily(path, day, *, depth, kills, victory=False):
    return update_record(
        path,
        "normal",
        depth=depth,
        kills=kills,
        turns=100,
        seed=daily_seed(day),
        hero_class="wanderer",
        victory=victory,
        daily_date=day.isoformat(),
        daily_modifier="dry_run",
    )


def test_daily_victory_is_stored_and_round_trips(tmp_path):
    path = tmp_path / "records.json"
    update = _offer_daily(path, DRY_DAY, depth=16, kills=40, victory=True)
    assert update.is_new_daily_best
    record = load_daily_records(path)[DRY_DAY.isoformat()]
    assert record.victory is True
    assert record.describe() == "depth 16, 40 kills, won"
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["daily_records"][DRY_DAY.isoformat()]["victory"] is True


def test_daily_victory_outranks_depth(tmp_path):
    path = tmp_path / "records.json"
    _offer_daily(path, DRY_DAY, depth=22, kills=90)
    # A shallower victory replaces the deeper non-victory best...
    update = _offer_daily(path, DRY_DAY, depth=16, kills=40, victory=True)
    assert update.is_new_daily_best
    record = load_daily_records(path)[DRY_DAY.isoformat()]
    assert (record.depth, record.victory) == (16, True)
    # ...and a deeper non-victory run does not take the day back.
    update = _offer_daily(path, DRY_DAY, depth=30, kills=200)
    assert not update.is_new_daily_best
    record = load_daily_records(path)[DRY_DAY.isoformat()]
    assert (record.depth, record.victory) == (16, True)
    # A better victory (same depth, more kills) still replaces it.
    update = _offer_daily(path, DRY_DAY, depth=16, kills=41, victory=True)
    assert update.is_new_daily_best


def test_daily_record_without_victory_stays_byte_additive(tmp_path):
    path = tmp_path / "records.json"
    _offer_daily(path, DRY_DAY, depth=9, kills=12)
    raw = json.loads(path.read_text(encoding="utf-8"))
    entry = raw["daily_records"][DRY_DAY.isoformat()]
    assert "victory" not in entry  # omitted when not won, as before
    record = load_daily_records(path)[DRY_DAY.isoformat()]
    assert record.victory is False
    assert record.describe() == "depth 9, 12 kills"


def test_old_daily_records_load_as_not_won(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(
        json.dumps(
            {
                "format": "aetherfall-records",
                "version": 1,
                "records": {},
                "daily_records": {
                    "2026-12-19": {
                        "modifier": "dry_run",
                        "difficulty": "normal",
                        "hero_class": "wanderer",
                        "depth": 9,
                        "kills": 12,
                        "turns": 100,
                        "seed": 20261219,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    record = load_daily_records(path)["2026-12-19"]
    assert record.victory is False


def test_daily_record_beats_contract():
    won = DailyRecord(
        date="2026-12-19", modifier="dry_run", difficulty="normal",
        hero_class="wanderer", depth=16, kills=40, victory=True,
    )
    deep = DailyRecord(
        date="2026-12-19", modifier="dry_run", difficulty="normal",
        hero_class="wanderer", depth=30, kills=200,
    )
    assert won.beats(deep) and not deep.beats(won)
    assert deep.beats(None) and won.beats(None)


# -- the summary names the daily run --------------------------------

LABELS = {
    "turns": "Turns",
    "time": "Time",
    "kills": "Enemies defeated",
    "damage_dealt": "Damage dealt",
    "damage_taken": "Damage taken",
    "gold": "Gold earned",
    "items": "Items used",
    "bosses": "Bosses defeated",
    "relics": "Relics collected",
    "fonts": "Aether Fonts channeled",
    "vaults": "Sealed Vaults opened",
    "cursed": "Cursed floors survived",
    "score": "Score",
    "seed": "Seed",
}


def _summary(**overrides):
    data = {
        "title": "Run summary",
        "outcome": "Fallen at depth 7",
        "hero_line": "Wanderer · Normal",
        "depth_label": "Depth reached",
        "depth": 7,
        "turns": 321,
        "duration": "9:41",
        "kills": 54,
        "damage_dealt": 901,
        "damage_taken": 233,
        "items_used": 6,
        "gold_earned": 187,
        "bosses_defeated": 1,
        "relics_taken": 2,
        "fonts_channeled": 0,
        "vaults_opened": 0,
        "cursed_floors_survived": 0,
        "hero_level_line": "Hero level 4 (Rank D)",
        "score": None,
        "seed": 20261219,
        "footer": "Esc closes.",
    }
    data.update(overrides)
    return RunSummary(**data)


def test_summary_daily_line_replaces_seed_row():
    plain = run_summary_lines(_summary(), LABELS)
    daily = run_summary_lines(
        _summary(daily_line="Daily run: 2026-12-19 (seed 20261219)"),
        LABELS,
    )
    assert len(daily) == len(plain)  # the panel budget never grows
    assert daily[-2] == "Daily run: 2026-12-19 (seed 20261219)"
    assert "Seed: 20261219" not in daily
    assert plain[-2] == "Seed: 20261219"


def _daily_game(day=DRY_DAY, **kwargs):
    game = Game(seed=7, choosing_difficulty=True, **kwargs)
    game.start_daily(day)
    game.choose_difficulty("normal")
    return game


def test_game_summary_marks_daily_run_with_date():
    game = _daily_game()
    game.player.hp = 0
    game._announce_death()
    lines = game.summary_lines()
    assert "Daily run: 2026-12-19 (seed 20261219)" in lines
    assert "Seed: 20261219" not in lines
    # A non-daily run of the same shape keeps the plain seed row.
    other = Game(seed=20261219, difficulty="normal")
    other.player.hp = 0
    other._announce_death()
    other_lines = other.summary_lines()
    assert "Seed: 20261219" in other_lines
    assert not any("Daily run" in line for line in other_lines)
    assert len(lines) == len(other_lines)


@pytest.mark.parametrize("lang", ["en", "pt", "es"])
@pytest.mark.parametrize("large_text", [False, True])
def test_daily_summary_layout_fits(lang, large_text):
    game = Game(
        seed=daily_seed(DRY_DAY), daily=True,
        lang=lang, large_text=large_text,
    )
    assert game.daily_date == DRY_DAY
    game.level = 27
    game.turn_count = 12345
    game.enemies_defeated = 987
    stats = game.run_stats
    stats.gold_earned = 123456
    stats.bosses_defeated = 6
    stats.relics_taken = 4
    stats.fonts_channeled = 3
    stats.vaults_opened = 2
    stats.cursed_floors_survived = 5
    game.victory_achieved = True  # banked, then fell: score row too
    game.player.hp = 0
    game._announce_death()
    lines = game.summary_lines()
    assert len(lines) == 20  # every row, daily line included
    assert any("2026-12-19" in line for line in lines)
    (left, top, width, height), _spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= (
        GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT
    )
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    for line in lines:
        assert font.size(line)[0] <= width - 48, line


# -- the records screen shows today's status -------------------------


def _game_with_daily_records(tmp_path, entries, **kwargs):
    path = tmp_path / "records.json"
    for day, depth, kills, victory in entries:
        _offer_daily(path, day, depth=depth, kills=kills, victory=victory)
    return Game(seed=1, records_path=path, **kwargs)


def test_today_line_none_without_any_daily_history(tmp_path):
    game = Game(seed=1, records_path=tmp_path / "records.json")
    assert game.daily_today_line() is None
    assert not any(
        "Daily today" in line for line in game.records_lines()
    )


def test_today_line_not_attempted(tmp_path):
    game = _game_with_daily_records(
        tmp_path, [(DRY_DAY, 4, 7, False)]
    )
    today = date.today()
    line = game.daily_today_line()
    assert line is not None
    assert line.startswith(f"Daily today {today.isoformat()} (")
    assert line.endswith("not attempted yet")
    # And it rides along on the records screen itself.
    assert line in game.records_lines()


def test_today_line_covered_by_latest_when_today_is_latest(tmp_path):
    today = date.today()
    game = _game_with_daily_records(tmp_path, [(today, 6, 20, False)])
    assert game.daily_today_line() is None
    text = "\n".join(game.records_lines())
    assert f"Daily best {today.isoformat()}" in text


def test_today_line_shows_todays_best_and_victory(tmp_path):
    today = date.today()
    future = today + timedelta(days=30)
    game = _game_with_daily_records(
        tmp_path, [(today, 16, 40, True), (future, 3, 5, False)]
    )
    line = game.daily_today_line()
    assert line is not None
    assert line.startswith(f"Daily today {today.isoformat()} (")
    assert "depth 16, 40 kills, won" in line
    assert line in game.records_lines()


def test_records_screen_daily_victory_shows_won(tmp_path):
    today = date.today()
    game = _game_with_daily_records(tmp_path, [(today, 16, 40, True)])
    text = "\n".join(game.records_lines())
    assert f"Daily best {today.isoformat()}" in text
    assert "depth 16, 40 kills, won" in text


def test_today_line_costs_one_history_row(tmp_path):
    history_path = tmp_path / "history.json"
    for seed in range(15):
        append_history(
            history_path, "normal", depth=2, kills=seed,
            turns=10 + seed, seed=1000 + seed, date="2026-12-19",
        )
    game = _game_with_daily_records(
        tmp_path, [(DRY_DAY, 4, 7, False)], history_path=history_path,
    )
    text = "\n".join(game.records_lines())
    assert "9 of 15 kept" in text  # one row spent on the today line


@pytest.mark.parametrize("large_text", [False, True])
def test_records_lines_with_today_line_fit_panel(tmp_path, large_text):
    history_path = tmp_path / "history.json"
    for seed in range(20):
        append_history(
            history_path, "hard", depth=12, kills=99, turns=999,
            seed=2147483647 - seed, date="2026-12-19",
        )
    game = _game_with_daily_records(
        tmp_path, [(DRY_DAY, 4, 7, False)],
        history_path=history_path, large_text=large_text,
    )
    lines = game.records_lines()
    assert any("Daily today" in line for line in lines)
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    (left, top, width, height), spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
    assert height >= 40 + len(lines) * spacing
    for line in lines:
        assert font.size(line)[0] <= width - 48, line
