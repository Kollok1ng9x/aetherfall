"""Healing shrine (#27): placement, use, rendering, minimap, saves."""

import copy
import os
import random
from collections import deque

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.blink import blink_destinations
from aetherfall.core.combat import Fighter
from aetherfall.core.items import item_from_template
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    semantic_color,
    shrine_color,
    trap_color,
)
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import (
    Shrine,
    ShrineSettings,
    place_shrine,
    shrine_healing,
    shrine_settings_from_template,
    use_shrine,
)
from aetherfall.core.status import apply_status, get_status, is_stunned
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    load_enemy_templates,
    load_item_templates,
    load_shrine_settings,
    load_shrine_templates,
    load_trap_templates,
    status_template,
)
from aetherfall.sprites import (
    COLOR_MINIMAP_SHRINE,
    COLOR_MINIMAP_SHRINE_SPENT,
    MINIMAP_SCALE,
    draw_minimap,
    draw_shrine,
    minimap_rect,
)

BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


class FakeSounds:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


def open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def shrine(position=(6, 5), **kw):
    return Shrine(
        key="healing_shrine", name="Healing Shrine", position=position, **kw
    )


def enemy(position, **kw):
    values = {
        "name": "Goblin Skirmisher", "hp": 10, "max_hp": 10, "attack": 5,
        "defense": 0, "speed": 12, "position": position,
        "key": "goblin_skirmisher",
    }
    values.update(kw)
    return Fighter(**values)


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


def in_room(position, room):
    return (
        room.x <= position[0] < room.x + room.width
        and room.y <= position[1] < room.y + room.height
    )


# -- data and core rules ---------------------------------------------------


def test_shrine_data_and_settings_are_data_driven():
    templates = load_shrine_templates()
    entry = templates["healing_shrine"]
    assert entry["name"] == "Healing Shrine"
    assert entry["heal_fraction"] == 0.4
    assert entry["min_level"] == 2
    assert entry["chance"] == 0.5
    settings = load_shrine_settings()
    assert settings.heal_fraction == 0.4
    assert settings.min_level == 2
    assert settings.chance == 0.5
    assert settings.glyph == "&"
    # The glyph collides with nothing else on the board: item kinds,
    # traps, the locked door, stairs, hero, or any enemy initial.
    used = set(sprites._ITEM_GLYPHS.values())
    used.update(t["glyph"] for t in load_trap_templates().values())
    used.update({"+", ">", "H"})
    used.update(
        t["name"][:1].upper() for t in load_enemy_templates().values()
    )
    assert settings.glyph not in used


def test_shrine_settings_validation_clamps_and_falls_back():
    settings = shrine_settings_from_template(
        "healing_shrine",
        {
            "name": "", "heal_fraction": 9, "min_level": 0,
            "chance": -1, "glyph": "&&", "color": [1, 2],
        },
    )
    assert settings.name == "Healing Shrine"
    assert settings.heal_fraction == 1.0
    assert settings.min_level == 1
    assert settings.chance == 0.0
    assert settings.glyph == "&"
    assert settings.color == (95, 235, 170)
    broken = shrine_settings_from_template(
        "healing_shrine",
        {"heal_fraction": "lots", "chance": True, "min_level": "deep"},
    )
    assert broken.heal_fraction == 0.4
    assert broken.chance == 0.5
    assert broken.min_level == 2
    assert shrine_settings_from_template("healing_shrine", None).chance == 0.5


def test_core_healing_caps_rounds_and_is_once_only():
    altar = shrine()
    hero = Fighter(
        name="Hero", hp=20, max_hp=40, attack=8, defense=2, speed=10
    )
    assert shrine_healing(altar, hero.hp, hero.max_hp) == 16  # 40% of 40
    assert use_shrine(altar, hero) == 16
    assert hero.hp == 36 and altar.spent
    hero.hp = 10
    assert use_shrine(altar, hero) == 0  # once only
    assert hero.hp == 10

    capped = shrine()
    hero.hp = 35
    assert use_shrine(capped, hero) == 5  # capped at max HP
    assert hero.hp == 40 and capped.spent

    full = shrine()
    assert use_shrine(full, hero) == 0  # full HP never wastes it
    assert not full.spent
    hero.hp = 0
    assert use_shrine(full, hero) == 0  # nor does a dead hero
    assert not full.spent
    # Rounding: 40% of 33 max HP is 13.
    assert shrine_healing(shrine(), 1, 33) == 13


