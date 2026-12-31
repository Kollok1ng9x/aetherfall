"""Remappable controls: defaults table plus a JSON config override.

Bindings map an action name to one or more pygame key codes. The
defaults reproduce the pre-0.6.0 controls exactly. A player may
override any action in ``~/.aetherfall/keybindings.json`` (or the file
named by ``$AETHERFALL_KEYBINDINGS``), for example::

    {"shoot": "z", "heal": ["u", "h"], "move_up": ["up", "k"]}

Values are key names as pygame spells them (``"tab"``, ``"space"``,
``"f5"``, ``"up"``, single letters/digits/punctuation), plus a few
friendly aliases (``"esc"``, ``"enter"``, ``"greater"``, ``"period"``).

The same file's ``"gamepad"`` section remaps gamepad buttons (the
default layout lives in ``aetherfall.gamepad``)::

    {"gamepad": {"potion": "r3", "pause": 9}}

Values there are button names (``"a"``, ``"lb"``, ``"start"``, ...)
or numbers; pad movement (dpad/stick) is not remappable. The pad
section is validated by ``load_gamepad_bindings`` with the same
report-and-keep-the-default rules, and is skipped here rather than
reported as an unknown action.

Invalid entries never crash the game and never leave an action
unbound: unknown actions/keys and duplicate assignments are reported
as readable error strings and the affected override is ignored, so
the default binding stays in place.
"""

from __future__ import annotations

import difflib
import json
import os
from pathlib import Path

import pygame

