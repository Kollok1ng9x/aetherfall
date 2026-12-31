"""Enchanted gear: rare weapon/armor variants with a small magic trait.

Definitions live in ``data/enchantments.json`` so the numbers are
data, not code::

    {"enchantments": {
       "plus_one":  {"suffix": "+1", "bonus": 1, ...},
       "lifesteal": {"prefix": "Vampiric", "lifesteal": 1, ...},
       "thorns":    {"prefix": "Thorned", "thorns": 1, ...}},
     "drops": {"elite_chance": 0.25, "elite_min_level": 3,
               "vault_chance": 0.3, "vault_min_level": 5}}

Rules (deliberately conservative — enchanted gear is a treat, not a
new power curve):

* Only the two equipment kinds can be enchanted: ``armor`` and
  ``melee_weapon``. ``plus_one`` adds +1 to the item's attack/defense
  bonus; ``lifesteal`` (weapons) heals 1 HP when a melee attack
  defeats an enemy; ``thorns`` (armor) reflects 1 flat damage to a
  melee attacker while the wearer survives the hit. Ranged attacks,
  poison ticks, and traps never trigger either trait.
* ``frostbrand`` (weapons) is a proc trait instead of a flat amount:
  each melee hit through the bump/reach funnel — the same funnel
  lifesteal rides — has a ``frost_chance`` (25%) to apply the
  existing ``frozen`` status (data/status_effects.json: 2 turns,
  turn-skipping, shatters on damage) to a surviving target. Bosses
  resist: the chance is halved against them. A freeze can never
  lock a target out: frozen shatters the moment damage lands, and
  whenever frozen ends — spent or shattered — the status system
  grants a turn of stun immunity, so the freed fighter always gets
  at least one action before any re-freeze can stick. The proc
  roll rides its own seeded stream (level seed +
  :data:`FROST_STREAM_OFFSET`, mixed with the turn count and the
  target tile, like trap disarming), so saving and reloading
  before a hit can never re-roll it.
* ``stormbrand`` (weapons) is the second proc trait: each melee
  hit through the same bump/reach funnel has a ``storm_chance``
  (20%) to call lightning down on the struck foe's position,
  arcing ``storm_damage`` (4, flat — it never scales) to the
  nearest *other* living enemy within ``storm_range`` (3) tiles
  of the struck target. The arc follows the codebase's secondary
  damage path (the Stormcaller's chain lightning, thorns, the
  nova): a fixed flat amount that defense does not reduce — it
  is already the small post-defense-style number — while a
  shield-bearer's shield absorbs it first. When no other enemy
  is in range nothing arcs and nothing is logged: a lone foe
  never eats a wasted proc line. The roll rides its own seeded
  stream (level seed + :data:`STORM_STREAM_OFFSET`, mixed like
  the frost roll), so saving and reloading can never re-roll a
  hit. Unlike Frostbrand there is no boss modifier: the arc is
  flat damage, and bosses take it like anyone else.
* ``venombrand`` (weapons) is the third proc trait: each melee
  hit through the same bump/reach funnel has a ``venom_chance``
  (30%) to apply the existing ``poison`` status
  (data/status_effects.json: 1 damage per turn for 3 turns,
  ignoring defense) to a surviving target. The application goes
  through the status system (``apply_status``), so a ward turns
  it aside like any other status, and reapplying follows the
  status system's own rule — refresh, never stack: the longer
  remaining duration and the stronger damage-per-turn win. Like
  Stormbrand there is no boss modifier: poison is the status
  system's flat tick, and bosses take it like anyone else. The
  roll rides its own seeded stream (level seed +
  :data:`VENOM_STREAM_OFFSET`, mixed like the frost and storm
  rolls), so saving and reloading can never re-roll a hit.
* ``voidbrand`` (weapons) is the fourth proc trait: each melee
  hit through the same bump/reach funnel has a ``void_chance``
  (20%) to apply the ``weakened`` status
  (data/status_effects.json: attack -2 for 3 turns) to a
  surviving target. The application goes through the status
  system (``apply_status``), so a ward turns it aside like any
  other status, and reapplying follows the status system's own
  rule — refresh, never stack: the longer remaining duration
  wins and the attack delta is reasserted, never added. Like
  Stormbrand and Venombrand there is no boss modifier: the
  weaken is the status system's own flat delta, and bosses take
  it like anyone else. The roll rides its own seeded stream
  (level seed + :data:`VOID_STREAM_OFFSET`, mixed like the
  other brand rolls), so saving and reloading can never re-roll
  a hit.
* ``dawnbrand`` (weapons) is the fifth proc trait and the only
  on-kill one: where the other brands roll per hit, Dawnbrand
  rolls per *kill* through the same bump/reach funnel — the
  hook lifesteal hangs on, except lifesteal heals on every kill
  and Dawnbrand heals ``dawn_heal`` (2 HP, flat — it never
  scales) only when its ``dawn_chance`` (35%) roll lands. The
  heal caps at max HP exactly like lifesteal's, and a kill at
  full HP heals nothing and logs nothing — no wasted proc line.
  Only funnel kills feed it: bow, throwing-knife, whirlwind,
  status-tick, and thorns-reflect kills never proc it, the same
  boundary lifesteal keeps. There is no boss modifier: a boss
  kill is a kill. The roll rides its own seeded stream (level
  seed + :data:`DAWN_STREAM_OFFSET`, mixed like the other
  brand rolls), so saving and reloading can never re-roll a
  kill. The offset base (45) is shared with the Alchemist's
  transmutation draw, but that is a different consumer — the
  alchemist seeds a bare ``Random(seed + 45)`` fresh at the
  moment of service and takes its first draw, while the brand
  mixes turn count and slain tile into its seed — and each
  builds its own ``Random``, so neither sequence can shift the
  other (the same sharing the frost/gambler, storm/mimic, and
  venom/cartographer offsets already live with).
* ``riftbrand`` (weapons) is the sixth proc trait and the only
  one that moves the target instead of hurting or marking it:
  each melee hit through the same bump/reach funnel has a
  ``rift_chance`` (20%) to tear a rift under a surviving target
  and deposit it on a random legal tile within ``rift_range``
  (5, Manhattan) of where it stood — the teleport destination
  rules the blink scroll and teleport traps already use (walkable
  floor, never an occupied tile, never the stairs/traps/items/
  shrines/NPC tiles), picked from the sorted legal set so a
  seeded stream reproduces it exactly. The teleport deals no
  damage and the target keeps its HP and statuses; when no legal
  tile exists in range, nothing happens. Bosses are too heavy
  for the rift: the roll is still drawn on a boss hit (the
  stream stays uniform), but the chance against a boss is zero,
  so a boss is never moved. The roll and the destination pick
  ride one seeded stream (level seed +
  :data:`RIFT_STREAM_OFFSET`, mixed with the turn count and the
  target tile like the other brand rolls, the destination drawn
  from the same ``Random`` right after the roll), so saving and
  reloading before a hit can never re-roll either.
* ``reaperbrand`` (weapons) is the seventh proc trait and the
  only one that kills outright instead of hurting, marking, or
  moving the target: each melee hit through the same bump/reach
  funnel that leaves its target *alive but at or under*
  ``reaper_threshold`` (20%) of its max HP has a
  ``reaper_chance`` (50%) to execute it. Above the line the roll
  is never consulted and the target is safe whatever it would
  have drawn; a killing hit needs no execution (the foe is
  already dead). An execution is not a removal: the target's HP
  is set to zero inside the funnel, ahead of the other per-hit
  brands (an executed foe takes no freeze, poison, weaken, or
  rift with it), and the funnel's ordinary kill handling does
  the rest — kill counting, XP, drops, and the boss-defeat check
  all fire exactly as for a damage kill, and the on-kill brands
  (lifesteal, Dawnbrand) and the Stormcaller's chain lightning
  treat the fall the same way. Bosses are executed like anyone
  else, at the same chance: boss death already flows through
  this one path, the phase and enrage checks only ever look at
  a *living* boss (so neither can trigger post-mortem), and the
  defeat check clears any pending telegraph — marks included —
  before it can erupt. The roll rides its own seeded stream
  (level seed + :data:`REAPER_STREAM_OFFSET`, mixed like the
  other brand rolls), so saving and reloading can never
  re-roll a hit.
* Enchanted gear never spawns as ordinary floor loot, so a seed's
  layout and guaranteed items are unchanged. It drops from elites
  (a chance roll on top of the guaranteed potion, from level 3),
  from the boss (guaranteed, on its tile, with the usual reward),
  and occasionally replaces a vault's consumable loot (level 5+).
  The base item matches the floor's gear tier (dagger/leather early,
  sword/chainmail mid, axe/plate deep), like the guaranteed floor
  gear in ``_spawn_items``.
* Auto-equip compares a *gear score*: bonus + ``score_bonus``.
  ``plus_one`` needs no score bonus (its +1 is already in the item
  bonus); lifesteal/thorns score +1, so a Vampiric Sword (score 3)
  replaces a plain Sword (2) but ties an Axe (3) — sidegrades are
  never auto-swapped away in either direction, first-found wins.
* The enchantment is named in the item name everywhere (``Sword
  +1``, ``Vampiric Sword``, ``Thorned Chainmail``) and marked with
  a sparkle on the board in both renderers, so it never reads by
  color alone. Item/fighter enchant fields are additive in saves;
  older saves load as unenchanted.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.items import Item

GEAR_KINDS = ("armor", "melee_weapon")

# Own RNG stream offset for the Frostbrand proc roll (see the
# module docstring); the other level-seed offsets are taken by
# layout/spawn/drop systems, and 38 is the amulet stream.
FROST_STREAM_OFFSET = 39

# Own RNG stream offset for the Stormbrand proc roll: 40 is the
# tinker's reroll stream and 41 the portal stream, so the brand
# takes 42.
STORM_STREAM_OFFSET = 42

# Own RNG stream offset for the Venombrand proc roll: 42 is
# shared by the storm roll and the mimic chest roll, so the
# brand takes the next free offset, 43.
VENOM_STREAM_OFFSET = 43

# Own RNG stream offset for the Voidbrand proc roll: 43 is
# shared by the venom roll and the cartographer's stream, so
# the brand takes the next free offset, 44.
VOID_STREAM_OFFSET = 44

# Own RNG stream offset for the Dawnbrand proc roll: 44 is
# shared by the void roll and the alchemist's placement stream,
# so the brand takes the next free offset, 45. The alchemist's
# transmutation draw also seeds from level seed + 45, but it is
# a different consumer (a bare Random(seed + 45) drawn once at
# the moment of service, against this roll's turn/tile-mixed
# seed, each on its own Random instance), so the two sequences
# never interact — the same sharing the other offsets live with.
DAWN_STREAM_OFFSET = 45

# Own RNG stream offset for the Riftbrand proc roll: 46 is the
# beastmaster's placement stream, so the brand takes the next
# free offset, 47.
RIFT_STREAM_OFFSET = 47

# Own RNG stream offset for the Reaperbrand proc roll: 48 is
# the jeweler's re-cut stream, so the brand takes the next
# free offset, 49.
REAPER_STREAM_OFFSET = 49


@dataclass(frozen=True)
class Enchantment:
    """One validated enchantment definition from the data file."""

    key: str
    prefix: str = ""
    suffix: str = ""
    kinds: tuple[str, ...] = GEAR_KINDS
    bonus: int = 0
    lifesteal: int = 0
    thorns: int = 0
    frost_chance: float = 0.0
    storm_chance: float = 0.0
    storm_damage: int = 0
    storm_range: int = 0
    venom_chance: float = 0.0
    void_chance: float = 0.0
    dawn_chance: float = 0.0
    dawn_heal: int = 0
    rift_chance: float = 0.0
    rift_range: int = 0
    reaper_chance: float = 0.0
    reaper_threshold: float = 0.0
    score_bonus: int = 0
    weight: int = 1
    min_level: int = 1
    description: str = ""

    def applies_to(self, kind: str, level: int) -> bool:
        return kind in self.kinds and level >= self.min_level


@dataclass(frozen=True)
class EnchantDropSettings:
    """Validated drop tuning from the data file's ``drops`` entry."""

    elite_chance: float = 0.25
    elite_min_level: int = 3
    vault_chance: float = 0.3
    vault_min_level: int = 5


