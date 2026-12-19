# Contributing to Aetherfall

Thanks for your interest in contributing! This is a small, early-stage
project, so contributions of any size are welcome.

## Getting set up

```bash
git clone https://github.com/<your-username>/aetherfall.git
cd aetherfall
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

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
  light/wall torches/particles (F2/F3), inventory/help/inspect/records overlays,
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

## Reporting bugs

Open an issue using the bug report template. If the bug involves dungeon
layout, include the seed if you know it — generation is deterministic, so
the seed reproduces the exact dungeon.
