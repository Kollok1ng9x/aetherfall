"""Profile bundle sync: export/import/verify, checksums, safety."""

import json
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core import profile_bundle
from aetherfall.core.profile_bundle import (
    ProfileBundleError,
    build_bundle_data,
    content_checksum,
    default_bundle_path,
    default_profile_paths,
    export_profile_bundle,
    import_profile_bundle,
    load_profile_bundle,
    validate_bundle_data,
    verify_profile_bundle,
)
from aetherfall.keybindings import DEFAULT_KEYBINDINGS
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    handle_key,
    overlay_panel_rect,
    parse_cli_args,
    run_profile_cli,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield
    # No pygame.quit(): later modules rely on the display staying set.


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def profile_paths(root):
    return {
        "savegame": root / "savegame.json",
        "records": root / "records.json",
        "history": root / "history.json",
        "settings": root / "settings.json",
        "keybindings": root / "keybindings.json",
        "profile": root / "profile.json",
    }


def seed_profile(root):
    paths = profile_paths(root)
    write_json(paths["savegame"], {"format": "aetherfall-save", "seed": 42})
    write_json(paths["records"], {"format": "aetherfall-records", "records": {}})
    write_json(paths["settings"], {"palette": "colorblind"})
    write_json(paths["profile"], {"runs": 7})
    return paths


# -- export -----------------------------------------------------------------


def test_export_bundles_existing_files_with_checksums(tmp_path):
    paths = seed_profile(tmp_path / "machine-a")
    bundle = tmp_path / "bundle.json"
    report = export_profile_bundle(
        bundle, paths, app_version="9.9.9",
        exported_at="2026-12-19T20:52:03+00:00",
    )
    assert report.action == "exported"
    assert report.files == ("savegame", "records", "settings", "profile")
    data = json.loads(bundle.read_text(encoding="utf-8"))
    assert data["format"] == "aetherfall-profile-bundle"
    assert data["version"] == 1
    assert data["app_version"] == "9.9.9"
    entry = data["files"]["settings"]
    assert entry["content"] == {"palette": "colorblind"}
    assert entry["sha256"] == content_checksum(entry["content"])
    assert entry["bytes"] == len(
        json.dumps(
            entry["content"], sort_keys=True, separators=(",", ":")
        ).encode()
    )
    assert verify_profile_bundle(bundle).files == report.files


def test_export_with_no_profile_files_refuses(tmp_path):
    with pytest.raises(ProfileBundleError, match="No profile files"):
        export_profile_bundle(
            tmp_path / "bundle.json", profile_paths(tmp_path)
        )
    assert not (tmp_path / "bundle.json").exists()


def test_export_corrupt_profile_file_named_not_dropped(tmp_path):
    paths = seed_profile(tmp_path)
    paths["records"].write_text("{not json", encoding="utf-8")
    with pytest.raises(ProfileBundleError, match="best-run records"):
        export_profile_bundle(tmp_path / "bundle.json", paths)
    assert not (tmp_path / "bundle.json").exists()


def test_export_non_object_and_duplicate_keys_rejected(tmp_path):
    paths = profile_paths(tmp_path)
    paths["settings"].write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ProfileBundleError, match="JSON object"):
        export_profile_bundle(tmp_path / "b.json", paths)
    paths["settings"].write_text('{"a": 1, "a": 2}', encoding="utf-8")
    with pytest.raises(ProfileBundleError, match="duplicate key"):
        export_profile_bundle(tmp_path / "b.json", paths)


def test_export_destination_cannot_be_a_profile_file(tmp_path):
    paths = seed_profile(tmp_path)
    with pytest.raises(ProfileBundleError, match="itself"):
        export_profile_bundle(paths["records"], paths)


def test_export_unknown_key_rejected(tmp_path):
    with pytest.raises(ProfileBundleError, match="Unknown profile"):
        build_bundle_data({"../../etc/passwd": tmp_path / "x.json"})


# -- import -----------------------------------------------------------------


def test_import_round_trip_to_fresh_machine(tmp_path):
    source = seed_profile(tmp_path / "machine-a")
    bundle = tmp_path / "bundle.json"
    export_profile_bundle(bundle, source)
    target = profile_paths(tmp_path / "machine-b")
    report = import_profile_bundle(bundle, target)
    assert report.action == "imported"
    assert report.backups == ()
    for key in report.files:
        assert json.loads(target[key].read_text()) == json.loads(
            source[key].read_text()
        )
    # Files the bundle did not mention are not created.
    assert not target["history"].exists()
    assert not target["keybindings"].exists()


