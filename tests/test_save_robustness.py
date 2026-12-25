"""Corrupt-save robustness (issue #49): loading must fail gracefully.

Every mutation here must raise SaveError with a readable message --
never crash with TypeError/UnicodeDecodeError/RecursionError, never
half-load, and never modify the save file on disk.
"""

import copy
import json

import pytest

from aetherfall.core.savegame import SaveError
from aetherfall.main import Game

WRONG_VALUES = [
    None,
    True,
    0,
    -1,
    1.5,
    float("nan"),
    float("inf"),
    "",
    "x",
    [],
    [1],
    {},
    {"a": 1},
    10**30,
    [None, None],
    ["a", "b"],
]


def base_data():
    return Game(seed=42).to_save_data()


def field_paths(data, prefix=()):
    if isinstance(data, dict):
        for key, value in data.items():
            yield prefix + (key,)
            yield from field_paths(value, prefix + (key,))
    elif isinstance(data, list) and data:
        yield prefix + (0,)
        yield from field_paths(data[0], prefix + (0,))


def set_path(data, path, value):
    current = data
    for key in path[:-1]:
        current = current[key]
    current[path[-1]] = value


def test_every_field_rejects_wrong_types_without_crashing():
    """Fuzz-ish sweep: replace each field with junk; only SaveError
    (or a still-valid load for genuinely optional fields) may result."""
    base = base_data()
    for path in field_paths(base):
        for value in WRONG_VALUES:
            data = copy.deepcopy(base)
            set_path(data, path, copy.deepcopy(value))
            try:
                Game.from_save_data(data)
            except SaveError:
                pass
            # Any other exception type propagates and fails the test.


def test_every_field_deletion_fails_gracefully():
    base = base_data()
    for path in field_paths(base):
        if not isinstance(path[-1], str):
            continue
        data = copy.deepcopy(base)
        current = data
        for key in path[:-1]:
            current = current[key]
        del current[path[-1]]
        try:
            Game.from_save_data(data)
        except SaveError:
            pass


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data.update(version=True),  # bool == 1 must not pass
        lambda data: data.update(version=1.0),
        lambda data: data.update(version="1"),
        lambda data: data.update(version=0),
        lambda data: data.update(version=3),  # future version
        lambda data: data.update(difficulty=["normal"]),  # was TypeError
        lambda data: data.update(difficulty={"name": "normal"}),
        lambda data: data.update(grid=["." * 300] * 3),
        lambda data: data.update(grid=["..."] * 300),
        lambda data: data.update(enemies=[{}] * 70000),
        lambda data: data.update(log=["x"] * 1001),
        lambda data: data.update(inventory={f"item{i}": 1 for i in range(2000)}),
    ],
)
def test_specific_corruptions_are_rejected(mutate):
    data = copy.deepcopy(base_data())
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_extra_unknown_fields_are_ignored():
    """Forward compatibility: newer saves may add fields; load anyway."""
    data = copy.deepcopy(base_data())
    data["future_feature"] = {"nested": [1, 2, 3]}
    data["player"]["future_stat"] = 99
    loaded = Game.from_save_data(data)
    assert loaded.seed == data["seed"]


def test_old_save_without_additive_fields_still_loads():
    data = copy.deepcopy(base_data())
    for field in (
        "daily",
        "smoke_turns",
        "difficulty",
        "enemies_defeated",
        "traps",
        "doors",
        "shrines",
        "explored",
        "log",
        "floor_cleared_announced",
        "death_announced",
        "boss_reward_claimed",
        "new_record_note",
        "game_version",
    ):
        data.pop(field, None)
    loaded = Game.from_save_data(data)
    assert loaded.level == data["level"]
    assert loaded.traps == [] and loaded.doors == [] and loaded.shrines == []


def test_truncated_save_file_always_fails_gracefully(tmp_path):
    text = json.dumps(base_data(), indent=2)
    path = tmp_path / "savegame.json"
    for cut in range(0, len(text), 97):
        path.write_text(text[:cut], encoding="utf-8")
        with pytest.raises(SaveError):
            Game.load_from_file(path)


@pytest.mark.parametrize(
    "content",
    [
        b"\xff\xfe\x00\x01binary",  # was UnicodeDecodeError crash
        b"",
        b"null",
        b"[1, 2, 3]",
        b'"just a string"',
        b'{"format": "aetherfall-save", "version": 1, "seed": NaN}',
        ("[" * 20000 + "]" * 20000).encode(),  # was RecursionError crash
    ],
)
def test_corrupt_file_contents_fail_gracefully(tmp_path, content):
    path = tmp_path / "savegame.json"
    path.write_bytes(content)
    with pytest.raises(SaveError):
        Game.load_from_file(path)


def test_oversize_save_file_is_refused(tmp_path):
    path = tmp_path / "savegame.json"
    path.write_bytes(b" " * (4 * 1024 * 1024 + 1))
    with pytest.raises(SaveError, match="too large"):
        Game.load_from_file(path)


def test_failed_load_never_modifies_the_save_file(tmp_path):
    path = tmp_path / "savegame.json"
    path.write_text("{corrupt", encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(SaveError):
        Game.load_from_file(path)
    assert path.read_bytes() == before


def test_save_over_corrupt_file_recovers(tmp_path):
    path = tmp_path / "savegame.json"
    path.write_text("{corrupt", encoding="utf-8")
    game = Game(seed=7)
    game.save_to_file(path)
    assert Game.load_from_file(path).seed == 7
