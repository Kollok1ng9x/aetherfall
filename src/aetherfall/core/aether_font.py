"""The Aether Font: an optional floor objective with a risky channel.

Headless placement and boon rules, applied by the game layer truly
last in floor generation with their own RNG stream (level seed
+ 30), so a seed's layout and spawns are exactly what they were
before this feature — only a tile nothing else claimed can gain a
font:

* From ``min_level`` (2), some non-boss floors hold one Aether
  Font: a special tile in a normal room beyond the hero's spawn
  room. The tile stays floor in the grid, so field of view, line
  of sight, and enemy pathfinding treat it as passable with no
  special cases, and it never blocks a door or the stairs (it
  claims a tile after every other system has placed).
* Standing on the font, waiting channels it: ``channel_turns``
  (3) consecutive hero turns spent waiting on the tile, while
  enemies keep acting — that exposure is the risk. Taking damage
  during a channel turn (a foe's blow, a trap, a poison tick)
  breaks the channel and the progress is lost; so does spending
  a turn on anything else, or stepping off the tile. The game
  layer owns that turn bookkeeping; this module owns placement
  and the gift.
* Completing the channel grants one **boon for the rest of the
  run**, rolled from the same placement stream and stored in the
  save, so a font's gift is fixed the moment the floor is
  generated — save-scumming a reload can never re-roll it. The
  boons are modest and stack safely across fonts (each floor's
  font works once, then is inert scenery): ``attack`` (+1 attack
  via ``Fighter.font_attack_bonus``), ``defense`` (+1 defense
  via ``Fighter.font_defense_bonus``), or ``vigor`` (+10 max HP,
  and the same amount of healing, like a level-up's HP gain).
  The bonuses ride on the fighter like the campfire's, so
  swapping gear never loses them, and they save additively.
* Ignoring a font costs nothing: no stairs, loot, or progress is
  ever gated behind one.

Tuning lives in ``data/aether_font.json`` (one ``aether_font``
entry), mirroring ``data/sealed_vault.json``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aetherfall.core.combat import Fighter
from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

# The front end places fonts on the level-seed + 30 stream (the
# sealed vault's notes reserve +30 as unused; +28/+29 are the
# vault and its guardian).
FONT_STREAM_OFFSET = 30

DEFAULT_FONT_COLOR: Color = (140, 220, 255)

# The fixed boon set: keys stored in saves, names for the log.
FONT_BOONS = ("attack", "defense", "vigor")
BOON_NAMES = {
    "attack": "Aether Edge",
    "defense": "Aether Aegis",
    "vigor": "Aether Vigor",
}


@dataclass(frozen=True)
class AetherFontSettings:
    """Validated aether-font tuning from ``data/aether_font.json``."""

    name: str = "Aether Font"
    min_level: int = 2
    chance: float = 0.4
    channel_turns: int = 3
    attack_bonus: int = 1
    defense_bonus: int = 1
    max_hp_bonus: int = 10
    glyph: str = "Ω"
    color: Color = DEFAULT_FONT_COLOR


DEFAULT_AETHER_FONT_SETTINGS = AetherFontSettings()


def aether_font_settings_from_template(
    template: object,
) -> AetherFontSettings:
    """Build settings from the ``aether_font`` data entry, safely.

    Missing or invalid fields fall back to the defaults field by
    field, so a hand-edited ``data/aether_font.json`` can tune
    fonts but never crash generation: ``chance`` is clamped to
    [0, 1], ``channel_turns`` to [1, 10], and the boon magnitudes
    are floored at 0 (HP at 1, so vigor always does something).
    """
    if not isinstance(template, dict):
        return DEFAULT_AETHER_FONT_SETTINGS

    def _int(key: str, fallback: int, minimum: int, maximum: int) -> int:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, int):
            return fallback
        return min(maximum, max(minimum, value))

    def _float(key: str, fallback: float) -> float:
        value = template.get(key, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return fallback
        return float(value)

    name = template.get("name", DEFAULT_AETHER_FONT_SETTINGS.name)
    if not isinstance(name, str) or not name:
        name = DEFAULT_AETHER_FONT_SETTINGS.name
    glyph = template.get("glyph", DEFAULT_AETHER_FONT_SETTINGS.glyph)
    if not isinstance(glyph, str) or not glyph:
        glyph = DEFAULT_AETHER_FONT_SETTINGS.glyph
    raw_color = template.get("color", DEFAULT_AETHER_FONT_SETTINGS.color)
    if (
        isinstance(raw_color, (list, tuple))
        and len(raw_color) == 3
        and all(
            isinstance(channel, int)
            and not isinstance(channel, bool)
            and 0 <= channel <= 255
            for channel in raw_color
        )
    ):
        color: Color = (raw_color[0], raw_color[1], raw_color[2])
    else:
        color = DEFAULT_AETHER_FONT_SETTINGS.color
    return AetherFontSettings(
        name=name,
        min_level=_int(
            "min_level", DEFAULT_AETHER_FONT_SETTINGS.min_level, 1, 99
        ),
        chance=min(
            1.0,
            max(0.0, _float("chance", DEFAULT_AETHER_FONT_SETTINGS.chance)),
        ),
        channel_turns=_int(
            "channel_turns",
            DEFAULT_AETHER_FONT_SETTINGS.channel_turns,
            1,
            10,
        ),
        attack_bonus=_int(
            "attack_bonus", DEFAULT_AETHER_FONT_SETTINGS.attack_bonus, 0, 99
        ),
        defense_bonus=_int(
            "defense_bonus",
            DEFAULT_AETHER_FONT_SETTINGS.defense_bonus,
            0,
            99,
        ),
        max_hp_bonus=_int(
            "max_hp_bonus", DEFAULT_AETHER_FONT_SETTINGS.max_hp_bonus, 1, 999
        ),
        glyph=glyph[:1],
        color=color,
    )


@dataclass
class AetherFont:
    """One placed Aether Font on the current floor.

    The boon and its magnitudes are copied from the settings at
    placement (like a shrine's ``heal_fraction``), so a save keeps
    the exact gift the floor generated even if the data file is
    tuned afterwards. ``boon`` is one of :data:`FONT_BOONS`.
    """

    position: Point
    boon: str
    name: str = "Aether Font"
    glyph: str = "Ω"
    color: Color = DEFAULT_FONT_COLOR
    channel_turns: int = 3
    attack_bonus: int = 1
    defense_bonus: int = 1
    max_hp_bonus: int = 10
    spent: bool = False


def place_aether_font(
    grid: Grid,
    rooms: list[Room],
    settings: AetherFontSettings = DEFAULT_AETHER_FONT_SETTINGS,
    *,
    seed: int,
    level: int,
    occupied: set[Point] | frozenset[Point] = frozenset(),
    boss_floor: bool = False,
) -> AetherFont | None:
    """Place this floor's Aether Font deterministically, or None.

    ``occupied`` must include every tile another system claimed
    (hero spawn, stairs, enemies, items, traps, doors, shrines,
    the vault, decor, ...), so the font never shares or replaces
    a tile. Candidates are walkable tiles in rooms beyond the
    spawn room. The chance roll, the tile choice, and the boon
    roll draw from the one stream in that order, so the same
    seed and level always produce the same font (or the same
    absence) with the same gift. Boss floors and floors below
    ``min_level`` never hold one.
    """
    if boss_floor or level < settings.min_level or len(rooms) < 2:
        return None
    rng = random.Random(seed)
    if rng.random() >= settings.chance:
        return None
    candidates = sorted(
        {
            (x, y)
            for room in rooms[1:]
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )
    if not candidates:
        return None
    position = rng.choice(candidates)
    boon = rng.choice(FONT_BOONS)
    return AetherFont(
        position=position,
        boon=boon,
        name=settings.name,
        glyph=settings.glyph,
        color=settings.color,
        channel_turns=settings.channel_turns,
        attack_bonus=settings.attack_bonus,
        defense_bonus=settings.defense_bonus,
        max_hp_bonus=settings.max_hp_bonus,
    )


def aether_font_at(
    font: AetherFont | None, position: Point
) -> AetherFont | None:
    if font is not None and font.position == position:
        return font
    return None


def boon_summary(font: AetherFont) -> str:
    """One-line description of the font's gift, for the log."""
    name = BOON_NAMES.get(font.boon, "Aether Gift")
    if font.boon == "attack":
        return f"{name} — +{font.attack_bonus} attack for the rest of the run"
    if font.boon == "defense":
        return (
            f"{name} — +{font.defense_bonus} defense for the rest of the run"
        )
    return f"{name} — +{font.max_hp_bonus} max HP for the rest of the run"


def apply_font_boon(font: AetherFont, fighter: Fighter) -> str | None:
    """Grant the font's boon to ``fighter`` once; None if spent.

    Marks the font spent and returns the boon summary for the
    log. Attack/defense ride on the fighter's additive font
    bonuses (folded into ``effective_attack``/``effective_defense``
    in core/combat.py); vigor raises max HP and heals the same
    amount, the way a level-up's max-HP gain does, so it can
    never overheal past the new cap.
    """
    if font.spent:
        return None
    font.spent = True
    if font.boon == "attack":
        fighter.font_attack_bonus += font.attack_bonus
    elif font.boon == "defense":
        fighter.font_defense_bonus += font.defense_bonus
    else:  # vigor
        fighter.max_hp += font.max_hp_bonus
        fighter.hp = min(fighter.max_hp, fighter.hp + font.max_hp_bonus)
    return boon_summary(font)
