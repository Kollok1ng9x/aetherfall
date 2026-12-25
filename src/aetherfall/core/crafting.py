"""Crafting: combine two carried consumables into a stronger one.

Pure rules only — no pygame, no data-file loading, no RNG. A recipe
names item keys from ``data/items.json``; the game layer resolves
display names from the templates and owns the turn cost (crafting
anywhere spends the hero's turn; crafting while standing on a
*ready* shrine is free and does not spend the shrine — see
``Game.craft`` in the front end).

Design rules, kept deliberately conservative:

* Every recipe consumes exactly two consumables and yields one
  stronger variant, so crafting is a tempo trade (a turn now, and
  two items become one) rather than free power. The healing chain
  is exact: 15 + 15 = 30, and two greater potions become the
  full-heal elixir.
* Nothing here reads seeds, spawns, or the map, so a seed's dungeon
  is identical whether or not the hero ever crafts.
* Ingredients are never equipment, ammunition, or brass keys:
  only consumables the hero could have spent anyway.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Recipe:
    """One crafting recipe: two inputs in, one stronger item out."""

    key: str
    inputs: tuple[tuple[str, int], ...]
    output: str
    output_count: int = 1
    blurb: str = ""

    @property
    def input_count(self) -> int:
        return sum(count for _item, count in self.inputs)


# Digit order in the crafting overlay is this order (1-6). Keep the
# healing chain first: it is the recipe a new player meets first.
RECIPES: tuple[Recipe, ...] = (
    Recipe(
        key="greater_health_potion",
        inputs=(("health_potion", 2),),
        output="greater_health_potion",
        blurb="heal 30 HP, cure poison",
    ),
    Recipe(
        key="elixir_of_vigor",
        inputs=(("greater_health_potion", 2),),
        output="elixir_of_vigor",
        blurb="heal to full, cure poison",
    ),
    Recipe(
        key="sunblood_tonic",
        inputs=(("health_potion", 1), ("regeneration_potion", 1)),
        output="sunblood_tonic",
        blurb="heal 20, cure, regen",
    ),
    Recipe(
        key="tempest_bomb",
        inputs=(("stun_bomb", 1), ("frost_bomb", 1)),
        output="tempest_bomb",
        blurb="throw: stuns and freezes",
    ),
    Recipe(
        key="vanishing_scroll",
        inputs=(("blink_scroll", 1), ("smoke_bomb", 1)),
        output="vanishing_scroll",
        blurb="blink + smoke cover",
    ),
    Recipe(
        key="dense_smoke_bomb",
        inputs=(("smoke_bomb", 2),),
        output="dense_smoke_bomb",
        blurb="smoke suppresses aim for 6 turns",
    ),
)

RECIPE_KEYS: tuple[str, ...] = tuple(recipe.key for recipe in RECIPES)


def recipe_for_key(key: object) -> Recipe | None:
    """The recipe named ``key``, or None for anything unknown."""
    if not isinstance(key, str):
        return None
    for recipe in RECIPES:
        if recipe.key == key:
            return recipe
    return None


def missing_ingredients(
    inventory: dict[str, int], recipe: Recipe
) -> dict[str, int]:
    """How many more of each input ``inventory`` lacks ({} if ready).

    Negative or non-integer counts in a hand-edited inventory are
    treated as zero rather than crashing or going negative.
    """
    missing: dict[str, int] = {}
    for item_key, needed in recipe.inputs:
        have = inventory.get(item_key, 0)
        if not isinstance(have, int) or isinstance(have, bool) or have < 0:
            have = 0
        if have < needed:
            missing[item_key] = needed - have
    return missing


def can_craft(inventory: dict[str, int], recipe: Recipe) -> bool:
    """True when ``inventory`` holds every input of ``recipe``."""
    return not missing_ingredients(inventory, recipe)


def apply_craft(
    inventory: dict[str, int], recipe: Recipe
) -> dict[str, int] | None:
    """Return a new inventory with ``recipe`` applied, or None.

    The input mapping is never mutated. ``None`` means the
    ingredients were not all there, so nothing was spent — a failed
    craft can never eat half a recipe. Zero counts are kept (the
    inventory's existing shape), never driven negative.
    """
    if not can_craft(inventory, recipe):
        return None
    result = dict(inventory)
    for item_key, needed in recipe.inputs:
        result[item_key] = result.get(item_key, 0) - needed
    result[recipe.output] = result.get(recipe.output, 0) + recipe.output_count
    return result
