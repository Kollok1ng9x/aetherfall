"""God shrines: patron choice, boons/banes, switching, saves."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.gods import (
    PATRONS,
    GodShrine,
    apply_patron,
    place_god_shrine,
    revert_patron,
    switch_patron,
    validate_offered,
)
from aetherfall.core.map_gen import generate_dungeon
from aetherfall.core.minimap import marker_points
from aetherfall.core.savegame import SaveError
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    overlay_panel_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield


def game_with_god(offered=("kaelith", "sylune", "morvain")):
    """A quiet floor with a ready god shrine east of the hero."""
    game = Game(seed=42)
    game.enemies = []
    game.traps = []
    x, y = game.player.position
    game.god_shrine = GodShrine(position=(x + 1, y), offered=offered)
    game.explored.add((x + 1, y))
    game.visible.add((x + 1, y))
    return game


def test_patron_table_every_boon_has_a_bane():
    assert set(PATRONS) == {"kaelith", "sylune", "morvain", "thessa"}
    assert len({p.glyph for p in PATRONS.values()}) == 4
    for patron in PATRONS.values():
        assert patron.boon_text and patron.bane_text
        deltas = (
            patron.attack_delta,
            patron.defense_delta,
            patron.max_hp_delta,
            patron.bow_damage_delta,
            patron.potion_heal_delta,
            patron.descend_heal_delta,
            patron.kill_heal,
        )
        assert any(d > 0 for d in deltas)
        assert any(d < 0 for d in deltas)


def test_placement_deterministic_rare_and_unclaimed():
    seen = 0
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 3
        game._generate_level()
        shrine = game.god_shrine
        if shrine is None:
            continue
        seen += 1
        assert shrine.position != game.stairs
        assert shrine.position != game.player.position
        assert shrine.position not in {e.position for e in game.enemies}
        assert shrine.position not in {i.position for i in game.items}
        assert shrine.position not in {t.position for t in game.traps}
        assert shrine.position not in {s.position for s in game.shrines}
        spawn = game.rooms[0]
        assert not (
            spawn.x <= shrine.position[0] < spawn.x + spawn.width
            and spawn.y <= shrine.position[1] < spawn.y + spawn.height
        )
        assert len(set(shrine.offered)) == 3
    assert 5 <= seen <= 35  # ~30% of floors, not every floor
    # Same seed/level/patron -> same shrine and offer; level 1 none.
    grid, rooms = generate_dungeon(width=44, height=28, seed=7)
    kwargs = {"seed": 99, "level": 3, "occupied": set(), "patron_key": "kaelith"}
    first = place_god_shrine(grid, rooms, **kwargs)
    assert first == place_god_shrine(grid, rooms, **kwargs)
    if first is not None:
        assert "kaelith" not in first.offered
    assert place_god_shrine(grid, rooms, seed=99, level=1, occupied=set()) is None


def test_boss_floor_shrine_outside_boss_room():
    for seed in range(80):
        game = Game(seed=seed)
        game.level = 5
        game._generate_level()
        if game.god_shrine is None:
            continue
        last = game.rooms[-1]
        x, y = game.god_shrine.position
        assert not (
            last.x <= x < last.x + last.width
            and last.y <= y < last.y + last.height
        )
        return
    raise AssertionError("no god shrine found on boss floors")


def test_step_opens_choice_and_choosing_is_free():
    game = game_with_god()
    attack, max_hp = game.player.attack, game.player.max_hp
    game.player.hp = max_hp  # clamp check on Kaelith's -4
    turns = game.turn_count
    game.player_move(1, 0)
    assert game.overlay == "god"
    assert game.turn_count == turns + 1  # the step was the turn
    lines = game.overlay_lines()
    assert any("Kaelith" in line and "+2 melee" in line for line in lines)
    assert any("Esc declines" in line for line in lines)
    handle_key(pygame.K_x, game)  # stray keys wait
    assert game.overlay == "god"
    handle_key(pygame.K_1, game)
    assert game.overlay is None
    assert game.turn_count == turns + 1  # choosing is free
    assert game.patron_key == "kaelith"
    assert game.player.attack == attack + 2
    assert game.player.max_hp == max_hp - 4
    assert game.player.hp == max_hp - 4
    assert game.god_shrine.spent
    assert any("PATRON KAELITH" in line for line in game.hud_lines())
    assert any("Patron: Kaelith" in line for line in game.inventory_lines())
    # Spent shrine is ordinary floor with a quiet log.
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert game.overlay is None
    assert any("spent and quiet" in m for m in game.log)


def test_decline_stays_ready_and_wait_reopens():
    game = game_with_god()
    game.player_move(1, 0)
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert not game.god_shrine.spent
    assert game.patron_key is None
    turns = game.turn_count
    game.wait()  # reconsider without stepping off
    assert game.overlay == "god"
    assert game.turn_count == turns
    handle_key(pygame.K_KP2, game)  # numpad works; Sylune
    assert game.patron_key == "sylune"
    assert game.player.defense == 1  # Wanderer 2 - 1


def test_switching_reverts_old_patron_exactly():
    game = game_with_god()
    hero = game.player
    base = (hero.attack, hero.defense, hero.max_hp)
    switch_patron(hero, None, "kaelith")
    hero.hp = hero.max_hp
    switch_patron(hero, "kaelith", "thessa")
    assert hero.attack == base[0]
    assert hero.defense == base[1] + 2
    assert hero.max_hp == base[2]
    assert hero.hp == base[2] - 4  # shedding penalty never heals
    revert_patron(hero, PATRONS["thessa"])
    assert (hero.attack, hero.defense, hero.max_hp) == base
    # In-game switch via a second shrine offering the others.
    game.patron_key = "kaelith"
    apply_patron(hero, PATRONS["kaelith"])
    game.god_shrine = GodShrine(
        position=hero.position, offered=("sylune", "morvain", "thessa")
    )
    game.overlay = "god"
    assert any("Current: Kaelith" in l for l in game.god_shrine_lines())
    assert game.choose_patron(2)
    assert game.patron_key == "thessa"
    assert hero.attack == base[0]
    assert any("forsake Kaelith" in m for m in game.log)


def test_derived_bow_potion_kill_and_descend_effects():
    # Sylune: +2 bow damage.
    game = Game(seed=42)
    game.patron_key = "sylune"
    enemy = game.enemies[0]
    enemy.position = (game.player.position[0] + 3, game.player.position[1])
    enemy.hp = enemy.max_hp = 50
    enemy.defense = 0
    game.enemies = [enemy]
    game.visible.add(enemy.position)
    game.shoot()
    bow_damage = 50 - enemy.hp
    plain = Game(seed=42)
    foe = plain.enemies[0]
    foe.position = (plain.player.position[0] + 3, plain.player.position[1])
    foe.hp = foe.max_hp = 50
    foe.defense = 0
    plain.enemies = [foe]
    plain.visible.add(foe.position)
    plain.shoot()
    assert bow_damage == (50 - foe.hp) + 2

    # Morvain: potions -5, kill heals 1.
    game = Game(seed=42)
    game.patron_key = "morvain"
    game.player.hp = 10
    game.inventory["health_potion"] = 1
    game.use_potion()
    assert game.player.hp == 10 + 15 - 5
    victim = game.enemies[0]
    victim.position = (game.player.position[0] + 1, game.player.position[1])
    victim.hp = 1
    victim.defense = 0
    game.enemies = [victim]
    game.player.hp = 20
    game.player_move(1, 0)
    assert not victim.is_alive
    assert game.player.hp == 21
    assert any("Morvain feeds" in m for m in game.log)

    # Thessa: descend heal 3 less (Normal 3 -> 0).
    game = Game(seed=42)
    game.patron_key = "thessa"
    game.enemies = []
    game.player.position = game.stairs
    game.player.hp = 10
    game.descend()
    assert game.player.hp == 10
    plain = Game(seed=42)
    plain.enemies = []
    plain.player.position = plain.stairs
    plain.player.hp = 10
    plain.descend()
    assert plain.player.hp == 13


def test_death_clears_pending_choice():
    game = game_with_god()
    game.player_move(1, 0)
    assert game.overlay == "god"
    game.player.hp = 0
    game._announce_death()
    assert game.overlay is None


def test_save_roundtrip_legacy_and_corrupt():
    game = game_with_god()
    game.player_move(1, 0)
    game.choose_patron(0)
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.patron_key == "kaelith"
    assert loaded.god_shrine.spent
    assert loaded.player.attack == game.player.attack  # not reapplied
    assert loaded.player.max_hp == game.player.max_hp

    legacy = copy.deepcopy(data)
    del legacy["god_shrine"], legacy["patron"]
    loaded = Game.from_save_data(legacy)
    assert loaded.patron_key is None and loaded.god_shrine is None

    for mutate in (
        lambda d: d.update(patron="zeus"),
        lambda d: d["god_shrine"].update(offered=["kaelith"] * 3),
        lambda d: d["god_shrine"].update(offered=["kaelith", "sylune"]),
        lambda d: d["god_shrine"].update(position=list(game.stairs)),
        lambda d: d["god_shrine"].update(
            spent=False, offered=["kaelith", "sylune", "morvain"]
        ),
    ):
        bad = copy.deepcopy(data)
        mutate(bad)
        with pytest.raises(SaveError):
            Game.from_save_data(bad)
    assert validate_offered(["kaelith", "sylune", "morvain"]) is not None
    assert validate_offered("kaelith") is None


def test_minimap_hud_help_and_draw():
    game = game_with_god()
    markers = game.minimap_markers()
    assert markers["god_shrines"] == [(game.god_shrine.position, False)]
    game.explored.discard(game.god_shrine.position)
    assert game.minimap_markers()["god_shrines"] == []
    assert len(marker_points("god_shrine", (10, 10), 5)) == 5
    assert any("God shrines (Ω" in l for l in game.help_lines())
    assert any("god shrines (Ω)" in m for m in Game(seed=1).log)
    game.explored.add(game.god_shrine.position)
    game.player_move(1, 0)
    screen = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    for mode in ("sprites", "shapes"):
        for palette in ("default", "colorblind", "high_contrast"):
            for large in (False, True):
                game.large_text = large
                font = pygame.font.SysFont(None, 24 if large else 20, bold=large)
                draw(screen, game, font, renderer=mode, palette=palette)
                lines = game.overlay_lines()
                (_l, _t, width, height), spacing = overlay_panel_rect(
                    lines, large_text=large
                )
                assert height >= 40 + len(lines) * spacing
                for line in lines:
                    assert font.size(line)[0] <= width - 48, line
