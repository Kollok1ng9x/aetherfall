"""Endless Arena: endless wave formulas, launch paths, endless best."""

import copy
import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.arena import (
    arena_summary_line,
    endless_wave_enemy_count,
    endless_wave_scaling_level,
    load_arena_best,
    load_arena_endless_best,
    update_arena_best,
    update_arena_endless_best,
    wave_enemy_count,
    wave_scaling_level,
)
from aetherfall.main import (
    Game,
    SaveError,
    handle_key,
    parse_cli_args,
    should_auto_tutorial,
)


def _clear_wave(game):
    for enemy in game.enemies:
        enemy.hp = 0
    game.wait()


def _kill_hero(game):
    game.player.hp = 1
    for enemy in game.enemies:
        enemy.position = (
            game.player.position[0] + 1, game.player.position[1]
        )
        enemy.attack = 99
        enemy.ranged_range = 0
        break
    game.wait()


# -- pure wave formulas ---------------------------------------------------


def test_endless_formulas_match_fixed_through_wave_10():
    for wave in range(1, 11):
        assert endless_wave_enemy_count(wave) == wave_enemy_count(wave)
        assert endless_wave_scaling_level(wave) == wave_scaling_level(
            wave
        )


def test_endless_enemy_count_keeps_growing_past_wave_10():
    # Regular waves: +1 per wave past the fixed cap of 12, to 15.
    assert endless_wave_enemy_count(11) == 13
    assert endless_wave_enemy_count(12) == 14
    assert endless_wave_enemy_count(13) == 15
    assert endless_wave_enemy_count(14) == 15
    assert endless_wave_enemy_count(99) == 15
    assert endless_wave_enemy_count(101) == 15
    assert wave_enemy_count(11) == 12  # fixed stays capped
    # Boss waves: minions keep +1 per boss wave past the fixed 6.
    assert endless_wave_enemy_count(15) == 5
    assert endless_wave_enemy_count(20) == 6
    assert endless_wave_enemy_count(25) == 7
    assert endless_wave_enemy_count(50) == 10
    assert endless_wave_enemy_count(200) == 10
    assert wave_enemy_count(25) == 6  # fixed stays capped


def test_endless_scaling_level_advances_every_wave_past_10():
    assert endless_wave_scaling_level(10) == 5
    assert endless_wave_scaling_level(11) == 6
    assert endless_wave_scaling_level(12) == 7
    assert endless_wave_scaling_level(20) == 15
    assert endless_wave_scaling_level(30) == 25
    # The fixed formula still advances every two waves.
    assert wave_scaling_level(12) == 6
    assert wave_scaling_level(30) == 15


# -- endless best file ------------------------------------------------------


def test_endless_best_file_rules(tmp_path):
    path = tmp_path / "arena.json"
    assert load_arena_endless_best(path) is None
    update = update_arena_endless_best(
        path, score=900, wave=12, kills=120, turns=800, seed=7,
        date="2026-12-31",
    )
    assert update.is_new_best and update.saved
    best = load_arena_endless_best(path)
    assert best is not None
    assert (best.score, best.wave, best.kills) == (900, 12, 120)
    # The fixed section is untouched (still absent).
    assert load_arena_best(path) is None
    # A deeper wave with a lower score does not beat it (score
    # orders first, exactly like the fixed best).
    worse = update_arena_endless_best(path, score=800, wave=30)
    assert not worse.is_new_best
    assert load_arena_endless_best(path).wave == 12
    # The two sections coexist: a fixed update preserves endless.
    fixed = update_arena_best(path, score=500, wave=3, kills=20)
    assert fixed.is_new_best and fixed.saved
    assert load_arena_best(path).score == 500
    assert load_arena_endless_best(path).score == 900
    # And an endless update preserves the fixed best.
    better = update_arena_endless_best(path, score=1500, wave=9)
    assert better.is_new_best
    assert load_arena_best(path).score == 500
    # Corrupt data reads as no best, for either section.
    path.write_text("{corrupt", encoding="utf-8")
    assert load_arena_endless_best(path) is None
    path.write_text(
        json.dumps({"endless_best": {"score": "lots", "wave": 2}}),
        encoding="utf-8",
    )
    assert load_arena_endless_best(path) is None


def test_endless_summary_line_names_the_mode():
    line = arena_summary_line(
        "0.56.0", "Normal", seed=42, wave=12, score=9000,
        kills=120, turns=800, hero_class_label="Warden",
        mode_label="Endless Arena",
    )
    assert line == (
        "Aetherfall 0.56.0 | Endless Arena | Normal Warden | "
        "seed 42 | wave 12 | score 9000 | 120 kills | "
        "800 turns | fallen"
    )


# -- launch -----------------------------------------------------------------


def test_constructor_launch_is_endless_from_wave_1():
    game = Game(seed=1234, arena_endless=True)
    assert game.arena_active and game.arena_endless
    assert not game.choosing_difficulty
    assert game.level == game.arena_wave == 1
    assert len(game.enemies) == 3
    assert "ENDLESS ARENA WAVE 1 SCORE 0" in " ".join(game.hud_lines())
    assert "Endless W1" in game.hud_lines()[0]
    assert "Endless Arena" in game.log[0]
    # The fixed launch is unchanged and not endless.
    fixed = Game(seed=1234, arena=True)
    assert fixed.arena_active and not fixed.arena_endless
    assert "ARENA WAVE 1 SCORE 0" in " ".join(fixed.hud_lines())


