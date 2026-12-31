# Aetherfall player guide

Aetherfall is a turn-based tactical roguelite: descend floor by floor,
fight what lives in the dark, and see how deep you get before you fall.
This guide covers how to play, the hero classes, bosses, items, and
the habits that keep a run alive. Enemy stats live in the
[bestiary](ENEMIES.md); the in-game **codex** (PrintScreen) tracks which
enemies and items you have personally discovered.

## The goal

Find the stairs (`>`) on each floor and descend. Every fifth floor a
boss guards the stairs and seals them until defeated. In the default
Expedition mode, clearing depth 15 — defeating its boss and taking
the stairs down — wins the run: claim the victory there and end
the run, or bank the win and **descend into the loop**. Each loop
re-arms the same choice 15 depths deeper (30, 45, ...): clear that
depth's boss, take its stairs, and claim the victory or loop
again. Falling in a loop still records the run as a victory — the
first win already happened — with the loop reached and your final
depth, and the end-of-run summary shows the loop. Depth keeps
paying score the whole way down, so a looped run outscores a
claimed one. (Endless mode skips the victory and simply scores
the descent.)
Otherwise the run ends when you fall, and your depth, kills, and
seed are recorded so the run can be shared or retried.

Any run can also be an **Ironman** run — toggle it with **B** on
the menu before starting, or launch with `--ironman`. The stakes:
a successful load consumes the save (the file is deleted the
moment the run loads, so it can never be re-loaded), and when an
ironman run ends, in death or in victory, any save it still has
is deleted too — death is final. In return the run's score counts
double, the end-of-run summary marks it Ironman, and the records
screen keeps a per-difficulty Ironman best.

The dungeon is seeded: the same seed and difficulty always produce
the same floors. Press **S** on the menu to enter a seed, or **D**
for the daily seed (today's date as `YYYYMMDD`, the same dungeon for
everyone that day). "Today" is your local date: no clock is
consulted anywhere else, so players in other time zones may be on
a different daily than you. Each date also carries one rotating
challenge modifier (half max HP, no healing potions, double elite
chance, or an extra enemy per room), the same for everyone that
day. A finished daily's end-of-run summary names it a daily run
with its date, and the records screen shows today's daily status —
not attempted yet, your best depth, or a victory — alongside the
best daily result per past date.

The daily's sibling is the **weekly challenge**: press **W** on
the menu (or launch with `--weekly`) for this week's shared seed —
the ISO year and week as `YYYYWW`, the same dungeon for everyone
all week. Each week carries one rotating challenge modifier of
its own: a blood moon rises on every floor, every floor is
cursed, darkness falls on every floor, foes drop gold twice as
often, potions heal half, every room holds an extra enemy, the
hero hits harder but defends worse (+2 damage, -1 defense,
never below 0), treasure-chest loot doubles (consumables and
arrows; the gear piece stays singular), every foe gains
+1 speed, or descending the stairs restores the hero to full
HP. Weeks through the end of 2026 rotated through the first
six modifiers; from the first week of 2027 the rotation covers
all ten, and every earlier week keeps the modifier it was
played under. A finished weekly's end-of-run summary names it
a weekly run with its week, and the records screen shows this
week's weekly status alongside the best weekly result per past
week. A run is never both daily and weekly.

## How a turn works

- You act, then every enemy acts. Moving into an enemy bump-attacks
  it; moving into a wall costs nothing.
- Enemies act at their own speed relative to yours — fast enemies
  (cave bats, venom vipers) move more often than slow ones (slimes,
  obsidian golems).
- Ranged enemies **aim for a turn first**: you see the aim line, a
  `!` marker, and a log warning before they fire. Break line of
  sight, close in, shoot first, dash, or use a smoke bomb to clear
  the aim.
- Reading is free: inventory (**I**), help (**F1**), inspect (**L**),
  past runs (**P**), lore (**F7**), and the codex (**PrintScreen**) never
  spend a turn. Inspect cycles through visible enemies and tells you
  exactly what each will do next.