def test_place_shrine_edge_cases():
    grid = [[FLOOR] * 12 for _ in range(12)]
    rooms = [
        Room(x=1, y=1, width=4, height=4),
        Room(x=6, y=1, width=4, height=4),
        Room(x=6, y=7, width=4, height=4),
    ]
    settings = ShrineSettings(chance=1.0)
    assert place_shrine(
        grid, rooms, settings, seed=1, level=1, occupied=set()
    ) is None  # below min_level
    assert place_shrine(
        grid, rooms, ShrineSettings(chance=0.0), seed=1, level=2,
        occupied=set(),
    ) is None  # roll always fails
    assert place_shrine(
        grid, rooms[:1], settings, seed=1, level=2, occupied=set()
    ) is None  # no room beyond spawn
    occupied = {(x, y) for x in range(12) for y in range(12)}
    assert place_shrine(
        grid, rooms, settings, seed=1, level=2, occupied=occupied
    ) is None  # every candidate claimed
    # Boss floors exclude the last (stairs/boss) room.
    for seed in range(20):
        placed = place_shrine(
            grid, rooms, settings, seed=seed, level=5, occupied=set(),
            boss_floor=True,
        )
        assert placed is not None
        assert in_room(placed.position, rooms[1])
    # Deterministic for a seed.
    first = place_shrine(grid, rooms, settings, seed=7, level=2, occupied=set())
    again = place_shrine(grid, rooms, settings, seed=7, level=2, occupied=set())
    assert first == again


# -- placement in real floors ----------------------------------------------


@pytest.mark.parametrize("difficulty", ["story", "normal", "hard"])
@pytest.mark.parametrize("level", [2, 3, 5, 10])
def test_placement_exclusions_reachability_and_determinism(
    difficulty, level
):
    for seed in range(20):
        game = Game(seed=seed, difficulty=difficulty)
        game.level = level
        game._generate_level()
        # At most one shrine of each kind (healing, ward, forge).
        assert len(game.shrines) <= 3
        assert len({s.effect for s in game.shrines}) == len(game.shrines)
        # Same seed + difficulty + level reproduces the same shrines.
        again = Game(seed=seed, difficulty=difficulty)
        again.level = level
        again._generate_level()
        assert [(s.key, s.position) for s in again.shrines] == [
            (s.key, s.position) for s in game.shrines
        ]
        for altar in game.shrines:
            assert not altar.spent
            assert game.grid[altar.position[1]][altar.position[0]] == FLOOR
            # Never replaces stairs, spawn, enemies (boss included),
            # items (guaranteed included), traps, door/alcove, or
            # the other shrine.
            occupied = {game.player.position, game.stairs}
            occupied.update(e.position for e in game.enemies)
            occupied.update(i.position for i in game.items)
            occupied.update(t.position for t in game.traps)
            occupied.update(d.position for d in game.doors)
            occupied.update(d.alcove for d in game.doors)
            occupied.update(
                s.position for s in game.shrines if s is not altar
            )
            assert altar.position not in occupied
            # Beyond the spawn room; on boss floors also outside the
            # stairs/boss room, so the boon precedes the arena.
            assert not in_room(altar.position, game.rooms[0])
            if level % 5 == 0:
                assert game.living_boss() is not None
                assert not in_room(altar.position, game.rooms[-1])
            # Reachable on foot without a key (locked alcove sealed).
            seen = reachable(game.grid, game.player.position)
            assert altar.position in seen
            for door in game.doors:
                assert door.alcove not in seen


def test_no_shrine_on_level_one_and_some_floors_from_level_two():
    for seed in range(30):
        assert Game(seed=seed).shrines == []
    present = 0
    ward_present = 0
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 2
        game._generate_level()
        present += any(s.effect == "heal" for s in game.shrines)
        ward_present += any(s.effect == "ward" for s in game.shrines)
    # Healing 50% / ward 35%: some floors, not every floor.
    assert 70 <= present <= 130
    assert 40 <= ward_present <= 100


