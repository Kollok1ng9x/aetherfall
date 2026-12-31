"""Elite enemy variants: rarer, tougher, guaranteed potion drop.

Each elite also rolls one **affix** (vampiric, thorns, swift,
armored, explosive, barbed, regenerating) from ``data/elites.json``. The affix is named in
the enemy's name (``Vampiric Elite Goblin Skirmisher``) so every log
line, target label, and inspect title carries it, and a distinct
shape badge is drawn on the elite ring (droplet / spikes / chevrons /
shield / burst / spiked ball / cross — never color alone). In exchange for the affix
ability, an affixed elite keeps only part of the plain elite stat
bonus (lower HP multiplier and attack bonus, per-affix in the data),
so affixes add variety without making Normal harder overall. The
affix roll uses its own floor-seeded RNG stream (level seed + 15) in
the front end, so which enemies are elite is exactly as before for a
given seed — only their affix is new. Affix state is saved additively
on the fighter; older saves load as plain (unaffixed) elites.

Modifiers live in ``data/elites.json`` (one ``elite`` entry) so the
numbers are data, not code::

    {"elite": {"name_prefix": "Elite", "min_level": 3, "chance": 0.12,
               "hp_multiplier": 2.0, "attack_bonus": 2,
               "ranged_attack_bonus": 2, "drop_item": "health_potion",
               "marker": "star"}}

Rules:

* From ``min_level`` (3) on, each normally spawned enemy independently
  rolls ``chance`` (12%) to spawn elite. The roll uses its own
  floor-seeded RNG stream in the front end, so elite rolls never change
  a seed's layout, enemy types, positions, items, or traps — only which
  already-spawned enemies are elite. The same seed + difficulty +
  level therefore always produces the same elites.
* An elite's HP (current and max, scaled after difficulty bonuses) is
  multiplied and rounded up; melee and ranged attack each gain the
  configured bonus. Defense, speed, tier, and status-on-hit are
  unchanged, so an elite is recognizably its base enemy, just harder.
* The name gains the prefix (``Elite Goblin Skirmisher``) everywhere
  names are shown (log, targeting, HUD), and both renderers draw a
  star marker + ring, so elites never rely on color alone.
* The boss is never elite: boss spawns skip the roll entirely.
* Defeating an elite guarantees a ``drop_item`` (health potion) on its
  tile, exactly once, however it died (melee, bow, or poison). The
  front end drops it when the kill is recorded; ``elite_drop_claimed``
  on the fighter (saved) makes double-drops impossible.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter


@dataclass(frozen=True)
class EliteSettings:
    """Validated elite modifiers from ``data/elites.json``."""

    name_prefix: str = "Elite"
    min_level: int = 3
    chance: float = 0.12
    hp_multiplier: float = 2.0
    attack_bonus: int = 2
    ranged_attack_bonus: int = 2
    drop_item: str = "health_potion"
    marker: str = "star"


DEFAULT_ELITE_SETTINGS = EliteSettings()


def elite_settings_from_template(template: object) -> EliteSettings:
    """Build settings from the ``elite`` data entry, safely.

    Missing or invalid fields fall back to the defaults field by field,
    so a hand-edited ``data/elites.json`` can tune elites but never
    crash spawning. ``chance`` is clamped to [0, 1] and the HP
    multiplier to at least 1 (an elite is never weaker than its base).
    """
    if not isinstance(template, dict):
        return DEFAULT_ELITE_SETTINGS

    def _text(key: str, fallback: str) -> str:
        value = template.get(key, fallback)
        return value if isinstance(value, str) and value else fallback

    def _int(key: str, fallback: int, minimum: int) -> int:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, int):
            return fallback
        return max(minimum, value)

    def _float(key: str, fallback: float) -> float:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return fallback
        return float(value)

    return EliteSettings(
        name_prefix=_text("name_prefix", DEFAULT_ELITE_SETTINGS.name_prefix),
        min_level=_int("min_level", DEFAULT_ELITE_SETTINGS.min_level, 1),
        chance=min(1.0, max(0.0, _float("chance", DEFAULT_ELITE_SETTINGS.chance))),
        hp_multiplier=max(
            1.0, _float("hp_multiplier", DEFAULT_ELITE_SETTINGS.hp_multiplier)
        ),
        attack_bonus=_int(
            "attack_bonus", DEFAULT_ELITE_SETTINGS.attack_bonus, 0
        ),
        ranged_attack_bonus=_int(
            "ranged_attack_bonus",
            DEFAULT_ELITE_SETTINGS.ranged_attack_bonus,
            0,
        ),
        drop_item=_text("drop_item", DEFAULT_ELITE_SETTINGS.drop_item),
        marker=_text("marker", DEFAULT_ELITE_SETTINGS.marker),
    )


def should_spawn_elite(
    rng: random.Random,
    *,
    level: int,
    settings: EliteSettings = DEFAULT_ELITE_SETTINGS,
    is_boss: bool = False,
) -> bool:
    """One elite roll. Bosses and shallow floors never roll elite.

    The RNG is only drawn from when a roll actually happens, keeping
    the elite stream aligned to eligible enemies in spawn order.
    """
    if is_boss or level < settings.min_level or settings.chance <= 0:
        return False
    return rng.random() < settings.chance


@dataclass(frozen=True)
class AffixSettings:
    """One elite affix: identity plus its mechanical knobs.

    Mechanics are parameter-driven, not key-driven: any affix with
    ``drain_fraction`` drains, any with ``thorns_damage`` reflects
    melee hits, any with ``thorns_fraction`` reflects a fraction of
    the damage it takes from melee hits, and so on, so a hand-edited
    ``data/elites.json`` can invent affixes from the same parts. The stat fields *replace*
    part of the plain elite bonus (see module docstring): the
    defaults (HP x1.6, attack +1 instead of x2.0/+2) are the
    conservative trade for the ability.
    """

    key: str
    name: str
    marker: str
    description: str
    weight: float = 1.0
    hp_multiplier: float = 1.6
    attack_bonus: int = 1
    ranged_attack_bonus: int = 1
    defense_bonus: int = 0
    speed_bonus: int = 0
    # Heal this fraction of damage dealt (rounded down, min 1).
    drain_fraction: float = 0.0
    # Flat damage reflected to a melee attacker.
    thorns_damage: int = 0
    # Fraction of the HP damage taken from a melee hit reflected
    # back at the attacker (rounded down, min 1 before armor),
    # capped at ``thorns_cap`` raw damage per hit (0 = uncapped)
    # before the attacker's defense blunts it like any attack.
    thorns_fraction: float = 0.0
    thorns_cap: int = 0
    # Extra movement steps per enemy turn (never extra attacks).
    extra_steps: int = 0
    # On death, prime a blast: damage to everything within
    # ``blast_radius`` (Chebyshev) after ``fuse_turns`` player turns.
    blast_damage: int = 0
    blast_radius: int = 1
    fuse_turns: int = 2
    # HP mended at the start of the bearer's own turn (see
    # ``affix_regen_tick``): never above max HP, never on the turn
    # the bearer spawns, and suppressed while a damaging status
    # (poison/venom) is in its veins.
    regen_per_turn: int = 0


# Built-in affixes, mirroring data/elites.json; used when the data
# file or its ``affixes`` entry is missing/invalid.
DEFAULT_AFFIXES: tuple[AffixSettings, ...] = (
    AffixSettings(
        key="vampiric", name="Vampiric", marker="droplet",
        description="Heals for half the damage it deals.",
        drain_fraction=0.5,
    ),
    AffixSettings(
        key="thorns", name="Thorned", marker="spikes",
        description="Melee attackers take 1 thorn damage per hit.",
        thorns_damage=1,
    ),
    AffixSettings(
        key="swift", name="Swift", marker="chevrons",
        description="Moves an extra tile each turn (no extra attack).",
        speed_bonus=3, extra_steps=1,
    ),
    AffixSettings(
        key="armored", name="Armored", marker="shield",
        description="Plated: +2 defense.",
        defense_bonus=2,
    ),
    AffixSettings(
        key="explosive", name="Explosive", marker="burst",
        description=(
            "Its corpse bursts 2 turns after death, hurting "
            "everything on the marked tiles. Move clear!"
        ),
        blast_damage=5, blast_radius=1, fuse_turns=2,
    ),
    AffixSettings(
        key="barbed", name="Barbed", marker="barbs",
        description=(
            "Half the damage it takes from melee hits is reflected "
            "back at the attacker, blunted by their armor "
            "(max 5 per hit). Ranged attacks are safe."
        ),
        thorns_fraction=0.5, thorns_cap=5,
    ),
    AffixSettings(
        key="regenerating", name="Regenerating", marker="cross",
        description=(
            "Mends 2 HP at the start of its turn. Poison or venom "
            "in its veins stops the mending."
        ),
        regen_per_turn=2,
    ),
)

AFFIX_MARKERS = (
    "droplet", "spikes", "chevrons", "shield", "burst", "barbs", "cross",
)


def affixes_from_template(template: object) -> tuple[AffixSettings, ...]:
    """Build affixes from the ``affixes`` data entry, safely.

    ``template`` maps affix key -> field dict. Missing/invalid
    entries fall back to the built-in affix of the same key (or are
    skipped for unknown keys with no usable name), field by field,
    so tuning data can never crash spawning. An empty/invalid entry
    means the built-in set; an explicit empty dict disables affixes
    (plain elites, exactly the pre-affix behavior).
    """
    if template is None:
        return DEFAULT_AFFIXES
    if not isinstance(template, dict):
        return DEFAULT_AFFIXES
    if not template:
        return ()
    defaults = {affix.key: affix for affix in DEFAULT_AFFIXES}
    affixes: list[AffixSettings] = []
    for key, entry in template.items():
        if not isinstance(key, str) or not key or not isinstance(entry, dict):
            continue
        base = defaults.get(key)

        def _text(field: str, fallback: str, entry: dict = entry) -> str:
            value = entry.get(field, fallback)
            return value if isinstance(value, str) and value else fallback

        def _int(field: str, fallback: int, minimum: int, maximum: int,
                 entry: dict = entry) -> int:
            value = entry.get(field, fallback)
            if isinstance(value, bool) or not isinstance(value, int):
                return fallback
            return min(maximum, max(minimum, value))

        def _float(field: str, fallback: float, entry: dict = entry) -> float:
            value = entry.get(field, fallback)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return fallback
            return float(value)

        name = _text("name", base.name if base else "")
        if not name:
            continue
        marker = _text("marker", base.marker if base else "burst")
        if marker not in AFFIX_MARKERS:
            marker = base.marker if base else "burst"
        affixes.append(
            AffixSettings(
                key=key,
                name=name,
                marker=marker,
                description=_text(
                    "description", base.description if base else ""
                ),
                weight=max(0.0, _float("weight", base.weight if base else 1.0)),
                hp_multiplier=max(
                    1.0,
                    _float(
                        "hp_multiplier",
                        base.hp_multiplier if base else 1.6,
                    ),
                ),
                attack_bonus=_int(
                    "attack_bonus", base.attack_bonus if base else 1, 0, 99
                ),
                ranged_attack_bonus=_int(
                    "ranged_attack_bonus",
                    base.ranged_attack_bonus if base else 1,
                    0, 99,
                ),
                defense_bonus=_int(
                    "defense_bonus", base.defense_bonus if base else 0, 0, 99
                ),
                speed_bonus=_int(
                    "speed_bonus", base.speed_bonus if base else 0, 0, 99
                ),
                drain_fraction=min(
                    1.0,
                    max(
                        0.0,
                        _float(
                            "drain_fraction",
                            base.drain_fraction if base else 0.0,
                        ),
                    ),
                ),
                thorns_damage=_int(
                    "thorns_damage", base.thorns_damage if base else 0, 0, 99
                ),
                thorns_fraction=min(
                    1.0,
                    max(
                        0.0,
                        _float(
                            "thorns_fraction",
                            base.thorns_fraction if base else 0.0,
                        ),
                    ),
                ),
                thorns_cap=_int(
                    "thorns_cap", base.thorns_cap if base else 0, 0, 99
                ),
                extra_steps=_int(
                    "extra_steps", base.extra_steps if base else 0, 0, 3
                ),
                blast_damage=_int(
                    "blast_damage", base.blast_damage if base else 0, 0, 99
                ),
                blast_radius=_int(
                    "blast_radius", base.blast_radius if base else 1, 0, 3
                ),
                fuse_turns=_int(
                    "fuse_turns", base.fuse_turns if base else 2, 1, 9
                ),
                regen_per_turn=_int(
                    "regen_per_turn", base.regen_per_turn if base else 0, 0, 99
                ),
            )
        )
    return tuple(affixes)


def roll_affix(
    rng: random.Random,
    affixes: tuple[AffixSettings, ...] = DEFAULT_AFFIXES,
) -> AffixSettings | None:
    """One weighted affix roll; ``None`` when no affix can roll.

    Draws exactly once when a roll happens, so the affix stream
    stays aligned to elites in spawn order.
    """
    pool = [affix for affix in affixes if affix.weight > 0]
    if not pool:
        return None
    total = sum(affix.weight for affix in pool)
    pick = rng.random() * total
    for affix in pool:
        pick -= affix.weight
        if pick < 0:
            return affix
    return pool[-1]


def apply_elite(
    fighter: Fighter,
    settings: EliteSettings,
    affix: AffixSettings | None = None,
) -> Fighter:
    """Turn a freshly spawned enemy elite, in place; returns it.

    With ``affix``, the affix's reduced stat trade replaces part of
    the plain elite bonus and the name becomes
    ``<Affix> Elite <base>``; the affix's mechanical parameters are
    snapshotted onto the fighter (and saved), so later data tuning
    never rewrites a run in progress. Idempotent: applying twice
    never stacks the scaling or the name prefix. Call at spawn time
    (full HP), after difficulty scaling.
    """
    if fighter.is_elite or fighter.is_boss:
        return fighter
    fighter.is_elite = True
    fighter.elite_drop = settings.drop_item
    hp_multiplier = affix.hp_multiplier if affix else settings.hp_multiplier
    attack_bonus = affix.attack_bonus if affix else settings.attack_bonus
    ranged_bonus = (
        affix.ranged_attack_bonus if affix else settings.ranged_attack_bonus
    )
    prefix = f"{settings.name_prefix} "
    if affix is not None:
        prefix = f"{affix.name} {prefix}"
        fighter.elite_affix = affix.key
        fighter.affix_marker = affix.marker
        fighter.affix_drain_fraction = affix.drain_fraction
        fighter.affix_thorns_damage = affix.thorns_damage
        fighter.affix_thorns_fraction = affix.thorns_fraction
        fighter.affix_thorns_cap = affix.thorns_cap
        fighter.affix_extra_steps = affix.extra_steps
        fighter.affix_blast_damage = affix.blast_damage
        fighter.affix_blast_radius = affix.blast_radius
        fighter.affix_fuse_turns = affix.fuse_turns
        fighter.affix_regen_per_turn = affix.regen_per_turn
        # Spawn grace: the mending never lands on the turn the
        # elite appears; its first tick only spends this delay
        # (see ``affix_regen_tick``).
        fighter.affix_regen_delay = 1 if affix.regen_per_turn > 0 else 0
        fighter.defense += affix.defense_bonus
        fighter.speed += affix.speed_bonus
    if not fighter.name.startswith(prefix):
        fighter.name = prefix + fighter.name
    fighter.max_hp = math.ceil(fighter.max_hp * hp_multiplier)
    fighter.hp = math.ceil(fighter.hp * hp_multiplier)
    fighter.attack += attack_bonus
    if fighter.ranged_attack is not None:
        fighter.ranged_attack += ranged_bonus
    return fighter


def blast_tiles(
    center: tuple[int, int], radius: int
) -> list[tuple[int, int]]:
    """Tiles a primed blast covers: a Chebyshev square around center."""
    radius = max(0, radius)
    return [
        (center[0] + dx, center[1] + dy)
        for dy in range(-radius, radius + 1)
        for dx in range(-radius, radius + 1)
    ]


def affix_regen_tick(fighter: Fighter, *, dosed: bool = False) -> str:
    """Start-of-turn mending for a Regenerating elite; log line or ``""``.

    Mirrors ``core.enemy_wave2.shield_regen_tick``: the caller logs
    the line only when the bearer is visible, so the heal itself
    never leaks an unseen enemy. Rules:

    * Only a living bearer with ``affix_regen_per_turn`` > 0 mends.
    * The spawn turn never mends: ``affix_regen_delay`` (set to 1
      when the affix is applied) is spent by the first tick, so a
      hero who wounds the elite with the floor's first action is
      not answered by an instant mend.
    * A damaging status in the bearer's veins — poison or venom,
      the game's damage-over-time statuses — holds the mending
      shut while it lasts. (There is no burning status; the
      poison-tipped bow is the readable counter.) ``dosed`` lets
      the caller report a dose that was active at the very start
      of the turn but already ticked its last and expired before
      the mend is resolved (the front end ticks statuses first):
      that turn's mending stays shut too.
    * The mend never exceeds max HP, and a bearer already at full
      HP mends nothing: no line, and the frame observer sees no HP
      change, so no heal floater either.
    """
    if fighter.affix_regen_per_turn <= 0 or not fighter.is_alive:
        return ""
    if fighter.affix_regen_delay > 0:
        fighter.affix_regen_delay -= 1
        return ""
    if dosed or any(
        status.damage_per_turn > 0 for status in fighter.statuses
    ):
        return ""
    healed = min(fighter.affix_regen_per_turn, fighter.max_hp - fighter.hp)
    if healed <= 0:
        return ""
    fighter.hp += healed
    return f"{fighter.name} regenerates {healed} HP."


def affix_marker_shapes(
    marker: str, cx: float, cy: float, r: float
) -> list[tuple[str, tuple]]:
    """Badge geometry for an affix marker, centered at (cx, cy).

    Returns ``(kind, points)`` shapes — ``"polygon"`` (filled),
    ``"lines"`` (open polyline), ``"circle"`` ((cx, cy, radius)) —
    so the renderer only strokes/fills and tests can assert every
    affix reads as a different silhouette in either palette/mode.
    Unknown markers fall back to the burst.
    """
    if marker == "droplet":  # vampiric: a blood drop
        return [
            ("polygon", (
                (cx, cy - r), (cx + r * 0.75, cy + r * 0.35),
                (cx + r * 0.45, cy + r * 0.85), (cx - r * 0.45, cy + r * 0.85),
                (cx - r * 0.75, cy + r * 0.35),
            )),
        ]
    if marker == "spikes":  # thorns: three upward spikes on a base
        points = [(cx - r, cy + r * 0.8)]
        for i in range(3):
            base_x = cx - r + (2 * r / 3) * i
            points.append((base_x + r / 3, cy - r * 0.9))
            points.append((base_x + 2 * r / 3, cy + r * 0.8))
        return [("polygon", tuple(points))]
    if marker == "chevrons":  # swift: double right chevron
        shapes = []
        for offset in (-r * 0.55, r * 0.35):
            shapes.append(("lines", (
                (cx + offset - r * 0.45, cy - r * 0.8),
                (cx + offset + r * 0.45, cy),
                (cx + offset - r * 0.45, cy + r * 0.8),
            )))
        return shapes
    if marker == "shield":  # armored: a heater shield
        return [
            ("polygon", (
                (cx - r * 0.8, cy - r * 0.85), (cx + r * 0.8, cy - r * 0.85),
                (cx + r * 0.8, cy + r * 0.1), (cx, cy + r),
                (cx - r * 0.8, cy + r * 0.1),
            )),
        ]
    if marker == "barbs":  # barbed: a spiked ball — hub and cross spikes
        return [
            ("circle", (cx, cy, r * 0.4)),
            ("lines", (
                (cx - r, cy - r), (cx + r, cy + r),
            )),
            ("lines", (
                (cx + r, cy - r), (cx - r, cy + r),
            )),
            ("lines", (
                (cx - r, cy), (cx + r, cy),
            )),
            ("lines", (
                (cx, cy - r), (cx, cy + r),
            )),
        ]
    if marker == "cross":  # regenerating: a mending cross
        w = r * 0.38
        return [
            ("polygon", (
                (cx - w, cy - r), (cx + w, cy - r),
                (cx + w, cy - w), (cx + r, cy - w),
                (cx + r, cy + w), (cx + w, cy + w),
                (cx + w, cy + r), (cx - w, cy + r),
                (cx - w, cy + w), (cx - r, cy + w),
                (cx - r, cy - w), (cx - w, cy - w),
            )),
        ]
    # burst (explosive, and the fallback): eight-point star
    points = []
    for i in range(16):
        angle = math.pi * i / 8
        radius = r if i % 2 == 0 else r * 0.45
        points.append((
            cx + radius * math.cos(angle), cy + radius * math.sin(angle)
        ))
    return [("polygon", tuple(points))]
