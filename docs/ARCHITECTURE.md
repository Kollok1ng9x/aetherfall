# Aetherfall architecture

This page is organized by task: what you want to change, where it lives,
and which rules to preserve. For setup and pull-request basics, start with
[CONTRIBUTING.md](../CONTRIBUTING.md).

## The one big rule: headless core, pygame front end

```text
data/*.json                 content: enemies, items, status effects
src/aetherfall/core/        simulation rules — never imports pygame
src/aetherfall/main.py      Game state, turn flow, input, HUD
src/aetherfall/sprites.py   code-drawn sprite tiles + shapes fallback
src/aetherfall/sound.py     optional sound playback (silent if unavailable)
tests/                      pytest suite; core tests need no display
```

Anything that decides *what happens* (damage, line of sight, poison ticks,
save validation) belongs in `core/` so it can be unit-tested headlessly.
`main.py` decides *when* it happens (turn order) and *how it looks*
(drawing, HUD, log wording, sounds).

## How a turn flows

1. The player acts: move/bump-attack, shoot (`F`), throw a stun bomb
   (`G`), drink a healing potion (`Q`), drink a regeneration potion
   (`E`), wait (Space), or descend (`>`). Entering/cycling/cancelling
   targeting (`Tab`/`Esc`) is free. Illegal actions (wall bump,
   shooting/throwing with no legal target, descending while a boss
   ward seals the stairs) spend no turn. If the hero is stunned, the
   first turn-spending action attempt is the lost action instead:
   statuses tick, the stun is consumed, then enemies act. Free
   actions (targeting cancel, save/load, restart) never waste it.
2. The hero's status effects tick after a normal action, healing
   before damage. Regeneration can keep the hero alive, then poison
   can still kill; if it does, enemies do not get a turn.
3. Each living enemy ticks its own statuses first (poison may kill it
   before it acts); a stunned enemy then loses its action and any
   held aim. Otherwise it acts:
   - A ranged enemy with a legal shot **aims** for one turn. The aim is
     telegraphed with a drawn line, a `!` marker, a log line, and a sound,
     so the player can break line of sight, close to melee, or kill the
     archer. It fires next turn only if the shot is still legal.
   - Otherwise it pathfinds toward the hero (within aggro range) or
     melee-attacks when adjacent.
4. Descending ticks the hero's statuses, heals a little, and generates
   the next floor; enemies there do not get a free turn. A living boss
   blocks descending entirely.

Combat is deterministic: damage is attack minus effective defense
(base defense plus equipped armor bonus, minimum 1), with no dice
rolls. Uncertainty comes from the dungeon layout and spawns, not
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

- Definitions are data: `name`, `duration`, and `damage_per_turn`,
  `healing_per_turn`, and/or `skips_turn` (stun).
- Reapplying refreshes instead of stacking (longer duration and stronger
  damage/healing win), which keeps the HUD readable.
- Healing ticks before damage, so regeneration can keep a poisoned
  combatant alive before poison ticks. Poison ignores defense;
  regeneration caps at max HP. Health potions cure poison, not
  regeneration or stun.
- Stun is consumed after regeneration/poison tick
  (`core/status.py: consume_stun`): the victim loses exactly that
  action and drops any held aim, so a stunned archer/boss must spend
  a fresh turn aiming after recovering. Recovering grants one turn
  of stun immunity (`stun_immunity`), so stun can never lock a
  fighter out forever — the pattern is stun, one free action, then
  stun may land again. Sources: cultist melee hits stun the hero;
  stun bombs (thrown with `G`, Tab-targetable, range/line-of-sight
  like the bow) stun enemies. Failed throws spend neither bomb nor
  turn; throwing at a steadied target spends both and the log says
  the target shook it off.
- The HUD names statuses and remaining turns in text; rings/markers on
  fighters are second signals, never the only ones.

## Adding content

- **Enemy:** add an entry to `data/enemies.json` (`name`, `hp`, `attack`,
  `defense`, `speed`, `tier`, `color`). Optional: `ranged_range` +
  `ranged_attack` for a shooter, `status_on_hit` for a poisoner, and
  `boss: true` for the fifth-level boss (excluded from normal spawns).
- **Item:** add an entry to `data/items.json`. Kinds are `potion`
  (`heal`, optional `cures_status`/`grants_status`), `weapon` (`damage`,
  `range`, optional `status_on_hit`), `ammo` (`amount` per pickup),
  `armor` (`defense_bonus`), and `bomb` (`range` + `status_on_hit`).
  Guaranteed spawns (regeneration, stun bomb, armor, arrows) are
  planned in `Game._spawn_items`; add new guaranteed content there.
- **Armor:** one slot on the fighter (`armor_bonus`/`armor_key`/
  `armor_name`). `core/items.py: equip_armor` only equips strictly
  better armor; equal/worse stays on the floor and replaced armor
  drops in place, so a better piece is never silently destroyed.
  `Fighter.effective_defense` (base + armor) is what combat uses.
- **Status:** add an entry to `data/status_effects.json`, then reference
  its key from an enemy or item. Damage/healing/stun statuses are
  data-driven; new *kinds* of effect need core code plus tests.
- **Sprite:** add a `_draw_<key>_sprite` function in
  `src/aetherfall/sprites.py` and register it in `_FIGHTER_SPRITES`
  (enemies) — items dispatch by `kind`. Sprites are original pygame
  geometry at 24px tiles; keep silhouettes distinct without color.
  Unknown keys render as a diamond glyph until drawn.

Data tests validate these files, including that status references exist.

## Rendering (`sprites.py`)

`main.draw(..., renderer=None)` resolves the mode via
`AETHERFALL_RENDERER` (`sprites` default, `shapes` for the original
colored circles/rectangles with letter glyphs). Sprite drawing is
exception-safe per tile: a failing sprite falls back to shapes for
that tile instead of crashing the frame. Target crosshair/label,
boss ring/label, aiming line/`!`, and poison/regeneration/stun
markers are drawn in both modes; explored-but-unseen tiles and
remembered stairs are dimmed in both modes. Headless tests render
both modes with dummy SDL drivers and compare pixel signatures.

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
aiming, statuses, stun immunity, equipped armor, and boss identity),
floor items, inventory, explored
tiles, log, seed, level, turn count, and boss-reward state. Visible tiles
are recomputed on load. Every field is validated; corrupt saves raise
`SaveError` with a readable reason and never half-replace the current
game. Writes are atomic (temp file, then replace). Additive optional
fields default safely so 0.3.0/0.4.0 version-1 saves still load;
incompatible
changes must bump `SAVE_VERSION` and keep rejection/migration tests.

## Invariants worth preserving

- No two living combatants share a tile; spawns avoid the hero, stairs,
  each other, and floor items.
- Explored tiles only grow within a floor; visible tiles are always a
  subset of explored.
- A failed player action spends neither a turn nor a resource.
- A living boss seals the stairs; defeating it grants its reward once.
- Stun costs exactly one action, cancels held aim, and recovering
  grants one turn of stun immunity — no stun-locks.
- Only strictly better armor equips; replaced armor drops, never
  vanishes.
- The log explains every state change that matters (targeting, aim,
  poison, regeneration, stun, cure, boss ward/reward, pickup, equip,
  death) in words, not just color.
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
