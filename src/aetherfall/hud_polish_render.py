"""HUD polish 2 renderer: status chips, cooldown pips, enemy HP
mini-bars, and the aim forecast plate.

Paints only the pure state from ``core/hud_polish.py``. The status
panel sits in the board corner opposite the hero (the caller picks
the corner and drops a top panel below the centered boss bar while
a boss is latched), so it never covers the hero; enemy
mini-bars ride the top edge of each damaged visible enemy's tile;
the forecast plate sits above the TARGET label. Everything is
shape + text in both renderers and every palette: chip signs,
filled-vs-hollow pips, bar fill against quarter ticks, and the
spelled-out forecast. No animation, so reduced motion needs no
special case.
"""

from __future__ import annotations

import pygame

from aetherfall.core.hud_polish import (
    BUFF,
    DEBUFF,
    BuffChip,
    CooldownPips,
    DamageForecast,
    EnemyHpBar,
)
from aetherfall.core.palette import (
    PALETTE_DEFAULT,
    semantic_color,
    status_color,
)

_PANEL = (14, 14, 22)
_PANEL_ALPHA = 218
_TEXT = (238, 238, 245)
_TRACK = (52, 52, 66)
_OUTLINE = (8, 8, 12)

# Default-palette status colors, mirroring sprites.py; the
# colorblind/high-contrast palettes remap through status_color.
_STATUS_DEFAULTS = {
    "poison": (110, 230, 110),
    "regeneration": (90, 220, 230),
    "stun": (250, 230, 90),
    "frozen": (150, 220, 255),
}

PANEL_LEFT = 8
PANEL_WIDTH = 196
PANEL_WIDTH_LARGE = 224
_PAD = 6
_GAP = 4


def _chip_color(palette: str, chip: BuffChip) -> tuple[int, int, int]:
    if chip.key in _STATUS_DEFAULTS:
        return status_color(palette, chip.key, _STATUS_DEFAULTS[chip.key])
    if chip.sign == BUFF:
        return semantic_color(palette, "minimap_shrine")
    if chip.sign == DEBUFF:
        return semantic_color(palette, "aim")
    return semantic_color(palette, "door")


def _chip_rows(
    chips: list[BuffChip], font: pygame.font.Font, inner_width: int
) -> list[list[tuple[BuffChip, int]]]:
    """Wrap chips into rows of ``(chip, width)`` inside the panel."""
    rows: list[list[tuple[BuffChip, int]]] = []
    row: list[tuple[BuffChip, int]] = []
    used = 0
    for chip in chips:
        width = font.size(chip.text)[0] + 12
        if row and used + _GAP + width > inner_width:
            rows.append(row)
            row, used = [], 0
        used += width if not row else _GAP + width
        row.append((chip, width))
    if row:
        rows.append(row)
    return rows


def status_panel_rect(
    chips: list[BuffChip],
    cooldowns: list[CooldownPips],
    font: pygame.font.Font,
    *,
    left: int = PANEL_LEFT,
    top: int = 8,
    large_text: bool = False,
) -> tuple[int, int, int, int]:
    """Panel rect for the chip rows plus one row per ability."""
    width = PANEL_WIDTH_LARGE if large_text else PANEL_WIDTH
    chip_height = font.get_height() + 6
    row_height = font.get_height() + 5
    rows = _chip_rows(chips, font, width - 2 * _PAD)
    height = 2 * _PAD + len(cooldowns) * row_height
    if rows:
        height += len(rows) * (chip_height + _GAP) + _GAP
    return (left, top, width, height)


