"""Modding: --data-dir overlay, --validate-data, graceful errors."""

import json
from pathlib import Path

import pytest

import aetherfall.main as main_module
from aetherfall.core.modding import (
    DATA_FILES,
    bundled_data_dir,
    load_data_file,
    resolve_data_dir,
    validate_data_dir,
)
from aetherfall.main import (
    Game,
    data_dir,
    data_errors,
    load_enemy_templates,
    load_item_templates,
    main,
    parse_cli_args,
    set_data_dir,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_MOD = REPO_ROOT / "mods" / "example"


@pytest.fixture(autouse=True)
def _reset_data_dir(monkeypatch):
    monkeypatch.delenv("AETHERFALL_DATA_DIR", raising=False)
    yield
    set_data_dir(None)
    # Back to "not chosen" so other tests see plain bundled data.
    main_module._DATA_DIR_SET = False
    main_module._DATA_ERRORS = []


def write_mod(tmp_path, files: dict) -> Path:
    mod = tmp_path / "mod"
    mod.mkdir()
    for name, content in files.items():
        text = content if isinstance(content, str) else json.dumps(content)
        (mod / name).write_text(text, encoding="utf-8")
    return mod


NEW_ENEMY = {
    "moss_sprite": {
        "name": "Moss Sprite", "hp": 8, "attack": 4, "defense": 0,
        "speed": 13, "tier": 1, "color": [110, 230, 140],
        "status_on_hit": "poison",
    }
}


def test_resolve_data_dir_precedence(tmp_path):
    env = {"AETHERFALL_DATA_DIR": str(tmp_path / "from-env")}
    assert resolve_data_dir(None, env) == tmp_path / "from-env"
    assert resolve_data_dir(tmp_path / "cli", env) == tmp_path / "cli"
    assert resolve_data_dir(None, {}) is None
    assert resolve_data_dir("", {"AETHERFALL_DATA_DIR": ""}) is None


def test_overlay_adds_and_replaces_entries(tmp_path):
    mod = write_mod(tmp_path, {
        "enemies.json": NEW_ENEMY,
        "items.json": {"health_potion": {
            "name": "Health Potion", "kind": "potion", "heal": 99,
            "color": [1, 2, 3],
        }},
    })
    assert set_data_dir(mod) == []
    assert data_dir() == mod
    enemies = load_enemy_templates()
    assert enemies["moss_sprite"]["hp"] == 8       # added
    assert "cave_bat" in enemies                   # bundled kept
    items = load_item_templates()
    assert items["health_potion"]["heal"] == 99    # replaced
    assert "short_bow" in items                    # bundled kept
    # Files the mod does not provide fall back to bundled data.
    merged, errors = load_data_file("traps.json", mod_dir=mod)
    assert errors == [] and "spike_trap" in merged


def test_env_var_selects_mod(tmp_path, monkeypatch):
    mod = write_mod(tmp_path, {"enemies.json": NEW_ENEMY})
    monkeypatch.setenv("AETHERFALL_DATA_DIR", str(mod))
    assert data_dir() == mod
    assert "moss_sprite" in load_enemy_templates()


def test_missing_data_dir_is_graceful(tmp_path):
    errors = set_data_dir(tmp_path / "nope")
    assert errors and "not found" in errors[0]
    assert data_dir() is None
    assert "cave_bat" in load_enemy_templates()  # bundled still loads


def test_malformed_mod_file_is_ignored_not_fatal(tmp_path):
    mod = write_mod(tmp_path, {
        "enemies.json": "{not json",
        "items.json": '["not", "an", "object"]',
    })
    set_data_dir(mod)
    enemies = load_enemy_templates()
    assert "cave_bat" in enemies
    assert load_item_templates()["health_potion"]["heal"] == 15
    joined = " ".join(data_errors())
    assert "enemies.json" in joined and "invalid JSON" in joined
    assert "items.json" in joined


def test_game_generates_floor_with_mod_active(tmp_path):
    mod = write_mod(tmp_path, {"enemies.json": NEW_ENEMY})
    set_data_dir(mod)
    game = Game(seed=1234)
    assert game.enemies  # floor generated without crashing
    assert "moss_sprite" in load_enemy_templates()


def test_validate_bundled_data_is_clean():
    report = validate_data_dir(bundled_data_dir())
    assert report.ok, report.lines()
    assert report.files_checked == len(DATA_FILES)
    assert report.entries_checked > 30


def test_validate_example_mod_is_clean():
    report = validate_data_dir(EXAMPLE_MOD)
    assert report.ok, report.lines()
    assert report.files_checked == 2


def test_validate_missing_and_non_folder(tmp_path):
    assert not validate_data_dir(tmp_path / "nope").ok
    a_file = tmp_path / "file.json"
    a_file.write_text("{}", encoding="utf-8")
    report = validate_data_dir(a_file)
    assert not report.ok and "not a folder" in report.errors[0]


def test_validate_reports_schema_and_cross_ref_errors(tmp_path):
    mod = write_mod(tmp_path, {
        "enemies.json": {"broken": {
            "name": "", "hp": -1, "attack": "lots", "defense": -2,
            "speed": 0, "tier": 9, "color": [300, 0],
            "status_on_hit": "nonexistent_status",
        }},
        "items.json": {"odd": {"name": "Odd", "kind": "hat",
                                "color": [0, 0, 0]}},
        "mystery.json": {"x": {}},
    })
    report = validate_data_dir(mod)
    assert not report.ok
    joined = "\n".join(report.errors)
    for fragment in ("enemies.json:broken", "'tier'", "'color'",
                     "unknown status", "items.json:odd", "'kind'"):
        assert fragment in joined, fragment
    assert any("mystery.json" in w for w in report.warnings)


def test_validate_mod_added_status_satisfies_cross_ref(tmp_path):
    mod = write_mod(tmp_path, {
        "status_effects.json": {"chill": {
            "name": "Chill", "duration": 2, "damage_per_turn": 1,
        }},
        "enemies.json": {"frost_sprite": {
            **NEW_ENEMY["moss_sprite"], "name": "Frost Sprite",
            "status_on_hit": "chill",
        }},
    })
    assert validate_data_dir(mod).ok


def test_cli_flags_parse():
    args = parse_cli_args(["--data-dir", "some/mod"])
    assert args.data_dir == "some/mod"
    assert args.validate_data is None
    assert parse_cli_args(["--validate-data"]).validate_data == ""
    assert parse_cli_args(
        ["--validate-data", "some/mod"]
    ).validate_data == "some/mod"
    assert parse_cli_args([]).data_dir is None


def test_validate_data_cli_exit_codes(tmp_path, capsys):
    assert main(["--validate-data", str(EXAMPLE_MOD)]) == 0
    assert "OK:" in capsys.readouterr().out
    bad = write_mod(tmp_path, {"enemies.json": "{broken"})
    assert main(["--validate-data", str(bad)]) == 1
    out = capsys.readouterr().out
    assert "FAILED:" in out and "invalid JSON" in out
    # No path: validates the --data-dir folder.
    assert main(["--data-dir", str(EXAMPLE_MOD),
                 "--validate-data"]) == 0
    capsys.readouterr()
    # No path and no mod: validates bundled data.
    assert main(["--validate-data"]) == 0
    capsys.readouterr()


def test_example_mod_files_exist_and_overlay(tmp_path):
    assert (EXAMPLE_MOD / "README.md").is_file()
    set_data_dir(EXAMPLE_MOD)
    assert load_enemy_templates()["moss_sprite"]["name"] == "Moss Sprite"
    assert load_item_templates()["health_potion"]["heal"] == 20
    assert (REPO_ROOT / "docs" / "MODDING.md").is_file()
