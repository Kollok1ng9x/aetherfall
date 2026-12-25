"""pygame drawing for seasonal/holiday dungeon dressing.

Kept out of ``sprites.py`` so the festival layer is one small,
self-contained hook in ``main.draw`` (like ``ambient_render.py``).
Motifs are shape-first in both renderers — snowflake, petals, sun,
crescent — with the event glyph as a corner/center mark, so the
dressing and the offering never read by color alone. The default
palette uses each festival's own colors; the colorblind and
high-contrast palettes use the semantic seasonal colors instead.
The caller gates explored/visible tiles, so dressing never
reveals unseen layout, and draws decor/offering below entities,
telegraphs, and markers.
"""

from __future__ import annotations

import math

import pygame

from aetherfall.core.palette import (
    PALETTE_DEFAULT,
    normalize_palette,
    semantic_color,
)
from aetherfall.core.seasonal import SeasonalEvent
from aetherfall.core.visuals import shade
from aetherfall.sprites import COLOR_OUTLINE, RENDERER_SPRITES, dim

Color = tuple[int, int, int]
Point = tuple[int, int]


def seasonal_colors(
    event: SeasonalEvent, palette: str
) -> tuple[Color, Color]:
    """(primary, secondary) festival colors under ``palette``."""
    if normalize_palette(palette) == PALETTE_DEFAULT:
        return event.color, event.secondary_color
    return (
        semantic_color(palette, "seasonal"),
        semantic_color(palette, "seasonal_secondary"),
    )


