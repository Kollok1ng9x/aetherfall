"""Validation tests for the JSON data files contributors edit."""

import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def load(name):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def test_enemies_have_required_fields():
    enemies = load("enemies.json")
    statuses = load("status_effects.json")
    assert len(enemies) >= 8
    for key, enemy in enemies.items():
        assert enemy["name"], key
        assert enemy["hp"] > 0, key
        assert enemy["attack"] > 0, key
        assert enemy["defense"] >= 0, key
        assert enemy["speed"] > 0, key
        assert enemy["tier"] in (1, 2, 3), key
        assert len(enemy["color"]) == 3, key
        assert all(0 <= channel <= 255 for channel in enemy["color"]), key
        if "ranged_range" in enemy:
            assert enemy["ranged_range"] >= 2, key
            assert enemy.get("ranged_attack", enemy["attack"]) > 0, key
        if "status_on_hit" in enemy:
            assert enemy["status_on_hit"] in statuses, key


def test_enemy_tiers_cover_early_and_late_game():
    tiers = {enemy["tier"] for enemy in load("enemies.json").values()}
    assert tiers == {1, 2, 3}


def test_skeleton_archer_is_ranged_and_slime_poisons():
    enemies = load("enemies.json")
    assert enemies["skeleton_archer"]["ranged_range"] >= 2
    assert enemies["slime"]["status_on_hit"] == "poison"


def test_items_have_required_fields():
    items = load("items.json")
    statuses = load("status_effects.json")
    assert "health_potion" in items
    assert "short_bow" in items
    assert "arrows" in items
    assert "stun_bomb" in items
    assert "blink_scroll" in items
    assert "frost_bomb" in items
    assert "brass_key" in items
    assert "smoke_bomb" in items
    assert any(item["kind"] == "armor" for item in items.values())
    assert any(item["kind"] == "melee_weapon" for item in items.values())
    for key, item in items.items():
        assert item["name"], key
        assert item["kind"] in (
            "potion", "weapon", "ammo", "armor", "bomb", "melee_weapon",
            "scroll", "key", "smoke", "consumable", "amulet",
        ), key
        assert len(item["color"]) == 3, key
        assert all(0 <= channel <= 255 for channel in item["color"]), key
        if item["kind"] == "potion":
            assert (
                item["heal"] > 0
                or "grants_status" in item
                or "cures_status" in item
            ), key
        if item["kind"] == "weapon":
            assert item["damage"] > 0, key
            assert item["range"] >= 2, key
        if item["kind"] == "ammo":
            assert item["amount"] > 0, key
        if item["kind"] == "armor":
            assert item["defense_bonus"] > 0, key
        if item["kind"] == "melee_weapon":
            assert item["attack_bonus"] > 0, key
        if item["kind"] == "amulet":
            assert item["passive"], key
        if item["kind"] == "scroll":
            assert item["effect"], key
        if item["kind"] == "smoke":
            assert item["smoke_turns"] > 0, key
        if item["kind"] == "bomb":
            assert item["range"] >= 2, key
            assert item["status_on_hit"] in statuses, key
        if "status_on_hit" in item:
            assert item["status_on_hit"] in statuses, key
        if "cures_status" in item:
            assert item["cures_status"] in statuses, key
        if "grants_status" in item:
            assert item["grants_status"] in statuses, key


def test_status_effects_have_required_fields():
    statuses = load("status_effects.json")
    assert "poison" in statuses
    assert "regeneration" in statuses
    assert "stun" in statuses
    for key, status in statuses.items():
        assert status["name"], key
        assert (
            status.get("damage_per_turn", 0) > 0
            or status.get("healing_per_turn", 0) > 0
            or status.get("skips_turn")
            or status.get("defense_delta", 0) != 0
            or status.get("foes_half_pace")
            or status.get("reflect_damage", 0) > 0
            or status.get("attack_delta", 0) != 0
        ), key
        assert status["duration"] > 0, key
    assert statuses["regeneration"]["healing_per_turn"] > 0
    assert statuses["stun"]["skips_turn"] is True
    assert statuses["stun"]["duration"] == 1


