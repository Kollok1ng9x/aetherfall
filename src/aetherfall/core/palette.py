"""Color palettes: the default look and a colorblind-friendly one.

The palette is a *presentation* choice, but the definitions live in the
headless core so selection, persistence, and the color tables can be
unit-tested without a display; ``sprites.py``/``main.py`` only render
what this module resolves.

Three palettes exist:

* ``default`` — each fighter/item/trap keeps the color from its data
  file (or the front end's constants), exactly as before 0.9.0.
* ``colorblind`` — semantic colors are remapped to an Okabe–Ito style
  set chosen to stay distinguishable under the common forms of color
  vision deficiency (deuteranopia/protanopia/tritanopia): hero, each
  enemy type, item kinds, traps, shrines (healing and ward), status markers, the
  boss, the target marker, and minimap markers differ by hue *and*
  brightness, and the existing silhouettes/glyphs/labels (hero ``H``,
  trap and shrine glyphs, status shapes, ``BOSS``/``TARGET``/elite
  star) remain as non-color signals.
* ``high_contrast`` — black floors/HUD, white walls/text, and bright
  saturated entity/marker colors. The renderer also suppresses torch
  falloff, vignette, and biome grading in this palette, so contrast
  never depends on lighting. Shapes/glyphs/labels remain as above.

Selection is reachable without editing code: press **C** on the
difficulty menu (or in game, remappable as the ``palette`` action), or
launch with ``--palette colorblind``. The choice persists in
``~/.aetherfall/settings.json`` (or ``$AETHERFALL_SETTINGS``) as plain
JSON; a missing/corrupt file simply means the default palette, and a
failed write never crashes the game (mirroring best-run records).

The same settings file also carries the large-text accessibility
preference (``large_text``: press **T** on the menu or in game, or
launch with ``--large-text`` / ``--no-large-text``), the mute
preference (``muted``: press **M** on the menu or in game, or launch
with ``--mute`` / ``--no-mute``), and the fullscreen preference
(``fullscreen``: press **F11** anywhere, or launch with
``--fullscreen`` / ``--windowed``). All four preferences share the
load/save helpers below and preserve each other's keys; a corrupt
file means the default palette, normal text, sound on, and a
windowed display.
"""

from __future__ import annotations

import json
import os
from functools import cache
from pathlib import Path

from aetherfall.core.accessibility import normalize_animation_speed
from aetherfall.core.brightness import normalize_brightness
from aetherfall.core.effects import normalize_effects_intensity
from aetherfall.core.lore import normalize_language

PALETTE_DEFAULT = "default"
PALETTE_COLORBLIND = "colorblind"
PALETTE_HIGH_CONTRAST = "high_contrast"
PALETTES = (PALETTE_DEFAULT, PALETTE_COLORBLIND, PALETTE_HIGH_CONTRAST)

SETTINGS_FORMAT = "aetherfall-settings"
SETTINGS_VERSION = 1

Color = tuple[int, int, int]

# Okabe–Ito inspired hues (brightened for the dark dungeon background).
_ORANGE: Color = (230, 159, 0)
_SKY_BLUE: Color = (86, 180, 233)
_BLUISH_GREEN: Color = (0, 190, 140)
_YELLOW: Color = (240, 228, 66)
_BLUE: Color = (0, 130, 200)
_VERMILLION: Color = (240, 110, 30)
_REDDISH_PURPLE: Color = (230, 140, 190)
_WHITE: Color = (245, 245, 245)

