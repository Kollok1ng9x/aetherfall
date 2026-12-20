"""pygame drawing for torch smoke wisps.

Kept out of ``sprites.py`` so the smoke layer is one small,
self-contained hook in ``main.draw``, like ``light_shafts_render``.
Sprites renderer only: the shapes fallback stays flat (no smoke),
exactly as it stays unlit. The caller draws wisps over tiles/
vignette/ambient particles/light shafts but below torches,
entities, telegraphs, and markers, and only for visible torches
with torch lighting on, so smoke never obscures or reveals
anything.

Each puff is a soft layered ellipse (wide, short, feathered
edge) in a neutral warm gray: identity is carried by the rise
and curl from the flame, never by colour, so the colorblind
palette reads the same; high-contrast draws nothing.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST
from aetherfall.sprites import RENDERER_SPRITES

# Neutral grays only (channels within a few points of each
# other): smoke lifts/dulls the wall behind it without shifting
# entity or marker hues, which draw above it regardless. The
# colorblind tint is a touch cooler and lighter so the plume
# keeps the same luminance step against its warmer walls.
_SMOKE_COLORS = {
    PALETTE_COLORBLIND: (206, 208, 214),
}
_DEFAULT_SMOKE_COLOR = (198, 192, 186)

# Feathered puff: (radius fraction, alpha fraction) layers,
# widest/faintest first. Fractions of the capped per-puff alpha
# from ``core.torch_smoke``, so even composited layers stay a
# faint haze rather than a solid blob over the wall.
_PUFF_LAYERS = ((1.0, 0.30), (0.72, 0.40), (0.45, 0.50))


def smoke_color(palette: str) -> tuple[int, int, int]:
    """Smoke gray for ``palette`` (neutral in every palette)."""
    return _SMOKE_COLORS.get(palette, _DEFAULT_SMOKE_COLOR)


def draw_torch_smoke(
    screen: pygame.Surface,
    wisps,
    *,
    tile: int,
    mode: str,
    palette: str,
) -> None:
    """Soft drifting puffs from ``core.torch_smoke``.

    Already resolved/filtered by the caller (visible torches,
    lighting on, intensity applied). No-op in shapes mode and
    high-contrast, so those paths stay pixel-identical.
    """
    if mode != RENDERER_SPRITES or palette == PALETTE_HIGH_CONTRAST:
        return
    color = smoke_color(palette)
    for wisp in wisps:
        if wisp.alpha <= 0:
            continue
        radius = max(2, round(wisp.radius_tiles * tile))
        # Wider than tall, like a puff spreading as it cools.
        width, height = radius * 2 + 1, max(3, round(radius * 1.5)) + 1
        puff = pygame.Surface((width, height), pygame.SRCALPHA)
        for radius_fraction, alpha_fraction in _PUFF_LAYERS:
            layer_w = max(1, round(width * radius_fraction))
            layer_h = max(1, round(height * radius_fraction))
            pygame.draw.ellipse(
                puff,
                (*color, round(wisp.alpha * alpha_fraction)),
                pygame.Rect(
                    (width - layer_w) // 2,
                    (height - layer_h) // 2,
                    layer_w,
                    layer_h,
                ),
            )
        screen.blit(
            puff,
            (
                round(wisp.x * tile) - width // 2,
                round(wisp.y * tile) - height // 2,
            ),
        )