def test_cultist_stuns_and_stun_bomb_inflicts_stun():
    enemies = load("enemies.json")
    items = load("items.json")
    assert enemies["cultist"]["status_on_hit"] == "stun"
    assert items["stun_bomb"]["status_on_hit"] == "stun"


def test_four_rotating_bosses_are_defined_with_existing_systems():
    enemies = load("enemies.json")
    bosses = {key: enemy for key, enemy in enemies.items() if enemy.get("boss")}
    assert list(bosses) == [
        "aether_warden", "pyre_tyrant", "frost_revenant",
        "gloom_herald", "null_sovereign",
    ]
    # boss_cycle fixes the rotation (5 Warden, 10 Tyrant, 15
    # Revenant, 25 Herald); the final boss carries no cycle and
    # holds depth 20 instead, without consuming a rotation slot.
    cycle = [boss for boss in bosses.values() if not boss.get("final_boss")]
    assert [boss["boss_cycle"] for boss in cycle] == [0, 1, 2, 3]
    assert bosses["null_sovereign"]["final_boss"] is True

    warden = bosses["aether_warden"]
    assert warden["ranged_range"] >= 2
    assert warden["status_on_hit"] == "poison"
    tyrant = bosses["pyre_tyrant"]
    assert tyrant["ranged_range"] >= 2
    assert tyrant["status_on_hit"] == "stun"
    # Conservative trade: heavier melee and armor than the Warden,
    # paid for with less HP and a shorter telegraph range.
    assert tyrant["attack"] > warden["attack"]
    assert tyrant["defense"] > warden["defense"]
    assert tyrant["hp"] < warden["hp"]
    assert tyrant["ranged_range"] < warden["ranged_range"]
    revenant = bosses["frost_revenant"]
    assert revenant["status_on_hit"] == "frozen"
    # Conservative trade: the longest telegraph range of any boss,
    # paid for with the lightest melee and ranged hits.
    assert revenant["ranged_range"] > warden["ranged_range"]
    assert revenant["attack"] < warden["attack"]
    assert revenant["ranged_attack"] < tyrant["ranged_attack"]
    assert revenant["hp"] < warden["hp"]
    herald = bosses["gloom_herald"]
    assert herald["ranged_range"] >= 2
    # The Herald's threat is its gloom marks, not a status: it is
    # the tankiest cycle boss (most HP, joint-best armor) and pays
    # for it with the joint-lightest melee and no status on hit.
    assert "status_on_hit" not in herald
    assert herald["hp"] > warden["hp"]
    assert herald["defense"] >= tyrant["defense"]
    assert herald["attack"] <= warden["attack"]


def test_ember_imp_is_ranged_poison_from_data_alone():
    imp = load("enemies.json")["ember_imp"]
    assert imp["tier"] == 2
    assert imp["ranged_range"] >= 2
    assert imp["ranged_attack"] > 0
    assert imp["status_on_hit"] == "poison"
    assert not imp.get("boss")


def test_traps_have_required_fields():
    traps = load("traps.json")
    statuses = load("status_effects.json")
    assert "spike_trap" in traps
    assert "snare_trap" in traps
    for key, trap in traps.items():
        assert trap["name"], key
        assert len(trap["glyph"]) == 1, key
        assert len(trap["color"]) == 3, key
        assert all(0 <= channel <= 255 for channel in trap["color"]), key
        assert trap.get("damage", 0) > 0 or "status_on_hit" in trap or trap.get("effect") in ("dart", "alarm", "teleport"), key
        if "status_on_hit" in trap:
            assert trap["status_on_hit"] in statuses, key
    assert traps["spike_trap"]["damage"] > 0
    assert traps["snare_trap"]["status_on_hit"] == "stun"