# Colorblind remaps, keyed the same way the data files are. Anything not
# listed (a brand-new enemy/item/trap from a data file) falls back to a
# kind-based or generic color below, so new content is never invisible.
_COLORBLIND_HERO: Color = _YELLOW
_COLORBLIND_ENEMIES: dict[str, Color] = {
    "cave_bat": _SKY_BLUE,
    "goblin_skirmisher": _BLUISH_GREEN,
    "slime": (120, 230, 200),
    "skeleton_archer": _WHITE,
    "cultist": _VERMILLION,
    "ember_imp": _ORANGE,
    "frost_wraith": (170, 230, 255),
    "obsidian_golem": _BLUE,
    # Lime: brighter and yellower than the goblin's bluish green and
    # the slime's pale teal; the coil silhouette and V glyph carry
    # the rest, so poison never reads by color alone.
    "venom_viper": (150, 220, 0),
    "aether_warden": _REDDISH_PURPLE,
    # Deep vermillion: darker and redder than the cultist's
    # vermillion and the imp's orange; the bulky horned silhouette,
    # P glyph, and BOSS label carry the rest.
    "pyre_tyrant": (205, 55, 25),
}
_COLORBLIND_ENEMY_FALLBACK: Color = _VERMILLION
_COLORBLIND_ITEMS: dict[str, Color] = {
    "health_potion": _VERMILLION,
    "greater_health_potion": _ORANGE,
    "elixir_of_vigor": _YELLOW,
    "regeneration_potion": _SKY_BLUE,
    "blink_scroll": _REDDISH_PURPLE,
    "frost_bomb": (170, 225, 255),
    "brass_key": (200, 170, 60),
    # Mid grey: smoke reads by brightness against every saturated
    # item color; the cloud silhouette and ~ glyph carry the rest.
    "smoke_bomb": (165, 165, 175),
}
_COLORBLIND_ITEM_KINDS: dict[str, Color] = {
    "potion": _VERMILLION,
    "scroll": _REDDISH_PURPLE,
    "smoke": (165, 165, 175),
    "key": (200, 170, 60),
    "bomb": _WHITE,
    "ammo": (190, 150, 100),
    "armor": _BLUE,
    "melee_weapon": (140, 200, 255),
    "weapon": _BLUISH_GREEN,
}
_COLORBLIND_TRAPS: dict[str, Color] = {
    "spike_trap": _WHITE,
    "snare_trap": _ORANGE,
    "dart_trap": _VERMILLION,
    "alarm_trap": _SKY_BLUE,
    "teleport_trap": _REDDISH_PURPLE,
}
# Bluish green: distinct from trap orange/white, door orange/yellow,
# stairs white, boss reddish purple, and hero yellow; the altar
# silhouette, ``&`` glyph, and triangle minimap marker carry the rest.
_COLORBLIND_SHRINES: dict[str, Color] = {
    "healing_shrine": _BLUISH_GREEN,
    # Sky blue: distinct from healing bluish green, trap orange/white,
    # door orange, stairs white, boss reddish purple, hero yellow;
    # the shield silhouette, section glyph, and inverted-triangle
    # minimap marker carry the rest.
    "ward_shrine": _SKY_BLUE,
}
_COLORBLIND_STATUSES: dict[str, Color] = {
    "poison": _BLUISH_GREEN,
    "regeneration": _SKY_BLUE,
    "stun": _YELLOW,
    "frozen": _SKY_BLUE,
}

