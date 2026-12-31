# Aetherfall architecture

This page is organized by task: what you want to change, where it lives,
and which rules to preserve. For setup and pull-request basics, start with
[CONTRIBUTING.md](../CONTRIBUTING.md).

## The one big rule: headless core, pygame front end

```text
data/*.json                 content: enemies, items, statuses, traps, elites, shrines, relics, merchant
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

## Diagrams

GitHub renders these Mermaid diagrams inline. They are maps, not specs:
the prose sections below (and the tests) are the contract.

### System map

```mermaid
flowchart TD
    data["data/*.json<br/>enemies · items · statuses<br/>traps · elites · shrines"]
    core["src/aetherfall/core/<br/>headless simulation rules<br/>(never imports pygame)"]
    game["main.py · Game<br/>turn flow · input · HUD · log"]
    keys["keybindings.py<br/>remappable controls"]
    render["sprites.py + *_render.py<br/>pseudo-3D tiles · telegraphs<br/>minimap · shapes fallback"]
    sound["sound.py<br/>procedural cues, optional"]
    files["~/.aetherfall/<br/>save · settings · keybindings<br/>records · history"]
    tests["tests/ (pytest, headless)<br/>tools/ screenshot · balance · frame time"]

    data -->|"templates, validated/clamped"| game
    core -->|"damage, FOV, pathfinding,<br/>status ticks, save validation"| game
    keys --> game
    game -->|"state + now_ms"| render
    game -->|"cue names"| sound
    game <-->|"atomic JSON, additive fields"| files
    tests -.->|"exercise"| core
    tests -.->|"render dummy-SDL frames"| render
```

### Turn flow

Free actions (overlays, targeting cancel, palette/mute/lighting toggles,
save/load) never spend a turn and never waste a stunned/frozen recovery;
only a legal turn-spending action advances the sequence.

```mermaid
sequenceDiagram
    participant P as Player
    participant G as Game (main.py)
    participant C as core rules
    participant E as Enemies

    P->>G: action (move, shoot, item, wait, descend…)
    alt illegal or free action
        G-->>P: log explanation, no turn spent
    else hero stunned/frozen
        G->>C: tick hero statuses, consume the skip
        G->>E: enemy phase
    else legal action
        G->>C: resolve (combat, trap, shrine, pickup…)
        G->>C: tick hero statuses (heal before damage)
        alt hero died to poison/trap
            G-->>P: death summary + share line
        else
            G->>E: each enemy ticks statuses, then aims / moves / attacks
            E-->>G: telegraphed aims, hits, deaths (exactly-once kill funnel)
            G-->>P: redraw board, HUD, log
        end
    end
```

### Floor generation: one seed, separate RNG streams

Every floor derives from the run seed, and each system rolls on its own
offset stream, placed after the systems before it. That is why adding
traps, elites, doors, or shrines never moved a seed's layout or spawns —
and why new systems must claim a fresh offset instead of sharing one.

```mermaid
flowchart LR
    seed["run seed + level"] --> layout["map_gen<br/>rooms + corridors"]
    layout --> enemies["enemies (+1)"]
    enemies --> items["items (+2)"]
    items --> traps["traps (+3)"]
    traps --> elites["elite rolls (+4)"]
    elites --> doors["locked door (+5)"]
    doors --> shrine["healing shrine (+6)"]
    shrine --> ward["ward shrine (+7)"]
    ward --> floor["playable floor<br/>stairs reachable,<br/>boss seals stairs"]
```

Presentation dressing (torches, decor, decals, ambient particles) is
hash-placed from tile coordinates instead of rolling on any stream, so
it can never shift gameplay either.

### Render pipeline (sprites mode)

Layers draw back-to-front; information the player must act on
(telegraphs, markers, HUD) always sits above atmosphere, and nothing
unseen is ever drawn or hinted.

```mermaid
flowchart TD
    tiles["tiles: pseudo-3D walls/floors,<br/>biome tint, texture, ambient occlusion"]
    dress["dressing: decor, decals, wet floor,<br/>footprints, ambient particles"]
    light["torch falloff + vignette + color grade<br/>(memory never brightened)"]
    ents["entities depth-sorted: items, shrines,<br/>fighters, shadows, cloak, glow trails"]
    tele["telegraphs: dashed aim line, brackets,<br/>hatched danger zone, countdown pips"]
    hud["HUD · log · minimap · overlays<br/>(never shaken, never dimmed)"]
    tiles --> dress --> light --> ents --> tele --> hud
```

The shapes fallback (`AETHERFALL_RENDERER=shapes`) draws flat tiles with
letter glyphs but the same markers, telegraphs, and HUD, so combat reads
identically; reduced motion (F3) and effects intensity (F4) calm or
remove the animated layers without touching rules.

### Game states

```mermaid
stateDiagram-v2
    [*] --> Tutorial: first launch
    [*] --> Menu: later launches
    Tutorial --> Menu: finish or Esc-skip
    Menu --> Playing: pick difficulty/class/seed
    Playing --> Targeting: Tab
    Targeting --> Playing: F confirm / Esc cancel (free)
    Playing --> Overlay: I / L / P / F1 (free)
    Overlay --> Playing: Esc or same key (free)
    Menu --> Overlay: I / L / P / F1 (free)
    Overlay --> Menu: Esc
    Playing --> Dead: HP reaches 0
    Dead --> Menu: R restart
    Playing --> Menu: R restart
