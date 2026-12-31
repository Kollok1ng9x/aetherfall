# Changelog

All notable changes to Aetherfall are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- The buff/debuff and ability-cooldown panel no longer lands under
  the on-screen action buttons. The panel parks in the board corner
  opposite the hero, which for a hero in the top-left quadrant is
  the bottom-right corner — exactly where the Potion/Bow/Wait/
  Inspect/Descend buttons live — so the Dash/Whirl rows rendered
  underneath Inspect and Descend. Placement is now a pure function
  (`status_panel_origin` in `core/hud_polish.py`) that lifts a
  bottom-anchored panel clear of the button rects; every other
  corner, and the boss-bar offset, behave exactly as before. A test
  sweeps every hero tile at both text sizes and asserts the panel
  never overlaps a button or leaves the board.
- The title menu's settings line read "(F11 toggles)Sprite: on" —
  a stray blank line between two f-strings dropped the separator.
  It now reads "(F11 toggles)  Sprite: on" like its neighbors.

### Changed

- Title-menu hierarchy: the settings block under MORE OPTIONS now
  reads one step quieter than the hero/difficulty steps, with a thin
  rule above it, so the three steps lead the screen. Presentation
  only — the menu text, keys, and every line the tests read are
  unchanged. The dimmed color is stepped back toward full brightness
  until it clears WCAG AA text contrast (4.5:1) on the panel, and
  large text (the high-contrast mode) is never dimmed.
- Title-menu rendering is about 30% cheaper (mean 29.8 ms → 20.8 ms,
  worst frame 34.2 ms → 25.3 ms in `tools/frame_time.py`, same
  machine). The silhouette backdrop's tiles and the panel's
  interior trace are clock-independent, so they are now built once
  per (size, palette, renderer) and blitted instead of re-issuing
  about 1,100 rect/line draws every frame; only the fog and torch
  flames, which move, are drawn live. The output is pixel-identical
  (verified byte-for-byte across three palettes, both text sizes,
  both motion modes, both renderers, and several clock values),
  and a test pins cold-cache and warm-cache frames to the same
  bytes.

## [0.58.0] - 2026-12-31

### Added

- **Reaperbrand** — a seventh proc weapon enchantment, peer to
  Frostbrand, Stormbrand, Venombrand, Voidbrand, Dawnbrand, and
  Riftbrand: from level 4, elite/boss/vault drops, the Forge
  Shrine, and the Tinker's reroll pool can all carry it (it
  joins both pools through the shared `choose_enchantment`
  pick, like every enchantment). Where the other brands hurt,
  mark, heal from, or move the struck foe, Reaperbrand finishes
  it: each melee hit through the bump/reach funnel that leaves
  its target alive but at or under 20% of its max HP has a 50%
  chance to execute it. Above the line the roll is never
  consulted and the target is safe whatever it would have
  drawn; a killing hit needs no execution. An execution is not
  a removal — the target's HP is set to zero inside the funnel,
  ahead of the other per-hit brands (an executed foe takes no
  freeze, poison, weaken, or rift with it), and the funnel's
  ordinary kill handling does the rest: kill counting, XP,
  drops, the codex, and the boss-defeat check all fire exactly
  as for a damage kill, and the on-kill brands (lifesteal,
  Dawnbrand) and the Stormcaller's chain lightning treat the
  fall the same way. Bosses are executed like anyone else, at
  the same chance: boss death already flows through this one
  path, the phase and enrage checks only ever look at a living
  boss (so neither can trigger post-mortem), and the defeat
  check clears any pending telegraph — gloom and ember marks
  included — before it can erupt. The roll rides its own
  seeded stream (level seed + 49, mixed with turn count and
  target tile like the other brand rolls), so save/reload can
  never re-roll a hit. Item, fighter, and save fields are
  additive; older saves load unenchanted. The Tinker's weapon
  write-back and the Forge Shrine imbue snapshot the reaper
  chance and threshold too, so a strip or reroll never leaves
  a stale proc behind.
- **Wishing Well** — a new floor feature (level 3+, 25% of
  non-boss floors, own RNG stream at level seed + 49, so no
  seed's layout or spawns move): a stone ring of still water
  (`°` glyph, droplet marker on the minimap, gray once dry).
  Stepping onto it offers a wish for 25 + 5 gold per depth,
  or walking away free — the well stays ready. The blessing
  is drawn when the floor is generated and saved with the
  well, so reloading can never re-roll it: one of healing
  (a health potion's 15 HP), the Regeneration, Adrenaline,
  or Thorns statuses at their data values, a bundle of 8
  arrows, or a charting of the whole floor (the Scroll of
  Mapping's mechanism) — every entry an effect the game
  already had, applied through its real system. One wish
  per well, then it runs dry. Unlike the Gambler's Chest,
  the well is not a gamble: the gold always buys a
  blessing, and only the blessing's kind is unknown. Wishes
  are counted on the end-of-run summary.
- **Seventh hero class: the Paladin** — the shielded guardian
  (HP 44, attack 7, defense 3, speed 8; potion, short bow, 8
  arrows, ward charm). Its passive **Aegis** begins every floor
  by setting the hero's shield pool — the ordinary Fighter
  shield that absorbs melee and arc damage — to 5, +1 per 5
  depths; a new floor refreshes to the formula value and never
  stacks. Full sprite identity (great helm, sun emblem, war
  banner, blessed longsword, sunburst cloak, cross badge)
  across all three palettes, en/pt/es strings, class records,
  and save round-trip of the mid-floor shield. Every digit key
  is a fixed menu key, so the Paladin is the seventh class row
  ("10. Paladin"), picked with the arrow keys or a tap; 4-9
  still pick the first six classes and `--class paladin` works
  as before.

## [0.57.0] - 2026-12-31

### Added

- **Riftbrand** — a sixth proc weapon enchantment, peer to
  Frostbrand, Stormbrand, Venombrand, Voidbrand, and Dawnbrand:
  from level 4, elite/boss/vault drops, the Forge Shrine, and
  the Tinker's reroll pool can all carry it (it joins both pools
  through the shared `choose_enchantment` pick, like every
  enchantment). Where the other brands hurt or mark the struck
  foe, Riftbrand moves it: each melee hit through the bump/reach
  funnel has a 20% chance to tear a rift under a surviving
  target and deposit it on a random legal tile within 5 tiles
  (Manhattan) of where it stood, under the teleport destination
  rules the blink scroll and teleport traps already use —
  walkable floor, never an occupied tile, never the
  stairs/trap/item/shrine/NPC tiles, picked from the sorted
  legal set. The teleport deals no damage and the target keeps
  its HP and statuses; when no legal tile exists in range,
  nothing happens. Bosses are too heavy for the rift: the roll
  is still drawn on a boss hit (the seeded stream stays
  uniform), but the chance against a boss is zero, so a boss is
  never moved. The roll and the destination pick ride one
  seeded stream (level seed + 47, mixed with turn count and
  target tile like the other brand rolls, the destination drawn
  from the same `Random` right after the roll), so save/reload
  can never re-roll either. Item, fighter, and save fields are
  additive; older saves load unenchanted. The Tinker's weapon
  write-back and the Forge Shrine imbue snapshot the rift
  chance and range too, so a strip or reroll never leaves a
  stale proc behind.
- **The Jeweler** — a sixth service NPC in the
  merchant/Tinker/Cartographer/Alchemist/Beastmaster family
  (`◊`, some floors from level 2, on his own RNG stream, level
  seed + 47): the Tinker's counterpart for the amulet slot.
  Bump into him to open his bench. **Re-cut** (40 + 10 per
  depth, the Tinker reroll's curve) replaces your worn amulet
  with a different one of the other three, drawn from the
  floor's own stream (level seed + 48, seeded fresh at the
  moment of the service like the Tinker reroll), so declining,
  reopening the overlay, or reloading a save can never fish
  for a better stone. The swap goes through the amulet equip
  machinery (`force_equip_amulet` in `core/amulets.py`), so
  every passive hook updates exactly as a normal amulet
  change does — including the Vitality rule: losing Vitality
  removes its 5 max HP and clamps current HP down to the
  reduced maximum, and gaining it raises max HP by 5 and
  heals 5 with it. The old amulet is consumed by the
  re-cutting. **Appraise/sell** (20 + 5 per depth, the
  Cartographer's curve) buys the worn amulet outright
  through the normal unequip path, leaving the slot empty;
  the gold is trade, not earnings, like a merchant buy-back.
  One service per Jeweler, then his bench goes still; a hero
  wearing no amulet is refused both services plainly and
  free, and declining is free. Placement, saves, minimap,
  HUD, palettes, and the balance bot's stationary-NPC
  blocking all follow the family pattern, so no seed's
  layout or spawns move.
- **Ascension tier 8 — Gilded Chains** — a new top rung on the
  ascension ladder, unlocked at best depth 40 (the ladder's
  +5-depths-per-tier pattern). The merchant's stock prices are
  50% higher, rounded up, scaled at the one place stock prices
  are baked — when the floor's merchant is placed — so the
  shop's displayed prices, what buying charges, and what a save
  stores all agree. The multiplier touches merchant stock
  prices only: buy-back sell prices still come from the
  unscaled catalog (what the merchant pays you is unchanged),
  and the service NPCs (forge shrine, Tinker, Cartographer,
  Alchemist, Beastmaster) price their own fees from their own
  data, never through the merchant, so their fees are
  unchanged. Tier name, stack and short text, menu cycling,
  per-tier records, save validation, and the `--ascension`
  flag all extend through the same `MAX_ASCENSION` plumbing
  as tier 7; tiers 1–7 and every base price are untouched.

## [0.56.0] - 2026-12-31

### Added

- **Dawnbrand** — a fifth proc weapon enchantment, peer to
  Frostbrand, Stormbrand, Venombrand, and Voidbrand: from
  level 4, elite/boss/vault drops, the Forge Shrine, and the
  Tinker's reroll pool can all carry it (it joins both pools
  through the shared `choose_enchantment` pick, like every
  enchantment). Where the other brands roll per hit, Dawnbrand
  is the on-kill brand: each melee kill through the bump/reach
  funnel — the kill site lifesteal hangs on — has a 35% chance
  to restore a flat 2 HP to the hero. The heal never scales,
  caps at max HP like lifesteal's, and a kill at full HP heals
  nothing and logs nothing. Only funnel kills feed it: bow,
  throwing-knife, whirlwind, status-tick, and thorns-reflect
  kills never proc it, the same boundary lifesteal keeps. There
  is no boss modifier — a boss kill is a kill. The roll rides
  its own seeded stream (level seed + 45, mixed with turn
  count and slain tile like the other brand rolls), so
  save/reload can never re-roll a kill; the offset base is
  shared with the Alchemist's transmutation draw, a different
  consumer on its own bare-seeded `Random`, so neither sequence
  can shift the other. Item, fighter, and save fields are
  additive; older saves load unenchanted. The Tinker's weapon
  write-back and the Forge Shrine imbue snapshot the dawn
  chance and heal too, so a strip or reroll never leaves a
  stale proc behind.
- **The Beastmaster** — a fifth service NPC in the
  merchant/Tinker/Cartographer/Alchemist family (`Þ`, some
  floors from level 2, on her own RNG stream, level seed + 46):
  bump into her to open her camp and serve your companion. If a
  companion travels with you, she trains it for gold (25 + 5 per
  depth) for the rest of the run — the Aether Sprite's zap
  strikes for 2 damage instead of 1, and the Moss Pup's fetch
  also restores 3 of the hero's health on delivery. The training
  is recorded per companion kind on the companion's run state
  (saved additively; older saves load untrained), so swapping to
  the other companion leaves it untrained. If you travel alone,
  she instead recruits either companion on the spot for a
  steeper fee (50 + 10 per depth), reusing the companion
  choice's machinery — the recruit is summoned beside the hero
  and the choice persisted as a preference — and arrives
  untrained. One service per beastmaster; a companion already
  trained or too little gold is refused plainly and free, and
  declining is free. Placement, saves, minimap (a new claw
  marker), HUD, palettes, and the balance bot's stationary-NPC
  handling all follow the family pattern, so no seed's layout
  or spawns move.
- **Endless Arena** — an endless variant of the arena, launched
  with **F** on the run-start menu or `--arena-endless`. Waves
  1–10 are the fixed arena's waves, formula for formula (same
  seeded composition, tiers, elites, boss every fifth wave, and
  the same between-wave breather: mend 40% of max HP, supplies,
  or press on for bonus score). Past wave 10 the fixed formulas
  level off, so the endless ones keep growing: regular waves add
  one enemy per wave past the fixed cap of 12, up to 15, boss
  waves add one minion per boss wave past the fixed cap of 6, up
  to 10, and enemy stat scaling advances every wave (scaling
  level = wave − 5) instead of every two. Waves run until the
  hero falls; death (or restarting) banks the attempt in
  `arena.json`'s new `endless_best` section — same score/wave/
  kills shape and ordering as the fixed best, shown on the
  records screen as its own line — and the fixed arena's rules,
  waves, and best are untouched. Saves carry an additive
  `arena_endless` flag; older arena saves load as the fixed
  arena.

## [0.55.0] - 2026-12-31

### Added

- **Voidbrand** — a fourth proc weapon enchantment, peer to
  Frostbrand, Stormbrand, and Venombrand: from level 4,
  elite/boss/vault drops, the Forge Shrine, and the Tinker's
  reroll pool can all carry it (it joins both pools through the
  shared `choose_enchantment` pick, like every enchantment).
  Each melee hit through the bump/reach funnel — bow, knives,
  and whirlwind never proc it — has a 20% chance to weaken a
  surviving target with the new `weakened` status (attack -2
  for 3 turns). No attack-down status existed (fatigue cuts
  defense, not attack), so the status system gains a carried
  `attack_delta` beside `defense_delta`: it folds into the
  fighter's effective attack, refreshes by reassertion instead
  of stacking, saves additively, and validates in the modding
  schema. The application goes through the status system, so a
  ward turns the weaken aside like any other status. There is
  no boss modifier. The roll rides its own seeded stream
  (level seed + 44, mixed with turn count and target tile like
  the other brand rolls), so save/reload can never re-roll a
  hit. Item, fighter, and save fields are additive; older
  saves load unenchanted. The Tinker's weapon write-back and
  the Forge Shrine imbue snapshot the void chance too, so a
  strip or reroll never leaves a stale proc behind.
- **The Alchemist** — a fourth service NPC in the
  merchant/Tinker/Cartographer family (`Æ`, some floors from
  level 3, on his own RNG stream, level seed + 44): bump into
  him to open his bench and transmute potions. Hand over ANY
  TWO carried drinkables — item templates of kind `potion` or
  `consumable` (the health, greater health, vigor,
  regeneration, antidote, and sunblood potions, the hearty
  feast, and the haste, stone skin, adrenaline, ward, and
  briar draughts; the two need not match, and offering the
  same kind twice needs two copies) — plus a small gold fee
  (10 + 2 per depth), and he brews ONE fine draught from a
  weighted pool of the rarer drinkables. The pool holds no
  plain health potion and no antidote, so the result is
  always a step up in rarity from the cheapest inputs. The
  brew is drawn from the floor's own seeded stream (level
  seed + 45, the Tinker-reroll mechanism): it is fixed for
  the floor and independent of the inputs offered, so
  declining, reopening, or save/reloading cannot fish for a
  better result. One transmutation per Alchemist; afterwards
  his flasks are stoppered and still. Carrying fewer than two
  drinkables, or too little gold when the second offering is
  made, is refused plainly and free and consumes nothing.
  Placement, saves, minimap (a new flask marker), HUD, and
  localization (en/pt/es) follow the family pattern; older
  saves load with no alchemist.
