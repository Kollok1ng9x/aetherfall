"""Relics: one passive slot, benefit+tradeoff, boss/elite/vault sources."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_HIGH_CONTRAST,
    item_color,
)
from aetherfall.core.relics import (
    RELIC_BY_KEY,
    RELIC_KEYS,
    RELICS,
    apply_relic_stats,
    relic_item,
    relics_from_template,
    roll_relic,
)
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import Shrine
from aetherfall.main import Game, draw, handle_key, load_relics


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((200, 200))
    yield


def open_game(seed=42):
    game = Game(seed=seed)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.stairs = (18, 10)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.pillars = set()
    game.decor = {}
    game.vault_tiles = set()
    game.floor_event = None
    game.explored = set()
    game._update_fov()
    return game


def equip(game, key):
    relic = RELIC_BY_KEY[key]
    apply_relic_stats(game.player, relic, +1)
    game.relic_key = key
    return relic


def test_eight_relics_each_with_benefit_and_tradeoff():
    assert len(RELICS) == 8
    assert len(set(RELIC_KEYS)) == 8
    for relic in RELICS:
        assert relic.benefit and relic.tradeoff
        assert relic.summary == f"{relic.benefit}; {relic.tradeoff}"


def test_data_file_matches_builtins_and_bad_data_falls_back():
    assert load_relics() == RELICS
    assert relics_from_template(None) == RELICS
    assert relics_from_template({"ember_heart": {}}) == RELICS
    bad = {key: {"attack_delta": "lots"} for key in RELIC_KEYS}
    assert relics_from_template(bad) == RELICS
    tuned = {
        key: {"attack_delta": 99} for key in RELIC_KEYS
    }
    assert all(r.attack_delta == 10 for r in relics_from_template(tuned))


def test_roll_is_deterministic_excludes_and_gates():
    boss = roll_relic(42, 5, "boss", position=(3, 3))
    assert boss is not None
    assert roll_relic(42, 5, "boss", position=(3, 3)) == boss
    excluded = roll_relic(
        42, 5, "boss", position=(3, 3), exclude={boss.key}
    )
    assert excluded is not None and excluded.key != boss.key
    assert (
        roll_relic(42, 5, "boss", exclude=set(RELIC_KEYS)) is None
    )
    assert roll_relic(42, 2, "vault") is None  # below min level
    assert roll_relic(42, 5, "floor") is None  # unknown source
    # Elite/vault chances are rare but real across seeds.
    elite_hits = sum(
        roll_relic(seed, 3, "elite", position=(4, 4)) is not None
        for seed in range(200)
    )
    vault_hits = sum(
        roll_relic(seed, 3, "vault", position=(4, 4)) is not None
        for seed in range(200)
    )
    assert 10 < elite_hits < 90
    assert 30 < vault_hits < 110


def test_apply_and_revert_stats_clamps():
    hero = Fighter(
        name="Hero", hp=40, max_hp=40, attack=8, defense=1, speed=10
    )
    ember = RELIC_BY_KEY["ember_heart"]
    apply_relic_stats(hero, ember, +1)
    assert (hero.attack, hero.max_hp, hero.hp) == (10, 36, 36)
    apply_relic_stats(hero, ember, -1)
    assert (hero.attack, hero.max_hp, hero.hp) == (8, 40, 36)
    glass = RELIC_BY_KEY["glass_string"]
    apply_relic_stats(hero, glass, +1)
    assert hero.defense == 0


def test_pickup_empty_slot_equips_and_logs_tradeoff():
    game = open_game()
    game.items = [relic_item(RELIC_BY_KEY["ember_heart"], (6, 5))]
    game.player_move(1, 0)
    assert game.relic_key == "ember_heart"
    assert game.player.attack == 10
    assert game.player.max_hp == 36
    assert game.items == []
    assert any("Ember Heart" in line for line in game.log)
    assert any("Ember Heart" in line for line in game.inventory_lines())


def test_pickup_occupied_slot_asks_then_swap_drops_old():
    game = open_game()
    equip(game, "ember_heart")
    game.items = [relic_item(RELIC_BY_KEY["stone_aegis"], (6, 5))]
    game.player_move(1, 0)
    assert game.overlay == "relic"
    assert game.relic_key == "ember_heart"
    lines = game.overlay_lines()
    assert any("Stone Aegis" in line for line in lines)
    assert any("Ember Heart" in line for line in lines)
    # Other keys wait; 1 takes the new relic.
    handle_key(pygame.K_w, game)
    assert game.overlay == "relic"
    handle_key(pygame.K_1, game)
    assert game.overlay is None
    assert game.relic_key == "stone_aegis"
    assert game.player.attack == 8  # ember reverted
    assert game.player.max_hp == 40
    assert game.player.defense == 2 + 2
    dropped = [i for i in game.items if i.kind == "relic"]
    assert [i.key for i in dropped] == ["ember_heart"]
    assert dropped[0].position == (6, 5)


def test_pickup_occupied_slot_keep_leaves_and_rearms():
    game = open_game()
    equip(game, "ember_heart")
    game.items = [relic_item(RELIC_BY_KEY["stone_aegis"], (6, 5))]
    game.player_move(1, 0)
    handle_key(pygame.K_2, game)
    assert game.overlay is None
    assert game.relic_key == "ember_heart"
    assert [i.key for i in game.items] == ["stone_aegis"]
    # Stepping off and back on asks again.
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert game.overlay == "relic"
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.relic_key == "ember_heart"


def test_same_relic_is_left_without_prompt():
    game = open_game()
    equip(game, "ember_heart")
    game.items = [relic_item(RELIC_BY_KEY["ember_heart"], (6, 5))]
    game.player_move(1, 0)
    assert game.overlay is None
    assert [i.key for i in game.items] == ["ember_heart"]
    assert any("already carry" in line for line in game.log)


def test_boss_always_drops_relic_exactly_once():
    game = open_game()
    game.level = 5
    boss = Fighter(
        name="Aether Warden", hp=0, max_hp=48, attack=8, defense=1,
        speed=7, position=(8, 5), key="aether_warden", is_boss=True,
    )
    game.enemies = [boss]
    game._check_boss_defeat()
    drops = [i for i in game.items if i.kind == "relic"]
    assert len(drops) == 1
    assert drops[0].position == (8, 5)
    game._check_boss_defeat()
    assert len([i for i in game.items if i.kind == "relic"]) == 1


def test_elite_relic_drop_is_deterministic_and_once():
    # Find a seed/position where the elite roll hits, then prove the
    # game drop matches it and never repeats.
    hit = next(
        seed
        for seed in range(500)
        if roll_relic(seed, 3, "elite", position=(8, 5)) is not None
    )
    expected = roll_relic(hit, 3, "elite", position=(8, 5))
    game = open_game(seed=hit)
    game.level = 3
    elite = Fighter(
        name="Elite Goblin", hp=0, max_hp=20, attack=6, defense=0,
        speed=9, position=(8, 5), key="goblin_skirmisher",
        is_elite=True, elite_drop="health_potion",
    )
    game.enemies = [elite]
    game._record_kills()
    drops = [i for i in game.items if i.kind == "relic"]
    assert [i.key for i in drops] == [expected.key]
    assert any(i.key == "health_potion" for i in game.items)
    game._record_kills()
    assert len([i for i in game.items if i.kind == "relic"]) == 1


def test_vault_relic_replaces_consumable_deterministically():
    seen_relic = 0
    for seed in range(40):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        relics = [i for i in game.items if i.kind == "relic"]
        assert len(relics) <= 1
        if relics:
            seen_relic += 1
            assert relics[0].position in game.vault_tiles
            again = Game(seed=seed)
            again.level = 3
            again._generate_level()
            assert [
                i.key for i in again.items if i.kind == "relic"
            ] == [relics[0].key]
    assert seen_relic > 0


def test_hook_effects_bow_potion_descend_shrine_kill_thorns_sight():
    # Bow damage/range.
    game = open_game()
    equip(game, "glass_string")
    game.inventory["arrows"] = 6
    target = Fighter(
        name="Goblin", hp=30, max_hp=30, attack=4, defense=0,
        speed=9, position=(9, 5), key="goblin_skirmisher",
    )
    game.enemies = [target]
    game._update_fov()
    game.shoot()
    assert target.hp < 30 - 5  # 5 bow + 2 glass, minus 0 defense

    game = open_game()
    equip(game, "deep_quiver")
    game.inventory["arrows"] = 6
    far = Fighter(
        name="Goblin", hp=30, max_hp=30, attack=4, defense=0,
        speed=9, position=(11, 5), key="goblin_skirmisher",
    )
    game.enemies = [far]
    game._update_fov()
    assert far not in game.bow_targets()  # range 6 -> 5

    # Potion tradeoff.
    game = open_game()
    equip(game, "blood_chalice")
    game.player.hp = 10
    game.inventory["health_potion"] = 1
    game.use_potion()
    assert game.player.hp == 10 + 15 - 5

    # Kill heal.
    game = open_game()
    equip(game, "blood_chalice")
    game.player.hp = 20
    dead = Fighter(
        name="Goblin", hp=0, max_hp=10, attack=4, defense=0,
        speed=9, position=(8, 5), key="goblin_skirmisher",
    )
    game.enemies = [dead]
    game._record_kills()
    assert game.player.hp == 21

    # Descend heal + arrows.
    game = open_game()
    equip(game, "pilgrim_bell")
    game.player.hp = 20
    game.player.position = game.stairs
    game.descend()
    assert game.player.hp >= 20 + 4

    game = open_game()
    equip(game, "deep_quiver")
    arrows = game.inventory.get("arrows", 0)
    game.player.position = game.stairs
    game.descend()
    assert game.inventory["arrows"] == arrows + 3

    # Shrine halved.
    game = open_game()
    equip(game, "pilgrim_bell")
    game.player.hp = 10
    shrine = Shrine(
        key="healing_shrine", name="Healing Shrine",
        position=(5, 5), heal_fraction=0.4,
    )
    game._step_on_shrine(shrine)
    assert shrine.spent
    assert game.player.hp == 10 + (16 // 2)

    # Sight radius.
    game = open_game()
    base_visible = len(game.visible)
    equip(game, "aether_lens")
    game._update_fov()
    assert len(game.visible) > base_visible

    # Thorns reflect melee only, hero must survive.
    game = open_game()
    equip(game, "thorn_crown")
    foe = Fighter(
        name="Goblin", hp=10, max_hp=10, attack=4, defense=0,
        speed=9, position=(6, 5), key="goblin_skirmisher",
    )
    game.enemies = [foe]
    game._enemy_turns()
    assert foe.hp == 8
    assert any("Thorn Crown bites" in line for line in game.log)


def test_save_roundtrip_old_and_corrupt():
    game = open_game()
    equip(game, "ember_heart")
    game.items = [relic_item(RELIC_BY_KEY["stone_aegis"], (7, 5))]
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.relic_key == "ember_heart"
    assert loaded.player.attack == game.player.attack  # not reapplied
    assert loaded.player.max_hp == game.player.max_hp
    assert [i.key for i in loaded.items if i.kind == "relic"] == [
        "stone_aegis"
    ]
    # Old save: no relic fields at all.
    old = copy.deepcopy(data)
    del old["relic_key"]
    old["items"] = [i for i in old["items"] if i["kind"] != "relic"]
    assert Game.from_save_data(old).relic_key == ""
    # Corrupt equipped / floor relic keys are rejected.
    bad = copy.deepcopy(data)
    bad["relic_key"] = "cursed_thing"
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(data)
    bad["items"][0]["key"] = "cursed_thing"
    with pytest.raises(SaveError):
        Game.from_save_data(bad)


def test_help_and_inventory_advertise_relics_and_draw():
    game = open_game()
    assert any("relic" in line.lower() for line in game.help_lines())
    assert any("Relic: none" in line for line in game.inventory_lines())
    equip(game, "aether_lens")
    game.items = [relic_item(RELIC_BY_KEY["ember_heart"], (6, 5))]
    game._update_fov()
    for palette in ("default", PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST):
        game.palette = palette
        for mode in (sprites.RENDERER_SPRITES, sprites.RENDERER_SHAPES):
            screen = pygame.Surface((1056, 848))
            draw(screen, game, pygame.font.Font(None, 20), renderer=mode)
    # Choice overlay draws at both text sizes.
    game.player_move(1, 0)
    assert game.overlay == "relic"
    for large in (False, True):
        game.large_text = large
        screen = pygame.Surface((1056, 848))
        draw(screen, game, pygame.font.Font(None, 20), renderer=sprites.RENDERER_SPRITES)
    assert item_color(
        PALETTE_COLORBLIND, key="ember_heart", kind="relic",
        default_color=(1, 2, 3),
    ) != (1, 2, 3)


def test_choose_relic_reports_true_for_take_and_keep():
    """choose_relic returns True whenever a choice was pending.

    Regression: the take path once fell off the end and returned
    None despite the documented ``-> bool`` contract.
    """
    game = open_game()
    equip(game, "ember_heart")
    game.items = [relic_item(RELIC_BY_KEY["stone_aegis"], (6, 5))]
    game.player_move(1, 0)
    assert game.overlay == "relic"
    assert game.choose_relic(take=True) is True
    assert game.relic_key == "stone_aegis"

    game = open_game()
    equip(game, "ember_heart")
    game.items = [relic_item(RELIC_BY_KEY["stone_aegis"], (6, 5))]
    game.player_move(1, 0)
    assert game.choose_relic(take=False) is True
    assert game.relic_key == "ember_heart"

    game = open_game()
    assert game.choose_relic(take=True) is False
