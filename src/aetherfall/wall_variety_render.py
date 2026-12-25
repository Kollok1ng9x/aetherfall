"""pygame drawing for wall-face variety (core/wall_variety.py).

Kept out of ``sprites.py`` so the layer is one small,
self-contained hook in ``main.draw``, like ``room_decor_render``:
cracks, vines, pennants, and sconces on explored wall front
faces, drawn over the tiles/room dressing but under the
vignette/color grade (so torch light dims them with the wall)
and far under torches, entities, and telegraphs, which can
never be obscured by wall dressing.

Sprites renderer only: the shapes fallback and the
high-contrast palette stay clean, like the tile decals. Only
explored front faces resolve upstream (wall + floor below both
explored), and explored-but-unseen dressing is dimmed memory,
never brightened. Geometry stays inside the front-face band
(below the top-face lip, left of the shaded side strip) so a
dressed wall still reads as one extruded block. Kind identity
is shape-led — branching crack, leafy stems, pointed cloth,
bracket-and-cup — never color alone.
"""

from __future__ import annotations

from collections.abc import Callable

import pygame

from aetherfall.core.palette import PALETTE_HIGH_CONTRAST, normalize_palette
from aetherfall.core.room_decor import pattern_for_biome
from aetherfall.core.wall_variety import (
    KIND_CRACK,
    KIND_PENNANT,
    KIND_SCONCE,
    KIND_VINES,
    WallDressing,
    wall_colors,
)
from aetherfall.sprites import RENDERER_SPRITES, dim


def _shade(color, factor: float):
    return tuple(max(0, min(255, round(channel * factor))) for channel in color)


def _rgba(color, strength: float, *, visible: bool):
    """Alpha color for one dressing element (memory dimmed)."""
    if visible:
        return (*color, round(255 * strength))
    return (*dim(color, 2), round(255 * strength * 0.55))