```

## How a turn flows

1. The player acts: move/bump-attack (stepping on a trap springs it
   immediately; a lethal trap ends the run before enemies act;
   stepping onto a healing shrine while hurt uses it, at full HP it
   stays ready, stepping onto a ward shrine clears poison/stun/
   frozen and steadies (with nothing to clear while steadied it
   stays ready), and a spent shrine is ordinary floor; stepping
   onto a rare forge anvil opens its tempering choice after the
   turn resolves — weapon or armor +1 tier to tier 3, paid in
   burned consumable offerings or gold, choosing costs a turn,
   Esc declines free),

   onto a rare campfire opens a free rest/fletch/sharpen choice
   overlay — choosing costs a turn, Esc leaves it ready — and its
   3x3 firelight is a safe zone enemies cannot enter or attack
   into and the hero cannot attack out of),

   shoot (`F`), throw a stun bomb
   (`G`) or frost bomb (`X`), use a smoke bomb (`V`), drink a
   healing potion (`Q`), drink a
   regeneration potion (`E`), read a blink scroll (`B`), wait
   (Space), descend (`>`), or bump a locked door (unlocks and steps
   through with a brass key; without one it is a free wall bump).
   Entering/cycling/cancelling targeting (`Tab`/`Esc`), toggling
   the palette (`C`), large text (`T`), sound (`M`), or fullscreen
   (`F11`), and
   opening/closing/cycling the inventory (`I`), inspect (`L`),
   records (`P`), or help (`F1`) overlays are free. Illegal actions (wall bump,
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
     melee-attacks when adjacent. Data-driven behaviors
     (`core/enemy_ai.py`, the `behavior` field in `data/enemies.json`)
     bend that movement without touching the telegraph: pack enemies
     (Cave Bat) flank while a packmate is near, cowards (Goblin
     Skirmisher) flee at low HP and fight only when cornered, and
     keepers (Cultist) hold 2 tiles away, striking only when cornered
     or the hero is stunned/frozen. Elites and bosses never flee.
4. Descending ticks the hero's statuses, heals a little, and generates
   the next floor; enemies there do not get a free turn. A living boss
   blocks descending entirely.

Combat is deterministic: damage is attack minus effective defense
(base defense plus equipped armor bonus, minimum 1), with no dice
rolls. Uncertainty comes from the dungeon layout and spawns, not
from hidden randomness in a fight.

## Talents (`core/talents.py`)

Felling a boss offers a free 1-of-3 choice from a pool of twelve
run-long talents (stat, bow, potion, descend, cooldown, thorn,
kill-heal, and sight effects); owned talents leave the pool, so the
set completes after twelve boss kills. The offer is deterministic
from the run seed, boss floor, and owned count, and both the owned
list and a pending unmade choice are saved additively — loading
resumes the same three options instead of rerolling. Baked-in
effects (attack/defense/max HP/thorns/immediate arrows) apply once
at claim time and ride in the saved fighter/inventory; the rest are
derived from the owned list at their point of use, so no effect can
double-apply across save/load. The choice overlay cannot be
dismissed or replaced — 1/2/3 claims, other keys wait (F11 still
works) — and dying with a choice pending clears it.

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
  Tab-targetable, and from frost wraith hits — tier-3 ranged
  enemies whose telegraphed shots and melee both inflict it)
  also skips actions, but any damage that reaches
  the victim shatters it early (`core/status.py: break_on_damage`,
  called from combat resolution, trap spikes, and poison ticks).
  Order is regeneration, then poison — a poison tick that breaks
  frozen lets the victim act that turn (for the hero,
  `_pre_ticked_turn` prevents a double tick) — then the skip is
  consumed. Breaking free grants the same one turn of immunity as
  recovering, so freeze cannot lock a fighter out either.
- The HUD names statuses and remaining turns in text; rings/markers on
  fighters are second signals, never the only ones.
- HUD polish (`core/hud_polish.py`, painted by
  `hud_polish_render.py`) adds a buff/debuff chip bar with graphical
  ability cooldown pips in the board corner opposite the hero,
  HP mini-bars over damaged visible enemies, and an exact bow
  damage forecast while targeting (plate over the target, hatched
  forecast chunk on its mini-bar, full sentence in the HUD target
  line and targeting log). Presentation only: chips/pips read the
  same facts as the text HUD, mini-bars are visible-only, and the
  forecast mirrors `resolve_attack` (deterministic damage, on-hit
  status only if the target survives).

## Adding content

- **Enemy:** add an entry to `data/enemies.json` (`name`, `hp`, `attack`,
  `defense`, `speed`, `tier`, `color`). Optional: `ranged_range` +
  `ranged_attack` for a shooter, `status_on_hit` for a poisoner
  (or freezer — the frost wraith), and
  `boss: true` for the fifth-level boss (excluded from normal spawns).
  Adding an enemy to a tier pool changes enemy composition for
  existing seeds (same seed reproduces the new version's floor);
  say so in the changelog. Give it a sprite and a distinct
  colorblind color too (see below).
- **Item:** add an entry to `data/items.json`. Kinds are `potion`
  (`heal`, optional `cures_status`/`grants_status`), `weapon` (`damage`,
  `range`, optional `status_on_hit` — the bow), `ammo` (`amount` per
  pickup), `armor` (`defense_bonus`), `melee_weapon` (`attack_bonus`),
  `bomb` (`range` + `status_on_hit`), `scroll` (`effect`, e.g.
  `blink`), `key` (unlocks one locked door), and `smoke`
  (`smoke_turns`). Guaranteed spawns
  (regeneration, stun bomb, blink scroll, frost bomb, brass key,
  smoke bomb,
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
- **Enchanted gear:** edit `data/enchantments.json` (definitions plus
  `drops` tuning); see the enchanted-gear section below. Armor and
  melee weapons may carry one enchantment (+1, lifesteal, thorns);
  auto-equip compares gear score (bonus + enchant score), so
  sidegrades tie and are never auto-swapped away.
- **Run summary:** `Game.enemies_defeated` counts each enemy exactly
  once via `_record_kills` (counted-id set reset per floor, seeded
  from dead enemies on load), whatever killed it — melee, bow,
  poison, or boss. On death `_announce_death` appends the summary
  (difficulty/depth/turns/kills/seed) as its own final log line,
  then the copy-friendly share line (`core/records.py:
  run_summary_line` — `Aetherfall <version> | <difficulty> | seed N
  | depth D | K kills | T turns | fallen`, fields matching the
  past-runs history entry) as the last log line; the HUD effects
  line shows the share line alone (so it fits large text beside
  the minimap) and a centered death banner carries it as its
  middle line, so it is never overwritten.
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
- **Shrine tuning:** edit `data/shrines.json` (healing shrine:
  `heal_fraction`; ward shrine: `effect: "ward"`, `ward_turns`;
  both: `min_level`, `chance`, `glyph`, `color`); see the shrines
  section below. Invalid fields fall back/clamp field by field,
  like elites.
- **Merchant tuning:** edit `data/merchant.json` (`chance`,
  `min_level`, per-item `prices`); stock, gold drops, and placement
  rules live in `core/merchant.py`. Gold is earned only from
  defeated enemies (deterministic per kill, paid exactly once with
  the kill count) and spent only at the merchant — there is no
  selling. Buying is a free action; the shop opens by bumping the
  merchant or pressing `F8` beside one, then a number key.

- **God shrines / patrons:** `core/gods.py` holds the patron table
  (boon+bane pairs), placement (level seed +25, level 2+, 30%, offer
  excludes the carried patron), and baked-delta apply/revert.
  Derived effects (bow/potion/descend/kill-heal) read the patron at
  point of use; the save carries only `patron` + `god_shrine`
  (additive). Stepping on the altar opens the free `god` overlay
  after that turn resolves; 1/2/3 chooses, Esc declines (stays
  ready, wait/step back on to reconsider), a later shrine switches.

- **Sprite:** add a `_draw_<key>_sprite` function in
  `src/aetherfall/sprites.py` and register it in `_FIGHTER_SPRITES`
  (enemies) — items dispatch by `kind`. Sprites are original pygame
  geometry at 24px tiles; keep silhouettes distinct without color.
  Unknown keys render as a diamond glyph until drawn.

Data tests validate these files, including that status references exist.

## Rendering (`sprites.py`)

`main.draw(..., renderer=None, palette=None, now_ms=0)` resolves the mode via
`AETHERFALL_RENDERER` (`sprites` default, `shapes` for the original
colored circles/rectangles with letter glyphs) and the palette from
the game unless overridden. Sprite drawing is
exception-safe per tile: a failing sprite falls back to shapes for
that tile instead of crashing the frame. Target crosshair/label,
boss ring/label, aiming line/`!`, poison/regeneration/stun/frozen
markers, doors, traps, and shrines (healing altar + `&` glyph,
ward shield + `§` glyph) are
drawn in both modes; explored-but-unseen tiles and remembered
stairs/doors/shrines are dimmed in both modes. Headless tests render
both modes with dummy SDL drivers and compare pixel signatures.

Pseudo-3D depth (0.15.0, math in pure `core/visuals.py`): sprites
walls extrude inside the tile (lit top face; brick front + shaded
side only above a known/explored floor tile, so unseen layout is
never revealed and buried walls stay one top surface), floors are
beveled, fighters/items/shrines cast drop shadows, and entities
draw depth-sorted by (row, column, layer). Torch lighting scales
visible tile colors by `torch_brightness(distance)` (1.25 → 0.68,
monotonic, floored) under a radial vignette drawn over tiles but
under entities/telegraphs/markers/HUD; `lit_color` refuses to
brighten explored memory. Animation is a frame observer
(`VisualEffects.observe`): HP drops become attacker lunge + victim
recoil + flash + floating `-N`, heals `+N`, deaths a fading ghost;
unseen changes are silent, baselines reset per floor, and nothing
is saved or read by rules. `now_ms` is injectable so frames render
deterministically in tests; the loop passes `pygame.time.get_ticks()`.
Lighting (F2 / `lighting` action / `--no-lighting`, default on) and
reduced motion (F3 / `reduced_motion` / `--reduced-motion`,
default off) persist in the settings file like the other
preferences; shapes mode ignores lighting and keeps flat tiles
(since 0.19.0 it shares the animation offsets/flash/numbers).

Living light + particles (0.16.0, also pure `core/visuals.py`):
`torch_flicker(now_ms)` is a deterministic ±3% sine sum;
`torch_brightness(distance, now_ms=...)` weights it by nearness so
the view edge keeps exactly the steady value and never drops below
the 0.68 floor, and `torch_warmth`/`warm_tint` add a warm cast that
eases to zero at the edge (memory tiles are never brightened or
warmed). Decorative wall torches come from
`wall_torch_positions(grid, level_seed)` — wall tiles with floor
below, spaced apart, capped, drawn from an XORed own RNG stream so
seed layout/spawns never shift; `main.draw` excludes door tiles,
draws torches only on explored tiles (dimmed from memory), and
lets only visible torches pool light onto visible tiles.
`VisualEffects` also bursts particles: visible deaths, visible
shrine spent-flips (observed via the `shrines=` argument), and a
queued descend burst that survives the per-floor reset; particles
are a deterministic golden-angle fan drawn under
telegraphs/markers/floaters, disabled by reduced motion, and
absent from the shapes fallback (which shows a `*` torch glyph).

Movement/combat juice (0.19.0, math in pure `core/motion.py`):
`VisualEffects.observe` also tracks per-fighter tile slides — a
visible single-tile step by a living fighter starts a 120ms
ease-out slide from its previous tile (or from its current visual
position when a step interrupts a slide, so rapid input retargets
without snapping and is never delayed); teleports, unseen moves,
deaths, and first sightings never slide, and slides/shake reset
with the observer per floor/load. `fighter_offset` combines slide
+ bob + lunge/recoil and is applied in both renderers; the ground
shadow follows the slide component only. Hero HP loss stamps a
board shake (`shake_offset`: deterministic damped oscillation,
≤3px, 180ms); `main.draw` renders the board to a scratch surface
only while shaking and blits it offset, so the HUD/log/minimap
never move. Floating numbers are capped (`MAX_FLOATERS`, oldest
dropped), outlined, larger in large-text mode, and drawn below
telegraphs/markers in both renderers; the hit flash adds a ring
to the wash so it reads by shape in both palettes. Reduced motion
zeroes slide/lunge/shake/rise (numbers static, flash remains). No
gameplay RNG is consumed and nothing is saved.

Stone & glow (0.20.0, math in pure `core/visuals.py`):
`tile_variant(x, y, salt=...)` is a pure integer hash of the tile
coordinates (salt decorrelates walls from floors), so floor
cracks/pebbles/flagstone seams and wall-top chips/front-face
bricks in `sprites.draw_tile` consume no RNG and can never shift
layout, spawns, or saves; every texture shade derives from the
already-lit/tinted/dimmed tile color, so biome tints, torch
falloff, and memory dimming carry through and palette colors are
never replaced. `glow_pulse(now_ms, phase, reduced_motion=...)`
drives `sprites.draw_glow` under visible items, stairs, and ready
shrines only (explored memory and spent shrines never glow, so
nothing unseen is revealed; reduced motion steadies it, shapes
skips it). `sprites.draw_panel` bevels menu/overlay/death panels
with corner rivets in sprites mode (flat in shapes), and
`draw_hp_bar` + `hp_bar_fraction`/`hp_bar_band` render the HUD HP
bar under the minimap beside the numeric HP text, with quarter
ticks so the level reads by position in both palettes.

Ambient depth (0.21.0, math in pure `core/visuals.py`):
`ao_edges(...)`/`ao_strip_alpha(step)` drive gradient strips in
`sprites.draw_tile` that darken a floor tile toward neighbouring
walls, deeper where two walls meet in a corner. `main.draw` passes
an edge only when that neighbour is a wall *and* explored, so
occlusion can never reveal unseen layout; alpha is capped under
half black so wall-adjacent traps/doors/items stay readable, and
memory tiles occlude like the rest of their dimmed texture.
`dust_motes(now_ms, hero, reduced_motion=...)` is a pure
golden-angle scatter (no RNG stream) of faint specks in a disc
around the hero, alpha fading at the disc edge; `main.draw` draws
only motes on visible tiles and only while torch lighting is on
(sprites only, below entities/markers), and reduced motion stills
them in place. Nothing is saved and no gameplay RNG is consumed.

Depth & motion (0.24.0): eased tile glides (pure `core/glide.py`,
resolved per frame by `core/visuals.VisualEffects`; logical tiles
are the only truth rules/saves see), framed shape-marker minimap
(pure `core/minimap.py`), room variety (pure
`core/room_features.py`; pillars/vault/decor placed after spawns on
their own RNG streams, connectivity-checked, decor presentation
only), boss alternation by data `boss_cycle` (Aether Warden /
Pyre Tyrant), shrine/boss-seal/low-HP sound cues, corrupt-save
hardening in `core/savegame.py` (readable `SaveError`, sanity caps,
failed loads never write), sync-tested `docs/ENEMIES.md` bestiary,
and `tools/frame_time.py` headless benchmark with pixel-identical
render caches. Save format stays version 1, additive.

Secret rooms (unreleased): pure `core/secret_rooms.py` places at
most one hidden 2x3 chamber per floor from level 2, last of all
on its own RNG stream (level seed + 16) in unclaimed wall mass,
so layouts/spawns never move. The fake-wall door stays `WALL`
until bumped open (inspecting beside it reveals the cracks for
free; a one-time draft clue hints nearby), making it a dead end
FOV/pathfinding/blink/teleport can never leak or enter early.
Its chest is a treasure cache or a mimic (35%) that wakes as a
normal melee enemy and drops the cache's main loot on death.
Saved additively as `secrets`; revealed door marks the minimap
with a hollow diamond, never before discovery.

Sealed vaults (unreleased): pure `core/sealed_vault.py` places at
most one 2x3 chamber per floor from level 3 (never on boss
floors), after secret rooms on its own RNG stream (level seed
+ 28) in unclaimed wall mass, so layouts/spawns never move. The
sealed door stays `WALL` until bumped open — no key; the price is
the elite guardian spawned inside (template and affix rolled on
the guardian stream + 29, elite by role via `core/elites.py`,
never a boss). The
chest's loot is rolled once at placement on the placement stream
(gear one tier band ahead of the floor's boss band, the boss
chest's consumables/arrows) and claimed by stepping on it, like
the boss chest. The chamber is a dead end by construction — the
stairs are never inside and the floor is fully completable
without it. Saved additively as `sealed_vault`; the door marks
the minimap like a locked door and the unopened chest like the
boss chest's.

Classes & omens (0.25.0): hero classes (pure
`core/hero_classes.py`; Wanderer identical to the pre-class hero,
per-class records in `core/records.py`, class saved additively
as `hero_class`; Shadow added later — frail, blink-scroll start,
+3 first-strike melee once per floor, and a first-strike-kill
class quest, both saved additively), depth events (pure `core/depth_events.py`;
own floor-seeded RNG stream, never on boss floors, saved
additively as `floor_event`), dart/alarm/teleport traps
(data-driven in `data/traps.json`, level-gated), animated title
backdrop (pure `core/title_backdrop.py`, hash-placed, contrast
guard pinned in tests), damage-direction chevron (pure
`core/damage_direction.py`, shape-first, never fully hidden by
effects intensity), and enemy death dissolve (pure
`core/death_dissolve.py`, hash-placed blocks/chunks plus
biome-tinted ash/spore/ember/frost/aether motes and an elite/boss
ring, rendered by `death_dissolve_render.py` under telegraphs;
shapes/high-contrast keep a fading tier outline, reduced motion a
few static motes, intensity 0 none). All
presentation math is headless and consumes no gameplay RNG;
reduced motion stills or simplifies every new effect. Save
format stays version 1, additive.

Bosses & story (0.26.0): boss health bar/intro banner (pure
`core/boss_bar.py`, rendering `boss_bar_render.py`; reveal
contract pinned in tests), enemy spawn-in reveal (pure
`core/spawn_animation.py`, visual anchors only), lore/flavor
text (pure `core/lore.py`, en/pt-BR table, settings-file
preference, never in the run save), accessibility (pure
`core/accessibility.py`: animation-speed clock scaling only
the renderer's animation time, plain-text log export with
symbols/abbreviations spelled out and repeats collapsed,
dyslexia-friendly text-spacing metrics rendered by
`text_render.py` in HUD/overlays/menu with wrap-not-truncate
reflow, F8/`--text-spacing`, settings-file preference), and
`tools/balance_sim.py` auto-play bot policies. All new
presentation math is headless, consumes no gameplay RNG, and
reduced motion stills or simplifies every new effect. Save
format stays version 1, additive.

Boss intro cinematic: on a boss's first sighting on a floor, a
~1.2s letterbox + centered name banner plays over the board
(pure `core/boss_intro.py`, rendering `boss_intro_render.py`),
under the boss bar so the bar stays readable. Seen-gated like
the boss bar (an unseen boss reveals nothing), once per
encounter, reset per floor, never saved, no gameplay RNG. Any
keypress skips it and is consumed by the skip (never spends a
turn); reduced motion is a static full-alpha banner with no
bars/slide/fade; effects intensity 0 shows no intro at all and
does not replay if raised mid-fight (50 halves the bar height,
banner stays full). Meaning is shape/text first -- `BOSS —
name`, sealed-stairs line, skip hint, eight-point stars, diamond
row, hatched letterbox edges -- identical flat shapes in both
renderers and palettes, large-text aware.
Biome mechanics (unreleased, pure `core/biome_mechanics.py`):
one terrain mechanic per non-Stone biome — Mossy regen moss
(3 patches, 3 charges of +1 HP at turn end, then withered),
Ember lava vents (3, shared 4-turn cycle, `!` plate + HUD
warning turn, 3 flat damage to hero or enemy caught standing),
Frost slick ice (6 tiles in clusters; stepping on slides the
hero exactly one extra tile, never chains or bump-attacks),
Aether rifts (1–2 pairs, twins 10+ tiles apart, landing never
re-triggers). Placed last on own stream (level seed +17),
outside spawn/stairs rooms on unclaimed tiles, so layout,
spawns, loot, and boss arenas never move. Blink/teleport never
land on a vent/rift by accident. Save format stays version 1,
additive (`biome_features`, `vent_timer`).
Hotseat co-op (experiment, pure `core/hotseat.py`): `--coop` /
`--players 2` / menu H. Two heroes share the floor and alternate
actions (P1 WASD + letters, P2 arrows/numpad), then foes act once;
each foe hunts the nearest living hero and a held telegraph
restarts if its target changes. Generation only ever sees P1, so
seed layout/spawns match solo; P2 spawns beside P1 afterwards.
Inventories/classes are per hero, either hero may descend
(bringing the partner; a fallen partner revives at 25% HP), and
the run ends only when both heroes fall. Co-op saves add
`coop`/`heroes`/`inventories`/`hero_classes`/`active_player`
additively (solo saves keep their classic shape) and never touch
solo records/history.
Seasonal events (unreleased branch): date-based festival
dressing (pure `core/seasonal.py`, rendering
`seasonal_render.py`) — Frostfall (Dec 15–Jan 5), Bloomtide
(Apr 1–14), Ember Solstice (Jun 18–Jul 2), Hollow Moon
(Oct 24–Nov 2), all original. Cosmetics are hash-placed
floor motifs (~1/19 floor tiles) and hero-following motes,
explored/visible-only, shape/glyph-first in both renderers,
and consume no gameplay RNG; reduced motion stills the
motes and high contrast suppresses them. The one mechanic
is a seasonal offering: one tile per floor placed last on
its own RNG stream (level seed + 19) beyond the spawn room
on a tile nothing else claimed, so layout/spawns/loot never
move; stepping onto it while hurt restores 3 HP once per
floor (never spent at full HP, blink/teleport never land on
it by accident). Toggleable free with F8 (remappable
`seasonal` action, preference in the settings file, default
on), `--seasonal-events/--no-seasonal-events`, and
`--seasonal-event {auto,off,<festival>}` to force one;
direct `Game` construction defaults off/date-independent so
tests never depend on today. The resolved festival and
offering save additively (`seasonal_event`,
`seasonal_offering`, `seasonal_offering_claimed`); a loaded
run keeps its festival across a date boundary, and an old
save adopts today's on load. Save format stays version 1,
additive.

Telegraph clarity (0.22.0, math in pure `core/telegraph.py`,
rendering in `telegraph.py`): the telegraphed-shot overlay draws
after lighting/glow/grade so markers never wash out — dashed
marching trajectory with dark underlay, corner brackets on archer
and hero, hatched hero danger zone, backed `!`, countdown pips.
Shape/pattern first, palette aim color second; the
high-contrast palette floors the pulse at full strength with
near-opaque hatching and heavier strokes (`telegraph_style`,
audited against WCAG contrast on black floor/white wall), and
the `!` plate flips below a top-row enemy instead of clipping.
Identical in both
renderers and palettes; 1Hz pulse, steady under reduced motion.

Biome atmosphere (0.22.0, math in pure `core/ambient.py`,
rendering in `ambient_render.py`): per-biome particle kind/motion
(dust/spores/embers/snow/aether; Stone Crypt delegates to the
0.21.0 dust motes unchanged) plus a capped full-board color grade
(neutral in the Stone Crypt). Hash-placed, no RNG stream; drawn
below entities/markers, visible tiles only, lighting on; reduced
motion stills particles and removes flicker. Nothing is saved.

Juice & clarity (0.23.0): hit-stop/effects intensity (pure
`core/effects.py`; F4 100/50/0, reduced motion forces 0, animation
timers pause, never the event loop), brightness levels (pure
`core/brightness.py`; F6 dim/normal/bright/vivid with an ambient
floor), richer palette-derived sprite shading in `sprites.py`,
menu/death layout (pure `core/menu.py`, rendering
`menu_render.py`), end-screen banner (pure `core/end_screen.py`:
staggered entrance, star/diamond outcome emblem, rising embers
vs sinking ash, framed run-summary row; fallen today, victory
ready for a future victory flow), low-HP vignette + pickup sparkle (pure
`core/low_health.py`, `low_health_render.py`), and status pips /
enemy intent (pure `core/status_display.py`). All presentation or
settings-file state; nothing enters the run save and no gameplay
RNG is consumed.

Dressed rooms & cloth (0.29.0): room decor (pure
`core/room_decor.py`, rendering `room_decor_render.py`) hash-places
rugs, wall banners, and pooled floor patches on explored tiles,
drawn over tiles under vignette/entities/telegraphs and skipped by
shapes/high-contrast; the hero cloak (pure `core/cloak.py`) is a
verlet ribbon that lags glides, streams on dashes, and sways at
idle (reduced motion = static drape, intensity 0 = removed); light
shafts (pure `core/light_shafts.py`, rendering
`light_shafts_render.py`) cast additive diagonal beams with dust
motes from visible torches/grates, clipped at unseen/solid tiles.
All presentation-only: no gameplay RNG, no save fields.

Ground & shadow (0.30.0): dynamic entity shadows (pure
`core/entity_shadows.py`, rendering `entity_shadows_render.py`)
steer soft fighter shadows from the nearest visible
torches/grates and the hero's torchlight, with the classic fixed
drop shadow as the intensity-0/lighting-off/shapes/high-contrast
fallback; footprint trails (pure `core/footprints.py`, rendering
`footprints_render.py`) fade boot/claw/dash-scuff prints in the
biome ground material on currently visible tiles only, so unseen
movement is never reported; wet floor (pure `core/wet_floor.py`,
rendering `wet_floor_render.py`) hash-places damp tiles by
biome/depth and smears visible hero/enemy/torch light into broken
specular streaks, kept off markers. All presentation-only: no
gameplay RNG, no save fields.

Loot beams (pure `core/loot_beams.py`, rendering
`loot_beams_render.py`): visible floor loot raises a soft
vertical beam with a tier-shaped ground ring (ellipse / diamond /
double ellipse / ticked ellipse) and rising sparkle motes. There
is no rarity/gold field yet, so tier (common..epic) is derived
from item stats (heal/bonuses/damage/kind; a future `rarity`,
`value`, or gold `amount` is honoured duck-typed). Height, width,
alpha, ring radius/shape, and mote count all grow with tier, so
rarity never reads by color alone; the colorblind palette remaps
beam colors to Okabe-Ito. Drawn over floor/decor under
entities/telegraphs, visible tiles only; intensity 0 removes
beams (classic item glow returns), reduced motion stills the
pulse and drops motes, and shapes/high-contrast keep only the
minimal ring outline. Deterministic from position/key/clock; no
gameplay RNG, no save fields.
Pickup fly-to-HUD (pure `core/pickup_fly.py`, rendering
`pickup_fly_render.py`): picking an item up arcs a kind-shaped
mote (circle potion, triangle ammo, square bomb, hexagon smoke,
bar scroll, ring key, shield armor, blade melee weapon, chevron
bow, diamond otherwise — shape encodes kind, never color alone)
from the pickup tile to the HUD line that counts it (inventory
counts, or the armor/weapon line for equipment; both text sizes),
with eased travel, a soft trail, and an arrival ring. Motes are
queued during the pickup turn and materialise on the next drawn
frame, staggered when several items are grabbed in one step; the
inventory count itself still lands instantly. Drawn over the HUD
under menus/overlays; reduced motion is instant (no arc),
effects intensity 0 removes it (50 dims and thins the trail),
and the shapes fallback is a simple diamond mote. Deterministic
from key/kind/tile/clock; no gameplay RNG, no save fields.
Elite/boss auras (pure `core/elite_aura.py`, rendering
`elite_aura_render.py`): a subtle pulsing ground ring under each
visible living elite (diamond, 4 vertex pips) and boss (double
octagon, 8 pips) — tier by shape, not color alone, in both
renderers (sprites adds a soft fill wash; shapes keeps the flat
outline). Drawn under entities/telegraphs and travelling with
the glide; reduced motion holds a steady ring, effects intensity
50 dims alpha only and 0 removes it, and unseen/dead/normal
fighters never resolve one. Presentation-only: deterministic
identity-hashed pulse, no RNG, no save fields.
Torch smoke (pure `core/torch_smoke.py`, rendering
`torch_smoke_render.py`): visible wall torches trail soft,
hash-phased smoke wisps that rise, grow, curl on a per-torch
draft, and fade up the wall face (one shared period per plume,
so the staggered ages never bunch). Alpha is capped and scaled
by effects intensity (0 removes it); reduced motion stills the
plume; shapes/high-contrast skip it; it draws below torches/
entities/telegraphs/markers. Only visible torches smoke — the
plume's shape is a fixed function of its torch, so its faint
haze over the unseen wall above reveals no layout. No gameplay
RNG, no save fields. (Distinct from `core/smoke.py`, the
smoke-bomb item.)
Parallax backdrop (pure `core/parallax.py`, rendering
`parallax_render.py`): two layers of faint distant architecture
(arches/pillars/towers/stalagmites/crystals by biome) stand in
the unexplored dark beyond the walls and shift a few px against
the hero's offset from board centre — near layer twice the far,
capped under a fifth of a tile — so the darkness reads as a
cavern with depth. Placement is a hash of seed/biome/slot and
never consults the grid, and the renderer clears every explored
tile from the overlay, so silhouettes can only show in darkness
and can never reveal layout or cover explored tiles/entities/
telegraphs/markers. Alpha is capped and scaled by effects
intensity (0 removes it); reduced motion zeroes the offset
(static backdrop); shapes/high-contrast and the tutorial skip
it. No gameplay RNG, no save fields.
Bloom & vignette: soft additive halos (pure `core/bloom.py`,
rendering `bloom_render.py`) spill from visible torches/grates,
the hero's carried light, ready shrines, stairs, items (magic
kinds stronger), and magic/elite/boss enemies — named, capped
sources blitted from cached radial sprites (alpha-bucketed, no
full-screen blur or per-frame allocation), scaled by effects
intensity/brightness, pulse stilled by reduced motion, absent
in shapes/high-contrast, drawn below entities/telegraphs. The
torch vignette feather is the smoothstep `vignette_alpha` curve
in the same module (starts just inside the torch radius, capped
so corners never crush memory to black), and its cached overlay
is keyed by strength so brightness cycling re-bakes. All
presentation-only: no gameplay RNG, no save fields.
Wall-face variety (pure `core/wall_variety.py`, rendering
`wall_variety_render.py`): sparse hash-placed cracks, vines,
narrow pennants, and unlit iron sconces dress explored wall
front faces (wall + floor below both explored, so unseen layout
never shows), mixed by biome — vines own the Mossy Depths,
cracks the Ember Halls — with density and wear rising slowly
with depth under hard caps. Kept off torches/grates/doors/
pillars/room-decor banners and spaced a tile apart, drawn over
tiles/dressing under vignette/entities/telegraphs; alpha
follows effects intensity (0 removes it), memory faces dim,
shapes/high-contrast/tutorial skip it. Shape-led kinds, no
gameplay RNG, no save fields.
Floor variety 2 (pure `core/floor_variety.py`, rendering
`floor_variety_render.py`): a second floor-dressing layer beside
room decor — one-tile runner rugs along a room's long axis, 3x3
mosaic medallions with the biome motif, wall-side drain grates
(root-choked/slag/ice/rune detail by biome), and corner bone
piles (skull, ribs, crossed long bones). Hash-placed per
seed/room/biome/depth with per-biome mix weights and floor caps,
kept off claimed tiles and the room-decor rugs/patches, kinds
never overlapping, spawn room free of drains/bones; wear chips
mosaics, frays runners, and gathers bones with depth. Explored
only, memory dimmed, alpha scaled by effects intensity (0
removes it), shapes/high-contrast/tutorial skip it. No gameplay
RNG, no save fields.
Per-class hero sprites (table in pure `core/class_sprites.py`,
rendering in `sprites.py`): Wanderer/Warden/Pyromancer/Shadow each
have a distinct cloak tint and hem pattern, body silhouette,
headwear, chest/shield emblem, off-hand prop, signature weapon
(sword/mace/ember staff/paired curved daggers), and class-styled
equipped dagger/sword/axe tiers; the verlet cloak ribbon uses the
same class colors, and shapes mode keeps the `H` glyph plus a
shape-coded class badge (diamond/square/triangle/crescent).
Shadow is defined in the appearance table ahead of its gameplay
class merge, so the renderer needs no change when that class
lands; unknown class keys fall back to Wanderer. Presentation
only: no gameplay RNG, no save fields beyond the existing
additive `hero_class`.

Crit pop (pure `core/crit_pop.py`, rendering `crit_pop_render.py`):
a heavy hit's floating damage number pops larger (1.45x settled,
brief 1.8x overshoot) over an eight-point starburst + expanding
ring with a radial spark burst and a `!` suffix — shape/text
first, never color alone, in both renderers and palettes (shapes
drops only the sparks). There is no crit mechanic in the rules
yet, so classification is presentation-only: observed damage of
7+ (`CRIT_DAMAGE`, above the hit-stop impact tier) or an explicit
`VisualEffects.note_crit` from a future crit site. Normal numbers
are unchanged; effects intensity 0 is the classic number exactly,
50 gentles the pop, and reduced motion is static larger text with
a steady starburst (no overshoot/ring/sparks). Same floater
anchor/rise/fade/cap and large-text font as normal numbers; no
gameplay RNG, no save fields.
Screen effects (pure `core/screen_effects.py`, rendering
`screen_effects_render.py`): three board-edge combat cues over
the blitted board, under HUD/menus/overlays. The damage arc is a
wide ellipse segment hugging the attacker's board edge (same
explicitly noted hits as the direction chevron, thickness by
damage) for peripheral-vision reads; the heal glow pairs soft
edge bands with an expanding ring around the hero on any observed
hero HP gain. Both are information: raw effects intensity scales
them with a floor, reduced motion makes them steady/short. The
chromatic hit flash — a ~220ms red/cyan channel-split ghost of
the board on observed hero damage — is pure juice and the most
gated effect in the game: its own persisted F8 option (default
on, `--chromatic-flash`/`--no-chromatic-flash`), effective
intensity, and reduced motion each remove it, and shapes/
high-contrast never draw it. No gameplay RNG, no save fields.
Biome weather (math in pure `core/weather.py`, rendering in
`weather_render.py`): each biome below the Stone Crypt has its
own weather, shape-distinct from the ambient particles — mossy
rain drips landing as splash rings, ember ash fall (pale grey
flakes, a few still warm), frost breath puffs over low mist
wisps, and aether aurora ribbons clipped per segment to visible
tiles. Hash-placed around the hero, no RNG stream, nothing
saved; drawn over tiles/dressing/shafts/wet floor but below
torches/entities/telegraphs/markers, visible tiles and lighting
only, skipped by shapes/high-contrast and the tutorial. Alpha
is capped per kind and scaled by effects intensity (0 removes
it); reduced motion freezes every cycle at its hash phase and
dims it, so the dressing stays still and faint.
Floor layouts (pure `core/map_gen.py`): four seeded generators —
classic rooms/corridors, a cellular cavern (chambers stamped across
a sector grid, winding tunnels, cellular smoothing, largest
component kept), a ring arena (central arena inside a wall band,
outer ring corridor, seeded spokes and cover blocks), and a
braided corridor maze (spanning tree plus loops, chambers at the
spawn zones). `layout_for_level` rolls on its own stream (level
seed + 21): level 1 is always classic, boss floors favor the ring,
other floors mix all four. Every layout returns rectangular spawn
zones under the classic contract — hero in `rooms[0]`, stairs in
`rooms[-1]`, zones non-overlapping, wall border, and every floor
tile reachable from the spawn (variants are repaired before
return: pockets carved at zone centers, corridors to any stranded
zone, stray floor walled off) — so spawns, doors, pillars, vaults,
and decor need no layout special cases. The layout key is saved
additively as `floor_layout` (older saves load as classic, unknown
keys are rejected) and announced in the descend log and help.

Depth biomes (0.18.0, table in pure `core/biomes.py`): two-floor
bands (Stone Crypt 1–2, Mossy Depths 3–4, Ember Halls 5–6, Frost
Vault 7–8, Aether Deep 9–10, cycling) tint floor/wall tiles in the
sprites renderer via `draw_tile(..., biome=game.biome)`, with an
accent-tinted floor speckle. `Game.biome` derives from `level`
alone — no save field, no seed/spawn effect, pre-0.18.0 saves get
the right theme — and only tiles are tinted, so fighter/item/
marker palette colors and their colorblind distinctness are
untouched; wall-over-floor luminance ordering is asserted per
biome in both palettes. The Stone Crypt tint is neutral (the
README screenshot is unchanged) and the shapes fallback is
untinted. The biome name/tagline appear in the opening/descend
log and the help overlay, so the theme is never color alone. To
add a biome, extend `BIOMES` (name, tagline, mild tints, accent)
and the band tests; keep tint factors within 0.7–1.35.

Endgame (pure `core/endgame.py`): past the victory depth, depth
16+ turns the biome cycle into its endgame variant (same keys,
deeper names/tints in `core/biomes.py` `ENDGAME_BIOMES`, derived
from depth alone) and adds crown-marked **champions** — 8% of
non-elite, non-boss spawns, capped at two per floor, HP x2.5 /
+3 attack / +1 defense, guaranteed Greater Health Potion drop
exactly once (`champion_drop_claimed`, saved additively; a fighter
is never boss/elite/champion at once). Champion rolls use their
own floor-seeded stream (level seed + 20) in spawn order, so
layout/types/positions/elites never move. At depth 20 (and every
20 after) the **Null Sovereign** (`final_boss: true` in
`data/enemies.json`, excluded from the `boss_cycle` rotation)
holds the boss floor instead of the cycle boss; `--no-final-boss`
opts out, and the choice is saved additively (`final_boss`, older
saves load with it on). Descending to depth 16 announces the
endgame in the log; help/inspect name champions and the final
boss in text, never by marker color alone.

The README screenshot (`docs/images/aetherfall.png`, 0.17.0) is a real
frame from this same `main.draw`, rendered headlessly by
`tools/render_screenshot.py`: dummy SDL drivers are set before pygame
is imported, the hero is walked toward the stairs through the normal
`Game.player_move` rules (pathfound with `core.pathfinding.astar`),
and `now_ms` is fixed, so field of view, explored memory, and the log
are honest in-play state and the image is deterministic for a given
seed/step count. The contributor front door around it — README,
`CONTRIBUTING.md` (first-PR walkthrough and the 7-day claim
reservation), `CODE_OF_CONDUCT.md`, and the issue/PR templates under
`.github/` — is guarded by `tests/test_community_docs.py`, which
checks the files exist, cross-link, and agree on the version.

## Controls (`keybindings.py`)

Every action (move ×4, target, shoot, stun, frost, smoke, heal,
regen, blink, palette, large_text, mute, lighting, reduced_motion,
inventory, help, inspect,
records, wait, descend, cancel, save, load, restart) has a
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
seed entry, C for palette, T for large text, M for sound, F2 for
lighting, F3 for reduced motion, I for
inventory, L for inspect, P for past runs, F1 for help) are fixed
and take precedence while the menu is open.
Defaults avoid stealing classic keys: help is F1 because H is
heal's alternate.

Touch/mouse (`core/touch.py`, `Game.handle_pointer` /
`advance_touch_path`): pointer play mirrors the keyboard rules —
same turns spent, free inspect/overlay-close. Left tap/click on
explored floor queues a click-to-move walk (one tile per enemy
phase, route dots + destination ring drawn); the path only crosses
explored floor, routes around spotted traps and visible enemies,
and interrupts on new danger, damage, any key, or a tap elsewhere,
so it can never reveal unseen layout. Tapping an adjacent enemy
bump-attacks, a visible enemy in bow range is shot, a farther one
is walked up to and attacked; right-tap inspects. On-screen
buttons (Potion/Bow/Wait/Inspect/Descend, counts in the labels)
overlay the board's bottom-right edge; menu class/difficulty rows
are tappable using the same layout math that draws them. The walk
queue is transient UI, never saved.

## Difficulty (`core/difficulty.py`)

Story/Normal/Hard scale existing knobs only — flat enemy HP/attack
base bonuses from level 1, enemy HP/attack growth per level,
extra-spawn threshold level, guaranteed healing potions, descend
healing, boss HP/attack growth — through one frozen dataclass
table. Balance history: through 0.12.0 Normal was test-locked to
the pre-0.6.0 "classic" balance; a first real playtest
(2026-12-19, seed 1234) found it "super easy" on levels 1–2, so
in 0.13.0 Normal deliberately moved up (flat base bonuses from
level 1, extra spawns from level 2, less descend healing, harder
boss growth), Hard moved up further to preserve the gap (extra
spawns from level 1), and Story kept its classic numbers exactly.
The current table (before → after in the 0.13.0 changelog) is
test-locked as a deliberate balance, and validated by the
deterministic encounter simulation in `tools/balance_sim.py`
(asserted in `tests/test_balance.py`): it generates the real
floor composition for many seeds/depths under each table —
including classic Normal as the "before" baseline — runs a
scripted greedy hero through sequential duels, and asserts
simulated gross damage orders Story < Normal < Hard with new
Normal's early pressure measurably above classic Normal's
(40 seeds: depth 1 mean 16.3 vs classic 11.2, depth 2 mean 34.5
vs 20.6). Changing any number is a deliberate, test-updating
balance change; re-run `.venv/bin/python tools/balance_sim.py`.
Selection happens at run start (`Game.choosing_difficulty`,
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

## Best-run records and past-runs history (`core/records.py`)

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

Beside it, `~/.aetherfall/history.json` (or `$AETHERFALL_HISTORY`)
keeps the last 20 finished runs (`PastRun`: difficulty, depth,
kills, turns, seed, ISO date, outcome), newest first, in the same
module with the same rules (atomic temp+replace writes, loading
never raises, invalid entries skipped, cap enforced on load and
append). When only `records_path` is given, the history defaults
to `history.json` beside it. Death appends via `append_history`
inside the `_death_announced` guard in `Game._announce_death`, so
each finished run is recorded exactly once however often the
summary redraws, the menu is re-entered, or a dead run is saved
and loaded; an unwritable history still updates the in-memory
list. History never changes best-run records. The records overlay
(`P`, `Game.records_lines`) shows the best per difficulty plus the
ten newest runs; history is front-end state, not saved, and is
kept across load/restart like records.

## Achievement platform layer (`core/achievement_platform.py`)

Distribution prep for achievements, with no platform SDK: a catalog
mirroring the in-game achievements (same ids/names/stats/thresholds,
same order) plus frozen store API names (`ACH_*` per achievement,
`STAT_*` per lifetime counter — append, never rename, or recorded
unlocks orphan). State loads from the records file's additive
`"achievements"` section (`unlocked` ids, `stats` counters, and this
module's `unlocked_at` UTC timestamps; older files export unknown
times as `null`, never fabricated) and never raises. An achievement
whose counter reached its goal counts as unlocked with
`unlock_source: "stats"` even before the game records it.
`record_unlocks`/`save_achievement_timestamps` are the in-game
integration point when unlocks land; `merge_states` unions two
machines' states (earliest stamp, max counters) for a future sync.
`--export-achievements [PATH]` writes the versioned export JSON
(summary, counters, per-achievement progress/timestamps, and a
Steamworks-configuration manifest) to a file or stdout and exits
without starting pygame or touching the records file. Full format
and the remaining store-integration checklist: `docs/ACHIEVEMENTS.md`.
## Meta-progression (`core/meta.py`)

Lifetime totals (runs, kills, turns, deepest depth, per-difficulty
and per-class run counts) live in `~/.aetherfall/profile.json` (or
`$AETHERFALL_PROFILE`), beside records/history and under the same
rules: atomic writes, loading never raises, bad fields degrade.
With no profile file (pre-meta installs) the first load derives a
starting profile from history + best records; death folds the run
in exactly once inside the `_death_announced` guard, and stored
unlocks are unioned with earned ones so a threshold change can
never re-lock a perk. Crossing a lifetime threshold unlocks one
of six small starting perks (extra potion/arrows/smoke, +2 max HP,
+1 attack, steadied). Exactly one perk may be selected — perks
never stack — on the profile overlay (`F8`, digits 1-6 pick,
0 off, `F8` again toggles the master switch; `--perk`,
`--meta-perks`/`--no-meta-perks` at launch). The perk only
changes the starting hero/pack (`Game._starting_hero` /
`_starting_inventory`), never generation, spawns, or scaling, and
never applies in the guided tutorial; the run's perk is saved
additively as `meta_perk`. Profile and selection are front-end
state kept across load/restart like records.
Beside both, `~/.aetherfall/leaderboard.json` (or
`$AETHERFALL_LEADERBOARD`; beside a custom records file when only
that is set) keeps the top 25 finished runs by derived score
(`core/leaderboard.py`: `(depth - 1) * 1000 + kills * 25`, +5000
for a victory; stored scores are recomputed on load, never
trusted). Entries carry name, depth, kills, turns, seed,
difficulty, hero class, mode (`standard`/`daily` today;
`expedition`/`endless` accepted for future run modes), outcome,
and date, ranked score/depth/kills/fewer-turns/date/name. Death
offers a qualifying run an optional name prompt in the death
banner (Enter signs, blank is Anonymous, Esc skips; a future
victory flow calls the same `Game.offer_leaderboard("victory")`);
the last name is remembered and `--name` prefills it. The `F8`
overlay shows the top 10 with Tab cycling all/mode/class
filters. `--export-leaderboard [PATH]` writes the same JSON
(stdout by default) and `--import-leaderboard PATH` merges an
export back, duplicates ignored. Same persistence rules as
records/history: atomic writes, loading never raises, invalid
entries skipped, disabled under direct construction, kept
across load/restart, never saved in the run.
## Speedrun timer (`core/speedrun.py`)

Optional (`--speedrun`, or backquote on the run-start menu; persisted
preference, off by default) and presentation/records only: the
timer, splits, and PBs are never read by generation or rules.
Backquote in game opens the splits overlay (free; the timer pauses in
menus, overlays, and the tutorial, and finishes on death).
Descending records a split for the floor reached; when the mode
was on at run start, a split that beats the stored personal best
for that difficulty + class + depth updates
`~/.aetherfall/speedrun.json` (or `$AETHERFALL_SPEEDRUN`; beside
`records_path` when the front end passes one) atomically, and
the HUD shows a `TIME` tag. Timer/splits/eligibility save
additively; older saves load zeroed and PB-ineligible.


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

The daily run derives its seed from the calendar instead:
`core/seeds.daily_seed(on=None)` returns the date as `YYYYMMDD`
(2026-12-19 → `20261219`), with the date injectable for tests.
**D** on the difficulty menu (`Game.start_daily`) or `--daily` at
launch (which overrides `--seed`; see `main.launch_seed`) sets that
seed and a `daily` flag on the run, plus that date's challenge
modifier from `core/daily_challenges.py`: a pure rotation by
`date.toordinal()` over Fragile (half max HP), Dry Run (healing
potions cannot be drunk), Elite Surge (double elite chance,
capped), and Swarm (one extra enemy per spawn room), so
consecutive days always differ and everyone gets the same twist.
The menu previews today's challenge and the best result for the
date before **D** is pressed; the HUD carries the modifier tag.
Modifiers never touch the seed streams — layout/traps are
unchanged (Swarm item tiles may shift around extra spawns), and Fragile/Dry Run floors are identical to the plain
entered-seed floor (Swarm/Elite Surge change spawns/elites by
design). Entering a seed manually clears the flag and modifier
(even if the digits match today's), a random restart clears both,
and `"daily"`/`"daily_modifier"`/`"daily_date"` are additive save
fields (older saves load with no modifier, exactly as played).
Death offers the run to the additive `daily_records` mapping in
`records.json` (best per date by depth, then kills, pruned to the
newest 60 dates) beside the overall/class bests, and the share
line/history name the modifier. D is `move_right` in game; on the
menu the fixed menu keys take precedence over bindings, so there
is no conflict.

## Guided tutorial (`core/tutorial.py`)

First launch opens a scripted, safe training floor instead of the
menu: one open room, two harmless training dummies (they never move
or strike back; only status ticks resolve), a spare potion, and the
stairs. Five soft-sequenced lessons — move, bump attack, bow shot,
health potion (a scripted nick makes the heal matter), descend —
prompt in the log and HUD with the player's actual keybindings.
Doing a later verb early jumps the sequence past it, and entering a
lesson restocks whatever it needs, so the tutorial cannot
soft-lock. **Esc** skips (targeting cancel still wins while aiming).
Finishing or skipping resets hero/pack/turns/kills and starts a
fresh real floor 1 with the chosen seed/difficulty/class, so a
seed's dungeon is byte-identical with or without the lesson.
Starting the tutorial writes `tutorial_seen` to the shared settings
file, so it auto-starts once only and never hijacks an explicit
`--seed`/`--daily`; **0** on the menu (or `--tutorial`) replays it,
`--no-tutorial` suppresses the first-launch lesson. Mid-lesson
saves carry additive `tutorial_active`/`tutorial_step` fields;
older saves load as a real run.

## Arena mode (`core/arena.py`)

A score-attack side mode, separate from dungeon runs: **A** on the
menu (or `--arena`) starts one open room with four cover pillars
and escalating waves — more enemies, higher tiers, elites from
wave 3, a boss (usual `boss_cycle` rotation) every fifth wave.
Composition is seeded (`seed` + wave), enemies enter at edge gates
and always hunt, and `level` mirrors the wave so biome dressing
and difficulty scaling advance with it (stat scaling every two
waves). Kills score by tier (elite/boss bonuses), cleared waves
pay a bonus, and the breather choice overlay then offers mend
(40% max HP), supplies, or press-on bonus score; choosing is free
and lingering statuses expire in the breather. Arena attempts
never write dungeon best-run records or past-runs history — the
best score/wave/kills lives in its own `arena.json`
(`$AETHERFALL_ARENA_RECORDS`), banked on death or restart. Saves
carry additive `arena_*` fields (older saves load as dungeon
runs); a between-wave save resumes at the choice overlay.

**Endless Arena** (**F** on the menu, or `--arena-endless`) is
the same mode with `arena_endless` set: waves 1–10 use the fixed
formulas verbatim, and past wave 10 the endless formulas in
`core/arena.py` keep composition growing (regular waves to 15
foes, boss minions to 10) and advance stat scaling every wave
(level = wave − 5). The breather choice is unchanged. An endless
attempt banks into the same `arena.json`, in an `endless_best`
section beside `best` — each update path carries the other
section through — and the records screen shows it as its own
line. Saves add an `arena_endless` flag (endless without the
arena is corrupt).

## Palettes (`core/palette.py`)

Two palettes: `default` (data-file/front-end colors, unchanged) and
`colorblind` (Okabe–Ito style remaps). Definitions and selection are
headless core so they are unit-tested without a display; `sprites.py`
draw functions and `main.draw` accept a `palette` and resolve colors
through `fighter_color`/`item_color`/`trap_color`/`shrine_color`/
`status_color`/`semantic_color`. The colorblind set distinguishes
hero, each enemy type, key consumables, item kinds, traps, healing
shrines (healing and ward), status markers, boss/target/elite
markers, and minimap
markers by hue and brightness;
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

The same settings file carries the `muted` preference (same
load/save helpers, each key preserving the others; missing/corrupt
means sound on). Selection: **M** on the difficulty menu (fixed)
or in game (remappable `mute` action, free), or `--mute` /
`--no-mute` at launch (overrides and re-saves). `Game.toggle_mute`
flips `Game.muted`, syncs the attached `SoundBank`
(`sound.py: set_muted`, a muted bank plays nothing), and persists;
`Game._play` also gates on `Game.muted` so a bank attached after
toggling (load/restart, which keep the preference) cannot leak
sound. Like the palette it is not run state and is not in saves;
the menu and HUD name the sound state.

Dynamic music layers (`core/music.py`, played by `sound.py`) sit
on top of the ambient bed: two reactive 8-second procedural loops
from `assets/music/` (regenerated by `tools/generate_music.py`) —
a heartbeat pulse and a plucked arpeggio — fade in with the
visible danger (visible foes, held aims, a visible boss, low HP)
on dedicated channels, while the ambient/boss 24-second tracks
keep the bed and the boss latch. The arpeggio is re-voiced per
biome (root, instrument harmonics, arp density — `BIOME_MUSIC`),
so descending audibly changes the score; the pulse loop is
shared. The main loop feeds `Game.music_state()` to
`SoundBank.update_music_layers` each frame and the gains
crossfade smoothly (`smooth_gains`). Intensity reads only what
the hero can already see, so the score never leaks an unseen
boss; menu/tutorial/death are calm. The layers share the music
preference exactly (**F8** toggle, percent `music_volume`, **M**
mute) — no separate settings. Music is presentation only: not
in saves, never read by rules or generation, and a missing
mixer or loop file degrades to silence. (Ported from the
deferred `feat/dynamic-music` branch; its competing preference
system and full four-layer playback were not — the merged
ambient system already owned those.)

The same settings file also carries the `fullscreen` preference
(same helpers; missing/corrupt means windowed). Selection: **F11**
is a fixed key handled before every other state in
`main.handle_key` (menu, seed entry, overlay, in game — free, never
wastes a stunned/frozen recovery), or `--fullscreen` / `--windowed`
(`--no-fullscreen`) at launch, overriding and re-saving like mute.
`Game.toggle_fullscreen` only flips/persists `Game.fullscreen` and
logs it, which keeps it headless-testable; the main loop notices
the change and calls `main.apply_display_mode`, which recreates
the surface with `pygame.SCALED` (plus `pygame.FULLSCREEN` when
on). SCALED keeps the logical size at the windowed size in both
modes, so `draw`, the HUD, overlays, and the minimap need no
layout change and large text fits identically; a failed mode
switch logs and keeps the previous mode. Like the other
preferences it is not run state, is not in saves, and load/restart
keep the current value; the menu and HUD name the state.

## Blink scrolls (`core/blink.py`, `data/items.json`)

`blink_scroll` is a `scroll` item (`effect: "blink"`), carried and
counted like other consumables, with a guaranteed spawn from level 2
(appended last in the spawn plan so earlier guaranteed items keep
their tiles for a seed). Reading one (**B**, remappable `blink`)
teleports the hero to a uniformly random *visible* floor tile that
is never the hero's tile, the stairs, a living enemy, any trap, a
floor item, or a shrine (healing or ward) — so a blink never springs a trap,
silently picks up/equips/drops equipment, or spends a shrine by
accident; landing beside a trap/item/shrine is possible and
adjacency spotting applies after the blink. Field of
view is recomputed at the destination before enemies act (aiming
enemies then follow the normal legality rules). Success costs the
scroll and a turn; no scroll, or nowhere legal to blink to, spends
neither (the fizzle message says the scroll is kept); while stunned
the attempt is the lost action and the scroll is kept. Destinations
are sorted and chosen with an RNG derived from seed/level/turn, so
blinks reproduce exactly, including across save/load. The descend
sound is reused; the scroll has its own sprite and `%` shapes glyph;
the HUD shows the count.

## Wild magic (`core/wild_magic.py`)

From depth 6, reading a scroll can tear extra magic loose: a
15% surge chance at depth 6, +5 points per depth, capped at
40%. The risk is telegraphed before it can bite — the descend
log warns on entering a wild floor, the HUD carries a
`WILD MAGIC n% scroll surge` tag all floor, and help/inventory
name the rule — so a deep scroll read is an informed gamble.
The weighted table (pure `core/wild_magic.py`) is 55% beneficial
(Aether Bloom heal/regen, Nova, Echo Scroll, Overcharge,
Wardwind) and 45% chaotic (Backlash, Swap, Scatter, Alarm,
Gravity Well); `Game._maybe_wild_surge` rolls deterministically
from seed/level/turn/surge-count after the scroll lands and
before enemies act, and `Game._apply_wild_surge` applies it
visible-only with two fairness floors: backlash never kills
(leaves 1 HP) and swap/scatter only use blink-safe tiles. Surge
count + last surge key are additive save fields (older saves
load clean; count/last disagreement is corrupt). The tutorial
never surges, shallow reads consume no randomness, and future
scroll types can call the same `_maybe_wild_surge` hook.

## Smoke bombs (`core/smoke.py`, `data/items.json`)

`smoke_bomb` is a `smoke` item (`smoke_turns: 3` in
`data/items.json`, clamped to 1–10 by
`core/smoke.smoke_turns_from_template`), carried and counted like
other consumables, with a guaranteed spawn from level 2 appended
*after* the brass key in `Game._spawn_items` so every earlier
guaranteed item keeps its tile for a seed (traps/shrines placed
afterwards avoid the smoke tile, so their tiles may shift versus
older versions; layout, enemies, and earlier items never move). It
is also part of the boss reward. Using one (**V**, remappable
`smoke`) costs the bomb and a turn, cancels every living enemy's
held aim at once (`core/smoke.clear_aims`, boss included), and sets
`Game.smoke_turns` to the item's duration — refreshing, never
stacking. The counter decrements at the *end* of each enemy phase,
so the smoke covers exactly `smoke_turns` enemy phases counting
the one right after use (HUD shows 2 remaining on the next hero
turn with the default 3); while it is active a ranged enemy cannot
acquire or hold aim and falls through to pathfinding/melee, and
melee is never blocked. No bombs spends nothing; while
stunned/frozen the attempt is the lost action, the bomb is kept,
and active smoke still ticks that phase. Descending keeps the
smoke. Active turns and the floor item's `smoke_turns` are additive
save fields (older saves load as 0). The HUD names the count and a
`SMOKE (n turns)` tag, inventory/inspect explain the suppression,
grey puffs ring the hero while it lasts, and the item draws as a
canister under a cloud (`~` shapes glyph, mid-grey colorblind
color). The stun sound is reused.

## Tradeoff consumables (`core/consumables.py`, `data/items.json`)

Item wave 2 adds six consumables, each pairing a benefit with a
stated cost: Haste Draught (foes act every other hero turn for 6
turns, -2 defense), Stone Skin Elixir (+3 defense for 8 turns,
-2 melee attack), Scroll of Reveal (whole floor mapped, every foe
alerted 8 turns; hidden traps stay hidden), Poison Arrows (bundle
of 6 coated arrows spent before plain ones, venom 2/turn for 4 on
hit at -1 direct damage), Ward Charm (clears and blocks every
status for 10 turns, regeneration included), and Hearty Feast
(heal 18 and cure poison, then -1 attack/defense drowsiness for 6
turns; refused at full health unpoisoned). The catalog, numbers,
modifier math, and spawn rotation live in `core/consumables.py`;
definitions mirror `data/items.json` (a test pins them together,
fallback templates included). One rotating pick is guaranteed from
level 2 and a second from level 4, appended last in
`Game._spawn_items` (pure seed+level arithmetic, no RNG stream
claimed), so earlier guaranteed items keep their tiles. Five are
used from the **U** use-item overlay (remappable `use_item`;
digits pick, opening is free, using costs the item and a turn);
poison arrows are ammunition. Buff counters on `Game`
(`haste_turns`/`stone_skin_turns`/`ward_turns`/`feast_turns`, plus
`haste_parity`) tick after the enemy phase they covered, refresh
never stack, persist across floors, and are additive save fields;
attack/defense modifiers and the ward flag are derived onto the
hero fighter, never saved. Haste skips alternate enemy phases
(the drink turn included, so 6 turns buy 3 extra actions) and
enemy status ticks skip with the phase. HUD tags, inventory
entries, sprites, shapes glyphs, palette colors, and en/pt-BR
flavor cover all six; sounds are reused.

## Crafting (`core/crafting.py`, `data/items.json`)

**K** (remappable `craft`) opens the crafting overlay from the
menu, seed entry, or in game; reading recipes is free. Digits
1–6 craft the numbered recipe in game: exactly two carried
consumables become one stronger variant (2 health potions →
greater, 2 greater → elixir, health + regeneration → sunblood
tonic, stun + frost → tempest bomb, blink + smoke → vanishing
scroll, 2 smoke → dense smoke bomb). Crafting anywhere costs
the hero's turn; standing on a *ready* shrine it is free and the
shrine stays ready (a spent shrine is ordinary floor). Missing
ingredients spend nothing and the log/overlay name what is
missing; while stunned/frozen the attempt is the lost action and
ingredients are kept. Rules are pure and deterministic
(`core/crafting.py`: `RECIPES`, `can_craft`,
`missing_ingredients`, `apply_craft` — never mutating, never
partial), read no seed/spawn state, and crafted variants never
spawn on floors. Use is weakest-first like potions: plain bombs
before a tempest bomb (throwable with either the stun or frost
key; it applies stun, then frozen — damage still shatters the
ice), plain smoke before dense (6 turns), plain blink before
vanishing (blink plus 3 turns of smoke at the landing), plain
regeneration before sunblood on the regen key. `crafts_made`
and the tempest bomb's `secondary_status_on_hit` are additive
save fields; older saves load with zero/plain items.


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

## Relics (`core/relics.py`, `data/relics.json`)

Eight rare passives in a single slot, each pairing a benefit with a
tradeoff (Ember Heart +2 melee/-4 max HP, Stone Aegis +2 defense/
-1 bow damage, Glass String +2 bow damage/-1 defense, Blood Chalice
heal-on-kill/weaker potions, Pilgrim's Bell descend heal/halved
shrines, Thorn Crown melee reflect/-2 max HP, Aether Lens +2 sight/
-1 melee, Deep Quiver descend arrows/-1 bow range). Sources only:
bosses always drop one on their tile, elites roll 20% on top of
their potion, and vaults from level 3 roll 35% instead of the usual
consumable — own RNG streams (level seed +21 vault, +22 elite, +23
boss), excluding the carried relic and any relic already on the
floor, so ordinary spawns never move. Walking over a relic with an
empty slot equips it; with the slot occupied it opens a free choice
overlay (1 take and drop the old relic on the tile, 2/Esc keep and
leave the new one; the prompt re-arms after stepping off and back).
Stat deltas fold into the hero and revert on swap; hook deltas
(bow, potion, descend, shrine, kill-heal, thorns, sight) read the
carried relic at the existing hook sites. `relic_key` and floor
relic items (`kind: "relic"`) are additive save fields; older saves
load with an empty slot, unknown keys are rejected, and loading
never reapplies stat deltas. The gem-in-ring sprite and `R` shapes
glyph read by shape in every palette; inventory and help name the
carried relic and the sources.

## Enchanted gear (`core/enchantments.py`, `data/enchantments.json`)

Rare enchanted armor/melee-weapon variants: `plus_one` (+1 bonus,
"Sword +1"), `lifesteal` (weapons; heals 1 HP on a melee kill,
"Vampiric Sword"), and `thorns` (armor; reflects 1 flat damage to a
melee attacker while the wearer survives, "Thorned Chainmail").
Ranged attacks, poison ticks, and traps trigger neither trait.
Enchanted gear never spawns as ordinary floor loot, so a seed's
layout and guaranteed items are unchanged; it drops from elites
(25% on top of the guaranteed potion, level 3+, seeded by floor +
tile inside the exactly-once `_record_kills` funnel), from the boss
(guaranteed on its tile with the usual reward, level seed + 15), and
sometimes replaces a vault's consumable loot (30%, level 5+, level
seed + 16, same loot tile). The base item matches the floor's gear
tier (dagger/leather, sword/chainmail, axe/plate). Auto-equip
compares gear score (bonus + `score_bonus`; lifesteal/thorns score
1, +1 needs none), so a Vampiric Sword replaces a plain Sword but
ties an Axe. The affix is in the item name everywhere, inventory
spells out the trait, and a four-point sparkle marks the tile in
both renderers/palettes (shape, not color). Item/fighter enchant
fields are additive in saves; older saves load unenchanted, and
replaced gear drops with its enchantment re-applied. Invalid data
fields fall back/clamp like elites, with trait numbers capped at 2.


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

## Shrines: healing and ward (`core/shrines.py`, `data/shrines.json`)

From level 2, each floor has a 50% chance to hold one healing
shrine (`heal_fraction` 0.4, `min_level` 2, `chance` 0.5 in
`data/shrines.json`; invalid fields fall back/clamp field by field
via `shrine_settings_from_template`, like elites). Placement
(`Game._spawn_shrine`) runs last, after traps, with its own RNG
stream (level seed + 6; enemies +1, items +2, traps +3, elites +4,
doors +5), choosing from sorted floor tiles in rooms beyond the
spawn room that nothing else claimed — never the stairs, hero
spawn, locked-door tile or alcove, a trap, an enemy (boss
included), or any item (guaranteed items included). Shrines
therefore never change a seed's layout, spawns, items, traps,
doors, or elites; only the shrine itself is new. Normal rooms are
reachable without a key and the sealed alcove is never a
candidate, so a shrine is always reachable without unlocking. On
boss floors the stairs/boss room is also excluded: the shrine is a
pre-boss breather elsewhere on the floor, never a heal inside the
arena. Interaction is stepping onto the tile (`Game.player_move`
→ `_step_on_shrine`, core `use_shrine`), like pickups and traps —
no new key. While hurt it restores 40% of max HP (rounded, at
least 1, capped at max), spends the shrine, logs the amount, and
reuses the regeneration sound; the move is the turn, so statuses
tick and enemies act afterwards, and no status is cured. At full
HP it spends nothing and logs that it stays ready (leave and step
back on when hurt); waiting on a shrine does not use it; a spent
shrine is ordinary walkable floor costing only the normal move.
A stunned/frozen hero cannot step onto it until recovered (the
lost action is spent as usual). The tile stays `FLOOR`, so FOV,
line of sight, and enemy A* treat it as passable: enemies may path
over or stand on it and never use it, and bumping an enemy standing
on it attacks as usual. Blink destinations exclude shrine tiles
(ready or spent), so a blink never spends one by accident.
Shrines draw in both renderers (stone altar + glowing orb, spent =
dimmed/cracked/orb gone; `&` glyph in both), remap to bluish green
in the colorblind palette, mark on the minimap once explored
(triangle, ready vs spent), and name their state in the HUD once
explored (`SHRINE & READY`/`SPENT`); unexplored shrines draw and
hint nothing. Position/heal/spent state is saved (additive
`shrines` field; load rejects stairs/trap/door/alcove/duplicate
overlaps, while hero/enemy/item sharing the tile is legal play).

The ward shrine (0.13.0) is the second kind (`effect: "ward"`,
`ward_turns` 3, `min_level` 2, `chance` 0.35, `§` glyph).
Placement (`Game._spawn_ward_shrine`) runs after the healing
shrine on its own RNG stream (level seed + 7) under the same
exclusions plus the healing shrine's tile, so layout, spawns,
items, traps, doors, elites, and the healing shrine never shift
for a seed; only the ward shrine is new. Stepping onto it (core
`use_ward_shrine`) clears poison, stun, and frozen — never
regeneration — and steadies the hero against stun/freeze for
`ward_turns` enemy phases, once; the stored immunity is
`ward_turns + 1` so the step turn's own status tick absorbs one
and the full protection is delivered (the HUD counts down from
`ward_turns`). With nothing to clear while already steadied it
spends nothing and logs that it stays ready, mirroring the
full-HP healing rule; waiting does not use it, a spent ward
shrine is ordinary floor, enemies path over it without using it,
and blink destinations exclude it like the healing shrine. It
draws in both renderers (shield sprite, spent = dimmed; `§`
glyph in both), remaps in the colorblind palette, marks on the
minimap once explored (inverted triangle, ready vs spent), and
names its state in the HUD once explored (`WARD § READY`/
`SPENT`, one tag per shrine kind so neither hides the other);
unexplored ward shrines hint nothing. The help overlay explains
both kinds (glyphs/turns read from `data/shrines.json`).

## Wandering NPCs and quests (`core/npcs.py`)

From level 2, each non-boss floor has a 45% chance to hold one
friendly wanderer — a ghost (`g`) or a pack-peddler (`@`, trader-
adjacent: no gold economy exists, so errands pay in supplies).
Placement runs last of all on its own RNG stream (level seed + 18)
over sorted unclaimed floor tiles beyond the spawn room, so a
seed's layout/spawns/loot never move; boss floors never hold one.
Bumping a wanderer opens a free dialogue overlay (1/2/3 choose,
Esc leaves, no turn spent); it can never be attacked or targeted,
enemies path around it, and blink/teleport never land on it. It
drifts one tile every third hero turn (deterministic from seed/
level/turn/persona, no stored RNG state), staying put beside the
hero and never stepping onto hero/enemy/stairs/trap/shrine/door/
loot. Talking offers one deterministic errand — fetch N of a
consumable (consumed on turn-in) or slay N of an enemy kind (only
post-accept kills count, via the exactly-once `_record_kills`
funnel). One quest at a time; it persists across floors and turns
in to any wanderer for a supply reward; abandoning is free.
Badge plates (`!` offer/turn-in, `?` in progress), the HUD quest
line, the inventory quest line, and a visible-only minimap circle
carry the state beyond color; unexplored wanderers hint nothing.
Save fields `npcs`/`npc_offer`/`npc_quest`/`npc_announced` are
additive; load rejects unknown personas and impossible tiles.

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

## Floor-descent transition (`core/floor_transition.py`, `floor_transition_render.py`)

Taking the stairs plays a ~600ms transition: darkness irises in
around the hero (soft feathered edge, faint contracting
stairwell-shaft rings, a small torch-glow hole through the hold),
a centered "Depth N — biome" banner with the biome tagline fades
in during the dark hold and out as the iris opens on the new
floor. Timing/geometry is pure and deterministic in
`core/floor_transition.py` (`FloorTransition.frame(now_ms, ...)`);
`floor_transition_render.py` only paints a resolved frame.
`Game.descend` swaps the floor immediately as always — rules,
saves, and RNG never wait on presentation — and merely queues the
transition; `main.draw` stamps its clock on the first frame and
paints it last, on the real clock so hit-stop/animation speed
cannot stretch it. The iris closes over a snapshot of the board
captured while the hero stands on the stairs (only then, never
every frame; cleared when stepping off, opening a menu, skipping,
or finishing). Accessibility: effects intensity 0 queues nothing
(instant cut), reduced motion gets a quick ~240ms fade with the
banner and no iris geometry, and the banner font sizes follow the
large-text setting. Any keypress skips the transition and is
consumed by the skip (so a key mashed in the dark cannot move the
hero blind); it never blocks input longer than the animation.
Transient state only: never saved, reset on load.

## Overlays (`Game.inventory_lines` / `help_lines` / `inspect_lines` / `records_lines`)

`Game.overlay` is transient UI state (`"inventory"` / `"help"` /
`"inspect"` / `"records"` / `None`), never saved. All overlays
are free actions on the difficulty menu and in game: opening,
switching (another overlay key), and closing (Esc, the cancel
key, or the same key) never spend a turn, tick a status, or waste
a stunned/frozen recovery, and every other key waits while one is
open — so menu keys cannot soft-lock run start, including during
seed entry (fixed I/L/P/F1 open there; Esc closes the overlay and
returns to seed entry). On the menu the remapped overlay actions
also work unless they collide with a fixed menu key, which wins.
Line text is data, like `hud_lines`: inventory descriptions are
built from `data/items.json`/`data/status_effects.json` fields
(heal, cures/grants, damage/range, status detail) plus the active
keybindings, and list equipped armor/weapon and active statuses
(a floor shrine is not inventory and never appears there); help
lists the active bindings and the core rules, including shrines
(heal percent, glyphs, and ward turns read from
`data/shrines.json`); records lists
best runs and recent history (see records above). Rendering is
shared (`main._draw_overlay` / `overlay_panel_rect`): a centered
panel inside the grid area, wider with a larger bold font and
black background under large text, title in the target color,
lines truncated with an ellipsis only as a guard for hand-edited
data. Tests assert the overlays fit the panel/window with real
font metrics (full inventory, elite/boss inspection, full
history) in both text modes.

Enemy inspection (`L`, remappable `inspect`) is the one overlay
whose own key cycles instead of closing: opening selects the
first visible enemy and each further press shows the next
(`Game.cycle_inspect`, wrapping; Esc/cancel closes).
`Game.visible_enemies` is the eligibility rule — living enemies
whose tile is in the current field of view only, aiming first,
then nearest, then position/name/key — so explored-but-unseen
and unexplored enemies are never named, and if the shown enemy
leaves view the lines fall back to the first visible one.
`Game.inspect_lines` shows live HP/attack/defense (difficulty
and elite scaling included), speed, distance, tier and
status-on-hit detail from `data/enemies.json` /
`data/status_effects.json`, ranged range/attack, elite/boss
state (elite drop named from `data/items.json`), aiming, and
active statuses including steadied immunity. `main.draw` rings
the shown enemy with an `INSPECT` label, only while visible.

## Codex (`core/codex.py`) and player guide

The codex overlay (F8, remappable `codex`; Tab or F8 flips between
the enemies and items pages, Esc closes) summarizes lifetime
discoveries: enemy types seen in the field of view (with kill
counts from the exactly-once `_record_kills` funnel) and item types
seen on the floor or carried/equipped. `Game._note_discoveries`
runs from `_update_fov`, so unseen things are never noted and the
codex cannot reveal the current floor; undiscovered entries stay
`???`. The tutorial discovers nothing (its dummies wear real enemy
sprites). The record persists beside the best-run records as
`~/.aetherfall/codex.json` (`$AETHERFALL_CODEX` overrides), loading
never raises, writes are atomic and only on change, and it is meta
state only — never in the run save, never read by rules/generation.
Direct construction without a records path keeps it in memory.
`docs/PLAYER_GUIDE.md` is the long-form companion (how to play,
classes, bosses, items, tips); a test keeps it naming every enemy,
item, class, and boss in the data files.

## Minimap (`sprites.draw_minimap`, `Game.minimap_markers`)

`Game.minimap_markers` decides eligibility; `draw_minimap` only
renders. Explored tiles draw dimmed, visible tiles brighter,
unexplored tiles stay panel-dark. Stairs mark once explored. The
boss marks its exact tile only while currently visible; otherwise,
if the stairs are explored, the marker sits on the stairs (the boss
room) so the map never tracks the boss through walls. Revealed traps
mark once explored (orange X while live, gray dot once spent),
explored doors mark as a square (filled center while locked), and
explored healing shrines mark as a triangle and ward shrines as
an inverted triangle (bright while ready, gray once spent);
hidden traps, unexplored shrines, enemies, and items are
never marked. The panel anchors to the HUD top-right
(`minimap_rect`) clear of the log, in both renderer modes.

## Boss floors

Every fifth level spawns exactly one data-defined boss near the stairs,
deterministically for the seed/level and never sharing a tile with the
hero, stairs, enemies, or items. Bosses rotate by their data
`boss_cycle` order — the Aether Warden (telegraphed ranged attacks and
poison) on levels 5, 20, 35, …, the Pyre Tyrant (heavier melee,
shorter-range telegraphed shots, stun) on levels 10, 25, 40, …, and
the Rime Revenant (longest-range telegraphed frost lance, frozen) on
levels 15, 30, 45, … — and never appear in the normal spawn pool or
as elites. The Revenant's gravefrost shell (`core/bosses.py`) shatters
exactly once when it is first left alive at half HP or less: poison
is shed, it is steadied against stun/freeze for two turns, held aim
is cancelled, and attack/ranged attack rise by 2; the triggered flag
is saved with the fighter so save/load can neither repeat nor lose
the phase, and the inspect overlay states the rule in advance. While it lives, its
ward seals the stairs and descending spends no turn. Defeating it grants a one-time reward and
unblocks descending. Boss identity/state and reward-claimed state are
saved; targeting mode is transient and is not saved.

Boss mechanics (`core/boss_mechanics.py`, pure/deterministic): three
fight phases (phase 2 at ≤2/3 HP, phase 3 at ≤1/3) — a transition
consumes the boss's action, adds +1 attack (phase 3 also +1 ranged),
and summons a fixed pair of ordinary adds beside the boss (they never
act on the arrival phase; skipped on a crowded floor). Between normal
attacks the boss winds up a telegraphed special while visible: a slam
(hero within Chebyshev 2; hatched 3×3 around the hero's marked tile)
or a charge (hero aligned cardinally 3–6 away with a clear lane;
hatched lane), landing next enemy phase — stepping out avoids it,
dash i-frames dodge it, and stunning the boss cancels the wind-up.
Cooldowns shorten per phase (5/4/3). A soft enrage warns at 20 engaged
turns, then adds +1 attack/ranged at 25 turns and every 10 after,
capped at +3 — stalling is punished, never hard-timed. Phase,
pending special, cooldown, engaged turns, and applied enrage stacks
are additive save fields on the boss fighter.

## Main quest (`core/main_quest.py`)

Five deterministic story beats ride milestones every run already
passes — reach depth 3, defeat the depth-5 boss, reach depth 8,
defeat the depth-10 boss, defeat the depth-15 boss — then a
finale choice (seal / claim / leave the aether), each with a
small named reward and an ending line. No RNG stream is claimed,
so generation/spawns are identical with the quest on or off; it
never gates the stairs beyond the bosses' own ward and never
forces an ending (every finale choice keeps descending). The
HUD tracks the current objective; `J` (remappable `quest`) opens
the quest page listing beats, the finale choice (1/2/3, Esc
defers), and abandon (9, no penalty). `--no-quest` disables it
for the run. Story lines respect the lore switch and language
(en/pt-BR table in the core module); objective/reward lines are
gameplay and always show. State (`enabled`, `stage`,
`boss_kills`, `finale_choice`, `abandoned`) saves additively
under `main_quest`; a pre-quest save infers its stage silently
from depth (bosses seal every fifth floor) with no rewards or
log lines replayed, and corrupt quest state is a `SaveError`.


## Save/load (`core/savegame.py`)

`F5` saves and `F9` loads a single run as versioned JSON
(`~/.aetherfall/savegame.json`, or `$AETHERFALL_SAVE_PATH`). The format
stores the grid as `#`/`.` rows, rooms, stairs, hero, enemies (including
aiming, statuses, stun immunity, equipped armor, boss identity, and
elite identity/drop state), floor items (including scroll `effect`),
traps (hidden/revealed/triggered), doors (position/alcove/locked),
shrines (position/heal fraction/spent, plus additive
`effect`/`ward_turns`; pre-0.13.0 shrines load as healing),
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

