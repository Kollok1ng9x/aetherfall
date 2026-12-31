"""Post-victory endgame: biome variants, champions, final boss.

Depth 16+ is past the victory floor: the biome cycle returns as
its endgame variant, crown-marked champions join the spawn rolls
(own RNG stream, capped, guaranteed greater-potion drop), and at
depth 20 (and every 20 after) the Null Sovereign holds the boss
floor unless the run opted out with ``--no-final-boss``. Layout,
spawns, elites, and pre-16 floors must be exactly as before.
"""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.biomes import (
    BIOMES,
    ENDGAME_BIOMES,
    apply_tint,
    biome_for_depth,
    biome_summary,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.endgame import (
    ENDGAME_DEPTH,
    FINAL_BOSS_KEY,
    apply_champion,
    crown_marker_shapes,
    is_endgame_depth,
    is_final_boss_depth,
    should_spawn_champion,
)
from aetherfall.core.palette import fighter_color, semantic_color
from aetherfall.core.savegame import SaveError
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    parse_cli_args,
)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield surface
    # Leave the display up: quitting pygame here breaks later
    # modules that share the session (repo convention).


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def game_on_level(level, seed=42, **kwargs):
    game = Game(seed=seed, **kwargs)
    game.level = level
    game._generate_level()
    return game


def luminance(color):
    return 0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]


# -- biome variant cycle ----------------------------------------------------


def test_endgame_biome_variants_from_depth_16():
    # Pre-endgame bands are untouched, including the second cycle.
    assert biome_for_depth(15).name == "Ember Halls"
    assert not biome_for_depth(15).endgame
    names = [biome_for_depth(depth).name for depth in range(16, 27)]
    assert names == [
        "Pyreheart Halls",  # 16: variant starts exactly at 16
        "Rimebound Vault", "Rimebound Vault",
        "Unbound Aether", "Unbound Aether",
        "Shattered Crypt", "Shattered Crypt",
        "Thornwild Depths", "Thornwild Depths",
        "Pyreheart Halls", "Pyreheart Halls",
    ]
    assert all(biome_for_depth(d).endgame for d in range(16, 41))
    # Same keys in the same order, so key-driven presentation
    # (ambient particles, biome lore, decor) carries over.
    assert [b.key for b in ENDGAME_BIOMES] == [b.key for b in BIOMES]
    for base, variant in zip(BIOMES, ENDGAME_BIOMES, strict=True):
        assert variant.name != base.name
        assert variant.tagline != base.tagline
        assert variant.floor_tint != base.floor_tint
        assert variant.accent is not None
        for tint in (variant.floor_tint, variant.wall_tint):
            assert all(0.7 <= factor <= 1.35 for factor in tint)
    assert "endgame variants from depth 16" in biome_summary()
    assert is_endgame_depth(15) is False
    assert is_endgame_depth(ENDGAME_DEPTH) is True


def test_endgame_walls_stay_brighter_than_floors():
    for palette in ("default", "colorblind", "high_contrast"):
        floor = semantic_color(palette, "floor")
        wall = semantic_color(palette, "wall")
        for biome in ENDGAME_BIOMES:
            assert luminance(
                apply_tint(wall, biome.wall_tint)
            ) > luminance(apply_tint(floor, biome.floor_tint)) + 10


def test_descend_to_16_announces_endgame_and_variant():
    game = game_on_level(15)
    game.boss_enemy().hp = 0
    game.player.position = game.stairs
    game.descend()
    # The cleared victory floor offers the win first; banking it
    # and taking the stairs again reaches the endgame.
    assert game.victory_pending and game.level == 15
    assert game.continue_endless()
    game.player.position = game.stairs
    game.descend()
    assert game.level == 16
    assert game.biome.name == "Pyreheart Halls"
    assert any("Pyreheart Halls" in line for line in game.log)
    assert any(
        "Endgame:" in line and "champions" in line
        and "final boss waits at depth 20" in line
        for line in game.log
    )
    # Opted-out runs announce champions without the final boss.
    opted = game_on_level(15, final_boss=False)
    opted.boss_enemy().hp = 0
    opted.player.position = opted.stairs
    opted.descend()
    assert opted.continue_endless()
    opted.player.position = opted.stairs
    opted.descend()
    assert any("Endgame:" in line for line in opted.log)
    assert not any("final boss waits" in line for line in opted.log)


# -- champions ---------------------------------------------------------------


