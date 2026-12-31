"""Save-format migrations, backup rotation, and recovery prompt data.

This module is the framework around the run save in
:mod:`aetherfall.core.savegame`:

* **Versioned upgrades** -- ``MIGRATIONS`` maps each supported save
  version to the one-step function that upgrades it to the next
  version.  Loading walks the chain (v1 -> v2 -> ...) on a deep copy,
  so a caller's data is never mutated and a failed migration never
  half-upgrades a save.  Future format changes add one step here
  instead of teaching the loader about every historical shape.
* **Backup rotation** -- every save first rotates the previous file
  to ``<name>.bak1`` (older backups shift to ``.bak2``/``.bak3``).
  A previous file that is not even a recognizable save envelope is
  quarantined to ``<name>.corrupt`` instead, so saving over a corrupt
  file never pushes the last good backup out of the rotation.
* **Corruption recovery prompt data** -- when the current save cannot
  be loaded, :func:`build_save_recovery_prompt` inspects the current
  file and its backups and returns plain data (candidates, options,
  wording) that a UI can render as a prompt.  Nothing here loads a
  backup silently: recovering an older run is always an explicit
  choice, and inspecting files never writes to them.

Candidate inspection is honest about depth: without a ``validator``
callback a candidate is only checked as a save *envelope* (readable
JSON, right format, migratable version) and is marked unvalidated.
``Game`` passes its full loader as the validator, so prompt options
it offers are saves that really load.
"""

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from aetherfall.core.savegame import (
    SAVE_FORMAT,
    SAVE_VERSION,
    JsonObject,
    SaveError,
)

MIN_SUPPORTED_SAVE_VERSION = 1
BACKUP_COUNT = 3
# Mirrors the loader's refusal limit: real saves are ~15 KB.
MAX_SAVE_BYTES = 4 * 1024 * 1024

MigrationFunction = Callable[[JsonObject], JsonObject]
SaveValidator = Callable[[JsonObject], object]


# -- versioned upgrades ----------------------------------------------------


@dataclass(frozen=True)
class MigrationStep:
    """One link in the upgrade chain, described for reports/prompts."""

    from_version: int
    to_version: int
    name: str
    description: str


@dataclass(frozen=True)
class MigrationResult:
    """Migrated save data plus where it came from."""

    data: JsonObject
    from_version: int
    to_version: int
    steps: tuple[MigrationStep, ...] = ()

    @property
    def migrated(self) -> bool:
        return bool(self.steps)

    def summary(self) -> str:
        if not self.steps:
            return f"Save is already version {self.to_version}."
        chain = " -> ".join(
            [str(self.from_version)]
            + [str(step.to_version) for step in self.steps]
        )
        return f"Save migrated {chain}."


def _set_defaults(target: object, defaults: JsonObject) -> None:
    """Fill missing keys only; wrong types stay for the loader to reject."""
    if isinstance(target, dict):
        for key, value in defaults.items():
            target.setdefault(key, copy.deepcopy(value))


def _status_defaults(status: object) -> None:
    _set_defaults(
        status,
        {
            "damage_per_turn": 0,
            "healing_per_turn": 0,
            "skips_turn": False,
            "breaks_on_damage": False,
        },
    )


