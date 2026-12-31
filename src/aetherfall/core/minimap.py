"""Minimap presentation math: framed panel, shape markers, pulse.

Pure and headless (no pygame import), like the rest of ``core/``:
``sprites.draw_minimap`` renders what this module resolves and
``main.draw`` only passes the current biome / clock / accessibility
preferences in. Nothing here reads or writes game state, consumes
RNG, or is saved, so a seed's layout, spawns, and outcomes can
never shift because the map panel got prettier.

Design rules the math enforces:

* Identity by shape, never color alone. Every marker kind has a
  distinct silhouette: hero = filled diamond, stairs = ``>``
  chevron, door = square outline, healing shrine = up triangle,
  ward shrine = down triangle, boss = hollow eight-point star,
  live trap = X, spent trap/shrine = dot / thin hollow triangle,
  revealed secret door = hollow diamond (never before discovery),
  aether font = trapezoid basin (explored only, and only while
  unspent — a spent font is inert scenery and, like an opened
  chest, drops off the map entirely).
  Marker colors still come from ``core/palette.py`` (default and
  colorblind sets), so shape and hue+brightness agree. The help
  overlay's legend (``MINIMAP_LEGEND_LINES``) names these same
  shapes, never colors, for the same reason.
* The panel is a framed plate: a biome-tinted outer border, a
  darker inner hairline, and bright corner ticks. The tint is a
  blend toward the biome accent, luminance-normalised so every
  biome's border keeps the same contrast against the panel in
  both palettes (the colorblind palette blends less, staying
  nearer the neutral border); the biome is also named in the
  panel label, so the tint is never the only cue. Large text
  thickens the frame, brightens the border/label, and widens the
  label strip instead of squeezing bigger glyphs into the old one.
* Explored vs visible contrast is preserved (and widened under
  large text): visible tiles are always the brighter pair, walls
  always brighter than floors, and unexplored tiles stay
  panel-dark — the caller still decides what is explored.
* The hero diamond pulses gently at well under 1 Hz
  (``HERO_PULSE_PERIOD_MS``); reduced motion pins it at its
  steady radius. The pulse only changes the marker's radius by
  one pixel — the hero tile itself never moves.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.biomes import BIOMES, Biome, apply_tint
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_HIGH_CONTRAST,
    normalize_palette,
)

Color = tuple[int, int, int]
Point = tuple[int, int]
Rect = tuple[int, int, int, int]

# Layout: 3px per tile (unchanged), a label strip on top, and a
# small pad around the tile field inside the frame. Large text
# gets a taller label strip; the tile field never moves sideways,
# so HUD text beside the panel keeps its tested clearance.
MINIMAP_SCALE = 3
MINIMAP_PAD = 4
MINIMAP_LABEL_STRIP = 18
MINIMAP_LABEL_STRIP_LARGE = 24

# Panel / tile colors. The default set is the pre-polish palette,
# pixel for pixel; large text widens the explored/visible gap and
# brightens the frame/label for the black large-text HUD.
COLOR_PANEL: Color = (16, 16, 26)
COLOR_BORDER: Color = (90, 86, 120)
COLOR_FLOOR: Color = (70, 74, 110)
COLOR_WALL: Color = (110, 104, 150)
COLOR_VISIBLE_FLOOR: Color = (120, 130, 190)
COLOR_VISIBLE_WALL: Color = (175, 168, 220)
COLOR_FLOOR_LARGE: Color = (52, 56, 92)
COLOR_WALL_LARGE: Color = (96, 92, 140)
COLOR_VISIBLE_FLOOR_LARGE: Color = (140, 152, 215)
COLOR_VISIBLE_WALL_LARGE: Color = (200, 194, 240)
COLOR_LABEL_LARGE: Color = (225, 222, 245)

# Hero pulse: one full breath every 1.6s (0.625 Hz, safely under
# the 1 Hz photosensitivity guidance), radius 3px..4px. Reduced
# motion holds the 3px steady radius.
HERO_PULSE_PERIOD_MS = 1600
HERO_RADIUS_STEADY = 3
HERO_RADIUS_MAX = 4

# Marker silhouettes, keyed by the marker names ``draw_minimap``
# renders. All values distinct — that is the point, and a test
# pins it so a future marker cannot quietly reuse a shape.
MARKER_SHAPES: dict[str, str] = {
    "hero": "filled_diamond",
    "stairs": "chevron_right",
    "door": "square_outline",
    "shrine": "triangle_up",
    "ward_shrine": "triangle_down",
    "forge_shrine": "anvil_outline",
    "god_shrine": "pentagon_outline",
    "boss": "star_outline",
    "forge": "hexagon_outline",
    "trap": "x",
    "trap_spent": "dot",
    "secret": "hollow_diamond",

    "campfire": "kite_outline",
    "seasonal": "octagon_outline",
    "aether_font": "basin_outline",
    "bounty": "crosshair",
    "tinker": "hammer_outline",
    "portal": "hourglass_outline",
    "cartographer": "compass_outline",
    "alchemist": "flask_outline",
    "beastmaster": "claw_outline",
    "jeweler": "gem_outline",
    "wishing_well": "droplet_outline",
}

# Help-overlay legend for the panel, ported from
# feat/minimap-polish-2 and rewritten for the framed-panel
# generation's shapes (the branch's text described the old
# renderer: ring hero, ``+`` stairs, diamond boss). Shape-first,
# like the markers themselves: every line names silhouettes, not
# colors, so it stays true in the colorblind palette; the one
# state word is "gray" because spent markers are drawn gray/thin
# in every palette. A test pins each shape word against
# ``MARKER_SHAPES`` so the legend cannot drift from the renderer.
MINIMAP_LEGEND_LINES = (
    "Map (explored only): diamond = you, > = stairs, star = boss, crosshair = bounty, drop = well,",
    "square = door, filled = chest, X = trap, dot = spent trap, hammer = tinker, ring = merchant,",
    "circle = wanderer, compass = cartographer, octagon = offering, flask = alchemist, claw = beastmaster,",
    "gem = jeweler. Triangles: heal up, ward down; pentagon = god shrine, basin = font, kite = campfire,",
    "hexagon = forge, anvil = forge shrine, hourglass = portal, hollow diamond = secret; gray = spent.",
)

# Short biome tags for the panel label ("MAP·EMBER"): the full
# biome name already appears in the log/help, and the short tag
# fits the panel at both text sizes.
_BIOME_TAGS: dict[str, str] = {
    "stone_crypt": "CRYPT",
    "mossy_depths": "MOSSY",
    "ember_halls": "EMBER",
    "frost_vault": "FROST",
    "aether_deep": "AETHER",
}


@dataclass(frozen=True)
class MinimapLayout:
    """Resolved panel geometry for one rect + text size."""

    rect: Rect
    inner_rect: Rect  # hairline frame, inset inside the border
    tile_origin: Point  # pixel of tile (0, 0)'s top-left corner
    tile_area: Rect  # the explored-tile field
    label_pos: Point
    frame_width: int  # outer border thickness
    corner_ticks: tuple[tuple[Point, Point], ...]  # (h, v) per corner


def label_strip(large_text: bool = False) -> int:
    """Height of the label strip above the tile field."""
    return MINIMAP_LABEL_STRIP_LARGE if large_text else MINIMAP_LABEL_STRIP


def panel_rect(
    grid_width: int,
    grid_height: int,
    screen_width: int,
    hud_top: int,
    *,
    large_text: bool = False,
) -> Rect:
    """Minimap panel rect in the HUD's top-right corner.

    Sized from the grid at ``MINIMAP_SCALE`` pixels per tile plus
    the label strip and padding, anchored so it never covers the
    log lines on the left of the HUD. Large text only grows the
    panel downward into the HUD's spare rows (the HP bar below it
    shifts with it), never sideways into the text column.
    """
    width = grid_width * MINIMAP_SCALE + 2 * MINIMAP_PAD
    height = (
        grid_height * MINIMAP_SCALE + label_strip(large_text) + MINIMAP_PAD
    )
    return (screen_width - width - 6, hud_top + 4, width, height)


def layout(
    rect: Rect,
    grid_width: int,
    grid_height: int,
    *,
    large_text: bool = False,
) -> MinimapLayout:
    """Frame/label/tile geometry inside ``rect``.

    The inner hairline sits just inside the outer border (2px,
    3px under large text): clear of the tile field on every side
    (tiles start at ``MINIMAP_PAD``), so the frame never paints
    over explored geometry. Corner ticks are short bright L
    strokes just inside each corner.
    """
    left, top, width, height = rect
    origin = (left + MINIMAP_PAD, top + label_strip(large_text))
    tile_area = (
        origin[0],
        origin[1],
        grid_width * MINIMAP_SCALE,
        grid_height * MINIMAP_SCALE,
    )
    frame_width = 3 if large_text else 2
    inset = frame_width
    inner = (
        left + inset,
        top + inset,
        width - 2 * inset,
        height - 2 * inset,
    )
    tick = 5
    corners = (
        (left + inset, top + inset, 1, 1),
        (left + width - inset - 1, top + inset, -1, 1),
        (left + inset, top + height - inset - 1, 1, -1),
        (left + width - inset - 1, top + height - inset - 1, -1, -1),
    )
    corner_ticks = tuple(
        (
            ((x, y), (x + dx * tick, y)),
            ((x, y), (x, y + dy * tick)),
        )
        for x, y, dx, dy in corners
    )
    # Flatten to plain segments: (start, end) pairs, two per corner.
    segments = tuple(
        segment for pair in corner_ticks for segment in pair
    )
    return MinimapLayout(
        rect=rect,
        inner_rect=inner,
        tile_origin=origin,
        tile_area=tile_area,
        label_pos=(left + MINIMAP_PAD, top + (4 if large_text else 2)),
        frame_width=frame_width,
        corner_ticks=segments,
    )


def tile_center(origin: Point, position: Point) -> Point:
    """Pixel center of one tile's minimap cell."""
    return (
        origin[0] + position[0] * MINIMAP_SCALE + MINIMAP_SCALE // 2,
        origin[1] + position[1] * MINIMAP_SCALE + MINIMAP_SCALE // 2,
    )


