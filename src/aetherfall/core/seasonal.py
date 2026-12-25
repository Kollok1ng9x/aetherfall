"""Seasonal/holiday dungeon dressing: date windows + one mechanic.

Pure and headless (no pygame import), like the rest of ``core/``.
Four original festivals dress the dungeon for a short window each
year:

* **Frostfall Festival** (Dec 15 – Jan 5): snowflake motifs, pale
  falling motes, a cider offering.
* **Bloomtide** (Apr 1 – Apr 14): petal motifs, drifting motes, a
  petal offering.
* **Ember Solstice** (Jun 18 – Jul 2): sun motifs, rising motes,
  an ember offering.
* **Hollow Moon** (Oct 24 – Nov 2): crescent motifs, orbiting
  motes, a moon offering.

Cosmetics are hash-placed (decor tiles, particles): no RNG stream
is consumed, so a seed's layout/spawns/saves never shift, and the
caller only draws on explored/visible tiles so dressing never
reveals unseen layout. Reduced motion stills the particles.

The one mechanic is the **seasonal offering**: one tile per floor,
placed last on its own RNG stream (level seed + 19) over floor
nothing else claimed, beyond the hero's spawn room. Stepping onto
it while hurt restores ``OFFERING_HEAL`` HP once per floor; at full
HP it stays ready (the shrine contract). It is deliberately small
— a festival kindness, not a second healing economy — and the
whole feature is toggleable (F8 / ``--no-seasonal-events``), in
which case dressing hides and the offering is inert.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import date

from aetherfall.core.map_gen import FLOOR, Grid, Room

Color = tuple[int, int, int]
Point = tuple[int, int]

# HP restored by stepping onto a ready seasonal offering, once per
# floor. Conservative: roughly a descend heal, festival-window only.
OFFERING_HEAL = 3

# Particle tuple, matching core.ambient: (x, y, alpha, radius, color).
Particle = tuple[float, float, int, int, Color]
MAX_PARTICLE_ALPHA = 80
PARTICLE_COUNT = 22
PARTICLE_RADIUS_TILES = 7.0

# Decor density: roughly one dressed floor tile in this many.
DECOR_DENSITY = 19


@dataclass(frozen=True)
class SeasonalEvent:
    """One festival: window, dressing motif, and offering."""

    key: str
    name: str
    tag: str  # short HUD tag, e.g. "FROSTFALL"
    glyph: str  # offering glyph, drawn in both renderers
    decor_glyph: str  # shapes-mode decor glyph (distinct, lowercase-ish)
    decor_name: str  # plural dressing name for log/help wording
    offering_name: str
    announcement: str
    color: Color
    secondary_color: Color
    start: tuple[int, int]  # (month, day), inclusive
    end: tuple[int, int]  # (month, day), inclusive; may wrap the year

    def contains(self, on: date) -> bool:
        """Whether ``on`` falls inside this festival's window."""
        point = (on.month, on.day)
        if self.start <= self.end:
            return self.start <= point <= self.end
        # Window wraps the new year (Frostfall).
        return point >= self.start or point <= self.end


SEASONAL_EVENTS: tuple[SeasonalEvent, ...] = (
    SeasonalEvent(
        key="frostfall",
        name="Frostfall Festival",
        tag="FROSTFALL",
        glyph="*",
        decor_glyph="*",
        decor_name="snowflake motifs",
        offering_name="Frostfall cider offering",
        announcement=(
            "Snowflake motifs frost the stone and pale motes drift "
            "in the torchlight."
        ),
        color=(170, 225, 255),
        secondary_color=(245, 250, 255),
        start=(12, 15),
        end=(1, 5),
    ),
    SeasonalEvent(
        key="bloomtide",
        name="Bloomtide",
        tag="BLOOMTIDE",
        glyph="%",
        decor_glyph="%",
        decor_name="petal motifs",
        offering_name="Bloomtide petal offering",
        announcement=(
            "Petal motifs speckle the stone and soft motes drift "
            "in the torchlight."
        ),
        color=(245, 150, 190),
        secondary_color=(140, 230, 150),
        start=(4, 1),
        end=(4, 14),
    ),
    SeasonalEvent(
        key="ember_solstice",
        name="Ember Solstice",
        tag="SOLSTICE",
        glyph="^",
        decor_glyph="^",
        decor_name="sun motifs",
        offering_name="Solstice ember offering",
        announcement=(
            "Sun motifs gild the stone and warm motes rise "
            "in the torchlight."
        ),
        color=(255, 170, 60),
        secondary_color=(255, 225, 130),
        start=(6, 18),
        end=(7, 2),
    ),
    SeasonalEvent(
        key="hollow_moon",
        name="Hollow Moon",
        tag="HOLLOW MOON",
        glyph=")",
        decor_glyph=")",
        decor_name="crescent motifs",
        offering_name="Hollow Moon offering",
        announcement=(
            "Crescent motifs silver the stone and pale motes orbit "
            "in the torchlight."
        ),
        color=(190, 160, 255),
        secondary_color=(235, 235, 245),
        start=(10, 24),
        end=(11, 2),
    ),
)

