"""Local leaderboard: scoring, ranking, name prompt, export/import."""

import json

import pygame
import pytest

from aetherfall.core.leaderboard import (
    LEADERBOARD_LIMIT,
    LeaderboardEntry,
    add_entry,
    default_leaderboard_path,
    export_leaderboard,
    filter_entries,
    import_leaderboard,
    load_leaderboard,
    load_leaderboard_state,
    merge_entries,
    qualifies,
    sanitize_name,
    save_leaderboard,
    score_run,
)
from aetherfall.main import Game, handle_key, overlay_panel_rect, parse_cli_args


def entry(name="Luiz", depth=5, kills=10, **kwargs):
    kwargs.setdefault("date", "2026-12-19")
    return LeaderboardEntry(name=name, depth=depth, kills=kills, **kwargs)


def test_score_formula_and_victory_bonus():
    assert score_run(1, 0) == 0
    assert score_run(5, 10) == 4250
    assert score_run(15, 0, "victory") == 19000
    assert score_run(0, -3) == 0  # clamped, never negative


def test_sanitize_name():
    assert sanitize_name("  Luiz   F ") == "Luiz F"
    assert sanitize_name("") == "Anonymous"
    assert sanitize_name(None) == "Anonymous"
    assert sanitize_name("a" * 40) == "a" * 16
    assert sanitize_name("bad\x00name\n") == "badname"


def test_ranking_score_depth_kills_turns_date_name():
    entries = [
        entry("b", depth=5, kills=10, turns=300),
        entry("a", depth=5, kills=10, turns=200),
        entry("deep", depth=6, kills=0),
        entry("won", depth=5, kills=10, outcome="victory"),
    ]
    ranked = merge_entries(entries)
    assert [e.name for e in ranked] == ["won", "deep", "a", "b"]


def test_add_entry_rank_cap_and_last_name(tmp_path):
    path = tmp_path / "leaderboard.json"
    entries, rank, saved = add_entry(path, entry(depth=3, kills=1))
    assert (rank, saved) == (1, True)
    entries, rank, saved = add_entry(path, entry("Ana", depth=4, kills=0))
    assert rank == 1
    assert [e.name for e in entries] == ["Ana", "Luiz"]
    loaded, last_name = load_leaderboard_state(path)
    assert loaded == entries
    assert last_name == "Ana"
    assert not path.with_suffix(".json.tmp").exists()


def test_full_table_rejects_below_cutoff(tmp_path):
    path = tmp_path / "leaderboard.json"
    full = [entry(f"p{i}", depth=10, kills=i) for i in range(LEADERBOARD_LIMIT)]
    assert save_leaderboard(path, full)
    weak = entry("weak", depth=2, kills=0)
    assert not qualifies(load_leaderboard(path), weak)
    before = path.read_text(encoding="utf-8")
    _entries, rank, saved = add_entry(path, weak)
    assert rank is None and not saved
    assert path.read_text(encoding="utf-8") == before  # untouched
    strong = entry("strong", depth=11, kills=0)
    _entries, rank, _saved = add_entry(path, strong)
    assert rank == 1
    assert len(load_leaderboard(path)) == LEADERBOARD_LIMIT


