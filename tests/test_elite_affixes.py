"""Elite affixes: roll, stat trade, mechanics, telegraph, save/load."""

import copy
import math
import os
import random
from dataclasses import replace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.elites import (
    DEFAULT_AFFIXES,
    affix_marker_shapes,
    affixes_from_template,
    apply_elite,
    blast_tiles,
    roll_affix,
)
from aetherfall.core.map_gen import FLOOR, Room
from aetherfall.core.palette import PALETTE_COLORBLIND
from aetherfall.core.savegame import SaveError
from aetherfall.core.status import apply_status
from aetherfall.main import (
    Game,
    load_affix_settings,
    load_elite_settings,
    status_template,
)
from aetherfall.telegraph import draw_explosion_telegraphs

BACKGROUND = (12, 12, 20)
AFFIXES = {affix.key: affix for affix in load_affix_settings()}


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((240, 240))
    yield


def make_enemy(**overrides):
    fields = {
        "name": "Goblin Skirmisher", "hp": 10, "max_hp": 10, "attack": 4,
        "defense": 1, "speed": 12, "position": (6, 5),
        "key": "goblin_skirmisher",
    }
    fields.update(overrides)
    return Fighter(**fields)


def affixed(key, **overrides):
    enemy = make_enemy(**overrides)
    apply_elite(enemy, load_elite_settings(), AFFIXES[key])
    return enemy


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


# -- data and roll -----------------------------------------------------------


def test_affixes_load_from_data_file():
    affixes = load_affix_settings()
    assert [a.key for a in affixes] == [
        "vampiric", "thorns", "swift", "armored", "explosive", "barbed",
        "regenerating",
    ]
    # One distinct shape badge per affix: never color alone.
    assert len({a.marker for a in affixes}) == len(affixes)
    assert all(a.name and a.description for a in affixes)


def test_affix_stat_trade_is_conservative():
    """Affixed elites keep less bonus than plain elites (balance)."""
    plain = make_enemy()
    apply_elite(plain, load_elite_settings())
    for key, affix in AFFIXES.items():
        enemy = affixed(key)
        assert enemy.max_hp < plain.max_hp, key
        assert enemy.attack < plain.attack, key
        assert enemy.max_hp == math.ceil(10 * affix.hp_multiplier)
        assert enemy.attack == 4 + affix.attack_bonus


def test_affixes_from_invalid_template_fall_back_safely():
    assert affixes_from_template(None) == DEFAULT_AFFIXES
    assert affixes_from_template("junk") == DEFAULT_AFFIXES
    assert affixes_from_template({}) == ()  # explicit opt-out
    tuned = affixes_from_template(
        {"vampiric": {"drain_fraction": 5, "hp_multiplier": 0.5,
                      "marker": "bogus"}}
    )
    assert len(tuned) == 1
    assert tuned[0].drain_fraction == 1.0  # clamped
    assert tuned[0].hp_multiplier == 1.0  # never weaker than base
    assert tuned[0].marker == "droplet"  # unknown marker falls back
    # A custom affix built from the same parts works too.
    custom = affixes_from_template(
        {"venomous": {"name": "Venomous", "thorns_damage": 2}}
    )
    assert custom[0].name == "Venomous" and custom[0].thorns_damage == 2
    # Unknown key with no name is skipped, never crashes spawning.
    assert affixes_from_template({"mystery": {"weight": 1}}) == ()


def test_roll_affix_is_deterministic_and_weighted():
    rolls_a = [roll_affix(random.Random(7)).key for _ in range(1)]
    rng = random.Random(7)
    sequence = [roll_affix(rng).key for _ in range(20)]
    rng = random.Random(7)
    assert sequence == [roll_affix(rng).key for _ in range(20)]
    assert rolls_a[0] == sequence[0]
    assert set(sequence) <= set(AFFIXES)
    only_swift = tuple(
        replace(a, weight=1.0 if a.key == "swift" else 0.0)
        for a in DEFAULT_AFFIXES
    )
    assert roll_affix(random.Random(0), only_swift).key == "swift"
    assert roll_affix(random.Random(0), ()) is None


# -- applying affixes --------------------------------------------------------


@pytest.mark.parametrize("key", sorted(AFFIXES))
def test_apply_affix_names_and_snapshots(key):
    enemy = affixed(key)
    affix = AFFIXES[key]
    assert enemy.is_elite and enemy.elite_affix == key
    assert enemy.name == f"{affix.name} Elite Goblin Skirmisher"
    assert enemy.affix_marker == affix.marker
    assert enemy.elite_drop == "health_potion"
    apply_elite(enemy, load_elite_settings(), affix)  # idempotent
    assert enemy.name == f"{affix.name} Elite Goblin Skirmisher"
    assert enemy.max_hp == math.ceil(10 * affix.hp_multiplier)


