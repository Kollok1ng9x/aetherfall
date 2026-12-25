"""UI text scale: 100% / 125% / 150% HUD and menu text.

Presentation only, in the headless core so the size/layout math is
unit-testable without a display; ``main.py`` only renders what this
module resolves. Cycle with **F7** (remappable ``ui_scale`` action)
on the menu or in game, or launch with ``--ui-scale 125``; the
choice persists in the shared settings file (see
``core/palette.py`` load/save helpers).

How it composes with large text: the scale is relative to the
normal 20px UI font (100% = 20px, 125% = 25px, 150% = 30px).
Large text keeps its 24px bold high-contrast floor, so large +
100% is exactly the old large-text look, large + 125% is 25px
bold, and large + 150% caps at 30px bold rather than 36px — 36px
wrapped HUD/menu rows cannot fit the window without dropping
information, so 30px is the documented cap for both modes.

Layout at 125%/150%: board tiles stay the approved 24px and the
window grows taller instead (``hud_height`` below), HUD lines
word-wrap beside the minimap, and the controls line is dropped
from the HUD (the help overlay still spells every binding out)
so status/counts/effects/target/log all stay visible. Menu,
overlay, and death panels word-wrap to near window width and
shrink their font only as far as needed to fit the window
height, so no line is truncated; a panel that would have to
shrink below a readable size to fit (the merged help text)
is set in two columns instead of shrinking further. In fullscreen (SCALED) the
taller logical window letterboxes: text is larger relative to
the board, and the board renders smaller — windowed mode is
where the scale is a pure size increase.
"""

from __future__ import annotations

from collections.abc import Callable

UI_SCALES = (100, 125, 150)
DEFAULT_UI_SCALE = 100

# Normal UI font size at 100%; large text's bold floor.
BASE_FONT_SIZE = 20
LARGE_TEXT_FONT_SIZE = 24

# HUD strip height per scale. 100% is the historical 176px.
# 125%/150% leave room for the wrapped status/counts/effects/
# target/log rows at 25px/30px (22px/26px row spacing) beside
# the minimap, including multi-status effects lines; the board
# above it never changes size.
_HUD_HEIGHTS = {100: 176, 125: 224, 150: 320}


def normalize_ui_scale(value: object) -> int:
    """A valid scale for any input; unknown means 100%.

    Accepts the ints in ``UI_SCALES`` (and integral floats / digit
    strings from a hand-edited settings file); bools and anything
    else fall back to 100 so a corrupt setting can never break
    the layout.
    """
    if isinstance(value, bool):
        return DEFAULT_UI_SCALE
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    return value if value in UI_SCALES else DEFAULT_UI_SCALE  # type: ignore[return-value]


def next_ui_scale(scale: object) -> int:
    """The next scale in the F7 cycle: 100 -> 125 -> 150 -> 100."""
    current = normalize_ui_scale(scale)
    index = UI_SCALES.index(current)
    return UI_SCALES[(index + 1) % len(UI_SCALES)]


def ui_scale_label(scale: object) -> str:
    """Human label for menus/log, e.g. ``125%``."""
    return f"{normalize_ui_scale(scale)}%"


def ui_font_size(scale: object, *, large_text: bool = False) -> int:
    """Effective HUD/menu font size for a scale + large-text combo.

    20/25/30px normally; large text floors at its 24px bold size
    and caps at the same 30px (see module docstring).
    """
    scaled = round(BASE_FONT_SIZE * normalize_ui_scale(scale) / 100)
    if large_text:
        return max(LARGE_TEXT_FONT_SIZE, scaled)
    return scaled


def hud_height(scale: object) -> int:
    """HUD strip height in pixels for ``scale`` (window grows)."""
    return _HUD_HEIGHTS[normalize_ui_scale(scale)]


def wrap_line(
    line: str, max_width: int, measure: Callable[[str], int]
) -> list[str]:
    """Word-wrap one line to ``max_width`` using ``measure`` widths.

    ``measure`` is injected (``font.size`` in the front end) so the
    wrapping is testable headlessly. A single word wider than the
    column is hard-split by characters rather than overflowing;
    an empty line stays one empty row so panel spacing is stable.
    """
    if max_width <= 0 or measure(line) <= max_width:
        return [line]
    rows: list[str] = []
    current = ""
    for word in line.split():
        candidate = f"{current} {word}" if current else word
        if measure(candidate) <= max_width:
            current = candidate
            continue
        if current:
            rows.append(current)
            current = ""
        while word and measure(word) > max_width:
            cut = 1
            while cut < len(word) and measure(word[: cut + 1]) <= max_width:
                cut += 1
            rows.append(word[:cut])
            word = word[cut:]
        current = word
    if current or not rows:
        rows.append(current)
    return rows


def wrap_lines(
    lines: list[str], max_width: int, measure: Callable[[str], int]
) -> list[tuple[str, int]]:
    """Wrap every line, tagging each row with its source line index.

    The index lets the front end keep per-line colors (overlay
    title, HUD target line) on every wrapped row of that line.
    """
    rows: list[tuple[str, int]] = []
    for index, line in enumerate(lines):
        rows.extend(
            (row, index) for row in wrap_line(line, max_width, measure)
        )
    return rows
