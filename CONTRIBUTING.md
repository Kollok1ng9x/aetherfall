# Contributing to Aetherfall

Thanks for your interest in contributing! This is a small, early-stage
project, so contributions of any size are welcome. Everyone here
follows the [Code of Conduct](CODE_OF_CONDUCT.md) — in short, be kind,
assume good faith, and give feedback on the work, not the person.

## Your first pull request, step by step

1. **Pick an issue.** Start with the
   [good first issues](https://github.com/Kollok1ng9x/aetherfall/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22):
   each one is small and self-contained, with acceptance criteria and
   pointers to the files involved. Many are data-only — a new enemy in
   `data/enemies.json` or an item in `data/items.json` needs no engine
   code at all.
2. **Claim it by commenting** on the issue (a simple "I'd like to take
   this" is enough). The issue is then reserved for you for 7 days —
   longer if you're making progress or have a draft PR open. Nobody
   else, including automated development cycles, will implement,
   close, or duplicate a claimed issue during the reservation, so you
   never have to race anyone. If life gets in the way, just say so on
   the issue; there are no hard feelings and plenty of other issues.
3. **Fork and branch.** Fork the repository on GitHub, clone your fork
   (setup below), and make a branch for your change:
   `git checkout -b my-change`.
4. **Make the change**, keeping it small and focused on the issue.
   [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains how the game
   is put together, by task. Stuck? Ask on the issue — questions are
   expected and welcome, not a bother.
5. **Run the game and the checks** (commands below). For visual
   changes, grab before/after screenshots; the headless screenshot
   tool below can render a deterministic frame for you.
6. **Open the pull request** against `main`, fill in the template
   (what/why, linked issue, tests run, screenshots if visual), and
   link the issue with e.g. `Closes #123`.
7. **Review.** Expect a friendly review that may ask for small
   changes — that is normal for every PR here, not a sign you did
   anything wrong. Push fixes to the same branch and the PR updates
   itself. Once it is merged, you are credited in the changelog and
   release notes, and listed as a contributor on the repository.
   Thank you!

## Getting set up

Fork the repository first (the **Fork** button on GitHub), then:

```bash
git clone https://github.com/<your-username>/aetherfall.git
cd aetherfall
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Then check everything works:

```bash
aetherfall --seed 1234        # play a reproducible run (pick a difficulty)
pytest -q                     # the full test suite
ruff check src tests tools    # lint
```

No display handy (CI, a server, a container)? The game logic and
rendering both run headlessly with dummy SDL drivers:

```bash
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy pytest -q
python tools/render_screenshot.py --seed 35 --steps 23
```

That last command regenerates the README screenshot
(`docs/images/aetherfall.png`): it walks the hero toward the stairs
through the real move rules and renders one deterministic frame, so
the image always shows honest in-play field of view and explored
memory. Re-run it (and commit the result) whenever a visual change
makes the README screenshot stale; `--seed`, `--steps`, `--now-ms`,
and `--output` are documented in `--help`.

## Ground rules

- **Keep the core headless.** Nothing under `src/aetherfall/core/` may
  import `pygame`. The core simulation (map generation, pathfinding,
  combat) must stay testable without a display.
- **Content goes in data files.** New enemies belong in
  `data/enemies.json`, not in code. Each enemy entry needs `name`, `hp`,
  `attack`, `defense`, `speed`, `tier`, and `color` (an `[r, g, b]` list);
  optional `ranged_range`/`ranged_attack`, `status_on_hit`, and `boss`
  fields are documented in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
  which also covers items (including armor, melee weapons, stun/frost
  and smoke bombs, blink scrolls, and brass keys), status effects
  (including stun and frozen), traps, locked doors, elite enemies,
  healing and ward shrines, the colorblind-friendly palette, large
  text, mute, fullscreen, pseudo-3D depth/torch lighting/animation, living
  light/wall torches/particles (F2/F3), movement/combat juice
  (tile slides, board shake, capped floaters), inventory/help/inspect/records overlays,
  targeting, boss floors, sprite tiles, remappable controls,
  difficulty scaling, best-run records and past-runs history, seeded
  and daily run entry, the minimap,
  turn flow, and the save format.
- **Tests must pass.** Run `pytest -v` and `ruff check src tests tools`
  before opening a pull request, and add tests for new core behavior.
  Balance changes to the difficulty table must also re-run
  `tools/balance_sim.py` and keep its Story < Normal < Hard
  ordering assertions green (see the difficulty section of
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)).
- **Small, focused pull requests** are easier to review than large ones.

## Good first contributions

- Add a new enemy to `data/enemies.json`, an item to `data/items.json`,
  a status effect to `data/status_effects.json`, a trap to
  `data/traps.json`, tune elites in `data/elites.json`, or tune the
  healing/ward shrines in `data/shrines.json`. New content renders
  with a fallback glyph until someone draws it a sprite in
  `src/aetherfall/sprites.py` — that is also a good first contribution.
- A new enemy also wants a sprite in `src/aetherfall/sprites.py`
  and a distinct colorblind color in `src/aetherfall/core/palette.py`
  (the frost wraith in 0.11.0 is the worked example).
- Pick up an issue labeled `good first issue`. Comment to claim
  one and it is reserved for you for 7 days — automated
  development cycles will not implement, close, or duplicate a
  claimed issue during the reservation.
- Improve the README, this guide, or `docs/ARCHITECTURE.md`.

## Deep dive: how changes are expected to work

The walkthrough above gets a first PR open. This section is the
maintainer's checklist behind the review comments, so you can
self-review before pushing. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
(has diagrams) is the map; [docs/FAQ.md](docs/FAQ.md) answers player
questions; [docs/ROADMAP.md](docs/ROADMAP.md) shows where themes are
heading.

### Pick the smallest layer that can hold the change

| Change | Where it goes | Engine code? |
| --- | --- | --- |
| New enemy/item/status/trap, tuning numbers | `data/*.json` (+ bestiary row for enemies) | No |
| New rule (damage, status kind, placement) | `src/aetherfall/core/` + tests | Core only |
| New turn-flow wiring (key, overlay, log line) | `src/aetherfall/main.py` | Front end |
| New look (sprite, particles, lighting) | `sprites.py` / `*_render.py`, math in `core/` | Presentation |
| New preference/toggle | settings-file pattern in `core/palette.py` | Front end |

If a data file can express it, code should not hard-code it. If a rule
can be a pure function, it belongs in `core/` where it is testable
without a display — nothing under `core/` may import `pygame`, and
review will ask for that split.

### Determinism and RNG streams

Same seed + difficulty must reproduce the same dungeon, and combat has
no hidden dice. Concretely:

- Never use the global `random` module or wall-clock time for gameplay.
  Derive randomness from the run/level seed.
- Each floor system rolls on its own offset stream (enemies, items,
  traps, elites, doors, shrines, … — see the generation diagram in
  ARCHITECTURE.md) and is placed after earlier systems, so adding a
  system never shifts a seed's existing layout or spawns. Claim a fresh
  offset; do not share or renumber existing ones.
- Presentation dressing is hash-placed from tile coordinates and
  consumes no gameplay RNG at all.
- If your change intentionally alters what a seed produces (for example
  adding an enemy to a tier pool), say so in the PR and the changelog.

### Save compatibility

The save format is versioned JSON and evolves **additively**: new
fields get defaults so older saves load unchanged, and load validation
rejects corrupt values with a readable `SaveError` instead of crashing
or half-replacing the current run. Preferences (palette, mute,
lighting, …) are not run state: they live in `settings.json`, preserve
each other's keys, and survive load/restart. Tests should cover the
round-trip, the old-save load, and at least one corrupt value.

### Readability and accessibility checklist

- Threats and state read by shape, glyph, pattern, or text — never by
  color alone — in both renderers (sprites and
  `AETHERFALL_RENDERER=shapes`) and both palettes (default and
  colorblind; high contrast where it applies).
- Nothing unseen is drawn or hinted: explored memory is dimmed, hidden
  traps/enemies/shrines leak nothing through rendering, minimap, or
  sound.
- Animation respects F3 reduced motion and F4 effects intensity, and
  input never waits on animation.
- New keys are remappable actions with HUD/help text generated from the
  active bindings; free actions stay free and never waste a
  stunned/frozen recovery.
- Overlays and HUD lines fit large-text mode (tests assert this with
  real font metrics — run them).

### Testing your change

```bash
pytest -q                                   # full suite, headless-safe
ruff check src tests tools                  # lint
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy pytest -q   # no display
python tools/render_screenshot.py --seed 35 --steps 23 # README frame
python tools/balance_sim.py                 # difficulty/balance work
python tools/frame_time.py --help           # rendering performance
```

- Add tests for new core behavior; data-file changes are validated by
  the data tests, and a new enemy must update `docs/ENEMIES.md` in the
  same PR (a sync test enforces it).
- Visual changes: render before/after frames headlessly (fixed
  `now_ms`, known seed) and attach them to the PR; regenerate the
  README screenshot if it went stale. Check both renderers and the
  colorblind palette.
- Balance changes: re-run `tools/balance_sim.py`, keep the
  Story < Normal < Hard ordering assertions green, and explain the
  before/after numbers in the PR. Bot results support a change; they
  do not replace human playtest feel.
- Performance-sensitive rendering: measure with `tools/frame_time.py`
  and prefer pixel-identical caching over visual regressions.

### Worked example: adding an enemy

1. Add the entry to `data/enemies.json` (`name`, `hp`, `attack`,
   `defense`, `speed`, `tier`, `color`; optional `ranged_range` +
   `ranged_attack`, `status_on_hit`, `boss`).
2. Add its row and a field note to `docs/ENEMIES.md` (sync-tested).
3. Give it a distinct colorblind color in `core/palette.py` and,
   ideally, a sprite in `sprites.py` (until then it renders as a
   fallback glyph — acceptable for a data-only PR if the issue says so).
4. Note in the PR that tier-pool composition changes existing seeds.
5. Run `pytest -q` and `ruff check src tests tools`.

Items follow the same shape: entry in `data/items.json`, guaranteed
spawn planning in `Game._spawn_items` if it should appear every floor,
inventory/help text built from the data fields, and tests.

### Review expectations

- Small, focused PRs linked to their issue (`Closes #123`), with the
  template filled in: what/why, tests run, screenshots if visual.
- Claimed issues are reserved for 7 days (longer with progress or a
  draft PR); please do not implement someone else's claimed issue.
- Expect questions about determinism, save compatibility, and
  readability — they are the project's hard rules, not nitpicks.
- Merged contributors are credited in the changelog and release notes.

## Reporting bugs

Open an issue using the bug report template. If the bug involves dungeon
layout, include the seed if you know it — generation is deterministic, so
the seed reproduces the exact dungeon.
