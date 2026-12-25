"""Multiple save slots: paths and slot metadata (depth/date/class).

Slot 1 *is* the historical single save file (``savegame.json``, or
whatever ``$AETHERFALL_SAVE_PATH`` names), so a save written before
slots existed loads from slot 1 unchanged and slot 1 keeps writing
that exact file. Slots 2 and 3 are siblings derived from the base
name (``savegame-slot2.json`` / ``savegame-slot3.json``), which also
keeps a custom base path's slots beside it.

Metadata is read shallowly from the save JSON plus the file's
modification time (the save date): reading a slot never validates
or mutates the run, and a missing/corrupt/oversized file reports
itself instead of raising, so the menu can always list all slots.
The hero class comes from the additive ``hero_class`` save field;
saves written before classes existed are the classic hero, shown
as Wanderer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aetherfall.core.difficulty import DIFFICULTIES
from aetherfall.core.savegame import SAVE_FORMAT

SAVE_SLOTS = (1, 2, 3)
DEFAULT_SAVE_SLOT = 1
# Same generous cap as Game.load_from_file: real saves are ~15 KB.
MAX_SAVE_BYTES = 4 * 1024 * 1024
DEFAULT_HERO_CLASS = "Wanderer"


def normalize_save_slot(value: object) -> int:
    """A valid slot number for any input; junk means slot 1."""
    if isinstance(value, bool):
        return DEFAULT_SAVE_SLOT
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, int) and value in SAVE_SLOTS:
        return value
    return DEFAULT_SAVE_SLOT


def next_save_slot(current: object) -> int:
    """The slot after ``current``, wrapping 3 -> 1."""
    slot = normalize_save_slot(current)
    return SAVE_SLOTS[(SAVE_SLOTS.index(slot) + 1) % len(SAVE_SLOTS)]


def save_slot_path(base_path: Path, slot: object) -> Path:
    """File for ``slot`` beside the slot-1 ``base_path``.

    Slot 1 returns ``base_path`` itself (backward compatibility);
    other slots insert ``-slotN`` before the suffix.
    """
    number = normalize_save_slot(slot)
    if number == DEFAULT_SAVE_SLOT:
        return Path(base_path)
    base = Path(base_path)
    return base.with_name(f"{base.stem}-slot{number}{base.suffix}")


def slot_from_path(path: Path) -> tuple[Path, int]:
    """Inverse of :func:`save_slot_path`: ``(base_path, slot)``.

    A ``-slot2``/``-slot3`` stem names that slot of the stripped
    base; anything else is slot 1 of itself.
    """
    target = Path(path)
    for number in SAVE_SLOTS[1:]:
        marker = f"-slot{number}"
        if target.stem.endswith(marker) and len(target.stem) > len(marker):
            base = target.with_name(
                f"{target.stem[:-len(marker)]}{target.suffix}"
            )
            return base, number
    return target, DEFAULT_SAVE_SLOT


@dataclass(frozen=True)
class SaveSlotInfo:
    """Shallow metadata for one slot; ``error`` set means unreadable."""

    slot: int
    path: Path
    exists: bool = False
    level: int | None = None
    difficulty: str | None = None
    hero_class: str | None = None
    seed: int | None = None
    turn_count: int | None = None
    enemies_defeated: int | None = None
    hp: int | None = None
    max_hp: int | None = None
    saved_at: datetime | None = None
    error: str | None = None

    @property
    def difficulty_label(self) -> str | None:
        if self.difficulty is None:
            return None
        settings = DIFFICULTIES.get(self.difficulty)
        return settings.label if settings is not None else self.difficulty

    def summary(self) -> str:
        """Compact one-line metadata: depth, difficulty, class, date."""
        if not self.exists:
            return "empty"
        if self.error is not None:
            return self.error
        parts = []
        if self.level is not None:
            parts.append(f"Depth {self.level}")
        if self.difficulty_label:
            parts.append(self.difficulty_label)
        if self.hero_class:
            parts.append(self.hero_class)
        if self.hp is not None and self.max_hp is not None:
            parts.append(f"HP {self.hp}/{self.max_hp}")
        if self.saved_at is not None:
            parts.append(self.saved_at.strftime("%Y-%m-%d %H:%M"))
        return ", ".join(parts) if parts else "saved game"

    def describe(self, *, selected: bool = False) -> str:
        """``Save slot N: ...`` line, marked in text when selected."""
        marker = " [selected]" if selected else ""
        return f"Save slot {self.slot}: {self.summary()}{marker}"


def _int_field(data: dict, key: str) -> int | None:
    value = data.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def read_save_slot_info(base_path: Path, slot: object) -> SaveSlotInfo:
    """Metadata for one slot; never raises and never writes."""
    number = normalize_save_slot(slot)
    path = save_slot_path(base_path, number)
    try:
        stat = path.stat()
    except OSError:
        return SaveSlotInfo(slot=number, path=path)
    saved_at = datetime.fromtimestamp(stat.st_mtime)
    if stat.st_size > MAX_SAVE_BYTES:
        return SaveSlotInfo(
            slot=number, path=path, exists=True,
            saved_at=saved_at, error="corrupt save (too large)",
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return SaveSlotInfo(
            slot=number, path=path, exists=True,
            saved_at=saved_at, error="corrupt save",
        )
    if not isinstance(data, dict) or data.get("format") != SAVE_FORMAT:
        return SaveSlotInfo(
            slot=number, path=path, exists=True,
            saved_at=saved_at, error="corrupt save",
        )
    player = data.get("player")
    player = player if isinstance(player, dict) else {}
    difficulty = data.get("difficulty")
    hero_class = data.get("hero_class")
    return SaveSlotInfo(
        slot=number,
        path=path,
        exists=True,
        level=_int_field(data, "level"),
        difficulty=difficulty if isinstance(difficulty, str) else None,
        hero_class=(
            hero_class.replace("_", " ").title()
            if isinstance(hero_class, str) and hero_class.strip()
            else DEFAULT_HERO_CLASS
        ),
        seed=_int_field(data, "seed"),
        turn_count=_int_field(data, "turn_count"),
        enemies_defeated=_int_field(data, "enemies_defeated"),
        hp=_int_field(player, "hp"),
        max_hp=_int_field(player, "max_hp"),
        saved_at=saved_at,
    )


def list_save_slots(base_path: Path) -> tuple[SaveSlotInfo, ...]:
    """Metadata for every slot, in slot order."""
    return tuple(
        read_save_slot_info(base_path, slot) for slot in SAVE_SLOTS
    )
