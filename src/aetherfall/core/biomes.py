"""Depth biome themes: named two-floor bands with tile tints.

Pure and headless (no pygame import), like the rest of ``core/``.
A biome is derived from the dungeon depth alone, so it needs no
save field, never shifts a seed's layout or spawns, and old saves
load with the right theme for their floor. Themes are presentation
only: ``sprites.py`` tints floor/wall tiles in the sprites renderer
(the shapes fallback stays flat), and ``main.py`` names the biome
in the opening/descend log and the help overlay, so the theme is
never conveyed by color alone. Enemy, item, trap, shrine, door,
and marker colors are never tinted, so their palettes (including
the colorblind-friendly one) keep their tested distinctness; the
tints below are mild multipliers chosen to keep wall tiles plainly
brighter than floor tiles in both palettes.

Past the victory depth (16+, ``core/endgame.py``) the same cycle
returns as its endgame variant: same key (so ambient particles and
biome lore carry over), a deeper name/tagline, and stronger tints.
The variant is still derived from depth alone, so it needs no save
field and never shifts a seed.

Deeper still, the descent gains a sixth band: from
``DEEP_DEPTH`` the endgame lap lengthens into the *deep cycle* —
the same five bands in the same order, with the Verdant Deep woven
in last. The deep cycle starts on a lap boundary whose first five
bands coincide with the old cycle's, so every depth from 1 to 40
keeps exactly the biome it had before the Verdant Deep existed;
the new band first surfaces at depths 41-42 and returns every
twelve depths. The Verdant Deep is presentation only, like the
Stone Crypt it carries no biome mechanic
(``core/biome_mechanics.py`` has no entry for its key).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache, lru_cache

Color = tuple[int, int, int]
Tint = tuple[float, float, float]


@dataclass(frozen=True)
class Biome:
    """One depth band's name, log tagline, and tile tints."""

    key: str
    name: str
    tagline: str
    floor_tint: Tint
    wall_tint: Tint
    # Floor-speckle accent; None keeps the neutral speckle (the
    # Stone Crypt's tint is the identity; its cracks/rubble come
    # from the decal layer in core/tile_texture.py).
    accent: Color | None = None
    # True for the depth-16+ variant of a band (see ENDGAME_BIOMES).
    endgame: bool = False


# Two floors per biome, cycling every ten depths: the descent reads
# as a journey through distinct places, then deeper still.
BIOMES: tuple[Biome, ...] = (
    Biome(
        key="stone_crypt",
        name="Stone Crypt",
        tagline="Cold stone and older dust.",
        floor_tint=(1.0, 1.0, 1.0),
        wall_tint=(1.0, 1.0, 1.0),
    ),
    Biome(
        key="mossy_depths",
        name="Mossy Depths",
        tagline="Moss creeps over every stone.",
        floor_tint=(0.75, 1.15, 0.8),
        wall_tint=(0.8, 1.1, 0.85),
        accent=(70, 140, 80),
    ),
    Biome(
        key="ember_halls",
        name="Ember Halls",
        tagline="The walls glow faintly, like banked coals.",
        floor_tint=(1.25, 0.8, 0.7),
        wall_tint=(1.2, 0.85, 0.75),
        accent=(200, 110, 60),
    ),
    Biome(
        key="frost_vault",
        name="Frost Vault",
        tagline="Your breath fogs; ice rims the stone.",
        floor_tint=(0.8, 1.05, 1.3),
        wall_tint=(0.85, 1.05, 1.25),
        accent=(140, 200, 235),
    ),
    Biome(
        key="aether_deep",
        name="Aether Deep",
        tagline="Violet aether hums in the cracks.",
        floor_tint=(1.1, 0.8, 1.3),
        wall_tint=(1.05, 0.85, 1.25),
        accent=(170, 120, 235),
    ),
)

FLOORS_PER_BIOME = 2

