# Modding Aetherfall

Aetherfall is data-driven: enemies, items, status effects, traps,
shrines, and elite tuning live in JSON files under `data/`. A **mod**
is a folder of JSON files with the same names that overlays the
bundled data — no code changes, no copying the whole game.

A ready-to-run example lives in [`mods/example/`](../mods/example/).

## Quick start

```sh
# 1. Validate your mod (readable errors, exit code 0 = valid):
aetherfall --validate-data path/to/my-mod

# 2. Play with it:
aetherfall --data-dir path/to/my-mod

# Or set it once for every launch:
export AETHERFALL_DATA_DIR=path/to/my-mod   # --data-dir wins over this
aetherfall
```

`aetherfall --validate-data` with no path validates the
`--data-dir`/`AETHERFALL_DATA_DIR` folder, or the bundled `data/`
when neither is set. Validation never starts the game.

## How overlaying works

- Known files: `enemies.json`, `items.json`, `status_effects.json`,
  `traps.json`, `shrines.json`, `elites.json`. Other `.json` files
  are ignored (the validator warns about them).
- Overlaying is **per entry**: each top-level key in a mod file adds
  a new entry or replaces the bundled entry with the same key.
  Replacement is whole-entry, not per-field — repeat every field of
  an entry you replace.
- Files your mod does not provide fall back to the bundled versions,
  so a mod that only adds one enemy is a single small
  `enemies.json`.
- New keys just work: a new enemy joins its tier's spawn pool, a new
  item can be dropped/referenced, and unknown keys render with a
  diamond sprite / initial glyph in both renderers. Cross-references
  (`status_on_hit`, `cures_status`, `grants_status`, elite
  `drop_item`) resolve against the merged data, so a mod can add a
  status effect and an enemy that inflicts it in the same folder.

## Graceful errors

A broken mod never crashes the game:

- A missing `--data-dir` folder, unreadable file, invalid JSON, or
  a top level that is not a JSON object is reported in the game log
  (`Mod data: ...`) and that file falls back to bundled data.
- Run `--validate-data` before playing to catch schema problems
  (missing fields, out-of-range values, unknown status references,
  bad colors/glyphs) with messages that name the file, entry, and
  field, e.g. `enemies.json:moss_sprite: 'tier' must be 1, 2, or 3`.

## Entry fields

The bundled files in `data/` are the reference; the validator
enforces the same rules as the test suite (`tests/test_data.py`):

- **Enemies**: `name`, `hp`/`attack`/`speed` > 0, `defense` >= 0,
  `tier` 1–3, `color` `[r, g, b]` (0–255). Optional:
  `ranged_range` >= 2 with `ranged_attack`, `status_on_hit`,
  `boss: true` with `boss_cycle` for boss-floor rotation.
- **Items**: `name`, `kind` (potion, weapon, ammo, armor, bomb,
  melee_weapon, scroll, key, smoke), `color`, plus the fields the
  kind needs (`heal`, `damage`/`range`, `amount`, `defense_bonus`,
  `attack_bonus`, `effect`, `smoke_turns`, bomb `status_on_hit`).
- **Status effects**: `name`, `duration` > 0, and at least one of
  `damage_per_turn`, `healing_per_turn`, `skips_turn: true`.
- **Traps**: `name`, one-character `glyph`, `color`, and `damage`,
  `status_on_hit`, or `effect` (`dart`, `alarm`, `teleport`).
  Optional `weight`, `min_level`.
- **Shrines**: `name`, `glyph`, `color`, `min_level`, `chance`
  (0–1), and either `heal_fraction` (0–1] or `effect: "ward"` with
  `ward_turns`.
- **Elites**: a single `elite` entry tuning `chance` (0–1),
  `hp_multiplier`, `min_level`, `drop_item`, bonuses, and marker.

## Notes and limits

- Mods change data only — no code, art, or sound overrides.
- Saves store keys, not templates: loading a save made with a mod
  without that mod may change or drop modded content. Keep the same
  `--data-dir` for a run you intend to resume.
- Determinism: the same seed + difficulty + mod reproduces the same
  dungeon; changing the mod changes spawns/loot, as expected.
