# Aetherfall

[![CI](https://github.com/Kollok1ng9x/aetherfall/actions/workflows/ci.yml/badge.svg)](https://github.com/Kollok1ng9x/aetherfall/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)

A data-driven, turn-based tactical roguelite with procedural dungeons,
built in Python with [pygame-ce](https://pyga.me/). Enemies and items live
in JSON data files, so contributors can add content without touching
engine code.

> Status: early development (v0.58.0). Descend floor by floor, fight what
> lives in the dark, and see how deep you get before you fall.

![Aetherfall gameplay: the hero in a torch-lit room with cave bats, a venom viper, and wall torches, explored corridors dimmed behind, HUD and minimap below](docs/images/aetherfall.png)

*A real in-play frame, not a mockup: seed 35 on Normal, after the hero
walked 23 moves toward the stairs through the normal move rules.
Bright tiles are in view (torch-lit, pseudo-3D walls), dimmed tiles are
explored memory, and black tiles are still unseen. Regenerate it with
`python tools/render_screenshot.py --seed 35 --steps 23` — the tool
renders headlessly with a fixed animation clock, so the frame is
deterministic.*

## New here? Start contributing

New contributors are very welcome, and first pull requests are
actively looked after:

- Pick a [good first issue](https://github.com/Kollok1ng9x/aetherfall/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
  — small, self-contained tasks with acceptance criteria and file
  pointers. Many are data-only: a new enemy in `data/enemies.json` or
  an item in `data/items.json` needs no engine code.
- **Claim it by commenting on the issue.** The issue is then reserved
  for you for 7 days (longer if you're making progress), and nobody
  else — including automated development cycles — will implement or
  duplicate it meanwhile.
- [CONTRIBUTING.md](CONTRIBUTING.md) walks through setup, running the
  game and tests, and opening the pull request. Everyone here follows
  the [Code of Conduct](CODE_OF_CONDUCT.md).

## Features

- Seeded procedural dungeon generation (same seed, same dungeon):
  launch with `aetherfall --seed 1234` or press **S** on the
  difficulty menu to enter a seed, so a shared death-summary seed
  with the same difficulty reproduces the exact run. The active seed
  is shown on the menu, in the opening log, and in the HUD; invalid
  seeds are rejected with a readable message and a random seed is
  used instead
- **Daily run:** press **D** on the difficulty menu (or launch with
  `aetherfall --daily`, which overrides `--seed`) to play today's
  shared seed — the current date as `YYYYMMDD` (2026-12-19 →
  `20261219`), so everyone gets the same dungeon that day. The menu,
  opening log, and HUD name it `Daily seed: YYYYMMDD`; entering a
  seed manually or restarting randomly clears the daily flag, and a
  saved daily run still names itself daily when loaded. The death
  summary and past-runs history record the seed like any other, so a
  daily run can be reproduced later by entering its seed. The
  end-of-run summary names a daily run with its date, and the
  records screen shows today's daily status (not attempted yet,
  best depth, or victory) beside the per-date daily bests. The date
  is the player's local date, so time zones can put players on
  different dailies
- **Weekly challenge:** press **W** on the difficulty menu (or
  launch with `aetherfall --weekly`, which overrides `--seed`;
  `--daily` wins if both are given) to play this week's shared
  seed — the ISO year and week as `YYYYWW` (2026-12-31 →
  `202653`), so everyone gets the same dungeon all week. Each
  week also carries one rotating challenge modifier, the same
  for everyone that week: a blood moon on every floor, every
  floor cursed, darkness on every floor, double gold drops,
  half-strength potions, or an extra enemy per room — each one
  reuses an existing system. The menu, opening log, and HUD name
  it `Weekly seed: YYYYWW`; entering a seed manually or
  restarting randomly clears the weekly flag, and a saved weekly
  run still names itself weekly when loaded. The end-of-run
  summary names a weekly run with its week, and the records
  screen shows this week's weekly status (not attempted yet,
  best depth, or victory) beside the per-week weekly bests. A
  run is never both daily and weekly; like the daily, a weekly
  run may still be an ascension or ironman run, and never an
  arena attempt
- **Ironman mode:** any run can be flagged ironman on the menu
  (**B**) or with `--ironman` for real stakes: a successful load
  consumes the save (the file is deleted as the run loads, so it
  can never be re-loaded), the run's end deletes any save it still
  has, and death is final. In return the run's score counts
  double, the summary marks it Ironman, and the records screen
  keeps a per-difficulty Ironman best
- Field-of-view with fog of war: unseen tiles are hidden, explored tiles
  are remembered and dimmed (recursive shadowcasting)
- Endless dungeon levels: find the stairs (`>`), descend, and face
  tougher, higher-tier enemies the deeper you go
- **Depth biomes:** the descent changes place every two floors —
  Stone Crypt (1–2), Mossy Depths (3–4), Ember Halls (5–6), Frost
  Vault (7–8), Aether Deep (9–10), then deeper still. Floor and
  wall tiles take a mild per-biome tint with accent speckles (moss,
  embers, ice, aether) in the sprites renderer, explored memory
  included; the opening and descend log lines name the biome and
  the help overlay shows the current one, so the theme is never
  color alone. Fighter, item, trap, shrine, and marker colors are
  never tinted, the shapes fallback stays flat and unchanged, and
  because the biome derives from depth alone, seeds, spawns, and
  saves are untouched — a pre-0.18.0 save loads with the right theme
- 17 enemy types — cave bats, goblins, slimes, skeleton archers,
  cultists, ember imps (telegraphed ranged poison), venom vipers
  (tier 2; fast, fragile melee poison strikers that must close to
  bite and die in two hits), thornback beetles (tier 2; slow and
  well armored), murk splitters (tier 2; burst into two smaller
  copies when killed), frost wraiths
  (tier 3; telegraphed ranged freeze), obsidian golems, bulwark
  knights (tier 3; slow, behind a 10-point shield), rift callers
  (tier 3; fragile ranged casters that call cave bats) and four
  bosses: the Aether Warden, the Pyre Tyrant, the Rime Revenant and
  the final boss, the Null Sovereign — defined in `data/enemies.json`
- Ranged combat with line of sight: skeleton archers **aim for a turn**
  (line, `!` marker, log warning) before firing, so you can break their
  line of sight, close in, or shoot first with your own bow. **F** is a
  quick shot; **Tab** enters manual targeting (aiming enemies suggested
  first), Tab cycles, F confirms, and Esc cancels for free. Arrows are
  limited; bundles drop in the dungeon
- Poison, regeneration, stun, and frozen status effects
  (`data/status_effects.json`): slime bites and poison-tipped arrows
  inflict poison; regeneration potions (**E**) heal over time;
  cultist hits and stun bombs (**G**, Tab-targetable) make the victim
  lose exactly its next action and drop any held aim; frost bombs
  (**X**, Tab-targetable, guaranteed spawn from level 3) freeze the
  victim for two actions — but any damage (a hit, a trap, a poison
  tick) shatters the ice early. Regeneration ticks before poison,
  turn-skips are consumed after both, and recovering grants one turn
  of immunity so nobody can be stun/freeze-locked. Frost
  wraiths turn frozen against you with telegraphed ranged shots
  (aim for a turn first, like archers), so breaking line of sight
  is the counterplay. The HUD names every effect and remaining
  turns, and health potions cure poison
- **Locked doors and keys:** from level 2, one locked door per floor
  guards a loot alcove (greater health potion, or an elixir deeper
  down), and a brass key is guaranteed to spawn on the reachable
  part of the floor. Walk into the door with the key to unlock it
  (the key is spent); without one, bumping it costs no turn. The
  alcove is a dead end, so the stairs never need the key. Doors
  render distinctly in both renderers and mark on the minimap once
  explored; the HUD shows your key count
- **Inventory and help overlays:** press **I** (remappable
  `inventory` action) to inspect carried items with counts and
  what each one does (heal amount, status inflicted/cured,
  key/blink/bomb rules — built from `data/items.json`), plus
  equipped armor/weapon and active statuses. Press **F1**
  (remappable `help` action; **H** stays heal's classic alternate)
  for the active keybindings and core rules (goal, boss seal,
  locked doors, traps, healing and ward shrines, statuses). Both are free
  actions on the difficulty menu and in game, never spend a turn or
  waste a stunned/frozen recovery, close with Esc or the same key,
  and fit the window in large-text mode
- **Large-text HUD:** press **T** on the difficulty menu or in game
  (remappable `large_text` action), or launch with `--large-text`
  (`--no-large-text` turns it off), for a larger bold high-contrast
  HUD/log with a compact layout that still fits beside the minimap.
  The choice persists in `~/.aetherfall/settings.json` alongside the
  palette
- **Fullscreen toggle:** press **F11** anywhere — difficulty menu,
  seed entry, an open overlay, or in game — or launch with
  `--fullscreen` (`--windowed` starts windowed), to switch between
  windowed and fullscreen without restarting the run. The logical
  window size is scaled (`pygame.SCALED`), so the HUD, overlays, and
  minimap render identically in both modes, including large text.
  It is a free action, the menu and HUD always name the state, and
  the choice persists in `~/.aetherfall/settings.json` alongside the
  palette, large-text, and mute settings (each preserves the
  others; a corrupt settings file means windowed)
- **Pseudo-3D depth, torch lighting, and animation:** the sprites
  renderer extrudes walls inside their tile (lit top face, brick
  front face above known floor, shaded side), bevels floors, and
  casts soft drop shadows under fighters, items, and shrines, with
  entities depth-sorted back-to-front — rooms read as raised
  blocks under one upper-left light, at the same 24px tile size.
  A radial torch falloff brightens tiles near the hero and dims
  toward the field-of-view edge under a subtle vignette (explored
  memory is never brightened; telegraphs and markers draw above
  the lighting); press **F2** (remappable `lighting` action) or
  launch with `--no-lighting` to turn it off. Fighters bob gently,
  lunge/recoil with a hit flash and floating damage/heal numbers,
  and leave a brief fading ghost on death; press **F3**
  (remappable `reduced_motion` action) or launch with
  `--reduced-motion` to still the animation. Both choices persist
  in `~/.aetherfall/settings.json`, both are free actions named on
  the menu, and everything is rendering-only — rules, field of
  view, saves, and seed determinism are unchanged. Movement and
  combat have juice, too (0.19.0): hero and enemies slide between
  tiles over ~120ms instead of teleporting (a new move mid-slide
  retargets smoothly, so input never waits on animation; blinks,
  descending, and loading still appear instantly), attackers lunge
  and struck fighters flash with a ring plus a floating `-N`/`+N`
  number (capped at eight at once, larger in large-text mode), and
  hero damage briefly shakes the board — never the HUD — by a few
  decaying pixels. F3 reduced motion stills slides, lunge, shake,
  and rising numbers (numbers appear statically and fade; the
  flash remains), and the shapes fallback
  (`AETHERFALL_RENDERER=shapes`) keeps flat tiles and no lighting
  but shares the same slide/lunge/flash/numbers, so combat reads
  identically in both renderers and both palettes. The light lives, too (0.16.0): a
  subtle deterministic flicker and warm tint pool around the hero
  (view-edge tiles never get dimmer than the steady falloff),
  decorative wall torches hang on some wall faces with small
  local light pools (explored tiles only, dimmed from memory,
  never revealing unseen layout), and small particle bursts mark
  deaths, shrine use, and descending — F2 turns the lighting and
  flicker off, F3 reduced motion stills flicker, flames, and
  bursts, and the shapes fallback shows a `*` glyph for torches
  and stays otherwise static. Stone & glow (0.20.0): floors and
  walls have deterministic per-tile texture variants — cracks,
  pebbles, flagstone seams, chipped wall tops, a darker brick —
  shaded from the tile color so biome tints, torch light, and
  dimmed memory carry through; visible items, stairs, and ready
  shrines sit in a soft pulsing glow (steady under F3, never drawn
  from memory, so nothing unseen is revealed); menu/overlay/death
  panels are beveled with corner rivets; and the HUD gains an HP
  bar under the minimap beside the numeric `HP n/max` text (fill
  level and quarter ticks read by position, never color alone).
  Ambient depth (0.21.0): floor tiles darken toward neighbouring
  walls you have already explored (ambient occlusion, deeper in
  corners where two walls meet, capped so wall-adjacent traps,
  doors, and items stay readable, and never toward an unseen wall
  so shading cannot leak layout), and faint dust motes drift in
  your torchlight on visible tiles only (F3 stills them in place;
  F2 lighting off removes them; shapes stays flat). Telegraph
  clarity + biome atmosphere (0.22.0): telegraphed shots now draw
  above lighting and glow as a dashed marching trajectory with a
  dark underlay, corner brackets on the archer and on you, a
  hatched danger zone on your tile, a backed `!` marker, and
  countdown pips for the turns until it fires — shape and pattern
  first, palette color second, identical in both renderers and
  both palettes, pulsing at 1Hz (steady under F3). Each depth
  biome also breathes: spores drift in the Mossy Depths, embers
  rise in the Ember Halls, snow sifts in the Frost Vault, and
  aether motes swirl in the Aether Deep (the Stone Crypt keeps its
  dust), under a subtle per-biome color grade capped so threats
  stay plainly visible; particles sit below entities and markers,
  show only on visible tiles with lighting on, and still under F3.
  Juice & clarity (0.23.0): impactful hits land with a brief
  hit-stop freeze and scaled flash/shake, tunable with **F4**
  effects intensity (100/50/0%, `--effects-intensity`, saved;
  F3 reduced motion overrides to 0); **F6** cycles brightness
  (dim/normal/bright/vivid, `--brightness`, saved) over the torch
  falloff and vignette with a hard ambient floor so visible
  threats never wash out. Sprites gain palette-derived shading,
  glints, and per-type detail in both palettes; the title menu
  and death screen get glow, drifting particles, row panels, and
  a header rule; dropping to low HP pulses a red-edged vignette
  (steady under F3) and pickups sparkle. Status effects show
  duration pips and the inspect overlay names each enemy's
  intent (aiming, hunting, fleeing) in words, not color alone.
  Depth & motion (0.24.0): movement glides ease in and out over
  ~120ms (double-steps glide as one, blinks snap, F3 reduced
  motion is instant; logical tiles, rules, and saves never see
  the glide). The minimap is a framed panel with a biome-tinted
  border and shape-first markers — hero diamond, stairs chevron,
  door square, shrine triangles, boss star — explored tiles only.
  Rooms gain character: solid pillars as cover in larger rooms
  (never sealing off progress), an open 2x2 vault alcove holding
  a bonus item, and walkable biome decor (rubble, puddles, ember
  cracks, ice, crystals) that is dressing, never a hazard. Boss
  floors now alternate two bosses: the Aether Warden and the new
  **Pyre Tyrant** — slower, harder-hitting, better armored, its
  attacks stun instead of poison — each sealing the stairs until
  defeated. Shrines, boss seals, and dropping to low HP get
  their own procedural sound cues with volume scaling, corrupt
  save files fail gracefully with a readable error instead of
  crashing, and a sync-tested [bestiary](docs/ENEMIES.md) lists
  every enemy's base stats.
  Classes & omens (0.25.0): pick a hero class at run start —
  Wanderer (the classic hero, unchanged), Warden (tougher,
  softer hits, fewer arrows), or Pyromancer (harder ember
  arrows, deeper pack, fragile) — with per-class best-run
  records; the same seed builds the same dungeon for every
  class. From level 2, some floors roll a depth event (never
  on boss floors): darkness shrinks your sight, rich veins add
  bonus non-healing loot, haunted floors breed earlier,
  likelier elites, and quiet floors spawn fewer enemies.
  New traps join deeper floors: dart, alarm (wakes the floor),
  and teleport. The title screen sits over an animated
  dungeon-silhouette backdrop with flickering torches and
  drifting fog, hits from the side flash a shape-first
  damage-direction chevron at the board edge, and defeated
  enemies dissolve into blocks and drifting chunks instead of
  popping away.
  Bosses & story (0.26.0): first sighting a boss raises an intro
  banner and a named health bar with segment pips that tracks the
  fight; newly revealed enemies rise in with a spawn-in reveal
  (scale/alpha/glow ring, shape-first in the fallback renderer)
  instead of popping in. Lore and flavor text — an intro page,
  biome lines on descend, boss taunts, item flavor, death
  epitaphs — in English or pt-BR (`--lang pt`, **F7** reads the
  lore page, `--no-lore` silences it). Accessibility: animation
  speed 50/100/150% (**F10**, `--animation-speed`), a plain-text
  log export (**Menu**) for screen readers and bug reports, and a
  remappable fullscreen action (F11 always works as fallback).
  A headless balance simulator (`tools/balance_sim.py`) auto-plays
  cautious/aggressive bot policies for tuning.
  Learn & fight (0.27.0): a guided first-run tutorial floor teaches
  move/attack/potion/stairs in a scripted safe room (Esc skips,
  replayable from the menu). Hero abilities — **O** then a direction
  dashes two tiles (telegraphed shots and armed darts miss you that
  phase) and **;** whirlwinds every adjacent enemy — cost a turn on
  success, fail free, and show cooldown pips in the HUD. Elites now
  roll one affix (Vampiric/Thorned/Swift/Armored/Explosive) named in
  their title, badged by shape on the elite ring, and explained in
  inspect; affixed elites trade part of the plain elite bonus, so
  Normal is not harder overall. Explosive corpses telegraph their
  blast with hatching, brackets, and countdown pips.
  Living dungeon (0.28.0): biome/depth floor and wall decals
  (cracks, moss, scorch, frost, runes) that never hide
  telegraphs; movement glow trails and brighter dash
  afterimages; sprite animation pass 2 — per-species walk
  gaits, attack arcs with impact sparks, boss intro ring/rays/
  name plate, per-species death chunks; and a polished
  victory/death end screen with animated banner, framed run
  summary, and drifting embers. All presentation-only:
  deterministic rules, seeds, and saves are unchanged, and
  reduced motion / effects intensity calm every new effect.
  Dressed rooms & cloth (0.29.0): rooms gain hash-placed rugs,
  wall banners, and pooled floor patches (explored tiles only,
  always under entities and telegraphs); the hero wears a
  verlet cloak ribbon that lags glides, streams on dashes, and
  sways at idle; and visible wall torches/grates cast soft
  diagonal light shafts with dust motes, clipped at unseen or
  solid tiles. Presentation-only again — rules, seeds, and
  saves unchanged; reduced motion stills/dampens the motion,
  effects intensity 0 removes cloak and shafts, and the
  shapes/high-contrast modes skip decor and shafts.
  Ground & shadow (0.30.0): fighters cast dynamic soft shadows
  steered by the nearest visible torches/grates and the hero's
  torchlight (boss/elite shadows scale up; intensity 0, lighting
  off, shapes, and high-contrast keep the classic fixed drop
  shadow); visible steps leave fading footprint/scuff trails in
  the biome's ground material (boot/claw/dash silhouettes, only
  on currently visible tiles so unseen movement never shows);
  and damp floor tiles pool into puddles/sheen by biome and
  depth, smearing hero/enemy/torch light downward as broken
  specular reflection streaks. Presentation-only — rules,
  seeds, and saves unchanged; reduced motion stills/steps the
  motion and effects intensity 0 removes trails and sheen.
  Atmosphere & descent (0.31.0): visible wall torches trail soft
  smoke wisps up the wall face; elites and bosses stand in
  pulsing ground auras whose shape counts their tier (elite
  diamond, boss double octagon); floor loot raises a rarity
  beam with a tier-shaped ground ring and rising sparkles;
  slain enemies dissolve into drifting motes; and taking the
  stairs plays a short iris descent transition with a
  depth/biome banner (any key skips it). Presentation-only —
  rules, seeds, and saves unchanged; reduced motion stills or
  fades the motion and effects intensity 0 removes it.
  Depth & glow (0.32.0): the unexplored dark beyond the walls
  holds two parallax layers of faint distant architecture that
  shift a few pixels against the hero (clipped to unexplored
  tiles, so it never reveals layout); torches, items, shrines,
  stairs, and magic spill wide soft bloom halos with a smoother
  vignette feather; and each hero class (Wanderer, Warden,
  Pyromancer, Shadow-ready) has its own sprite silhouette,
  cloak tint/hem, headwear, emblem, and signature weapon, with
  a shape-coded class badge in shapes mode. Balance pass 3
  gives the Pyromancer +2 max HP (34 to 36) from bot evidence
  in `docs/BALANCE.md`. Presentation-only visuals — rules,
  seeds, and saves unchanged; reduced motion stills the motion
  and effects intensity 0 removes parallax and bloom.
  Clearer start, real progression (0.33.0): the start menu now
  reads top-to-bottom as STEP 1 choose your hero, STEP 2 choose
  difficulty, STEP 3 press Enter to start — with arrow-key
  navigation and a visible cursor, a plain-English description
  under each class and difficulty, a short HOW TO PLAY block
  (goal, movement, combat) on the menu itself, and secondary
  options grouped under MORE OPTIONS; every old shortcut key
  still works. Kills now grant XP by enemy tier (elites double,
  bosses a large chunk), and leveling up grows the hero (+max
  HP, with attack/defense gains on a fixed schedule) and raises
  their hunter rank — E, D, C, B, A, S — shown in the HUD next
  to the level with an XP progress bar. A slain boss leaves a
  chest on its tile holding a guaranteed weapon or armor piece
  (tier scales with depth) plus consumables and arrows. XP, level, rank, and chest state are additive
  save fields; older saves load at level 1 with 0 XP.
  Clean HUD, visible leveling (0.34.0): the in-game HUD is
  now three lines — floor/hero/HP, the essentials (arrows,
  potions, keys, abilities), and a short controls reminder —
  with a fourth line appearing only while you are aiming.
  Settings states, gear details, and the full controls list
  moved to the places they belong: the start menu, the
  inventory/items overlay, and F1 help. The minimap column
  always shows the HP bar and the XP bar (level + rank)
  underneath it, at both text sizes, and leveling now
  announces itself in the moment: kills pop a "+N XP"
  floater over the hero, and a level-up (or rank-up) raises
  a banner naming the new level, rank, and stat gains.
  Presentation only — rules, seeds, and saves unchanged.
  The big backlog release (0.36.0): eight batches of features
  landed at once — richer presentation (crit pops, weather,
  puddle ripples, boss intros, ambient music and enemy voice
  cues), long-term systems (achievements, talents, relics,
  starting perks, ascension tiers, run stats, a local
  leaderboard), a wave of content (smarter and stranger
  enemies, a third boss plus the Null Sovereign final boss
  at depth 20, biome mechanics, secret rooms, crafting, a
  forge, merchants, campfires, god shrines, NPC errands,
  floor quests, and a five-beat main quest), new ways
  to play (arena mode, endless mode, daily challenges, a
  speedrun timer, run replays, hotseat co-op for two
  heroes, seasonal festivals, wild-magic scroll surges, a
  fourth hero class — the Shadow — a fifth — the
  Stormcaller, whose bow and melee kills arc chain lightning
  to a nearby foe — and an aether sprite
  companion who follows, zaps, and hints), platform and
  accessibility work (a settings screen, gamepad and touch
  controls, UI scaling, contextual tutorial hints, save
  slots with migration backups, and profile export/import),
  full Portuguese and Spanish localization, and a tooling
  wave (fuzz and test hardening, a performance pass, a
  player guide and lifetime codex, data-dir modding,
  PyInstaller packaging, Steam distribution prep, a trailer
  capture tool, and a web-build feasibility staging tool).
  Every system is saved additively; older saves load
  unchanged. Two backlog branches were deferred rather than
  merged: the minimap legend polish (built on a superseded
  minimap renderer) and the dynamic-music reimplementation
  (a wholesale replacement of the merged ambient-music
  system, saved for a dedicated decision).
- **Mute toggle:** press **M** on the difficulty menu or in game
  (remappable `mute` action), or launch with `--mute`
  (`--no-mute` turns sound back on), to silence the procedural
  sound effects. It is a free action, the menu and HUD always name
  the sound state, and the choice persists in
  `~/.aetherfall/settings.json` alongside the palette and
  large-text settings (each preserves the others; a corrupt
  settings file means sound on)
- **Enemy inspection (look mode):** press **L** (remappable
  `inspect` action) for a free-action overlay naming one visible
  enemy — HP, attack/defense, speed, distance, ranged profile,
  status-on-hit, elite/boss state, aiming, and active statuses,
  built from `data/enemies.json`/`data/status_effects.json`.
  Press **L** again to cycle through the enemies you can see
  (aiming first, then nearest); Esc closes. Enemies outside your
  field of view are never revealed, and inspecting never spends
  a turn
- Health potions and stronger brews defined in `data/items.json`;
  pick them up by walking over them, drink healing potions with **Q**
  and regeneration potions with **E**
- Data-driven armor (leather, chainmail, plate): walk over armor to
  equip it in the single armor slot when it beats what you wear —
  equal or worse armor stays on the floor, and replaced armor drops
  where you stand. The bonus adds to base defense against melee and
  ranged hits (minimum 1 damage); the HUD shows armor and total
  defense
- Data-driven melee weapons (dagger, sword, axe): walk over a weapon
  to equip it in the single weapon slot when it beats what you wield —
  equal or worse weapons stay on the floor, and replaced weapons drop
  where you stand. The bonus adds to melee attack only (bow damage is
  unchanged); the HUD shows weapon and total attack, and the hero
  sprite shows the equipped tier
- Run summary on death: difficulty, depth reached, turns survived,
  enemies defeated, and the run seed (share it to reproduce the run),
  shown in the log and HUD, plus one copy-friendly line —
  `Aetherfall 0.18.0 | Normal | seed 1234 | depth 4 | 9 kills |
  37 turns | fallen` — as the last log line, the HUD effects line,
  and the middle of a centered death banner, matching the
  past-runs history entry field for field
- **Best-run records:** the best finished run per difficulty (deepest
  level, then most kills) is kept in `~/.aetherfall/records.json`
  (or `$AETHERFALL_RECORDS`), updated on death only when beaten,
  shown on the difficulty menu, and noted in the death summary
  ("New best depth on Hard!"). A corrupt records file never crashes
  the game
- **Past-runs history:** every finished run (difficulty, depth,
  kills, turns, seed, date, outcome) is appended to
  `~/.aetherfall/history.json` (or `$AETHERFALL_HISTORY`), beside
  the best-run records, capped at the last 20 runs, newest first,
  written atomically so a crash cannot corrupt it. Press **P**
  (remappable `records` action) on the menu or in game for a
  free-action records overlay with the best runs and recent
  history; a corrupt or missing history never breaks the menu or
  a run
- **Trap tiles:** hidden spike traps (flat damage) and snare traps
  (stun) from `data/traps.json`, placed deterministically each floor
  away from the entrance, stairs, and spawns. Step next to one to
  spot it — then walk around it, because revealed traps still spring
  if stepped on. Each trap triggers once; revealed traps stay marked
  on the board and minimap (live vs spent)
- **Healing shrines:** from level 2, about half of floors hold one
  shrine (`&`, tuned in `data/shrines.json`), placed deterministically
  on a reachable tile that replaces nothing — never the stairs, spawn,
  a locked-door alcove, a trap, an enemy, or an item; on boss floors
  it sits outside the boss room. Step onto it while hurt to restore
  40% of max HP once (the move is the turn, so enemies still act);
  at full HP it stays ready, and a spent shrine is ordinary floor.
  It cures no status, enemies path over it without using it, blink
  scrolls never land on it, and once explored it marks on the
  minimap and in the HUD (ready vs spent) in both renderers and
  palettes
- **Ward shrines:** a second shrine kind (`§`, tuned in
  `data/shrines.json`): from level 2, about 35% of floors hold one,
  placed after the healing shrine under the same exclusions, so it
  never shifts a seed's layout, spawns, or healing shrine. Step
  onto it to clear poison, stun, and frozen (never regeneration)
  and steady yourself against stun/freeze for 3 turns, once (the
  move is the turn); with nothing to clear while already steadied
  it stays ready, and a spent ward shrine is ordinary floor.
  Enemies path over it without using it, blink scrolls never land
  on it, and once explored it marks on the minimap (inverted
  triangle) and in the HUD as `WARD § READY`/`SPENT`, distinct
  from the healing shrine, in both renderers and palettes
- **Colorblind-friendly palette:** press **C** on the difficulty
  menu or in game (remappable `palette` action), or launch with
  `aetherfall --palette colorblind`. Hero, every enemy type, items,
  traps, healing and ward shrines, status markers, boss/target/elite markers,
  and the minimap switch to an Okabe–Ito style set distinguishable by
  hue and brightness, on top of the silhouettes/glyphs/labels that
  never rely on color alone — in both renderers. The choice persists
  in `~/.aetherfall/settings.json` (or `$AETHERFALL_SETTINGS`); the
  menu and HUD always name the active palette
- **Blink scrolls:** a data-driven consumable (`data/items.json`,
  guaranteed spawn from level 2). Press **B** (remappable `blink`
  action) to teleport to a random *visible* floor tile — never a
  wall, the stairs, an enemy, a trap, a floor item, or a shrine
  (healing or ward), so it never springs a trap, silently picks
  up equipment, or spends a shrine. It costs the scroll and a turn;
  with nowhere legal to blink to it fizzles and neither is spent.
  The HUD shows your scroll count
- **Elite enemies:** from level 3, each enemy has a small (12%,
  `data/elites.json`) deterministic chance to spawn elite — double
  HP, +2 melee/ranged attack, an `Elite` name prefix, and a star
  marker in both renderers. Defeating one always drops a health
  potion. The boss is never elite, and elite rolls never change a
  seed's layout, spawns, items, or traps
- Sprite tiles drawn in code (original geometry, no art assets):
  hero, every enemy, the boss, items, stairs, doors, traps, and
  healing/ward shrines have distinct silhouettes, with
  target/boss/status markers on top. Set
  `AETHERFALL_RENDERER=shapes` for the original colored-shapes look;
  sprite failures fall back to shapes automatically
- **Smoke bombs:** a data-driven consumable (`data/items.json`,
  `smoke_turns: 3`, guaranteed spawn from level 2 and part of the
  boss reward). Press **V** (remappable `smoke` action) to set one
  off: it costs the bomb and a turn, cancels every enemy's held
  aim/telegraph at once (boss included), and ranged enemies cannot
  acquire aim for the next 3 enemy phases (counting the one right
  after use) — they must close in and fight melee instead, which
  smoke never blocks. The HUD names the bomb count and remaining
  smoke turns; using another bomb refreshes the smoke rather than
  stacking it, and with no bombs nothing is spent
- Every fifth level, the **Aether Warden** boss guards the stairs near
  their room. Its ward seals the stairs until it falls; defeating it
  grants a greater health potion, a regeneration potion, a stun bomb,
  a frost bomb, a smoke bomb, and arrows
- Save/load a run with **F5**/**F9** (versioned JSON at
  `~/.aetherfall/savegame.json`, or `$AETHERFALL_SAVE_PATH`)
- **Remappable controls:** override any action in
  `~/.aetherfall/keybindings.json` (or `$AETHERFALL_KEYBINDINGS`),
  e.g. `{"shoot": "j", "heal": ["u", "h"]}`. Unknown actions/keys
  and duplicates are reported in the log and ignored — defaults stay
  in place, so a bad config can never leave you unbound. The HUD
  always shows the active bindings. Gamepad buttons remap in the
  same file's `"gamepad"` section (button names or numbers; pad
  movement stays fixed)
- **Difficulty settings:** pick Story, Normal, or Hard at run start
  (keys **1/2/3**; Enter/Esc starts Normal; **S** enters a seed).
  The menu also shows your best run on each difficulty. Difficulty scales enemy
  base stats and growth, extra spawns, healing-potion availability,
  descend healing, and boss growth through one documented table
  (`src/aetherfall/core/difficulty.py`). Story is the gentle
  on-ramp; Normal is the intended challenge — since 0.13.0 its
  early floors bite (flat enemy bonuses from level 1, extra
  spawns from level 2; it is no longer the pre-0.13.0 "classic"
  balance a playtest found too easy) — and Hard is distinctly
  harder again (extra spawns from level 1). The numbers are
  validated by the deterministic simulation in
  `tools/balance_sim.py`. The HUD shows the difficulty and saves
  preserve it
- **Hero classes:** seven run-start classes — Wanderer (the classic
  hero), Warden, Pyromancer, Shadow, Stormcaller, the Ranger,
  a bow specialist whose Deadeye trait adds +1 bow damage and
  +1 bow range, and the Paladin, a shielded guardian whose Aegis
  renews a damage-absorbing shield pool every floor — each a
  trade-off rather than a strict upgrade,
  with per-class best-run records; the same seed builds the same
  dungeon for every class
- **Minimap:** the HUD corner maps explored tiles (visible ones
  brighter), your position, the stairs once explored, the boss
  (exact tile while visible, otherwise the explored boss room),
  revealed traps, explored doors, and explored shrines
  (healing and ward, ready vs spent). It never reveals unexplored
  areas, hidden traps, enemies, or items, and works in both
  renderer modes
- A* pathfinding for enemy movement, with an aggro range so the whole
  floor does not converge on you at once
- Turn-based bump combat with attack/defense resolution
- Procedurally generated sound effects (no external audio assets;
  see `tools/generate_sfx.py`)
- Headless, unit-tested core simulation decoupled from the pygame UI

## Quickstart

Requires Python 3.11+.

```bash
git clone https://github.com/Kollok1ng9x/aetherfall.git
cd aetherfall
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
aetherfall            # random seed, shown at run start
aetherfall --seed 1234  # reproduce a shared run (pick its difficulty too)
aetherfall --daily      # today's daily seed (YYYYMMDD, same for everyone)
aetherfall --weekly     # this week's weekly seed (YYYYWW, same all week)
aetherfall --palette colorblind  # colorblind-friendly palette (saved)
aetherfall --large-text          # large-text high-contrast HUD (saved)
aetherfall --mute                # silence sound effects (saved)
aetherfall --fullscreen          # fullscreen, scaled (saved; F11 toggles)
aetherfall --no-lighting         # torch lighting off (saved; F2 toggles)
aetherfall --reduced-motion      # still sprite animation (saved; F3 toggles)
```

## Controls

| Key | Action |
| --- | --- |
| Arrow keys / WASD | Move (moving into an enemy attacks it) |
| Tab | Enter/cycle manual bow targeting (free) |
| F | Shoot bow: quick shot, or confirm selected target (turn + arrow) |
| Esc | Cancel targeting (free) |
| G | Throw a stun bomb: selected target, or first suggested (turn + bomb) |
| X | Throw a frost bomb: freezes for 2 actions, damage shatters it (turn + bomb) |
| Q or H | Drink a health potion, curing poison (costs a turn) |
| E | Drink a regeneration potion (costs a turn) |
| B | Read a blink scroll: teleport to a random visible tile (turn + scroll) |
| V | Use a smoke bomb: clear enemy aim, ranged aim suppressed 3 turns (turn + bomb) |
| C | Toggle default / colorblind-friendly palette (free) |
| T | Toggle large-text high-contrast HUD (free) |
| M | Toggle sound on/off (free) |
| F11 | Toggle fullscreen/windowed (free, fixed key, works everywhere) |
| F12 | Save a screenshot PNG to `~/.aetherfall/screenshots/` (free, fixed key, works everywhere) |
| F2 | Toggle torch lighting/vignette (free) |
| F3 | Toggle reduced motion (free) |
| I | Inventory overlay: items, equipment, statuses (free) |
| L | Inspect a visible enemy; press again to cycle (free, Esc closes) |
| P | Records overlay: best runs and past-runs history (free) |
| F1 | Help overlay: controls and core rules (free) |
| Space | Wait one turn |
| > or Enter | Descend the stairs (stand on `>` first) |
| F5 / F9 | Save / load your run |
| R | Start a new run |
| 1 / 2 / 3 | Choose Story / Normal / Hard at run start |
| S (at run start) | Enter a seed: digits, Enter confirms, Esc cancels |
| D (at run start) | Daily seed: today's date as YYYYMMDD (D still moves right in game) |
| C (at run start) | Toggle the color palette |
| T (at run start) | Toggle large text |
| M (at run start) | Toggle sound on/off |
| F11 (at run start) | Toggle fullscreen/windowed |
| F2 (at run start) | Toggle torch lighting |
| F3 (at run start) | Toggle reduced motion |
| I (at run start) | Inventory overlay (free) |
| L (at run start) | Inspect overlay (free) |
| P (at run start) | Records overlay (free) |
| F1 (at run start) | Help overlay (free) |
| Left click / tap a tile | Walk there over explored floor (click-to-move); click your own tile to wait a turn |
| Left click / tap an enemy | Adjacent: attack it. In bow range: select it as the bow target (free) — click the selected target again to shoot |
| Right click / right tap | Inspect a visible enemy (free); anywhere else it cancels a walk or targeting |
| On-screen buttons | Potion, Bow, Wait, Inspect, Descend — same rules and costs as their keys |
| Gamepad D-pad / left stick | Move (hold to repeat) |
| Gamepad A | Confirm: start a run, close an overlay, descend; while targeting, shoot the selected target |
| Gamepad B | Cancel: close an overlay, cancel targeting (free) |
| Gamepad X | Enter/cycle bow targeting (free — never fires on its own) |
| Gamepad Y | Wait one turn |
| Gamepad LB / RB | Inventory overlay / shoot bow |
| Gamepad Back / Start | Help overlay / settings menu (the pad's pause) |
| Gamepad left-stick click | Drink a health potion |
| Gamepad right-stick click (R3) | Save a screenshot (fixed; a remap of another action onto R3 claims the button instead) |
| Close window | Quit |

Every key above can be remapped in `~/.aetherfall/keybindings.json`
(actions: `move_up/down/left/right`, `target`, `shoot`, `stun`,
`frost`, `smoke`, `heal`, `regen`, `blink`, `palette`, `large_text`,
`mute`, `lighting`, `reduced_motion`,
`inventory`, `help`, `inspect`, `records`, `wait`,
`descend`, `cancel`, `save`, `load`, `restart`; values are key names
like `"j"`, `"tab"`, `"space"`, `"f5"`, or a list of them). The
difficulty menu keys (1/2/3, Enter/Esc for Normal, S for seed entry,
D for the daily seed, C for palette, T for large text, M for sound,
F2 for lighting, F3 for reduced motion, F11 for fullscreen,
F12 for screenshots,
I for inventory,
L for inspect, P for past runs, F1 for help) are
fixed so a remap can never lock run start. While an overlay is open,
other keys wait until it is closed (Esc or the same key; the inspect
key cycles visible enemies instead of closing).

The gamepad buttons in the table above are the default layout;
they can be remapped in the same `keybindings.json`, under a
`"gamepad"` section that maps pad actions to button names or
numbers, e.g. `{"gamepad": {"potion": "r3", "pause": 9}}` (actions:
`confirm`, `cancel`, `target`, `bow`, `wait`, `inventory`,
`potion`, `help`, `pause`; values like `"a"`, `"lb"`,
`"left_bumper"`, `"start"`, or a button number 0–15). The same
rules as the keyboard table apply: unknown actions/buttons and
duplicates are reported in the log and ignored, so every action
keeps exactly one button and confirm/cancel can never share one —
targeting stays a separate select-then-confirm on any layout.
Pad movement (D-pad and left stick) is not remappable. The help
overlay always names the buttons your layout actually uses.
Connecting or removing a pad mid-run just works; with no pad
connected, nothing changes.

Survive as deep as you can: each level's enemies hit harder and have
more HP, but stronger potions, armor, and weapons start appearing too.
Descending restores a little HP. While stunned, your next
turn-spending action is lost (the HUD warns you; Space recovers);
free actions like cancelling targeting or saving never waste it.

## Project layout

```
data/enemies.json          Enemy definitions (edit these to add enemies)
data/items.json            Item definitions (potions, bow, arrows, armor, weapons, bombs)
data/status_effects.json   Status definitions (poison, regeneration, stun, frozen)
data/traps.json            Trap definitions (spike damage, snare stun)
data/elites.json           Elite enemy modifiers (chance, scaling, drop)
data/shrines.json          Shrine tuning (healing + ward: effect, level, chance)
docs/ARCHITECTURE.md       How the game is put together, by task (with diagrams)
docs/FAQ.md                Player and contributor questions, answered
docs/ROADMAP.md            Principles and forward-looking themes
assets/sfx/                Generated sound effects (.wav)
tools/generate_sfx.py      Regenerates the sound effects procedurally
tools/balance_sim.py       Deterministic difficulty-balance simulation
tools/render_screenshot.py Headless deterministic README screenshot
docs/images/aetherfall.png README screenshot (real frame, seed 35)
CODE_OF_CONDUCT.md         Community expectations and enforcement
src/aetherfall/main.py     pygame front end: game loop, input, HUD
src/aetherfall/keybindings.py  Remappable controls + JSON config
src/aetherfall/sprites.py  Code-drawn sprite tiles, minimap, shapes fallback
src/aetherfall/sound.py    Sound playback (silent if no audio device)
src/aetherfall/core/       Headless simulation (no pygame imports allowed)
  map_gen.py               Seeded dungeon generation
  pathfinding.py           A* pathfinding
  combat.py                Fighter stats and attack resolution
  fov.py                   Field-of-view (recursive shadowcasting)
  ranged.py                Arrow range and line-of-sight rules
  status.py                Status effects (ticks, refresh, cure, stun)
  items.py                 Item effects
  savegame.py              Versioned JSON save format and validation
  difficulty.py            Story/Normal/Hard scaling table
  records.py               Best-run records + past-runs history (JSON)
  seeds.py                 Run-seed parsing, validation, and the daily seed
  traps.py                 Trap placement and reveal rules
  palette.py               Palettes + saved settings (palette, large text, mute, fullscreen, lighting, motion)
  visuals.py               Pseudo-3D shading, torch falloff, animation effects (pure)
  motion.py                Tile slides, board shake, floater math (pure)
  doors.py                 Locked-door loot alcove placement rules
  blink.py                 Blink scroll destination rules
  smoke.py                 Smoke bomb aim-suppression rules
  elites.py                Elite enemy modifiers and scaling
  shrines.py               Healing/ward shrine placement and use rules
  biomes.py                Depth biome themes: names + tile tints (pure)
  telegraph.py             Telegraph overlay geometry: pulse, hatching, brackets (pure)
  ambient.py               Per-biome ambient particles + color grade (pure)
tests/                     Unit tests for the core, data files and game flow
```

## Running tests

```bash
pytest -v
ruff check src tests tools
```

## Roadmap

- [x] Ranged attacks for skeleton archers and a hero bow (0.3.0)
- [x] Status effects: poison (0.3.0), regeneration (0.4.0), stun (0.5.0)
- [x] Save/load a run in progress (0.3.0)
- [x] Manual target selection for the bow (0.4.0)
- [x] A boss guarding the stairs every fifth level (0.4.0)
- [x] Equipment: data-driven armor (0.5.0) and melee weapons (0.7.0)
- [x] Sprite tiles instead of colored shapes (0.5.0, shapes fallback kept)
- [x] Remappable controls and difficulty settings (0.6.0)
- [x] Minimap of explored tiles (0.6.0)
- [x] Enemy variety: ember imp, a ranged/status enemy from data (0.7.0)
- [x] Run summary on death (0.7.0)
- [x] Local best-run records per difficulty (0.8.0)
- [x] Seeded run entry: `--seed` flag and menu seed entry (0.8.0)
- [x] Trap tiles: spike and snare traps (0.8.0)
- [x] Colorblind-friendly palette toggle (0.9.0)
- [x] Blink scroll consumable (0.9.0)
- [x] Elite enemy variants (0.9.0)
- [x] Frozen status effect + frost bombs (0.10.0)
- [x] Locked doors and brass keys (0.10.0)
- [x] High-contrast large-text HUD option (0.10.0)
- [x] Frost wraith enemy inflicting frozen (0.11.0)
- [x] Inventory/item inspection overlay (0.11.0)
- [x] Controls/help overlay (0.11.0)
- [x] Healing shrine interactable (0.11.0)
- [x] Mute/volume toggle for sound effects (0.12.0)
- [x] Enemy inspection / look mode (0.12.0)
- [x] Past-runs history with records overlay (0.12.0)
- [x] Balance pass: Normal/Hard raised with early-game pressure,
  Story unchanged, validated by simulation (0.13.0)
- [x] Venom viper enemy: fast, fragile melee poison striker (0.13.0)
- [x] Ward shrine: clears statuses and steadies (0.13.0)
- [x] Copy-friendly death summary line (0.13.0)
- [x] Daily-run seed: D on the menu / `--daily`, YYYYMMDD (0.14.0)
- [x] Smoke bomb: clears aim, suppresses ranged aim 3 turns (0.14.0)
- [x] Fullscreen toggle: F11, saved, scaled layout (0.14.0)
- [x] Pseudo-3D depth: extruded walls, beveled floors, drop shadows (0.15.0)
- [x] Torch lighting + vignette, F2 toggle, saved (0.15.0)
- [x] Sprite animation: bob/lunge/flash/floaters/death ghost, F3 reduced motion (0.15.0)
- [x] Particle bursts on death, shrine use, and descending (0.16.0)
- [x] Deterministic torch flicker + warm tint near the hero (0.16.0)
- [x] Decorative wall torches with local light pools (0.16.0)
- [x] Contributor front door: real screenshot + headless render tool,
  code of conduct, PR/issue templates, first-PR walkthrough (0.17.0)
- [x] Depth biomes: named two-floor themes with tile tints (0.18.0)
- [x] Movement/combat juice: tile slides, lunge/flash, capped floaters, hero-damage shake (0.19.0)
- [x] Stone & glow: tile texture variants, item/stairs/shrine glow, beveled panels, HUD HP bar (0.20.0)
- [x] Ambient depth: wall ambient occlusion + dust motes in torchlight (0.21.0)
- [x] Telegraph clarity overlay + per-biome ambient particles/color grade (0.22.0)
- [x] Hit-stop + F4 effects intensity, F6 brightness, richer sprites, menu/death polish, low-HP vignette, status pips + enemy intent (0.23.0)
- [x] Eased movement glides, framed shape-marker minimap, room variety (pillars/vault/decor), Pyre Tyrant second boss, shrine/boss-seal/low-HP sound cues, corrupt-save robustness, bestiary (0.24.0)
- [x] Hero classes with per-class records, depth events (darkness/rich veins/haunted/quiet), dart/alarm/teleport traps, animated title backdrop, damage-direction chevron, enemy death dissolve (0.25.0)
- [x] Boss health bar + intro banner, enemy spawn-in reveal, lore/flavor text (en/pt-BR, F7), animation speed + log export accessibility, balance-sim bots (0.26.0)
- [x] Guided tutorial floor, hero dash/whirlwind abilities with cooldowns, elite affixes (vampiric/thorns/swift/armored/explosive) (0.27.0)
- [x] Biome/depth tile decals, movement glow trails + dash afterimages, sprite animation pass 2 (gaits/attack arcs/boss intro/death chunks), victory/death end-screen polish (0.28.0)
- [x] Room decor (rugs/banners/floor patches), hero verlet cloak trail, volumetric torch/grate light shafts with dust motes (0.29.0)
- [x] Dynamic entity shadows from visible light, footprint/scuff trails, wet-floor puddles with specular reflection streaks (0.30.0)
- [x] Torch smoke wisps, elite/boss aura rings, loot rarity beams, death-dissolve motes, iris floor-descent transition (0.31.0)
- [x] Parallax silhouettes in unexplored darkness, soft bloom halos + vignette feather, per-class hero sprites/cloaks/weapons, balance pass 3 (Pyromancer +2 HP) (0.32.0)
- [x] Step-by-step start menu (arrow-key cursor, per-option descriptions, HOW TO PLAY block, MORE OPTIONS group), XP/hero levels with stat growth, hunter ranks E–S, boss chests with guaranteed gear + consumables (0.33.0)
- [x] Clean 3-line HUD (settings/gear/full controls relocated to menu, inventory, and F1 help), XP bar always visible at both text sizes, +XP kill floaters, LEVEL UP / RANK UP banner (0.34.0)

Forward-looking themes (not promises or dates) live in
[docs/ROADMAP.md](docs/ROADMAP.md); player and contributor questions
are answered in [docs/FAQ.md](docs/FAQ.md).

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md), the
[Code of Conduct](CODE_OF_CONDUCT.md), and the
[good first issues](https://github.com/Kollok1ng9x/aetherfall/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).
Comment on an issue to claim it (reserved for you for 7 days). Adding a
new enemy or item is a great first contribution: it only takes a
new entry in `data/enemies.json` or `data/items.json`.

## License

MIT — see [LICENSE](LICENSE).
