"""Reaperbrand: the execute-proc weapon enchantment.

Covers the data definition and parser, the threshold math (at
or under the line vs above it), the roll pool and depth gate it
shares with the Forge Shrine and the Tinker's reroll pool, the
pure proc math (seeded), the in-game proc through the bump and
spear reach funnels, the execution routing through the ordinary
kill path (kill counted, elite drop, boss defeat), the boss
rule (bosses are executed like anyone else — death flows
through the one unified path, phase/enrage checks only look at
a living boss, and the defeat check clears any pending
telegraph), the Tinker write-back clearing the reaper fields
on strip/reroll, and save round-trips.
"""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.enchantments import (
    DEFAULT_ENCHANTMENTS,
    REAPER_STREAM_OFFSET,
    apply_enchantment,
    choose_enchantment,
    enchantment_by_key,
    enchantments_from_templates,
    reaper_can_execute,
    reaper_execute_line,
    roll_reaper_proc,
)
from aetherfall.core.items import equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.tinker import Tinker, choose_reroll_enchantment
from aetherfall.main import Game, load_enchantments, load_item_templates


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((200, 200))
    yield


def gear_item(key, enchant_key="", position=(5, 5)):
    item = item_from_template(key, load_item_templates()[key], position)
    if enchant_key:
        apply_enchantment(
            item, enchantment_by_key(load_enchantments(), enchant_key)
        )
    return item


def open_game(level=1, seed=42):
    game = Game(seed=seed)
    game.level = level
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.shrines = []
    game.doors = []
    game.merchant = None
    game.tinker = None
    game.stairs = (18, 10)
    game.explored = set()
    game.companion_enabled = False  # no sprite zaps muddying the math
    game._update_fov()
    return game


def enemy(position=(6, 5), hp=30, **overrides):
    fields = {
        "name": "Goblin", "hp": hp, "max_hp": hp, "attack": 6,
        "defense": 1, "speed": 10, "position": position,
        "key": "goblin_skirmisher",
    }
    fields.update(overrides)
    return Fighter(**fields)


def arm_reaperbrand(game, key="sword", chance=None, threshold=None):
    """Equip a Reaperbrand weapon through the real pickup path."""
    game.items = [gear_item(key, "reaperbrand")]
    game._pick_up_items()
    assert game.player.weapon_enchant == "reaperbrand"
    if chance is not None:
        game.player.weapon_reaper_chance = chance
    if threshold is not None:
        game.player.weapon_reaper_threshold = threshold


# -- definition, data, parser -------------------------------------------------


def test_reaperbrand_definition_in_defaults_and_data():
    for enchantments in (load_enchantments(), DEFAULT_ENCHANTMENTS):
        brand = enchantment_by_key(enchantments, "reaperbrand")
        assert brand is not None
        assert brand.prefix == "Reaperbrand"
        assert brand.kinds == ("melee_weapon",)
        assert brand.reaper_chance == pytest.approx(0.50)
        assert brand.reaper_threshold == pytest.approx(0.20)
        assert brand.weight == 2
        assert brand.score_bonus == 1
        # Same depth gate as its peer weapon traits.
        lifesteal = enchantment_by_key(enchantments, "lifesteal")
        frostbrand = enchantment_by_key(enchantments, "frostbrand")
        stormbrand = enchantment_by_key(enchantments, "stormbrand")
        venombrand = enchantment_by_key(enchantments, "venombrand")
        voidbrand = enchantment_by_key(enchantments, "voidbrand")
        dawnbrand = enchantment_by_key(enchantments, "dawnbrand")
        riftbrand = enchantment_by_key(enchantments, "riftbrand")
        assert brand.min_level == lifesteal.min_level == 4
        assert brand.min_level == frostbrand.min_level
        assert brand.min_level == stormbrand.min_level
        assert brand.min_level == venombrand.min_level
        assert brand.min_level == voidbrand.min_level
        assert brand.min_level == dawnbrand.min_level
        assert brand.min_level == riftbrand.min_level
        assert "execute" in brand.description
        assert "50%" in brand.description