def test_affix_specific_stats():
    assert affixed("armored").defense == 3  # 1 + 2
    assert affixed("swift").speed == 15  # 12 + 3
    assert affixed("swift").affix_extra_steps == 1
    assert affixed("vampiric").affix_drain_fraction == 0.5
    assert affixed("thorns").affix_thorns_damage == 1
    explosive = affixed("explosive")
    assert explosive.affix_blast_damage == 5
    assert explosive.affix_blast_radius == 1
    assert explosive.affix_fuse_turns == 2
    boss = make_enemy(name="Aether Warden", is_boss=True)
    apply_elite(boss, load_elite_settings(), AFFIXES["swift"])
    assert not boss.is_elite and not boss.elite_affix


def test_spawned_elites_roll_affixes_deterministically():
    def snapshot(seed, level):
        game = Game(seed=seed)
        game.level = level
        game._generate_level()
        return [
            (e.key, e.name, e.position, e.is_elite, e.elite_affix)
            for e in game.enemies
        ]

    for level in (3, 5, 8):
        assert snapshot(42, level) == snapshot(42, level)
    seen = set()
    for seed in range(60):
        game = Game(seed=seed)
        game.level = 4
        game._generate_level()
        for enemy in game.enemies:
            if enemy.is_elite:
                assert enemy.elite_affix in AFFIXES
                seen.add(enemy.elite_affix)
            else:
                assert not enemy.elite_affix
    assert seen == set(AFFIXES)  # every affix actually spawns


def test_affix_roll_never_changes_who_is_elite(monkeypatch):
    from aetherfall import main

    def snapshot():
        game = Game(seed=42)
        game.level = 6
        game._generate_level()
        return (
            game.grid,
            [(e.key, e.position, e.is_elite) for e in game.enemies],
            [(i.key, i.position) for i in game.items],
        )

    with_affixes = snapshot()
    monkeypatch.setattr(main, "load_affix_settings", lambda: ())
    without_affixes = snapshot()
    assert with_affixes == without_affixes


# -- vampiric / thorns / armored (combat) ------------------------------------


def test_vampiric_drains_half_damage_dealt():
    vampire = affixed("vampiric", position=(6, 5))
    vampire.hp = 5
    hero = make_enemy(name="Hero", hp=40, max_hp=40, defense=2)
    # Attack 5 (4+1) - defense 2 = 3 damage; drains max(1, 3//2) = 1.
    message = resolve_attack(vampire, hero)
    assert hero.hp == 37
    assert vampire.hp == 6
    assert "drains 1 HP" in message
    # Ranged hits drain too, capped at max HP.
    vampire.hp = vampire.max_hp
    resolve_attack(vampire, hero, damage_value=9, verb="shoots")
    assert vampire.hp == vampire.max_hp
    # A plain elite never drains.
    plain = make_enemy()
    apply_elite(plain, load_elite_settings())
    plain.hp = 5
    assert "drains" not in resolve_attack(plain, hero)
    assert plain.hp == 5


def test_thorns_reflects_melee_only_even_on_killing_blow():
    thorned = affixed("thorns")
    hero = make_enemy(name="Hero", hp=40, max_hp=40, attack=20)
    message = resolve_attack(hero, thorned)  # melee kill
    assert not thorned.is_alive
    assert hero.hp == 39
    assert "Thorns bite Hero for 1 damage" in message
    # Bow shots are the safe answer: no reflection.
    thorned = affixed("thorns")
    resolve_attack(hero, thorned, damage_value=20, verb="shoots")
    assert hero.hp == 39
    # Thorns can kill a careless melee attacker.
    frail = make_enemy(name="Hero", hp=1, max_hp=40, attack=20)
    message = resolve_attack(frail, affixed("thorns"))
    assert not frail.is_alive
    assert "Hero is defeated!" in message


def test_thorns_bites_in_game_melee():
    game = open_game()
    game.enemies = [affixed("thorns", hp=30, max_hp=30)]
    hp_before = game.player.hp
    game.player_move(1, 0)  # bump-attack the thorned elite
    assert any("Thorns bite" in m for m in game.log)
    assert game.player.hp < hp_before


def test_armored_reduces_damage_taken():
    hero = make_enemy(name="Hero", attack=8)
    armored = affixed("armored")  # defense 1 + 2 = 3
    resolve_attack(hero, armored)
    assert armored.hp == armored.max_hp - 5


