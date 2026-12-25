"""pygame drawing for pickup fly-to-HUD motes.

Kept out of ``sprites.py`` so the pickup layer is one small,
self-contained hook in ``main.draw``, like ``loot_beams_render``.
The caller draws this *after* the HUD (so the mote visibly lands
on the inventory line) but under menus/overlays and the floor
transition.

Kind is shape, never color alone (see ``core/pickup_fly.py``):
circle potion, triangle ammo, square bomb, hexagon smoke, bar
scroll, ring key, shield armor, blade melee weapon, chevron
bow, diamond anything else. Colors come from
``core/palette.item_color`` — the item's own color by default,
Okabe-Ito under the colorblind palette, bright primaries in
high contrast. The shapes fallback collapses every kind to a
simple outlined diamond mote with a diamond trail, matching its
flat readable style; high contrast keeps the kind shapes as
bold outlines with no soft trail fill.
"""

from __future__ import annotations

import math

import pygame

from aetherfall.core.palette import (
    PALETTE_HIGH_CONTRAST,
    item_color,
    normalize_palette,
)
from aetherfall.sprites import RENDERER_SPRITES

# Base mote half-size in px at scale 1 (24px tiles: the mote is
# a token, not a second sprite, so it never hides the hero).
_BASE_RADIUS = 7.0


def _shape_points(
    shape: str, cx: float, cy: float, radius: float
) -> list[tuple[float, float]] | None:
    """Polygon points for a mote shape; None means draw a circle."""
    if shape == "circle":
        return None
    if shape == "triangle":
        return [
            (cx, cy - radius),
            (cx + radius * 0.9, cy + radius * 0.75),
            (cx - radius * 0.9, cy + radius * 0.75),
        ]
    if shape == "square":
        r = radius * 0.82
        return [(cx - r, cy - r), (cx + r, cy - r),
                (cx + r, cy + r), (cx - r, cy + r)]
    if shape == "hexagon":
        return [
            (
                cx + radius * math.cos(math.radians(60 * i - 90)),
                cy + radius * math.sin(math.radians(60 * i - 90)),
            )
            for i in range(6)
        ]
    if shape == "bar":  # scroll: tall rounded-ish strip
        w = radius * 0.45
        return [(cx - w, cy - radius), (cx + w, cy - radius),
                (cx + w, cy + radius), (cx - w, cy + radius)]
    if shape == "shield":  # armor: pentagon, point down
        return [
            (cx - radius * 0.85, cy - radius * 0.8),
            (cx + radius * 0.85, cy - radius * 0.8),
            (cx + radius * 0.85, cy + radius * 0.15),
            (cx, cy + radius),
            (cx - radius * 0.85, cy + radius * 0.15),
        ]
    if shape == "blade":  # melee weapon: tall diamond
        return [
            (cx, cy - radius * 1.25),
            (cx + radius * 0.5, cy),
            (cx, cy + radius * 1.25),
            (cx - radius * 0.5, cy),
        ]
    if shape == "chevron":  # bow: upward chevron band
        return [
            (cx - radius, cy + radius * 0.55),
            (cx, cy - radius * 0.85),
            (cx + radius, cy + radius * 0.55),
            (cx + radius * 0.55, cy + radius * 0.55),
            (cx, cy - radius * 0.15),
            (cx - radius * 0.55, cy + radius * 0.55),
        ]
    # diamond (gold, unknown kinds, and the shapes fallback)
    return [
        (cx, cy - radius),
        (cx + radius * 0.75, cy),
        (cx, cy + radius),
        (cx - radius * 0.75, cy),
    ]