- First launch starts a short guided tutorial (move, attack, bow,
  potion, descend). **Esc** skips it; **0** on the menu replays it.

## Controls

Defaults below; every action is remappable in
`~/.aetherfall/keybindings.json`, and the help overlay (F1) always
shows your active bindings.

| Key | Action |
| --- | --- |
| Arrows / WASD | Move (bump to attack) |
| Space | Wait a turn |
| Tab | Target (cycle legal targets) |
| F | Shoot the bow |
| G / X / V | Throw stun bomb / frost bomb / smoke bomb |
| Q (or H) | Drink a health potion |
| E | Drink a regeneration potion |
| B | Read a blink scroll |
| O | Dash (then a direction; Esc cancels) |
| ; | Whirlwind (hits all adjacent foes) |
| > / . / Enter | Descend (standing on the stairs) |
| I / F1 / L / P | Inventory / help / inspect / past runs |
| F7 / PrintScreen | Lore page / codex (Tab flips codex pages) |
| C / T / M | Palette / large text / mute |
| F2 / F3 / F4 / F6 | Lighting / reduced motion / effects / brightness |
| F10 / F11 / F12 | Animation speed / fullscreen / screenshot (PNG to `~/.aetherfall/screenshots/`) |
| F5 / F9 | Save / load |
| R | Restart (back to the menu) |
| Esc | Cancel targeting/dash, close overlays |

Menu keys are fixed: **4/5/6/7/8/9** pick a class, **1/2/3** start on
Story/Normal/Hard, **S** seed entry, **D** daily, **W** weekly,
**0** tutorial. The Paladin, the seventh class row, has no digit
shortcut — every digit is spoken for — so pick it with the arrow
keys or a tap.

## Hero classes

Classes change only the hero, never the dungeon: the same seed gives
every class the same floors.

| Class | HP | Atk | Def | Speed | Pack | Trait |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Wanderer | 40 | 8 | 2 | 10 | Potion, bow, 12 arrows | Balanced, no bonus |
| Warden | 46 | 7 | 2 (+1 leather) | 9 | Potion, bow, 8 arrows | +2 HP when descending |
| Pyromancer | 34 | 7 | 1 | 11 | Potion, bow, 18 arrows, smoke bomb | Ember arrows: +1 bow damage |
| Shadow | 32 | 8 | 1 | 11 | Potion, bow, 8 arrows, blink scroll | First strike: +3 melee once per floor |
| Stormcaller | 36 | 8 | 1 | 11 | Potion, bow, 12 arrows | Chain lightning: kills arc half damage to a foe within 2 tiles |
| Ranger | 36 | 7 | 1 | 11 | Potion, bow, 20 arrows | Deadeye: +1 bow damage, +1 bow range |
| Paladin | 44 | 7 | 3 | 8 | Potion, bow, 8 arrows, ward charm | Aegis: 5 shield/floor, +1 per 5 depths |

Both abilities are shared by every class (only the names change):

- **Dash** (O, then a direction): leap exactly two tiles, over
  whatever is between. Telegraphed shots and armed dart traps miss
  you during the enemy phase right after a dash; melee still lands.
  Cooldown 5 actions.
- **Whirlwind** (;): hit every living enemy on the eight adjacent
  tiles for normal melee damage. Cooldown 8 actions. A failed
  attempt (nobody adjacent, still cooling down) spends no turn.

## Difficulties

- **Story** — gentler enemies, more healing potions per floor,
  deeper descend healing (8 HP). The accessible on-ramp.
- **Normal** — the intended challenge; early floors bite. Descending
  heals 3 HP.
- **Hard** — tougher, more numerous enemies from floor 1, fewer
  potions, descend healing 2 HP.

Difficulty scales numbers only; the rules are identical.

## Ascension

