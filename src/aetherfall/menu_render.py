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

The run-end banner (``draw_end_banner``: fallen today, victory
ready for a future victory flow) shares this panel language;
its entrance/emblem/ember math is in ``core/end_screen.py``.
"""

from __future__ import annotations

import pygame

from aetherfall.core.accessibility import text_spacing_metrics
from aetherfall.core.end_screen import (
    OUTCOME_FALLEN,
    OUTCOME_VICTORY,
    chevron_points,
    corner_ticks,
    emblem_points,
    end_screen_particles,
    end_screen_state,
    ribbon_points,
    summary_accent_rect,
)
from aetherfall.core.menu import (
    ROW_INSET,
    SUBTITLE_TEXT,
    TITLE_TEXT,
    death_layout,
    gradient_bands,
    menu_layout,
    menu_particles,
    row_rect,
    secondary_start,
    secondary_text_color,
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
from aetherfall.sprites import (
    RENDERER_SPRITES,
    cached_sys_font,
    cached_text,
    cached_text_width,
    draw_panel,
)
from aetherfall.text_render import (
    fit_spaced_line,
    render_spaced_text,
    wrap_spaced_line,
)

Color = tuple[int, int, int]

# Per-frame alpha surfaces (gradient overlay, particle specks, row
# fills) are pure functions of their size/color; allocating and
# repainting them every frame was a menu profile cost. Cached and
# blitted read-only, so pixels are identical.
_ALPHA_SURFACES: dict[tuple, pygame.Surface] = {}


def _speck_surface(radius: int, color: Color, alpha: int) -> pygame.Surface:
    key = ("speck", radius, color, alpha)
    speck = _ALPHA_SURFACES.get(key)
    if speck is None:
        speck = pygame.Surface(
            (radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA
        )
        pygame.draw.circle(speck, (*color, alpha), (radius, radius), radius)
        if len(_ALPHA_SURFACES) >= 512:
            _ALPHA_SURFACES.clear()
        _ALPHA_SURFACES[key] = speck
    return speck


def _fill_surface(width: int, height: int, rgba) -> pygame.Surface:
    key = ("fill", width, height, rgba)
    fill = _ALPHA_SURFACES.get(key)
    if fill is None:
        fill = pygame.Surface((width, height), pygame.SRCALPHA)
        fill.fill(rgba)
        if len(_ALPHA_SURFACES) >= 512:
            _ALPHA_SURFACES.clear()
        _ALPHA_SURFACES[key] = fill
    return fill


def _fit(font: pygame.font.Font, text: str, max_width: int) -> str:
    """Truncate with an ellipsis so ``text`` fits ``max_width``."""
    if cached_text_width(font, text) <= max_width:
        return text
    while text and cached_text_width(font, text + "…") > max_width:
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
    title_font = cached_sys_font(layout.title_font_size, bold=True)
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
    _blit_centered(screen, cached_text(title_font, TITLE_TEXT, face), center)
    subtitle_font = cached_sys_font(20)
    _blit_centered(
        screen,
        cached_text(subtitle_font, SUBTITLE_TEXT, subtitle_color),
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


def _paint_backdrop_tiles(
    screen: pygame.Surface,
    tiles: tuple,
    *,
    board_size: tuple[int, int],
    palette: str,
    sprites_mode: bool,
) -> None:
    """Paint the near-black base and every silhouette tile.

    Everything here is a pure function of the board size, palette,
    and renderer mode -- the tiles are clock-independent -- so the
    result is cached as one surface (``_static_backdrop``) instead
    of re-issuing ~1,100 rect/line draws every menu frame.
    """
    wall = semantic_color(palette, "wall")
    floor = semantic_color(palette, "floor")
    pygame.draw.rect(screen, (10, 10, 18), (0, 0, *board_size))
    for tile in tiles:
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


# Static menu layers (see ``_paint_backdrop_tiles``): built once per
# (size, palette, mode) and blitted read-only, so pixels are identical
# to repainting them. Few distinct keys exist in practice (palette x
# renderer x text size), and the cap keeps a resize-happy session
# from growing without bound.
_STATIC_LAYERS: dict[tuple, pygame.Surface] = {}
_STATIC_LAYER_CAP = 8


def _cached_layer(key: tuple, build) -> pygame.Surface:
    layer = _STATIC_LAYERS.get(key)
    if layer is None:
        layer = build()
        if len(_STATIC_LAYERS) >= _STATIC_LAYER_CAP:
            _STATIC_LAYERS.clear()
        _STATIC_LAYERS[key] = layer
    return layer


def _static_backdrop(
    tiles: tuple,
    *,
    board_size: tuple[int, int],
    palette: str,
    sprites_mode: bool,
) -> pygame.Surface:
    """The opaque base + silhouette tiles as a ready-to-blit surface."""

    def build() -> pygame.Surface:
        layer = pygame.Surface(board_size)
        _paint_backdrop_tiles(
            layer, tiles, board_size=board_size, palette=palette,
            sprites_mode=sprites_mode,
        )
        return layer

    return _cached_layer(
        ("backdrop", board_size, palette, sprites_mode), build
    )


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
    The static base and tiles are one cached blit; only the fog
    banks and torch flames (which move) are drawn per frame.
    """
    wall = semantic_color(palette, "wall")
    screen.blit(
        _static_backdrop(
            backdrop.tiles, board_size=board_size, palette=palette,
            sprites_mode=sprites_mode,
        ),
        (0, 0),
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

    def build() -> pygame.Surface:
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
        return overlay

    # The tiles are clock-independent, so the overlay depends only on
    # the panel rect and palette: cached, then one blit per frame.
    screen.blit(
        _cached_layer(("interior", panel, palette), build), (left, top)
    )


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
    header_rows: tuple[int, ...] = (),
    text_spacing: bool = False,
) -> None:
    """Draw the title + menu lines; text/input stay in ``main``.

    ``option_rows`` are the selectable line indices (drawn as row
    panels); ``selected_row`` is the row the menu cursor rests on,
    or the seed-entry row while typing—marked with a gutter
    triangle, a filled/bordered panel, and bold text, never color
    alone. ``header_rows`` are section headings (STEP 1/2/3, HOW
    TO PLAY, MORE OPTIONS), drawn bold in the heading color so
    the menu's structure reads at a glance.
    """
    sprites_mode = mode == RENDERER_SPRITES
    if large_text:
        font = cached_sys_font(24, bold=True)
    bold_font = cached_sys_font(24 if large_text else 20, bold=True)
    max_width = text_max_width(large_text)
    tracking = text_spacing_metrics(text_spacing, large_text=large_text)
    # Wrap measured in each row's own font (bold for the heading
    # and selected row, regular otherwise) so no row can spill;
    # at normal size every line fits on one row as before. Text
    # spacing measures with tracking, so wider lines wrap.
    visual: list[tuple[int, str]] = []
    spans: dict[int, int] = {}
    for index, line in enumerate(lines):
        row_font = (
            bold_font
            if index in header_rows or index == selected_row
            else font
        )
        if text_spacing:
            rows = wrap_spaced_line(row_font, line, max_width, tracking)
        else:

            def measure(text: str, _font: pygame.font.Font = row_font) -> int:
                return _font.size(text)[0]

            rows = wrap_line(line, max_width, measure)
        spans[index] = len(rows)
        visual.extend((index, row) for row in rows)
    layout = menu_layout(
        board_size[0], board_size[1], len(visual),
        large_text=large_text, text_spacing=text_spacing,
    )
    left, top, width, height = layout.panel
    color_target = semantic_color(palette, "target")
    color_hero = semantic_color(palette, "hero")
    background = (0, 0, 0) if large_text else (18, 18, 30)
    body_color = (255, 255, 255) if large_text else text_color
    # The settings block under the last heading reads one step
    # quieter than the hero/difficulty steps (never below AA
    # contrast; large text stays full white).
    secondary_from = secondary_start(header_rows)
    secondary_color = secondary_text_color(
        body_color, background, large_text=large_text
    )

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
        # Static per panel size/palette: cache the gradient +
        # rim-vignette overlay instead of repainting it per frame.
        overlay_key = ("panel", width, height, large_text, color_target)
        overlay = _ALPHA_SURFACES.get(overlay_key)
        if overlay is None:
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
                        (inset, inset, width - 2 * inset,
                         height - 2 * inset),
                        3,
                    )
            if len(_ALPHA_SURFACES) >= 512:
                _ALPHA_SURFACES.clear()
            _ALPHA_SURFACES[overlay_key] = overlay
        screen.blit(overlay, (left, top))
        # Ember (target) + dust (hero) specks behind the text.
        for x, y, alpha, radius, kind in menu_particles(
            now_ms, layout.panel, reduced_motion=reduced_motion
        ):
            color = color_target if kind == 0 else color_hero
            if large_text:
                alpha //= 2
            screen.blit(
                _speck_surface(radius, color, alpha),
                (x - radius, y - radius),
            )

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
        screen.blit(
            _fill_surface(rect[2], rect[3], (255, 255, 255, 14)),
            (rect[0], rect[1]),
        )
        pygame.draw.rect(screen, shade(color_target, 0.45), rect, 1)
    if selected_row is not None and selected_row in visual_start:
        rect = row_rect(
            layout, visual_start[selected_row], spans[selected_row]
        )
        screen.blit(
            _fill_surface(rect[2], rect[3], (*color_target, 42)),
            (rect[0], rect[1]),
        )
        pygame.draw.rect(screen, color_target, rect, 2)
        pygame.draw.polygon(
            screen, color_target, selection_marker(rect)
        )

    if secondary_from is not None and secondary_from in visual_start:
        rule_y = (
            layout.rows_top
            + visual_start[secondary_from] * layout.row_spacing
            - 4
        )
        pygame.draw.line(
            screen,
            shade(color_target, 0.45),
            (left + ROW_INSET, rule_y),
            (left + width - ROW_INSET, rule_y),
            1,
        )

    for visual_index, (index, text) in enumerate(visual):
        heading = index in header_rows
        selected = index == selected_row
        row_font = bold_font if heading or selected else font
        if heading or selected:
            color = color_target
        elif secondary_from is not None and index > secondary_from:
            color = secondary_color
        else:
            color = body_color
        fitted = fit_spaced_line(row_font, text, max_width, tracking)
        screen.blit(
            render_spaced_text(row_font, fitted, color, tracking),
            (layout.text_left,
             layout.rows_top + visual_index * layout.row_spacing),
        )


