"""Elite enemy variants (#21): spawn, scaling, drop, save/load."""

import copy
import math
import os
import random
from dataclasses import replace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter
from aetherfall.core.difficulty import difficulty_settings
from aetherfall.core.elites import (
    DEFAULT_ELITE_SETTINGS,
    apply_elite,
    elite_settings_from_template,
    should_spawn_elite,
)
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import PALETTE_COLORBLIND, semantic_color
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status
from aetherfall.main import (
    Game,
    load_affix_settings,
    load_elite_settings,
    load_enemy_templates,
    status_template,
)

BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((200, 200))
    yield


def make_enemy(**overrides):
    fields = {
        "name": "Skeleton Archer", "hp": 12, "max_hp": 12, "attack": 6,
        "defense": 1, "speed": 9, "position": (6, 5),
        "key": "skeleton_archer", "ranged_range": 6, "ranged_attack": 6,
    }
    fields.update(overrides)
    return Fighter(**fields)


def open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def elite_enemy(position=(6, 5), hp=5):
    enemy = make_enemy(position=position)
    apply_elite(enemy, load_elite_settings())
    enemy.hp = hp
    return enemy


# -- settings and core rules -----------------------------------------------


def test_settings_load_from_data_file():
    settings = load_elite_settings()
    assert settings.name_prefix == "Elite"
    assert settings.min_level == 3
    assert settings.chance == pytest.approx(0.12)
    assert settings.hp_multiplier == pytest.approx(2.0)
    assert settings.attack_bonus == 2
    assert settings.ranged_attack_bonus == 2
    assert settings.drop_item == "health_potion"


def test_settings_from_invalid_template_fall_back_safely():
    assert elite_settings_from_template(None) == DEFAULT_ELITE_SETTINGS
    assert elite_settings_from_template("junk") == DEFAULT_ELITE_SETTINGS
    settings = elite_settings_from_template(
        {
            "chance": 5,  # clamped to 1
            "hp_multiplier": 0.5,  # clamped to 1: never weaker
            "min_level": 0,  # clamped to 1
            "attack_bonus": -3,  # clamped to 0
            "name_prefix": "",
            "drop_item": 42,
        }
    )
    assert settings.chance == 1.0
    assert settings.hp_multiplier == 1.0
    assert settings.min_level == 1
    assert settings.attack_bonus == 0
    assert settings.name_prefix == "Elite"
    assert settings.drop_item == "health_potion"


def test_should_spawn_elite_gates():
    always = replace(DEFAULT_ELITE_SETTINGS, chance=1.0)
    never = replace(DEFAULT_ELITE_SETTINGS, chance=0.0)
    rng = random.Random(0)
    assert should_spawn_elite(rng, level=3, settings=always)
    assert not should_spawn_elite(rng, level=2, settings=always)
    assert not should_spawn_elite(rng, level=10, settings=always, is_boss=True)
    assert not should_spawn_elite(rng, level=10, settings=never)
    # Ineligible rolls do not draw from the RNG stream.
    rng = random.Random(0)
    state = rng.getstate()
    should_spawn_elite(rng, level=1, settings=always)
    should_spawn_elite(rng, level=10, settings=always, is_boss=True)
    assert rng.getstate() == state


def test_apply_elite_scales_and_is_idempotent():
    enemy = make_enemy()
    apply_elite(enemy, load_elite_settings())
    assert enemy.is_elite
    assert enemy.name == "Elite Skeleton Archer"
    assert enemy.max_hp == 24 and enemy.hp == 24  # 12 x 2.0
    assert enemy.attack == 8  # 6 + 2
    assert enemy.ranged_attack == 8
    assert enemy.defense == 1 and enemy.speed == 9  # unchanged
    assert enemy.elite_drop == "health_potion"
    apply_elite(enemy, load_elite_settings())  # never stacks
    assert enemy.name == "Elite Skeleton Archer"
    assert enemy.max_hp == 24 and enemy.attack == 8


def test_apply_elite_rounds_hp_up_and_skips_boss():
    settings = replace(DEFAULT_ELITE_SETTINGS, hp_multiplier=1.5)
    enemy = make_enemy(hp=11, max_hp=11, ranged_attack=None)
    apply_elite(enemy, settings)
    assert enemy.max_hp == math.ceil(11 * 1.5)
    assert enemy.ranged_attack is None  # melee-only stays melee-only
    boss = make_enemy(name="Aether Warden", is_boss=True)
    apply_elite(boss, settings)
    assert not boss.is_elite and boss.name == "Aether Warden"