DEFAULT_ENCHANTMENTS: tuple[Enchantment, ...] = (
    Enchantment(
        key="plus_one",
        suffix="+1",
        bonus=1,
        weight=3,
        min_level=3,
        description="+1 attack/defense bonus",
    ),
    Enchantment(
        key="lifesteal",
        prefix="Vampiric",
        kinds=("melee_weapon",),
        lifesteal=1,
        score_bonus=1,
        weight=2,
        min_level=4,
        description="heals 1 HP on a melee kill",
    ),
    Enchantment(
        key="thorns",
        prefix="Thorned",
        kinds=("armor",),
        thorns=1,
        score_bonus=1,
        weight=2,
        min_level=4,
        description="reflects 1 damage to melee attackers",
    ),
    Enchantment(
        key="frostbrand",
        prefix="Frostbrand",
        kinds=("melee_weapon",),
        frost_chance=0.25,
        score_bonus=1,
        weight=2,
        min_level=4,
        description=(
            "25% chance to freeze on a melee hit "
            "(halved against bosses)"
        ),
    ),
    Enchantment(
        key="stormbrand",
        prefix="Stormbrand",
        kinds=("melee_weapon",),
        storm_chance=0.20,
        storm_damage=4,
        storm_range=3,
        score_bonus=1,
        weight=2,
        min_level=4,
        description=(
            "20% chance on a melee hit to arc 4 lightning "
            "damage to a nearby foe"
        ),
    ),
    Enchantment(
        key="venombrand",
        prefix="Venombrand",
        kinds=("melee_weapon",),
        venom_chance=0.30,
        score_bonus=1,
        weight=2,
        min_level=4,
        description="30% chance to poison on a melee hit",
    ),
    Enchantment(
        key="voidbrand",
        prefix="Voidbrand",
        kinds=("melee_weapon",),
        void_chance=0.20,
        score_bonus=1,
        weight=2,
        min_level=4,
        description=(
            "20% chance to weaken on a melee hit "
            "(-2 attack for 3 turns)"
        ),
    ),
    Enchantment(
        key="dawnbrand",
        prefix="Dawnbrand",
        kinds=("melee_weapon",),
        dawn_chance=0.35,
        dawn_heal=2,
        score_bonus=1,
        weight=2,
        min_level=4,
        description="35% chance on a melee kill to restore 2 HP",
    ),
    Enchantment(
        key="riftbrand",
        prefix="Riftbrand",
        kinds=("melee_weapon",),
        rift_chance=0.20,
        rift_range=5,
        score_bonus=1,
        weight=2,
        min_level=4,
        description=(
            "20% chance on a melee hit to rift the foe to a "
            "random tile within 5 (bosses are too heavy to move)"
        ),
    ),
    Enchantment(
        key="reaperbrand",
        prefix="Reaperbrand",
        kinds=("melee_weapon",),
        reaper_chance=0.50,
        reaper_threshold=0.20,
        score_bonus=1,
        weight=2,
        min_level=4,
        description=(
            "50% chance on a melee hit to execute a foe at or "
            "under 20% health"
        ),
    ),
)

