"""Main quest chain: five beats, tracker, finale choice, skips.

Deterministic and additive: no RNG stream, no generation or
spawn change, old saves infer their stage silently, corrupt
quest state is a readable SaveError.
"""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.main_quest import (
    FINALE_CHOICES,
    QUEST_BEATS,
    QUEST_TEXT,
    beat_satisfied,
    legacy_quest_state,
    quest_text,
    validate_quest_state,
)
from aetherfall.core.savegame import SaveError
from aetherfall.keybindings import apply_keybinding_overrides
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    minimap_rect,
    overlay_panel_rect,
    parse_cli_args,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )


def finale_game(**kwargs) -> Game:
    game = Game(seed=42, **kwargs)
    game.quest_stage = 5
    game.quest_boss_kills = 3
    game.overlay = "quest"
    return game


# -- the table / pure rules -------------------------------------------


def test_table_parity_and_beat_shape():
    assert set(QUEST_TEXT["en"]) == set(QUEST_TEXT["pt"])
    assert [beat.depth for beat in QUEST_BEATS] == [3, 5, 8, 10, 15]
    assert [beat.kind for beat in QUEST_BEATS] == [
        "reach", "boss", "reach", "boss", "boss",
    ]
    for beat in QUEST_BEATS:
        for field in ("title", "objective", "short", "story", "reward"):
            assert quest_text(f"beat.{beat.key}.{field}", "en")
            assert quest_text(f"beat.{beat.key}.{field}", "pt")
    for choice in FINALE_CHOICES:
        for field in ("label", "effect", "ending"):
            assert quest_text(f"finale.{choice}.{field}", "pt")
    assert quest_text("no.such.key", "pt") == ""


def test_beat_satisfied_and_legacy_inference():
    assert not beat_satisfied(QUEST_BEATS[0], 2, 0)
    assert beat_satisfied(QUEST_BEATS[0], 3, 0)
    assert not beat_satisfied(QUEST_BEATS[1], 9, 0)
    assert beat_satisfied(QUEST_BEATS[1], 5, 1)
    # Depth proves the seals above it fell (bosses seal stairs).
    assert legacy_quest_state(1) == (0, 0)
    assert legacy_quest_state(3) == (1, 0)
    assert legacy_quest_state(5) == (1, 0)  # boss still alive here
    assert legacy_quest_state(6) == (2, 1)
    assert legacy_quest_state(12) == (4, 2)
    assert legacy_quest_state(15) == (4, 2)
    assert legacy_quest_state(16) == (5, 3)


def test_validate_quest_state_rejects_corrupt():
    good = {
        "enabled": True, "stage": 2, "boss_kills": 1,
        "finale_choice": None, "abandoned": False,
    }
    assert validate_quest_state(good) == good
    for bad in (
        "quest",
        {**good, "enabled": "yes"},
        {**good, "stage": 6},
        {**good, "stage": True},
        {**good, "boss_kills": -1},
        {**good, "boss_kills": 0},  # stage 2 claims first seal
        {**good, "finale_choice": "seal"},  # before third seal
        {**good, "finale_choice": "burn"},
        {**good, "stage": 5, "boss_kills": 3,
         "finale_choice": "seal", "abandoned": True},
    ):
        with pytest.raises((TypeError, ValueError)):
            validate_quest_state(bad)


# -- tracker / overlay --------------------------------------------------


def test_tracker_hud_and_overlay_are_free():
    game = Game(seed=42)
    assert game.quest_tracker_text() == "QUEST 1/5 depth 3 (J)"
    assert any("QUEST 1/5" in line for line in game.hud_lines())
    assert any("quest" in message.lower() for message in game.log)
    turns = game.turn_count
    handle_key(pygame.K_j, game)
    assert game.overlay == "quest" and game.turn_count == turns
    lines = game.quest_lines()
    assert any("[>] 1. The Sunken Light" in l for l in lines)
    assert any("Current objective: Descend to depth 3." in l for l in lines)
    # Other keys wait; another overlay key switches; Esc closes.
    handle_key(pygame.K_w, game)
    assert game.overlay == "quest" and game.turn_count == turns
    handle_key(pygame.K_i, game)
    assert game.overlay == "inventory"
    handle_key(pygame.K_j, game)
    assert game.overlay == "quest"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    # Menu and seed entry open it too, without starting the run.
    menu = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_j, menu)
    assert menu.overlay == "quest" and menu.choosing_difficulty
    handle_key(pygame.K_ESCAPE, menu)
    handle_key(pygame.K_s, menu)
    handle_key(pygame.K_j, menu)
    assert menu.overlay == "quest" and menu.entering_seed
    # Remapped quest key is what the tracker advertises.
    bindings, errors = apply_keybinding_overrides({"quest": "z"})
    assert errors == []
    remapped = Game(seed=42, keybindings=bindings)
    assert remapped.quest_tracker_text().endswith("(Z)")
    handle_key(pygame.K_z, remapped)
    assert remapped.overlay == "quest"


