"""Seasonal/holiday dressing: date windows, offering, toggle, save."""

import copy
import json
import os
import random
from datetime import date

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.palette import (
    PALETTES,
    load_seasonal_events_preference,
    save_seasonal_events_preference,
    semantic_color,
)
from aetherfall.core.savegame import SaveError
from aetherfall.core.seasonal import (
    OFFERING_HEAL,
    SEASONAL_EVENTS,
    event_for_date,
    event_for_key,
    is_seasonal_decor_tile,
    normalize_seasonal_choice,
    resolve_seasonal_event,
    seasonal_decor_tiles,
    seasonal_particles,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, action_for_key
from aetherfall.main import Game, draw, handle_key, parse_cli_args
from aetherfall.seasonal_render import seasonal_colors

FROST = date(2026, 12, 19)


def frost_game(**kwargs):
    kwargs.setdefault("seed", 1234)
    kwargs.setdefault("seasonal_event", "frostfall")
    return Game(**kwargs)


def snapshot(game):
    return (
        [row[:] for row in game.grid],
        game.stairs,
        [(e.key, e.position, e.hp) for e in game.enemies],
        [(i.key, i.position) for i in game.items],
        [(t.key, t.position) for t in game.traps],
        [(s.key, s.position) for s in game.shrines],
        dict(game.decor),
        set(game.pillars),
        set(game.vault_tiles),
        game.player.position,
    )


# -- core: windows / resolution ------------------------------------


@pytest.mark.parametrize(
    "day,key",
    [
        (date(2026, 12, 14), None),
        (date(2026, 12, 15), "frostfall"),
        (date(2026, 12, 31), "frostfall"),
        (date(2027, 1, 1), "frostfall"),
        (date(2027, 1, 5), "frostfall"),
        (date(2027, 1, 6), None),
        (date(2026, 3, 31), None),
        (date(2026, 4, 1), "bloomtide"),
        (date(2026, 4, 14), "bloomtide"),
        (date(2026, 4, 15), None),
        (date(2026, 6, 17), None),
        (date(2026, 6, 18), "ember_solstice"),
        (date(2026, 7, 2), "ember_solstice"),
        (date(2026, 7, 3), None),
        (date(2026, 10, 23), None),
        (date(2026, 10, 24), "hollow_moon"),
        (date(2026, 11, 2), "hollow_moon"),
        (date(2026, 11, 3), None),
        (date(2026, 2, 29) if False else date(2028, 2, 29), None),
    ],
)
def test_date_windows_inclusive_and_wrap(day, key):
    event = event_for_date(day)
    assert (event.key if event else None) == key


def test_choice_normalization_and_resolution():
    assert normalize_seasonal_choice(None) == "auto"
    assert normalize_seasonal_choice("FrostFall") == "frostfall"
    assert normalize_seasonal_choice("ember-solstice") == "ember_solstice"
    assert normalize_seasonal_choice("none") == "off"
    assert normalize_seasonal_choice("bogus") == "auto"
    assert resolve_seasonal_event("off", FROST) is None
    assert resolve_seasonal_event("hollow_moon", FROST).key == "hollow_moon"
    assert resolve_seasonal_event("auto", FROST).key == "frostfall"
    assert event_for_key("bogus") is None
    assert event_for_key(None) is None
    assert len({e.glyph for e in SEASONAL_EVENTS}) == 4


def test_decor_hash_density_and_particles():
    game = frost_game()
    event = game.active_seasonal_event
    tiles = seasonal_decor_tiles(
        event, seed=game.seed, level=1, grid=game.grid, excluded=set()
    )
    floors = sum(row.count(0) for row in game.grid) or 1
    assert 0 < len(tiles) < floors // 4
    assert tiles == seasonal_decor_tiles(
        event, seed=game.seed, level=1, grid=game.grid, excluded=set()
    )
    assert all(
        is_seasonal_decor_tile(event.key, game.seed, 1, (x, y)) for x, y in tiles
    )
    for ev in SEASONAL_EVENTS:
        moving = seasonal_particles(ev, 1000, (10, 10))
        still = seasonal_particles(ev, 1000, (10, 10), reduced_motion=True)
        assert 0 < len(moving) <= 22 and 0 < len(still) <= 22
        assert still == seasonal_particles(
            ev, 9999, (10, 10), reduced_motion=True
        )
        assert all(0 < p[2] <= 80 for p in moving)


# -- construction / generation invariance ---------------------------


def test_default_construction_is_date_independent():
    game = Game(seed=1234)
    assert game.seasonal_events is False
    assert game.active_seasonal_event is None
    assert game._seasonal_event is None
    assert game.seasonal_offering is None
    assert not any("Frostfall" in line for line in game.log)


def test_forced_event_enables_and_disabled_resolves():
    game = frost_game()
    assert game.seasonal_events and game.active_seasonal_event.key == "frostfall"
    assert game.seasonal_offering is not None
    assert any("Frostfall Festival" in line for line in game.log)
    off = frost_game(seasonal_events=False)
    assert off.active_seasonal_event is None
    assert off._seasonal_event.key == "frostfall"
    assert off.seasonal_offering == game.seasonal_offering
    assert any("seasonal events are off" in line for line in off.log)
    none = Game(seed=1, seasonal_events=True, seasonal_event="off")
    assert none._seasonal_event is None and none.seasonal_offering is None


def test_auto_uses_injected_date():
    game = Game(seed=1, seasonal_events=True, seasonal_date=date(2026, 4, 5))
    assert game.active_seasonal_event.key == "bloomtide"
    quiet = Game(seed=1, seasonal_events=True, seasonal_date=date(2026, 5, 5))
    assert quiet.active_seasonal_event is None
    assert quiet.seasonal_offering is None


@pytest.mark.parametrize("seed", [1, 42, 1234, 777])
@pytest.mark.parametrize("level", [1, 2, 5])
def test_generation_invariant(seed, level):
    plain = Game(seed=seed)
    plain.level = level
    plain._generate_level()
    dressed = Game(seed=seed, seasonal_event="hollow_moon")
    dressed.level = level
    dressed._generate_level()
    assert snapshot(plain) == snapshot(dressed)
    offering = dressed.seasonal_offering
    assert offering is not None
    spawn = dressed.rooms[0]
    assert not (
        spawn.x <= offering[0] < spawn.x + spawn.width
        and spawn.y <= offering[1] < spawn.y + spawn.height
    )
    claimed = dressed._seasonal_claimed_tiles()
    assert offering not in claimed
    assert dressed.grid[offering[1]][offering[0]] == 0


def test_tutorial_has_no_offering_then_real_floor_does():
    game = Game(seed=1234, tutorial=True, seasonal_event="frostfall")
    assert game.tutorial_active
    assert game.seasonal_offering is None
    game.skip_tutorial()
    assert not game.tutorial_active
    assert game.seasonal_offering is not None


# -- mechanic --------------------------------------------------------


def place_hero_beside_offering(game):
    ox, oy = game.seasonal_offering
    for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
        x, y = ox - dx, oy - dy
        if game.grid[y][x] == 0 and (x, y) != game.stairs:
            game.player.position = (x, y)
            game.enemies = [
                e for e in game.enemies if e.position != (x, y)
            ]
            return dx, dy
    raise AssertionError("no approach tile")


def test_offering_heals_once_and_full_hp_stays_ready():
    game = frost_game()
    dx, dy = place_hero_beside_offering(game)
    game.player_move(dx, dy)  # full HP: stays ready
    assert not game.seasonal_offering_claimed
    assert any("stays ready" in line for line in game.log)
    game.player.hp = game.player.max_hp - 10
    game.player_move(-dx, -dy)
    game.player_move(dx, dy)
    assert game.seasonal_offering_claimed
    assert game.player.hp == game.player.max_hp - 10 + OFFERING_HEAL
    assert any("restores 3 HP" in line for line in game.log)
    hp = game.player.hp
    game.player_move(-dx, -dy)
    game.player_move(dx, dy)
    assert game.player.hp == hp  # spent
    assert any("spent and quiet" in line for line in game.log)


def test_offering_heal_caps_at_max():
    game = frost_game()
    game.player.hp = game.player.max_hp - 1
    game.player.position = game.seasonal_offering
    assert game._step_on_seasonal_offering()
    assert game.player.hp == game.player.max_hp


def test_dash_landing_triggers_offering():
    game = frost_game()
    ox, oy = game.seasonal_offering
    # Find a straight two-tile approach on floor.
    for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
        start = (ox - 2 * dx, oy - 2 * dy)
        mid = (ox - dx, oy - dy)
        if game.grid[start[1]][start[0]] == 0 and game.grid[mid[1]][mid[0]] == 0:
            game.player.position = start
            game.enemies = []
            game.player.hp -= 5
            assert game.begin_dash()
            assert game.dash(dx, dy)
            assert game.player.position == (ox, oy)
            assert game.seasonal_offering_claimed
            return
    pytest.skip("no dash approach on this seed")


def test_blink_never_lands_on_ready_offering():
    game = frost_game()
    game.inventory["blink_scroll"] = 5
    game.explored = {
        (x, y)
        for y, row in enumerate(game.grid)
        for x, cell in enumerate(row)
        if cell == 0
    }
    game._update_fov()
    for seed in range(30):
        game.player.position = game.rooms[0].center
        game.inventory["blink_scroll"] = 5
        game.use_blink_scroll(rng=random.Random(seed))
        assert game.player.position != game.seasonal_offering
        assert not game.seasonal_offering_claimed


def test_toggle_free_persists_and_preserves_claimed(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"palette": "colorblind"}))
    game = frost_game(palette_path=settings)
    game.player.hp -= 5
    game.player.position = game.seasonal_offering
    game._step_on_seasonal_offering()
    assert game.seasonal_offering_claimed
    turns = game.turn_count
    assert game.toggle_seasonal_events() is False
    assert game.turn_count == turns
    assert game.active_seasonal_event is None
    assert game.seasonal_offering_claimed  # not forgotten
    data = json.loads(settings.read_text())
    assert data["palette"] == "colorblind"
    assert data["seasonal_events"] is False
    assert game.toggle_seasonal_events() is True
    assert game.seasonal_offering_claimed
    assert load_seasonal_events_preference(settings) is True


