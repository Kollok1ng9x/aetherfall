"""Riftbrand: the teleport-proc weapon enchantment.

Covers the data definition and parser, the roll pool and depth
gate it shares with the Forge Shrine and the Tinker's reroll
pool, the pure proc math (seeded, with the boss rule: bosses are
too heavy for the rift and are never moved), the teleport
destination rules it shares with the blink scroll and teleport
traps (walkable, unoccupied, within radius, never the origin
tile; no legal tile means nothing happens), the in-game proc
through the bump and spear reach funnels, the target keeping its
HP and statuses through the rift, the Tinker write-back clearing
the rift fields on strip/reroll, and save round-trips.
"""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.blink import choose_rift_destination, rift_destinations
from aetherfall.core.combat import Fighter
from aetherfall.core.enchantments import (
    DEFAULT_ENCHANTMENTS,
    RIFT_STREAM_OFFSET,
    apply_enchantment,
    choose_enchantment,
    enchantment_by_key,
    enchantments_from_templates,
    rift_proc_chance,
    roll_rift_proc,
)
from aetherfall.core.items import equip_weapon, item_from_template
from aetherfall.core.map_gen import FLOOR, WALL, Room, is_walkable
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.core.status import apply_status, has_status
from aetherfall.core.tinker import Tinker, choose_reroll_enchantment
from aetherfall.main import (
    Game,
    load_enchantments,
    load_item_templates,
    status_template,
)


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


def arm_riftbrand(game, key="sword", chance=None):
    """Equip a Riftbrand weapon through the real pickup path."""
    game.items = [gear_item(key, "riftbrand")]
    game._pick_up_items()
    assert game.player.weapon_enchant == "riftbrand"
    if chance is not None:
        game.player.weapon_rift_chance = chance


def manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


# -- definition, data, parser -------------------------------------------------


def test_riftbrand_definition_in_defaults_and_data():
    for enchantments in (load_enchantments(), DEFAULT_ENCHANTMENTS):
        brand = enchantment_by_key(enchantments, "riftbrand")
        assert brand is not None
        assert brand.prefix == "Riftbrand"
        assert brand.kinds == ("melee_weapon",)
        assert brand.rift_chance == pytest.approx(0.20)
        assert brand.rift_range == 5
        assert brand.weight == 2
        assert brand.score_bonus == 1
        # Same depth gate as its peer weapon traits.
        lifesteal = enchantment_by_key(enchantments, "lifesteal")
        frostbrand = enchantment_by_key(enchantments, "frostbrand")
        stormbrand = enchantment_by_key(enchantments, "stormbrand")
        venombrand = enchantment_by_key(enchantments, "venombrand")
        voidbrand = enchantment_by_key(enchantments, "voidbrand")
        dawnbrand = enchantment_by_key(enchantments, "dawnbrand")
        assert brand.min_level == lifesteal.min_level == 4
        assert brand.min_level == frostbrand.min_level
        assert brand.min_level == stormbrand.min_level
        assert brand.min_level == venombrand.min_level
        assert brand.min_level == voidbrand.min_level
        assert brand.min_level == dawnbrand.min_level
        assert "rift" in brand.description
        assert "20%" in brand.description


def test_rift_fields_parsed_and_clamped():
    def parsed(field, value):
        data = {
            "enchantments": {
                "riftbrand": {
                    "applies_to": ["melee_weapon"],
                    field: value,
                }
            }
        }
        return enchantment_by_key(
            enchantments_from_templates(data), "riftbrand"
        )

    assert parsed("rift_chance", 0.5).rift_chance == pytest.approx(0.5)
    assert parsed("rift_chance", 7).rift_chance == pytest.approx(1.0)
    assert parsed("rift_chance", -1).rift_chance == pytest.approx(0.0)
    assert parsed("rift_range", 3).rift_range == 3
    assert parsed("rift_range", 99).rift_range == 6  # clamped like storm_range
    assert parsed("rift_range", -2).rift_range == 0


