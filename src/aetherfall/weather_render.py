"""pygame drawing for per-biome weather visuals.

Kept out of ``sprites.py`` so the weather layer is one small,
self-contained hook in ``main.draw``, like ``wet_floor_render``.
Sprites renderer only: the shapes fallback stays flat, and
high-contrast draws nothing, so those paths stay pixel-identical.
The caller draws this over tiles/room dressing/light shafts/wet
floor but below torches, entities, telegraphs, and markers, and
only passes visible tiles, so weather never obscures or reveals
anything; this module re-checks visibility per mark/segment.

Identity is carried by shape — falling streak + splash ring,
tumbling ash diamond, soft round ash mote, breath-puff cluster
over mist ellipses, wavy aurora ribbons — never color alone.
The colorblind palette remaps hues to Okabe-Ito sky blue /
yellow / grey / white, which keeps every kind distinct by
luminance and shape (the two Ember Halls ash layers split into
light flakes and dimmer motes). Alphas are capped upstream in
``core.weather``.
"""

from __future__ import annotations

import math
from itertools import pairwise

import pygame

from aetherfall.core.palette import PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST
from aetherfall.core.weather import aurora_points
from aetherfall.sprites import RENDERER_SPRITES

Color = tuple[int, int, int]

# Colorblind remaps (Okabe-Ito): rain sky blue, ash neutral
# grey, breath/mist white, aurora sky blue vs yellow by ribbon.
# Ashfall motes take a dimmer grey than the ash flakes so the
# two Ember Halls layers stay apart by luminance.
_COLORBLIND_KIND_COLORS: dict[str, Color] = {
    "drip_streak": (86, 180, 233),
    "splash_ring": (86, 180, 233),
    "ash_flake": (205, 205, 205),
    "ash_mote": (168, 168, 168),
    "breath_puff": (245, 245, 245),
    "mist_wisp": (220, 230, 240),
}
_COLORBLIND_AURORA: tuple[Color, Color] = ((86, 180, 233), (240, 228, 66))


# Scratch overlay, reused across frames: a fresh screen-sized
# SRCALPHA surface is allocated on every call otherwise. Cleared
# to transparent on each use, it holds exactly the pixels a fresh
# surface would, so output is identical.
_OVERLAYS: dict[tuple[int, int], pygame.Surface] = {}


def _scratch_overlay(size: tuple[int, int]) -> pygame.Surface:
    surface = _OVERLAYS.get(size)
    if surface is None:
        surface = pygame.Surface(size, pygame.SRCALPHA)
        _OVERLAYS[size] = surface
    surface.fill((0, 0, 0, 0))
    return surface


def _clear_weather_cache() -> None:
    """Drop the scratch overlay (tests)."""
    _OVERLAYS.clear()


def weather_color(palette: str, mark) -> Color:
    """Draw color for one mark under ``palette``.

    Default (and unknown) palettes use the mark's own color;
    colorblind remaps by kind, with aurora ribbons alternating
    sky blue / yellow by their core color's green dominance.
    """
    if palette != PALETTE_COLORBLIND:
        return mark.color
    if mark.kind == "aurora_band":
        return (
            _COLORBLIND_AURORA[0]
            if mark.color[1] >= mark.color[0]
            else _COLORBLIND_AURORA[1]
        )
    return _COLORBLIND_KIND_COLORS.get(mark.kind, mark.color)


def _draw_aurora(overlay, mark, *, tile, palette, visible) -> None:
    """One ribbon: soft wide stroke + brighter core, clipped.

    Segments draw only where their midpoint tile is visible, so
    a ribbon can never paint (or reveal) unseen layout.
    """
    color = weather_color(palette, mark)
    points = aurora_points(mark)
    for width, alpha in ((7, mark.alpha), (3, min(255, mark.alpha + 26))):
        for (x1, y1), (x2, y2) in pairwise(points):
            midpoint = (int((x1 + x2) / 2), int((y1 + y2) / 2))
            if midpoint not in visible:
                continue
            pygame.draw.line(
                overlay,
                (*color, alpha),
                (round(x1 * tile), round(y1 * tile)),
                (round(x2 * tile), round(y2 * tile)),
                width,
            )


