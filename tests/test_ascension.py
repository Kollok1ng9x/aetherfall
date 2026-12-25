"""Ascension tiers: stacking modifiers, unlocks, per-tier records."""

import json

import pygame
import pytest

from aetherfall.core.ascension import (
    MAX_ASCENSION,
    ascension_label,
    ascension_modifiers,
    ascension_stack_text,
    effective_settings,
    normalize_ascension,
    unlocked_ascension,
)
from aetherfall.core.difficulty import difficulty_settings
from aetherfall.core.records import (
    BestRecord,
    load_ascension_records,
    load_records,
    update_record,
)
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, handle_key, parse_cli_args


def test_tier_zero_is_classic():
    assert effective_settings("normal", 0) == difficulty_settings("normal")
    assert ascension_modifiers(0).enemy_hp_flat == 0
    assert ascension_label(0) == "Ascension 0"
    assert "no ascension" in ascension_stack_text(0)


def test_modifiers_stack():
    mods = ascension_modifiers(MAX_ASCENSION)
    assert mods.enemy_hp_flat == 2
    assert mods.descend_heal_delta == -1
    assert mods.healing_potions_delta == -1
    assert mods.elite_chance_bonus == pytest.approx(0.08)
    assert mods.enemy_attack_flat == 1
    assert mods.boss_attack_flat == 1
    assert mods.boss_hp_fraction == pytest.approx(0.20)
    # Each tier adds exactly its own rung.
    assert ascension_modifiers(1).elite_chance_bonus == 0
    assert ascension_modifiers(2).enemy_attack_flat == 0
    text = ascension_stack_text(3)
    assert "+2 HP" in text and "Elite" in text
    assert "Heavy" not in text


def test_effective_settings_floors():
    hard5 = effective_settings("hard", 5)
    assert hard5.enemy_hp_base == difficulty_settings("hard").enemy_hp_base + 2
    assert hard5.descend_heal == 1  # 2 - 1
    assert hard5.healing_potions == 1  # floored, never zero
    assert hard5.extra_spawn_level == 1  # floored
    story2 = effective_settings("story", 2)
    assert story2.healing_potions == 2
    assert story2.descend_heal == 7


def test_normalize_and_unlocks():
    assert normalize_ascension(99) == MAX_ASCENSION
    assert normalize_ascension(-1) == 0
    assert normalize_ascension("3") == 0
    assert normalize_ascension(True) == 0
    assert unlocked_ascension(0) == 0
    assert unlocked_ascension(4) == 0
    assert unlocked_ascension(5) == 1
    assert unlocked_ascension(14) == 2
    assert unlocked_ascension(15) == 3
    assert unlocked_ascension(99) == MAX_ASCENSION


def test_same_seed_same_dungeon_harder_enemies():
    classic = Game(seed=1234)
    ascended = Game(seed=1234, ascension=4)
    assert classic.grid == ascended.grid
    assert [e.position for e in classic.enemies] == [
        e.position for e in ascended.enemies
    ]
    assert [e.key for e in classic.enemies] == [
        e.key for e in ascended.enemies
    ]
    for plain, hard in zip(classic.enemies, ascended.enemies):
        if plain.is_elite or hard.is_elite:
            continue
        assert hard.max_hp == plain.max_hp + 2
        assert hard.attack == plain.attack + 1
    # Tier 5 pulls extra spawns a level earlier, so floor 1 on
    # Normal gains foes (layout itself is still identical).
    tier5 = Game(seed=1234, ascension=5)
    assert tier5.grid == classic.grid
    assert len(tier5.enemies) > len(classic.enemies)


def test_boss_hp_fraction():
    classic = Game(seed=7)
    classic.level = 5
    classic._generate_level()
    ascended = Game(seed=7, ascension=5)
    ascended.level = 5
    ascended._generate_level()
    plain = classic.boss_enemy()
    hard = ascended.boss_enemy()
    assert plain is not None and hard is not None
    assert hard.max_hp == plain.max_hp + round(plain.max_hp * 0.20)
    assert hard.attack == plain.attack + 1


