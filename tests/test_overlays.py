"""Inventory (#26) and help overlays: lines, toggling, fit, menu safety."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

import aetherfall.main as main_module
from aetherfall.core.status import apply_status, get_status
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
    load_item_templates,
    overlay_panel_rect,
    status_template,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT))
    yield
    # No pygame.quit(): later modules rely on the display mode
    # staying set (draw() flips the display).


def full_inventory_game(**kwargs):
    game = Game(seed=42, **kwargs)
    game.inventory = {key: 2 for key in load_item_templates()}
    game.player.armor_bonus = 3
    game.player.armor_name = "Plate Armor"
    game.player.weapon_bonus = 3
    game.player.weapon_name = "Axe"
    return game


# -- keybindings -----------------------------------------------------------


def test_overlay_defaults_keep_classic_heal_key():
    assert DEFAULT_KEYBINDINGS["inventory"] == (pygame.K_i,)
    # H is heal's classic alternate, so help defaults to F1.
    assert DEFAULT_KEYBINDINGS["help"] == (pygame.K_F1,)
    assert DEFAULT_KEYBINDINGS["heal"] == (pygame.K_q, pygame.K_h)
    all_codes = [c for codes in DEFAULT_KEYBINDINGS.values() for c in codes]
    assert len(all_codes) == len(set(all_codes))


def test_overlay_actions_are_remappable_and_duplicates_rejected():
    bindings, errors = apply_keybinding_overrides(
        {"inventory": "n", "help": "y"}
    )
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_i, game)  # old key no longer opens it
    assert game.overlay is None
    handle_key(pygame.K_n, game)
    assert game.overlay == "inventory"
    handle_key(pygame.K_y, game)  # switch to help
    assert game.overlay == "help"
    assert any("Inventory N" in line for line in game.help_lines())
    assert any("help Y" in line for line in game.help_lines())
    # Binding another action onto I/F1 now reports the duplicate and
    # keeps that action's default, like any duplicate.
    bindings, errors = apply_keybinding_overrides({"wait": "i"})
    assert bindings["wait"] == DEFAULT_KEYBINDINGS["wait"]
    assert len(errors) == 1 and "inventory" in errors[0]


# -- inventory lines ---------------------------------------------------------


def test_inventory_lines_describe_every_carried_item():
    game = full_inventory_game()
    apply_status(game.player, status_template("poison"))
    apply_status(game.player, status_template("frozen"))
    text = "\n".join(game.inventory_lines())
    assert "Health Potion x2 — Q/H drink: heal 15 HP, cure poison." in text
    assert "Greater Health Potion x2" in text and "heal 30 HP" in text
    assert "Elixir of Vigor x2" in text and "heal to full" in text
    assert "Regeneration Potion x2" in text
    assert "+2 HP/turn for 5 turns" in text
    assert "Short Bow x2" in text and "5 damage, range 6" in text
    assert "inflicts poison; uses arrows" in text
    assert "Arrows x2 — bow ammunition; each shot uses 1." in text
    assert "Stun Bomb x2" in text and "Stun (skips 1 action)" in text
    assert "Frost Bomb x2" in text
    assert "Frozen (skips 2 actions; damage shatters it)" in text
    assert "Blink Scroll x2" in text and "random visible safe tile" in text
    assert "Brass Key x2" in text and "locked door" in text
    assert "Plate Armor x2" in text and "+3 defense" in text
    assert "Axe x2" in text and "+3 melee attack" in text
    assert "Equipped: Armor: Plate Armor (+3), defense 5" in text
    assert "Weapon: Axe (+3), attack 11 (melee only)" in text
    assert "Active statuses: Poison (3 turns left)" in text
    assert "Frozen (2 turns left)" in text
    assert "I or Esc closes" in text


def test_inventory_lines_omit_zero_counts_and_handle_unknown_items():
    game = Game(seed=42)
    game.inventory = {"health_potion": 1, "stun_bomb": 0, "mystery": 3}
    text = "\n".join(game.inventory_lines())
    assert "Health Potion x1" in text
    assert "Stun Bomb" not in text
    assert "mystery x3 — carried item." in text
    assert "Armor: none, defense 2" in text
    assert "Weapon: none, attack 8" in text
    assert "Active statuses: none." in text
    game.inventory = {}
    assert "You carry nothing." in game.inventory_lines()


def test_inventory_descriptions_are_data_driven(monkeypatch):
    game = Game(seed=42)
    templates = copy.deepcopy(load_item_templates())
    templates["health_potion"]["heal"] = 99
    monkeypatch.setattr(
        main_module, "load_item_templates", lambda: templates
    )
    statuses = copy.deepcopy(main_module.load_status_templates())
    statuses["frozen"]["duration"] = 3
    monkeypatch.setattr(
        main_module, "load_status_templates", lambda: statuses
    )
    game.inventory = {"health_potion": 1, "frost_bomb": 1}
    text = "\n".join(game.inventory_lines())
    assert "heal 99 HP" in text
    assert "Frozen (skips 3 actions; damage shatters it)" in text


def test_help_lines_list_controls_and_core_rules():
    game = Game(seed=42)
    text = "\n".join(game.help_lines())
    for expected in (
        "Move Arrows/WASD",
        "Target Tab; shoot F; stun bomb G; frost bomb X; smoke bomb V.",
        "Heal Q/H; regen E; antidote [; blink B; use U consumables; descend >.",
        "Inventory I; help F1; palette C; text T. Sound M; music F8;",


        "Cancel Esc; save F5; load F9; restart R.",
        "Menu keys are fixed: 1/2/3 difficulty, S seed",
        "stairs (>) and descend",
        "ward seals the stairs",
        "brass key",
            "secret caches",
        "Traps hide until you step beside one",
        "Health potions and antidotes cure poison.",
        "any damage shatters frozen",
        "neither can lock you out",
        "aim for a turn first",
        "elites (3+)",
        "relics",
        "F1 or Esc closes",
    ):
        assert expected in text, expected


# -- toggling is a free action ------------------------------------------------


def test_overlays_never_spend_turn_or_waste_frozen_recovery():
    game = Game(seed=42)
    apply_status(game.player, status_template("frozen"))
    turns, hp = game.turn_count, game.player.hp
    handle_key(pygame.K_i, game)
    assert game.overlay == "inventory"
    # Other keys wait while the overlay is open.
    for key in (pygame.K_SPACE, pygame.K_UP, pygame.K_q, pygame.K_r):
        handle_key(key, game)
        assert game.overlay == "inventory"
    handle_key(pygame.K_F1, game)  # switch, still free
    assert game.overlay == "help"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.turn_count == turns and game.player.hp == hp
    assert get_status(game.player, "frozen").turns_remaining == 2
    # The frozen recovery is still there to spend afterwards.
    game.wait()
    assert get_status(game.player, "frozen").turns_remaining == 1


def test_same_key_closes_and_cancel_key_closes():
    game = Game(seed=42)
    handle_key(pygame.K_i, game)
    handle_key(pygame.K_i, game)
    assert game.overlay is None
    handle_key(pygame.K_F1, game)
    handle_key(pygame.K_F1, game)
    assert game.overlay is None
    # A remapped cancel key closes too, and Esc always closes.
    bindings, errors = apply_keybinding_overrides({"cancel": "z"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_i, game)
    assert "I or Esc or Z closes" in "\n".join(game.inventory_lines())
    handle_key(pygame.K_z, game)
    assert game.overlay is None
    handle_key(pygame.K_i, game)
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.turn_count == 0


def test_overlay_is_transient_and_not_saved():
    game = Game(seed=42)
    handle_key(pygame.K_i, game)
    assert "overlay" not in game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.overlay is None
    fresh = handle_key(pygame.K_r, Game(seed=42))
    assert fresh.overlay is None and fresh.choosing_difficulty


# -- difficulty menu safety -----------------------------------------------------


def test_overlays_on_menu_cannot_soft_lock_run_start():
    game = Game(seed=42, choosing_difficulty=True)
    assert any(
        "I inventory. L inspect. P past runs. , achievements. F1 help." in l
        for l in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_F1, game)
    assert game.overlay == "help" and game.choosing_difficulty
    handle_key(pygame.K_1, game)  # waits while the overlay is open
    assert game.choosing_difficulty and game.overlay == "help"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None and game.choosing_difficulty
    handle_key(pygame.K_i, game)
    assert game.overlay == "inventory"
    handle_key(pygame.K_i, game)
    handle_key(pygame.K_2, game)  # run start still works
    assert not game.choosing_difficulty
    assert game.turn_count == 0


def test_overlay_during_seed_entry_returns_to_seed_entry():
    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_s, game)
    handle_key(pygame.K_1, game)
    handle_key(pygame.K_2, game)
    handle_key(pygame.K_F1, game)
    assert game.overlay == "help" and game.entering_seed
    handle_key(pygame.K_ESCAPE, game)  # closes help, not seed entry
    assert game.overlay is None and game.entering_seed
    assert game.seed_entry == "12"
    handle_key(pygame.K_RETURN, game)
    assert game.seed == 12 and not game.entering_seed
    handle_key(pygame.K_2, game)
    assert not game.choosing_difficulty


def test_menu_fixed_keys_win_over_colliding_remaps():
    # Help remapped onto 1: 1 still chooses Story on the menu, and
    # the fixed F1 still opens help, so run start cannot lock.
    bindings, errors = apply_keybinding_overrides({"help": "1"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_F1, game)
    assert game.overlay == "help"
    handle_key(pygame.K_ESCAPE, game)
    handle_key(pygame.K_2, game)
    assert not game.choosing_difficulty
    game = Game(seed=42, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_1, game)  # fixed menu key wins over the remap
    assert not game.choosing_difficulty and game.difficulty == "story"
    # A non-colliding remapped inventory key opens on the menu too.
    bindings, errors = apply_keybinding_overrides({"inventory": "n"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_n, game)
    assert game.overlay == "inventory" and game.choosing_difficulty


# -- layout and rendering -------------------------------------------------------


@pytest.mark.parametrize("large_text", [False, True])
def test_overlay_lines_fit_panel_and_window(large_text):
    game = full_inventory_game(large_text=large_text)
    for status_key in ("poison", "regeneration", "stun", "frozen"):
        apply_status(game.player, status_template(status_key))
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    for lines in (game.inventory_lines(), game.help_lines()):
        (left, top, width, height), spacing = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
        assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
        assert height >= 40 + len(lines) * spacing
        for line in lines:
            assert font.size(line)[0] <= width - 48, line


def test_draw_overlays_both_renderers_large_text_and_menu():
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        for large_text in (False, True):
            game = full_inventory_game(
                large_text=large_text, choosing_difficulty=True
            )
            game.overlay = "help"
            draw(screen, game, font, renderer=renderer)
            game.choosing_difficulty = False
            game.overlay = "inventory"
            draw(screen, game, font, renderer=renderer)
            if large_text:
                # High-contrast black panel, like the large-text HUD.
                (left, top, _w, _h), _s = overlay_panel_rect(
                    game.inventory_lines(), large_text=True
                )
                assert screen.get_at((left + 2, top + 2))[:3] == (0, 0, 0)


def test_hud_and_opening_log_advertise_overlays():
    game = Game(seed=42)
    # Only the tiny F1 hint rides the HUD supplies row now; the
    # overlay keys themselves are advertised in the help.
    assert "F1 help" in game.hud_lines()[1]
    assert "I inventory" not in "\n".join(game.hud_lines())
    assert any("inspect your inventory" in m for m in game.log)
    large = Game(seed=42, large_text=True)
    # Large text uses the verbose HUD layout: the F1 hint rides the
    # controls row instead of the supplies row.
    assert any("F1 help" in line for line in large.hud_lines())
    # The inventory names the active heal key, not a fixed Q.
    # (U itself now belongs to use_item, so heal takes a free key.)
    bindings, errors = apply_keybinding_overrides({"heal": "backspace"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    apply_status(game.player, status_template("poison"))
    assert any("Backspace drink" in line for line in game.inventory_lines())

