"""Per-class hero appearance profiles (presentation only).

The hero's class already changes the run-start profile in
``core/hero_classes.py``; this module is the matching *visual*
identity table. It is deliberately separate from the gameplay
class table so a future class can be made renderable before it is
playable: ``shadow`` is defined here even on builds where the
fourth hero class has not merged yet, and the renderer can draw it
as soon as ``Game.hero_class`` can carry that key.

Identity is shape-first, never tint alone. Each class has a
different body width/silhouette, headwear, chest emblem, off-hand
prop, cloak pattern, signature weapon, and shapes-fallback badge:

* Wanderer — classic triangular blue cloak, round hood, compass
  emblem, balanced sword, diamond badge.
* Warden — broad trapezoid cloak, flat helm with cheek guards,
  shield emblem, tower shield, heavy mace, square badge.
* Pyromancer — narrow pointed-hem robe, tall bent hood, flame
  emblem, ember orb, flame staff, triangle badge.
* Shadow — asymmetric dark cloak, deep hood and mask, crescent
  emblem, paired curved daggers, crescent badge.
* Stormcaller — swept-back cloak, storm circlet, lightning-bolt
  emblem, crackling storm orb, storm spear, bolt badge.
* Ranger — lean swept cloak, feathered hood, arrow emblem,
  quiver of arrows, hunting bow, arrow badge.
* Paladin — tall squared bulwark cloak, great helm, sun emblem,
  war banner, blessed longsword, sunburst cloak, cross badge.

Equipped melee tiers remain readable (dagger/sword/axe by length
and head shape) but are styled per class: heavy guards for the
Warden, ember edges/runes for the Pyromancer, and curved/hooked
blades for the Shadow. Nothing here consumes RNG, touches a save,
or feeds back into gameplay.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    normalize_palette,
)

Color = tuple[int, int, int]

DEFAULT_CLASS_SPRITE = "wanderer"
# Renderable classes, including the Shadow ahead of its gameplay
# merge. This is intentionally not ``HERO_CLASS_ORDER``: menu/save
# validation stays with ``core/hero_classes.py``.
CLASS_SPRITE_ORDER = (
    "wanderer", "warden", "pyromancer", "shadow", "stormcaller",
    "ranger", "paladin",
)


@dataclass(frozen=True)
class HeroSpriteProfile:
    """Silhouette and prop choices for one hero class."""

    key: str
    label: str
    body_half_width: int
    headwear: str
    emblem: str
    offhand: str
    signature_weapon: str
    weapon_style: str
    cloak_pattern: str
    badge: str


@dataclass(frozen=True)
class HeroSpriteColors:
    """Class cloak colors resolved for one palette."""

    cloak: Color
    trim: Color
    accent: Color
    weapon_edge: Color


@dataclass(frozen=True)
class HeroWeaponVariant:
    """Resolved held-weapon drawing choice.

    ``kind`` is the silhouette family (``sword``, ``mace``,
    ``staff``, ``paired_daggers``, ``spear``, ``dagger``, ``bow``,
    ``longsword``, or ``axe``); ``style`` carries the class
    treatment (``balanced``, ``heavy``, ``ember``, ``curved``,
    ``charged``, ``honed``, or ``guarded``); ``tier`` is the
    equipped
    melee bonus the drawing represents (0 = signature weapon).
    """

    kind: str
    style: str
    tier: int
    label: str


_PROFILES: dict[str, HeroSpriteProfile] = {
    "wanderer": HeroSpriteProfile(
        key="wanderer",
        label="Wanderer",
        body_half_width=8,
        headwear="hood",
        emblem="compass",
        offhand="none",
        signature_weapon="sword",
        weapon_style="balanced",
        cloak_pattern="chevron",
        badge="diamond",
    ),
    "warden": HeroSpriteProfile(
        key="warden",
        label="Warden",
        body_half_width=9,
        headwear="helm",
        emblem="shield",
        offhand="tower_shield",
        signature_weapon="mace",
        weapon_style="heavy",
        cloak_pattern="bands",
        badge="square",
    ),
    "pyromancer": HeroSpriteProfile(
        key="pyromancer",
        label="Pyromancer",
        body_half_width=7,
        headwear="pointed_hood",
        emblem="flame",
        offhand="ember_orb",
        signature_weapon="staff",
        weapon_style="ember",
        cloak_pattern="flame_hem",
        badge="triangle",
    ),
    "shadow": HeroSpriteProfile(
        key="shadow",
        label="Shadow",
        body_half_width=7,
        headwear="deep_hood",
        emblem="crescent",
        offhand="second_dagger",
        signature_weapon="paired_daggers",
        weapon_style="curved",
        cloak_pattern="slash",
        badge="crescent",
    ),
    "stormcaller": HeroSpriteProfile(
        key="stormcaller",
        label="Stormcaller",
        body_half_width=8,
        headwear="circlet",
        emblem="bolt",
        offhand="storm_orb",
        signature_weapon="spear",
        weapon_style="charged",
        cloak_pattern="zigzag",
        badge="bolt",
    ),
    "ranger": HeroSpriteProfile(
        key="ranger",
        label="Ranger",
        body_half_width=8,
        headwear="feathered_hood",
        emblem="arrow",
        offhand="quiver",
        signature_weapon="bow",
        weapon_style="honed",
        cloak_pattern="stitch",
        badge="arrow",
    ),
    "paladin": HeroSpriteProfile(
        key="paladin",
        label="Paladin",
        body_half_width=9,
        headwear="great_helm",
        emblem="sun",
        offhand="banner",
        signature_weapon="longsword",
        weapon_style="guarded",
        cloak_pattern="sunburst",
        badge="cross",
    ),
}

# Cloak/trim/accent/edge per palette. Wanderer values are the
# pre-existing hero/cloak colors exactly, so the default class and
# older saves keep their established look. Colorblind values use
# Okabe-Ito-family hues at different brightnesses; high contrast
# uses saturated colors that read on black. Silhouette, emblem,
# prop, pattern, and badge carry identity if hue is unavailable.
_COLORS: dict[str, dict[str, HeroSpriteColors]] = {
    PALETTE_DEFAULT: {
        "wanderer": HeroSpriteColors(
            cloak=(70, 90, 200),
            trim=(240, 200, 90),
            accent=(240, 220, 120),
            weapon_edge=(205, 215, 230),
        ),
        "warden": HeroSpriteColors(
            cloak=(38, 116, 112),
            trim=(220, 225, 205),
            accent=(150, 220, 190),
            weapon_edge=(190, 215, 225),
        ),
        "pyromancer": HeroSpriteColors(
            cloak=(166, 58, 38),
            trim=(255, 176, 66),
            accent=(255, 214, 92),
            weapon_edge=(255, 150, 64),
        ),
        "shadow": HeroSpriteColors(
            cloak=(66, 58, 112),
            trim=(178, 158, 235),
            accent=(225, 214, 255),
            weapon_edge=(176, 164, 235),
        ),
        "stormcaller": HeroSpriteColors(
            cloak=(36, 84, 168),
            trim=(255, 240, 170),
            accent=(160, 240, 255),
            weapon_edge=(220, 240, 255),
        ),
        "ranger": HeroSpriteColors(
            cloak=(58, 122, 54),
            trim=(216, 178, 110),
            accent=(170, 230, 140),
            weapon_edge=(215, 225, 200),
        ),
        "paladin": HeroSpriteColors(
            cloak=(228, 222, 200),
            trim=(206, 158, 44),
            accent=(255, 232, 140),
            weapon_edge=(238, 240, 244),
        ),
    },
    PALETTE_COLORBLIND: {
        "wanderer": HeroSpriteColors(
            cloak=(0, 114, 178),
            trim=(240, 228, 66),
            accent=(86, 180, 233),
            weapon_edge=(245, 245, 245),
        ),
        "warden": HeroSpriteColors(
            cloak=(0, 158, 115),
            trim=(245, 245, 245),
            accent=(240, 228, 66),
            weapon_edge=(220, 235, 240),
        ),
        "pyromancer": HeroSpriteColors(
            cloak=(213, 94, 0),
            trim=(240, 228, 66),
            accent=(230, 159, 0),
            weapon_edge=(255, 190, 80),
        ),
        "shadow": HeroSpriteColors(
            cloak=(204, 121, 167),
            trim=(86, 180, 233),
            accent=(245, 245, 245),
            weapon_edge=(190, 225, 245),
        ),
        "stormcaller": HeroSpriteColors(
            cloak=(86, 180, 233),
            trim=(240, 228, 66),
            accent=(0, 114, 178),
            weapon_edge=(245, 245, 245),
        ),
        "ranger": HeroSpriteColors(
            cloak=(230, 159, 0),
            trim=(0, 114, 178),
            accent=(245, 245, 245),
            weapon_edge=(245, 245, 245),
        ),
        "paladin": HeroSpriteColors(
            cloak=(240, 228, 66),
            trim=(0, 114, 178),
            accent=(245, 245, 245),
            weapon_edge=(245, 245, 245),
        ),
    },
    PALETTE_HIGH_CONTRAST: {
        "wanderer": HeroSpriteColors(
            cloak=(64, 156, 255),
            trim=(255, 255, 0),
            accent=(255, 255, 255),
            weapon_edge=(255, 255, 255),
        ),
        "warden": HeroSpriteColors(
            cloak=(0, 200, 110),
            trim=(255, 255, 255),
            accent=(255, 255, 0),
            weapon_edge=(220, 255, 240),
        ),
        "pyromancer": HeroSpriteColors(
            cloak=(255, 96, 0),
            trim=(255, 255, 0),
            accent=(255, 255, 255),
            weapon_edge=(255, 190, 64),
        ),
        "shadow": HeroSpriteColors(
            cloak=(170, 80, 255),
            trim=(0, 255, 255),
            accent=(255, 255, 255),
            weapon_edge=(225, 200, 255),
        ),
        "stormcaller": HeroSpriteColors(
            cloak=(0, 170, 255),
            trim=(255, 255, 0),
            accent=(255, 255, 255),
            weapon_edge=(200, 240, 255),
        ),
        "ranger": HeroSpriteColors(
            cloak=(255, 220, 0),
            trim=(0, 200, 110),
            accent=(255, 255, 255),
            weapon_edge=(255, 255, 200),
        ),
        "paladin": HeroSpriteColors(
            cloak=(255, 255, 255),
            trim=(255, 255, 0),
            accent=(255, 170, 0),
            weapon_edge=(255, 255, 255),
        ),
    },
}

_SIGNATURE_LABELS = {
    "sword": "balanced sword",
    "mace": "heavy mace",
    "staff": "ember staff",
    "paired_daggers": "paired curved daggers",
    "spear": "storm spear",
    "bow": "hunting bow",
    "longsword": "blessed longsword",
}
_TIER_KINDS = {1: "dagger", 2: "sword", 3: "axe"}
_TIER_LABELS = {
    ("balanced", 1): "dagger",
    ("balanced", 2): "sword",
    ("balanced", 3): "axe",
    ("heavy", 1): "reinforced dagger",
    ("heavy", 2): "broad sword",
    ("heavy", 3): "squared war axe",
    ("ember", 1): "ember dagger",
    ("ember", 2): "ember sword",
    ("ember", 3): "ember axe",
    ("curved", 1): "curved dagger",
    ("curved", 2): "curved sword",
    ("curved", 3): "hooked axe",
    ("charged", 1): "charged dagger",
    ("charged", 2): "charged sword",
    ("charged", 3): "charged axe",
    ("honed", 1): "honed dagger",
    ("honed", 2): "honed sword",
    ("honed", 3): "honed axe",
    ("guarded", 1): "guarded dagger",
    ("guarded", 2): "guarded sword",
    ("guarded", 3): "guarded axe",
}
# Exact data keys win over a stale/odd bonus value, so a hand-made
# fighter carrying the axe key never draws a dagger silhouette.
_WEAPON_KEY_TIERS = {"dagger": 1, "sword": 2, "axe": 3}


def normalize_hero_sprite_class(value: object) -> str:
    """A renderable class key; unknown/missing means Wanderer."""
    return value if isinstance(value, str) and value in _PROFILES else (
        DEFAULT_CLASS_SPRITE
    )


def hero_sprite_profile(hero_class: object = DEFAULT_CLASS_SPRITE) -> HeroSpriteProfile:
    """Appearance profile for ``hero_class`` (Wanderer fallback)."""
    return _PROFILES[normalize_hero_sprite_class(hero_class)]


def hero_sprite_colors(
    hero_class: object = DEFAULT_CLASS_SPRITE,
    palette: str = PALETTE_DEFAULT,
) -> HeroSpriteColors:
    """Cloak/trim/accent/edge colors for a class and palette."""
    normalized_class = normalize_hero_sprite_class(hero_class)
    return _COLORS[normalize_palette(palette)][normalized_class]


def hero_weapon_variant(
    hero_class: object = DEFAULT_CLASS_SPRITE,
    weapon_bonus: object = 0,
    weapon_key: object = "",
) -> HeroWeaponVariant:
    """Held-weapon variant for a class and equipped melee tier.

    Tier 0 is the class signature weapon. Tiers 1/2/3 keep the
    dagger/sword/axe silhouettes players already read from loot,
    with class styling layered on. Junk bonuses clamp into range;
    an exact known ``weapon_key`` determines the tier.
    """
    profile = hero_sprite_profile(hero_class)
    if isinstance(weapon_key, str) and weapon_key in _WEAPON_KEY_TIERS:
        tier = _WEAPON_KEY_TIERS[weapon_key]
    elif isinstance(weapon_bonus, bool) or not isinstance(weapon_bonus, int):
        tier = 0
    else:
        tier = max(0, min(3, weapon_bonus))
    if tier == 0:
        kind = profile.signature_weapon
        return HeroWeaponVariant(
            kind=kind,
            style=profile.weapon_style,
            tier=0,
            label=_SIGNATURE_LABELS[kind],
        )
    return HeroWeaponVariant(
        kind=_TIER_KINDS[tier],
        style=profile.weapon_style,
        tier=tier,
        label=_TIER_LABELS[(profile.weapon_style, tier)],
    )
