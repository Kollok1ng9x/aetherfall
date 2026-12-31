"""Per-class hero sprites/tints (presentation only).

Wanderer/Warden/Pyromancer/Shadow/Stormcaller/Ranger/Paladin each
render with their own
silhouette, headwear, emblem, off-hand prop, cloak tint/pattern,
signature weapon, class-styled equipped tiers, cloak-ribbon
colors, and shapes-fallback badge. Shadow is renderable ahead of
its gameplay class merge; unknown keys fall back to Wanderer.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import sprites
from aetherfall.core.class_sprites import (
    CLASS_SPRITE_ORDER,
    hero_sprite_colors,
    hero_sprite_profile,
    hero_weapon_variant,
    normalize_hero_sprite_class,
)
from aetherfall.core.cloak import CloakSim, cloak_colors
from aetherfall.core.combat import Fighter
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    PALETTES,
)
from aetherfall.main import GRID_HEIGHT, GRID_WIDTH, HUD_HEIGHT, TILE_SIZE, Game, draw

BACKGROUND = (12, 12, 20)
CLASSES = (
    "wanderer", "warden", "pyromancer", "shadow", "stormcaller",
    "ranger", "paladin",
)


@pytest.fixture(scope="module")
def screen():
    pygame.init()
    surface = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    yield surface
    pygame.quit()


@pytest.fixture(scope="module")
def font(screen):
    return pygame.font.SysFont(None, 20)


def hero(**overrides):
    values = {
        "name": "Hero", "hp": 40, "max_hp": 40, "attack": 8,
        "defense": 2, "speed": 10, "position": (1, 1),
        "color": (240, 220, 120),
    }
    values.update(overrides)
    return Fighter(**values)


def signature(surface, size=48):
    return tuple(
        tuple(surface.get_at((x, y))[:3]) for x in range(size) for y in range(size)
    )


def render_hero(screen, font, hero_class, *, mode="sprites", palette="default", **kw):
    surface = pygame.Surface((48, 48))
    surface.fill(BACKGROUND)
    sprites.draw_fighter(
        surface, hero(**kw), font, tile=24, mode=mode, is_hero=True,
        palette=palette, ground_shadow=False, hero_class=hero_class,
    )
    return signature(surface)


# -- pure profile/color/weapon tables --------------------------------


def test_profiles_are_shape_distinct_and_shadow_ready():
    assert CLASS_SPRITE_ORDER == CLASSES
    profiles = [hero_sprite_profile(key) for key in CLASSES]
    for field in (
        "headwear", "emblem", "offhand", "signature_weapon",
        "weapon_style", "cloak_pattern", "badge",
    ):
        values = [getattr(profile, field) for profile in profiles]
        assert len(set(values)) == len(CLASSES), field
    # Body widths: Warden widest, Pyromancer/Shadow narrowest.
    widths = {p.key: p.body_half_width for p in profiles}
    assert widths["warden"] > widths["wanderer"] > widths["shadow"]
    assert widths["pyromancer"] == widths["shadow"]
    # Shadow resolves as itself; junk/missing means Wanderer.
    assert normalize_hero_sprite_class("shadow") == "shadow"
    for junk in (None, "", "necromancer", 7, ["shadow"]):
        assert normalize_hero_sprite_class(junk) == "wanderer"
        assert hero_sprite_profile(junk).key == "wanderer"


def test_class_colors_distinct_per_palette_and_wanderer_legacy():
    # Wanderer keeps the established hero/cloak colors exactly.
    assert hero_sprite_colors("wanderer", PALETTE_DEFAULT).cloak == (70, 90, 200)
    assert hero_sprite_colors("wanderer", PALETTE_DEFAULT).trim == (240, 200, 90)
    assert hero_sprite_colors("wanderer", PALETTE_COLORBLIND).cloak == (0, 114, 178)
    assert hero_sprite_colors("wanderer", PALETTE_COLORBLIND).trim == (240, 228, 66)
    assert hero_sprite_colors("wanderer", PALETTE_HIGH_CONTRAST).cloak == (64, 156, 255)
    assert hero_sprite_colors("wanderer", PALETTE_HIGH_CONTRAST).trim == (255, 255, 0)
    for palette in PALETTES:
        cloaks = [hero_sprite_colors(key, palette).cloak for key in CLASSES]
        assert len(set(cloaks)) == len(CLASSES), palette
        # Cloak ribbon matches the sprite body for every class.
        for key in CLASSES:
            colors = hero_sprite_colors(key, palette)
            assert cloak_colors(palette, key) == (colors.cloak, colors.trim)
    # Junk palette/class fall back instead of raising.
    assert hero_sprite_colors("junk", "junk") == hero_sprite_colors("wanderer")
    assert cloak_colors("junk", "junk") == cloak_colors(PALETTE_DEFAULT)


def test_weapon_variants_signature_and_equipped_tiers():
    signatures = {
        key: hero_weapon_variant(key) for key in CLASSES
    }
    assert signatures["wanderer"].kind == "sword"
    assert signatures["warden"].kind == "mace"
    assert signatures["pyromancer"].kind == "staff"
    assert signatures["shadow"].kind == "paired_daggers"
    assert signatures["stormcaller"].kind == "spear"
    assert signatures["ranger"].kind == "bow"
    assert signatures["paladin"].kind == "longsword"
    assert all(variant.tier == 0 for variant in signatures.values())

    expected_labels = {
        "wanderer": ("dagger", "sword", "axe"),
        "warden": ("reinforced dagger", "broad sword", "squared war axe"),
        "pyromancer": ("ember dagger", "ember sword", "ember axe"),
        "shadow": ("curved dagger", "curved sword", "hooked axe"),
        "stormcaller": ("charged dagger", "charged sword", "charged axe"),
        "ranger": ("honed dagger", "honed sword", "honed axe"),
        "paladin": ("guarded dagger", "guarded sword", "guarded axe"),
    }
    for key in CLASSES:
        variants = [hero_weapon_variant(key, tier) for tier in (1, 2, 3)]
        assert [v.kind for v in variants] == ["dagger", "sword", "axe"]
        assert tuple(v.label for v in variants) == expected_labels[key]
        assert len({v.style for v in variants}) == 1

    # Exact weapon key wins over bonus; junk clamps to signature.
    assert hero_weapon_variant("shadow", 1, "axe").tier == 3
    assert hero_weapon_variant("warden", 99).tier == 3
    assert hero_weapon_variant("warden", -2).tier == 0
    assert hero_weapon_variant("warden", True).tier == 0
    assert hero_weapon_variant("junk", "sword").kind == "sword"


# -- rendering ---------------------------------------------------------


def test_every_class_sprite_distinct_in_all_palettes(screen, font):
    for palette in PALETTES:
        signatures = {
            key: render_hero(screen, font, key, palette=palette)
            for key in CLASSES
        }
        assert len(set(signatures.values())) == len(CLASSES), palette
        for key, sig in signatures.items():
            colors = {pixel for pixel in sig if pixel != BACKGROUND}
            assert len(colors) >= 8, (palette, key, len(colors))
            # The class cloak tint is actually painted.
            assert hero_sprite_colors(key, palette).cloak in colors, (palette, key)


def test_shapes_badges_distinct_and_unknown_is_wanderer(screen, font):
    for palette in PALETTES:
        signatures = {
            key: render_hero(screen, font, key, mode="shapes", palette=palette)
            for key in CLASSES
        }
        assert len(set(signatures.values())) == len(CLASSES), palette
    assert render_hero(screen, font, "necromancer") == render_hero(
        screen, font, "wanderer"
    )
    assert render_hero(screen, font, None, mode="shapes") == render_hero(
        screen, font, "wanderer", mode="shapes"
    )


def test_weapon_tiers_and_armor_change_each_class_sprite(screen, font):
    for key in CLASSES:
        renders = [
            render_hero(screen, font, key),
            render_hero(screen, font, key, weapon_bonus=1, weapon_key="dagger"),
            render_hero(screen, font, key, weapon_bonus=2, weapon_key="sword"),
            render_hero(screen, font, key, weapon_bonus=3, weapon_key="axe"),
        ]
        assert len(set(renders)) == 4, key
        armored = render_hero(screen, font, key, armor_bonus=3)
        assert armored != renders[0], key


def test_class_rendering_is_deterministic_and_enemy_unaffected(screen, font):
    for key in CLASSES:
        assert render_hero(screen, font, key) == render_hero(screen, font, key)
    enemy = Fighter(
        name="Goblin", hp=10, max_hp=10, attack=4, defense=0, speed=9,
        position=(1, 1), color=(90, 200, 90), key="goblin_skirmisher",
    )
    renders = []
    for key in CLASSES:
        surface = pygame.Surface((48, 48))
        surface.fill(BACKGROUND)
        sprites.draw_fighter(
            surface, enemy, font, tile=24, mode="sprites",
            ground_shadow=False, hero_class=key,
        )
        renders.append(signature(surface))
    assert len(set(renders)) == 1


def test_cloak_ribbon_uses_class_colors(screen, font):
    sim = CloakSim()
    segments = ()
    for t in range(0, 1000, 33):
        segments = sim.step((120.0, 120.0), t)
    assert segments
    signatures = {}
    for key in CLASSES:
        surface = pygame.Surface((240, 240))
        surface.fill(BACKGROUND)
        sprites.draw_hero_cloak(
            surface, segments, tile=24, mode="sprites", hero_class=key,
        )
        signatures[key] = signature(surface, 240)
    assert len(set(signatures.values())) == len(CLASSES)


def test_game_draw_uses_selected_class_and_shadow_is_ready(screen, font):
    frames = {}
    for key in CLASSES:
        game = Game(seed=1234, hero_class=key)
        draw(screen, game, font, now_ms=1000)
        frames[key] = pygame.image.tobytes(screen, "RGB")
    assert len(set(frames.values())) == len(CLASSES)
    game = Game(seed=1234, hero_class="shadow")
    # Shapes + colorblind + high contrast full frames also draw.
    for palette in PALETTES:
        draw(screen, game, font, renderer="shapes", palette=palette, now_ms=1100)
        draw(screen, game, font, renderer="sprites", palette=palette, now_ms=1200)