def minimap_label(biome: Biome | str | None) -> str:
    """Panel label naming the biome, so tint is never alone.

    ``"MAP"`` when no biome is given (older callers/tests); the
    short tag keeps the label inside the panel at both the normal
    and large-text font sizes.
    """
    key = biome.key if isinstance(biome, Biome) else biome
    tag = _BIOME_TAGS.get(key or "")
    return f"MAP·{tag}" if tag else "MAP"


def _resolve_biome(biome: Biome | str | None) -> Biome | None:
    if isinstance(biome, Biome):
        return biome
    for candidate in BIOMES:
        if candidate.key == biome:
            return candidate
    return None


def relative_luminance(color: Color) -> float:
    """WCAG relative luminance of an sRGB color, 0..1."""

    def linear(channel: int) -> float:
        value = channel / 255.0
        return (
            value / 12.92
            if value <= 0.04045
            else ((value + 0.055) / 1.055) ** 2.4
        )

    red, green, blue = (linear(channel) for channel in color)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: Color, second: Color) -> float:
    """WCAG contrast ratio between two colors, 1..21."""
    lighter = max(relative_luminance(first), relative_luminance(second))
    darker = min(relative_luminance(first), relative_luminance(second))
    return (lighter + 0.05) / (darker + 0.05)


def _blend(first: Color, second: Color, fraction: float) -> Color:
    fraction = max(0.0, min(1.0, fraction))
    return tuple(  # type: ignore[return-value]
        round(a + (b - a) * fraction)
        for a, b in zip(first, second, strict=True)
    )


