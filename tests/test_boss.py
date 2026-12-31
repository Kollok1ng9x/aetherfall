"""Tests for the fifth-level bosses guarding the stairs."""

import copy

import aetherfall.main as main_module
from aetherfall.core.ranged import distance
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status, get_status
from aetherfall.main import Game, load_enemy_templates, status_template


def game_on_level(level, seed=42):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def test_boss_spawns_only_every_fifth_level():
    for level in (1, 4, 6, 9):
        game = game_on_level(level)
        assert game.boss_enemy() is None
        assert all(not enemy.is_boss for enemy in game.enemies)
    rotation = {
        5: ("aether_warden", "Aether Warden"),
        10: ("pyre_tyrant", "Pyre Tyrant"),
        15: ("frost_revenant", "Rime Revenant"),
        20: ("null_sovereign", "Null Sovereign"),
        # Final-boss floors do not consume a rotation slot, so the
        # five-boss cycle continues Herald, Embermancer, Warden,
        # Tyrant, Revenant, Herald, Embermancer.
        25: ("gloom_herald", "Gloom Herald"),
        30: ("embermancer", "Embermancer"),
        35: ("aether_warden", "Aether Warden"),
        45: ("pyre_tyrant", "Pyre Tyrant"),
        50: ("frost_revenant", "Rime Revenant"),
        55: ("gloom_herald", "Gloom Herald"),
        65: ("embermancer", "Embermancer"),
    }
    for level, (key, name) in rotation.items():
        game = game_on_level(level)
        bosses = [enemy for enemy in game.enemies if enemy.is_boss]
        assert len(bosses) == 1
        # Bosses rotate by boss_cycle: Warden, Tyrant, Revenant,
        # Herald, Embermancer, ...
        assert bosses[0].key == key
        assert bosses[0].name == name

        assert not bosses[0].is_elite


def test_boss_placement_is_near_stairs_and_never_shares_a_tile():
    game = game_on_level(5)
    boss = game.living_boss()
    assert boss is not None
    assert boss.position != game.stairs
    assert boss.position != game.player.position
    assert distance(boss.position, game.stairs) <= 6
    living_positions = [game.player.position] + [
        enemy.position for enemy in game.enemies if enemy.is_alive
    ]
    assert len(living_positions) == len(set(living_positions))
    assert boss.position not in {item.position for item in game.items}
    assert game.stairs not in {item.position for item in game.items}


def test_boss_generation_is_deterministic_and_scales_gently():
    first = game_on_level(5, seed=123)
    second = game_on_level(5, seed=123)
    assert first.boss_enemy().position == second.boss_enemy().position
    assert first.boss_enemy().hp == second.boss_enemy().hp == 48
    assert [e.position for e in first.enemies] == [
        e.position for e in second.enemies
    ]

    # Level 10 is the Pyre Tyrant: lower base HP than the Warden but
    # heavier melee, shorter range, and stun instead of poison, so
    # the second boss fight plays differently without a stat wall
    # (44 + 10 HP, 9 + 1 attack, 6 + 1 ranged on Normal).
    tenth = game_on_level(10, seed=123)
    tyrant = tenth.boss_enemy()
    assert tyrant.key == "pyre_tyrant"
    assert tyrant.max_hp == 54
    assert tyrant.attack == first.boss_enemy().attack + 2
    assert tyrant.effective_ranged_attack == (
        first.boss_enemy().effective_ranged_attack
    )
    assert tyrant.ranged_range < first.boss_enemy().ranged_range
    assert tyrant.defense > first.boss_enemy().defense
    assert tyrant.inflicts_status is not None
    assert tyrant.inflicts_status.key == "stun"

    # Level 15 is the Rime Revenant: longest range of any boss and
    # a freezing lance, paid for with lighter melee/ranged hits than
    # the Warden at the same growth (46 + 2 * 10 HP, 7 + 3 attack,
    # 5 + 3 ranged on Normal).
    fifteenth = game_on_level(15, seed=123)
    revenant = fifteenth.boss_enemy()
    assert revenant.key == "frost_revenant"
    assert revenant.max_hp == 66
    assert revenant.attack == first.boss_enemy().attack + 1
    assert revenant.ranged_range > first.boss_enemy().ranged_range
    assert revenant.ranged_range > tyrant.ranged_range
    assert revenant.effective_ranged_attack == (
        first.boss_enemy().effective_ranged_attack
    )
    assert revenant.inflicts_status is not None
    assert revenant.inflicts_status.key == "frozen"
    assert not revenant.boss_phase_triggered

    # Level 20 with the final boss opted out is a cycle floor:
    # the rotation's fourth slot, the Gloom Herald, with the usual
    # growth (it holds depth 20 by default, see test_endgame).
    twentieth = Game(seed=123, final_boss=False)
    twentieth.level = 20
    twentieth._generate_level()
    assert twentieth.boss_enemy().key == "gloom_herald"
    assert twentieth.boss_enemy().max_hp == 80  # 50 + 3 * 10
    assert twentieth.boss_enemy().attack == 11  # 7 + 4 growth


