"""Relics: rare passive items in a single slot, each with a tradeoff.

A relic is never a straight upgrade: every one pairs a clear benefit
with a clear cost, and the hero can carry only one, so finding a
second is a choice (swap and drop the old one, or keep it and leave
the new one on the floor). Relics come from three rare sources only —
bosses (guaranteed), elites (a chance on top of their potion), and
vaults (a chance instead of the usual consumable) — never from the
ordinary floor loot plan, so a seed's normal spawns never move.

Definitions live in ``data/relics.json``; the built-in table below is
the fallback for installed wheels and the validation reference: a
data file may retune numbers/colors/names, but the eight keys and
their effect fields are fixed so saves stay meaningful. Rolls are
deterministic from (seed, level, source, tile) on their own RNG
streams, clear of every other spawn stream.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.items import Item

# Source chances (bosses always drop one).
ELITE_RELIC_CHANCE = 0.20
VAULT_RELIC_CHANCE = 0.35
VAULT_RELIC_MIN_LEVEL = 3

# RNG stream offsets from the level seed. Existing streams: enemies
# +1, items +2, traps +3, elites +4, door +5, shrines +6/+7, pillars
# +8, vault +9, decor +10, depth event +12, quiet +13, rich-veins
# bonus +14, elite affixes +15. Relics take +21/+22/+23.
_SOURCE_OFFSETS = {"vault": 21, "elite": 22, "boss": 23}


@dataclass(frozen=True)
class Relic:
    """One relic definition: benefit fields plus tradeoff fields."""

    key: str
    name: str
    glyph: str
    color: tuple[int, int, int]
    benefit: str
    tradeoff: str
    # Stat deltas applied to the hero while carried (reverted on swap).
    attack_delta: int = 0
    defense_delta: int = 0
    max_hp_delta: int = 0
    # Hook deltas read by the game layer while carried.
    bow_damage_delta: int = 0
    bow_range_delta: int = 0
    descend_heal_delta: int = 0
    descend_arrows: int = 0
    potion_heal_delta: int = 0
    kill_heal: int = 0
    thorns_damage: int = 0
    view_radius_delta: int = 0
    shrine_heal_halved: bool = False

    @property
    def summary(self) -> str:
        """One-line benefit/tradeoff text for logs and overlays."""
        return f"{self.benefit}; {self.tradeoff}"


RELICS: tuple[Relic, ...] = (
    Relic(
        key="ember_heart",
        name="Ember Heart",
        glyph="E",
        color=(255, 110, 60),
        benefit="+2 melee attack",
        tradeoff="-4 max HP",
        attack_delta=2,
        max_hp_delta=-4,
    ),
    Relic(
        key="stone_aegis",
        name="Stone Aegis",
        glyph="A",
        color=(170, 180, 200),
        benefit="+2 defense",
        tradeoff="bow shots deal 1 less damage",
        defense_delta=2,
        bow_damage_delta=-1,
    ),
    Relic(
        key="glass_string",
        name="Glass String",
        glyph="G",
        color=(150, 230, 255),
        benefit="+2 bow damage",
        tradeoff="-1 defense",
        defense_delta=-1,
        bow_damage_delta=2,
    ),
    Relic(
        key="blood_chalice",
        name="Blood Chalice",
        glyph="C",
        color=(220, 60, 90),
        benefit="heal 1 HP when a foe falls",
        tradeoff="healing potions restore 5 less HP",
        potion_heal_delta=-5,
        kill_heal=1,
    ),
    Relic(
        key="pilgrim_bell",
        name="Pilgrim's Bell",
        glyph="B",
        color=(240, 210, 120),
        benefit="+4 HP when you descend",
        tradeoff="healing shrines restore half as much",
        descend_heal_delta=4,
        shrine_heal_halved=True,
    ),
    Relic(
        key="thorn_crown",
        name="Thorn Crown",
        glyph="T",
        color=(120, 220, 110),
        benefit="melee attackers take 2 damage",
        tradeoff="-2 max HP",
        max_hp_delta=-2,
        thorns_damage=2,
    ),
    Relic(
        key="aether_lens",
        name="Aether Lens",
        glyph="L",
        color=(190, 140, 255),
        benefit="+2 sight radius",
        tradeoff="-1 melee attack",
        attack_delta=-1,
        view_radius_delta=2,
    ),
    Relic(
        key="deep_quiver",
        name="Deep Quiver",
        glyph="Q",
        color=(230, 190, 130),
        benefit="+3 arrows when you descend",
        tradeoff="bow range -1",
        bow_range_delta=-1,
        descend_arrows=3,
    ),
)

RELIC_BY_KEY: dict[str, Relic] = {relic.key: relic for relic in RELICS}
RELIC_KEYS: tuple[str, ...] = tuple(relic.key for relic in RELICS)

_INT_FIELDS = (
    "attack_delta",
    "defense_delta",
    "max_hp_delta",
    "bow_damage_delta",
    "bow_range_delta",
    "descend_heal_delta",
    "descend_arrows",
    "potion_heal_delta",
    "kill_heal",
    "thorns_damage",
    "view_radius_delta",
)


def relics_from_template(data: object) -> tuple[Relic, ...]:
    """Validate ``data/relics.json`` content, falling back to built-ins.

    The file must define exactly the eight known keys; each entry may
    override name/glyph/color/benefit/tradeoff and the numeric effect
    fields (clamped to sane ranges). Anything malformed returns the
    built-in table whole, so a bad data file can never half-apply.
    """
    if not isinstance(data, dict) or set(data) != set(RELIC_KEYS):
        return RELICS
    relics: list[Relic] = []
    for builtin in RELICS:
        entry = data.get(builtin.key)
        if not isinstance(entry, dict):
            return RELICS
        values: dict[str, object] = {}
        for field in ("name", "glyph", "benefit", "tradeoff"):
            value = entry.get(field, getattr(builtin, field))
            if not isinstance(value, str) or not value:
                return RELICS
            values[field] = value
        color = entry.get("color", list(builtin.color))
        if not (
            isinstance(color, list)
            and len(color) == 3
            and all(
                isinstance(part, int)
                and not isinstance(part, bool)
                and 0 <= part <= 255
                for part in color
            )
        ):
            return RELICS
        values["color"] = tuple(color)
        for field in _INT_FIELDS:
            value = entry.get(field, getattr(builtin, field))
            if not isinstance(value, int) or isinstance(value, bool):
                return RELICS
            values[field] = max(-10, min(10, value))
        halved = entry.get("shrine_heal_halved", builtin.shrine_heal_halved)
        if not isinstance(halved, bool):
            return RELICS
        values["shrine_heal_halved"] = halved
        relics.append(Relic(key=builtin.key, **values))  # type: ignore[arg-type]
    return tuple(relics)


def relic_for_key(
    key: str, relics: tuple[Relic, ...] = RELICS
) -> Relic | None:
    """The relic definition for ``key``, or None if unknown."""
    for relic in relics:
        if relic.key == key:
            return relic
    return None


def roll_relic(
    seed: int,
    level: int,
    source: str,
    *,
    position: tuple[int, int] = (0, 0),
    exclude: frozenset[str] | set[str] = frozenset(),
    relics: tuple[Relic, ...] = RELICS,
) -> Relic | None:
    """Deterministically roll a relic for one drop, or None.

    Bosses always drop; elites and vaults roll their chance first.
    The equipped relic and any relic already on the floor are
    excluded, so a drop is never a duplicate of what the hero has or
    can already see; if everything is excluded, nothing drops.
    """
    if source not in _SOURCE_OFFSETS:
        return None
    if source == "vault" and level < VAULT_RELIC_MIN_LEVEL:
        return None
    level_seed = seed + (level - 1) * 7919
    rng = random.Random(
        level_seed
        + _SOURCE_OFFSETS[source]
        + position[0] * 131
        + position[1] * 17
    )
    if source == "elite" and rng.random() >= ELITE_RELIC_CHANCE:
        return None
    if source == "vault" and rng.random() >= VAULT_RELIC_CHANCE:
        return None
    pool = [relic for relic in relics if relic.key not in exclude]
    if not pool:
        return None
    return rng.choice(pool)


def relic_item(relic: Relic, position: tuple[int, int]) -> Item:
    """A floor item carrying ``relic`` (kind ``relic``)."""
    return Item(
        key=relic.key,
        name=relic.name,
        kind="relic",
        color=relic.color,
        position=position,
    )


def apply_relic_stats(fighter: Fighter, relic: Relic, sign: int) -> None:
    """Apply (``sign=+1``) or revert (``sign=-1``) stat deltas.

    Attack/defense/max-HP move with the relic; HP clamps into the new
    maximum (removing a max-HP penalty never heals). Floors keep the
    hero viable whatever the data file says.
    """
    fighter.attack = max(1, fighter.attack + sign * relic.attack_delta)
    fighter.defense = max(0, fighter.defense + sign * relic.defense_delta)
    fighter.max_hp = max(1, fighter.max_hp + sign * relic.max_hp_delta)
    fighter.hp = min(fighter.hp, fighter.max_hp)
