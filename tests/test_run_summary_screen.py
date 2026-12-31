"""End-of-run summary screen: counters, content, flows, layout.

When a run ends — death or finishing at the win screen — a summary
panel (core/run_summary.py rows built by Game.summary_lines from
the run's tracked stats) covers the end screen until the first
input dismisses it; that input is then handled exactly as the
banner underneath would handle it. New run-event counters (gold
earned, bosses defeated, relics taken, fonts channeled, vaults
opened, cursed floors survived) live on RunStats and persist
additively in the save.
"""

from __future__ import annotations

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.aether_font import AetherFont
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.merchant import BOSS_GOLD
from aetherfall.core.relics import RELIC_BY_KEY, relic_item
from aetherfall.core.run_stats import RunStats, stats_from_data
from aetherfall.core.run_summary import RunSummary, run_summary_lines
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    SaveError,
    draw,
    handle_key,
    overlay_panel_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def die(game):
    game.player.hp = 0
    game._announce_death()


# -- the pure layout (core/run_summary.py) --------------------------------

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
        "seed": 1234,
        "footer": "Esc closes; R restarts, H shows past runs.",
    }
    data.update(overrides)
    return RunSummary(**data)


def test_layout_base_rows_and_conditional_rows():
    lines = run_summary_lines(_summary(), LABELS)
    assert lines == [
        "Run summary",
        "Fallen at depth 7",
        "Wanderer · Normal",
        "Depth reached: 7",
        "Turns: 321",
        "Time: 9:41",
        "Enemies defeated: 54",
        "Damage dealt: 901",
        "Damage taken: 233",
        "Gold earned: 187",
        "Items used: 6",
        "Bosses defeated: 1",
        "Relics collected: 2",
        "Hero level 4 (Rank D)",
        "Seed: 1234",
        "Esc closes; R restarts, H shows past runs.",
    ]
    # Feature rows appear only when the run met the feature, and
    # the score row only for scored runs; order is stable.
    full = run_summary_lines(
        _summary(
            fonts_channeled=1, vaults_opened=2,
            cursed_floors_survived=3, score=4250,
        ),
        LABELS,
    )
    assert full[13:16] == [
        "Aether Fonts channeled: 1",
        "Sealed Vaults opened: 2",
        "Cursed floors survived: 3",
    ]
    assert full[16] == "Hero level 4 (Rank D)"
    assert full[17] == "Score: 4250"
    assert len(full) == 20


# -- counter persistence (core/run_stats.py) ------------------------------

def test_event_counters_serialize_additively():
    stats = RunStats(
        gold_earned=77, bosses_defeated=2, relics_taken=1,
        fonts_channeled=1, vaults_opened=1, cursed_floors_survived=3,
    )
    restored = stats_from_data(stats.to_data())
    assert restored is not None
    assert restored.gold_earned == 77
    assert restored.bosses_defeated == 2
    assert restored.relics_taken == 1
    assert restored.fonts_channeled == 1
    assert restored.vaults_opened == 1
    assert restored.cursed_floors_survived == 3
    # Legacy data without the counter keys loads them as zero.
    legacy = stats_from_data({"floors": [], "items": {}})
    assert legacy is not None
    assert legacy.gold_earned == legacy.bosses_defeated == 0
    assert legacy.fonts_channeled == legacy.cursed_floors_survived == 0
    # Malformed counters reject the whole stats block, like the
    # other fields.
    for bad in (-1, True, "many", 1.5):
        data = stats.to_data()
        data["gold_earned"] = bad
        assert stats_from_data(data) is None


# -- counter increments through real play paths ---------------------------

def _game_on_level(level, seed=42):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def test_boss_kill_counts_boss_and_gold():
    game = _game_on_level(5)
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 1
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    game.enemies = [boss]
    game.player_move(1, 0)
    assert not boss.is_alive
    assert game.run_stats.bosses_defeated == 1
    assert game.run_stats.gold_earned == BOSS_GOLD
    assert game.gold == BOSS_GOLD


def _open_game(seed=42):
    game = Game(seed=seed)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.stairs = (18, 10)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.pillars = set()
    game.decor = {}
    game.vault_tiles = set()
    game.floor_event = None
    game.explored = set()
    game._update_fov()
    return game


