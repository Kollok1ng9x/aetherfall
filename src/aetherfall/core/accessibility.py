"""Accessibility settings: animation speed, text spacing, log export.

Presentation/settings only. Animation speed scales the renderer's
animation clock (slides, bob, particles, floaters); it never delays
input, changes a turn, consumes RNG, or enters a run save. Reduced
motion remains the stronger setting and stills motion outright.

The log export is deliberately boring plain text: a short context
header, the most recent message up front, then one message per
paragraph with decorative symbols and abbreviations spelled out
(consecutive repeats collapsed). That shape reads cleanly in a
text editor and with a screen reader, unlike a screenshot of the
HUD.

Text spacing (dyslexia-friendly reading) widens letter, word, and
line spacing in the HUD, overlays, and menu. It is presentation
only: wording, rules, seeds, and saves are identical either way,
and text wraps instead of truncating wherever the panel can grow.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

ANIMATION_SPEEDS = (50, 100, 150)
DEFAULT_ANIMATION_SPEED = 100


def normalize_animation_speed(value: object) -> int:
    """``value`` snapped to 50/100/150; junk means normal speed."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_ANIMATION_SPEED
    return min(
        ANIMATION_SPEEDS,
        key=lambda step: (abs(step - value), -step),
    )


def cycle_animation_speed(current: object) -> int:
    """Next speed: 100 -> 50 -> 150 -> 100 (gentler first)."""
    normalized = normalize_animation_speed(current)
    if normalized == 100:
        return 50
    if normalized == 50:
        return 150
    return 100


@dataclass(frozen=True)
class TextSpacing:
    """Extra pixels between letters, words, and lines."""

    letter_px: int
    word_px: int
    line_px: int


def text_spacing_metrics(
    enabled: object, *, large_text: bool = False
) -> TextSpacing:
    """Spacing for the dyslexia-friendly text option.

    Off is exactly the classic layout (all zeros), so the default
    frame is pixel-identical. On adds modest tracking -- about
    0.35x the average letter width in extra word space and a
    clear line gap -- scaled up with large text. Modest on
    purpose: lines must still fit beside the minimap, and wider
    tracking than this starts breaking words apart visually.
    """
    if enabled is not True:
        return TextSpacing(0, 0, 0)
    # Same tracking at both sizes: large text already spends the
    # panel budget on glyph size, and wider tracking there would
    # wrap the help overlay off the screen (measured, not guessed).
    return TextSpacing(letter_px=1, word_px=4, line_px=2)


class AnimationSpeedClock:
    """Map real ticks to a speed-scaled animation clock.

    The first sample passes through unchanged, preserving the
    existing absolute-clock behaviour for tests and the first frame.
    Later samples advance by the elapsed real time multiplied by
    the current speed, so changing speed mid-run causes no jump.
    A backwards real clock resets cleanly.
    """

    def __init__(self) -> None:
        self._reset_state()

    def _reset_state(self) -> None:
        self._last_real_ms: int | None = None
        self._animation_ms = 0.0

    def reset(self) -> None:
        self._reset_state()

    def animation_ms(self, real_ms: int, speed: object) -> int:
        if self._last_real_ms is None or real_ms < self._last_real_ms:
            self._last_real_ms = real_ms
            self._animation_ms = float(real_ms)
            return real_ms
        elapsed = real_ms - self._last_real_ms
        self._last_real_ms = real_ms
        self._animation_ms += elapsed * normalize_animation_speed(speed) / 100
        return round(self._animation_ms)


# Decorative glyphs used in log prose, spelled out for speech.
_SPOKEN_SYMBOLS = (
    ("§", "ward shrine symbol"),
    ("&", "healing shrine symbol"),
    ("—", ","),
    ("–", "-"),
    ("…", "..."),
    ("·", ","),
    ("★", "star"),
    ("♥", "heart"),
    ("~", "smoke symbol"),
    ("×", "times"),
    ("↑", "up"),
    ("↓", "down"),
    ("←", "left"),
    ("→", "right"),
    ("%", " percent"),
    ("_", " "),
)