def draw_status_panel(
    screen: pygame.Surface,
    font: pygame.font.Font,
    *,
    chips: list[BuffChip],
    cooldowns: list[CooldownPips],
    palette: str = PALETTE_DEFAULT,
    left: int = PANEL_LEFT,
    top: int = 8,
    large_text: bool = False,
) -> tuple[int, int, int, int]:
    """Buff/debuff chips over graphical ability cooldown pips.

    Chips: sign + name + exact turns, buffs with rounded corners,
    debuffs square with a notched corner, wards plain — the sign
    and wording carry the meaning if color is unavailable.
    Cooldowns: key + short name, pips filling toward ready, and
    ``READY`` or the exact wait spelled out.
    """
    left, panel_top, width, height = status_panel_rect(
        chips, cooldowns, font, left=left, top=top,
        large_text=large_text,
    )
    panel = pygame.Surface((width, height), pygame.SRCALPHA)
    panel.fill((*_PANEL, _PANEL_ALPHA))
    border = semantic_color(palette, "wall")
    pygame.draw.rect(panel, border, (0, 0, width, height), 1)

    chip_height = font.get_height() + 6
    y = _PAD
    for row in _chip_rows(chips, font, width - 2 * _PAD):
        x = _PAD
        for chip, chip_width in row:
            color = _chip_color(palette, chip)
            rect = (x, y, chip_width, chip_height)
            radius = 6 if chip.sign == BUFF else 0
            pygame.draw.rect(panel, _TRACK, rect, border_radius=radius)
            pygame.draw.rect(panel, color, rect, 1, border_radius=radius)
            if chip.sign == DEBUFF:
                # Notched corner: debuff silhouette, not just hue.
                pygame.draw.polygon(
                    panel,
                    color,
                    [
                        (x + chip_width - 7, y),
                        (x + chip_width, y),
                        (x + chip_width, y + 7),
                    ],
                )
            label = font.render(chip.text, True, _TEXT)
            panel.blit(
                label,
                (
                    x + (chip_width - label.get_width()) // 2,
                    y + (chip_height - label.get_height()) // 2,
                ),
            )
            x += chip_width + _GAP
        y += chip_height + _GAP
    if chips:
        pygame.draw.line(
            panel, border, (_PAD, y), (width - _PAD, y), 1
        )
        y += _GAP + 1

    row_height = font.get_height() + 5
    pip_size = 7
    pip_gap = 2
    for state in cooldowns:
        label = font.render(
            f"{state.key_text} {state.label}", True, _TEXT
        )
        panel.blit(label, (_PAD, y + (row_height - label.get_height()) // 2))
        state_color = (
            semantic_color(palette, "target")
            if state.ready
            else (170, 170, 185)
        )
        state_label = font.render(state.state_text, True, state_color)
        state_x = width - _PAD - state_label.get_width()
        panel.blit(
            state_label,
            (state_x, y + (row_height - state_label.get_height()) // 2),
        )
        # Pips between the name and the state, filling toward ready.
        pips_width = state.total * pip_size + (state.total - 1) * pip_gap
        pip_x = max(
            _PAD + label.get_width() + 6,
            state_x - 6 - pips_width,
        )
        pip_y = y + (row_height - pip_size) // 2
        for index in range(state.total):
            rect = (pip_x + index * (pip_size + pip_gap), pip_y,
                    pip_size, pip_size)
            if index < state.filled:
                pygame.draw.rect(panel, state_color, rect)
            else:
                pygame.draw.rect(panel, _TRACK, rect)
                pygame.draw.rect(panel, (110, 110, 130), rect, 1)
        y += row_height
    screen.blit(panel, (left, panel_top))
    return (left, panel_top, width, height)


def draw_enemy_hp_bar(
    screen: pygame.Surface,
    center: tuple[int, int],
    bar: EnemyHpBar,
    *,
    palette: str = PALETTE_DEFAULT,
    tile: int = 24,
    wide: bool = False,
    forecast_after: float | None = None,
) -> None:
    """Mini HP bar on the top edge of a damaged enemy's tile.

    Fill band colors match the hero HP bar (regeneration / door /
    aim through the palette); quarter ticks and the dark backing
    keep the level readable by position. While aiming, the chunk
    the forecast shot would remove is hatched white between the
    after-shot fill and the current fill.
    """
    if not bar.show:
        return
    width = tile if wide else tile - 4
    height = 5
    left = center[0] - width // 2
    top = center[1] - tile // 2 + 1
    fill_color = {
        "high": status_color(
            palette, "regeneration", _STATUS_DEFAULTS["regeneration"]
        ),
        "mid": semantic_color(palette, "door"),
        "low": semantic_color(palette, "aim"),
    }[bar.band]
    pygame.draw.rect(screen, _OUTLINE, (left - 1, top - 1, width + 2, height + 2))
    pygame.draw.rect(screen, _TRACK, (left, top, width, height))
    filled = bar.filled_px(width)
    if filled > 0:
        pygame.draw.rect(screen, fill_color, (left, top, filled, height))
    if forecast_after is not None and filled > 0:
        after_px = max(0, min(filled, round(width * forecast_after)))
        if after_px < filled:
            # Hatched forecast chunk: the HP this shot would take.
            for hatch_x in range(left + after_px, left + filled, 3):
                pygame.draw.line(
                    screen,
                    (255, 255, 255),
                    (hatch_x, top + height - 1),
                    (min(hatch_x + 2, left + filled - 1), top),
                    1,
                )
            pygame.draw.line(
                screen,
                (255, 255, 255),
                (left + after_px, top),
                (left + after_px, top + height - 1),
                1,
            )
    for quarter in (1, 2, 3):
        tick_x = left + round(width * quarter / 4)
        pygame.draw.line(
            screen, _OUTLINE, (tick_x, top), (tick_x, top + height - 1)
        )
    pygame.draw.rect(screen, _OUTLINE, (left, top, width, height), 1)


def draw_forecast_plate(
    screen: pygame.Surface,
    center: tuple[int, int],
    forecast: DamageForecast,
    font: pygame.font.Font,
    *,
    palette: str = PALETTE_DEFAULT,
    board_width: int,
) -> tuple[int, int, int, int]:
    """Forecast plate above the TARGET label (``-6 HP``/``LETHAL``).

    Clamped inside the board so an edge target's plate never runs
    off-screen; the full forecast sentence rides the HUD target
    line and the targeting log line.
    """
    label = font.render(forecast.plate_text, True, _TEXT)
    width = label.get_width() + 14
    height = label.get_height() + 6
    left = max(2, min(center[0] - width // 2, board_width - width - 2))
    top = max(2, center[1] - 38 - height)
    accent = semantic_color(
        palette, "aim" if forecast.lethal else "target"
    )
    pygame.draw.rect(screen, _PANEL, (left, top, width, height))
    pygame.draw.rect(screen, accent, (left, top, width, height), 2)
    if forecast.lethal:
        # Crossed corners: lethal reads by shape as well as text.
        for cx, cy in ((left, top), (left + width - 1, top)):
            pygame.draw.line(screen, accent, (cx, cy), (cx, cy + 6), 2)
    screen.blit(
        label,
        (
            left + (width - label.get_width()) // 2,
            top + (height - label.get_height()) // 2,
        ),
    )
    return (left, top, width, height)

