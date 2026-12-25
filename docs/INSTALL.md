# Installing Aetherfall

Aetherfall needs **Python 3.11 or newer**. The only runtime
dependency is [pygame-ce](https://pyga.me/), installed automatically
by pip.

## Windows (from source)

1. Install Python from [python.org](https://www.python.org/downloads/)
   and tick **"Add python.exe to PATH"** in the installer.
2. Install [Git for Windows](https://git-scm.com/download/win)
   (or download the repo ZIP from GitHub and unzip it).
3. Open **PowerShell** and run:

   ```powershell
   cd $HOME
   git clone https://github.com/Kollok1ng9x/aetherfall.git
   cd aetherfall
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e .
   .\.venv\Scripts\aetherfall.exe --seed 1234
   ```

   `--seed 1234` is optional; without it every run is random.
   Press **F11** in game for fullscreen, **F1** for help.

### Updating

```powershell
cd $HOME\aetherfall
git pull
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\aetherfall.exe --seed 1234
```

Re-running the `pip install` step after a pull picks up any new
dependencies; it is harmless when nothing changed.

### Windows troubleshooting

- **`aetherfall.exe` is not recognized / "no such file"** — you are
  probably not in the `aetherfall` folder, or the virtual
  environment was never created. Re-run the block above from
  `cd $HOME`; the clone must land in `$HOME\aetherfall`.
- **"running scripts is disabled on this system"** when activating
  the venv — you don't need to activate it. Call the executables by
  their full `.\.venv\Scripts\...` paths as shown above.
- **`py` is not recognized** — Python was installed without the
  launcher/PATH option. Reinstall from python.org with
  "Add python.exe to PATH" ticked, then open a new PowerShell.
- **No sound** — check the **M** mute toggle in game first; the
  game also runs silently on purpose if no audio device is found.

## macOS / Linux (from source)

```bash
git clone https://github.com/Kollok1ng9x/aetherfall.git
cd aetherfall
python3 -m venv .venv
./.venv/bin/python -m pip install -e .
./.venv/bin/aetherfall --seed 1234
```

## Standalone executable (no Python needed)

Release builds are single-file executables produced with PyInstaller
(see [RELEASING.md](RELEASING.md)). Download
`aetherfall-<version>-windows.exe` from the GitHub release, put it
anywhere, and double-click it — or run it from a terminal to pass
flags such as `--seed 1234`, `--daily`, or `--help`.

> Windows SmartScreen may warn about an unrecognized app because the
> executable is not code-signed. Choose **More info → Run anyway**
> only if you downloaded it from the project's GitHub releases page.

## Where your data lives

Saves, settings, records, and keybindings are stored under
`~/.aetherfall/` (`C:\Users\<you>\.aetherfall\` on Windows),
regardless of how you installed the game, so updating or switching
between the source and executable builds keeps your progress.