def test_import_backs_up_overwritten_and_keeps_unmentioned(tmp_path):
    source = seed_profile(tmp_path / "machine-a")
    bundle = tmp_path / "bundle.json"
    export_profile_bundle(bundle, source)
    target = profile_paths(tmp_path / "machine-b")
    write_json(target["records"], {"old": True})
    write_json(target["history"], {"keep": "me"})
    report = import_profile_bundle(bundle, target)
    backup = target["records"].with_name("records.json.pre-import.bak")
    assert report.backups == (backup,)
    assert json.loads(backup.read_text()) == {"old": True}
    assert json.loads(target["history"].read_text()) == {"keep": "me"}


def test_import_identical_files_left_alone(tmp_path):
    paths = seed_profile(tmp_path)
    bundle = tmp_path / "bundle.json"
    export_profile_bundle(bundle, paths)
    report = import_profile_bundle(bundle, paths)
    assert report.backups == ()
    assert not list(tmp_path.glob("*.pre-import.bak"))


def test_tampered_content_rejected_before_any_write(tmp_path):
    source = seed_profile(tmp_path / "machine-a")
    bundle = tmp_path / "bundle.json"
    export_profile_bundle(bundle, source)
    data = json.loads(bundle.read_text())
    data["files"]["settings"]["content"]["palette"] = "default"
    write_json(bundle, data)
    target = profile_paths(tmp_path / "machine-b")
    write_json(target["settings"], {"palette": "high_contrast"})
    with pytest.raises(ProfileBundleError, match="does not match"):
        import_profile_bundle(bundle, target)
    assert json.loads(target["settings"].read_text()) == {
        "palette": "high_contrast"
    }
    assert not target["records"].exists()


def test_tampered_manifest_rejected(tmp_path):
    paths = seed_profile(tmp_path)
    data = build_bundle_data(paths)
    data["checksum"] = "0" * 64
    with pytest.raises(ProfileBundleError, match="manifest checksum"):
        validate_bundle_data(data)


def test_unknown_bundle_file_and_wrong_format_rejected(tmp_path):
    paths = seed_profile(tmp_path)
    data = build_bundle_data(paths)
    data["files"]["evil"] = data["files"]["settings"]
    with pytest.raises(ProfileBundleError, match="unknown file"):
        validate_bundle_data(data)
    data = build_bundle_data(paths)
    data["format"] = "something-else"
    with pytest.raises(ProfileBundleError, match="Not an Aetherfall"):
        validate_bundle_data(data)
    data = build_bundle_data(paths)
    data["version"] = 99
    with pytest.raises(ProfileBundleError, match="Unsupported"):
        validate_bundle_data(data)


def test_missing_bundle_and_oversize_entry_rejected(tmp_path, monkeypatch):
    with pytest.raises(ProfileBundleError, match="No profile bundle"):
        load_profile_bundle(tmp_path / "missing.json")
    paths = seed_profile(tmp_path)
    monkeypatch.setattr(profile_bundle, "MAX_FILE_BYTES", 8)
    with pytest.raises(ProfileBundleError, match="too large"):
        build_bundle_data(paths)


def test_import_rolls_back_on_partway_failure(tmp_path, monkeypatch):
    source = seed_profile(tmp_path / "machine-a")
    bundle = tmp_path / "bundle.json"
    export_profile_bundle(bundle, source)
    target = profile_paths(tmp_path / "machine-b")
    write_json(target["savegame"], {"old": "save"})
    write_json(target["records"], {"old": "records"})
    real_write = profile_bundle._atomic_write
    calls = {"count": 0}

    def flaky(path, payload):
        calls["count"] += 1
        # Backups succeed; the second profile replace fails.
        if calls["count"] == 4:
            raise OSError("disk full")
        return real_write(path, payload)

    monkeypatch.setattr(profile_bundle, "_atomic_write", flaky)
    with pytest.raises(ProfileBundleError, match="rolled back"):
        import_profile_bundle(bundle, target)
    assert json.loads(target["savegame"].read_text()) == {"old": "save"}
    assert json.loads(target["records"].read_text()) == {"old": "records"}


