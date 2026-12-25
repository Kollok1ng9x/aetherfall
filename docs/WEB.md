# Aetherfall in the browser (pygbag) — feasibility notes

Status: **builds; not yet verified running in a real browser.**
Nothing here is hosted or published; this is the recipe and the
honest list of what remains unproven.

## Recipe

```sh
pip install pygbag          # build-time only; not a game dependency
python tools/build_web.py --pygbag
# -> build/web/  (index.html + .apk/.tar.gz asset bundle)
```

`tools/build_web.py` stages the game into `build/web/` in the layout
pygbag expects (generated `main.py` entry point, then the unchanged
`src/aetherfall/`, `data/`, and `assets/` trees), then runs
`python -m pygbag --build`. Serving the result needs any static host;
the generated page loads the Python/pygame-ce runtime from the
pygame-web CDN, so first load needs network access and downloads a
few MB of runtime before the game starts.

Verified 2026-12-19 with pygbag 0.9.3: staging is 75 files /
980 KiB, and `pygbag --build` completes, producing `index.html`
(12 KiB) plus a ~300 KiB asset bundle. pygbag transcodes the WAV
sound effects to OGG while packing; `SoundBank` accepts either
extension so cues still load.

## What had to change in the game (all behaviour-preserving)

- **Async main loop.** Browsers freeze a blocking loop, so the loop
  is `run_game()` (a coroutine) with `await asyncio.sleep(0)` every
  frame. Desktop `main()` is `asyncio.run(run_game())`; the pygbag
  entry point awaits `run_game()` directly.
- **Fullscreen flag dropped on web** (`core/web_platform.py`):
  inside a canvas the browser owns fullscreen. `pygame.SCALED`
  stays, so the logical size and layout are unchanged.
- **Sound extension fallback** (`.wav` then `.ogg`), above.

Everything else — rules, seeds, saves format, rendering, data files —
is the same code as desktop. The default pygame font
(`SysFont(None, ...)`) is bundled with pygame-ce, so no font files
need shipping.

## Known limits / unverified

- **Not run in a browser yet.** Input focus (click-to-focus,
  F-keys intercepted by the browser — F1/F5/F9/F11 especially),
  canvas scaling, audio unlock on first interaction, and frame
  rate all need a real-browser check before claiming it works.
  Several controls live on F-keys, so a web build may want the
  remappable bindings pointed at letter keys by default.
- **Persistence.** The Emscripten filesystem is in-memory unless
  the host page mounts IDBFS, so saves, settings, records, and
  history work within a session but are lost on reload. All
  loaders/writers already degrade gracefully, so nothing crashes;
  wiring IDBFS sync is future work if a web release happens.
- **No CLI.** The web entry starts with default options; seeds,
  classes, and palettes are chosen in-game as usual.
- **Gamepad/touch** are whatever the browser/pygame-ce web runtime
  provides — untested. The game is keyboard-first; touch devices
  would need an on-screen control scheme that does not exist.
- **Runtime CDN dependency.** The generated page pulls the runtime
  from `pygame-web.github.io`; self-hosting those files is possible
  but not set up.

## Why pygbag (not raw Pyodide)

pygbag is the pygame-ce project's own web packager: it ships a
pygame-ce build for Emscripten, handles the canvas/input/audio
bridging, and packs assets. Raw Pyodide would mean assembling all of
that by hand for no benefit.
