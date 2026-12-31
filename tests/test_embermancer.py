"""Tests for the Embermancer: rotation slot, ember zones, fairness."""

import copy
import json
from pathlib import Path

import pytest

from aetherfall.core.boss_enrage import (
    ENRAGE_ATTACK_BONUS,
    ENRAGE_DEFENSE_BONUS,
    apply_pending_enrage,
    enrage_ready,
    telegraph_in_flight,
    trigger_enrage,
)
from aetherfall.core.embermancer import (
    EMBERMANCER_KEY,
    EMBERMANCER_TEMPLATE,
    MAX_ZONES,
    ZONE_COOLDOWN,
    choose_ember_zones,
)
from aetherfall.core.lore import boss_taunt
from aetherfall.core.map_gen import FLOOR
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game, load_enemy_templates

ROOT = Path(__file__).resolve().parents[1]

# The 3x3 block around a hero at (10, 10), as a walkable set.
BLOCK = {(x, y) for y in range(9, 12) for x in range(9, 12)}
NEIGHBOURS = BLOCK - {(10, 10)}
CARDINALS = {(10, 9), (11, 10), (10, 11), (9, 10)}


def embermancer_game(level=30, seed=42):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    boss = game.living_boss()
    assert boss is not None and boss.key == "embermancer"
    # Open arena so placement is exact; mechanics only.
    game.grid = [[FLOOR] * 44 for _ in range(28)]
    game.enemies = [boss]
    game.doors = []
    game.traps = []
    game.shrines = []
    game.secrets = []
    game.items = []
    game.player.position = (10, 10)
    boss.position = (14, 10)
    game.stairs = (28, 18)
    game.visible = {(x, y) for y in range(28) for x in range(44)}
    game.explored = set(game.visible)
    boss.boss_special_cooldown = 0
    return game, boss


# -- definition & rotation ---------------------------------------------------


def test_embermancer_is_code_defined_not_in_enemies_json():
    # The data file's roster is the contributor surface (issue
    # #56): the Embermancer must not appear there. Its template
    # comes from core/embermancer.py, merged by the loader.
    data = json.loads((ROOT / "data" / "enemies.json").read_text())
    assert EMBERMANCER_KEY not in data
    templates = load_enemy_templates()
    assert templates[EMBERMANCER_KEY] == EMBERMANCER_TEMPLATE
    template = templates[EMBERMANCER_KEY]
    assert template["boss"] is True
    assert template["boss_cycle"] == 4
    assert "final_boss" not in template
    assert "status_on_hit" not in template


def test_rotation_first_four_floors_unchanged_then_embermancer():
    # The rotation is a pure cycle counted over non-final boss
    # floors: adding a fifth slot leaves the first four fights
    # exactly as they were and slots the Embermancer fifth.
    expected = {
        5: "aether_warden",
        10: "pyre_tyrant",
        15: "frost_revenant",
        20: "null_sovereign",
        25: "gloom_herald",
        30: "embermancer",
        35: "aether_warden",
        45: "pyre_tyrant",
        50: "frost_revenant",
        55: "gloom_herald",
        65: "embermancer",
    }
    for level, key in expected.items():
        game = Game(seed=42)
        game.level = level
        game._generate_level()
        boss = game.living_boss()
        assert boss is not None and boss.key == key, level


def test_embermancer_holds_level_30_with_family_stats():
    _game, boss = embermancer_game(30)
    assert boss.name == "Embermancer"
    assert boss.is_boss and not boss.is_elite
    assert boss.ranged_range == EMBERMANCER_TEMPLATE["ranged_range"]
    assert boss.inflicts_status is None


# -- choose_ember_zones (pure) -------------------------------------------------


def test_zones_form_a_cross_around_the_hero():
    for salt in range(16):
        zones = choose_ember_zones((10, 10), BLOCK, set(), salt)
        assert (10, 10) in zones
        # Only the hero tile and cardinal neighbours are ever
        # kindled: diagonals are always safe footing.
        assert set(zones) <= CARDINALS | {(10, 10)}
        assert len(zones) <= MAX_ZONES
        # At most one cardinal is spared: the escape tile, when
        # the rotating escape is itself a cardinal (a diagonal
        # escape leaves all four cardinals kindled).
        assert len(set(zones) & CARDINALS) >= len(CARDINALS) - 1
        assert NEIGHBOURS - set(zones)


