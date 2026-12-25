"""Web (pygbag/Pyodide) platform detection — pure, no pygame.

Under pygbag the game runs on CPython compiled to WebAssembly, where
``sys.platform`` is ``"emscripten"``.  A few desktop behaviours
must change there:

- the main loop has to yield to the browser event loop every frame
  (``await asyncio.sleep(0)``), or the tab freezes;
- ``pygame.FULLSCREEN`` is meaningless inside a canvas element (the
  browser owns fullscreen, usually via F11), so it is dropped;
- the filesystem is in-memory unless the host page mounts IDBFS, so
  saves/settings/records work during a session but do not persist
  across reloads by default.  All loaders/writers already degrade
  gracefully on ``OSError``, so nothing crashes either way.

Everything else — game rules, seeds, rendering — is identical.
"""

from __future__ import annotations

import sys

WEB_PLATFORMS = frozenset({"emscripten"})


def is_web_platform(platform: str | None = None) -> bool:
    """True when running in a browser via pygbag/Pyodide."""
    return (sys.platform if platform is None else platform) in WEB_PLATFORMS
