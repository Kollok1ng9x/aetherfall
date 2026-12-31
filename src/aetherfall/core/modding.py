"""Modding support: data-directory override and data validation.

A mod is a folder of JSON files with the same names as the bundled
``data/`` files (``enemies.json``, ``items.json``, ...).  Mod files
are *overlays*: each top-level entry in a mod file adds to or
replaces the bundled entry with the same key, and files the mod does
not provide fall back to the bundled ones.  A mod can therefore add
one enemy with a three-line ``enemies.json`` instead of copying the
whole roster.

Nothing here ever raises on bad mod content: unreadable or malformed
files are reported as readable error strings and ignored, so a
broken mod degrades to the bundled game instead of crashing it.
:func:`validate_data_dir` runs the same checks ahead of time (the
``--validate-data`` CLI) and also validates the *merged* result,
including cross-references such as ``status_on_hit`` naming a status
that exists.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeGuard

from aetherfall.core.amulets import PASSIVES as AMULET_PASSIVES
from aetherfall.resources import resource_root

#: Data files the game loads, in load order.
DATA_FILES = (
    "enemies.json",
    "items.json",
    "status_effects.json",
    "traps.json",
    "shrines.json",
    "elites.json",
    "enchantments.json",
    "merchant.json",
    "relics.json",
)

#: Environment variable naming a mod folder (``--data-dir`` wins).
DATA_DIR_ENV = "AETHERFALL_DATA_DIR"

_ITEM_KINDS = (
    "potion", "weapon", "ammo", "armor", "bomb", "melee_weapon",
    "scroll", "key", "smoke", "consumable", "amulet",
)
_TRAP_EFFECTS = ("dart", "alarm", "teleport")


def bundled_data_dir() -> Path:
    """The ``data/`` folder shipped with the game (may not exist in a
    wheel install, where the built-in fallbacks take over)."""
    return resource_root() / "data"


def resolve_data_dir(
    explicit: str | Path | None = None,
    environ: dict | None = None,
) -> Path | None:
    """Mod folder from ``--data-dir``, else ``$AETHERFALL_DATA_DIR``.

    Returns ``None`` when neither is set (bundled data only).  The
    path is not checked here; missing folders are a graceful error
    at load/validate time, not a crash.
    """
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ if environ is None else environ
    from_env = env.get(DATA_DIR_ENV)
    if from_env:
        return Path(from_env).expanduser()
    return None


def _read_json(path: Path) -> tuple[dict | None, str | None]:
    """``(data, None)`` or ``(None, readable error)``; never raises."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        return None, f"{path.name}: cannot read file ({error.strerror or error})"
    except UnicodeDecodeError:
        return None, f"{path.name}: not valid UTF-8 text"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        return None, (
            f"{path.name}: invalid JSON at line {error.lineno}, "
            f"column {error.colno} ({error.msg})"
        )
    if not isinstance(data, dict):
        return None, f"{path.name}: top level must be a JSON object of entries"
    return data, None


def load_data_file(
    filename: str,
    mod_dir: Path | None = None,
    bundled_dir: Path | None = None,
) -> tuple[dict | None, list[str]]:
    """Merged templates for one data file plus graceful error strings.

    Bundled entries load first; entries from ``mod_dir/filename``
    replace/add by key.  A missing bundled file yields ``None`` when
    the mod does not provide the file either (the caller then uses
    its built-in fallback); a malformed file on either side is
    reported and ignored rather than raising.
    """
    errors: list[str] = []
    bundled = (bundled_dir or bundled_data_dir()) / filename
    merged: dict | None = None
    if bundled.is_file():
        merged, error = _read_json(bundled)
        if error:
            errors.append(f"bundled {error}")
    if mod_dir is not None:
        mod_file = Path(mod_dir) / filename
        if mod_file.is_file():
            mod_data, error = _read_json(mod_file)
            if error:
                errors.append(f"mod {error} (ignored, bundled data used)")
            elif mod_data is not None:
                merged = {**(merged or {}), **mod_data}
    return merged, errors


# --- validation -----------------------------------------------------------


