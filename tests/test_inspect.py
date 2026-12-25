"""Enemy inspection / look mode (#29): visible-only, cycling, fit."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

import aetherfall.main as main_module
from aetherfall.core.combat import Fighter
from aetherfall.core.ranged import distance
from aetherfall.core.status import apply_status, get_status
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, apply_keybinding_overrides
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    load_enemy_templates,
    overlay_panel_rect,
    status_template,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield
    # No pygame.quit(): later modules rely on the display mode.


def visible_tiles(game, count):
    """Visible floor tiles near the hero, nearest first."""
    tiles = sorted(
        (
            position
            for position in game.visible
            if position != game.player.position
            and game.grid[position[1]][position[0]] == 0
        ),
        key=lambda p: (distance(game.player.position, p), p),
    )
    assert len(tiles) >= count
    return tiles[:count]


def make_enemy(key, position, **overrides):
    template = load_enemy_templates()[key]
    enemy = Fighter(
        name=template["name"],
        hp=template["hp"],
        max_hp=template["hp"],
        attack=template["attack"],
        defense=template["defense"],
        speed=template["speed"],
        position=position,
        color=tuple(template["color"]),
        key=key,
        ranged_range=template.get("ranged_range", 0),
        ranged_attack=template.get("ranged_attack"),
        inflicts_status=status_template(template.get("status_on_hit")),
    )
    for field, value in overrides.items():
        setattr(enemy, field, value)
    return enemy


def game_with_visible(*keys, **kwargs):
    game = Game(seed=42, **kwargs)
    tiles = visible_tiles(game, len(keys))
    game.enemies = [
        make_enemy(key, tile) for key, tile in zip(keys, tiles, strict=True)
    ]
    return game


# -- visible-only restriction ---------------------------------------------------


def test_inspect_never_reveals_enemies_outside_fov():
    game = game_with_visible("goblin_skirmisher")
    seen = game.enemies[0]
    # Explored-but-not-visible and wholly unexplored enemies, plus a
    # dead visible one: none may be inspected or named.
    hidden_tiles = [
        (x, y)
        for y, row in enumerate(game.grid)
        for x, _tile in enumerate(row)
        if (x, y) not in game.visible
    ]
    explored_hidden = make_enemy("cultist", hidden_tiles[0])
    game.explored.add(hidden_tiles[0])
    unexplored = make_enemy("obsidian_golem", hidden_tiles[1])
    dead = make_enemy(
        "cave_bat", visible_tiles(game, 2)[1], hp=0
    )
    game.enemies += [explored_hidden, unexplored, dead]
    assert game.visible_enemies() == [seen]
    text = "\n".join(game.inspect_lines())
    assert "Goblin Skirmisher" in text
    for name in ("Cultist", "Obsidian Golem", "Cave Bat"):
        assert name not in text
    # Cycling can never land on a hidden enemy either.
    game.toggle_overlay("inspect")
    for _ in range(3):
        assert game.cycle_inspect() is seen


def test_inspect_with_no_visible_enemy():
    game = Game(seed=42)
    game.enemies = [
        make_enemy("cultist", (0, 0))
    ]  # far corner: not in the field of view
    assert game.visible_enemies() == []
    lines = game.inspect_lines()
    assert "no enemy in sight" in lines[0]
    assert "Only enemies you can see" in lines[1]
    handle_key(pygame.K_l, game)
    assert game.overlay == "inspect" and game.inspected is None
    handle_key(pygame.K_l, game)  # cycling with none visible is safe
    assert game.overlay == "inspect" and game.turn_count == 0
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None


def test_visible_order_is_deterministic_aiming_first_then_nearest():
    game = game_with_visible(
        "goblin_skirmisher", "skeleton_archer", "cave_bat"
    )
    near, archer, far = game.enemies
    archer.aiming = True
    # Aiming enemy first even though it is not nearest; then nearest.
    assert game.visible_enemies() == [archer, near, far]
    game.enemies.reverse()  # spawn order must not matter
    assert game.visible_enemies() == [archer, near, far]


# -- inspection lines -------------------------------------------------------------


def test_inspect_lines_ranged_status_and_active_statuses():
    game = game_with_visible("frost_wraith")
    wraith = game.enemies[0]
    wraith.hp = 11
    wraith.aiming = True
    apply_status(wraith, status_template("poison"))
    apply_status(wraith, status_template("frozen"))
    text = "\n".join(game.inspect_lines())
    assert "Inspect — Frost Wraith (1 of 1 visible)" in text
    assert "Tier 3. HP 11/18. Attack 6. Defense 1. Speed 9." in text
    assert "Ranged: range 5, attack 5; aims a turn first" in text
    assert "Hits inflict Frozen (skips 2 actions; damage shatters it)." in text
    # Frozen eats the action, so intent reports the lost turn
    # rather than the shot it cannot take.
    assert "Intent: loses its next action (frozen, 2 turns [##])." in text
    assert "Active statuses: Poison (3 turns left) [###]" in text
    assert "Frozen (2 turns left) [##]" in text
    assert "L cycles visible enemies; Esc closes" in text


def test_inspect_lines_melee_no_status():
    game = game_with_visible("goblin_skirmisher")
    text = "\n".join(game.inspect_lines())
    assert "Tier 1. HP 10/10. Attack 4. Defense 0. Speed 12." in text
    assert "Melee only; no ranged attack." in text
    assert "Hits inflict no status." in text
    assert "Active statuses: none." in text
    assert "ELITE" not in text and "BOSS" not in text


def test_inspect_lines_elite_and_boss():
    game = game_with_visible("cultist", "aether_warden")
    cultist, boss = game.enemies
    cultist.name = "Elite Cultist"
    cultist.is_elite = True
    cultist.elite_drop = "health_potion"
    cultist.hp = cultist.max_hp = 32
    cultist.attack = 9
    boss.is_boss = True
    game.toggle_overlay("inspect")
    # Nearest first: the cultist.
    text = "\n".join(game.inspect_lines())
    assert "Elite Cultist (1 of 2 visible) — ELITE" in text
    assert "HP 32/32. Attack 9." in text  # live scaled stats
    assert "Hits inflict Stun (skips 1 action)." in text
    assert "Elite: tougher than its kind; drops a Health Potion." in text
    game.cycle_inspect()
    text = "\n".join(game.inspect_lines())
    assert "Aether Warden (2 of 2 visible) — BOSS" in text
    assert "Ranged: range 6, attack 7" in text
    assert "Hits inflict Poison (1 damage/turn for 3 turns)." in text
    assert "Boss: its ward seals the stairs until it falls." in text


def test_inspect_lines_are_data_driven(monkeypatch):
    game = game_with_visible("frost_wraith")
    templates = copy.deepcopy(load_enemy_templates())
    templates["frost_wraith"]["tier"] = 9
    monkeypatch.setattr(
        main_module, "load_enemy_templates", lambda: templates
    )
    statuses = copy.deepcopy(main_module.load_status_templates())
    statuses["frozen"]["duration"] = 4
    monkeypatch.setattr(
        main_module, "load_status_templates", lambda: statuses
    )
    text = "\n".join(game.inspect_lines())
    assert "Tier 9." in text
    assert "Frozen (skips 4 actions; damage shatters it)" in text


def test_inspected_enemy_leaving_view_falls_back_safely():
    game = game_with_visible("goblin_skirmisher", "cave_bat")
    game.toggle_overlay("inspect")
    first = game.inspected
    first.position = (0, 0)  # no longer visible (e.g. after a blink)
    text = "\n".join(game.inspect_lines())
    assert "Cave Bat" in text and "Goblin Skirmisher" not in text
    assert game.cycle_inspect().name == "Cave Bat"


# -- toggling / cycling is a free action ------------------------------------------


def test_inspect_cycles_and_never_spends_turn_or_recovery():
    game = game_with_visible(
        "goblin_skirmisher", "cave_bat", "slime"
    )
    apply_status(game.player, status_template("frozen"))
    turns, hp = game.turn_count, game.player.hp
    handle_key(pygame.K_l, game)
    assert game.overlay == "inspect"
    shown = [game.inspected.name]
    for _ in range(3):  # cycles through all three and wraps
        handle_key(pygame.K_l, game)
        shown.append(game.inspected.name)
    assert shown[0] == shown[3]
    assert len(set(shown[:3])) == 3
    # Other keys wait while inspecting.
    for key in (pygame.K_SPACE, pygame.K_UP, pygame.K_m, pygame.K_r):
        handle_key(key, game)
        assert game.overlay == "inspect"
    assert not game.muted  # M waited too, like other overlay keys
    handle_key(pygame.K_i, game)  # switch overlays, still free
    assert game.overlay == "inventory"
    handle_key(pygame.K_l, game)
    assert game.overlay == "inspect"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.turn_count == turns and game.player.hp == hp
    assert get_status(game.player, "frozen").turns_remaining == 2
    game.enemies = []  # adjacent enemies would shatter the ice by hitting
    game.wait()  # recovery still there afterwards
    assert get_status(game.player, "frozen").turns_remaining == 1


def test_inspect_on_menu_and_seed_entry_cannot_soft_lock():
    game = Game(seed=42, choosing_difficulty=True)
    assert any(
        "L inspect" in line for line in game.difficulty_menu_lines()
    )
    handle_key(pygame.K_l, game)
    assert game.overlay == "inspect" and game.choosing_difficulty
    handle_key(pygame.K_1, game)  # waits while the overlay is open
    assert game.choosing_difficulty and game.overlay == "inspect"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None and game.choosing_difficulty
    # During seed entry, L opens inspect and Esc returns to entry.
    handle_key(pygame.K_s, game)
    handle_key(pygame.K_1, game)
    handle_key(pygame.K_l, game)
    assert game.overlay == "inspect" and game.entering_seed
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None and game.entering_seed
    assert game.seed_entry == "1"
    handle_key(pygame.K_RETURN, game)
    handle_key(pygame.K_2, game)  # run start still works
    assert not game.choosing_difficulty and game.turn_count == 0


def test_inspect_action_is_remappable_and_menu_key_fixed():
    assert DEFAULT_KEYBINDINGS["inspect"] == (pygame.K_l,)
    bindings, errors = apply_keybinding_overrides({"inspect": "z"})
    assert errors == []
    game = game_with_visible("goblin_skirmisher", keybindings=bindings)
    handle_key(pygame.K_l, game)  # old key no longer opens in game
    assert game.overlay is None
    handle_key(pygame.K_z, game)
    assert game.overlay == "inspect"
    assert "Z cycles visible enemies" in "\n".join(game.inspect_lines())
    handle_key(pygame.K_z, game)  # remapped key cycles too
    assert game.overlay == "inspect"
    # Fixed L still opens on the menu; inspect remapped onto 1
    # cannot steal Story there.
    menu = Game(seed=42, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_l, menu)
    assert menu.overlay == "inspect" and menu.choosing_difficulty
    bindings, errors = apply_keybinding_overrides({"inspect": "1"})
    assert errors == []
    menu = Game(seed=42, keybindings=bindings, choosing_difficulty=True)
    handle_key(pygame.K_1, menu)
    assert not menu.choosing_difficulty and menu.difficulty == "story"
    bindings, errors = apply_keybinding_overrides({"wait": "l"})
    assert len(errors) == 1 and "inspect" in errors[0]


def test_inspect_is_transient_and_not_saved():
    game = game_with_visible("goblin_skirmisher")
    handle_key(pygame.K_l, game)
    data = game.to_save_data()
    assert "overlay" not in data and "inspected" not in data
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.overlay is None and loaded.inspected is None


# -- layout and rendering -----------------------------------------------------------


@pytest.mark.parametrize("large_text", [False, True])
def test_inspect_lines_fit_panel_and_window(large_text):
    game = game_with_visible(
        "frost_wraith", "aether_warden", large_text=large_text
    )
    wraith, boss = game.enemies
    wraith.name = "Elite Frost Wraith"
    wraith.is_elite = True
    wraith.elite_drop = "health_potion"
    wraith.aiming = True
    wraith.stun_immunity = 1
    for status_key in ("poison", "regeneration", "stun", "frozen"):
        apply_status(wraith, status_template(status_key))
    boss.is_boss = True
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    game.toggle_overlay("inspect")
    for _ in range(2):
        lines = game.inspect_lines()
        (left, top, width, height), spacing = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
        assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
        assert height >= 40 + len(lines) * spacing
        for line in lines:
            assert font.size(line)[0] <= width - 48, line
        game.cycle_inspect()
    # Help (with the new keys) still fits too.
    lines = game.help_lines()
    (_l, top, width, height), _s = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert top + height <= GRID_HEIGHT * TILE_SIZE
    for line in lines:
        assert font.size(line)[0] <= width - 48, line


def test_draw_inspect_overlay_both_renderers_large_text():
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        for large_text in (False, True):
            game = game_with_visible(
                "frost_wraith", large_text=large_text
            )
            game.overlay = "inspect"
            game.inspected = game.enemies[0]
            draw(screen, game, font, renderer=renderer)
            if large_text:
                (left, top, _w, _h), _s = overlay_panel_rect(
                    game.inspect_lines(), large_text=True
                )
                assert screen.get_at((left + 2, top + 2))[:3] == (0, 0, 0)


def test_hud_help_and_log_advertise_inspect():
    game = Game(seed=42)
    assert "L inspect" not in "\n".join(game.hud_lines())
    assert any("Inspect L (cycles visible enemies)" in l
               for l in game.help_lines())
    assert any("inspects visible enemies" in m for m in game.log)
    large = Game(seed=42, large_text=True)
    assert "L inspect" not in "\n".join(large.hud_lines())
    assert any("Inspect L" in l for l in large.help_lines())
