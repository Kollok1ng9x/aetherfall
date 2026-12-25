# Screenshot plan

Shared shot list for itch.io, Steam, and the press kit. Screenshots
must be **real frames of the real game**: no mockups, no painted
over UI, no revealing unexplored tiles to fake a busier board, no
enemies/items placed by debug commands unless the same scene is
reachable in normal play. Cropping and clean integer scaling are
fine; stretching is not.

## The shot list (in display order)

Name files with these prefixes so the checklist tool can tick them
off:

1. `01-core-loop` — torch-lit room, hero plus 2-3 visible enemies,
   a telegraph or glowing loot visible. This is the thumbnail;
   it must read at small size.
2. `02-biome` — a later biome (Ember Halls embers, Frost Vault
   snow, or Aether Deep motes) so the descent visibly changes.
3. `03-boss` — boss floor with intro banner or named health bar
   during the fight.
4. `04-systems` — inventory/inspect/records overlay over real
   gameplay (shows depth without a wall of text).
5. `05-menu` — title menu with class and difficulty choice.
6. `06-accessibility` — colorblind palette or large-text HUD in
   play (press-kit extra; also good on itch.io).

## Capture

- Deterministic headless frame (README-style):
  `python tools/render_screenshot.py --seed 35 --steps 23`
  walks the hero through real move rules — honest fog of war,
  explored memory, and log.
- For menu/boss/overlay shots, capture the running game window
  (fullscreen F11 scales the logical frame cleanly).
- Record seed + difficulty + version for each shot in the press
  kit's screenshot README, so any shot can be reproduced.

## The resolution gap (Steam)

The native frame is **1056x848** (not 16:9). That is fine for
itch.io and the README, but Steam requires screenshots of at
least **1920x1080, 16:9**. Honest options, in order of preference:

1. Capture fullscreen on a 1920x1080 display; the scaled logical
   frame pillarboxes rather than stretches — verify the capture
   is the full 1920x1080 output, not a window crop.
2. Compose the native frame centered on a 1920x1080 canvas with a
   plain dark background matching the game's backdrop. Do not
   upscale-and-blur and imply native 1080p rendering; the shot
   still shows exactly what players see, at integer-clean scale.
3. If a future build renders a larger logical frame, re-capture
   natively and retire the composed shots.

Never stretch 1056x848 to 1920x1080 — it distorts tiles and HUD
text and misrepresents the game.

## Verify before use

```bash
python tools/screenshot_checklist.py <folder> --profile steam
python tools/screenshot_checklist.py <folder> --profile itch
python tools/screenshot_checklist.py <folder> --profile press
```

Profiles: steam = 5+ shots, each >=1920x1080 and 16:9;
itch = 3-5 shots, any size, each <=3 MB;
press = 5+ shots, each >=1280 px wide (project's own bar).
The tool reads PNG/JPEG/GIF headers with the standard library
only and exits non-zero when a profile fails.
