"""Critical-hit floater renderer (math in ``core/crit_pop.py``).

Draws a crit damage number where ``sprites.draw_floater`` draws a
normal one (same tile anchor, same rise/fade, caller passes the
large-text font when enabled), scaled up per the resolved
:class:`~aetherfall.core.crit_pop.CritPopState`, over an
eight-point starburst and expanding ring with a radial spark
burst. The starburst + ``!`` + bigger digits carry the meaning —
shape/text, never color alone — so both palettes and the shapes
renderer read it; shapes keeps the starburst/ring outlines and
the enlarged ``!`` number and drops only the sparks (like
particles). An inactive state (effects intensity 0) delegates to
the classic floater unchanged.
"""

from __future__ import annotations

import pygame

from aetherfall.core.crit_pop import CritPopState, starburst_points
from aetherfall.core.palette import PALETTE_DEFAULT, semantic_color
from aetherfall.sprites import RENDERER_SPRITES, draw_floater

_OUTLINE = (15, 15, 22)


def _scaled(font: pygame.font.Font, text: str, color, scale: float):
    label = font.render(text, True, color)
    if scale == 1.0:
        return label
    size = (
        max(1, round(label.get_width() * scale)),
        max(1, round(label.get_height() * scale)),
    )
    return pygame.transform.smoothscale(label, size)


def draw_crit_floater(
    screen: pygame.Surface,
    position: tuple[int, int],
    text: str,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    state: CritPopState,
    rise: int = 0,
    alpha: int = 255,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """One crit pop above a fighter; classic floater if inactive."""
    if alpha <= 0:
        return
    if not state.active:
        draw_floater(
            screen, position, text, font, tile=tile, mode=mode,
            rise=rise, alpha=alpha, palette=palette,
        )
        return
    center_x = position[0] * tile + tile // 2
    # Same anchor as draw_floater: number top sits a tile above
    # the fighter center, rising as it fades. Accents center on
    # the number itself.
    label = _scaled(
        font, state.label, semantic_color(palette, "aim"), state.scale
    )
    outline = _scaled(font, state.label, _OUTLINE, state.scale)
    left = center_x - label.get_width() // 2
    top = position[1] * tile + tile // 2 - tile - rise
    # Keep the enlarged number centered on the classic anchor as
    # it overshoots, instead of growing down over the fighter.
    classic_h = font.get_height()
    top -= max(0, (label.get_height() - classic_h) // 2)
    center = (center_x, top + label.get_height() // 2)

    accent = semantic_color(palette, "elite")
    reach = int(max(state.starburst_radius, state.ring_radius)) + 8
    overlay = pygame.Surface((reach * 2, reach * 2), pygame.SRCALPHA)
    local = (reach, reach)

    def fade(value: int) -> int:
        return max(0, min(255, round(value * alpha / 255)))

    if state.starburst_alpha > 0:
        points = starburst_points(local, state.starburst_radius)
        # Dark underlay slightly larger keeps the star readable
        # over lit floors; the accent fill rides inside it.
        underlay = starburst_points(local, state.starburst_radius + 2)
        pygame.draw.polygon(
            overlay, (*_OUTLINE, fade(state.starburst_alpha)), underlay
        )
        pygame.draw.polygon(
            overlay, (*accent, fade(state.starburst_alpha)), points
        )
    if state.ring_alpha > 0 and state.ring_radius > 1:
        pygame.draw.circle(
            overlay, (*accent, fade(state.ring_alpha)), local,
            round(state.ring_radius), 2,
        )
    if mode == RENDERER_SPRITES:
        for dx, dy, radius, spark_alpha in state.sparks:
            end = (local[0] + dx, local[1] + dy)
            # Short radial streak, not just a dot: direction reads
            # even at 24px tiles.
            start = (local[0] + dx * 0.55, local[1] + dy * 0.55)
            pygame.draw.line(
                overlay, (*accent, fade(spark_alpha)), start, end,
                max(1, round(radius)),
            )
            pygame.draw.circle(
                overlay, (*accent, fade(spark_alpha)),
                (round(end[0]), round(end[1])), max(1, round(radius)),
            )
    screen.blit(overlay, (center[0] - reach, center[1] - reach))

    label.set_alpha(alpha)
    outline.set_alpha(alpha)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        screen.blit(outline, (left + dx, top + dy))
    screen.blit(label, (left, top))
