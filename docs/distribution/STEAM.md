# Steam store draft

Status: **draft only — no Steam page exists, nothing submitted.**
Asset dimensions below are from Valve's Steamworks graphical-assets
documentation as checked 2026-12-19 (the larger sizes introduced
August 2024; old sizes are no longer accepted). **Re-check
Steamworks and download Valve's current templates before exporting
final art** — sizes and rules change.

## Short description (store "about" snippet, ~300 characters max)

> A turn-based tactical roguelite with seeded procedural dungeons.
> Ranged enemies telegraph every shot — break line of sight, manage
> poison/stun/freeze, loot the vault, and face the boss sealing the
> stairs every fifth floor. Three classes, five biomes, daily runs.

Count characters again at submission; keep the telegraph hook.

## Long description (draft)

> **Read the shot before it fires.**
>
> Aetherfall is a turn-based tactical roguelite. Skeleton archers,
> ember imps, and frost wraiths aim for a full turn before
> shooting, drawing a dashed trajectory and countdown over the
> board. Step out of the line, close the distance, shoot first, or
> spend a smoke bomb — death is usually a decision you can point
> to, not a surprise.
>
> **Descend through five biomes.** Stone Crypt, Mossy Depths,
> Ember Halls, Frost Vault, and Aether Deep cycle as you go
> deeper, each with its own palette, ambient particles, and enemy
> mix. Depth events roll on some floors: darkness that shrinks
> your sight, rich veins of bonus loot, haunted floors with
> earlier elites, or quiet floors with fewer enemies.
>
> **Systems that talk to each other.** Poison, regeneration, stun,
> and frozen statuses with documented interactions; spike, snare,
> dart, alarm, and teleport traps you spot before they spring;
> locked-door loot alcoves with guaranteed keys; healing and ward
> shrines; elite enemies that drop potions; data-driven weapons,
> armor, and consumables.
>
> **Bosses seal the stairs.** Every fifth floor, the Aether Warden
> or the Pyre Tyrant guards the way down, with an intro banner and
> a named health bar. Kill it to descend — and to claim its reward.
>
> **Your run, reproducible.** Seeds build identical dungeons for
> everyone; the daily run is the same descent for all players that
> day; your death summary prints the seed to share. Best runs and
> past-run history are kept per difficulty and class.
>
> **Built to be read.** Colorblind-friendly palette, large-text
> high-contrast HUD, reduced motion, effects-intensity and
> animation-speed settings, brightness control, remappable keys,
> and a plain-text log export. Threats read by shape, pattern, and
> words — never color alone.
>
> Aetherfall is open source (MIT) and in early development.

Only claim features in the submitted build. "Early Access" vs.
full release is a maintainer decision; if Early Access, Valve
requires an honest Early Access questionnaire (current state,
planned changes, timeline expectations) — draft that from the
actual roadmap, not aspirations.

## Capsule copy and asset specs

Capsule rules (Steamworks): base capsules carry **only the game's
artwork, name, and official subtitle** — no review quotes, award
laurels, discount text, or feature callouts. The library hero
carries **no text at all**; the library logo is the logotype only.

| Asset | Size (px) | Required | Copy / composition notes |
| --- | --- | --- | --- |
| Header capsule | 920x430 | Yes | "AETHERFALL" logo large; hero + torch glow left or right, dark crypt backdrop. Readable when shrunk. |
| Small capsule | 462x174 | Yes | Logo nearly fills the frame; must stay readable at 184x69 and 120x45. Minimal art behind text. |
| Main capsule | 1232x706 | Yes | Full key-art scene: hero, Warden/Tyrant silhouette, biome hints. Logo legible at carousel size. |
| Vertical capsule | 748x896 | Yes | Portrait key art; hero below, boss looming above, logo top or bottom third. |
| Library capsule | 600x900 | Yes | Portrait cover; centered key art + logo. |
| Library header | 920x430 | Yes | Can reuse header capsule art. |
| Library hero | 3840x1240 PNG | Yes | **No text.** Wide dungeon vista; keep key subjects in the centered safe area. |
| Library logo | 1280 wide and/or 720 tall PNG, transparent | Yes | Logotype only (optional logomark). |
| Page background | 1438x810 | Optional | Subtle, dark, low-contrast so page text stays readable. |
| Screenshots | 1920x1080 minimum, 16:9, at least 5 | Yes | Real gameplay only. See SCREENSHOTS.md for the native-resolution gap and capture plan. |
| Trailer | 1920x1080 recommended | Strongly recommended | Gameplay first seconds; no cinematic-only bait. |

Logo direction: chunky, high-contrast lettering that survives
120x45; a small aether-flame/diamond logomark that also works as
the community/client icon. Palette: deep blue-black stone, warm
torch amber, aether violet accent — matching the in-game look so
the capsule and screenshots agree.

Export checklist per capsule: exact pixel size, logo legibility
checked at smallest display size, no extra text, art depicts only
in-game content, file named by asset (e.g. `header_capsule.png`).

## Tags (suggested, order matters)

Roguelite, Turn-Based Tactics, Dungeon Crawler, Procedural
Generation, Tactical RPG, Roguelike, Singleplayer, Pixel Graphics
(only if it reads true), Open Source is not a standard Steam tag —
skip it there.

## Store feature checklist (claim only what ships)

- [x] Single-player
- [ ] Steam Achievements — only if implemented and tested
- [ ] Steam Cloud — only if save sync is implemented and tested
- [ ] Controller support — only if gamepad support ships
      (keyboard/mouse is the current truth)
- [ ] Languages: English interface; pt-BR lore text exists —
      claim Portuguese only for what is actually translated
- [ ] Family Sharing / Remote Play etc. — default settings,
      decide at submission

## Submission gates (before paying Steam Direct)

- [ ] Packaged build a player can run without installing Python,
      tested clean on each claimed OS.
- [ ] Screenshots at 1920x1080 that honestly represent gameplay
      (see SCREENSHOTS.md — native frame is 1056x848).
- [ ] Capsules exported to the exact sizes above from current
      Steamworks templates.
- [ ] Price, release type (Early Access or not), and date decided.
- [ ] Content survey answered from the actual build.
- [ ] Tax/banking/identity setup done by the maintainer.
- [ ] Support email and community links decided.
