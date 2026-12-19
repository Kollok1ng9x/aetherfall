# Aetherfall

A data-driven, turn-based tactical roguelite with procedural dungeons,
built in Python with [pygame-ce](https://pyga.me/). Enemies and other game
content live in JSON data files, so contributors can add content without
touching engine code.

> Status: early development (v0.1.0). The core loop — explore a generated
> dungeon, bump-attack enemies, clear the floor — works; expect rough edges.

## Features

- Seeded procedural dungeon generation (same seed, same dungeon)
- A* pathfinding for enemy movement
- Turn-based bump combat with attack/defense resolution
- Data-driven enemies defined in `data/enemies.json`
- Headless, unit-tested core simulation decoupled from the pygame UI

## Quickstart

Requires Python 3.11+.

```bash
git clone https://github.com/Kollok1ng9x/aetherfall.git
cd aetherfall
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
aetherfall
```

## How to play

- **Arrow keys / WASD** — move (moving into an enemy attacks it)
- **R** — generate a new dungeon
- Clear every enemy on the floor without losing all your HP.

## Project layout

```
data/enemies.json          Enemy definitions (edit these to add enemies)
src/aetherfall/main.py     pygame front end: game loop, rendering, input
src/aetherfall/core/       Headless simulation (no pygame imports allowed)
  map_gen.py               Seeded dungeon generation
  pathfinding.py           A* pathfinding
  combat.py                Fighter stats and attack resolution
tests/test_core.py         Core unit tests
```

## Running tests

```bash
pytest -v
ruff check src tests
```

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Adding
a new enemy is a great first contribution: it only takes a new entry in
`data/enemies.json`.

## License

MIT — see [LICENSE](LICENSE).