def _floor_snapshot(game):
    return (
        [row[:] for row in game.grid],
        [(r.x, r.y, r.width, r.height) for r in game.rooms],
        game.player.position,
        game.stairs,
        [
            (e.key, e.position, e.hp, e.max_hp, e.is_elite, e.is_boss)
            for e in game.enemies
        ],
        [(i.key, i.position) for i in game.items],
        [(t.key, t.position) for t in game.traps],
        [(d.position, d.alcove, d.locked) for d in game.doors],
    )


def test_shrine_placement_never_changes_a_seeds_floor(monkeypatch):
    # Shrines place last on an unclaimed tile with their own RNG
    # stream, so layout/spawns/items/traps/doors/elites for a seed
    # are exactly what they were before shrines existed.
    for seed in (1, 7, 42, 1234):
        for level in (2, 5, 6):
            with_shrine = Game(seed=seed)
            with_shrine.level = level
            with_shrine._generate_level()
            monkeypatch.setattr(Game, "_spawn_shrine", lambda self: None)
            monkeypatch.setattr(
                Game, "_spawn_ward_shrine", lambda self, healing=None: None
            )
            monkeypatch.setattr(
                Game,
                "_spawn_forge_shrine",
                lambda self, healing=None, ward=None: None,
            )
            without = Game(seed=seed)
            without.level = level
            without._generate_level()
            monkeypatch.undo()
            assert without.shrines == []
            assert _floor_snapshot(without) == _floor_snapshot(with_shrine)
            # The later kinds alone also shift nothing, including
            # the healing shrine's tile.
            monkeypatch.setattr(
                Game, "_spawn_ward_shrine", lambda self, healing=None: None
            )
            monkeypatch.setattr(
                Game,
                "_spawn_forge_shrine",
                lambda self, healing=None, ward=None: None,
            )
            healing_only = Game(seed=seed)
            healing_only.level = level
            healing_only._generate_level()
            monkeypatch.undo()
            assert _floor_snapshot(healing_only) == _floor_snapshot(
                with_shrine
            )
            assert [
                (s.key, s.position)
                for s in healing_only.shrines
                if s.effect == "heal"
            ] == [
                (s.key, s.position)
                for s in with_shrine.shrines
                if s.effect == "heal"
            ]


# -- stepping onto a shrine --------------------------------------------------


def test_stepping_on_shrine_heals_once_costs_turn_enemies_act():
    game = open_game()
    game.player.hp = 20
    altar = shrine()
    game.shrines = [altar]
    game.enemies = [enemy((7, 5))]  # adjacent to the shrine tile
    game.sounds = FakeSounds()
    turns = game.turn_count
    game.player_move(1, 0)
    assert game.player.position == (6, 5)
    assert altar.spent
    # Healed 16 (20 -> 36), then the enemy acted: 5 attack - 2 defense.
    assert game.player.hp == 33
    assert game.turn_count == turns + 1
    assert any("restores 16 HP" in m for m in game.log)
    assert "shrine" in game.sounds.played


def test_shrine_heal_caps_and_does_not_cure_poison():
    game = open_game()
    game.player.hp = 35
    apply_status(game.player, status_template("poison"))
    altar = shrine()
    game.shrines = [altar]
    game.player_move(1, 0)
    # Capped heal 35 -> 40, then the poison tick lands: 39, still poisoned.
    assert any("restores 5 HP" in m for m in game.log)
    assert game.player.hp == 39
    assert get_status(game.player, "poison") is not None
    assert altar.spent


def test_full_hp_step_does_not_spend_and_waiting_does_not_use():
    game = open_game()
    altar = shrine()
    game.shrines = [altar]
    turns = game.turn_count
    game.player_move(1, 0)  # full HP: hint, shrine stays ready
    assert game.player.hp == 40 and not altar.spent
    assert game.turn_count == turns + 1  # the move itself is the turn
    assert any("already at full health" in m for m in game.log)
    assert any("stays ready" in m for m in game.log)
    # Standing on it and waiting (now hurt) does not use it either;
    # only stepping onto it does.
    game.player.hp = 20
    game.wait()
    assert game.player.hp == 20 and not altar.spent
    game.player_move(-1, 0)
    game.player_move(1, 0)  # step back on, hurt: now it heals
    assert game.player.hp == 36 and altar.spent


