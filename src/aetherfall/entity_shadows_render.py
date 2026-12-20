"""pygame drawing for dynamic soft entity shadows.

Kept out of ``sprites.py`` so the shadow layer is one small,
self-contained hook in ``main.draw``, like ``light_shafts_render``.
The caller resolves the shadow in ``core/entity_shadows.py`` from
visible light sources and draws it immediately before the entity
sprite (under the entity, its markers, telegraphs, and floaters),
replacing the classic fixed drop shadow for that fighter.

The shadow is a rotated ellipse along the light direction,
feathered by layering three ellipses (wide/faint outside,
narrow/darker inside) so it melts into the floor instead of
ending in the hard edge of the classic shadow. It is pure black
at the capped alpha from the resolver — luminance only, so the
colorblind palette reads identically and identity never depends
on it. Shapes mode and high-contrast draw nothing here; those
paths keep the classic shadow (or none, in shapes) exactly.
"""

from __future__ import annotations

import math

import pygame

from aetherfall.core.palette import PALETTE_HIGH_CONTRAST

# Renderer mode string (sprites.RENDERER_SPRITES); spelled out so
# this module never imports sprites.py (which main imports beside
# it) and the two cannot cycle.
_SPRITES_MODE = "sprites"

# Feather layers: (radius scale, alpha fraction of the resolved
# peak). Overlapping alpha compositing makes the centre land near
# the resolved alpha while the rim fades in two soft steps.
_LAYERS = ((1.18, 0.35), (1.0, 0.55), (0.78, 0.75))
_SEGMENTS = 24
# Ground anchor below the tile centre, in tiles: where feet meet
# the floor, matching the classic shadow's placement.
_GROUND_DROP = 0.33


def _ellipse_points(center, length, width, angle):
    """Rotated-ellipse polygon points (pygame ellipses are
    axis-aligned, and a shadow must stretch along its light)."""
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    points = []
    for index in range(_SEGMENTS):
        theta = index / _SEGMENTS * 6.283185307
        along = length * math.cos(theta)
        across = width * math.sin(theta)
        points.append((
            center[0] + along * cos_a - across * sin_a,
            center[1] + along * sin_a + across * cos_a,
        ))
    return points


def draw_entity_shadow(
    screen: pygame.Surface,
    position: tuple[int, int],
    shadow,
    *,
    tile: int,
    mode: str,
    palette: str = "default",
    offset: tuple[int, int] = (0, 0),
    alpha: int = 255,
    scale: float = 1.0,
) -> None:
    """One feathered dynamic shadow under an entity.

    ``position`` is the entity's logical tile and ``offset`` its
    tile-slide in pixels, so the shadow travels with a gliding
    fighter exactly like the classic shadow; ``alpha``/``scale``
    carry the spawn-in reveal and boss-intro pulse so the shadow
    fades/grows with its owner. No-op in shapes mode and
    high-contrast, so those paths stay pixel-identical.
    """
    if mode != _SPRITES_MODE or palette == PALETTE_HIGH_CONTRAST:
        return
    if shadow is None or alpha <= 0 or scale <= 0:
        return
    peak = round(shadow.alpha * max(0, min(255, alpha)) / 255)
    if peak <= 0:
        return
    center = (
        (position[0] + 0.5) * tile + offset[0] + shadow.offset[0] * tile * scale,
        (position[1] + 0.5 + _GROUND_DROP) * tile
        + offset[1]
        + shadow.offset[1] * tile * scale,
    )
    length = shadow.length * tile * scale
    width = shadow.width * tile * scale
    # One small SRCALPHA canvas per shadow, like the classic
    # drop shadow; sized to the feathered outer layer.
    reach = max(length, width) * _LAYERS[0][0]
    span = max(2, math.ceil(reach * 2) + 2)
    canvas = pygame.Surface((span, span), pygame.SRCALPHA)
    local = (span / 2, span / 2)
    for radius_scale, alpha_fraction in _LAYERS:
        layer_alpha = round(peak * alpha_fraction)
        if layer_alpha <= 0:
            continue
        pygame.draw.polygon(
            canvas,
            (0, 0, 0, layer_alpha),
            _ellipse_points(
                local, length * radius_scale, width * radius_scale,
                shadow.angle,
            ),
        )
    screen.blit(canvas, (round(center[0] - span / 2), round(center[1] - span / 2)))
