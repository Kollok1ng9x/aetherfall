"""Unified settings screen rows: pure data, no pygame.

The settings overlay (F8) lists every front-end toggle in one
place with its current value and the key that changes it, so a
player never has to hunt through the help text to learn whether
lighting/motion/lore/... is on. Rows are built by ``Game`` from
its live preference attributes; this module only formats them.
Pressing a row's key while the overlay is open applies that
toggle in place (handled in ``main.handle_key``) — every toggle
is a free action, so reading or changing settings never spends
a turn.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SettingRow:
    """One settings line: label, current value, changing key.

    ``action`` is the keybinding action that changes the setting
    (``None`` for launch-only settings like language, shown for
    completeness with how to change them in ``key_text``).
    """

    label: str
    value: str
    key_text: str
    action: str | None = None

    def line(self) -> str:
        return f"{self.label:<22} {self.value:<28} [{self.key_text}]"


def on_off(value: bool) -> str:
    return "on" if value else "off"


def settings_lines(rows: list[SettingRow], footer: str) -> list[str]:
    """Overlay text: header, one line per row, footer."""
    return [
        "Settings — every toggle, current value, and its key",
        *(row.line() for row in rows),
        "Press a row's key to change it here; changes save at once.",
        footer,
    ]
