"""Weekly challenge: seed, rotation, effects, records, surfaces."""

import copy
import itertools
import json
import os
from datetime import date, timedelta

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.cursed_floors import (
    forced_floor_curse,
    roll_floor_curse,
)
from aetherfall.core.leaderboard import LeaderboardEntry, add_entry
from aetherfall.core.merchant import DROP_CHANCE
from aetherfall.core.records import (
    WEEKLY_RECORDS_LIMIT,
    load_history,
    load_records,
    load_weekly_records,
    records_to_data,
    update_record,
)
from aetherfall.core.seeds import MAX_SEED, weekly_seed
from aetherfall.core.weekly_challenges import (
    EXPANSION_MONDAY,
    WEEKLY_MODIFIERS,
    golden_drop_chance,
    hoarders_chest_loot,
    modifier_for_week,
    week_from_key,
    week_from_weekly_seed,
    week_key,
    weekly_enemy_speed,
    weekly_hero_attack,
    weekly_hero_defense,
    weekly_modifier_for_key,
    weekly_potion_heal,
)
from aetherfall.main import (
    Game,
    SaveError,
    handle_key,
    load_enemy_templates,
    parse_cli_args,
)

# Rotation anchors: the first six Mondays of 2026 cover the
# legacy set; the first four Mondays of the expanded rotation
# (from 2027-W01) debut the four new modifiers in order.
BLOOD_MONDAY = date(2026, 1, 5)    # 2026-W02, blood_moon
CURSED_MONDAY = date(2026, 1, 12)  # 2026-W03, cursed_depths
NIGHT_MONDAY = date(2026, 1, 19)   # 2026-W04, eternal_night
GOLD_MONDAY = date(2026, 1, 26)    # 2026-W05, golden_fever
BITTER_MONDAY = date(2026, 2, 2)   # 2026-W06, bitter_cup
SWARM_MONDAY = date(2026, 2, 9)    # 2026-W07, swarm
GLASS_MONDAY = date(2027, 1, 4)    # 2027-W01, glass_cannon
HOARD_MONDAY = date(2027, 1, 11)   # 2027-W02, hoarders_dream
SWIFT_MONDAY = date(2027, 1, 18)   # 2027-W03, swift_descent
WIND_MONDAY = date(2027, 1, 25)    # 2027-W04, second_wind
MONDAYS = {
    "blood_moon": BLOOD_MONDAY,
    "cursed_depths": CURSED_MONDAY,
    "eternal_night": NIGHT_MONDAY,
    "golden_fever": GOLD_MONDAY,
    "bitter_cup": BITTER_MONDAY,
    "swarm": SWARM_MONDAY,
    "glass_cannon": GLASS_MONDAY,
    "hoarders_dream": HOARD_MONDAY,
    "swift_descent": SWIFT_MONDAY,
    "second_wind": WIND_MONDAY,
}


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def weekly_game(monday, **kwargs):
    game = Game(seed=7, choosing_difficulty=True, **kwargs)
    game.start_weekly(monday)
    return game


# -- seed + week identity ---------------------------------------------------


def test_weekly_seed_is_stable_within_a_week():
    monday = date(2026, 12, 28)
    assert weekly_seed(monday) == 202653
    for offset in range(7):
        assert weekly_seed(monday + timedelta(days=offset)) == 202653
    # ISO year boundaries: the week, not the calendar year, rules.
    assert weekly_seed(date(2026, 12, 31)) == 202653
    assert weekly_seed(date(2027, 1, 3)) == 202653
    assert weekly_seed(date(2025, 12, 29)) == 202601
    assert weekly_seed(date(2026, 1, 1)) == 202601


def test_weekly_seed_differs_across_weeks_and_fits_the_seed_range():
    monday = date(2026, 1, 5)
    seeds = {weekly_seed(monday + timedelta(weeks=w)) for w in range(52)}
    assert len(seeds) == 52
    assert all(0 < seed <= MAX_SEED for seed in seeds)
    assert weekly_seed(date(2027, 1, 4)) == 202701