# The endgame cycle (depth 16+): the same five bands in the same
# order, renamed and re-tinted deeper. Keys match BIOMES exactly so
# key-driven presentation (ambient particles, biome lore, decor)
# needs no endgame special case; only name/tagline/tints/accent and
# the ``endgame`` flag differ. Tints stay inside the mild 0.7-1.35
# band and keep walls plainly brighter than floors.
ENDGAME_BIOMES: tuple[Biome, ...] = (
    Biome(
        key="stone_crypt",
        name="Shattered Crypt",
        tagline="The first stones, broken open and listening.",
        floor_tint=(0.85, 0.85, 1.05),
        wall_tint=(0.9, 0.9, 1.1),
        accent=(150, 160, 200),
        endgame=True,
    ),
    Biome(
        key="mossy_depths",
        name="Thornwild Depths",
        tagline="The moss has grown thorns, and opinions.",
        floor_tint=(0.7, 1.2, 0.7),
        wall_tint=(0.72, 1.15, 0.75),
        accent=(60, 170, 90),
        endgame=True,
    ),
    Biome(
        key="ember_halls",
        name="Pyreheart Halls",
        tagline="The coals have stopped pretending to sleep.",
        floor_tint=(1.35, 0.7, 0.7),
        wall_tint=(1.3, 0.75, 0.72),
        accent=(240, 120, 50),
        endgame=True,
    ),
    Biome(
        key="frost_vault",
        name="Rimebound Vault",
        tagline="The cold has a grip now, and it is patient.",
        floor_tint=(0.7, 0.95, 1.35),
        wall_tint=(0.7, 1.0, 1.3),
        accent=(170, 225, 255),
        endgame=True,
    ),
    Biome(
        key="aether_deep",
        name="Unbound Aether",
        tagline="Nothing down here is sealed anymore. Nothing.",
        floor_tint=(1.2, 0.7, 1.35),
        wall_tint=(1.15, 0.7, 1.3),
        accent=(200, 130, 255),
        endgame=True,
    ),
)

# First depth of the endgame cycle; mirrors core.endgame.ENDGAME_DEPTH
# (kept local so this module stays dependency-free).
ENDGAME_DEPTH = 16

# The Verdant Deep: an overgrown, green-drowned wing that only the
# deep cycle reaches. It lives outside BIOMES/ENDGAME_BIOMES so the
# lap tables (and every test pinning them) keep their five bands;
# its key still gets full presentation citizenship — music voicing,
# ambient atmosphere, parallax silhouettes, tile decals, room decor,
# and lore in all three languages — keyed by "verdant_deep" in each
# system's own table. ``endgame`` is set because it can only ever
# appear past the endgame threshold.
VERDANT_DEEP = Biome(
    key="verdant_deep",
    name="The Verdant Deep",
    tagline="Water took these halls, and the green took the water.",
    floor_tint=(0.7, 1.02, 0.92),
    wall_tint=(0.78, 1.1, 1.0),
    accent=(40, 170, 130),
    endgame=True,
)

# The deep cycle (depth 31+): the endgame bands in their canonical
# order with the Verdant Deep woven in last — a twelve-depth lap.
DEEP_BIOMES: tuple[Biome, ...] = ENDGAME_BIOMES + (VERDANT_DEEP,)

# First depth of the deep cycle. 31 opens a fresh lap in the old
# cycle too (band 15), and the deep cycle's first five bands match
# the old cycle's bands 15-19, so depths 31-40 resolve exactly as
# they did before; the Verdant Deep first appears at depths 41-42.
DEEP_DEPTH = 31


@cache
def biome_for_depth(depth: int) -> Biome:
    """The biome for a 1-based dungeon depth (clamped below at 1)."""
    depth = max(1, depth)
    if depth >= DEEP_DEPTH:
        band = (depth - DEEP_DEPTH) // FLOORS_PER_BIOME
        return DEEP_BIOMES[band % len(DEEP_BIOMES)]
    band = (depth - 1) // FLOORS_PER_BIOME
    table = ENDGAME_BIOMES if depth >= ENDGAME_DEPTH else BIOMES
    return table[band % len(table)]


@lru_cache(maxsize=1024)
def apply_tint(color: Color, tint: Tint) -> Color:
    """``color`` scaled per channel by ``tint``, clamped to 0-255."""
    return tuple(  # type: ignore[return-value]
        max(0, min(255, round(channel * factor)))
        for channel, factor in zip(color, tint, strict=True)
    )


def biome_summary() -> str:
    """One-line band list for the help overlay, built from the table."""
    parts = []
    for index, biome in enumerate(BIOMES):
        first = index * FLOORS_PER_BIOME + 1
        last = first + FLOORS_PER_BIOME - 1
        parts.append(f"{biome.name} {first}-{last}")
    first_verdant = (
        DEEP_DEPTH + len(ENDGAME_BIOMES) * FLOORS_PER_BIOME
    )
    return (
        ", ".join(parts)
        + f", then endgame variants from depth {ENDGAME_DEPTH}"
        + f", and {VERDANT_DEEP.name} joins the deep cycle "
        + f"at depth {first_verdant}"
    )