def test_spent_shrine_is_ordinary_floor_no_extra_turn():
    game = open_game()
    game.player.hp = 20
    altar = shrine()
    game.shrines = [altar]
    game.player_move(1, 0)
    assert game.player.hp == 36 and altar.spent
    game.player.hp = 20  # hurt again: a spent shrine heals no more
    game.player_move(-1, 0)
    turns = game.turn_count
    game.player_move(1, 0)  # crossing it costs only the normal move
    assert game.player.position == (6, 5)
    assert game.player.hp == 20
    assert game.turn_count == turns + 1
    assert any("spent and quiet" in m for m in game.log)


def test_stunned_and_frozen_hero_cannot_use_shrine_until_recovered():
    game = open_game()
    game.player.hp = 20
    altar = shrine()
    game.shrines = [altar]
    apply_status(game.player, status_template("stun"))
    turns = game.turn_count
    game.player_move(1, 0)  # lost to stun: no move, no heal, no spend
    assert game.player.position == (5, 5)
    assert game.player.hp == 20 and not altar.spent
    assert game.turn_count == turns + 1
    assert not is_stunned(game.player)
    game.player_move(1, 0)  # recovered: the shrine works
    assert game.player.hp == 36 and altar.spent

    game = open_game()
    game.player.hp = 20
    altar = shrine()
    game.shrines = [altar]
    apply_status(game.player, status_template("frozen"))
    game.player_move(1, 0)  # frozen: first action lost
    assert game.player.position == (5, 5) and not altar.spent
    assert get_status(game.player, "frozen").turns_remaining == 1
    game.player_move(1, 0)  # frozen: second action lost, then steadied
    assert game.player.position == (5, 5) and not altar.spent
    assert get_status(game.player, "frozen") is None
    game.player_move(1, 0)
    assert game.player.hp == 36 and altar.spent


def test_enemies_path_over_shrine_without_using_it():
    game = open_game()
    altar = shrine()
    game.shrines = [altar]
    foe = enemy((7, 5), hp=5, max_hp=10)
    game.enemies = [foe]
    game.wait()  # the enemy paths onto the shrine tile toward the hero
    assert foe.position == (6, 5)
    assert foe.hp == 5  # never healed by it
    assert not altar.spent
    # Bumping the enemy standing on the shrine attacks; it does not
    # heal or spend the shrine even while the hero is hurt.
    game.player.hp = 20
    game.player_move(1, 0)
    assert game.player.position == (5, 5)
    assert not foe.is_alive or foe.hp < 5
    assert not altar.spent
    assert game.player.hp <= 20


# -- blink, minimap, HUD -----------------------------------------------------


def test_blink_never_lands_on_a_shrine():
    grid = [[FLOOR] * 6 for _ in range(6)]
    visible = {(x, y) for x in range(6) for y in range(6)}
    destinations = blink_destinations(
        grid, visible, hero_position=(2, 2), stairs=(5, 5),
        shrine_positions=[(3, 2), (4, 4)],
    )
    assert (3, 2) not in destinations and (4, 4) not in destinations

    game = open_game()
    game.player.hp = 20
    altar = shrine()
    game.shrines = [altar]
    game.inventory["blink_scroll"] = 30
    for attempt in range(20):
        assert game.use_blink_scroll(random.Random(attempt)) is True
        assert game.player.position != altar.position
    assert not altar.spent  # a blink never spends it by accident
    assert game.player.hp == 20


def test_minimap_and_hud_only_once_explored_ready_vs_spent():
    game = open_game()
    altar = shrine(position=(15, 5))
    game.shrines = [altar]
    game.explored = {game.player.position}
    assert game.minimap_markers()["shrines"] == []
    assert not any("SHRINE" in line for line in game.hud_lines())
    game.explored.add(altar.position)
    assert game.minimap_markers()["shrines"] == [(altar.position, False)]
    assert any("SHRINE & READY" in line for line in game.hud_lines())
    altar.spent = True
    assert game.minimap_markers()["shrines"] == [(altar.position, True)]
    assert any("SHRINE & SPENT" in line for line in game.hud_lines())


def _minimap_pixel(screen, position):
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    x = rect[0] + 4 + position[0] * MINIMAP_SCALE + MINIMAP_SCALE // 2
    y = rect[1] + 18 + position[1] * MINIMAP_SCALE + MINIMAP_SCALE // 2
    return screen.get_at((x, y))[:3]


