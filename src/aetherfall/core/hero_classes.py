"""Hero classes: seven conservative run-start trade-offs.

The Wanderer is deliberately identical to the pre-class hero
(40 HP, attack 8, defense 2, speed 10, one health potion, a short
bow, and 12 arrows), so existing balance evidence and the default
run are unchanged. The other classes trade one strength for a
visible weakness rather than being strict upgrades:

* Warden — tougher and steadier on descent, but hits softer and
  carries fewer arrows.
* Pyromancer — ember arrows hit harder and the pack is deeper,
  but the hero is fragile.
* Shadow — the frailest hero, with few arrows, but starts with a
  blink scroll and a first strike: the first bump-attack melee
  hit on each floor carries a damage bonus. A small class quest
  (first-strike kills) rewards one more blink scroll.
* Stormcaller — a fast, thin-skinned lightning duelist. When its
  bow shot or melee hit kills an enemy, chain lightning arcs to
  the nearest other enemy within 2 tiles for half the hit's
  damage (round down, minimum 1), once per kill, never chaining
  further (see ``core/chain_lightning.py``).
* Ranger — the bow specialist: a fast, thin-skinned archer with
  the deepest quiver and a soft melee hit, whose Deadeye trait
  adds +1 bow damage and +1 bow range to every shot (the same
  ``bow_damage_bonus`` the Pyromancer carries, plus a range
  bonus applied where the Longshot talent adds its own).
* Paladin — the shielded guardian: the slowest hero, with the
  Warden's defense and near-Warden health, whose Aegis trait
  grants the Fighter's ordinary shield pool (see
  ``core/combat.py``) at every floor's start — a base pool plus
  one per five depths, refreshed to the formula each floor and
  never stacked across floors.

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
    # Added to the carried bow's range wherever a legal shot is
    # judged (applied in ``Game.bow`` beside the Longshot talent,
    # so target lists and target cycling agree).
    bow_range_bonus: int = 0
    # Added to the difficulty's descend healing.
    descend_heal_bonus: int = 0
    # Added to the first bump-attack melee hit on each floor
    # (Shadow's first strike; whirlwind/bow never spend it).
    first_strike_bonus: int = 0
    # Chain lightning (Stormcaller): when a bow shot or melee hit
    # kills, lightning arcs to the nearest other enemy within
    # 2 tiles for the hit's damage divided by this number (round
    # down, minimum 1). 0 means the class has no arc. See
    # ``core/chain_lightning.py``.
    chain_arc_divisor: int = 0
    # Aegis (Paladin): base shield pool granted at every floor's
    # start, plus one per five depths (see ``aegis_shield_amount``).
    # The grant SETS the Fighter's ``shield_hp``/``shield_max`` —
    # the same pool a shield-bearer carries — so it refreshes each
    # floor and never stacks. 0 means the class has no Aegis.
    aegis_base: int = 0
    # Optional class quest flavor: ``quest_text`` names the goal
    # (``quest_goal`` first-strike kills for the Shadow); empty/0
    # means the class has no quest. Progress is run state in
    # ``main.Game``, saved additively.
    quest_text: str = ""
    quest_goal: int = 0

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
        if self.key == "shadow":
            return (
                f"first strike +{self.first_strike_bonus} melee "
                "once per floor"
            )
        if self.key == "stormcaller":
            return "kills arc half damage within 2 tiles"
        if self.key == "ranger":
            return (
                f"deadeye: +{self.bow_damage_bonus} bow damage, "
                f"+{self.bow_range_bonus} bow range"
            )
        if self.key == "paladin":
            return (
                f"aegis: {self.aegis_base} shield/floor, "
                "+1 per 5 depths"
            )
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
        # 36 since balance pass 2 (was 34): bot matrix showed the
        # Pyromancer the weakest cautious class on every difficulty
        # (Story mean depth 5.05 vs Wanderer 6.45 / Warden 5.80,
        # 20 seeds/cell, abilities-aware bots). +2 HP keeps it the
        # most fragile class by a clear margin. See docs/BALANCE.md.
        max_hp=36,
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
    "shadow": HeroClass(
        key="shadow",
        label="Shadow",
        description="Frail assassin; blink start, first strike.",
        max_hp=32,
        attack=8,
        defense=1,
        speed=11,
        starting_items=(
            ("health_potion", 1),
            ("short_bow", 1),
            ("arrows", 8),
            ("blink_scroll", 1),
        ),
        first_strike_bonus=3,
        quest_text="fell 3 foes with a first strike",
        quest_goal=3,
    ),
    "stormcaller": HeroClass(
        key="stormcaller",
        label="Stormcaller",
        description="Lightning duelist; kills arc.",
        # The signature is paid for in staying power: defense 1
        # (below the Wanderer's 2) and 36 HP (below 40), in line
        # with the Pyromancer's fragility, traded for the
        # duelist's speed 11 and full attack 8.
        max_hp=36,
        attack=8,
        defense=1,
        speed=11,
        starting_items=(
            ("health_potion", 1),
            ("short_bow", 1),
            ("arrows", 12),
        ),
        chain_arc_divisor=2,
    ),
    "ranger": HeroClass(
        key="ranger",
        label="Ranger",
        description="Bow specialist; deadeye aim.",
        # The signature is paid for like the other specialists:
        # defense 1 and 36 HP (Pyromancer/Stormcaller fragility),
        # a soft melee attack of 7, traded for duelist speed 11,
        # the deepest quiver (20 arrows), and Deadeye — +1 bow
        # damage and +1 bow range on every shot.
        max_hp=36,
        attack=7,
        defense=1,
        speed=11,
        starting_items=(
            ("health_potion", 1),
            ("short_bow", 1),
            ("arrows", 20),
        ),
        bow_damage_bonus=1,
        bow_range_bonus=1,
    ),
    "paladin": HeroClass(
        key="paladin",
        label="Paladin",
        description="Shielded guardian; aegis per floor.",
        # The tank is paid for in pace: the slowest hero (speed 8),
        # the Warden's attack 7 and defense 3, and 44 HP — two
        # short of the Warden, who also heals on every descend.
        # The Paladin's sustain is front-loaded instead: Aegis
        # raises a fresh shield pool on every floor, so a floor
        # that goes well banks nothing and a bad one still starts
        # guarded. The ward charm is the kit's shield-adjacent
        # piece: one status refused, once.
        max_hp=44,
        attack=7,
        defense=3,
        speed=8,
        starting_items=(
            ("health_potion", 1),
            ("short_bow", 1),
            ("arrows", 8),
            ("ward_charm", 1),
        ),
        aegis_base=5,
    ),
}

DEFAULT_HERO_CLASS = "wanderer"
# Menu order for the run-start selection. Keys 4/5/6/7/8/9 pick
# the first six directly; every digit is a fixed menu key (0 is
# the tutorial, 1/2/3 the difficulties), so the Paladin — the
# seventh row — is picked with the arrow-key cursor or a tap,
# the menu's primary flow.
HERO_CLASS_ORDER = (
    "wanderer", "warden", "pyromancer", "shadow", "stormcaller",
    "ranger", "paladin",
)


def aegis_shield_amount(settings: HeroClass, level: int) -> int:
    """Shield pool ``settings``' Aegis grants on entering a floor.

    The class's ``aegis_base`` plus one per five depths (depths
    1–5 grant the base, 6–10 base + 1, and so on). Classes without
    Aegis grant 0. The grant SETS the pool to this amount, so a
    shield that survived the previous floor never stacks.
    """
    if settings.aegis_base <= 0:
        return 0
    return settings.aegis_base + max(0, level - 1) // 5


def hero_class_settings(key: str | None) -> HeroClass:
    """Settings for ``key``; unknown/missing keys fall back to Wanderer.

    Save loading validates the stored value separately, so this
    fallback only guards in-memory callers.
    """
    if isinstance(key, str) and key in HERO_CLASSES:
        return HERO_CLASSES[key]
    return HERO_CLASSES[DEFAULT_HERO_CLASS]


def normalize_hero_class(key: object) -> str:
    """A valid class key for ``key`` (Wanderer when unknown)."""
    return key if isinstance(key, str) and key in HERO_CLASSES else DEFAULT_HERO_CLASS
