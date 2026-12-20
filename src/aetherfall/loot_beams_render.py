"""pygame drawing for loot rarity beams.

Kept out of ``sprites.py`` so the loot layer is one small,
self-contained hook in ``main.draw``, like ``wet_floor_render``.
The caller draws this over floor/decor but under entities and
telegraphs, and only resolves beams on visible tiles, so a beam
never hides a fighter or reveals unseen loot.

Tier is never color alone: beam height/width, ground-ring
radius, and ring shape (ellipse / diamond / double ellipse /
ticked ellipse, from ``core/loot_beams.py``) all grow with
rarity. Colors are the classic loot language (pale common,
green uncommon, blue rare, violet epic), remapped to an
Okabe-Ito set under the colorblind palette. Shapes mode and
high contrast collapse to a minimal ground outline in the
tier's ring shape — no beam, no fill, no motes — so those
paths stay flat and readable.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_HIGH_CONTRAST,
    normalize_palette,
)
from aetherfall.sprites import RENDERER_SPRITES

# Beam/ring color per tier (common..epic) per palette. Default
# is the familiar loot-beam language; colorblind uses Okabe-Ito
# hues separated by brightness as well as hue; high contrast
# outlines in near-white/yellow on black (shape carries tier).
_TIER_COLORS = {
    PALETTE_COLORBLIND: (
        (200, 205, 215),
        (0, 190, 140),
        (86, 180, 233),
        (230, 140, 190),
    ),
    PALETTE_HIGH_CONTRAST: (
        (255, 255, 255),
        (0, 255, 128),
        (0, 191, 255),
        (255, 0, 255),
    ),
}
_DEFAULT_TIER_COLORS = (
    (215, 218, 228),
    (110, 230, 140),
    (100, 170, 255),
    (205, 120, 255),
)


def tier_color(palette: str, tier: int) -> tuple[int, int, int]:
    """Beam color for a rarity tier under ``palette``."""
    colors = _TIER_COLORS.get(
        normalize_palette(palette), _DEFAULT_TIER_COLORS
    )
    return colors[max(0, min(len(colors) - 1, tier))]


def _ring_points(
    cx: int, cy: int, rx: int, ry: int, shape: str
) -> list[tuple[int, int]]:
    """Diamond outline points (the uncommon ring silhouette)."""
    return [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]


def _draw_ring(
    surface: pygame.Surface,
    beam,
    *,
    cx: int,
    cy: int,
    tile: int,
    color: tuple[int, int, int],
    alpha: int,
    outline_only: bool,
) -> None:
    """Ground glow ring in the tier's shape, centred under loot."""
    rx = max(3, round(beam.ring_radius_tiles * tile))
    ry = max(2, round(rx * 0.42))  # flattened: lies on the floor
    rect = pygame.Rect(cx - rx, cy - ry, rx * 2, ry * 2)
    if not outline_only:
        # Soft filled pool under the outline, faint enough that
        # tile texture and traps stay readable through it.
        pygame.draw.ellipse(surface, (*color, alpha // 4), rect)
    width = 2 if beam.tier >= 2 else 1
    if beam.ring_shape == "diamond":
        pygame.draw.polygon(
            surface,
            (*color, alpha),
            _ring_points(cx, cy, rx, ry, beam.ring_shape),
            width,
        )
        return
    pygame.draw.ellipse(surface, (*color, alpha), rect, width)
    if beam.ring_shape == "double_ellipse":
        inner = rect.inflate(-6, -3)
        if inner.width > 2 and inner.height > 2:
            pygame.draw.ellipse(surface, (*color, alpha), inner, 1)
    elif beam.ring_shape == "ticked_ellipse":
        # Four compass ticks: the epic silhouette, unmistakable
        # even as a bare outline in shapes/high-contrast mode.
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            start = (cx + dx * (rx if dx else 0), cy + dy * (ry if dy else 0))
            end = (
                cx + dx * (rx + 3 if dx else 0),
                cy + dy * (ry + 2 if dy else 0),
            )
            pygame.draw.line(surface, (*color, alpha), start, end, 2)


def draw_loot_beams(
    screen: pygame.Surface,
    beams,
    *,
    tile: int,
    mode: str,
    palette: str,
) -> None:
    """Vertical beams + ground rings + rising sparkle motes.

    Already resolved/filtered by the caller (visible tiles only,
    intensity applied; empty at intensity 0). Shapes mode and
    high contrast draw only the minimal tier-shaped ground
    outline. The beam tapers and fades with height so the item
    sprite (drawn above this layer) stays the focal point.
    """
    beams = tuple(beams)
    if not beams:
        return
    outline_only = mode != RENDERER_SPRITES or palette == PALETTE_HIGH_CONTRAST
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    for beam in beams:
        color = tier_color(palette, beam.tier)
        cx = round((beam.position[0] + 0.5) * tile)
        # Ground line sits low in the tile, under the item sprite.
        ground_y = round((beam.position[1] + 0.78) * tile)
        if not outline_only:
            height_px = max(4, round(beam.height_tiles * tile))
            half_bottom = max(2, round(beam.half_width_tiles * tile))
            half_top = max(1, half_bottom // 3)
            # Soft tapered column: nested translucent trapezoids
            # (wide/faint outside, narrow/bright inside) with a
            # per-scanline vertical fade, strongest at the loot
            # and dissolving at the top.
            for row in range(height_px):
                fraction = row / height_px  # 0 at base, 1 at top
                half = half_bottom + (half_top - half_bottom) * fraction
                fade = (1.0 - fraction) ** 1.35
                y = ground_y - row
                for width_factor, alpha_factor in (
                    (1.0, 0.35),
                    (0.65, 0.55),
                    (0.35, 0.9),
                ):
                    alpha = round(beam.alpha * fade * alpha_factor)
                    if alpha <= 0:
                        continue
                    layer_half = max(1, round(half * width_factor))
                    pygame.draw.line(
                        overlay,
                        (*color, alpha),
                        (cx - layer_half, y),
                        (cx + layer_half, y),
                    )
            # Bright core thread so even a common beam reads as
            # light, not a smudge, at 24px.
            core_alpha = min(255, beam.alpha + 40)
            pygame.draw.line(
                overlay,
                (*color, core_alpha),
                (cx, ground_y),
                (cx, ground_y - height_px),
                1,
            )
        _draw_ring(
            overlay,
            beam,
            cx=cx,
            cy=ground_y,
            tile=tile,
            color=color,
            alpha=beam.ring_alpha if not outline_only else 220,
            outline_only=outline_only,
        )
        if outline_only:
            continue
        for mote in beam.motes:
            if mote.alpha <= 0:
                continue
            mx = round(cx + mote.dx * tile)
            my = round(ground_y + mote.dy * tile)
            pygame.draw.circle(
                overlay, (*color, mote.alpha), (mx, my), mote.radius_px
            )
            if mote.radius_px > 1:
                # Plus-shaped sparkle on the lead mote of rare+.
                pygame.draw.line(
                    overlay,
                    (*color, mote.alpha),
                    (mx - 2, my),
                    (mx + 2, my),
                )
                pygame.draw.line(
                    overlay,
                    (*color, mote.alpha),
                    (mx, my - 2),
                    (mx, my + 2),
                )
    screen.blit(overlay, (0, 0))
