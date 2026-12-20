"""Floor-descent transition renderer (iris / fade + depth banner).

Paints one ``core.floor_transition.TransitionFrame`` over the
finished frame: darkness with a soft-edged iris hole around the
hero (plus faint contracting stairwell-shaft rings while it
closes), or a plain fade under reduced motion, and the centered
"Depth N — biome" banner plate. All timing/geometry lives in
``core/floor_transition.py``; this module only paints. The caller
(``main.draw``) blits the old floor's snapshot first while the
frame asks for it, so the iris closes over the floor the hero is
leaving and opens on the new one.
"""

from __future__ import annotations

import pygame

from aetherfall.core.floor_transition import (
    FloorTransition,
    TransitionFrame,
    banner_font_size,
    banner_subtitle_font_size,
    cover_radius,
)
from aetherfall.core.palette import PALETTE_DEFAULT, semantic_color

_DARKNESS = (4, 4, 10)
_RING_COLOR = (255, 190, 110)
_PLATE = (10, 8, 18)
_TEXT = (245, 240, 250)
_SUBTITLE = (200, 192, 216)
# Soft iris edge: feather bands from full darkness to clear.
_FEATHER_PX = 28
_FEATHER_BANDS = 7

# Banner fonts are created once per size, not once per frame.
_font_cache: dict[tuple[int, bool], pygame.font.Font] = {}


def _banner_font(size: int, *, bold: bool) -> pygame.font.Font:
    key = (size, bold)
    font = _font_cache.get(key)
    if font is None:
        font = pygame.font.SysFont(None, size, bold=bold)
        _font_cache[key] = font
    return font


def _draw_darkness(
    screen: pygame.Surface,
    transition: FloorTransition,
    frame: TransitionFrame,
    *,
    center_px: tuple[int, int],
    now_ms: int,
) -> None:
    width, height = screen.get_size()
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    if frame.iris_radius_px is None:
        # Reduced-motion fade: uniform darkness, no geometry.
        alpha = round(255 * frame.darkness_alpha)
        if alpha <= 0:
            return
        overlay.fill((*_DARKNESS, alpha))
        screen.blit(overlay, (0, 0))
        return
    overlay.fill((*_DARKNESS, 255))
    # Stairwell-shaft rings first: the iris punch below erases
    # whatever part of a ring falls inside the clear hole, so
    # rings only ever glow inside the darkness.
    cover = cover_radius(center_px, width, height)
    for radius, alpha in transition.shaft_rings(
        now_ms, cover_radius_px=cover
    ):
        if radius > 2 and alpha > 0:
            pygame.draw.circle(
                overlay, (*_RING_COLOR, alpha), center_px, round(radius), 2
            )
    # Feathered edge: filled discs from the outer feather rim
    # inward, each replacing the last with a clearer alpha, then
    # the fully clear hole. pygame.draw replaces pixels (alpha
    # included) on an SRCALPHA surface, which is what makes the
    # punch-through work when the overlay is blitted.
    radius = frame.iris_radius_px
    for band in range(_FEATHER_BANDS, 0, -1):
        band_radius = radius + _FEATHER_PX * band / _FEATHER_BANDS
        alpha = round(255 * band / _FEATHER_BANDS)
        pygame.draw.circle(
            overlay, (*_DARKNESS, alpha), center_px, round(band_radius)
        )
    if radius > 0:
        pygame.draw.circle(
            overlay, (0, 0, 0, 0), center_px, round(radius)
        )
    screen.blit(overlay, (0, 0))


def _draw_banner(
    screen: pygame.Surface,
    transition: FloorTransition,
    frame: TransitionFrame,
    *,
    board_height: int,
    large_text: bool,
    palette: str,
) -> None:
    alpha = frame.banner_alpha
    if alpha <= 0:
        return
    title_font = _banner_font(banner_font_size(large_text), bold=True)
    title = title_font.render(transition.title, True, _TEXT)
    subtitle = None
    if transition.tagline:
        subtitle_font = _banner_font(
            banner_subtitle_font_size(large_text), bold=False
        )
        subtitle = subtitle_font.render(transition.tagline, True, _SUBTITLE)
    pad_x = 36 if large_text else 28
    pad_y = 20 if large_text else 16
    gap = 8 if subtitle is not None else 0
    plate_w = max(
        title.get_width(),
        subtitle.get_width() if subtitle is not None else 0,
    ) + pad_x * 2
    plate_h = (
        title.get_height()
        + (subtitle.get_height() if subtitle is not None else 0)
        + gap
        + pad_y * 2
    )
    width = screen.get_width()
    left = (width - plate_w) // 2
    top = max(0, (board_height - plate_h) // 2)
    plate = pygame.Surface((plate_w, plate_h), pygame.SRCALPHA)
    plate.fill((*_PLATE, round(225 * alpha)))
    accent = semantic_color(palette, "wall")
    pygame.draw.rect(
        plate, (*accent, round(255 * alpha)), plate.get_rect(), 2
    )
    # Thin inner rule under the title: a shape cue, not color alone.
    rule_y = pad_y + title.get_height() + gap // 2
    if subtitle is not None:
        pygame.draw.line(
            plate,
            (*accent, round(180 * alpha)),
            (pad_x, rule_y),
            (plate_w - pad_x, rule_y),
            1,
        )
    screen.blit(plate, (left, top))
    title.set_alpha(round(255 * alpha))
    screen.blit(
        title, (left + (plate_w - title.get_width()) // 2, top + pad_y)
    )
    if subtitle is not None:
        subtitle.set_alpha(round(255 * alpha))
        screen.blit(
            subtitle,
            (
                left + (plate_w - subtitle.get_width()) // 2,
                top + pad_y + title.get_height() + gap,
            ),
        )


def draw_floor_transition(
    screen: pygame.Surface,
    transition: FloorTransition,
    frame: TransitionFrame,
    *,
    center_px: tuple[int, int],
    board_height: int,
    now_ms: int,
    large_text: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Paint the transition over the finished frame.

    Darkness covers the whole window (board and HUD) so the
    descent reads as leaving the floor entirely; the banner is
    centered on the board. A done frame paints nothing.
    """
    if frame.done:
        return
    _draw_darkness(
        screen, transition, frame, center_px=center_px, now_ms=now_ms
    )
    _draw_banner(
        screen,
        transition,
        frame,
        board_height=board_height,
        large_text=large_text,
        palette=palette,
    )
