# Aetherfall architecture

This page is organized by task: what you want to change, where it lives,
and which rules to preserve. For setup and pull-request basics, start with
[CONTRIBUTING.md](../CONTRIBUTING.md).

## The one big rule: headless core, pygame front end

```text
data/*.json                 content: enemies, items, status effects
src/aetherfall/core/        simulation rules — never imports pygame
src/aetherfall/main.py      Game state, turn flow, input, HUD
src/aetherfall/keybindings.py  remappable controls + JSON config
src/aetherfall/sprites.py   code-drawn sprite tiles, minimap, shapes fallback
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
  `range`, optional `status_on_hit` — the bow), `ammo` (`amount` per
  pickup), `armor` (`defense_bonus`), `melee_weapon` (`attack_bonus`),
  and `bomb` (`range` + `status_on_hit`). Guaranteed spawns
  (regeneration, stun bomb, armor, melee weapon, arrows) are planned
  in `Game._spawn_items`; add new guaranteed content there.
- **Armor:** one slot on the fighter (`armor_bonus`/`armor_key`/
  `armor_name`). `core/items.py: equip_armor` only equips strictly
  better armor; equal/worse stays on the floor and replaced armor
  drops in place, so a better piece is never silently destroyed.
  `Fighter.effective_defense` (base + armor) is what combat uses.
- **Melee weapon:** one slot (`weapon_bonus`/`weapon_key`/
  `weapon_name`), mirroring armor: `equip_weapon` only equips strictly
  better weapons, replaced weapons drop in place, and
  `Fighter.effective_attack` (base + weapon) is melee-only — ranged
  `damage_value` never includes it. The kind is `melee_weapon`, not
  `weapon`, so bow lookup can never mistake a sword for a bow.
- **Run summary:** `Game.enemies_defeated` counts each enemy exactly
  once via `_record_kills` (counted-id set reset per floor, seeded
  from dead enemies on load), whatever killed it — melee, bow,
  poison, or boss. On death `_announce_death` appends the summary
  (difficulty/depth/turns/kills/seed) as its own final log line and
  the HUD effects line shows it, so it is never overwritten.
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

## Controls (`keybindings.py`)

Every action (move ×4, target, shoot, stun, heal, regen, wait,
descend, cancel, save, load, restart) has a defaults-table entry;
`main.handle_key` dispatches through the active bindings, and HUD/log
text is generated from them (`controls_text`, `action_keys_text`) so
remaps are always what the game advertises. Overrides come from
`~/.aetherfall/keybindings.json` (or `$AETHERFALL_KEYBINDINGS`) as
`{"action": "key" | ["key", ...]}` using pygame key names plus
aliases (`esc`, `enter`, `greater`, `period`). Overrides apply in
canonical action order; unknown actions/keys and duplicates against
the current table are reported and ignored with defaults kept, so
the result is always complete and duplicate-free. Note the ordering
consequence: to reuse a key, free it with an earlier action's
override first. The difficulty menu keys (1/2/3, Enter/Esc) are
fixed and take precedence while the menu is open.

## Difficulty (`core/difficulty.py`)

Story/Normal/Hard scale existing knobs only — enemy HP/attack growth
per level, extra-spawn threshold level, guaranteed healing potions,
descend healing, boss HP/attack growth — through one frozen
dataclass table. Normal's numbers are test-locked to the pre-0.6.0
balance. Selection happens at run start (`Game.choosing_difficulty`,
keys 1/2/3 in `handle_key`, overlay in `main.draw`); restart reopens
the menu, and `choose_difficulty` refuses mid-run changes. The
chosen difficulty is saved (additive field; old saves load as
Normal) and shown in the HUD. Rules (combat, statuses, armor, boss
ward) never vary by difficulty.

## Minimap (`sprites.draw_minimap`, `Game.minimap_markers`)

`Game.minimap_markers` decides eligibility; `draw_minimap` only
renders. Explored tiles draw dimmed, visible tiles brighter,
unexplored tiles stay panel-dark. Stairs mark once explored. The
boss marks its exact tile only while currently visible; otherwise,
if the stairs are explored, the marker sits on the stairs (the boss
room) so the map never tracks the boss through walls. Enemies and
items are never marked. The panel anchors to the HUD top-right
(`minimap_rect`) clear of the log, in both renderer modes.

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
tiles, log, seed, level, turn count, difficulty, enemies defeated,
equipped weapon, and boss-reward state.
Visible tiles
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
  subset of explored. The minimap reveals nothing beyond explored
  geometry, explored stairs, and the boss rules above.
- Keybindings are always complete and duplicate-free; a bad config
  falls back to defaults with readable errors.
- Normal difficulty numbers never drift from the classic balance
  without a deliberate, test-updating change.
- A failed player action spends neither a turn nor a resource.
- A living boss seals the stairs; defeating it grants its reward once.
- Stun costs exactly one action, cancels held aim, and recovering
  grants one turn of stun immunity — no stun-locks.
- Only strictly better armor/weapons equip; replaced equipment
  drops, never vanishes. Weapon bonus is melee-only.
- Every defeated enemy is counted exactly once in the run summary,
  across floors and save/load.
- The log explains every state change that matters (targeting, aim,
  poison, regeneration, stun, cure, boss ward/reward, pickup, equip,
  death, run summary) in words, not just color.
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
