"""pygame drawing for per-biome ambient atmosphere.

Kept out of ``sprites.py`` so the atmosphere layer is one small,
self-contained hook in ``main.draw``. Sprites renderer only: the
shapes fallback stays flat and ungraded. The caller draws the
grade and particles over tiles/vignette but below torches,
entities, telegraphs, and markers, and only passes particles on
visible tiles, so atmosphere never obscures or reveals anything.
"""

from __future__ import annotations

import pygame

from aetherfall.sprites import RENDERER_SPRITES


def draw_color_grade(
    screen: pygame.Surface,
    width: int,
    height: int,
    grade: tuple[tuple[int, int, int], int],
    *,
    mode: str,
) -> None:
    """Subtle per-biome tint over the board (alpha-capped upstream).

    A neutral grade (alpha 0, Stone Crypt) draws nothing, keeping
    the original look pixel-identical.
    """
    color, alpha = grade
    if mode != RENDERER_SPRITES or alpha <= 0:
        return
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    overlay.fill((*color, alpha))
    screen.blit(overlay, (0, 0))


def draw_ambient_particles(
    screen: pygame.Surface,
    particles,
    *,
    tile: int,
    mode: str,
) -> None:
    """Ambient specks from ``core.ambient.ambient_particles``.

    Already filtered by the caller to visible tiles with lighting
    on. Faint 1-3px dots in the biome's color, below entities.
    """
    if mode != RENDERER_SPRITES:
        return
    for x_tiles, y_tiles, alpha, radius, color in particles:
        if alpha <= 0:
            continue
        speck = pygame.Surface(
            (radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA
        )
        pygame.draw.circle(speck, (*color, alpha), (radius, radius), radius)
        screen.blit(
            speck,
            (
                round(x_tiles * tile) - radius,
                round(y_tiles * tile) - radius,
            ),
        )
