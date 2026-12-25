"""Achievements wave 2: catalog, progress, toasts, persistence, hooks."""

import json
import os
from dataclasses import fields

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.achievements_wave2 import (
    ACHIEVEMENTS_WAVE2,
    ACHIEVEMENTS_WAVE2_BY_ID,
    MAX_STATS,
    STAT_PLATFORM_IDS_WAVE2,
    WAVE2_KEY,
    Wave2State,
    Wave2Stats,
    load_wave2,
    save_wave2,
    unlock_message,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.keybindings import apply_keybinding_overrides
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
    # No pygame.quit(): later modules rely on the display staying set.


def open_game(**kwargs):
    game = Game(seed=42, **kwargs)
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
    game._update_fov()
    return game


def enemy(position, name="Goblin", hp=30, **kwargs):
    return Fighter(
        name=name, hp=hp, max_hp=hp, attack=4, defense=0,
        speed=10, position=position, key="goblin", **kwargs,
    )


# -- catalog ---------------------------------------------------------------


def test_catalog_is_sixteen_unique_and_fully_wired():
    assert len(ACHIEVEMENTS_WAVE2) == 16
    ids = [item.id for item in ACHIEVEMENTS_WAVE2]
    assert len(set(ids)) == 16
    platform_ids = [item.platform_id for item in ACHIEVEMENTS_WAVE2]
    assert len(set(platform_ids)) == 16
    assert all(pid == f"ACH_{i.upper()}" for i, pid in zip(ids, platform_ids))
    stat_names = {item.name for item in fields(Wave2Stats)}
    # Every stat is watched by at least one achievement, and every
    # achievement watches a real stat with a positive threshold.
    assert {item.stat for item in ACHIEVEMENTS_WAVE2} == stat_names
    assert set(STAT_PLATFORM_IDS_WAVE2) == stat_names
    assert all(item.threshold >= 1 for item in ACHIEVEMENTS_WAVE2)
    assert all(item.name and item.description for item in ACHIEVEMENTS_WAVE2)
    # The named systems from the task are all represented.
    sources = {item.source for item in ACHIEVEMENTS_WAVE2}
    assert {
        "feat/arena-mode", "feat/crafting", "feat/relics",
        "feat/hotseat", "feat/seasonal-events", "feat/speedrun",
        "main",
    } <= sources
    # Maxima are exactly the best_* stats.
    assert MAX_STATS == {name for name in stat_names if name.startswith("best_")}


def test_wave2_ids_do_not_collide_with_wave1():
    wave1 = {
        "first_blood", "first_descent", "depth_5", "depth_10",
        "depth_15", "elite_slayer", "elite_hunter", "boss_slayer",
        "boss_slayer_3", "century", "rampage", "daily_finisher",
        "no_potion_floor", "floor_cleared", "hard_depth_5", "veteran",
    }
    assert not wave1 & set(ACHIEVEMENTS_WAVE2_BY_ID)


# -- progress / unlock logic -----------------------------------------------


def test_note_add_max_and_progress():
    state = Wave2State()
    assert [i.id for i in state.note("crafts_made")] == ["first_craft"]
    newly = state.note("crafts_made", 24)
    assert [item.id for item in newly] == ["master_crafter"]
    assert state.stats.crafts_made == 25
    # Idempotent: further crafts never re-fire.
    assert state.note("crafts_made", 10) == []
    # Maxima only rise.
    assert [i.id for i in state.note("best_arena_wave", 5, mode="max")] == [
        "arena_contender"
    ]
    assert state.note("best_arena_wave", 3, mode="max") == []
    assert state.stats.best_arena_wave == 5
    arena = ACHIEVEMENTS_WAVE2_BY_ID["arena_champion"]
    assert arena.progress(state.stats) == 5
    assert arena.progress_percent(state.stats) == 50
    assert arena.is_progress and not ACHIEVEMENTS_WAVE2[0].is_progress
    assert arena.describe(state.stats, unlocked=False).endswith("(5/10)")
    assert "[x]" in ACHIEVEMENTS_WAVE2_BY_ID["arena_contender"].describe(
        state.stats, unlocked=True
    )


def test_note_ignores_misreports_without_raising():
    state = Wave2State()
    for args in [
        ("nope", 1), ("crafts_made", 0), ("crafts_made", -3),
        ("crafts_made", True), ("crafts_made", "2"),
        ("classes_finished", 3),
    ]:
        assert state.note(*args) == []
    assert state.note("crafts_made", 1, mode="set") == []
    assert state.stats.crafts_made == 0
    assert state.unlocked == []


def test_check_unlocks_in_definition_order_once():
    state = Wave2State()
    state.stats.arena_waves_cleared = 1
    state.stats.best_arena_wave = 10
    state.stats.crafts_made = 1
    assert [item.id for item in state.check()] == [
        "arena_debut", "arena_contender", "arena_champion", "first_craft",
    ]
    assert state.check() == []
    assert state.unlocked_count == 4
    assert state.summary_line() == "Achievements (wave 2): 4/16 unlocked."
    assert len(state.lines()) == 16


def test_class_finished_is_distinct_counted():
    state = Wave2State()
    assert state.note_class_finished("wanderer") == []
    assert state.note_class_finished("wanderer") == []
    assert state.stats.classes_finished == 1
    assert state.note_class_finished("") == []
    assert state.note_class_finished(None) == []
    state.note_class_finished("warden")
    newly = state.note_class_finished("pyromancer")
    assert [item.id for item in newly] == ["three_paths"]


def test_unlock_message_wording():
    item = ACHIEVEMENTS_WAVE2_BY_ID["cyclone"]
    assert unlock_message(item) == (
        "Achievement unlocked: Cyclone — "
        "Defeat 3 enemies with one whirlwind."
    )


# -- persistence -------------------------------------------------------------


def test_persistence_roundtrip_preserves_other_sections(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(json.dumps({
        "format": "aetherfall-records", "version": 1,
        "records": {"normal": {"depth": 4}},
        "achievements": {"unlocked": ["first_blood"], "stats": {}},
    }), encoding="utf-8")
    state = Wave2State()
    state.note("relics_equipped", 8)
    state.note_class_finished("warden")
    assert save_wave2(path, state)
    data = json.loads(path.read_text(encoding="utf-8"))
    # Wave-1 section and best records survive verbatim.
    assert data["achievements"]["unlocked"] == ["first_blood"]
    assert data["records"] == {"normal": {"depth": 4}}
    loaded = load_wave2(path)
    assert loaded.unlocked == ["first_relic", "relic_collector"]
    assert loaded.stats.relics_equipped == 8
    assert loaded.classes_finished_keys == ["warden"]
    assert loaded.stats.classes_finished == 1


def test_load_never_raises_on_corrupt_files(tmp_path):
    assert load_wave2(None).unlocked == []
    assert load_wave2(tmp_path / "missing.json").unlocked == []
    for payload in [
        "not json", "[1, 2]", '"text"',
        "[" * 5000 + "]" * 5000,  # deeply nested
        json.dumps({WAVE2_KEY: "junk"}),
        json.dumps({WAVE2_KEY: {"unlocked": "junk", "stats": [1]}}),
    ]:
        path = tmp_path / "records.json"
        path.write_text(payload, encoding="utf-8")
        assert load_wave2(path).unlocked == []


def test_from_data_skips_unknown_and_recomputes_class_count():
    state = Wave2State.from_data({
        "unlocked": ["cyclone", "cyclone", "unknown_id", 7, "graduate"],
        "stats": {
            "best_whirlwind_kills": 3, "crafts_made": -1,
            "classes_finished": 99, "tutorial_completions": True,
        },
        "classes_finished_keys": ["warden", "warden", "", 3],
    })
    assert state.unlocked == ["cyclone", "graduate"]
    assert state.stats.best_whirlwind_kills == 3
    assert state.stats.crafts_made == 0
    assert state.stats.tutorial_completions == 0
    # Hand-edited count cannot inflate the distinct total.
    assert state.stats.classes_finished == 1


def test_save_to_unwritable_target_returns_false(tmp_path):
    assert not save_wave2(tmp_path, Wave2State())  # a directory


# -- game integration --------------------------------------------------------


def test_event_hook_toasts_persists_and_is_free(tmp_path):
    path = tmp_path / "records.json"
    game = open_game(records_path=path)
    turns = game.turn_count
    toasts = game.note_achievement_event("seasonal_offerings_claimed")
    assert toasts == [
        (
            "Achievement unlocked: Festival Offering — "
            "Claim a seasonal offering."
        )
    ]
    assert game.log[-1] == toasts[0]
    assert game.turn_count == turns
    assert load_wave2(path).unlocked == ["festival_offering"]
    # A fresh game on the same records file sees the unlock.
    assert open_game(records_path=path).achievements_wave2.unlocked == [
        "festival_offering"
    ]
    # Misreports are silent no-ops in game too.
    assert game.note_achievement_event("bogus_stat") == []


def test_overlay_opens_by_key_menu_seed_and_switches():
    game = open_game()
    handle_key(pygame.K_COMMA, game)
    assert game.overlay == "achievements"
    lines = game.overlay_lines()
    assert lines[0].startswith("Achievements — 0 of 32 unlocked")
    assert len(lines) == 34  # header + 16 wave-1 + 16 wave-2 + footer
    assert game.turn_count == 0
    # Switch to records and back; Esc closes.
    handle_key(pygame.K_p, game)
    assert game.overlay == "records"
    assert any("wave 2" in line for line in game.overlay_lines())
    handle_key(pygame.K_COMMA, game)
    assert game.overlay == "achievements"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    # Menu and seed entry.
    menu = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_COMMA, menu)
    assert menu.overlay == "achievements"
    handle_key(pygame.K_ESCAPE, menu)
    handle_key(pygame.K_s, menu)
    assert menu.entering_seed
    handle_key(pygame.K_COMMA, menu)
    assert menu.overlay == "achievements"
    # Remapped key works; the default no longer does.
    bindings, errors = apply_keybinding_overrides({"achievements": "z"})
    assert not errors
    remapped = open_game(keybindings=bindings)
    handle_key(pygame.K_COMMA, remapped)
    assert remapped.overlay is None
    handle_key(pygame.K_z, remapped)
    assert remapped.overlay == "achievements"


@pytest.mark.parametrize("large_text", [False, True])
def test_achievements_overlay_fits_panel(large_text):
    game = open_game(large_text=large_text)
    game.note_achievement_event("crafts_made", 25)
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
    # Help and menu advertise the key at both sizes.
    assert any("achievements ," in line for line in game.help_lines())
    menu = Game(seed=42, choosing_difficulty=True, large_text=large_text)
    assert any(", achievements" in line for line in menu.difficulty_menu_lines())


def test_whirlwind_triple_kill_unlocks_cyclone():
    game = open_game()
    game.enemies = [
        enemy((5, 4), name="North", hp=1),
        enemy((6, 5), name="East", hp=1),
        enemy((4, 5), name="West", hp=1),
        enemy((8, 5), name="Far", hp=1),
    ]
    assert game.whirlwind()
    assert game.achievements_wave2.stats.best_whirlwind_kills == 3
    assert "cyclone" in game.achievements_wave2.unlocked
    assert any("Cyclone" in line for line in game.log)


def test_affixed_elite_kills_count_exactly_once():
    game = open_game()
    game.achievements_wave2.stats.affixed_elite_kills = 4
    foe = enemy(
        (6, 5), name="Elite Goblin", hp=0,
        is_elite=True, elite_affix="swift", elite_drop="health_potion",
    )
    plain = enemy((7, 5), name="Plain Elite", hp=0, is_elite=True)
    game.enemies = [foe, plain]
    game._record_kills()
    game._record_kills()  # exactly-once funnel
    assert game.achievements_wave2.stats.affixed_elite_kills == 5
    assert "affix_breaker" in game.achievements_wave2.unlocked


def test_tutorial_completion_unlocks_graduate_skip_does_not():
    game = Game(seed=42, tutorial=True)
    game._finish_tutorial(completed=True)
    assert "graduate" in game.achievements_wave2.unlocked
    assert any("Graduate" in line for line in game.log)
    skipped = Game(seed=42, tutorial=True)
    skipped.skip_tutorial()
    assert skipped.achievements_wave2.unlocked == []


def test_death_records_class_and_three_paths(tmp_path):
    path = tmp_path / "records.json"
    game = open_game(records_path=path, hero_class="warden")
    game.achievements_wave2.note_class_finished("wanderer")
    game.achievements_wave2.note_class_finished("pyromancer")
    game.player.hp = 0
    game._announce_death()
    assert game.achievements_wave2.stats.classes_finished == 3
    assert "three_paths" in game.achievements_wave2.unlocked
    assert load_wave2(path).stats.classes_finished == 3
    # Exactly once: re-announcing changes nothing.
    game._announce_death()
    assert game.achievements_wave2.stats.classes_finished == 3


def test_draw_achievements_overlay_both_renderers(monkeypatch):
    screen = pygame.display.get_surface()
    for renderer in ("sprites", "shapes"):
        monkeypatch.setenv("AETHERFALL_RENDERER", renderer)
        game = open_game()
        game.note_achievement_event("arena_waves_cleared")
        game.toggle_overlay("achievements")
        draw(screen, game, pygame.font.SysFont(None, 20), renderer=renderer)
