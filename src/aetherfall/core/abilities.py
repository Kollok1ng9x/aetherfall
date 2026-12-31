"""Hero special abilities: a dash and a whirlwind, on cooldowns.

Pure rules data only: no pygame, no RNG, nothing rendered here.
``main.Game`` owns the turn flow; this module owns what the two
abilities are called (flavored per hero class), how long they cool
down, and the arithmetic that decides whether one is ready.

Cooldown counting contract
--------------------------
Cooldowns are stored as the *turn number* at which the ability is
ready again (``ability_ready_turn`` in the save), never as a
decrementing counter, so no tick hook can be missed: every spent
turn advances ``turn_count`` exactly once (move, wait, stunned
recovery, descend), and readiness is derived from it. Using an
ability on turn ``T`` with cooldown ``N`` sets the ready turn to
``T + N + 1``: the ``+1`` is the turn the ability itself spends,
so the hero then waits through exactly ``N`` further actions and
may use it again on the ``N + 1``-th. The HUD remaining count
right after use therefore reads ``N`` and counts down by one per
spent turn. A failed attempt (blocked dash, whirlwind with nobody
adjacent, use while cooling down) spends no turn and starts no
cooldown, like a failed shot.

Mechanics (enforced in ``main.Game``):

* Dash moves the hero exactly two tiles in a chosen cardinal
  direction, leaping the intermediate tile: a trap, item, or enemy
  there never triggers, is picked up, or blocks. Both tiles must
  still be walkable floor and neither may be a locked door (a dash
  is not a brass key), and the destination must be unoccupied.
  During the enemy phase right
  after a dash, telegraphed attacks cannot hit the hero: an aiming
  archer's shot and an armed dart trap both miss even if the hero
  is still on their line. Melee still lands — dashing into a
  crowd is not safe, it is only an answer to a telegraph.
* Whirlwind hits every living enemy on the eight adjacent tiles
  (diagonals included) for normal melee damage each.

Both cost one turn on success. Numbers are identical for every
class; only the names are flavored, so balance evidence carries
across classes exactly as it does for generation and spawns.
"""

from __future__ import annotations

from dataclasses import dataclass

# Actions waited through after a dash / whirlwind before reuse.
# Dash is the frequent repositioning tool; whirlwind hits up to
# eight enemies at full melee damage, so it waits much longer.
DASH_COOLDOWN = 5
WHIRLWIND_COOLDOWN = 8
# Tiles a dash travels, in one cardinal direction.
DASH_TILES = 2


@dataclass(frozen=True)
class Ability:
    """One hero ability: identity, cooldown, class-flavored names."""

    key: str
    label: str  # generic name, used when the class is unknown
    cooldown: int
    # Hero class key -> flavored name. Mechanics never differ.
    class_names: tuple[tuple[str, str], ...] = ()

    def name_for(self, hero_class: str | None) -> str:
        """Flavored name for ``hero_class`` (generic when unknown)."""
        for class_key, name in self.class_names:
            if class_key == hero_class:
                return name
        return self.label


ABILITIES: dict[str, Ability] = {
    "dash": Ability(
        key="dash",
        label="Dash",
        cooldown=DASH_COOLDOWN,
        class_names=(
            ("wanderer", "Road Dash"),
            ("warden", "Bulwark Rush"),
            ("pyromancer", "Ember Step"),
            ("shadow", "Shadow Step"),
            ("stormcaller", "Storm Step"),
            ("ranger", "Fleet Dash"),
            ("paladin", "Aegis Rush"),
        ),
    ),
    "whirlwind": Ability(
        key="whirlwind",
        label="Whirlwind",
        cooldown=WHIRLWIND_COOLDOWN,
        class_names=(
            ("wanderer", "Trail Whirl"),
            ("warden", "Warden Sweep"),
            ("pyromancer", "Cinder Cyclone"),
            ("shadow", "Umbral Cyclone"),
            ("stormcaller", "Tempest Cyclone"),
            ("ranger", "Thorn Cyclone"),
            ("paladin", "Radiant Sweep"),
        ),
    ),
}

# HUD/help order: dash first (the everyday tool), then whirlwind.
ABILITY_ORDER = ("dash", "whirlwind")

# The eight tiles a whirlwind strikes, in reading order so hit
# resolution and log lines are deterministic.
ADJACENT_OFFSETS = (
    (-1, -1), (0, -1), (1, -1),
    (-1, 0), (1, 0),
    (-1, 1), (0, 1), (1, 1),
)


def ability_settings(key: str) -> Ability:
    """Settings for ``key``; unknown keys raise ``KeyError``."""
    return ABILITIES[key]


def ready_turn_for_use(key: str, turn_count: int) -> int:
    """Ready turn to store when ``key`` is used on ``turn_count``.

    See the module docstring: the stored value is the first turn
    count at which the ability may be used again.
    """
    return turn_count + ABILITIES[key].cooldown + 1


def cooldown_remaining(
    ready_turns: dict[str, int], key: str, turn_count: int
) -> int:
    """Actions still to wait before ``key`` is usable (0 = ready).

    A missing entry means the ability was never used (or the save
    predates abilities), which is ready.
    """
    return max(0, ready_turns.get(key, 0) - turn_count)


def dash_tiles(
    position: tuple[int, int], dx: int, dy: int
) -> tuple[tuple[int, int], tuple[int, int]]:
    """``(intermediate, destination)`` for a dash from ``position``.

    ``(dx, dy)`` must be a cardinal unit step; anything else is a
    caller bug and raises ``ValueError`` rather than dashing
    diagonally or standing still.
    """
    if (abs(dx), abs(dy)) not in ((1, 0), (0, 1)):
        raise ValueError(f"dash direction must be cardinal, got {(dx, dy)}")
    intermediate = (position[0] + dx, position[1] + dy)
    destination = (
        position[0] + dx * DASH_TILES,
        position[1] + dy * DASH_TILES,
    )
    return intermediate, destination


def adjacent_tiles(position: tuple[int, int]) -> tuple[tuple[int, int], ...]:
    """The eight tiles around ``position``, in reading order."""
    return tuple(
        (position[0] + dx, position[1] + dy)
        for dx, dy in ADJACENT_OFFSETS
    )


def validate_ready_turns(value: object) -> dict[str, int]:
    """Validate a saved ``ability_ready_turn`` value.

    Additive save field: a missing value (``None``) loads as both
    abilities ready, which is what a pre-ability save was played
    with. Anything malformed raises ``TypeError``/``ValueError``
    with a readable reason; the caller wraps it in its save error
    type. Unknown
    ability keys are corrupt, not silently dropped, matching how
    unknown floor events are handled.
    """
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise TypeError(
            "Save field 'ability_ready_turn' must be an object "
            "mapping ability names to turn numbers."
        )
    ready: dict[str, int] = {}
    for key, turn in value.items():
        if key not in ABILITIES:
            raise ValueError(
                f"Save field 'ability_ready_turn' has unknown "
                f"ability {key!r}."
            )
        if not isinstance(turn, int) or isinstance(turn, bool) or turn < 0:
            raise ValueError(
                f"Save field 'ability_ready_turn' entry {key!r} "
                "must be a non-negative integer."
            )
        ready[key] = turn
    return ready
