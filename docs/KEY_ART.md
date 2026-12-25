# Key art

All key art is generated in code from the game's own sprite tiles —
original geometry, no external art assets. Fighters are drawn once
at native 24px tile size through the real sprite path and upscaled
with nearest-neighbour, so the pixel-art silhouettes stay crisp; the
backdrop is built from the real dungeon tiles, and the title
treatment mirrors the in-game menu (layered glow, shadow, gold rule
with a center aether diamond).

## Regenerate

```sh
python tools/generate_key_art.py            # writes docs/images/key-art/
python tools/generate_key_art.py --list     # show assets without writing
python tools/generate_key_art.py --output-dir /tmp/art
```

Output is deterministic on a given machine; system-font glyph shapes
may vary slightly across systems (same caveat as the README
screenshot). Rerun and commit whenever sprites or the title change.

## Assets (`docs/images/key-art/`)

| File | Size | Use |
| --- | --- | --- |
| `icon-16.png` … `icon-512.png` | 16–512² | Favicon/taskbar (16–64), desktop/store icon (128–512). Hero before an aether diamond, gold frame; detail simplifies at ≤48px. |
| `logo.png` | 1600×520 | Transparent title wordmark + subtitle, for dark backgrounds (subtitle has a dark shadow, but it is designed for dark). |
| `capsule-main-1232x706.png` | 1232×706 | Steam main capsule size. Title only — no tagline/scores/badges. |
| `capsule-header-920x430.png` | 920×430 | Steam header capsule size. |
| `capsule-vertical-748x896.png` | 748×896 | Steam vertical capsule size. |
| `itch-cover-630x500.png` | 630×500 | itch.io cover (315:250); carries the subtitle. |

Capsule composition: hero vs the Aether Warden over a dungeon-tile
backdrop, the aether diamond center stage, title in the upper third
(stacked on the vertical capsule).

Store size specs were recorded from the distribution notes; re-check
current Steamworks/itch templates before an actual submission. This
art makes no claims beyond the shipped game — it is the game's own
sprites and title.
