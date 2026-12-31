"""Run statistics: per-floor damage, kills, items, and time.

A pure observer. ``Game`` feeds it snapshots (hero HP, enemy HP by
identity, inventory counts) and the tracker turns decreases into
damage dealt/taken and items used, attributed to the current
floor. Healing, pickups, and newly spawned enemies only move the
baseline, so they never count as negative damage or items. It is
never read by rules, spawns, or seeds.

Persisted additively in the run save (``run_stats``) and, as totals,
in the past-runs history; older saves/history load with zeroes.

Alongside the observer totals, ``RunStats`` carries plain run-event
counters (gold earned, bosses defeated, relics taken, fonts
channeled, vaults opened, cursed floors survived, forge imbues,
secret rooms found, gambler's chests played) that ``Game`` increments directly at each
event. They feed the end-of-run summary
screen and are persisted with the same additive contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MAX_FLOORS_KEPT = 200
MAX_ITEMS_KEPT = 64
BAR_WIDTH = 18

# Direct event counters, serialized as top-level ``run_stats`` keys.
EVENT_COUNTERS = (
    "gold_earned",
    "bosses_defeated",
    "relics_taken",
    "fonts_channeled",
    "vaults_opened",
    "cursed_floors_survived",
    "forge_imbues",
    "secrets_found",
    "gambles_played",
    "wishes_made",
)


@dataclass
class FloorStats:
    depth: int
    damage_dealt: int = 0
    damage_taken: int = 0
    kills: int = 0
    items_used: int = 0
    turns: int = 0


@dataclass
class RunStats:
    floors: dict[int, FloorStats] = field(default_factory=dict)
    items: dict[str, int] = field(default_factory=dict)
    elapsed_seconds: float = 0.0
    # Run-event counters (see EVENT_COUNTERS): incremented by Game
    # at the event itself, never derived from snapshots.
    gold_earned: int = 0
    bosses_defeated: int = 0
    relics_taken: int = 0
    fonts_channeled: int = 0
    vaults_opened: int = 0
    cursed_floors_survived: int = 0
    forge_imbues: int = 0
    secrets_found: int = 0
    gambles_played: int = 0
    wishes_made: int = 0
    # Observer baselines (transient, never serialized).
    _hero_hp: int | None = field(default=None, repr=False)
    _enemy_hp: dict[int, int] = field(default_factory=dict, repr=False)
    _inventory: dict[str, int] = field(default_factory=dict, repr=False)
    _kills_seen: int = field(default=0, repr=False)
    _turns_seen: int = field(default=0, repr=False)

    def floor(self, depth: int) -> FloorStats:
        return self.floors.setdefault(depth, FloorStats(depth=depth))

    @property
    def damage_dealt(self) -> int:
        return sum(f.damage_dealt for f in self.floors.values())

    @property
    def damage_taken(self) -> int:
        return sum(f.damage_taken for f in self.floors.values())

    @property
    def kills(self) -> int:
        return sum(f.kills for f in self.floors.values())

    @property
    def items_used(self) -> int:
        return sum(self.items.values())

    def reset_baseline(
        self,
        *,
        hero_hp: int,
        enemy_hp: dict[int, int],
        inventory: dict[str, int],
        kills: int,
        turns: int,
    ) -> None:
        """Snapshot without counting (new floor / load / new run)."""
        self._hero_hp = hero_hp
        self._enemy_hp = dict(enemy_hp)
        self._inventory = dict(inventory)
        self._kills_seen = kills
        self._turns_seen = turns

    def sync(
        self,
        *,
        depth: int,
        hero_hp: int,
        enemy_hp: dict[int, int],
        inventory: dict[str, int],
        kills: int,
        turns: int,
    ) -> None:
        """Fold HP/inventory decreases since the last snapshot in."""
        if self._hero_hp is None:
            self.reset_baseline(
                hero_hp=hero_hp, enemy_hp=enemy_hp,
                inventory=inventory, kills=kills, turns=turns,
            )
            return
        stats = self.floor(depth)
        if hero_hp < self._hero_hp:
            stats.damage_taken += self._hero_hp - hero_hp
        for key, hp in enemy_hp.items():
            before = self._enemy_hp.get(key)
            if before is not None and hp < before:
                stats.damage_dealt += before - hp
        for item_key, count in self._inventory.items():
            used = count - inventory.get(item_key, 0)
            if used > 0:
                stats.items_used += used
                self.items[item_key] = self.items.get(item_key, 0) + used
        if kills > self._kills_seen:
            stats.kills += kills - self._kills_seen
        if turns > self._turns_seen:
            stats.turns += turns - self._turns_seen
        self.reset_baseline(
            hero_hp=hero_hp, enemy_hp=enemy_hp,
            inventory=inventory, kills=kills, turns=turns,
        )

    def to_data(self) -> dict:
        data = {
            "floors": [
                {
                    "depth": f.depth,
                    "damage_dealt": f.damage_dealt,
                    "damage_taken": f.damage_taken,
                    "kills": f.kills,
                    "items_used": f.items_used,
                    "turns": f.turns,
                }
                for f in sorted(self.floors.values(), key=lambda f: f.depth)
            ],
            "items": dict(sorted(self.items.items())),
            "elapsed_seconds": round(self.elapsed_seconds, 3),
        }
        for name in EVENT_COUNTERS:
            data[name] = getattr(self, name)
        return data


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def stats_from_data(data: object) -> RunStats | None:
    """Validate additive save data; ``None`` when malformed."""
    if data is None:
        return RunStats()
    if not isinstance(data, dict):
        return None
    floors = data.get("floors", [])
    items = data.get("items", {})
    elapsed = data.get("elapsed_seconds", 0)
    if not isinstance(floors, list) or len(floors) > MAX_FLOORS_KEPT:
        return None
    if not isinstance(items, dict) or len(items) > MAX_ITEMS_KEPT:
        return None
    if (
        not isinstance(elapsed, (int, float))
        or isinstance(elapsed, bool)
        or not 0 <= elapsed <= 10**9
    ):
        return None
    counters = {}
    for name in EVENT_COUNTERS:
        value = data.get(name, 0)
        if not _is_int(value) or value < 0 or value > 10**9:
            return None
        counters[name] = value
    stats = RunStats(elapsed_seconds=float(elapsed), **counters)
    for entry in floors:
        if not isinstance(entry, dict):
            return None
        values = {}
        for name in (
            "depth", "damage_dealt", "damage_taken",
            "kills", "items_used", "turns",
        ):
            value = entry.get(name, 0)
            if not _is_int(value) or value < 0 or value > 10**9:
                return None
            values[name] = value
        if values["depth"] < 1 or values["depth"] in stats.floors:
            return None
        stats.floors[values["depth"]] = FloorStats(**values)
    for key, count in items.items():
        if not isinstance(key, str) or not _is_int(count) or count < 0:
            return None
        if count:
            stats.items[key] = count
    return stats


def format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _bar(value: int, peak: int) -> str:
    if value <= 0 or peak <= 0:
        return ""
    return "#" * max(1, round(BAR_WIDTH * value / peak))


def stats_lines(
    stats: RunStats,
    *,
    depth: int,
    turns: int,
    elapsed_seconds: float,
    item_names: dict[str, str] | None = None,
    max_floors: int = 10,
) -> list[str]:
    """Overlay text: totals, item breakdown, per-floor bars."""
    names = item_names or {}
    lines = [
        "Run statistics (free to read)",
        (
            f"Depth {depth} · {turns} turns · "
            f"time {format_duration(elapsed_seconds)} · "
            f"kills {stats.kills}"
        ),
        (
            f"Damage dealt {stats.damage_dealt} · "
            f"taken {stats.damage_taken} · "
            f"items used {stats.items_used}"
        ),
    ]
    if stats.items:
        breakdown = ", ".join(
            f"{names.get(key, key)} x{count}"
            for key, count in sorted(
                stats.items.items(), key=lambda kv: (-kv[1], kv[0])
            )[:6]
        )
        lines.append(f"Items: {breakdown}")
    floors = [stats.floors[d] for d in sorted(stats.floors)]
    if not floors:
        lines.append("No combat yet — descend and make some history.")
        return lines
    shown = floors[-max_floors:]
    if len(floors) > len(shown):
        lines.append(f"Per floor (latest {len(shown)} of {len(floors)}):")
    else:
        lines.append("Per floor (dealt / taken bars):")
    peak = max(
        max(f.damage_dealt, f.damage_taken) for f in shown
    ) or 1
    for f in shown:
        lines.append(
            f"L{f.depth:<3} dealt {f.damage_dealt:>4} "
            f"{_bar(f.damage_dealt, peak):<{BAR_WIDTH}} "
            f"taken {f.damage_taken:>4} "
            f"{_bar(f.damage_taken, peak):<{BAR_WIDTH}} "
            f"kills {f.kills} items {f.items_used}"
        )
    return lines


def mini_summary(stats: RunStats, elapsed_seconds: float) -> str:
    return (
        f"Dmg {stats.damage_dealt}/{stats.damage_taken} · "
        f"items {stats.items_used} · "
        f"{format_duration(elapsed_seconds)}"
    )