SEASONAL_EVENT_KEYS: tuple[str, ...] = tuple(
    event.key for event in SEASONAL_EVENTS
)
_BY_KEY = {event.key: event for event in SEASONAL_EVENTS}

# CLI/settings choice vocabulary: follow the calendar, force one
# festival, or force none.
SEASONAL_CHOICES: tuple[str, ...] = ("auto", "off", *SEASONAL_EVENT_KEYS)


def event_for_key(key: object) -> SeasonalEvent | None:
    """The event for a stored/forced key, or None if unknown."""
    if not isinstance(key, str):
        return None
    return _BY_KEY.get(key)


def normalize_seasonal_choice(value: object) -> str:
    """A valid choice (``auto``/``off``/event key) for any input.

    Unknown values mean ``auto`` — a hand-edited setting should
    follow the calendar, never crash or silently force a festival.
    """
    if isinstance(value, str):
        normalized = value.strip().lower().replace("-", "_")
        if normalized in SEASONAL_CHOICES:
            return normalized
        if normalized in ("none", "never"):
            return "off"
    return "auto"


def event_for_date(on: date) -> SeasonalEvent | None:
    """The festival active on ``on``, or None outside every window."""
    for event in SEASONAL_EVENTS:
        if event.contains(on):
            return event
    return None


def resolve_seasonal_event(
    choice: object, on: date | None = None
) -> SeasonalEvent | None:
    """Resolve a choice to an event: forced key, off, or calendar."""
    normalized = normalize_seasonal_choice(choice)
    if normalized == "off":
        return None
    forced = event_for_key(normalized)
    if forced is not None:
        return forced
    return event_for_date(on if on is not None else date.today())


def place_seasonal_offering(
    grid: Grid,
    rooms: list[Room],
    *,
    seed: int,
    occupied: set[Point],
) -> Point | None:
    """One offering tile beyond the spawn room, or None if no room.

    Candidates are unclaimed floor tiles in rooms past the first,
    sorted before the seeded choice so placement is deterministic
    for a given floor. The caller passes every claimed tile
    (hero, stairs, spawns, traps, shrines, doors, decor, vault),
    so the offering never moves or replaces anything.
    """
    candidates = sorted(
        {
            (x, y)
            for room in rooms[1:]
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if grid[y][x] == FLOOR and (x, y) not in occupied
        }
    )
    if not candidates:
        return None
    return random.Random(seed).choice(candidates)


def _hash_tile(event_key: str, seed: int, level: int, x: int, y: int) -> int:
    """Stable integer hash for decor placement (no RNG stream)."""
    value = (
        (seed & 0xFFFFFFFF) * 2654435761
        ^ (level + 0x9E3779B9) * 2246822519
        ^ x * 3266489917
        ^ y * 668265263
        ^ sum(
            (index + 1) * ord(char) for index, char in enumerate(event_key)
        )
        * 374761393
    ) & 0xFFFFFFFF
    # Splitmix-style finalizer so neighbouring tiles decorrelate.
    value ^= value >> 16
    value = (value * 2246822519) & 0xFFFFFFFF
    value ^= value >> 13
    return value


