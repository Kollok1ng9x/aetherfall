"""Sprite tiles drawn in code, with a shapes fallback.

Every sprite here is original geometry (polygons, lines, circles)
drawn with pygame primitives — no external art assets, nothing copied.
Each hero/enemy/item/stairs tile has a distinct silhouette or glyph so
the board stays readable by shape, not color alone, and status/boss/
target markers are drawn on top in both modes.

Palettes: every draw function accepts ``palette`` (``"default"`` or
``"colorblind"``, see ``core/palette.py``). The default palette keeps
data-file colors exactly; the colorblind palette remaps hero/enemy/
item/trap/status/boss/target/minimap colors to a hue+brightness set
that stays distinguishable under common color-vision deficiencies,
on top of the silhouettes/glyphs/labels that never rely on color.
Elite enemies additionally get a star marker + ring in both modes
and both palettes, blink scrolls have their own sprite/glyph, locked
doors draw as a barred door with a keyhole (``+`` glyph in shapes),
brass keys have their own sprite/glyph, frozen fighters get a
snowflake marker, the venom viper coils with a forked tongue and
venom drop, and healing shrines draw as a stone altar with a
glowing orb (``&`` glyph in shapes) and ward shrines as a shield
(``§`` glyph); spent shrines are dimmed and cracked, orb/shield gone.
Smoke bombs draw as a canister under a cloud of puffs (``~`` glyph).

Pseudo-3D depth (0.15.0, see ``core/visuals.py``): in the sprites
renderer, walls are extruded inside their tile (lit top face,
darker front/side), floors are beveled, and fighters/items/shrines
cast a soft drop shadow offset down-right from one upper-left
light. Torch lighting dims visible tiles toward the view edge
under a vignette (markers are drawn above it in ``main.draw``),
and fighters bob/lunge/flash with floating damage numbers and a
death ghost — all rendering-only. Since 0.19.0 fighters also slide
between tiles and hero damage shakes the board (math in
core/motion.py); the shapes fallback keeps flat tiles and no
lighting/biome tint, but gets the same slide/lunge/flash/floating
numbers so combat reads identically. Depth biomes (0.18.0, core/biomes.py)
tint floor/wall tiles per two-floor band in the sprites renderer
only; the biome is named in the log/help, never color alone, and
fighter/item/marker colors are never tinted. Stone & glow (0.20.0):
floors/walls get deterministic per-tile texture variants (cracks,
pebbles, flagstone seams, chipped wall tops, a darker brick) whose
shades derive from the tile color, so biome tint, torch light, and
dimmed memory apply automatically; visible items, stairs, and ready
shrines sit in a soft pulsing glow (steady under reduced motion,
never from memory); overlay/menu/death panels are beveled with
corner rivets and the HUD gains an HP bar beside the numeric HP.
Ambient depth (0.21.0): floors darken toward explored neighbouring
walls (ambient occlusion, deeper in corners, capped alpha) and dust
motes drift in the torchlight on visible tiles only. Biome tile
decals (core/tile_texture.py): sparse hash-placed, shape-coded
cracks/rubble, moss, ember seams, frost rime, and aether veins on
floors and walls, denser and larger as depth wear grows, blended
over the tile color so lighting/memory carry through; shapes and
high-contrast tiles stay clean. Richer sprites:
hero/enemies/boss carry palette-derived shading (rim light, folds,
facets, distinguishing features per type — fangs, ribs, sigils,
pauldrons, scale diamonds) and items carry glints and material
shading; every shade derives from the palette color, so silhouettes
and the colorblind remap are unchanged and shapes mode is untouched.
Per-class hero sprites (math/table in ``core/class_sprites.py``):
Wanderer/Warden/Pyromancer/Shadow/Stormcaller/Ranger/Paladin each
get their own cloak tint and
pattern, body silhouette, headwear, emblem, off-hand prop, signature
weapon, and class-styled dagger/sword/axe tiers; shapes mode keeps
the ``H`` glyph and adds a shape-coded class badge.
motes drift in the torchlight on visible tiles only. The minimap is
a framed panel with a biome-tinted border (biome named in its label)
and shape-first markers — hero filled diamond (gentle pulse, steady
under reduced motion), stairs ``>`` chevron, door square, shrine
triangles, boss hollow star — with the marker/layout math in
``core/minimap.py``.
An enemy's first reveal materializes over ~200ms (fade/rise/scale
plus an expanding shape ring — circle, elite diamond, boss double
octagon — and converging motes in sprites; shapes keeps the
ring/fade/rise, reduced motion is instant; math in
``core/spawn_animation.py``).
Compare before/after by toggling
lighting (F2) / reduced motion (F3) or launching with
``AETHERFALL_RENDERER=shapes`` for the original flat look.

Renderer modes:

* ``sprites`` (default) — the code-drawn tiles below.
* ``shapes`` — the original colored circles/rectangles plus a letter
  glyph per item. Select it with ``AETHERFALL_RENDERER=shapes`` or by
  passing ``renderer="shapes"`` to ``main.draw``.

If sprite drawing ever raises (a bad color from a hand-edited data
file, a future pygame change), the affected tile falls back to shapes
for that frame instead of crashing the game.

Adding a tile: write a ``_draw_<key>_sprite`` function taking
``(screen, fighter_or_item, center, tile)`` and register it in
``_FIGHTER_SPRITES`` / ``_ITEM_SPRITES`` under the data-file key.
Unknown keys get a diamond glyph, so new data-file content renders
before anyone draws it a sprite.
"""

from __future__ import annotations

import math
import os
from functools import lru_cache
from typing import Protocol

import pygame

from aetherfall.core.aether_font import AetherFont
from aetherfall.core.alchemist import Alchemist
from aetherfall.core.beastmaster import Beastmaster
from aetherfall.core.biome_mechanics import BiomeFeature
from aetherfall.core.biomes import BIOMES, Biome, apply_tint
from aetherfall.core.bloom import VIGNETTE_FEATHER_START, vignette_alpha
from aetherfall.core.campfire import CAMPFIRE_GLYPH, Campfire
from aetherfall.core.cartographer import Cartographer
from aetherfall.core.class_sprites import (
    hero_sprite_colors,
    hero_sprite_profile,
    hero_weapon_variant,
)
from aetherfall.core.cloak import cloak_colors
from aetherfall.core.combat import Fighter
from aetherfall.core.companion import COMPANION_GLYPH, PUP_GLYPH
from aetherfall.core.death_dissolve import (
    DISSOLVE_COLS,
    DISSOLVE_ROWS,
    cell_threshold,
    cell_visible,
)
from aetherfall.core.doors import LockedDoor
from aetherfall.core.elites import affix_marker_shapes
from aetherfall.core.endgame import crown_marker_shapes
from aetherfall.core.forge import FORGE_GLYPH, Forge
from aetherfall.core.gambling_chest import GamblersChest
from aetherfall.core.gods import GodShrine
from aetherfall.core.items import Item
from aetherfall.core.jeweler import Jeweler
from aetherfall.core.map_gen import FLOOR, Point, grid_fingerprint
from aetherfall.core.merchant import Merchant
from aetherfall.core.minimap import COLOR_BORDER as _MINIMAP_BORDER
from aetherfall.core.minimap import COLOR_FLOOR as _MINIMAP_FLOOR
from aetherfall.core.minimap import COLOR_PANEL as _MINIMAP_PANEL
from aetherfall.core.minimap import COLOR_VISIBLE_FLOOR as _MINIMAP_VISIBLE_FLOOR
from aetherfall.core.minimap import COLOR_VISIBLE_WALL as _MINIMAP_VISIBLE_WALL
from aetherfall.core.minimap import COLOR_WALL as _MINIMAP_WALL
from aetherfall.core.minimap import (
    MINIMAP_SCALE,
    frame_colors,
    hero_marker_radius,
    marker_points,
    minimap_label,
    panel_rect,
    tile_center,
    tile_color,
)
from aetherfall.core.minimap import layout as minimap_layout
from aetherfall.core.npcs import Npc
from aetherfall.core.palette import (
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    fighter_color,
    item_color,
    normalize_palette,
    semantic_color,
    shrine_color,
    status_color,
    trap_color,
)
from aetherfall.core.portals import PortalPair
from aetherfall.core.sealed_vault import SealedVault
from aetherfall.core.secret_rooms import SecretRoom
from aetherfall.core.shrines import Shrine
from aetherfall.core.spawn_animation import BOSS_INNER_RING, ring_points
from aetherfall.core.status import get_status
from aetherfall.core.status_display import pip_layout
from aetherfall.core.tile_texture import (
    SURFACE_FLOOR,
    SURFACE_WALL_FRONT,
    SURFACE_WALL_TOP,
    TileDecal,
    decal_accent,
    tile_decals,
)
from aetherfall.core.tinker import Tinker
from aetherfall.core.traps import Trap
from aetherfall.core.visuals import (
    AO_CORNER_ALPHA,
    AO_DEPTH_PX,
    ao_strip_alpha,
    floor_bevel,
    hp_bar_band,
    lit_color,
    shade,
    tile_variant,
    torch_flicker,
    wall_faces,
)
from aetherfall.core.wishing_well import WishingWell

RENDERER_SPRITES = "sprites"
RENDERER_SHAPES = "shapes"

COLOR_FLOOR = (38, 38, 52)
COLOR_WALL = (70, 66, 92)
COLOR_UNSEEN = (5, 5, 8)
COLOR_STAIRS = (255, 255, 255)
COLOR_POISON = (110, 230, 110)
COLOR_REGENERATION = (90, 220, 230)
COLOR_STUN = (250, 230, 90)
COLOR_FROZEN = (150, 220, 255)
COLOR_ELITE = (255, 210, 60)
COLOR_OUTLINE = (15, 15, 22)
COLOR_SKIN = (240, 205, 160)
COLOR_STEEL = (205, 215, 230)
COLOR_WOOD = (150, 105, 60)

# Worn-amulet pendant stones on the hero sprite, by amulet key
# (mirrors the data-file colors in data/items.json).
_AMULET_STONE_COLORS = {
    "vitality_amulet": (240, 90, 110),
    "wardstone_amulet": (130, 200, 230),
    "gilded_amulet": (250, 205, 80),
    "briar_amulet": (110, 200, 120),
}
COLOR_GLINT = (255, 252, 240)


# -- richer sprite detail --------------------------------------------------
# Shading helpers for the fighter/item sprites. Every shade derives
# from the sprite's palette color via ``core.visuals.shade``, so the
# colorblind remap carries through automatically and no new hue is
# introduced: detail reads as light/shadow on the same silhouette,
# never as a color-only cue. The upper-left light matches the wall
# faces and drop shadows. All of this is sprites-renderer only; the
# shapes fallback is untouched.


def _lit(color, factor: float = 1.35):
    """Highlight shade of a palette color (clamped per channel)."""
    return shade(color, factor)


def _dark(color, factor: float = 0.55):
    """Shadow shade of a palette color."""
    return shade(color, factor)


def _glint(screen, point) -> None:
    """A 3px sparkle: one bright pixel with short cross arms.

    The classic item/metal glint. Pale warm white in both palettes
    (a luminance cue, not a hue), small enough at 24px tiles to
    read as shine without hiding the silhouette under it.
    """
    x, y = point
    pygame.draw.line(screen, COLOR_GLINT, (x - 2, y), (x + 2, y), 1)
    pygame.draw.line(screen, COLOR_GLINT, (x, y - 2), (x, y + 2), 1)
    pygame.draw.circle(screen, COLOR_GLINT, (x, y), 1)


def _rim_arc(screen, rect, color, width: int = 2) -> None:
    """Upper-left rim light: a lit arc over a round form's top-left."""
    pygame.draw.arc(screen, _lit(color, 1.5), rect, 0.6, 2.6, width)


def _fold_lines(screen, color, lines) -> None:
    """Cloth folds: 1px shadow lines inside a robe/cloak silhouette."""
    for start, end in lines:
        pygame.draw.line(screen, _dark(color, 0.6), start, end, 1)


# SysFont construction scans system fonts (~0.4 ms); the menu and
# large-text HUD asked for the same faces every frame. Cached by
# (size, bold) and validated on each use: a font created before a
# pygame quit is invalid after re-init, so a failed probe rebuilds
# it (and drops text measured/rendered with the dead face).
_SYS_FONTS: dict[tuple[int, bool], pygame.font.Font] = {}
_TEXT_SURFACES: dict[tuple, pygame.Surface] = {}
_TEXT_MEASURES: dict[tuple, int] = {}


def cached_sys_font(size: int, *, bold: bool = False) -> pygame.font.Font:
    """The shared system font for ``size``/``bold``, rebuilt if stale."""
    key = (size, bold)
    font = _SYS_FONTS.get(key)
    if font is not None:
        try:
            font.size("")
        except pygame.error:
            font = None
            _TEXT_SURFACES.clear()
            _TEXT_MEASURES.clear()
    if font is None:
        font = pygame.font.SysFont(None, size, bold=bold)
        _SYS_FONTS[key] = font
    return font


def cached_text(font: pygame.font.Font, text: str, color) -> pygame.Surface:
    """``font.render(text, True, color)``, cached (never mutated).

    Callers must not ``set_alpha`` the result — alpha-animated
    text renders fresh. Bounded; cleared wholesale past the cap.
    """
    key = (font, text, tuple(color))
    surface = _TEXT_SURFACES.get(key)
    if surface is None:
        surface = font.render(text, True, color)
        if len(_TEXT_SURFACES) >= 1024:
            _TEXT_SURFACES.clear()
        _TEXT_SURFACES[key] = surface
    return surface


def cached_text_width(font: pygame.font.Font, text: str) -> int:
    """``font.size(text)[0]``, cached for wrap/fit measurements."""
    key = (font, text)
    width = _TEXT_MEASURES.get(key)
    if width is None:
        width = font.size(text)[0]
        if len(_TEXT_MEASURES) >= 4096:
            _TEXT_MEASURES.clear()
        _TEXT_MEASURES[key] = width
    return width


def resolve_renderer(mode: str | None = None) -> str:
    """Pick the renderer: explicit mode, else env, else sprites."""
    chosen = mode or os.environ.get("AETHERFALL_RENDERER") or RENDERER_SPRITES
    return RENDERER_SHAPES if chosen == RENDERER_SHAPES else RENDERER_SPRITES


# Reused alpha surfaces, keyed by their exact draw parameters.
# Blitting never mutates the source surface, so a cached strip /
# corner / vignette overlay renders pixel-identically to a fresh
# one; allocating them per tile per frame was a profiled hot spot
# (tools/frame_time.py). The vignette cache stays tiny because each
# overlay is board-sized; it hits whenever the hero stands still.
_AO_SURFACES: dict[tuple, pygame.Surface] = {}
_VIGNETTE_SURFACES: dict[tuple, pygame.Surface] = {}


def _ao_surface(kind: str, span: int, alpha: int) -> pygame.Surface:
    key = (kind, span, alpha)
    surface = _AO_SURFACES.get(key)
    if surface is None:
        if kind == "corner":
            surface = pygame.Surface((span, span), pygame.SRCALPHA)
        elif kind == "vertical":
            surface = pygame.Surface((1, span), pygame.SRCALPHA)
        else:
            surface = pygame.Surface((span, 1), pygame.SRCALPHA)
        surface.fill((0, 0, 0, alpha))
        _AO_SURFACES[key] = surface
    return surface


