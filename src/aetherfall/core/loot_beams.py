"""Loot rarity beams (presentation only).

A dropped item on a visible floor tile gets a soft vertical light
beam plus a ground glow ring, so loot reads at a glance across a
room and the good stuff stands taller: beam height, width, alpha,
ring radius, ground-ring shape, and sparkle-mote count all grow
with the item's rarity/value tier. Color is only one channel —
height and ring shape encode the tier on their own, so the
colorblind palette loses nothing.

There is no rarity or gold field on items yet, so the tier is
*derived* from what an item does (heal, bonuses, damage, amount,
kind): arrows and a plain health potion are common, chainmail and
a greater potion uncommon, plate/axe/bow/blink scroll rare, and
the elixir of vigor epic. The derivation is duck-typed: a future
``rarity`` (name or tier int) or ``value`` attribute, or a ``gold``
kind/key whose ``amount`` is the pile size, is honoured when it
appears, with no change needed here.

Everything is pure/headless and deterministic from item position,
key, and the animation clock: no RNG stream is consumed, nothing
is saved, and beams never feed back into rules, FOV, or input.
Only items on currently visible tiles resolve, so a beam can
never mark unseen loot.

Accessibility contract:

* Effects intensity 0 removes beams entirely (the classic item
  glow remains in the front end); 50 dims them and thins motes.
* Reduced motion keeps a *static* beam and ring — the tier
  information stays — but the pulse freezes and motes vanish.
* The renderer (``loot_beams_render.py``) collapses shapes mode
  and the high-contrast palette to a minimal ground outline in
  the tier's ring shape, and the colorblind palette remaps beam
  colors to an Okabe-Ito set; height/shape carry the tier either
  way.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import cast

from aetherfall.core.effects import normalize_effects_intensity

# Tier indices and names, lowest to highest.
TIER_COMMON = 0
TIER_UNCOMMON = 1
TIER_RARE = 2
TIER_EPIC = 3
TIER_NAMES = ("common", "uncommon", "rare", "epic")

# Per-tier beam geometry (tile units, so it scales with tile size)
# and strength. Monotonic in every channel: a higher tier is
# taller, wider, brighter, ringed wider, and sparkles more.
BEAM_HEIGHT_TILES = (0.55, 0.85, 1.20, 1.60)
BEAM_HALF_WIDTH_TILES = (0.17, 0.21, 0.26, 0.31)
BEAM_ALPHA = (62, 88, 112, 140)
RING_RADIUS_TILES = (0.34, 0.40, 0.46, 0.52)
RING_ALPHA = (70, 95, 125, 155)
# Ground-ring silhouettes: the non-color tier code. A plain
# ellipse, a diamond, a double ellipse, and a ticked ellipse
# read apart in grayscale and at 24px.
RING_SHAPES = ("ellipse", "diamond", "double_ellipse", "ticked_ellipse")
MOTE_COUNTS = (1, 2, 3, 5)

# One gentle breath per ~2.4s, phase-shifted per tile so a room
# full of loot does not throb in unison. Motes rise the beam
# height over ~1.8s, staggered so the column always sparkles.
PULSE_PERIOD_MS = 2400
MOTE_PERIOD_MS = 1800
# Pulse swings alpha/height by this fraction either way; kept
# small so beams feel alive without ever hiding the item sprite
# or a telegraph drawn above them.
PULSE_AMPLITUDE = 0.14


@dataclass(frozen=True)
class BeamMote:
    """One sparkle mote rising inside a beam.

    ``dx``/``dy`` are tile-unit offsets from the tile centre
    (``dy`` negative = up the beam); ``alpha`` fades in and out
    over the rise so motes never pop.
    """

    dx: float
    dy: float
    alpha: int
    radius_px: int


@dataclass(frozen=True)
class LootBeam:
    """One item's beam resolved for one frame."""

    position: tuple[int, int]
    key: str
    tier: int
    tier_name: str
    height_tiles: float
    half_width_tiles: float
    alpha: int
    ring_radius_tiles: float
    ring_alpha: int
    ring_shape: str
    pulse: float  # 0..1 breath phase value (0.5 when stilled)
    motes: tuple[BeamMote, ...]


