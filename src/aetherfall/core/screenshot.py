"""Screenshot destination and file naming (pure, headless).

The presentation layer owns the actual pixels (``pygame.image.save``
in ``main.py``); this module owns only *where* a screenshot lands
and *what it is called*, so the naming rules are testable without a
display. Screenshots live beside the game's other user files:
``~/.aetherfall/screenshots/`` (or the folder named by
``$AETHERFALL_SCREENSHOTS_DIR``), created on demand by the caller.

Names are timestamped and run-aware —
``aetherfall-20261231-235959-depth12.png`` — so a folder of captures
sorts chronologically and each name says how deep the run had got.
The timestamp fields are digits and dashes only, so the name is
safe on every filesystem; an existing file is never overwritten
(a ``-2``, ``-3``, ... suffix is appended instead).
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path


def default_screenshots_dir() -> Path:
    """Where screenshots land, overridable for tests/portable runs."""
    override = os.environ.get("AETHERFALL_SCREENSHOTS_DIR")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "screenshots"


def screenshot_filename(moment: datetime, depth: int) -> str:
    """The base capture name for ``moment`` at ``depth``.

    Depth is clamped at 0: the menu sits at depth 1 in game terms,
    but a caller passing a non-run depth should still get a sane,
    sanitized name rather than a negative number.
    """
    stamp = moment.strftime("%Y%m%d-%H%M%S")
    return f"aetherfall-{stamp}-depth{max(0, int(depth))}.png"


def unique_screenshot_path(
    directory: Path, moment: datetime, depth: int
) -> Path:
    """First non-existing capture path in ``directory``.

    Collisions (two captures inside the same second) gain a
    numeric suffix: ``...-depth12-2.png``, ``-3``, and so on, so a
    screenshot can never silently overwrite an earlier one.
    """
    base = screenshot_filename(moment, depth)
    candidate = directory / base
    if not candidate.exists():
        return candidate
    stem = base[: -len(".png")]
    suffix = 2
    while True:
        candidate = directory / f"{stem}-{suffix}.png"
        if not candidate.exists():
            return candidate
        suffix += 1
