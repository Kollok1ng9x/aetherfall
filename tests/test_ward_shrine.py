"""Ward shrine (#32): placement, use, rendering, minimap, saves."""

import copy
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.blink import blink_destinations
from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    semantic_color,
    shrine_color,
)
from aetherfall.core.savegame import SaveError
from aetherfall.core.shrines import (
    Shrine,
    ShrineSettings,
    place_shrine,
    shrine_settings_from_template,
    use_ward_shrine,
    ward_benefit,
)
from aetherfall.core.status import apply_status, get_status
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
    load_enemy_templates,
    load_shrine_settings,
    load_shrine_templates,
    load_trap_templates,
    status_template,
)
from aetherfall.sprites import (
    COLOR_MINIMAP_WARD_SHRINE,
    MINIMAP_SCALE,
    draw_minimap,
    draw_shrine,
    minimap_rect,
)

BACKGROUND = (12, 12, 20)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


class FakeSounds:
    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)


def open_game():
    game = Game(seed=42)
    game.grid = [[FLOOR] * 20 for _ in range(12)]
    game.rooms = [Room(x=1, y=1, width=18, height=10)]
    game.player.position = (5, 5)
    game.enemies = []
    game.items = []
    game.traps = []
    game.doors = []
    game.shrines = []
    game.stairs = (18, 10)
    game.explored = set()
    game._update_fov()
    return game


def ward(position=(6, 5), **kw):
    values = {
        "key": "ward_shrine",
        "name": "Ward Shrine",
        "position": position,
        "color": (150, 140, 255),
        "glyph": "§",
        "effect": "ward",
        "ward_turns": 3,
    }
    values.update(kw)
    return Shrine(**values)


def hero(**kw):
    values = {
        "name": "Hero", "hp": 20, "max_hp": 40, "attack": 8,
        "defense": 2, "speed": 10,
    }
    values.update(kw)
    return Fighter(**values)


# -- data and core rules ---------------------------------------------------


def test_ward_shrine_data_and_settings_are_data_driven():
    templates = load_shrine_templates()
    entry = templates["ward_shrine"]
    assert entry["name"] == "Ward Shrine"
    assert entry["effect"] == "ward"
    assert entry["ward_turns"] == 3
    assert entry["min_level"] == 2
    assert entry["chance"] == 0.35
    settings = load_shrine_settings("ward_shrine")
    assert settings.effect == "ward"
    assert settings.ward_turns == 3
    assert settings.glyph == "§"
    # The glyph collides with nothing else on the board.
    used = set(sprites._ITEM_GLYPHS.values())
    used.update(t["glyph"] for t in load_trap_templates().values())
    used.update({"+", ">", "H", "&"})
    used.update(t["name"][:1].upper() for t in load_enemy_templates().values())
    assert settings.glyph not in used
    # Healing settings are unaffected by the ward entry.
    healing = load_shrine_settings()
    assert healing.effect == "heal" and healing.ward_turns == 0


def test_ward_settings_validation_clamps_and_falls_back():
    settings = shrine_settings_from_template(
        "ward_shrine",
        {"effect": "explode", "ward_turns": 99, "chance": 2, "glyph": "§§"},
    )
    assert settings.effect == "ward"  # invalid effect: kind default
    assert settings.ward_turns == 5  # clamped
    assert settings.chance == 1.0
    assert settings.glyph == "§"
    broken = shrine_settings_from_template(
        "ward_shrine", {"ward_turns": "many", "chance": True}
    )
    assert broken.ward_turns == 3
    assert broken.chance == 0.35
    missing = shrine_settings_from_template("ward_shrine", None)
    assert missing.name == "Ward Shrine" and missing.effect == "ward"
    # A healing entry can never steady, whatever the data says.
    healing = shrine_settings_from_template(
        "healing_shrine", {"ward_turns": 4}
    )
    assert healing.effect == "heal" and healing.ward_turns == 0


