"""Spanish (es) lore table + en/pt/es language cycling.

The branch put cycling on F8; in merged main F8 is the music
toggle, so the remappable ``language`` action defaults to
CapsLock instead.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.biomes import BIOMES
from aetherfall.core.lore import (
    LANGUAGE_NAMES,
    LANGUAGES,
    LORE,
    biome_lore,
    boss_taunt,
    epitaph,
    intro_lines,
    item_flavor,
    lore_text,
    next_language,
    normalize_language,
)
from aetherfall.core.palette import (
    load_language_preference,
    save_language_preference,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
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
    parse_cli_args,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )


def test_spanish_table_parity_and_coverage():
    assert LANGUAGES == ("en", "pt", "es")
    assert set(LORE["es"]) == set(LORE["en"]) == set(LORE["pt"])
    assert all(value.strip() for value in LORE["es"].values())
    # Placeholders survive translation.
    assert "{count}" in LORE["es"]["ui.more"]
    for biome in BIOMES:
        for variant in (1, 2):
            assert biome_lore(biome.key, variant, "es")
    bosses = [
        key
        for key, template in load_enemy_templates().items()
        if template.get("boss")
    ]
    assert bosses
    for boss in bosses:
        for moment in ("arrival", "defeat"):
            assert boss_taunt(boss, moment, "es")
    for item in load_item_templates():
        assert item_flavor(item, "es"), item
    assert intro_lines("es")[0] == "Aetherfall — el descenso"
    assert epitaph(1234, 3, 9, "es")
    # Spanish is a real translation, not the English table copied.
    differing = sum(
        1 for key in LORE["en"] if LORE["es"][key] != LORE["en"][key]
    )
    assert differing >= 50


def test_normalize_and_cycle():
    assert normalize_language("es") == "es"
    assert normalize_language("es-ES") == "es"
    assert normalize_language("ES_mx") == "es"
    assert normalize_language("fr") == "en"
    assert next_language("en") == "pt"
    assert next_language("pt") == "es"
    assert next_language("es") == "en"
    assert next_language("junk") == "pt"  # junk normalizes to en first
    assert LANGUAGE_NAMES["es"] == "Español"
    assert lore_text("intro.title", "es-MX") == LORE["es"]["intro.title"]


def test_cycle_language_free_action_and_persistence(tmp_path):
    settings = tmp_path / "settings.json"
    game = Game(seed=1234, palette_path=settings)
    turns = game.turn_count
    assert game.lang == "en"
    assert game.cycle_language() == "pt"
    assert game.cycle_language() == "es"
    assert game.language_label == "Español"
    assert load_language_preference(settings) == "es"
    assert game.cycle_language() == "en"
    assert game.turn_count == turns  # never spends a turn
    # Saved preference round-trips through the settings file.
    assert save_language_preference("es", settings)
    assert load_language_preference(settings) == "es"


def test_capslock_cycles_on_menu_seed_entry_and_in_game(tmp_path):
    settings = tmp_path / "settings.json"
    assert DEFAULT_KEYBINDINGS["language"] == (pygame.K_CAPSLOCK,)
    game = Game(
        seed=1234, choosing_difficulty=True, palette_path=settings
    )
    handle_key(pygame.K_CAPSLOCK, game)
    assert game.lang == "pt" and game.choosing_difficulty
    game.entering_seed = True
    handle_key(pygame.K_CAPSLOCK, game)
    assert game.lang == "es" and game.entering_seed
    game.entering_seed = False
    game.choose_difficulty("normal")
    turns = game.turn_count
    handle_key(pygame.K_CAPSLOCK, game)
    assert game.lang == "en"
    assert game.turn_count == turns


def test_spanish_lore_overlay_and_cli(tmp_path):
    game = Game(seed=1234, lang="es", palette_path=tmp_path / "s.json")
    game.toggle_overlay("lore")
    lines = game.overlay_lines()
    assert lines[0] == "Aetherfall — el descenso"
    assert any("Aquí" in line for line in lines)
    surface = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    draw(surface, game, pygame.font.SysFont(None, 20))  # Spanish overlay draws cleanly
    args = parse_cli_args(["--lang", "es"])
    assert args.lang == "es"
    with pytest.raises(SystemExit):
        parse_cli_args(["--lang", "fr"])


def test_language_never_changes_generation():
    english = Game(seed=777, lang="en")
    spanish = Game(seed=777, lang="es")
    assert english.grid == spanish.grid
    assert [e.position for e in english.enemies] == [
        e.position for e in spanish.enemies
    ]
    spanish.cycle_language()
    assert spanish.grid == english.grid
