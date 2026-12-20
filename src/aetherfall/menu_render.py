"""pygame drawing for the run-start menu / title screen.

Kept out of ``main.py`` (like ``ambient_render.py``) so the menu
layer is one small hook: ``main`` owns the menu text, input, and
which row is recommended/selected; ``core/menu.py`` resolves the
layout/particle/glow math; this module only draws.

Sprites mode gets the full title treatment: a dim procedural
dungeon silhouette behind the menu (``core/title_backdrop.py`` —
hash-placed wall clusters/pillars framing the panel, flickering
wall torches, drifting fog; the same tiles traced inside the
panel at a hard alpha cap so the stone reads continuous behind
the text), a warm gradient + edge vignette inside the panel,
ember/dust particles drifting behind the text, and a
layered-glow title. The shapes fallback draws the same
silhouette flat—no glow, fog, or particles, plain panel and
title—but keeps the selection marker and row panels, so the
recommended row reads by shape in every mode. Large text keeps
its black panel and white text (no gradient, no interior trace);
particles dim and the title face goes white for contrast.
Colors come from the palette's semantic entries, so the
colorblind palette recolors backdrop, title, glow, marker, and
particles together. Reduced motion stills fog, torch flicker,
particles, glow pulse, and title bob.
"""

from __future__ import annotations

import pygame

from aetherfall.core.menu import (
    SCRIM_ALPHA,
    SUBTITLE_TEXT,
    TITLE_TEXT,
    death_layout,
    gradient_bands,
    menu_layout,
    menu_particles,
    row_rect,
    selection_marker,
    text_max_width,
    title_bob,
    title_glow,
    wrap_line,
)
from aetherfall.core.palette import semantic_color
from aetherfall.core.title_backdrop import (
    INTERIOR_ALPHAS,
    TitleBackdrop,
    title_backdrop,
)
from aetherfall.core.visuals import shade
from aetherfall.sprites import RENDERER_SPRITES, draw_panel

Color = tuple[int, int, int]


def _fit(font: pygame.font.Font, text: str, max_width: int) -> str:
    """Truncate with an ellipsis so ``text`` fits ``max_width``."""
    if font.size(text)[0] <= max_width:
        return text
    while text and font.size(text + "…")[0] > max_width:
        text = text[:-1]
    return text + "…"


