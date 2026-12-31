"""Item wave 2: six tradeoff consumables (haste, stone skin, reveal,
poison arrows, ward, feast) — plus the wave-3 Adrenaline Draught,
the Scroll of Mapping, and the wave-5 Briar Draught.

Pure rules only: the catalog, the numbers, the spawn rotation, and
the attack/defense modifier math. The game layer owns the counters
(``haste_turns`` and friends, like ``smoke_turns``), the inventory,
and every log line; this module never touches the map or pygame.

Every item pairs a real benefit with a real cost, stated wherever
the item is described so the trade is never a silent number change:

* **Haste Draught** — enemies act only every other hero turn for
  ``HASTE_TURNS`` hero turns, but reckless speed costs
  ``HASTE_DEFENSE_PENALTY`` defense while it lasts.
* **Stone Skin Elixir** — ``+STONE_SKIN_DEFENSE`` defense for
  ``STONE_SKIN_TURNS`` turns, but heavy limbs cost
  ``STONE_SKIN_ATTACK_PENALTY`` melee attack (bow shots unaffected).
* **Scroll of Reveal** — the whole floor joins explored memory
  (stairs/shrines/doors mark on the minimap), but the flash alerts
  every living enemy for ``REVEAL_ALERT_TURNS`` turns. Hidden traps
  stay hidden and enemies still only show while visible.
* **Scroll of Mapping** — the quiet cartographer: the whole
  floor's layout (walls and halls) is charted on the minimap, but
  as geometry only. The tiles join a separate mapped set, never
  explored memory, so no marker the map draws from explored tiles
  (stairs, doors, shrines, chests, the merchant) appears, no
  enemy is alerted, hidden traps stay hidden, and the main
  board's dimmed-memory rendering is untouched. It trades the
  Reveal scroll's marked intel for silence.
* **Poison Arrows** — a bundle of coated arrows spent before plain
  ones; hits inflict venom (stronger than the bow's usual poison)
  but the coating costs ``POISON_ARROW_DAMAGE_PENALTY`` direct
  damage per shot.
* **Ward Charm** — clears negative statuses and turns aside every
  status for ``WARD_TURNS`` turns, regeneration included: the ward
  does not distinguish friend from foe.
* **Hearty Feast** — heals ``FEAST_HEAL`` HP and cures poison, then
  drowsiness costs ``FEAST_PENALTY`` attack and defense for
  ``FEAST_TURNS`` turns. Refused at full health with no poison, so
  it is never wasted by accident.
* **Adrenaline Draught** — the wave-3 entry, and the one
  status-driven consumable: drinking applies the ``adrenaline``
  status (``data/status_effects.json``) for ``ADRENALINE_TURNS``
  turns — foes act only every other hero turn, the same cadence
  lever as haste but with no defense cost while it lasts. The cost
  lands afterwards: when adrenaline expires it crashes into the
  ``fatigue`` status, ``-FATIGUE_DEFENSE_PENALTY`` defense (carried
  as the status's ``defense_delta``) for ``FATIGUE_TURNS`` turns.
  There is no counter for it — the status itself is the timer, so
  it shows in the status pips and saves like any other status; the
  game layer owns the phase parity and the expiry crash.
* **Briar Draught** — the wave-5 entry, and the second
  status-driven consumable: drinking applies the ``thorns``
  status (``data/status_effects.json``) for ``THORNS_TURNS``
  turns — every melee attacker takes ``THORNS_REFLECT`` flat
  damage back, resolved in the combat funnel beside the affix
  thorns (defense and shields do not blunt it; ranged shots,
  poison, and traps never trigger it; reflected damage is not
  an attack, so it cannot chain). It is the Briar Amulet's
  reflect as a drinkable status, and the two stack, as gear
  reflects already stack with each other. There is no counter
  and no crash afterwards — the status itself is the timer, so
  it shows in the status pips and saves like any other status.
* **Throwing Knives** — the wave-4 entry, and the one weapon in
  the catalog: a stack of balanced blades spent one throw at a
  time. Using the stack from the overlay opens targeting (free,
  like the bow's); confirming a target within ``KNIFE_RANGE``
  tiles with a clear line of sight throws one knife for a flat
  ``KNIFE_DAMAGE`` damage — reduced by the target's defense like
  any hit, minimum 1 — and costs the turn. No bow and no arrows
  are needed, which is the niche: a ranged answer for melee
  builds, at shorter range than a bow and with no on-hit status.
  Like the bow, there is no accuracy roll: a confirmed throw at
  a legal target always connects, and a cancelled or invalid
  throw spends neither knife nor turn. The template kind is
  ``ammo`` (a multi-unit ranged stack, like arrows), so the
  merchant stocks bundles but never buys single knives back.

Buff counters tick once per finished hero turn (after the enemy
phase they covered) and persist across floors; re-using an item
refreshes its counter to full, never stacks. Modifiers from
different buffs do stack (haste + stone skin net out), computed in
one place here so HUD, combat, and tests can never disagree.
"""

