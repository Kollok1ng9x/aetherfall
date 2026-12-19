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
  `attack`, `defense`, `speed`, and `color` (an `[r, g, b]` list).
- **Tests must pass.** Run `pytest -v` and `ruff check src tests` before
  opening a pull request, and add tests for new core behavior.
- **Small, focused pull requests** are easier to review than large ones.

## Good first contributions

- Add a new enemy to `data/enemies.json`.
- Pick up an issue labeled `good first issue`.
- Improve the README or this guide.

## Reporting bugs

Open an issue using the bug report template. If the bug involves dungeon
layout, include the seed if you know it — generation is deterministic, so
the seed reproduces the exact dungeon.