from aetherfall.core.i18n import translate
from aetherfall.gamepad import DEFAULT_PAD_BINDINGS, apply_gamepad_overrides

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
    "antidote",
    "blink",
    "use_item",

    "craft",
    "dash",
    "whirlwind",
    "disarm",
    "palette",
    "large_text",
    "ui_scale",
    "mute",
    "lighting",
    "reduced_motion",
    "effects_intensity",
    "chromatic_flash",
    "brightness",
    "seasonal",
    "lore",
    "settings",
    "language",
    "animation_speed",
    "text_spacing",
    "export_log",
    "profile_sync",
    "fullscreen",
    "screenshot",
    "music",
    "companion",
    "hints",
    "inventory",
    "help",
    "inspect",
    "records",
    "achievements",
    "profile",
    "stats",
    "leaderboard",

    "shop",

    "quest",
    "speedrun",
    "codex",
    "wait",
    "descend",
    "cancel",
    "save",
    "load",
    "save_slot",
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
    # [ for antidote: O belongs to dash in the merged keymap.
    "antidote": (pygame.K_LEFTBRACKET,),
    "blink": (pygame.K_b,),
    # U opens the use-item overlay for tradeoff consumables
    # (haste/stone skin/reveal/ward/feast); digits pick inside it,
    # so six items cost one key. U was unclaimed.
    "use_item": (pygame.K_u,),

    # K for crafting (C is the palette): opens the recipe overlay,
    # digits 1-6 craft. Remappable like every other action.
    "craft": (pygame.K_k,),

    # Hero abilities: O is the last unclaimed letter and ; sits
    # beside it on the home row. (Digits stay free for remaps and
    # the menu's fixed difficulty/class keys; every other letter
    # already means something.) Both are remappable like the rest.
    "dash": (pygame.K_o,),
    "whirlwind": (pygame.K_SEMICOLON,),
    # - disarms a spotted trap beside the hero. Every letter is
    # claimed (and n/y/z are the canonical free remap targets the
    # suite remaps other actions onto, so a default there would
    # reject those remaps as duplicates); the minus key is only
    # spoken for on the run-start menu (ascension down), where
    # the fixed menu keys win anyway, exactly like S/D/C/T/M.
    # Remappable like every other action. No gamepad intent:
    # every standard pad button is bound (0-8) or the fixed
    # screenshot button (R3), and the pad default table is a
    # pinned bijection, so there is no free pad slot to give it.
    "disarm": (pygame.K_MINUS,),
    "palette": (pygame.K_c,),
    "large_text": (pygame.K_t,),
    "mute": (pygame.K_m,),
    # F2/F3/F4 sit beside F1 help and F11 fullscreen: display
    # toggles on function keys, so no letter binding is taken
    # from play.
    "lighting": (pygame.K_F2,),
    "reduced_motion": (pygame.K_F3,),
    "effects_intensity": (pygame.K_F4,),
    # Backquote: chromatic hit-flash option (pure juice, default
    # on; intensity/reduced motion also gate it). F8 belongs to
    # the music toggle and every letter/F-key is claimed, so the
    # flash option took the free backquote key.
    "chromatic_flash": (pygame.K_BACKQUOTE,),
    # F6 cycles brightness levels (F4/F5 are effects/save).
    "brightness": (pygame.K_F6,),
    # Home toggles seasonal/holiday dungeon dressing and its
    # offering (free action, like the other display toggles).
    # F8 belongs to the music toggle in the merged keymap, so
    # the branch's F8 moves here.
    "seasonal": (pygame.K_HOME,),
    # F7 opens the lore/intro page (free overlay, like help).
    "lore": (pygame.K_F7,),
    # F8 opens the unified settings screen (free overlay listing
    # every toggle with its current value and key).
    # PageUp opens the unified settings screen (free
    # overlay). The branch's F8 is the music toggle here.
    "settings": (pygame.K_PAGEUP,),
    # CapsLock cycles the UI/lore language en -> pt -> es
    # (free action); F8 is the music toggle here.
    "language": (pygame.K_CAPSLOCK,),
    # Accessibility actions on the remaining function keys:
    # F10 animation speed. F11 remains a fixed fullscreen
    # fallback in handle_key (anti-soft-lock), and is also the
    # remappable fullscreen action's default. F12 is the fixed
    # screenshot key (and the screenshot action's default): it
    # held the log export until 0.45.0, when the export moved
    # to the Menu key so F12 could take the screenshot job
    # players expect from it (Steam's key). A config that
    # explicitly binds export_log keeps working wherever the
    # binding lands.
    "animation_speed": (pygame.K_F10,),
    # PageDown: dyslexia-friendly text spacing (letter/word/
    # line tracking), free like large text. The branch's F8 is
    # the music toggle in the merged keymap.
    "text_spacing": (pygame.K_PAGEDOWN,),
    # Menu exports the log as plain text (screen readers, bug
    # reports); it held F12 until the screenshot took that key.
    # Every letter and F-key is claimed (and the free letters
    # are the remap targets players reach for), so the export
    # joined the other system actions on a dedicated key —
    # NumLock profile sync, ScrollLock save slot, Pause
    # speedrun, PrintScreen codex, and now Menu for the log.
    "export_log": (pygame.K_MENU,),
    # NumLock opens the profile-sync overlay (export/import the
    # whole profile bundle; core/profile_bundle.py). Free
    # action. The branch's F8 is the music toggle here.
    "profile_sync": (pygame.K_NUMLOCK,),
    "fullscreen": (pygame.K_F11,),
    # F12 saves a PNG of the current frame to the screenshots
    # folder; also a fixed fallback in handle_key, like F11, so
    # the capture works in every state (menu, overlays, end
    # screens) even after a remap moves the action elsewhere.
    "screenshot": (pygame.K_F12,),
    # F8 toggles the ambient music loop (F7 is left free).
    "music": (pygame.K_F8,),
    # End toggles the aether sprite companion (free action).
    # The branch's Y is a reserved remap target here.
    "companion": (pygame.K_END,),
    # Insert cycles the UI text scale (100/125/150%). The
    # branch's F7 is the lore page in the merged keymap and
    # every F-key is claimed, so the scale took Insert.
    "ui_scale": (pygame.K_INSERT,),
    # Delete dismisses the current tutorial hint (or toggles
    # hints when none is showing). The branch's F7 is the lore
    # page in the merged keymap.
    "hints": (pygame.K_DELETE,),
    # H stays heal's alternate (classic controls), so help is F1.
    "inventory": (pygame.K_i,),
    "help": (pygame.K_F1,),
    "inspect": (pygame.K_l,),
    "records": (pygame.K_p,),
    # Comma is unclaimed on main and in every unmerged branch
    # (O is dash; F8 has many claimants); remappable like the rest.
    "achievements": (pygame.K_COMMA,),
    # / opens the lifetime profile / starting-perk screen
    # (free overlay, like records; digits pick a perk there).
    # F8 belongs to the music toggle.
    "profile": (pygame.K_SLASH,),
    # ' opens the run-statistics overlay (F10 is animation speed).
    "stats": (pygame.K_QUOTE,),
    # \ opens the local leaderboard overlay (free, like records;
    # F8 belongs to the music toggle).
    "leaderboard": (pygame.K_BACKSLASH,),
    # ] opens the merchant shop beside a merchant (bumping
    # the merchant works too); F8 belongs to the music toggle
    # in the merged keymap. Remappable like every action.
    "shop": (pygame.K_RIGHTBRACKET,),

    # J for journal: the main-quest page (free overlay, finale
    # choice, abandon). The last unclaimed home-row letter.
    "quest": (pygame.K_j,),

    # Pause opens the speedrun splits overlay (free); the mode
    # itself is toggled on the run-start menu / --speedrun.
    # Backquote belongs to chromatic_flash in the merged
    # keymap, so the branch's backquote moves here.
    "speedrun": (pygame.K_PAUSE,),
    # PrintScreen opens the codex (discovered
    # enemies/items), beside F7 lore; F8 is the music
    # toggle in the merged keymap. Remappable like the rest.
    "codex": (pygame.K_PRINTSCREEN,),
    "wait": (pygame.K_SPACE,),
    "descend": (pygame.K_GREATER, pygame.K_PERIOD, pygame.K_RETURN, pygame.K_KP_ENTER),
    "cancel": (pygame.K_ESCAPE,),
    "save": (pygame.K_F5,),
    "load": (pygame.K_F9,),
    # ScrollLock cycles the active save slot (1-3) beside F5
    # save / F9 load. The branch's F7 is the lore page here.
    "save_slot": (pygame.K_SCROLLLOCK,),
    "restart": (pygame.K_r,),
}

