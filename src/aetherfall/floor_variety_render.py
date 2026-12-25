"""pygame drawing for floor variety 2 (core/floor_variety.py).

Kept out of ``sprites.py`` so the layer is one small hook in
``main.draw``, right after the room dressing: runner rugs,
mosaic medallions, drain grates, and bone piles over the tiles
— under the vignette/color grade (so torch light dims them with
the floor) and far under torches, stairs, traps, entities, and
telegraphs, which therefore can never be obscured by cloth,
stone inlay, iron, or old bones.

Sprites renderer only: the shapes fallback and the high-contrast
palette stay clean, like the tile decals and room dressing.
Only explored tiles draw, explored-but-unseen dressing is
dimmed memory, and alpha follows effects intensity (0 removes
the layer; there is no animation to still, so reduced motion
needs no special case). All strengths are capped upstream in
``core/floor_variety.py``; identity is shape-led per kind and
per biome, so nothing reads by color alone.
"""

from __future__ import annotations

import pygame

from aetherfall.core.floor_variety import (
    FloorDetail,
    FloorVariety,
    Mosaic,
    Runner,
    accent_color,
    bone_colors,
    drain_colors,
    mosaic_colors,
)
from aetherfall.core.palette import PALETTE_HIGH_CONTRAST, normalize_palette
from aetherfall.core.room_decor import cloth_colors
from aetherfall.sprites import RENDERER_SPRITES, dim

Point = tuple[int, int]


def _shade(color, factor: float):
    return tuple(max(0, min(255, round(channel * factor))) for channel in color)


def _rgba(color, strength: float, *, visible: bool, intensity: float):
    """Alpha color for one element on one tile.

    Memory (explored, unseen) is darker and fainter, matching
    the dimmed tile underneath; effects intensity scales the
    whole layer (the caller drops it entirely at 0).
    """
    if visible:
        return (*color, round(255 * strength * intensity))
    return (*dim(color, 2), round(255 * strength * intensity * 0.55))


