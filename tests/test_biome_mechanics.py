"""Biome mechanics: moss, lava vents, slick ice, aether rifts."""

from __future__ import annotations

import copy

import pygame
import pytest

from aetherfall.core.biome_mechanics import (
    FEATURE_BY_BIOME,
    MOSS_CHARGES,
    VENT_CYCLE_TURNS,
    VENT_DAMAGE,
    BiomeFeature,
    place_biome_features,
    rift_pair,
)
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    SaveError,
    draw,
)


def _game(seed: int = 1234, level: int = 3) -> Game:
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def _arena(level: int = 3) -> Game:
    """A cleared floor where feature rules can be staged exactly."""
    game = _game(level=level)
    game.grid = [[FLOOR] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    game.enemies = []
    game.items = []
    game.traps = []
    game.shrines = []
    game.doors = []
    game.decor = {}
    game.pillars = set()
    game.vault_tiles = set()
    game.stairs = (GRID_WIDTH - 2, GRID_HEIGHT - 2)
    game.player.position = (2, 2)
    game._update_fov()
    return game


# -- placement --------------------------------------------------------


@pytest.mark.parametrize(
    "level,kind",
    [
        (1, None),
        (3, "moss_patch"),
        (5, "lava_vent"),
        (7, "slick_ice"),
        (9, "aether_rift"),
        (13, "moss_patch"),  # cycle repeats deeper
    ],
)
def test_feature_kind_by_biome(level, kind):
    game = _game(level=level)
    if kind is None:
        assert game.biome_features == []
    else:
        assert game.biome_features
        assert {f.kind for f in game.biome_features} == {kind}
        assert FEATURE_BY_BIOME[game.biome.key] == kind


def test_placement_deterministic_and_never_claims_occupied():
    for level in (3, 5, 7, 9):
        for seed in range(20):
            game = _game(seed=seed, level=level)
            again = _game(seed=seed, level=level)
            assert game.biome_features == again.biome_features
            claimed = {game.player.position, game.stairs}
            claimed.update(e.position for e in game.enemies)
            claimed.update(i.position for i in game.items)
            claimed.update(t.position for t in game.traps)
            claimed.update(s.position for s in game.shrines)
            claimed.update(game.decor)
            claimed.update(game.pillars)
            claimed.update(game.vault_tiles)
            for door in game.doors:
                claimed.add(door.position)
                claimed.add(door.alcove)
            spawn, stairs_room = game.rooms[0], game.rooms[-1]
            for feature in game.biome_features:
                assert feature.position not in claimed
                assert game.grid[feature.position[1]][feature.position[0]] == FLOOR
                for room in (spawn, stairs_room):
                    assert not (
                        room.x <= feature.position[0] < room.x + room.width
                        and room.y <= feature.position[1] < room.y + room.height
                    )


def test_placement_counts_and_rift_pairs():
    moss = _game(level=3).biome_features
    assert len(moss) == 3
    assert all(f.charges == MOSS_CHARGES for f in moss)
    assert len(_game(level=5).biome_features) == 3
    assert len(_game(level=7).biome_features) == 6
    for seed in range(30):
        features = _game(seed=seed, level=9).biome_features
        assert len(features) in (2, 4)
        for feature in features:
            twin = rift_pair(features, feature)
            assert twin is not None
            distance = abs(twin.position[0] - feature.position[0]) + abs(
                twin.position[1] - feature.position[1]
            )
            assert distance >= 10


def test_placement_does_not_mutate_grid():
    game = _game(level=7)
    grid = copy.deepcopy(game.grid)
    place_biome_features(
        game.grid,
        game.rooms,
        seed=1,
        biome_key="frost_vault",
        occupied=set(),
    )
    assert game.grid == grid


# -- moss -------------------------------------------------------------


def test_moss_heals_per_turn_and_withers():
    game = _arena(level=3)
    patch = BiomeFeature((2, 2), "moss_patch", charges=2)
    game.biome_features = [patch]
    game.player.hp = game.player.max_hp - 5
    game.wait()
    assert game.player.hp == game.player.max_hp - 4
    assert patch.charges == 1
    game.wait()
    assert patch.charges == 0 and patch.spent
    hp = game.player.hp
    game.wait()
    assert game.player.hp == hp  # withered: no farming


def test_moss_keeps_charges_at_full_hp():
    game = _arena(level=3)
    patch = BiomeFeature((2, 2), "moss_patch", charges=3)
    game.biome_features = [patch]
    game.wait()
    assert patch.charges == 3


# -- lava vents -------------------------------------------------------


def test_vent_cycle_telegraph_then_eruption():
    game = _arena(level=5)
    game.biome_features = [BiomeFeature((2, 2), "lava_vent")]
    game.vent_timer = VENT_CYCLE_TURNS - 1
    for _ in range(VENT_CYCLE_TURNS - 1):
        game.wait()
        assert game.player.hp == game.player.max_hp
    assert game.vent_warning
    assert any("VENTS ERUPT NEXT TURN" in line for line in game.hud_lines())
    game.wait()  # still standing on the vent
    assert game.player.hp == game.player.max_hp - VENT_DAMAGE
    assert not game.vent_warning


def test_stepping_off_vent_dodges_and_enemy_is_caught():
    game = _arena(level=5)
    game.biome_features = [
        BiomeFeature((2, 2), "lava_vent"),
        BiomeFeature((6, 6), "lava_vent"),
    ]
    game.vent_timer = 0
    enemy_game = _game(level=5)
    enemy = enemy_game.enemies[0]
    enemy.position = (6, 6)
    enemy.hp = enemy.max_hp = 20
    game.enemies = [enemy]
    game.player_move(1, 0)  # step off during the warning turn
    assert game.player.hp == game.player.max_hp
    assert enemy.hp == 20 - VENT_DAMAGE


def test_vent_step_warning_log():
    game = _arena(level=5)
    game.biome_features = [BiomeFeature((3, 2), "lava_vent")]
    game.vent_timer = 0
    game.player_move(1, 0)
    assert any("erupts after your next action" in m for m in game.log)


# -- slick ice --------------------------------------------------------


def test_ice_slides_one_extra_tile_never_chains():
    game = _arena(level=7)
    game.biome_features = [
        BiomeFeature((3, 2), "slick_ice"),
        BiomeFeature((4, 2), "slick_ice"),
    ]
    game.player_move(1, 0)
    assert game.player.position == (4, 2)  # one extra, no chain


def test_ice_slide_blocked_by_wall_and_enemy():
    game = _arena(level=7)
    game.biome_features = [BiomeFeature((3, 2), "slick_ice")]
    game.grid[2][4] = WALL
    game.player_move(1, 0)
    assert game.player.position == (3, 2)

    game = _arena(level=7)
    game.companion_enabled = False  # slide test: no sprite zaps
    game.biome_features = [BiomeFeature((3, 2), "slick_ice")]
    enemy = _game(level=7).enemies[0]
    enemy.position = (4, 2)
    hp = enemy.hp
    game.enemies = [enemy]
    game.player_move(1, 0)
    assert game.player.position == (3, 2)
    assert enemy.hp == hp  # slide never bump-attacks


# -- aether rifts -----------------------------------------------------


def test_rift_teleports_to_twin_and_back():
    game = _arena(level=9)
    game.biome_features = [
        BiomeFeature((3, 2), "aether_rift", pair=0),
        BiomeFeature((20, 20), "aether_rift", pair=0),
    ]
    game.player_move(1, 0)
    assert game.player.position == (20, 20)
    game.player_move(1, 0)  # step off
    game.player_move(-1, 0)  # step back on
    assert game.player.position == (3, 2)


def test_rift_fizzles_when_twin_occupied():
    game = _arena(level=9)
    game.biome_features = [
        BiomeFeature((3, 2), "aether_rift", pair=0),
        BiomeFeature((20, 20), "aether_rift", pair=0),
    ]
    enemy = _game(level=9).enemies[0]
    enemy.position = (20, 20)
    game.enemies = [enemy]
    game.player_move(1, 0)
    assert game.player.position == (3, 2)
    assert any("fizzles" in m for m in game.log)


def test_blink_never_lands_on_vent_or_rift():
    import random

    for level in (5, 9):
        game = _arena(level=level)
        kind = "lava_vent" if level == 5 else "aether_rift"
        game.biome_features = [
            BiomeFeature((10, 10), kind, pair=0),
            BiomeFeature((30, 20), kind, pair=0),
        ]
        game.inventory["blink_scroll"] = 50
        game.visible = {
            (x, y)
            for y in range(GRID_HEIGHT)
            for x in range(GRID_WIDTH)
        }
        for seed in range(20):
            game.player.position = (2, 2)
            assert game.use_blink_scroll(rng=random.Random(seed))
            assert game.player.position not in {(10, 10), (30, 20)}


# -- save / load ------------------------------------------------------


def test_save_round_trip_and_old_save():
    game = _game(level=9)
    game.vent_timer = 1
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.biome_features == game.biome_features
    assert loaded.vent_timer == 1

    old = copy.deepcopy(data)
    del old["biome_features"]
    del old["vent_timer"]
    loaded_old = Game.from_save_data(old)
    assert loaded_old.biome_features == []
    assert loaded_old.vent_timer == VENT_CYCLE_TURNS - 1


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["biome_features"].__setitem__(
            0, [d["stairs"][0], d["stairs"][1], "aether_rift", 0, 0]
        ),
        lambda d: d["biome_features"][0].__setitem__(2, "lava_pool"),
        lambda d: d["biome_features"][0].__setitem__(3, 99),
        lambda d: d["biome_features"][0].__setitem__(4, -1),
        lambda d: d.__setitem__("vent_timer", 99),
        lambda d: d.__setitem__("biome_features", "rifts"),
    ],
)
def test_corrupt_feature_save_rejected(mutate):
    data = _game(level=9).to_save_data()
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


# -- presentation -----------------------------------------------------


def test_help_and_descend_announce_mechanic():
    game = _game(level=2)
    game.enemies = []
    game.player.position = game.stairs
    game.descend()
    assert game.level == 3
    assert any("Regen moss patches heal" in m for m in game.log)
    assert any("moss patches heal" in line for line in game.help_lines())


def test_minimap_marks_explored_features_only():
    game = _game(level=7)
    game.explored = set()
    assert game.minimap_markers()["features"] == []
    game.explored = {f.position for f in game.biome_features}
    assert game.minimap_markers()["features"] == sorted(
        f.position for f in game.biome_features
    )


def test_draw_all_biome_features_both_renderers_palettes():
    pygame.init()
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for level in (3, 5, 7, 9):
        game = _game(level=level)
        game.explored = {
            (x, y)
            for y in range(GRID_HEIGHT)
            for x in range(GRID_WIDTH)
        }
        game.visible = set(game.explored)
        if level == 5:
            game.vent_timer = 0  # warning plate drawn
        for renderer in ("sprites", "shapes"):
            for palette in ("default", "colorblind"):
                draw(screen, game, font, renderer=renderer, palette=palette)