def _fighter_defaults(fighter: object) -> None:
    _set_defaults(
        fighter,
        {
            "key": "",
            "ranged_range": 0,
            "ranged_attack": None,
            "inflicts_status": None,
            "statuses": [],
            "aiming": False,
            "alerted_turns": 0,
            "is_boss": False,
            "is_elite": False,
            "elite_drop": "",
            "elite_drop_claimed": False,
            "elite_affix": "",
            "affix_marker": "",
            "affix_drain_fraction": 0.0,
            "affix_thorns_damage": 0,
            "affix_thorns_fraction": 0.0,
            "affix_thorns_cap": 0,
            "affix_extra_steps": 0,
            "affix_blast_damage": 0,
            "affix_blast_radius": 0,
            "affix_fuse_turns": 0,
            "affix_fuse": 0,
            "affix_primed_turn": 0,
            "affix_regen_per_turn": 0,
            "affix_regen_delay": 0,
            "stun_immunity": 0,
            "armor_bonus": 0,
            "armor_key": "",
            "armor_name": "",
            "weapon_bonus": 0,
            "weapon_key": "",
            "weapon_name": "",
            "weapon_reach": 1,
            "amulet_key": "",
            "amulet_name": "",
            "amulet_passive": "",
            "amulet_score": 0,
            "amulet_defense": 0,
            "amulet_thorns": 0,
            "amulet_gold_percent": 0,
        },
    )
    if isinstance(fighter, dict):
        _status_defaults(fighter.get("inflicts_status"))
        statuses = fighter.get("statuses")
        if isinstance(statuses, list):
            for status in statuses:
                _status_defaults(status)


def _migrate_1_to_2(data: JsonObject) -> JsonObject:
    """Normalize a v1 save: every additive field becomes explicit.

    Version 1 grew by accretion -- daily runs, tutorial state, hero
    classes, floor events, traps, doors, shrines, room variety, and
    elite affixes were all optional fields older v1 saves omit, with
    defaults scattered through the loader.  Version 2 is the same run
    state with those defaults written out, so the loader (and future
    migrations) can rely on one shape.  No values are invented for
    fields that were present, and corrupt values are left untouched
    for validation to reject with its usual readable error.
    """
    _set_defaults(
        data,
        {
            "daily": False,
            "weekly": False,
            "tutorial_active": False,
            "tutorial_step": "move",
            "smoke_turns": 0,
            "ability_ready_turn": {},
            "difficulty": "normal",
            "hero_class": "wanderer",
            "floor_event": None,
            "turn_count": 0,
            "enemies_defeated": 0,
            "traps": [],
            "doors": [],
            "shrines": [],
            "pillars": [],
            "decor": [],
            "vault_tiles": [],
            "explored": [],
            "log": [],
            "floor_cleared_announced": False,
            "death_announced": False,
            "boss_reward_claimed": False,
            "new_record_note": "",
        },
    )
    _fighter_defaults(data.get("player"))
    enemies = data.get("enemies")
    if isinstance(enemies, list):
        for enemy in enemies:
            _fighter_defaults(enemy)
    items = data.get("items")
    if isinstance(items, list):
        for item in items:
            _set_defaults(
                item,
                {
                    "heal": 0,
                    "damage": 0,
                    "range": 0,
                    "amount": 1,
                    "status_on_hit": None,
                    "cures_status": None,
                    "grants_status": None,
                    "defense_bonus": 0,
                    "attack_bonus": 0,
                    "effect": "",
                    "smoke_turns": 0,
                },
            )
    traps = data.get("traps")
    if isinstance(traps, list):
        for trap in traps:
            _set_defaults(
                trap,
                {
                    "damage": 0,
                    "status_key": None,
                    "color": [255, 255, 255],
                    "glyph": "^",
                    "revealed": False,
                    "triggered": False,
                    "effect": "",
                    "range": 4,
                    "radius": 10,
                    "duration": 6,
                    "armed": False,
                    "armed_at_turn": -1,
                },
            )
    doors = data.get("doors")
    if isinstance(doors, list):
        for door in doors:
            _set_defaults(door, {"locked": True})
    shrines = data.get("shrines")
    if isinstance(shrines, list):
        for shrine in shrines:
            _set_defaults(
                shrine,
                {
                    "heal_fraction": 0.4,
                    "color": [95, 235, 170],
                    "glyph": "&",
                    "spent": False,
                    "effect": "heal",
                    "ward_turns": 0,
                },
            )
    data["migrated_from_version"] = 1
    data["version"] = 2
    return data


MIGRATIONS: dict[int, MigrationFunction] = {1: _migrate_1_to_2}