def test_relic_take_and_swap_count_but_decline_does_not():
    game = _open_game()
    game.items = [relic_item(RELIC_BY_KEY["ember_heart"], (6, 5))]
    game.player_move(1, 0)
    assert game.relic_key == "ember_heart"
    assert game.run_stats.relics_taken == 1
    # Swap: stepping on a second relic asks; key 1 takes it.
    game.items = [relic_item(RELIC_BY_KEY["stone_aegis"], (7, 5))]
    game.player_move(1, 0)
    assert game.overlay == "relic"
    handle_key(pygame.K_1, game)
    assert game.relic_key == "stone_aegis"
    assert game.run_stats.relics_taken == 2

    other = _open_game()
    other.items = [relic_item(RELIC_BY_KEY["ember_heart"], (6, 5))]
    other.player_move(1, 0)
    other.items = [relic_item(RELIC_BY_KEY["stone_aegis"], (7, 5))]
    other.player_move(1, 0)
    assert other.overlay == "relic"
    handle_key(pygame.K_2, other)  # keep the current relic
    assert other.relic_key == "ember_heart"
    assert other.run_stats.relics_taken == 1


def test_font_channel_completion_counts_and_break_does_not():
    game = _open_game()
    font = AetherFont(position=(5, 5), boon="attack")
    game.aether_font = font
    game.player.position = font.position
    # Two quiet channel turns, then damage between turns breaks
    # the channel: the breaking wait starts a fresh one at 1 and
    # nothing is counted.
    game._channel_aether_font(font)
    game._channel_aether_font(font)
    assert game.font_channel == 2
    game.player.hp -= 3
    game._channel_aether_font(font)
    assert game.font_channel == 1
    assert not font.spent
    assert game.run_stats.fonts_channeled == 0
    # Two more unbroken turns complete the fresh channel, once.
    game._channel_aether_font(font)
    game._channel_aether_font(font)
    assert font.spent
    assert game.run_stats.fonts_channeled == 1
    assert game.player.font_attack_bonus == font.attack_bonus


def _game_with_vault(level=3):
    for seed in range(300):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        if game.sealed_vault is not None:
            return game, game.sealed_vault
    raise AssertionError("no vault floor found")


def test_vault_seal_break_counts():
    game, vault = _game_with_vault()
    door = vault.door
    approach = [
        (door[0] + dx, door[1] + dy)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        if game.grid[door[1] + dy][door[0] + dx] == FLOOR
        and (door[0] + dx, door[1] + dy) not in vault.tiles
    ]
    assert approach
    game.player.position = approach[0]
    game.enemies = [
        e for e in game.enemies if e.position != approach[0]
    ]
    game.player_move(door[0] - approach[0][0], door[1] - approach[0][1])
    assert vault.opened
    assert game.run_stats.vaults_opened == 1


def test_cursed_floor_descend_counts_survival():
    def game_at(seed, level):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        return game

    cursed = next(
        game_at(seed, 4)
        for seed in range(100)
        if game_at(seed, 4).floor_curse is not None
    )
    plain = next(
        game_at(seed, 4)
        for seed in range(100)
        if game_at(seed, 4).floor_curse is None
    )
    for game, expected in ((cursed, 1), (plain, 0)):
        game.player.position = game.stairs
        game.descend()
        assert game.level == 5
        assert game.run_stats.cursed_floors_survived == expected


# -- summary content from a scripted run ----------------------------------

def _scripted_run(lang="en"):
    game = Game(seed=1234, lang=lang)
    game.level = 7
    game.turn_count = 321
    game.enemies_defeated = 54
    stats = game.run_stats
    floor = stats.floor(7)
    floor.damage_dealt = 901
    floor.damage_taken = 233
    stats.items["health_potion"] = 6
    stats.gold_earned = 187
    stats.bosses_defeated = 1
    stats.relics_taken = 2
    stats.elapsed_seconds = 581.0
    game._stats_started_at = None  # freeze the clock at 9:41
    # The hero is already down and the observer baseline already
    # reflects it, so the death sync adds nothing: the scripted
    # totals are exactly what the summary reports.
    game.player.hp = 0
    game._reset_stats_baseline()
    return game