def test_reaper_fields_parsed_and_clamped():
    def parsed(field, value):
        data = {
            "enchantments": {
                "reaperbrand": {
                    "applies_to": ["melee_weapon"],
                    field: value,
                }
            }
        }
        return enchantment_by_key(
            enchantments_from_templates(data), "reaperbrand"
        )

    assert parsed("reaper_chance", 0.5).reaper_chance == pytest.approx(0.5)
    assert parsed("reaper_chance", 7).reaper_chance == pytest.approx(1.0)
    assert parsed("reaper_chance", -1).reaper_chance == pytest.approx(0.0)
    assert parsed("reaper_threshold", 0.25).reaper_threshold == (
        pytest.approx(0.25)
    )
    assert parsed("reaper_threshold", 2).reaper_threshold == (
        pytest.approx(1.0)
    )
    assert parsed("reaper_threshold", -0.5).reaper_threshold == (
        pytest.approx(0.0)
    )


# -- threshold math -------------------------------------------------------------


def test_execute_line_math():
    # The line is the threshold fraction of max HP, truncated.
    assert reaper_execute_line(30, 0.20) == 6
    assert reaper_execute_line(35, 0.20) == 7
    assert reaper_execute_line(100, 0.20) == 20
    assert reaper_execute_line(33, 0.20) == 6  # 7 HP would be over 20%
    assert reaper_execute_line(4, 0.20) == 0  # too frail to ever be lined
    assert reaper_execute_line(0, 0.20) == 0
    # The threshold clamps to 0..1 like the brand chances.
    assert reaper_execute_line(30, 2.0) == 30
    assert reaper_execute_line(30, -1.0) == 0


def test_can_execute_at_below_and_above_the_line():
    # At the line: executable. Below it: executable.
    assert reaper_can_execute(6, 30, 0.20)
    assert reaper_can_execute(1, 30, 0.20)
    # Above the line: never, whatever a roll would draw.
    assert not reaper_can_execute(7, 30, 0.20)
    assert not reaper_can_execute(30, 30, 0.20)
    # A corpse is already dead — never "executable".
    assert not reaper_can_execute(0, 30, 0.20)
    # A 4 HP foe's line is 0: it can only die to damage, not the brand.
    assert not reaper_can_execute(1, 4, 0.20)


# -- pools: drops, Forge Shrine, Tinker reroll ---------------------------------


def test_roll_pool_membership_and_depth_gate():
    enchantments = load_enchantments()
    # Below the gate (levels 1-3) reaperbrand never rolls for weapons.
    for level in (1, 2, 3):
        rng = random.Random(level)
        for _ in range(50):
            chosen = choose_enchantment(
                rng, enchantments, kind="melee_weapon", level=level
            )
            assert chosen is None or chosen.key != "reaperbrand"
    # At the gate and beyond it is in the weapon pool...
    rng = random.Random(4)
    rolled = {
        choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=4
        ).key
        for _ in range(300)
    }
    assert "reaperbrand" in rolled
    # ...but never on armor, at any depth.
    rng = random.Random(9)
    for _ in range(100):
        chosen = choose_enchantment(
            rng, enchantments, kind="armor", level=9
        )
        assert chosen is None or chosen.key != "reaperbrand"


def test_tinker_reroll_pool_includes_reaperbrand():
    # The reroll pool is the forge offer pool minus the carried
    # enchantment, so reaperbrand is rerollable-to like any brand.
    enchantments = load_enchantments()
    rolled = {
        choose_reroll_enchantment(
            random.Random(seed),
            enchantments,
            kind="melee_weapon",
            level=8,
            exclude_key="lifesteal",
        ).key
        for seed in range(80)
    }
    assert "reaperbrand" in rolled
    # Below the gate the reroll pool has no reaperbrand either.
    for seed in range(40):
        chosen = choose_reroll_enchantment(
            random.Random(seed),
            enchantments,
            kind="melee_weapon",
            level=3,
            exclude_key="plus_one",
        )
        assert chosen is None or chosen.key != "reaperbrand"