@dataclass
class ValidationReport:
    """Outcome of :func:`validate_data_dir`."""

    data_dir: Path
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    files_checked: int = 0
    entries_checked: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors

    def lines(self) -> list[str]:
        """Human-readable report, one finding per line."""
        out = [f"Validating data in {self.data_dir}"]
        out += [f"  error: {error}" for error in self.errors]
        out += [f"  warning: {warning}" for warning in self.warnings]
        verdict = "OK" if self.ok else "FAILED"
        out.append(
            f"{verdict}: {self.files_checked} file(s), "
            f"{self.entries_checked} merged entries, "
            f"{len(self.errors)} error(s), {len(self.warnings)} warning(s)"
        )
        return out


def _is_number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_color(report: ValidationReport, where: str, entry: dict) -> None:
    color = entry.get("color")
    if color is None:
        report.errors.append(f"{where}: missing 'color' [r, g, b]")
    elif (
        not isinstance(color, list)
        or len(color) != 3
        or not all(_is_number(c) and 0 <= c <= 255 for c in color)
    ):
        report.errors.append(f"{where}: 'color' must be [r, g, b] with 0-255 values")


def _check_name(report: ValidationReport, where: str, entry: dict) -> None:
    if not isinstance(entry.get("name"), str) or not entry["name"]:
        report.errors.append(f"{where}: missing non-empty string 'name'")


def _check_positive(
    report: ValidationReport, where: str, entry: dict, key: str,
    *, minimum: float = 0, required: bool = True,
) -> None:
    value = entry.get(key)
    if value is None:
        if required:
            report.errors.append(f"{where}: missing '{key}'")
    elif not _is_number(value) or value <= minimum:
        report.errors.append(f"{where}: '{key}' must be a number > {minimum}")


def _check_status_ref(
    report: ValidationReport, where: str, entry: dict, key: str,
    statuses: dict,
) -> None:
    ref = entry.get(key)
    if ref is not None and ref not in statuses:
        report.errors.append(
            f"{where}: '{key}' names unknown status {ref!r} "
            f"(known: {', '.join(sorted(statuses)) or 'none'})"
        )


def _validate_enemies(report, enemies: dict, statuses: dict) -> None:
    for key, entry in enemies.items():
        where = f"enemies.json:{key}"
        if not isinstance(entry, dict):
            report.errors.append(f"{where}: entry must be an object")
            continue
        _check_name(report, where, entry)
        for stat in ("hp", "attack", "speed"):
            _check_positive(report, where, entry, stat)
        defense = entry.get("defense")
        if not _is_number(defense) or defense < 0:
            report.errors.append(f"{where}: 'defense' must be a number >= 0")
        if entry.get("tier") not in (1, 2, 3):
            report.errors.append(f"{where}: 'tier' must be 1, 2, or 3")
        _check_color(report, where, entry)
        if "ranged_range" in entry:
            _check_positive(report, where, entry, "ranged_range", minimum=1)
            _check_positive(
                report, where, entry, "ranged_attack", required=False
            )
        _check_status_ref(report, where, entry, "status_on_hit", statuses)
    tiers = {
        e.get("tier") for e in enemies.values() if isinstance(e, dict)
    }
    if enemies and tiers != {1, 2, 3}:
        report.warnings.append(
            "enemies.json: tiers present are "
            f"{sorted(t for t in tiers if t is not None)}; the game "
            "expects tiers 1, 2, and 3 for depth scaling"
        )
    bosses = [k for k, e in enemies.items()
              if isinstance(e, dict) and e.get("boss")]
    if enemies and not bosses:
        report.warnings.append(
            "enemies.json: no entry has \"boss\": true; boss floors "
            "need at least one boss"
        )


