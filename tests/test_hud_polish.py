"""HUD polish 2: chips, cooldown pips, mini-bars, forecast.

Presentation only: the graphical bar reads the same facts as the
text HUD, and the forecast mirrors ``resolve_attack`` exactly
(combat is deterministic, so the number is a promise).
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.hud_polish import (
    cooldown_pips,
    damage_forecast,
    enemy_hp_bar,
    status_chips,
)
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
)
from aetherfall.core.ranged import distance
from aetherfall.core.status import StatusEffect, apply_status
from aetherfall.hud_polish_render import (
    draw_enemy_hp_bar,
    draw_forecast_plate,
    draw_status_panel,
    status_panel_rect,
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
from aetherfall.sprites import RENDERER_SHAPES, RENDERER_SPRITES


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


def game_with_target(**kwargs):
    """Game with one archer at legal bow range in plain sight."""
    game = Game(seed=42, **kwargs)
    tiles = sorted(
        (
            position
            for position in game.visible
            if game.grid[position[1]][position[0]] == 0
            and 2.5 <= distance(game.player.position, position) <= 5.5
        ),
        key=lambda p: (distance(game.player.position, p), p),
    )
    assert tiles
    game.enemies = [make_enemy("skeleton_archer", tiles[0])]
    return game


# -- pure chips ---------------------------------------------------------------


def test_status_chips_classify_order_and_skip_expired():
    statuses = [
        status_template("regeneration"),
        status_template("poison"),
        status_template("frozen"),
        StatusEffect("expired", "Expired", 1, 0),
        StatusEffect("warded", "Warded", 0, 4),
    ]
    chips = status_chips(statuses)
    assert [chip.text for chip in chips] == [
        "- FROZEN 2",
        "- POISON 3",
        "+ REGEN 5",
        "= WARDED 4",
    ]
    assert chips[1].detail == "-1 HP/turn"
    assert chips[2].detail == "+2 HP/turn"


def test_hero_chips_steadied_hides_under_skip_and_smoke_rides_last():
    game = Game(seed=42)
    apply_status(game.player, status_template("poison"))
    game.player.stun_immunity = 1
    game.smoke_turns = 2
    assert [chip.text for chip in game.hud_chips()] == [
        "- POISON 3",
        "= STEADIED 1",
        "= SMOKE 2",
    ]
    # Direct append: stun immunity would shake off apply_status.
    game.player.statuses.append(status_template("stun"))
    texts = [chip.text for chip in game.hud_chips()]
    assert texts[0].startswith("- STUN")
    assert not any("STEADIED" in text for text in texts)
    # Same facts as the text HUD effects line.
    hud = "\n".join(game.hud_lines())
    assert "POISONED (3 turns" in hud and "SMOKE (2 turns" in hud


def test_cooldown_pips_fill_toward_ready_and_clamp():
    ready = cooldown_pips("dash", "Dash", "O", remaining=0, total=5)
    assert ready.ready and ready.filled == 5
    assert ready.text == "O Dash READY"
    cooling = cooldown_pips(
        "whirlwind", "Whirl", "P", remaining=3, total=8
    )
    assert not cooling.ready and cooling.filled == 5
    assert cooling.state_text == "3 turns"
    clamped = cooldown_pips("dash", "Dash", "O", remaining=99, total=5)
    assert clamped.remaining == 5 and clamped.filled == 0


def test_game_cooldown_states_match_ability_text():
    game = Game(seed=42)
    game.ability_ready_turn["dash"] = game.turn_count + 5
    states = game.cooldown_states()
    assert [state.key for state in states] == ["dash", "whirlwind"]
    assert states[0].remaining == 5 and states[0].filled == 0
    assert states[1].ready
    assert "[#####]5" in game.ability_text()


# -- enemy mini-bars ------------------------------------------------------------


def test_enemy_hp_bar_shows_when_damaged_or_highlighted():
    assert not enemy_hp_bar(12, 12).show
    assert enemy_hp_bar(12, 12, highlighted=True).show
    assert enemy_hp_bar(11, 12).show
    assert not enemy_hp_bar(0, 12, highlighted=True).show
    assert enemy_hp_bar(9, 12).band == "high"
    assert enemy_hp_bar(6, 12).band == "mid"
    assert enemy_hp_bar(3, 12).band == "low"
    bar = enemy_hp_bar(1, 40)
    assert bar.filled_px(20) == 1  # living sliver never vanishes
    assert bar.filled_px(0) == 0


# -- damage forecast --------------------------------------------------------------


def test_damage_forecast_mirrors_resolve_attack():
    forecast = damage_forecast(
        attack_value=5,
        defense=1,
        hp=12,
        max_hp=12,
        status_name="Poison",
        status_damage=1,
        status_turns=3,
    )
    assert forecast.damage == 4
    assert forecast.hp_after == 8
    assert not forecast.lethal
    assert forecast.text == "Shot: 4 dmg, HP 12->8 +Poison 1x3"
    assert forecast.plate_text == "-4 HP"
    forecast.text.encode("ascii")


def test_damage_forecast_lethal_minimum_and_shatter():
    lethal = damage_forecast(
        attack_value=5,
        defense=1,
        hp=4,
        max_hp=12,
        status_name="Poison",
        status_damage=1,
        status_turns=3,
        target_frozen=True,
    )
    assert lethal.lethal and lethal.hp_after == 0
    assert lethal.text == "Shot: 4 dmg LETHAL"
    assert lethal.plate_text == "LETHAL -4"
    assert not lethal.shatters_frozen and lethal.status_name == ""
    # Heavily armored: minimum 1, frozen shatters on the hit.
    chip = damage_forecast(
        attack_value=5, defense=9, hp=10, max_hp=10,
        target_frozen=True,
    )
    assert chip.damage == 1 and chip.shatters_frozen
    assert "shatters ice" in chip.text


def test_target_forecast_matches_actual_shot():
    game = game_with_target()
    game.companion_enabled = False  # forecast math: no sprite zaps
    target = game.cycle_target()
    assert target is not None
    forecast = game.target_forecast()
    assert forecast is not None
    assert forecast.text in game.log[-1]
    game.shoot()
    # Immediate shot damage is the forecast; the poison then ticks
    # once in the enemy phase that follows the shot.
    assert any(
        f"for {forecast.damage} damage" in line for line in game.log
    )
    assert target.hp == forecast.hp_after - forecast.status_damage
    poison = [s for s in target.statuses if s.key == "poison"]
    assert poison
    assert poison[0].turns_remaining == forecast.status_turns - 1


def test_target_forecast_class_bonus_and_no_arrows():
    game = game_with_target(hero_class="pyromancer")
    target = game.enemies[0]
    forecast = game.target_forecast(target)
    assert forecast is not None and forecast.damage == 5  # 5+1-1 def
    game.inventory["arrows"] = 0
    assert game.target_forecast(target) is None


def test_forecast_and_chips_do_not_mutate_game():
    game = game_with_target()
    apply_status(game.player, status_template("poison"))
    game.cycle_target()
    before = (
        game.turn_count,
        game.player.hp,
        game.enemies[0].hp,
        dict(game.inventory),
        [s.turns_remaining for s in game.player.statuses],
    )
    game.hud_chips()
    game.cooldown_states()
    game.target_forecast()
    after = (
        game.turn_count,
        game.player.hp,
        game.enemies[0].hp,
        dict(game.inventory),
        [s.turns_remaining for s in game.player.statuses],
    )
    assert before == after


# -- rendering --------------------------------------------------------------------


@pytest.mark.parametrize("large_text", [False, True])
def test_status_panel_rect_wraps_chips_and_fits_rows(large_text):
    game = Game(seed=42, large_text=large_text)
    for key in ("poison", "regeneration", "frozen"):
        apply_status(game.player, status_template(key))
    game.smoke_turns = 3
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    chips = game.hud_chips()
    rect = status_panel_rect(
        chips, game.cooldown_states(), font, large_text=large_text
    )
    assert rect[0] == 8 and rect[1] == 8
    # Panel stays left of the centered boss banner's left edge.
    assert rect[0] + rect[2] <= GRID_WIDTH * TILE_SIZE // 2
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
    )
    drawn = draw_status_panel(
        screen,
        font,
        chips=chips,
        cooldowns=game.cooldown_states(),
        large_text=large_text,
    )
    assert drawn == rect
    # Border pixel painted (not the blank background).
    assert screen.get_at((rect[0], rect[1]))[:3] != (0, 0, 0)


@pytest.mark.parametrize(
    "palette", [PALETTE_DEFAULT, PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST]
)
@pytest.mark.parametrize("mode", [RENDERER_SPRITES, RENDERER_SHAPES])
def test_draw_with_chips_minibar_and_forecast(palette, mode):
    game = game_with_target(palette=palette)
    apply_status(game.player, status_template("poison"))
    apply_status(game.player, status_template("regeneration"))
    game.ability_ready_turn["whirlwind"] = game.turn_count + 3
    target = game.cycle_target()
    assert target is not None
    target.hp -= 5  # damaged: mini-bar + hatched forecast chunk
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    draw(screen, game, font, renderer=mode, palette=palette, now_ms=1000)


def test_draw_large_text_and_boss_panel_offset():
    game = game_with_target(large_text=True)
    apply_status(game.player, status_template("frozen"))
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    draw(screen, game, font, now_ms=1000)


def test_mini_bar_and_plate_paint_pixels():
    screen = pygame.Surface((200, 200))
    screen.fill((0, 0, 0))
    draw_enemy_hp_bar(
        screen, (100, 100), enemy_hp_bar(6, 12), forecast_after=0.25
    )
    # Bar top edge row carries fill/backing pixels.
    row = [screen.get_at((x, 90))[:3] for x in range(88, 112)]
    assert any(pixel != (0, 0, 0) for pixel in row)
    font = pygame.font.SysFont(None, 20)
    forecast = damage_forecast(
        attack_value=9, defense=1, hp=6, max_hp=12
    )
    rect = draw_forecast_plate(
        screen, (100, 100), forecast, font, board_width=200
    )
    assert rect[1] + rect[3] <= 100 - 38 + 1
    # Edge target: plate clamps inside the board.
    edge = draw_forecast_plate(
        screen, (4, 100), forecast, font, board_width=200
    )
    assert edge[0] >= 2 and edge[0] + edge[2] <= 198


def test_help_names_forecast():
    game = Game(seed=42)
    game.overlay = "help"
    assert any(
        "Targeting forecasts damage" in line
        for line in game.overlay_lines()
    )


# -- status panel placement (never under the touch buttons) ------------------


def test_rects_overlap_is_strict_about_touching_edges():
    from aetherfall.core.hud_polish import rects_overlap

    assert rects_overlap((0, 0, 10, 10), (5, 5, 10, 10))
    assert not rects_overlap((0, 0, 10, 10), (10, 0, 10, 10))  # share an edge
    assert not rects_overlap((0, 0, 10, 10), (0, 10, 10, 10))
    assert not rects_overlap((0, 0, 10, 10), (20, 20, 5, 5))


def test_panel_origin_without_obstacles_keeps_opposite_corner_rule():
    from aetherfall.core.hud_polish import PANEL_EDGE, status_panel_origin

    common = {
        "board_width": 1056, "board_height": 672, "panel_width": 200,
        "panel_height": 70, "grid_size": (44, 28),
    }
    # Hero top-left -> panel bottom-right; bottom-right -> top-left.
    assert status_panel_origin(hero_tile=(3, 3), **common) == (
        1056 - 200 - PANEL_EDGE, 672 - 70 - PANEL_EDGE
    )
    assert status_panel_origin(hero_tile=(40, 25), **common) == (
        PANEL_EDGE, PANEL_EDGE
    )
    # Top-anchored panels honor a lowered margin (boss bar latched).
    assert status_panel_origin(
        hero_tile=(40, 25), top_margin=96, **common
    ) == (PANEL_EDGE, 96)


def test_panel_origin_lifts_above_an_obstacle_it_would_cover():
    from aetherfall.core.hud_polish import (
        PANEL_CLEARANCE,
        rects_overlap,
        status_panel_origin,
    )

    button_row = (544, 626, 504, 38)
    left, top = status_panel_origin(
        board_width=1056, board_height=672, panel_width=200,
        panel_height=70, hero_tile=(3, 3), grid_size=(44, 28),
        obstacles=(button_row,),
    )
    assert not rects_overlap((left, top, 200, 70), button_row)
    # Sits just above the row, not floating far away.
    assert top == button_row[1] - 70 - PANEL_CLEARANCE
    # An obstacle the panel does not touch changes nothing.
    assert status_panel_origin(
        board_width=1056, board_height=672, panel_width=200,
        panel_height=70, hero_tile=(40, 3), grid_size=(44, 28),
        obstacles=(button_row,),
    ) == (8, 672 - 70 - 8)


@pytest.mark.parametrize("large_text", [False, True])
def test_status_panel_never_overlaps_touch_buttons_anywhere(large_text):
    """Exhaustive over hero tiles: the cooldown rows used to land under
    the Inspect/Descend buttons whenever the hero stood top-left."""
    from aetherfall.core.hud_polish import rects_overlap, status_panel_origin
    from aetherfall.core.touch import button_layout

    pygame.font.init()
    font = pygame.font.SysFont(None, 24 if large_text else 20, bold=large_text)
    chips = status_chips(
        [
            StatusEffect("poison", "Poison", 1, 3),
            StatusEffect("stun", "Stun", 0, 2, skips_turn=True),
        ]
    )
    cooldowns = [
        cooldown_pips("dash", "Dash", "O", remaining=0, total=5),
        cooldown_pips("whirl", "Whirl", ";", remaining=3, total=8),
    ]
    _l, _t, panel_width, panel_height = status_panel_rect(
        chips, cooldowns, font, large_text=large_text
    )
    board_width, board_height = GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    buttons = tuple(b.rect for b in button_layout(board_width, board_height))
    for hero_y in range(GRID_HEIGHT):
        for hero_x in range(GRID_WIDTH):
            left, top = status_panel_origin(
                board_width=board_width, board_height=board_height,
                panel_width=panel_width, panel_height=panel_height,
                hero_tile=(hero_x, hero_y), grid_size=(GRID_WIDTH, GRID_HEIGHT),
                obstacles=buttons,
            )
            rect = (left, top, panel_width, panel_height)
            assert 0 <= left and left + panel_width <= board_width
            assert 0 <= top and top + panel_height <= board_height
            assert not any(rects_overlap(rect, b) for b in buttons), (
                hero_x, hero_y
            )
