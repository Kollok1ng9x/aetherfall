"""pygame drawing for parallax background silhouettes.

Kept out of ``sprites.py`` so the backdrop is one small,
self-contained hook in ``main.draw``, like ``light_shafts_render``.
Sprites renderer only: the shapes fallback stays flat and
high-contrast draws nothing, so those paths stay pixel-identical.

Silhouettes are baked into a transparent overlay, then every
*explored* tile is cleared back to transparent before blitting —
the shapes can only ever show in unexplored darkness, never over
explored floor/walls, entities, telegraphs, or markers (all of
which also draw above this layer). Placement comes from
``core.parallax`` and never consults the grid, so nothing here
can reveal unseen layout.

Colors are muted biome tints a step lighter than the board
background; identity is carried by shape (arch/pillar/tower/
stalagmite/crystal), never color alone. The colorblind palette
remaps to muted sky-blue / pale-yellow tints.
"""

from __future__ import annotations

import pygame

from aetherfall.core.palette import PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST
from aetherfall.sprites import RENDERER_SPRITES

# (far, near) silhouette colors per biome. Near is a step darker
# and more saturated than far, the usual aerial-perspective cue,
# on top of the near layer's higher capped alpha.
_BIOME_COLORS: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "stone_crypt": ((78, 86, 116), (60, 68, 98)),
    "mossy_depths": ((62, 98, 80), (46, 80, 62)),
    "ember_halls": ((112, 72, 60), (92, 58, 50)),
    "frost_vault": ((74, 104, 138), (58, 86, 116)),
    "aether_deep": ((96, 76, 138), (78, 60, 116)),
    "verdant_deep": ((56, 102, 88), (40, 82, 68)),
}
_DEFAULT_COLORS = _BIOME_COLORS["stone_crypt"]
# Colorblind: Okabe-Ito sky blue (far) / pale yellow (near),
# muted to backdrop strength; shape still carries identity.
_COLORBLIND_COLORS = ((82, 122, 158), (138, 126, 74))


def silhouette_colors(
    biome_key: str, palette: str
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """(far, near) silhouette colors for ``biome_key``/``palette``."""
    if palette == PALETTE_COLORBLIND:
        return _COLORBLIND_COLORS
    return _BIOME_COLORS.get(biome_key, _DEFAULT_COLORS)


def _expanded(polygon, factor: float):
    """``polygon`` scaled about its centroid, for a soft halo pass."""
    cx = sum(point[0] for point in polygon) / len(polygon)
    cy = sum(point[1] for point in polygon) / len(polygon)
    return tuple(
        (cx + (x - cx) * factor, cy + (y - cy) * factor)
        for x, y in polygon
    )


# Single-entry memo of the baked overlay. The overlay is a pure
# function of (silhouettes, biome colors, tile size, board size,
# explored set): placement depends on the hero's tile, not on the
# clock, so while the hero stands still every frame rebuilds the
# identical full-board surface — silhouette polygons plus one
# clear-fill per explored tile. Keeping the last overlay and
# re-blitting it is pixel-identical; any input change rebuilds.
# One entry only: a new floor/position replaces it, so memory
# stays at a single board-sized surface.
_OVERLAY_MEMO: dict = {}


def _clear_parallax_cache() -> None:
    """Drop the memoized overlay (tests)."""
    _OVERLAY_MEMO.clear()


def draw_parallax(
    screen: pygame.Surface,
    silhouettes,
    *,
    tile: int,
    mode: str,
    palette: str,
    biome_key: str,
    explored,
    board_width: int,
    board_height: int,
) -> None:
    """Faint distant architecture in unexplored darkness only.

    Already resolved by the caller (``core.parallax``: intensity
    applied, reduced-motion offset zeroed). No-op in shapes mode
    and high-contrast. Explored tiles are cleared from the
    overlay, so the backdrop is clipped to the dark by
    construction, whatever the polygons cover.
    """
    if mode != RENDERER_SPRITES or palette == PALETTE_HIGH_CONTRAST:
        return
    silhouettes = tuple(silhouettes)
    if not silhouettes:
        return
    key = (
        silhouettes, biome_key, palette, tile,
        board_width, board_height, frozenset(explored),
    )
    overlay = _OVERLAY_MEMO.get("overlay")
    if overlay is None or _OVERLAY_MEMO.get("key") != key:
        overlay = _build_overlay(
            silhouettes,
            tile=tile,
            palette=palette,
            biome_key=biome_key,
            explored=explored,
            board_width=board_width,
            board_height=board_height,
        )
        _OVERLAY_MEMO["key"] = key
        _OVERLAY_MEMO["overlay"] = overlay
    screen.blit(overlay, (0, 0))


def _build_overlay(
    silhouettes,
    *,
    tile: int,
    palette: str,
    biome_key: str,
    explored,
    board_width: int,
    board_height: int,
) -> pygame.Surface:
    """Bake the silhouettes into one overlay, clipped to the dark."""
    far_color, near_color = silhouette_colors(biome_key, palette)
    overlay = pygame.Surface(
        (board_width * tile, board_height * tile), pygame.SRCALPHA
    )
    for silhouette in silhouettes:
        color = far_color if silhouette.layer == "far" else near_color
        # Soft ground mound where the shape stands, so bases do
        # not float in the dark. Fainter than the shape itself.
        mound_w = round(silhouette.width * tile * 0.9)
        mound = pygame.Rect(
            round(silhouette.base[0] * tile) - mound_w // 2,
            round(silhouette.base[1] * tile) - 3,
            mound_w,
            7,
        )
        pygame.draw.ellipse(
            overlay, (*color, max(1, silhouette.alpha // 2)), mound
        )
        for polygon in silhouette.polygons:
            # Halo pass: a slightly expanded copy at a third of
            # the alpha feathers the edge against the darkness.
            pygame.draw.polygon(
                overlay,
                (*color, max(1, silhouette.alpha // 3)),
                [
                    (round(x * tile), round(y * tile))
                    for x, y in _expanded(polygon, 1.06)
                ],
            )
            pygame.draw.polygon(
                overlay,
                (*color, silhouette.alpha),
                [
                    (round(x * tile), round(y * tile))
                    for x, y in polygon
                ],
            )
    # Clip to unexplored darkness: explored tiles (floor or wall,
    # visible or remembered) show the real board, never backdrop.
    for x, y in explored:
        if 0 <= x < board_width and 0 <= y < board_height:
            overlay.fill(
                (0, 0, 0, 0), pygame.Rect(x * tile, y * tile, tile, tile)
            )
    return overlay