# -- spawning ----------------------------------------------------------------


@pytest.mark.parametrize("level", [1, 2])
def test_no_elites_before_level_three(level):
    for seed in range(20):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        # Haunted depth-event floors are the one exception: elites
        # may stalk level 2 there (announced on arrival).
        if game.floor_event and game.floor_event.key == "haunted":
            continue
        assert not any(e.is_elite for e in game.enemies)


def test_elites_spawn_deterministically_from_level_three():
    def snapshot(seed, level):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        return [
            (e.key, e.name, e.position, e.hp, e.attack, e.is_elite)
            for e in game.enemies
        ]

    for level in (3, 4, 7):
        assert snapshot(42, level) == snapshot(42, level)
    total_elites = 0
    total = 0
    for seed in range(30):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        total_elites += sum(e.is_elite for e in game.enemies)
        total += len(game.enemies)
    assert 0 < total_elites < total // 2  # small chance, not most enemies


def test_elite_scaling_applies_after_difficulty():
    templates = load_enemy_templates()
    settings = load_elite_settings()
    affixes = {affix.key: affix for affix in load_affix_settings()}
    found = 0
    for seed in range(40):
        game = Game(seed=seed, difficulty="hard")
        game.level = 4
        game._generate_level()
        difficulty = difficulty_settings("hard")
        for enemy in game.enemies:
            if not enemy.is_elite:
                continue
            found += 1
            template = templates[enemy.key]
            base_hp = template["hp"] + difficulty.enemy_hp_bonus(4)
            # Spawned elites roll an affix, whose reduced stat trade
            # replaces part of the plain elite bonus (see
            # tests/test_elite_affixes.py).
            affix = affixes[enemy.elite_affix]
            assert enemy.max_hp == math.ceil(base_hp * affix.hp_multiplier)
            assert enemy.hp == enemy.max_hp
            assert enemy.attack == (
                template["attack"]
                + difficulty.enemy_attack_bonus(4)
                + affix.attack_bonus
            )
            assert enemy.name == (
                f"{affix.name} Elite {template['name']}"
            )
            assert affix.hp_multiplier < settings.hp_multiplier
            assert affix.attack_bonus < settings.attack_bonus
    assert found > 0


def test_boss_is_never_elite():
    for level in (5, 10, 15):
        for seed in range(10):
            game = Game(seed=seed)
            game.level = level
            game._generate_level()
            boss = game.boss_enemy()
            assert boss is not None
            assert boss.is_boss and not boss.is_elite
            assert not boss.name.startswith("Elite")


def test_elite_rolls_do_not_change_layout_spawns_items_or_traps(monkeypatch):
    from aetherfall import main

    def snapshot():
        game = Game(seed=42)
        game.level = 5
        game._generate_level()
        return (
            game.grid,
            [(e.key, e.position) for e in game.enemies],
            [(i.key, i.position) for i in game.items],
            [(t.key, t.position) for t in game.traps],
        )

    with_elites = snapshot()
    monkeypatch.setattr(
        main, "load_elite_settings",
        lambda: replace(DEFAULT_ELITE_SETTINGS, chance=0.0),
    )
    without_elites = snapshot()
    assert with_elites == without_elites


# -- guaranteed potion drop --------------------------------------------------


def test_elite_melee_kill_drops_potion_once():
    game = open_game()
    elite = elite_enemy(hp=1)
    game.enemies = [elite]
    potions_before = game.potion_count()
    game.player_move(1, 0)  # bump-attack kills the elite
    assert not elite.is_alive
    drops = [i for i in game.items if i.key == "health_potion"]
    assert len(drops) == 1 and drops[0].position == (6, 5)
    assert any("Elite Skeleton Archer drops a Health Potion" in m
               for m in game.log)
    assert elite.elite_drop_claimed
    game._record_kills()  # exactly once, however often recorded
    assert len([i for i in game.items if i.key == "health_potion"]) == 1
    game.player_move(1, 0)  # step onto the drop and pick it up
    # +1 elite drop potion; the clear-floor quest (sole enemy) pays
    # its 25 gold reward in the merged gold economy.
    assert game.potion_count() == potions_before + 1
    assert game.gold >= 25