def _explicit_tier(item: object) -> int | None:
    """Tier from a future ``rarity`` attribute, or None.

    Accepts a tier name (``"rare"``) or an int tier; anything
    else (including bools) means "derive it", so junk data can
    never hide or inflate loot.
    """
    rarity = getattr(item, "rarity", None)
    if isinstance(rarity, str) and rarity in TIER_NAMES:
        return TIER_NAMES.index(rarity)
    if isinstance(rarity, int) and not isinstance(rarity, bool):
        return max(TIER_COMMON, min(TIER_EPIC, rarity))
    return None


def item_value_score(item: object) -> float:
    """A rough worth score derived from what the item does.

    Only used to bucket items into tiers, never shown and never
    fed back into gameplay. A future explicit ``value`` wins;
    gold piles score by amount; everything else scores from its
    strongest stat plus a small kind premium for one-shot tools
    (scrolls, keys, bombs) whose worth is not a number.
    """
    value = getattr(item, "value", None)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    kind = str(getattr(item, "kind", "") or "")
    key = str(getattr(item, "key", "") or "")
    amount = getattr(item, "amount", 1)
    amount = amount if isinstance(amount, (int, float)) else 1
    if kind == "gold" or "gold" in key:
        return float(amount)
    heal = getattr(item, "heal", 0) or 0
    # The elixir's heal=999 is "full heal", not thirty potions.
    score = min(float(heal), 60.0) / 15.0
    score = max(score, float(getattr(item, "defense_bonus", 0) or 0))
    score = max(score, float(getattr(item, "attack_bonus", 0) or 0))
    damage = float(getattr(item, "damage", 0) or 0)
    if damage:
        score = max(score, 1.5 + damage / 5.0)
    if kind == "ammo":
        score = max(score, 0.5 + amount / 12.0)
    if kind in ("bomb", "smoke"):
        score = max(score, 1.5)
    if kind == "key":
        score = max(score, 1.5)
    if kind == "scroll":
        score = max(score, 2.5)
    if getattr(item, "grants_status", None):
        score = max(score, 1.5)
    if float(heal) >= 999:
        score = max(score, 4.0)
    return score


def rarity_tier(item: object) -> int:
    """Rarity/value tier 0..3 for a floor item (or gold pile)."""
    explicit = _explicit_tier(item)
    if explicit is not None:
        return explicit
    kind = str(getattr(item, "kind", "") or "")
    key = str(getattr(item, "key", "") or "")
    if kind == "gold" or "gold" in key:
        amount = getattr(item, "amount", 0)
        amount = amount if isinstance(amount, (int, float)) else 0
        if amount >= 75:
            return TIER_EPIC
        if amount >= 30:
            return TIER_RARE
        if amount >= 10:
            return TIER_UNCOMMON
        return TIER_COMMON
    score = item_value_score(item)
    if score >= 3.5:
        return TIER_EPIC
    if score >= 2.5:
        return TIER_RARE
    if score >= 1.5:
        return TIER_UNCOMMON
    return TIER_COMMON


def rarity_name(item: object) -> str:
    """Tier name (``"common"`` .. ``"epic"``) for a floor item."""
    return TIER_NAMES[rarity_tier(item)]


def _phase(position: tuple[int, int], key: str) -> float:
    """Stable 0..1 phase from tile + key (no RNG, no save)."""
    seed = position[0] * 374761393 + position[1] * 668265263
    for char in key:
        seed = seed * 31 + ord(char)
    return (seed % 1000) / 1000.0


def pulse_value(
    position: tuple[int, int],
    key: str,
    now_ms: int,
    *,
    reduced_motion: bool = False,
) -> float:
    """Breath value 0..1 for one beam; exactly 0.5 when stilled."""
    if reduced_motion:
        return 0.5
    angle = (
        (now_ms % PULSE_PERIOD_MS) / PULSE_PERIOD_MS + _phase(position, key)
    ) * math.tau
    return 0.5 + 0.5 * math.sin(angle)