def test_week_key_round_trip_and_rejects_bad_keys():
    assert week_key(date(2026, 12, 31)) == "2026-W53"
    assert week_key(date(2026, 1, 1)) == "2026-W01"
    assert week_from_key("2026-W53") == (2026, 53)
    assert week_from_key(week_key(date(2027, 6, 15))) == (2027, 24)
    for bad in ("2026-W54", "2026-W00", "2026-53", "W53", "", None, 202653):
        assert week_from_key(bad) is None


def test_week_from_weekly_seed_recovers_the_monday():
    assert week_from_weekly_seed(202653) == date(2026, 12, 28)
    assert week_from_weekly_seed(202601) == date(2025, 12, 29)
    assert week_from_weekly_seed(202699) is None
    assert week_from_weekly_seed(202600) is None
    assert week_from_weekly_seed(20261219) is None  # a daily seed
    assert week_from_weekly_seed("202653") is None


# -- rotation -----------------------------------------------------------------


def test_rotation_covers_the_set_and_neighbours_differ():
    monday = date(2026, 1, 5)
    keys = [
        modifier_for_week(monday + timedelta(weeks=w)).key
        for w in range(6)
    ]
    assert sorted(keys) == sorted(m.key for m in WEEKLY_MODIFIERS[:6])
    for first, second in itertools.pairwise(keys):
        assert first != second
    # The rotation is a pure function of the week: same all week.
    for w in range(12):
        start = monday + timedelta(weeks=w)
        assert modifier_for_week(start) is modifier_for_week(
            start + timedelta(days=6)
        )
    assert len(WEEKLY_MODIFIERS) == 10
    assert weekly_modifier_for_key("blood_moon") is modifier_for_week(
        BLOOD_MONDAY
    )
    assert weekly_modifier_for_key("nope") is None


def test_legacy_weeks_keep_their_original_modifiers():
    # Every Monday through the last legacy week recomputes to
    # the original six-rotation's answer: the 2027 expansion
    # never rewrites a week that was played (or playable) under
    # the old schedule.
    monday = date(2025, 1, 6)
    while monday <= date(2026, 12, 28):
        legacy_index = monday.toordinal() // 7 % 6
        assert modifier_for_week(monday) is WEEKLY_MODIFIERS[legacy_index]
        monday += timedelta(weeks=1)
    # The week current when the expansion landed is untouched.
    assert modifier_for_week(date(2026, 12, 28)).key == "golden_fever"
    assert modifier_for_week(date(2026, 12, 31)).key == "golden_fever"


def test_expanded_rotation_covers_ten_and_debuts_glass_cannon():
    keys = [
        modifier_for_week(EXPANSION_MONDAY + timedelta(weeks=w)).key
        for w in range(len(WEEKLY_MODIFIERS))
    ]
    assert keys[0] == "glass_cannon"
    assert sorted(keys) == sorted(m.key for m in WEEKLY_MODIFIERS)
    for first, second in itertools.pairwise(keys):
        assert first != second
    # The cycle repeats every ten weeks, the boundary week
    # differs from the last legacy week, and the modifier is
    # the same all week on both sides of the boundary.
    assert (
        modifier_for_week(EXPANSION_MONDAY + timedelta(weeks=10)).key
        == "glass_cannon"
    )
    assert (
        modifier_for_week(EXPANSION_MONDAY - timedelta(weeks=1)).key
        == "golden_fever"
    )
    for w in range(-2, 12):
        start = EXPANSION_MONDAY + timedelta(weeks=w)
        assert modifier_for_week(start) is modifier_for_week(
            start + timedelta(days=6)
        )


def test_modifier_anchors():
    for key, monday in MONDAYS.items():
        assert modifier_for_week(monday).key == key
        assert weekly_seed(monday) == int(week_key(monday).replace("-W", ""))


# -- modifier effect units ----------------------------------------------------