def test_minimap_shrine_marker_renders_ready_and_spent():
    game = Game(seed=1)
    game.level = 2
    game._generate_level()
    assert game.shrines  # seed 1, level 2 has a shrine
    altar = game.shrines[0]
    game.explored.add(altar.position)
    font = pygame.font.SysFont(None, 20)
    size = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    for spent, expected in (
        (False, COLOR_MINIMAP_SHRINE),
        (True, COLOR_MINIMAP_SHRINE_SPENT),
    ):
        altar.spent = spent
        screen = pygame.Surface(size)
        draw_minimap(
            screen, game.grid, game.minimap_markers(), font,
            rect=rect, mode="sprites",
        )
        # The triangle marker's center column carries its color.
        cx = rect[0] + 4 + altar.position[0] * MINIMAP_SCALE + 1
        cy = rect[1] + 18 + altar.position[1] * MINIMAP_SCALE + 1
        column = {
            screen.get_at((cx, cy + dy))[:3] for dy in range(-4, 5)
        }
        assert expected in column
        assert _minimap_pixel(screen, altar.position) is not None


def test_large_text_hud_with_shrine_fits_beside_minimap():
    game = Game(seed=1, large_text=True)
    game.level = 2
    game._generate_level()
    game.explored.add(game.shrines[0].position)
    lines = game.hud_lines()
    assert any("SHRINE & READY" in line for line in lines)
    font = pygame.font.SysFont(None, 24, bold=True)
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )[0]
    for line in lines:
        assert font.size(line)[0] < minimap_left - 16, line


# -- rendering and palette ---------------------------------------------------


def _signature(surface):
    return tuple(
        tuple(surface.get_at((x, y))[:3]) for x in range(48) for y in range(48)
    )


def test_shrine_sprite_shapes_palettes_ready_vs_spent():
    font = pygame.font.SysFont(None, 20)
    for mode in ("sprites", "shapes"):
        signatures = {}
        for palette in (PALETTE_DEFAULT, PALETTE_COLORBLIND):
            for spent in (False, True):
                screen = pygame.Surface((48, 48))
                screen.fill(BACKGROUND)
                draw_shrine(
                    screen, shrine(position=(1, 1), spent=spent), font,
                    tile=TILE_SIZE, mode=mode, palette=palette,
                )
                signatures[(palette, spent)] = _signature(screen)
                assert any(
                    px != BACKGROUND
                    for px in signatures[(palette, spent)]
                )
        # Ready vs spent and default vs colorblind all read apart.
        assert len(set(signatures.values())) == 4, mode


def test_shrine_colorblind_color_distinct_from_other_markers():
    assert shrine_color(
        PALETTE_DEFAULT, key="healing_shrine", default_color=(1, 2, 3)
    ) == (1, 2, 3)
    color = shrine_color(
        PALETTE_COLORBLIND, key="healing_shrine",
        default_color=(95, 235, 170),
    )
    others = {
        trap_color(
            PALETTE_COLORBLIND, key=key,
            default_color=tuple(template["color"]),
        )
        for key, template in load_trap_templates().items()
    }
    others.update(
        semantic_color(PALETTE_COLORBLIND, name)
        for name in (
            "hero", "boss", "stairs", "door", "minimap_trap",
            "minimap_door", "minimap_stairs", "minimap_boss",
            "minimap_hero",
        )
    )
    assert color not in others
    assert semantic_color(PALETTE_COLORBLIND, "minimap_shrine") == color
    assert semantic_color(
        PALETTE_COLORBLIND, "minimap_shrine_spent"
    ) != color
    # Unknown shrine keys still get the deliberate colorblind color.
    assert shrine_color(
        PALETTE_COLORBLIND, key="new_shrine", default_color=(1, 1, 1)
    ) == color