- **Four more weekly challenge modifiers** — the weekly
  rotation grows from six to ten. **Glass Cannon**: the hero
  starts with +2 attack and -1 defense (floored at 0), applied
  to the starting hero at the daily Fragile's application
  point, so it is baked into the saved stats. **Hoarder's
  Dream**: treasure-chest consumables and arrows double at
  roll time (boss and cursed chests; the gear piece stays
  singular, and chests hold no gold). **Swift Descent**: every
  enemy floor generation spawns — room spawns, the boss, and
  the vault guardian — carries +1 speed (mid-floor summons and
  mimic reveals keep their template speed; split foes inherit
  their parent's). **Second Wind**: descending the stairs
  restores the hero to full HP in place of the usual descend
  heal. All four reuse existing systems and are named in
  English, Portuguese, and Spanish like the original six.
  Rotation compatibility is an epoch change, not a silent
  remap: the index was `monday // 7 % len(rotation)`, so every
  week through 2026-W53 keeps the modifier the original
  six-rotation gave it (recomputed by that same formula), and
  from 2027-W01 the ten-modifier cycle starts at Glass Cannon
  and covers the set every ten weeks. Only unplayed future
  weeks changed schedule; recorded weekly runs store their
  modifier key and are untouched.

## [0.54.0] - 2026-12-31

### Added

- **Venombrand** — a third proc weapon enchantment, peer to
  Frostbrand and Stormbrand: from level 4, elite/boss/vault
  drops, the Forge Shrine, and the Tinker's reroll pool can all
  carry it (it joins both pools through the shared
  `choose_enchantment` pick, like every enchantment). Each
  melee hit through the bump/reach funnel — bow, knives, and
  whirlwind never proc it — has a 30% chance to poison a
  surviving target with the existing `poison` status (1 damage
  per turn for 3 turns, ignoring defense). The application goes
  through the status system, so a ward turns it aside like any
  other status, and reapplying follows the status system's own
  rule — refresh, never stack: the longer remaining duration
  and the stronger damage-per-turn win. There is no boss
  modifier. The roll rides its own seeded stream (level seed
  + 43, mixed with turn count and target tile like the frost
  and storm rolls), so save/reload can never re-roll a hit.
  Item, fighter, and save fields are additive; older saves
  load unenchanted. The Tinker's weapon write-back and the
  Forge Shrine imbue snapshot the venom chance too, so a
  strip or reroll never leaves a stale proc behind.
- **The Cartographer** — a third service NPC in the
  merchant/Tinker family (`¤`, some floors from level 2, on his
  own RNG stream, level seed + 43): bump into him to open his
  drafting table and, for 20 + 5 gold per depth, he charts the
  current floor — the whole layout joins the mapped set through
  the exact mechanism a Scroll of Mapping uses, so the chart is
  geometry only: no stairs/door/shrine/chest/merchant marker
  surfaces, hidden traps stay hidden, and no foe is alerted.
  One charting per Cartographer, then his table goes quiet; a
  floor that is already fully charted (by a scroll, by his own
  work, or by the hero's exploring) is refused plainly and free,
  and declining is always free. He is drawn in both render modes
  and all three palettes, marks the minimap with a compass rose
  once explored (gray once spent), and is named in the HUD like
  the Tinker. Saves are additive; older saves load with none.
- **Thorns status and the Briar Draught** — thorns is now a
  general status effect (`data/status_effects.json`), not just
  gear and affix plumbing: while it lasts (5 turns), a fighter
  carrying it reflects a flat 2 damage to any melee attacker.
  The reflect is resolved in the combat funnel beside the affix
  thorns, under the flat-reflect rule every existing source
  follows (the Briar Amulet, thorned armor, the thorn relic):
  defense and shield pools do not blunt it, it bites even on
  the killing blow, and ranged attacks, status ticks, and
  traps never trigger it. Reflected damage is a direct HP
  subtraction, never an attack, so it cannot trigger thorns
  (or barbs) in return — reflection never chains. The status
  stacks with gear reflects (Briar Draught + Briar Amulet
  returns 3), never with itself; reapplying refreshes it. The
  source is the **Briar Draught**, a status-driven consumable
  in the Adrenaline Draught's mold: it joins the consumable
  spawn rotation and the merchant's stock (35 gold, level 3+),
  shows in the status pips and inspect like any status, and
  rides saves additively (older saves load reflect-free). The
  codex now counts 39 items.

## [0.53.0] - 2026-12-31

### Added

- **Stormbrand** — a second proc weapon enchantment, peer to
  Frostbrand: from level 4, elite/boss/vault drops, the Forge
  Shrine, and the Tinker's reroll pool can all carry it (it
  joins both pools through the shared `choose_enchantment`
  pick, like every enchantment). Each melee hit through the
  bump/reach funnel — bow, knives, and whirlwind never proc
  it — has a 20% chance to arc a flat 4 lightning damage to
  the nearest other living enemy within 3 tiles of the struck
  target. The damage never scales and follows the secondary
  damage path the Stormcaller's chain lightning and thorns
  use: defense does not reduce it, a shield-bearer's shield
  absorbs it first, and there is no boss modifier. With no
  second foe in range nothing arcs and nothing is logged.
  The roll rides its own seeded stream (level seed + 42,
  mixed with turn count and target tile like the frost roll),
  so save/reload can never re-roll a hit. Item, fighter, and
  save fields are additive; older saves load unenchanted.
  The Tinker's weapon write-back now also refreshes the
  Frostbrand chance it rebuilds, so a strip or reroll can no
  longer leave a stale freeze chance behind.
- **Ascension 7 — Fading Light**: a new top rung on the
  ascension ladder, unlocked at a best recorded depth of 35.
  Your vision radius is 1 less. The penalty is taken off the
  radius after the darkness caps (the Darkness depth event, the
  Gloom curse, and the darkness the Eternal Night weekly forces
  on every floor), so it stacks with darkness instead of being
  swallowed by a cap — a darkness floor is seen at radius 4, not
  5 — and the result is floored at a radius of 2, so the hero is
  never blind. The Aether Lens still pierces it, exactly as it
  pierces the darkness caps. It stacks on every lower tier as
  usual, is recorded per difficulty and tier like the other
  tiers, and shows in the menu, help, records, share line, and
  run summary. Generation is untouched: the same seed builds the
  same dungeon at every tier. Records and saves written by older
  builds keep loading unchanged.
- **Mimic treasure chests** — mimics have escaped the secret
  rooms. From level 5, about 1 in 12 (8%) of the ordinary
  treasure chests — a boss chest, or a cursed floor's extra
  chest — is a mimic in disguise, rolled as a pure function of
  the level seed on its own stream (level seed + 42), so no
  seed's layout, spawns, or loot ever change; only the chest's
  saved `mimic` flag differs, and older saves load with no
  mimic. It looks exactly like a real chest until stepped on:
  then it sprouts teeth, knocks the hero back to a free
  neighbouring tile, and fights instead of paying out. Its
  stats scale modestly with depth (18 HP / attack 6 at depth
  5, +2 HP per depth and +1 attack per five depths after,
  plus the difficulty's enemy bonuses; defense 1, speed 9),
  and killing it leaves the real chest where it fell, holding
  the full would-be loot — step onto it to claim as usual.
  The mimic joins the codex (a code-side template, like the
  Embermancer's, kept out of `data/enemies.json` and flagged
  `no_spawn` so it never appears as a random spawn) and can be
  inspected once woken. The Gambler's Chest is still never a
  mimic, and secret-room cache mimics are unchanged.

## [0.52.0] - 2026-12-31

### Added

- **Sixth hero class: the Ranger** — the bow specialist, picked
  with key **9** on the run-start menu (or `--class ranger`).
  A fast, thin-skinned archer (36 HP, attack 7, defense 1,
  speed 11) with the deepest quiver of any class (20 arrows),
  whose **Deadeye** trait adds +1 bow damage and +1 bow range
  to every shot: the damage rides the existing
  ``bow_damage_bonus`` the Pyromancer carries, and the range
  rides a new ``bow_range_bonus`` applied where the Longshot
  talent adds its own, so the short bow reaches 7 tiles for the
  Ranger. Melee, knives, and bombs are untouched, and no
  difficulty numbers change — the same seed builds the same
  dungeon for every class. The Ranger gets the full class
  footprint: per-class records, its own sprite silhouette
  (feathered hood, quiver, hunting bow, arrow badge) in every
  palette, flavored ability names (Fleet Dash, Thorn Cyclone),
  and Portuguese/Spanish names and trait text (Patrulheiro /
  Explorador). Older saves load unchanged; the menu's class-key
  hint now reads 4/5/6/7/8/9.
- **Portal pairs** — on some non-boss floors from level 3
  (30%), two linked gates (`Θ`, teal) stand in two different
  rooms beyond the spawn room, placed on their own RNG stream
  so no seed's layout or spawns change. Stepping onto one gate
  moves the hero out of its twin in the same move — the turn is
  spent as usual, exactly like a teleport trap — and the pair
  works both ways for the whole floor. Following the teleport
  precedent that a teleport never lands the hero on an occupied
  tile, a gate whose twin is blocked (an enemy, a wanderer, the
  merchant, the tinker, or the co-op partner) refuses with a
  plain log line instead of stacking fighters. Enemies never
  use portals. Both gates share one glyph and color on the
  board and an hourglass marker on the minimap once explored;
  the pair saves additively, so older saves load with none.
- **Embermancer boss** — a sixth boss joins the fifth-level
  rotation as cycle slot 4, first met at depth 30: a
  brazier-crowned fire caster (base HP 52, attack 8, defense 2)
  whose signature is the floor itself. Every few engaged turns it
  kindles a cross of tiles around the hero — the hero's tile plus
  the walkable cardinal neighbours — and the kindled tiles erupt
  at the start of its next turn for attack +2 through the normal
  funnel; between eruptions it uses a plain ranged attack (range
  6, attack 6, no status). Fairness is structural, as with the
  Gloom Herald's marks: one steppable neighbour is always left
  unkindled and diagonals are never kindled, stunning or a phase
  change cancels pending zones, and the zones are saved
  additively mid-fight. It has no half-HP event of its own — the
  shared boss enrage applies to it normally, with pending zones
  counting as a telegraph in flight so the rage buff defers
  until the eruption resolves as promised. The rotation is a
  pure cycle, so the first four boss floors are unchanged
  (5 Warden, 10 Tyrant, 15 Revenant, 25 Herald) and the cycle
  now runs Warden, Tyrant, Revenant, Herald, Embermancer,
  repeating every five non-final boss floors (the Null Sovereign
  still holds every twentieth depth). The boss is defined in
  code (core/embermancer.py, stats included) rather than in
  data/enemies.json — that file's roster is the contributor
  good-first-issue surface (issue #56) — with a codex entry,
  sprite and palette entries, phase adds (ember imps, then an
  imp and a cultist), inspect text, and arrival/defeat lines in
  English, Portuguese, and Spanish.

## [0.51.0] - 2026-12-31

### Added

- **Frostbrand enchantment** — a fourth enchantment joins the
  pool (melee weapons, level 4+, same weight and depth gate as
  Vampiric lifesteal): each melee hit — adjacent or spear reach,
  through the same funnel lifesteal rides — has a 25% chance to
  freeze a surviving foe with the existing Frozen status (2
  turns, turn-skipping). Bosses resist at half chance (12.5%).
  A freeze can never stun-lock: Frozen shatters the moment
  damage lands, and a thawed foe's recovery immunity guarantees
  it at least one free action before any re-freeze can stick.
  The proc roll rides its own seeded stream, so saving and
  reloading before a hit never re-rolls it. Frostbrand gear
  drops from the usual enchanted sources (elites, bosses,
  vaults) and the Forge Shrine can offer it; the trait's chance
  is saved additively on weapons and the hero, so older saves
  load unfrozen at 0%.
- **Gambler's Chest** — a rare chest variant (level 2+, 18% of
  non-boss, non-cursed floors) in violet with a coin emblem and a
  `¢` glyph. Stepping onto it offers a wager instead of loot: stake
  gold on one roll, or walk away free and leave it ready. The stake
  follows the Forge Shrine's price (30 + 10 per depth). The roll is
  fixed when the floor is generated and saved with the chest, so
  reloading can never re-roll it: of 100, jackpot 5 pays back 3x
  the stake, win 25 pays 1.5x, push 20 returns the stake, loss 42
  pays nothing, and cursed 8 pays nothing and lays the Fatigue
  curse on the hero (defense -2 for 4 turns). Payouts count toward
  gold earned; a hero who cannot afford the stake is refused and
  spends nothing. It is never a mimic — mimics remain only the
  secret rooms' cache chests. The end-of-run summary counts
  gambler's chests played, and the offer and outcome lines are
  translated in Portuguese and Spanish.
- **The Tinker** — a friendly NPC on some floors from level 3
  (30% chance, his own placement stream, so no seed's layout or
  spawns move). Bump into him to open his bench: for gold he
  reworks your equipped melee weapon's enchantment — strip it
  away entirely (15 + 5 per depth, no refund) or reroll it into
  a different enchantment from the forge shrine's offer pool
  (40 + 10 per depth, never the one it already carries; where no
  other enchantment is legal at that depth he refuses plainly
  and free). One service per tinker, then his bench goes quiet;
  with no weapon or no enchantment he refuses plainly and free,
  and declining always costs nothing. He is drawn as a workbench
  with an anvil (¶), named in the HUD once explored, and marked
  on the minimap with a hammer silhouette (explored only, gray
  once spent). His lines are translated in Portuguese and
  Spanish, and his state saves additively with the run.

## [0.50.0] - 2026-12-31

### Added

- **Hall of Fame** — the records screen now remembers the heroes
  who won: when a run ends in victory, an entry joins the Hall of
  Fame in the records file — hero class and level, difficulty,
  depth, score, the relic carried at the end, the date, and the
  mode marks (Endless, ascension tier, Ironman, daily modifier).
  The hall keeps the twenty most recent victories, newest first,
  and the records screen shows the newest three (each shown entry
  trades a row of recent-runs history, so the panel still fits);
  before the first win it reads "No victories yet — the hall
  awaits." Deaths never enter the hall — a banked victory that
  continues endless and later falls is remembered as a fall, not
  a win. The section is additive: older records files load with
  an empty hall, and best-run updates preserve it. The title and
  empty line are translated in Portuguese and Spanish.
- **Victory loop** — claiming the Expedition win is no longer
  the only way to answer the depth-15 offer. Descending into the
  loop banks the victory and re-arms the same choice 15 depths
  deeper (30, 45, ...), with the run's loop counter rising each
  time; claim at any offer to end the run as a victory there.
  Falling in a loop still records the run as a victory, with the
  loop reached and the final depth in the history and on the
  end-of-run summary. Scaling past 15 is the ordinary unbounded
  descent — no new curve — and depth keeps paying score through
  the existing formula.
- **Weekly challenge mode** — the daily run's sibling at week
  scale. Press **W** on the difficulty menu (or launch with
  `--weekly`, which overrides `--seed`; `--daily` wins if both
  are given) to play this week's shared seed: the ISO year and
  week as `YYYYWW` (2026-12-31 → `202653`), the same dungeon
  for everyone all week. Each week also carries one rotating
  challenge modifier, a pure function of the week so any past
  week's can be recomputed: **Blood Moon Rising** (a blood moon
  rises on every floor it may legally rise on), **Cursed
  Depths** (every eligible floor is cursed, with its richer
  hoards), **Eternal Night** (darkness on every floor — sight
  reaches less far), **Golden Fever** (foes drop gold twice as
  often), **Bitter Cup** (potions heal half), and **Swarm**
  (one extra enemy per room). Every modifier reuses an existing
  system — depth events, floor curses, the gold drop-chance
  funnel, the drink-time potion fractions, the spawn-count
  hook — and none adds a mechanic; consecutive weeks always
  differ and the rotation covers all six every six weeks.
  Records keep a per-week weekly best ranked like the daily
  bests (a victory outranks any depth, then depth, then kills),
  and the records screen shows this week's status (not
  attempted yet, or its best) beside the latest week's best.
  The menu previews the week and its modifier, the end-of-run
  summary names a weekly run with its week, the share line and
  leaderboard name the run weekly, and modifier names and
  descriptions are localized in English, Portuguese, and
  Spanish. A run is never both daily and weekly; like the
  daily, a weekly run may still carry an ascension tier or
  ironman stakes, and never enters the arena. Saves and
  replays carry the weekly flag additively — older saves load
  as the non-weekly runs they were played as.

