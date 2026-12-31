"""Optional floor objectives: choice, completion, save, HUD."""

import pytest

from aetherfall.core.quests import (
    FloorQuest,
    choose_quest,
    quest_from_dict,
    quest_to_dict,
)
from aetherfall.core.savegame import SaveError
from aetherfall.main import Game


def _game_with_quest(kind, seed=1234, level=3):
    game = Game(seed=seed)
    game.level = level
    game.quest = FloorQuest(kind=kind, last_hp=game.player.hp)
    return game


def test_quest_choice_is_deterministic_and_feasible():
    kwargs = {
        "seed": 99, "level": 3, "enemy_count": 5, "has_elite": False,
        "has_vault": False, "has_merchant": False, "hero_hp": 40,
    }
    first = choose_quest(**kwargs)
    assert choose_quest(**kwargs).kind == first.kind
    assert first.kind in ("clear_floor", "untouched")
    # Feature kinds only when the floor can satisfy them.
    kinds = {
        choose_quest(
            seed=s, level=5, enemy_count=5, has_elite=True,
            has_vault=True, has_merchant=True, hero_hp=40,
        ).kind
        for s in range(200)
    }
    assert kinds == {
        "clear_floor", "untouched", "elite_hunter",
        "find_vault", "find_merchant", "bounty",
    }
    # Level 1 never asks a new player to stay untouched.
    level1 = {
        choose_quest(
            seed=s, level=1, enemy_count=5, has_elite=False,
            has_vault=True, has_merchant=False, hero_hp=40,
        ).kind
        for s in range(200)
    }
    assert "untouched" not in level1


def test_every_floor_gets_a_quest_and_same_seed_same_quest():
    for seed in (1, 7, 42, 1234):
        game = Game(seed=seed)
        assert game.quest is not None
        assert Game(seed=seed).quest.kind == game.quest.kind
        assert game.quest_text().startswith("Quest: ")


def test_clear_floor_completes_once_with_gold_reward():
    # Merged reality: the gold economy exists (merchant), so quest
    # rewards pay gold instead of the branch's item rewards.
    game = _game_with_quest("clear_floor")
    before = game.gold
    potions = game.inventory["health_potion"]
    for enemy in game.enemies:
        enemy.hp = 0
    game._update_quest()
    assert game.quest.state == "done"
    assert game.gold == before + 25
    assert game.inventory["health_potion"] == potions
    assert any("Quest complete" in line for line in game.log)
    game._update_quest()  # never pays twice
    assert game.gold == before + 25


def test_elite_hunter_needs_the_elite_dead():
    game = _game_with_quest("elite_hunter")
    game.enemies[0].is_elite = True
    game._update_quest()
    assert game.quest.state == "active"
    game.enemies[0].hp = 0
    game._update_quest()
    assert game.quest.state == "done"


def test_find_vault_completes_on_vault_tile_with_gold():
    game = _game_with_quest("find_vault")
    game.vault_tiles = {(3, 3)}
    before = game.gold
    arrows = game.inventory["arrows"]
    game._update_quest()
    assert game.quest.state == "active"
    game.player.position = (3, 3)
    game._update_quest()
    assert game.quest.state == "done"
    assert game.gold == before + 12  # gold economy merged: gold reward
    assert game.inventory["arrows"] == arrows


def test_find_merchant_gated_on_merchant_presence():
    game = _game_with_quest("find_merchant")
    game._update_quest()  # no merchant system: stays active
    assert game.quest.state == "active"

    class Merchant:
        position = (0, 0)

    game.merchant = Merchant()
    game.merchant.position = (
        game.player.position[0] + 1, game.player.position[1],
    )
    game._update_quest()
    assert game.quest.state == "done"


def test_untouched_fails_on_damage_even_if_healed():
    game = _game_with_quest("untouched")
    game.player.hp -= 3
    game._update_quest()
    assert game.quest.state == "failed"
    assert any("Quest missed" in line for line in game.log)


def test_untouched_completes_on_descend():
    game = Game(seed=1234)
    game.quest = FloorQuest(kind="untouched", last_hp=game.player.hp)
    before = game.gold
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.gold == before + 25  # gold economy merged: gold reward
    # New floor rolled its own quest, announced in the log.
    assert game.quest is not None and game.quest.state == "active"
    assert any(line.startswith("Quest: ") for line in game.log)


def test_incomplete_quest_missed_on_descend_no_penalty():
    game = Game(seed=1234)
    game.quest = FloorQuest(kind="clear_floor", last_hp=game.player.hp)
    before = dict(game.inventory)
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.inventory == before
    assert any("Quest missed" in line for line in game.log)


def test_gold_reward_when_gold_economy_present():
    game = _game_with_quest("clear_floor")
    game.gold = 5
    assert "25 gold" in game.quest_text()
    for enemy in game.enemies:
        enemy.hp = 0
    game._update_quest()
    assert game.gold == 30


def test_quest_save_round_trip_and_old_save():
    game = _game_with_quest("untouched")
    game.quest.damaged = True
    data = game.to_save_data()
    loaded = Game.from_save_data(data)
    assert loaded.quest.kind == "untouched"
    assert loaded.quest.damaged is True
    # Old save without the field loads with no quest.
    del data["quest"]
    assert Game.from_save_data(data).quest is None
    # Corrupt quest is rejected readably.
    data["quest"] = {"kind": "bogus"}
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    assert quest_from_dict(None) is None
    assert quest_to_dict(game.quest)["kind"] == "untouched"
    with pytest.raises(ValueError):
        quest_from_dict({"kind": "clear_floor", "state": "bogus"})


def test_quest_hud_text_states():
    quest = FloorQuest(kind="clear_floor", last_hp=40)
    text = quest.hud_text(enemies_left=1, gold_available=False)
    assert text == (
        "Quest: Clear the floor (1 enemy left) "
        "— reward a health potion."
    )
    quest.state = "done"
    assert quest.hud_text(
        enemies_left=0, gold_available=False
    ).startswith("Quest done:")
