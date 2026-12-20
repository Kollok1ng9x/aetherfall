"""Boss health bar + intro banner renderer.

Drawn over the board area only (never the HUD), fixed to the
screen so board shake cannot move it, above the low-health
vignette and below menus/overlays. Text/shape first: hollow
eight-point star (the minimap boss silhouette), ``BOSS — name``
plus numeric ``HP n/max``, and segment ticks across the fill, so
nothing depends on color alone in either palette or renderer.
The fill uses the palette's semantic ``boss`` color (reddish
purple in the colorblind palette). All timing/layout math lives
in ``core/boss_bar.py``; this module only paints a view.
"""

from __future__ import annotations

import pygame

from aetherfall.core.boss_bar import (
    TICK_FRACTIONS,
    BossBarView,
    banner_rect,
    bar_rect,
    filled_px,
)
from aetherfall.core.minimap import marker_points
from aetherfall.core.palette import PALETTE_DEFAULT, semantic_color

_PANEL = (16, 10, 24)
_TRACK = (34, 26, 44)
_TEXT = (245, 240, 250)


def _star(
    surface: pygame.Surface,
    center: tuple[int, int],
    radius: int,
    color: tuple[int, int, int],
) -> None:
    pygame.draw.polygon(
        surface, color, marker_points("boss", center, radius), 2
    )


def draw_boss_bar(
    screen: pygame.Surface,
    board_width: int,
    font: pygame.font.Font,
    *,
    view: BossBarView,
    palette: str = PALETTE_DEFAULT,
    large_text: bool = False,
    low_hp_plate: bool = False,
) -> None:
    """Paint the persistent bar and (while it lasts) the banner."""
    if not view.visible or board_width <= 0:
        return
    accent = semantic_color(palette, "boss")
    left, top, width, height = bar_rect(
        board_width, large_text=large_text, low_hp_plate=low_hp_plate
    )
    if width <= 0:
        return
    # Panel + accent border, matching the beveled UI panels.
    pygame.draw.rect(screen, _PANEL, (left, top, width, height))
    pygame.draw.rect(screen, accent, (left, top, width, height), 2)
    _star(screen, (left + 18, top + height // 2), 10, accent)
    _star(screen, (left + width - 18, top + height // 2), 10, accent)

    label = font.render(view.label, True, _TEXT)
    # Track under the label, inset clear of the end stars.
    track_left = left + 36
    track_width = width - 72
    track_height = 8 if large_text else 7
    track_top = top + height - track_height - 6
    pygame.draw.rect(
        screen, _TRACK, (track_left, track_top, track_width, track_height)
    )
    fill = filled_px(track_width, view.hp, view.max_hp)
    if fill > 0:
        pygame.draw.rect(
            screen, accent, (track_left, track_top, fill, track_height)
        )
        # Gloss line on the fill's top edge (flat shapes read too:
        # the label/ticks carry the value either way).
        pygame.draw.line(
            screen,
            _TEXT,
            (track_left, track_top),
            (track_left + fill - 1, track_top),
        )
    for fraction in TICK_FRACTIONS:
        tick_x = track_left + round(track_width * fraction)
        pygame.draw.line(
            screen,
            _PANEL,
            (tick_x, track_top),
            (tick_x, track_top + track_height - 1),
            2 if fraction in (0.25, 0.5, 0.75) else 1,
        )
    screen.blit(
        label,
        (
            left + (width - label.get_width()) // 2,
            top + max(2, (track_top - top - label.get_height()) // 2),
        ),
    )

    if not view.banner_visible:
        return
    b_left, b_top, b_width, b_height = banner_rect(
        board_width,
        large_text=large_text,
        offset_y=view.banner_offset_y,
        low_hp_plate=low_hp_plate,
    )
    if b_width <= 0:
        return
    # Banner on its own alpha surface so the fade (never under
    # reduced motion -- core returns steady 255 there) is uniform.
    banner = pygame.Surface((b_width, b_height), pygame.SRCALPHA)
    pygame.draw.rect(banner, (*_PANEL, 235), (0, 0, b_width, b_height))
    pygame.draw.rect(banner, accent, (0, 0, b_width, b_height), 3)
    pygame.draw.line(
        banner, accent, (10, 8), (b_width - 11, 8), 1
    )
    pygame.draw.line(
        banner, accent, (10, b_height - 9), (b_width - 11, b_height - 9), 1
    )
    _star(banner, (30, b_height // 2), 13, accent)
    _star(banner, (b_width - 30, b_height // 2), 13, accent)
    title = font.render(view.banner_title, True, _TEXT)
    subtitle = font.render(view.banner_subtitle, True, accent)
    group_top = (
        b_height - title.get_height() - subtitle.get_height() - 4
    ) // 2
    banner.blit(title, ((b_width - title.get_width()) // 2, group_top))
    banner.blit(
        subtitle,
        (
            (b_width - subtitle.get_width()) // 2,
            group_top + title.get_height() + 4,
        ),
    )
    banner.set_alpha(view.banner_alpha)
    screen.blit(banner, (b_left, b_top))
