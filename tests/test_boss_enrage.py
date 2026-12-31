"""Tests for the one-time half-HP boss enrage (core/boss_enrage.py)."""

import copy

from aetherfall.core.boss_enrage import (
    ENRAGE_ATTACK_BONUS,
    ENRAGE_DEFENSE_BONUS,
    apply_pending_enrage,
    enrage_ready,
    telegraph_in_flight,
    trigger_enrage,
)
from aetherfall.core.boss_mechanics import SLAM, SLAM_DAMAGE_BONUS
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status
from aetherfall.main import Game, status_template


def make_boss(hp=48, max_hp=48, **overrides):
    fields = {
        "name": "Aether Warden",
        "hp": hp,
        "max_hp": max_hp,
        "attack": 8,
        "defense": 1,
        "speed": 7,
        "key": "aether_warden",
        "ranged_attack": 7,
        "is_boss": True,
    }
    fields.update(overrides)
    return Fighter(**fields)


def game_on_level(level, seed=42, **kwargs):
    game = Game(seed=seed, **kwargs)
    game.level = level
    game._generate_level()
    return game


def boss_game(level=5, seed=42):
    """An open-arena boss fight, mechanics only (after test_boss.py)."""
    game = game_on_level(level, seed=seed)
    boss = game.living_boss()
    assert boss is not None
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
    return game, boss


# -- Pure rules ------------------------------------------------------


def test_trigger_at_half_hp_applies_buff():
    boss = make_boss(hp=24)  # exactly half of 48
    assert enrage_ready(boss)
    assert trigger_enrage(boss)
    assert boss.boss_enrage_triggered
    assert not boss.boss_enrage_pending
    assert boss.attack == 8 + ENRAGE_ATTACK_BONUS
    assert boss.ranged_attack == 7 + ENRAGE_ATTACK_BONUS
    assert boss.defense == 1 + ENRAGE_DEFENSE_BONUS


def test_jump_from_60_to_40_percent_triggers():
    boss = make_boss(hp=29)  # ~60%: not yet
    assert not enrage_ready(boss)
    boss.hp = 19  # one big hit to ~40%
    assert enrage_ready(boss)
    assert trigger_enrage(boss)
    assert boss.attack == 8 + ENRAGE_ATTACK_BONUS


def test_above_half_and_dead_bosses_never_trigger():
    boss = make_boss(hp=25)
    assert not trigger_enrage(boss)
    assert boss.attack == 8 and boss.defense == 1
    # A blow that kills outright leaves nothing to rage.
    boss.hp = 0
    assert not enrage_ready(boss)
    assert not trigger_enrage(boss)
    assert not boss.boss_enrage_triggered


def test_enrage_triggers_exactly_once():
    boss = make_boss(hp=20)
    assert trigger_enrage(boss)
    stats = (boss.attack, boss.ranged_attack, boss.defense)
    assert not trigger_enrage(boss)
    assert (boss.attack, boss.ranged_attack, boss.defense) == stats


def test_non_bosses_and_elites_never_enrage():
    plain = make_boss(hp=5, is_boss=False, key="goblin_skirmisher")
    assert not enrage_ready(plain)
    assert not trigger_enrage(plain)
    elite = make_boss(hp=5, is_boss=False, is_elite=True, key="cultist")
    assert not trigger_enrage(elite)
    assert elite.attack == 8 and elite.defense == 1


def test_revenant_is_excluded_gravefrost_is_its_enrage():
    revenant = make_boss(key="frost_revenant", name="Rime Revenant", hp=10)
    assert not enrage_ready(revenant)
    assert not trigger_enrage(revenant)
    assert not revenant.boss_enrage_triggered


def test_melee_only_boss_keeps_no_ranged_attack():
    tyrant = make_boss(key="pyre_tyrant", hp=20, ranged_attack=None)
    assert trigger_enrage(tyrant)
    assert tyrant.ranged_attack is None
    assert tyrant.attack == 8 + ENRAGE_ATTACK_BONUS
    assert tyrant.defense == 1 + ENRAGE_DEFENSE_BONUS