def test_core_ward_clears_negatives_steadies_once_keeps_regeneration():
    altar = ward()
    fighter = hero()
    apply_status(fighter, status_template("poison"))
    apply_status(fighter, status_template("regeneration"))
    assert ward_benefit(altar, fighter)
    outcome = use_ward_shrine(altar, fighter)
    assert outcome.spent and altar.spent
    assert outcome.cured == ("Poison",)
    assert outcome.steadied_turns == 3
    # Stored immunity is ward_turns + 1: the current turn's status
    # tick absorbs one, leaving 3 protected enemy phases.
    assert fighter.stun_immunity == 4
    assert get_status(fighter, "poison") is None
    assert get_status(fighter, "regeneration") is not None
    # Once only: re-poisoned, a spent ward does nothing.
    apply_status(fighter, status_template("poison"))
    assert not use_ward_shrine(altar, fighter).spent
    assert get_status(fighter, "poison") is not None


def test_core_ward_no_benefit_stays_ready():
    altar = ward()
    fighter = hero()
    # Nothing to clear and not steadied: the steadied grant is the
    # benefit, so this spends.
    outcome = use_ward_shrine(altar, fighter)
    assert outcome.spent and outcome.cured == ()
    assert fighter.stun_immunity == 4  # 3 phases + current-turn tick

    ready = ward()
    # Already steadied, nothing to clear: stays ready.
    assert not ward_benefit(ready, fighter)
    assert not use_ward_shrine(ready, fighter).spent
    assert not ready.spent
    # But a fresh affliction is a benefit even while steadied.
    apply_status(fighter, status_template("poison"))
    assert ward_benefit(ready, fighter)
    outcome = use_ward_shrine(ready, fighter)
    assert outcome.spent and outcome.cured == ("Poison",)
    assert fighter.stun_immunity == 4  # never lowered
    # A dead hero never spends it.
    fighter.hp = 0
    assert not use_ward_shrine(ward(), fighter).spent


def test_core_ward_clears_stun_and_frozen():
    fighter = hero()
    apply_status(fighter, status_template("frozen"))
    outcome = use_ward_shrine(ward(), fighter)
    assert outcome.cured == ("Frozen",)
    assert fighter.stun_immunity == 4  # 3 phases + current-turn tick


# -- placement in real floors ----------------------------------------------


def test_ward_placement_exclusions_and_determinism():
    for level in (2, 3, 5, 10):
        for seed in range(30):
            game = Game(seed=seed)
            game.level = level
            game._generate_level()
            wards = [s for s in game.shrines if s.effect == "ward"]
            assert len(wards) <= 1
            if not wards:
                continue
            altar = wards[0]
            occupied = {game.player.position, game.stairs}
            occupied.update(e.position for e in game.enemies)
            occupied.update(i.position for i in game.items)
            occupied.update(t.position for t in game.traps)
            occupied.update(d.position for d in game.doors)
            occupied.update(d.alcove for d in game.doors)
            occupied.update(
                s.position for s in game.shrines if s is not altar
            )
            assert altar.position not in occupied
            assert game.grid[altar.position[1]][altar.position[0]] == FLOOR
            if level % 5 == 0:
                last = game.rooms[-1]
                assert not (
                    last.x <= altar.position[0] < last.x + last.width
                    and last.y <= altar.position[1] < last.y + last.height
                )
            again = Game(seed=seed)
            again.level = level
            again._generate_level()
            assert [(s.key, s.position) for s in again.shrines] == [
                (s.key, s.position) for s in game.shrines
            ]


def test_no_ward_on_level_one_and_some_floors_from_level_two():
    for seed in range(30):
        assert all(s.effect != "ward" for s in Game(seed=seed).shrines)
    present = 0
    both = 0
    for seed in range(200):
        game = Game(seed=seed)
        game.level = 2
        game._generate_level()
        present += any(s.effect == "ward" for s in game.shrines)
        both += len(game.shrines) == 2
    # 35% chance: some floors, not every floor; both kinds coexist.
    assert 40 <= present <= 100
    assert both > 0