from __future__ import annotations

from dataclasses import dataclass

# Catalog order is the use-item overlay's numbering (the usable
# entries take digits 1-9 in order); it is stable so muscle memory
# survives balance tweaks. New entries append at the end so
# existing numbers never move.
CONSUMABLE_ORDER = (
    "haste_draught",
    "stone_skin_elixir",
    "reveal_scroll",
    "poison_arrows",
    "ward_charm",
    "hearty_feast",
    "adrenaline_draught",
    "mapping_scroll",
    "throwing_knives",
    "briar_draught",
)

# Items used from the overlay. Poison arrows are ammunition: they
# are spent by shooting, never "used" directly.
USABLE_CONSUMABLES = tuple(
    key for key in CONSUMABLE_ORDER if key != "poison_arrows"
)

HASTE_TURNS = 6
HASTE_DEFENSE_PENALTY = 2
STONE_SKIN_TURNS = 8
STONE_SKIN_DEFENSE = 3
STONE_SKIN_ATTACK_PENALTY = 2
REVEAL_ALERT_TURNS = 8
POISON_ARROW_BUNDLE = 6
POISON_ARROW_DAMAGE_PENALTY = 1
POISON_ARROW_STATUS = "venom"
WARD_TURNS = 10
FEAST_HEAL = 18
FEAST_TURNS = 6
FEAST_PENALTY = 1
# Adrenaline Draught: durations mirror data/status_effects.json
# (the status templates are authoritative at runtime); the defense
# penalty is the fatigue status's defense_delta, repeated here so
# the spec summary and log lines can state the trade up front.
ADRENALINE_TURNS = 5
FATIGUE_TURNS = 4
FATIGUE_DEFENSE_PENALTY = 2
# Throwing knives: a flat damage value (no weapon/talent/relic
# bonuses — the stack is the whole weapon), a shorter reach than
# the bow's 6, and a bundle size matching the item template's
# ``amount`` so a pickup or purchase grants a usable stack.
KNIFE_DAMAGE = 6
KNIFE_RANGE = 5
KNIFE_BUNDLE = 3
# Briar Draught: duration and reflect mirror data/status_effects.json
# (the status template is authoritative at runtime); the numbers are
# repeated here so the spec summary and log lines can state the
# effect up front, exactly as the adrenaline constants do.
THORNS_TURNS = 5
THORNS_REFLECT = 2

# Counter attribute names on the game object, by item key. Reveal
# and poison arrows have no counter (instant / ammunition), and
# neither does the adrenaline draught (its status is the timer).
COUNTER_FIELDS = {
    "haste_draught": "haste_turns",
    "stone_skin_elixir": "stone_skin_turns",
    "ward_charm": "ward_turns",
    "hearty_feast": "feast_turns",
}

COUNTER_DURATIONS = {
    "haste_draught": HASTE_TURNS,
    "stone_skin_elixir": STONE_SKIN_TURNS,
    "ward_charm": WARD_TURNS,
    "hearty_feast": FEAST_TURNS,
}

EXPIRY_LINES = {
    "haste_turns": "The haste fades; your guard returns.",
    "stone_skin_turns": "The stone skin softens and flakes away.",
    "ward_turns": "The ward charm crumbles to dust.",
    "feast_turns": "The feast drowsiness lifts.",
}


@dataclass(frozen=True)
class ConsumableSpec:
    """One catalog entry: identity plus its honest one-line trade."""

    key: str
    name: str
    kind: str
    effect: str
    summary: str


