"""Gamepad input: translate pygame joystick events into intents.

The keyboard path (``handle_key``) is untouched; this module only
turns pad state into small intent values that ``handle_gamepad``
dispatches with the same menu/overlay/game rules. The layout
mirrors the keyboard contract on the SDL standard layout most
pads report through pygame (Xbox-style names in the help text):
every pad job is a keyboard job — confirm is Enter's, cancel is
Esc's, targeting is Tab's (enter/cycle only; a shot is always a
separate confirm), wait is Space's, inventory/help are I/F1's,
and Start opens the settings menu, the pad's pause (an overlay:
free, and the world waits while it is open).

===  ========  ==============================================
 #   button    intent
===  ========  ==============================================
 0   A         confirm (menu start, overlay close, shoot while
               targeting, descend in game)
 1   B         cancel (close overlay, cancel targeting/seed)
 2   X         target (enter/cycle bow targeting, like Tab)
 3   Y         wait a turn
 4   LB        inventory overlay
 5   RB        bow (shoot: quick shot, or confirm the selected
               target while targeting)
 6   Back      help overlay
 7   Start     pause/menu (settings overlay)
 8   L3        potion (heal; left-stick click)
 9   R3        screenshot (fixed, like movement: not itself
               remappable, but a remap of another intent onto
               R3 claims the button and wins)
===  ========  ==============================================

The layout above is the *default*: the ``"gamepad"`` section of
``keybindings.json`` remaps any of these buttons by name or
number (see ``apply_gamepad_overrides``), with the same
reject-on-conflict rule as the keyboard table, so confirm and
cancel always stay on distinct buttons and targeting can never
become a one-press shot. Movement is not remappable: the dpad
(hat 0) and the left stick (axes 0/1) both move, always. A fresh
direction moves immediately; holding it repeats after
``REPEAT_DELAY_MS`` and then every ``REPEAT_INTERVAL_MS`` — each
repeat is a full turn, so the cadence stays deliberate. Diagonal
input resolves to one cardinal direction (the stick's dominant
axis; for the dpad, the component pressed most recently),
because movement is four-way. Hotplug is the caller's job: drop
the pad's ``GamepadState`` on ``JOYDEVICEREMOVED`` so a held
direction can never stick, and create a fresh one on
``JOYDEVICEADDED``.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass

# Left-stick deflection needed before a direction registers.
STICK_DEADZONE = 0.5
# Hold-to-repeat cadence for dpad/stick movement.
REPEAT_DELAY_MS = 300
REPEAT_INTERVAL_MS = 150

BUTTON_INTENTS = {
    0: "confirm",  # A
    1: "cancel",  # B
    2: "target",  # X
    3: "wait",  # Y
    4: "inventory",  # LB
    5: "bow",  # RB
    6: "help",  # Back / View
    7: "pause",  # Start / Menu
    8: "potion",  # left-stick click (L3)
}

# Remappable pad intents, in canonical order: config overrides
# are applied in this order, so duplicate detection is
# deterministic (the keyboard table's rule, ACTIONS there).
PAD_ACTIONS = (
    "confirm",
    "cancel",
    "target",
    "bow",
    "wait",
    "inventory",
    "potion",
    "help",
    "pause",
)

# The default layout as intent -> button: exactly BUTTON_INTENTS
# inverted, i.e. the 0.39.0 fixed layout. Config files without a
# "gamepad" section load this unchanged.
DEFAULT_PAD_BINDINGS: dict[str, int] = {
    intent: button for button, intent in BUTTON_INTENTS.items()
}

# Display/config names for the standard buttons. Buttons past
# this table are still bindable by number (see MAX_PAD_BUTTON)
# and display as "Button N".
BUTTON_NAMES = {
    0: "A",
    1: "B",
    2: "X",
    3: "Y",
    4: "LB",
    5: "RB",
    6: "Back",
    7: "Start",
    8: "L3",
    9: "R3",
}

# Friendly spellings accepted in the config alongside the
# canonical names above and plain numbers.
_BUTTON_ALIASES = {
    "left_bumper": 4,
    "left_shoulder": 4,
    "right_bumper": 5,
    "right_shoulder": 5,
    "view": 6,
    "select": 6,
    "menu": 7,
    "left_stick_click": 8,
    "stick_click": 8,
    "right_stick_click": 9,
}

# Highest button number a config may name. Standard pads report
# well under this; the cap keeps a typo'd number from binding an
# intent to a button no pad has.
MAX_PAD_BUTTON = 15

# Right-stick click (R3) takes a screenshot. Like movement, the
# screenshot button is fixed rather than a remappable intent: it
# is not part of PAD_ACTIONS/DEFAULT_PAD_BINDINGS (so the remap
# table's bijection is untouched and R3 stays the free button a
# config can claim for any intent). GamepadState layers it under
# the player's bindings — a remap onto R3 wins, and R3 is a
# screenshot only while nothing else owns it.
SCREENSHOT_BUTTON = 9
SCREENSHOT_INTENT = "screenshot"


def parse_pad_button(value: object) -> int | None:
    """Resolve one config button value to a button number, or None.

    Accepts a button number (``5`` or ``"5"``) or a name as the
    pad layout spells it (``"RB"``, ``"left_bumper"``, ``"menu"``;
    case, spaces and hyphens are normalized). Booleans are not
    numbers here, and anything outside 0..MAX_PAD_BUTTON is
    rejected, mirroring how the keyboard loader rejects unknown
    key names instead of crashing.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value <= MAX_PAD_BUTTON else None
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower().replace(" ", "_").replace("-", "_")
    if not normalized:
        return None
    if normalized.isdigit():
        number = int(normalized)
        return number if number <= MAX_PAD_BUTTON else None
    for button, name in BUTTON_NAMES.items():
        if normalized == name.lower():
            return button
    return _BUTTON_ALIASES.get(normalized)