def test_forge_shrine_imbues_reaperbrand():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword")
    )
    assert equipped
    altar = Shrine(
        key="forge_shrine", name="Forge Shrine", position=(6, 5),
        color=(255, 150, 70), glyph="†", effect="forge",
        offered_enchant="reaperbrand",
    )
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)  # step onto the shrine: the choice opens
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "reaperbrand"
    assert game.player.weapon_reaper_chance == pytest.approx(0.50)
    assert game.player.weapon_reaper_threshold == pytest.approx(0.20)
    assert game.player.weapon_name == "Reaperbrand Sword"
    assert altar.spent


# -- item / fighter plumbing ----------------------------------------------------


def test_apply_enchantment_sets_item_fields_idempotently():
    item = gear_item("sword", "reaperbrand")
    assert item.name == "Reaperbrand Sword"
    assert item.enchant == "reaperbrand"
    assert item.reaper_chance == pytest.approx(0.50)
    assert item.reaper_threshold == pytest.approx(0.20)
    assert item.enchant_score == 1
    # Re-applying never stacks or double-names (replaced-gear path).
    apply_enchantment(
        item, enchantment_by_key(load_enchantments(), "reaperbrand")
    )
    assert item.name == "Reaperbrand Sword"
    assert item.reaper_chance == pytest.approx(0.50)
    assert item.reaper_threshold == pytest.approx(0.20)
    # Non-gear stays untouched.
    potion = gear_item("health_potion")
    apply_enchantment(
        potion, enchantment_by_key(load_enchantments(), "reaperbrand")
    )
    assert potion.enchant == "" and potion.reaper_chance == 0.0


def test_equip_snapshots_fields_and_replacement_clears_them():
    game = open_game()
    arm_reaperbrand(game)
    assert game.player.weapon_reaper_chance == pytest.approx(0.50)
    assert game.player.weapon_reaper_threshold == pytest.approx(0.20)
    # A strictly better plain-trait weapon replaces it and the
    # reaper fields go with the old blade (axe +1 scores 4 > 3).
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "plus_one")
    )
    assert equipped
    assert game.player.weapon_enchant == "plus_one"
    assert game.player.weapon_reaper_chance == 0.0
    assert game.player.weapon_reaper_threshold == 0.0


# -- pure proc math (seeded) ----------------------------------------------------


def test_roll_reaper_proc_seeded_sequence():
    rng = random.Random(7)
    draws = [rng.random() for _ in range(20)]
    rng = random.Random(7)
    assert [roll_reaper_proc(rng, 0.50) for _ in range(20)] == [
        draw < 0.50 for draw in draws
    ]
    # The chance clamps to 0..1 like the other brand rolls.
    assert roll_reaper_proc(random.Random(1), 2.0) is True
    assert roll_reaper_proc(random.Random(1), -1.0) is False
    assert roll_reaper_proc(random.Random(1), 0.0) is False
    # No boss modifier: at a guaranteed chance the roll lands on
    # any target the caller passes — bosses included (the boss
    # rule lives in the unified kill path, not in the roll).
    assert roll_reaper_proc(random.Random(1), 1.0) is True


def test_proc_roll_is_the_documented_seeded_stream():
    # The roll for a hit is a pure function of the level seed, the
    # turn count, and the struck tile (the documented formula), so
    # reloading before the hit can never re-roll it: tiles whose
    # stream value sits under the 50% threshold lose their foe,
    # others leave it standing at the line.
    game = open_game()
    arm_reaperbrand(game, chance=0.50)
    seed = (
        game._level_seed() + REAPER_STREAM_OFFSET + game.turn_count * 131
    )

    def roll_at(x, y):
        return random.Random(seed + x * 17 + y).random()

    under = next((x, 5) for x in range(3, 18) if roll_at(x, 5) < 0.50)
    over = next((x, 5) for x in range(3, 18) if roll_at(x, 5) >= 0.50)
    foe = enemy(position=under, hp=6)  # max 30: the line is exactly 6
    foe.max_hp = 30
    game.enemies = [foe]
    game._reaperbrand_proc(foe)
    assert not foe.is_alive  # executed
    foe = enemy(position=over, hp=6)
    foe.max_hp = 30
    game.enemies = [foe]
    game._reaperbrand_proc(foe)
    assert foe.is_alive and foe.hp == 6  # the roll missed: it stands