## [0.49.0] - 2026-12-31

### Added

- **Boss enrage at half HP** — the first time a boss is left alive
  at half HP or less, it flies into a one-time rage: +2 attack
  (melee and ranged) and +1 defense for the rest of the fight,
  announced in the log (in English, Portuguese, and Spanish) with
  a burst at the boss's tile. Any damage source can set it off,
  including a poison or venom tick at the start of the boss's own
  turn; a blow that kills outright never does. The Rime Revenant
  is the exception — its gravefrost shell already shatters at the
  same threshold for the same +2 attack. Fairness is preserved: a
  telegraphed special already in flight (a wound-up slam or
  charge, laid gloom marks, a held aim) still resolves with the
  pre-rage numbers — the rage triggers and is announced at once,
  but the buff itself lands only once nothing is in flight, so it
  strengthens fresh actions only. This is separate from the boss
  phase transitions at 2/3 and 1/3 HP and from the soft,
  time-based enrage that punishes stalling. The inspect overlay
  states the rule before it happens and marks it spent after.
  Saves are additive: the triggered/deferred flags load as
  untriggered from older saves, and an already-enraged boss stays
  enraged without ever re-triggering.
- **Throwing Knives** — a new stackable ranged consumable, and
  the catalog's first weapon: bundles of 3 balanced blades join
  the floor-spawn rotation from level 2 and the merchant's stock
  (15 gold a bundle). Using a stack from the use-item overlay
  opens targeting for free; confirming a target within 5 tiles
  with a clear line of sight throws one knife for a flat 6
  damage (reduced by defense like any hit, minimum 1) and costs
  the turn. No bow and no arrows are needed — a ranged answer
  for melee builds, at shorter range than the bow's 6 and with
  no on-hit status. Like the bow there is no accuracy roll: a
  confirmed throw at a legal target always connects, while a
  cancelled or invalid throw spends neither knife nor turn.
  Knives are ammunition-kind, so the merchant sells bundles but
  never buys single blades back. Aim and refusal lines are
  localized in English, Portuguese, and Spanish. The use-item
  overlay's number keys now reach every usable consumable
  (the Scroll of Mapping's slot included).
- **Amulet slot** — a third equipment slot alongside armor and
  weapon. Amulets are gear with a *passive* instead of a stat
  bonus: the Vitality Amulet (+5 max HP while worn; equipping
  grants the health), the Wardstone Amulet (+1 defense), the
  Gilded Amulet (foes drop 10% more gold, rounded up), and the
  Briar Amulet (melee attackers take 1 damage, stacking with
  thorned armor). They follow the house equip rule — each passive
  has a gear score and only a strictly better score replaces the
  worn amulet; a replaced amulet drops back on the floor, never
  destroyed. From level 2, a per-floor chance (own RNG stream)
  appends one amulet to the guaranteed floor plan, last, so
  earlier spawns keep their tiles and amulet-less floors are
  unchanged. The worn amulet shows on the hero sprite, on its
  own inventory line, and in the codex (37 items; the codex wrap
  widened 76 -> 88 chars so the fully-discovered page still fits
  the screen); saves are additive — older saves load with the
  slot empty.

## [0.48.0] - 2026-12-31

### Added

- **Regenerating elite affix** — a seventh affix joins the pool
  on the same terms as its peers (equal weight, the conservative
  affixed stat trade, a distinct cross badge on the elite ring).
  The elite mends 2 HP at the start of each of its turns, never
  above max HP and never on the turn it spawns. Poison or venom
  in its veins holds the mending shut while the dose lasts — the
  poison-tipped bow is the natural counter. A mend that actually
  restores HP shows as a heal floater and a log line; a bearer at
  full HP stays silent. Saves are additive: older saves load
  with no regen parameters.
- **Secret rooms, counted and translated**: secret rooms (level
  2+, hidden behind a fake wall since they were introduced) now
  feed the run stats — discovering one, by inspecting beside the
  wall or by bumping it open, increments a counter the
  end-of-run summary shows as "Secret rooms found". Their log
  lines (the cold-draft hint, the inspect reveal, the door
  grinding open, the treasure cache, and the mimic) are
  localized in English, Portuguese, and Spanish, and the player
  guide's dungeon section documents them. The rooms themselves
  are unchanged: the same seeds hide the same secrets, found
  the same ways, and older saves load as before.
- **Scroll of Mapping** — a quiet counterpart to the Scroll of
  Reveal. Reading it (from the use-item overlay, costing the
  usual turn) charts the whole floor's layout on the minimap —
  walls and halls only. The chart lives in its own per-floor
  memory, separate from explored memory, so nothing else
  surfaces with it: no stairs, door, shrine, chest, or merchant
  markers, hidden traps stay hidden, no foe is alerted, and the
  main board's dimmed memory, click-to-move, and companion
  hints are untouched. A floor already fully charted refuses
  the scroll and keeps it. It joins the wave-2 consumable
  rotation on floors from level 2, the merchant stocks it from
  level 3 at 30 gold, and the codex and item flavor cover it in
  English, Portuguese, and Spanish. Saves are additive: the
  chart is saved as `mapped_tiles`, so a mid-floor save keeps
  it, and older saves load uncharted.

## [0.47.0] - 2026-12-31

### Added

- **Forge Shrines** (`†`, level 3+, some floors): a third shrine
  kind, placed with the others on its own RNG stream (level
  seed + 36), so no seed's layout, spawns, or other shrines ever
  move. Stepping onto one opens a choice (the step is the turn;
  the choice is free): pay gold — 30 + 10 per depth — to imbue
  your equipped melee weapon with the enchantment the forge
  rolled for this floor from the usual weapon enchantments. If
  your weapon already carries the offered enchantment, the forge
  re-rolls its offer once (stored on the shrine, so reopening
  can never fish); when nothing else is legal at that depth the
  offer is void and nothing can be bought. Replacing a different
  enchantment names both in the overlay and happens only on your
  explicit confirm — declining is free and the shrine stays
  ready. One successful imbue spends the shrine. The run summary
  counts forge imbues, the minimap marks forge shrines with an
  anvil silhouette (bright while ready, gray once spent), and
  the shrine's strings are localized in English, Portuguese,
  and Spanish. Saves are additive: older saves load with no
  offer recorded.
- **Ironman mode** — an opt-in stakes modifier for any run,
  toggled with **B** on the run-start menu or launched with
  `--ironman`. The exact rule: saving works normally, but a
  *successful load consumes the save* — the file and its
  rotated backups are deleted the moment the run is loaded, so
  the run can never be re-loaded; and when an ironman run ends,
  in death or at the win screen, any save it still has is
  deleted too, so death is final. The flag is part of the run
  from its first floor and can never change mid-run. Saves
  carry it additively (older saves load as the non-ironman runs
  they were). Compensation: an ironman run's score counts
  **double** (x2) everywhere a score is shown, the end-of-run
  summary and share line mark the run "Ironman", ironman runs
  are scored even in the default Expedition mode, and the
  records screen keeps a per-difficulty **Ironman best**,
  ranked by score like the mode bests.
- Traps can now be disarmed: stand beside a spotted trap and
  press `-` (remappable like every other action; no gamepad
  button was free, so the pad keeps its existing layout). The
  attempt costs a turn and succeeds 60% of the time, +3% per
  hero level (capped at 95%), paying 5 XP — half a tier-1 kill —
  on success; a failed attempt springs the trap on the hero at
  once. Hidden traps can never be disarmed blind. Disarmed
  traps render crossed out, and the state saves additively so
  old saves load unchanged.

## [0.46.0] - 2026-12-31

### Added

- **A companion choice — the Aether Sprite or the Moss Pup.**
  The companion is no longer only the aether sprite: open
  Settings (PageUp) and press the companion key (End) to choose
  who travels with you — **1** the Aether Sprite (unchanged: it
  follows, zaps a visible enemy for 1 damage every few turns,
  and hints at explored potions), **2** the Moss Pup (a mossy
  pup that follows at your heels and never attacks; after a
  fight on each floor — a kill recorded and no enemy visible —
  it fetches one supply, once per floor: a health potion when
  you carry fewer than 2, else 6 arrows when you carry fewer
  than 8, and nothing when you are well stocked), or **3**
  travel alone; Esc keeps your current companion. Exactly one
  companion ever travels: choosing the other replaces the
  current one. The choice is a free action, is described in
  English, Portuguese, and Spanish, and the End toggle keeps
  working exactly as before with whichever companion you chose.
  The chosen kind is a persisted preference and is saved with
  the run (additively — saves from before the choice load as
  the sprite they always were, and a sprite run's companion
  state keeps its old shape). The pup has its own drawn
  silhouette and `&` glyph, with a moss-green semantic color
  in all three palettes.
- **Bounty**, a sixth floor-quest kind: when a floor spawns an
  elite, the quest roll can name one of them as a bounty target.
  The target is an ordinary elite — same stats, same affix, same
  guaranteed drop — carrying a bounty mark: a crosshair around it
  on the board and a crosshair on the minimap while it is in
  sight. The quest line and the (localized) floor announcement
  name it in full, affix included — "Bounty: slay the Vampiric
  Elite Goblin Skirmisher". Killing the marked elite pays 25
  gold (a health potion where no gold economy exists), level
  with the clear-floor and untouched quests at the top of the
  quest reward scale; killing any other elite pays nothing.
  Descending without the kill ends the quest like any other.
  The mark and the target's name save with the run, so a bounty
  survives save/load mid-quest; older saves load unmarked.
- **Ashfall**: a second weather layer for the Ember Halls (and
  their Pyreheart endgame return, which shares the biome key).
  Over the existing ash fall, slow warm-grey motes now drift
  mostly sideways through the torchlight, every sixth still
  glowing faintly — round soft motes where the flakes are
  tumbling diamonds, with a dimmer grey in the colorblind
  palette so the two layers stay apart. Like all weather here
  it is purely cosmetic (no weather kind has a gameplay
  effect), derived from the biome key alone so saves are
  untouched, and every other biome's weather — and the flakes
  themselves — renders exactly as before. A trilingual lore
  line (`weather.ashfall`, en/pt/es) names it.

## [0.45.0] - 2026-12-31

### Added

- **Ascension 6 — Bitter Draughts**: a new top rung on the
  ascension ladder, unlocked at a best recorded depth of 30.
  Healing potions restore 20% less (a drink-time fraction that
  stacks with the Thirst curse's, derived like it so saved items
  are never rewritten; the full-heal sentinel is untouched and a
  potion always restores at least 1 HP). It stacks on every lower
  tier as usual, is recorded per difficulty and tier like the
  other tiers, and shows in the menu, help, records, share line,
  and run summary. Records files written by older builds keep
  loading unchanged; tier values above 6 in a records file or
  save are still rejected/skipped as before.
- Spears: a melee weapon family with **Reach 2**, one per tier
  band — Short Spear (+1 attack), Spear (+1), and War Spear (+2).
  Bump toward an enemy exactly two tiles away in a straight
  cardinal line and you strike it in place instead of stepping
  closer, through the normal melee rules (elite affixes like
  Barbed reflect reach strikes; the bow stays the safe answer).
  A wall, a closed door, or another enemy in between blocks the
  strike, and diagonals never reach. Reach is the premium: the
  damage sits below the band's classic weapon (dagger/sword/axe
  +1/+2/+3; the first band is already at the scale's floor), and
  the equip gear score counts reach as +1, so a spear and its
  band's classic weapon are sidegrades that never silently swap.
  Spears join the weapon drop pools like the classics: the
  guaranteed floor weapon is sometimes the band's spear, and
  boss, vault, and cursed chests — and enchanted drops — can pay
  one at the rolled tier. The item inspect and inventory name
  the reach ("Reach 2"), and spears have their own floor and
  held silhouettes.
- A screenshot key: **F12** saves a PNG of the current frame —
  exactly as displayed, in any state (menu, overlays, end
  screens, run summary) — to `~/.aetherfall/screenshots/`
  (or `$AETHERFALL_SCREENSHOTS_DIR` / `--screenshots-dir`).
  Names are timestamped and depth-stamped
  (`aetherfall-20261231-235959-depth12.png`) and never overwrite
  an earlier capture (same-second captures gain a `-2`, `-3`
  suffix). The gamepad's right-stick click (R3) screenshots too,
  unless a pad remap claims R3 for another action. A failed
  write is reported in the log instead of raising. F12 is also
  the remappable `screenshot` action's default, with a fixed
  fallback like F11's.

### Changed

- The plain-text log export moved from **F12** to the **Menu**
  key (the `export_log` action's new default), so F12 could take
  the screenshot job. Existing `keybindings.json` files that
  bind `export_log` explicitly are unaffected.

## [0.44.0] - 2026-12-31

### Added

- A sixth biome band, **The Verdant Deep**: an overgrown,
  green-drowned wing that joins the descent in the deep cycle.
  From depth 31 the endgame lap lengthens from ten depths to
  twelve, with the Verdant Deep woven in last (first reached at
  depths 41-42, returning every twelve depths). The deep cycle
  opens on a lap boundary whose first five bands coincide with
  the old cycle's, so every depth from 1 to 40 keeps exactly the
  biome it had before — no existing floor was re-themed. The
  band is presentation only (no biome mechanic) with full
  citizenship: deep green-teal tile tints verified against all
  three palettes, drowned-ruin parallax silhouettes, drizzle
  ambient particles under a green grade, moss-and-rubble tile
  decals, leaf-pattern room decor in its own cloth colors, a
  "drowned harp" music voicing with a committed procedurally
  generated arpeggio loop (`arp_verdant_deep.wav`, reproducible
  via `tools/generate_music.py`), and lore lines in English,
  Portuguese, and Spanish. The floor banner and help overlay
  name it like every other biome.
### Changed

- The alarm trap's bell lines in the message log are now
  localized through the UI string table (`trap.alarm.*`) in
  English, Portuguese, and Spanish, like the depth-event
  announcements; the English wording is unchanged. The alarm
  trap itself (level 3+, a ringing bell that alerts living
  non-boss enemies within 10 tiles — Chebyshev distance, sound
  carries through walls — for 6 turns while dealing no damage)
  is covered by new boundary tests: exact radius edge, sound
  through walls, dead enemies ignored, one-shot re-stepping,
  spotting/minimap reveal, and its spent state surviving a
  save/load round-trip.
- The merchant now buys back your consumables. The shop opens in
  buy mode as always; pressing Tab inside it switches to selling,
  where the number keys sell the carried consumables it lists —
  potions, scrolls, bombs, smoke bombs, and draughts — at half
  their merchant value (rounded down; consumables the merchant
  does not stock sell at half a catalog value in line with their
  stocked peers). Gear, relics, arrows, and keys are never
  sellable and never appear in the sell list. Selling is a free
  action like buying, gold is credited at once, sold items do not
  join the merchant's stock, and sale gold does not count as
  "gold earned" in the end-of-run summary — that counter still
  tracks only kills and quests. All sell-mode wording ships in
  English, Portuguese, and Spanish through the UI string table.

## [0.43.0] - 2026-12-31

### Added

- Daily runs now report themselves everywhere a run is summed
  up. Daily records keep whether the day was won (additive in
  the records file; a victory outranks any depth for the day's
  best), the end-of-run summary replaces its seed row with a
  daily line naming the run's calendar date (seed included, row
  count unchanged), and the records screen shows today's daily
  status — not attempted yet, today's best depth, or a victory —
  whenever the latest daily record on file isn't today's. The
  date is the player's local date, now documented as such in
  the player guide. All new wording ships in English,
  Portuguese and Spanish through the UI string table.
- A sixth elite affix, **Barbed**: half the damage the elite
  takes from a melee hit is reflected back at the attacker
  (rounded down, min 1, capped at 5 raw damage per hit), blunted
  by the attacker's armor like any attack — so a huge crit can
  never one-shot you through your own swing, but the reflection
  can still kill a careless attacker, and it bites even on the
  blow that kills the elite, exactly like the older flat
  Thorned affix. Ranged attacks reflect nothing (the bow is the
  safe answer), damage absorbed by a shield pool reflects
  nothing, and a dashing attacker cannot be caught by the barbs.
  Barbed rolls in the same affix pool with the same weight and
  stat trade as its peers, wears a new spiked-ball badge on the
  elite ring, and is named and explained in the inspect overlay
  in English, Portuguese, and Spanish.
- Combat-aware dynamic music, completed: the reactive pulse and
  arpeggio layers already followed visible danger, and now the
  score holds its nerve. Once you join a boss fight, the music
  stays at combat intensity for the whole fight — even while the
  boss steps out of view — instead of dropping whenever it left
  the screen (the boss drone itself still sounds only for a boss
  actually on screen, so an unmet boss never leaks). And when the
  last visible enemy leaves, the layers now hold their combat
  level for 4 seconds of quiet before settling, so a foe blinking
  around a corner no longer makes the music flap; menus and death
  still calm it instantly. A new **Dynamic music** preference
  (settings screen, ``--dynamic-music`` / ``--no-dynamic-music``,
  saved between launches, on by default) pins the layers to their
  calm mix for players who want the bed's ambient/boss crossfade
  without the reactive swell; music volume, the music toggle, and
  mute behave exactly as before either way.

## [0.42.0] - 2026-12-30

### Added

- End-of-run summary screen: when a run finishes — a death, or
  finishing at the depth-15 win screen — a summary panel now
  covers the end screen with the run's full report: class and
  difficulty, outcome, depth reached, turns and time, kills,
  damage dealt and taken, gold earned, items used, bosses
  defeated, relics collected, hero level and rank, score (scored
  runs) and seed, plus Aether Fonts channeled, Sealed Vaults
  opened and cursed floors survived when the run met them. It is
  a layer over the existing end screen, not a new mode: the
  first key, pad press or tap dismisses it and is then handled
  exactly as the banner underneath would handle it, so restart,
  records and stats keep their usual keys, and the leaderboard
  name prompt still comes first when a run qualifies. The gold,
  boss, relic, font, vault and cursed-floor tallies are new
  run-event counters on the run statistics, incremented at each
  event and saved additively (older saves load them as zero);
  all summary wording ships in English, Portuguese and Spanish
  through the UI string table.
- Blood Moon, a fifth depth event (from level 3, non-boss
  floors): both edges sharp. Foes gain a bonus phase every other
  hero turn — the inverse of haste's halving, through the same
  enemy-phase funnel — while slain normal enemies pay gold at
  the cursed floors' boosted chance (35% → 50%) and may also
  drop a health potion or an arrow bundle (20%). Telegraph
  fairness is structural: a telegraph raised during a hero turn
  (an archer's aim, a boss's wound-up slam/charge, the Gloom
  Herald's marks) is held through the bonus phase and never
  resolves in it, so the hero always gets a full turn to answer.
  Announced in the descend log and tagged in the HUD like the
  other events, with en/pt/es names and announcements. One
  precedence: a floor curse outranks the moon — when both roll,
  the curse wins and the Blood Moon does not rise, so its
  cadence never compounds with a second floor-wide modifier.
  Saves are additive (`blood_moon_parity` beside the
  haste/adrenaline parities; the event itself rides the existing
  `floor_event` key), and descending leaves the moon behind.
- Gamepad remapping: the `"gamepad"` section of
  `keybindings.json` rebinds any pad button (confirm, cancel,
  target, bow, wait, inventory, potion, help, pause) by name
  (`"a"`, `"lb"`, `"left_bumper"`, `"start"`, ...) or number,
  with the keyboard table's rules — overrides apply in a fixed
  order, unknown actions/buttons and duplicate buttons are
  reported and ignored, and the result is always a complete
  one-button-per-action layout, so confirm and cancel can never
  share a button and targeting stays select-then-confirm on any
  layout. Config files without the section load the 0.39.0
  default layout unchanged; pad movement (D-pad/left stick) is
  not remappable. The help overlay names the bound buttons.

## [0.41.0] - 2026-12-30

### Added

- Minimap parity for the Aether Font: an explored, unspent font
  now marks on the minimap as a basin outline in the font's sky
  blue (all three palettes), and the help legend names it
  ("basin = font"). A spent font drops off the map entirely,
  like an opened chest — once its boon is taken it is inert
  scenery, so the marker goes with the gift.
- Cursed floors: from level 4, some non-boss floors are cursed
  with exactly one curse — Gloom (sight shrinks to the Darkness
  event's radius), Frailty (-1 derived defense while on the
  floor), or Thirst (potions restore 25% less while on the
  floor). The curse is announced in the descend log and on the
  floor banner by name the moment the floor is entered, and
  tagged in the HUD effects line; descending clears it. In
  exchange, a cursed floor holds one extra chest placed like
  the Aether Font (own RNG stream, level seed + 32, on a tile
  nothing else claimed) with boss-chest contents, and normal
  enemies drop gold more often (35% → 50%). Tuning lives in
  `data/cursed_floors.json`; the roll uses its own stream
  (level seed + 31), so existing seeds' layouts and spawns are
  unchanged, and saves are additive (`floor_curse` key plus
  `cursed_chest`).
- Spanish UI localization completed: all 250 keys of the UI
  string table (`core/i18n.py`) now have Spanish entries at full
  parity with English and Portuguese — menus, HUD, help,
  inventory, inspect, records, opening log, tutorial, events,
  classes, and pluralized count phrases. Until now, choosing
  Español translated the lore and main quest but silently left
  the whole UI in English; the two main-screen lookups that
  special-cased Portuguese (help goal line, opening log line)
  now serve Spanish the same way. Spanish plural rules (singular
  only at exactly 1) and the `.` thousands separator are wired
  in, and a coverage test pins the parity so it cannot silently
  regress.

## [0.40.0] - 2026-12-30

### Added

- Aether Font: an optional floor objective. From level 2, some
  non-boss floors hold one font (`Ω`) in a normal room. Stand on
  it and wait to channel for 3 consecutive turns while enemies
  keep acting — taking damage (a blow, a trap, a poison tick) or
  spending a turn on anything else breaks the channel and loses
  the progress. Completing it grants one boon for the rest of
  the run, fixed when the floor is generated: +1 attack, +1
  defense, or +10 max HP (healing the gain). Each font works
  once, then is inert scenery, and ignoring it costs nothing.
  Tuning lives in `data/aether_font.json`; placement uses its
  own RNG stream (level seed + 30) on a tile nothing else
  claimed, so existing seeds' layouts and spawns are unchanged.
  The boons ride on the hero like the campfire's bonuses and
  save additively, as do the font and mid-channel progress.
- A fifth hero class, the **Stormcaller**: a lightning duelist
  (36 HP, attack 8, defense 1, speed 11; potion, bow, 12 arrows)
  whose staying power pays for its signature — **chain
  lightning**. When its bow shot or melee hit (bump attack or
  whirlwind) kills an enemy, lightning arcs to the nearest other
  enemy within 2 tiles for half the killing hit's damage (round
  down, minimum 1), once per kill and never chaining further.
  The arc follows the normal damage funnel: shields absorb it
  first, arc kills count for XP/drops/records like any kill,
  and an arc that leaves the Rime Revenant at half HP shatters
  its gravefrost shell. Menu key 8 (or the arrow-key cursor)
  picks it; it has its own sprite silhouette, circlet, bolt
  emblem and storm spear, Storm Step / Tempest Cyclone ability
  names, per-class best records, and en/pt menu text. Saves are
  additive — runs started with the original four classes load
  unchanged.
### Changed

- Render performance pass (presentation-only; output verified
  pixel-identical to 0.39.0 on the benchmark scenes, full test
  suite unmodified): the parallax backdrop overlay is now baked
  once per (silhouettes, biome, palette, explored set) and
  re-blitted while the hero stands still instead of being
  rebuilt — polygons plus one clear-fill per explored tile —
  every frame; the wet-floor and weather layers reuse cleared
  scratch surfaces instead of allocating full-screen surfaces
  per frame; and the two HUD fonts still constructed per frame
  now come from the shared `cached_sys_font`. Measured with
  `tools/frame_time.py` on the same machine (300 frames/scene,
  mean of three runs, before → after): menu 54.2 → 42.9 ms,
  floor 47.8 → 29.6 ms, effects 68.2 → 39.4 ms mean frame time.

## [0.39.0] - 2026-12-30

### Added

- The Gloom Herald, a fourth boss in the fifth-level rotation
  (levels 25, 50, 75, …; final-boss floors interrupt the cycle
  without consuming a slot, so the rotation now runs Warden,
  Tyrant, Revenant, Herald). A hooded bell-ringer whose threat is
  positioning: every few turns it marks a few floor tiles around
  the hero — the hero's tile plus up to two neighbours — and the
  marked tiles erupt at the start of its next turn. One tile
  beside the hero is always left unmarked, and stunning the
  Herald or pushing it into a new phase cancels pending marks,
  like any telegraphed special. It is the tankiest cycle boss
  and carries no status on hit; the marks are the fight. New
  boss voice and arrival-roar cues, bestiary entry, and lore
  taunts (en/pt/es) included.
- Adrenaline Draught: a tradeoff consumable (use-item overlay,
  floor rotation from level 2, merchant stock from level 3 at
  40 gold). Drinking it applies the new **adrenaline** status
  for 5 turns — foes act only every other hero turn, the game's
  cadence speed lever in status form, with no defense cost while
  it lasts. When adrenaline expires it crashes into the new
  **fatigue** status: -2 defense (carried as the status's
  `defense_delta`) for 4 turns. Both statuses are ordinary
  statuses — they show in the HUD and status pips, refresh
  instead of stacking, and serialize in saves like every other
  status (the new `foes_half_pace`/`defense_delta` status fields
  and the skipped-phase parity are additive save fields).
### Changed

- Gamepad layout now mirrors the keyboard contract on the
  console-standard arrangement: X enters/cycles bow targeting
  (Tab's job — targeting stays explicit: A or RB confirms the
  shot, B cancels), Y waits a turn, LB opens the inventory,
  Back opens help, and Start opens the settings menu, the pad's
  pause. The health potion moved to the left-stick click.
  D-pad/stick movement, hold-to-repeat, and hot-plug behavior
  are unchanged, and the pad layout stays fixed (keyboard
  remapping in `keybindings.json` does not affect it).

## [0.38.0] - 2026-12-30

### Added

- Sealed Vault: from level 3, some non-boss floors seal a small
  optional chamber behind a gold-ringed door. Bumping the door
  breaks the seal (no key needed); inside, an elite guardian
  watches a chest holding gear one tier band ahead of the
  floor's, plus potions and arrows. The vault is a dead end by
  construction — the stairs are never inside and a run can
  ignore it completely. Placement is deterministic per seed
  (its own RNG stream), tuning lives in
  `data/sealed_vault.json`, and saves gain an additive
  `sealed_vault` field, so older saves keep loading.

### Changed

- Mouse/touch targeting is now explicit, mirroring the keyboard
  contract: clicking an enemy in bow range selects it as the bow
  target for free (like Tab) instead of firing immediately. A
  second click on the selected target — or the shoot key / Bow
  button — looses the arrow, and cancelling works exactly as
  with keyboard targeting. The click-to-intent mapping is a pure
  function in `core/touch.py` (`enemy_click_action`). Clicking
  the hero still waits a turn, click-to-move still routes only
  over explored floor, and clicks still cannot buy from the
  merchant or choose a relic — those stay keyboard/menu driven.
- Expedition victory now requires clearing depth 15 — defeating
  its boss and taking the stairs down — instead of merely
  reaching the floor. The win offer (finish the run as a victory,
  or bank the win and keep descending endless) appears at the
  stairs with the hero still on depth 15, is offered once per
  run, and never fires for a run already past depth 15, such as
  a save written before this change. Endless mode, generation,
  balance, scoring, and the records format are unchanged.

## [0.37.1] - 2026-12-25

### Fixed

- Seasonal minimap markers crashed the renderer (a polygon call
  with too many arguments) and unclaimed seasonal offerings drew
  nothing; both states now render correctly.
- `choose_relic` now returns True on the take path, as documented.

### Changed

- The whole tree now type-checks clean: mypy went from 414 errors
  to zero across two annotation-only phases, and CI's type check
  is blocking instead of advisory.

## [0.37.0] - 2026-12-25

### Added

- Dynamic music layers (ported from the dynamic-music branch):
  a danger-reactive pulse and per-biome arp layer play over the
  ambient bed, driven by a pure intensity model in
  `core/music.py` - calm in menus, rising with visible danger.
  Six new layer loops ship in `assets/music/`, regenerable with
  `tools/generate_music.py`.

### Fixed

- Help overlay no longer overflows the window at 125% and 150%
  UI scales: long panels now lay out in two columns at a readable
  font size instead of shrinking to the floor or spilling.

## [0.36.2] - 2026-12-25

### Fixed

- Removed the shebang lines from the seven `tools/` scripts so the
  published tree passes CI's EXE001 lint (web uploads cannot carry
  the executable bit; the tools are run with `python tools/...`).