def test_golden_drop_chance_doubles_and_caps():
    golden = weekly_modifier_for_key("golden_fever")
    assert golden_drop_chance(DROP_CHANCE, golden) == pytest.approx(
        DROP_CHANCE * 2
    )
    assert golden_drop_chance(0.6, golden) == 1.0
    assert golden_drop_chance(DROP_CHANCE, None) == DROP_CHANCE
    swarm = weekly_modifier_for_key("swarm")
    assert golden_drop_chance(DROP_CHANCE, swarm) == DROP_CHANCE


def test_weekly_potion_heal_halves_and_keeps_the_sentinel():
    bitter = weekly_modifier_for_key("bitter_cup")
    assert weekly_potion_heal(10, bitter) == 5
    assert weekly_potion_heal(9, bitter) == 4
    assert weekly_potion_heal(1, bitter) == 1  # never a no-op drink
    assert weekly_potion_heal(999, bitter) == 999  # full-heal sentinel
    assert weekly_potion_heal(10, None) == 10
    assert weekly_potion_heal(10, weekly_modifier_for_key("swarm")) == 10


def test_forced_floor_curse_matches_the_natural_kind():
    # Seed 42's natural roll fires at level 4: the forced curse is
    # that very curse (the forced roll consumes the chance draw).
    natural = roll_floor_curse(42, 4)
    assert natural is not None
    forced = forced_floor_curse(42, 4)
    assert forced is not None and forced.key == natural.key
    # Where the natural roll misses, the forced curse still lands.
    assert roll_floor_curse(202603, 4) is None
    assert forced_floor_curse(202603, 4) is not None
    # Ineligible floors stay clean: below the minimum, boss floors.
    for level in (1, 2, 3, 5, 10, 15):
        assert forced_floor_curse(202603, level) is None


# -- modifier effects in game -------------------------------------------------


def test_blood_moon_week_forces_the_moon_but_not_over_a_curse():
    game = weekly_game(BLOOD_MONDAY)
    game.choose_difficulty("normal")
    for level in (3, 4, 6):
        game.level = level
        game._generate_level()
        if game.floor_curse is not None:
            # A rolled curse stands even a forced moon down.
            assert game.floor_event is None
        else:
            assert game.floor_event is not None
            assert game.floor_event.key == "blood_moon"
    # Boss floors and the first floors keep their own events.
    game.level = 5
    game._generate_level()
    assert game.floor_event is None or game.floor_event.key != "blood_moon"
    game.level = 2
    game._generate_level()
    assert game.floor_event is None or game.floor_event.key != "blood_moon"
    # A curse still stands the moon down (shared precedence).
    saw_curse = False
    for seed in range(40):
        other = Game(
            seed=seed, weekly=True, weekly_modifier="blood_moon",
            weekly_date=BLOOD_MONDAY,
        )
        other.level = 4
        other._generate_level()
        if other.floor_curse is not None:
            saw_curse = True
            assert other.floor_event is None
        else:
            assert other.floor_event is not None
            assert other.floor_event.key == "blood_moon"
    assert saw_curse


def test_cursed_depths_week_curses_every_eligible_floor():
    game = weekly_game(CURSED_MONDAY)
    game.choose_difficulty("normal")
    for level in (4, 6, 9, 11):
        game.level = level
        game._generate_level()
        assert game.floor_curse is not None
    for level in (3, 5, 10):
        game.level = level
        game._generate_level()
        assert game.floor_curse is None


def test_eternal_night_week_forces_darkness():
    game = weekly_game(NIGHT_MONDAY)
    game.choose_difficulty("normal")
    for level in (2, 3, 4):
        game.level = level
        game._generate_level()
        assert game.floor_event is not None
        assert game.floor_event.key == "darkness"
    game.level = 5  # boss floor: no event to force
    game._generate_level()
    assert game.floor_event is None


def test_swarm_week_adds_one_enemy_per_room():
    plain = Game(seed=weekly_seed(SWARM_MONDAY), difficulty="normal")
    swarm = weekly_game(SWARM_MONDAY)
    swarm.choose_difficulty("normal")
    assert swarm.seed == plain.seed
    assert len(swarm.enemies) > len(plain.enemies)
    assert swarm.grid == plain.grid
    assert swarm.stairs == plain.stairs


