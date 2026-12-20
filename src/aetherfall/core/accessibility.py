"""Accessibility settings: animation speed and plain-text log export.

Presentation/settings only. Animation speed scales the renderer's
animation clock (slides, bob, particles, floaters); it never delays
input, changes a turn, consumes RNG, or enters a run save. Reduced
motion remains the stronger setting and stills motion outright.

The log export is deliberately boring plain text: a short context
header, then one message per paragraph with decorative symbols
spelled out. That shape reads cleanly in a text editor and with a
screen reader, unlike a screenshot of the HUD.
"""

from __future__ import annotations

import os
import re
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


class AnimationSpeedClock:
    """Map real ticks to a speed-scaled animation clock.

    The first sample passes through unchanged, preserving the
    existing absolute-clock behaviour for tests and the first frame.
    Later samples advance by the elapsed real time multiplied by
    the current speed, so changing speed mid-run causes no jump.
    A backwards real clock resets cleanly.
    """

    def __init__(self) -> None:
        self._last_real_ms: int | None = None
        self._animation_ms = 0.0

    def reset(self) -> None:
        self.__init__()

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
)


def spoken_log_line(line: object) -> str:
    """One log message as plain, screen-reader-friendly text."""
    text = str(line)
    for symbol, spoken in _SPOKEN_SYMBOLS:
        text = text.replace(symbol, spoken)
    # The stairs glyph is meaningful in context ("find the '>'").
    text = text.replace("'>'", "the stairs symbol")
    text = text.replace(">", "greater than")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    return text


def format_log_export(
    lines: list[str] | tuple[str, ...],
    *,
    context: list[str] | tuple[str, ...] = (),
) -> str:
    """Full plain-text export: context header, then numbered log."""
    output = ["Aetherfall game log", ""]
    for line in context:
        spoken = spoken_log_line(line)
        if spoken:
            output.append(spoken)
    if context:
        output.append("")
    output.extend(["Messages, oldest first:", ""])
    messages = [spoken_log_line(line) for line in lines]
    messages = [message for message in messages if message]
    if not messages:
        output.append("No messages yet.")
    else:
        for index, message in enumerate(messages, start=1):
            output.append(f"{index}. {message}")
            output.append("")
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