Ascension is an opt-in ladder above your chosen difficulty,
picked with **+** / **-** on the run-start menu (or the
`--ascension` launch flag). Tier 0 is the classic game; each
higher tier adds one more modifier on top of all the tiers below
it, and tiers unlock as your best recorded depth grows (tier 1
at depth 5, then one every 5 depths). Best runs are recorded per
difficulty *and* per tier. The dungeon itself never changes —
the same seed builds the same floors at every tier; only the
numbers move.

1. **Thick Hides** (depth 5) — enemies have +2 HP.
2. **Scarce Mercy** (depth 10) — descending heals 1 less; one
   fewer guaranteed healing potion.
3. **Elite Surge** (depth 15) — elites are more common (+8%).
4. **Heavy Blows** (depth 20) — enemies and bosses hit for +1
   damage.
5. **Sovereign Deep** (depth 25) — bosses have +20% HP; extra
   spawns start a level earlier.
6. **Bitter Draughts** (depth 30) — healing potions restore 20%
   less.
7. **Fading Light** (depth 35) — your vision radius is 1 less.
   The lost sight is taken after the darkness caps, so it stacks
   with the Darkness event, the Gloom curse, and Eternal Night
   weeks (a darkness floor is seen at radius 4, not 5) — but your
   sight never drops below a radius of 2, and the Aether Lens
   still reaches past it.
8. **Gilded Chains** (depth 40) — the merchant's stock prices
   are 50% higher, rounded up. Only what the merchant charges
   moves: what he pays you for buy-backs is unchanged, and the
   forge shrine, the Tinker, the Cartographer, the Alchemist,
   and the Beastmaster charge their own fees exactly as before.

## Bosses

Every fifth floor (5, 10, 15, …) a boss seals the stairs. The
bosses rotate:

- **Aether Warden** — telegraphed ranged
  attacks (range 6) that inflict poison, plus a heavy melee hit.
  Base HP 48, attack 8, defense 1.
- **Pyre Tyrant** — slower and
  harder-hitting, better armored, shorter range (5), and its attacks
  stun instead of poison. Base HP 44, attack 9, defense 2.
- **Rime Revenant** — a frost boss whose telegraphed shots freeze;
  any damage shatters the ice, so it locks you down only if you let
  the shot land. Base HP 46, attack 7, defense 1.
- **Gloom Herald** — a hooded bell-ringer (first met at depth 25)
  whose threat is the floor itself: every few turns it marks a few
  tiles around you, and the marked tiles erupt at the start of its
  next turn. One tile beside you is always left unmarked — step
  there. Base HP 50, attack 7, defense 2.
- **Embermancer** — a brazier-crowned fire caster (first met at
  depth 30) whose threat is also the floor: every few turns it
  kindles a cross of tiles around you — your tile and the ones
  beside it — and the kindled tiles erupt at the start of its next
  turn. One tile beside you is always left unkindled, and the
  diagonals are never kindled — step there. Between eruptions it
  keeps up a plain ranged attack. Base HP 52, attack 8, defense 2.
- **Null Sovereign** — the final boss waiting at depth 20 (and
  every 20 floors after): the toughest crown in the deep, ranged
  and freezing. Base HP 56, attack 10, defense 2.

Boss stats grow on deeper boss floors and with difficulty. Bled to
half HP, every boss but the Revenant flies into a one-time **rage**:
+2 attack and +1 defense for the rest of the fight, announced in
the log the moment it happens — even a poison tick can set it off.
(The Revenant's gravefrost shell shattering at half HP is its
version of the same moment.) A special already wound up when the
rage hits still lands with its old numbers; the rage only bites
from the boss's next fresh action. Beating a
boss unseals the stairs and drops a reward bundle. Prepare before
you descend onto a boss floor: full-ish HP, arrows stocked, a smoke
or stun bomb in hand, and dash ready for the aim turns. The boss
health bar and the inspect overlay (L) show exactly where you stand.

## Enemies

Seventeen types, tiered by depth (full stats and field notes in the
[bestiary](ENEMIES.md)):

- **Tier 1** — Cave Bat (fast, frail), Goblin Skirmisher (baseline
  melee), Slime (slow, tanky, poisons).
