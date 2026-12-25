"""Enemy AI variety: pack flanking, coward flight, keeper range.

Behaviors are data-driven (``behavior`` in data/enemies.json) and
deterministic; telegraphs, aggro range, and plain chase keep their
existing priority. See core/enemy_ai.py for the rules.
"""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from aetherfall.core.combat import Fighter
from aetherfall.core.enemy_ai import (
    flank_step,
    is_fleeing,
    keeper_action,
    manhattan,
    normalize_behavior,
    packmates,
    retreat_step,
)
from aetherfall.core.map_gen import FLOOR, WALL, Room
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status
from aetherfall.core.status_display import intent_label
from aetherfall.main import Game, load_enemy_templates, status_template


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


def make_enemy(key, position, **overrides):
    template = load_enemy_templates()[key]
    fields = {
        "name": template["name"],
        "hp": template["hp"],
        "max_hp": template["hp"],
        "attack": template["attack"],
        "defense": template["defense"],
        "speed": template["speed"],
        "position": position,
        "color": tuple(template["color"]),
        "key": key,
        "behavior": template.get("behavior", ""),
    }
    fields.update(overrides)
    return Fighter(**fields)


def test_behavior_assignments_are_data_driven():
    templates = load_enemy_templates()
    assert templates["cave_bat"]["behavior"] == "pack"
    assert templates["goblin_skirmisher"]["behavior"] == "coward"
    assert templates["cultist"]["behavior"] == "keeper"
    # Everyone else (bosses included) keeps the plain chase; the
    # wave-2 templates carry their own behavior vocabulary
    # (splitter/shield/summoner, core/enemy_wave2.py).
    for key, template in templates.items():
        if key not in {
            "cave_bat", "goblin_skirmisher", "cultist",
            "murk_splitter", "bulwark_knight", "rift_caller",
        }:
            assert "behavior" not in template, key
    assert normalize_behavior("pack") == "pack"
    assert normalize_behavior("bogus") == ""
    assert normalize_behavior(None) == ""
    assert normalize_behavior(3) == ""


def test_spawned_enemies_carry_their_behavior():
    game = Game(seed=1234)
    for enemy in game.enemies:
        expected = load_enemy_templates()[enemy.key].get("behavior", "")
        assert enemy.behavior == expected


# --- coward ---------------------------------------------------------


def test_coward_flees_at_low_hp_instead_of_attacking():
    game = open_game()
    goblin = make_enemy("goblin_skirmisher", (6, 5), hp=3)  # 3/10 = 30%
    game.enemies = [goblin]
    hp_before = game.player.hp
    game._enemy_turns()
    assert manhattan(goblin.position, game.player.position) == 2
    assert game.player.hp == hp_before
    assert goblin.ai_state == "fleeing"
    assert any("breaks and flees" in line for line in game.log)
    # The announcement fires once, not every fleeing turn.
    game._enemy_turns()
    assert sum("breaks and flees" in line for line in game.log) == 1
    assert manhattan(goblin.position, game.player.position) == 3


def test_healthy_coward_still_attacks():
    game = open_game()
    goblin = make_enemy("goblin_skirmisher", (6, 5), hp=4)  # above 30%
    game.enemies = [goblin]
    hp_before = game.player.hp
    game._enemy_turns()
    assert goblin.position == (6, 5)
    assert game.player.hp < hp_before


def test_cornered_coward_fights():
    game = open_game()
    # Wall off every retreat tile: only the hero's tile is open.
    for x, y in [(7, 5), (6, 4), (6, 6)]:
        game.grid[y][x] = WALL
    goblin = make_enemy("goblin_skirmisher", (6, 5), hp=2)
    game.enemies = [goblin]
    hp_before = game.player.hp
    game._enemy_turns()
    assert goblin.position == (6, 5)
    assert game.player.hp < hp_before


def test_elite_and_boss_cowards_never_flee():
    assert not is_fleeing(
        behavior="coward", hp=1, max_hp=20, is_elite=True
    )
    assert not is_fleeing(
        behavior="coward", hp=1, max_hp=20, is_boss=True
    )
    assert is_fleeing(behavior="coward", hp=6, max_hp=20)
    assert not is_fleeing(behavior="coward", hp=7, max_hp=20)
    assert not is_fleeing(behavior="pack", hp=1, max_hp=20)


