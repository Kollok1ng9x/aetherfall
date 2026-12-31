# Aetherfall bestiary

Every enemy in the game, generated from — and kept in sync with —
[`data/enemies.json`](../data/enemies.json). The table below lists the
**base** stats from that file; in a run, difficulty scaling, depth
scaling, and elite modifiers can raise them. `tests/test_bestiary.py`
fails if this page and the data file ever disagree, so when you add or
rebalance an enemy, update both in the same change.

How to read the columns:

- **Tier** gates how deep an enemy can appear: higher tiers join the
  spawn pool on deeper floors.
- **Speed** is the enemy's action rate relative to the hero — faster
  enemies act more often.
- **Ranged** enemies aim for a turn (line, `!` marker, log warning)
  before firing, so you can break line of sight, close in, or shoot
  first. The column gives their range and ranged attack.
- **Status on hit** is inflicted by their attacks (melee, and ranged
  where they have one): poison damages over time, stun makes the
  victim lose its next action, and frozen skips two actions but
  shatters early on any damage.
- From level 3, any non-boss enemy can spawn **elite** (12%,
  `data/elites.json`): an `Elite` name prefix, a star marker, and a
  guaranteed health-potion drop. Each elite also rolls one **affix**
  — Vampiric (heals for half the damage it deals), Thorned (melee
  attackers take 1 thorn damage), Swift (an extra movement tile per
  turn, never an extra attack), Armored (+2 defense), Explosive
  (its corpse bursts on the marked tiles 2 turns after death), or
  Barbed (half the damage it takes from melee hits is reflected
  back at the attacker, blunted by their armor, max 5 per hit —
  ranged attacks are safe) —
  named in its name (`Vampiric Elite Goblin Skirmisher`), shown by a
  shape badge on its ring, and explained in the inspect overlay. In
  exchange, an affixed elite keeps only part of the plain elite
  bonus (HP x1.6 and +1 attack instead of x2.0/+2).

| Key | Name | Tier | HP | Attack | Defense | Speed | Ranged | Status on hit | Boss |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| `cave_bat` | Cave Bat | 1 | 6 | 3 | 0 | 16 | — | — | — |
| `goblin_skirmisher` | Goblin Skirmisher | 1 | 10 | 4 | 0 | 12 | — | — | — |
| `slime` | Slime | 1 | 14 | 3 | 1 | 5 | — | poison | — |
| `cultist` | Cultist | 2 | 16 | 7 | 1 | 8 | — | stun | — |
| `ember_imp` | Ember Imp | 2 | 11 | 5 | 0 | 11 | range 5, attack 5 | poison | — |
| `murk_splitter` | Murk Splitter | 2 | 18 | 4 | 0 | 7 | — | — | — |
| `skeleton_archer` | Skeleton Archer | 2 | 12 | 6 | 1 | 9 | range 6, attack 6 | — | — |
| `thornback_beetle` | Thornback Beetle | 2 | 22 | 5 | 2 | 6 | — | — | — |
| `venom_viper` | Venom Viper | 2 | 11 | 5 | 0 | 14 | — | poison | — |
| `aether_warden` | Aether Warden | 3 | 48 | 8 | 1 | 7 | range 6, attack 7 | poison | yes |
| `bulwark_knight` | Bulwark Knight | 3 | 24 | 6 | 2 | 6 | — | — | — |
| `frost_wraith` | Frost Wraith | 3 | 18 | 6 | 1 | 9 | range 5, attack 5 | frozen | — |
| `gloom_herald` | Gloom Herald | 3 | 50 | 7 | 2 | 7 | range 6, attack 6 | — | yes |
| `null_sovereign` | Null Sovereign | 3 | 56 | 10 | 2 | 7 | range 6, attack 8 | frozen | yes |
| `obsidian_golem` | Obsidian Golem | 3 | 30 | 7 | 3 | 6 | — | — | — |
| `pyre_tyrant` | Pyre Tyrant | 3 | 44 | 9 | 2 | 6 | range 5, attack 6 | stun | yes |
| `rift_caller` | Rift Caller | 3 | 16 | 5 | 1 | 8 | range 5, attack 4 | — | — |
| `frost_revenant` | Rime Revenant | 3 | 46 | 7 | 1 | 8 | range 7, attack 5 | frozen | yes |

## Field notes

- **Cave Bat** — the fastest thing in the dungeon and the frailest.
  It will reach you first; one solid hit usually ends it. Pack hunter:
  with another bat nearby it flanks you instead of lining up, so thin
  the pack or hold a doorway.
