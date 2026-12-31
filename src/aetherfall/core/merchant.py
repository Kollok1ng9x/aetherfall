"""Gold economy and the dungeon merchant.

Design (conservative, deterministic, additive):

* Gold is a run resource like arrows: it starts at 0, is saved with
  the run (additive ``gold`` field; older saves load with 0), and is
  earned from defeated enemies and quests, spent at a merchant, and
  topped up by selling carried consumables back to the merchant at
  half their value (see "Buy-back" below). Gear, relics, arrows,
  and keys can never be sold, so equipment cannot be converted back
  into gold and the healing economy stays close to the tuned one:
  selling a potion returns only half its price, so buy-back smooths
  bad luck instead of funding a shopping loop.
* Drops are decided in :func:`gold_drop` from a caller-supplied seed
  (the game derives it from the level seed, the enemy's tile, and
  the kill count), so the same seed and the same kills always pay
  the same gold — including across save/load, because a counted
  kill is never counted (or paid) twice. Roughly a third of normal
  enemies drop a few coins; elites and the boss always pay. At the
  prices below, a floor's typical takings buy about half a health
  potion: the merchant is a supplement, never a replacement for
  the potions the floors already guarantee.
* The merchant is a friendly NPC on some floors from level 2
  (``data/merchant.json`` tunes chance/prices). Placement mirrors
  shrines: its own RNG stream (level seed + 11, after every other
  stream), rooms beyond the spawn room, never on the stairs, a
  trap/door/shrine/item/enemy tile, and outside the boss room on
  boss floors — so adding merchants never moves a seed's layout or
  spawns, and the shop is always reachable without a key. The tile
  stays floor in the grid; the hero bumps into the merchant (or
  presses the shop key beside them) to open the shop overlay.
  Enemies never target or displace the merchant, and blink scrolls
  never land on the merchant's tile.
* Stock is finite and level-gated (better goods deeper), filtered
  to item keys that exist in ``data/items.json`` — the antidote
  entry, for example, only appears once that item exists. Buying
  is a free action (like reading the inventory); drinking or
  throwing what you bought still costs its usual turn.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

MERCHANT_NAME = "Merchant"
MERCHANT_GLYPH = "$"
DEFAULT_MERCHANT_COLOR: Color = (245, 205, 80)

# (item key, price in gold, quantity stocked, first level offered).
# Prices are deliberately steep against drop income (see module
# docstring): a health potion costs about two floors of typical
# takings, so gold smooths bad luck instead of removing danger.
DEFAULT_STOCK: tuple[tuple[str, int, int, int], ...] = (
    ("health_potion", 30, 2, 2),
    ("arrows", 12, 2, 2),
    ("throwing_knives", 15, 2, 2),
    ("antidote", 20, 1, 2),
    ("stun_bomb", 25, 1, 2),
    ("smoke_bomb", 20, 1, 3),
    ("frost_bomb", 30, 1, 3),
    ("mapping_scroll", 30, 1, 3),
    ("adrenaline_draught", 40, 1, 3),
    ("briar_draught", 35, 1, 3),
    ("regeneration_potion", 45, 1, 4),
    ("blink_scroll", 40, 1, 4),
    ("greater_health_potion", 55, 1, 5),
)

DROP_CHANCE = 0.35
BOSS_GOLD = 40


@dataclass(frozen=True)
class MerchantSettings:
    """Validated merchant tuning from ``data/merchant.json``."""

    chance: float = 0.4
    min_level: int = 2
    # Price overrides by item key; keys not listed keep the
    # DEFAULT_STOCK price. Invalid entries are dropped, never fatal.
    prices: dict[str, int] = field(default_factory=dict)


DEFAULT_MERCHANT_SETTINGS = MerchantSettings()


def merchant_settings_from_template(template: object) -> MerchantSettings:
    """Build settings from a data entry, safely (shrine-style).

    Missing/invalid fields fall back field by field; ``chance`` is
    clamped to [0, 1] and prices must be positive integers, so a
    hand-edited ``data/merchant.json`` can tune the shop but never
    crash spawning or make goods free.
    """
    if not isinstance(template, dict):
        return DEFAULT_MERCHANT_SETTINGS
    chance = template.get("chance", DEFAULT_MERCHANT_SETTINGS.chance)
    if isinstance(chance, bool) or not isinstance(chance, (int, float)):
        chance = DEFAULT_MERCHANT_SETTINGS.chance
    min_level = template.get("min_level", DEFAULT_MERCHANT_SETTINGS.min_level)
    if isinstance(min_level, bool) or not isinstance(min_level, int):
        min_level = DEFAULT_MERCHANT_SETTINGS.min_level
    prices: dict[str, int] = {}
    raw_prices = template.get("prices", {})
    if isinstance(raw_prices, dict):
        for key, value in raw_prices.items():
            if (
                isinstance(key, str)
                and isinstance(value, int)
                and not isinstance(value, bool)
                and value >= 1
            ):
                prices[key] = value
    return MerchantSettings(
        chance=min(1.0, max(0.0, float(chance))),
        min_level=max(1, min_level),
        prices=prices,
    )


@dataclass
class StockEntry:
    """One line of merchant stock: an item key at a price, finite."""

    key: str
    price: int
    quantity: int = 1


@dataclass
class Merchant:
    """The friendly shopkeeper on the current floor, if any."""

    position: Point
    stock: list[StockEntry] = field(default_factory=list)
    name: str = MERCHANT_NAME
    glyph: str = MERCHANT_GLYPH
    color: Color = DEFAULT_MERCHANT_COLOR


def stock_for_level(
    level: int,
    *,
    available_keys: set[str] | None = None,
    prices: dict[str, int] | None = None,
) -> list[StockEntry]:
    """The stock a merchant on ``level`` offers, in display order.

    Level-gated per DEFAULT_STOCK; entries whose item key is not in
    ``available_keys`` (when given) are skipped, so stock can name
    items from data files that do not exist yet. ``prices`` overrides
    individual prices (data-file tuning).
    """
    overrides = prices or {}
    return [
        StockEntry(key=key, price=overrides.get(key, price), quantity=quantity)
        for key, price, quantity, min_level in DEFAULT_STOCK
        if level >= min_level
        and (available_keys is None or key in available_keys)
    ]


def place_merchant(
    grid: Grid,
    rooms: list[Room],
    settings: MerchantSettings,
    *,
    seed: int,
    level: int,
    occupied: set[Point],
    available_keys: set[str] | None = None,
    boss_floor: bool = False,
) -> Merchant | None:
    """Place this floor's merchant deterministically, or return None.

    Mirrors ``core/shrines.place_shrine``: the chance roll and tile
    choice draw from one caller-seeded RNG (the game passes level
    seed + 11) over sorted candidates in rooms beyond the spawn
    room — outside the boss room on boss floors — excluding every
    ``occupied`` tile. Same seed and level, same merchant (or same
    absence), with the same stock.
    """
    if level < settings.min_level or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= settings.chance:
        return None
    candidate_rooms = rooms[1:-1] if boss_floor else rooms[1:]
    candidates = sorted(
        {
            (x, y)
            for room in candidate_rooms
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    if not candidates:
        return None
    return Merchant(
        position=rng.choice(candidates),
        stock=stock_for_level(
            level, available_keys=available_keys, prices=settings.prices
        ),
    )


def gold_drop(
    *,
    level: int,
    is_elite: bool = False,
    is_boss: bool = False,
    seed: int,
    drop_chance: float = DROP_CHANCE,
) -> int:
    """Gold one defeated enemy pays; 0 for most normal enemies.

    Pure and deterministic in ``seed`` (the game derives it from
    the level seed, the enemy's tile, and the kill count). Bosses
    pay a flat purse, elites always pay a modest one, and normal
    enemies pay a few coins about a third of the time, scaling
    slowly with depth so deeper prices stay reachable.
    ``drop_chance`` overrides the normal-enemy pay chance (a
    cursed floor's richer hoards, core/cursed_floors.py); the
    default is exactly the historical behavior.
    """
    if is_boss:
        return BOSS_GOLD
    rng = random.Random(seed)
    if is_elite:
        return rng.randint(12, 20) + level
    if rng.random() >= drop_chance:
        return 0
    return rng.randint(3, 7) + level // 2


@dataclass(frozen=True)
class Purchase:
    """Outcome of one buy attempt; ``ok`` False changes nothing."""

    ok: bool
    key: str = ""
    price: int = 0
    reason: str = ""  # "sold_out" / "cannot_afford" / "no_such_entry"


def buy(merchant: Merchant, index: int, gold: int) -> Purchase:
    """Try to buy stock entry ``index`` (0-based) with ``gold``.

    On success the entry's quantity drops by one and the caller
    deducts ``price`` and grants the item; on failure the merchant
    is untouched, so a misclick never spends gold.
    """
    if not 0 <= index < len(merchant.stock):
        return Purchase(ok=False, reason="no_such_entry")
    entry = merchant.stock[index]
    if entry.quantity <= 0:
        return Purchase(ok=False, key=entry.key, price=entry.price,
                        reason="sold_out")
    if gold < entry.price:
        return Purchase(ok=False, key=entry.key, price=entry.price,
                        reason="cannot_afford")
    entry.quantity -= 1
    return Purchase(ok=True, key=entry.key, price=entry.price)


# -- buy-back: selling carried consumables -------------------------
#
# The merchant buys back consumables at half their value (rounded
# down, never less than 1 gold). Only things the hero uses up are
# sellable — potions, scrolls, bombs, smoke bombs, and draught-style
# consumables. Gear (weapons/armor), relics, ammunition (arrows and
# poison arrows), and keys are never sellable: they are either the
# hero's power curve or a spend-by-use resource whose value is its
# count, and letting them convert to gold would let a run cash out
# its build. A sold item simply leaves the inventory; it does not
# join the merchant's stock (the stock list is level-gated tuning,
# not a pawnshop shelf).

SELLABLE_KINDS = frozenset({"potion", "scroll", "bomb", "smoke", "consumable"})

# Base values for consumables the merchant does not stock, in the
# same range as their stocked peers (a full heal is worth more than
# the greater potion's 55; a longer smoke bomb a little more than
# the stocked one's 20). ``data/merchant.json`` price overrides
# apply to these keys too, exactly like stock prices.
CATALOG_VALUES: dict[str, int] = {
    "elixir_of_vigor": 80,
    "sunblood_tonic": 45,
    "haste_draught": 35,
    "stone_skin_elixir": 35,
    "ward_charm": 35,
    "reveal_scroll": 40,
    "vanishing_scroll": 40,
    "tempest_bomb": 35,
    "hearty_feast": 30,
    "dense_smoke_bomb": 25,
}

STOCK_PRICES: dict[str, int] = {
    key: price for key, price, _quantity, _min_level in DEFAULT_STOCK
}

# Display order for the sell list: stocked goods first (in stock
# order), then the rest of the valued catalog, then anything else a
# price override values, by key.
SELL_ORDER: tuple[str, ...] = tuple(STOCK_PRICES) + tuple(CATALOG_VALUES)


def catalog_price(key: str, prices: dict[str, int] | None = None) -> int | None:
    """The merchant's base value for ``key``, or None if unvalued.

    A ``data/merchant.json`` price override wins, then the stock
    price, then the catalog value for unstocked consumables. Keys
    with no value anywhere return None and cannot be sold.
    """
    if prices and key in prices:
        return prices[key]
    if key in STOCK_PRICES:
        return STOCK_PRICES[key]
    return CATALOG_VALUES.get(key)


def sell_price(
    key: str, kind: object, prices: dict[str, int] | None = None
) -> int | None:
    """Gold the merchant pays for one carried ``key``, or None.

    None when the item's ``kind`` is not sellable (gear, relics,
    ammo, keys, anything unknown) or when no value is known for
    the key. Otherwise half the base value, rounded down, with a
    floor of 1 gold so a sale always pays something.
    """
    if kind not in SELLABLE_KINDS:
        return None
    base = catalog_price(key, prices)
    if base is None:
        return None
    return max(1, base // 2)


@dataclass(frozen=True)
class SellEntry:
    """One sellable carried item: key, count carried, price each."""

    key: str
    count: int
    price: int


def sellable_entries(
    inventory: dict[str, int],
    templates: dict[str, dict],
    prices: dict[str, int] | None = None,
) -> list[SellEntry]:
    """The hero's sellable consumables, in stable display order.

    ``inventory`` maps item key to count carried (zero counts are
    skipped); ``templates`` is the item catalog (``data/items.json``
    shape) supplying each key's ``kind``. Only entries with a known
    sell price appear — this list is exactly what the shop's sell
    mode shows, so what is listed is what can be sold.
    """
    entries = []
    for key, count in inventory.items():
        if count <= 0:
            continue
        template = templates.get(key)
        if not isinstance(template, dict):
            continue
        price = sell_price(key, template.get("kind"), prices)
        if price is None:
            continue
        entries.append(SellEntry(key=key, count=count, price=price))
    order = {key: index for index, key in enumerate(SELL_ORDER)}
    entries.sort(key=lambda entry: (order.get(entry.key, len(order)), entry.key))
    return entries