## [0.36.1] - 2026-12-25

### Fixed

- Ruff cleanup across the tree: duplicate definitions and fields
  removed (including a shadowed chest renderer and a duplicated
  combat `behavior` field), unused imports dropped, import order
  normalized - no behavior changes.
- Minimap legend added to the help overlay, covering every marker
  shape the current renderer draws, with tests pinning the legend
  to the renderer's marker table.

## [0.36.0] - 2026-12-25

The backlog release: all eight integration batches
(presentation, audio, systems, content, modes, platform/UX,
localization, tooling/docs) merged from the project's
feature branches — 75 branches integrated in total. (An
unreleased 0.35.0 was prepared mid-integration; it is folded
into this release.) All state below is saved additively;
older saves load unchanged. Two branches were deferred
rather than merged: `feat/minimap-polish-2` (built on the
superseded pre-framed-panel minimap; its tests assert the
old renderer's pixels, so the legend lines need a manual
port) and `feat/dynamic-music` (a competing wholesale
reimplementation of the music system that would replace the
merged ambient-music APIs; it needs a dedicated decision,
not a batch merge).

### Added

- Presentation: critical-hit popups, pickups that fly to the
  HUD, richer screen effects, weather visuals, puddle
  ripples, more wall variety, HUD polish, boss intro cards,
  and new key art.
- Audio: an ambient music loop (F8 toggles) and enemy voice
  cues, including boss roars.
- Systems: two waves of achievements, talents, a relic
  slot, starting perks (meta progression), ascension tiers,
  per-run stats, and a local leaderboard (\\ on the menu).
- Content: enemy AI behaviors (pack, coward, keeper) and a
  second enemy wave (splitter, shield, summoner), boss
  mechanics plus a third boss, biome mechanics (moss, vents,
  ice, rifts), floor and mapgen variety, secret rooms, loot
  and item waves (haste, stone skin, wards, feasts, reveal
  scrolls), a poison antidote ([), crafting (K), a forge,
  merchants (]), campfires, god shrines, NPC errands, floor
  quests, and a five-beat main quest (J).
- The Null Sovereign: a final boss at depth 20 (and every
  20 after) with crown-champion elites from depth 16.
- Modes: arena mode (A on the menu), endless mode beside
  the classic expedition (E toggles), daily challenges (D),
  a speedrun timer with splits (Pause key), and run replays
  (`--replay FILE` verifies a recorded run headlessly).
- Hotseat co-op: two heroes share the floor and alternate
  turns (H on the menu; P2 on arrows/numpad).
- Seasonal events: date-based festivals with a once-per-
  floor offering (Home toggles).
- Wild magic: on depth 6+, reading a scroll can surge —
  the exact chance rides the HUD, so it is never a surprise.
- A fourth hero class, the Shadow (menu key 7), with a
  first-strike bonus that re-arms each floor and a class
  quest counted in first-strike kills.
