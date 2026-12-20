"""Brightness/gamma preference: named levels, pure math.

Presentation only (Claude advisor recommendation): a persisted
setting cycling **F6** (remappable ``brightness`` action) or
``--brightness LEVEL`` at launch. It scales the torch-lighting
falloff and inversely scales the vignette, so brighter settings
lift the whole board and soften the dark corners.

Safety floor: :data:`MIN_AMBIENT` is a hard minimum multiplier for
any visible tile, applied after the gamma factor, so even the
dimmest setting can never push a visible threat below the
readability floor the torch falloff already guarantees. Explored
memory is never brightened (callers only apply this to visible,
lit tiles, exactly like the existing falloff).
"""

from __future__ import annotations

BRIGHTNESS_DIM = "dim"
BRIGHTNESS_NORMAL = "normal"
BRIGHTNESS_BRIGHT = "bright"
BRIGHTNESS_VIVID = "vivid"
BRIGHTNESS_LEVELS = (
    BRIGHTNESS_DIM,
    BRIGHTNESS_NORMAL,
    BRIGHTNESS_BRIGHT,
    BRIGHTNESS_VIVID,
)
DEFAULT_BRIGHTNESS = BRIGHTNESS_NORMAL

# Gamma multiplier per level, applied to the torch falloff.
BRIGHTNESS_FACTORS: dict[str, float] = {
    BRIGHTNESS_DIM: 0.88,
    BRIGHTNESS_NORMAL: 1.0,
    BRIGHTNESS_BRIGHT: 1.15,
    BRIGHTNESS_VIVID: 1.32,
}

# Hard ambient floor: no visible tile renders below this multiplier,
# whatever the level/flicker combination. Matches the torch edge
# brightness, so threats at the view edge stay exactly as readable
# as they are at the normal setting.
MIN_AMBIENT = 0.68
# Cap so vivid + near boost + flicker cannot blow out to white.
MAX_BRIGHTNESS = 1.75


def normalize_brightness(value: object) -> str:
    """A known level name, or the default for anything else."""
    if isinstance(value, str) and value in BRIGHTNESS_FACTORS:
        return value
    return DEFAULT_BRIGHTNESS


def next_brightness(value: object) -> str:
    """The next level in the F6 cycle (wraps vivid -> dim)."""
    current = normalize_brightness(value)
    index = BRIGHTNESS_LEVELS.index(current)
    return BRIGHTNESS_LEVELS[(index + 1) % len(BRIGHTNESS_LEVELS)]


def brightness_factor(value: object) -> float:
    """Gamma multiplier for a level (default for unknown values)."""
    return BRIGHTNESS_FACTORS[normalize_brightness(value)]


def apply_brightness(multiplier: float, value: object) -> float:
    """Scale a lighting multiplier by the level, floored and capped.

    The floor is the point: dimming must never make a visible tile
    darker than ``MIN_AMBIENT``, so readability/threat visibility
    does not depend on the setting.
    """
    scaled = multiplier * brightness_factor(value)
    return max(MIN_AMBIENT, min(MAX_BRIGHTNESS, scaled))


def vignette_strength(value: object) -> float:
    """Vignette alpha scale: brighter level, softer dark corners."""
    return 1.0 / brightness_factor(value)
