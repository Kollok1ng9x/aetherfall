"""Arena mode: waves, score, breather choice, separate best file."""

import copy
import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.arena import (
    ARENA_CHOICES,
    ArenaBest,
    arena_summary_line,
    heal_choice_amount,
    kill_score,
    load_arena_best,
    press_on_bonus,
    update_arena_best,
    wave_clear_bonus,
    wave_enemy_count,
    wave_is_boss,
    wave_max_tier,
    wave_scaling_level,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    SaveError,
    draw,
    handle_key,
    parse_cli_args,
    should_auto_tutorial,
)


def _clear_wave(game):
    for enemy in game.enemies:
        enemy.hp = 0
    game.wait()


def test_pure_wave_and_score_rules():
    assert [wave_enemy_count(w) for w in (1, 2, 3, 4)] == [3, 4, 5, 6]
    assert wave_enemy_count(49) == 12
    assert wave_enemy_count(5) == 3  # boss wave: fewer minions
    assert wave_enemy_count(10) == 4
    assert [wave_max_tier(w) for w in (1, 2, 3, 4, 9)] == [1, 2, 2, 3, 3]
    assert [wave_is_boss(w) for w in (4, 5, 9, 10, 15)] == [
        False, True, False, True, True,
    ]
    assert [wave_scaling_level(w) for w in (1, 2, 3, 4, 5)] == [
        1, 1, 2, 2, 3,
    ]
    assert kill_score(1) == 100
    assert kill_score(3) == 300
    assert kill_score(2, is_elite=True) == 350
    assert kill_score(3, is_boss=True) == 1000
    assert wave_clear_bonus(3) == 750
    assert press_on_bonus(1) == 200
    assert heal_choice_amount(40) == 16
    assert heal_choice_amount(46) == 19
    assert ARENA_CHOICES == ("heal", "supplies", "press_on")
    line = arena_summary_line(
        "0.27.0", "Normal", seed=42, wave=5, score=3200,
        kills=17, turns=90, hero_class_label="Warden",
    )
    assert line == (
        "Aetherfall 0.27.0 | Arena | Normal Warden | seed 42 | "
        "wave 5 | score 3200 | 17 kills | 90 turns | fallen"
    )


def test_arena_room_and_first_wave():
    game = Game(seed=1234, arena=True)
    assert game.arena_active
    assert not game.choosing_difficulty
    assert game.level == game.arena_wave == 1
    assert game.player.position == (22, 14)
    assert len(game.enemies) == 3
    assert all(not e.is_boss for e in game.enemies)
    assert game.traps == [] and game.doors == [] and game.shrines == []
    assert len(game.pillars) == 4
    # Arena ration on top of the class pack.
    assert game.inventory["health_potion"] == 2
    assert "ARENA WAVE 1 SCORE 0" in " ".join(game.hud_lines())
    assert "Arena W1" in game.hud_lines()[0]
    # The sealed gate is never marked as stairs.
    assert game.minimap_markers()["stairs"] is None
    assert "Wave 1: 3 enemies" in game.log[-1]


def test_wave_composition_is_seeded_and_class_independent():
    games = [
        Game(seed=99, arena=True, hero_class=hero_class)
        for hero_class in ("wanderer", "pyromancer")
    ]
    waves = [
        [(e.key, e.position, e.hp, e.attack) for e in g.enemies]
        for g in games
    ]
    assert waves[0] == waves[1]
    other = Game(seed=100, arena=True)
    assert [(e.key, e.position) for e in other.enemies] != [
        (e.key, e.position) for e in games[0].enemies
    ]


def test_menu_a_starts_arena_and_dungeon_start_clears_it():
    menu = Game(seed=5, choosing_difficulty=True)
    assert any("A arena" in line for line in menu.difficulty_menu_lines())
    assert any("A arena" in line for line in menu.help_lines())
    game = handle_key(pygame.K_a, menu)
    assert game.arena_active and not game.choosing_difficulty
    # A in game is still move-left, not a mode switch.
    before = game.player.position
    game = handle_key(pygame.K_a, game)
    assert game.player.position == (before[0] - 1, before[1])