def test_bitter_cup_week_halves_a_real_drink():
    plain = Game(seed=202606, difficulty="normal")
    bitter = weekly_game(BITTER_MONDAY)
    bitter.choose_difficulty("normal")
    for game in (plain, bitter):
        game.player.hp = 5
        game.inventory["health_potion"] = 1
    plain.use_potion()
    bitter.use_potion()
    plain_gain = plain.player.hp - 5
    bitter_gain = bitter.player.hp - 5
    assert plain_gain > 0
    assert bitter_gain == weekly_potion_heal(
        plain_gain, weekly_modifier_for_key("bitter_cup")
    )
    assert 0 < bitter_gain < plain_gain
    assert "BITTER CUP" in bitter.hud_lines()[2]


def test_golden_fever_week_pays_more_gold_for_the_same_kills():
    def total_gold(weekly):
        total = 0
        for seed in range(40):
            if weekly:
                game = Game(
                    seed=seed, weekly=True,
                    weekly_modifier="golden_fever",
                    weekly_date=GOLD_MONDAY, difficulty="normal",
                )
            else:
                game = Game(seed=seed, difficulty="normal")
            game.quest = None  # isolate drops from quest rewards
            enemy = next(e for e in game.enemies if not e.is_elite)
            before = game.gold
            enemy.hp = 0
            game._record_kills()
            total += game.gold - before
        return total

    assert total_gold(True) > total_gold(False)


# -- the 2027 set: Glass Cannon, Hoarder's Dream, Swift Descent, ---------------
# -- Second Wind ---------------------------------------------------------------


def test_glass_cannon_hero_math_and_defense_floor():
    glass = weekly_modifier_for_key("glass_cannon")
    assert weekly_hero_attack(8, glass) == 10
    assert weekly_hero_defense(2, glass) == 1
    assert weekly_hero_defense(1, glass) == 0
    assert weekly_hero_defense(0, glass) == 0  # floored, never negative
    swarm = weekly_modifier_for_key("swarm")
    assert weekly_hero_attack(8, swarm) == 8
    assert weekly_hero_defense(1, swarm) == 1
    assert weekly_hero_attack(8, None) == 8
    assert weekly_hero_defense(1, None) == 1


def test_glass_cannon_week_hero_stats_and_damage():
    plain = Game(seed=weekly_seed(GLASS_MONDAY), difficulty="normal")
    glass = weekly_game(GLASS_MONDAY)
    glass.choose_difficulty("normal")
    assert glass.seed == plain.seed
    assert glass.player.attack == plain.player.attack + 2
    assert glass.player.defense == max(0, plain.player.defense - 1)

    # The bonus rides the base stat, so it flows through the
    # melee funnel (equipped weapon and all) for exactly +2.
    def hit(hero):
        target = Fighter(
            name="Dummy", hp=100, max_hp=100, attack=1, defense=0,
            speed=1, position=(0, 0), color=(1, 2, 3),
        )
        resolve_attack(hero, target)
        return 100 - target.hp

    assert hit(glass.player) == hit(plain.player) + 2
    assert "GLASS CANNON" in glass.hud_lines()[2]


def test_hoarders_chest_loot_doubles_contents_not_gear():
    loot = {"gear_key": "sword_2", "consumables": ["a", "b"], "arrows": 6}
    dream = weekly_modifier_for_key("hoarders_dream")
    doubled = hoarders_chest_loot(loot, dream)
    assert doubled["gear_key"] == "sword_2"  # the prize stays singular
    assert doubled["consumables"] == ["a", "b", "a", "b"]
    assert doubled["arrows"] == 12
    assert loot["consumables"] == ["a", "b"]  # the roll itself untouched
    # Other weeks pass the very same dict through, byte-identical.
    assert hoarders_chest_loot(loot, None) is loot
    assert hoarders_chest_loot(loot, weekly_modifier_for_key("swarm")) is loot


