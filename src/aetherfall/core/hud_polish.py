"""HUD polish 2 math: buff/debuff chips, cooldown pips, enemy HP
mini-bars, and the bow damage forecast (presentation only).

Pure and headless: no pygame, no RNG, nothing saved, and no rule
ever reads this state. ``main.Game`` gathers the live facts (hero
statuses, ability cooldowns, visible enemies, the selected target)
and this module turns them into the exact chips/pips/bars/forecast
the renderer paints, so the graphical HUD can never disagree with
the text HUD, the inspect overlay, or ``resolve_attack``.

Shape + text, never color alone:

* A chip carries a ``+`` (buff), ``-`` (debuff), or ``=`` (neutral
  ward) sign plus the status name and its exact remaining turns.
* Cooldown pips fill toward ready and the row also spells
  ``READY`` or the exact wait.
* An enemy mini-bar is position (fill against quarter ticks) and
  only ever *adds* to the numeric HP in inspect/target text.
* The forecast spells the deterministic damage, the HP after the
  shot, and ``LETHAL`` when the shot kills — combat has no dice,
  so the forecast is exact, not an estimate.
"""

from __future__ import annotations

from dataclasses import dataclass

# Chip signs: the shape channel that survives every palette.
BUFF = "+"
DEBUFF = "-"
NEUTRAL = "="

# Display order: turn-skipping debuffs first (they eat the next
# action), then damage over time, then buffs, then wards. Unknown
# statuses sort after the known ones, debuffs before buffs, by key,
# so a data-added status still gets a stable chip.
_KNOWN_ORDER = ("stun", "frozen", "poison", "regeneration")


@dataclass(frozen=True)
class BuffChip:
    """One buff/debuff/ward chip in the HUD status bar."""

    key: str
    label: str  # e.g. "POISON"
    sign: str  # BUFF / DEBUFF / NEUTRAL
    turns: int
    detail: str = ""  # e.g. "+2 HP/turn" for regeneration

    @property
    def text(self) -> str:
        """``- POISON 3`` — sign, name, exact turns left."""
        return f"{self.sign} {self.label} {self.turns}"


def _chip_sort_key(chip: BuffChip) -> tuple[int, int, str]:
    if chip.key in _KNOWN_ORDER:
        return (0, _KNOWN_ORDER.index(chip.key), chip.key)
    sign_rank = {DEBUFF: 0, BUFF: 1, NEUTRAL: 2}[chip.sign]
    return (1, sign_rank, chip.key)


def status_chips(statuses) -> list[BuffChip]:
    """Chips for a fighter's active statuses (expired ones skipped).

    Classification mirrors ``core.status.negative_statuses``: a
    status that damages or skips turns is a debuff, a healing one
    is a buff, anything else is a neutral ward. Duck-typed on the
    ``StatusEffect`` fields so this module needs no combat import.
    """
    chips = []
    for status in statuses:
        turns = int(status.turns_remaining)
        if turns <= 0:
            continue
        if status.damage_per_turn > 0 or status.skips_turn:
            sign = DEBUFF
        elif status.healing_per_turn > 0:
            sign = BUFF
        else:
            sign = NEUTRAL
        detail = ""
        if status.healing_per_turn > 0:
            detail = f"+{status.healing_per_turn} HP/turn"
        elif status.damage_per_turn > 0:
            detail = f"-{status.damage_per_turn} HP/turn"
        elif getattr(status, "reflect_damage", 0) > 0:
            detail = f"reflects {status.reflect_damage} to melee"
        elif getattr(status, "attack_delta", 0) != 0:
            detail = f"{status.attack_delta:+d} attack"
        chips.append(
            BuffChip(
                key=status.key,
                # Short label so chips share a row; the text HUD
                # spells REGENERATING in full beside it.
                label=(
                    "REGEN"
                    if status.key == "regeneration"
                    else status.name.upper()
                ),
                sign=sign,
                turns=turns,
                detail=detail,
            )
        )
    return sorted(chips, key=_chip_sort_key)