# -- swift -------------------------------------------------------------------


def test_swift_moves_extra_tile_but_never_extra_attack():
    game = open_game()
    swift = affixed("swift", position=(9, 5))
    game.enemies = [swift]
    game.wait()  # closes two tiles in one enemy turn
    assert swift.position == (7, 5)
    game.wait()  # now adjacent after one step: stops, no attack yet
    assert swift.position == (6, 5)
    hp_before = game.player.hp
    game.wait()  # adjacent: exactly one attack
    hits = [m for m in game.log if "hits Hero" in m]
    assert len(hits) == 1
    assert game.player.hp < hp_before


def test_plain_elite_moves_one_tile():
    game = open_game()
    plain = make_enemy(position=(9, 5))
    apply_elite(plain, load_elite_settings())
    game.enemies = [plain]
    game.wait()
    assert plain.position == (8, 5)


# -- explosive ---------------------------------------------------------------


def explosive_game():
    game = open_game()
    enemy = affixed("explosive")
    enemy.hp = 1
    game.enemies = [enemy]
    return game, enemy


def test_explosive_primes_with_telegraph_instead_of_bursting():
    game, enemy = explosive_game()
    game.player_move(1, 0)  # melee kill, adjacent to the corpse
    assert not enemy.is_alive
    assert enemy.affix_fuse == 2
    assert game.player.hp == game.player.max_hp  # no instant blast
    assert any("will burst in 2 turns" in m for m in game.log)
    # Guaranteed elite drop still lands exactly once.
    assert [i.key for i in game.items] == ["health_potion"]


def test_explosive_fuse_gives_two_moves_to_escape():
    game, enemy = explosive_game()
    game.player_move(1, 0)  # kill; fuse primed, does not tick yet
    game.player_move(-1, 0)  # step directly away: out of the 3x3
    assert enemy.affix_fuse == 1
    game.wait()  # second player turn: it bursts, hero is clear
    assert enemy.affix_fuse == 0
    assert any("corpse bursts" in m for m in game.log)
    assert game.player.hp == game.player.max_hp


def test_explosive_blast_hurts_hero_who_stays():
    game, _enemy = explosive_game()
    game.player_move(1, 0)
    hp_before = game.player.hp
    game.wait()  # fuse 2 -> 1, with a text warning
    assert any("will burst next turn" in m for m in game.log)
    assert game.player.hp == hp_before
    game.wait()  # boom
    assert game.player.hp == hp_before - 5
    assert any("blast hits you for 5 damage" in m for m in game.log)


def test_explosive_blast_friendly_fire_and_chain_priming():
    game, enemy = explosive_game()
    bystander = affixed("explosive", position=(7, 5))
    bystander.hp = 3  # dies in the first blast, primes its own fuse
    game.enemies = [enemy, bystander]
    game.player_move(1, 0)
    game.player_move(-1, 0)
    game.wait()  # first corpse bursts
    assert not bystander.is_alive
    assert bystander.affix_fuse == 2  # chained, with its own telegraph
    assert any("caught in the blast" in m for m in game.log)
    assert game.player.hp == game.player.max_hp


def test_explosive_poison_kill_also_primes():
    game = open_game()
    enemy = affixed("explosive", position=(9, 5))
    enemy.hp = 1
    apply_status(enemy, status_template("poison"))
    game.enemies = [enemy]
    game.wait()  # poison ticks at the start of the enemy's turn
    assert not enemy.is_alive
    assert enemy.affix_fuse == 2


def test_blast_tiles_geometry():
    assert blast_tiles((5, 5), 1) == [
        (4, 4), (5, 4), (6, 4), (4, 5), (5, 5), (6, 5),
        (4, 6), (5, 6), (6, 6),
    ]
    assert blast_tiles((5, 5), 0) == [(5, 5)]


# -- inspect / naming --------------------------------------------------------


def test_inspect_names_the_affix_and_its_badge():
    game = open_game()
    enemy = affixed("vampiric", position=(8, 5))
    game.enemies = [enemy]
    game.inspected = enemy
    text = "\n".join(game.inspect_lines())
    assert "Vampiric Elite Goblin Skirmisher" in text
    assert "Affix: Vampiric (droplet badge on its ring)" in text
    assert "Heals for half the damage it deals." in text


def test_targeting_log_names_the_affix():
    game = open_game()
    game.enemies = [affixed("swift", position=(8, 5))]
    game._update_fov()
    target = game.cycle_target()
    assert target is not None
    assert target.name == "Swift Elite Goblin Skirmisher"
    assert any("Targeting Swift Elite" in m for m in game.log)


# -- save/load ---------------------------------------------------------------


