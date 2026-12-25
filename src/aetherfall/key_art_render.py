"""pygame drawing for code-generated key art (icons, logo, capsules).

The art is composed from the game's own sprite tiles: fighters are
drawn once at native 24px tile size through ``sprites.draw_fighter``
and upscaled with nearest-neighbour so the pixel-art silhouettes
stay crisp at capsule size, over a dungeon backdrop built from the
real ``sprites.draw_tile`` tiles. Title treatment mirrors the menu
(layered glow, shadow, rule with a center diamond). Everything is
original geometry; no external art assets.

Sizes/layout come from ``core/key_art.py``; export via
``tools/generate_key_art.py``. Rendering is deterministic: fixed
ember seed, no wall-clock animation, system font only (glyph shapes
may vary slightly by machine, like the README screenshot).
"""

from __future__ import annotations

from pathlib import Path

import pygame

from aetherfall.core.combat import Fighter
from aetherfall.core.key_art import (
    SUBTITLE,
    TITLE,
    AssetSpec,
    asset_specs,
    backdrop_tile_is_wall,
    capsule_layout,
    ember_positions,
    hero_height_for_icon,
    is_small_icon,
)
from aetherfall.core.map_gen import FLOOR, WALL
from aetherfall.core.palette import PALETTE_DEFAULT, semantic_color
from aetherfall.core.visuals import shade
from aetherfall.sprites import RENDERER_SPRITES, draw_fighter, draw_tile

Color = tuple[int, int, int]

_BG = (10, 10, 18)
_GOLD = (255, 210, 60)
_TITLE_FACE = (255, 240, 200)
_AETHER = (230, 80, 220)
_EMBER = (255, 170, 80)
_NATIVE_TILE = 24


def _font(size: int, *, bold: bool = False) -> pygame.font.Font:
    return pygame.font.SysFont(None, max(8, size), bold=bold)


def _fit_font(text: str, max_width: int, start_size: int) -> pygame.font.Font:
    """Largest bold system font (<= start_size) fitting ``max_width``."""
    size = start_size
    while size > 10 and _font(size, bold=True).size(text)[0] > max_width:
        size -= 4
    return _font(size, bold=True)


def _fighter(key: str, name: str, color: Color, *, boss: bool = False) -> Fighter:
    return Fighter(
        name=name,
        hp=40,
        max_hp=40,
        attack=8,
        defense=2,
        speed=1,
        position=(1, 1),
        color=color,
        key=key,
        is_boss=boss,
        armor_bonus=2 if not key else 0,
        weapon_bonus=2 if not key else 0,
    )


def sprite_surface(fighter: Fighter, *, is_hero: bool, height: int) -> pygame.Surface:
    """One fighter sprite, native-rendered then crisply scaled.

    Drawn on a 3-tile transparent canvas through the real sprite
    path, cropped to its non-transparent bounds, and scaled to
    ``height`` px (nearest-neighbour up, smooth down) preserving
    aspect. The ground shadow is part of the sprite read and stays.
    """
    canvas = pygame.Surface((_NATIVE_TILE * 3, _NATIVE_TILE * 3), pygame.SRCALPHA)
    draw_fighter(
        canvas,
        fighter,
        _font(20),
        tile=_NATIVE_TILE,
        mode=RENDERER_SPRITES,
        is_hero=is_hero,
        palette=PALETTE_DEFAULT,
    )
    bounds = canvas.get_bounding_rect(min_alpha=1)
    if bounds.width <= 0 or bounds.height <= 0:  # pragma: no cover
        raise RuntimeError(f"sprite for {fighter.name} drew nothing")
    cropped = canvas.subsurface(bounds).copy()
    width = max(1, round(cropped.get_width() * height / cropped.get_height()))
    if height >= cropped.get_height():
        return pygame.transform.scale(cropped, (width, height))
    return pygame.transform.smoothscale(cropped, (width, height))


def hero_sprite(height: int) -> pygame.Surface:
    return sprite_surface(
        _fighter("", "Hero", semantic_color(PALETTE_DEFAULT, "hero")),
        is_hero=True,
        height=height,
    )


def boss_sprite(height: int) -> pygame.Surface:
    return sprite_surface(
        _fighter(
            "aether_warden",
            "Aether Warden",
            semantic_color(PALETTE_DEFAULT, "boss"),
            boss=True,
        ),
        is_hero=False,
        height=height,
    )


