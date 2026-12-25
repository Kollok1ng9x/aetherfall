"""Fuzz/property hardening: random play, save roundtrips, corrupt files.

Deterministic (fixed RNG seeds) so any failure reproduces exactly.
The properties pinned here:

- Random keys through ``handle_key`` (menu, seed entry, overlays,
  targeting, restart, save/load) never crash and never leave the
  run in a state its own save loader would reject.
- ``to_save_data`` -> JSON -> ``from_save_data`` -> ``to_save_data``
  is the identity after arbitrary play, and continuing with the
  same keys after a load stays identical (modulo the log, whose
  saved tail is capped, and transient overlay/targeting UI).
- Simultaneously corrupting several save fields only ever raises
  ``SaveError``; a load that succeeds roundtrips and plays.
- Records/history/settings/keybindings files never raise on
  corrupt contents (binary bytes, deep nesting, junk JSON shapes).
- Junk menu/constructor/CLI inputs fail soft, never crash.
"""

import copy
import json
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.map_gen import FLOOR
from aetherfall.core.palette import (
    load_animation_speed_preference,
    load_brightness_preference,
    load_effects_intensity_preference,
    load_fullscreen_preference,
    load_language_preference,
    load_large_text_preference,
    load_lighting_preference,
    load_lore_preference,
    load_muted_preference,
    load_palette_preference,
    load_reduced_motion_preference,
)
from aetherfall.core.records import (
    load_class_records,
    load_history,
    load_records,
)
from aetherfall.core.achievements import AchievementState
from aetherfall.core.achievements_wave2 import Wave2State
from aetherfall.core.savegame import SaveError
from aetherfall.keybindings import load_keybindings
from aetherfall.main import Game, draw, handle_key, parse_cli_args

MOVE_KEYS = [
    pygame.K_w, pygame.K_a, pygame.K_s, pygame.K_d,
    pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT,
]
BOUND_KEYS = MOVE_KEYS + [
    pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE,
    pygame.K_TAB, pygame.K_f, pygame.K_q, pygame.K_e, pygame.K_b,
    pygame.K_v, pygame.K_g, pygame.K_x, pygame.K_c, pygame.K_t,
    pygame.K_m, pygame.K_i, pygame.K_l, pygame.K_p, pygame.K_r,
    pygame.K_0, pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4,
    pygame.K_5, pygame.K_6, pygame.K_7, pygame.K_9,
    pygame.K_BACKSPACE,
    pygame.K_F1, pygame.K_F2, pygame.K_F3, pygame.K_F4, pygame.K_F5,
    pygame.K_F6, pygame.K_F7, pygame.K_F9, pygame.K_F10, pygame.K_F11,
    pygame.K_F12,
]

JUNK = [
    None, True, False, 0, -1, 1, 2, 1.5, float("nan"), float("inf"),
    "", "x", "normal", [], [1, 2], ["a"], {}, {"a": 1},
    10**30, [None, None], ["a", "b"], [[[[1]]]], {"x": {"y": [1]}},
    [0, 0], [999, 999], [-1, -1],
]


@pytest.fixture(autouse=True)
def _isolated_files(tmp_path, monkeypatch):
    """Random save/load/restart keys must never touch the real home."""
    monkeypatch.setenv(
        "AETHERFALL_SAVE_PATH", str(tmp_path / "savegame.json")
    )
    pygame.init()
    pygame.display.set_mode((64, 64))


def random_key(rng: random.Random) -> int:
    roll = rng.random()
    if roll < 0.45:
        return rng.choice(MOVE_KEYS)
    if roll < 0.9:
        return rng.choice(BOUND_KEYS)
    return rng.randint(-5, 700)  # unbound / nonsense key codes


def assert_run_invariants(game: Game) -> None:
    grid = game.grid
    assert grid and all(len(row) == len(grid[0]) for row in grid)
    height, width = len(grid), len(grid[0])
    for fighter in [game.player, *game.enemies]:
        x, y = fighter.position
        assert 0 <= x < width and 0 <= y < height
        assert grid[y][x] == FLOOR
        assert fighter.hp <= fighter.max_hp
    for count in game.inventory.values():
        assert isinstance(count, int) and count >= 0
    assert all(isinstance(line, str) for line in game.log)
    assert game.level >= 1 and game.turn_count >= 0
    sx, sy = game.stairs
    assert grid[sy][sx] == FLOOR


def assert_save_roundtrip(game: Game) -> Game:
    data = game.to_save_data()
    loaded = Game.from_save_data(json.loads(json.dumps(data)))
    assert loaded.to_save_data() == data
    return loaded