def test_preference_defaults_on(tmp_path):
    missing = tmp_path / "nope.json"
    assert load_seasonal_events_preference(missing) is True
    corrupt = tmp_path / "bad.json"
    corrupt.write_text("{nope")
    assert load_seasonal_events_preference(corrupt) is True
    save_seasonal_events_preference(False, corrupt)
    assert load_seasonal_events_preference(corrupt) is False


def test_descend_places_fresh_offering():
    game = frost_game()
    game.seasonal_offering_claimed = True
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.seasonal_offering is not None
    assert not game.seasonal_offering_claimed
    assert any("Frostfall Festival" in line for line in game.log)


# -- input / CLI ------------------------------------------------------


def test_home_default_binding_and_dispatch():
    assert action_for_key(DEFAULT_KEYBINDINGS, pygame.K_HOME) == "seasonal"
    game = frost_game(choosing_difficulty=True)
    game = handle_key(pygame.K_HOME, game, None)
    assert game.seasonal_events is False and game.choosing_difficulty
    game.entering_seed = True
    game = handle_key(pygame.K_HOME, game, None)
    assert game.seasonal_events is True and game.entering_seed
    game.entering_seed = False
    game.choose_difficulty("normal")
    turns = game.turn_count
    game = handle_key(pygame.K_HOME, game, None)
    assert game.seasonal_events is False and game.turn_count == turns