# -- pools: drops, Forge Shrine, Tinker reroll ---------------------------------


def test_roll_pool_membership_and_depth_gate():
    enchantments = load_enchantments()
    # Below the gate (levels 1-3) riftbrand never rolls for weapons.
    for level in (1, 2, 3):
        rng = random.Random(level)
        for _ in range(50):
            chosen = choose_enchantment(
                rng, enchantments, kind="melee_weapon", level=level
            )
            assert chosen is None or chosen.key != "riftbrand"
    # At the gate and beyond it is in the weapon pool...
    rng = random.Random(4)
    rolled = {
        choose_enchantment(
            rng, enchantments, kind="melee_weapon", level=4
        ).key
        for _ in range(300)
    }
    assert "riftbrand" in rolled
    # ...but never on armor, at any depth.
    rng = random.Random(9)
    for _ in range(100):
        chosen = choose_enchantment(
            rng, enchantments, kind="armor", level=9
        )
        assert chosen is None or chosen.key != "riftbrand"


def test_tinker_reroll_pool_includes_riftbrand():
    # The reroll pool is the forge offer pool minus the carried
    # enchantment, so riftbrand is rerollable-to like any brand.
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
    assert "riftbrand" in rolled
    # Below the gate the reroll pool has no riftbrand either.
    for seed in range(40):
        chosen = choose_reroll_enchantment(
            random.Random(seed),
            enchantments,
            kind="melee_weapon",
            level=3,
            exclude_key="plus_one",
        )
        assert chosen is None or chosen.key != "riftbrand"


def test_forge_shrine_imbues_riftbrand():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword")
    )
    assert equipped
    altar = Shrine(
        key="forge_shrine", name="Forge Shrine", position=(6, 5),
        color=(255, 150, 70), glyph="†", effect="forge",
        offered_enchant="riftbrand",
    )
    game.shrines = [altar]
    game.gold = 500
    game.player_move(1, 0)  # step onto the shrine: the choice opens
    assert game.choose_forge_shrine()
    assert game.player.weapon_enchant == "riftbrand"
    assert game.player.weapon_rift_chance == pytest.approx(0.20)
    assert game.player.weapon_rift_range == 5
    assert game.player.weapon_name == "Riftbrand Sword"
    assert altar.spent


# -- item / fighter plumbing ----------------------------------------------------


def test_apply_enchantment_sets_item_fields_idempotently():
    item = gear_item("sword", "riftbrand")
    assert item.name == "Riftbrand Sword"
    assert item.enchant == "riftbrand"
    assert item.rift_chance == pytest.approx(0.20)
    assert item.rift_range == 5
    assert item.enchant_score == 1
    # Re-applying never stacks or double-names (replaced-gear path).
    apply_enchantment(
        item, enchantment_by_key(load_enchantments(), "riftbrand")
    )
    assert item.name == "Riftbrand Sword"
    assert item.rift_chance == pytest.approx(0.20)
    assert item.rift_range == 5
    # Non-gear stays untouched.
    potion = gear_item("health_potion")
    apply_enchantment(
        potion, enchantment_by_key(load_enchantments(), "riftbrand")
    )
    assert potion.enchant == "" and potion.rift_chance == 0.0


def test_equip_snapshots_fields_and_replacement_clears_them():
    game = open_game()
    arm_riftbrand(game)
    assert game.player.weapon_rift_chance == pytest.approx(0.20)
    assert game.player.weapon_rift_range == 5
    # A strictly better plain-trait weapon replaces it and the
    # rift fields go with the old blade (axe +1 scores 4 > 3).
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "plus_one")
    )
    assert equipped
    assert game.player.weapon_enchant == "plus_one"
    assert game.player.weapon_rift_chance == 0.0
    assert game.player.weapon_rift_range == 0


# -- pure proc math (seeded) ----------------------------------------------------


