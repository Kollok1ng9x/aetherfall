"""pygame drawing for death-dissolve biome motes + tier ring.

The dissolving silhouette and species chunks live in
``sprites.draw_death_dissolve``; this module paints the enemy-only
layer resolved by ``core/death_dissolve.py`` on top of it: biome
motes (ash/spore/ember/frost/aether) drifting up and fading, plus
the expanding elite ring / boss double ring. ``main.draw`` calls
it right after the silhouette, still below floaters, telegraphs,
and markers, so it can never hide a warning. States arrive
already filtered to visible tiles and scaled by effects intensity
/ reduced motion upstream; intensity 0 resolves to no motes and
no ring, so nothing here needs its own gate.

The shapes fallback and the high-contrast palette skip motes and
keep a simple fading outline instead — ellipse for a normal
enemy, diamond for an elite, double ellipse for a boss — so the
tier reads by shape with no blur or color-only cue. Mote shape
also varies by biome kind (ember/aether diamonds, frost sparkle
cross, ash/spore dots), never color alone.
"""

from __future__ import annotations

import pygame

from aetherfall.core.death_dissolve import biome_mote_profile
from aetherfall.core.palette import (
    PALETTE_HIGH_CONTRAST,
    fighter_color,
    normalize_palette,
    semantic_color,
)
from aetherfall.sprites import RENDERER_SPRITES


def _flat_outline(screen, state, center, tile, palette) -> None:
    """Shapes/high-contrast: fading tier outline, no motes."""
    if state.alpha <= 0:
        return
    if state.is_boss:
        color = semantic_color(palette, "boss")
    elif state.is_elite:
        color = semantic_color(palette, "elite")
    else:
        color = fighter_color(
            palette, key=state.key, default_color=state.color,
            is_hero=state.is_hero,
        )
    rgba = (*color, state.alpha)
    overlay = pygame.Surface((tile * 2, tile * 2), pygame.SRCALPHA)
    cx = cy = tile
    rx, ry = tile * 0.42, tile * 0.46
    if state.is_elite and not state.is_boss:
        pygame.draw.polygon(
            overlay, rgba,
            [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)],
            2,
        )
    else:
        rect = pygame.Rect(cx - rx, cy - ry, rx * 2, ry * 2)
        pygame.draw.ellipse(overlay, rgba, rect, 2)
        if state.is_boss:
            inner = rect.inflate(-tile * 0.35, -tile * 0.35)
            pygame.draw.ellipse(overlay, rgba, inner, 2)
    screen.blit(overlay, (center[0] - tile, center[1] - tile))


def _draw_mote(overlay, x, y, mote, color) -> None:
    rgba = (*color, mote.alpha)
    size = mote.size
    if mote.kind in ("ember", "aether"):
        pygame.draw.polygon(
            overlay, rgba,
            [(x, y - size), (x + size, y), (x, y + size), (x - size, y)],
        )
    elif mote.kind == "frost":
        pygame.draw.line(overlay, rgba, (x - size, y), (x + size, y), 1)
        pygame.draw.line(overlay, rgba, (x, y - size), (x, y + size), 1)
    else:  # ash / spore dots
        pygame.draw.circle(overlay, rgba, (x, y), max(1, size - 1))


def draw_death_dissolve_motes(
    screen: pygame.Surface,
    state,
    *,
    tile: int,
    mode: str,
    palette: str = "default",
) -> None:
    """Biome motes + elite/boss ring for one resolved dissolve."""
    if state.is_hero:
        return
    center = (
        state.position[0] * tile + tile // 2,
        state.position[1] * tile + tile // 2,
    )
    flat = (
        mode != RENDERER_SPRITES
        or normalize_palette(palette) == PALETTE_HIGH_CONTRAST
    )
    if flat:
        _flat_outline(screen, state, center, tile, palette)
        return
    if not state.motes and state.ring is None:
        return
    # 3-tile overlay: motes rise past the tile top, rings expand
    # past its edges; the blit clips at the board naturally.
    span = tile * 3
    overlay = pygame.Surface((span, span), pygame.SRCALPHA)
    cx = cy = span // 2
    if state.ring is not None:
        radius_fraction, alpha, width = state.ring
        color = semantic_color(
            palette, "boss" if state.is_boss else "elite"
        )
        radii = [radius_fraction * tile]
        if state.is_boss:
            radii.append(radii[0] * 0.72)
        for radius in radii:
            rect = pygame.Rect(
                cx - radius, cy - radius * 0.82,
                radius * 2, radius * 1.64,
            )
            pygame.draw.ellipse(
                overlay, (*color, alpha), rect, width
            )
    _kind, colors = biome_mote_profile(state.biome_key)
    for mote in state.motes:
        _draw_mote(
            overlay, cx + mote.dx, cy + mote.dy, mote,
            colors[mote.color_index % len(colors)],
        )
    screen.blit(overlay, (center[0] - span // 2, center[1] - span // 2))
