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
  turn, never an extra attack), Armored (+2 defense), or Explosive
  (its corpse bursts on the marked tiles 2 turns after death) —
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
| `skeleton_archer` | Skeleton Archer | 2 | 12 | 6 | 1 | 9 | range 6, attack 6 | — | — |
| `venom_viper` | Venom Viper | 2 | 11 | 5 | 0 | 14 | — | poison | — |
| `aether_warden` | Aether Warden | 3 | 48 | 8 | 1 | 7 | range 6, attack 7 | poison | yes |
| `frost_wraith` | Frost Wraith | 3 | 18 | 6 | 1 | 9 | range 5, attack 5 | frozen | — |
| `obsidian_golem` | Obsidian Golem | 3 | 30 | 7 | 3 | 6 | — | — | — |
| `pyre_tyrant` | Pyre Tyrant | 3 | 44 | 9 | 2 | 6 | range 5, attack 6 | stun | yes |

## Field notes

- **Cave Bat** — the fastest thing in the dungeon and the frailest.
  It will reach you first; one solid hit usually ends it.
- **Goblin Skirmisher** — the baseline tier-1 melee threat: quick,
  unarmored, no tricks.
- **Slime** — slow and tanky for its tier, and its bite poisons.
  Kite it or carry a cure; don't trade blows.
- **Cultist** — hits hard for tier 2 and its melee stuns, costing you
  your next action. Recovering grants brief stun immunity, so it
  cannot lock you down alone.
- **Ember Imp** — a ranged poisoner. Its telegraphed shots poison, so
  breaking line of sight during the aim turn matters twice over.
- **Skeleton Archer** — the longest-ranged regular enemy. Respect the
  aim line; walls are your friend.
- **Venom Viper** — fast, fragile melee poison striker. It must close
  to bite and dies in two hits, but letting it tag you starts the
  poison clock.
- **Aether Warden** — the boss. It guards the stairs on alternating boss floors (every fifth
  level) and seals them until defeated, combining telegraphed ranged
  attacks with poison. Beating it drops a reward bundle.
- **Frost Wraith** — tier-3 ranged freezer; its shots (and melee)
  freeze. Damage shatters the ice early, and recovering grants brief
  freeze immunity.
- **Obsidian Golem** — slow, heavily armored, and very hard to kill.
  Bring a real weapon; chip damage barely dents it.
- **Pyre Tyrant** — the second boss, alternating with the Aether
  Warden on boss floors (every fifth level). Slower and harder-hitting
  than the Warden, better armored, and its attacks stun instead of
  poison; the stairs stay sealed until it falls.

## Adding an enemy

Add an entry to `data/enemies.json` (see `CONTRIBUTING.md` for the
required fields), then add its row to the table above in tier/name
order with a field note. The sync test checks names and stats, so a
row that drifts from the data fails CI.