def test_roll_rift_proc_seeded_sequence():
    rng = random.Random(7)
    draws = [rng.random() for _ in range(20)]
    rng = random.Random(7)
    assert [
        roll_rift_proc(rng, 0.20, is_boss=False) for _ in range(20)
    ] == [draw < 0.20 for draw in draws]
    # The chance clamps to 0..1 like the other brand rolls.
    assert roll_rift_proc(random.Random(1), 2.0, is_boss=False) is True
    assert roll_rift_proc(random.Random(1), -1.0, is_boss=False) is False
    assert roll_rift_proc(random.Random(1), 0.0, is_boss=False) is False


def test_bosses_are_too_heavy_for_the_rift():
    # The boss rule is in the chance itself: zero against a boss,
    # whatever the data chance — even a guaranteed proc never lands.
    assert rift_proc_chance(0.20, is_boss=True) == 0.0
    assert rift_proc_chance(1.0, is_boss=True) == 0.0
    assert rift_proc_chance(0.20, is_boss=False) == pytest.approx(0.20)
    for seed in range(50):
        assert (
            roll_rift_proc(random.Random(seed), 1.0, is_boss=True)
            is False
        )


def test_proc_roll_is_the_documented_seeded_stream():
    # The roll for a hit is a pure function of the level seed, the
    # turn count, and the struck tile (the documented formula), so
    # reloading before the hit can never re-roll it: tiles whose
    # stream value sits under the 20% threshold rift the foe,
    # others leave it standing.
    game = open_game()
    arm_riftbrand(game, chance=0.20)
    seed = (
        game._level_seed() + RIFT_STREAM_OFFSET + game.turn_count * 131
    )

    def roll_at(x, y):
        return random.Random(seed + x * 17 + y).random()

    under = next((x, 5) for x in range(3, 18) if roll_at(x, 5) < 0.20)
    over = next((x, 5) for x in range(3, 18) if roll_at(x, 5) >= 0.20)
    foe = enemy(position=under)
    game.enemies = [foe]
    game._riftbrand_proc(foe)
    assert foe.position != under  # rifted somewhere legal
    assert manhattan(foe.position, under) <= 5
    foe = enemy(position=over)
    game.enemies = [foe]
    game._riftbrand_proc(foe)
    assert foe.position == over  # the roll missed: it stays


# -- destination legality (the teleport rules) -----------------------------------


def _walled_grid():
    # 11x11 of floor with a wall cross through the middle row/col.
    grid = [[FLOOR] * 11 for _ in range(11)]
    for i in range(11):
        grid[5][i] = WALL
        grid[i][5] = WALL
    return grid


def test_rift_destinations_are_legal_tiles_only():
    grid = _walled_grid()
    origin = (2, 2)
    blocked = {(3, 2), (2, 3)}
    destinations = rift_destinations(
        grid, origin, radius=5, blocked=blocked
    )
    assert destinations == sorted(destinations)  # deterministic order
    assert origin not in destinations  # a rift always moves its target
    for tile in destinations:
        assert is_walkable(grid, tile[0], tile[1])  # never a wall
        assert tile not in blocked  # never an occupied tile
        assert 1 <= manhattan(tile, origin) <= 5  # inside the radius
    # The radius edge is inclusive at exactly 5: (7, 2) is five
    # tiles east and legal — a teleport does not path, so the
    # wall column between origin and destination does not bar it.
    assert manhattan((7, 2), origin) == 5
    assert (7, 2) in destinations
    # The wall tiles themselves are never destinations.
    assert (5, 2) not in destinations  # wall column
    assert (2, 5) not in destinations  # wall row


def test_rift_destinations_radius_edge_on_open_floor():
    grid = [[FLOOR] * 15 for _ in range(15)]
    origin = (7, 7)
    destinations = rift_destinations(grid, origin, radius=5)
    assert (12, 7) in destinations  # exactly 5 east: in
    assert (7, 2) in destinations  # exactly 5 north: in
    assert (10, 10) not in destinations  # Manhattan 6: out
    assert (13, 7) not in destinations  # 6 east: out
    assert origin not in destinations


