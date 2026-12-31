"""Run-start menu / title-screen presentation math.

Pure and headless (no pygame import), like the rest of ``core/``:
layout, particle drift, title glow, and backdrop gradient are
deterministic functions of their inputs (hash-scattered, no RNG
stream consumed), so seeds/spawns/saves never shift and a frame
renders identically in tests and in play. ``menu_render.py`` only
draws what this module resolves; ``main.py`` owns the menu text
and input, which are unchanged.

The menu is a three-step flow (hero, difficulty, Enter) with an
arrow-key cursor over the selectable rows; the class keys and
1/2/3 remain as direct shortcuts. The "selected" row is the one the
cursor rests on (or the seed-entry row while typing a seed),
and it is marked by shape as well as color—a triangle marker in
the gutter, a filled/bordered row panel, and bold text—so it
never reads by color alone in either palette.

Reduced motion stills everything here: particles freeze at their
scatter points, the title glow and bob become static. The shapes
fallback (renderer-side) drops particles/gradient/glow entirely
but keeps the marker and row panels.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

Color = tuple[int, int, int]
Rect = tuple[int, int, int, int]

TITLE_TEXT = "AETHERFALL"
SUBTITLE_TEXT = "A turn-based tactical roguelite"

# Panel geometry. Widths leave room for the marker gutter plus the
# longest menu line at each text size; the large-text panel nearly
# spans the 1056px board, and any line still too wide (font metrics
# vary by platform) wraps instead of spilling off the panel.
PANEL_WIDTH = 860
PANEL_WIDTH_LARGE = 1024
TEXT_INSET = 38  # panel edge -> text; the marker lives in this gutter
ROW_INSET = 14  # panel edge -> option-row highlight rect
RIGHT_PAD = 18
TOP_PAD = 16
BOTTOM_PAD = 18
ROW_SPACING = 28
# Large text packs its rows a little tighter (30px for a 24px
# font) so the full step-by-step menu — steps, how-to, and the
# MORE OPTIONS block — fits the window without clipping.
ROW_SPACING_LARGE = 30
TITLE_FONT_SIZE = 56
TITLE_FONT_SIZE_LARGE = 62
TITLE_BLOCK = 104  # title + subtitle + rule, above the first row
TITLE_BLOCK_LARGE = 104

# Atmosphere caps: menu decoration must never compete with text.
PARTICLE_COUNT = 56
MAX_PARTICLE_ALPHA = 92
MAX_GLOW_ALPHA = 34
SCRIM_ALPHA = 96  # board dim behind the panel (sprites only)


@dataclass(frozen=True)
class MenuLayout:
    """Resolved pixel geometry for one menu frame."""

    panel: Rect
    title_center: tuple[int, int]
    subtitle_center: tuple[int, int]
    rule_y: int
    rows_top: int  # y of the first visual row's text
    row_spacing: int
    text_left: int
    title_font_size: int


# Visual hierarchy: the settings block under the last heading (MORE
# OPTIONS) is reference material, so it reads one step quieter than
# the hero/difficulty steps. Dimming never goes below WCAG AA text
# contrast, and large text (the high-contrast mode) is never dimmed.
SECONDARY_DIM = 0.78
MIN_SECONDARY_CONTRAST = 4.5


def secondary_start(header_rows: tuple[int, ...]) -> int | None:
    """Row index of the last heading; rows after it are secondary.

    ``_menu_build`` emits STEP 1/2, HOW TO PLAY, STEP 3, then MORE
    OPTIONS last, so the final heading opens the settings block.
    ``None`` when the menu has no headings (nothing to demote).
    """
    return max(header_rows) if header_rows else None


def secondary_text_color(
    body_color: Color, background: Color, *, large_text: bool = False
) -> Color:
    """``body_color`` one notch dimmer for the settings block.

    Steps the dimming back toward the full body color until the
    text clears ``MIN_SECONDARY_CONTRAST`` against ``background``;
    if even that cannot be met (a body color that was already low
    contrast) the body color itself is returned unchanged.
    """
    from aetherfall.core.minimap import contrast_ratio
    from aetherfall.core.visuals import shade

    if large_text:
        return body_color
    factor = SECONDARY_DIM
    while factor < 1.0:
        candidate = shade(body_color, factor)
        if contrast_ratio(candidate, background) >= MIN_SECONDARY_CONTRAST:
            return candidate
        factor += 0.04
    return body_color


def panel_width(large_text: bool) -> int:
    """Menu panel width for the text size."""
    return PANEL_WIDTH_LARGE if large_text else PANEL_WIDTH


def text_max_width(large_text: bool) -> int:
    """Widest a menu line may render before it wraps."""
    return panel_width(large_text) - TEXT_INSET - RIGHT_PAD


def menu_layout(
    board_width: int,
    board_height: int,
    visual_rows: int,
    *,
    large_text: bool = False,
    text_spacing: bool = False,
) -> MenuLayout:
    """Panel/title/row geometry, centered on the board area.

    ``visual_rows`` counts wrapped rows, so the panel grows with
    the text instead of clipping it; it is clamped inside the
    board with a small margin on every side.
    """
    width = min(panel_width(large_text), board_width - 16)
    spacing = ROW_SPACING_LARGE if large_text else ROW_SPACING
    if text_spacing:
        # Dyslexia-friendly line tracking; the panel grows with
        # the rows (clamped to the board like any long menu).
        spacing += 2
    title_block = TITLE_BLOCK_LARGE if large_text else TITLE_BLOCK
    max_height = board_height - 16
    if visual_rows > 0:
        # When the natural height would be clamped by the board,
        # tighten the row pitch instead so every row still lands
        # inside the panel (the menu grew: mode/daily/speedrun
        # lines pushed large text past the clamp).
        budget = max_height - TOP_PAD - title_block - BOTTOM_PAD
        if visual_rows * spacing > budget:
            spacing = max(1, budget // visual_rows)
    height = TOP_PAD + title_block + visual_rows * spacing + BOTTOM_PAD
    height = min(height, max_height)
    left = (board_width - width) // 2
    top = max(8, (board_height - height) // 2)
    center_x = left + width // 2
    return MenuLayout(
        panel=(left, top, width, height),
        title_center=(center_x, top + TOP_PAD + 26),
        subtitle_center=(center_x, top + TOP_PAD + 62),
        rule_y=top + TOP_PAD + title_block - 18,
        rows_top=top + TOP_PAD + title_block,
        row_spacing=spacing,
        text_left=left + TEXT_INSET,
        title_font_size=(
            TITLE_FONT_SIZE_LARGE if large_text else TITLE_FONT_SIZE
        ),
    )


def row_rect(layout: MenuLayout, visual_index: int, span: int = 1) -> Rect:
    """Highlight rect for a visual row (``span`` wrapped rows tall).

    Inset from the panel edges so the panel border stays visible;
    rows tile without overlap at ``row_spacing`` pitch.
    """
    left, _, width, _ = layout.panel
    y = layout.rows_top + visual_index * layout.row_spacing - 4
    return (
        left + ROW_INSET,
        y,
        width - 2 * ROW_INSET,
        span * layout.row_spacing - 2,
    )


def selection_marker(rect: Rect) -> tuple[tuple[int, int], ...]:
    """Right-pointing triangle in the gutter of a selected row.

    Vertically centered on the row, fully inside the gutter left
    of the text, so selection reads by shape in both palettes and
    in the shapes fallback.
    """
    left, top, _, height = rect
    center_y = top + height // 2
    tip_x = left + TEXT_INSET - ROW_INSET - 6
    base_x = left + 6
    half = min(8, height // 2 - 2)
    return ((base_x, center_y - half), (base_x, center_y + half),
            (tip_x, center_y))


def wrap_line(
    text: str, max_width: int, measure: Callable[[str], int]
) -> list[str]:
    """Balanced word wrap using the caller's font measure.

    A line that fits returns unchanged (the common case: menu
    wording is identical at normal text size). A single word wider
    than ``max_width`` is returned as-is for the renderer's fit
    guard; menu lines contain no such word.
    """
    if measure(text) <= max_width:
        return [text]
    words = text.split()
    # Balanced wrap: a per-row constant prefers fewer rows, and
    # squared slack (last row included) splits the remainder near
    # the middle instead of leaving an orphan word on its own row.
    best: list[tuple[float, int]] = [(0.0, len(words))]
    for start in range(len(words) - 1, -1, -1):
        chosen = None
        for end in range(start + 1, len(words) + 1):
            width = measure(" ".join(words[start:end]))
            if width > max_width and end > start + 1:
                break
            slack = max(0, max_width - width)
            cost = 2.0 * max_width * max_width + slack * slack
            total = cost + (0.0 if end == len(words)
                            else best[len(words) - end][0])
            if chosen is None or total < chosen[0]:
                chosen = (total, end)
        best.append(chosen)  # type: ignore[arg-type]
    rows = []
    start = 0
    while start < len(words):
        end = best[len(words) - start][1]
        rows.append(" ".join(words[start:end]))
        start = end
    return rows


def title_bob(now_ms: int, *, reduced_motion: bool = False) -> int:
    """Slow vertical title drift in px (-2..2); static if reduced."""
    if reduced_motion:
        return 0
    return round(2 * math.sin(now_ms / 1400.0))


def title_glow(
    now_ms: int, *, reduced_motion: bool = False
) -> tuple[int, int]:
    """(ring radius px, alpha) for the layered title glow.

    Breathes slowly (period ~4.4s, well under flicker rates) and
    stays alpha-capped so the title face remains the brightest
    thing on the panel. Reduced motion: one static ring.
    """
    if reduced_motion:
        return 2, 24
    pulse = 0.5 + 0.5 * math.sin(now_ms / 700.0)
    return 2 + round(pulse), round(16 + (MAX_GLOW_ALPHA - 16) * pulse)


def gradient_bands(bands: int = 24) -> tuple[tuple[float, int], ...]:
    """(top fraction, alpha) backdrop bands, warm top to dark base.

    The renderer fills each band with a warm tint at ``alpha``;
    alpha falls monotonically to 0 so the panel base stays the
    flat background color text contrast was tuned against.
    """
    if bands <= 0:
        return ()
    return tuple(
        (index / bands, round(34 * (1 - index / bands) ** 2))
        for index in range(bands)
    )


def _hash01(index: int, salt: int) -> float:
    """Deterministic 0..1 scatter from an index (no RNG stream)."""
    value = (index * 2654435761 + salt * 40503) & 0xFFFFFFFF
    value ^= value >> 13
    value = (value * 1274126177) & 0xFFFFFFFF
    return (value & 0xFFFF) / 0xFFFF


def menu_particles(
    now_ms: int,
    panel: Rect,
    *,
    reduced_motion: bool = False,
) -> tuple[tuple[int, int, int, int, int], ...]:
    """Ember/dust specks drifting inside the panel.

    Returns ``(x, y, alpha, radius, kind)`` with kind 0 = rising
    ember, 1 = drifting dust; the renderer maps kinds to palette
    colors. Hash-scattered over the panel, slow wrap-around rise
    (embers) or sway (dust), alpha-capped, always inside the
    panel. Reduced motion freezes every speck at its scatter
    point with steady alpha.
    """
    left, top, width, height = panel
    margin = 10
    particles = []
    for index in range(PARTICLE_COUNT):
        kind = index % 2
        base_x = left + margin + _hash01(index, 1) * (width - 2 * margin)
        base_y = top + margin + _hash01(index, 2) * (height - 2 * margin)
        phase = _hash01(index, 3)
        if reduced_motion:
            x, y = base_x, base_y
            alpha = 44 + round(32 * phase)
        elif kind == 0:
            # Embers rise the panel height over ~26s, wrapping.
            rise = ((now_ms / 26000.0) + phase) % 1.0
            y = top + margin + (1.0 - rise) * (height - 2 * margin)
            x = base_x + 6 * math.sin(now_ms / 900.0 + index * 1.7)
            fade = math.sin(math.pi * rise)  # soft in/out at wrap
            alpha = round((34 + 52 * phase) * fade)
        else:
            x = base_x + 9 * math.sin(now_ms / 2100.0 + index * 2.3)
            y = base_y + 5 * math.sin(now_ms / 2600.0 + index * 1.1)
            alpha = round(40 + 34 * (0.5 + 0.5 * math.sin(
                now_ms / 1500.0 + index * 3.1)))
        x = max(left + 4, min(left + width - 5, round(x)))
        y = max(top + 4, min(top + height - 5, round(y)))
        alpha = max(0, min(MAX_PARTICLE_ALPHA, alpha))
        if alpha <= 0:
            continue
        radius = 2 if index % 4 == 0 else 1
        particles.append((x, y, alpha, radius, kind))
    return tuple(particles)


# -- death screen ----------------------------------------------------
# Same panel language as the title screen: big title, rule with a
# center diamond, the share line in its own inset row, and the
# restart/records hint as a footer. Geometry only; text stays in
# ``main`` (``death_banner_lines``) and drawing in
# ``menu_render.draw_death_banner``.

DEATH_TITLE_FONT_SIZE = 40
DEATH_TITLE_FONT_SIZE_LARGE = 44
DEATH_ROW_SPACING = 30
DEATH_ROW_SPACING_LARGE = 34


@dataclass(frozen=True)
class DeathLayout:
    """Resolved pixel geometry for one death-screen frame."""

    panel: Rect
    title_center: tuple[int, int]
    rule_y: int
    share_rect: Rect  # inset row panel behind the share line
    share_center: tuple[int, int]
    footer_center: tuple[int, int]
    title_font_size: int


def death_layout(
    board_width: int,
    board_height: int,
    content_width: int,
    *,
    large_text: bool = False,
) -> DeathLayout:
    """Death panel geometry, centered and clamped inside the board.

    ``content_width`` is the widest rendered line (the share line
    in practice); the panel pads it and never exceeds the board,
    so the renderer's fit guard only trims pathological saves.
    """
    spacing = (
        DEATH_ROW_SPACING_LARGE if large_text else DEATH_ROW_SPACING
    )
    width = min(board_width - 32, max(520, content_width + 72))
    height = 64 + 3 * spacing + 28
    left = (board_width - width) // 2
    top = max(12, (board_height - height) // 2)
    center_x = left + width // 2
    share_top = top + 64 + spacing - 4
    return DeathLayout(
        panel=(left, top, width, height),
        title_center=(center_x, top + 40),
        rule_y=top + 64,
        share_rect=(left + 18, share_top, width - 36, spacing - 2),
        share_center=(center_x, share_top + (spacing - 2) // 2),
        footer_center=(center_x, share_top + spacing + spacing // 2),
        title_font_size=(
            DEATH_TITLE_FONT_SIZE_LARGE
            if large_text
            else DEATH_TITLE_FONT_SIZE
        ),
    )