MIGRATION_STEPS: dict[int, MigrationStep] = {
    1: MigrationStep(
        from_version=1,
        to_version=2,
        name="normalize-additive-fields",
        description=(
            "Write out the defaults for every field version 1 added "
            "optionally (daily, tutorial, class, floor event, traps, "
            "doors, shrines, room variety, elite affixes)."
        ),
    ),
}


def _save_version_of(data: object) -> int:
    if not isinstance(data, dict):
        raise SaveError("Save file does not contain a saved game.")
    if data.get("format") != SAVE_FORMAT:
        raise SaveError("Save file is not an Aetherfall save.")
    version = data.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise SaveError(
            f"Save version {version!r} is not supported "
            f"(expected {MIN_SUPPORTED_SAVE_VERSION}..{SAVE_VERSION})."
        )
    if version < MIN_SUPPORTED_SAVE_VERSION:
        raise SaveError(
            f"Save version {version} is too old to migrate "
            f"(oldest supported is {MIN_SUPPORTED_SAVE_VERSION})."
        )
    if version > SAVE_VERSION:
        raise SaveError(
            f"Save version {version} is newer than this game supports "
            f"(expected up to {SAVE_VERSION}); update Aetherfall to load it."
        )
    return version


def migrate_save_data(
    data: object, *, target_version: int = SAVE_VERSION
) -> MigrationResult:
    """Upgrade save data to ``target_version`` through the chain.

    The input is deep-copied first and never mutated.  Raises
    :class:`SaveError` for non-saves, unsupported versions, or a gap
    in the migration chain.  Migrated data still needs the loader's
    full validation -- migration normalizes shape, it does not bless
    corrupt values.
    """
    if (
        not isinstance(target_version, int)
        or isinstance(target_version, bool)
        or not MIN_SUPPORTED_SAVE_VERSION <= target_version <= SAVE_VERSION
    ):
        raise SaveError(
            f"Cannot migrate to save version {target_version!r} "
            f"(supported {MIN_SUPPORTED_SAVE_VERSION}..{SAVE_VERSION})."
        )
    from_version = _save_version_of(data)
    if from_version > target_version:
        raise SaveError(
            f"Save version {from_version} cannot be downgraded "
            f"to {target_version}."
        )
    migrated = cast(JsonObject, copy.deepcopy(data))
    steps: list[MigrationStep] = []
    version = from_version
    while version < target_version:
        step_function = MIGRATIONS.get(version)
        step = MIGRATION_STEPS.get(version)
        if step_function is None or step is None:
            raise SaveError(
                f"No migration path from save version {version} "
                f"to {target_version}."
            )
        migrated = step_function(migrated)
        if (
            not isinstance(migrated, dict)
            or migrated.get("version") != version + 1
        ):
            raise SaveError(
                f"Migration from save version {version} did not "
                f"produce version {version + 1}."
            )
        steps.append(step)
        version += 1
    return MigrationResult(
        data=migrated,
        from_version=from_version,
        to_version=target_version,
        steps=tuple(steps),
    )


# -- backup rotation -------------------------------------------------------


def backup_path(save_path: Path, index: int) -> Path:
    """``savegame.json`` -> ``savegame.json.bak1`` (index from 1)."""
    if index < 1:
        raise ValueError("Backup index starts at 1.")
    return save_path.with_name(f"{save_path.name}.bak{index}")


def corrupt_path(save_path: Path) -> Path:
    """Where an unrecognizable previous save is quarantined."""
    return save_path.with_name(f"{save_path.name}.corrupt")


def backup_paths(
    save_path: Path, *, keep: int = BACKUP_COUNT
) -> tuple[Path, ...]:
    return tuple(backup_path(save_path, index) for index in range(1, keep + 1))


def _is_save_envelope(content: bytes) -> bool:
    """True when bytes parse as a migratable Aetherfall save envelope."""
    if len(content) > MAX_SAVE_BYTES:
        return False
    try:
        data = json.loads(content.decode("utf-8"))
        _save_version_of(data)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, SaveError):
        return False
    return True