def play_random_keys(game: Game, rng: random.Random, steps: int) -> Game:
    for _ in range(steps):
        game = handle_key(random_key(rng), game)
    return game


@pytest.mark.parametrize("seed", range(12))
def test_random_keys_never_crash_and_stay_valid(seed, tmp_path):
    rng = random.Random(10_000 + seed)
    game = Game(
        seed=seed,
        choosing_difficulty=(seed % 3 == 0),
        records_path=tmp_path / "records.json",
        log_export_path=tmp_path / "log.txt",
        show_intro=(seed % 5 == 0),
    )
    for step in range(300):
        game = handle_key(random_key(rng), game)
        if step % 60 == 59:
            assert_run_invariants(game)
            assert_save_roundtrip(game)
    assert_run_invariants(game)
    assert_save_roundtrip(game)


@pytest.mark.parametrize("seed", range(8))
def test_play_continues_identically_after_load(seed, tmp_path):
    rng = random.Random(20_000 + seed)
    # Restart/save/load/export legitimately diverge (random seed,
    # file state); keep pure gameplay + display keys.
    banned = {pygame.K_r, pygame.K_F5, pygame.K_F9, pygame.K_F12}
    keys = [
        key
        for key in (random_key(rng) for _ in range(240))
        if key not in banned
    ]
    game = Game(seed=seed, log_export_path=tmp_path / "log.txt")
    for key in keys[:120]:
        game = handle_key(key, game)
    loaded = assert_save_roundtrip(game)
    loaded.log_export_path = tmp_path / "log.txt"
    # Preferences are front-end state, never saved; the real load
    # path (handle_key) reattaches them, and preference toggles log
    # their new value, so mirror that reattach here. Lifetime
    # state (records, history, achievements, profile) is
    # reattached the same way, or the loaded run would re-toast
    # achievements the original already unlocked.
    for preference in (
        "keybindings", "palette", "large_text", "muted", "fullscreen",
        "lighting", "reduced_motion", "effects_intensity", "brightness",
        "lore", "lang", "animation_speed",
        "text_spacing", "music_enabled", "music_volume", "ui_scale",
        "hints_enabled", "companion_enabled", "seasonal_events",
        "dev_tools",
    ):
        setattr(loaded, preference, getattr(game, preference))
    loaded.hints_seen = set(game.hints_seen)
    loaded.records = dict(game.records)
    loaded.class_records = {
        difficulty: dict(per_class)
        for difficulty, per_class in game.class_records.items()
    }
    loaded.ascension_records = {
        difficulty: dict(per_tier)
        for difficulty, per_tier in game.ascension_records.items()
    }
    loaded.mode_records = {
        difficulty: dict(per_mode)
        for difficulty, per_mode in game.mode_records.items()
    }
    loaded.victories = dict(game.victories)
    loaded.daily_records = dict(game.daily_records)
    loaded.history = list(game.history)
    loaded.achievements = AchievementState.from_data(
        game.achievements.to_data()
    )
    loaded.achievements_wave2 = Wave2State.from_data(
        game.achievements_wave2.to_data()
    )
    loaded.profile = game.profile
    loaded.leaderboard = list(game.leaderboard)
    # Overlay/targeting are transient UI, never saved; normalize the
    # original to the fresh-load state before comparing continuations.
    game.close_overlay()
    game.cancel_targeting(log=False)
    for key in keys[120:]:
        game = handle_key(key, game)
        loaded = handle_key(key, loaded)
    original, continued = game.to_save_data(), loaded.to_save_data()
    # The saved log is a capped tail, so the loaded run's log is a
    # suffix-window of the original's; everything else is identical.
    original_log = original.pop("log")
    continued_log = continued.pop("log")
    if continued_log:
        assert original_log[-len(continued_log):] == continued_log
    assert continued == original


def test_loaded_low_hp_hero_can_take_turns():
    """Regression: from_save_data missed the _low_hp_warned latch, so
    a hero loaded at <=25% HP crashed on the next turn end."""
    game = Game(seed=42)
    game.player.hp = 1
    loaded = assert_save_roundtrip(game)
    for _ in range(5):
        loaded.wait()
    loaded.use_potion()
    loaded.wait()


