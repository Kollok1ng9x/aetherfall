"""Biome mechanics: one terrain rule per non-Stone biome.

Pure and headless. Features are placed by the game layer *after*
every spawn and after room variety, with their own RNG stream
(level seed + 17), on tiles nothing else claimed and outside the
spawn and stairs rooms — so a seed's layout, spawns, and loot are
exactly what they were before this feature, and a boss arena is
never rearranged under the fight. Every feature is visible terrain
(drawn from explored memory like decor, never hidden like a trap),
announced in the descend log and named in help, so no rule is
ever a surprise:

* **Mossy Depths — regen moss patches** (``moss_patch``): ending
  your turn standing on a patch heals 1 HP. Each patch holds
  ``MOSS_CHARGES`` heals and then withers, so waiting on moss can
  never farm a full heal; a patch at full HP keeps its charges.
* **Ember Halls — lava vents** (``lava_vent``): all vents share
  one cycle (``VENT_CYCLE_TURNS`` turns). The turn before an
  eruption is telegraphed three ways — the vent draws a ``!``
  plate, the HUD effects line warns, and stepping on a vent
  during the warning turn logs the danger. Eruption deals
  ``VENT_DAMAGE`` flat damage to whoever stands on a vent, hero
  or enemy alike, so luring a foe onto a vent is real
  counterplay; simply stepping off is the other.
* **Frost Vault — slick ice** (``slick_ice``): stepping onto ice
  slides the hero exactly one extra tile in the same direction
  when that tile is free floor (no enemy, no locked door);
  otherwise the hero stops on the ice. The slide never chains,
  never bump-attacks, and only the final tile's trap/shrine/
  pickup/stairs effects apply. Enemies do not slide.
* **Aether Deep — blink rifts** (``aether_rift``): rifts come in
  pairs; stepping onto one teleports the hero to its pair (the
  landing never re-triggers). If an enemy stands on the far
  rift the rift fizzles and the hero stays put. Walking around a
  rift is always an option — it is a shortcut, never a gate.

The Stone Crypt stays the plain baseline. Save state is additive
(the feature list plus the vent timer); older saves load with no
features, which is exactly the floor they were saved on.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.map_gen import FLOOR, Grid, Room

Point = tuple[int, int]

# Feature kind per biome key (core/biomes.py); Stone has none.
FEATURE_BY_BIOME: dict[str, str] = {
    "mossy_depths": "moss_patch",
    "ember_halls": "lava_vent",
    "frost_vault": "slick_ice",
    "aether_deep": "aether_rift",
}
FEATURE_KINDS = frozenset(FEATURE_BY_BIOME.values())

FEATURE_NAMES: dict[str, str] = {
    "moss_patch": "regen moss patch",
    "lava_vent": "lava vent",
    "slick_ice": "slick ice",
    "aether_rift": "aether rift",
}

# One-line rule per kind, for the descend announcement and help.
FEATURE_RULES: dict[str, str] = {
    "moss_patch": (
        "Regen moss patches heal 1 HP per turn you end on one, "
        "then wither after a few heals."
    ),
    "lava_vent": (
        "Lava vents erupt on a cycle — a ! plate and HUD warning "
        "mark the turn before; step off or lure foes on."
    ),
    "slick_ice": (
        "Slick ice slides you one extra tile when you step on it "
        "and the way beyond is clear."
    ),
    "aether_rift": (
        "Aether rifts come in pairs: step on one to blink to its "
        "twin, or walk around it."
    ),
}

MOSS_PATCHES = 3
MOSS_CHARGES = 3
MOSS_HEAL = 1
LAVA_VENTS = 3
VENT_CYCLE_TURNS = 4
VENT_DAMAGE = 3
ICE_TILES = 6
# Rifts are placed as one pair, sometimes two.
RIFT_SECOND_PAIR_CHANCE = 0.4
RIFT_MIN_PAIR_DISTANCE = 10

_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass
class BiomeFeature:
    """One terrain feature tile; ``charges`` is moss-only state."""

    position: Point
    kind: str
    charges: int = 0
    # Rift twin group (0/1); unused by other kinds. Saved so
    # pairing survives sorting and round-trips.
    pair: int = 0

    @property
    def name(self) -> str:
        return FEATURE_NAMES.get(self.kind, self.kind)

    @property
    def spent(self) -> bool:
        """A withered moss patch (other kinds never spend)."""
        return self.kind == "moss_patch" and self.charges <= 0


def feature_at(
    features: list[BiomeFeature], position: Point
) -> BiomeFeature | None:
    """The feature on ``position``, if any (at most one per tile)."""
    for feature in features:
        if feature.position == position:
            return feature
    return None


def rift_pair(
    features: list[BiomeFeature], rift: BiomeFeature
) -> BiomeFeature | None:
    """The twin of ``rift``: the other rift in its pair group.

    A rift whose twin is missing (hand-edited save) has no pair
    and simply fizzles.
    """
    for candidate in features:
        if (
            candidate.kind == "aether_rift"
            and candidate.pair == rift.pair
            and candidate.position != rift.position
        ):
            return candidate
    return None


def _candidates(
    grid: Grid, rooms: list[Room], occupied: set[Point]
) -> list[Point]:
    """Unclaimed floor outside the spawn and stairs rooms, sorted."""
    if len(rooms) < 3:
        return []
    tiles = {
        (x, y)
        for room in rooms[1:-1]
        for y in range(room.y, room.y + room.height)
        for x in range(room.x, room.x + room.width)
        if grid[y][x] == FLOOR and (x, y) not in occupied
    }
    return sorted(tiles)


def _spread(
    rng: random.Random, candidates: list[Point], count: int
) -> list[Point]:
    """Up to ``count`` tiles, preferring ones spread apart."""
    pool = list(candidates)
    rng.shuffle(pool)
    chosen: list[Point] = []
    for tile in pool:
        if len(chosen) >= count:
            break
        if all(
            abs(tile[0] - other[0]) + abs(tile[1] - other[1]) >= 4
            for other in chosen
        ):
            chosen.append(tile)
    # A cramped floor still gets its features, just closer together.
    for tile in pool:
        if len(chosen) >= count:
            break
        if tile not in chosen:
            chosen.append(tile)
    return sorted(chosen)


def _place_ice(
    rng: random.Random, candidates: list[Point]
) -> list[Point]:
    """Slick-ice tiles grown as small clusters, like decor."""
    candidate_set = set(candidates)
    ice: set[Point] = set()
    pool = list(candidates)
    rng.shuffle(pool)
    for seed_tile in pool:
        if len(ice) >= ICE_TILES:
            break
        if seed_tile in ice:
            continue
        frontier = [seed_tile]
        target = rng.randint(2, 3)
        grown = 0
        while frontier and grown < target and len(ice) < ICE_TILES:
            tile = frontier.pop(rng.randrange(len(frontier)))
            if tile in ice or tile not in candidate_set:
                continue
            ice.add(tile)
            grown += 1
            frontier.extend(
                (tile[0] + dx, tile[1] + dy) for dx, dy in _DIRECTIONS
            )
    return sorted(ice)


def _place_rifts(
    rng: random.Random, candidates: list[Point]
) -> list[BiomeFeature]:
    """One rift pair (sometimes two), twins far apart."""
    pairs = 2 if rng.random() < RIFT_SECOND_PAIR_CHANCE else 1
    chosen: list[Point] = []
    features: list[BiomeFeature] = []
    pool = list(candidates)
    rng.shuffle(pool)
    for pair in range(pairs):
        first = next(
            (
                t
                for t in pool
                if t not in chosen
                and all(
                    abs(t[0] - o[0]) + abs(t[1] - o[1]) >= 3
                    for o in chosen
                )
            ),
            None,
        )
        if first is None:
            break
        far = [
            t
            for t in pool
            if t not in chosen
            and t != first
            and all(
                abs(t[0] - o[0]) + abs(t[1] - o[1]) >= 3
                for o in chosen
            )
            and abs(t[0] - first[0]) + abs(t[1] - first[1])
            >= RIFT_MIN_PAIR_DISTANCE
        ]
        if not far:
            break  # no worthwhile twin; a lone rift would be a lie
        twin = rng.choice(far)
        chosen.extend((first, twin))
        features.extend(
            (
                BiomeFeature(first, "aether_rift", pair=pair),
                BiomeFeature(twin, "aether_rift", pair=pair),
            )
        )
    return sorted(features, key=lambda f: f.position)


def place_biome_features(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    biome_key: str,
    occupied: set[Point],
) -> list[BiomeFeature]:
    """This floor's biome-mechanic tiles (possibly none).

    Deterministic for a given seed/grid/occupied set; sorted by
    position so save order and rift pairing are stable.
    """
    kind = FEATURE_BY_BIOME.get(biome_key)
    if kind is None:
        return []
    candidates = _candidates(grid, rooms, occupied)
    if not candidates:
        return []
    rng = random.Random(seed)
    if kind == "moss_patch":
        positions = _spread(rng, candidates, MOSS_PATCHES)
        return [
            BiomeFeature(position, kind, charges=MOSS_CHARGES)
            for position in positions
        ]
    if kind == "aether_rift":
        return _place_rifts(rng, candidates)
    if kind == "lava_vent":
        positions = _spread(rng, candidates, LAVA_VENTS)
    else:  # slick_ice
        positions = _place_ice(rng, candidates)
    return [BiomeFeature(position, kind) for position in positions]