def draw_weather(
    screen: pygame.Surface,
    marks,
    *,
    tile: int,
    mode: str,
    palette: str,
    visible,
) -> None:
    """Weather marks over the board, below everything readable.

    Already resolved by the caller (intensity/reduced motion
    applied in ``core.weather``); visibility is enforced here.
    No-op in shapes mode and high-contrast.
    """
    if mode != RENDERER_SPRITES or palette == PALETTE_HIGH_CONTRAST:
        return
    marks = tuple(marks)
    if not marks:
        return
    visible = set(visible)
    overlay = _scratch_overlay(screen.get_size())
    for mark in marks:
        if mark.alpha <= 0:
            continue
        if mark.kind == "aurora_band":
            _draw_aurora(
                overlay, mark, tile=tile, palette=palette,
                visible=visible,
            )
            continue
        if (int(mark.x), int(mark.y)) not in visible:
            continue
        color = weather_color(palette, mark)
        cx = round(mark.x * tile)
        cy = round(mark.y * tile)
        if mark.kind == "drip_streak":
            length = max(3, round(mark.size * tile))
            pygame.draw.line(
                overlay, (*color, mark.alpha),
                (cx, cy - length), (cx, cy), 2,
            )
            # Bright droplet head at the falling tip.
            pygame.draw.circle(
                overlay, (*color, min(255, mark.alpha + 40)),
                (cx, cy), 2,
            )
        elif mark.kind == "splash_ring":
            rx = max(2, round(mark.size * tile))
            ry = max(1, round(rx * 0.38))
            pygame.draw.ellipse(
                overlay, (*color, mark.alpha),
                pygame.Rect(cx - rx, cy - ry, rx * 2, ry * 2), 1,
            )
        elif mark.kind == "ash_flake":
            radius = max(2, round(mark.size * tile))
            angle = mark.phase * 6.283185307
            points = [
                (
                    cx + round(radius * math.cos(angle + step * 1.5707963)),
                    cy + round(
                        radius * 0.7 * math.sin(angle + step * 1.5707963)
                    ),
                )
                for step in range(4)
            ]
            pygame.draw.polygon(overlay, (*color, mark.alpha), points)
        elif mark.kind == "ash_mote":
            radius = max(2, round(mark.size * tile))
            # A soft round mote: faint halo, brighter core —
            # round where the ash flakes are diamonds, so the
            # two layers never read as one.
            pygame.draw.circle(
                overlay, (*color, mark.alpha // 2),
                (cx, cy), radius + 1,
            )
            pygame.draw.circle(
                overlay, (*color, min(255, mark.alpha + 30)),
                (cx, cy), max(1, radius - 1),
            )
        elif mark.kind == "breath_puff":
            radius = max(2, round(mark.size * tile))
            # Overlapping soft circles read as one exhale cloud,
            # never as a solid disc over the hero.
            for dx, dy, scale in (
                (0, 0, 1.0), (-radius // 2, radius // 4, 0.7),
                (radius // 2, radius // 5, 0.75), (0, -radius // 3, 0.6),
            ):
                pygame.draw.circle(
                    overlay, (*color, mark.alpha),
                    (cx + dx, cy + dy), max(1, round(radius * scale)),
                )
        elif mark.kind == "mist_wisp":
            rx = max(4, round(mark.size * tile))
            ry = max(2, round(rx * 0.22))
            pygame.draw.ellipse(
                overlay, (*color, mark.alpha),
                pygame.Rect(cx - rx, cy - ry, rx * 2, ry * 2),
            )
    screen.blit(overlay, (0, 0))
