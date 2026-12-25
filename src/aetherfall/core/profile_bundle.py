"""Cloud-save-ready profile bundle: one JSON file for a whole profile.

Aetherfall keeps its local state in a handful of small JSON files
under ``~/.aetherfall/`` (the run save, best-run records, past-runs
history, settings, keybindings, and — as those systems land — the
meta profile, leaderboard, speedrun PBs, and arena best).  This
module packs whichever of those files exist into a single portable
bundle::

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
          "content": { ...the records.json object... }
        }
      }
    }

The bundle is the sync unit: copy it through any file-sync service,
USB stick, or email attachment and import it on another machine.
There is deliberately no network code and no external service here —
a future Steam Cloud / itch.io sync only has to move this one file.

Safety rules, because importing overwrites a player's profile:

- Only an allowlist of logical file keys is ever read or written;
  a bundle naming anything else (or a path) is rejected, so a
  bundle can never write outside the known profile files.
- Every file carries the SHA-256 and byte length of its canonical
  JSON encoding, and the bundle carries a manifest checksum over
  those entries.  Import verifies the whole bundle *before*
  touching the disk; a tampered or truncated bundle changes
  nothing.
- Import replaces only the files present in the bundle; local
  files the bundle does not mention are left alone (never deleted).
- Each overwritten file is first copied to ``<name>.pre-import.bak``
  beside it, writes are atomic (temp file, then replace), and a
  failure part-way rolls the already-replaced files back.
- Sizes are capped (4 MiB per file, 16 MiB total — real profile
  files are kilobytes), duplicate JSON keys and non-finite numbers
  are rejected, and deeply nested JSON fails with a readable error
  instead of a crash.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BUNDLE_FORMAT = "aetherfall-profile-bundle"
BUNDLE_VERSION = 1
BUNDLE_FILENAME = "profile-bundle.json"
BACKUP_SUFFIX = ".pre-import.bak"

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024
# A bundle pretty-prints its contents, so allow headroom over the
# canonical total before refusing to read it into memory.
MAX_BUNDLE_BYTES = 32 * 1024 * 1024


class ProfileBundleError(ValueError):
    """A bundle (or a profile file) cannot be exported/imported."""


@dataclass(frozen=True)
class ProfileFileSpec:
    """One known profile file: logical key, filename, env override."""

    key: str
    filename: str
    env_var: str | None
    label: str


# Canonical order: bundles list files in this order, and import
# writes in this order, so reports are deterministic.  The last
# four files belong to systems that may not have landed yet; they
# are simply absent until they exist, which is exactly how the
# bundle stays forward-compatible as new profile files appear.
PROFILE_FILES: tuple[ProfileFileSpec, ...] = (
    ProfileFileSpec(
        "savegame", "savegame.json", "AETHERFALL_SAVE_PATH", "run save"
    ),
    ProfileFileSpec(
        "savegame_slot2", "savegame-slot2.json", None, "run save (slot 2)"
    ),
    ProfileFileSpec(
        "savegame_slot3", "savegame-slot3.json", None, "run save (slot 3)"
    ),
    ProfileFileSpec(
        "records", "records.json", "AETHERFALL_RECORDS", "best-run records"
    ),
    ProfileFileSpec(
        "history", "history.json", "AETHERFALL_HISTORY", "past-runs history"
    ),
    ProfileFileSpec(
        "settings", "settings.json", "AETHERFALL_SETTINGS", "settings"
    ),
    ProfileFileSpec(
        "keybindings",
        "keybindings.json",
        "AETHERFALL_KEYBINDINGS",
        "keybindings",
    ),
    ProfileFileSpec(
        "profile", "profile.json", "AETHERFALL_PROFILE", "meta profile"
    ),
    ProfileFileSpec(
        "leaderboard",
        "leaderboard.json",
        "AETHERFALL_LEADERBOARD",
        "leaderboard",
    ),
    ProfileFileSpec(
        "speedrun", "speedrun.json", "AETHERFALL_SPEEDRUN", "speedrun PBs"
    ),
    ProfileFileSpec(
        "arena", "arena.json", "AETHERFALL_ARENA_RECORDS", "arena best"
    ),
)

PROFILE_FILE_KEYS: tuple[str, ...] = tuple(
    spec.key for spec in PROFILE_FILES
)
_SPECS_BY_KEY = {spec.key: spec for spec in PROFILE_FILES}


@dataclass(frozen=True)
class BundleReport:
    """Outcome of an export, import, or verify."""

    action: str  # "exported" / "imported" / "verified"
    bundle_path: Path
    files: tuple[str, ...]  # logical keys, canonical order
    checksum: str
    exported_at: str | None = None
    backups: tuple[Path, ...] = ()

    def describe(self) -> str:
        """One-line human summary for the CLI and the game log."""
        names = ", ".join(self.files) if self.files else "no files"
        return (
            f"Profile bundle {self.action}: {self.bundle_path} "
            f"({len(self.files)} file(s): {names})."
        )


def default_profile_dir() -> Path:
    """Where profile files live when no override names them."""
    return Path.home() / ".aetherfall"


def default_bundle_path() -> Path:
    """Where the menu/CLI bundle lives, overridable for sync folders.

    Point ``$AETHERFALL_PROFILE_BUNDLE`` at a file inside a synced
    folder (Dropbox, iCloud, Syncthing, ...) and export/import
    become the whole cloud-save flow.
    """
    override = os.environ.get("AETHERFALL_PROFILE_BUNDLE")
    if override:
        return Path(override)
    return default_profile_dir() / BUNDLE_FILENAME


def default_profile_paths() -> dict[str, Path]:
    """Logical key -> profile file path, honoring env overrides.

    Save slots 2/3 always sit beside the (possibly overridden)
    slot-1 save path, matching how the save-slot system names them.
    """
    paths: dict[str, Path] = {}
    for spec in PROFILE_FILES:
        override = os.environ.get(spec.env_var) if spec.env_var else None
        paths[spec.key] = (
            Path(override)
            if override
            else default_profile_dir() / spec.filename
        )
    save_dir = paths["savegame"].parent
    for key in ("savegame_slot2", "savegame_slot3"):
        paths[key] = save_dir / _SPECS_BY_KEY[key].filename
    return paths


def canonical_json_bytes(content: object) -> bytes:
    """Deterministic JSON encoding checksums are computed over."""
    try:
        text = json.dumps(
            content,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError) as error:
        raise ProfileBundleError(
            f"Profile content is not plain JSON data: {error}."
        ) from None
    return text.encode("utf-8")


def content_checksum(content: object) -> str:
    """SHA-256 hex digest of a file content's canonical encoding."""
    return hashlib.sha256(canonical_json_bytes(content)).hexdigest()


