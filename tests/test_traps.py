"""Trap tiles (#18): placement, reveal/trigger, minimap, save/load."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import is_stunned
from aetherfall.core.traps import Trap, place_traps, reveal_adjacent_traps, trap_count
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    load_item_templates,
    load_trap_templates,
)
from aetherfall.sprites import (
    COLOR_MINIMAP_TRAP,
    COLOR_MINIMAP_TRAP_SPENT,
    MINIMAP_SCALE,
    draw_minimap,
    minimap_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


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


def spike(position=(6, 5), **kw):
    return Trap(key="spike_trap", name="Spike Trap", position=position,
                damage=6, glyph="^", **kw)


def snare(position=(6, 5), **kw):
    return Trap(key="snare_trap", name="Snare Trap", position=position,
                status_key="stun", glyph="o", **kw)


# -- placement -----------------------------------------------------------


@pytest.mark.parametrize("seed", [1, 7, 42, 1234])
@pytest.mark.parametrize("level", [1, 2, 5, 10])
def test_placement_is_deterministic_and_avoids_spawns(seed, level):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    again = Game(seed=seed)
    again.level = level
    again._generate_level()
    assert [(t.key, t.position) for t in game.traps] == [
        (t.key, t.position) for t in again.traps
    ]
    assert len(game.traps) == trap_count(level)
    occupied = {game.player.position, game.stairs}
    occupied.update(e.position for e in game.enemies)
    occupied.update(i.position for i in game.items)
    spawn_room = game.rooms[0]
    for trap in game.traps:
        assert trap.position not in occupied
        assert game.grid[trap.position[1]][trap.position[0]] == FLOOR
        assert not (
            spawn_room.x <= trap.position[0] < spawn_room.x + spawn_room.width
            and spawn_room.y <= trap.position[1] < spawn_room.y + spawn_room.height
        )
        assert not trap.revealed and not trap.triggered
    for first in game.traps:
        for second in game.traps:
            if first is not second:
                assert max(
                    abs(first.position[0] - second.position[0]),
                    abs(first.position[1] - second.position[1]),
                ) > 1


def test_both_trap_types_appear_on_floor_one():
    game = Game(seed=42)
    assert {t.key for t in game.traps} == {"spike_trap", "snare_trap"}
    templates = load_trap_templates()
    assert templates["spike_trap"]["damage"] > 0
    assert templates["snare_trap"]["status_on_hit"] == "stun"


def test_place_traps_edge_cases():
    grid = [[FLOOR] * 10 for _ in range(10)]
    room = Room(x=1, y=1, width=8, height=8)
    templates = load_trap_templates()
    assert place_traps(grid, [room], templates, seed=1, level=1,
                       occupied=set()) == []
    assert place_traps(grid, [room, room], {}, seed=1, level=1,
                       occupied=set()) == []
    # Every candidate occupied: no traps, no crash.
    occupied = {(x, y) for x in range(10) for y in range(10)}
    assert place_traps(grid, [room, room], templates, seed=1, level=1,
                       occupied=occupied) == []


# -- reveal and trigger ----------------------------------------------------


def test_spike_trap_flat_damage_triggers_once():
    game = open_game()
    game.player.armor_bonus = 3  # armor does not reduce trap damage
    trap = spike()
    game.traps = [trap]
    game.player_move(1, 0)
    assert game.player.hp == 34
    assert trap.revealed and trap.triggered
    assert any("Spike Trap" in message for message in game.log)
    game.player_move(-1, 0)
    game.player_move(1, 0)  # spent: safe to stand on again
    assert game.player.hp == 34


def test_snare_trap_stuns_and_costs_next_action():
    game = open_game()
    game.traps = [snare()]
    game.player_move(1, 0)
    assert game.player.hp == 40
    assert is_stunned(game.player)
    assert any("Snare Trap" in message for message in game.log)
    position = game.player.position
    game.player_move(1, 0)  # lost to stun
    assert game.player.position == position
    assert not is_stunned(game.player)
    game.player_move(1, 0)  # free again
    assert game.player.position == (position[0] + 1, position[1])


def test_snare_shaken_off_by_stun_immunity_but_spent():
    game = open_game()
    game.player.stun_immunity = 1
    trap = snare()
    game.traps = [trap]
    game.player_move(1, 0)
    assert not is_stunned(game.player)
    assert trap.triggered
    assert any("shakes off" in message for message in game.log)


def test_spotted_adjacent_then_revealed_trap_still_triggers():
    game = open_game()
    trap = spike(position=(7, 5))
    game.traps = [trap]
    game.player_move(1, 0)  # now adjacent: spotted, not sprung
    assert trap.revealed and not trap.triggered
    assert game.player.hp == 40
    assert any("spot a Spike Trap" in message for message in game.log)
    game.player_move(1, 0)  # stepping on a known trap still springs it
    assert trap.triggered
    assert game.player.hp == 34


def test_reveal_requires_visible_tile():
    trap = spike(position=(6, 6))  # diagonal neighbor
    spotted = reveal_adjacent_traps([trap], (5, 5), visible={(5, 5)})
    assert spotted == [] and not trap.revealed  # not through the wall
    spotted = reveal_adjacent_traps([trap], (5, 5), visible={(5, 5), (6, 6)})
    assert spotted == [trap] and trap.revealed
    # Far traps are never spotted.
    far = spike(position=(9, 5))
    assert reveal_adjacent_traps([far], (5, 5), visible={(9, 5)}) == []


def test_lethal_trap_ends_run_without_enemy_turn_or_pickup():
    game = open_game()
    game.player.hp = 5
    game.traps = [spike()]
    enemy = Fighter(name="Goblin", hp=10, max_hp=10, attack=5, defense=0,
                    speed=10, position=(6, 6))
    game.enemies = [enemy]
    game.items = [item_from_template(
        "health_potion", load_item_templates()["health_potion"], (6, 5)
    )]
    potions = game.potion_count()
    turns = game.turn_count
    game.player_move(1, 0)
    assert not game.player.is_alive
    assert game.turn_count == turns + 1
    assert enemy.position == (6, 6)  # enemies got no free turn
    assert game.potion_count() == potions  # no pickup on the way down
    assert "Run summary" in game.log[-2]
    assert game.log[-1] == game.share_summary_line()


# -- minimap and drawing ---------------------------------------------------


def test_minimap_marks_only_revealed_explored_traps():
    game = open_game()
    hidden, live, spent, unseen = (
        spike(position=(7, 5)),
        spike(position=(8, 5), revealed=True),
        snare(position=(9, 5), revealed=True, triggered=True),
        spike(position=(15, 5), revealed=True),
    )
    game.traps = [hidden, live, spent, unseen]
    game.explored.update({hidden.position, live.position, spent.position})
    markers = game.minimap_markers()
    assert markers["traps"] == [
        (live.position, False),
        (spent.position, True),
    ]


def minimap_pixel(screen, position):
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    x = rect[0] + 4 + position[0] * MINIMAP_SCALE + MINIMAP_SCALE // 2
    y = rect[1] + 18 + position[1] * MINIMAP_SCALE + MINIMAP_SCALE // 2
    return screen.get_at((x, y))[:3]


def test_minimap_trap_markers_render():
    game = Game(seed=42)
    live, spent = game.traps[0], game.traps[1]
    live.revealed = True
    spent.revealed = True
    spent.triggered = True
    game.explored.update({live.position, spent.position})
    font = pygame.font.SysFont(None, 20)
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    draw_minimap(
        screen, game.grid, game.minimap_markers(), font,
        rect=minimap_rect(GRID_WIDTH, GRID_HEIGHT,
                          GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE),
        mode="sprites",
    )
    assert minimap_pixel(screen, live.position) == COLOR_MINIMAP_TRAP
    assert minimap_pixel(screen, spent.position) == COLOR_MINIMAP_TRAP_SPENT


def test_hidden_trap_draws_nothing_revealed_trap_draws():
    font = pygame.font.SysFont(None, 20)
    size = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    game = Game(seed=42)
    trap = game.traps[0]
    game.explored.add(trap.position)
    game.visible.add(trap.position)
    hidden_screen = pygame.Surface(size)
    draw(hidden_screen, game, font, renderer="sprites")
    traps = game.traps
    game.traps = []
    bare_screen = pygame.Surface(size)
    draw(bare_screen, game, font, renderer="sprites")
    assert pygame.image.tobytes(hidden_screen, "RGB") == pygame.image.tobytes(
        bare_screen, "RGB"
    )  # hidden traps leak nothing
    game.traps = traps
    trap.revealed = True
    for mode in ("sprites", "shapes"):
        revealed_screen = pygame.Surface(size)
        draw(revealed_screen, game, font, renderer=mode)
        assert pygame.image.tobytes(
            revealed_screen, "RGB"
        ) != pygame.image.tobytes(bare_screen, "RGB")


# -- save / load -----------------------------------------------------------


def test_save_load_preserves_traps():
    game = Game(seed=42)
    game.traps[0].revealed = True
    game.traps[1].revealed = True
    game.traps[1].triggered = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.traps == game.traps


def test_old_save_without_traps_loads_with_none():
    game = Game(seed=42)
    data = copy.deepcopy(game.to_save_data())
    data.pop("traps")
    data.pop("new_record_note", None)
    loaded = Game.from_save_data(data)
    assert loaded.traps == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data["traps"][0].update(position=list(data["stairs"])),
        lambda data: data["traps"][1].update(
            position=list(data["traps"][0]["position"])
        ),
        lambda data: data["traps"][0].update(position=[999, 999]),
        lambda data: data["traps"][0].update(position=[0, 0]),  # wall
        lambda data: data["traps"][0].update(glyph="^^"),
        lambda data: data["traps"][0].update(status_key=7),
        lambda data: data["traps"][0].update(revealed="yes"),
        lambda data: data.update(traps={}),
    ],
)
def test_invalid_trap_saves_are_rejected(mutate):
    data = copy.deepcopy(Game(seed=42).to_save_data())
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