def test_hoarders_dream_week_doubles_the_boss_chest():
    def boss_chest(modifier_key):
        if modifier_key is None:
            game = Game(seed=11, difficulty="normal")
        else:
            game = Game(
                seed=11, weekly=True, weekly_modifier=modifier_key,
                weekly_date=HOARD_MONDAY, difficulty="normal",
            )
        game.level = 5
        game._generate_level()
        boss = game.living_boss()
        assert boss is not None
        boss.hp = 0
        game._check_boss_defeat()
        assert game.boss_chest is not None
        return game.boss_chest

    plain = boss_chest(None)
    dream = boss_chest("hoarders_dream")
    assert dream["gear_key"] == plain["gear_key"]
    assert dream["consumables"] == plain["consumables"] * 2
    assert dream["arrows"] == plain["arrows"] * 2
    # A non-hoarder weekly's chest is the plain chest.
    swarm = boss_chest("swarm")
    assert swarm["consumables"] == plain["consumables"]
    assert swarm["arrows"] == plain["arrows"]


def test_hoarders_dream_week_doubles_the_cursed_chest_too():
    # Composition: the doubling rides the curse system's own
    # chest — same tile, same gear, doubled contents.
    found = None
    for seed in range(400):
        game = Game(seed=seed, difficulty="normal")
        game.level = 6
        game._generate_level()
        if game.cursed_chest is not None:
            found = (seed, game.cursed_chest)
            break
    assert found is not None
    seed, plain_chest = found
    dream = Game(
        seed=seed, weekly=True, weekly_modifier="hoarders_dream",
        weekly_date=HOARD_MONDAY, difficulty="normal",
    )
    dream.level = 6
    dream._generate_level()
    assert dream.cursed_chest is not None
    assert dream.cursed_chest["position"] == plain_chest["position"]
    assert dream.cursed_chest["gear_key"] == plain_chest["gear_key"]
    assert dream.cursed_chest["consumables"] == (
        plain_chest["consumables"] * 2
    )
    assert dream.cursed_chest["arrows"] == plain_chest["arrows"] * 2


def test_swift_descent_speed_math():
    swift = weekly_modifier_for_key("swift_descent")
    assert weekly_enemy_speed(9, swift) == 10
    assert weekly_enemy_speed(9, None) == 9
    assert weekly_enemy_speed(9, weekly_modifier_for_key("swarm")) == 9


def test_swift_descent_week_foes_carry_plus_one_speed():
    plain = Game(seed=weekly_seed(SWIFT_MONDAY), difficulty="normal")
    swift = weekly_game(SWIFT_MONDAY)
    swift.choose_difficulty("normal")
    templates = load_enemy_templates()
    # Same dungeon, same foes — only their speed differs.
    assert len(swift.enemies) == len(plain.enemies)
    assert len(swift.enemies) > 0
    for fast, base in zip(swift.enemies, plain.enemies):
        assert fast.key == base.key
        assert fast.speed == base.speed + 1
        assert fast.speed == templates[fast.key]["speed"] + 1
    # The boss is a floor-generation spawn too: +1 on boss floors.
    swift.level = 5
    swift._generate_level()
    boss = swift.living_boss()
    assert boss is not None
    assert boss.speed == templates[boss.key]["speed"] + 1


def test_second_wind_week_descends_at_full_hp():
    game = weekly_game(WIND_MONDAY)
    game.choose_difficulty("normal")
    game.player.hp = 1
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.player.hp == game.player.max_hp
    # Off: the same descent in a plain run pays only the usual
    # descend heal, never a full restore.
    plain = Game(seed=weekly_seed(WIND_MONDAY), difficulty="normal")
    plain.player.hp = 1
    plain.player.position = plain.stairs
    plain.descend()
    assert plain.level == 2
    assert 1 < plain.player.hp < plain.player.max_hp


# -- starting, menu, mode interactions -----------------------------------------