## Profile bundle sync (`core/profile_bundle.py`)

The cloud-save-ready sync unit: one checksummed JSON bundle
(`~/.aetherfall/profile-bundle.json`, or
`$AETHERFALL_PROFILE_BUNDLE` — point it at a synced folder) holding
whichever known profile files exist (run save + slots, records,
history, settings, keybindings, and the profile/leaderboard/
speedrun/arena files as those systems land). Pure core, no network:
`--export-profile [PATH]` / `--import-profile PATH` /
`--verify-profile PATH` on the CLI (handled before any preference
load/save or window), and the **F8** sync overlay in game (1
exports, 2 imports after a confirming second press; free action,
menu and in game). Import is allowlist-only, verifies every
SHA-256 plus the manifest checksum and size caps before writing,
replaces only bundled files (never deletes), backs each overwritten
file up to `<name>.pre-import.bak`, writes atomically, and rolls
back on a part-way failure. Export refuses a present-but-corrupt
profile file by name rather than silently dropping it. Imported
records/history reload in memory at once; settings/keybindings
apply next launch. See [PROFILE_SYNC.md](PROFILE_SYNC.md).

## Invariants worth preserving

- No two living combatants share a tile; spawns avoid the hero, stairs,
  each other, and floor items.
- Explored tiles only grow within a floor; visible tiles are always a
  subset of explored. The minimap reveals nothing beyond explored
  geometry, explored stairs, and the boss rules above.