def test_telegraph_in_flight_defers_the_buff():
    for ready in ("telegraph", "marks", "aim"):
        boss = make_boss(hp=20)
        if ready == "telegraph":
            boss.boss_telegraph_kind = SLAM
            boss.boss_telegraph_target = (10, 10)
        elif ready == "marks":
            boss.key = "gloom_herald"
            boss.herald_marks = ((10, 10), (11, 10))
        else:
            boss.aiming = True
        assert telegraph_in_flight(boss)
        # The rage triggers and is announced, but the promised
        # attack keeps the pre-rage numbers.
        assert trigger_enrage(boss)
        assert boss.boss_enrage_triggered and boss.boss_enrage_pending
        assert boss.attack == 8 and boss.ranged_attack == 7
        assert boss.defense == 1
        assert not apply_pending_enrage(boss)
        # Once the special has resolved, the buff lands — once.
        boss.boss_telegraph_kind = ""
        boss.herald_marks = ()
        boss.aiming = False
        assert apply_pending_enrage(boss)
        assert not boss.boss_enrage_pending
        assert boss.attack == 8 + ENRAGE_ATTACK_BONUS
        assert boss.ranged_attack == 7 + ENRAGE_ATTACK_BONUS
        assert boss.defense == 1 + ENRAGE_DEFENSE_BONUS
        assert not apply_pending_enrage(boss)


def test_apply_pending_without_a_trigger_is_a_noop():
    boss = make_boss(hp=20)
    assert not apply_pending_enrage(boss)
    assert boss.attack == 8 and boss.defense == 1


# -- In game ---------------------------------------------------------


def test_warden_enrages_on_the_melee_blow_that_crosses_half():
    game = game_on_level(5)
    boss = game.living_boss()
    assert boss is not None and boss.key == "aether_warden"
    game.enemies = [boss]
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    # Already in phase 2, so the blow below is the only escalation.
    boss.boss_phase = 2
    boss.hp = boss.max_hp // 2 + 1
    attack_before, defense_before = boss.attack, boss.defense
    game.player.attack = 5
    game.player.weapon_bonus = 0
    game.player_move(1, 0)
    assert boss.is_alive
    assert boss.boss_enrage_triggered and not boss.boss_enrage_pending
    assert boss.attack == attack_before + ENRAGE_ATTACK_BONUS
    assert boss.defense == defense_before + ENRAGE_DEFENSE_BONUS
    rage_lines = [m for m in game.log if "flies into a rage" in m]
    assert len(rage_lines) == 1 and boss.name in rage_lines[0]
    # Exactly once: later checks never re-apply or re-announce.
    game._check_boss_defeat()
    assert boss.attack == attack_before + ENRAGE_ATTACK_BONUS
    assert sum("flies into a rage" in m for m in game.log) == 1


def test_poison_tick_crossing_half_triggers_enrage():
    game, boss = boss_game(5)
    assert boss.key == "aether_warden"
    boss.boss_phase = 2  # no phase transition muddies the numbers
    boss.hp = boss.max_hp // 2 + 1  # one poison tick crosses half
    apply_status(boss, status_template("poison"))
    attack_before, defense_before = boss.attack, boss.defense
    game._enemy_turns()
    assert boss.is_alive and boss.hp * 2 <= boss.max_hp
    assert boss.boss_enrage_triggered and not boss.boss_enrage_pending
    assert boss.attack == attack_before + ENRAGE_ATTACK_BONUS
    assert boss.defense == defense_before + ENRAGE_DEFENSE_BONUS
    assert any("flies into a rage" in m for m in game.log)


