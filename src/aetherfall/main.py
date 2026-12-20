"""Aetherfall game loop (pygame-ce front end over the headless core)."""

from __future__ import annotations

import argparse
import json
import os
import random
import textwrap
from datetime import date
from pathlib import Path

import pygame

from aetherfall import __version__
from aetherfall.ambient_render import (
    draw_ambient_particles,
    draw_color_grade,
)
from aetherfall.bloom_render import draw_bloom
from aetherfall.boss_bar_render import draw_boss_bar
from aetherfall.core.abilities import (
    ABILITY_ORDER,
    ability_settings,
    adjacent_tiles,
    cooldown_remaining,
    dash_tiles,
    ready_turn_for_use,
    validate_ready_turns,
)
from aetherfall.core.accessibility import (
    ANIMATION_SPEEDS,
    DEFAULT_ANIMATION_SPEED,
    AnimationSpeedClock,
    cycle_animation_speed,
    default_log_export_path,
    export_log,
    normalize_animation_speed,
)
from aetherfall.core.ambient import ambient_particles, color_grade
from aetherfall.core.biomes import biome_for_depth
from aetherfall.core.blink import choose_blink_destination
from aetherfall.core.bloom import (
    MAGIC_ENEMY_KEYS,
    MAGIC_ITEM_KINDS,
    BloomInput,
    resolve_bloom,
)
from aetherfall.core.boss_bar import BossBarTracker
from aetherfall.core.brightness import (
    BRIGHTNESS_LEVELS,
    DEFAULT_BRIGHTNESS,
    next_brightness,
    normalize_brightness,
    vignette_strength,
)
from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.depth_events import (
    FloorEvent,
    elite_settings_for_event,
    event_for_key,
    quiet_removal_count,
    roll_floor_event,
)
from aetherfall.core.difficulty import (
    DEFAULT_DIFFICULTY,
    DIFFICULTIES,
    DIFFICULTY_ORDER,
    difficulty_settings,
)
from aetherfall.core.doors import LockedDoor, door_at, place_locked_door, unlock_door
from aetherfall.core.effects import (
    HitStopClock,
    cycle_effects_intensity,
    effective_intensity,
    hitstop_duration_ms,
    normalize_effects_intensity,
)
from aetherfall.core.elite_aura import resolve_auras
from aetherfall.core.elites import (
    AffixSettings,
    EliteSettings,
    affixes_from_template,
    apply_elite,
    blast_tiles,
    elite_settings_from_template,
    roll_affix,
    should_spawn_elite,
)
from aetherfall.core.entity_shadows import (
    grate_light,
    hero_light,
    resolve_entity_shadow,
    shadow_scale,
    torch_light,
)
from aetherfall.core.floor_transition import (
    MODE_INSTANT,
    FloorTransition,
    transition_mode,
)
from aetherfall.core.fov import compute_fov
from aetherfall.core.hero_classes import (
    DEFAULT_HERO_CLASS,
    HERO_CLASS_ORDER,
    HERO_CLASSES,
    hero_class_settings,
    normalize_hero_class,
)
from aetherfall.core.items import (
    Item,
    equip_armor,
    equip_weapon,
    item_from_template,
    use_item,
)
from aetherfall.core.level_banner import (
    banner_alpha,
    banner_done,
    make_banner,
)
from aetherfall.core.leveling import (
    BOSS_DROP_ITEMS,
    choose_chest_loot,
    growth_for_level,
    rank_for_level,
    xp_for_kill,
    xp_fraction,
    xp_to_next,
)
from aetherfall.core.light_shafts import (
    grate_positions,
    resolve_light_shafts,
)
from aetherfall.core.loot_beams import resolve_loot_beams
from aetherfall.core.lore import (
    LANGUAGES,
    biome_lore,
    boss_taunt,
    epitaph,
    intro_lines,
    item_flavor,
    lore_text,
    normalize_language,
)
from aetherfall.core.low_health import intensity as low_hp_intensity
from aetherfall.core.low_health import is_low_health
from aetherfall.core.map_gen import (
    FLOOR,
    WALL,
    Room,
    generate_dungeon,
    is_walkable,
)
from aetherfall.core.palette import (
    PALETTE_DEFAULT,
    PALETTE_HIGH_CONTRAST,
    PALETTES,
    default_settings_path,
    fighter_color,
    item_color,
    load_animation_speed_preference,
    load_brightness_preference,
    load_effects_intensity_preference,
    load_fullscreen_preference,
    load_language_preference,
    load_large_text_preference,
    load_lighting_preference,
    load_lore_preference,
    load_muted_preference,
    load_palette_preference,
    load_reduced_motion_preference,
    load_tutorial_seen_preference,
    next_palette,
    normalize_palette,
    palette_label,
    save_animation_speed_preference,
    save_brightness_preference,
    save_effects_intensity_preference,
    save_fullscreen_preference,
    save_language_preference,
    save_large_text_preference,
    save_lighting_preference,
    save_lore_preference,
    save_muted_preference,
    save_palette_preference,
    save_reduced_motion_preference,
    save_tutorial_seen_preference,
    semantic_color,
    shrine_color,
)
from aetherfall.core.parallax import resolve_parallax
from aetherfall.core.pathfinding import astar
from aetherfall.core.ranged import can_ranged_attack, distance
from aetherfall.core.records import (
    BestRecord,
    PastRun,
    append_history,
    best_text,
    class_best_text,
    default_history_path,
    default_records_path,
    load_class_records,
    load_history,
    load_records,
    new_best_note,
    run_summary_line,
    update_record,
)
from aetherfall.core.room_decor import room_decor
from aetherfall.core.room_features import (
    DECOR_KINDS,
    place_decor,
    place_pillars,
    place_vault,
)
from aetherfall.core.savegame import (
    SAVE_FORMAT,
    SAVE_VERSION,
    SaveError,
    door_from_dict,
    door_to_dict,
    fighter_from_dict,
    fighter_to_dict,
    grid_from_rows,
    grid_to_rows,
    item_from_dict,
    item_to_dict,
    require_floor,
    require_in_bounds,
    rooms_from_data,
    shrine_from_dict,
    shrine_to_dict,
    trap_from_dict,
    trap_to_dict,
)
from aetherfall.core.seeds import daily_seed, random_seed, resolve_seed
from aetherfall.core.shrines import (
    Shrine,
    ShrineSettings,
    place_shrine,
    shrine_at,
    shrine_settings_from_template,
    use_shrine,
    use_ward_shrine,
)
from aetherfall.core.smoke import aim_suppressed, clear_aims
from aetherfall.core.status import (
    StatusEffect,
    apply_status,
    break_on_damage,
    consume_stun,
    get_status,
    status_from_template,
    tick_statuses,
)
from aetherfall.core.status_display import (
    aiming_tag,
    intent_label,
    pip_text,
    status_label,
)
from aetherfall.core.torch_smoke import resolve_torch_smoke
from aetherfall.core.traps import (
    Trap,
    dart_threatens,
    place_traps,
    reveal_adjacent_traps,
    trap_at,
)
from aetherfall.core.tutorial import (
    ALL_TUTORIAL_STEPS,
    BOW_DUMMY,
    BOW_DUMMY_HP,
    MELEE_DUMMY,
    MELEE_DUMMY_HP,
    POTION_LESSON_WOUND,
    TUTORIAL_DONE,
    TUTORIAL_STEPS,
    advance_step,
    normalize_tutorial_step,
    step_number,
)
from aetherfall.core.tutorial import HERO_START as TUTORIAL_HERO_START
from aetherfall.core.tutorial import POTION_TILE as TUTORIAL_POTION_TILE
from aetherfall.core.tutorial import ROOM_HEIGHT as TUTORIAL_ROOM_HEIGHT
from aetherfall.core.tutorial import ROOM_WIDTH as TUTORIAL_ROOM_WIDTH
from aetherfall.core.tutorial import ROOM_X as TUTORIAL_ROOM_X
from aetherfall.core.tutorial import ROOM_Y as TUTORIAL_ROOM_Y
from aetherfall.core.tutorial import STAIRS as TUTORIAL_STAIRS
from aetherfall.core.visuals import (
    VisualEffects,
    ao_edges,
    glow_pulse,
    hp_bar_fraction,
    torch_brightness,
    torch_warmth,
    wall_torch_positions,
)
from aetherfall.core.wet_floor import reflection_streaks, wet_tiles
from aetherfall.death_dissolve_render import draw_death_dissolve_motes
from aetherfall.elite_aura_render import draw_elite_auras
from aetherfall.entity_shadows_render import draw_entity_shadow
from aetherfall.floor_transition_render import draw_floor_transition
from aetherfall.footprints_render import draw_footprints
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    MOVE_DELTAS,
    action_for_key,
    action_keys_text,
    load_keybindings,
    move_keys_text,
)
from aetherfall.light_shafts_render import draw_grate, draw_light_shafts
from aetherfall.loot_beams_render import draw_loot_beams
from aetherfall.low_health_render import draw_low_health_vignette
from aetherfall.menu_render import (
    draw_death_banner as draw_death_screen,
)
from aetherfall.menu_render import (
    draw_difficulty_menu as draw_menu_title_screen,
)
from aetherfall.parallax_render import draw_parallax
from aetherfall.room_decor_render import draw_room_decor
from aetherfall.sound import SoundBank
from aetherfall.sprites import (
    RENDERER_SPRITES,
    draw_attack_arc,
    draw_boss_intro,
    draw_chest,
    draw_damage_direction,
    draw_death_dissolve,
    draw_decor,
    draw_door,
    draw_fighter,
    draw_floater,
    draw_glow,
    draw_glow_trails,
    draw_hero_cloak,
    draw_hp_bar,
    draw_item,
    draw_minimap,
    draw_panel,
    draw_particles,
    draw_pillar,
    draw_shrine,
    draw_spawn_animation,
    draw_stairs,
    draw_tile,
    draw_trap,
    draw_vault_trim,
    draw_vignette,
    draw_wall_torch,
    draw_xp_bar,
    minimap_rect,
    resolve_renderer,
)
from aetherfall.telegraph import draw_explosion_telegraphs, draw_telegraphs
from aetherfall.torch_smoke_render import draw_torch_smoke
from aetherfall.wet_floor_render import draw_wet_floor

GRID_WIDTH = 44
GRID_HEIGHT = 28
TILE_SIZE = 24
HUD_HEIGHT = 176

COLOR_BACKGROUND = (12, 12, 20)
COLOR_PLAYER = (240, 220, 120)
COLOR_TEXT = (230, 230, 235)
COLOR_HUD = (20, 20, 30)
COLOR_TARGET = (255, 240, 140)
COLOR_BOSS = (230, 80, 220)

VIEW_RADIUS = 8
# Enemies only hunt the hero once they are reasonably close; otherwise the
# whole floor would converge on the entrance before it is even explored.
ENEMY_AGGRO_RANGE = 12

def default_save_path() -> Path:
    """Where F5/F9 save and load, overridable for tests and portable runs."""
    override = os.environ.get("AETHERFALL_SAVE_PATH")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "savegame.json"


def _load_data(filename: str) -> dict | None:
    data_path = Path(__file__).resolve().parents[2] / "data" / filename
    if data_path.is_file():
        return json.loads(data_path.read_text(encoding="utf-8"))
    return None


def load_enemy_templates() -> dict:
    """Load enemy definitions from data/enemies.json.

    Falls back to a single built-in template when the data file is not
    present (for example, when running from an installed wheel).
    """
    templates = _load_data("enemies.json")
    if templates is not None:
        return templates
    return {
        "goblin_skirmisher": {
            "name": "Goblin Skirmisher",
            "hp": 10,
            "attack": 4,
            "defense": 0,
            "speed": 12,
            "tier": 1,
            "color": [80, 200, 80],
        },
        "cultist": {
            "name": "Cultist",
            "hp": 16,
            "attack": 7,
            "defense": 1,
            "speed": 8,
            "tier": 2,
            "color": [200, 70, 90],
            "status_on_hit": "stun",
        },
        "ember_imp": {
            "name": "Ember Imp",
            "hp": 11,
            "attack": 5,
            "defense": 0,
            "speed": 11,
            "tier": 2,
            "color": [255, 120, 60],
            "ranged_range": 5,
            "ranged_attack": 5,
            "status_on_hit": "poison",
        },
        "frost_wraith": {
            "name": "Frost Wraith",
            "hp": 18,
            "attack": 6,
            "defense": 1,
            "speed": 9,
            "tier": 3,
            "color": [165, 225, 255],
            "ranged_range": 5,
            "ranged_attack": 5,
            "status_on_hit": "frozen",
        },
        "venom_viper": {
            "name": "Venom Viper",
            "hp": 11,
            "attack": 5,
            "defense": 0,
            "speed": 14,
            "tier": 2,
            "color": [170, 230, 60],
            "status_on_hit": "poison",
        },
        "aether_warden": {
            "name": "Aether Warden",
            "hp": 48,
            "attack": 8,
            "defense": 1,
            "speed": 7,
            "tier": 3,
            "color": [230, 80, 220],
            "ranged_range": 6,
            "ranged_attack": 7,
            "status_on_hit": "poison",
            "boss": True,
            "boss_cycle": 0,
        },
        "pyre_tyrant": {
            "name": "Pyre Tyrant",
            "hp": 44,
            "attack": 9,
            "defense": 2,
            "speed": 6,
            "tier": 3,
            "color": [235, 70, 40],
            "ranged_range": 5,
            "ranged_attack": 6,
            "status_on_hit": "stun",
            "boss": True,
            "boss_cycle": 1,
        },
    }


def load_item_templates() -> dict:
    """Load item definitions from data/items.json (with a fallback)."""
    templates = _load_data("items.json")
    if templates is not None:
        return templates
    return {
        "health_potion": {
            "name": "Health Potion",
            "kind": "potion",
            "heal": 15,
            "cures_status": "poison",
            "color": [220, 80, 80],
        },
        "greater_health_potion": {
            "name": "Greater Health Potion",
            "kind": "potion",
            "heal": 30,
            "cures_status": "poison",
            "color": [240, 140, 60],
        },
        "regeneration_potion": {
            "name": "Regeneration Potion",
            "kind": "potion",
            "heal": 0,
            "grants_status": "regeneration",
            "color": [90, 220, 230],
        },
        "short_bow": {
            "name": "Short Bow",
            "kind": "weapon",
            "damage": 5,
            "range": 6,
            "status_on_hit": "poison",
            "color": [190, 140, 80],
        },
        "arrows": {
            "name": "Arrows",
            "kind": "ammo",
            "amount": 6,
            "color": [230, 210, 160],
        },
        "stun_bomb": {
            "name": "Stun Bomb",
            "kind": "bomb",
            "range": 6,
            "status_on_hit": "stun",
            "color": [250, 230, 90],
        },
        "leather_armor": {
            "name": "Leather Armor",
            "kind": "armor",
            "defense_bonus": 1,
            "color": [170, 120, 70],
        },
        "chainmail": {
            "name": "Chainmail",
            "kind": "armor",
            "defense_bonus": 2,
            "color": [180, 190, 205],
        },
        "plate_armor": {
            "name": "Plate Armor",
            "kind": "armor",
            "defense_bonus": 3,
            "color": [220, 225, 240],
        },
        "dagger": {
            "name": "Dagger",
            "kind": "melee_weapon",
            "attack_bonus": 1,
            "color": [200, 205, 220],
        },
        "sword": {
            "name": "Sword",
            "kind": "melee_weapon",
            "attack_bonus": 2,
            "color": [170, 200, 240],
        },
        "axe": {
            "name": "Axe",
            "kind": "melee_weapon",
            "attack_bonus": 3,
            "color": [240, 170, 90],
        },
        "blink_scroll": {
            "name": "Blink Scroll",
            "kind": "scroll",
            "effect": "blink",
            "color": [170, 120, 255],
        },
        "frost_bomb": {
            "name": "Frost Bomb",
            "kind": "bomb",
            "range": 6,
            "status_on_hit": "frozen",
            "color": [150, 220, 255],
        },
        "brass_key": {
            "name": "Brass Key",
            "kind": "key",
            "color": [240, 200, 80],
        },
        "smoke_bomb": {
            "name": "Smoke Bomb",
            "kind": "smoke",
            "smoke_turns": 3,
            "color": [170, 175, 185],
        },
    }


def load_status_templates() -> dict:
    """Load status definitions from data/status_effects.json."""
    templates = _load_data("status_effects.json")
    if templates is not None:
        return templates
    return {
        "poison": {"name": "Poison", "damage_per_turn": 1, "duration": 3},
        "regeneration": {
            "name": "Regeneration",
            "healing_per_turn": 2,
            "duration": 5,
        },
        "stun": {"name": "Stun", "duration": 1, "skips_turn": True},
        "frozen": {
            "name": "Frozen",
            "duration": 2,
            "skips_turn": True,
            "breaks_on_damage": True,
        },
    }


def load_trap_templates() -> dict:
    """Load trap definitions from data/traps.json (with a fallback)."""
    templates = _load_data("traps.json")
    if templates is not None:
        return templates
    return {
        "spike_trap": {
            "name": "Spike Trap",
            "damage": 6,
            "glyph": "^",
            "color": [225, 225, 235],
            "weight": 3,
        },
        "snare_trap": {
            "name": "Snare Trap",
            "status_on_hit": "stun",
            "glyph": "o",
            "color": [250, 230, 90],
            "weight": 2,
        },
        "dart_trap": {
            "name": "Dart Trap",
            "damage": 4,
            "effect": "dart",
            "range": 4,
            "min_level": 2,
            "weight": 2,
            "glyph": "!",
            "color": [255, 120, 80],
        },
        "alarm_trap": {
            "name": "Alarm Trap",
            "effect": "alarm",
            "radius": 10,
            "duration": 6,
            "min_level": 3,
            "weight": 1,
            "glyph": "A",
            "color": [255, 210, 60],
        },
        "teleport_trap": {
            "name": "Teleport Trap",
            "effect": "teleport",
            "min_level": 4,
            "weight": 1,
            "glyph": "*",
            "color": [190, 130, 255],
        },
    }


def load_shrine_templates() -> dict:
    """Load shrine definitions from data/shrines.json (with a fallback)."""
    templates = _load_data("shrines.json")
    if templates is not None:
        return templates
    return {
        "healing_shrine": {
            "name": "Healing Shrine",
            "heal_fraction": 0.4,
            "min_level": 2,
            "chance": 0.5,
            "glyph": "&",
            "color": [95, 235, 170],
        },
        "ward_shrine": {
            "name": "Ward Shrine",
            "effect": "ward",
            "ward_turns": 3,
            "min_level": 2,
            "chance": 0.35,
            "glyph": "§",
            "color": [150, 140, 255],
        },
    }


def load_shrine_settings(key: str = "healing_shrine") -> ShrineSettings:
    """Shrine tuning for ``key`` from data/shrines.json (defaults if absent)."""
    return shrine_settings_from_template(
        key, load_shrine_templates().get(key)
    )


def load_elite_settings() -> EliteSettings:
    """Elite modifiers from data/elites.json (defaults if absent)."""
    templates = _load_data("elites.json")
    if templates is None:
        return elite_settings_from_template(None)
    return elite_settings_from_template(templates.get("elite"))


def load_affix_settings() -> tuple[AffixSettings, ...]:
    """Elite affixes from data/elites.json (built-ins if absent)."""
    templates = _load_data("elites.json")
    if templates is None:
        return affixes_from_template(None)
    return affixes_from_template(templates.get("affixes"))


def status_template(key: str | None) -> StatusEffect | None:
    """Resolve a status key from the data file to a fresh template."""
    if not key:
        return None
    template = load_status_templates().get(key)
    if template is None:
        return None
    return status_from_template(key, template)


def bomb_name(key: str) -> str:
    """Lowercase display name for a bomb item key, for log text."""
    template = load_item_templates().get(key, {})
    return str(template.get("name", key)).lower()