DEFAULT_DROP_SETTINGS = EnchantDropSettings()


def _text(template: dict, key: str, fallback: str = "") -> str:
    value = template.get(key, fallback)
    return value if isinstance(value, str) else fallback


def _int(template: dict, key: str, fallback: int, minimum: int) -> int:
    value = template.get(key, fallback)
    if isinstance(value, bool) or not isinstance(value, int):
        return fallback
    return max(minimum, value)


def _chance(template: dict, key: str, fallback: float) -> float:
    value = template.get(key, fallback)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    return min(1.0, max(0.0, float(value)))


def enchantments_from_templates(data: object) -> tuple[Enchantment, ...]:
    """Build enchantments from the data file mapping, safely.

    Missing or invalid entries fall back field by field (or to the
    built-in defaults when nothing usable remains), so a hand-edited
    ``data/enchantments.json`` can tune loot but never crash drops.
    Numbers are clamped to small non-negative values: an enchantment
    is a nudge, never a second character sheet.
    """
    if not isinstance(data, dict):
        return DEFAULT_ENCHANTMENTS
    entries = data.get("enchantments")
    if not isinstance(entries, dict) or not entries:
        return DEFAULT_ENCHANTMENTS
    defaults = {enchant.key: enchant for enchant in DEFAULT_ENCHANTMENTS}
    parsed: list[Enchantment] = []
    for key, template in entries.items():
        if not isinstance(key, str) or not key or not isinstance(template, dict):
            continue
        fallback = defaults.get(key, Enchantment(key=key))
        kinds_value = template.get("applies_to", fallback.kinds)
        kinds = (
            tuple(kind for kind in kinds_value if kind in GEAR_KINDS)
            if isinstance(kinds_value, (list, tuple))
            else fallback.kinds
        )
        if not kinds:
            continue
        parsed.append(
            Enchantment(
                key=key,
                prefix=_text(template, "prefix", fallback.prefix),
                suffix=_text(template, "suffix", fallback.suffix),
                kinds=kinds,
                bonus=min(2, _int(template, "bonus", fallback.bonus, 0)),
                lifesteal=min(
                    2, _int(template, "lifesteal", fallback.lifesteal, 0)
                ),
                thorns=min(2, _int(template, "thorns", fallback.thorns, 0)),
                frost_chance=_chance(
                    template, "frost_chance", fallback.frost_chance
                ),
                storm_chance=_chance(
                    template, "storm_chance", fallback.storm_chance
                ),
                storm_damage=min(
                    10, _int(template, "storm_damage", fallback.storm_damage, 0)
                ),
                storm_range=min(
                    6, _int(template, "storm_range", fallback.storm_range, 0)
                ),
                venom_chance=_chance(
                    template, "venom_chance", fallback.venom_chance
                ),
                void_chance=_chance(
                    template, "void_chance", fallback.void_chance
                ),
                dawn_chance=_chance(
                    template, "dawn_chance", fallback.dawn_chance
                ),
                dawn_heal=min(
                    4, _int(template, "dawn_heal", fallback.dawn_heal, 0)
                ),
                rift_chance=_chance(
                    template, "rift_chance", fallback.rift_chance
                ),
                rift_range=min(
                    6, _int(template, "rift_range", fallback.rift_range, 0)
                ),
                reaper_chance=_chance(
                    template, "reaper_chance", fallback.reaper_chance
                ),
                reaper_threshold=_chance(
                    template, "reaper_threshold", fallback.reaper_threshold
                ),
                score_bonus=min(
                    2, _int(template, "score_bonus", fallback.score_bonus, 0)
                ),
                weight=_int(template, "weight", fallback.weight, 1),
                min_level=_int(
                    template, "min_level", fallback.min_level, 1
                ),
                description=_text(
                    template, "description", fallback.description
                ),
            )
        )
    return tuple(parsed) if parsed else DEFAULT_ENCHANTMENTS