def test_elite_poison_kill_also_drops():
    game = open_game()
    elite = elite_enemy(position=(9, 5), hp=1)
    apply_status(elite, status_template("poison"))
    game.enemies = [elite]
    game.wait()  # poison ticks at the start of the elite's turn
    assert not elite.is_alive
    drops = [i for i in game.items if i.key == "health_potion"]
    assert len(drops) == 1 and drops[0].position == (9, 5)


def test_elite_drop_lands_even_if_item_already_there():
    from aetherfall.core.items import item_from_template
    from aetherfall.main import load_item_templates

    game = open_game()
    elite = elite_enemy(hp=1)
    game.enemies = [elite]
    game.items = [
        item_from_template(
            "arrows", load_item_templates()["arrows"], elite.position
        )
    ]
    game.player_move(1, 0)
    keys = sorted(i.key for i in game.items)
    assert keys == ["arrows", "health_potion"]


def test_normal_enemy_kill_drops_nothing():
    game = open_game()
    game.enemies = [make_enemy(hp=1)]
    game.player_move(1, 0)
    assert game.items == []


def test_elite_name_shows_in_targeting():
    game = open_game()
    game.enemies = [elite_enemy(position=(8, 5), hp=24)]
    game._update_fov()
    target = game.cycle_target()
    assert target is not None and target.name == "Elite Skeleton Archer"
    assert any("Targeting Elite Skeleton Archer" in m for m in game.log)


# -- save/load ---------------------------------------------------------------


def test_elite_state_survives_save_load():
    game = Game(seed=42)
    game.level = 3
    game._generate_level()
    # Force one elite if the seed rolled none, to test the fields.
    if not any(e.is_elite for e in game.enemies):
        apply_elite(game.enemies[0], load_elite_settings())
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.enemies == game.enemies
    assert any(e.is_elite for e in loaded.enemies)


def test_dead_elite_drop_not_repeated_after_load():
    game = open_game()
    elite = elite_enemy(hp=1)
    game.enemies = [elite]
    game.player_move(1, 0)
    assert len(game.items) == 1
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    loaded._record_kills()
    assert len(loaded.items) == 1
    assert loaded.enemies[0].elite_drop_claimed


def test_old_save_without_elite_fields_loads():
    game = Game(seed=42)
    data = copy.deepcopy(game.to_save_data())
    for fighter in [data["player"], *data["enemies"]]:
        fighter.pop("is_elite", None)
        fighter.pop("elite_drop", None)
        fighter.pop("elite_drop_claimed", None)
    loaded = Game.from_save_data(data)
    assert not any(e.is_elite for e in loaded.enemies)


def test_save_with_boss_and_elite_is_rejected():
    game = Game(seed=42)
    game.level = 5
    game._generate_level()
    data = copy.deepcopy(game.to_save_data())
    boss = next(e for e in data["enemies"] if e["is_boss"])
    boss["is_elite"] = True
    with pytest.raises(SaveError, match="both boss and elite"):
        Game.from_save_data(data)


# -- rendering ---------------------------------------------------------------


def test_elite_marker_visible_in_both_modes_and_palettes():
    screen = pygame.display.get_surface()
    font = pygame.font.SysFont(None, 20)

    def signature():
        return tuple(
            tuple(screen.get_at((x, y))[:3]) for x in range(48) for y in range(48)
        )

    for mode in ("sprites", "shapes"):
        for palette in ("default", PALETTE_COLORBLIND):
            normal = make_enemy(position=(1, 1))
            screen.fill(BACKGROUND)
            sprites.draw_fighter(
                screen, normal, font, tile=24, mode=mode, palette=palette
            )
            plain = signature()
            elite = make_enemy(position=(1, 1))
            apply_elite(elite, load_elite_settings())
            screen.fill(BACKGROUND)
            sprites.draw_fighter(
                screen, elite, font, tile=24, mode=mode, palette=palette
            )
            marked = signature()
            assert plain != marked, (mode, palette)
            assert semantic_color(palette, "elite") in marked, (mode, palette)