def ward_chip(key: str, label: str, turns: int) -> BuffChip | None:
    """A neutral chip for a non-status ward (smoke, steadied...).

    Returns ``None`` when the ward is not active, so callers can
    append unconditionally and filter.
    """
    if turns <= 0:
        return None
    return BuffChip(key=key, label=label.upper(), sign=NEUTRAL, turns=turns)


def hero_chips(
    statuses, *, smoke_turns: int = 0, stun_immunity: int = 0
) -> list[BuffChip]:
    """The hero's full chip row: statuses, then steadied, then smoke.

    The order matches the HUD effects line (statuses, STEADIED,
    SMOKE) so the graphical bar and the text line read the same.
    Steadied hides while a turn-skip is active, exactly like the
    text tag: the immunity only matters once the skip is spent.
    """
    chips = status_chips(statuses)
    skipping = any(chip.key in ("stun", "frozen") for chip in chips)
    extras = [
        ward_chip(
            "steadied", "Steadied", 0 if skipping else stun_immunity
        ),
        ward_chip("smoke", "Smoke", smoke_turns),
    ]
    return chips + [chip for chip in extras if chip is not None]


@dataclass(frozen=True)
class CooldownPips:
    """Graphical cooldown row for one ability.

    Pips fill *toward* ready: ``filled`` of ``total`` segments are
    lit, so a full row plus ``READY`` means usable now and an
    empty row means just spent. ``remaining`` is the exact wait
    the text HUD spells beside its ASCII pips.
    """

    key: str
    label: str
    key_text: str
    remaining: int
    total: int
    filled: int

    @property
    def ready(self) -> bool:
        return self.remaining <= 0

    @property
    def state_text(self) -> str:
        return "READY" if self.ready else f"{self.remaining} turns"

    @property
    def text(self) -> str:
        """``O Dash READY`` / ``P Whirl 3 turns`` for tests/log."""
        return f"{self.key_text} {self.label} {self.state_text}"


def cooldown_pips(
    key: str, label: str, key_text: str, *, remaining: int, total: int
) -> CooldownPips:
    """Pip state for one ability; out-of-range waits clamp safely."""
    total = max(1, int(total))
    remaining = max(0, min(int(remaining), total))
    return CooldownPips(
        key=key,
        label=label,
        key_text=key_text,
        remaining=remaining,
        total=total,
        filled=total - remaining,
    )


@dataclass(frozen=True)
class EnemyHpBar:
    """Mini HP bar state for one visible enemy."""

    show: bool
    fraction: float
    band: str  # "high" / "mid" / "low", as core.visuals.hp_bar_band

    def filled_px(self, inner_width: int) -> int:
        """Fill width; a living enemy always shows a sliver."""
        if inner_width <= 0 or self.fraction <= 0:
            return 0
        return max(1, round(inner_width * self.fraction))


def enemy_hp_bar(
    hp: int, max_hp: int, *, highlighted: bool = False
) -> EnemyHpBar:
    """Mini-bar for a visible enemy.

    Shown once the enemy is damaged (full-HP foes stay clean, so
    the bar appearing is itself the "you hurt it" signal) or while
    it is the selected/inspected target, when the forecast plate
    needs the bar as its anchor even at full HP. Dead enemies and
    degenerate maxima never show.
    """
    if hp <= 0 or max_hp <= 0:
        return EnemyHpBar(show=False, fraction=0.0, band="low")
    fraction = max(0.0, min(1.0, hp / max_hp))
    band = "high" if fraction > 0.5 else "mid" if fraction > 0.25 else "low"
    return EnemyHpBar(
        show=highlighted or hp < max_hp, fraction=fraction, band=band
    )