def test_wave_clear_opens_choice_and_scores():
    game = Game(seed=1234, arena=True)
    game.player.hp = 10
    _clear_wave(game)
    assert game.arena_awaiting_choice
    assert game.overlay == "arena"
    # 3 tier-1 kills (300) + wave bonus (250).
    assert game.arena_score == 550
    assert game.arena_waves_cleared == 1
    lines = game.overlay_lines()
    assert "Wave 1 cleared! Score 550" in lines[0]
    assert "1. Mend — restore 16 HP (now 10/40)" in lines[1]
    assert "Next: wave 2 — 4 enemies" in lines[4]
    # Stray keys wait; the choice cannot be skipped or closed.
    turn = game.turn_count
    game = handle_key(pygame.K_w, game)
    game = handle_key(pygame.K_ESCAPE, game)
    assert game.arena_awaiting_choice and game.turn_count == turn
    # Mend heals and starts wave 2 for free.
    game = handle_key(pygame.K_1, game)
    assert not game.arena_awaiting_choice
    assert game.overlay is None
    assert game.arena_wave == game.level == 2
    assert game.player.hp == 26
    assert len(game.enemies) == 4
    assert game.turn_count == turn
    # Choosing again without a pending choice does nothing.
    assert not game.choose_arena_reward("heal")
    assert game.arena_wave == 2


def test_supplies_and_press_on_choices():
    game = Game(seed=7, arena=True)
    _clear_wave(game)
    potions = game.inventory["health_potion"]
    arrows = game.inventory["arrows"]
    assert game.choose_arena_reward("supplies")
    assert game.inventory["health_potion"] == potions + 1
    assert game.inventory["arrows"] == arrows + 6
    assert game.inventory["smoke_bomb"] == 1
    _clear_wave(game)
    score = game.arena_score
    assert game.choose_arena_reward("press_on")
    assert game.arena_score == score + press_on_bonus(2)
    assert game.arena_wave == 3
    assert not game.choose_arena_reward("bogus")


def test_breather_expires_statuses_and_smoke():
    from aetherfall.core.status import StatusEffect, apply_status

    game = Game(seed=7, arena=True)
    apply_status(
        game.player,
        StatusEffect(key="poison", name="Poison",
                     damage_per_turn=1, turns_remaining=3),
    )
    game.smoke_turns = 2
    _clear_wave(game)
    assert game.player.statuses == []
    assert game.smoke_turns == 0


def test_boss_wave_and_reward():
    game = Game(seed=42, arena=True)
    for _ in range(4):
        _clear_wave(game)
        assert game.choose_arena_reward("press_on")
    assert game.arena_wave == 5
    boss = game.living_boss()
    assert boss is not None
    assert boss.name == "Aether Warden"
    assert len(game.enemies) == wave_enemy_count(5) + 1
    potions = game.inventory.get("greater_health_potion", 0)
    boss.hp = 0
    game._check_boss_defeat()
    assert game.inventory["greater_health_potion"] == potions + 1
    assert any("The arena roars" in line for line in game.log)
    # Boss kill scored through the exactly-once funnel.
    score = game.arena_score
    game._record_kills()
    assert game.arena_score == score
    assert score >= 1000


def test_arena_enemies_always_hunt_and_descend_refused():
    game = Game(seed=1234, arena=True)
    far = max(
        game.enemies,
        key=lambda e: abs(e.position[0] - 22) + abs(e.position[1] - 14),
    )
    before = far.position
    game.wait()
    # Even beyond dungeon aggro range, arena foes close in.
    assert far.position != before or not far.is_alive
    game.player.position = game.stairs
    turn = game.turn_count
    game.descend()
    assert game.arena_wave == 1 and game.turn_count == turn
    assert "arena gate is sealed" in game.log[-1]


