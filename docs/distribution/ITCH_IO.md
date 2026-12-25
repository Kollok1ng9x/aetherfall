# itch.io page draft

Status: **draft only — not posted.** Fields below map to itch.io's
project edit form. Re-check itch.io's creator docs before a real
submission; specs below were checked 2026-12-19.

## Title

Aetherfall

## Short description / tagline

Pick one (keep it under ~120 characters so it survives listings):

1. "A turn-based tactical roguelite. Read the telegraphs, mind the
   dark, see how deep you get."
2. "Descend a torch-lit dungeon where every ranged shot is
   telegraphed — if you die, you saw it coming."
3. "Seeded dungeons, three hero classes, five depth biomes, and a
   boss sealing the stairs every fifth floor."

## Page description (long)

> Aetherfall is a data-driven, turn-based tactical roguelite with
> procedural dungeons, built in Python with pygame-ce. Enemies and
> items live in JSON data files, so the game is moddable and the
> source is open (MIT).
>
> Descend floor by floor through five depth biomes — Stone Crypt,
> Mossy Depths, Ember Halls, Frost Vault, Aether Deep. Ranged
> enemies aim for a turn before they fire: a dashed trajectory,
> corner brackets, and a countdown pip show exactly where the shot
> will land, so breaking line of sight is a real decision, not a
> dice roll. Poison, stun, freeze, and regeneration interact in
> documented ways; traps are spotted before they spring; locked
> doors guard loot alcoves; shrines heal or ward you once. Every
> fifth floor a boss — the Aether Warden or the Pyre Tyrant —
> seals the stairs until it falls.
>
> Pick a hero class (Wanderer, Warden, Pyromancer), a difficulty
> (Story, Normal, Hard), and a seed. The same seed builds the same
> dungeon for everyone, and the daily run gives every player the
> same descent that day. Your death summary prints the seed, so a
> run can be shared and reproduced exactly.
>
> **Accessibility options:** colorblind-friendly palette, large-text
> high-contrast HUD, reduced motion, effects intensity and
> animation speed settings, brightness control, fully remappable
> keys, and a plain-text log export. Threats are communicated by
> shape, pattern, and words — never color alone.
>
> Aetherfall is in early development and changes often. Feedback
> and contributors are welcome on GitHub.

Adjust the feature list to the build actually uploaded. Do not
list unreleased features.

## Classification / metadata suggestions

- Kind of project: Downloadable (until/unless a web build exists —
  do not promise browser play).
- Genre: Role Playing / Strategy (pick what the form offers).
- Tags (suggested): roguelite, turn-based, tactical, dungeon
  crawler, procedural generation, pixel-art-adjacent only if it
  reads true, open source, singleplayer, keyboard.
- Platforms: only list OSes with a tested downloadable build.
  Source-only releases must say "requires Python 3.11+" plainly
  in the description and install instructions.
- Pricing: [DECIDE — free / pay-what-you-want / fixed].
- AI disclosure: answer itch.io's generative-AI question honestly
  for whatever build/assets are uploaded.

## Cover image

- Recommended **630x500** (315:250 ratio; 315x250 minimum;
  1260x1000 for extra sharpness). PNG/JPG/GIF, keep under 3 MB.
- Composition: title logo large and readable at 315x250, hero with
  torch glow against a dark dungeon backdrop, one or two enemy
  silhouettes. No tagline text small enough to turn to mush, no
  fake UI, no enemies that are not in the game.
- If animated: first frame must work as a still; no strobing
  (seizure-safety guidance).

## Screenshots

- **3-5 screenshots**, any size, each under 3 MB; one consistent
  size/aspect across the set. Native frames (1056x848) are fine
  for itch.io — do not upscale and claim higher resolution.
- Use the shot list in [SCREENSHOTS.md](SCREENSHOTS.md); put the
  core-loop shot first.
- Verify with:
  `python tools/screenshot_checklist.py <folder> --profile itch`

## Upload checklist (when/if launching)

- [ ] Build runs on a clean machine of each listed platform.
- [ ] Version number on page matches the uploaded build.
- [ ] Install/run instructions tested verbatim.
- [ ] Cover + 3-5 screenshots pass the checklist tool.
- [ ] Description claims match the uploaded build.
- [ ] License (MIT) and source link included.
- [ ] Support contact / feedback route decided.
- [ ] Page preview checked at listing (small cover) size.