def mote_count(
    tier: int,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> int:
    """Sparkle motes for a tier (0 under reduced motion / fx 0)."""
    if reduced_motion:
        return 0
    normalized = normalize_effects_intensity(intensity)
    if normalized <= 0:
        return 0
    maximum = MOTE_COUNTS[max(TIER_COMMON, min(TIER_EPIC, tier))]
    return -(-maximum * normalized // 100)  # ceil: 50% still sparkles


def _motes(
    position: tuple[int, int],
    key: str,
    tier: int,
    height_tiles: float,
    now_ms: int,
    *,
    intensity: object,
    reduced_motion: bool,
) -> tuple[BeamMote, ...]:
    count = mote_count(
        tier, intensity=intensity, reduced_motion=reduced_motion
    )
    if count <= 0:
        return ()
    phase = _phase(position, key)
    motes = []
    for index in range(count):
        progress = (
            (now_ms % MOTE_PERIOD_MS) / MOTE_PERIOD_MS
            + phase
            + index / count
        ) % 1.0
        # Fade in at the base, out at the top; sway gently so
        # the column shimmers instead of marching in a line.
        fade = math.sin(progress * math.pi)
        sway = math.sin((progress * 2.0 + phase + index * 0.37) * math.tau)
        motes.append(
            BeamMote(
                dx=round(sway * BEAM_HALF_WIDTH_TILES[tier] * 0.7, 4),
                dy=round(-progress * height_tiles, 4),
                alpha=round((40 + 30 * tier) * fade),
                radius_px=2 if tier >= TIER_RARE and index == 0 else 1,
            )
        )
    return tuple(motes)


def beam_for_item(
    item: object,
    now_ms: int = 0,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> LootBeam | None:
    """One item's beam this frame, or None at intensity 0.

    Reduced motion still returns the beam (static, moteless):
    unlike pure juice, the tier signal is information and stays.
    Intensity scales alpha only — height/shape keep encoding the
    tier at 50 exactly as at 100.
    """
    normalized = normalize_effects_intensity(intensity)
    if normalized <= 0:
        return None
    position = cast(
        tuple[int, int], tuple(getattr(item, "position", (0, 0)))
    )
    key = str(getattr(item, "key", "") or "")
    tier = rarity_tier(item)
    pulse = pulse_value(
        position, key, now_ms, reduced_motion=reduced_motion
    )
    breath = 1.0 + PULSE_AMPLITUDE * (pulse * 2.0 - 1.0)
    height = BEAM_HEIGHT_TILES[tier] * breath
    factor = (0.55 + 0.45 * normalized / 100) * breath
    return LootBeam(
        position=position,
        key=key,
        tier=tier,
        tier_name=TIER_NAMES[tier],
        height_tiles=round(height, 4),
        half_width_tiles=BEAM_HALF_WIDTH_TILES[tier],
        alpha=max(1, min(255, round(BEAM_ALPHA[tier] * factor))),
        ring_radius_tiles=RING_RADIUS_TILES[tier],
        ring_alpha=max(1, min(255, round(RING_ALPHA[tier] * factor))),
        ring_shape=RING_SHAPES[tier],
        pulse=round(pulse, 4),
        motes=_motes(
            position,
            key,
            tier,
            height,
            now_ms,
            intensity=normalized,
            reduced_motion=reduced_motion,
        ),
    )


def resolve_loot_beams(
    items,
    visible,
    now_ms: int = 0,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
) -> tuple[LootBeam, ...]:
    """Beams for every item on a currently visible tile.

    Sorted common-first so the renderer paints taller/brighter
    beams last; stacked items on one tile each get a beam (the
    tallest wins visually). Empty at intensity 0.
    """
    if normalize_effects_intensity(intensity) <= 0:
        return ()
    beams = []
    for item in items:
        if tuple(getattr(item, "position", ())) not in visible:
            continue
        beam = beam_for_item(
            item,
            now_ms,
            intensity=intensity,
            reduced_motion=reduced_motion,
        )
        if beam is not None:
            beams.append(beam)
    beams.sort(key=lambda beam: (beam.tier, beam.position, beam.key))
    return tuple(beams)
