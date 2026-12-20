# Balance evidence

Bot matrices from `tools/balance_sim.py --bots` (fair-information
cautious/aggressive auto-players, expedition mode, target depth 15).
Bots play worse than humans — no kiting around corners, no
long-horizon planning — so these numbers compare classes,
difficulties, and tuning changes against each other; they are not
human win-rate predictions. Human playtest evidence outranks bot
evidence for Normal difficulty.

## Balance pass 3 (2026-12-19, base 0.31.0)

The bots learned the systems that shipped since the last matrix:
whirlwind when two or more foes surround the hero (all 8 tiles),
dash to escape telegraphed shots at or below 60% HP and as the
preferred low-HP retreat step (explored tiles only, never onto a
revealed trap), and ward-shrine detours while poisoned, stunned,
or frozen. Future matrices are not directly comparable to
pre-ability-bot numbers.

Mean depth reached, 20 seeds per cell, before -> after the bot
changes (same seeds):

| difficulty | class | cautious | aggressive |
|---|---|---|---|
| story | wanderer | 6.8 -> 7.2 | 4.1 -> 4.1 |
| story | warden | 6.4 -> 6.4 | 4.4 -> 4.3 |
| story | pyromancer | 5.0 -> 5.2 | 2.6 -> 2.6 |
| normal | wanderer | 2.7 -> 3.0 | 2.2 -> 2.3 |
| normal | warden | 2.5 -> 2.6 | 2.4 -> 2.4 |
| normal | pyromancer | 2.7 -> 2.8 | 1.9 -> 1.9 |
| hard | wanderer | 2.0 -> 2.0 | 1.6 -> 1.6 |
| hard | warden | 1.9 -> 1.9 | 1.6 -> 1.8 |
| hard | pyromancer | 2.0 -> 2.1 | 1.4 -> 1.4 |

Ordering is clean (Story > Normal > Hard, cautious >= aggressive),
median Normal cautious depth is 3 for every class, wins are 0%
everywhere, and no run got stuck.

### Tuning applied: Pyromancer 34 -> 36 max HP

Pyromancer remains the weakest cautious class on Story (5.2 vs
7.2/6.4) while matching the others on Normal. A same-seed A/B of
cautious Pyromancer runs (20 seeds per difficulty):

| max HP | story | normal | hard |
|---|---|---|---|
| 34 | 5.15 | 2.80 | 2.15 |
| 36 | 5.30 | 2.90 | 2.20 |

The +2 HP helps slightly everywhere and Pyromancer stays the most
fragile class (36 vs 40/46, defense 1), so it was applied. This
matches the unmerged balance-pass-2 branch's conclusion; whichever
branch merges second can drop its copy of the change.

### Deliberately not changed

- Normal/Hard enemy numbers, descend heal, and potion counts:
  bot median depth 3 on Normal is a bot-skill artifact until a
  human run confirms it. If a human Normal run also stalls around
  depth 3-4, tune healing first (descend heal / potion
  availability), not enemy stats.
- Dash/whirlwind cooldowns (5/8): the ability-aware bots gained
  depth without any cell jumping, so no evidence they are too
  strong or too weak.
- Warden: mid-pack everywhere, no change warranted.