def test_help_and_menu_advertise_quest():
    game = Game(seed=42, choosing_difficulty=True)
    assert any("quest J" in line for line in game.help_lines())
    assert any("J quest" in line for line in game.difficulty_menu_lines())


# -- beat progression ---------------------------------------------------


def test_reach_beats_reward_once_and_cascade():
    game = Game(seed=42)
    potions = game.inventory["health_potion"]
    game.level = 3
    game._quest_check()
    assert game.quest_stage == 1
    assert game.inventory["health_potion"] == potions + 1
    assert any("Quest beat complete (1/5)" in m for m in game.log)
    game._quest_check()  # exactly once
    assert game.inventory["health_potion"] == potions + 1
    # Cascade: depth 8 + first boss already down satisfies 2 and 3.
    game.level = 8
    game.quest_boss_kills = 1
    game.player.hp = 20
    game._quest_check()
    assert game.quest_stage == 3
    assert game.inventory["regeneration_potion"] == 1
    assert game.player.hp == 30  # rest heals 25% of 40
    assert game.quest_tracker_text().startswith("QUEST 4/5")


def test_boss_defeat_advances_seal_beats():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None
    game.quest_stage = 1  # depth-3 beat already done
    boss.hp = 0
    game._check_boss_defeat()
    assert game.quest_boss_kills == 1
    assert game.quest_stage == 2
    game._check_boss_defeat()  # reward/kill counted once
    assert game.quest_boss_kills == 1


def test_descend_advances_reach_beat():
    game = Game(seed=42)
    game.level = 2
    game._generate_level()
    game.player.position = game.stairs
    game.descend()
    assert game.level == 3
    assert game.quest_stage == 1


def test_lore_off_suppresses_story_not_objective():
    game = Game(seed=42, lore=False)
    game.level = 3
    game._quest_check()
    assert any("Quest beat complete" in m for m in game.log)
    assert not any("pooled light is real" in m for m in game.log)


# -- finale choice --------------------------------------------------------


@pytest.mark.parametrize(
    "key,choice",
    [(pygame.K_1, "seal"), (pygame.K_2, "claim"), (pygame.K_3, "leave")],
)
def test_finale_choices_apply_and_close(key, choice):
    game = finale_game()
    game.player.hp = 10
    attack, max_hp = game.player.attack, game.player.max_hp
    greater = game.inventory.get("greater_health_potion", 0)
    arrows = game.inventory["arrows"]
    turns = game.turn_count
    handle_key(key, game)
    assert game.quest_finale_choice == choice
    assert game.overlay is None and game.turn_count == turns
    assert game.quest_tracker_text() == ""
    assert any("Quest complete" in m for m in game.log)
    if choice == "seal":
        assert game.player.max_hp == max_hp + 2
        assert game.player.hp == game.player.max_hp
    elif choice == "claim":
        assert game.player.attack == attack + 2
        assert game.player.max_hp == max_hp - 4
        assert game.player.hp == 10
    else:
        assert game.inventory["greater_health_potion"] == greater + 1
        assert game.inventory["arrows"] == arrows + 12
    # Choosing again does nothing.
    assert not game.choose_quest_finale(choice)


def test_finale_defers_with_esc_and_waits_for_other_keys():
    game = finale_game()
    handle_key(pygame.K_w, game)  # waits, no turn spent
    assert game.overlay == "quest" and game.turn_count == 0
    handle_key(pygame.K_ESCAPE, game)  # defer
    assert game.overlay is None and game.quest_finale_pending
    assert game.quest_tracker_text() == "QUEST FINALE (J)"
    handle_key(pygame.K_j, game)  # reopen and decide later
    assert game.overlay == "quest"
    handle_key(pygame.K_KP2, game)
    assert game.quest_finale_choice == "claim"


def test_third_seal_opens_finale_overlay():
    game = Game(seed=42)
    game.quest_stage = 4
    game.quest_boss_kills = 3
    game.level = 15
    game._quest_check()
    assert game.quest_stage == 5 and game.quest_finale_pending
    assert game.overlay == "quest"
    assert any("Seal the aether" in l for l in game.quest_lines())


def test_death_never_trapped_behind_finale():
    game = finale_game()
    game.player.hp = 0
    game._announce_death()
    assert game.overlay is None