def _scale(color: Color, factor: float) -> Color:
    return tuple(  # type: ignore[return-value]
        max(0, min(255, round(channel * factor))) for channel in color
    )


def biome_border_color(
    biome: Biome | str | None,
    *,
    palette: str = "default",
    large_text: bool = False,
) -> Color:
    """Biome-tinted frame border with panel contrast preserved.

    The neutral border takes the biome's wall tint, then blends
    toward the biome accent (less in the colorblind palette, so
    the frame stays near-neutral there and cannot be confused
    with a marker hue). The result is luminance-normalised to the
    neutral border's luminance — brighter under large text — so
    every biome's frame reads at the same strength against the
    dark panel; only its hue says which biome it is, and the
    panel label says it in words.
    """
    resolved = _resolve_biome(biome)
    if resolved is None:
        base = COLOR_BORDER
    else:
        tinted = apply_tint(COLOR_BORDER, resolved.wall_tint)
        colorblind = normalize_palette(palette) == PALETTE_COLORBLIND
        if resolved.accent is not None:
            tinted = _blend(
                tinted, resolved.accent, 0.22 if colorblind else 0.38
            )
        if colorblind:
            # Pull the whole tint back toward the neutral border,
            # so the frame hue stays muted in this palette even
            # where the biome's wall tint alone would drift far.
            tinted = _blend(tinted, COLOR_BORDER, 0.35)
        base = tinted
    target = relative_luminance(COLOR_BORDER)
    if large_text:
        target = relative_luminance(_scale(COLOR_BORDER, 1.45))
    luminance = relative_luminance(base)
    if luminance <= 0:
        return base
    # Luminance scales roughly with the square of the channel
    # scale in this range; one correction step lands close, and
    # the contrast test pins the result rather than the algebra.
    factor = math.sqrt(target / luminance)
    adjusted = _scale(base, factor)
    luminance = relative_luminance(adjusted)
    if luminance > 0:
        adjusted = _scale(adjusted, math.sqrt(target / luminance))
    return adjusted