class Game:
    """One run: descend level by level until the hero falls."""

    def __init__(
        self,
        seed: int = 42,
        difficulty: str = DEFAULT_DIFFICULTY,
        hero_class: str = DEFAULT_HERO_CLASS,
        keybindings: dict[str, tuple[int, ...]] | None = None,
        *,
        choosing_difficulty: bool = False,
        seed_message: str | None = None,
        records_path: Path | None = None,
        palette: str = PALETTE_DEFAULT,
        palette_path: Path | None = None,
        large_text: bool = False,
        muted: bool = False,
        history_path: Path | None = None,
        daily: bool = False,
        fullscreen: bool = False,
        lighting: bool = True,
        reduced_motion: bool = False,
        effects_intensity: int = 100,
        brightness: str = DEFAULT_BRIGHTNESS,
        lore: bool = True,
        lang: str = "en",
        show_intro: bool = False,
        animation_speed: int = DEFAULT_ANIMATION_SPEED,
        log_export_path: Path | None = None,
        tutorial: bool = False,
    ) -> None:
        self.seed = seed
        # Readable note when an entered seed was rejected and a random
        # one rolled instead; shown in the menu and opening log.
        self.seed_message = seed_message
        # Daily run: the seed came from the calendar date (see
        # core/seeds.daily_seed). The flag only names the seed as
        # daily in the menu/HUD/log; generation is identical, and
        # the flag is saved so a loaded daily run still names it.
        # Entering a seed manually (or a random restart) clears it.
        self.daily = bool(daily)
        self.difficulty = (
            difficulty if difficulty in DIFFICULTIES else DEFAULT_DIFFICULTY
        )
        # Hero class (core/hero_classes.py): run state, saved
        # additively; older saves load as the Wanderer they were
        # played by. The menu can change it before the run starts;
        # generation/spawns never depend on it.
        self.hero_class = normalize_hero_class(hero_class)
        self.keybindings = (
            dict(keybindings) if keybindings is not None else dict(DEFAULT_KEYBINDINGS)
        )
        # Best-run records: the front end passes the records file so
        # death can update it and the menu can show it. Direct
        # construction (tests, tools) leaves it None, which disables
        # record persistence instead of touching the player's home.
        self.records_path = records_path
        self.records: dict[str, BestRecord] = (
            load_records(records_path) if records_path is not None else {}
        )
        self.class_records: dict[str, dict[str, BestRecord]] = (
            load_class_records(records_path)
            if records_path is not None
            else {}
        )
        # Past-runs history, beside the best-run records: when only a
        # records file is given, the history lives next to it as
        # history.json; the front end may name it explicitly (the
        # $AETHERFALL_HISTORY override). No path at all (direct
        # construction) disables history persistence, like records.
        if history_path is None and records_path is not None:
            history_path = records_path.with_name("history.json")
        self.history_path = history_path
        self.history: list[PastRun] = (
            load_history(history_path) if history_path is not None else []
        )
        # Accessibility palette (front-end preference, never saved in
        # the run): the front end passes the saved preference and the
        # settings file so toggling persists; direct construction
        # (tests, tools) toggles in memory only.
        self.palette = normalize_palette(palette)
        self.palette_path = palette_path
        # Large-text HUD preference; shares the settings file (and
        # palette_path) with the palette, likewise never saved.
        self.large_text = bool(large_text)
        # Mute preference; shares the settings file too. _play checks
        # it directly, so sounds attached later are silenced as well.
        self.muted = bool(muted)
        # Fullscreen preference; shares the settings file too. The
        # main loop owns the actual display mode and applies this
        # state (SCALED, so the logical size never changes); the
        # game only records/toggles/persists it, which keeps the
        # toggle testable headlessly.
        self.fullscreen = bool(fullscreen)
        # Pseudo-3D presentation preferences (0.15.0); share the
        # settings file too, never saved in the run. Lighting is the
        # torch falloff/vignette; reduced motion stills the sprite
        # animation. Both are rendering-only (core/visuals.py).
        self.lighting = bool(lighting)
        self.reduced_motion = bool(reduced_motion)
        # Effects intensity (0/50/100): scales board shake, hit
        # flash, and hit-stop; shares the settings file, never
        # saved in the run. Reduced motion overrides it to an
        # effective 0 (see core/effects.py).
        self.effects_intensity = normalize_effects_intensity(
            effects_intensity
        )
        # Brightness/gamma level (F6 cycles dim/normal/bright/
        # vivid); scales torch falloff + vignette with a hard
        # ambient floor, presentation only, never saved in the run.
        self.brightness = normalize_brightness(brightness)
        # Lore/flavor text (core/lore.py): intro page, biome
        # lines on descend, boss taunts, item flavor, death
        # epitaphs. Presentation only, shares the settings
        # file, never saved in the run; --no-lore silences it.
        # ``lang`` selects the lore table (en/pt) and is the
        # hook the pt-BR i18n work threads through Game.
        self.lore = bool(lore)
        self.lang = normalize_language(lang)
        # Animation speed (50/100/150%): scales only the renderer's
        # animation clock; input/turns/rules never wait on it.
        # Shares the settings file, never saved in the run. Reduced
        # motion still stills motion outright at every speed.
        self.animation_speed = normalize_animation_speed(animation_speed)
        self.animation_clock = AnimationSpeedClock()
        # End-screen entrance clock (presentation only, never
        # saved): animation-clock ms when the death banner first
        # appeared, so it can settle in (core/end_screen.py).
        # ``draw`` stamps/clears it; a loaded dead save simply
        # plays the entrance once.
        self._end_screen_started_ms: int | None = None
        # Plain-text log export destination (F12); front end passes
        # the default path, tests pass a temp file. None means the
        # default ~/.aetherfall/log-export.txt at export time.
        self.log_export_path = log_export_path
        # Transient animation observer: baselines/effects only,
        # reset on every new floor, never saved, never read by rules.
        self.visual_effects = VisualEffects()
        # Boss bar/banner tracker: seen latch + intro clock,
        # transient presentation state, reset per floor, never
        # saved and never read by rules (core/boss_bar.py).
        self.boss_bar = BossBarTracker()
        # Floor-descent transition (core/floor_transition.py):
        # queued by descend(), painted by draw(), skipped by any
        # keypress. Transient presentation state, never saved and
        # never read by rules; the snapshot is the old floor's
        # board as last drawn while standing on the stairs, so
        # the iris can close over the floor being left.
        self.floor_transition: FloorTransition | None = None
        self._floor_snapshot: pygame.Surface | None = None
        # Level-up banner (core/level_banner.py): (title, subtitle)
        # queued by _apply_level_ups, painted by draw() on the real
        # clock, dismissed by any keypress without consuming it.
        # Transient presentation state, never saved, never read
        # by rules.
        self.level_banner: tuple[str, str] | None = None
        self.level_banner_started_ms: int | None = None
        # Hit-stop clock: maps real ticks to the animation clock
        # draw() renders with, freezing it briefly on impactful
        # hits. Transient, never saved, input never waits on it.
        self.hit_stop = HitStopClock()
        self._new_record_note = ""
        # Guided tutorial (core/tutorial.py): a scripted safe floor
        # teaching move/attack/bow/potion/descend, auto-started on
        # first launch only and reachable again from the menu (0).
        # Saved additively so a mid-lesson save resumes the lesson;
        # finishing or skipping (Esc) starts a fresh real floor 1.
        self.tutorial_active = bool(tutorial)
        self.tutorial_step = TUTORIAL_STEPS[0]
        # Run-start menu state; transient UI, never saved. Direct
        # construction (tests, tools) skips it and plays immediately.
        self.choosing_difficulty = (
            choosing_difficulty and not self.tutorial_active
        )
        self.entering_seed = False
        self.seed_entry = ""
        # Arrow-key menu cursor: an index over the six selectable
        # rows (the three hero classes, then the three difficulties).
        # Moving the cursor onto a row selects it — a class row
        # equips that class, a difficulty row arms that difficulty —
        # and Enter starts on the armed difficulty. Transient UI
        # state, never saved, never read by generation or rules.
        self.menu_cursor = HERO_CLASS_ORDER.index(self.hero_class)
        self.menu_difficulty = self.difficulty
        # Free-action overlay ("inventory" / "help" / "inspect" /
        # "records" / None); transient UI, never saved, and
        # opening/closing never spends a turn.
        self.overlay: str | None = (
            "lore" if show_intro and self.lore else None
        )
        # Enemy shown by the inspect overlay; transient, and only
        # ever a currently visible enemy (see inspect_lines).
        self.inspected: Fighter | None = None
        self.level = 1
        self.player = self._starting_hero()
        self.inventory = self.class_settings.starting_inventory
        self.turn_count = 0
        self.enemies_defeated = 0
        self._counted_kills: set[int] = set()
        self.log: list[str] = (
            self._tutorial_opening_log()
            if self.tutorial_active
            else self._opening_log()
        )
        self.grid: list[list[int]] = []
        self.rooms = []
        self.enemies: list[Fighter] = []
        self.items: list[Item] = []
        self.traps: list[Trap] = []
        self.doors: list[LockedDoor] = []
        self.shrines: list[Shrine] = []
        # Room variety (core/room_features.py): solid pillars,
        # walkable biome decor, vault-chamber floor. Additive save.
        self.pillars: set[tuple[int, int]] = set()
        self.decor: dict[tuple[int, int], str] = {}
        self.vault_tiles: set[tuple[int, int]] = set()
        # Depth event (core/depth_events.py): this floor's modifier
        # or None; rolled in _generate_level, saved additively.
        self.floor_event: FloorEvent | None = None
        self.stairs: tuple[int, int] = (0, 0)
        self.visible: set[tuple[int, int]] = set()
        self.explored: set[tuple[int, int]] = set()
        self._floor_cleared_announced = False
        self._death_announced = False
        # Low-HP warning cue: warned once per dip into the HP bar's
        # low band (<=25%); healing back above it re-arms. Transient
        # presentation state, never saved.
        self._low_hp_warned = False
        self.targeting_mode = False
        self.selected_target: Fighter | None = None
        # Active smoke: enemy phases of ranged-aim suppression left
        # (see core/smoke.py for the counting contract). Run state,
        # saved additively; a fresh run starts clear.
        self.smoke_turns = 0
        # Hero abilities (core/abilities.py): ready-turn per ability
        # key, saved additively; a missing entry is ready. Dash
        # aiming and the dash's telegraph i-frames are transient:
        # aiming never survives a save/load, and i-frames last only
        # for the enemy phase right after the dash.
        self.ability_ready_turn: dict[str, int] = {}
        self.dash_mode = False
        self._dash_i_frames = False
        self._boss_reward_claimed = False
        # Hero progression (core/leveling.py): XP and hero level
        # persist across floors for the whole run and are saved
        # additively; stat growth is applied to the hero fighter
        # itself at level-up, so it rides the fighter save fields.
        self.hero_xp = 0
        self.hero_level = 1
        # Boss chest (core/leveling.py): set when the floor's boss
        # falls, opened by stepping onto it; per-floor state, saved
        # additively, reset with each new floor.
        self.boss_chest: dict | None = None
        # Set when a poison tick shatters the hero's frozen status at
        # the start of an attempted action: statuses already ticked
        # for this turn, so _finish_player_turn must not tick again.
        self._pre_ticked_turn = False
        self.sounds: SoundBank | None = None
        self._generate_level()
        if self.tutorial_active:
            # Starting the lesson counts as seen: quitting mid-way
            # must not force it again next launch (menu U reopens).
            self._mark_tutorial_seen()

    # -- guided tutorial ------------------------------------------------

    def _mark_tutorial_seen(self) -> None:
        if self.palette_path is not None:
            save_tutorial_seen_preference(True, self.palette_path)

    def tutorial_prompt(self) -> str:
        """Current lesson instruction, naming the active bindings."""
        prompts = {
            "move": (
                f"Move with {move_keys_text(self.keybindings)} "
                "— one tile per turn."
            ),
            "attack": (
                "Walk into the training dummy to bump-attack it."
            ),
            "bow": (
                f"Press {self._key_text('shoot')} to shoot the far "
                f"dummy ({self._key_text('target')} targets first)."
            ),
            "potion": (
                "You are hurt — press "
                f"{self._key_text('heal', limit=1)} to drink a "
                "health potion."
            ),
            "descend": (
                "Stand on the stairs (>) and press "
                f"{self._key_text('descend', limit=1)} to descend."
            ),
        }
        return prompts.get(self.tutorial_step, "")

    def _tutorial_opening_log(self) -> list[str]:
        return [
            (
                "Welcome to Aetherfall — a safe training room. "
                "Five short lessons, then the real dungeon. "
                f"Esc skips. {self.seed_label}."
            ),
            f"Lesson 1/{len(TUTORIAL_STEPS)}: {self.tutorial_prompt()}",
        ]

    def start_tutorial(self) -> bool:
        """Start the guided tutorial from the run-start menu (0).

        Uses the difficulty/class currently selected on the menu;
        finishing or skipping then starts that run for real.
        """
        if not self.choosing_difficulty:
            return False
        self.tutorial_active = True
        self.tutorial_step = TUTORIAL_STEPS[0]
        self.choosing_difficulty = False
        self.entering_seed = False
        self.seed_entry = ""
        self.overlay = None
        self.inspected = None
        self._new_record_note = ""
        self.level = 1
        self.turn_count = 0
        self.enemies_defeated = 0
        self._counted_kills = set()
        self.player = self._starting_hero()
        self.inventory = self.class_settings.starting_inventory
        self.smoke_turns = 0
        self.log = self._tutorial_opening_log()
        self._death_announced = False
        self._low_hp_warned = False
        self._generate_level()
        self._mark_tutorial_seen()
        return True

    def skip_tutorial(self) -> bool:
        """Leave the lesson early (Esc); starts the real run."""
        if not self.tutorial_active:
            return False
        self._finish_tutorial(completed=False)
        return True

    def _finish_tutorial(self, *, completed: bool) -> None:
        """End the lesson and start a fresh real floor 1.

        Hero, pack, turns, and kills reset, so nothing spent or
        earned in the training room leaks into the run; seed,
        difficulty, class, and daily flag carry over unchanged.
        """
        self.tutorial_active = False
        self.tutorial_step = TUTORIAL_DONE
        self._mark_tutorial_seen()
        self.choosing_difficulty = False
        self.entering_seed = False
        self.seed_entry = ""
        self.overlay = None
        self.inspected = None
        self._new_record_note = ""
        self.level = 1
        self.turn_count = 0
        self.enemies_defeated = 0
        self._counted_kills = set()
        self.player = self._starting_hero()
        self.inventory = self.class_settings.starting_inventory
        self.smoke_turns = 0
        self.log = self._opening_log()
        self._death_announced = False
        self._low_hp_warned = False
        self._generate_level()
        self.log.append(
            "Tutorial complete — good luck down there! "
            "(Press 0 on the menu to replay it.)"
            if completed
            else "Tutorial skipped — good luck down there! "
            "(Press 0 on the menu to replay it.)"
        )
        self._play("descend" if completed else "pickup")

    def _tutorial_dummy(
        self, position: tuple[int, int], hp: int, key: str
    ) -> Fighter:
        """A harmless training dummy wearing a real enemy sprite."""
        template = load_enemy_templates().get(key, {})
        return Fighter(
            name="Training Dummy",
            hp=hp,
            max_hp=hp,
            attack=1,
            defense=0,
            speed=1,
            position=position,
            color=tuple(template.get("color", (200, 180, 140))),
            key=key,
        )

    def _ensure_tutorial_target(self) -> None:
        """Guarantee the current lesson can always be completed.

        Out-of-order play can remove a lesson's target (both
        dummies shot early, the potion drunk at full HP, arrows
        spent); entering a lesson restocks whatever it needs.
        """
        living = [enemy for enemy in self.enemies if enemy.is_alive]
        if self.tutorial_step == "attack" and not living:
            spot = (self.player.position[0] + 1, self.player.position[1])
            if not is_walkable(self.grid, spot[0], spot[1]):
                spot = (self.player.position[0] - 1, self.player.position[1])
            self.enemies.append(
                self._tutorial_dummy(spot, MELEE_DUMMY_HP, "cave_bat")
            )
        elif self.tutorial_step == "bow":
            if self.arrow_count() <= 0:
                self.inventory["arrows"] = self.inventory.get("arrows", 0) + 6
            if not living:
                spot = (
                    min(self.player.position[0] + 4, TUTORIAL_STAIRS[0] - 1),
                    self.player.position[1],
                )
                if spot == self.player.position:
                    spot = (self.player.position[0] - 4, self.player.position[1])
                self.enemies.append(
                    self._tutorial_dummy(spot, BOW_DUMMY_HP, "goblin_skirmisher")
                )
            self._update_fov()
        elif self.tutorial_step == "potion":
            if self.potion_count() <= 0:
                self.inventory["health_potion"] = (
                    self.inventory.get("health_potion", 0) + 1
                )
            wound = min(
                POTION_LESSON_WOUND,
                max(0, self.player.max_hp - 1),
            )
            if self.player.hp > self.player.max_hp - wound:
                self.player.hp = self.player.max_hp - wound
                self.log.append(
                    "A training trap nicks you — time to heal."
                )

    def _tutorial_advance(self, action: str) -> None:
        """Record a performed verb; prompt for the next lesson."""
        if not self.tutorial_active:
            return
        next_step = advance_step(self.tutorial_step, action)
        if next_step == self.tutorial_step:
            return
        self.tutorial_step = next_step
        if next_step == TUTORIAL_DONE:
            return  # descend() owns the completion transition.
        self._ensure_tutorial_target()
        self.log.append(
            f"Lesson {step_number(next_step)}/{len(TUTORIAL_STEPS)}: "
            f"{self.tutorial_prompt()}"
        )

    @property
    def difficulty_label(self) -> str:
        return difficulty_settings(self.difficulty).label

    @property
    def class_settings(self):
        """Starting profile/trait for this run's hero class."""
        return hero_class_settings(self.hero_class)

    @property
    def hero_class_label(self) -> str:
        return self.class_settings.label

    def _starting_hero(self) -> Fighter:
        """Fresh hero for the chosen class (position set by floor gen)."""
        settings = self.class_settings
        return Fighter(
            name="Hero",
            hp=settings.max_hp,
            max_hp=settings.max_hp,
            attack=settings.attack,
            defense=settings.defense,
            speed=settings.speed,
            color=COLOR_PLAYER,
            armor_bonus=settings.armor_bonus,
            armor_key=settings.armor_key,
            armor_name=settings.armor_name,
        )

    def choose_hero_class(self, hero_class: str) -> bool:
        """Pick the hero class from the start menu (keys 4/5/6).

        Only valid while the menu is open, so class can never be
        changed mid-run. The floor is not regenerated: generation
        and spawns are class-independent, so the same seed is the
        same dungeon for every class. The menu stays open so the
        player still picks a difficulty.
        """
        if not self.choosing_difficulty or hero_class not in HERO_CLASSES:
            return False
        self.hero_class = hero_class
        self.menu_cursor = HERO_CLASS_ORDER.index(hero_class)
        self.player = self._starting_hero()
        self.inventory = self.class_settings.starting_inventory
        self.log = self._opening_log()
        return True

    # -- menu cursor (arrow-key navigation) ---------------------------

    def _apply_menu_cursor(self) -> None:
        """Select whatever row the menu cursor is resting on."""
        if self.menu_cursor < len(HERO_CLASS_ORDER):
            self.choose_hero_class(HERO_CLASS_ORDER[self.menu_cursor])
        else:
            index = self.menu_cursor - len(HERO_CLASS_ORDER)
            self.menu_difficulty = DIFFICULTY_ORDER[index]

    def menu_move_cursor(self, delta: int) -> bool:
        """Move the menu highlight by ``delta`` rows (Up/Down).

        Wraps around the six selectable rows; landing on a row
        selects it, so the highlight and the [selected] markers
        always agree. Only valid while the menu is open.
        """
        if not self.choosing_difficulty:
            return False
        total = len(HERO_CLASS_ORDER) + len(DIFFICULTY_ORDER)
        self.menu_cursor = (self.menu_cursor + delta) % total
        self._apply_menu_cursor()
        return True

    def menu_adjust(self, delta: int) -> bool:
        """Cycle the selection within its section (Left/Right).

        On a class row, Left/Right switch to the previous/next
        class; on a difficulty row, to the previous/next
        difficulty. The cursor follows the new selection.
        """
        if not self.choosing_difficulty:
            return False
        if self.menu_cursor < len(HERO_CLASS_ORDER):
            index = HERO_CLASS_ORDER.index(self.hero_class)
            index = (index + delta) % len(HERO_CLASS_ORDER)
            self.choose_hero_class(HERO_CLASS_ORDER[index])
        else:
            index = DIFFICULTY_ORDER.index(self.menu_difficulty)
            index = (index + delta) % len(DIFFICULTY_ORDER)
            self.menu_difficulty = DIFFICULTY_ORDER[index]
            self.menu_cursor = len(HERO_CLASS_ORDER) + index
        return True

    @property
    def biome(self):
        """Depth biome theme for the current floor (core/biomes.py).

        Derived from ``level`` alone: no save field, no seed or
        spawn effect, and pre-0.18.0 saves get the right theme.
        """
        return biome_for_depth(self.level)

    @property
    def seed_label(self) -> str:
        """Menu/log seed wording, naming a daily seed as daily."""
        if self.daily:
            return f"Daily seed: {self.seed}"
        return f"Seed: {self.seed}"

    @property
    def palette_label(self) -> str:
        return palette_label(self.palette)

    def toggle_palette(self) -> str:
        """Cycle default/colorblind/high-contrast palette; free.

        Reachable from the difficulty menu (C) and in game (the
        remappable ``palette`` action, default C). Never spends a turn
        or wastes a stunned recovery. Persists to the settings file
        when the front end provided one; a failed write is logged and
        the in-memory choice still applies.
        """
        self.palette = next_palette(self.palette)
        message = f"Palette: {self.palette_label}."
        if self.palette_path is not None and not save_palette_preference(
            self.palette, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.palette

    def toggle_large_text(self) -> bool:
        """Flip the large-text HUD; a free action, persisted like palette.

        Reachable from the difficulty menu (T) and in game (the
        remappable ``large_text`` action, default T), or at launch
        with ``--large-text``. Never spends a turn.
        """
        self.large_text = not self.large_text
        message = (
            "Large text: on." if self.large_text else "Large text: off."
        )
        if self.palette_path is not None and not save_large_text_preference(
            self.large_text, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.large_text

    @property
    def sound_label(self) -> str:
        return "off" if self.muted else "on"

    def toggle_mute(self) -> bool:
        """Flip sound on/off; a free action, persisted like palette.

        Reachable from the difficulty menu (M) and in game (the
        remappable ``mute`` action, default M), or at launch with
        ``--mute``. Silences the procedural sound effects; never
        spends a turn or wastes a stunned/frozen recovery.
        """
        self.muted = not self.muted
        if self.sounds is not None:
            self.sounds.set_muted(self.muted)
        message = "Sound: off (muted)." if self.muted else "Sound: on."
        if self.palette_path is not None and not save_muted_preference(
            self.muted, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.muted

    @property
    def fullscreen_label(self) -> str:
        return "on" if self.fullscreen else "off"

    def toggle_fullscreen(self) -> bool:
        """Flip fullscreen/windowed; a free action, persisted.

        **F11** is a fixed fallback key (like the menu keys) and
        the default of the remappable ``fullscreen`` action,
        reachable on
        the difficulty menu, in game, while an overlay is open, and
        during seed entry; ``--fullscreen`` / ``--windowed`` set it
        at launch. It never spends a turn or wastes a
        stunned/frozen recovery, and never restarts the run: the
        main loop notices the state change and re-applies the
        display mode with ``pygame.SCALED``, so the logical size —
        and every HUD/overlay/minimap layout — is identical in
        both modes.
        """
        self.fullscreen = not self.fullscreen
        message = (
            "Fullscreen: on (F11 toggles)."
            if self.fullscreen
            else "Fullscreen: off, windowed (F11 toggles)."
        )
        if self.palette_path is not None and not save_fullscreen_preference(
            self.fullscreen, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.fullscreen

    @property
    def lighting_label(self) -> str:
        return "on" if self.lighting else "off"

    def toggle_lighting(self) -> bool:
        """Flip torch lighting/vignette; a free action, persisted.

        Reachable from the difficulty menu (fixed **F2**) and in
        game (the remappable ``lighting`` action, default F2), or
        at launch with ``--lighting`` / ``--no-lighting``.
        Rendering only: field of view, explored memory, and every
        rule are identical either way, and markers draw above the
        lighting so readability never depends on it.
        """
        self.lighting = not self.lighting
        message = (
            "Torch lighting: on (F2 toggles)."
            if self.lighting
            else "Torch lighting: off (F2 toggles)."
        )
        if self.palette_path is not None and not save_lighting_preference(
            self.lighting, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.lighting

    @property
    def motion_label(self) -> str:
        return "reduced" if self.reduced_motion else "full"

    def toggle_reduced_motion(self) -> bool:
        """Flip reduced motion; a free action, persisted.

        Reachable from the difficulty menu (fixed **F3**) and in
        game (the remappable ``reduced_motion`` action, default
        F3), or at launch with ``--reduced-motion``. Reduced motion
        stills tile slides, the idle bob, lunges/recoil, the
        hero-damage board shake, and rising damage numbers/death
        dissolves (numbers still appear statically and fade; the
        damage-direction chevron turns steady and short). It also
        overrides the effects intensity to 0, so no hit flash or
        hit-stop either. Animation never delays input either way.
        """
        self.reduced_motion = not self.reduced_motion
        message = (
            "Reduced motion: on (F3 toggles)."
            if self.reduced_motion
            else "Reduced motion: off, full animation (F3 toggles)."
        )
        if self.palette_path is not None and not save_reduced_motion_preference(
            self.reduced_motion, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.reduced_motion

    @property
    def effects_intensity_label(self) -> str:
        return f"{self.effects_intensity}%"

    def cycle_effects_intensity(self) -> int:
        """Cycle effects intensity 100 -> 50 -> 0; free, persisted.

        Reachable from the difficulty menu (fixed **F4**) and in
        game (the remappable ``effects_intensity`` action, default
        F4), or at launch with ``--effects-intensity``. Scales the
        hero-damage board shake, the hit flash, and the hit-stop
        freeze on impactful hits, and scales the damage-direction
        chevron and death-dissolve particles (the chevron itself
        never vanishes — it is information); reduced motion (F3)
        overrides
        it to an effective 0 regardless. Presentation only: rules,
        seeds, and saves are identical at every intensity, and
        cycling never spends a turn.
        """
        self.effects_intensity = cycle_effects_intensity(
            self.effects_intensity
        )
        message = (
            f"Effects intensity: {self.effects_intensity_label} "
            "(F4 cycles 100/50/0)."
        )
        if self.reduced_motion and self.effects_intensity:
            message += " Reduced motion overrides it to 0 for now."
        if self.palette_path is not None and (
            not save_effects_intensity_preference(
                self.effects_intensity, self.palette_path
            )
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.effects_intensity

    @property
    def brightness_label(self) -> str:
        return self.brightness

    def cycle_brightness(self) -> str:
        """Cycle brightness dim->normal->bright->vivid; free, persisted.

        Reachable from the difficulty menu (fixed **F6**) and in
        game (the remappable ``brightness`` action, default F6),
        or at launch with ``--brightness LEVEL``. Scales the torch
        falloff and softens/strengthens the vignette inversely;
        the ambient floor in core/brightness.py means no visible
        tile ever drops below the edge readability guarantee, so
        threats stay visible at every level.
        """
        self.brightness = next_brightness(self.brightness)
        message = f"Brightness: {self.brightness} (F6 cycles)."
        if self.palette_path is not None and not save_brightness_preference(
            self.brightness, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.brightness

    @property
    def lore_label(self) -> str:
        return "on" if self.lore else "off"

    def toggle_lore(self) -> bool:
        """Flip lore/flavor text; a free action, persisted.

        Reachable at launch with ``--lore`` / ``--no-lore``; the
        lore page itself is the remappable ``lore`` action
        (default F7, also fixed on the menu). Turning lore off
        silences the intro page, biome lines, boss taunts, item
        flavor, and epitaphs; rules/seeds/saves never change.
        """
        self.lore = not self.lore
        message = lore_text(
            "ui.lore_on" if self.lore else "ui.lore_off", self.lang
        )
        if self.palette_path is not None and not save_lore_preference(
            self.lore, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.lore

    def lore_lines(self) -> list[str]:
        """Lore overlay text: intro, here-and-now, carried notes.

        Kept as data like the other overlays. Carried-item flavor
        is capped so the panel fits both text sizes with a full
        pack; the table itself covers every item (pickup log
        lines quote it too).
        """
        lines = intro_lines(self.lang)[:-1]

        def wrapped(text: str) -> None:
            # Dynamic lines wrap so the panel fits large text too.
            lines.extend(textwrap.wrap(text, width=68) or [text])

        wrapped(
            f"{lore_text('ui.here', self.lang)}: {self.biome.name}. "
            f"{biome_lore(self.biome.key, self.level, self.lang)}"
        )
        boss = self.living_boss()
        if boss is not None:
            taunt = boss_taunt(boss.key, "arrival", self.lang)
            if taunt:
                wrapped(taunt)
        templates = load_item_templates()
        carried = [
            key for key in templates if self.inventory.get(key, 0) > 0
        ]
        noted = [
            (templates[key].get("name", key), item_flavor(key, self.lang))
            for key in carried
        ]
        noted = [(name, flavor) for name, flavor in noted if flavor]
        lines.append(lore_text("ui.carried", self.lang))
        if not noted:
            lines.append(lore_text("ui.carried_none", self.lang))
        for name, flavor in noted[:4]:
            wrapped(f"{name} — {flavor}")
        if len(noted) > 4:
            lines.append(
                lore_text("ui.more", self.lang).format(
                    count=len(noted) - 4
                )
            )
        lines.append(lore_text("intro.footer", self.lang))
        return lines

    @property
    def animation_speed_label(self) -> str:
        return f"{self.animation_speed}%"

    def cycle_animation_speed(self) -> int:
        """Cycle animation speed 100 -> 50 -> 150; free, persisted.

        Reachable from the difficulty menu (fixed **F10**) and in
        game (the remappable ``animation_speed`` action, default
        F10), or at launch with ``--animation-speed``. Only the
        renderer's animation clock scales: slides/bob/particles/
        floaters run slower or faster, while input, turns, seeds,
        and saves are identical. Reduced motion (F3) still stills
        motion outright. Cycling never spends a turn.
        """
        self.animation_speed = cycle_animation_speed(self.animation_speed)
        message = (
            f"Animation speed: {self.animation_speed_label} "
            "(F10 cycles 100/50/150)."
        )
        if self.palette_path is not None and (
            not save_animation_speed_preference(
                self.animation_speed, self.palette_path
            )
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.animation_speed

    def export_log_to_file(self) -> Path | None:
        """Export the game log as plain text; a free action.

        Reachable from the difficulty menu (fixed **F12**) and in
        game (the remappable ``export_log`` action, default F12).
        Writes numbered, symbol-spelled-out messages with a short
        run-context header to ``~/.aetherfall/log-export.txt``
        (or ``$AETHERFALL_LOG_EXPORT``), readable in any text
        editor or screen reader. Never spends a turn; a failed
        write is reported in the log instead of crashing.
        """
        context = [
            (
                f"Seed: {self.seed}. Difficulty: {self.difficulty_label}. "
                f"Class: {self.hero_class_label}."
            ),
            (
                f"Depth: {self.level}. Turn: {self.turn_count}. "
                f"Hero health: {self.player.hp} of {self.player.max_hp}."
            ),
            (
                f"Palette: {self.palette_label}. "
                f"Animation speed: {self.animation_speed_label}."
            ),
        ]
        try:
            path = export_log(
                list(self.log), self.log_export_path, context=context
            )
        except OSError as error:
            self.log.append(
                f"Could not export the log: {error.strerror or error}"
            )
            return None
        self.log.append(f"Log exported to {path}.")
        return path

    def _key_text(self, action: str, *, limit: int | None = None) -> str:
        return action_keys_text(self.keybindings, action, limit=limit)

    # -- inventory / help / inspect / records overlays (free) -----------

    def toggle_overlay(self, name: str) -> str | None:
        """Open ``name``, switch to it, or close it if already open.

        ``name`` is "inventory", "help", "inspect", or "records". A
        free action like the palette/large-text/mute toggles: it
        never spends a turn, ticks a status, or wastes a
        stunned/frozen recovery, on the difficulty menu or in game.
        Opening inspect selects the first visible enemy; pressing
        inspect again while it is open cycles instead of closing
        (see ``cycle_inspect`` and ``handle_key``).
        """
        # Opening an overlay abandons dash aiming (free either way),
        # so the hero is never secretly still aiming on close.
        self.dash_mode = False
        if self.overlay == name:
            self.overlay = None
        else:
            self.overlay = name
            if name == "inspect":
                visible = self.visible_enemies()
                self.inspected = visible[0] if visible else None
        return self.overlay

    def close_overlay(self) -> bool:
        """Close any open overlay; True if one was open. Free action."""
        was_open = self.overlay is not None
        self.overlay = None
        return was_open

    def overlay_lines(self) -> list[str]:
        """Text for the open overlay, or [] when none is open."""
        if self.overlay == "inventory":
            return self.inventory_lines()
        if self.overlay == "help":
            return self.help_lines()
        if self.overlay == "inspect":
            return self.inspect_lines()
        if self.overlay == "records":
            return self.records_lines()
        if self.overlay == "lore":
            return self.lore_lines()
        return []

    def _overlay_footer(self, action: str) -> str:
        keys = [self._key_text(action), "Esc"]
        cancel = self._key_text("cancel")
        if cancel not in keys:
            keys.append(cancel)
        return (
            f"{' or '.join(keys)} closes; other keys wait "
            "until it is closed."
        )

    @staticmethod
    def _status_detail(template: dict) -> str:
        """Short rules text for a status definition, from its fields."""
        duration = template.get("duration", 0)
        if template.get("skips_turn"):
            word = "action" if duration == 1 else "actions"
            detail = f"skips {duration} {word}"
            if template.get("breaks_on_damage"):
                detail += "; damage shatters it"
            return detail
        if template.get("healing_per_turn"):
            return (
                f"+{template['healing_per_turn']} HP/turn "
                f"for {duration} turns"
            )
        if template.get("damage_per_turn"):
            return (
                f"{template['damage_per_turn']} damage/turn "
                f"for {duration} turns"
            )
        return f"lasts {duration} turns"

    def _item_description(
        self, template: dict, status_templates: dict
    ) -> str:
        """What a carried item does, built from its data-file fields."""

        def status_name(key: str) -> str:
            return str(status_templates.get(key, {}).get("name", key))

        def status_detail(key: str) -> str:
            return self._status_detail(status_templates.get(key, {}))

        kind = template.get("kind", "")
        if kind == "potion":
            effects = []
            if template.get("heal", 0) >= 999:
                effects.append("heal to full")
            elif template.get("heal", 0) > 0:
                effects.append(f"heal {template['heal']} HP")
            if template.get("cures_status"):
                effects.append(
                    f"cure {status_name(template['cures_status']).lower()}"
                )
            if template.get("grants_status"):
                granted = template["grants_status"]
                effects.append(
                    f"gain {status_name(granted)} ({status_detail(granted)})"
                )
            action = (
                "regen"
                if template.get("grants_status") == "regeneration"
                else "heal"
            )
            return f"{self._key_text(action)} drink: {', '.join(effects)}."
        if kind == "weapon":
            text = (
                f"{self._key_text('shoot')} shoot / "
                f"{self._key_text('target')} target: "
                f"{template.get('damage', 0)} damage, "
                f"range {template.get('range', 0)}"
            )
            if template.get("status_on_hit"):
                text += (
                    f", inflicts "
                    f"{status_name(template['status_on_hit']).lower()}"
                )
            return text + "; uses arrows."
        if kind == "ammo":
            return "bow ammunition; each shot uses 1."
        if kind == "bomb":
            status_key = template.get("status_on_hit", "")
            action = "frost" if status_key == "frozen" else "stun"
            return (
                f"{self._key_text(action)} throw / "
                f"{self._key_text('target')} target: "
                f"range {template.get('range', 0)}, inflicts "
                f"{status_name(status_key)} ({status_detail(status_key)})."
            )
        if kind == "armor":
            return (
                f"+{template.get('defense_bonus', 0)} defense when "
                "equipped (walk over better armor to equip)."
            )
        if kind == "melee_weapon":
            return (
                f"+{template.get('attack_bonus', 0)} melee attack when "
                "equipped (walk over a better weapon to equip)."
            )
        if kind == "scroll" and template.get("effect") == "blink":
            return (
                f"{self._key_text('blink')} read: teleport to a random "
                "visible safe tile (costs a turn)."
            )
        if kind == "smoke":
            return (
                f"{self._key_text('smoke')} use: clear enemy aim; "
                "ranged enemies cannot aim for "
                f"{template.get('smoke_turns', 3)} turns (costs a turn)."
            )
        if kind == "key":
            return "walk into a locked door to unlock it (key is spent)."
        return "carried item."

    def inventory_lines(self) -> list[str]:
        """Inventory overlay text: carried items, equipment, statuses.

        Kept as data (like ``hud_lines``) so tests can assert the
        wording headlessly. Item effects are built from
        ``data/items.json`` / ``data/status_effects.json`` fields and
        the active keybindings, so data or remap changes show here
        without code changes. Zero counts are not carried and are
        omitted; unknown keys (e.g. from a hand-edited save) still
        list instead of crashing.
        """
        templates = load_item_templates()
        status_templates = load_status_templates()
        lines = ["Inventory — inspecting is free (no turn spent)"]
        carried = [
            key for key in templates if self.inventory.get(key, 0) > 0
        ]
        carried += sorted(
            key
            for key, count in self.inventory.items()
            if count > 0 and key not in templates
        )
        if not carried:
            lines.append("You carry nothing.")
        for key in carried:
            template = templates.get(key, {"name": key})
            lines.append(
                f"{template.get('name', key)} x{self.inventory[key]} — "
                f"{self._item_description(template, status_templates)}"
            )
        # Abilities ride on the class line (flavored names, keys,
        # cooldown pips): the full-inventory overlay is already at
        # the large-text panel height, so no new line can be added.
        lines.append(
            f"Class: {self.hero_class_label} — "
            f"{self.class_settings.trait_text}. {self.ability_text()}."
        )
        lines.append(
            f"Equipped: {self.armor_text()}; {self.weapon_text()} "
            "(melee only)."
        )
        entries = [
            status_label(status.name, status.turns_remaining)
            for status in self.player.statuses
        ]
        if self.player.stun_immunity > 0:
            entries.append(
                f"Steadied ({self.player.stun_immunity} "
                f"{'turn' if self.player.stun_immunity == 1 else 'turns'} "
                f"{pip_text(self.player.stun_immunity)}; "
                "stun/freeze will not take hold)"
            )
        if self.smoke_turns > 0:
            entries.append(
                f"Smoke ({self.smoke_turns} "
                f"{'turn' if self.smoke_turns == 1 else 'turns'} "
                f"{pip_text(self.smoke_turns)}; "
                "ranged aim suppressed)"
            )
        if not entries:
            lines.append("Active statuses: none.")
        else:
            for index in range(0, len(entries), 2):
                prefix = "Active statuses: " if index == 0 else "  "
                lines.append(prefix + "; ".join(entries[index:index + 2]))
        lines.append(self._overlay_footer("inventory"))
        return lines

    def help_lines(self) -> list[str]:
        """Help overlay text: active controls plus the core rules.

        Key labels come from the active bindings, so remaps are what
        the overlay advertises; the fixed difficulty-menu keys are
        named too, since they take precedence at run start.
        """
        shrine = load_shrine_settings()
        shrine_percent = round(shrine.heal_fraction * 100)
        ward = load_shrine_settings("ward_shrine")
        return [
            "Help — controls and rules (free to read)",
            (
                f"Move {move_keys_text(self.keybindings)}: bump an enemy "
                f"to attack. Wait: {self._key_text('wait')}. "
                f"{self._key_text('dash')} {self.ability_name('dash')} "
                f"dashes 2 ({ability_settings('dash').cooldown} cd)."
            ),
            (
                f"Target {self._key_text('target')}; shoot "
                f"{self._key_text('shoot')}; stun bomb "
                f"{self._key_text('stun')}; frost bomb "
                f"{self._key_text('frost')}; smoke bomb "
                f"{self._key_text('smoke')}."
            ),
            (
                f"Heal {self._key_text('heal')}; regeneration "
                f"{self._key_text('regen')}; blink scroll "
                f"{self._key_text('blink')}; descend "
                f"{self._key_text('descend', limit=1)}. "
                f"{self._key_text('whirlwind')} "
                f"{self.ability_name('whirlwind')} hits adjacent foes "
                f"({ability_settings('whirlwind').cooldown} cd)."
            ),
            (
                f"Inventory {self._key_text('inventory')}; help "
                f"{self._key_text('help')}; palette "
                f"{self._key_text('palette')}; large text "
                f"{self._key_text('large_text')}. "
                f"Sound {self._key_text('mute')}; light "
                f"{self._key_text('lighting')}; motion "
                f"{self._key_text('reduced_motion')}; fx "
                f"{self._key_text('effects_intensity')} "
                f"({self.effects_intensity_label}); bright "
                f"{self._key_text('brightness')}."
            ),
            (
                f"Inspect {self._key_text('inspect')} (cycles visible "
                f"enemies); past runs {self._key_text('records')}. "
                f"Cancel {self._key_text('cancel')}; save "
                f"{self._key_text('save')}; load "
                f"{self._key_text('load')}; restart "
                f"{self._key_text('restart')}."
            ),
            (
                "Menu keys are fixed: 1/2/3 difficulty, S seed, "
                "D daily, 0 tutorial, C palette, T text, M sound, "
                "4/5/6 class,"
            ),
            (
                "I inv, L inspect, F1 help, F2 lighting, "
                "F3 motion, F4 fx, F6 bright, F7 lore, "
                "anim F10, F11 fullscreen, log F12."
            ),
            (
                "Goal: find the stairs (>) and descend deep. "
                f"Biome: {self.biome.name} (shifts every 2 depths)."
            ),
            (
                "Every 5th level a boss's ward seals the stairs; "
                "other floors may roll darkness/rich/haunted/quiet."
            ),
            (
                "Doors guard loot: brass key opens; vaults/pillars "
                "free; rugs/banners/decor harmless."
            ),
            (
                "Traps hide until you step beside one; dart: "
                "step up/down! Bells alert; runes teleport."
            ),
            (
                f"Shrines ({shrine.glyph}) heal {shrine_percent}% max HP "
                "once: step on one while hurt."
            ),
            "At full HP it stays ready; spent shrines are ordinary floor.",
            (
                f"Ward shrines ({ward.glyph}) clear poison/stun/frozen "
                f"and steady you {ward.ward_turns} turns, once."
            ),
            "With nothing to clear while steadied, a ward stays ready.",
            (
                "Poison ticks each turn; regeneration heals first. "
                "Health potions cure poison."
            ),
            (
                "Stun/frozen skip actions; any damage shatters frozen. "
                "Recovering steadies you"
            ),
            "against the next stun or freeze, so neither can lock you out.",
            (
                "Ranged enemies aim for a turn first — break sight, "
                f"close in, shoot, dash, or smoke "
                f"({self._key_text('smoke')}) to clear aim."
            ),
            (
                "Star-marked elites (level 3+) are tougher and always "
                "drop a health potion."
            ),
            (
                "Free: targeting/cancel, palette, text, mute, light, "
                "motion, fx, "
                f"anim {self._key_text('animation_speed')}, "
                f"log {self._key_text('export_log')}, F11, overlays."
            ),
            self._overlay_footer("help"),
        ]

    def visible_enemies(self) -> list[Fighter]:
        """Living enemies in the field of view, in inspect order.

        Aiming enemies first (they are about to fire), then nearest,
        then position/name/key, so the order is deterministic and
        never depends on spawn order. Enemies outside the field of
        view — explored or not — are never included, so inspection
        cannot reveal anything the hero cannot already see.
        """
        return sorted(
            (
                enemy
                for enemy in self.enemies
                if enemy.is_alive and enemy.position in self.visible
            ),
            key=lambda enemy: (
                not enemy.aiming,
                distance(self.player.position, enemy.position),
                enemy.position,
                enemy.name,
                enemy.key,
            ),
        )

    def cycle_inspect(self) -> Fighter | None:
        """Show the next visible enemy in the inspect overlay.

        Free action; wraps around. With no enemy in sight the
        overlay stays open saying so. If the shown enemy died or
        left the field of view, cycling restarts from the first
        currently visible enemy.
        """
        visible = self.visible_enemies()
        if not visible:
            self.inspected = None
            return None
        if self.inspected in visible:
            index = visible.index(self.inspected)
            self.inspected = visible[(index + 1) % len(visible)]
        else:
            self.inspected = visible[0]
        return self.inspected

    def inspect_lines(self) -> list[str]:
        """Inspect overlay text for one visible enemy (free to read).

        Kept as data like ``inventory_lines``. Stats are the enemy's
        live values (difficulty/elite scaling included); tier and
        the status-on-hit profile come from ``data/enemies.json`` /
        ``data/status_effects.json`` where available. Only a
        currently visible living enemy is ever named.
        """
        visible = self.visible_enemies()
        footer = (
            f"{self._key_text('inspect')} cycles visible enemies; "
            "Esc closes; inspecting is free."
        )
        if not visible:
            return [
                "Inspect — no enemy in sight",
                "Only enemies you can see can be inspected.",
                footer,
            ]
        enemy = self.inspected if self.inspected in visible else visible[0]
        template = load_enemy_templates().get(enemy.key, {})
        status_templates = load_status_templates()
        position = visible.index(enemy) + 1
        title = f"Inspect — {enemy.name} ({position} of {len(visible)} visible)"
        if enemy.is_boss:
            title += " — BOSS"
        elif enemy.is_elite:
            title += " — ELITE"
        lines = [title]
        tier = template.get("tier")
        tier_text = f"Tier {tier}. " if isinstance(tier, int) else ""
        tiles = distance(self.player.position, enemy.position)
        lines.append(
            f"{tier_text}HP {enemy.hp}/{enemy.max_hp}. "
            f"Attack {enemy.effective_attack}. "
            f"Defense {enemy.effective_defense}. "
            f"Speed {enemy.speed}. {tiles:.1f} tiles away."
        )
        if enemy.ranged_range:
            lines.append(
                f"Ranged: range {enemy.ranged_range}, attack "
                f"{enemy.effective_ranged_attack}; aims a turn first, "
                "then fires."
            )
        else:
            lines.append("Melee only; no ranged attack.")
        inflicts = enemy.inflicts_status
        if inflicts is not None:
            detail = self._status_detail(
                status_templates.get(inflicts.key, {})
            )
            lines.append(
                f"Hits inflict {inflicts.name} ({detail})."
            )
        else:
            lines.append("Hits inflict no status.")
        if enemy.is_boss:
            lines.append(
                "Boss: its ward seals the stairs until it falls."
            )
        if enemy.is_elite:
            drop = load_item_templates().get(enemy.elite_drop, {})
            drop_name = drop.get("name", "a health potion")
            lines.append(
                f"Elite: tougher than its kind; drops a {drop_name}."
            )
            if enemy.elite_affix:
                affix = next(
                    (
                        entry
                        for entry in load_affix_settings()
                        if entry.key == enemy.elite_affix
                    ),
                    None,
                )
                affix_name = affix.name if affix else enemy.elite_affix
                description = affix.description if affix else ""
                lines.append(
                    f"Affix: {affix_name} "
                    f"({enemy.affix_marker} badge on its ring). "
                    f"{description}".rstrip()
                )
        # Intent is always stated (aiming / suppressed / will aim /
        # melee / loses its action), so the overlay answers "what
        # happens next" in text, never by marker color alone.
        skip = next(
            (s for s in enemy.statuses if s.skips_turn), None
        )
        lines.append(
            intent_label(
                aiming=enemy.aiming,
                ranged_range=enemy.ranged_range,
                smoke_turns=(
                    self.smoke_turns
                    if aim_suppressed(self.smoke_turns)
                    else 0
                ),
                skip_turns=skip.turns_remaining if skip else 0,
                skip_name=skip.name if skip else "",
            )
        )
        entries = [
            status_label(status.name, status.turns_remaining)
            for status in enemy.statuses
        ]
        if enemy.stun_immunity > 0:
            entries.append(
                "Steadied (next stun/freeze will not take hold) "
                f"{pip_text(enemy.stun_immunity)}"
            )
        if not entries:
            lines.append("Active statuses: none.")
        else:
            for index in range(0, len(entries), 2):
                prefix = "Active statuses: " if index == 0 else "  "
                lines.append(prefix + "; ".join(entries[index:index + 2]))
        lines.append(footer)
        return lines

    def records_lines(self) -> list[str]:
        """Records overlay text: best runs plus recent past runs.

        Kept as data like ``inventory_lines``; reading it is a free
        action. Shows at most the ten newest history entries (the
        file keeps twenty) so the panel fits in large-text mode.
        """
        lines = ["Records — best runs and recent history (free to read)"]
        for key in DIFFICULTY_ORDER:
            label = DIFFICULTIES[key].label
            lines.append(f"{label}: {best_text(self.records, key)}")
        lines.append(f"Class bests on {self.difficulty_label}:")
        for hero_class in HERO_CLASS_ORDER:
            label = HERO_CLASSES[hero_class].label
            lines.append(
                f"  {label}: "
                f"{class_best_text(self.records, self.class_records, self.difficulty, hero_class)}"
            )
        if not self.history:
            lines.append("No finished runs yet. Your history starts")
            lines.append("with your first fall; good luck down there.")
        else:
            shown = self.history[:10]
            lines.append(
                f"Recent runs (newest first, {len(shown)} of "
                f"{len(self.history)} kept):"
            )
            for run in shown:
                label = DIFFICULTIES[run.difficulty].label
                lines.append(
                    run.describe(
                        label, HERO_CLASSES[run.hero_class].label
                    )
                )
        lines.append(self._overlay_footer("records"))
        return lines

    def _opening_log(self) -> list[str]:
        lines = [
            (
                f"You descend into Aetherfall — the {self.biome.name}. "
                f"{self.biome.tagline} "
                f"Difficulty: {self.difficulty_label}. "
                f"Class: {self.hero_class_label} "
                f"({self.class_settings.trait_text}). {self.seed_label}."
            ),
        ]
        if self.daily:
            lines.append(
                "Daily run: today's date is the seed (YYYYMMDD), "
                "so everyone gets this dungeon today."
            )
        if self.seed_message:
            lines.append(self.seed_message)
        lines.extend(
            [
                (
                    f"Move with {move_keys_text(self.keybindings)}. "
                    f"{self._key_text('shoot')} shoots; {self._key_text('target')} "
                    f"targets; {self._key_text('stun')} stuns; "
                    f"{self._key_text('heal')} heals; {self._key_text('regen')} "
                    f"regenerates; {self._key_text('blink')} reads a blink scroll; "
                    f"{self._key_text('frost')} throws a frost bomb."
                ),
                (
                    f"Abilities: {self._key_text('dash')} "
                    f"{self.ability_name('dash')} (then a direction), "
                    f"{self._key_text('whirlwind')} "
                    f"{self.ability_name('whirlwind')} — both cool down "
                    f"after use; help ({self._key_text('help')}) explains."
                ),
                "Walk over armor and weapons to equip them if they beat yours. Cultists stun!",
                (
                    "Archers aim for a turn before firing — break their "
                    f"line of sight, or use a smoke bomb "
                    f"({self._key_text('smoke')}, from level 2) to "
                    "clear their aim!"
                ),
                (
                    "Watch for hidden traps: step next to one to spot it, "
                    "then walk around it — stepping on it springs it."
                ),
                (
                    "From level 3, star-marked Elite enemies are tougher "
                    "and always drop a health potion."
                ),
                (
                    f"Palette: {self.palette_label}. Press "
                    f"{self._key_text('palette')} to switch palettes "
                    "(colorblind-friendly included); "
                    f"{self._key_text('large_text')} toggles large text; "
                    f"sound is {self.sound_label} "
                    f"({self._key_text('mute')} toggles); "
                    f"fullscreen is {self.fullscreen_label} "
                    "(F11 toggles); torch lighting "
                    f"{self.lighting_label} ({self._key_text('lighting')}); "
                    f"motion {self.motion_label} "
                    f"({self._key_text('reduced_motion')}); effects "
                    f"intensity {self.effects_intensity_label} "
                    f"({self._key_text('effects_intensity')}); "
                    f"brightness {self.brightness_label} "
                    f"({self._key_text('brightness')}); animation "
                    f"speed {self.animation_speed_label} "
                    f"({self._key_text('animation_speed')}); "
                    f"{self._key_text('export_log')} exports this "
                    "log as plain text."
                ),
                (
                    f"Press {self._key_text('inventory')} to inspect "
                    f"your inventory and {self._key_text('help')} for "
                    "help; both are free. Frost wraiths freeze with "
                    "telegraphed shots — break their line of sight!"
                ),
                (
                    f"{self._key_text('inspect')} inspects visible "
                    f"enemies (press again to cycle); "
                    f"{self._key_text('records')} shows best and "
                    "recent runs. Both are free."
                ),
                (
                    "From level 2, a locked door guards loot: find the "
                    "brass key on the floor and walk into the door to "
                    "unlock it. Frost bombs freeze enemies, but any "
                    "damage shatters the ice."
                ),
                (
                    "From level 2, some floors hold a Healing Shrine "
                    "(&): step onto it while hurt to restore "
                    f"{round(load_shrine_settings().heal_fraction * 100)}% "
                    "of max HP once. At full HP it stays ready."
                ),
                (
                    "Some floors also hold a Ward Shrine (§): step onto "
                    "it to clear poison/stun/frozen and steady yourself "
                    "against stun/freeze once. Venom vipers poison "
                    "with their bite — cure it or ward it off!"
                ),
            ]
        )
        return lines

    def choose_difficulty(self, difficulty: str) -> bool:
        """Pick the run difficulty from the start menu and (re)start floor 1.

        Only valid while the menu is open, so difficulty can never be
        changed mid-run to dodge a hard floor. The seed is kept, so the
        same dungeon layout is replayed under the chosen scaling.
        """
        if not self.choosing_difficulty or difficulty not in DIFFICULTIES:
            return False
        self.difficulty = difficulty
        self.menu_difficulty = difficulty
        self.tutorial_active = False
        self.tutorial_step = TUTORIAL_DONE
        self.choosing_difficulty = False
        self.entering_seed = False
        self.seed_entry = ""
        self.overlay = None
        self.inspected = None
        self._new_record_note = ""
        self.level = 1
        self.turn_count = 0
        self.enemies_defeated = 0
        self._counted_kills = set()
        self.player = self._starting_hero()
        self.inventory = self.class_settings.starting_inventory
        self.smoke_turns = 0
        self.ability_ready_turn = {}
        self.dash_mode = False
        self._dash_i_frames = False
        self.log = self._opening_log()
        self._death_announced = False
        self._low_hp_warned = False
        self._generate_level()
        return True

    def enter_seed(self, text: str) -> str:
        """Apply a seed typed on the run-start menu; returns a message.

        Only valid while the menu is open. A valid seed regenerates
        floor 1 from it (same seed + difficulty = same layout and
        spawns); an invalid seed is rejected with a readable message
        and a random seed is used instead. Either way the menu stays
        open so the player still picks a difficulty.
        """
        if not self.choosing_difficulty:
            return "Seeds can only be entered at run start."
        # A hand-entered (or rejection-rolled random) seed is not
        # the daily seed, even if the digits happen to match.
        self.daily = False
        self.seed, self.seed_message = resolve_seed(text)
        self.entering_seed = False
        self.seed_entry = ""
        self.level = 1
        self._generate_level()
        if self.seed_message:
            return self.seed_message
        return f"Seed set to {self.seed}."

    def start_daily(self, on: date | None = None) -> str:
        """Set the run seed to today's daily seed; returns a message.

        Only valid while the menu is open (press **D** there, or
        launch with ``--daily``). The floor regenerates from the
        daily seed and the menu stays open so the player still
        picks a difficulty; the run then names itself a daily run
        in the menu, HUD, and log. ``on`` is injectable for tests.
        """
        if not self.choosing_difficulty:
            return "Daily runs start from the run-start menu."
        self.seed = daily_seed(on)
        self.daily = True
        self.seed_message = None
        self.entering_seed = False
        self.seed_entry = ""
        self.level = 1
        self._generate_level()
        return f"Daily seed: {self.seed}."

    def _menu_build(
        self,
    ) -> tuple[list[str], tuple[int, ...], tuple[int, ...], int | None]:
        """Run-start menu text plus its row structure.

        The menu reads top-to-bottom as three steps: STEP 1 pick a
        hero class, STEP 2 pick a difficulty, STEP 3 press Enter.
        A short HOW TO PLAY block sits between the steps and the
        secondary settings, which are grouped under MORE OPTIONS.
        Returns ``(lines, option_rows, header_rows, selected_row)``
        so ``draw`` only has to blit: option rows are the six
        selectable class/difficulty lines (drawn as panels), header
        rows are the step/section headings (drawn bold), and the
        selected row is the one the arrow-key cursor rests on (the
        seed-entry line while typing a seed). Keys 4/5/6 still pick
        the class and 1/2/3 still start at once; both selections
        carry a ``[selected]`` marker in text, never color alone.
        """
        lines: list[str] = []
        options: list[int] = []
        headers: list[int] = []

        def add(text: str, *, header: bool = False, option: bool = False) -> None:
            if header:
                headers.append(len(lines))
            if option:
                options.append(len(lines))
            lines.append(text)

        add("STEP 1 — CHOOSE YOUR HERO", header=True)
        if self.seed_message:
            add(self.seed_message)
        class_rows: dict[str, int] = {}
        for index, hero_class in enumerate(HERO_CLASS_ORDER):
            settings = HERO_CLASSES[hero_class]
            marker = (
                " [selected]" if hero_class == self.hero_class else ""
            )
            defense = settings.defense + settings.armor_bonus
            class_rows[hero_class] = len(lines)
            add(
                f"{index + 4}. {settings.label}{marker} — "
                f"{settings.description} "
                f"{settings.max_hp} HP, atk {settings.attack}, "
                f"def {defense}; {settings.trait_text}.",
                option=True,
            )
        add("STEP 2 — CHOOSE DIFFICULTY", header=True)
        difficulty_rows: dict[str, int] = {}
        for index, key in enumerate(DIFFICULTY_ORDER):
            settings = DIFFICULTIES[key]
            marker = " [selected]" if key == self.menu_difficulty else ""
            recommended = (
                " (recommended)" if key == DEFAULT_DIFFICULTY else ""
            )
            difficulty_rows[key] = len(lines)
            add(
                f"{index + 1}. {settings.label}{marker}{recommended} — "
                f"{settings.description} ({best_text(self.records, key)})",
                option=True,
            )
        add(
            "HOW TO PLAY — Find the stairs, go as deep as you can.",
            header=True,
        )
        add("Move with arrows or WASD — walk into an enemy to attack it.")
        add("A boss guards the stairs every 5 floors — heal up first.")
        add("STEP 3 — PRESS ENTER TO START", header=True)
        add("MORE OPTIONS — S seed, D daily seed", header=True)
        add(self.seed_label)
        add(
            f"Palette: {self.palette_label} (C toggles)  "
            "Large text: "
            + ("on" if self.large_text else "off")
            + " (T toggles)"
        )
        add(
            f"Sound: {self.sound_label} (M toggles)  "
            f"Fullscreen: {self.fullscreen_label} (F11 toggles)"
        )
        add(
            f"Torch lighting: {self.lighting_label} (F2 toggles)  "
            f"Motion: {self.motion_label} (F3 toggles)"
        )
        add(
            f"Effects: {self.effects_intensity_label} (F4)  "
            f"Brightness: {self.brightness_label} (F6)  "
            f"Animation: {self.animation_speed_label} "
            "(F10; F12 log)"
        )
        add(
            "I inventory. L inspect. P past runs. F1 help. "
            "F7 lore. 0 tutorial."
        )
        if self.entering_seed:
            add(
                f"Enter seed: {self.seed_entry}_ "
                "(digits, Enter confirms, Esc cancels)"
            )
            selected: int | None = len(lines) - 1
        else:
            add(
                "Arrows move the highlight, Enter starts. "
                "Shortcuts: 4/5/6 class, 1/2/3 difficulty."
            )
            if self.menu_cursor < len(HERO_CLASS_ORDER):
                selected = class_rows[self.hero_class]
            else:
                selected = difficulty_rows[self.menu_difficulty]
        return lines, tuple(options), tuple(headers), selected

    def difficulty_menu_lines(self) -> list[str]:
        """Run-start menu text (see ``_menu_build`` for the layout)."""
        return self._menu_build()[0]

    # -- save / load -----------------------------------------------------

    def to_save_data(self) -> dict:
        """Serialize the whole run (see core/savegame.py for the format)."""
        return {
            "format": SAVE_FORMAT,
            "version": SAVE_VERSION,
            "game_version": __version__,
            "seed": self.seed,
            "daily": self.daily,
            "tutorial_active": self.tutorial_active,
            "tutorial_step": self.tutorial_step,
            "smoke_turns": self.smoke_turns,
            "ability_ready_turn": dict(self.ability_ready_turn),
            "difficulty": self.difficulty,
            "hero_class": self.hero_class,
            "floor_event": (
                self.floor_event.key if self.floor_event else None
            ),
            "level": self.level,
            "turn_count": self.turn_count,
            "enemies_defeated": self.enemies_defeated,
            "grid": grid_to_rows(self.grid),
            "rooms": [
                {
                    "x": room.x,
                    "y": room.y,
                    "width": room.width,
                    "height": room.height,
                }
                for room in self.rooms
            ],
            "stairs": list(self.stairs),
            "player": fighter_to_dict(self.player),
            "enemies": [fighter_to_dict(enemy) for enemy in self.enemies],
            "items": [item_to_dict(item) for item in self.items],
            "traps": [trap_to_dict(trap) for trap in self.traps],
            "doors": [door_to_dict(door) for door in self.doors],
            "shrines": [shrine_to_dict(shrine) for shrine in self.shrines],
            # Filtered against the grid so a hand-edited floor can
            # never produce a save its own loader rejects.
            "pillars": sorted(
                list(p) for p in self.pillars
                if 0 <= p[1] < len(self.grid)
                and 0 <= p[0] < len(self.grid[p[1]])
                and self.grid[p[1]][p[0]] == WALL
            ),
            "decor": sorted(
                [x, y, kind]
                for (x, y), kind in self.decor.items()
                if 0 <= y < len(self.grid)
                and 0 <= x < len(self.grid[y])
                and self.grid[y][x] == FLOOR
            ),
            "vault_tiles": sorted(
                list(p)
                for p in self.vault_tiles
                if 0 <= p[1] < len(self.grid)
                and 0 <= p[0] < len(self.grid[p[1]])
                and self.grid[p[1]][p[0]] == FLOOR
            ),
            "inventory": dict(self.inventory),
            "explored": sorted(list(position) for position in self.explored),
            "log": list(self.log[-50:]),
            "floor_cleared_announced": self._floor_cleared_announced,
            "death_announced": self._death_announced,
            "boss_reward_claimed": self._boss_reward_claimed,
            "new_record_note": self._new_record_note,
            # Hero progression (core/leveling.py), additive: legacy
            # saves without these fields load as level 1 / 0 XP and
            # no chest. Growth already lives in the fighter fields.
            "hero_level": self.hero_level,
            "hero_xp": self.hero_xp,
            "boss_chest": (
                {
                    "position": list(self.boss_chest["position"]),
                    "gear_key": self.boss_chest["gear_key"],
                    "consumables": list(self.boss_chest["consumables"]),
                    "arrows": self.boss_chest["arrows"],
                    "opened": bool(self.boss_chest["opened"]),
                }
                if self.boss_chest is not None
                else None
            ),
        }

    @classmethod
    def from_save_data(cls, data: object) -> Game:
        """Rebuild a run from save data, validating every field.

        Raises SaveError with a readable reason for corrupt, incomplete,
        or wrong-version saves; the current game is never half-replaced
        because the caller only swaps games after this returns.
        """
        if not isinstance(data, dict):
            raise SaveError("Save file does not contain a saved game.")
        if data.get("format") != SAVE_FORMAT:
            raise SaveError("Save file is not an Aetherfall save.")
        version = data.get("version")
        if (
            not isinstance(version, int)
            or isinstance(version, bool)
            or version != SAVE_VERSION
        ):
            raise SaveError(
                f"Save version {data.get('version')!r} is not supported "
                f"(expected {SAVE_VERSION})."
            )
        game = cls.__new__(cls)
        game.seed = data.get("seed")
        if not isinstance(game.seed, int) or isinstance(game.seed, bool):
            raise SaveError("Save field 'seed' must be an integer.")
        # Daily is an additive field: older saves load as non-daily.
        daily = data.get("daily", False)
        if not isinstance(daily, bool):
            raise SaveError("Save field 'daily' must be true or false.")
        game.daily = daily
        # Tutorial is additive: older saves load as a real run.
        tutorial_active = data.get("tutorial_active", False)
        if not isinstance(tutorial_active, bool):
            raise SaveError(
                "Save field 'tutorial_active' must be true or false."
            )
        tutorial_step = data.get("tutorial_step", TUTORIAL_STEPS[0])
        if tutorial_step not in ALL_TUTORIAL_STEPS:
            raise SaveError(
                "Save field 'tutorial_step' is unknown: "
                f"{tutorial_step!r}."
            )
        if tutorial_active and tutorial_step == TUTORIAL_DONE:
            raise SaveError(
                "Save has an active tutorial with no lesson left."
            )
        game.tutorial_active = tutorial_active
        game.tutorial_step = normalize_tutorial_step(tutorial_step)
        # Smoke is an additive field: older saves load with none.
        smoke_turns = data.get("smoke_turns", 0)
        if (
            not isinstance(smoke_turns, int)
            or isinstance(smoke_turns, bool)
            or smoke_turns < 0
        ):
            raise SaveError(
                "Save field 'smoke_turns' must be a non-negative integer."
            )
        game.smoke_turns = smoke_turns
        # Ability cooldowns are additive: older saves load with both
        # abilities ready. Dash aiming/i-frames are transient.
        try:
            game.ability_ready_turn = validate_ready_turns(
                data.get("ability_ready_turn")
            )
        except (TypeError, ValueError) as error:
            raise SaveError(str(error)) from error
        game.dash_mode = False
        game._dash_i_frames = False
        game.level = data.get("level")
        if (
            not isinstance(game.level, int)
            or isinstance(game.level, bool)
            or game.level < 1
        ):
            raise SaveError("Save field 'level' must be a positive integer.")
        difficulty = data.get("difficulty", DEFAULT_DIFFICULTY)
        if not isinstance(difficulty, str) or difficulty not in DIFFICULTIES:
            raise SaveError(
                "Save field 'difficulty' must be one of: "
                + ", ".join(DIFFICULTY_ORDER)
                + "."
            )
        game.difficulty = difficulty
        # Hero class is additive: older saves load as the Wanderer
        # profile they were played by.
        hero_class = data.get("hero_class", DEFAULT_HERO_CLASS)
        if not isinstance(hero_class, str) or hero_class not in HERO_CLASSES:
            raise SaveError(
                "Save field 'hero_class' must be one of: "
                + ", ".join(HERO_CLASS_ORDER)
                + "."
            )
        game.hero_class = hero_class
        # Floor event is additive: older saves load with no event;
        # an unknown key is a corrupt save, not a silent no-event.
        floor_event_key = data.get("floor_event")
        game.floor_event = event_for_key(floor_event_key)
        if floor_event_key is not None and game.floor_event is None:
            raise SaveError(
                f"Save field 'floor_event' is unknown: "
                f"{floor_event_key!r}."
            )
        game.keybindings = dict(DEFAULT_KEYBINDINGS)
        game.choosing_difficulty = False
        game.entering_seed = False
        game.seed_entry = ""
        game.overlay = None
        game.inspected = None
        game.seed_message = None
        # Records/history are front-end state; handle_key reattaches
        # the files after a load, like keybindings and sounds.
        game.records_path = None
        game.records = {}
        game.class_records = {}
        game.history_path = None
        game.history = []
        # Palette is a front-end preference, not run state;
        # handle_key reattaches the current palette after a load.
        game.palette = PALETTE_DEFAULT
        game.palette_path = None
        game.large_text = False
        game.muted = False
        game.fullscreen = False
        game.lighting = True
        game.reduced_motion = False
        game.effects_intensity = 100
        game.brightness = DEFAULT_BRIGHTNESS
        # Lore/language are preferences, never saved; the
        # front end reattaches the player's choices on load.
        game.lore = True
        game.lang = "en"
        game.animation_speed = DEFAULT_ANIMATION_SPEED
        game.animation_clock = AnimationSpeedClock()
        game.log_export_path = None
        game.visual_effects = VisualEffects()
        game.boss_bar = BossBarTracker()
        game.floor_transition = None
        game._floor_snapshot = None
        game.hit_stop = HitStopClock()
        new_record_note = data.get("new_record_note", "")
        if not isinstance(new_record_note, str):
            raise SaveError("Save field 'new_record_note' must be text.")
        game._new_record_note = new_record_note
        game.turn_count = data.get("turn_count", 0)
        if (
            not isinstance(game.turn_count, int)
            or isinstance(game.turn_count, bool)
            or game.turn_count < 0
        ):
            raise SaveError("Save field 'turn_count' must be a non-negative integer.")
        game.enemies_defeated = data.get("enemies_defeated", 0)
        if (
            not isinstance(game.enemies_defeated, int)
            or isinstance(game.enemies_defeated, bool)
            or game.enemies_defeated < 0
        ):
            raise SaveError(
                "Save field 'enemies_defeated' must be a non-negative integer."
            )
        game.grid = grid_from_rows(data.get("grid"))
        game.rooms = rooms_from_data(data.get("rooms"), game.grid)
        stairs = data.get("stairs")
        if not (
            isinstance(stairs, list)
            and len(stairs) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) for v in stairs)
        ):
            raise SaveError("Save field 'stairs' must be an [x, y] pair.")
        game.stairs = (stairs[0], stairs[1])
        require_floor(game.grid, game.stairs, "stairs")
        game.player = fighter_from_dict(data.get("player"), "player")
        require_floor(game.grid, game.player.position, "player.position")
        enemies_data = data.get("enemies")
        if not isinstance(enemies_data, list) or len(enemies_data) > 65536:
            raise SaveError("Save field 'enemies' must be a list of reasonable size.")
        game.enemies = [
            fighter_from_dict(entry, f"enemies[{index}]")
            for index, entry in enumerate(enemies_data)
        ]
        occupied = {game.player.position}
        for index, enemy in enumerate(game.enemies):
            require_floor(game.grid, enemy.position, f"enemies[{index}].position")
            if enemy.is_alive:
                if enemy.position in occupied:
                    raise SaveError("Save has two living combatants on one tile.")
                occupied.add(enemy.position)
        # Dead enemies in the save were already counted before saving;
        # never count them again after load.
        game._counted_kills = {
            id(enemy) for enemy in game.enemies if not enemy.is_alive
        }
        items_data = data.get("items")
        if not isinstance(items_data, list) or len(items_data) > 65536:
            raise SaveError("Save field 'items' must be a list of reasonable size.")
        game.items = [
            item_from_dict(entry, f"items[{index}]")
            for index, entry in enumerate(items_data)
        ]
        for index, item in enumerate(game.items):
            require_floor(game.grid, item.position, f"items[{index}].position")
        # Traps are an additive field: older saves load with none.
        traps_data = data.get("traps", [])
        if not isinstance(traps_data, list) or len(traps_data) > 65536:
            raise SaveError("Save field 'traps' must be a list of reasonable size.")
        game.traps = [
            trap_from_dict(entry, f"traps[{index}]")
            for index, entry in enumerate(traps_data)
        ]
        trap_positions = set()
        for index, trap in enumerate(game.traps):
            require_floor(game.grid, trap.position, f"traps[{index}].position")
            if trap.position == game.stairs:
                raise SaveError("Save has a trap on the stairs.")
            if trap.position in trap_positions:
                raise SaveError("Save has two traps on one tile.")
            trap_positions.add(trap.position)
        # Doors are an additive field: older saves load with none. A
        # locked door's tile is wall in the grid, an opened one's is
        # floor; anything else is an impossible state.
        doors_data = data.get("doors", [])
        if not isinstance(doors_data, list) or len(doors_data) > 65536:
            raise SaveError("Save field 'doors' must be a list of reasonable size.")
        game.doors = [
            door_from_dict(entry, f"doors[{index}]")
            for index, entry in enumerate(doors_data)
        ]
        door_positions = set()
        for index, door in enumerate(game.doors):
            require_in_bounds(game.grid, door.position, f"doors[{index}].position")
            require_floor(game.grid, door.alcove, f"doors[{index}].alcove")
            expected = WALL if door.locked else FLOOR
            if game.grid[door.position[1]][door.position[0]] != expected:
                raise SaveError(
                    f"Save field 'doors[{index}]' disagrees with the grid."
                )
            if door.position in door_positions or door.position == game.stairs:
                raise SaveError("Save has a door on an impossible tile.")
            door_positions.add(door.position)
        # Shrines are an additive field: older saves load with none.
        # A shrine can share its tile with the hero, an enemy, or a
        # dropped item (all reachable in play), but never with the
        # stairs, a trap, a door/alcove, or another shrine — placement
        # guarantees those exclusions, so overlap means a corrupt save.
        shrines_data = data.get("shrines", [])
        if not isinstance(shrines_data, list) or len(shrines_data) > 65536:
            raise SaveError("Save field 'shrines' must be a list of reasonable size.")
        game.shrines = [
            shrine_from_dict(entry, f"shrines[{index}]")
            for index, entry in enumerate(shrines_data)
        ]
        shrine_positions = set()
        door_tiles = door_positions | {door.alcove for door in game.doors}
        for index, shrine in enumerate(game.shrines):
            require_floor(
                game.grid, shrine.position, f"shrines[{index}].position"
            )
            if (
                shrine.position == game.stairs
                or shrine.position in trap_positions
                or shrine.position in door_tiles
                or shrine.position in shrine_positions
            ):
                raise SaveError("Save has a shrine on an impossible tile.")
            shrine_positions.add(shrine.position)
        inventory = data.get("inventory")
        if not isinstance(inventory, dict) or len(inventory) > 1024 or not all(
            isinstance(key, str)
            and isinstance(count, int)
            and not isinstance(count, bool)
            and count >= 0
            for key, count in inventory.items()
        ):
            raise SaveError("Save field 'inventory' must map items to counts.")
        game.inventory = dict(inventory)
        # Room variety is additive: older saves load with none.
        def _tile_set(field: str, expected: int) -> set[tuple[int, int]]:
            entries = data.get(field, [])
            if not isinstance(entries, list):
                raise SaveError(f"Save field '{field}' must be a list.")
            tiles: set[tuple[int, int]] = set()
            for index, entry in enumerate(entries):
                if not (
                    isinstance(entry, list)
                    and len(entry) == 2
                    and all(
                        isinstance(v, int) and not isinstance(v, bool)
                        for v in entry
                    )
                ):
                    raise SaveError(
                        f"Save field '{field}[{index}]' must be an [x, y] pair."
                    )
                position = (entry[0], entry[1])
                require_in_bounds(game.grid, position, f"{field}[{index}]")
                if game.grid[position[1]][position[0]] != expected:
                    raise SaveError(
                        f"Save field '{field}[{index}]' disagrees with the grid."
                    )
                if position in tiles:
                    raise SaveError(f"Save has two '{field}' entries on one tile.")
                tiles.add(position)
            return tiles

        game.pillars = _tile_set("pillars", WALL)
        game.vault_tiles = _tile_set("vault_tiles", FLOOR)
        decor_data = data.get("decor", [])
        if not isinstance(decor_data, list):
            raise SaveError("Save field 'decor' must be a list.")
        game.decor = {}
        for index, entry in enumerate(decor_data):
            if not (
                isinstance(entry, list)
                and len(entry) == 3
                and all(
                    isinstance(v, int) and not isinstance(v, bool)
                    for v in entry[:2]
                )
                and entry[2] in DECOR_KINDS
            ):
                raise SaveError(
                    f"Save field 'decor[{index}]' must be [x, y, kind]."
                )
            position = (entry[0], entry[1])
            require_floor(game.grid, position, f"decor[{index}]")
            if position in game.decor:
                raise SaveError("Save has two decor entries on one tile.")
            game.decor[position] = entry[2]
        explored_data = data.get("explored", [])
        if not isinstance(explored_data, list) or len(explored_data) > 65536:
            raise SaveError("Save field 'explored' must be a list of reasonable size.")
        game.explored = set()
        for index, entry in enumerate(explored_data):
            if not (
                isinstance(entry, list)
                and len(entry) == 2
                and all(
                    isinstance(v, int) and not isinstance(v, bool) and v >= 0
                    for v in entry
                )
            ):
                raise SaveError(f"Save field 'explored[{index}]' must be an [x, y] pair.")
            position = (entry[0], entry[1])
            require_in_bounds(game.grid, position, f"explored[{index}]")
            game.explored.add(position)
        log = data.get("log", [])
        if not isinstance(log, list) or len(log) > 1000 or not all(
            isinstance(message, str) for message in log
        ):
            raise SaveError("Save field 'log' must be a list of messages.")
        game.log = list(log) or ["You descend into Aetherfall."]
        for flag in (
            "floor_cleared_announced",
            "death_announced",
            "boss_reward_claimed",
        ):
            if not isinstance(data.get(flag, False), bool):
                raise SaveError(f"Save field '{flag}' must be true or false.")
        game._floor_cleared_announced = data.get("floor_cleared_announced", False)
        game._death_announced = data.get("death_announced", False)
        game._boss_reward_claimed = data.get("boss_reward_claimed", False)
        # Hero progression is additive: legacy saves load as a
        # level-1 hero with 0 XP and no boss chest.
        hero_level = data.get("hero_level", 1)
        if (
            not isinstance(hero_level, int)
            or isinstance(hero_level, bool)
            or hero_level < 1
        ):
            raise SaveError("Save field 'hero_level' must be a positive integer.")
        hero_xp = data.get("hero_xp", 0)
        if (
            not isinstance(hero_xp, int)
            or isinstance(hero_xp, bool)
            or hero_xp < 0
        ):
            raise SaveError("Save field 'hero_xp' must be a non-negative integer.")
        game.hero_level = hero_level
        game.hero_xp = hero_xp
        game.boss_chest = cls._chest_from_save(data.get("boss_chest"), game)
        # Targeting is transient UI state, never part of a save.
        game.targeting_mode = False
        game.selected_target = None
        game._pre_ticked_turn = False
        game._low_hp_warned = False
        game.sounds = None
        game.visible = set()
        game._update_fov()  # also folds visible tiles into explored
        # A trap beside the hero would already have been spotted in
        # play; reveal silently so loading never rewrites the log.
        reveal_adjacent_traps(game.traps, game.player.position, game.visible)
        return game

    @staticmethod
    def _chest_from_save(raw: object, game: Game) -> dict | None:
        """Validate the additive boss-chest save field.

        ``None`` (or a missing field, handled by the caller) means
        no chest on this floor. Anything malformed — bad position,
        unknown gear/consumable keys, negative arrows — is a
        SaveError, matching the rest of the loader's strictness.
        """
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise SaveError("Save field 'boss_chest' must be an object or null.")
        position = raw.get("position")
        if not (
            isinstance(position, list)
            and len(position) == 2
            and all(
                isinstance(v, int) and not isinstance(v, bool) for v in position
            )
        ):
            raise SaveError("Save field 'boss_chest.position' must be an [x, y] pair.")
        tile = (position[0], position[1])
        require_in_bounds(game.grid, tile, "boss_chest.position")
        if game.grid[tile[1]][tile[0]] != FLOOR:
            raise SaveError("Save field 'boss_chest.position' is not on a floor tile.")
        templates = load_item_templates()
        gear_key = raw.get("gear_key")
        if gear_key not in templates:
            raise SaveError(f"Save field 'boss_chest.gear_key' is unknown: {gear_key!r}.")
        consumables = raw.get("consumables")
        if not isinstance(consumables, list) or not all(
            key in templates for key in consumables
        ):
            raise SaveError("Save field 'boss_chest.consumables' must be known item keys.")
        arrows = raw.get("arrows", 0)
        if not isinstance(arrows, int) or isinstance(arrows, bool) or arrows < 0:
            raise SaveError("Save field 'boss_chest.arrows' must be a non-negative integer.")
        opened = raw.get("opened", False)
        if not isinstance(opened, bool):
            raise SaveError("Save field 'boss_chest.opened' must be true or false.")
        return {
            "position": tile,
            "gear_key": gear_key,
            "consumables": list(consumables),
            "arrows": arrows,
            "opened": opened,
        }

    def save_to_file(self, path: Path | None = None) -> Path:
        """Write the save atomically (temp file, then replace)."""
        target = path if path is not None else default_save_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(
            json.dumps(self.to_save_data(), indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(target)
        return target

    @classmethod
    def load_from_file(cls, path: Path | None = None) -> Game:
        target = path if path is not None else default_save_path()
        try:
            # Real saves are ~15 KB; refuse absurd files before reading
            # them into memory. Loading never writes, so a failed load
            # leaves the existing save byte-for-byte intact.
            if target.stat().st_size > 4 * 1024 * 1024:
                raise SaveError("Save file is too large to be an Aetherfall save.")
            text = target.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise SaveError("No saved game found. Save first with your save key.") from None
        except UnicodeDecodeError:
            raise SaveError("Save file is not valid UTF-8 text.") from None
        except OSError as error:
            raise SaveError(
                f"Could not read save file: {error.strerror or error}."
            ) from None
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise SaveError(f"Save file is not valid JSON: {error.msg}.") from None
        except RecursionError:
            raise SaveError("Save file is nested too deeply to be a save.") from None
        return cls.from_save_data(data)

    def _play(self, name: str) -> None:
        # The mute preference gates playback here as well as in the
        # SoundBank, so a bank attached after toggling (load/restart)
        # can never leak sound while muted.
        if self.sounds is not None and not self.muted:
            self.sounds.play(name)

    def _check_low_hp(self) -> None:
        """Subtle warning cue once per dip into low HP (<=25%).

        Matches the HP bar's low band. Healing back above the band
        re-arms it; staying low never repeats it, and death stays
        silent. Checked after the enemy phase and after descending
        (poison tick + descend heal), which covers every damage and
        healing path that spends a turn. Mute gates it via _play.
        """
        if not self.player.is_alive:
            return
        if hp_bar_fraction(self.player.hp, self.player.max_hp) > 0.25:
            self._low_hp_warned = False
        elif not self._low_hp_warned:
            self._low_hp_warned = True
            self._play("low_hp")

    # -- level setup -----------------------------------------------------

    def _level_seed(self) -> int:
        return self.seed + (self.level - 1) * 7919

    def _generate_tutorial_level(self) -> None:
        """The scripted training room (core/tutorial.py geometry).

        One open room, two harmless dummies, a spare potion, and
        the stairs — identical for every seed/class/difficulty, so
        the lesson never depends on generation luck. Dummies never
        act (see _enemy_turns), so the room is always safe.
        """
        self.floor_event = None
        self.grid = [[WALL] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
        room = Room(
            x=TUTORIAL_ROOM_X,
            y=TUTORIAL_ROOM_Y,
            width=TUTORIAL_ROOM_WIDTH,
            height=TUTORIAL_ROOM_HEIGHT,
        )
        for y in range(room.y, room.y + room.height):
            for x in range(room.x, room.x + room.width):
                self.grid[y][x] = FLOOR
        self.rooms = [room]
        self.player.position = TUTORIAL_HERO_START
        self.stairs = TUTORIAL_STAIRS
        self.doors = []
        self.enemies = [
            self._tutorial_dummy(MELEE_DUMMY, MELEE_DUMMY_HP, "cave_bat"),
            self._tutorial_dummy(
                BOW_DUMMY, BOW_DUMMY_HP, "goblin_skirmisher"
            ),
        ]
        self.items = []
        template = load_item_templates().get("health_potion")
        if template is not None:
            self.items.append(
                item_from_template(
                    "health_potion", template, TUTORIAL_POTION_TILE
                )
            )
        self.traps = []
        self.shrines = []
        self.pillars = set()
        self.decor = {}
        self.vault_tiles = set()
        self.explored = set()
        self._floor_cleared_announced = False
        self._boss_reward_claimed = False
        self.boss_chest = None
        self._counted_kills = set()
        self.inspected = None
        self.visual_effects.reset()
        self.boss_bar.reset()
        self.cancel_targeting(log=False)
        self._update_fov()
        # The whole room is the lesson: mark it explored so the
        # minimap/stairs read immediately, FOV still governs sight.
        self.explored.update(
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
        )

    def _generate_level(self) -> None:
        if self.tutorial_active:
            self._generate_tutorial_level()
            return
        # Depth event roll first (own RNG stream, level seed + 12)
        # so spawn hooks below can read it; no event on level 1 or
        # boss floors, and event-free floors generate as before.
        self.floor_event = roll_floor_event(self._level_seed(), self.level)
        self.grid, self.rooms = generate_dungeon(
            width=GRID_WIDTH, height=GRID_HEIGHT, seed=self._level_seed()
        )
        self.player.position = self.rooms[0].center
        # Stairs sit in the last room, offset from its center so they do
        # not share a tile with the enemy spawned there.
        last = self.rooms[-1]
        self.stairs = (last.x + 1, last.y + 1)
        # Locked door + loot alcove (level 2+): carved before spawns
        # with its own RNG stream (level seed + 5). The alcove is a
        # dead end off a room, so the stairs never need the key; the
        # key itself joins the guaranteed item plan below.
        door = place_locked_door(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 5,
            level=self.level,
        )
        self.doors = [door] if door is not None else []
        self.enemies = self._spawn_enemies()
        self.items = self._spawn_items()
        if door is not None:
            loot_key = (
                "elixir_of_vigor" if self.level >= 6 else "greater_health_potion"
            )
            templates = load_item_templates()
            if loot_key in templates:
                self.items.append(
                    item_from_template(loot_key, templates[loot_key], door.alcove)
                )
        if self.floor_event is not None and self.floor_event.bonus_items:
            self.items.extend(self._spawn_bonus_items())
        self.traps = self._spawn_traps()
        # Shrines (level 2+, some floors): placed last, each with
        # its own RNG stream (healing level seed + 6, ward + 7) on a
        # tile nothing else claimed, so neither ever changes a
        # seed's layout or spawns, and the ward never moves the
        # healing shrine.
        self.shrines = self._spawn_shrines()
        # Room variety last, own RNG streams (pillars +8, vault +9,
        # decor +10), on tiles nothing else claimed, so a seed's
        # layout/spawns never move: pillars are solid cover that
        # provably keeps every tile reachable, the vault is an open
        # dead-end loot chamber, decor is harmless biome dressing.
        claimed = {self.player.position, self.stairs}
        claimed.update(enemy.position for enemy in self.enemies)
        claimed.update(item.position for item in self.items)
        claimed.update(trap.position for trap in self.traps)
        claimed.update(shrine.position for shrine in self.shrines)
        for door in self.doors:
            claimed.add(door.position)
            claimed.add(door.alcove)
        self.pillars = place_pillars(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 8,
            occupied=claimed,
            start=self.player.position,
        )
        vault = place_vault(
            self.grid, self.rooms, seed=self._level_seed() + 9
        )
        self.vault_tiles = set(vault.tiles) if vault is not None else set()
        if vault is not None:
            # Non-healing loot: the vault must not shift the
            # difficulty-tuned healing-potion economy.
            loot_key = "stun_bomb" if self.level >= 4 else "arrows"
            templates = load_item_templates()
            if loot_key in templates:
                self.items.append(
                    item_from_template(loot_key, templates[loot_key], vault.loot)
                )
                claimed.add(vault.loot)
            claimed.update(vault.tiles)
        claimed.update(self.pillars)
        self.decor = place_decor(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 10,
            biome_key=self.biome.key,
            occupied=claimed,
        )
        self.explored = set()
        self._floor_cleared_announced = False
        self._boss_reward_claimed = False
        self.boss_chest = None
        self._counted_kills = set()
        self.inspected = None
        # A new floor never ghosts/flashes the previous one.
        self.visual_effects.reset()
        self.boss_bar.reset()
        self.cancel_targeting(log=False)
        self.dash_mode = False
        self._dash_i_frames = False
        self._update_fov()
        self._spot_traps()

    def skip_floor_transition(self) -> None:
        """End the descent transition now (any keypress skips it).

        Presentation only: the new floor is already generated, so
        skipping just drops the animation and its snapshot.
        """
        if self.floor_transition is not None:
            self.floor_transition.skip()
        self.floor_transition = None
        self._floor_snapshot = None

    def descend(self) -> None:
        """Go down the stairs to the next, harder level."""
        if not self.player.is_alive:
            return
        if self._resolve_stunned_turn():
            return
        if self.player.position != self.stairs:
            self.log.append("There are no stairs here. Find the '>' to descend.")
            return
        if self.tutorial_active:
            if self.tutorial_step != "descend":
                self.log.append(
                    "Finish the lesson first — "
                    f"{self.tutorial_prompt()} (Esc skips.)"
                )
                return
            self._tutorial_advance("descend")
            self._finish_tutorial(completed=True)
            return
        self._check_boss_defeat()
        boss = self.living_boss()
        if boss is not None:
            self.log.append(
                f"{boss.name}'s ward seals the stairs. "
                "Defeat the boss first!"
            )
            self._play("boss_seal")
            return
        # Descending takes a turn, so poison ticks before the hero leaves
        # this floor. Enemies on the new floor do not get a free turn.
        if self._pre_ticked_turn:
            self._pre_ticked_turn = False
        else:
            self.turn_count += 1
            self.log.extend(tick_statuses(self.player))
        if not self.player.is_alive:
            self._announce_death()
            return
        self.cancel_targeting(log=False)
        self.level += 1
        healed = min(
            difficulty_settings(self.difficulty).descend_heal
            + self.class_settings.descend_heal_bonus,
            self.player.max_hp - self.player.hp,
        )
        self.player.hp += healed
        self._generate_level()
        # Rendering-only celebration burst on the next drawn frame
        # (queued after the floor reset so it survives it).
        self.visual_effects.queue_burst("descend", self.player.position)
        # Descent transition (core/floor_transition.py): the floor
        # has already swapped above — rules/saves/RNG never wait
        # on presentation — so this only queues the iris/fade +
        # depth banner for draw() to paint over the old floor's
        # snapshot, then reveal the new floor. Effects intensity
        # 0 queues nothing (instant cut, as before); reduced
        # motion gets the quick fade. Any keypress skips it.
        mode = transition_mode(
            reduced_motion=self.reduced_motion,
            effects_intensity=self.effects_intensity,
        )
        if mode == MODE_INSTANT:
            self.floor_transition = None
            self._floor_snapshot = None
        else:
            self.floor_transition = FloorTransition(
                depth=self.level,
                biome_name=self.biome.name,
                tagline=self.biome.tagline,
                mode=mode,
            )
        message = (
            f"You descend to level {self.level} — the {self.biome.name}. "
            f"{self.biome.tagline}"
        )
        if healed:
            message += f" (+{healed} HP)"
        self.log.append(message)
        if self.lore:
            flavor = biome_lore(self.biome.key, self.level, self.lang)
            if flavor:
                self.log.append(flavor)
        if self.floor_event is not None:
            self.log.append(
                f"{self.floor_event.name}: "
                f"{self.floor_event.announcement}"
            )
        boss = self.living_boss()
        if boss is not None:
            self.log.append(
                f"Warning: {boss.name} guards the stairs on this level. "
                "The stairs stay sealed until the boss falls."
            )
            if self.lore:
                taunt = boss_taunt(boss.key, "arrival", self.lang)
                if taunt:
                    self.log.append(taunt)
            self._play("boss")
        self._play("descend")
        self._check_low_hp()

    def _free_tile(self, room, occupied: set[tuple[int, int]]):
        """First unoccupied floor tile in ``room``, preferring its center."""
        candidates = [room.center]
        candidates.extend(
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
        )
        for position in candidates:
            if position not in occupied and is_walkable(
                self.grid, position[0], position[1]
            ):
                return position
        return None

    def _spawn_enemies(self) -> list[Fighter]:
        templates = load_enemy_templates()
        rng = random.Random(self._level_seed() + 1)
        enemies: list[Fighter] = []
        occupied = {self.player.position, self.stairs}
        # Enemies live in the later rooms, away from the player's start.
        # Rooms further from the entrance (and deeper dungeon levels) draw
        # from higher enemy tiers, so the danger ramps up as you explore.
        # Deeper levels also scale enemy stats and add extra spawns.
        settings = difficulty_settings(self.difficulty)
        hp_bonus = settings.enemy_hp_bonus(self.level)
        attack_bonus = settings.enemy_attack_bonus(self.level)
        spawn_rooms = self.rooms[1:]
        for index, room in enumerate(spawn_rooms):
            depth = index / max(1, len(spawn_rooms) - 1)
            max_tier = 1 + round(depth * 2) + (self.level - 1)
            pool = [
                key
                for key in sorted(templates)
                if templates[key].get("tier", 1) <= max_tier
                and not templates[key].get("boss", False)
            ]
            count = 2 if settings.extra_spawns(self.level, index) else 1
            for _slot in range(count):
                position = self._free_tile(room, occupied)
                if position is None:
                    continue
                occupied.add(position)
                key = rng.choice(pool)
                template = templates[key]
                hp = template["hp"] + hp_bonus
                ranged_attack = template.get("ranged_attack")
                enemies.append(
                    Fighter(
                        name=template["name"],
                        hp=hp,
                        max_hp=hp,
                        attack=template["attack"] + attack_bonus,
                        defense=template["defense"],
                        speed=template["speed"],
                        position=position,
                        color=tuple(template["color"]),
                        key=key,
                        ranged_range=template.get("ranged_range", 0),
                        ranged_attack=(
                            None
                            if ranged_attack is None
                            else ranged_attack + attack_bonus
                        ),
                        inflicts_status=status_template(
                            template.get("status_on_hit")
                        ),
                    )
                )
        # Elite rolls use their own floor-seeded RNG stream (level
        # seed + 4; enemies +1, items +2, traps +3), rolled in spawn
        # order over the normally spawned enemies only, so elites
        # never change a seed's layout/types/positions/items/traps —
        # only which enemies are elite. The boss spawns after this
        # and is never elite.
        # Quiet floors omit about a third of the normally spawned
        # enemies (deterministic pick, own stream level seed + 13);
        # remaining spawns keep their types/tiles, and the boss
        # below is never removed (boss floors roll no event anyway).
        remove = quiet_removal_count(len(enemies), self.floor_event)
        if remove:
            quiet_rng = random.Random(self._level_seed() + 13)
            doomed = set(quiet_rng.sample(range(len(enemies)), remove))
            enemies = [
                enemy
                for index, enemy in enumerate(enemies)
                if index not in doomed
            ]
        elite_settings = elite_settings_for_event(
            load_elite_settings(), self.floor_event
        )
        elite_rng = random.Random(self._level_seed() + 4)
        # Affixes roll on their own stream (level seed + 15), in
        # spawn order over the elites only, so which enemies are
        # elite is exactly as before for a seed — only their affix
        # (and its reduced stat trade) is new.
        affix_rng = random.Random(self._level_seed() + 15)
        affixes = load_affix_settings()
        for enemy in enemies:
            if should_spawn_elite(
                elite_rng,
                level=self.level,
                settings=elite_settings,
                is_boss=enemy.is_boss,
            ):
                apply_elite(
                    enemy, elite_settings, roll_affix(affix_rng, affixes)
                )
        if self.level % 5 == 0:
            boss = self._spawn_boss(templates, occupied)
            if boss is not None:
                enemies.append(boss)
        return enemies

    def _spawn_boss(
        self,
        templates: dict,
        occupied: set[tuple[int, int]],
    ) -> Fighter | None:
        """Place the fifth-level boss near the stairs, deterministically.

        Bosses are excluded from the normal spawn pool and alternate
        by their data ``boss_cycle`` order: the first boss floor
        (level 5) gets cycle 0 (the Aether Warden), level 10 cycle 1
        (the Pyre Tyrant), level 15 cycle 0 again, and so on, so
        consecutive boss fights never repeat the same enemy. A boss
        template without ``boss_cycle`` sorts first (cycle 0), and
        the key breaks ties, keeping selection deterministic for any
        data file. The boss prefers the nearest free floor tile to
        the stairs inside the stairs room, then the nearest free
        floor tile anywhere, with position as the tie-breaker.
        Scaling is gentler than normal enemies so the fight is a
        milestone rather than a stat wall.
        """
        boss_keys = sorted(
            (
                key
                for key in templates
                if templates[key].get("boss", False)
            ),
            key=lambda key: (templates[key].get("boss_cycle", 0), key),
        )
        if not boss_keys:
            return None
        boss_number = self.level // 5
        key = boss_keys[(boss_number - 1) % len(boss_keys)]
        template = templates[key]
        last = self.rooms[-1]
        room_tiles = [
            (x, y)
            for y in range(last.y, last.y + last.height)
            for x in range(last.x, last.x + last.width)
        ]
        all_tiles = [
            (x, y)
            for y, row in enumerate(self.grid)
            for x, tile in enumerate(row)
            if tile == FLOOR
        ]
        candidates = sorted(
            room_tiles,
            key=lambda position: (distance(position, self.stairs), position),
        ) + sorted(
            all_tiles,
            key=lambda position: (distance(position, self.stairs), position),
        )
        position = next(
            (
                candidate
                for candidate in candidates
                if candidate not in occupied
                and is_walkable(self.grid, candidate[0], candidate[1])
            ),
            None,
        )
        if position is None:
            return None
        occupied.add(position)
        settings = difficulty_settings(self.difficulty)
        hp = template["hp"] + settings.boss_hp_bonus(boss_number)
        attack_bonus = settings.boss_attack_bonus(boss_number)
        ranged_attack = template.get("ranged_attack")
        return Fighter(
            name=template["name"],
            hp=hp,
            max_hp=hp,
            attack=template["attack"] + attack_bonus,
            defense=template["defense"],
            speed=template["speed"],
            position=position,
            color=tuple(template["color"]),
            key=key,
            ranged_range=template.get("ranged_range", 0),
            ranged_attack=(
                None if ranged_attack is None else ranged_attack + attack_bonus
            ),
            inflicts_status=status_template(template.get("status_on_hit")),
            is_boss=True,
        )

    def boss_enemy(self) -> Fighter | None:
        """The boss on this floor, living or defeated, if any."""
        return next((enemy for enemy in self.enemies if enemy.is_boss), None)

    def living_boss(self) -> Fighter | None:
        boss = self.boss_enemy()
        return boss if boss is not None and boss.is_alive else None

    def _check_boss_defeat(self) -> None:
        """Grant the one-time boss reward when the boss first falls."""
        self._record_kills()
        boss = self.boss_enemy()
        if boss is None or boss.is_alive or self._boss_reward_claimed:
            return
        self._boss_reward_claimed = True
        boss.aiming = False
        # The boss reward is now a chest on the boss's tile
        # (core/leveling.py): guaranteed gear scaled to depth plus
        # consumables, opened by stepping onto it. The old bomb
        # bundle drops as loose floor items on the same tile, so
        # the total reward is unchanged — it is claimed in the
        # open, not granted silently. Contents are rolled once,
        # here, and saved with the chest.
        loot = choose_chest_loot(self._level_seed(), self.level)
        self.boss_chest = {
            "position": boss.position,
            "gear_key": loot["gear_key"],
            "consumables": list(loot["consumables"]),
            "arrows": loot["arrows"],
            "opened": False,
        }
        templates = load_item_templates()
        for drop_key in BOSS_DROP_ITEMS:
            template = templates.get(drop_key)
            if template is not None:
                self.items.append(
                    item_from_template(drop_key, template, boss.position)
                )
        if self.lore:
            taunt = boss_taunt(boss.key, "defeat", self.lang)
            if taunt:
                self.log.append(taunt)
        self.log.append(
            f"{boss.name} falls! The stair ward breaks. "
            f"{boss.name} dropped a chest! "
            "Step onto it to claim its loot."
        )
        self._play("pickup")

    def _spawn_items(self) -> list[Item]:
        templates = load_item_templates()
        rng = random.Random(self._level_seed() + 2)
        items: list[Item] = []
        occupied = {self.player.position, self.stairs}
        occupied.update(enemy.position for enemy in self.enemies)
        # Healing potions scattered in rooms away from the entrance;
        # deeper levels can hold stronger brews. The rest of the plan is
        # guaranteed content so every system is obtainable in normal
        # play: regeneration, a stun bomb, and a blink scroll from
        # level 2, one armor and one melee weapon (better on deeper
        # levels), and arrows.
        pool = ["health_potion"]
        if self.level >= 2 and "greater_health_potion" in templates:
            pool.append("greater_health_potion")
        if self.level >= 4 and "elixir_of_vigor" in templates:
            pool.append("elixir_of_vigor")
        plan = [
            rng.choice(pool)
            for _ in range(difficulty_settings(self.difficulty).healing_potions)
        ]
        if self.level >= 2 and "regeneration_potion" in templates:
            plan.append("regeneration_potion")
        else:
            plan.append(rng.choice(pool))
        if "arrows" in templates:
            plan.append("arrows")
        if self.level >= 2 and "stun_bomb" in templates:
            plan.append("stun_bomb")
        armor_key = (
            "plate_armor"
            if self.level >= 6
            else "chainmail"
            if self.level >= 3
            else "leather_armor"
        )
        if armor_key in templates:
            plan.append(armor_key)
        weapon_key = (
            "axe" if self.level >= 6 else "sword" if self.level >= 3 else "dagger"
        )
        if weapon_key in templates:
            plan.append(weapon_key)
        # Blink scrolls join the guaranteed consumables from level 2
        # (like regeneration potions and stun bombs). Appended last so
        # every earlier guaranteed item keeps its tile for a seed.
        if self.level >= 2 and "blink_scroll" in templates:
            plan.append("blink_scroll")
        # Frost bombs from level 3 and the brass key whenever this
        # floor has a locked door; appended after blink so earlier
        # guaranteed items keep their tiles for a seed. The key
        # spawns in a normal room, always reachable without the door.
        if self.level >= 3 and "frost_bomb" in templates:
            plan.append("frost_bomb")
        if self.doors and "brass_key" in templates:
            plan.append("brass_key")
        # Smoke bombs from level 2 (like stun bombs/blink scrolls),
        # appended after the brass key so every earlier guaranteed
        # item keeps its tile for a seed. Only the smoke bomb's own
        # tile is new; traps/shrines placed afterwards avoid it, so
        # their tiles may shift versus older versions.
        if self.level >= 2 and "smoke_bomb" in templates:
            plan.append("smoke_bomb")
        rooms = list(self.rooms[1:])  # copy: never shuffle the real rooms
        if not rooms:
            return items
        rng.shuffle(rooms)
        # Round-robin across rooms so guaranteed items spawn even on
        # floors with few rooms; each item still gets its own tile.
        for index, key in enumerate(plan):
            if key not in templates:
                continue
            position = None
            for offset in range(len(rooms)):
                room = rooms[(index + offset) % len(rooms)]
                position = self._free_tile(room, occupied)
                if position is not None:
                    break
            if position is None:
                continue
            occupied.add(position)
            items.append(item_from_template(key, templates[key], position))
        return items

    def _spawn_bonus_items(self) -> list[Item]:
        """Rich-veins bonus loot: non-healing, own RNG stream.

        Placed after the guaranteed item plan on unclaimed room
        tiles (level seed + 14), so a rich floor's normal loot
        keeps its tiles; only the bonus items are new.
        """
        assert self.floor_event is not None
        templates = load_item_templates()
        pool = [
            key
            # No blink/smoke: those are guaranteed exactly once
            # per floor, and a duplicate would break that contract.
            for key in ("arrows", "stun_bomb", "frost_bomb")
            if key in templates
            and (key == "arrows" or self.level >= 2)
            and (key != "frost_bomb" or self.level >= 3)
        ]
        if not pool or len(self.rooms) < 2:
            return []
        rng = random.Random(self._level_seed() + 14)
        occupied = {self.player.position, self.stairs}
        occupied.update(enemy.position for enemy in self.enemies)
        occupied.update(item.position for item in self.items)
        for door in self.doors:
            occupied.add(door.position)
            occupied.add(door.alcove)
        rooms = list(self.rooms[1:])
        rng.shuffle(rooms)
        bonus: list[Item] = []
        for index in range(self.floor_event.bonus_items):
            key = rng.choice(pool)
            position = None
            for offset in range(len(rooms)):
                room = rooms[(index + offset) % len(rooms)]
                position = self._free_tile(room, occupied)
                if position is not None:
                    break
            if position is None:
                continue
            occupied.add(position)
            bonus.append(
                item_from_template(key, templates[key], position)
            )
        return bonus

    def _spawn_traps(self) -> list[Trap]:
        """Place hidden traps on tiles nothing else claimed.

        Traps spawn last with their own floor-seeded RNG stream
        (level seed + 3; enemies use +1, items +2), so adding traps
        never changes a seed's layout, enemy, or item spawns. They
        avoid the hero spawn room, the stairs, and every enemy/item
        tile; see core/traps.py for the full rules.
        """
        occupied = {self.player.position, self.stairs}
        occupied.update(enemy.position for enemy in self.enemies)
        occupied.update(item.position for item in self.items)
        occupied.update(door.position for door in self.doors)
        occupied.update(door.alcove for door in self.doors)
        return place_traps(
            self.grid,
            self.rooms,
            load_trap_templates(),
            seed=self._level_seed() + 3,
            level=self.level,
            occupied=occupied,
        )

    def _spot_traps(self) -> None:
        """Reveal (and announce) traps spotted from an adjacent tile."""
        for trap in reveal_adjacent_traps(
            self.traps, self.player.position, self.visible
        ):
            self.log.append(
                f"You spot a {trap.name} nearby! "
                "Walk around it — stepping on it will spring it."
            )

    def _trigger_trap(self, trap: Trap) -> None:
        """Spring a trap the hero stepped on; each trap fires once."""
        if trap.triggered:
            return
        trap.triggered = True
        trap.revealed = True
        if trap.effect == "dart":
            # Telegraph, don't punish yet: the dart fires at the end
            # of the hero's next turn if they stay on its line.
            trap.armed = True
            trap.armed_at_turn = self.turn_count
            self.log.append(
                f"Click! You step on a {trap.name} — it will fire "
                f"next turn down its row (range "
                f"{trap.range}). Step up or down off the line!"
            )
            self._play("aim")
            return
        if trap.effect == "alarm":
            alerted = [
                enemy
                for enemy in self.enemies
                if enemy.is_alive
                and not enemy.is_boss
                and max(
                    abs(enemy.position[0] - trap.position[0]),
                    abs(enemy.position[1] - trap.position[1]),
                )
                <= trap.radius
            ]
            for enemy in alerted:
                enemy.alerted_turns = max(
                    enemy.alerted_turns, trap.duration
                )
            self.log.append(
                f"You step on a {trap.name}! A bell rings out — "
                + (
                    f"{len(alerted)} "
                    f"{'enemy is' if len(alerted) == 1 else 'enemies are'} "
                    f"alerted to you for {trap.duration} turns!"
                    if alerted
                    else "but nothing nearby hears it."
                )
            )
            self._play("boss")
            return
        if trap.effect == "teleport":
            destination = choose_blink_destination(
                self.grid,
                [
                    (x, y)
                    for y, row in enumerate(self.grid)
                    for x in range(len(row))
                ],
                hero_position=self.player.position,
                stairs=self.stairs,
                enemy_positions=[
                    enemy.position
                    for enemy in self.enemies
                    if enemy.is_alive
                ],
                trap_positions=[other.position for other in self.traps],
                item_positions=[item.position for item in self.items]
                + [
                    tile
                    for door in self.doors
                    for tile in (door.position, door.alcove)
                ],
                shrine_positions=[
                    shrine.position for shrine in self.shrines
                ],
                rng=random.Random(
                    self.seed * 1_000_003
                    + self.level * 7919
                    + self.turn_count * 131
                    + trap.position[0] * 17
                    + trap.position[1]
                ),
            )
            if destination is None:
                self.log.append(
                    f"You step on a {trap.name}! It fizzles — "
                    "nowhere safe to send you."
                )
                return
            self.player.position = destination
            self.visual_effects.snap(self.player)
            self.log.append(
                f"You step on a {trap.name}! The world lurches — "
                "you are somewhere else on this floor!"
            )
            self._play("descend")
            return
        if trap.damage > 0:
            # Flat damage: armor does not reduce trap spikes.
            self.player.hp = max(0, self.player.hp - trap.damage)
            self.log.append(
                f"You step on a {trap.name}! "
                f"It deals {trap.damage} damage."
            )
            if self.player.is_alive:
                self.log.extend(break_on_damage(self.player))
            self._play("player_hurt")
        if trap.status_key and self.player.is_alive:
            message = apply_status(
                self.player, status_template(trap.status_key)
            )
            self.log.append(
                f"You step on a {trap.name}! {message or ''}".strip()
            )
            self._play("stun")
        if not trap.damage and not trap.status_key:
            self.log.append(f"You step on a {trap.name}! It clicks, spent.")

    def _shrine_occupied(self) -> set[tuple[int, int]]:
        """Tiles no shrine may claim (see core/shrines.py)."""
        occupied = {self.player.position, self.stairs}
        occupied.update(enemy.position for enemy in self.enemies)
        occupied.update(item.position for item in self.items)
        occupied.update(trap.position for trap in self.traps)
        occupied.update(door.position for door in self.doors)
        occupied.update(door.alcove for door in self.doors)
        return occupied

    def _spawn_shrine(self) -> Shrine | None:
        """Place this floor's healing shrine, if the floor has one.

        Shrines spawn after traps with their own floor-seeded RNG
        stream (level seed + 6; enemies +1, items +2, traps +3,
        elites +4, doors +5), on a tile nothing else claimed, so
        adding shrines never changes a seed's layout, spawns, items,
        traps, doors, or elites. The shrine avoids the spawn room,
        stairs, hero/enemy/item/trap tiles, and the locked-door
        tile and alcove, so it is always reachable without a key;
        on boss floors it also avoids the stairs/boss room. See
        core/shrines.py for the full rules.
        """
        return place_shrine(
            self.grid,
            self.rooms,
            load_shrine_settings(),
            seed=self._level_seed() + 6,
            level=self.level,
            occupied=self._shrine_occupied(),
            boss_floor=self.level % 5 == 0,
        )

    def _spawn_ward_shrine(
        self, healing: Shrine | None = None
    ) -> Shrine | None:
        """Place this floor's ward shrine, if the floor has one.

        Same placement rules as the healing shrine, with its own
        RNG stream (level seed + 7) and the healing shrine's tile
        also occupied, so the ward shrine never changes a seed's
        layout, spawns, or healing shrine.
        """
        occupied = self._shrine_occupied()
        if healing is not None:
            occupied.add(healing.position)
        return place_shrine(
            self.grid,
            self.rooms,
            load_shrine_settings("ward_shrine"),
            seed=self._level_seed() + 7,
            level=self.level,
            occupied=occupied,
            boss_floor=self.level % 5 == 0,
        )

    def _spawn_shrines(self) -> list[Shrine]:
        """This floor's shrines: healing first, then ward (either optional)."""
        healing = self._spawn_shrine()
        ward = self._spawn_ward_shrine(healing)
        return [shrine for shrine in (healing, ward) if shrine is not None]

    def _step_on_shrine(self, shrine: Shrine) -> None:
        """Use (or decline) a shrine the hero just stepped onto.

        Healing: hurt heals once and spends it; full HP stays
        ready. Ward: clears negative statuses and steadies once;
        with nothing to clear while already steadied it stays
        ready. Either way the move that stepped here is the turn,
        so enemies still act afterwards, and a spent shrine is
        ordinary floor with a quiet log. Healing cures no status.
        """
        if not self.player.is_alive:
            return
        if shrine.spent:
            self.log.append(f"The {shrine.name} is spent and quiet.")
            return
        if shrine.effect == "ward":
            outcome = use_ward_shrine(shrine, self.player)
            if outcome.spent:
                cured = (
                    f" It clears {', '.join(outcome.cured).lower()}."
                    if outcome.cured
                    else ""
                )
                self.log.append(
                    f"You step onto the {shrine.name} and its ward "
                    f"steadies you for {outcome.steadied_turns} turns."
                    f"{cured} The shrine goes quiet."
                )
                self._play("shrine")
            else:
                self.log.append(
                    f"The {shrine.name} glows, but you have nothing "
                    "to clear and are already steadied. It stays "
                    "ready — step onto it when afflicted."
                )
            return
        healed = use_shrine(shrine, self.player)
        if healed > 0:
            self.log.append(
                f"You step onto the {shrine.name} and its light "
                f"restores {healed} HP. The shrine goes quiet."
            )
            self._play("shrine")
        else:
            self.log.append(
                f"The {shrine.name} glows, but you are already at "
                "full health. It stays ready — step onto it when hurt."
            )

    # -- player actions --------------------------------------------------

    def potion_count(self) -> int:
        """Healing potions only; regeneration potions are counted apart."""
        templates = load_item_templates()
        return sum(
            count
            for key, count in self.inventory.items()
            if templates.get(key, {}).get("kind") == "potion"
            and templates.get(key, {}).get("heal", 0) > 0
        )

    def regeneration_potion_count(self) -> int:
        templates = load_item_templates()
        return sum(
            count
            for key, count in self.inventory.items()
            if templates.get(key, {}).get("grants_status") == "regeneration"
        )

    def arrow_count(self) -> int:
        return self.inventory.get("arrows", 0)

    def stun_bomb_count(self) -> int:
        return self.inventory.get("stun_bomb", 0)

    def stun_bomb(self) -> Item | None:
        """The carried stun bomb template, if any are carried."""
        if self.stun_bomb_count() <= 0:
            return None
        template = load_item_templates().get("stun_bomb")
        if template is None:
            return None
        return item_from_template("stun_bomb", template, self.player.position)

    def frost_bomb_count(self) -> int:
        return self.inventory.get("frost_bomb", 0)

    def frost_bomb(self) -> Item | None:
        if self.frost_bomb_count() <= 0:
            return None
        template = load_item_templates().get("frost_bomb")
        if template is None:
            return None
        return item_from_template("frost_bomb", template, self.player.position)

    def key_count(self) -> int:
        return self.inventory.get("brass_key", 0)

    def blink_scroll_count(self) -> int:
        return self.inventory.get("blink_scroll", 0)

    def smoke_bomb_count(self) -> int:
        return self.inventory.get("smoke_bomb", 0)

    def smoke_bomb(self) -> Item | None:
        """The carried smoke bomb template, if any are carried."""
        if self.smoke_bomb_count() <= 0:
            return None
        template = load_item_templates().get("smoke_bomb")
        if template is None:
            return None
        return item_from_template(
            "smoke_bomb", template, self.player.position
        )

    def use_smoke_bomb(self) -> bool:
        """Use a smoke bomb (V): clear all aim, suppress ranged aim.

        Costs the bomb and a turn only on success; with no bombs
        nothing is spent (like a failed shot). Every living enemy's
        held aim/telegraph is cancelled at once — boss included —
        and while the smoke lasts (the item's ``smoke_turns`` enemy
        phases, counting the phase right after use; see
        core/smoke.py) ranged enemies cannot acquire aim and must
        close in instead. Melee is unaffected. Using another bomb
        refreshes the smoke to its full duration; it never stacks.
        While stunned/frozen the attempt is the lost action and the
        bomb is kept, like every other turn-spending action; any
        smoke already active still ticks down that enemy phase.
        Reuses the stun sound — no new audio asset.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return False
        bomb = self.smoke_bomb()
        if bomb is None:
            self.log.append("You have no smoke bombs left.")
            return False
        self.cancel_targeting(log=False)
        self.inventory["smoke_bomb"] -= 1
        cleared = clear_aims(self.enemies)
        self.smoke_turns = bomb.smoke_turns
        word = "turn" if bomb.smoke_turns == 1 else "turns"
        message = (
            f"You set off a {bomb.name} — smoke billows around you! "
            f"Ranged enemies cannot aim for {bomb.smoke_turns} {word}."
        )
        if cleared:
            message += (
                f" {', '.join(cleared)} lose"
                f"{'s' if len(cleared) == 1 else ''} the shot."
            )
        self.log.append(message)
        self._play("stun")
        self._finish_player_turn()
        return True

    def use_blink_scroll(self, rng: random.Random | None = None) -> bool:
        """Read a blink scroll (B): teleport to a random visible tile.

        Costs the scroll and a turn only on success. The destination
        is a uniformly chosen visible floor tile that is never a wall,
        the stairs, a living enemy, a trap, a floor item, or a
        healing shrine (see core/blink.py), so blinking never springs
        a trap, silently picks up equipment, or spends a shrine by
        accident; landing beside one is possible and trap spotting
        applies as usual. Field of view is recomputed at the
        new tile before enemies act. With nowhere legal to blink to,
        the scroll fizzles and neither scroll nor turn is spent
        (like a failed shot). While stunned, the attempt is the lost
        action and the scroll is kept.

        The default RNG derives from seed/level/turn, so a blink is
        reproducible for a given run state (including after save/load,
        which preserves seed/level/turn); tests may inject a seeded
        ``rng``. Reuses the descend sound — no new audio asset.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return False
        if self.blink_scroll_count() <= 0:
            self.log.append("You have no blink scrolls left.")
            return False
        destination = choose_blink_destination(
            self.grid,
            self.visible,
            hero_position=self.player.position,
            stairs=self.stairs,
            enemy_positions=[
                enemy.position for enemy in self.enemies if enemy.is_alive
            ],
            trap_positions=[trap.position for trap in self.traps],
            item_positions=[item.position for item in self.items]
            + [
                tile
                for door in self.doors
                if door.locked
                for tile in (door.position, door.alcove)
            ],
            shrine_positions=[shrine.position for shrine in self.shrines],
            rng=rng
            if rng is not None
            else random.Random(
                self.seed * 1_000_003 + self.level * 7919 + self.turn_count
            ),
        )
        if destination is None:
            self.log.append(
                "The Blink Scroll fizzles: nowhere visible to blink "
                "to. (Scroll kept.)"
            )
            return False
        self.cancel_targeting(log=False)
        self.inventory["blink_scroll"] -= 1
        self.player.position = destination
        # A teleport snaps, even landing a tile away: never glide
        # the hero across the floor to the blink destination.
        self.visual_effects.snap(self.player)
        self.log.append(
            "You read a Blink Scroll — the world lurches and you "
            "blink to a new spot!"
        )
        self._play("descend")
        self._update_fov()
        self._spot_traps()
        self._finish_player_turn()
        return True

    # -- hero abilities --------------------------------------------------

    def ability_name(self, key: str) -> str:
        """Class-flavored name for ability ``key`` (core/abilities.py)."""
        return ability_settings(key).name_for(self.hero_class)

    def ability_cooldown(self, key: str) -> int:
        """Actions still to wait before ability ``key`` (0 = ready)."""
        return cooldown_remaining(
            self.ability_ready_turn, key, self.turn_count
        )

    def ability_text(self, *, compact: bool = False) -> str:
        """HUD/inventory ability summary with cooldown pips.

        E.g. ``1 Road Dash ready  2 Trail Whirl [###]3``: key, name,
        then either ``ready`` or the pip row plus the exact wait, so
        cooldown state is shape + text, never color alone. Compact
        form (large-text HUD beside the minimap) shortens the names
        to Dash/Whirl; the flavored names stay in the log, help, and
        inventory.
        """
        parts = []
        for key in ABILITY_ORDER:
            name = (
                "Dash" if key == "dash" else "Whirl"
            ) if compact else self.ability_name(key)
            remaining = self.ability_cooldown(key)
            state = (
                "ready"
                if remaining == 0
                else f"{pip_text(remaining)}{remaining}"
            )
            parts.append(f"{self._key_text(key)} {name} {state}")
        return "  ".join(parts)

    def _ability_cooling_down(self, key: str) -> bool:
        """Log the wait and return True when ability ``key`` is cooling."""
        remaining = self.ability_cooldown(key)
        if remaining == 0:
            return False
        word = "turn" if remaining == 1 else "turns"
        self.log.append(
            f"{self.ability_name(key)} is cooling down "
            f"({remaining} {word} {pip_text(remaining)})."
        )
        return True

    def begin_dash(self) -> bool:
        """Enter dash aiming (dash key): pick a direction next.

        Free until a direction is chosen, like targeting: cancel
        backs out, a blocked direction keeps aiming so another can
        be picked, and only a successful dash spends the turn and
        starts the cooldown. While stunned/frozen the attempt only
        warns (like targeting) instead of wasting the recovery.
        """
        if not self.player.is_alive:
            return False
        skip = self._skip_status(self.player)
        if skip is not None:
            adjective = "stunned" if skip.key == "stun" else skip.name.lower()
            self.log.append(
                f"You are {adjective}! Your next action will be lost; "
                f"press {self._key_text('wait')} to recover."
            )
            return False
        if self._ability_cooling_down("dash"):
            return False
        self.cancel_targeting(log=False)
        self.dash_mode = True
        self.log.append(
            f"{self.ability_name('dash')}: press a direction to dash "
            f"2 tiles, {self._key_text('cancel')} cancels. "
            "Telegraphed shots will miss you this turn."
        )
        self._play("target")
        return True

    def cancel_dash(self, *, log: bool = True) -> bool:
        """Leave dash aiming without spending a turn or cooldown."""
        if not self.dash_mode:
            return False
        self.dash_mode = False
        if log:
            self.log.append("Dash cancelled.")
        return True

    def dash(self, dx: int, dy: int) -> bool:
        """Dash two tiles in a cardinal direction; costs a turn.

        Leaps the intermediate tile (its trap/item/enemy never
        triggers or blocks); both tiles must be walkable, neither
        may be a locked door, and the destination must be free of
        enemies. A blocked dash spends nothing and keeps dash
        aiming open. On success the landing tile resolves like a
        step (trap, shrine, pickup, stairs hint) and, for the enemy
        phase that follows, telegraphed attacks — an aiming
        archer's shot, an armed dart trap — miss even if the hero
        is still on their line. Melee still lands. The glide
        renderer already animates a 2-tile step and reduced motion
        collapses it to an instant move, so no special casing.
        """
        if not self.player.is_alive:
            self.dash_mode = False
            return False
        if self._resolve_stunned_turn():
            self.dash_mode = False
            return False
        if self._ability_cooling_down("dash"):
            return False
        intermediate, destination = dash_tiles(
            self.player.position, dx, dy
        )
        name = self.ability_name("dash")
        for tile in (intermediate, destination):
            door = door_at(self.doors, tile)
            if door is not None and door.locked:
                self.log.append(
                    f"You cannot {name} that way: a locked door bars "
                    "the path. A dash is not a brass key."
                )
                return False
            if not is_walkable(self.grid, tile[0], tile[1]):
                self.log.append(
                    f"You cannot {name} that way: a wall blocks the "
                    "dash. Pick another direction or cancel."
                )
                return False
        blocker = self.enemy_at(destination)
        if blocker is not None:
            self.log.append(
                f"You cannot {name} that way: {blocker.name} stands "
                "where you would land."
            )
            return False
        self.dash_mode = False
        self.cancel_targeting(log=False)
        self.ability_ready_turn["dash"] = ready_turn_for_use(
            "dash", self.turn_count
        )
        self._dash_i_frames = True
        # Afterimage streak (core/glow_trails.py): noted here, at
        # the real dash site, so a fast double-step (the same
        # two-tile jump to the frame observer) never streaks.
        # Presentation only; nothing is saved.
        self.visual_effects.note_dash(
            self.player, self.player.position, destination
        )
        self.player.position = destination
        self.log.append(f"You use {name} — two tiles in a blur!")
        self._play("shoot")
        if destination == self.stairs:
            self.log.append(
                f"Stairs lead down. Press "
                f"{self._key_text('descend', limit=1)} to descend."
            )
        trap = trap_at(self.traps, destination)
        if trap is not None:
            self._trigger_trap(trap)
        shrine = shrine_at(self.shrines, destination)
        if shrine is not None and self.player.is_alive:
            self._step_on_shrine(shrine)
        if not self.player.is_alive:
            # Lethal landing trap: like a lethal step, no pickup,
            # no status tick, enemies get no free turn.
            self._dash_i_frames = False
            self.turn_count += 1
            self._update_fov()
            self._announce_death()
            return True
        self._pick_up_items()
        self._update_fov()
        self._spot_traps()
        self._finish_player_turn()
        return True

    def whirlwind(self) -> bool:
        """Hit every adjacent enemy for melee damage; costs a turn.

        All eight surrounding tiles, diagonals included, resolved
        in reading order so the log is deterministic. With nobody
        adjacent it spends nothing (like a failed shot) and starts
        no cooldown.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return False
        if self._ability_cooling_down("whirlwind"):
            return False
        by_position = {
            enemy.position: enemy
            for enemy in self.enemies
            if enemy.is_alive
        }
        targets = [
            by_position[tile]
            for tile in adjacent_tiles(self.player.position)
            if tile in by_position
        ]
        name = self.ability_name("whirlwind")
        if not targets:
            self.log.append(
                f"No enemy is adjacent — {name} would hit only air."
            )
            return False
        self.dash_mode = False
        self.cancel_targeting(log=False)
        self.ability_ready_turn["whirlwind"] = ready_turn_for_use(
            "whirlwind", self.turn_count
        )
        self.log.append(f"You unleash {name}!")
        for target in targets:
            self.log.append(
                resolve_attack(self.player, target, verb="strikes")
            )
            self._note_attack(self.player, target, attacker_is_hero=True)
        self._play(
            "enemy_death"
            if any(not target.is_alive for target in targets)
            else "hit"
        )
        self._check_boss_defeat()
        self._finish_player_turn()
        return True

    def armor_text(self) -> str:
        """HUD armor/defense summary, e.g. 'Chainmail (+2), defense 4'."""
        player = self.player
        if player.armor_bonus > 0:
            return (
                f"Armor: {player.armor_name} (+{player.armor_bonus}), "
                f"defense {player.effective_defense}"
            )
        return f"Armor: none, defense {player.effective_defense}"

    def weapon_text(self) -> str:
        """HUD weapon/attack summary, e.g. 'Sword (+2), attack 10'."""
        player = self.player
        if player.weapon_bonus > 0:
            return (
                f"Weapon: {player.weapon_name} (+{player.weapon_bonus}), "
                f"attack {player.effective_attack}"
            )
        return f"Weapon: none, attack {player.effective_attack}"

    def _skip_status(self, fighter: Fighter) -> StatusEffect | None:
        """The fighter's active turn-skipping status (stun/frozen)."""
        return next(
            (status for status in fighter.statuses if status.skips_turn),
            None,
        )

    def _resolve_stunned_turn(self) -> bool:
        """If the hero must skip this action, spend it recovering.

        Any turn-spending action attempt while stunned/frozen is the
        lost action: regeneration/poison tick first, the skip is
        consumed, then enemies act. If the poison tick shatters a
        frozen hero, the ice breaking frees them to act this turn
        instead (statuses already ticked, so the turn finish does
        not tick again). Free actions (targeting cancel, save/load,
        restart, palette/large-text toggles, inventory/help
        overlays) never call this, so they cannot waste the
        recovery. Returns True when the lost
        action was resolved.
        """
        skip = self._skip_status(self.player)
        if not self.player.is_alive or skip is None:
            return False
        self.cancel_targeting(log=False)
        self.turn_count += 1
        self.log.extend(tick_statuses(self.player))
        if not self.player.is_alive:
            self._announce_death()
            return True
        if self._skip_status(self.player) is None:
            # Poison shattered the ice before the skip was consumed.
            self._pre_ticked_turn = True
            self.log.append("The ice breaks — you can act!")
            return False
        consume_stun(self.player)
        adjective = "stunned" if skip.key == "stun" else skip.name.lower()
        remaining = self._skip_status(self.player)
        if remaining is not None:
            # Frozen with a turn still to lose: immunity is only
            # granted once the last skipped action is spent.
            word = "turn" if remaining.turns_remaining == 1 else "turns"
            self.log.append(
                f"You are {adjective} and lose your turn! "
                f"{remaining.turns_remaining} {word} of "
                f"{remaining.name.lower()} remain."
            )
        else:
            self.log.append(
                f"You are {adjective} and lose your turn! "
                "You steady yourself; the next stun or freeze will not "
                "take hold."
            )
        self._play("stun")
        if self._resolve_armed_darts():
            return True
        self._enemy_turns()
        return True

    def bow(self) -> Item | None:
        """The carried ranged weapon, if any (the hero starts with one)."""
        templates = load_item_templates()
        for key, count in self.inventory.items():
            template = templates.get(key, {})
            if count > 0 and template.get("kind") == "weapon":
                return item_from_template(key, template, self.player.position)
        return None

    def use_potion(self) -> None:
        """Drink the weakest carried potion; costs a turn.

        Potions also cure poison, so drinking one is the answer to a
        slime's bite even at full health.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        templates = load_item_templates()
        carried = [
            key
            for key, count in self.inventory.items()
            if count > 0
            and templates.get(key, {}).get("kind") == "potion"
            and templates.get(key, {}).get("heal", 0) > 0
        ]
        if not carried:
            self.log.append("You have no healing potions left.")
            return
        key = min(carried, key=lambda k: templates[k].get("heal", 0))
        self.cancel_targeting(log=False)
        self.inventory[key] -= 1
        item = item_from_template(key, templates[key], self.player.position)
        self.log.append(use_item(self.player, item))
        self._play("potion")
        self._tutorial_advance("potion")
        self._finish_player_turn()

    def use_regeneration_potion(self) -> None:
        """Drink a regeneration potion (E); costs a turn.

        Kept separate from Q so a player never spends a regeneration
        potion when they meant to heal/cure poison, or vice versa.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        templates = load_item_templates()
        carried = [
            key
            for key, count in self.inventory.items()
            if count > 0
            and templates.get(key, {}).get("grants_status") == "regeneration"
        ]
        if not carried:
            self.log.append("You have no regeneration potions left.")
            return
        key = min(carried)
        self.cancel_targeting(log=False)
        self.inventory[key] -= 1
        item = item_from_template(key, templates[key], self.player.position)
        self.log.append(
            use_item(
                self.player,
                item,
                granted_status=status_template(item.grants_status),
            )
        )
        self._play("regen")
        self._finish_player_turn()

    def _legal_targets(self, attack_range: int) -> list[Fighter]:
        """Legal ranged targets in deterministic suggested order.

        Aiming enemies come first (they are about to fire), then nearest,
        then lowest HP, then position/name/key so equal choices never
        depend on spawn or dictionary order. Shared by the bow and by
        stun bombs so Tab targeting means the same thing for both.
        """
        if not self.player.is_alive or attack_range <= 0:
            return []
        targets = [
            enemy
            for enemy in self.enemies
            if enemy.is_alive
            and enemy.position in self.visible
            and can_ranged_attack(
                self.grid, self.player.position, enemy.position, attack_range
            )
        ]
        return sorted(
            targets,
            key=lambda enemy: (
                not enemy.aiming,
                distance(self.player.position, enemy.position),
                enemy.hp,
                enemy.position,
                enemy.name,
                enemy.key,
            ),
        )

    def bow_targets(self) -> list[Fighter]:
        bow = self.bow()
        return self._legal_targets(bow.range if bow is not None else 0)

    def stun_bomb_targets(self) -> list[Fighter]:
        bomb = self.stun_bomb()
        return self._legal_targets(bomb.range if bomb is not None else 0)

    def frost_bomb_targets(self) -> list[Fighter]:
        bomb = self.frost_bomb()
        return self._legal_targets(bomb.range if bomb is not None else 0)

    def cancel_targeting(self, *, log: bool = True) -> bool:
        """Leave targeting mode without spending a turn or arrow."""
        if not self.targeting_mode and self.selected_target is None:
            return False
        self.targeting_mode = False
        self.selected_target = None
        if log:
            self.log.append("Targeting cancelled.")
        return True

    def cycle_target(self) -> Fighter | None:
        """Enter targeting mode or cycle to the next legal bow target.

        Entering and cycling are free actions. The first suggested target
        is an aiming enemy when one exists; otherwise the nearest legal
        target. If the previous selection died, moved, or lost line of
        sight, cycling restarts from the first currently legal target.
        """
        if not self.player.is_alive:
            return None
        skip = self._skip_status(self.player)
        if skip is not None:
            adjective = "stunned" if skip.key == "stun" else skip.name.lower()
            self.log.append(
                f"You are {adjective}! Your next action will be lost; "
                f"press {self._key_text('wait')} to recover."
            )
            return None
        bow = self.bow()
        bomb = self.stun_bomb()
        frost = self.frost_bomb()
        can_shoot = bow is not None and self.arrow_count() > 0
        if not can_shoot and bomb is None and frost is None:
            self.cancel_targeting(log=False)
            if bow is None:
                self.log.append("You have no bow and no bombs.")
            else:
                self.log.append("You are out of arrows and bombs!")
            return None
        attack_range = max(
            bow.range if can_shoot and bow is not None else 0,
            bomb.range if bomb is not None else 0,
            frost.range if frost is not None else 0,
        )
        targets = self._legal_targets(attack_range)
        if not targets:
            self.cancel_targeting(log=False)
            self.log.append("No enemy in range with a clear shot.")
            return None
        if self.targeting_mode and self.selected_target in targets:
            index = targets.index(self.selected_target)
            selected = targets[(index + 1) % len(targets)]
        else:
            selected = targets[0]
        self.targeting_mode = True
        self.selected_target = selected
        shot_range = distance(self.player.position, selected.position)
        self.log.append(
            f"Targeting {selected.name} ({shot_range:.1f} tiles, "
            f"HP {selected.hp}/{selected.max_hp}). "
            f"{self._key_text('target')} cycles, "
            f"{self._key_text('shoot')} shoots, {self._key_text('stun')} "
            f"stuns, {self._key_text('frost')} freezes, "
            f"{self._key_text('cancel')} cancels."
        )
        self._play("target")
        return selected

    def shoot(self) -> None:
        """Fire the bow; costs one arrow and one turn only on a legal shot.

        Plain F is the quick shot at the first suggested target. In
        targeting mode F confirms the selected target instead. A failed
        shot (no bow, no arrows, no legal target, or a selected target
        that died/moved/lost line of sight) spends no turn and no arrow.
        Arrows are poison-tipped, so a surviving target is poisoned.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        bow = self.bow()
        if bow is None:
            self.cancel_targeting(log=False)
            self.log.append("You have no bow.")
            return
        if self.arrow_count() <= 0:
            self.cancel_targeting(log=False)
            self.log.append("You are out of arrows!")
            return
        targets = self.bow_targets()
        if self.targeting_mode:
            target = self.selected_target
            if target is None or target not in targets:
                self.cancel_targeting(log=False)
                self.log.append(
                    "Your selected target is no longer a legal shot. "
                    f"Press {self._key_text('target')} to target again."
                )
                return
        elif targets:
            target = targets[0]
        else:
            self.log.append("No enemy in bow range with a clear shot.")
            return
        self.cancel_targeting(log=False)
        self.inventory["arrows"] -= 1
        self.log.append(
            resolve_attack(
                self.player,
                target,
                damage_value=bow.damage
                + self.class_settings.bow_damage_bonus,
                status_effect=status_template(bow.status_on_hit),
                verb="shoots",
            )
        )
        self._note_attack(self.player, target, attacker_is_hero=True)
        self._play("enemy_death" if not target.is_alive else "shoot")
        self._check_boss_defeat()
        self._tutorial_advance("bow")
        self._finish_player_turn()

    def throw_stun_bomb(self) -> None:
        """Throw a stun bomb (G); see :meth:`_throw_bomb`."""
        self._throw_bomb("stun_bomb")

    def throw_frost_bomb(self) -> None:
        """Throw a frost bomb (X); see :meth:`_throw_bomb`.

        A frozen enemy loses its next two actions (duration 2) and
        any aim it was holding, unless damage shatters the ice first.
        """
        self._throw_bomb("frost_bomb")

    def _throw_bomb(self, key: str) -> None:
        """Throw a status bomb; costs a bomb and a turn on a legal throw.

        Plain throw aims at the first suggested target; in targeting
        mode it throws at the selected target. The victim loses its
        next action(s) and any held aim is cancelled. Failed throws
        (no bombs, no legal target, invalid selection) spend nothing.
        A target still steadied from a recent skip shakes the bomb
        off, but the bomb and turn are spent — the log says so.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        bomb = self.stun_bomb() if key == "stun_bomb" else self.frost_bomb()
        if bomb is None:
            self.cancel_targeting(log=False)
            self.log.append(f"You have no {bomb_name(key)}s left.")
            return
        targets = (
            self.stun_bomb_targets()
            if key == "stun_bomb"
            else self.frost_bomb_targets()
        )
        if self.targeting_mode:
            target = self.selected_target
            if target is None or target not in targets:
                self.cancel_targeting(log=False)
                self.log.append(
                    f"Your selected target is not a legal {bomb_name(key)} "
                    f"throw. Press {self._key_text('target')} to target again."
                )
                return
        elif targets:
            target = targets[0]
        else:
            self.log.append(
                f"No enemy in {bomb_name(key)} range with a clear throw."
            )
            return
        self.cancel_targeting(log=False)
        self.inventory[key] -= 1
        message = apply_status(target, status_template(bomb.status_on_hit))
        if message and "shakes off" not in message:
            target.aiming = False
        self.log.append(
            f"You throw a {bomb.name} at {target.name}. {message or ''}".strip()
        )
        self._play("stun")
        self._finish_player_turn()

    def wait(self) -> None:
        """Wait one turn (Space) — useful to let poison work or lure foes."""
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        self.cancel_targeting(log=False)
        self.log.append("You wait.")
        self._finish_player_turn()

    def enemy_at(self, position: tuple[int, int]) -> Fighter | None:
        for enemy in self.enemies:
            if enemy.is_alive and enemy.position == position:
                return enemy
        return None

    def player_move(self, dx: int, dy: int) -> None:
        """Move the hero one tile, or bump-attack an enemy in the way."""
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        target = (self.player.position[0] + dx, self.player.position[1] + dy)
        door = door_at(self.doors, target)
        if door is not None and door.locked:
            if self.key_count() <= 0:
                # Like a wall bump: no turn spent, but the log says why.
                self.log.append(
                    "A locked door bars the way. Find a brass key on "
                    "this floor, then walk into the door to unlock it."
                )
                return
            self.inventory["brass_key"] -= 1
            unlock_door(self.grid, door)
            self.cancel_targeting(log=False)
            self.player.position = target
            self.log.append(
                "You unlock the door with a brass key and step through."
            )
            self._play("pickup")
            self._pick_up_items()
            self._update_fov()
            self._spot_traps()
            self._finish_player_turn()
            return
        enemy = self.enemy_at(target)
        if enemy is not None:
            self.cancel_targeting(log=False)
            self.log.append(resolve_attack(self.player, enemy))
            self._note_attack(self.player, enemy, attacker_is_hero=True)
            self._play("enemy_death" if not enemy.is_alive else "hit")
            self._check_boss_defeat()
            self._tutorial_advance("attack")
        elif is_walkable(self.grid, target[0], target[1]):
            self.cancel_targeting(log=False)
            self.player.position = target
            self._tutorial_advance("move")
            if target == self.stairs:
                self.log.append(
                    f"Stairs lead down. Press "
                    f"{self._key_text('descend', limit=1)} to descend."
                )
            trap = trap_at(self.traps, target)
            if trap is not None:
                self._trigger_trap(trap)
            shrine = shrine_at(self.shrines, target)
            if shrine is not None:
                # Stepping onto a shrine uses it if hurt (see
                # _step_on_shrine); the move is the turn either way.
                self._step_on_shrine(shrine)
        else:
            return  # Bumped into a wall: no turn is spent.
        if not self.player.is_alive:
            # A lethal trap ends the run on the spot: no pickup, no
            # status tick, and enemies get no free turn.
            self.turn_count += 1
            self._update_fov()
            self._announce_death()
            return
        self._pick_up_items()
        self._update_fov()
        self._spot_traps()
        self._finish_player_turn()

    def _pick_up_items(self) -> None:
        remaining = []
        for item in self.items:
            if item.position == self.player.position and item.kind in (
                "armor",
                "melee_weapon",
            ):
                equip = equip_armor if item.kind == "armor" else equip_weapon
                equipped, message, replaced_key = equip(self.player, item)
                self.log.append(message)
                if equipped:
                    self._play("equip")
                    self.visual_effects.queue_burst(
                        "pickup", self.player.position
                    )
                    if replaced_key:
                        # The old equipment drops here; not destroyed.
                        # It joins `remaining` after this pickup pass, so
                        # it cannot be re-grabbed in the same step.
                        template = load_item_templates().get(replaced_key)
                        if template is not None:
                            remaining.append(
                                item_from_template(
                                    replaced_key, template, item.position
                                )
                            )
                else:
                    # Equal/worse equipment stays on the floor.
                    remaining.append(item)
            elif item.position == self.player.position:
                self.inventory[item.key] = (
                    self.inventory.get(item.key, 0) + item.amount
                )
                if item.kind == "ammo":
                    message = (
                        f"You pick up {item.amount} {item.name.lower()}."
                    )
                else:
                    message = f"You pick up a {item.name}."
                if self.lore:
                    flavor = item_flavor(item.key, self.lang)
                    if flavor:
                        message += f' "{flavor}"'
                self.log.append(message)
                self._play("pickup")
                self.visual_effects.queue_burst(
                    "pickup", self.player.position
                )
            else:
                remaining.append(item)
        self.items = remaining
        # Stepping onto the boss chest opens it (same pass as
        # pickups, so move/dash/door entries all reach it).
        self._open_boss_chest()

    def hero_rank(self) -> str:
        """Hunter rank letter for the hero's current level."""
        return rank_for_level(self.hero_level)

    def _award_xp(self, enemy: Fighter) -> None:
        """Grant XP for one counted kill (core/leveling.py).

        Pure function of the victim — tier from the data file,
        elite/boss flags — so no RNG is consumed and a seed's
        outcomes never shift. The tutorial's dummies teach, they
        do not feed the real run's progression.
        """
        if self.tutorial_active:
            return
        tier = load_enemy_templates().get(enemy.key, {}).get("tier")
        amount = xp_for_kill(
            tier, is_elite=enemy.is_elite, is_boss=enemy.is_boss
        )
        if amount <= 0:
            return
        self.hero_xp += amount
        # Visible feedback at the slain enemy's tile: a violet
        # "+N XP" floater (suppressed under reduced motion, where
        # this log line carries the award instead).
        self.visual_effects.queue_xp(enemy.position, amount)
        if self.reduced_motion:
            self.log.append(f"+{amount} XP from the {enemy.name}.")
        self._apply_level_ups()

    def _apply_level_ups(self) -> None:
        """Apply every pending level-up, logging each one.

        Growth lands on the hero fighter itself (+max HP and a
        heal of the same amount every level, +attack every 3rd,
        +defense every 4th), so it persists through the fighter
        save fields with no extra bookkeeping. A rank change gets
        its own log line — the promotion is the moment.
        """
        while self.hero_xp >= xp_to_next(self.hero_level):
            self.hero_xp -= xp_to_next(self.hero_level)
            old_rank = self.hero_rank()
            self.hero_level += 1
            hp_gain, attack_gain, defense_gain = growth_for_level(
                self.hero_level
            )
            self.player.max_hp += hp_gain
            self.player.hp += hp_gain
            self.player.attack += attack_gain
            self.player.defense += defense_gain
            gains = [f"+{hp_gain} max HP"]
            if attack_gain:
                gains.append("+1 attack")
            if defense_gain:
                gains.append("+1 defense")
            self.log.append(
                f"Level up! You are now hero level {self.hero_level} "
                f"({', '.join(gains)})."
            )
            rank_up = self.hero_rank() != old_rank
            if rank_up:
                self.log.append(
                    f"Rank up: {self.hero_rank()}! "
                    f"The dungeon acknowledges a rank {self.hero_rank()} hunter."
                )
            # The banner is the visible moment (log lines scroll
            # by): centered, ~1s, any key dismisses it. A chain of
            # level-ups from one big award leaves the last banner.
            self.level_banner = make_banner(
                self.hero_level,
                self.hero_rank(),
                rank_up=rank_up,
                gains=", ".join(gains),
            )
            self.level_banner_started_ms = None
            self.visual_effects.queue_burst("pickup", self.player.position)
            self._play("pickup")

    def _open_boss_chest(self) -> None:
        """Open the boss chest when the hero stands on it.

        Grants the chest's guaranteed gear piece (equipped when it
        beats the current piece, following the normal equip rules;
        otherwise it drops as a floor item on the chest tile) plus
        its consumables and arrows, exactly once.
        """
        chest = self.boss_chest
        if (
            chest is None
            or chest.get("opened")
            or self.player.position != chest["position"]
        ):
            return
        chest["opened"] = True
        templates = load_item_templates()
        claimed = []
        gear_key = chest["gear_key"]
        gear_template = templates.get(gear_key)
        if gear_template is not None:
            gear = item_from_template(gear_key, gear_template, chest["position"])
            equip = (
                equip_armor if gear.kind == "armor" else equip_weapon
            )
            equipped, message, replaced_key = equip(self.player, gear)
            self.log.append(message)
            if equipped:
                self._play("equip")
                if replaced_key:
                    replaced = templates.get(replaced_key)
                    if replaced is not None:
                        self.items.append(
                            item_from_template(
                                replaced_key, replaced, chest["position"]
                            )
                        )
                claimed.append(gear.name)
            else:
                # Not an upgrade: the piece stays on the floor here.
                self.items.append(gear)
                claimed.append(f"{gear.name} (left on the floor)")
        for key in chest["consumables"]:
            template = templates.get(key)
            if template is None:
                continue
            self.inventory[key] = self.inventory.get(key, 0) + 1
            claimed.append(template["name"])
        arrows = chest.get("arrows", 0)
        if arrows:
            self.inventory["arrows"] = self.inventory.get("arrows", 0) + arrows
            claimed.append(f"{arrows} arrows")
        self.log.append(
            "You open the boss chest: " + ", ".join(claimed) + "."
        )
        self.visual_effects.queue_burst("pickup", self.player.position)
        self._play("pickup")

    def _record_kills(self) -> None:
        """Count each defeated enemy exactly once, however it died.

        Melee, bow, poison ticks, and the boss all funnel through here;
        the counted-id set (reset per floor, seeded from dead enemies
        on load) makes double-counting impossible. A defeated elite's
        guaranteed drop also lands here, exactly once
        (``elite_drop_claimed`` is saved, and dead elites in a save are
        already counted, so loading can never re-drop it). The drop
        falls on the elite's tile even if an item already sits there;
        walking over the tile picks everything up as usual.
        """
        for enemy in self.enemies:
            if not enemy.is_alive and id(enemy) not in self._counted_kills:
                self._counted_kills.add(id(enemy))
                self.enemies_defeated += 1
                self._award_xp(enemy)
                if (
                    enemy.affix_blast_damage > 0
                    and enemy.affix_fuse == 0
                ):
                    # Explosive affix: the corpse primes instead of
                    # bursting at once. The fuse ticks only on later
                    # player turns (see _resolve_primed_blasts), the
                    # marked tiles are telegraphed, and this log line
                    # names the danger in text as well.
                    enemy.affix_fuse = max(1, enemy.affix_fuse_turns)
                    enemy.affix_primed_turn = self.turn_count
                    self.log.append(
                        f"{enemy.name}'s corpse crackles and swells — "
                        f"it will burst in {enemy.affix_fuse} turns! "
                        "Clear the marked tiles!"
                    )
                    self._play("aim")
                if enemy.is_elite and not enemy.elite_drop_claimed:
                    enemy.elite_drop_claimed = True
                    template = load_item_templates().get(enemy.elite_drop)
                    if template is not None:
                        drop = item_from_template(
                            enemy.elite_drop, template, enemy.position
                        )
                        self.items.append(drop)
                        self.log.append(
                            f"{enemy.name} drops a {drop.name}!"
                        )
                        self._play("pickup")

    def run_summary(self) -> str:
        """One-line summary of the run, shown on death and in the HUD.

        After death it also notes a new best-run record when this run
        set one (see ``_announce_death``).
        """
        enemy_word = "enemy" if self.enemies_defeated == 1 else "enemies"
        summary = (
            f"Run summary: {self.difficulty_label} "
            f"{self.hero_class_label}, depth {self.level}, "
            f"{self.turn_count} turns, {self.enemies_defeated} {enemy_word} "
            f"defeated, seed {self.seed}. "
            f"Hero level {self.hero_level} (Rank {self.hero_rank()})."
        )
        if self._new_record_note:
            summary += f" {self._new_record_note}"
        return summary

    def share_summary_line(self) -> str:
        """Copy-friendly one-line summary of this run (see records).

        Shown prominently on death — its own last log line, the HUD
        effects line, and the death banner — with the same fields
        the past-runs history records, so a shared line and the
        history entry always agree.
        """
        return run_summary_line(
            __version__,
            self.difficulty_label,
            hero_class_label=self.hero_class_label,
            seed=self.seed,
            depth=self.level,
            kills=self.enemies_defeated,
            turns=self.turn_count,
            outcome="fallen",
        )

    def death_epitaph(self) -> str:
        """Lore epitaph for this run; empty when lore is off."""
        if not self.lore:
            return ""
        return epitaph(
            self.seed, self.level, self.enemies_defeated, self.lang
        )

    def death_banner_lines(self) -> list[str]:
        """Death-screen banner text (title, share line, footer).

        The footer leads with the run's epitaph when lore is on,
        keeping the three-line layout the renderer expects.
        """
        footer = (
            f"Press {self._key_text('restart')} to try again. "
            f"{self._key_text('records')} shows past runs."
        )
        epitaph_text = self.death_epitaph()
        if epitaph_text:
            footer = (
                f"{epitaph_text} {self._key_text('restart')} again; "
                f"{self._key_text('records')} past runs."
            )
        return [
            "You have fallen",
            self.share_summary_line(),
            footer,
        ]

    def _announce_death(self) -> None:
        if not self.player.is_alive and not self._death_announced:
            self._record_kills()
            self._death_announced = True
            if self.records_path is not None:
                # Persist the best run for this difficulty (deepest,
                # then most kills). A corrupt records file or an
                # unwritable target never crashes death handling.
                update = update_record(
                    self.records_path,
                    self.difficulty,
                    depth=self.level,
                    kills=self.enemies_defeated,
                    turns=self.turn_count,
                    seed=self.seed,
                    hero_class=self.hero_class,
                )
                if update.is_new_best:
                    self.records[self.difficulty] = update.current
                if update.is_new_class_best:
                    self.class_records.setdefault(self.difficulty, {})[
                        self.hero_class
                    ] = update.current
                self._new_record_note = new_best_note(
                    update, self.difficulty_label, self.hero_class_label
                )
            if self.history_path is not None:
                # Every finished run joins the past-runs history.
                # This runs inside the _death_announced guard, so a
                # run is recorded exactly once however often the
                # summary is redrawn or the menu re-entered; a
                # corrupt/unwritable history file never crashes
                # death handling (the in-memory list still updates).
                self.history, _saved = append_history(
                    self.history_path,
                    self.difficulty,
                    depth=self.level,
                    kills=self.enemies_defeated,
                    turns=self.turn_count,
                    seed=self.seed,
                    outcome="fallen",
                    hero_class=self.hero_class,
                )
            fallen = (
                f"You have fallen on level {self.level}. "
                f"Press {self._key_text('restart')} to try again."
            )
            epitaph_text = self.death_epitaph()
            if epitaph_text:
                fallen += f" {epitaph_text}"
            self.log.append(fallen)
            # Summary and the copy-friendly share line are their own
            # last log lines (the HUD shows the last two), so neither
            # is overwritten by the death message; the share line is
            # last, ready to copy.
            self.log.append(self.run_summary())
            self.log.append(self.share_summary_line())

    def _resolve_armed_darts(self) -> bool:
        """Fire armed dart traps whose telegraph turn has passed.

        Returns True if a dart killed the hero (death announced).
        """
        for trap in self.traps:
            if not trap.armed or self.turn_count <= trap.armed_at_turn:
                continue
            trap.armed = False
            if not self.player.is_alive:
                continue
            if (
                self._dash_i_frames
                and dart_threatens(trap, self.player.position, self.grid)
            ):
                # Telegraph answered by the dash itself: the hero
                # is still on the line, but moving too fast to hit.
                self.log.append(
                    f"The {trap.name} fires — the dart whistles past "
                    "your dash!"
                )
                self._play("aim")
            elif dart_threatens(trap, self.player.position, self.grid):
                self.player.hp = max(0, self.player.hp - trap.damage)
                self.log.append(
                    f"The {trap.name} fires! A dart hits you for "
                    f"{trap.damage} damage."
                )
                if self.player.is_alive:
                    self.log.extend(break_on_damage(self.player))
                self._play("player_hurt")
            else:
                self.log.append(
                    f"The {trap.name} fires — the dart whistles "
                    "past where you stood."
                )
                self._play("aim")
        if not self.player.is_alive:
            self._announce_death()
            return True
        return False

    def _resolve_primed_blasts(self) -> bool:
        """Tick explosive-affix fuses; detonate those that reach 0.

        Runs at the end of a player turn, before enemies act, and
        only for corpses primed on an earlier turn — so the hero
        always gets ``fuse_turns`` moves to clear the marked tiles
        after the telegraph appears. A blast hurts the hero and
        every living enemy on its tiles (friendly fire included);
        an explosive elite caught in another blast primes its own
        fuse, chaining with its own telegraph. Returns True if a
        blast killed the hero (death announced).
        """
        detonating = []
        for enemy in self.enemies:
            if enemy.affix_fuse <= 0:
                continue
            if self.turn_count <= enemy.affix_primed_turn:
                continue
            enemy.affix_fuse -= 1
            if enemy.affix_fuse == 0:
                detonating.append(enemy)
            elif self.player.position in blast_tiles(
                enemy.position, enemy.affix_blast_radius
            ):
                self.log.append(
                    f"{enemy.name}'s corpse will burst next turn — move!"
                )
        for corpse in detonating:
            tiles = blast_tiles(corpse.position, corpse.affix_blast_radius)
            self.log.append(f"{corpse.name}'s corpse bursts!")
            self._play("enemy_death")
            if self.player.is_alive and self.player.position in tiles:
                hp_before = self.player.hp
                self.player.hp = max(
                    0, self.player.hp - corpse.affix_blast_damage
                )
                self.log.append(
                    f"The blast hits you for "
                    f"{corpse.affix_blast_damage} damage."
                )
                if self.player.is_alive:
                    self.log.extend(break_on_damage(self.player))
                self._note_hero_damage(corpse, hp_before)
                self._play("player_hurt")
            for enemy in self.enemies:
                if enemy is corpse or not enemy.is_alive:
                    continue
                if enemy.position in tiles:
                    enemy.hp = max(0, enemy.hp - corpse.affix_blast_damage)
                    message = (
                        f"{enemy.name} is caught in the blast for "
                        f"{corpse.affix_blast_damage} damage."
                    )
                    if not enemy.is_alive:
                        enemy.aiming = False
                        message += f" {enemy.name} is defeated!"
                    self.log.append(message)
            # Drops, chain priming, and a possible boss kill all
            # funnel through the usual exactly-once paths.
            self._check_boss_defeat()
        if detonating and not self.player.is_alive:
            self._announce_death()
            return True
        return False

    def _finish_player_turn(self) -> None:
        """End the hero's turn: poison ticks, then enemies act."""
        self.dash_mode = False
        if self._resolve_primed_blasts():
            return
        if self._resolve_armed_darts():
            return
        if self._pre_ticked_turn:
            self._pre_ticked_turn = False
            self._enemy_turns()
            return
        self.turn_count += 1
        self.log.extend(tick_statuses(self.player))
        if not self.player.is_alive:
            self._announce_death()
            return
        self._enemy_turns()

    def _update_fov(self) -> None:
        radius = VIEW_RADIUS
        if self.floor_event is not None and self.floor_event.fov_radius:
            radius = min(radius, self.floor_event.fov_radius)
        self.visible = compute_fov(self.grid, self.player.position, radius)
        self.explored |= self.visible

    def _note_hero_damage(self, enemy, hp_before: int) -> None:
        """Point the damage-direction chevron at ``enemy``.

        Only for an actual enemy attack that dealt damage, and
        only while the attacker is visible — trap/poison damage
        never calls this, so the chevron never blames a bystander
        or reveals an unseen enemy. Presentation only.
        """
        damage = hp_before - self.player.hp
        if damage > 0 and enemy.position in self.visible:
            self.visual_effects.note_hero_damage(
                self.player.position, enemy.position, damage
            )

    def _note_attack(self, attacker, victim, *, attacker_is_hero=False):
        """Note a real attack for its arc/streak (presentation only).

        Only attacks the player may see are noted: hero attacks
        always (their targets are visible by construction), enemy
        attacks only while the attacker is visible, so an arc can
        never reveal an unseen enemy. Trap/poison/bomb damage
        never calls this. See core/sprite_animation.py.
        """
        if attacker_is_hero or attacker.position in self.visible:
            self.visual_effects.note_attack(
                attacker, victim, attacker_is_hero=attacker_is_hero
            )

    def _enemy_turns(self) -> None:
        if self.tutorial_active:
            # Training dummies never move or strike back; only
            # status ticks (bow poison) resolve, so the room stays
            # safe and every lesson target stays where it was put.
            for enemy in self.enemies:
                if enemy.is_alive:
                    self.log.extend(tick_statuses(enemy))
            self._record_kills()
            return
        for enemy in self.enemies:
            if not enemy.is_alive or not self.player.is_alive:
                continue
            # Regeneration/poison tick at the start of the enemy's turn,
            # even if it is too far away to notice the hero; it may die
            # before acting. Stun is consumed right after those ticks.
            messages = tick_statuses(enemy)
            if messages:
                self.log.extend(messages)
                if not enemy.is_alive:
                    enemy.aiming = False
                    self._play("enemy_death")
                    continue
            skip = self._skip_status(enemy)
            if consume_stun(enemy):
                # The skip cancels any held aim: the archer/boss must
                # spend a fresh turn aiming after it recovers.
                enemy.aiming = False
                adjective = (
                    "stunned"
                    if skip is None or skip.key == "stun"
                    else skip.name.lower()
                )
                self.log.append(
                    f"{enemy.name} is {adjective} and loses its turn!"
                )
                self._play("stun")
                continue
            distance_to_hero = abs(
                enemy.position[0] - self.player.position[0]
            ) + abs(enemy.position[1] - self.player.position[1])
            alerted = enemy.alerted_turns > 0
            if alerted:
                enemy.alerted_turns -= 1
            if distance_to_hero > ENEMY_AGGRO_RANGE and not alerted:
                enemy.aiming = False
                continue
            # Ranged enemies telegraph: one turn aiming (drawn as a line
            # and "!" plus a log line), then they fire only if the shot
            # is still legal. Moving out of sight, closing to melee, or
            # killing the archer all answer the telegraph. While smoke
            # is active they cannot acquire (or hold) aim at all and
            # fall through to pathfinding/melee below.
            if (
                enemy.ranged_range
                and not aim_suppressed(self.smoke_turns)
                and can_ranged_attack(
                    self.grid,
                    enemy.position,
                    self.player.position,
                    enemy.ranged_range,
                )
            ):
                if not enemy.aiming:
                    enemy.aiming = True
                    self.log.append(f"{enemy.name} takes aim at you!")
                    self._play("aim")
                    continue
                enemy.aiming = False
                if self._dash_i_frames:
                    # The telegraphed shot cannot track a dashing
                    # hero, even with line of sight kept. The aim
                    # is spent; melee (below) is unaffected.
                    self.log.append(
                        f"{enemy.name} shoots — the shot whistles "
                        "past your dash!"
                    )
                    self._play("aim")
                    continue
                hp_before = self.player.hp
                self.log.append(
                    resolve_attack(
                        enemy,
                        self.player,
                        damage_value=enemy.effective_ranged_attack,
                        verb="shoots",
                    )
                )
                self._note_hero_damage(enemy, hp_before)
                self._note_attack(enemy, self.player)
                self._play("player_hurt")
                continue
            enemy.aiming = False
            path = astar(self.grid, enemy.position, self.player.position)
            if len(path) > 2:
                step = path[1]
                if self.enemy_at(step) is None:
                    enemy.position = step
                    # Swift affix: extra movement steps (never an
                    # extra attack — the step only happens while
                    # still closing in, and stops adjacent).
                    for _ in range(enemy.affix_extra_steps):
                        path = astar(
                            self.grid, enemy.position, self.player.position
                        )
                        if len(path) <= 2:
                            break
                        step = path[1]
                        if self.enemy_at(step) is not None:
                            break
                        enemy.position = step
            elif len(path) == 2:
                hp_before = self.player.hp
                self.log.append(resolve_attack(enemy, self.player))
                self._note_hero_damage(enemy, hp_before)
                self._note_attack(enemy, self.player)
                self._play("player_hurt")
        self._check_boss_defeat()
        self._record_kills()
        self._announce_death()
        if (
            self.player.is_alive
            and self.enemies
            and all(not e.is_alive for e in self.enemies)
            and not self._floor_cleared_announced
        ):
            self._floor_cleared_announced = True
            self.log.append("Floor cleared! Find the stairs (>) and descend.")
        # Dash i-frames cover exactly this one enemy phase.
        self._dash_i_frames = False
        # Smoke ticks down at the end of the enemy phase it just
        # covered (see core/smoke.py). No expiry line after death:
        # the share line stays the last log line.
        if self.smoke_turns > 0:
            self.smoke_turns -= 1
            if self.smoke_turns == 0 and self.player.is_alive:
                self.log.append(
                    "The smoke clears — ranged enemies can aim again."
                )
        self._check_low_hp()


    def minimap_markers(self) -> dict:
        """What the minimap may show, without leaking unseen content.

        Explored geometry is memory; the stairs marker appears once the
        stairs tile has been explored. The boss marker is the boss's
        exact tile only while the boss is currently visible; otherwise,
        on a boss floor whose stairs are explored, it marks the stairs
        (the boss room) rather than tracking the boss through walls.
        Revealed traps are marked once their tile is explored (live
        and spent traps are distinguished), as are explored doors
        (locked vs opened) and explored shrines (healing and ward
        under separate keys, ready vs spent); hidden traps,
        unexplored shrines, enemies, and items
        are never marked.
        """
        boss = self.living_boss()
        boss_marker = None
        if boss is not None and boss.position in self.visible:
            boss_marker = boss.position
        elif boss is not None and self.stairs in self.explored:
            boss_marker = self.stairs
        return {
            "explored": set(self.explored),
            "visible": set(self.visible),
            "hero": self.player.position,
            "stairs": self.stairs if self.stairs in self.explored else None,
            "boss": boss_marker,
            "traps": sorted(
                (trap.position, trap.triggered)
                for trap in self.traps
                if trap.revealed and trap.position in self.explored
            ),
            "doors": sorted(
                (door.position, door.locked)
                for door in self.doors
                if door.position in self.explored
            ),
            "shrines": sorted(
                (shrine.position, shrine.spent)
                for shrine in self.shrines
                if shrine.effect != "ward"
                and shrine.position in self.explored
            ),
            "ward_shrines": sorted(
                (shrine.position, shrine.spent)
                for shrine in self.shrines
                if shrine.effect == "ward"
                and shrine.position in self.explored
            ),
            # An unopened boss chest marks once its tile is
            # explored; an opened chest is claimed and unmarked.
            "chest": (
                self.boss_chest["position"]
                if self.boss_chest is not None
                and not self.boss_chest["opened"]
                and self.boss_chest["position"] in self.explored
                else None
            ),
        }

    def aiming_warning(self) -> str:
        """HUD aiming warning, or ``""`` when nobody visible aims.

        Only enemies the hero can actually see are named (same rule
        as inspect). Shown on the target line in ``draw`` rather
        than the effects line, which has no room beside the minimap
        once status pips ride along.
        """
        if not self.player.is_alive:
            return ""
        return aiming_tag(
            [
                enemy.name
                for enemy in self.visible_enemies()
                if enemy.aiming
            ]
        )

    def ability_hud_text(self) -> str:
        """Compact ability readiness for the HUD status row.

        ``Dash ready / Whirl 2`` — the word when ready, the exact
        turns left when cooling. The flavored names and pip rows
        stay in the inventory overlay (``ability_text``); the HUD
        row only answers "can I dash / whirl right now".
        """
        parts = []
        for key, label in (("dash", "Dash"), ("whirlwind", "Whirl")):
            remaining = self.ability_cooldown(key)
            state = "ready" if remaining == 0 else str(remaining)
            parts.append(f"{label} {state}")
        return " / ".join(parts)

    def hud_lines(self) -> list[str]:
        """Clean HUD text lines: run, supplies, status.

        Three lines only (same content at both text sizes; draw()
        spaces them for the active font). Everything that used to
        crowd the HUD lives where it belongs: settings states in
        the menu's MORE OPTIONS, equipped gear in the inventory
        overlay, full controls in the F1 help. Kept as data so
        tests can assert the wording headlessly.

        Line 1 — run: depth, difficulty, class, seed, foes left
        (HP is numeric in the minimap column, beside its bar).
        Line 2 — supplies: one compact count row, plus the F1
        help hint. Line 3 — status: active effects with turns
        remaining (pips beside counts), shrine tags, and the
        compact ability readiness; on death the share line stands
        alone here.
        """
        poison = get_status(self.player, "poison")
        regeneration = get_status(self.player, "regeneration")
        stun = get_status(self.player, "stun")
        frozen = get_status(self.player, "frozen")
        effects = []
        if self.tutorial_active:
            effects.append(
                f"TUTORIAL {step_number(self.tutorial_step)}/"
                f"{len(TUTORIAL_STEPS)}: {self.tutorial_prompt()} "
                "Esc skips."
            )
        if self.floor_event is not None:
            effects.append(self.floor_event.tag)
        # Duration pips ride beside every count: shape + text, so
        # remaining turns read at a glance in either palette. The
        # prose advice (which key cures what) lives in the help.
        if stun is not None:
            effects.append(
                f"STUNNED ({stun.turns_remaining} "
                f"{'turn' if stun.turns_remaining == 1 else 'turns'} "
                f"{pip_text(stun.turns_remaining)})"
            )
        if frozen is not None:
            effects.append(
                f"FROZEN ({frozen.turns_remaining} turns "
                f"{pip_text(frozen.turns_remaining)})"
            )
        if poison is not None:
            effects.append(
                f"POISONED ({poison.turns_remaining} turns "
                f"{pip_text(poison.turns_remaining)})"
            )
        if regeneration is not None:
            effects.append(
                f"REGENERATING (+{regeneration.healing_per_turn} HP/turn, "
                f"{regeneration.turns_remaining} turns "
                f"{pip_text(regeneration.turns_remaining)})"
            )
        if self.player.stun_immunity > 0 and stun is None and frozen is None:
            effects.append(
                f"STEADIED ({self.player.stun_immunity} "
                f"{'turn' if self.player.stun_immunity == 1 else 'turns'} "
                f"{pip_text(self.player.stun_immunity)})"
            )
        if self.smoke_turns > 0:
            word = "turn" if self.smoke_turns == 1 else "turns"
            effects.append(
                f"SMOKE ({self.smoke_turns} {word} "
                f"{pip_text(self.smoke_turns)})"
            )

        # An explored shrine is named in the HUD (ready vs spent) so
        # its state is never color/glyph alone; an unexplored shrine
        # is never hinted at.
        explored_shrines = [
            shrine for shrine in self.shrines
            if shrine.position in self.explored
        ]
        # One tag per kind present, healing first, so a ward shrine
        # never hides behind (or masquerades as) a healing shrine.
        for effect, label in (("heal", "SHRINE"), ("ward", "WARD")):
            kind = [s for s in explored_shrines if s.effect == effect]
            if not kind:
                continue
            ready = next((s for s in kind if not s.spent), None)
            shown = ready if ready is not None else kind[0]
            state = "READY" if ready is not None else "SPENT"
            effects.append(f"{label} {shown.glyph} {state}")
        if not self.player.is_alive:
            status_text = self.share_summary_line()
        else:
            status_text = "  ".join([*effects, self.ability_hud_text()])
        return [
            (
                f"Level {self.level} {self.difficulty_label} "
                f"{self.hero_class_label} "
                f"{'Daily seed' if self.daily else 'Seed'} {self.seed} "
                f"Foes: {sum(e.is_alive for e in self.enemies)}"
            ),
            (
                f"Heal {self.potion_count()}  "
                f"Regen {self.regeneration_potion_count()}  "
                f"Stun {self.stun_bomb_count()}  "
                f"Frost {self.frost_bomb_count()}  "
                f"Blink {self.blink_scroll_count()}  "
                f"Smoke {self.smoke_bomb_count()}  "
                f"Arrows {self.arrow_count()}  "
                f"Keys {self.key_count()}  "
                f"{self._key_text('help')} help"
            ),
            status_text,
        ]


def minimap_bar_stack(
    minimap: tuple[int, int, int, int], hud_top: int
) -> tuple[tuple[int, int, int, int], int, tuple[int, int, int, int]]:
    """Minimap-column bar geometry: (HP bar rect, XP label y, XP bar rect).

    Fixed offsets from the minimap panel's bottom edge, sized so
    the whole stack — HP bar, XP label (16px column font), XP
    bar — ends inside the HUD at BOTH text sizes. The large-text
    minimap is taller, which is exactly what used to push the
    XP bar past the HUD's bottom edge, where draw() silently
    skipped it; this geometry is regression-tested for both.
    """
    left, top, width, height = minimap
    bar_rect = (left, top + height + 6, width, 14)
    xp_label_y = bar_rect[1] + bar_rect[3] + 2
    xp_bar_rect = (left, xp_label_y + 17, width, 7)
    return bar_rect, xp_label_y, xp_bar_rect


def _draw_level_banner(
    screen: pygame.Surface,
    game: Game,
    *,
    palette: str,
    real_ms: int,
) -> None:
    """Paint the centered LEVEL UP / RANK UP banner (core/level_banner).

    Starts its clock on the first frame that paints it, fades over
    ~1s on the real clock, and clears itself when done. Painted
    over the board only — the HUD stays readable beneath it.
    """
    if game.level_banner is None:
        return
    if game.level_banner_started_ms is None:
        game.level_banner_started_ms = real_ms
    elapsed = real_ms - game.level_banner_started_ms
    if banner_done(elapsed):
        game.level_banner = None
        game.level_banner_started_ms = None
        return
    alpha = banner_alpha(elapsed)
    title, subtitle = game.level_banner
    title_font = pygame.font.SysFont(
        None, 48 if game.large_text else 40, bold=True
    )
    sub_font = pygame.font.SysFont(
        None, 26 if game.large_text else 22, bold=True
    )
    title_surf = title_font.render(
        title, True, semantic_color(palette, "xp")
    )
    sub_surf = sub_font.render(subtitle, True, (240, 240, 250))
    width = max(title_surf.get_width(), sub_surf.get_width()) + 56
    height = title_surf.get_height() + sub_surf.get_height() + 40
    panel = pygame.Surface((width, height), pygame.SRCALPHA)
    panel.fill((10, 8, 20, 215))
    pygame.draw.rect(
        panel, (*semantic_color(palette, "xp"), 255), panel.get_rect(), 2
    )
    panel.set_alpha(round(255 * alpha))
    board_center = (
        screen.get_width() // 2, (GRID_HEIGHT * TILE_SIZE) // 2
    )
    screen.blit(
        panel,
        (board_center[0] - width // 2, board_center[1] - height // 2),
    )
    for surf, dy in (
        (title_surf, board_center[1] - height // 2 + 14),
        (
            sub_surf,
            board_center[1] - height // 2 + 18 + title_surf.get_height(),
        ),
    ):
        surf.set_alpha(round(255 * alpha))
        screen.blit(
            surf, (board_center[0] - surf.get_width() // 2, dy)
        )


def draw(
    screen: pygame.Surface,
    game: Game,
    font: pygame.font.Font,
    renderer: str | None = None,
    palette: str | None = None,
    now_ms: int = 0,
) -> None:
    """Render one frame. ``renderer`` is "sprites" (default) or "shapes";

    when omitted, ``AETHERFALL_RENDERER`` decides. ``palette`` is
    "default", "colorblind", or "high_contrast"; when omitted, the
    game's palette
    decides. Sprite failures fall back to shapes per tile (see
    sprites.py), never crash the frame.

    Pseudo-3D depth (sprites only): extruded walls, beveled floors,
    drop shadows, depth-sorted entities, torch lighting with a
    vignette (``game.lighting``, F2), and sprite animation —
    idle bob, lunge/recoil, hit flash, floating numbers, death
    ghosts (``game.reduced_motion``, F3, stills it), plus (0.16.0)
    deterministic torch flicker with a warm tint near the hero,
    decorative wall torches with local light pools, and particle
    bursts on death/shrine use/descending, plus (0.19.0) smooth
    tile slides for hero/enemies, a brief board-only shake on hero
    damage, and capped floating combat numbers, plus (0.20.0)
    deterministic floor/wall texture variants, a pulsing glow under
    visible items/stairs/ready shrines, beveled UI panels, and an
    HP bar beside the numeric HP, plus (0.21.0) ambient occlusion
    darkening floors toward explored neighbouring walls and dust
    motes drifting in the torchlight (visible tiles only), and an
    enemy's first reveal materializes over ~200ms (fade/rise/scale
    plus a shape ring — circle, elite diamond, boss double octagon;
    reduced motion is instant, shapes keeps ring/fade/rise), and
    gliding fighters leave glow trails with dash afterimages
    (core/glow_trails.py; under entities/telegraphs, removed by
    reduced motion or effects intensity 0), the hero wears a
    verlet cloak ribbon that lags glides, streams on dashes, and
    sways at idle (core/cloak.py; reduced motion dampens it to a
    static drape, intensity 0 removes it), rooms are dressed
    with hash-placed rugs, wall banners, and pooled floor patches
    (core/room_decor.py; over tiles, under vignette/entities/
    telegraphs, explored-only, skipped by shapes/high-contrast),
    and visible wall torches/grates cast soft additive diagonal
    light shafts with dust motes inside (core/light_shafts.py;
    clipped at unseen/solid tiles, alpha scaled by effects
    intensity, stilled by reduced motion, absent in
    shapes/high-contrast), fighters cast dynamic soft
    shadows steered by the nearest visible torches/grates and
    the hero's torchlight (core/entity_shadows.py; boss/elite
    shadows scale up, geometry never flickers, intensity 0 /
    lighting off / shapes / high-contrast keep the classic
    fixed drop shadow), and visible steps leave fading
    footprint/scuff trails in the biome's ground material
    (core/footprints.py; boot/claw/dash-scuff silhouettes over
    tiles/decor, under vignette/entities/telegraphs, drawn only
    on currently visible tiles so unseen movement never shows,
    stepped fade under reduced motion, removed at intensity 0),
    and damp floor tiles pool into puddles/sheen by biome and
    depth, smearing hero/enemy/torch light downward as broken
    specular reflection streaks (core/wet_floor.py; visible
    floor only, markers stay dry, alpha scaled by effects
    intensity, shimmer stilled by reduced motion, absent in
    shapes/high-contrast), visible floor loot raises a
    rarity beam + tier-shaped ground ring with rising sparkle
    motes (core/loot_beams.py; height/shape encode tier, not
    color alone, over floor/decor under entities/telegraphs,
    intensity 0 removes it leaving the classic item glow,
    reduced motion stills it, shapes/high-contrast keep only
    the minimal ring outline), and taking the stairs plays a
    ~600ms iris descent transition with a depth/biome banner
    (core/floor_transition.py; reduced motion fades instead,
    effects intensity 0 cuts instantly, any keypress skips),
    and visible elites/bosses stand in a
    subtle pulsing ground aura — elite diamond, boss double
    octagon, vertex pips counting the tier (core/elite_aura.py;
    under entities/telegraphs, steady under reduced motion,
    removed by effects intensity 0, flat outline in shapes),
    and visible wall torches trail soft
    smoke wisps up the wall face (core/torch_smoke.py; visible
    torches only, alpha scaled by effects intensity, stilled by
    reduced motion, absent in shapes/high-contrast, below
    torches/entities/telegraphs/markers), and the unexplored
    dark beyond the walls holds two parallax layers of faint
    distant architecture shifting a few px against the hero
    (core/parallax.py; hash-placed, clipped to unexplored
    tiles so it never reveals layout or covers explored tiles,
    alpha scaled by effects intensity, static under reduced
    motion, absent in shapes/high-contrast).
    Visible torches, items, shrines, stairs, and magic
    spill wide soft bloom halos from cached
    radial sprites (core/bloom.py; visible sources only, alpha
    capped and scaled by effects intensity/brightness, pulse
    stilled by reduced motion, absent in shapes/high-contrast;
    the vignette feather is the smoothstep curve there too).
    ``now_ms`` is
    the animation clock; the main loop passes real ticks and tests
    pass fixed values, so a given frame renders deterministically.
    Lighting/animation are rendering-only: explored memory is never
    brightened, and telegraphs/markers/labels draw above the
    lighting. The shapes fallback keeps flat tiles and no lighting,
    but shares the slide/lunge/flash/floating numbers.
    """
    mode = resolve_renderer(renderer)
    palette = normalize_palette(palette if palette is not None else game.palette)
    color_target = semantic_color(palette, "target")
    color_boss = semantic_color(palette, "boss")
    sprites_mode = mode == RENDERER_SPRITES
    high_contrast = palette == PALETTE_HIGH_CONTRAST
    # High contrast suppresses torch falloff/vignette/grading so
    # readability never depends on lighting; F2 still controls the
    # other palettes exactly as before.
    lit = sprites_mode and game.lighting and not high_contrast
    # Hit-stop: render on the animation clock, which freezes for
    # 40-70ms (scaled by effects intensity) after an impactful
    # hit. Only this clock pauses — input and turns never wait.
    # Intensity 0 / reduced motion disables the freeze entirely.
    real_ms = now_ms
    intensity = effective_intensity(
        game.effects_intensity, reduced_motion=game.reduced_motion
    )
    now_ms = game.hit_stop.animation_ms(real_ms, enabled=intensity > 0)
    # Animation speed scales the same clock (50% slower, 150%
    # faster) with no jump when cycled; reduced motion stills the
    # motion itself inside the renderers at every speed.
    now_ms = game.animation_clock.animation_ms(now_ms, game.animation_speed)
    # Animation observer: baselines first, effects from HP/death
    # changes since the last frame. Unseen changes stay silent.
    impacts = game.visual_effects.observe(
        [(game.player, True, True)]
        + [
            (enemy, False, enemy.position in game.visible)
            for enemy in game.enemies
        ],
        now_ms,
        shrines=[
            (shrine, shrine.position in game.visible)
            for shrine in game.shrines
        ],
        reduced_motion=game.reduced_motion,
        biome_key=game.biome.key,
    )
    if impacts and intensity > 0:
        # One freeze per frame, sized by the hardest hit seen.
        game.hit_stop.trigger(
            real_ms,
            max(
                hitstop_duration_ms(
                    damage, killed=killed, intensity=intensity
                )
                for damage, _is_hero, killed in impacts
            ),
        )
    background = (0, 0, 0) if high_contrast else COLOR_BACKGROUND
    screen.fill(background)
    # Hero-damage shake shifts the board only: draw it to a scratch
    # surface and blit it offset, so the HUD/log/minimap (drawn
    # after, on ``screen``) never move or get obscured. No shake
    # (the common case) draws straight to the screen as before.
    shake = game.visual_effects.screen_shake(
        now_ms, reduced_motion=game.reduced_motion, intensity=intensity
    )
    board = screen
    if shake != (0, 0):
        board = pygame.Surface(screen.get_size())
        board.fill(background)
    # Torch light/vignette travel with the hero sprite's glide
    # instead of snapping to the logical tile a frame ahead of it
    # (exactly the logical tile at rest / under reduced motion).
    hero_x, hero_y = game.visual_effects.visual_position(
        game.player, now_ms, tile_size=TILE_SIZE,
        reduced_motion=game.reduced_motion,
    )
    # Decorative wall torches (own seed stream, decoration only):
    # never on a door tile, drawn only once explored, and their
    # light pools only brighten visible tiles near a visible
    # torch, so unseen layout is never revealed.
    door_tiles = {door.position for door in game.doors}
    wall_torches = [
        position
        for position in wall_torch_positions(game.grid, game._level_seed())
        if position not in door_tiles and position not in game.pillars
    ]
    visible_torches = [p for p in wall_torches if p in game.visible]
    # Decorative wall grates (own seed stream, decoration only):
    # never sharing a tile with a torch/door/pillar, drawn only
    # once explored, and their light shafts only while visible.
    wall_grates = [
        position
        for position in grate_positions(
            game.grid,
            game._level_seed(),
            exclude=set(wall_torches) | door_tiles | set(game.pillars),
        )
    ]
    # Dynamic entity shadows (core/entity_shadows.py): visible
    # wall torches/grates plus the hero's carried torchlight
    # steer each fighter's soft shadow. Only while lit (sprites,
    # lighting on, not high-contrast) — every other path keeps
    # the classic fixed drop shadow exactly. Visible sources
    # only, so a shadow can never mark unseen layout.
    shadow_lights = (
        [torch_light(position) for position in visible_torches]
        + [
            grate_light(position)
            for position in wall_grates
            if position in game.visible
        ]
        + [hero_light((hero_x, hero_y))]
        if lit
        else []
    )
    biome = game.biome  # once per frame, not once per tile
    for y, row in enumerate(game.grid):
        for x, tile_value in enumerate(row):
            visible = (x, y) in game.visible
            brightness = 1.0
            warmth = 0.0
            if lit and visible:
                hero_distance = ((x - hero_x) ** 2 + (y - hero_y) ** 2) ** 0.5
                brightness = torch_brightness(
                    hero_distance,
                    now_ms=now_ms,
                    reduced_motion=game.reduced_motion,
                    brightness_level=game.brightness,
                )
                warmth = torch_warmth(hero_distance)
                for torch_x, torch_y in visible_torches:
                    pool_distance = (
                        (x - torch_x) ** 2 + (y - torch_y) ** 2
                    ) ** 0.5
                    if pool_distance <= 3.5:
                        pool = torch_brightness(
                            pool_distance,
                            radius=3.5,
                            now_ms=now_ms + torch_x * 131 + torch_y * 57,
                            reduced_motion=game.reduced_motion,
                            brightness_level=game.brightness,
                        )
                        if pool > brightness:
                            brightness = pool
                            warmth = max(
                                warmth, torch_warmth(pool_distance, 3.5)
                            )
            draw_tile(
                board,
                x,
                y,
                tile_value,
                visible=visible,
                explored=(x, y) in game.explored,
                tile=TILE_SIZE,
                mode=mode,
                palette=palette,
                brightness=brightness,
                warmth=warmth,
                # Front face only above a known (explored) floor
                # tile, so extrusion never reveals unseen layout.
                biome=biome,
                # Real depth so hash-placed biome decals
                # (core/tile_texture.py) weather more as the
                # descent deepens; presentation only.
                depth=game.level,
                front_face=(
                    tile_value != FLOOR
                    and y + 1 < GRID_HEIGHT
                    and (x, y + 1) in game.explored
                    and game.grid[y + 1][x] == FLOOR
                ),
                # Ambient occlusion (0.21.0): floor darkens toward
                # neighbouring walls the player has already
                # explored — never toward an unseen wall, so the
                # shading cannot leak layout.
                ao=(
                    ao_edges(
                        north=(
                            y > 0
                            and (x, y - 1) in game.explored
                            and game.grid[y - 1][x] != FLOOR
                        ),
                        south=(
                            y + 1 < GRID_HEIGHT
                            and (x, y + 1) in game.explored
                            and game.grid[y + 1][x] != FLOOR
                        ),
                        west=(
                            x > 0
                            and (x - 1, y) in game.explored
                            and game.grid[y][x - 1] != FLOOR
                        ),
                        east=(
                            x + 1 < GRID_WIDTH
                            and (x + 1, y) in game.explored
                            and game.grid[y][x + 1] != FLOOR
                        ),
                    )
                    if tile_value == FLOOR and sprites_mode
                    else ()
                ),
            )
    if sprites_mode and not high_contrast and not game.tutorial_active:
        # Parallax backdrop (core/parallax.py): two layers of
        # faint distant architecture (arches/pillars/towers by
        # biome) standing in the unexplored dark beyond the
        # walls, shifting a few px against the hero's offset
        # from board centre — near layer more than far — so the
        # darkness has depth. Placement is hash-only (seed/
        # biome/slot, never the grid) and the renderer clips to
        # unexplored tiles, so it can never reveal layout or
        # paint over explored tiles/entities/telegraphs/markers.
        # Alpha follows effects intensity (0 removes it);
        # reduced motion zeroes the offset (static backdrop).
        # Drawn over the tiles but under the vignette/grade and
        # everything readable; the tutorial room stays bare.
        draw_parallax(
            board,
            resolve_parallax(
                GRID_WIDTH,
                GRID_HEIGHT,
                hero_x,
                hero_y,
                seed=game._level_seed(),
                biome_key=biome.key,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            ),
            tile=TILE_SIZE,
            mode=mode,
            palette=palette,
            biome_key=biome.key,
            explored=game.explored,
            board_width=GRID_WIDTH,
            board_height=GRID_HEIGHT,
        )
    if sprites_mode and not game.tutorial_active:
        # Room dressing (core/room_decor.py): rugs, wall banners,
        # and pooled floor patches, hash-placed from the level
        # seed — no RNG stream, no save field. Drawn over the
        # tiles but under the vignette/grade and everything
        # readable, explored-only and dimmed from memory, and
        # kept off stairs/shrines/doors/torches/existing decor,
        # so it can never obscure or be mistaken for a marker.
        # The guided tutorial room stays bare so the lesson reads
        # exactly as scripted.
        draw_room_decor(
            board,
            room_decor(
                game.grid,
                game.rooms,
                seed=game._level_seed(),
                biome_key=biome.key,
                depth=game.level,
                excluded=frozenset(
                    door_tiles
                    | set(wall_torches)
                    | set(game.decor)
                    | {game.stairs}
                    | {shrine.position for shrine in game.shrines}
                ),
            ),
            tile=TILE_SIZE,
            mode=mode,
            palette=palette,
            biome_key=biome.key,
            explored=game.explored,
            visible=game.visible,
        )
    # Footprint / scuff trails (core/footprints.py): fading boot
    # prints, enemy claw pads, and dash scuffs in the biome's
    # ground material (dust/moss/ash/frost/aether), over the
    # tiles and room dressing but under the vignette/grade,
    # torches, stairs, traps, doors, entities, and telegraphs,
    # so a print can never hide anything readable. Resolved only
    # for currently visible tiles — never from explored memory —
    # so a trail cannot report an enemy's passage through a room
    # the hero no longer watches. Raw intensity like the glow
    # trails; reduced motion steps the fade.
    draw_footprints(
        board,
        game.visual_effects.footprints(
            now_ms,
            visible=game.visible,
            intensity=game.effects_intensity,
            reduced_motion=game.reduced_motion,
        ),
        tile=TILE_SIZE, mode=mode, palette=palette,
    )
    if lit:
        # Vignette over tiles, under everything that must stay
        # readable (entities, telegraphs, markers, HUD).
        draw_vignette(
            board, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE, mode=mode,
            center=(
                round(hero_x * TILE_SIZE) + TILE_SIZE // 2,
                round(hero_y * TILE_SIZE) + TILE_SIZE // 2,
            ),
            radius=8 * TILE_SIZE,
            strength=vignette_strength(game.brightness),
        )
    if lit:
        # Per-biome atmosphere: a subtle color grade plus ambient
        # particles (dust/spores/embers/snow/aether), above the
        # tiles/vignette but below torches/entities/telegraphs/
        # markers. Only particles on visible tiles draw, so they
        # never mark unseen layout; reduced motion stills them.
        # The Stone Crypt grade is neutral and its particles are
        # the 0.21.0 dust motes unchanged.
        draw_color_grade(
            board, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE,
            color_grade(game.biome.key), mode=mode,
        )
        draw_ambient_particles(
            board,
            [
                particle
                for particle in ambient_particles(
                    game.biome.key,
                    now_ms,
                    game.player.position,
                    reduced_motion=game.reduced_motion,
                )
                if (int(particle[0]), int(particle[1])) in game.visible
            ],
            tile=TILE_SIZE, mode=mode,
        )
        # Volumetric light shafts (core/light_shafts.py): soft
        # additive diagonal beams with dust motes inside, from
        # visible wall torches (warm, shallow) and grates (cool,
        # steep), clipped at unseen/solid tiles so they never
        # reveal layout. Alpha follows the effects-intensity
        # setting (0 removes them); reduced motion stills the
        # flicker and mote drift. Below torches/entities/
        # telegraphs/markers, like the atmosphere layer.
        draw_light_shafts(
            board,
            resolve_light_shafts(
                wall_torches,
                wall_grates,
                game.grid,
                game.visible,
                now_ms,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            ),
            tile=TILE_SIZE, mode=mode, palette=palette,
        )
    if sprites_mode and not high_contrast and not game.tutorial_active:
        # Wet floor (core/wet_floor.py): hash-placed damp tiles
        # by biome/depth pooling into puddles/sheen, with broken
        # specular streaks where hero/enemy/torch light smears
        # across wet stone. Visible floor only and kept off
        # stairs/shrines/doors/traps/items/decor/pillars, so it
        # can never reveal layout or be mistaken for a marker;
        # alpha follows effects intensity (0 removes it) and
        # reduced motion stills the shimmer/ripple. Above tiles,
        # dressing, and light shafts; below torches, entities,
        # telegraphs, and markers. The tutorial room stays dry.
        damp = wet_tiles(
            game.grid,
            game.visible,
            biome_key=biome.key,
            depth=game.level,
            seed=game._level_seed(),
            excluded=frozenset(
                door_tiles
                | set(game.decor)
                | set(game.pillars)
                | {game.stairs}
                | {shrine.position for shrine in game.shrines}
                | {trap.position for trap in game.traps if trap.revealed}
                | {item.position for item in game.items}
            ),
            now_ms=now_ms,
            intensity=game.effects_intensity,
            reduced_motion=game.reduced_motion,
        )
        if damp:
            draw_wet_floor(
                board,
                damp,
                reflection_streaks(
                    [
                        (
                            "hero",
                            game.player.position,
                            fighter_color(
                                palette,
                                key=game.player.key,
                                default_color=game.player.color,
                                is_hero=True,
                            ),
                        )
                    ]
                    + [
                        ("torch", position, (255, 210, 140))
                        for position in visible_torches
                    ]
                    + [
                        (
                            "enemy",
                            enemy.position,
                            fighter_color(
                                palette,
                                key=enemy.key,
                                default_color=enemy.color,
                            ),
                        )
                        for enemy in game.enemies
                        if enemy.is_alive
                        and enemy.position in game.visible
                    ],
                    damp,
                    game.grid,
                    game.visible,
                    now_ms,
                    intensity=game.effects_intensity,
                    reduced_motion=game.reduced_motion,
                ),
                tile=TILE_SIZE, mode=mode, palette=palette,
            )
        # Torch smoke wisps (core/torch_smoke.py): soft puffs
        # rising and curling from visible wall torches up the
        # wall face; the plume's shape depends only on its
        # torch, so it reveals no layout above. Alpha follows
        # the effects-intensity setting (0 removes them);
        # reduced motion stills the plume. Below torches/
        # entities/telegraphs/markers, like the atmosphere.
        draw_torch_smoke(
            board,
            resolve_torch_smoke(
                wall_torches,
                game.visible,
                now_ms,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            ),
            tile=TILE_SIZE, mode=mode, palette=palette,
        )
    if sprites_mode and not high_contrast:
        # Bloom (core/bloom.py): wide soft additive halos around
        # visible torches/grates and the hero's carried light
        # (only while lit, like their pools/shafts), ready
        # shrines, stairs, items (magic kinds spill more), and
        # magic/elite/boss enemies — the outer falloff around
        # the tighter item glow below. Visible sources only, so
        # memory never blooms; alpha follows effects intensity
        # (0 removes it), reduced motion stills the pulse, and
        # the source cap keeps crowded floors bounded. Above
        # tiles/vignette/shafts/wet floor, below torches,
        # entities, telegraphs, and markers.
        bloom_sources = []
        if lit:
            bloom_sources += [
                BloomInput(
                    "torch", x + 0.5, y + 0.3, (255, 196, 110)
                )
                for x, y in visible_torches
            ]
            bloom_sources += [
                BloomInput(
                    "grate", x + 0.5, y + 0.3, (165, 210, 255)
                )
                for x, y in wall_grates
                if (x, y) in game.visible
            ]
            if game.player.is_alive:
                bloom_sources.append(BloomInput(
                    "hero", hero_x + 0.5, hero_y + 0.5,
                    (255, 210, 140),
                ))
        if game.stairs in game.visible:
            bloom_sources.append(BloomInput(
                "stairs", game.stairs[0] + 0.5, game.stairs[1] + 0.5,
                semantic_color(palette, "stairs"),
            ))
        bloom_sources += [
            BloomInput(
                "shrine",
                shrine.position[0] + 0.5, shrine.position[1] + 0.5,
                shrine_color(
                    palette, key=shrine.key,
                    default_color=shrine.color,
                ),
            )
            for shrine in game.shrines
            if not shrine.spent and shrine.position in game.visible
        ]
        bloom_sources += [
            BloomInput(
                "magic_item" if item.kind in MAGIC_ITEM_KINDS else "item",
                item.position[0] + 0.5, item.position[1] + 0.5,
                item_color(
                    palette, key=item.key, kind=item.kind,
                    default_color=item.color,
                ),
            )
            for item in game.items
            if item.position in game.visible
        ]
        bloom_sources += [
            BloomInput(
                "boss" if enemy.is_boss else "magic",
                enemy.position[0] + 0.5, enemy.position[1] + 0.5,
                fighter_color(
                    palette, key=enemy.key,
                    default_color=enemy.color,
                ),
            )
            for enemy in game.enemies
            if enemy.is_alive
            and enemy.position in game.visible
            and (
                enemy.is_boss
                or enemy.is_elite
                or enemy.key in MAGIC_ENEMY_KEYS
            )
        ]
        draw_bloom(
            board,
            resolve_bloom(
                bloom_sources,
                # The hero's own tile is always "visible" to the
                # resolver so the carried-light halo never drops
                # out mid-glide at a sight edge.
                game.visible | {game.player.position},
                now_ms,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
                brightness=game.brightness,
            ),
            tile=TILE_SIZE, mode=mode, palette=palette,
        )
    for torch_position in wall_torches:
        if torch_position in game.explored:
            draw_wall_torch(
                board, torch_position, font, tile=TILE_SIZE, mode=mode,
                dimmed=torch_position not in game.visible,
                palette=palette, now_ms=now_ms,
                reduced_motion=game.reduced_motion,
            )
    for grate_position in wall_grates:
        if grate_position in game.explored:
            draw_grate(
                board, grate_position, tile=TILE_SIZE, mode=mode,
                dimmed=grate_position not in game.visible,
                palette=palette,
            )
    if game.stairs in game.visible:
        # Glow only while visible (0.20.0): memory stairs stay
        # dimmed and unlit, so the glow never reveals layout.
        draw_glow(
            board, game.stairs, semantic_color(palette, "stairs"),
            tile=TILE_SIZE, mode=mode,
            strength=glow_pulse(
                now_ms, game.stairs[0] * 31 + game.stairs[1] * 17,
                reduced_motion=game.reduced_motion,
            ),
        )
    if game.stairs in game.explored:
        draw_stairs(
            board,
            game.stairs,
            font,
            tile=TILE_SIZE,
            mode=mode,
            dimmed=game.stairs not in game.visible,
            palette=palette,
        )
    for trap in game.traps:
        # Hidden traps draw nothing; revealed ones stay drawn from
        # memory (dimmed) once explored, like the stairs.
        if trap.revealed and trap.position in game.explored:
            draw_trap(
                board,
                trap,
                font,
                tile=TILE_SIZE,
                mode=mode,
                dimmed=trap.position not in game.visible,
                palette=palette,
            )
    for door in game.doors:
        if door.position in game.explored:
            draw_door(
                board, door, font, tile=TILE_SIZE, mode=mode,
                dimmed=door.position not in game.visible, palette=palette,
            )
    # Room variety: explored-only like doors/stairs, dimmed from
    # memory, so none of it ever reveals unseen layout.
    for position, kind in game.decor.items():
        if position in game.explored:
            draw_decor(
                board, position, kind, tile=TILE_SIZE, mode=mode,
                dimmed=position not in game.visible,
            )
    for position in game.vault_tiles:
        if position in game.explored:
            draw_vault_trim(
                board, position, tile=TILE_SIZE, mode=mode,
                dimmed=position not in game.visible,
            )
    for position in game.pillars:
        if position in game.explored:
            draw_pillar(
                board, position, font, tile=TILE_SIZE, mode=mode,
                dimmed=position not in game.visible, palette=palette,
            )
    # Depth-sorted entities: shrines, items, enemies, and the hero
    # draw back-to-front (by row, then column), so a fighter lower
    # on screen overlaps one above it — the pseudo-3D depth cue
    # that replaces a flat painter order. Explored shrines stay
    # drawn from memory (dimmed); items/enemies only when visible.
    def fighter_draw(fighter, is_hero):
        # Same slide/bob/lunge/flash in both renderers (0.19.0);
        # reduced motion zeroes the offsets inside fighter_offset.
        offset, flash = game.visual_effects.fighter_offset(
            fighter, now_ms, tile_size=TILE_SIZE,
            reduced_motion=game.reduced_motion, intensity=intensity,
        )
        shadow_offset = game.visual_effects.slide_offset(
            fighter, now_ms, tile_size=TILE_SIZE,
            reduced_motion=game.reduced_motion,
        )
        # Spawn-in reveal: only a currently visible enemy on its
        # first appearance has a state (never the hero, never
        # unseen, instant under reduced motion). Raw intensity
        # scales only its motes, like the death dissolve.
        spawn = None
        if not is_hero:
            spawn = game.visual_effects.spawn_state(
                fighter, now_ms,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            )
        if spawn is not None:
            # Rise into place: starts sunk below the tile centre.
            offset = (offset[0], offset[1] + spawn.y_offset_px)
        # Walk pose while gliding (per-species gait; None at rest
        # or under reduced motion) and boss-intro scale pulse.
        walk = game.visual_effects.walk_pose(
            fighter, now_ms, reduced_motion=game.reduced_motion)
        intro = None
        if not is_hero and fighter.is_boss:
            intro = game.visual_effects.boss_intro_state(
                fighter, now_ms,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            )
        base_scale = spawn.scale if spawn is not None else 1.0
        if intro is not None:
            base_scale *= intro.scale_pulse
        # Dynamic soft shadow from the visible light sources,
        # resolved at the drawn (glide) position so it swings
        # smoothly as the fighter slides past a torch. The hero's
        # own light never steers the hero's shadow. Intensity 0
        # resolves to None and the classic shadow draws instead.
        entity_shadow = None
        if shadow_lights:
            visual = game.visual_effects.visual_position(
                fighter, now_ms, tile_size=TILE_SIZE,
                reduced_motion=game.reduced_motion,
            )
            entity_shadow = resolve_entity_shadow(
                visual,
                [
                    light for light in shadow_lights
                    if not (is_hero and light.kind == "hero")
                ],
                now_ms,
                scale=shadow_scale(
                    is_boss=fighter.is_boss, is_elite=fighter.is_elite
                ),
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            )

        def draw_one():
            if spawn is not None:
                # Ring/motes on the ground under the fighter; the
                # ring follows the slide, not the bob/rise.
                draw_spawn_animation(
                    board, spawn, tile=TILE_SIZE, mode=mode,
                    palette=palette, offset=shadow_offset,
                )
            if entity_shadow is not None:
                # Under the sprite (and its markers/telegraphs),
                # travelling with the slide and fading/growing
                # with the spawn reveal, like the classic shadow.
                draw_entity_shadow(
                    board, fighter.position, entity_shadow,
                    tile=TILE_SIZE, mode=mode, palette=palette,
                    offset=shadow_offset,
                    alpha=spawn.alpha if spawn is not None else 255,
                    scale=base_scale,
                )
            draw_fighter(
                board, fighter, font, tile=TILE_SIZE, mode=mode,
                is_hero=is_hero, palette=palette, offset=offset,
                flash=flash, shadow_offset=shadow_offset,
                alpha=spawn.alpha if spawn is not None else 255,
                scale=base_scale * (walk.scale_x if walk else 1.0),
                scale_y=base_scale * (walk.scale_y if walk else 1.0),
                walk=walk,
                ground_shadow=entity_shadow is None,
                hero_class=game.hero_class if is_hero else DEFAULT_HERO_CLASS,
            )

        return draw_one

    # Item/shrine glows (0.20.0) under the entities, visible tiles
    # only; a spent shrine no longer glows, matching its dimmed
    # cracked sprite and the HUD READY/SPENT tag.
    for shrine in game.shrines:
        if not shrine.spent and shrine.position in game.visible:
            draw_glow(
                board, shrine.position,
                shrine_color(
                    palette, key=shrine.key, default_color=shrine.color
                ),
                tile=TILE_SIZE, mode=mode,
                strength=glow_pulse(
                    now_ms,
                    shrine.position[0] * 31 + shrine.position[1] * 17,
                    reduced_motion=game.reduced_motion,
                ),
            )
    # Loot rarity beams (core/loot_beams.py): a soft vertical
    # beam + tier-shaped ground ring + rising sparkles over
    # visible floor loot, taller/brighter for rarer finds, over
    # floor/decor but under entities/telegraphs. Raw intensity
    # (not the reduced-motion-zeroed one): intensity 0 removes
    # beams and the classic item glow below returns; reduced
    # motion keeps a static beam. Shapes/high-contrast collapse
    # to the minimal ring outline inside the renderer.
    loot_beams = resolve_loot_beams(
        game.items,
        game.visible,
        now_ms,
        intensity=game.effects_intensity,
        reduced_motion=game.reduced_motion,
    )
    draw_loot_beams(
        board, loot_beams, tile=TILE_SIZE, mode=mode, palette=palette,
    )
    if not loot_beams:
        for item in game.items:
            if item.position in game.visible:
                draw_glow(
                    board, item.position,
                    item_color(
                        palette, key=item.key, kind=item.kind,
                        default_color=item.color,
                    ),
                    tile=TILE_SIZE, mode=mode,
                    strength=glow_pulse(
                        now_ms,
                        item.position[0] * 31 + item.position[1] * 17,
                        reduced_motion=game.reduced_motion,
                    ),
                )
    # Movement glow trails + dash afterimages (core/glow_trails.py):
    # lag-sampled ghosts along each visible fighter's glide path,
    # above tiles/vignette/glows but below every entity, particle,
    # and telegraph, so they never hide a fighter or a marker.
    # Raw intensity like the dissolve/spawn motes; reduced motion
    # or intensity 0 resolves to no ghosts at all.
    draw_glow_trails(
        board,
        game.visual_effects.trails(
            now_ms,
            intensity=game.effects_intensity,
            reduced_motion=game.reduced_motion,
        ),
        tile=TILE_SIZE, mode=mode, palette=palette,
    )
    # Hero cloak cloth (core/cloak.py): verlet ribbon pinned at
    # the shoulders, lagging glides, streaming on a noted dash,
    # swaying at idle. Above trails but below every entity and
    # telegraph, so it never hides a fighter or marker; reduced
    # motion dampens it to a static drape, intensity 0 removes
    # it, and the hero sprite covers the shoulder pin.
    if game.player.is_alive:
        draw_hero_cloak(
            board,
            game.visual_effects.hero_cloak(
                game.player,
                now_ms,
                tile_size=TILE_SIZE,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            ),
            tile=TILE_SIZE, mode=mode, palette=palette,
            hero_class=game.hero_class,
        )
    # Elite/boss ground auras (core/elite_aura.py): a subtle
    # pulsing ring under each visible living elite (ground
    # diamond) and boss (double ground octagon) — shape, not
    # color alone, in both renderers. Above tiles/glows/trails/
    # cloak but below every entity and telegraph, travelling with
    # the glide; raw intensity like the shafts (0 removes it,
    # reduced motion holds a steady ring instead of deleting it),
    # and the resolver rings nothing unseen, dead, or normal.
    draw_elite_auras(
        board,
        resolve_auras(
            [
                (
                    enemy,
                    game.visual_effects.visual_position(
                        enemy, now_ms, tile_size=TILE_SIZE,
                        reduced_motion=game.reduced_motion,
                    ),
                )
                for enemy in game.enemies
            ],
            game.visible,
            now_ms,
            intensity=game.effects_intensity,
            reduced_motion=game.reduced_motion,
        ),
        tile=TILE_SIZE, mode=mode, palette=palette,
    )
    entities = []
    for shrine in game.shrines:
        if shrine.position in game.explored:
            entities.append((
                shrine.position[1], shrine.position[0], 0,
                lambda shrine=shrine: draw_shrine(
                    board, shrine, font, tile=TILE_SIZE, mode=mode,
                    dimmed=shrine.position not in game.visible,
                    palette=palette,
                ),
            ))
    for item in game.items:
        if item.position in game.visible:
            entities.append((
                item.position[1], item.position[0], 1,
                lambda item=item: draw_item(
                    board, item, font, tile=TILE_SIZE, mode=mode,
                    palette=palette,
                ),
            ))
    if (
        game.boss_chest is not None
        and not game.boss_chest["opened"]
        and game.boss_chest["position"] in game.explored
    ):
        chest_position = game.boss_chest["position"]
        entities.append((
            chest_position[1], chest_position[0], 1,
            lambda chest_position=chest_position: draw_chest(
                board, chest_position, font, tile=TILE_SIZE, mode=mode,
                dimmed=chest_position not in game.visible,
                palette=palette,
            ),
        ))
    # Fighters depth-sort by where they are drawn (glide position),
    # so crossing a row boundary mid-glide never pops the painter
    # order a frame before the sprite arrives.
    for enemy in game.enemies:
        if enemy.is_alive and enemy.position in game.visible:
            visual = game.visual_effects.visual_position(
                enemy, now_ms, tile_size=TILE_SIZE,
                reduced_motion=game.reduced_motion,
            )
            entities.append((visual[1], visual[0], 2, fighter_draw(enemy, False)))
    if game.player.is_alive:
        entities.append((hero_y, hero_x, 3, fighter_draw(game.player, True)))
    for _row, _col, _layer, draw_entity in sorted(
        entities, key=lambda entry: entry[:3]
    ):
        draw_entity()
    # Particle bursts above entities, below ghosts/floaters and
    # the target/boss/inspect markers, so they never hide a
    # telegraph, status marker, or floating number.
    if sprites_mode:
        draw_particles(
            board,
            game.visual_effects.particles(
                now_ms, reduced_motion=game.reduced_motion
            ),
            tile=TILE_SIZE, mode=mode, palette=palette,
        )
    # Death dissolves and floating numbers above the entities,
    # below the target/boss/inspect markers and telegraphs. The
    # silhouette breaks into blocks with chunk particles
    # (sprites) instead of a plain ghost fade, and enemies shed
    # biome motes (elite/boss ring included) over it; shapes /
    # high-contrast keep a fading tier outline, reduced motion a
    # short fade with static motes (core/death_dissolve.py,
    # death_dissolve_render.py). Visible tiles only.
    for dissolve in game.visual_effects.dissolves(
        now_ms,
        intensity=game.effects_intensity,
        reduced_motion=game.reduced_motion,
        visible=game.visible,
    ):
        draw_death_dissolve(
            board, dissolve, font, tile=TILE_SIZE, mode=mode,
            palette=palette, reduced_motion=game.reduced_motion,
        )
        draw_death_dissolve_motes(
            board, dissolve, tile=TILE_SIZE, mode=mode,
            palette=palette,
        )
    # Attack arcs/streaks and boss intros above entities and
    # dissolves, below floaters/telegraphs/markers. Arcs come
    # only from explicitly noted visible attacks; intros only
    # for a visible boss's first sighting (core/sprite_animation).
    for arc in game.visual_effects.attack_arcs(
        now_ms,
        intensity=game.effects_intensity,
        reduced_motion=game.reduced_motion,
    ):
        draw_attack_arc(
            board, arc, tile=TILE_SIZE, mode=mode, palette=palette)
    for intro in game.visual_effects.boss_intros(
        now_ms,
        intensity=game.effects_intensity,
        reduced_motion=game.reduced_motion,
    ):
        draw_boss_intro(
            board, intro, font, tile=TILE_SIZE, mode=mode,
            palette=palette)
    floater_font = (
        pygame.font.SysFont(None, 24, bold=True) if game.large_text else font
    )
    for position, text, heal, rise, alpha in game.visual_effects.floaters(
        now_ms, reduced_motion=game.reduced_motion
    ):
        draw_floater(
            board, position, text, floater_font, tile=TILE_SIZE, mode=mode,
            heal=heal, rise=rise, alpha=alpha, palette=palette,
        )
    # XP award floaters ("+10 XP", XP violet) rise from the slain
    # enemy's tile — the visible proof that leveling is working.
    for position, text, heal, rise, alpha in game.visual_effects.xp_floaters(
        now_ms, reduced_motion=game.reduced_motion
    ):
        draw_floater(
            board, position, text, floater_font, tile=TILE_SIZE, mode=mode,
            heal=heal, rise=rise, alpha=alpha, palette=palette, xp=True,
        )
    # Telegraph clarity overlay: dashed trajectory, corner
    # brackets, hatched hero danger zone, "!" plate + countdown
    # pips (see telegraph.py). Drawn above lighting, glow,
    # entities, particles, and floaters so it is never dimmed or
    # washed out; readable by shape/pattern, not color alone, in
    # both renderers and palettes.
    draw_telegraphs(
        board,
        [
            enemy.position
            for enemy in game.enemies
            if enemy.is_alive
            and enemy.aiming
            and enemy.position in game.visible
        ],
        game.player.position,
        font,
        tile=TILE_SIZE,
        palette=palette,
        now_ms=now_ms,
        reduced_motion=game.reduced_motion,
    )
    # Explosive-affix telegraph: hatched blast tiles, brackets on
    # the primed corpse, countdown pips for the fuse — same shape
    # language as the aim telegraph, drawn in the same pass.
    draw_explosion_telegraphs(
        board,
        [
            (enemy.position, enemy.affix_blast_radius, enemy.affix_fuse)
            for enemy in game.enemies
            if enemy.affix_fuse > 0 and enemy.position in game.visible
        ],
        game.visible,
        font,
        tile=TILE_SIZE,
        palette=palette,
        now_ms=now_ms,
        reduced_motion=game.reduced_motion,
    )

    def visual_center(fighter):
        # Markers ring the sprite where it is drawn (mid-glide
        # included), not the logical tile it is travelling to.
        vx, vy = game.visual_effects.visual_position(
            fighter, now_ms, tile_size=TILE_SIZE,
            reduced_motion=game.reduced_motion,
        )
        return (
            round(vx * TILE_SIZE) + TILE_SIZE // 2,
            round(vy * TILE_SIZE) + TILE_SIZE // 2,
        )

    target = game.selected_target
    if (
        game.targeting_mode
        and target is not None
        and target.is_alive
        and target.position in game.visible
    ):
        center = visual_center(target)
        # Crosshair plus text label: selection is never color alone.
        pygame.draw.circle(board, color_target, center, TILE_SIZE // 2, 2)
        pygame.draw.line(
            board, color_target, (center[0] - 14, center[1]), (center[0] - 6, center[1]), 2
        )
        pygame.draw.line(
            board, color_target, (center[0] + 6, center[1]), (center[0] + 14, center[1]), 2
        )
        pygame.draw.line(
            board, color_target, (center[0], center[1] - 14), (center[0], center[1] - 6), 2
        )
        pygame.draw.line(
            board, color_target, (center[0], center[1] + 6), (center[0], center[1] + 14), 2
        )
        label = font.render("TARGET", True, color_target)
        board.blit(
            label,
            (center[0] - label.get_width() // 2, max(0, center[1] - 34)),
        )
    inspected = game.inspected
    if (
        game.overlay == "inspect"
        and inspected is not None
        and inspected.is_alive
        and inspected.position in game.visible
    ):
        # Ring plus text label, like TARGET: never color alone, and
        # only ever on a currently visible enemy.
        center = visual_center(inspected)
        pygame.draw.circle(board, color_target, center, TILE_SIZE // 2, 2)
        label = font.render("INSPECT", True, color_target)
        board.blit(
            label,
            (center[0] - label.get_width() // 2, max(0, center[1] - 34)),
        )
    boss = game.living_boss()
    if boss is not None and boss.position in game.visible:
        center = visual_center(boss)
        pygame.draw.circle(board, color_boss, center, TILE_SIZE // 2, 3)
        label = font.render("BOSS", True, color_boss)
        board.blit(
            label,
            (center[0] - label.get_width() // 2, max(0, center[1] - 34)),
        )
    if game.player.is_alive and game.smoke_turns > 0:
        # Grey puffs ring the hero while smoke suppresses aim;
        # the HUD SMOKE tag names the turns, so the state is
        # never shape/color alone.
        center = visual_center(game.player)
        for dx, dy in ((-10, -8), (0, -12), (10, -8), (-11, 4), (11, 4)):
            pygame.draw.circle(
                board, (170, 175, 185),
                (center[0] + dx, center[1] + dy), 5, 2,
            )

    if board is not screen:
        # Shifted board region only; the HUD rect drawn next covers
        # any spill into the HUD strip.
        screen.blit(
            board,
            shake,
            area=(0, 0, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE),
        )

    # Low-health vignette (#45): board edges only, fixed to the
    # screen (shake-proof), under HUD/menus/overlays. Steady under
    # reduced motion; brackets + LOW HP plate carry it beyond color.
    if game.player.is_alive and not game.choosing_difficulty:
        draw_low_health_vignette(
            screen,
            GRID_WIDTH * TILE_SIZE,
            GRID_HEIGHT * TILE_SIZE,
            font,
            strength=low_hp_intensity(
                game.player.hp,
                game.player.max_hp,
                now_ms,
                reduced_motion=game.reduced_motion,
            ),
            palette=palette,
        )

    # Damage-direction chevrons: edge of board, fixed to the
    # screen like the vignette (shake-proof), above it so a hit
    # at low HP still points clearly, under HUD/menus/overlays.
    # Raw intensity (not the reduced-motion override): the
    # chevron is information, scaled with a floor and steady/
    # short under reduced motion (core/damage_direction.py).
    if not game.choosing_difficulty:
        draw_damage_direction(
            screen,
            game.visual_effects.damage_indicators(
                now_ms,
                board_size_px=(
                    GRID_WIDTH * TILE_SIZE,
                    GRID_HEIGHT * TILE_SIZE,
                ),
                tile_size=TILE_SIZE,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            ),
            palette=palette,
            mode=mode,
        )

    # Boss health bar + intro banner: top of the board, fixed to
    # the screen like the vignette, under HUD/menus/overlays.
    # Nothing shows until the boss is first seen on this floor
    # (core/boss_bar.py reveal contract); after that the bar
    # latches while the boss lives, showing name + HP only --
    # never a position. Real clock, so hit-stop cannot stall the
    # banner; reduced motion keeps it steady (no slide/fade).
    if game.player.is_alive and not game.choosing_difficulty:
        boss_view = game.boss_bar.observe(
            level=game.level,
            boss_key=boss.key if boss is not None else "",
            boss_name=boss.name if boss is not None else "",
            hp=boss.hp if boss is not None else 0,
            max_hp=boss.max_hp if boss is not None else 0,
            boss_visible=(
                boss is not None and boss.position in game.visible
            ),
            now_ms=real_ms,
            reduced_motion=game.reduced_motion,
        )
        draw_boss_bar(
            screen,
            GRID_WIDTH * TILE_SIZE,
            (
                pygame.font.SysFont(None, 24, bold=True)
                if game.large_text
                else font
            ),
            view=boss_view,
            palette=palette,
            large_text=game.large_text,
            low_hp_plate=is_low_health(
                game.player.hp, game.player.max_hp
            ),
        )

    hud_top = GRID_HEIGHT * TILE_SIZE
    # Large text: bigger bold font on a black panel (high contrast),
    # with the compact hud_lines layout; normal text is unchanged.
    hud_font = (
        pygame.font.SysFont(None, 24, bold=True) if game.large_text else font
    )
    hud_color = (
        (255, 255, 255) if game.large_text or high_contrast else COLOR_TEXT
    )
    pygame.draw.rect(
        screen,
        (0, 0, 0) if game.large_text or high_contrast else COLOR_HUD,
        (0, hud_top, GRID_WIDTH * TILE_SIZE, HUD_HEIGHT),
    )
    lines = game.hud_lines()
    target = game.selected_target
    if game.targeting_mode and target is not None and target.is_alive:
        shot_range = distance(game.player.position, target.position)
        target_text = (
            f"TARGET: {target.name} — {shot_range:.1f} tiles, "
            f"HP {target.hp}/{target.max_hp}   "
            f"{game._key_text('target')} cycle   "
            f"{game._key_text('shoot')} shoot   "
            f"{game._key_text('stun')} stun   "
            f"{game._key_text('frost')} frost   "
            f"{game._key_text('cancel')} cancel"
        )
    elif game.aiming_warning():
        # Intent warning outranks the control hint and the boss
        # line: a shot landing next turn is the urgent fact.
        target_text = (
            f"{game.aiming_warning()}  "
            f"({game._key_text('inspect')} inspect)"
        )
    elif boss is not None:
        target_text = (
            f"BOSS: {boss.name} — HP {boss.hp}/{boss.max_hp}. "
            "Stairs sealed until the boss falls."
        )
    else:
        # No default hint line: the controls live in the menu's
        # HOW TO PLAY and the F1 help. This row only appears while
        # aiming, when an enemy is aiming, or on a boss floor.
        target_text = None
    # Clean HUD layout: the three hud_lines, the contextual
    # target/warning row only when there is one, then the last
    # two log lines — well spaced, nothing else competes.
    line_step = 26 if game.large_text else 22
    for index, line in enumerate(lines):
        screen.blit(
            hud_font.render(line, True, hud_color),
            (8, hud_top + 6 + index * line_step),
        )
    if target_text is not None:
        screen.blit(
            hud_font.render(target_text, True, color_target),
            (8, hud_top + 6 + len(lines) * line_step + 6),
        )
    log_step = 26 if game.large_text else 20
    for index, message in enumerate(game.log[-2:]):
        screen.blit(
            hud_font.render(message, True, hud_color),
            (8, hud_top + HUD_HEIGHT - 8 - (2 - index) * log_step),
        )
    if sprites_mode:
        # Stone lip where the board meets the HUD (0.20.0).
        pygame.draw.line(
            screen, semantic_color(palette, "wall"),
            (0, hud_top), (GRID_WIDTH * TILE_SIZE - 1, hud_top), 2,
        )
    minimap = minimap_rect(
        GRID_WIDTH,
        GRID_HEIGHT,
        GRID_WIDTH * TILE_SIZE,
        hud_top,
        large_text=game.large_text,
    )
    draw_minimap(
        screen,
        game.grid,
        game.minimap_markers(),
        hud_font,
        rect=minimap,
        mode=mode,
        palette=palette,
        biome=game.biome,
        # Speed-scaled animation clock, like the rest of the
        # frame (hit-stop may hold it for a beat on a big hit).
        now_ms=now_ms,
        reduced_motion=game.reduced_motion,
        large_text=game.large_text,
    )
    # Minimap-column stack under the panel: HP bar (numeric HP
    # overlaid on the bar), XP label, XP bar — fixed geometry
    # from minimap_bar_stack(), sized so the XP bar is ALWAYS
    # inside the HUD at both text sizes (it used to fall off the
    # bottom in large-text mode and silently not draw).
    bar_rect, xp_label_y, xp_bar_rect = minimap_bar_stack(minimap, hud_top)
    # Backing patch so a long log line never runs under the bars.
    pygame.draw.rect(
        screen,
        (0, 0, 0) if game.large_text or high_contrast else COLOR_HUD,
        (
            bar_rect[0] - 4, bar_rect[1] - 4,
            bar_rect[2] + 10, hud_top + HUD_HEIGHT - bar_rect[1] + 4,
        ),
    )
    draw_hp_bar(
        screen, bar_rect,
        hp_bar_fraction(game.player.hp, game.player.max_hp),
        mode=mode, palette=palette,
    )
    column_font = pygame.font.SysFont(None, 16, bold=True)
    hp_label = column_font.render(
        f"HP {game.player.hp}/{game.player.max_hp}", True, (255, 255, 255)
    )
    hp_outline = column_font.render(
        f"HP {game.player.hp}/{game.player.max_hp}", True, (0, 0, 0)
    )
    hp_left = bar_rect[0] + (bar_rect[2] - hp_label.get_width()) // 2
    hp_top = bar_rect[1] + (bar_rect[3] - hp_label.get_height()) // 2
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        screen.blit(hp_outline, (hp_left + dx, hp_top + dy))
    screen.blit(hp_label, (hp_left, hp_top))
    xp_label_text = (
        f"Lv {game.hero_level} ({game.hero_rank()}) "
        f"XP {game.hero_xp}/{xp_to_next(game.hero_level)}"
    )
    xp_label = column_font.render(xp_label_text, True, hud_color)
    screen.blit(
        xp_label,
        (
            bar_rect[0] + (bar_rect[2] - xp_label.get_width()) // 2,
            xp_label_y,
        ),
    )
    draw_xp_bar(
        screen, xp_bar_rect,
        xp_fraction(game.hero_xp, game.hero_level),
        mode=mode, palette=palette,
    )
    if game.player.is_alive:
        # Re-arm the end-screen entrance for the next death.
        game._end_screen_started_ms = None
    if (
        not game.player.is_alive
        and not game.choosing_difficulty
        and game.overlay is None
    ):
        _draw_death_banner(
            screen, game, font, palette, mode=mode, now_ms=now_ms
        )
    if game.choosing_difficulty:
        _draw_difficulty_menu(
            screen, game, font, palette, mode=mode, now_ms=now_ms
        )
    if game.overlay is not None:
        # Overlays sit above the board and the difficulty menu.
        _draw_overlay(screen, game, font, palette, mode=mode)
    # Level-up banner over the board (under the descent
    # transition, which owns the screen while it runs).
    _draw_level_banner(screen, game, palette=palette, real_ms=real_ms)
    # Floor-descent transition (core/floor_transition.py): painted
    # last, over board/HUD/overlays, on the real clock so hit-stop
    # or animation speed can never stretch it past ~600ms. While
    # it closes, the old floor's snapshot is blitted back under
    # the darkness; opening reveals the live new floor beneath.
    if game.floor_transition is not None:
        transition = game.floor_transition
        transition.start(real_ms)
        hero_center = (
            game.player.position[0] * TILE_SIZE + TILE_SIZE // 2,
            game.player.position[1] * TILE_SIZE + TILE_SIZE // 2,
        )
        frame = transition.frame(
            real_ms,
            center=hero_center,
            width=screen.get_width(),
            height=screen.get_height(),
        )
        if frame.done:
            game.skip_floor_transition()
        else:
            if frame.show_snapshot and game._floor_snapshot is not None:
                screen.blit(game._floor_snapshot, (0, 0))
            draw_floor_transition(
                screen,
                transition,
                frame,
                center_px=hero_center,
                board_height=GRID_HEIGHT * TILE_SIZE,
                now_ms=real_ms,
                large_text=game.large_text,
                palette=palette,
            )
    elif (
        game.player.is_alive
        and not game.choosing_difficulty
        and game.overlay is None
        and game.player.position == game.stairs
    ):
        # Standing on the stairs: keep a snapshot of the board as
        # drawn, so a descend next keypress can iris-close over
        # this floor. Captured only here, never every frame.
        game._floor_snapshot = screen.subsurface(
            (0, 0, GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
        ).copy()
    elif game._floor_snapshot is not None:
        # Stepped off the stairs (or a menu opened): the snapshot
        # no longer matches what the hero would leave behind.
        game._floor_snapshot = None
    pygame.display.flip()


def overlay_panel_rect(
    lines: list[str], *, large_text: bool = False
) -> tuple[tuple[int, int, int, int], int]:
    """Panel rect + line spacing for an overlay, inside the grid area.

    Sized from the line count so the full inventory and the help
    text fit the window in both text modes (asserted in tests with
    real font metrics); large text gets a wider panel and the
    larger bold font, mirroring the difficulty menu.
    """
    width = 980 if large_text else 880
    spacing = 26 if large_text else 23
    height = 56 + len(lines) * spacing
    left = (GRID_WIDTH * TILE_SIZE - width) // 2
    top = max(12, (GRID_HEIGHT * TILE_SIZE - height) // 2)
    return (left, top, width, height), spacing


def _fit_overlay_line(
    font: pygame.font.Font, text: str, max_width: int
) -> str:
    """Truncate ``text`` with an ellipsis so it fits ``max_width``.

    Known lines fit by construction; this guards hand-edited data
    (a very long item name) from spilling off the panel.
    """
    if font.size(text)[0] <= max_width:
        return text
    while text and font.size(text + "…")[0] > max_width:
        text = text[:-1]
    return text + "…"


def _draw_overlay(
    screen: pygame.Surface, game: Game, font: pygame.font.Font,
    palette: str = PALETTE_DEFAULT, mode: str = RENDERER_SPRITES,
) -> None:
    """Overlay panel (inventory/help/inspect/records), title first.

    High contrast in large-text mode (bold white on black, like the
    HUD); the title uses the target color in both modes so the
    panel reads as UI, not dungeon.
    """
    lines = game.overlay_lines()
    if not lines:
        return
    if game.large_text:
        font = pygame.font.SysFont(None, 24, bold=True)
    (left, top, width, height), spacing = overlay_panel_rect(
        lines, large_text=game.large_text
    )
    color_target = semantic_color(palette, "target")
    high_contrast = palette == PALETTE_HIGH_CONTRAST
    background = (
        (0, 0, 0) if game.large_text or high_contrast else (18, 18, 30)
    )
    text_color = (
        (255, 255, 255) if game.large_text or high_contrast else COLOR_TEXT
    )
    draw_panel(
        screen, (left, top, width, height), background, color_target,
        mode=mode,
    )
    for index, text in enumerate(lines):
        color = color_target if index == 0 else text_color
        fitted = _fit_overlay_line(font, text, width - 48)
        screen.blit(
            font.render(fitted, True, color),
            (left + 24, top + 20 + index * spacing),
        )
        if index == 0 and len(lines) > 1:
            # Header rule: same panel language as menu/death.
            rule_y = top + 20 + spacing - 6
            pygame.draw.line(
                screen, color_target,
                (left + 24, rule_y), (left + width - 24, rule_y), 1,
            )


def _draw_death_banner(
    screen: pygame.Surface, game: Game, font: pygame.font.Font,
    palette: str = PALETTE_DEFAULT, mode: str = RENDERER_SPRITES,
    now_ms: int = 0,
) -> None:
    """Death screen: title, share line, restart footer hint.

    Text stays here (``death_banner_lines``); geometry is in
    ``core/menu.py``, entrance/emblem/ember math in
    ``core/end_screen.py``, and drawing in ``menu_render.py``,
    in the title screen's panel language. The share line is the
    middle line, untruncated at both text sizes for ordinary
    seeds. The entrance clock is stamped on first appearance
    (presentation only; restart input is never blocked).
    """
    started = game._end_screen_started_ms
    if started is None or now_ms < started:
        started = now_ms
        game._end_screen_started_ms = now_ms
    draw_death_screen(
        screen,
        game.death_banner_lines(),
        board_size=(GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE),
        text_color=(
            (255, 255, 255)
            if palette == PALETTE_HIGH_CONTRAST
            else COLOR_TEXT
        ),
        large_text=game.large_text,
        palette=palette,
        mode=mode,
        now_ms=now_ms,
        reduced_motion=game.reduced_motion,
        elapsed_ms=now_ms - started,
        intensity=game.effects_intensity,
    )


def _draw_difficulty_menu(
    screen: pygame.Surface, game: Game, font: pygame.font.Font,
    palette: str = PALETTE_DEFAULT, mode: str = RENDERER_SPRITES,
    now_ms: int = 0,
) -> None:
    """Run-start title screen: difficulty, records, seed entry.

    Text and input stay here; layout/animation math is in
    ``core/menu.py`` and drawing in ``menu_render.py``. The menu
    is a three-step flow (hero, difficulty, Enter) navigable with
    the arrow keys: the marked row is the one the cursor rests on
    (also named ``[selected]`` in its text), or the seed-entry
    row while typing a seed. 4/5/6 and 1/2/3 remain as shortcuts.
    The panel is laid out over the full window height, since the
    menu is modal and the HUD underneath it is not in play.
    """
    lines, option_rows, header_rows, selected_row = game._menu_build()
    draw_menu_title_screen(
        screen,
        lines,
        board_size=(
            GRID_WIDTH * TILE_SIZE,
            GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT,
        ),
        font=font,
        text_color=(
            (255, 255, 255)
            if palette == PALETTE_HIGH_CONTRAST
            else COLOR_TEXT
        ),
        large_text=game.large_text,
        palette=palette,
        mode=mode,
        now_ms=now_ms,
        reduced_motion=game.reduced_motion,
        option_rows=option_rows,
        selected_row=selected_row,
        header_rows=header_rows,
    )


def handle_key(
    key: int,
    game: Game,
    sounds: SoundBank | None = None,
) -> Game:
    """Dispatch one key press through the active keybindings.

    Returns the game to continue with (a fresh game on restart, the
    loaded game on load, otherwise the same object). While an
    overlay is open, its own key, another overlay key (switch),
    Esc, or the cancel key closes/switches it and every other key
    waits — except inspect, whose key cycles visible enemies
    instead of closing. Overlays are free actions and never spend
    a turn or waste a stunned/frozen recovery. While the
    difficulty menu is open, Up/Down move the highlight between
    the hero classes and difficulties (landing on a row selects
    it), Left/Right cycle within the current section, 4/5/6 pick
    the hero class, 1/2/3 start on a difficulty at once, and
    Enter/Esc start on the highlighted difficulty (Normal until
    the highlight moves), S opens seed entry (digits, Backspace, Enter to
    confirm, Esc to cancel), D sets the daily seed, C toggles
    the palette, T toggles
    large text, M toggles sound, F2 toggles torch lighting, F3
    toggles reduced motion, and I/L/P/F1 open the
    inventory/inspect/records/help overlays (the remapped overlay
    actions work too unless they collide with a fixed menu key);
    menu keys take precedence over bindings so a remapped action
    can never soft-lock run start. Remapped display/accessibility
    actions (palette, large text, mute, lighting, motion, effects,
    brightness, animation speed, log export, fullscreen) also work
    on the menu and in seed entry unless their key
    collides with a fixed menu key. The remaining fixed keys are
    deliberate anti-soft-lock fallbacks: 1/2/3 difficulty, 4/5/6
    class, S seed, D daily, digits/Backspace in seed entry, Esc,
    and **F11** fullscreen (also the remappable ``fullscreen``
    action's default). Fullscreen toggles in every state as a free
    action; the main loop applies the display mode change.
    """
    if game.level_banner is not None:
        # Level-up banner: any keypress dismisses it, but the key
        # is NOT consumed — the banner never blocks or eats input.
        game.level_banner = None
        game.level_banner_started_ms = None
    if game.floor_transition is not None:
        # Descent transition: any keypress skips it and is consumed
        # by the skip, so a key mashed while the screen is dark
        # can never also move the hero blind on the new floor. It
        # lasts at most ~600ms, so input is never blocked longer
        # than the animation; an already-finished transition (no
        # frame drawn since it ended) lets the key through.
        if game.floor_transition.is_done(pygame.time.get_ticks()):
            game.skip_floor_transition()
        else:
            game.skip_floor_transition()
            return game
    if key == pygame.K_F11 or action_for_key(game.keybindings, key) == "fullscreen":
        game.toggle_fullscreen()
        return game
    if game.overlay == "lore":
        # The intro/lore page is skippable with any key; it is
        # a free overlay and never spends a turn.
        game.close_overlay()
        return game
    if game.overlay is not None:
        action = action_for_key(game.keybindings, key)
        if key == pygame.K_ESCAPE or action == "cancel":
            game.close_overlay()
        elif game.overlay == "inspect" and (
            action == "inspect"
            or (game.choosing_difficulty and key == pygame.K_l)
        ):
            game.cycle_inspect()
        elif action in (
            "inventory", "help", "inspect", "records", "lore"
        ):
            game.toggle_overlay(action)
        elif game.choosing_difficulty and key == pygame.K_i:
            game.toggle_overlay("inventory")
        elif game.choosing_difficulty and key == pygame.K_l:
            game.toggle_overlay("inspect")
        elif game.choosing_difficulty and key == pygame.K_p:
            game.toggle_overlay("records")
        elif game.choosing_difficulty and key == pygame.K_F1:
            game.toggle_overlay("help")
        return game
    if game.choosing_difficulty:
        if game.entering_seed:
            seed_action = action_for_key(game.keybindings, key)
            if seed_action == "animation_speed":
                game.cycle_animation_speed()
                return game
            if seed_action == "export_log":
                game.export_log_to_file()
                return game
            if key == pygame.K_F1:
                game.toggle_overlay("help")
                return game
            if key == pygame.K_i:
                game.toggle_overlay("inventory")
                return game
            if key == pygame.K_l:
                game.toggle_overlay("inspect")
                return game
            if key == pygame.K_p:
                game.toggle_overlay("records")
                return game
            if key == pygame.K_F7:
                game.toggle_overlay("lore")
                return game
            digit_keys = {
                pygame.K_0: "0", pygame.K_1: "1", pygame.K_2: "2",
                pygame.K_3: "3", pygame.K_4: "4", pygame.K_5: "5",
                pygame.K_6: "6", pygame.K_7: "7", pygame.K_8: "8",
                pygame.K_9: "9", pygame.K_KP0: "0", pygame.K_KP1: "1",
                pygame.K_KP2: "2", pygame.K_KP3: "3", pygame.K_KP4: "4",
                pygame.K_KP5: "5", pygame.K_KP6: "6", pygame.K_KP7: "7",
                pygame.K_KP8: "8", pygame.K_KP9: "9",
            }
            if key in digit_keys and len(game.seed_entry) < 10:
                game.seed_entry += digit_keys[key]
            elif key == pygame.K_BACKSPACE:
                game.seed_entry = game.seed_entry[:-1]
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER) or (
                seed_action == "descend" and key not in digit_keys
            ):
                game.enter_seed(game.seed_entry)
            elif key == pygame.K_ESCAPE or seed_action == "cancel":
                game.entering_seed = False
                game.seed_entry = ""
            return game
        menu_keys = {pygame.K_1: "story", pygame.K_2: "normal", pygame.K_3: "hard"}
        class_keys = {
            pygame.K_4: "wanderer",
            pygame.K_5: "warden",
            pygame.K_6: "pyromancer",
        }
        fixed_menu_keys = {
            *menu_keys, *class_keys, pygame.K_s, pygame.K_d,
            pygame.K_0,
            pygame.K_c, pygame.K_t,
            pygame.K_m, pygame.K_F2, pygame.K_F3, pygame.K_F4,
            pygame.K_F6, pygame.K_F7,
            pygame.K_F6, pygame.K_F10, pygame.K_F12,
            pygame.K_RETURN, pygame.K_KP_ENTER,
            pygame.K_ESCAPE,
        }
        menu_action = action_for_key(game.keybindings, key)
        if key in (pygame.K_UP, pygame.K_KP8):
            game.menu_move_cursor(-1)
        elif key in (pygame.K_DOWN, pygame.K_KP2):
            game.menu_move_cursor(1)
        elif key in (pygame.K_LEFT, pygame.K_KP4):
            game.menu_adjust(-1)
        elif key in (pygame.K_RIGHT, pygame.K_KP6):
            game.menu_adjust(1)
        elif key == pygame.K_F1 or (
            menu_action == "help" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("help")
        elif key == pygame.K_i or (
            menu_action == "inventory" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("inventory")
        elif key == pygame.K_l or (
            menu_action == "inspect" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("inspect")
        elif key == pygame.K_p or (
            menu_action == "records" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("records")
        elif menu_action == "palette" and key not in fixed_menu_keys:
            game.toggle_palette()
        elif menu_action == "large_text" and key not in fixed_menu_keys:
            game.toggle_large_text()
        elif menu_action == "mute" and key not in fixed_menu_keys:
            game.toggle_mute()
        elif menu_action == "lighting" and key not in fixed_menu_keys:
            game.toggle_lighting()
        elif menu_action == "reduced_motion" and key not in fixed_menu_keys:
            game.toggle_reduced_motion()
        elif menu_action == "effects_intensity" and key not in fixed_menu_keys:
            game.cycle_effects_intensity()
        elif menu_action == "brightness" and key not in fixed_menu_keys:
            game.cycle_brightness()
        elif key == pygame.K_F10 or (
            menu_action == "animation_speed" and key not in fixed_menu_keys
        ):
            game.cycle_animation_speed()
        elif key == pygame.K_F12 or (
            menu_action == "export_log" and key not in fixed_menu_keys
        ):
            game.export_log_to_file()
        elif key in class_keys:
            game.choose_hero_class(class_keys[key])
        elif key in menu_keys:
            game.choose_difficulty(menu_keys[key])
        elif key == pygame.K_s:
            game.entering_seed = True
            game.seed_entry = ""
        elif key == pygame.K_d:
            # Fixed menu key: D is move_right in game, but menu
            # keys take precedence while the menu is open.
            game.start_daily()
        elif key == pygame.K_0:
            # Fixed menu key: guided tutorial (first launch starts
            # it automatically; 0 replays it any time).
            game.start_tutorial()
        elif key == pygame.K_c:
            game.toggle_palette()
        elif key == pygame.K_t:
            game.toggle_large_text()
        elif key == pygame.K_m:
            game.toggle_mute()
        elif key == pygame.K_F2:
            game.toggle_lighting()
        elif key == pygame.K_F3:
            game.toggle_reduced_motion()
        elif key == pygame.K_F4:
            game.cycle_effects_intensity()
        elif key == pygame.K_F6:
            game.cycle_brightness()
        elif key == pygame.K_F7 or (
            menu_action == "lore" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("lore")
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE):
            game.choose_difficulty(game.menu_difficulty)
        return game
    action = action_for_key(game.keybindings, key)
    if game.dash_mode:
        # Dash aiming: a direction dashes, cancel/dash backs out,
        # every other key waits (like an overlay) so a stray press
        # cannot spend the turn the dash was meant to save.
        if action in MOVE_DELTAS:
            dx, dy = MOVE_DELTAS[action]
            game.dash(dx, dy)
        elif action in ("cancel", "dash"):
            game.cancel_dash()
        return game
    if (
        game.tutorial_active
        and not game.targeting_mode
        and (key == pygame.K_ESCAPE or action == "cancel")
    ):
        # Esc skips the lesson (targeting cancel still wins while
        # aiming, so Esc never yanks a player out mid-target).
        game.skip_tutorial()
        return game
    if action is None:
        return game
    if action in MOVE_DELTAS:
        dx, dy = MOVE_DELTAS[action]
        game.player_move(dx, dy)
    elif action == "target":
        game.cycle_target()
    elif action == "cancel":
        game.cancel_targeting()
    elif action == "heal":
        game.use_potion()
    elif action == "regen":
        game.use_regeneration_potion()
    elif action == "blink":
        game.use_blink_scroll()
    elif action == "smoke":
        game.use_smoke_bomb()
    elif action == "dash":
        game.begin_dash()
    elif action == "whirlwind":
        game.whirlwind()
    elif action == "palette":
        game.toggle_palette()
    elif action == "large_text":
        game.toggle_large_text()
    elif action == "mute":
        game.toggle_mute()
    elif action == "lighting":
        game.toggle_lighting()
    elif action == "reduced_motion":
        game.toggle_reduced_motion()
    elif action == "effects_intensity":
        game.cycle_effects_intensity()
    elif action == "brightness":
        game.cycle_brightness()
    elif action == "animation_speed":
        game.cycle_animation_speed()
    elif action == "export_log":
        game.export_log_to_file()
    elif action in (
        "inventory", "help", "inspect", "records", "lore"
    ):
        game.toggle_overlay(action)
    elif action == "frost":
        game.throw_frost_bomb()
    elif action == "shoot":
        game.shoot()
    elif action == "stun":
        game.throw_stun_bomb()
    elif action == "wait":
        game.wait()
    elif action == "descend":
        game.descend()
    elif action == "save":
        try:
            game.save_to_file()
            game.log.append("Game saved.")
        except OSError as error:
            game.log.append(f"Could not save: {error.strerror or error}")
    elif action == "load":
        try:
            loaded = Game.load_from_file()
            loaded.keybindings = dict(game.keybindings)
            loaded.palette = game.palette
            loaded.palette_path = game.palette_path
            loaded.large_text = game.large_text
            loaded.muted = game.muted
            loaded.fullscreen = game.fullscreen
            loaded.lighting = game.lighting
            loaded.reduced_motion = game.reduced_motion
            loaded.effects_intensity = game.effects_intensity
            loaded.brightness = game.brightness
            loaded.lore = game.lore
            loaded.lang = game.lang
            loaded.animation_speed = game.animation_speed
            loaded.log_export_path = game.log_export_path
            loaded.records_path = game.records_path
            loaded.records = dict(game.records)
            loaded.class_records = {
                difficulty: dict(per_class)
                for difficulty, per_class in game.class_records.items()
            }
            loaded.history_path = game.history_path
            loaded.history = list(game.history)
            loaded.sounds = sounds
            if sounds is not None:
                sounds.set_muted(game.muted)
            loaded.log.append("Game loaded.")
            return loaded
        except (SaveError, OSError) as error:
            game.log.append(f"Could not load: {error}")
    elif action == "restart":
        fresh = Game(
            seed=random_seed(),
            difficulty=game.difficulty,
            hero_class=game.hero_class,
            keybindings=game.keybindings,
            choosing_difficulty=True,
            records_path=game.records_path,
            palette=game.palette,
            palette_path=game.palette_path,
            large_text=game.large_text,
            muted=game.muted,
            history_path=game.history_path,
            fullscreen=game.fullscreen,
            lighting=game.lighting,
            reduced_motion=game.reduced_motion,
            effects_intensity=game.effects_intensity,
            brightness=game.brightness,
            lore=game.lore,
            lang=game.lang,
            animation_speed=game.animation_speed,
            log_export_path=game.log_export_path,
        )
        # Keep the in-memory history too: it may hold a run whose
        # history write failed, which a reload would lose.
        fresh.history = list(game.history)
        fresh.class_records = {
            difficulty: dict(per_class)
            for difficulty, per_class in game.class_records.items()
        }
        fresh.sounds = sounds
        if sounds is not None:
            sounds.set_muted(game.muted)
        return fresh
    return game


def parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Command-line options; ``--seed`` takes text so an invalid seed
    can be rejected with a readable message (and a random seed used)
    instead of an argparse error exit."""
    parser = argparse.ArgumentParser(
        prog="aetherfall",
        description="A data-driven, turn-based tactical roguelite.",
    )
    parser.add_argument(
        "--seed",
        metavar="SEED",
        default=None,
        help=(
            "run seed (whole number, 0 to 2147483647); the same seed "
            "and difficulty reproduce the same dungeon. Invalid seeds "
            "are rejected and a random seed is used instead."
        ),
    )
    parser.add_argument(
        "--daily",
        action="store_true",
        help=(
            "start today's daily run: the seed is today's date as "
            "YYYYMMDD, the same for everyone today (pressing D on "
            "the difficulty menu does the same). Overrides --seed."
        ),
    )
    parser.add_argument(
        "--palette",
        choices=PALETTES,
        default=None,
        help=(
            "color palette: 'default', 'colorblind' (colorblind-"
            "friendly), or 'high_contrast' (black/white with bright "
            "markers; torch falloff suppressed). Overrides the saved "
            "preference and is saved for future launches. Pressing "
            "C in game cycles palettes too."
        ),
    )
    parser.add_argument(
        "--large-text",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "large-text high-contrast HUD/log. Overrides the saved "
            "preference and is saved for future launches; "
            "--no-large-text turns it off. Pressing T in game "
            "toggles too."
        ),
    )
    parser.add_argument(
        "--mute",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "mute the procedural sound effects. Overrides the saved "
            "preference and is saved for future launches; --no-mute "
            "turns sound back on. Pressing M in game toggles too."
        ),
    )
    parser.add_argument(
        "--fullscreen",
        dest="fullscreen",
        action="store_true",
        default=None,
        help=(
            "start fullscreen (the logical window size is scaled, "
            "so layout is unchanged). Overrides the saved preference "
            "and is saved for future launches; --windowed starts "
            "windowed. Pressing F11 in game toggles too."
        ),
    )
    parser.add_argument(
        "--windowed",
        "--no-fullscreen",
        dest="fullscreen",
        action="store_false",
        default=argparse.SUPPRESS,
        help="start windowed; see --fullscreen.",
    )
    parser.add_argument(
        "--lighting",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "torch lighting and vignette in the sprites renderer. "
            "Overrides the saved preference and is saved for future "
            "launches; --no-lighting turns it off. Pressing F2 in "
            "game toggles too."
        ),
    )
    parser.add_argument(
        "--reduced-motion",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "reduced motion: still the sprite animation (idle bob, "
            "lunges, floating numbers). Overrides the saved "
            "preference and is saved for future launches; "
            "--no-reduced-motion restores full animation. Pressing "
            "F3 in game toggles too."
        ),
    )
    parser.add_argument(
        "--effects-intensity",
        type=int,
        choices=(0, 50, 100),
        default=None,
        metavar="{0,50,100}",
        help=(
            "effects intensity percent: scales the board shake, "
            "hit flash, and hit-stop freeze. Overrides the saved "
            "preference and is saved for future launches; reduced "
            "motion overrides it to 0. Pressing F4 in game cycles "
            "100/50/0 too."
        ),
    )
    parser.add_argument(
        "--brightness",
        choices=BRIGHTNESS_LEVELS,
        default=None,
        help=(
            "brightness/gamma level for torch lighting and the "
            "vignette (dim, normal, bright, vivid). Overrides the "
            "saved preference and is saved for future launches. "
            "Pressing F6 in game cycles levels too. A minimum "
            "ambient floor keeps visible threats readable at "
            "every level."
        ),
    )
    parser.add_argument(
        "--lore",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "lore/flavor text: intro page (any key skips), biome "
            "lines, boss taunts, item flavor, death epitaphs. "
            "Overrides the saved preference and is saved for "
            "future launches; --no-lore silences it. F7 reads "
            "the lore page in game."
        ),
    )
    parser.add_argument(
        "--lang",
        choices=LANGUAGES,
        default=None,
        help=(
            "lore language: 'en' or 'pt' (pt-BR). Overrides the "
            "saved preference and is saved for future launches."
        ),
    )
    parser.add_argument(
        "--animation-speed",
        type=int,
        choices=ANIMATION_SPEEDS,
        default=None,
        metavar="{50,100,150}",
        help=(
            "animation speed percent for slides/bob/particles/"
            "floaters. Overrides the saved preference and is saved "
            "for future launches; input and turns never wait on "
            "animation, and reduced motion still stills motion. "
            "Pressing F10 in game cycles 100/50/150 too."
        ),
    )
    parser.add_argument(
        "--log-export-path",
        metavar="PATH",
        default=None,
        help=(
            "where the plain-text log export (F12 in game) is "
            "written; defaults to ~/.aetherfall/log-export.txt "
            "or $AETHERFALL_LOG_EXPORT."
        ),
    )
    parser.add_argument(
        "--tutorial",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "guided tutorial floor (move/attack/bow/potion/"
            "descend; Esc skips). It starts automatically on "
            "first launch only; --tutorial replays it, "
            "--no-tutorial suppresses the first-launch lesson. "
            "Pressing 0 on the menu also starts it."
        ),
    )
    parser.add_argument(
        "--class",
        dest="hero_class",
        choices=HERO_CLASS_ORDER,
        default=None,
        help=(
            "hero class selected on the run-start menu (wanderer, "
            "warden, or pyromancer). Pressing 4/5/6 on the menu "
            "changes it before the run starts."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"aetherfall {__version__}"
    )
    return parser.parse_args(argv)


def launch_seed(
    args: argparse.Namespace, on: date | None = None
) -> tuple[int, str | None, bool]:
    """Resolve launch flags to ``(seed, seed_message, daily)``.

    ``--daily`` wins over ``--seed`` (documented in ``--help``);
    otherwise the entered/random seed rules apply unchanged.
    """
    if getattr(args, "daily", False):
        return daily_seed(on), None, True
    seed, seed_message = resolve_seed(args.seed)
    return seed, seed_message, False


def should_auto_tutorial(
    args: argparse.Namespace, tutorial_seen: bool
) -> bool:
    """Whether this launch opens in the guided tutorial.

    An explicit ``--tutorial``/``--no-tutorial`` always wins.
    Otherwise the lesson auto-starts on first launch only, and
    never hijacks an explicit ``--seed``/``--daily`` run.
    """
    explicit = getattr(args, "tutorial", None)
    if explicit is not None:
        return bool(explicit)
    if tutorial_seen or getattr(args, "daily", False):
        return False
    return getattr(args, "seed", None) is None


def display_flags(fullscreen: bool) -> int:
    """pygame display flags for a mode; always SCALED.

    ``pygame.SCALED`` keeps the logical size at the windowed size
    and scales it to the display in fullscreen, so HUD, overlays,
    and the minimap render identically in both modes and toggling
    never needs a layout change.
    """
    flags = pygame.SCALED
    if fullscreen:
        flags |= pygame.FULLSCREEN
    return flags


def apply_display_mode(fullscreen: bool) -> pygame.Surface:
    """(Re)create the display surface in the requested mode."""
    return pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT),
        display_flags(fullscreen),
    )


def main(argv: list[str] | None = None) -> None:
    args = parse_cli_args(argv)
    seed, seed_message, daily = launch_seed(args)
    keybindings, binding_errors = load_keybindings()
    settings_path = default_settings_path()
    # --palette wins over the saved preference and becomes the new
    # saved preference; without it, the saved preference (or the
    # default palette) applies. C toggles and persists either way.
    palette = args.palette or load_palette_preference(settings_path)
    if args.palette is not None:
        save_palette_preference(palette, settings_path)
    large_text = (
        args.large_text
        if args.large_text is not None
        else load_large_text_preference(settings_path)
    )
    if args.large_text is not None:
        save_large_text_preference(large_text, settings_path)
    muted = (
        args.mute
        if args.mute is not None
        else load_muted_preference(settings_path)
    )
    if args.mute is not None:
        save_muted_preference(muted, settings_path)
    fullscreen = (
        args.fullscreen
        if args.fullscreen is not None
        else load_fullscreen_preference(settings_path)
    )
    if args.fullscreen is not None:
        save_fullscreen_preference(fullscreen, settings_path)
    lighting = (
        args.lighting
        if args.lighting is not None
        else load_lighting_preference(settings_path)
    )
    if args.lighting is not None:
        save_lighting_preference(lighting, settings_path)
    reduced_motion = (
        args.reduced_motion
        if args.reduced_motion is not None
        else load_reduced_motion_preference(settings_path)
    )
    if args.reduced_motion is not None:
        save_reduced_motion_preference(reduced_motion, settings_path)
    effects_intensity = (
        args.effects_intensity
        if args.effects_intensity is not None
        else load_effects_intensity_preference(settings_path)
    )
    if args.effects_intensity is not None:
        save_effects_intensity_preference(effects_intensity, settings_path)
    brightness = (
        args.brightness
        if args.brightness is not None
        else load_brightness_preference(settings_path)
    )
    if args.brightness is not None:
        save_brightness_preference(brightness, settings_path)
    lore = (
        args.lore
        if args.lore is not None
        else load_lore_preference(settings_path)
    )
    if args.lore is not None:
        save_lore_preference(lore, settings_path)
    lang = args.lang or load_language_preference(settings_path)
    if args.lang is not None:
        save_language_preference(lang, settings_path)
    animation_speed = (
        args.animation_speed
        if args.animation_speed is not None
        else load_animation_speed_preference(settings_path)
    )
    if args.animation_speed is not None:
        save_animation_speed_preference(animation_speed, settings_path)
    pygame.init()
    screen = apply_display_mode(fullscreen)
    pygame.display.set_caption("Aetherfall")
    font = pygame.font.SysFont(None, 20)
    clock = pygame.time.Clock()
    sounds = SoundBank(muted=muted)
    tutorial = should_auto_tutorial(
        args, load_tutorial_seen_preference(settings_path)
    )
    game = Game(
        seed=seed,
        hero_class=args.hero_class or DEFAULT_HERO_CLASS,
        keybindings=keybindings,
        choosing_difficulty=not tutorial,
        tutorial=tutorial,
        seed_message=seed_message,
        records_path=default_records_path(),
        palette=palette,
        palette_path=settings_path,
        large_text=large_text,
        muted=muted,
        history_path=default_history_path(),
        daily=daily,
        fullscreen=fullscreen,
        lighting=lighting,
        reduced_motion=reduced_motion,
        effects_intensity=effects_intensity,
        brightness=brightness,
        lore=lore,
        lang=lang,
        # The tutorial is the first-launch introduction; the lore
        # page would only bury its first prompt.
        show_intro=not tutorial,
        animation_speed=animation_speed,
        log_export_path=(
            Path(args.log_export_path)
            if args.log_export_path
            else default_log_export_path()
        ),
    )
    game.sounds = sounds
    for error in binding_errors:
        game.log.append(f"Keybindings: {error}")

    running = True
    applied_fullscreen = game.fullscreen
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                game = handle_key(event.key, game, sounds)
                if game.fullscreen != applied_fullscreen:
                    # F11 toggled the state; apply the mode without
                    # restarting the run. SCALED keeps the logical
                    # size, so nothing re-layouts.
                    try:
                        screen = apply_display_mode(game.fullscreen)
                        applied_fullscreen = game.fullscreen
                    except pygame.error as error:
                        game.fullscreen = applied_fullscreen
                        screen = apply_display_mode(applied_fullscreen)
                        game.log.append(
                            f"Could not switch display mode: {error}"
                        )
        draw(screen, game, font, now_ms=pygame.time.get_ticks())
        clock.tick(30)

    pygame.quit()


if __name__ == "__main__":
    main()