def test_zones_always_leave_an_unmarked_steppable_neighbour():
    # The fairness invariant: whenever the hero has any steppable
    # neighbour, at least one of them is never kindled, for every
    # rotation of the pattern.
    for salt in range(64):
        zones = set(choose_ember_zones((10, 10), BLOCK, set(), salt))
        assert NEIGHBOURS - zones, salt
    # Corridor: only the two horizontal neighbours are steppable.
    # Both are cardinal, so one must be spared — the hero can
    # always step sideways out of the cross.
    walkable = {(10, 10), (11, 10), (9, 10)}
    for salt in range(16):
        zones = set(choose_ember_zones((10, 10), walkable, set(), salt))
        assert (walkable - {(10, 10)}) - zones, salt


def test_zones_never_use_blocked_tiles_and_cornered_hero():
    blocked = {(11, 10), (10, 11)}
    for salt in range(16):
        zones = set(choose_ember_zones((10, 10), BLOCK, blocked, salt))
        assert not zones & blocked
        assert (NEIGHBOURS - blocked) - zones, salt
    # No steppable neighbour at all: only the hero's tile is
    # kindled (the hero is cornered by geometry, not by the zones).
    assert choose_ember_zones((10, 10), {(10, 10)}, set(), 3) == ((10, 10),)


def test_zones_are_deterministic_and_rotate_with_salt():
    first = choose_ember_zones((10, 10), BLOCK, set(), 5)
    assert first == choose_ember_zones((10, 10), BLOCK, set(), 5)
    patterns = {
        choose_ember_zones((10, 10), BLOCK, set(), salt)
        for salt in range(8)
    }
    assert len(patterns) > 1


# -- game flow -----------------------------------------------------------------


def test_wind_up_telegraphs_before_any_damage():
    game, boss = embermancer_game()
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True
    assert boss.ember_marks
    assert game.player.position in boss.ember_marks
    assert game.player.hp == hp_before
    assert game.boss_danger_tiles() == list(boss.ember_marks)
    assert any("hatched tiles" in line for line in game.log)


def test_eruption_damages_only_a_hero_on_a_kindled_tile():
    game, boss = embermancer_game()
    game._boss_mechanics_turn(boss)  # wind-up: hero tile is kindled
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True  # eruption
    expected = max(
        1, boss.attack + 2 - game.player.effective_defense
    )
    assert game.player.hp == hp_before - expected
    assert boss.ember_marks == ()
    assert boss.boss_special_cooldown == ZONE_COOLDOWN
    assert game.boss_danger_tiles() == []

    game, boss = embermancer_game()
    game._boss_mechanics_turn(boss)  # wind-up
    zones = set(boss.ember_marks)
    escape = next(tile for tile in NEIGHBOURS if tile not in zones)
    game.player.position = escape
    hp_before = game.player.hp
    assert game._boss_mechanics_turn(boss) is True  # eruption
    assert game.player.hp == hp_before
    assert any("empty floor" in line for line in game.log)


def test_zones_recur_only_after_the_cooldown():
    game, boss = embermancer_game()
    game._boss_mechanics_turn(boss)  # wind-up
    game._boss_mechanics_turn(boss)  # eruption
    for _ in range(ZONE_COOLDOWN):
        assert game._boss_mechanics_turn(boss) is False
        assert boss.ember_marks == ()
    assert game._boss_mechanics_turn(boss) is True
    assert boss.ember_marks


def test_phase_transition_and_telegraph_clear_cancel_zones():
    game, boss = embermancer_game()
    game._boss_mechanics_turn(boss)  # wind-up
    assert boss.ember_marks
    boss.hp = boss.max_hp * 2 // 3
    assert game._boss_mechanics_turn(boss) is True  # phase change
    assert boss.boss_phase == 2
    assert boss.ember_marks == ()
    # The stun funnel clears through the same helper.
    boss.ember_marks = ((10, 10),)
    game._clear_boss_telegraph(boss)
    assert boss.ember_marks == ()


def test_embermancer_phase_adds_are_its_kindling():
    game, boss = embermancer_game()
    boss.hp = boss.max_hp * 2 // 3
    assert game._boss_mechanics_turn(boss) is True
    adds = [e for e in game.enemies if not e.is_boss]
    assert [e.key for e in adds] == ["ember_imp", "ember_imp"]