def is_seasonal_decor_tile(
    event_key: str, seed: int, level: int, position: Point
) -> bool:
    """Whether a floor tile carries a festival motif (hash-placed)."""
    return (
        _hash_tile(event_key, seed, level, position[0], position[1])
        % DECOR_DENSITY
        == 0
    )


def seasonal_decor_tiles(
    event: SeasonalEvent,
    *,
    seed: int,
    level: int,
    grid: Grid,
    excluded: set[Point],
) -> tuple[Point, ...]:
    """Dressed floor tiles for a floor, sorted, minus ``excluded``.

    The caller excludes claimed/meaningful tiles (stairs, offering,
    shrines, traps, doors, biome decor, vault) so a motif never
    competes with a tile that already says something. Explored/
    visible gating is also the caller's job.
    """
    return tuple(
        (x, y)
        for y, row in enumerate(grid)
        for x, tile in enumerate(row)
        if tile == FLOOR
        and (x, y) not in excluded
        and is_seasonal_decor_tile(event.key, seed, level, (x, y))
    )


def _particle_motion(
    event_key: str, index: int, now_ms: int, reduced_motion: bool
) -> tuple[float, float, float]:
    """(dx, dy, alpha_scale); slow, small, well under 2 Hz."""
    if reduced_motion:
        return 0.0, 0.0, 1.0
    t = now_ms / 1000.0
    if event_key == "frostfall":  # fall and sway, like snow
        fall = (t * 0.07 + index * 0.53) % 0.7
        sway = 0.14 * math.sin(t * 0.8 + index * 1.9)
        return sway, fall, 0.7 + 0.3 * math.sin(t * 1.6 + index * 4.3)
    if event_key == "ember_solstice":  # rise and flicker, like embers
        rise = (t * 0.11 + index * 0.37) % 0.7
        sway = 0.10 * math.sin(t * 1.3 + index * 2.1)
        return sway, -rise, 0.75 + 0.25 * math.sin(t * 2.2 + index * 3.7)
    if event_key == "hollow_moon":  # slow orbit
        orbit = t * 0.45 + index * 2.4
        return 0.16 * math.cos(orbit), 0.16 * math.sin(orbit), (
            0.75 + 0.25 * math.sin(t * 1.1 + index * 3.1)
        )
    # Bloomtide: gentle drift and pulse, like spores.
    return (
        0.18 * math.sin(t * 0.35 + index * 1.3),
        0.12 * math.sin(t * 0.27 + index * 2.9),
        0.8 + 0.2 * math.sin(t * 0.9 + index * 2.2),
    )


def seasonal_particles(
    event: SeasonalEvent,
    now_ms: int,
    hero: Point,
    *,
    reduced_motion: bool = False,
) -> tuple[Particle, ...]:
    """Festival motes around the hero, deterministic in the inputs.

    Same golden-angle scatter contract as ``core.ambient``: the
    caller draws only particles on visible tiles, below entities
    and markers, so motes never mark unseen layout. Colors
    alternate primary/secondary by index.
    """
    particles = []
    for index in range(PARTICLE_COUNT):
        angle = index * 2.399963
        radius = PARTICLE_RADIUS_TILES * math.sqrt(
            (index + 0.5) / PARTICLE_COUNT
        )
        jitter = ((index * 2654435761) & 0xFFFF) / 0xFFFF - 0.5
        base_x = hero[0] + 0.5 + math.cos(angle) * radius + jitter * 0.6
        base_y = hero[1] + 0.5 + math.sin(angle) * radius - jitter * 0.6
        fade = max(0.0, 1.0 - radius / PARTICLE_RADIUS_TILES)
        dx, dy, alpha_scale = _particle_motion(
            event.key, index, now_ms, reduced_motion
        )
        alpha = round(72 * fade * fade * alpha_scale)
        alpha = max(0, min(MAX_PARTICLE_ALPHA, alpha))
        if alpha <= 0:
            continue
        color = event.color if index % 3 else event.secondary_color
        particles.append(
            (base_x + dx, base_y + dy, alpha, 2 if index % 5 == 0 else 1, color)
        )
    return tuple(particles)