def test_choose_hero_class_keeps_hero_on_the_floor():
    """Regression: picking a class in the menu swapped in a fresh
    hero at (0, 0), inside the border wall, until difficulty pick
    regenerated the floor; a save taken then was unloadable."""
    game = Game(seed=42, choosing_difficulty=True)
    spawn = game.player.position
    for hero_class in ("warden", "pyromancer", "wanderer"):
        assert game.choose_hero_class(hero_class)
        assert game.player.position == spawn
        assert_run_invariants(game)
        assert_save_roundtrip(game)


def _field_paths(data, prefix=()):
    if isinstance(data, dict):
        for key, value in data.items():
            yield prefix + (key,)
            yield from _field_paths(value, prefix + (key,))
    elif isinstance(data, list) and data:
        for index in range(min(len(data), 3)):
            yield prefix + (index,)
            yield from _field_paths(data[index], prefix + (index,))


def test_multi_field_save_corruption_only_raises_save_error(tmp_path):
    rng = random.Random(7)
    game = play_random_keys(
        Game(seed=99, log_export_path=tmp_path / "log.txt"), rng, 200
    )
    base = game.to_save_data()
    paths = list(_field_paths(base))
    for _ in range(600):
        data = copy.deepcopy(base)
        for _ in range(rng.randint(1, 6)):
            path = rng.choice(paths)
            try:
                current = data
                for key in path[:-1]:
                    current = current[key]
                if rng.random() < 0.2 and isinstance(path[-1], str):
                    current.pop(path[-1], None)
                else:
                    current[path[-1]] = copy.deepcopy(rng.choice(JUNK))
            except (KeyError, IndexError, TypeError, AttributeError):
                pass
        try:
            loaded = Game.from_save_data(data)
        except SaveError:
            continue
        # Any other exception type propagates and fails the test.
        # A load that succeeded must roundtrip and keep playing.
        loaded.log_export_path = tmp_path / "log.txt"
        assert_save_roundtrip(loaded)
        loaded = play_random_keys(loaded, rng, 20)
        assert_run_invariants(loaded)


def test_decor_kind_must_be_text_not_unhashable():
    """Regression: a list decor kind crashed with TypeError instead
    of the documented SaveError."""
    game = Game(seed=42)
    data = game.to_save_data()
    data["decor"] = [[game.player.position[0], game.player.position[1], ["x"]]]
    with pytest.raises(SaveError):
        Game.from_save_data(data)


SIDE_LOADERS = [
    load_records,
    load_class_records,
    load_history,
    load_keybindings,
    load_palette_preference,
    load_large_text_preference,
    load_muted_preference,
    load_fullscreen_preference,
    load_lighting_preference,
    load_reduced_motion_preference,
    load_brightness_preference,
    load_effects_intensity_preference,
    load_lore_preference,
    load_language_preference,
    load_animation_speed_preference,
]

CORRUPT_PAYLOADS = [
    b"\xff\xfe\x00\x01binary",
    b"",
    b"null",
    b"[1, 2, 3]",
    b'"just a string"',
    ("[" * 20000 + "]" * 20000).encode(),
    ('{"a":' * 5000 + "1" + "}" * 5000).encode(),
    b"\xef\xbb\xbf{}",  # BOM
    b'{"records": {"normal": {"depth": 3, "kills": 2, "turns": 9}}}',
]


@pytest.mark.parametrize("payload", CORRUPT_PAYLOADS)
def test_side_files_never_raise_on_corrupt_payloads(payload, tmp_path):
    path = tmp_path / "side.json"
    path.write_bytes(payload)
    for loader in SIDE_LOADERS:
        loader(path)  # must not raise


def _random_json(rng: random.Random, depth: int = 0):
    choices = ["int", "str", "bool", "none", "float"]
    if depth < 4:
        choices += ["list", "dict", "dict", "list"]
    kind = rng.choice(choices)
    if kind == "int":
        return rng.choice([0, 1, -1, 10**30, rng.randint(-100, 100)])
    if kind == "str":
        return rng.choice(["", "x", "normal", "move_up", "K_w"])
    if kind == "bool":
        return rng.choice([True, False])
    if kind == "none":
        return None
    if kind == "float":
        return rng.choice([1.5, float("nan"), float("inf")])
    if kind == "list":
        return [_random_json(rng, depth + 1) for _ in range(rng.randint(0, 5))]
    keys = [
        "records", "class_records", "history", "runs", "normal", "story",
        "hard", "wanderer", "palette", "muted", "move_up", "depth",
        "kills", "turns", "seed", "difficulty", "hero_class", "outcome",
    ]
    return {
        rng.choice(keys): _random_json(rng, depth + 1)
        for _ in range(rng.randint(0, 5))
    }


