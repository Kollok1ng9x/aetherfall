"""pygame drawing for volumetric light shafts and wall grates.

Kept out of ``sprites.py`` so the shaft layer is one small,
self-contained hook in ``main.draw``, like ``ambient_render``.
Sprites renderer only: the shapes fallback stays flat (no beams,
no grates), exactly as it stays ungraded/unlit. The caller draws
shafts over tiles/vignette/ambient particles but below torches,
entities, telegraphs, and markers, and only for visible sources
with torch lighting on, so beams never obscure or reveal anything.

Beams are additive: the soft outer cone, a narrower brighter
core, and the dust motes inside are baked into a black overlay
(color scaled by the capped alpha from ``core.light_shafts``) and
blitted with ``BLEND_ADD``, so they lift the floor like real
light instead of painting over it. Colors are pale and
luminance-led — warm for torches, cool for grates — and identity
is carried by source shape/angle, never color alone, so the
colorblind palette reads the same; high-contrast draws nothing.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST
from aetherfall.sprites import RENDERER_SPRITES, dim

# (torch, grate) beam colors per palette. Pale tints only: at the
# capped additive alpha they warm/cool the floor without shifting
# entity or marker hues, which draw above the beams regardless.
_BEAM_COLORS = {
    PALETTE_COLORBLIND: ((255, 224, 130), (150, 225, 255)),
}
_DEFAULT_BEAM_COLORS = ((255, 196, 110), (165, 210, 255))


def beam_colors(palette: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """(torch, grate) beam colors for ``palette``."""
    return _BEAM_COLORS.get(palette, _DEFAULT_BEAM_COLORS)


def _scaled(color: tuple[int, int, int], alpha: int) -> tuple[int, int, int]:
    """``color`` baked at additive strength ``alpha`` (0..255)."""
    return tuple(round(channel * alpha / 255) for channel in color)  # type: ignore[return-value]


_BEAM_SLICES = 6


def _draw_beam(overlay, polygon, color, alpha: int, tile: int) -> None:
    """One beam quad in slices, alpha fading toward the far end.

    ``polygon`` corners are (origin-left, origin-right, end-right,
    end-left) in tile coordinates (see ``core.light_shafts``).
    """
    origin_left, origin_right, end_right, end_left = polygon
    for index in range(_BEAM_SLICES):
        start = index / _BEAM_SLICES
        stop = (index + 1) / _BEAM_SLICES
        # Brightest at the source, ~25% at the far end.
        fade = 1.0 - 0.75 * (start + stop) / 2.0
        slice_alpha = round(alpha * fade)
        if slice_alpha <= 0:
            continue

        def edge(left, right, fraction):
            return (
                round((left[0] + (right[0] - left[0]) * fraction) * tile),
                round((left[1] + (right[1] - left[1]) * fraction) * tile),
            )

        pygame.draw.polygon(
            overlay,
            _scaled(color, slice_alpha),
            [
                edge(origin_left, end_left, start),
                edge(origin_right, end_right, start),
                edge(origin_right, end_right, stop),
                edge(origin_left, end_left, stop),
            ],
        )


def draw_light_shafts(
    screen: pygame.Surface,
    shafts,
    *,
    tile: int,
    mode: str,
    palette: str,
) -> None:
    """Additive soft beams + in-beam dust motes from ``core.light_shafts``.

    Already resolved/filtered by the caller (visible sources,
    lighting on, intensity applied). No-op in shapes mode and
    high-contrast, so those paths stay pixel-identical.
    """
    if mode != RENDERER_SPRITES or palette == PALETTE_HIGH_CONTRAST:
        return
    shafts = tuple(shafts)
    if not shafts:
        return
    torch_color, grate_color = beam_colors(palette)
    overlay = pygame.Surface(screen.get_size())
    overlay.fill((0, 0, 0))
    for shaft in shafts:
        color = torch_color if shaft.kind == "torch" else grate_color
        # Feathered cone: outer quad faint, core quad stronger,
        # each drawn in longitudinal slices fading toward the far
        # end so the beam melts into the floor instead of ending
        # in a hard edge. Slices/layers sum additively but stay
        # under the alpha cap the resolver already enforced.
        _draw_beam(overlay, shaft.polygon, color, shaft.alpha // 2, tile)
        _draw_beam(overlay, shaft.core_polygon, color, shaft.alpha, tile)
        for mote in shaft.motes:
            pygame.draw.circle(
                overlay,
                _scaled(color, mote.alpha),
                (round(mote.x * tile), round(mote.y * tile)),
                mote.radius,
            )
    screen.blit(overlay, (0, 0), special_flags=pygame.BLEND_ADD)


def draw_grate(
    screen: pygame.Surface,
    position: tuple[int, int],
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = "default",
) -> None:
    """Decorative slatted wall vent high on a wall front face.

    Decoration only (placement in ``core.light_shafts``): drawn on
    explored tiles, dimmed from memory like torches/doors; its
    light shaft is drawn by the caller only while visible.
    Shapes mode draws nothing — the fallback stays flat and its
    glyphs keep their exact meanings.
    """
    if mode != RENDERER_SPRITES:
        return
    left, top = position[0] * tile, position[1] * tile
    # Cool steel frame, dark slats: shape (three horizontal bars
    # in a frame) carries identity, not color.
    frame = (150, 175, 195) if palette != PALETTE_HIGH_CONTRAST else (230, 230, 230)
    slat = (35, 45, 58) if palette != PALETTE_HIGH_CONTRAST else (20, 20, 20)
    if dimmed:
        frame, slat = dim(frame), dim(slat)
    rect = pygame.Rect(left + tile // 2 - 6, top + 3, 12, 9)
    pygame.draw.rect(screen, frame, rect, 1)
    for row in range(3):
        y = rect.top + 2 + row * 3
        pygame.draw.line(
            screen, slat, (rect.left + 1, y), (rect.right - 2, y), 1
        )
