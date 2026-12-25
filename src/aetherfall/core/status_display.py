"""Presentation helpers for status durations and enemy intent.

Pure text/geometry only: no pygame, no gameplay state, nothing saved.
The HUD, inspect overlay, and board markers all read durations and
intent through here so the three surfaces can never disagree.

Shape + text, never color alone: a duration is shown as a row of
filled pips *and* an explicit turn count. Text pips use ASCII
(``[###]``) because the default pygame font has no ●/○ glyphs (they
render as identical tofu boxes); board pips are drawn shapes.
"""

from __future__ import annotations

# Most pips drawn/spelled before an overflow marker takes over, so a
# long refreshed status cannot stretch the HUD or the tile.
MAX_PIPS = 6


def pip_layout(turns_remaining: int) -> tuple[int, bool]:
    """``(filled pips, overflow?)`` for a remaining duration.

    Zero or negative durations (an expired status that has not been
    swept yet) show no pips; anything past ``MAX_PIPS`` caps the row
    and flags overflow so callers can add a ``+`` tell.
    """
    turns = max(0, int(turns_remaining))
    return min(turns, MAX_PIPS), turns > MAX_PIPS


def pip_text(turns_remaining: int) -> str:
    """ASCII pip row, e.g. ``[###]`` for 3 turns, ``[######+]`` for 9."""
    filled, overflow = pip_layout(turns_remaining)
    return "[" + "#" * filled + ("+" if overflow else "") + "]"


def turns_text(turns_remaining: int) -> str:
    """``1 turn`` / ``3 turns`` with correct pluralization."""
    turns = max(0, int(turns_remaining))
    return f"{turns} {'turn' if turns == 1 else 'turns'}"


def status_label(name: str, turns_remaining: int) -> str:
    """``Poison (3 turns left) [###]`` — count first, pips as shape."""
    return (
        f"{name} ({turns_text(turns_remaining)} left) "
        f"{pip_text(turns_remaining)}"
    )


def intent_label(
    *,
    aiming: bool = False,
    ranged_range: int = 0,
    smoke_turns: int = 0,
    skip_turns: int = 0,
    skip_name: str = "",
    behavior: str = "",
    fleeing: bool = False,
    pack_nearby: bool = False,
) -> str:
    """One-line enemy intent for the inspect overlay.

    Priority mirrors what actually happens next: a turn-skipping
    status eats the action before any shot; an aiming enemy fires;
    smoke suppresses aiming; a broken coward runs; otherwise a
    ranged enemy will aim and a melee enemy will close in — pack
    enemies flank when a packmate is near and keepers hold their
    preferred range. Wording is conditional where the rules are
    (the shot must stay legal), never a false promise.
    """
    if skip_turns > 0:
        name = skip_name.lower() or "stunned"
        return (
            f"Intent: loses its next action ({name}, "
            f"{turns_text(skip_turns)} {pip_text(skip_turns)})."
        )
    if aiming:
        return (
            "Intent: Aiming at you: it fires next turn if the shot "
            "stays legal. Break line of sight or use smoke."
        )
    if ranged_range and smoke_turns > 0:
        return (
            f"Intent: smoke suppresses aiming "
            f"({turns_text(smoke_turns)} left "
            f"{pip_text(smoke_turns)}); it must close in to hurt you."
        )
    if ranged_range:
        return (
            "Intent: will aim, then fire, if you stay in range "
            "and line of sight."
        )
    if fleeing:
        return (
            "Intent: broken and fleeing; it fights only if cornered. "
            "Back it into a dead end."
        )
    if behavior == "coward":
        return (
            "Intent: closes in to strike in melee; cowardly — "
            "it will flee at low HP unless cornered."
        )
    if behavior == "keeper":
        return (
            "Intent: keeps 2 tiles away, chanting; it strikes only "
            "if cornered or you are stunned/frozen. Corner or shoot it."
        )
    if behavior == "pack" and pack_nearby:
        return (
            "Intent: pack hunter — it flanks you while a packmate "
            "is near. Thin the pack or hold a doorway."
        )
    if behavior == "pack":
        return (
            "Intent: closes in to strike in melee; pack hunter — "
            "it flanks when a packmate is near."
        )
    return "Intent: closes in to strike in melee."


def aiming_tag(names: list[str]) -> str:
    """Short HUD warning for visible aiming enemies, or ``""``.

    ``!`` shape plus text, count when several aim at once; the full
    detail lives in the inspect overlay, so the HUD stays one line.
    """
    if not names:
        return ""
    if len(names) == 1:
        return f"! AIMING: {names[0]} fires next turn"
    return f"! AIMING x{len(names)}: they fire next turn"