def test_retreat_step_is_deterministic_and_needs_progress():
    grid = [[FLOOR] * 10 for _ in range(10)]
    # Two equally far retreats: smallest tile wins, every time.
    assert retreat_step(grid, (5, 5), (4, 5), set()) == (5, 4)
    assert retreat_step(grid, (5, 5), (4, 5), {(5, 4)}) == (5, 6)
    # Occupied/walled/hero tiles are never chosen.
    assert retreat_step(grid, (5, 5), (4, 5), {(5, 4), (5, 6), (6, 5)}) is None


# --- keeper ---------------------------------------------------------


def test_keeper_holds_at_preferred_range():
    game = open_game()
    cultist = make_enemy("cultist", (7, 5))  # distance 2
    game.enemies = [cultist]
    hp_before = game.player.hp
    game._enemy_turns()
    assert cultist.position == (7, 5)
    assert game.player.hp == hp_before
    assert cultist.ai_state == "holding"
    assert any("holds its ground" in line for line in game.log)
    game._enemy_turns()
    assert sum("holds its ground" in line for line in game.log) == 1


def test_keeper_approaches_from_far_and_retreats_from_adjacent():
    game = open_game()
    cultist = make_enemy("cultist", (9, 5))
    game.enemies = [cultist]
    game._enemy_turns()
    assert manhattan(cultist.position, game.player.position) == 3
    game._enemy_turns()
    assert manhattan(cultist.position, game.player.position) == 2
    # Hero steps adjacent: the cultist gives ground instead of hitting.
    cultist.position = (6, 5)
    hp_before = game.player.hp
    game._enemy_turns()
    assert manhattan(cultist.position, game.player.position) == 2
    assert game.player.hp == hp_before


def test_cornered_keeper_strikes():
    game = open_game()
    for x, y in [(7, 5), (6, 4), (6, 6)]:
        game.grid[y][x] = WALL
    cultist = make_enemy("cultist", (6, 5))
    game.enemies = [cultist]
    hp_before = game.player.hp
    game._enemy_turns()
    assert cultist.position == (6, 5)
    assert game.player.hp < hp_before


def test_keeper_strikes_a_stunned_hero():
    game = open_game()
    cultist = make_enemy("cultist", (6, 5))
    game.enemies = [cultist]
    apply_status(game.player, status_template("stun"))
    hp_before = game.player.hp
    game._enemy_turns()
    assert cultist.position == (6, 5)  # no retreat from a helpless hero
    assert game.player.hp < hp_before


def test_keeper_action_table():
    assert keeper_action(distance=5, hero_disabled=False, can_retreat=True) == "approach"
    assert keeper_action(distance=2, hero_disabled=False, can_retreat=True) == "hold"
    assert keeper_action(distance=2, hero_disabled=True, can_retreat=True) == "approach"
    assert keeper_action(distance=1, hero_disabled=False, can_retreat=True) == "retreat"
    assert keeper_action(distance=1, hero_disabled=False, can_retreat=False) == "attack"
    assert keeper_action(distance=1, hero_disabled=True, can_retreat=True) == "attack"


# --- pack -----------------------------------------------------------


def test_pack_bat_flanks_instead_of_queueing():
    game = open_game()
    # One bat already on the hero's east side; the second approaches
    # from the east too and should swing around to a far side.
    east = make_enemy("cave_bat", (6, 5))
    second = make_enemy("cave_bat", (8, 5))
    game.enemies = [east, second]
    for _ in range(4):
        game._enemy_turns()
    # East bat attacks in place; the second bat swings around to a
    # different side of the hero instead of queueing behind it.
    assert east.position == (6, 5)
    assert manhattan(second.position, game.player.position) == 1
    assert second.position != (6, 5)
    hp_before = game.player.hp
    game._enemy_turns()
    assert game.player.hp < hp_before  # flanking bat now attacks


def test_lone_pack_bat_chases_plainly():
    game = open_game()
    bat = make_enemy("cave_bat", (8, 5))
    game.enemies = [bat]
    game._enemy_turns()
    assert bat.position == (7, 5)  # straight at the hero


