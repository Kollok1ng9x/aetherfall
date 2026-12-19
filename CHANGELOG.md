# Changelog

All notable changes to Aetherfall are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-12-18

### Added

- Field-of-view with fog of war: recursive shadowcasting in the core,
  unseen tiles hidden, explored tiles dimmed, enemies only drawn when
  in view (#1).
- Four new enemy types (cave bat, slime, skeleton archer, cultist) and
  tiered spawning: rooms further from the entrance draw stronger
  enemies (#2).
- Data-driven items (`data/items.json`): health potions spawn in the
  dungeon, are picked up by walking over them, and can be drunk with Q.
  Greater potions and an elixir appear on deeper levels.
- Dungeon levels: stairs (`>`) in each floor's last room, descending
  generates a harder level (scaled enemy stats, higher tiers, extra
  spawns from level 3) and restores a little HP. HUD shows the level.
- Procedurally generated sound effects for hits, damage taken, enemy
  deaths, pickups, potions and descending — synthesized by
  `tools/generate_sfx.py`, no external audio assets (#3).
- Enemy aggro range, so distant enemies no longer converge on the
  entrance before the floor is explored.

## [0.1.0] - 2026-12-18

### Added

- Initial release: seeded procedural dungeon generation, A*
  pathfinding, turn-based bump combat, data-driven enemies
  (`data/enemies.json`), headless unit-tested core, CI with ruff and
  pytest on Python 3.11/3.12.