def test_unexplored_shrine_draws_nothing_explored_draws():
    game = Game(seed=1)
    game.level = 2
    game._generate_level()
    altar = game.shrines[0]
    game.explored.discard(altar.position)
    game.visible.discard(altar.position)
    font = pygame.font.SysFont(None, 20)
    size = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    hidden = pygame.Surface(size)
    draw(hidden, game, font, renderer="sprites")
    shrines = game.shrines
    game.shrines = []
    bare = pygame.Surface(size)
    draw(bare, game, font, renderer="sprites")
    assert pygame.image.tobytes(hidden, "RGB") == pygame.image.tobytes(
        bare, "RGB"
    )  # unexplored shrines leak nothing
    game.shrines = shrines
    game.explored.add(altar.position)  # remembered, dimmed
    for mode in ("sprites", "shapes"):
        for palette in (PALETTE_DEFAULT, PALETTE_COLORBLIND):
            seen = pygame.Surface(size)
            draw(seen, game, font, renderer=mode, palette=palette)
            assert pygame.image.tobytes(seen, "RGB") != pygame.image.tobytes(
                bare, "RGB"
            )


# -- help, inventory, opening log --------------------------------------------


def test_help_and_opening_log_explain_shrine_inventory_unaffected():
    game = open_game()
    text = "\n".join(game.help_lines())
    assert "Shrines (&) heal 40% max HP once: step on while hurt" in text
    assert "(full HP: stays ready)" in text
    assert "free on a ready shrine" in text  # crafting, same panel
    assert any("Healing Shrine (&)" in m for m in Game(seed=42).log)
    # The inventory overlay lists carried items only; a shrine on the
    # floor (ready or spent) changes nothing there.
    before = game.inventory_lines()
    game.shrines = [shrine()]
    assert game.inventory_lines() == before
    game.shrines[0].spent = True
    assert game.inventory_lines() == before
    assert not any("Shrine" in line for line in before)


# -- save / load ---------------------------------------------------------------


def _game_with_shrine():
    game = Game(seed=1)
    game.level = 2
    game._generate_level()
    assert game.shrines
    return game


def test_save_load_preserves_shrine_position_and_spent_state():
    game = _game_with_shrine()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.shrines == game.shrines
    assert not loaded.shrines[0].spent
    game.shrines[0].spent = True
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.shrines == game.shrines
    assert loaded.shrines[0].spent
    # A loaded ready shrine still works exactly once.
    game.shrines[0].spent = False
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    altar = loaded.shrines[0]
    loaded.enemies = []
    loaded.player.hp = 20
    loaded.player.position = (altar.position[0] - 1, altar.position[1])
    loaded.grid[altar.position[1]][altar.position[0] - 1] = FLOOR
    loaded.player_move(1, 0)
    assert loaded.player.position == altar.position
    assert loaded.player.hp == 36 and altar.spent


def test_old_save_without_shrines_loads_with_none():
    game = _game_with_shrine()
    data = copy.deepcopy(game.to_save_data())
    del data["shrines"]
    loaded = Game.from_save_data(data)
    assert loaded.shrines == []


def test_save_allows_hero_enemy_and_item_sharing_shrine_tile():
    game = _game_with_shrine()
    altar = game.shrines[0]
    game.player.position = altar.position
    game.enemies = [enemy((altar.position[0] + 1, altar.position[1]))]
    game.grid[altar.position[1]][altar.position[0] + 1] = FLOOR
    template = load_item_templates()["health_potion"]
    game.items = [item_from_template("health_potion", template, altar.position)]
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.shrines == game.shrines


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data["shrines"][0].update(position=list(data["stairs"])),
        lambda data: data["shrines"][0].update(
            position=list(data["traps"][0]["position"])
        ),
        lambda data: data["shrines"][0].update(
            position=list(data["doors"][0]["alcove"])
        ),
        lambda data: data["shrines"].append(dict(data["shrines"][0])),
        lambda data: data["shrines"][0].update(position=[999, 999]),
        lambda data: data["shrines"][0].update(position=[0, 0]),  # wall
        lambda data: data["shrines"][0].update(glyph="&&"),
        lambda data: data["shrines"][0].update(spent="yes"),
        lambda data: data["shrines"][0].update(heal_fraction=0),
        lambda data: data["shrines"][0].update(heal_fraction=2),
        lambda data: data["shrines"][0].update(heal_fraction="lots"),
        lambda data: data.update(shrines={}),
    ],
)
def test_invalid_shrine_saves_are_rejected(mutate):
    data = copy.deepcopy(_game_with_shrine().to_save_data())
    assert data["traps"] and data["doors"]
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