def pad_button_name(button: int) -> str:
    """Short human label for a button number, for help/log text."""
    return BUTTON_NAMES.get(button, f"Button {button}")


def free_pad_button_names(
    bindings: dict[str, int], *, limit: int = 6
) -> list[str]:
    """Display names of unbound buttons, for error suggestions."""
    bound = set(bindings.values())
    free: list[str] = []
    for button in range(MAX_PAD_BUTTON + 1):
        if button in bound:
            continue
        free.append(pad_button_name(button))
        if len(free) >= limit:
            break
    return free


def apply_gamepad_overrides(
    section: object,
) -> tuple[dict[str, int], list[str]]:
    """Merge a config ``"gamepad"`` section over the defaults.

    The keyboard table's rules, verbatim: overrides apply in
    PAD_ACTIONS order against the current table; an unknown
    intent/button is reported and its override ignored; a button
    already owned by another intent (by default or by an earlier
    override) rejects the override, keeping the current binding —
    moving an intent off its button frees that button for later
    intents in the order. The result is therefore always a
    complete bijection: every intent on exactly one button, no
    button shared, so confirm and cancel can never land on the
    same button and no intent can be left unbound.
    """
    bindings = dict(DEFAULT_PAD_BINDINGS)
    errors: list[str] = []
    if not isinstance(section, dict):
        return bindings, [
            (
                "Gamepad config must be a JSON object mapping pad "
                "actions to buttons; using the default gamepad layout."
            )
        ]
    for intent in section:
        if intent not in DEFAULT_PAD_BINDINGS:
            close = difflib.get_close_matches(
                str(intent), PAD_ACTIONS, n=1, cutoff=0.6
            )
            hint = f" Did you mean {close[0]!r}?" if close else ""
            errors.append(
                f"Unknown gamepad action {intent!r}; ignored.{hint} "
                f"Valid actions: {', '.join(PAD_ACTIONS)}."
            )
    for intent in PAD_ACTIONS:
        if intent not in section:
            continue
        raw = section[intent]
        button = parse_pad_button(raw)
        if button is None:
            errors.append(
                f"Unknown gamepad button {raw!r} for {intent!r}; "
                f"keeping the default "
                f"({pad_button_name(bindings[intent])})."
            )
            continue
        owner = next(
            (
                other
                for other in PAD_ACTIONS
                if other != intent and bindings[other] == button
            ),
            None,
        )
        if owner is not None:
            free = free_pad_button_names(bindings)
            suggestion = (
                f" Free buttons you could use instead: "
                f"{', '.join(free)}."
                if free
                else ""
            )
            errors.append(
                f"Gamepad binding {intent!r} duplicates "
                f"{pad_button_name(button)} already used by "
                f"{owner!r}; keeping the default "
                f"({pad_button_name(DEFAULT_PAD_BINDINGS[intent])})."
                f"{suggestion}"
            )
            continue
        bindings[intent] = button
    return bindings, errors


def invert_pad_bindings(bindings: dict[str, int]) -> dict[int, str]:
    """Button -> intent map for GamepadState, from intent -> button."""
    return {button: intent for intent, button in bindings.items()}


@dataclass(frozen=True)
class GamepadIntent:
    """One pad action: a named button intent or a cardinal move."""

    kind: str
    dx: int = 0
    dy: int = 0


