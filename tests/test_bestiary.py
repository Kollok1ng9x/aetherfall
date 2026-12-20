"""docs/ENEMIES.md must stay in sync with data/enemies.json."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENEMIES = json.loads((ROOT / "data" / "enemies.json").read_text(encoding="utf-8"))
BESTIARY = (ROOT / "docs" / "ENEMIES.md").read_text(encoding="utf-8")

ROW = re.compile(
    r"^\| `(?P<key>[a-z0-9_]+)` \| (?P<name>[^|]+?) \| (?P<tier>\d+) \| "
    r"(?P<hp>\d+) \| (?P<attack>\d+) \| (?P<defense>\d+) \| (?P<speed>\d+) \| "
    r"(?P<ranged>[^|]+?) \| (?P<status>[^|]+?) \| (?P<boss>[^|]+?) \|$",
    re.MULTILINE,
)


def rows():
    return {match["key"]: match.groupdict() for match in ROW.finditer(BESTIARY)}


def test_bestiary_covers_exactly_the_enemies_in_data():
    assert set(rows()) == set(ENEMIES)


def test_bestiary_names_and_stats_match_data():
    for key, enemy in ENEMIES.items():
        row = rows()[key]
        assert row["name"] == enemy["name"], key
        for field in ("tier", "hp", "attack", "defense", "speed"):
            assert int(row[field]) == enemy[field], (key, field)
        if "ranged_range" in enemy:
            ranged_attack = enemy.get("ranged_attack", enemy["attack"])
            assert row["ranged"] == (
                f"range {enemy['ranged_range']}, attack {ranged_attack}"
            ), key
        else:
            assert row["ranged"] == "—", key
        assert row["status"] == enemy.get("status_on_hit", "—"), key
        assert row["boss"] == ("yes" if enemy.get("boss") else "—"), key


def test_bestiary_rows_are_sorted_by_tier_then_name():
    order = [(int(row["tier"]), row["name"]) for row in rows().values()]
    assert order == sorted(order)


def test_every_enemy_has_a_field_note():
    for enemy in ENEMIES.values():
        assert f"**{enemy['name']}**" in BESTIARY, enemy["name"]