def test_zones_are_deterministic_for_a_fixed_fight_state():
    zones = []
    for _ in range(2):
        game, boss = embermancer_game()
        game._boss_mechanics_turn(boss)
        zones.append(boss.ember_marks)
    assert zones[0] == zones[1]


# -- enrage: applies normally, defers behind kindled zones ---------------------


def test_enrage_applies_to_the_embermancer_unlike_the_revenant():
    _game, boss = embermancer_game()
    boss.hp = boss.max_hp // 2
    assert enrage_ready(boss)
    attack_before, defense_before = boss.attack, boss.defense
    ranged_before = boss.ranged_attack
    assert trigger_enrage(boss)
    assert boss.boss_enrage_triggered
    assert not boss.boss_enrage_pending
    assert boss.attack == attack_before + ENRAGE_ATTACK_BONUS
    assert boss.ranged_attack == ranged_before + ENRAGE_ATTACK_BONUS
    assert boss.defense == defense_before + ENRAGE_DEFENSE_BONUS
    # Exactly once.
    assert not trigger_enrage(boss)


def test_enrage_defers_while_ember_zones_are_kindled():
    game, boss = embermancer_game()
    game._boss_mechanics_turn(boss)  # wind-up: zones pending
    assert boss.ember_marks
    # Keep the fight in phase 3 so the eruption itself, not a
    # phase transition, is what spends the zones below.
    boss.boss_phase = 3
    assert telegraph_in_flight(boss)
    boss.hp = boss.max_hp // 2
    attack_before = boss.attack
    assert trigger_enrage(boss)
    # The rage is announced but the buff waits: the eruption must
    # resolve with the pre-rage numbers.
    assert boss.boss_enrage_pending
    assert boss.attack == attack_before
    # The eruption spends the zones; the deferred buff then lands.
    game._boss_mechanics_turn(boss)
    assert boss.ember_marks == ()
    assert not telegraph_in_flight(boss)
    assert apply_pending_enrage(boss)
    assert boss.attack == attack_before + ENRAGE_ATTACK_BONUS


# -- save / load -----------------------------------------------------------------


def test_ember_marks_save_roundtrip_legacy_and_corrupt():
    game, boss = embermancer_game()
    game._boss_mechanics_turn(boss)  # wind-up: zones pending
    data = copy.deepcopy(game.to_save_data())
    loaded = Game.from_save_data(copy.deepcopy(data))
    loaded_boss = loaded.living_boss()
    assert loaded_boss.ember_marks == boss.ember_marks
    assert loaded.boss_danger_tiles() == game.boss_danger_tiles()

    # Legacy save: the field absent loads as no zones pending.
    legacy = copy.deepcopy(data)
    for enemy in legacy["enemies"]:
        enemy.pop("ember_marks", None)
    loaded = Game.from_save_data(legacy)
    assert loaded.living_boss().ember_marks == ()

    # Corrupt: a non-boss (the hero) carrying zones is rejected.
    corrupt = copy.deepcopy(data)
    corrupt["player"]["ember_marks"] = [[10, 10]]
    with pytest.raises(SaveError):
        Game.from_save_data(corrupt)


# -- codex & lore ------------------------------------------------------------------


def test_codex_entry_for_the_embermancer():
    game = Game(seed=42)
    text = "\n".join(game.codex_lines())
    assert "/19 enemies" in text
    # Undiscovered: no name or stats leak, just tier and boss.
    assert "Embermancer" not in text
    game.codex.enemies[EMBERMANCER_KEY] = 1
    text = "\n".join(game.codex_lines())
    assert "Embermancer" in text
    assert "BOSS" in text


def test_embermancer_taunts_exist_in_all_three_languages():
    for lang in ("en", "pt", "es"):
        assert boss_taunt(EMBERMANCER_KEY, "arrival", lang)
        assert boss_taunt(EMBERMANCER_KEY, "defeat", lang)
    assert boss_taunt(EMBERMANCER_KEY, "arrival", "es") != boss_taunt(
        EMBERMANCER_KEY, "arrival", "en"
    )


def test_inspect_describes_the_ember_zones():
    game, boss = embermancer_game()
    boss.position = (11, 10)
    game._boss_mechanics_turn(boss)
    lines = game.inspect_lines()
    assert any("Ember zones" in line for line in lines)
    assert any("erupt next turn" in line for line in lines)