def _draw_mote(
    surface: pygame.Surface,
    *,
    shape: str,
    cx: float,
    cy: float,
    radius: float,
    color: tuple[int, int, int],
    alpha: int,
    outline_only: bool,
) -> None:
    """One kind-shaped mote with a dark rim and bright core."""
    if alpha <= 0 or radius < 1:
        return
    points = _shape_points(shape, cx, cy, radius)
    if shape == "ring" and not outline_only:
        # Key: hollow ring with a hub dot, unmistakable vs the
        # potion's filled circle even in grayscale.
        pygame.draw.circle(
            surface, (*color, alpha), (round(cx), round(cy)),
            max(2, round(radius)), max(2, round(radius * 0.38)),
        )
        pygame.draw.circle(
            surface, (255, 255, 255, alpha), (round(cx), round(cy)), 1
        )
        return
    if points is None:
        center = (round(cx), round(cy))
        if not outline_only:
            pygame.draw.circle(
                surface, (10, 10, 16, alpha), center,
                max(2, round(radius + 1.5)),
            )
            pygame.draw.circle(
                surface, (*color, alpha), center, max(2, round(radius))
            )
            # Specular dot: the mote reads as a glossy token.
            pygame.draw.circle(
                surface, (255, 255, 255, alpha),
                (round(cx - radius * 0.35), round(cy - radius * 0.35)),
                max(1, round(radius * 0.28)),
            )
        else:
            pygame.draw.circle(
                surface, (*color, alpha), center,
                max(2, round(radius)), 2,
            )
        return
    if outline_only:
        pygame.draw.polygon(surface, (*color, alpha), points, 2)
        return
    # Dark rim first (slightly larger silhouette), then the
    # colored body, then a small white core for sparkle.
    rim = _shape_points(shape, cx, cy, radius + 1.5)
    if rim is not None:
        pygame.draw.polygon(surface, (10, 10, 16, alpha), rim)
    pygame.draw.polygon(surface, (*color, alpha), points)
    pygame.draw.circle(
        surface, (255, 255, 255, alpha), (round(cx), round(cy)),
        max(1, round(radius * 0.22)),
    )


def draw_pickup_flies(
    screen: pygame.Surface,
    frames,
    *,
    mode: str,
    palette: str,
) -> None:
    """Flying pickup motes + trails + HUD arrival rings.

    Already resolved/filtered by the caller (empty under reduced
    motion or effects intensity 0). Shapes mode draws simple
    diamond motes; high contrast draws bold kind-shape outlines.
    """
    frames = tuple(frames)
    if not frames:
        return
    palette = normalize_palette(palette)
    shapes_mode = mode != RENDERER_SPRITES
    outline_only = shapes_mode or palette == PALETTE_HIGH_CONTRAST
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    for frame in frames:
        color = item_color(
            palette, key=frame.key, kind=frame.kind,
            default_color=frame.color,
        )
        # Soft trail wake behind the mote (diamond pips in the
        # shapes fallback, nothing filled in high contrast).
        for point in frame.trail:
            if point.alpha <= 0:
                continue
            if shapes_mode:
                r = max(1.5, point.radius_px)
                pygame.draw.polygon(
                    overlay,
                    (*color, point.alpha),
                    [
                        (point.x, point.y - r),
                        (point.x + r * 0.75, point.y),
                        (point.x, point.y + r),
                        (point.x - r * 0.75, point.y),
                    ],
                    1,
                )
            elif not outline_only:
                pygame.draw.circle(
                    overlay,
                    (*color, point.alpha),
                    (round(point.x), round(point.y)),
                    max(1, round(point.radius_px)),
                )
        # Arrival ring on the HUD line, in the mote's shape
        # language: ellipse normally, diamond in shapes mode.
        if frame.ring_alpha > 0 and frame.ring_radius_px > 0:
            tx, ty = frame.target
            rx = frame.ring_radius_px
            ry = rx * 0.45
            if shapes_mode:
                pygame.draw.polygon(
                    overlay,
                    (*color, frame.ring_alpha),
                    [(tx, ty - ry), (tx + rx, ty),
                     (tx, ty + ry), (tx - rx, ty)],
                    2,
                )
            else:
                pygame.draw.ellipse(
                    overlay,
                    (*color, frame.ring_alpha),
                    pygame.Rect(tx - rx, ty - ry, rx * 2, ry * 2),
                    2,
                )
        _draw_mote(
            overlay,
            shape="diamond" if shapes_mode else frame.shape,
            cx=frame.x,
            cy=frame.y,
            radius=_BASE_RADIUS * frame.scale,
            color=color,
            alpha=frame.alpha,
            outline_only=outline_only,
        )
    screen.blit(overlay, (0, 0))