def test_wound_up_slam_lands_unbuffed_then_the_rage_lands():
    game, boss = boss_game(5)
    boss.boss_phase = 2
    boss.hp = boss.max_hp // 2  # at half, with a slam already wound up
    boss.boss_telegraph_kind = SLAM
    boss.boss_telegraph_target = game.player.position
    attack_before, defense_before = boss.attack, boss.defense
    game._check_boss_enrage()
    assert boss.boss_enrage_triggered and boss.boss_enrage_pending
    assert boss.attack == attack_before  # the promise is unchanged
    hero_hp_before = game.player.hp
    game._resolve_boss_special(boss)
    expected = max(
        1,
        attack_before + SLAM_DAMAGE_BONUS - game.player.effective_defense,
    )
    assert game.player.hp == hero_hp_before - expected
    assert boss.attack == attack_before  # still unbuffed in flight
    # The boss's next mechanics turn lands the deferred buff.
    game._boss_mechanics_turn(boss)
    assert not boss.boss_enrage_pending
    assert boss.attack == attack_before + ENRAGE_ATTACK_BONUS
    assert boss.defense == defense_before + ENRAGE_DEFENSE_BONUS


def test_enrage_survives_save_load_and_old_saves_default():
    game = game_on_level(5)
    boss = game.living_boss()
    assert boss is not None
    boss.hp = boss.max_hp // 2
    game._check_boss_defeat()
    assert boss.boss_enrage_triggered
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded_boss = loaded.living_boss()
    assert loaded_boss is not None
    assert loaded_boss.boss_enrage_triggered
    assert not loaded_boss.boss_enrage_pending
    assert loaded_boss.attack == boss.attack
    assert loaded_boss.defense == boss.defense
    # No re-trigger after load.
    loaded._check_boss_defeat()
    assert loaded_boss.attack == boss.attack
    # Older saves omit both fields and load untriggered.
    data = copy.deepcopy(game.to_save_data())
    for enemy in data["enemies"]:
        enemy.pop("boss_enrage_triggered", None)
        enemy.pop("boss_enrage_pending", None)
    legacy = Game.from_save_data(data)
    assert legacy.living_boss().boss_enrage_triggered is False
    assert legacy.living_boss().boss_enrage_pending is False
    # An enrage flag on a non-boss is corrupt.
    data = copy.deepcopy(game.to_save_data())
    for enemy in data["enemies"]:
        if not enemy["is_boss"]:
            enemy["boss_enrage_triggered"] = True
            break
    try:
        Game.from_save_data(data)
    except SaveError as error:
        assert "boss enrage" in str(error)
    else:  # pragma: no cover - the load above must fail
        raise AssertionError("non-boss enrage flag was accepted")
    # A deferred buff without a trigger is corrupt too.
    data = copy.deepcopy(game.to_save_data())
    for enemy in data["enemies"]:
        if enemy["is_boss"]:
            enemy["boss_enrage_triggered"] = False
            enemy["boss_enrage_pending"] = True
            break
    try:
        Game.from_save_data(data)
    except SaveError as error:
        assert "never triggered" in str(error)
    else:  # pragma: no cover - the load above must fail
        raise AssertionError("pending-without-trigger was accepted")


def test_deferred_enrage_survives_save_load():
    game, boss = boss_game(5)
    boss.hp = boss.max_hp // 2
    boss.boss_telegraph_kind = SLAM
    boss.boss_telegraph_target = game.player.position
    game._check_boss_enrage()
    assert boss.boss_enrage_pending
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded_boss = loaded.living_boss()
    assert loaded_boss is not None
    assert loaded_boss.boss_enrage_triggered
    assert loaded_boss.boss_enrage_pending
    assert loaded_boss.attack == boss.attack


def test_inspect_states_the_enrage_before_and_after():
    game = game_on_level(5)
    boss = game.living_boss()
    assert boss is not None
    game.enemies = [boss]
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    game._update_fov()
    game.inspected = boss
    lines = game.inspect_lines()
    assert any("Enrage: at half HP" in line for line in lines)
    boss.hp = boss.max_hp // 2
    game._check_boss_defeat()
    lines = game.inspect_lines()
    assert any("Enrage: spent" in line for line in lines)


def test_enrage_log_line_names_the_boss_in_spanish_and_portuguese():
    for lang, phrase in (("es", "entra en furia"), ("pt", "entra em fúria")):
        game = game_on_level(5, lang=lang)
        boss = game.living_boss()
        assert boss is not None
        boss.hp = boss.max_hp // 2
        game._check_boss_enrage()
        lines = [m for m in game.log if phrase in m]
        assert len(lines) == 1 and boss.name in lines[0]
