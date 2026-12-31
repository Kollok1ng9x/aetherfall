"""Arena mode: single-room waves, score, between-wave choices.

Arena is a score-attack side mode, deliberately separate from a
dungeon run: one open room, escalating waves of the usual enemies
(a boss every fifth wave), points for kills and cleared waves, and
a breather choice after each wave — mend, take supplies, or press
on for bonus score. It never touches the dungeon best-run records
or past-runs history; its own best lives in ``arena.json`` beside
them (``$AETHERFALL_ARENA_RECORDS`` overrides).

This module is pure data/rules plus that small best-file store:
room geometry, wave composition numbers, score values, choice
amounts, and load/update of the arena best (loading never raises,
writes are atomic, exactly like ``core/records.py``). ``main.Game``
owns spawning, combat, and the choice overlay.

Endless Arena is the arena's open-ended variant: a separate
launch (menu **F** or ``--arena-endless``) whose waves run until
the hero falls. Its first ten waves use the fixed arena's exact
formulas; past wave 10 the endless formulas below keep growing
composition and stat scaling where the fixed ones level off.
The endless best lives in the same ``arena.json`` file, in its
own ``endless_best`` section beside ``best``; the two sections
never overwrite each other and the fixed arena's rules and best
are untouched.
"""

from __future__ import annotations

import datetime
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

from aetherfall.core.difficulty import DIFFICULTIES
from aetherfall.core.hero_classes import DEFAULT_HERO_CLASS, HERO_CLASSES

ARENA_FORMAT = "aetherfall-arena"
ARENA_VERSION = 1

# Fixed arena geometry inside the standard 44x28 board: one open
# room with four cover pillars (placed by the game layer), so
# positioning and line of sight matter but navigation never does.
ROOM_X = 6
ROOM_Y = 4
ROOM_WIDTH = 32
ROOM_HEIGHT = 20
HERO_START = (22, 14)
# The save format requires a stairs tile; in the arena this is the
# sealed gate at the room's top edge. It is never drawn or marked
# as stairs and descending there is refused with an arena message.
GATE_TILE = (22, 4)
PILLARS = ((14, 8), (29, 8), (14, 19), (29, 19))

# Wave spawn gates around the room's edge, in a fixed order; the
# game layer shuffles them with the wave's seeded RNG. Sixteen
# points cover the largest wave with room to spare.
SPAWN_POINTS = (
    (8, 6), (22, 5), (35, 6), (36, 14),
    (35, 21), (22, 22), (8, 21), (7, 14),
    (14, 5), (29, 5), (36, 9), (36, 18),
    (29, 22), (14, 22), (7, 18), (7, 9),
)

# Between-wave choices, in overlay order (keys 1/2/3).
ARENA_CHOICES = ("heal", "supplies", "press_on")

# Mend restores this fraction of max HP (rounded up).
HEAL_FRACTION = 0.4
# Supplies: one health potion, arrows, and a smoke bomb.
SUPPLY_ARROWS = 6


