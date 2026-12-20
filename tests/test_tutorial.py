"""Guided tutorial: scripted safe floor, step flow, skip/complete,
first-launch gating, menu replay, and additive save state."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.palette import (
    load_tutorial_seen_preference,
    save_palette_preference,
    save_tutorial_seen_preference,
)
from aetherfall.core.tutorial import (
    TUTORIAL_DONE,
    TUTORIAL_STEPS,
    advance_step,
    normalize_tutorial_step,
    step_number,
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


def _walk_to_stairs(game):
    while game.player.position != game.stairs:
        game.player_move(1, 0)


def _play_canonical(game):
    """Move, bump, shoot, heal, descend — the intended path."""
    game.player_move(1, 0)
    assert game.tutorial_step == "attack"
    game.player_move(1, 0)
    game.player_move(1, 0)  # bump the melee dummy
    assert game.tutorial_step == "bow"
    game.shoot()
    assert game.tutorial_step == "potion"
    assert game.player.hp < game.player.max_hp
    game.use_potion()
    assert game.tutorial_step == "descend"
    _walk_to_stairs(game)
    game.descend()


def test_pure_step_sequencing():
    assert TUTORIAL_STEPS == ("move", "attack", "bow", "potion", "descend")
    assert advance_step("move", "move") == "attack"
    assert advance_step("attack", "move") == "attack"  # repeat: no-op
    assert advance_step("move", "bow") == "potion"  # later verb jumps
    assert advance_step("descend", "descend") == TUTORIAL_DONE
    assert advance_step(TUTORIAL_DONE, "move") == TUTORIAL_DONE
    assert advance_step("move", "nonsense") == "move"
    assert normalize_tutorial_step("bogus") == "move"
    assert step_number("potion") == 4


def test_tutorial_room_is_scripted_and_seed_independent():
    games = [
        Game(seed=seed, tutorial=True, hero_class=hero_class)
        for seed, hero_class in ((1, "wanderer"), (999, "pyromancer"))
    ]
    for game in games:
        assert game.tutorial_active
        assert not game.choosing_difficulty
        assert game.level == 1
        assert game.player.position == (6, 14)
        assert game.stairs == (36, 14)
        assert [e.name for e in game.enemies] == ["Training Dummy"] * 2
        assert game.traps == [] and game.doors == [] and game.shrines == []
        assert game.floor_event is None
        assert "Lesson 1/5" in game.log[-1]
    assert games[0].grid == games[1].grid


def test_canonical_playthrough_starts_fresh_real_run():
    game = Game(seed=1234, tutorial=True)
    _play_canonical(game)
    assert not game.tutorial_active
    assert game.tutorial_step == TUTORIAL_DONE
    assert game.level == 1
    assert game.turn_count == 0
    assert game.enemies_defeated == 0
    assert game.player.hp == game.player.max_hp
    assert game.inventory["health_potion"] == 1
    assert game.inventory["arrows"] == 12
    assert "Tutorial complete" in game.log[-1]
    # The real floor is exactly the seed's normal floor 1.
    fresh = Game(seed=1234)
    assert game.grid == fresh.grid
    assert game.player.position == fresh.player.position
    assert [e.position for e in game.enemies] == [
        e.position for e in fresh.enemies
    ]


@pytest.mark.parametrize("hero_class", ["wanderer", "warden", "pyromancer"])
def test_every_class_can_finish(hero_class):
    game = Game(seed=7, tutorial=True, hero_class=hero_class)
    _play_canonical(game)
    assert not game.tutorial_active
    assert game.hero_class == hero_class


def test_dummies_never_move_or_hurt_the_hero():
    game = Game(seed=3, tutorial=True)
    positions = [e.position for e in game.enemies]
    for _ in range(5):
        game.wait()
    assert [e.position for e in game.enemies] == positions
    assert game.player.hp == game.player.max_hp
    assert game.tutorial_step == "move"  # waiting teaches nothing


def test_descend_before_last_lesson_is_blocked_with_prompt():
    game = Game(seed=3, tutorial=True)
    game.player.position = game.stairs
    game.descend()
    assert game.tutorial_active
    assert game.tutorial_step == "move"
    assert "Finish the lesson first" in game.log[-1]


def test_skip_with_esc_starts_real_run():
    game = Game(seed=5, tutorial=True)
    game = handle_key(pygame.K_ESCAPE, game)
    assert not game.tutorial_active
    assert game.level == 1
    assert "Tutorial skipped" in game.log[-1]
    assert game.grid == Game(seed=5).grid


def test_esc_while_targeting_cancels_targeting_not_tutorial():
    game = Game(seed=5, tutorial=True)
    game.player_move(1, 0)
    game.player_move(1, 0)
    game.player_move(1, 0)
    assert game.cycle_target() is not None
    game = handle_key(pygame.K_ESCAPE, game)
    assert game.tutorial_active
    assert not game.targeting_mode


def test_menu_zero_starts_tutorial_with_selected_class():
    game = Game(seed=5, choosing_difficulty=True)
    assert any("0 tutorial" in line for line in game.difficulty_menu_lines())
    game = handle_key(pygame.K_6, game)  # pyromancer
    game = handle_key(pygame.K_0, game)
    assert game.tutorial_active
    assert not game.choosing_difficulty
    assert game.hero_class == "pyromancer"


def test_out_of_order_play_restocks_lesson_needs():
    game = Game(seed=5, tutorial=True)
    # Drink the potion at full HP and waste every arrow first.
    game.use_potion()
    assert game.tutorial_step == "descend"  # soft sequence jumped
    game.tutorial_step = "potion"  # rewind to prove the restock
    game._ensure_tutorial_target()
    assert game.potion_count() >= 1
    assert game.player.hp == game.player.max_hp - 10
    game.inventory["arrows"] = 0
    game.enemies = [e for e in game.enemies if not e.is_alive]
    game.tutorial_step = "bow"
    game._ensure_tutorial_target()
    assert game.arrow_count() >= 1
    assert any(e.is_alive for e in game.enemies)


def test_first_launch_gating():
    plain = parse_cli_args([])
    assert should_auto_tutorial(plain, tutorial_seen=False)
    assert not should_auto_tutorial(plain, tutorial_seen=True)
    seeded = parse_cli_args(["--seed", "42"])
    assert not should_auto_tutorial(seeded, tutorial_seen=False)
    daily = parse_cli_args(["--daily"])
    assert not should_auto_tutorial(daily, tutorial_seen=False)
    forced = parse_cli_args(["--tutorial"])
    assert should_auto_tutorial(forced, tutorial_seen=True)
    suppressed = parse_cli_args(["--no-tutorial"])
    assert not should_auto_tutorial(suppressed, tutorial_seen=False)


def test_seen_flag_persists_and_preserves_other_settings(tmp_path):
    settings = tmp_path / "settings.json"
    assert not load_tutorial_seen_preference(settings)
    save_palette_preference("colorblind", settings)
    game = Game(seed=5, tutorial=True, palette_path=settings)
    assert load_tutorial_seen_preference(settings)
    # Palette preference survived the tutorial-seen write.
    from aetherfall.core.palette import load_palette_preference

    assert load_palette_preference(settings) == "colorblind"
    save_tutorial_seen_preference(False, settings)
    assert not load_tutorial_seen_preference(settings)
    assert game.tutorial_active


def test_save_roundtrip_mid_lesson_and_old_save(tmp_path):
    game = Game(seed=11, tutorial=True)
    game.player_move(1, 0)
    path = tmp_path / "save.json"
    game.save_to_file(path)
    loaded = Game.load_from_file(path)
    assert loaded.tutorial_active
    assert loaded.tutorial_step == "attack"
    assert loaded.player.position == game.player.position
    # Old saves (no tutorial fields) load as a real run.
    data = game.to_save_data()
    del data["tutorial_active"], data["tutorial_step"]
    old = Game.from_save_data(copy.deepcopy(data))
    assert not old.tutorial_active


def test_corrupt_tutorial_save_fields_rejected():
    game = Game(seed=11, tutorial=True)
    for field, value in (
        ("tutorial_active", "yes"),
        ("tutorial_step", "dance"),
        ("tutorial_step", TUTORIAL_DONE),  # active with no lesson
    ):
        data = game.to_save_data()
        data[field] = value
        with pytest.raises(SaveError):
            Game.from_save_data(data)


def test_hud_prompt_both_text_sizes_and_draw():
    pygame.init()
    pygame.display.set_mode((64, 64))
    font = pygame.font.SysFont(None, 20)
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    for large_text in (False, True):
        game = Game(seed=5, tutorial=True, large_text=large_text)
        assert any(
            "TUTORIAL 1/5" in line and "Esc skips" in line
            for line in game.hud_lines()
        )
        for renderer in ("sprites", "shapes"):
            for palette in ("default", "colorblind", "high_contrast"):
                draw(screen, game, font, renderer=renderer, palette=palette)


def test_normal_game_has_no_tutorial():
    game = Game(seed=5)
    assert not game.tutorial_active
    assert not any("TUTORIAL" in line for line in game.hud_lines())
    assert not game.skip_tutorial()
