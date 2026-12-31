"""Shrine interactables: one meaningful boon, once per shrine.

Rules live in ``data/shrines.json`` (the ``healing_shrine`` entry) so
the heal amount and frequency are data, not code::

    {"healing_shrine": {"name": "Healing Shrine", "heal_fraction": 0.4,
                        "min_level": 2, "chance": 0.5, "glyph": "&",
                        "color": [95, 235, 170]}}

Design (kept small and predictable, like traps and locked doors):

* From ``min_level`` (2), each floor has a ``chance`` (50%) to hold
  one shrine — some floors, not every floor, so potions still matter.
  Placement uses its own floor-seeded RNG stream (level seed + 6,
  after enemies/items/traps/elites/doors) and runs last, on a tile
  nothing else claimed, so adding shrines never changes a seed's
  layout, enemy/item/trap/door spawns, or elites — only the shrine
  itself is new.
* Candidates are floor tiles in rooms beyond the hero's spawn room,
  excluding the stairs, hero spawn, locked-door tile and alcove,
  traps, enemies (including the boss), and every floor item
  (guaranteed items included), via the caller's ``occupied`` set.
  Normal rooms are all reachable without a key (the locked alcove
  is the only sealed tile and is never a candidate), so a shrine is
  always reachable without unlocking anything. On boss floors the
  stairs/boss room is also excluded: the shrine is a pre-boss
  breather elsewhere on the floor, never a heal inside the arena.
* Interaction is stepping onto the shrine tile, like pickups and
  traps — no new key to learn. While hurt, stepping on an unused
  shrine heals ``heal_fraction`` of max HP (rounded, at least 1,
  capped at max HP) and spends it; the move itself is the turn, so
  enemies still act afterwards. At full HP stepping on it spends
  nothing (the game logs a hint) — leave and step back on when
  hurt. A spent shrine is ordinary walkable floor: crossing it
  costs only the normal move, never an extra turn. Standing on a
  shrine and waiting does not use it; only stepping onto it does.
* The shrine tile stays floor in the grid, so field of view, line
  of sight, and enemy pathfinding treat it as passable with no
  special cases. Enemies may path over or stand on it; they never
  use it and it never heals them. Blink scrolls never land on a
  shrine (see ``core/blink.py``), so a blink cannot spend one by
  accident. Healing does not cure poison or any other status.

The ward shrine (``ward_shrine``, 0.13.0) is the second kind: same
placement rules, its own RNG stream (level seed + 7, placed after
the healing shrine and avoiding its tile), so adding it never
changes a seed's layout, spawns, or healing shrine — only the ward
shrine itself is new. From level 2 each floor has a 35% chance to
hold one, independently of the healing shrine, so a floor may hold
both, either, or neither. Stepping onto a ready ward shrine clears
every negative status (poison, stun, frozen — never regeneration)
and steadies the hero (``stun_immunity`` raised to ``ward_turns``,
3) once, then spends it; because the cure lands as the hero steps
on, that turn's poison tick never happens. The no-benefit rule
mirrors healing at full HP: with nothing to clear *and* already
steadied, stepping on it spends nothing and it stays ready. With
nothing to clear but no steadied turns, the steadied grant alone
is the benefit and spends it. A spent ward shrine is ordinary
floor, exactly like a spent healing shrine.

The forge shrine (``forge_shrine``) is the third kind: same
placement rules, its own RNG stream (level seed + 36, placed after
the healing and ward shrines and avoiding their tiles). From
level 3 each floor has a 30% chance to hold one. Where the other
shrines fire on the step itself, the forge shrine opens a choice
overlay (like a god shrine): for gold — ``forge_base_cost`` plus
``forge_cost_per_level`` per depth (30 + 10/level from the data
file) — it imbues the hero's equipped melee weapon with one
enchantment rolled at generation time from the weapon-legal
enchantments (``core/enchantments.py`` kinds/weights at that
depth), drawn from the placement stream after the tile so the
offer is part of the floor, not of the moment. If the equipped
weapon already carries the offered enchantment, the forge
re-rolls its offer once (excluding the carried one) the first
time the hero steps up; the re-roll is stored on the shrine, so
closing and reopening the choice can never fish for a better
offer, and when nothing else is legal at this depth the offer is
simply void — the overlay says so and nothing can be bought. If
the weapon carries a *different* enchantment, the overlay names
both and the imbue replaces only on the hero's explicit confirm;
declining is free and the shrine stays ready. One successful
imbue spends the shrine; a spent forge shrine is ordinary floor,
exactly like its siblings. With no melee weapon equipped the
shrine has nothing to work on and says so.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.enchantments import Enchantment, choose_enchantment
from aetherfall.core.map_gen import Grid, Room, is_walkable
from aetherfall.core.status import cure_negative_statuses, negative_statuses

Point = tuple[int, int]
Color = tuple[int, int, int]

DEFAULT_SHRINE_COLOR: Color = (95, 235, 170)
DEFAULT_WARD_COLOR: Color = (150, 140, 255)
DEFAULT_FORGE_COLOR: Color = (255, 150, 70)
SHRINE_EFFECTS = ("heal", "ward", "forge")


@dataclass(frozen=True)
class ShrineSettings:
    """Validated shrine tuning from ``data/shrines.json``."""

    key: str = "healing_shrine"
    name: str = "Healing Shrine"
    heal_fraction: float = 0.4
    min_level: int = 2
    chance: float = 0.5
    glyph: str = "&"
    color: Color = DEFAULT_SHRINE_COLOR
    # "heal" restores HP; "ward" clears negative statuses and
    # steadies for ``ward_turns`` turns. Additive: pre-0.13.0 data
    # and saves simply mean a healing shrine.
    effect: str = "heal"
    ward_turns: int = 0
    # Forge shrines only: the imbue price is ``forge_base_cost``
    # plus ``forge_cost_per_level`` per depth (see
    # :func:`forge_shrine_cost`). Zero/ignored for other kinds.
    forge_base_cost: int = 0
    forge_cost_per_level: int = 0


DEFAULT_SHRINE_SETTINGS = ShrineSettings()
DEFAULT_WARD_SETTINGS = ShrineSettings(
    key="ward_shrine",
    name="Ward Shrine",
    chance=0.35,
    glyph="§",
    color=DEFAULT_WARD_COLOR,
    effect="ward",
    ward_turns=3,
)
DEFAULT_FORGE_SETTINGS = ShrineSettings(
    key="forge_shrine",
    name="Forge Shrine",
    min_level=3,
    chance=0.3,
    glyph="†",
    color=DEFAULT_FORGE_COLOR,
    effect="forge",
    forge_base_cost=30,
    forge_cost_per_level=10,
)


def _default_settings(key: str) -> ShrineSettings:
    if key == "ward_shrine":
        return DEFAULT_WARD_SETTINGS
    if key == "forge_shrine":
        return DEFAULT_FORGE_SETTINGS
    return DEFAULT_SHRINE_SETTINGS


@dataclass
class Shrine:
    """One placed shrine (healing, ward, or forge) on this floor."""

    key: str
    name: str
    position: Point
    heal_fraction: float = 0.4
    color: Color = DEFAULT_SHRINE_COLOR
    glyph: str = "&"
    spent: bool = False
    effect: str = "heal"
    ward_turns: int = 0
    # Forge shrines only: the enchantment key offered for imbue,
    # rolled at generation, and whether the one-time re-roll (the
    # carried-enchantment rule) has already been resolved. Both
    # are inert ("" / False) for the other kinds.
    offered_enchant: str = ""
    offer_rerolled: bool = False


def shrine_settings_from_template(
    key: str, template: object
) -> ShrineSettings:
    """Build settings from a data entry, safely.

    Missing or invalid fields fall back to the defaults field by
    field (mirroring elite settings), so a hand-edited
    ``data/shrines.json`` can tune shrines but never crash spawning
    or produce a shrine that heals nothing / more than full HP:
    ``heal_fraction`` is clamped to (0, 1] and ``chance`` to [0, 1].
    Defaults are per kind: ``ward_shrine`` falls back to the ward
    defaults, every other key to the healing defaults.
    """
    defaults = _default_settings(key)
    if not isinstance(template, dict):
        return ShrineSettings(
            key=key,
            name=defaults.name,
            heal_fraction=defaults.heal_fraction,
            min_level=defaults.min_level,
            chance=defaults.chance,
            glyph=defaults.glyph,
            color=defaults.color,
            effect=defaults.effect,
            ward_turns=defaults.ward_turns,
            forge_base_cost=defaults.forge_base_cost,
            forge_cost_per_level=defaults.forge_cost_per_level,
        )

    def _text(field: str, fallback: str) -> str:
        value = template.get(field, fallback)
        return value if isinstance(value, str) and value else fallback

    def _float(field: str, fallback: float) -> float:
        value = template.get(field, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return fallback
        return float(value)

    min_level = template.get("min_level", defaults.min_level)
    if isinstance(min_level, bool) or not isinstance(min_level, int):
        min_level = defaults.min_level
    glyph = _text("glyph", defaults.glyph)
    raw_color = template.get("color", defaults.color)
    if (
        isinstance(raw_color, (list, tuple))
        and len(raw_color) == 3
        and all(
            isinstance(channel, int)
            and not isinstance(channel, bool)
            and 0 <= channel <= 255
            for channel in raw_color
        )
    ):
        color: Color = (raw_color[0], raw_color[1], raw_color[2])
    else:
        color = defaults.color
    effect = template.get("effect", defaults.effect)
    if effect not in SHRINE_EFFECTS:
        effect = defaults.effect
    ward_turns = template.get("ward_turns", defaults.ward_turns)
    if isinstance(ward_turns, bool) or not isinstance(ward_turns, int):
        ward_turns = defaults.ward_turns

    def _cost(field: str, fallback: int, cap: int) -> int:
        value = template.get(field, fallback)
        if isinstance(value, bool) or not isinstance(value, int):
            return fallback
        return min(cap, max(0, value))

    return ShrineSettings(
        key=key,
        name=_text("name", defaults.name),
        heal_fraction=min(
            1.0,
            max(
                0.01,
                _float(
                    "heal_fraction", defaults.heal_fraction
                ),
            ),
        ),
        min_level=max(1, min_level),
        chance=min(
            1.0, max(0.0, _float("chance", defaults.chance))
        ),
        glyph=glyph[:1],
        color=color,
        effect=effect,
        # A ward shrine always steadies for at least a turn; a
        # healing shrine never steadies.
        ward_turns=(
            min(5, max(1, ward_turns)) if effect == "ward" else 0
        ),
        # The imbue price fields only mean anything for a forge
        # shrine; other kinds carry zeroes.
        forge_base_cost=(
            _cost("forge_base_cost", defaults.forge_base_cost, 500)
            if effect == "forge"
            else 0
        ),
        forge_cost_per_level=(
            _cost(
                "forge_cost_per_level",
                defaults.forge_cost_per_level,
                100,
            )
            if effect == "forge"
            else 0
        ),
    )


def shrine_from_settings(
    settings: ShrineSettings, position: Point
) -> Shrine:
    """Build a placed shrine from validated settings."""
    return Shrine(
        key=settings.key,
        name=settings.name,
        position=position,
        heal_fraction=settings.heal_fraction,
        color=settings.color,
        glyph=settings.glyph,
        effect=settings.effect,
        ward_turns=settings.ward_turns,
    )


def place_shrine(
    grid: Grid,
    rooms: list[Room],
    settings: ShrineSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    boss_floor: bool = False,
) -> Shrine | None:
    """Place this floor's shrine deterministically, or return None.

    ``occupied`` must include the hero spawn, the stairs, every
    enemy/item/trap tile, and any locked-door tile and alcove, so a
    shrine never replaces or shares a tile with any of them. The
    chance roll and the tile choice draw from one RNG seeded by the
    caller (the game passes level seed + 6 for healing, + 7 for ward),
    in that order, over
    sorted candidates — the same seed and level always produce the
    same shrine (or the same absence). Floors below ``min_level``,
    floors whose roll fails, and floors with no legal candidate
    simply have no shrine.
    """
    if level < settings.min_level or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= settings.chance:
        return None
    # Beyond the spawn room; on boss floors also outside the
    # stairs/boss room (the last room), so the heal is found before
    # the arena rather than inside it.
    candidate_rooms = rooms[1:-1] if boss_floor else rooms[1:]
    candidates = sorted(
        {
            (x, y)
            for room in candidate_rooms
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    if not candidates:
        return None
    return shrine_from_settings(settings, rng.choice(candidates))


def place_forge_shrine(
    grid: Grid,
    rooms: list[Room],
    settings: ShrineSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    enchantments: tuple[Enchantment, ...],
    boss_floor: bool = False,
) -> Shrine | None:
    """Place this floor's forge shrine deterministically, or None.

    Same candidate rules as :func:`place_shrine` (the caller passes
    a stream of its own — the game uses level seed + 36 — and an
    ``occupied`` set that also claims the healing and ward shrine
    tiles). The chance roll, tile choice, and offered enchantment
    draw from the one RNG in that order, so the offer is a property
    of the floor: the same seed and level always offer the same
    enchantment. The offer is a weighted pick among the
    enchantments legal for a melee weapon at ``level``
    (:func:`aetherfall.core.enchantments.choose_enchantment`); if
    none is legal (a data file with no weapon enchantments at this
    depth), the floor simply has no forge shrine — a forge with
    nothing to offer is never placed.
    """
    if level < settings.min_level or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= settings.chance:
        return None
    candidate_rooms = rooms[1:-1] if boss_floor else rooms[1:]
    candidates = sorted(
        {
            (x, y)
            for room in candidate_rooms
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    if not candidates:
        return None
    offered = choose_enchantment(
        rng, enchantments, kind="melee_weapon", level=level
    )
    if offered is None:
        return None
    shrine = shrine_from_settings(settings, rng.choice(candidates))
    shrine.offered_enchant = offered.key
    return shrine


def forge_shrine_cost(settings: ShrineSettings, level: int) -> int:
    """Gold price of one imbue at ``level``: base + per-level.

    With the shipped data (30 + 10 per depth) that is 60 gold at
    depth 3, 80 at depth 5, 130 at depth 10 — in line with the
    merchant's 20–55 gold consumables and the forge room's
    25/50/75 gold tempering tiers, scaled by the depth at which
    the shrine is found rather than by a tier count.
    """
    return settings.forge_base_cost + settings.forge_cost_per_level * max(
        1, level
    )


def resolve_forge_offer(
    shrine: Shrine,
    carried_enchant: str,
    enchantments: tuple[Enchantment, ...],
    *,
    level: int,
    rng: random.Random,
) -> str:
    """Resolve the one-time re-roll; returns the standing offer.

    If the hero's equipped weapon already carries the offered
    enchantment, the forge re-rolls once among the other
    weapon-legal enchantments at ``level`` and the new offer is
    stored on the shrine (``offer_rerolled``), so the resolution
    happens at most once per shrine no matter how often the
    choice is opened. When nothing else is legal, the offer
    stands (and is void — see :func:`forge_offer_state`). Any
    other case leaves the offer untouched.
    """
    if (
        shrine.offer_rerolled
        or not carried_enchant
        or carried_enchant != shrine.offered_enchant
    ):
        return shrine.offered_enchant
    shrine.offer_rerolled = True
    pool = tuple(
        enchantment
        for enchantment in enchantments
        if enchantment.key != carried_enchant
    )
    replacement = choose_enchantment(
        rng, pool, kind="melee_weapon", level=level
    )
    if replacement is not None:
        shrine.offered_enchant = replacement.key
    return shrine.offered_enchant


def forge_offer_state(shrine: Shrine, fighter: Fighter) -> str:
    """What the forge can do for ``fighter`` right now.

    ``"no_weapon"`` — no melee weapon is equipped, so there is
    nothing to imbue. ``"void"`` — the standing offer is the very
    enchantment the weapon already carries (the re-roll found
    nothing else legal at this depth), so there is nothing new
    to buy. ``"ok"`` — the offer stands and differs from what the
    weapon carries (or the weapon carries nothing).
    """
    if not fighter.weapon_key:
        return "no_weapon"
    if (
        not shrine.offered_enchant
        or shrine.offered_enchant == fighter.weapon_enchant
    ):
        return "void"
    return "ok"


def shrine_at(shrines: list[Shrine], position: Point) -> Shrine | None:
    for shrine in shrines:
        if shrine.position == position:
            return shrine
    return None


def shrine_healing(shrine: Shrine, hp: int, max_hp: int) -> int:
    """HP ``shrine`` would restore right now; 0 if spent or full.

    ``heal_fraction`` of max HP, rounded to the nearest whole HP and
    at least 1 for a hurt hero, capped at the missing HP so healing
    never exceeds max HP.
    """
    if shrine.spent or hp >= max_hp or hp <= 0:
        return 0
    amount = max(1, round(max_hp * shrine.heal_fraction))
    return min(amount, max_hp - hp)


def use_shrine(shrine: Shrine, fighter: Fighter) -> int:
    """Heal ``fighter`` from ``shrine`` once; returns HP restored.

    A spent shrine, a full-HP hero, and a dead hero all restore 0
    and leave the shrine's state untouched, so stepping on a shrine
    at full HP never wastes it.
    """
    healed = shrine_healing(shrine, fighter.hp, fighter.max_hp)
    if healed <= 0:
        return 0
    fighter.hp += healed
    shrine.spent = True
    return healed


@dataclass(frozen=True)
class WardOutcome:
    """Result of stepping onto a ward shrine.

    ``spent`` is False exactly when the shrine stayed ready (spent
    already, dead hero, or no benefit: nothing to clear while
    already steadied). ``cured`` names the negative statuses
    removed; ``steadied_turns`` is the hero's stun immunity after
    the ward (0 when the shrine did not fire).
    """

    spent: bool
    cured: tuple[str, ...] = ()
    steadied_turns: int = 0


def ward_benefit(shrine: Shrine, fighter: Fighter) -> bool:
    """Whether ``shrine`` would do anything for ``fighter`` now.

    A benefit is clearing at least one negative status or gaining
    steadied turns the hero does not already have. Mirrors the
    healing shrine's full-HP rule: no benefit, no spend.
    """
    if shrine.spent or not fighter.is_alive:
        return False
    if negative_statuses(fighter):
        return True
    return fighter.stun_immunity <= 0


def use_ward_shrine(shrine: Shrine, fighter: Fighter) -> WardOutcome:
    """Ward ``fighter`` from ``shrine`` once; see ``WardOutcome``.

    Clears every negative status (regeneration is preserved) and
    steadies the fighter for the shrine's ``ward_turns`` enemy
    phases. The stored immunity is ``ward_turns + 1`` because the
    current turn's status tick (which decrements immunity) still
    runs after the step that triggered the ward; the +1 absorbs
    that tick so the hero really is protected for ``ward_turns``
    phases and the HUD counts down from ``ward_turns``. With no
    benefit the shrine stays ready and nothing changes.
    """
    if not ward_benefit(shrine, fighter):
        return WardOutcome(spent=False)
    cured = tuple(cure_negative_statuses(fighter))
    fighter.stun_immunity = max(
        fighter.stun_immunity, shrine.ward_turns + 1
    )
    shrine.spent = True
    return WardOutcome(
        spent=True, cured=cured, steadied_turns=shrine.ward_turns
    )
