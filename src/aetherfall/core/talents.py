"""Run-long talents offered when a boss falls: pick 1 of 3.

Pure rules data only: no pygame, nothing rendered here. ``main.Game``
owns the turn flow and applies the effects; this module owns what
the twelve talents are, how an offer is rolled, and how the saved
talent state is validated.

Offer contract
--------------
Felling a boss (every fifth level) offers three talents drawn from
the pool minus the ones the hero already owns, so a talent is never
offered twice and twelve boss kills complete the set. The draw is
deterministic: it depends only on the run seed, the boss floor, and
how many talents are already owned, never on wall-clock or global
RNG state, so the same seed replayed with the same choices offers
the same talents. The pending offer is saved additively, so saving
(or quitting) with a choice unmade resumes the same three options
instead of rerolling them.

Effects are deliberately small and mostly derived from the owned
list at the point of use (bow damage, potion healing, descend
healing, cooldowns, sight radius, kill healing), so a loaded save
can never double-apply them. The few baked-in effects (melee
attack, defense, max HP, thorns, the immediate arrows) are applied
exactly once when the talent is chosen and then ride in the saved
fighter/inventory like any other stat.
"""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Talent:
    """One run-long talent: identity plus its player-facing text."""

    key: str
    name: str
    description: str


TALENTS: dict[str, Talent] = {
    talent.key: talent
    for talent in (
        Talent("might", "Might", "+1 melee attack for the run."),
        Talent("bulwark", "Bulwark", "+1 defense for the run."),
        Talent(
            "vitality", "Vitality", "+6 max HP and heal 6 now."
        ),
        Talent("deadeye", "Deadeye", "+1 bow damage for the run."),
        Talent("longshot", "Longshot", "+1 bow range for the run."),
        Talent(
            "deep_quiver",
            "Deep Quiver",
            "+6 arrows now, +2 arrows on each descend.",
        ),
        Talent(
            "field_medic",
            "Field Medic",
            "Healing potions restore +4 extra HP.",
        ),
        Talent(
            "second_wind",
            "Second Wind",
            "Descending heals +3 extra HP.",
        ),
        Talent(
            "swift_cooldowns",
            "Swift Cooldowns",
            "Dash and whirlwind cool down 1 turn faster.",
        ),
        Talent(
            "thorn_skin",
            "Thorn Skin",
            "Melee attackers take 1 thorn damage.",
        ),
        Talent(
            "bloodlust",
            "Bloodlust",
            "Heal 1 HP whenever a foe falls.",
        ),
        Talent(
            "aether_sight",
            "Aether Sight",
            "+1 sight radius (darkness still limits it).",
        ),
    )
}

# Pool order: stable for display and for the deterministic draw.
TALENT_ORDER = tuple(TALENTS)

# How many options a boss kill offers (fewer near a complete set).
TALENT_OFFER_SIZE = 3


def talent_settings(key: str) -> Talent:
    """Settings for ``key``; unknown keys raise ``KeyError``."""
    return TALENTS[key]


def offer_talents(
    seed: int, level: int, owned: list[str] | tuple[str, ...]
) -> tuple[str, ...]:
    """The deterministic 1-of-3 offer for a boss felled on ``level``.

    Owned talents are excluded; with fewer than three left the offer
    is whatever remains (empty once the set is complete). The draw
    uses its own RNG seeded from the run seed, the boss floor, and
    the owned count, so it never perturbs floor generation streams.
    """
    available = [key for key in TALENT_ORDER if key not in owned]
    if not available:
        return ()
    rng = random.Random(
        seed * 1_000_003 + level * 104_729 + len(owned) * 7_919 + 31
    )
    return tuple(
        rng.sample(available, min(TALENT_OFFER_SIZE, len(available)))
    )


def validate_talent_state(
    owned_value: object, pending_value: object
) -> tuple[list[str], list[str]]:
    """Validate saved ``talents`` / ``pending_talents`` values.

    Both are additive save fields: a missing value (``None``) loads
    as empty, which is what a pre-talent save was played with.
    Anything malformed raises ``TypeError``/``ValueError`` with a
    readable reason; the caller wraps it in its save error type.
    Unknown or duplicate keys, an over-large offer, and a pending
    talent the hero already owns are corrupt, not silently dropped,
    matching how unknown floor events are handled.
    """

    def _keys(value: object, field: str, limit: int) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise TypeError(
                f"Save field '{field}' must be a list of talent names."
            )
        if len(value) > limit:
            raise ValueError(
                f"Save field '{field}' holds more than {limit} talents."
            )
        keys: list[str] = []
        for entry in value:
            if entry not in TALENTS:
                raise ValueError(
                    f"Save field '{field}' has unknown talent {entry!r}."
                )
            if entry in keys:
                raise ValueError(
                    f"Save field '{field}' lists talent {entry!r} twice."
                )
            keys.append(entry)
        return keys

    owned = _keys(owned_value, "talents", len(TALENT_ORDER))
    pending = _keys(pending_value, "pending_talents", TALENT_OFFER_SIZE)
    overlap = [key for key in pending if key in owned]
    if overlap:
        raise ValueError(
            "Save field 'pending_talents' offers talent "
            f"{overlap[0]!r} the hero already owns."
        )
    return owned, pending
