"""Enemy wave 2: splitter, shield-bearer, summoner mechanics."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.elites import apply_elite, elite_settings_from_template
from aetherfall.core.enemy_wave2 import apply_behavior, shield_regen_tick
from aetherfall.core.map_gen import Room
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_HIGH_CONTRAST,
    fighter_color,
)
from aetherfall.core.savegame import SaveError, fighter_from_dict, fighter_to_dict
from aetherfall.core.status import StatusEffect, get_status
from aetherfall.main import Game, load_enemy_templates, status_template

KEYS = ("murk_splitter", "bulwark_knight", "rift_caller")
BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode((200, 200))
    yield surface


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def make(key, position=(6, 5), **kwargs):
    template = load_enemy_templates()[key]
    fighter = Fighter(
        name=template["name"],
        hp=template["hp"],
        max_hp=template["hp"],
        attack=template["attack"],
        defense=template["defense"],
        speed=template["speed"],
        position=position,
        color=tuple(template["color"]),
        key=key,
        ranged_range=template.get("ranged_range", 0),
        ranged_attack=template.get("ranged_attack"),
        inflicts_status=status_template(template.get("status_on_hit")),
        **kwargs,
    )
    return apply_behavior(fighter, template)


def open_game(enemies, player=(5, 5)):
    game = Game(seed=42)
    game.grid = [[0] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = player
    game.enemies = list(enemies)
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def test_wave2_templates_are_tiered_with_behaviors():
    templates = load_enemy_templates()
    assert templates["murk_splitter"]["tier"] == 2
    assert templates["murk_splitter"]["behavior"] == "splitter"
    assert templates["bulwark_knight"]["tier"] == 3
    assert templates["bulwark_knight"]["behavior"] == "shield"
    assert templates["bulwark_knight"]["shield_hp"] == 10
    assert templates["rift_caller"]["tier"] == 3
    assert templates["rift_caller"]["behavior"] == "summoner"
    assert templates["rift_caller"]["ranged_range"] == 5
    for key in KEYS:
        assert not templates[key].get("boss", False)
        # Conservative: no wave-2 enemy out-tanks the golem or
        # out-hits the cultist on base stats.
        assert templates[key]["hp"] <= templates["obsidian_golem"]["hp"]
        assert templates[key]["attack"] <= templates["cultist"]["attack"]


def test_apply_behavior_clamps_malformed_templates():
    fighter = Fighter(name="X", hp=5, max_hp=5, attack=1, defense=0, speed=5)
    apply_behavior(fighter, {"behavior": "shield", "shield_hp": 9999})
    assert fighter.shield_max == 30 and fighter.shield_hp == 30
    apply_behavior(fighter, {"behavior": "nonsense"})
    assert fighter.behavior == ""
    apply_behavior(fighter, None)
    assert fighter.behavior == ""


def test_wave2_enemies_spawn_through_tier_pool_deterministically():
    def composition(seed, level):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        return [
            (e.key, e.position, e.behavior, e.shield_hp, e.uid)
            for e in game.enemies
        ]

    assert composition(1234, 4) == composition(1234, 4)
    seen = {key: 0 for key in KEYS}
    for seed in range(80):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        uids = [e.uid for e in game.enemies]
        assert len(set(uids)) == len(uids) and all(uids)
        for enemy in game.enemies:
            if enemy.key in seen:
                seen[enemy.key] += 1
                assert enemy.behavior
            if enemy.key == "bulwark_knight" and not enemy.is_elite:
                assert enemy.shield_hp == enemy.shield_max == 10
    assert all(count > 0 for count in seen.values()), seen


def test_splitter_bursts_into_two_delayed_children_once():
    parent = make("murk_splitter", uid=1)
    parent.hp = 1
    game = open_game([parent])
    game.player_move(1, 0)  # killing blow; children burst, sit out
    children = [e for e in game.enemies if e.is_alive]
    assert len(children) == 2
    assert game.enemies_defeated == 1
    for child in children:
        assert child.key == "murk_splitter"
        assert child.split_generation == 1
        assert child.max_hp == 6  # ceil(18/3)
        assert child.attack == 3
        assert child.defense == 0
        assert not child.is_elite
    assert any("bursts into 2 smaller copies" in m for m in game.log)
    # Children sat out the enemy phase after the burst (delay spent),
    # so the hero is untouched and they have not moved onto him.
    assert game.player.hp == game.player.max_hp
    # Killing a child never splits again.
    child = children[0]
    child.hp = 1
    child.position = (6, 5)
    game.player_move(1, 0)
    assert len([e for e in game.enemies if e.is_alive]) == 1
    assert game.enemies_defeated == 2


def test_splitter_burst_respects_blocked_tiles():
    parent = make("murk_splitter", position=(1, 1), uid=1)
    parent.hp = 0
    game = open_game([parent], player=(5, 5))
    game.grid = [[1] * 20 for _ in range(12)]
    for x in range(20):
        game.grid[1][x] = 0
    game._record_kills()
    children = [e for e in game.enemies if e.is_alive]
    # Corpse tile + one free neighbour in the corridor.
    assert len(children) == 2
    assert {c.position for c in children} <= {(1, 1), (2, 1), (0, 1)}


def test_elite_splitter_children_are_plain():
    parent = make("murk_splitter", uid=1)
    apply_elite(parent, elite_settings_from_template(None))
    parent.hp = 0
    game = open_game([parent])
    game._record_kills()
    children = [e for e in game.enemies if e.is_alive]
    assert len(children) == 2
    assert all(not c.is_elite and c.name == "Murk Splitter" for c in children)
    assert any("drops a" in m for m in game.log)  # elite drop still lands


def test_shield_absorbs_before_hp_and_blocks_status():
    knight = make("bulwark_knight")
    hero = Fighter(
        name="Hero", hp=40, max_hp=40, attack=8, defense=2, speed=10,
        inflicts_status=StatusEffect(
            key="poison", name="Poison", damage_per_turn=1,
            turns_remaining=3,
        ),
    )
    message = resolve_attack(hero, knight)  # 8-2=6, all absorbed
    assert knight.hp == knight.max_hp
    assert knight.shield_hp == 4
    assert "shield absorbs 6 (4 left)" in message
    assert get_status(knight, "poison") is None
    message = resolve_attack(hero, knight)  # 6: 4 absorbed, 2 through
    assert knight.shield_hp == 0
    assert knight.hp == knight.max_hp - 2
    assert "shatters" in message and "2 gets through" in message
    assert get_status(knight, "poison") is not None


def test_shield_regrows_only_after_quiet_turns():
    knight = make("bulwark_knight")
    knight.shield_hp = 4
    knight.shield_regen_delay = 2
    assert shield_regen_tick(knight) == ""
    assert shield_regen_tick(knight) == ""
    assert knight.shield_hp == 4
    line = shield_regen_tick(knight)
    assert knight.shield_hp == 5
    assert "knits back together (5/10)" in line
    knight.shield_hp = knight.shield_max
    assert shield_regen_tick(knight) == ""


def test_summoner_calls_bat_at_mid_range_with_caps():
    caller = make("rift_caller", position=(9, 5), uid=7)
    caller.summon_cooldown = 0
    game = open_game([caller])
    game.wait()  # distance 4, LOS clear: summon instead of aiming
    bats = [e for e in game.enemies if e.is_summoned]
    assert len(bats) == 1
    bat = bats[0]
    assert bat.key == "cave_bat" and bat.summon_owner_uid == 7
    # Arrived mid-phase (snapshot) with its delay intact: it sits
    # out the next full enemy phase before it can act.
    assert bat.arrival_delay_turns == 1
    bat_position = bat.position
    assert caller.summons_made == 1
    assert caller.summon_cooldown == 4
    assert any("tears a rift open" in m for m in game.log)
    # Cooldown gates the next call; the bat spends its delay phase
    # gathering itself instead of moving.
    game.wait()
    assert len([e for e in game.enemies if e.is_summoned]) == 1
    assert bat.arrival_delay_turns == 0
    assert bat.position == bat_position
    # Lifetime cap: a caller at the cap never summons again.
    caller.summons_made = 4
    caller.summon_cooldown = 0
    game.wait()
    assert len([e for e in game.enemies if e.is_summoned]) == 1


def test_summoner_does_not_summon_adjacent_or_through_walls():
    caller = make("rift_caller", position=(6, 5), uid=3)
    caller.summon_cooldown = 0
    game = open_game([caller])
    game.wait()  # adjacent: melee instead
    assert not [e for e in game.enemies if e.is_summoned]
    assert game.player.hp < game.player.max_hp

    caller = make("rift_caller", position=(9, 5), uid=3)
    caller.summon_cooldown = 0
    game = open_game([caller])
    for y in range(12):
        game.grid[y][7] = 1
    game._update_fov()
    game.wait()
    assert not [e for e in game.enemies if e.is_summoned]


def test_inspect_names_each_behavior():
    for key, needle in (
        ("murk_splitter", "Splitter: on death it bursts"),
        ("bulwark_knight", "Shield-bearer: shield 10/10"),
        ("rift_caller", "Summoner: every few turns"),
    ):
        enemy = make(key, position=(8, 5), uid=1)
        game = open_game([enemy])
        game.inspected = enemy
        assert needle in "\n".join(game.inspect_lines()), key


def test_wave2_state_survives_save_round_trip_and_old_saves():
    knight = make("bulwark_knight", position=(8, 5), uid=2)
    knight.shield_hp = 3
    knight.shield_regen_delay = 1
    caller = make("rift_caller", position=(9, 5), uid=3)
    caller.summons_made = 2
    caller.summon_cooldown = 1
    game = open_game([knight, caller])
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    by_key = {e.key: e for e in loaded.enemies}
    assert by_key["bulwark_knight"].shield_hp == 3
    assert by_key["bulwark_knight"].behavior == "shield"
    assert by_key["rift_caller"].summons_made == 2
    assert by_key["rift_caller"].uid == 3
    # Older save: behavior fields absent -> plain fighter defaults.
    data = fighter_to_dict(knight)
    for field in list(data):
        if field in (
            "uid", "behavior", "shield_hp", "shield_max",
            "shield_regen_delay", "split_generation", "summon_cooldown",
            "summons_made", "is_summoned", "summon_owner_uid",
            "arrival_delay_turns",
        ):
            del data[field]
    plain = fighter_from_dict(data, "enemy")
    assert plain.behavior == "" and plain.shield_hp == 0
    # Corrupt behavior state is rejected, not silently accepted.
    bad = fighter_to_dict(knight)
    bad["shield_hp"] = 99
    with pytest.raises(SaveError):
        fighter_from_dict(bad, "enemy")
    bad = fighter_to_dict(knight)
    bad["behavior"] = "explode"
    with pytest.raises(SaveError):
        fighter_from_dict(bad, "enemy")


def test_wave2_sprites_glyphs_and_palette_colors(screen, font):
    templates = load_enemy_templates()

    def signature(fighter, mode, palette="default"):
        screen.fill(BACKGROUND)
        sprites.draw_fighter(
            screen, fighter, font, tile=24, mode=mode, palette=palette
        )
        return tuple(
            tuple(screen.get_at((x, y))[:3])
            for x in range(48)
            for y in range(48)
        )

    for mode in ("sprites", "shapes"):
        signatures = {}
        for key, template in templates.items():
            fighter = make(key, position=(1, 1)) if key in KEYS else Fighter(
                name=template["name"], hp=template["hp"],
                max_hp=template["hp"], attack=template["attack"],
                defense=template["defense"], speed=template["speed"],
                position=(1, 1), color=tuple(template["color"]), key=key,
            )
            signatures[key] = signature(fighter, mode)
        assert len(set(signatures.values())) == len(signatures), mode
    initials = [t["name"][:1] for t in templates.values()]
    for initial in "B":
        assert initials.count(initial) == 1
    # "M" is shared by the Murk Splitter and the Mimic (the
    # chest mimic, core/mimic_chests.py); their shapes-mode
    # signatures still differ by color, as the distinctness
    # assertion above verifies.
    m_names = [
        t["name"] for t in templates.values() if t["name"].startswith("M")
    ]
    assert sorted(m_names) == ["Mimic", "Murk Splitter"]
    # "R" is shared by the Rift Caller and the boss Rime Revenant
    # (third-boss merge); their shapes-mode signatures still differ
    # by color, as the distinctness assertion above verifies.
    r_names = [
        t["name"] for t in templates.values() if t["name"].startswith("R")
    ]
    assert sorted(r_names) == ["Rift Caller", "Rime Revenant"]
    for palette in (PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST):
        colors = {
            key: fighter_color(
                palette, key=key, default_color=tuple(t["color"])
            )
            for key, t in templates.items()
        }
        assert len(set(colors.values())) == len(colors), palette
    # Spent shield reads differently from a raised one.
    knight = make("bulwark_knight", position=(1, 1))
    raised = signature(knight, "sprites")
    knight.shield_hp = 0
    assert signature(knight, "sprites") != raised
    # Split child reads differently from the parent.
    parent = make("murk_splitter", position=(1, 1))
    child = make("murk_splitter", position=(1, 1))
    child.split_generation = 1
    assert signature(parent, "sprites") != signature(child, "sprites")