def _validate_items(report, items: dict, statuses: dict) -> None:
    for key, entry in items.items():
        where = f"items.json:{key}"
        if not isinstance(entry, dict):
            report.errors.append(f"{where}: entry must be an object")
            continue
        _check_name(report, where, entry)
        kind = entry.get("kind")
        if kind not in _ITEM_KINDS:
            report.errors.append(
                f"{where}: 'kind' must be one of {', '.join(_ITEM_KINDS)}"
            )
            continue
        _check_color(report, where, entry)
        if kind == "potion" and not (
            _is_number(entry.get("heal")) and entry["heal"] > 0
            or "grants_status" in entry
            or (_is_number(entry.get("heal")) and entry["heal"] == 0
                and "cures_status" in entry)
        ):
            report.errors.append(
                f"{where}: potion needs 'heal' > 0, 'grants_status', "
                "or heal 0 with 'cures_status'"
            )
        if kind == "weapon":
            _check_positive(report, where, entry, "damage")
            _check_positive(report, where, entry, "range", minimum=1)
        if kind == "ammo":
            _check_positive(report, where, entry, "amount")
        if kind == "armor":
            _check_positive(report, where, entry, "defense_bonus")
        if kind == "melee_weapon":
            _check_positive(report, where, entry, "attack_bonus")
        if kind == "amulet":
            passive = entry.get("passive")
            if not (isinstance(passive, str) and passive):
                report.errors.append(f"{where}: amulet needs a 'passive'")
            elif passive not in AMULET_PASSIVES:
                report.errors.append(
                    f"{where}: 'passive' must be one of "
                    f"{', '.join(sorted(AMULET_PASSIVES))}"
                )
        if kind == "scroll" and not entry.get("effect"):
            report.errors.append(f"{where}: scroll needs an 'effect'")
        if kind == "smoke":
            _check_positive(report, where, entry, "smoke_turns")
        if kind == "bomb":
            _check_positive(report, where, entry, "range", minimum=1)
            if "status_on_hit" not in entry:
                report.errors.append(f"{where}: bomb needs 'status_on_hit'")
        for ref_key in ("status_on_hit", "cures_status", "grants_status"):
            _check_status_ref(report, where, entry, ref_key, statuses)


def _validate_statuses(report, statuses: dict) -> None:
    for key, entry in statuses.items():
        where = f"status_effects.json:{key}"
        if not isinstance(entry, dict):
            report.errors.append(f"{where}: entry must be an object")
            continue
        _check_name(report, where, entry)
        _check_positive(report, where, entry, "duration")
        if not (
            (_is_number(entry.get("damage_per_turn"))
             and entry["damage_per_turn"] > 0)
            or (_is_number(entry.get("healing_per_turn"))
                and entry["healing_per_turn"] > 0)
            or entry.get("skips_turn")
            or (_is_number(entry.get("defense_delta"))
                and entry["defense_delta"] != 0)
            or entry.get("foes_half_pace")
            or (_is_number(entry.get("reflect_damage"))
                and entry["reflect_damage"] > 0)
            or (_is_number(entry.get("attack_delta"))
                and entry["attack_delta"] != 0)
        ):
            report.errors.append(
                f"{where}: status needs 'damage_per_turn', "
                "'healing_per_turn', 'skips_turn': true, a nonzero "
                "'defense_delta', 'foes_half_pace': true, a "
                "positive 'reflect_damage', or a nonzero "
                "'attack_delta'"
            )


def _validate_traps(report, traps: dict, statuses: dict) -> None:
    for key, entry in traps.items():
        where = f"traps.json:{key}"
        if not isinstance(entry, dict):
            report.errors.append(f"{where}: entry must be an object")
            continue
        _check_name(report, where, entry)
        glyph = entry.get("glyph")
        if not isinstance(glyph, str) or len(glyph) != 1:
            report.errors.append(f"{where}: 'glyph' must be one character")
        _check_color(report, where, entry)
        effect = entry.get("effect")
        if effect is not None and effect not in _TRAP_EFFECTS:
            report.errors.append(
                f"{where}: 'effect' must be one of {', '.join(_TRAP_EFFECTS)}"
            )
        if not (
            (_is_number(entry.get("damage")) and entry["damage"] > 0)
            or "status_on_hit" in entry
            or effect in _TRAP_EFFECTS
        ):
            report.errors.append(
                f"{where}: trap needs 'damage' > 0, 'status_on_hit', "
                "or a known 'effect'"
            )
        _check_status_ref(report, where, entry, "status_on_hit", statuses)
        _check_positive(report, where, entry, "weight", required=False)
        _check_positive(report, where, entry, "min_level", required=False)