def test_menu_f_starts_endless_and_a_still_starts_fixed():
    menu = Game(seed=5, choosing_difficulty=True)
    assert any("F endless" in line for line in menu.difficulty_menu_lines())
    assert any("F endless" in line for line in menu.help_lines())
    game = handle_key(pygame.K_f, menu)
    assert game.arena_active and game.arena_endless
    assert not game.choosing_difficulty
    fixed_menu = Game(seed=5, choosing_difficulty=True)
    fixed = handle_key(pygame.K_a, fixed_menu)
    assert fixed.arena_active and not fixed.arena_endless
    # F in game is not a mode switch (it is the shoot key).
    before = game.player.position
    game = handle_key(pygame.K_f, game)
    assert game.player.position == before
    assert game.arena_endless and game.arena_wave == 1


def test_cli_arena_endless_flag():
    args = parse_cli_args(["--arena-endless", "--seed", "42"])
    assert args.arena_endless
    assert not args.arena
    assert not should_auto_tutorial(args, tutorial_seen=False)
    assert not parse_cli_args([]).arena_endless


# -- play and records -------------------------------------------------------


def test_endless_breather_choice_carries_over():
    game = Game(seed=1234, arena_endless=True)
    game.player.hp = 10
    _clear_wave(game)
    assert game.arena_awaiting_choice
    lines = game.overlay_lines()
    assert "1. Mend — restore 16 HP (now 10/40)" in lines[1]
    assert game.choose_arena_reward("heal")
    assert game.player.hp == 26
    assert game.arena_wave == 2


def test_endless_boss_wave_5_matches_fixed_opening():
    game = Game(seed=42, arena_endless=True)
    for _ in range(4):
        _clear_wave(game)
        assert game.choose_arena_reward("press_on")
    assert game.arena_wave == 5
    boss = game.living_boss()
    assert boss is not None and boss.name == "Aether Warden"
    assert len(game.enemies) == endless_wave_enemy_count(5) + 1


def test_endless_wave_12_outgrows_the_fixed_arena():
    endless = Game(seed=42, arena_endless=True)
    endless.arena_wave = 12
    endless.level = 12
    endless._generate_level()
    fixed = Game(seed=42, arena=True)
    fixed.arena_wave = 12
    fixed.level = 12
    fixed._generate_level()
    assert len(endless.enemies) == endless_wave_enemy_count(12) == 14
    assert len(fixed.enemies) == wave_enemy_count(12) == 12
    # Scaling level 7 vs 6: the endless wave hits harder overall.
    assert sum(e.max_hp for e in endless.enemies) > sum(
        e.max_hp for e in fixed.enemies
    )


def test_endless_death_writes_only_the_endless_best(tmp_path):
    records = tmp_path / "records.json"
    game = Game(seed=42, arena_endless=True, records_path=records)
    _clear_wave(game)
    assert game.choose_arena_reward("press_on")
    _kill_hero(game)
    assert not game.player.is_alive
    # Dungeon records/history untouched; arena file holds only
    # the endless section.
    assert not records.exists()
    assert not (tmp_path / "history.json").exists()
    arena_path = tmp_path / "arena.json"
    assert load_arena_best(arena_path) is None
    best = load_arena_endless_best(arena_path)
    assert best is not None
    assert best.score == game.arena_score
    assert best.wave == 2
    assert game.arena_endless_best == best
    assert "New endless arena best!" in game.run_summary()
    assert "Endless Arena" in game.share_summary_line()
    assert "fallen on wave 2" in game.death_banner_lines()[0]
    assert game.death_banner_lines()[0].startswith("Endless Arena")
    assert any(
        "Endless Arena:" in line for line in game.records_lines()
    )
    summary = game.summary_lines()
    assert any("Endless Arena" in line for line in summary)


def test_fixed_death_never_writes_the_endless_section(tmp_path):
    records = tmp_path / "records.json"
    game = Game(seed=42, arena=True, records_path=records)
    _clear_wave(game)
    assert game.choose_arena_reward("press_on")
    _kill_hero(game)
    assert not game.player.is_alive
    arena_path = tmp_path / "arena.json"
    assert load_arena_best(arena_path) is not None
    assert load_arena_endless_best(arena_path) is None
    data = json.loads(arena_path.read_text(encoding="utf-8"))
    assert "endless_best" not in data


def test_restart_banks_the_endless_best(tmp_path):
    records = tmp_path / "records.json"
    game = Game(seed=42, arena_endless=True, records_path=records)
    _clear_wave(game)
    assert game.choose_arena_reward("heal")
    fresh = handle_key(pygame.K_r, game)
    assert fresh.choosing_difficulty and not fresh.arena_active
    best = load_arena_endless_best(tmp_path / "arena.json")
    assert best is not None and best.score == 550
    assert fresh.arena_endless_best == best
    assert load_arena_best(tmp_path / "arena.json") is None


# -- saves ------------------------------------------------------------------


def test_endless_save_roundtrip_and_old_saves():
    game = Game(seed=1234, arena_endless=True)
    game.wait()
    data = game.to_save_data()
    assert data["arena_active"] is True
    assert data["arena_endless"] is True
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.arena_active and loaded.arena_endless
    assert loaded.arena_wave == 1
    # An older arena save (no endless field) loads as fixed.
    old = copy.deepcopy(data)
    del old["arena_endless"]
    loaded_old = Game.from_save_data(old)
    assert loaded_old.arena_active and not loaded_old.arena_endless


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(arena_endless="yes"),
        lambda d: d.update(arena_endless=True, arena_active=False),
    ],
)
def test_corrupt_endless_saves_rejected(mutate):
    game = Game(seed=1234, arena_endless=True)
    data = game.to_save_data()
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