- An aether sprite companion (End toggles): it follows the
  hero, zaps a visible enemy for 1 damage on a cooldown,
  and hints at explored healing potions. It cannot die or
  block a tile, and dismissing it restores the classic game.
- Platform and accessibility: a second accessibility wave
  (including restored styled boss telegraphs), gamepad
  support, touch controls, a settings screen (PageUp),
  text spacing (PageDown), UI scaling (Insert), and
  contextual one-time tutorial hints (Delete dismisses).
- Saves: multiple save slots (ScrollLock), save migration
  with rotating backups (.bak1-.bak3) and corrupt-save
  quarantine plus a `--check-save` CLI, and profile
  export/import ("cloud saves") with `--export-profile`,
  `--import-profile`, and `--verify-profile` CLIs (NumLock
  opens the sync overlay).
- Localization: full Portuguese and Spanish UI and lore
  (247 string keys per language at parity, plural rules
  included); the `language` action (CapsLock by default)
  cycles languages, and `--lang` accepts en, pt, and es.
- A player guide and a lifetime Codex (PrintScreen) that
  remembers every enemy and item ever seen, across runs.
- Modding: a `--data-dir` / `$AETHERFALL_DATA_DIR` data
  overlay with a `--validate-data` CLI for checking
  custom data files.
- Tooling and hardening: CI hardening, dev tools (a debug
  overlay gated behind `--dev-tools`), fuzz hardening
  (property tests that caught real load-path crashes),
  test hardening, and a performance pass (tile, minimap,
  and font caches; memoized data loading).
- Distribution: PyInstaller packaging (spec, launcher,
  INSTALL/RELEASING docs, bundle-aware resource roots),
  Steam prep (store-page drafts, press kit, screenshot
  checklist), a trailer capture tool, and a pygbag-based
  web-build feasibility staging tool (the desktop game
  loop stays synchronous; the web build runs an async
  wrapper).

### Fixed

- Loading a save no longer crashes on the first keypress:
  `Game.from_save_data` now initializes the level-up banner
  state and the wave-2 achievements state it previously
  missed.
- `--export-achievements` (and sibling export flags) now
  exit after writing instead of falling through into the
  game loop.
- Fuzz hardening found and fixed more load-path gaps:
  `Game.from_save_data` now also initializes the music and
  UI-scale state, and malformed save fields (such as an
  unhashable difficulty value) are rejected cleanly instead
  of raising.

## [0.34.0] - 2026-12-20

### Changed

- Clean 3-line HUD: the in-game HUD now shows only the
  floor/hero/HP line, an essentials line (arrows, potions,
  keys, ability readiness), and a short controls reminder,
  plus a contextual fourth line while aiming. Settings
  states (fullscreen, sound, palette, text size, and the
  other toggles) moved to the start menu's MORE OPTIONS
  group, equipped weapon/armor details moved to the
  inventory/items overlay, and the full controls list
  lives in F1 help — the same information, one home each,
  instead of seven lines of permanent HUD text.
- XP bar always visible: the minimap column now keeps the
  HP bar and the XP bar (with the level + rank label)
  fully on screen at both text sizes; in large-text mode
  the bars no longer clip off the bottom of the window.

### Added

- Leveling feedback: kills pop a "+N XP" floater over
  the hero (suppressed at effects intensity 0), and a
  level-up raises a LEVEL UP banner — RANK UP when the
  level also raises the hunter rank — naming the new
  level, rank, and exact stat gains, readable at a
  glance mid-fight. Presentation only; XP amounts,
  rules, seeds, and saves are unchanged.

## [0.33.0] - 2026-12-20

### Added

- Hero leveling (pure `core/leveling.py`): kills grant XP by
  enemy tier (10/25/60), elites pay double, and bosses pay
  150 XP — a pure function of the kill, so no new RNG stream
  is consumed. Level-ups grow the hero on a fixed schedule
  (+max HP, healed by the gain, with +attack/+defense on
  milestone levels), announced in the log with a level-up
  effect. The HUD shows the hero level and an XP progress
  bar with an "XP x/y" label beside the HP bar.
- Hunter ranks: the hero's level maps to a letter rank
  (E, D, C, B, A, S), shown next to the level in the HUD
  and on the death/run summary; rank-ups get their own
  log line.
- Boss chests: a slain boss leaves a chest on its tile
  (replacing the plain boss item drop) holding a guaranteed
  weapon or armor piece — tier scaled to depth — plus
  consumables and 6 arrows, derived deterministically
  from `Random(level_seed + 27)`. The chest has its own
  sprite in both renderers and all palettes, shows on the
  minimap once explored, and opening it uses the normal
  pickup interaction. XP, level, rank, and chest position/
  contents are additive save fields; older saves load at
  level 1 with 0 XP.

### Changed

- Start menu redesigned for clarity: it now reads
  top-to-bottom as STEP 1 — CHOOSE YOUR HERO, STEP 2 —
  CHOOSE DIFFICULTY, STEP 3 — PRESS ENTER TO START, with
  arrow-key navigation (Up/Down between rows, Left/Right to
  change, Enter to confirm) and a visible selection cursor.
  Each class and difficulty shows a one-line plain-English
  description where it is selected, a short HOW TO PLAY
  block (goal, movement, combat) sits on the menu itself,
  and secondary options (seed, daily, records, language,
  settings) are grouped under a visually secondary MORE
  OPTIONS area. All previous shortcut keys keep working;
  they are now shown as hints. Menu fit is verified at both
  text sizes.

## [0.32.0] - 2026-12-19

### Added

- Parallax depth (pure `core/parallax.py`, rendering in
  `parallax_render.py`): two layers of faint distant
  architecture silhouettes in the unexplored darkness beyond
  the walls, shifting a few pixels against the hero. Clipped
  to unexplored tiles so it never reveals layout or covers
  explored tiles; alpha follows effects intensity, static
  under reduced motion, absent in shapes/high-contrast.
- Bloom/glow pass (pure `core/bloom.py`, rendering in
  `bloom_render.py`): visible torches/grates, the hero's
  carried light, ready shrines, stairs, items, and
  magic/elite/boss enemies spill wide soft additive halos
  from cached radial sprites (no full-screen blur, capped
  sources, visible tiles only). Alpha is capped and scaled by
  effects intensity/brightness, reduced motion stills the
  pulse, shapes/high-contrast draw nothing, and the vignette
  feather is now a smoothstep curve.
- Per-class hero sprites (pure `core/class_sprites.py`,
  rendering in `sprites.py`): Wanderer/Warden/Pyromancer (and
  Shadow, defined ahead of its gameplay class) each get a
  distinct cloak tint and hem pattern, silhouette, headwear,
  emblem, off-hand prop, signature weapon, and class-styled
  equipped weapon tiers; the cloak ribbon uses the same class
  colors and shapes mode adds a shape-coded class badge.
  Presentation-only; unknown class keys fall back to Wanderer.

### Changed

- Balance pass 3: Pyromancer max HP 34 to 36, from balance-bot
  evidence (bots now use whirlwind, dash escapes, and ward
  shrines) documented in `docs/BALANCE.md`. Normal difficulty
  for the default class is unchanged.

## [0.31.0] - 2026-12-19

### Added

- Torch smoke wisps (pure `core/torch_smoke.py`, rendering in
  `torch_smoke_render.py`): visible wall torches trail soft,
  hash-phased smoke that rises, curls, and fades up the wall
  face, below torches/entities/telegraphs/markers. Alpha
  follows effects intensity (0 removes it), reduced motion
  stills the plume, and shapes/high-contrast skip it.
- Elite/boss aura rings (pure `core/elite_aura.py`, rendering
  in `elite_aura_render.py`): a subtle pulsing ground ring
  under each visible living elite (diamond, 4 vertex pips)
  and boss (double octagon, 8 pips) — tier by shape, not
  color alone. Reduced motion holds it steady and effects
  intensity 0 removes it.
- Loot rarity beams (pure `core/loot_beams.py`, rendering in
  `loot_beams_render.py`): visible floor loot raises a soft
  beam with a tier-shaped ground ring and rising sparkle
  motes; height/shape encode tier, not color alone.
  Intensity 0 leaves the classic item glow.
- Death-dissolve motes (pure `core/death_dissolve.py`,
  rendering in `death_dissolve_render.py`): slain enemies
  dissolve into drifting motes under the telegraphs.
- Floor-descent transition (pure `core/floor_transition.py`,
  rendering in `floor_transition_render.py`): taking the
  stairs plays a ~600ms iris transition with a depth/biome
  banner; reduced motion fades instead, effects intensity 0
  cuts instantly, and any keypress skips. Presentation-only:
  no gameplay RNG or save change.

## [0.30.0] - 2026-12-19

### Added

- Dynamic entity shadows (pure `core/entity_shadows.py`,
  rendering in `entity_shadows_render.py`): fighters cast soft
  shadows steered by the nearest visible torches/grates and the
  hero's torchlight; boss/elite shadows scale up and geometry
  never flickers. Intensity 0, lighting off, shapes, and
  high-contrast keep the classic fixed drop shadow.
- Footprint/scuff trails (pure `core/footprints.py`, rendering
  in `footprints_render.py`): visible steps leave fading boot,
  claw, and dash-scuff silhouettes in the biome's ground
  material, over tiles/decor but under vignette, entities, and
  telegraphs. Drawn only on currently visible tiles, so unseen
  movement never shows; reduced motion steps the fade and
  intensity 0 removes them.
- Wet-floor puddles and reflections (pure `core/wet_floor.py`,
  rendering in `wet_floor_render.py`): damp floor tiles pool
  into puddles/sheen by biome and depth, smearing hero, enemy,
  and torch light downward as broken specular streaks. Visible
  floor only, kept off markers; alpha follows effects
  intensity, reduced motion stills the shimmer, and
  shapes/high-contrast skip it. No RNG stream or save change.

## [0.29.0] - 2026-12-19

### Added

- Room decor dressing (pure `core/room_decor.py`, rendering in
  `room_decor_render.py`): hash-placed rugs, wall banners, and
  pooled floor patches dress explored rooms, drawn over tiles
  but under the vignette, entities, and telegraphs; skipped by
  the shapes fallback and high-contrast palette. Deterministic
  from position; no RNG stream or save change.
- Hero cloak cloth trail (pure `core/cloak.py`): a verlet
  ribbon lags movement glides, streams behind dashes, and
  sways gently at idle. Reduced motion dampens it to a static
  drape and effects intensity 0 removes it.
- Volumetric light shafts (pure `core/light_shafts.py`,
  rendering in `light_shafts_render.py`): visible wall torches
  and grates cast soft additive diagonal shafts with dust
  motes inside, clipped at unseen/solid tiles, alpha scaled by
  effects intensity, stilled by reduced motion, and absent in
  shapes/high-contrast modes.

## [0.28.0] - 2026-12-19

### Added

- Biome/depth floor and wall tile decals (pure
  `core/tile_texture.py`): cracks, moss, scorch, frost, and
  rune marks vary by biome and depth, drawn under entities and
  telegraphs at low contrast so readability never suffers.
  Deterministic from position; no RNG stream or save change.
- Movement glow trails and dash afterimages (pure
  `core/glow_trails.py`): gliding fighters leave lag-sampled
  ghosts (filled diamond for the hero, hollow tier rings for
  enemies); a noted dash streaks brighter elongated
  afterimages. Reduced motion / intensity 0 remove them;
  unseen steps never trail.
- Sprite animation pass 2 (pure `core/sprite_animation.py`):
  per-species walk gaits ride the glide, noted attacks sweep
  per-species arcs (or ranged streaks) with impact sparks, a
  boss's first sighting plays an intro (expanding ring, rays,
  name plate; steady under reduced motion), and death chunks
  take per-species shapes/motions. Arcs are noted at the real
  attack site, so trap/poison damage never swings a phantom
  weapon and unseen attackers are never revealed.
- Victory/death end-screen polish (pure `core/end_screen.py`):
  animated banner with emblem, framed run summary, and
  drifting embers across outcomes, palettes, and renderers.

## [0.27.0] - 2026-12-19

### Added

- Guided first-run tutorial floor (pure `core/tutorial.py`): a
  scripted safe room teaching move, attack, potion, and stairs;
  Esc skips (targeting cancel still wins), replayable from the
  menu, never saved into a real run.
- Hero abilities: dash (**O**, then a direction) leaps two tiles
  over the intermediate tile — telegraphed archer shots and armed
  dart traps miss a dashing hero that enemy phase, melee still
  lands — and whirlwind (**;**) hits every adjacent enemy. Both
  cost a turn on success, failed tries are free, cooldowns (5/8)
  show as HUD pips with class-flavored names; additive save field,
  old saves load with both ready.
- Elite affixes (data-driven in `data/elites.json`, own
  floor-seeded RNG stream so which enemies are elite is unchanged
  for a seed): Vampiric heals half the damage it deals, Thorned
  reflects 1 to melee attackers (bow is safe), Swift moves an
  extra tile (never an extra attack), Armored has +2 defense, and
  Explosive primes its corpse — hatched blast tiles, brackets, and
  countdown pips telegraph a 5-damage burst 2 player turns after
  death, friendly fire and chain priming included. Affixes are
  named in the enemy title, badged by distinct shape on the elite
  ring (never color alone), and explained in inspect; affixed
  elites keep only part of the plain elite bonus (HP x1.6, +1
  attack instead of x2.0/+2), so Normal is not harder overall.
  Older saves load as plain elites.

## [0.26.0] - 2026-12-19

### Added

- Boss health bar and intro banner (pure `core/boss_bar.py`,
  rendering in `boss_bar_render.py`): first sighting a boss
  raises a named banner; a segmented health bar with pips then
  tracks the fight until the boss falls. Shape/segment-first,
  readable in both palettes and the shapes fallback.
- Enemy spawn-in reveal animation (pure
  `core/spawn_animation.py`): newly revealed enemies rise in
  with scale/alpha and a glow ring instead of popping in;
  reduced motion makes it instant, rules/seeds unchanged.
- Lore and flavor text (pure `core/lore.py`): intro page,
  biome lines on descend, boss taunts, item flavor, and death
  epitaphs, with an English/pt-BR string table (`--lang`,
  persisted; **F7** lore page; `--lore`/`--no-lore`).
  Presentation only — never saved in the run.
- Accessibility pass (pure `core/accessibility.py`): animation
  speed 50/100/150% (**F10**, `--animation-speed`, persisted;
  input/turns never wait on it), plain-text log export
  (**F12**, `--log-export-path`) with symbols spelled out, and
  a remappable fullscreen action with F11 as fixed fallback.
- Balance simulation bots (`tools/balance_sim.py`): cautious
  and aggressive auto-play policies over the real rules for
  headless tuning runs; duel model unchanged.

## [0.25.0] - 2026-12-19

### Added

- Hero classes at run start (pure `core/hero_classes.py`):
  Wanderer (identical to the pre-class hero, so balance and
  default runs are unchanged), Warden (tougher and steadier,
  softer hits, fewer arrows), and Pyromancer (harder ember
  arrows, deeper pack, fragile), with per-class best-run
  records. Classes never change generation, scaling, or
  difficulty numbers — the same seed builds the same dungeon
  for every class.
- Depth events (pure `core/depth_events.py`): from level 2,
  some floors roll one modifier, never on boss floors —
  darkness (shorter sight), rich veins (bonus non-healing
  loot), haunted (earlier, likelier elites), or quiet (fewer
  enemies). Own floor-seeded RNG stream, so event-free floors
  generate exactly as before; announced in the log and HUD.
- Trap variety: dart, alarm (aggro), and teleport traps join
  spike/snare on deeper floors, data-driven in
  `data/traps.json` with level gating.
- Animated title backdrop: a dim dungeon silhouette with
  flickering wall torches and drifting fog behind the menu
  panel (pure `core/title_backdrop.py`, hash-placed, contrast
  guard pinned in tests; shapes fallback draws it flat,
  reduced motion stills it).
- Damage-direction chevron: a hit from the side flashes a
  shape-first double chevron at the board edge pointing
  toward the attacker (pure `core/damage_direction.py`);
  effects intensity scales it but never hides it, reduced
  motion makes it steady and short.