def _manifest_checksum(files: dict) -> str:
    manifest = {
        key: {"sha256": entry["sha256"], "bytes": entry["bytes"]}
        for key, entry in files.items()
    }
    return hashlib.sha256(canonical_json_bytes(manifest)).hexdigest()


def _loads_strict(text: str, what: str) -> object:
    """Parse JSON, rejecting duplicates/non-finite/deep nesting."""

    def no_duplicates(pairs: list) -> dict:
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate key {key!r}")
            result[key] = value
        return result

    def no_constants(name: str) -> object:
        raise ValueError(f"non-finite number {name}")

    try:
        return json.loads(
            text,
            object_pairs_hook=no_duplicates,
            parse_constant=no_constants,
        )
    except json.JSONDecodeError as error:
        raise ProfileBundleError(
            f"{what} is not valid JSON: {error.msg}."
        ) from None
    except RecursionError:
        raise ProfileBundleError(
            f"{what} is nested too deeply to be a profile file."
        ) from None
    except ValueError as error:
        raise ProfileBundleError(f"{what} is not valid JSON: {error}.") from None


def _read_profile_file(key: str, path: Path) -> dict | None:
    """Parsed content of one profile file, or None when absent.

    A present-but-corrupt file is an error, never silently skipped:
    exporting a bundle that quietly dropped the player's save would
    be worse than refusing to export.
    """
    spec = _SPECS_BY_KEY[key]
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ProfileBundleError(
            f"Could not read {spec.label} ({path}): "
            f"{error.strerror or error}."
        ) from None
    if size > MAX_FILE_BYTES:
        raise ProfileBundleError(
            f"{spec.label} ({path}) is too large to bundle "
            f"({size} bytes; limit {MAX_FILE_BYTES})."
        )
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        raise ProfileBundleError(
            f"{spec.label} ({path}) is not valid UTF-8 text."
        ) from None
    except OSError as error:
        raise ProfileBundleError(
            f"Could not read {spec.label} ({path}): "
            f"{error.strerror or error}."
        ) from None
    content = _loads_strict(text, f"{spec.label} ({path})")
    if not isinstance(content, dict):
        raise ProfileBundleError(
            f"{spec.label} ({path}) must contain a JSON object."
        )
    return content