# -- skipping -------------------------------------------------------------


def test_abandon_from_quest_page():
    game = Game(seed=42)
    handle_key(pygame.K_j, game)
    handle_key(pygame.K_9, game)
    assert game.quest_abandoned and game.overlay is None
    assert game.quest_tracker_text() == ""
    game.level = 8
    game.quest_boss_kills = 1
    potions = game.inventory["health_potion"]
    game._quest_check()  # no progress or rewards after abandoning
    assert game.quest_stage == 0
    assert game.inventory["health_potion"] == potions
    handle_key(pygame.K_j, game)
    assert any("set the quest aside" in l for l in game.quest_lines())


def test_no_quest_disables_everything():
    game = Game(seed=42, quest=False)
    assert game.quest_tracker_text() == ""
    assert not any("QUEST" in line for line in game.hud_lines())
    game.level = 15
    game.quest_boss_kills = 3
    game._quest_check()
    assert game.quest_stage == 0 and game.overlay is None
    assert any("off for this run" in l for l in game.quest_lines())
    assert parse_cli_args(["--no-quest"]).quest is False
    assert parse_cli_args(["--quest"]).quest is True
    assert parse_cli_args([]).quest is None


def test_tutorial_has_no_quest_progress():
    game = Game(seed=42, tutorial=True)
    assert game.quest_tracker_text() == ""
    game.level = 3
    game._quest_check()
    assert game.quest_stage == 0


def test_restart_and_new_run_reset_quest():
    game = finale_game()
    game.choose_quest_finale("seal")
    fresh = handle_key(pygame.K_r, game)
    assert fresh.quest_stage == 0
    assert fresh.quest_finale_choice is None
    assert fresh.quest_enabled
    menu = Game(seed=42, choosing_difficulty=True, quest=False)
    menu.quest_stage = 3
    assert menu.choose_difficulty("normal")
    assert menu.quest_stage == 0 and not menu.quest_enabled


# -- save / load ------------------------------------------------------------


def test_save_round_trip_and_legacy_inference():
    game = finale_game()
    game.overlay = None
    data = game.to_save_data()
    assert data["main_quest"]["stage"] == 5
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.quest_stage == 5 and loaded.quest_finale_pending
    loaded.choose_quest_finale("leave")
    again = Game.from_save_data(loaded.to_save_data())
    assert again.quest_finale_choice == "leave"
    # Pre-quest save: stage inferred silently, no rewards replayed.
    legacy = copy.deepcopy(data)
    del legacy["main_quest"]
    legacy["level"] = 12
    arrows = legacy["inventory"].get("arrows", 0)
    inferred = Game.from_save_data(legacy)
    assert (inferred.quest_stage, inferred.quest_boss_kills) == (4, 2)
    assert inferred.inventory.get("arrows", 0) == arrows
    assert not any("Quest beat" in m for m in inferred.log)


def test_corrupt_quest_save_rejected():
    game = Game(seed=42)
    for bad in (
        {"stage": 9},
        {"stage": 2, "boss_kills": 0},
        {"stage": 5, "boss_kills": 3, "finale_choice": "burn"},
        "yes",
    ):
        data = game.to_save_data()
        data["main_quest"] = bad
        with pytest.raises(SaveError):
            Game.from_save_data(data)


def test_generation_unchanged_by_quest():
    on = Game(seed=1234, quest=True)
    off = Game(seed=1234, quest=False)
    assert on.grid == off.grid
    assert [e.position for e in on.enemies] == [
        e.position for e in off.enemies
    ]
    assert on.stairs == off.stairs


# -- layout / rendering -----------------------------------------------------


@pytest.mark.parametrize("large_text", [False, True])
def test_quest_overlay_and_hud_fit(large_text):
    for game in (
        Game(seed=42, large_text=large_text),
        finale_game(large_text=large_text),
    ):
        lines = game.quest_lines()
        (left, top, width, height), _spacing = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
        assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
        font = pygame.font.SysFont(
            None, 24 if large_text else 20, bold=large_text
        )
        for line in lines:
            assert font.size(line)[0] <= width - 48, line
        minimap_left = minimap_rect(
            GRID_WIDTH, GRID_HEIGHT,
            GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE,
        )[0]
        # The quest-bearing HUD line fits beside the minimap
        # (other lines keep their pre-quest fit guarantees).
        for line in game.hud_lines():
            if "QUEST" in line:
                assert font.size(line)[0] < minimap_left - 16, line


def test_draw_quest_overlay_both_renderers():
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        for large_text in (False, True):
            game = finale_game(large_text=large_text)
            draw(screen, game, font, renderer=renderer)
