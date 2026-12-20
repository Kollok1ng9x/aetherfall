"""Telegraph overlay drawing: aim markers above lighting and glow.

The caller (``main.draw``) invokes :func:`draw_telegraphs` after
tiles, vignette, glow, entities, particles, and floaters, so no
lighting pass can dim or wash out a threat marker. Readability is
by shape and pattern first, color second:

- a **dashed** trajectory line (marching toward the hero) over a
  dark underlay, so it survives bright floors and item glow;
- **corner brackets** on the aiming enemy and on the hero;
- **diagonal hatching** on the hero's tile — the danger zone;
- a ``!`` on a dark backing plate plus **countdown pips** (one
  filled diamond per turn until the shot lands).

The aim color comes from the active palette (vermillion in the
colorblind palette); every shape above reads in grayscale. Both
renderers (sprites and shapes fallback) draw the identical overlay.
Reduced motion steadies the pulse and freezes the dash march; the
marker itself is always fully present. Presentation only — nothing
here touches rules, saves, or seeds.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import PALETTE_DEFAULT, semantic_color
from aetherfall.core.telegraph import (
    corner_brackets,
    countdown_pips,
    dash_segments,
    hatch_segments,
    pip_centers,
    pulse_strength,
)

# Near-black backing: contrast against lit floors, glow, and the
# brightest biome tint, in either palette.
BACKING = (10, 10, 16)
WHITE = (255, 255, 255)


def _scaled(color: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, round(channel * factor))) for channel in color)  # type: ignore[return-value]


def _center(position: tuple[int, int], tile: int) -> tuple[int, int]:
    return (position[0] * tile + tile // 2, position[1] * tile + tile // 2)


def _draw_brackets(
    board: pygame.Surface,
    position: tuple[int, int],
    tile: int,
    color: tuple[int, int, int],
) -> None:
    origin_x, origin_y = position[0] * tile, position[1] * tile
    for (x1, y1), (x2, y2) in corner_brackets(tile):
        # Dark underlay first, then the aim color: the bracket reads
        # over bright and dark tiles alike.
        pygame.draw.line(
            board, BACKING,
            (origin_x + x1, origin_y + y1), (origin_x + x2, origin_y + y2), 4,
        )
        pygame.draw.line(
            board, color,
            (origin_x + x1, origin_y + y1), (origin_x + x2, origin_y + y2), 2,
        )


def _draw_hero_danger_zone(
    board: pygame.Surface,
    hero: tuple[int, int],
    tile: int,
    color: tuple[int, int, int],
    strength: float,
) -> None:
    """Hatched, bracketed hero tile: the tile the shot will hit."""
    overlay = pygame.Surface((tile, tile), pygame.SRCALPHA)
    hatch_alpha = round(150 * strength)
    for (x1, y1), (x2, y2) in hatch_segments(tile):
        pygame.draw.line(overlay, (*BACKING, hatch_alpha), (x1, y1), (x2, y2), 3)
        pygame.draw.line(overlay, (*color, hatch_alpha), (x1, y1), (x2, y2), 1)
    board.blit(overlay, (hero[0] * tile, hero[1] * tile))
    _draw_brackets(board, hero, tile, color)


def _draw_marker(
    board: pygame.Surface,
    enemy: tuple[int, int],
    tile: int,
    font: pygame.font.Font,
    color: tuple[int, int, int],
    turns_until_shot: int,
) -> None:
    """``!`` on a backing plate with countdown pips above the enemy."""
    center_x, center_y = _center(enemy, tile)
    marker = font.render("!", True, WHITE)
    plate = pygame.Rect(
        center_x - marker.get_width() // 2 - 3,
        center_y - tile - 2,
        marker.get_width() + 6,
        marker.get_height() + 2,
    )
    pygame.draw.rect(board, BACKING, plate, border_radius=3)
    pygame.draw.rect(board, color, plate, width=1, border_radius=3)
    board.blit(marker, (plate.x + 3, plate.y + 1))
    # Countdown pips: filled diamonds, one per turn until the shot.
    pip_y = plate.y - 6
    for pip_x, pip_cy in pip_centers(
        center_x, pip_y, countdown_pips(turns_until_shot)
    ):
        diamond = [
            (pip_x, pip_cy - 4), (pip_x + 4, pip_cy),
            (pip_x, pip_cy + 4), (pip_x - 4, pip_cy),
        ]
        pygame.draw.polygon(board, BACKING, diamond)
        inner = [
            (pip_x, pip_cy - 3), (pip_x + 3, pip_cy),
            (pip_x, pip_cy + 3), (pip_x - 3, pip_cy),
        ]
        pygame.draw.polygon(board, color, inner)


def draw_telegraphs(
    board: pygame.Surface,
    aiming: list[tuple[int, int]],
    hero: tuple[int, int],
    font: pygame.font.Font,
    *,
    tile: int,
    palette: str = PALETTE_DEFAULT,
    now_ms: int = 0,
    reduced_motion: bool = False,
    turns_until_shot: int = 1,
) -> None:
    """Draw every held-aim telegraph. ``aiming`` holds the tile
    positions of visible enemies currently aiming at the hero.

    Identical in both renderers and both palettes (only the aim
    color changes). No aiming enemies draws nothing at all.
    """
    if not aiming:
        return
    strength = pulse_strength(now_ms, reduced_motion=reduced_motion)
    aim = semantic_color(palette, "aim")
    # Pulse modulates brightness only, between ~0.85x and ~1.15x of
    # the palette color; shapes never blink out.
    color = _scaled(aim, 0.7 + 0.45 * strength)
    hero_center = _center(hero, tile)
    _draw_hero_danger_zone(board, hero, tile, color, strength)
    for enemy in aiming:
        start = _center(enemy, tile)
        # Dark underlay, then marching dashes toward the hero.
        pygame.draw.line(board, BACKING, start, hero_center, 4)
        for seg_start, seg_end in dash_segments(
            start, hero_center, now_ms, reduced_motion=reduced_motion
        ):
            pygame.draw.line(board, color, seg_start, seg_end, 2)
        _draw_brackets(board, enemy, tile, color)
        # Marker plate/pips stay at full palette strength;
        # only line/brackets/hatch breathe with the pulse.
        _draw_marker(board, enemy, tile, font, aim, turns_until_shot)


def draw_explosion_telegraphs(
    board: pygame.Surface,
    primed: list[tuple[tuple[int, int], int, int]],
    visible: set[tuple[int, int]],
    font: pygame.font.Font,
    *,
    tile: int,
    palette: str = PALETTE_DEFAULT,
    now_ms: int = 0,
    reduced_motion: bool = False,
) -> None:
    """Draw primed explosive-affix corpses and their blast tiles.

    ``primed`` holds ``(corpse tile, blast radius, fuse turns)`` for
    visible corpses. Every blast tile the hero can see is hatched
    (the danger zone, by pattern), the corpse tile gets corner
    brackets, and a ``!`` plate with one countdown pip per fuse turn
    sits above it — the same shape language as the aim telegraph,
    identical in both renderers and palettes. Presentation only.
    """
    if not primed:
        return
    strength = pulse_strength(now_ms, reduced_motion=reduced_motion)
    aim = semantic_color(palette, "aim")
    color = _scaled(aim, 0.7 + 0.45 * strength)
    for position, radius, fuse in primed:
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                blast_tile = (position[0] + dx, position[1] + dy)
                if blast_tile in visible:
                    _draw_hero_danger_zone(
                        board, blast_tile, tile, color, strength
                    )
        _draw_brackets(board, position, tile, color)
        _draw_marker(board, position, tile, font, aim, fuse)