def _resolved(path: Path) -> Path:
    return Path(path).expanduser().resolve(strict=False)


def _check_distinct_paths(
    paths: dict[str, Path], keys: tuple[str, ...], what: str
) -> None:
    seen: dict[Path, str] = {}
    for key in keys:
        resolved = _resolved(paths[key])
        if resolved in seen:
            raise ProfileBundleError(
                f"{what}: '{seen[resolved]}' and '{key}' both point "
                f"at {resolved}; refusing to guess which wins."
            )
        seen[resolved] = key


def build_bundle_data(
    paths: dict[str, Path] | None = None,
    *,
    app_version: str | None = None,
    exported_at: str | None = None,
) -> dict:
    """Bundle mapping for the profile files that currently exist."""
    targets = default_profile_paths() if paths is None else paths
    unknown = sorted(set(targets) - set(PROFILE_FILE_KEYS))
    if unknown:
        raise ProfileBundleError(
            "Unknown profile file key(s): " + ", ".join(unknown) + "."
        )
    files: dict[str, dict] = {}
    total = 0
    for key in PROFILE_FILE_KEYS:
        if key not in targets:
            continue
        content = _read_profile_file(key, Path(targets[key]))
        if content is None:
            continue
        encoded = canonical_json_bytes(content)
        if len(encoded) > MAX_FILE_BYTES:
            raise ProfileBundleError(
                f"{_SPECS_BY_KEY[key].label} is too large to bundle "
                f"({len(encoded)} bytes; limit {MAX_FILE_BYTES})."
            )
        total += len(encoded)
        if total > MAX_TOTAL_BYTES:
            raise ProfileBundleError(
                "Profile files are too large to bundle together "
                f"(limit {MAX_TOTAL_BYTES} bytes)."
            )
        files[key] = {
            "sha256": hashlib.sha256(encoded).hexdigest(),
            "bytes": len(encoded),
            "content": content,
        }
    if not files:
        raise ProfileBundleError(
            "No profile files found to export; play a run (or save "
            "once) first so there is something to bundle."
        )
    _check_distinct_paths(targets, tuple(files), "Cannot export")
    data: dict = {
        "format": BUNDLE_FORMAT,
        "version": BUNDLE_VERSION,
        "exported_at": exported_at
        or datetime.now(UTC).isoformat(timespec="seconds"),
        "checksum": _manifest_checksum(files),
        "files": files,
    }
    if app_version:
        data["app_version"] = app_version
    return data


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def export_profile_bundle(
    destination: Path | None = None,
    paths: dict[str, Path] | None = None,
    *,
    app_version: str | None = None,
    exported_at: str | None = None,
) -> BundleReport:
    """Write the current profile files to one bundle JSON file."""
    target = default_bundle_path() if destination is None else Path(destination)
    targets = default_profile_paths() if paths is None else paths
    data = build_bundle_data(
        targets, app_version=app_version, exported_at=exported_at
    )
    resolved_target = _resolved(target)
    for key in data["files"]:
        if _resolved(Path(targets[key])) == resolved_target:
            raise ProfileBundleError(
                f"Bundle destination {target} is the "
                f"{_SPECS_BY_KEY[key].label} file itself; choose a "
                "different bundle path."
            )
    payload = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )
    try:
        _atomic_write(target, payload)
    except OSError as error:
        raise ProfileBundleError(
            f"Could not write profile bundle {target}: "
            f"{error.strerror or error}."
        ) from None
    return BundleReport(
        action="exported",
        bundle_path=target,
        files=tuple(key for key in PROFILE_FILE_KEYS if key in data["files"]),
        checksum=data["checksum"],
        exported_at=data["exported_at"],
    )