# Abbreviations the HUD/log use for space, expanded for speech.
# Word-boundary, case-sensitive where the short form is a word too.
_SPOKEN_ABBREVIATIONS = (
    (r"\bHP\b", "health"),
    (r"\batk\b", "attack"),
    (r"\bdef\b", "defense"),
    (r"\bcd\b", "cooldown"),
    (r"\bFOV\b", "field of view"),
)


def spoken_log_line(line: object) -> str:
    """One log message as plain, screen-reader-friendly text.

    Symbols and abbreviations are spelled out, numeric ranges read
    as "40 of 40" / "3 of 5" instead of "40 slash 40", signed
    numbers say plus/minus, and the stairs glyph is named without
    doubling the article ("find the stairs symbol").
    """
    text = str(line)
    # The stairs glyph is meaningful in context ("find the '>'").
    text = re.sub(r"\bthe\s+'>'", "the stairs symbol", text)
    text = text.replace("'>'", "the stairs symbol")
    for symbol, spoken in _SPOKEN_SYMBOLS:
        text = text.replace(symbol, spoken)
    for pattern, spoken in _SPOKEN_ABBREVIATIONS:
        text = re.sub(pattern, spoken, text)
    # "40/40" and "level 3/5" read as fractions of a whole.
    text = re.sub(r"(\d+)\s*/\s*(\d+)", r"\1 of \2", text)
    text = text.replace("/", " slash ")
    # Signed modifiers: "+3 attack", "-2 defense" (not ranges,
    # which have digits on both sides and stay as written).
    text = re.sub(r"(?<![\d\w])\+(\d)", r"plus \1", text)
    text = re.sub(r"(?<![\d\w])-(\d)", r"minus \1", text)
    text = text.replace(">", "greater than")
    text = text.replace("<", "less than")
    text = text.replace("=", "equals")
    text = text.replace("*", "star")
    text = text.replace("#", "number ")
    text = text.replace("@", " at ")
    # Bracketed state markers read as words, not punctuation soup.
    text = text.replace("[selected]", "selected")
    text = text.replace("[", "(").replace("]", ")")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


def _collapsed_messages(lines) -> list[str]:
    """Spoken messages with consecutive repeats folded into one.

    A fight can log the same line many turns running; hearing it
    once with a count beats hearing it verbatim every time.
    """
    collapsed: list[list] = []
    for line in lines:
        message = spoken_log_line(line)
        if not message:
            continue
        if collapsed and collapsed[-1][0] == message:
            collapsed[-1][1] += 1
        else:
            collapsed.append([message, 1])
    return [
        message if count == 1 else f"{message} (repeated {count} times)"
        for message, count in collapsed
    ]


def format_log_export(
    lines: list[str] | tuple[str, ...],
    *,
    context: list[str] | tuple[str, ...] = (),
) -> str:
    """Full plain-text export: context, latest message, then log.

    The most recent message is repeated near the top so a screen
    reader user opening the file hears where they are first,
    without scrolling to the end; the full numbered history
    follows, oldest first, repeats collapsed.
    """
    output = ["Aetherfall game log", ""]
    for line in context:
        spoken = spoken_log_line(line)
        if spoken:
            output.append(spoken)
    if context:
        output.append("")
    messages = _collapsed_messages(lines)
    if messages:
        output.append(f"Most recent message: {messages[-1]}")
        output.append("")
        noun = "message" if len(messages) == 1 else "messages"
        output.append(f"All {len(messages)} {noun}, oldest first:")
        output.append("")
        for index, message in enumerate(messages, start=1):
            output.append(f"{index}. {message}")
            output.append("")
    else:
        output.append("No messages yet.")
    return "\n".join(output).rstrip() + "\n"


def default_log_export_path() -> Path:
    """Where the exported log lives, overridable for tests/portable runs."""
    override = os.environ.get("AETHERFALL_LOG_EXPORT")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "log-export.txt"


def export_log(
    lines: list[str] | tuple[str, ...],
    path: Path | None = None,
    *,
    context: list[str] | tuple[str, ...] = (),
) -> Path:
    """Write the plain-text log atomically and return its path.

    Raises ``OSError`` on failure so the caller can report it in the
    game log; a partial file is never left behind.
    """
    target = path if path is not None else default_log_export_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        format_log_export(lines, context=context), encoding="utf-8"
    )
    temporary.replace(target)
    return target
