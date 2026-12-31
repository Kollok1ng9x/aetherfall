"""Ascension tiers: stacking modifiers, unlocks, per-tier records."""

import json

import pygame
import pytest

from aetherfall.core.ascension import (
    MAX_ASCENSION,
    MIN_VISION_RADIUS,
    ascension_label,
    ascension_merchant_price,
    ascension_modifiers,
    ascension_potion_heal,
    ascension_short_text,
    ascension_stack_text,
    ascension_vision_radius,
    effective_settings,
    next_unlock_text,
    normalize_ascension,
    unlocked_ascension,
)
from aetherfall.core.cursed_floors import curse_for_key
from aetherfall.core.depth_events import event_for_key
from aetherfall.core.difficulty import difficulty_settings
from aetherfall.core.fov import compute_fov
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
    for bad in (MAX_ASCENSION + 1, -1, "3", True):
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


# -- Tier 6: Bitter Draughts ------------------------------------------------


def test_tier_six_definition_and_stacking():
    assert ascension_label(6) == "Ascension 6 — Bitter Draughts"
    mods = ascension_modifiers(6)
    assert mods.potion_heal_fraction == pytest.approx(0.8)
    # Every lower rung still stacks underneath it.
    assert mods.enemy_hp_flat == 2
    assert mods.descend_heal_delta == -1
    assert mods.healing_potions_delta == -1
    assert mods.elite_chance_bonus == pytest.approx(0.08)
    assert mods.enemy_attack_flat == 1
    assert mods.boss_hp_fraction == pytest.approx(0.20)
    assert mods.extra_spawn_level_delta == -1
    # Tier 5 and below leave potion strength alone.
    assert ascension_modifiers(5).potion_heal_fraction == 1.0
    assert ascension_modifiers(0).potion_heal_fraction == 1.0
    text = ascension_stack_text(6)
    assert "restore 20% less" in text
    assert "Heavy Blows" not in text  # descriptions, not names
    assert "+2 HP" in text and "Elite" in text
    assert ascension_short_text(6).endswith("potions heal -20%")
    assert "potions heal" not in ascension_short_text(5)


def test_tier_six_unlock_depth():
    assert unlocked_ascension(29) == 5
    assert unlocked_ascension(30) == 6
    assert unlocked_ascension(99) == MAX_ASCENSION
    assert "Ascension 6 unlocks at best depth 30" in next_unlock_text(25)
    # Tier 7 now waits above tier 6 (see the tier-7 block below).
    assert "Ascension 7 unlocks at best depth 35" in next_unlock_text(30)


def test_ascension_potion_heal_math():
    assert ascension_potion_heal(15, 6) == 12  # 15 * 0.8
    assert ascension_potion_heal(20, 6) == 16
    assert ascension_potion_heal(15, 5) == 15
    assert ascension_potion_heal(15, 0) == 15
    assert ascension_potion_heal(999, 6) == 999  # full-heal sentinel
    assert ascension_potion_heal(1, 6) == 1  # floored, never zero


def _drink(game):
    game.enemies = []
    game.player.hp = game.player.max_hp - 20
    game.inventory = {"health_potion": 1}
    before = game.player.hp
    game.use_potion()
    return game.player.hp - before


def test_tier_six_potions_heal_less_in_play():
    assert _drink(Game(seed=42, ascension=5)) == 15
    assert _drink(Game(seed=42, ascension=6)) == 12


def test_tier_six_stacks_with_thirst_curse():
    # Seed 2 at depth 4 rolls the Thirst curse (see
    # test_cursed_floors.CURSE_SEEDS); ascension never moves the
    # layout or the curse roll, only the heal numbers.
    game = Game(seed=2, ascension=6)
    while game.level < 4:
        game.player.position = game.stairs
        game.descend()
    assert game.floor_curse is not None
    assert game.floor_curse.key == "thirst"
    # 15 HP potion: Thirst takes it to 11, tier 6 then to 8.
    assert _drink(game) == 8