@dataclass(frozen=True)
class DamageForecast:
    """Exact outcome of one bow shot at the selected target."""

    damage: int
    hp_before: int
    hp_after: int
    max_hp: int
    lethal: bool
    status_name: str = ""
    status_damage: int = 0
    status_turns: int = 0
    shatters_frozen: bool = False

    @property
    def fraction_after(self) -> float:
        if self.max_hp <= 0:
            return 0.0
        return max(0.0, min(1.0, self.hp_after / self.max_hp))

    @property
    def text(self) -> str:
        """``Shot: 6 dmg, HP 10->4 +Poison 1x3`` (ASCII only)."""
        if self.lethal:
            return f"Shot: {self.damage} dmg LETHAL"
        text = (
            f"Shot: {self.damage} dmg, "
            f"HP {self.hp_before}->{self.hp_after}"
        )
        if self.shatters_frozen:
            text += ", shatters ice"
        if self.status_name:
            text += (
                f" +{self.status_name} "
                f"{self.status_damage}x{self.status_turns}"
            )
        return text

    @property
    def plate_text(self) -> str:
        """Short plate over the target: ``-6 HP`` or ``LETHAL -6``."""
        return f"LETHAL -{self.damage}" if self.lethal else f"-{self.damage} HP"


def damage_forecast(
    *,
    attack_value: int,
    defense: int,
    hp: int,
    max_hp: int,
    status_name: str = "",
    status_damage: int = 0,
    status_turns: int = 0,
    target_frozen: bool = False,
) -> DamageForecast:
    """Forecast mirroring ``core.combat.resolve_attack`` exactly.

    Damage is attack minus effective defense, minimum 1. The
    on-hit status only lands if the target survives (and frozen
    shatters before it applies), so a lethal forecast names no
    status. Callers pass the bow's damage plus class bonus as
    ``attack_value`` and the target's effective defense.
    """
    damage = max(1, int(attack_value) - int(defense))
    hp_after = max(0, int(hp) - damage)
    lethal = hp_after <= 0
    return DamageForecast(
        damage=damage,
        hp_before=max(0, int(hp)),
        hp_after=hp_after,
        max_hp=max(0, int(max_hp)),
        lethal=lethal,
        status_name="" if lethal else status_name,
        status_damage=0 if lethal else max(0, int(status_damage)),
        status_turns=0 if lethal else max(0, int(status_turns)),
        shatters_frozen=bool(target_frozen) and not lethal,
    )


# -- status panel placement ------------------------------------------------

PANEL_EDGE = 8  # px gap between the status panel and the board edge
PANEL_CLEARANCE = 6  # px kept free between the panel and an obstacle

Rect = tuple[int, int, int, int]  # (left, top, width, height)


def rects_overlap(a: Rect, b: Rect) -> bool:
    """True when two ``(left, top, width, height)`` rects share pixels."""
    return (
        a[0] < b[0] + b[2]
        and b[0] < a[0] + a[2]
        and a[1] < b[1] + b[3]
        and b[1] < a[1] + a[3]
    )


def status_panel_origin(
    *,
    board_width: int,
    board_height: int,
    panel_width: int,
    panel_height: int,
    hero_tile: tuple[int, int],
    grid_size: tuple[int, int],
    top_margin: int = PANEL_EDGE,
    obstacles: tuple[Rect, ...] = (),
) -> tuple[int, int]:
    """Top-left of the buff/cooldown panel: the corner opposite the hero.

    The panel sits in the board quadrant diagonally away from the
    hero so it never covers the fight. ``top_margin`` is where a
    top-anchored panel starts (lower while a boss bar is latched).
    A bottom-anchored panel is lifted above any ``obstacles`` it
    would overlap -- the touch/mouse button row lives in the
    bottom-right corner, so a hero in the top-left quadrant used to
    park the cooldown rows underneath the Inspect/Descend buttons.
    Pure: the same inputs always give the same origin.
    """
    hero_x, hero_y = hero_tile
    grid_width, grid_height = grid_size
    left = (
        board_width - panel_width - PANEL_EDGE
        if hero_x < grid_width // 2
        else PANEL_EDGE
    )
    if hero_y >= grid_height // 2:
        return left, top_margin
    top = board_height - panel_height - PANEL_EDGE
    # Each lift moves the panel strictly upward, so at most one pass
    # per obstacle is needed; the bound just keeps this obviously finite.
    for _ in range(len(obstacles) + 1):
        hit = next(
            (
                box
                for box in obstacles
                if rects_overlap((left, top, panel_width, panel_height), box)
            ),
            None,
        )
        if hit is None:
            break
        top = hit[1] - panel_height - PANEL_CLEARANCE
    return left, max(top_margin, top)
