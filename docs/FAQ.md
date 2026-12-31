# Aetherfall FAQ

Short answers for players first, then contributors. The
[README](../README.md) has the full feature list and controls table;
[ARCHITECTURE.md](ARCHITECTURE.md) explains how the game is built, and
[CONTRIBUTING.md](../CONTRIBUTING.md) walks through a first pull request.

## Playing

### How do I start a run?

Install and launch as in the README quickstart (`aetherfall`, optionally
`--seed 1234` or `--daily`). On the run-start menu pick a difficulty
(**1** Story, **2** Normal, **3** Hard), a hero class (**4/5/6**), and
optionally a seed (**S**) or today's daily seed (**D**). The first launch
opens a short guided tutorial floor; **Esc** skips it, **0** on the menu
replays it, and `--no-tutorial` suppresses it.

### What is the goal? Is there an ending?

Descend as deep as you can. Each floor's stairs (`>`) lead down to a
harder floor; every fifth level a boss guards the stairs and seals them
until it falls. In the default Expedition mode there is an ending of
sorts: defeat the depth-15 boss and take the stairs down from depth 15
to win the run — then either finish there, or bank the victory and keep
descending endlessly. (Endless mode has no victory, just score.) Runs
also end when the hero dies, and the summary shows depth, kills, turns,
and the seed so the run can be shared and reproduced. Your best run per
difficulty, and your victory count, are kept in the records (**P**).

### The archer is aiming at me. What do I do?

Ranged enemies aim for one full turn before firing: a dashed line, a `!`
marker, a log warning, and a sound. Use that turn to break line of sight
(step behind a wall), close to melee range (bows cannot fire at adjacent
targets), kill the archer, or spend a smoke bomb (**V**) to cancel every
held aim. The shot only fires if it is still legal on the next turn.

### I got stunned/frozen. Am I locked out forever?

No. Stun costs exactly your next turn-spending action and drops any held
aim; frozen skips two actions but any damage shatters the ice early.
Recovering grants one turn of immunity, so nothing can stun- or
freeze-lock you. Free actions (overlays, targeting cancel, save/load)
never waste the lost action. A ward shrine (`§`) clears poison, stun,
and frozen and steadies you for a few turns.

### Why didn't the shrine heal me?

Healing shrines (`&`) only spend themselves while you are hurt: step on
one at full HP and it stays ready for later. The move onto the shrine is
your turn, so enemies still act afterwards, and it cures no status —
that is the ward shrine's job. Waiting on a shrine does not use it;
step off and back on when you need it.

### Do I need the brass key to finish a floor?

No. From level 2 a locked door guards a one-tile loot alcove, and a
brass key is guaranteed to spawn on the reachable part of the floor.
The alcove is a dead end by construction, so the stairs are always
reachable without the key. Bumping the door with a key unlocks it and
steps through; without one it is a free wall bump.

### What is the sealed vault?

From level 3, some floors seal a small vault behind a gold-ringed
door (`§`). No key is needed — bump the door to break the seal — but
an elite guardian waits inside with a chest holding gear a tier
band ahead of the floor's, plus potions and arrows. The vault is a
dead end and entirely optional: the stairs are never inside, and
ignoring it costs nothing but the gamble. Stepping onto the chest
claims it, even with the guardian still standing — if you can
survive the grab.

### What is the Aether Font?

From level 2, some non-boss floors hold an Aether Font (`Ω`) in an
ordinary room. Stand on it and wait to channel: three consecutive
turns spent waiting on the tile, while enemies keep acting. Taking
damage — a blow, a trap, even a poison tick — breaks the channel
and loses the progress, as does attacking, moving off, or using an
item mid-channel. Finishing grants one gift for the rest of the
run, chosen when the floor is generated: +1 attack, +1 defense, or
+10 max HP (which also heals 10). Each font works once and then is
inert scenery. Nothing is ever gated behind one — walk past and
lose nothing but the gamble.

### How do seeds and the daily run work?

A seed (0 to 2147483647) plus a difficulty reproduces the same dungeon:
layout, spawns, traps, and elites. Enter one with `--seed`, or **S** on
the menu. The daily run (**D** on the menu, or `--daily`) uses today's
date as `YYYYMMDD`, so everyone gets the same dungeon that day. Invalid
seeds are rejected with a readable message and a random seed is used
instead — the active seed is always shown on the menu, in the opening
log, and in the HUD.

