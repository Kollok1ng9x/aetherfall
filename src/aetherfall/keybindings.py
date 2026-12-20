"""Remappable controls: defaults table plus a JSON config override.

Bindings map an action name to one or more pygame key codes. The
defaults reproduce the pre-0.6.0 controls exactly. A player may
override any action in ``~/.aetherfall/keybindings.json`` (or the file
named by ``$AETHERFALL_KEYBINDINGS``), for example::

    {"shoot": "j", "heal": ["u", "h"], "move_up": ["up", "k"]}

Values are key names as pygame spells them (``"tab"``, ``"space"``,
``"f5"``, ``"up"``, single letters/digits/punctuation), plus a few
friendly aliases (``"esc"``, ``"enter"``, ``"greater"``, ``"period"``).

Invalid entries never crash the game and never leave an action
unbound: unknown actions/keys and duplicate assignments are reported
as readable error strings and the affected override is ignored, so
the default binding stays in place.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pygame

# Canonical action order: config overrides are applied in this order,
# so duplicate detection is deterministic.
ACTIONS = (
    "move_up",
    "move_down",
    "move_left",
    "move_right",
    "target",
    "shoot",
    "stun",
    "frost",
    "smoke",
    "heal",
    "regen",
    "blink",
    "dash",
    "whirlwind",
    "palette",
    "large_text",
    "mute",
    "lighting",
    "reduced_motion",
    "effects_intensity",
    "brightness",
    "lore",
    "animation_speed",
    "export_log",
    "fullscreen",
    "inventory",
    "help",
    "inspect",
    "records",
    "wait",
    "descend",
    "cancel",
    "save",
    "load",
    "restart",
)

DEFAULT_KEYBINDINGS: dict[str, tuple[int, ...]] = {
    "move_up": (pygame.K_UP, pygame.K_w),
    "move_down": (pygame.K_DOWN, pygame.K_s),
    "move_left": (pygame.K_LEFT, pygame.K_a),
    "move_right": (pygame.K_RIGHT, pygame.K_d),
    "target": (pygame.K_TAB,),
    "shoot": (pygame.K_f,),
    "stun": (pygame.K_g,),
    "frost": (pygame.K_x,),
    "smoke": (pygame.K_v,),
    "heal": (pygame.K_q, pygame.K_h),
    "regen": (pygame.K_e,),
    "blink": (pygame.K_b,),
    # Hero abilities: O is the last unclaimed letter and ; sits
    # beside it on the home row. (Digits stay free for remaps and
    # the menu's fixed difficulty/class keys; every other letter
    # already means something.) Both are remappable like the rest.
    "dash": (pygame.K_o,),
    "whirlwind": (pygame.K_SEMICOLON,),
    "palette": (pygame.K_c,),
    "large_text": (pygame.K_t,),
    "mute": (pygame.K_m,),
    # F2/F3/F4 sit beside F1 help and F11 fullscreen: display
    # toggles on function keys, so no letter binding is taken
    # from play.
    "lighting": (pygame.K_F2,),
    "reduced_motion": (pygame.K_F3,),
    "effects_intensity": (pygame.K_F4,),
    # F6 cycles brightness levels (F4/F5 are effects/save).
    "brightness": (pygame.K_F6,),
    # F7 opens the lore/intro page (free overlay, like help).
    "lore": (pygame.K_F7,),
    # Accessibility actions on the remaining function keys:
    # F10 animation speed, F12 plain-text log export. F11 remains
    # a fixed fullscreen fallback in handle_key (anti-soft-lock),
    # and is also the remappable fullscreen action's default.
    "animation_speed": (pygame.K_F10,),
    "export_log": (pygame.K_F12,),
    "fullscreen": (pygame.K_F11,),
    # H stays heal's alternate (classic controls), so help is F1.
    "inventory": (pygame.K_i,),
    "help": (pygame.K_F1,),
    "inspect": (pygame.K_l,),
    "records": (pygame.K_p,),
    "wait": (pygame.K_SPACE,),
    "descend": (pygame.K_GREATER, pygame.K_PERIOD, pygame.K_RETURN, pygame.K_KP_ENTER),
    "cancel": (pygame.K_ESCAPE,),
    "save": (pygame.K_F5,),
    "load": (pygame.K_F9,),
    "restart": (pygame.K_r,),
}

MOVE_DELTAS = {
    "move_up": (0, -1),
    "move_down": (0, 1),
    "move_left": (-1, 0),
    "move_right": (1, 0),
}

_ALIASES = {
    "esc": pygame.K_ESCAPE,
    "escape": pygame.K_ESCAPE,
    "enter": pygame.K_RETURN,
    "return": pygame.K_RETURN,
    "kp_enter": pygame.K_KP_ENTER,
    "keypad_enter": pygame.K_KP_ENTER,
    "greater": pygame.K_GREATER,
    "greater_than": pygame.K_GREATER,
    "period": pygame.K_PERIOD,
    "dot": pygame.K_PERIOD,
    "spacebar": pygame.K_SPACE,
    "arrow_up": pygame.K_UP,
    "arrow_down": pygame.K_DOWN,
    "arrow_left": pygame.K_LEFT,
    "arrow_right": pygame.K_RIGHT,
}

_DISPLAY_NAMES = {
    pygame.K_UP: "Up",
    pygame.K_DOWN: "Down",
    pygame.K_LEFT: "Left",
    pygame.K_RIGHT: "Right",
    pygame.K_TAB: "Tab",
    pygame.K_ESCAPE: "Esc",
    pygame.K_SPACE: "Space",
    pygame.K_RETURN: "Enter",
    pygame.K_KP_ENTER: "Enter",
    pygame.K_GREATER: ">",
    pygame.K_PERIOD: ".",
}


def default_keybindings_path() -> Path:
    """Where overrides live, overridable for tests and portable runs."""
    override = os.environ.get("AETHERFALL_KEYBINDINGS")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "keybindings.json"


def parse_key_name(name: object) -> int | None:
    """Resolve one config key name to a pygame key code, or None."""
    if not isinstance(name, str):
        return None
    normalized = name.strip().lower()
    if not normalized:
        return None
    if normalized in _ALIASES:
        return _ALIASES[normalized]
    try:
        return pygame.key.key_code(normalized)
    except (ValueError, pygame.error):
        return None


def key_display_name(code: int) -> str:
    """Short human label for a key code, for HUD/log text."""
    if code in _DISPLAY_NAMES:
        return _DISPLAY_NAMES[code]
    name = pygame.key.name(code)
    if len(name) == 1:
        return name.upper()
    return name.replace("_", " ").title().replace(" ", "")


def action_keys_text(
    bindings: dict[str, tuple[int, ...]], action: str, *, limit: int | None = None
) -> str:
    """Display labels for one action's keys, e.g. ``Q/H``."""
    codes = bindings.get(action, DEFAULT_KEYBINDINGS[action])
    if limit is not None:
        codes = codes[:limit]
    return "/".join(key_display_name(code) for code in codes)