def test_place_ward_shrine_edge_cases():
    grid = [[FLOOR] * 12 for _ in range(12)]
    rooms = [
        Room(x=1, y=1, width=4, height=4),
        Room(x=6, y=1, width=4, height=4),
        Room(x=6, y=7, width=4, height=4),
    ]
    settings = ShrineSettings(
        key="ward_shrine", effect="ward", ward_turns=3, chance=1.0
    )
    assert place_shrine(
        grid, rooms, settings, seed=1, level=1, occupied=set()
    ) is None  # below min_level
    placed = place_shrine(
        grid, rooms, settings, seed=1, level=2, occupied=set()
    )
    assert placed is not None and placed.effect == "ward"


# -- stepping onto a ward shrine ---------------------------------------------


def test_stepping_on_ward_cures_before_poison_tick_and_steadies():
    game = open_game()
    apply_status(game.player, status_template("poison"))
    altar = ward()
    game.shrines = [altar]
    game.sounds = FakeSounds()
    hp_before = game.player.hp
    turns = game.turn_count
    game.player_move(1, 0)
    assert game.player.position == (6, 5)
    assert altar.spent
    # Cured on the step, so that turn's poison tick never lands.
    assert game.player.hp == hp_before
    assert get_status(game.player, "poison") is None
    assert game.player.stun_immunity == 3
    assert game.turn_count == turns + 1
    assert any("steadies you for 3 turns" in m for m in game.log)
    assert any("clears poison" in m for m in game.log)
    assert any("STEADIED (3 turns" in line for line in game.hud_lines())
    assert "shrine" in game.sounds.played


def test_ward_steadied_blocks_stun_and_counts_down():
    game = open_game()
    game.shrines = [ward()]
    game.player_move(1, 0)  # nothing to clear: steadied grant spends it
    assert game.shrines[0].spent
    assert game.player.stun_immunity == 3
    # A cultist-style stun shakes off while steadied.
    message = apply_status(game.player, status_template("stun"))
    assert "shakes off" in message
    assert get_status(game.player, "stun") is None


def test_ward_no_benefit_step_stays_ready_then_works_when_afflicted():
    game = open_game()
    game.player.stun_immunity = 2
    altar = ward()
    game.shrines = [altar]
    game.player_move(1, 0)
    assert not altar.spent
    assert game.player.stun_immunity == 1  # ticked down with the turn
    assert any("already steadied" in m for m in game.log)
    assert any("stays ready" in m for m in game.log)
    # Standing on it and waiting does not use it; stepping back on
    # while poisoned does.
    apply_status(game.player, status_template("poison"))
    game.wait()
    assert not altar.spent
    game.player_move(-1, 0)
    game.player_move(1, 0)
    assert altar.spent
    assert get_status(game.player, "poison") is None


def test_spent_ward_is_ordinary_floor():
    game = open_game()
    altar = ward()
    game.shrines = [altar]
    game.player_move(1, 0)
    assert altar.spent
    game.player.stun_immunity = 0
    apply_status(game.player, status_template("poison"))
    game.player_move(-1, 0)
    game.player_move(1, 0)  # crossing it: no cure, no extra turn
    assert get_status(game.player, "poison") is not None
    assert any("spent and quiet" in m for m in game.log)


def test_blink_never_lands_on_a_ward_shrine():
    grid = [[FLOOR] * 6 for _ in range(6)]
    visible = {(x, y) for x in range(6) for y in range(6)}
    destinations = blink_destinations(
        grid, visible, hero_position=(2, 2), stairs=(5, 5),
        shrine_positions=[(3, 2)],
    )
    assert (3, 2) not in destinations
    game = open_game()
    altar = ward()
    game.shrines = [altar]
    game.inventory["blink_scroll"] = 30
    for attempt in range(20):
        assert game.use_blink_scroll(random.Random(attempt)) is True
        assert game.player.position != altar.position
    assert not altar.spent


# -- minimap, HUD, rendering ---------------------------------------------------


