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

from aetherfall.core.palette import (
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    semantic_color,
)
from aetherfall.core.telegraph import (
    TelegraphStyle,
    corner_brackets,
    countdown_pips,
    dash_segments,
    hatch_segments,
    pip_centers,
    styled_strength,
    telegraph_style,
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
    style: TelegraphStyle,
) -> None:
    origin_x, origin_y = position[0] * tile, position[1] * tile
    for (x1, y1), (x2, y2) in corner_brackets(tile):
        # Dark underlay first, then the aim color: the bracket reads
        # over bright and dark tiles alike.
        pygame.draw.line(
            board, BACKING,
            (origin_x + x1, origin_y + y1), (origin_x + x2, origin_y + y2),
            style.backing_width,
        )
        pygame.draw.line(
            board, color,
            (origin_x + x1, origin_y + y1), (origin_x + x2, origin_y + y2),
            style.bracket_width,
        )


def _draw_hero_danger_zone(
    board: pygame.Surface,
    hero: tuple[int, int],
    tile: int,
    color: tuple[int, int, int],
    strength: float,
    style: TelegraphStyle,
) -> None:
    """Hatched, bracketed hero tile: the tile the shot will hit."""
    overlay = pygame.Surface((tile, tile), pygame.SRCALPHA)
    # High contrast floors strength at 1.0 (see telegraph_style),
    # so its hatch stays near-opaque instead of pulsing away.
    hatch_alpha = round(style.hatch_alpha * strength)
    for (x1, y1), (x2, y2) in hatch_segments(tile):
        pygame.draw.line(
            overlay, (*BACKING, hatch_alpha), (x1, y1), (x2, y2),
            style.bracket_width + 1,
        )
        pygame.draw.line(
            overlay, (*color, hatch_alpha), (x1, y1), (x2, y2),
            style.bracket_width - 1,
        )
    board.blit(overlay, (hero[0] * tile, hero[1] * tile))
    _draw_brackets(board, hero, tile, color, style)


def _draw_marker(
    board: pygame.Surface,
    enemy: tuple[int, int],
    tile: int,
    font: pygame.font.Font,
    color: tuple[int, int, int],
    turns_until_shot: int,
    style: TelegraphStyle,
) -> None:
    """``!`` on a backing plate with countdown pips by the enemy.

    The plate sits above the enemy, flipping below it on the top
    row so the marker and pips never clip off the board.
    """
    center_x, center_y = _center(enemy, tile)
    marker = font.render("!", True, WHITE)
    plate_height = marker.get_height() + 2
    plate_y = center_y - tile - 2
    pip_y = plate_y - 6
    if pip_y - 4 < 0:
        plate_y = center_y + tile // 2 + 2
        pip_y = plate_y + plate_height + 6
    plate = pygame.Rect(
        center_x - marker.get_width() // 2 - 3,
        plate_y,
        marker.get_width() + 6,
        plate_height,
    )
    pygame.draw.rect(board, BACKING, plate, border_radius=3)
    pygame.draw.rect(
        board, color, plate, width=style.marker_border, border_radius=3
    )
    board.blit(marker, (plate.x + 3, plate.y + 1))
    # Countdown pips: filled diamonds, one per turn until the shot.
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
    style = telegraph_style(
        high_contrast=palette == PALETTE_HIGH_CONTRAST
    )
    strength = styled_strength(
        now_ms, style, reduced_motion=reduced_motion
    )
    aim = semantic_color(palette, "aim")
    # Pulse modulates brightness only, between ~0.85x and ~1.15x of
    # the palette color; shapes never blink out. High contrast
    # floors the pulse at full strength (see telegraph_style).
    color = _scaled(aim, 0.7 + 0.45 * strength)
    hero_center = _center(hero, tile)
    _draw_hero_danger_zone(board, hero, tile, color, strength, style)
    for enemy in aiming:
        start = _center(enemy, tile)
        # Dark underlay, then marching dashes toward the hero.
        pygame.draw.line(
            board, BACKING, start, hero_center, style.backing_width
        )
        for seg_start, seg_end in dash_segments(
            start, hero_center, now_ms, reduced_motion=reduced_motion
        ):
            pygame.draw.line(
                board, color, seg_start, seg_end, style.dash_width
            )
        _draw_brackets(board, enemy, tile, color, style)
        # Marker plate/pips stay at full palette strength;
        # only line/brackets/hatch breathe with the pulse.
        _draw_marker(
            board, enemy, tile, font, aim, turns_until_shot, style
        )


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
    style = telegraph_style(
        high_contrast=palette == PALETTE_HIGH_CONTRAST
    )
    strength = styled_strength(
        now_ms, style, reduced_motion=reduced_motion
    )
    aim = semantic_color(palette, "aim")
    color = _scaled(aim, 0.7 + 0.45 * strength)
    for position, radius, fuse in primed:
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                blast_tile = (position[0] + dx, position[1] + dy)
                if blast_tile in visible:
                    _draw_hero_danger_zone(
                        board, blast_tile, tile, color, strength, style
                    )
        _draw_brackets(board, position, tile, color, style)
        _draw_marker(board, position, tile, font, aim, fuse, style)


def draw_boss_telegraphs(
    board: pygame.Surface,
    pending: list[tuple[tuple[int, int], list[tuple[int, int]]]],
    visible: set[tuple[int, int]],
    font: pygame.font.Font,
    *,
    tile: int,
    palette: str = PALETTE_DEFAULT,
    now_ms: int = 0,
    reduced_motion: bool = False,
) -> None:
    """Draw a boss's pending slam/charge danger tiles.

    ``pending`` holds ``(boss tile, danger tiles)`` for a visible
    boss winding up a special (core/boss_mechanics.py). Every danger
    tile the hero can see is hatched and bracketed — the same shape
    language as aim/explosion telegraphs, identical in both
    renderers and palettes — with a ``!`` plate and one pip above
    the boss (it lands next enemy phase). Presentation only.
    """
    if not pending:
        return
    style = telegraph_style(
        high_contrast=palette == PALETTE_HIGH_CONTRAST
    )
    strength = styled_strength(
        now_ms, style, reduced_motion=reduced_motion
    )
    aim = semantic_color(palette, "aim")
    color = _scaled(aim, 0.7 + 0.45 * strength)
    for position, danger in pending:
        for danger_tile in danger:
            if danger_tile in visible:
                _draw_hero_danger_zone(
                    board, danger_tile, tile, color, strength, style
                )
        _draw_brackets(board, position, tile, color, style)
        _draw_marker(board, position, tile, font, aim, 1, style)
