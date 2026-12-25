"""First-run tutorial hints: selection, dismissal, persistence."""

import json

import pygame
import pytest

from aetherfall.core.hints import (
    HINT_AIM_WARNING,
    HINT_IDS,
    HINT_MOVE_ATTACK,
    HINT_POTION,
    HINT_STAIRS,
    HintContext,
    current_hint,
    hint_text,
    normalize_seen_hints,
)
from aetherfall.core.palette import (
    load_hint_preferences,
    save_hint_preferences,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
from aetherfall.main import Game, draw, handle_key, parse_cli_args


def context(**overrides):
    return HintContext(**overrides)


# -- pure selection ---------------------------------------------------


def test_no_hint_without_context():
    assert current_hint(context(), frozenset()) is None


def test_move_attack_at_run_start():
    assert (
        current_hint(context(at_run_start=True), frozenset())
        == HINT_MOVE_ATTACK
    )


def test_priority_aim_over_potion_over_stairs_over_move():
    full = context(
        at_run_start=True,
        enemy_aiming=True,
        hp_fraction=0.2,
        potions_carried=1,
        stairs_visible=True,
    )
    assert current_hint(full, frozenset()) == HINT_AIM_WARNING
    assert current_hint(full, {HINT_AIM_WARNING}) == HINT_POTION
    assert (
        current_hint(full, {HINT_AIM_WARNING, HINT_POTION}) == HINT_STAIRS
    )
    assert (
        current_hint(
            full, {HINT_AIM_WARNING, HINT_POTION, HINT_STAIRS}
        )
        == HINT_MOVE_ATTACK
    )
    assert current_hint(full, set(HINT_IDS)) is None


def test_potion_hint_needs_hurt_and_carried():
    assert (
        current_hint(
            context(hp_fraction=0.51, potions_carried=2), frozenset()
        )
        is None
    )
    assert (
        current_hint(
            context(hp_fraction=0.5, potions_carried=0), frozenset()
        )
        is None
    )
    assert (
        current_hint(
            context(hp_fraction=0.5, potions_carried=1), frozenset()
        )
        == HINT_POTION
    )


def test_stairs_hint_only_when_seen():
    assert current_hint(context(), frozenset()) is None
    assert (
        current_hint(context(stairs_visible=True), frozenset())
        == HINT_STAIRS
    )
    assert (
        current_hint(context(standing_on_stairs=True), frozenset())
        == HINT_STAIRS
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"alive": False},
        {"choosing_difficulty": True},
        {"overlay_open": True},
        {"targeting": True},
    ],
)
def test_hint_suppressed_states(overrides):
    ctx = context(at_run_start=True, enemy_aiming=True, **overrides)
    assert current_hint(ctx, frozenset()) is None


def test_disabled_hints_never_show():
    ctx = context(at_run_start=True, enemy_aiming=True)
    assert current_hint(ctx, frozenset(), enabled=False) is None


def test_normalize_seen_hints():
    assert normalize_seen_hints(["potion", "bogus", 3]) == {"potion"}
    assert normalize_seen_hints({"stairs": True, "potion": False}) == {
        "stairs"
    }
    assert normalize_seen_hints(None) == frozenset()
    assert normalize_seen_hints("potion") == frozenset()
    assert normalize_seen_hints(42) == frozenset()


def test_hint_text_labels_and_dismiss_key():
    for hint_id in HINT_IDS:
        for large in (False, True):
            text = hint_text(
                hint_id,
                move_keys="Arrows/WASD",
                heal_key="Q",
                descend_key=">",
                smoke_key="V",
                dismiss_key="F7",
                large_text=large,
            )
            assert text.startswith("Hint:")
            assert "(F7 dismiss)" in text
    assert hint_text(
        "bogus",
        move_keys="",
        heal_key="",
        descend_key="",
        smoke_key="",
        dismiss_key="",
    ) == ""


# -- settings persistence ---------------------------------------------


def test_hint_preferences_round_trip_and_additive(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"palette": "colorblind"}))
    assert load_hint_preferences(path) == (True, frozenset())
    assert save_hint_preferences(False, {"potion", "stairs"}, path)
    enabled, seen = load_hint_preferences(path)
    assert enabled is False
    assert seen == {"potion", "stairs"}
    data = json.loads(path.read_text())
    assert data["palette"] == "colorblind"  # other keys preserved
    assert data["hints_seen"] == ["potion", "stairs"]  # canonical order