# High contrast: maximum-luminance saturated colors on black. Every
# enemy keeps a distinct color; silhouettes/glyphs/labels still carry
# identity, so this is a contrast aid, not a color-only code.
_HIGH_CONTRAST_HERO: Color = (255, 255, 0)
_HIGH_CONTRAST_ENEMIES: dict[str, Color] = {
    "cave_bat": (0, 191, 255),
    "goblin_skirmisher": (0, 255, 128),
    "slime": (127, 255, 212),
    "skeleton_archer": (255, 255, 255),
    "cultist": (255, 64, 0),
    "ember_imp": (255, 165, 0),
    "frost_wraith": (173, 216, 255),
    "obsidian_golem": (65, 105, 255),
    "venom_viper": (173, 255, 47),
    "aether_warden": (255, 0, 255),
    "pyre_tyrant": (255, 0, 0),
    "thornback_beetle": (255, 215, 0),
}
_HIGH_CONTRAST_ITEMS: dict[str, Color] = {
    "health_potion": (255, 0, 0),
    "greater_health_potion": (255, 127, 0),
    "elixir_of_vigor": (255, 255, 0),
    "regeneration_potion": (0, 191, 255),
    "blink_scroll": (255, 0, 255),
    "frost_bomb": (173, 216, 255),
    "brass_key": (255, 215, 0),
    "smoke_bomb": (220, 220, 220),
    "antidote": (0, 255, 255),
}
_HIGH_CONTRAST_ITEM_KINDS: dict[str, Color] = {
    "potion": (255, 0, 0),
    "scroll": (255, 0, 255),
    "smoke": (220, 220, 220),
    "key": (255, 215, 0),
    "bomb": (255, 255, 255),
    "ammo": (255, 190, 100),
    "armor": (65, 105, 255),
    "melee_weapon": (127, 212, 255),
    "weapon": (0, 255, 128),
}
_HIGH_CONTRAST_TRAPS: dict[str, Color] = {
    "spike_trap": (255, 255, 255),
    "snare_trap": (255, 165, 0),
    "dart_trap": (255, 0, 0),
    "alarm_trap": (0, 191, 255),
    "teleport_trap": (255, 0, 255),
}
_HIGH_CONTRAST_SHRINES: dict[str, Color] = {
    "healing_shrine": (0, 255, 128),
    "ward_shrine": (0, 191, 255),
}
_HIGH_CONTRAST_STATUSES: dict[str, Color] = {
    "poison": (0, 255, 128),
    "regeneration": (0, 191, 255),
    "stun": (255, 255, 0),
    "frozen": (173, 216, 255),
}

# Front-end semantic colors that are not tied to a data entry. The
# default values mirror the constants in main.py/sprites.py; the
# colorblind values keep the same meaning readable by hue+brightness.
_SEMANTIC: dict[str, dict[str, Color]] = {
    PALETTE_DEFAULT: {
        "hero": (240, 220, 120),
        "boss": (230, 80, 220),
        "elite": (255, 210, 60),
        "target": (255, 240, 140),
        "aim": (240, 90, 90),
        "stairs": (255, 255, 255),
        "floor": (38, 38, 52),
        "wall": (70, 66, 92),
        "minimap_hero": (255, 225, 120),
        "minimap_stairs": (255, 255, 255),
        "minimap_boss": (255, 90, 240),
        "minimap_trap": (255, 150, 60),
        "minimap_trap_spent": (130, 130, 140),
        "door": (200, 160, 90),
        "minimap_door": (240, 200, 80),
        "minimap_shrine": (95, 235, 170),
        "minimap_shrine_spent": (130, 130, 140),
        "minimap_ward_shrine": (150, 140, 255),
        "chest": (255, 190, 70),
        "minimap_chest": (255, 200, 80),
        "xp": (170, 120, 255),
    },
    PALETTE_COLORBLIND: {
        "hero": _COLORBLIND_HERO,
        "boss": _REDDISH_PURPLE,
        "elite": _WHITE,
        "target": _SKY_BLUE,
        "aim": _VERMILLION,
        "stairs": _WHITE,
        "floor": (30, 34, 52),
        "wall": (86, 96, 140),
        "minimap_hero": _YELLOW,
        "minimap_stairs": _WHITE,
        "minimap_boss": _REDDISH_PURPLE,
        "minimap_trap": _ORANGE,
        "minimap_trap_spent": (150, 150, 160),
        "door": _ORANGE,
        "minimap_door": _YELLOW,
        "minimap_shrine": _BLUISH_GREEN,
        "minimap_shrine_spent": (150, 150, 160),
        "minimap_ward_shrine": _SKY_BLUE,
        "chest": _ORANGE,
        "minimap_chest": _YELLOW,
        "xp": _REDDISH_PURPLE,
    },
    PALETTE_HIGH_CONTRAST: {
        "hero": _HIGH_CONTRAST_HERO,
        "boss": (255, 0, 255),
        "elite": (255, 255, 255),
        "target": (0, 255, 255),
        "aim": (255, 0, 0),
        "stairs": (255, 255, 255),
        "floor": (0, 0, 0),
        "wall": (255, 255, 255),
        "minimap_hero": (255, 255, 0),
        "minimap_stairs": (255, 255, 255),
        "minimap_boss": (255, 0, 255),
        "minimap_trap": (255, 165, 0),
        "minimap_trap_spent": (190, 190, 190),
        "door": (255, 165, 0),
        "minimap_door": (255, 215, 0),
        "minimap_shrine": (0, 255, 128),
        "minimap_shrine_spent": (190, 190, 190),
        "minimap_ward_shrine": (0, 191, 255),
        "chest": (255, 165, 0),
        "minimap_chest": (255, 215, 0),
        "xp": (255, 0, 255),
    },
}