def _validate_shrines(report, shrines: dict) -> None:
    for key, entry in shrines.items():
        where = f"shrines.json:{key}"
        if not isinstance(entry, dict):
            report.errors.append(f"{where}: entry must be an object")
            continue
        _check_name(report, where, entry)
        glyph = entry.get("glyph")
        if not isinstance(glyph, str) or len(glyph) != 1:
            report.errors.append(f"{where}: 'glyph' must be one character")
        _check_color(report, where, entry)
        effect = entry.get("effect", "heal")
        if effect == "heal":
            fraction = entry.get("heal_fraction")
            if not _is_number(fraction) or not 0 < fraction <= 1:
                report.errors.append(
                    f"{where}: 'heal_fraction' must be in (0, 1]"
                )
        elif effect == "ward":
            _check_positive(report, where, entry, "ward_turns")
        elif effect == "forge":
            _check_positive(
                report, where, entry, "forge_base_cost", required=False
            )
            _check_positive(
                report, where, entry, "forge_cost_per_level", required=False
            )
        else:
            report.errors.append(
                f"{where}: 'effect' must be 'heal', 'ward', or 'forge'"
            )
        _check_positive(report, where, entry, "min_level", required=False)
        chance = entry.get("chance")
        if chance is not None and (
            not _is_number(chance) or not 0 <= chance <= 1
        ):
            report.errors.append(f"{where}: 'chance' must be in [0, 1]")


def _validate_elites(report, elites: dict, items: dict) -> None:
    entry = elites.get("elite")
    if entry is None:
        if elites:
            report.warnings.append(
                "elites.json: no 'elite' entry; elite tuning falls "
                "back to defaults"
            )
        return
    where = "elites.json:elite"
    if not isinstance(entry, dict):
        report.errors.append(f"{where}: entry must be an object")
        return
    chance = entry.get("chance")
    if chance is not None and (
        not _is_number(chance) or not 0 <= chance <= 1
    ):
        report.errors.append(f"{where}: 'chance' must be in [0, 1]")
    _check_positive(report, where, entry, "hp_multiplier", required=False)
    _check_positive(report, where, entry, "min_level", required=False)
    drop = entry.get("drop_item")
    if drop is not None and items and drop not in items:
        report.errors.append(
            f"{where}: 'drop_item' names unknown item {drop!r}"
        )


def validate_data_dir(
    data_dir: str | Path,
    bundled_dir: Path | None = None,
) -> ValidationReport:
    """Validate a mod folder (or the bundled ``data/``) without raising.

    The folder is treated as an overlay on the bundled data (unless
    it *is* the bundled folder), so cross-references are checked
    against the merged result the game would actually load.  Missing
    files are fine (bundled fallback); unknown ``.json`` files warn.
    """
    path = Path(data_dir).expanduser()
    report = ValidationReport(data_dir=path)
    bundled = bundled_dir or bundled_data_dir()
    if not path.exists():
        report.errors.append(f"data directory does not exist: {path}")
        return report
    if not path.is_dir():
        report.errors.append(f"data directory is not a folder: {path}")
        return report
    for extra in sorted(path.glob("*.json")):
        if extra.name not in DATA_FILES:
            report.warnings.append(
                f"{extra.name}: unknown data file (known: "
                f"{', '.join(DATA_FILES)}); it will be ignored"
            )
    is_bundled = bundled.is_dir() and path.resolve() == bundled.resolve()
    merged: dict[str, dict] = {}
    for filename in DATA_FILES:
        if (path / filename).is_file():
            report.files_checked += 1
        data, errors = load_data_file(
            filename,
            mod_dir=None if is_bundled else path,
            bundled_dir=bundled,
        )
        # Bundled-file errors only count when validating bundled data
        # itself; a mod author cannot fix the shipped files.
        for error in errors:
            if is_bundled or error.startswith("mod "):
                report.errors.append(error)
        merged[filename] = data or {}
        report.entries_checked += len(merged[filename])
    statuses = merged["status_effects.json"]
    _validate_statuses(report, statuses)
    _validate_enemies(report, merged["enemies.json"], statuses)
    _validate_items(report, merged["items.json"], statuses)
    _validate_traps(report, merged["traps.json"], statuses)
    _validate_shrines(report, merged["shrines.json"])
    _validate_elites(report, merged["elites.json"], merged["items.json"])
    return report