def test_seasonal_key_waits_under_overlay_and_remap():
    game = frost_game()
    game.toggle_overlay("help")
    game = handle_key(pygame.K_HOME, game, None)
    assert game.seasonal_events is True  # unchanged under overlay
    game.toggle_overlay("help")
    bindings = dict(DEFAULT_KEYBINDINGS)
    bindings["seasonal"] = (pygame.K_F9,)
    bindings["load"] = (pygame.K_HOME,)
    remapped = frost_game(keybindings=bindings)
    remapped = handle_key(pygame.K_F9, remapped, None)
    assert remapped.seasonal_events is False


def test_cli_flags():
    args = parse_cli_args([])
    assert args.seasonal_events is None and args.seasonal_event is None
    assert parse_cli_args(["--seasonal-events"]).seasonal_events is True
    assert parse_cli_args(["--no-seasonal-events"]).seasonal_events is False
    assert (
        parse_cli_args(["--seasonal-event", "hollow_moon"]).seasonal_event
        == "hollow_moon"
    )
    with pytest.raises(SystemExit):
        parse_cli_args(["--seasonal-event", "christmas"])


# -- save / load ------------------------------------------------------


def test_save_round_trip_and_old_save():
    game = frost_game()
    game.seasonal_offering_claimed = True
    data = game.to_save_data()
    assert data["seasonal_event"] == "frostfall"
    assert data["seasonal_offering"] == list(game.seasonal_offering)
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded._seasonal_event.key == "frostfall"
    assert loaded.seasonal_offering == game.seasonal_offering
    assert loaded.seasonal_offering_claimed is True
    assert loaded.seasonal_events is False  # front-end reattaches
    old = copy.deepcopy(data)
    for key in list(old):
        if key.startswith("seasonal"):
            del old[key]
    legacy = Game.from_save_data(old)
    assert legacy._seasonal_event is None
    assert legacy.seasonal_offering is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(seasonal_event="christmas"),
        lambda d: d.update(seasonal_event=None),
        lambda d: d.update(seasonal_offering=None, seasonal_offering_claimed=True),
        lambda d: d.update(seasonal_offering="here"),
        lambda d: d.update(seasonal_offering=[True, 2]),
        lambda d: d.update(seasonal_offering_claimed="yes"),
    ],
)
def test_corrupt_seasonal_saves(mutate):
    data = frost_game().to_save_data()
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_offering_on_stairs_is_corrupt():
    game = frost_game()
    data = game.to_save_data()
    data["seasonal_offering"] = list(game.stairs)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_load_reattachment_and_restart_carry(tmp_path, monkeypatch):
    from aetherfall import main as main_module

    save_path = tmp_path / "save.json"
    monkeypatch.setattr(
        main_module, "default_save_path", lambda: save_path
    )
    # Old save (no festival) loaded into a frostfall game adopts it.
    plain = Game(seed=1234)
    data = plain.to_save_data()
    for key in list(data):
        if key.startswith("seasonal"):
            del data[key]
    save_path.write_text(json.dumps(data))
    current = frost_game()
    loaded = handle_key(pygame.K_F9, current, None)
    assert loaded._seasonal_event.key == "frostfall"
    assert loaded.seasonal_offering is not None
    assert loaded.seasonal_events is True
    # Saved festival wins over current choice.
    hollow = Game(seed=1234, seasonal_event="hollow_moon")
    save_path.write_text(json.dumps(hollow.to_save_data()))
    loaded = handle_key(pygame.K_F9, frost_game(), None)
    assert loaded._seasonal_event.key == "hollow_moon"
    # Restart carries choice/enabled/date.
    fresh = handle_key(
        pygame.K_r,
        Game(seed=1, seasonal_events=False, seasonal_event="bloomtide"),
        None,
    )
    assert fresh.seasonal_event_choice == "bloomtide"
    assert fresh.seasonal_events is False
    assert fresh._seasonal_event.key == "bloomtide"