def test_minimap_and_hud_distinguish_ward_from_healing():
    game = open_game()
    healing = Shrine(
        key="healing_shrine", name="Healing Shrine", position=(14, 5)
    )
    altar = ward(position=(15, 5))
    game.shrines = [healing, altar]
    game.explored = {game.player.position}
    assert game.minimap_markers()["shrines"] == []
    assert game.minimap_markers()["ward_shrines"] == []
    assert not any("WARD" in line for line in game.hud_lines())
    game.explored.update({healing.position, altar.position})
    assert game.minimap_markers()["shrines"] == [(healing.position, False)]
    assert game.minimap_markers()["ward_shrines"] == [(altar.position, False)]
    hud = "\n".join(game.hud_lines())
    assert "SHRINE & READY" in hud
    assert "WARD § READY" in hud
    altar.spent = True
    assert game.minimap_markers()["ward_shrines"] == [(altar.position, True)]
    assert "WARD § SPENT" in "\n".join(game.hud_lines())


def test_large_text_hud_with_both_shrines_fits_beside_minimap():
    game = open_game()
    game.large_text = True
    game.shrines = [
        Shrine(key="healing_shrine", name="Healing Shrine", position=(14, 5)),
        ward(position=(15, 5)),
    ]
    game.explored.update({(14, 5), (15, 5)})
    lines = game.hud_lines()
    joined = "\n".join(lines)
    assert "SHRINE & READY" in joined and "WARD § READY" in joined
    font = pygame.font.SysFont(None, 24, bold=True)
    minimap_left = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )[0]
    for line in lines:
        assert font.size(line)[0] < minimap_left - 16, line


def _signature(surface):
    return tuple(
        tuple(surface.get_at((x, y))[:3]) for x in range(48) for y in range(48)
    )


def test_ward_sprite_shapes_palettes_distinct_from_healing_and_spent():
    font = pygame.font.SysFont(None, 20)
    healing = Shrine(
        key="healing_shrine", name="Healing Shrine", position=(1, 1)
    )
    for mode in ("sprites", "shapes"):
        signatures = {}
        for palette in (PALETTE_DEFAULT, PALETTE_COLORBLIND):
            for label, shrine in (
                ("healing", healing),
                ("ward", ward(position=(1, 1))),
                ("ward_spent", ward(position=(1, 1), spent=True)),
            ):
                screen = pygame.Surface((48, 48))
                screen.fill(BACKGROUND)
                draw_shrine(
                    screen, shrine, font, tile=TILE_SIZE, mode=mode,
                    palette=palette,
                )
                signatures[(palette, label)] = _signature(screen)
        # Kind, spent state, and palette all read apart.
        assert len(set(signatures.values())) == 6, mode


def test_ward_colorblind_color_distinct_from_healing_and_markers():
    color = shrine_color(
        PALETTE_COLORBLIND, key="ward_shrine", default_color=(150, 140, 255)
    )
    healing = shrine_color(
        PALETTE_COLORBLIND, key="healing_shrine",
        default_color=(95, 235, 170),
    )
    assert color != healing
    others = {
        semantic_color(PALETTE_COLORBLIND, name)
        for name in (
            "hero", "boss", "stairs", "door", "minimap_trap",
            "minimap_door", "minimap_stairs", "minimap_boss",
            "minimap_hero", "minimap_shrine",
        )
    }
    assert color not in others
    assert semantic_color(PALETTE_COLORBLIND, "minimap_ward_shrine") == color
    assert semantic_color(PALETTE_DEFAULT, "minimap_ward_shrine") == (
        COLOR_MINIMAP_WARD_SHRINE
    )


def test_minimap_ward_marker_renders_ready_and_spent():
    game = open_game()
    altar = ward(position=(15, 5))
    game.shrines = [altar]
    game.explored.add(altar.position)
    font = pygame.font.SysFont(None, 20)
    size = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    rect = minimap_rect(
        GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
    )
    for spent, expected in (
        (False, COLOR_MINIMAP_WARD_SHRINE),
        (True, semantic_color(PALETTE_DEFAULT, "minimap_shrine_spent")),
    ):
        altar.spent = spent
        screen = pygame.Surface(size)
        draw_minimap(
            screen, game.grid, game.minimap_markers(), font,
            rect=rect, mode="sprites",
        )
        cx = rect[0] + 4 + altar.position[0] * MINIMAP_SCALE + 1
        cy = rect[1] + 18 + altar.position[1] * MINIMAP_SCALE + 1
        column = {screen.get_at((cx, cy + dy))[:3] for dy in range(-4, 5)}
        assert expected in column