- **Tier 2** — Skeleton Archer (longest range), Cultist (melee
  stuns), Ember Imp (ranged poison), Venom Viper (fast melee
  poison), Murk Splitter (divides when felled), Thornback Beetle
  (armored; its spines answer melee hits).
- **Tier 3** — Frost Wraith (ranged freeze), Obsidian Golem (slow,
  heavily armored), Bulwark Knight (a shield wall that guards its
  neighbours), Rift Caller (summons imps from the deep), plus the
  five bosses.

From level 3, any non-boss enemy can spawn **elite** (star marker,
`Elite` name prefix): much tougher, always drops a health potion,
and rolls one affix — Vampiric (heals for half the damage it deals),
Thorned (melee attackers take 1 thorn damage), Swift (an extra
movement tile, never an extra attack), Armored (+2 defense),
Explosive (its corpse bursts on the marked tiles 2 turns after
death — move clear), Barbed (half the damage it takes from melee
hits is reflected back at you, blunted by your armor, max 5 per
hit — shoot it from range instead), or Regenerating (mends 2 HP
at the start of its turn; poison or venom in its veins stops the
mending, so dose it and keep hitting). Inspect (L) explains the affix in game.

## Items

Walk over an item to pick it up; better armor/weapons/amulets equip
automatically and drop what they replaced.

