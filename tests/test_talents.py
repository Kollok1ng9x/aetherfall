"""Tests for boss-kill talent choices (pick 1 of 3, pool of 12)."""

import copy
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.map_gen import FLOOR
from aetherfall.core.savegame import SaveError
from aetherfall.core.talents import (
    TALENT_ORDER,
    TALENTS,
    offer_talents,
    validate_talent_state,
)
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


def game_on_level(level, seed=42):
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    return game


def kill_boss_in_melee(game):
    boss = game.living_boss()
    assert boss is not None
    boss.hp = 1
    boss.position = (game.player.position[0] + 1, game.player.position[1])
    game.enemies = [boss]
    game.player_move(1, 0)
    assert not boss.is_alive
    return boss


def claim(game, key):
    """Force-offer and claim one talent directly."""
    game.pending_talents = [key]
    game.overlay = "talents"
    assert game.choose_talent(0)
    assert game.talents[-1] == key
    assert game.pending_talents == []
    assert game.overlay is None


def test_pool_has_twelve_unique_talents():
    assert len(TALENT_ORDER) == 12
    assert len(set(TALENT_ORDER)) == 12
    for key in TALENT_ORDER:
        assert TALENTS[key].name
        assert TALENTS[key].description


def test_offer_is_deterministic_and_excludes_owned():
    first = offer_talents(42, 5, [])
    assert first == offer_talents(42, 5, [])
    assert len(first) == 3
    assert len(set(first)) == 3
    owned = list(first)
    second = offer_talents(42, 10, owned)
    assert len(second) == 3
    assert not set(second) & set(owned)
    # Near a complete set the offer shrinks; complete offers nothing.
    assert offer_talents(42, 55, list(TALENT_ORDER[:-1])) == (
        TALENT_ORDER[-1],
    )
    assert offer_talents(42, 60, list(TALENT_ORDER)) == ()


def test_validate_talent_state():
    assert validate_talent_state(None, None) == ([], [])
    assert validate_talent_state(["might"], ["bulwark"]) == (
        ["might"],
        ["bulwark"],
    )
    for owned, pending in (
        (["nope"], []),
        (["might", "might"], []),
        ([], ["might", "bulwark", "vitality", "deadeye"]),
        (["might"], ["might"]),
        ("might", []),
        ([], [1]),
    ):
        with pytest.raises((TypeError, ValueError)):
            validate_talent_state(owned, pending)


def test_boss_kill_offers_three_and_choice_is_free_and_final():
    game = game_on_level(5)
    kill_boss_in_melee(game)
    assert game.overlay == "talents"
    assert len(game.pending_talents) == 3
    # The usual boss reward too: 6 arrows, now inside the boss chest.
    assert game.boss_chest is not None
    assert game.boss_chest["arrows"] == 6
    assert any("Choose a talent (1/2/3)" in m for m in game.log)
    lines = game.talent_lines()
    assert lines[0].startswith("Talent")
    assert any(line.startswith("1. ") for line in lines)
    # No reroll from rechecking the defeat.
    offer = list(game.pending_talents)
    game._check_boss_defeat()
    assert game.pending_talents == offer
    # Esc, overlay keys, movement, and restart all wait.
    turn_before = game.turn_count
    position_before = game.player.position
    for key in (
        pygame.K_ESCAPE,
        pygame.K_i,
        pygame.K_d,
        pygame.K_r,
        pygame.K_F1,
    ):
        handle_key(key, game)
        assert game.overlay == "talents"
        assert game.pending_talents == offer
    assert game.turn_count == turn_before
    assert game.player.position == position_before
    # Fullscreen still works while choosing.
    handle_key(pygame.K_F11, game)
    assert game.fullscreen
    assert game.overlay == "talents"
    # Choosing claims exactly the picked talent, free of turn cost.
    chosen = offer[1]
    handle_key(pygame.K_2, game)
    assert game.talents == [chosen]
    assert game.pending_talents == []
    assert game.overlay is None
    assert game.turn_count == turn_before
    assert any("Talent claimed:" in m for m in game.log)
    assert any(
        TALENTS[chosen].name in line for line in game.inventory_lines()
    )


