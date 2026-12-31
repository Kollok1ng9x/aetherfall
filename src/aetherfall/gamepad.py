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
===  ========  ==============================================

The layout is fixed: ``keybindings.json`` remaps keyboard keys
only, so a pad behaves the same on every machine. The dpad (hat
0) and the left stick (axes 0/1) both move. A fresh direction
moves immediately; holding it repeats after ``REPEAT_DELAY_MS``
and then every ``REPEAT_INTERVAL_MS`` — each repeat is a full
turn, so the cadence stays deliberate. Diagonal input resolves
to one cardinal direction (the stick's dominant axis; for the
dpad, the component pressed most recently), because movement is
four-way. Hotplug is the caller's job: drop the pad's
``GamepadState`` on ``JOYDEVICEREMOVED`` so a held direction can
never stick, and create a fresh one on ``JOYDEVICEADDED``.
"""

from __future__ import annotations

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

    def __init__(self) -> None:
        self._hat = (0, 0)
        self._stick = (0.0, 0.0)
        self._held: tuple[int, int] | None = None
        self._next_repeat_ms: int | None = None

    # -- buttons ------------------------------------------------------

    def button_down(self, button: int) -> GamepadIntent | None:
        """Intent for a button press; unmapped buttons are ignored."""
        kind = BUTTON_INTENTS.get(button)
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
