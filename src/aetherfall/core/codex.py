"""Codex: lifetime discovery record for enemies and items.

The codex remembers which enemy types the hero has *seen* (in the
field of view), how many of each they have defeated, and which item
types they have seen on the floor or carried. It lives beside the
best-run records in ``~/.aetherfall/codex.json`` (or the file named
by ``$AETHERFALL_CODEX``) as plain, inspectable JSON::

    {
      "format": "aetherfall-codex",
      "version": 1,
      "enemies": {"cave_bat": {"kills": 3}},
      "items": ["health_potion", "short_bow"]
    }

Like records/history, loading never raises: a missing, corrupt, or
hand-edited file yields whatever valid entries it contains, and
writes are atomic (temp file, then replace) and happen only when a
discovery or kill actually changes the record. The codex is meta
state only — it is never part of a run save, never read by rules,
generation, or spawns, and seeing an entry here can never reveal
anything about the current floor: undiscovered entries stay ``???``
until the hero has genuinely met them.
"""

from __future__ import annotations

import json
import os
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

CODEX_FORMAT = "aetherfall-codex"
CODEX_VERSION = 1
# Overlay pages, in cycle order (the codex key / Tab flips them).
CODEX_PAGES = ("enemies", "items")
# Sanity caps so a hand-edited file cannot grow the record without
# bound; real content is two small data files.
_MAX_ENTRIES = 512
_MAX_KILLS = 1_000_000


def default_codex_path() -> Path:
    """Where the codex lives, overridable for tests/portable runs."""
    override = os.environ.get("AETHERFALL_CODEX")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "codex.json"


def _valid_key(key: object) -> bool:
    return (
        isinstance(key, str)
        and 0 < len(key) <= 64
        and all(char.isalnum() or char in "_-" for char in key)
    )


@dataclass
class Codex:
    """Discovered enemy keys (with kill counts) and item keys."""

    enemies: dict[str, int] = field(default_factory=dict)
    items: set[str] = field(default_factory=set)

    def discover_enemy(self, key: object) -> bool:
        """Record seeing an enemy type; True if it is new."""
        if not _valid_key(key) or key in self.enemies:
            return False
        if len(self.enemies) >= _MAX_ENTRIES:
            return False
        self.enemies[key] = 0  # type: ignore[index]
        return True

    def record_kill(self, key: object) -> bool:
        """Record defeating an enemy type; True if the record changed.

        A kill also discovers the type (you cannot defeat what you
        have somehow never seen, e.g. a poison tick around a corner).
        """
        if not _valid_key(key):
            return False
        if key not in self.enemies:
            if len(self.enemies) >= _MAX_ENTRIES:
                return False
            self.enemies[key] = 1  # type: ignore[index]
            return True
        if self.enemies[key] >= _MAX_KILLS:  # type: ignore[index]
            return False
        self.enemies[key] += 1  # type: ignore[index]
        return True

    def discover_item(self, key: object) -> bool:
        """Record seeing/carrying an item type; True if it is new."""
        if not _valid_key(key) or key in self.items:
            return False
        if len(self.items) >= _MAX_ENTRIES:
            return False
        self.items.add(key)  # type: ignore[arg-type]
        return True

    def merge(self, other: Codex) -> bool:
        """Union ``other`` into this codex; True if anything changed.

        Kill counts keep the larger value, so merging a loaded
        game's discoveries back into the front end's copy (or vice
        versa) never double-counts or loses progress.
        """
        changed = False
        for key, kills in other.enemies.items():
            if key not in self.enemies:
                if len(self.enemies) < _MAX_ENTRIES:
                    self.enemies[key] = kills
                    changed = True
            elif kills > self.enemies[key]:
                self.enemies[key] = kills
                changed = True
        for key in other.items:
            if key not in self.items and len(self.items) < _MAX_ENTRIES:
                self.items.add(key)
                changed = True
        return changed

    def to_data(self) -> dict:
        return {
            "format": CODEX_FORMAT,
            "version": CODEX_VERSION,
            "enemies": {
                key: {"kills": self.enemies[key]}
                for key in sorted(self.enemies)
            },
            "items": sorted(self.items),
        }

    @classmethod
    def from_data(cls, data: object) -> Codex:
        """Best-effort parse; invalid entries are skipped, never raise."""
        codex = cls()
        if not isinstance(data, dict):
            return codex
        if data.get("format") not in (None, CODEX_FORMAT):
            return codex
        enemies = data.get("enemies")
        if isinstance(enemies, dict):
            for key, entry in enemies.items():
                if not _valid_key(key) or len(codex.enemies) >= _MAX_ENTRIES:
                    continue
                kills = entry.get("kills", 0) if isinstance(entry, dict) else entry
                if (
                    not isinstance(kills, int)
                    or isinstance(kills, bool)
                    or kills < 0
                ):
                    kills = 0
                codex.enemies[key] = min(kills, _MAX_KILLS)
        items = data.get("items")
        if isinstance(items, list):
            for key in items:
                if _valid_key(key) and len(codex.items) < _MAX_ENTRIES:
                    codex.items.add(key)
        return codex