### Where are my save, settings, and records?

Under `~/.aetherfall/` by default: `savegame.json` (**F5** save /
**F9** load), `settings.json` (palette, large text, mute, fullscreen,
lighting, reduced motion, and friends), `keybindings.json`,
`records.json`, and `history.json`. Each has an environment override
(`$AETHERFALL_SAVE_PATH`, `$AETHERFALL_SETTINGS`,
`$AETHERFALL_KEYBINDINGS`, `$AETHERFALL_RECORDS`, `$AETHERFALL_HISTORY`).
Corrupt files never crash the game: settings fall back to defaults,
records/history skip invalid entries, and a corrupt save fails with a
readable error without replacing your current run.

### Can I remap the keys?

Yes. Put overrides in `~/.aetherfall/keybindings.json`, for example
`{"shoot": "j", "heal": ["u", "h"]}`. Unknown actions/keys and
duplicates are reported in the log and ignored, so a bad config can
never leave you unbound, and the HUD/help always advertise the active
bindings. Menu keys (1/2/3, S, D, and the fixed toggles) cannot be
remapped, so a remap can never lock run start.

### The game is too dark / too animated / hard to read. Help?

- **F6** cycles brightness (dim/normal/bright/vivid) with a floor that
  keeps visible threats readable; **F2** turns torch lighting off.
- **F3** reduced motion stills slides, shake, flicker, and particles;
  **F4** cycles effects intensity (100/50/0).
- **C** cycles palettes (default, colorblind-friendly, high contrast);
  **T** toggles the large-text HUD; **F10** cycles animation speed.
- **Menu** exports the log as plain text, handy for screen readers and
  bug reports; **F12** saves a screenshot of the current frame as a
  PNG in `~/.aetherfall/screenshots/`.
- `AETHERFALL_RENDERER=shapes` switches to the flat shapes-and-glyphs
  renderer; rules and readability signals are the same.

All of these persist in `settings.json` and can also be set at launch
(`aetherfall --help` lists every flag).

### Is combat random?

Damage is deterministic: attack minus effective defense, minimum 1, no
dice. Uncertainty comes from the dungeon layout, spawns, and your
decisions — which is why a shared seed reproduces a run exactly.

### Does it need a display or sound card to test?

No. The simulation core never imports pygame, and rendering runs
headlessly with dummy SDL drivers
(`SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy pytest -q`). Sound is
procedural and optional; with no audio device the game is simply silent.

## Contributing

### I have never contributed before. Where do I start?

Pick a
[good first issue](https://github.com/Kollok1ng9x/aetherfall/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
and comment to claim it — it is then reserved for you for 7 days
(longer if you are making progress), and nobody, including automated
development cycles, will implement or duplicate it meanwhile.
[CONTRIBUTING.md](../CONTRIBUTING.md) has the step-by-step walkthrough.

### Can I add an enemy or item without writing engine code?

Yes — content lives in `data/*.json`. A new enemy needs `name`, `hp`,
`attack`, `defense`, `speed`, `tier`, and `color` in
`data/enemies.json` (plus a bestiary row in [ENEMIES.md](ENEMIES.md),
which a sync test checks). It renders with a fallback glyph until
someone draws it a sprite. Items, statuses, traps, elites, and shrines
work the same way; see "Adding content" in
[ARCHITECTURE.md](ARCHITECTURE.md).

### What are the hard rules for a pull request?

Keep `src/aetherfall/core/` free of pygame imports, put content in data
files, preserve seed determinism and save compatibility (new save
fields are additive), keep threats readable without color alone, and
make `pytest -q` plus `ruff check src tests tools` pass. The
deep-dive section of [CONTRIBUTING.md](../CONTRIBUTING.md) explains
each of these and how to test visual and balance changes.

### I found a bug. What should the report include?

Use the bug report template and include the seed and difficulty if you
know them — generation is deterministic, so the seed reproduces the
exact dungeon. The version (`aetherfall --version`), what you expected,
what happened, and a log export (**Menu**) or an **F12** screenshot all help.

### What license is the game under?

MIT — see [LICENSE](../LICENSE). Sprites and sound effects are original
and generated in code, so there are no third-party art/audio assets to
worry about.