def rotate_save_backups(
    save_path: Path,
    *,
    keep: int = BACKUP_COUNT,
    new_content: bytes | None = None,
) -> tuple[Path, ...]:
    """Back up the current save file before it is replaced.

    Returns the backup files that exist afterwards, newest first.
    No-ops when there is no current file, when ``new_content`` is
    byte-identical to it, or when the newest backup already holds
    exactly the current bytes (repeated saves must not push older,
    different backups out).  A current file that is not a recognizable
    save envelope is copied to the ``.corrupt`` quarantine instead of
    entering the rotation.  Raises ``OSError`` if the filesystem
    refuses; the caller decides whether saving proceeds anyway.
    """
    if keep < 0:
        raise ValueError("Backup count cannot be negative.")
    existing = tuple(
        path for path in backup_paths(save_path, keep=keep) if path.is_file()
    )
    if keep == 0 or not save_path.is_file():
        return existing
    current = save_path.read_bytes()
    if new_content is not None and current == new_content:
        return existing
    if not _is_save_envelope(current):
        quarantine = corrupt_path(save_path)
        temporary = quarantine.with_name(quarantine.name + ".tmp")
        temporary.write_bytes(current)
        temporary.replace(quarantine)
        return existing
    newest = backup_path(save_path, 1)
    if newest.is_file() and newest.read_bytes() == current:
        return existing
    for index in range(keep - 1, 0, -1):
        source = backup_path(save_path, index)
        if source.is_file():
            source.replace(backup_path(save_path, index + 1))
    temporary = newest.with_name(newest.name + ".tmp")
    shutil.copy2(save_path, temporary)
    temporary.replace(newest)
    # Enforce a shrunken retention count on older leftovers.
    for index in range(keep + 1, keep + 11):
        leftover = backup_path(save_path, index)
        if leftover.is_file():
            leftover.unlink()
    return tuple(
        path for path in backup_paths(save_path, keep=keep) if path.is_file()
    )


# -- corruption recovery prompt data ---------------------------------------


@dataclass(frozen=True)
class SaveCandidate:
    """One file a recovery prompt can talk about."""

    path: Path
    kind: str  # "current" or "backup"
    backup_index: int | None
    exists: bool
    size_bytes: int | None
    modified_at: float | None
    # missing | ok | migratable | corrupt | unsupported | too_large
    status: str
    validated: bool
    version: int | None = None
    game_version: str | None = None
    seed: int | None = None
    level: int | None = None
    turn_count: int | None = None
    difficulty: str | None = None
    hero_class: str | None = None
    error: str | None = None

    @property
    def loadable(self) -> bool:
        return self.status in ("ok", "migratable")

    @property
    def label(self) -> str:
        if self.kind == "current":
            return "Current save"
        return f"Backup {self.backup_index}"

    def detail(self) -> str:
        """One human-readable line for a prompt, log, or CLI."""
        if not self.exists:
            return f"{self.label}: no file"
        if not self.loadable:
            return f"{self.label}: {self.error or self.status}"
        parts = [self.label]
        if self.level is not None:
            parts.append(f"depth {self.level}")
        if self.turn_count is not None:
            parts.append(f"turn {self.turn_count}")
        if self.hero_class:
            parts.append(self.hero_class)
        if self.difficulty:
            parts.append(self.difficulty)
        if self.status == "migratable":
            parts.append(f"save v{self.version}, will migrate")
        elif self.version is not None:
            parts.append(f"save v{self.version}")
        if not self.validated:
            parts.append("not fully checked")
        return ", ".join(parts)


@dataclass(frozen=True)
class RecoveryOption:
    """One choice a recovery prompt can offer."""

    action: str  # load_current | load_backup | start_new | cancel
    label: str
    path: Path | None
    detail: str
    recommended: bool = False