def test_packmates_need_same_kind_living_and_near():
    others = [
        ("cave_bat", (7, 5), True),
        ("cave_bat", (15, 5), True),  # too far
        ("cave_bat", (6, 5), False),  # dead
        ("venom_viper", (6, 6), True),  # different kind
    ]
    assert packmates((5, 5), "cave_bat", others) == [(7, 5)]


def test_flank_step_prefers_separation_then_short_path():
    grid = [[FLOOR] * 12 for _ in range(12)]
    hero = (5, 5)
    # Ally east of hero: repeated flank steps end on a non-east side,
    # routing around the hero and the ally, never through them.
    position = (8, 5)
    for _ in range(6):
        step = flank_step(grid, position, hero, [(6, 5)], {(6, 5)})
        assert step is not None
        assert step not in {hero, (6, 5)}
        position = step
        if manhattan(position, hero) == 1:
            break
    assert manhattan(position, hero) == 1
    assert position != (6, 5)
    # No allies, no flank.
    assert flank_step(grid, (8, 5), hero, [], set()) is None
    # Every hero-adjacent tile occupied: no flank.
    occupied = {(6, 5), (4, 5), (5, 4), (5, 6)}
    assert flank_step(grid, (8, 5), hero, [(6, 5)], occupied) is None


# --- integration ----------------------------------------------------


def test_behaviors_respect_aggro_range():
    game = open_game()
    game.player.position = (1, 1)
    goblin = make_enemy("goblin_skirmisher", (18, 10), hp=1)
    cultist = make_enemy("cultist", (17, 10))
    game.enemies = [goblin, cultist]
    game._enemy_turns()
    assert goblin.position == (18, 10)  # too far to notice, no flee
    assert cultist.position == (17, 10)
    assert not any("flees" in line or "chanting" in line for line in game.log)


def test_intent_labels_describe_behaviors():
    assert "fleeing" in intent_label(behavior="coward", fleeing=True)
    assert "cowardly" in intent_label(behavior="coward")
    assert "keeps 2 tiles away" in intent_label(behavior="keeper")
    assert "flanks you" in intent_label(behavior="pack", pack_nearby=True)
    assert "pack hunter" in intent_label(behavior="pack")
    # A turn-skip still outranks behavior, as it eats the action.
    label = intent_label(
        behavior="coward", fleeing=True, skip_turns=1, skip_name="Stun"
    )
    assert "loses its next action" in label


def test_inspect_names_the_behavior_intent():
    game = open_game()
    cultist = make_enemy("cultist", (7, 5))
    game.enemies = [cultist]
    game._update_fov()
    lines = game.inspect_lines()
    assert any("keeps 2 tiles away" in line for line in lines)


def test_behavior_and_state_survive_save_round_trip():
    game = open_game()
    goblin = make_enemy("goblin_skirmisher", (6, 5), hp=3)
    goblin.ai_state = "fleeing"
    cultist = make_enemy("cultist", (7, 6))
    cultist.ai_state = "holding"
    game.enemies = [goblin, cultist]
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    by_key = {enemy.key: enemy for enemy in loaded.enemies}
    assert by_key["goblin_skirmisher"].behavior == "coward"
    assert by_key["goblin_skirmisher"].ai_state == "fleeing"
    assert by_key["cultist"].behavior == "keeper"
    assert by_key["cultist"].ai_state == "holding"


def test_old_save_without_behavior_backfills_from_template():
    game = open_game()
    game.enemies = [make_enemy("cave_bat", (6, 5))]
    data = copy.deepcopy(game.to_save_data())
    for entry in data["enemies"]:
        del entry["behavior"]
        del entry["ai_state"]
    loaded = Game.from_save_data(data)
    assert loaded.enemies[0].behavior == "pack"
    assert loaded.enemies[0].ai_state == ""


def test_corrupt_behavior_in_save_is_rejected():
    game = open_game()
    game.enemies = [make_enemy("cave_bat", (6, 5))]
    data = copy.deepcopy(game.to_save_data())
    data["enemies"][0]["behavior"] = "berserk"
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    data = copy.deepcopy(game.to_save_data())
    data["enemies"][0]["ai_state"] = "panicking"
    with pytest.raises(SaveError):
        Game.from_save_data(data)