def test_champion_rules_pure():
    rng = random.Random(1)
    assert not should_spawn_champion(rng, level=15)
    assert not should_spawn_champion(rng, level=16, is_boss=True)
    assert not should_spawn_champion(rng, level=16, is_elite=True)
    assert not should_spawn_champion(
        rng, level=16, champions_so_far=2
    )
    fighter = Fighter(
        name="Cultist", hp=40, max_hp=40, attack=9, defense=1,
        speed=8, ranged_range=5, ranged_attack=7,
    )
    apply_champion(fighter)
    assert fighter.is_champion
    assert fighter.name == "Champion Cultist"
    assert fighter.max_hp == fighter.hp == 100  # x2.5
    assert fighter.attack == 12 and fighter.ranged_attack == 10
    assert fighter.defense == 2
    assert fighter.champion_drop == "greater_health_potion"
    apply_champion(fighter)  # idempotent, never stacks
    assert fighter.max_hp == 100 and fighter.name == "Champion Cultist"
    # Crown silhouette differs from a plain polygon badge.
    shapes = crown_marker_shapes(0, 0, 6)
    assert [kind for kind, _ in shapes] == ["polygon", "circle"]


def test_champions_only_endgame_capped_and_deterministic():
    for level in (3, 10, 15):
        for seed in range(10):
            game = game_on_level(level, seed=seed)
            assert not any(e.is_champion for e in game.enemies)
    total = 0
    for seed in range(40):
        for level in (16, 18, 21):
            game = game_on_level(level, seed=seed)
            champions = [e for e in game.enemies if e.is_champion]
            assert len(champions) <= 2
            total += len(champions)
            for champion in champions:
                assert not champion.is_elite and not champion.is_boss
                assert champion.name.startswith("Champion ")
                assert champion.champion_drop == "greater_health_potion"
    assert total > 20  # champions actually occur (~0.5/floor)
    first = game_on_level(17, seed=123)
    second = game_on_level(17, seed=123)
    assert [(e.name, e.position, e.max_hp) for e in first.enemies] == [
        (e.name, e.position, e.max_hp) for e in second.enemies
    ]


def test_champion_roll_never_moves_layout_or_elites():
    # Same seed at depth 15 vs a champion-bearing depth-16 floor is
    # a different floor; instead prove the stream isolation directly:
    # stripping champion scaling, spawn order/types/tiles/elites at
    # depth 16 match a floor generated with champions impossible
    # (cap reached before any roll draws).
    import aetherfall.main as main_module

    game = game_on_level(16, seed=7)
    baseline = [
        (e.key, e.position, e.is_elite) for e in game.enemies
    ]
    original = main_module.should_spawn_champion
    main_module.should_spawn_champion = lambda *a, **k: False
    try:
        plain = game_on_level(16, seed=7)
    finally:
        main_module.should_spawn_champion = original
    assert [(e.key, e.position, e.is_elite) for e in plain.enemies] == (
        baseline
    )
    assert not any(e.is_champion for e in plain.enemies)


def test_champion_drop_exactly_once_and_inspect():
    game = game_on_level(16, seed=3)
    champion = next(
        (e for e in game.enemies if e.is_champion), None
    )
    if champion is None:  # force one deterministically
        champion = next(e for e in game.enemies if not e.is_elite)
        apply_champion(champion)
    champion.position = (
        game.player.position[0] + 1, game.player.position[1]
    )
    game.visible.add(champion.position)
    game.inspected = champion
    lines = game.inspect_lines()
    assert "CHAMPION" in lines[0]
    assert any(
        "Champion:" in line and "Greater Health Potion" in line
        for line in lines
    )
    champion.hp = 0
    game._record_kills()
    drops = [
        item for item in game.items
        if item.key == "greater_health_potion"
        and item.position == champion.position
    ]
    assert len(drops) == 1
    game._record_kills()  # exactly once
    assert len([
        item for item in game.items
        if item.key == "greater_health_potion"
        and item.position == champion.position
    ]) == 1
    assert any("drops a Greater Health Potion" in line
               for line in game.log)


# -- final boss ---------------------------------------------------------------


def test_final_boss_holds_depth_20_and_40_unless_opted_out():
    assert is_final_boss_depth(20) and is_final_boss_depth(40)
    assert not is_final_boss_depth(15)
    assert not is_final_boss_depth(25)
    for level in (20, 40):
        boss = game_on_level(level).boss_enemy()
        assert boss.key == FINAL_BOSS_KEY
        assert boss.name == "Null Sovereign"
        assert boss.is_boss and not boss.is_elite
        assert not boss.is_champion
        assert boss.inflicts_status.key == "frozen"
        assert boss.ranged_range == 6
    # Cycle floors around it keep the four-boss rotation.
    assert game_on_level(15).boss_enemy().key == "frost_revenant"
    assert game_on_level(25).boss_enemy().key == "gloom_herald"
    assert game_on_level(30).boss_enemy().key == "aether_warden"
    # Opt-out gives depth 20 to the cycle's fourth slot instead.
    opted = game_on_level(20, final_boss=False).boss_enemy()
    assert opted.key == "gloom_herald"
    # Conservative trade vs the Herald it replaces at depth 20:
    # tankier and harder-hitting, at the same telegraph
    # range — a step up, not a wall.
    sovereign = game_on_level(20).boss_enemy()
    assert sovereign.max_hp > opted.max_hp
    assert sovereign.attack == opted.attack + 3
    assert sovereign.ranged_range == opted.ranged_range


