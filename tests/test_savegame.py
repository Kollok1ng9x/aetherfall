"""Tests for the versioned JSON save format."""

import copy
import json

import pytest

from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status
from aetherfall.main import Game, status_template


def played_game():
    game = Game(seed=42)
    game.wait()
    game.inventory["arrows"] = 7
    apply_status(game.player, status_template("poison"))
    if game.enemies:
        game.enemies[0].aiming = True
        game.enemies[0].hp = max(1, game.enemies[0].hp - 3)
    return game


def test_save_round_trip_preserves_run():
    game = played_game()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.seed == game.seed
    assert loaded.level == game.level
    assert loaded.turn_count == game.turn_count
    assert loaded.grid == game.grid
    assert loaded.rooms == game.rooms
    assert loaded.stairs == game.stairs
    assert loaded.player == game.player
    assert loaded.enemies == game.enemies
    assert loaded.items == game.items
    assert loaded.inventory == game.inventory
    assert game.explored <= loaded.explored
    assert loaded.player.position in loaded.visible
    assert loaded.log == game.log


def test_loaded_game_continues_identically():
    game = played_game()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    game.wait()
    loaded.wait()
    assert loaded.player.hp == game.player.hp
    assert [e.position for e in loaded.enemies] == [
        e.position for e in game.enemies
    ]
    assert loaded.log == game.log


def test_save_and_load_file(tmp_path):
    game = played_game()
    path = tmp_path / "nested" / "savegame.json"
    game.save_to_file(path)
    assert json.loads(path.read_text(encoding="utf-8"))["format"] == "aetherfall-save"
    loaded = Game.load_from_file(path)
    assert loaded.player == game.player
    assert not path.with_suffix(".json.tmp").exists()


def test_missing_and_corrupt_save_files(tmp_path):
    with pytest.raises(SaveError, match="No saved game"):
        Game.load_from_file(tmp_path / "missing.json")
    path = tmp_path / "savegame.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(SaveError, match="not valid JSON"):
        Game.load_from_file(path)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data.update(format="other-game"),
        lambda data: data.update(version=999),
        lambda data: data.update(level=0),
        lambda data: data.update(grid=["###", "#.#", "##"]),
        lambda data: data.update(grid=["###", "#x#", "###"]),
        lambda data: data["player"].update(hp=data["player"]["max_hp"] + 1),
        lambda data: data["player"].update(position=[0, 0]),  # border wall
        lambda data: data.update(inventory={"arrows": -1}),
        lambda data: data.update(explored=[[9999, 0]]),
        lambda data: data["enemies"][0].update(
            position=list(data["player"]["position"])
        ),
    ],
)
def test_invalid_saves_are_rejected(mutate):
    data = copy.deepcopy(played_game().to_save_data())
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)
