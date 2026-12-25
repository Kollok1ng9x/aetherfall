"""Locate bundled read-only resources (``data/`` and ``assets/``).

From a source checkout (or editable install) those directories live at
the repository root, two levels above this package. In a PyInstaller
one-file build they are extracted to ``sys._MEIPASS`` instead, and the
spec in ``packaging/aetherfall.spec`` bundles them at the same relative
paths (``data/...``, ``assets/...``), so callers can always write
``resource_root() / "data" / filename``.
"""

from __future__ import annotations

import sys
from pathlib import Path


def resource_root() -> Path:
    """Directory that contains the bundled ``data/`` and ``assets/``."""
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        return Path(bundle)
    return Path(__file__).resolve().parents[2]
