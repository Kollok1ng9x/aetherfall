"""Companion choice: the aether sprite or the moss pup.

The companion used to be only the aether sprite, on/off. Now
the player chooses who travels with them — the sprite (zap +
potion hints, unchanged), the moss pup (no attacks; fetches a
supply after a fight, once per floor, only when the hero is
running low), or nobody — through a choice overlay in the
relic/campfire pattern, opened from the settings screen with
the companion key. Exactly one companion ever travels. The
kind is a persisted preference and additive run state in the
save; older saves load as the sprite they always were.
"""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

pygame.init()
pygame.display.set_mode((64, 64))

from aetherfall.core.combat import Fighter
from aetherfall.core.companion import (
    COMPANION_GLYPH,
    COMPANION_KINDS,
    FETCH_ARROW_BUNDLE,
    FETCH_ARROW_THRESHOLD,
    FETCH_POTION_THRESHOLD,
    PUP_GLYPH,
    ZAP_COOLDOWN,
    CompanionState,
    companion_from_dict,
    companion_to_dict,
    fetch_supply,
    manhattan,
    normalize_companion_kind,
)
from aetherfall.core.i18n import translate
from aetherfall.core.map_gen import FLOOR
from aetherfall.core.palette import (
    load_companion_kind_preference,
    load_companion_preference,
    save_companion_kind_preference,
    semantic_color,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    SaveError,
    draw,
    handle_key,
)
from aetherfall.sprites import draw_pup