def test_summary_lines_match_scripted_run():
    game = _scripted_run()
    die(game)
    assert game._summary_showing
    lines = game.summary_lines()
    assert lines[0] == "Run summary"
    assert lines[1] == "Fallen at depth 7"
    assert lines[2] == "Wanderer · Normal"
    assert "Depth reached: 7" in lines
    assert "Turns: 321" in lines
    assert "Time: 9:41" in lines
    assert "Enemies defeated: 54" in lines
    assert "Damage dealt: 901" in lines
    assert "Damage taken: 233" in lines
    assert "Gold earned: 187" in lines
    assert "Items used: 6" in lines
    assert "Bosses defeated: 1" in lines
    assert "Relics collected: 2" in lines
    # Untouched features stay off the report; the standard mode
    # at no victory shows no score row.
    assert not any("Fonts channeled" in line for line in lines)
    assert not any("Vaults opened" in line for line in lines)
    assert not any("Cursed floors" in line for line in lines)
    assert not any(line.startswith("Score:") for line in lines)
    assert "Seed: 1234" in lines
    # The same fields the share line carries, so they agree.
    share = game.share_summary_line()
    for fragment in ("depth 7", "54 kills", "321 turns", "seed 1234"):
        assert fragment in share


def test_summary_lines_translated():
    pt = _scripted_run(lang="pt")
    die(pt)
    pt_lines = pt.summary_lines()
    assert pt_lines[0] == "Resumo da partida"
    assert pt_lines[1] == "Você caiu na profundidade 7"
    assert "Ouro ganho: 187" in pt_lines
    es = _scripted_run(lang="es")
    die(es)
    es_lines = es.summary_lines()
    assert es_lines[0] == "Resumen de la partida"
    assert es_lines[1] == "Has caído en la profundidad 7"
    assert "Oro ganado: 187" in es_lines


# -- end-screen flows -------------------------------------------------------

def _frame(game, now_ms=5_000):
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    draw(screen, game, font, now_ms=now_ms)
    return pygame.image.tobytes(screen, "RGB")


def test_death_shows_summary_then_banner_takes_over():
    game = Game(seed=1234)
    die(game)
    assert game._summary_showing
    summary_frame = _frame(game)
    # Any key dismisses the summary and is then handled as the
    # banner would handle it: Esc does nothing further there.
    handle_key(pygame.K_ESCAPE, game)
    assert not game._summary_showing
    banner_frame = _frame(game)
    assert summary_frame != banner_frame
    # The records key from the banner still opens records, and
    # restart from the banner still restarts — flow unchanged.
    handle_key(pygame.K_p, game)
    assert game.overlay == "records"
    handle_key(pygame.K_ESCAPE, game)
    fresh = handle_key(pygame.K_r, game)
    assert fresh is not game and fresh.choosing_difficulty


def test_first_key_from_summary_is_handled_not_swallowed():
    game = Game(seed=1234)
    die(game)
    # The records key dismisses the summary AND opens records in
    # one press, exactly as from the banner.
    handle_key(pygame.K_p, game)
    assert not game._summary_showing
    assert game.overlay == "records"


def test_name_prompt_outranks_summary(tmp_path):
    game = Game(seed=42, records_path=tmp_path / "records.json")
    game.level, game.enemies_defeated, game.turn_count = 5, 10, 100
    die(game)
    assert game.entering_name and game._summary_showing
    # Typing at the prompt does not dismiss the summary.
    handle_key(pygame.K_l, game)
    assert game.name_entry == "l"
    assert game._summary_showing
    assert not game.dismiss_run_summary()
    # Esc skips signing; the summary is still up afterwards, and
    # the next key both dismisses it and restarts.
    handle_key(pygame.K_ESCAPE, game)
    assert not game.entering_name
    assert game._summary_showing
    fresh = handle_key(pygame.K_r, game)
    assert fresh is not game and fresh.choosing_difficulty


def _offer_victory(game):
    """Play to the depth-15 win offer (test_victory_depth pattern)."""
    game.level = 14
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == 15
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 0
    game.player.position = game.stairs
    game.descend()
    if game.pending_talents:
        assert game.choose_talent(0)
    assert game.victory_pending and game.victory_achieved