MOVE_DELTAS = {
    "move_up": (0, -1),
    "move_down": (0, 1),
    "move_left": (-1, 0),
    "move_right": (1, 0),
}

# Keys the run-start menu / seed entry claim with fixed meanings
# (difficulty, class, seed, daily, tutorial, and the fixed display
# toggles). A remap onto one of these still works in game, but on
# the menu the fixed meaning wins -- worth warning about, since
# the action would look broken exactly where a new player is.
FIXED_MENU_KEYS = frozenset({
    pygame.K_0, pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4,
    pygame.K_5, pygame.K_6, pygame.K_s, pygame.K_d, pygame.K_c,
    pygame.K_t, pygame.K_m, pygame.K_i, pygame.K_l, pygame.K_p,
    pygame.K_F1, pygame.K_F2, pygame.K_F3, pygame.K_F4,
    pygame.K_F6, pygame.K_F7, pygame.K_F10, pygame.K_F12,
    pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE,
})

# Candidate keys to suggest when a remap conflicts: letters and
# punctuation a player can actually reach, in a stable order.
_SUGGESTION_KEYS = (
    "j", "k", "n", "u", "y", "z", ";", ",", ".", "/", "'", "[",
    "]", "-", "=", "0", "7", "8", "9",
)


def free_key_names(
    bindings: dict[str, tuple[int, ...]], *, limit: int = 6
) -> list[str]:
    """Display names of unbound, non-menu keys, for suggestions."""
    bound = {code for codes in bindings.values() for code in codes}
    free: list[str] = []
    for name in _SUGGESTION_KEYS:
        code = parse_key_name(name)
        if code is None or code in bound or code in FIXED_MENU_KEYS:
            continue
        free.append(key_display_name(code))
        if len(free) >= limit:
            break
    return free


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
    pygame.K_PAUSE: "Pause",
    pygame.K_NUMLOCK: "NumLock",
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