def test_choose_rift_destination_picks_from_the_legal_set():
    grid = [[FLOOR] * 15 for _ in range(15)]
    origin = (7, 7)
    legal = rift_destinations(grid, origin, radius=5, blocked={(8, 7)})
    for seed in range(20):
        chosen = choose_rift_destination(
            grid, origin, radius=5, blocked={(8, 7)},
            rng=random.Random(seed),
        )
        assert chosen in legal
    # The same seed reproduces the same destination.
    assert choose_rift_destination(
        grid, origin, radius=5, rng=random.Random(3)
    ) == choose_rift_destination(
        grid, origin, radius=5, rng=random.Random(3)
    )


def test_choose_rift_destination_none_when_nowhere_is_legal():
    # A lone floor tile in a sea of walls: the only walkable tile
    # in range is the origin itself, which a rift never picks.
    grid = [[WALL] * 7 for _ in range(7)]
    grid[3][3] = FLOOR
    assert rift_destinations(grid, (3, 3), radius=5) == []
    assert (
        choose_rift_destination(
            grid, (3, 3), radius=5, rng=random.Random(1)
        )
        is None
    )
    # And when every tile in range is blocked, likewise.
    open_grid = [[FLOOR] * 7 for _ in range(7)]
    everything = {
        (x, y) for x in range(7) for y in range(7)
    } - {(3, 3)}
    assert (
        choose_rift_destination(
            open_grid, (3, 3), radius=5, blocked=everything,
            rng=random.Random(1),
        )
        is None
    )


# -- the proc in game -------------------------------------------------------------


def test_proc_rifts_the_foe_and_it_keeps_hp_and_statuses():
    game = open_game()
    arm_riftbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    apply_status(foe, status_template("poison"))
    hp_before = foe.hp
    origin = foe.position
    game._riftbrand_proc(foe)
    assert foe.position != origin  # it moved...
    assert manhattan(foe.position, origin) <= 5  # ...within the radius
    assert is_walkable(game.grid, foe.position[0], foe.position[1])
    assert foe.position != game.player.position  # never onto the hero
    assert foe.position != game.stairs  # never onto the stairs
    assert foe.hp == hp_before  # the rift itself deals no damage
    assert has_status(foe, "poison")  # statuses ride along
    assert any("rift" in m.lower() for m in game.log)


def test_proc_with_nowhere_to_go_leaves_the_foe_standing():
    game = open_game()
    arm_riftbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    # Wall in everything but the hero's and the foe's own tiles:
    # the hero's tile is occupied and the foe's is its origin, so
    # no legal destination exists in range.
    game.grid = [[WALL] * 20 for _ in range(12)]
    game.grid[5][5] = FLOOR
    game.grid[5][6] = FLOOR
    log_before = len(game.log)
    game._riftbrand_proc(foe)
    assert foe.position == (6, 5)
    assert not any("rift" in m.lower() for m in game.log[log_before:])


def test_proc_never_moves_a_boss():
    game = open_game()
    arm_riftbrand(game, chance=1.0)
    boss = enemy(name="Aether Warden", is_boss=True)
    game.enemies = [boss]
    log_before = len(game.log)
    game._riftbrand_proc(boss)
    assert boss.position == (6, 5)  # too heavy for the rift
    assert not any("rift" in m.lower() for m in game.log[log_before:])


def test_proc_never_rifts_a_corpse():
    game = open_game()
    arm_riftbrand(game, chance=1.0)
    foe = enemy(hp=0)
    game.enemies = [foe]
    game._riftbrand_proc(foe)
    assert foe.position == (6, 5)


def test_bump_hit_rifts_surviving_enemy():
    game = open_game()
    arm_riftbrand(game, chance=1.0)
    foe = enemy()
    game.enemies = [foe]
    game.player_move(1, 0)
    assert foe.is_alive
    assert any("rift" in m.lower() for m in game.log)