CONSUMABLES: dict[str, ConsumableSpec] = {
    "haste_draught": ConsumableSpec(
        key="haste_draught",
        name="Haste Draught",
        kind="consumable",
        effect="haste",
        summary=(
            f"foes act every other turn for {HASTE_TURNS} turns; "
            f"-{HASTE_DEFENSE_PENALTY} defense while hasted"
        ),
    ),
    "stone_skin_elixir": ConsumableSpec(
        key="stone_skin_elixir",
        name="Stone Skin Elixir",
        kind="consumable",
        effect="stone_skin",
        summary=(
            f"+{STONE_SKIN_DEFENSE} defense for {STONE_SKIN_TURNS} "
            f"turns; -{STONE_SKIN_ATTACK_PENALTY} melee attack"
        ),
    ),
    "reveal_scroll": ConsumableSpec(
        key="reveal_scroll",
        name="Scroll of Reveal",
        kind="scroll",
        effect="reveal",
        summary=(
            "map the whole floor; every foe is alerted "
            f"for {REVEAL_ALERT_TURNS} turns"
        ),
    ),
    "poison_arrows": ConsumableSpec(
        key="poison_arrows",
        name="Poison Arrows",
        kind="ammo",
        effect="venom_arrows",
        summary=(
            f"{POISON_ARROW_BUNDLE} coated arrows, spent first: "
            f"venom on hit, -{POISON_ARROW_DAMAGE_PENALTY} damage"
        ),
    ),
    "ward_charm": ConsumableSpec(
        key="ward_charm",
        name="Ward Charm",
        kind="consumable",
        effect="ward",
        summary=(
            f"clear and block all statuses for {WARD_TURNS} turns, "
            "regeneration included"
        ),
    ),
    "hearty_feast": ConsumableSpec(
        key="hearty_feast",
        name="Hearty Feast",
        kind="consumable",
        effect="feast",
        summary=(
            f"heal {FEAST_HEAL} HP and cure poison; drowsy "
            f"-{FEAST_PENALTY} attack/defense for {FEAST_TURNS} turns"
        ),
    ),
    "adrenaline_draught": ConsumableSpec(
        key="adrenaline_draught",
        name="Adrenaline Draught",
        kind="consumable",
        effect="adrenaline",
        summary=(
            f"foes act every other turn for {ADRENALINE_TURNS} "
            f"turns; then fatigue -{FATIGUE_DEFENSE_PENALTY} "
            f"defense for {FATIGUE_TURNS} turns"
        ),
    ),
    "mapping_scroll": ConsumableSpec(
        key="mapping_scroll",
        name="Scroll of Mapping",
        kind="scroll",
        effect="mapping",
        summary=(
            "chart the floor's layout — geometry only, "
            "no markers, no alarm"
        ),
    ),
    "throwing_knives": ConsumableSpec(
        key="throwing_knives",
        name="Throwing Knives",
        kind="ammo",
        effect="throwing_knives",
        summary=(
            f"throw one for {KNIFE_DAMAGE} damage, range "
            f"{KNIFE_RANGE}; no bow needed"
        ),
    ),
    "briar_draught": ConsumableSpec(
        key="briar_draught",
        name="Briar Draught",
        kind="consumable",
        effect="thorns",
        summary=(
            f"melee attackers take {THORNS_REFLECT} reflected "
            f"damage for {THORNS_TURNS} turns"
        ),
    ),
}


def consumable_spec(key: str) -> ConsumableSpec | None:
    return CONSUMABLES.get(key)


def spawn_keys(seed: int, level: int) -> list[str]:
    """Wave-2 consumables guaranteed on a floor, in plan order.

    None on level 1 (the opening floor stays classic), one rotating
    pick from level 2, and a second, different pick from level 4.
    Rotation is pure arithmetic on seed+level — no RNG stream is
    claimed, so no other system's tiles move when this list grows.
    Over a run every item recurs; a single floor never floods.
    """
    if level < 2:
        return []
    first = CONSUMABLE_ORDER[(seed + level) % len(CONSUMABLE_ORDER)]
    keys = [first]
    if level >= 4:
        second = CONSUMABLE_ORDER[
            (seed + level + 3) % len(CONSUMABLE_ORDER)
        ]
        if second != first:
            keys.append(second)
    return keys


def attack_modifier(
    *, stone_skin_turns: int = 0, feast_turns: int = 0
) -> int:
    """Melee attack delta from active buffs (bow shots never see it)."""
    modifier = 0
    if stone_skin_turns > 0:
        modifier -= STONE_SKIN_ATTACK_PENALTY
    if feast_turns > 0:
        modifier -= FEAST_PENALTY
    return modifier


def defense_modifier(
    *,
    haste_turns: int = 0,
    stone_skin_turns: int = 0,
    feast_turns: int = 0,
) -> int:
    """Defense delta from active buffs; buffs stack, netting out."""
    modifier = 0
    if haste_turns > 0:
        modifier -= HASTE_DEFENSE_PENALTY
    if stone_skin_turns > 0:
        modifier += STONE_SKIN_DEFENSE
    if feast_turns > 0:
        modifier -= FEAST_PENALTY
    return modifier


def validate_counter(value: object, field: str) -> int:
    """A saved buff counter: non-negative int or ``ValueError``.

    Booleans are rejected (they are ints in Python but never a
    duration a real save wrote). The game layer wraps the error in
    its ``SaveError``; older saves simply omit the field.
    """
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or value < 0
    ):
        raise ValueError(
            f"Save field '{field}' must be a non-negative integer."
        )
    return value
