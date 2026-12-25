"""Spaced text rendering for the dyslexia-friendly spacing option.

``core/accessibility.py`` resolves the metrics (extra letter, word,
and line pixels; all zero when the option is off). This module is
the pygame half: measuring and drawing a line with that tracking,
and wrapping by the spaced width so wider text reflows instead of
truncating wherever the panel can grow.

With zero spacing every helper reduces to the classic
``font.render`` / ``font.size`` behaviour, so the default frame is
unchanged.
"""

from __future__ import annotations

import pygame

from aetherfall.core.accessibility import TextSpacing
from aetherfall.core.menu import wrap_line

Color = tuple[int, int, int]
NO_SPACING = TextSpacing(0, 0, 0)


def spaced_text_width(
    font: pygame.font.Font, text: str, spacing: TextSpacing = NO_SPACING
) -> int:
    """Pixel width of ``text`` rendered with ``spacing`` tracking."""
    if not text:
        return 0
    width = font.size(text)[0]
    if spacing.letter_px:
        # Tracking after every glyph but the last.
        width += spacing.letter_px * (len(text) - 1)
    if spacing.word_px:
        width += spacing.word_px * text.count(" ")
    return width


def render_spaced_text(
    font: pygame.font.Font,
    text: str,
    color: Color,
    spacing: TextSpacing = NO_SPACING,
) -> pygame.Surface:
    """Render one line with letter/word tracking applied."""
    if not spacing.letter_px and not spacing.word_px:
        return font.render(text, True, color)
    width = max(1, spaced_text_width(font, text, spacing))
    surface = pygame.Surface(
        (width, font.get_height()), pygame.SRCALPHA
    )
    x = 0
    for char in text:
        if char != " ":
            glyph = font.render(char, True, color)
            surface.blit(glyph, (x, 0))
        x += font.size(char)[0] + spacing.letter_px
        if char == " ":
            x += spacing.word_px
    return surface


def wrap_spaced_line(
    font: pygame.font.Font,
    text: str,
    max_width: int,
    spacing: TextSpacing = NO_SPACING,
) -> list[str]:
    """Word-wrap ``text`` by its spaced width (never truncates)."""
    return wrap_line(
        text, max_width, lambda s: spaced_text_width(font, s, spacing)
    )


def fit_spaced_line(
    font: pygame.font.Font,
    text: str,
    max_width: int,
    spacing: TextSpacing = NO_SPACING,
) -> str:
    """Truncate with an ellipsis by spaced width (last resort)."""
    if spaced_text_width(font, text, spacing) <= max_width:
        return text
    while text and spaced_text_width(
        font, text + "…", spacing
    ) > max_width:
        text = text[:-1]
    return text + "…"