def test_start_weekly_from_the_menu():
    game = Game(seed=99, choosing_difficulty=True)
    message = game.start_weekly(BLOOD_MONDAY)
    assert game.weekly and not game.daily
    assert game.seed == weekly_seed(BLOOD_MONDAY) == 202602
    assert game.weekly_date == BLOOD_MONDAY
    assert game.weekly_modifier.key == "blood_moon"
    assert message == (
        "Weekly seed: 202602. Challenge: Blood Moon Rising — "
        "a blood moon rises on every floor."
    )
    assert game.seed_label == "Weekly seed: 202602"
    assert any(
        line.startswith("Weekly challenge (W): Blood Moon Rising")
        for line in game.difficulty_menu_lines()
    )
    # W is the menu key.
    fresh = Game(seed=99, choosing_difficulty=True)
    handle_key(pygame.K_w, fresh)
    assert fresh.weekly and fresh.weekly_modifier is not None
    # Weekly starts only from the menu.
    started = weekly_game(BLOOD_MONDAY)
    started.choose_difficulty("normal")
    seed_before = started.seed
    started.start_weekly(CURSED_MONDAY)
    assert started.seed == seed_before
    assert started.weekly_modifier.key == "blood_moon"


def test_weekly_and_daily_clear_each_other_and_manual_seed_clears():
    game = weekly_game(BLOOD_MONDAY)
    game.start_daily(date(2026, 1, 5))
    assert game.daily and not game.weekly and game.weekly_modifier is None
    game.start_weekly(CURSED_MONDAY)
    assert game.weekly and not game.daily and game.daily_modifier is None
    game.enter_seed("1234")
    assert not game.weekly and game.weekly_modifier is None
    assert game.weekly_date is None


def test_cli_weekly_recovers_week_and_modifier_from_the_seed():
    game = Game(seed=202604, weekly=True, choosing_difficulty=True)
    assert game.weekly_date == date(2026, 1, 19)  # the week's Monday
    assert game.weekly_modifier.key == "eternal_night"
    # A plain seed never invents a challenge.
    game = Game(seed=202604, choosing_difficulty=True)
    assert game.weekly_modifier is None and game.weekly_date is None
    args = parse_cli_args(["--weekly"])
    assert args.weekly and not args.daily


def test_weekly_follows_the_daily_mode_interactions():
    # Ascension and ironman combine with a weekly run, as with daily.
    game = Game(
        seed=202602, weekly=True, ironman=True, ascension=3,
        choosing_difficulty=True,
    )
    assert game.weekly and game.ironman and game.ascension == 3
    assert game.leaderboard_mode == "weekly"


def test_weekly_leaderboard_entries_round_trip(tmp_path):
    path = tmp_path / "leaderboard.json"
    add_entry(
        path,
        LeaderboardEntry(
            name="Luiz", depth=6, kills=20, mode="weekly",
            date="2026-02-09",
        ),
    )
    from aetherfall.core.leaderboard import load_leaderboard

    entries = load_leaderboard(path)
    assert [e.mode for e in entries] == ["weekly"]


# -- records --------------------------------------------------------------------


def _record(path, week, *, depth=3, kills=10, victory=False,
            modifier="swarm"):
    return update_record(
        path, "normal", depth=depth, kills=kills,
        weekly_week=week, weekly_modifier=modifier, victory=victory,
    )


def test_weekly_records_rank_victory_then_depth_then_kills(tmp_path):
    path = tmp_path / "records.json"
    week = "2026-W07"
    update = _record(path, week, depth=9, kills=30)
    assert update.is_new_weekly_best
    update = _record(path, week, depth=8, kills=99)
    assert not update.is_new_weekly_best  # shallower never displaces
    update = _record(path, week, depth=9, kills=31)
    assert update.is_new_weekly_best  # more kills at the same depth
    update = _record(path, week, depth=4, kills=1, victory=True)
    assert update.is_new_weekly_best  # a victory outranks any depth
    update = _record(path, week, depth=12, kills=50)
    assert not update.is_new_weekly_best  # depth never beats a win
    record = load_weekly_records(path)[week]
    assert (record.victory, record.depth, record.kills) == (True, 4, 1)
    assert record.modifier == "swarm"


