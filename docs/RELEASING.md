# Releasing Aetherfall

Checklist for cutting a release. The version lives in four places
that must always agree — `pyproject.toml`,
`src/aetherfall/__init__.py` (`__version__`), the README status
line, and the newest `CHANGELOG.md` entry — enforced by
`test_version_strings_agree` in `tests/test_community_docs.py`.
The PyInstaller artifact name derives from `__version__`, so it
never needs a manual bump.

## Checklist

1. **Version bump**: update `pyproject.toml`,
   `src/aetherfall/__init__.py`, and the README status line to the
   new version; move the CHANGELOG `[Unreleased]` notes under a
   dated `## [X.Y.Z] - YYYY-MM-DD` heading.
2. **Verify**: full test suite, lint, and a headless smoke run.

   ```bash
   ./.venv/bin/python -m pytest
   ./.venv/bin/ruff check src tests
   SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
     ./.venv/bin/aetherfall --version
   ```

3. **Screenshot**: if visuals changed, regenerate the README frame
   with `python tools/render_screenshot.py --seed 35 --steps 23`.
4. **Tag**: `git tag vX.Y.Z` on the release commit and push the tag.
5. **Build executables** on each target OS (PyInstaller does not
   cross-compile — build the Windows `.exe` on Windows):

   ```bash
   pip install -e ".[packaging]"
   pyinstaller packaging/aetherfall.spec
   # -> dist/aetherfall-X.Y.Z-windows.exe  (or -linux / -darwin)
   ```

   Smoke-test the artifact before uploading: launch it, start a
   run, confirm enemies/items load from the bundled `data/` and
   sound effects play, then quit.
6. **GitHub release**: create the release from the tag, paste the
   template below, and attach the executable(s). The categories in
   `.github/release.yml` group the auto-generated notes by label.

## Release notes template

```markdown
## Aetherfall vX.Y.Z

<One or two sentences: what this release is about.>

### Highlights

- <Player-facing change, in plain language>
- <Player-facing change>

### Fixes

- <Bug fix>

### Download

- **Windows**: `aetherfall-X.Y.Z-windows.exe` — single file, no
  Python needed. SmartScreen may warn because the build is
  unsigned; choose **More info → Run anyway**.
- **From source** (any OS, Python 3.11+): see
  [docs/INSTALL.md](https://github.com/Kollok1ng9x/aetherfall/blob/main/docs/INSTALL.md).

Saves and settings in `~/.aetherfall/` carry over from previous
versions.

**Full changelog**:
https://github.com/Kollok1ng9x/aetherfall/blob/main/CHANGELOG.md
```