def test_boss_seals_stairs_without_spending_a_turn_then_unblocks():
    game = game_on_level(5)
    boss = game.living_boss()
    game.player.position = game.stairs
    turn_before = game.turn_count
    game.descend()
    assert game.level == 5
    assert game.turn_count == turn_before
    assert any("ward seals the stairs" in message for message in game.log)

    arrows_before = game.arrow_count()
    boss.hp = 0
    game.descend()
    assert game.level == 6
    assert any("stair ward breaks" in message for message in game.log)
    # The reward itself waits in the boss chest on the boss's tile
    # (see test_leveling.py); opening it pays arrows and potions.
    game.level = 5
    game._generate_level()
    boss = game.living_boss()
    boss.hp = 0
    game._check_boss_defeat()
    assert game.boss_chest is not None
    game.player.position = game.boss_chest["position"]
    game._pick_up_items()
    assert game.arrow_count() == arrows_before + 6
    assert game.inventory["greater_health_potion"] >= 1
    assert game.inventory["regeneration_potion"] >= 1


def test_boss_reward_is_granted_once_when_killed_in_melee():
    game = game_on_level(5)
    boss = game.living_boss()
    boss.hp = 1
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    game.enemies = [boss]
    game.player_move(1, 0)
    assert not boss.is_alive
    # One chest, created exactly once, however often defeat is
    # re-checked; opening it (stepping on) also pays exactly once.
    assert game.boss_chest is not None
    chest = game.boss_chest
    game._check_boss_defeat()
    assert game.boss_chest is chest
    arrows_before = game.arrow_count()
    game.player.position = chest["position"]
    game._pick_up_items()
    assert game.arrow_count() == arrows_before + 6
    game._pick_up_items()
    assert game.arrow_count() == arrows_before + 6


def test_boss_save_load_preserves_identity_state_and_blocking():
    game = game_on_level(5)
    boss = game.living_boss()
    boss.hp -= 7
    boss.aiming = True
    apply_status(boss, status_template("poison"))
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded_boss = loaded.living_boss()
    assert loaded_boss is not None
    assert loaded_boss.key == "aether_warden"
    assert loaded_boss.is_boss
    assert loaded_boss.hp == boss.hp
    assert loaded_boss.aiming
    assert get_status(loaded_boss, "poison") is not None

    loaded.player.position = loaded.stairs
    turn_before = loaded.turn_count
    loaded.descend()
    assert loaded.level == 5
    assert loaded.turn_count == turn_before

    loaded_boss.hp = 0
    arrows_before = loaded.arrow_count()
    loaded._check_boss_defeat()
    assert loaded.boss_chest is not None
    loaded.player.position = loaded.boss_chest["position"]
    loaded._pick_up_items()
    assert loaded.arrow_count() == arrows_before + 6
    loaded.player.position = loaded.stairs
    loaded.descend()
    assert loaded.level == 6


def test_tyrant_seals_stairs_rewards_and_save_loads_like_the_warden():
    game = game_on_level(10)
    boss = game.living_boss()
    assert boss is not None and boss.key == "pyre_tyrant"
    boss.hp -= 9
    boss.aiming = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded_boss = loaded.living_boss()
    assert loaded_boss is not None
    assert loaded_boss.key == "pyre_tyrant"
    assert loaded_boss.name == "Pyre Tyrant"
    assert loaded_boss.is_boss and not loaded_boss.is_elite
    assert loaded_boss.hp == boss.hp
    assert loaded_boss.aiming
    assert loaded_boss.inflicts_status is not None
    assert loaded_boss.inflicts_status.key == "stun"

    loaded.player.position = loaded.stairs
    turn_before = loaded.turn_count
    loaded.descend()
    assert loaded.level == 10
    assert loaded.turn_count == turn_before
    assert any(
        "Pyre Tyrant's ward seals the stairs" in message
        for message in loaded.log
    )

    arrows_before = loaded.arrow_count()
    loaded_boss.hp = 0
    loaded._check_boss_defeat()
    assert loaded.boss_chest is not None
    loaded.player.position = loaded.boss_chest["position"]
    loaded._pick_up_items()
    assert loaded.arrow_count() == arrows_before + 6
    assert any("stair ward breaks" in message for message in loaded.log)
    loaded.player.position = loaded.stairs
    loaded.descend()
    assert loaded.level == 11