def test_weekly_records_validation_and_cap(tmp_path):
    path = tmp_path / "records.json"
    # Unknown modifier / malformed week record nothing.
    assert not _record(path, "2026-W07", modifier="nope").is_new_weekly_best
    assert not _record(path, "07/2026").is_new_weekly_best
    assert load_weekly_records(path) == {}
    # A corrupt stored entry is dropped on load, good ones survive.
    _record(path, "2026-W07")
    data = json.loads(path.read_text())
    data["weekly_records"]["2026-W08"] = {"modifier": "nope"}
    data["weekly_records"]["junk"] = data["weekly_records"]["2026-W07"]
    path.write_text(json.dumps(data))
    assert set(load_weekly_records(path)) == {"2026-W07"}
    # The section keeps the most recent weeks only.
    for w in range(1, WEEKLY_RECORDS_LIMIT + 3):
        _record(path, f"2026-W{w:02d}")
    kept = load_weekly_records(path)
    assert len(kept) == WEEKLY_RECORDS_LIMIT
    assert "2026-W01" not in kept and "2026-W02" not in kept
    data = records_to_data(
        load_records(path), weekly_records=kept
    )
    assert len(data["weekly_records"]) == WEEKLY_RECORDS_LIMIT


def test_old_records_file_loads_without_weekly_section(tmp_path):
    path = tmp_path / "records.json"
    update_record(path, "normal", depth=5, kills=12)
    assert load_weekly_records(path) == {}
    assert "weekly_records" not in json.loads(path.read_text())


def test_death_records_weekly_best_history_and_share_line(tmp_path):
    path = tmp_path / "records.json"
    game = weekly_game(SWARM_MONDAY, records_path=path)
    game.choose_difficulty("normal")
    game.level = 4
    game.enemies_defeated = 7
    game.player.hp = 0
    game._announce_death()
    record = load_weekly_records(path)["2026-W07"]
    assert (record.depth, record.kills, record.modifier) == (4, 7, "swarm")
    assert "New weekly best (Swarm)!" in game.run_summary()
    assert game.share_summary_line().endswith("| weekly Swarm")
    history = load_history(tmp_path / "history.json")
    assert history[0].weekly_modifier == "swarm"
    assert "weekly Swarm" in history[0].describe("Normal", "Wanderer")
    assert any(
        "Weekly best 2026-W07 (Swarm): depth 4, 7 kills" in line
        for line in game.records_lines()
    )


def test_this_week_status_line_states(tmp_path):
    path = tmp_path / "records.json"
    game = Game(seed=7, choosing_difficulty=True, records_path=path)
    assert game.weekly_this_week_line() is None  # no history at all
    _record(path, "2020-W01", modifier="swarm")
    game = Game(seed=7, choosing_difficulty=True, records_path=path)
    today = date.today()
    key = week_key(today)
    modifier = modifier_for_week(today)
    assert game.weekly_this_week_line() == (
        f"Weekly this week {key} ({modifier.label}): not attempted yet"
    )
    _record(path, key, depth=6, kills=20, modifier=modifier.key)
    game = Game(seed=7, choosing_difficulty=True, records_path=path)
    # This week's best is the latest line itself: no extra status.
    assert game.weekly_this_week_line() is None
    lines = game.records_lines()
    assert any(
        line.startswith(f"Weekly best {key} ({modifier.label}): depth 6")
        for line in lines
    )


def test_save_load_weekly_and_old_saves(tmp_path):
    game = weekly_game(BITTER_MONDAY)
    game.choose_difficulty("normal")
    data = game.to_save_data()
    assert data["weekly_modifier"] == "bitter_cup"
    assert data["weekly_date"] == "2026-02-02"
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.weekly and loaded.weekly_modifier.key == "bitter_cup"
    assert loaded.weekly_date == BITTER_MONDAY
    # Pre-weekly save: no weekly fields, loads as the run it was.
    legacy = copy.deepcopy(data)
    del legacy["weekly_modifier"], legacy["weekly_date"]
    legacy["weekly"] = False
    loaded = Game.from_save_data(legacy)
    assert not loaded.weekly and loaded.weekly_modifier is None
    # Unknown modifier / bad date are corrupt saves.
    corrupt = copy.deepcopy(data)
    corrupt["weekly_modifier"] = "nope"
    with pytest.raises(SaveError, match="weekly_modifier"):
        Game.from_save_data(corrupt)
    corrupt = copy.deepcopy(data)
    corrupt["weekly_date"] = "02/02/2026"
    with pytest.raises(SaveError, match="weekly_date"):
        Game.from_save_data(corrupt)
    # Modifier without the weekly flag is ignored, not a free twist.
    plain = copy.deepcopy(data)
    plain["weekly"] = False
    loaded = Game.from_save_data(plain)
    assert not loaded.weekly and loaded.weekly_modifier is None


