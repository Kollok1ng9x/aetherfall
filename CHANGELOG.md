# Changelog

All notable changes to Aetherfall are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.4.0] - 2026-12-19

### Added

- Manual bow target selection (#4): Tab enters/cycles legal targets,
  F confirms, and Esc cancels. Plain F remains a quick shot. Aiming
  enemies are suggested first; the selected target has a crosshair,
  label, and HUD name/range/HP. Targeting and invalid shots are free.
- Regeneration status effect and potion (#5): data-driven healing over
  time, obtainable from level 2 and as a boss reward, drunk with E so it
  is never confused with Q healing potions. Regeneration ticks before
  poison, refreshes instead of stacking, caps at max HP, and is shown in
  the HUD/log and preserved by save/load.
- Aether Warden boss (#6): every fifth level spawns a boss near the
  stairs using telegraphed ranged attacks and poison. Its ward seals the
  stairs until defeated; victory grants a greater health potion, a
  regeneration potion, and 6 arrows.
- Procedural target, regeneration, and boss sound effects.

### Changed

- Save format remains version 1 with additive optional fields, so 0.3.0
  saves still load. Targeting mode is transient and is not saved.

## [0.3.0] - 2026-12-18

### Added

- Ranged combat: skeleton archers shoot with range and line-of-sight
  rules, telegraphed by a one-turn aim (drawn line, `!` marker, log
  warning, sound) so the player can break line of sight, close to melee,
  or kill the archer first. Adjacent archers fall back to melee.
- Hero short bow (F): auto-targets the nearest visible enemy in range,
  preferring one that is aiming at the hero. Arrows are limited, bundles
  spawn in the dungeon, and failed shots spend neither arrow nor turn.
- Poison status effect (`data/status_effects.json`): slime bites and
  poison-tipped arrows inflict it; it ticks at the start of the afflicted
  combatant's turn, refreshes instead of stacking, can kill, and is cured
  by health potions. HUD shows remaining turns; poisoned fighters get a
  green ring.
- Save/load a run (F5/F9): versioned, validated JSON at
  `~/.aetherfall/savegame.json` (or `$AETHERFALL_SAVE_PATH`), written
  atomically. Corrupt saves are rejected with a readable message.
- Wait action (Space), onboarding log lines, bow/aim sound effects, and
  `docs/ARCHITECTURE.md` for contributors.

### Fixed

- Item spawning no longer shuffles the real room list, and spawns avoid
  sharing tiles with the hero, stairs, enemies, or other items.
- Potion count no longer counts the bow and arrows as potions.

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
