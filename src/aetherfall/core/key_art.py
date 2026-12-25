"""Pure layout/spec math for code-generated key art.

Everything here is data and arithmetic only (no pygame), mirroring
the headless-core / renderer split used elsewhere: this module says
*which* assets exist, at what sizes, and where their pieces sit;
``aetherfall.key_art_render`` draws them from the real game sprites
and ``tools/generate_key_art.py`` exports the PNGs.

All art is original geometry drawn in code (the game's own sprite
tiles, upscaled crisply) — no external art, fonts beyond the system
font the game already uses, or copied assets. Capsule sizes follow
the store specs recorded in the distribution notes (Steam main
capsule 1232x706, header 920x430, vertical 748x896; itch.io cover
630x500); re-check store templates before an actual submission.
Capsules carry the title only — no taglines, scores, or badges —
which is what store capsule rules allow.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict


class CapsuleLayout(TypedDict):
    """Placement fractions returned by :func:`capsule_layout`."""

    title_center: tuple[float, float]
    title_max_width: float
    hero_center: tuple[float, float]
    boss_center: tuple[float, float]
    sprite_height: float
    subtitle: bool

TITLE = "AETHERFALL"
SUBTITLE = "A TURN-BASED TACTICAL ROGUELITE"

# Icon sizes cover favicon/taskbar (16-64), app stores and desktop
# shortcuts (128-512). Every size is rendered from the same
# composition, simplified automatically at small sizes.
ICON_SIZES = (16, 32, 48, 64, 128, 256, 512)

LOGO_SIZE = (1600, 520)
CAPSULE_MAIN = (1232, 706)  # Steam main capsule
CAPSULE_HEADER = (920, 430)  # Steam header capsule
CAPSULE_VERTICAL = (748, 896)  # Steam vertical capsule
ITCH_COVER = (630, 500)  # itch.io cover (315:250)


@dataclass(frozen=True)
class AssetSpec:
    """One exported PNG: file name, pixel size, and asset kind."""

    filename: str
    width: int
    height: int
    kind: str  # "icon" | "logo" | "capsule" | "cover"


def asset_specs() -> tuple[AssetSpec, ...]:
    """Every asset the generator exports, in stable order."""
    specs = [
        AssetSpec(f"icon-{size}.png", size, size, "icon")
        for size in ICON_SIZES
    ]
    specs += [
        AssetSpec("logo.png", *LOGO_SIZE, "logo"),
        AssetSpec("capsule-main-1232x706.png", *CAPSULE_MAIN, "capsule"),
        AssetSpec(
            "capsule-header-920x430.png", *CAPSULE_HEADER, "capsule"
        ),
        AssetSpec(
            "capsule-vertical-748x896.png", *CAPSULE_VERTICAL, "capsule"
        ),
        AssetSpec("itch-cover-630x500.png", *ITCH_COVER, "cover"),
    ]
    return tuple(specs)


def is_small_icon(size: int) -> bool:
    """Small icons drop fine detail so the hero silhouette reads."""
    return size <= 48


def hero_height_for_icon(size: int) -> int:
    """Hero sprite height (px) inside a square icon of ``size``."""
    fraction = 0.82 if is_small_icon(size) else 0.72
    return max(8, round(size * fraction))


def capsule_layout(width: int, height: int) -> CapsuleLayout:
    """Placement fractions for a capsule/cover of ``width``x``height``.

    Returns centers as ``(x_fraction, y_fraction)`` plus sprite
    heights as a fraction of the canvas height, so one composition
    serves landscape, header, vertical, and itch shapes. Vertical
    canvases stack title over the duel; landscape puts the title in
    the upper third with hero and boss flanking below it.
    """
    if width <= 0 or height <= 0:
        raise ValueError("capsule size must be positive")
    if height > width:  # vertical capsule
        return {
            "title_center": (0.5, 0.16),
            "title_max_width": 0.88,
            "hero_center": (0.30, 0.74),
            "boss_center": (0.72, 0.68),
            "sprite_height": 0.38,
            "subtitle": False,
        }
    if width / height > 2.0:  # wide header capsule
        return {
            "title_center": (0.5, 0.34),
            "title_max_width": 0.72,
            "hero_center": (0.13, 0.62),
            "boss_center": (0.88, 0.58),
            "sprite_height": 0.52,
            "subtitle": False,
        }
    return {
        "title_center": (0.5, 0.24),
        "title_max_width": 0.84,
        "hero_center": (0.20, 0.70),
        "boss_center": (0.81, 0.66),
        "sprite_height": 0.42,
        "subtitle": width <= 700,  # itch cover may carry the subtitle
    }


def ember_positions(
    count: int, width: int, height: int, *, seed: int = 1234
) -> tuple[tuple[int, int, int], ...]:
    """Deterministic ember specks ``(x, y, radius)`` for a canvas.

    A tiny LCG keeps the art byte-stable across runs and machines
    without touching the game's RNG streams or seeds.
    """
    if count < 0 or width <= 0 or height <= 0:
        raise ValueError("ember field needs a positive canvas")
    state = (seed * 2654435761) & 0xFFFFFFFF or 1
    points = []
    for _ in range(count):
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        x = state % width
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        y = state % height
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        radius = 1 + state % 3
        points.append((x, y, radius))
    return tuple(points)


def backdrop_tile_is_wall(column: int, row: int, columns: int, rows: int) -> bool:
    """Deterministic dungeon-silhouette pattern for art backdrops.

    Border walls plus hash-placed interior clusters, with the middle
    kept as open floor so foreground sprites/title sit on ground,
    not inside a wall. Pure function of coordinates.
    """
    if column <= 0 or row <= 0 or column >= columns - 1 or row >= rows - 1:
        return True
    center_x, center_y = columns / 2, rows / 2
    if abs(column - center_x) < columns * 0.30 and abs(row - center_y) < rows * 0.34:
        return False
    hashed = (column * 374761393 + row * 668265263) & 0xFFFFFFFF
    hashed = (hashed ^ (hashed >> 13)) & 0xFFFFFFFF
    return hashed % 100 < 34