def drop_settings_from_template(data: object) -> EnchantDropSettings:
    """Build drop tuning from the data file mapping, safely."""
    if not isinstance(data, dict):
        return DEFAULT_DROP_SETTINGS
    template = data.get("drops")
    if not isinstance(template, dict):
        return DEFAULT_DROP_SETTINGS

    def _chance(key: str, fallback: float) -> float:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return fallback
        return min(1.0, max(0.0, float(value)))

    return EnchantDropSettings(
        elite_chance=_chance(
            "elite_chance", DEFAULT_DROP_SETTINGS.elite_chance
        ),
        elite_min_level=_int(
            template,
            "elite_min_level",
            DEFAULT_DROP_SETTINGS.elite_min_level,
            1,
        ),
        vault_chance=_chance(
            "vault_chance", DEFAULT_DROP_SETTINGS.vault_chance
        ),
        vault_min_level=_int(
            template,
            "vault_min_level",
            DEFAULT_DROP_SETTINGS.vault_min_level,
            1,
        ),
    )


def enchantment_by_key(
    enchantments: tuple[Enchantment, ...], key: str
) -> Enchantment | None:
    """The enchantment named ``key``, or None (unknown/removed data)."""
    return next((e for e in enchantments if e.key == key), None)


def enchanted_name(base_name: str, enchantment: Enchantment) -> str:
    """Display name, e.g. ``Sword +1`` / ``Vampiric Sword``."""
    name = base_name
    if enchantment.prefix:
        name = f"{enchantment.prefix} {name}"
    if enchantment.suffix:
        name = f"{name} {enchantment.suffix}"
    return name


