"""Meta-progression: lifetime profile, unlockable starting perks."""

import json

import pygame
import pytest

from aetherfall.core.meta import (
    PERK_ORDER,
    PERKS,
    ProfileStats,
    active_perk,
    derive_profile,
    load_profile,
    profile_from_data,
    profile_to_data,
    save_profile,
    select_perk,
    unlocked_perks,
    with_run,
)
from aetherfall.core.records import (
    BestRecord,
    PastRun,
    append_history,
    load_records,
    update_record,
)
from aetherfall.core.savegame import SaveError
from aetherfall.keybindings import DEFAULT_KEYBINDINGS, apply_keybinding_overrides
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
)


@pytest.fixture(autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT))
    yield


def rich_profile(**overrides):
    base = {"runs": 6, "kills": 120, "turns": 900, "deepest": 6}
    base.update(overrides)
    return ProfileStats(**base)


# -- pure profile/perk rules -------------------------------------------------


def test_perks_unlock_from_lifetime_totals_in_order():
    assert unlocked_perks(ProfileStats()) == ()
    assert unlocked_perks(ProfileStats(runs=1)) == ("trail_rations",)
    profile = ProfileStats(runs=5, kills=25, deepest=5)
    assert unlocked_perks(profile) == (
        "trail_rations",
        "sturdy_frame",
        "deep_quiver",
        "smoke_pouch",
        "keen_edge",
    )
    assert unlocked_perks(rich_profile()) == PERK_ORDER


def test_stored_unlock_is_never_relocked():
    profile = ProfileStats(unlocked=("ward_charm",))
    assert "ward_charm" in unlocked_perks(profile)


def test_with_run_folds_totals_and_reports_new_unlocks_once():
    profile, newly = with_run(
        ProfileStats(),
        depth=3,
        kills=9,
        turns=40,
        difficulty="normal",
        hero_class="warden",
    )
    assert (profile.runs, profile.kills, profile.turns, profile.deepest) == (
        1,
        9,
        40,
        3,
    )
    assert profile.difficulty_runs == {"normal": 1}
    assert profile.class_runs == {"warden": 1}
    assert newly == ("trail_rations", "sturdy_frame")
    again, newly_again = with_run(profile, depth=2, kills=1, turns=5)
    assert newly_again == ()
    assert again.deepest == 3  # deepest never goes down


def test_select_locked_or_unknown_perk_refused():
    assert select_perk(ProfileStats(), "keen_edge") is None
    assert select_perk(rich_profile(), "nope") is None
    chosen = select_perk(rich_profile(perks_enabled=False), "keen_edge")
    assert chosen.selected_perk == "keen_edge"
    assert chosen.perks_enabled is True  # picking enables
    assert active_perk(chosen) is PERKS["keen_edge"]
    off = select_perk(chosen, None)
    assert active_perk(off) is None


def test_derive_profile_from_history_and_records():
    history = [
        PastRun("normal", depth=4, kills=10, turns=50, hero_class="warden"),
        PastRun("hard", depth=2, kills=3, turns=20),
    ]
    records = {"story": BestRecord(depth=7, kills=30)}
    profile = derive_profile(records, history)
    assert profile.runs == 2
    assert profile.kills == 13
    assert profile.turns == 70
    assert profile.deepest == 7  # records count toward deepest
    assert profile.difficulty_runs == {"normal": 1, "hard": 1}
    assert profile.class_runs == {"warden": 1, "wanderer": 1}
    assert "keen_edge" in unlocked_perks(profile)
    # Records with no history still prove one finished run.
    assert derive_profile(records, []).runs == 1
    assert derive_profile({}, []).runs == 0


def test_profile_data_roundtrip_and_corrupt_fields_degrade():
    profile = rich_profile(
        difficulty_runs={"normal": 4},
        class_runs={"warden": 2},
        selected_perk="deep_quiver",
    )
    assert profile_from_data(profile_to_data(profile)) == profile
    assert profile_from_data("junk") is None
    assert profile_from_data({"profile": "junk"}) is None
    messy = profile_from_data(
        {
            "profile": {
                "runs": -3,
                "kills": "many",
                "deepest": 4,
                "unlocked": ["keen_edge", "bogus", 7],
                "selected_perk": "ward_charm",  # locked -> cleared
                "perks_enabled": "yes",
                "difficulty_runs": {"normal": 2, "nightmare": 9},
            }
        }
    )
    assert messy.runs == 0 and messy.kills == 0 and messy.deepest == 4
    assert messy.selected_perk is None
    assert messy.perks_enabled is True
    assert messy.difficulty_runs == {"normal": 2}
    assert "keen_edge" in unlocked_perks(messy)