def _blit_centered(
    screen: pygame.Surface, surface: pygame.Surface,
    center: tuple[int, int],
) -> None:
    screen.blit(
        surface,
        (center[0] - surface.get_width() // 2,
         center[1] - surface.get_height() // 2),
    )


def _draw_title(
    screen: pygame.Surface,
    layout,
    *,
    face: Color,
    glow: Color,
    subtitle_color: Color,
    rule_color: Color,
    sprites_mode: bool,
    now_ms: int,
    reduced_motion: bool,
) -> None:
    """Layered title: shadow, pulsing glow ring, bright face, rule."""
    bob = title_bob(now_ms, reduced_motion=reduced_motion) \
        if sprites_mode else 0
    center = (layout.title_center[0], layout.title_center[1] + bob)
    title_font = pygame.font.SysFont(
        None, layout.title_font_size, bold=True
    )
    if sprites_mode:
        shadow = title_font.render(TITLE_TEXT, True, (0, 0, 0))
        shadow.set_alpha(170)
        _blit_centered(
            screen, shadow, (center[0] + 3, center[1] + 4)
        )
        radius, alpha = title_glow(
            now_ms, reduced_motion=reduced_motion
        )
        halo = title_font.render(TITLE_TEXT, True, glow)
        halo.set_alpha(alpha)
        for dx, dy in (
            (-radius, 0), (radius, 0), (0, -radius), (0, radius),
            (-radius, -radius), (radius, -radius),
            (-radius, radius), (radius, radius),
        ):
            _blit_centered(screen, halo, (center[0] + dx, center[1] + dy))
    _blit_centered(screen, title_font.render(TITLE_TEXT, True, face), center)
    subtitle_font = pygame.font.SysFont(None, 20)
    _blit_centered(
        screen,
        subtitle_font.render(SUBTITLE_TEXT, True, subtitle_color),
        layout.subtitle_center,
    )
    left, _, width, _ = layout.panel
    rule_left, rule_right = left + 64, left + width - 64
    pygame.draw.line(
        screen, rule_color, (rule_left, layout.rule_y),
        (rule_right, layout.rule_y), 2 if sprites_mode else 1,
    )
    mid = (rule_left + rule_right) // 2
    pygame.draw.polygon(
        screen, rule_color,
        [(mid, layout.rule_y - 5), (mid + 7, layout.rule_y),
         (mid, layout.rule_y + 5), (mid - 7, layout.rule_y)],
    )


# Silhouette shade variants per tile kind (hash-picked in core):
# every variant stays far below menu-text brightness, so the
# frame around the panel is atmosphere, never competition.
_WALL_SHADES = (0.5, 0.6, 0.7)
_FLOOR_SHADES = (0.48, 0.6, 0.72)


def _backdrop_tile_color(
    kind: str, shade_index: int, wall: Color, floor: Color
) -> Color:
    if kind == "floor":
        return shade(floor, _FLOOR_SHADES[shade_index])
    return shade(wall, _WALL_SHADES[shade_index])


def _draw_title_backdrop(
    screen: pygame.Surface,
    backdrop: TitleBackdrop,
    *,
    board_size: tuple[int, int],
    palette: str,
    sprites_mode: bool,
) -> None:
    """Dim dungeon silhouette framing the panel (drawn under it).

    Opaque near-black base replaces the live board behind the
    menu; torches/fog exist only out here, never behind text.
    Shapes mode: flat tiles + flat flame marks, no glow/fog.
    """
    wall = semantic_color(palette, "wall")
    floor = semantic_color(palette, "floor")
    pygame.draw.rect(screen, (10, 10, 18), (0, 0, *board_size))
    for tile in backdrop.tiles:
        x, y, width, height = tile.rect
        color = _backdrop_tile_color(
            tile.kind, tile.shade_index, wall, floor
        )
        if tile.kind == "pillar":
            pygame.draw.rect(
                screen, shade(floor, _FLOOR_SHADES[tile.shade_index]),
                tile.rect,
            )
            inset = 11
            pygame.draw.rect(
                screen, shade(wall, 0.8),
                (x + inset, y + 6, width - 2 * inset, height - 12),
            )
            if sprites_mode:
                pygame.draw.line(
                    screen, shade(wall, 1.05),
                    (x + inset - 3, y + 6),
                    (x + width - inset + 2, y + 6), 3,
                )
            continue
        pygame.draw.rect(screen, color, tile.rect)
        if not sprites_mode:
            continue
        if tile.kind == "wall":
            # Lit top edge + shadowed base: extruded-stone cue.
            pygame.draw.line(
                screen, shade(wall, 0.98), (x, y + 1),
                (x + width - 1, y + 1), 3,
            )
            pygame.draw.line(
                screen, shade(wall, 0.32), (x, y + height - 2),
                (x + width - 1, y + height - 2), 2,
            )
            if tile.detail == 0:  # a crack
                pygame.draw.line(
                    screen, shade(wall, 0.38),
                    (x + 12, y + 14), (x + 20, y + 30), 1,
                )
                pygame.draw.line(
                    screen, shade(wall, 0.38),
                    (x + 20, y + 30), (x + 16, y + 40), 1,
                )
        elif tile.detail == 1:  # floor rubble specks
            for dx, dy in ((12, 16), (30, 28), (20, 38)):
                pygame.draw.rect(
                    screen, shade(floor, 1.45), (x + dx, y + dy, 3, 2)
                )
    if sprites_mode:
        for bank in backdrop.fog:
            rx, ry = bank.radii
            fog = pygame.Surface((rx * 2, ry * 2), pygame.SRCALPHA)
            pygame.draw.ellipse(
                fog, (168, 178, 208, bank.alpha), fog.get_rect()
            )
            inner = fog.get_rect().inflate(-rx // 2, -ry // 2)
            pygame.draw.ellipse(
                fog, (168, 178, 208, bank.alpha // 2), inner
            )
            screen.blit(
                fog, (bank.center[0] - rx, bank.center[1] - ry)
            )
    flame = semantic_color(palette, "target")
    ember = semantic_color(palette, "hero")
    for torch in backdrop.torches:
        cx, cy = torch.center
        if sprites_mode:
            radius = torch.glow_radius
            glow = pygame.Surface(
                (radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA
            )
            for fraction, alpha_scale in (
                (1.0, 0.18), (0.82, 0.38), (0.64, 0.6),
                (0.46, 0.82), (0.3, 1.0),
            ):
                pygame.draw.circle(
                    glow,
                    (*ember, round(torch.glow_alpha * alpha_scale)),
                    (radius, radius), round(radius * fraction),
                )
            screen.blit(glow, (cx - radius, cy - radius))
            # Bracket + layered flame (outer target, inner hero).
            pygame.draw.line(
                screen, shade(wall, 1.15), (cx, cy + 4), (cx, cy + 14), 3
            )
            flame_surf = pygame.Surface((17, 25), pygame.SRCALPHA)
            pygame.draw.polygon(
                flame_surf, (*flame, torch.flame_alpha),
                [(8, 24 - torch.flame_height), (14, 18), (8, 24),
                 (2, 18)],
            )
            pygame.draw.polygon(
                flame_surf, (*ember, torch.flame_alpha),
                [(8, 24 - torch.flame_height // 2), (11, 19),
                 (8, 23), (5, 19)],
            )
            screen.blit(flame_surf, (cx - 8, cy - 20))
        else:
            pygame.draw.polygon(
                screen, shade(flame, 0.75),
                [(cx, cy - 8), (cx + 5, cy + 4), (cx - 5, cy + 4)],
            )


def _draw_backdrop_interior(
    screen: pygame.Surface,
    backdrop: TitleBackdrop,
    panel: tuple[int, int, int, int],
    *,
    palette: str,
) -> None:
    """Faint silhouette trace inside the panel, alpha-capped.

    One overlay surface, tiles clipped to the panel; alphas come
    from ``core/title_backdrop.INTERIOR_ALPHAS`` so the worst
    blended panel color stays near-black behind the text.
    """
    left, top, width, height = panel
    wall = semantic_color(palette, "wall")
    floor = semantic_color(palette, "floor")
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    for tile in backdrop.tiles:
        x, y, tile_w, tile_h = tile.rect
        rect = pygame.Rect(x - left, y - top, tile_w, tile_h).clip(
            overlay.get_rect()
        )
        if rect.width <= 0 or rect.height <= 0:
            continue
        color = wall if tile.kind != "floor" else floor
        pygame.draw.rect(
            overlay, (*color, INTERIOR_ALPHAS[tile.kind]), rect
        )
    screen.blit(overlay, (left, top))


def draw_difficulty_menu(
    screen: pygame.Surface,
    lines: list[str],
    *,
    board_size: tuple[int, int],
    font: pygame.font.Font,
    text_color: Color,
    large_text: bool,
    palette: str,
    mode: str,
    now_ms: int,
    reduced_motion: bool,
    option_rows: tuple[int, ...],
    selected_row: int | None,
) -> None:
    """Draw the title + menu lines; text/input stay in ``main``.

    ``option_rows`` are the difficulty line indices (drawn as row
    panels); ``selected_row`` is the recommended difficulty, or
    the seed-entry row while typing—marked with a gutter triangle,
    a filled/bordered panel, and bold text, never color alone.
    """
    sprites_mode = mode == RENDERER_SPRITES
    if large_text:
        font = pygame.font.SysFont(None, 24, bold=True)
    bold_font = pygame.font.SysFont(
        None, 24 if large_text else 20, bold=True
    )
    max_width = text_max_width(large_text)
    # Wrap measured in each row's own font (bold for the heading
    # and selected row, regular otherwise) so no row can spill;
    # at normal size every line fits on one row as before.
    visual: list[tuple[int, str]] = []
    spans: dict[int, int] = {}
    for index, line in enumerate(lines):
        row_font = bold_font if index == 0 or index == selected_row else font
        rows = wrap_line(line, max_width, lambda s, f=row_font: f.size(s)[0])
        spans[index] = len(rows)
        visual.extend((index, row) for row in rows)
    layout = menu_layout(
        board_size[0], board_size[1], len(visual), large_text=large_text
    )
    left, top, width, height = layout.panel
    color_target = semantic_color(palette, "target")
    color_hero = semantic_color(palette, "hero")
    background = (0, 0, 0) if large_text else (18, 18, 30)
    body_color = (255, 255, 255) if large_text else text_color

    # Dungeon-silhouette backdrop behind the panel (both
    # renderers; shapes draws it flat). Torches/fog stay outside
    # the panel; only the alpha-capped tile trace enters it, and
    # large text skips even that.
    backdrop = title_backdrop(
        board_size, layout.panel, now_ms,
        reduced_motion=reduced_motion,
    )
    _draw_title_backdrop(
        screen, backdrop, board_size=board_size, palette=palette,
        sprites_mode=sprites_mode,
    )
    draw_panel(screen, layout.panel, background, color_target, mode=mode)
    if not large_text:
        _draw_backdrop_interior(
            screen, backdrop, layout.panel, palette=palette
        )
    if sprites_mode:
        overlay = pygame.Surface((width, height), pygame.SRCALPHA)
        if not large_text:
            warm = shade(color_target, 0.55)
            bands = gradient_bands()
            band_height = height / len(bands)
            for fraction, alpha in bands:
                if alpha:
                    pygame.draw.rect(
                        overlay, (*warm, alpha),
                        (0, round(fraction * height), width,
                         round(band_height) + 1),
                    )
            # Edge vignette: stacked inset outlines darken the rim.
            for inset in range(0, 18, 3):
                pygame.draw.rect(
                    overlay, (0, 0, 0, 16),
                    (inset, inset, width - 2 * inset, height - 2 * inset),
                    3,
                )
        screen.blit(overlay, (left, top))
        # Ember (target) + dust (hero) specks behind the text.
        for x, y, alpha, radius, kind in menu_particles(
            now_ms, layout.panel, reduced_motion=reduced_motion
        ):
            color = color_target if kind == 0 else color_hero
            if large_text:
                alpha //= 2
            speck = pygame.Surface(
                (radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA
            )
            pygame.draw.circle(
                speck, (*color, alpha), (radius, radius), radius
            )
            screen.blit(speck, (x - radius, y - radius))

    _draw_title(
        screen, layout,
        face=(255, 255, 255) if large_text else color_target,
        glow=color_hero,
        subtitle_color=shade(body_color, 0.72),
        rule_color=shade(color_target, 0.65),
        sprites_mode=sprites_mode,
        now_ms=now_ms,
        reduced_motion=reduced_motion,
    )

    # Option/selected row panels under the text.
    visual_start: dict[int, int] = {}
    for visual_index, (index, _) in enumerate(visual):
        visual_start.setdefault(index, visual_index)
    for index in option_rows:
        if index == selected_row or index not in visual_start:
            continue
        rect = row_rect(layout, visual_start[index], spans[index])
        fill = pygame.Surface((rect[2], rect[3]), pygame.SRCALPHA)
        fill.fill((255, 255, 255, 14))
        screen.blit(fill, (rect[0], rect[1]))
        pygame.draw.rect(screen, shade(color_target, 0.45), rect, 1)
    if selected_row is not None and selected_row in visual_start:
        rect = row_rect(
            layout, visual_start[selected_row], spans[selected_row]
        )
        fill = pygame.Surface((rect[2], rect[3]), pygame.SRCALPHA)
        fill.fill((*color_target, 42))
        screen.blit(fill, (rect[0], rect[1]))
        pygame.draw.rect(screen, color_target, rect, 2)
        pygame.draw.polygon(
            screen, color_target, selection_marker(rect)
        )

    for visual_index, (index, text) in enumerate(visual):
        heading = index == 0
        selected = index == selected_row
        row_font = bold_font if heading or selected else font
        color = color_target if heading or selected else body_color
        fitted = _fit(row_font, text, max_width)
        screen.blit(
            row_font.render(fitted, True, color),
            (layout.text_left,
             layout.rows_top + visual_index * layout.row_spacing),
        )


def draw_death_banner(
    screen: pygame.Surface,
    lines: list[str],
    *,
    board_size: tuple[int, int],
    text_color: Color,
    large_text: bool,
    palette: str,
    mode: str,
    now_ms: int,
    reduced_motion: bool,
) -> None:
    """Death screen in the title screen's panel language.

    Big title with shadow (sprites), rule + center diamond, the
    share line centered in its own inset row panel, restart hint
    as a dimmer footer, ember/dust specks behind the text.
    Shapes fallback: flat panel, plain title, no specks/scrim —
    the share-row border still marks the line by shape. Large
    text: black panel, white text, specks halved.
    """
    sprites_mode = mode == RENDERER_SPRITES
    body_font = pygame.font.SysFont(
        None, 24 if large_text else 22, bold=True
    )
    content_width = max(body_font.size(line)[0] for line in lines)
    layout = death_layout(
        board_size[0], board_size[1], content_width,
        large_text=large_text,
    )
    left, _top, width, _height = layout.panel
    color_target = semantic_color(palette, "target")
    color_hero = semantic_color(palette, "hero")
    background = (0, 0, 0) if large_text else (18, 18, 30)
    body_color = (255, 255, 255) if large_text else text_color

    if sprites_mode:
        scrim = pygame.Surface(board_size, pygame.SRCALPHA)
        scrim.fill((4, 4, 10, SCRIM_ALPHA))
        screen.blit(scrim, (0, 0))
    draw_panel(screen, layout.panel, background, color_target, mode=mode)
    if sprites_mode:
        for x, y, alpha, radius, kind in menu_particles(
            now_ms, layout.panel, reduced_motion=reduced_motion
        ):
            color = color_target if kind == 0 else color_hero
            alpha = alpha // 3  # death panel stays somber
            if large_text:
                alpha //= 2
            if alpha <= 0:
                continue
            speck = pygame.Surface(
                (radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA
            )
            pygame.draw.circle(
                speck, (*color, alpha), (radius, radius), radius
            )
            screen.blit(speck, (x - radius, y - radius))

    title_font = pygame.font.SysFont(
        None, layout.title_font_size, bold=True
    )
    title = _fit(title_font, lines[0], width - 48)
    if sprites_mode:
        shadow = title_font.render(title, True, (0, 0, 0))
        shadow.set_alpha(170)
        _blit_centered(
            screen, shadow,
            (layout.title_center[0] + 2, layout.title_center[1] + 3),
        )
    face = (255, 255, 255) if large_text else color_target
    _blit_centered(
        screen, title_font.render(title, True, face),
        layout.title_center,
    )
    rule_color = shade(color_target, 0.65)
    rule_left, rule_right = left + 64, left + width - 64
    pygame.draw.line(
        screen, rule_color, (rule_left, layout.rule_y),
        (rule_right, layout.rule_y), 2 if sprites_mode else 1,
    )
    mid = (rule_left + rule_right) // 2
    pygame.draw.polygon(
        screen, rule_color,
        [(mid, layout.rule_y - 5), (mid + 7, layout.rule_y),
         (mid, layout.rule_y + 5), (mid - 7, layout.rule_y)],
    )

    # Share line: inset row panel (shape cue) + target color.
    rect = layout.share_rect
    fill = pygame.Surface((rect[2], rect[3]), pygame.SRCALPHA)
    fill.fill((*color_target, 36))
    screen.blit(fill, (rect[0], rect[1]))
    pygame.draw.rect(screen, color_target, rect, 1)
    share = _fit(body_font, lines[1], rect[2] - 24)
    _blit_centered(
        screen, body_font.render(share, True, color_target),
        layout.share_center,
    )
    # Footer hint, dimmer than the share line.
    footer = _fit(body_font, lines[2], width - 48)
    _blit_centered(
        screen,
        body_font.render(footer, True, shade(body_color, 0.78)),
        layout.footer_center,
    )