def test_victory_finish_shows_summary_then_restart_works():
    game = Game(seed=7)
    _offer_victory(game)
    assert game.run_stats.bosses_defeated == 1
    # R finishes the run here: the summary rises instead of an
    # instant restart.
    same = handle_key(pygame.K_r, game)
    assert same is game
    assert game.run_finished and game._summary_showing
    lines = game.summary_lines()
    assert lines[1] == "Victory — depth 15 cleared"
    assert "Bosses defeated: 1" in lines
    assert f"Gold earned: {BOSS_GOLD}" in lines
    assert any(line.startswith("Score:") for line in lines)
    # The next R dismisses the summary and restarts, as the win
    # screen's restart always did.
    fresh = handle_key(pygame.K_r, game)
    assert fresh is not game and fresh.choosing_difficulty


def test_continue_endless_never_shows_summary():
    game = Game(seed=7)
    _offer_victory(game)
    same = handle_key(pygame.K_RETURN, game)
    assert same is game
    assert not game.victory_pending and not game.run_finished
    assert not game._summary_showing


def test_summary_never_shows_mid_run():
    game = Game(seed=1234)
    assert not game._summary_showing
    assert not game.dismiss_run_summary()
    game.player_move(1, 0)
    assert not game._summary_showing


def test_pointer_tap_dismisses_summary():
    game = Game(seed=1234)
    die(game)
    assert game._summary_showing
    assert game.handle_pointer(100, 100)
    assert not game._summary_showing


# -- save / load ------------------------------------------------------------

def test_save_round_trip_counters_and_summary_flag():
    game = _scripted_run()
    game.run_stats.fonts_channeled = 1
    game.run_stats.cursed_floors_survived = 2
    die(game)
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.run_stats.gold_earned == 187
    assert loaded.run_stats.bosses_defeated == 1
    assert loaded.run_stats.relics_taken == 2
    assert loaded.run_stats.fonts_channeled == 1
    assert loaded.run_stats.cursed_floors_survived == 2
    assert loaded._summary_showing
    # The loaded dead run still shows its summary, with the same
    # content.
    assert loaded.summary_lines() == game.summary_lines()


def test_legacy_save_loads_without_summary_fields():
    game = _scripted_run()
    data = game.to_save_data()
    for key in (
        "gold_earned", "bosses_defeated", "relics_taken",
        "fonts_channeled", "vaults_opened", "cursed_floors_survived",
    ):
        del data["run_stats"][key]
    del data["summary_showing"]
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.run_stats.gold_earned == 0
    assert loaded.run_stats.bosses_defeated == 0
    assert not loaded._summary_showing


def test_corrupt_summary_fields_are_rejected():
    game = _scripted_run()
    data = game.to_save_data()
    data["run_stats"]["gold_earned"] = -5
    with pytest.raises(SaveError):
        Game.from_save_data(copy.deepcopy(data))
    data = game.to_save_data()
    data["summary_showing"] = "yes"
    with pytest.raises(SaveError):
        Game.from_save_data(copy.deepcopy(data))


# -- layout: both text sizes, all three languages ---------------------------

@pytest.mark.parametrize("lang", ["en", "pt", "es"])
@pytest.mark.parametrize("large_text", [False, True])
def test_summary_layout_fits(lang, large_text):
    game = Game(seed=1234, lang=lang, large_text=large_text)
    game.level = 27
    game.turn_count = 12345
    game.enemies_defeated = 987
    stats = game.run_stats
    stats.floor(27).damage_dealt = 54321
    stats.floor(27).damage_taken = 12345
    stats.items["health_potion"] = 42
    stats.gold_earned = 123456
    stats.bosses_defeated = 6
    stats.relics_taken = 4
    stats.fonts_channeled = 3
    stats.vaults_opened = 2
    stats.cursed_floors_survived = 5
    stats.elapsed_seconds = 3723.0
    game._stats_started_at = None
    game.victory_achieved = True  # banked, then fell: score row too
    die(game)
    lines = game.summary_lines()
    assert len(lines) == 20  # every row, features and score included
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
    # And the real draw path renders it over the death screen.
    frame = _frame(game)
    assert frame != bytes(len(frame))