def normalize_palette(value: object) -> str:
    """A valid palette name for any input; unknown means ``default``.

    ``high-contrast`` is accepted as a friendly alias for the
    canonical ``high_contrast`` settings/CLI value.
    """
    if value == "high-contrast":
        return PALETTE_HIGH_CONTRAST
    return value if value in PALETTES else PALETTE_DEFAULT  # type: ignore[return-value]


def palette_label(palette: str) -> str:
    """Human label for menus/HUD, e.g. ``Colorblind-friendly``."""
    normalized = normalize_palette(palette)
    if normalized == PALETTE_COLORBLIND:
        return "Colorblind-friendly"
    if normalized == PALETTE_HIGH_CONTRAST:
        return "High contrast"
    return "Default"


def next_palette(palette: str) -> str:
    """Next palette in the C cycle: default/colorblind/high contrast."""
    normalized = normalize_palette(palette)
    index = PALETTES.index(normalized)
    return PALETTES[(index + 1) % len(PALETTES)]


@cache
def semantic_color(palette: str, name: str) -> Color:
    """A front-end semantic color (``hero``, ``boss``, ``target``...)."""
    table = _SEMANTIC[normalize_palette(palette)]
    return table[name]


def fighter_color(
    palette: str, *, key: str, default_color: Color, is_hero: bool = False
) -> Color:
    """Display color for a fighter under ``palette``.

    The default palette keeps the data-file/front-end color untouched;
    the colorblind palette remaps by enemy key (hero separately), with
    a vermillion fallback for enemies added purely through data.
    """
    normalized = normalize_palette(palette)
    if normalized == PALETTE_HIGH_CONTRAST:
        if is_hero:
            return _HIGH_CONTRAST_HERO
        return _HIGH_CONTRAST_ENEMIES.get(key, (255, 0, 0))
    if normalized != PALETTE_COLORBLIND:
        return default_color
    if is_hero:
        return _COLORBLIND_HERO
    return _COLORBLIND_ENEMIES.get(key, _COLORBLIND_ENEMY_FALLBACK)


def item_color(
    palette: str, *, key: str, kind: str, default_color: Color
) -> Color:
    """Display color for a floor item under ``palette`` (by key, then kind)."""
    normalized = normalize_palette(palette)
    if normalized == PALETTE_HIGH_CONTRAST:
        if key in _HIGH_CONTRAST_ITEMS:
            return _HIGH_CONTRAST_ITEMS[key]
        return _HIGH_CONTRAST_ITEM_KINDS.get(kind, (255, 255, 255))
    if normalized != PALETTE_COLORBLIND:
        return default_color
    if key in _COLORBLIND_ITEMS:
        return _COLORBLIND_ITEMS[key]
    return _COLORBLIND_ITEM_KINDS.get(kind, _WHITE)