def enchantment_label(enchantment: Enchantment) -> str:
    """Short plain name for the trait itself: ``Vampiric``, ``+1``.

    The affix the gear name carries, so prose that names an
    enchantment (a forge shrine's offer, say) uses the same word
    the player already reads on their weapon.
    """
    return enchantment.prefix or enchantment.suffix or enchantment.key


def apply_enchantment(item: Item, enchantment: Enchantment) -> Item:
    """Enchant a freshly built gear item in place; returns it.

    Idempotent per enchantment: re-applying the same enchantment
    never stacks its bonus or name affix (the replaced-gear drop
    path rebuilds from the base template and re-applies once).
    Non-gear items are returned untouched.
    """
    if item.kind not in GEAR_KINDS or item.enchant == enchantment.key:
        return item
    item.enchant = enchantment.key
    item.enchant_score = enchantment.score_bonus
    item.lifesteal = enchantment.lifesteal
    item.thorns = enchantment.thorns
    item.frost_chance = enchantment.frost_chance
    item.storm_chance = enchantment.storm_chance
    item.storm_damage = enchantment.storm_damage
    item.storm_range = enchantment.storm_range
    item.venom_chance = enchantment.venom_chance
    item.void_chance = enchantment.void_chance
    item.dawn_chance = enchantment.dawn_chance
    item.dawn_heal = enchantment.dawn_heal
    item.rift_chance = enchantment.rift_chance
    item.rift_range = enchantment.rift_range
    item.reaper_chance = enchantment.reaper_chance
    item.reaper_threshold = enchantment.reaper_threshold
    if item.kind == "armor":
        item.defense_bonus += enchantment.bonus
    else:
        item.attack_bonus += enchantment.bonus
    item.name = enchanted_name(item.name, enchantment)
    return item


