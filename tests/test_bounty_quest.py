"""Bounty floor quest: roll gating, marking, kill, save, markers."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.i18n import STRINGS, translate
from aetherfall.core.minimap import marker_points
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.quests import FloorQuest, choose_quest, quest_from_dict
from aetherfall.core.savegame import SaveError
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, TILE_SIZE, Game
from aetherfall.sprites import draw_fighter, draw_minimap, minimap_rect


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def _bounty_floor(seed=6, level=6):
    """A game regenerated onto a level where seed 6 rolls a bounty."""
    game = Game(seed=seed)
    game.level = level
    game._generate_level()
    assert game.quest is not None and game.quest.kind == "bounty"
    return game


def _marked_game():
    """A level-1 game with a hand-marked bounty (fast unit setup)."""
    game = Game(seed=1234)
    target = game.enemies[0]
    target.is_elite = True
    target.is_bounty = True
    game.quest = FloorQuest(
        kind="bounty",
        last_hp=game.player.hp,
        target_name=target.name,
    )
    return game, target


# -- the roll -------------------------------------------------------------


def test_bounty_rolls_only_when_an_elite_spawned():
    base = {
        "level": 5, "enemy_count": 5, "has_vault": True,
        "has_merchant": True, "hero_hp": 40,
    }
    without_elite = {
        choose_quest(seed=s, has_elite=False, **base).kind
        for s in range(200)
    }
    assert "bounty" not in without_elite
    with_elite = {
        choose_quest(seed=s, has_elite=True, **base).kind
        for s in range(200)
    }
    assert "bounty" in with_elite


def test_bounty_reward_follows_the_kill_quest_scale():
    quest = FloorQuest(kind="bounty", target_name="Elite Cave Bat")
    assert quest.title == "Bounty: Elite Cave Bat"
    assert quest.reward_label(gold_available=True) == "25 gold"
    assert quest.reward_label(gold_available=False) == "a health potion"
    text = quest.hud_text(enemies_left=3, gold_available=True)
    assert text == (
        "Quest: Bounty: Elite Cave Bat — reward 25 gold."
    )
    # No target name saved (older/hand-built quest): generic title.
    assert FloorQuest(kind="bounty").title == "Bounty hunt"


# -- generation marking ---------------------------------------------------


def test_generation_marks_exactly_one_real_elite():
    game = _bounty_floor()
    targets = [e for e in game.enemies if e.is_bounty]
    assert len(targets) == 1
    target = targets[0]
    assert target.is_elite and target.is_alive
    assert game.quest.target_name == target.name
    assert game.bounty_target() is target
    # Deterministic: the same seed marks the same elite.
    again = _bounty_floor()
    twin = [e for e in again.enemies if e.is_bounty]
    assert len(twin) == 1
    assert twin[0].name == target.name
    assert twin[0].position == target.position


def test_bounty_mark_never_shifts_spawns(monkeypatch):
    """Same seed, bounty vs another quest: identical floor.

    The quest roll and the target pick run on their own streams,
    so enemies (kinds, positions, elite rolls, affixes, stats),
    items, and layout are byte-identical either way — only the
    mark itself differs.
    """
    import aetherfall.main as main_module

    def snapshot(kind):
        def forced(**kwargs):
            return FloorQuest(kind=kind, last_hp=kwargs["hero_hp"])

        monkeypatch.setattr(main_module, "choose_quest", forced)
        game = Game(seed=6)
        game.level = 6
        game._generate_level()
        monkeypatch.undo()
        return game

    def floor_state(game):
        return (
            game.grid,
            [
                (
                    e.key, e.position, e.is_elite, e.elite_affix,
                    e.hp, e.max_hp, e.attack, e.defense,
                )
                for e in game.enemies
            ],
            [(i.key, i.position) for i in game.items],
            game.stairs,
        )

    bounty_game = snapshot("bounty")
    plain_game = snapshot("clear_floor")
    assert floor_state(bounty_game) == floor_state(plain_game)
    # The bounty run marked exactly one of those identical elites,
    # with its stats untouched (same tuple as the plain run).
    marked = [e for e in bounty_game.enemies if e.is_bounty]
    assert len(marked) == 1
    assert not any(e.is_bounty for e in plain_game.enemies)


# -- completion -----------------------------------------------------------


def test_only_the_marked_elite_pays_the_bounty():
    game, target = _marked_game()
    other = game.enemies[1]
    other.is_elite = True
    before = game.gold
    other.hp = 0
    game._update_quest()
    assert game.quest.state == "active"
    assert game.gold == before
    target.hp = 0
    game._update_quest()
    assert game.quest.state == "done"
    assert game.gold == before + 25
    assert game.run_stats.gold_earned >= 25
    assert any(
        line.startswith("Quest complete: Bounty:") for line in game.log
    )
    game._update_quest()  # never pays twice
    assert game.gold == before + 25


def test_bounty_missed_on_descend_without_penalty():
    game, _target = _marked_game()
    before = game.gold
    inventory = dict(game.inventory)
    game.player.position = game.stairs
    game.descend()
    assert game.level == 2
    assert game.gold == before
    assert game.inventory == inventory
    assert any(
        line.startswith("Quest missed: Bounty:") for line in game.log
    )


def test_bounty_announcement_is_localized():
    # Seed 1 descending 4 -> 5 lands on a bounty floor; the
    # announcement names the rolled target in every language.
    # The expected name comes from the quest itself, so the test
    # pins the localization, not which affix the seed rolls.
    for lang, template in (
        ("en", "Bounty: slay {target}"),
        ("pt", "Recompensa: abata {target}"),
        ("es", "Recompensa: abate a {target}"),
    ):
        game = Game(seed=1, lang=lang)
        game.level = 4
        game._generate_level()
        game.player.position = game.stairs
        game.descend()
        assert game.quest is not None and game.quest.kind == "bounty"
        fragment = template.format(target=game.quest.target_name)
        assert any(fragment in line for line in game.log), lang


def test_bounty_announce_string_in_all_languages():
    for lang in ("en", "pt", "es"):
        text = translate(
            lang, "quest.bounty.announce",
            target="Elite Cave Bat", reward="25 gold",
        )
        assert "Elite Cave Bat" in text
        assert "25 gold" in text
    assert STRINGS["es"]["quest.bounty.announce"] != (
        STRINGS["en"]["quest.bounty.announce"]
    )
    assert STRINGS["pt"]["quest.bounty.announce"] != (
        STRINGS["en"]["quest.bounty.announce"]
    )


# -- saves ------------------------------------------------------------------


def test_bounty_save_round_trip_mid_quest():
    game = _bounty_floor()
    target = game.bounty_target()
    assert target is not None
    data = game.to_save_data()
    loaded = Game.from_save_data(data)
    assert loaded.quest is not None
    assert loaded.quest.kind == "bounty"
    assert loaded.quest.target_name == game.quest.target_name
    loaded_target = loaded.bounty_target()
    assert loaded_target is not None
    assert loaded_target.key == target.key
    assert loaded_target.position == target.position
    assert loaded_target.is_elite
    # The bounty still pays after the reload.
    before = loaded.gold
    loaded_target.hp = 0
    loaded._update_quest()
    assert loaded.quest.state == "done"
    assert loaded.gold == before + 25


def test_bounty_save_additive_and_validated():
    game, _target = _marked_game()
    data = game.to_save_data()
    # Older saves without the fighter field load unmarked.
    for entry in data["enemies"]:
        entry.pop("is_bounty", None)
    loaded = Game.from_save_data(data)
    assert not any(e.is_bounty for e in loaded.enemies)
    # A bounty mark on a non-elite is corrupt and rejected.
    data = game.to_save_data()
    victim = next(
        entry for entry in data["enemies"] if not entry["is_elite"]
    )
    victim["is_bounty"] = True
    with pytest.raises(SaveError):
        Game.from_save_data(data)
    # The quest's target name must be text.
    with pytest.raises(TypeError):
        quest_from_dict({"kind": "bounty", "target_name": 7})
    quest = quest_from_dict({"kind": "bounty"})
    assert quest.target_name == ""


# -- markers ----------------------------------------------------------------


def test_minimap_bounty_marker_gates_on_visibility_and_life():
    game, target = _marked_game()
    assert game.minimap_markers()["bounty"] is None
    game.visible = {target.position}
    assert game.minimap_markers()["bounty"] == target.position
    # Quest no longer active: no marker even while visible.
    game.quest.state = "done"
    assert game.minimap_markers()["bounty"] is None
    game.quest.state = "active"
    target.hp = 0
    assert game.minimap_markers()["bounty"] is None


def test_bounty_crosshair_geometry_is_four_segments():
    points = marker_points("bounty", (20, 20), 5)
    assert len(points) == 8
    assert points[0] == (20, 15)  # top tick starts at the rim
    assert points[4] == (20, 25)  # bottom tick
    # Ticks point inward: each segment's second point is nearer
    # the center than its first.
    for index in range(0, 8, 2):
        outer, inner = points[index], points[index + 1]
        assert abs(inner[0] - 20) + abs(inner[1] - 20) < (
            abs(outer[0] - 20) + abs(outer[1] - 20)
        )


def test_bounty_marker_renders_on_board_and_minimap():
    game, target = _marked_game()
    target.position = (2, 2)  # keep the drawing on the test surface
    font = pygame.font.SysFont(None, 20)
    screen = pygame.Surface((200, 200))
    for mode in ("sprites", "shapes"):
        for palette in (
            PALETTE_DEFAULT, PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST,
        ):
            screen.fill((0, 0, 0))
            draw_fighter(
                screen, target, font, tile=TILE_SIZE, mode=mode,
                palette=palette,
            )
            colors = {
                screen.get_at((x, y))[:3]
                for x in range(200)
                for y in range(200)
            }
            assert semantic_color(palette, "bounty") in colors
    # Minimap: the crosshair color shows at the target's tile.
    game.visible = {target.position}
    game.explored = {target.position}
    markers = game.minimap_markers()
    assert markers["bounty"] == target.position
    panel = pygame.Surface(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + 200)
    )
    draw_minimap(
        panel,
        game.grid,
        markers,
        font,
        rect=minimap_rect(
            GRID_WIDTH, GRID_HEIGHT,
            GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE,
        ),
        mode="sprites",
    )
    colors = {
        panel.get_at((x, y))[:3]
        for x in range(panel.get_width())
        for y in range(panel.get_height())
    }
    assert semantic_color(PALETTE_DEFAULT, "minimap_bounty") in colors