def test_restart_keeps_weekly_records(tmp_path):
    path = tmp_path / "records.json"
    game = weekly_game(SWARM_MONDAY, records_path=path)
    game.choose_difficulty("normal")
    fresh = handle_key(pygame.K_r, game)
    assert not fresh.weekly and fresh.weekly_modifier is None
    assert fresh.weekly_records == game.weekly_records
    assert any(
        "Weekly challenge (W):" in line
        for line in fresh.difficulty_menu_lines()
    )


def test_weekly_records_accept_the_new_modifiers(tmp_path):
    path = tmp_path / "records.json"
    weeks = {
        "glass_cannon": "2027-W01",
        "hoarders_dream": "2027-W02",
        "swift_descent": "2027-W03",
        "second_wind": "2027-W04",
    }
    for key, week in weeks.items():
        update = _record(path, week, modifier=key)
        assert update.is_new_weekly_best
    records = load_weekly_records(path)
    for key, week in weeks.items():
        assert records[week].modifier == key
    # The recorded modifier recomputes to the same week, and the
    # record survives a full records round trip.
    for key, week in weeks.items():
        monday = date.fromisocalendar(int(week[:4]), int(week[6:]), 1)
        assert modifier_for_week(monday).key == key
    data = records_to_data(load_records(path), weekly_records=records)
    assert data["weekly_records"]["2027-W01"]["modifier"] == "glass_cannon"


def test_death_records_a_glass_cannon_week(tmp_path):
    path = tmp_path / "records.json"
    game = weekly_game(GLASS_MONDAY, records_path=path)
    game.choose_difficulty("normal")
    game.level = 4
    game.enemies_defeated = 7
    game.player.hp = 0
    game._announce_death()
    record = load_weekly_records(path)["2027-W01"]
    assert (record.depth, record.kills, record.modifier) == (
        4, 7, "glass_cannon",
    )
    assert "New weekly best (Glass Cannon)!" in game.run_summary()
    assert game.share_summary_line().endswith("| weekly Glass Cannon")


def test_save_load_a_glass_cannon_week(tmp_path):
    game = weekly_game(GLASS_MONDAY)
    game.choose_difficulty("normal")
    data = game.to_save_data()
    assert data["weekly_modifier"] == "glass_cannon"
    assert data["weekly_date"] == "2027-01-04"
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.weekly and loaded.weekly_modifier.key == "glass_cannon"
    assert loaded.weekly_date == GLASS_MONDAY
    # The hero's baked-in stats survive the round trip exactly:
    # the bonus is neither lost nor applied a second time.
    assert loaded.player.attack == game.player.attack
    assert loaded.player.defense == game.player.defense


# -- i18n -----------------------------------------------------------------------


def test_weekly_names_render_in_all_languages():
    for monday in MONDAYS.values():
        for lang, opener in (
            ("en", "Weekly challenge (W):"),
            ("pt", "Desafio semanal (W):"),
            ("es", "Desafío semanal (W):"),
        ):
            game = Game(
                seed=7, choosing_difficulty=True, lang=lang,
                weekly=True, weekly_date=monday,
            )
            line = next(
                line for line in game.difficulty_menu_lines()
                if "(W)" in line
            )
            assert line.startswith(opener)
            label = game.weekly_modifier_text()[0]
            assert label in line
            assert label != game.weekly_modifier.label or lang == "en"
