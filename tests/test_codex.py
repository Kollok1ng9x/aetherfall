"""Codex overlay + player guide: discovery, persistence, paging, fit.

The branch put the codex on F8; in merged main F8 is the music
toggle, so the remappable ``codex`` action defaults to
PrintScreen instead.
"""

import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.codex import Codex, load_codex, save_codex
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    apply_keybinding_overrides,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    load_enemy_templates,
    load_item_templates,
    overlay_panel_rect,
)

GUIDE = Path(__file__).resolve().parent.parent / "docs" / "PLAYER_GUIDE.md"


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield
    # No pygame.quit(): later modules rely on the display mode.


# -- pure codex record ---------------------------------------------------


def test_codex_discovery_and_kills():
    codex = Codex()
    assert codex.discover_enemy("cave_bat")
    assert not codex.discover_enemy("cave_bat")
    assert codex.record_kill("cave_bat")
    assert codex.record_kill("slime")  # a kill also discovers
    assert codex.enemies == {"cave_bat": 1, "slime": 1}
    assert codex.discover_item("health_potion")
    assert not codex.discover_item("health_potion")
    # Junk keys never enter the record.
    for junk in ("", None, 3, "has space", "x" * 65):
        assert not codex.discover_enemy(junk)
        assert not codex.record_kill(junk)
        assert not codex.discover_item(junk)


def test_codex_merge_unions_without_double_counting():
    left = Codex(enemies={"cave_bat": 2}, items={"arrows"})
    right = Codex(enemies={"cave_bat": 5, "slime": 1}, items={"smoke_bomb"})
    assert left.merge(right)
    assert left.enemies == {"cave_bat": 5, "slime": 1}
    assert left.items == {"arrows", "smoke_bomb"}
    assert not left.merge(right)


def test_codex_file_roundtrip_and_corrupt_degrades(tmp_path):
    path = tmp_path / "codex.json"
    codex = Codex(enemies={"cave_bat": 3}, items={"health_potion"})
    assert save_codex(codex, path)
    assert load_codex(path) == codex
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["format"] == "aetherfall-codex"
    # Missing / corrupt / wrong-format files load empty, never raise.
    assert load_codex(tmp_path / "missing.json") == Codex()
    path.write_text("{not json", encoding="utf-8")
    assert load_codex(path) == Codex()
    path.write_text('{"format": "other", "enemies": {"slime": 1}}')
    assert load_codex(path) == Codex()
    # Valid entries survive beside invalid ones.
    path.write_text(json.dumps({
        "format": "aetherfall-codex",
        "enemies": {"slime": {"kills": 2}, "bad key": {"kills": 1},
                    "cultist": {"kills": -4}, "ember_imp": "junk"},
        "items": ["arrows", 7, "has space"],
    }), encoding="utf-8")
    loaded = load_codex(path)
    assert loaded.enemies == {"slime": 2, "cultist": 0, "ember_imp": 0}
    assert loaded.items == {"arrows"}


# -- in-game discovery ----------------------------------------------------


def test_starting_pack_is_discovered_enemies_are_not():
    game = Game(seed=42)
    assert game.codex.items >= {"health_potion", "short_bow", "arrows"}
    text = "\n".join(game.codex_lines())
    assert "Discovered:" in text and "/17 enemies" in text
    assert "/28 items" in text
    # Nothing unseen is named: undiscovered rows stay ???.
    for template in load_enemy_templates().values():
        if template["name"] not in text:
            continue
        key = next(
            k for k, v in load_enemy_templates().items()
            if v["name"] == template["name"]
        )
        assert key in game.codex.enemies


def test_visible_enemy_and_item_are_discovered_and_persist(tmp_path):
    records = tmp_path / "records.json"
    game = Game(seed=42, records_path=records)
    assert game.codex_path == tmp_path / "codex.json"
    enemy = game.enemies[0]
    enemy.position = (
        game.player.position[0] + 1, game.player.position[1]
    )
    game._update_fov()
    assert enemy.key in game.codex.enemies
    # Persisted beside the records file, and a fresh game loads it.
    assert enemy.key in load_codex(tmp_path / "codex.json").enemies
    fresh = Game(seed=7, records_path=records)
    assert enemy.key in fresh.codex.enemies
    line = next(
        line for line in fresh.codex_lines() if enemy.name in line
    )
    assert "0 kills" in line


def test_kill_counts_in_codex_exactly_once(tmp_path):
    game = Game(seed=42, records_path=tmp_path / "records.json")
    enemy = game.enemies[0]
    enemy.hp = 0
    game._record_kills()
    game._record_kills()  # exactly-once funnel
    assert game.codex.enemies[enemy.key] == 1
    assert load_codex(tmp_path / "codex.json").enemies[enemy.key] == 1


