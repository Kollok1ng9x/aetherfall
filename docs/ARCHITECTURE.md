# Aetherfall architecture

This page is organized by task: what you want to change, where it lives,
and which rules to preserve. For setup and pull-request basics, start with
[CONTRIBUTING.md](../CONTRIBUTING.md).

## The one big rule: headless core, pygame front end

```text
data/*.json                 content: enemies, items, status effects
src/aetherfall/core/        simulation rules — never imports pygame
src/aetherfall/main.py      Game state, turn flow, input, drawing, HUD
src/aetherfall/sound.py     optional sound playback (silent if unavailable)
tests/                      pytest suite; core tests need no display
```

Anything that decides *what happens* (damage, line of sight, poison ticks,
save validation) belongs in `core/` so it can be unit-tested headlessly.
`main.py` decides *when* it happens (turn order) and *how it looks*
(drawing, HUD, log wording, sounds).

## How a turn flows

1. The player acts: move/bump-attack, shoot (`F`), drink a healing
   potion (`Q`), drink a regeneration potion (`E`), wait (Space), or
   descend (`>`). Entering/cycling/cancelling bow targeting (`Tab`/`Esc`)
   is free. Illegal actions (wall bump, shooting with no legal target,
   descending while a boss ward seals the stairs) spend no turn.
2. The hero's status effects tick, healing before damage. Regeneration
   can keep the hero alive, then poison can still kill; if it does,
   enemies do not get a turn.
3. Each living enemy ticks its own statuses first (poison may kill it
   before it acts), then acts:
   - A ranged enemy with a legal shot **aims** for one turn. The aim is
     telegraphed with a drawn line, a `!` marker, a log line, and a sound,
     so the player can break line of sight, close to melee, or kill the
     archer. It fires next turn only if the shot is still legal.
   - Otherwise it pathfinds toward the hero (within aggro range) or
     melee-attacks when adjacent.
4. Descending ticks the hero's statuses, heals a little, and generates
   the next floor; enemies there do not get a free turn. A living boss
   blocks descending entirely.

Combat is deterministic: damage is attack minus defense (minimum 1), with
no dice rolls. Uncertainty comes from the dungeon layout and spawns, not
from hidden randomness in a fight.

## Ranged combat (`core/ranged.py`)

- Range is Euclidean, matching the field-of-view radius.
- Shots need a clear line between tile centers; walls block, and arrows
  cannot slip through the diagonal corner between two walls.
- Minimum range is 2 tiles: adjacent targets are a melee problem.
- Plain `F` quick-shots the first suggested target. `Tab` enters manual
  targeting and cycles legal targets; `F` confirms and `Esc` cancels.
  Suggested order is aiming enemies first, then nearest, lowest HP, and
  deterministic position/name/key tie-breakers. The selected target gets
  a crosshair, `TARGET` label, and HUD name/range/HP. Entering, cycling,
  cancelling, and invalid selections spend neither turn nor arrow.

## Status effects (`core/status.py`, `data/status_effects.json`)

- Definitions are data: `name`, `duration`, and `damage_per_turn` and/or
  `healing_per_turn`.
- Reapplying refreshes instead of stacking (longer duration and stronger
  damage/healing win), which keeps the HUD readable.
- Healing ticks before damage, so regeneration can keep a poisoned
  combatant alive before poison ticks. Poison ignores defense;
  regeneration caps at max HP. Health potions cure poison, not
  regeneration.
- The HUD names statuses and remaining turns in text; rings/markers on
  fighters are second signals, never the only ones.

## Adding content

- **Enemy:** add an entry to `data/enemies.json` (`name`, `hp`, `attack`,
  `defense`, `speed`, `tier`, `color`). Optional: `ranged_range` +
  `ranged_attack` for a shooter, `status_on_hit` for a poisoner, and
  `boss: true` for the fifth-level boss (excluded from normal spawns).
- **Item:** add an entry to `data/items.json`. Kinds are `potion`
  (`heal`, optional `cures_status`/`grants_status`), `weapon` (`damage`,
  `range`, optional `status_on_hit`), and `ammo` (`amount` per pickup).
- **Status:** add an entry to `data/status_effects.json`, then reference
  its key from an enemy or item. Damage/healing statuses are data-driven;
  new *kinds* of effect (such as stun) need core code plus tests.

Data tests validate these files, including that status references exist.

## Boss floors

Every fifth level spawns exactly one data-defined boss near the stairs,
deterministically for the seed/level and never sharing a tile with the
hero, stairs, enemies, or items. The Aether Warden reuses telegraphed
ranged attacks and poison. While it lives, its ward seals the stairs and
descending spends no turn. Defeating it grants a one-time reward and
unblocks descending. Boss identity/state and reward-claimed state are
saved; targeting mode is transient and is not saved.

## Save/load (`core/savegame.py`)

`F5` saves and `F9` loads a single run as versioned JSON
(`~/.aetherfall/savegame.json`, or `$AETHERFALL_SAVE_PATH`). The format
stores the grid as `#`/`.` rows, rooms, stairs, hero, enemies (including
aiming, statuses, and boss identity), floor items, inventory, explored
tiles, log, seed, level, turn count, and boss-reward state. Visible tiles
are recomputed on load. Every field is validated; corrupt saves raise
`SaveError` with a readable reason and never half-replace the current
game. Writes are atomic (temp file, then replace). Additive optional
fields default safely so 0.3.0 version-1 saves still load; incompatible
changes must bump `SAVE_VERSION` and keep rejection/migration tests.

## Invariants worth preserving

- No two living combatants share a tile; spawns avoid the hero, stairs,
  each other, and floor items.
- Explored tiles only grow within a floor; visible tiles are always a
  subset of explored.
- A failed player action spends neither a turn nor a resource.
- A living boss seals the stairs; defeating it grants its reward once.
- The log explains every state change that matters (targeting, aim,
  poison, regeneration, cure, boss ward/reward, pickup, death) in words,
  not just color.
- Generation is deterministic per seed, so bug reports can include a seed
  and reproduce the exact dungeon.

## Testing

```bash
pytest -q
ruff check src tests tools
```

Headless smoke tests can drive `Game` directly and render with dummy SDL
drivers (`SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`). Actual window
rendering and audible sound still need a human check on a real display.