def test_default_paths_honor_env_and_slots(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFALL_SAVE_PATH", str(tmp_path / "s.json"))
    monkeypatch.setenv("AETHERFALL_PROFILE_BUNDLE", str(tmp_path / "b.json"))
    monkeypatch.delenv("AETHERFALL_RECORDS", raising=False)
    paths = default_profile_paths()
    assert paths["savegame"] == tmp_path / "s.json"
    assert paths["savegame_slot2"] == tmp_path / "savegame-slot2.json"
    assert paths["records"].name == "records.json"
    assert paths["records"].parent.name == ".aetherfall"
    assert default_bundle_path() == tmp_path / "b.json"


# -- CLI --------------------------------------------------------------------


def test_cli_export_verify_import(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    paths = seed_profile(home)
    for env, key in [
        ("AETHERFALL_SAVE_PATH", "savegame"),
        ("AETHERFALL_RECORDS", "records"),
        ("AETHERFALL_HISTORY", "history"),
        ("AETHERFALL_SETTINGS", "settings"),
        ("AETHERFALL_KEYBINDINGS", "keybindings"),
        ("AETHERFALL_PROFILE", "profile"),
    ]:
        monkeypatch.setenv(env, str(paths[key]))
    bundle = tmp_path / "bundle.json"
    args = parse_cli_args(["--export-profile", str(bundle)])
    assert run_profile_cli(args) == 0
    assert "exported" in capsys.readouterr().out
    assert run_profile_cli(parse_cli_args(["--verify-profile", str(bundle)])) == 0
    # Wipe a file, import restores it; a bad bundle exits 1.
    paths["settings"].unlink()
    assert run_profile_cli(parse_cli_args(["--import-profile", str(bundle)])) == 0
    assert json.loads(paths["settings"].read_text()) == {
        "palette": "colorblind"
    }
    assert run_profile_cli(
        parse_cli_args(["--import-profile", str(tmp_path / "nope.json")])
    ) == 1
    assert "failed" in capsys.readouterr().out
    assert run_profile_cli(parse_cli_args([])) is None


def test_cli_sync_flags_are_mutually_exclusive():
    with pytest.raises(SystemExit):
        parse_cli_args(["--export-profile", "--import-profile", "x.json"])


# -- in-game overlay ----------------------------------------------------------


def sync_game(tmp_path, **kwargs):
    root = tmp_path / "profile"
    paths = seed_profile(root)
    game = Game(
        seed=42,
        choosing_difficulty=True,
        records_path=paths["records"],
        history_path=paths["history"],
        palette_path=paths["settings"],
        profile_bundle_path=tmp_path / "bundle.json",
        keybindings_path=paths["keybindings"],
        **kwargs,
    )
    # Point the save at the temp profile too.
    game.profile_file_paths = lambda: paths  # type: ignore[method-assign]
    return game, paths


def test_f8_overlay_export_and_confirmed_import(tmp_path):
    game, paths = sync_game(tmp_path)
    turns = game.turn_count
    handle_key(pygame.K_NUMLOCK, game)
    assert game.overlay == "sync"
    lines = game.overlay_lines()
    assert any("1  Export" in line for line in lines)
    assert any("2  Import" in line for line in lines)
    handle_key(pygame.K_1, game)
    bundle = tmp_path / "bundle.json"
    assert bundle.is_file()
    assert "exported" in game._sync_status
    # Change local records; first 2 only arms, second imports.
    write_json(paths["records"], {"changed": True})
    handle_key(pygame.K_2, game)
    assert game._sync_import_armed
    assert json.loads(paths["records"].read_text()) == {"changed": True}
    assert any("again to IMPORT" in line for line in game.overlay_lines())
    handle_key(pygame.K_2, game)
    assert not game._sync_import_armed
    assert json.loads(paths["records"].read_text()) != {"changed": True}
    assert game.turn_count == turns  # syncing is free
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None


def test_sync_overlay_in_game_and_remappable(tmp_path):
    assert DEFAULT_KEYBINDINGS["profile_sync"] == (pygame.K_NUMLOCK,)
    game, _paths = sync_game(tmp_path)
    game.choose_difficulty("normal")
    handle_key(pygame.K_NUMLOCK, game)
    assert game.overlay == "sync"
    # Other keys wait; overlay keys switch.
    handle_key(pygame.K_w, game)
    assert game.overlay == "sync"
    handle_key(pygame.K_i, game)
    assert game.overlay == "inventory"
    handle_key(pygame.K_NUMLOCK, game)
    assert game.overlay == "sync"


def test_sync_lines_fit_panel_both_text_sizes(tmp_path):
    for large_text in (False, True):
        game, _paths = sync_game(tmp_path, large_text=large_text)
        game.toggle_overlay("sync")
        game._sync_import_armed = True
        game._sync_status = "Profile bundle exported: bundle.json (4 files)."
        lines = game.overlay_lines()
        font = pygame.font.SysFont(None, 24 if large_text else 20,
                                   bold=large_text)
        (_left, _top, width, height), _spacing = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert height <= GRID_HEIGHT * TILE_SIZE
        for line in lines:
            assert font.size(line)[0] <= width - 48, line
        screen = pygame.display.get_surface()
        draw(screen, game, pygame.font.SysFont(None, 20))


def test_menu_and_help_advertise_sync(tmp_path):
    game, _paths = sync_game(tmp_path)
    assert any("NumLock sync" in line for line in game.difficulty_menu_lines())
    assert any("sync NumLock" in line for line in game.help_lines())
