"""pygame drawing for soft bloom halos (``core/bloom.py``).

Kept out of ``sprites.py`` so the bloom layer is one small,
self-contained hook in ``main.draw``, like ``light_shafts_render``.
Sprites renderer only: the shapes fallback stays flat and
high-contrast stays unlit, exactly as with torch lighting.

Perf shape (the point of the design): each halo is a pre-rendered
radial-gradient sprite, cached by (radius, color, alpha bucket)
and blitted additively — no full-screen overlay, no blur pass,
and no allocation in steady state. Alpha is bucketed to steps of
4 so the gentle pulse reuses a handful of sprites per source
instead of minting one per frame; the cache clears wholesale at
a fixed cap rather than growing without bound. The caller draws
bloom over tiles/vignette/atmosphere but below torches, entities,
telegraphs, and markers, and only for visible sources, so halos
never obscure or reveal anything.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import PALETTE_HIGH_CONTRAST
from aetherfall.sprites import RENDERER_SPRITES

# Alpha bucket width: pulse steps smaller than this reuse the
# same cached sprite (invisible at these alphas, big cache win).
_ALPHA_BUCKET = 4
# Wholesale-clear cap; a floor needs at most a few dozen sprites
# (kinds x colors x buckets), so this only bounds pathological
# color churn from hand-edited data files.
_MAX_CACHED_SPRITES = 192

_SPRITES: dict[tuple, pygame.Surface] = {}


def bloom_cache_size() -> int:
    """Cached halo sprites currently held (tests/perf checks)."""
    return len(_SPRITES)


def clear_bloom_cache() -> None:
    """Drop every cached halo sprite (tests; palette swaps)."""
    _SPRITES.clear()


def _halo_sprite(
    radius_px: int, color: tuple[int, int, int], alpha: int
) -> pygame.Surface:
    """Cached additive radial gradient: bright core, soft edge.

    Falloff is quadratic in the remaining radius with a small
    hot core, baked into RGB on black for ``BLEND_ADD`` — the
    halo lifts the floor like spilled light instead of painting
    a translucent disc over it.
    """
    bucket = max(_ALPHA_BUCKET, round(alpha / _ALPHA_BUCKET) * _ALPHA_BUCKET)
    key = (radius_px, color, bucket)
    sprite = _SPRITES.get(key)
    if sprite is not None:
        return sprite
    size = radius_px * 2 + 1
    sprite = pygame.Surface((size, size))
    sprite.fill((0, 0, 0))
    # Concentric rings, outermost first; step 2px is invisible at
    # these alphas and halves the one-time bake cost.
    for ring in range(radius_px, 0, -2):
        fraction = ring / radius_px
        falloff = (1.0 - fraction) ** 2
        # Hot core: the inner fifth keeps a little extra lift so
        # the source itself reads as the bright point.
        if fraction < 0.2:
            falloff += 0.35 * (1.0 - fraction / 0.2)
        strength = bucket * falloff / 255.0
        if strength <= 0:
            continue
        baked = tuple(
            max(0, min(255, round(channel * strength)))
            for channel in color
        )
        if baked == (0, 0, 0):
            continue
        pygame.draw.circle(
            sprite, baked, (radius_px, radius_px), ring
        )
    if len(_SPRITES) >= _MAX_CACHED_SPRITES:
        _SPRITES.clear()
    _SPRITES[key] = sprite
    return sprite


def draw_bloom(
    screen: pygame.Surface,
    halos,
    *,
    tile: int,
    mode: str,
    palette: str,
) -> None:
    """Additive soft halos from ``core.bloom.resolve_bloom``.

    Already resolved/filtered by the caller (visible sources,
    intensity applied). No-op in shapes mode and high-contrast,
    so those paths stay pixel-identical.
    """
    if mode != RENDERER_SPRITES or palette == PALETTE_HIGH_CONTRAST:
        return
    for halo in halos:
        radius_px = max(6, round(halo.radius * tile))
        sprite = _halo_sprite(radius_px, halo.color, halo.alpha)
        center_x = round(halo.x * tile)
        center_y = round(halo.y * tile)
        screen.blit(
            sprite,
            (center_x - radius_px, center_y - radius_px),
            special_flags=pygame.BLEND_ADD,
        )