def test_profile_file_save_load_and_missing_derives(tmp_path):
    path = tmp_path / "profile.json"
    profile = rich_profile(selected_perk="trail_rations")
    assert save_profile(path, profile)
    assert load_profile(path) == profile
    path.write_text("{corrupt", encoding="utf-8")
    derived = load_profile(
        path,
        records={"normal": BestRecord(depth=3, kills=5)},
        history=[PastRun("normal", depth=3, kills=5, turns=10)],
    )
    assert derived.runs == 1 and derived.deepest == 3


# -- game integration --------------------------------------------------------


def test_no_profile_no_perk_classic_start():
    game = Game(seed=42)
    assert game.run_perk is None
    assert game.player.max_hp == 40
    assert game.inventory["health_potion"] == 1
    # Death without a tracked profile updates nothing.
    game.player.hp = 0
    game._announce_death()
    assert game.profile.runs == 0
    assert "Unlocked" not in game.run_summary()


@pytest.mark.parametrize(
    "perk,check",
    [
        ("trail_rations", lambda g: g.inventory["health_potion"] == 2),
        ("sturdy_frame", lambda g: g.player.max_hp == 42 and g.player.hp == 42),
        ("deep_quiver", lambda g: g.inventory["arrows"] == 18),
        ("smoke_pouch", lambda g: g.inventory.get("smoke_bomb") == 1),
        ("keen_edge", lambda g: g.player.attack == 9),
        ("ward_charm", lambda g: g.player.stun_immunity == 1),
    ],
)
def test_each_perk_applies_exactly_its_bonus(perk, check):
    profile = select_perk(rich_profile(), perk)
    game = Game(seed=42, profile=profile)
    assert game.run_perk.key == perk
    assert check(game)


def test_perk_never_changes_the_dungeon():
    plain = Game(seed=1234)
    perked = Game(
        seed=1234, profile=select_perk(rich_profile(), "keen_edge")
    )
    assert perked.grid == plain.grid
    assert perked.stairs == plain.stairs
    assert [e.position for e in perked.enemies] == [
        e.position for e in plain.enemies
    ]
    assert [i.position for i in perked.items] == [
        i.position for i in plain.items
    ]


def test_toggle_off_keeps_selection_but_classic_start():
    profile = select_perk(rich_profile(), "sturdy_frame")
    game = Game(seed=42, choosing_difficulty=True, profile=profile)
    assert game.player.max_hp == 42  # menu preview carries it
    assert game.toggle_meta_perks() is False
    assert game.player.max_hp == 40  # preview rebuilt classic
    assert game.profile.selected_perk == "sturdy_frame"  # remembered
    assert game.toggle_meta_perks() is True
    assert game.player.max_hp == 42


def test_profile_overlay_pick_lock_and_off_via_keys(tmp_path):
    path = tmp_path / "profile.json"
    game = Game(
        seed=42,
        choosing_difficulty=True,
        profile=ProfileStats(runs=1),
        profile_path=path,
    )
    handle_key(pygame.K_SLASH, game)
    assert game.overlay == "profile"
    turns = game.turn_count
    handle_key(pygame.K_5, game)  # keen edge, locked
    assert game.profile.selected_perk is None
    assert any("locked" in line for line in game.log)
    handle_key(pygame.K_1, game)  # trail rations
    assert game.profile.selected_perk == "trail_rations"
    assert game.inventory["health_potion"] == 2  # preview rebuilt
    assert load_profile(path).selected_perk == "trail_rations"
    handle_key(pygame.K_0, game)  # off
    assert game.profile.selected_perk is None
    assert game.inventory["health_potion"] == 1
    handle_key(pygame.K_SLASH, game)  # master toggle, stays open
    assert game.overlay == "profile"
    assert game.profile.perks_enabled is False
    handle_key(pygame.K_ESCAPE, game)
    assert game.overlay is None
    assert game.turn_count == turns  # all free