def open_game(**kwargs) -> Game:
    """A game on an empty all-floor board, fully visible."""
    game = Game(seed=42, **kwargs)
    game.grid = [[FLOOR] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    game.player.position = (10, 10)
    game.enemies = []
    game.items = []
    game.traps = []
    game.shrines = []
    game.doors = []
    game.pillars = set()
    game.decor = {}
    game.vault_tiles = set()
    game.visible = {
        (x, y) for x in range(GRID_WIDTH) for y in range(GRID_HEIGHT)
    }
    game.explored = set(game.visible)
    game.companion = CompanionState(position=(10, 9))
    return game


def enemy(position, *, hp=10, name="Cave Bat", key="cave_bat", speed=0):
    return Fighter(
        key=key, name=name, position=position, hp=hp, max_hp=hp,
        attack=1, defense=0, speed=speed, color=(150, 130, 200),
    )


def pup_game(potions=0, arrows=0) -> Game:
    """A moss-pup game with exact carried supply counts."""
    game = open_game(companion_kind="pup")
    game.inventory = {"health_potion": potions, "arrows": arrows}
    return game


def stage_finished_fight(game: Game) -> None:
    """Record one kill this floor, with no living enemy around."""
    foe = enemy((10, 12), hp=10)
    foe.hp = 0
    game.enemies = [foe]
    game._record_kills()
    game.enemies = []


# -- pure rules ---------------------------------------------------------


def test_normalize_companion_kind():
    assert normalize_companion_kind("sprite") == "sprite"
    assert normalize_companion_kind("pup") == "pup"
    for bad in ("dragon", "", None, 3, True):
        assert normalize_companion_kind(bad) == "sprite"
    assert COMPANION_KINDS == ("sprite", "pup")


def test_fetch_supply_thresholds_and_priority():
    # Survival first: a low potion count always wins.
    assert fetch_supply(0, 0) == "health_potion"
    assert fetch_supply(FETCH_POTION_THRESHOLD - 1, 99) == "health_potion"
    # Potions stocked: arrows when they run low.
    assert fetch_supply(FETCH_POTION_THRESHOLD, 0) == "arrows"
    assert (
        fetch_supply(FETCH_POTION_THRESHOLD, FETCH_ARROW_THRESHOLD - 1)
        == "arrows"
    )
    # Well stocked on both: the pup brings nothing.
    assert (
        fetch_supply(FETCH_POTION_THRESHOLD, FETCH_ARROW_THRESHOLD)
        is None
    )
    assert fetch_supply(9, 99) is None


def test_pup_glyph_is_distinct():
    from pathlib import Path

    from aetherfall.sprites import _ITEM_GLYPHS

    assert PUP_GLYPH == "&"
    assert PUP_GLYPH != COMPANION_GLYPH
    assert PUP_GLYPH not in _ITEM_GLYPHS.values()
    traps = json.loads(
        (Path(__file__).parents[1] / "data" / "traps.json").read_text()
    )
    assert PUP_GLYPH not in {trap["glyph"] for trap in traps.values()}


def test_fetch_level_dict_round_trip_and_shape():
    fresh = CompanionState(position=(3, 4))
    # Untouched state keeps the pre-choice save shape exactly.
    assert companion_to_dict(fresh) == {
        "position": [3, 4], "cooldown": 0,
        "hint_level": 0, "hint_position": None,
    }
    fetched = CompanionState(position=(3, 4), fetch_level=5)
    data = companion_to_dict(fetched)
    assert data["fetch_level"] == 5
    assert companion_from_dict(data) == fetched
    for bad in (
        {"position": [1, 1], "fetch_level": -1},
        {"position": [1, 1], "fetch_level": "x"},
        {"position": [1, 1], "fetch_level": True},
    ):
        with pytest.raises(ValueError):
            companion_from_dict(bad)


def test_kind_preference_round_trip_and_corrupt_default(tmp_path):
    settings = tmp_path / "settings.json"
    assert load_companion_kind_preference(settings) == "sprite"
    assert save_companion_kind_preference("pup", settings)
    assert load_companion_kind_preference(settings) == "pup"
    settings.write_text(json.dumps({"companion_kind": "dragon"}))
    assert load_companion_kind_preference(settings) == "sprite"
    settings.write_text("not json")
    assert load_companion_kind_preference(settings) == "sprite"
    # The kind write leaves the on/off preference alone.
    assert save_companion_kind_preference("sprite", settings)
    assert json.loads(settings.read_text())["companion_kind"] == "sprite"


# -- the choice overlay ---------------------------------------------------


def test_choice_lines_offer_both_and_mark_current():
    game = open_game()
    game.open_companion_choice()
    lines = game.companion_choice_lines()
    assert lines[0].startswith("Companion — who travels with you?")
    assert lines[1].startswith("1 Aether Sprite")
    assert lines[1].endswith("(current)")
    assert lines[2].startswith("2 Moss Pup")
    assert "(current)" not in lines[2]
    assert lines[3].startswith("3 Travel alone")
    assert lines[4].startswith("Esc:")
    pup = open_game(companion_kind="pup")
    pup_lines = pup.companion_choice_lines()
    assert "(current)" in pup_lines[2]
    assert "(current)" not in pup_lines[1]
    alone = open_game(companion=False)
    alone_lines = alone.companion_choice_lines()
    assert "(current)" in alone_lines[3]


def test_choose_pup_by_key_and_choose_sprite_back():
    game = open_game()
    game.open_companion_choice()
    game = handle_key(pygame.K_2, game)
    assert game.overlay is None
    assert game.companion_kind == "pup"
    assert game.companion_enabled is True
    assert game.companion_name == "Moss Pup"
    assert any("The Moss Pup joins you" in line for line in game.log)
    # Summoned beside the hero at once.
    assert manhattan(game.companion.position, game.player.position) <= 1
    game.open_companion_choice()
    game = handle_key(pygame.K_1, game)
    assert game.companion_kind == "sprite"
    assert game.companion_name == "Aether Sprite"
    assert any("The Aether Sprite joins you" in line for line in game.log)


def test_choose_none_declines_both():
    game = open_game(companion_kind="pup")
    game.open_companion_choice()
    game = handle_key(pygame.K_3, game)
    assert game.overlay is None
    assert game.companion_enabled is False
    assert any("You travel alone" in line for line in game.log)
    # Dismissed means dismissed: no fetch, however low stocks get.
    game.inventory = {"health_potion": 0, "arrows": 0}
    stage_finished_fight(game)
    game.wait()
    assert game.consumable_count("health_potion") == 0


def test_esc_keeps_current_companion():
    game = open_game(companion_kind="pup")
    game.open_companion_choice()
    game = handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.companion_kind == "pup"
    assert game.companion_enabled is True


def test_other_keys_wait_while_choice_is_open():
    game = open_game()
    game.open_companion_choice()
    hero = game.player.position
    turns = game.turn_count
    game = handle_key(pygame.K_LEFT, game)
    assert game.overlay == "companion"
    assert game.player.position == hero
    assert game.turn_count == turns
    # Overlay keys cannot switch away from the pending choice.
    assert game.toggle_overlay("inventory") == "companion"
    assert game.overlay == "companion"


def test_choose_companion_needs_the_overlay_open():
    game = open_game()
    assert game.choose_companion("pup") is False
    assert game.companion_kind == "sprite"


def test_settings_screen_companion_key_opens_choice():
    game = open_game()
    game.toggle_overlay("settings")
    assert game.overlay == "settings"
    game = handle_key(pygame.K_END, game)
    assert game.overlay == "companion"
    game = handle_key(pygame.K_2, game)
    assert game.companion_kind == "pup"


def test_choice_is_persisted_like_the_toggle(tmp_path):
    settings = tmp_path / "settings.json"
    game = open_game(palette_path=settings)
    game.open_companion_choice()
    assert game.choose_companion("pup") is True
    assert load_companion_preference(settings) is True
    assert load_companion_kind_preference(settings) == "pup"
    game.open_companion_choice()
    assert game.choose_companion(None) is True
    assert load_companion_preference(settings) is False
    # The kind survives dismissal: re-summoning brings the pup.
    assert load_companion_kind_preference(settings) == "pup"
    assert game.toggle_companion() is True
    assert game.companion_kind == "pup"


def test_exactly_one_companion_at_a_time():
    game = open_game()
    game.open_companion_choice()
    game.choose_companion("pup")
    first = game.companion
    game.open_companion_choice()
    game.choose_companion("sprite")
    # Same single state object, same single tile: the sprite
    # replaced the pup; nothing doubled up.
    assert game.companion is first
    assert game.companion_kind == "sprite"


# -- the moss pup in play -------------------------------------------------


def test_pup_fetches_potion_after_a_fight_when_low():
    game = pup_game(potions=FETCH_POTION_THRESHOLD - 1, arrows=99)
    stage_finished_fight(game)
    game.wait()
    assert game.consumable_count("health_potion") == FETCH_POTION_THRESHOLD
    assert game.companion.fetch_level == game.level
    assert game.companion.cooldown == ZAP_COOLDOWN
    assert any(
        "Moss Pup bounds off and returns with a Health Potion" in line
        for line in game.log
    )


def test_pup_fetches_arrows_when_potions_are_stocked():
    game = pup_game(potions=FETCH_POTION_THRESHOLD, arrows=2)
    stage_finished_fight(game)
    game.wait()
    assert game.inventory["arrows"] == 2 + FETCH_ARROW_BUNDLE
    assert any("returns with 6 arrows" in line for line in game.log)


def test_pup_bring_nothing_when_well_stocked_and_stays_ready():
    game = pup_game(
        potions=FETCH_POTION_THRESHOLD, arrows=FETCH_ARROW_THRESHOLD
    )
    stage_finished_fight(game)
    game.wait()
    assert game.consumable_count("health_potion") == FETCH_POTION_THRESHOLD
    assert game.inventory["arrows"] == FETCH_ARROW_THRESHOLD
    assert game.companion.fetch_level == 0
    assert game.companion.cooldown == 0  # still ready for a real need
    # The moment stocks drop, the fetch lands.
    game.inventory["health_potion"] = 0
    game.wait()
    assert game.consumable_count("health_potion") == 1


def test_pup_fetches_once_per_floor():
    game = pup_game(potions=0, arrows=0)
    stage_finished_fight(game)
    game.wait()
    assert game.consumable_count("health_potion") == 1
    game.inventory["health_potion"] = 0
    for _ in range(ZAP_COOLDOWN + 1):
        game.wait()
    assert game.consumable_count("health_potion") == 0  # no second fetch
    # A new floor (new level number, new fight) may fetch again.
    game.level += 1
    game._counted_kills = {12345}
    game.wait()
    assert game.consumable_count("health_potion") == 1


def test_pup_waits_for_the_fight_to_end():
    game = pup_game(potions=0, arrows=0)
    stage_finished_fight(game)
    game.enemies = [enemy((10, 12), hp=10)]  # a foe is still up
    game.wait()
    assert game.consumable_count("health_potion") == 0
    game.enemies = []
    game.wait()
    assert game.consumable_count("health_potion") == 1


def test_pup_no_fetch_before_any_fight():
    game = pup_game(potions=0, arrows=0)
    game.wait()
    assert game.consumable_count("health_potion") == 0
    assert game.companion.fetch_level == 0


def test_pup_never_attacks_and_follows_like_the_sprite():
    game = pup_game(potions=9, arrows=99)
    foe = enemy((10, 12), hp=10)
    game.enemies = [foe]
    for _ in range(ZAP_COOLDOWN + 2):
        game.wait()
    assert foe.hp == 10  # no zap, ever
    assert not any("zaps" in line for line in game.log)
    # Following is shared: a pup left behind steps closer.
    game.enemies = []
    game.companion.position = (10, 5)
    before = manhattan(game.companion.position, game.player.position)
    game.wait()
    after = manhattan(game.companion.position, game.player.position)
    assert after == before - 1


def test_pup_toggle_messages_name_the_pup(tmp_path):
    game = open_game(companion_kind="pup", palette_path=tmp_path / "s.json")
    assert game.toggle_companion() is False
    assert any("Moss Pup companion: off" in line for line in game.log)
    assert game.toggle_companion() is True
    assert any("Moss Pup companion: on" in line for line in game.log)


# -- saves ------------------------------------------------------------------


def test_save_round_trip_keeps_kind_and_fetch_mark():
    game = pup_game(potions=1, arrows=1)
    game.companion.fetch_level = 4
    data = game.to_save_data()
    assert data["companion_kind"] == "pup"
    assert data["companion"]["fetch_level"] == 4
    loaded = Game.from_save_data(data)
    assert loaded.companion_kind == "pup"
    assert loaded.companion.fetch_level == 4


def test_old_save_without_kind_loads_as_sprite():
    game = Game(seed=42)
    data = game.to_save_data()
    del data["companion_kind"]
    loaded = Game.from_save_data(data)
    assert loaded.companion_kind == "sprite"
    assert loaded.companion_enabled is True


def test_corrupt_kind_is_a_corrupt_save():
    game = Game(seed=42)
    data = game.to_save_data()
    data["companion_kind"] = "dragon"
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_sprite_save_keeps_the_old_companion_shape():
    game = Game(seed=42)
    data = game.to_save_data()
    assert data["companion_kind"] == "sprite"
    assert "fetch_level" not in data["companion"]


# -- i18n ---------------------------------------------------------------------


def test_companion_choice_strings_exist_in_all_languages():
    keys = (
        "companion_choice_title", "companion_choice_sprite",
        "companion_choice_pup", "companion_choice_none",
        "companion_choice_current", "companion_choice_keep",
        "companion_chose_sprite", "companion_chose_pup",
        "companion_chose_none", "pup_fetch_potion",
    )
    for key in keys:
        for lang in ("en", "pt", "es"):
            text = translate(lang, key)
            assert text != key  # a real string, not the fallback
        assert translate("pt", key) != translate("en", key)
        assert translate("es", key) != translate("en", key)
    assert "{count}" in translate("en", "pup_fetch_arrows")
    assert "6 flechas" in translate("es", "pup_fetch_arrows", count=6)
    assert "Cachorro de Musgo" in translate("es", "companion_choice_pup")
    assert "Filhote de Musgo" in translate("pt", "companion_choice_pup")


def test_choice_lines_render_in_spanish():
    game = Game(seed=42, lang="es")
    lines = game.companion_choice_lines()
    assert any("Cachorro de Musgo" in line for line in lines)
    assert any("Viajar solo" in line for line in lines)


# -- drawing ------------------------------------------------------------------


def test_draw_pup_direct_both_modes_palettes():
    pygame.font.init()
    screen = pygame.Surface((96, 96))
    font = pygame.font.SysFont(None, 20)
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high-contrast"):
            screen.fill((0, 0, 0))
            draw_pup(
                screen, (1, 1), font, tile=TILE_SIZE, mode=mode,
                palette=palette, now_ms=400,
            )
            colors = {
                screen.get_at((x, y))[:3]
                for x in range(96) for y in range(96)
            }
            assert semantic_color(palette, "companion_pup") in colors


def _frame(game):
    if not pygame.get_init():
        pygame.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((1056, 848))
    pygame.font.init()
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    draw(screen, game, pygame.font.SysFont(None, 20), now_ms=5_000)
    return pygame.image.tobytes(screen, "RGB")


def test_drawn_frame_differs_between_companions():
    sprite = Game(seed=42)
    pup = Game(seed=42, companion_kind="pup")
    assert _frame(sprite) != _frame(pup)
    # And the pup's inventory line names it, not the sprite.
    assert any(
        "Moss pup (&)" in line for line in pup.inventory_lines()
    )
    assert any(
        "Aether sprite (@)" in line for line in sprite.inventory_lines()
    )
