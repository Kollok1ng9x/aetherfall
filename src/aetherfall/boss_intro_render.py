"""Boss intro cinematic renderer (letterbox + name banner).

Drawn over the board area only (never the HUD), fixed to the
screen so board shake cannot move it, above the low-health
vignette/damage chevrons and below the boss bar, HUD, and
menus/overlays -- the persistent bar stays readable on top of
the letterbox. Flat shapes and text only, so the sprites and
shapes renderers (and both palettes) get the identical moment;
the fill uses the palette's semantic ``boss`` color, but meaning
rides on the ``BOSS — name`` text, hollow eight-point stars (the
minimap boss silhouette), a diamond accent row, and hatched
letterbox edges, never color alone. All timing/layout math lives
in ``core/boss_intro.py``; this module only paints a view.
Reduced motion arrives as a static full-alpha banner with no
bars, and intensity 0 never produces a visible view at all.
"""

from __future__ import annotations

import pygame

from aetherfall.core.boss_intro import (
    BossIntroView,
    diamond_centers,
    hatch_xs,
)
from aetherfall.core.minimap import marker_points
from aetherfall.core.palette import PALETTE_DEFAULT, semantic_color

_BAR = (4, 4, 8)
_PANEL = (16, 10, 24)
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


def _letterbox_bar(
    screen: pygame.Surface,
    board_width: int,
    *,
    top: int,
    height: int,
    accent: tuple[int, int, int],
    inner_edge_at_bottom: bool,
) -> None:
    """One solid bar with an accent rule + hatch ticks on its
    inner edge, so the frame reads by pattern, not color alone."""
    pygame.draw.rect(screen, _BAR, (0, top, board_width, height))
    edge_y = top + height - 1 if inner_edge_at_bottom else top
    pygame.draw.line(screen, accent, (0, edge_y), (board_width - 1, edge_y), 2)
    tick = 7 if inner_edge_at_bottom else -7
    for x in hatch_xs(board_width):
        pygame.draw.line(
            screen, accent, (x, edge_y), (x + 6, edge_y - tick), 2
        )


def draw_boss_intro_cinematic(
    screen: pygame.Surface,
    board_width: int,
    board_height: int,
    font: pygame.font.Font,
    *,
    view: BossIntroView,
    palette: str = PALETTE_DEFAULT,
    large_text: bool = False,
) -> None:
    """Paint the letterbox bars and centered name banner."""
    if not view.visible or board_width <= 0 or board_height <= 0:
        return
    accent = semantic_color(palette, "boss")
    bar = max(0, min(view.bar_height_px, board_height // 2))
    if bar > 0:
        _letterbox_bar(
            screen, board_width, top=0, height=bar, accent=accent,
            inner_edge_at_bottom=True,
        )
        _letterbox_bar(
            screen, board_width, top=board_height - bar, height=bar,
            accent=accent, inner_edge_at_bottom=False,
        )
    left, top, width, height = view.banner_rect
    if width <= 0 or height <= 0 or view.banner_alpha <= 0:
        return
    # Banner on its own alpha surface so the fade (never under
    # reduced motion -- core returns steady 255 there) is uniform.
    banner = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.rect(banner, (*_PANEL, 238), (0, 0, width, height))
    pygame.draw.rect(banner, accent, (0, 0, width, height), 3)
    pygame.draw.line(banner, accent, (10, 8), (width - 11, 8), 1)
    pygame.draw.line(
        banner, accent, (10, height - 9), (width - 11, height - 9), 1
    )
    _star(banner, (32, height // 2), 14, accent)
    _star(banner, (width - 32, height // 2), 14, accent)
    for cx, cy in diamond_centers((0, 0, width, height)):
        pygame.draw.polygon(
            banner,
            accent,
            [(cx, cy - 4), (cx + 4, cy), (cx, cy + 4), (cx - 4, cy)],
        )
    small = pygame.font.SysFont(None, 20 if large_text else 17)
    title = font.render(view.title, True, _TEXT)
    subtitle = small.render(view.subtitle, True, accent)
    hint = small.render(view.skip_hint, True, _TEXT)
    group_height = (
        title.get_height() + subtitle.get_height() + hint.get_height() + 8
    )
    y = max(4, (height - group_height) // 2 - 4)
    for line in (title, subtitle, hint):
        banner.blit(line, ((width - line.get_width()) // 2, y))
        y += line.get_height() + 4
    banner.set_alpha(view.banner_alpha)
    screen.blit(banner, (left, top))
