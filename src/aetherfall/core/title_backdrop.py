"""Animated title-screen backdrop: a dim dungeon silhouette.

Pure and headless (no pygame import), like the rest of ``core/``:
the layout is a deterministic function of the board/panel size
and the clock (hash-placed, no RNG stream consumed), so seeds,
spawns, and saves never shift and a frame renders identically in
tests and in play. ``menu_render.py`` only draws what this module
resolves; menu text and input are untouched.

Composition, back to front (renderer-side): near-black base,
silhouette tiles (wall clusters, floor, pillars) framing the
menu panel, wall torches with a soft flickering glow, and slow
fog banks drifting across the frame — then the opaque menu panel
above all of it. The same tiles are traced *inside* the panel at
a hard alpha cap (``INTERIOR_*_ALPHA``) so the silhouette reads
as continuous stone behind the menu without ever competing with
the text: torches and fog never enter the panel, large text
skips the interior trace entirely, and the worst-case blended
panel color stays near-black (see ``interior_worst_case``; the
contrast guard is pinned in tests). The shapes fallback draws
the same silhouette flat — no glow, no fog, no flicker.

Reduced motion stills everything animated here: fog banks rest
at their scatter points and torch glow/flame are steady. Tile
placement never depends on the clock at all.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

Color = tuple[int, int, int]
Rect = tuple[int, int, int, int]

# Silhouette tiles are 2x the 24px game tile: chunky stone blocks
# that read as a backdrop, not as a playable board.
BACKDROP_TILE = 48

# Atmosphere caps: decoration must never compete with menu text.
MAX_TORCHES = 8
TORCH_SPACING = 150  # min px between torch centers
MAX_TORCH_GLOW_ALPHA = 44
FOG_COUNT = 7
MAX_FOG_ALPHA = 18
# Interior trace alphas (over the panel background). Even the
# brightest palette wall blended at these caps stays near-black.
INTERIOR_WALL_ALPHA = 34
INTERIOR_FLOOR_ALPHA = 18
INTERIOR_PILLAR_ALPHA = 38
INTERIOR_ALPHAS = {
    "wall": INTERIOR_WALL_ALPHA,
    "floor": INTERIOR_FLOOR_ALPHA,
    "pillar": INTERIOR_PILLAR_ALPHA,
}

# Wall-cluster shaping: coarse 3x2-tile blocks hash to wall or
# open floor, so the silhouette has rooms/corridors rather than
# per-tile noise. Border tiles are always wall (the frame).
_WALL_BLOCK_CHANCE = 0.42
_PILLAR_CHANCE = 0.055


@dataclass(frozen=True)
class BackdropTile:
    """One silhouette tile; ``shade_index`` picks a dim variant."""

    rect: Rect
    kind: str  # "wall" | "floor" | "pillar"
    shade_index: int  # 0..2, hash-picked
    detail: int  # 0..2, hash-picked crack/speck variant


@dataclass(frozen=True)
class BackdropTorch:
    """A wall torch outside the panel, with resolved flicker."""

    center: tuple[int, int]
    glow_radius: int
    glow_alpha: int
    flame_alpha: int
    flame_height: int


@dataclass(frozen=True)
class FogBank:
    """One drifting fog ellipse (drawn under the panel)."""

    center: tuple[int, int]
    radii: tuple[int, int]
    alpha: int


@dataclass(frozen=True)
class TitleBackdrop:
    """Resolved backdrop for one title-screen frame."""

    tiles: tuple[BackdropTile, ...]
    torches: tuple[BackdropTorch, ...]
    fog: tuple[FogBank, ...]


@lru_cache(maxsize=8192)
def _hash01(col: int, row: int, salt: int) -> float:
    """Deterministic 0..1 scatter from grid coords (no RNG)."""
    value = (
        (col + 1) * 2654435761
        + (row + 1) * 2246822519
        + salt * 40503
    ) & 0xFFFFFFFF
    value ^= value >> 13
    value = (value * 1274126177) & 0xFFFFFFFF
    value ^= value >> 16
    return (value & 0xFFFF) / 0xFFFF


def _tile_kind(col: int, row: int, cols: int, rows: int) -> str:
    if col in (0, cols - 1) or row in (0, rows - 1):
        return "wall"
    block = _hash01(col // 3, row // 2, 11)
    if block < _WALL_BLOCK_CHANCE:
        # Ragged cluster edges: a hash of the tile itself can
        # carve a notch out of a wall block (never the reverse,
        # so clusters stay coherent).
        if _hash01(col, row, 12) < 0.16:
            return "floor"
        return "wall"
    if _hash01(col, row, 13) < _PILLAR_CHANCE:
        return "pillar"
    return "floor"


@lru_cache(maxsize=16)
def backdrop_tiles(
    board_width: int, board_height: int
) -> tuple[BackdropTile, ...]:
    """Silhouette tiles covering the board, clock-independent.

    Tiles tile the board exactly (edge tiles clip to the board),
    with a guaranteed wall frame and a mix of wall clusters,
    open floor, and sparse pillars.
    """
    if board_width <= 0 or board_height <= 0:
        return ()
    cols = math.ceil(board_width / BACKDROP_TILE)
    rows = math.ceil(board_height / BACKDROP_TILE)
    tiles = []
    for row in range(rows):
        for col in range(cols):
            x = col * BACKDROP_TILE
            y = row * BACKDROP_TILE
            tiles.append(
                BackdropTile(
                    rect=(
                        x,
                        y,
                        min(BACKDROP_TILE, board_width - x),
                        min(BACKDROP_TILE, board_height - y),
                    ),
                    kind=_tile_kind(col, row, cols, rows),
                    shade_index=int(_hash01(col, row, 14) * 3) % 3,
                    detail=int(_hash01(col, row, 15) * 3) % 3,
                )
            )
    return tuple(tiles)


def _inside(rect: Rect, point: tuple[int, int], inflate: int = 0) -> bool:
    left, top, width, height = rect
    return (
        left - inflate <= point[0] < left + width + inflate
        and top - inflate <= point[1] < top + height + inflate
    )


@lru_cache(maxsize=16)
def _torch_centers(
    tiles: tuple[BackdropTile, ...], panel: Rect
) -> tuple[tuple[int, int], ...]:
    """Hash-ranked torch centers for a panel (clock-independent).

    Selection was re-run over every backdrop tile each frame;
    only the flicker values in :func:`_torches` depend on time.
    """
    candidates = []
    for tile in tiles:
        if tile.kind != "wall":
            continue
        x, y, width, height = tile.rect
        center = (x + width // 2, y + height // 2)
        if _inside(panel, center, inflate=16):
            continue
        rank = _hash01(x // BACKDROP_TILE, y // BACKDROP_TILE, 21)
        candidates.append((rank, center))
    candidates.sort()
    chosen: list[tuple[int, int]] = []
    for _rank, center in candidates:
        if len(chosen) >= MAX_TORCHES:
            break
        if any(
            math.dist(center, other) < TORCH_SPACING for other in chosen
        ):
            continue
        chosen.append(center)
    return tuple(chosen)


def _torches(
    tiles: tuple[BackdropTile, ...],
    panel: Rect,
    now_ms: int,
    *,
    reduced_motion: bool,
) -> tuple[BackdropTorch, ...]:
    """Hash-ranked wall torches, kept out of the panel entirely.

    Candidates are wall tiles whose center clears the panel
    (inflated, so glow never spills behind text); a greedy pass
    in hash order enforces spacing and the cap. Flicker is two
    slow incommensurate sines per torch — a gentle breathing,
    well under flicker rates — and steady under reduced motion.
    """
    chosen = _torch_centers(tiles, panel)
    torches = []
    for index, center in enumerate(chosen):
        if reduced_motion:
            glow_radius, glow_alpha = 54, 34
            flame_alpha, flame_height = 190, 11
        else:
            wave = (
                0.65 * math.sin(now_ms / 640.0 + index * 2.39)
                + 0.35 * math.sin(now_ms / 271.0 + index * 5.11)
            )  # -1..1, slow
            glow_radius = 54 + round(6 * wave)
            glow_alpha = round(34 + (MAX_TORCH_GLOW_ALPHA - 34) * wave)
            glow_alpha = max(20, min(MAX_TORCH_GLOW_ALPHA, glow_alpha))
            flame_alpha = round(190 + 40 * wave)
            flame_height = 11 + round(2 * wave)
        torches.append(
            BackdropTorch(
                center=center,
                glow_radius=glow_radius,
                glow_alpha=glow_alpha,
                flame_alpha=max(0, min(255, flame_alpha)),
                flame_height=flame_height,
            )
        )
    return tuple(torches)


def _fog(
    board_width: int,
    board_height: int,
    now_ms: int,
    *,
    reduced_motion: bool,
) -> tuple[FogBank, ...]:
    """Slow fog banks drifting across the frame, under the panel.

    Each bank crosses the board over ~90s with wrap-around and a
    gentle vertical sway; alpha is capped so fog only ever
    softens the silhouette. Reduced motion rests every bank at
    its scatter point with steady alpha.
    """
    banks = []
    for index in range(FOG_COUNT):
        phase = _hash01(index, 0, 31)
        base_y = _hash01(index, 0, 32)
        radii = (
            150 + round(80 * _hash01(index, 0, 33)),
            26 + round(18 * _hash01(index, 0, 34)),
        )
        alpha = 10 + round(
            (MAX_FOG_ALPHA - 10) * _hash01(index, 0, 35)
        )
        if reduced_motion:
            x = phase * board_width
            y = (0.12 + 0.76 * base_y) * board_height
        else:
            drift = (phase + now_ms / 90000.0) % 1.0
            # Travel a little past both edges so banks enter and
            # leave instead of popping at the wrap.
            x = -radii[0] + drift * (board_width + 2 * radii[0])
            y = (0.12 + 0.76 * base_y) * board_height + 10 * math.sin(
                now_ms / 5200.0 + index * 1.93
            )
        banks.append(
            FogBank(
                center=(round(x), round(y)),
                radii=radii,
                alpha=max(0, min(MAX_FOG_ALPHA, alpha)),
            )
        )
    return tuple(banks)


def title_backdrop(
    board_size: tuple[int, int],
    panel: Rect,
    now_ms: int,
    *,
    reduced_motion: bool = False,
) -> TitleBackdrop:
    """Full backdrop for one frame: tiles, torches, fog.

    Deterministic in ``(board_size, panel, now_ms)``; under
    reduced motion it is identical for every ``now_ms``.
    """
    board_width, board_height = board_size
    tiles = backdrop_tiles(board_width, board_height)
    return TitleBackdrop(
        tiles=tiles,
        torches=_torches(
            tiles, panel, now_ms, reduced_motion=reduced_motion
        ),
        fog=_fog(
            board_width, board_height, now_ms,
            reduced_motion=reduced_motion,
        ),
    )


def blend(foreground: Color, background: Color, alpha: int) -> Color:
    """``foreground`` at ``alpha`` (0..255) over ``background``."""
    fraction = max(0, min(255, alpha)) / 255.0
    return tuple(  # type: ignore[return-value]
        round(back + (fore - back) * fraction)
        for fore, back in zip(foreground, background, strict=True)
    )


def interior_worst_case(
    panel_background: Color, tile_colors: dict[str, Color]
) -> Color:
    """Brightest panel color the interior trace can produce.

    Blends each kind's color over the panel background at its
    alpha cap and returns the one with the highest channel sum —
    the worst case menu text could ever sit on because of the
    backdrop. Tests pin its contrast against every menu text
    color in both palettes.
    """
    blended = [
        blend(color, panel_background, INTERIOR_ALPHAS[kind])
        for kind, color in tile_colors.items()
        if kind in INTERIOR_ALPHAS
    ]
    if not blended:
        return panel_background
    return max(blended, key=sum)