# -- presentation -----------------------------------------------------


def test_hud_menu_help_minimap():
    game = frost_game()
    hud = " ".join(game.hud_lines())
    assert "FROSTFALL *" in hud and "READY" not in hud  # unexplored
    assert game.minimap_markers()["seasonal"] == []
    game.explored.add(game.seasonal_offering)
    assert "FROSTFALL * READY" in " ".join(game.hud_lines())
    assert game.minimap_markers()["seasonal"] == [
        (game.seasonal_offering, False)
    ]
    game.seasonal_offering_claimed = True
    assert "FROSTFALL * SPENT" in " ".join(game.hud_lines())
    menu = "\n".join(game.difficulty_menu_lines())
    assert "Seasonal: FROSTFALL on (Home)" in menu
    help_text = "\n".join(game.help_lines())
    assert "Home seasonal" in help_text
    assert "offering [*]" in help_text
    assert "restore 3 HP once per floor" in help_text
    game.toggle_seasonal_events()
    assert game.minimap_markers()["seasonal"] == []
    assert "FROSTFALL" not in " ".join(game.hud_lines())


@pytest.mark.parametrize("palette", PALETTES)
@pytest.mark.parametrize("key", [e.key for e in SEASONAL_EVENTS])
def test_draw_all_festivals_palettes_renderers(palette, key):
    pygame.init()
    pygame.display.set_mode((1056, 848))
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        game = Game(seed=1234, seasonal_event=key, palette=palette)
        game.explored = {
            (x, y)
            for y, row in enumerate(game.grid)
            for x, cell in enumerate(row)
            if cell == 0
        }
        before = snapshot(game)
        surface = pygame.Surface((1056, 848))
        draw(surface, game, font, renderer=renderer, now_ms=1234)
        assert snapshot(game) == before  # draw never mutates rules


def test_seasonal_colors_semantic_palettes():
    event = event_for_key("frostfall")
    assert seasonal_colors(event, "default")[0] == event.color
    for palette in PALETTES[1:]:
        assert seasonal_colors(event, palette)[0] == semantic_color(
            palette, "seasonal"
        )
    for palette in PALETTES:
        for name in (
            "seasonal", "seasonal_secondary",
            "minimap_seasonal", "minimap_seasonal_spent",
        ):
            assert len(semantic_color(palette, name)) == 3


@pytest.mark.parametrize("large", [False, True])
def test_seasonal_text_fits(large):
    from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, TILE_SIZE
    from aetherfall.sprites import minimap_rect

    pygame.init()
    pygame.display.set_mode((64, 64))
    game = Game(
        seed=1234, seasonal_event="hollow_moon", large_text=large
    )
    game.explored.add(game.seasonal_offering)
    font = pygame.font.SysFont(None, 24 if large else 20, bold=large)
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE,
        GRID_HEIGHT * TILE_SIZE,
    )[0]
    seasonal_hud = [l for l in game.hud_lines() if "HOLLOW MOON" in l]
    assert seasonal_hud
    for line in seasonal_hud:
        assert font.size(line)[0] < minimap_left - 16, line
    if not large:
        for line in game.difficulty_menu_lines():
            assert font.size(line)[0] <= 804, line
    from aetherfall.main import overlay_panel_rect

    lines = game.help_lines()
    (left, top, width, height), _spacing = overlay_panel_rect(
        lines, large_text=large
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert top + height <= GRID_HEIGHT * TILE_SIZE
    for line in lines:
        assert font.size(line)[0] <= width - 48, line