def test_affix_state_survives_save_load():
    game, _enemy = explosive_game()
    game.player_move(1, 0)  # primed corpse, fuse 2
    loaded = Game.from_save_data(copy.deepcopy(game.to_save_data()))
    assert loaded.enemies == game.enemies
    corpse = loaded.enemies[0]
    assert corpse.elite_affix == "explosive"
    assert corpse.affix_fuse == 2
    # The fuse keeps ticking after load and still bursts on time.
    loaded.player_move(-1, 0)
    loaded.wait()
    assert corpse.affix_fuse == 0
    assert any("corpse bursts" in m for m in loaded.log)


def test_old_save_without_affix_fields_loads_as_plain_elite():
    game = Game(seed=42)
    game.level = 3
    game._generate_level()
    if not any(e.is_elite for e in game.enemies):
        apply_elite(game.enemies[0], load_elite_settings())
    data = copy.deepcopy(game.to_save_data())
    for fighter in [data["player"], *data["enemies"]]:
        for field in list(fighter):
            if field.startswith("affix_") or field == "elite_affix":
                fighter.pop(field)
    loaded = Game.from_save_data(data)
    assert any(e.is_elite for e in loaded.enemies)
    assert not any(e.elite_affix for e in loaded.enemies)


def test_save_with_affix_but_not_elite_is_rejected():
    game = Game(seed=42)
    data = copy.deepcopy(game.to_save_data())
    data["enemies"][0]["elite_affix"] = "swift"
    with pytest.raises(SaveError, match="not elite"):
        Game.from_save_data(data)


def test_save_with_oversized_blast_is_rejected():
    game, _enemy = explosive_game()
    data = copy.deepcopy(game.to_save_data())
    data["enemies"][0]["affix_blast_radius"] = 50
    with pytest.raises(SaveError, match="affix_blast_radius"):
        Game.from_save_data(data)


# -- rendering ---------------------------------------------------------------


def test_marker_shapes_are_distinct_silhouettes():
    shapes = {
        key: affix_marker_shapes(affix.marker, 0, 0, 5)
        for key, affix in AFFIXES.items()
    }
    assert len({str(shape) for shape in shapes.values()}) == len(shapes)
    # Unknown markers fall back to the burst, never crash.
    assert affix_marker_shapes("bogus", 0, 0, 5) == shapes["explosive"]


def test_affix_badge_visible_in_both_modes_and_palettes():
    screen = pygame.display.get_surface()
    font = pygame.font.SysFont(None, 20)

    def signature():
        return tuple(
            tuple(screen.get_at((x, y))[:3])
            for x in range(72) for y in range(72)
        )

    for mode in ("sprites", "shapes"):
        for palette in ("default", PALETTE_COLORBLIND):
            plain = make_enemy(position=(1, 1))
            apply_elite(plain, load_elite_settings())
            screen.fill(BACKGROUND)
            sprites.draw_fighter(
                screen, plain, font, tile=24, mode=mode, palette=palette
            )
            plain_sig = signature()
            badges = set()
            for key in AFFIXES:
                enemy = affixed(key, position=(1, 1))
                screen.fill(BACKGROUND)
                sprites.draw_fighter(
                    screen, enemy, font, tile=24, mode=mode,
                    palette=palette,
                )
                badges.add(signature())
            assert plain_sig not in badges, (mode, palette)
            assert len(badges) == len(AFFIXES), (mode, palette)


def test_explosion_telegraph_draws_hatch_brackets_and_pips():
    screen = pygame.display.get_surface()
    font = pygame.font.SysFont(None, 20)
    visible = {(x, y) for x in range(6) for y in range(6)}
    for palette in ("default", PALETTE_COLORBLIND):
        screen.fill(BACKGROUND)
        draw_explosion_telegraphs(
            screen, [], visible, font, tile=24, palette=palette
        )
        empty = tuple(
            tuple(screen.get_at((x, y))[:3])
            for x in range(144) for y in range(144)
        )
        screen.fill(BACKGROUND)
        draw_explosion_telegraphs(
            screen, [((2, 2), 1, 2)], visible, font, tile=24,
            palette=palette, reduced_motion=True,
        )
        marked = tuple(
            tuple(screen.get_at((x, y))[:3])
            for x in range(144) for y in range(144)
        )
        assert empty != marked, palette
        # Blast tiles are marked, far tiles are untouched.
        assert screen.get_at((1 * 24 + 12, 1 * 24 + 12))[:3] != BACKGROUND
        assert screen.get_at((5 * 24 + 12, 5 * 24 + 12))[:3] == BACKGROUND