- Keybindings are always complete and duplicate-free; a bad config
  falls back to defaults with readable errors.
- Difficulty numbers never drift without a deliberate,
  test-updating balance change validated by
  `tools/balance_sim.py` (Story < Normal < Hard simulated damage;
  Story keeps its classic numbers, Normal is no longer classic
  since the deliberate 0.13.0 raise).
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
  stairs, an enemy, a trap, an item, or a shrine; a fizzled blink
  spends neither scroll nor turn.
- A shrine never sits on the spawn room, stairs, door/alcove, trap,
  enemy, or item tile (nor the boss room on boss floors; the ward
  shrine also never shares the healing shrine's tile), is always
  reachable without a key, and is never drawn, minimap-marked, or
  HUD-named before it is explored. Enemies never use it. A healing
  shrine heals at most once, never above max HP, and is never
  spent at full HP; a ward shrine clears poison/stun/frozen (never
  regeneration) and steadies at most once, and is never spent with
  nothing to clear while already steadied.
- Elites never include the boss, never change a seed's layout or
  spawns, and drop their potion exactly once.
- A locked door's alcove is a dead end: the stairs and the brass
  key are always reachable without unlocking, and nothing paths,
  sees, or blinks through a locked door.
- Large text is always reachable (menu T, in-game action,
  `--large-text`) and free; its HUD lines fit beside the minimap.
- Overlays are always reachable (menu I/L/P/F1, in-game actions),
  free, and closable with Esc; they never spend a turn or waste a
  stunned/frozen recovery, and fit the window in both text modes.
  Inspection names only living enemies inside the field of view.
  A frost wraith cannot freeze-lock the hero: its shots are
  telegraphed and anti-lock immunity blocks the refreeze.
- Mute is always reachable (menu M, in-game action, `--mute`) and
  free; a corrupt settings file means sound on, and muted playback
  never leaks through a re-attached sound bank.
- Every finished run is appended to the past-runs history exactly
  once, capped at 20, newest first; a corrupt history never breaks
  the menu, run start, or death handling, and history never
  changes best-run records.
- The log explains every state change that matters (targeting, aim,
  poison, regeneration, stun, cure, boss ward/reward, pickup, equip,
  shrine heal/ward/ready/spent, death, run summary and share
line) in words, not just
  color.
- Generation is deterministic per seed, so bug reports can include a seed
  and reproduce the exact dungeon (layout, spawns, traps, and shrine).

Save migration framework (unreleased): the run save is version 2.
Version 1 saves are upgraded by the one-step chain in pure
`core/save_migration.py` (`MIGRATIONS`: v1 -> v2 writes out every
additive field's default) on a deep copy before the loader validates
anything, so corrupt values still fail with the usual readable
`SaveError` and future versions ask for a game update. Saving
rotates the previous file through `.bak1`-`.bak3` backups (a corrupt
previous file is quarantined to `.corrupt` instead of evicting good
backups; rotation failure never blocks the save). A failed load
carries recovery prompt data -- current/backup candidates validated
with the full loader, plus explicit load-backup/start-new/cancel
options -- and `--check-save [PATH]` prints it read-only. Backups
are never loaded implicitly.

## Testing

```bash
pytest -q
ruff check src tests tools
```

Headless smoke tests can drive `Game` directly and render with dummy SDL
drivers (`SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`). Actual window
rendering and audible sound still need a human check on a real display.

## Developer tools (`core/dev_tools.py`, `tools/dev_tools.py`)

Opt-in only, off by default, never saved, never read by rules:
`--dev-tools` enables the F8 debug overlay (`Game.debug_lines`);
`--inspect-seed` / `--test-spawns` print a seed/spawn report and
exit before the window opens; `tools/dev_tools.py` is the same
reporting as a standalone CLI (`seed` / `spawns` / `templates`).
Derivation helpers are pure core code shared by all three, and
the spawn tester builds real floors and checks spawn invariants
(walkable tiles, no shared tiles, boss placement, stairs
reachable). See [DEV_TOOLS.md](DEV_TOOLS.md).