@lru_cache(maxsize=1024)
def dim(color: tuple[int, int, int], divisor: int = 3) -> tuple[int, int, int]:
    return tuple(channel // divisor for channel in color)  # type: ignore[return-value]


def _center(position: tuple[int, int], tile: int) -> tuple[int, int]:
    return (position[0] * tile + tile // 2, position[1] * tile + tile // 2)


def draw_shadow(
    screen: pygame.Surface,
    position: tuple[int, int],
    *,
    tile: int,
    mode: str,
    scale: float = 1.0,
    offset: tuple[int, int] = (0, 0),
    alpha: int = 110,
) -> None:
    """Soft drop shadow under a fighter/item/shrine (sprites only).

    Offset down-right, matching the upper-left light that shades
    the wall faces. The shadow stays on the ground while the
    sprite bobs/lunges above it, which is what sells the height;
    ``offset`` carries the tile-slide so the shadow travels with a
    sliding fighter instead of detaching from it. ``alpha`` lets
    a materializing fighter's shadow fade in with it.
    """
    if mode != RENDERER_SPRITES or alpha <= 0:
        return
    base = _center(position, tile)
    center = (base[0] + offset[0], base[1] + offset[1])
    width = max(6, round(tile * 0.72 * scale))
    height = max(3, round(tile * 0.26 * scale))
    shadow = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.ellipse(
        shadow, (0, 0, 0, max(0, min(255, alpha))), (0, 0, width, height)
    )
    screen.blit(
        shadow,
        (center[0] - width // 2 + 2, center[1] + tile // 2 - height - 1),
    )


def draw_glow(
    screen: pygame.Surface,
    position: tuple[int, int],
    color: tuple[int, int, int],
    *,
    tile: int,
    mode: str,
    strength: float = 0.5,
) -> None:
    """Soft radial glow under a visible item/stairs/shrine.

    Sprites only, drawn by the caller under the entity (above the
    tile, below markers) and only while the tile is visible —
    explored memory never glows, so nothing unseen is revealed.
    ``strength`` is the caller's ``core.visuals.glow_pulse`` value;
    alpha stays low enough that telegraphs, traps, and tile
    texture remain plainly readable through it.
    """
    if mode != RENDERER_SPRITES or strength <= 0:
        return
    center = _center(position, tile)
    radius = max(6, round(tile * 0.66))
    glow = pygame.Surface((radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA)
    for ring in range(radius, 0, -3):
        fraction = ring / radius
        alpha = round(64 * strength * (1.0 - fraction) ** 1.5)
        if alpha > 0:
            pygame.draw.circle(
                glow, (*color, alpha), (radius, radius), ring
            )
    screen.blit(glow, (center[0] - radius, center[1] - radius))


def draw_panel(
    screen: pygame.Surface,
    rect: tuple[int, int, int, int],
    background: tuple[int, int, int],
    border: tuple[int, int, int],
    *,
    mode: str,
) -> None:
    """UI panel: fill + border, beveled with rivets in sprites mode.

    The shapes fallback keeps the original flat fill + 2px border.
    Bevel shades derive from the border color, so the panel reads
    as raised stone in either palette (and over the black
    large-text background, where background-derived shades would
    vanish); text is drawn by the caller above it, unchanged.
    """
    pygame.draw.rect(screen, background, rect)
    pygame.draw.rect(screen, border, rect, 2)
    if mode != RENDERER_SPRITES:
        return
    left, top, width, height = rect
    highlight = shade(border, 0.6)
    shadow = shade(border, 0.3)
    pygame.draw.line(
        screen, highlight, (left + 3, top + 3), (left + width - 4, top + 3)
    )
    pygame.draw.line(
        screen, highlight, (left + 3, top + 3), (left + 3, top + height - 4)
    )
    pygame.draw.line(
        screen, shadow,
        (left + 3, top + height - 4), (left + width - 4, top + height - 4),
    )
    pygame.draw.line(
        screen, shadow,
        (left + width - 4, top + 3), (left + width - 4, top + height - 4),
    )
    for cx, cy in (
        (left + 8, top + 8),
        (left + width - 9, top + 8),
        (left + 8, top + height - 9),
        (left + width - 9, top + height - 9),
    ):
        pygame.draw.circle(screen, border, (cx, cy), 2)
        pygame.draw.circle(screen, highlight, (cx - 1, cy - 1), 1)


def draw_hp_bar(
    screen: pygame.Surface,
    rect: tuple[int, int, int, int],
    fraction: float,
    *,
    mode: str,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Hero HP bar beside the numeric HP text (both renderers).

    Fill color follows ``core.visuals.hp_bar_band`` through the
    palette (regeneration green / door amber / aim red, remapped
    for the colorblind palette), with quarter ticks so the fill
    level reads by position too; the exact ``HP n/max`` text is
    always beside it, so health is never color alone. A gloss
    highlight on the top half is sprites-only; shapes stays flat.
    """
    left, top, width, height = rect
    fraction = max(0.0, min(1.0, fraction))
    band = hp_bar_band(fraction)
    fill = {
        "high": status_color(palette, "regeneration", COLOR_REGENERATION),
        "mid": semantic_color(palette, "door"),
        "low": semantic_color(palette, "aim"),
    }[band]
    pygame.draw.rect(screen, (10, 10, 16), rect)
    filled = round((width - 2) * fraction)
    if filled > 0:
        pygame.draw.rect(
            screen, fill, (left + 1, top + 1, filled, height - 2)
        )
        if mode == RENDERER_SPRITES and height > 5:
            pygame.draw.rect(
                screen, shade(fill, 1.45),
                (left + 1, top + 1, filled, max(1, (height - 2) // 2)),
            )
    for quarter in (1, 2, 3):
        tick_x = left + 1 + round((width - 2) * quarter / 4)
        pygame.draw.line(
            screen, (10, 10, 16), (tick_x, top + 1), (tick_x, top + height - 2)
        )
    pygame.draw.rect(screen, shade(fill, 0.7), rect, 1)


def draw_vignette(
    screen: pygame.Surface,
    width: int,
    height: int,
    *,
    mode: str,
    center: tuple[int, int] | None = None,
    radius: int = 192,
    strength: float = 1.0,
) -> None:
    """Radial torch vignette around the hero (sprites + lighting).

    Transparent inside the feather start, darkening on the
    smoothstep curve in ``core.bloom.vignette_alpha`` — a pool of
    light, not a rectangle, with no visible ring where the
    darkening begins. Drawn over tiles but under entities/
    markers by the caller, so telegraphs, status markers, and
    HUD text never sit under it, and it only ever darkens
    (explored memory is never brightened). The cached overlay is
    keyed by the quantized strength too, so cycling brightness
    (F6) re-bakes instead of serving the previous level's corners.
    """
    if mode != RENDERER_SPRITES or radius <= 0:
        return
    if center is None:
        center = (width // 2, height // 2)
    key = (width, height, center, radius, round(strength, 3))
    overlay = _VIGNETTE_SURFACES.get(key)
    if overlay is not None:
        screen.blit(overlay, (0, 0))
        return
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    # Finer rings than the original 12px: the overlay is cached,
    # so the bake cost is one-time and the feather stays smooth.
    ring_width = 6
    max_radius = int((width**2 + height**2) ** 0.5) + ring_width
    ring = int(radius * VIGNETTE_FEATHER_START)
    while ring < max_radius:
        # Sample the curve at the ring's outer edge so adjacent
        # rings meet without a step.
        alpha = vignette_alpha((ring + ring_width) / radius, strength)
        if alpha > 0:
            pygame.draw.circle(
                overlay, (0, 0, 0, alpha), center, ring + ring_width,
                ring_width,
            )
        ring += ring_width
    if len(_VIGNETTE_SURFACES) >= 4:
        _VIGNETTE_SURFACES.clear()
    _VIGNETTE_SURFACES[key] = overlay
    screen.blit(overlay, (0, 0))


def draw_death_ghost(
    screen: pygame.Surface,
    position: tuple[int, int],
    name: str,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    rise: int = 0,
    alpha: int = 200,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Brief fading silhouette where a fighter fell (sprites only)."""
    if mode != RENDERER_SPRITES or alpha <= 0:
        return
    center = _center(position, tile)
    ghost = pygame.Surface((tile, tile), pygame.SRCALPHA)
    color = semantic_color(palette, "stairs")
    pygame.draw.ellipse(ghost, (*color, alpha), (3, 4, tile - 6, tile - 7))
    glyph = font.render((name[:1].upper() or "?"), True, COLOR_OUTLINE)
    glyph.set_alpha(alpha)
    ghost.blit(
        glyph,
        (tile // 2 - glyph.get_width() // 2, tile // 2 - glyph.get_height() // 2),
    )
    screen.blit(
        ghost, (center[0] - tile // 2, center[1] - tile // 2 - rise)
    )


def draw_death_dissolve(
    screen: pygame.Surface,
    state,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    reduced_motion: bool = False,
) -> None:
    """Dissolving silhouette where a fighter fell (both renderers).

    ``state`` is a ``core.death_dissolve.DissolveState``: the body
    is drawn as deterministic blocks that vanish bottom-first
    (hash thresholds, no RNG) while shrinking/rising, the species
    glyph rides it as it fades, and chunk particles drift up in
    the sprites renderer. Shapes gets the same block fade without
    particles; reduced motion keeps every block (plain short
    fade, no rise/shrink — already resolved into ``state``).
    Color derives from the palette fighter color, so the
    colorblind remap carries through; identity is glyph + log,
    never color alone.
    """
    if state.alpha <= 0:
        return
    center = _center(state.position, tile)
    color = fighter_color(
        palette, key=state.key, default_color=state.color,
        is_hero=state.is_hero,
    )
    body = pygame.Surface((tile, tile), pygame.SRCALPHA)
    cell_w = tile / DISSOLVE_COLS
    cell_h = tile / DISSOLVE_ROWS
    for row in range(DISSOLVE_ROWS):
        for col in range(DISSOLVE_COLS):
            if not cell_visible(
                state.seed, col, row, state.progress,
                reduced_motion=reduced_motion,
            ):
                continue
            # Elliptical body, shrinking as it dissolves.
            nx = ((col + 0.5) / DISSOLVE_COLS - 0.5) / (0.40 * state.scale)
            ny = ((row + 0.5) / DISSOLVE_ROWS - 0.52) / (0.46 * state.scale)
            dist = nx * nx + ny * ny
            if dist > 1.0:
                continue
            # Per-block shade from its own threshold hash: chunky
            # facets instead of a flat ellipse, darker at the rim.
            facet = 0.82 + 0.36 * cell_threshold(state.seed, col, row)
            if dist > 0.62:
                facet *= 0.68
            pygame.draw.rect(
                body,
                (*shade(color, facet), state.alpha),
                (
                    round(col * cell_w),
                    round(row * cell_h),
                    max(1, round(cell_w)),
                    max(1, round(cell_h)),
                ),
            )
    glyph_text = "H" if state.is_hero else (state.name[:1].upper() or "?")
    glyph = font.render(glyph_text, True, COLOR_OUTLINE)
    glyph.set_alpha(round(state.alpha * (1.0 - 0.7 * state.progress)))
    body.blit(
        glyph,
        (tile // 2 - glyph.get_width() // 2,
         tile // 2 - glyph.get_height() // 2),
    )
    screen.blit(
        body,
        (center[0] - tile // 2, center[1] - tile // 2 - state.rise_px),
    )
    if mode != RENDERER_SPRITES:
        return
    # Chunks that broke off, shaped/moving per species (slime
    # drops, imp embers, wraith snow, golem rubble...; see
    # core/sprite_animation.py) in the fighter's lightened
    # color, every fourth a pale speck.
    shape = getattr(state, "particle_shape", "square")
    span = tile * 2
    overlay = pygame.Surface((span, span), pygame.SRCALPHA)
    for index, (dx, dy, size, alpha) in enumerate(state.particles):
        chunk_color = (
            semantic_color(palette, "stairs")
            if index % 4 == 3
            else shade(color, 1.3)
        )
        _draw_death_chunk(
            overlay, (span // 2 + dx, span // 2 + dy),
            size, alpha, chunk_color, shape)
    screen.blit(overlay, (center[0] - span // 2, center[1] - span // 2))


def draw_spawn_animation(
    screen: pygame.Surface,
    state,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """Expanding reveal ring + converging motes (both renderers).

    ``state`` is a ``core.spawn_animation.SpawnState`` for a
    currently visible enemy (the caller never resolves one for
    an unseen tile). The ring's shape carries the tier — circle
    for a normal enemy, diamond for an elite, double octagon for
    a boss — with a dark outline under the palette color (elite
    gold / boss purple / the fighter's own color, colorblind
    remap included), so it reads by shape in grayscale and in
    the shapes fallback. Motes are sprites-only juice, matching
    the death dissolve; shapes keeps ring + fade + rise. Drawn
    by the caller under the fighter, above its tile, so the
    ring marks the ground it materializes on; ``offset`` carries
    the tile-slide so the ring travels with a stepping enemy.
    """
    if state.ring_alpha <= 0:
        return
    base = _center(state.position, tile)
    center = (base[0] + offset[0], base[1] + offset[1])
    if state.is_boss:
        color = semantic_color(palette, "boss")
    elif state.is_elite:
        color = semantic_color(palette, "elite")
    else:
        color = fighter_color(
            palette, key=state.key, default_color=state.color
        )
    radius = state.ring_radius_fraction * tile
    radii = [radius]
    if state.ring_kind == "octagon":
        radii.append(radius * BOSS_INNER_RING)
    # Overlay so ring/mote alpha blends instead of overwriting;
    # sized to hold the ring plus mote travel around the tile.
    span = tile * 2
    overlay = pygame.Surface((span, span), pygame.SRCALPHA)
    local = (span // 2, span // 2)
    for ring_radius in radii:
        points = [
            (local[0] + dx, local[1] + dy)
            for dx, dy in ring_points(state.ring_kind, ring_radius)
        ]
        pygame.draw.lines(
            overlay,
            (*COLOR_OUTLINE, state.ring_alpha),
            True,
            points,
            state.ring_width_px + 2,
        )
        pygame.draw.lines(
            overlay,
            (*color, state.ring_alpha),
            True,
            points,
            state.ring_width_px,
        )
    if mode == RENDERER_SPRITES:
        # Motes converge on the fighter: pale specks with a dark
        # rim pixel, luminance cues in both palettes.
        mote_color = semantic_color(palette, "stairs")
        for dx, dy, size, alpha in state.particles:
            point = (local[0] + dx, local[1] + dy)
            pygame.draw.circle(
                overlay, (*COLOR_OUTLINE, alpha), point, size + 1
            )
            pygame.draw.circle(
                overlay, (*mote_color, alpha), point, size
            )
    screen.blit(overlay, (center[0] - span // 2, center[1] - span // 2))




def _arc_points(center, radius, start_deg, end_deg, steps=18):
    return [
        (
            center[0] + radius * math.cos(math.radians(
                start_deg + (end_deg - start_deg) * i / steps)),
            center[1] + radius * math.sin(math.radians(
                start_deg + (end_deg - start_deg) * i / steps)),
        )
        for i in range(steps + 1)
    ]


def draw_attack_arc(
    screen: pygame.Surface,
    state,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Per-species attack arc (melee) or streak (ranged), both renderers.

    ``state`` is a ``core.sprite_animation.AttackArcState`` from an
    explicitly noted attack. Melee sweeps a crescent around the
    attacker toward the victim — shape per species (wing double
    arc, dagger thin/short, splat blobs, sigil diamond, slam ring,
    fang twin arcs, boss wide sweep); ranged draws a travelling
    streak with a shaped head. Dark outline under the palette
    fighter color plus a pale hairline, so it reads by shape in
    grayscale/shapes/colorblind. Impact sparks are sprites-only,
    matching the spawn/dissolve particle convention. Drawn by the
    caller above entities, below telegraphs/markers.
    """
    if state.alpha <= 0:
        return
    color = fighter_color(
        palette, key=state.key, default_color=state.color,
        is_hero=state.is_hero,
    )
    attacker = _center(state.attacker_position, tile)
    victim = _center(state.victim_position, tile)
    span_w = abs(victim[0] - attacker[0]) + tile * 3
    span_h = abs(victim[1] - attacker[1]) + tile * 3
    overlay = pygame.Surface((span_w, span_h), pygame.SRCALPHA)
    origin = (min(attacker[0], victim[0]) - tile * 3 // 2,
              min(attacker[1], victim[1]) - tile * 3 // 2)

    def local(point):
        return (point[0] - origin[0], point[1] - origin[1])

    def stroke(points, width, alpha=None):
        alpha = state.alpha if alpha is None else alpha
        if len(points) < 2 or alpha <= 0:
            return
        pts = [local(p) for p in points]
        pygame.draw.lines(
            overlay, (*COLOR_OUTLINE, alpha), False, pts, width + 3)
        pygame.draw.lines(overlay, (*color, alpha), False, pts, width)
        if width >= 3:
            pygame.draw.lines(
                overlay, (255, 246, 230, round(alpha * 0.85)),
                False, pts, 1)

    if state.ranged:
        # Streak head travels attacker -> victim; tail trails it.
        head_t = min(1.0, state.progress * 1.6)
        tail_t = max(0.0, head_t - 0.45)
        head = (attacker[0] + (victim[0] - attacker[0]) * head_t,
                attacker[1] + (victim[1] - attacker[1]) * head_t)
        tail = (attacker[0] + (victim[0] - attacker[0]) * tail_t,
                attacker[1] + (victim[1] - attacker[1]) * tail_t)
        stroke([tail, head], 3)
        # Shaped head: arrow triangle / ember-sigil diamond / dot.
        angle = math.radians(state.center_angle_deg)
        perp = angle + math.pi / 2
        if state.shape in ("arrow", "fang"):
            points = [
                local((head[0] + 7 * math.cos(angle),
                       head[1] + 7 * math.sin(angle))),
                local((head[0] + 4 * math.cos(perp),
                       head[1] + 4 * math.sin(perp))),
                local((head[0] + 4 * math.cos(perp + math.pi),
                       head[1] + 4 * math.sin(perp + math.pi))),
            ]
            pygame.draw.polygon(
                overlay, (*COLOR_OUTLINE, state.alpha), points)
            inner = [
                (head[0] + 4.5 * math.cos(angle),
                 head[1] + 4.5 * math.sin(angle)),
                (head[0] + 2.5 * math.cos(perp),
                 head[1] + 2.5 * math.sin(perp)),
                (head[0] + 2.5 * math.cos(perp + math.pi),
                 head[1] + 2.5 * math.sin(perp + math.pi)),
            ]
            pygame.draw.polygon(
                overlay, (*color, state.alpha),
                [local(p) for p in inner])
        else:
            pygame.draw.circle(
                overlay, (*COLOR_OUTLINE, state.alpha), local(head), 5)
            pygame.draw.circle(
                overlay, (*color, state.alpha), local(head), 3)
    else:
        radius = state.radius_fraction * tile
        if state.shape == "dagger":
            radius *= 0.82
        start = state.center_angle_deg - state.sweep_deg / 2
        end = start + state.sweep_deg * min(1.0, state.progress * 1.5)
        width = 5 if state.shape == "boss_arc" else 4
        if state.shape in ("dagger", "fang"):
            width = 3
        stroke(_arc_points(attacker, radius, start, end), width)
        if state.shape == "wing":
            stroke(_arc_points(attacker, radius * 0.72, start, end), 3)
        elif state.shape == "fang":
            stroke(
                _arc_points(attacker, radius * 0.8, start + 12, end + 12), 2)
        elif state.shape == "slam":
            ring_r = radius * (0.4 + 0.6 * state.progress)
            stroke(
                _arc_points(victim, ring_r, 0, 360, steps=24), 3,
                alpha=round(state.alpha * 0.8))
        elif state.shape == "splat":
            for dx, dy, r in ((-5, 3, 4), (4, 5, 3), (0, -4, 3)):
                point = local((victim[0] + dx, victim[1] + dy))
                pygame.draw.circle(
                    overlay, (*COLOR_OUTLINE, state.alpha), point, r + 1)
                pygame.draw.circle(
                    overlay, (*color, state.alpha), point, r)
        elif state.shape in ("sigil", "frost"):
            # Rotating diamond (sigil) / snow ticks (frost) on victim.
            spin = state.progress * 90.0
            points = [
                local(p) for p in _arc_points(
                    victim, 9, spin, spin + 270, steps=3)
            ]
            pygame.draw.lines(
                overlay, (*COLOR_OUTLINE, state.alpha), True, points, 4)
            pygame.draw.lines(
                overlay, (*color, state.alpha), True, points, 2)
            if state.shape == "frost":
                for deg in (0, 60, 120):
                    stroke(
                        _arc_points(victim, 7, deg, deg, steps=1)
                        + _arc_points(victim, 7, deg + 180, deg + 180,
                                      steps=1),
                        2)
    if mode == RENDERER_SPRITES:
        for dx, dy, size, alpha in state.particles:
            point = local((victim[0] + dx, victim[1] + dy))
            pygame.draw.circle(
                overlay, (*COLOR_OUTLINE, alpha), point, size + 1)
            pygame.draw.circle(
                overlay, (*shade(color, 1.35), alpha), point, size)
    screen.blit(overlay, origin)


def draw_boss_intro(
    screen: pygame.Surface,
    state,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Boss first-sight intro: expanding ring, rays, name plate.

    ``state`` is a ``core.sprite_animation.BossIntroState`` for a
    currently visible boss. The double-octagon ring and ray
    shapes (warden diamonds / tyrant flames / generic stars)
    carry the moment by shape; the name plate above the boss
    names it in text, never color alone. Reduced motion resolves
    to a steady plate + static ring in core. Motes are
    sprites-only. Drawn by the caller above entities/arcs, below
    telegraphs/markers, so it never hides a threat cue.
    """
    center = _center(state.position, tile)
    boss_color = semantic_color(palette, "boss")
    color = fighter_color(
        palette, key=state.key, default_color=state.color)
    if state.ring_alpha > 0:
        radius = state.ring_radius_fraction * tile
        span = round(radius * 2) + 16
        overlay = pygame.Surface((span, span), pygame.SRCALPHA)
        local = (span // 2, span // 2)
        for ring_radius, width in ((radius, 3), (radius * 0.72, 2)):
            points = [
                (local[0] + dx, local[1] + dy)
                for dx, dy in ring_points("octagon", ring_radius)
            ]
            pygame.draw.lines(
                overlay, (*COLOR_OUTLINE, state.ring_alpha),
                True, points, width + 2)
            pygame.draw.lines(
                overlay, (*boss_color, state.ring_alpha),
                True, points, width)
        if state.ray_alpha > 0 and state.ray_count:
            for index in range(state.ray_count):
                angle = 2.0 * math.pi * index / state.ray_count
                inner_r = radius * 0.82
                outer_r = radius * 1.08
                base = (local[0] + inner_r * math.cos(angle),
                        local[1] + inner_r * math.sin(angle))
                tip = (local[0] + outer_r * math.cos(angle),
                       local[1] + outer_r * math.sin(angle))
                perp = angle + math.pi / 2
                spread = 4.0 if state.shape == "flame" else 3.0
                points = [
                    tip,
                    (base[0] + spread * math.cos(perp),
                     base[1] + spread * math.sin(perp)),
                    (base[0] - spread * math.cos(perp),
                     base[1] - spread * math.sin(perp)),
                ]
                if state.shape == "diamond":
                    points.append((
                        local[0] + radius * 0.68 * math.cos(angle),
                        local[1] + radius * 0.68 * math.sin(angle),
                    ))
                pygame.draw.polygon(
                    overlay, (*COLOR_OUTLINE, state.ray_alpha), points)
                shrunk = [
                    (local[0] + (p[0] - local[0]) * 0.88,
                     local[1] + (p[1] - local[1]) * 0.88)
                    for p in points
                ]
                pygame.draw.polygon(
                    overlay, (*color, state.ray_alpha), shrunk)
        if mode == RENDERER_SPRITES:
            for dx, dy, size, alpha in state.particles:
                point = (local[0] + dx, local[1] + dy)
                pygame.draw.circle(
                    overlay, (*COLOR_OUTLINE, alpha), point, size + 1)
                pygame.draw.circle(
                    overlay, (*shade(color, 1.35), alpha), point, size)
        screen.blit(
            overlay, (center[0] - span // 2, center[1] - span // 2))
    if state.plate_alpha > 0:
        label = font.render(state.name.upper(), True, boss_color)
        plate_w = label.get_width() + 18
        plate_h = label.get_height() + 8
        left = max(2, min(screen.get_width() - plate_w - 2,
                          center[0] - plate_w // 2))
        # Below the boss: the BOSS label sits above it and the
        # boss-bar banner owns the top of the board.
        top = max(2, min(screen.get_height() - plate_h - 2,
                         center[1] + tile // 2 + 10))
        plate = pygame.Surface((plate_w, plate_h), pygame.SRCALPHA)
        plate.fill((10, 10, 18, round(215 * state.plate_alpha / 255)))
        pygame.draw.rect(
            plate, (*boss_color, state.plate_alpha),
            (0, 0, plate_w, plate_h), 2)
        # Corner diamonds: shape cue matching the ring language.
        for cx in (5, plate_w - 5):
            pygame.draw.polygon(
                plate, (*boss_color, state.plate_alpha),
                [(cx, 2), (cx + 3, plate_h // 2), (cx, plate_h - 2),
                 (cx - 3, plate_h // 2)])
        label.set_alpha(state.plate_alpha)
        plate.blit(label, (9, 4))
        screen.blit(plate, (left, top))


def draw_walk_marks(
    screen: pygame.Surface,
    center: tuple[int, int],
    pose,
    color: tuple[int, int, int],
    *,
    tile: int,
    mode: str,
) -> None:
    """Ground marks for a walk pose, under the fighter body.

    Alternating foot ellipses (stride/stomp), wing arcs
    (flutter), a squash puddle (ooze), a sway trail (slither),
    or a hover ring (glide) — gait reads by shape in both
    renderers; marks are dark with a palette-color rim so they
    sit on lit or dimmed floors without hiding traps/telegraphs
    (drawn under the body, above the tile only).
    """
    if pose is None:
        return
    dark = (*COLOR_OUTLINE, 150)
    rim = (*shade(color, 0.75), 170)
    overlay = pygame.Surface((tile * 2, tile * 2), pygame.SRCALPHA)
    c = (tile, tile)
    if pose.gait in ("stride", "stomp"):
        for foot in (pose.foot_left, pose.foot_right):
            rect = (c[0] + foot[0] - 4, c[1] + foot[1] - 2, 8, 4)
            pygame.draw.ellipse(overlay, rim, rect)
            pygame.draw.ellipse(
                overlay, dark,
                (rect[0] + 1, rect[1] + 1, rect[2] - 2, rect[3] - 2))
    elif pose.gait == "flutter":
        lift = pose.wing_px
        for sign in (-1, 1):
            points = [
                (c[0] + sign * 4, c[1] - 2),
                (c[0] + sign * 13, c[1] - 6 - lift),
                (c[0] + sign * 14, c[1] + 3 - lift // 2),
                (c[0] + sign * 5, c[1] + 4),
            ]
            pygame.draw.polygon(overlay, rim, points)
            inner = [
                (c[0] + sign * 5, c[1] - 1),
                (c[0] + sign * 11, c[1] - 4 - lift),
                (c[0] + sign * 12, c[1] + 2 - lift // 2),
                (c[0] + sign * 6, c[1] + 3),
            ]
            pygame.draw.polygon(overlay, dark, inner)
    elif pose.gait == "ooze":
        width = round(tile * 0.72 * pose.scale_x)
        rect = (c[0] - width // 2, c[1] + 6, width, 7)
        pygame.draw.ellipse(overlay, rim, rect)
        pygame.draw.ellipse(
            overlay, dark,
            (rect[0] + 2, rect[1] + 1, rect[2] - 4, rect[3] - 2))
    elif pose.gait == "slither":
        dx, dy = pose.direction
        for back in (6, 11):
            point = (c[0] - dx * back + (-dy) * pose.sway_px,
                     c[1] + 8 - dy * back + dx * pose.sway_px)
            pygame.draw.circle(overlay, rim, point, 4)
            pygame.draw.circle(overlay, dark, point, 3)
    elif pose.gait == "glide":
        rect = (c[0] - 9, c[1] + 7, 18, 6)
        pygame.draw.ellipse(overlay, rim, rect, 2)
    screen.blit(overlay, (center[0] - tile, center[1] - tile))


def _draw_death_chunk(screen, center, size, alpha, color, shape) -> None:
    """One per-species death chunk (see core/sprite_animation)."""
    x, y = center
    half = max(1, size // 2)
    if shape == "diamond":
        pygame.draw.polygon(
            screen, (*color, alpha),
            [(x, y - half - 1), (x + half + 1, y), (x, y + half + 1),
             (x - half - 1, y)])
    elif shape == "triangle":
        pygame.draw.polygon(
            screen, (*color, alpha),
            [(x, y - half - 1), (x + half + 1, y + half),
             (x - half - 1, y + half)])
    elif shape == "drop":
        pygame.draw.ellipse(
            screen, (*color, alpha),
            (x - half, y - half, size, size + 2))
        pygame.draw.polygon(
            screen, (*color, alpha),
            [(x - half, y), (x + half, y), (x, y - half - 3)])
    elif shape == "shard":
        pygame.draw.line(
            screen, (*color, alpha),
            (x - half - 1, y + half), (x + half + 1, y - half), 2)
    elif shape in ("cross", "snow"):
        pygame.draw.line(
            screen, (*color, alpha), (x - half - 1, y), (x + half + 1, y), 2)
        pygame.draw.line(
            screen, (*color, alpha), (x, y - half - 1), (x, y + half + 1), 2)
        if shape == "snow":
            pygame.draw.line(
                screen, (*color, alpha),
                (x - half, y - half), (x + half, y + half), 1)
            pygame.draw.line(
                screen, (*color, alpha),
                (x - half, y + half), (x + half, y - half), 1)
    elif shape == "ember":
        pygame.draw.circle(screen, (*color, alpha), (x, y), half + 1)
        pygame.draw.circle(
            screen, (255, 240, 200, alpha), (x, y), max(1, half - 1))
    else:  # square
        pygame.draw.rect(
            screen, (*color, alpha), (x - half, y - half, size, size))



def draw_damage_direction(
    screen: pygame.Surface,
    indicators,
    *,
    palette: str = PALETTE_DEFAULT,
    mode: str = RENDERER_SPRITES,
) -> None:
    """Edge-of-board chevrons pointing at whoever hit the hero.

    ``indicators`` are ``core.damage_direction.IndicatorState``
    values already resolved to board pixels. Shape carries the
    meaning — position on the edge plus a double chevron and arc
    whose tip points at the attacker — with the palette ``aim``
    color (vermillion in the colorblind set), a dark outline,
    and a pale hairline on top. Both renderers: this is
    information, like the floating damage number, so shapes and
    reduced motion keep it (steady/short, resolved in core).
    Drawn by the caller after the board blit, so board shake
    never moves it, and under the HUD/menus.
    """
    del mode  # identical in sprites and shapes, by design
    aim = semantic_color(palette, "aim")
    for state in indicators:
        if state.alpha <= 0:
            continue
        points = [point for chevron in state.chevrons for point in chevron]
        points.extend(state.arc)
        pad = 12
        left = max(0, round(min(p[0] for p in points)) - pad)
        top = max(0, round(min(p[1] for p in points)) - pad)
        right = min(
            screen.get_width(), round(max(p[0] for p in points)) + pad
        )
        bottom = min(
            screen.get_height(), round(max(p[1] for p in points)) + pad
        )
        if right <= left or bottom <= top:
            continue
        overlay = pygame.Surface((right - left, bottom - top), pygame.SRCALPHA)

        def local(point, left=left, top=top):
            return (point[0] - left, point[1] - top)

        # (polyline, width, pale hairline?) — the arc stays a
        # plain bracket; only the chevrons get the hairline, so
        # the marker does not turn into zebra stripes.
        strokes = [
            (state.arc, 2, False),
            *[(c, 4, True) for c in state.chevrons],
        ]
        # Dark outline first (wider), then aim color, then a pale
        # hairline: readable over lit floors, walls, and vignette
        # in either palette.
        for color, extra, alpha, hairline_pass in (
            (COLOR_OUTLINE, 4, state.alpha, False),
            (aim, 0, state.alpha, False),
            ((255, 246, 230), -2, round(state.alpha * 0.85), True),
        ):
            for polyline, width, hairline in strokes:
                if hairline_pass and not hairline:
                    continue
                pygame.draw.lines(
                    overlay,
                    (*color, alpha),
                    False,
                    [local(point) for point in polyline],
                    max(1, width + extra),
                )
        # Diamond at the tip, oriented along the direction.
        unit = state.unit
        perp = (-unit[1], unit[0])
        tip = local(state.anchor)
        diamond = [
            (tip[0] + unit[0] * 6, tip[1] + unit[1] * 6),
            (tip[0] + perp[0] * 4, tip[1] + perp[1] * 4),
            (tip[0] - unit[0] * 6, tip[1] - unit[1] * 6),
            (tip[0] - perp[0] * 4, tip[1] - perp[1] * 4),
        ]
        pygame.draw.polygon(overlay, (*COLOR_OUTLINE, state.alpha), diamond)
        inner = [
            (tip[0] + unit[0] * 3.5, tip[1] + unit[1] * 3.5),
            (tip[0] + perp[0] * 2, tip[1] + perp[1] * 2),
            (tip[0] - unit[0] * 3.5, tip[1] - unit[1] * 3.5),
            (tip[0] - perp[0] * 2, tip[1] - perp[1] * 2),
        ]
        pygame.draw.polygon(overlay, (*aim, state.alpha), inner)
        screen.blit(overlay, (left, top))


def draw_floater(
    screen: pygame.Surface,
    position: tuple[int, int],
    text: str,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    heal: bool = False,
    rise: int = 0,
    alpha: int = 255,
    palette: str = PALETTE_DEFAULT,
    xp: bool = False,
) -> None:
    """Floating damage/heal number above a fighter (both renderers).

    The sign carries the meaning (``-4`` / ``+6``), never color
    alone; heal uses the regeneration color, damage the aim color,
    in either palette. ``xp`` floaters (``+10 XP``) wear the XP
    violet instead — the "XP" suffix carries the meaning there.
    A dark outline keeps the small text readable
    over lit floors, walls, and sprites at 24px tiles; the caller
    passes a larger font in large-text mode. Drawn below the
    telegraph/marker layer by the caller, short-lived and capped
    (core/motion.MAX_FLOATERS), so it never hides a threat.
    """
    if alpha <= 0:
        return
    center = _center(position, tile)
    color = (
        semantic_color(palette, "xp")
        if xp
        else status_color(palette, "regeneration", COLOR_REGENERATION)
        if heal
        else semantic_color(palette, "aim")
    )
    label = font.render(text, True, color)
    outline = font.render(text, True, COLOR_OUTLINE)
    label.set_alpha(alpha)
    outline.set_alpha(alpha)
    left = center[0] - label.get_width() // 2
    top = center[1] - tile - rise
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        screen.blit(outline, (left + dx, top + dy))
    screen.blit(label, (left, top))


def draw_particles(
    screen: pygame.Surface,
    particles,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Particle bursts (sprites only; shapes has no particles).

    ``particles`` comes from ``VisualEffects.particles``: small
    fading sparks on death (aim color), shrine use (shrine color),
    and descending (elite gold). Drawn by the caller above entities
    but below telegraphs/markers/floaters, so a burst can never
    hide a threat or a number.
    """
    if mode != RENDERER_SPRITES:
        return
    colors = {
        "death": semantic_color(palette, "aim"),
        "shrine": semantic_color(palette, "minimap_shrine"),
        "descend": semantic_color(palette, "elite"),
        "pickup": semantic_color(palette, "elite"),
    }
    for position, dx, dy, radius, alpha, kind in particles:
        if alpha <= 0:
            continue
        center = _center(position, tile)
        spark = pygame.Surface((radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA)
        color = (*colors.get(kind, colors["descend"]), alpha)
        if kind == "pickup":
            # Four-point sparkle, distinct from round burst sparks.
            pygame.draw.line(spark, color, (radius, 0), (radius, radius * 2), 1)
            pygame.draw.line(spark, color, (0, radius), (radius * 2, radius), 1)
        else:
            pygame.draw.circle(spark, color, (radius, radius), radius)
        screen.blit(
            spark,
            (center[0] + dx - radius, center[1] + dy - radius),
        )


def draw_glow_trails(
    screen: pygame.Surface,
    trails,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Movement glow trails + dash afterimages, under entities.

    ``trails`` are ``core.glow_trails.TrailGhost`` values already
    resolved (oldest first) from the observed glides; reduced
    motion / intensity 0 resolve to none, so this never re-checks
    settings. Sprites mode paints a soft radial glow plus the
    ghost's silhouette — filled diamond for the hero, hollow
    circle/diamond/octagon ring for enemies, an elongated streak
    along the travel direction for a dash — in the palette
    fighter color (colorblind/high-contrast remap included), so
    hero-vs-enemy and dash-vs-step read by shape in grayscale.
    Shapes mode and high contrast skip the soft glow and keep
    only the outline silhouette, so the flat fallback and the
    readability palette never get a blur. Drawn by the caller
    above tiles/glows but below entities, particles, and
    telegraphs: a trail can never hide a fighter or a marker.
    """
    high_contrast = normalize_palette(palette) == PALETTE_HIGH_CONTRAST
    soft = mode == RENDERER_SPRITES and not high_contrast
    for ghost in trails:
        if ghost.alpha <= 0:
            continue
        center = (
            round(ghost.position[0] * tile) + tile // 2,
            round(ghost.position[1] * tile) + tile // 2,
        )
        color = fighter_color(
            palette, key=ghost.key, default_color=ghost.color,
            is_hero=ghost.is_hero,
        )
        radius = max(2, round(ghost.radius_px * tile / 24))
        # Streaks stretch along travel; other ghosts stay inside
        # their tile. The overlay holds the longest reach.
        reach = radius * 2 + 4
        span = reach * 2 + 1
        overlay = pygame.Surface((span, span), pygame.SRCALPHA)
        local = (reach, reach)
        if soft:
            glow_radius = radius + 5
            for ring in range(glow_radius, 0, -3):
                fraction = ring / glow_radius
                alpha = round(
                    ghost.alpha * 0.55 * (1.0 - fraction) ** 1.5
                )
                if alpha > 0:
                    pygame.draw.circle(
                        overlay, (*color, alpha), local, ring
                    )
        if ghost.shape == "streak":
            unit = ghost.direction or (1.0, 0.0)
            perp = (-unit[1], unit[0])
            length = min(tile * 0.62, radius * 1.8)
            width = max(2.0, radius * 0.55)
            points = [
                (local[0] + unit[0] * length, local[1] + unit[1] * length),
                (local[0] + perp[0] * width, local[1] + perp[1] * width),
                (local[0] - unit[0] * length, local[1] - unit[1] * length),
                (local[0] - perp[0] * width, local[1] - perp[1] * width),
            ]
        elif ghost.shape == "circle":
            points = None
        else:
            points = [
                (local[0] + dx, local[1] + dy)
                for dx, dy in ring_points(ghost.shape, radius)
            ]
        # Dark outline under the color (wider, fainter) so the
        # silhouette survives lit floors; high contrast boosts
        # the color outline instead of relying on the glow.
        outline_alpha = round(ghost.alpha * 0.6)
        color_alpha = (
            min(190, ghost.alpha + 60) if high_contrast else ghost.alpha
        )
        if points is None:
            if ghost.filled:
                pygame.draw.circle(
                    overlay, (*shade(color, 1.25), color_alpha),
                    local, radius,
                )
            pygame.draw.circle(
                overlay, (*COLOR_OUTLINE, outline_alpha),
                local, radius + 1, 3,
            )
            pygame.draw.circle(
                overlay, (*color, color_alpha), local, radius, 2
            )
        else:
            if ghost.filled:
                pygame.draw.polygon(
                    overlay, (*shade(color, 1.25), color_alpha), points
                )
            pygame.draw.lines(
                overlay, (*COLOR_OUTLINE, outline_alpha), True, points, 4
            )
            pygame.draw.lines(
                overlay, (*color, color_alpha), True, points, 2
            )
        screen.blit(overlay, (center[0] - reach, center[1] - reach))


def draw_hero_cloak(
    screen: pygame.Surface,
    segments,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    hero_class: str = "wanderer",
) -> None:
    """Hero cloak cloth ribbon, under entities and telegraphs.

    ``segments`` are ``core.cloak.CloakSegment`` quads already
    resolved by the verlet sim (shoulder -> hem); reduced motion
    arrives as a near-static drape and intensity 0 as no
    segments, so this never re-checks settings. Sprites mode
    paints each quad in the class/palette cloak color shaded by
    its fold factor, with a class trim line down one edge and
    across the hem — the scarf edge that ties the ribbon to the
    hero. Shapes mode and high contrast keep a flat fill with a
    stronger outline and trim, so the flat fallback and the
    readability palette never get a gradient. Drawn by the
    caller above tiles/glows/trails but below every entity,
    particle, and telegraph: the cloth can never hide a fighter
    or a marker, and the hero sprite's own cloak body covers
    the shoulder pin.
    """
    if not segments:
        return
    high_contrast = normalize_palette(palette) == PALETTE_HIGH_CONTRAST
    flat = mode != RENDERER_SPRITES or high_contrast
    base, trim = cloak_colors(palette, hero_class)
    points = [point for segment in segments for point in segment.polygon]
    min_x = min(point[0] for point in points)
    min_y = min(point[1] for point in points)
    max_x = max(point[0] for point in points)
    max_y = max(point[1] for point in points)
    pad = 3
    overlay = pygame.Surface(
        (
            max(1, round(max_x - min_x) + pad * 2),
            max(1, round(max_y - min_y) + pad * 2),
        ),
        pygame.SRCALPHA,
    )

    def local(point):
        return (point[0] - min_x + pad, point[1] - min_y + pad)

    # Hem first, shoulders last, so overlaps fold the right way.
    for segment in reversed(segments):
        quad = [local(point) for point in segment.polygon]
        color = base if flat else shade(base, segment.shade)
        pygame.draw.polygon(overlay, (*color, segment.alpha), quad)
        pygame.draw.lines(
            overlay,
            (*COLOR_OUTLINE, round(segment.alpha * (0.9 if flat else 0.35))),
            True,
            quad,
            2 if flat else 1,
        )
    # Trim down the left edge and across the hem.
    edge = [local(segment.polygon[0]) for segment in segments]
    edge.append(local(segments[-1].polygon[3]))
    hem = [
        local(segments[-1].polygon[3]),
        local(segments[-1].polygon[2]),
    ]
    trim_alpha = min(255, segments[0].alpha + 20)
    trim_width = 2 if flat else 1
    pygame.draw.lines(
        overlay, (*trim, trim_alpha), False, edge, trim_width
    )
    pygame.draw.lines(
        overlay, (*trim, trim_alpha), False, hem, trim_width
    )
    screen.blit(
        overlay, (round(min_x) - pad, round(min_y) - pad)
    )


def draw_dust_motes(
    screen: pygame.Surface,
    motes,
    *,
    tile: int,
    mode: str,
) -> None:
    """Dust motes in torchlight (0.21.0, sprites only).

    ``motes`` comes from ``core/visuals.dust_motes`` — already
    filtered by the caller to visible tiles with lighting on, so
    a mote never marks unseen layout. Warm pale specks, faint
    enough to sit under entities/markers without competing.
    """
    if mode != RENDERER_SPRITES:
        return
    for x_tiles, y_tiles, alpha, radius in motes:
        if alpha <= 0:
            continue
        speck = pygame.Surface(
            (radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA
        )
        pygame.draw.circle(
            speck, (255, 226, 170, alpha), (radius, radius), radius
        )
        screen.blit(
            speck,
            (
                round(x_tiles * tile) - radius,
                round(y_tiles * tile) - radius,
            ),
        )


def draw_wall_torch(
    screen: pygame.Surface,
    position: tuple[int, int],
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    now_ms: int = 0,
    reduced_motion: bool = False,
) -> None:
    """Decorative wall torch: bracket + flame on a wall front face.

    Decoration only (placement in ``core/visuals``): drawn on
    explored tiles, dimmed from memory like stairs/doors/shrines;
    its light pool is applied by the caller only while visible.
    The flame leans/scales with the deterministic flicker unless
    reduced motion stills it. Shapes mode gets a readable ``*``
    glyph in the door/amber color instead of a flame.
    """
    left, top = position[0] * tile, position[1] * tile
    amber = semantic_color(palette, "door")
    if dimmed:
        amber = dim(amber)
    if mode != RENDERER_SPRITES:
        glyph = font.render("*", True, amber)
        screen.blit(
            glyph,
            (left + tile // 2 - glyph.get_width() // 2, top + 2),
        )
        return
    center_x = left + tile // 2
    # Bracket: a short diagonal arm off the wall face.
    bracket = dim(amber, 2) if not dimmed else amber
    pygame.draw.line(
        screen, bracket, (center_x - 4, top + tile - 6),
        (center_x, top + tile - 11), 2,
    )
    pygame.draw.line(
        screen, bracket, (center_x, top + tile - 11),
        (center_x, top + tile - 14), 2,
    )
    # Flame: outer amber teardrop, inner pale core; flicker scales
    # its height/lean deterministically (steady under reduced
    # motion, and always a dim ember from memory).
    flicker = torch_flicker(
        now_ms + position[0] * 131 + position[1] * 57,
        reduced_motion=reduced_motion or dimmed,
    )
    flame_h = max(5, round(9 * flicker))
    lean = round(2 * (flicker - 1.0) / 0.03) if not dimmed else 0
    base_y = top + tile - 14
    outer = amber if dimmed else (245, 160, 60)
    inner = dim(amber) if dimmed else (255, 230, 150)
    pygame.draw.polygon(
        screen, outer,
        [
            (center_x - 4, base_y),
            (center_x + 4, base_y),
            (center_x + lean, base_y - flame_h),
        ],
    )
    pygame.draw.polygon(
        screen, inner,
        [
            (center_x - 2, base_y),
            (center_x + 2, base_y),
            (center_x + lean, base_y - max(3, flame_h - 4)),
        ],
    )


# -- tiles and stairs ----------------------------------------------------
#
# Biome/depth decals (core/tile_texture.py): a sparse hash-placed
# layer over the generic stone variants — branching cracks and
# angular rubble in the Stone Crypt, lobed moss in the Mossy
# Depths, a jagged ember seam in the Ember Halls, branching frost
# rime in the Frost Vault, a diamond aether vein in the Aether
# Deep. Shape-coded, edge-anchored, blended over the tile color
# so torch light / biome tint / dimmed memory carry through;
# skipped in the shapes fallback and the high-contrast palette.


def _blend(base, accent, strength: float):
    """``base`` moved ``strength`` of the way toward ``accent``."""
    return tuple(
        round(channel + (accent_channel - channel) * strength)
        for channel, accent_channel in zip(base, accent, strict=True)
    )


def _decal_color(decal: TileDecal, tile_color, *, palette, visible,
                 brightness):
    """Decal color blended over the tile's current color.

    The accent is dimmed from memory and scaled with the torch
    falloff while visible (capped near the hero), so a decal is
    never brighter than its tile's lighting allows. Cracks are
    shaded dark after blending — a crack is a shadow in the
    stone, not a pale line on it.
    """
    accent = decal_accent(decal.kind, palette)
    if visible:
        accent = shade(accent, max(0.55, min(1.05, brightness)))
    else:
        accent = dim(accent)
    color = _blend(tile_color, accent, decal.strength)
    if decal.kind == "crack":
        color = shade(color, 0.55)
    return color


@lru_cache(maxsize=512)
def _rotated_offsets(offsets, variant: int, mirror_only: bool):
    """Unit offsets rotated/flipped by variant (cached geometry).

    The same handful of decal shapes recur on every tile of every
    frame; only center/radius/bounds differ per draw, so the
    rotation itself is resolved once per (shape, variant).
    """
    rotated = []
    for dx, dy in offsets:
        if mirror_only:
            if variant % 2:
                dx = -dx
        elif variant == 1:
            dx, dy = -dy, dx
        elif variant == 2:
            dx, dy = -dx, -dy
        elif variant == 3:
            dx, dy = dy, -dx
        rotated.append((dx, dy))
    return tuple(rotated)


def _decal_points(decal: TileDecal, center, radius: float, offsets,
                  bounds, *, mirror_only: bool = False):
    """Geometry points for a decal, rotated/flipped by its variant.

    Offsets are unit-space (roughly -1..1) scaled by ``radius``
    around the anchor; the variant rotates them in quarter turns
    (wall fronts only mirror, so base-corner wear never rotates
    up into the torch). Points are clamped into ``bounds`` so a
    decal never spills over the tile edge into its neighbour.
    """
    cx, cy = center
    min_x, min_y, max_x, max_y = bounds
    return [
        (
            max(min_x, min(max_x, round(cx + dx * radius))),
            max(min_y, min(max_y, round(cy + dy * radius))),
        )
        for dx, dy in _rotated_offsets(
            tuple(offsets), decal.variant, mirror_only
        )
    ]


def _draw_one_decal(screen, decal: TileDecal, center, radius, bounds,
                    color, *, mirror_only: bool = False) -> None:
    """One shape-coded decal; see the section comment above."""
    def points(offsets):
        return _decal_points(
            decal, center, radius, offsets, bounds,
            mirror_only=mirror_only,
        )

    if decal.kind == "crack":
        main = points([(-0.9, -0.5), (-0.3, -0.1), (0.1, -0.45),
                       (0.55, 0.15), (0.95, 0.45)])
        pygame.draw.lines(screen, color, False, main, 1)
        branch = points([(0.1, -0.45), (0.35, -0.85)])
        pygame.draw.lines(screen, color, False, branch, 1)
        chip = points([(-0.55, 0.55)])[0]
        pygame.draw.rect(screen, color, (*chip, 2, 2))
    elif decal.kind == "rubble":
        for offsets in (
            [(-0.85, 0.45), (-0.35, -0.25), (0.05, 0.5)],
            [(0.0, 0.55), (0.4, -0.45), (0.85, 0.4)],
            [(-0.25, 0.75), (0.15, 0.25), (0.5, 0.8)],
        ):
            pygame.draw.polygon(screen, color, points(offsets))
        glint = points([(-0.35, -0.1), (0.4, -0.3)])
        pygame.draw.line(screen, shade(color, 1.35), glint[0], glint[1], 1)
    elif decal.kind == "moss":
        for lobe_offset, lobe in (
            ((-0.45, 0.25), 0.52), ((0.05, -0.15), 0.62),
            ((0.55, 0.3), 0.45), ((-0.05, 0.55), 0.4),
        ):
            lobe_center = points([lobe_offset])[0]
            pygame.draw.circle(
                screen, color, lobe_center,
                max(2, round(radius * lobe)),
            )
        for dot_offset in ((-0.8, -0.35), (0.8, -0.25)):
            dot = points([dot_offset])[0]
            pygame.draw.circle(screen, shade(color, 1.45), dot, 1)
    elif decal.kind == "ember":
        seam = points([(-0.95, 0.35), (-0.45, -0.15), (0.0, 0.3),
                       (0.45, -0.3), (0.95, 0.05)])
        pygame.draw.lines(screen, shade(color, 0.45), False, seam, 3)
        pygame.draw.lines(screen, color, False, seam, 1)
        for fleck_offset in ((-0.6, -0.55), (0.65, 0.55)):
            fleck = points([fleck_offset])[0]
            pygame.draw.circle(screen, shade(color, 1.3), fleck, 1)
    elif decal.kind == "frost":
        diamond = points([(0, -0.55), (0.45, 0), (0, 0.55), (-0.45, 0)])
        pygame.draw.polygon(screen, color, diamond, 1)
        for branch_offsets in (
            [(0, -0.55), (0, -0.95)], [(0.45, 0), (0.9, -0.3)],
            [(-0.45, 0), (-0.9, 0.3)],
        ):
            branch = points(branch_offsets)
            pygame.draw.line(screen, color, branch[0], branch[1], 1)
        core = points([(0, 0)])[0]
        pygame.draw.circle(screen, shade(color, 1.25), core, 1)
    else:  # aether: a vein ending in a small diamond
        vein = points([(-0.95, 0.55), (-0.4, 0.05), (0.05, 0.4),
                       (0.4, -0.15)])
        pygame.draw.lines(screen, color, False, vein, 1)
        diamond = points([(0.62, -0.75), (0.95, -0.3), (0.62, 0.15),
                          (0.3, -0.3)])
        pygame.draw.polygon(screen, color, diamond)
        glint = points([(0.62, -0.45)])[0]
        pygame.draw.circle(screen, shade(color, 1.45), glint, 1)


def _draw_tile_decals(
    screen, x: int, y: int, *, left: int, top: int, tile: int,
    tile_color, biome: Biome | None, depth: int | None, surface: str,
    bounds, palette: str, visible: bool, brightness: float,
) -> None:
    """Hash-placed biome decals for one tile (sprites mode only).

    No biome means no decal layer (the legacy untinted tile), and
    the high-contrast palette keeps its pure black/white tiles.
    Without an explicit ``depth`` the biome's first floor is
    assumed; the game passes the real depth so wear grows as the
    descent deepens.
    """
    if biome is None or normalize_palette(palette) == PALETTE_HIGH_CONTRAST:
        return
    if depth is None:
        depth = next(
            (index * 2 + 1 for index, known in enumerate(BIOMES)
             if known.key == biome.key),
            1,
        )
    for decal in tile_decals(
        x, y, biome_key=biome.key, depth=depth, surface=surface
    ):
        center = (
            left + decal.anchor_x * (tile - 1),
            top + decal.anchor_y * (tile - 1),
        )
        radius = tile * (0.15 + 0.055 * decal.scale)
        color = _decal_color(
            decal, tile_color, palette=palette, visible=visible,
            brightness=brightness,
        )
        _draw_one_decal(
            screen, decal, center, radius, bounds, color,
            mirror_only=surface == SURFACE_WALL_FRONT,
        )


# Static-tile surface cache (perf pass 2). An explored-memory
# tile never changes between frames (memory is never lit, decals
# dim from a fixed accent, AO is decided from explored neighbours),
# and neither does a visible tile at exactly neutral lighting
# (lighting off / high contrast). Redrawing every tile's bevel,
# variant, decals, and AO strips each frame was the top profiled
# cost on a fully explored floor (tools/frame_time.py effects
# scene), so those tiles render once into a (tile-1)² surface and
# blit thereafter — pixel-identical, since the uncached path draws
# exactly that square. Lit visible tiles (brightness/warmth vary
# with torch flicker) always take the uncached path. Bounded:
# cleared wholesale past the cap rather than evicting per entry.
_TILE_SURFACES: dict[tuple, pygame.Surface] = {}
_TILE_SURFACE_CAP = 8192
_MINIMAP_BASES: dict[tuple, pygame.Surface] = {}


def _clear_tile_cache() -> None:
    """Drop cached static tiles (tests; palette changes key apart)."""
    _TILE_SURFACES.clear()
    _MINIMAP_BASES.clear()


def draw_tile(
    screen: pygame.Surface,
    x: int,
    y: int,
    tile_value: int,
    *,
    visible: bool,
    explored: bool,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    brightness: float = 1.0,
    front_face: bool = False,
    warmth: float = 0.0,
    biome: Biome | None = None,
    ao: tuple[str, ...] = (),
    depth: int | None = None,
) -> None:
    """One dungeon tile; see :func:`_draw_tile_uncached`.

    Static tiles (unseen, explored memory, or visible at
    neutral lighting) are served from ``_TILE_SURFACES``; lit
    visible tiles draw directly (their brightness/warmth move
    with the torch flicker). The cache key carries every input
    the pixels depend on, so a hit is pixel-identical to a
    fresh draw.
    """
    if (
        mode == RENDERER_SPRITES
        and tile > 1
        and (not visible or (brightness == 1.0 and warmth == 0.0))
    ):
        key = (
            x, y, tile_value, visible, explored, tile, palette,
            front_face,
            None if biome is None else (
                biome.key, biome.floor_tint, biome.wall_tint,
                biome.accent,
            ),
            ao, depth,
            # Decal source identity: tests monkeypatch
            # ``tile_decals`` and expect a fresh draw.
            tile_decals,
        )
        surface = _TILE_SURFACES.get(key)
        if surface is None:
            surface = pygame.Surface((tile - 1, tile - 1))
            _draw_tile_uncached(
                surface, x, y, tile_value, visible=visible,
                explored=explored, tile=tile, mode=mode,
                palette=palette, brightness=brightness,
                front_face=front_face, warmth=warmth, biome=biome,
                ao=ao, depth=depth, _offset=(-x * tile, -y * tile),
            )
            if len(_TILE_SURFACES) >= _TILE_SURFACE_CAP:
                _TILE_SURFACES.clear()
            _TILE_SURFACES[key] = surface
        screen.blit(surface, (x * tile, y * tile))
        return
    _draw_tile_uncached(
        screen, x, y, tile_value, visible=visible, explored=explored,
        tile=tile, mode=mode, palette=palette, brightness=brightness,
        front_face=front_face, warmth=warmth, biome=biome, ao=ao,
        depth=depth,
    )


def _draw_tile_uncached(
    screen: pygame.Surface,
    x: int,
    y: int,
    tile_value: int,
    *,
    visible: bool,
    explored: bool,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    brightness: float = 1.0,
    front_face: bool = False,
    warmth: float = 0.0,
    biome: Biome | None = None,
    ao: tuple[str, ...] = (),
    depth: int | None = None,
    _offset: tuple[int, int] = (0, 0),
) -> None:
    """One dungeon tile; explored-but-unseen tiles are dimmed memory.

    In the sprites renderer a wall is extruded inside its tile —
    lit top face, base front face with brick courses, darker right
    side — and a floor is beveled with a lit top/left edge, so
    rooms read as raised blocks under one upper-left light without
    the grid shifting or any tile hiding its neighbour. Only a
    wall with a known floor tile below it (``front_face``, decided
    by the caller from explored tiles only) shows the front face;
    a wall buried in wall mass is all top face, so thick walls do
    not stripe and unseen layout is never revealed. ``brightness`` is the torch
    falloff for visible tiles; memory tiles are never brightened.
    With a ``biome`` (and the real ``depth``, for wear that grows
    as the descent deepens) tiles also carry sparse hash-placed
    biome decals — cracks/rubble, moss, ember, frost, aether —
    from ``core/tile_texture.py``. The shapes fallback stays flat.
    """
    if not (visible or explored):
        # Unseen tiles are one flat color; skip the palette/tint/
        # lighting math entirely (most of the board early in a floor).
        pygame.draw.rect(
            screen,
            (0, 0, 0)
            if normalize_palette(palette) == PALETTE_HIGH_CONTRAST
            else COLOR_UNSEEN,
            (x * tile + _offset[0], y * tile + _offset[1],
             tile - 1, tile - 1),
        )
        return
    base = semantic_color(palette, "floor" if tile_value == FLOOR else "wall")
    # Depth biome tint (0.18.0, core/biomes.py): sprites renderer
    # only, so the shapes fallback stays flat and unchanged. Only
    # floor/wall tiles are tinted — fighters, items, traps, shrines,
    # doors, and markers keep their palette colors exactly.
    if (
        biome is not None
        and mode == RENDERER_SPRITES
        and normalize_palette(palette) != PALETTE_HIGH_CONTRAST
    ):
        base = apply_tint(
            base, biome.floor_tint if tile_value == FLOOR else biome.wall_tint
        )
    if visible:
        color = lit_color(base, brightness, visible=True, warmth=warmth)
    elif normalize_palette(palette) == PALETTE_HIGH_CONTRAST:
        # Memory stays clearly apart from unseen black and from
        # the visible black-floor/white-wall pair.
        color = (64, 64, 64) if tile_value == FLOOR else (192, 192, 192)
    else:  # explored memory (unseen returned above)
        color = dim(base)
    rect = (x * tile + _offset[0], y * tile + _offset[1],
            tile - 1, tile - 1)
    pygame.draw.rect(screen, color, rect)
    if mode != RENDERER_SPRITES or not (visible or explored):
        return
    try:
        left, top = rect[0], rect[1]
        if tile_value == FLOOR:
            # Bevel: lit top/left edges, shadowed bottom/right, so
            # the floor plane sits below the extruded walls. A faint
            # checker (deterministic per tile) adds ground texture.
            if (x + y) % 2 == 0:
                pygame.draw.rect(
                    screen, shade(color, 1.12), (left, top, tile - 1, tile - 1)
                )
            lit, shadow = floor_bevel(color)
            pygame.draw.line(screen, lit, (left, top), (left + tile - 2, top))
            pygame.draw.line(screen, lit, (left, top), (left, top + tile - 2))
            pygame.draw.line(
                screen, shadow,
                (left, top + tile - 2), (left + tile - 2, top + tile - 2),
            )
            pygame.draw.line(
                screen, shadow,
                (left + tile - 2, top), (left + tile - 2, top + tile - 2),
            )
            # Deterministic speckles so floors have texture, not noise.
            # A biome accent (moss, embers, ice, aether) tints the
            # speckles; explored memory gets the dimmed accent, and
            # the Stone Crypt (accent None) keeps the neutral speckle.
            speckle = dim(color, 2)
            if (
                biome is not None
                and biome.accent is not None
                and normalize_palette(palette) != PALETTE_HIGH_CONTRAST
            ):
                accent = biome.accent if visible else dim(biome.accent)
                speckle = tuple(  # type: ignore[assignment]
                    (channel + accent_channel) // 2
                    for channel, accent_channel in zip(
                        speckle, accent, strict=True
                    )
                )
            offset = (x * 7 + y * 13) % 12
            # Texture variant (0.20.0, core/visuals.tile_variant):
            # a pure function of the coordinates, shaded from the
            # tile color so lighting/biome/memory carry through.
            variant = tile_variant(x, y)
            if variant == 1:
                # Crack: a short jagged polyline across the stone.
                crack = shade(color, 0.58)
                points = [
                    (left + 3 + offset // 2, top + 5),
                    (left + 9 + offset // 3, top + 10),
                    (left + 7 + offset // 2, top + 15),
                    (left + 13 + offset // 3, top + 20),
                ]
                pygame.draw.lines(screen, crack, False, points, 1)
                pygame.draw.rect(screen, speckle, (left + 17, top + 5, 2, 2))
            elif variant == 2:
                # Pebbles: a few rounded stones, lit from upper-left.
                for px, py, pr in (
                    (6 + offset // 2, 7, 2),
                    (15 - offset // 3, 13, 3),
                    (8 + offset // 3, 18, 2),
                ):
                    pygame.draw.circle(
                        screen, shade(color, 1.3), (left + px, top + py), pr
                    )
                    pygame.draw.circle(
                        screen, shade(color, 0.65),
                        (left + px + 1, top + py + 1), max(1, pr - 1),
                    )
            elif variant == 3:
                # Flagstone: an inner seam cross splitting the tile
                # into smaller slabs, offset per tile.
                seam = shade(color, 0.68)
                seam_x = left + 8 + offset // 2
                seam_y = top + 9 + offset // 3
                pygame.draw.line(
                    screen, seam, (seam_x, top + 2), (seam_x, top + tile - 3)
                )
                pygame.draw.line(
                    screen, seam, (left + 2, seam_y), (left + tile - 3, seam_y)
                )
                pygame.draw.rect(screen, speckle, (left + 4, top + 17, 2, 2))
            else:
                pygame.draw.rect(
                    screen, speckle, (left + 4 + offset, top + 6, 2, 2)
                )
                pygame.draw.rect(
                    screen, speckle, (left + 14 - offset // 2, top + 16, 2, 2)
                )
            # Biome/depth decals (core/tile_texture.py): sparse
            # hash-placed cracks/rubble/moss/ember/frost/aether
            # over the generic variant, under the ambient
            # occlusion below so wall-adjacent wear darkens with
            # the floor it sits on.
            _draw_tile_decals(
                screen, x, y, left=left, top=top, tile=tile,
                tile_color=color, biome=biome, depth=depth,
                surface=SURFACE_FLOOR,
                bounds=(left + 2, top + 2, left + tile - 3, top + tile - 3),
                palette=palette, visible=visible, brightness=brightness,
            )
            # Ambient occlusion (0.21.0): gradient strips darken
            # the floor toward known neighbouring walls, deeper in
            # corners where two walls meet. ``ao`` is decided by
            # the caller from explored tiles only, so occlusion
            # never reveals an unseen wall; alpha is capped (see
            # core/visuals) so wall-adjacent traps/doors/items stay
            # readable, and memory tiles occlude dimmed like the
            # rest of their texture.
            if ao:
                span = tile - 1
                for edge in ao:
                    for step in range(AO_DEPTH_PX):
                        alpha = ao_strip_alpha(step)
                        if alpha <= 0:
                            continue
                        if edge == "north":
                            screen.blit(
                                _ao_surface("horizontal", span, alpha),
                                (left, top + step),
                            )
                        elif edge == "south":
                            screen.blit(
                                _ao_surface("horizontal", span, alpha),
                                (left, top + span - 1 - step),
                            )
                        elif edge == "west":
                            screen.blit(
                                _ao_surface("vertical", span, alpha),
                                (left + step, top),
                            )
                        elif edge == "east":
                            screen.blit(
                                _ao_surface("vertical", span, alpha),
                                (left + span - 1 - step, top),
                            )
                for vertical, horizontal, cx, cy in (
                    ("north", "west", left, top),
                    ("north", "east", left + span - AO_DEPTH_PX, top),
                    ("south", "west", left, top + span - AO_DEPTH_PX),
                    (
                        "south", "east",
                        left + span - AO_DEPTH_PX,
                        top + span - AO_DEPTH_PX,
                    ),
                ):
                    if vertical in ao and horizontal in ao:
                        screen.blit(
                            _ao_surface(
                                "corner", AO_DEPTH_PX, AO_CORNER_ALPHA
                            ),
                            (cx, cy),
                        )
        else:
            # Extruded wall: top face catches the light, the front
            # face (lower band, only above a known floor) is the
            # base color with brick courses, right side in shade.
            top_face, front, side = wall_faces(color)
            if not front_face:
                # Buried in wall mass: one top surface, faint bevel.
                pygame.draw.rect(
                    screen, top_face, (left, top, tile - 1, tile - 1)
                )
                pygame.draw.line(
                    screen, shade(top_face, 1.18),
                    (left, top), (left + tile - 2, top),
                )
                pygame.draw.line(
                    screen, shade(top_face, 0.7),
                    (left, top + tile - 2), (left + tile - 2, top + tile - 2),
                )
                # Chipped top (0.20.0): variant-keyed wear so wall
                # mass is not one flat slab; shades of the top face.
                variant = tile_variant(x, y, salt=1)
                chip = shade(top_face, 0.72)
                if variant == 1:
                    pygame.draw.rect(screen, chip, (left + 5, top + 6, 5, 3))
                    pygame.draw.rect(screen, chip, (left + 14, top + 15, 4, 3))
                elif variant == 2:
                    pygame.draw.lines(
                        screen, chip, False,
                        [(left + 4, top + 16), (left + 10, top + 11),
                         (left + 16, top + 14)],
                        1,
                    )
                elif variant == 3:
                    pygame.draw.rect(
                        screen, shade(top_face, 1.15), (left + 13, top + 5, 6, 4)
                    )
                    pygame.draw.rect(screen, chip, (left + 6, top + 16, 3, 3))
                # Biome decals on the top face (moss creeping over
                # the wall mass, frost rime, ember seams...).
                _draw_tile_decals(
                    screen, x, y, left=left, top=top, tile=tile,
                    tile_color=top_face, biome=biome, depth=depth,
                    surface=SURFACE_WALL_TOP,
                    bounds=(
                        left + 2, top + 2, left + tile - 3, top + tile - 3
                    ),
                    palette=palette, visible=visible,
                    brightness=brightness,
                )
                return
            top_height = max(5, tile // 4)
            pygame.draw.rect(
                screen, top_face, (left, top, tile - 1, top_height)
            )
            pygame.draw.rect(
                screen, front,
                (left, top + top_height, tile - 1, tile - 1 - top_height),
            )
            side_width = max(3, tile // 6)
            pygame.draw.rect(
                screen, side,
                (left + tile - 1 - side_width, top + top_height,
                 side_width, tile - 1 - top_height),
            )
            # Bevel highlight along the top edge and the lip where
            # the top face meets the front.
            pygame.draw.line(
                screen, shade(top_face, 1.25),
                (left, top), (left + tile - 2, top),
            )
            pygame.draw.line(
                screen, shade(front, 0.55),
                (left, top + top_height), (left + tile - 2, top + top_height),
            )
            mortar = dim(front, 2)
            course = top + top_height + (tile - top_height) // 2
            pygame.draw.line(
                screen, mortar, (left, course), (left + tile - 2, course)
            )
            # One darker brick per front face (0.20.0), its course
            # and column keyed by the tile variant.
            variant = tile_variant(x, y, salt=1)
            brick_y = top + top_height + 1 if variant % 2 == 0 else course + 1
            brick_x = left + 2 + variant * 4
            pygame.draw.rect(
                screen, shade(front, 0.78),
                (brick_x, brick_y, 7, max(2, (tile - top_height) // 2 - 2)),
            )
            wall_seam_x = left + (6 if (x + y) % 2 == 0 else 15)
            pygame.draw.line(
                screen, mortar,
                (wall_seam_x, top + top_height), (wall_seam_x, course),
            )
            pygame.draw.line(
                screen, mortar,
                (wall_seam_x, course), (wall_seam_x, top + tile - 2),
            )
            # Biome decals at the base corners of the front face
            # (rubble against the wall, moss/ember/frost creeping
            # up from the floor), clear of the side strip and the
            # centre column where a wall torch hangs.
            _draw_tile_decals(
                screen, x, y, left=left, top=top, tile=tile,
                tile_color=front, biome=biome, depth=depth,
                surface=SURFACE_WALL_FRONT,
                bounds=(
                    left + 2,
                    top + top_height + 2,
                    left + tile - 2 - side_width,
                    top + tile - 3,
                ),
                palette=palette, visible=visible, brightness=brightness,
            )
    except Exception:  # noqa: BLE001, S110 - texture must never crash a frame
        pass  # Texture is decoration; the plain tile is already drawn.


def draw_stairs(
    screen: pygame.Surface,
    position: tuple[int, int],
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Stairs: descending steps plus the ``>`` glyph, dimmed from memory."""
    left, top = position[0] * tile, position[1] * tile
    stairs_color = semantic_color(palette, "stairs")
    color = dim(stairs_color, 2) if dimmed else stairs_color
    if mode == RENDERER_SPRITES:
        try:
            for step in range(3):
                width = tile - 6 - step * 5
                pygame.draw.rect(
                    screen,
                    color,
                    (left + 3, top + 5 + step * 6, width, 3),
                )
                # Dark riser under each tread (0.20.0) so the steps
                # read as descending, not three floating bars.
                pygame.draw.line(
                    screen, dim(color, 2),
                    (left + 3, top + 8 + step * 6),
                    (left + 2 + width, top + 8 + step * 6),
                )
            glyph = font.render(">", True, color)
            screen.blit(glyph, (left + tile - 9, top + 2))
            return
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    glyph = font.render(">", True, color)
    screen.blit(glyph, (left + 7, top + 3))


def draw_trap(
    screen: pygame.Surface,
    trap: Trap,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """A revealed trap: spikes or a snare loop, plus its glyph.

    Only revealed traps are ever passed here (hidden traps draw
    nothing, so the board never leaks them). A triggered trap is
    spent: drawn flattened/dimmed so it reads as safe. A disarmed
    trap is spent too, but crossed out, so dismantled never reads
    as sprung. The glyph is drawn in both modes, so trap type
    never depends on color alone.
    """
    left, top = trap.position[0] * tile, trap.position[1] * tile
    center = _center(trap.position, tile)
    base = trap_color(palette, key=trap.key, default_color=trap.color)
    color = dim(base, 2) if dimmed or trap.triggered else base
    if mode == RENDERER_SPRITES:
        try:
            if trap.effect == "dart":  # wall slit + bolt; raised when armed
                pygame.draw.rect(screen, dim(color, 2), (left + 3, top + 3, tile - 6, 5))
                pygame.draw.line(screen, color, (left + 5, top + tile // 2), (left + tile - 5, top + tile // 2), 2)
                pygame.draw.polygon(screen, color, [(left + tile - 5, top + tile // 2 - 3), (left + tile - 2, top + tile // 2), (left + tile - 5, top + tile // 2 + 3)])
                if trap.armed:
                    pygame.draw.circle(screen, color, center, 3)
            elif trap.effect == "alarm":  # bell: dome + clapper
                pygame.draw.arc(screen, color, (left + 5, top + 4, tile - 10, tile - 8), 0, 3.15, 2)
                pygame.draw.line(screen, color, (left + 4, top + tile - 7), (left + tile - 4, top + tile - 7), 2)
                pygame.draw.circle(screen, color, (center[0], top + tile - 4), 2)
            elif trap.effect == "teleport":  # rune circle + star
                pygame.draw.circle(screen, color, center, 8, 2)
                for dx, dy in ((0, -6), (0, 6), (-6, 0), (6, 0)):
                    pygame.draw.line(screen, color, center, (center[0] + dx, center[1] + dy), 2)
            elif trap.damage > 0:  # spike trap: three spikes on a plate
                plate = dim(color, 2)
                pygame.draw.rect(screen, plate, (left + 3, top + tile - 7, tile - 6, 3))
                height = 4 if trap.triggered else 11
                for offset in (6, 12, 18):
                    pygame.draw.polygon(
                        screen,
                        color,
                        [
                            (left + offset - 3, top + tile - 7),
                            (left + offset, top + tile - 7 - height),
                            (left + offset + 3, top + tile - 7),
                        ],
                    )
            else:  # snare trap: a rope loop, slack once triggered
                radius = 5 if trap.triggered else 8
                pygame.draw.circle(screen, color, center, radius, 2)
                pygame.draw.circle(screen, color, center, 2)
                pygame.draw.line(
                    screen, color, (center[0] + radius, center[1]),
                    (left + tile - 3, top + 4), 2,
                )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    if trap.disarmed:
        # Dismantled, not sprung: a cross over the tile in both
        # modes, so a disarmed trap never reads as one that fired
        # (those only flatten/dim). Drawn under the glyph.
        pygame.draw.line(
            screen, color, (left + 4, top + 4),
            (left + tile - 4, top + tile - 4), 2,
        )
        pygame.draw.line(
            screen, color, (left + tile - 4, top + 4),
            (left + 4, top + tile - 4), 2,
        )
    glyph = font.render(trap.glyph, True, color)
    screen.blit(
        glyph,
        (left + tile - glyph.get_width() - 1, top + tile - glyph.get_height()),
    )


def draw_door(
    screen: pygame.Surface,
    door: LockedDoor,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """A locked (or opened) door: barred slab plus keyhole, both modes.

    Locked doors keep a ``+`` glyph and a filled keyhole; opened
    doors draw as an open frame with the glyph gone, so state never
    depends on color alone.
    """
    left, top = door.position[0] * tile, door.position[1] * tile
    center = _center(door.position, tile)
    base = semantic_color(palette, "door")
    color = dim(base, 2) if dimmed else base
    if mode == RENDERER_SPRITES:
        try:
            pygame.draw.rect(
                screen, dim(color, 2), (left + 3, top + 2, tile - 6, tile - 4)
            )
            pygame.draw.rect(
                screen, color, (left + 3, top + 2, tile - 6, tile - 4), 2
            )
            if door.locked:
                for offset in (8, 12, 16):  # bars
                    pygame.draw.line(
                        screen, color,
                        (left + offset, top + 3), (left + offset, top + tile - 3), 2,
                    )
                pygame.draw.circle(screen, COLOR_OUTLINE, center, 3)
                pygame.draw.line(
                    screen, COLOR_OUTLINE, center, (center[0], center[1] + 5), 2
                )
            else:
                pygame.draw.line(
                    screen, color,
                    (left + 5, top + tile - 3), (left + tile - 5, top + 3), 2,
                )
            return
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    pygame.draw.rect(screen, dim(color, 2), (left + 2, top + 2, tile - 4, tile - 4))
    pygame.draw.rect(screen, color, (left + 2, top + 2, tile - 4, tile - 4), 2)
    if door.locked:
        glyph = font.render("+", True, color)
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


# Decor accents: shape-distinct per kind (ellipse ripple, jagged
# crack, diamond, crystal shards, rubble dots), so decor never
# reads by color alone and never resembles a trap glyph.
_DECOR_COLORS = {
    "rubble": (150, 145, 160),
    "puddle": (90, 160, 220),
    "ember_crack": (255, 140, 60),
    "ice_patch": (180, 225, 250),
    "crystal": (190, 140, 255),
}


def draw_pillar(
    screen: pygame.Surface,
    position: tuple[int, int],
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """A solid room pillar: plinth, fluted shaft, capital.

    Drawn over its wall tile; the column silhouette (narrower than
    the tile, with floor visible at the sides) distinguishes it
    from solid wall mass in both renderers.
    """
    left, top = position[0] * tile, position[1] * tile
    base = semantic_color(palette, "wall")
    color = dim(base, 2) if dimmed else base
    if mode == RENDERER_SPRITES:
        try:
            pygame.draw.rect(
                screen, shade(color, 0.7), (left + 3, top + tile - 5, tile - 6, 3)
            )
            pygame.draw.rect(
                screen, color, (left + 6, top + 4, tile - 12, tile - 9)
            )
            pygame.draw.rect(
                screen, shade(color, 1.3), (left + 4, top + 2, tile - 8, 3)
            )
            for offset in (9, 12, 15):  # fluting
                pygame.draw.line(
                    screen, shade(color, 0.65),
                    (left + offset, top + 6), (left + offset, top + tile - 6),
                )
            pygame.draw.line(
                screen, shade(color, 1.45),
                (left + 6, top + 5), (left + 6, top + tile - 6),
            )
            return
        except Exception:  # noqa: BLE001, S110 - fall back below
            pass
    pygame.draw.rect(screen, color, (left + 5, top + 3, tile - 10, tile - 6), 2)
    pygame.draw.line(
        screen, color, (left + 5, top + 3), (left + tile - 5, top + tile - 3), 1
    )
    pygame.draw.line(
        screen, color, (left + tile - 5, top + 3), (left + 5, top + tile - 3), 1
    )


def draw_decor(
    screen: pygame.Surface,
    position: tuple[int, int],
    kind: str,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
) -> None:
    """Walkable biome decor on a floor tile (never a hazard)."""
    left, top = position[0] * tile, position[1] * tile
    cx, cy = _center(position, tile)
    base = _DECOR_COLORS.get(kind, (160, 160, 160))
    color = dim(base, 2) if dimmed else base
    if kind == "puddle":
        pygame.draw.ellipse(screen, color, (left + 3, top + 8, tile - 6, 9))
        pygame.draw.arc(
            screen, shade(color, 1.5), (left + 7, top + 10, tile - 14, 6),
            0.2, 2.9, 1,
        )
    elif kind == "ember_crack":
        points = [
            (left + 3, cy + 3), (left + 8, cy - 1), (left + 12, cy + 2),
            (left + 16, cy - 3), (left + tile - 3, cy),
        ]
        pygame.draw.lines(screen, shade(color, 0.55), False, points, 3)
        pygame.draw.lines(screen, color, False, points, 1)
    elif kind == "ice_patch":
        pygame.draw.polygon(
            screen, color,
            [(cx, top + 4), (left + tile - 4, cy), (cx, top + tile - 4),
             (left + 4, cy)],
            1,
        )
        pygame.draw.line(screen, color, (cx - 4, cy), (cx + 4, cy), 1)
    elif kind == "crystal":
        for dx, height in ((-5, 9), (0, 13), (5, 8)):
            pygame.draw.polygon(
                screen, color,
                [(cx + dx - 2, top + tile - 5), (cx + dx, top + tile - 5 - height),
                 (cx + dx + 2, top + tile - 5)],
            )
    else:  # rubble
        for dx, dy, radius in ((-6, 3, 3), (0, -2, 4), (6, 4, 2), (3, 6, 2)):
            pygame.draw.circle(screen, color, (cx + dx, cy + dy), radius)
            pygame.draw.circle(
                screen, shade(color, 1.35), (cx + dx - 1, cy + dy - 1), 1
            )


_FEATURE_COLORS = {
    "moss_patch": "feature_moss",
    "lava_vent": "feature_vent",
    "slick_ice": "feature_ice",
    "aether_rift": "feature_rift",
}
_FEATURE_GLYPHS = {
    "moss_patch": "%",
    "lava_vent": "^",
    "slick_ice": "~",
    "aether_rift": "@",
}


def draw_biome_feature(
    screen: pygame.Surface,
    feature: BiomeFeature,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    vent_warning: bool = False,
) -> None:
    """Biome-mechanic terrain (core/biome_mechanics.py).

    Shape first, color second, in both renderers: moss is a clump
    of blobs with a ``+`` (gone once withered), a vent is a grate
    ring that gains a ``!`` plate on its warning turn, slick ice
    is a bright sheet with slide chevrons (never the decor ice
    diamond outline), and a rift is a tall portal diamond. A glyph
    rides in the corner in both modes, like trap glyphs.
    """
    left, top = feature.position[0] * tile, feature.position[1] * tile
    cx, cy = _center(feature.position, tile)
    base = semantic_color(
        palette, _FEATURE_COLORS.get(feature.kind, "feature_rift")
    )
    color = dim(base, 2) if dimmed or feature.spent else base
    if mode == RENDERER_SPRITES:
        try:
            if feature.kind == "moss_patch":
                for dx, dy, radius in (
                    (-6, 3, 5), (0, -2, 6), (6, 3, 5), (0, 5, 5),
                ):
                    pygame.draw.circle(
                        screen, shade(color, 0.55), (cx + dx, cy + dy), radius
                    )
                    pygame.draw.circle(
                        screen, color, (cx + dx - 1, cy + dy - 1),
                        max(2, radius - 2),
                    )
                if not feature.spent:
                    pygame.draw.line(
                        screen, COLOR_OUTLINE, (cx - 3, cy), (cx + 3, cy), 2
                    )
                    pygame.draw.line(
                        screen, COLOR_OUTLINE, (cx, cy - 3), (cx, cy + 3), 2
                    )
            elif feature.kind == "lava_vent":
                pygame.draw.circle(screen, shade(color, 0.4), (cx, cy), 9)
                pygame.draw.circle(screen, color, (cx, cy), 9, 2)
                for offset in (-5, 0, 5):  # grate bars
                    pygame.draw.line(
                        screen, color,
                        (cx + offset, cy - 7), (cx + offset, cy + 7), 2,
                    )
                pygame.draw.circle(screen, shade(color, 1.4), (cx, cy), 3)
            elif feature.kind == "slick_ice":
                pygame.draw.rect(
                    screen, shade(color, 0.75),
                    (left + 2, top + 3, tile - 4, tile - 6),
                )
                pygame.draw.rect(
                    screen, color, (left + 2, top + 3, tile - 4, tile - 6), 1
                )
                for offset in (-6, 1):  # slide chevrons
                    pygame.draw.lines(
                        screen, COLOR_OUTLINE, False,
                        [(cx + offset, cy - 4), (cx + offset + 4, cy),
                         (cx + offset, cy + 4)],
                        2,
                    )
            else:  # aether_rift: tall portal diamond, dark core
                points = [
                    (cx, top + 2), (cx + 6, cy), (cx, top + tile - 2),
                    (cx - 6, cy),
                ]
                pygame.draw.polygon(screen, shade(color, 0.5), points)
                pygame.draw.polygon(screen, color, points, 2)
                pygame.draw.polygon(
                    screen, COLOR_OUTLINE,
                    [(cx, top + 7), (cx + 3, cy), (cx, top + tile - 7),
                     (cx - 3, cy)],
                )
        except Exception:  # noqa: BLE001, S110 - glyph below still draws
            pass
    else:
        # Shapes fallback: flat silhouette per kind.
        if feature.kind == "moss_patch":
            pygame.draw.circle(screen, color, (cx, cy), 8, 2)
        elif feature.kind == "lava_vent":
            pygame.draw.circle(screen, color, (cx, cy), 8, 2)
            pygame.draw.line(screen, color, (cx - 8, cy), (cx + 8, cy), 2)
        elif feature.kind == "slick_ice":
            pygame.draw.rect(
                screen, color, (left + 3, top + 5, tile - 6, tile - 10), 2
            )
        else:
            pygame.draw.polygon(
                screen, color,
                [(cx, top + 3), (cx + 6, cy), (cx, top + tile - 3),
                 (cx - 6, cy)],
                2,
            )
    if feature.kind == "lava_vent" and vent_warning and not dimmed:
        # Warning plate: the eruption telegraph, above the grate.
        pygame.draw.rect(screen, color, (cx - 6, top - 2, 12, 14))
        pygame.draw.rect(screen, COLOR_OUTLINE, (cx - 6, top - 2, 12, 14), 1)
        mark = font.render("!", True, COLOR_OUTLINE)
        screen.blit(
            mark, (cx - mark.get_width() // 2, top - 2)
        )
        return
    glyph = font.render(
        _FEATURE_GLYPHS.get(feature.kind, "?"), True, color
    )
    screen.blit(
        glyph,
        (left + tile - glyph.get_width() - 1, top + tile - glyph.get_height()),
    )


def draw_vault_trim(
    screen: pygame.Surface,
    position: tuple[int, int],
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
) -> None:
    """Gold corner ticks marking vault-chamber floor."""
    left, top = position[0] * tile, position[1] * tile
    base = COLOR_ELITE
    color = dim(base, 2) if dimmed else base
    for corner_x, corner_y, dx, dy in (
        (left + 1, top + 1, 1, 1),
        (left + tile - 2, top + 1, -1, 1),
        (left + 1, top + tile - 2, 1, -1),
        (left + tile - 2, top + tile - 2, -1, -1),
    ):
        pygame.draw.line(
            screen, color, (corner_x, corner_y), (corner_x + 4 * dx, corner_y), 1
        )
        pygame.draw.line(
            screen, color, (corner_x, corner_y), (corner_x, corner_y + 4 * dy), 1
        )




def draw_xp_bar(
    screen: pygame.Surface,
    rect: tuple[int, int, int, int],
    fraction: float,
    *,
    mode: str,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Hero XP bar under the HP bar (both renderers).

    Violet ``xp`` semantic fill with quarter ticks, mirroring
    ``draw_hp_bar`` so progress reads by position as well as by the
    ``Lv / Rank / XP`` text beside it — never by color alone.
    """
    left, top, width, height = rect
    fraction = max(0.0, min(1.0, fraction))
    fill = semantic_color(palette, "xp")
    pygame.draw.rect(screen, (10, 10, 16), rect)
    filled = round((width - 2) * fraction)
    if filled > 0:
        pygame.draw.rect(
            screen, fill, (left + 1, top + 1, filled, height - 2)
        )
        if mode == RENDERER_SPRITES and height > 5:
            pygame.draw.rect(
                screen, shade(fill, 1.45),
                (left + 1, top + 1, filled, max(1, (height - 2) // 2)),
            )
    for quarter in (1, 2, 3):
        tick_x = left + 1 + round((width - 2) * quarter / 4)
        pygame.draw.line(
            screen, (10, 10, 16), (tick_x, top + 1), (tick_x, top + height - 2)
        )
    pygame.draw.rect(screen, shade(fill, 0.7), rect, 1)


def draw_secret_door(
    screen: pygame.Surface,
    secret: SecretRoom,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """A *revealed* secret door: cracked slab, or the open gap.

    Only ever called once the hero has found the fake wall, so it
    can afford to read clearly: a wall slab split by a jagged
    crack with a draft notch (``?`` glyph in shapes) while shut,
    and a dark open frame once opened. State is shape, not color.
    """
    left, top = secret.door[0] * tile, secret.door[1] * tile
    center = _center(secret.door, tile)
    base = semantic_color(palette, "secret_door")
    color = dim(base, 2) if dimmed else base
    if secret.opened:
        pygame.draw.rect(
            screen, dim(color, 3), (left + 3, top + 2, tile - 6, tile - 4)
        )
        pygame.draw.rect(
            screen, color, (left + 3, top + 2, tile - 6, tile - 4), 2
        )
        pygame.draw.line(
            screen, color,
            (left + 5, top + tile - 3), (left + tile - 5, top + 3), 2,
        )
        return
    if mode == RENDERER_SPRITES:
        try:
            pygame.draw.rect(
                screen, dim(color, 2), (left + 2, top + 2, tile - 4, tile - 4)
            )
            pygame.draw.rect(
                screen, color, (left + 2, top + 2, tile - 4, tile - 4), 2
            )
            crack = [
                (center[0] - 2, top + 3), (center[0] + 2, top + 8),
                (center[0] - 3, top + 13), (center[0] + 1, top + tile - 3),
            ]
            pygame.draw.lines(screen, COLOR_OUTLINE, False, crack, 3)
            pygame.draw.lines(screen, color, False, crack, 1)
            pygame.draw.circle(screen, color, (center[0] + 5, center[1]), 2)
            return
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    pygame.draw.rect(screen, dim(color, 2), (left + 2, top + 2, tile - 4, tile - 4))
    pygame.draw.rect(screen, color, (left + 2, top + 2, tile - 4, tile - 4), 2)
    glyph = font.render("?", True, color)
    screen.blit(
        glyph,
        (center[0] - glyph.get_width() // 2,
         center[1] - glyph.get_height() // 2),
    )


def draw_sealed_door(
    screen: pygame.Surface,
    vault: SealedVault,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """A sealed vault door: barred slab with a gold seal ring.

    Unlike the secret door, the sealed door is meant to be seen:
    it advertises the gamble behind it. While sealed, a gold
    ring (the wax-and-ward seal) sits over the bars; once broken,
    it draws as an open frame like the other doors, so state is
    shape, not color alone. ``§`` glyph in shapes mode.
    """
    left, top = vault.door[0] * tile, vault.door[1] * tile
    center = _center(vault.door, tile)
    base = semantic_color(palette, "door")
    color = dim(base, 2) if dimmed else base
    seal = dim(COLOR_ELITE, 2) if dimmed else COLOR_ELITE
    if vault.opened:
        pygame.draw.rect(
            screen, dim(color, 3), (left + 3, top + 2, tile - 6, tile - 4)
        )
        pygame.draw.rect(
            screen, color, (left + 3, top + 2, tile - 6, tile - 4), 2
        )
        return
    if mode == RENDERER_SPRITES:
        try:
            pygame.draw.rect(
                screen, dim(color, 2), (left + 3, top + 2, tile - 6, tile - 4)
            )
            pygame.draw.rect(
                screen, color, (left + 3, top + 2, tile - 6, tile - 4), 2
            )
            for bar_y in (top + tile // 3, top + 2 * tile // 3):
                pygame.draw.line(
                    screen, color, (left + 4, bar_y), (left + tile - 4, bar_y), 2
                )
            pygame.draw.circle(
                screen, seal, center, max(3, tile // 5), 2
            )
            pygame.draw.circle(screen, seal, center, 1)
            return
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    pygame.draw.rect(screen, dim(color, 2), (left + 2, top + 2, tile - 4, tile - 4))
    pygame.draw.rect(screen, color, (left + 2, top + 2, tile - 4, tile - 4), 2)
    glyph = font.render("§", True, seal)
    screen.blit(
        glyph,
        (center[0] - glyph.get_width() // 2,
         center[1] - glyph.get_height() // 2),
    )


class ChestBearer(Protocol):
    """What :func:`draw_chest` reads: a chest tile and its flag.

    ``SecretRoom`` is the usual bearer; the boss chest is drawn
    through a lightweight namespace with the same two attributes.
    """

    chest: Point
    chest_opened: bool


def draw_chest(
    screen: pygame.Surface,
    secret: ChestBearer,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """The secret-room chest: banded coffer, shut or sprung open.

    A mimic's chest looks exactly like a real cache's until it
    opens — that is the gamble. Once opened (cache claimed or
    mimic woken) the lid stands up and the coffer reads empty.
    ``$`` glyph in shapes mode.
    """
    left, top = secret.chest[0] * tile, secret.chest[1] * tile
    center = _center(secret.chest, tile)
    base = semantic_color(palette, "chest")
    color = dim(base, 2) if dimmed else base
    if mode == RENDERER_SPRITES:
        try:
            body = (left + 3, top + 10, tile - 6, tile - 13)
            pygame.draw.rect(screen, dim(color, 2), body)
            pygame.draw.rect(screen, color, body, 2)
            if secret.chest_opened:
                # Lid flipped up behind the coffer; dark empty inside.
                pygame.draw.rect(
                    screen, dim(color, 2), (left + 3, top + 2, tile - 6, 7)
                )
                pygame.draw.rect(
                    screen, color, (left + 3, top + 2, tile - 6, 7), 2
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE, (left + 5, top + 11, tile - 10, 4)
                )
            else:
                # Domed lid with a centre band and clasp.
                pygame.draw.rect(
                    screen, color, (left + 3, top + 6, tile - 6, 6)
                )
                pygame.draw.rect(
                    screen, _lit(color, 1.3), (left + 3, top + 6, tile - 6, 2)
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE, (left + 3, top + 6, tile - 6, 6), 1
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE, (center[0] - 2, top + 9, 4, 5)
                )
                pygame.draw.circle(screen, color, center, 1)
            for band_x in (left + 6, left + tile - 8):
                pygame.draw.line(
                    screen, color, (band_x, top + 10), (band_x, top + tile - 3), 2
                )
            return
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    pygame.draw.rect(screen, dim(color, 2), (left + 3, top + 7, tile - 6, tile - 10))
    pygame.draw.rect(screen, color, (left + 3, top + 7, tile - 6, tile - 10), 2)
    if not secret.chest_opened:
        pygame.draw.line(
            screen, color, (left + 3, top + 12), (left + tile - 3, top + 12), 2
        )
    glyph = font.render("$", True, color)
    screen.blit(
        glyph,
        (center[0] - glyph.get_width() // 2,
         center[1] - glyph.get_height() // 2 + 2),
    )


def draw_gamblers_chest(
    screen: pygame.Surface,
    chest: GamblersChest,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """The Gambler's Chest: a violet coffer with a coin emblem.

    The silhouette is the chest family's, but the violet body
    (the ``gamblers_chest`` semantic color) and the gold coin
    roundel on the lid mark it as the wager at a glance — it is
    never a mimic and never reads as a loot chest. Once played,
    the lid stands up and the coffer reads empty, like a sprung
    cache. ``¢`` glyph in shapes mode.
    """
    left, top = chest.position[0] * tile, chest.position[1] * tile
    center = _center(chest.position, tile)
    base = semantic_color(palette, "gamblers_chest")
    color = dim(base, 2) if dimmed or chest.played else base
    coin = semantic_color(palette, "chest")
    if mode == RENDERER_SPRITES:
        try:
            body = (left + 3, top + 10, tile - 6, tile - 13)
            pygame.draw.rect(screen, dim(color, 2), body)
            pygame.draw.rect(screen, color, body, 2)
            if chest.played:
                # Lid flipped up behind the coffer; dark empty inside.
                pygame.draw.rect(
                    screen, dim(color, 2), (left + 3, top + 2, tile - 6, 7)
                )
                pygame.draw.rect(
                    screen, color, (left + 3, top + 2, tile - 6, 7), 2
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE, (left + 5, top + 11, tile - 10, 4)
                )
            else:
                # Domed lid with a centre band and the coin roundel.
                pygame.draw.rect(
                    screen, color, (left + 3, top + 6, tile - 6, 6)
                )
                pygame.draw.rect(
                    screen, _lit(color, 1.3), (left + 3, top + 6, tile - 6, 2)
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE, (left + 3, top + 6, tile - 6, 6), 1
                )
                pygame.draw.circle(
                    screen, coin, (center[0], top + 12), 4
                )
                pygame.draw.circle(
                    screen, COLOR_OUTLINE, (center[0], top + 12), 4, 1
                )
                pygame.draw.circle(
                    screen, dim(coin, 2), (center[0], top + 12), 1
                )
            for band_x in (left + 6, left + tile - 8):
                pygame.draw.line(
                    screen, color, (band_x, top + 10), (band_x, top + tile - 3), 2
                )
            return
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    pygame.draw.rect(screen, dim(color, 2), (left + 3, top + 7, tile - 6, tile - 10))
    pygame.draw.rect(screen, color, (left + 3, top + 7, tile - 6, tile - 10), 2)
    if not chest.played:
        pygame.draw.line(
            screen, color, (left + 3, top + 12), (left + tile - 3, top + 12), 2
        )
    glyph = font.render(chest.glyph, True, color)
    screen.blit(
        glyph,
        (center[0] - glyph.get_width() // 2,
         center[1] - glyph.get_height() // 2 + 2),
    )


def draw_wishing_well(
    screen: pygame.Surface,
    well: WishingWell,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """The Wishing Well: a stone ring of water that grants a wish.

    A squat circular well — a gray stone rim around bright
    water (the ``wishing_well`` semantic color) with a single
    sparkle on the surface. Once a wish is made the water is
    gone: the ring stands dim around a dark, dry bottom, so
    ready vs spent never depends on color alone. ``°`` glyph
    in shapes mode. Only explored wells are ever passed here.
    """
    center = _center(well.position, tile)
    base = semantic_color(palette, "wishing_well")
    color = dim(base, 2) if dimmed or well.spent else base
    stone = dim(color, 2)
    if mode == RENDERER_SPRITES:
        try:
            # Stone rim: a thick ring; the inside is water
            # while the well is ready, dry dark once spent.
            pygame.draw.circle(screen, stone, center, tile // 2 - 2)
            pygame.draw.circle(
                screen, COLOR_OUTLINE, center, tile // 2 - 2, 1
            )
            if well.spent:
                pygame.draw.circle(
                    screen, COLOR_OUTLINE, center, tile // 2 - 7
                )
                # A crack across the dry bottom.
                pygame.draw.line(
                    screen, stone,
                    (center[0] - 4, center[1] - 3),
                    (center[0] + 3, center[1] + 4), 1,
                )
            else:
                pygame.draw.circle(screen, color, center, tile // 2 - 7)
                pygame.draw.circle(
                    screen, _lit(color, 1.4), center, tile // 2 - 7, 1
                )
                # One sparkle riding the water's surface.
                pygame.draw.circle(
                    screen, _lit(color, 1.6),
                    (center[0] - 3, center[1] - 3), 1,
                )
            return
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    pygame.draw.circle(screen, dim(color, 2), center, tile // 2 - 2)
    pygame.draw.circle(screen, color, center, tile // 2 - 2, 2)
    if not well.spent:
        pygame.draw.circle(screen, color, center, tile // 2 - 7, 1)
    glyph = font.render(well.glyph, True, color)
    screen.blit(
        glyph,
        (center[0] - glyph.get_width() // 2,
         center[1] - glyph.get_height() // 2),
    )


def draw_portal(
    screen: pygame.Surface,
    pair: PortalPair,
    position: tuple[int, int],
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """One end of a portal pair: a teal ring gate (``Θ`` glyph).

    Both ends draw identically — same ring, same ``portal``
    semantic color, same glyph — so the pair reads as a pair at
    a glance. Sprites mode draws two concentric rings with a
    bright core; shapes mode draws the Θ in a ringed frame.
    Portals never spend, so there is no spent state to draw.
    """
    center = _center(position, tile)
    base = semantic_color(palette, "portal")
    color = dim(base, 2) if dimmed else base
    if mode == RENDERER_SPRITES:
        try:
            pygame.draw.circle(
                screen, dim(color, 2), center, tile // 2 - 2
            )
            pygame.draw.circle(screen, color, center, tile // 2 - 2, 2)
            pygame.draw.circle(screen, _lit(color, 1.3), center, tile // 4, 2)
            pygame.draw.circle(screen, color, center, 2)
            return
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    pygame.draw.circle(screen, color, center, tile // 2 - 3, 2)
    glyph = font.render(pair.glyph, True, color)
    screen.blit(
        glyph,
        (center[0] - glyph.get_width() // 2,
         center[1] - glyph.get_height() // 2),
    )


def draw_shrine(
    screen: pygame.Surface,
    shrine: Shrine,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """A shrine: stone altar plus glowing orb or ward shield.

    Healing shrines carry an orb with a cross and the ``&`` glyph;
    ward shrines carry a shield with a ward rune and the ``§``
    glyph; forge shrines carry a small anvil with a flame tongue
    and the ``†`` glyph (hexagon backing in shapes mode) —
    silhouette and glyph, drawn in both modes like trap glyphs,
    distinguish the kinds without color. A spent shrine is
    dimmed, cracked, and its orb/shield/anvil is gone, so ready
    vs spent never depends on color alone either. Only explored
    shrines are ever passed here.
    """
    draw_shadow(screen, shrine.position, tile=tile, mode=mode, scale=1.1)
    left = shrine.position[0] * tile + offset[0]
    top = shrine.position[1] * tile + offset[1]
    center = (
        _center(shrine.position, tile)[0] + offset[0],
        _center(shrine.position, tile)[1] + offset[1],
    )
    base = shrine_color(palette, key=shrine.key, default_color=shrine.color)
    color = dim(base, 2) if dimmed or shrine.spent else base
    stone = dim(color, 2)
    if mode == RENDERER_SPRITES:
        try:
            # Altar slab and steps.
            pygame.draw.rect(
                screen, stone, (left + 3, top + tile - 8, tile - 6, 5)
            )
            pygame.draw.rect(
                screen, color, (left + 3, top + tile - 8, tile - 6, 5), 1
            )
            pygame.draw.rect(
                screen, stone, (left + 6, top + tile - 12, tile - 12, 4)
            )
            # Two pillars holding the orb.
            for pillar in (7, tile - 9):
                pygame.draw.rect(
                    screen, stone, (left + pillar, top + 9, 3, tile - 21)
                )
                pygame.draw.rect(
                    screen, color, (left + pillar, top + 9, 3, tile - 21), 1
                )
            if shrine.spent:
                # Crack across the slab; no orb, no glow.
                pygame.draw.line(
                    screen, COLOR_OUTLINE,
                    (left + 8, top + tile - 12), (left + 13, top + tile - 4), 2,
                )
                pygame.draw.line(
                    screen, COLOR_OUTLINE,
                    (left + 13, top + tile - 8), (left + 18, top + tile - 11), 2,
                )
            elif shrine.effect == "ward":
                # Ward shield with a rune: a pointed shield, not an
                # orb, so the kinds differ by silhouette alone.
                shield = [
                    (center[0] - 6, top + 2), (center[0] + 6, top + 2),
                    (center[0] + 6, top + 8), (center[0], top + 14),
                    (center[0] - 6, top + 8),
                ]
                pygame.draw.polygon(screen, color, shield)
                pygame.draw.polygon(screen, COLOR_OUTLINE, shield, 1)
                pygame.draw.line(
                    screen, COLOR_OUTLINE,
                    (center[0], top + 4), (center[0], top + 11), 2,
                )
                pygame.draw.line(
                    screen, COLOR_OUTLINE,
                    (center[0] - 3, top + 6), (center[0] + 3, top + 6), 2,
                )
                for dx, dy in ((-9, 0), (9, 0), (0, -3)):  # sparkles
                    pygame.draw.line(
                        screen, color,
                        (center[0] + dx, top + 8 + dy),
                        (center[0] + dx, top + 11 + dy), 1,
                    )
            elif shrine.effect == "forge":
                # A small anvil with a flame tongue: flat striking
                # face, horn, narrow waist, flared base — the forge
                # room's silhouette at shrine scale, so the kind
                # differs by silhouette alone.
                flame = [
                    (center[0] - 2, top + 3), (center[0] + 2, top + 3),
                    (center[0], top),
                ]
                pygame.draw.polygon(screen, color, flame)
                pygame.draw.rect(
                    screen, color, (center[0] - 7, top + 3, 14, 3)
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE,
                    (center[0] - 7, top + 3, 14, 3), 1,
                )
                pygame.draw.rect(
                    screen, color, (center[0] + 7, top + 4, 3, 2)
                )
                pygame.draw.rect(
                    screen, stone, (center[0] - 2, top + 6, 4, 3)
                )
                pygame.draw.rect(
                    screen, color, (center[0] - 5, top + 9, 10, 3)
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE,
                    (center[0] - 5, top + 9, 10, 3), 1,
                )
            else:
                # Glowing orb with a healing cross.
                pygame.draw.circle(screen, color, (center[0], top + 8), 5)
                pygame.draw.circle(
                    screen, COLOR_OUTLINE, (center[0], top + 8), 5, 1
                )
                pygame.draw.line(
                    screen, COLOR_OUTLINE,
                    (center[0] - 3, top + 8), (center[0] + 3, top + 8), 2,
                )
                pygame.draw.line(
                    screen, COLOR_OUTLINE,
                    (center[0], top + 5), (center[0], top + 11), 2,
                )
                for dx, dy in ((-8, -2), (8, -2), (0, -7)):  # sparkles
                    pygame.draw.line(
                        screen, color,
                        (center[0] + dx, top + 8 + dy),
                        (center[0] + dx, top + 11 + dy), 1,
                    )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    elif shrine.effect == "ward":
        # Diamond backing in shapes mode: ward vs healing square.
        points = [
            (center[0], center[1] - tile // 3),
            (center[0] + tile // 3, center[1]),
            (center[0], center[1] + tile // 3),
            (center[0] - tile // 3, center[1]),
        ]
        pygame.draw.polygon(screen, stone, points)
        pygame.draw.polygon(screen, color, points, 2)
    elif shrine.effect == "forge":
        # Hexagon backing in shapes mode: forge vs healing square
        # and ward diamond.
        points = [
            (
                center[0] + round((tile // 3) * math.cos(math.radians(60 * i))),
                center[1] + round((tile // 3) * math.sin(math.radians(60 * i))),
            )
            for i in range(6)
        ]
        pygame.draw.polygon(screen, stone, points)
        pygame.draw.polygon(screen, color, points, 2)
    else:
        rect = (center[0] - tile // 4, center[1] - tile // 4, tile // 2, tile // 2)
        pygame.draw.rect(screen, stone, rect)
        pygame.draw.rect(screen, color, rect, 2)
    glyph = font.render(shrine.glyph, True, color)
    if mode == RENDERER_SPRITES:
        # Corner glyph, like traps, so an item dropped on the shrine
        # tile cannot hide what the tile is.
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


def draw_forge(
    screen: pygame.Surface,
    forge: Forge,


    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """A forge: anvil on a stone base with ember glow and ``F`` glyph.

    The anvil silhouette (flat top, horn, waist, base) reads in
    both modes; a spent forge is dimmed and cracked with no glow,
    so ready vs cold never depends on color alone. Only explored
    forges are ever passed here.
    """
    draw_shadow(screen, forge.position, tile=tile, mode=mode, scale=1.1)
    left = forge.position[0] * tile + offset[0]
    top = forge.position[1] * tile + offset[1]
    center = (
        _center(forge.position, tile)[0] + offset[0],
        _center(forge.position, tile)[1] + offset[1],
    )
    base = semantic_color(palette, "forge")
    color = dim(base, 2) if dimmed or forge.spent else base
    iron = dim(color, 2)
    if mode == RENDERER_SPRITES:
        # Stone base slab.
        pygame.draw.rect(
            screen, iron, (left + 3, top + tile - 7, tile - 6, 4)
        )
        pygame.draw.rect(
            screen, color, (left + 3, top + tile - 7, tile - 6, 4), 1
        )
        # Anvil: top plate with horn, narrow waist, foot.
        cx, cy = center
        anvil = [
            (cx - 9, cy - 6), (cx + 5, cy - 6), (cx + 10, cy - 3),
            (cx + 5, cy - 1), (cx + 3, cy - 1), (cx + 3, cy + 3),
            (cx + 6, cy + 6), (cx - 6, cy + 6), (cx - 3, cy + 3),
            (cx - 3, cy - 1), (cx - 9, cy - 1),
        ]
        pygame.draw.polygon(screen, iron, anvil)
        pygame.draw.polygon(screen, color, anvil, 1)
        if forge.spent:
            pygame.draw.line(
                screen, COLOR_OUTLINE,
                (cx - 4, cy - 6), (cx + 1, cy + 5), 2,
            )
        else:
            # Ember glow + sparks above the plate.
            pygame.draw.circle(screen, color, (cx - 2, cy - 9), 2)
            for dx, dy in ((-8, -10), (4, -12), (8, -8)):
                pygame.draw.line(
                    screen, color,
                    (cx + dx, cy + dy), (cx + dx, cy + dy + 3), 1,
                )
    else:
        # Hexagon backing in shapes mode, matching the minimap.
        points = [
            (
                center[0] + round(tile // 3 * math.cos(math.radians(60 * i))),
                center[1] + round(tile // 3 * math.sin(math.radians(60 * i))),
            )
            for i in range(6)
        ]
        pygame.draw.polygon(screen, iron, points)
        pygame.draw.polygon(screen, color, points, 2)
    glyph = font.render(FORGE_GLYPH, True, color)


    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )



def draw_tinker(
    screen: pygame.Surface,
    tinker: Tinker,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """The tinker: a workbench with an anvil, its keeper behind it.

    Silhouette (bench + anvil, no awning) plus the ``¶`` glyph
    distinguish the tinker from the merchant's stall, shrines, and
    items in both modes and palettes; a spent tinker's bench is
    packed away (dimmer, anvil gone). Memory draws are dimmed like
    the merchant's. Only explored tinkers are ever passed here.
    """
    draw_shadow(screen, tinker.position, tile=tile, mode=mode, scale=1.1)
    left = tinker.position[0] * tile + offset[0]
    top = tinker.position[1] * tile + offset[1]
    center = (
        _center(tinker.position, tile)[0] + offset[0],
        _center(tinker.position, tile)[1] + offset[1],
    )
    base = semantic_color(palette, "tinker")
    color = dim(base, 2) if dimmed or tinker.spent else base
    wood = dim(COLOR_WOOD, 2) if dimmed else COLOR_WOOD
    if mode == RENDERER_SPRITES:
        try:
            # Keeper behind the bench: head and shoulders.
            pale = dim((245, 240, 225), 2) if dimmed else (245, 240, 225)
            pygame.draw.circle(screen, pale, (center[0], top + 10), 3)
            pygame.draw.circle(screen, COLOR_OUTLINE, (center[0], top + 10), 3, 1)
            pygame.draw.rect(
                screen, dim(color, 2),
                (center[0] - 4, top + 13, 8, tile - 22),
            )
            # Workbench across the lower tile, with legs.
            pygame.draw.rect(
                screen, wood, (left + 3, top + tile - 10, tile - 6, 4)
            )
            pygame.draw.rect(
                screen, COLOR_OUTLINE,
                (left + 3, top + tile - 10, tile - 6, 4), 1,
            )
            for leg in (5, tile - 7):
                pygame.draw.rect(screen, wood, (left + leg, top + tile - 6, 2, 5))
            if not tinker.spent:
                # The anvil on the bench: flat face, waist, base —
                # the forge shrine's silhouette at bench scale, in
                # dark steel so it never reads as the shrine.
                steel = dim((120, 125, 140), 2) if dimmed else (120, 125, 140)
                anvil = [
                    (left + 6, top + tile - 16), (left + 15, top + tile - 16),
                    (left + 15, top + tile - 14), (left + 12, top + tile - 12),
                    (left + 14, top + tile - 10), (left + 7, top + tile - 10),
                    (left + 9, top + tile - 12), (left + 6, top + tile - 14),
                ]
                pygame.draw.polygon(screen, steel, anvil)
                pygame.draw.polygon(screen, COLOR_OUTLINE, anvil, 1)
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Shapes: round bench backing, distinct from the merchant's
        # square stall by silhouette before the ¶ glyph is read.
        pygame.draw.circle(screen, dim(color, 2), center, tile // 4)
        pygame.draw.circle(screen, color, center, tile // 4, 2)
    glyph = font.render(tinker.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


def draw_cartographer(
    screen: pygame.Surface,
    cartographer: Cartographer,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """The cartographer: a drafting table with its chart spread out.

    Silhouette (slanted table + open parchment chart, no bench or
    awning) plus the ``¤`` glyph distinguish the cartographer from
    the merchant's stall and the tinker's bench in both modes and
    palettes; a spent cartographer's chart is rolled away (a slim
    scroll tube on a bare table, dimmer). Memory draws are dimmed
    like the merchant's. Only explored cartographers are ever
    passed here.
    """
    draw_shadow(screen, cartographer.position, tile=tile, mode=mode, scale=1.1)
    left = cartographer.position[0] * tile + offset[0]
    top = cartographer.position[1] * tile + offset[1]
    center = (
        _center(cartographer.position, tile)[0] + offset[0],
        _center(cartographer.position, tile)[1] + offset[1],
    )
    base = semantic_color(palette, "cartographer")
    color = dim(base, 2) if dimmed or cartographer.spent else base
    wood = dim(COLOR_WOOD, 2) if dimmed else COLOR_WOOD
    if mode == RENDERER_SPRITES:
        try:
            # Keeper behind the table: head and shoulders.
            pale = dim((245, 240, 225), 2) if dimmed else (245, 240, 225)
            pygame.draw.circle(screen, pale, (center[0], top + 10), 3)
            pygame.draw.circle(screen, COLOR_OUTLINE, (center[0], top + 10), 3, 1)
            pygame.draw.rect(
                screen, dim(color, 2),
                (center[0] - 4, top + 13, 8, tile - 22),
            )
            # Drafting table across the lower tile: a slanted
            # board on two legs, tilted up toward the keeper.
            board = [
                (left + 3, top + tile - 8),
                (left + tile - 3, top + tile - 8),
                (left + tile - 5, top + tile - 17),
                (left + 5, top + tile - 17),
            ]
            pygame.draw.polygon(screen, wood, board)
            pygame.draw.polygon(screen, COLOR_OUTLINE, board, 1)
            for leg in (5, tile - 7):
                pygame.draw.rect(screen, wood, (left + leg, top + tile - 8, 2, 6))
            if not cartographer.spent:
                # The open chart: parchment on the board, with an
                # inked route winding across it and a compass dot.
                parchment = dim((238, 228, 195), 2) if dimmed else (238, 228, 195)
                chart = [
                    (left + 6, top + tile - 10),
                    (left + tile - 6, top + tile - 10),
                    (left + tile - 8, top + tile - 16),
                    (left + 8, top + tile - 16),
                ]
                pygame.draw.polygon(screen, parchment, chart)
                ink = dim((60, 55, 45), 2) if dimmed else (60, 55, 45)
                route = [
                    (left + 8, top + tile - 11),
                    (left + tile // 2 - 2, top + tile - 15),
                    (left + tile - 10, top + tile - 12),
                ]
                pygame.draw.lines(screen, ink, False, route, 1)
                for point in route:
                    pygame.draw.circle(screen, ink, point, 1)
            else:
                # Spent: the chart is rolled into a slim tube lying
                # across the bare board.
                parchment = dim((238, 228, 195), 2) if dimmed else (238, 228, 195)
                pygame.draw.rect(
                    screen, parchment,
                    (left + 7, top + tile - 14, tile - 14, 3),
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE,
                    (left + 7, top + tile - 14, tile - 14, 3), 1,
                )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Shapes: diamond backing — the compass rose's silhouette
        # in flat form, distinct from the merchant's square stall
        # and the tinker's round bench before the ¤ glyph is read.
        diamond = [
            (center[0], top + 3),
            (left + tile - 3, center[1]),
            (center[0], top + tile - 3),
            (left + 3, center[1]),
        ]
        pygame.draw.polygon(screen, dim(color, 2), diamond)
        pygame.draw.polygon(screen, color, diamond, 2)
    glyph = font.render(cartographer.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


# -- items ---------------------------------------------------------------





def draw_alchemist(
    screen: pygame.Surface,
    alchemist: Alchemist,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """The alchemist: a bench of bubbling flasks.

    Silhouette (a low bench with two round flasks, no awning or
    drafting board) plus the ``Æ`` glyph distinguish the
    alchemist from the merchant's stall, the tinker's bench, and
    the cartographer's table in both modes and palettes; a spent
    alchemist's flasks are stoppered and still (no bubbles, a
    dimmer bench). Memory draws are dimmed like the merchant's.
    Only explored alchemists are ever passed here.
    """
    draw_shadow(screen, alchemist.position, tile=tile, mode=mode, scale=1.1)
    left = alchemist.position[0] * tile + offset[0]
    top = alchemist.position[1] * tile + offset[1]
    center = (
        _center(alchemist.position, tile)[0] + offset[0],
        _center(alchemist.position, tile)[1] + offset[1],
    )
    base = semantic_color(palette, "alchemist")
    color = dim(base, 2) if dimmed or alchemist.spent else base
    wood = dim(COLOR_WOOD, 2) if dimmed else COLOR_WOOD
    if mode == RENDERER_SPRITES:
        try:
            # Keeper behind the bench: head and shoulders.
            pale = dim((245, 240, 225), 2) if dimmed else (245, 240, 225)
            pygame.draw.circle(screen, pale, (center[0], top + 10), 3)
            pygame.draw.circle(screen, COLOR_OUTLINE, (center[0], top + 10), 3, 1)
            pygame.draw.rect(
                screen, dim(color, 2),
                (center[0] - 4, top + 13, 8, tile - 22),
            )
            # The bench across the lower tile: a flat top on legs.
            pygame.draw.rect(
                screen, wood, (left + 3, top + tile - 12, tile - 6, 3)
            )
            pygame.draw.rect(
                screen, COLOR_OUTLINE, (left + 3, top + tile - 12, tile - 6, 3), 1
            )
            for leg in (5, tile - 7):
                pygame.draw.rect(screen, wood, (left + leg, top + tile - 9, 2, 7))
            brew = dim((120, 235, 160), 2) if dimmed else (120, 235, 160)
            for flask_x, flask_r in ((left + 9, 4), (left + tile - 12, 3)):
                # Neck and round body of a brewing flask, filled
                # with bright liquor while the bench is ready.
                pygame.draw.rect(
                    screen, color,
                    (flask_x - 1, top + tile - 19, 2, 4),
                )
                pygame.draw.circle(
                    screen, color, (flask_x, top + tile - 13), flask_r
                )
                pygame.draw.circle(
                    screen, brew, (flask_x, top + tile - 12), max(1, flask_r - 2)
                )
                if not alchemist.spent:
                    # Bubbles rise in a working brew.
                    pygame.draw.circle(
                        screen, brew, (flask_x - 2, top + tile - 21), 1
                    )
                    pygame.draw.circle(
                        screen, brew, (flask_x + 2, top + tile - 24), 1
                    )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Shapes: flask backing — a narrow neck over a wide round
        # body, distinct from the cartographer's diamond and the
        # tinker's round bench before the Æ glyph is read.
        body = [
            (center[0] - 2, top + 3),
            (center[0] + 2, top + 3),
            (center[0] + 3, center[1] - 2),
            (left + tile - 4, top + tile - 3),
            (left + 4, top + tile - 3),
            (center[0] - 3, center[1] - 2),
        ]
        pygame.draw.polygon(screen, dim(color, 2), body)
        pygame.draw.polygon(screen, color, body, 2)
    glyph = font.render(alchemist.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


def draw_beastmaster(
    screen: pygame.Surface,
    beastmaster: Beastmaster,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """The beastmaster: a keeper standing with her hound.

    Silhouette (an upright keeper beside a four-legged hound,
    no bench, stall, or table) plus the ``Þ`` glyph distinguish
    the beastmaster from the merchant, the tinker, the
    cartographer, and the alchemist in both modes and palettes;
    a spent beastmaster's hound lies down and her camp is
    still. Memory draws are dimmed like the merchant's. Only
    explored beastmasters are ever passed here.
    """
    draw_shadow(screen, beastmaster.position, tile=tile, mode=mode, scale=1.1)
    left = beastmaster.position[0] * tile + offset[0]
    top = beastmaster.position[1] * tile + offset[1]
    center = (
        _center(beastmaster.position, tile)[0] + offset[0],
        _center(beastmaster.position, tile)[1] + offset[1],
    )
    base = semantic_color(palette, "beastmaster")
    color = dim(base, 2) if dimmed or beastmaster.spent else base
    if mode == RENDERER_SPRITES:
        try:
            # Keeper at the back of the tile: head and shoulders.
            pale = dim((245, 240, 225), 2) if dimmed else (245, 240, 225)
            keeper_x = center[0] - tile // 5
            pygame.draw.circle(screen, pale, (keeper_x, top + 8), 3)
            pygame.draw.circle(screen, COLOR_OUTLINE, (keeper_x, top + 8), 3, 1)
            pygame.draw.rect(
                screen, dim(color, 2),
                (keeper_x - 4, top + 11, 8, tile - 20),
            )
            # The hound beside her: body, head, ear, and legs.
            # Ready: standing tall, tail up. Spent: lying down,
            # body low and tail flat.
            hound = color
            if beastmaster.spent:
                body_y = top + tile - 10
                pygame.draw.ellipse(
                    screen, hound, (center[0] - 2, body_y, tile // 2, 6)
                )
                pygame.draw.circle(
                    screen, hound, (center[0] + tile // 2 - 3, body_y + 2), 3
                )
                pygame.draw.line(
                    screen, hound,
                    (center[0] - 2, body_y + 3),
                    (center[0] - 7, body_y + 5), 2,
                )
            else:
                body_y = top + tile - 16
                pygame.draw.ellipse(
                    screen, hound, (center[0] - 2, body_y, tile // 2, 7)
                )
                pygame.draw.circle(
                    screen, hound, (center[0] + tile // 2 - 3, body_y + 1), 4
                )
                # A pricked ear above the head.
                pygame.draw.polygon(
                    screen, hound,
                    [
                        (center[0] + tile // 2 - 5, body_y - 2),
                        (center[0] + tile // 2 - 2, body_y - 6),
                        (center[0] + tile // 2 - 1, body_y - 1),
                    ],
                )
                for leg_x in (center[0] + 1, center[0] + tile // 2 - 6):
                    pygame.draw.rect(
                        screen, hound, (leg_x, body_y + 6, 2, 5)
                    )
                # Tail up while the camp is open.
                pygame.draw.line(
                    screen, hound,
                    (center[0] - 2, body_y + 2),
                    (center[0] - 7, body_y - 4), 2,
                )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Shapes: beast-head backing — a wide head with two
        # pricked ears and a narrow muzzle, distinct from the
        # cartographer's diamond and the alchemist's flask
        # before the Þ glyph is read.
        body = [
            (left + 5, top + 4),
            (left + 8, top + 9),
            (center[0] - 5, top + 7),
            (left + tile - 8, top + 7),
            (left + tile - 5, top + 4),
            (left + tile - 4, top + tile - 8),
            (center[0] + 3, top + tile - 3),
            (center[0] - 3, top + tile - 3),
            (left + 4, top + tile - 8),
        ]
        pygame.draw.polygon(screen, dim(color, 2), body)
        pygame.draw.polygon(screen, color, body, 2)
    glyph = font.render(beastmaster.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


def draw_jeweler(
    screen: pygame.Surface,
    jeweler: Jeweler,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """The jeweler: a cutter behind his bench, a gem on the stone.

    Silhouette (an upright figure behind a low bench with a
    faceted gem resting on it, no stall, table, or camp) plus
    the ``◊`` glyph distinguish the jeweler from the merchant,
    the tinker, the cartographer, the alchemist, and the
    beastmaster in both modes and palettes; a spent jeweler's
    gem is covered and his bench is still. Memory draws are
    dimmed like the merchant's. Only explored jewelers are
    ever passed here.
    """
    draw_shadow(screen, jeweler.position, tile=tile, mode=mode, scale=1.1)
    left = jeweler.position[0] * tile + offset[0]
    top = jeweler.position[1] * tile + offset[1]
    center = (
        _center(jeweler.position, tile)[0] + offset[0],
        _center(jeweler.position, tile)[1] + offset[1],
    )
    base = semantic_color(palette, "jeweler")
    color = dim(base, 2) if dimmed or jeweler.spent else base
    if mode == RENDERER_SPRITES:
        try:
            # The cutter at the back of the tile: head and
            # shoulders above the bench.
            pale = dim((245, 240, 225), 2) if dimmed else (245, 240, 225)
            pygame.draw.circle(screen, pale, (center[0], top + 7), 3)
            pygame.draw.circle(
                screen, COLOR_OUTLINE, (center[0], top + 7), 3, 1
            )
            pygame.draw.rect(
                screen, dim(color, 2),
                (center[0] - 4, top + 10, 8, 8),
            )
            # The bench across the lower tile.
            bench_y = top + tile - 12
            pygame.draw.rect(
                screen, dim(color, 3),
                (left + 4, bench_y, tile - 8, 5),
            )
            for leg_x in (left + 6, left + tile - 8):
                pygame.draw.rect(screen, dim(color, 3), (leg_x, bench_y + 5, 2, 5))
            # The gem on the bench: a faceted lozenge, bright
            # while the bench is open; covered (a plain cloth
            # block) once spent.
            if jeweler.spent:
                pygame.draw.rect(
                    screen, dim(color, 3),
                    (center[0] - 4, bench_y - 5, 8, 5),
                )
            else:
                gem = [
                    (center[0] - 5, bench_y - 3),
                    (center[0] + 5, bench_y - 3),
                    (center[0] + 2, bench_y - 6),
                    (center[0] - 2, bench_y - 6),
                    (center[0], bench_y + 1),
                ]
                pygame.draw.polygon(screen, color, gem)
                pygame.draw.polygon(screen, COLOR_OUTLINE, gem, 1)
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Shapes: gem backing — a wide table edge, a girdle
        # kink, and a pavilion point, distinct from the
        # beastmaster's beast-head and the alchemist's flask
        # before the ◊ glyph is read.
        body = [
            (left + 5, top + 6),
            (left + tile - 5, top + 6),
            (left + tile - 8, top + 13),
            (center[0], top + tile - 4),
            (left + 8, top + 13),
        ]
        pygame.draw.polygon(screen, dim(color, 2), body)
        pygame.draw.polygon(screen, color, body, 2)
    glyph = font.render(jeweler.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


def draw_npc(
    screen: pygame.Surface,
    npc: Npc,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    badge: str = "",
    now_ms: int = 0,
    reduced_motion: bool = False,
) -> None:
    """A friendly wanderer: pale ghost sheet or hooded pack-peddler.

    Silhouette + glyph distinguish the kinds without color (ghost
    ``g`` with a wavy hem and hollow eyes, peddler ``@`` with a
    pack and lantern). ``badge`` is ``"!"`` when an errand is on
    offer or ready to turn in and ``"?"`` while one is in
    progress — a backed plate above the head, like the telegraph
    plate, so quest state is never color alone. Ghosts hover
    (1px bob, stilled by reduced motion); only visible wanderers
    are ever passed here, since they drift and memory would lie.
    """
    color = semantic_color(palette, "npc")
    if normalize_palette(palette) == PALETTE_DEFAULT:
        color = npc.color
    left = npc.position[0] * tile
    top = npc.position[1] * tile
    center = _center(npc.position, tile)
    bob = 0
    if npc.kind == "ghost" and not reduced_motion:
        bob = -1 if (now_ms // 450) % 2 else 0
    if mode == RENDERER_SPRITES:
        draw_shadow(screen, npc.position, tile=tile, mode=mode, scale=0.9)
        try:
            x, y = center
            y += bob
            if npc.kind == "ghost":
                # Sheet: domed head, straight sides, wavy hem.
                sheet = [
                    (x - 6, y + 8), (x - 6, y - 3), (x - 3, y - 8),
                    (x + 3, y - 8), (x + 6, y - 3), (x + 6, y + 8),
                    (x + 3, y + 5), (x, y + 8), (x - 3, y + 5),
                ]
                pygame.draw.polygon(screen, color, sheet)
                pygame.draw.polygon(screen, _lit(color, 1.25), [
                    (x - 6, y + 8), (x - 6, y - 3), (x - 3, y - 8),
                    (x, y - 8), (x, y + 8), (x - 3, y + 5),
                ])
                pygame.draw.polygon(screen, COLOR_OUTLINE, sheet, 1)
                for dx in (-3, 3):  # hollow eyes + small mouth
                    pygame.draw.circle(
                        screen, COLOR_OUTLINE, (x + dx, y - 2), 2
                    )
                pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 2), 1)
            else:
                # Hooded peddler: cloak, face in shadow, pack, lantern.
                cloak = [
                    (x - 6, y + 9), (x - 4, y - 4), (x, y - 9),
                    (x + 4, y - 4), (x + 6, y + 9),
                ]
                pygame.draw.polygon(screen, color, cloak)
                pygame.draw.polygon(screen, _dark(color, 0.7), [
                    (x, y - 9), (x + 4, y - 4), (x + 6, y + 9), (x, y + 9),
                ])
                pygame.draw.polygon(screen, COLOR_OUTLINE, cloak, 1)
                pygame.draw.circle(screen, COLOR_SKIN, (x, y - 3), 3)
                pygame.draw.arc(
                    screen, _dark(color, 0.6),
                    (x - 4, y - 8, 8, 8), 0.2, 2.9, 2,
                )
                # Pack on the back (left) with a bedroll strap.
                pygame.draw.rect(
                    screen, COLOR_WOOD, (x - 9, y - 2, 4, 8)
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE, (x - 9, y - 2, 4, 8), 1
                )
                pygame.draw.line(
                    screen, _dark(COLOR_WOOD, 0.6),
                    (x - 9, y + 2), (x - 5, y + 2), 1,
                )
                # Lantern in hand (right): frame + warm core.
                pygame.draw.line(
                    screen, COLOR_OUTLINE, (x + 5, y + 1), (x + 8, y + 3), 1
                )
                pygame.draw.rect(
                    screen, COLOR_OUTLINE, (x + 6, y + 3, 5, 6), 1
                )
                pygame.draw.circle(
                    screen, semantic_color(palette, "elite"),
                    (x + 8, y + 6), 2,
                )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Shapes: ghost diamond, peddler circle — distinct outlines.
        if npc.kind == "ghost":
            points = [
                (center[0], center[1] - tile // 3),
                (center[0] + tile // 3, center[1]),
                (center[0], center[1] + tile // 3),
                (center[0] - tile // 3, center[1]),
            ]
            pygame.draw.polygon(screen, dim(color, 2), points)
            pygame.draw.polygon(screen, color, points, 2)
        else:
            pygame.draw.circle(
                screen, dim(color, 2), center, tile // 3
            )
            pygame.draw.circle(screen, color, center, tile // 3, 2)
    glyph = font.render(npc.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )
    if badge in ("!", "?"):
        # Backed badge plate above the head (telegraph language).
        mark = font.render(badge, True, COLOR_OUTLINE)
        plate = pygame.Rect(
            center[0] - mark.get_width() // 2 - 2,
            max(0, top - 2),
            mark.get_width() + 4,
            mark.get_height(),
        )
        pygame.draw.rect(
            screen, semantic_color(palette, "target"), plate
        )
        pygame.draw.rect(screen, COLOR_OUTLINE, plate, 1)
        screen.blit(mark, (plate.x + 2, plate.y))


# -- items ---------------------------------------------------------------
def draw_god_shrine(
    screen: pygame.Surface,
    shrine: GodShrine,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """A god shrine: horned idol on a stepped plinth, omega glyph.

    The idol silhouette (horns, halo ring, plinth) and the ``Ω``
    glyph distinguish it from healing/ward altars without color;
    spent, the halo is gone and the idol is dimmed and cracked.
    Only explored god shrines are ever passed here.
    """
    draw_shadow(screen, shrine.position, tile=tile, mode=mode, scale=1.1)
    left = shrine.position[0] * tile + offset[0]
    top = shrine.position[1] * tile + offset[1]
    center = (
        _center(shrine.position, tile)[0] + offset[0],
        _center(shrine.position, tile)[1] + offset[1],
    )
    base = shrine_color(palette, key="god_shrine", default_color=shrine.color)
    color = dim(base, 2) if dimmed or shrine.spent else base
    stone = dim(color, 2)
    if mode == RENDERER_SPRITES:
        try:
            # Stepped plinth.
            pygame.draw.rect(
                screen, stone, (left + 2, top + tile - 6, tile - 4, 4)
            )
            pygame.draw.rect(
                screen, color, (left + 2, top + tile - 6, tile - 4, 4), 1
            )
            pygame.draw.rect(
                screen, stone, (left + 5, top + tile - 10, tile - 10, 4)
            )
            # Idol body: tapered robe, head, horns.
            robe = [
                (center[0] - 3, top + 8), (center[0] + 3, top + 8),
                (center[0] + 5, top + tile - 10),
                (center[0] - 5, top + tile - 10),
            ]
            pygame.draw.polygon(screen, stone, robe)
            pygame.draw.polygon(screen, color, robe, 1)
            pygame.draw.circle(screen, color, (center[0], top + 6), 3)
            pygame.draw.circle(
                screen, COLOR_OUTLINE, (center[0], top + 6), 3, 1
            )
            for dx in (-1, 1):  # horns
                pygame.draw.line(
                    screen, color,
                    (center[0] + dx * 3, top + 4),
                    (center[0] + dx * 6, top + 1), 2,
                )
            if shrine.spent:
                pygame.draw.line(
                    screen, COLOR_OUTLINE,
                    (center[0] - 2, top + 9),
                    (center[0] + 2, top + tile - 11), 2,
                )
            else:
                # Halo ring + chest gem while ready.
                pygame.draw.circle(
                    screen, color, (center[0], top + 6), 6, 1
                )
                pygame.draw.polygon(
                    screen, color,
                    [
                        (center[0], top + 11), (center[0] + 2, top + 14),
                        (center[0], top + 17), (center[0] - 2, top + 14),
                    ],
                )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Pentagon backing in shapes mode (minimap marker shape).
        points = marker_points("god_shrine", center, tile // 3)
        pygame.draw.polygon(screen, stone, points)
        pygame.draw.polygon(screen, color, points, 2)
    glyph = font.render(shrine.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


# -- items ---------------------------------------------------------------


# -- items ---------------------------------------------------------------


def draw_campfire(
    screen: pygame.Surface,
    campfire: Campfire,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
    now_ms: int = 0,
    reduced_motion: bool = False,
) -> None:
    """A campfire: stone ring, crossed logs, layered flame.

    The flame teardrop over crossed logs inside a stone ring is a
    silhouette no shrine/item/enemy shares, and the ``c`` glyph
    rides in the corner in both modes. A spent fire is grey embers
    (no flame, dimmed) so ready vs spent never depends on color
    alone. The flame leans gently with the animation clock;
    reduced motion holds it still. Only explored campfires are
    ever passed here.
    """
    draw_shadow(screen, campfire.position, tile=tile, mode=mode, scale=1.1)
    left = campfire.position[0] * tile + offset[0]
    top = campfire.position[1] * tile + offset[1]
    center = (
        _center(campfire.position, tile)[0] + offset[0],
        _center(campfire.position, tile)[1] + offset[1],
    )
    base = semantic_color(palette, "campfire")
    color = dim(base, 2) if dimmed or campfire.spent else base
    if mode == RENDERER_SPRITES:
        try:
            # Stone ring.
            for dx, dy in (
                (-8, 5), (-4, 8), (1, 9), (6, 7), (8, 3), (-9, 0), (9, -1),
            ):
                pygame.draw.circle(
                    screen, dim(color, 2),
                    (center[0] + dx, center[1] + dy), 2,
                )
                pygame.draw.circle(
                    screen, COLOR_OUTLINE,
                    (center[0] + dx, center[1] + dy), 2, 1,
                )
            # Crossed logs.
            pygame.draw.line(
                screen, COLOR_WOOD,
                (center[0] - 7, center[1] + 7),
                (center[0] + 7, center[1] + 2), 3,
            )
            pygame.draw.line(
                screen, _dark(COLOR_WOOD, 0.65),
                (center[0] + 7, center[1] + 7),
                (center[0] - 7, center[1] + 2), 3,
            )
            if campfire.spent:
                # Grey embers: two dull coals, no flame.
                for dx in (-3, 2):
                    pygame.draw.circle(
                        screen, (120, 115, 110),
                        (center[0] + dx, center[1] + 4), 2,
                    )
            else:
                lean = 0
                if not reduced_motion:
                    lean = round(
                        1.5 * ((now_ms // 240) % 3 - 1)
                    )
                # Outer flame, inner flame, bright core.
                outer = [
                    (center[0] - 6, center[1] + 5),
                    (center[0] + lean, top + 1),
                    (center[0] + 6, center[1] + 5),
                    (center[0], center[1] + 8),
                ]
                pygame.draw.polygon(screen, color, outer)
                pygame.draw.polygon(screen, COLOR_OUTLINE, outer, 1)
                inner = [
                    (center[0] - 3, center[1] + 5),
                    (center[0] + lean, top + 6),
                    (center[0] + 3, center[1] + 5),
                    (center[0], center[1] + 7),
                ]
                pygame.draw.polygon(
                    screen, _lit(color, 1.45), inner
                )
                pygame.draw.circle(
                    screen, (255, 240, 190),
                    (center[0], center[1] + 4), 2,
                )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Pentagon backing in shapes mode (the minimap silhouette).
        points = marker_points("campfire", center, tile // 3)
        pygame.draw.polygon(screen, dim(color, 2), points)
        pygame.draw.polygon(screen, color, points, 2)
    glyph = font.render(CAMPFIRE_GLYPH, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


def draw_aether_font(
    screen: pygame.Surface,
    aether_font: AetherFont,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
    channel: int = 0,
) -> None:
    """An Aether Font: stone basin, glowing water, a hovering mote.

    The wide basin with a bright mote above it is a silhouette no
    shrine, fire, or item shares, and the font's ``Ω`` glyph rides
    in the corner in both modes like the shrine glyphs. A spent
    font is dimmed and cracked with the mote gone, so ready vs
    spent never depends on color alone. While the hero channels,
    ``channel`` pips above the basin fill one per turn held, so
    progress reads at a glance. Only explored fonts are ever
    passed here.
    """
    draw_shadow(screen, aether_font.position, tile=tile, mode=mode, scale=1.1)
    left = aether_font.position[0] * tile + offset[0]
    top = aether_font.position[1] * tile + offset[1]
    center = (
        _center(aether_font.position, tile)[0] + offset[0],
        _center(aether_font.position, tile)[1] + offset[1],
    )
    base = aether_font.color
    color = dim(base, 2) if dimmed or aether_font.spent else base
    stone = dim(color, 2)
    if mode == RENDERER_SPRITES:
        try:
            # Basin: a squat stone bowl on a short stem.
            pygame.draw.rect(
                screen, stone, (center[0] - 2, top + tile - 8, 4, 5)
            )
            pygame.draw.ellipse(
                screen, stone, (left + 3, top + tile - 13, tile - 6, 7)
            )
            pygame.draw.ellipse(
                screen, COLOR_OUTLINE,
                (left + 3, top + tile - 13, tile - 6, 7), 1,
            )
            if aether_font.spent:
                # Cracked and dry: a split line, no water, no mote.
                pygame.draw.line(
                    screen, COLOR_OUTLINE,
                    (center[0] - 4, top + tile - 12),
                    (center[0] + 3, top + tile - 7), 1,
                )
            else:
                # Glowing water in the bowl and the mote above it.
                pygame.draw.ellipse(
                    screen, color, (left + 5, top + tile - 12, tile - 10, 4)
                )
                pygame.draw.circle(
                    screen, _lit(color, 1.45), (center[0], top + 6), 3
                )
                pygame.draw.circle(
                    screen, (240, 252, 255), (center[0], top + 6), 1
                )
                for dx in (-7, 7):  # drifting sparks
                    pygame.draw.circle(
                        screen, color, (center[0] + dx, top + 10), 1
                    )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Circle backing in shapes mode: the font's round basin.
        pygame.draw.circle(screen, stone, center, tile // 3)
        pygame.draw.circle(screen, color, center, tile // 3, 2)
        if aether_font.spent:
            pygame.draw.line(
                screen, COLOR_OUTLINE,
                (center[0] - tile // 4, center[1] - tile // 4),
                (center[0] + tile // 4, center[1] + tile // 4), 1,
            )
    if channel > 0 and not aether_font.spent:
        # Channel pips: one per required turn, filled as held.
        total = max(1, aether_font.channel_turns)
        for index in range(total):
            pip_x = center[0] + (index - (total - 1) / 2) * 7
            pip_y = top + 1
            if index < channel:
                pygame.draw.circle(screen, color, (round(pip_x), pip_y), 2)
            else:
                pygame.draw.circle(
                    screen, color, (round(pip_x), pip_y), 2, 1
                )
    glyph = font.render(aether_font.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


# -- items ---------------------------------------------------------------
def draw_merchant(
    screen: pygame.Surface,
    merchant: Merchant,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    dimmed: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    """The merchant: a market stall with awning, keeper, and coin.

    Silhouette (striped awning over a counter) plus the ``$`` glyph
    distinguish the merchant from enemies, shrines, and items in
    both modes and palettes; memory draws are dimmed like shrines.
    Only explored merchants are ever passed here.
    """
    draw_shadow(screen, merchant.position, tile=tile, mode=mode, scale=1.1)
    left = merchant.position[0] * tile + offset[0]
    top = merchant.position[1] * tile + offset[1]
    center = (
        _center(merchant.position, tile)[0] + offset[0],
        _center(merchant.position, tile)[1] + offset[1],
    )
    base = semantic_color(palette, "merchant")
    color = dim(base, 2) if dimmed else base
    wood = dim(COLOR_WOOD, 2) if dimmed else COLOR_WOOD
    if mode == RENDERER_SPRITES:
        try:
            # Counter and posts.
            pygame.draw.rect(
                screen, wood, (left + 3, top + tile - 9, tile - 6, 6)
            )
            pygame.draw.rect(
                screen, COLOR_OUTLINE,
                (left + 3, top + tile - 9, tile - 6, 6), 1,
            )
            for post in (4, tile - 6):
                pygame.draw.rect(screen, wood, (left + post, top + 7, 2, tile - 16))
            # Striped awning: alternating merchant-color / pale bands.
            awning = [
                (left + 2, top + 8), (left + 5, top + 3),
                (left + tile - 5, top + 3), (left + tile - 2, top + 8),
            ]
            pygame.draw.polygon(screen, color, awning)
            pale = dim((245, 240, 225), 2) if dimmed else (245, 240, 225)
            for band in range(3):
                x0 = left + 6 + band * 6
                pygame.draw.polygon(
                    screen, pale,
                    [(x0, top + 8), (x0 + 2, top + 3),
                     (x0 + 5, top + 3), (x0 + 4, top + 8)],
                )
            pygame.draw.polygon(screen, COLOR_OUTLINE, awning, 1)
            # Keeper behind the counter: head and shoulders.
            pygame.draw.circle(screen, pale, (center[0], top + 11), 3)
            pygame.draw.circle(screen, COLOR_OUTLINE, (center[0], top + 11), 3, 1)
            pygame.draw.rect(
                screen, dim(color, 2),
                (center[0] - 4, top + 14, 8, tile - 23),
            )
            # Gold coin on the counter.
            pygame.draw.circle(
                screen, color, (left + tile - 7, top + tile - 11), 3
            )
            pygame.draw.circle(
                screen, COLOR_OUTLINE, (left + tile - 7, top + tile - 11), 3, 1
            )
        except Exception:  # noqa: BLE001, S110 - fall back to glyph below
            pass
    else:
        # Shapes: square stall backing, distinct from shrine square
        # by the $ glyph and coin dot.
        rect = (center[0] - tile // 4, center[1] - tile // 4, tile // 2, tile // 2)
        pygame.draw.rect(screen, dim(color, 2), rect)
        pygame.draw.rect(screen, color, rect, 2)
    glyph = font.render(merchant.glyph, True, color)
    if mode == RENDERER_SPRITES:
        screen.blit(
            glyph,
            (left + tile - glyph.get_width() - 1,
             top + tile - glyph.get_height()),
        )
    else:
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )


# -- items ---------------------------------------------------------------
def _flask(screen, center, color, *, mark: str) -> None:
    x, y = center
    pygame.draw.rect(screen, COLOR_WOOD, (x - 2, y - 10, 4, 3))  # cork
    pygame.draw.line(screen, _dark(COLOR_WOOD, 0.6), (x - 2, y - 8), (x + 1, y - 8), 1)
    body = [(x - 2, y - 7), (x + 2, y - 7), (x + 6, y + 2), (x + 5, y + 8),
            (x - 5, y + 8), (x - 6, y + 2)]
    pygame.draw.polygon(screen, color, body)
    # Liquid shading: darker base, lit shoulder, glass highlight
    # stripe down the left side, and two rising bubbles.
    pygame.draw.polygon(
        screen, _dark(color, 0.7),
        [(x - 5, y + 5), (x + 5, y + 5), (x + 5, y + 8), (x - 5, y + 8)],
    )
    pygame.draw.line(screen, _lit(color, 1.5), (x - 4, y), (x - 3, y + 6), 2)
    pygame.draw.circle(screen, _lit(color, 1.6), (x + 3, y + 4), 1)
    pygame.draw.circle(screen, _lit(color, 1.6), (x + 2, y), 1)
    pygame.draw.polygon(screen, COLOR_OUTLINE, body, 1)
    _glint(screen, (x - 4, y - 3))
    if mark == "cross":
        pygame.draw.line(screen, COLOR_OUTLINE, (x - 3, y + 2), (x + 3, y + 2), 2)
        pygame.draw.line(screen, COLOR_OUTLINE, (x, y - 1), (x, y + 5), 2)
    elif mark == "plus":
        pygame.draw.line(screen, COLOR_OUTLINE, (x - 4, y + 2), (x + 4, y + 2), 2)
        pygame.draw.line(screen, COLOR_OUTLINE, (x, y - 2), (x, y + 6), 2)
    elif mark == "drop":
        # Antidote: a droplet outline, distinct from heal's cross,
        # regen's plus, and the elixir's star.
        pygame.draw.polygon(
            screen, COLOR_OUTLINE,
            [(x, y - 2), (x + 3, y + 3), (x, y + 6), (x - 3, y + 3)], 2,
        )
    elif mark == "star":
        for dx, dy in ((0, -4), (0, 6), (-4, 1), (4, 1)):
            pygame.draw.line(screen, COLOR_OUTLINE, (x, y + 1), (x + dx, y + dy), 2)


def _draw_item_sprite(screen, item: Item, center, tile: int, color, palette) -> None:
    x, y = center
    if item.kind == "potion":
        mark = (
            "drop"
            if item.heal <= 0 and item.cures_status
            else "plus"
            if item.grants_status == "regeneration"
            else "star"
            if item.heal >= 999
            else "cross"
        )
        _flask(screen, center, color, mark=mark)
    elif item.kind == "ammo":
        for offset in (-5, 0, 5):
            pygame.draw.line(
                screen, COLOR_WOOD, (x + offset - 4, y + 8), (x + offset + 4, y - 6), 2
            )
            pygame.draw.polygon(
                screen,
                COLOR_STEEL,
                [(x + offset + 4, y - 9), (x + offset + 7, y - 4),
                 (x + offset + 2, y - 5)],
            )
            # Fletching: two barbs off the shaft, lit on top.
            pygame.draw.line(
                screen, color, (x + offset - 4, y + 8), (x + offset - 7, y + 4), 2
            )
            pygame.draw.line(
                screen, _lit(color, 1.4),
                (x + offset - 3, y + 6), (x + offset - 6, y + 2), 1,
            )
        _glint(screen, (x + 4, y - 8))
        if item.status_on_hit == "venom":
            # Coated heads drip: venom arrows read by shape too.
            for offset in (-5, 0, 5):
                pygame.draw.circle(
                    screen, color, (x + offset + 4, y - 3), 2
                )
                pygame.draw.line(
                    screen, color,
                    (x + offset + 4, y - 1), (x + offset + 4, y + 3), 1,
                )
    elif item.kind == "armor":
        # Breastplate/shield silhouette; pips show the defense bonus.
        plate = [(x - 7, y - 8), (x + 7, y - 8), (x + 6, y + 2), (x, y + 9),
                 (x - 6, y + 2)]
        pygame.draw.polygon(screen, color, plate)
        # Lit left half, shadowed right: hammered-metal shading,
        # with a raised center ridge and corner rivets.
        pygame.draw.polygon(
            screen, _lit(color, 1.3),
            [(x - 7, y - 8), (x, y - 8), (x, y + 9), (x - 6, y + 2)],
        )
        pygame.draw.polygon(
            screen, _dark(color, 0.75),
            [(x + 7, y - 8), (x + 6, y + 2), (x, y + 9), (x + 2, y - 8)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, plate, 2)
        pygame.draw.line(screen, _lit(color, 1.6), (x, y - 8), (x, y + 7), 1)
        for rx, ry in ((-5, -6), (5, -6), (-4, 1), (4, 1)):
            pygame.draw.circle(screen, _dark(color, 0.5), (x + rx, y + ry), 1)
        for pip in range(min(3, item.defense_bonus)):
            pygame.draw.circle(
                screen, COLOR_OUTLINE, (x - 4 + pip * 4, y - 4), 1
            )
        _glint(screen, (x - 5, y - 6))
    elif item.kind == "bomb":
        pygame.draw.circle(screen, (45, 45, 60), (x, y + 2), 7)
        # Iron shading: rim light upper-left, shadow lower-right.
        _rim_arc(screen, (x - 7, y - 5, 14, 14), (90, 90, 115), 2)
        pygame.draw.arc(
            screen, (25, 25, 35), (x - 7, y - 5, 14, 14), 3.6, 5.6, 2
        )
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 2), 7, 1)
        pygame.draw.rect(screen, COLOR_WOOD, (x - 2, y - 8, 4, 3))
        pygame.draw.line(screen, _lit(COLOR_WOOD, 1.4), (x - 2, y - 8), (x + 1, y - 8), 1)
        if getattr(item, "secondary_status_on_hit", None):
            # Crafted tempest bomb: stun star over a frost
            # snowflake, so it reads as both by shape.
            stun = status_color(palette, "stun", COLOR_STUN)
            frost = status_color(palette, "frozen", COLOR_FROZEN)
            for dx, dy in ((0, -12), (-5, -10), (5, -10)):
                pygame.draw.line(screen, stun, (x, y - 8), (x + dx, y + dy), 2)
            pygame.draw.line(screen, stun, (x - 3, y + 2), (x + 3, y + 2), 2)
            pygame.draw.line(screen, stun, (x, y - 1), (x, y + 5), 2)
            for dx, dy in ((5, 5), (-5, 5), (5, -3), (-5, -3)):
                pygame.draw.line(
                    screen, frost, (x, y + 2), (x + dx, y + 2 + dy), 1
                )
            pygame.draw.circle(screen, frost, (x, y + 2), 2, 1)
        elif item.status_on_hit == "frozen":
            # Snowflake burst: a frost bomb, distinct from stun's star.
            frost = status_color(palette, "frozen", COLOR_FROZEN)
            for dx, dy in ((0, -12), (-5, -10), (5, -10)):
                pygame.draw.line(screen, frost, (x, y - 8), (x + dx, y + dy), 2)
            for dx, dy in ((0, 5), (0, -5), (5, 0), (-5, 0),
                           (4, 4), (-4, -4), (4, -4), (-4, 4)):
                pygame.draw.line(
                    screen, frost, (x, y + 2), (x + dx, y + 2 + dy), 1
                )
        else:
            # Fuse spark + starburst: a stun bomb, readable by shape.
            stun = status_color(palette, "stun", COLOR_STUN)
            for dx, dy in ((0, -12), (-5, -10), (5, -10)):
                pygame.draw.line(screen, stun, (x, y - 8), (x + dx, y + dy), 2)
            pygame.draw.line(screen, stun, (x - 3, y + 2), (x + 3, y + 2), 2)
            pygame.draw.line(screen, stun, (x, y - 1), (x, y + 5), 2)
    elif item.kind == "melee_weapon":
        # Silhouette by key, not bonus: a Sword +1 is not an axe.
        if item.key == "axe":  # axe: haft plus broad head
            pygame.draw.line(screen, COLOR_WOOD, (x - 5, y + 9), (x + 4, y - 8), 3)
            pygame.draw.line(
                screen, _dark(COLOR_WOOD, 0.6), (x - 4, y + 9), (x + 5, y - 8), 1
            )
            head = [(x + 2, y - 10), (x + 11, y - 6), (x + 9, y + 2), (x + 3, y - 1)]
            pygame.draw.polygon(screen, color, head)
            # Bevel: lit cutting edge, darker cheek by the haft.
            pygame.draw.polygon(
                screen, _lit(color, 1.45),
                [(x + 8, y - 8), (x + 11, y - 6), (x + 9, y + 2), (x + 7, y - 1)],
            )
            pygame.draw.polygon(screen, COLOR_OUTLINE, head, 1)
            _glint(screen, (x + 10, y - 5))
        elif item.reach > 1:  # spear: long haft, leaf-shaped tip
            pygame.draw.line(screen, COLOR_WOOD, (x - 8, y + 9), (x + 5, y - 5), 3)
            pygame.draw.line(
                screen, _dark(COLOR_WOOD, 0.6), (x - 7, y + 10), (x + 6, y - 4), 1
            )
            spear_tip = [(x + 3, y - 4), (x + 11, y - 12), (x + 9, y - 2)]
            pygame.draw.polygon(screen, color, spear_tip)
            pygame.draw.polygon(
                screen, _lit(color, 1.45), [(x + 7, y - 8), (x + 11, y - 12), (x + 9, y - 2)]
            )
            pygame.draw.polygon(screen, COLOR_OUTLINE, spear_tip, 1)
            _glint(screen, (x + 10, y - 11))
        else:  # dagger (short) / sword (long): blade, guard, grip; pips = bonus
            tip = (x + 5, y - 5) if item.key == "dagger" else (x + 9, y - 10)
            pygame.draw.line(screen, color, (x - 3, y + 4), tip, 3)
            # Fuller: a lit line down the blade's center.
            pygame.draw.line(screen, _lit(color, 1.5), (x - 3, y + 4), tip, 1)
            pygame.draw.line(screen, COLOR_WOOD, (x - 6, y + 1), (x, y + 7), 2)
            pygame.draw.line(screen, COLOR_WOOD, (x - 3, y + 4), (x - 7, y + 8), 3)
            pygame.draw.circle(screen, _lit(color, 1.3), (x - 7, y + 8), 1)  # pommel
            _glint(screen, tip)
        for pip in range(min(3, item.attack_bonus)):
            pygame.draw.circle(screen, COLOR_OUTLINE, (x - 8 + pip * 4, y + 10), 1)
    elif item.kind == "scroll":
        # Rolled parchment with a wax seal and a blink sparkle: a
        # scroll reads by silhouette, not by its purple color.
        parchment = (235, 220, 180)
        pygame.draw.rect(screen, parchment, (x - 7, y - 9, 14, 18))
        # Aged edges: shadowed right/bottom, lit top-left.
        pygame.draw.rect(screen, _dark(parchment, 0.78), (x + 4, y - 9, 3, 18))
        pygame.draw.rect(screen, _dark(parchment, 0.88), (x - 7, y + 6, 14, 3))
        pygame.draw.line(screen, _lit(parchment, 1.08), (x - 7, y - 9), (x + 6, y - 9), 1)
        pygame.draw.rect(screen, COLOR_OUTLINE, (x - 7, y - 9, 14, 18), 1)
        pygame.draw.ellipse(screen, parchment, (x - 7, y - 12, 14, 6))
        pygame.draw.ellipse(screen, COLOR_OUTLINE, (x - 7, y - 12, 14, 6), 1)
        pygame.draw.ellipse(screen, parchment, (x - 7, y + 6, 14, 6))
        pygame.draw.ellipse(screen, COLOR_OUTLINE, (x - 7, y + 6, 14, 6), 1)
        for row in (-4, 0, 4):  # script lines
            pygame.draw.line(
                screen, COLOR_OUTLINE, (x - 4, y + row), (x + 4, y + row), 1
            )
        pygame.draw.circle(screen, color, (x, y + 2), 3)  # seal
        pygame.draw.circle(screen, _lit(color, 1.5), (x - 1, y + 1), 1)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 2), 3, 1)
        for dx, dy in ((0, -6), (0, 6), (-6, 0), (6, 0)):  # sparkle
            pygame.draw.line(
                screen, color, (x + 8, y - 8), (x + 8 + dx // 2, y - 8 + dy // 2), 2
            )
    elif item.kind == "smoke":
        # Canister under a billowing cloud: puffs, not a fuse/star,
        # so it never reads as a stun/frost bomb by silhouette.
        for dx, dy, radius in ((-6, -6, 5), (0, -9, 6), (6, -6, 5), (0, -4, 6)):
            pygame.draw.circle(screen, color, (x + dx, y + dy), radius)
            # Lit top-left of each puff, so the cloud has volume.
            _rim_arc(
                screen,
                (x + dx - radius, y + dy - radius, radius * 2, radius * 2),
                color, 2,
            )
            pygame.draw.circle(
                screen, COLOR_OUTLINE, (x + dx, y + dy), radius, 1
            )
        pygame.draw.rect(screen, (45, 45, 60), (x - 4, y + 2, 8, 7))
        pygame.draw.line(screen, (110, 110, 135), (x - 4, y + 2), (x + 3, y + 2), 1)
        pygame.draw.rect(screen, COLOR_OUTLINE, (x - 4, y + 2, 8, 7), 1)
        pygame.draw.line(screen, color, (x - 4, y + 5), (x + 4, y + 5), 2)
    elif item.kind == "consumable":
        # Item wave 2, silhouette per effect: winged flask (haste),
        # stone flask (stone skin), ring charm (ward), laden plate
        # (feast) — never color alone.
        if item.effect == "feast":
            pygame.draw.ellipse(screen, (235, 225, 200), (x - 9, y + 1, 18, 8))
            pygame.draw.ellipse(screen, COLOR_OUTLINE, (x - 9, y + 1, 18, 8), 1)
            pygame.draw.circle(screen, color, (x - 3, y), 5)  # roast
            pygame.draw.circle(screen, _lit(color, 1.35), (x - 5, y - 2), 2)
            pygame.draw.line(screen, (245, 240, 225), (x + 1, y - 2), (x + 7, y - 7), 3)
            pygame.draw.circle(screen, (245, 240, 225), (x + 8, y - 8), 2)
            pygame.draw.circle(screen, (120, 200, 90), (x + 5, y + 3), 2)
        elif item.effect == "ward":
            pygame.draw.circle(screen, color, (x, y + 1), 8, 3)
            pygame.draw.arc(
                screen, _lit(color, 1.5), (x - 8, y - 7, 16, 16), 0.6, 2.6, 2
            )
            pygame.draw.polygon(
                screen, color,
                [(x, y - 6), (x + 5, y + 1), (x, y + 8), (x - 5, y + 1)],
            )
            pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 1), 2)
            _glint(screen, (x - 6, y - 5))
        else:
            _flask(screen, center, color, mark="star")
            if item.effect == "haste":
                # Swept wings: speed reads by shape.
                for side in (-1, 1):
                    wing = [
                        (x + side * 5, y - 2),
                        (x + side * 12, y - 8),
                        (x + side * 7, y + 2),
                    ]
                    pygame.draw.polygon(screen, color, wing)
                    pygame.draw.polygon(screen, COLOR_OUTLINE, wing, 1)
            elif item.effect == "stone_skin":
                # Cracked stone shell over the flask.
                for dx, dy in ((-6, -4), (6, -4), (-7, 4), (7, 4), (0, 9)):
                    pygame.draw.circle(screen, color, (x + dx, y + dy), 3)
                    pygame.draw.circle(
                        screen, COLOR_OUTLINE, (x + dx, y + dy), 3, 1
                    )
    elif item.kind == "key":
        # Ring bow, shaft, and two teeth: a key by silhouette.
        pygame.draw.circle(screen, color, (x - 5, y - 5), 5, 3)
        pygame.draw.arc(
            screen, _lit(color, 1.5), (x - 10, y - 10, 10, 10), 0.6, 2.6, 2
        )
        pygame.draw.line(screen, color, (x - 2, y - 2), (x + 8, y + 8), 3)
        pygame.draw.line(screen, _lit(color, 1.4), (x - 2, y - 3), (x + 7, y + 6), 1)
        pygame.draw.line(screen, color, (x + 4, y + 4), (x + 8, y + 1), 2)
        pygame.draw.line(screen, color, (x + 7, y + 7), (x + 11, y + 4), 2)
        _glint(screen, (x - 8, y - 8))
    elif item.kind == "weapon":
        pygame.draw.arc(
            screen, COLOR_WOOD, (x - 8, y - 10, 14, 20), -1.2, 1.2, 3
        )
        pygame.draw.arc(
            screen, _lit(COLOR_WOOD, 1.45), (x - 8, y - 10, 14, 20), 0.5, 1.2, 1
        )
        # Grip wrap at the bow's center.
        for wrap in (-2, 0, 2):
            pygame.draw.line(
                screen, _dark(COLOR_WOOD, 0.55), (x - 8, y + wrap), (x - 5, y + wrap), 1
            )
        pygame.draw.line(screen, COLOR_STEEL, (x + 3, y - 9), (x + 3, y + 9), 1)
        pygame.draw.line(screen, COLOR_WOOD, (x - 7, y), (x + 6, y), 2)
        pygame.draw.polygon(
            screen, COLOR_STEEL, [(x + 6, y - 2), (x + 10, y), (x + 6, y + 2)]
        )
        _glint(screen, (x + 9, y))
    elif item.kind == "amulet":
        # A pendant on a cord: the looped cord and round stone read
        # as worn jewelry, never as a flask, blade, or the relic's
        # ringed diamond.
        pygame.draw.arc(
            screen, COLOR_WOOD, (x - 8, y - 13, 16, 14), 3.4, 5.9, 2
        )
        pygame.draw.circle(screen, _dark(color, 0.7), (x, y + 3), 7)
        pygame.draw.circle(screen, color, (x, y + 2), 7)
        pygame.draw.circle(
            screen, _lit(color, 1.5), (x - 2, y), 3
        )
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 2), 7, 1)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 2), 2)
        _glint(screen, (x - 3, y - 2))
    elif item.kind == "relic":
        # Faceted gem in a gold ring: rare loot by silhouette, with
        # a four-point sparkle so it never reads as a plain item.
        pygame.draw.circle(screen, (240, 200, 90), center, 10, 2)
        gem = [(x, y - 9), (x + 7, y), (x, y + 9), (x - 7, y)]
        pygame.draw.polygon(screen, color, gem)
        pygame.draw.polygon(
            screen, _lit(color, 1.45), [(x, y - 9), (x, y), (x - 7, y)]
        )
        pygame.draw.polygon(
            screen, _dark(color, 0.65), [(x, y + 9), (x, y), (x + 7, y)]
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, gem, 1)
        pygame.draw.circle(screen, COLOR_OUTLINE, center, 2)
        _glint(screen, (x - 3, y - 5))
        for dx, dy in ((0, -5), (0, 5), (-5, 0), (5, 0)):
            pygame.draw.line(
                screen, (255, 240, 180),
                (x + 9, y - 9), (x + 9 + dx // 2, y - 9 + dy // 2), 2,
            )
    else:
        _draw_unknown_glyph(screen, center, color)


def _draw_unknown_glyph(screen, center, color) -> None:
    x, y = center
    pygame.draw.polygon(
        screen, color, [(x, y - 9), (x + 8, y), (x, y + 9), (x - 8, y)]
    )
    # Faceted gem: lit upper-left facet, shadowed lower-right.
    pygame.draw.polygon(
        screen, _lit(color, 1.45), [(x, y - 9), (x, y), (x - 8, y)]
    )
    pygame.draw.polygon(
        screen, _dark(color, 0.65), [(x, y + 9), (x, y), (x + 8, y)]
    )
    _glint(screen, (x - 3, y - 5))
    pygame.draw.polygon(
        screen, COLOR_OUTLINE, [(x, y - 9), (x + 8, y), (x, y + 9), (x - 8, y)], 1
    )
    pygame.draw.circle(screen, COLOR_OUTLINE, center, 2)


_ITEM_KEY_GLYPHS = {
    "haste_draught": "H",
    "stone_skin_elixir": "N",
    "reveal_scroll": "R",
    "poison_arrows": "V",
    "ward_charm": "O",
    "hearty_feast": "F",
}

_ITEM_GLYPHS = {
    "consumable": "!",
    "potion": "P",
    "ammo": "A",
    "armor": "S",
    "bomb": "*",
    "weapon": "B",
    "melee_weapon": "W",
    "scroll": "%",
    "key": "K",
    "smoke": "~",
    "relic": "R",
    "amulet": "Q",
}


def draw_item(
    screen: pygame.Surface,
    item: Item,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
) -> None:
    draw_shadow(screen, item.position, tile=tile, mode=mode, scale=0.7)
    base_center = _center(item.position, tile)
    center = (base_center[0] + offset[0], base_center[1] + offset[1])
    color = item_color(
        palette, key=item.key, kind=item.kind, default_color=item.color
    )
    if mode == RENDERER_SPRITES:
        try:
            _draw_item_sprite(screen, item, center, tile, color, palette)
            if item.enchant:
                _enchant_sparkle(screen, center, tile)
            return
        except Exception:  # noqa: BLE001, S110 - fall back to shapes below
            pass
    rect = (center[0] - tile // 4, center[1] - tile // 4, tile // 2, tile // 2)
    pygame.draw.rect(screen, color, rect)
    glyph = font.render(
        _ITEM_KEY_GLYPHS.get(item.key, _ITEM_GLYPHS.get(item.kind, "?")),
        True,
        COLOR_OUTLINE,
    )
    screen.blit(
        glyph,
        (center[0] - glyph.get_width() // 2, center[1] - glyph.get_height() // 2),
    )
    if item.enchant:
        _enchant_sparkle(screen, center, tile)


def _enchant_sparkle(screen, center, tile: int) -> None:
    """Four-point star at the tile corner: enchanted gear marker.

    Shape, not color: the same pale star in both palettes and both
    renderers, so enchanted loot reads at a glance (and in the
    shapes fallback) without relying on hue.
    """
    x = center[0] + tile // 2 - 5
    y = center[1] - tile // 2 + 5
    star = [
        (x, y - 4), (x + 1, y - 1), (x + 4, y), (x + 1, y + 1),
        (x, y + 4), (x - 1, y + 1), (x - 4, y), (x - 1, y - 1),
    ]
    pygame.draw.polygon(screen, COLOR_GLINT, star)
    pygame.draw.polygon(screen, COLOR_OUTLINE, star, 1)


def draw_companion(
    screen: pygame.Surface,
    position: tuple[int, int],
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    now_ms: int = 0,
    reduced_motion: bool = False,
) -> None:
    """The aether sprite companion: a small floating orb with wings.

    Distinct by silhouette (round body, two swept wings, sparkle
    trail) and by the ``@`` glyph in shapes mode, never color
    alone; the color is the palette's ``companion`` semantic, so
    the colorblind remap carries through. It hovers: a gentle bob
    (stilled by reduced motion) and no drop shadow on the ground
    tile it shares, since it blocks nothing and owns no tile.
    Drawn by the caller only while its tile is visible.
    """
    color = semantic_color(palette, "companion")
    cx, cy = _center(position, tile)
    bob = 0
    if not reduced_motion:
        # Deterministic 1.6s hover, +/-2px; integer math only.
        phase = (now_ms % 1600) / 1600.0
        bob = round(2 * (1 - abs(2 * phase - 1))) - 1
    cy += bob - 2
    if mode == RENDERER_SPRITES:
        try:
            for side in (-1, 1):
                wing = [
                    (cx + side * 3, cy - 1),
                    (cx + side * 11, cy - 7),
                    (cx + side * 9, cy + 2),
                    (cx + side * 4, cy + 3),
                ]
                pygame.draw.polygon(screen, _dark(color, 0.7), wing)
                pygame.draw.line(
                    screen, _lit(color, 1.4),
                    (cx + side * 3, cy - 1), (cx + side * 11, cy - 7), 1,
                )
                pygame.draw.polygon(screen, COLOR_OUTLINE, wing, 1)
            pygame.draw.circle(screen, color, (cx, cy), 6)
            _rim_arc(screen, (cx - 6, cy - 6, 12, 12), color, 2)
            pygame.draw.circle(screen, _dark(color, 0.55), (cx, cy + 3), 4)
            pygame.draw.circle(screen, COLOR_OUTLINE, (cx, cy), 6, 1)
            pygame.draw.circle(screen, COLOR_OUTLINE, (cx - 2, cy - 1), 1)
            pygame.draw.circle(screen, COLOR_OUTLINE, (cx + 2, cy - 1), 1)
            _glint(screen, (cx - 3, cy - 4))
            # Sparkle trail under the orb: it floats, it does not walk.
            for dx, dy in ((-4, 9), (0, 11), (4, 9)):
                pygame.draw.circle(screen, _lit(color, 1.3), (cx + dx, cy + dy), 1)
            return
        except Exception:  # noqa: BLE001, S110 - fall back to shapes below
            pass
    pygame.draw.circle(screen, color, (cx, cy), tile // 3)
    pygame.draw.circle(screen, COLOR_OUTLINE, (cx, cy), tile // 3, 1)
    glyph = font.render(COMPANION_GLYPH, True, COLOR_OUTLINE)
    screen.blit(
        glyph,
        (cx - glyph.get_width() // 2, cy - glyph.get_height() // 2),
    )


def draw_pup(
    screen: pygame.Surface,
    position: tuple[int, int],
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    palette: str = PALETTE_DEFAULT,
    now_ms: int = 0,
    reduced_motion: bool = False,
) -> None:
    """The moss pup companion: a small four-legged pup with moss.

    Distinct by silhouette (long body, head with two ears, a
    raised tail, moss tufts along the back) and by the ``&``
    glyph in shapes mode, never color alone; the color is the
    palette's ``companion_pup`` semantic, so the colorblind
    remap carries through. It walks, so unlike the floating
    sprite it gets a ground shadow and a trot bob (stilled by
    reduced motion). Drawn by the caller only while its tile
    is visible.
    """
    color = semantic_color(palette, "companion_pup")
    cx, cy = _center(position, tile)
    bob = 0
    if not reduced_motion:
        # Deterministic 0.8s trot, 1px; integer math only.
        phase = (now_ms % 800) / 800.0
        bob = round(1 - abs(2 * phase - 1))
    cy += bob
    if mode == RENDERER_SPRITES:
        try:
            draw_shadow(screen, position, tile=tile, mode=mode, scale=0.7)
            # Tail, raised behind the body.
            pygame.draw.line(
                screen, _dark(color, 0.7), (cx - 9, cy + 1),
                (cx - 13, cy - 5), 2,
            )
            pygame.draw.circle(screen, _lit(color, 1.3), (cx - 13, cy - 5), 2)
            # Body and head.
            pygame.draw.ellipse(
                screen, color, (cx - 10, cy - 3, 17, 9)
            )
            pygame.draw.ellipse(
                screen, COLOR_OUTLINE, (cx - 10, cy - 3, 17, 9), 1
            )
            pygame.draw.circle(screen, color, (cx + 9, cy - 3), 5)
            pygame.draw.circle(screen, COLOR_OUTLINE, (cx + 9, cy - 3), 5, 1)
            # Two ears on the head.
            for ex in (cx + 6, cx + 11):
                pygame.draw.polygon(
                    screen, _dark(color, 0.7),
                    [(ex - 2, cy - 6), (ex + 1, cy - 11), (ex + 3, cy - 6)],
                )
            # Legs.
            for lx in (cx - 7, cx + 3):
                pygame.draw.line(
                    screen, _dark(color, 0.7), (lx, cy + 5),
                    (lx, cy + 9), 2,
                )
            # Moss tufts along the back: it is a *moss* pup.
            for dx, dy in ((-6, -4), (-1, -5), (4, -4)):
                pygame.draw.circle(
                    screen, _lit(color, 1.35), (cx + dx, cy + dy), 2
                )
            pygame.draw.circle(screen, COLOR_OUTLINE, (cx + 10, cy - 4), 1)
            return
        except Exception:  # noqa: BLE001, S110 - fall back to shapes below
            pass
    pygame.draw.circle(screen, color, (cx, cy), tile // 3)
    pygame.draw.circle(screen, COLOR_OUTLINE, (cx, cy), tile // 3, 1)
    glyph = font.render(PUP_GLYPH, True, COLOR_OUTLINE)
    screen.blit(
        glyph,
        (cx - glyph.get_width() // 2, cy - glyph.get_height() // 2),
    )


# -- fighters ------------------------------------------------------------


def _hero_body_points(profile, x: int, y: int):
    """Class body silhouette at the approved 24px tile size."""
    if profile.key == "warden":
        # Broad shoulders and a near-rectangular fall: the tank
        # reads wider than every other class even in grayscale.
        return [
            (x - 7, y - 3), (x + 7, y - 3),
            (x + 9, y + 10), (x - 9, y + 10),
        ]
    if profile.key == "pyromancer":
        # Narrow robe with a three-point flame hem.
        return [
            (x, y - 5), (x + 7, y + 7), (x + 3, y + 11),
            (x, y + 8), (x - 3, y + 11), (x - 7, y + 7),
        ]
    if profile.key == "shadow":
        # Asymmetric wrap cloak: one shoulder high, hem slashed.
        return [
            (x - 2, y - 4), (x + 6, y - 1), (x + 8, y + 10),
            (x + 2, y + 8), (x - 1, y + 11), (x - 7, y + 9),
        ]
    if profile.key == "stormcaller":
        # Swept-back duelist's cloak: both shoulders low, the fall
        # kicked back to one side like a banner in a gale.
        return [
            (x - 5, y - 3), (x + 5, y - 4), (x + 7, y + 4),
            (x + 10, y + 10), (x + 3, y + 9), (x - 1, y + 11),
            (x - 8, y + 8),
        ]
    if profile.key == "ranger":
        # Lean traveling cloak: narrow shoulders, the hem kicked
        # forward on the quiver side like a walker mid-stride.
        return [
            (x - 6, y - 4), (x + 6, y - 3), (x + 8, y + 9),
            (x + 1, y + 11), (x - 4, y + 8), (x - 8, y + 10),
        ]
    if profile.key == "paladin":
        # Tall squared bulwark: high straight shoulders and a
        # notched hem — a wall standing upright, where the Warden
        # is a trapezoid that leans into the blow.
        return [
            (x - 8, y - 4), (x + 8, y - 4), (x + 9, y + 10),
            (x + 3, y + 10), (x, y + 8), (x - 3, y + 10),
            (x - 9, y + 10),
        ]
    return [(x, y - 4), (x + 8, y + 10), (x - 8, y + 10)]


def _draw_cloak_pattern(screen, profile, colors, x: int, y: int) -> None:
    """Hem pattern: a second shape cue under the class tint."""
    if profile.cloak_pattern == "bands":
        for offset in (5, 8):
            pygame.draw.line(
                screen, colors.trim,
                (x - 8, y + offset), (x + 8, y + offset), 1,
            )
    elif profile.cloak_pattern == "flame_hem":
        for tip_x in (-5, 0, 5):
            pygame.draw.polygon(
                screen, colors.accent,
                [(x + tip_x - 2, y + 9), (x + tip_x, y + 5),
                 (x + tip_x + 2, y + 9)],
            )
    elif profile.cloak_pattern == "slash":
        pygame.draw.line(
            screen, colors.trim, (x - 6, y + 9), (x + 6, y + 2), 2
        )
        pygame.draw.line(
            screen, colors.accent, (x - 4, y + 10), (x + 7, y + 4), 1
        )
    elif profile.cloak_pattern == "zigzag":
        # A lightning zigzag stitched across the hem.
        pygame.draw.lines(
            screen, colors.accent, False,
            [(x - 7, y + 6), (x - 3, y + 9), (x - 1, y + 6),
             (x + 3, y + 9), (x + 7, y + 6)], 1,
        )
        pygame.draw.lines(
            screen, colors.trim, False,
            [(x - 5, y + 9), (x - 2, y + 11), (x + 1, y + 9),
             (x + 4, y + 11)], 1,
        )
    elif profile.cloak_pattern == "stitch":
        # Cross-stitching down the fall: a mended traveling cloak.
        for row_y, inset in ((5, 6), (8, 5)):
            for dash_x in range(-inset, inset, 4):
                pygame.draw.line(
                    screen, colors.trim,
                    (x + dash_x, y + row_y), (x + dash_x + 2, y + row_y + 2),
                    1,
                )
                pygame.draw.line(
                    screen, colors.accent,
                    (x + dash_x + 2, y + row_y), (x + dash_x, y + row_y + 2),
                    1,
                )
    elif profile.cloak_pattern == "sunburst":
        # Rays fanning from the chest to the hem: the aegis sun
        # worn down the whole fall of the cloak.
        for tip_x, tip_y in ((-7, 10), (-3, 11), (0, 11), (3, 11), (7, 10)):
            pygame.draw.line(
                screen, colors.accent,
                (x, y + 2), (x + tip_x, y + tip_y), 1,
            )
        pygame.draw.line(
            screen, colors.trim, (x - 5, y + 6), (x + 5, y + 6), 1
        )
    else:  # Wanderer chevrons.
        pygame.draw.lines(
            screen, colors.trim, False,
            [(x - 6, y + 8), (x, y + 5), (x + 6, y + 8)], 1,
        )
        pygame.draw.lines(
            screen, colors.accent, False,
            [(x - 4, y + 10), (x, y + 8), (x + 4, y + 10)], 1,
        )


def _draw_class_emblem(screen, emblem: str, center, colors, cutout) -> None:
    """Chest/shield emblem, readable without its class color."""
    x, y = center
    if emblem == "shield":
        points = [
            (x - 3, y - 4), (x + 3, y - 4), (x + 3, y + 1),
            (x, y + 5), (x - 3, y + 1),
        ]
        pygame.draw.polygon(screen, colors.trim, points)
        pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)
        pygame.draw.line(screen, colors.accent, (x, y - 3), (x, y + 3), 2)
    elif emblem == "flame":
        flame = [
            (x, y - 5), (x + 3, y), (x + 2, y + 4),
            (x - 2, y + 4), (x - 3, y),
        ]
        pygame.draw.polygon(screen, colors.accent, flame)
        pygame.draw.polygon(screen, COLOR_OUTLINE, flame, 1)
        pygame.draw.circle(screen, colors.trim, (x, y + 2), 2)
    elif emblem == "crescent":
        pygame.draw.circle(screen, colors.accent, (x, y), 4)
        pygame.draw.circle(screen, cutout, (x + 2, y - 1), 4)
        pygame.draw.circle(screen, colors.trim, (x + 3, y + 3), 1)
    elif emblem == "bolt":
        bolt = [
            (x + 1, y - 5), (x + 4, y - 1), (x + 1, y - 1),
            (x + 2, y + 5), (x - 3, y), (x, y),
        ]
        pygame.draw.polygon(screen, colors.accent, bolt)
        pygame.draw.polygon(screen, COLOR_OUTLINE, bolt, 1)
        pygame.draw.line(screen, colors.trim, (x + 1, y - 4), (x, y), 1)
    elif emblem == "arrow":
        # A broadhead arrow pointing up-right: shaft, head, and
        # two fletching ticks at the tail.
        pygame.draw.line(screen, colors.trim, (x - 3, y + 4), (x + 2, y - 1), 2)
        head = [(x + 4, y - 4), (x + 4, y), (x, y - 4)]
        pygame.draw.polygon(screen, colors.accent, head)
        pygame.draw.polygon(screen, COLOR_OUTLINE, head, 1)
        pygame.draw.line(screen, colors.accent, (x - 4, y + 1), (x - 1, y + 2), 1)
        pygame.draw.line(screen, colors.accent, (x - 1, y + 4), (x - 2, y + 1), 1)
    elif emblem == "sun":
        # A radiant sun: bright core and eight short rays, the
        # aegis mark — reads as a starburst, never as the Warden's
        # shield outline.
        pygame.draw.circle(screen, colors.accent, (x, y), 2)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y), 2, 1)
        for dx, dy in (
            (0, -4), (3, -3), (4, 0), (3, 3),
            (0, 4), (-3, 3), (-4, 0), (-3, -3),
        ):
            pygame.draw.line(
                screen, colors.trim,
                (x + dx * 3 // 4, y + dy * 3 // 4), (x + dx, y + dy), 1,
            )
    else:  # Compass rose.
        pygame.draw.circle(screen, colors.trim, (x, y), 3, 1)
        pygame.draw.line(screen, colors.accent, (x, y - 3), (x, y + 3), 1)
        pygame.draw.line(screen, colors.accent, (x - 3, y), (x + 3, y), 1)
        pygame.draw.circle(screen, colors.trim, (x, y), 1)


def _draw_hero_offhand(screen, profile, colors, x: int, y: int) -> None:
    """Class off-hand prop on the hero's left side."""
    if profile.offhand == "tower_shield":
        shield = [
            (x - 12, y - 2), (x - 5, y - 2), (x - 5, y + 7),
            (x - 8, y + 11), (x - 12, y + 7),
        ]
        pygame.draw.polygon(screen, _dark(colors.cloak, 0.72), shield)
        pygame.draw.polygon(
            screen, _lit(colors.cloak, 1.25),
            [(x - 12, y - 2), (x - 8, y - 2), (x - 8, y + 11),
             (x - 12, y + 7)],
        )
        pygame.draw.line(
            screen, colors.accent, (x - 8, y - 2), (x - 8, y + 10), 1
        )
        pygame.draw.polygon(screen, colors.trim, shield, 1)
        pygame.draw.polygon(screen, COLOR_OUTLINE, shield, 1)
    elif profile.offhand == "ember_orb":
        pygame.draw.line(
            screen, COLOR_SKIN, (x - 4, y + 5), (x - 8, y + 3), 2
        )
        pygame.draw.circle(screen, _dark(colors.accent, 0.65), (x - 9, y + 1), 4)
        pygame.draw.circle(screen, colors.accent, (x - 9, y + 1), 3)
        pygame.draw.circle(screen, colors.trim, (x - 9, y), 2)
        pygame.draw.circle(screen, COLOR_GLINT, (x - 10, y - 1), 1)
    elif profile.offhand == "second_dagger":
        blade = [
            (x - 6, y + 3), (x - 12, y + 8),
            (x - 10, y + 10), (x - 5, y + 6),
        ]
        pygame.draw.polygon(screen, colors.weapon_edge, blade)
        pygame.draw.polygon(screen, COLOR_OUTLINE, blade, 1)
        pygame.draw.line(
            screen, COLOR_WOOD, (x - 4, y + 2), (x - 7, y + 5), 2
        )
        pygame.draw.line(
            screen, colors.trim, (x - 8, y + 2), (x - 5, y + 6), 1
        )
    elif profile.offhand == "storm_orb":
        # A caged charge: bright core, dark shell arcs, and two
        # crackle sparks that read as lightning, not ember.
        pygame.draw.line(
            screen, COLOR_SKIN, (x - 4, y + 5), (x - 8, y + 3), 2
        )
        pygame.draw.circle(screen, _dark(colors.cloak, 0.6), (x - 9, y + 1), 4)
        pygame.draw.circle(screen, colors.accent, (x - 9, y + 1), 3)
        pygame.draw.circle(screen, colors.trim, (x - 9, y + 1), 1)
        pygame.draw.lines(
            screen, colors.trim, False,
            [(x - 13, y - 3), (x - 11, y - 1), (x - 13, y + 1)], 1,
        )
        pygame.draw.lines(
            screen, colors.accent, False,
            [(x - 5, y - 3), (x - 7, y - 1), (x - 5, y + 1)], 1,
        )
    elif profile.offhand == "quiver":
        # A hip quiver: dark tube, pale rim, and three arrow
        # shafts with fletching ticks rising past the shoulder.
        quiver = [
            (x - 12, y + 2), (x - 6, y + 2), (x - 7, y + 11),
            (x - 11, y + 11),
        ]
        pygame.draw.polygon(screen, _dark(colors.cloak, 0.6), quiver)
        pygame.draw.polygon(screen, COLOR_OUTLINE, quiver, 1)
        pygame.draw.line(
            screen, colors.trim, (x - 12, y + 2), (x - 6, y + 2), 2
        )
        for shaft_x, top in ((-11, -4), (-9, -6), (-7, -3)):
            pygame.draw.line(
                screen, COLOR_WOOD, (x + shaft_x, y + 2), (x + shaft_x, y + top), 1
            )
            pygame.draw.line(
                screen, colors.accent,
                (x + shaft_x - 1, y + top + 2), (x + shaft_x, y + top), 1,
            )
            pygame.draw.line(
                screen, colors.accent,
                (x + shaft_x + 1, y + top + 2), (x + shaft_x, y + top), 1,
            )
    elif profile.offhand == "banner":
        # A war banner on a tall pole at the back: dark pole, a
        # cloak-colored pennon with a trim cross near the top.
        pygame.draw.line(
            screen, COLOR_WOOD, (x - 11, y - 12), (x - 11, y + 11), 2
        )
        pennon = [
            (x - 11, y - 12), (x - 4, y - 10), (x - 11, y - 7),
        ]
        pygame.draw.polygon(screen, colors.cloak, pennon)
        pygame.draw.polygon(screen, COLOR_OUTLINE, pennon, 1)
        pygame.draw.line(
            screen, colors.trim, (x - 9, y - 11), (x - 9, y - 8), 1
        )
        pygame.draw.line(
            screen, colors.trim, (x - 10, y - 10), (x - 7, y - 10), 1
        )
        pygame.draw.circle(screen, colors.accent, (x - 11, y - 13), 1)


def _draw_hero_head(screen, profile, colors, hero_color, x: int, y: int) -> None:
    """Face plus class headwear (hood/helm/pointed/deep hood)."""
    if profile.headwear == "pointed_hood":
        hood = [
            (x - 6, y - 3), (x - 3, y - 11), (x + 3, y - 15),
            (x + 4, y - 9), (x + 6, y - 3), (x, y - 1),
        ]
        pygame.draw.polygon(screen, colors.cloak, hood)
        pygame.draw.polygon(screen, _dark(colors.cloak, 0.65), [
            (x + 1, y - 10), (x + 3, y - 15), (x + 4, y - 9),
            (x + 6, y - 3), (x + 1, y - 2),
        ])
        pygame.draw.polygon(screen, COLOR_OUTLINE, hood, 1)
    elif profile.headwear == "deep_hood":
        hood = [
            (x - 6, y - 2), (x - 4, y - 11), (x + 2, y - 13),
            (x + 6, y - 8), (x + 5, y - 1), (x, y + 1),
        ]
        pygame.draw.polygon(screen, colors.cloak, hood)
        pygame.draw.polygon(screen, _dark(colors.cloak, 0.55), [
            (x + 1, y - 11), (x + 2, y - 13), (x + 6, y - 8),
            (x + 5, y - 1), (x + 1, y),
        ])
        pygame.draw.polygon(screen, COLOR_OUTLINE, hood, 1)

    pygame.draw.circle(screen, COLOR_SKIN, (x, y - 7), 4)
    _rim_arc(screen, (x - 4, y - 11, 8, 8), COLOR_SKIN, 1)
    if profile.headwear == "deep_hood":
        # Mask across the lower face; pale eyes carry the read.
        pygame.draw.polygon(
            screen, _dark(colors.cloak, 0.5),
            [(x - 4, y - 6), (x + 4, y - 6), (x + 3, y - 3),
             (x - 3, y - 3)],
        )
        pygame.draw.circle(screen, colors.accent, (x - 2, y - 8), 1)
        pygame.draw.circle(screen, colors.accent, (x + 2, y - 8), 1)
        pygame.draw.arc(
            screen, colors.trim, (x - 5, y - 12, 10, 9), 0.2, 2.9, 2
        )
        _draw_class_emblem(
            screen, "crescent", (x + 5, y - 10), colors, colors.cloak
        )
    else:
        pygame.draw.circle(screen, COLOR_OUTLINE, (x - 2, y - 7), 1)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x + 2, y - 7), 1)

    if profile.headwear == "helm":
        # Flat steel cap, central ridge, and cheek guards.
        pygame.draw.polygon(
            screen, COLOR_STEEL,
            [(x - 6, y - 8), (x - 4, y - 12), (x + 4, y - 12),
             (x + 6, y - 8)],
        )
        pygame.draw.line(
            screen, _lit(COLOR_STEEL, 1.2), (x - 4, y - 12), (x + 4, y - 12), 2
        )
        pygame.draw.line(screen, colors.trim, (x, y - 13), (x, y - 8), 2)
        for side in (-1, 1):
            pygame.draw.polygon(
                screen, _dark(COLOR_STEEL, 0.72),
                [(x + side * 6, y - 8), (x + side * 4, y - 8),
                 (x + side * 4, y - 3), (x + side * 6, y - 4)],
            )
        pygame.draw.line(
            screen, COLOR_OUTLINE, (x - 6, y - 8), (x + 6, y - 8), 1
        )
    elif profile.headwear == "circlet":
        # A plain band across the brow with a bolt gem: the
        # duelist wears the storm openly, no hood to hide under.
        pygame.draw.arc(
            screen, colors.trim, (x - 5, y - 12, 10, 8), 0.3, 2.8, 2
        )
        gem = [
            (x + 1, y - 12), (x + 3, y - 9), (x + 1, y - 9),
            (x + 2, y - 6), (x - 1, y - 10), (x, y - 10),
        ]
        pygame.draw.polygon(screen, colors.accent, gem)
        pygame.draw.polygon(screen, COLOR_OUTLINE, gem, 1)
    elif profile.headwear == "pointed_hood":
        pygame.draw.arc(
            screen, colors.trim, (x - 5, y - 12, 10, 9), 0.2, 2.9, 2
        )
        _draw_class_emblem(
            screen, "flame", (x + 4, y - 12), colors, colors.cloak
        )
    elif profile.headwear == "hood":
        # Established Wanderer hood arc in the hero color.
        pygame.draw.arc(screen, hero_color, (x - 5, y - 12, 10, 8), 0, 3.2, 3)
        pygame.draw.arc(
            screen, _lit(hero_color, 1.5), (x - 5, y - 12, 10, 8),
            0.7, 2.4, 1,
        )
    elif profile.headwear == "feathered_hood":
        # A cloak-colored hood arc with a single feather pinned
        # at the crown, angled back like a trail marker.
        pygame.draw.arc(screen, colors.cloak, (x - 5, y - 12, 10, 8), 0, 3.2, 3)
        pygame.draw.arc(
            screen, _lit(colors.cloak, 1.5), (x - 5, y - 12, 10, 8),
            0.7, 2.4, 1,
        )
        pygame.draw.line(screen, colors.trim, (x + 2, y - 11), (x + 7, y - 16), 2)
        pygame.draw.line(screen, colors.accent, (x + 3, y - 12), (x + 8, y - 15), 1)
        pygame.draw.line(screen, colors.accent, (x + 4, y - 10), (x + 8, y - 13), 1)
    elif profile.headwear == "great_helm":
        # A tall great helm: flat-topped steel crown down to the
        # chin, read by its cross-shaped sight slit — taller and
        # boxier than the Warden's flat cap and cheek guards.
        pygame.draw.polygon(
            screen, COLOR_STEEL,
            [(x - 6, y - 3), (x - 6, y - 13), (x + 6, y - 13),
             (x + 6, y - 3)],
        )
        pygame.draw.line(
            screen, _lit(COLOR_STEEL, 1.2), (x - 6, y - 13), (x + 6, y - 13), 2
        )
        pygame.draw.line(
            screen, COLOR_OUTLINE, (x, y - 12), (x, y - 6), 2
        )
        pygame.draw.line(
            screen, COLOR_OUTLINE, (x - 3, y - 9), (x + 3, y - 9), 2
        )
        pygame.draw.line(
            screen, colors.trim, (x, y - 15), (x, y - 13), 2
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, [
            (x - 6, y - 3), (x - 6, y - 13), (x + 6, y - 13),
            (x + 6, y - 3),
        ], 1)


def _draw_hero_weapon(screen, variant, colors, x: int, y: int) -> None:
    """Signature or equipped weapon, styled by class.

    Equipped tiers keep their loot silhouettes: short dagger,
    long sword, headed axe. Class styling changes guard/blade
    shape and edge treatment, never the tier read.
    """
    edge = colors.weapon_edge
    if variant.kind == "mace":
        pygame.draw.line(screen, COLOR_WOOD, (x + 5, y + 7), (x + 10, y - 4), 3)
        pygame.draw.circle(screen, COLOR_STEEL, (x + 11, y - 6), 5)
        pygame.draw.circle(screen, _dark(COLOR_STEEL, 0.65), (x + 12, y - 5), 4)
        for stud in ((11, -11), (15, -7), (13, -2), (7, -7)):
            pygame.draw.circle(
                screen, colors.trim, (x + stud[0], y + stud[1]), 1
            )
        pygame.draw.circle(screen, COLOR_OUTLINE, (x + 11, y - 6), 5, 1)
        _glint(screen, (x + 9, y - 8))
        return
    if variant.kind == "staff":
        pygame.draw.line(screen, COLOR_WOOD, (x + 5, y + 8), (x + 10, y - 8), 2)
        flame = [
            (x + 11, y - 15), (x + 15, y - 9), (x + 13, y - 5),
            (x + 9, y - 5), (x + 8, y - 9),
        ]
        pygame.draw.polygon(screen, colors.accent, flame)
        pygame.draw.polygon(screen, COLOR_OUTLINE, flame, 1)
        pygame.draw.circle(screen, colors.trim, (x + 11, y - 8), 2)
        pygame.draw.circle(screen, COLOR_GLINT, (x + 10, y - 10), 1)
        return
    if variant.kind == "paired_daggers":
        blade = [
            (x + 6, y + 3), (x + 13, y - 7),
            (x + 14, y - 4), (x + 8, y + 5),
        ]
        pygame.draw.polygon(screen, edge, blade)
        pygame.draw.polygon(screen, COLOR_OUTLINE, blade, 1)
        pygame.draw.line(screen, COLOR_WOOD, (x + 4, y + 6), (x + 7, y + 3), 2)
        pygame.draw.line(screen, colors.trim, (x + 5, y + 2), (x + 8, y + 5), 1)
        _glint(screen, (x + 13, y - 6))
        return

    if variant.kind == "spear":
        # The storm spear: a long haft past the shoulder and a
        # leaf head that carries the charge.
        pygame.draw.line(screen, COLOR_WOOD, (x + 4, y + 8), (x + 11, y - 9), 2)
        head = [
            (x + 11, y - 14), (x + 14, y - 10),
            (x + 12, y - 6), (x + 10, y - 9),
        ]
        pygame.draw.polygon(screen, edge, head)
        pygame.draw.polygon(screen, COLOR_OUTLINE, head, 1)
        pygame.draw.line(
            screen, colors.accent, (x + 11, y - 12), (x + 12, y - 8), 1
        )
        for spark in ((15, -13), (16, -8)):
            pygame.draw.circle(
                screen, colors.accent, (x + spark[0], y + spark[1]), 1
            )
        _glint(screen, (x + 12, y - 11))
        return
    if variant.kind == "longsword":
        # The blessed longsword: a longer blade than any tier
        # sword, a wide trim crossguard, and a bright pommel.
        pygame.draw.line(screen, edge, (x + 6, y + 4), (x + 15, y - 11), 3)
        pygame.draw.line(
            screen, _lit(edge, 1.25), (x + 7, y + 3), (x + 15, y - 10), 1
        )
        pygame.draw.line(
            screen, colors.trim, (x + 3, y + 1), (x + 9, y + 7), 3
        )
        pygame.draw.line(screen, COLOR_WOOD, (x + 4, y + 6), (x + 7, y + 3), 2)
        pygame.draw.circle(screen, colors.accent, (x + 3, y + 7), 2)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x + 3, y + 7), 2, 1)
        _glint(screen, (x + 14, y - 10))
        return
    if variant.kind == "bow":
        # The hunting bow: a tall curved limb, a taut string, and
        # an arrow nocked along the draw line.
        pygame.draw.arc(
            screen, COLOR_WOOD, (x + 6, y - 14, 14, 30), -1.2, 1.2, 3
        )
        pygame.draw.line(
            screen, colors.trim, (x + 17, y - 11), (x + 17, y + 11), 1
        )
        pygame.draw.line(screen, edge, (x + 8, y), (x + 18, y), 1)
        pygame.draw.polygon(
            screen, edge, [(x + 18, y - 2), (x + 21, y), (x + 18, y + 2)]
        )
        pygame.draw.line(
            screen, colors.accent, (x + 8, y - 2), (x + 10, y), 1
        )
        pygame.draw.line(
            screen, colors.accent, (x + 8, y + 2), (x + 10, y), 1
        )
        _glint(screen, (x + 19, y - 1))
        return
    if variant.kind == "axe":
        pygame.draw.line(screen, COLOR_WOOD, (x + 5, y + 7), (x + 10, y - 6), 2)
        if variant.style == "heavy":
            head = [
                (x + 8, y - 10), (x + 15, y - 9),
                (x + 15, y), (x + 9, y - 2),
            ]
            head_color = COLOR_STEEL
        elif variant.style == "curved":
            head = [
                (x + 8, y - 10), (x + 15, y - 7), (x + 13, y + 1),
                (x + 10, y - 2), (x + 12, y - 5),
            ]
            head_color = edge
        else:
            head = [
                (x + 8, y - 9), (x + 14, y - 5),
                (x + 12, y + 1), (x + 9, y - 2),
            ]
            head_color = (240, 170, 90) if variant.style == "balanced" else edge
        pygame.draw.polygon(screen, head_color, head)
        pygame.draw.polygon(screen, COLOR_OUTLINE, head, 1)
        pygame.draw.line(
            screen, colors.accent, (x + 13, y - 7), (x + 13, y), 1
        )
        if variant.style == "ember":
            for spark in ((15, -9), (16, -4), (14, 2)):
                pygame.draw.circle(
                    screen, colors.accent, (x + spark[0], y + spark[1]), 1
                )
        if variant.style == "charged":
            for spark in ((16, -10), (15, -3)):
                pygame.draw.circle(
                    screen, colors.accent, (x + spark[0], y + spark[1]), 1
                )
        _glint(screen, (x + 13, y - 6))
        return

    if variant.kind == "dagger":
        if variant.style == "curved":
            blade = [
                (x + 6, y + 3), (x + 11, y - 4),
                (x + 12, y - 1), (x + 8, y + 5),
            ]
            pygame.draw.polygon(screen, edge, blade)
            pygame.draw.polygon(screen, COLOR_OUTLINE, blade, 1)
        elif variant.style == "heavy":
            blade = [
                (x + 6, y + 4), (x + 9, y - 3),
                (x + 11, y - 2), (x + 8, y + 5),
            ]
            pygame.draw.polygon(screen, COLOR_STEEL, blade)
            pygame.draw.polygon(screen, COLOR_OUTLINE, blade, 1)
            pygame.draw.line(
                screen, colors.trim, (x + 4, y + 2), (x + 9, y + 6), 2
            )
        else:
            pygame.draw.line(screen, edge, (x + 6, y + 4), (x + 9, y - 2), 2)
            if variant.style == "ember":
                pygame.draw.line(
                    screen, colors.accent, (x + 7, y + 3), (x + 10, y - 3), 1
                )
            if variant.style == "charged":
                pygame.draw.lines(
                    screen, colors.accent, False,
                    [(x + 8, y + 2), (x + 10, y), (x + 9, y - 3)], 1,
                )
        pygame.draw.line(screen, COLOR_WOOD, (x + 4, y + 6), (x + 7, y + 3), 2)
        _glint(screen, (x + 9, y - 2))
        return

    # Sword: signature Wanderer blade or equipped tier 2.
    if variant.style == "heavy":
        blade = [
            (x + 6, y + 4), (x + 12, y - 8),
            (x + 15, y - 7), (x + 9, y + 5),
        ]
        pygame.draw.polygon(screen, COLOR_STEEL, blade)
        pygame.draw.polygon(screen, COLOR_OUTLINE, blade, 1)
        pygame.draw.line(
            screen, colors.trim, (x + 4, y + 2), (x + 9, y + 7), 2
        )
    elif variant.style == "curved":
        blade = [
            (x + 6, y + 4), (x + 14, y - 8),
            (x + 15, y - 4), (x + 8, y + 5),
        ]
        pygame.draw.polygon(screen, edge, blade)
        pygame.draw.polygon(screen, COLOR_OUTLINE, blade, 1)
    else:
        blade_color = (170, 200, 240) if variant.tier == 2 else COLOR_STEEL
        if variant.style == "ember":
            blade_color = edge
        if variant.style == "charged":
            blade_color = edge
        # Signature sword is shorter than the equipped tier-2 blade.
        tip = (x + 11, y - 5) if variant.tier == 0 else (x + 13, y - 8)
        pygame.draw.line(screen, blade_color, (x + 6, y + 4), tip, 2)
        pygame.draw.line(
            screen, _lit(blade_color, 1.25), (x + 7, y + 3), tip, 1
        )
        if variant.style == "ember":
            for rune in ((9, 0), (11, -4), (13, -8)):
                pygame.draw.circle(
                    screen, colors.accent, (x + rune[0], y + rune[1]), 1
                )
        if variant.style == "charged":
            for spark in ((10, -1), (12, -5)):
                pygame.draw.circle(
                    screen, colors.accent, (x + spark[0], y + spark[1]), 1
                )
    pygame.draw.line(screen, COLOR_WOOD, (x + 4, y + 6), (x + 7, y + 3), 2)
    _glint(screen, (x + 11, y - 5) if variant.tier == 0 else (x + 13, y - 8))


def _draw_class_badge(screen, profile, colors, center, hero_color) -> None:
    """Shapes-fallback class badge at the hero circle's lower right."""
    x, y = center[0] + 8, center[1] + 8
    if profile.badge == "square":
        points = [(x - 4, y - 4), (x + 4, y - 4), (x + 4, y + 4), (x - 4, y + 4)]
    elif profile.badge == "triangle":
        points = [(x, y - 5), (x + 5, y + 4), (x - 5, y + 4)]
    elif profile.badge == "crescent":
        pygame.draw.circle(screen, colors.cloak, (x, y), 5)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y), 5, 1)
        pygame.draw.circle(screen, hero_color, (x + 2, y - 1), 4)
        pygame.draw.circle(screen, colors.trim, (x + 3, y + 3), 1)
        return
    elif profile.badge == "bolt":
        points = [
            (x + 1, y - 5), (x + 4, y), (x + 1, y),
            (x + 2, y + 5), (x - 3, y + 1), (x, y + 1),
        ]
        pygame.draw.polygon(screen, colors.cloak, points)
        pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)
        pygame.draw.circle(screen, colors.trim, (x + 3, y + 4), 1)
        return
    elif profile.badge == "arrow":
        # A downward broadhead: head triangle over a short shaft.
        points = [(x - 4, y - 1), (x + 4, y - 1), (x, y + 5)]
        pygame.draw.polygon(screen, colors.cloak, points)
        pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)
        pygame.draw.line(screen, colors.trim, (x, y - 5), (x, y - 1), 2)
        pygame.draw.line(screen, colors.trim, (x - 3, y - 5), (x + 3, y - 5), 1)
        return
    elif profile.badge == "cross":
        # A plain cross: vertical bar over a shorter crossbar.
        points = [
            (x - 1, y - 5), (x + 1, y - 5), (x + 1, y - 1),
            (x + 4, y - 1), (x + 4, y + 1), (x + 1, y + 1),
            (x + 1, y + 5), (x - 1, y + 5), (x - 1, y + 1),
            (x - 4, y + 1), (x - 4, y - 1), (x - 1, y - 1),
        ]
        pygame.draw.polygon(screen, colors.cloak, points)
        pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)
        pygame.draw.circle(screen, colors.trim, (x, y), 1)
        return
    else:  # Diamond.
        points = [(x, y - 5), (x + 5, y), (x, y + 5), (x - 5, y)]
    pygame.draw.polygon(screen, colors.cloak, points)
    pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)
    pygame.draw.circle(screen, colors.trim, (x, y), 1)


def _draw_hero_sprite(
    screen, fighter: Fighter, center, tile: int, color, palette,
    hero_class: str = "wanderer",
) -> None:
    x, y = center
    profile = hero_sprite_profile(hero_class)
    colors = hero_sprite_colors(profile.key, palette)
    cloak = colors.cloak
    # Class silhouette first: tint is only one of several cues.
    body = _hero_body_points(profile, x, y)
    pygame.draw.polygon(screen, cloak, body)
    # Cloak shading: shadowed right fall, fold lines, class hem
    # pattern, and a darker hem so the hero pops off floor tiles.
    half = profile.body_half_width
    pygame.draw.polygon(
        screen, _dark(cloak, 0.65),
        [(x + 2, y - 2), (x + half, y + 10), (x + 1, y + 10)],
    )
    pygame.draw.line(
        screen, _lit(cloak, 1.5), body[0], (x - half, y + 10), 2
    )
    _fold_lines(screen, cloak, [((x - 3, y + 2), (x - 5, y + 9)),
                                ((x + 3, y + 2), (x + 5, y + 9))])
    _draw_cloak_pattern(screen, profile, colors, x, y)
    pygame.draw.line(
        screen, _dark(cloak, 0.5), (x - half, y + 10), (x + half, y + 10), 2
    )
    pygame.draw.polygon(screen, COLOR_OUTLINE, body, 1)
    # Belt with a class-trim buckle under the chest.
    pygame.draw.line(screen, COLOR_WOOD, (x - 5, y + 7), (x + 5, y + 7), 2)
    pygame.draw.rect(screen, colors.trim, (x - 1, y + 6, 3, 3))
    plate = None
    if fighter.armor_bonus > 0:
        # Tier by armor key, not bonus: enchanted Chainmail +1 has
        # plate's bonus but must still read as chainmail. The bonus
        # fallback covers fighters built without a key (tests).
        plate = (
            (170, 120, 70)
            if fighter.armor_key == "leather_armor"
            or (not fighter.armor_key and fighter.armor_bonus == 1)
            else (180, 190, 205)
            if fighter.armor_key == "chainmail"
            or (not fighter.armor_key and fighter.armor_bonus == 2)
            else (220, 225, 240)
        )
        chest = [(x - 5, y - 2), (x + 5, y - 2), (x, y + 7)]
        pygame.draw.polygon(screen, plate, chest)
        pygame.draw.polygon(
            screen, _lit(plate, 1.25), [(x - 5, y - 2), (x, y - 2), (x, y + 7)]
        )
        pygame.draw.line(screen, _dark(plate, 0.6), (x, y - 2), (x, y + 7), 1)
        for rx in (-3, 3):  # shoulder rivets
            pygame.draw.circle(screen, _dark(plate, 0.5), (x + rx, y - 1), 1)
        pygame.draw.polygon(screen, COLOR_OUTLINE, chest, 1)
        _glint(screen, (x - 3, y))
    if fighter.amulet_key:
        # A worn amulet shows as a small pendant at the chest,
        # stoned in its own color; it draws over cloak and armor
        # alike, so the third slot is visible like the other two.
        stone = _AMULET_STONE_COLORS.get(
            fighter.amulet_key, (240, 200, 90)
        )
        pygame.draw.line(screen, COLOR_WOOD, (x - 3, y - 5), (x, y), 1)
        pygame.draw.line(screen, COLOR_WOOD, (x + 3, y - 5), (x, y), 1)
        pygame.draw.circle(screen, stone, (x, y + 1), 2)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 1), 2, 1)
    # Held weapon shows the equipped tier: bare hand sword, dagger,
    # longer sword, then axe head. Tier by weapon key, not bonus:
    # an enchanted Sword +1 has an axe's bonus but is still a sword.
    # The bonus fallback covers fighters built without a key.
    if fighter.weapon_key in ("short_spear", "spear", "war_spear"):
        # Spear: a long haft rising past the shoulder, leaf tip high.
        pygame.draw.line(screen, COLOR_WOOD, (x + 3, y + 8), (x + 10, y - 11), 2)
        pygame.draw.polygon(
            screen, COLOR_STEEL,
            [(x + 8, y - 8), (x + 13, y - 15), (x + 12, y - 6)],
        )
        pygame.draw.line(
            screen, _lit(COLOR_STEEL, 1.25), (x + 10, y - 9), (x + 12, y - 13), 1
        )
        _glint(screen, (x + 12, y - 14))
    elif fighter.weapon_key == "axe" or (
        not fighter.weapon_key and fighter.weapon_bonus >= 3
    ):
        pygame.draw.line(screen, COLOR_WOOD, (x + 5, y + 7), (x + 10, y - 6), 2)
        pygame.draw.polygon(
            screen, (240, 170, 90),
            [(x + 8, y - 9), (x + 14, y - 5), (x + 12, y + 1), (x + 9, y - 2)],
        )
        pygame.draw.line(
            screen, _lit((240, 170, 90), 1.2), (x + 12, y - 7), (x + 12, y), 1
        )
        _glint(screen, (x + 13, y - 6))
    elif fighter.weapon_key == "dagger" or (
        not fighter.weapon_key and fighter.weapon_bonus == 1
    ):
        pygame.draw.line(screen, COLOR_STEEL, (x + 6, y + 4), (x + 9, y - 2), 2)
        pygame.draw.line(screen, COLOR_WOOD, (x + 4, y + 6), (x + 7, y + 3), 2)
        _glint(screen, (x + 9, y - 2))
    elif fighter.weapon_key == "sword" or (
        not fighter.weapon_key and fighter.weapon_bonus == 2
    ):
        pygame.draw.line(screen, (170, 200, 240), (x + 6, y + 4), (x + 13, y - 8), 2)
        pygame.draw.line(
            screen, _lit((170, 200, 240), 1.25), (x + 7, y + 3), (x + 13, y - 8), 1
        )
        pygame.draw.line(screen, COLOR_WOOD, (x + 4, y + 6), (x + 7, y + 3), 2)
        _glint(screen, (x + 13, y - 8))

    _draw_hero_offhand(screen, profile, colors, x, y)
    if profile.key == "warden":
        # The shield carries the emblem; the chest stays readable
        # for armor tier underneath.
        _draw_class_emblem(
            screen, profile.emblem, (x - 8, y + 3), colors,
            _dark(colors.cloak, 0.72),
        )

    else:
        _draw_class_emblem(
            screen, profile.emblem, (x, y + 1), colors,
            plate if plate is not None else _dark(cloak, 0.65),
        )
    _draw_hero_head(screen, profile, colors, color, x, y)
    # Signature weapon at tier 0; equipped dagger/sword/axe tiers
    # keep their silhouettes with class styling (core/class_sprites).
    _draw_hero_weapon(
        screen,
        hero_weapon_variant(
            profile.key, fighter.weapon_bonus, fighter.weapon_key
        ),
        colors, x, y,
    )


def _draw_bat_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    for side in (-1, 1):
        wing = [(x, y - 2), (x + side * 12, y - 8), (x + side * 9, y + 1),
                (x + side * 12, y + 4), (x, y + 4)]
        pygame.draw.polygon(screen, color, wing)
        # Membrane fingers radiating from the shoulder, lit top edge.
        for tip_x, tip_y in ((12, -8), (9, 1), (12, 4)):
            pygame.draw.line(
                screen, _dark(color, 0.55),
                (x + side * 2, y), (x + side * tip_x, y + tip_y), 1,
            )
        pygame.draw.line(
            screen, _lit(color, 1.45), (x, y - 2), (x + side * 12, y - 8), 1
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, wing, 1)
    pygame.draw.circle(screen, dim(color, 2), center, 5)
    _rim_arc(screen, (x - 5, y - 5, 10, 10), color, 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, center, 5, 1)
    for side in (-1, 1):
        ear = [(x + side * 2, y - 4), (x + side * 5, y - 10), (x + side * 6, y - 3)]
        pygame.draw.polygon(screen, color, ear)
        pygame.draw.polygon(
            screen, _dark(color, 0.5),
            [(x + side * 3, y - 5), (x + side * 5, y - 9), (x + side * 5, y - 4)],
        )
        eye = (240, 110, 30) if palette != PALETTE_DEFAULT else (255, 80, 80)
        pygame.draw.circle(screen, eye, (x + side * 2, y - 1), 1)
        # Tiny fangs under the eyes.
        pygame.draw.polygon(
            screen, COLOR_GLINT,
            [(x + side * 2 - 1, y + 2), (x + side * 2 + 1, y + 2),
             (x + side * 2, y + 4)],
        )


def _draw_goblin_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    for side in (-1, 1):  # long ears, shaded inner ear
        ear = [(x + side * 4, y - 6), (x + side * 12, y - 10), (x + side * 5, y - 2)]
        pygame.draw.polygon(screen, color, ear)
        pygame.draw.polygon(
            screen, _dark(color, 0.55),
            [(x + side * 5, y - 5), (x + side * 10, y - 8), (x + side * 6, y - 3)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, ear, 1)
    pygame.draw.circle(screen, color, (x, y - 4), 5)
    _rim_arc(screen, (x - 5, y - 9, 10, 10), color, 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 4), 5, 1)
    tunic = [(x - 6, y + 10), (x, y), (x + 6, y + 10)]
    pygame.draw.polygon(screen, dim(color, 2), tunic)
    # Ragged tunic: lit left fold, rope belt, patched hem.
    pygame.draw.line(
        screen, _lit(dim(color, 2), 1.5), (x, y), (x - 6, y + 10), 1
    )
    pygame.draw.line(screen, COLOR_WOOD, (x - 4, y + 6), (x + 4, y + 6), 2)
    pygame.draw.rect(screen, _dark(color, 0.7), (x - 5, y + 8, 3, 2))
    pygame.draw.polygon(screen, COLOR_OUTLINE, tunic, 1)
    pygame.draw.line(screen, COLOR_STEEL, (x + 6, y + 6), (x + 11, y), 2)
    _glint(screen, (x + 11, y))
    # Sly grin with one fang, under the eyes.
    pygame.draw.arc(screen, COLOR_OUTLINE, (x - 3, y - 4, 6, 4), 3.4, 6.0, 1)
    pygame.draw.polygon(
        screen, COLOR_GLINT, [(x + 1, y - 1), (x + 3, y - 1), (x + 2, y + 1)]
    )
    pygame.draw.circle(screen, COLOR_OUTLINE, (x - 2, y - 5), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 2, y - 5), 1)


def _draw_slime_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    pygame.draw.ellipse(screen, color, (x - 10, y - 4, 20, 14))
    # Gel shading: darker settled base, translucent-looking core,
    # glossy crescent and bubbles suspended inside.
    pygame.draw.ellipse(screen, _dark(color, 0.7), (x - 10, y + 3, 20, 7))
    pygame.draw.ellipse(screen, dim(color, 2), (x - 6, y - 9, 12, 10))
    pygame.draw.ellipse(screen, _lit(color, 1.3), (x - 4, y - 8, 8, 6))
    pygame.draw.arc(screen, _lit(color, 1.7), (x - 9, y - 5, 18, 13), 0.7, 2.5, 2)
    for bx, by, br in ((-6, 4, 1), (6, 2, 1), (4, 6, 1), (-3, -6, 1)):
        pygame.draw.circle(screen, _lit(color, 1.8), (x + bx, y + by), br)
    pygame.draw.ellipse(screen, COLOR_OUTLINE, (x - 10, y - 4, 20, 14), 1)
    # A drip escaping at the base sells the ooze.
    pygame.draw.circle(screen, color, (x + 9, y + 9), 2)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 9, y + 9), 2, 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x - 3, y), 2)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 3, y), 2)
    pygame.draw.circle(screen, COLOR_GLINT, (x - 4, y - 1), 1)  # eye shine
    pygame.draw.circle(screen, COLOR_GLINT, (x + 2, y - 1), 1)
    pygame.draw.arc(screen, COLOR_OUTLINE, (x - 4, y, 8, 6), 3.4, 6.0, 1)
    _glint(screen, (x - 6, y - 6))


def _draw_archer_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    robe = (90, 90, 110)
    body = [(x - 6, y + 10), (x, y - 2), (x + 6, y + 10)]
    pygame.draw.polygon(screen, robe, body)
    # Tattered robe shading plus exposed ribs over it.
    pygame.draw.polygon(
        screen, _dark(robe, 0.6), [(x + 2, y), (x + 6, y + 10), (x + 1, y + 10)]
    )
    pygame.draw.line(screen, _lit(robe, 1.45), (x, y - 2), (x - 6, y + 10), 1)
    for rib_y in (2, 5, 8):
        pygame.draw.arc(
            screen, color, (x - 4, y + rib_y - 2, 8, 5), 3.4, 6.0, 1
        )
    pygame.draw.polygon(screen, COLOR_OUTLINE, body, 1)
    pygame.draw.circle(screen, color, (x, y - 6), 5)  # skull
    _rim_arc(screen, (x - 5, y - 11, 10, 10), color, 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 6), 5, 1)
    # Eye sockets with ember pupils: the aiming tell stays readable.
    pygame.draw.circle(screen, COLOR_OUTLINE, (x - 2, y - 7), 2)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 2, y - 7), 2)
    ember = (240, 110, 30) if palette != PALETTE_DEFAULT else (255, 90, 60)
    pygame.draw.circle(screen, ember, (x - 2, y - 7), 1)
    pygame.draw.circle(screen, ember, (x + 2, y - 7), 1)
    # Cracked cranium and teeth ticks.
    pygame.draw.lines(
        screen, _dark(color, 0.55), False,
        [(x + 1, y - 11), (x + 3, y - 9), (x + 2, y - 7)], 1,
    )
    for tooth in (-2, 0, 2):
        pygame.draw.line(
            screen, COLOR_OUTLINE, (x + tooth, y - 3), (x + tooth, y - 1), 1
        )
    pygame.draw.arc(screen, COLOR_WOOD, (x + 2, y - 10, 12, 20), -1.2, 1.2, 2)
    pygame.draw.arc(
        screen, _lit(COLOR_WOOD, 1.45), (x + 2, y - 10, 12, 20), 0.5, 1.2, 1
    )
    pygame.draw.line(screen, COLOR_STEEL, (x + 9, y - 9), (x + 9, y + 9), 1)
    # Nocked arrow along the string, tip glinting.
    pygame.draw.line(screen, COLOR_WOOD, (x + 3, y), (x + 12, y), 1)
    pygame.draw.polygon(
        screen, COLOR_STEEL, [(x + 12, y - 2), (x + 15, y), (x + 12, y + 2)]
    )
    _glint(screen, (x + 14, y))


def _draw_cultist_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    robe = [(x, y - 12), (x + 8, y + 10), (x - 8, y + 10)]
    pygame.draw.polygon(screen, color, robe)
    # Robe shading: lit hood edge, shadowed fall, folds, rope belt,
    # and a ritual sigil stitched at the chest.
    pygame.draw.polygon(
        screen, _dark(color, 0.6), [(x + 3, y - 6), (x + 8, y + 10), (x + 1, y + 10)]
    )
    pygame.draw.line(screen, _lit(color, 1.5), (x, y - 12), (x - 8, y + 10), 2)
    _fold_lines(screen, color, [((x - 3, y + 1), (x - 5, y + 9)),
                                ((x + 3, y + 1), (x + 5, y + 9))])
    pygame.draw.line(screen, COLOR_WOOD, (x - 5, y + 5), (x + 5, y + 5), 2)
    pygame.draw.polygon(screen, COLOR_OUTLINE, robe, 1)
    stun = status_color(palette, "stun", COLOR_STUN)
    pygame.draw.circle(screen, stun, (x, y + 1), 2, 1)  # sigil ring
    pygame.draw.line(screen, stun, (x, y - 1), (x, y + 3), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 4), 4)  # hooded face
    pygame.draw.arc(
        screen, _lit(color, 1.6), (x - 4, y - 8, 8, 8), 0.6, 2.6, 1
    )  # hood rim
    pygame.draw.circle(screen, stun, (x - 2, y - 5), 1)
    pygame.draw.circle(screen, stun, (x + 2, y - 5), 1)
    pygame.draw.line(screen, COLOR_WOOD, (x + 9, y + 10), (x + 9, y - 8), 2)
    pygame.draw.line(
        screen, _dark(COLOR_WOOD, 0.6), (x + 10, y + 10), (x + 10, y - 8), 1
    )
    pygame.draw.circle(screen, stun, (x + 9, y - 10), 3)  # stun orb
    pygame.draw.circle(screen, _lit(stun, 1.3), (x + 8, y - 11), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 9, y - 10), 3, 1)
    _glint(screen, (x + 9, y - 12))


def _draw_golem_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    pygame.draw.rect(screen, color, (x - 9, y - 2, 18, 12))
    # Stone plates: lit top, shadowed right side, seams and rivets.
    pygame.draw.rect(screen, _lit(color, 1.35), (x - 9, y - 2, 18, 3))
    pygame.draw.rect(screen, _dark(color, 0.65), (x + 5, y - 2, 4, 12))
    pygame.draw.line(screen, COLOR_OUTLINE, (x - 9, y + 4), (x + 9, y + 4), 2)
    pygame.draw.line(screen, _dark(color, 0.55), (x - 3, y - 2), (x - 3, y + 4), 1)
    pygame.draw.line(screen, _dark(color, 0.55), (x + 3, y + 4), (x + 3, y + 10), 1)
    for rx, ry in ((-7, 0), (7, 0), (-7, 8), (7, 8)):
        pygame.draw.circle(screen, _dark(color, 0.45), (x + rx, y + ry), 1)
    pygame.draw.rect(screen, COLOR_OUTLINE, (x - 9, y - 2, 18, 12), 1)
    pygame.draw.rect(screen, dim(color, 2), (x - 6, y - 10, 12, 9))
    pygame.draw.rect(screen, _lit(dim(color, 2), 1.5), (x - 6, y - 10, 12, 2))
    pygame.draw.rect(screen, COLOR_OUTLINE, (x - 6, y - 10, 12, 9), 1)
    crystal = (230, 140, 190) if palette != PALETTE_DEFAULT else (200, 160, 255)
    gem = [(x, y - 14), (x + 4, y - 7), (x - 4, y - 7)]
    pygame.draw.polygon(screen, crystal, gem)
    pygame.draw.polygon(
        screen, _lit(crystal, 1.3), [(x, y - 14), (x, y - 7), (x - 4, y - 7)]
    )
    pygame.draw.polygon(screen, COLOR_OUTLINE, gem, 1)
    _glint(screen, (x - 1, y - 11))
    pygame.draw.circle(screen, crystal, (x - 3, y - 6), 1)
    pygame.draw.circle(screen, crystal, (x + 3, y - 6), 1)
    # Glowing core set into the chest plate, crack lines around it.
    pygame.draw.circle(screen, crystal, (x, y + 7), 2)
    pygame.draw.circle(screen, _lit(crystal, 1.35), (x - 1, y + 6), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 7), 2, 1)
    pygame.draw.lines(
        screen, _dark(color, 0.5), False,
        [(x - 2, y + 6), (x - 6, y + 5), (x - 8, y + 7)], 1,
    )


def _draw_mimic_sprite(screen, fighter, center, tile, color, palette):
    """A woken mimic: sprung coffer lid, fangs, and a lolling tongue."""
    x, y = center
    # Coffer body (the chest it pretended to be).
    pygame.draw.rect(screen, dim(color, 2), (x - 9, y + 1, 18, 10))
    pygame.draw.rect(screen, color, (x - 9, y + 1, 18, 10), 2)
    # Lid thrown back above, teeth along its lower edge.
    pygame.draw.rect(screen, color, (x - 9, y - 11, 18, 6))
    pygame.draw.rect(screen, _lit(color, 1.3), (x - 9, y - 11, 18, 2))
    pygame.draw.rect(screen, COLOR_OUTLINE, (x - 9, y - 11, 18, 6), 1)
    for tooth_x in range(x - 7, x + 8, 4):
        pygame.draw.polygon(
            screen, (245, 245, 245) if palette != PALETTE_DEFAULT else (245, 240, 220),
            [(tooth_x, y - 5), (tooth_x + 3, y - 5), (tooth_x + 1, y - 1)],
        )
    # Maw between lid and body, tongue out.
    pygame.draw.rect(screen, COLOR_OUTLINE, (x - 7, y - 4, 14, 5))
    tongue = (230, 90, 110) if palette == PALETTE_DEFAULT else (240, 110, 30)
    pygame.draw.ellipse(screen, tongue, (x - 2, y - 2, 7, 5))
    # Eyes on stalks over the lid: it is watching you back.
    for side in (-1, 1):
        pygame.draw.line(
            screen, color, (x + side * 5, y - 11), (x + side * 6, y - 14), 2
        )
        pygame.draw.circle(screen, color, (x + side * 6, y - 15), 2)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x + side * 6, y - 15), 1)


def _draw_warden_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    mantle = [(x, y - 6), (x + 10, y + 11), (x - 10, y + 11)]
    pygame.draw.polygon(screen, dim(color, 2), mantle)
    # Broad mantle shading: lit left sweep, deep right fall, folds,
    # and a gold-trimmed hem so the boss reads bigger than a cultist.
    pygame.draw.polygon(
        screen, _dark(dim(color, 2), 0.6),
        [(x + 3, y - 3), (x + 10, y + 11), (x + 1, y + 11)],
    )
    pygame.draw.line(
        screen, _lit(dim(color, 2), 1.6), (x, y - 6), (x - 10, y + 11), 2
    )
    _fold_lines(screen, dim(color, 2), [((x - 4, y + 1), (x - 7, y + 10)),
                                        ((x + 4, y + 1), (x + 7, y + 10))])
    stun = status_color(palette, "stun", COLOR_STUN)
    pygame.draw.line(screen, stun, (x - 10, y + 11), (x + 10, y + 11), 2)
    pygame.draw.polygon(screen, COLOR_OUTLINE, mantle, 1)
    # Pauldrons: armored shoulders no other robed sprite has.
    for side in (-1, 1):
        pygame.draw.circle(screen, color, (x + side * 7, y - 2), 3)
        _rim_arc(
            screen, (x + side * 7 - 3, y - 5, 6, 6), color, 1
        )
        pygame.draw.circle(screen, COLOR_OUTLINE, (x + side * 7, y - 2), 3, 1)
    pygame.draw.circle(screen, color, (x, y - 7), 5)
    _rim_arc(screen, (x - 5, y - 12, 10, 10), color, 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 7), 5, 1)
    for side in (-1, 1):  # crown horns, shaded inner face
        horn = [(x + side * 3, y - 11), (x + side * 9, y - 15), (x + side * 7, y - 8)]
        pygame.draw.polygon(screen, stun, horn)
        pygame.draw.polygon(
            screen, _dark(stun, 0.65),
            [(x + side * 5, y - 11), (x + side * 9, y - 15), (x + side * 7, y - 9)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, horn, 1)
    # Crown band between the horns with a center gem.
    pygame.draw.rect(screen, stun, (x - 4, y - 12, 8, 3))
    pygame.draw.rect(screen, COLOR_OUTLINE, (x - 4, y - 12, 8, 3), 1)
    pygame.draw.circle(screen, color, (x, y - 10), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x - 2, y - 8), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 2, y - 8), 1)
    # Aether orb in a gold ring, glinting.
    pygame.draw.circle(screen, stun, (x, y + 3), 4, 1)
    pygame.draw.circle(screen, stun, (x, y + 3), 3)
    pygame.draw.circle(screen, _lit(stun, 1.3), (x - 1, y + 2), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 3), 3, 1)
    _glint(screen, (x, y))


def _draw_tyrant_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # Bulky armored brute: a broad trapezoidal cuirass with plate
    # seams, unlike the warden's robe mantle or the golem's blocky
    # slab. Shading derives from the palette color, so the
    # colorblind remap keeps the same read.
    armor = _dark(color, 0.8)
    torso = [(x - 7, y - 4), (x + 7, y - 4), (x + 10, y + 11), (x - 10, y + 11)]
    pygame.draw.polygon(screen, armor, torso)
    pygame.draw.polygon(
        screen, _dark(armor, 0.6),
        [(x + 2, y - 4), (x + 7, y - 4), (x + 10, y + 11), (x + 2, y + 11)],
    )
    pygame.draw.line(
        screen, _lit(armor, 1.6), (x - 7, y - 4), (x - 10, y + 11), 2
    )
    for seam_y in (y + 2, y + 7):  # horizontal plate seams
        pygame.draw.line(
            screen, _dark(armor, 0.55), (x - 8, seam_y), (x + 8, seam_y), 1
        )
    pygame.draw.polygon(screen, COLOR_OUTLINE, torso, 1)
    # Massive pauldrons and clawed fists at the tile edges.
    stun = status_color(palette, "stun", COLOR_STUN)
    for side in (-1, 1):
        pygame.draw.circle(screen, color, (x + side * 9, y - 4), 4)
        _rim_arc(screen, (x + side * 9 - 4, y - 8, 8, 8), color, 1)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x + side * 9, y - 4), 4, 1)
        pygame.draw.circle(screen, armor, (x + side * 11, y + 5), 3)
        pygame.draw.circle(
            screen, COLOR_OUTLINE, (x + side * 11, y + 5), 3, 1
        )
        for claw in (-2, 0, 2):  # pale claws under each fist
            pygame.draw.polygon(
                screen, COLOR_GLINT,
                [(x + side * 11 + claw - 1, y + 7),
                 (x + side * 11 + claw + 1, y + 7),
                 (x + side * 11 + claw, y + 10)],
            )
    # Horned helm: swept-back horns and a gold brow band, broader
    # than the imp's horns and without the warden's crown gem.
    pygame.draw.circle(screen, color, (x, y - 8), 5)
    _rim_arc(screen, (x - 5, y - 13, 10, 10), color, 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 8), 5, 1)
    for side in (-1, 1):
        horn = [
            (x + side * 4, y - 11), (x + side * 12, y - 14),
            (x + side * 11, y - 8), (x + side * 5, y - 8),
        ]
        pygame.draw.polygon(screen, stun, horn)
        pygame.draw.polygon(
            screen, _dark(stun, 0.65),
            [(x + side * 7, y - 11), (x + side * 12, y - 14),
             (x + side * 11, y - 9)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, horn, 1)
    pygame.draw.rect(screen, stun, (x - 5, y - 12, 10, 3))
    pygame.draw.rect(screen, COLOR_OUTLINE, (x - 5, y - 12, 10, 3), 1)
    # Ember eyes and a jagged furnace grin.
    ember = _lit(color, 1.7)
    pygame.draw.circle(screen, ember, (x - 2, y - 8), 1)
    pygame.draw.circle(screen, ember, (x + 2, y - 8), 1)
    pygame.draw.lines(
        screen, COLOR_OUTLINE, False,
        [(x - 3, y - 5), (x - 1, y - 4), (x + 1, y - 5), (x + 3, y - 4)], 1,
    )
    # Ember core: a faceted diamond set into the cuirass with
    # glowing crack lines radiating out — the stun-slam tell.
    core = [(x, y - 1), (x + 3, y + 3), (x, y + 7), (x - 3, y + 3)]
    pygame.draw.polygon(screen, ember, core)
    pygame.draw.polygon(
        screen, _lit(ember, 1.3), [(x, y - 1), (x, y + 7), (x - 3, y + 3)]
    )
    pygame.draw.polygon(screen, COLOR_OUTLINE, core, 1)
    _glint(screen, (x - 1, y + 2))
    for points in (
        [(x - 3, y + 3), (x - 7, y + 1), (x - 8, y + 4)],
        [(x + 3, y + 3), (x + 7, y + 5), (x + 6, y + 8)],
        [(x, y + 7), (x - 2, y + 10)],
    ):
        pygame.draw.lines(screen, ember, False, points, 1)



def _draw_revenant_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    frost = status_color(palette, "frozen", COLOR_FROZEN)
    # Tall tattered shroud, broader and longer than the wraith's
    # cloak, with icicle points along the hem instead of a robe
    # triangle: the third boss reads as a crowned revenant, not a
    # big wraith.
    shroud = [
        (x, y - 8), (x + 9, y - 2), (x + 11, y + 8), (x + 7, y + 5),
        (x + 5, y + 12), (x + 2, y + 7), (x, y + 12), (x - 2, y + 7),
        (x - 5, y + 12), (x - 7, y + 5), (x - 11, y + 8), (x - 9, y - 2),
    ]
    pygame.draw.polygon(screen, _dark(color, 0.72), shroud)
    pygame.draw.polygon(
        screen, _dark(_dark(color, 0.72), 0.6),
        [(x + 3, y - 5), (x + 9, y - 2), (x + 11, y + 8), (x + 2, y + 7)],
    )
    pygame.draw.line(
        screen, _lit(_dark(color, 0.72), 1.6), (x, y - 8), (x - 9, y - 2), 2
    )
    _fold_lines(screen, _dark(color, 0.72), [((x - 4, y), (x - 5, y + 8)),
                                        ((x + 4, y), (x + 5, y + 8))])
    pygame.draw.polygon(screen, COLOR_OUTLINE, shroud, 1)
    # Gravefrost shell: pale ice plates over the chest while intact;
    # once the phase has triggered (or HP is at half, mid-animation)
    # the plates are cracked apart with shard fragments — the phase
    # state is readable from the sprite, not color alone.
    shattered = fighter.boss_phase_triggered or (
        fighter.max_hp > 0 and fighter.hp * 2 <= fighter.max_hp
    )
    if shattered:
        for points in (
            [(x - 6, y - 1), (x - 2, y + 3), (x - 7, y + 6)],
            [(x + 6, y - 1), (x + 2, y + 3), (x + 7, y + 6)],
            [(x, y + 4), (x - 2, y + 8), (x + 2, y + 8)],
        ):
            pygame.draw.polygon(screen, frost, points)
            pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)
        pygame.draw.lines(
            screen, COLOR_OUTLINE, False,
            [(x, y - 2), (x - 2, y + 2), (x + 1, y + 5), (x - 1, y + 9)], 1,
        )
    else:
        shell = [(x, y - 3), (x + 6, y + 1), (x + 4, y + 8),
                 (x - 4, y + 8), (x - 6, y + 1)]
        pygame.draw.polygon(screen, frost, shell)
        pygame.draw.polygon(
            screen, _lit(frost, 1.25),
            [(x, y - 3), (x, y + 8), (x - 4, y + 8), (x - 6, y + 1)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, shell, 1)
        _glint(screen, (x - 2, y))
    # Hollow face under a five-spike ice crown, taller than the
    # wraith's three shards and without the warden's gold band.
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 8), 5)
    pygame.draw.arc(screen, frost, (x - 5, y - 13, 10, 10), 0.6, 2.6, 1)
    pygame.draw.circle(screen, frost, (x - 2, y - 9), 1)
    pygame.draw.circle(screen, frost, (x + 2, y - 9), 1)
    for dx, height in ((-7, 5), (-3, 8), (0, 10), (3, 8), (7, 5)):
        spike = [(x + dx - 2, y - 12), (x + dx, y - 12 - height),
                 (x + dx + 2, y - 12)]
        pygame.draw.polygon(screen, frost, spike)
        pygame.draw.polygon(
            screen, _lit(frost, 1.25),
            [(x + dx - 2, y - 12), (x + dx, y - 12 - height),
             (x + dx, y - 12)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, spike, 1)
    _glint(screen, (x, y - 21))
    # Frost lance held diagonally: the long-range freeze tell,
    # unlike the wraith's snowflake orb or the cultist's staff.
    pygame.draw.line(screen, _dark(color, 0.55), (x + 6, y + 11),
                     (x + 12, y - 6), 2)
    lance = [(x + 12, y - 13), (x + 14, y - 5), (x + 10, y - 5)]
    pygame.draw.polygon(screen, frost, lance)
    pygame.draw.polygon(
        screen, _lit(frost, 1.3),
        [(x + 12, y - 13), (x + 12, y - 5), (x + 10, y - 5)],
    )
    pygame.draw.polygon(screen, COLOR_OUTLINE, lance, 1)

def _draw_imp_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    for side in (-1, 1):  # small bat wings with membrane fingers
        wing = [(x, y), (x + side * 12, y - 6), (x + side * 9, y + 3), (x, y + 4)]
        pygame.draw.polygon(screen, dim(color, 2), wing)
        for tip_x, tip_y in ((12, -6), (9, 3)):
            pygame.draw.line(
                screen, _dark(dim(color, 2), 0.55),
                (x + side * 2, y + 1), (x + side * tip_x, y + tip_y), 1,
            )
        pygame.draw.line(
            screen, _lit(dim(color, 2), 1.6), (x, y), (x + side * 12, y - 6), 1
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, wing, 1)
    # Spade-tipped tail curling out to the left.
    pygame.draw.arc(screen, color, (x - 11, y + 3, 10, 8), 2.6, 5.4, 2)
    pygame.draw.polygon(
        screen, color, [(x - 11, y + 3), (x - 8, y + 6), (x - 12, y + 7)]
    )
    pygame.draw.circle(screen, color, (x, y - 3), 5)
    _rim_arc(screen, (x - 5, y - 8, 10, 10), color, 1)
    # Pale belly patch.
    pygame.draw.ellipse(screen, _lit(color, 1.45), (x - 3, y - 1, 6, 5))
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 3), 5, 1)
    stun = status_color(palette, "stun", COLOR_STUN)
    for side in (-1, 1):  # horns, shaded inner face
        horn = [(x + side * 3, y - 7), (x + side * 7, y - 12), (x + side * 6, y - 5)]
        pygame.draw.polygon(screen, stun, horn)
        pygame.draw.polygon(
            screen, _dark(stun, 0.65),
            [(x + side * 4, y - 7), (x + side * 7, y - 12), (x + side * 6, y - 6)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, horn, 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x - 2, y - 4), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 2, y - 4), 1)
    # Mischievous grin with two fangs.
    pygame.draw.arc(screen, COLOR_OUTLINE, (x - 3, y - 3, 6, 4), 3.4, 6.0, 1)
    for side in (-1, 1):
        pygame.draw.polygon(
            screen, COLOR_GLINT,
            [(x + side * 2 - 1, y), (x + side * 2 + 1, y), (x + side * 2, y + 2)],
        )
    # Ember flame in hand: the ranged poison tell, white-hot core.
    pygame.draw.polygon(
        screen, stun, [(x + 8, y + 8), (x + 11, y + 1), (x + 13, y + 8)]
    )
    pygame.draw.polygon(
        screen, color, [(x + 9, y + 8), (x + 11, y + 4), (x + 12, y + 8)]
    )
    pygame.draw.polygon(
        screen, COLOR_GLINT, [(x + 10, y + 8), (x + 11, y + 6), (x + 12, y + 8)]
    )


def _draw_wraith_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # Tattered ghost cloak with a wavy hem: no legs, unlike the
    # cultist's solid robe triangle or the warden's broad mantle.
    pygame.draw.polygon(
        screen,
        color,
        [
            (x, y - 11), (x + 7, y - 5), (x + 8, y + 5), (x + 5, y + 2),
            (x + 3, y + 9), (x, y + 4), (x - 3, y + 10), (x - 5, y + 3),
            (x - 8, y + 6), (x - 7, y - 5),
        ],
    )
    # Ghostly shading: lit left edge, translucent-feeling inner
    # folds trailing into the tattered hem.
    pygame.draw.line(screen, _lit(color, 1.5), (x, y - 11), (x - 7, y - 5), 2)
    pygame.draw.line(screen, _lit(color, 1.3), (x - 7, y - 5), (x - 8, y + 6), 1)
    _fold_lines(screen, color, [((x - 3, y), (x - 4, y + 7)),
                                ((x + 3, y), (x + 4, y + 6)),
                                ((x, y + 1), (x, y + 4))])
    pygame.draw.polygon(
        screen,
        COLOR_OUTLINE,
        [
            (x, y - 11), (x + 7, y - 5), (x + 8, y + 5), (x + 5, y + 2),
            (x + 3, y + 9), (x, y + 4), (x - 3, y + 10), (x - 5, y + 3),
            (x - 8, y + 6), (x - 7, y - 5),
        ],
        1,
    )
    # Hollow hooded face with a frost-rimmed hood edge.
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 5), 4)
    frost = status_color(palette, "frozen", COLOR_FROZEN)
    pygame.draw.arc(screen, frost, (x - 4, y - 9, 8, 8), 0.6, 2.6, 1)
    pygame.draw.circle(screen, frost, (x - 2, y - 6), 1)
    pygame.draw.circle(screen, frost, (x + 2, y - 6), 1)
    # Ice-shard crown: three faceted spikes, the frozen tell.
    for dx, height in ((-5, 5), (0, 8), (5, 5)):
        shard = [(x + dx - 2, y - 9), (x + dx, y - 9 - height), (x + dx + 2, y - 9)]
        pygame.draw.polygon(screen, frost, shard)
        pygame.draw.polygon(
            screen, _lit(frost, 1.25),
            [(x + dx - 2, y - 9), (x + dx, y - 9 - height), (x + dx, y - 9)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, shard, 1)
    _glint(screen, (x, y - 16))
    # Snowflake orb in hand: the ranged freeze tell, mirroring the
    # ember imp's flame but with crossed spokes.
    cx, cy = x + 10, y + 5
    for dx, dy in ((0, 4), (0, -4), (4, 0), (-4, 0),
                   (3, 3), (-3, -3), (3, -3), (-3, 3)):
        pygame.draw.line(screen, frost, (cx, cy), (cx + dx, cy + dy), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (cx, cy), 1)
    _glint(screen, (cx + 3, cy - 3))


def _draw_viper_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # Coiled snake: two stacked body loops with a raised head, unlike
    # the slime's dome or any robed humanoid. The forked tongue and
    # venom drop are the poison tell; the V glyph covers shapes mode.
    pygame.draw.ellipse(screen, dim(color, 2), (x - 11, y + 2, 22, 9))
    pygame.draw.ellipse(screen, color, (x - 11, y + 2, 22, 9), 2)
    pygame.draw.ellipse(screen, color, (x - 8, y - 3, 16, 9))
    # Scale shading: lit arcs along both coils, diamond markings
    # down the back, pale belly edge on the lower loop.
    pygame.draw.arc(screen, _lit(color, 1.55), (x - 8, y - 3, 16, 9), 0.6, 2.6, 2)
    pygame.draw.arc(screen, _lit(color, 1.4), (x - 11, y + 2, 22, 9), 0.8, 2.4, 1)
    for dx in (-5, 0, 5):
        pygame.draw.polygon(
            screen, _dark(color, 0.55),
            [(x + dx, y - 2), (x + dx + 2, y), (x + dx, y + 2), (x + dx - 2, y)],
        )
    pygame.draw.arc(screen, _lit(color, 1.35), (x - 11, y + 2, 22, 9), 3.6, 5.8, 1)
    pygame.draw.ellipse(screen, COLOR_OUTLINE, (x - 8, y - 3, 16, 9), 1)
    # Raised neck and triangular head, lit along the top.
    pygame.draw.polygon(
        screen, color, [(x + 2, y - 2), (x + 7, y - 11), (x + 10, y - 1)]
    )
    pygame.draw.line(screen, _lit(color, 1.5), (x + 3, y - 3), (x + 7, y - 11), 1)
    head = [(x + 3, y - 10), (x + 13, y - 8), (x + 5, y - 5)]
    pygame.draw.polygon(screen, color, head)
    pygame.draw.line(screen, _lit(color, 1.55), (x + 3, y - 10), (x + 13, y - 8), 1)
    pygame.draw.polygon(screen, COLOR_OUTLINE, head, 1)
    # Slit eye with a glint, and a white fang under the jaw.
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 7, y - 8), 1)
    pygame.draw.circle(screen, COLOR_GLINT, (x + 6, y - 9), 1)
    pygame.draw.polygon(
        screen, COLOR_GLINT, [(x + 10, y - 6), (x + 12, y - 6), (x + 11, y - 3)]
    )
    # Forked tongue flicking from the head.
    tongue = (240, 110, 30) if palette != PALETTE_DEFAULT else (235, 70, 90)
    pygame.draw.line(screen, tongue, (x + 12, y - 8), (x + 15, y - 8), 1)
    pygame.draw.line(screen, tongue, (x + 15, y - 8), (x + 17, y - 10), 1)
    pygame.draw.line(screen, tongue, (x + 15, y - 8), (x + 17, y - 6), 1)
    # Venom drop below the fang.
    poison = status_color(palette, "poison", COLOR_POISON)
    pygame.draw.polygon(
        screen, poison, [(x + 10, y - 4), (x + 12, y - 1), (x + 8, y - 1)]
    )
    # Coil banding, so the loops read as a snake at tile size.
    for offset in (-6, 0, 6):
        pygame.draw.line(
            screen, COLOR_OUTLINE, (x + offset, y + 3), (x + offset, y + 9), 1
        )



def _draw_splitter_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # Two fused lobes with a dark seam down the middle: the split
    # tell. Unlike the slime's single dome, each lobe has its own
    # eye. Generation-1 children draw as one small lobe.
    if getattr(fighter, "split_generation", 0):
        pygame.draw.ellipse(screen, color, (x - 7, y - 4, 14, 14))
        pygame.draw.arc(screen, _lit(color, 1.5), (x - 7, y - 4, 14, 14),
                        0.6, 2.6, 2)
        pygame.draw.ellipse(screen, COLOR_OUTLINE, (x - 7, y - 4, 14, 14), 1)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 1), 2)
        pygame.draw.circle(screen, COLOR_GLINT, (x - 1, y), 1)
        return
    for side in (-1, 1):
        lobe = (x + side * 6 - 7, y - 7, 14, 17)
        pygame.draw.ellipse(screen, color if side < 0 else _dark(color, 0.8),
                            lobe)
        pygame.draw.arc(screen, _lit(color, 1.5), lobe, 0.6, 2.6, 2)
        pygame.draw.ellipse(screen, COLOR_OUTLINE, lobe, 1)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x + side * 6, y - 1), 2)
        pygame.draw.circle(screen, COLOR_GLINT, (x + side * 6 - 1, y - 2), 1)
    # Jagged seam where it will tear apart, plus drip feet.
    pygame.draw.lines(
        screen, COLOR_OUTLINE, False,
        [(x, y - 8), (x - 2, y - 3), (x + 2, y + 2), (x, y + 9)], 2,
    )
    for dx in (-9, -3, 3, 9):
        pygame.draw.circle(screen, _dark(color, 0.7), (x + dx, y + 10), 2)


def _draw_bulwark_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # Armored shoulders and a plumed helm behind a tower shield that
    # fills the tile front: the shield pool made visible. A spent
    # shield draws as a cracked stub, so its state reads at a glance.
    for side in (-1, 1):
        pygame.draw.circle(screen, _dark(color, 0.75),
                           (x + side * 9, y - 4), 4)
        pygame.draw.circle(screen, COLOR_OUTLINE,
                           (x + side * 9, y - 4), 4, 1)
    pygame.draw.rect(screen, color, (x - 5, y - 13, 10, 9))
    pygame.draw.rect(screen, _lit(color, 1.4), (x - 5, y - 13, 10, 2))
    pygame.draw.rect(screen, COLOR_OUTLINE, (x - 5, y - 13, 10, 9), 1)
    pygame.draw.line(screen, COLOR_OUTLINE, (x - 3, y - 8), (x + 3, y - 8), 2)
    plume = status_color(palette, "stun", COLOR_STUN)
    pygame.draw.polygon(screen, plume,
                        [(x - 2, y - 13), (x + 3, y - 17), (x + 5, y - 12)])
    shield_hp = getattr(fighter, "shield_hp", 0)
    if shield_hp > 0:
        shield = [(x - 9, y - 3), (x + 9, y - 3), (x + 9, y + 6),
                  (x, y + 12), (x - 9, y + 6)]
        pygame.draw.polygon(screen, _dark(color, 0.9), shield)
        pygame.draw.polygon(
            screen, _lit(color, 1.25),
            [(x - 9, y - 3), (x, y - 3), (x, y + 12), (x - 9, y + 6)],
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, shield, 1)
        pygame.draw.circle(screen, plume, (x, y + 3), 3)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x, y + 3), 3, 1)
        _glint(screen, (x - 5, y - 1))
        if shield_hp <= max(1, getattr(fighter, "shield_max", 1) // 3):
            pygame.draw.lines(
                screen, COLOR_OUTLINE, False,
                [(x + 4, y - 2), (x + 2, y + 2), (x + 5, y + 6)], 1,
            )
    else:
        stub = [(x - 8, y + 2), (x - 2, y - 1), (x + 3, y + 4),
                (x + 8, y + 1), (x + 6, y + 10), (x - 6, y + 10)]
        pygame.draw.polygon(screen, _dark(color, 0.6), stub)
        pygame.draw.polygon(screen, COLOR_OUTLINE, stub, 1)
        pygame.draw.lines(
            screen, COLOR_OUTLINE, False,
            [(x, y), (x - 2, y + 5), (x + 2, y + 9)], 1,
        )


def _draw_rift_caller_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # Narrow tall robe and a pointed hood, with a floating rift
    # diamond and orbiting shards beside it: the summon tell,
    # distinct from the cultist's staff and the wraith's tatters.
    robe = [(x - 3, y - 6), (x + 4, y - 6), (x + 7, y + 11), (x - 7, y + 11)]
    pygame.draw.polygon(screen, dim(color, 2), robe)
    pygame.draw.line(screen, _lit(dim(color, 2), 1.6),
                     (x - 3, y - 6), (x - 7, y + 11), 2)
    _fold_lines(screen, dim(color, 2),
                [((x, y), (x - 2, y + 10)), ((x + 3, y), (x + 4, y + 10))])
    pygame.draw.polygon(screen, COLOR_OUTLINE, robe, 1)
    hood = [(x, y - 16), (x + 5, y - 6), (x - 5, y - 6)]
    pygame.draw.polygon(screen, color, hood)
    pygame.draw.polygon(screen, _dark(color, 0.65),
                        [(x, y - 16), (x + 5, y - 6), (x, y - 6)])
    pygame.draw.polygon(screen, COLOR_OUTLINE, hood, 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 8), 3)
    pygame.draw.circle(screen, _lit(color, 1.6), (x - 1, y - 8), 1)
    pygame.draw.circle(screen, _lit(color, 1.6), (x + 2, y - 8), 1)
    # Rift portal: bright diamond core in a dark ring, shards around.
    cx, cy = x + 10, y - 2
    pygame.draw.circle(screen, COLOR_OUTLINE, (cx, cy), 6, 2)
    rift = [(cx, cy - 5), (cx + 3, cy), (cx, cy + 5), (cx - 3, cy)]
    pygame.draw.polygon(screen, _lit(color, 1.5), rift)
    pygame.draw.polygon(screen, COLOR_GLINT,
                        [(cx, cy - 2), (cx + 1, cy), (cx, cy + 2),
                         (cx - 1, cy)])
    for dx, dy in ((-7, -6), (6, -7), (7, 5), (-6, 6)):
        pygame.draw.polygon(
            screen, color,
            [(cx + dx, cy + dy - 2), (cx + dx + 2, cy + dy + 1),
             (cx + dx - 2, cy + dy + 1)],
        )
    _glint(screen, (cx - 3, cy - 6))

def _draw_beetle_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # Domed shell with a center seam, six legs, and thorn spikes
    # along the back: a sturdy beetle, unlike the slime's soft dome
    # or the golem's blocky torso. Thorns are visual flavor only.
    for side in (-1, 1):
        for dy in (-2, 3, 8):
            pygame.draw.line(
                screen, COLOR_OUTLINE,
                (x + side * 8, y + dy), (x + side * 12, y + dy + 3), 2,
            )
    pygame.draw.ellipse(screen, color, (x - 10, y - 8, 20, 18))
    pygame.draw.ellipse(screen, COLOR_OUTLINE, (x - 10, y - 8, 20, 18), 1)
    # Pale shell glint: one more shade so the dome reads as rounded
    # chitin, not a flat disc.
    glint = tuple(min(255, channel + 60) for channel in color)
    pygame.draw.ellipse(screen, glint, (x - 6, y - 6, 7, 5))
    pygame.draw.line(screen, COLOR_OUTLINE, (x, y - 8), (x, y + 10), 1)
    pygame.draw.arc(
        screen, dim(color, 2), (x - 10, y - 8, 20, 18), 3.4, 6.0, 2
    )
    thorn = (240, 220, 170) if palette != PALETTE_DEFAULT else (230, 210, 150)
    for dx, height in ((-6, 5), (0, 7), (6, 5)):
        pygame.draw.polygon(
            screen, thorn,
            [(x + dx - 2, y - 6), (x + dx, y - 6 - height), (x + dx + 2, y - 6)],
        )
        pygame.draw.polygon(
            screen, COLOR_OUTLINE,
            [(x + dx - 2, y - 6), (x + dx, y - 6 - height), (x + dx + 2, y - 6)],
            1,
        )
    # Head with mandibles at the front (bottom).
    pygame.draw.circle(screen, dim(color, 2), (x, y + 9), 4)
    for side in (-1, 1):
        pygame.draw.line(
            screen, COLOR_OUTLINE,
            (x + side * 3, y + 11), (x + side * 6, y + 14), 2,
        )
    pygame.draw.circle(screen, COLOR_OUTLINE, (x - 2, y + 8), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 2, y + 8), 1)

def _draw_sovereign_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # Tall tattered mantle, narrower than the warden's broad robe:
    # the final boss reads as a crowned absence, not a brute.
    mantle = [
        (x, y - 7), (x + 8, y + 4), (x + 10, y + 11), (x + 4, y + 8),
        (x, y + 11), (x - 4, y + 8), (x - 10, y + 11), (x - 8, y + 4),
    ]
    pygame.draw.polygon(screen, dim(color, 2), mantle)
    pygame.draw.polygon(
        screen, _dark(dim(color, 2), 0.55),
        [(x + 2, y - 4), (x + 8, y + 4), (x + 10, y + 11), (x + 1, y + 11)],
    )
    pygame.draw.line(
        screen, _lit(dim(color, 2), 1.6), (x, y - 7), (x - 8, y + 4), 2
    )
    _fold_lines(screen, dim(color, 2), [((x - 3, y + 1), (x - 5, y + 9)),
                                        ((x + 3, y + 1), (x + 5, y + 9))])
    pygame.draw.polygon(screen, COLOR_OUTLINE, mantle, 1)
    # Hollow face under a three-point crown (no horns, unlike both
    # cycle bosses); the crown is the final-boss tell.
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 7), 4)
    pygame.draw.circle(screen, color, (x - 2, y - 7), 1)
    pygame.draw.circle(screen, color, (x + 2, y - 7), 1)
    gold = status_color(palette, "stun", COLOR_STUN)
    crown = [
        (x - 6, y - 10), (x - 6, y - 16), (x - 3, y - 12), (x, y - 17),
        (x + 3, y - 12), (x + 6, y - 16), (x + 6, y - 10),
    ]
    pygame.draw.polygon(screen, gold, crown)
    pygame.draw.polygon(screen, _dark(gold, 0.65),
                        [(x, y - 17), (x + 3, y - 12), (x + 6, y - 16),
                         (x + 6, y - 10), (x, y - 10)])
    pygame.draw.polygon(screen, COLOR_OUTLINE, crown, 1)
    pygame.draw.circle(screen, color, (x, y - 12), 1)
    # Void diamond at the chest: dark core, pale rim, glint.
    diamond = [(x, y - 1), (x + 4, y + 4), (x, y + 9), (x - 4, y + 4)]
    pygame.draw.polygon(screen, COLOR_OUTLINE, diamond)
    pygame.draw.polygon(screen, color, diamond, 1)
    pygame.draw.circle(screen, _lit(color, 1.4), (x, y + 4), 1)
    _glint(screen, (x + 3, y))



def _draw_herald_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # The Gloom Herald: a broad hooded bell-ringer. The robe is
    # wider and squarer than the cultist's, the hood swallows the
    # face entirely, and the raised brass bell is a silhouette no
    # other sprite carries.
    robe = [(x, y - 7), (x + 11, y + 12), (x - 11, y + 12)]
    pygame.draw.polygon(screen, _dark(color, 0.62), robe)
    pygame.draw.polygon(
        screen, _dark(_dark(color, 0.62), 0.6),
        [(x + 3, y - 4), (x + 11, y + 12), (x + 1, y + 12)],
    )
    pygame.draw.line(
        screen, _lit(_dark(color, 0.62), 1.6), (x, y - 7), (x - 11, y + 12), 2
    )
    _fold_lines(screen, _dark(color, 0.62), [((x - 5, y + 2), (x - 6, y + 10)),
                                             ((x + 5, y + 2), (x + 6, y + 10))])
    pygame.draw.polygon(screen, COLOR_OUTLINE, robe, 1)
    # Gloom wisps curling off the hem: three dim smoke curls.
    for dx in (-7, 0, 7):
        pygame.draw.circle(screen, _dark(color, 0.45), (x + dx, y + 13), 2)
        pygame.draw.circle(screen, COLOR_OUTLINE, (x + dx, y + 13), 2, 1)
    # Hood: a deep cowl with a black face void and two pale eyes —
    # the face is read by the void, never by color alone.
    hood = [(x, y - 14), (x + 7, y - 6), (x + 5, y + 1), (x - 5, y + 1),
            (x - 7, y - 6)]
    pygame.draw.polygon(screen, _dark(color, 0.8), hood)
    pygame.draw.polygon(screen, COLOR_OUTLINE, hood, 1)
    pygame.draw.ellipse(screen, (8, 6, 14), (x - 4, y - 11, 8, 9))
    pygame.draw.ellipse(screen, COLOR_OUTLINE, (x - 4, y - 11, 8, 9), 1)
    for side in (-1, 1):
        pygame.draw.circle(screen, _lit(color, 1.7), (x + side * 2, y - 7), 1)
    # Raised arm and the tolling bell at upper right.
    pygame.draw.line(screen, _dark(color, 0.7), (x + 6, y + 2), (x + 12, y - 6), 3)
    pygame.draw.line(screen, COLOR_OUTLINE, (x + 12, y - 6), (x + 12, y - 9), 2)
    bell = [(x + 9, y - 9), (x + 15, y - 9), (x + 16, y - 3),
            (x + 8, y - 3)]
    brass = (186, 152, 74)
    pygame.draw.polygon(screen, brass, bell)
    pygame.draw.polygon(screen, _dark(brass, 0.65),
                        [(x + 13, y - 9), (x + 15, y - 9), (x + 16, y - 3),
                         (x + 13, y - 3)])
    pygame.draw.polygon(screen, COLOR_OUTLINE, bell, 1)
    pygame.draw.circle(screen, _dark(brass, 0.7), (x + 12, y - 2), 2)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x + 12, y - 2), 2, 1)
    _glint(screen, (x + 10, y - 8))


def _draw_embermancer_sprite(screen, fighter, center, tile, color, palette):
    x, y = center
    # The Embermancer: a slender ember-robed caster, narrower than
    # the tyrant's armor and bare-headed unlike the herald's hood,
    # carrying a tall staff crowned with a brazier flame — the
    # silhouette no other sprite carries.
    robe = [(x, y - 6), (x + 8, y + 12), (x - 8, y + 12)]
    pygame.draw.polygon(screen, _dark(color, 0.7), robe)
    pygame.draw.polygon(
        screen, _dark(_dark(color, 0.7), 0.6),
        [(x + 2, y - 3), (x + 8, y + 12), (x + 1, y + 12)],
    )
    pygame.draw.line(
        screen, _lit(_dark(color, 0.7), 1.6), (x, y - 6), (x - 8, y + 12), 2
    )
    _fold_lines(screen, _dark(color, 0.7), [((x - 4, y + 3), (x - 5, y + 10)),
                                            ((x + 4, y + 3), (x + 5, y + 10))])
    pygame.draw.polygon(screen, COLOR_OUTLINE, robe, 1)
    # Kindled hem: three ember sparks rising off the robe's edge.
    for dx in (-6, 0, 6):
        pygame.draw.circle(screen, _lit(color, 1.5), (x + dx, y + 13), 1)
    # Bare head with a circlet of embers: the face is pale and lit,
    # read by the circlet and staff, never by color alone.
    pygame.draw.circle(screen, _lit(color, 1.25), (x, y - 9), 4)
    _rim_arc(screen, (x - 4, y - 13, 8, 8), _lit(color, 1.25), 1)
    pygame.draw.circle(screen, COLOR_OUTLINE, (x, y - 9), 4, 1)
    for dx in (-3, 0, 3):
        pygame.draw.circle(screen, _lit(color, 1.8), (x + dx, y - 13), 1)
    for side in (-1, 1):
        pygame.draw.circle(screen, (30, 16, 8), (x + side * 2, y - 9), 1)
    # Raised arm and the tall brazier staff at upper right.
    pygame.draw.line(screen, _dark(color, 0.75), (x + 4, y + 1), (x + 11, y - 5), 3)
    pygame.draw.line(screen, (74, 52, 30), (x + 12, y + 12), (x + 12, y - 10), 2)
    pygame.draw.line(screen, COLOR_OUTLINE, (x + 12, y - 10), (x + 12, y - 12), 2)
    # Brazier cup and its flame: a dark cup, a bright teardrop.
    cup = [(x + 9, y - 12), (x + 15, y - 12), (x + 14, y - 8),
           (x + 10, y - 8)]
    pygame.draw.polygon(screen, (58, 40, 24), cup)
    pygame.draw.polygon(screen, COLOR_OUTLINE, cup, 1)
    flame = [(x + 12, y - 20), (x + 15, y - 13), (x + 12, y - 11),
             (x + 9, y - 13)]
    pygame.draw.polygon(screen, _lit(color, 1.6), flame)
    pygame.draw.polygon(screen, COLOR_OUTLINE, flame, 1)
    pygame.draw.circle(screen, (255, 240, 200), (x + 12, y - 13), 1)
    _glint(screen, (x + 13, y - 17))


_FIGHTER_SPRITES = {
    "cave_bat": _draw_bat_sprite,
    "goblin_skirmisher": _draw_goblin_sprite,
    "slime": _draw_slime_sprite,
    "skeleton_archer": _draw_archer_sprite,
    "cultist": _draw_cultist_sprite,
    "ember_imp": _draw_imp_sprite,
    "frost_wraith": _draw_wraith_sprite,
    "obsidian_golem": _draw_golem_sprite,
    "venom_viper": _draw_viper_sprite,
    "thornback_beetle": _draw_beetle_sprite,
    "aether_warden": _draw_warden_sprite,
    "pyre_tyrant": _draw_tyrant_sprite,
    "murk_splitter": _draw_splitter_sprite,
    "bulwark_knight": _draw_bulwark_sprite,
    "rift_caller": _draw_rift_caller_sprite,
    "frost_revenant": _draw_revenant_sprite,
    "gloom_herald": _draw_herald_sprite,
    "embermancer": _draw_embermancer_sprite,

    "mimic": _draw_mimic_sprite,

    "null_sovereign": _draw_sovereign_sprite,

}


def draw_status_pips(
    screen: pygame.Surface, fighter: Fighter, center,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Remaining-duration pip rows under a fighter, one per status.

    Filled squares with a dark outline (shape first, palette color
    second), capped by ``pip_layout`` with a ``+`` overflow tell.
    Rows stack upward from the tile's bottom edge in the same fixed
    order as the glyph markers, so board, HUD, and inspect agree.
    """
    x, y = center
    rows = []
    for key, default in (
        ("poison", COLOR_POISON),
        ("regeneration", COLOR_REGENERATION),
        ("frozen", COLOR_FROZEN),
        ("stun", COLOR_STUN),
    ):
        status = get_status(fighter, key)
        if status is not None:
            rows.append(
                (status, status_color(palette, key, default))
            )
    for row, (status, color) in enumerate(rows):
        filled, overflow = pip_layout(status.turns_remaining)
        if not filled:
            continue
        width = filled * 3 - 1 + (4 if overflow else 0)
        left = x - width // 2
        top = y + 9 - row * 4
        for index in range(filled):
            # Dark backing slightly larger than the pip so the row
            # reads over bright floor and sprite alike.
            px = left + index * 3
            pygame.draw.rect(screen, COLOR_OUTLINE, (px - 1, top - 1, 4, 4))
            pygame.draw.rect(screen, color, (px, top, 2, 2))
        if overflow:
            px = left + filled * 3 + 1
            pygame.draw.line(
                screen, COLOR_OUTLINE, (px, top - 1), (px, top + 3), 3
            )
            pygame.draw.line(
                screen, COLOR_OUTLINE,
                (px - 2, top + 1), (px + 2, top + 1), 3,
            )
            pygame.draw.line(screen, color, (px, top), (px, top + 2), 1)
            pygame.draw.line(
                screen, color, (px - 1, top + 1), (px + 1, top + 1), 1
            )


def draw_status_markers(
    screen: pygame.Surface, fighter: Fighter, center, palette: str = PALETTE_DEFAULT
) -> None:
    """Poison/regen/frozen/stun markers: rings plus glyphs, both modes."""
    x, y = center
    if get_status(fighter, "poison") is not None:
        color = status_color(palette, "poison", COLOR_POISON)
        pygame.draw.circle(screen, color, center, 11, 2)
        pygame.draw.polygon(
            screen, color, [(x - 10, y - 8), (x - 7, y - 13), (x - 4, y - 8)]
        )
    if get_status(fighter, "regeneration") is not None:
        color = status_color(palette, "regeneration", COLOR_REGENERATION)
        pygame.draw.circle(screen, color, center, 8, 2)
        pygame.draw.line(screen, color, (x + 6, y - 12), (x + 12, y - 12), 2)
        pygame.draw.line(screen, color, (x + 9, y - 15), (x + 9, y - 9), 2)
    if get_status(fighter, "frozen") is not None:
        color = status_color(palette, "frozen", COLOR_FROZEN)
        pygame.draw.circle(screen, color, center, 11, 2)
        # Snowflake overhead: crossed spokes, distinct from stun's zigzag.
        cx, cy = x, y - 15
        for dx, dy in ((0, 5), (0, -5), (5, 0), (-5, 0),
                       (4, 4), (-4, -4), (4, -4), (-4, 4)):
            pygame.draw.line(screen, color, (cx, cy), (cx + dx, cy + dy), 2)
    if get_status(fighter, "stun") is not None:
        color = status_color(palette, "stun", COLOR_STUN)
        pygame.draw.circle(screen, color, center, 11, 2)
        points = [(x - 7, y - 13), (x - 2, y - 18), (x + 1, y - 13), (x + 6, y - 18)]
        pygame.draw.lines(screen, color, False, points, 2)
    draw_status_pips(screen, fighter, center, palette)


def draw_elite_marker(
    screen: pygame.Surface, center, palette: str = PALETTE_DEFAULT
) -> None:
    """Elite tell in both modes/palettes: a ring plus a star overhead.

    Shape first (star + double ring), color second, so an elite reads
    as elite even in grayscale; the ``Elite`` name prefix covers text.
    """
    x, y = center
    color = semantic_color(palette, "elite")
    pygame.draw.circle(screen, color, center, 11, 2)
    star = [
        (x, y - 20), (x + 2, y - 15), (x + 7, y - 15), (x + 3, y - 12),
        (x + 5, y - 7), (x, y - 10), (x - 5, y - 7), (x - 3, y - 12),
        (x - 7, y - 15), (x - 2, y - 15),
    ]
    pygame.draw.polygon(screen, color, star)
    pygame.draw.polygon(screen, COLOR_OUTLINE, star, 1)


def draw_bounty_marker(
    screen: pygame.Surface, center, palette: str = PALETTE_DEFAULT
) -> None:
    """Bounty tell in both modes/palettes: a crosshair on the target.

    Drawn outside the elite ring: a broken circle with four
    inward ticks, so the marked elite reads as hunted even in
    grayscale — the elite star says *elite*, the crosshair says
    *this one*. The quest text carries the name.
    """
    x, y = center
    color = semantic_color(palette, "bounty")
    pygame.draw.circle(screen, color, center, 15, 2)
    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
        pygame.draw.line(
            screen,
            color,
            (x + dx * 19, y + dy * 19),
            (x + dx * 13, y + dy * 13),
            3,
        )


def draw_champion_marker(
    screen: pygame.Surface, center, palette: str = PALETTE_DEFAULT
) -> None:
    """Champion tell in both modes/palettes: double ring + crown.

    Shape first (crown overhead, geometry in
    ``core.endgame.crown_marker_shapes``), color second, so a
    champion reads as a champion — and never as a star-marked
    elite — even in grayscale; the ``Champion`` name prefix covers
    text.
    """
    x, y = center
    color = semantic_color(palette, "elite")
    pygame.draw.circle(screen, color, center, 11, 2)
    pygame.draw.circle(screen, COLOR_OUTLINE, center, 9, 1)
    for kind, points in crown_marker_shapes(x, y - 15, 6):
        if kind == "polygon":
            pygame.draw.polygon(screen, color, points)
            pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)
        elif kind == "circle":
            pygame.draw.circle(
                screen, color, (points[0], points[1]), points[2]
            )
            pygame.draw.circle(
                screen, COLOR_OUTLINE, (points[0], points[1]),
                points[2], 1,
            )


def draw_affix_marker(
    screen: pygame.Surface,
    fighter: Fighter,
    center,
    palette: str = PALETTE_DEFAULT,
) -> None:
    """Elite affix badge on the ring's right side, both modes.

    One silhouette per affix (droplet / spikes / chevrons / shield /
    burst / barbs / cross, geometry in ``core.elites.affix_marker_shapes``) in the
    elite palette color with a dark outline, so the affix reads by
    shape in grayscale and the colorblind palette; the name prefix
    and inspect line carry it in text. Drawn last among the fighter
    markers so status rings never cover it.
    """
    if not fighter.elite_affix:
        return
    x, y = center
    badge_center = (x + 10, y + 3)
    color = semantic_color(palette, "elite")
    # Dark backing disc: the badge reads over sprite, ring, and
    # bright floor alike.
    pygame.draw.circle(screen, COLOR_OUTLINE, badge_center, 7)
    for kind, points in affix_marker_shapes(
        fighter.affix_marker, badge_center[0], badge_center[1], 5
    ):
        if kind == "polygon":
            pygame.draw.polygon(screen, color, points)
        elif kind == "lines":
            pygame.draw.lines(screen, color, False, points, 2)
        elif kind == "circle":
            pygame.draw.circle(
                screen, color, (points[0], points[1]), points[2]
            )


def draw_fighter(
    screen: pygame.Surface,
    fighter: Fighter,
    font: pygame.font.Font,
    *,
    tile: int,
    mode: str,
    is_hero: bool = False,
    palette: str = PALETTE_DEFAULT,
    offset: tuple[int, int] = (0, 0),
    flash: float = 0.0,
    shadow_offset: tuple[int, int] = (0, 0),
    alpha: int = 255,
    scale: float = 1.0,
    scale_y: float | None = None,
    walk=None,
    ground_shadow: bool = True,
    hero_class: str = "wanderer",
) -> None:
    """Draw one fighter (sprite or shapes circle + glyph).

    ``hero_class`` only affects the hero: class silhouette/cloak/
    emblem/weapon in sprites mode, shape badge beside ``H`` in
    shapes mode (see ``core/class_sprites.py``).

    ``alpha``/``scale`` exist for the spawn-in reveal
    (``core/spawn_animation.py``) and boss-intro pulse: a
    materializing enemy fades and grows into its tile in both
    renderers, markers included, while its ground shadow
    fades/scales with it. ``walk`` is a
    ``core.sprite_animation.WalkPose`` while gliding: ground
    marks (feet/wings/puddle/trail/hover ring) draw under the
    body, the body leans/sways/bobs with the gait, and ooze
    squash rides ``scale``/``scale_y``. At the defaults (full
    opacity, full size, no pose — every settled fighter) the
    body draws straight to ``screen`` exactly as before.
    ``ground_shadow=False`` skips the classic fixed drop shadow
    because the caller already drew a dynamic one
    (core/entity_shadows.py) under this fighter.
    """
    alpha = max(0, min(255, alpha))
    scale = max(0.1, min(2.0, scale))
    scale_y = scale if scale_y is None else max(0.1, min(2.0, scale_y))
    if alpha <= 0:
        return
    if ground_shadow:
        draw_shadow(
            screen, fighter.position, tile=tile, mode=mode,
            scale=(1.15 if fighter.is_boss else 1.0) * scale,
            offset=shadow_offset, alpha=round(110 * alpha / 255),
        )
    base_center = _center(fighter.position, tile)
    center = (base_center[0] + offset[0], base_center[1] + offset[1])
    if walk is not None:
        color = fighter_color(
            palette, key=fighter.key, default_color=fighter.color,
            is_hero=is_hero)
        draw_walk_marks(
            screen, center, walk, color, tile=tile, mode=mode)
        sway = (-walk.direction[1] * walk.sway_px,
                walk.direction[0] * walk.sway_px)
        center = (
            center[0] + walk.lean_px[0] + sway[0],
            center[1] + walk.lean_px[1] + sway[1] + walk.body_y_px,
        )
    if alpha >= 255 and scale == 1.0 and scale_y == 1.0:
        _draw_fighter_body(
            screen, fighter, font, center, tile=tile, mode=mode,
            is_hero=is_hero, palette=palette, flash=flash,
            hero_class=hero_class,
        )
        return
    # Materializing: render the whole body (sprite/shapes, flash,
    # elite/status markers) offscreen, then scale/fade it as one
    # piece around its centre. The canvas is 3 tiles so overhead
    # markers (elite star, status glyphs) are never clipped.
    span = tile * 3
    body = pygame.Surface((span, span), pygame.SRCALPHA)
    _draw_fighter_body(
        body, fighter, font, (span // 2, span // 2), tile=tile,
        mode=mode, is_hero=is_hero, palette=palette, flash=flash,
        hero_class=hero_class,
    )
    if scale != 1.0 or scale_y != 1.0:
        body = pygame.transform.smoothscale(
            body,
            (max(1, round(span * scale)),
             max(1, round(span * scale_y))))
    if alpha < 255:
        body.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
    screen.blit(
        body,
        (center[0] - body.get_width() // 2,
         center[1] - body.get_height() // 2),
    )


def _draw_fighter_body(
    screen: pygame.Surface,
    fighter: Fighter,
    font: pygame.font.Font,
    center,
    *,
    tile: int,
    mode: str,
    is_hero: bool = False,
    palette: str = PALETTE_DEFAULT,
    flash: float = 0.0,
    hero_class: str = "wanderer",
) -> None:
    """Fighter body + flash + markers at ``center`` (no shadow)."""
    color = fighter_color(
        palette, key=fighter.key, default_color=fighter.color, is_hero=is_hero
    )
    drawn = False
    if mode == RENDERER_SPRITES:
        try:
            if is_hero:
                _draw_hero_sprite(
                    screen, fighter, center, tile, color, palette,
                    hero_class=hero_class,
                )
            elif fighter.key in _FIGHTER_SPRITES:
                _FIGHTER_SPRITES[fighter.key](
                    screen, fighter, center, tile, color, palette
                )
            else:
                _draw_unknown_glyph(screen, center, color)
            drawn = True
        except Exception:  # noqa: BLE001 - fall back to shapes below
            drawn = False
    if not drawn:
        pygame.draw.circle(screen, color, center, tile // 2 - 2)
        # Species initial, not the affix/"Elite" prefixes: the star
        # and badge markers and the name carry those, the letter
        # keeps species readable.
        base_name = fighter.name
        if (fighter.is_elite or fighter.is_champion) and " " in base_name:
            words = base_name.split(" ")
            drop = 2 if fighter.elite_affix else 1
            if len(words) > drop:
                base_name = " ".join(words[drop:])
        glyph_text = "H" if is_hero else (base_name[:1].upper() or "?")
        glyph = font.render(glyph_text, True, COLOR_OUTLINE)
        screen.blit(
            glyph,
            (center[0] - glyph.get_width() // 2,
             center[1] - glyph.get_height() // 2),
        )
        if is_hero:
            profile = hero_sprite_profile(hero_class)
            _draw_class_badge(
                screen, profile,
                hero_sprite_colors(profile.key, palette), center, color,
            )
    if flash > 0:
        # Hit flash in both renderers and both palettes: a bright
        # wash plus a pale ring with a dark edge, so the cue is a
        # shape change, never color alone — and the floating number
        # and log carry the actual damage value.
        strength = max(0.0, min(1.0, flash))
        wash = pygame.Surface((tile, tile), pygame.SRCALPHA)
        pygame.draw.circle(
            wash, (255, 240, 220, round(170 * strength)),
            (tile // 2, tile // 2), tile // 2 - 1,
        )
        pygame.draw.circle(
            wash, (*COLOR_OUTLINE, round(220 * strength)),
            (tile // 2, tile // 2), tile // 2 - 1, 3,
        )
        pygame.draw.circle(
            wash, (255, 252, 240, round(255 * strength)),
            (tile // 2, tile // 2), tile // 2 - 2, 2,
        )
        screen.blit(wash, (center[0] - tile // 2, center[1] - tile // 2))
    if fighter.is_elite:
        draw_elite_marker(screen, center, palette)
    if fighter.is_champion:
        draw_champion_marker(screen, center, palette)
    draw_status_markers(screen, fighter, center, palette)
    if fighter.is_elite:
        draw_affix_marker(screen, fighter, center, palette)
    if fighter.is_bounty:
        # Outermost, so the crosshair frames the elite ring, the
        # affix badge, and any status marks.
        draw_bounty_marker(screen, center, palette)


# -- minimap ---------------------------------------------------------------

COLOR_MINIMAP_PANEL = _MINIMAP_PANEL
COLOR_MINIMAP_BORDER = _MINIMAP_BORDER
COLOR_MINIMAP_FLOOR = _MINIMAP_FLOOR
COLOR_MINIMAP_WALL = _MINIMAP_WALL
COLOR_MINIMAP_VISIBLE_FLOOR = _MINIMAP_VISIBLE_FLOOR
COLOR_MINIMAP_VISIBLE_WALL = _MINIMAP_VISIBLE_WALL
COLOR_MINIMAP_HERO = (255, 225, 120)
COLOR_MINIMAP_STAIRS = (255, 255, 255)
COLOR_MINIMAP_BOSS = (255, 90, 240)
COLOR_MINIMAP_TRAP = (255, 150, 60)
COLOR_MINIMAP_TRAP_SPENT = (130, 130, 140)
COLOR_MINIMAP_SHRINE = (95, 235, 170)
COLOR_MINIMAP_SHRINE_SPENT = (130, 130, 140)
COLOR_MINIMAP_WARD_SHRINE = (150, 140, 255)


def minimap_rect(
    grid_width: int,
    grid_height: int,
    screen_width: int,
    hud_top: int,
    *,
    large_text: bool = False,
) -> tuple[int, int, int, int]:
    """Minimap panel rect in the HUD's top-right corner.

    Geometry lives in ``core/minimap.py``; large text grows the
    panel downward (taller label strip), never into the HUD text
    column on the left.
    """
    return panel_rect(
        grid_width,
        grid_height,
        screen_width,
        hud_top,
        large_text=large_text,
    )


def draw_minimap(
    screen: pygame.Surface,
    grid,
    markers: dict,
    font: pygame.font.Font,
    *,
    rect: tuple[int, int, int, int],
    mode: str,
    palette: str = PALETTE_DEFAULT,
    biome=None,
    now_ms: int = 0,
    reduced_motion: bool = False,
    large_text: bool = False,
) -> None:
    """Explored-tile minimap in a framed, biome-tinted panel.

    Only explored tiles are drawn (visible ones brighter);
    unexplored tiles stay panel-dark, and enemies/items are never
    marked — except the boss (hollow star) and the bounty target
    (crosshair), each only while currently visible. Identity is by shape first (``core/minimap.py``):
    hero filled diamond (gently pulsing, steady under reduced
    motion), stairs ``>`` chevron, door square outline (filled
    center while locked), healing shrine up triangle, ward shrine
    down triangle, forge shrine anvil outline (each bright while
    ready, gray/thin once spent),
    boss hollow eight-point star, live revealed trap X, spent
    trap gray dot, seasonal offering pentagon outline (bright
    while ready, gray/thin once claimed), aether font basin
    outline (marked only while unspent — the caller drops a
    spent font, like an opened chest). Marker colors come
    from the palette, so the
    colorblind set keeps hue+brightness distinctness on top of
    the silhouettes. The frame border takes the biome tint (the
    label names the biome too); large text thickens/brightens
    the frame and widens the explored/visible contrast. The
    caller decides marker eligibility (see
    ``Game.minimap_markers``); this function only renders what it
    is given, identically in sprite and shapes modes.
    """
    grid_height = len(grid)
    grid_width = len(grid[0]) if grid_height else 0
    panel = minimap_layout(
        rect, grid_width, grid_height, large_text=large_text
    )
    border, hairline, tick, label_color = frame_colors(
        biome, palette=palette, large_text=large_text
    )
    origin = panel.tile_origin
    explored = markers.get("explored", set())
    visible = markers.get("visible", set())
    # Static base cache (perf pass 2): panel, frame, and explored
    # tiles only change when explored/visible/grid/palette change
    # (i.e. on a move), yet were redrawn tile by tile every frame
    # — ~3.5 ms on a fully explored floor. The label and markers
    # (hero pulse, trap/door/shrine state) draw fresh above the
    # cached base each frame, so pixels are identical.
    base_key = (
        rect, palette, large_text,
        None if biome is None else (
            getattr(biome, "key", biome),
            getattr(biome, "wall_tint", None),
            getattr(biome, "accent", None),
        ),
        grid_fingerprint(grid),
        frozenset(explored), frozenset(visible),
    )
    base = _MINIMAP_BASES.get(base_key)
    if base is None:
        base = pygame.Surface((rect[2], rect[3]))
        dx, dy = -rect[0], -rect[1]
        pygame.draw.rect(
            base,
            (0, 0, 0)
            if normalize_palette(palette) == PALETTE_HIGH_CONTRAST
            else COLOR_MINIMAP_PANEL,
            (0, 0, rect[2], rect[3]),
        )
        pygame.draw.rect(
            base, border, (0, 0, rect[2], rect[3]), panel.frame_width
        )
        inner = panel.inner_rect
        pygame.draw.rect(
            base, hairline,
            (inner[0] + dx, inner[1] + dy, inner[2], inner[3]), 1,
        )
        for start, end in panel.corner_ticks:
            pygame.draw.line(
                base, tick,
                (start[0] + dx, start[1] + dy),
                (end[0] + dx, end[1] + dy), 1,
            )
        # Four tile colors resolved once, not per tile.
        colors = {
            (is_floor, is_visible): tile_color(
                is_floor=is_floor, visible=is_visible,
                large_text=large_text, palette=palette,
            )
            for is_floor in (True, False)
            for is_visible in (True, False)
        }
        for x, y in explored:
            if not (0 <= y < grid_height and 0 <= x < len(grid[y])):
                continue
            base.fill(
                colors[(grid[y][x] == FLOOR, (x, y) in visible)],
                (
                    origin[0] + dx + x * MINIMAP_SCALE,
                    origin[1] + dy + y * MINIMAP_SCALE,
                    MINIMAP_SCALE,
                    MINIMAP_SCALE,
                ),
            )
        if len(_MINIMAP_BASES) >= 64:
            _MINIMAP_BASES.clear()
        _MINIMAP_BASES[base_key] = base
    screen.blit(base, (rect[0], rect[1]))
    label = font.render(minimap_label(biome), True, label_color)
    screen.blit(label, panel.label_pos)

    def marker_center(position):
        return tile_center(origin, position)

    for position, triggered in markers.get("traps", []):
        center = marker_center(position)
        if triggered:
            # Spent trap: a small gray dot — known, but safe now.
            pygame.draw.circle(
                screen,
                semantic_color(palette, "minimap_trap_spent"),
                center,
                1,
            )
        else:
            # Live revealed trap: an X, distinct from every other
            # silhouette by shape and color.
            trap_marker = semantic_color(palette, "minimap_trap")
            points = marker_points("trap", center, 2)
            pygame.draw.line(screen, trap_marker, points[0], points[1], 2)
            pygame.draw.line(screen, trap_marker, points[2], points[3], 2)
    for position, locked in markers.get("doors", []):
        center = marker_center(position)
        door_marker = semantic_color(palette, "minimap_door")
        # Square outline: a door; filled center while still locked.
        pygame.draw.polygon(
            screen, door_marker, marker_points("door", center, 3), 1
        )
        if locked:
            pygame.draw.circle(screen, door_marker, center, 1)
    for position, spent in markers.get("shrines", []):
        center = marker_center(position)
        # Up-triangle outline: a healing shrine. Bright and
        # larger while ready, gray/smaller/thinner once spent.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("shrine", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine"),
                marker_points("shrine", center, 5),
                2,
            )
    for position, spent in markers.get("ward_shrines", []):
        center = marker_center(position)
        # Down-triangle outline: a ward shrine, pointing the other
        # way from the healing triangle so the kinds differ by
        # shape even before their colors do.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("ward_shrine", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_ward_shrine"),
                marker_points("ward_shrine", center, 5),
                2,
            )
    for position, spent in markers.get("forge_shrines", []):
        center = marker_center(position)
        # Anvil outline: a forge shrine. Bright and larger while
        # ready, gray/smaller/thinner once spent — the shrine
        # ready/spent language, in the anvil silhouette.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("forge_shrine", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_forge_shrine"),
                marker_points("forge_shrine", center, 5),
                2,
            )
    chest = markers.get("chest")
    if chest is not None:
        center = marker_center(chest)
        # Filled square with a lid line and clasp dot: a boss chest,
        # filled where the door marker is a hollow outline.
        chest_marker = semantic_color(palette, "minimap_chest")
        pygame.draw.polygon(
            screen, chest_marker, marker_points("chest", center, 3)
        )
        pygame.draw.line(
            screen, COLOR_OUTLINE,
            (center[0] - 3, center[1] - 1), (center[0] + 3, center[1] - 1), 1,
        )
        pygame.draw.circle(screen, COLOR_OUTLINE, center, 1)
    for position in markers.get("features", []):
        center = marker_center(position)
        # Hollow diamond: biome-mechanic terrain, never the hero's
        # filled diamond or a shrine triangle.
        pygame.draw.polygon(
            screen,
            semantic_color(palette, "minimap_feature"),
            marker_points("hero", center, 3),
            1,
        )

    for position, opened in markers.get("secrets", []):
        center = marker_center(position)
        # Hollow diamond: a found secret door (filled while shut,
        # hollow once opened — the hero's diamond stays filled).
        points = marker_points("secret", center, 4)
        if opened:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_secret"),
                points,
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_secret"),
                points,
            )
            pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)


    for position, claimed in markers.get("seasonal", []):
        center = marker_center(position)
        # Pentagon outline: a seasonal offering. Bright and
        # larger while ready, gray/smaller/thinner once claimed.
        if claimed:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_seasonal_spent"),
                marker_points("seasonal", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_seasonal"),
                marker_points("seasonal", center, 5),
                2,
            )
    for position, spent in markers.get("forges", []):
        center = marker_center(position)
        # Hexagon outline: a forge anvil. Bright/larger while ready,
        # gray/smaller once cold — shape first, color second.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("forge", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_forge"),
                marker_points("forge", center, 5),
                2,
            )
    merchant = markers.get("merchant")
    if merchant is not None:
        cx, cy = marker_center(merchant)
        # Gold coin ring: the merchant, distinct from the hero dot
        # (filled) and boss diamond by shape.
        pygame.draw.circle(
            screen, semantic_color(palette, "minimap_merchant"), (cx, cy), 3, 2
        )
        pygame.draw.circle(
            screen, semantic_color(palette, "minimap_merchant"), (cx, cy), 1
        )

    tinker = markers.get("tinker")
    if tinker is not None:
        position, spent = tinker
        center = marker_center(position)
        # Hammer outline: the tinker. Bright and larger while his
        # bench is open, gray/smaller/thinner once he has done his
        # work — the shrine ready/spent language, in the hammer
        # silhouette.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("tinker", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_tinker"),
                marker_points("tinker", center, 5),
                2,
            )

    cartographer = markers.get("cartographer")
    if cartographer is not None:
        position, spent = cartographer
        center = marker_center(position)
        # Compass outline: the cartographer. Bright and larger
        # while his table is open, gray/smaller/thinner once he
        # has charted his floor — the shrine ready/spent language,
        # in the compass-rose silhouette.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("cartographer", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_cartographer"),
                marker_points("cartographer", center, 5),
                2,
            )

    alchemist = markers.get("alchemist")
    if alchemist is not None:
        position, spent = alchemist
        center = marker_center(position)
        # Flask outline: the alchemist. Bright and larger while
        # his bench is open, gray/smaller/thinner once he has
        # brewed his one transmutation — the shrine ready/spent
        # language, in the flask silhouette.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("alchemist", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_alchemist"),
                marker_points("alchemist", center, 5),
                2,
            )

    beastmaster = markers.get("beastmaster")
    if beastmaster is not None:
        position, spent = beastmaster
        center = marker_center(position)
        # Claw slashes: the beastmaster — three segments, drawn
        # pairwise like the trap's X. Bright and larger while
        # her camp is open, gray/smaller/thinner once she has
        # done her one service — the shrine ready/spent
        # language, in the claw silhouette.
        if spent:
            claw_points = marker_points("beastmaster", center, 3)
            claw_color = semantic_color(palette, "minimap_shrine_spent")
            claw_width = 1
        else:
            claw_points = marker_points("beastmaster", center, 5)
            claw_color = semantic_color(palette, "minimap_beastmaster")
            claw_width = 2
        for index in range(0, len(claw_points), 2):
            pygame.draw.line(
                screen, claw_color,
                claw_points[index], claw_points[index + 1], claw_width,
            )

    wishing_well = markers.get("wishing_well")
    if wishing_well is not None:
        position, spent = wishing_well
        center = marker_center(position)
        # Droplet outline: the wishing well. Bright and
        # larger while its water still holds a wish,
        # gray/smaller/thinner once the well is dry — the
        # shrine ready/spent language, in the droplet
        # silhouette.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("wishing_well", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_wishing_well"),
                marker_points("wishing_well", center, 5),
                2,
            )

    for position in markers.get("portals", []):
        center = marker_center(position)
        # Hourglass outline: a portal gate. Portals never spend,
        # so the marker is always the bright full-size form —
        # and both ends of the pair draw identically.
        pygame.draw.polygon(
            screen,
            semantic_color(palette, "minimap_portal"),
            marker_points("portal", center, 5),
            2,
        )

    for position, spent in markers.get("campfires", []):
        center = marker_center(position)
        # Pentagon outline: a campfire. Filled center while ready,
        # gray/thin once spent (embers), like the shrine markers.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("campfire", center, 3),
                1,
            )
        else:
            campfire_marker = semantic_color(palette, "minimap_campfire")
            pygame.draw.polygon(
                screen, campfire_marker,
                marker_points("campfire", center, 5), 2,
            )
            pygame.draw.circle(screen, campfire_marker, center, 1)

    for position, spent in markers.get("god_shrines", []):
        center = marker_center(position)
        # Pentagon outline: a god shrine. Bright/larger while
        # ready, gray/smaller/thinner once spent.
        if spent:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_shrine_spent"),
                marker_points("god_shrine", center, 3),
                1,
            )
        else:
            pygame.draw.polygon(
                screen,
                semantic_color(palette, "minimap_god_shrine"),
                marker_points("god_shrine", center, 5),
                2,
            )

    aether_font = markers.get("aether_font")
    if aether_font is not None:
        center = marker_center(aether_font)
        # Basin outline: an unspent Aether Font. Bright like the
        # other ready one-use features; a spent font never
        # reaches here (the caller unmarks it, like a chest).
        pygame.draw.polygon(
            screen,
            semantic_color(palette, "minimap_aether_font"),
            marker_points("aether_font", center, 5),
            2,
        )

    for position in markers.get("npcs", []):
        # Hollow circle: a friendly wanderer, only ever marked
        # while currently visible (they drift, so memory would lie).
        pygame.draw.circle(
            screen,
            semantic_color(palette, "minimap_npc"),
            marker_center(position),
            3,
            1,
        )
    stairs = markers.get("stairs")
    if stairs is not None:
        center = marker_center(stairs)
        # ">" chevron: stairs read by shape, not color alone. A
        # dark under-stroke keeps the white chevron legible over
        # bright visible-wall tiles in both palettes.
        chevron = marker_points("stairs", center, 4)
        pygame.draw.lines(screen, COLOR_OUTLINE, False, chevron, 4)
        pygame.draw.lines(
            screen,
            semantic_color(palette, "minimap_stairs"),
            False,
            chevron,
            2,
        )
    boss = markers.get("boss")
    if boss is not None:
        center = marker_center(boss)
        # Hollow eight-point star around the boss/boss-room
        # marker — never the hero's filled diamond.
        pygame.draw.polygon(
            screen,
            semantic_color(palette, "minimap_boss"),
            marker_points("boss", center, 6),
            1,
        )
    bounty = markers.get("bounty")
    if bounty is not None:
        center = marker_center(bounty)
        # Crosshair: the bounty target's tile, marked only while
        # the caller can see it (it moves; memory would lie).
        bounty_marker = semantic_color(palette, "minimap_bounty")
        points = marker_points("bounty", center, 5)
        for index in range(0, len(points), 2):
            pygame.draw.line(
                screen, bounty_marker, points[index], points[index + 1], 2
            )
    partner = markers.get("partner")
    if partner is not None:
        # Co-op partner: hollow diamond, distinct from the active
        # hero's filled pulsing diamond by shape, not color alone.
        center = marker_center(partner)
        points = marker_points("hero", center, 4)
        pygame.draw.polygon(
            screen, semantic_color(palette, "minimap_hero"), points, 1
        )
    hero = markers.get("hero")
    if hero is not None:
        center = marker_center(hero)
        # Filled diamond, breathing 3px..4px at 0.625 Hz; reduced
        # motion holds it steady. Same silhouette in both modes.
        radius = hero_marker_radius(
            now_ms, reduced_motion=reduced_motion
        )
        points = marker_points("hero", center, radius)
        pygame.draw.polygon(
            screen, semantic_color(palette, "minimap_hero"), points
        )
        pygame.draw.polygon(screen, COLOR_OUTLINE, points, 1)