- **Goblin Skirmisher** — the baseline tier-1 melee threat: quick,
  unarmored. Cowardly: at low HP it breaks and flees, fighting only
  when cornered — back it into a dead end to finish it.
- **Slime** — slow and tanky for its tier, and its bite poisons.
  Kite it or carry a cure; don't trade blows.
- **Cultist** — hits hard for tier 2 and its melee stuns, costing you
  your next action. Recovering grants brief stun immunity, so it
  cannot lock you down alone. It keeps 2 tiles away, chanting, and
  strikes only when cornered or while you are stunned/frozen — corner
  it or shoot it.
- **Ember Imp** — a ranged poisoner. Its telegraphed shots poison, so
  breaking line of sight during the aim turn matters twice over.
- **Skeleton Archer** — the longest-ranged regular enemy. Respect the
  aim line; walls are your friend.
- **Thornback Beetle** — a sturdy, well-armored beetle: the tankiest
  thing on its tier. Light hits glance off its spined shell, so bring
  real damage, a bomb, or walk around it.
- **Murk Splitter** — a two-lobed ooze. Killing it bursts it into
  two smaller copies (a third of its HP, weaker, no further split)
  on its tile and a free neighbour; they sit out one turn, so step
  back or finish them before they gather themselves.
- **Venom Viper** — fast, fragile melee poison striker. It must close
  to bite and dies in two hits, but letting it tag you starts the
  poison clock.
- **Aether Warden** — the first boss in the rotation (levels 5, 30,
  55, …). It guards the stairs and seals them until defeated,
  combining telegraphed ranged attacks with poison. Beating it drops
  a reward bundle.
- **Frost Wraith** — tier-3 ranged freezer; its shots (and melee)
  freeze. Damage shatters the ice early, and recovering grants brief
  freeze immunity.
- **Obsidian Golem** — slow, heavily armored, and very hard to kill.
  Bring a real weapon; chip damage barely dents it.
- **Pyre Tyrant** — the second boss in the rotation (levels 10, 35,
  65, …). Slower and harder-hitting
  than the Warden, better armored, and its attacks stun instead of
  poison; the stairs stay sealed until it falls.
- **Rime Revenant** — the third boss in the rotation (levels 15,
  45, 70, …). The longest-ranged boss: its telegraphed frost lance
  freezes, so break line of sight during the aim turn. At half HP
  its gravefrost shell shatters once — poison is shed, it steadies
  against stun/freeze, any held aim breaks, and its attacks rise
  by 2 — so do not spend your last stun bomb crossing the threshold.
- **Gloom Herald** — the fourth boss in the rotation (levels 25,
  50, 75, …). A hooded bell-ringer whose threat is the floor
  itself: every few turns it tolls and marks a few tiles around
  you — your own tile and up to two neighbours — and at the start
  of its next turn the marked tiles erupt. It always leaves one
  tile beside you unmarked, so the answer is simply to move;
  stunning it (or pushing it into a new phase) cancels pending
  marks, like any telegraphed special. The final boss floors
  (20, 40, …) interrupt the rotation without consuming a slot,
  which is why the cycle runs 5, 10, 15, 25, 30, …

- **Bulwark Knight** — slow and armored behind a 10-point shield
  that absorbs damage before HP and blocks status effects until it
  shatters. The shield regrows 1 point per turn after two turns
  without a hit, so keep pressure on it or break it in one push.
- **Rift Caller** — a fragile ranged caster that, every few turns
  at mid range with line of sight, spends its turn tearing a rift
  open and calling a cave bat beside itself (at most two alive, four
  per caller). Close in to force it to fight, or kill it first.
- **Null Sovereign** — the final boss. At depth 20 (and every 20
  after) it holds the boss floor instead of the alternating cycle
  boss, unless the run opted out with `--no-final-boss`. Tankier
  than either cycle boss, with the Warden's long telegraph range
  and freezing hits; the stairs stay sealed until it falls.
- **Champions** — from depth 16, any non-boss, non-elite enemy can
  spawn as a champion (8%, at most two per floor): a `Champion`
  name prefix, a crown marker, HP x2.5 / +3 attack / +1 defense,
  and a guaranteed Greater Health Potion drop. Champions never
  carry an elite affix.


## Adding an enemy

Add an entry to `data/enemies.json` (see `CONTRIBUTING.md` for the
required fields), then add its row to the table above in tier/name
order with a field note. The sync test checks names and stats, so a
row that drifts from the data fails CI.