def test_tutorial_discovers_nothing():
    game = Game(seed=42, tutorial=True)
    assert game.codex.enemies == {}
    assert game.codex.items == set()
    dummy = game.enemies[0]
    dummy.hp = 0
    game._record_kills()
    assert game.codex.enemies == {}


def test_codex_is_not_in_the_run_save():
    game = Game(seed=42)
    assert "codex" not in game.to_save_data()
    loaded = Game.from_save_data(game.to_save_data())
    assert loaded.codex_path is None
    # The loaded hero's pack is discovered on the FOV refresh.
    assert "health_potion" in loaded.codex.items


# -- overlay behavior -----------------------------------------------------


def test_codex_overlay_pages_and_free_action():
    game = Game(seed=42)
    turn = game.turn_count
    handle_key(pygame.K_PRINTSCREEN, game)
    assert game.overlay == "codex" and game.codex_page == "enemies"
    handle_key(pygame.K_TAB, game)  # flips, does not target/close
    assert game.overlay == "codex" and game.codex_page == "items"
    assert "Health Potion" in "\n".join(game.codex_lines())
    handle_key(pygame.K_PRINTSCREEN, game)  # codex key flips back
    assert game.overlay == "codex" and game.codex_page == "enemies"
    handle_key(pygame.K_w, game)  # other keys wait
    assert game.overlay == "codex"
    handle_key(pygame.K_i, game)  # switch to another overlay
    assert game.overlay == "inventory"
    handle_key(pygame.K_PRINTSCREEN, game)
    assert game.overlay == "codex"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.turn_count == turn  # reading never spends a turn


def test_codex_on_menu_and_seed_entry_and_remap():
    menu = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_PRINTSCREEN, menu)
    assert menu.overlay == "codex"
    handle_key(pygame.K_ESCAPE, menu)
    handle_key(pygame.K_s, menu)
    assert menu.entering_seed
    handle_key(pygame.K_PRINTSCREEN, menu)
    assert menu.overlay == "codex"
    # Remappable like every other action.
    assert DEFAULT_KEYBINDINGS["codex"] == (pygame.K_PRINTSCREEN,)
    bindings, errors = apply_keybinding_overrides({"codex": "z"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_PRINTSCREEN, game)  # old key no longer opens it
    assert game.overlay is None
    handle_key(pygame.K_z, game)
    assert game.overlay == "codex"
    assert "codex Z" in "\n".join(game.help_lines())


def test_codex_advertised_in_help_and_menu():
    game = Game(seed=42)
    assert "codex PrintScreen" in "\n".join(game.help_lines())
    assert "PrintScreen codex" in "\n".join(game.help_lines())
    menu = Game(seed=42, choosing_difficulty=True)
    assert "PrintScreen codex" in "\n".join(menu.difficulty_menu_lines())


def test_codex_pages_fit_both_text_sizes_fully_discovered():
    game = Game(seed=42)
    game.codex.enemies = {key: 3 for key in load_enemy_templates()}
    game.codex.items = set(load_item_templates())
    for large in (False, True):
        game.large_text = large
        font = pygame.font.SysFont(None, 24 if large else 20, bold=large)
        for page in ("enemies", "items"):
            game.codex_page = page
            lines = game.codex_lines()
            (_left, top, width, height), _ = overlay_panel_rect(
                lines, large_text=large
            )
            # Merged main carries 28 items and wave-2 rules text,
            # so the page is taller than the branch era's; the
            # bound is the full screen height other overlays use.
            assert top + height <= (
                GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT
            )
            for line in lines:
                assert font.size(line)[0] <= width - 48, line


def test_codex_draws_both_renderers_and_palettes():
    game = Game(seed=42)
    game.codex.enemies = {key: 1 for key in load_enemy_templates()}
    screen = pygame.display.get_surface()
    font = pygame.font.SysFont(None, 20)
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            for page in ("enemies", "items"):
                game.overlay = "codex"
                game.codex_page = page
                draw(screen, game, font, palette=palette, renderer=mode)


# -- player guide ----------------------------------------------------------


def test_player_guide_covers_classes_bosses_items_and_codex():
    text = GUIDE.read_text(encoding="utf-8")
    for name in ("Wanderer", "Warden", "Pyromancer",
                 "Aether Warden", "Pyre Tyrant", "Story", "Normal",
                 "Hard", "PrintScreen", "codex"):
        assert name in text, name
    for template in load_item_templates().values():
        assert template["name"] in text, template["name"]
    for template in load_enemy_templates().values():
        assert template["name"] in text, template["name"]
    # The guide links the bestiary rather than duplicating its table.
    assert "ENEMIES.md" in text