def _motif(overlay, pattern: str, center, radius: int, color) -> None:
    """One shape-coded biome motif: diamond/leaf/chevron/flake/star."""
    cx, cy = center
    r = radius
    if pattern == "leaf":
        pygame.draw.polygon(overlay, color, [
            (cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy),
        ])
        pygame.draw.line(overlay, color, (cx, cy + r), (cx, cy + r + 2), 1)
    elif pattern == "chevron":
        for dy in (-r // 2, r // 2):
            pygame.draw.lines(overlay, color, False, [
                (cx - r, cy + dy + r // 2), (cx, cy + dy - r // 2),
                (cx + r, cy + dy + r // 2),
            ], 2)
    elif pattern == "snowflake":
        for dx, dy in ((0, -r), (0, r), (-r, 0), (r, 0),
                       (-r * 2 // 3, -r * 2 // 3), (r * 2 // 3, r * 2 // 3),
                       (-r * 2 // 3, r * 2 // 3), (r * 2 // 3, -r * 2 // 3)):
            pygame.draw.line(overlay, color, (cx, cy), (cx + dx, cy + dy), 1)
    elif pattern == "star":
        pygame.draw.polygon(overlay, color, [
            (cx, cy - r), (cx + r // 3, cy - r // 3), (cx + r, cy),
            (cx + r // 3, cy + r // 3), (cx, cy + r),
            (cx - r // 3, cy + r // 3), (cx - r, cy),
            (cx - r // 3, cy - r // 3),
        ])
    else:  # diamond
        pygame.draw.polygon(overlay, color, [
            (cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy),
        ], 1)
        pygame.draw.circle(overlay, color, (cx, cy), 1)


def _draw_runner(overlay, runner: Runner, *, tile: int, cloth, trim,
                 explored, visible, intensity: float) -> None:
    live = [tile_pos for tile_pos in runner.tiles
            if tile_pos not in set(runner.frayed)]
    inset = max(3, tile // 6)
    for index, (x, y) in enumerate(live):
        if (x, y) not in explored:
            continue
        seen = (x, y) in visible
        left, top = x * tile, y * tile
        cloth_rgba = _rgba(cloth, runner.strength, visible=seen,
                           intensity=intensity)
        trim_rgba = _rgba(trim, runner.strength, visible=seen,
                          intensity=intensity)
        seam = _rgba(_shade(cloth, 0.6), runner.strength, visible=seen,
                     intensity=intensity)
        if runner.horizontal:
            rect = (left, top + inset, tile, tile - 2 * inset)
            stripes = (
                (left, top + inset, tile, 2),
                (left, top + tile - inset - 2, tile, 2),
            )
        else:
            rect = (left + inset, top, tile - 2 * inset, tile)
            stripes = (
                (left + inset, top, 2, tile),
                (left + tile - inset - 2, top, 2, tile),
            )
        pygame.draw.rect(overlay, cloth_rgba, rect)
        for stripe in stripes:
            pygame.draw.rect(overlay, trim_rgba, stripe)
        # Woven cross-ticks, phase-flipped by variant; the end
        # tiles carry the biome motif small, like a woven label.
        cx, cy = left + tile // 2, top + tile // 2
        if index in (0, len(live) - 1) and len(live) > 2:
            _motif(overlay, runner.pattern, (cx, cy), max(3, tile // 6),
                   _rgba(trim, runner.strength * 0.9, visible=seen,
                         intensity=intensity))
        elif (index + runner.variant) % 2 == 0:
            if runner.horizontal:
                pygame.draw.line(overlay, seam, (cx, top + inset + 2),
                                 (cx, top + tile - inset - 3), 1)
            else:
                pygame.draw.line(overlay, seam, (left + inset + 2, cy),
                                 (left + tile - inset - 3, cy), 1)
    # Fringe ticks beyond both ends, on explored floor only.
    if len(live) < 2:
        return
    for end, neighbour in ((live[0], live[1]), (live[-1], live[-2])):
        if end not in explored:
            continue
        dx = end[0] - neighbour[0]
        dy = end[1] - neighbour[1]
        beyond = (end[0] + dx, end[1] + dy)
        if beyond not in explored:
            continue
        seen = end in visible
        trim_rgba = _rgba(trim, runner.strength, visible=seen,
                          intensity=intensity)
        edge_x = (end[0] + max(dx, 0)) * tile
        edge_y = (end[1] + max(dy, 0)) * tile
        for tick in (inset + 2, tile // 2, tile - inset - 3):
            if runner.horizontal:
                pygame.draw.line(
                    overlay, trim_rgba,
                    (edge_x, end[1] * tile + tick),
                    (edge_x + dx * 3, end[1] * tile + tick), 1,
                )
            else:
                pygame.draw.line(
                    overlay, trim_rgba,
                    (end[0] * tile + tick, edge_y),
                    (end[0] * tile + tick, edge_y + dy * 3), 1,
                )


def _draw_mosaic(overlay, mosaic: Mosaic, *, tile: int, palette: str,
                 biome_key: str, explored, visible,
                 intensity: float) -> None:
    dark, light = mosaic_colors(biome_key, palette)
    accent = accent_color(biome_key, palette)
    live = set(mosaic.tiles) - set(mosaic.missing)
    cx, cy = mosaic.center
    for x, y in sorted(live):
        if (x, y) not in explored:
            continue
        seen = (x, y) in visible
        left, top = x * tile, y * tile
        # Checkerboard by parity from the centre, so the centre
        # tile is always the light stone under the motif.
        stone = light if (x - cx + y - cy) % 2 == 0 else dark
        pygame.draw.rect(
            overlay,
            _rgba(stone, mosaic.strength, visible=seen, intensity=intensity),
            (left + 1, top + 1, tile - 2, tile - 2),
        )
        # Grout cross inside each stone, offset by variant so
        # medallions do not all stamp identically.
        grout = _rgba(_shade(stone, 0.62), mosaic.strength, visible=seen,
                      intensity=intensity)
        split = tile // 2 + ((mosaic.variant + x + y) % 3) - 1
        pygame.draw.line(overlay, grout, (left + split, top + 2),
                         (left + split, top + tile - 3), 1)
        pygame.draw.line(overlay, grout, (left + 2, top + split),
                         (left + tile - 3, top + split), 1)
        # Accent border along the medallion's live perimeter.
        border = _rgba(accent, mosaic.strength * 0.85, visible=seen,
                       intensity=intensity)
        for dx, dy, rect in (
            (0, -1, (left, top, tile, 2)),
            (0, 1, (left, top + tile - 2, tile, 2)),
            (-1, 0, (left, top, 2, tile)),
            (1, 0, (left + tile - 2, top, 2, tile)),
        ):
            if (x + dx, y + dy) not in live:
                pygame.draw.rect(overlay, border, rect)
    if mosaic.center in explored:
        seen = mosaic.center in visible
        _motif(
            overlay, mosaic.pattern,
            (cx * tile + tile // 2, cy * tile + tile // 2),
            max(4, tile // 3),
            _rgba(accent, min(1.0, mosaic.strength * 1.25), visible=seen,
                  intensity=intensity),
        )


def _draw_drain(overlay, drain: FloorDetail, *, tile: int, palette: str,
                biome_key: str, explored, visible,
                intensity: float) -> None:
    x, y = drain.position
    if (x, y) not in explored:
        return
    seen = (x, y) in visible
    iron, recess = drain_colors(palette)
    accent = accent_color(biome_key, palette)
    left, top = x * tile, y * tile
    inset = max(3, tile // 6)
    frame = (left + inset, top + inset, tile - 2 * inset, tile - 2 * inset)
    # Recessed dark well, iron frame, then the bars (3 or 4 by
    # variant) with a lit top edge each.
    pygame.draw.rect(
        overlay,
        _rgba(recess, min(1.0, drain.strength * 1.2), visible=seen,
              intensity=intensity),
        frame,
    )
    pygame.draw.rect(
        overlay,
        _rgba(iron, drain.strength, visible=seen, intensity=intensity),
        frame, 2,
    )
    bars = 3 + drain.variant % 2
    inner = tile - 2 * inset - 4
    for index in range(bars):
        bar_x = left + inset + 2 + round(inner * (index + 0.5) / bars)
        pygame.draw.line(
            overlay,
            _rgba(iron, drain.strength, visible=seen, intensity=intensity),
            (bar_x, top + inset + 2), (bar_x, top + tile - inset - 3), 2,
        )
        pygame.draw.line(
            overlay,
            _rgba(_shade(iron, 1.45), drain.strength * 0.8, visible=seen,
                  intensity=intensity),
            (bar_x - 1, top + inset + 2), (bar_x - 1, top + tile - inset - 3),
            1,
        )
    # Corner rivets.
    for dx, dy in ((inset + 1, inset + 1), (tile - inset - 2, inset + 1),
                   (inset + 1, tile - inset - 2),
                   (tile - inset - 2, tile - inset - 2)):
        pygame.draw.circle(
            overlay,
            _rgba(_shade(iron, 1.3), drain.strength, visible=seen,
                  intensity=intensity),
            (left + dx, top + dy), 1,
        )
    # Biome detail, shape-coded: roots / slag / ice / runes /
    # plain wear scratches in the crypt.
    detail = _rgba(accent, drain.strength * 0.9, visible=seen,
                   intensity=intensity)
    cx, cy = left + tile // 2, top + tile // 2
    if biome_key == "mossy_depths":
        for dx in (-5, 0, 5):
            pygame.draw.lines(overlay, detail, False, [
                (cx + dx, top + inset), (cx + dx - 2, cy),
                (cx + dx + 1, top + tile - inset - 1),
            ], 1)
            pygame.draw.circle(overlay, detail, (cx + dx - 2, cy - 3), 1)
    elif biome_key == "ember_halls":
        for dx, dy in ((-4, 3), (3, -2), (0, 5)):
            pygame.draw.circle(overlay, detail, (cx + dx, cy + dy), 1)
        pygame.draw.arc(overlay, detail,
                        (left + inset + 1, top + tile - inset - 6,
                         tile - 2 * inset - 2, 6), 0.2, 2.9, 1)
    elif biome_key == "frost_vault":
        for dx, dy in ((-tile // 3, -tile // 3), (tile // 3, -tile // 4),
                       (-tile // 4, tile // 3)):
            pygame.draw.lines(overlay, detail, False, [
                (cx + dx - 2, cy + dy), (cx + dx, cy + dy - 2),
                (cx + dx + 2, cy + dy),
            ], 1)
    elif biome_key == "aether_deep":
        for dx, dy in ((0, -tile // 3), (tile // 3, 0),
                       (0, tile // 3), (-tile // 3, 0)):
            pygame.draw.polygon(overlay, detail, [
                (cx + dx, cy + dy - 2), (cx + dx + 2, cy + dy),
                (cx + dx, cy + dy + 2), (cx + dx - 2, cy + dy),
            ], 1)
    else:  # stone_crypt: worn scratches across the frame
        pygame.draw.line(overlay, detail, (left + inset, top + tile - inset),
                         (cx, cy + 2), 1)
        pygame.draw.line(overlay, detail, (cx + 2, cy - 3),
                         (left + tile - inset - 1, top + inset + 1), 1)


def _draw_bones(overlay, bones: FloorDetail, *, tile: int, palette: str,
                biome_key: str, explored, visible,
                intensity: float) -> None:
    x, y = bones.position
    if (x, y) not in explored:
        return
    seen = (x, y) in visible
    pale, shadow = bone_colors(biome_key, palette)
    left, top = x * tile, y * tile
    cx, cy = left + tile // 2, top + tile // 2
    bone = _rgba(pale, bones.strength, visible=seen, intensity=intensity)
    shade = _rgba(shadow, bones.strength, visible=seen, intensity=intensity)
    dark = _rgba(_shade(shadow, 0.45), bones.strength, visible=seen,
                 intensity=intensity)
    # Soft scatter shadow so the pile sits on the floor.
    pygame.draw.ellipse(
        overlay,
        _rgba(shadow, bones.strength * 0.35, visible=seen,
              intensity=intensity),
        (left + 3, top + tile - 9, tile - 6, 6),
    )
    # Layouts rotate by variant: skull corner and rib side flip.
    flip = 1 if bones.variant % 2 == 0 else -1
    skull = (cx - flip * tile // 4, cy - tile // 5)
    # Rib arcs fanning from a spine line.
    spine_x = cx + flip * 2
    pygame.draw.line(overlay, shade, (spine_x, cy - 2),
                     (spine_x + flip * 3, cy + tile // 3), 2)
    for index in range(3):
        rib_y = cy + index * 3
        pygame.draw.arc(
            overlay, bone,
            (spine_x - 6, rib_y - 3, 12, 7),
            3.4, 6.0, 1,
        )
    # Long bones crossed under the ribs, knob ends.
    for (x1, y1, x2, y2) in (
        (left + 4, top + tile - 5, cx + flip * 4, cy + 2),
        (left + tile - 5, top + tile - 6, cx - flip * 2, cy + 4),
    ):
        pygame.draw.line(overlay, bone, (x1, y1), (x2, y2), 2)
        for end in ((x1, y1), (x2, y2)):
            pygame.draw.circle(overlay, bone, end, 2)
            pygame.draw.circle(
                overlay, shade,
                (end[0] + (1 if end[0] < cx else -1), end[1] - 1), 1,
            )
    # Skull: cranium, jaw, dark eye sockets and nose notch.
    radius = max(3, tile // 5)
    pygame.draw.circle(overlay, bone, skull, radius)
    pygame.draw.rect(
        overlay, bone,
        (skull[0] - radius + 1, skull[1] + radius - 2,
         2 * radius - 2, max(2, radius // 2)),
    )
    for dx in (-radius // 2, radius // 2):
        pygame.draw.circle(
            overlay, dark, (skull[0] + dx, skull[1]), max(1, radius // 3)
        )
    pygame.draw.polygon(overlay, dark, [
        (skull[0], skull[1] + 1), (skull[0] - 1, skull[1] + radius - 1),
        (skull[0] + 1, skull[1] + radius - 1),
    ])
    if bones.variant >= 2:
        # A cracked cranium on older piles.
        pygame.draw.lines(overlay, shade, False, [
            (skull[0] - radius + 1, skull[1] - radius + 2),
            (skull[0] - 1, skull[1] - 2),
            (skull[0] + 2, skull[1] - radius + 1),
        ], 1)
    # Loose fragments around the pile.
    for dx, dy in ((-tile // 3, tile // 4), (tile // 3, -tile // 4),
                   (flip * tile // 3, tile // 3)):
        pygame.draw.circle(overlay, shade, (cx + dx, cy + dy), 1)


def draw_floor_variety(
    screen: pygame.Surface,
    variety: FloorVariety,
    *,
    tile: int,
    mode: str,
    palette: str,
    biome_key: str,
    explored,
    visible,
    intensity: float = 1.0,
) -> None:
    """Runners, mosaics, drains, and bones over the tiles.

    No-op in the shapes fallback / high-contrast palette, at
    effects intensity 0, and when the floor rolled no dressing,
    keeping those frames identical.
    """
    if (
        mode != RENDERER_SPRITES
        or normalize_palette(palette) == PALETTE_HIGH_CONTRAST
        or intensity <= 0
        or not variety
    ):
        return
    intensity = min(1.0, intensity)
    cloth, trim = cloth_colors(biome_key, palette)
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    # Broad fields first, single-tile details above them (they
    # never overlap by construction; this only settles fringe
    # and border meetings at tile edges).
    for mosaic in variety.mosaics:
        _draw_mosaic(
            overlay, mosaic, tile=tile, palette=palette,
            biome_key=biome_key, explored=explored, visible=visible,
            intensity=intensity,
        )
    for runner in variety.runners:
        _draw_runner(
            overlay, runner, tile=tile, cloth=cloth, trim=trim,
            explored=explored, visible=visible, intensity=intensity,
        )
    for drain in variety.drains:
        _draw_drain(
            overlay, drain, tile=tile, palette=palette,
            biome_key=biome_key, explored=explored, visible=visible,
            intensity=intensity,
        )
    for bones in variety.bones:
        _draw_bones(
            overlay, bones, tile=tile, palette=palette,
            biome_key=biome_key, explored=explored, visible=visible,
            intensity=intensity,
        )
    screen.blit(overlay, (0, 0))