def move_keys_text(bindings: dict[str, tuple[int, ...]]) -> str:
    """Compact movement label; the classic layout keeps its short name."""
    if all(bindings.get(action) == DEFAULT_KEYBINDINGS[action] for action in MOVE_DELTAS):
        return "Arrows/WASD"
    return "/".join(
        key_display_name(bindings[action][0]) for action in MOVE_DELTAS
    )


def controls_text(bindings: dict[str, tuple[int, ...]]) -> str:
    """One-line HUD controls summary using the active bindings.

    Compact on purpose (no "move"/"wait" labels, heal's first key
    only, "down", combined save/load) so the line fits beside the
    minimap; the help overlay spells every binding out in full.
    """
    return (
        f"{move_keys_text(bindings)} "
        f"{action_keys_text(bindings, 'target')} target "
        f"{action_keys_text(bindings, 'shoot')} shoot "
        f"{action_keys_text(bindings, 'stun')} stun "
        f"{action_keys_text(bindings, 'frost')} frost "
        f"{action_keys_text(bindings, 'smoke')} smoke "
        f"{action_keys_text(bindings, 'cancel')} cancel "
        f"{action_keys_text(bindings, 'heal', limit=1)} heal "
        f"{action_keys_text(bindings, 'regen')} regen "
        f"{action_keys_text(bindings, 'blink')} blink "
        f"{action_keys_text(bindings, 'wait')} "
        f"{action_keys_text(bindings, 'descend', limit=1)} down "
        f"{action_keys_text(bindings, 'save')}/"
        f"{action_keys_text(bindings, 'load')} save/load "
        f"{action_keys_text(bindings, 'restart')} restart"
    )