def _emblem(overlay, pattern: str, center, radius: int, color) -> None:
    """Biome emblem, same shape family as room-decor banners."""
    cx, cy = center
    r = radius
    if pattern == "leaf":
        pygame.draw.polygon(overlay, color, [
            (cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy),
        ])
        pygame.draw.line(overlay, color, (cx, cy + r), (cx, cy + r + 2), 1)
    elif pattern == "chevron":
        pygame.draw.lines(overlay, color, False, [
            (cx - r, cy + r // 2), (cx, cy - r // 2), (cx + r, cy + r // 2),
        ], 2)
    elif pattern == "snowflake":
        for dx, dy in ((0, -r), (0, r), (-r, 0), (r, 0),
                       (-2, -2), (2, 2), (-2, 2), (2, -2)):
            pygame.draw.line(overlay, color, (cx, cy), (cx + dx, cy + dy), 1)
    elif pattern == "star":
        pygame.draw.polygon(overlay, color, [
            (cx, cy - r), (cx + 1, cy - 1), (cx + r, cy), (cx + 1, cy + 1),
            (cx, cy + r), (cx - 1, cy + 1), (cx - r, cy), (cx - 1, cy - 1),
        ])
    else:  # diamond
        pygame.draw.polygon(overlay, color, [
            (cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy),
        ], 1)


def _draw_crack(overlay, item: WallDressing, *, left, face_top,
                face_bottom, tile, primary, secondary) -> None:
    seen = item.visible
    dark = _rgba(primary, item.strength, visible=seen)
    lip = _rgba(secondary, item.strength * 0.55, visible=seen)
    # Branching split from the lip down the brick courses; lean
    # and branch side flip with the variant, length with wear.
    lean = 1 if item.variant % 2 == 0 else -1
    start_x = left + tile // 2 - lean * 3
    length = round((face_bottom - face_top) * (0.55 + 0.45 * item.wear))
    points = [
        (start_x, face_top),
        (start_x + lean * 3, face_top + length // 3),
        (start_x + lean, face_top + 2 * length // 3),
        (start_x + lean * 4, face_top + length),
    ]
    # Pale lip offset one pixel, then the dark split over it, so
    # the crack reads as depth in the stone, not a drawn line.
    pygame.draw.lines(
        overlay, lip, False, [(x + 1, y) for x, y in points], 1
    )
    pygame.draw.lines(overlay, dark, False, points, 2)
    branch_y = face_top + length // 2
    pygame.draw.line(
        overlay, dark,
        (start_x + lean * 2, branch_y),
        (start_x + lean * 7, branch_y + 3), 1,
    )
    if item.wear > 0.25:  # deeper floors split a second branch
        pygame.draw.line(
            overlay, dark,
            (start_x + lean, face_top + 2 * length // 3),
            (start_x - lean * 5, face_top + 2 * length // 3 + 4), 1,
        )


def _draw_vines(overlay, item: WallDressing, *, left, face_top,
                face_bottom, tile, primary, secondary) -> None:
    seen = item.visible
    stem = _rgba(primary, item.strength, visible=seen)
    leaf = _rgba(secondary, item.strength, visible=seen)
    leaf_dark = _rgba(_shade(secondary, 0.65), item.strength, visible=seen)
    # Two or three stems climb from the floor line; height grows
    # with wear, sway direction flips with the variant.
    stems = 3 if item.variant % 2 else 2
    height = round((face_bottom - face_top) * (0.55 + 0.45 * item.wear))
    for index in range(stems):
        base_x = left + 5 + index * 6 + (item.variant % 2)
        sway = (3 if (index + item.variant) % 2 == 0 else -3)
        top_y = face_bottom - height + index * 3
        points = [
            (base_x, face_bottom),
            (base_x + sway // 2, (face_bottom + top_y) // 2),
            (base_x + sway, top_y),
        ]
        pygame.draw.lines(overlay, stem, False, points, 2)
        # Leaf lobes alternating up the stem, larger low down.
        for step, fraction in enumerate((0.25, 0.55, 0.85)):
            cy = min(
                face_bottom - 3,
                round(face_bottom - height * fraction) + index * 2,
            )
            cx = base_x + round(sway * fraction)
            side = 1 if (step + index) % 2 == 0 else -1
            radius = 3 if step == 0 else 2
            pygame.draw.ellipse(
                overlay, leaf if step % 2 == 0 else leaf_dark,
                (cx + side * 2 - radius, cy - radius + 1,
                 radius * 2, radius * 2 - 1),
            )
        pygame.draw.circle(overlay, leaf, (base_x + sway, top_y), 2)


def _draw_pennant(overlay, item: WallDressing, *, left, face_top,
                  face_bottom, tile, primary, secondary,
                  biome_key: str) -> None:
    seen = item.visible
    cloth = _rgba(primary, item.strength, visible=seen)
    trim = _rgba(secondary, item.strength, visible=seen)
    rod = _rgba(_shade(secondary, 0.55), item.strength, visible=seen)
    mid_x = left + tile // 2 - 2
    rod_y = face_top + 1
    # Short rod with finials; narrow pointed cloth below it —
    # a pennant strip, not room decor's wide banner.
    pygame.draw.line(overlay, rod, (mid_x - 6, rod_y), (mid_x + 6, rod_y), 2)
    for finial_x in (mid_x - 6, mid_x + 6):
        pygame.draw.circle(overlay, trim, (finial_x, rod_y), 2)
    cloth_top = rod_y + 1
    cloth_bottom = face_bottom - 2
    torn = item.wear > 0.3 and item.variant % 2 == 1
    if torn:  # deeper pennants lose a bottom corner
        points = [
            (mid_x - 4, cloth_top), (mid_x + 4, cloth_top),
            (mid_x + 4, cloth_bottom - 4), (mid_x + 1, cloth_bottom),
            (mid_x - 4, cloth_bottom - 1),
        ]
    else:
        points = [
            (mid_x - 4, cloth_top), (mid_x + 4, cloth_top),
            (mid_x + 4, cloth_bottom - 3), (mid_x, cloth_bottom),
            (mid_x - 4, cloth_bottom - 3),
        ]
    pygame.draw.polygon(overlay, cloth, points)
    pygame.draw.polygon(overlay, trim, points, 1)
    _emblem(
        overlay, pattern_for_biome(biome_key),
        (mid_x, cloth_top + 4), 3,
        _rgba(secondary, item.strength * 0.9, visible=seen),
    )


def _draw_sconce(overlay, item: WallDressing, *, left, face_top,
                 face_bottom, tile, primary, secondary) -> None:
    seen = item.visible
    iron = _rgba(primary, item.strength, visible=seen)
    iron_light = _rgba(_shade(primary, 1.6), item.strength, visible=seen)
    candle = _rgba(secondary, item.strength, visible=seen)
    mid_x = left + tile // 2 - 2
    plate_top = face_top + 3
    plate_bottom = face_bottom - 2
    # Wall plate with rivets, bracket arm reaching out (drawn
    # down-face), cup, and an unlit candle stub — no light
    # pool, so it never reads as a wall torch.
    pygame.draw.rect(
        overlay, iron, (mid_x - 2, plate_top, 5, plate_bottom - plate_top)
    )
    pygame.draw.line(
        overlay, iron_light, (mid_x - 2, plate_top),
        (mid_x - 2, plate_bottom - 1), 1,
    )
    for rivet_y in (plate_top + 2, plate_bottom - 3):
        pygame.draw.circle(overlay, iron_light, (mid_x, rivet_y), 1)
    cup_y = face_top + 7
    pygame.draw.lines(overlay, iron, False, [
        (mid_x, plate_bottom - 4), (mid_x + 5, cup_y + 3),
        (mid_x + 6, cup_y + 1),
    ], 2)
    pygame.draw.polygon(overlay, iron, [
        (mid_x + 2, cup_y), (mid_x + 10, cup_y),
        (mid_x + 8, cup_y + 3), (mid_x + 4, cup_y + 3),
    ])
    pygame.draw.line(
        overlay, iron_light, (mid_x + 2, cup_y), (mid_x + 10, cup_y), 1
    )
    stub = 3 + item.variant  # candle height varies by variant
    pygame.draw.rect(
        overlay, candle, (mid_x + 5, cup_y - stub, 3, stub)
    )
    if item.variant % 2 == 0:
        # A banked ember dot on some stubs — a speck, not a
        # flame, so the sconce stays clearly unlit.
        pygame.draw.circle(
            overlay, _rgba(secondary, item.strength, visible=seen),
            (mid_x + 6, cup_y - stub - 1), 1,
        )


# Dispatch table: every drawer takes (overlay, item) plus the
# face-geometry kwargs built in draw_wall_dressing (the pennant
# drawer additionally accepts biome_key).
_DRAWERS: dict[str, Callable[..., None]] = {
    KIND_CRACK: _draw_crack,
    KIND_VINES: _draw_vines,
    KIND_PENNANT: _draw_pennant,
    KIND_SCONCE: _draw_sconce,
}


def draw_wall_dressing(
    screen: pygame.Surface,
    dressing,
    *,
    tile: int,
    mode: str,
    palette: str,
    biome_key: str,
) -> None:
    """Cracks/vines/pennants/sconces on explored front faces.

    No-op in the shapes fallback / high-contrast palette and
    when nothing resolved, keeping those frames identical.
    Dressing arrives resolved (``core.wall_variety``: explored
    front faces only, intensity applied); memory faces arrive
    with ``visible=False`` and draw dimmed.
    """
    if (
        mode != RENDERER_SPRITES
        or normalize_palette(palette) == PALETTE_HIGH_CONTRAST
    ):
        return
    dressing = tuple(dressing)
    if not dressing:
        return
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    face_offset = max(5, tile // 4)
    for item in dressing:
        drawer = _DRAWERS.get(item.kind)
        if drawer is None:
            continue
        x, y = item.position
        primary, secondary = wall_colors(item.kind, biome_key, palette)
        kwargs = {
            "left": x * tile,
            "face_top": y * tile + face_offset,
            "face_bottom": y * tile + tile - 2,
            "tile": tile,
            "primary": primary,
            "secondary": secondary,
        }
        if item.kind == KIND_PENNANT:
            drawer(overlay, item, biome_key=biome_key, **kwargs)
        else:
            drawer(overlay, item, **kwargs)
    screen.blit(overlay, (0, 0))