def test_baked_in_talent_effects_apply_once():
    game = Game(seed=42)
    attack, defense = game.player.attack, game.player.defense
    max_hp, hp = game.player.max_hp, game.player.hp
    arrows = game.arrow_count()
    claim(game, "might")
    assert game.player.attack == attack + 1
    claim(game, "bulwark")
    assert game.player.defense == defense + 1
    game.player.hp = max_hp - 3
    claim(game, "vitality")
    assert game.player.max_hp == max_hp + 6
    assert game.player.hp == hp + 3  # healed 6, capped by new max
    claim(game, "deep_quiver")
    assert game.arrow_count() == arrows + 6
    claim(game, "thorn_skin")
    assert game.player.affix_thorns_damage == 1
    # Thorn skin reflects flat damage to a melee attacker.
    attacker = Fighter(
        name="Goblin", hp=10, max_hp=10, attack=5, defense=0, speed=5,
        position=(0, 0),
    )
    message = resolve_attack(attacker, game.player)
    assert attacker.hp == 9
    assert "Thorns bite" in message


def test_derived_talent_effects():
    game = Game(seed=42, companion=False)
    # Deadeye + Longshot: bow damage and range.
    base_damage = game.bow().damage
    base_range = game.bow().range
    claim(game, "deadeye")
    claim(game, "longshot")
    assert game.bow().range == base_range + 1
    enemy = Fighter(
        name="Target", hp=30, max_hp=30, attack=1, defense=0, speed=5,
        position=(game.player.position[0] + 3, game.player.position[1]),
        key="goblin_skirmisher",
    )
    for x in range(game.player.position[0], enemy.position[0] + 1):
        game.grid[game.player.position[1]][x] = FLOOR
    game.enemies = [enemy]
    game._update_fov()
    game.shoot()
    expected = base_damage + game.class_settings.bow_damage_bonus + 1
    # Plus the poison tick at the start of the enemy phase.
    assert enemy.hp == 30 - expected - 1
    # Field Medic: potion heals 15 + 4.
    claim(game, "field_medic")
    game.enemies = []
    game.player.hp = 10
    game.inventory = {"health_potion": 1, "arrows": 6}
    game.use_potion()
    assert game.player.hp == 29
    assert any("Field Medic adds 4 HP" in m for m in game.log)
    # Swift Cooldowns: dash ready one turn sooner than baseline.
    claim(game, "swift_cooldowns")
    turn_before = game.turn_count
    assert game.begin_dash()
    # Find a clear dash direction.
    dashed = False
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if game.dash(dx, dy):
            dashed = True
            break
    assert dashed
    # Baseline dash cooldown is 5: ready at use_turn + 6; talent -1.
    assert game.ability_ready_turn["dash"] == turn_before + 5