def test_load_never_raises_and_skips_invalid(tmp_path):
    path = tmp_path / "leaderboard.json"
    assert load_leaderboard(tmp_path / "missing.json") == []
    for text in ["{not json", "[]", '"text"', '{"entries": []}', ""]:
        path.write_text(text, encoding="utf-8")
        assert load_leaderboard(path) == []
    path.write_text(
        json.dumps(
            {
                "format": "aetherfall-leaderboard",
                "version": 1,
                "entries": [
                    {"name": "ok", "depth": 3, "kills": 2},
                    {"name": "bad-depth", "depth": 0, "kills": 2},
                    {"name": "bad-mode", "depth": 3, "kills": 2,
                     "mode": "ranked"},
                    {"name": "bad-class", "depth": 3, "kills": 2,
                     "hero_class": "bard"},
                    # Stored score is ignored: derived, not trusted.
                    {"name": "inflated", "depth": 2, "kills": 0,
                     "score": 999999},
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_leaderboard(path)
    assert [e.name for e in loaded] == ["ok", "inflated"]
    assert loaded[1].score == 1000


def test_bare_list_and_future_modes_accepted(tmp_path):
    path = tmp_path / "leaderboard.json"
    path.write_text(
        json.dumps(
            [
                {"name": "x", "depth": 15, "kills": 40,
                 "mode": "endless", "outcome": "victory"},
                {"name": "y", "depth": 9, "kills": 20,
                 "mode": "expedition", "hero_class": "warden"},
            ]
        ),
        encoding="utf-8",
    )
    loaded = load_leaderboard(path)
    assert [e.mode for e in loaded] == ["endless", "expedition"]


def test_export_import_merge_dedupes(tmp_path):
    source = tmp_path / "export.json"
    mine = tmp_path / "leaderboard.json"
    add_entry(mine, entry(depth=5, kills=10))
    theirs = [entry(depth=5, kills=10), entry("Ana", depth=7, kills=3)]
    source.write_text(export_leaderboard(theirs, "Ana"), encoding="utf-8")
    entries, added, saved = import_leaderboard(mine, source)
    assert (added, saved) == (1, True)
    assert [e.name for e in entries] == ["Ana", "Luiz"]
    # Second import of the same file adds nothing, writes nothing.
    before = mine.read_text(encoding="utf-8")
    _entries, added, saved = import_leaderboard(mine, source)
    assert (added, saved) == (0, False)
    assert mine.read_text(encoding="utf-8") == before
    # Missing/corrupt source is a no-op.
    _entries, added, saved = import_leaderboard(
        mine, tmp_path / "missing.json"
    )
    assert (added, saved) == (0, False)


def test_default_path_env_and_records_sibling(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFALL_LEADERBOARD", str(tmp_path / "lb.json"))
    assert default_leaderboard_path() == tmp_path / "lb.json"
    monkeypatch.delenv("AETHERFALL_LEADERBOARD")
    monkeypatch.setenv("AETHERFALL_RECORDS", str(tmp_path / "r.json"))
    assert default_leaderboard_path() == tmp_path / "leaderboard.json"


def test_filter_by_mode_and_class():
    entries = [
        entry("a", mode="daily", hero_class="warden"),
        entry("b", mode="standard", hero_class="wanderer"),
    ]
    assert [e.name for e in filter_entries(entries, "daily")] == ["a"]
    assert [e.name for e in filter_entries(entries, "warden")] == ["a"]
    assert len(filter_entries(entries, "all")) == 2


def die(game):
    game.player.hp = 0
    game._announce_death()


def test_death_prompts_name_and_signs(tmp_path):
    game = Game(seed=42, records_path=tmp_path / "records.json")
    assert game.leaderboard_path == tmp_path / "leaderboard.json"
    game.level, game.enemies_defeated, game.turn_count = 5, 10, 100
    die(game)
    assert game.entering_name
    assert "Leaderboard (4250 pts)" in game.death_banner_lines()[2]
    assert game.log[-1] == game.share_summary_line()
    # Restart key types instead of restarting while prompting.
    handle_key(pygame.K_r, game)
    assert game.name_entry == "r"
    handle_key(pygame.K_BACKSPACE, game)
    for key in (pygame.K_l, pygame.K_u, pygame.K_i, pygame.K_z):
        handle_key(key, game)
    handle_key(pygame.K_RETURN, game)
    assert not game.entering_name
    assert game.leaderboard_rank == 1
    loaded, last_name = load_leaderboard_state(game.leaderboard_path)
    assert loaded[0].name == "luiz"
    assert loaded[0].score == 4250
    assert loaded[0].mode == "standard"
    assert last_name == "luiz"
    # Next run prefills the remembered name.
    fresh = Game(seed=7, records_path=tmp_path / "records.json")
    assert fresh.player_name == "luiz"


def test_death_name_prompt_esc_skips_and_blank_is_anonymous(tmp_path):
    game = Game(seed=42, records_path=tmp_path / "records.json")
    game.level, game.enemies_defeated = 4, 5
    die(game)
    handle_key(pygame.K_ESCAPE, game)
    assert not game.entering_name
    assert load_leaderboard(game.leaderboard_path) == []

    game2 = Game(seed=43, records_path=tmp_path / "records.json")
    game2.level, game2.enemies_defeated = 4, 5
    die(game2)
    handle_key(pygame.K_RETURN, game2)  # blank name
    assert load_leaderboard(game2.leaderboard_path)[0].name == "Anonymous"


def test_no_leaderboard_without_records_path():
    game = Game(seed=42)
    assert game.leaderboard_path is None
    game.level, game.enemies_defeated = 9, 50
    die(game)
    assert not game.entering_name


def test_daily_mode_and_victory_offer(tmp_path):
    game = Game(
        seed=20261219, daily=True, records_path=tmp_path / "records.json"
    )
    game.level, game.enemies_defeated = 15, 40
    assert game.offer_leaderboard("victory")
    game.name_entry = "Luiz"
    assert game.submit_leaderboard_name() == 1
    loaded = load_leaderboard(game.leaderboard_path)[0]
    assert loaded.mode == "daily"
    assert loaded.outcome == "victory"
    assert loaded.score == 20000
    # A second offer for the same finished run does not re-prompt
    # once signed... it may qualify again only via a new run; the
    # pending slot is clear, so guard is the caller's death latch.
    assert not game.entering_name


def test_overlay_key_tab_filter_and_fit(tmp_path):
    game = Game(seed=42, records_path=tmp_path / "records.json")
    add_entry(game.leaderboard_path, entry(mode="daily"))
    add_entry(
        game.leaderboard_path,
        entry("Ana", depth=6, kills=1, hero_class="warden"),
    )
    game.leaderboard = load_leaderboard(game.leaderboard_path)
    handle_key(pygame.K_BACKSLASH, game)
    assert game.overlay == "leaderboard"
    lines = game.leaderboard_lines()
    assert "Ana" in lines[2] and "Warden" in lines[2]
    handle_key(pygame.K_TAB, game)
    assert game.leaderboard_filter == "standard"
    assert "Ana" in game.leaderboard_lines()[2]
    handle_key(pygame.K_TAB, game)
    assert game.leaderboard_filter == "daily"
    assert "Luiz" in game.leaderboard_lines()[2]
    handle_key(pygame.K_BACKSLASH, game)
    assert game.overlay is None
    for large_text in (False, True):
        game.large_text = large_text
        game.leaderboard_filter = "all"
        lines = game.leaderboard_lines()
        (left, top, _width, _height), _spacing = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert top >= 0 and left >= 0


def test_menu_key_opens_board(tmp_path):
    game = Game(
        seed=42, choosing_difficulty=True,
        records_path=tmp_path / "records.json",
    )
    handle_key(pygame.K_BACKSLASH, game)
    assert game.overlay == "leaderboard"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.choosing_difficulty


def test_cli_flags_parse():
    args = parse_cli_args(["--name", "Luiz", "--export-leaderboard"])
    assert args.name == "Luiz"
    assert args.export_leaderboard == "-"
    args = parse_cli_args(["--import-leaderboard", "board.json"])
    assert args.import_leaderboard == "board.json"
    args = parse_cli_args([])
    assert args.export_leaderboard is None
    assert args.import_leaderboard is None


@pytest.mark.parametrize("large_text", [False, True])
def test_leaderboard_draws_both_text_sizes(tmp_path, large_text):
    from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, draw

    pygame.init()
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    game = Game(
        seed=42, records_path=tmp_path / "records.json",
        large_text=large_text,
    )
    add_entry(game.leaderboard_path, entry())
    game.leaderboard = load_leaderboard(game.leaderboard_path)
    game.toggle_overlay("leaderboard")
    draw(screen, game, font)
    # Death name prompt draws too.
    game.toggle_overlay("leaderboard")
    game.level, game.enemies_defeated = 5, 10
    die(game)
    assert game.entering_name
    draw(screen, game, font)
