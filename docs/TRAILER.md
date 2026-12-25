# Trailer / GIF capture

`tools/capture_trailer.py` renders a short trailer from scripted demo
runs through the real game — no screen recording, no staged reveals
beyond choosing which floor a shot starts on.

```bash
python tools/capture_trailer.py                  # build/trailer/aetherfall.gif
python tools/capture_trailer.py --mp4 --frames   # + MP4 + PNG frame sequence
python tools/capture_trailer.py --shot-list      # print the shot list
python tools/capture_trailer.py --seed 35 --scale 1.0 --fps 12
```

Defaults: seed 1234, 10 fps, half scale (528×424), 120 frames / 12 s.
Reference sizes at the defaults (seed 1234): GIF ≈ 1.40 MB,
MP4 ≈ 0.19 MB, PNG sequence ≈ 4.80 MB total.

## Shot list

| # | Shot | What it shows | Staging |
|---|------|---------------|---------|
| 1 | title | Title menu over the animated backdrop | `Game(choosing_difficulty=True)`, held frames |
| 2 | intro | Lore intro page | `Game(show_intro=True)`, held frames |
| 3 | explore | Torchlight, FOV, explored memory, minimap | Walk toward the stairs via `player_move` (astar route) |
| 4 | combat | Telegraphs, hit feedback, floating numbers | Same run; bot moves to nearest visible enemy, bump-attacks |
| 5 | biome | Mossy Depths dressing/particles | Staged depth-3 floor, then walk toward the stairs |
| 6 | boss | Sealed stairs, boss bar, telegraphed aim | Staged depth-5 floor, then walk/fight toward the boss |

Movement and combat always go through the real rules, so field of
view, explored memory, and the log are what a player would see. The
biome/boss shots only stage the starting depth; generation and rules
on those floors are untouched.

## Determinism

Fixed seed, fixed animation-clock steps, dummy SDL drivers: the same
seed/options produce a byte-identical GIF on the same machine. Font
rendering may differ slightly across systems (same caveat as
`tools/render_screenshot.py`).

## Formats

- **GIF** — written by a small dependency-free GIF89a encoder in the
  tool (uniform 3-3-2 palette), looping forever. No Pillow needed.
  The palette is lossy; for store pages prefer the MP4 or PNG frames.
- **MP4** — H.264/yuv420p via `ffmpeg` when it is on PATH. Without
  ffmpeg the tool says so and still writes the GIF/frames.
- **PNG frames** — `frame-0000.png` … for editing in external tools.

Nothing here posts or uploads anything; outputs land in
`build/trailer/` (or `--output-dir`) for a human to review first.
