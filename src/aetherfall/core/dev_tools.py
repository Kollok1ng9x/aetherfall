"""Opt-in developer tools: seed inspection and spawn summaries.

Pure and headless (no pygame import), like the rest of ``core/``.
Nothing here is reachable in a normal run: the debug overlay only
opens when the front end was launched with ``--dev-tools`` (or a
``Game`` was constructed with ``dev_tools=True``), and the seed /
spawn reports are printed by ``tools/dev_tools.py`` or the
``--inspect-seed`` / ``--test-spawns`` launch flags, which exit
before the game window opens. Dev state is never saved in a run,
so a save made with the tools on loads identically with them off.

The reports deliberately reuse the game's own derivation rules
(level seed, biome bands, depth-event roll) instead of copying
them, so what the inspector prints is what generation will do.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from aetherfall.core.biomes import biome_for_depth
from aetherfall.core.depth_events import roll_floor_event
from aetherfall.core.seeds import parse_seed

# Every floor derives from ``seed + (depth - 1) * LEVEL_SEED_STEP``
# (``Game._level_seed``); each system then rolls on its own stream
# at a fixed offset from that level seed, so adding a system never
# shifts another system's rolls for a seed. This table is the map
# a developer needs when a spawn looks wrong: it names which stream
# to reproduce. Offsets +11 is reserved by the merchant branch and
# is listed so nobody reuses it by accident.
LEVEL_SEED_STEP = 7919

RNG_STREAMS: tuple[tuple[int, str], ...] = (
    (0, "layout"),
    (1, "enemies"),
    (2, "items"),
    (3, "traps"),
    (4, "elites"),
    (5, "locked door"),
    (6, "healing shrine"),
    (7, "ward shrine"),
    (8, "pillars"),
    (9, "vault"),
    (10, "decor"),
    (11, "merchant (reserved)"),
    (12, "depth event"),
    (13, "quiet removals"),
    (14, "rich-veins bonus items"),
    (15, "elite affixes"),
)

MAX_INSPECT_DEPTH = 200


def validate_depth(depth: object) -> int:
    """Return ``depth`` as an int in the inspectable range.

    Raises a readable ``ValueError`` for booleans, non-integers,
    and depths outside 1..``MAX_INSPECT_DEPTH`` — deep enough for
    any real run, shallow enough that a typo cannot make the CLI
    generate floors forever.
    """
    if isinstance(depth, bool) or not isinstance(depth, int):
        raise ValueError("Depth must be a whole number.")  # noqa: TRY004
    if not 1 <= depth <= MAX_INSPECT_DEPTH:
        raise ValueError(
            f"Depth must be between 1 and {MAX_INSPECT_DEPTH}."
        )
    return depth


def level_seed_for(seed: int, depth: int) -> int:
    """The floor seed ``Game`` derives for ``depth`` of ``seed``."""
    return parse_seed(seed) + (validate_depth(depth) - 1) * LEVEL_SEED_STEP


def parse_depths(spec: str) -> list[int]:
    """Parse a depth spec: ``"5"``, ``"1,5,10"``, or ``"1-10"``.

    Ranges may be mixed with singles (``"1-3,5,10"``); duplicates
    are dropped, order is preserved. Raises ``ValueError`` with a
    readable reason for empty/garbled/reversed specs.
    """
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("Depths must look like '5', '1,5,10', or '1-10'.")
    depths: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"Invalid depth spec {spec!r}: empty entry.")
        if "-" in part:
            start_text, _, end_text = part.partition("-")
            try:
                start, end = int(start_text), int(end_text)
            except ValueError:
                raise ValueError(
                    f"Invalid depth range {part!r}: use e.g. '1-10'."
                ) from None
            if end < start:
                raise ValueError(
                    f"Invalid depth range {part!r}: end before start."
                )
            candidates: Iterable[int] = range(start, end + 1)
        else:
            try:
                candidates = [int(part)]
            except ValueError:
                raise ValueError(
                    f"Invalid depth {part!r}: whole numbers only."
                ) from None
        for depth in candidates:
            validate_depth(depth)
            if depth not in depths:
                depths.append(depth)
    return depths


def floor_seed_report(seed: int, depth: int) -> dict[str, Any]:
    """Everything generation derives from the seed alone, one floor.

    Biome and depth event are pure functions of seed + depth, so
    they are reported exactly; layout/spawns additionally depend
    on difficulty (enemy scaling/counts) and are left to the spawn
    tester, which builds the real floor.
    """
    depth = validate_depth(depth)
    level_seed = level_seed_for(seed, depth)
    biome = biome_for_depth(depth)
    event = roll_floor_event(level_seed, depth)
    return {
        "depth": depth,
        "level_seed": level_seed,
        "biome": biome.key,
        "biome_name": biome.name,
        "boss_floor": depth % 5 == 0,
        "floor_event": event.key if event is not None else None,
        "streams": {
            name: level_seed + offset for offset, name in RNG_STREAMS
        },
    }


def seed_report(seed: int, depths: Iterable[int]) -> dict[str, Any]:
    """Seed-inspector report for one run seed over ``depths``."""
    seed = parse_seed(seed)
    floors = [floor_seed_report(seed, depth) for depth in depths]
    if not floors:
        raise ValueError("Inspect at least one depth.")
    return {"seed": seed, "floors": floors}


def format_seed_report(report: Mapping[str, Any]) -> list[str]:
    """Human-readable seed-inspector lines for ``seed_report``."""
    lines = [f"Seed {report['seed']}"]
    for floor in report["floors"]:
        event = floor["floor_event"] or "none"
        boss = " boss floor" if floor["boss_floor"] else ""
        lines.append(
            f"  depth {floor['depth']}: level seed "
            f"{floor['level_seed']}, {floor['biome_name']}, "
            f"event {event}{boss}"
        )
    streams = ", ".join(
        f"+{offset} {name}" for offset, name in RNG_STREAMS
    )
    lines.append(f"  RNG streams (level seed + offset): {streams}")
    return lines


def count_by_key(objects: Iterable[Any], attr: str = "key") -> dict[str, int]:
    """Sorted ``{key: count}`` for spawned objects (enemies/items/...)."""
    counts = Counter(str(getattr(obj, attr, "") or "?") for obj in objects)
    return dict(sorted(counts.items()))


def format_counts(counts: Mapping[str, int]) -> str:
    """``"cave_bat x3, goblin x1"`` or ``"none"`` for an empty floor."""
    if not counts:
        return "none"
    return ", ".join(f"{key} x{count}" for key, count in counts.items())


def spawn_summary(
    *,
    enemies: Iterable[Any],
    items: Iterable[Any],
    traps: Iterable[Any],
    shrines: Iterable[Any],
    doors: Iterable[Any],
) -> dict[str, Any]:
    """Counts a spawn tester asserts on, from live floor objects.

    Duck-typed on purpose: ``core`` must not import ``main``, and
    the tester passes the real ``Fighter``/``Item``/``Trap`` lists
    off a generated ``Game``.
    """
    living = [enemy for enemy in enemies if enemy.is_alive]
    item_list, trap_list = list(items), list(traps)
    shrine_list, door_list = list(shrines), list(doors)
    return {
        "enemies": len(living),
        "enemies_by_key": count_by_key(living),
        "elites": sum(1 for enemy in living if enemy.is_elite),
        "bosses": sum(1 for enemy in living if enemy.is_boss),
        "items": len(item_list),
        "items_by_key": count_by_key(item_list),
        "traps": len(trap_list),
        "traps_by_key": count_by_key(trap_list),
        "shrines": len(shrine_list),
        "shrines_by_key": count_by_key(shrine_list),
        "doors": len(door_list),
    }