def test_help_and_opening_log_explain_ward_shrine():
    game = open_game()
    text = "\n".join(game.help_lines())
    assert "Ward shrines (§) clear poison/stun/frozen" in text
    assert "steady you 3 turns, once." in text
    assert "With nothing to clear while steadied, a ward stays ready." in text
    assert any("Ward Shrine (§)" in m for m in Game(seed=42).log)


# -- save / load ---------------------------------------------------------------


def _game_with_ward():
    for seed in range(50):
        game = Game(seed=seed)
        game.level = 2
        game._generate_level()
        if any(s.effect == "ward" for s in game.shrines):
            return game
    raise AssertionError("no ward shrine in 50 seeded level-2 floors")


def test_save_load_preserves_ward_shrine_and_spent_state():
    game = _game_with_ward()
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.shrines == game.shrines
    altar = next(s for s in loaded.shrines if s.effect == "ward")
    assert altar.ward_turns == 3 and not altar.spent
    # A loaded ready ward still works exactly once.
    loaded.enemies = []
    apply_status(loaded.player, status_template("poison"))
    loaded.player.position = (altar.position[0] - 1, altar.position[1])
    loaded.grid[altar.position[1]][altar.position[0] - 1] = FLOOR
    loaded.player_move(1, 0)
    assert altar.spent
    assert get_status(loaded.player, "poison") is None
    assert loaded.player.stun_immunity == 3
    # Spent state round-trips too.
    reloaded = Game.from_save_data(copy.deepcopy(loaded.to_save_data()))
    assert reloaded.shrines == loaded.shrines


def test_old_save_without_ward_fields_loads_as_healing():
    game = _game_with_ward()
    data = copy.deepcopy(game.to_save_data())
    for entry in data["shrines"]:
        entry.pop("effect", None)
        entry.pop("ward_turns", None)
    loaded = Game.from_save_data(data)
    assert all(s.effect == "heal" and s.ward_turns == 0 for s in loaded.shrines)
    # And a pre-shrine save (no shrines field at all) still loads.
    del data["shrines"]
    assert Game.from_save_data(data).shrines == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data["shrines"][-1].update(effect="explode"),
        lambda data: data["shrines"][-1].update(ward_turns=99),
        lambda data: data["shrines"][-1].update(ward_turns="three"),
        lambda data: data["shrines"][-1].update(ward_turns=True),
    ],
)
def test_invalid_ward_shrine_saves_are_rejected(mutate):
    data = copy.deepcopy(_game_with_ward().to_save_data())
    # Make the last shrine the ward one for the mutation.
    data["shrines"].sort(key=lambda entry: entry["effect"] == "ward")
    assert data["shrines"][-1]["effect"] == "ward"
    mutate(data)
    with pytest.raises(SaveError):
        Game.from_save_data(data)


def test_unexplored_ward_draws_nothing_explored_draws():
    game = _game_with_ward()
    altar = next(s for s in game.shrines if s.effect == "ward")
    game.explored.discard(altar.position)
    game.visible.discard(altar.position)
    font = pygame.font.SysFont(None, 20)
    size = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    hidden = pygame.Surface(size)
    draw(hidden, game, font, renderer="sprites")
    shrines = game.shrines
    game.shrines = [s for s in shrines if s is not altar]
    bare = pygame.Surface(size)
    draw(bare, game, font, renderer="sprites")
    # HUD tags also hide unexplored shrines, so frames match exactly
    # unless the healing shrine (if any) is explored in both.
    assert pygame.image.tobytes(hidden, "RGB") == pygame.image.tobytes(
        bare, "RGB"
    )
    game.shrines = shrines
    game.explored.add(altar.position)
    seen = pygame.Surface(size)
    draw(seen, game, font, renderer="sprites")
    assert pygame.image.tobytes(seen, "RGB") != pygame.image.tobytes(
        bare, "RGB"
    )