def frame_colors(
    biome: Biome | str | None,
    *,
    palette: str = "default",
    large_text: bool = False,
) -> tuple[Color, Color, Color, Color]:
    """(border, hairline, corner tick, label) colors for the frame.

    Hairline and ticks derive from the border, so they follow the
    biome tint automatically; the label is the border brightened
    (near-white under large text) so the biome tag stays legible.
    """
    if normalize_palette(palette) == PALETTE_HIGH_CONTRAST:
        # No biome tint: white frame/ticks/label on the black panel.
        return (255, 255, 255), (255, 255, 255), (255, 255, 0), (255, 255, 255)
    border = biome_border_color(
        biome, palette=palette, large_text=large_text
    )
    hairline = _scale(border, 0.55)
    tick = _scale(border, 1.5)
    label = COLOR_LABEL_LARGE if large_text else _scale(border, 1.35)
    return border, hairline, tick, label


def tile_color(
    *,
    is_floor: bool,
    visible: bool,
    large_text: bool = False,
    palette: str = "default",
) -> Color:
    """Explored-tile color: visible brighter, walls above floors.

    The ordering panel < explored floor < explored wall <
    visible floor < visible wall holds in both text sizes (a
    test pins the luminance ladder), so memory geometry and the
    current view never swap readability.
    """
    if normalize_palette(palette) == PALETTE_HIGH_CONTRAST:
        # Black floors, white walls; explored memory is dimmer but
        # still far from the panel/floor black.
        if visible:
            return (0, 0, 0) if is_floor else (255, 255, 255)
        return (64, 64, 64) if is_floor else (192, 192, 192)
    if large_text:
        if visible:
            return COLOR_VISIBLE_FLOOR_LARGE if is_floor else COLOR_VISIBLE_WALL_LARGE
        return COLOR_FLOOR_LARGE if is_floor else COLOR_WALL_LARGE
    if visible:
        return COLOR_VISIBLE_FLOOR if is_floor else COLOR_VISIBLE_WALL
    return COLOR_FLOOR if is_floor else COLOR_WALL


def hero_marker_radius(
    now_ms: int, *, reduced_motion: bool = False
) -> int:
    """Hero diamond radius in px: a gentle ≤1 Hz breath, or steady.

    A pure sine of the animation clock (no RNG): 3px at the
    trough, 4px at the crest, one cycle per
    ``HERO_PULSE_PERIOD_MS``. Reduced motion pins the steady
    radius at every clock value.
    """
    if reduced_motion:
        return HERO_RADIUS_STEADY
    angle = 2.0 * math.pi * (now_ms % HERO_PULSE_PERIOD_MS) / HERO_PULSE_PERIOD_MS
    # Crest at a quarter period; round to whole pixels so the
    # diamond steps 3 -> 4 -> 3 instead of shimmering.
    pulse = 0.5 + 0.5 * math.sin(angle)
    return HERO_RADIUS_STEADY + round(
        (HERO_RADIUS_MAX - HERO_RADIUS_STEADY) * pulse
    )


