"""Colorblind-friendly palette (#19): selection, persistence, rendering."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.items import item_from_template
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    fighter_color,
    item_color,
    load_palette_preference,
    next_palette,
    normalize_palette,
    palette_label,
    save_palette_preference,
    semantic_color,
    status_color,
    trap_color,
)
from aetherfall.core.status import apply_status
from aetherfall.core.traps import Trap
from aetherfall.keybindings import apply_keybinding_overrides
from aetherfall.main import (
    Game,
    draw,
    handle_key,
    load_enemy_templates,
    load_item_templates,
    load_trap_templates,
    parse_cli_args,
    status_template,
)

TILE = 24
BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((200, 200))
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def signature(surface, size=48):
    return tuple(
        tuple(surface.get_at((x, y))[:3]) for x in range(size) for y in range(size)
    )


# -- core palette tables ---------------------------------------------------


def test_normalize_next_and_label():
    assert normalize_palette("colorblind") == PALETTE_COLORBLIND
    assert normalize_palette("default") == PALETTE_DEFAULT
    assert normalize_palette("nonsense") == PALETTE_DEFAULT
    assert normalize_palette(None) == PALETTE_DEFAULT
    assert next_palette(PALETTE_DEFAULT) == PALETTE_COLORBLIND
    assert next_palette(PALETTE_COLORBLIND) == PALETTE_HIGH_CONTRAST
    assert next_palette(PALETTE_HIGH_CONTRAST) == PALETTE_DEFAULT
    assert next_palette("nonsense") == PALETTE_COLORBLIND
    assert palette_label(PALETTE_COLORBLIND) == "Colorblind-friendly"
    assert palette_label(PALETTE_DEFAULT) == "Default"


def test_default_palette_keeps_data_colors():
    assert fighter_color(
        PALETTE_DEFAULT, key="slime", default_color=(1, 2, 3)
    ) == (1, 2, 3)
    assert item_color(
        PALETTE_DEFAULT, key="blink_scroll", kind="scroll",
        default_color=(4, 5, 6),
    ) == (4, 5, 6)
    assert trap_color(
        PALETTE_DEFAULT, key="spike_trap", default_color=(7, 8, 9)
    ) == (7, 8, 9)
    assert status_color(PALETTE_DEFAULT, "poison", (9, 9, 9)) == (9, 9, 9)


def test_colorblind_hero_enemies_and_boss_all_distinct():
    hero = fighter_color(
        PALETTE_COLORBLIND, key="", default_color=(0, 0, 0), is_hero=True
    )
    enemy_colors = {
        key: fighter_color(
            PALETTE_COLORBLIND,
            key=key,
            default_color=tuple(template["color"]),
        )
        for key, template in load_enemy_templates().items()
    }
    # Every enemy type, and the hero, has its own colorblind color.
    assert len(set(enemy_colors.values())) == len(enemy_colors)
    assert hero not in enemy_colors.values()
    # Semantic boss/target/elite markers differ from each other too.
    markers = {
        semantic_color(PALETTE_COLORBLIND, name)
        for name in ("boss", "target", "elite", "hero")
    }
    assert len(markers) == 4


def test_colorblind_items_traps_and_statuses_distinct():
    item_colors = {
        key: item_color(
            PALETTE_COLORBLIND,
            key=key,
            kind=template["kind"],
            default_color=tuple(template["color"]),
        )
        for key, template in load_item_templates().items()
    }
    # Key consumables never share a color; kinds stay separable.
    for key in (
        "health_potion", "greater_health_potion", "elixir_of_vigor",
        "regeneration_potion", "blink_scroll",
    ):
        assert list(item_colors.values()).count(item_colors[key]) == 1, key
    trap_colors = {
        key: trap_color(
            PALETTE_COLORBLIND, key=key,
            default_color=tuple(template["color"]),
        )
        for key, template in load_trap_templates().items()
    }
    assert len(set(trap_colors.values())) == len(trap_colors)
    hero = semantic_color(PALETTE_COLORBLIND, "hero")
    assert hero not in trap_colors.values()
    status_colors = {
        status_color(PALETTE_COLORBLIND, key, (0, 0, 0))
        for key in ("poison", "regeneration", "stun")
    }
    assert len(status_colors) == 3


def test_colorblind_fallbacks_for_new_data_content():
    # A brand-new enemy/item/trap from a data file still gets a
    # deliberate colorblind color, never its (possibly confusing) one.
    assert fighter_color(
        PALETTE_COLORBLIND, key="new_enemy", default_color=(80, 200, 80)
    ) != (80, 200, 80)
    assert item_color(
        PALETTE_COLORBLIND, key="new_scroll", kind="scroll",
        default_color=(1, 1, 1),
    ) == item_color(
        PALETTE_COLORBLIND, key="blink_scroll", kind="scroll",
        default_color=(2, 2, 2),
    )
    assert trap_color(
        PALETTE_COLORBLIND, key="new_trap", default_color=(1, 1, 1)
    ) != (1, 1, 1)


# -- persistence -----------------------------------------------------------


def test_palette_preference_round_trip(tmp_path):
    path = tmp_path / "nested" / "settings.json"
    assert load_palette_preference(path) == PALETTE_DEFAULT  # missing
    assert save_palette_preference(PALETTE_COLORBLIND, path) is True
    assert load_palette_preference(path) == PALETTE_COLORBLIND
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["palette"] == "colorblind"
    assert not path.with_suffix(".json.tmp").exists()
    assert save_palette_preference(PALETTE_DEFAULT, path) is True
    assert load_palette_preference(path) == PALETTE_DEFAULT


def test_palette_preference_corrupt_and_bare_files(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    assert load_palette_preference(path) == PALETTE_DEFAULT
    path.write_text(json.dumps({"palette": "purple"}), encoding="utf-8")
    assert load_palette_preference(path) == PALETTE_DEFAULT
    path.write_text(json.dumps({"palette": "colorblind"}), encoding="utf-8")
    assert load_palette_preference(path) == PALETTE_COLORBLIND
    # Saving preserves unrelated settings already in the file.
    path.write_text(
        json.dumps({"palette": "default", "future": 1}), encoding="utf-8"
    )
    assert save_palette_preference(PALETTE_COLORBLIND, path) is True
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["future"] == 1 and data["palette"] == "colorblind"


def test_palette_preference_env_path_and_unwritable(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    save_palette_preference(PALETTE_COLORBLIND, path)
    monkeypatch.setenv("AETHERFALL_SETTINGS", str(path))
    assert load_palette_preference() == PALETTE_COLORBLIND
    blocker = tmp_path / "blocker"
    blocker.write_text("file, not a directory", encoding="utf-8")
    assert save_palette_preference(
        PALETTE_COLORBLIND, blocker / "settings.json"
    ) is False


# -- game integration ------------------------------------------------------


def test_toggle_palette_in_memory_and_persisted(tmp_path):
    game = Game(seed=42)
    assert game.palette == PALETTE_DEFAULT
    assert game.toggle_palette() == PALETTE_COLORBLIND
    assert "Colorblind-friendly" in game.log[-1]
    assert game.toggle_palette() == PALETTE_HIGH_CONTRAST
    assert game.toggle_palette() == PALETTE_DEFAULT

    path = tmp_path / "settings.json"
    game = Game(seed=42, palette_path=path)
    game.toggle_palette()
    assert load_palette_preference(path) == PALETTE_COLORBLIND
    # A fresh launch with the saved preference starts colorblind.
    assert Game(seed=1, palette=load_palette_preference(path)).palette == (
        PALETTE_COLORBLIND
    )


def test_palette_toggle_reachable_from_menu_and_in_game():
    game = Game(seed=42, choosing_difficulty=True)
    assert any("Palette: Default" in line for line in game.difficulty_menu_lines())
    assert any("C toggles" in line for line in game.difficulty_menu_lines())
    handle_key(pygame.K_c, game)
    assert game.palette == PALETTE_COLORBLIND
    assert game.choosing_difficulty  # toggling never starts the run
    assert any(
        "Colorblind-friendly" in line for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_2, game)  # start on Normal, palette kept
    assert not game.choosing_difficulty
    assert game.palette == PALETTE_COLORBLIND
    # In game C is a free action: no turn spent.
    turns = game.turn_count
    handle_key(pygame.K_c, game)
    assert game.palette == PALETTE_HIGH_CONTRAST
    handle_key(pygame.K_c, game)
    assert game.palette == PALETTE_DEFAULT
    assert game.turn_count == turns
    assert "Palette: Default (C toggles)" in "\n".join(
        game.difficulty_menu_lines()
    )
    assert "Palette:" not in "\n".join(game.hud_lines())

    assert "QUEST 1/5" in game.hud_lines()[2]  # main-quest tracker


def test_palette_action_is_remappable():
    bindings, errors = apply_keybinding_overrides({"palette": "n"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_c, game)  # old key no longer toggles in game
    assert game.palette == PALETTE_DEFAULT
    handle_key(pygame.K_n, game)
    assert game.palette == PALETTE_COLORBLIND
    # The menu names the state (its fixed C key toggles there).
    assert "Palette: Colorblind-friendly (C toggles)" in "\n".join(
        game.difficulty_menu_lines()
    )



def test_palette_survives_restart_and_load(tmp_path, monkeypatch):
    save_path = tmp_path / "savegame.json"
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(save_path))
    game = Game(seed=42, palette=PALETTE_COLORBLIND)
    game.save_to_file()
    # Palette is a preference, not run state: it is not in the save,
    # and loading keeps the current palette instead.
    assert "palette" not in game.to_save_data()
    loaded = handle_key(pygame.K_F9, game)
    assert loaded.palette == PALETTE_COLORBLIND
    fresh = handle_key(pygame.K_r, game)
    assert fresh.palette == PALETTE_COLORBLIND
    assert fresh.choosing_difficulty


def test_palette_cli_flag():
    assert parse_cli_args([]).palette is None
    assert parse_cli_args(["--palette", "colorblind"]).palette == "colorblind"
    assert parse_cli_args(["--palette", "default"]).palette == "default"
    with pytest.raises(SystemExit):
        parse_cli_args(["--palette", "purple"])


def test_opening_log_advertises_palette_and_blink():
    game = Game(seed=42, palette=PALETTE_COLORBLIND)
    assert any("Palette: Colorblind-friendly" in m for m in game.log)
    assert any("B reads a blink scroll" in m for m in game.log)
    assert any("Elite enemies" in m for m in game.log)


# -- rendering -------------------------------------------------------------


def _fighter(key="goblin_skirmisher", position=(1, 1)):
    template = load_enemy_templates()[key]
    return Fighter(
        name=template["name"], hp=template["hp"], max_hp=template["hp"],
        attack=template["attack"], defense=template["defense"],
        speed=template["speed"], position=position,
        color=tuple(template["color"]), key=key,
    )


def test_rendering_differs_by_palette_in_both_modes(screen, font):
    hero = Fighter(
        name="Hero", hp=40, max_hp=40, attack=8, defense=2, speed=10,
        position=(1, 1), color=(240, 220, 120),
    )
    scroll = item_from_template(
        "blink_scroll", load_item_templates()["blink_scroll"], (1, 1)
    )
    trap = Trap(
        key="snare_trap", name="Snare Trap", position=(1, 1),
        status_key="stun", color=(250, 230, 90), glyph="o", revealed=True,
    )
    for mode in ("sprites", "shapes"):
        signatures = {}
        for palette in (PALETTE_DEFAULT, PALETTE_COLORBLIND):
            screen.fill(BACKGROUND)
            sprites.draw_fighter(
                screen, hero, font, tile=TILE, mode=mode, is_hero=True,
                palette=palette,
            )
            sprites.draw_fighter(
                screen, _fighter(position=(1, 0)), font, tile=TILE,
                mode=mode, palette=palette,
            )
            signatures[palette] = signature(screen)
            assert any(px != BACKGROUND for px in signatures[palette])
        assert signatures[PALETTE_DEFAULT] != signatures[PALETTE_COLORBLIND], mode

        item_signatures = {}
        trap_signatures = {}
        for palette in (PALETTE_DEFAULT, PALETTE_COLORBLIND):
            screen.fill(BACKGROUND)
            sprites.draw_item(
                screen, scroll, font, tile=TILE, mode=mode, palette=palette
            )
            item_signatures[palette] = signature(screen)
            screen.fill(BACKGROUND)
            sprites.draw_trap(
                screen, trap, font, tile=TILE, mode=mode, palette=palette
            )
            trap_signatures[palette] = signature(screen)
        assert item_signatures[PALETTE_DEFAULT] != item_signatures[PALETTE_COLORBLIND]
        assert trap_signatures[PALETTE_DEFAULT] != trap_signatures[PALETTE_COLORBLIND]


def test_status_markers_use_palette_colors(screen, font):
    for status_key in ("poison", "regeneration", "stun"):
        goblin = _fighter()
        apply_status(goblin, status_template(status_key))
        screen.fill(BACKGROUND)
        sprites.draw_fighter(
            screen, goblin, font, tile=TILE, mode="shapes",
            palette=PALETTE_COLORBLIND,
        )
        expected = status_color(PALETTE_COLORBLIND, status_key, (0, 0, 0))
        assert expected in signature(screen), status_key


def test_full_frame_draws_colorblind_in_both_modes(screen, font):
    game = Game(seed=42, palette=PALETTE_COLORBLIND)
    game.level = 3
    game._generate_level()
    big = pygame.display.set_mode((44 * TILE, 28 * TILE + 176))
    for mode in ("sprites", "shapes"):
        draw(big, game, font, renderer=mode)  # game's palette
        draw(big, game, font, renderer=mode, palette=PALETTE_DEFAULT)
    menu_game = Game(seed=42, choosing_difficulty=True,
                     palette=PALETTE_COLORBLIND)
    draw(big, menu_game, font)