| Item | What it does |
| --- | --- |
| Health Potion | Heal 15 HP, cure poison (Q) |
| Greater Health Potion | Heal 30 HP, cure poison |
| Elixir of Vigor | Heal to full, cure poison |
| Regeneration Potion | +2 HP/turn for 5 turns (E) |
| Short Bow + Arrows | 5 damage, range 6, poison-tipped; 1 arrow per shot (Tab/F) |
| Dagger / Sword / Axe | +1 / +2 / +3 melee attack when equipped |
| Short Spear / Spear / War Spear | +1 / +1 / +2 melee attack, **Reach 2**: bump toward an enemy two tiles away in a straight (non-diagonal) line to strike it without moving; the tile between must be clear. Reach counts toward a weapon's equip value, so a spear and its band's classic weapon are sidegrades — damage versus reach |
| Leather Armor / Chainmail / Plate Armor | +1 / +2 / +3 defense when equipped |
| Vitality Amulet | +5 max HP while worn (the amulet slot; equipping grants the health) |
| Wardstone Amulet | +1 defense while worn |
| Gilded Amulet | Foes drop 10% more gold while worn (rounded up) |
| Briar Amulet | Melee attackers take 1 damage while worn (stacks with thorned armor) |
| Stun Bomb | Range 6; victim loses its next action (G) |
| Frost Bomb | Range 6; freezes for 2 actions, shatters on damage (X) |
| Smoke Bomb | Clears enemy aim; ranged foes cannot aim for 3 turns (V) |
| Blink Scroll | Teleport to a random visible safe tile (B) |
| Brass Key | Walk into a locked door to unlock it; key is spent |
| Antidote | Drink: cures poison ([) |
| Poison Arrows | Coated ammunition, spent first: shots inflict venom, -1 damage |
| Throwing Knives | Stack of 3 balanced blades: use (U) to aim, then shoot to throw one — 6 damage, range 5, clear line of sight, no bow or arrows needed; defense reduces it like any hit |
| Haste Draught | Foes act every other turn for 6 turns; -2 defense while hasted (U) |
| Stone Skin Elixir | +3 defense for 8 turns; -2 melee attack (U) |
| Ward Charm | Clear and block all statuses for 10 turns (U) |
| Hearty Feast | Heal 18 HP and cure poison; drowsy (-1 attack/defense) for 6 turns (U) |
| Adrenaline Draught | Foes act every other turn for 5 turns; then fatigue (-2 defense) for 4 turns (U) |
| Briar Draught | Thorns for 5 turns: melee attackers take 2 damage back (U) |
| Sunblood Tonic | Heal 20 HP, cure poison, and regenerate (E) |
| Scroll of Reveal | Map the whole floor; every foe is alerted for 8 turns (U) |
| Scroll of Mapping | Chart the whole floor's layout on the map — geometry only: no markers for stairs, shrines, or chests, and nothing is alerted (U) |
| Vanishing Scroll | Blink plus smoke: no enemy aim for 3 turns (B) |
| Dense Smoke Bomb | Clears enemy aim; foes cannot aim for 6 turns (V) |
| Tempest Bomb | Range 6; stuns and freezes at once (G/X) |

## Statuses

- **Poison** — 1 damage per turn for 3 turns. Health potions cure it.
- **Regeneration** — heals 2 HP per turn for 5 turns, and ticks
  before poison, so it can save you from a poison tick.
- **Stun** — lose your next action; held aim is dropped.
- **Frozen** — skip two actions, but any damage shatters the ice
  early.
- **Adrenaline** — from an Adrenaline Draught: foes act only every
  other turn for 5 turns. No defense cost while it lasts — the
  cost comes after.
- **Fatigue** — the adrenaline crash: when Adrenaline wears off,
  Fatigue sets in at -2 defense for 4 turns. It is a status like
  any other, so it shows its remaining turns and rides your save.
- **Thorns** — from a Briar Draught: for 5 turns, every melee
  attacker takes 2 damage back. The reflect is flat — defense and
  shields do not blunt it — and it stacks with the Briar Amulet
  and thorned armor. Ranged shots, poison, and traps never
  trigger it, and reflected damage is not an attack, so thorns
  can never chain off each other.
- Recovering from stun/freeze steadies you against the next one, so
  neither can lock you out of the game. The HUD names every active
  effect and its remaining turns.

## The dungeon

- **Biomes** shift every two floors: Stone Crypt (1–2), Mossy Depths
  (3–4), Ember Halls (5–6), Frost Vault (7–8), Aether Deep (9–10),
  then deeper still. The log names each biome as you descend.
- **Depth events**: from level 2, some non-boss floors roll a
  modifier — Darkness (shorter sight), Rich Veins (extra loot),
  Haunted (elites likelier, from level 2), Quiet (about a third
  fewer enemies), or Blood Moon (from level 3: foes gain an extra
  move every other turn, and slain foes drop gold and supplies
  more often). Telegraphed attacks stay fair under a Blood Moon —
  an aim, slam, or mark raised on your turn never lands until
  you have had a full turn to answer it. The descend log and HUD
  announce it.
- **Cursed floors**: from level 4, some non-boss floors are
  cursed with exactly one curse — Gloom (your light shrinks,
  like Darkness), Frailty (-1 defense while on the floor), or
  Thirst (potions restore 25% less). The banner, the descend
  log, and the HUD name the curse the moment you enter. In
  exchange, a cursed floor holds one extra chest (step onto it
  to claim gear, consumables, and arrows) and its enemies drop
  gold more often. The curse ends when you descend. A curse also
  banishes a Blood Moon — the two never share a floor.
- **Floor quests**: every floor offers one optional objective —
  clear the floor, descend untouched, slay an elite, find the
  vault, visit the merchant, or a **bounty**: one specific elite
  is marked with a crosshair (on the board, and on the minimap
  while you can see it) and named in the quest line; kill that
  one for 25 gold. The bounty target is an ordinary elite
  otherwise — same stats, affix, and drops. Ignoring or missing
  any quest costs nothing; descending ends it.
- **Locked doors** (level 2+) guard a loot alcove; a brass key is
  guaranteed somewhere reachable on the floor. The stairs never
  need the key.
- **Secret rooms** (level 2+): some floors hide a small chamber
  behind a fake wall, holding a treasure cache — or a mimic
  guarding one. A cold draft hints when you stand beside the
  wall; bump the wall to grind it open, or inspect beside it to
  spot the cracks first. Nothing marks the spot until you find
  it. Bump the chest inside to open it, and the end-of-run
  summary counts the secret rooms you found.
- **Gambler's chests** (level 2+, rare): a violet chest (`¢`)
  that holds no loot — it offers a wager. Step onto it to stake
  gold (30 + 10 per depth, the Forge Shrine's price) on one roll,
  or walk away free and leave it ready. The roll is fixed when
  the floor is made: it can pay back triple, half again, or your
  stake — or keep your gold, and the worst roll also curses you
  (Fatigue: -2 defense for 4 turns). It is never a mimic.
- **Wishing wells** (level 3+, some non-boss floors): a stone
  ring of still water (`°`). Step onto it to toss in gold
  (25 + 5 per depth), or walk away free and leave it ready.
  Unlike the gambler's chest, a well is **not a gamble**: the
  coin always buys a blessing — only its kind is the well's
  secret, fixed when the floor is made. The blessing is one of
  healing (a health potion's worth), Regeneration, Adrenaline,
  or Thorns at their usual strengths, a bundle of 8 arrows, or
  a charting of the whole floor's layout. One wish per well;
  after the toss, the well runs dry. The minimap marks an
  explored well with a droplet, gray once dry.
- **Mimic chests** (level 5+): a boss chest or a cursed floor's
  extra chest can be a mimic in disguise (about 1 in 12). It
  looks exactly like a real chest until you step onto it — then
  it sprouts teeth, knocks you back a tile, and fights for the
  loot inside. Kill it and the real chest remains where it
  fell, holding everything it would have paid. Its bite grows
  with depth, so a deep mimic is a real fight, never a boss.
- **Portals** (level 3+, some non-boss floors): a linked pair of
  gates (`Θ`) stands in two different rooms. Step onto one gate
  and you step out of its twin in the same move — the turn is
  spent as usual, so enemies still act. The pair works both
  ways and lasts the whole floor. If something stands on the
  far gate, the portal refuses rather than land you on top of
  it; step away and try again once the way is clear. Only
  heroes use portals — enemies never do, and a foe standing on
  a gate is just standing on floor.
- **Traps** hide until you step beside one: spikes (6 damage),
  snares (stun), dart traps (click, then fire down their row next
  turn — step up or down), alarm bells (alert nearby enemies), and
  teleport runes. A spotted trap can be **disarmed** from beside
  it with `-`: the attempt costs a turn and succeeds 60% of the
  time, +3% per hero level (max 95%), paying 5 XP; a failed
  attempt springs the trap on you at once. Hidden traps can
  never be disarmed — spot one first.
- **Shrines** (level 2+): a healing shrine (`&`) restores 40% of max
  HP once, only when you step on it hurt — at full HP it stays
  ready. A ward shrine (`§`) clears poison/stun/frozen and steadies
  you for 3 turns, once. A forge shrine (`†`, level 3+) opens a
  choice instead: pay gold (30 + 10 per depth) to imbue your
  equipped melee weapon with the enchantment the forge names,
  once. If your weapon already carries that enchantment the forge
  re-rolls its offer once; replacing a different enchantment
  always asks first, and declining costs nothing. One offer is
  **Frostbrand** (weapons, level 4+): a 25% chance on each melee
  hit — spear reach included — to freeze the foe solid for 2
  turns. Bosses resist at half chance, hitting a frozen foe
  shatters the ice, and a thawed foe always gets a turn before
  it can freeze again, so a freeze is a breather, never a lock.
  Another offer is **Stormbrand** (weapons, level 4+): a 20%
  chance on each melee hit — spear reach included — to arc 4
  lightning damage to the nearest other foe within 3 tiles of
  the one you struck. The damage is flat (armor does not reduce
  it, though a shield-bearer's shield absorbs it), and against
  a lone foe nothing arcs at all. A third offer is
  **Venombrand** (weapons, level 4+): a 30% chance on each
  melee hit — spear reach included — to poison the foe you
  struck (1 damage per turn for 3 turns, ignoring defense).
  Poisoning an already poisoned foe only refreshes the poison,
  never stacks it, and a warded foe turns the venom aside like
  any other status. A fourth offer is **Voidbrand** (weapons,
  level 4+): a 20% chance on each melee hit — spear reach
  included — to weaken the foe you struck (-2 attack for 3
  turns). Weakening an already weakened foe only refreshes
  the weakening, never deepens it, and a warded foe turns it
  aside like any other status. A fifth offer is **Dawnbrand**
  (weapons, level 4+): a 35% chance on each melee kill —
  spear reach included — to restore 2 HP. It is the on-kill
  brand: hits that leave the foe standing never trigger it,
  and neither do bow, knife, whirlwind, poison, or thorns
  kills — only the killing melee blow counts, the same rule
  lifesteal follows (though lifesteal heals on every kill and
  Dawnbrand only on its rolled share). The heal caps at your
  max HP, and a kill at full health simply heals nothing.
  A sixth offer is **Riftbrand** (weapons, level 4+): a 20%
  chance on each melee hit — spear reach included — to tear a
  rift under the foe you struck and deposit it on a random
  free tile within 5 tiles, under the same destination rules
  as a blink scroll (never a wall, never an occupied tile,
  never the stairs or a trap). The rift deals no damage and
  the foe keeps its health and statuses — it is pure
  repositioning, for breaking up a pack or buying distance.
  If no free tile exists in range the foe simply stays put,
  and bosses are too heavy for the rift: they are never moved.
  A seventh offer is **Reaperbrand** (weapons, level 4+): a
  50% chance on each melee hit — spear reach included — to
  execute the foe you struck outright, if the hit left it
  standing at or under a fifth (20%) of its full health. Above
  that line it can never trigger, and a hit that kills outright
  needs no execution. An executed foe dies exactly as if the
  blow had killed it — kill credit, drops, and boss rewards all
  follow as usual — and bosses are not exempt: a boss left
  under the line can be reaped like any other foe, pending
  telegraph and all, though at 50% the brand is a finisher's
  gamble, never a shortcut past the fight itself.
- **The Merchant** (`$`, some floors from level 2): bump into the
  merchant (or press ] beside them) to shop with the gold foes
  drop; number keys buy, and buying is free. Press Tab in the shop
  to switch to selling: the merchant buys back carried consumables
  (potions, scrolls, bombs, smoke bombs, draughts) at half their
  value, credited at once. Gear, relics, arrows, and keys can
  never be sold, and sold items do not restock the shop.
- **The Tinker** (`¶`, some floors from level 3): bump into the
  tinker to open his bench. For gold he reworks your equipped
  melee weapon's enchantment: strip it away entirely (15 + 5 per
  depth, no refund — the point is clearing a bad imbue) or reroll
  it into a different enchantment (40 + 10 per depth — never the
  one it already carries, and at depths where no other enchantment
  exists he says so and charges nothing). One service per tinker;
  afterwards his bench goes quiet. With no enchantment on your
  weapon he has nothing to work on, and declining is free.
- **The Cartographer** (`¤`, some floors from level 2): bump into
  the cartographer to open his drafting table. For gold (20 + 5
  per depth) he charts the whole current floor — walls and halls
  on your minimap, exactly like a Scroll of Mapping: geometry
  only, so no markers for stairs, doors, shrines, chests, or
  other folk appear, hidden traps stay hidden, and no foe is
  alerted. One charting per cartographer; afterwards his table
  goes quiet. A floor that is already fully charted is refused
  plainly and free, and declining is free.
- **The Alchemist** (`Æ`, some floors from level 3): bump into
  the alchemist to open his bench and transmute potions. Hand
  over any two drinkables you carry — potions and draughts of
  any kind, matched or not (offering the same kind twice needs
  two copies) — plus a small gold fee (10 + 2 per depth), and
  he brews one fine draught from the rarer drinkables in
  return: never a plain health potion or an antidote. The brew
  is fixed for the floor and does not depend on what you offer,
  so there is nothing to fish for. One transmutation per
  alchemist; afterwards his flasks are stoppered and still.
  Carrying fewer than two drinkables, or too little gold, is
  refused plainly and free, and declining is free.
- **The Beastmaster** (`Þ`, some floors from level 2): bump into
  the beastmaster to open her camp. If a companion travels with
  you, she trains it for gold (25 + 5 per depth) for the rest of
  the run: the Aether Sprite's zap strikes for 2 damage instead
  of 1, and the Moss Pup's fetch also restores 3 of your health
  on delivery. The training is per companion — swap to the other
  companion and it travels untrained. If you travel alone, she
  instead recruits either companion on the spot for a steeper
  fee (50 + 10 per depth); a recruited companion arrives
  untrained. One service per beastmaster; afterwards her camp
  goes quiet. A companion already trained, or too little gold,
  is refused plainly and free, and declining is free.
- **The Jeweler** (`◊`, some floors from level 2): bump into
  the jeweler to open his bench — he is the tinker's
  counterpart for the amulet slot. For gold (40 + 10 per
  depth) he re-cuts your worn amulet into a different one —
  never the one it already is, and the stone he will cut is
  fixed for the floor, so declining and coming back cannot
  fish for a better one. The swap follows the normal equip
  rules: re-cutting away from the Vitality amulet removes its
  5 max HP and clamps your health down to the new maximum,
  and re-cutting into it raises your max HP by 5 and heals 5.
  Or he appraises and buys the worn amulet outright (20 + 5
  per depth), leaving the slot empty — he is the only buyer
  of amulets in the dungeon. One service per jeweler;
  afterwards his bench goes still. With no amulet worn he
  has nothing to work on, and declining is free.
- **Aether Fonts** (level 2+, non-boss floors): stand on the font
  (`Ω`) and wait to channel for 3 turns while enemies keep acting.
  Taking damage or doing anything else breaks the channel; finishing
  grants +1 attack, +1 defense, or +10 max HP for the rest of the
  run. Each font works once, and ignoring one costs nothing.
- **Rooms** may hold cover pillars, treasure vaults, and harmless
  biome decor. Explored tiles are remembered dimmed; the minimap
  only ever shows what you have explored.

## The codex

Press **PrintScreen** any time (menu or in game) for the codex: enemies on
one page, items on the other, **Tab** (or PrintScreen again) flips pages,
**Esc** closes. An enemy counts as discovered once you have seen it;
an item once you have seen it on the floor or carried it. Discovered
entries show base stats/effects and your lifetime kill count;
undiscovered entries stay `???`. Discoveries persist across runs in
`~/.aetherfall/codex.json`.

## Saves and records

- **F5** saves the run, **F9** loads it. Saving is free; loading
  replaces the current run.
- Best runs per difficulty (and per class), past-runs history (P),
  and the codex persist in `~/.aetherfall/`.
- Settings (palette, large text, mute, lighting, motion, effects,
  brightness, animation speed, lore, language, fullscreen) persist
  too, and every control is remappable.

## Tips

- **Respect the aim turn.** A telegraphed shot you walk out of is
  damage you never take. Corners and pillars are cover; dash and
  smoke are your emergency answers.
- **Heal early, not late.** Potions cure poison as well as heal;
  regeneration before a poison tick can be the difference. Shrines
  wait for you — leave a ready shrine for the walk back.
- **Spend arrows on what bites hardest.** Archers, imps, and
  wraiths first; bats and goblins die fine in melee.
- **Fight in doorways.** One enemy at a time beats three in the
  open — and whirlwind turns a surrounding crowd into a mistake
  they made.
- **Inspect before you commit.** L is free and tells you intent,
  statuses, and elite affixes. The codex (PrintScreen) is free too.
- **Save the elixir.** Greater potions and the elixir are boss-floor
  insurance; ordinary floors rarely need them.
- **Watch the floor event.** Haunted floors want caution around
  stars; darkness wants slower exploration; quiet floors are for
  looting.
- **Death is information.** The death summary names the seed —
  retry it with S and play the same dungeon smarter.