def test_reach_strike_rifts_too():
    game = open_game()
    arm_riftbrand(game, key="spear", chance=1.0)
    foe = enemy(position=(7, 5))
    game.enemies = [foe]
    game.player_move(1, 0)  # bump toward the foe two tiles away
    assert any("Reach strike!" in m for m in game.log)
    assert game.player.position == (5, 5)  # struck in place
    assert any("rift" in m.lower() for m in game.log)


def test_no_proc_without_the_brand():
    game = open_game()
    game.items = [gear_item("sword")]  # plain sword
    game._pick_up_items()
    assert game.player.weapon_rift_chance == 0.0
    foe = enemy()
    game.enemies = [foe]
    game.player_move(1, 0)
    assert foe.position == (6, 5)
    assert not any("rift" in m.lower() for m in game.log)


def test_killing_hit_never_rifts():
    game = open_game()
    arm_riftbrand(game, chance=1.0)
    foe = enemy(hp=1)
    game.enemies = [foe]
    game.player_move(1, 0)
    assert not foe.is_alive
    assert foe.position == (6, 5)  # the corpse stays where it fell


# -- the Tinker write-back --------------------------------------------------------


def test_tinker_strip_clears_the_rift_fields():
    game = open_game(level=5)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("sword", "riftbrand")
    )
    assert equipped
    assert game.player.weapon_rift_chance == pytest.approx(0.20)
    assert game.player.weapon_rift_range == 5
    game.tinker = Tinker(position=(6, 5))
    game.gold = 200
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_remove()
    assert game.player.weapon_enchant == ""
    assert game.player.weapon_rift_chance == 0.0
    assert game.player.weapon_rift_range == 0
    assert game.player.weapon_name == "Sword"
    assert game.tinker.spent


def test_tinker_reroll_clears_the_rift_fields():
    game = open_game(level=8)
    equipped, _message, _replaced = equip_weapon(
        game.player, gear_item("axe", "riftbrand")
    )
    assert equipped
    game.tinker = Tinker(position=(6, 5))
    game.gold = 300
    game.player_move(1, 0)  # bump the bench: the choice opens
    assert game.choose_tinker_reroll()
    # The reroll lands on a different enchantment, and the rift
    # fields follow the new trait — they never linger from the old.
    assert game.player.weapon_enchant != "riftbrand"
    assert game.player.weapon_enchant != ""
    assert game.player.weapon_rift_chance == 0.0
    assert game.player.weapon_rift_range == 0
    assert game.tinker.spent


# -- saves ------------------------------------------------------------------------


def test_save_round_trip_keeps_rift_fields():
    game = open_game(level=6)
    game.items = [
        gear_item("sword", "riftbrand"),
        gear_item("axe", "riftbrand", position=(8, 5)),
    ]
    game._pick_up_items()
    assert game.player.weapon_rift_chance == pytest.approx(0.20)
    assert game.player.weapon_rift_range == 5
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.player == game.player
    floor_axe = [i for i in loaded.items if i.key == "axe"]
    assert floor_axe[0].rift_chance == pytest.approx(0.20)
    assert floor_axe[0].rift_range == 5
    assert floor_axe[0].name == "Riftbrand Axe"


def test_old_save_without_rift_fields_loads_at_zero():
    game = open_game(level=6)
    game.items = [gear_item("sword", "riftbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    # Strip the additive fields the way a pre-Riftbrand save looks.
    def strip(node):
        if isinstance(node, dict):
            for field in (
                "weapon_rift_chance", "weapon_rift_range",
                "rift_chance", "rift_range",
            ):
                node.pop(field, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)

    strip(data)
    loaded = Game.from_save_data(data)
    assert loaded.player.weapon_rift_chance == 0.0
    assert loaded.player.weapon_rift_range == 0


def test_save_rejects_out_of_range_rift_chance():
    game = open_game(level=6)
    game.items = [gear_item("sword", "riftbrand")]
    game._pick_up_items()
    data = copy.deepcopy(game.to_save_data())
    data["player"]["weapon_rift_chance"] = 1.5
    with pytest.raises(SaveError):
        Game.from_save_data(data)