def test_side_files_never_raise_on_random_contents(tmp_path):
    rng = random.Random(11)
    path = tmp_path / "side.json"
    for _ in range(150):
        if rng.random() < 0.5:
            path.write_bytes(
                bytes(rng.randrange(256) for _ in range(rng.randint(0, 200)))
            )
        else:
            path.write_text(json.dumps(_random_json(rng)), encoding="utf-8")
        for loader in SIDE_LOADERS:
            loader(path)  # must not raise


def test_history_skips_unhashable_fields(tmp_path):
    """Regression: list/dict difficulty or hero_class crashed
    load_history with TypeError despite its never-raises contract."""
    path = tmp_path / "history.json"
    path.write_text(
        json.dumps(
            {
                "runs": [
                    {"difficulty": ["normal"], "depth": 3, "kills": 1},
                    {"difficulty": "normal", "hero_class": {"x": 1},
                     "depth": 3, "kills": 1},
                    {"difficulty": "normal", "depth": 3, "kills": 1},
                ]
            }
        ),
        encoding="utf-8",
    )
    runs = load_history(path)
    assert len(runs) == 1 and runs[0].depth == 3


def test_keybindings_corrupt_files_use_defaults(tmp_path):
    """Regression: non-UTF-8 or deeply nested keybindings crashed
    startup instead of falling back to default controls."""
    from aetherfall.keybindings import DEFAULT_KEYBINDINGS

    path = tmp_path / "keybindings.json"
    for payload in (b"\xff\xfe\x00\x01", ("[" * 20000 + "]" * 20000).encode()):
        path.write_bytes(payload)
        bindings, errors = load_keybindings(path)
        assert bindings == dict(DEFAULT_KEYBINDINGS)
        assert errors


def test_junk_menu_and_constructor_inputs_fail_soft():
    rng = random.Random(13)
    alphabet = "0123456789-+.eE abcXYZ\x00\n\t_"
    for _ in range(200):
        text = "".join(
            rng.choice(alphabet) for _ in range(rng.randint(0, 30))
        )
        game = Game(seed=1, choosing_difficulty=True)
        game.enter_seed(text)
        assert game.choose_difficulty(rng.choice(JUNK)) in (True, False)
        game = Game(seed=1, choosing_difficulty=True)
        assert game.choose_hero_class(rng.choice(JUNK)) in (True, False)
        Game(
            seed=rng.choice([0, -1, 10**30, 42]),
            difficulty=rng.choice(JUNK),
            hero_class=rng.choice(JUNK),
            palette=rng.choice(JUNK),
            brightness=rng.choice(JUNK),
            effects_intensity=rng.choice(JUNK),
            animation_speed=rng.choice(JUNK),
            lang=rng.choice(JUNK),
        )


def test_cli_random_argv_only_exits_via_system_exit(capsys):
    rng = random.Random(17)
    tokens = [
        "--seed", "42", "-1", "abc", "--daily", "--difficulty", "hard",
        "--class", "warden", "--palette", "colorblind", "--lang", "pt",
        "--no-lore", "--lore", "--muted", "--fullscreen", "--help",
        "--bogus", "positional", "--seed=7", "--", "",
        "--animation-speed", "50", "--brightness", "vivid",
    ]
    for _ in range(200):
        argv = [rng.choice(tokens) for _ in range(rng.randint(0, 6))]
        try:
            parse_cli_args(argv)
        except SystemExit:
            pass  # argparse's documented failure mode
    capsys.readouterr()


@pytest.mark.parametrize("seed", range(6))
def test_draw_and_text_builders_on_random_states(seed, tmp_path):
    rng = random.Random(30_000 + seed)
    screen = pygame.Surface((1056, 848))
    font = pygame.font.Font(None, 24)
    game = Game(
        seed=seed,
        choosing_difficulty=(seed % 2 == 0),
        log_export_path=tmp_path / "log.txt",
        show_intro=(seed % 4 == 0),
    )
    for step in range(120):
        game = handle_key(random_key(rng), game)
        if step % 12 == 11:
            for renderer in ("sprites", "shapes"):
                for palette in (None, "colorblind", "high_contrast"):
                    draw(
                        screen, game, font,
                        renderer=renderer, palette=palette,
                        now_ms=step * 137,
                    )
            game.hud_lines()
            game.overlay_lines()
            game.difficulty_menu_lines()
            game.death_banner_lines()
            game.inventory_lines()
            game.help_lines()
            game.records_lines()
            game.inspect_lines()
            game.lore_lines()
            game.minimap_markers()
            game.aiming_warning()
