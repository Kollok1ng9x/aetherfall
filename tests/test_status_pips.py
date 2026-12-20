"""Status duration pips + enemy intent (presentation only).

Durations read as shape + text on every surface: ASCII pip rows in
the HUD/inventory/inspect text, drawn pip rows on the board, and an
explicit intent line in inspect plus an aiming warning in the HUD.
"""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.palette import PALETTE_COLORBLIND, PALETTE_DEFAULT
from aetherfall.core.ranged import distance
from aetherfall.core.status import apply_status
from aetherfall.core.status_display import (
    MAX_PIPS,
    aiming_tag,
    intent_label,
    pip_layout,
    pip_text,
    status_label,
    turns_text,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    load_enemy_templates,
    status_template,
)
from aetherfall.sprites import draw_status_pips, minimap_rect


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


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
    tiles = sorted(
        (
            position
            for position in game.visible
            if position != game.player.position
            and game.grid[position[1]][position[0]] == 0
        ),
        key=lambda p: (distance(game.player.position, p), p),
    )[: len(keys)]
    game.enemies = [
        make_enemy(key, tile) for key, tile in zip(keys, tiles, strict=True)
    ]
    return game


# -- pure helpers ---------------------------------------------------------------


def test_pip_layout_caps_and_overflows():
    assert pip_layout(0) == (0, False)
    assert pip_layout(-2) == (0, False)
    assert pip_layout(1) == (1, False)
    assert pip_layout(MAX_PIPS) == (MAX_PIPS, False)
    assert pip_layout(MAX_PIPS + 3) == (MAX_PIPS, True)


def test_pip_text_is_ascii_shape_plus_overflow_tell():
    assert pip_text(0) == "[]"
    assert pip_text(3) == "[###]"
    assert pip_text(9) == "[######+]"
    pip_text(3).encode("ascii")  # default font has no ● glyph


def test_turns_and_status_label_pluralization():
    assert turns_text(1) == "1 turn"
    assert turns_text(2) == "2 turns"
    assert status_label("Poison", 3) == "Poison (3 turns left) [###]"
    assert status_label("Stun", 1) == "Stun (1 turn left) [#]"


def test_intent_label_priority():
    # Turn-skip beats aiming: the action is lost before any shot.
    label = intent_label(
        aiming=True, ranged_range=5, skip_turns=2, skip_name="Frozen"
    )
    assert "loses its next action (frozen, 2 turns [##])" in label
    assert "fires next turn" in intent_label(aiming=True, ranged_range=5)
    smoke = intent_label(ranged_range=5, smoke_turns=3)
    assert "smoke suppresses aiming (3 turns left [###])" in smoke
    assert "will aim, then fire" in intent_label(ranged_range=5)
    assert "closes in to strike in melee" in intent_label()


def test_aiming_tag_names_and_counts():
    assert aiming_tag([]) == ""
    assert aiming_tag(["Skeleton Archer"]) == (
        "! AIMING: Skeleton Archer fires next turn"
    )
    assert aiming_tag(["A", "B"]) == "! AIMING x2: they fire next turn"


# -- HUD ------------------------------------------------------------------------


def test_hud_effects_carry_pips_beside_counts():
    game = Game(seed=42)
    for key in ("poison", "regeneration", "frozen"):
        apply_status(game.player, status_template(key))
    game.smoke_turns = 3
    text = "\n".join(game.hud_lines())
    assert "POISONED (3 turns [###]," in text
    assert "REGENERATING (+2 HP/turn, 5 turns [#####])" in text
    assert "FROZEN (2 turns [##])" in text
    assert "SMOKE (3 turns [###])" in text


def test_hud_aiming_warning_names_only_visible_enemies():
    game = game_with_visible("skeleton_archer")
    archer = game.enemies[0]
    archer.aiming = True
    assert game.aiming_warning() == (
        "! AIMING: Skeleton Archer fires next turn"
    )
    # Aiming but out of sight: never named or hinted at.
    archer.position = (0, 0)
    assert game.aiming_warning() == ""


def test_hud_aiming_warning_counts_multiple():
    game = game_with_visible("skeleton_archer", "ember_imp")
    for enemy in game.enemies:
        enemy.aiming = True
    assert game.aiming_warning() == "! AIMING x2: they fire next turn"


