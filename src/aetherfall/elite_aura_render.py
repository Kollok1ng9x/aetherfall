"""pygame drawing for elite/boss ground aura rings.

Kept out of ``sprites.py`` so the aura layer is one small,
self-contained hook in ``main.draw``, like ``light_shafts_render``.
The caller draws auras over the tiles/glows/trails but under every
entity, particle, telegraph, and marker, and only for visible
fighters (``core.elite_aura`` resolves nothing unseen), so a ring
can never hide or reveal anything.

Shape carries the tier in both renderers — elite ground diamond,
boss double ground octagon, vertex pips counting 4 vs 8 — with a
dark outline under the palette color (elite gold / boss purple,
colorblind and high-contrast remaps included), exactly like the
spawn-reveal ring. The sprites renderer adds the soft fill wash
inside the ring; the shapes fallback skips the wash and keeps the
flat outline + pips, so the fallback stays flat while the tier
stays readable by silhouette alone.
"""

from __future__ import annotations

import pygame

from aetherfall.core.elite_aura import GROUND_DROP, PIP_RADIUS
from aetherfall.core.palette import semantic_color
from aetherfall.sprites import COLOR_OUTLINE, RENDERER_SPRITES


def aura_color(palette: str, tier: str) -> tuple[int, int, int]:
    """Palette color for a tier (``elite`` gold / ``boss`` purple)."""
    return semantic_color(palette, "boss" if tier == "boss" else "elite")


def draw_elite_auras(
    screen: pygame.Surface,
    auras,
    *,
    tile: int,
    mode: str,
    palette: str,
) -> None:
    """Ground aura rings from ``core.elite_aura`` (both renderers).

    Already resolved/filtered by the caller (visible living
    elites/bosses, intensity and reduced motion applied). An
    empty ``auras`` draws nothing, so intensity 0 and an
    elite-free room are pixel-identical to no aura layer at all.
    """
    for aura in auras:
        color = aura_color(palette, aura.tier)
        # Overlay so ring/fill alpha blends instead of overwriting;
        # sized to hold the widest ring plus its outline and pips.
        span = tile * 2
        overlay = pygame.Surface((span, span), pygame.SRCALPHA)
        local = (span // 2, span // 2)

        def points(ring, local=local):
            return [
                (local[0] + dx * tile, local[1] + dy * tile)
                for dx, dy in ring
            ]

        if mode == RENDERER_SPRITES and aura.fill_alpha > 0:
            # Soft wash inside the outer ring: the "aura" glow the
            # outline then defines. Sprites only — shapes is flat.
            pygame.draw.polygon(
                overlay, (*color, aura.fill_alpha), points(aura.rings[0])
            )
        for ring in aura.rings:
            ring_points = points(ring)
            pygame.draw.lines(
                overlay,
                (*COLOR_OUTLINE, aura.ring_alpha),
                True,
                ring_points,
                aura.width_px + 2,
            )
            pygame.draw.lines(
                overlay,
                (*color, aura.ring_alpha),
                True,
                ring_points,
                aura.width_px,
            )
        # Vertex pips: tiny filled diamonds on the outer vertices,
        # so the 4-vs-8 vertex count reads even where the sprite
        # covers part of the ring. Dark rim first, like the badge.
        pip = PIP_RADIUS * tile
        for dx, dy in aura.pips:
            cx, cy = local[0] + dx * tile, local[1] + dy * tile
            for radius, pip_color in (
                (pip + 1, (*COLOR_OUTLINE, aura.ring_alpha)),
                (pip, (*color, aura.ring_alpha)),
            ):
                pygame.draw.polygon(
                    overlay,
                    pip_color,
                    [
                        (cx, cy - radius),
                        (cx + radius, cy),
                        (cx, cy + radius),
                        (cx - radius, cy),
                    ],
                )
        center = (
            round((aura.visual[0] + 0.5) * tile),
            round((aura.visual[1] + 0.5 + GROUND_DROP) * tile),
        )
        screen.blit(
            overlay, (center[0] - span // 2, center[1] - span // 2)
        )