def trap_color(palette: str, *, key: str, default_color: Color) -> Color:
    """Display color for a revealed trap under ``palette``."""
    normalized = normalize_palette(palette)
    if normalized == PALETTE_HIGH_CONTRAST:
        return _HIGH_CONTRAST_TRAPS.get(key, (255, 165, 0))
    if normalized != PALETTE_COLORBLIND:
        return default_color
    return _COLORBLIND_TRAPS.get(key, _ORANGE)


def shrine_color(palette: str, *, key: str, default_color: Color) -> Color:
    """Display color for a shrine under ``palette``, by kind."""
    normalized = normalize_palette(palette)
    if normalized == PALETTE_HIGH_CONTRAST:
        return _HIGH_CONTRAST_SHRINES.get(key, (0, 255, 128))
    if normalized != PALETTE_COLORBLIND:
        return default_color
    return _COLORBLIND_SHRINES.get(key, _BLUISH_GREEN)


def status_color(palette: str, status_key: str, default_color: Color) -> Color:
    """Display color for a status marker under ``palette``."""
    normalized = normalize_palette(palette)
    if normalized == PALETTE_HIGH_CONTRAST:
        return _HIGH_CONTRAST_STATUSES.get(status_key, (255, 255, 255))
    if normalized != PALETTE_COLORBLIND:
        return default_color
    return _COLORBLIND_STATUSES.get(status_key, default_color)


def default_settings_path() -> Path:
    """Where the palette preference lives, overridable for tests."""
    override = os.environ.get("AETHERFALL_SETTINGS")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "settings.json"


def _load_settings(path: Path | None) -> dict:
    """Settings mapping, or {} for a missing/corrupt file. Never raises."""
    target = path if path is not None else default_settings_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_settings(updates: dict, path: Path | None) -> bool:
    """Merge ``updates`` into the settings file atomically.

    Other keys already in the file are preserved, so palette,
    large-text, mute, fullscreen, lighting, and reduced-motion
    preferences share one file.
    Never raises.
    """
    target = path if path is not None else default_settings_path()
    data = _load_settings(target)
    data["format"] = SETTINGS_FORMAT
    data["version"] = SETTINGS_VERSION
    data.update(updates)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(target)
    except OSError:
        return False
    return True


def load_palette_preference(path: Path | None = None) -> str:
    """Saved palette, or ``default`` for missing/corrupt settings.

    Never raises: a bad settings file can never block a run. A bare
    ``{"palette": "colorblind"}`` mapping is accepted alongside the
    versioned wrapper this module writes.
    """
    return normalize_palette(_load_settings(path).get("palette"))


def save_palette_preference(palette: str, path: Path | None = None) -> bool:
    """Persist ``palette`` atomically; False if the write failed."""
    return _save_settings({"palette": normalize_palette(palette)}, path)


def load_large_text_preference(path: Path | None = None) -> bool:
    """Saved large-text flag; missing/corrupt settings mean False."""
    return _load_settings(path).get("large_text") is True


def save_large_text_preference(
    large_text: bool, path: Path | None = None
) -> bool:
    """Persist the large-text flag atomically; False if write failed."""
    return _save_settings({"large_text": bool(large_text)}, path)


def load_muted_preference(path: Path | None = None) -> bool:
    """Saved mute flag; missing/corrupt settings mean sound on."""
    return _load_settings(path).get("muted") is True


def save_muted_preference(muted: bool, path: Path | None = None) -> bool:
    """Persist the mute flag atomically; False if write failed."""
    return _save_settings({"muted": bool(muted)}, path)


def load_fullscreen_preference(path: Path | None = None) -> bool:
    """Saved fullscreen flag; missing/corrupt settings mean windowed."""
    return _load_settings(path).get("fullscreen") is True


def save_fullscreen_preference(
    fullscreen: bool, path: Path | None = None
) -> bool:
    """Persist the fullscreen flag atomically; False if write failed."""
    return _save_settings({"fullscreen": bool(fullscreen)}, path)