def draw_end_banner(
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
    outcome: str = OUTCOME_FALLEN,
    elapsed_ms: int | None = None,
    intensity: int = 100,
) -> None:
    """Run-end screen (victory/fallen) in the title panel language.

    Animated banner (``core/end_screen.py``): the panel fades and
    rises, a notched ribbon expands behind the glowing title,
    the rule grows from its center emblem — filled star +
    up-chevrons for victory, hollow diamond + down-chevrons for
    fallen, so the outcome reads by shape in every palette —
    then the run-summary row and footer settle in. Ember (rising,
    victory) / ash (sinking, fallen) specks drift behind the
    text; the summary row gains a double frame, corner ticks,
    and a left accent bar around the share line.

    ``elapsed_ms`` is time since the banner appeared; ``None``
    (and reduced motion) draws the settled frame. Shapes
    fallback: flat panel, plain title, no scrim/specks/glow/
    ribbon fill — emblem, chevrons, rule, and the summary frame
    still mark everything by shape. Large text: black panel,
    white text, specks halved, no glow. Effects intensity
    scales only the speck count.
    """
    sprites_mode = mode == RENDERER_SPRITES
    state = end_screen_state(
        elapsed_ms, outcome, now_ms=now_ms,
        reduced_motion=reduced_motion,
    )
    victory = state.outcome == OUTCOME_VICTORY
    body_font = cached_sys_font(24 if large_text else 22, bold=True)
    content_width = max(
        cached_text_width(body_font, line) for line in lines
    )
    layout = death_layout(
        board_size[0], board_size[1], content_width,
        large_text=large_text,
    )
    dy = state.panel_y_offset
    panel = (
        layout.panel[0], layout.panel[1] + dy,
        layout.panel[2], layout.panel[3],
    )
    left, _top, width, _height = panel
    title_center = (layout.title_center[0], layout.title_center[1] + dy)
    rule_y = layout.rule_y + dy
    share_rect = (
        layout.share_rect[0], layout.share_rect[1] + dy,
        layout.share_rect[2], layout.share_rect[3],
    )
    color_target = semantic_color(palette, "target")
    color_hero = semantic_color(palette, "hero")
    background = (0, 0, 0) if large_text else (18, 18, 30)
    body_color = (255, 255, 255) if large_text else text_color
    rule_color = shade(color_target, 0.65)

    if sprites_mode and state.scrim_alpha > 0:
        scrim = pygame.Surface(board_size, pygame.SRCALPHA)
        scrim.fill((4, 4, 10, state.scrim_alpha))
        screen.blit(scrim, (0, 0))

    # Panel layer: everything behind/around the text, faded and
    # offset as one piece during the entrance.
    layer = pygame.Surface(board_size, pygame.SRCALPHA)
    draw_panel(layer, panel, background, color_target, mode=mode)
    if sprites_mode:
        ribbon = ribbon_points(panel, title_center, state.ribbon_fraction)
        if ribbon:
            fill_alpha = 34 if victory else 20
            pygame.draw.polygon(
                layer, (*color_target, fill_alpha), ribbon
            )
            pygame.draw.polygon(layer, rule_color, ribbon, 1)
        for x, y, alpha, radius, kind in end_screen_particles(
            now_ms, panel, state.outcome,
            reduced_motion=reduced_motion, intensity=intensity,
        ):
            color = color_target if kind == 0 else color_hero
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
            layer.blit(speck, (x - radius, y - radius))

    # Rule expanding from the center emblem, chevrons at its ends.
    rule_left, rule_right = left + 64, left + width - 64
    mid = (rule_left + rule_right) // 2
    half_rule = round((rule_right - rule_left) / 2 * state.rule_fraction)
    if half_rule > 0:
        pygame.draw.line(
            layer, rule_color, (mid - half_rule, rule_y),
            (mid + half_rule, rule_y), 2 if sprites_mode else 1,
        )
    if state.emblem_alpha > 0:
        emblem = emblem_points(
            (mid, rule_y), state.outcome, scale=state.emblem_scale
        )
        if victory:
            pygame.draw.polygon(
                layer, (*color_target, state.emblem_alpha), emblem
            )
        else:
            pygame.draw.polygon(
                layer, (*rule_color, state.emblem_alpha), emblem,
                2 if sprites_mode else 1,
            )
        if state.rule_fraction > 0.8:
            for end_x in (rule_left, rule_right):
                chevron = chevron_points(
                    (end_x, rule_y), state.outcome,
                    scale=state.emblem_scale,
                )
                pygame.draw.lines(
                    layer, (*rule_color, state.emblem_alpha), False,
                    chevron, 2 if sprites_mode else 1,
                )

    # Run-summary row: inset panel, double frame, corner ticks,
    # and a left accent bar (shape cues in every mode/palette).
    fill = pygame.Surface(
        (share_rect[2], share_rect[3]), pygame.SRCALPHA
    )
    fill.fill((*color_target, 48 if victory else 36))
    layer.blit(fill, (share_rect[0], share_rect[1]))
    pygame.draw.rect(layer, color_target, share_rect, 1)
    inner = (
        share_rect[0] + 3, share_rect[1] + 3,
        share_rect[2] - 6, share_rect[3] - 6,
    )
    pygame.draw.rect(layer, shade(color_target, 0.5), inner, 1)
    for start, end in corner_ticks(share_rect):
        pygame.draw.line(layer, color_target, start, end, 2)
    pygame.draw.rect(
        layer, color_target, summary_accent_rect(share_rect)
    )
    if state.panel_alpha < 255:
        layer.set_alpha(state.panel_alpha)
    screen.blit(layer, (0, 0))

    # Title: shadow + breathing glow (sprites, not large text),
    # then the face, all on the entrance stagger.
    title_font = cached_sys_font(layout.title_font_size, bold=True)
    # Fit inside the ribbon, not just the panel.
    title = _fit(title_font, lines[0], width - 112)
    title_pos = (title_center[0], title_center[1] + state.title_y_offset)
    if sprites_mode:
        shadow = title_font.render(title, True, (0, 0, 0))
        shadow.set_alpha(min(170, state.title_alpha))
        _blit_centered(
            screen, shadow, (title_pos[0] + 2, title_pos[1] + 3)
        )
        if not large_text and state.glow_alpha > 0:
            halo = title_font.render(title, True, color_hero)
            halo.set_alpha(state.glow_alpha)
            radius = state.glow_radius
            for dx, dy_ in (
                (-radius, 0), (radius, 0), (0, -radius), (0, radius),
                (-radius, -radius), (radius, -radius),
                (-radius, radius), (radius, radius),
            ):
                _blit_centered(
                    screen, halo, (title_pos[0] + dx, title_pos[1] + dy_)
                )
    face = (255, 255, 255) if large_text else color_target
    title_surf = title_font.render(title, True, face)
    title_surf.set_alpha(state.title_alpha)
    _blit_centered(screen, title_surf, title_pos)

    # Share line centered in the summary row; footer dimmer.
    share = _fit(body_font, lines[1], share_rect[2] - 24)
    share_surf = body_font.render(share, True, color_target)
    share_surf.set_alpha(state.summary_alpha)
    _blit_centered(
        screen, share_surf,
        (layout.share_center[0],
         layout.share_center[1] + dy + state.summary_y_offset),
    )
    footer = _fit(body_font, lines[2], width - 48)
    footer_surf = body_font.render(
        footer, True, shade(body_color, 0.78)
    )
    footer_surf.set_alpha(state.footer_alpha)
    _blit_centered(
        screen, footer_surf,
        (layout.footer_center[0],
         layout.footer_center[1] + dy + state.footer_y_offset),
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
    elapsed_ms: int | None = None,
    intensity: int = 100,
) -> None:
    """Death screen: the fallen end banner (see ``draw_end_banner``)."""
    draw_end_banner(
        screen, lines, board_size=board_size, text_color=text_color,
        large_text=large_text, palette=palette, mode=mode,
        now_ms=now_ms, reduced_motion=reduced_motion,
        outcome=OUTCOME_FALLEN, elapsed_ms=elapsed_ms,
        intensity=intensity,
    )


def draw_victory_banner(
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
    elapsed_ms: int | None = None,
    intensity: int = 100,
) -> None:
    """Victory screen: the victory end banner (see ``draw_end_banner``).

    Ready for a future victory flow (records already accept the
    ``"victory"`` outcome); no run ends in victory today, so
    ``main`` does not call this yet.
    """
    draw_end_banner(
        screen, lines, board_size=board_size, text_color=text_color,
        large_text=large_text, palette=palette, mode=mode,
        now_ms=now_ms, reduced_motion=reduced_motion,
        outcome=OUTCOME_VICTORY, elapsed_ms=elapsed_ms,
        intensity=intensity,
    )