def test_shrines_have_required_fields():
    shrines = load("shrines.json")
    assert "healing_shrine" in shrines
    assert "ward_shrine" in shrines
    assert "forge_shrine" in shrines
    for key, shrine in shrines.items():
        assert shrine["name"], key
        if shrine.get("effect", "heal") == "heal":
            assert 0 < shrine["heal_fraction"] <= 1, key
        elif shrine["effect"] == "ward":
            assert 1 <= shrine["ward_turns"] <= 5, key
        else:
            assert shrine["effect"] == "forge", key
            assert shrine["forge_base_cost"] > 0, key
            assert shrine["forge_cost_per_level"] > 0, key
        assert shrine["min_level"] >= 1, key
        assert 0 <= shrine["chance"] <= 1, key
        assert len(shrine["glyph"]) == 1, key
        assert len(shrine["color"]) == 3, key
        assert all(0 <= channel <= 255 for channel in shrine["color"]), key
    healing = shrines["healing_shrine"]
    assert healing["heal_fraction"] == 0.4
    assert healing["min_level"] == 2
    assert healing["chance"] == 0.5
    assert healing["glyph"] == "&"
    ward = shrines["ward_shrine"]
    assert ward["effect"] == "ward"
    assert ward["ward_turns"] == 3
    assert ward["min_level"] == 2
    assert ward["chance"] == 0.35
    assert ward["glyph"] == "§"
    forge = shrines["forge_shrine"]
    assert forge["effect"] == "forge"
    assert forge["min_level"] == 3
    assert forge["chance"] == 0.3
    assert forge["glyph"] == "†"
    assert forge["forge_base_cost"] == 30
    assert forge["forge_cost_per_level"] == 10


def test_melee_weapons_improve_by_tier():
    items = load("items.json")
    assert items["dagger"]["attack_bonus"] == 1
    assert items["sword"]["attack_bonus"] == 2
    assert items["axe"]["attack_bonus"] == 3


def test_blink_scroll_is_a_scroll_with_blink_effect():
    scroll = load("items.json")["blink_scroll"]
    assert scroll["name"] == "Blink Scroll"
    assert scroll["kind"] == "scroll"
    assert scroll["effect"] == "blink"


def test_enchantments_have_required_fields():
    data = load("enchantments.json")
    enchantments = data["enchantments"]
    assert {"plus_one", "lifesteal", "thorns"} <= set(enchantments)
    for key, enchant in enchantments.items():
        assert enchant["applies_to"], key
        assert set(enchant["applies_to"]) <= {"armor", "melee_weapon"}, key
        assert enchant.get("prefix") or enchant.get("suffix"), key
        assert enchant["weight"] >= 1, key
        assert enchant["min_level"] >= 1, key
        assert enchant["description"], key
        # Conservative traits only: small numbers, never a power curve.
        assert enchant.get("bonus", 0) <= 1, key
        assert enchant.get("lifesteal", 0) <= 1, key
        assert enchant.get("thorns", 0) <= 1, key
    assert enchantments["lifesteal"]["applies_to"] == ["melee_weapon"]
    assert enchantments["thorns"]["applies_to"] == ["armor"]
    drops = data["drops"]
    assert 0 < drops["elite_chance"] < 0.5
    assert drops["elite_min_level"] >= 3
    assert 0 < drops["vault_chance"] < 0.5
    assert drops["vault_min_level"] >= 5


def test_elite_modifiers_have_required_fields():
    items = load("items.json")
    elite = load("elites.json")["elite"]
    assert elite["name_prefix"] == "Elite"
    assert elite["min_level"] == 3
    assert 0 < elite["chance"] < 0.5  # small chance, not every enemy
    assert elite["hp_multiplier"] > 1
    assert elite["attack_bonus"] > 0
    assert elite["ranged_attack_bonus"] > 0
    assert elite["drop_item"] in items
    assert items[elite["drop_item"]]["kind"] == "potion"
    assert elite["marker"]
