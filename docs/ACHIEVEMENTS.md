# Achievements: platform ids, progress, timestamps, export

Aetherfall's achievements are local-first: lifetime counters and
unlocks live in the records file (`~/.aetherfall/records.json`, or
`$AETHERFALL_RECORDS`). This document describes the platform-ready
layer (`src/aetherfall/core/achievement_platform.py`) that prepares
them for a store backend (Steam or similar) **without any platform
SDK**: frozen API names, progress counters, unlock timestamps, and
a versioned JSON export. Nothing here talks to a network, needs an
app id, or changes gameplay.

## Frozen ids — append, never rename

Every achievement has two stable keys:

- `id` — the local key stored in the records file (`first_blood`).
- `platform_id` — the store API name (`ACH_FIRST_BLOOD`), configured
  in the store backend exactly as spelled here.

Counters likewise sync under frozen `STAT_*` names. Once an id has
shipped, renaming it orphans every unlock recorded against the old
string, locally and on the store. New achievements/counters are
appended; retired ones stay in the catalog.

| Platform id | Name | Progress counter | Goal |
|---|---|---|---|
| `ACH_FIRST_BLOOD` | First Blood | `STAT_TOTAL_KILLS` | 1 |
| `ACH_FIRST_DESCENT` | First Descent | `STAT_DESCENTS` | 1 |
| `ACH_DEPTH_5` | Into the Deep | `STAT_BEST_DEPTH` | 5 |
| `ACH_DEPTH_10` | Abyss Walker | `STAT_BEST_DEPTH` | 10 |
| `ACH_DEPTH_15` | Heart of Aetherfall | `STAT_BEST_DEPTH` | 15 |
| `ACH_ELITE_SLAYER` | Elite Slayer | `STAT_ELITE_KILLS` | 1 |
| `ACH_ELITE_HUNTER` | Elite Hunter | `STAT_ELITE_KILLS` | 10 |
| `ACH_BOSS_SLAYER` | Warden Breaker | `STAT_BOSS_KILLS` | 1 |
| `ACH_BOSS_SLAYER_3` | Warden's Bane | `STAT_BOSS_KILLS` | 3 |
| `ACH_CENTURY` | Century | `STAT_TOTAL_KILLS` | 100 |
| `ACH_RAMPAGE` | Rampage | `STAT_BEST_RUN_KILLS` | 25 |
| `ACH_DAILY_FINISHER` | Daily Devotee | `STAT_DAILY_RUNS_FINISHED` | 1 |
| `ACH_NO_POTION_FLOOR` | Dry Run | `STAT_NO_POTION_FLOORS` | 1 |
| `ACH_FLOOR_CLEARED` | Clean Sweep | `STAT_FLOORS_CLEARED` | 1 |
| `ACH_HARD_DEPTH_5` | Hard Descent | `STAT_BEST_HARD_DEPTH` | 5 |
| `ACH_VETERAN` | Veteran | `STAT_RUNS_FINISHED` | 10 |

Goal-1 achievements are plain unlocks. Larger goals are progress
achievements: the store progress bar binds to the counter, capped
at the goal. All achievements currently ship visible (`hidden:
false`); the flag exists in the export/manifest for store config.

## Records-file format

```json
{
  "achievements": {
    "unlocked": ["first_blood", "first_descent"],
    "unlocked_at": {"first_blood": "2026-12-19T20:12:46Z"},
    "stats": {"total_kills": 37, "best_depth": 4}
  }
}
```

- `unlocked` — ids the game recorded, in unlock order.
- `unlocked_at` — additive UTC ISO-8601 unlock timestamps. Older
  files lack it; unknown times export as `null`, never fabricated.
  Older builds ignore the key.
- `stats` — lifetime counters (`best_*` are maxima, the rest only
  grow).

An achievement whose counter reached its goal counts as unlocked
even before the game records it (`unlock_source: "stats"` in the
export, vs `"recorded"`), so a sync between earning and recording
still lands. Loading never raises: unknown ids, invalid counters,
and unparseable timestamps are skipped.

When achievements land in game, the integration point is
`AchievementPlatformState.record_unlocks(ids)` (stamps UTC now,
keeps the earliest stamp) plus `save_achievement_timestamps(path,
state)`, which writes the `unlocked_at` stamps (unioning stamped ids
into `unlocked`, since a stamp implies a recorded unlock) and
preserves the rest of the records file.

## Export JSON

```sh
aetherfall --export-achievements            # JSON to stdout
aetherfall --export-achievements out.json   # JSON to a file
```

Read-only (the records file is never modified), exits without
starting the game, and exports an all-locked document when no
records file exists yet. The document is versioned
(`"format": "aetherfall-achievements-export"`, `"version": 1`) and
deterministic for a given state/export time:

- `summary` — total/unlocked/locked/percent.
- `counters` — every counter with its `platform_stat_id`, sorted.
- `achievements` — catalog order; per achievement: ids, name,
  description, hidden flag, progress `{current, target, percent,
  is_progress}`, `unlocked`, `unlock_source`, `unlocked_at` (ISO)
  and `unlocked_at_unix` (epoch seconds, or `null`).
- `platform.steam.achievements` — the store-configuration manifest
  (API name, display text, hidden flag, progress stat/goal), i.e.
  the checklist a Steamworks backend is configured from.

An export can be re-imported (`AchievementPlatformState.from_data`)
and merged with another machine's state (`merge_states`: unlocks
union with earliest timestamps, counters take the max), which is
the shape a future cross-device/store sync needs.

## What a store integration still needs (not in this layer)

1. A store app id and the achievements/stats configured in the
   backend from the manifest above, icons included.
2. The platform SDK (or a wrapper) in the packaged build, pushing
   `platform_id` unlocks and `platform_stat_id` counters from the
   export/state, and pulling remote unlocks back through
   `merge_states`.
3. A decision on retroactive unlocks: local unlocks earned before
   the store build existed sync with their local timestamps (or
   `null`); the store will stamp its own receipt time regardless.