- Enemy death dissolve: defeated enemies break into
  deterministic blocks with drifting chunks instead of a
  fading ghost (pure `core/death_dissolve.py`).

### Changed

- Save format stays version 1 and additive (`hero_class` and
  `floor_event` fields; older saves load as Wanderer with no
  event). Normal/Hard balance numbers are unchanged.
  README screenshot regenerated.

## [0.24.0] - 2026-12-19

### Added

- Smoother movement: tile glides ease in and out over ~120ms,
  double-steps glide as one motion, blinks/teleports snap, and
  visual anchors keep shadows/telegraphs attached mid-glide.
  Presentation only (pure `core/glide.py`); F3 reduced motion
  stays instant and logical tiles/rules/saves are untouched.
- Framed minimap: biome-tinted border panel with the biome named
  in its label and shape-first markers (hero diamond with a
  gentle pulse, stairs chevron, door square, shrine triangles,
  boss hollow star), explored tiles only; math in
  `core/minimap.py`.
- Room variety: solid pillars as cover in larger rooms (kept
  only when nothing reachable becomes unreachable), an open 2x2
  vault alcove holding one bonus item, and walkable biome decor
  (rubble, puddles, ember cracks, ice, crystals) named in the
  help overlay so it is never mistaken for a hazard. Placement
  uses its own RNG streams after all spawns, so existing seeds'
  layouts and spawns are unchanged. Pure `core/room_features.py`.
- Second boss: the **Pyre Tyrant** alternates with the Aether
  Warden on boss floors (data-driven `boss_cycle` order) —
  slower, harder-hitting, better armored, stun on hit instead
  of poison, ranged attack, sealing the stairs until defeated,
  with its own sprite and colorblind-palette color.
- Sound cues: procedural shrine, boss-seal, and low-HP warning
  sounds with volume scaling (`tools/generate_sfx.py`).
- Bestiary: `docs/ENEMIES.md` lists every enemy's base stats
  with field notes, kept in sync with `data/enemies.json` by
  `tests/test_bestiary.py` (#48).
- `tools/frame_time.py`: headless frame-time benchmark for
  menu/floor/effects scenes, plus pixel-identical render caches
  for color math and alpha surfaces.

### Fixed

- Corrupt saves fail gracefully instead of crashing (#49):
  unhashable difficulty, binary/non-UTF-8 files, deeply nested
  JSON, and boolean/float version values now raise the readable
  save error; sanity caps bound file size, grid, and entity
  lists; a failed load never modifies the save file.

### Changed

- Save format stays version 1 and additive: 0.23.0 saves load
  exactly as before. Balance, difficulty scaling, and existing
  seeds' layouts/spawns are unchanged (the Tyrant only joins
  boss-floor alternation). README screenshot regenerated.

## [0.23.0] - 2026-12-19

### Added

- Hit-stop and effects intensity: impactful hits freeze animation
  timers briefly (40-70ms, event loop never blocked) with scaled
  hit flash and board shake. **F4** cycles effects intensity
  100/50/0% (remappable `effects_intensity`, `--effects-intensity`,
  persisted); F3 reduced motion overrides to an effective 0.
  Math in pure `core/effects.py`.
- Brightness setting: **F6** cycles dim/normal/bright/vivid
  (remappable `brightness`, `--brightness`, persisted), scaling
  torch falloff and vignette with a hard ambient floor so visible
  threats stay readable at every level. Pure `core/brightness.py`.
- Richer sprites: palette-derived shading, glints, and per-type
  detail for fighters/items/tiles, distinct in the default and
  colorblind palettes; shapes fallback unchanged.
- Title-menu and death-screen polish: title glow, drifting
  particles, selection row panels, wrapped settings lines, and
  an overlay header rule (pure layout in `core/menu.py`,
  rendering in `menu_render.py`).
- Low-health vignette (pulsing red edge at low HP, steady under
  reduced motion) and pickup sparkle; pure `core/low_health.py`.
- Status duration pips in the HUD and enemy intent labels
  (aiming/hunting/fleeing) in the inspect overlay, carried by
  shape and words, not color alone; pure `core/status_display.py`.

### Changed

- Presentation/settings only: gameplay, balance, turn order,
  field of view, pathfinding, seeds, spawns, and the save format
  are unchanged from 0.22.0, and 0.22.0 saves load exactly as
  before (new settings live in the settings file, never the run).
  README screenshot regenerated. The claimable good first issues
  were left untouched for newcomers; no outside contributor work
  was merged in this release.

## [0.22.0] - 2026-12-19

### Added

- Telegraph clarity, presentation only: telegraphed ranged shots
  now draw above torch lighting, glow, and biome tints as a dashed
  marching trajectory with a dark underlay, corner brackets on the
  aiming enemy and on the hero, a hatched danger zone on the
  hero's tile, a backed `!` marker, and countdown pips showing the
  turns until the shot fires. Shape and pattern carry the meaning
  (palette aim color is secondary), so the marker reads identically
  in the sprites and shapes renderers and in the default and
  colorblind palettes; the pulse is 1Hz (under the 2Hz
  accessibility ceiling) and F3 reduced motion makes it steady.
  Geometry lives in pure `core/telegraph.py` with rendering in
  `telegraph.py`.
- Per-biome ambient atmosphere, presentation only: each depth
  biome gets its own drifting particles — dust in the Stone Crypt
  (unchanged from 0.21.0), spores in the Mossy Depths, rising
  embers in the Ember Halls, sifting snow in the Frost Vault,
  swirling aether motes in the Aether Deep — plus a subtle
  full-board color grade per biome (neutral in the Stone Crypt),
  alpha-capped so enemies, traps, and markers stay plainly
  readable. Particles draw below entities/telegraphs, only on
  visible tiles with torch lighting on, and still under F3
  reduced motion. Math lives in pure `core/ambient.py` with
  rendering in `ambient_render.py`. README screenshot regenerated.

### Changed

- Presentation only: gameplay, balance, turn order, field of view,
  pathfinding, seed generation, spawns, and the save format are
  unchanged from 0.21.0, and 0.21.0 saves load exactly as before
  (telegraph/ambient state is never saved and no gameplay RNG is
  consumed). The claimable good first issues were left untouched
  for newcomers; no outside contributor work was merged in this
  release.

## [0.21.0] - 2026-12-19

### Added

- Ambient depth, presentation only: floor tiles now darken toward
  neighbouring walls (ambient occlusion — quadratic gradient
  strips on the wall side, deeper in corners where two walls
  meet, math in pure `core/visuals.ao_edges`/`ao_strip_alpha`), so
  rooms read as carved space under the extruded walls. Occlusion
  is computed from explored tiles only, so shading can never
  reveal an unseen wall, and alpha is capped under half black so
  wall-adjacent traps, doors, and items stay plainly readable in
  both palettes, visible or dimmed memory. Faint dust motes drift
  in the hero's torchlight (`core/visuals.dust_motes`, a pure
  golden-angle scatter with no RNG stream, alpha fading at the
  edge of the light), drawn only on visible tiles and only while
  torch lighting is on; F3 reduced motion stills them in place
  and the shapes fallback stays flat. README screenshot
  regenerated.

### Changed

