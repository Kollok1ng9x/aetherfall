# Aetherfall roadmap

Where the game is, what principles guide it, and which directions are
being explored next. The README keeps the shipped-feature checklist
(with the version each item landed in); this page is the forward-looking
companion. Nothing here is a promise or a date — items move when they
are designed, tested, and fun, and small
[good first issues](https://github.com/Kollok1ng9x/aetherfall/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
are carved out of these themes as they firm up.

## Where the game is

Aetherfall is a data-driven, turn-based tactical roguelite in Python
(pygame-ce): seeded procedural floors, field-of-view with explored
memory, telegraphed ranged combat, status effects, hero classes, depth
biomes and events, elite affixes, alternating bosses every fifth level,
a guided tutorial, and a pseudo-3D torch-lit presentation with
accessibility options (colorblind/high-contrast palettes, large text,
reduced motion, remappable controls, log export). Content — enemies,
items, statuses, traps, elites, shrines — lives in `data/*.json`, and
the simulation core is headless and unit-tested. See the README feature
list and [CHANGELOG.md](../CHANGELOG.md) for exactly what shipped in
each release.

## Principles that do not change

- **Deterministic and reproducible.** Same seed + difficulty, same
  dungeon. Combat has no hidden dice; a shared seed reproduces a run.
- **Readable threats.** Telegraphs, silhouettes, glyphs, and text carry
  the information; color is never the only signal, in either renderer
  or palette.
- **Headless core, data-driven content.** Rules in
  `src/aetherfall/core/` never import pygame; new content goes in
  `data/*.json` whenever it can.
- **Save compatibility.** The save format evolves additively; older
  saves keep loading, corrupt saves fail readably.
- **Accessibility is a feature, not a patch.** Large text, reduced
  motion, effects intensity, brightness, palettes, and remappable
  controls ship with the systems they affect.
- **Contributor-friendly.** Small claimed issues with a 7-day
  reservation, honest deterministic screenshots, and docs that say
  where things live ([ARCHITECTURE.md](ARCHITECTURE.md),
  [FAQ.md](FAQ.md)).

## Themes being explored

These are directions, roughly ordered by how close they are to the
current game — not a schedule. Each needs design, balance validation
(`tools/balance_sim.py` and real playtests), and tests before it ships.

### Depth of a run

- More reasons to make choices on a floor: optional objectives,
  risk/reward rooms, and consumable variety with real tradeoffs.
- Boss variety beyond the current alternation, with mechanics that
  stay telegraphed and fair.
- Enemy behaviors that change positioning (not just bigger numbers),
  added through the data files where possible.
- A defined victory or endgame shape for very deep runs, without
  removing endless descent for players who want it.

### Feel and presentation

- Continued pseudo-3D polish — lighting, shadows, particles, sprite
  animation — always presentation-only: no rule, seed, or save changes,
  and always calmed by reduced motion / effects intensity.
- Sound: more procedural cues and ambience, kept optional and mutable.
- Performance headroom so effects never cost input responsiveness;
  `tools/frame_time.py` is the benchmark.

### Accessibility and input

- Broader input options (for example gamepad or mouse/touch) that
  mirror the keyboard contract: free actions stay free, targeting stays
  explicit.
- More display options in the same settings-file pattern, each named
  on the menu/HUD and persisted.
- Localization beyond the current lore languages, presentation-only.

### Contributor experience

- More data-only contribution paths and worked examples, so a first PR
  needs no engine code.
- Documentation that keeps pace: architecture diagrams, the bestiary
  sync test, FAQ, and this roadmap updated as themes ship.
- Test and CI hardening that keeps the suite fast and headless.

### Distribution readiness

- Packaging so non-developers can play without a Python setup, and
  store-page preparation (screenshots at native resolution, honest
  feature lists) if and when the game is ready for it. Nothing is
  posted or sold until that decision is made deliberately.

## How an item ships

A theme becomes real when it is small enough to test: a design note or
issue with acceptance criteria, core rules headlessly unit-tested,
presentation checked in both renderers and palettes, balance validated
by simulation and playtest where numbers move, docs and changelog
updated, and the README roadmap checkbox ticked with its version. If
you want to help with any of this, start from
[CONTRIBUTING.md](../CONTRIBUTING.md) — claiming an issue reserves it
for you for 7 days.