def _backdrop(width: int, height: int) -> pygame.Surface:
    """Dungeon tile silhouette, native tiles upscaled to cover."""
    columns = max(8, round(width / 96))
    rows = max(6, round(height / 96))
    native = pygame.Surface((columns * _NATIVE_TILE, rows * _NATIVE_TILE))
    native.fill(_BG)
    for row in range(rows):
        for column in range(columns):
            wall = backdrop_tile_is_wall(column, row, columns, rows)
            # Torch falloff from canvas center, like in-game lighting.
            dx = (column + 0.5) / columns - 0.5
            dy = (row + 0.5) / rows - 0.5
            brightness = max(0.35, 1.15 - 1.5 * (dx * dx + dy * dy) ** 0.5)
            draw_tile(
                native,
                column,
                row,
                WALL if wall else FLOOR,
                visible=True,
                explored=True,
                tile=_NATIVE_TILE,
                mode=RENDERER_SPRITES,
                palette=PALETTE_DEFAULT,
                brightness=brightness,
                front_face=wall
                and row + 1 < rows
                and not backdrop_tile_is_wall(column, row + 1, columns, rows),
            )
    scaled = pygame.transform.scale(native, (width, height))
    # Darken toward the edges/bottom so title and sprites pop.
    shade_layer = pygame.Surface((width, height), pygame.SRCALPHA)
    steps = 24
    for step in range(steps):
        alpha = round(150 * (step / steps) ** 2)
        y = round(height * step / steps)
        pygame.draw.rect(
            shade_layer, (4, 4, 10, alpha), (0, y, width, height - y)
        )
    scaled.blit(shade_layer, (0, 0))
    return scaled