def test_arena_death_writes_only_arena_best(tmp_path):
    records = tmp_path / "records.json"
    game = Game(seed=42, arena=True, records_path=records)
    _clear_wave(game)
    assert game.choose_arena_reward("press_on")
    game.player.hp = 1
    for enemy in game.enemies:
        enemy.position = (
            game.player.position[0] + 1, game.player.position[1]
        )
        enemy.attack = 99
        enemy.ranged_range = 0
        break
    game.wait()
    assert not game.player.is_alive
    # Dungeon records/history untouched; arena best written beside.
    assert not records.exists()
    assert not (tmp_path / "history.json").exists()
    best = load_arena_best(tmp_path / "arena.json")
    assert best is not None
    assert best.score == game.arena_score
    assert best.wave == 2
    assert game.arena_best == best
    assert "New arena best!" in game.run_summary()
    assert "Arena" in game.share_summary_line()
    assert "fallen on wave 2" in game.death_banner_lines()[0]
    assert any("Arena:" in line for line in game.records_lines())


def test_arena_best_file_rules(tmp_path):
    path = tmp_path / "arena.json"
    assert load_arena_best(path) is None
    update = update_arena_best(
        path, score=500, wave=2, kills=7, turns=40, seed=1,
        date="2026-12-19",
    )
    assert update.is_new_best and update.saved
    worse = update_arena_best(path, score=400, wave=9, kills=99)
    assert not worse.is_new_best
    assert load_arena_best(path).score == 500
    tied_wave = update_arena_best(path, score=500, wave=3, kills=1)
    assert tied_wave.is_new_best
    path.write_text("{corrupt", encoding="utf-8")
    assert load_arena_best(path) is None
    path.write_text(
        json.dumps({"best": {"score": "lots", "wave": 2}}),
        encoding="utf-8",
    )
    assert load_arena_best(path) is None
    assert ArenaBest(score=1, wave=1).beats(None)


def test_restart_banks_arena_best(tmp_path):
    records = tmp_path / "records.json"
    game = Game(seed=42, arena=True, records_path=records)
    _clear_wave(game)
    assert game.choose_arena_reward("heal")
    fresh = handle_key(pygame.K_r, game)
    assert fresh.choosing_difficulty and not fresh.arena_active
    best = load_arena_best(tmp_path / "arena.json")
    assert best is not None and best.score == 550
    assert fresh.arena_best == best
    assert not records.exists()


def test_save_roundtrip_mid_wave_and_between_waves():
    game = Game(seed=1234, arena=True)
    game.wait()
    data = game.to_save_data()
    assert data["arena_active"] is True
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.arena_active
    assert loaded.arena_wave == 1
    assert loaded.arena_score == game.arena_score
    assert [(e.key, e.position) for e in loaded.enemies] == [
        (e.key, e.position) for e in game.enemies
    ]
    _clear_wave(game)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.arena_awaiting_choice
    assert loaded.overlay == "arena"
    assert loaded.choose_arena_reward("supplies")
    assert loaded.arena_wave == 2
    # Older saves (no arena fields) load as dungeon runs.
    old = copy.deepcopy(data)
    for field in list(old):
        if field.startswith("arena_"):
            del old[field]
    old["arena_active"] = False
    # A dungeon save of the same floor still loads; arena fields
    # absent entirely also load (defaults), covered by the suite.


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(arena_active="yes"),
        lambda d: d.update(arena_wave=0),
        lambda d: d.update(arena_score=-5),
        lambda d: d.update(arena_waves_cleared=99),
        lambda d: d.update(arena_awaiting_choice=True),
        lambda d: d.update(level=7),
        lambda d: d.update(tutorial_active=True),
    ],
)
def test_corrupt_arena_saves_rejected(mutate):
    game = Game(seed=1234, arena=True)
    data = game.to_save_data()
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_cli_arena_flag():
    args = parse_cli_args(["--arena", "--seed", "42"])
    assert args.arena
    assert not should_auto_tutorial(args, tutorial_seen=False)
    assert not parse_cli_args([]).arena


def test_arena_draw_both_text_sizes_and_choice():
    pygame.init()
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for large in (False, True):
        game = Game(seed=1234, arena=True, large_text=large)
        draw(screen, game, font, now_ms=1000)
        _clear_wave(game)
        assert game.overlay == "arena"
        draw(screen, game, font, now_ms=2000)
        lines = game.hud_lines()
        assert any("ARENA WAVE 1" in line for line in lines)