def test_bosses_never_spawn_in_the_normal_pool():
    for level in (1, 2, 3, 4, 6, 7, 8, 9, 11, 14, 16, 19):
        game = game_on_level(level, seed=7)
        assert all(
            enemy.key not in (
                "aether_warden", "pyre_tyrant", "frost_revenant",
                "null_sovereign",
            )

            for enemy in game.enemies
        ), level


def test_fallback_templates_match_data_bosses(monkeypatch):
    data_bosses = {
        key: template
        for key, template in load_enemy_templates().items()
        if template.get("boss")
    }
    monkeypatch.setattr(main_module, "_load_data", lambda filename: None)
    fallback_bosses = {
        key: template
        for key, template in load_enemy_templates().items()
        if template.get("boss")
    }
    assert fallback_bosses == data_bosses


def test_revenant_gravefrost_shatters_once_at_half_hp():
    game = game_on_level(15)
    boss = game.living_boss()
    assert boss is not None and boss.key == "frost_revenant"
    game.enemies = [boss]
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    apply_status(boss, status_template("poison"))
    boss.aiming = True
    attack_before = boss.attack
    ranged_before = boss.effective_ranged_attack
    # Just above half: no phase yet.
    boss.hp = boss.max_hp // 2 + 1
    game._check_boss_defeat()
    assert not boss.boss_phase_triggered
    assert boss.attack == attack_before
    # A melee blow crossing the threshold shatters the shell:
    # poison shed, steadied, aim broken, +2 attack/ranged, logged.
    boss.hp = boss.max_hp // 2 + 1
    game.player.attack = 5  # 4 damage through defense: crosses, not kills
    game.player.weapon_bonus = 0
    game.player_move(1, 0)
    assert boss.is_alive
    assert boss.boss_phase_triggered
    # +2 gravefrost, +1 more from the boss-mechanics phase-2
    # transition the same blow triggered (core/boss_mechanics.py).
    assert boss.attack == attack_before + 3
    assert boss.effective_ranged_attack == ranged_before + 2
    assert get_status(boss, "poison") is None
    # Set to 2 at shatter; the enemy phase that followed the blow
    # already ticked it to 1, covering the hero's next action.
    assert boss.stun_immunity >= 1
    assert not boss.aiming
    assert any("gravefrost shell shatters" in m for m in game.log)
    # Exactly once: further checks never re-apply the bonus.
    game._check_boss_defeat()
    assert boss.attack == attack_before + 3
    assert sum("gravefrost shell shatters" in m for m in game.log) == 1


def test_revenant_killed_outright_never_triggers_gravefrost():
    game = game_on_level(15)
    boss = game.living_boss()
    game.enemies = [boss]
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    boss.hp = 1
    attack_before = boss.attack
    game.player_move(1, 0)
    assert not boss.is_alive
    assert not boss.boss_phase_triggered
    assert boss.attack == attack_before
    assert not any("gravefrost" in m for m in game.log)


def test_revenant_phase_survives_save_load_and_old_saves_default():
    game = game_on_level(15)
    boss = game.living_boss()
    boss.hp = boss.max_hp // 2
    game._check_boss_defeat()
    assert boss.boss_phase_triggered
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded_boss = loaded.living_boss()
    assert loaded_boss is not None
    assert loaded_boss.key == "frost_revenant"
    assert loaded_boss.boss_phase_triggered
    assert loaded_boss.attack == boss.attack
    assert loaded_boss.inflicts_status is not None
    assert loaded_boss.inflicts_status.key == "frozen"
    # No re-trigger after load.
    loaded._check_boss_defeat()
    assert loaded_boss.attack == boss.attack
    # Older saves omit the field and load untriggered.
    data = copy.deepcopy(game.to_save_data())
    for enemy in data["enemies"]:
        enemy.pop("boss_phase_triggered", None)
    legacy = Game.from_save_data(data)
    assert legacy.living_boss().boss_phase_triggered is False
    # A phase flag on a non-boss is corrupt.
    data = copy.deepcopy(game.to_save_data())
    for enemy in data["enemies"]:
        if not enemy["is_boss"]:
            enemy["boss_phase_triggered"] = True
            break
    try:
        Game.from_save_data(data)
    except SaveError as error:
        assert "boss phase" in str(error)
    else:  # pragma: no cover - the load above must fail
        raise AssertionError("non-boss phase flag was accepted")


def test_revenant_inspect_states_gravefrost_before_and_after():
    game = game_on_level(15)
    boss = game.living_boss()
    game.enemies = [boss]
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    game._update_fov()
    game.inspected = boss
    lines = game.inspect_lines()
    assert any("Gravefrost: at half HP" in line for line in lines)
    boss.hp = boss.max_hp // 2
    game._check_boss_defeat()
    lines = game.inspect_lines()
    assert any("shell shattered" in line for line in lines)