def test_hint_preferences_corrupt_file(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    assert load_hint_preferences(path) == (True, frozenset())
    path.write_text(json.dumps({"hints_enabled": "no", "hints_seen": 7}))
    assert load_hint_preferences(path) == (True, frozenset())


# -- game integration ---------------------------------------------------


def test_first_run_shows_move_hint_without_spending_turn():
    game = Game(seed=1234)
    assert game.current_hint_id() == HINT_MOVE_ATTACK
    assert "Arrows/WASD" in game.hint_line()
    assert game.turn_count == 0


def test_moving_completes_move_hint():
    game = Game(seed=1234)
    for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
        before = game.player.position
        game.player_move(dx, dy)
        if game.player.position != before:
            break
    assert HINT_MOVE_ATTACK in game.hints_seen
    assert game.current_hint_id() != HINT_MOVE_ATTACK


def test_seen_hints_do_not_reshow():
    game = Game(seed=1234, hints_seen={HINT_MOVE_ATTACK})
    assert game.current_hint_id() is None
    assert game.hint_line() is None


def test_f7_dismisses_then_toggles(tmp_path):
    path = tmp_path / "settings.json"
    game = Game(seed=1234, palette_path=path)
    handle_key(pygame.K_DELETE, game)
    assert game.hints_seen == {HINT_MOVE_ATTACK}
    assert game.turn_count == 0  # free action
    assert load_hint_preferences(path) == (True, {HINT_MOVE_ATTACK})
    handle_key(pygame.K_DELETE, game)  # nothing showing: toggle off
    assert game.hints_enabled is False
    assert load_hint_preferences(path)[0] is False
    handle_key(pygame.K_DELETE, game)  # and back on
    assert game.hints_enabled is True


def test_hints_key_is_remappable_default_f7():
    assert DEFAULT_KEYBINDINGS["hints"] == (pygame.K_DELETE,)


def test_disabled_hints_show_nothing():
    game = Game(seed=1234, hints_enabled=False)
    assert game.current_hint_id() is None
    assert game.hint_line() is None


def test_potion_hint_and_completion():
    game = Game(seed=1234, hints_seen={HINT_MOVE_ATTACK})
    game.player.hp = game.player.max_hp // 4
    assert game.potion_count() > 0
    assert game.current_hint_id() == HINT_POTION
    assert "Q" in game.hint_line()
    game.use_potion()
    assert HINT_POTION in game.hints_seen


def test_stairs_hint_and_completion():
    game = Game(seed=1234, hints_seen={HINT_MOVE_ATTACK})
    game.visible.add(game.stairs)
    assert game.current_hint_id() == HINT_STAIRS
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert HINT_STAIRS in game.hints_seen


def test_aim_hint_priority_and_completion():
    game = Game(seed=1234, hints_seen={HINT_MOVE_ATTACK})
    enemy = game.enemies[0]
    enemy.position = game.player.position
    enemy.aiming = True
    game.visible.add(enemy.position)
    assert game.current_hint_id() == HINT_AIM_WARNING
    game._hint_displayed = HINT_AIM_WARNING  # as draw() records it
    game.wait()
    assert HINT_AIM_WARNING in game.hints_seen


def test_hint_hidden_on_menu_and_overlay():
    game = Game(seed=1234, choosing_difficulty=True)
    assert game.current_hint_id() is None
    game.choosing_difficulty = False
    game.overlay = "help"
    assert game.current_hint_id() is None


def test_hints_survive_restart_and_load_carry():
    game = Game(
        seed=1234, hints_enabled=False, hints_seen={HINT_POTION}
    )
    fresh = handle_key(pygame.K_r, game)
    assert fresh.hints_enabled is False
    assert fresh.hints_seen == {HINT_POTION}


def test_cli_hints_flag():
    assert parse_cli_args([]).hints is None
    assert parse_cli_args(["--hints"]).hints is True
    assert parse_cli_args(["--no-hints"]).hints is False


def test_help_mentions_hints_key():
    game = Game(seed=1234)
    assert any("hints Delete" in line for line in game.help_lines())


@pytest.mark.parametrize("large_text", [False, True])
@pytest.mark.parametrize("renderer", ["sprites", "shapes"])
@pytest.mark.parametrize("palette", ["default", "colorblind"])
def test_draw_with_hint_all_modes(large_text, renderer, palette):
    pygame.init()
    screen = pygame.display.set_mode((44 * 24, 28 * 24 + 176))
    font = pygame.font.SysFont(None, 20)
    game = Game(seed=1234, large_text=large_text, palette=palette)
    assert game.hint_line() is not None
    draw(screen, game, font, renderer=renderer)
    assert game._hint_displayed == HINT_MOVE_ATTACK
