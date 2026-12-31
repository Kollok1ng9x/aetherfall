"""pygame drawing for wet-floor sheen and reflections.

Kept out of ``sprites.py`` so the damp layer is one small,
self-contained hook in ``main.draw``, like ``light_shafts_render``.
Sprites renderer only: the shapes fallback stays flat, and
high-contrast draws nothing, so those paths stay pixel-identical.
The caller draws this over tiles/room dressing/light shafts but
below torches, entities, telegraphs, and markers, and only
resolves wet tiles on visible floor, so sheen never obscures or
reveals anything.

Puddles darken the stone (a translucent deep ellipse) with a
pale specular rim arc and one short highlight streak; sheen
tiles are just broken horizontal highlight streaks. Identity is
carried by shape — ellipse-with-rim vs streaks — never color
alone. Reflection streaks are additive broken segments in the
source's palette-resolved color (hero/enemy/torch), alpha-capped
upstream in ``core.wet_floor``. Sheen/highlight colors are pale
and luminance-led per palette, so the colorblind palette reads
the same wet stone without a hue cue.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST
from aetherfall.sprites import RENDERER_SPRITES

# (puddle body, specular highlight) per palette. The body is a
# deep blue-grey that darkens any biome floor tint; the
# highlight is pale enough to read as luminance, not hue.
_WET_COLORS = {
    PALETTE_COLORBLIND: ((18, 34, 58), (170, 220, 255)),
}
_DEFAULT_WET_COLORS = ((16, 28, 48), (190, 220, 245))


def wet_colors(palette: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """(puddle body, specular highlight) colors for ``palette``."""
    return _WET_COLORS.get(palette, _DEFAULT_WET_COLORS)


def _scaled(color: tuple[int, int, int], alpha: int) -> tuple[int, int, int]:
    """``color`` baked at additive strength ``alpha`` (0..255)."""
    return tuple(round(channel * alpha / 255) for channel in color)  # type: ignore[return-value]


# Scratch surfaces, reused across frames: a fresh screen-sized
# surface is allocated (and, for the glow, black-filled) on every
# call otherwise. A reused surface cleared the same way holds
# exactly the pixels a fresh one would, so output is identical.
_OVERLAYS: dict[tuple[int, int], pygame.Surface] = {}
_GLOWS: dict[tuple[int, int], pygame.Surface] = {}


def _scratch(
    cache: dict[tuple[int, int], pygame.Surface],
    size: tuple[int, int],
    *,
    alpha: bool,
) -> pygame.Surface:
    surface = cache.get(size)
    if surface is None:
        surface = (
            pygame.Surface(size, pygame.SRCALPHA)
            if alpha
            else pygame.Surface(size)
        )
        cache[size] = surface
    surface.fill((0, 0, 0, 0) if alpha else (0, 0, 0))
    return surface


def _clear_wet_floor_cache() -> None:
    """Drop the scratch surfaces (tests)."""
    _OVERLAYS.clear()
    _GLOWS.clear()


def draw_wet_floor(
    screen: pygame.Surface,
    wet,
    streaks,
    *,
    tile: int,
    mode: str,
    palette: str,
) -> None:
    """Damp ellipses/sheen plus additive reflection streaks.

    Already resolved/filtered by the caller (visible floor only,
    intensity applied). No-op in shapes mode and high-contrast.
    Everything is clipped inside its own tile (radii are capped
    upstream and re-clamped here), preserving the 24px grid.
    """
    if mode != RENDERER_SPRITES or palette == PALETTE_HIGH_CONTRAST:
        return
    wet = tuple(wet)
    streaks = tuple(streaks)
    if not wet and not streaks:
        return
    body_color, highlight_color = wet_colors(palette)
    # Puddle bodies darken: normal alpha blit on an overlay.
    overlay = _scratch(_OVERLAYS, screen.get_size(), alpha=True)
    for damp in wet:
        cx = round((damp.position[0] + 0.5) * tile)
        cy = round((damp.position[1] + 0.58) * tile)
        rx = max(2, min(tile // 2 - 1, round(damp.radius_x * tile)))
        ry = max(1, min(tile // 3, round(damp.radius_y * tile)))
        rect = pygame.Rect(cx - rx, cy - ry, rx * 2, ry * 2)
        if damp.kind == "puddle":
            pygame.draw.ellipse(
                overlay, (*body_color, damp.alpha + 40), rect
            )
            # Pale rim along the top edge: the specular lip that
            # reads as standing water at 24px.
            pygame.draw.arc(
                overlay,
                (*highlight_color, min(255, damp.alpha + 25)),
                rect,
                0.35,
                2.79,
                1,
            )
        # Broken highlight streaks: three for sheen tiles, one
        # short glint across a puddle. Offsets derive from the
        # tile phase so neighbouring tiles do not align.
        rows = 3 if damp.kind == "sheen" else 1
        for row in range(rows):
            y = cy - ry + round((row + 1) * (2 * ry) / (rows + 1))
            inset = round(rx * (0.25 + 0.2 * ((damp.phase + row * 0.37) % 1.0)))
            pygame.draw.line(
                overlay,
                (*highlight_color, min(255, damp.alpha + 25)),
                (cx - rx + inset, y),
                (cx + rx - inset // 2, y),
                1,
            )
    screen.blit(overlay, (0, 0))
    if not streaks:
        return
    # Reflections lift the wet stone additively, like light.
    glow = _scratch(_GLOWS, screen.get_size(), alpha=False)
    for streak in streaks:
        cx = streak.center[0] * tile
        cy = streak.center[1] * tile
        for segment in streak.segments:
            half = max(1, round(segment.half_width * tile))
            x = round(cx + segment.dx * tile)
            y = round(cy + segment.dy * tile)
            # Clamp inside the carrying tile so a streak can
            # never paint a neighbouring wall or unseen tile.
            left = streak.tile[0] * tile + 1
            right = (streak.tile[0] + 1) * tile - 2
            pygame.draw.line(
                glow,
                _scaled(streak.color, segment.alpha),
                (max(left, x - half), y),
                (min(right, x + half), y),
                2,
            )
    screen.blit(glow, (0, 0), special_flags=pygame.BLEND_ADD)
