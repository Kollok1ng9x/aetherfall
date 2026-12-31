"""Hall of Fame: victorious runs remembered in the records file.

An additive ``hall_of_fame`` list in records.json remembers the
most recent twenty runs that *ended in victory* — hero class and
level, difficulty, depth, score, the relic carried at the end, the
date, and the mode marks (run mode, ascension, ironman, daily).
Deaths never enter the hall, including a banked victory that
continues endless and later falls. Older records files load with
an empty hall, and the records overlay shows the newest three
entries (or the empty line) in all three languages.
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.i18n import STRINGS, translate
from aetherfall.core.records import (
    HALL_OF_FAME_LIMIT,
    HallOfFameEntry,
    append_hall_of_fame,
    load_hall_of_fame,
    load_records,
    update_record,
)
from aetherfall.core.run_modes import VICTORY_DEPTH
from aetherfall.main import Game, overlay_panel_rect


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _offer(path, difficulty="normal", **kwargs):
    kwargs.setdefault("depth", VICTORY_DEPTH)
    kwargs.setdefault("kills", 40)
    return append_hall_of_fame(path, difficulty, **kwargs)


# -- storage -----------------------------------------------------------------


def test_append_round_trips_every_field(tmp_path):
    path = tmp_path / "records.json"
    entries, saved = _offer(
        path,
        hero_class="stormcaller",
        hero_level=7,
        turns=812,
        score=20499,
        mode="endless",
        relics=("Ember Heart",),
        ascension=3,
        ironman=True,
        daily_modifier="fragile",
        date="2026-12-31",
    )
    assert saved
    assert entries == load_hall_of_fame(path)
    (entry,) = entries
    assert entry == HallOfFameEntry(
        date="2026-12-31",
        hero_class="stormcaller",
        hero_level=7,
        difficulty="normal",
        depth=VICTORY_DEPTH,
        kills=40,
        turns=812,
        score=20499,
        mode="endless",
        relics=("Ember Heart",),
        ascension=3,
        ironman=True,
        daily_modifier="fragile",
    )


def test_newest_first(tmp_path):
    path = tmp_path / "records.json"
    _offer(path, date="2026-12-30", kills=1)
    _offer(path, date="2026-12-31", kills=2)
    hall = load_hall_of_fame(path)
    assert [entry.kills for entry in hall] == [2, 1]


def test_cap_drops_the_oldest(tmp_path):
    path = tmp_path / "records.json"
    for index in range(HALL_OF_FAME_LIMIT + 5):
        _offer(path, kills=index, date="2026-12-31")
    hall = load_hall_of_fame(path)
    assert len(hall) == HALL_OF_FAME_LIMIT
    # The five oldest offers (kills 0..4) fell off the end.
    assert hall[0].kills == HALL_OF_FAME_LIMIT + 4
    assert hall[-1].kills == 5


def test_old_records_file_loads_with_empty_hall(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=5, kills=12)
    assert load_hall_of_fame(path) == []
    # A missing or corrupt file is an empty hall too, never a crash.
    assert load_hall_of_fame(tmp_path / "absent.json") == []
    path.write_text("{ not json", encoding="utf-8")
    assert load_hall_of_fame(path) == []


def test_invalid_entries_are_skipped_on_load(tmp_path):
    path = tmp_path / "records.json"
    good = {
        "date": "2026-12-31", "hero_class": "wanderer",
        "hero_level": 3, "difficulty": "normal", "depth": 15,
        "kills": 9, "turns": 100,
    }
    bad_variants = [
        {**good, "difficulty": "nightmare"},
        {**good, "hero_class": "necromancer"},
        {**good, "hero_level": 0},
        {**good, "depth": 0},
        {**good, "date": "31-12-2026"},
        {**good, "relics": "Ember Heart"},
        {**good, "ascension": 99},
        {**good, "ironman": "yes"},
        {**good, "daily_modifier": "unknown"},
        "not a dict",
    ]
    path.write_text(
        json.dumps({"hall_of_fame": [*bad_variants, good]}),
        encoding="utf-8",
    )
    hall = load_hall_of_fame(path)
    assert len(hall) == 1
    assert hall[0].kills == 9


def test_append_rejects_unknown_run_identity(tmp_path):
    path = tmp_path / "records.json"
    for kwargs in (
        {"difficulty": "nightmare"},
        {"hero_class": "necromancer"},
        {"mode": "blitz"},
        {"daily_modifier": "unknown"},
    ):
        difficulty = kwargs.pop("difficulty", "normal")
        entries, saved = _offer(path, difficulty, **kwargs)
        assert entries == [] and not saved
    assert load_hall_of_fame(path) == []


def test_append_preserves_records_and_record_writes_preserve_hall(
    tmp_path,
):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=5, kills=12)
    _offer(path, date="2026-12-31")
    # The best survived the hall append...
    assert load_records(path)["normal"].depth == 5
    # ...and a later record write passes the hall through.
    update_record(path, "normal", depth=20, kills=99)
    assert load_records(path)["normal"].depth == 20
    assert len(load_hall_of_fame(path)) == 1


def test_append_preserves_achievements_section(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(
        json.dumps({
            "format": "aetherfall-records", "version": 1,
            "records": {}, "achievements": {"kills": 3},
        }),
        encoding="utf-8",
    )
    _offer(path, date="2026-12-31")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["achievements"] == {"kills": 3}
    assert len(data["hall_of_fame"]) == 1


def test_describe_names_class_level_depth_score_date_and_marks():
    entry = HallOfFameEntry(
        date="2026-12-31", hero_class="wanderer", hero_level=7,
        difficulty="normal", depth=15, kills=40, score=20499,
        mode="endless", relics=("Ember Heart",), ascension=3,
        ironman=True, daily_modifier="fragile",
    )
    text = entry.describe("Normal", "Wanderer")
    assert text.startswith("2026-12-31 Wanderer Lv 7 (Normal):")
    assert "depth 15" in text and "40 kills" in text
    assert "20499 pts" in text
    assert "Endless" in text and "A3" in text and "Ironman" in text
    assert "daily Fragile" in text
    assert text.endswith("· Ember Heart")
    # A plain Expedition win carries no marks and no relic tail.
    plain = HallOfFameEntry(
        date="2026-12-30", hero_class="warden", hero_level=5,
        difficulty="hard", depth=15, kills=1, score=16025,
    )
    text = plain.describe("Hard", "Warden")
    assert "1 kill," in text
    assert "Ironman" not in text and "·" not in text


# -- game flow -----------------------------------------------------------------


def _win(game):
    """Clear depth 15 and leave the victory pending (test helper)."""
    game.level = VICTORY_DEPTH - 1
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 0
    game.player.position = game.stairs
    game.descend()
    if game.pending_talents:
        game.choose_talent(0)
    assert game.victory_pending and game.victory_achieved


def _game(tmp_path, **kwargs):
    return Game(
        records_path=tmp_path / "records.json",
        history_path=tmp_path / "history.json",
        **kwargs,
    )


def test_victory_appends_entry_with_run_state(tmp_path):
    game = _game(tmp_path, seed=7)
    game.relic_key = "ember_heart"
    _win(game)
    assert game.finish_victory()
    hall = load_hall_of_fame(tmp_path / "records.json")
    (entry,) = hall
    assert entry.hero_class == game.hero_class
    assert entry.hero_level == game.hero_level
    assert entry.difficulty == game.difficulty
    assert entry.depth == VICTORY_DEPTH
    assert entry.kills == game.enemies_defeated
    assert entry.turns == game.turn_count
    assert entry.score == game.score
    assert entry.mode == "expedition"
    assert entry.relics == ("Ember Heart",)
    assert entry.date  # stamped with the finish date
    # The in-memory hall matches the file for the records screen.
    assert game.hall_of_fame == hall


def test_victory_without_relic_records_no_relic(tmp_path):
    game = _game(tmp_path, seed=7)
    _win(game)
    assert game.finish_victory()
    (entry,) = load_hall_of_fame(tmp_path / "records.json")
    assert entry.relics == ()


def test_death_never_enters_the_hall(tmp_path):
    game = _game(tmp_path, seed=8)
    game.player.hp = 0
    game._announce_death()
    assert load_hall_of_fame(tmp_path / "records.json") == []


def test_banked_victory_then_death_never_enters_the_hall(tmp_path):
    game = _game(tmp_path, seed=9)
    _win(game)
    assert game.continue_endless()
    game.player.hp = 0
    game._announce_death()
    assert game.victory_achieved  # the win was banked...
    # ...but the run ended in death, so the hall stays empty.
    assert load_hall_of_fame(tmp_path / "records.json") == []


def test_ironman_victory_carries_the_mark(tmp_path):
    game = _game(tmp_path, seed=7, ironman=True)
    _win(game)
    assert game.finish_victory()
    (entry,) = load_hall_of_fame(tmp_path / "records.json")
    assert entry.ironman


# -- records screen ------------------------------------------------------------


def test_records_lines_empty_hall_line(tmp_path):
    game = _game(tmp_path, seed=1)
    lines = game.records_lines()
    assert any("Hall of Fame" in line for line in lines)
    assert "No victories yet — the hall awaits." in lines


def test_records_lines_show_newest_entries(tmp_path):
    path = tmp_path / "records.json"
    _offer(path, kills=1, date="2026-12-29", relics=("Ember Heart",))
    _offer(path, kills=2, date="2026-12-30")
    _offer(path, kills=3, date="2026-12-31")
    _offer(path, kills=4, date="2026-12-31")
    game = _game(tmp_path, seed=1)
    lines = game.records_lines()
    hall_at = next(
        index for index, line in enumerate(lines) if "Hall of Fame" in line
    )
    shown = lines[hall_at + 1:hall_at + 4]
    # Three newest, newest first; the oldest of the four is cut,
    # relic tail and all.
    assert "4 kills" in shown[0] and "2 kills" in shown[2]
    assert not any("1 kill," in line for line in lines)
    assert not any("Ember Heart" in line for line in lines)


def test_records_lines_hall_entries_trade_history_rows(tmp_path):
    from aetherfall.core.records import append_history

    history_path = tmp_path / "history.json"
    for seed in range(15):
        append_history(
            history_path, "normal", depth=2, kills=seed,
            turns=10 + seed, seed=1000 + seed, date="2026-12-19",
        )
    path = tmp_path / "records.json"
    for index in range(3):
        _offer(path, kills=index, date="2026-12-31")
    game = Game(seed=1, records_path=path, history_path=history_path)
    text = "\n".join(game.records_lines())
    # Three hall entries cost three of the ten history rows.
    assert "7 of 15 kept" in text


@pytest.mark.parametrize("large_text", [False, True])
def test_records_lines_with_full_hall_fit_panel(tmp_path, large_text):
    from aetherfall.core.records import append_history

    history_path = tmp_path / "history.json"
    for seed in range(20):
        append_history(
            history_path, "hard", depth=12, kills=99, turns=999,
            seed=2147483647 - seed, date="2026-12-19",
        )
    path = tmp_path / "records.json"
    for index in range(HALL_OF_FAME_LIMIT):
        _offer(
            path, "hard", kills=index, hero_level=9, score=99999,
            relics=("Pilgrim's Bell",), ascension=6, ironman=True,
            date="2026-12-31",
        )
    game = Game(
        seed=1, records_path=path, history_path=history_path,
        large_text=large_text,
    )
    lines = game.records_lines()
    (left, top, width, height), _spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, TILE_SIZE

    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE


# -- i18n ----------------------------------------------------------------------


def test_hall_strings_exist_in_all_languages():
    for key in ("records_hall_title", "records_hall_empty"):
        for language in ("en", "pt", "es"):
            assert STRINGS[language][key].strip()
    assert translate("es", "records_hall_empty") != translate(
        "en", "records_hall_empty"
    )
    assert translate("pt", "records_hall_empty") != translate(
        "en", "records_hall_empty"
    )


@pytest.mark.parametrize(
    "language,fragment",
    [("pt", "Salão da Fama"), ("es", "Salón de la Fama")],
)
def test_records_lines_localize_the_hall(tmp_path, language, fragment):
    game = _game(tmp_path, seed=1, lang=language)
    lines = game.records_lines()
    assert any(fragment in line for line in lines)
    assert translate(language, "records_hall_empty") in lines