def _sign(value: float) -> int:
    return (value > 0) - (value < 0)


class GamepadState:
    """Held-direction and repeat state for one connected pad.

    Feed it raw event values with the current tick
    (``pygame.time.get_ticks()`` in the loop, a fake clock in
    tests); each method returns an intent to dispatch now, or
    None. ``poll`` is called once per frame for hold repeats.
    """

    def __init__(
        self, button_intents: dict[int, str] | None = None
    ) -> None:
        # Button -> intent map: the player's remapped layout, or
        # the default BUTTON_INTENTS when no config overrides it.
        self.button_intents = (
            dict(button_intents)
            if button_intents is not None
            else dict(BUTTON_INTENTS)
        )
        # R3 screenshots unless the player's layout claims the
        # button for a real intent (setdefault: a remap wins).
        self.button_intents.setdefault(
            SCREENSHOT_BUTTON, SCREENSHOT_INTENT
        )
        self._hat = (0, 0)
        self._stick = (0.0, 0.0)
        self._held: tuple[int, int] | None = None
        self._next_repeat_ms: int | None = None

    # -- buttons ------------------------------------------------------

    def button_down(self, button: int) -> GamepadIntent | None:
        """Intent for a button press; unmapped buttons are ignored."""
        kind = self.button_intents.get(button)
        return GamepadIntent(kind) if kind is not None else None

    # -- direction sources ---------------------------------------------

    def hat_motion(
        self, value: tuple[int, int], now_ms: int
    ) -> GamepadIntent | None:
        """Dpad change (JOYHATMOTION value, y up-positive)."""
        previous = self._hat
        self._hat = (_sign(value[0]), _sign(value[1]))
        return self._direction_changed(now_ms, previous_hat=previous)

    def axis_motion(
        self, axis: int, value: float, now_ms: int
    ) -> GamepadIntent | None:
        """Left-stick axis change; other axes (triggers etc.) ignored."""
        if axis not in (0, 1):
            return None
        stick = list(self._stick)
        stick[axis] = max(-1.0, min(1.0, value))
        self._stick = (stick[0], stick[1])
        return self._direction_changed(now_ms)

    def poll(self, now_ms: int) -> GamepadIntent | None:
        """Repeat intent while a direction is held past its delay."""
        if self._held is None or self._next_repeat_ms is None:
            return None
        if now_ms < self._next_repeat_ms:
            return None
        # Schedule from now, not from the missed deadline, so a
        # long frame never bursts several moves at once.
        self._next_repeat_ms = now_ms + REPEAT_INTERVAL_MS
        return GamepadIntent("move", *self._held)

    def reset(self) -> None:
        """Forget all held input (disconnect / focus loss)."""
        self._hat = (0, 0)
        self._stick = (0.0, 0.0)
        self._held = None
        self._next_repeat_ms = None

    # -- internals ------------------------------------------------------

    def _effective_direction(
        self, previous_hat: tuple[int, int] | None = None
    ) -> tuple[int, int] | None:
        """Current cardinal direction; the dpad wins over the stick."""
        hat_x, hat_y = self._hat
        if hat_x or hat_y:
            if hat_x and hat_y:
                # Diagonal: the component pressed most recently wins;
                # with no history, keep the held axis if it is still
                # pressed, else prefer horizontal.
                if previous_hat is not None:
                    if hat_x != previous_hat[0]:
                        return (hat_x, 0)
                    if hat_y != previous_hat[1]:
                        return (0, -hat_y)
                if self._held is not None:
                    if self._held[0] == hat_x and self._held[1] == 0:
                        return self._held
                    if self._held[1] == -hat_y and self._held[0] == 0:
                        return self._held
                return (hat_x, 0)
            # Hat y is up-positive; grid y grows downward.
            return (hat_x, -hat_y)
        stick_x, stick_y = self._stick
        if max(abs(stick_x), abs(stick_y)) < STICK_DEADZONE:
            return None
        if abs(stick_x) > abs(stick_y):
            return (_sign(stick_x), 0)
        return (0, _sign(stick_y))

    def _direction_changed(
        self,
        now_ms: int,
        previous_hat: tuple[int, int] | None = None,
    ) -> GamepadIntent | None:
        direction = self._effective_direction(previous_hat)
        if direction == self._held:
            return None
        self._held = direction
        if direction is None:
            self._next_repeat_ms = None
            return None
        self._next_repeat_ms = now_ms + REPEAT_DELAY_MS
        return GamepadIntent("move", *direction)
