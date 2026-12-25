"""Dev tools: opt-in debug overlay, seed inspector, spawn tester.

The contract under test is "off by default, never saved, rules
never read it": a normal run cannot open the debug overlay, F8
does nothing, and saves/generation are identical with the tools
on or off. The CLI halves print-and-exit through the real
generation path.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.dev_tools import (
    RNG_STREAMS,
    count_by_key,
    format_counts,
    format_seed_report,
    level_seed_for,
    parse_depths,
    seed_report,
    spawn_summary,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    check_floor_spawns,
    dev_cli_report,
    draw,
    handle_key,
    main,
    overlay_panel_rect,
    parse_cli_args,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


# -- opt-in gating -------------------------------------------------------


def test_dev_tools_off_by_default_and_f8_does_nothing():
    game = Game(seed=42)
    assert game.dev_tools is False
    assert game.toggle_overlay("debug") is None
    assert game.overlay is None
    turn = game.turn_count
    handle_key(pygame.K_F8, game)
    assert game.overlay is None and game.turn_count == turn
    # Even a hand-set overlay name renders nothing while off.
    game.overlay = "debug"
    assert game.overlay_lines() == []
    assert not any("Dev tools" in line for line in game.log)


def test_debug_overlay_opens_free_and_switches():
    game = Game(seed=42, dev_tools=True)
    assert any("Dev tools on" in line for line in game.log)
    turn = game.turn_count
    handle_key(pygame.K_F8, game)
    assert game.overlay == "debug"
    lines = game.overlay_lines()
    assert lines[0].startswith("Debug")
    assert any("seed 42 depth 1 level seed 42" in line for line in lines)
    # Free: no turn spent; stray keys wait; overlay keys switch.
    handle_key(pygame.K_w, game)
    assert game.overlay == "debug" and game.turn_count == turn
    handle_key(pygame.K_i, game)
    assert game.overlay == "inventory"
    handle_key(pygame.K_F8, game)
    assert game.overlay == "debug"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None and game.turn_count == turn


def test_debug_overlay_on_menu_and_seed_entry():
    game = Game(seed=42, dev_tools=True, choosing_difficulty=True)
    handle_key(pygame.K_F8, game)
    assert game.overlay == "debug" and game.choosing_difficulty
    handle_key(pygame.K_F8, game)
    assert game.overlay is None
    handle_key(pygame.K_s, game)
    assert game.entering_seed
    handle_key(pygame.K_F8, game)
    assert game.overlay == "debug"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None and game.entering_seed


def test_dev_tools_never_saved_and_generation_identical():
    plain = Game(seed=1234)
    dev = Game(seed=1234, dev_tools=True)
    assert plain.grid == dev.grid
    assert [e.position for e in plain.enemies] == [
        e.position for e in dev.enemies
    ]
    data = dev.to_save_data()
    assert "dev_tools" not in data
    loaded = Game.from_save_data(data)
    assert loaded.dev_tools is False
    # The flag is reattached by handle_key on load/restart only.
    dev.log = []
    loaded_via_key = None
    import aetherfall.main as main_module

    original = main_module.Game.load_from_file
    main_module.Game.load_from_file = classmethod(
        lambda cls, path=None: Game.from_save_data(data)
    )
    try:
        loaded_via_key = handle_key(pygame.K_F9, dev)
    finally:
        main_module.Game.load_from_file = original
    assert loaded_via_key.dev_tools is True
    fresh = handle_key(pygame.K_r, dev)
    assert fresh.dev_tools is True and fresh.choosing_difficulty


@pytest.mark.parametrize("large_text", [False, True])
def test_debug_lines_fit_panel_and_draw(large_text):
    game = Game(seed=1234, dev_tools=True, large_text=large_text)
    game.level = 10
    game._generate_level()
    lines = game.debug_lines()
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    (left, top, width, height), _spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
    for line in lines:
        assert font.size(line)[0] <= width - 48, line
    screen = pygame.display.get_surface()
    game.overlay = "debug"
    for renderer in ("sprites", "shapes"):
        draw(screen, game, pygame.font.SysFont(None, 20), renderer=renderer)


# -- seed inspector -------------------------------------------------------


def test_level_seed_matches_game_derivation():
    game = Game(seed=99)
    for depth in (1, 2, 5, 10):
        game.level = depth
        assert level_seed_for(99, depth) == game._level_seed()


def test_seed_report_biome_event_and_streams():
    report = seed_report(1234, [1, 5, 10])
    floors = report["floors"]
    assert [f["depth"] for f in floors] == [1, 5, 10]
    assert floors[0]["biome"] == "stone_crypt"
    assert floors[1]["boss_floor"] and floors[1]["floor_event"] is None
    assert floors[2]["biome"] == "aether_deep"
    for floor in floors:
        assert floor["streams"]["layout"] == floor["level_seed"]
        assert floor["streams"]["enemies"] == floor["level_seed"] + 1
    # The inspector's event is the event generation actually rolls.
    game = Game(seed=1234)
    for depth in range(1, 16):
        game.level = depth
        game._generate_level()
        expected = game.floor_event.key if game.floor_event else None
        assert seed_report(1234, [depth])["floors"][0][
            "floor_event"
        ] == expected
    text = "\n".join(format_seed_report(report))
    assert "Seed 1234" in text and "RNG streams" in text
    assert len(RNG_STREAMS) == len({offset for offset, _ in RNG_STREAMS})


def test_parse_depths_specs_and_errors():
    assert parse_depths("5") == [5]
    assert parse_depths("1,5,10") == [1, 5, 10]
    assert parse_depths("1-4") == [1, 2, 3, 4]
    assert parse_depths("1-3,5,3") == [1, 2, 3, 5]
    for bad in ("", "0", "201", "a", "3-1", "1,,2", "-5", "1.5"):
        with pytest.raises(ValueError):
            parse_depths(bad)
    with pytest.raises(ValueError):
        seed_report(1, [])
    with pytest.raises(ValueError):
        level_seed_for(1, 0)


# -- spawn tester ---------------------------------------------------------


def test_spawn_summary_counts():
    game = Game(seed=1234)
    summary = spawn_summary(
        enemies=game.enemies,
        items=game.items,
        traps=game.traps,
        shrines=game.shrines,
        doors=game.doors,
    )
    assert summary["enemies"] == len(game.enemies) > 0
    assert sum(summary["enemies_by_key"].values()) == summary["enemies"]
    assert summary["bosses"] == 0
    assert count_by_key([]) == {}
    assert format_counts({}) == "none"
    assert format_counts({"slime": 2}) == "slime x2"
    # Generators are consumed once, not twice.
    summary = spawn_summary(
        enemies=iter(game.enemies),
        items=iter(game.items),
        traps=iter(game.traps),
        shrines=iter(game.shrines),
        doors=iter(game.doors),
    )
    assert summary["items"] == len(game.items)


def test_check_floor_spawns_clean_and_catches_corruption():
    for seed in (1, 42, 1234):
        game = Game(seed=seed)
        for depth in (1, 2, 5, 10, 15):
            game.level = depth
            game._generate_level()
            assert check_floor_spawns(game) == [], (seed, depth)
    game = Game(seed=42)
    game.enemies[0].position = game.player.position
    assert any("shares tile" in p for p in check_floor_spawns(game))
    game = Game(seed=42)
    game.enemies[0].is_boss = True
    assert any("bosses" in p for p in check_floor_spawns(game))
    game = Game(seed=42)
    game.items[0].position = (0, 0)  # border wall
    assert any("not on floor" in p for p in check_floor_spawns(game))


def test_dev_cli_report_inspect_and_spawns():
    args = parse_cli_args(
        ["--seed", "1234", "--inspect-seed", "1,5",
         "--test-spawns", "1-5"]
    )
    assert args.dev_tools is False
    lines, ok = dev_cli_report(args, 1234)
    assert ok
    text = "\n".join(lines)
    assert "Seed 1234" in text and "Spawn test" in text
    assert "depth 5" in text and "1 boss" in text
    # Bare flags default to depths 1-10; no flags means no report.
    args = parse_cli_args(["--inspect-seed"])
    assert args.inspect_seed == "1-10"
    assert dev_cli_report(parse_cli_args([]), 1) is None
    with pytest.raises(ValueError):
        dev_cli_report(parse_cli_args(["--test-spawns", "9-2"]), 1)


def test_main_dev_flags_print_and_exit(capsys):
    assert main(["--seed", "42", "--inspect-seed", "1-3"]) == 0
    out = capsys.readouterr().out
    assert "Seed 42" in out and "depth 3" in out
    assert main(["--seed", "42", "--test-spawns", "1-5"]) == 0
    assert "Spawn test" in capsys.readouterr().out
    assert main(["--seed", "42", "--test-spawns", "bogus"]) == 2
    assert "aetherfall:" in capsys.readouterr().out
    args = parse_cli_args(["--dev-tools"])
    assert args.dev_tools is True
    assert parse_cli_args([]).dev_tools is False
