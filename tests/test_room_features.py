"""Room variety: pillars, vault alcove, biome decor."""

from __future__ import annotations

import copy

import pygame
import pytest

from aetherfall.core.map_gen import FLOOR, WALL, generate_dungeon
from aetherfall.core.room_features import (
    DECOR_BY_BIOME,
    place_decor,
    place_pillars,
    place_vault,
    reachable_floor,
)
from aetherfall.main import Game, SaveError, draw


def _game(seed: int, level: int) -> Game:
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def test_pillars_deterministic_and_solid():
    grid_a, rooms_a = generate_dungeon(seed=7)
    grid_b, rooms_b = generate_dungeon(seed=7)
    start = rooms_a[0].center
    pillars_a = place_pillars(
        grid_a, rooms_a, seed=99, occupied={start}, start=start
    )
    pillars_b = place_pillars(
        grid_b, rooms_b, seed=99, occupied={start}, start=start
    )
    assert pillars_a == pillars_b
    assert grid_a == grid_b
    for x, y in pillars_a:
        assert grid_a[y][x] == WALL


def test_connectivity_guaranteed_many_seeds_and_levels():
    for seed in range(30):
        for level in (1, 2, 5, 9):
            game = _game(seed, level)
            reachable = reachable_floor(game.grid, game.player.position)
            assert game.stairs in reachable
            # A shut sealed vault is an intentional exception like
            # the locked alcove and the secret chamber: its elite
            # guardian stands inside, unreachable until the seal
            # is broken by hand.
            vault_tiles = (
                set(game.sealed_vault.tiles)
                if game.sealed_vault is not None
                and not game.sealed_vault.opened
                else set()
            )
            for enemy in game.enemies:
                if enemy.position in vault_tiles:
                    continue
                assert enemy.position in reachable
            alcoves = {door.alcove for door in game.doors if door.locked}
            for item in game.items:
                if item.position not in alcoves:
                    assert item.position in reachable
            # No floor is sealed off: everything reachable or vault
            # (vault connects through its entry, so reachable too).
            all_floor = {
                (x, y)
                for y, row in enumerate(game.grid)
                for x, value in enumerate(row)
                if value == FLOOR
            }
            # Locked-door alcove, a shut secret chamber, and a
            # shut sealed vault are the intentional exceptions
            # (all open by hand, all dead ends).
            sealed = alcoves | vault_tiles | {
                tile
                for secret in game.secrets
                if not secret.opened
                for tile in secret.tiles
            }
            assert all_floor - sealed <= reachable


def test_pillars_never_claim_occupied_or_spawn_room():
    seen = 0
    for seed in range(40):
        game = _game(seed, 3)
        seen += len(game.pillars)
        spawn = game.rooms[0]
        for position in game.pillars:
            assert position != game.player.position
            assert position != game.stairs
            assert not (
                spawn.x <= position[0] < spawn.x + spawn.width
                and spawn.y <= position[1] < spawn.y + spawn.height
            )
            assert all(position != e.position for e in game.enemies)
            assert all(position != i.position for i in game.items)
    assert seen > 0  # pillars actually occur


def test_vault_is_dead_end_with_loot():
    vaults = 0
    for seed in range(60):
        game = _game(seed, 4)
        if not game.vault_tiles:
            continue
        vaults += 1
        assert len(game.vault_tiles) == 4
        external_floor = {
            (x + dx, y + dy)
            for x, y in game.vault_tiles
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if (x + dx, y + dy) not in game.vault_tiles
            and game.grid[y + dy][x + dx] == FLOOR
        }
        assert len(external_floor) == 1  # one way in, never a shortcut
        loot = [i for i in game.items if i.position in game.vault_tiles]
        assert len(loot) == 1
        assert loot[0].key in ("arrows", "stun_bomb") or loot[0].kind == "relic"
    assert vaults > 5  # vaults actually occur, but not always
    assert vaults < 60


def test_place_vault_none_when_no_candidate():
    grid = [[WALL] * 10 for _ in range(10)]
    assert place_vault(grid, [], seed=1) is None


def test_decor_kind_by_biome_and_walkable():
    for level, biome_key in (
        (1, "stone_crypt"),
        (3, "mossy_depths"),
        (5, "ember_halls"),
        (7, "frost_vault"),
        (9, "aether_deep"),
    ):
        game = _game(11, level)
        assert game.biome.key == biome_key
        assert game.decor
        assert set(game.decor.values()) == {DECOR_BY_BIOME[biome_key]}
        for position in game.decor:
            assert game.grid[position[1]][position[0]] == FLOOR
            assert position != game.stairs
            assert position not in game.pillars
            assert position not in game.vault_tiles


def test_decor_unknown_biome_empty():
    grid, rooms = generate_dungeon(seed=3)
    assert place_decor(
        grid, rooms, seed=1, biome_key="nowhere", occupied=set()
    ) == {}


def test_save_round_trip_and_old_save():
    game = next(
        _game(seed, 5)
        for seed in range(50)
        if _game(seed, 5).pillars and _game(seed, 5).vault_tiles
    )
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.pillars == game.pillars
    assert loaded.decor == game.decor
    assert loaded.vault_tiles == game.vault_tiles
    assert loaded.grid == game.grid
    # Older save without the additive fields loads with none.
    old = copy.deepcopy(data)
    for field in ("pillars", "decor", "vault_tiles"):
        del old[field]
    loaded_old = Game.from_save_data(old)
    assert loaded_old.pillars == set()
    assert loaded_old.decor == {}
    assert loaded_old.vault_tiles == set()


def test_corrupt_room_features_rejected():
    game = _game(4, 5)
    data = game.to_save_data()
    bad = copy.deepcopy(data)
    bad["decor"] = [[game.player.position[0], game.player.position[1], "lava"]]
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(data)
    bad["pillars"] = [list(game.player.position)]  # floor, not wall
    with pytest.raises(SaveError):
        Game.from_save_data(bad)
    bad = copy.deepcopy(data)
    bad["vault_tiles"] = "nope"
    with pytest.raises(SaveError):
        Game.from_save_data(bad)


def test_draw_all_modes_and_palettes():
    pygame.init()
    screen = pygame.display.set_mode((1056, 848))
    font = pygame.font.Font(None, 20)
    game = _game(0, 7)
    game.explored = {
        (x, y) for y in range(len(game.grid)) for x in range(len(game.grid[0]))
    }
    game.visible = set(game.explored)
    for renderer in ("sprites", "shapes"):
        for palette in ("default", "colorblind"):
            draw(screen, game, font, renderer=renderer, palette=palette)
    # Memory (explored, not visible) also draws.
    game.visible = {game.player.position}
    draw(screen, game, font)
