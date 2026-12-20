"""Lore/flavor: intro page, biome lines, boss taunts, item flavor,
death epitaphs, en/pt-BR table parity, and the lore off switch."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.biomes import BIOMES
from aetherfall.core.lore import (
    LORE,
    biome_lore,
    boss_taunt,
    epitaph,
    intro_lines,
    item_flavor,
    lore_keys,
    lore_text,
    normalize_language,
)
from aetherfall.core.palette import (
    load_language_preference,
    load_lore_preference,
    save_language_preference,
    save_lore_preference,
    save_palette_preference,
)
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
    load_item_templates,
    overlay_panel_rect,
    parse_cli_args,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )


# -- the table ---------------------------------------------------------


def test_table_parity_and_coverage():
    assert set(LORE["en"]) == set(LORE["pt"])
    assert lore_keys() == tuple(sorted(LORE["en"]))
    for biome in BIOMES:
        for variant in (1, 2):
            assert lore_text(f"biome.{biome.key}.{variant}")
            assert lore_text(f"biome.{biome.key}.{variant}", "pt")
    bosses = [
        key
        for key, template in load_enemy_templates().items()
        if template.get("boss")
    ]
    assert bosses  # both wardens carry taunts
    for boss in bosses:
        for moment in ("arrival", "defeat"):
            assert boss_taunt(boss, moment)
            assert boss_taunt(boss, moment, "pt")
    for item in load_item_templates():
        assert item_flavor(item), item
        assert item_flavor(item, "pt"), item


def test_language_normalize_and_fallback():
    assert normalize_language("pt-BR") == "pt"
    assert normalize_language("en_US") == "en"
    assert normalize_language("fr") == "en"
    assert normalize_language(None) == "en"
    assert lore_text("intro.title", "xx") == lore_text("intro.title")
    assert lore_text("no.such.key", "pt") == ""
    assert item_flavor("modded_thing") == ""
    assert biome_lore("modded_biome", 3) == ""
    assert boss_taunt("aether_warden", "idle") == ""


def test_biome_variants_rotate_and_epitaph_is_stable():
    first = biome_lore("ember_halls", 5)
    assert biome_lore("ember_halls", 6) == first
    assert biome_lore("ember_halls", 15) != first
    assert biome_lore("ember_halls", 25) == first
    assert epitaph(1234, 3, 9) == epitaph(1234, 3, 9)
    seen = {epitaph(seed, 1, 0) for seed in range(40)}
    assert len(seen) > 4  # the table actually rotates
    assert intro_lines("pt")[0] != intro_lines("en")[0]


# -- intro page --------------------------------------------------------


def test_intro_opens_from_front_end_and_any_key_skips():
    game = Game(seed=1234, choosing_difficulty=True, show_intro=True)
    assert game.overlay == "lore"
    assert game.overlay_lines()[0].startswith("Aetherfall")
    handle_key(pygame.K_x, game)  # any key skips, menu stays open
    assert game.overlay is None and game.choosing_difficulty
    assert game.turn_count == 0
    # Direct construction (tests/tools) never auto-opens it.
    assert Game(seed=1, choosing_difficulty=True).overlay is None
    # Lore off: no intro even when the front end asks.
    off = Game(seed=1, choosing_difficulty=True, show_intro=True, lore=False)
    assert off.overlay is None


def test_lore_overlay_f7_menu_and_game_free_and_remappable():
    assert DEFAULT_KEYBINDINGS["lore"] == (pygame.K_F7,)
    game = Game(seed=42, choosing_difficulty=True)
    handle_key(pygame.K_F7, game)
    assert game.overlay == "lore" and game.choosing_difficulty
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    handle_key(pygame.K_2, game)
    handle_key(pygame.K_F7, game)
    assert game.overlay == "lore" and game.turn_count == 0
    handle_key(pygame.K_a, game)  # any key closes, no turn spent
    assert game.overlay is None and game.turn_count == 0
    bindings, errors = apply_keybinding_overrides({"lore": "j"})
    assert errors == []
    remapped = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_j, remapped)
    assert remapped.overlay == "lore"


def test_lore_lines_fit_both_sizes_and_languages():
    for lang in ("en", "pt"):
        for large in (False, True):
            game = Game(seed=3, lang=lang, large_text=large)
            game.inventory = {key: 2 for key in load_item_templates()}
            game.level = 5
            game._generate_level()  # boss floor: taunt included
            lines = game.lore_lines()
            (_left, top, width, height), _ = overlay_panel_rect(
                lines, large_text=large
            )
            font = pygame.font.SysFont(
                None, 24 if large else 20, bold=large
            )
            assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
            for line in lines:
                assert font.size(line)[0] <= width - 48, line


# -- in-world hooks ----------------------------------------------------


def descend_to(game, level):
    while game.level < level:
        boss = game.living_boss()
        if boss is not None:
            boss.hp = 0
        game.player.position = game.stairs
        game.descend()


def test_descend_logs_biome_lore_and_boss_taunt():
    game = Game(seed=1234)
    descend_to(game, 3)
    assert biome_lore(game.biome.key, 3) in game.log
    descend_to(game, 5)
    boss = game.living_boss()
    assert boss is not None
    assert boss_taunt(boss.key, "arrival") in game.log


def test_boss_defeat_taunt_and_lore_off_silence():
    game = Game(seed=1234)
    descend_to(game, 5)
    boss = game.living_boss()
    boss.hp = 0
    game._check_boss_defeat()
    assert boss_taunt(boss.key, "defeat") in game.log

    quiet = Game(seed=1234, lore=False)
    descend_to(quiet, 5)
    assert biome_lore(quiet.biome.key, 5) not in quiet.log
    boss = quiet.living_boss()
    assert boss_taunt(boss.key, "arrival") not in quiet.log
    boss.hp = 0
    quiet._check_boss_defeat()
    assert boss_taunt(boss.key, "defeat") not in quiet.log


def test_pickup_quotes_item_flavor():
    game = Game(seed=42)
    item = next(i for i in game.items if i.kind == "potion")
    game.player.position = item.position
    game._pick_up_items()
    assert item_flavor(item.key) in game.log[-1]
    quiet = Game(seed=42, lore=False)
    item = next(i for i in quiet.items if i.kind == "potion")
    quiet.player.position = item.position
    quiet._pick_up_items()
    assert item_flavor(item.key) not in quiet.log[-1]


def test_death_epitaph_in_log_and_banner():
    game = Game(seed=1234)
    game.level = 4
    game.enemies_defeated = 9
    game.player.hp = 0
    game._announce_death()
    text = epitaph(1234, 4, 9)
    assert text and text in game.log[-3]
    assert game.log[-1] == game.share_summary_line()
    banner = game.death_banner_lines()
    assert len(banner) == 3 and text in banner[2]
    font = pygame.font.SysFont(None, 24, bold=True)
    for line in banner:
        assert font.size(line)[0] < GRID_WIDTH * TILE_SIZE - 80
    quiet = Game(seed=1234, lore=False)
    quiet.player.hp = 0
    quiet._announce_death()
    assert quiet.death_epitaph() == ""
    assert "try again" in quiet.death_banner_lines()[2]


def test_lore_never_changes_generation():
    on = Game(seed=99, lore=True, lang="pt")
    off = Game(seed=99, lore=False)
    assert on.grid == off.grid
    assert [e.position for e in on.enemies] == [
        e.position for e in off.enemies
    ]
    assert [(i.key, i.position) for i in on.items] == [
        (i.key, i.position) for i in off.items
    ]


# -- preference / CLI --------------------------------------------------


def test_lore_and_language_preferences(tmp_path):
    path = tmp_path / "settings.json"
    assert load_lore_preference(path) is True
    assert load_language_preference(path) == "en"
    save_palette_preference("colorblind", path)
    assert save_lore_preference(False, path)
    assert save_language_preference("pt-BR", path)
    assert load_lore_preference(path) is False
    assert load_language_preference(path) == "pt"
    data = json.loads(path.read_text())
    assert data["palette"] == "colorblind"  # shared file preserved
    path.write_text("{corrupt")
    assert load_lore_preference(path) is True
    assert load_language_preference(path) == "en"


def test_toggle_lore_persists_and_cli():
    game = Game(seed=1)
    assert game.toggle_lore() is False
    assert game.toggle_lore() is True
    assert parse_cli_args([]).lore is None
    assert parse_cli_args(["--no-lore"]).lore is False
    assert parse_cli_args(["--lore"]).lore is True
    assert parse_cli_args(["--lang", "pt"]).lang == "pt"
    assert "F7 lore" in "\n".join(Game(seed=1).help_lines())
    menu = Game(seed=1, choosing_difficulty=True)
    assert "F7 lore" in "\n".join(menu.difficulty_menu_lines())


def test_draw_lore_overlay_both_renderers():
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for renderer in ("sprites", "shapes"):
        for large in (False, True):
            game = Game(
                seed=1234, large_text=large, lang="pt",
                choosing_difficulty=True, show_intro=True,
            )
            draw(screen, game, font, renderer=renderer)


def test_loaded_game_gets_lore_defaults():
    # from_save_data bypasses __init__; lore/lang are preferences
    # with defaults there, reattached by handle_key on load.
    game = Game(seed=7, lore=False, lang="pt")
    loaded = Game.from_save_data(game.to_save_data())
    assert loaded.lore is True and loaded.lang == "en"
    assert loaded.death_epitaph()  # never AttributeError after load