def test_death_updates_profile_unlocks_and_persists(tmp_path):
    records_path = tmp_path / "records.json"
    game = Game(seed=11, records_path=records_path)
    game.level, game.enemies_defeated, game.turn_count = 3, 9, 40
    game.player.hp = 0
    game._announce_death()
    game._announce_death()  # exactly once
    assert game.profile.runs == 1
    assert game.profile.kills == 9
    assert "Unlocked starting perks: Trail Rations, Sturdy Frame" in (
        game.run_summary()
    )
    saved = load_profile(tmp_path / "profile.json")
    assert saved.runs == 1 and saved.deepest == 3
    # Records file keeps its old shape (no meta section injected).
    assert "meta" not in json.loads(records_path.read_text())
    assert load_records(records_path)["normal"].depth == 3
    # Next launch: profile loads, perk pickable.
    fresh = Game(seed=12, choosing_difficulty=True, records_path=records_path)
    assert fresh.profile.runs == 1
    assert fresh.choose_meta_perk("sturdy_frame")
    assert fresh.player.max_hp == 42


def test_pre_meta_install_derives_profile_from_history(tmp_path):
    records_path = tmp_path / "records.json"
    update_record(records_path, "normal", depth=5, kills=20)
    append_history(
        tmp_path / "history.json", "normal", depth=5, kills=20, turns=80
    )
    game = Game(seed=3, choosing_difficulty=True, records_path=records_path)
    assert game.profile.runs == 1
    assert game.profile.deepest == 5
    assert game.choose_meta_perk("keen_edge")
    assert game.player.attack == 9


def test_save_load_keeps_run_perk_and_rejects_unknown(tmp_path):
    profile = select_perk(rich_profile(), "deep_quiver")
    game = Game(seed=42, profile=profile, profile_path=tmp_path / "p.json")
    data = game.to_save_data()
    assert data["meta_perk"] == "deep_quiver"
    loaded = Game.from_save_data(json.loads(json.dumps(data)))
    assert loaded._run_perk_key == "deep_quiver"
    assert loaded.inventory["arrows"] == 18
    # Old save without the field loads as classic start.
    del data["meta_perk"]
    assert Game.from_save_data(data)._run_perk_key is None
    data["meta_perk"] = "god_mode"
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_restart_carries_profile_and_selection():
    profile = select_perk(rich_profile(), "trail_rations")
    game = Game(seed=42, profile=profile)
    fresh = handle_key(pygame.K_r, game)
    assert fresh.profile == profile
    assert fresh.choosing_difficulty
    assert fresh.inventory["health_potion"] == 2


def test_tutorial_ignores_perk_then_real_run_gets_it():
    profile = select_perk(rich_profile(), "sturdy_frame")
    game = Game(seed=42, tutorial=True, profile=profile)
    assert game.player.max_hp == 40
    game.skip_tutorial()
    assert game.player.max_hp == 42


def test_menu_and_profile_lines_fit_both_text_sizes():
    for large in (False, True):
        game = Game(
            seed=42,
            choosing_difficulty=True,
            large_text=large,
            profile=rich_profile(selected_perk="ward_charm"),
        )
        assert any("Perk: Ward Charm" in l for l in game.difficulty_menu_lines())
        lines = game.profile_lines()
        font = pygame.font.SysFont(None, 24 if large else 20, bold=large)
        (_l, _t, width, height), _spacing = overlay_panel_rect(
            lines, large_text=large
        )
        assert height <= GRID_HEIGHT * TILE_SIZE
        for line in lines:
            assert font.size(line)[0] <= width - 48, line
        game.overlay = "profile"
        screen = pygame.Surface(
            (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
        )
        draw(screen, game, pygame.font.SysFont(None, 20))


def test_profile_action_remappable_and_cli_flags():
    assert DEFAULT_KEYBINDINGS["profile"] == (pygame.K_SLASH,)
    bindings, errors = apply_keybinding_overrides({"profile": "y"})
    assert errors == []
    game = Game(seed=42, keybindings=bindings)
    handle_key(pygame.K_y, game)
    assert game.overlay == "profile"
    assert parse_cli_args([]).meta_perks is None
    assert parse_cli_args(["--no-meta-perks"]).meta_perks is False
    assert parse_cli_args(["--perk", "keen_edge"]).perk == "keen_edge"
    with pytest.raises(SystemExit):
        parse_cli_args(["--perk", "god_mode"])


def test_cli_overrides_apply_and_persist(tmp_path):
    path = tmp_path / "profile.json"
    save_profile(path, rich_profile())
    game = Game(
        seed=42, profile_path=path, meta_perk="smoke_pouch", meta_perks=False
    )
    assert game.run_perk is None  # toggle wins over selection
    assert game.inventory.get("smoke_bomb", 0) == 0
    saved = load_profile(path)
    assert saved.selected_perk == "smoke_pouch"
    assert saved.perks_enabled is False