def test_descend_talents_and_bloodlust_and_sight():
    game = Game(seed=42)
    claim(game, "second_wind")
    claim(game, "deep_quiver")
    claim(game, "bloodlust")
    # Bloodlust heals 1 per foe that falls.
    game.player.hp = game.player.max_hp - 5
    foe = Fighter(
        name="Rat", hp=0, max_hp=5, attack=1, defense=0, speed=5,
        position=(game.player.position[0] + 2, game.player.position[1]),
    )
    game.enemies = [foe]
    game._record_kills()
    assert game.player.hp == game.player.max_hp - 4
    assert any("Bloodlust restores 1 HP" in m for m in game.log)
    game._record_kills()  # exactly once
    assert game.player.hp == game.player.max_hp - 4
    # Descend: +3 extra heal and +2 arrows.
    game.enemies = []
    game.player.position = game.stairs
    game.player.hp = game.player.max_hp - 10
    arrows = game.arrow_count()
    game.descend()
    assert game.level == 2
    # Normal descend heal is 3; Second Wind adds 3.
    assert game.player.hp == game.player.max_hp - 4
    assert game.arrow_count() == arrows + 2
    # Aether Sight widens the field of view by one tile.
    claim(game, "aether_sight")
    game.grid = [[FLOOR] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
    game.player.position = (GRID_WIDTH // 2, GRID_HEIGHT // 2)
    game.floor_event = None
    game._update_fov()
    assert (game.player.position[0] + 9, game.player.position[1]) in (
        game.visible
    )


def test_complete_set_offers_nothing_and_last_talent_offers_one():
    game = game_on_level(5)
    game.talents = list(TALENT_ORDER[:-1])
    kill_boss_in_melee(game)
    assert game.pending_talents == [TALENT_ORDER[-1]]
    assert game.overlay == "talents"

    game = game_on_level(5)
    game.talents = list(TALENT_ORDER)
    kill_boss_in_melee(game)
    assert game.pending_talents == []
    assert game.overlay is None
    assert any("mastered every talent" in m for m in game.log)


def test_death_clears_pending_choice():
    game = game_on_level(5)
    kill_boss_in_melee(game)
    assert game.pending_talents
    game.player.hp = 0
    game._announce_death()
    assert game.pending_talents == []
    assert game.overlay is None


def test_save_load_pending_and_owned_without_double_apply():
    game = game_on_level(5)
    claim(game, "might")
    attack_after_claim = game.player.attack
    kill_boss_in_melee(game)
    # The boss kill also awards XP; any level-up growth is part of
    # the saved fighter from here on.
    attack_after_claim = game.player.attack
    offer = list(game.pending_talents)
    assert "might" not in offer
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.talents == ["might"]
    assert loaded.pending_talents == offer
    assert loaded.overlay == "talents"
    # Baked Might rode in the saved fighter; loading did not re-add it.
    assert loaded.player.attack == attack_after_claim
    # The resumed choice is the same offer, claimable after load.
    handle_key(pygame.K_1, loaded)
    assert loaded.talents == ["might", offer[0]]
    assert loaded.overlay is None
    # Legacy saves without the fields load with no talents.
    data = copy.deepcopy(game.to_save_data())
    del data["talents"]
    del data["pending_talents"]
    legacy = Game.from_save_data(data)
    assert legacy.talents == []
    assert legacy.pending_talents == []
    assert legacy.overlay is None
    # Corrupt talent state is rejected, not silently dropped.
    for field, value in (
        ("talents", ["nope"]),
        ("talents", ["might", "might"]),
        ("pending_talents", ["might"]),
        ("pending_talents", list(TALENT_ORDER[:4])),
    ):
        data = copy.deepcopy(game.to_save_data())
        data[field] = value
        with pytest.raises(SaveError):
            Game.from_save_data(data)


def test_new_run_resets_talents_and_opening_log_advertises():
    game = Game(seed=42, choosing_difficulty=True)
    game.talents = ["might"]
    game.pending_talents = ["bulwark"]
    assert game.choose_difficulty("normal")
    assert game.talents == []
    assert game.pending_talents == []
    # Help panel is at its large-text fit limit; the opening log
    # and the choice overlay itself carry the talent wording.
    assert any("1 of 3 run-long talents" in m for m in game.log)


@pytest.mark.parametrize("large_text", [False, True])
def test_talent_overlay_fits_and_draws(large_text):
    game = game_on_level(5)
    game.large_text = large_text
    game.talents = list(TALENT_ORDER[:6])
    kill_boss_in_melee(game)
    lines = game.talent_lines()
    pygame.init()
    font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=large_text
    )
    (left, top, width, height), _spacing = overlay_panel_rect(
        lines, large_text=large_text
    )
    assert 0 <= left and left + width <= GRID_WIDTH * TILE_SIZE
    assert 0 <= top and top + height <= GRID_HEIGHT * TILE_SIZE
    for line in lines:
        assert font.size(line)[0] <= width - 48, line
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    for renderer in ("sprites", "shapes"):
        draw(screen, game, pygame.font.SysFont(None, 20), renderer=renderer)