def _is_hex_digest(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def validate_bundle_data(data: object) -> dict:
    """Verify a parsed bundle end to end; return it or raise.

    Checks the format/version, the allowlist, every file's size and
    SHA-256 against its content, the size caps, and the manifest
    checksum.  Nothing is written anywhere by this function.
    """
    if not isinstance(data, dict):
        raise ProfileBundleError("Profile bundle must be a JSON object.")
    if data.get("format") != BUNDLE_FORMAT:
        raise ProfileBundleError(
            "Not an Aetherfall profile bundle "
            f"(format is {data.get('format')!r})."
        )
    version = data.get("version")
    if version != BUNDLE_VERSION or isinstance(version, bool):
        raise ProfileBundleError(
            f"Unsupported profile bundle version: {version!r} "
            f"(this build reads version {BUNDLE_VERSION})."
        )
    exported_at = data.get("exported_at")
    if exported_at is not None and not isinstance(exported_at, str):
        raise ProfileBundleError("Bundle 'exported_at' must be text.")
    app_version = data.get("app_version")
    if app_version is not None and not isinstance(app_version, str):
        raise ProfileBundleError("Bundle 'app_version' must be text.")
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        raise ProfileBundleError("Profile bundle contains no files.")
    unknown = sorted(set(files) - set(PROFILE_FILE_KEYS))
    if unknown:
        raise ProfileBundleError(
            "Profile bundle names unknown file(s): "
            + ", ".join(unknown)
            + "; refusing to import."
        )
    total = 0
    for key, entry in files.items():
        label = _SPECS_BY_KEY[key].label
        if not isinstance(entry, dict):
            raise ProfileBundleError(
                f"Bundle entry '{key}' ({label}) must be an object."
            )
        content = entry.get("content")
        if not isinstance(content, dict):
            raise ProfileBundleError(
                f"Bundle entry '{key}' ({label}) content must be a "
                "JSON object."
            )
        encoded = canonical_json_bytes(content)
        size = entry.get("bytes")
        if (
            not isinstance(size, int)
            or isinstance(size, bool)
            or size != len(encoded)
        ):
            raise ProfileBundleError(
                f"Bundle entry '{key}' ({label}) size does not match "
                "its content; the bundle is corrupt or tampered with."
            )
        if len(encoded) > MAX_FILE_BYTES:
            raise ProfileBundleError(
                f"Bundle entry '{key}' ({label}) is too large "
                f"({len(encoded)} bytes; limit {MAX_FILE_BYTES})."
            )
        total += len(encoded)
        if total > MAX_TOTAL_BYTES:
            raise ProfileBundleError(
                "Profile bundle is too large to import "
                f"(limit {MAX_TOTAL_BYTES} bytes of content)."
            )
        digest = entry.get("sha256")
        if not _is_hex_digest(digest) or digest != hashlib.sha256(
            encoded
        ).hexdigest():
            raise ProfileBundleError(
                f"Bundle entry '{key}' ({label}) checksum does not "
                "match its content; the bundle is corrupt or "
                "tampered with."
            )
    checksum = data.get("checksum")
    if not _is_hex_digest(checksum) or checksum != _manifest_checksum(files):
        raise ProfileBundleError(
            "Profile bundle manifest checksum does not match its "
            "files; the bundle is corrupt or tampered with."
        )
    return data


def load_profile_bundle(source: Path | None = None) -> dict:
    """Read and fully verify a bundle file; write nothing."""
    target = default_bundle_path() if source is None else Path(source)
    try:
        size = target.stat().st_size
    except FileNotFoundError:
        raise ProfileBundleError(
            f"No profile bundle found at {target}; export one first."
        ) from None
    except OSError as error:
        raise ProfileBundleError(
            f"Could not read profile bundle {target}: "
            f"{error.strerror or error}."
        ) from None
    if size > MAX_BUNDLE_BYTES:
        raise ProfileBundleError(
            f"Profile bundle {target} is too large "
            f"({size} bytes; limit {MAX_BUNDLE_BYTES})."
        )
    try:
        text = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ProfileBundleError(
            f"Profile bundle {target} is not valid UTF-8 text."
        ) from None
    except OSError as error:
        raise ProfileBundleError(
            f"Could not read profile bundle {target}: "
            f"{error.strerror or error}."
        ) from None
    return validate_bundle_data(
        _loads_strict(text, f"Profile bundle {target}")
    )


def verify_profile_bundle(source: Path | None = None) -> BundleReport:
    """Verify a bundle's checksums without importing it."""
    target = default_bundle_path() if source is None else Path(source)
    data = load_profile_bundle(target)
    return BundleReport(
        action="verified",
        bundle_path=target,
        files=tuple(
            key for key in PROFILE_FILE_KEYS if key in data["files"]
        ),
        checksum=data["checksum"],
        exported_at=data.get("exported_at"),
    )


def import_profile_bundle(
    source: Path | None = None,
    paths: dict[str, Path] | None = None,
) -> BundleReport:
    """Replace the bundled profile files with the bundle's contents.

    The bundle is verified completely before any write.  Files the
    bundle does not mention are untouched.  Overwritten files are
    backed up to ``<name>.pre-import.bak`` first, and a failure
    part-way rolls back the files already replaced.
    """
    target = default_bundle_path() if source is None else Path(source)
    targets = default_profile_paths() if paths is None else paths
    unknown = sorted(set(targets) - set(PROFILE_FILE_KEYS))
    if unknown:
        raise ProfileBundleError(
            "Unknown profile file key(s): " + ", ".join(unknown) + "."
        )
    data = load_profile_bundle(target)
    keys = tuple(key for key in PROFILE_FILE_KEYS if key in data["files"])
    missing = [key for key in keys if key not in targets]
    if missing:
        raise ProfileBundleError(
            "No destination path known for: " + ", ".join(missing) + "."
        )
    _check_distinct_paths(targets, keys, "Cannot import")
    resolved_source = _resolved(target)
    for key in keys:
        if _resolved(Path(targets[key])) == resolved_source:
            raise ProfileBundleError(
                f"Profile bundle {target} is the "
                f"{_SPECS_BY_KEY[key].label} file itself; refusing "
                "to import it over itself."
            )

    # Stage every payload and snapshot every original before the
    # first replace, so a failure cannot leave a half-imported
    # profile behind.
    payloads: dict[str, bytes] = {}
    originals: dict[str, bytes | None] = {}
    backups: list[Path] = []
    for key in keys:
        content = data["files"][key]["content"]
        payloads[key] = (
            json.dumps(content, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")
        destination = Path(targets[key])
        try:
            originals[key] = destination.read_bytes()
        except FileNotFoundError:
            originals[key] = None
        except OSError as error:
            raise ProfileBundleError(
                f"Could not read current "
                f"{_SPECS_BY_KEY[key].label} ({destination}): "
                f"{error.strerror or error}."
            ) from None

    replaced: list[str] = []
    try:
        for key in keys:
            original = originals[key]
            if original is not None and original != payloads[key]:
                destination = Path(targets[key])
                backup = destination.with_name(
                    destination.name + BACKUP_SUFFIX
                )
                _atomic_write(backup, original)
                backups.append(backup)
        for key in keys:
            if originals[key] == payloads[key]:
                continue  # already identical; leave mtime/backups alone
            _atomic_write(Path(targets[key]), payloads[key])
            replaced.append(key)
    except OSError as error:
        rollback_errors = []
        for key in replaced:
            destination = Path(targets[key])
            try:
                if originals[key] is None:
                    destination.unlink(missing_ok=True)
                else:
                    _atomic_write(destination, originals[key])  # type: ignore[arg-type]
            except OSError as rollback_error:
                rollback_errors.append(
                    f"{key}: {rollback_error.strerror or rollback_error}"
                )
        message = (
            "Profile import failed part-way and was rolled back: "
            f"{error.strerror or error}."
        )
        if rollback_errors:
            message += (
                " Rollback also failed for "
                + "; ".join(rollback_errors)
                + f"; pre-import backups ({BACKUP_SUFFIX}) hold the "
                "originals."
            )
        raise ProfileBundleError(message) from None
    return BundleReport(
        action="imported",
        bundle_path=target,
        files=keys,
        checksum=data["checksum"],
        exported_at=data.get("exported_at"),
        backups=tuple(backups),
    )
