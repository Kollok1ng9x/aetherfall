"""pygame drawing for footprint / scuff trails (core/footprints.py).

Kept out of ``sprites.py`` so the trail layer is one small,
self-contained hook in ``main.draw``: prints over the tiles and
room dressing (a boot crosses a rug, not under it) but under the
vignette, torch grade, torches, stairs, traps, doors, entities,
and telegraphs, which therefore can never be obscured by a
print. The prints it receives are already resolved oldest-first
and filtered to currently visible tiles upstream, so nothing
here can reveal unseen movement; reduced motion / intensity
arrive already applied to count and alpha.

Sprites mode paints a soft material smudge under a filled sole /
claw pad / scuff streak with accent heel, toe ticks, and biome
flecks (frost sparkles, moss leaves, ash/aether dots). The
shapes fallback and the high-contrast palette skip the smudge
and keep flat outlines at a boosted alpha, so the flat renderer
and the readability palette never get a blur — hero boot vs
enemy claw vs dash scuff read by silhouette in every mode.
"""

from __future__ import annotations

import pygame

from aetherfall.core.footprints import print_colors, print_marks
from aetherfall.core.palette import PALETTE_HIGH_CONTRAST, normalize_palette
from aetherfall.sprites import RENDERER_SPRITES


def draw_footprints(
    screen: pygame.Surface,
    prints,
    *,
    tile: int,
    mode: str,
    palette: str = "default",
) -> None:
    """Draw resolved prints (oldest first) under everything else."""
    if not prints:
        return
    high_contrast = normalize_palette(palette) == PALETTE_HIGH_CONTRAST
    flat = mode != RENDERER_SPRITES or high_contrast
    for resolved in prints:
        if resolved.alpha <= 0:
            continue
        fill, accent = print_colors(
            resolved.material,
            palette,
            is_hero=resolved.is_hero,
            key=resolved.key,
            color=resolved.color,
        )
        # One overlay per print, exactly tile-sized: marks are
        # guaranteed inside the tile by core geometry, so a print
        # can never paint over a neighbour.
        overlay = pygame.Surface((tile, tile), pygame.SRCALPHA)
        center = tile / 2
        for mark in print_marks(resolved, tile=tile):
            if mark.role == "soft" and flat:
                continue
            if mark.role == "soft":
                color, alpha = fill, round(resolved.alpha * 0.28)
            elif mark.role == "accent":
                color = accent
                alpha = (
                    min(220, resolved.alpha + 70)
                    if flat
                    else min(255, round(resolved.alpha * 1.25))
                )
            else:
                color = fill
                alpha = (
                    min(220, resolved.alpha + 70) if flat else resolved.alpha
                )
            if alpha <= 0:
                continue
            points = [
                (center + x, center + y) for x, y in mark.points
            ]
            rgba = (*color, alpha)
            if mark.kind == "line":
                pygame.draw.lines(
                    overlay, rgba, False, points, mark.width
                )
            elif flat:
                pygame.draw.polygon(overlay, rgba, points, 2)
            else:
                pygame.draw.polygon(overlay, rgba, points)
        screen.blit(
            overlay,
            (resolved.position[0] * tile, resolved.position[1] * tile),
        )
