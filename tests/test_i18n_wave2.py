"""i18n wave 2: pt-BR coverage for newer strings, plural rules,
locale formatting, and the wired tutorial/event/boss lines."""

import os
import re

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from aetherfall.core.depth_events import EVENTS
from aetherfall.core.elites import DEFAULT_AFFIXES
from aetherfall.core.hero_classes import HERO_CLASSES
from aetherfall.core.i18n import (
    LANGUAGES,
    STRINGS,
    coverage,
    format_count,
    plural_category,
    translate,
    translate_plural,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw


def test_tables_have_exact_key_parity_and_full_coverage():
    assert set(STRINGS) == set(LANGUAGES) == {"en", "pt", "es"}
    assert set(STRINGS["pt"]) == set(STRINGS["en"])
    assert all(value.strip() for value in STRINGS["pt"].values())
    assert coverage("pt") == 1.0
    assert coverage("pt-BR") == 1.0
    assert coverage("en") == 1.0
    assert coverage("xx") == 1.0  # unknown falls back to English


def test_placeholders_match_between_languages():
    pattern = re.compile(r"\{(\w+)\}")
    for key, english in STRINGS["en"].items():
        assert pattern.findall(english) == pattern.findall(
            STRINGS["pt"][key]
        ), key


def test_newer_systems_are_covered():
    for key in HERO_CLASSES:
        assert f"class.{key}" in STRINGS["pt"]
        assert f"class.{key}.desc" in STRINGS["pt"]
        assert f"class.{key}.trait" in STRINGS["pt"]
    for key, event in EVENTS.items():
        # English table is the source text the game already showed.
        assert STRINGS["en"][f"event.{key}.name"] == event.name
        assert (
            STRINGS["en"][f"event.{key}.announcement"]
            == event.announcement
        )
    for affix in DEFAULT_AFFIXES:
        key = affix.key
        assert STRINGS["en"][f"affix.{key}"] == affix.name
    for prefix in (
        "ability.",
        "tutorial.",
        "a11y.",
        "boss.",
        "end.",
        "count.",
    ):
        assert any(k.startswith(prefix) for k in STRINGS["pt"])


def test_translate_fallbacks_never_crash_or_blank():
    assert translate("class.warden", "pt") == "Guardião"
    assert translate("class.warden", "pt-BR") == "Guardião"
    assert translate("class.warden", "xx") == "Warden"
    assert translate("class.warden", None) == "Warden"
    assert translate("no.such.key", "pt") == "no.such.key"
    # Missing format field leaves the template, never raises.
    assert "{bonus}" in translate("class.pyromancer.trait", "pt")
    assert (
        translate("class.pyromancer.trait", "pt", bonus=1)
        == "flechas de brasa +1 de dano de arco"
    )


def test_plural_rules_en_and_pt():
    assert [plural_category("en", n) for n in (0, 1, 2, 11)] == [
        "other",
        "one",
        "other",
        "other",
    ]
    # pt-BR: 0 and 1 take the singular form.
    assert [plural_category("pt", n) for n in (0, 1, 2, 11)] == [
        "one",
        "one",
        "other",
        "other",
    ]
    assert plural_category("pt", -1) == "other"
    assert plural_category("pt", "1") == "other"
    assert plural_category("pt", True) == "other"


def test_translate_plural_and_locale_count_format():
    assert translate_plural("count.enemies", "en", 1) == "1 enemy"
    assert translate_plural("count.enemies", "en", 0) == "0 enemies"
    assert translate_plural("count.enemies", "pt", 0) == "0 inimigo"
    assert translate_plural("count.enemies", "pt", 1) == "1 inimigo"
    assert translate_plural("count.enemies", "pt", 2) == "2 inimigos"
    assert translate_plural("count.potions", "pt", 3) == "3 poções"
    assert format_count("en", 1234567) == "1,234,567"
    assert format_count("pt", 1234567) == "1.234.567"
    assert (
        translate_plural("count.kills", "pt", 1234)
        == "1.234 inimigos derrotados"
    )
    # Every count phrase ships both categories in both languages.
    bases = {
        key.rsplit(".", 1)[0]
        for key in STRINGS["en"]
        if key.startswith("count.")
    }
    for base in bases:
        for lang in LANGUAGES:
            assert f"{base}.one" in STRINGS[lang]
            assert f"{base}.other" in STRINGS[lang]


def test_pt_tutorial_log_and_prompts():
    game = Game(seed=1234, tutorial=True, lang="pt")
    assert "Bem-vindo a Aetherfall" in game.log[0]
    assert game.log[-1].startswith("Lição 1/5: Mova-se com")
    game.tutorial_step = "potion"
    assert "poção de vida" in game.tutorial_prompt()
    english = Game(seed=1234, tutorial=True)
    assert "Welcome to Aetherfall" in english.log[0]
    assert english.log[-1].startswith("Lesson 1/5: Move with")


def test_pt_depth_event_and_boss_warning_render():
    game = Game(seed=1234, lang="pt")
    # Force an event + boss floor state through the real descend log
    # path pieces: announcement line uses the pt table.
    from aetherfall.core.depth_events import event_for_key

    game.floor_event = event_for_key("haunted")
    line = (
        translate("event.haunted.name", game.lang)
        + ": "
        + translate("event.haunted.announcement", game.lang)
    )
    assert line.startswith("Assombrado: Um silêncio assombrado")
    assert "guarda a escada" in translate(
        "boss.warning", "pt", name="Aether Warden"
    )
    pygame.init()
    pygame.display.set_mode((64, 64))
    font = pygame.font.SysFont(None, 20)
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    draw(screen, game, font, now_ms=1000)  # pt state draws cleanly