def _motif(
    screen: pygame.Surface,
    event: SeasonalEvent,
    center: Point,
    radius: int,
    color: Color,
    secondary: Color,
    *,
    filled: bool = True,
) -> None:
    """One festival motif centered at ``center`` (shape-first)."""
    cx, cy = center
    r = max(3, radius)
    if event.key == "frostfall":
        # Snowflake: three axes with tick branches.
        for index in range(3):
            angle = index * math.pi / 3
            dx, dy = round(r * math.cos(angle)), round(r * math.sin(angle))
            pygame.draw.line(screen, color, (cx - dx, cy - dy), (cx + dx, cy + dy), 1)
            for sign in (-1, 1):
                tip = (cx + sign * dx, cy + sign * dy)
                for spread in (-0.7, 0.7):
                    branch = angle + (0 if sign > 0 else math.pi) + spread
                    pygame.draw.line(
                        screen,
                        secondary,
                        tip,
                        (
                            tip[0] - round(3 * math.cos(branch)),
                            tip[1] - round(3 * math.sin(branch)),
                        ),
                        1,
                    )
        pygame.draw.circle(screen, secondary, center, 1)
    elif event.key == "bloomtide":
        # Four petals around a center dot.
        petal = max(2, r // 2)
        for dx, dy in ((0, -petal), (petal, 0), (0, petal), (-petal, 0)):
            pygame.draw.circle(
                screen, color, (cx + dx, cy + dy), petal, 0 if filled else 1
            )
        pygame.draw.circle(screen, secondary, center, max(1, petal // 2))
    elif event.key == "ember_solstice":
        # Sun disc with eight rays.
        for index in range(8):
            angle = index * math.pi / 4
            inner = max(2, r - 3)
            pygame.draw.line(
                screen,
                secondary,
                (cx + round(inner * math.cos(angle)), cy + round(inner * math.sin(angle))),
                (cx + round(r * math.cos(angle)), cy + round(r * math.sin(angle))),
                1,
            )
        pygame.draw.circle(
            screen, color, center, max(2, r - 4), 0 if filled else 1
        )
        pygame.draw.circle(screen, COLOR_OUTLINE, center, max(2, r - 4), 1)
    else:  # hollow_moon
        # Crescent: outer arc plus an offset inner arc, with a star.
        rect = (cx - r, cy - r, r * 2, r * 2)
        pygame.draw.arc(screen, color, rect, math.pi / 2, 3 * math.pi / 2, 2)
        inner_rect = (cx - r + 4, cy - r + 2, r * 2 - 4, r * 2 - 4)
        pygame.draw.arc(
            screen, color, inner_rect, math.pi / 2, 3 * math.pi / 2, 2
        )
        pygame.draw.line(screen, secondary, (cx + r - 2, cy - 3), (cx + r - 2, cy + 3), 1)
        pygame.draw.line(screen, secondary, (cx + r - 5, cy), (cx + r + 1, cy), 1)


def draw_seasonal_decor(
    screen: pygame.Surface,
    position: Point,
    event: SeasonalEvent,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    dimmed: bool = False,
) -> None:
    """One hash-placed festival motif on a floor tile (harmless)."""
    center = (position[0] * tile + tile // 2, position[1] * tile + tile // 2)
    color, secondary = seasonal_colors(event, palette)
    if dimmed:
        color, secondary = dim(color, 2), dim(secondary, 2)
    if mode == RENDERER_SPRITES:
        _motif(screen, event, center, tile // 3, color, secondary, filled=False)
    else:
        glyph = font.render(event.decor_glyph, True, color)
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2, center[1] - glyph.get_height() // 2),
        )


def draw_seasonal_offering(
    screen: pygame.Surface,
    position: Point,
    event: SeasonalEvent,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    dimmed: bool = False,
    claimed: bool = False,
) -> None:
    """The seasonal offering: pedestal + motif + glyph.

    Ready vs claimed never depends on color alone: a claimed
    offering loses its filled motif (outline only), dims, and
    gains a crack across the pedestal, like a spent shrine.
    """
    left, top = position[0] * tile, position[1] * tile
    center = (left + tile // 2, top + tile // 2)
    color, secondary = seasonal_colors(event, palette)
    if dimmed or claimed:
        color, secondary = dim(color, 2), dim(secondary, 2)
    if mode == RENDERER_SPRITES:
        # Pedestal slab and stem under the motif.
        stone = shade(color, 0.45)
        pygame.draw.rect(screen, stone, (left + 4, top + tile - 7, tile - 8, 4))
        pygame.draw.rect(screen, color, (left + 4, top + tile - 7, tile - 8, 4), 1)
        pygame.draw.rect(screen, stone, (center[0] - 2, top + tile - 11, 4, 4))
        _motif(
            screen,
            event,
            (center[0], top + 9),
            7,
            color,
            secondary,
            filled=not claimed,
        )
        if claimed:
            pygame.draw.line(
                screen, COLOR_OUTLINE,
                (left + 8, top + tile - 11), (left + 13, top + tile - 4), 2,
            )
    else:
        # Pentagon backing in shapes mode (the minimap silhouette).
        points = tuple(
            (
                center[0] + round(8 * math.cos(-math.pi / 2 + index * 2 * math.pi / 5)),
                center[1] + round(8 * math.sin(-math.pi / 2 + index * 2 * math.pi / 5)),
            )
            for index in range(5)
        )
        pygame.draw.polygon(screen, shade(color, 0.4), points)
        pygame.draw.polygon(screen, color, points, 2 if not claimed else 1)
    glyph = font.render(event.glyph, True, secondary if not claimed else color)
    if mode == RENDERER_SPRITES:
        # Corner glyph, like shrines/traps, so an item or fighter
        # on the tile cannot hide what the tile is.
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1, top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2, center[1] - glyph.get_height() // 2),
        )


def draw_seasonal_particles(
    screen: pygame.Surface,
    particles,
    event: SeasonalEvent,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Festival motes (sprites only; shapes stays flat).

    Already filtered by the caller to visible tiles. Small
    diamonds in the festival colors, below entities/markers.
    """
    if mode != RENDERER_SPRITES:
        return
    color, secondary = seasonal_colors(event, palette)
    for x_tiles, y_tiles, alpha, radius, particle_color in particles:
        if alpha <= 0:
            continue
        # Default palette keeps the core's per-particle color;
        # other palettes remap primary/secondary semantically.
        if normalize_palette(palette) != PALETTE_DEFAULT:
            particle_color = (
                secondary if particle_color == event.secondary_color else color
            )
        cx, cy = round(x_tiles * tile), round(y_tiles * tile)
        speck = pygame.Surface((radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA)
        pygame.draw.polygon(
            speck,
            (*particle_color, alpha),
            [(radius, 0), (radius * 2, radius), (radius, radius * 2), (0, radius)],
        )
        screen.blit(speck, (cx - radius, cy - radius))
