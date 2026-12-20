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


@cache
def biome_for_depth(depth: int) -> Biome:
    """The biome for a 1-based dungeon depth (clamped below at 1)."""
    band = (max(1, depth) - 1) // FLOORS_PER_BIOME
    return BIOMES[band % len(BIOMES)]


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
    return ", ".join(parts) + ", then deeper still"