def choose_enchantment(
    rng: random.Random,
    enchantments: tuple[Enchantment, ...],
    *,
    kind: str,
    level: int,
) -> Enchantment | None:
    """Weighted pick among enchantments legal for ``kind``/``level``."""
    legal = [e for e in enchantments if e.applies_to(kind, level)]
    if not legal:
        return None
    return rng.choices(legal, weights=[e.weight for e in legal])[0]


def gear_base_key(kind: str, level: int) -> str:
    """Base gear item key for a floor, matching ``_spawn_items`` tiers."""
    if kind == "armor":
        return (
            "plate_armor"
            if level >= 6
            else "chainmail"
            if level >= 3
            else "leather_armor"
        )
    return "axe" if level >= 6 else "sword" if level >= 3 else "dagger"


def frost_proc_chance(chance: float, *, is_boss: bool) -> float:
    """Effective Frostbrand freeze chance for one melee hit.

    Bosses resist the brand: the chance is halved against them, so
    a quarter of ordinary hits freeze a regular foe but only one in
    eight freezes a boss. The status system's own thaw immunity
    (core/status.py) does the rest of the anti-lock work.
    """
    chance = min(1.0, max(0.0, chance))
    return chance / 2 if is_boss else chance


def roll_frost_proc(
    rng: random.Random, chance: float, *, is_boss: bool
) -> bool:
    """Roll one Frostbrand proc on ``rng`` (the caller's stream)."""
    return rng.random() < frost_proc_chance(chance, is_boss=is_boss)