def wave_enemy_count(wave: int) -> int:
    """Regular enemies in ``wave`` (the boss is extra on boss waves).

    Grows by one per wave from 3, capped so the room never becomes
    a solid wall of foes; boss waves trade numbers for the boss.
    """
    wave = max(1, wave)
    if wave_is_boss(wave):
        return min(2 + wave // 5, 6)
    return min(2 + wave, 12)


def wave_max_tier(wave: int) -> int:
    """Highest enemy tier a wave may draw from."""
    if wave <= 1:
        return 1
    if wave <= 3:
        return 2
    return 3


def wave_is_boss(wave: int) -> bool:
    """Every fifth wave is a boss wave, like every fifth level."""
    return wave >= 5 and wave % 5 == 0


def wave_scaling_level(wave: int) -> int:
    """Dungeon level whose difficulty bonuses a wave uses.

    Scaling advances every two waves rather than every wave: the
    arena already escalates through numbers, tiers, elites, and
    bosses, and full per-level stat growth on top would end most
    runs before the first boss.
    """
    return 1 + (max(1, wave) - 1) // 2


# -- endless arena wave rules -----------------------------------------
#
# Waves 1..ENDLESS_FORMULA_WAVE are the fixed arena's waves,
# formula for formula, so an endless attempt opens exactly like a
# fixed one. Past that wave the fixed formulas level off (count
# capped at 12, scaling every two waves); the endless ones keep
# growing so the mode stays endless in pressure, not just in name.

ENDLESS_FORMULA_WAVE = 10


def endless_wave_enemy_count(wave: int) -> int:
    """Regular enemies in endless ``wave`` (boss extra, as usual).

    Waves 1-10 match ``wave_enemy_count`` exactly. Beyond that,
    regular waves keep the +1-per-wave growth the fixed arena
    stops at 12, up to 15 (the sixteen spawn gates still leave a
    tile for the boss), and boss waves keep their +1-per-boss-wave
    growth past the fixed cap of 6, up to 10.
    """
    wave = max(1, wave)
    if wave <= ENDLESS_FORMULA_WAVE:
        return wave_enemy_count(wave)
    if wave_is_boss(wave):
        return min(2 + wave // 5, 10)
    return min(2 + wave, 15)


def endless_wave_scaling_level(wave: int) -> int:
    """Dungeon level whose difficulty bonuses an endless wave uses.

    Waves 1-10 match ``wave_scaling_level`` exactly (wave 10 uses
    level 5). Beyond that, scaling advances every wave instead of
    every two: level ``wave - 5``.
    """
    wave = max(1, wave)
    if wave <= ENDLESS_FORMULA_WAVE:
        return wave_scaling_level(wave)
    return wave - 5


def kill_score(tier: int, *, is_elite: bool = False,
               is_boss: bool = False) -> int:
    """Points for one defeated enemy, by tier with elite/boss bonus."""
    if is_boss:
        return 1000
    score = 100 * max(1, tier)
    if is_elite:
        score += 150
    return score


def wave_clear_bonus(wave: int) -> int:
    """Points for clearing ``wave`` outright."""
    return 250 * max(1, wave)


def press_on_bonus(wave: int) -> int:
    """Extra points for skipping the breather after ``wave``."""
    return 150 + 50 * max(1, wave)


def heal_choice_amount(max_hp: int) -> int:
    """HP the mend choice restores before the max-HP cap."""
    return math.ceil(max(1, max_hp) * HEAL_FRACTION)


def arena_summary_line(
    version: str,
    difficulty_label: str,
    *,
    seed: int,
    wave: int,
    score: int,
    kills: int,
    turns: int,
    hero_class_label: str | None = None,
    mode_label: str = "Arena",
) -> str:
    """Copy-friendly one-line arena summary, mirroring the run line."""
    kill_word = "kill" if kills == 1 else "kills"
    turn_word = "turn" if turns == 1 else "turns"
    class_text = f" {hero_class_label}" if hero_class_label else ""
    return (
        f"Aetherfall {version} | {mode_label} | "
        f"{difficulty_label}{class_text} | "
        f"seed {seed} | wave {wave} | score {score} | "
        f"{kills} {kill_word} | {turns} {turn_word} | fallen"
    )


# -- arena best (separate from dungeon records/history) --------------


@dataclass(frozen=True)
class ArenaBest:
    """The best finished arena attempt (score, then wave, then kills)."""

    score: int
    wave: int
    kills: int = 0
    turns: int = 0
    seed: int | None = None
    difficulty: str = "normal"
    hero_class: str = DEFAULT_HERO_CLASS
    date: str = ""

    def beats(self, other: ArenaBest | None) -> bool:
        if other is None:
            return True
        return (self.score, self.wave, self.kills) > (
            other.score, other.wave, other.kills
        )

    def describe(self) -> str:
        return (
            f"score {self.score}, wave {self.wave}, "
            f"{self.kills} {'kill' if self.kills == 1 else 'kills'}"
        )


@dataclass(frozen=True)
class ArenaRecordUpdate:
    """Outcome of offering a finished arena attempt to the best file."""

    is_new_best: bool
    previous: ArenaBest | None
    current: ArenaBest
    saved: bool


def default_arena_records_path() -> Path:
    """Where the arena best lives, overridable for tests/portable runs."""
    override = os.environ.get("AETHERFALL_ARENA_RECORDS")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "arena.json"


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _best_from_data(data: object) -> ArenaBest | None:
    if not isinstance(data, dict):
        return None
    score = data.get("score")
    wave = data.get("wave")
    kills = data.get("kills", 0)
    turns = data.get("turns", 0)
    seed = data.get("seed")
    difficulty = data.get("difficulty", "normal")
    hero_class = data.get("hero_class", DEFAULT_HERO_CLASS)
    date = data.get("date", "")
    if not (_is_int(score) and score >= 0):  # type: ignore[operator]
        return None
    if not (_is_int(wave) and wave >= 1):  # type: ignore[operator]
        return None
    if not (_is_int(kills) and kills >= 0):  # type: ignore[operator]
        return None
    if not (_is_int(turns) and turns >= 0):  # type: ignore[operator]
        return None
    if seed is not None and not _is_int(seed):
        return None
    if difficulty not in DIFFICULTIES or hero_class not in HERO_CLASSES:
        return None
    if not isinstance(date, str):
        return None
    if date:
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            return None
    return ArenaBest(
        score=score,  # type: ignore[arg-type]
        wave=wave,  # type: ignore[arg-type]
        kills=kills,  # type: ignore[arg-type]
        turns=turns,  # type: ignore[arg-type]
        seed=seed,
        difficulty=difficulty,  # type: ignore[arg-type]
        hero_class=hero_class,  # type: ignore[arg-type]
        date=date,
    )


def _read_arena_file(path: Path) -> dict | None:
    """The arena file's parsed top-level object, or ``None``."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def load_arena_best(path: Path | None = None) -> ArenaBest | None:
    """Stored arena best; missing/corrupt data yields ``None``."""
    target = path if path is not None else default_arena_records_path()
    data = _read_arena_file(target)
    if data is None:
        return None
    if "best" in data:
        data = data.get("best")  # type: ignore[assignment]
    return _best_from_data(data)


def load_arena_endless_best(path: Path | None = None) -> ArenaBest | None:
    """Stored endless-arena best (the ``endless_best`` section).

    Same ``ArenaBest`` shape and score/wave/kills ordering as the
    fixed arena's best, kept in its own section of the same file;
    a file written before the endless mode existed simply has no
    section and yields ``None``.
    """
    target = path if path is not None else default_arena_records_path()
    data = _read_arena_file(target)
    if data is None:
        return None
    return _best_from_data(data.get("endless_best"))


def _best_to_section(best: ArenaBest) -> dict:
    return {
        "score": best.score,
        "wave": best.wave,
        "kills": best.kills,
        "turns": best.turns,
        "seed": best.seed,
        "difficulty": best.difficulty,
        "hero_class": best.hero_class,
        "date": best.date,
    }


def arena_best_to_data(best: ArenaBest) -> dict:
    return {
        "format": ARENA_FORMAT,
        "version": ARENA_VERSION,
        "best": _best_to_section(best),
    }


def _write_arena_file(
    path: Path,
    *,
    best: ArenaBest | None,
    endless_best: ArenaBest | None,
) -> bool:
    """Atomically write the arena file with the given sections.

    Either section may be ``None`` (absent); the caller passes the
    other mode's current best through so an update to one section
    never erases the other.
    """
    data: dict = {"format": ARENA_FORMAT, "version": ARENA_VERSION}
    if best is not None:
        data["best"] = _best_to_section(best)
    if endless_best is not None:
        data["endless_best"] = _best_to_section(endless_best)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError:
        return False
    return True


def _make_best(
    *,
    score: int,
    wave: int,
    kills: int,
    turns: int,
    seed: int | None,
    difficulty: str,
    hero_class: str,
    date: str | None,
) -> ArenaBest:
    return ArenaBest(
        score=score,
        wave=wave,
        kills=kills,
        turns=turns,
        seed=seed,
        difficulty=difficulty if difficulty in DIFFICULTIES else "normal",
        hero_class=(
            hero_class if hero_class in HERO_CLASSES else DEFAULT_HERO_CLASS
        ),
        date=date if date is not None else datetime.date.today().isoformat(),
    )


def update_arena_best(
    path: Path,
    *,
    score: int,
    wave: int,
    kills: int = 0,
    turns: int = 0,
    seed: int | None = None,
    difficulty: str = "normal",
    hero_class: str = DEFAULT_HERO_CLASS,
    date: str | None = None,
) -> ArenaRecordUpdate:
    """Offer a finished attempt; persist it only if it beats the best.

    Never raises: a corrupt existing file is treated as no best,
    and an unwritable target reports ``saved=False`` while the
    caller can still celebrate the score in memory. The endless
    section, when present, is carried through untouched.
    """
    current = _make_best(
        score=score, wave=wave, kills=kills, turns=turns, seed=seed,
        difficulty=difficulty, hero_class=hero_class, date=date,
    )
    previous = load_arena_best(path)
    if not current.beats(previous):
        return ArenaRecordUpdate(
            is_new_best=False, previous=previous,
            current=current, saved=False,
        )
    saved = _write_arena_file(
        path, best=current, endless_best=load_arena_endless_best(path)
    )
    return ArenaRecordUpdate(
        is_new_best=True, previous=previous,
        current=current, saved=saved,
    )


def update_arena_endless_best(
    path: Path,
    *,
    score: int,
    wave: int,
    kills: int = 0,
    turns: int = 0,
    seed: int | None = None,
    difficulty: str = "normal",
    hero_class: str = DEFAULT_HERO_CLASS,
    date: str | None = None,
) -> ArenaRecordUpdate:
    """Offer a finished endless attempt to the ``endless_best``.

    The endless counterpart of ``update_arena_best``: same shape,
    same ordering, same never-raises contract, and the fixed
    arena's ``best`` section is carried through untouched.
    """
    current = _make_best(
        score=score, wave=wave, kills=kills, turns=turns, seed=seed,
        difficulty=difficulty, hero_class=hero_class, date=date,
    )
    previous = load_arena_endless_best(path)
    if not current.beats(previous):
        return ArenaRecordUpdate(
            is_new_best=False, previous=previous,
            current=current, saved=False,
        )
    saved = _write_arena_file(
        path, best=load_arena_best(path), endless_best=current
    )
    return ArenaRecordUpdate(
        is_new_best=True, previous=previous,
        current=current, saved=saved,
    )