def test_menu_cycle_respects_unlocks(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=1, choosing_difficulty=True, records_path=path)
    assert game.unlocked_ascension == 0
    assert not game.cycle_ascension(1)  # locked
    game = handle_key(pygame.K_EQUALS, game)
    assert game.ascension == 0
    update_record(path, "normal", depth=10, kills=5)
    game = Game(seed=1, choosing_difficulty=True, records_path=path)
    assert game.unlocked_ascension == 2
    game = handle_key(pygame.K_EQUALS, game)
    game = handle_key(pygame.K_EQUALS, game)
    assert game.ascension == 2
    game = handle_key(pygame.K_EQUALS, game)
    assert game.ascension == 2  # tier 3 still locked
    game = handle_key(pygame.K_MINUS, game)
    assert game.ascension == 1
    menu = "\n".join(game.difficulty_menu_lines())
    assert "Ascension 1" in menu
    assert "unlocks at best depth 15" in menu
    # Mid-run cycling is refused.
    game.choose_difficulty("normal")
    assert not game.cycle_ascension(1)
    assert game.ascension == 1


def test_per_tier_records(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=12, kills=30)
    update = update_record(
        path, "normal", depth=6, kills=10, ascension=3
    )
    assert update.is_new_ascension_best
    assert not update.is_new_best  # overall best untouched
    assert load_records(path)["normal"].depth == 12
    assert load_ascension_records(path)["normal"][3].depth == 6
    # A weaker tier run does not replace the tier best.
    update = update_record(
        path, "normal", depth=5, kills=99, ascension=3
    )
    assert not update.is_new_ascension_best
    # Tier bests survive later overall/class writes.
    update_record(path, "normal", depth=13, kills=1, hero_class="warden")
    assert load_ascension_records(path)["normal"][3].depth == 6
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["ascension_records"]["normal"]["3"]["depth"] == 6


def test_records_file_without_tiers_is_old_format(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=4, kills=9)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "ascension_records" not in data
    assert load_ascension_records(path) == {}


def test_corrupt_tier_entries_skipped(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(
        json.dumps(
            {
                "format": "aetherfall-records",
                "version": 1,
                "records": {},
                "ascension_records": {
                    "normal": {
                        "2": {"depth": 7, "kills": 3},
                        "9": {"depth": 7, "kills": 3},
                        "x": {"depth": 7, "kills": 3},
                        "3": {"depth": "deep"},
                    },
                    "bogus": {"1": {"depth": 7, "kills": 3}},
                },
            }
        ),
        encoding="utf-8",
    )
    assert load_ascension_records(path) == {
        "normal": {2: BestRecord(depth=7, kills=3)}
    }


def test_save_roundtrip_old_and_corrupt():
    game = Game(seed=42, ascension=4)
    data = game.to_save_data()
    assert data["ascension"] == 4
    loaded = Game.from_save_data(data)
    assert loaded.ascension == 4
    old = dict(data)
    del old["ascension"]
    assert Game.from_save_data(old).ascension == 0
    for bad in (6, -1, "3", True):
        corrupt = dict(data, ascension=bad)
        with pytest.raises(SaveError):
            Game.from_save_data(corrupt)


def test_death_records_tier_and_share_line(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=42, ascension=2, records_path=path)
    assert " A2 |" in game.share_summary_line()
    game.player.hp = 0
    game._announce_death()
    assert load_ascension_records(path)["normal"][2].depth == game.level
    assert "Normal A2" in game.run_summary()


def test_cli_flag():
    assert parse_cli_args([]).ascension == 0
    assert parse_cli_args(["--ascension", "3"]).ascension == 3
    with pytest.raises(SystemExit):
        parse_cli_args(["--ascension", "9"])


def test_help_and_records_lines():
    game = Game(seed=42, ascension=3)
    help_text = "\n".join(game.help_lines())
    assert "Ascension 3" in help_text
    game.ascension_records = {"normal": {3: BestRecord(depth=9, kills=4)}}
    records_text = "\n".join(game.records_lines())
    assert "Ascension bests:" in records_text
    assert "Normal A3: best: depth 9" in records_text


def test_menu_and_help_fit_at_max_tier():
    pygame.init()
    for large in (False, True):
        game = Game(
            seed=1234, choosing_difficulty=True,
            large_text=large, ascension=MAX_ASCENSION,
        )
        font = pygame.font.SysFont(None, 24 if large else 20, bold=large)
        from aetherfall.core.menu import text_max_width, wrap_line

        for line in game.difficulty_menu_lines():
            for row in wrap_line(
                line, text_max_width(large), lambda t, f=font: f.size(t)[0]
            ):
                assert font.size(row)[0] <= text_max_width(large), row
