# Profile sync (cloud-save-ready bundle)

Aetherfall's local state lives in small JSON files under
`~/.aetherfall/`. The profile bundle packs whichever of them exist
into **one checksummed JSON file** you can copy through any sync
folder (Dropbox, iCloud, Syncthing, a USB stick) and import on
another machine. There is no account and no network code: a future
Steam Cloud / itch.io sync only has to move this one file.

## Quick start

```sh
# On the machine you played on:
aetherfall --export-profile            # writes ~/.aetherfall/profile-bundle.json

# Copy that file to the other machine, then:
aetherfall --verify-profile profile-bundle.json   # optional checksum check
aetherfall --import-profile profile-bundle.json
```

Or in game: press **F8** (menu or in game) for the sync overlay —
**1** exports, **2** imports after a confirming second press.

Point the bundle at a synced folder so export/import is the whole
flow:

```sh
export AETHERFALL_PROFILE_BUNDLE="$HOME/Dropbox/aetherfall/profile-bundle.json"
```

## What is in the bundle

Only known profile files, and only the ones that exist:

| Bundle key        | File                   | Override env var          |
| ----------------- | ---------------------- | ------------------------- |
| `savegame`        | `savegame.json`        | `AETHERFALL_SAVE_PATH`    |
| `savegame_slot2`  | `savegame-slot2.json`  | (beside the save)         |
| `savegame_slot3`  | `savegame-slot3.json`  | (beside the save)         |
| `records`         | `records.json`         | `AETHERFALL_RECORDS`      |
| `history`         | `history.json`         | `AETHERFALL_HISTORY`      |
| `settings`        | `settings.json`        | `AETHERFALL_SETTINGS`     |
| `keybindings`     | `keybindings.json`     | `AETHERFALL_KEYBINDINGS`  |
| `profile`         | `profile.json`         | `AETHERFALL_PROFILE`      |
| `leaderboard`     | `leaderboard.json`     | `AETHERFALL_LEADERBOARD`  |
| `speedrun`        | `speedrun.json`        | `AETHERFALL_SPEEDRUN`     |
| `arena`           | `arena.json`           | `AETHERFALL_ARENA_RECORDS`|

Files for systems that have not landed yet are simply absent until
they exist, so bundles stay forward-compatible. Each entry carries
the SHA-256 and byte length of its canonical JSON encoding, and the
bundle carries a manifest checksum over all entries.

## Safety rules

- **Allowlist only.** A bundle naming an unknown file (or any path)
  is rejected; importing can never write outside the known profile
  files.
- **Verify before writing.** Import checks the format, version,
  every checksum, and the size caps (4 MiB per file, 16 MiB total)
  before touching the disk. A corrupt or tampered bundle changes
  nothing.
- **No deletions.** Import replaces only the files present in the
  bundle; local files it does not mention are left alone.
- **Backups + rollback.** Each overwritten file is first copied to
  `<name>.pre-import.bak` beside it, writes are atomic, and a
  failure part-way rolls the already-replaced files back.
- **Corrupt local files stop export.** A present-but-unreadable
  profile file is reported by name instead of being silently
  dropped from the bundle.

Imported records/history show immediately in game; imported
settings and keybindings apply on the next launch; an imported run
save is picked up by the usual load key (F9).

## Format

```json
{
  "format": "aetherfall-profile-bundle",
  "version": 1,
  "exported_at": "2026-12-19T20:52:03+00:00",
  "app_version": "0.28.0",
  "checksum": "<sha256 of the file manifest>",
  "files": {
    "records": {
      "sha256": "<sha256 of the canonical content>",
      "bytes": 123,
      "content": { "...": "the records.json object" }
    }
  }
}
```

The implementation is `src/aetherfall/core/profile_bundle.py`
(headless, no pygame); the F8 overlay and CLI flags live in
`main.py`.
