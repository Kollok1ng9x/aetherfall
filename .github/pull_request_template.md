<!--
Thanks for contributing to Aetherfall! Small, focused PRs are easiest
to review. If this is your first PR here, welcome — ask questions in
the PR if anything is unclear, that's expected and fine.
-->

## What and why

<!-- What does this change, and why? One or two sentences is fine. -->

## Linked issue

<!--
Link the issue this addresses, e.g. "Closes #123".
If you claimed a good first issue, this PR is yours under the 7-day
claim reservation (see CONTRIBUTING.md) — no one else will race you.
No issue yet? Say so here; for anything beyond a tiny fix, opening an
issue first helps avoid duplicated work.
-->

## Tests run

<!-- Tick what you ran, and paste anything surprising. -->

- [ ] `pytest -q`
- [ ] `ruff check src tests tools`
- [ ] Played the game / ran it headlessly to check the change
      (`aetherfall --seed 1234`, or the dummy-SDL smoke in
      CONTRIBUTING.md)

## Screenshots

<!--
Required for visual changes (sprites, lighting, HUD, overlays):
attach before/after screenshots. `python tools/render_screenshot.py`
renders a deterministic frame headlessly if you need one.
Delete this section if the change is not visual.
-->

## Checklist

- [ ] The headless core stays headless: nothing under
      `src/aetherfall/core/` imports `pygame`.
- [ ] New content (enemies, items, effects, traps) goes in the JSON
      data files under `data/`, not in engine code, unless the issue
      says otherwise.
- [ ] New core behavior has tests; existing tests still pass.
- [ ] Save format and seed determinism are unchanged, or the change
      is called out above with a migration/compatibility note.
- [ ] README / CHANGELOG / docs updated if behavior or controls
      changed.
- [ ] I followed the
      [Code of Conduct](https://github.com/Kollok1ng9x/aetherfall/blob/main/CODE_OF_CONDUCT.md)
      in this PR and its discussion.