def roll_storm_proc(rng: random.Random, chance: float) -> bool:
    """Roll one Stormbrand proc on ``rng`` (the caller's stream).

    No boss modifier: unlike the freeze, the arc is flat damage,
    and every target — boss included — takes it the same way.
    The chance clamps to 0..1 exactly like the frost roll's.
    """
    return rng.random() < min(1.0, max(0.0, chance))


def roll_venom_proc(rng: random.Random, chance: float) -> bool:
    """Roll one Venombrand proc on ``rng`` (the caller's stream).

    No boss modifier: unlike the freeze, the poison is the status
    system's own flat tick, and every target — boss included —
    takes it the same way. The chance clamps to 0..1 exactly like
    the frost and storm rolls'.
    """
    return rng.random() < min(1.0, max(0.0, chance))


def roll_void_proc(rng: random.Random, chance: float) -> bool:
    """Roll one Voidbrand proc on ``rng`` (the caller's stream).

    No boss modifier: unlike the freeze, the weaken is the status
    system's own flat delta, and every target — boss included —
    takes it the same way. The chance clamps to 0..1 exactly like
    the frost, storm, and venom rolls'.
    """
    return rng.random() < min(1.0, max(0.0, chance))


def roll_dawn_proc(rng: random.Random, chance: float) -> bool:
    """Roll one Dawnbrand proc on ``rng`` (the caller's stream).

    Rolled once per melee kill (not per hit — Dawnbrand is the
    on-kill brand), with no boss modifier: a boss kill is a kill,
    and the heal it buys is the data's flat amount. The chance
    clamps to 0..1 exactly like the other brand rolls'.
    """
    return rng.random() < min(1.0, max(0.0, chance))


def rift_proc_chance(chance: float, *, is_boss: bool) -> float:
    """Effective Riftbrand rift chance for one melee hit.

    Bosses are too heavy for the rift: the chance against them is
    zero, so a boss is never moved. Ordinary foes take the full
    data chance (clamped to 0..1 like the other brand rolls).
    """
    if is_boss:
        return 0.0
    return min(1.0, max(0.0, chance))


def roll_rift_proc(
    rng: random.Random, chance: float, *, is_boss: bool
) -> bool:
    """Roll one Riftbrand proc on ``rng`` (the caller's stream).

    The draw happens on every hit, boss hits included, so the
    stream stays uniform; against a boss the chance is zero (see
    :func:`rift_proc_chance`) and the roll can never land.
    """
    return rng.random() < rift_proc_chance(chance, is_boss=is_boss)


def reaper_execute_line(max_hp: int, threshold: float) -> int:
    """Highest HP at or under which Reaperbrand may execute.

    The line is the data fraction of the target's max HP,
    truncated: a 30 HP foe at the 20% threshold is executable at
    6 HP and safe at 7, and a 33 HP foe at 6 (7 would be over
    20%). The threshold clamps to 0..1 like the brand chances.
    """
    if max_hp <= 0:
        return 0
    return int(max_hp * min(1.0, max(0.0, threshold)))


def reaper_can_execute(hp: int, max_hp: int, threshold: float) -> bool:
    """True when a *surviving* fighter is at or under the line.

    A fighter at 0 HP is already dead — never "executable" — and
    a fighter above the line is never executed, whatever a roll
    would draw: the caller consults the roll only when this is
    true.
    """
    return 0 < hp <= reaper_execute_line(max_hp, threshold)


def roll_reaper_proc(rng: random.Random, chance: float) -> bool:
    """Roll one Reaperbrand execution on ``rng`` (the caller's stream).

    No boss modifier: unlike the freeze (halved) and the rift
    (refused), an execution kills through the same unified kill
    path every death uses, so bosses take the data chance like
    anyone else. The chance clamps to 0..1 exactly like the
    other brand rolls'.
    """
    return rng.random() < min(1.0, max(0.0, chance))
