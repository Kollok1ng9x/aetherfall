"""Hero classes: three conservative run-start trade-offs.

The Wanderer is deliberately identical to the pre-class hero
(40 HP, attack 8, defense 2, speed 10, one health potion, a short
bow, and 12 arrows), so existing balance evidence and the default
run are unchanged. The other classes trade one strength for a
visible weakness rather than being strict upgrades:

* Warden — tougher and steadier on descent, but hits softer and
  carries fewer arrows.
* Pyromancer — ember arrows hit harder and the pack is deeper,
  but the hero is fragile.

Classes never change dungeon generation, enemy scaling, item
placement, or difficulty numbers. The same seed and difficulty
therefore produce the same dungeon for every class; only the hero
who enters it differs.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HeroClass:
    """Starting profile and small trait for one hero class."""

    key: str
    label: str
    description: str
    max_hp: int
    attack: int
    defense: int
    speed: int
    starting_items: tuple[tuple[str, int], ...]
    # Equipped at run start (not also placed in the inventory).
    armor_key: str = ""
    armor_name: str = ""
    armor_bonus: int = 0
    # Added to the short bow's damage value on a legal shot.
    bow_damage_bonus: int = 0
    # Added to the difficulty's descend healing.
    descend_heal_bonus: int = 0

    @property
    def starting_inventory(self) -> dict[str, int]:
        return dict(self.starting_items)

    @property
    def trait_text(self) -> str:
        """Short trait wording for menu/inventory text."""
        if self.key == "warden":
            return f"+{self.descend_heal_bonus} HP when descending"
        if self.key == "pyromancer":
            return f"ember arrows +{self.bow_damage_bonus} bow damage"
        return "balanced, no trait bonus"


HERO_CLASSES: dict[str, HeroClass] = {
    "wanderer": HeroClass(
        key="wanderer",
        label="Wanderer",
        description="Balanced delver; the classic hero.",
        max_hp=40,
        attack=8,
        defense=2,
        speed=10,
        starting_items=(
            ("health_potion", 1),
            ("short_bow", 1),
            ("arrows", 12),
        ),
    ),
    "warden": HeroClass(
        key="warden",
        label="Warden",
        description="Armored guardian; softer hits, fewer arrows.",
        max_hp=46,
        attack=7,
        defense=2,
        speed=9,
        starting_items=(
            ("health_potion", 1),
            ("short_bow", 1),
            ("arrows", 8),
        ),
        armor_key="leather_armor",
        armor_name="Leather Armor",
        armor_bonus=1,
        descend_heal_bonus=2,
    ),
    "pyromancer": HeroClass(
        key="pyromancer",
        label="Pyromancer",
        description="Fragile ember archer; deeper pack.",
        max_hp=34,
        attack=7,
        defense=1,
        speed=11,
        starting_items=(
            ("health_potion", 1),
            ("short_bow", 1),
            ("arrows", 18),
            ("smoke_bomb", 1),
        ),
        bow_damage_bonus=1,
    ),
}

DEFAULT_HERO_CLASS = "wanderer"
# Menu order for the run-start selection (keys 4/5/6).
HERO_CLASS_ORDER = ("wanderer", "warden", "pyromancer")


def hero_class_settings(key: str | None) -> HeroClass:
    """Settings for ``key``; unknown/missing keys fall back to Wanderer.

    Save loading validates the stored value separately, so this
    fallback only guards in-memory callers.
    """
    if key in HERO_CLASSES:
        return HERO_CLASSES[key]  # type: ignore[index]
    return HERO_CLASSES[DEFAULT_HERO_CLASS]


def normalize_hero_class(key: object) -> str:
    """A valid class key for ``key`` (Wanderer when unknown)."""
    return key if isinstance(key, str) and key in HERO_CLASSES else DEFAULT_HERO_CLASS
