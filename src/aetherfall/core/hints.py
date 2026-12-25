"""First-run tutorial hints: contextual, one-time, never blocking.

Pure selection logic lives here (headless, unit-testable); the front
end supplies a snapshot of the current situation plus the active key
labels, and renders the returned line in the HUD. Hints are
presentation only: they never spend a turn, never gate input, and
never touch seeds, spawns, or saves.

Each hint is shown until the player either does the thing it teaches
(the front end marks it seen at that moment) or dismisses it with the
hints key. Seen flags and the on/off preference persist additively in
the shared settings file (see ``core/palette.py`` hint helpers), so a
hint teaches once across runs, not once per run. Turning hints off
silences all of them; turning them back on resumes whichever hints
are still unseen.
"""

from __future__ import annotations

from dataclasses import dataclass

HINT_MOVE_ATTACK = "move_attack"
HINT_AIM_WARNING = "aim_warning"
HINT_POTION = "potion"
HINT_STAIRS = "stairs"

HINT_IDS = (
    HINT_MOVE_ATTACK,
    HINT_AIM_WARNING,
    HINT_POTION,
    HINT_STAIRS,
)

# Urgency order when several contexts apply at once: an enemy about
# to fire outranks low health, which outranks the stairs, which
# outranks the opening move/attack lesson.
_PRIORITY = (
    HINT_AIM_WARNING,
    HINT_POTION,
    HINT_STAIRS,
    HINT_MOVE_ATTACK,
)

# The potion hint fires once health is at or below this fraction and
# a healing potion is actually carried (never teach a key that would
# only log "no potions left").
POTION_HINT_HP_FRACTION = 0.5


@dataclass(frozen=True)
class HintContext:
    """Snapshot of the situations hints react to (all plain data)."""

    alive: bool = True
    choosing_difficulty: bool = False
    overlay_open: bool = False
    targeting: bool = False
    # Opening lesson: still on the first floor without having moved
    # or attacked yet this run.
    at_run_start: bool = False
    # A visible enemy is aiming and fires next turn.
    enemy_aiming: bool = False
    hp_fraction: float = 1.0
    potions_carried: int = 0
    # Stairs are in the field of view (never hint at unseen stairs).
    stairs_visible: bool = False
    standing_on_stairs: bool = False


def normalize_seen_hints(value: object) -> frozenset[str]:
    """Seen-hint set from settings data; junk simply means unseen.

    Accepts the list this game writes (and a bare mapping of
    id -> true, for hand-edited files); unknown ids are dropped so a
    settings file from a newer version cannot break an older one.
    """
    if isinstance(value, dict):
        names = [name for name, flag in value.items() if flag is True]
    elif isinstance(value, (list, tuple, set, frozenset)):
        names = list(value)
    else:
        return frozenset()
    return frozenset(name for name in names if name in HINT_IDS)


def _applies(hint_id: str, context: HintContext) -> bool:
    if hint_id == HINT_AIM_WARNING:
        return context.enemy_aiming
    if hint_id == HINT_POTION:
        return (
            context.hp_fraction <= POTION_HINT_HP_FRACTION
            and context.potions_carried > 0
        )
    if hint_id == HINT_STAIRS:
        return context.stairs_visible or context.standing_on_stairs
    return context.at_run_start


def current_hint(
    context: HintContext,
    seen: frozenset[str] | set[str],
    *,
    enabled: bool = True,
) -> str | None:
    """The hint id to show now, or None.

    Nothing shows while dead, on the difficulty menu, under an
    overlay, or while targeting (the target line owns the HUD then,
    and the aim lesson would compete with it). Seen or disabled
    hints never show.
    """
    if not enabled or not context.alive:
        return None
    if context.choosing_difficulty or context.overlay_open:
        return None
    if context.targeting:
        return None
    for hint_id in _PRIORITY:
        if hint_id not in seen and _applies(hint_id, context):
            return hint_id
    return None


def hint_text(
    hint_id: str,
    *,
    move_keys: str,
    heal_key: str,
    descend_key: str,
    smoke_key: str,
    dismiss_key: str,
    large_text: bool = False,
) -> str:
    """The one HUD line for ``hint_id`` using the active key labels.

    Every line starts with ``Hint:`` and ends with the dismiss key,
    so meaning never rides on color alone in either palette or the
    shapes renderer. Large text gets shorter wording that fits
    beside the minimap at the bigger font.
    """
    suffix = f"  ({dismiss_key} dismiss)"
    if hint_id == HINT_MOVE_ATTACK:
        if large_text:
            return f"Hint: {move_keys} move; bump enemy to attack.{suffix}"
        return (
            f"Hint: move with {move_keys}; walk into an enemy to "
            f"attack it.{suffix}"
        )
    if hint_id == HINT_AIM_WARNING:
        if large_text:
            return f"Hint: ! aiming fires next turn — move or break sight.{suffix}"
        return (
            "Hint: an aiming enemy (!) fires next turn — move out of "
            f"its line, break sight, or smoke ({smoke_key}).{suffix}"
        )
    if hint_id == HINT_POTION:
        if large_text:
            return f"Hint: hurt — {heal_key} drinks a healing potion.{suffix}"
        return (
            f"Hint: you are hurt — press {heal_key} to drink a healing "
            f"potion (it also cures poison).{suffix}"
        )
    if hint_id == HINT_STAIRS:
        if large_text:
            return f"Hint: stairs (>) — stand on them, {descend_key} descends.{suffix}"
        return (
            f"Hint: those are the stairs (>) — stand on them and press "
            f"{descend_key} to descend.{suffix}"
        )
    return ""
