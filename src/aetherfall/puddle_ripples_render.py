"""pygame drawing for puddle / wet-tile ripples.

Kept out of ``sprites.py`` so the ripple layer is one small,
self-contained hook in ``main.draw``, like ``light_shafts_render``.
Sprites renderer only: the shapes fallback stays flat and the
high-contrast palette stays clean, exactly as they skip room
dressing. The caller draws ripples over the tiles, room
dressing, and single-tile decor (whose opaque puddle ellipse
would otherwise cover a young ring) but under entities,
telegraphs, and markers, and only on visible wet tiles (``core.puddle_ripples``
filters), so a ring can never obscure or reveal anything.

Each ring is a flattened ellipse outline — water seen at the
pseudo-3D floor angle — with a brighter arc along its top edge
where it catches the light, plus a tiny centre dot while the
drop is young. Damp tiles (no pooled-water drawing underneath)
also get a faint sheen inside the ring so the wet floor reads
before the ring does. Colors are pale blue tints; identity is
carried by the ring shape, never color alone, and the colorblind
palette remaps to its sky blue.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_HIGH_CONTRAST,
    normalize_palette,
)
from aetherfall.core.puddle_ripples import WET_DAMP
from aetherfall.sprites import RENDERER_SPRITES

# Pale water tints per palette. At the capped alpha from
# ``core.puddle_ripples`` they lift the floor like a reflection
# without shifting entity or marker hues, which draw above.
_RING_COLORS = {
    PALETTE_COLORBLIND: (140, 220, 255),
}
_DEFAULT_RING_COLOR = (175, 218, 248)


def ring_color(palette: str) -> tuple[int, int, int]:
    """Ripple tint for ``palette`` (shape carries identity)."""
    return _RING_COLORS.get(normalize_palette(palette), _DEFAULT_RING_COLOR)


def draw_puddle_ripples(
    screen: pygame.Surface,
    ripples,
    *,
    tile: int,
    mode: str,
    palette: str,
) -> None:
    """Expanding ellipse rings from ``core.puddle_ripples``.

    Already resolved/filtered by the caller (visible wet tiles,
    intensity and reduced motion applied). No-op in shapes mode
    and high-contrast, so those paths stay pixel-identical.
    """
    if mode != RENDERER_SPRITES:
        return
    if normalize_palette(palette) == PALETTE_HIGH_CONTRAST:
        return
    ripples = tuple(ripples)
    if not ripples:
        return
    color = ring_color(palette)
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    for ripple in ripples:
        center_x = ripple.center_x * tile
        center_y = ripple.center_y * tile
        radius_x = max(2.0, ripple.radius_x * tile)
        radius_y = max(1.5, ripple.radius_y * tile)
        rect = pygame.Rect(
            round(center_x - radius_x),
            round(center_y - radius_y),
            round(radius_x * 2),
            round(radius_y * 2),
        )
        if ripple.kind == WET_DAMP and ripple.ring == 0:
            # Faint sheen so a damp tile reads as wet floor, not
            # a ring floating on dry stone. Fades with the ring.
            pygame.draw.ellipse(
                overlay, (*color, ripple.alpha // 5), rect
            )
        pygame.draw.ellipse(
            overlay, (*color, ripple.alpha), rect, 1
        )
        # Lit top edge: the arc facing the torchlight catches a
        # brighter highlight, selling the water surface.
        pygame.draw.arc(
            overlay,
            (*color, min(255, ripple.alpha + 40)),
            rect,
            0.35,
            2.79,
            1,
        )
        if ripple.ring == 0 and ripple.progress < 0.25:
            # The drop itself, before the ring outgrows it.
            pygame.draw.circle(
                overlay,
                (*color, ripple.alpha),
                (round(center_x), round(center_y)),
                1,
            )
    screen.blit(overlay, (0, 0))
