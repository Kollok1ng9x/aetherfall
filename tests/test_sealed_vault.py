"""Tests for the sealed vault: an optional elite-guarded chest room."""

import copy
import os
from collections import deque

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.leveling import (
    ARMOR_TIERS,
    CHEST_ARROWS,
    CHEST_CONSUMABLES,
    SPEAR_TIERS,
    WEAPON_TIERS,
)
from aetherfall.core.map_gen import FLOOR, WALL, generate_dungeon
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
)
from aetherfall.core.pathfinding import astar
from aetherfall.core.savegame import (
    SaveError,
    sealed_vault_from_dict,
    sealed_vault_to_dict,
)
from aetherfall.core.sealed_vault import (
    DEFAULT_SEALED_VAULT_SETTINGS,
    SealedVaultSettings,
    open_sealed_vault,
    place_sealed_vault,
    sealed_vault_settings_from_template,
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


ALWAYS = SealedVaultSettings(min_level=3, chance=1.0, guardian_min_tier=2)


def _core_vault(seed=7, level=4):
    grid, rooms = generate_dungeon(seed=seed)
    vault = place_sealed_vault(
        grid, rooms, seed=seed + 28, level=level, settings=ALWAYS
    )
    return grid, rooms, vault


def test_settings_from_template_defaults_and_clamps():
    assert sealed_vault_settings_from_template(None) == (
        DEFAULT_SEALED_VAULT_SETTINGS
    )
    assert sealed_vault_settings_from_template("junk") == (
        DEFAULT_SEALED_VAULT_SETTINGS
    )
    tuned = sealed_vault_settings_from_template(
        {"min_level": 5, "chance": 2.5, "guardian_min_tier": 3}
    )
    assert tuned.min_level == 5
    assert tuned.chance == 1.0  # clamped
    assert tuned.guardian_min_tier == 3
    bad = sealed_vault_settings_from_template(
        {"min_level": "deep", "chance": -1, "guardian_min_tier": 0}
    )
    assert bad.min_level == DEFAULT_SEALED_VAULT_SETTINGS.min_level
    assert bad.chance == 0.0
    assert bad.guardian_min_tier == 1  # floored, not the default


def test_core_placement_deterministic_sealed_and_never_gates_stairs():
    grid, rooms, vault = _core_vault()
    assert vault is not None
    # The seal holds: door is wall, chamber is floor, and nothing
    # in the chamber is reachable (or even pathable) while sealed.
    assert grid[vault.door[1]][vault.door[0]] == WALL
    assert all(grid[y][x] == FLOOR for x, y in vault.tiles)
    assert vault.chest in vault.tiles
    assert vault.guardian in vault.tiles
    assert vault.guardian != vault.chest
    spawn = rooms[0].center
    stairs = (rooms[-1].x + 1, rooms[-1].y + 1)
    seen = reachable(grid, spawn)
    assert stairs in seen
    assert not any(tile in seen for tile in vault.tiles)
    assert astar(grid, spawn, vault.chest) == []
    # The stairs are never inside the vault.
    assert stairs not in {vault.door, *vault.tiles}
    # Deterministic: same seed + level seals the identical vault.
    grid2, _rooms2, again = _core_vault()
    assert again is not None
    assert (again.door, again.tiles, again.chest, again.guardian) == (
        vault.door,
        vault.tiles,
        vault.chest,
        vault.guardian,
    )
    assert again.gear_key == vault.gear_key
    assert grid2 == grid
    # Breaking the seal opens the way in — and only then.
    assert open_sealed_vault(grid, vault)
    assert grid[vault.door[1]][vault.door[0]] == FLOOR
    assert vault.chest in reachable(grid, spawn)
    assert not open_sealed_vault(grid, vault)


def test_core_placement_gates():
    grid, rooms = generate_dungeon(seed=7)
    # Below min level: no vault even at 100% chance.
    assert (
        place_sealed_vault(
            grid, rooms, seed=35, level=2, settings=ALWAYS
        )
        is None
    )
    # Boss floors never seal one.
    assert (
        place_sealed_vault(
            grid, rooms, seed=35, level=5, settings=ALWAYS,
            boss_floor=True,
        )
        is None
    )
    # Zero chance never seals one.
    never = SealedVaultSettings(min_level=3, chance=0.0)
    assert (
        place_sealed_vault(grid, rooms, seed=35, level=4, settings=never)
        is None
    )
    # An occupied chamber block is never claimed.
    grid, rooms, vault = _core_vault()
    assert vault is not None
    blocked = {vault.door, *vault.tiles}
    for seed in range(35, 60):
        grid2, rooms2 = generate_dungeon(seed=7)
        other = place_sealed_vault(
            grid2, rooms2, seed=seed, level=4,
            settings=ALWAYS, occupied=blocked,
        )
        if other is not None:
            assert not ({other.door, *other.tiles} & blocked)


def test_core_loot_is_above_tier():
    above_tier = (
        set(WEAPON_TIERS[1:]) | set(ARMOR_TIERS[1:]) | set(SPEAR_TIERS[1:])
    )
    for level in range(3, 16):
        for seed in range(20):
            grid, rooms = generate_dungeon(seed=seed)
            vault = place_sealed_vault(
                grid, rooms, seed=seed + 28, level=level, settings=ALWAYS
            )
            if vault is None:
                continue
            # Tier band one boss early: never the weakest tier.
            assert vault.gear_key in above_tier
            assert vault.consumables == CHEST_CONSUMABLES
            assert vault.arrows == CHEST_ARROWS


def test_save_dict_round_trip_and_corruption():
    _, _, vault = _core_vault()
    assert vault is not None
    data = sealed_vault_to_dict(vault)
    loaded = sealed_vault_from_dict(copy.deepcopy(data), "sealed_vault")
    assert loaded == vault
    # Older/partial dicts load with the additive defaults.
    partial = copy.deepcopy(data)
    del partial["consumables"], partial["arrows"], partial["opened"]
    loaded = sealed_vault_from_dict(partial, "sealed_vault")
    assert loaded.consumables == CHEST_CONSUMABLES
    assert loaded.arrows == 0
    assert loaded.opened is False

    for mutate in (
        lambda d: d.update(chest=[0, 0]),  # chest outside chamber
        lambda d: d.update(guardian=d["chest"]),  # guardian on chest
        lambda d: d.update(chest_opened=True),  # opened behind seal
        lambda d: d.update(gear_key="excalibur"),  # unknown gear
        lambda d: d.update(tiles=d["tiles"][:5]),  # short chamber
        lambda d: d.update(consumables=["rock"]),  # unknown item
        lambda d: d.update(opened="yes"),  # wrong type
    ):
        corrupt = copy.deepcopy(data)
        mutate(corrupt)
        with pytest.raises(SaveError):
            sealed_vault_from_dict(corrupt, "sealed_vault")


def _game_with_vault(*, level=3, difficulty="normal"):
    """First deterministic seed whose floor seals a vault."""
    for seed in range(300):
        game = Game(seed=seed, difficulty=difficulty)
        game.level = level
        game._generate_level()
        if game.sealed_vault is not None:
            return game, game.sealed_vault
    raise AssertionError("no vault floor found")


def test_game_vault_deterministic_and_guardian_is_elite():
    for difficulty in ("normal", "hard"):
        game, vault = _game_with_vault(difficulty=difficulty)
        again = Game(seed=game.seed, difficulty=difficulty)
        again.level = game.level
        again._generate_level()
        assert again.sealed_vault is not None
        assert (
            again.sealed_vault.door,
            again.sealed_vault.chest,
            again.sealed_vault.guardian,
            again.sealed_vault.gear_key,
        ) == (vault.door, vault.chest, vault.guardian, vault.gear_key)
        # The guardian stands on its tile, elite, and never a boss.
        guardians = [
            e for e in game.enemies if e.position == vault.guardian
        ]
        assert len(guardians) == 1
        guardian = guardians[0]
        assert guardian.is_elite and not guardian.is_boss
        assert guardian.is_alive
        # Like every spawned elite, the guardian carries an affix
        # and a real uid (never the 0 default).
        assert guardian.elite_affix
        assert guardian.uid == len(game.enemies)
        # It is the only enemy inside the chamber.
        inside = [e for e in game.enemies if e.position in vault.tiles]
        assert inside == [guardian]
        # Sealed in: door is wall and the stairs stay reachable.
        assert game.grid[vault.door[1]][vault.door[0]] == WALL
        assert game.stairs not in {vault.door, *vault.tiles}
        assert game.stairs in reachable(game.grid, game.player.position)


def test_no_vault_on_level_1_or_boss_floors():
    for seed in range(30):
        game = Game(seed=seed)
        assert game.sealed_vault is None  # level 1
        game.level = 5  # boss floor
        game._generate_level()
        assert game.sealed_vault is None


def _walk_to(game, target):
    path = astar(game.grid, game.player.position, target)
    assert path, f"no path to {target}"
    for step in path[1:]:  # path includes the current tile first
        game.player_move(
            step[0] - game.player.position[0],
            step[1] - game.player.position[1],
        )
        assert game.player.position == step


def test_bump_breaks_seal_and_chest_claims_once():
    game, vault = _game_with_vault()
    game.enemies = []  # the guardian is verified in its own test
    game.player.position = vault.entry
    game._update_fov()
    turns = game.turn_count
    game.player_move(
        vault.door[0] - vault.entry[0], vault.door[1] - vault.entry[1]
    )
    assert vault.opened
    assert game.player.position == vault.door
    assert game.grid[vault.door[1]][vault.door[0]] == FLOOR
    assert game.turn_count > turns  # breaking the seal spends a turn
    assert any("seal" in line for line in game.log)

    _walk_to(game, vault.chest)
    assert vault.chest_opened
    for key in CHEST_CONSUMABLES:
        assert game.inventory.get(key, 0) >= 1
    assert game.inventory.get("arrows", 0) >= CHEST_ARROWS
    # The gear landed equipped or as a floor item on the chest tile.
    assert game.player.weapon_key == vault.gear_key or (
        game.player.armor_key == vault.gear_key
    ) or any(item.key == vault.gear_key for item in game.items)
    snapshot = dict(game.inventory)
    _walk_to(game, vault.guardian)  # step away...
    _walk_to(game, vault.chest)  # ...and back onto the chest
    assert dict(game.inventory) == snapshot  # never twice


def test_game_save_round_trip_old_and_corrupt():
    game, vault = _game_with_vault()
    data = game.to_save_data()
    assert data["sealed_vault"]["door"] == list(vault.door)
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.sealed_vault is not None
    assert loaded.sealed_vault.door == vault.door
    assert loaded.sealed_vault.chest == vault.chest
    assert loaded.sealed_vault.guardian == vault.guardian
    assert loaded.sealed_vault.gear_key == vault.gear_key
    guardian = next(
        e for e in loaded.enemies if e.position == vault.guardian
    )
    assert guardian.is_elite

    old = copy.deepcopy(data)
    del old["sealed_vault"]
    assert Game.from_save_data(old).sealed_vault is None

    for mutate in (
        # Door state disagrees with the grid (still sealed shut).
        lambda d: d["sealed_vault"].update(opened=True),
        # Chest moved onto the stairs tile.
        lambda d: d["sealed_vault"].update(chest=list(game.stairs)),
        # Chamber overlaps the stairs.
        lambda d: d["sealed_vault"]["tiles"].__setitem__(
            0, list(game.stairs)
        ),
    ):
        corrupt = copy.deepcopy(data)
        mutate(corrupt)
        with pytest.raises(SaveError):
            Game.from_save_data(corrupt)


def test_draw_both_renderers_all_palettes():
    game, vault = _game_with_vault()
    game.explored.add(vault.door)
    game.explored.update(vault.tiles)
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
    # Minimap: the sealed door marks like a locked door, and the
    # unopened chest marks once explored.
    markers = game.minimap_markers()
    assert (vault.door, True) in markers["doors"]
    assert markers["chest"] == vault.chest