# -- the proc in game -------------------------------------------------------------


def test_proc_executes_a_foe_at_the_line():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    foe = enemy(hp=6)
    foe.max_hp = 30  # the line is exactly 6
    game.enemies = [foe]
    game._reaperbrand_proc(foe)
    assert not foe.is_alive
    assert foe.hp == 0
    assert any("reaps" in m for m in game.log)


def test_proc_never_executes_above_the_line():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    foe = enemy(hp=7)
    foe.max_hp = 30  # one HP above the line of 6
    game.enemies = [foe]
    log_before = len(game.log)
    game._reaperbrand_proc(foe)
    # Even a guaranteed roll is never consulted above the line.
    assert foe.is_alive and foe.hp == 7
    assert not any("reaps" in m for m in game.log[log_before:])


def test_proc_never_executes_a_corpse():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    foe = enemy(hp=0)
    game.enemies = [foe]
    log_before = len(game.log)
    game._reaperbrand_proc(foe)
    assert foe.hp == 0
    assert not any("reaps" in m for m in game.log[log_before:])


def test_bump_hit_executes_and_counts_the_kill():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    # 20 HP of 100: the sword hit leaves it standing at 11,
    # under the line of 20 — the brand finishes it, and the
    # funnel's kill handling counts it like any melee kill.
    foe = enemy(hp=20)
    foe.max_hp = 100
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    assert any("reaps" in m for m in game.log)
    assert game.enemies_defeated == 1


def test_execution_drops_like_a_normal_kill():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    foe = enemy(
        hp=20, is_elite=True, elite_drop="health_potion"
    )
    foe.max_hp = 100
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    # The elite's guaranteed drop lands on its tile, claimed once,
    # through the same _record_kills path a damage kill uses.
    assert foe.elite_drop_claimed
    drops = [
        item for item in game.items
        if item.key == "health_potion" and item.position == (6, 5)
    ]
    assert len(drops) == 1


def test_reach_strike_executes_too():
    game = open_game()
    arm_reaperbrand(game, key="spear", chance=1.0)
    foe = enemy(position=(7, 5), hp=20)
    foe.max_hp = 100
    game.enemies = [foe]
    game.player_move(1, 0)  # bump toward the foe two tiles away
    assert any("Reach strike!" in m for m in game.log)
    assert game.player.position == (5, 5)  # struck in place
    assert not foe.is_alive
    assert any("reaps" in m for m in game.log)


def test_no_proc_without_the_brand():
    game = open_game()
    game.items = [gear_item("sword")]  # plain sword
    game._pick_up_items()
    assert game.player.weapon_reaper_chance == 0.0
    foe = enemy(hp=20)
    foe.max_hp = 100
    game.enemies = [foe]
    game.player_move(1, 0)
    # The hit leaves it under the line, but no brand, no reaping.
    assert foe.is_alive
    assert not any("reaps" in m for m in game.log)


