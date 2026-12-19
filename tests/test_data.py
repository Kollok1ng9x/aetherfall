"""Validation tests for the JSON data files contributors edit."""

import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def load(name):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def test_enemies_have_required_fields():
    enemies = load("enemies.json")
    assert len(enemies) >= 6
    for key, enemy in enemies.items():
        assert enemy["name"], key
        assert enemy["hp"] > 0, key
        assert enemy["attack"] > 0, key
        assert enemy["defense"] >= 0, key
        assert enemy["speed"] > 0, key
        assert enemy["tier"] in (1, 2, 3), key
        assert len(enemy["color"]) == 3, key
        assert all(0 <= channel <= 255 for channel in enemy["color"]), key


def test_enemy_tiers_cover_early_and_late_game():
    tiers = {enemy["tier"] for enemy in load("enemies.json").values()}
    assert tiers == {1, 2, 3}


def test_items_have_required_fields():
    items = load("items.json")
    assert "health_potion" in items
    for key, item in items.items():
        assert item["name"], key
        assert item["kind"] == "potion", key
        assert item["heal"] > 0, key
        assert len(item["color"]) == 3, key
