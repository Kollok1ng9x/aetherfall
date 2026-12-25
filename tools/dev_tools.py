#!/usr/bin/env python3
"""Developer tools CLI: seed inspector + spawn tester.

Opt-in and headless: nothing here runs during a normal launch,
and no command touches saves, records, or settings. It answers
the two questions a bug report usually needs — "what does this
seed derive?" and "what actually spawns on that floor?" — using
the game's real generation path, so the answers cannot drift
from play.

Usage (from the repository root)::

    python tools/dev_tools.py seed 1234 --depths 1-10
    python tools/dev_tools.py seed 1234 --depths 1,5,10 --json
    python tools/dev_tools.py spawns 1234 --depths 1-15
    python tools/dev_tools.py spawns 1234 --difficulty hard --class warden
    python tools/dev_tools.py templates

``spawns`` also checks spawn invariants per floor (walkable
tiles, no shared tiles, boss placement, stairs reachable) and
exits 1 if any floor fails, so it can gate a generation change.
The same reports are available at launch as ``aetherfall
--seed N --inspect-seed`` / ``--test-spawns``; the in-game half
is the F8 debug overlay behind ``--dev-tools``. See
``docs/DEV_TOOLS.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Headless by default: must be set before pygame is imported (via
# aetherfall.main). A caller-provided driver wins.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aetherfall.core.dev_tools import (
    format_seed_report,
    parse_depths,
    seed_report,
    spawn_summary,
)
from aetherfall.core.difficulty import (
    DEFAULT_DIFFICULTY,
    DIFFICULTY_ORDER,
)
from aetherfall.core.hero_classes import HERO_CLASS_ORDER
from aetherfall.core.seeds import parse_seed
from aetherfall.main import (
    Game,
    check_floor_spawns,
    load_enemy_templates,
    load_item_templates,
)


def _seed_value(text: str) -> int:
    try:
        return parse_seed(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _depths_value(text: str) -> list[int]:
    try:
        return parse_depths(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dev_tools",
        description="Aetherfall seed inspector and spawn tester.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    seed_cmd = sub.add_parser(
        "seed", help="what a run seed derives, per depth"
    )
    seed_cmd.add_argument("seed", type=_seed_value)
    seed_cmd.add_argument(
        "--depths", type=_depths_value, default=parse_depths("1-10"),
        metavar="DEPTHS", help="'5', '1,5,10', or '1-10' (default 1-10)",
    )
    seed_cmd.add_argument("--json", action="store_true")

    spawns_cmd = sub.add_parser(
        "spawns", help="generate floors and check their spawns"
    )
    spawns_cmd.add_argument("seed", type=_seed_value)
    spawns_cmd.add_argument(
        "--depths", type=_depths_value, default=parse_depths("1-10"),
        metavar="DEPTHS", help="'5', '1,5,10', or '1-10' (default 1-10)",
    )
    spawns_cmd.add_argument(
        "--difficulty", choices=DIFFICULTY_ORDER,
        default=DEFAULT_DIFFICULTY,
    )
    spawns_cmd.add_argument(
        "--class", dest="hero_class", choices=HERO_CLASS_ORDER,
        default=HERO_CLASS_ORDER[0],
    )
    spawns_cmd.add_argument("--json", action="store_true")

    sub.add_parser(
        "templates", help="enemy/item template keys generation can spawn"
    )
    return parser


def run_seed(args: argparse.Namespace) -> int:
    report = seed_report(args.seed, args.depths)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("\n".join(format_seed_report(report)))
    return 0


def run_spawns(args: argparse.Namespace) -> int:
    floors = []
    ok = True
    for depth in args.depths:
        game = Game(
            seed=args.seed,
            difficulty=args.difficulty,
            hero_class=args.hero_class,
            dev_tools=True,
        )
        game.level = depth
        game._generate_level()
        problems = check_floor_spawns(game)
        ok = ok and not problems
        floors.append({
            "depth": depth,
            "biome": game.biome.key,
            "floor_event": (
                game.floor_event.key if game.floor_event else None
            ),
            "hero_spawn": list(game.player.position),
            "stairs": list(game.stairs),
            "enemies": [
                {
                    "key": enemy.key,
                    "name": enemy.name,
                    "position": list(enemy.position),
                    "hp": enemy.hp,
                    "attack": enemy.attack,
                    "elite": enemy.is_elite,
                    "boss": enemy.is_boss,
                }
                for enemy in game.enemies if enemy.is_alive
            ],
            "items": [
                {"key": item.key, "position": list(item.position)}
                for item in game.items
            ],
            "summary": spawn_summary(
                enemies=game.enemies,
                items=game.items,
                traps=game.traps,
                shrines=game.shrines,
                doors=game.doors,
            ),
            "problems": problems,
        })
    report = {
        "seed": args.seed,
        "difficulty": args.difficulty,
        "hero_class": args.hero_class,
        "ok": ok,
        "floors": floors,
    }
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"Spawn test: seed {args.seed}, {args.difficulty}, "
            f"{args.hero_class}"
        )
        for floor in floors:
            summary = floor["summary"]
            event = floor["floor_event"] or "none"
            status = "ok" if not floor["problems"] else "FAIL"
            print(
                f"  depth {floor['depth']} ({floor['biome']}, "
                f"event {event}): {summary['enemies']} enemies, "
                f"{summary['elites']} elites, {summary['bosses']} "
                f"boss, {summary['items']} items, "
                f"{summary['traps']} traps, "
                f"{summary['shrines']} shrines, "
                f"{summary['doors']} doors — {status}"
            )
            for enemy in floor["enemies"]:
                flags = "".join(
                    " elite" if enemy["elite"] else "",
                ) + (" boss" if enemy["boss"] else "")
                print(
                    f"    {enemy['key']} at {enemy['position']} "
                    f"hp {enemy['hp']} atk {enemy['attack']}{flags}"
                )
            for problem in floor["problems"]:
                print(f"    ! {problem}")
    return 0 if ok else 1


def run_templates() -> int:
    enemies = load_enemy_templates()
    items = load_item_templates()
    print(f"Enemies ({len(enemies)}):")
    for key in sorted(enemies):
        template = enemies[key]
        boss = " boss" if template.get("boss") else ""
        print(
            f"  {key}: tier {template.get('tier', 1)} "
            f"hp {template.get('hp')} atk {template.get('attack')}"
            f"{boss}"
        )
    print(f"Items ({len(items)}):")
    for key in sorted(items):
        print(f"  {key}: {items[key].get('kind', '?')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "seed":
        return run_seed(args)
    if args.command == "spawns":
        return run_spawns(args)
    return run_templates()


if __name__ == "__main__":
    raise SystemExit(main())
