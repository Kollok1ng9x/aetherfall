# Aetherfall architecture

This page is organized by task: what you want to change, where it lives,
and which rules to preserve. For setup and pull-request basics, start with
[CONTRIBUTING.md](../CONTRIBUTING.md).

## The one big rule: headless core, pygame front end

```text
data/*.json                 content: enemies, items, statuses, traps, elites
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

1. The player acts: move/bump-attack (stepping on a trap springs it
   immediately; a lethal trap ends the run before enemies act),
   shoot (`F`), throw a stun bomb
   (`G`) or frost bomb (`X`), drink a healing potion (`Q`), drink a
   regeneration potion (`E`), read a blink scroll (`B`), wait
   (Space), descend (`>`), or bump a locked door (unlocks and steps
   through with a brass key; without one it is a free wall bump).
   Entering/cycling/cancelling targeting (`Tab`/`Esc`) and toggling
   the palette (`C`) or large text (`T`) are free. Illegal actions (wall bump,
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
  `healing_per_turn`, `skips_turn` (stun, frozen), and/or
  `breaks_on_damage` (frozen).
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
- Frozen (duration 2, from frost bombs thrown with `X`,
  Tab-targetable) also skips actions, but any damage that reaches
  the victim shatters it early (`core/status.py: break_on_damage`,
  called from combat resolution, trap spikes, and poison ticks).
  Order is regeneration, then poison — a poison tick that breaks
  frozen lets the victim act that turn (for the hero,
  `_pre_ticked_turn` prevents a double tick) — then the skip is
  consumed. Breaking free grants the same one turn of immunity as
  recovering, so freeze cannot lock a fighter out either.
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
  `bomb` (`range` + `status_on_hit`), `scroll` (`effect`, e.g.
  `blink`), and `key` (unlocks one locked door). Guaranteed spawns
  (regeneration, stun bomb, blink scroll, frost bomb, brass key,
  armor, melee weapon, arrows) are planned in `Game._spawn_items`;
  add new guaranteed content there.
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
- **Trap:** add an entry to `data/traps.json` (`name`, `glyph`,
  `color`, plus `damage` and/or `status_on_hit`). Placement, reveal,
  and trigger rules live in `core/traps.py` and `Game._trigger_trap`;
  a trap with a new *kind* of effect needs core code plus tests.
- **Elite tuning:** edit `data/elites.json` (`min_level`, `chance`,
  `hp_multiplier`, attack bonuses, `drop_item`); see the elites
  section below. A new enemy automatically can spawn elite.
- **Sprite:** add a `_draw_<key>_sprite` function in
  `src/aetherfall/sprites.py` and register it in `_FIGHTER_SPRITES`
  (enemies) — items dispatch by `kind`. Sprites are original pygame
  geometry at 24px tiles; keep silhouettes distinct without color.
  Unknown keys render as a diamond glyph until drawn.

Data tests validate these files, including that status references exist.

## Rendering (`sprites.py`)

`main.draw(..., renderer=None, palette=None)` resolves the mode via
`AETHERFALL_RENDERER` (`sprites` default, `shapes` for the original
colored circles/rectangles with letter glyphs) and the palette from
the game unless overridden. Sprite drawing is
exception-safe per tile: a failing sprite falls back to shapes for
that tile instead of crashing the frame. Target crosshair/label,
boss ring/label, aiming line/`!`, and poison/regeneration/stun
markers are drawn in both modes; explored-but-unseen tiles and
remembered stairs are dimmed in both modes. Headless tests render
both modes with dummy SDL drivers and compare pixel signatures.

## Controls (`keybindings.py`)

Every action (move ×4, target, shoot, stun, frost, heal, regen,
blink, palette, large_text, wait, descend, cancel, save, load,
restart) has a
defaults-table entry;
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
override first. The difficulty menu keys (1/2/3, Enter/Esc, S for
seed entry, C for palette, T for large text) are fixed and take
precedence while the menu is open.

## Difficulty (`core/difficulty.py`)

Story/Normal/Hard scale existing knobs only — enemy HP/attack growth
per level, extra-spawn threshold level, guaranteed healing potions,
descend healing, boss HP/attack growth — through one frozen
dataclass table. Normal's numbers are test-locked to the pre-0.6.0
balance. Selection happens at run start (`Game.choosing_difficulty`,
keys 1/2/3 in `handle_key`, overlay in `main.draw`); restart reopens
the menu, and `choose_difficulty` refuses mid-run changes. The menu
also shows the run seed (S enters a new one) and the best record per
difficulty. The
chosen difficulty is saved (additive field; old saves load as
Normal) and shown in the HUD. Rules (combat, statuses, armor, boss
ward) never vary by difficulty.

## Traps (`core/traps.py`, `data/traps.json`)

Spike traps deal flat damage (armor does not reduce it); snare traps
inflict stun through the normal status rules, including stun
immunity. Placement is deterministic per floor seed with its own RNG
stream (level seed + 3, after enemies +1 and items +2), so traps
never change a seed's layout or spawns. Candidates are floor tiles in
rooms beyond the hero's spawn room, avoiding the stairs, enemy/item
spawns, and adjacency to other traps; count is 2 on level 1, +1 every
two levels, capped at 6, cycling through the data file so both kinds
appear. A trap is hidden until the hero steps on it or spots it from
an adjacent *visible* tile (never through a wall corner); once
revealed it stays revealed on the board (dimmed from memory) and on
the minimap once explored. Revealed traps still spring if stepped
on — walking around is the counterplay. Each trap triggers exactly
once, hero only; a spent trap is safe and drawn flattened/gray.
Hidden traps draw nothing anywhere, so rendering never leaks them.

## Best-run records (`core/records.py`)

One record per difficulty (deepest level, then most kills; turns and
seed stored for display/reproduction) in `~/.aetherfall/records.json`
or `$AETHERFALL_RECORDS`, as versioned JSON. `Game` only touches the
file when the front end passes `records_path` (direct construction
in tests/tools disables persistence); death offers the run via
`update_record`, which writes atomically only when the record is
beaten. Loading never raises: missing/corrupt files yield no records
and individually invalid entries are skipped, so a bad file is
replaced by the next beaten record. The difficulty menu shows each
best (`Game.difficulty_menu_lines`) and the death summary appends the
new-best note, which is also saved (`new_record_note`) so a loaded
dead run keeps its summary.

## Seeded runs (`core/seeds.py`)

A seed is a whole number from 0 to 2**31 - 1. Players enter one with
`--seed` (parsed as text in `main.parse_cli_args`, so invalid input
gets a readable message plus a random seed instead of an argparse
exit) or with **S** on the difficulty menu (`Game.enter_seed`;
digits/Backspace/Enter/Esc in `handle_key`, menu keys take
precedence over bindings). Launching or restarting without a seed
rolls a random one. The active seed is shown on the menu, in the
opening log, in the HUD, and in the death summary; the same seed and
difficulty reproduce floor 1's layout, spawns, and traps exactly
because every floor derives from the run seed.

## Palettes (`core/palette.py`)

Two palettes: `default` (data-file/front-end colors, unchanged) and
`colorblind` (Okabe–Ito style remaps). Definitions and selection are
headless core so they are unit-tested without a display; `sprites.py`
draw functions and `main.draw` accept a `palette` and resolve colors
through `fighter_color`/`item_color`/`trap_color`/`status_color`/
`semantic_color`. The colorblind set distinguishes hero, each enemy
type, key consumables, item kinds, traps, status markers,
boss/target/elite markers, and minimap markers by hue and brightness;
unknown data-file content falls back to a kind/generic color, never
invisible. Silhouettes, glyphs, and labels remain the non-color
signals in both palettes and renderers. Selection: **C** on the
difficulty menu (fixed) or in game (remappable `palette` action,
free, never wastes a stunned recovery), or `--palette
default|colorblind` at launch. The choice persists atomically in
`~/.aetherfall/settings.json` (or `$AETHERFALL_SETTINGS`, other keys
preserved); `--palette` overrides and re-saves it; missing/corrupt
settings mean the default palette and a failed write is logged, never
fatal. `Game` only touches the file when the front end passes
`palette_path` (like records); palette is a preference, not run
state, so it is not in saves and load/restart keep the current one.
The menu and HUD name the active palette.

## Blink scrolls (`core/blink.py`, `data/items.json`)

`blink_scroll` is a `scroll` item (`effect: "blink"`), carried and
counted like other consumables, with a guaranteed spawn from level 2
(appended last in the spawn plan so earlier guaranteed items keep
their tiles for a seed). Reading one (**B**, remappable `blink`)
teleports the hero to a uniformly random *visible* floor tile that
is never the hero's tile, the stairs, a living enemy, any trap, or a
floor item — so a blink never springs a trap or silently
picks up/equips/drops equipment; landing beside a trap/item is
possible and adjacency spotting applies after the blink. Field of
view is recomputed at the destination before enemies act (aiming
enemies then follow the normal legality rules). Success costs the
scroll and a turn; no scroll, or nowhere legal to blink to, spends
neither (the fizzle message says the scroll is kept); while stunned
the attempt is the lost action and the scroll is kept. Destinations
are sorted and chosen with an RNG derived from seed/level/turn, so
blinks reproduce exactly, including across save/load. The descend
sound is reused; the scroll has its own sprite and `%` shapes glyph;
the HUD shows the count.

## Elite enemies (`core/elites.py`, `data/elites.json`)

From level 3, each normally spawned enemy rolls 12% to spawn elite.
Rolls use their own floor-seeded RNG stream (level seed + 4, after
enemies +1, items +2, traps +3) in spawn order, so elites never
change a seed's layout, enemy types/positions, items, or traps —
only which enemies are elite; same seed + difficulty + level always
yields the same elites. Scaling applies after difficulty bonuses:
HP ×2 (rounded up), +2 melee and ranged attack; defense/speed/tier/
status-on-hit unchanged. The name gains the `Elite` prefix everywhere
(log, targeting, HUD) and both renderers/palettes draw a star marker
+ ring (`sprites.draw_elite_marker`); the shapes glyph keeps the
species initial. The boss spawns after the rolls and is never elite
(save validation also rejects boss+elite). Defeating an elite drops
a health potion on its tile exactly once, however it died: the drop
lands in `Game._record_kills` (the exactly-once kill funnel) guarded
by the saved `elite_drop_claimed` flag, even if an item already sits
there. Invalid `data/elites.json` fields fall back/clamp field by
field (`elite_settings_from_template`), so tuning can never crash
spawning or make an elite weaker than its base.

## Locked doors (`core/doors.py`)

From level 2, `place_locked_door` carves one locked door into a wall
beside a room beyond the spawn room, with a one-tile loot alcove
behind it (greater health potion; elixir from level 6), using its
own RNG stream (level seed + 5). The door tile stays `WALL` in the
grid while locked, so FOV, ranged line of sight, blink destinations,
and enemy A* all treat it as solid with no special cases; unlocking
flips it to `FLOOR`. The alcove's only non-wall neighbor is the door
and the door's only floor neighbors are the room tile and the
alcove, so the alcove is a dead end: it is never a shortcut and the
stairs stay reachable without the key by construction. A brass key
joins the guaranteed item plan whenever a door exists and spawns in
a normal room. Bump-unlock (`Game.player_move`) spends the key and
the turn and steps through; bumping without a key is a free wall
bump with a log explanation. Doors draw in both renderers (barred
slab + keyhole, `+` glyph in shapes; opened = open frame) and mark
on the minimap once explored. Door/alcove/locked state is saved
(additive `doors` field; load validates grid agreement).

## Large text (`core/palette.py` settings, `main.draw`)

The `large_text` preference shares `~/.aetherfall/settings.json`
with the palette (load/save helpers preserve each other's keys;
missing/corrupt means off). Selection: **T** on the difficulty menu
(fixed) or in game (remappable `large_text` action, free), or
`--large-text` / `--no-large-text` at launch (overrides and
re-saves). Like the palette it is a front-end preference, not run
state: not in saves, kept across load/restart. Rendering: a larger
bold white-on-black HUD/log font, a compact six-line
`Game.hud_lines` layout that fits beside the minimap at that font
(asserted with real font metrics in tests), one log line instead of
two, and a wider difficulty menu. The menu and HUD name the state.

## Minimap (`sprites.draw_minimap`, `Game.minimap_markers`)

`Game.minimap_markers` decides eligibility; `draw_minimap` only
renders. Explored tiles draw dimmed, visible tiles brighter,
unexplored tiles stay panel-dark. Stairs mark once explored. The
boss marks its exact tile only while currently visible; otherwise,
if the stairs are explored, the marker sits on the stairs (the boss
room) so the map never tracks the boss through walls. Revealed traps
mark once explored (orange X while live, gray dot once spent) and
explored doors mark as a square (filled center while locked);
hidden traps, enemies, and items are never marked. The panel anchors
to the HUD top-right (`minimap_rect`) clear of the log, in both
renderer modes.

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
aiming, statuses, stun immunity, equipped armor, boss identity, and
elite identity/drop state), floor items (including scroll `effect`),
traps (hidden/revealed/triggered), doors (position/alcove/locked),
inventory, explored
tiles, log, seed, level, turn count, difficulty, enemies defeated,
equipped weapon, boss-reward state, and the new-record note.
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
  grants one turn of stun immunity — no stun-locks. Frozen skips up
  to two actions but any damage shatters it, with the same immunity
  on breaking free — no freeze-locks.
- Only strictly better armor/weapons equip; replaced equipment
  drops, never vanishes. Weapon bonus is melee-only.
- Every defeated enemy is counted exactly once in the run summary,
  across floors and save/load.
- Traps never sit on the hero spawn room, stairs, or enemy/item
  spawns; hidden traps are never drawn or minimap-marked; each trap
  triggers at most once, and only for the hero.
- A best-run record is replaced only by a deeper run, or the same
  depth with more kills; corrupt records never crash the game.
- An invalid entered seed never crashes or blocks run start: it is
  rejected with a message and a random seed is used instead.
- The palette toggle is always reachable (menu C, in-game action,
  `--palette`) and free; a corrupt settings file means the default
  palette, never a crash. Color is never the only signal.
- A blink destination is always a visible floor tile that is not the
  stairs, an enemy, a trap, or an item; a fizzled blink spends
  neither scroll nor turn.
- Elites never include the boss, never change a seed's layout or
  spawns, and drop their potion exactly once.
- A locked door's alcove is a dead end: the stairs and the brass
  key are always reachable without unlocking, and nothing paths,
  sees, or blinks through a locked door.
- Large text is always reachable (menu T, in-game action,
  `--large-text`) and free; its HUD lines fit beside the minimap.
- The log explains every state change that matters (targeting, aim,
  poison, regeneration, stun, cure, boss ward/reward, pickup, equip,
  death, run summary) in words, not just color.
- Generation is deterministic per seed, so bug reports can include a seed
  and reproduce the exact dungeon (layout, spawns, and traps).

## Testing

```bash
pytest -q
ruff check src tests tools
```

Headless smoke tests can drive `Game` directly and render with dummy SDL
drivers (`SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`). Actual window
rendering and audible sound still need a human check on a real display.