def load_codex(path: Path | None) -> Codex:
    """Load the codex file; missing/corrupt means an empty codex."""
    if path is None:
        return Codex()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return Codex()
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return Codex()
    return Codex.from_data(data)


def save_codex(codex: Codex, path: Path | None) -> bool:
    """Atomically write the codex; False (never raise) on failure."""
    if path is None:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(
            json.dumps(codex.to_data(), indent=2) + "\n", encoding="utf-8"
        )
        temp.replace(path)
    except OSError:
        return False
    return True


def _enemy_line(key: str, template: dict, kills: int | None) -> str:
    if kills is None:
        tier = template.get("tier", "?")
        boss = " boss" if template.get("boss") else ""
        return f"??? — undiscovered (tier {tier}{boss})."
    # Compact by design: the longest boss line must fit the
    # large-text overlay panel without truncation.
    parts = [
        f"T{template.get('tier', '?')}",
        f"HP{template.get('hp', '?')}",
        f"atk{template.get('attack', '?')}",
        f"def{template.get('defense', '?')}",
        f"spd{template.get('speed', '?')}",
    ]
    if template.get("ranged_range"):
        parts.append(
            f"ranged {template['ranged_range']}/"
            f"{template.get('ranged_attack', '?')}"
        )
    if template.get("status_on_hit"):
        parts.append(str(template["status_on_hit"]))
    if template.get("boss"):
        parts.append("BOSS")
    kill_word = "kill" if kills == 1 else "kills"
    return (
        f"{template.get('name', key)} — {', '.join(parts)}; "
        f"{kills} {kill_word}."
    )


def codex_lines(
    codex: Codex,
    page: str,
    enemy_templates: dict,
    item_templates: dict,
    item_descriptions: dict[str, str],
    *,
    footer: str,
) -> list[str]:
    """Overlay text for one codex page, built from the data files.

    ``item_descriptions`` maps item key to its rules text (built by
    the caller from the active keybindings, like the inventory
    overlay). Undiscovered entries show no name or stats, so the
    codex summarizes what the hero has met without spoiling the
    rest; counts still show progress toward a complete codex.
    """
    if page not in CODEX_PAGES:
        page = CODEX_PAGES[0]
    enemy_total = len(enemy_templates)
    item_total = len(item_templates)
    enemy_found = sum(1 for key in enemy_templates if key in codex.enemies)
    item_found = sum(1 for key in item_templates if key in codex.items)
    lines = [
        f"Codex — {page} (free to read)",
        (
            f"Discovered: {enemy_found}/{enemy_total} enemies, "
            f"{item_found}/{item_total} items. "
            "Tab or the codex key flips the page."
        ),
    ]
    if page == "enemies":
        lines.append(
            "Base stats; depth/difficulty/elites raise them. "
            "Ranged foes aim first; inspect (L) for real numbers."
        )
        ordered = sorted(
            enemy_templates,
            key=lambda key: (
                enemy_templates[key].get("tier", 99),
                bool(enemy_templates[key].get("boss")),
                str(enemy_templates[key].get("name", key)),
            ),
        )
        for key in ordered:
            kills = codex.enemies.get(key)
            lines.append(_enemy_line(key, enemy_templates[key], kills))
    else:
        lines.append(
            "Seen or carried counts as discovered; "
            "the inventory (I) lists your pack."
        )
        for key, template in item_templates.items():
            if key in codex.items:
                description = item_descriptions.get(key, "carried item.")
                lines.append(f"{template.get('name', key)} — {description}")
            else:
                lines.append("??? — undiscovered.")
    lines.append(footer)
    # Long rules text (wave-2 item descriptions especially) wraps
    # at a width both panel sizes fit; short lines pass through.
    # The width grew 76 -> 88 when the item roster reached 37: at
    # 76 the fully-discovered page outgrew the screen height, and
    # 88 is the widest wrap whose longest lines still fit the
    # panel at large text.
    wrapped: list[str] = []
    for line in lines:
        wrapped.extend(textwrap.wrap(line, 88) or [""])
    return wrapped
