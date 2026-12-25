"""Tests for secret rooms: fake walls, caches, and mimics."""

import copy
import os
from collections import deque

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.map_gen import FLOOR, WALL, generate_dungeon
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    fighter_color,
    semantic_color,
)
from aetherfall.core.pathfinding import astar
from aetherfall.core.savegame import SaveError
from aetherfall.core.secret_rooms import (
    cache_loot_keys,
    place_secret_room,
    secret_candidates,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def reachable(grid, start):
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for neighbor in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            nx, ny = neighbor
            if (
                neighbor not in seen
                and 0 <= ny < len(grid)
                and 0 <= nx < len(grid[ny])
                and grid[ny][nx] == FLOOR
            ):
                seen.add(neighbor)
                queue.append(neighbor)
    return seen


def _game_with_secret(*, mimic=None, level=3):
    """First deterministic seed whose floor hides the wanted chest."""
    for seed in range(200):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        if game.secrets and (mimic is None or game.secrets[0].mimic is mimic):
            game.enemies = []
            return game, game.secrets[0]
    raise AssertionError("no secret floor found")


def _stand_at_entry(game, secret):
    game.player.position = secret.entry
    game._update_fov()
    return (
        secret.door[0] - secret.entry[0],
        secret.door[1] - secret.entry[1],
    )


def test_placement_deterministic_sealed_and_never_gates_stairs():
    found = 0
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        assert len(game.secrets) <= 1
        if not game.secrets:
            continue
        found += 1
        secret = game.secrets[0]
        assert game.grid[secret.door[1]][secret.door[0]] == WALL
        assert all(game.grid[y][x] == FLOOR for x, y in secret.tiles)
        assert secret.chest in secret.tiles
        seen = reachable(game.grid, game.player.position)
        assert game.stairs in seen
        assert not any(tile in seen for tile in secret.tiles)
        assert astar(game.grid, game.player.position, secret.chest) == []
        # Chamber claims nothing another system owns.
        claimed = {game.stairs, game.player.position}
        claimed.update(e.position for e in game.enemies)
        claimed.update(i.position for i in game.items)
        claimed.update(t.position for t in game.traps)
        claimed.update(s.position for s in game.shrines)
        claimed.update(game.pillars)
        claimed.update(game.decor)
        claimed.update(game.vault_tiles)
        for door in game.doors:
            claimed.add(door.position)
            claimed.add(door.alcove)
        assert not ({secret.door, *secret.tiles} & claimed)
        again = Game(seed=seed)
        again.level = 3
        again._generate_level()
        assert again.secrets[0].door == secret.door
        assert again.secrets[0].mimic is secret.mimic
    assert found >= 10  # the feature actually shows up


def test_no_secret_on_level_1_or_tutorial():
    for seed in range(20):
        assert Game(seed=seed).secrets == []
    grid, rooms = generate_dungeon(seed=7)
    assert secret_candidates(grid, rooms)
    assert place_secret_room(grid, rooms, seed=1, level=1) is None


def test_unrevealed_secret_leaks_nothing():
    game, secret = _game_with_secret()
    step = _stand_at_entry(game, secret)
    assert step  # hero beside the fake wall
    assert secret.door in game.visible  # an ordinary wall tile
    assert not any(tile in game.visible for tile in secret.tiles)
    assert not any(tile in game.explored for tile in secret.tiles)
    game.explored.add(secret.door)
    assert game.minimap_markers()["secrets"] == []


def test_bump_opens_fake_wall_and_spends_turn():
    game, secret = _game_with_secret()
    step = _stand_at_entry(game, secret)
    turns = game.turn_count
    game.player_move(*step)
    assert secret.revealed and secret.opened
    assert game.grid[secret.door[1]][secret.door[0]] == FLOOR
    assert game.player.position == secret.door
    assert game.turn_count == turns + 1
    assert any("secret room" in message for message in game.log)
    assert game.minimap_markers()["secrets"] == [(secret.door, True)]


def test_inspect_beside_wall_reveals_for_free():
    game, secret = _game_with_secret()
    step = _stand_at_entry(game, secret)
    turns = game.turn_count
    game.toggle_overlay("inspect")
    assert secret.revealed and not secret.opened
    assert game.turn_count == turns
    assert game.minimap_markers()["secrets"] == [(secret.door, False)]
    game.close_overlay()
    game.player_move(*step)
    assert secret.opened
    assert game.player.position == secret.door


def test_draft_hint_once_when_stepping_beside():
    game, secret = _game_with_secret()
    # Stand one tile further out, then step onto the entry tile.
    step = _stand_at_entry(game, secret)
    behind = (secret.entry[0] - step[0], secret.entry[1] - step[1])
    if game.grid[behind[1]][behind[0]] != FLOOR:
        pytest.skip("entry has no tile behind it on this seed")
    game.player.position = behind
    game.player_move(*step)
    assert secret.hinted
    assert sum("cold draft" in m for m in game.log) == 1
    game.player_move(-step[0], -step[1])
    game.player_move(*step)
    assert sum("cold draft" in m for m in game.log) == 1


def _open_and_reach_chest(game, secret):
    step = _stand_at_entry(game, secret)
    game.player_move(*step)  # through the fake wall
    # Chamber centre row: door -> inner centre -> chest.
    game.player_move(*step)
    assert game.player.position != secret.chest
    return step


def test_cache_spills_loot_exactly_once():
    game, secret = _game_with_secret(mimic=False)
    step = _open_and_reach_chest(game, secret)
    turns = game.turn_count
    game.player_move(*step)  # bump the chest
    assert secret.chest_opened
    assert game.player.position != secret.chest
    assert game.turn_count == turns + 1
    loot = [i for i in game.items if i.position == secret.chest]
    assert sorted(i.key for i in loot) == sorted(cache_loot_keys(game.level))
    assert any("treasure cache" in m for m in game.log)
    # Stepping in claims it; re-bumping never refills it.
    game.player_move(*step)
    assert game.player.position == secret.chest
    assert not any(i.position == secret.chest for i in game.items)
    game.player_move(-step[0], -step[1])
    game.player_move(*step)
    assert not any(i.position == secret.chest for i in game.items)


def test_mimic_wakes_fights_and_drops_loot_once():
    game, secret = _game_with_secret(mimic=True)
    step = _open_and_reach_chest(game, secret)
    hp_before = game.player.hp
    game.player_move(*step)  # bump: it wakes and gets its turn
    assert secret.chest_opened
    mimics = [e for e in game.enemies if e.key == "mimic"]
    assert len(mimics) == 1
    mimic = mimics[0]
    assert mimic.position == secret.chest
    assert mimic.is_alive and not mimic.is_elite and not mimic.is_boss
    assert any("mimic" in m for m in game.log)
    assert game.player.hp <= hp_before  # adjacent bite may land
    # Kill it: the guarded loot drops exactly once.
    mimic.hp = 1
    game.player.attack = 50
    game.player_move(*step)
    assert not mimic.is_alive
    drops = [i for i in game.items if i.position == secret.chest]
    assert [i.key for i in drops] == [cache_loot_keys(game.level)[0]]
    game._record_kills()
    drops = [i for i in game.items if i.position == secret.chest]
    assert len(drops) == 1


def test_blink_and_teleport_never_land_in_secret():
    game, secret = _game_with_secret()
    blocked = set(game._secret_blocked_tiles(chamber=True))
    assert secret.chest in blocked
    assert set(secret.tiles) <= blocked
    secret.opened = True
    secret.revealed = True
    blocked = set(game._secret_blocked_tiles(chamber=True))
    assert blocked == {secret.chest}


def test_save_round_trip_old_and_corrupt():
    game, secret = _game_with_secret(mimic=True)
    step = _open_and_reach_chest(game, secret)
    game.player_move(*step)  # wake the mimic
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert len(loaded.secrets) == 1
    loaded_secret = loaded.secrets[0]
    assert loaded_secret.door == secret.door
    assert loaded_secret.mimic and loaded_secret.chest_opened
    assert loaded_secret.opened and loaded_secret.revealed
    assert [e.key for e in loaded.enemies].count("mimic") == 1

    old = copy.deepcopy(data)
    del old["secrets"]
    assert Game.from_save_data(old).secrets == []

    for mutate in (
        lambda d: d["secrets"][0].update(opened=False),
        lambda d: d["secrets"][0].update(chest=[0, 0]),
        lambda d: d["secrets"][0].update(tiles=d["secrets"][0]["tiles"][:5]),
        lambda d: d["secrets"][0].update(mimic="yes"),
        lambda d: d.update(secrets="nope"),
    ):
        corrupt = copy.deepcopy(data)
        mutate(corrupt)
        with pytest.raises(SaveError):
            Game.from_save_data(corrupt)


def test_draw_both_renderers_all_palettes():
    game, secret = _game_with_secret(mimic=True)
    step = _open_and_reach_chest(game, secret)
    game.player_move(*step)  # mimic awake and visible
    game._update_fov()
    font = pygame.font.Font(None, 20)
    for mode in ("sprites", "shapes"):
        for palette in (
            PALETTE_DEFAULT,
            PALETTE_COLORBLIND,
            PALETTE_HIGH_CONTRAST,
        ):
            screen = pygame.Surface(
                (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
            )
            draw(screen, game, font, renderer=mode, palette=palette)
            # Semantic colors resolve in every palette.
            assert semantic_color(palette, "secret_door")
            assert semantic_color(palette, "chest")
            assert semantic_color(palette, "minimap_secret")
    mimic = next(e for e in game.enemies if e.key == "mimic")
    for palette in (PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST):
        assert fighter_color(
            palette, key=mimic.key, default_color=mimic.color
        ) != mimic.color


def test_help_and_opening_mention_secret_rooms():
    game = Game(seed=42)
    assert any("secret caches" in line for line in game.help_lines())
    assert any("mimics" in line for line in game._opening_log())