def action_for_key(
    bindings: dict[str, tuple[int, ...]], code: int
) -> str | None:
    """The action bound to ``code``, or None. Bindings never duplicate."""
    for action in ACTIONS:
        if code in bindings.get(action, ()):
            return action
    return None


def apply_keybinding_overrides(
    overrides: object,
) -> tuple[dict[str, tuple[int, ...]], list[str]]:
    """Merge config overrides over the defaults, collecting errors.

    Every problem is reported and its override ignored, so the result
    is always a complete, duplicate-free, playable binding table.
    """
    bindings = dict(DEFAULT_KEYBINDINGS)
    errors: list[str] = []
    if not isinstance(overrides, dict):
        return bindings, [
            (
                "Keybindings config must be a JSON object mapping actions "
                "to keys; using default controls."
            )
        ]
    for action in overrides:
        if action not in DEFAULT_KEYBINDINGS:
            errors.append(
                f"Unknown keybinding action {action!r}; ignored. "
                f"Valid actions: {', '.join(ACTIONS)}."
            )
    for action in ACTIONS:
        if action not in overrides:
            continue
        raw = overrides[action]
        names = [raw] if isinstance(raw, str) else raw
        if not isinstance(names, list) or not names:
            errors.append(
                f"Keybinding {action!r} must be a key name or list of key "
                "names; keeping the default."
            )
            continue
        codes: list[int] = []
        valid = True
        for name in names:
            code = parse_key_name(name)
            if code is None:
                errors.append(
                    f"Unknown key {name!r} for {action!r}; keeping the default."
                )
                valid = False
            elif code not in codes:
                codes.append(code)
        if not valid or not codes:
            continue
        conflicts = [
            other
            for other in ACTIONS
            if other != action and set(codes) & set(bindings[other])
        ]
        if conflicts:
            shared = ", ".join(
                key_display_name(code)
                for code in codes
                if any(code in bindings[other] for other in conflicts)
            )
            errors.append(
                f"Keybinding {action!r} duplicates {shared} already used by "
                f"{', '.join(conflicts)}; keeping the default."
            )
            continue
        bindings[action] = tuple(codes)
    return bindings, errors


def load_keybindings(
    path: Path | None = None,
) -> tuple[dict[str, tuple[int, ...]], list[str]]:
    """Load bindings from the config file; missing file means defaults."""
    target = path if path is not None else default_keybindings_path()
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return dict(DEFAULT_KEYBINDINGS), []
    except OSError as error:
        return dict(DEFAULT_KEYBINDINGS), [
            (
                f"Could not read keybindings file {target}: "
                f"{error.strerror or error}; using default controls."
            )
        ]
    try:
        overrides = json.loads(text)
    except json.JSONDecodeError as error:
        return dict(DEFAULT_KEYBINDINGS), [
            (
                f"Keybindings file {target} is not valid JSON "
                f"({error.msg}); using default controls."
            )
        ]
    return apply_keybinding_overrides(overrides)