def test_final_boss_seals_rewards_and_inspects():
    game = game_on_level(20)
    boss = game.living_boss()
    game.player.position = game.stairs
    game.descend()
    assert game.level == 20  # ward seals, no turn spent on descend
    boss.position = (
        game.player.position[0] + 1, game.player.position[1]
    )
    game.visible.add(boss.position)
    game.inspected = boss
    lines = game.inspect_lines()
    assert "BOSS" in lines[0]
    assert any("Final boss:" in line for line in lines)
    arrows_before = game.arrow_count()
    boss.hp = 0
    game._check_boss_defeat()
    # The reward is the boss chest on the Sovereign's tile (the
    # merged boss-reward system): stepping onto it claims the
    # bundle, 6 arrows included.
    game.player.position = boss.position
    game._open_boss_chest()
    assert game.arrow_count() == arrows_before + 6
    assert any("stair ward breaks" in line for line in game.log)
    game.player.position = game.stairs
    game.descend()
    assert game.level == 21


def test_final_boss_cli_option():
    assert parse_cli_args([]).final_boss is True
    assert parse_cli_args(["--final-boss"]).final_boss is True
    assert parse_cli_args(["--no-final-boss"]).final_boss is False


# -- save compatibility -------------------------------------------------------


def test_save_roundtrip_champion_final_boss_and_old_saves():
    game = game_on_level(20, seed=9, final_boss=False)
    champion = next(e for e in game.enemies if not e.is_elite
                    and not e.is_boss)
    apply_champion(champion)
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.final_boss is False
    loaded_champion = next(e for e in loaded.enemies if e.is_champion)
    assert loaded_champion.name == champion.name
    assert loaded_champion.champion_drop == "greater_health_potion"
    assert loaded.to_save_data() == data

    old = copy.deepcopy(data)
    del old["final_boss"]
    for enemy in old["enemies"]:
        for field in ("is_champion", "champion_drop",
                      "champion_drop_claimed"):
            enemy.pop(field, None)
    legacy = Game.from_save_data(old)
    assert legacy.final_boss is True  # older saves: final boss on
    assert not any(e.is_champion for e in legacy.enemies)

    bad = copy.deepcopy(data)
    bad["final_boss"] = "yes"
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(data)
    boss_entry = next(e for e in bad["enemies"] if e["is_boss"])
    boss_entry["is_champion"] = True
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(data)
    plain = next(e for e in bad["enemies"] if not e["is_champion"])
    plain["champion_drop"] = "greater_health_potion"
    with pytest.raises(SaveError):
        Game.from_save_data(bad)


# -- presentation -------------------------------------------------------------


def test_help_names_champions_and_final_boss():
    text = "\n".join(Game(seed=1).help_lines())
    assert "crown champions (16+)" in text
    assert "final boss 20" in text
    assert "variants 16+" in text


def test_sovereign_palette_distinct_and_frames_render(screen, font):
    for palette in ("default", "colorblind", "high_contrast"):
        color = fighter_color(
            palette, key=FINAL_BOSS_KEY, default_color=(200, 190, 255)
        )
        assert color != fighter_color(
            palette, key="aether_warden", default_color=(230, 80, 220)
        )
        assert color != fighter_color(
            palette, key="pyre_tyrant", default_color=(235, 70, 40)
        )
    # Endgame floor + final boss + champion render in both
    # renderers and all palettes without error.
    for level in (16, 20):
        game = game_on_level(level, seed=35)
        champion = next(
            (e for e in game.enemies
             if not e.is_elite and not e.is_boss),
            None,
        )
        if champion is not None and not champion.is_champion:
            apply_champion(champion)
        game.explored = {
            (x, y)
            for y, row in enumerate(game.grid)
            for x in range(len(row))
        }
        game.visible = set(game.explored)
        for renderer in ("sprites", "shapes"):
            for palette in ("default", "colorblind", "high_contrast"):
                game.palette = palette
                draw(screen, game, font, renderer=renderer)
    # Champion crown marker draws (shape, both palettes).
    surface = pygame.Surface((48, 48))
    for palette in ("default", "colorblind", "high_contrast"):
        sprites.draw_champion_marker(surface, (24, 24), palette)
