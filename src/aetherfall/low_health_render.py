"""Low-health edge vignette renderer (issue #45).

Drawn over the board area only (never the HUD), after the board is
blitted so screen shake cannot move it, and before menus/overlays
so those stay clean. Edge darkening + tinted rim + corner brackets
+ a "LOW HP" text plate: readable in both palettes/renderers and
never by color alone. The gradient dies out EDGE_DEPTH_PX from
each edge, so the board center is never obscured.
"""

from __future__ import annotations

import pygame

from aetherfall.core.low_health import EDGE_DEPTH_PX, edge_alpha
from aetherfall.core.palette import PALETTE_DEFAULT, semantic_color

_BAND = 8


def draw_low_health_vignette(
    screen: pygame.Surface,
    width: int,
    height: int,
    font: pygame.font.Font,
    *,
    strength: float,
    palette: str = PALETTE_DEFAULT,
) -> None:
    if strength <= 0 or width <= 0 or height <= 0:
        return
    tint = semantic_color(palette, "aim")
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    step = 0
    while step < EDGE_DEPTH_PX:
        alpha = edge_alpha(step, strength)
        if alpha > 0:
            # Filled edge strips (not outlines) so bands melt into
            # a smooth gradient. Darkening carries the cue in any
            # palette; the tint rides on top of it.
            for color in ((0, 0, 0, alpha), (*tint, round(alpha * 0.5))):
                pygame.draw.rect(overlay, color, (0, step, width, _BAND))
                pygame.draw.rect(
                    overlay, color, (0, height - step - _BAND, width, _BAND)
                )
                pygame.draw.rect(overlay, color, (step, 0, _BAND, height))
                pygame.draw.rect(
                    overlay, color, (width - step - _BAND, 0, _BAND, height)
                )
        step += _BAND
    # Corner brackets: a shape cue that survives any palette.
    arm = 34
    inset = 6
    bracket = (*tint, round(210 * min(1.0, strength)))
    for cx, cy, sx, sy in (
        (inset, inset, 1, 1),
        (width - inset, inset, -1, 1),
        (inset, height - inset, 1, -1),
        (width - inset, height - inset, -1, -1),
    ):
        pygame.draw.line(overlay, bracket, (cx, cy), (cx + sx * arm, cy), 4)
        pygame.draw.line(overlay, bracket, (cx, cy), (cx, cy + sy * arm), 4)
    screen.blit(overlay, (0, 0))
    # Text plate, top-center of the board.
    label = font.render("! LOW HP !", True, (255, 255, 255))
    plate_w = label.get_width() + 16
    plate_h = label.get_height() + 8
    left = (width - plate_w) // 2
    pygame.draw.rect(screen, (30, 8, 10), (left, 6, plate_w, plate_h))
    pygame.draw.rect(screen, tint, (left, 6, plate_w, plate_h), 2)
    screen.blit(label, (left + 8, 10))
