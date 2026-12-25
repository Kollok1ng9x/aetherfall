"""Screen-effects renderer: chromatic ghost, damage arc, heal glow.

Drawn over the board area only (never the HUD), after the board
is blitted so screen shake cannot move the edge cues, and before
menus/overlays so those stay clean. Math lives in
``core/screen_effects.py``; this module only strokes/blits what
it resolves.

* Chromatic flash: red- and cyan-channel copies of the board
  ghosted a few px apart at low alpha — the classic channel
  split, decaying in ~220ms. Sprites renderer only, never
  high-contrast (readability palettes stay exact), and only
  while the F8 option + intensity + motion settings allow it
  (the core resolver already gated those).
* Damage arc: thick stroked arc on the attacker's board edge
  with a dark underlay and pale hairline, aim-palette colored —
  shape/position carry the direction, color only reinforces.
  Both renderers, all palettes.
* Heal glow: soft edge bands in the heal green (sky blue in
  the colorblind palette, where green/red must not be the only
  signal — the expanding ring + ``+N`` floater pair with it)
  plus the ring around the hero. Both renderers.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.screen_effects import (
    ChromaticState,
    DamageArcState,
    HealGlowState,
)

_BACKING = (10, 10, 16)
_HEAL_GREEN = (96, 220, 140)
_HEAL_COLORBLIND = (86, 180, 233)  # Okabe-Ito sky blue
_HEAL_HIGH_CONTRAST = (0, 255, 128)


def _heal_color(palette: str) -> tuple[int, int, int]:
    if palette == PALETTE_COLORBLIND:
        return _HEAL_COLORBLIND
    if palette == PALETTE_HIGH_CONTRAST:
        return _HEAL_HIGH_CONTRAST
    return _HEAL_GREEN


def apply_chromatic_flash(
    screen: pygame.Surface,
    board_size_px: tuple[int, int],
    state: ChromaticState | None,
    *,
    mode: str = "sprites",
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Ghost red/cyan channel copies of the board, offset apart.

    Board region only; the HUD below is never split. Two board
    copies per frame for the ~220ms life of the flash — the
    caller resolves ``state`` to ``None`` whenever the option,
    intensity, or reduced motion forbids it.
    """
    if state is None or mode != "sprites":
        return
    if palette == PALETTE_HIGH_CONTRAST:
        return
    width, height = board_size_px
    if width <= 0 or height <= 0:
        return
    board = screen.subsurface((0, 0, width, height)).copy()
    offset = max(1, round(state.offset_px))
    for channel, dx in (((255, 0, 0), offset), ((0, 255, 255), -offset)):
        ghost = board.copy()
        ghost.fill(channel, special_flags=pygame.BLEND_MULT)
        ghost.set_alpha(state.alpha)
        screen.blit(ghost, (dx, 0), area=(0, 0, width, height))


def draw_damage_arcs(
    screen: pygame.Surface,
    arcs: tuple[DamageArcState, ...],
    *,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Stroke each board-edge arc: underlay, aim color, hairline."""
    if not arcs:
        return
    color = semantic_color(palette, "aim")
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    for arc in arcs:
        points = [(round(x), round(y)) for x, y in arc.points]
        thickness = max(2, round(arc.thickness_px))
        pygame.draw.lines(
            overlay, (*_BACKING, arc.alpha), False, points, thickness + 4
        )
        pygame.draw.lines(
            overlay, (*color, arc.alpha), False, points, thickness
        )
        pygame.draw.lines(
            overlay,
            (255, 255, 255, round(arc.alpha * 0.55)),
            False,
            points,
            max(1, thickness // 3),
        )
        # End caps: filled dots so the arc's extent reads even
        # where it crosses a bright tile.
        for point in (points[0], points[len(points) // 2], points[-1]):
            pygame.draw.circle(
                overlay, (*color, arc.alpha), point, thickness // 2 + 1
            )
    screen.blit(overlay, (0, 0))


def draw_heal_glow(
    screen: pygame.Surface,
    board_size_px: tuple[int, int],
    hero_center_px: tuple[int, int],
    state: HealGlowState | None,
    *,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Soft edge glow + expanding ring around the hero."""
    if state is None:
        return
    width, height = board_size_px
    if width <= 0 or height <= 0:
        return
    color = _heal_color(palette)
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    if state.edge_alpha > 0:
        band = 8
        depth = 72
        step = 0
        while step < depth:
            fraction = 1.0 - step / depth
            alpha = round(state.edge_alpha * fraction * fraction)
            if alpha > 0:
                tint = (*color, alpha)
                pygame.draw.rect(overlay, tint, (0, step, width, band))
                pygame.draw.rect(
                    overlay, tint, (0, height - step - band, width, band)
                )
                pygame.draw.rect(overlay, tint, (step, 0, band, height))
                pygame.draw.rect(
                    overlay, tint, (width - step - band, 0, band, height)
                )
            step += band
    if state.ring_alpha > 0:
        radius = max(4, round(state.ring_radius_px))
        pygame.draw.circle(
            overlay,
            (*_BACKING, round(state.ring_alpha * 0.7)),
            hero_center_px,
            radius,
            5,
        )
        pygame.draw.circle(
            overlay, (*color, state.ring_alpha), hero_center_px, radius, 3
        )
        # Four sparkle ticks on the ring (N/E/S/W): shape cue
        # that pairs with the +N floater beyond color.
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            inner = (
                hero_center_px[0] + dx * (radius - 3),
                hero_center_px[1] + dy * (radius - 3),
            )
            outer = (
                hero_center_px[0] + dx * (radius + 5),
                hero_center_px[1] + dy * (radius + 5),
            )
            pygame.draw.line(
                overlay, (255, 255, 255, state.ring_alpha), inner, outer, 2
            )
    screen.blit(overlay, (0, 0))