def test_menu_cycle_tier_six_unlock(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=25, kills=5)
    game = Game(seed=1, choosing_difficulty=True, records_path=path)
    assert game.unlocked_ascension == 5
    for _ in range(5):
        assert game.cycle_ascension(1)
    assert game.ascension == 5
    assert not game.cycle_ascension(1)  # tier 6 locked at depth 25
    assert "Ascension 6 unlocks at best depth 30" in "\n".join(
        game.difficulty_menu_lines()
    )
    update_record(path, "normal", depth=30, kills=5)
    game = Game(seed=1, choosing_difficulty=True, records_path=path)
    assert game.unlocked_ascension == 6
    for _ in range(6):
        assert game.cycle_ascension(1)
    assert game.ascension == 6
    assert not game.cycle_ascension(1)  # already at the top
    menu = "\n".join(game.difficulty_menu_lines())
    assert "Ascension 6 — Bitter Draughts" in menu


def test_tier_six_records_roundtrip(tmp_path):
    path = tmp_path / "records.json"
    update = update_record(
        path, "normal", depth=31, kills=40, ascension=6
    )
    assert update.is_new_ascension_best
    assert load_ascension_records(path)["normal"][6].depth == 31
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["ascension_records"]["normal"]["6"]["depth"] == 31


def test_records_loader_accepts_tier_six(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(
        json.dumps(
            {
                "format": "aetherfall-records",
                "version": 1,
                "records": {},
                "ascension_records": {
                    "normal": {
                        "5": {"depth": 26, "kills": 3},
                        "6": {"depth": 31, "kills": 8},
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    assert load_ascension_records(path) == {
        "normal": {
            5: BestRecord(depth=26, kills=3),
            6: BestRecord(depth=31, kills=8),
        }
    }


def test_save_roundtrip_tier_six():
    game = Game(seed=42, ascension=6)
    data = game.to_save_data()
    assert data["ascension"] == 6
    assert Game.from_save_data(data).ascension == 6


def test_tier_six_in_summary_and_records_lines(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=42, ascension=6, records_path=path)
    assert " A6 |" in game.share_summary_line()
    game.player.hp = 0
    game._announce_death()
    assert load_ascension_records(path)["normal"][6].depth == game.level
    assert "Normal A6" in game.run_summary()
    records_text = "\n".join(game.records_lines())
    assert "Normal A6: best: depth" in records_text


def test_cli_flag_tier_six():
    assert parse_cli_args(["--ascension", "6"]).ascension == 6


# -- Tier 7: Fading Light ---------------------------------------------------


def test_tier_seven_definition_and_stacking():
    assert ascension_label(7) == "Ascension 7 — Fading Light"
    mods = ascension_modifiers(7)
    assert mods.vision_radius_delta == -1
    # Every lower rung still stacks underneath it.
    assert mods.enemy_hp_flat == 2
    assert mods.descend_heal_delta == -1
    assert mods.healing_potions_delta == -1
    assert mods.elite_chance_bonus == pytest.approx(0.08)
    assert mods.enemy_attack_flat == 1
    assert mods.boss_hp_fraction == pytest.approx(0.20)
    assert mods.extra_spawn_level_delta == -1
    assert mods.potion_heal_fraction == pytest.approx(0.8)
    # Tier 6 and below leave sight alone.
    assert ascension_modifiers(6).vision_radius_delta == 0
    assert ascension_modifiers(0).vision_radius_delta == 0
    text = ascension_stack_text(7)
    assert "vision radius is 1 less" in text
    assert "restore 20% less" in text  # tier 6 still in the stack
    assert ascension_short_text(7).endswith("vision -1")
    assert "vision" not in ascension_short_text(6)


def test_tier_seven_unlock_depth():
    assert unlocked_ascension(34) == 6
    assert unlocked_ascension(35) == 7
    assert "Ascension 7 unlocks at best depth 35" in next_unlock_text(30)
    assert "Ascension 8 unlocks at best depth 40" in next_unlock_text(35)


def test_vision_radius_math():
    # Off below tier 7: the radius passes through untouched.
    assert ascension_vision_radius(8, 0) == 8
    assert ascension_vision_radius(8, 6) == 8
    assert ascension_vision_radius(5, 6) == 5
    # On at tier 7: exactly one less sight.
    assert ascension_vision_radius(8, 7) == 7
    # Composition: the delta lands after the darkness caps (the
    # Darkness event / Gloom curse cap of 5, which is also what
    # Eternal Night forces), so it stacks instead of vanishing.
    assert ascension_vision_radius(5, 7) == 4
    # The floor: Fading Light can never blind the hero.
    assert MIN_VISION_RADIUS == 2
    assert ascension_vision_radius(3, 7) == MIN_VISION_RADIUS
    assert ascension_vision_radius(2, 7) == MIN_VISION_RADIUS


def _sight(game):
    """The visible set ``game`` computes for its current floor."""
    game._update_fov()
    return game.visible


def _expected_sight(game, radius):
    return compute_fov(game.grid, game.player.position, radius)


def test_tier_seven_vision_in_game():
    classic = Game(seed=42, ascension=6)
    classic.floor_event = None
    classic.floor_curse = None
    assert _sight(classic) == _expected_sight(classic, 8)
    faded = Game(seed=42, ascension=7)
    faded.floor_event = None
    faded.floor_curse = None
    assert _sight(faded) == _expected_sight(faded, 7)
    # Never more sight (on this seed the spawn room's walls cap
    # both radii to the same set; the exact-set checks above are
    # the binding ones).
    assert faded.visible <= classic.visible
    # Vision is not generation: the dungeon itself is unchanged.
    assert faded.grid == classic.grid


def test_tier_seven_stacks_with_darkness_event_and_gloom():
    for tier, dark_radius in ((6, 5), (7, 4)):
        game = Game(seed=42, ascension=tier)
        game.floor_event = event_for_key("darkness")
        game.floor_curse = None
        assert _sight(game) == _expected_sight(game, dark_radius)
        game.floor_event = None
        game.floor_curse = curse_for_key("gloom")
        assert _sight(game) == _expected_sight(game, dark_radius)
        # Both caps at once: the cap is still 5, the delta still 1.
        game.floor_event = event_for_key("darkness")
        assert _sight(game) == _expected_sight(game, dark_radius)


def test_tier_seven_stacks_with_eternal_night_week():
    # Eternal Night forces the darkness event on every floor; a
    # tier-7 weekly run sees at the darkness cap minus one.
    from datetime import date

    game = Game(seed=7, choosing_difficulty=True, ascension=7)
    game.start_weekly(date(2026, 1, 19))  # 2026-W04, eternal_night
    assert game.weekly_modifier.key == "eternal_night"
    game.choose_difficulty("normal")
    game.level = 2
    game._generate_level()
    assert game.floor_event is not None
    assert game.floor_event.key == "darkness"
    assert _sight(game) == _expected_sight(game, 4)


def test_tier_seven_aether_lens_still_pierces():
    # The Lens (+2 sight) applies after Fading Light, exactly as
    # it applies after the darkness caps.
    game = Game(seed=42, ascension=7)
    game.floor_event = None
    game.floor_curse = None
    game.relic_key = "aether_lens"
    assert _sight(game) == _expected_sight(game, 9)
    game.floor_event = event_for_key("darkness")
    assert _sight(game) == _expected_sight(game, 6)  # 5 - 1 + 2


def test_menu_cycle_tier_seven_unlock(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=30, kills=5)
    game = Game(seed=1, choosing_difficulty=True, records_path=path)
    assert game.unlocked_ascension == 6
    for _ in range(6):
        assert game.cycle_ascension(1)
    assert game.ascension == 6
    assert not game.cycle_ascension(1)  # tier 7 locked at depth 30
    assert "Ascension 7 unlocks at best depth 35" in "\n".join(
        game.difficulty_menu_lines()
    )
    update_record(path, "normal", depth=35, kills=5)
    game = Game(seed=1, choosing_difficulty=True, records_path=path)
    assert game.unlocked_ascension == 7
    for _ in range(7):
        assert game.cycle_ascension(1)
    assert game.ascension == 7
    assert not game.cycle_ascension(1)  # tier 8 still locked at depth 35
    menu = "\n".join(game.difficulty_menu_lines())
    assert "Ascension 7 — Fading Light" in menu


def test_tier_seven_records_roundtrip(tmp_path):
    path = tmp_path / "records.json"
    update = update_record(
        path, "normal", depth=36, kills=44, ascension=7
    )
    assert update.is_new_ascension_best
    assert load_ascension_records(path)["normal"][7].depth == 36
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["ascension_records"]["normal"]["7"]["depth"] == 36


def test_records_loader_accepts_tier_seven(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(
        json.dumps(
            {
                "format": "aetherfall-records",
                "version": 1,
                "records": {},
                "ascension_records": {
                    "normal": {
                        "6": {"depth": 31, "kills": 8},
                        "7": {"depth": 40, "kills": 9},
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    assert load_ascension_records(path) == {
        "normal": {
            6: BestRecord(depth=31, kills=8),
            7: BestRecord(depth=40, kills=9),
        }
    }


def test_save_roundtrip_tier_seven():
    game = Game(seed=42, ascension=7)
    data = game.to_save_data()
    assert data["ascension"] == 7
    assert Game.from_save_data(data).ascension == 7
    # A pre-tier-7 save (no field at all) still loads at tier 0.
    old = dict(data)
    del old["ascension"]
    assert Game.from_save_data(old).ascension == 0


def test_tier_seven_in_summary_and_records_lines(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=42, ascension=7, records_path=path)
    assert " A7 |" in game.share_summary_line()
    game.player.hp = 0
    game._announce_death()
    assert load_ascension_records(path)["normal"][7].depth == game.level
    assert "Normal A7" in game.run_summary()
    records_text = "\n".join(game.records_lines())
    assert "Normal A7: best: depth" in records_text


def test_cli_flag_tier_seven():
    assert parse_cli_args(["--ascension", "7"]).ascension == 7


# -- Tier 8: Gilded Chains --------------------------------------------------


def test_tier_eight_definition_and_stacking():
    assert MAX_ASCENSION == 8
    assert ascension_label(8) == "Ascension 8 — Gilded Chains"
    mods = ascension_modifiers(8)
    assert mods.merchant_price_fraction == pytest.approx(1.5)
    # Every lower rung still stacks underneath it.
    assert mods.enemy_hp_flat == 2
    assert mods.descend_heal_delta == -1
    assert mods.healing_potions_delta == -1
    assert mods.elite_chance_bonus == pytest.approx(0.08)
    assert mods.enemy_attack_flat == 1
    assert mods.boss_hp_fraction == pytest.approx(0.20)
    assert mods.extra_spawn_level_delta == -1
    assert mods.potion_heal_fraction == pytest.approx(0.8)
    assert mods.vision_radius_delta == -1
    # Tier 7 and below leave prices alone.
    assert ascension_modifiers(7).merchant_price_fraction == 1.0
    assert ascension_modifiers(0).merchant_price_fraction == 1.0
    text = ascension_stack_text(8)
    assert "Merchant prices are 50% higher" in text
    assert "vision radius is 1 less" in text  # tier 7 still in the stack
    assert ascension_short_text(8).endswith("merchant prices +50%")
    assert "merchant" not in ascension_short_text(7)


def test_tier_eight_unlock_depth():
    assert unlocked_ascension(39) == 7
    assert unlocked_ascension(40) == 8
    assert unlocked_ascension(99) == MAX_ASCENSION
    assert "Ascension 8 unlocks at best depth 40" in next_unlock_text(35)
    assert next_unlock_text(40) == "All ascension tiers unlocked."


def test_merchant_price_math():
    # Off below tier 8: the price passes through untouched.
    assert ascension_merchant_price(30, 0) == 30
    assert ascension_merchant_price(30, 7) == 30
    assert ascension_merchant_price(15, 7) == 15
    # On at tier 8: exactly 50% higher, rounded up so the
    # surcharge is never diluted by truncation.
    assert ascension_merchant_price(30, 8) == 45
    assert ascension_merchant_price(12, 8) == 18
    assert ascension_merchant_price(15, 8) == 23  # ceil(22.5)
    assert ascension_merchant_price(25, 8) == 38  # ceil(37.5)
    assert ascension_merchant_price(55, 8) == 83  # ceil(82.5)
    assert ascension_merchant_price(1, 8) == 2


def _game_with_merchant(ascension, seed=4, level=3):
    """A game on a merchant floor, hero standing beside the shop."""
    game = Game(seed=seed, ascension=ascension)
    game.level = level
    game._generate_level()
    assert game.merchant is not None
    mx, my = game.merchant.position
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        pos = (mx + dx, my + dy)
        if game.grid[pos[1]][pos[0]] == 0:  # FLOOR
            game.player.position = pos
            break
    game._update_fov()
    return game


def test_tier_eight_merchant_prices_in_game():
    base = _game_with_merchant(7)
    gilded = _game_with_merchant(8)
    # Prices are not generation: same floor, same merchant, same
    # stock — only the numbers on the price tags move.
    assert gilded.grid == base.grid
    assert gilded.merchant.position == base.merchant.position
    assert [e.key for e in gilded.merchant.stock] == [
        e.key for e in base.merchant.stock
    ]
    assert [e.quantity for e in gilded.merchant.stock] == [
        e.quantity for e in base.merchant.stock
    ]
    for base_entry, gilded_entry in zip(
        base.merchant.stock, gilded.merchant.stock
    ):
        assert gilded_entry.price == ascension_merchant_price(
            base_entry.price, 8
        )
        assert gilded_entry.price > base_entry.price
    # Buying charges the gilded price, not the base one.
    gilded.gold = 1000
    price = gilded.merchant.stock[0].price
    assert gilded.buy_from_merchant(0)
    assert gilded.gold == 1000 - price
    # The scaled prices are what a save stores and reloads.
    loaded = Game.from_save_data(gilded.to_save_data())
    assert loaded.merchant is not None
    assert [e.price for e in loaded.merchant.stock] == [
        e.price for e in gilded.merchant.stock
    ]


def test_tier_eight_buyback_prices_unchanged():
    # Gilded Chains moves what the merchant charges, not what he
    # pays: sell-back prices come from the unscaled catalog.
    for ascension in (0, 8):
        game = _game_with_merchant(ascension)
        game.inventory["health_potion"] = 1
        entries = {
            entry.key: entry.price for entry in game.shop_sell_entries()
        }
        assert entries["health_potion"] == 15  # half the base 30


def test_tier_eight_keeps_fading_light():
    # Composition: tier 8 stacks on tier 7, it does not replace
    # it — Fading Light still costs the hero one radius of sight.
    game = Game(seed=42, ascension=8)
    game.floor_event = None
    game.floor_curse = None
    assert _sight(game) == _expected_sight(game, 7)


def test_menu_cycle_tier_eight_unlock(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=35, kills=5)
    game = Game(seed=1, choosing_difficulty=True, records_path=path)
    assert game.unlocked_ascension == 7
    for _ in range(7):
        assert game.cycle_ascension(1)
    assert game.ascension == 7
    assert not game.cycle_ascension(1)  # tier 8 locked at depth 35
    assert "Ascension 8 unlocks at best depth 40" in "\n".join(
        game.difficulty_menu_lines()
    )
    update_record(path, "normal", depth=40, kills=5)
    game = Game(seed=1, choosing_difficulty=True, records_path=path)
    assert game.unlocked_ascension == 8
    for _ in range(8):
        assert game.cycle_ascension(1)
    assert game.ascension == 8
    assert not game.cycle_ascension(1)  # already at the top
    menu = "\n".join(game.difficulty_menu_lines())
    assert "Ascension 8 — Gilded Chains" in menu


def test_tier_eight_records_roundtrip(tmp_path):
    path = tmp_path / "records.json"
    update = update_record(
        path, "normal", depth=41, kills=44, ascension=8
    )
    assert update.is_new_ascension_best
    assert load_ascension_records(path)["normal"][8].depth == 41
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["ascension_records"]["normal"]["8"]["depth"] == 41


def test_records_loader_accepts_tier_eight_rejects_nine(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(
        json.dumps(
            {
                "format": "aetherfall-records",
                "version": 1,
                "records": {},
                "ascension_records": {
                    "normal": {
                        "7": {"depth": 40, "kills": 9},
                        "8": {"depth": 45, "kills": 10},
                        "9": {"depth": 50, "kills": 11},
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    assert load_ascension_records(path) == {
        "normal": {
            7: BestRecord(depth=40, kills=9),
            8: BestRecord(depth=45, kills=10),
        }
    }


def test_save_roundtrip_tier_eight():
    game = Game(seed=42, ascension=8)
    data = game.to_save_data()
    assert data["ascension"] == 8
    assert Game.from_save_data(data).ascension == 8
    # Tier 9 does not exist; a save claiming it is corrupt.
    with pytest.raises(SaveError):
        Game.from_save_data(dict(data, ascension=9))
    # A pre-tier-8 save (no field at all) still loads at tier 0.
    old = dict(data)
    del old["ascension"]
    assert Game.from_save_data(old).ascension == 0


def test_tier_eight_in_summary_and_records_lines(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=42, ascension=8, records_path=path)
    assert " A8 |" in game.share_summary_line()
    game.player.hp = 0
    game._announce_death()
    assert load_ascension_records(path)["normal"][8].depth == game.level
    assert "Normal A8" in game.run_summary()
    records_text = "\n".join(game.records_lines())
    assert "Normal A8: best: depth" in records_text


def test_cli_flag_tier_eight():
    assert parse_cli_args(["--ascension", "8"]).ascension == 8
    with pytest.raises(SystemExit):
        parse_cli_args(["--ascension", "9"])