@dataclass(frozen=True)
class SaveRecoveryPrompt:
    """Everything a UI needs to ask about a broken/missing save."""

    save_path: Path
    title: str
    message: str
    error: str | None
    candidates: tuple[SaveCandidate, ...]
    options: tuple[RecoveryOption, ...]

    @property
    def recommended_option(self) -> RecoveryOption | None:
        for option in self.options:
            if option.recommended:
                return option
        return self.options[0] if self.options else None

    @property
    def has_recovery(self) -> bool:
        """True when a backup (not the current file) can be loaded."""
        return any(
            candidate.kind == "backup" and candidate.loadable
            for candidate in self.candidates
        )

    def lines(self) -> tuple[str, ...]:
        """Plain-text rendering for logs, CLI, or a simple overlay."""
        lines = [self.title, self.message]
        lines.extend(candidate.detail() for candidate in self.candidates)
        lines.extend(
            f"{'* ' if option.recommended else '- '}{option.label}"
            for option in self.options
        )
        return tuple(lines)


def _metadata_int(data: JsonObject, field: str) -> int | None:
    value = data.get(field)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _metadata_str(data: JsonObject, field: str) -> str | None:
    value = data.get(field)
    return value if isinstance(value, str) and value else None


def inspect_save_candidate(
    path: Path,
    *,
    kind: str = "current",
    backup_index: int | None = None,
    validator: SaveValidator | None = None,
) -> SaveCandidate:
    """Inspect one save/backup file without modifying it.

    With ``validator`` (the game's full loader), ``ok``/``migratable``
    means the save really loads.  Without one, only the envelope is
    checked and the candidate is marked ``validated=False``.
    """
    base: dict[str, Any] = {
        "path": path,
        "kind": kind,
        "backup_index": backup_index,
    }
    try:
        stat = path.stat()
    except FileNotFoundError:
        return SaveCandidate(
            **base,
            exists=False,
            size_bytes=None,
            modified_at=None,
            status="missing",
            validated=False,
            error="No saved game found. Save first with your save key.",
        )
    except OSError as error:
        return SaveCandidate(
            **base,
            exists=False,
            size_bytes=None,
            modified_at=None,
            status="corrupt",
            validated=False,
            error=f"Could not read save file: {error.strerror or error}.",
        )
    facts: dict[str, Any] = {
        "exists": True,
        "size_bytes": stat.st_size,
        "modified_at": stat.st_mtime,
    }
    if stat.st_size > MAX_SAVE_BYTES:
        return SaveCandidate(
            **base,
            **facts,
            status="too_large",
            validated=False,
            error="Save file is too large to be an Aetherfall save.",
        )
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return SaveCandidate(
            **base,
            **facts,
            status="corrupt",
            validated=False,
            error="Save file is not valid UTF-8 text.",
        )
    except OSError as error:
        return SaveCandidate(
            **base,
            **facts,
            status="corrupt",
            validated=False,
            error=f"Could not read save file: {error.strerror or error}.",
        )
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        return SaveCandidate(
            **base,
            **facts,
            status="corrupt",
            validated=False,
            error=f"Save file is not valid JSON: {error.msg}.",
        )
    except RecursionError:
        return SaveCandidate(
            **base,
            **facts,
            status="corrupt",
            validated=False,
            error="Save file is nested too deeply to be a save.",
        )
    metadata: dict[str, Any] = {}
    if isinstance(data, dict):
        metadata = {
            "version": _metadata_int(data, "version"),
            "game_version": _metadata_str(data, "game_version"),
            "seed": _metadata_int(data, "seed"),
            "level": _metadata_int(data, "level"),
            "turn_count": _metadata_int(data, "turn_count"),
            "difficulty": _metadata_str(data, "difficulty"),
            "hero_class": _metadata_str(data, "hero_class"),
        }
    try:
        result = migrate_save_data(data)
    except SaveError as error:
        version = metadata.get("version")
        status = (
            "unsupported"
            if version is not None and version > SAVE_VERSION
            else "corrupt"
        )
        return SaveCandidate(
            **base,
            **facts,
            **metadata,
            status=status,
            validated=False,
            error=str(error),
        )
    if validator is not None:
        try:
            validator(result.data)
        except SaveError as error:
            return SaveCandidate(
                **base,
                **facts,
                **metadata,
                status="corrupt",
                validated=True,
                error=str(error),
            )
        except (
            TypeError,
            KeyError,
            IndexError,
            RecursionError,
        ) as error:  # a validator bug must not crash prompts
            return SaveCandidate(
                **base,
                **facts,
                **metadata,
                status="corrupt",
                validated=True,
                error=f"Save could not be validated: {error}",
            )
    return SaveCandidate(
        **base,
        **facts,
        **metadata,
        status="migratable" if result.migrated else "ok",
        validated=validator is not None,
    )