def test_killing_hit_needs_no_execution():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    foe = enemy(hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    # The blow itself killed: counted, but no execution line.
    assert game.enemies_defeated == 1
    assert not any("reaps" in m for m in game.log)


# -- the boss rule ------------------------------------------------------------------


def test_boss_at_the_line_is_executed():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    boss = enemy(name="Aether Warden", hp=6, is_boss=True)
    boss.max_hp = 30  # the line is exactly 6
    game.enemies = [boss]
    game._reaperbrand_proc(boss)
    # No boss modifier on the roll: bosses take the data chance
    # like anyone else, and the execution sets HP to zero.
    assert not boss.is_alive
    assert any("reaps" in m for m in game.log)


def test_boss_execution_flows_through_the_defeat_check():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    boss = enemy(
        name="Gloom Herald", hp=20, is_boss=True,
        key="gloom_herald",
        boss_telegraph_kind="gloom",
        herald_marks=((4, 4), (6, 4)),
    )
    boss.max_hp = 100  # the hit leaves it at 11, under the line
    game.enemies = [boss]
    game.player_move(1, 0)
    assert not boss.is_alive
    assert any("reaps" in m for m in game.log)
    # The one-time boss reward was claimed by the funnel's
    # ordinary defeat check — the fall counted as a boss kill.
    assert game._boss_reward_claimed
    assert game.enemies_defeated == 1
    assert game.run_stats.bosses_defeated == 1
    # A dead boss triggers no enrage: the check only ever looks
    # at a living boss, so the rage never fires post-mortem.
    assert not boss.boss_enrage_triggered
    assert not boss.boss_enrage_pending
    # The pending telegraph was cleared by the defeat check
    # before its marks could ever erupt.
    assert boss.boss_telegraph_kind == ""
    assert boss.herald_marks == ()
    assert boss.ember_marks == ()


def test_boss_above_the_line_is_never_executed():
    game = open_game()
    arm_reaperbrand(game, chance=1.0)
    boss = enemy(name="Aether Warden", hp=7, is_boss=True)
    boss.max_hp = 30  # one HP above the line of 6
    game.enemies = [boss]
    game._reaperbrand_proc(boss)
    assert boss.is_alive and boss.hp == 7


# -- the Tinker write-back --------------------------------------------------------


def test_tinker_strip_clears_the_reaper_fields():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword", "reaperbrand")
    )
    assert equipped
    assert game.player.weapon_reaper_chance == pytest.approx(0.50)
    assert game.player.weapon_reaper_threshold == pytest.approx(0.20)
    game.tinker = Tinker(position=(6, 5))
    game.gold = 200
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_remove()
    assert game.player.weapon_enchant == ""
    assert game.player.weapon_reaper_chance == 0.0
    assert game.player.weapon_reaper_threshold == 0.0
    assert game.player.weapon_name == "Sword"
    assert game.tinker.spent


def test_tinker_reroll_clears_the_reaper_fields():
    game = open_game(level=8)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "reaperbrand")
    )
    assert equipped
    game.tinker = Tinker(position=(6, 5))
    game.gold = 300
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_reroll()
    # The reroll lands on a different enchantment, and the reaper
    # fields follow the new trait — they never linger from the old.
    assert game.player.weapon_enchant != "reaperbrand"
    assert game.player.weapon_enchant != ""
    assert game.player.weapon_reaper_chance == 0.0
    assert game.player.weapon_reaper_threshold == 0.0
    assert game.tinker.spent


# -- saves ------------------------------------------------------------------------


def test_save_round_trip_keeps_reaper_fields():
    game = open_game(level=6)
    game.items = [
        gear_item("sword", "reaperbrand"),
        gear_item("axe", "reaperbrand", position=(8, 5)),
    ]
    game._pick_up_items()
    assert game.player.weapon_reaper_chance == pytest.approx(0.50)
    assert game.player.weapon_reaper_threshold == pytest.approx(0.20)
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player == game.player
    floor_axe = [i for i in loaded.items if i.key == "axe"]
    assert floor_axe[0].reaper_chance == pytest.approx(0.50)
    assert floor_axe[0].reaper_threshold == pytest.approx(0.20)
    assert floor_axe[0].name == "Reaperbrand Axe"


def test_old_save_without_reaper_fields_loads_at_zero():
    game = open_game(level=6)
    game.items = [gear_item("sword", "reaperbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    # Strip the additive fields the way a pre-Reaperbrand save looks.
    def strip(node):
        if isinstance(node, dict):
            for field in (
                "weapon_reaper_chance", "weapon_reaper_threshold",
                "reaper_chance", "reaper_threshold",
            ):
                node.pop(field, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)

    strip(data)
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_reaper_chance == 0.0
    assert loaded.player.weapon_reaper_threshold == 0.0


def test_save_rejects_out_of_range_reaper_fields():
    game = open_game(level=6)
    game.items = [gear_item("sword", "reaperbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_reaper_chance"] = 1.5
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_reaper_threshold"] = -0.1
    with pytest.raises(SaveError):
        Game.from_save_data(data)
