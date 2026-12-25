# Distribution prep

Draft store/press material for Aetherfall, prepared ahead of any
launch decision. **Nothing here has been posted, submitted, or
uploaded anywhere.** These are working drafts to review and edit —
publishing to itch.io, Steam, or anywhere else is a separate,
explicit decision by the maintainer.

Aetherfall is in early development (see the version in
`pyproject.toml` / README) and is open source under the MIT license.
Every claim in these drafts must stay true of the current build:
if a feature is not merged and released, it does not go on a store
page. Re-check feature lists against the README at submission time.

## Contents

- [ITCH_IO.md](ITCH_IO.md) — itch.io page draft: title, tagline,
  descriptions, tags, cover/screenshot specs, upload checklist.
- [STEAM.md](STEAM.md) — Steam store draft: short/long description,
  capsule copy + exact asset dimensions, screenshot rules, tags,
  feature checklist, submission gates.
- [SCREENSHOTS.md](SCREENSHOTS.md) — the shared shot list, honesty
  rules, and how to capture/verify with
  `tools/screenshot_checklist.py`.
- [press-kit/](press-kit/README.md) — press kit folder structure,
  fact sheet, and per-folder asset requirements.

## Decisions still open (do not guess these on a store page)

- [ ] Price: free / pay-what-you-want / fixed price, per store.
- [ ] Release shape: source install vs. packaged builds per OS
      (a store page needs a build a player can just run).
- [ ] Developer/publisher name shown on store pages.
- [ ] Support contact email / community link shown publicly.
- [ ] Whether Steam is pursued at all (Steam Direct fee, review,
      and tax/banking setup are maintainer decisions).
- [ ] Age/content questionnaire answers (violence is abstract,
      turn-based, no gore — answer from the actual build).

## Ground rules for all store copy

1. Screenshots and trailers show the real game, unretouched beyond
   cropping/scaling. No mockups in screenshot slots.
2. No feature claims for unmerged branches.
3. No review quotes, awards, or player counts that do not exist.
4. Capsule/key art may be composed art, but it must not depict
   gameplay, enemies, or modes that are not in the game.
5. Accessibility claims name only what ships (colorblind palette,
   large text, reduced motion, remappable keys, animation speed,
   log export) and say "options", not guarantees.