def marker_points(kind: str, center: Point, radius: int) -> tuple[Point, ...]:
    """Polygon/polyline points for one marker silhouette.

    ``radius`` is the marker's half-extent in px. Shapes:
    hero/boss/shrine/ward/door return closed polygons (the
    renderer fills or outlines them), stairs returns the open
    ``>`` chevron polyline, trap returns the X as two segments'
    endpoints (four points, drawn as two lines), and trap_spent
    returns just the center (a dot). Unknown kinds raise
    ``ValueError`` so a typo cannot silently draw nothing.
    """
    cx, cy = center
    r = max(1, radius)
    if kind in ("hero", "secret"):
        # Same diamond outline; the renderer fills the hero's and
        # leaves a revealed secret door's hollow.
        return ((cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy))
    if kind == "stairs":
        return ((cx - r + 1, cy - r), (cx + r, cy), (cx - r + 1, cy + r))
    if kind == "door":
        return (
            (cx - r, cy - r),
            (cx + r, cy - r),
            (cx + r, cy + r),
            (cx - r, cy + r),
        )
    if kind == "chest":
        # Square like the door, but the renderer fills it and adds
        # a lid line + clasp, so a boss chest never reads as a door.
        return (
            (cx - r, cy - r),
            (cx + r, cy - r),
            (cx + r, cy + r),
            (cx - r, cy + r),
        )
    if kind == "shrine":
        return ((cx, cy - r), (cx + r, cy + r - 1), (cx - r, cy + r - 1))
    if kind == "ward_shrine":
        return ((cx, cy + r), (cx + r, cy - r + 1), (cx - r, cy - r + 1))
    if kind == "god_shrine":
        # Pentagon: distinct from hero diamond, shrine triangles,
        # door square, and boss star by silhouette alone.
        return tuple(
            (
                cx + round(r * math.cos(-math.pi / 2 + index * 2 * math.pi / 5)),
                cy + round(r * math.sin(-math.pi / 2 + index * 2 * math.pi / 5)),
            )
            for index in range(5)
        )
    if kind == "boss":
        # Eight-point star: alternating outer/inner vertices,
        # starting at the top point. Hollow in the renderer, so
        # it never reads as the hero's filled diamond.
        points = []
        for index in range(16):
            angle = -math.pi / 2 + index * math.pi / 8
            extent = r if index % 2 == 0 else max(2, round(r * 0.55))
            points.append(
                (
                    cx + round(extent * math.cos(angle)),
                    cy + round(extent * math.sin(angle)),
                )
            )
        return tuple(points)
    if kind == "forge":
        # Flat-top hexagon outline: an anvil head seen from above,
        # distinct from the door square and shrine triangles.
        return tuple(
            (
                cx + round(r * math.cos(math.radians(60 * index))),
                cy + round(r * math.sin(math.radians(60 * index))),
            )
            for index in range(6)
        )
    if kind == "trap":
        return (
            (cx - r, cy - r),
            (cx + r, cy + r),
            (cx - r, cy + r),
            (cx + r, cy - r),
        )
    if kind == "campfire":
        # Kite outline: a campfire's flame teardrop, distinct from
        # every other marker silhouette (filled center while ready
        # in the renderer). Tall point up, shoulders, narrow base.
        return (
            (cx, cy - r),
            (cx + max(1, round(r * 0.7)), cy + max(1, round(r * 0.3))),
            (cx, cy + r),
            (cx - max(1, round(r * 0.7)), cy + max(1, round(r * 0.3))),
        )
    if kind == "aether_font":
        # Basin outline: a font bowl — wide rim, narrow foot —
        # distinct from the door square, shrine triangles, forge
        # hexagon, and campfire kite by silhouette alone.
        foot = max(1, round(r * 0.55))
        return (
            (cx - r, cy - r),
            (cx + r, cy - r),
            (cx + foot, cy + r),
            (cx - foot, cy + r),
        )
    if kind == "forge_shrine":
        # Anvil outline: a wide flat striking face stepping in to
        # a narrow waist, then flaring to the base — distinct
        # from the forge room's hexagon and every other marker
        # silhouette.
        bar = max(1, round(r * 0.35))
        waist = max(1, round(r * 0.35))
        base = max(1, round(r * 0.7))
        return (
            (cx - r, cy - r),
            (cx + r, cy - r),
            (cx + r, cy - r + bar),
            (cx + waist, cy),
            (cx + base, cy + r),
            (cx - base, cy + r),
            (cx - waist, cy),
            (cx - r, cy - r + bar),
        )
    if kind == "tinker":
        # Hammer outline: a wide head bar across the top stepping
        # in to a narrow handle — the tinker's tool, distinct from
        # the anvil (forge shrine), hexagon (forge room), and every
        # other marker silhouette.
        bar = max(1, round(r * 0.4))
        grip = max(1, round(r * 0.3))
        return (
            (cx - r, cy - r),
            (cx + r, cy - r),
            (cx + r, cy - r + bar),
            (cx + grip, cy - r + bar),
            (cx + grip, cy + r),
            (cx - grip, cy + r),
            (cx - grip, cy - r + bar),
            (cx - r, cy - r + bar),
        )
    if kind == "portal":
        # Hourglass outline: two triangles point-to-point — the
        # folded-space gate, distinct from the forge hexagon,
        # the tinker's hammer, and every other silhouette. The
        # polygon traces top edge, diagonal, bottom edge,
        # diagonal, so the outline crosses at the waist.
        return (
            (cx - r, cy - r),
            (cx + r, cy - r),
            (cx - r, cy + r),
            (cx + r, cy + r),
        )
    if kind == "cartographer":
        # Compass outline: a four-point rose — long cardinal
        # points with concave waists between them, the
        # mapmaker's star, distinct from the boss's eight-point
        # star (rounder, hollow) and the hero's plain diamond.
        waist = max(1, round(r * 0.3))
        return (
            (cx, cy - r),
            (cx + waist, cy - waist),
            (cx + r, cy),
            (cx + waist, cy + waist),
            (cx, cy + r),
            (cx - waist, cy + waist),
            (cx - r, cy),
            (cx - waist, cy - waist),
        )
    if kind == "trap_spent":
        return ((cx, cy),)
    if kind == "alchemist":
        # Flask outline: a narrow neck stepping out to sloped
        # shoulders and a wide round body — the alchemist's
        # vessel, distinct from the aether font's basin (open
        # rim, narrow foot) and every other marker silhouette.
        neck = max(1, round(r * 0.3))
        shoulder = max(1, round(r * 0.35))
        return (
            (cx - neck, cy - r),
            (cx + neck, cy - r),
            (cx + neck, cy - r + shoulder),
            (cx + r, cy + r),
            (cx - r, cy + r),
            (cx - neck, cy - r + shoulder),
        )
    if kind == "beastmaster":
        # Claw slashes: three parallel diagonal strokes — a
        # beast's scratch, returned as three segments' endpoints
        # (six points, drawn pairwise like the trap's X), distinct
        # from every polygon silhouette on the map.
        slant = max(1, r // 3)
        half = max(1, round(r * 0.6))
        slashes: list[Point] = []
        for dx in (-(r - slant), 0, r - slant):
            slashes.append((cx + dx - slant, cy - half))
            slashes.append((cx + dx + slant, cy + half))
        return tuple(slashes)
    if kind == "jeweler":
        # A cut gem: a flat table edge across the top, a girdle
        # kink at the sides, and a single pavilion point at the
        # bottom — five points, distinct from the ward shrine's
        # plain flat-top triangle and the god shrine's pentagon
        # (which comes to its point at the top).
        table = max(1, r // 2)
        kink = max(1, r // 3)
        return (
            (cx - r, cy - table),
            (cx + r, cy - table),
            (cx + r - kink, cy),
            (cx, cy + r),
            (cx - r + kink, cy),
        )
    if kind == "wishing_well":
        # A water drop: a single point at the top swelling
        # into a round belly — the well's water, distinct from
        # the gem (point at the bottom, flat top) and every
        # other silhouette.
        half = max(1, r // 2)
        third = max(1, r // 3)
        return (
            (cx, cy - r),
            (cx + half, cy - third),
            (cx + r, cy + third),
            (cx + half, cy + r),
            (cx - half, cy + r),
            (cx - r, cy + third),
            (cx - half, cy - third),
        )
    if kind == "bounty":
        # Crosshair: four inward ticks at the cardinal points,
        # returned as four segments' endpoints (eight points,
        # drawn pairwise like the trap's X). A hunter's mark —
        # no terrain silhouette looks anything like it.
        inner = max(1, r - max(1, r // 2))
        return (
            (cx, cy - r), (cx, cy - inner),
            (cx + r, cy), (cx + inner, cy),
            (cx, cy + r), (cx, cy + inner),
            (cx - r, cy), (cx - inner, cy),
        )
    if kind == "seasonal":
        # Octagon outline: the seasonal offering, distinct from
        # the god shrine's pentagon, door square, shrine
        # triangles, and hero diamond.
        return tuple(
            (
                cx + round(r * math.cos(math.radians(45 * index + 22.5))),
                cy + round(r * math.sin(math.radians(45 * index + 22.5))),
            )
            for index in range(8)
        )
    raise ValueError(f"unknown minimap marker kind: {kind!r}")
