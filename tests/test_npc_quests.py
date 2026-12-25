"""Wandering NPCs: placement, dialogue choices, quests, saves, draw."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.blink import blink_destinations
from aetherfall.core.map_gen import FLOOR, is_walkable
from aetherfall.core.npcs import (
    PERSONAS,
    Npc,
    NpcQuest,
    dialogue_lines,
    npc_candidates,
    roll_quest,
    roll_wanderer,
    wander_step,
)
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


def make_quest(kind="fetch", **overrides):
    fields = {
        "kind": kind,
        "target_key": "smoke_bomb" if kind == "fetch" else "cave_bat",
        "target_name": "Smoke Bomb" if kind == "fetch" else "Cave Bats",
        "needed": 1 if kind == "fetch" else 2,
        "reward_key": "greater_health_potion",
        "reward_name": "Greater Health Potion",
        "reward_amount": 1,
        "giver_name": "Mira the Pale",
        "accepted_level": 2,
    }
    fields.update(overrides)
    return NpcQuest(**fields)


def game_with_npc(seed=42, level=2, persona_key="mira_the_pale"):
    """A game with one wanderer placed beside the hero."""
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    # Clear the spawn room corner for a controlled talk setup.
    hx, hy = game.player.position
    npc = Npc(key=persona_key, position=(hx + 1, hy))
    game.enemies = [
        enemy for enemy in game.enemies if enemy.position != npc.position
    ]
    game.items = [
        item for item in game.items if item.position != npc.position
    ]
    game.npcs = [npc]
    game.npc_offer = make_quest()
    game.npc_quest = None
    game._update_fov()
    return game, npc


def bump_talk(game):
    turns = game.turn_count
    game.player_move(1, 0)
    assert game.overlay == "dialogue"
    assert game.turn_count == turns  # talking is free


# -- placement -------------------------------------------------------------


def test_no_wanderer_on_level_1_or_boss_floors():
    for seed in range(30):
        game = Game(seed=seed)
        assert game.npcs == [] and game.npc_offer is None
        for level in (5, 10, 15):
            game.level = level
            game._generate_level()
            assert game.npcs == [] and game.npc_offer is None


def test_wanderer_placement_deterministic_and_unclaimed():
    seen = 0
    floors = 0
    for seed in range(40):
        for level in (2, 3, 4, 6, 7, 8, 9):
            game = Game(seed=seed)
            game.level = level
            game._generate_level()
            floors += 1
            if not game.npcs:
                assert game.npc_offer is None
                continue
            seen += 1
            assert len(game.npcs) == 1
            npc = game.npcs[0]
            assert game.npc_offer is not None
            assert game.grid[npc.position[1]][npc.position[0]] == FLOOR
            claimed = {game.player.position, game.stairs}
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
            assert npc.position not in claimed
            # Same seed/level regenerates the identical wanderer.
            again = Game(seed=seed)
            again.level = level
            again._generate_level()
            assert again.npcs == game.npcs
            assert again.npc_offer == game.npc_offer
    # Roughly the 45% design rate, never always/never.
    assert 0.25 < seen / floors < 0.65


def test_roll_wanderer_gates_and_quest_rules():
    candidates = [(3, 3), (4, 3)]
    assert roll_wanderer(seed=1, level=1, candidates=candidates) is None
    assert roll_wanderer(seed=1, level=5, candidates=candidates) is None
    assert roll_wanderer(seed=1, level=2, candidates=[]) is None
    for level in (2, 3, 4, 6, 9, 12):
        for seed in range(60):
            quest = roll_quest(
                random.Random(seed * 31 + level),
                level=level,
                giver_name="Old Fen",
            )
            assert quest.kind in ("fetch", "slay")
            assert quest.reward_key != quest.target_key
            if level < 6:
                assert quest.reward_key != "elixir_of_vigor"
            if quest.kind == "slay" and level < 4:
                assert quest.target_key in (
                    "cave_bat", "goblin_skirmisher", "slime"
                )
            assert quest.target_key not in ("aether_warden", "pyre_tyrant")


def test_npc_candidates_exclude_spawn_room_and_occupied():
    game = Game(seed=42)
    candidates = npc_candidates(game.grid, game.rooms, {game.stairs})
    spawn = game.rooms[0]
    assert candidates == sorted(candidates)
    assert game.stairs not in candidates
    assert all(
        not (
            spawn.x <= x < spawn.x + spawn.width
            and spawn.y <= y < spawn.y + spawn.height
        )
        for x, y in candidates
    )


# -- dialogue and quest flow -------------------------------------------------


def test_bump_talks_free_and_accept_starts_quest():
    game, npc = game_with_npc()
    bump_talk(game)
    lines = game.overlay_lines()
    assert npc.name in lines[0]
    assert any("1) Accept the quest" in line for line in lines)
    assert game.npc_badge(npc) == "!"
    handle_key(pygame.K_i, game)  # other keys wait in dialogue
    assert game.overlay == "dialogue"
    handle_key(pygame.K_KP1, game)
    assert game.overlay is None
    assert game.npc_quest is not None
    assert game.npc_offer is None
    assert game.quest_tag() == "QUEST: bring Smoke Bomb 0/1"
    assert game.npc_badge(npc) == "?"
    assert any("Quest accepted" in line for line in game.log)


def test_dialogue_lore_leave_and_esc():
    game, npc = game_with_npc()
    bump_talk(game)
    handle_key(pygame.K_2, game)
    assert game.overlay is None and game.npc_quest is None
    assert any(npc.persona.lore in line for line in game.log)
    bump_talk(game)
    handle_key(pygame.K_3, game)
    assert game.overlay is None
    assert any(npc.persona.farewell in line for line in game.log)
    bump_talk(game)
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None and game.npc_quest is None


def test_fetch_turn_in_consumes_and_pays_any_wanderer():
    game, _npc = game_with_npc()
    bump_talk(game)
    handle_key(pygame.K_1, game)
    game.inventory["smoke_bomb"] = 2
    assert game.npc_quest.is_complete(game.inventory)
    assert "turn in" in game.quest_tag()
    # A different wanderer honors the bargain.
    other = Npc(key="old_fen", position=game.npcs[0].position)
    game.npcs = [other]
    assert game.npc_badge(other) == "!"
    bump_talk(game)
    assert any("1) Turn in the quest" in line
               for line in game.overlay_lines())
    before = game.inventory.get("greater_health_potion", 0)
    handle_key(pygame.K_1, game)
    assert game.npc_quest is None
    assert game.inventory["smoke_bomb"] == 1
    assert game.inventory["greater_health_potion"] == before + 1
    assert any("Quest complete!" in line for line in game.log)
    # No second errand from the same floor's wanderer.
    bump_talk(game)
    assert any("No errands today" in line for line in game.overlay_lines())


def test_slay_progress_counts_once_and_completes():
    game, _npc = game_with_npc()
    game.npc_offer = make_quest(kind="slay")
    bump_talk(game)
    handle_key(pygame.K_1, game)
    bat = game.enemies[0]
    bat.key = "cave_bat"
    bat.hp = 0
    game._record_kills()
    game._record_kills()  # exactly once, however often called
    assert game.npc_quest.progress == 1
    other = game.enemies[1]
    other.key = "slime"
    other.hp = 0
    game._record_kills()
    assert game.npc_quest.progress == 1  # wrong kind does not count
    bat2 = game.enemies[2]
    bat2.key = "cave_bat"
    bat2.hp = 0
    game._record_kills()
    assert game.npc_quest.progress == 2
    assert game.npc_quest.is_complete(game.inventory)
    assert any("Quest complete:" in line for line in game.log)


def test_reminder_stays_and_abandon_clears():
    game, _npc = game_with_npc()
    bump_talk(game)
    handle_key(pygame.K_1, game)
    bump_talk(game)
    lines = game.overlay_lines()
    assert any("2) Abandon the quest" in line for line in lines)
    handle_key(pygame.K_1, game)  # reminder: dialogue stays open
    assert game.overlay == "dialogue"
    assert game.npc_quest is not None
    handle_key(pygame.K_2, game)
    assert game.overlay is None and game.npc_quest is None
    assert any("abandon" in line for line in game.log)


def test_quest_persists_across_descend():
    game, _npc = game_with_npc(level=3)
    game.npc_quest = make_quest(kind="slay", progress=1)
    game.npc_offer = None
    game.player.position = game.stairs
    game.descend()
    assert game.level == 4
    assert game.npc_quest is not None
    assert game.npc_quest.progress == 1


def test_dialogue_lines_states():
    npc = Npc(key="tamsin", position=(1, 1))
    offered = make_quest()
    lines = dialogue_lines(
        npc, offered=offered, active=None, inventory={}
    )
    assert "pack-peddler" in lines[0]
    active = make_quest(kind="slay", progress=1)
    lines = dialogue_lines(
        npc, offered=None, active=active, inventory={}
    )
    assert any("1/2" in line for line in lines)


# -- wandering / blocking ----------------------------------------------------


def test_wander_step_deterministic_and_blocked():
    game = Game(seed=42)
    npc = Npc(key="mira_the_pale", position=game.rooms[1].center)
    blocked = {game.player.position, game.stairs}
    # Only every third turn drifts.
    assert wander_step(
        game.grid, npc, seed=42, level=2, turn_count=1, blocked=blocked
    ) == npc.position
    step = wander_step(
        game.grid, npc, seed=42, level=2, turn_count=3, blocked=blocked
    )
    assert step == wander_step(
        game.grid, npc, seed=42, level=2, turn_count=3, blocked=blocked
    )
    assert abs(step[0] - npc.position[0]) + abs(
        step[1] - npc.position[1]
    ) <= 1
    assert is_walkable(game.grid, step[0], step[1])
    # Fully blocked: stays put.
    x, y = npc.position
    walls = {(x + dx, y + dy) for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))}
    assert wander_step(
        game.grid, npc, seed=42, level=2, turn_count=3, blocked=walls
    ) == npc.position


def test_wanderer_drifts_legally_and_clears_corridors():
    game, npc = game_with_npc()
    # Even beside the hero it drifts on schedule (talking pauses
    # turns), so a corridor wanderer can never soft-block.
    for turn in (3, 6, 9, 12):
        game.turn_count = turn
        game._wander_npcs()
        assert is_walkable(game.grid, npc.position[0], npc.position[1])
        assert npc.position != game.player.position
        assert npc.position != game.stairs
        assert npc.position not in {
            e.position for e in game.enemies if e.is_alive
        }
    # Off-schedule turns: stays put.
    before = npc.position
    game.turn_count = 13
    game._wander_npcs()
    assert npc.position == before


def test_enemy_never_steps_onto_wanderer():
    game, npc = game_with_npc()
    hx, hy = game.player.position
    enemy = game.enemies[0]
    enemy.position = (hx + 2, hy)
    enemy.ranged_range = 0
    game.enemies = [enemy]
    game._enemy_turns()
    assert enemy.position != npc.position


def test_blink_destinations_exclude_wanderer():
    game, npc = game_with_npc()
    destinations = blink_destinations(
        game.grid,
        game.visible,
        hero_position=game.player.position,
        stairs=game.stairs,
        npc_positions=[npc.position],
    )
    assert npc.position not in destinations


def test_minimap_marks_only_visible_wanderer():
    game, npc = game_with_npc()
    assert game.minimap_markers()["npcs"] == [npc.position]
    game.visible = {game.player.position}
    assert game.minimap_markers()["npcs"] == []


def test_announcement_once_when_seen():
    game, npc = game_with_npc()
    game._npc_announced = False
    game._announce_npc_if_seen()
    game._announce_npc_if_seen()
    hits = [
        line for line in game.log if "is nearby — bump into them" in line
    ]
    assert len(hits) == 1
    assert npc.name in hits[0]


# -- save / load ---------------------------------------------------------------


def test_save_roundtrip_npc_quest_and_offer():
    game, npc = game_with_npc()
    game.npc_quest = make_quest(kind="slay", progress=1)
    data = game.to_save_data()
    loaded = Game.from_save_data(copy.deepcopy(data))
    assert loaded.npcs == [npc]
    assert loaded.npc_quest == game.npc_quest
    assert loaded.npc_offer == game.npc_offer
    assert loaded.dialogue_npc is None and loaded.overlay is None
    # Roundtrip is exact.
    assert loaded.to_save_data() == data


def test_old_save_without_npc_fields_loads():
    game, _npc = game_with_npc()
    data = game.to_save_data()
    for field in ("npcs", "npc_offer", "npc_quest", "npc_announced"):
        data.pop(field)
    loaded = Game.from_save_data(data)
    assert loaded.npcs == []
    assert loaded.npc_quest is None and loaded.npc_offer is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["npcs"][0].update(key="nobody"),
        lambda d: d["npcs"][0].update(position=list(d["stairs"])),
        lambda d: d["npcs"].append(dict(d["npcs"][0])),
        lambda d: d.update(npc_quest={"kind": "dance"}),
        lambda d: d["npc_quest"].update(progress=99),
        lambda d: d["npc_quest"].update(needed=0),
        lambda d: d.update(npc_announced="yes"),
        lambda d: d.update(npcs="mira"),
    ],
)
def test_corrupt_npc_save_rejected(mutate):
    game, _npc = game_with_npc()
    game.npc_quest = make_quest(kind="slay", progress=1)
    data = copy.deepcopy(game.to_save_data())
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


# -- text fit and rendering ----------------------------------------------------


@pytest.mark.parametrize("large_text", [False, True])
def test_dialogue_and_help_lines_fit(large_text):
    game, _npc = game_with_npc()
    game.large_text = large_text
    game.npc_quest = make_quest(kind="slay", progress=1)
    bump_talk(game)
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    for lines in (
        game.overlay_lines(),
        game.help_lines(),
        game.inventory_lines(),
    ):
        (left, top, width, height), _spacing = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
        assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
        for line in lines:
            assert font.size(line)[0] <= width - 48, line
    assert any("Wanderers" in line for line in game.help_lines())
    assert any("QUEST:" in line for line in game.inventory_lines())


def test_draw_npc_dialogue_both_renderers_palettes():
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    font = pygame.font.SysFont(None, 20)
    for persona in PERSONAS:
        game, _npc = game_with_npc(persona_key=persona.key)
        bump_talk(game)
        for renderer in ("sprites", "shapes"):
            for palette in ("default", "colorblind", "high_contrast"):
                draw(
                    screen, game, font,
                    renderer=renderer, palette=palette, now_ms=900,
                )
        game.close_overlay()
        game.npc_quest = make_quest(kind="slay", progress=1)
        draw(screen, game, font, now_ms=0)  # "?" badge + quest line
        game.inventory["smoke_bomb"] = 1
        game.npc_quest = make_quest()
        draw(screen, game, font, now_ms=450)  # "!" badge, ghost bob
