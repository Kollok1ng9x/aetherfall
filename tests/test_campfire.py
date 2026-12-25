"""Campfire rest sites: placement, choice, safe zone, saves, draw."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.campfire import (
    Campfire,
    apply_campfire_choice,
    choice_available,
    in_safe_zone,
    place_campfire,
    rest_healing,
    safe_tiles,
)
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import PALETTES, semantic_color
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status, get_status
from aetherfall.main import Game, draw, handle_key, status_template
from aetherfall.sprites import draw_campfire


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


def open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 24 for _ in range(14)]
    game.rooms = [Room(x=1, y=1, width=22, height=12)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.campfires = [Campfire(position=(6, 5))]
    game.stairs = (22, 12)
    game.explored = set()
    game._update_fov()
    return game


def enemy(position, **kw):
    values = {
        "name": "Goblin", "hp": 10, "max_hp": 10, "attack": 5,
        "defense": 0, "speed": 12, "position": position,
        "key": "goblin_skirmisher",
    }
    values.update(kw)
    return Fighter(**values)


def test_placement_deterministic_rare_and_level_gated():
    grid = [[FLOOR] * 44 for _ in range(28)]
    rooms = [
        Room(x=1, y=1, width=10, height=10),
        Room(x=15, y=1, width=10, height=10),
        Room(x=30, y=1, width=10, height=10),
    ]
    assert place_campfire(
        grid, rooms, seed=1, level=1, occupied=set()
    ) is None
    placed = [
        place_campfire(grid, rooms, seed=s, level=3, occupied=set())
        for s in range(200)
    ]
    again = [
        place_campfire(grid, rooms, seed=s, level=3, occupied=set())
        for s in range(200)
    ]
    assert placed == again
    found = [fire for fire in placed if fire is not None]
    assert 20 <= len(found) <= 90  # ~25% of floors
    for fire in found:
        assert fire.position[0] >= 15  # never the spawn room
    boss = [
        place_campfire(
            grid, rooms, seed=s, level=5, occupied=set(),
            boss_floor=True,
        )
        for s in range(200)
    ]
    for fire in boss:
        if fire is not None:
            assert fire.position[0] < 30  # never the boss room


def test_generated_campfire_claims_no_other_tile():
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        assert len(game.campfires) <= 1
        for fire in game.campfires:
            claimed = {game.player.position, game.stairs}
            claimed.update(e.position for e in game.enemies)
            claimed.update(i.position for i in game.items)
            claimed.update(t.position for t in game.traps)
            claimed.update(s.position for s in game.shrines)
            claimed.update(game.pillars)
            claimed.update(game.vault_tiles)
            claimed.update(game.decor)
            for door in game.doors:
                claimed.add(door.position)
                claimed.add(door.alcove)
            assert fire.position not in claimed


def test_safe_zone_geometry():
    fire = Campfire(position=(6, 5))
    assert len(safe_tiles(fire)) == 9
    assert in_safe_zone(fire, (7, 6))
    assert not in_safe_zone(fire, (8, 5))


def test_rest_heals_and_cures_poison_exactly_once():
    game = open_game()
    game.player.hp = 10
    apply_status(game.player, status_template("poison"))
    game.player_move(1, 0)  # step onto the fire
    assert game.overlay == "campfire"
    hp_after_step = game.player.hp
    assert hp_after_step < 10  # poison ticked on the move turn
    turns = game.turn_count
    handle_key(pygame.K_1, game)
    assert game.overlay is None
    assert game.campfires[0].spent
    assert game.campfires[0].choice == "rest"
    assert get_status(game.player, "poison") is None
    assert game.player.hp == hp_after_step + rest_healing(
        Fighter(
            name="x", hp=hp_after_step,
            max_hp=game.player.max_hp, attack=1, defense=0, speed=1,
        )
    )
    assert game.turn_count == turns + 1  # choosing costs a turn


def test_rest_refused_at_full_hp_and_decline_keeps_fire_ready():
    game = open_game()
    game.player.hp = game.player.max_hp
    game.player_move(1, 0)
    assert game.overlay == "campfire"
    turns = game.turn_count
    handle_key(pygame.K_1, game)  # no benefit: refused, stays open
    assert game.overlay == "campfire"
    assert not game.campfires[0].spent
    assert game.turn_count == turns
    handle_key(pygame.K_i, game)  # stray overlay key waits
    assert game.overlay == "campfire"
    handle_key(pygame.K_ESCAPE, game)  # decline: free, still ready
    assert game.overlay is None
    assert not game.campfires[0].spent
    game.wait()  # waiting on the tile reopens the choice
    assert game.overlay == "campfire"
    assert game.turn_count == turns


def test_fletch_and_sharpen_bonuses_and_caps():
    game = open_game()
    arrows = game.arrow_count()
    game.player_move(1, 0)
    handle_key(pygame.K_2, game)
    assert game.arrow_count() == arrows + 6
    assert game.player.arrow_bonus == 1

    game = open_game()
    attack = game.player.effective_attack
    game.player_move(1, 0)
    handle_key(pygame.K_3, game)
    assert game.player.sharpen_bonus == 1
    assert game.player.effective_attack == attack + 1

    # Caps: sharpen refused at +3, fletch still gives arrows.
    hero = Fighter(
        name="x", hp=10, max_hp=10, attack=1, defense=0, speed=1,
        sharpen_bonus=3, arrow_bonus=3,
    )
    assert not choice_available("sharpen", hero)
    fire = Campfire(position=(0, 0))
    assert not apply_campfire_choice(fire, hero, {}, "sharpen").spent
    assert not fire.spent
    inventory = {"arrows": 1}
    outcome = apply_campfire_choice(fire, hero, inventory, "fletch")
    assert outcome.spent
    assert inventory["arrows"] == 7
    assert hero.arrow_bonus == 3
    # Exactly once.
    assert not apply_campfire_choice(fire, hero, inventory, "rest").spent


def test_enemy_cannot_enter_or_attack_into_safe_zone():
    game = open_game()
    game.player.position = (6, 5)  # on the fire
    foe = enemy((9, 5))
    game.enemies = [foe]
    hp = game.player.hp
    game._enemy_turns()
    assert foe.position[0] >= 8  # stopped at the zone edge
    assert game.player.hp == hp
    foe.position = (7, 5)  # already inside: still cannot attack
    game._enemy_turns()
    assert game.player.hp == hp


def test_ranged_enemy_cannot_aim_into_safe_zone():
    game = open_game()
    game.player.position = (6, 5)
    archer = enemy(
        (12, 5), name="Archer", ranged_range=7, ranged_attack=5,
        aiming=True,
    )
    game.enemies = [archer]
    hp = game.player.hp
    game._enemy_turns()
    assert not archer.aiming  # held aim cleared by the truce
    assert game.player.hp == hp


def test_hero_cannot_attack_out_of_safe_zone():
    game = open_game()
    game.player.position = (6, 5)
    foe = enemy((8, 5))
    game.enemies = [foe]
    game._update_fov()
    turns = game.turn_count
    arrows = game.arrow_count()
    game.shoot()
    assert foe.hp == foe.max_hp
    assert game.arrow_count() == arrows
    assert game.turn_count == turns
    foe.position = (7, 5)
    game.player_move(1, 0)  # bump attack refused, no turn spent
    assert foe.hp == foe.max_hp
    assert game.player.position == (6, 5)
    assert game.turn_count == turns
    game.whirlwind()
    assert foe.hp == foe.max_hp
    assert game.turn_count == turns


def test_rest_turn_still_safe_then_zone_ends():
    game = open_game()
    game.player.hp = 10
    foe = enemy((8, 5))
    game.enemies = [foe]
    game.player_move(1, 0)
    assert game.overlay == "campfire"
    hp = game.player.hp
    handle_key(pygame.K_1, game)  # rest; foe must not punish it
    assert game.player.hp > hp
    assert game.campfires[0].spent
    # Zone ended: the foe can now close in and hit.
    foe.position = (7, 5)
    hp = game.player.hp
    game._enemy_turns()
    assert game.player.hp < hp


def test_save_round_trip_legacy_and_corrupt():
    game = open_game()
    game.player.sharpen_bonus = 2
    game.player.arrow_bonus = 1
    game.campfires = [
        Campfire(position=(6, 5), spent=True, choice="sharpen")
    ]
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.campfires == game.campfires
    assert loaded.player.sharpen_bonus == 2
    assert loaded.player.arrow_bonus == 1

    legacy = copy.deepcopy(data)
    del legacy["campfires"]
    del legacy["player"]["sharpen_bonus"]
    del legacy["player"]["arrow_bonus"]
    loaded = Game.from_save_data(legacy)
    assert loaded.campfires == []
    assert loaded.player.sharpen_bonus == 0

    for mutate in (
        lambda d: d["campfires"].append(
            {"position": [7, 5], "spent": False, "choice": ""}
        ),
        lambda d: d["campfires"][0].update(choice="bogus"),
        lambda d: d["campfires"][0].update(spent=False),
        lambda d: d["campfires"][0].update(
            position=list(game.stairs)
        ),
        lambda d: d["player"].update(sharpen_bonus=9),
        lambda d: d["player"].update(arrow_bonus=-1),
    ):
        bad = copy.deepcopy(data)
        mutate(bad)
        with pytest.raises(SaveError):
            Game.from_save_data(bad)


def test_minimap_hud_help_and_opening_log():
    game = open_game()
    game.explored.discard((6, 5))
    assert game.minimap_markers()["campfires"] == []
    game.explored.add((6, 5))
    assert game.minimap_markers()["campfires"] == [((6, 5), False)]
    assert any("CAMPFIRE c READY" in line for line in game.hud_lines())
    assert any("Campfires (c" in line for line in game.help_lines())
    assert any(
        "Campfire (c)" in line for line in Game(seed=1).log
    )
    for palette in PALETTES:
        assert semantic_color(palette, "campfire")
        assert semantic_color(palette, "minimap_campfire")


def test_draw_campfire_both_renderers_and_palettes():
    game = open_game()
    game.explored.update(game.visible)
    font = pygame.font.SysFont(None, 20)
    for mode in ("sprites", "shapes"):
        for palette in PALETTES:
            surface = pygame.Surface((200, 200))
            draw_campfire(
                surface, game.campfires[0], font, tile=24,
                mode=mode, palette=palette, now_ms=1000,
            )
            draw_campfire(
                surface,
                Campfire(position=(6, 5), spent=True, choice="rest"),
                font, tile=24, mode=mode, palette=palette,
                dimmed=True, reduced_motion=True,
            )
    # Full frame with the choice overlay open, both text sizes.
    game.player.hp = 10
    game.player_move(1, 0)
    assert game.overlay == "campfire"
    for large in (False, True):
        game.large_text = large
        screen = pygame.Surface((44 * 24, 28 * 24 + 176))
        draw(screen, game, font)
        draw(screen, game, font, renderer="shapes")