def _glow(surface: pygame.Surface, center: tuple[int, int], radius: int,
          color: Color, alpha: int) -> None:
    glow = pygame.Surface((radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA)
    for fraction, scale in ((1.0, 0.16), (0.7, 0.4), (0.45, 0.75), (0.25, 1.0)):
        pygame.draw.circle(
            glow,
            (*color, round(alpha * scale)),
            (radius, radius),
            max(1, round(radius * fraction)),
        )
    surface.blit(glow, (center[0] - radius, center[1] - radius))


def _embers(surface: pygame.Surface, count: int) -> None:
    width, height = surface.get_size()
    for x, y, radius in ember_positions(count, width, height):
        pygame.draw.circle(surface, _EMBER, (x, y), radius)
        pygame.draw.circle(surface, (255, 230, 170), (x, y), max(1, radius - 1))


def _diamond(surface: pygame.Surface, center: tuple[int, int], radius: int,
             color: Color) -> None:
    cx, cy = center
    points = [(cx, cy - radius), (cx + radius, cy), (cx, cy + radius),
              (cx - radius, cy)]
    pygame.draw.polygon(surface, color, points)
    pygame.draw.polygon(surface, shade(color, 0.55), points, max(1, radius // 8))
    pygame.draw.circle(
        surface, (255, 252, 240), (cx - radius // 3, cy - radius // 3),
        max(1, radius // 6),
    )


def _draw_title(surface: pygame.Surface, center: tuple[int, int],
                max_width: int, *, subtitle: bool) -> None:
    """Menu-style layered title: shadow, glow ring, bright face, rule."""
    font = _fit_font(TITLE, max_width, round(max_width / 5.2))
    text = font.render(TITLE, True, _TITLE_FACE)
    cx, cy = center
    shadow = font.render(TITLE, True, (0, 0, 0))
    shadow.set_alpha(180)
    surface.blit(shadow, (cx - text.get_width() // 2 + 4,
                          cy - text.get_height() // 2 + 5))
    halo = font.render(TITLE, True, _AETHER)
    halo.set_alpha(90)
    radius = max(2, font.get_height() // 22)
    for dx, dy in ((-radius, 0), (radius, 0), (0, -radius), (0, radius),
                   (-radius, -radius), (radius, -radius),
                   (-radius, radius), (radius, radius)):
        surface.blit(halo, (cx - text.get_width() // 2 + dx,
                            cy - text.get_height() // 2 + dy))
    surface.blit(text, (cx - text.get_width() // 2, cy - text.get_height() // 2))
    rule_y = cy + text.get_height() // 2 + max(6, font.get_height() // 10)
    rule_half = min(max_width // 2, round(text.get_width() * 0.42))
    pygame.draw.line(surface, _GOLD, (cx - rule_half, rule_y),
                     (cx + rule_half, rule_y), max(2, font.get_height() // 28))
    _diamond(surface, (cx, rule_y), max(5, font.get_height() // 11), _AETHER)
    if subtitle:
        spaced = " ".join(SUBTITLE)
        sub_font = _font(max(12, font.get_height() // 4))
        while sub_font.size(spaced)[0] > max_width and sub_font.get_height() > 12:
            sub_font = _font(sub_font.get_height() - 2)
        sub = sub_font.render(spaced, True, (220, 216, 235))
        sub_shadow = sub_font.render(spaced, True, (20, 16, 36))
        surface.blit(sub_shadow, (cx - sub.get_width() // 2 + 2,
                                  rule_y + max(8, font.get_height() // 8) + 2))
        surface.blit(sub, (cx - sub.get_width() // 2,
                           rule_y + max(8, font.get_height() // 8)))


def render_icon(size: int) -> pygame.Surface:
    """Square game icon: hero before an aether diamond, gold frame."""
    if size <= 0:
        raise ValueError("icon size must be positive")
    surface = _backdrop(size, size) if size >= 64 else pygame.Surface((size, size))
    if size < 64:
        surface.fill(shade(semantic_color(PALETTE_DEFAULT, "floor"), 0.8))
    center = (size // 2, round(size * 0.58))
    _glow(surface, center, max(4, round(size * 0.42)), _AETHER, 120)
    if not is_small_icon(size):
        _diamond(surface, (size // 2, round(size * 0.15)),
                 max(4, round(size * 0.09)), _AETHER)
        _embers(surface, max(4, size // 16))
    hero = hero_sprite(hero_height_for_icon(size))
    surface.blit(hero, (center[0] - hero.get_width() // 2,
                        center[1] - hero.get_height() // 2))
    frame = max(1, size // 32)
    pygame.draw.rect(surface, _GOLD, (0, 0, size, size), frame)
    pygame.draw.rect(surface, shade(_GOLD, 0.5),
                     (frame, frame, size - 2 * frame, size - 2 * frame),
                     max(1, frame // 2))
    return surface


def render_logo(width: int, height: int) -> pygame.Surface:
    """Transparent title logo: wordmark, rule/diamond, subtitle."""
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    _draw_title(surface, (width // 2, round(height * 0.40)),
                round(width * 0.92), subtitle=True)
    return surface


def render_capsule(width: int, height: int) -> pygame.Surface:
    """Capsule/cover: hero vs Aether Warden over the dungeon, title."""
    layout = capsule_layout(width, height)
    surface = _backdrop(width, height)
    sprite_height = round(height * float(layout["sprite_height"]))  # type: ignore[arg-type]
    for sprite, key, glow_color in (
        (boss_sprite(sprite_height), "boss_center", _AETHER),
        (hero_sprite(sprite_height), "hero_center", _EMBER),
    ):
        fx, fy = layout[key]  # type: ignore[misc]
        center = (round(width * fx), round(height * fy))
        _glow(surface, center, round(sprite_height * 0.62), glow_color, 110)
        surface.blit(sprite, (center[0] - sprite.get_width() // 2,
                              center[1] - sprite.get_height() // 2))
    # The aether diamond the duel is fought over, center stage.
    diamond_center = (width // 2, round(height * (0.52 if height > width else 0.66)))
    if width / height <= 2.0:
        _glow(surface, diamond_center, round(height * 0.20), _AETHER, 130)
        _diamond(surface, diamond_center, round(height * 0.085), _AETHER)
    _embers(surface, max(24, width * height // 22000))
    fx, fy = layout["title_center"]  # type: ignore[misc]
    _draw_title(
        surface,
        (round(width * fx), round(height * fy)),
        round(width * float(layout["title_max_width"])),  # type: ignore[arg-type]
        subtitle=bool(layout["subtitle"]),
    )
    pygame.draw.rect(surface, shade(_GOLD, 0.65), (0, 0, width, height),
                     max(2, width // 400))
    return surface


def render_asset(spec: AssetSpec) -> pygame.Surface:
    """Render one asset from its spec."""
    if spec.kind == "icon":
        return render_icon(spec.width)
    if spec.kind == "logo":
        return render_logo(spec.width, spec.height)
    return render_capsule(spec.width, spec.height)


def export_all(output_dir: Path) -> list[Path]:
    """Render and write every asset PNG under ``output_dir``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for spec in asset_specs():
        path = output_dir / spec.filename
        pygame.image.save(render_asset(spec), str(path))
        written.append(path)
    return written