def build_save_recovery_prompt(
    save_path: Path,
    *,
    error: str | None = None,
    validator: SaveValidator | None = None,
    backup_count: int = BACKUP_COUNT,
) -> SaveRecoveryPrompt:
    """Build recovery prompt data for ``save_path`` and its backups.

    Read-only: inspecting never writes, rotates, or deletes a file,
    and no backup is ever loaded implicitly -- the returned options
    are for an explicit player (or CLI) choice.
    """
    current = inspect_save_candidate(
        save_path, kind="current", validator=validator
    )
    backups = tuple(
        candidate
        for candidate in (
            inspect_save_candidate(
                backup_path(save_path, index),
                kind="backup",
                backup_index=index,
                validator=validator,
            )
            for index in range(1, backup_count + 1)
        )
        if candidate.exists
    )
    candidates = (current, *backups)
    loadable_backups = [c for c in backups if c.loadable]
    options: list[RecoveryOption] = []

    if current.loadable:
        title = "Saved game found"
        message = (
            f"{current.detail()}. Loading it will not change any "
            "backup; the next save rotates the current file into "
            "the backup chain."
        )
        options.append(
            RecoveryOption(
                action="load_current",
                label="Load current save",
                path=current.path,
                detail=current.detail(),
                recommended=True,
            )
        )
        for backup in loadable_backups:
            options.append(
                RecoveryOption(
                    action="load_backup",
                    label=f"Load {backup.label.lower()} instead",
                    path=backup.path,
                    detail=backup.detail(),
                )
            )
    elif loadable_backups:
        title = (
            "No saved game found"
            if current.status == "missing"
            else "Saved game could not be loaded"
        )
        reason = error or current.error or "The save could not be loaded."
        message = (
            f"{reason} A backup save is available. Loading a backup "
            "does not overwrite anything; your next save rotates the "
            "current file into the backup chain (a corrupt file is "
            "quarantined instead)."
        )
        for position, backup in enumerate(loadable_backups):
            options.append(
                RecoveryOption(
                    action="load_backup",
                    label=f"Load {backup.label.lower()}",
                    path=backup.path,
                    detail=backup.detail(),
                    recommended=position == 0,
                )
            )
        options.append(
            RecoveryOption(
                action="start_new",
                label="Start a new run",
                path=None,
                detail="Leave every save file untouched.",
            )
        )
    else:
        title = (
            "No saved game found"
            if current.status == "missing"
            else "Saved game could not be loaded"
        )
        reason = error or current.error or "The save could not be loaded."
        message = (
            f"{reason} No usable backup save was found. The files "
            "have been left untouched."
        )
        options.append(
            RecoveryOption(
                action="start_new",
                label="Start a new run",
                path=None,
                detail="Leave every save file untouched.",
                recommended=True,
            )
        )
    options.append(
        RecoveryOption(
            action="cancel",
            label="Cancel",
            path=None,
            detail="Keep playing and leave every save file untouched.",
        )
    )
    return SaveRecoveryPrompt(
        save_path=save_path,
        title=title,
        message=message,
        error=error or current.error,
        candidates=candidates,
        options=tuple(options),
    )
