# Developer tools

Opt-in only. Nothing here is reachable in a normal launch, dev
state is never saved in a run, and rules never read it — a save
made with the tools on loads identically with them off.

## Debug overlay (in game)

```bash
aetherfall --dev-tools            # or: python -m aetherfall.main --dev-tools
```

**F8** opens/closes the debug overlay (free action, works on the
menu, in seed entry, in game, and over other overlays; Esc also
closes, other overlay keys switch). It shows the seed derivation
(seed / depth / level seed / biome / depth event), hero state,
spawn counts by key, and the presentation settings — the facts a
bug report needs to reproduce a floor. Without `--dev-tools`, F8
does nothing and the overlay cannot be opened.

## Seed inspector (CLI, print-and-exit)

```bash
aetherfall --seed 1234 --inspect-seed          # depths 1-10
aetherfall --seed 1234 --inspect-seed 1,5,10   # or a single depth: 5
python tools/dev_tools.py seed 1234 --depths 1-10 --json
```

Per floor: level seed (`seed + (depth - 1) * 7919`), biome,
depth event, boss-floor flag, and the RNG stream map (each system
rolls at a fixed offset from the level seed: +0 layout, +1
enemies, +2 items, +3 traps, +4 elites, +5 locked door, +6/+7
shrines, +8 pillars, +9 vault, +10 decor, +11 merchant
reserved, +12 depth event, +13 quiet removals, +14 rich-veins
bonus items, +15 elite affixes). Biome and event are pure
functions of seed + depth, so the inspector is exact; layout and
spawns also depend on difficulty, which is the spawn tester's
job. Depth specs accept `5`, `1,5,10`, `1-10`, and mixes,
capped at depth 200.

## Spawn tester (CLI, print-and-exit)

```bash
aetherfall --seed 1234 --test-spawns 1-15
aetherfall --seed 1234 --test-spawns --difficulty hard --class warden
python tools/dev_tools.py spawns 1234 --depths 1-15 --json
python tools/dev_tools.py templates   # spawnable enemy/item keys
```

Generates each floor through the real `Game` path (headless, no
saves/records/settings touched), prints spawn counts (the tools
script also lists every enemy with position/HP/attack), and
checks the spawn invariants: hero/stairs/enemies/items/traps/
shrines on floor tiles, no two living combatants sharing a tile,
exactly one boss on boss floors and none elsewhere, and stairs
reachable on foot. Exit code is 0 when every floor is clean, 1
on any invariant failure (so it can gate a generation change),
and 2 for a bad depth spec.

## Where it lives

- `src/aetherfall/core/dev_tools.py` — pure derivation/report
  helpers (no pygame), shared by the overlay and both CLIs.
- `Game.debug_lines()` / `check_floor_spawns()` /
  `dev_cli_report()` in `src/aetherfall/main.py`.
- `tools/dev_tools.py` — the standalone CLI above.