- Presentation only: gameplay, balance, turn order, field of view,
  pathfinding, seed generation, spawns, and the save format are
  unchanged from 0.20.0, and 0.20.0 saves load exactly as before
  (occlusion/mote state is never saved). The claimable good first
  issues (#43–#49) were left untouched for newcomers; no outside
  contributor work was merged in this release.

## [0.20.0] - 2026-12-19

### Added

- Stone & glow, presentation only: floors and walls now have
  deterministic per-tile texture variants (pure coordinate hash in
  `core/visuals.tile_variant`, no RNG stream) — floor cracks,
  pebbles, and flagstone seams, chipped/cracked wall tops, and a
  darker brick on each wall front face — all shaded from the tile
  color, so depth-biome tints, torch lighting/flicker, wall-torch
  pools, and dimmed explored memory apply automatically and the
  colorblind palette is untouched. Visible items, stairs, and
  ready shrines sit in a soft pulsing glow (`glow_pulse`, phase-
  shifted per tile, steady under F3 reduced motion, sprites only,
  never drawn from memory so unseen layout is never revealed; a
  spent shrine stops glowing). Stair treads gained dark risers.
  Difficulty-menu, overlay, and death panels are beveled with
  corner rivets in the sprites renderer (shapes keeps flat
  panels), the HUD gained a stone lip where board meets HUD, and
  an HP bar under the minimap sits beside the numeric `HP n/max`
  text — fill fraction and quarter ticks read by position, band
  colors come through the palette, and health is never color
  alone in either text size. README screenshot regenerated.

### Changed

- Presentation only: gameplay, balance, turn order, field of view,
  pathfinding, seed generation, spawns, and the save format are
  unchanged from 0.19.0, and 0.19.0 saves load exactly as before
  (texture/glow state is never saved). The claimable good first
  issues (#43–#49) were left untouched for newcomers; no outside
  contributor work was merged in this release.

## [0.19.0] - 2026-12-19

### Added

- Movement/combat juice, presentation only: hero and enemies now
  slide between tiles over ~120ms (ease-out, render-only pixel
  offsets from the previous tile; a new step mid-slide retargets
  from the current visual position, so input is never delayed or
  queued, and teleports — blink scrolls, descending, loading —
  plus unseen moves still appear instantly on their tile and never
  reveal out-of-sight action). Attackers lunge and struck fighters
  recoil and flash (bright wash plus a pale ring with a dark edge,
  in both renderers and both palettes, never color alone) with
  floating `-N` damage / `+N` healing numbers that rise and fade,
  are capped at eight concurrent, carry a dark outline, and use a
  larger font in large-text mode. Hero damage — and only hero
  damage — briefly shakes the board by a few decaying pixels
  (180ms, capped at 3px, deterministic); the HUD, log, and minimap
  never move. The pure, headless `core/motion.py` holds the easing,
  slide, shake, and floater math (no RNG, so frames are
  reproducible); `VisualEffects` tracks slides/shake alongside the
  existing effects and resets them per floor/load.
- Accessibility: F3 reduced motion disables slides, lunge/recoil,
  shake, and rising text — floating numbers appear statically and
  fade, and the hit flash remains. The shapes fallback keeps flat
  tiles and no lighting/biome tint but now shares the same
  slide/lunge/flash/floating numbers as sprites; the colorblind
  palette is unchanged. The resting frame is unchanged, so the
  README screenshot needed no regeneration.

### Changed

- Presentation only: gameplay, balance, turn order, field of view,
  pathfinding, seed generation, spawns, and the save format are
  unchanged from 0.18.0, and 0.18.0 saves load exactly as before
  (animation state is never saved). The claimable good first
  issues (#43–#49) were left untouched for newcomers; no outside
  contributor work was merged in this release.

## [0.18.0] - 2026-12-19

### Added

- Depth biomes: the dungeon now changes place every two floors —
  Stone Crypt (levels 1–2), Mossy Depths (3–4), Ember Halls (5–6),
  Frost Vault (7–8), Aether Deep (9–10), then cycling deeper. The
  pure, headless `core/biomes.py` table carries each biome's name,
  log tagline, mild floor/wall tile tints, and a floor-speckle
  accent (moss green, ember orange, frost blue, aether violet).
  `sprites.draw_tile` applies the tint in the sprites renderer
  only — explored memory is tinted dimmed, unseen tiles stay black,
  and fighter/item/trap/shrine/door/marker colors are never
  tinted, so both palettes keep their tested distinctness and wall
  tiles stay plainly brighter than floor tiles in every biome
  (asserted in `tests/test_biomes.py`). The Stone Crypt is the
  original look pixel for pixel, so the README screenshot is
  unchanged, and the shapes fallback stays flat and untinted.
- The biome is named in text, never color alone: the opening log
  ("You descend into Aetherfall — the Stone Crypt. …"), every
  descend log line ("You descend to level 3 — the Mossy Depths.
  Moss creeps over every stone."), and the help overlay's goal
  line shows the current biome.

### Changed

- Presentation only: gameplay, balance, field of view, seed
  generation, spawns, and the save format are unchanged from
  0.17.0. The biome derives from depth alone (no save field), so
  0.17.0 saves load exactly as before with the right theme for
  their floor, and every seed generates the identical dungeon.
  The claimable good first issues (#43–#49) were left untouched
  for newcomers; no outside contributor work was merged in this
  release.

## [0.17.0] - 2026-12-19

### Added

- Contributor front door: this release is about making the project
  inviting and easy to join, with no gameplay, balance, or save
  changes. The README now opens with a real screenshot
  (`docs/images/aetherfall.png` — seed 35 on Normal, the hero walked
  23 moves toward the stairs through the normal move rules, so field
  of view and explored memory are honest in-play state) and a "New
  here? Start contributing" section pointing at the good first
  issues, the comment-to-claim policy (reserved for the claimer for
  7 days), and data-only first pull requests.
- `tools/render_screenshot.py`: headless, deterministic screenshot
  renderer (dummy SDL drivers set before pygame import, fixed
  animation clock, `--seed`/`--steps`/`--now-ms`/`--output`) that
  walks the hero toward the stairs through the real `player_move`
  rules and renders one native-size frame via `main.draw`, so the
  README image can be regenerated whenever the look changes.
- `CODE_OF_CONDUCT.md` (original text in the spirit of the
  Contributor Covenant; enforcement through GitHub), a pull request
  template (what/why, linked issue, tests run, screenshots for visual
  changes, headless-core and data-file checklist, claim-reservation
  note), an issue-template config linking the contributing guide and
  good first issues, and claim guidance in the bug/feature templates.
- `CONTRIBUTING.md` now walks through a first pull request end to end
  (pick and claim an issue, fork, branch, run the game/tests/ruff and
  the headless smoke, open the PR, and what review and credit to
  expect), documents screenshot regeneration, and links the code of
  conduct. `tests/test_community_docs.py` guards the front-door
  files, their cross-links, the screenshot PNG, and version
  agreement across `pyproject.toml`, the package, the README, and
  this changelog.

### Changed

- Documentation and tooling only: gameplay, field of view, explored
  memory, balance, seed generation, and the save format are
  unchanged from 0.16.0, so 0.16.0 saves load exactly as before and
  every seed generates the identical dungeon. No outside contributor
  work was merged in this release; the claimable good first issues
  remain open for newcomers.

## [0.16.0] - 2026-12-19

### Added

- Particle bursts (#40): small original code-drawn sparks in the
  sprites renderer when an enemy (or the hero) dies, a shrine is
  used, and the hero descends to a new floor — observed by the
  pure `core/visuals.VisualEffects` tracker (shrine spent-flips
  while visible; the descend burst is queued across the floor
  reset). Bursts are rendering-only, never delay or block input,
  draw under telegraphs/markers/floating numbers, stay silent for
  unseen deaths/shrine use, and are disabled by reduced motion
  (**F3**); the shapes fallback stays static.
- Living torch light (#41): the hero's torch falloff now flickers
  subtly — a deterministic pure function of time
  (`core/visuals.torch_flicker`, ±3% beside the hero, weighted to
  exactly the steady value at the view edge, so edge tiles, doors,
  traps, and shrines are never dimmer than 0.15.0) — and tiles
  near the hero take a slight warm tint that eases to zero at the
  edge, verified to keep the colorblind palette mutually distinct.
  Explored-but-unseen tiles are never brightened or warmed.
  **F2** turns lighting and flicker off together; **F3** reduced
  motion stills the flicker while keeping steady lighting.
- Decorative wall torches (#42): deterministic torches/braziers
  hang on some wall front faces (at most 10 per floor, spaced
  apart), placed from their own seed stream
  (`core/visuals.wall_torch_positions`) so a seed's layout, spawns,
  items, traps, doors, shrines, and elites never shift. Each
  visible torch casts a small flickering light pool; torches draw
  only on explored tiles (dimmed ember from memory, pool only
  while visible) so unseen layout is never revealed. Decoration
  only — no gameplay, FOV, or save changes; the shapes fallback
  shows a readable `*` glyph, reduced motion stills the flames,
  and the colorblind palette and large text are unaffected.

### Changed

- Rendering only: gameplay, field of view, explored memory,
  minimap, HUD layout, balance, seed generation, and the save
  format are unchanged from 0.15.0, so 0.15.0 saves load exactly
  as before and every seed generates the identical dungeon.

## [0.15.0] - 2026-12-19

### Added

- Pseudo-3D depth phase 1 (#37): in the sprites renderer, walls
  are extruded inside their 24px tile — a lit top face, a brick
  front face with a shaded right side where a known floor tile
  lies below, and a plain top surface where a wall is buried in
  wall mass (so thick walls do not stripe and unseen layout is
  never revealed) — floors are beveled with a faint deterministic
  checker, and fighters, items, and shrines cast soft drop
  shadows offset down-right from one upper-left light. Entities
  (shrines, items, enemies, hero) draw depth-sorted back-to-front.
  Explored memory tiles keep the same extrusion, dimmed. The
  shapes fallback stays flat; compare before/after with
  `AETHERFALL_RENDERER=shapes`.
- Torch lighting phase 2 (#38): a radial falloff centred on the
  hero (pure `core/visuals.torch_brightness`: 1.25 beside the
  hero easing to 0.68 at the view edge, never darker) plus a
  subtle radial vignette, drawn over tiles but under entities,
  telegraphs, status/target/boss markers, and the HUD, so every
  marker stays at full strength. Explored-but-unseen tiles are
  never brightened. Press **F2** on the menu or in game
  (remappable `lighting` action) or launch with `--lighting` /
  `--no-lighting`; the choice persists in
  `~/.aetherfall/settings.json` (on by default, including for
  pre-0.15.0 settings files) alongside the other preferences.
- Sprite animation phase 3 (#39): a gentle 1px idle bob (out of
  phase per fighter), an attacker lunge and victim recoil with a
  hit flash and floating `-N` / `+N` damage/heal numbers, and a
  brief fading, rising ghost where a fighter falls — observed
  frame-to-frame by the pure, headless `core/visuals.VisualEffects`
  tracker. Animation never delays or blocks input, never hides
  telegraphs/status markers, and unseen HP changes/deaths stay
  silent. Press **F3** on the menu or in game (remappable
  `reduced_motion` action) or launch with `--reduced-motion` /
  `--no-reduced-motion` to still bobbing, lunges, and rising
  text/ghosts; the choice persists like lighting (off by
  default). The shapes fallback stays static.

### Changed

- Rendering only: gameplay, field of view, explored memory,
  minimap, HUD layout, balance, and seed generation are unchanged
  from 0.14.0, and the save format is untouched (lighting and
  reduced motion are front-end preferences, not run state), so
  0.14.0 saves load exactly as before. Note: **F2**/**F3** were
  previously unbound, so a keybindings file that remapped another
  action onto F2 or F3 now reports a duplicate and keeps that
  action's default, like any duplicate.

## [0.14.0] - 2026-12-19

### Added

- Daily-run seed (#34): press **D** on the difficulty menu or launch
  with `--daily` (which overrides `--seed`) to play today's shared
  seed — the current date as `YYYYMMDD` (2026-12-19 → `20261219`),
  derived by the pure, date-injectable `core/seeds.daily_seed`, so
  everyone gets the same dungeon that day and a daily run can be
  reproduced later by entering its seed. The menu, opening log, and
  HUD name it `Daily seed: YYYYMMDD`; entering a seed manually (even
  the same digits) or restarting randomly clears the daily flag.
  D is move-right in game, but fixed menu keys take precedence on
  the menu, so there is no conflict. The death share line and
  past-runs history record the seed field-for-field like any run.
- Smoke bomb (#35): a data-driven consumable (`data/items.json`,
  kind `smoke`, `smoke_turns: 3`; rules in `core/smoke.py`),
  guaranteed from level 2 and part of the boss reward. Press **V**
  (remappable `smoke` action) to set one off: it costs the bomb and
  a turn, cancels every living enemy's held aim/telegraph at once
  (boss included), and ranged enemies cannot acquire aim for the
  next 3 enemy phases counting the one right after use — the
  counter decrements at the end of each enemy phase, so the HUD
  shows 2 remaining on the next hero turn, then 1, and aim returns
  after expiry. Smoked ranged enemies close in instead; melee is
  never blocked. Using another bomb refreshes the smoke rather
  than stacking it; with no bombs nothing is spent; while
  stunned/frozen the attempt is the lost action and the bomb is
  kept. The HUD names the count and remaining smoke turns,
  inventory/inspect explain the suppression, grey puffs ring the
  hero while it lasts, and the item draws as a canister under a
  cloud (`~` shapes glyph, mid-grey colorblind color). Note: V was
  previously unbound, so a keybindings file that remapped another
  action onto V now reports a duplicate and keeps that action's
  default, like any duplicate.
- Fullscreen toggle (#36): press **F11** anywhere — difficulty
  menu, seed entry, an open overlay, or in game — or launch with
  `--fullscreen` / `--windowed` (`--no-fullscreen` also works), to
  switch between windowed and fullscreen without restarting the
  run. It is a free action that never spends a turn or wastes a
  stunned/frozen recovery. The display uses `pygame.SCALED`, so
  the logical size never changes and the HUD, overlays, and minimap
  render identically in both modes, including large text. The
  choice persists in `~/.aetherfall/settings.json` alongside the
  palette, large-text, and mute settings (each preserves the
  others; missing/corrupt settings mean windowed), the menu and
  HUD always name the state, and load/restart keep it.

### Changed

- Save format remains version 1 with additive optional fields
  (`daily`, `smoke_turns`, and the floor item's `smoke_turns`), so
  0.13.0 saves still load — as non-daily runs with no active smoke.
  Fullscreen is a front-end preference and is not saved. Seed
  impact: the smoke bomb joins the guaranteed item plan appended
  after the brass key, so a seed's layout, enemies, and every
  earlier guaranteed item keep their tiles; only the smoke bomb's
  own tile is new, and traps/shrines placed afterwards avoid it,
  so their tiles may shift versus 0.13.0. Daily runs generate
  exactly like the same seed entered manually. Balance numbers are
  unchanged from 0.13.0.
- The normal-text HUD controls line is more compact (no move/wait
  labels, heal's first key, "down", combined save/load) and the
  weapon summary moved to the first HUD line, so every HUD line —
  now including the smoke count and fullscreen state — fits beside
  the minimap instead of running under it. The help overlay still
  spells every binding out in full.

## [0.13.0] - 2026-12-19

### Added

- Venom viper enemy (#31): a tier-2 melee poison striker defined in
  `data/enemies.json` (11 HP, 5 attack, 0 defense, speed 14,
  `status_on_hit: "poison"`). Unlike the slow slime it is fast, and
  unlike the ember imp it has no ranged attack — it must close to
  melee, where it dies in two hero hits, so kiting it or curing its
  poison with a health potion is the counterplay. It spawns through
  the existing tier pool (and can spawn elite from level 3 like any
  enemy) with its own code-drawn coiled-snake sprite, a `V` shapes
  glyph, and a distinct colorblind-palette lime. Note: joining the
  tier pool alters enemy composition for existing seeds — the same
  seed + difficulty reproduces the 0.13.0 floor exactly, but not
  the 0.12.0 one. Ten enemy types total.
- Ward shrine interactable (#32): a second shrine kind in
  `data/shrines.json` (`effect: "ward"`, `ward_turns: 3`,
  `min_level: 2`, `chance: 0.35`, `§` glyph), with rules in
  `core/shrines.py`. From level 2, about 35% of floors hold one,
  placed after the healing shrine on its own RNG stream (level
  seed + 7) under the same exclusions — never the stairs, hero
  spawn, locked-door tile or alcove, a trap, an enemy (boss
  included), an item, the healing shrine, or (on boss floors) the
  boss room — so a seed's layout, spawns, items, traps, doors,
  elites, and healing shrine never shift; only the ward shrine is
  new. Stepping onto it clears poison, stun, and frozen (never
  regeneration) and steadies you against stun/freeze for 3 turns,
  once; the move is the turn, so enemies still act. With nothing
  to clear while already steadied it spends nothing and stays
  ready, mirroring the full-HP healing-shrine rule; a spent ward
  shrine is ordinary walkable floor, waiting on it does not use
  it, enemies path over it without using it, and blink scrolls
  never land on it. It draws as a code-drawn shield sprite (spent:
  dimmed) plus the `§` glyph in both renderers, a distinct
  colorblind-palette color, an inverted-triangle minimap marker
  once explored (ready vs spent), and a `WARD § READY` / `SPENT`
  HUD line once explored, distinct from the healing shrine's
  `SHRINE & …` line; the help overlay explains both kinds.
- Copy-friendly death summary line (#33): on death, one line —
  `Aetherfall 0.13.0 | Normal | seed 1234 | depth 4 | 9 kills |
  37 turns | fallen` — is the last log line, the HUD effects line
  (alone, so it fits large text beside the minimap), and the
  middle line of a centered death banner. Its fields match the
  past-runs history entry exactly (difficulty, seed, depth, kills,
  turns, outcome) plus the game version, so a finished run can be
  pasted anywhere and reproduced from the seed + difficulty. The
  formatter is pure data in `core/records.py`
  (`run_summary_line`); singular kill/turn counts read correctly.

### Changed

- **Balance pass: Normal and Hard raised, Story unchanged.** A
  first real playtest (2026-12-19, seed 1234) found classic Normal
  "super easy" — the hero finished levels 1–2 at level 1–2 with
  12/40 HP — because it had no flat enemy bonus on level 1, no
  extra spawns until level 3, and generous descend healing, so
  the early game barely bit. Normal therefore gains flat enemy
  bonuses from level 1 (early pressure, not only deep scaling),
  and Hard moves up further to preserve the gap. Story keeps its
  classic numbers exactly and stays the accessible on-ramp.
  Healing-potion availability is unchanged on every difficulty
  (Story 3, Normal 2, Hard 1), and the rules of combat, statuses,
  armor, targeting, and the boss ward are identical everywhere —
  only the scaling table in `core/difficulty.py` moved. The
  difficulty menu now marks Normal "(recommended)" instead of
  "(classic balance)", and its description reads "The intended
  challenge; early floors bite."

  | Knob | Story (unchanged) | Normal before → after | Hard before → after |
  | --- | --- | --- | --- |
  | Enemy HP base bonus (from level 1) | +0 | +0 → **+2** | +0 → **+4** |
  | Enemy attack base bonus (from level 1) | +0 | +0 → **+1** | +0 → **+2** |
  | Enemy HP per level beyond 1 | +2 | +3 → **+4** | +4 → **+5** |
  | Enemy attack growth per level beyond 1 | 1/3 | 1/2 → **2/3** | 2/3 → **1/1** |
  | Extra spawns from level | 5 | 3 → **2** | 2 → **1** |
  | Descend healing | 8 HP | 5 → **3 HP** | 3 → **2 HP** |
  | Boss HP per floor beyond the first | +5 | +8 → **+10** | +12 → **+14** |
  | Boss attack base bonus | +0 | +0 → **+1** | +1 → **+2** |
  | Guaranteed healing potions | 3 | 2 (unchanged) | 1 (unchanged) |

  Validated with the new deterministic simulation harness
  `tools/balance_sim.py` (asserted in `tests/test_balance.py`):
  it generates the real floor composition for 40 seeds at depths
  1/2/3/5 under each difficulty table (including classic
  pre-0.13.0 Normal as the "before" baseline) and runs a scripted
  greedy hero through sequential duels, recording mean gross
  damage taken with no healing — a comparison metric, not a
  prediction of a human run. New Normal's mean gross damage is
  16.3 at depth 1 vs classic Normal's 11.2, and 34.5 at depth 2
  vs classic's 20.6 (the extra spawns arriving a level earlier
  are most of the depth-2 jump), and simulated damage orders
  Story < Normal < Hard at every depth measured. Re-run it with
  `.venv/bin/python tools/balance_sim.py --seeds 40`.
- Save format remains version 1 with additive optional fields
  (shrine `effect`/`ward_turns`), so 0.12.0 saves still load —
  their shrines load as healing shrines. The saved `difficulty`
  key is unchanged: a 0.12.0 Normal/Hard save loads into the new
  balance for newly generated floors and newly scaled enemies,
  while already-spawned enemies keep the stats they were saved
  with. Venom vipers and the death share line need no new save
  fields (the line is derived from run state).

## [0.12.0] - 2026-12-19

### Added

- Mute toggle (#28): press **M** on the difficulty menu (fixed) or
  in game (remappable `mute` action), or launch with `--mute` /
  `--no-mute`, to silence the procedural sound effects. It is a
  free action that never spends a turn or wastes a stunned/frozen
  recovery, the menu and HUD always name the sound state, and the
  choice persists as `muted` in `~/.aetherfall/settings.json`
  alongside the palette and large-text settings — each setting
  preserves the others, and a missing/corrupt settings file means
  sound on. Playback is gated both in `SoundBank` and in
  `Game._play`, so a bank attached after toggling (load/restart)
  cannot leak sound while muted.
- Enemy inspection / look mode (#29): press **L** (remappable
  `inspect` action; fixed L on the difficulty menu, including
  during seed entry) for a free-action overlay, in the
  inventory/help panel style, naming one visible enemy — HP,
  attack/defense, speed, distance, tier, ranged profile,
  status-on-hit, elite/boss state, aiming, and active statuses
  (including steadied immunity). Live stats include
  difficulty/elite scaling; tier and status details come from
  `data/enemies.json`/`data/status_effects.json`
  (`Game.inspect_lines`, testable data like `inventory_lines`).
  Pressing L again cycles through visible enemies (aiming first,
  then nearest, deterministic tie-breakers) instead of closing;
  Esc or the cancel key closes, other overlay keys switch, and
  every other key waits. Only living enemies inside the field of
  view are ever named — explored-but-unseen and unexplored
  enemies are never revealed — and a ring plus `INSPECT` label
  marks the shown enemy. It fits the window in large-text mode
  (high-contrast panel, font-metric tested) and never spends a
  turn or wastes a stunned/frozen recovery.
- Past-runs history (#30): every finished run (difficulty, depth,
  kills, turns, seed, ISO date, outcome) is appended exactly once
  on death to `~/.aetherfall/history.json` (or
  `$AETHERFALL_HISTORY`), beside the best-run records, capped at
  the last 20 runs, newest first, and written atomically (temp
  file, then replace) so a crash cannot corrupt it
  (`core/records.py`, headless like best-run records; loading
  never raises and invalid entries are skipped). Press **P**
  (remappable `records` action; fixed P on the menu) for a
  free-action records overlay showing the best run per difficulty
  and the ten newest history entries. A corrupt/missing history
  never breaks the menu or run start, and best-run records are
  unchanged.

### Changed

- New default keys **M** (mute), **L** (inspect), and **P**
  (records); existing keybinding configs that used M, L, or P for
  another action will now report that duplicate and keep the
  default for that action, as with any duplicate.
- Save format remains version 1 with no new fields: mute is a
  front-end preference (kept across load/restart, not saved),
  overlays and the inspected enemy are transient UI, and the
  past-runs history lives in its own file, so 0.11.0 saves load
  unchanged and a loaded dead run never re-records its history.

## [0.11.0] - 2026-12-19

### Added

- Frost wraith enemy (#25): a tier-3 ranged freezer defined in
  `data/enemies.json` (`status_on_hit: "frozen"`, range 5, modest
  ranged attack 5, 18 HP), spawning through the existing tier pool
  deterministically per seed and able to spawn elite from level 3
  like any enemy. Its shots are telegraphed (aim for a turn first,
  like archers), so breaking line of sight, closing to melee, or
  shooting first is the counterplay; melee hits freeze too. The
  hero frozen flow works end to end: the HUD names the remaining
  turns, any damage shatters the ice, and recovering or breaking
  free grants one turn of immunity, so a wraith cannot
  freeze-lock the hero (its next shot shakes off). It has its own
  code-drawn sprite (tattered cloak, ice-shard crown, snowflake
  orb), an `F` shapes glyph, and a distinct colorblind-palette
  color. Adding it to the tier pool changes enemy composition for
  existing seeds: the same seed + difficulty reproduces the
  0.11.0 floor exactly, but not the 0.10.0 one.
- Inventory/item inspection overlay (#26): press **I** (remappable
  `inventory` action) for a free-action overlay listing carried
  items with counts and what each does — heal amount, status
  inflicted/cured, key/blink/bomb rules — built from
  `data/items.json`/`data/status_effects.json` fields and the
  active keybindings (`Game.inventory_lines`, testable data like
  `hud_lines`), plus equipped armor/weapon and active statuses
  (including steadied immunity). It works on the difficulty menu
  and in game, fits the window with large text on (high-contrast
  panel, font-metric tested with a full inventory), never spends
  a turn or wastes a stunned/frozen recovery, and closes with Esc
  or the same key; other keys wait while it is open, so menu keys
  still cannot soft-lock run start.
- Controls/help overlay: press **F1** (remappable `help` action;
  **H** stays heal's classic alternate, so help could not take H
  without breaking existing controls) for the active keybindings
  (remaps respected) and the core rules — goal, boss stair seal,
  locked doors, traps, statuses and anti-lock immunity, ranged
  telegraphs, elites. Free action on the difficulty menu (fixed
  F1/I there, including during seed entry) and in game, sharing
  the inventory overlay's panel rendering; Esc or F1 closes, and
  pressing the other overlay key switches.
- Healing shrine interactable (#27): from level 2, about half of
  floors hold one shrine, tuned in `data/shrines.json`
  (`heal_fraction: 0.4`, `min_level: 2`, `chance: 0.5`, `&` glyph)
  with placement/use rules in `core/shrines.py`. It places last
  with its own RNG stream (level seed + 6) on a reachable room tile
  nothing else claimed — never the stairs, hero spawn, locked-door
  tile or alcove, a trap, an enemy (boss included), or any item
  (guaranteed items included), and never inside the boss room on
  boss floors — so a seed's layout, spawns, items, traps, doors,
  and elites are exactly what they were before shrines; only the
  shrine is new. Stepping onto it while hurt restores 40% of max
  HP (rounded, capped at max) once and spends it; the move is the
  turn, so enemies still act, and no status is cured. At full HP
  stepping on it spends nothing and the log says it stays ready;
  a spent shrine is ordinary walkable floor costing only the
  normal move, and waiting on a shrine does not use it. Enemies
  path over it without using it, blink scrolls never land on it
  (so a blink destination pool with a visible shrine differs from
  before), and a stunned/frozen hero cannot use it until recovered.
  It draws as a code-drawn stone altar with a glowing orb (spent:
  dimmed, cracked, orb gone) plus the `&` glyph in both renderers,
  a distinct bluish-green colorblind color, a triangle minimap
  marker once explored (ready vs spent), and a `SHRINE & READY` /
  `SPENT` HUD line once explored; the help overlay and opening log
  explain it, and the inventory overlay is unaffected. The
  regeneration sound is reused; no new asset.

### Changed

- New default keys **I** (inventory) and **F1** (help); existing
  keybinding configs that used I or F1 for another action will now
  report that duplicate and keep the default for that action, as
  with any duplicate.
- Save format remains version 1 with one additive optional field
  (`shrines`: position, heal fraction, spent state), so 0.10.0
  saves still load (with no shrine on the current floor). Frost
  wraiths and frozen statuses already serialize through the
  existing fighter/status fields, and overlays are transient UI
  that is never saved.

### Fixed

- The HUD poison line now names the active heal key instead of a
  hardcoded "Q cures" when heal is remapped.
- Losing a turn to frozen with a turn still remaining no longer
  claims the next stun/freeze will not take hold; the log now
  says how many frozen turns remain (immunity is only granted
  once the last skipped action is spent).

## [0.10.0] - 2026-12-19

### Added

- Frozen status effect (#22): data-driven `frozen` in
  `data/status_effects.json` (`skips_turn` + new `breaks_on_damage`),
  inflicted by the new frost bomb consumable (`data/items.json`,
  guaranteed spawn from level 3, also in the boss reward). **X**
  (remappable `frost` action, Tab-targetable like stun bombs)
  freezes the victim for two actions and drops any held aim; any
  damage that reaches the victim — weapon hit, trap spikes, or a
  poison tick — shatters the ice early. Turn order is regeneration,
  then poison (which may break frozen and let the victim act that
  turn), then the turn-skip is consumed; recovering or breaking
  free grants one turn of immunity, so freeze cannot lock anyone
  out. HUD names frozen turns, both renderers draw a snowflake
  marker, and the colorblind palette remaps it.
- Locked doors and keys (#23): from level 2 each floor carves one
  locked door (`core/doors.py`, own RNG stream at level seed + 5)
  into a room wall with a one-tile loot alcove behind it (greater
  health potion; elixir from level 6), and a brass key (`key` item
  kind) is guaranteed to spawn on the reachable floor. The locked
  door tile stays wall in the grid, so FOV, line of sight, and
  enemy pathfinding treat it as solid; the alcove is a dead end, so
  the stairs are always reachable without the key. Walking into
  the door with a key spends the key, unlocks, and steps through
  (one turn); bumping it without a key costs no turn and the log
  explains. Blink never lands in a locked alcove. Doors draw as a
  barred slab with keyhole (`+` glyph in shapes), mark on the
  minimap once explored (locked vs opened), and the HUD shows the
  key count.
- High-contrast large-text HUD (#24): press **T** on the difficulty
  menu or in game (remappable `large_text` action), or launch with
  `--large-text` / `--no-large-text`, for a larger bold white-on-
  black HUD/log. `Game.hud_lines` switches to a compact six-line
  layout that fits beside the minimap at the larger font (tested
  with real font metrics), and the difficulty menu widens. The
  preference persists in `~/.aetherfall/settings.json` alongside
  the palette (each preserves the other's key); toggling is a free
  action and the menu/HUD name the state.

### Changed

- Save format remains version 1 with additive optional fields
  (`doors`, status `breaks_on_damage`, `key` item kind), so 0.9.0
  saves still load (no doors, no frozen). Palette and large text
  remain front-end preferences, not run state.
- New default keys **X** (frost) and **T** (large text); existing
  keybinding configs that used X or T for another action will now
  report that duplicate and keep the default for that action, as
  with any duplicate.
- The boss reward now also grants a frost bomb. Floors from level
  2 gain the door alcove, so a seed's layout differs from 0.9.0
  (same seed + difficulty still reproduces the 0.10.0 floor
  exactly).


## [0.9.0] - 2026-12-19

### Added

- Colorblind-friendly palette toggle (#19): press **C** on the
  difficulty menu or in game (remappable `palette` action), or launch
  with `--palette colorblind` / `--palette default`. Hero, every
  enemy type, items, traps, poison/regeneration/stun markers,
  boss/target/elite markers, aiming line, tiles, and minimap markers
  remap to an Okabe–Ito style set distinguishable by hue and
  brightness in both sprite and shapes renderers, on top of the
  existing silhouettes, glyphs, and text labels. Palette definitions
  and selection live headlessly in `core/palette.py`; the choice
  persists in `~/.aetherfall/settings.json` (or
  `$AETHERFALL_SETTINGS`), `--palette` overrides and re-saves it, and
  a corrupt settings file simply means the default palette. Toggling
  is a free action and the menu/HUD name the active palette.
- Blink scroll consumable (#20): data-driven `scroll` item in
  `data/items.json` (`effect: "blink"`), guaranteed spawn from level
  2 like regeneration potions and stun bombs. **B** (remappable
  `blink` action) teleports the hero to a uniformly random visible
  floor tile — never a wall, the stairs, a living enemy, a trap, or
  a floor item (rules in `core/blink.py`) — recomputes field of
  view, spots adjacent traps, and costs the scroll and a turn. With
  nowhere legal to blink to, the scroll fizzles and neither scroll
  nor turn is spent; while stunned the attempt is the lost action
  and the scroll is kept. The destination RNG derives from
  seed/level/turn, so blinks reproduce across save/load. HUD shows
  the scroll count; the descend sound is reused (no new asset), and
  the scroll has its own sprite and `%` shapes glyph.
- Elite enemy variants (#21): modifiers in `data/elites.json`. From
  level 3 each normally spawned enemy has a 12% chance to spawn
  elite (own floor-seeded RNG stream, so layout/types/positions/
  items/traps for a seed are unchanged): double HP and +2
  melee/ranged attack after difficulty scaling, `Elite` name prefix
  in log/targeting/HUD, and a star marker + ring in both renderers
  and palettes. Defeating an elite guarantees a health-potion drop
  on its tile, exactly once however it died. The boss is never
  elite. Save/load preserves elite state and drop-claimed state.

### Changed

- Save format remains version 1 with additive optional fighter fields
  (`is_elite`, `elite_drop`, `elite_drop_claimed`) and item `effect`,
  plus the new `scroll` item kind, so 0.8.0 saves still load (no
  elites, no scroll effect). The palette is a front-end preference
  and is not stored in saves.
- New default keys **B** (blink) and **C** (palette); existing
  keybinding configs that used B or C for another action will now
  report that duplicate and keep the default for that action, as
  with any duplicate. The HUD controls line uses single-space
  separators so blink fits beside the minimap.

## [0.8.0] - 2026-12-19

### Added

- Local best-run records (#16): the best finished run per difficulty
  (deepest level, then most kills; turns and seed kept for display)
  persists in `~/.aetherfall/records.json` (or `$AETHERFALL_RECORDS`),
  updated on death only when beaten. The difficulty menu shows each
  difficulty's best, and the death summary notes a new record
  ("New best depth on Hard!"). Missing/corrupt records never crash;
  invalid entries are skipped and a beaten record rewrites the file
  atomically.
- Seeded run entry (#17): enter a seed with `--seed SEED` or by
  pressing **S** on the difficulty menu (digits, Enter confirms, Esc
  cancels), so a shared death-summary seed with the same difficulty
  reproduces floor 1's layout and spawns exactly. The active seed is
  shown on the menu, in the opening log, and in the HUD. Invalid
  seeds are rejected with a readable message and a random seed is
  used instead — never a crash or an argparse exit.
- Trap tiles (#18): data-driven spike traps (flat damage, armor does
  not reduce it) and snare traps (stun, normal stun-immunity rules)
  in `data/traps.json`, placed deterministically per floor (2 on
  level 1, +1 every two levels, at most 6) avoiding the hero spawn
  room, stairs, enemy/item spawns, and each other. Traps are hidden
  until stepped on or spotted from an adjacent visible tile, then
  permanently revealed (board + minimap once explored; live and spent
  traps marked differently). Each trap triggers once, for the hero
  only; revealed traps still spring if stepped on, so walk around
  them. Save/load preserves hidden/revealed/triggered state.

### Changed

- Launching without `--seed` now rolls a random run seed instead of
  always starting seed 42 (restart already did); the seed is shown
  at run start so any run can be shared and reproduced.
- Save format remains version 1 with additive optional `traps` and
  `new_record_note` fields, so 0.7.0 saves still load (with no traps
  on the current floor).

## [0.7.0] - 2026-12-19

### Added

- Data-driven melee weapons (#13): dagger, sword, and axe in
  `data/items.json` (`melee_weapon` kind, `attack_bonus`), one
  guaranteed spawn per floor (better weapons deeper). Walking over a
  weapon equips it in the single weapon slot only when it beats the
  wielded one; equal/worse weapons stay on the floor and replaced
  weapons drop in place. The bonus adds to melee attack only — bow
  damage is unchanged. HUD shows weapon and total attack; the hero
  sprite shows the equipped tier; save/load preserves equipped and
  floor weapons (older saves load unarmed).
- Ember Imp enemy (#14): a tier-2 ranged poisoner defined purely in
  `data/enemies.json` (telegraphed shots like the archer, poison on
  hit), spawning through the normal tiered pool with its own sprite.
  Eight enemy types total.
- Run summary on death (#15): difficulty, depth, turns survived,
  enemies defeated, and seed, as its own final log line and in the
  HUD. Kills are counted exactly once across melee, bow, poison, and
  boss kills, accumulate across floors, and survive save/load
  (older saves default to 0; dead enemies in a save are never
  recounted).

### Changed

- Save format remains version 1 with additive optional weapon and
  `enemies_defeated` fields, so 0.6.0 saves still load.

## [0.6.0] - 2026-12-19

### Added

- Remappable controls (#10): a defaults table for every action
  (move/target/shoot/stun/heal/regen/wait/descend/cancel/save/load/
  restart) in `src/aetherfall/keybindings.py`, overridable via JSON
  at `~/.aetherfall/keybindings.json` (or `$AETHERFALL_KEYBINDINGS`).
  Unknown actions/keys and duplicate assignments are reported in the
  log and ignored with defaults kept, so a bad config never crashes
  or unbinds an action. HUD, onboarding, targeting, and stun text
  show the active bindings; defaults reproduce the classic controls
  exactly.
- Difficulty settings (#11): Story/Normal/Hard chosen at run start
  (1/2/3, Enter/Esc for Normal; restart reopens the menu), shown in
  the HUD and preserved by save/load (older saves default to Normal).
  One documented scaling table in `core/difficulty.py` adjusts enemy
  HP/attack growth, extra-spawn threshold, healing-potion
  availability, descend healing, and boss growth. Normal is
  test-locked to the previous balance; combat/status/armor/boss-ward
  rules are identical on every difficulty.
- Minimap of explored tiles (#12): HUD-corner map of explored
  geometry (visible tiles brighter), hero marker, stairs marker once
  explored, and a boss marker (exact tile only while the boss is
  visible; otherwise the explored boss room at the stairs). Unexplored
  areas, enemies, and items are never revealed. Renders in both
  sprite and shapes modes without covering the log.

### Changed

- Save format remains version 1 with an additive optional
  `difficulty` field, so 0.5.0 saves still load (as Normal).
- HUD is taller to fit the minimap panel beside the log.


## [0.5.0] - 2026-12-19

### Added

- Stun status effect (#7): data-driven (`skips_turn`) in
  `data/status_effects.json`. Cultist melee hits stun the hero; stun
  bombs spawn from level 2 (and drop from the boss) and are thrown
  with G at the Tab-selected or first suggested target. A stunned
  combatant loses exactly its next action and drops any held aim;
  regeneration and poison tick before the stun is consumed, and
  recovering grants one turn of stun immunity so repeated stuns
  cannot lock anyone out. HUD/log/markers name the stun; free actions
  never waste the recovery turn.
- Data-driven armor equipment (#8): leather armor, chainmail, and
  plate armor in `data/items.json`, one guaranteed spawn per floor
  (better armor deeper). Walking over armor equips it only when it
  beats the worn piece; equal/worse armor stays on the floor and
  replaced armor drops in place. The bonus adds to base defense
  against melee and ranged damage (minimum 1); HUD shows armor and
  total defense; save/load preserves it.
- Sprite tiles with a shapes fallback (#9): original code-drawn
  silhouettes in `src/aetherfall/sprites.py` for the hero (chest
  plate when armored), every enemy, the boss, all item kinds, stairs,
  and textured floor/wall tiles. Target crosshair, boss label, and
  poison/regeneration/stun markers remain readable in both modes;
  explored tiles stay dimmed. `AETHERFALL_RENDERER=shapes` selects
  the original shapes, and sprite failures fall back per tile.
- Procedural stun and equip sound effects.

### Fixed

- Floor items loaded from a save no longer lose `grants_status`
  (a regeneration potion on the floor stayed a regeneration potion).

### Changed

- Save format remains version 1 with additive optional fields
  (`skips_turn`, `stun_immunity`, armor fields, `defense_bonus`), so
  0.4.0 saves still load.
- Item spawning guarantees regeneration, stun bomb, armor, and arrows
  via round-robin room placement instead of truncating the plan on
  floors with few rooms.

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