def load_lighting_preference(path: Path | None = None) -> bool:
    """Saved torch-lighting flag; missing/corrupt settings mean on.

    Only an explicit ``false`` turns it off, so settings files from
    before 0.15.0 (which have no ``lighting`` key) get the new look.
    """
    return _load_settings(path).get("lighting") is not False


def save_lighting_preference(lighting: bool, path: Path | None = None) -> bool:
    """Persist the torch-lighting flag atomically; False if write failed."""
    return _save_settings({"lighting": bool(lighting)}, path)


def load_reduced_motion_preference(path: Path | None = None) -> bool:
    """Saved reduced-motion flag; missing/corrupt settings mean off."""
    return _load_settings(path).get("reduced_motion") is True


def load_brightness_preference(path: Path | None = None) -> str:
    """Saved brightness level; missing/corrupt settings mean normal."""
    return normalize_brightness(_load_settings(path).get("brightness"))


def save_brightness_preference(
    brightness: str, path: Path | None = None
) -> bool:
    """Persist the brightness level atomically; False if write failed."""
    return _save_settings(
        {"brightness": normalize_brightness(brightness)}, path
    )


def save_reduced_motion_preference(
    reduced_motion: bool, path: Path | None = None
) -> bool:
    """Persist the reduced-motion flag atomically; False if write failed."""
    return _save_settings({"reduced_motion": bool(reduced_motion)}, path)


def load_effects_intensity_preference(path: Path | None = None) -> int:
    """Saved effects intensity (0/50/100); missing/corrupt means 100.

    Scales the board shake / hit flash / hit-stop (see
    ``core/effects.py``); settings files from before this
    preference existed have no ``effects_intensity`` key and get
    full intensity, the previous look.
    """
    return normalize_effects_intensity(
        _load_settings(path).get("effects_intensity")
    )


def save_effects_intensity_preference(
    intensity: int, path: Path | None = None
) -> bool:
    """Persist the effects intensity atomically; False if write failed."""
    return _save_settings(
        {"effects_intensity": normalize_effects_intensity(intensity)}, path
    )


def load_lore_preference(path: Path | None = None) -> bool:
    """Saved lore flag; missing/corrupt settings mean lore on.

    Only an explicit ``false`` silences the intro/biome/boss/item
    flavor text, so older settings files get the story.
    """
    return _load_settings(path).get("lore") is not False


def save_lore_preference(lore: bool, path: Path | None = None) -> bool:
    """Persist the lore flag atomically; False if write failed."""
    return _save_settings({"lore": bool(lore)}, path)


def load_language_preference(path: Path | None = None) -> str:
    """Saved lore language (``en``/``pt``); corrupt means English."""
    return normalize_language(_load_settings(path).get("language"))


def save_language_preference(
    language: str, path: Path | None = None
) -> bool:
    """Persist the lore language atomically; False if write failed."""
    return _save_settings(
        {"language": normalize_language(language)}, path
    )


def load_animation_speed_preference(path: Path | None = None) -> int:
    """Saved animation speed (50/100/150); missing/corrupt means 100."""
    return normalize_animation_speed(
        _load_settings(path).get("animation_speed")
    )


def save_animation_speed_preference(
    speed: int, path: Path | None = None
) -> bool:
    """Persist the animation speed atomically; False if write failed."""
    return _save_settings(
        {"animation_speed": normalize_animation_speed(speed)}, path
    )


def load_tutorial_seen_preference(path: Path | None = None) -> bool:
    """Saved tutorial-seen flag; missing/corrupt means first launch.

    The guided tutorial auto-starts only while this is False, so a
    settings file from before the tutorial existed gets the lesson
    once; afterwards it is a menu option (0), never forced again.
    """
    return _load_settings(path).get("tutorial_seen") is True


def save_tutorial_seen_preference(
    seen: bool = True, path: Path | None = None
) -> bool:
    """Persist the tutorial-seen flag atomically; False if write failed."""
    return _save_settings({"tutorial_seen": bool(seen)}, path)