def controls_text(
    bindings: dict[str, tuple[int, ...]], language: str = "en"
) -> str:
    """One-line HUD controls summary using the active bindings.

    Compact on purpose (no "move"/"wait" labels, heal's first key
    only, "down", combined save/load) so the line fits beside the
    minimap; the help overlay spells every binding out in full.
    """
    if language == "en":
        return (
        f"{move_keys_text(bindings)} "
        f"{action_keys_text(bindings, 'target')} aim "
        f"{action_keys_text(bindings, 'shoot')} shoot "
        f"{action_keys_text(bindings, 'stun')} stun "
        f"{action_keys_text(bindings, 'frost')} frost "
        f"{action_keys_text(bindings, 'smoke')} smoke "
        f"{action_keys_text(bindings, 'cancel')} "
        f"{action_keys_text(bindings, 'heal', limit=1)} heal "
        f"{action_keys_text(bindings, 'regen')} regen "
        f"{action_keys_text(bindings, 'antidote')} anti "
        f"{action_keys_text(bindings, 'blink')} blink "
        f"{action_keys_text(bindings, 'use_item')} use "
        f"{action_keys_text(bindings, 'wait')} "
        f"{action_keys_text(bindings, 'descend', limit=1)} down "
        f"{action_keys_text(bindings, 'save')}/"
        f"{action_keys_text(bindings, 'load')} save/load "
        f"{action_keys_text(bindings, 'restart')} restart"

        )
    return translate(
        language,
        "controls_line",
        move=move_keys_text(bindings),
        target=action_keys_text(bindings, "target"),
        shoot=action_keys_text(bindings, "shoot"),
        stun=action_keys_text(bindings, "stun"),
        frost=action_keys_text(bindings, "frost"),
        smoke=action_keys_text(bindings, "smoke"),
        cancel=action_keys_text(bindings, "cancel"),
        heal=action_keys_text(bindings, "heal", limit=1),
        regen=action_keys_text(bindings, "regen"),
        blink=action_keys_text(bindings, "blink"),
        wait=action_keys_text(bindings, "wait"),
        descend=action_keys_text(bindings, "descend", limit=1),
        save=action_keys_text(bindings, "save"),
        load=action_keys_text(bindings, "load"),
        restart=action_keys_text(bindings, "restart"),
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
        if action == "gamepad":
            # The pad section of the same file; validated by
            # load_gamepad_bindings, not an unknown action here.
            continue
        if action not in DEFAULT_KEYBINDINGS:
            close = difflib.get_close_matches(
                str(action), ACTIONS, n=1, cutoff=0.6
            )
            hint = f" Did you mean {close[0]!r}?" if close else ""
            errors.append(
                f"Unknown keybinding action {action!r}; ignored.{hint} "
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
                    f"Unknown key {name!r} for {action!r}; keeping "
                    f"the default ({action_keys_text(bindings, action)})."
                )
                valid = False
            elif code in codes:
                errors.append(
                    f"Keybinding {action!r} lists "
                    f"{key_display_name(code)} twice; using it once."
                )
            else:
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
            free = free_key_names(bindings)
            suggestion = (
                f" Free keys you could use instead: {', '.join(free)}."
                if free else ""
            )
            errors.append(
                f"Keybinding {action!r} duplicates {shared} already used by "
                f"{', '.join(conflicts)}; keeping the default "
                f"({action_keys_text(DEFAULT_KEYBINDINGS, action)})."
                f"{suggestion}"
            )
            continue
        bindings[action] = tuple(codes)
    return bindings, errors



def fixed_menu_key_warnings(
    bindings: dict[str, tuple[int, ...]],
) -> list[str]:
    """Warnings for remaps onto fixed run-start menu keys.

    Separate from override *errors*: these bindings apply and
    work in game, but on the menu the fixed meaning wins, so the
    action would look broken exactly where a new player is.
    Default bindings never warn.
    """
    warnings: list[str] = []
    for action in ACTIONS:
        for code in bindings.get(action, ()):
            if (
                code in FIXED_MENU_KEYS
                and code not in DEFAULT_KEYBINDINGS[action]
            ):
                warnings.append(
                    f"Warning: {action!r} is bound to "
                    f"{key_display_name(code)}, a fixed menu key; it "
                    "works in game, but on the run-start menu that "
                    "key keeps its menu meaning."
                )
    return warnings


def _read_config_file(target: Path) -> tuple[object, list[str]]:
    """Parse the keybindings file; (None, [error]) on any failure.

    A missing file is (None, []): no config at all, which both
    loaders read as "all defaults, nothing to report".
    """
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, []
    except UnicodeDecodeError:
        return None, [
            (
                f"Keybindings file {target} is not valid UTF-8 text; "
                "using default controls."
            )
        ]
    except OSError as error:
        return None, [
            (
                f"Could not read keybindings file {target}: "
                f"{error.strerror or error}; using default controls."
            )
        ]
    try:
        return json.loads(text), []
    except json.JSONDecodeError as error:
        return None, [
            (
                f"Keybindings file {target} is not valid JSON "
                f"({error.msg}); using default controls."
            )
        ]
    except RecursionError:
        return None, [
            (
                f"Keybindings file {target} is nested too deeply; "
                "using default controls."
            )
        ]


def load_keybindings(
    path: Path | None = None,
) -> tuple[dict[str, tuple[int, ...]], list[str]]:
    """Load bindings from the config file; missing file means defaults."""
    target = path if path is not None else default_keybindings_path()
    overrides, errors = _read_config_file(target)
    if errors:
        return dict(DEFAULT_KEYBINDINGS), errors
    if overrides is None:
        return dict(DEFAULT_KEYBINDINGS), []
    return apply_keybinding_overrides(overrides)


def load_gamepad_bindings(
    path: Path | None = None,
) -> tuple[dict[str, int], list[str]]:
    """Load pad bindings from the config file's ``"gamepad"`` section.

    Same file and failure behavior as load_keybindings: a missing
    file, or a file with no pad section, means the default layout
    with nothing to report; a broken file or section reports
    errors and keeps the defaults (per intent, via
    apply_gamepad_overrides).
    """
    target = path if path is not None else default_keybindings_path()
    config, errors = _read_config_file(target)
    if errors:
        return dict(DEFAULT_PAD_BINDINGS), errors
    if not isinstance(config, dict) or "gamepad" not in config:
        return dict(DEFAULT_PAD_BINDINGS), []
    return apply_gamepad_overrides(config["gamepad"])
