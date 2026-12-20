# Aetherfall architecture

This page is organized by task: what you want to change, where it lives,
and which rules to preserve. For setup and pull-request basics, start with
[CONTRIBUTING.md](../CONTRIBUTING.md).

## The one big rule: headless core, pygame front end

```text
data/*.json                 content: enemies, items, statuses, traps, elites, shrines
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
   immediately; a lethal trap ends the run before enemies act;
   stepping onto a healing shrine while hurt uses it, at full HP it
   stays ready, stepping onto a ward shrine clears poison/stun/
   frozen and steadies (with nothing to clear while steadied it
   stays ready), and a spent shrine is ordinary floor),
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

Classes & omens (0.25.0): hero classes (pure
`core/hero_classes.py`; Wanderer identical to the pre-class hero,
per-class records in `core/records.py`, class saved additively
as `hero_class`), depth events (pure `core/depth_events.py`;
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
the renderer's animation time, plain-text log export), and
`tools/balance_sim.py` auto-play bot policies. All new
presentation math is headless, consumes no gameplay RNG, and
reduced motion stills or simplifies every new effect. Save
format stays version 1, additive.

Telegraph clarity (0.22.0, math in pure `core/telegraph.py`,
rendering in `telegraph.py`): the telegraphed-shot overlay draws
after lighting/glow/grade so markers never wash out — dashed
marching trajectory with dark underlay, corner brackets on archer
and hero, hatched hero danger zone, backed `!`, countdown pips.
Shape/pattern first, palette aim color second; identical in both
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
seed and a `daily` flag on the run. Generation is unchanged — the
flag only makes the menu, opening log, and HUD name it
`Daily seed: YYYYMMDD`. Entering a seed manually clears the flag
(even if the digits match today's), a random restart clears it, and
the flag is an additive save field (`"daily"`, older saves load as
non-daily) so a loaded daily run still names itself. The death
share line and past-runs history record the seed field-for-field
like any run, so yesterday's daily is reproducible by entering its
seed. D is `move_right` in game; on the menu the fixed menu keys
take precedence over bindings, so there is no conflict.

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
hero, stairs, enemies, or items. Bosses alternate by their data
`boss_cycle` order — the Aether Warden (telegraphed ranged attacks and
poison) on levels 5, 15, 25, …, the Pyre Tyrant (heavier melee,
shorter-range telegraphed shots, stun) on levels 10, 20, 30, … — and
never appear in the normal spawn pool or as elites. While it lives, its
ward seals the stairs and descending spends no turn. Defeating it grants a one-time reward and
unblocks descending. Boss identity/state and reward-claimed state are
saved; targeting mode is transient and is not saved.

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

## Testing

```bash
pytest -q
ruff check src tests tools
```

Headless smoke tests can drive `Game` directly and render with dummy SDL
drivers (`SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`). Actual window
rendering and audible sound still need a human check on a real display.
