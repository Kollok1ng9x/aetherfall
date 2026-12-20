"""pygame drawing for room dressing (core/room_decor.py).

Kept out of ``sprites.py`` so the dressing layer is one small,
self-contained hook in ``main.draw``: rugs, wall banners, and
pooled floor patches drawn right after the tiles — under the
vignette/color grade (so torch light dims them with the floor),
and far under torches, stairs, traps, entities, and telegraphs,
which therefore can never be obscured by cloth or puddles.

Sprites renderer only: the shapes fallback and the high-contrast
palette stay clean, like the tile decals. Only explored tiles
draw (banners also need the floor below explored, matching the
wall front face), and explored-but-unseen dressing is dimmed
memory, never brightened. All colors are alpha-capped upstream
in ``core/room_decor.py``; motifs/emblems are shape-coded per
biome so nothing reads by color alone.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import PALETTE_HIGH_CONTRAST, normalize_palette
from aetherfall.core.room_decor import (
    PATCH_AETHER,
    PATCH_ASH,
    PATCH_CRACK,
    PATCH_FROST,
    PATCH_PUDDLE,
    Banner,
    FloorPatch,
    RoomDecor,
    Rug,
    cloth_colors,
    patch_accent,
)
from aetherfall.sprites import RENDERER_SPRITES, dim

Point = tuple[int, int]


def _shade(color, factor: float):
    return tuple(max(0, min(255, round(channel * factor))) for channel in color)


def _rgba(color, strength: float, *, visible: bool):
    """Alpha color for one dressing element on one tile.

    Memory (explored, unseen) is darker and fainter, matching the
    dimmed tile underneath; visible dressing uses the capped
    strength from the core unchanged.
    """
    if visible:
        return (*color, round(255 * strength))
    return (*dim(color, 2), round(255 * strength * 0.55))


def _motif(overlay, pattern: str, center, radius: int, color) -> None:
    """One shape-coded motif/emblem: diamond/leaf/chevron/flake/star."""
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


def _draw_rug(overlay, rug: Rug, *, tile: int, cloth, trim,
              explored, visible) -> None:
    live = set(rug.tiles) - set(rug.frayed)
    for x, y in sorted(live):
        if (x, y) not in explored:
            continue
        seen = (x, y) in visible
        left, top = x * tile, y * tile
        pygame.draw.rect(
            overlay, _rgba(cloth, rug.strength, visible=seen),
            (left, top, tile, tile),
        )
        # Woven border along the rug's live perimeter, plus a
        # darker inner seam one tile in where the rug is wide
        # enough for both to read.
        border = _rgba(trim, rug.strength, visible=seen)
        seam = _rgba(_shade(cloth, 0.6), rug.strength, visible=seen)
        for dx, dy, rect in (
            (0, -1, (left, top, tile, 2)),
            (0, 1, (left, top + tile - 2, tile, 2)),
            (-1, 0, (left, top, 2, tile)),
            (1, 0, (left + tile - 2, top, 2, tile)),
        ):
            if (x + dx, y + dy) not in live:
                pygame.draw.rect(overlay, border, rect)
        inner = (
            rug.x < x < rug.x + rug.width - 1
            and rug.y < y < rug.y + rug.height - 1
        )
        if inner and (x + y + rug.variant) % 2 == 0:
            _motif(
                overlay, rug.pattern,
                (left + tile // 2, top + tile // 2),
                max(3, tile // 5),
                _rgba(trim, rug.strength * 0.8, visible=seen),
            )
        elif not inner:
            # Faint seam just inside the border tiles.
            pygame.draw.rect(
                overlay, seam, (left + 3, top + 3, tile - 6, tile - 6), 1
            )
        # Fringe ticks on the north/south ends.
        for dy, edge_y in ((-1, top), (1, top + tile)):
            if (x, y + dy) not in live and (x, y + dy) in explored:
                for tick_x in (left + 4, left + tile // 2, left + tile - 5):
                    pygame.draw.line(
                        overlay, border,
                        (tick_x, edge_y - (3 if dy < 0 else 0)),
                        (tick_x, edge_y + (0 if dy < 0 else 3)), 1,
                    )


def _draw_banner(overlay, banner: Banner, *, tile: int, cloth, trim,
                 explored, visible) -> None:
    x, y = banner.position
    # Front face only: the wall and the floor below it must both
    # be known, exactly like the extruded wall in draw_tile.
    if (x, y) not in explored or (x, y + 1) not in explored:
        return
    seen = (x, y) in visible
    left, top = x * tile, y * tile
    cloth_rgba = _rgba(cloth, banner.strength, visible=seen)
    trim_rgba = _rgba(trim, banner.strength, visible=seen)
    # Hanging rod with finials, clear of the shaded side strip.
    rod_y = top + max(6, tile // 4) + 1
    pygame.draw.line(
        overlay, _rgba(_shade(trim, 0.55), banner.strength, visible=seen),
        (left + 3, rod_y), (left + tile - 6, rod_y), 2,
    )
    for finial_x in (left + 3, left + tile - 6):
        pygame.draw.circle(overlay, trim_rgba, (finial_x, rod_y), 2)
    cloth_left, cloth_right = left + 6, left + tile - 8
    cloth_top, cloth_bottom = rod_y + 1, top + tile - 5
    mid_x = (cloth_left + cloth_right) // 2
    if banner.torn:
        # One bottom corner ripped away (deeper = more torn).
        points = [
            (cloth_left, cloth_top), (cloth_right, cloth_top),
            (cloth_right, cloth_bottom - 4), (mid_x + 2, cloth_bottom),
            (cloth_left, cloth_bottom),
        ]
    else:
        points = [
            (cloth_left, cloth_top), (cloth_right, cloth_top),
            (cloth_right, cloth_bottom), (mid_x, top + tile - 2),
            (cloth_left, cloth_bottom),
        ]
    pygame.draw.polygon(overlay, cloth_rgba, points)
    pygame.draw.polygon(overlay, trim_rgba, points, 1)
    _motif(
        overlay, banner.emblem, (mid_x, cloth_top + tile // 4),
        max(3, tile // 6),
        _rgba(trim, banner.strength * 0.9, visible=seen),
    )


def _draw_patch(overlay, patch: FloorPatch, *, tile: int, palette: str,
                explored, visible) -> None:
    accent = patch_accent(patch.kind, palette)
    for x, y in patch.tiles:
        if (x, y) not in explored:
            continue
        seen = (x, y) in visible
        left, top = x * tile, y * tile
        cx, cy = left + tile // 2, top + tile // 2
        base = _rgba(accent, patch.strength, visible=seen)
        light = _rgba(_shade(accent, 1.4), patch.strength, visible=seen)
        dark = _rgba(_shade(accent, 0.55), patch.strength, visible=seen)
        # Pooled blob: overlapping lobes keyed by tile+variant so
        # neighbouring patch tiles read as one spill, not stamps.
        pygame.draw.ellipse(
            overlay, base, (left + 2, top + 6, tile - 4, tile - 11)
        )
        lobe_dx = ((x * 7 + y * 13 + patch.variant * 5) % 9) - 4
        pygame.draw.circle(
            overlay, base, (cx + lobe_dx, cy - 3), max(3, tile // 5)
        )
        if patch.kind == PATCH_PUDDLE:
            pygame.draw.arc(
                overlay, light, (left + 6, top + 9, tile - 12, 7),
                0.2, 2.9, 1,
            )
        elif patch.kind == PATCH_CRACK:
            pygame.draw.lines(overlay, dark, False, [
                (left + 3, cy + 3), (left + 9, cy - 2),
                (left + 14, cy + 2), (left + tile - 4, cy - 3),
            ], 2)
            pygame.draw.line(
                overlay, dark, (left + 14, cy + 2), (left + 17, cy + 7), 1
            )
        elif patch.kind == PATCH_ASH:
            for dx, dy in ((-6, 2), (0, -3), (6, 3), (2, 6)):
                pygame.draw.circle(overlay, dark, (cx + dx, cy + dy), 2)
            pygame.draw.circle(overlay, light, (cx - 2, cy), 1)
        elif patch.kind == PATCH_FROST:
            pygame.draw.polygon(overlay, light, [
                (cx, top + 5), (left + tile - 5, cy),
                (cx, top + tile - 5), (left + 5, cy),
            ], 1)
        elif patch.kind == PATCH_AETHER:
            _motif(overlay, "star", (cx, cy), max(3, tile // 5), light)
        else:  # rubble_patch: angular stones with lit tops
            for dx, dy, radius in ((-6, 3, 3), (0, -2, 4), (6, 4, 2)):
                pygame.draw.circle(overlay, base, (cx + dx, cy + dy), radius)
                pygame.draw.circle(
                    overlay, light, (cx + dx - 1, cy + dy - 1), 1
                )


def draw_room_decor(
    screen: pygame.Surface,
    decor: RoomDecor,
    *,
    tile: int,
    mode: str,
    palette: str,
    biome_key: str,
    explored,
    visible,
) -> None:
    """Rugs, banners, and floor patches over the tiles.

    No-op in the shapes fallback / high-contrast palette and when
    the floor rolled no dressing, keeping those frames identical.
    """
    if (
        mode != RENDERER_SPRITES
        or normalize_palette(palette) == PALETTE_HIGH_CONTRAST
        or not decor
    ):
        return
    cloth, trim = cloth_colors(biome_key, palette)
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    # Patches first, then rugs, then banners (wall cloth above
    # floor dressing where they meet at the wall base).
    for patch in decor.patches:
        _draw_patch(
            overlay, patch, tile=tile, palette=palette,
            explored=explored, visible=visible,
        )
    for rug in decor.rugs:
        _draw_rug(
            overlay, rug, tile=tile, cloth=cloth, trim=trim,
            explored=explored, visible=visible,
        )
    for banner in decor.banners:
        _draw_banner(
            overlay, banner, tile=tile, cloth=cloth, trim=trim,
            explored=explored, visible=visible,
        )
    screen.blit(overlay, (0, 0))