@pytest.mark.parametrize("large_text", [False, True])
def test_hud_with_pips_and_aiming_fits_beside_minimap(large_text):
    game = game_with_visible("skeleton_archer", large_text=large_text)
    game.enemies[0].aiming = True
    apply_status(game.player, status_template("poison"))
    game.smoke_turns = 2
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    hud_top = GRID_HEIGHT * TILE_SIZE
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, hud_top
    )[0]
    # Effects line (index 3 large / 2 normal) carries the pips.
    effects_line = game.hud_lines()[3 if large_text else 2]
    assert font.size(effects_line)[0] < minimap_left - 16, effects_line
    # The aiming warning rides the target line; it must fit too.
    warning = f"{game.aiming_warning()}  (L inspect)"
    assert font.size(warning)[0] < minimap_left - 16, warning


# -- inspect / inventory ----------------------------------------------------------


def test_inspect_intent_and_status_pips():
    game = game_with_visible("frost_wraith")
    wraith = game.enemies[0]
    wraith.aiming = True
    apply_status(wraith, status_template("poison"))
    text = "\n".join(game.inspect_lines())
    assert "Intent: Aiming at you: it fires next turn" in text
    assert "Active statuses: Poison (3 turns left) [###]" in text


def test_inspect_intent_melee_ranged_smoke_and_skip():
    game = game_with_visible("goblin_skirmisher")
    assert "Intent: closes in to strike in melee." in "\n".join(
        game.inspect_lines()
    )
    game = game_with_visible("skeleton_archer")
    assert "Intent: will aim, then fire" in "\n".join(
        game.inspect_lines()
    )
    game.smoke_turns = 2
    assert "Intent: smoke suppresses aiming (2 turns left [##])" in (
        "\n".join(game.inspect_lines())
    )
    apply_status(game.enemies[0], status_template("stun"))
    assert "Intent: loses its next action (stun, 1 turn [#])." in (
        "\n".join(game.inspect_lines())
    )


def test_inventory_statuses_carry_pips():
    game = Game(seed=42)
    apply_status(game.player, status_template("regeneration"))
    game.player.stun_immunity = 1
    text = "\n".join(game.inventory_lines())
    assert "Regeneration (5 turns left) [#####]" in text
    assert "Steadied (1 turn [#];" in text


# -- board pips -------------------------------------------------------------------


def _pip_pixels(palette):
    surface = pygame.Surface((48, 48))
    surface.fill((0, 0, 0))
    fighter = make_enemy("slime", (0, 0))
    apply_status(fighter, status_template("poison"))  # 3 turns
    draw_status_pips(surface, fighter, (24, 24), palette)
    return {
        (x, y)
        for x in range(48)
        for y in range(48)
        if surface.get_at((x, y))[:3] != (0, 0, 0)
    }


@pytest.mark.parametrize(
    "palette", [PALETTE_DEFAULT, PALETTE_COLORBLIND]
)
def test_board_pips_drawn_in_both_palettes(palette):
    pixels = _pip_pixels(palette)
    assert pixels  # a 3-turn status draws a visible row
    # Row sits under the fighter center, inside the tile.
    assert all(24 < y < 36 for _x, y in pixels)
    assert all(12 <= x < 36 for x, _y in pixels)


def test_board_pips_grow_with_duration_and_cap():
    def width(turns):
        surface = pygame.Surface((64, 48))
        surface.fill((0, 0, 0))
        fighter = make_enemy("slime", (0, 0))
        status = status_template("poison")
        status.turns_remaining = turns
        apply_status(fighter, status)
        draw_status_pips(surface, fighter, (32, 24))
        xs = [
            x
            for x in range(64)
            for y in range(48)
            if surface.get_at((x, y))[:3] != (0, 0, 0)
        ]
        return max(xs) - min(xs) if xs else 0

    assert width(1) < width(3) < width(6)
    # Overflow adds only the + tell, not unbounded width.
    assert width(30) <= width(6) + 6


def test_draw_with_statuses_both_renderers_and_palettes():
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        for palette in (PALETTE_DEFAULT, PALETTE_COLORBLIND):
            game = game_with_visible(
                "skeleton_archer", palette=palette
            )
            game.enemies[0].aiming = True
            apply_status(game.enemies[0], status_template("poison"))
            apply_status(game.player, status_template("frozen"))
            before = copy.deepcopy(game.to_save_data())
            draw(screen, game, font, renderer=renderer)
            # Presentation only: drawing mutates no saved state.
            assert game.to_save_data() == before
