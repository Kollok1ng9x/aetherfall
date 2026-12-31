"""Aetherfall game loop (pygame-ce front end over the headless core)."""

from __future__ import annotations

import argparse
import asyncio
import functools
import json
import os
import random
import sys
import textwrap
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import pygame

from aetherfall import __version__
from aetherfall.ambient_render import (
    draw_ambient_particles,
    draw_color_grade,
)
from aetherfall.bloom_render import draw_bloom
from aetherfall.boss_bar_render import draw_boss_bar
from aetherfall.boss_intro_render import draw_boss_intro_cinematic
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
    text_spacing_metrics,
)
from aetherfall.core.achievement_platform import (
    export_json,
    load_achievement_state,
    write_export,
)
from aetherfall.core.achievements import (
    ACHIEVEMENTS,
    AchievementState,
    load_achievements,
    save_achievements,
    unlock_message,
)
from aetherfall.core.achievements_wave2 import (
    ACHIEVEMENTS_WAVE2,
    Wave2State,
    load_wave2,
    save_wave2,
)
from aetherfall.core.achievements_wave2 import (
    unlock_message as wave2_unlock_message,
)
from aetherfall.core.aether_font import (
    FONT_STREAM_OFFSET,
    AetherFont,
    AetherFontSettings,
    aether_font_at,
    aether_font_settings_from_template,
    apply_font_boon,
    boon_summary,
    place_aether_font,
)
from aetherfall.core.ambient import ambient_particles, color_grade
from aetherfall.core.arena import (
    ARENA_CHOICES,
    ArenaBest,
    arena_summary_line,
    default_arena_records_path,
    heal_choice_amount,
    kill_score,
    load_arena_best,
    press_on_bonus,
    update_arena_best,
    wave_clear_bonus,
    wave_enemy_count,
    wave_is_boss,
    wave_max_tier,
    wave_scaling_level,
)
from aetherfall.core.arena import GATE_TILE as ARENA_GATE_TILE
from aetherfall.core.arena import HERO_START as ARENA_HERO_START
from aetherfall.core.arena import PILLARS as ARENA_PILLARS
from aetherfall.core.arena import ROOM_HEIGHT as ARENA_ROOM_HEIGHT
from aetherfall.core.arena import ROOM_WIDTH as ARENA_ROOM_WIDTH
from aetherfall.core.arena import ROOM_X as ARENA_ROOM_X
from aetherfall.core.arena import ROOM_Y as ARENA_ROOM_Y
from aetherfall.core.arena import SPAWN_POINTS as ARENA_SPAWN_POINTS
from aetherfall.core.arena import SUPPLY_ARROWS as ARENA_SUPPLY_ARROWS
from aetherfall.core.ascension import (
    MAX_ASCENSION,
    ascension_label,
    ascension_modifiers,
    ascension_potion_heal,
    ascension_short_text,
    ascension_stack_text,
    effective_settings,
    next_unlock_text,
    normalize_ascension,
    unlocked_ascension,
)
from aetherfall.core.biome_mechanics import (
    FEATURE_KINDS,
    FEATURE_RULES,
    MOSS_CHARGES,
    MOSS_HEAL,
    VENT_CYCLE_TURNS,
    VENT_DAMAGE,
    BiomeFeature,
    feature_at,
    place_biome_features,
    rift_pair,
)
from aetherfall.core.biomes import biome_for_depth
from aetherfall.core.blink import choose_blink_destination
from aetherfall.core.bloom import (
    MAGIC_ENEMY_KEYS,
    MAGIC_ITEM_KINDS,
    BloomInput,
    resolve_bloom,
)
from aetherfall.core.boss_bar import BossBarTracker
from aetherfall.core.boss_intro import BossIntroTracker
from aetherfall.core.boss_mechanics import (
    CHARGE,
    CHARGE_DAMAGE_BONUS,
    CHARGE_MAX_DISTANCE,
    CHARGE_MIN_DISTANCE,
    ENRAGE_WARN_TURNS,
    MAX_LIVING_FOR_ADDS,
    SLAM,
    SLAM_DAMAGE_BONUS,
    SLAM_TRIGGER_DISTANCE,
    add_keys,
    charge_direction,
    cooldown_for_phase,
    danger_tiles,
    enrage_stacks,
    phase_for_hp,
)
from aetherfall.core.bosses import FROST_REVENANT_KEY, trigger_gravefrost
from aetherfall.core.brightness import (
    BRIGHTNESS_LEVELS,
    DEFAULT_BRIGHTNESS,
    next_brightness,
    normalize_brightness,
    vignette_strength,
)
from aetherfall.core.campfire import (
    CAMPFIRE_CHOICES,
    FLETCH_ARROWS,
    MAX_CAMPFIRE_BONUS,
    Campfire,
    apply_campfire_choice,
    campfire_at,
    choice_available,
    in_safe_zone,
    place_campfire,
    rest_healing,
    safe_tiles,
)
from aetherfall.core.chain_lightning import (
    apply_arc_damage,
    arc_damage,
    find_arc_target,
)
from aetherfall.core.codex import CODEX_PAGES, Codex, load_codex, save_codex
from aetherfall.core.codex import codex_lines as build_codex_lines
from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.companion import (
    COMPANION_KINDS,
    COMPANION_NAME,
    FETCH_ARROW_BUNDLE,
    PUP_NAME,
    ZAP_DAMAGE,
    ZAP_RANGE,
    CompanionState,
    beside_hero,
    companion_from_dict,
    companion_to_dict,
    direction_name,
    fetch_supply,
    follow_step,
    manhattan,
    normalize_companion_kind,
)
from aetherfall.core.consumables import (
    ADRENALINE_TURNS,
    CONSUMABLE_ORDER,
    COUNTER_DURATIONS,
    COUNTER_FIELDS,
    EXPIRY_LINES,
    FATIGUE_DEFENSE_PENALTY,
    FATIGUE_TURNS,
    FEAST_HEAL,
    HASTE_DEFENSE_PENALTY,
    POISON_ARROW_DAMAGE_PENALTY,
    REVEAL_ALERT_TURNS,
    STONE_SKIN_ATTACK_PENALTY,
    STONE_SKIN_DEFENSE,
    USABLE_CONSUMABLES,
    attack_modifier,
    consumable_spec,
    defense_modifier,
    validate_counter,
)
from aetherfall.core.consumables import spawn_keys as consumable_spawn_keys
from aetherfall.core.crafting import (
    RECIPES,
    Recipe,
    apply_craft,
    can_craft,
    missing_ingredients,
    recipe_for_key,
)
from aetherfall.core.cursed_floors import (
    CURSE_CHEST_STREAM_OFFSET,
    CursedFloorSettings,
    FloorCurse,
    curse_for_key,
    cursed_floor_settings_from_template,
    cursed_potion_heal,
    place_curse_chest,
    roll_curse_chest_loot,
    roll_floor_curse,
)
from aetherfall.core.daily_challenges import (
    DailyModifier,
    date_from_daily_seed,
    elite_settings_for_modifier,
    modifier_for_date,
    modifier_for_key,
    modifier_max_hp,
)
from aetherfall.core.depth_events import (
    FloorEvent,
    elite_settings_for_event,
    event_for_key,
    event_yields_to_curse,
    quiet_removal_count,
    roll_bonus_drop,
    roll_floor_event,
)
from aetherfall.core.dev_tools import (
    count_by_key,
    format_counts,
    format_seed_report,
    level_seed_for,
    parse_depths,
    seed_report,
    spawn_summary,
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
    affix_regen_tick,
    affixes_from_template,
    apply_elite,
    blast_tiles,
    elite_settings_from_template,
    roll_affix,
    should_spawn_elite,
)
from aetherfall.core.enchantments import (
    EnchantDropSettings,
    Enchantment,
    apply_enchantment,
    choose_enchantment,
    drop_settings_from_template,
    enchantment_by_key,
    enchantment_label,
    enchantments_from_templates,
    gear_base_key,
)
from aetherfall.core.endgame import (
    ENDGAME_DEPTH,
    FINAL_BOSS_DEPTH,
    FINAL_BOSS_KEY,
    apply_champion,
    is_final_boss_depth,
    should_spawn_champion,
)
from aetherfall.core.enemy_ai import (
    flank_step,
    is_fleeing,
    keeper_action,
    normalize_behavior,
    packmates,
    retreat_step,
)
from aetherfall.core.enemy_wave2 import (
    BEHAVIOR_SPLITTER,
    BEHAVIOR_SUMMONER,
    SUMMON_COOLDOWN,
    SUMMON_KEY,
    SUMMON_MAX_ALIVE,
    SUMMON_MAX_RANGE,
    SUMMON_MAX_TOTAL,
    SUMMON_MIN_RANGE,
    apply_behavior,
    behavior_inspect_line,
    free_adjacent_tiles,
    shield_regen_tick,
    split_children,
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
from aetherfall.core.floor_variety import floor_variety
from aetherfall.core.forge import (
    FORGE_GLYPH,
    FORGE_MAX_TIER,
    Forge,
    apply_sacrifice,
    gold_cost,
    item_cost,
    place_forge,
    plan_sacrifice,
    sacrifice_text,
)
from aetherfall.core.fov import compute_fov
from aetherfall.core.gloom_herald import (
    ERUPTION_DAMAGE_BONUS,
    GLOOM_HERALD_KEY,
    MARK_COOLDOWN,
    choose_marks,
)
from aetherfall.core.gods import (
    PATRONS,
    GodShrine,
    god_shrine_at,
    patron_for_key,
    place_god_shrine,
    switch_patron,
)
from aetherfall.core.hero_classes import (
    DEFAULT_HERO_CLASS,
    HERO_CLASS_ORDER,
    HERO_CLASSES,
    hero_class_settings,
    normalize_hero_class,
)
from aetherfall.core.hints import (
    HINT_AIM_WARNING,
    HINT_MOVE_ATTACK,
    HINT_POTION,
    HINT_STAIRS,
    HintContext,
    current_hint,
    hint_text,
)
from aetherfall.core.hotseat import (
    PLAYER_COLORS,
    first_living,
    nearest_hero_index,
    next_after,
    party_defeated,
    player_label,
    revive_hp,
)
from aetherfall.core.hud_polish import (
    cooldown_pips,
    damage_forecast,
    enemy_hp_bar,
    hero_chips,
)
from aetherfall.core.i18n import (
    translate,
)
from aetherfall.core.i18n import translate as ui_text
from aetherfall.core.ironman import (
    IRONMAN_SCORE_MULTIPLIER,
    ironman_score,
    normalize_ironman,
)
from aetherfall.core.items import (
    Item,
    equip_armor,
    equip_weapon,
    item_from_template,
    use_item,
)
from aetherfall.core.leaderboard import (
    LEADERBOARD_DISPLAY_LIMIT,
    LEADERBOARD_FILTERS,
    NAME_MAX_LENGTH,
    LeaderboardEntry,
    add_entry,
    default_leaderboard_path,
    export_leaderboard,
    filter_entries,
    filter_label,
    import_leaderboard,
    load_leaderboard_state,
    qualifies,
    sanitize_name,
)
from aetherfall.core.level_banner import (
    banner_alpha,
    banner_done,
    make_banner,
)
from aetherfall.core.leveling import (
    BOSS_DROP_ITEMS,
    WEAPON_TIERS,
    choose_chest_loot,
    floor_weapon_key,
    growth_for_level,
    rank_for_level,
    spear_substitute,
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
    LANGUAGE_NAMES,
    LANGUAGES,
    biome_lore,
    boss_taunt,
    epitaph,
    intro_lines,
    item_flavor,
    lore_text,
    next_language,
    normalize_language,
)
from aetherfall.core.low_health import intensity as low_hp_intensity
from aetherfall.core.low_health import is_low_health
from aetherfall.core.main_quest import (
    FINALE_CHOICES,
    QUEST_BEAT_COUNT,
    QUEST_BEATS,
    beat_satisfied,
    legacy_quest_state,
    quest_text,
    validate_quest_state,
)
from aetherfall.core.map_gen import (
    FLOOR,
    LAYOUT_ANNOUNCEMENTS,
    LAYOUT_CLASSIC,
    LAYOUT_NAMES,
    LAYOUTS,
    WALL,
    Room,
    generate_dungeon,
    is_walkable,
    layout_for_level,
)
from aetherfall.core.menu import menu_layout, row_rect, text_max_width, wrap_line
from aetherfall.core.merchant import (
    DROP_CHANCE,
    Merchant,
    MerchantSettings,
    buy,
    gold_drop,
    merchant_settings_from_template,
    place_merchant,
    sellable_entries,
)
from aetherfall.core.meta import (
    PERK_ORDER,
    PERKS,
    Perk,
    ProfileStats,
    active_perk,
    apply_perk_to_inventory,
    default_profile_path,
    is_unlocked,
    load_profile,
    perk_progress,
    save_profile,
    select_perk,
    set_perks_enabled,
    unlocked_perks,
    with_run,
)
from aetherfall.core.minimap import MINIMAP_LEGEND_LINES
from aetherfall.core.modding import (
    bundled_data_dir,
    load_data_file,
    resolve_data_dir,
    validate_data_dir,
)
from aetherfall.core.music import MusicState
from aetherfall.core.npcs import (
    Npc,
    NpcQuest,
    dialogue_lines,
    npc_at,
    npc_candidates,
    roll_wanderer,
    wander_step,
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
    load_chromatic_flash_preference,
    load_companion_kind_preference,
    load_companion_preference,
    load_dynamic_music_preference,
    load_effects_intensity_preference,
    load_fullscreen_preference,
    load_hint_preferences,
    load_language_preference,
    load_large_text_preference,
    load_lighting_preference,
    load_lore_preference,
    load_music_preference,
    load_music_volume_preference,
    load_muted_preference,
    load_palette_preference,
    load_reduced_motion_preference,
    load_save_slot_preference,
    load_seasonal_events_preference,
    load_speedrun_preference,
    load_text_spacing_preference,
    load_tutorial_seen_preference,
    load_ui_scale_preference,
    next_palette,
    normalize_music_volume,
    normalize_palette,
    save_animation_speed_preference,
    save_brightness_preference,
    save_chromatic_flash_preference,
    save_companion_kind_preference,
    save_companion_preference,
    save_dynamic_music_preference,
    save_effects_intensity_preference,
    save_fullscreen_preference,
    save_hint_preferences,
    save_language_preference,
    save_large_text_preference,
    save_lighting_preference,
    save_lore_preference,
    save_music_preference,
    save_music_volume_preference,
    save_muted_preference,
    save_palette_preference,
    save_reduced_motion_preference,
    save_save_slot_preference,
    save_seasonal_events_preference,
    save_speedrun_preference,
    save_text_spacing_preference,
    save_tutorial_seen_preference,
    save_ui_scale_preference,
    semantic_color,
    shrine_color,
)
from aetherfall.core.parallax import resolve_parallax
from aetherfall.core.pathfinding import astar
from aetherfall.core.pickup_fly import PickupFlyTracker, hud_target_px
from aetherfall.core.profile_bundle import (
    ProfileBundleError,
    default_bundle_path,
    default_profile_paths,
    export_profile_bundle,
    import_profile_bundle,
    verify_profile_bundle,
)
from aetherfall.core.puddle_ripples import (
    resolve_puddle_ripples,
)
from aetherfall.core.puddle_ripples import wet_tiles as puddle_wet_tiles
from aetherfall.core.quests import (
    REWARD_GOLD,
    REWARD_ITEM,
    FloorQuest,
    choose_quest,
)
from aetherfall.core.quests import quest_from_dict as floor_quest_from_dict
from aetherfall.core.quests import quest_to_dict as floor_quest_to_dict
from aetherfall.core.ranged import can_ranged_attack, distance
from aetherfall.core.records import (
    BestRecord,
    PastRun,
    append_history,
    ascension_best_text,
    best_text,
    class_best_text,
    default_history_path,
    default_records_path,
    ironman_best_text,
    load_ascension_records,
    load_class_records,
    load_daily_records,
    load_history,
    load_ironman_records,
    load_mode_records,
    load_records,
    load_victories,
    mode_best_text,
    new_best_note,
    run_summary_line,
    update_record,
)
from aetherfall.core.relics import (
    RELIC_KEYS,
    Relic,
    apply_relic_stats,
    relic_for_key,
    relic_item,
    relics_from_template,
    roll_relic,
)
from aetherfall.core.replay import (
    Replay,
    ReplayError,
    ReplayRecorder,
    ReplayResult,
    default_replay_dir,
    load_replay,
    save_replay,
)
from aetherfall.core.room_decor import room_decor
from aetherfall.core.room_features import (
    DECOR_KINDS,
    place_decor,
    place_pillars,
    place_vault,
)
from aetherfall.core.run_modes import (
    DEFAULT_RUN_MODE,
    RUN_MODE_ORDER,
    RUN_MODES,
    next_run_mode,
    normalize_run_mode,
    run_mode_settings,
    run_score,
)
from aetherfall.core.run_stats import (
    RunStats,
    mini_summary,
    stats_from_data,
    stats_lines,
)
from aetherfall.core.run_stats import format_duration as format_run_duration
from aetherfall.core.run_summary import RunSummary, run_summary_lines
from aetherfall.core.save_migration import (
    MigrationResult,
    backup_paths,
    build_save_recovery_prompt,
    corrupt_path,
    migrate_save_data,
    rotate_save_backups,
)
from aetherfall.core.save_slots import (
    DEFAULT_SAVE_SLOT,
    SAVE_SLOTS,
    SaveSlotInfo,
    list_save_slots,
    next_save_slot,
    normalize_save_slot,
    save_slot_path,
    slot_from_path,
)
from aetherfall.core.savegame import (
    SAVE_FORMAT,
    SAVE_VERSION,
    SaveError,
    aether_font_from_dict,
    aether_font_to_dict,
    campfire_from_dict,
    campfire_to_dict,
    door_from_dict,
    door_to_dict,
    fighter_from_dict,
    fighter_to_dict,
    forge_from_dict,
    forge_to_dict,
    god_shrine_from_dict,
    god_shrine_to_dict,
    grid_from_rows,
    grid_to_rows,
    item_from_dict,
    item_to_dict,
    merchant_from_dict,
    merchant_to_dict,
    npc_from_dict,
    npc_to_dict,
    quest_from_dict,
    quest_to_dict,
    require_floor,
    require_in_bounds,
    rooms_from_data,
    sealed_vault_from_dict,
    sealed_vault_to_dict,
    secret_from_dict,
    secret_to_dict,
    shrine_from_dict,
    shrine_to_dict,
    trap_from_dict,
    trap_to_dict,
)
from aetherfall.core.screenshot import (
    default_screenshots_dir,
    unique_screenshot_path,
)
from aetherfall.core.sealed_vault import (
    GUARDIAN_STREAM_OFFSET,
    SealedVault,
    SealedVaultSettings,
    open_sealed_vault,
    place_sealed_vault,
    sealed_vault_at_door,
    sealed_vault_settings_from_template,
)
from aetherfall.core.seasonal import (
    OFFERING_HEAL,
    SEASONAL_CHOICES,
    SeasonalEvent,
    normalize_seasonal_choice,
    place_seasonal_offering,
    resolve_seasonal_event,
    seasonal_decor_tiles,
    seasonal_particles,
)
from aetherfall.core.seasonal import event_for_key as seasonal_event_for_key
from aetherfall.core.secret_rooms import (
    SecretRoom,
    cache_loot_keys,
    mimic_stats,
    open_secret_door,
    place_secret_room,
    reveal_secret,
    secret_at_chest,
    secret_at_door,
)
from aetherfall.core.seeds import daily_seed, random_seed, resolve_seed
from aetherfall.core.settings_screen import SettingRow, on_off
from aetherfall.core.settings_screen import (
    settings_lines as format_settings_lines,
)
from aetherfall.core.shrines import (
    Shrine,
    ShrineSettings,
    forge_offer_state,
    forge_shrine_cost,
    place_forge_shrine,
    place_shrine,
    resolve_forge_offer,
    shrine_at,
    shrine_settings_from_template,
    use_shrine,
    use_ward_shrine,
)
from aetherfall.core.smoke import aim_suppressed, clear_aims
from aetherfall.core.speedrun import (
    SpeedrunTimer,
    default_speedrun_path,
    format_delta,
    format_duration,
    load_pbs,
    pb_key,
    timer_from_data,
    update_pb,
)
from aetherfall.core.status import (
    StatusEffect,
    apply_status,
    break_on_damage,
    consume_stun,
    cure_negative_statuses,
    cure_status,
    get_status,
    has_status,
    status_from_template,
    tick_statuses,
)
from aetherfall.core.status_display import (
    aiming_tag,
    intent_label,
    pip_text,
    status_label,
)
from aetherfall.core.talents import (
    offer_talents,
    talent_settings,
    validate_talent_state,
)
from aetherfall.core.torch_smoke import resolve_torch_smoke
from aetherfall.core.touch import (
    STEP_INTERVAL_MS as TOUCH_STEP_INTERVAL_MS,
)
from aetherfall.core.touch import (
    button_at,
    button_layout,
    enemy_click_action,
    explored_path,
    tile_at_pixel,
)
from aetherfall.core.traps import (
    DISARM_STREAM_OFFSET,
    DISARM_XP,
    Trap,
    dart_threatens,
    disarm_chance,
    disarmable_traps,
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
from aetherfall.core.ui_scale import (
    UI_SCALES,
    hud_height,
    next_ui_scale,
    normalize_ui_scale,
    ui_font_size,
    ui_scale_label,
    wrap_lines,
)
from aetherfall.core.visuals import (
    VisualEffects,
    ao_edges,
    glow_pulse,
    hp_bar_fraction,
    torch_brightness,
    torch_warmth,
    wall_torch_positions,
)
from aetherfall.core.wall_variety import resolve_wall_dressing
from aetherfall.core.weather import weather_marks
from aetherfall.core.web_platform import is_web_platform
from aetherfall.core.wet_floor import reflection_streaks, wet_tiles
from aetherfall.core.wild_magic import (
    is_wild_depth,
    roll_surge,
    surge_for_key,
    surge_percent,
    wild_warning,
)
from aetherfall.crit_pop_render import draw_crit_floater
from aetherfall.elite_aura_render import draw_elite_auras
from aetherfall.entity_shadows_render import draw_entity_shadow
from aetherfall.floor_transition_render import draw_floor_transition
from aetherfall.floor_variety_render import draw_floor_variety
from aetherfall.footprints_render import draw_footprints
from aetherfall.gamepad import (
    DEFAULT_PAD_BINDINGS,
    SCREENSHOT_BUTTON,
    GamepadIntent,
    GamepadState,
    invert_pad_bindings,
    pad_button_name,
)
from aetherfall.hud_polish_render import (
    draw_enemy_hp_bar,
    draw_forecast_plate,
    draw_status_panel,
    status_panel_rect,
)
from aetherfall.keybindings import (
    DEFAULT_KEYBINDINGS,
    MOVE_DELTAS,
    action_for_key,
    action_keys_text,
    default_keybindings_path,
    fixed_menu_key_warnings,
    load_gamepad_bindings,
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
from aetherfall.pickup_fly_render import draw_pickup_flies
from aetherfall.puddle_ripples_render import draw_puddle_ripples
from aetherfall.room_decor_render import draw_room_decor
from aetherfall.screen_effects_render import (
    apply_chromatic_flash,
    draw_damage_arcs,
    draw_heal_glow,
)
from aetherfall.seasonal_render import (
    draw_seasonal_decor,
    draw_seasonal_offering,
    draw_seasonal_particles,
    seasonal_colors,
)
from aetherfall.sound import (
    SoundBank,
    boss_roar_cue,
    enemy_voice_cue,
    footstep_cue,
)
from aetherfall.sprites import (
    RENDERER_SPRITES,
    cached_sys_font,
    draw_aether_font,
    draw_biome_feature,
    draw_campfire,
    draw_chest,
    draw_companion,
    draw_damage_direction,
    draw_death_dissolve,
    draw_decor,
    draw_door,
    draw_fighter,
    draw_floater,
    draw_forge,
    draw_glow,
    draw_glow_trails,
    draw_god_shrine,
    draw_hero_cloak,
    draw_hp_bar,
    draw_item,
    draw_merchant,
    draw_minimap,
    draw_npc,
    draw_panel,
    draw_particles,
    draw_pillar,
    draw_pup,
    draw_sealed_door,
    draw_secret_door,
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
from aetherfall.telegraph import (
    draw_boss_telegraphs,
    draw_explosion_telegraphs,
    draw_telegraphs,
)
from aetherfall.text_render import (
    fit_spaced_line,
    render_spaced_text,
    wrap_spaced_line,
)
from aetherfall.torch_smoke_render import draw_torch_smoke
from aetherfall.wall_variety_render import draw_wall_dressing
from aetherfall.weather_render import draw_weather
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


# Mod folder chosen by --data-dir / $AETHERFALL_DATA_DIR (see
# core.modding).  ``_DATA_DIR_SET`` distinguishes "not chosen yet"
# (fall back to the environment) from an explicit bundled-only None.
_DATA_DIR: Path | None = None
_DATA_DIR_SET = False
_DATA_ERRORS: list[str] = []


def set_data_dir(path: str | Path | None) -> list[str]:
    """Select the mod folder overlaying the bundled ``data/`` files.

    Returns graceful error strings (missing folder, unreadable mod
    files) instead of raising: a broken mod degrades to bundled
    data.  ``None`` restores bundled-only loading.
    """
    global _DATA_DIR, _DATA_DIR_SET, _DATA_ERRORS
    _DATA_DIR = Path(path).expanduser() if path else None
    _DATA_DIR_SET = True
    _DATA_ERRORS = []
    if _DATA_DIR is not None and not _DATA_DIR.is_dir():
        _DATA_ERRORS.append(
            f"mod data directory not found: {_DATA_DIR} "
            "(bundled data used)"
        )
        _DATA_DIR = None
    return list(_DATA_ERRORS)


def data_dir() -> Path | None:
    """Active mod folder, or ``None`` for bundled data only."""
    if _DATA_DIR_SET:
        return _DATA_DIR
    return resolve_data_dir()


def data_errors() -> list[str]:
    """Graceful mod-data errors collected so far (for the game log)."""
    return list(_DATA_ERRORS)

@lru_cache(maxsize=32)
def _load_data_cached(filename: str, mod_dir: str | None) -> dict | None:
    merged, errors = load_data_file(
        filename, mod_dir=Path(mod_dir) if mod_dir else None
    )
    for error in errors:
        if error not in _DATA_ERRORS:
            _DATA_ERRORS.append(error)
    return merged


def _load_data(filename: str) -> dict | None:
    """Merged bundled+mod templates for ``filename`` (never raises).

    Mod entries replace/add by key; malformed files on either side
    are recorded in :func:`data_errors` and ignored, so callers keep
    their built-in fallbacks instead of crashing on bad JSON.
    Results are cached per (file, active mod folder): template
    loaders run inside per-frame HUD/inventory code, and data is
    static during a run.
    """
    active = data_dir()
    return _load_data_cached(
        filename, str(active) if active is not None else None
    )


# The perf tests clear the template cache through the loader.
_load_data.cache_clear = _load_data_cached.cache_clear  # type: ignore[attr-defined]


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
            "behavior": "coward",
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
            "behavior": "keeper",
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
        "murk_splitter": {
            "name": "Murk Splitter",
            "hp": 18,
            "attack": 4,
            "defense": 0,
            "speed": 7,
            "tier": 2,
            "color": [40, 170, 120],
            "behavior": "splitter",
        },
        "bulwark_knight": {
            "name": "Bulwark Knight",
            "hp": 24,
            "attack": 6,
            "defense": 2,
            "speed": 6,
            "tier": 3,
            "color": [190, 170, 110],
            "behavior": "shield",
            "shield_hp": 10,
        },
        "rift_caller": {
            "name": "Rift Caller",
            "hp": 16,
            "attack": 5,
            "defense": 1,
            "speed": 8,
            "tier": 3,
            "color": [150, 90, 230],
            "ranged_range": 5,
            "ranged_attack": 4,
            "behavior": "summoner",
            "summon_initial_cooldown": 3,

        },
        "thornback_beetle": {
            "name": "Thornback Beetle",
            "hp": 22,
            "attack": 5,
            "defense": 2,
            "speed": 6,
            "tier": 2,
            "color": [150, 110, 60],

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
        "frost_revenant": {
            "name": "Rime Revenant",
            "hp": 46,
            "attack": 7,
            "defense": 1,
            "speed": 8,
            "tier": 3,
            "color": [120, 200, 250],
            "ranged_range": 7,
            "ranged_attack": 5,
            "status_on_hit": "frozen",
            "boss": True,
            "boss_cycle": 2,
        },
        "gloom_herald": {
            "name": "Gloom Herald",
            "hp": 50,
            "attack": 7,
            "defense": 2,
            "speed": 7,
            "tier": 3,
            "color": [105, 85, 165],
            "ranged_range": 6,
            "ranged_attack": 6,
            "boss": True,
            "boss_cycle": 3,
        },
        "null_sovereign": {
            "name": "Null Sovereign",
            "hp": 56,
            "attack": 10,
            "defense": 2,
            "speed": 7,
            "tier": 3,
            "color": [200, 190, 255],
            "ranged_range": 6,
            "ranged_attack": 8,
            "status_on_hit": "frozen",
            "boss": True,
            "final_boss": True,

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
        "short_spear": {
            "name": "Short Spear",
            "kind": "melee_weapon",
            "attack_bonus": 1,
            "reach": 2,
            "color": [190, 160, 110],
        },
        "spear": {
            "name": "Spear",
            "kind": "melee_weapon",
            "attack_bonus": 1,
            "reach": 2,
            "color": [150, 180, 160],
        },
        "war_spear": {
            "name": "War Spear",
            "kind": "melee_weapon",
            "attack_bonus": 2,
            "reach": 2,
            "color": [230, 200, 130],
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
        # Item wave 2 (core/consumables.py); keep in sync with
        # data/items.json — a test pins the two together.
        "haste_draught": {
            "name": "Haste Draught",
            "kind": "consumable",
            "effect": "haste",
            "duration": 6,
            "color": [120, 230, 255],
        },
        "stone_skin_elixir": {
            "name": "Stone Skin Elixir",
            "kind": "consumable",
            "effect": "stone_skin",
            "duration": 8,
            "color": [170, 165, 150],
        },
        "reveal_scroll": {
            "name": "Scroll of Reveal",
            "kind": "scroll",
            "effect": "reveal",
            "color": [255, 240, 170],
        },
        "mapping_scroll": {
            "name": "Scroll of Mapping",
            "kind": "scroll",
            "effect": "mapping",
            "color": [140, 200, 255],
        },
        "poison_arrows": {
            "name": "Poison Arrows",
            "kind": "ammo",
            "effect": "venom_arrows",
            "amount": 6,
            "status_on_hit": "venom",
            "damage_delta": -1,
            "color": [150, 220, 0],
        },
        "ward_charm": {
            "name": "Ward Charm",
            "kind": "consumable",
            "effect": "ward",
            "duration": 10,
            "color": [200, 200, 255],
        },
        "hearty_feast": {
            "name": "Hearty Feast",
            "kind": "consumable",
            "effect": "feast",
            "heal": 18,
            "cures_status": "poison",
            "duration": 6,
            "color": [230, 160, 90],

        },
        "antidote": {
            "name": "Antidote",
            "kind": "potion",
            "heal": 0,
            "cures_status": "poison",
            "color": [120, 230, 140],


        },
        "elixir_of_vigor": {
            "name": "Elixir of Vigor",
            "kind": "potion",
            "heal": 999,
            "cures_status": "poison",
            "color": [240, 220, 90],
        },
        # Crafted variants (core/crafting.py): never spawned, only
        # made by combining two consumables.
        "sunblood_tonic": {
            "name": "Sunblood Tonic",
            "kind": "potion",
            "heal": 20,
            "cures_status": "poison",
            "grants_status": "regeneration",
            "color": [255, 170, 60],
        },
        "tempest_bomb": {
            "name": "Tempest Bomb",
            "kind": "bomb",
            "range": 6,
            "status_on_hit": "stun",
            "secondary_status_on_hit": "frozen",
            "color": [190, 220, 255],
        },
        "vanishing_scroll": {
            "name": "Vanishing Scroll",
            "kind": "scroll",
            "effect": "vanish",
            "smoke_turns": 3,
            "color": [200, 160, 255],
        },
        "dense_smoke_bomb": {
            "name": "Dense Smoke Bomb",
            "kind": "smoke",
            "smoke_turns": 6,
            "color": [120, 125, 140],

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
        "venom": {"name": "Venom", "damage_per_turn": 2, "duration": 4},
        "adrenaline": {
            "name": "Adrenaline",
            "duration": 5,
            "foes_half_pace": True,
        },
        "fatigue": {
            "name": "Fatigue",
            "duration": 4,
            "defense_delta": -2,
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
        "forge_shrine": {
            "name": "Forge Shrine",
            "effect": "forge",
            "min_level": 3,
            "chance": 0.3,
            "glyph": "†",
            "color": [255, 150, 70],
            "forge_base_cost": 30,
            "forge_cost_per_level": 10,
        },
    }


def load_shrine_settings(key: str = "healing_shrine") -> ShrineSettings:
    """Shrine tuning for ``key`` from data/shrines.json (defaults if absent)."""
    return shrine_settings_from_template(
        key, load_shrine_templates().get(key)
    )


def load_merchant_settings() -> MerchantSettings:
    """Merchant tuning from data/merchant.json (defaults if absent)."""
    templates = _load_data("merchant.json")
    if templates is None:
        return merchant_settings_from_template(None)
    return merchant_settings_from_template(templates.get("merchant"))


def load_elite_settings() -> EliteSettings:
    """Elite modifiers from data/elites.json (defaults if absent)."""
    templates = _load_data("elites.json")
    if templates is None:
        return elite_settings_from_template(None)
    return elite_settings_from_template(templates.get("elite"))


def load_sealed_vault_settings() -> SealedVaultSettings:
    """Sealed-vault tuning from data/sealed_vault.json (defaults)."""
    templates = _load_data("sealed_vault.json")
    if templates is None:
        return sealed_vault_settings_from_template(None)
    return sealed_vault_settings_from_template(
        templates.get("sealed_vault")
    )


def load_aether_font_settings() -> AetherFontSettings:
    """Aether-font tuning from data/aether_font.json (defaults)."""
    templates = _load_data("aether_font.json")
    if templates is None:
        return aether_font_settings_from_template(None)
    return aether_font_settings_from_template(
        templates.get("aether_font")
    )


def load_cursed_floor_settings() -> CursedFloorSettings:
    """Cursed-floor tuning from data/cursed_floors.json (defaults)."""
    templates = _load_data("cursed_floors.json")
    if templates is None:
        return cursed_floor_settings_from_template(None)
    return cursed_floor_settings_from_template(
        templates.get("cursed_floor")
    )


def load_affix_settings() -> tuple[AffixSettings, ...]:
    """Elite affixes from data/elites.json (built-ins if absent)."""
    templates = _load_data("elites.json")
    if templates is None:
        return affixes_from_template(None)
    return affixes_from_template(templates.get("affixes"))


@functools.lru_cache(maxsize=1)
def load_relics() -> tuple[Relic, ...]:
    """Relic definitions from data/relics.json (built-ins if absent/bad)."""
    return relics_from_template(_load_data("relics.json"))

def load_enchantments() -> tuple[Enchantment, ...]:
    """Enchanted-gear definitions (data/enchantments.json, defaults)."""
    return enchantments_from_templates(_load_data("enchantments.json"))


def load_enchant_drop_settings() -> EnchantDropSettings:
    """Enchanted-gear drop tuning (data/enchantments.json, defaults)."""
    return drop_settings_from_template(_load_data("enchantments.json"))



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
        run_mode: str = DEFAULT_RUN_MODE,
        ironman: bool = False,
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
        codex_path: Path | None = None,
        daily: bool = False,
        daily_modifier: str | None = None,
        daily_date: date | None = None,
        fullscreen: bool = False,
        lighting: bool = True,
        reduced_motion: bool = False,
        effects_intensity: int = 100,
        chromatic_flash: bool = True,
        brightness: str = DEFAULT_BRIGHTNESS,
        lore: bool = True,
        lang: str = "en",
        show_intro: bool = False,
        animation_speed: int = DEFAULT_ANIMATION_SPEED,
        text_spacing: bool = False,
        keybinding_warnings: tuple[str, ...] | list[str] = (),
        gamepad_bindings: dict[str, int] | None = None,
        log_export_path: Path | None = None,
        screenshots_dir: Path | None = None,
        tutorial: bool = False,
        music_enabled: bool = True,
        music_volume: int = 35,
        dynamic_music: bool = True,
        profile_path: Path | None = None,
        profile: ProfileStats | None = None,
        meta_perks: bool | None = None,
        meta_perk: str | None = None,
        ascension: int = 0,
        leaderboard_path: Path | None = None,
        player_name: str = "",
        quest: bool = True,
        arena: bool = False,
        arena_records_path: Path | None = None,
        final_boss: bool = True,

        speedrun: bool = False,
        speedrun_path: Path | None = None,
        time_source=None,
        replay_dir: Path | None = None,
        coop: bool = False,
        hero_class_2: str | None = None,
        seasonal_events: bool | None = None,
        seasonal_event: str | None = None,
        seasonal_date: date | None = None,
        companion: bool = True,
        companion_kind: str = "sprite",
        ui_scale: int = 100,
        hints_enabled: bool = True,
        hints_seen: frozenset[str] | set[str] | None = None,
        save_slot: int = DEFAULT_SAVE_SLOT,
        save_path: Path | None = None,
        profile_bundle_path: Path | None = None,
        keybindings_path: Path | None = None,
        dev_tools: bool = False,
    ) -> None:
        self.seed = seed
        # Save-framework state (core/save_migration.py): how the loaded
        # save was upgraded, why backup rotation last failed (saving
        # still proceeds), and recovery prompt data from a failed load
        # for a UI to offer an explicit backup choice.  None of it is
        # run state or saved.
        self.save_migration_report: MigrationResult | None = None
        self.last_save_backup_error: str | None = None
        self.pending_save_recovery_prompt = None
        # Readable note when an entered seed was rejected and a random
        # one rolled instead; shown in the menu and opening log.
        self.seed_message = seed_message
        # Daily run: the seed came from the calendar date (see
        # core/seeds.daily_seed) and carries that date's challenge
        # modifier (core/daily_challenges.py). Entering a seed
        # manually (or a random restart) clears both. When only
        # the flag is given (the --daily launch), the date and
        # modifier are recovered from the YYYYMMDD seed itself.
        self.daily = bool(daily)
        self.daily_date: date | None = daily_date
        self.daily_modifier: DailyModifier | None = modifier_for_key(
            daily_modifier
        )
        if self.daily and self.daily_date is None:
            self.daily_date = date_from_daily_seed(seed)
        if self.daily and self.daily_modifier is None and self.daily_date:
            self.daily_modifier = modifier_for_date(self.daily_date)
        if not self.daily:
            self.daily_date = None
            self.daily_modifier = None
        self.difficulty = (
            difficulty
            if isinstance(difficulty, str) and difficulty in DIFFICULTIES
            else DEFAULT_DIFFICULTY
        )
        # Hero class (core/hero_classes.py): run state, saved
        # additively; older saves load as the Wanderer they were
        # played by. The menu can change it before the run starts;
        # generation/spawns never depend on it.
        self.hero_class = normalize_hero_class(hero_class)
        # Ascension tier (core/ascension.py): post-victory stacking
        # difficulty modifiers, chosen on the menu (+/- within the
        # tiers the best recorded depth has unlocked) or forced by
        # --ascension. Run state, saved additively; tier 0 is the
        # classic game. Generation/layout/spawns never depend on
        # it — only scaling numbers do.
        self.ascension = normalize_ascension(ascension)
        # Run mode (core/run_modes.py): Expedition wins at depth
        # 15 (then may continue endless); Endless is score attack
        # with no victory interruption. Saved additively; older
        # saves load as the Expedition they were played as.
        # Generation/spawns never depend on it.
        self.run_mode = normalize_run_mode(run_mode)
        # Ironman (core/ironman.py): opt-in stakes chosen on the
        # menu (key B) or by --ironman before the run starts; it
        # can never be toggled mid-run. Loading an ironman save
        # consumes it (the file is deleted), the run's end deletes
        # any save it still has, and its score counts double.
        # Saved additively; older saves load as non-ironman.
        # Generation/spawns never depend on it.
        self.ironman = normalize_ironman(ironman)
        self.victory_achieved = False
        # Win screen is showing: input waits for continue/finish.
        self.victory_pending = False
        # Run ended by finishing at the win screen (hero alive).
        self.run_finished = False
        # Records/history written exactly once per finished run.
        self._run_recorded = False

        # Hotseat co-op (core/hotseat.py): two heroes share the
        # floor and alternate actions (P1, P2, then foes). The
        # roster below is the truth; ``player``/``inventory``/
        # ``hero_class`` always alias the *active* hero's context
        # (see _sync_active_hero), so every existing action method
        # works for whoever's turn it is. Off by default: single
        # player is exactly the classic game.
        self.coop = bool(coop)
        self.hero_classes = [
            self.hero_class,
            normalize_hero_class(hero_class_2 or hero_class),
        ]
        self.active_player = 0
        self.heroes: list[Fighter] = []
        self.inventories: list[dict[str, int]] = []
        self._fallen_announced = [False, False]
        self._low_hp_warned_by = [False, False]
        # Shadow first strike + class quest (core/hero_classes.py):
        # ready at each floor's start, spent by the first bump-attack
        # melee hit; quest progress counts first-strike kills.
        # Saved additively; other classes never read either field.
        # Set here, before the opening log names the quest.
        self.first_strike_ready = True
        self.class_quest_progress = 0
        self.keybindings = (
            dict(keybindings) if keybindings is not None else dict(DEFAULT_KEYBINDINGS)
        )
        # Pad layout (intent -> button) from the keybindings
        # file's "gamepad" section; front-end state like the
        # keyboard table — the help overlay names these buttons,
        # and the run loop builds its pad states from them.
        self.gamepad_bindings = (
            dict(gamepad_bindings)
            if gamepad_bindings is not None
            else dict(DEFAULT_PAD_BINDINGS)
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
        self.achievements_wave2: Wave2State = load_wave2(records_path)
        self.ascension_records: dict[str, dict[int, BestRecord]] = (
            load_ascension_records(records_path)
            if records_path is not None
            else {}
        )
        self.mode_records: dict[str, dict[str, BestRecord]] = (
            load_mode_records(records_path)
            if records_path is not None
            else {}
        )
        self.ironman_records: dict[str, BestRecord] = (
            load_ironman_records(records_path)
            if records_path is not None
            else {}
        )
        self.victories: dict[str, int] = (
            load_victories(records_path)

            if records_path is not None
            else {}
        )
        self.daily_records = (
            load_daily_records(records_path)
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
        # Lifetime achievements share the records file additively
        # (core/achievements.py); no records path (direct
        # construction) keeps them in memory only, like records.
        self.achievements: AchievementState = load_achievements(records_path)
        # Lifetime profile / meta-progression (core/meta.py):
        # totals and unlockable starting perks, beside the records
        # as profile.json. When only a records file is given, the
        # profile lives next to it; an injected profile (tests,
        # restart carry-over) wins over the file. No path and no
        # injection (direct construction) keeps an in-memory empty
        # profile that death never updates, like records. A
        # missing profile file derives totals from the history
        # and records already on disk (pre-meta installs).
        if profile_path is None and records_path is not None:
            profile_path = records_path.with_name("profile.json")
        self.profile_path = profile_path
        self._profile_tracked = profile is not None or profile_path is not None
        if profile is not None:
            self.profile = profile
        elif profile_path is not None:
            self.profile = load_profile(
                profile_path, records=self.records, history=self.history
            )
        else:
            self.profile = ProfileStats()
        self._meta_unlock_note = ""
        # Launch overrides (--meta-perks/--no-meta-perks/--perk):
        # applied to the profile and persisted like a menu choice
        # when a profile file is in play. An unknown/locked --perk
        # is ignored here; the CLI only offers valid keys.
        if meta_perk is not None:
            chosen = select_perk(self.profile, meta_perk)
            if chosen is not None:
                self.profile = chosen
        if meta_perks is not None:
            self.profile = set_perks_enabled(self.profile, meta_perks)
        if (meta_perk is not None or meta_perks is not None) and (
            self.profile_path is not None
        ):
            save_profile(self.profile_path, self.profile)
        # Local leaderboard (core/leaderboard.py), beside the
        # records/history: when only a records file is given, it
        # lives next to it as leaderboard.json. No path at all
        # (direct construction) disables it, like records, so
        # tests/tools never touch the player's table. The name
        # prompt on death/victory is optional (Esc skips) and
        # prefilled with the last used name or --name.
        if leaderboard_path is None and records_path is not None:
            leaderboard_path = records_path.with_name("leaderboard.json")
        self.leaderboard_path = leaderboard_path
        if leaderboard_path is not None:
            self.leaderboard, stored_name = load_leaderboard_state(
                leaderboard_path
            )
        else:
            self.leaderboard, stored_name = [], ""
        self.player_name = (
            sanitize_name(player_name) if player_name else stored_name
        )
        if self.player_name == "Anonymous" and not player_name:
            self.player_name = stored_name
        self.leaderboard_filter = "all"
        self.entering_name = False
        self.name_entry = ""
        self._pending_leaderboard: LeaderboardEntry | None = None
        self.leaderboard_rank: int | None = None
        # Arena best, in its own file beside the dungeon records
        # (arena.json): arena attempts never touch records/history,
        # and dungeon runs never touch the arena best. No path at
        # all (direct construction) disables arena persistence too.
        if arena_records_path is None and records_path is not None:
            arena_records_path = records_path.with_name("arena.json")
        self.arena_records_path = arena_records_path
        self.arena_best: ArenaBest | None = (
            load_arena_best(arena_records_path)
            if arena_records_path is not None
            else None
        )
        # Run replay recording: the front end passes the replays
        # directory so a finished run saves seed + difficulty +
        # canonical inputs there (see core/replay.py). Direct
        # construction (tests, tools, playback) leaves it None and
        # records nothing to disk. The recorder itself is reset
        # whenever a run actually starts (choose_difficulty), so
        # menu seed/difficulty changes are what gets recorded.
        self.replay_dir = replay_dir
        self.replay_recorder: ReplayRecorder | None = None
        self.replay_path: Path | None = None
        self.replay_note = ""
        self._reset_replay_recorder()

        # Codex (core/codex.py): lifetime enemy/item discoveries,
        # beside the records file as codex.json unless named
        # explicitly. No path at all (direct construction) keeps
        # discoveries in memory only, like records/history. Meta
        # state only: never in the run save, never read by rules.
        if codex_path is None and records_path is not None:
            codex_path = records_path.with_name("codex.json")
        self.codex_path = codex_path
        self.codex: Codex = load_codex(codex_path)
        # Which codex page the overlay shows; transient UI.
        self.codex_page = CODEX_PAGES[0]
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
        # Chromatic hit flash (F8 option, default on): channel-
        # split ghost on hero damage, pure juice gated also by
        # intensity/reduced motion (core/screen_effects.py).
        # Shares the settings file, never saved in the run.
        self.chromatic_flash = bool(chromatic_flash)
        # Brightness/gamma level (F6 cycles dim/normal/bright/
        # vivid); scales torch falloff + vignette with a hard
        # ambient floor, presentation only, never saved in the run.
        self.brightness = normalize_brightness(brightness)
        # Lore/flavor text (core/lore.py): intro page, biome
        # lines on descend, boss taunts, item flavor, death
        # epitaphs. Presentation only, shares the settings
        # file, never saved in the run; --no-lore silences it.
        # ``lang`` selects the lore table (en/pt/es) and is the
        # hook the pt-BR i18n work threads through Game.
        self.lore = bool(lore)
        self.lang = normalize_language(lang)
        # Animation speed (50/100/150%): scales only the renderer's
        # animation clock; input/turns/rules never wait on it.
        # Shares the settings file, never saved in the run. Reduced
        # motion still stills motion outright at every speed.
        self.animation_speed = normalize_animation_speed(animation_speed)
        self.animation_clock = AnimationSpeedClock()
        # Dyslexia-friendly text spacing (F8): letter/word/line
        # tracking in HUD, overlays, and menu. Presentation only,
        # shares the settings file, never saved in the run.
        self.text_spacing = bool(text_spacing)
        # Remap problems from the keybindings file, kept so help
        # can show them (the opening log scrolls past). Front-end
        # state only; never saved, never read by rules.
        self.keybinding_warnings = tuple(keybinding_warnings)
        # End-screen entrance clock (presentation only, never
        # saved): animation-clock ms when the death banner first
        # appeared, so it can settle in (core/end_screen.py).
        # ``draw`` stamps/clears it; a loaded dead save simply
        # plays the entrance once.
        self._end_screen_started_ms: int | None = None
        # Plain-text log export destination (Menu); front end
        # passes the default path, tests pass a temp file. None
        # means the default ~/.aetherfall/log-export.txt at
        # export time.
        self.log_export_path = log_export_path
        # Screenshot destination folder (F12); front end passes
        # the default folder, tests pass a temp one. None means
        # the default ~/.aetherfall/screenshots at capture time.
        self.screenshots_dir = screenshots_dir
        # Ambient music preference (F8 toggles, --music/--no-music and
        # --music-volume at launch); shares the settings file, never
        # saved in the run. The boss-track latch is transient UI
        # state: once the boss has been seen on a floor the tense
        # loop plays until it falls or the hero descends, so FOV
        # flicker cannot flap the music back and forth.
        self.music_enabled = bool(music_enabled)
        self.music_volume = normalize_music_volume(music_volume)
        # Dynamic-music preference (settings file, never saved in
        # the run): on, the reactive layers follow the fight (with
        # the director's calm-down hold); off, they hold their calm
        # mix and only the bed's ambient/boss crossfade reacts.
        self.dynamic_music = bool(dynamic_music)
        self._boss_music_latched = False
        # Speedrun timer/splits/PBs (core/speedrun.py): optional,
        # presentation/records only. ``speedrun_enabled`` is the
        # preference (HUD timer + PB eligibility when on at run
        # start); the timer itself always tracks so the splits
        # overlay can be read either way, pausing in the menu,
        # tutorial, and overlays. PBs live beside the records
        # file; no records file (direct construction) disables
        # PB persistence like records/history.
        self.speedrun_enabled = bool(speedrun)
        if speedrun_path is None and records_path is not None:
            speedrun_path = records_path.with_name("speedrun.json")
        self.speedrun_path = speedrun_path
        self.speedrun_pbs = (
            load_pbs(speedrun_path) if speedrun_path is not None else {}
        )
        self._time_source = time_source or time.monotonic
        self.speedrun_timer = SpeedrunTimer()
        self.speedrun_eligible = False
        # Seasonal/holiday dressing (core/seasonal.py): date-based
        # festival motifs/particles plus one small mechanic (a
        # once-per-floor offering that restores a little HP).
        # Toggleable preference sharing the settings file; the
        # resolved event + offering state save additively so a
        # loaded run keeps its festival across a date boundary.
        # Direct construction defaults to off with no resolved
        # event, so tests/tools never depend on today's date; the
        # front end passes the saved preference (default on).
        # Naming a festival enables it unless explicitly disabled;
        # an explicit choice or injected date resolves even while
        # toggled off so F8 can activate it immediately.
        self.seasonal_event_choice = normalize_seasonal_choice(
            seasonal_event
        )
        self.seasonal_events = (
            self.seasonal_event_choice not in ("auto", "off")
            if seasonal_events is None
            else bool(seasonal_events)
        )
        self.seasonal_date = seasonal_date
        self._seasonal_event: SeasonalEvent | None = (
            resolve_seasonal_event(
                self.seasonal_event_choice, seasonal_date
            )
            if (
                self.seasonal_events
                or seasonal_date is not None
                or self.seasonal_event_choice != "auto"
            )
            else None
        )
        self.seasonal_offering: tuple[int, int] | None = None
        self.seasonal_offering_claimed = False
        # Companion (core/companion.py): on by default,
        # toggleable free action persisted like lighting. The
        # on/off flag is a front-end preference (never in the
        # run save); the companion's position/cooldown are run
        # state saved additively. Which companion travels with
        # the hero (companion_kind: the zapping aether sprite
        # or the fetching moss pup) is a persisted preference
        # too, and also run state — it is saved additively, so
        # a saved run keeps its chosen companion. Off means no
        # zap, hint, fetch, or drawing, so the run plays
        # exactly as before the companion existed.
        self.companion_enabled = bool(companion)
        self.companion_kind = normalize_companion_kind(companion_kind)
        self.companion = CompanionState()
        # UI text scale (100/125/150%); shares the settings file,
        # never saved in the run. The main loop grows the window's
        # HUD strip to match (core/ui_scale.hud_height); the board
        # and its 24px tiles never change size.
        self.ui_scale = normalize_ui_scale(ui_scale)
        # First-run tutorial hints (core/hints.py): on/off plus
        # the seen ids, persisted additively in the settings file
        # like the other preferences, never saved in the run.
        # Direct construction defaults to on/nothing seen, which
        # is exactly a first run.
        self.hints_enabled = bool(hints_enabled)
        self.hints_seen: set[str] = set(hints_seen or ())
        # Opening-lesson progress this run: cleared by the first
        # successful move/bump-attack (see player_move).
        self._hint_at_run_start = True
        # Hint id most recently drawn (set by draw); lets the aim
        # lesson complete once the player acts through a
        # telegraphed shot they were actually shown.
        self._hint_displayed: str | None = None
        # Active save slot (1-3; F7 cycles, --slot selects). Slot 1
        # is the historical savegame.json itself, so pre-slot saves
        # load unchanged; slots 2/3 are sibling files derived from
        # save_path (the slot-1 base). The selection persists in
        # the settings file (palette_path) like other preferences
        # and is never part of the run save. Direct construction
        # resolves the default base path but reads nothing until
        # slot metadata is asked for.
        self.save_slot = normalize_save_slot(save_slot)
        self.save_path = (
            Path(save_path) if save_path is not None
            else default_save_path()
        )
        self._save_slot_infos: tuple[SaveSlotInfo, ...] | None = None
        # Profile bundle (core/profile_bundle.py): the single JSON
        # file the F8 sync overlay exports/imports, plus where the
        # keybindings file lives so it can ride along.  The front
        # end passes the defaults; direct construction leaves both
        # None and the sync methods resolve the defaults (or the
        # records/settings paths above) at use time.
        self.profile_bundle_path = profile_bundle_path
        self.keybindings_path = keybindings_path
        # Sync overlay transient state: import needs a second
        # confirming press, and the last result stays readable in
        # the overlay.  Never saved, never spends a turn.
        self._sync_import_armed = False
        self._sync_status = ""
        # Transient animation observer: baselines/effects only,
        # reset on every new floor, never saved, never read by rules.
        self.visual_effects = VisualEffects()
        # Boss bar/banner tracker: seen latch + intro clock,
        # transient presentation state, reset per floor, never
        # saved and never read by rules (core/boss_bar.py).
        self.boss_bar = BossBarTracker()
        # Pickup fly-to-HUD motes (core/pickup_fly.py): queued on
        # pickup, resolved by draw(); transient presentation
        # state, never saved and never read by rules.
        self.pickup_fly = PickupFlyTracker()
        # Boss intro cinematic tracker: first-sight letterbox +
        # name banner clock, transient presentation state, reset
        # per floor, never saved (core/boss_intro.py).
        self.boss_intro = BossIntroTracker()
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
        self._meta_unlock_note = ""
        # Guided tutorial (core/tutorial.py): a scripted safe floor
        # teaching move/attack/bow/potion/descend, auto-started on
        # first launch only and reachable again from the menu (0).
        # Saved additively so a mid-lesson save resumes the lesson;
        # finishing or skipping (Esc) starts a fresh real floor 1.
        # Final boss (core/endgame.py): at depth 20 (and every 20
        # after) the Null Sovereign holds the boss floor instead of
        # the alternating cycle boss, unless opted out with
        # --no-final-boss. Run state, saved additively; older saves
        # load with it on, as they were played before it existed.
        self.final_boss = bool(final_boss)

        # Developer tools (core/dev_tools.py): opt-in only, via
        # --dev-tools at launch. Enables the F8 debug overlay;
        # never saved in the run and never read by rules, so a
        # save made with the tools on loads identically with
        # them off. Direct construction defaults to off.
        self.dev_tools = bool(dev_tools)
        self.tutorial_active = bool(tutorial)
        self.tutorial_step = TUTORIAL_STEPS[0]
        # Main quest (core/main_quest.py): five beats across the
        # descent plus a finale choice. Run state, saved
        # additively; generation/spawns never depend on it and
        # it never gates the stairs. ``--no-quest`` disables it
        # for the run; the quest page (J) can abandon it.
        self.quest_enabled = bool(quest)
        self.quest_stage = 0
        self.quest_boss_kills = 0
        self.quest_finale_choice: str | None = None
        self.quest_abandoned = False
        # Arena mode (core/arena.py): single-room waves for score,
        # started from the menu (A) or --arena. ``level`` mirrors
        # the wave (biome/scaling read it); saved additively so a
        # mid-wave or between-wave save resumes the attempt.
        self.arena_active = bool(arena) and not self.tutorial_active
        self.arena_wave = 1
        self.arena_score = 0
        self.arena_waves_cleared = 0
        self.arena_awaiting_choice = False
        self._arena_best_recorded = False
        # Run-start menu state; transient UI, never saved. Direct
        # construction (tests, tools) skips it and plays immediately.
        self.choosing_difficulty = (
            choosing_difficulty
            and not self.tutorial_active
            and not self.arena_active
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
        self._reset_heroes()
        self.turn_count = 0
        self.enemies_defeated = 0
        # Crafting (core/crafting.py): lifetime-of-run count, saved
        # additively; recipes themselves are fixed data.
        self.crafts_made = 0

        # Gold: earned from defeated enemies and quests, spent at
        # merchants; consumables also sell back to the merchant
        # (core/merchant.py). Run state, saved additively.
        self.gold = 0

        self._counted_kills: set[int] = set()
        self.log: list[str] = (
            self._tutorial_opening_log()
            if self.tutorial_active
            else self._arena_opening_log()
            if self.arena_active
            else self._opening_log()
        )
        self.grid: list[list[int]] = []
        self.rooms: list[Room] = []
        self.enemies: list[Fighter] = []
        self.items: list[Item] = []
        self.traps: list[Trap] = []
        self.doors: list[LockedDoor] = []
        self.secrets: list[SecretRoom] = []
        self.sealed_vault: SealedVault | None = None
        self.shrines: list[Shrine] = []
        # Aether Font (core/aether_font.py): at most one per floor,
        # placed truly last; additive save. ``font_channel`` is the
        # channeling hero's progress on this floor's font (turns
        # held); ``_font_channel_hero`` is that hero's index (co-op:
        # the partner's actions never break the channel) and
        # ``_font_channel_hp`` the hero's HP when the last channel
        # turn resolved, so damage taken since — in co-op the foes
        # act after both heroes — still breaks it. ``_font_channel_turn``
        # is a transient flag marking the turn _finish_player_turn
        # is resolving as a channel turn.
        self.aether_font: AetherFont | None = None
        self.font_channel: int = 0
        self._font_channel_hero: int = 0
        self._font_channel_hp: int | None = None
        self._font_channel_turn: bool = False
        # Forge room (core/forge.py): rare anvil, additive save.
        self.forge: Forge | None = None

        # Campfire rest site (core/campfire.py): at most one per
        # floor, placed last; additive save. ``_resting_safe`` is
        # transient: the firelight truce covers the enemy phase of
        # the turn spent choosing, then ends with the fire.
        self.campfires: list[Campfire] = []
        self._resting_safe = False


        # God shrines / patron (core/gods.py): at most one altar per
        # floor and one carried patron per run, saved additively.
        # The choice overlay ("god") is transient like other overlays.
        self.god_shrine: GodShrine | None = None
        self.patron_key: str | None = None


        # Wandering NPCs (core/npcs.py): this floor's friendly
        # ghost/peddler (at most one), the errand they offer, and
        # the hero's one active quest, which persists across
        # floors and turns in to any wanderer. Saved additively;
        # older saves load with none. The dialogue target is
        # transient UI, like the inspected enemy.
        self.npcs: list[Npc] = []
        self.npc_offer: NpcQuest | None = None
        self.npc_quest: NpcQuest | None = None
        self.dialogue_npc: Npc | None = None
        self._npc_announced = False

        # Room variety (core/room_features.py): solid pillars,
        # walkable biome decor, vault-chamber floor. Additive save.
        self.pillars: set[tuple[int, int]] = set()
        self.decor: dict[tuple[int, int], str] = {}
        self.vault_tiles: set[tuple[int, int]] = set()
        # Biome mechanics (core/biome_mechanics.py): terrain
        # features plus the shared lava-vent cycle timer (0 is
        # the telegraphed warning turn). Additive save.
        self.biome_features: list[BiomeFeature] = []
        self.vent_timer = VENT_CYCLE_TURNS - 1
        # Depth event (core/depth_events.py): this floor's modifier
        # or None; rolled in _generate_level, saved additively.
        self.floor_event: FloorEvent | None = None
        # Cursed floor (core/cursed_floors.py): this floor's curse
        # or None, plus its extra chest (the boss chest's dict
        # shape) when one was placed; rolled in _generate_level,
        # saved additively. The curse's effects are derived from
        # these two fields, never stored anywhere else.
        self.floor_curse: FloorCurse | None = None
        self.cursed_chest: dict | None = None
        # Floor layout (core/map_gen.py): classic rooms, cavern,
        # ring arena, or corridor maze; rolled in _generate_level
        # on its own stream (level seed + 21), saved additively.
        self.floor_layout: str = LAYOUT_CLASSIC

        self.merchant: Merchant | None = None
        # Shop overlay mode: False buys (the default every time the
        # shop opens), True sells carried consumables back. Transient
        # UI state like the overlay itself; never saved.
        self.shop_selling: bool = False

        self.stairs: tuple[int, int] = (0, 0)
        self.visible: set[tuple[int, int]] = set()
        self.explored: set[tuple[int, int]] = set()
        # Scroll of Mapping memory: tiles whose layout the map
        # charts without the hero ever seeing them. Deliberately
        # separate from ``explored`` — minimap markers, the main
        # board's dimmed memory, click-to-move, and companion
        # hints all key off true explored, so mapped tiles show
        # geometry only and surface nothing else. Per-floor like
        # explored: reset wherever a floor's explored is reset,
        # and saved additively so a mid-floor save keeps the chart.
        self.mapped_tiles: set[tuple[int, int]] = set()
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
        # Wild magic (core/wild_magic.py): surges suffered this run
        # and the last surge's key. Run state, saved additively;
        # the count also salts the deterministic surge roll.
        self.smoke_turns = 0
        # Item-wave-2 buff counters (core/consumables.py), saved
        # additively and persistent across floors; a fresh run
        # starts clear. _haste_parity alternates the skipped enemy
        # phase and is saved with the counters.
        self.haste_turns = 0
        self.stone_skin_turns = 0
        self.ward_turns = 0
        self.feast_turns = 0
        self._haste_parity = False
        # Adrenaline (core/consumables.py) is status-driven, not a
        # counter, but its skipped-phase parity is game state too:
        # it alternates the enemy phase the status suppresses and
        # is saved additively beside the haste parity.
        self._adrenaline_parity = False
        # Blood Moon (core/depth_events.py): on a blood-moon
        # floor foes gain a bonus phase every other hero turn;
        # this parity alternates the bonus phase and is saved
        # additively beside the haste/adrenaline parities. Floor
        # generation resets it, so a moon floor always opens with
        # a normal phase. _blood_moon_bonus_phase is transient
        # (True only while a bonus phase runs): foes holding a
        # telegraph hold it through the bonus phase instead of
        # resolving it — see _enemy_turns.
        self._blood_moon_parity = False
        self._blood_moon_bonus_phase = False
        self.wild_magic_surges = 0
        self.wild_magic_last: str | None = None
        # Hero abilities (core/abilities.py): ready-turn per ability
        # key, saved additively; a missing entry is ready. Dash
        # aiming and the dash's telegraph i-frames are transient:
        # aiming never survives a save/load, and i-frames last only
        # for the enemy phase right after the dash.
        self.ability_ready_turn: dict[str, int] = {}
        self.dash_mode = False
        self._dash_i_frames = False
        # Touch/mouse click-to-move (core/touch.py): the queued
        # auto-walk path (remaining tiles, destination last), the
        # enemy to bump-attack on arrival, and the safety snapshot
        # (visible enemies / HP) that interrupts the walk when new
        # danger appears. Transient UI, never saved; any key, tap
        # elsewhere, overlay, or new floor cancels it.
        self.touch_path: list[tuple[int, int]] = []
        self.touch_destination: tuple[int, int] | None = None
        self._touch_attack_target: Fighter | None = None
        self._touch_seen_enemy_ids: set[int] = set()
        self._touch_next_step_ms = 0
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
        # Whether a potion was drunk on this floor (the Dry Run
        # achievement); reset per floor, saved additively so a
        # loaded run cannot re-earn it for the same floor.
        self._potions_used_this_floor = False
        # Talents (core/talents.py): run-long picks offered 1-of-3
        # when a boss falls. Both lists are saved additively; older
        # saves load with none owned and no choice pending. A
        # pending offer opens the "talents" overlay until chosen.
        self.talents: list[str] = []
        self.pending_talents: list[str] = []
        # Relic slot (core/relics.py): one passive relic at a time,
        # saved additively by key; stat deltas are already folded
        # into the hero, so loading never reapplies them. A pending
        # swap choice and a declined relic (left on its tile) are
        # transient UI state, never saved.
        self.relic_key = ""
        self._pending_relic: Item | None = None
        self._relic_declined: tuple[str, tuple[int, int]] | None = None
        # Set when a poison tick shatters the hero's frozen status at
        # the start of an attempted action: statuses already ticked
        # for this turn, so _finish_player_turn must not tick again.
        self._pre_ticked_turn = False
        self.sounds: SoundBank | None = None
        # Run statistics observer (core/run_stats.py): per-floor
        # damage/kills/items/time, shown by the stats overlay and
        # persisted additively in save + history. Never read by rules.
        self.run_stats = RunStats()
        self._stats_started_at: float | None = time.monotonic()
        # End-of-run summary screen: raised when a run finishes
        # (death or victory-finish) and drawn over the end screen
        # until the first input dismisses it (see
        # dismiss_run_summary). Additive save field
        # ("summary_showing").
        self._summary_showing = False

        # Optional floor objective (core/quests.py); chosen per
        # floor in _generate_level, saved additively.
        self.quest: FloorQuest | None = None

        self._generate_level()
        if self.tutorial_active:
            # Starting the lesson counts as seen: quitting mid-way
            # must not force it again next launch (menu U reopens).
            self._mark_tutorial_seen()
        if not self.choosing_difficulty and not self.tutorial_active:
            self._speedrun_begin_run()

    # -- guided tutorial ------------------------------------------------

    def _reset_relic(self) -> None:
        """Clear the relic slot for a fresh hero (run start/tutorial)."""
        self.relic_key = ""
        self._pending_relic = None
        self._relic_declined = None
        if self.overlay == "relic":
            self.overlay = None

    @property
    def relic(self) -> Relic | None:
        """The carried relic definition, or None for an empty slot."""
        return relic_for_key(self.relic_key, load_relics())

    def _mark_tutorial_seen(self) -> None:
        if self.palette_path is not None:
            save_tutorial_seen_preference(True, self.palette_path)

    def tutorial_prompt(self) -> str:
        """Current lesson instruction, naming the active bindings."""
        prompts = {
            "move": ui_text(
                "tutorial.move",
                self.lang,
                keys=move_keys_text(self.keybindings),
            ),
            "attack": ui_text("tutorial.attack", self.lang),
            "bow": ui_text(
                "tutorial.bow",
                self.lang,
                shoot=self._key_text("shoot"),
                target=self._key_text("target"),
            ),
            "potion": ui_text(
                "tutorial.potion",
                self.lang,
                heal=self._key_text("heal", limit=1),
            ),
            "descend": ui_text(
                "tutorial.descend",
                self.lang,
                descend=self._key_text("descend", limit=1),
            ),
        }
        return prompts.get(self.tutorial_step, "")

    def _tutorial_opening_log(self) -> list[str]:
        return [
            ui_text(
                "tutorial.welcome", self.lang, seed=self.seed_label
            ),
            ui_text(
                "tutorial.lesson",
                self.lang,
                step=1,
                total=len(TUTORIAL_STEPS),
                prompt=self.tutorial_prompt(),
            ),
        ]

    def _reset_consumable_buffs(self) -> None:
        """Clear item-wave-2 buffs (fresh run/tutorial/class pick)."""
        self.haste_turns = 0
        self.stone_skin_turns = 0
        self.ward_turns = 0
        self.feast_turns = 0
        self._haste_parity = False
        self._adrenaline_parity = False
        self._blood_moon_parity = False
        self._refresh_buff_modifiers()

    def _refresh_buff_modifiers(self) -> None:
        """Fold buff counters into the hero's derived modifiers."""
        player = getattr(self, "player", None)
        if player is None:
            return
        player.attack_modifier = attack_modifier(
            stone_skin_turns=self.stone_skin_turns,
            feast_turns=self.feast_turns,
        )
        # Frailty (core/cursed_floors.py): this floor's curse
        # delta folds into the derived modifier the same way —
        # derived from the saved curse key at generation/load,
        # never saved itself. (getattr: this can run before the
        # curse fields exist during construction.)
        curse = getattr(self, "floor_curse", None)
        curse_delta = curse.defense_delta if curse is not None else 0
        player.defense_modifier = defense_modifier(
            haste_turns=self.haste_turns,
            stone_skin_turns=self.stone_skin_turns,
            feast_turns=self.feast_turns,
        ) + sum(
            # Status-carried defense deltas (fatigue's crash) fold
            # in here so the modifier stays derived, never saved.
            status.defense_delta
            for status in player.statuses
        ) + curse_delta
        player.warded = self.ward_turns > 0

    def start_tutorial(self) -> bool:
        """Start the guided tutorial from the run-start menu (0).

        Uses the difficulty/class currently selected on the menu;
        finishing or skipping then starts that run for real.
        """
        if not self.choosing_difficulty:
            return False
        self.arena_active = False
        self.tutorial_active = True
        self.tutorial_step = TUTORIAL_STEPS[0]
        self.choosing_difficulty = False
        self.entering_seed = False
        self.seed_entry = ""
        self.overlay = None
        self.inspected = None
        self._new_record_note = ""
        self._meta_unlock_note = ""
        self.level = 1
        self.turn_count = 0
        self.enemies_defeated = 0
        self.crafts_made = 0
        self._counted_kills = set()
        self.heroes[0] = self._starting_hero(0, self.hero_classes[0])
        self.inventories[0] = self._starting_inventory()
        self._sync_active_hero()
        self._reset_relic()
        self.smoke_turns = 0
        self.talents = []
        self.pending_talents = []
        self._reset_consumable_buffs()


        self.patron_key = None

        self._reset_quest()

        self.wild_magic_surges = 0
        self.wild_magic_last = None
        self.first_strike_ready = True
        self.class_quest_progress = 0
        self.log = self._tutorial_opening_log()
        self._death_announced = False
        self._summary_showing = False
        self._low_hp_warned = False
        self._generate_level()
        self._mark_tutorial_seen()
        self.speedrun_timer = SpeedrunTimer()
        self.speedrun_eligible = False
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
        self._meta_unlock_note = ""
        self.level = 1
        self.turn_count = 0
        self.enemies_defeated = 0
        self.crafts_made = 0
        self._counted_kills = set()
        self.heroes[0] = self._starting_hero(0, self.hero_classes[0])
        self.inventories[0] = self._starting_inventory()
        self._sync_active_hero()
        self._reset_relic()
        self.smoke_turns = 0
        self.talents = []
        self.pending_talents = []
        self._reset_consumable_buffs()


        self.patron_key = None

        self._reset_quest()

        self.wild_magic_surges = 0
        self.wild_magic_last = None
        self.first_strike_ready = True
        self.class_quest_progress = 0
        self.log = self._opening_log()
        self._death_announced = False
        self._summary_showing = False
        self._low_hp_warned = False
        self._generate_level()
        if completed:
            # After the log reset above, so the toast survives it;
            # before the completion line, which stays last.
            self.note_achievement_event("tutorial_completions")
        self.log.append(
            "Tutorial complete — good luck down there! "
            "(Press 0 on the menu to replay it.)"
            if completed
            else "Tutorial skipped — good luck down there! "
            "(Press 0 on the menu to replay it.)"
        )
        self._play("descend" if completed else "pickup")
        self._speedrun_begin_run()

    # -- arena mode ------------------------------------------------------

    def _arena_starting_inventory(self) -> dict[str, int]:
        """Class pack plus an arena ration: waves give no floor loot."""
        inventory = dict(self.class_settings.starting_inventory)
        inventory["health_potion"] = inventory.get("health_potion", 0) + 1
        return inventory

    def _arena_best_text(self) -> str:
        if self.arena_best is None:
            return "no arena best yet"
        return f"arena best: {self.arena_best.describe()}"

    def _arena_opening_log(self) -> list[str]:
        return [
            (
                "Arena — one room, escalating waves, score for "
                "every kill and cleared wave. A boss every fifth "
                "wave. Between waves: mend, take supplies, or "
                f"press on for bonus score. {self.seed_label}. "
                f"Difficulty: {self.difficulty_label}. "
                f"Class: {self.hero_class_label}. "
                f"Best: {self._arena_best_text()}."
            ),
            self._arena_wave_line(),
        ]

    def _arena_wave_line(self) -> str:
        count = wave_enemy_count(self.arena_wave)
        if wave_is_boss(self.arena_wave):
            return (
                f"Wave {self.arena_wave}: a boss and {count} "
                f"{'minion' if count == 1 else 'minions'} enter "
                "the arena!"
            )
        return (
            f"Wave {self.arena_wave}: {count} enemies enter "
            "the arena!"
        )

    def start_arena(self) -> bool:
        """Start arena mode from the run-start menu (A).

        Uses the difficulty/class/seed currently selected on the
        menu. The attempt is separate from dungeon runs: it never
        writes best-run records or past-runs history, only the
        arena best in its own file.
        """
        if not self.choosing_difficulty:
            return False
        self.arena_active = True
        # Ironman stakes belong to dungeon runs; an arena attempt
        # is separate (its own best file, its own score), so the
        # flag never follows the player into the arena.
        self.ironman = False
        self.tutorial_active = False
        self.tutorial_step = TUTORIAL_DONE
        self.choosing_difficulty = False
        self.entering_seed = False
        self.seed_entry = ""
        self.overlay = None
        self.inspected = None
        self._new_record_note = ""
        self.arena_wave = 1
        self.arena_score = 0
        self.arena_waves_cleared = 0
        self.arena_awaiting_choice = False
        self._arena_best_recorded = False
        self.level = 1
        self.turn_count = 0
        self.enemies_defeated = 0
        self._counted_kills = set()
        self.heroes[0] = self._starting_hero(0, self.hero_classes[0])
        self.inventories[0] = self._arena_starting_inventory()
        self._sync_active_hero()
        self.smoke_turns = 0
        self.ability_ready_turn = {}
        self.dash_mode = False
        self._dash_i_frames = False
        self.items = []
        self.log = self._arena_opening_log()
        self._death_announced = False
        self._summary_showing = False
        self._low_hp_warned = False
        self._generate_level()
        self._play("boss")
        return True

    def arena_choice_lines(self) -> list[str]:
        """Between-wave choice overlay text (keys 1/2/3)."""
        heal = heal_choice_amount(self.player.max_hp)
        next_wave = self.arena_wave + 1
        next_count = wave_enemy_count(next_wave)
        next_text = (
            f"a boss and {next_count} minions"
            if wave_is_boss(next_wave)
            else f"{next_count} enemies"
        )
        return [
            (
                f"Wave {self.arena_wave} cleared! "
                f"Score {self.arena_score}. Choose your breather:"
            ),
            (
                f"1. Mend — restore {heal} HP "
                f"(now {self.player.hp}/{self.player.max_hp})."
            ),
            (
                "2. Supplies — a Health Potion, "
                f"{ARENA_SUPPLY_ARROWS} arrows, and a Smoke Bomb."
            ),
            (
                "3. Press on — no breather, "
                f"+{press_on_bonus(self.arena_wave)} bonus score."
            ),
            f"Next: wave {next_wave} — {next_text}.",
            "Press 1, 2, or 3. Choosing is free; no turn passes.",
        ]

    def choose_arena_reward(self, choice: str) -> bool:
        """Take a between-wave choice and start the next wave.

        Free (no turn passes, statuses already expired in the
        breather). Only valid while the choice is pending, so a
        stray key can never skip a wave or double-apply a reward.
        """
        if (
            not self.arena_active
            or not self.arena_awaiting_choice
            or choice not in ARENA_CHOICES
            or not self.player.is_alive
        ):
            return False
        if choice == "heal":
            healed = min(
                heal_choice_amount(self.player.max_hp),
                self.player.max_hp - self.player.hp,
            )
            self.player.hp += healed
            self.log.append(
                f"You mend your wounds (+{healed} HP)."
                if healed
                else "You mend, though you were already whole."
            )
            self._play("potion")
        elif choice == "supplies":
            self.inventory["health_potion"] = (
                self.inventory.get("health_potion", 0) + 1
            )
            self.inventory["arrows"] = (
                self.inventory.get("arrows", 0) + ARENA_SUPPLY_ARROWS
            )
            self.inventory["smoke_bomb"] = (
                self.inventory.get("smoke_bomb", 0) + 1
            )
            self.log.append(
                "Supplies: a Health Potion, "
                f"{ARENA_SUPPLY_ARROWS} arrows, and a Smoke Bomb."
            )
            self._play("pickup")
        else:  # press_on
            bonus = press_on_bonus(self.arena_wave)
            self.arena_score += bonus
            self.log.append(
                f"You press on without a breather (+{bonus} score)."
            )
            self._play("descend")
        self.arena_awaiting_choice = False
        self.overlay = None
        self.arena_wave += 1
        self.level = self.arena_wave
        self._generate_level()
        self.log.append(self._arena_wave_line())
        if wave_is_boss(self.arena_wave):
            boss = self.living_boss()
            if boss is not None:
                self.log.append(
                    f"Warning: {boss.name} has entered the arena!"
                )
                if self.lore:
                    taunt = boss_taunt(boss.key, "arrival", self.lang)
                    if taunt:
                        self.log.append(taunt)
            self._play("boss")
        self._check_low_hp()
        return True

    def _arena_wave_cleared(self) -> None:
        """Open the breather choice when a wave falls (exactly once)."""
        bonus = wave_clear_bonus(self.arena_wave)
        self.arena_score += bonus
        self.arena_waves_cleared = self.arena_wave
        self.arena_awaiting_choice = True
        self.overlay = "arena"
        # The breather expires lingering statuses and smoke, so a
        # poison tick can never kill the hero mid-choice and the
        # mend/supplies/press-on trade is the whole decision.
        self.player.statuses = []
        self.smoke_turns = 0
        self.cancel_targeting(log=False)
        self.dash_mode = False
        self.log.append(
            f"Wave {self.arena_wave} cleared! (+{bonus} score) "
            f"Score: {self.arena_score}."
        )
        self.log.append(
            "Choose: 1 mend, 2 supplies, 3 press on for "
            f"+{press_on_bonus(self.arena_wave)} score."
        )
        self._play("pickup")

    def _record_arena_best(self) -> None:
        """Persist the arena best once (death or quitting by restart)."""
        if (
            not self.arena_active
            or self._arena_best_recorded
            or self.arena_score <= 0
        ):
            return
        self._arena_best_recorded = True
        if self.arena_records_path is None:
            # Direct construction: keep the best in memory only.
            candidate = ArenaBest(
                score=self.arena_score,
                wave=self.arena_wave,
                kills=self.enemies_defeated,
                turns=self.turn_count,
                seed=self.seed,
                difficulty=self.difficulty,
                hero_class=self.hero_class,
            )
            if candidate.beats(self.arena_best):
                self.arena_best = candidate
                self._new_record_note = "New arena best!"
            return
        update = update_arena_best(
            self.arena_records_path,
            score=self.arena_score,
            wave=self.arena_wave,
            kills=self.enemies_defeated,
            turns=self.turn_count,
            seed=self.seed,
            difficulty=self.difficulty,
            hero_class=self.hero_class,
        )
        if update.is_new_best:
            self.arena_best = update.current
            self._new_record_note = "New arena best!"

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
            ui_text(
                "tutorial.lesson",
                self.lang,
                step=step_number(next_step),
                total=len(TUTORIAL_STEPS),
                prompt=self.tutorial_prompt(),
            )
        )

    def _reset_replay_recorder(self) -> None:
        """Start recording this run from its seed + difficulty."""
        self.replay_path = None
        self.replay_note = ""
        self.replay_recorder = (
            ReplayRecorder(
                seed=self.seed,
                difficulty=self.difficulty,
                daily=self.daily,
                game_version=__version__,
            )
            if self.replay_dir is not None
            else None
        )

    def record_input(self, action: str) -> bool:
        """Note one canonical input for the replay, if recording.

        Presentation-only actions are filtered by the recorder;
        inputs after death are not part of the finished run.
        """
        if self.replay_recorder is None or not self.player.is_alive:
            return False
        return self.replay_recorder.record(action)

    def replay_result(self) -> ReplayResult:
        """Current end state, as recorded/verified in a replay."""
        return ReplayResult(
            outcome="alive" if self.player.is_alive else "fallen",
            depth=self.level,
            kills=self.enemies_defeated,
            turns=self.turn_count,
            hero_hp=max(0, self.player.hp),
            hero_position=self.player.position,
        )

    def t(self, _key: str, **values: object) -> str:
        """Translate a UI string key into the game's language."""
        return translate(self.lang, _key, **values)

    @property
    def difficulty_label(self) -> str:
        return difficulty_settings(self.difficulty).label

    @property
    def settings(self):
        """Difficulty scaling with ascension modifiers folded in."""
        # Base through main.difficulty_settings so tools that
        # monkeypatch it (balance sim) keep working at every tier.
        return effective_settings(
            self.difficulty,
            self.ascension,
            base=difficulty_settings(self.difficulty),
        )

    @property
    def ascension_label(self) -> str:
        return ascension_label(self.ascension)

    @property
    def best_depth(self) -> int:
        """Deepest recorded run on any difficulty (unlock source)."""
        depths = [record.depth for record in self.records.values()]
        depths += [
            record.depth
            for per_tier in self.ascension_records.values()
            for record in per_tier.values()
        ]
        return max(depths, default=0)

    @property
    def unlocked_ascension(self) -> int:
        return unlocked_ascension(self.best_depth)

    def cycle_ascension(self, step: int) -> bool:
        """Menu +/-: pick an unlocked tier before the run starts.

        Locked tiers are refused (the menu line names the depth
        that unlocks the next one); an explicit --ascension launch
        may start above the unlocked tier, and cycling down from
        there is always allowed. The floor regenerates so the
        preview enemies already carry the tier's scaling; the seed
        and layout are unchanged.
        """
        if not self.choosing_difficulty:
            return False
        target = self.ascension + step
        if target < 0 or target > MAX_ASCENSION:
            return False
        if step > 0 and target > self.unlocked_ascension:
            return False
        self.ascension = target
        self.level = 1
        self.log = self._opening_log()
        self._generate_level()
        return True

    @property
    def class_settings(self):
        """Starting profile/trait for this run's hero class."""
        return hero_class_settings(self.hero_class)

    @property
    def hero_class_label(self) -> str:
        return self.class_settings.label

    @property
    def run_perk(self) -> Perk | None:
        """Perk this run/preview hero starts with, or None.

        Derived from the profile selection, except in the guided
        tutorial, which always teaches with the classic hero so
        its lessons (and wound arithmetic) never shift. The
        selection itself is only changeable from the profile
        overlay; mid-run it names the *next* run's perk, while
        ``_run_perk_key`` (saved additively) names this run's.
        """
        if self.tutorial_active:
            return None
        return active_perk(self.profile)

    @property
    def patron(self):
        """The carried patron (core/gods.py), or None."""
        return patron_for_key(self.patron_key)

    @property
    def mode_settings(self):
        return run_mode_settings(self.run_mode)

    @property
    def run_mode_label(self) -> str:
        return self.mode_settings.label

    @property
    def score(self) -> int:
        return ironman_score(
            run_score(
                self.level,
                self.enemies_defeated,
                victory=self.victory_achieved,
            ),
            self.ironman,
        )

    def toggle_run_mode(self) -> str:
        """Flip Expedition/Endless from the start menu (key E).

        Only valid while the menu is open, so the goal can never
        change mid-run. The floor is not regenerated: generation
        and spawns are mode-independent.
        """
        if not self.choosing_difficulty:
            return self.run_mode
        self.run_mode = next_run_mode(self.run_mode)
        self.log = self._opening_log()
        return self.run_mode

    def toggle_ironman(self) -> bool:
        """Flip Ironman from the start menu (key B).

        Only valid while the menu is open, so the stakes can
        never change mid-run: an ironman run is ironman from its
        first floor or not at all. Nothing about the dungeon
        changes — only what its saves are worth and what it
        scores (see core/ironman.py).
        """
        if not self.choosing_difficulty:
            return self.ironman
        self.ironman = not self.ironman
        self.log = self._opening_log()
        return self.ironman


    @property
    def daily_modifier_label(self) -> str | None:
        return (
            self.daily_modifier.label if self.daily_modifier else None
        )

    def daily_best_text(self, on: date | None = None) -> str:
        """Best daily result for a date (default: this run's/today)."""
        day = on or self.daily_date or date.today()
        record = self.daily_records.get(day.isoformat())
        if record is None:
            return "no best yet"
        modifier = modifier_for_key(record.modifier)
        label = modifier.label if modifier else record.modifier
        return f"best: {record.describe()} ({label})"

    def daily_today_line(self, on: date | None = None) -> str | None:
        """Today's daily status for the records screen, or ``None``.

        ``None`` when the player has no daily history at all (the
        records screen stays exactly as it was) or when today's
        best is the latest daily record, which ``records_lines``
        already shows. Otherwise the line names today — the
        player's local date, injectable via ``on`` for tests — as
        not attempted yet, or with today's best when a later-dated
        record is the latest one on file.
        """
        if not self.daily_records:
            return None
        day = on if on is not None else date.today()
        key = day.isoformat()
        record = self.daily_records.get(key)
        if record is not None and max(self.daily_records) == key:
            return None
        if record is None:
            return self.t(
                "records_daily_today_none",
                date=key,
                modifier=modifier_for_date(day).label,
            )
        modifier = modifier_for_key(record.modifier)
        label = modifier.label if modifier else record.modifier
        result = (
            f"{record.describe()} "
            f"({DIFFICULTIES[record.difficulty].label} "
            f"{HERO_CLASSES[record.hero_class].label})"
        )
        return self.t(
            "records_daily_today_best",
            date=key,
            modifier=label,
            result=result,
        )

    def _starting_hero(
        self, index: int = 0, hero_class: str | None = None
    ) -> Fighter:
        """Fresh hero for a class (position set by floor gen).

        The selected starting perk (core/meta.py) rides along for
        player 1: +max HP / +attack / steadied, exactly one perk,
        never in the tutorial. A Fragile daily halves max HP here
        too (applied after the perk bonus), so the modifier can
        never be dodged or double-applied. Single player is index
        0 named "Hero" in the classic gold, exactly as before;
        co-op names/tints P1/P2 so log lines and the board always
        say who acted. Generation and spawns never see any of it.
        """
        settings = hero_class_settings(
            hero_class if hero_class is not None else self.hero_class
        )
        perk = self.run_perk if index == 0 else None
        if index == 0:
            self._run_perk_key = perk.key if perk is not None else None
        max_hp = modifier_max_hp(
            settings.max_hp + (perk.max_hp_bonus if perk else 0),
            self.daily_modifier,
        )
        return Fighter(
            name=player_label(index) if self.coop else "Hero",
            hp=max_hp,
            max_hp=max_hp,
            attack=settings.attack + (perk.attack_bonus if perk else 0),
            defense=settings.defense,
            speed=settings.speed,
            color=PLAYER_COLORS[index] if self.coop else COLOR_PLAYER,
            armor_bonus=settings.armor_bonus,
            armor_key=settings.armor_key,
            armor_name=settings.armor_name,
            stun_immunity=perk.stun_immunity if perk else 0,
        )

    def _starting_inventory(self) -> dict[str, int]:
        """Class starting pack plus the selected perk's item."""
        return apply_perk_to_inventory(
            self.run_perk, self.class_settings.starting_inventory
        )

    def choose_meta_perk(self, key: str | None) -> bool:
        """Select the starting perk for the next run (profile screen).

        ``key`` is a perk key or None for off. Locked/unknown
        perks are refused (False, nothing changes). The choice
        persists to the profile file when one is in play, and on
        the run-start menu the preview hero/pack rebuild at once
        so the menu shows exactly what will start; mid-run the
        current hero is untouched and the perk applies to the
        next run. Free action, never spends a turn.
        """
        chosen = select_perk(self.profile, key)
        if chosen is None:
            if key is not None and key in PERKS:
                self.log.append(
                    f"{PERKS[key].label} is locked — "
                    f"{PERKS[key].requirement_text} to unlock it."
                )
            return False
        self.profile = chosen
        if self.profile_path is not None:
            save_profile(self.profile_path, self.profile)
        perk = active_perk(self.profile)
        self.log.append(
            f"Starting perk: {perk.label} — {perk.description}"
            if perk is not None
            else "Starting perk: off (classic start)."
        )
        if self.choosing_difficulty:
            self.heroes[0] = self._starting_hero(0, self.hero_classes[0])
            self.inventories[0] = self._starting_inventory()
            self._sync_active_hero()
        return True

    def toggle_meta_perks(self) -> bool:
        """Flip the perk master toggle, remembering the selection.

        Free action from the profile screen; on the menu the
        preview hero/pack rebuild like a selection change.
        """
        self.profile = set_perks_enabled(
            self.profile, not self.profile.perks_enabled
        )
        if self.profile_path is not None:
            save_profile(self.profile_path, self.profile)
        perk = active_perk(self.profile)
        if not self.profile.perks_enabled:
            self.log.append("Starting perks: off (classic start).")
        elif perk is not None:
            self.log.append(
                f"Starting perks: on ({perk.label} selected)."
            )
        else:
            self.log.append(
                "Starting perks: on (none selected; pick one here)."
            )
        if self.choosing_difficulty:
            self.heroes[0] = self._starting_hero(0, self.hero_classes[0])
            self.inventories[0] = self._starting_inventory()
            self._sync_active_hero()
        return self.profile.perks_enabled

    # -- hotseat co-op roster -------------------------------------------
    # ``heroes``/``inventories``/``hero_classes`` hold both players;
    # ``player``/``inventory``/``hero_class`` alias the active one.

    @property
    def player_count(self) -> int:
        return 2 if self.coop else 1

    @property
    def active_label(self) -> str:
        return player_label(self.active_player)

    def _alive_flags(self) -> list[bool]:
        return [hero.is_alive for hero in self.heroes[: self.player_count]]

    @property
    def party_defeated(self) -> bool:
        """Both heroes fallen (in single player: the hero fell)."""
        if not self.coop:
            return not self.player.is_alive
        return party_defeated(self._alive_flags())

    def _sync_active_hero(self) -> None:
        """Point player/inventory/hero_class at the active hero."""
        self.player = self.heroes[self.active_player]
        self.inventory = self.inventories[self.active_player]
        self.hero_class = self.hero_classes[self.active_player]

    def _reset_heroes(self) -> None:
        """Fresh roster for the current classes; P1 opens."""
        self.heroes = [
            self._starting_hero(index, self.hero_classes[index])
            for index in range(2)
        ]
        self.inventories = [
            (
                self._arena_starting_inventory()
                if self.arena_active
                else self._starting_inventory()
            )
            if index == 0
            else hero_class_settings(
                self.hero_classes[index]
            ).starting_inventory
            for index in range(2)
        ]
        self.active_player = 0
        self._fallen_announced = [False, False]
        self._low_hp_warned_by = [False, False]
        self._sync_active_hero()

    def _set_active_player(self, index: int, *, announce: bool = True) -> None:
        """Hand the turn (and camera/FOV/HUD focus) to a hero."""
        self.active_player = index
        self._sync_active_hero()
        self.cancel_targeting(log=False)
        self.inspected = None
        if self.grid:
            self._update_fov()
            self._spot_traps()
        if announce and self.coop:
            self.log.append(
                f"{self.active_label}'s turn "
                f"({'WASD' if index == 0 else 'arrows/numpad'})."
            )

    def toggle_coop(self) -> bool:
        """Flip hotseat co-op from the start menu (H); free.

        Only valid while the menu is open, so a run's player count
        can never change mid-floor. The floor regenerates from the
        same seed (generation is player-count independent; P2 simply
        spawns beside P1), and both heroes reset fresh.
        """
        if not self.choosing_difficulty:
            return self.coop
        self.coop = not self.coop
        self._reset_heroes()
        self.level = 1
        self.turn_count = 0
        self.enemies_defeated = 0
        self.smoke_turns = 0
        self._death_announced = False
        self._summary_showing = False
        self.log = self._opening_log()
        self._generate_level()
        return self.coop

    def choose_hero_class(
        self, hero_class: str, player_index: int = 0
    ) -> bool:
        """Pick a hero class from the start menu (4/5/6/7/8, P2: 7/8/9).

        Only valid while the menu is open, so class can never be
        changed mid-run. The floor is not regenerated: generation
        and spawns are class-independent, so the same seed is the
        same dungeon for every class. The menu stays open so the
        player still picks a difficulty. In co-op each hero picks
        their own class; positions are preserved.
        """
        if (
            not self.choosing_difficulty
            or not isinstance(hero_class, str)
            or hero_class not in HERO_CLASSES
        ):
            return False
        if player_index not in (0, 1) or (player_index == 1 and not self.coop):
            return False
        if player_index == 0:
            self.hero_class = hero_class
            self.menu_cursor = HERO_CLASS_ORDER.index(hero_class)
            self.talents = []
            self.pending_talents = []
            self.patron_key = None
            self.first_strike_ready = True
            self.class_quest_progress = 0
        position = self.heroes[player_index].position
        self.hero_classes[player_index] = hero_class
        self.heroes[player_index] = self._starting_hero(
            player_index, hero_class
        )
        self.heroes[player_index].position = position
        self.inventories[player_index] = (
            self._starting_inventory()
            if player_index == 0
            else hero_class_settings(hero_class).starting_inventory
        )
        self._sync_active_hero()
        if player_index == 0:
            self._reset_relic()
        self.log = self._opening_log()
        self._play("ui_click")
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

    def _biome_mechanic_short(self) -> str:
        """Short help-line rule for this floor's biome mechanic."""
        return {
            "mossy_depths": "moss patches heal, then wither",
            "ember_halls": "vents erupt after a ! warning",
            "frost_vault": "slick ice slides you 1 tile",
            "aether_deep": "rifts blink between twins",
        }.get(self.biome.key, "shifts every 2 depths")

    @property
    def vent_warning(self) -> bool:
        """True on the telegraphed turn before vents erupt."""
        return self.vent_timer == 0 and any(
            f.kind == "lava_vent" for f in self.biome_features
        )

    @property
    def seed_label(self) -> str:
        """Menu/log seed wording, naming a daily seed as daily."""
        if self.daily:
            return self.t("daily_seed", seed=self.seed)
        return self.t("seed", seed=self.seed)

    @property
    def palette_label(self) -> str:
        return self.t(f"palette_{self.palette}")

    def toggle_palette(self) -> str:
        """Cycle default/colorblind/high-contrast palette; free.

        Reachable from the difficulty menu (C) and in game (the
        remappable ``palette`` action, default C). Never spends a turn
        or wastes a stunned recovery. Persists to the settings file
        when the front end provided one; a failed write is logged and
        the in-memory choice still applies.
        """
        self.palette = next_palette(self.palette)
        message = self.t("palette_msg", label=self.palette_label)
        if self.palette_path is not None and not save_palette_preference(
            self.palette, self.palette_path
        ):
            message += self.t("pref_save_failed")
        self.log.append(message)
        return self.palette

    def toggle_large_text(self) -> bool:
        """Flip the large-text HUD; a free action, persisted like palette.

        Reachable from the difficulty menu (T) and in game (the
        remappable ``large_text`` action, default T), or at launch
        with ``--large-text``. Never spends a turn.
        """
        self.large_text = not self.large_text
        message = self.t(
            "large_text_on" if self.large_text else "large_text_off"
        )
        if self.palette_path is not None and not save_large_text_preference(
            self.large_text, self.palette_path
        ):
            message += self.t("pref_save_failed")
        self.log.append(message)
        return self.large_text

    @property
    def ui_scale_label(self) -> str:
        return ui_scale_label(self.ui_scale)

    def cycle_ui_scale(self) -> int:
        """Cycle UI text scale 100% -> 125% -> 150%; free, persisted.

        Reachable from the difficulty menu (fixed **F7**) and in
        game (the remappable ``ui_scale`` action, default F7), or
        at launch with ``--ui-scale``. Presentation only: HUD/menu
        text grows and the window's HUD strip grows with it (the
        main loop re-applies the display mode); rules, seeds, and
        saves are untouched. Never spends a turn.
        """
        self.ui_scale = next_ui_scale(self.ui_scale)
        message = (
            f"UI scale: {self.ui_scale_label} "
            f"({self._key_text('ui_scale')} cycles)."
        )
        if self.palette_path is not None and not save_ui_scale_preference(
            self.ui_scale, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.ui_scale

    @property
    def sound_label(self) -> str:
        return self.t("off") if self.muted else self.t("on")

    def toggle_mute(self) -> bool:
        """Flip sound on/off; a free action, persisted like palette.

        Reachable from the difficulty menu (M) and in game (the
        remappable ``mute`` action, default M), or at launch with
        ``--mute``. Silences the procedural sound effects and pauses
        the music loop; never
        spends a turn or wastes a stunned/frozen recovery.
        """
        self.muted = not self.muted
        if self.sounds is not None:
            self.sounds.set_muted(self.muted)
        message = self.t("sound_off" if self.muted else "sound_on")
        if self.palette_path is not None and not save_muted_preference(
            self.muted, self.palette_path
        ):
            message += self.t("pref_save_failed")
        self.log.append(message)
        return self.muted

    @property
    def music_label(self) -> str:
        return "on" if self.music_enabled else "off"

    def toggle_music(self) -> bool:
        """Flip the ambient music loop; a free action, persisted.

        Reachable from the difficulty menu (fixed **F8**) and in
        game (the remappable ``music`` action, default F8), or at
        launch with ``--music`` / ``--no-music``. Independent of the
        mute toggle: music can be off while effects play, and mute
        pauses whichever track is current. Never spends a turn.
        """
        self.music_enabled = not self.music_enabled
        setter = getattr(self.sounds, "set_music_enabled", None)
        if setter is not None:
            setter(self.music_enabled)
            self.sync_music()
        message = (
            "Music: on (F8 toggles)."
            if self.music_enabled
            else "Music: off (F8 toggles)."
        )
        if self.palette_path is not None and not save_music_preference(
            self.music_enabled, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.music_enabled

    @property
    def dynamic_music_label(self) -> str:
        return "on" if self.dynamic_music else "off"

    def toggle_dynamic_music(self) -> bool:
        """Flip the reactive music layers; a free action, persisted.

        On (the default), the pulse/arpeggio layers follow the
        fight — swelling as visible danger rises, holding through
        a few quiet seconds, then settling. Off, the layers hold
        their calm mix no matter what the floor holds; the bed's
        ambient/boss crossfade still plays exactly as before.
        Independent of the music toggle and the mute: either of
        those silences everything regardless of this setting.
        Reachable at launch with ``--dynamic-music`` /
        ``--no-dynamic-music`` and listed on the settings screen.
        Never spends a turn.
        """
        self.dynamic_music = not self.dynamic_music
        message = (
            "Dynamic music: on (the score follows the fight)."
            if self.dynamic_music
            else "Dynamic music: off (the score stays calm)."
        )
        if self.palette_path is not None and not (
            save_dynamic_music_preference(
                self.dynamic_music, self.palette_path
            )
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.dynamic_music

    def desired_music_track(self) -> str:
        """"boss" while a seen boss still lives, else "ambient".

        Seeing the boss latches the tense track for the floor (see
        ``music_enabled``); an unseen boss never leaks through the
        music, and the ambient loop returns when it falls.
        """
        boss = self.living_boss()
        if boss is not None and boss.position in self.visible:
            self._boss_music_latched = True
        if boss is not None and self._boss_music_latched:
            return "boss"
        return "ambient"

    def sync_music(self) -> str:
        """Point the sound bank at the desired track; idempotent.

        The main loop calls this every frame, so descending, boss
        sightings/kills, load, and restart all switch tracks with no
        bookkeeping at each site. Banks without music support (test
        fakes) are skipped.
        """
        track = self.desired_music_track()
        setter = getattr(self.sounds, "set_music_track", None)
        if setter is not None:
            setter(track)
        return track

    def music_state(self) -> MusicState:
        """Visible-danger snapshot for the dynamic music layers.

        Only enemies in the field of view count (an unseen boss
        must not leak through the score), and the menu, tutorial,
        and death screen are calm whatever the floor holds. A boss
        already met on this floor reports ``boss_engaged`` for as
        long as it lives, so the fight's intensity survives it
        stepping out of view.
        """
        calm = (
            self.choosing_difficulty
            or self.tutorial_active
            or not self.player.is_alive
        )
        visible = [] if calm else self.visible_enemies()
        return MusicState(
            biome_key=self.biome.key,
            visible_enemies=len(visible),
            aiming_enemies=sum(1 for enemy in visible if enemy.aiming),
            boss_visible=any(enemy.is_boss for enemy in visible),
            # A joined boss fight is combat until the boss falls,
            # even while it is briefly out of view; the latch is
            # set only by an actual sighting, so an unseen boss
            # still cannot leak through the score.
            boss_engaged=(
                self._boss_music_latched
                and self.living_boss() is not None
            ),
            hp_fraction=(
                self.player.hp / self.player.max_hp
                if self.player.max_hp > 0
                else 1.0
            ),
            calm=calm,
        )

    def update_music_layers(self, dt_seconds: float) -> None:
        """Feed the frame's danger snapshot to the bank's layers.

        The main loop calls this every frame beside ``sync_music``;
        banks without layer support (test fakes) are skipped.
        With the dynamic-music preference off, the snapshot is
        calmed first, so the layers hold their calm mix whatever
        the floor holds (the bed's crossfade is unaffected).
        """
        updater = getattr(self.sounds, "update_music_layers", None)
        if updater is not None:
            state = self.music_state()
            if not self.dynamic_music:
                state = MusicState(biome_key=state.biome_key, calm=True)
            updater(state, dt_seconds)

    @property
    def fullscreen_label(self) -> str:
        return self.t("on_f") if self.fullscreen else self.t("off_f")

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
        message = self.t(
            "fullscreen_on" if self.fullscreen else "fullscreen_off"
        )
        if self.palette_path is not None and not save_fullscreen_preference(
            self.fullscreen, self.palette_path
        ):
            message += self.t("pref_save_failed")
        self.log.append(message)
        return self.fullscreen

    @property
    def lighting_label(self) -> str:
        return self.t("on_f") if self.lighting else self.t("off_f")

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
        message = self.t(
            "lighting_on" if self.lighting else "lighting_off"
        )
        if self.palette_path is not None and not save_lighting_preference(
            self.lighting, self.palette_path
        ):
            message += self.t("pref_save_failed")
        self.log.append(message)
        return self.lighting

    @property
    def motion_label(self) -> str:
        return self.t("motion_reduced" if self.reduced_motion else "motion_full")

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
        message = self.t(
            "motion_on" if self.reduced_motion else "motion_off"
        )
        if self.palette_path is not None and not save_reduced_motion_preference(
            self.reduced_motion, self.palette_path
        ):
            message += self.t("pref_save_failed")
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
        message = self.t(
            "effects_msg", label=self.effects_intensity_label
        )
        if self.reduced_motion and self.effects_intensity:
            message += self.t("effects_motion_note")
        if self.palette_path is not None and (
            not save_effects_intensity_preference(
                self.effects_intensity, self.palette_path
            )
        ):
            message += self.t("pref_save_failed")
        self.log.append(message)
        return self.effects_intensity

    def toggle_chromatic_flash(self) -> bool:
        """Flip the chromatic hit flash; a free action, persisted.

        Reachable from the difficulty menu (fixed **F8**) and in
        game (the remappable ``chromatic_flash`` action, default
        backquote), or at launch with ``--chromatic-flash`` /
        ``--no-chromatic-flash``. The flash is pure juice: off
        loses no information (damage arc/chevron/shake/number
        still mark the hit), and effects intensity 0 or reduced
        motion remove it even while the option is on.
        Presentation only; toggling never spends a turn.
        """
        self.chromatic_flash = not self.chromatic_flash
        message = (
            "Chromatic hit flash: on (F8 toggles)."
            if self.chromatic_flash
            else "Chromatic hit flash: off (F8 toggles)."
        )
        if self.palette_path is not None and (
            not save_chromatic_flash_preference(
                self.chromatic_flash, self.palette_path
            )
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.chromatic_flash

    @property
    def brightness_label(self) -> str:
        return self.t(f"brightness_{self.brightness}")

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
        message = self.t("brightness_msg", label=self.brightness_label)
        if self.palette_path is not None and not save_brightness_preference(
            self.brightness, self.palette_path
        ):
            message += self.t("pref_save_failed")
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

    @property
    def active_seasonal_event(self) -> SeasonalEvent | None:
        """The festival dressing this run right now, or None.

        None means either no festival window/forced event, or the
        player toggled seasonal events off — in which case the
        resolved event and offering state are kept, hidden and
        inert, so toggling back on restores them exactly.
        """
        return self._seasonal_event if self.seasonal_events else None

    @property
    def seasonal_label(self) -> str:
        return "on" if self.seasonal_events else "off"

    def _seasonal_claimed_tiles(self) -> set[tuple[int, int]]:
        """Tiles the offering placement must never claim."""
        claimed = {self.player.position, self.stairs}
        claimed.update(enemy.position for enemy in self.enemies)
        claimed.update(item.position for item in self.items)
        claimed.update(trap.position for trap in self.traps)
        claimed.update(shrine.position for shrine in self.shrines)
        for door in self.doors:
            claimed.add(door.position)
            claimed.add(door.alcove)
        claimed.update(self.pillars)
        claimed.update(self.decor)
        claimed.update(self.vault_tiles)
        if self.aether_font is not None:
            claimed.add(self.aether_font.position)
        return claimed

    def _place_seasonal_offering(self) -> None:
        """Place this floor's offering (own stream, level seed + 19)."""
        self.seasonal_offering = None
        self.seasonal_offering_claimed = False
        if self._seasonal_event is None or self.tutorial_active:
            return
        self.seasonal_offering = place_seasonal_offering(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 19,
            occupied=self._seasonal_claimed_tiles(),
        )

    def toggle_seasonal_events(self) -> bool:
        """Flip seasonal dressing/offering; a free action, persisted.

        Default F8 (remappable ``seasonal``), also fixed on the
        menu; launch with ``--seasonal-events`` /
        ``--no-seasonal-events``, force a festival with
        ``--seasonal-event KEY``. Turning it on resolves the
        calendar if needed and places this floor's offering if
        the floor was generated without one; turning it off hides
        the dressing and makes the offering inert without
        forgetting whether it was claimed.
        """
        self.seasonal_events = not self.seasonal_events
        if self.seasonal_events:
            if self._seasonal_event is None:
                self._seasonal_event = resolve_seasonal_event(
                    self.seasonal_event_choice, self.seasonal_date
                )
            if (
                self._seasonal_event is not None
                and self.seasonal_offering is None
                and not self.tutorial_active
                and self.grid
            ):
                self._place_seasonal_offering()
            event = self.active_seasonal_event
            message = (
                f"Seasonal events on: {event.name}. {event.announcement} "
                f"Step onto the {event.offering_name} [{event.glyph}] "
                f"while hurt to restore {OFFERING_HEAL} HP, once "
                f"per floor. ({self._key_text('seasonal')} toggles.)"
                if event is not None
                else (
                    "Seasonal events on: no festival is active "
                    f"today. ({self._key_text('seasonal')} toggles.)"
                )
            )
        else:
            message = (
                "Seasonal events off: festival dressing hidden, "
                f"offering inert. ({self._key_text('seasonal')} "
                "toggles.)"
            )
        if self.palette_path is not None and not (
            save_seasonal_events_preference(
                self.seasonal_events, self.palette_path
            )
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.seasonal_events

    def _step_on_seasonal_offering(self) -> bool:
        """Claim (or decline) the offering the hero just stepped onto.

        Hurt restores ``OFFERING_HEAL`` HP once per floor; full HP
        stays ready, like a healing shrine. The move that stepped
        here is the turn either way. Inert while seasonal events
        are toggled off, and never triggers from a distance.
        """
        event = self.active_seasonal_event
        if (
            event is None
            or not self.player.is_alive
            or self.seasonal_offering is None
            or self.player.position != self.seasonal_offering
        ):
            return False
        if self.seasonal_offering_claimed:
            self.log.append(
                f"The {event.offering_name} is spent and quiet."
            )
            return False
        healed = min(OFFERING_HEAL, self.player.max_hp - self.player.hp)
        if healed <= 0:
            self.log.append(
                f"The {event.offering_name} glows, but you are "
                "already at full health. It stays ready — step "
                "onto it when hurt."
            )
            return False
        self.player.hp += healed
        self.seasonal_offering_claimed = True
        self.log.append(
            f"You step onto the {event.offering_name} and it "
            f"restores {healed} HP. The offering goes quiet."
        )
        self._play("shrine")
        self.visual_effects.queue_burst("pickup", self.player.position)
        return True

    def _seasonal_offering_exclusion(self) -> list[tuple[int, int]]:
        """Offering tile blink/teleport must not land on by accident.

        Only while ready and active: a claimed or toggled-off
        offering is ordinary floor, like a spent shrine.
        """
        if (
            self.active_seasonal_event is not None
            and self.seasonal_offering is not None
            and not self.seasonal_offering_claimed
        ):
            return [self.seasonal_offering]
        return []

    @property
    def language_label(self) -> str:
        return LANGUAGE_NAMES.get(self.lang, self.lang)

    def cycle_language(self) -> str:
        """Cycle lore language en -> pt -> es; free, persisted.

        Reachable from the difficulty menu (fixed **CapsLock**), seed
        entry, and in game (the remappable ``language`` action,
        default CapsLock), or at launch with ``--lang``. Only lore/
        flavor text changes language; rules, seeds, and saves
        are identical. Cycling never spends a turn.
        """
        self.lang = next_language(self.lang)
        message = (
            f"Language: {self.language_label} "
            "(CapsLock cycles English/Português/Español)."
        )
        if self.palette_path is not None and (
            not save_language_preference(self.lang, self.palette_path)
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.lang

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


    # -- main quest -----------------------------------------------------

    def _reset_quest(self) -> None:
        """Fresh quest chain for a fresh run (enabled flag kept)."""
        self.quest_stage = 0
        self.quest_boss_kills = 0
        self.quest_finale_choice = None
        self.quest_abandoned = False

    @property
    def quest_active(self) -> bool:
        """Quest running: enabled, not abandoned, not finished."""
        return (
            self.quest_enabled
            and not self.quest_abandoned
            and self.quest_finale_choice is None
        )

    @property
    def quest_finale_pending(self) -> bool:
        """Third seal broken, finale choice not yet made."""
        return (
            self.quest_active
            and self.quest_stage >= QUEST_BEAT_COUNT
        )

    def quest_tracker_text(self, *, compact: bool = False) -> str:
        """One-line HUD objective; "" when nothing to track.

        Compact form (``QUEST n/5``) rides beside status tags
        when the full objective would overflow the HUD line.
        """
        if (
            not self.quest_active
            or self.tutorial_active
            or not self.player.is_alive
        ):
            return ""
        if compact:
            if self.quest_finale_pending:
                return "QUEST FINALE"
            return f"QUEST {self.quest_stage + 1}/{QUEST_BEAT_COUNT}"
        key = self._key_text("quest", limit=1)
        if self.quest_finale_pending:
            return f"QUEST FINALE ({key})"
        beat = QUEST_BEATS[self.quest_stage]
        short = quest_text(f"beat.{beat.key}.short", self.lang)
        return (
            f"QUEST {self.quest_stage + 1}/{QUEST_BEAT_COUNT} "
            f"{short} ({key})"
        )

    def _quest_reward(self, beat_key: str) -> None:
        """Grant one beat's small deterministic reward."""
        if beat_key == "sunken_light":
            key = "health_potion"
            self.inventory[key] = self.inventory.get(key, 0) + 1
        elif beat_key == "first_seal":
            key = "regeneration_potion"
            self.inventory[key] = self.inventory.get(key, 0) + 1
        elif beat_key == "deep_roads":
            healed = min(
                max(1, round(self.player.max_hp * 0.25)),
                self.player.max_hp - self.player.hp,
            )
            self.player.hp += healed
        elif beat_key == "second_seal":
            for key in ("blink_scroll", "smoke_bomb"):
                self.inventory[key] = self.inventory.get(key, 0) + 1
        # third_seal's reward is the finale choice itself.

    def _quest_check(self) -> None:
        """Advance every beat whose milestone is now met.

        Called after descending and after a boss defeat, the
        only two ways a milestone can be crossed. Beats cascade
        (a legacy save can satisfy several at once), each
        granting its reward exactly once because the stage only
        moves forward. Story lines respect the lore switch;
        objective/reward lines are gameplay and always show.
        """
        if not self.quest_active or self.tutorial_active:
            return
        while self.quest_stage < QUEST_BEAT_COUNT:
            beat = QUEST_BEATS[self.quest_stage]
            if not beat_satisfied(
                beat, self.level, self.quest_boss_kills
            ):
                return
            self.quest_stage += 1
            self._quest_reward(beat.key)
            title = quest_text(f"beat.{beat.key}.title", self.lang)
            reward = quest_text(f"beat.{beat.key}.reward", self.lang)
            self.log.append(
                f"{quest_text('ui.beat_done', self.lang)} "
                f"({self.quest_stage}/{QUEST_BEAT_COUNT}): "
                f"{title} — {quest_text('ui.reward', self.lang)}: "
                f"{reward}."
            )
            if self.lore:
                story = quest_text(f"beat.{beat.key}.story", self.lang)
                if story:
                    self.log.append(story)
            self._play("pickup")
        if self.quest_finale_pending:
            self.log.append(
                quest_text("ui.finale_ready", self.lang)
            )
            # Offer the choice now; Esc defers it to the quest
            # page. If this ran mid-turn (the killing blow), the
            # turn still resolves before the player answers.
            self.overlay = "quest"

    def choose_quest_finale(self, choice: str) -> bool:
        """Make the finale choice (free); False if not pending."""
        if not self.quest_finale_pending or choice not in FINALE_CHOICES:
            return False
        self.quest_finale_choice = choice
        if choice == "seal":
            self.player.max_hp += 2
            self.player.hp = self.player.max_hp
        elif choice == "claim":
            self.player.attack += 2
            self.player.max_hp = max(1, self.player.max_hp - 4)
            self.player.hp = min(self.player.hp, self.player.max_hp)
        else:  # leave
            key = "greater_health_potion"
            self.inventory[key] = self.inventory.get(key, 0) + 1
            self.inventory["arrows"] = self.inventory.get("arrows", 0) + 12
        label = quest_text(f"finale.{choice}.label", self.lang)
        effect = quest_text(f"finale.{choice}.effect", self.lang)
        self.log.append(
            f"{quest_text('ui.complete', self.lang)}: {label} "
            f"({effect})."
        )
        if self.lore:
            ending = quest_text(f"finale.{choice}.ending", self.lang)
            if ending:
                self.log.append(ending)
        self.overlay = None
        self._play("descend")
        return True

    def abandon_quest(self) -> bool:
        """Set the quest aside from its page (free, no penalty)."""
        if not self.quest_active:
            return False
        self.quest_abandoned = True
        self.log.append(quest_text("ui.abandoned", self.lang))
        self.overlay = None
        return True

    def quest_lines(self) -> list[str]:
        """Quest overlay text: beats, objective, finale choice.

        Kept as data like the other overlays. Beat markers are
        text ([x] done, [>] current, [ ] ahead), never color
        alone, and the panel fits both text sizes including
        the finale choice rows.
        """
        def wrapped(lines: list[str], text: str) -> None:
            lines.extend(textwrap.wrap(text, width=68) or [text])

        lines = [quest_text("ui.title", self.lang)]
        if not self.quest_enabled:
            wrapped(lines, quest_text("ui.disabled", self.lang))
            lines.append(self._overlay_footer("quest"))
            return lines
        if self.quest_abandoned:
            wrapped(lines, quest_text("ui.abandoned", self.lang))
            lines.append(self._overlay_footer("quest"))
            return lines
        wrapped(lines, quest_text("ui.intro", self.lang))
        for index, beat in enumerate(QUEST_BEATS):
            marker = (
                "[x]" if index < self.quest_stage
                else "[>]" if index == self.quest_stage
                else "[ ]"
            )
            title = quest_text(f"beat.{beat.key}.title", self.lang)
            objective = quest_text(
                f"beat.{beat.key}.objective", self.lang
            )
            lines.append(f"{marker} {index + 1}. {title} — {objective}")
        if self.quest_finale_choice is not None:
            choice = self.quest_finale_choice
            label = quest_text(f"finale.{choice}.label", self.lang)
            lines.append(
                f"{quest_text('ui.complete', self.lang)}: {label}."
            )
            if self.lore:
                wrapped(
                    lines,
                    quest_text(f"finale.{choice}.ending", self.lang),
                )
        elif self.quest_finale_pending:
            lines.append(quest_text("ui.finale_title", self.lang))
            wrapped(lines, quest_text("ui.finale_intro", self.lang))
            for index, choice in enumerate(FINALE_CHOICES):
                label = quest_text(f"finale.{choice}.label", self.lang)
                effect = quest_text(f"finale.{choice}.effect", self.lang)
                lines.append(f"{index + 1}. {label} — {effect}.")
            lines.append(quest_text("ui.finale_defer", self.lang))
        else:
            beat = QUEST_BEATS[self.quest_stage]
            objective = quest_text(
                f"beat.{beat.key}.objective", self.lang
            )
            reward = quest_text(f"beat.{beat.key}.reward", self.lang)
            lines.append(
                f"{quest_text('ui.current', self.lang)}: {objective}."
            )
            lines.append(
                f"{quest_text('ui.reward', self.lang)}: {reward}."
            )
            lines.append(quest_text("ui.abandon_hint", self.lang))
        lines.append(self._overlay_footer("quest"))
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

    @property
    def text_spacing_label(self) -> str:
        return "on" if self.text_spacing else "off"

    def toggle_text_spacing(self) -> bool:
        """Flip dyslexia-friendly text spacing; free, persisted.

        Reachable from the difficulty menu (fixed **F8**) and in
        game (the remappable ``text_spacing`` action, default
        F8), or at launch with ``--text-spacing``. Widens letter,
        word, and line spacing in the HUD, overlays, and menu;
        text wraps instead of truncating where panels can grow.
        Wording, rules, seeds, and saves are identical either way.
        """
        self.text_spacing = not self.text_spacing
        message = (
            "Text spacing: on (F8 toggles)."
            if self.text_spacing
            else "Text spacing: off (F8 toggles)."
        )
        if self.palette_path is not None and (
            not save_text_spacing_preference(
                self.text_spacing, self.palette_path
            )
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.text_spacing

    def export_log_to_file(self) -> Path | None:
        """Export the game log as plain text; a free action.

        Reachable from the difficulty menu and in game via the
        remappable ``export_log`` action (default Menu; it held
        F12 until 0.45.0, when F12 became the screenshot key).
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
                f"Animation speed: {self.animation_speed_label}. "
                f"Text spacing: {self.text_spacing_label}. "
                f"Large text: {'on' if self.large_text else 'off'}."
            ),
            f"Biome: {self.biome.name}.",
        ]
        # Only facts the player can already see: the aiming
        # warning is visible-only by construction, and a boss is
        # named only while it is in view (never leaked).
        warning = self.aiming_warning()
        if warning:
            context.append(f"Warning: {warning}")
        boss = self.living_boss()
        if boss is not None and boss.position in self.visible:
            context.append(
                f"Boss in view: {boss.name}, health "
                f"{boss.hp} of {boss.max_hp}."
            )
        carried = [
            f"{key.replace('_', ' ')} x{count}"
            for key, count in sorted(self.inventory.items())
            if count > 0
        ]
        if carried:
            context.append("Carrying: " + ", ".join(carried) + ".")
        for warning_text in self.keybinding_warnings:
            context.append(f"Keybindings: {warning_text}")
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

    def save_screenshot(
        self, surface: pygame.Surface | None = None
    ) -> Path | None:
        """Save a PNG of the current frame; a free action.

        Fixed **F12** (also the remappable ``screenshot`` action)
        on the keyboard and R3 on a gamepad, in every state —
        menu, overlays, end screens — and never spends a turn or
        disturbs what is on screen: the capture is the frame
        exactly as displayed. ``surface`` is the frame to save;
        omitted, the display surface (the last presented frame)
        is used, which is what the game loop's call amounts to.
        The PNG lands in ``~/.aetherfall/screenshots/`` (or
        ``$AETHERFALL_SCREENSHOTS_DIR``) under a timestamped,
        depth-stamped name that never overwrites an earlier
        capture. A failed write — or no display to capture — is
        reported in the log instead of raising: a screenshot can
        never crash the game.
        """
        frame = (
            surface
            if surface is not None
            else pygame.display.get_surface()
        )
        if frame is None:
            self.log.append(
                self.t(
                    "screenshot_failed", error="no frame to capture"
                )
            )
            return None
        directory = (
            self.screenshots_dir
            if self.screenshots_dir is not None
            else default_screenshots_dir()
        )
        try:
            directory.mkdir(parents=True, exist_ok=True)
            path = unique_screenshot_path(
                directory, datetime.now(), self.level
            )
            pygame.image.save(frame, str(path))
        except (OSError, pygame.error) as error:
            self.log.append(
                self.t("screenshot_failed", error=str(error))
            )
            return None
        self.log.append(self.t("screenshot_saved", name=path.name))
        return path

    @property
    def companion_label(self) -> str:
        return "on" if self.companion_enabled else "off"

    @property
    def companion_name(self) -> str:
        """The travelling companion's name (sprite or moss pup)."""
        return PUP_NAME if self.companion_kind == "pup" else COMPANION_NAME

    def toggle_companion(self) -> bool:
        """Flip the companion; free, persisted.

        Reachable from the difficulty menu (fixed **Y**) and in
        game (the remappable ``companion`` action, default Y), or
        at launch with ``--companion`` / ``--no-companion``. The
        companion follows the hero; the aether sprite zaps a
        visible enemy for 1 damage every few turns and hints at
        explored potions, while the moss pup fetches a supply
        after a fight when the hero runs low. Neither can die or
        block a tile. Dismissing it removes all of that, so the
        run plays exactly as without it. Toggling never spends
        a turn; summoning it places it beside the hero at once.
        Which companion travels is chosen separately (see
        ``open_companion_choice``); the toggle keeps the choice.
        """
        self.companion_enabled = not self.companion_enabled
        if self.companion_enabled:
            if self.grid:
                self.companion.position = beside_hero(
                    self.grid, self.player.position
                )
            message = (
                f"{self.companion_name} companion: on "
                f"({self._key_text('companion')} toggles)."
            )
        else:
            message = (
                f"{self.companion_name} companion: off, dismissed "
                f"({self._key_text('companion')} toggles)."
            )
        if self.palette_path is not None and not save_companion_preference(
            self.companion_enabled, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.companion_enabled

    # -- companion choice (sprite or moss pup, or neither) --------

    def open_companion_choice(self) -> None:
        """Open the companion choice overlay; free, like relic's.

        Reached from the settings screen by pressing the
        companion key there — the settings row for the companion
        is where it is managed, so its key opens the chooser
        instead of toggling. The choice offers the aether
        sprite, the moss pup, or travelling alone; Esc keeps
        the current companion. Answering never spends a turn.
        """
        self.overlay = "companion"

    def companion_choice_lines(self) -> list[str]:
        """Companion choice overlay text (free to read/answer)."""
        current = self.t("companion_choice_current")
        sprite = self.t("companion_choice_sprite")
        pup = self.t("companion_choice_pup")
        if not self.companion_enabled:
            none_current = current
            sprite_current = pup_current = ""
        elif self.companion_kind == "pup":
            none_current = sprite_current = ""
            pup_current = current
        else:
            none_current = pup_current = ""
            sprite_current = current
        return [
            self.t("companion_choice_title"),
            f"1 {sprite}{sprite_current}",
            f"2 {pup}{pup_current}",
            f"3 {self.t('companion_choice_none')}{none_current}",
            self.t("companion_choice_keep"),
        ]

    def choose_companion(self, kind: str | None) -> bool:
        """Answer the companion choice; True if one was open.

        ``kind`` is "sprite", "pup", or None (travel alone).
        Choosing a companion summons it beside the hero at
        once; choosing neither dismisses the current one.
        Exactly one companion ever travels: picking the other
        kind replaces the current companion, it never joins it.
        The answer is free and persisted like the toggle (the
        on/off flag and the kind are both preferences, and the
        kind is also saved with the run).
        """
        if self.overlay != "companion":
            return False
        self.overlay = None
        if kind is None:
            self.companion_enabled = False
            message = self.t("companion_chose_none")
        else:
            self.companion_kind = normalize_companion_kind(kind)
            self.companion_enabled = True
            if self.grid:
                self.companion.position = beside_hero(
                    self.grid, self.player.position
                )
            message = self.t(
                "companion_chose_pup"
                if self.companion_kind == "pup"
                else "companion_chose_sprite"
            )
        if self.palette_path is not None:
            saved = save_companion_preference(
                self.companion_enabled, self.palette_path
            )
            saved = (
                save_companion_kind_preference(
                    self.companion_kind, self.palette_path
                )
                and saved
            )
            if not saved:
                message += self.t("pref_save_failed")
        self.log.append(message)
        return True

    def _companion_turn(self) -> None:
        """The companion acts once per hero turn, after the enemies.

        Follow first (one tile toward the hero, reappearing beside
        them when far behind), then the kind acts: the sprite —
        when its cooldown is ready — zaps the nearest visible
        enemy in range for flat ``ZAP_DAMAGE``, or hints at the
        nearest explored healing potion; the moss pup fetches a
        supply after a fight (see ``_pup_turn``). Deterministic
        throughout: no RNG, explicit tie-breakers, explored/
        visible tiles only, so the companion never reveals unseen
        enemies or loot. It cannot die (no HP, never targeted)
        and blocks nothing (its tile is never read by movement,
        pathfinding, or combat).
        """
        if not self.companion_enabled or not self.player.is_alive:
            return
        if self.choosing_difficulty:
            return
        self.companion.position = follow_step(
            self.grid, self.companion.position, self.player.position
        )
        if self.companion_kind == "pup":
            self._pup_turn()
            return
        if not self.companion.tick_cooldown():
            return
        target = min(
            (
                enemy
                for enemy in self.enemies
                if enemy.is_alive
                and enemy.position in self.visible
                and manhattan(self.companion.position, enemy.position)
                <= ZAP_RANGE
            ),
            key=lambda enemy: (
                manhattan(self.companion.position, enemy.position),
                enemy.position,
                enemy.name,
                enemy.key,
            ),
            default=None,
        )
        if target is not None:
            self.companion.spend_cooldown()
            target.hp = max(0, target.hp - ZAP_DAMAGE)
            self.log.append(
                f"Your {COMPANION_NAME.lower()} zaps {target.name} "
                f"for {ZAP_DAMAGE} damage."
            )
            self.visual_effects.queue_burst("pickup", target.position)
            self._play("shoot")
            if not target.is_alive:
                target.aiming = False
                self._play("enemy_death")
            self._check_boss_defeat()
            self._record_kills()
            return
        # No zap target: hint at the nearest explored healing
        # potion, at most once per item tile per floor. The hint
        # spends the cooldown too, so hints stay occasional.
        hint = min(
            (
                item
                for item in self.items
                if item.kind == "potion"
                and item.heal > 0
                and item.position in self.explored
                and not (
                    self.companion.hint_level == self.level
                    and self.companion.hint_position == item.position
                )
            ),
            key=lambda item: (
                manhattan(self.player.position, item.position),
                item.position,
                item.name,
                item.key,
            ),
            default=None,
        )
        if hint is not None:
            self.companion.spend_cooldown()
            self.companion.hint_level = self.level
            self.companion.hint_position = hint.position
            direction = direction_name(
                self.player.position, hint.position
            )
            where = (
                "right here"
                if direction == "here"
                else f"to the {direction}"
            )
            self.log.append(
                f"Your {COMPANION_NAME.lower()} darts toward a "
                f"{hint.name} {where}."
            )

    def _pup_turn(self) -> None:
        """The moss pup's act: fetch one supply after a fight.

        Once per floor, when the floor has seen a fight (at
        least one counted kill), the fight is over (no living
        enemy is visible), and the shared cooldown is ready,
        the pup brings what ``fetch_supply`` says the hero is
        running low on — a health potion, or a bundle of
        arrows — straight into the hero's pack. A well-stocked
        hero is brought nothing and the pup stays ready, so
        the fetch lands the moment stocks actually drop. The
        pup never attacks: no zap, no hint, no damage, ever.
        """
        if not self.companion.tick_cooldown():
            return
        if self.companion.fetch_level == self.level:
            return  # already fetched on this floor
        if not self._counted_kills:
            return  # no fight yet on this floor
        if any(
            enemy.is_alive and enemy.position in self.visible
            for enemy in self.enemies
        ):
            return  # the fight is not over yet
        supply = fetch_supply(
            self.consumable_count("health_potion"),
            self.inventory.get("arrows", 0),
        )
        if supply is None:
            return  # well stocked: bring nothing, stay ready
        self.companion.spend_cooldown()
        self.companion.fetch_level = self.level
        if supply == "health_potion":
            self.inventory["health_potion"] = (
                self.inventory.get("health_potion", 0) + 1
            )
            self.log.append(self.t("pup_fetch_potion"))
        else:
            self.inventory["arrows"] = (
                self.inventory.get("arrows", 0) + FETCH_ARROW_BUNDLE
            )
            self.log.append(
                self.t("pup_fetch_arrows", count=FETCH_ARROW_BUNDLE)
            )
        self.visual_effects.queue_burst("pickup", self.companion.position)
        self._play("pickup")


    def hints_label(self) -> str:
        return "on" if self.hints_enabled else "off"

    def _save_hints(self) -> bool:
        if self.palette_path is None:
            return True
        return save_hint_preferences(
            self.hints_enabled, self.hints_seen, self.palette_path
        )

    def mark_hint_seen(self, hint_id: str) -> None:
        """Record a hint as learned (done or dismissed); persisted.

        Silent (no log line): doing the thing is its own feedback,
        and a failed settings write must never interrupt play.
        """
        if hint_id in self.hints_seen:
            return
        self.hints_seen.add(hint_id)
        self._save_hints()

    def current_hint_id(self) -> str | None:
        """Tutorial hint to show in the HUD now, if any (free)."""
        context = HintContext(
            alive=self.player.is_alive,
            choosing_difficulty=self.choosing_difficulty,
            overlay_open=self.overlay is not None,
            targeting=self.targeting_mode,
            at_run_start=self._hint_at_run_start and self.level == 1,
            enemy_aiming=any(
                enemy.is_alive
                and enemy.aiming
                and enemy.position in self.visible
                for enemy in self.enemies
            ),
            hp_fraction=(
                self.player.hp / self.player.max_hp
                if self.player.max_hp > 0
                else 1.0
            ),
            potions_carried=self.potion_count(),
            stairs_visible=self.stairs in self.visible,
            standing_on_stairs=self.player.position == self.stairs,
        )
        return current_hint(
            context, self.hints_seen, enabled=self.hints_enabled
        )

    def hint_line(self) -> str | None:
        """Rendered HUD hint line with active key labels, or None."""
        hint_id = self.current_hint_id()
        if hint_id is None:
            return None
        return hint_text(
            hint_id,
            move_keys=move_keys_text(self.keybindings),
            heal_key=self._key_text("heal", limit=1),
            descend_key=self._key_text("descend", limit=1),
            smoke_key=self._key_text("smoke"),
            dismiss_key=self._key_text("hints"),
            large_text=self.large_text,
        )

    def press_hints_key(self) -> str:
        """Hints key (default F7): dismiss current, else toggle.

        A free action like the other preference toggles: never
        spends a turn or wastes a stunned/frozen recovery, and
        never blocks the action the hint is teaching.
        """
        hint_id = self.current_hint_id()
        if hint_id is not None:
            self.mark_hint_seen(hint_id)
            message = (
                f"Hint dismissed ({self._key_text('hints')} with no "
                "hint showing toggles hints on/off)."
            )
        else:
            self.hints_enabled = not self.hints_enabled
            message = (
                f"Tutorial hints: {self.hints_label} "
                f"({self._key_text('hints')} toggles)."
            )
            if not self._save_hints():
                message += " (Could not save the preference.)"
        self.log.append(message)
        return message


    # -- save slots ------------------------------------------------------

    def save_slot_file(self, slot: int | None = None) -> Path:
        """File the given (default: active) slot saves to / loads from."""
        return save_slot_path(
            self.save_path,
            self.save_slot if slot is None else slot,
        )

    def save_slot_infos(
        self, *, refresh: bool = False
    ) -> tuple[SaveSlotInfo, ...]:
        """Metadata for all slots (depth/date/class), cached.

        The menu and records overlay ask every frame, so the three
        files are read once and cached; saving, loading, and
        cycling refresh the cache. External edits show on the next
        refresh.
        """
        if refresh or self._save_slot_infos is None:
            self._save_slot_infos = list_save_slots(self.save_path)
        return self._save_slot_infos

    def active_save_slot_info(self) -> SaveSlotInfo:
        """Metadata for the active slot."""
        return self.save_slot_infos()[self.save_slot - 1]

    def save_slot_lines(self) -> list[str]:
        """All-slot metadata lines, active slot marked in text."""
        return [
            info.describe(selected=info.slot == self.save_slot)
            for info in self.save_slot_infos()
        ]

    def select_save_slot(self, slot: int) -> int:
        """Select a save slot; a free action, persisted like palette.

        Reachable from the difficulty menu (fixed **F7** cycles),
        in game (the remappable ``save_slot`` action, default F7),
        or at launch with ``--slot N``. Never spends a turn; the
        next save/load uses the selected slot.
        """
        self.save_slot = normalize_save_slot(slot)
        self.save_slot_infos(refresh=True)
        message = (
            f"Save slot {self.save_slot} of {len(SAVE_SLOTS)}: "
            f"{self.active_save_slot_info().summary()} "
            f"({self._key_text('save')} saves, "
            f"{self._key_text('load')} loads)."
        )
        if self.palette_path is not None and not save_save_slot_preference(
            self.save_slot, self.palette_path
        ):
            message += " (Could not save the preference.)"
        self.log.append(message)
        return self.save_slot

    def cycle_save_slot(self) -> int:
        """Cycle the active save slot 1 -> 2 -> 3 -> 1; free action."""
        return self.select_save_slot(next_save_slot(self.save_slot))


    # -- profile bundle sync (free; core/profile_bundle.py) ------------

    def profile_file_paths(self) -> dict[str, Path]:
        """Logical profile-file key -> path for bundle export/import.

        Explicit front-end paths (records/history/settings) win over
        the defaults, so a portable/test profile syncs its own
        files; the rest resolve through the usual env overrides.
        """
        paths = default_profile_paths()
        if self.records_path is not None:
            paths["records"] = self.records_path
        if self.history_path is not None:
            paths["history"] = self.history_path
        if self.palette_path is not None:
            paths["settings"] = self.palette_path
        if self.keybindings_path is not None:
            paths["keybindings"] = self.keybindings_path
        return paths

    def _bundle_path(self) -> Path:
        if self.profile_bundle_path is not None:
            return self.profile_bundle_path
        return default_bundle_path()

    def profile_sync_lines(self) -> list[str]:
        """Profile-sync overlay text (free to read, no turn spent)."""
        bundle = self._bundle_path()
        present = [
            key
            for key, path in self.profile_file_paths().items()
            if path.is_file()
        ]
        lines = [
            "Profile sync — one bundle file for saves/records/settings",
            f"Bundle: {bundle}",
            (
                "On this machine: "
                + (", ".join(present) if present else "no profile files yet")
                + "."
            ),
            "1  Export this profile to the bundle (checksummed JSON).",
        ]
        if self._sync_import_armed:
            lines.append(
                "2  Press 2 again to IMPORT: bundled files replace "
                "the local ones"
            )
            lines.append(
                "   (each overwritten file keeps a .pre-import.bak; "
                "Esc cancels)."
            )
        else:
            lines.append(
                "2  Import the bundle over this profile "
                "(asks once to confirm)."
            )
        lines.append(
            "Copy the bundle through any sync folder/USB to move "
            "machines;"
        )
        lines.append(
            "imported records/history show at once, settings/keys "
            "next launch."
        )
        if self._sync_status:
            lines.append(self._sync_status)
        lines.append(
            f"{self._key_text('profile_sync')} or Esc closes; "
            "syncing is free."
        )
        return lines

    def export_profile_to_bundle(self) -> Path | None:
        """Export the profile bundle; free action, logged either way."""
        self._sync_import_armed = False
        try:
            report = export_profile_bundle(
                self._bundle_path(),
                self.profile_file_paths(),
                app_version=__version__,
            )
        except ProfileBundleError as error:
            self._sync_status = f"Export failed: {error}"
            self.log.append(self._sync_status)
            return None
        self._sync_status = report.describe()
        self.log.append(self._sync_status)
        return report.bundle_path

    def import_profile_from_bundle(self) -> Path | None:
        """Import the profile bundle; free action, logged either way.

        Records/history reload in memory so the menu and past-runs
        overlay reflect the import immediately; settings and
        keybindings apply on the next launch, and an imported run
        save is picked up by the usual load key.
        """
        self._sync_import_armed = False
        try:
            report = import_profile_bundle(
                self._bundle_path(), self.profile_file_paths()
            )
        except ProfileBundleError as error:
            self._sync_status = f"Import failed: {error}"
            self.log.append(self._sync_status)
            return None
        if self.records_path is not None:
            self.records = load_records(self.records_path)
            self.class_records = load_class_records(self.records_path)
        if self.history_path is not None:
            self.history = load_history(self.history_path)
        self._sync_status = report.describe()
        if report.backups:
            self._sync_status += (
                f" {len(report.backups)} backup(s) kept "
                "(.pre-import.bak)."
            )
        self.log.append(self._sync_status)
        return report.bundle_path

    def _key_text(self, action: str, *, limit: int | None = None) -> str:
        return action_keys_text(self.keybindings, action, limit=limit)

    def _pad_text(self, intent: str) -> str:
        """Display name of the button bound to a pad intent."""
        return pad_button_name(self.gamepad_bindings[intent])

    def _pad_screenshot_text(self) -> str | None:
        """Name of the pad's screenshot button, or None if claimed.

        R3 screenshots unless the player's pad layout bound
        another intent to that button (see gamepad.SCREENSHOT_BUTTON).
        """
        if SCREENSHOT_BUTTON in self.gamepad_bindings.values():
            return None
        return pad_button_name(SCREENSHOT_BUTTON)

    # -- inventory / help / inspect / records / achievements (free) --

    def toggle_overlay(self, name: str) -> str | None:
        """Open ``name``, switch to it, or close it if already open.

        ``name`` is "inventory", "help", "inspect", "records", or
        "achievements". A free action like the palette/large-text/mute toggles: it
        "stats". A
        free action like the palette/large-text/mute toggles: it
        never spends a turn, ticks a status, or wastes a
        stunned/frozen recovery, on the difficulty menu or in game.
        Opening inspect selects the first visible enemy; pressing
        inspect again while it is open cycles instead of closing
        (see ``cycle_inspect`` and ``handle_key``).
        """
        if name == "debug" and not self.dev_tools:
            return self.overlay
        # A pending talent choice must be made: no overlay key
        # closes or replaces it (handle_key routes 1/2/3 to the
        # choice and lets every other key wait).
        if self.overlay == "talents" and self.pending_talents:
            return self.overlay
        # Opening an overlay abandons dash aiming (free either way),
        # so the hero is never secretly still aiming on close.
        self.dash_mode = False
        # Switching overlays disarms a pending sync import, so the
        # confirming second press must happen inside the overlay.
        self._sync_import_armed = False
        if self.overlay == "relic":
            # A pending relic choice must be answered first.
            return self.overlay
        if self.overlay == "companion":
            # A pending companion choice must be answered first.
            return self.overlay
        if self.overlay == name:
            self.overlay = None
            self._play("ui_cancel")

        elif name == "shop":
            # Only beside the merchant; open_shop logs why not.
            self.open_shop()

        else:
            self.overlay = name
            if name == "inspect":
                visible = self.visible_enemies()
                self.inspected = visible[0] if visible else None
                # Inspecting also searches the walls at hand: a
                # fake wall beside the hero shows its cracks
                # (free, like the overlay itself; bumping it then
                # opens it). Enemy inspection is unchanged.
                for secret in self.secrets:
                    if (
                        not secret.revealed
                        and abs(secret.door[0] - self.player.position[0])
                        + abs(secret.door[1] - self.player.position[1])
                        == 1
                        and reveal_secret(secret)
                    ):
                        secret.hinted = True
                        self.run_stats.secrets_found += 1
                        self.log.append(self.t("secret.inspect_reveal"))
                        self._play("pickup")
            self._play("ui_click")

        self._speedrun_sync_pause()
        return self.overlay

    def close_overlay(self) -> bool:
        """Close any open overlay; True if one was open. Free action.

        Closing a pending relic choice keeps the current relic.
        """
        if self.overlay == "talents" and self.pending_talents:
            return False
        if self.overlay == "relic":
            return self.choose_relic(take=False)
        was_open = self.overlay is not None
        self.overlay = None
        if was_open:
            self._play("ui_cancel")

        self.dialogue_npc = None

        self._speedrun_sync_pause()
        self._sync_import_armed = False
        return was_open


    # -- speedrun timer / splits / PBs (optional, free to read) -------

    def _now(self) -> float:
        return self._time_source()

    def _speedrun_begin_run(self) -> None:
        """Reset and start the timer for a fresh real run.

        PB eligibility is latched here: the mode must be on when
        the run starts, so enabling it mid-run (or after a slow
        start) can show the timer but never rewrite PBs.
        """
        self.speedrun_eligible = self.speedrun_enabled
        self.speedrun_timer.start(self._now())
        self._speedrun_sync_pause()

    def _speedrun_sync_pause(self) -> None:
        """Run only during live play: menu/tutorial/overlay/death pause."""
        should_run = (
            self.player.is_alive
            and not self.choosing_difficulty
            and not self.tutorial_active
            and self.overlay is None
        )
        if should_run:
            self.speedrun_timer.resume(self._now())
        else:
            self.speedrun_timer.pause(self._now())

    def toggle_speedrun(self) -> bool:
        """Flip the speedrun mode preference (menu/CLI opt-in).

        Persists like the other front-end preferences. Mid-run it
        only shows/hides the HUD timer; PB eligibility was latched
        at run start and is never granted retroactively.
        """
        self.speedrun_enabled = not self.speedrun_enabled
        if self.palette_path is not None:
            save_speedrun_preference(
                self.speedrun_enabled, self.palette_path
            )
        return self.speedrun_enabled

    def speedrun_elapsed(self) -> float:
        return self.speedrun_timer.elapsed(self._now())

    def _speedrun_pb_table(self) -> dict[int, float]:
        return self.speedrun_pbs.get(
            pb_key(self.difficulty, self.hero_class), {}
        )

    def _speedrun_on_descend(self) -> None:
        """Record the split for the floor just reached."""
        split = self.speedrun_timer.record_split(self.level, self._now())
        if split is None or not self.speedrun_enabled:
            return
        note = ""
        if self.speedrun_eligible and self.speedrun_path is not None:
            update = update_pb(
                self.speedrun_path,
                pb_key(self.difficulty, self.hero_class),
                split.depth,
                split.elapsed,
            )
            if update.is_new_pb:
                self.speedrun_pbs.setdefault(
                    pb_key(self.difficulty, self.hero_class), {}
                )[split.depth] = round(split.elapsed, 3)
                note = " New PB!"
            elif update.previous is not None:
                note = (
                    " PB "
                    f"{format_delta(split.elapsed - update.previous)}."
                )
        self.log.append(
            f"Split depth {split.depth}: "
            f"{format_duration(split.elapsed)} "
            f"(segment {format_duration(split.segment)}).{note}"
        )

    def speedrun_lines(self) -> list[str]:
        """Speedrun overlay: timer, splits vs PB, PB table.

        Free to read; the timer pauses while it is open, so the
        numbers hold still. Latest splits only, so deep runs keep
        the panel inside the window at both text sizes.
        """
        timer = self.speedrun_timer
        elapsed = self.speedrun_elapsed()
        state = (
            "final" if timer.finished
            else "running" if timer.running
            else "paused"
        )
        lines = [
            "Speedrun — timer and splits (free to read)",
            (
                f"Time {format_duration(elapsed)} ({state})  "
                f"Depth {self.level}  Turn {self.turn_count}  "
                f"{self.difficulty_label} {self.hero_class_label}"
            ),
        ]
        if not self.speedrun_enabled:
            lines.append(
                f"Mode off: press {self._key_text('speedrun')} on the "
                "menu or launch --speedrun for the HUD timer + PBs."
            )
        elif not self.speedrun_eligible:
            lines.append(
                "Mode on mid-run: HUD timer only; PBs need the mode "
                "on at run start."
            )
        pbs = self._speedrun_pb_table()
        if timer.splits:
            lines.append("Splits (depth: time, segment, vs PB):")
            for split in timer.splits[-10:]:
                pb = pbs.get(split.depth)
                delta = (
                    format_delta(split.elapsed - pb)
                    if pb is not None else "—"
                )
                lines.append(
                    f"  Depth {split.depth}: "
                    f"{format_duration(split.elapsed)}  "
                    f"seg {format_duration(split.segment)}  "
                    f"PB {format_duration(pb)} ({delta})"
                )
            if len(timer.splits) > 10:
                lines.append(
                    f"  (latest 10 of {len(timer.splits)} splits)"
                )
        else:
            lines.append("No splits yet — descend to record depth 2.")
        if pbs:
            deepest = max(pbs)
            lines.append(
                f"PB deepest split: depth {deepest} in "
                f"{format_duration(pbs[deepest])} "
                f"({self.difficulty_label} {self.hero_class_label})."
            )
        else:
            lines.append(
                "No PBs yet for this difficulty + class; "
                "descend with the mode on to set one."
            )
        lines.append(
            "Timer pauses in menus, overlays, and the tutorial."
        )
        lines.append(self._overlay_footer("speedrun"))
        return lines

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
        if self.overlay == "profile":
            return self.profile_lines()
        if self.overlay == "leaderboard":
            return self.leaderboard_lines()

        if self.overlay == "use_item":
            return self.use_item_lines()

        if self.overlay == "lore":
            return self.lore_lines()
        if self.overlay == "achievements":
            return self.achievements_lines()
        if self.overlay == "talents":
            return self.talent_lines()
        if self.overlay == "relic":
            return self.relic_lines()
        if self.overlay == "companion":
            return self.companion_choice_lines()
        if self.overlay == "stats":
            return self.stats_lines()

        if self.overlay == "crafting":
            return self.crafting_lines()


        if self.overlay == "forge":
            return self.forge_lines()


        if self.overlay == "shop":
            return self.shop_lines()


        if self.overlay == "campfire":
            return self.campfire_lines()


        if self.overlay == "god":
            return self.god_shrine_lines()
        if self.overlay == "forge_shrine":
            return self.forge_shrine_lines()
        if self.overlay == "dialogue" and self.dialogue_npc is not None:
            return dialogue_lines(
                self.dialogue_npc,
                offered=self.npc_offer,
                active=self.npc_quest,
                inventory=self.inventory,
            )
        if self.overlay == "quest":
            return self.quest_lines()
        if self.overlay == "arena":
            return self.arena_choice_lines()
        if self.overlay == "speedrun":
            return self.speedrun_lines()
        if self.overlay == "settings":
            return self.settings_lines()
        if self.overlay == "sync":
            return self.profile_sync_lines()
        if self.overlay == "debug" and self.dev_tools:
            return self.debug_lines()
        if self.overlay == "codex":
            return self.codex_lines()
        return []

    # -- talents (boss-kill 1-of-3 picks, core/talents.py) -----------

    def has_talent(self, key: str) -> bool:
        """Whether the hero owns run-long talent ``key``."""
        return key in self.talents

    def _talent_bonus(self, key: str) -> int:
        """1 when talent ``key`` is owned, else 0 (for +1 effects)."""
        return 1 if key in self.talents else 0

    def talent_lines(self) -> list[str]:
        """Talent-choice overlay text: the pending 1-of-3 offer.

        Kept as data like the other overlays. Choosing is free (the
        boss fight already spent the turns); every other key waits
        until a talent is picked, so the choice can never be lost
        by a stray press. Owned talents are listed so the pick is
        made with the current build in view.
        """
        lines = ["Talent — the boss's power is yours to claim"]
        if not self.pending_talents:
            lines.append("No talent choice is waiting.")
            return lines
        lines.append(
            "Choose 1 of "
            f"{len(self.pending_talents)} run-long talents:"
        )
        for index, key in enumerate(self.pending_talents):
            talent = talent_settings(key)
            lines.append(
                f"{index + 1}. {talent.name} — {talent.description}"
            )
        if self.talents:
            names = [talent_settings(key).name for key in self.talents]
            for index in range(0, len(names), 3):
                prefix = "Owned: " if index == 0 else "  "
                lines.append(prefix + ", ".join(names[index:index + 3]))
        else:
            lines.append("Owned: none yet.")
        lines.append(
            "Press "
            + "/".join(
                str(index + 1)
                for index in range(len(self.pending_talents))
            )
            + " to choose; other keys wait. (Free; F11 works.)"
        )
        return lines

    def choose_talent(self, index: int) -> bool:
        """Claim pending talent ``index`` (0-based); free action.

        Baked-in effects (attack/defense/max HP/thorns/arrows) apply
        exactly here, once; the rest are derived from the owned
        list at their point of use, so a save/load can never
        double-apply any of them. An out-of-range index (or no
        pending offer) changes nothing.
        """
        if not 0 <= index < len(self.pending_talents):
            return False
        key = self.pending_talents[index]
        self.pending_talents = []
        self.talents.append(key)
        if self.overlay == "talents":
            self.overlay = None
        if key == "might":
            self.player.attack += 1
        elif key == "bulwark":
            self.player.defense += 1
        elif key == "vitality":
            self.player.max_hp += 6
            self.player.hp = min(
                self.player.max_hp, self.player.hp + 6
            )
        elif key == "deep_quiver":
            self.inventory["arrows"] = (
                self.inventory.get("arrows", 0) + 6
            )
        elif key == "thorn_skin":
            self.player.affix_thorns_damage = max(
                self.player.affix_thorns_damage, 1
            )
        elif key == "aether_sight":
            self._update_fov()
        talent = talent_settings(key)
        self.log.append(
            f"Talent claimed: {talent.name} — {talent.description}"
        )
        self._play("pickup")
        return True

    # -- wandering NPC dialogue / quests (free) ------------------------

    def npc_badge(self, npc: Npc) -> str:
        """Quest badge for a wanderer: ``!`` offer/turn-in, ``?`` busy."""
        if self.npc_quest is not None:
            return "!" if self.npc_quest.is_complete(self.inventory) else "?"
        return "!" if self.npc_offer is not None else ""

    def quest_tag(self) -> str:
        """Active-quest one-liner for HUD/inventory, or ``""``."""
        if self.npc_quest is None:
            return ""
        return self.npc_quest.tag_text(self.inventory)

    def talk_to_npc(self, npc: Npc) -> None:
        """Open the dialogue overlay with ``npc``; a free action."""
        self.dialogue_npc = npc
        self.overlay = "dialogue"
        self.cancel_targeting(log=False)

    def dialogue_choice(self, choice: int) -> bool:
        """Resolve a 1/2/3 dialogue choice; True if dialogue was open.

        Talking is free: no choice spends a turn, ticks a status,
        or wastes a stunned/frozen recovery. Accepting starts the
        offered errand, turning in consumes fetch items and pays
        the reward into the pack, abandoning clears the quest,
        and asking for lore logs the wanderer's hint. Every
        choice closes the dialogue except the reminder (1 while a
        quest is incomplete), which simply restates the errand.
        """
        npc = self.dialogue_npc
        if self.overlay != "dialogue" or npc is None:
            return False
        quest = self.npc_quest
        if choice == 3:
            self.log.append(f'{npc.name}: "{npc.persona.farewell}"')
            self.close_overlay()
            self.dialogue_npc = None
            return True
        if quest is not None and quest.is_complete(self.inventory):
            if choice == 1:
                if quest.kind == "fetch":
                    self.inventory[quest.target_key] = (
                        self.inventory.get(quest.target_key, 0)
                        - quest.needed
                    )
                self.inventory[quest.reward_key] = (
                    self.inventory.get(quest.reward_key, 0)
                    + quest.reward_amount
                )
                self.log.append(
                    f"Quest complete! {npc.name} pays you "
                    f"{quest.reward_text()}."
                )
                self._play("pickup")
                self.visual_effects.queue_burst(
                    "pickup", self.player.position
                )
                self.npc_quest = None
                self.close_overlay()
                self.dialogue_npc = None
                return True
            self._npc_lore(npc)
            return True
        if quest is not None:
            if choice == 1:
                self.log.append(
                    f"Quest: {quest.objective_text()} "
                    f"({quest.progress_text(self.inventory)}); "
                    f"reward {quest.reward_text()}, from "
                    f"{quest.giver_name}."
                )
                return True  # stay in dialogue
            # Abandon: no penalty, the errand simply ends.
            self.log.append(
                f"You abandon {quest.giver_name}'s errand "
                f"({quest.objective_text()})."
            )
            self.npc_quest = None
            self.close_overlay()
            self.dialogue_npc = None
            return True
        if self.npc_offer is not None and choice == 1:
            self.npc_quest = self.npc_offer
            self.npc_offer = None
            self.log.append(
                f"Quest accepted: {self.npc_quest.objective_text()} "
                f"for {self.npc_quest.reward_text()}. Turn it in "
                "to any wanderer, on any floor."
            )
            self._play("pickup")
            self.close_overlay()
            self.dialogue_npc = None
            return True
        self._npc_lore(npc)
        return True

    def _npc_lore(self, npc: Npc) -> None:
        self.log.append(f'{npc.name}: "{npc.persona.lore}"')
        self.close_overlay()
        self.dialogue_npc = None



    def settings_rows(self) -> list[SettingRow]:
        """Every front-end toggle: label, current value, its key.

        Built from the live preference attributes, so the screen
        can never disagree with the game. Optional systems that
        are not in this build (seasonal events, speedrun timer,
        companion) appear only when their attribute exists, so
        the screen stays complete as they merge. Language and
        renderer are launch-only, shown with how to change them.
        """
        volume = (
            round(self.sounds.volume * 100)
            if self.sounds is not None
            else 100
        )
        rows = [
            SettingRow("Palette", self.palette_label,
                       self._key_text("palette"), "palette"),
            SettingRow("Large text", on_off(self.large_text),
                       self._key_text("large_text"), "large_text"),
            SettingRow(
                "Sound",
                f"{self.sound_label}, volume {volume}%",
                self._key_text("mute"), "mute",
            ),
            SettingRow(
                "Dynamic music", on_off(self.dynamic_music),
                "--dynamic-music",
            ),
            SettingRow("Torch lighting", self.lighting_label,
                       self._key_text("lighting"), "lighting"),
            SettingRow("Motion", self.motion_label,
                       self._key_text("reduced_motion"),
                       "reduced_motion"),
            SettingRow("Effects intensity",
                       self.effects_intensity_label,
                       self._key_text("effects_intensity"),
                       "effects_intensity"),
            SettingRow("Brightness", self.brightness_label,
                       self._key_text("brightness"), "brightness"),
            SettingRow("Animation speed",
                       self.animation_speed_label,
                       self._key_text("animation_speed"),
                       "animation_speed"),
            SettingRow("Lore / flavor text", self.lore_label,
                       self._key_text("lore"), "lore"),
            SettingRow("Fullscreen", self.fullscreen_label,
                       self._key_text("fullscreen"), "fullscreen"),
            SettingRow(
                "Language", self.language_label, "--lang en|pt|es"
            ),
            SettingRow(
                "Renderer",
                os.environ.get("AETHERFALL_RENDERER", "sprites"),
                "AETHERFALL_RENDERER",
            ),
        ]
        for label, attrs, actions in (
            ("Seasonal events",
             ("seasonal_events", "seasonal"), ("seasonal",)),
            ("Speedrun timer",
             ("speedrun", "speedrun_enabled"), ("speedrun",)),
            ("Companion",
             ("companion_enabled", "companion"), ("companion",)),
        ):
            for attr in attrs:
                if hasattr(self, attr):
                    action = next(
                        (a for a in actions if a in self.keybindings),
                        None,
                    )
                    rows.append(SettingRow(
                        label,
                        on_off(bool(getattr(self, attr))),
                        self._key_text(action) if action else "—",
                        action,
                    ))
                    break
        return rows

    def settings_lines(self) -> list[str]:
        """Settings overlay text (free to read and change)."""
        return format_settings_lines(
            self.settings_rows(), self._overlay_footer("settings")
        )

    def _overlay_footer(self, action: str) -> str:
        keys = [self._key_text(action), "Esc"]
        cancel = self._key_text("cancel")
        if cancel not in keys:
            keys.append(cancel)
        return self.t(
            "overlay_footer",
            keys=f" {self.t('or_word')} ".join(keys),
        )

    def relic_lines(self) -> list[str]:
        """Pending relic-swap choice text (free to read/answer)."""
        pending = self._pending_relic
        current = self.relic
        if pending is None or current is None:
            return ["Relic — no choice is pending."]
        found = relic_for_key(pending.key, load_relics())
        if found is None:
            return ["Relic — no choice is pending."]
        return [
            "Relic found — one slot only (free choice)",
            f"Carried: {current.name} — {current.summary}.",
            f"Found: {found.name} — {found.summary}.",
            f"1 Take the {found.name} (drop the {current.name} here).",
            f"2 or Esc Keep the {current.name} (leave the {found.name}).",
        ]

    def choose_relic(self, *, take: bool) -> bool:
        """Answer a pending relic swap; True if a choice was pending.

        Taking drops the old relic on the tile (never destroyed);
        keeping leaves the found relic there and suppresses the
        prompt until the hero steps off and back on.
        """
        pending = self._pending_relic
        current = self.relic
        if pending is None or current is None:
            return False
        found = relic_for_key(pending.key, load_relics())
        self._pending_relic = None
        self.overlay = None
        if found is None:
            return True
        if not take:
            self._relic_declined = (pending.key, pending.position)
            self.log.append(
                f"You keep the {current.name} and leave the "
                f"{found.name} where it lies."
            )
            return True
        apply_relic_stats(self.player, current, -1)
        self.items = [item for item in self.items if item is not pending]
        self.items.append(relic_item(current, pending.position))
        apply_relic_stats(self.player, found, +1)
        self.relic_key = found.key
        self.run_stats.relics_taken += 1
        self._relic_declined = None
        self.log.append(
            f"You drop the {current.name} and take the {found.name} "
            f"({found.summary})."
        )
        self._play("equip")
        self.visual_effects.queue_burst("pickup", self.player.position)
        self._update_fov()
        return True


    # -- campfire rest site -------------------------------------------

    def ready_campfire(self) -> Campfire | None:
        """This floor's unspent campfire, if it has one."""
        for campfire in self.campfires:
            if not campfire.spent:
                return campfire
        return None

    def hero_in_safe_zone(self) -> bool:
        """Whether the firelight truce currently shelters the hero.

        True while a ready campfire's zone (fire + neighbours)
        holds the hero, and through the enemy phase of the turn
        spent choosing (``_resting_safe``), so resting is never
        punished the moment the fire dies.
        """
        campfire = self.ready_campfire()
        if campfire is not None:
            return in_safe_zone(campfire, self.player.position)
        return self._resting_safe and any(
            in_safe_zone(fire, self.player.position)
            for fire in self.campfires
        )

    def _sanctuary_blocks_attack(self) -> bool:
        """Refuse a hostile action from inside the safe zone.

        The truce is two-way: enemies cannot enter or attack in,
        and the hero cannot snipe out. Refusal is free (no turn,
        no arrow/bomb/cooldown spent), like a failed shot.
        """
        if not self.hero_in_safe_zone():
            return False
        self.log.append(
            "The campfire truce holds — you cannot attack from "
            "the firelight. Step out of the safe zone to fight."
        )
        return True

    def campfire_lines(self) -> list[str]:
        """Campfire choice overlay text (free to read)."""
        campfire = self.ready_campfire()
        if campfire is None or self.player.position != campfire.position:
            return ["The campfire is cold embers now."]
        player = self.player
        rest = (
            f"heal {rest_healing(player)} HP"
            if rest_healing(player)
            else "heal (already full)"
        )
        lines = [
            "Campfire — rest a while (safe zone: no foe may enter",
            "or attack here, and you cannot attack out). Choose one:",
            f"1. Rest: {rest}, cure poison.",
            (
                f"2. Fletch arrows: +{FLETCH_ARROWS} arrows, "
                f"+1 bow damage (now +{player.arrow_bonus}, "
                f"max +{MAX_CAMPFIRE_BONUS})."
            ),
            (
                "3. Sharpen weapon: +1 melee attack "
                f"(now +{player.sharpen_bonus}, "
                f"max +{MAX_CAMPFIRE_BONUS})."
            ),
        ]
        unavailable = [
            str(index + 1)
            for index, choice in enumerate(CAMPFIRE_CHOICES)
            if not choice_available(choice, player)
        ]
        if unavailable:
            lines.append(
                f"Choice {'/'.join(unavailable)} would do nothing "
                "now and stays unspent."
            )
        lines.append(
            "1/2/3 chooses (costs a turn, still safe); "
            "Esc leaves the fire ready."
        )
        return lines

    def _maybe_open_campfire(self) -> None:
        """Open the choice overlay after stepping onto the fire.

        Called after the move/dash turn fully resolves, so the
        enemy phase of stepping here already ran under the truce.
        """
        campfire = campfire_at(self.campfires, self.player.position)
        if (
            campfire is not None
            and not campfire.spent
            and self.player.is_alive
            and not self.choosing_difficulty
        ):
            self.overlay = "campfire"
            self.log.append(
                "A campfire! Its firelight is a safe zone. "
                "Rest, fletch, or sharpen — choose one."
            )
            self._play("shrine")

    def choose_campfire(self, choice: str) -> bool:
        """Make the campfire choice; costs a turn, still safe.

        A no-benefit choice is refused and the overlay stays open;
        Esc (close_overlay) leaves the fire ready for later.
        """
        campfire = campfire_at(self.campfires, self.player.position)
        if (
            campfire is None
            or campfire.spent
            or not self.player.is_alive
        ):
            self.overlay = None
            return False
        if self._skip_status(self.player) is not None:
            # Stunned/frozen: the attempt is the lost action, the
            # fire stays ready, and the overlay stays open.
            self._resolve_stunned_turn()
            if not self.player.is_alive:
                self.overlay = None
            return False
        outcome = apply_campfire_choice(
            campfire, self.player, self.inventory, choice
        )
        if not outcome.spent:
            self.log.append(
                "That would do nothing now — the campfire "
                "stays ready. Choose another, or Esc to leave."
            )
            return False
        self.overlay = None
        if choice == "rest":
            message = (
                f"You rest by the fire and recover "
                f"{outcome.healed} HP."
            )
            if outcome.cured_poison:
                message += " The warmth sweats out the poison."
        elif choice == "fletch":
            message = (
                f"You fletch {outcome.arrows_gained} arrows and "
                f"harden their heads (+{outcome.arrow_bonus} "
                "bow damage)."
            )
        else:
            message = (
                "You sharpen your weapon on a fire-warmed stone "
                f"(+{outcome.sharpen_bonus} melee attack)."
            )
        self.log.append(message + " The fire dies to embers.")
        self._play("shrine")
        self.visual_effects.queue_burst("pickup", self.player.position)
        # The truce covers this turn's enemy phase, then ends.
        self._resting_safe = True
        self._finish_player_turn()
        self._resting_safe = False

        return True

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
                else "antidote"
                if template.get("heal", 0) <= 0 and template.get("cures_status")
                else "heal"
            )
            return f"{self._key_text(action)} drink: {', '.join(effects)}."
        if kind == "weapon":
            text = (
                f"{self._key_text('shoot')} shoot / "
                f"{self._key_text('target')} target: "
                f"{template.get('damage', 0) + self._talent_bonus('deadeye')} "
                f"damage, range "
                f"{template.get('range', 0) + self._talent_bonus('longshot')}"
            )
            if template.get("status_on_hit"):
                text += (
                    f", inflicts "
                    f"{status_name(template['status_on_hit']).lower()}"
                )
            return text + "; uses arrows."
        if kind == "ammo":
            if template.get("status_on_hit"):
                return (
                    "coated bow ammunition, spent first: inflicts "
                    f"{status_name(template['status_on_hit']).lower()} "
                    f"({status_detail(template['status_on_hit'])}), "
                    f"{template.get('damage_delta', 0)} damage."
                )
            return "bow ammunition; each shot uses 1."
        if kind == "consumable":
            spec = next(
                (
                    candidate
                    for candidate in (
                        consumable_spec(key)
                        for key in CONSUMABLE_ORDER
                    )
                    if candidate is not None
                    and candidate.effect == template.get("effect")
                ),
                None,
            )
            summary = spec.summary if spec is not None else "tradeoff item"
            return (
                f"{self._key_text('use_item')} use: {summary} "
                "(costs a turn)."
            )
        if kind == "bomb":
            status_key = template.get("status_on_hit", "")
            action = "frost" if status_key == "frozen" else "stun"
            text = (
                f"{self._key_text(action)} throw / "
                f"{self._key_text('target')} target: "
                f"range {template.get('range', 0)}, inflicts "
                f"{status_name(status_key)} ({status_detail(status_key)})"
            )
            secondary = template.get("secondary_status_on_hit")
            if secondary:
                # Crafted tempest bomb: both statuses land; either
                # throw key (stun/frost) can throw it. Kept short
                # so the full-inventory panel still fits.
                return (
                    f"{self._key_text('stun')}/{self._key_text('frost')} "
                    f"throw: range {template.get('range', 0)}, "
                    f"{status_name(status_key)} + "
                    f"{status_name(secondary)} "
                    f"({status_detail(secondary)})."
                )
            return text + "."
        if kind == "armor":
            return (
                f"+{template.get('defense_bonus', 0)} defense when "
                "equipped (walk over better armor to equip)."
            )
        if kind == "melee_weapon":
            if template.get("reach", 1) > 1:
                return (
                    f"+{template.get('attack_bonus', 0)} melee attack, "
                    f"Reach {template['reach']}: strike a foe two "
                    "tiles away in a straight line."
                )
            return (
                f"+{template.get('attack_bonus', 0)} melee attack when "
                "equipped (walk over a better weapon to equip)."
            )
        if kind == "scroll" and template.get("effect") == "reveal":
            return (
                f"{self._key_text('use_item')} use: map the whole "
                f"floor; every foe is alerted for "
                f"{REVEAL_ALERT_TURNS} turns (costs a turn)."
            )
        if kind == "scroll" and template.get("effect") == "mapping":
            return (
                f"{self._key_text('use_item')} use: chart the "
                "floor — no markers, no alarm."
            )
        if kind == "scroll" and template.get("effect") == "blink":
            text = (
                f"{self._key_text('blink')} read: teleport to a random "
                "visible safe tile (costs a turn)."
            )
            if is_wild_depth(self.level) and not self.tutorial_active:
                text += (
                    f" Wild magic here: {surge_percent(self.level)}% "
                    "surge chance — help or harm."
                )
            return text
        if kind == "scroll" and template.get("effect") == "vanish":
            return (
                f"{self._key_text('blink')} read: blink + smoke; "
                f"no enemy aim for {template.get('smoke_turns', 3)} "
                "turns (costs a turn)."
            )
        if kind == "smoke":
            if template.get("smoke_turns", 3) > 3:
                return (
                    f"{self._key_text('smoke')} use: clear enemy aim; "
                    f"cannot aim for {template['smoke_turns']} turns."
                )
            return (
                f"{self._key_text('smoke')} use: clear enemy aim; "
                "ranged enemies cannot aim for "
                f"{template.get('smoke_turns', 3)} turns (costs a turn)."
            )
        if kind == "key":
            return "walk into a locked door to unlock it (key is spent)."
        return "carried item."

    def debug_lines(self) -> list[str]:
        """Debug overlay text (dev tools only, free to read).

        Live run/floor state for reproducing a bug from a seed:
        derivation (seed/depth/level seed/event), hero, spawn
        counts by key, and the presentation settings. Kept as
        data like the other overlays; fits the panel at both
        text sizes. Never reachable without ``--dev-tools``.
        """
        living = [enemy for enemy in self.enemies if enemy.is_alive]
        boss = self.boss_enemy()
        event = self.floor_event.key if self.floor_event else "none"
        statuses = ", ".join(
            f"{status.key} {status.turns_remaining}"
            for status in self.player.statuses
        ) or "none"
        inventory = ", ".join(
            f"{key} x{count}"
            for key, count in sorted(self.inventory.items())
            if count
        ) or "empty"
        cooldowns = ", ".join(
            f"{key} {self.ability_cooldown(key)}"
            for key in ABILITY_ORDER
        )

        def counted(label: str, objects) -> list[str]:
            # Count lists wrap onto indented lines so a crowded
            # floor still fits the panel at large text.
            entries = format_counts(count_by_key(objects)).split(", ")
            lines = [f"{label} {entries[0]}"]
            for entry in entries[1:]:
                if len(lines[-1]) + len(entry) + 2 <= 68:
                    lines[-1] += f", {entry}"
                else:
                    lines.append(f"  {entry}")
            return lines

        return [
            "Debug — dev tools (free to read, never saved)",
            (
                f"seed {self.seed} depth {self.level} "
                f"level seed {level_seed_for(self.seed, self.level)}"
            ),
            (
                f"{self.difficulty} / {self.hero_class} / "
                f"{self.biome.key} / event {event}"
                f"{' / daily' if self.daily else ''}"
                f"{' / tutorial' if self.tutorial_active else ''}"
            ),
            (
                f"turn {self.turn_count} kills "
                f"{self.enemies_defeated} rooms {len(self.rooms)} "
                f"explored {len(self.explored)} "
                f"visible {len(self.visible)}"
            ),
            (
                f"hero {self.player.position} HP "
                f"{self.player.hp}/{self.player.max_hp} atk "
                f"{self.player.effective_attack} def "
                f"{self.player.effective_defense}"
            ),
            f"statuses {statuses}; smoke {self.smoke_turns}",
            f"cooldowns {cooldowns}",
            f"inventory {inventory}",
            (
                f"stairs {self.stairs} pillars {len(self.pillars)} "
                f"decor {len(self.decor)} vault "
                f"{len(self.vault_tiles)}"
            ),
            *counted(f"enemies {len(living)}:", living),
            (
                f"visible {len(self.visible_enemies())} elites "
                f"{sum(1 for e in living if e.is_elite)} boss "
                f"{boss.key if boss is not None else 'none'}"
                f"{' aiming' if any(e.aiming for e in living) else ''}"
            ),
            *counted("items:", self.items),
            *counted(
                f"traps (revealed "
                f"{sum(1 for trap in self.traps if trap.revealed)}):",
                self.traps,
            ),
            (
                f"shrines {format_counts(count_by_key(self.shrines))} "
                f"doors {len(self.doors)}"
            ),
            (
                f"palette {self.palette} large {self.large_text} "
                f"light {self.lighting} motion "
                f"{'reduced' if self.reduced_motion else 'full'}"
            ),
            (
                f"fx {self.effects_intensity}% bright "
                f"{self.brightness} anim {self.animation_speed}% "
                f"lang {self.lang} lore {self.lore}"
            ),
            "F8 or Esc closes; other overlay keys switch.",
        ]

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
        lines = [
            f"{self.active_label} inventory — inspecting is free "
            f"(no turn spent)"
            if self.coop
            else self.t("inventory_title"),
            f"Gold: {self.gold} (spend it at a Merchant ($))",
            (
                f"Aether sprite (@): "
                f"{'dismissed' if not self.companion_enabled else 'zap ready' if self.companion.cooldown == 0 else 'zap in ' + str(self.companion.cooldown)} "
                f"({self._key_text('companion')} toggles)."
            )
            if self.companion_kind != "pup"
            else (
                f"Moss pup (&): "
                f"{'dismissed' if not self.companion_enabled else 'fetched on this floor' if self.companion.fetch_level == self.level else 'ready to fetch'} "
                f"({self._key_text('companion')} toggles)."
            ),
        ]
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
        # Equipment shares one line per slot kind and a deep
        # tradeoff-consumable stash compacts to name/count pairs
        # (the U overlay spells each trade out), so the full
        # inventory still fits the panel at both text sizes.
        armor_carried = [
            key for key in carried
            if templates.get(key, {}).get("kind") == "armor"
        ]
        weapons_carried = [
            key for key in carried
            if templates.get(key, {}).get("kind") == "melee_weapon"
        ]
        wave2_carried = [
            key for key in carried if key in CONSUMABLE_ORDER
        ]
        compact_wave2 = len(wave2_carried) > 2
        grouped = set(armor_carried) | set(weapons_carried)
        if compact_wave2:
            grouped |= set(wave2_carried)
        for key in carried:
            if key in grouped:
                continue
            template = templates.get(key, {"name": key})
            lines.append(
                f"{template.get('name', key)} x{self.inventory[key]} — "
                f"{self._item_description(template, status_templates)}"
            )
        if armor_carried:
            parts = [
                f"{templates[key].get('name', key)} "
                f"x{self.inventory[key]}"
                for key in armor_carried
            ]
            bonuses = "/".join(
                f"+{templates[key].get('defense_bonus', 0)}"
                for key in armor_carried
            )
            lines.append(
                "Armor carried: " + ", ".join(parts)
                + f" ({bonuses} defense; walk over better)."
            )
        if weapons_carried:
            # Classic weapons on one line, spears on their own:
            # six weapons on a single line outgrew the panel, and
            # the spear line can name the family's Reach 2.
            families = (
                (
                    "Weapons carried",
                    [
                        key for key in weapons_carried
                        if templates[key].get("reach", 1) <= 1
                    ],
                    "",
                ),
                (
                    "Spears carried",
                    [
                        key for key in weapons_carried
                        if templates[key].get("reach", 1) > 1
                    ],
                    ", Reach 2",
                ),
            )
            for label, family_keys, suffix in families:
                if not family_keys:
                    continue
                parts = [
                    f"{templates[key].get('name', key)} "
                    f"x{self.inventory[key]}"
                    for key in family_keys
                ]
                bonuses = "/".join(
                    f"+{templates[key].get('attack_bonus', 0)}"
                    for key in family_keys
                )
                # Three spears plus the suffix outgrow the panel
                # at large text; wrap the family two per line,
                # like the consumables summary below.
                head, tail = (parts, []) if len(parts) <= 2 else (
                    parts[:2], parts[2:]
                )
                lines.append(
                    f"{label}: " + ", ".join(head)
                    + f" ({bonuses} melee attack{suffix}; "
                    "walk over better)."
                )
                if tail:
                    lines.append("  " + ", ".join(tail))
        if compact_wave2:
            parts = [
                f"{templates[key].get('name', key)} "
                f"x{self.inventory[key]}"
                for key in wave2_carried
            ]
            for index in range(0, len(parts), 2):
                prefix = (
                    f"{self._key_text('use_item')} consumables: "
                    if index == 0
                    else "  "
                )
                suffix = (
                    f" — {self._key_text('use_item')} explains trades."
                    if index + 2 >= len(parts)
                    else ";"
                )
                lines.append(
                    prefix + ", ".join(parts[index:index + 2]) + suffix
                )
        # Abilities ride on the class line (flavored names, keys,
        # cooldown pips): the full-inventory overlay is already at
        # the large-text panel height, so no new line can be added.
        patron_text = (
            f" Patron: {self.patron.name}."
            if self.patron is not None
            else ""
        )

        if self.npc_quest is not None:
            lines.append(
                f"{self.quest_tag()} "
                f"(reward {self.npc_quest.reward_text()}, "
                f"from {self.npc_quest.giver_name})"
            )

        quest = ""
        if self.class_settings.quest_text:
            quest = (
                f" Quest {self.class_quest_progress}/"
                f"{self.class_settings.quest_goal}."
            )
        lines.append(
            f"Class: {self.hero_class_label} — "
            f"{self.class_settings.trait_text}. {self.ability_text()}."
            f"{patron_text}{quest}"
        )
        relic = self.relic
        relic_text = (
            f" Relic: {relic.name} ({relic.summary})."
            if relic is not None
            else " Relic: none."
        )
        equipped = (

            f"Equipped: {self.armor_text()}; {self.weapon_text()} "
            f"(melee only).{relic_text}"
        )
        # Enchanted gear names its trait here (the HUD name already
        # carries the affix; this spells out what it does).
        enchantments = load_enchantments()
        for gear_name, enchant_key in (
            (self.player.armor_name, self.player.armor_enchant),
            (self.player.weapon_name, self.player.weapon_enchant),
        ):
            enchantment = enchantment_by_key(enchantments, enchant_key)
            if enchantment is not None and gear_name:
                lines.append(
                    f"Enchanted: {gear_name} — "
                    f"{enchantment.description}."
                )

        if self.player.sharpen_bonus or self.player.arrow_bonus:
            equipped += (
                f" Campfire: sharpen +{self.player.sharpen_bonus}, "
                f"arrows +{self.player.arrow_bonus}."
            )
        lines.append(equipped)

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
        for label, turns, note in (
            ("Haste", self.haste_turns,
             f"foes half pace, -{HASTE_DEFENSE_PENALTY} defense"),
            ("Stone skin", self.stone_skin_turns,
             (f"+{STONE_SKIN_DEFENSE} defense, "
              f"-{STONE_SKIN_ATTACK_PENALTY} melee")),
            ("Ward", self.ward_turns, "all statuses turned aside"),
            ("Drowsy", self.feast_turns, "-1 attack/defense"),
        ):
            if turns > 0:
                entries.append(
                    f"{label} ({turns} "
                    f"{'turn' if turns == 1 else 'turns'} "
                    f"{pip_text(turns)}; {note})"
                )
        if not entries:
            lines.append(self.t("statuses_none"))
        else:
            for index in range(0, len(entries), 2):
                prefix = self.t("statuses_prefix") if index == 0 else "  "
                lines.append(prefix + "; ".join(entries[index:index + 2]))
        if self.talents:
            names = [talent_settings(key).name for key in self.talents]
            for index in range(0, len(names), 3):
                prefix = "Talents: " if index == 0 else "  "
                lines.append(prefix + ", ".join(names[index:index + 3]))
        if self.pending_talents:
            lines.append("A talent choice is waiting (1/2/3).")
        lines.append(self._overlay_footer("inventory"))

        lines.append(
            f"Crafting {self._key_text('craft')}: combine 2 consumables. "
            + self._overlay_footer("inventory")
        )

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
            self.t("help_title"),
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
                f"{self._key_text('smoke')}. "
                "Tap/click floor/foe; buttons act."
            ),
            (
                f"Heal {self._key_text('heal')}; regen "
                f"{self._key_text('regen')}; antidote "
                f"{self._key_text('antidote')}; blink "
                f"{self._key_text('blink')}; use "
                f"{self._key_text('use_item')} consumables; "
                "descend "
                f"{self._key_text('descend', limit=1)}."
            ),
            (
                f"{self._key_text('whirlwind')} "
                f"{self.ability_name('whirlwind')} hits adjacent foes "
                f"({ability_settings('whirlwind').cooldown} cd)."
            ),
            (
                f"Achievements {self._key_text('achievements')}."
            ),
            (
                f"Inventory {self._key_text('inventory')}; help "
                f"{self._key_text('help')}; palette "
                f"{self._key_text('palette')}; text "
                f"{self._key_text('large_text')}. "
                f"Sound {self._key_text('mute')}; music "
                f"{self._key_text('music')}; motion "
                f"{self._key_text('reduced_motion')}; fx "
                f"{self._key_text('effects_intensity')}; bright "
                f"{self._key_text('brightness')}; hints "
                f"{self._key_text('hints')}."
            ),
            (
                f"Inspect {self._key_text('inspect')} (cycles visible "
                f"enemies); past runs {self._key_text('records')}; "
                f"achievements {self._key_text('achievements')}. "
                f"stats {self._key_text('stats')}. "
                f"speedrun {self._key_text('speedrun')}."
            ),
            (
                f"quest {self._key_text('quest')}. "

                f"codex {self._key_text('codex')}. "
                f"Cancel {self._key_text('cancel')}; save "
                f"{self._key_text('save')}; load "
                f"{self._key_text('load')}; restart "
                f"{self._key_text('restart')}. "
                f"Board {self._key_text('leaderboard')}. "
                f"sync {self._key_text('profile_sync')}."
            ),
            (
                "Menu keys are fixed: 1/2/3 difficulty, S seed, "
                "D daily, E mode, 0 tutorial, A arena, 4/5/6/7/8 class,"
            ),
            (
                "F1 help, F2 lighting, F3 motion, F4 fx, "
                "F6 bright, F7 lore, "
                f"{self._key_text('codex')} codex, / profile, "
                f"{self._key_text('text_spacing')} spacing,"
            ),
            (
                "F8 music, ` chroma, "
                f"{self._key_text('seasonal')} seasonal, "
                f"{self._key_text('settings')} settings, "
                f"{self._key_text('save_slot')} slot, "
                "F10, "
                "F11 full, "
                "F12 shot, "
                f"log {self._key_text('export_log')}."
            ),
            (
                "Gamepad: dpad/stick move (hold to repeat); "
                f"{self._pad_text('confirm')} confirm/descend, "
                f"{self._pad_text('cancel')} cancel, "
                f"{self._pad_text('target')} target, "
                f"{self._pad_text('wait')} wait,"
            ),
            (
                f"{self._pad_text('inventory')} inventory, "
                f"{self._pad_text('bow')} bow, "
                f"{self._pad_text('help')} help, "
                f"{self._pad_text('pause')} menu, "
                f"{self._pad_text('potion')} potion"
                + (
                    f", {self._pad_screenshot_text()} screenshot."
                    if self._pad_screenshot_text() is not None
                    else "."
                )
            ),
            (
                self.t("help_goal", biome=self.biome.name)
                if self.lang in ("pt", "es")
                else (
                    "Goal: find the stairs (>) and descend deep. "
                    f"Biome: {self.biome.name}: "
                    f"{self._biome_mechanic_short()};"
                    f" layout: {LAYOUT_NAMES[self.floor_layout]}."
                )
            ),
            (
                "Boss ward seals the stairs; "
                "final boss 20; darkness/rich/haunted/quiet/blood moon; "
                "slam/charge!"
            ),
            (
                "Wild magic: depth 6+ scrolls surge "
                "when read — help or harm."
            ),
            (
                "Doors guard loot (brass key); bump or inspect "
                "cracked walls: secret caches — some chests bite!"
            ),
            *(
                [
                    (
                        f"{self.active_seasonal_event.name}: step "
                        "on its offering "
                        f"[{self.active_seasonal_event.glyph}] "
                        f"while hurt to restore {OFFERING_HEAL} HP "
                        "once per floor; decor is harmless."
                    )
                ]
                if self.active_seasonal_event is not None
                else []
            ),
            (
                "Deep vaults may hold enchanted gear; biome "
                "variants 16+ turn strange."
            ),
            (
                # Compressed to fit the help panel's width
                # budget at large text: the bell/rune details
                # live in the guide and the traps' own log lines.
                "Traps hide until you step beside one; dart: "
                f"dodge! Disarm {self._key_text('disarm')} a "
                "spotted trap for XP; a slip springs it."
            ),
            (
                f"Shrines ({shrine.glyph}) heal {shrine_percent}% max HP "
                "once: step on while hurt (full HP: stays ready)."
            ),
            (
                f"Craft {self._key_text('craft')}: combine 2 consumables "
                "into a stronger one (a turn; free on a ready shrine)."
            ),
            (
                f"Ward shrines ({ward.glyph}) clear poison/stun/frozen "
                f"and steady you {ward.ward_turns} turns, once."
            ),
            (
                "God shrines (Ω): step on one, choose a patron 1/2/3 "
                "(boon+bane); Esc declines."
            ),
            (
                "Campfires (c, rare): step on one to rest/fletch/"
                "sharpen once; firelight is a safe zone."
            ),
            (
                f"Forges ({FORGE_GLYPH}, rare, level 3+): step on to "
                "temper weapon/armor +1 tier (max 3)"
            ),
            "for burned offerings or gold; Esc declines, choice costs a turn.",

            (

                "Wanderers (g ghost, @ peddler) are friendly: bump "
                "to talk. Errands pay supplies; ! = offer/turn-in."
            ),
            (

                "Poison ticks each turn; regeneration heals first. "
                "Health potions and antidotes cure poison."
            ),
            (
                "Stun/frozen skip; any damage shatters frozen; "
                "steadied after: neither can lock you out."
            ),
            (
                "Ranged foes aim for a turn first — break sight, "
                f"shoot, dash, smoke ({self._key_text('smoke')}). "
                "Targeting forecasts damage."
            ),
            (
                "Star elites (3+) drop potions; elites/bosses/vaults "
                "may drop relics — one slot, walk over to choose."
            ),
            (
                "Endgame elites: crown champions (16+) drop "
                "greater health potions."


            ),
            f"{self.ascension_label}: menu +/- stacks tiers.",
            (
                "Free: targeting/cancel, palette, text, mute, light, "
                "motion, fx, seasonal, "
                f"anim {self._key_text('animation_speed')}, "
                f"log {self._key_text('export_log')}, F11, overlays."
            ),
            (
                "Aether sprite (@) follows, zaps visible foes for "
                f"{ZAP_DAMAGE}, hints at potions; "
                f"{self._key_text('companion')} toggles "
                f"({self.companion_label})."
            )
            if self.companion_kind != "pup"
            else (
                "Moss pup (&) follows; after a fight it fetches a "
                "potion or arrows when you run low, once a floor; "
                f"{self._key_text('companion')} toggles "
                f"({self.companion_label})."
            ),
            *(
                [
                    (
                        "Co-op: P1 WASD + letters; P2 arrows/numpad "
                        "(KP5 wait, KP1 heal, KP3 regen, KP9 shoot,"
                    ),
                    (
                        "KP7 target, KP0 smoke, KP+ blink, KP. "
                        "descend). Alternate turns, then foes act; "
                        "both must fall to lose."
                    ),
                    (
                        "Either hero may descend, bringing the "
                        "partner; a fallen partner revives at 25% HP."
                    ),
                ]
                if self.coop
                else []
            ),
            (
                "Merchants ($) sell supplies (level 2+): bump or "
                f"press {self._key_text('shop')} beside one."
            ),
            *MINIMAP_LEGEND_LINES,
            *(
                f"Keybindings: {warning}"
                for warning in self.keybinding_warnings[:3]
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
        footer = self.t(
            "inspect_footer", key=self._key_text("inspect")
        )
        if not visible:
            return [
                self.t("inspect_none_title"),
                self.t("inspect_none_body"),
                footer,
            ]
        enemy = self.inspected if self.inspected in visible else visible[0]
        template = load_enemy_templates().get(enemy.key, {})
        status_templates = load_status_templates()
        position = visible.index(enemy) + 1
        title = self.t(
            "inspect_title",
            name=enemy.name,
            position=position,
            total=len(visible),
        )
        if enemy.is_boss:
            title += " — BOSS"
        elif enemy.is_champion:
            title += " — CHAMPION"
        elif enemy.is_elite:
            title += " — ELITE"
        lines = [title]
        tier = template.get("tier")
        tier_text = (
            self.t("inspect_tier", tier=tier)
            if isinstance(tier, int)
            else ""
        )
        tiles = distance(self.player.position, enemy.position)
        lines.append(
            self.t(
                "inspect_stats",
                tier=tier_text,
                hp=enemy.hp,
                max_hp=enemy.max_hp,
                attack=enemy.effective_attack,
                defense=enemy.effective_defense,
                speed=enemy.speed,
                tiles=f"{tiles:.1f}",
            )
        )
        if enemy.ranged_range:
            lines.append(
                self.t(
                    "inspect_ranged",
                    range=enemy.ranged_range,
                    attack=enemy.effective_ranged_attack,
                )
            )
        else:
            lines.append(self.t("inspect_melee"))
        inflicts = enemy.inflicts_status
        if inflicts is not None:
            detail = self._status_detail(
                status_templates.get(inflicts.key, {})
            )
            lines.append(
                self.t(
                    "inspect_inflicts", name=inflicts.name, detail=detail
                )
            )
        else:
            lines.append("Hits inflict no status.")
        behavior_line = behavior_inspect_line(enemy)
        if behavior_line:
            lines.append(behavior_line)
        if enemy.is_boss:
            lines.append(
                "Boss: clear the wave to advance."
                if self.arena_active
                else "Boss: its ward seals the stairs until it falls. "
                f"Phase {enemy.boss_phase} of 3"
                + (
                    f", enrage {enemy.boss_enrage}."
                    if enemy.boss_enrage
                    else "."
                )
            )
            if enemy.key == GLOOM_HERALD_KEY:
                lines.append(
                    "At 2/3 and 1/3 HP: stronger, summons aid. "
                    "Its gloom marks hatch around you and erupt "
                    "next turn — step off them or stun it."
                )
            else:
                lines.append(
                    "At 2/3 and 1/3 HP: stronger, summons aid. "
                    "Hatched slam/charge lands next turn — "
                    "step out or stun it."
                )
            if enemy.boss_telegraph_kind:
                lines.append(
                    f"Intent: {enemy.boss_telegraph_kind} wound up — "
                    "the hatched tiles are hit next turn!"
                )
        if enemy.key == GLOOM_HERALD_KEY:
            lines.append(
                "Gloom marks: every few turns it marks the floor "
                "around you; the marked tiles erupt at the start "
                "of its next turn. One tile beside you is always "
                "left unmarked."
            )
            if enemy.herald_marks:
                lines.append(
                    "Intent: gloom marks are laid — the hatched "
                    "tiles erupt next turn!"
                )
        if enemy.key == FROST_REVENANT_KEY:
            if enemy.boss_phase_triggered:
                lines.append(
                    "Gravefrost: shell shattered — poison shed, "
                    "steadied, attack raised."
                )
            else:
                lines.append(
                    "Gravefrost: at half HP its shell shatters — "
                    "poison shed, steadied, +2 attack."
                )
        if enemy.key == FINAL_BOSS_KEY:
            lines.append(
                "Final boss: the deep's last seal-keeper."
            )
        if enemy.is_champion:
            drop = load_item_templates().get(enemy.champion_drop, {})
            drop_name = drop.get("name", "a greater health potion")
            lines.append(
                f"Champion: endgame elite; drops a {drop_name}."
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
                behavior=enemy.behavior,
                fleeing=is_fleeing(
                    behavior=enemy.behavior,
                    hp=enemy.hp,
                    max_hp=enemy.max_hp,
                    is_boss=enemy.is_boss,
                    is_elite=enemy.is_elite,
                ),
                pack_nearby=bool(
                    enemy.behavior == "pack"
                    and packmates(
                        enemy.position,
                        enemy.key,
                        [
                            (other.key, other.position, other.is_alive)
                            for other in self.enemies
                            if other is not enemy
                        ],
                    )
                ),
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
            lines.append(self.t("statuses_none"))
        else:
            for index in range(0, len(entries), 2):
                prefix = self.t("statuses_prefix") if index == 0 else "  "
                lines.append(prefix + "; ".join(entries[index:index + 2]))
        lines.append(footer)
        return lines

    def merchant_adjacent(self) -> bool:
        """True when the hero stands beside (or on) the merchant."""
        if self.merchant is None:
            return False
        return (
            max(
                abs(self.player.position[0] - self.merchant.position[0]),
                abs(self.player.position[1] - self.merchant.position[1]),
            )
            <= 1
        )

    def open_shop(self) -> bool:
        """Open the shop overlay if beside the merchant; free action."""
        if not self.player.is_alive:
            return False
        if self.merchant is None:
            self.log.append("There is no merchant on this floor.")
            return False
        if not self.merchant_adjacent():
            self.log.append(
                "The merchant is too far away. Stand beside the "
                f"Merchant ($) and press {self._key_text('shop')}."
            )
            return False
        # The shop always opens in buy mode; selling is a
        # deliberate toggle inside the overlay (Tab), so a stray
        # keypress can never put a sale where a purchase was meant.
        self.shop_selling = False
        self.overlay = "shop"
        return True

    def toggle_shop_mode(self) -> bool:
        """Flip the shop between buying and selling; free action.

        Only inside the shop overlay. The digit keys then act on
        the shown list — stock to buy, carried consumables to
        sell — with the same press-to-confirm contract either way.
        """
        if self.overlay != "shop":
            return False
        self.shop_selling = not self.shop_selling
        self._play("ui_click")
        return True

    def shop_sell_entries(self) -> list:
        """Carried consumables the merchant will buy back, priced.

        Recomputed from the live inventory so the sell list and
        the digit that sells an entry can never disagree.
        """
        return sellable_entries(
            self.inventory,
            load_item_templates(),
            prices=load_merchant_settings().prices,
        )

    def shop_lines(self) -> list[str]:
        """Shop overlay text: stock, prices, and the hero's gold.

        Kept as data like ``inventory_lines`` so tests can assert
        wording headlessly. Sold-out and unaffordable entries say so
        in words, never color alone. In sell mode the lines list
        only the carried consumables the merchant buys back, at
        their sell prices — gear, relics, arrows, and keys never
        appear, so the sellable set is obvious from the list.
        """
        if self.shop_selling:
            lines = [
                self.t("shop_sell_title", gold=self.gold),
                self.t("shop_sell_hint"),
                self.t("shop_switch_to_buy", key="Tab"),
            ]
            entries = self.shop_sell_entries()
            if not entries:
                lines.append(self.t("shop_sell_empty"))
            else:
                templates = load_item_templates()
                for index, entry in enumerate(entries, start=1):
                    name = templates.get(entry.key, {}).get(
                        "name", entry.key
                    )
                    lines.append(
                        self.t(
                            "shop_sell_entry",
                            index=index,
                            name=name,
                            price=entry.price,
                            count=entry.count,
                        )
                    )
            lines.append(self._overlay_footer("shop"))
            return lines
        lines = [
            f"Merchant — supplies for gold (you have {self.gold} gold)",
            "Buying is free; press a number key to buy one.",
            self.t("shop_switch_to_sell", key="Tab"),
        ]
        if self.merchant is None or not self.merchant.stock:
            lines.append("The merchant has nothing to sell.")
        else:
            templates = load_item_templates()
            for index, entry in enumerate(self.merchant.stock, start=1):
                template = templates.get(entry.key, {"name": entry.key})
                name = template.get("name", entry.key)
                if entry.key == "arrows":
                    name = f"{name} x{template.get('amount', 1)}"
                state = (
                    "SOLD OUT"
                    if entry.quantity <= 0
                    else f"x{entry.quantity} in stock"
                    if self.gold >= entry.price
                    else f"x{entry.quantity} in stock — cannot afford"
                )
                lines.append(
                    f"{index}. {name} — {entry.price} gold ({state}; "
                    f"you carry {self.inventory.get(entry.key, 0)})"
                )
        lines.append(self._overlay_footer("shop"))
        return lines

    def buy_from_merchant(self, index: int) -> bool:
        """Buy stock entry ``index`` (0-based); free, never a turn.

        Failure (sold out, cannot afford, no merchant nearby) spends
        nothing and logs why. Success deducts the price and grants
        the item (arrows grant a full bundle, like a pickup).
        """
        if not self.player.is_alive or self.merchant is None:
            return False
        if not self.merchant_adjacent():
            self.log.append("You are too far from the merchant to buy.")
            return False
        purchase = buy(self.merchant, index, self.gold)
        templates = load_item_templates()
        name = templates.get(purchase.key, {}).get("name", purchase.key)
        if not purchase.ok:
            if purchase.reason == "sold_out":
                self.log.append(f"The merchant is sold out of {name}.")
            elif purchase.reason == "cannot_afford":
                self.log.append(
                    f"{name} costs {purchase.price} gold; "
                    f"you have {self.gold}."
                )
            return False
        self.gold -= purchase.price
        amount = templates.get(purchase.key, {}).get("amount", 1)
        if not isinstance(amount, int) or amount < 1:
            amount = 1
        self.inventory[purchase.key] = (
            self.inventory.get(purchase.key, 0) + amount
        )
        self.log.append(
            f"You buy {amount} {name.lower()} for {purchase.price} "
            f"gold. ({self.gold} gold left.)"
            if purchase.key == "arrows"
            else f"You buy a {name} for {purchase.price} gold. "
            f"({self.gold} gold left.)"
        )
        self._play("pickup")
        return True

    def sell_to_merchant(self, index: int) -> bool:
        """Sell sellable entry ``index`` (0-based) back; free action.

        The entry is one of ``shop_sell_entries`` — carried
        consumables only, at half their value. Success removes one
        from the inventory and credits the gold at once; the item
        does not join the merchant's stock. Failure (no merchant,
        too far, no such entry) changes nothing. Sale gold is trade,
        not earnings: ``run_stats.gold_earned`` deliberately does
        not move, so the end-of-run summary keeps counting only
        gold earned from kills and quests.
        """
        if not self.player.is_alive or self.merchant is None:
            return False
        if not self.merchant_adjacent():
            self.log.append(self.t("shop_sell_too_far"))
            return False
        entries = self.shop_sell_entries()
        if not 0 <= index < len(entries):
            return False
        entry = entries[index]
        if self.inventory.get(entry.key, 0) <= 0:
            return False
        self.inventory[entry.key] -= 1
        self.gold += entry.price
        templates = load_item_templates()
        name = templates.get(entry.key, {}).get("name", entry.key)
        self.log.append(
            self.t(
                "shop_sold", name=name, price=entry.price, gold=self.gold
            )
        )
        self._play("pickup")
        return True

    def records_lines(self) -> list[str]:
        """Records overlay text: best runs plus recent past runs.

        Kept as data like ``inventory_lines``; reading it is a free
        action. Shows at most the ten newest history entries (the
        file keeps twenty) so the panel fits in large-text mode.
        """
        lines = [self.t("records_title")]
        for key in DIFFICULTY_ORDER:
            label = DIFFICULTIES[key].label
            lines.append(f"{label}: {best_text(self.records, key)}")
        if self.arena_best is not None:
            lines.append(f"Arena: {self._arena_best_text()}")
        if self.daily_records:
            latest_day = max(self.daily_records)
            latest = self.daily_records[latest_day]
            modifier = modifier_for_key(latest.modifier)
            label = modifier.label if modifier else latest.modifier
            lines.append(
                f"Daily best {latest_day} ({label}): "
                f"{latest.describe()} "
                f"({DIFFICULTIES[latest.difficulty].label} "
                f"{HERO_CLASSES[latest.hero_class].label})"
            )
        # Today's daily status rides along when the latest-day line
        # above doesn't already cover it (see daily_today_line).
        today_line = self.daily_today_line()
        if today_line is not None:
            lines.append(today_line)
        lines.append(f"Class bests on {self.difficulty_label}:")
        for hero_class in HERO_CLASS_ORDER:
            label = HERO_CLASSES[hero_class].label
            lines.append(
                f"  {label}: "
                f"{class_best_text(self.records, self.class_records, self.difficulty, hero_class)}"
            )
        tier_lines = [
            f"  {self.difficulty_label} A{tier}: "
            f"{ascension_best_text(self.records, self.ascension_records, self.difficulty, tier)}"
            for tier in range(1, MAX_ASCENSION + 1)
            if tier in self.ascension_records.get(self.difficulty, {})
        ]
        if tier_lines:
            lines.append("Ascension bests:")
            lines.extend(tier_lines)
        for mode in RUN_MODE_ORDER:
            label = RUN_MODES[mode].label
            victories = (
                f" (victories: {self.victories.get(self.difficulty, 0)})"
                if mode == DEFAULT_RUN_MODE
                else ""
            )
            lines.append(
                f"{label} on {self.difficulty_label}{victories}: "
                f"{mode_best_text(self.mode_records, self.difficulty, mode, self.records)}"
            )
        # The ironman best rides along only when one exists, and
        # takes a history row below like the other extra lines.
        ironman_line = None
        if self.difficulty in self.ironman_records:
            ironman_line = (
                f"{self.t('records_ironman')} "
                f"({self.difficulty_label}): "
                f"{ironman_best_text(self.ironman_records, self.difficulty)}"
            )
            lines.append(ironman_line)

        if not self.history:
            lines.append(self.t("records_empty_1"))
            lines.append(self.t("records_empty_2"))
        else:
            # An arena-best line above takes one row; show one
            # fewer history entry so the panel still fits. The
            # daily-today and ironman lines take a row the same way.
            shown = self.history[
                :10
                - (1 if self.arena_best else 0)
                - (1 if today_line is not None else 0)
                - (1 if ironman_line is not None else 0)
            ]
            lines.append(
                self.t(
                    "records_recent",
                    shown=len(shown),
                    kept=len(self.history),
                )
            )
            for run in shown:
                label = DIFFICULTIES[run.difficulty].label
                lines.append(
                    run.describe(
                        label, HERO_CLASSES[run.hero_class].label
                    )
                )
        lines.append(self.achievements_wave2.summary_line())
        lines.extend(self.save_slot_lines())
        lines.append(self._overlay_footer("records"))
        return lines

    def achievements_lines(self) -> list[str]:
        """Achievements overlay text: every unlock and its progress.

        Kept as data like ``records_lines``; reading it is a free
        action. Locked achievements show their goal (and progress
        toward multi-step ones) so the list doubles as a set of
        optional challenges; nothing here affects gameplay.
        """
        title = (
            "Achievements — "
            f"{self.achievements.unlocked_count + self.achievements_wave2.unlocked_count} of "
            f"{len(ACHIEVEMENTS) + len(ACHIEVEMENTS_WAVE2)} unlocked (free to read)"
        )
        lines = [title]
        lines.extend(self.achievements.lines())
        lines.extend(self.achievements_wave2.lines())
        lines.append(self._overlay_footer("achievements"))
        return lines

    def _check_achievements(self) -> list[str]:
        """Sync derived stats, toast fresh unlocks, and persist.

        Called after every event that can earn an achievement
        (a kill, a descent, a finished run, a load reattaching the
        records file). Derived maxima (depth, run kills) sync from
        live run state here so callers only bump their own counter.
        Toasts are log lines; persistence shares the records file
        and a failed write never interrupts play (the in-memory
        state still shows the unlock and the next event retries).
        """
        stats = self.achievements.stats
        stats.best_depth = max(stats.best_depth, self.level)
        if self.difficulty == "hard":
            stats.best_hard_depth = max(stats.best_hard_depth, self.level)
        stats.best_run_kills = max(
            stats.best_run_kills, self.enemies_defeated
        )
        messages = [
            unlock_message(achievement)
            for achievement in self.achievements.check()
        ]
        self.log.extend(messages)
        if self.records_path is not None and not self.arena_active:
            # Arena attempts never touch the dungeon records file,
            # achievements section included.
            save_achievements(self.records_path, self.achievements)
        return messages
    def note_achievement_event(
        self, stat: str, amount: int = 1, *, mode: str = "add"
    ) -> list[str]:
        """Report a lifetime event; toast + persist any unlocks.

        The one hook unmerged systems (arena, crafting, relics,
        co-op, seasonal, speedrun) call at their exactly-once
        funnels — see core/achievements_wave2.py for stat names
        and which are maxima (``mode="max"``). Returns the toast
        lines appended to the log (usually empty). Never spends a
        turn and never raises on a misreported stat.
        """
        newly = self.achievements_wave2.note(stat, amount, mode=mode)
        return self._toast_wave2_unlocks(newly)

    def _toast_wave2_unlocks(self, newly: list) -> list[str]:
        """Log fresh unlocks and persist the wave-2 state."""
        toasts = [wave2_unlock_message(item) for item in newly]
        self.log.extend(toasts)
        if (
            self.records_path is not None
            and not self.arena_active
            and self.achievements_wave2.dirty
            and save_wave2(self.records_path, self.achievements_wave2)
        ):
            self.achievements_wave2.dirty = False
        return toasts

    def profile_lines(self) -> list[str]:
        """Profile overlay: lifetime stats and starting perks.

        Kept as data like ``records_lines``; reading it is free.
        Digits 1-6 select an unlocked perk for the next run,
        0 turns perks off, and the profile key toggles the
        master switch (see ``handle_key``). Locked perks show
        their progress, never just a color/glyph state.
        """
        profile = self.profile
        lines = ["Profile — lifetime stats and starting perks (free)"]
        lines.append(
            f"Runs {profile.runs} · kills {profile.kills} · "
            f"turns {profile.turns} · deepest depth {profile.deepest}"
        )
        by_difficulty = " · ".join(
            f"{DIFFICULTIES[key].label} {profile.difficulty_runs.get(key, 0)}"
            for key in DIFFICULTY_ORDER
        )
        by_class = " · ".join(
            f"{HERO_CLASSES[key].label} {profile.class_runs.get(key, 0)}"
            for key in HERO_CLASS_ORDER
        )
        lines.append(f"Runs by difficulty: {by_difficulty}")
        lines.append(f"Runs by class: {by_class}")
        perk = active_perk(profile)
        if not profile.perks_enabled:
            state = "off (classic start)"
        elif perk is not None:
            state = f"{perk.label} — {perk.description}"
        else:
            state = "on, none selected"
        lines.append(f"Starting perk for next run: {state}")
        if self._run_perk_key is not None and not self.choosing_difficulty:
            lines.append(
                f"This run started with: {PERKS[self._run_perk_key].label}."
            )
        lines.append(
            "Pick one perk (never stacks); it only changes the "
            "starting hero/pack, never the dungeon:"
        )
        for index, key in enumerate(PERK_ORDER):
            entry = PERKS[key]
            if is_unlocked(profile, key):
                marker = (
                    " [selected]"
                    if profile.selected_perk == key
                    and profile.perks_enabled
                    else ""
                )
                lines.append(
                    f"{index + 1}. {entry.label}{marker} — "
                    f"{entry.description}"
                )
            else:
                current, threshold = perk_progress(profile, key)
                lines.append(
                    f"{index + 1}. {entry.label} [locked "
                    f"{current}/{threshold}] — {entry.description} "
                    f"Unlock: {entry.requirement_text}."
                )
        lines.append(
            f"0 off · {self._key_text('profile')} toggles perks "
            "on/off · Esc closes. Choices save at once."
        )
        return lines

    # -- run statistics (observer; see core/run_stats.py) -------------

    def _stats_snapshot(self) -> dict:
        return {
            "hero_hp": self.player.hp,
            "enemy_hp": {id(e): e.hp for e in self.enemies},
            "inventory": dict(self.inventory),
            "kills": self.enemies_defeated,
            "turns": self.turn_count,
        }

    def _sync_run_stats(self) -> None:
        self.run_stats.sync(depth=self.level, **self._stats_snapshot())

    def _reset_stats_baseline(self) -> None:
        self.run_stats.reset_baseline(**self._stats_snapshot())

    def stats_elapsed(self) -> float:
        """Run wall-clock seconds (frozen once the hero falls)."""
        if self._stats_started_at is None:
            return self.run_stats.elapsed_seconds
        return self.run_stats.elapsed_seconds + max(
            0.0, time.monotonic() - self._stats_started_at
        )

    def stats_lines(self) -> list[str]:
        """Stats overlay text: totals + per-floor damage bars."""
        self._sync_run_stats()
        names = {
            key: str(template.get("name", key))
            for key, template in load_item_templates().items()
        }
        lines = stats_lines(
            self.run_stats,
            depth=self.level,
            turns=self.turn_count,
            elapsed_seconds=self.stats_elapsed(),
            item_names=names,
        )
        lines.append(self._overlay_footer("stats"))
        return lines

    def summary_lines(self) -> list[str]:
        """End-of-run summary screen text (core/run_summary.py).

        Built only from stats the run genuinely tracked: RunStats
        totals and event counters, the records fields (class,
        difficulty, depth, turns, seed, score), and the hero's
        level/rank. Shown when a run ends — death or finishing at
        the win screen; the first input dismisses it and is then
        handled by the usual end screen exactly as before.
        """
        self._sync_run_stats()
        stats = self.run_stats
        scored = (
            self.run_mode != DEFAULT_RUN_MODE
            or self.victory_achieved
            or self.ironman
        )
        if self.arena_active:
            outcome = self.t(
                "summary_outcome_arena", wave=self.arena_wave
            )
            depth_label = self.t("summary_wave")
            depth = self.arena_wave
            score: int | None = self.arena_score
        elif self.run_finished:
            outcome = self.t(
                "summary_outcome_victory", depth=self.level
            )
            depth_label = self.t("summary_depth")
            depth = self.level
            score = self.score
        else:
            outcome = self.t("summary_outcome_fallen", depth=self.level)
            depth_label = self.t("summary_depth")
            depth = self.level
            score = self.score if scored else None
        if self.coop:
            hero_line = (
                " + ".join(
                    hero_class_settings(key).label
                    for key in self.hero_classes
                )
                + " co-op"
            )
        else:
            hero_line = self.hero_class_label
        hero_line = f"{hero_line} · {self.difficulty_label}"
        if self.ascension:
            hero_line += f" A{self.ascension}"
        if self.ironman:
            hero_line += f" · {self.t('summary_ironman')}"
        labels = {
            "turns": self.t("summary_turns"),
            "time": self.t("summary_time"),
            "kills": self.t("summary_kills"),
            "damage_dealt": self.t("summary_damage_dealt"),
            "damage_taken": self.t("summary_damage_taken"),
            "gold": self.t("summary_gold"),
            "items": self.t("summary_items"),
            "bosses": self.t("summary_bosses"),
            "relics": self.t("summary_relics"),
            "fonts": self.t("summary_fonts"),
            "vaults": self.t("summary_vaults"),
            "cursed": self.t("summary_cursed"),
            "imbues": self.t("summary_imbues"),
            "secrets": self.t("summary_secrets"),
            "score": self.t("summary_score"),
            "seed": self.t("summary_seed"),
        }
        return run_summary_lines(
            RunSummary(
                title=self.t("summary_title"),
                outcome=outcome,
                hero_line=hero_line,
                depth_label=depth_label,
                depth=depth,
                turns=self.turn_count,
                duration=format_run_duration(self.stats_elapsed()),
                kills=self.enemies_defeated,
                damage_dealt=stats.damage_dealt,
                damage_taken=stats.damage_taken,
                items_used=stats.items_used,
                gold_earned=stats.gold_earned,
                bosses_defeated=stats.bosses_defeated,
                relics_taken=stats.relics_taken,
                fonts_channeled=stats.fonts_channeled,
                vaults_opened=stats.vaults_opened,
                cursed_floors_survived=stats.cursed_floors_survived,
                forge_imbues=stats.forge_imbues,
                secrets_found=stats.secrets_found,
                hero_level_line=self.t(
                    "summary_hero_level",
                    level=self.hero_level,
                    rank=self.hero_rank(),
                ),
                score=score,
                seed=self.seed,
                daily_line=(
                    self.t(
                        "summary_daily",
                        date=self.daily_date.isoformat(),
                        seed=self.seed,
                    )
                    if self.daily and self.daily_date
                    else None
                ),
                footer=self.t(
                    "summary_footer",
                    restart=self._key_text("restart"),
                    records=self._key_text("records"),
                ),
            ),
            labels,
        )

    def dismiss_run_summary(self) -> bool:
        """Dismiss the end-of-run summary; True if it was showing.

        The summary is a layer over the end screen, not a mode of
        its own: the first input there (key, pad, tap) dismisses
        it and is then handled exactly as the banner underneath
        would handle it, so every end-screen key keeps its usual
        meaning. The leaderboard name prompt outranks the summary:
        typing there leaves it up (the banner shows the prompt).
        """
        if not self._summary_showing:
            return False
        if self.entering_name:
            return False
        if not (self.party_defeated or self.run_finished):
            return False
        self._summary_showing = False
        return True
    def cycle_leaderboard_filter(self) -> str:
        """Next leaderboard filter (all/mode/class); free action."""
        index = LEADERBOARD_FILTERS.index(self.leaderboard_filter)
        self.leaderboard_filter = LEADERBOARD_FILTERS[
            (index + 1) % len(LEADERBOARD_FILTERS)
        ]
        return self.leaderboard_filter

    def leaderboard_lines(self) -> list[str]:
        """Leaderboard overlay: top runs by score (free to read).

        Columns carry depth/kills/difficulty/class/mode; Tab
        cycles the filter (all, then each mode, then each class)
        so a Daily or Warden table is one keypress away.
        """
        shown = filter_entries(self.leaderboard, self.leaderboard_filter)
        lines = [
            "Leaderboard — top local runs by score (free to read)",
            (
                f"Filter: {filter_label(self.leaderboard_filter)} "
                f"({len(shown)} runs; Tab cycles all/mode/class)"
            ),
        ]
        if not shown:
            lines.append("No runs on this table yet. Finish a run")
            lines.append("and sign the board when prompted.")
        else:
            for rank, entry in enumerate(
                shown[:LEADERBOARD_DISPLAY_LIMIT], start=1
            ):
                lines.append(entry.describe(rank))
        lines.append(self._overlay_footer("leaderboard"))
        return lines

    @property
    def leaderboard_mode(self) -> str:
        """Leaderboard mode for this run (daily vs standard).

        Named apart from ``run_mode`` (core/run_modes.py's
        Expedition/Endless goal), which it predates as a property.
        """
        return "daily" if self.daily else "standard"

    def offer_leaderboard(self, outcome: str = "fallen") -> bool:
        """Prompt for a leaderboard name if this run qualifies.

        Called once when a run finishes (death today; a victory
        flow can call it with ``outcome="victory"``). Optional:
        Enter signs (blank signs as Anonymous), Esc skips the
        entry entirely. No leaderboard file (direct construction)
        or a run below the kept table prompts nothing.
        """
        if self.leaderboard_path is None or self.entering_name:
            return False
        if self._pending_leaderboard is not None:
            return False
        candidate = LeaderboardEntry(
            name=self.player_name or "Anonymous",
            depth=self.level,
            kills=self.enemies_defeated,
            turns=self.turn_count,
            seed=self.seed,
            difficulty=self.difficulty,
            hero_class=self.hero_class,
            mode=self.leaderboard_mode,
            outcome=outcome,
            date=date.today().isoformat(),
        )
        if not qualifies(self.leaderboard, candidate):
            return False
        self._pending_leaderboard = candidate
        self.entering_name = True
        self.name_entry = self.player_name
        return True

    def submit_leaderboard_name(self) -> int | None:
        """Sign the pending entry; returns its rank or None."""
        if not self.entering_name or self._pending_leaderboard is None:
            return None
        entry = self._pending_leaderboard.with_name(self.name_entry)
        self.entering_name = False
        self._pending_leaderboard = None
        self.player_name = entry.name
        if self.leaderboard_path is None:
            return None
        self.leaderboard, rank, _saved = add_entry(
            self.leaderboard_path, entry
        )
        self.leaderboard_rank = rank
        if rank is not None:
            self.log.append(
                f"Leaderboard: {entry.name} signs at #{rank} "
                f"with {entry.score} pts."
            )
        return rank

    def skip_leaderboard_name(self) -> None:
        """Decline the leaderboard entry (Esc at the prompt)."""
        self.entering_name = False
        self._pending_leaderboard = None
        self.name_entry = ""


    # -- crafting (core/crafting.py) -------------------------------------

    def _item_name(self, key: str) -> str:
        template = load_item_templates().get(key, {})
        return str(template.get("name", key))

    def on_ready_shrine(self) -> bool:
        """Standing on an unspent shrine: crafting there is free."""
        shrine = shrine_at(self.shrines, self.player.position)
        return shrine is not None and not shrine.spent

    def crafting_lines(self) -> list[str]:
        """Crafting overlay text: every recipe, ready or missing.

        Kept as data like the other overlays. Reading is free;
        pressing a recipe's digit crafts it (see ``craft``), which
        spends the hero's turn anywhere except on a ready shrine.
        Counts are shown per ingredient so the player can see
        exactly what is missing, never color alone.
        """
        lines = [
            "Crafting — combine 2 consumables into a stronger one",
            (
                f"Press 1-{len(RECIPES)} to craft. Crafting costs a "
                "turn; on a ready shrine it is free (shrine unspent)."
            ),
        ]
        if self.choosing_difficulty:
            lines.append("Recipes preview only — craft once the run starts.")
        for index, recipe in enumerate(RECIPES, start=1):
            inputs = " + ".join(
                f"{count}x {self._item_name(key)}"
                f"[{max(0, self.inventory.get(key, 0))}]"
                for key, count in recipe.inputs
            )
            state = (
                "[ready]"
                if can_craft(self.inventory, recipe)
                else "[missing: "
                + ", ".join(
                    f"{count}x {self._item_name(key)}"
                    for key, count in missing_ingredients(
                        self.inventory, recipe
                    ).items()
                )
                + "]"
            )
            lines.append(
                f"{index}. {self._item_name(recipe.output)} "
                f"<- {inputs} — {recipe.blurb} {state}"
            )
        lines.append(
            f"Crafted this run: {self.crafts_made}. "
            f"{self._key_text('craft')} or Esc closes; "
            f"1-{len(RECIPES)} craft."
        )
        return lines

    def craft(self, recipe: Recipe | str) -> bool:
        """Craft ``recipe`` from carried consumables; True on success.

        Costs the hero's turn (enemies act) anywhere except while
        standing on a ready shrine, where the shrine's light does
        the work for free and the shrine stays ready. A recipe
        whose ingredients are missing spends nothing — no turn, no
        partial ingredients — and says what is missing. While
        stunned/frozen the attempt is the lost action, like every
        other turn-spending action, and the ingredients are kept.
        Deterministic: no RNG, so the same pack always crafts the
        same item.
        """
        resolved = (
            recipe if isinstance(recipe, Recipe)
            else recipe_for_key(recipe)
        )
        if resolved is None or not self.player.is_alive:
            return False
        if self.choosing_difficulty:
            return False
        if self._resolve_stunned_turn():
            self.close_overlay()
            return False
        missing = missing_ingredients(self.inventory, resolved)
        if missing:
            self.log.append(
                f"Cannot craft a {self._item_name(resolved.output)}: "
                "missing "
                + ", ".join(
                    f"{count}x {self._item_name(key)}"
                    for key, count in missing.items()
                )
                + "."
            )
            return False
        crafted = apply_craft(self.inventory, resolved)
        if crafted is None:  # pragma: no cover - missing checked above
            return False
        self.inventory = crafted
        self.crafts_made += 1
        self.cancel_targeting(log=False)
        free = self.on_ready_shrine()
        self.log.append(
            f"You craft a {self._item_name(resolved.output)}"
            + (
                " in the shrine's light — it stays ready."
                if free
                else "."
            )
        )
        self._play("pickup")
        self.visual_effects.queue_burst("pickup", self.player.position)
        if not free:
            self.close_overlay()
            self._finish_player_turn()
        return True


    # -- codex (discovered enemies/items, free overlay) ---------------

    def _save_codex(self) -> None:
        save_codex(self.codex, self.codex_path)

    def _note_discoveries(self) -> None:
        """Fold what the hero can see/carry into the codex.

        Called from ``_update_fov`` (and so on every floor, move,
        and load): visible living enemies and visible floor items
        count as discovered, as does anything carried or equipped.
        Unseen things are never noted, so the codex cannot reveal
        the current floor. Persists only when something is new.
        The tutorial's dummies wear real enemy sprites, so the
        lesson discovers nothing; the real floor 1 notes the pack.
        """
        if self.tutorial_active:
            return
        changed = False
        for enemy in self.enemies:
            if enemy.is_alive and enemy.position in self.visible:
                changed |= self.codex.discover_enemy(enemy.key)
        for item in self.items:
            if item.position in self.visible:
                changed |= self.codex.discover_item(item.key)
        for key, count in self.inventory.items():
            if count > 0:
                changed |= self.codex.discover_item(key)
        for key in (self.player.armor_key, self.player.weapon_key):
            if key:
                changed |= self.codex.discover_item(key)
        if changed:
            self._save_codex()

    def cycle_codex_page(self) -> str:
        """Flip the codex overlay between enemies and items (free)."""
        index = CODEX_PAGES.index(self.codex_page)
        self.codex_page = CODEX_PAGES[(index + 1) % len(CODEX_PAGES)]
        return self.codex_page

    def codex_lines(self) -> list[str]:
        """Codex overlay text for the current page (free to read)."""
        item_templates = load_item_templates()
        status_templates = load_status_templates()
        descriptions = {
            key: self._item_description(template, status_templates)
            for key, template in item_templates.items()
        }
        return build_codex_lines(
            self.codex,
            self.codex_page,
            load_enemy_templates(),
            item_templates,
            descriptions,
            footer=(
                f"Tab or {self._key_text('codex')} flips the page; "
                "Esc closes; other keys wait until it is closed."
            ),
        )

    def _opening_log(self) -> list[str]:
        companion_text = (
            f"aether sprite companion {self.companion_label} "
            f"({self._key_text('companion')} toggles; it zaps "
            "visible foes and hints at potions)"
            if self.companion_kind != "pup"
            else f"moss pup companion {self.companion_label} "
            f"({self._key_text('companion')} toggles; it fetches "
            "a potion or arrows after a fight when you run low)"
        )
        lines = [
            (
                self.t(
                    "log_opening",
                    biome=self.biome.name,
                    tagline=self.biome.tagline,
                    difficulty=self.difficulty_label,
                    seed=self.seed_label,
                )
                if self.lang in ("pt", "es")
                else (
                    f"You descend into Aetherfall — the {self.biome.name}. "
                    f"{self.biome.tagline} "
                    f"Difficulty: {self.difficulty_label}. "
                    f"Class: {self.hero_class_label} "
                    f"({self.class_settings.trait_text}). {self.seed_label}. "
                    f"Mode: {self.run_mode_label} — "
                    f"{self.mode_settings.description}."
                )
            ),
        ]
        if self.class_settings.quest_text:
            lines.append(
                f"Class quest: {self.class_settings.quest_text} "
                f"({self.class_quest_progress}/"
                f"{self.class_settings.quest_goal}) — reward: "
                "a blink scroll."
            )
        if self.daily:
            challenge = (
                f" Challenge: {self.daily_modifier.describe()}."
                if self.daily_modifier
                else ""
            )
            lines.append(
                "Daily run: today's date is the seed (YYYYMMDD), "
                "so everyone gets this dungeon today."
                + challenge
                + f" Best today: {self.daily_best_text()}."
            )
        perk = self.run_perk
        if perk is not None:
            lines.append(
                f"Starting perk: {perk.label} — {perk.description} "
                f"({self._key_text('profile')} profile changes it "
                "for the next run.)"
            )
        if self.ascension:
            lines.append(
                f"{self.ascension_label}: "
                f"{ascension_stack_text(self.ascension)}"
            )
        if self.ironman:
            lines.append(self.t("log_ironman"))
        if self.coop:
            lines.append(
                "Hotseat co-op: P1 moves with WASD, P2 with arrows/"
                "numpad; you alternate turns, then foes act. Both "
                "must fall to lose — descending revives a fallen "
                "partner. P1 acts first."
            )
        if self._seasonal_event is not None:
            event = self._seasonal_event
            if self.seasonal_events:
                lines.append(
                    f"{event.name}: {event.announcement} Step onto "
                    f"the {event.offering_name} [{event.glyph}] "
                    f"while hurt to restore {OFFERING_HEAL} HP, "
                    f"once per floor. ({self._key_text('seasonal')} "
                    "toggles seasonal events.)"
                )
            else:
                lines.append(
                    f"{event.name} is active, but seasonal events "
                    f"are off. Press {self._key_text('seasonal')} "
                    "to show the festival dressing and offering."
                )
        if self.seed_message:
            lines.append(self.seed_message)
        if self.dev_tools:
            lines.append(
                "Dev tools on (--dev-tools): F8 opens the debug "
                "overlay. It is never saved in the run."
            )
        lines.extend(
            [
                (
                    f"Move with {move_keys_text(self.keybindings)}. "
                    f"{self._key_text('shoot')} shoots; {self._key_text('target')} "
                    f"targets; {self._key_text('stun')} stuns; "
                    f"{self._key_text('heal')} heals; {self._key_text('regen')} "
                    f"regenerates; {self._key_text('blink')} reads a blink scroll; "
                    f"{self._key_text('frost')} throws a frost bomb; "
                    f"{self._key_text('use_item')} uses tradeoff "
                    "consumables (from level 2)."
                ),
                (
                    f"Abilities: {self._key_text('dash')} "
                    f"{self.ability_name('dash')} (then a direction), "
                    f"{self._key_text('whirlwind')} "
                    f"{self.ability_name('whirlwind')} — both cool down "
                    f"after use; help ({self._key_text('help')}) explains."
                ),
                self.t("log_equip"),
                self.t("log_archers", smoke=self._key_text("smoke")),
                self.t("log_traps"),
                self.t("log_elites"),
                self.t(
                    "log_display",
                    palette=self.palette_label,
                    palette_key=self._key_text("palette"),
                    large_key=self._key_text("large_text"),
                    sound=self.sound_label,
                    mute_key=self._key_text("mute"),
                    fullscreen=self.fullscreen_label,
                    lighting=self.lighting_label,
                    lighting_key=self._key_text("lighting"),
                    motion=self.motion_label,
                    motion_key=self._key_text("reduced_motion"),
                    effects=self.effects_intensity_label,
                    effects_key=self._key_text("effects_intensity"),
                    brightness=self.brightness_label,
                    brightness_key=self._key_text("brightness"),
                ),
                self.t(
                    "log_overlays",
                    inventory=self._key_text("inventory"),
                    help=self._key_text("help"),
                ),
                (
                    "From level 3, star-marked Elite enemies are tougher "
                    "and always drop a health potion. Felling a boss "
                    "offers 1 of 3 run-long talents. Elites, bosses, "
                    "and vaults may drop a relic: one passive slot, "
                    "each with a benefit and a tradeoff — walk over "
                    "one to take it or swap."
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
                    f"({self._key_text('brightness')}); "
                    f"{companion_text}; animation "
                    f"speed {self.animation_speed_label} "
                    f"({self._key_text('animation_speed')}); "
                    f"text spacing {self.text_spacing_label} "
                    f"({self._key_text('text_spacing')}); "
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
                    f"recent runs; {self._key_text('achievements')} "
                    "shows achievements. All are free."
                    f"recent runs; {self._key_text('profile')} shows "
                    "your profile and starting perks. All free."

                    f"recent runs; {self._key_text('craft')} crafts "
                    "stronger consumables from pairs. Reading is free."

                ),
                (
                    (
                        "Main quest: follow the sunken light — "
                        f"{self._key_text('quest')} opens the quest "
                        "page (free; the HUD tracks the objective; "
                        "it never bars the stairs)."
                    )
                    if self.quest_enabled
                    else "Main quest is off for this run."
                ),
                (
                    "From level 2, a locked door guards loot: find the "
                    "brass key on the floor and walk into the door to "
                    "unlock it. Some walls are fake: bump them, or "
                    f"inspect ({self._key_text('inspect')}) beside one, "
                    "to find secret rooms — but some chests are mimics. "
                    "Frost bombs freeze enemies, but any damage "
                    "shatters the ice."
                ),
                (
                    "From level 2, some floors hold a Healing Shrine "
                    "(&): step onto it while hurt to restore "
                    f"{round(load_shrine_settings().heal_fraction * 100)}% "
                    "of max HP once. At full HP it stays ready."
                ),
                (
                    "Rare floors hold a Campfire (c): step onto it to "
                    "choose rest, fletched arrows, or a sharpened "
                    "weapon once — its firelight is a safe zone "
                    "no foe may enter or attack into."
                ),
                (
                    "Some floors also hold a Ward Shrine (§): step onto "
                    "it to clear poison/stun/frozen and steady yourself "
                    "against stun/freeze once. Venom vipers poison "
                    "with their bite — cure it or ward it off!"
                ),
                (
                    f"Rare forge rooms ({FORGE_GLYPH}, from level 3) "
                    "temper weapon or armor by one tier — paid in "
                    "burned offerings or gold. Choose wisely."

                    "Defeated enemies sometimes drop gold. From level 2, "
                    "some floors hold a Merchant ($): bump into them "
                    f"or press {self._key_text('shop')} beside them to "
                    "buy supplies. Buying is free; using them is not."


                    "Rare god shrines (Ω) offer a patron: choose 1/2/3 "
                    "for a run-long boon and bane, Esc to decline. "
                    "A later shrine lets you switch patrons."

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
        if (
            not self.choosing_difficulty
            or not isinstance(difficulty, str)
            or difficulty not in DIFFICULTIES
        ):
            return False
        self.difficulty = difficulty
        self.menu_difficulty = difficulty
        self.arena_active = False
        self.tutorial_active = False
        self.tutorial_step = TUTORIAL_DONE
        self.choosing_difficulty = False
        self.entering_seed = False
        self.seed_entry = ""
        self.overlay = None
        self.inspected = None
        self._new_record_note = ""
        self._meta_unlock_note = ""
        self.level = 1
        self.turn_count = 0
        self.enemies_defeated = 0
        self.crafts_made = 0
        self._counted_kills = set()
        self._reset_heroes()
        self._reset_relic()
        self.smoke_turns = 0
        self.talents = []
        self.pending_talents = []
        self._reset_consumable_buffs()

        self._reset_quest()

        self.wild_magic_surges = 0
        self.wild_magic_last = None
        self.first_strike_ready = True
        self.class_quest_progress = 0
        self.ability_ready_turn = {}
        self.dash_mode = False
        self._dash_i_frames = False
        self.victory_achieved = False
        self.victory_pending = False
        self.run_finished = False
        self._run_recorded = False

        self.companion = CompanionState()
        self.log = self._opening_log()
        self._death_announced = False
        self._summary_showing = False
        self._low_hp_warned = False
        self._reset_replay_recorder()
        self._generate_level()
        self._play("ui_confirm")
        self._speedrun_begin_run()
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
            return self.t("seed_only_at_start")
        # A hand-entered (or rejection-rolled random) seed is not
        # the daily seed, even if the digits happen to match.
        self.daily = False
        self.daily_date = None
        self.daily_modifier = None
        self.heroes[0] = self._starting_hero(0, self.hero_classes[0])
        self.inventories[0] = self.class_settings.starting_inventory
        self._sync_active_hero()
        self.log = self._opening_log()
        self.seed, self.seed_message = resolve_seed(text)
        self.entering_seed = False
        self.seed_entry = ""
        self.level = 1
        self._generate_level()
        if self.seed_message:
            return self.seed_message
        return self.t("seed_set", seed=self.seed)

    def start_daily(self, on: date | None = None) -> str:
        """Set the run seed to today's daily seed; returns a message.

        Only valid while the menu is open (press **D** there, or
        launch with ``--daily``). The floor regenerates from the
        daily seed under that date's challenge modifier and the
        menu stays open so the player still picks a difficulty;
        the run then names itself a daily challenge in the menu,
        HUD, and log. ``on`` is injectable for tests.
        """
        if not self.choosing_difficulty:
            return "Daily runs start from the run-start menu."
        day = on if on is not None else date.today()
        self.seed = daily_seed(day)
        self.daily = True
        self.daily_date = day
        self.daily_modifier = modifier_for_date(day)
        self.seed_message = None
        self.entering_seed = False
        self.seed_entry = ""
        self.level = 1
        # Fresh hero so Fragile's halved HP shows before the start.
        self.heroes[0] = self._starting_hero(0, self.hero_classes[0])
        self.inventories[0] = self.class_settings.starting_inventory
        self._sync_active_hero()
        self.log = self._opening_log()
        self._generate_level()
        return (
            f"Daily seed: {self.seed}. "
            f"Challenge: {self.daily_modifier.describe()}."
        )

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
        seed-entry line while typing a seed). Keys 4/5/6/7/8 still pick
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

        add(self.t("menu_step_hero"), header=True)
        if self.seed_message:
            add(self.seed_message)
        class_rows: dict[str, int] = {}
        for index, hero_class in enumerate(HERO_CLASS_ORDER):
            settings = HERO_CLASSES[hero_class]
            marker = (
                " [selected]" if hero_class == self.hero_class else ""
            )
            defense = settings.defense + settings.armor_bonus
            shown_hp = modifier_max_hp(
                settings.max_hp, self.daily_modifier
            )
            class_rows[hero_class] = len(lines)
            add(
                f"{index + 4}. {settings.label}{marker} — "
                f"{settings.description} "
                f"{shown_hp} HP, atk {settings.attack}, "
                f"def {defense}; {settings.trait_text}.",
                option=True,
            )
        add(self.t("menu_step_difficulty"), header=True)
        difficulty_rows: dict[str, int] = {}
        if self.coop:
            p2 = HERO_CLASSES[self.hero_classes[1]]
            lines.append(
                f"P2 class: {p2.label} (7/8/9) — {p2.max_hp} HP, "
                f"atk {p2.attack}; {p2.trait_text}. "
                "Co-op ON (H off): P1 WASD, P2 arrows/numpad."
            )
        for index, key in enumerate(DIFFICULTY_ORDER):
            diff_settings = DIFFICULTIES[key]
            marker = " [selected]" if key == self.menu_difficulty else ""
            recommended = (
                " (recommended)" if key == DEFAULT_DIFFICULTY else ""
            )
            difficulty_rows[key] = len(lines)
            add(
                f"{index + 1}. {diff_settings.label}{marker}{recommended} — "
                f"{diff_settings.description} "
                f"({best_text(self.records, key)})",
                option=True,
            )
        add(self.t("menu_how_to_play"), header=True)
        add("Move with arrows or WASD — walk into an enemy to attack it.")
        add("A boss guards the stairs every 5 floors — heal up first.")
        add(self.t("menu_step_start"), header=True)
        add(self.t("menu_more_options"), header=True)
        add(self.seed_label)
        add(self.t("menu_language", label=self.language_label))
        # Today's challenge is always previewed, so D is an
        # informed press; once daily is chosen it names the
        # run's own modifier/date instead of today's.
        preview_day = self.daily_date or date.today()
        preview = self.daily_modifier or modifier_for_date(preview_day)
        add(
            f"Daily challenge (D): {preview.describe()}. "
            f"Best today: {self.daily_best_text(preview_day)}."
        )
        add(
            f"Speedrun timer: {self._key_text('speedrun')} "
            "speedrun "
            + ("on." if self.speedrun_enabled else "off.")
        )
        add(
            f"Palette: {self.palette_label} (C toggles)  "
            "Large text: "
            + ("on" if self.large_text else "off")
            + " (T toggles)  "
            f"UI scale: {self.ui_scale_label} (Insert cycles)  "
            f"{self._key_text('profile_sync')} sync."
        )
        lines.append(
            f"{self.ascension_label} (+/- tiers; "
            f"{next_unlock_text(self.best_depth)}) "
            f"{ascension_short_text(self.ascension)}"
        )
        add(
            f"Sound: {self.sound_label} (M toggles)  "
            f"Music: {self.music_label} (F8 toggles)  "
            f"Fullscreen: {self.fullscreen_label} (F11 toggles)"

            f"Sprite: {self.companion_label} "
            f"({self._key_text('companion')} toggles)"
        )
        add(
            f"Torch lighting: {self.lighting_label} (F2 toggles)  "
            f"Motion: {self.motion_label} (F3 toggles)  "
            f"Spacing: {self.text_spacing_label} "
            f"({self._key_text('text_spacing')})"
        )
        add(
            f"Effects: {self.effects_intensity_label} (F4)  "
            f"Brightness: {self.brightness_label} (F6)  "
            f"Animation: {self.animation_speed_label} "
            "(F10; F12 shot)"
            + (
                f"  Seasonal: {self._seasonal_event.tag} "
                f"{self.seasonal_label} "
                f"({self._key_text('seasonal')})"
                if self._seasonal_event is not None
                else ""
            )
        )
        mode_goal = (
            "win at depth 15, then descend on"
            if self.run_mode == DEFAULT_RUN_MODE
            else "score attack, no victory"
        )
        add(
            f"Mode: {self.run_mode_label} (E toggles) — {mode_goal}."
        )
        add(
            self.t(
                "menu_ironman",
                state=self.t("on" if self.ironman else "off"),
                mult=IRONMAN_SCORE_MULTIPLIER,
            )
        )
        add(
            "I inventory. L inspect. P past runs. "
            f"{self._key_text('achievements')} achievements. F1 help. "
            "F7 lore. 0 tutorial. "
            f"{self._key_text('stats')} stats. "
            f"{self._key_text('craft')} crafting. "
            f"{self._key_text('quest')} quest."
        )
        perk = active_perk(self.profile)
        perk_text = perk.label if perk is not None else "off"
        unlocked_count = len(unlocked_perks(self.profile))
        lines.append(
            f"Perk: {perk_text} ({unlocked_count}/{len(PERK_ORDER)}; "
            "/ picks). "
            f"Save slot {self.save_slot}/{len(SAVE_SLOTS)}: "
            f"{self.active_save_slot_info().summary()} "
            "(ScrollLock cycles; --slot also works)"
        )
        lines.append(self.t("menu_overlays"))
        if self.entering_seed:
            add(
                f"Enter seed: {self.seed_entry}_ "
                "(digits, Enter confirms, Esc cancels)"
            )
            selected: int | None = len(lines) - 1
        else:
            add(
                "Arrows + Enter start. "
                "Keys: 4/5/6/7/8 class, 1/2/3 diff., A arena, "
                "O achievements. "
                f"{self._key_text('settings')} settings. "
                f"{self._key_text('codex')} codex."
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

    def _run_stats_data(self) -> dict:
        # No sync here: saving must not mutate run state (animation
        # invariance tests compare saves around draws). Stats sync
        # at turn boundaries; elapsed is stamped on descend/death.
        return self.run_stats.to_data()

    def to_save_data(self) -> dict:
        """Serialize the whole run (see core/savegame.py for the format).

        Co-op fields are additive and only written in co-op, so a
        solo save keeps exactly its classic shape; ``player`` /
        ``inventory`` / ``hero_class`` always mirror the active hero.
        """
        data = {
            "format": SAVE_FORMAT,
            "version": SAVE_VERSION,
            "game_version": __version__,
            "seed": self.seed,
            "daily": self.daily,
            "final_boss": self.final_boss,
            "tutorial_active": self.tutorial_active,
            "tutorial_step": self.tutorial_step,
            "arena_active": self.arena_active,
            "arena_wave": self.arena_wave,
            "arena_score": self.arena_score,
            "arena_waves_cleared": self.arena_waves_cleared,
            "arena_awaiting_choice": self.arena_awaiting_choice,
            "arena_best_recorded": self._arena_best_recorded,
            "daily_modifier": (
                self.daily_modifier.key if self.daily_modifier else None
            ),
            "daily_date": (
                self.daily_date.isoformat() if self.daily_date else None
            ),
            "smoke_turns": self.smoke_turns,
            "haste_turns": self.haste_turns,
            "stone_skin_turns": self.stone_skin_turns,
            "ward_turns": self.ward_turns,
            "feast_turns": self.feast_turns,
            "haste_parity": self._haste_parity,
            "adrenaline_parity": self._adrenaline_parity,
            "blood_moon_parity": self._blood_moon_parity,

            "crafts_made": self.crafts_made,

            "wild_magic_surges": self.wild_magic_surges,
            "wild_magic_last": self.wild_magic_last,
            "ability_ready_turn": dict(self.ability_ready_turn),

            "gold": self.gold,
            "merchant": (
                merchant_to_dict(self.merchant)
                if self.merchant is not None
                else None
            ),

            "difficulty": self.difficulty,
            "ascension": self.ascension,
            "hero_class": self.hero_class,
            # Starting perk this run began with (additive; older
            # saves load as the classic start they were played).
            "meta_perk": self._run_perk_key,
            "run_mode": self.run_mode,
            "ironman": self.ironman,
            "victory_achieved": self.victory_achieved,
            "victory_pending": self.victory_pending,
            "run_finished": self.run_finished,
            "run_recorded": self._run_recorded,

            "first_strike_ready": self.first_strike_ready,
            "class_quest_progress": self.class_quest_progress,
            "floor_event": (
                self.floor_event.key if self.floor_event else None
            ),
            # Cursed floor is additive: older saves omit both
            # fields and load curse-free with no chest.
            "floor_curse": (
                self.floor_curse.key if self.floor_curse else None
            ),
            "cursed_chest": (
                {
                    "position": list(self.cursed_chest["position"]),
                    "gear_key": self.cursed_chest["gear_key"],
                    "consumables": list(self.cursed_chest["consumables"]),
                    "arrows": self.cursed_chest["arrows"],
                    "opened": bool(self.cursed_chest["opened"]),
                }
                if self.cursed_chest is not None
                else None
            ),
            "floor_layout": self.floor_layout,
            # Seasonal event/offering are additive: the resolved
            # festival is run state (a loaded run keeps it across
            # a date boundary); the on/off preference is not saved.
            "seasonal_event": (
                self._seasonal_event.key if self._seasonal_event else None
            ),
            "seasonal_offering": (
                list(self.seasonal_offering)
                if self.seasonal_offering is not None
                else None
            ),
            "seasonal_offering_claimed": self.seasonal_offering_claimed,
            "level": self.level,
            "turn_count": self.turn_count,
            # Additive: channel progress on this floor's Aether
            # Font; older saves omit it and load with no channel.
            "font_channel": self.font_channel,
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
            # Additive: older saves omit secrets and load with none.
            "secrets": [secret_to_dict(secret) for secret in self.secrets],
            # Additive: older saves omit it and load with no vault.
            "sealed_vault": (
                sealed_vault_to_dict(self.sealed_vault)
                if self.sealed_vault is not None
                else None
            ),
            # Additive: older saves omit it and load with no font.
            "aether_font": (
                aether_font_to_dict(self.aether_font)
                if self.aether_font is not None
                else None
            ),
            "shrines": [shrine_to_dict(shrine) for shrine in self.shrines],
            "forge": forge_to_dict(self.forge),

            "campfires": [
                campfire_to_dict(fire) for fire in self.campfires
            ],


            "god_shrine": god_shrine_to_dict(self.god_shrine),
            "patron": self.patron_key,


            # Wandering NPCs/quests are additive: older saves omit
            # them and load with no wanderer and no errand.
            "npcs": [npc_to_dict(npc) for npc in self.npcs],
            "npc_offer": quest_to_dict(self.npc_offer),
            "npc_quest": quest_to_dict(self.npc_quest),
            "npc_announced": self._npc_announced,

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
            "biome_features": sorted(
                [f.position[0], f.position[1], f.kind, f.charges, f.pair]
                for f in self.biome_features
                if 0 <= f.position[1] < len(self.grid)
                and 0 <= f.position[0] < len(self.grid[f.position[1]])
                and self.grid[f.position[1]][f.position[0]] == FLOOR
            ),
            "vent_timer": self.vent_timer,
            # Companion state is additive; the on/off preference is
            # front-end state and never saved. Filtered against the
            # grid like pillars/decor so a hand-edited floor can
            # never produce a save its own loader rejects.
            # The chosen kind IS saved: it is run state (sprite
            # zaps, pup fetches), so a loaded run keeps its
            # companion; older saves have no field and load as
            # the sprite they always were.
            "companion_kind": self.companion_kind,
            "companion": companion_to_dict(
                self.companion
                if (
                    0 <= self.companion.position[1] < len(self.grid)
                    and 0
                    <= self.companion.position[0]
                    < len(self.grid[self.companion.position[1]])
                    and self.grid[self.companion.position[1]][
                        self.companion.position[0]
                    ]
                    == FLOOR
                )
                else CompanionState(
                    position=self.player.position,
                    cooldown=self.companion.cooldown,
                )
            ),
            "inventory": dict(self.inventory),
            "explored": sorted(list(position) for position in self.explored),
            # Additive: Scroll of Mapping memory. Older saves
            # have no field and load with an empty chart.
            "mapped_tiles": sorted(
                list(position) for position in self.mapped_tiles
            ),
            "log": list(self.log[-50:]),
            "floor_cleared_announced": self._floor_cleared_announced,
            "death_announced": self._death_announced,
            "summary_showing": self._summary_showing,
            "boss_reward_claimed": self._boss_reward_claimed,
            "potions_used_this_floor": self._potions_used_this_floor,
            "talents": list(self.talents),
            "pending_talents": list(self.pending_talents),
            "relic_key": self.relic_key,
            "main_quest": {
                "enabled": self.quest_enabled,
                "stage": self.quest_stage,
                "boss_kills": self.quest_boss_kills,
                "finale_choice": self.quest_finale_choice,
                "abandoned": self.quest_abandoned,
            },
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
            # Additive: older saves load with zeroed stats.
            "run_stats": self._run_stats_data(),

            "quest": (
                floor_quest_to_dict(self.quest) if self.quest is not None else None
            ),

        }
        # Speedrun timer/splits/eligibility, additive and omitted
        # entirely while the mode is off with nothing recorded, so
        # a classic run's save keeps its exact old shape (and
        # save-invariance checks never see a ticking clock). The
        # enabled preference itself is front-end state, reattached
        # on load like the palette.
        if (
            self.speedrun_enabled
            or self.speedrun_eligible
            or self.speedrun_timer.splits
            or self.speedrun_timer.finished
        ):
            data["speedrun"] = {
                **self.speedrun_timer.to_data(self._now()),
                "eligible": self.speedrun_eligible,
            }
        if self.coop:
            data.update(
                {
                    "coop": True,
                    "heroes": [
                        fighter_to_dict(hero) for hero in self.heroes
                    ],
                    "inventories": [
                        dict(inventory) for inventory in self.inventories
                    ],
                    "hero_classes": list(self.hero_classes),
                    "active_player": self.active_player,
                    "fallen_announced": list(self._fallen_announced),
                }
            )
        return data

    @classmethod
    def from_save_data(cls, data: object) -> Game:
        """Rebuild a run from save data, validating every field.

        Raises SaveError with a readable reason for corrupt, incomplete,
        or wrong-version saves; the current game is never half-replaced
        because the caller only swaps games after this returns.
        """
        # Versioned upgrades run first (v1 -> v2 -> ... on a copy);
        # migration normalizes shape, validation below still rejects
        # every corrupt value with its readable reason.
        migration = migrate_save_data(data)
        data = migration.data
        game = cls.__new__(cls)
        game.save_migration_report = migration
        game.last_save_backup_error = None
        game.pending_save_recovery_prompt = None
        seed = data.get("seed")
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise SaveError("Save field 'seed' must be an integer.")
        game.seed = seed
        # Daily is an additive field: older saves load as non-daily.
        daily = data.get("daily", False)
        if not isinstance(daily, bool):
            raise SaveError("Save field 'daily' must be true or false.")
        game.daily = daily
        # Final boss is additive: older saves load with it on.
        final_boss = data.get("final_boss", True)
        if not isinstance(final_boss, bool):
            raise SaveError("Save field 'final_boss' must be true or false.")
        game.final_boss = final_boss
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
        # Arena is additive: older saves load as a dungeon run.
        arena_active = data.get("arena_active", False)
        if not isinstance(arena_active, bool):
            raise SaveError(
                "Save field 'arena_active' must be true or false."
            )
        if arena_active and tutorial_active:
            raise SaveError(
                "Save cannot be both a tutorial and an arena attempt."
            )
        game.arena_active = arena_active
        for field, minimum in (
            ("arena_wave", 1),
            ("arena_score", 0),
            ("arena_waves_cleared", 0),
        ):
            value = data.get(field, minimum)
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < minimum
            ):
                raise SaveError(
                    f"Save field '{field}' must be an integer "
                    f"of at least {minimum}."
                )
            setattr(game, field, value)
        for field in ("arena_awaiting_choice", "arena_best_recorded"):
            value = data.get(field, False)
            if not isinstance(value, bool):
                raise SaveError(
                    f"Save field '{field}' must be true or false."
                )
            setattr(
                game,
                "_arena_best_recorded"
                if field == "arena_best_recorded"
                else field,
                value,
            )
        if game.arena_waves_cleared > game.arena_wave:
            raise SaveError(
                "Save arena waves cleared exceeds the current wave."
            )
        # Daily challenge is additive: older saves load with no
        # modifier, exactly as that run was played. A modifier or
        # date on a non-daily save is corrupt, not a free twist.
        daily_modifier_key = data.get("daily_modifier")
        game.daily_modifier = modifier_for_key(daily_modifier_key)
        if daily_modifier_key is not None and game.daily_modifier is None:
            raise SaveError(
                f"Save field 'daily_modifier' is unknown: "
                f"{daily_modifier_key!r}."
            )
        daily_date_text = data.get("daily_date")
        game.daily_date = None
        if daily_date_text is not None:
            if not isinstance(daily_date_text, str):
                raise SaveError(
                    "Save field 'daily_date' must be an ISO date."
                )
            try:
                game.daily_date = date.fromisoformat(daily_date_text)
            except ValueError:
                raise SaveError(
                    "Save field 'daily_date' must be an ISO date."
                ) from None
        if not game.daily:
            # A modifier/date without the daily flag (hand-edited,
            # or a save from before the flag existed) is ignored:
            # the run loads as the plain run it claims to be.
            game.daily_modifier = None
            game.daily_date = None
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
        # Item-wave-2 buff counters are additive: older saves load
        # with no buffs. Modifiers/ward are derived after the hero
        # loads (see the end of this method).
        for field in (
            "haste_turns", "stone_skin_turns", "ward_turns", "feast_turns"
        ):
            try:
                setattr(
                    game, field, validate_counter(data.get(field, 0), field)
                )
            except ValueError as error:
                raise SaveError(str(error)) from error
        haste_parity = data.get("haste_parity", False)
        if not isinstance(haste_parity, bool):
            raise SaveError("Save field 'haste_parity' must be true or false.")
        game._haste_parity = haste_parity
        adrenaline_parity = data.get("adrenaline_parity", False)
        if not isinstance(adrenaline_parity, bool):
            raise SaveError(
                "Save field 'adrenaline_parity' must be true or false."
            )
        game._adrenaline_parity = adrenaline_parity
        blood_moon_parity = data.get("blood_moon_parity", False)
        if not isinstance(blood_moon_parity, bool):
            raise SaveError(
                "Save field 'blood_moon_parity' must be true or false."
            )
        game._blood_moon_parity = blood_moon_parity
        # Transient: a loaded game is never mid-bonus-phase.
        game._blood_moon_bonus_phase = False

        # Crafting count is additive: older saves load with none.
        # (Crafted items themselves ride the inventory/item fields.)
        crafts_made = data.get("crafts_made", 0)
        if (
            not isinstance(crafts_made, int)
            or isinstance(crafts_made, bool)
            or crafts_made < 0
        ):
            raise SaveError(
                "Save field 'crafts_made' must be a non-negative integer."
            )
        game.crafts_made = crafts_made

        # Wild magic is additive: older saves load with no surges.
        wild_surges = data.get("wild_magic_surges", 0)
        if (
            not isinstance(wild_surges, int)
            or isinstance(wild_surges, bool)
            or wild_surges < 0
        ):
            raise SaveError(
                "Save field 'wild_magic_surges' must be a "
                "non-negative integer."
            )
        wild_last = data.get("wild_magic_last")
        if wild_last is not None and surge_for_key(wild_last) is None:
            raise SaveError(
                f"Save field 'wild_magic_last' is unknown: "
                f"{wild_last!r}."
            )
        if (wild_surges == 0) != (wild_last is None):
            raise SaveError(
                "Save wild-magic count and last surge disagree."
            )
        game.wild_magic_surges = wild_surges
        game.wild_magic_last = wild_last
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

        # Gold is an additive field: older saves load with none.
        gold = data.get("gold", 0)
        if not isinstance(gold, int) or isinstance(gold, bool) or gold < 0:
            raise SaveError("Save field 'gold' must be a non-negative integer.")
        game.gold = gold

        # Click-to-move queue is transient UI, never saved.
        game.touch_path = []
        game.touch_destination = None
        game._touch_attack_target = None
        game._touch_seen_enemy_ids = set()
        game._touch_next_step_ms = 0
        level = data.get("level")
        if (
            not isinstance(level, int)
            or isinstance(level, bool)
            or level < 1
        ):
            raise SaveError("Save field 'level' must be a positive integer.")
        game.level = level
        difficulty = data.get("difficulty", DEFAULT_DIFFICULTY)
        if not isinstance(difficulty, str) or difficulty not in DIFFICULTIES:
            raise SaveError(
                "Save field 'difficulty' must be one of: "
                + ", ".join(DIFFICULTY_ORDER)
                + "."
            )
        game.difficulty = difficulty
        # Ascension is additive: older saves load as tier 0.
        ascension = data.get("ascension", 0)
        if (
            not isinstance(ascension, int)
            or isinstance(ascension, bool)
            or not 0 <= ascension <= MAX_ASCENSION
        ):
            raise SaveError(
                "Save field 'ascension' must be a tier from 0 to "
                f"{MAX_ASCENSION}."
            )
        game.ascension = ascension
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
        # Relic slot is additive: older saves load with none. Stat
        # deltas are already folded into the saved hero, so they are
        # never reapplied here; an unknown key is a corrupt save.
        relic_key = data.get("relic_key", "")
        if not isinstance(relic_key, str) or (
            relic_key and relic_key not in RELIC_KEYS
        ):
            raise SaveError(
                f"Save field 'relic_key' is unknown: {relic_key!r}."
            )
        game.relic_key = relic_key
        game._pending_relic = None
        game._relic_declined = None
        # Starting perk is additive: older saves load with none.
        meta_perk = data.get("meta_perk")
        if meta_perk is not None and (
            not isinstance(meta_perk, str) or meta_perk not in PERKS
        ):
            raise SaveError(
                f"Save field 'meta_perk' is unknown: {meta_perk!r}."
            )
        game._run_perk_key = meta_perk
        # Run mode/victory are additive: older saves load as an
        # unwon Expedition (the only goal those runs had).
        run_mode = data.get("run_mode", DEFAULT_RUN_MODE)
        if not isinstance(run_mode, str) or run_mode not in RUN_MODES:
            raise SaveError(
                "Save field 'run_mode' must be one of: "
                + ", ".join(RUN_MODE_ORDER)
                + "."
            )
        game.run_mode = run_mode
        # Ironman is additive: older saves load as the
        # non-ironman runs they were played as.
        ironman = data.get("ironman", False)
        if not isinstance(ironman, bool):
            raise SaveError("Save field 'ironman' must be true or false.")
        game.ironman = ironman
        for flag in (
            "victory_achieved", "victory_pending",
            "run_finished", "run_recorded",
        ):
            if not isinstance(data.get(flag, False), bool):
                raise SaveError(f"Save field '{flag}' must be true or false.")
        game.victory_achieved = data.get("victory_achieved", False)
        game.victory_pending = data.get("victory_pending", False)
        game.run_finished = data.get("run_finished", False)
        game._run_recorded = data.get("run_recorded", False)

        # Hotseat co-op is additive: older/solo saves load solo.
        coop = data.get("coop", False)
        if not isinstance(coop, bool):
            raise SaveError("Save field 'coop' must be true or false.")
        game.coop = coop
        game.hero_classes = [hero_class, hero_class]
        game.active_player = 0
        game.heroes = []
        game.inventories = []
        game._fallen_announced = [False, False]
        game._low_hp_warned_by = [False, False]
        if coop:
            classes = data.get("hero_classes")
            if (
                not isinstance(classes, list)
                or len(classes) != 2
                or any(
                    not isinstance(key, str) or key not in HERO_CLASSES
                    for key in classes
                )
            ):
                raise SaveError(
                    "Save field 'hero_classes' must list two hero classes."
                )
            game.hero_classes = list(classes)
            active = data.get("active_player", 0)
            if (
                not isinstance(active, int)
                or isinstance(active, bool)
                or active not in (0, 1)
            ):
                raise SaveError(
                    "Save field 'active_player' must be 0 or 1."
                )
            game.active_player = active
            fallen = data.get("fallen_announced", [False, False])
            if (
                not isinstance(fallen, list)
                or len(fallen) != 2
                or any(not isinstance(flag, bool) for flag in fallen)
            ):
                raise SaveError(
                    "Save field 'fallen_announced' must list two flags."
                )
            game._fallen_announced = list(fallen)
        # First strike / class quest are additive: older saves
        # load ready with no quest progress (they predate Shadow).
        first_strike_ready = data.get("first_strike_ready", True)
        if not isinstance(first_strike_ready, bool):
            raise SaveError(
                "Save field 'first_strike_ready' must be true or false."
            )
        game.first_strike_ready = first_strike_ready
        quest_progress = data.get("class_quest_progress", 0)
        if (
            not isinstance(quest_progress, int)
            or isinstance(quest_progress, bool)
            or quest_progress < 0
        ):
            raise SaveError(
                "Save field 'class_quest_progress' must be a "
                "non-negative integer."
            )
        game.class_quest_progress = quest_progress
        # Floor event is additive: older saves load with no event;
        # an unknown key is a corrupt save, not a silent no-event.
        floor_event_key = data.get("floor_event")
        game.floor_event = event_for_key(floor_event_key)
        if floor_event_key is not None and game.floor_event is None:
            raise SaveError(
                f"Save field 'floor_event' is unknown: "
                f"{floor_event_key!r}."
            )
        # Floor curse is additive the same way: older saves load
        # curse-free; an unknown key is a corrupt save. The
        # curse's magnitudes re-derive from the current tuning,
        # and _refresh_buff_modifiers (below) re-derives frailty
        # from the restored key, so the penalty matches the floor.
        floor_curse_key = data.get("floor_curse")
        game.floor_curse = curse_for_key(
            floor_curse_key, load_cursed_floor_settings()
        )
        if floor_curse_key is not None and game.floor_curse is None:
            raise SaveError(
                f"Save field 'floor_curse' is unknown: "
                f"{floor_curse_key!r}."
            )
        # Floor layout is additive: older saves are classic floors;
        # an unknown layout is a corrupt save, not a silent classic.
        floor_layout = data.get("floor_layout", LAYOUT_CLASSIC)
        if floor_layout not in LAYOUTS:
            raise SaveError(
                f"Save field 'floor_layout' is unknown: "
                f"{floor_layout!r}."
            )
        game.floor_layout = floor_layout
        # Seasonal event is additive: older saves load with no
        # festival (the front end may adopt today's on load);
        # an unknown key is a corrupt save. The on/off preference
        # is front-end state, reattached by handle_key.
        seasonal_key = data.get("seasonal_event")
        game._seasonal_event = seasonal_event_for_key(seasonal_key)
        if seasonal_key is not None and game._seasonal_event is None:
            raise SaveError(
                f"Save field 'seasonal_event' is unknown: "
                f"{seasonal_key!r}."
            )
        game.seasonal_events = False
        game.seasonal_event_choice = (
            seasonal_key if seasonal_key is not None else "auto"
        )
        game.seasonal_date = None
        game.seasonal_offering = None
        game.seasonal_offering_claimed = False
        game.keybindings = dict(DEFAULT_KEYBINDINGS)
        game.gamepad_bindings = dict(DEFAULT_PAD_BINDINGS)
        game.choosing_difficulty = False
        game.entering_seed = False
        game.seed_entry = ""
        game.overlay = None
        game.shop_selling = False
        game.inspected = None
        game.seed_message = None
        # Records/history are front-end state; handle_key reattaches
        # the files after a load, like keybindings and sounds.
        game.records_path = None
        game.records = {}
        game.class_records = {}
        game.ascension_records = {}
        game.mode_records = {}
        game.ironman_records = {}
        game.victories = {}

        game.daily_records = {}
        game.history_path = None
        game.history = []
        # Achievements are lifetime state in the records file, not
        # run state; handle_key reattaches them after a load.
        game.achievements = AchievementState()
        game.achievements_wave2 = Wave2State()
        # Profile is front-end state like records; handle_key
        # reattaches it after a load. The run's own perk above
        # is saved, so its hero/pack already carry the bonus.
        game.profile_path = None
        game.profile = ProfileStats()
        game._profile_tracked = False
        game._meta_unlock_note = ""
        game.leaderboard_path = None
        game.leaderboard = []
        game.player_name = ""
        game.leaderboard_filter = "all"
        game.entering_name = False
        game.name_entry = ""
        game._pending_leaderboard = None
        game.leaderboard_rank = None
        game.arena_records_path = None
        game.arena_best = None
        # A loaded run has no recorded inputs before the load, so
        # it cannot produce a faithful replay; recording stays off
        # for it (handle_key still carries the directory so the
        # next fresh run records again).
        game.replay_dir = None
        game.replay_recorder = None
        game.replay_path = None
        game.replay_note = ""

        # Codex is lifetime meta state, not run state; handle_key
        # reattaches the front end's copy after a load.
        game.codex_path = None
        game.codex = Codex()
        game.codex_page = CODEX_PAGES[0]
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
        game.chromatic_flash = True
        game.brightness = DEFAULT_BRIGHTNESS
        # Lore/language are preferences, never saved; the
        # front end reattaches the player's choices on load.
        game.lore = True
        game.lang = "en"
        game.animation_speed = DEFAULT_ANIMATION_SPEED
        game.text_spacing = False
        game.keybinding_warnings = ()
        game.animation_clock = AnimationSpeedClock()
        game.log_export_path = None
        game.screenshots_dir = None
        game.run_stats = RunStats()
        game._stats_started_at = time.monotonic()
        # Speedrun preference/PBs are front-end state reattached
        # on load; timer/splits/eligibility parse below.
        game.speedrun_enabled = False
        game.speedrun_path = None
        game.speedrun_pbs = {}
        game._time_source = time.monotonic
        game.speedrun_timer = SpeedrunTimer()
        game.speedrun_eligible = False
        # Companion on/off is a front-end preference; handle_key
        # reattaches the current choice after a load. The kind is
        # run state: parsed from the save below.
        game.companion_enabled = True
        game.companion_kind = "sprite"
        game.companion = CompanionState()
        # Hints are a front-end preference too; handle_key
        # reattaches the current state after a load.
        game.hints_enabled = True
        game.hints_seen = set()
        game._hint_at_run_start = False
        game._hint_displayed = None
        game.save_slot = DEFAULT_SAVE_SLOT
        game.save_path = default_save_path()
        game._save_slot_infos = None
        game.profile_bundle_path = None
        game.keybindings_path = None
        # Music and UI scale are front-end preferences too;
        # handle_key reattaches the current choices after a load,
        # but a bare from_save_data game must still carry the
        # defaults (the restart path reads them).
        game.music_enabled = True
        game.music_volume = 35
        game.dynamic_music = True
        game.ui_scale = 100
        game._sync_import_armed = False
        game._sync_status = ""

        # Dev tools are launch state, never saved; handle_key
        # reattaches the flag after a load, like the palette.
        game.dev_tools = False
        game.visual_effects = VisualEffects()
        game.boss_bar = BossBarTracker()
        game.pickup_fly = PickupFlyTracker()
        game.boss_intro = BossIntroTracker()
        # Level banner is transient presentation state, never saved;
        # a loaded run starts with none showing.
        game.level_banner = None
        game.level_banner_started_ms = None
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
        # Additive: a mid-channel save restores its progress, but
        # only while the channel is still possible — an unspent
        # font under the hero. Anything else (older save, spent or
        # missing font, hero elsewhere) loads with no channel, so
        # a hand-edited save cannot bank progress it never held.
        game.font_channel = data.get("font_channel", 0)
        if (
            not isinstance(game.font_channel, int)
            or isinstance(game.font_channel, bool)
            or game.font_channel < 0
        ):
            raise SaveError(
                "Save field 'font_channel' must be a non-negative integer."
            )
        game.enemies_defeated = data.get("enemies_defeated", 0)
        if (
            not isinstance(game.enemies_defeated, int)
            or isinstance(game.enemies_defeated, bool)
            or game.enemies_defeated < 0
        ):
            raise SaveError(
                "Save field 'enemies_defeated' must be a non-negative integer."
            )
        grid_data = data.get("grid")
        if not isinstance(grid_data, list):
            raise SaveError(
                "Save field 'grid' must be a non-empty list of rows."
            )
        game.grid = grid_from_rows(grid_data)
        rooms_data = data.get("rooms")
        if not isinstance(rooms_data, list):
            raise SaveError("Save field 'rooms' must be a non-empty list.")
        game.rooms = rooms_from_data(rooms_data, game.grid)
        stairs = data.get("stairs")
        if not (
            isinstance(stairs, list)
            and len(stairs) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) for v in stairs)
        ):
            raise SaveError("Save field 'stairs' must be an [x, y] pair.")
        game.stairs = (stairs[0], stairs[1])
        require_floor(game.grid, game.stairs, "stairs")
        player_data = data.get("player")
        if not isinstance(player_data, dict):
            raise SaveError("Save field 'player' must be an object.")
        game.player = fighter_from_dict(player_data, "player")
        require_floor(game.grid, game.player.position, "player.position")
        if game.coop:
            heroes_data = data.get("heroes")
            if not isinstance(heroes_data, list) or len(heroes_data) != 2:
                raise SaveError(
                    "Save field 'heroes' must list both co-op heroes."
                )
            game.heroes = [
                fighter_from_dict(entry, f"heroes[{index}]")
                for index, entry in enumerate(heroes_data)
            ]
            for index, hero in enumerate(game.heroes):
                require_floor(
                    game.grid, hero.position, f"heroes[{index}].position"
                )
            # Heroes may share a tile by design (passing in a
            # corridor never soft-locks), so no overlap check here.
            alive = [hero.is_alive for hero in game.heroes]
            if any(alive) and not alive[game.active_player]:
                raise SaveError(
                    "Save field 'active_player' names a fallen hero "
                    "while their partner stands."
                )
            game.player = game.heroes[game.active_player]
            game.hero_class = game.hero_classes[game.active_player]
        enemies_data = data.get("enemies")
        if not isinstance(enemies_data, list) or len(enemies_data) > 65536:
            raise SaveError("Save field 'enemies' must be a list of reasonable size.")
        game.enemies = [
            fighter_from_dict(entry, f"enemies[{index}]")
            for index, entry in enumerate(enemies_data)
        ]
        # Behavior is additive in saves: a pre-behavior save (entry
        # without the field at all) gets the template's behavior
        # backfilled by key; a recorded "" is a real state and stays.
        templates = load_enemy_templates()
        for enemy, entry in zip(game.enemies, enemies_data):
            if not enemy.behavior and isinstance(entry, dict) \
                    and "behavior" not in entry:
                enemy.behavior = normalize_behavior(
                    templates.get(enemy.key, {}).get("behavior")
                )
        occupied = {
            hero.position
            for hero in (game.heroes if game.coop else [game.player])
            if hero.is_alive
        }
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
        if game.arena_active:
            if game.level != game.arena_wave:
                raise SaveError(
                    "Save arena level disagrees with the arena wave."
                )
            if game.arena_awaiting_choice and any(
                enemy.is_alive for enemy in game.enemies
            ):
                raise SaveError(
                    "Save arena choice is pending with foes alive."
                )
        items_data = data.get("items")
        if not isinstance(items_data, list) or len(items_data) > 65536:
            raise SaveError("Save field 'items' must be a list of reasonable size.")
        game.items = [
            item_from_dict(entry, f"items[{index}]")
            for index, entry in enumerate(items_data)
        ]
        for index, item in enumerate(game.items):
            require_floor(game.grid, item.position, f"items[{index}].position")
            if item.kind == "relic" and item.key not in RELIC_KEYS:
                raise SaveError(
                    f"Save field 'items[{index}]' is an unknown relic: "
                    f"{item.key!r}."
                )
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
        # Secrets are an additive field: older saves load with
        # none. The grid must agree (shut door is wall, open door
        # and chamber are floor), and the chamber claims no tile
        # another system owns — placement guarantees all of it.
        secrets_data = data.get("secrets", [])
        if not isinstance(secrets_data, list) or len(secrets_data) > 64:
            raise SaveError(
                "Save field 'secrets' must be a list of reasonable size."
            )
        game.secrets = [
            secret_from_dict(entry, f"secrets[{index}]")
            for index, entry in enumerate(secrets_data)
        ]
        secret_tiles: set[tuple[int, int]] = set()
        for index, secret in enumerate(game.secrets):
            require_in_bounds(
                game.grid, secret.door, f"secrets[{index}].door"
            )
            require_floor(
                game.grid, secret.entry, f"secrets[{index}].entry"
            )
            for tile in secret.tiles:
                require_floor(game.grid, tile, f"secrets[{index}].tiles")
            expected = FLOOR if secret.opened else WALL
            if game.grid[secret.door[1]][secret.door[0]] != expected:
                raise SaveError(
                    f"Save field 'secrets[{index}]' disagrees with the grid."
                )
            block = {secret.door, *secret.tiles}
            if (
                block & secret_tiles
                or block & trap_positions
                or block & door_tiles
                or block & shrine_positions
                or game.stairs in block
            ):
                raise SaveError("Save has a secret room on impossible tiles.")
            secret_tiles |= block
            if not secret.chest_opened and (
                game.player.position == secret.chest
                or any(
                    enemy.is_alive and enemy.position == secret.chest
                    for enemy in game.enemies
                )
                or any(item.position == secret.chest for item in game.items)
            ):
                raise SaveError(
                    "Save has something on an unopened secret chest."
                )

        # Sealed vault is additive: older saves load with none.
        # Placement guarantees the chamber is a dead end off a
        # non-spawn room, so overlap with the stairs, a trap, a
        # door/alcove, a shrine, or a secret room means a corrupt
        # save, as does a door tile that disagrees with the grid.
        sealed_vault_data = data.get("sealed_vault")
        game.sealed_vault = (
            sealed_vault_from_dict(sealed_vault_data, "sealed_vault")
            if sealed_vault_data is not None
            else None
        )
        if game.sealed_vault is not None:
            vault = game.sealed_vault
            require_in_bounds(game.grid, vault.door, "sealed_vault.door")
            require_floor(game.grid, vault.entry, "sealed_vault.entry")
            for tile in vault.tiles:
                require_floor(game.grid, tile, "sealed_vault.tiles")
            expected = FLOOR if vault.opened else WALL
            if game.grid[vault.door[1]][vault.door[0]] != expected:
                raise SaveError(
                    "Save field 'sealed_vault' disagrees with the grid."
                )
            block = {vault.door, *vault.tiles}
            if (
                block & secret_tiles
                or block & trap_positions
                or block & door_tiles
                or block & shrine_positions
                or game.stairs in block
            ):
                raise SaveError("Save has a sealed vault on impossible tiles.")
            if not vault.chest_opened and (
                game.player.position == vault.chest
                or any(
                    enemy.is_alive and enemy.position == vault.chest
                    for enemy in game.enemies
                )
                or any(item.position == vault.chest for item in game.items)
            ):
                raise SaveError(
                    "Save has something on an unopened vault chest."
                )

        # Forge is additive: older saves load with none. It may
        # share its tile with the hero/enemy/item, never with the
        # stairs, a trap, a door/alcove, a shrine, a pillar, or
        # decor — placement guarantees those exclusions.
        game.forge = forge_from_dict(data.get("forge"))
        if game.forge is not None:
            require_floor(game.grid, game.forge.position, "forge.position")
            if (
                game.forge.position == game.stairs
                or game.forge.position in trap_positions
                or game.forge.position in door_tiles
                or game.forge.position in shrine_positions
            ):
                raise SaveError("Save has a forge on an impossible tile.")

        # Aether Font is additive: older saves load with none.
        # Placement guarantees the tile is a plain room floor tile
        # nothing else claimed, so overlap with the stairs, a trap,
        # a door/alcove, a shrine, a secret room, or the sealed
        # vault means a corrupt save. (Sharing with the hero, an
        # enemy, or an item is reachable in play.)
        game.aether_font = aether_font_from_dict(
            data.get("aether_font"), "aether_font"
        )
        if game.aether_font is not None:
            font = game.aether_font
            require_floor(game.grid, font.position, "aether_font.position")
            vault_tiles = (
                set(game.sealed_vault.tiles)
                if game.sealed_vault is not None
                else set()
            )
            if (
                font.position == game.stairs
                or font.position in trap_positions
                or font.position in door_tiles
                or font.position in shrine_positions
                or font.position in secret_tiles
                or font.position in vault_tiles
                or (
                    game.sealed_vault is not None
                    and font.position == game.sealed_vault.door
                )
            ):
                raise SaveError("Save has an Aether Font on an impossible tile.")
        # A saved channel only survives while it is still
        # possible: an unspent font under the hero, progress below
        # the completing count (completion resolves the moment it
        # is reached, so a live save never holds a full count).
        if (
            game.aether_font is None
            or game.aether_font.spent
            or game.player.position != game.aether_font.position
            or game.font_channel >= game.aether_font.channel_turns
        ):
            game.font_channel = 0
            game._font_channel_hp = None
        else:
            game._font_channel_hp = game.player.hp
            game._font_channel_hero = game.active_player


        # Merchant is an additive field: older saves load with none.
        # Placement guarantees the tile is never the stairs, a trap,
        # a door/alcove, or a shrine, so overlap means a corrupt
        # save. (Sharing with the hero/enemy/item is reachable if
        # they moved/dropped onto the tile after placement.)
        merchant_data = data.get("merchant")
        game.merchant = (
            merchant_from_dict(merchant_data, "merchant")
            if merchant_data is not None
            else None
        )
        if game.merchant is not None:
            require_floor(game.grid, game.merchant.position, "merchant.position")
            if (
                game.merchant.position == game.stairs
                or game.merchant.position in trap_positions
                or game.merchant.position in door_tiles
                or game.merchant.position in shrine_positions
            ):
                raise SaveError("Save has a merchant on an impossible tile.")


        # Campfires are additive: older saves load with none. At
        # most one per floor, never on stairs/trap/door/shrine
        # tiles (placement guarantees it; overlap = corrupt save).
        # Hero/enemy/item sharing the tile is reachable in play.
        campfires_data = data.get("campfires", [])
        if not isinstance(campfires_data, list) or len(campfires_data) > 1:
            raise SaveError(
                "Save field 'campfires' must be a list of at most one."
            )
        game.campfires = [
            campfire_from_dict(entry, f"campfires[{index}]")
            for index, entry in enumerate(campfires_data)
        ]
        game._resting_safe = False
        for index, fire in enumerate(game.campfires):
            require_floor(
                game.grid, fire.position, f"campfires[{index}].position"
            )
            if (
                fire.position == game.stairs
                or fire.position in trap_positions
                or fire.position in door_tiles
                or fire.position in shrine_positions
            ):
                raise SaveError("Save has a campfire on an impossible tile.")


        # God shrine + patron are additive: older saves load with
        # neither. Baked patron deltas already ride in the saved
        # hero and are never reapplied; an unknown patron, a shrine
        # offering the carried patron, or an impossible tile is
        # corrupt.
        patron_key = data.get("patron")
        if patron_key is not None and patron_for_key(patron_key) is None:
            raise SaveError(
                f"Save field 'patron' is unknown: {patron_key!r}."
            )
        game.patron_key = patron_key
        game.god_shrine = god_shrine_from_dict(
            data.get("god_shrine"), "god_shrine"
        )
        if game.god_shrine is not None:
            require_floor(
                game.grid, game.god_shrine.position, "god_shrine.position"
            )
            if (
                game.god_shrine.position == game.stairs
                or game.god_shrine.position in trap_positions
                or game.god_shrine.position in door_tiles
                or game.god_shrine.position in shrine_positions
            ):
                raise SaveError("Save has a god shrine on an impossible tile.")
            if (
                not game.god_shrine.spent
                and patron_key in game.god_shrine.offered
            ):
                raise SaveError(
                    "Save god shrine offers the patron already carried."
                )


        # Wandering NPCs/quests are additive: older saves load
        # with none. A wanderer never shares a tile with the hero,
        # a living enemy, the stairs, a trap, a door/alcove, a
        # shrine, or another wanderer — placement and wandering
        # guarantee those exclusions, so overlap is corrupt.
        npcs_data = data.get("npcs", [])
        if not isinstance(npcs_data, list) or len(npcs_data) > 16:
            raise SaveError("Save field 'npcs' must be a list of reasonable size.")
        game.npcs = [
            npc_from_dict(entry, f"npcs[{index}]")
            for index, entry in enumerate(npcs_data)
        ]
        npc_positions = set()
        for index, npc in enumerate(game.npcs):
            require_floor(game.grid, npc.position, f"npcs[{index}].position")
            if (
                npc.position in occupied
                or npc.position == game.stairs
                or npc.position in trap_positions
                or npc.position in door_tiles
                or npc.position in shrine_positions
                or npc.position in npc_positions
            ):
                raise SaveError("Save has a wanderer on an impossible tile.")
            npc_positions.add(npc.position)
        game.npc_offer = quest_from_dict(data.get("npc_offer"), "npc_offer")
        game.npc_quest = quest_from_dict(data.get("npc_quest"), "npc_quest")
        npc_announced = data.get("npc_announced", False)
        if not isinstance(npc_announced, bool):
            raise SaveError("Save field 'npc_announced' must be true or false.")
        game._npc_announced = npc_announced
        game.dialogue_npc = None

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
        if game.coop:
            inventories_data = data.get("inventories")
            if (
                not isinstance(inventories_data, list)
                or len(inventories_data) != 2
                or any(
                    not isinstance(entry, dict)
                    or len(entry) > 1024
                    or not all(
                        isinstance(key, str)
                        and isinstance(count, int)
                        and not isinstance(count, bool)
                        and count >= 0
                        for key, count in entry.items()
                    )
                    for entry in inventories_data
                )
            ):
                raise SaveError(
                    "Save field 'inventories' must list both packs."
                )
            game.inventories = [dict(entry) for entry in inventories_data]
            game.inventory = game.inventories[game.active_player]
        else:
            game.heroes = [game.player, game._starting_hero(1)]
            game.inventories = [game.inventory, {}]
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
                and isinstance(entry[2], str)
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
        # Biome mechanics are additive: older saves load with none.
        # Placement never overlaps stairs/traps/shrines/doors, so
        # overlap in a save is corruption, not a legal floor.
        features_data = data.get("biome_features", [])
        if not isinstance(features_data, list) or len(features_data) > 65536:
            raise SaveError(
                "Save field 'biome_features' must be a list of "
                "reasonable size."
            )
        game.biome_features = []
        feature_positions = set()
        for index, entry in enumerate(features_data):
            if not (
                isinstance(entry, list)
                and len(entry) == 5
                and all(
                    isinstance(v, int) and not isinstance(v, bool)
                    for v in entry[:2]
                )
                and entry[2] in FEATURE_KINDS
                and isinstance(entry[3], int)
                and not isinstance(entry[3], bool)
                and 0 <= entry[3] <= MOSS_CHARGES
                and isinstance(entry[4], int)
                and not isinstance(entry[4], bool)
                and 0 <= entry[4] <= 16
            ):
                raise SaveError(
                    f"Save field 'biome_features[{index}]' must be "
                    "[x, y, kind, charges, pair]."
                )
            position = (entry[0], entry[1])
            require_floor(
                game.grid, position, f"biome_features[{index}]"
            )
            if (
                position in feature_positions
                or position == game.stairs
                or position in trap_positions
                or position in shrine_positions
                or position in door_tiles
            ):
                raise SaveError(
                    "Save has a biome feature on an impossible tile."
                )
            feature_positions.add(position)
            game.biome_features.append(
                BiomeFeature(
                    position, entry[2], charges=entry[3], pair=entry[4]
                )
            )
        game.biome_features.sort(key=lambda f: f.position)
        vent_timer = data.get("vent_timer", VENT_CYCLE_TURNS - 1)
        if (
            not isinstance(vent_timer, int)
            or isinstance(vent_timer, bool)
            or not 0 <= vent_timer < VENT_CYCLE_TURNS
        ):
            raise SaveError(
                "Save field 'vent_timer' must be a small integer."
            )
        game.vent_timer = vent_timer

        if secret_tiles & (
            game.pillars | game.vault_tiles | set(game.decor)
        ):
            raise SaveError("Save has a secret room on impossible tiles.")


        if game.forge is not None and (
            game.forge.position in game.pillars
            or game.forge.position in game.decor
            or game.forge.position in game.vault_tiles
        ):
            raise SaveError("Save has a forge on an impossible tile.")


        for fire in game.campfires:
            if (
                fire.position in game.decor
                or fire.position in game.pillars
                or fire.position in game.vault_tiles
            ):
                raise SaveError("Save has a campfire on an impossible tile.")

        # Seasonal offering is additive: older saves load with
        # none. Placement guarantees it never shares a tile with
        # the stairs, a trap, a door/alcove, a shrine, decor, a
        # pillar, or the vault, so overlap means a corrupt save.
        # (Hero/enemies/items may legitimately stand/drop there.)
        offering = data.get("seasonal_offering")
        claimed = data.get("seasonal_offering_claimed", False)
        if not isinstance(claimed, bool):
            raise SaveError(
                "Save field 'seasonal_offering_claimed' must be "
                "true or false."
            )
        if offering is not None:
            if not (
                isinstance(offering, list)
                and len(offering) == 2
                and all(
                    isinstance(v, int) and not isinstance(v, bool)
                    for v in offering
                )
            ):
                raise SaveError(
                    "Save field 'seasonal_offering' must be an "
                    "[x, y] pair or null."
                )
            if game._seasonal_event is None:
                raise SaveError(
                    "Save has a seasonal offering with no "
                    "seasonal event."
                )
            position = (offering[0], offering[1])
            require_floor(game.grid, position, "seasonal_offering")
            if (
                position == game.stairs
                or position in trap_positions
                or position in door_tiles
                or position in shrine_positions
                or position in game.decor
                or position in game.pillars
                or position in game.vault_tiles
            ):
                raise SaveError(
                    "Save has a seasonal offering on an "
                    "impossible tile."
                )
            game.seasonal_offering = position
        elif claimed:
            raise SaveError(
                "Save has a claimed seasonal offering with no "
                "offering tile."
            )
        game.seasonal_offering_claimed = claimed
        # Companion is additive: older saves load with a fresh
        # sprite beside the hero. A present-but-corrupt companion
        # (wrong shape, wall/out-of-bounds tile) is a corrupt save.
        # The kind is additive too: missing means the sprite (the
        # only companion older saves could have); an unknown kind
        # is corrupt, like any other bad enum in the save.
        companion_kind = data.get("companion_kind", "sprite")
        if companion_kind not in COMPANION_KINDS:
            raise SaveError(
                "Save field 'companion_kind' must be one of "
                f"{', '.join(COMPANION_KINDS)}."
            )
        game.companion_kind = companion_kind
        if "companion" in data:
            try:
                game.companion = companion_from_dict(data.get("companion"))
            except ValueError as error:
                raise SaveError(f"Save field 'companion': {error}.") from None
            require_floor(
                game.grid, game.companion.position, "companion.position"
            )
            if game.companion.hint_position is not None:
                require_in_bounds(
                    game.grid,
                    game.companion.hint_position,
                    "companion.hint_position",
                )
        else:
            game.companion = CompanionState(
                position=beside_hero(game.grid, game.player.position)
            )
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
        # Additive: a mapped chart from a Scroll of Mapping,
        # validated exactly like explored; older saves omit the
        # field and load with nothing charted.
        mapped_data = data.get("mapped_tiles", [])
        if not isinstance(mapped_data, list) or len(mapped_data) > 65536:
            raise SaveError("Save field 'mapped_tiles' must be a list of reasonable size.")
        game.mapped_tiles = set()
        for index, entry in enumerate(mapped_data):
            if not (
                isinstance(entry, list)
                and len(entry) == 2
                and all(
                    isinstance(v, int) and not isinstance(v, bool) and v >= 0
                    for v in entry
                )
            ):
                raise SaveError(f"Save field 'mapped_tiles[{index}]' must be an [x, y] pair.")
            position = (entry[0], entry[1])
            require_in_bounds(game.grid, position, f"mapped_tiles[{index}]")
            game.mapped_tiles.add(position)
        log = data.get("log", [])
        if not isinstance(log, list) or len(log) > 1000 or not all(
            isinstance(message, str) for message in log
        ):
            raise SaveError("Save field 'log' must be a list of messages.")
        game.log = list(log) or ["You descend into Aetherfall."]
        for flag in (
            "floor_cleared_announced",
            "death_announced",
            "summary_showing",
            "boss_reward_claimed",
        ):
            if not isinstance(data.get(flag, False), bool):
                raise SaveError(f"Save field '{flag}' must be true or false.")
        game._floor_cleared_announced = data.get("floor_cleared_announced", False)
        # Speedrun is additive: older saves load with a zeroed,
        # PB-ineligible timer that starts from the load.
        speedrun_data = data.get("speedrun")
        try:
            game.speedrun_timer = timer_from_data(speedrun_data)
        except ValueError as error:
            raise SaveError(str(error)) from error
        eligible = (
            speedrun_data.get("eligible", False)
            if isinstance(speedrun_data, dict) else False
        )
        if not isinstance(eligible, bool):
            raise SaveError(
                "Save field 'speedrun.eligible' must be true or false."
            )
        game.speedrun_eligible = eligible
        game._death_announced = data.get("death_announced", False)
        game._summary_showing = data.get("summary_showing", False)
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
        # Cursed chest is additive, same shape and validation.
        # It only ever exists on a cursed floor, so a chest with
        # no curse key is a corrupt save, not a free chest.
        game.cursed_chest = cls._chest_from_save(
            data.get("cursed_chest"), game, field="cursed_chest"
        )
        if game.cursed_chest is not None and game.floor_curse is None:
            raise SaveError(
                "Save has a cursed chest on a floor with no curse."
            )
        # Additive: older saves load as "no potion drunk yet" on
        # their floor, matching how smoke/daily were added.
        potions_used = data.get("potions_used_this_floor", False)
        if not isinstance(potions_used, bool):
            raise SaveError(
                "Save field 'potions_used_this_floor' must be true or false."
            )
        game._potions_used_this_floor = potions_used
        # Talents are additive: older saves load with none owned and
        # no choice pending. Baked-in talent stats already ride in
        # the saved fighter/inventory and are never reapplied here.
        try:
            game.talents, game.pending_talents = validate_talent_state(
                data.get("talents"), data.get("pending_talents")
            )
        except (TypeError, ValueError) as error:
            raise SaveError(str(error)) from error
        if not game.player.is_alive:
            # A dead hero claims no talent; never trap the death
            # screen behind a choice overlay.
            game.pending_talents = []
        if game.pending_talents:
            game.overlay = "talents"
        # Run stats are additive: older saves load zeroed.
        parsed_stats = stats_from_data(data.get("run_stats"))
        if parsed_stats is None:
            raise SaveError("Save field 'run_stats' is malformed.")
        game.run_stats = parsed_stats
        if not game.player.is_alive:
            game._stats_started_at = None
        game._reset_stats_baseline()

        try:
            game.quest = floor_quest_from_dict(data.get("quest"))
        except (ValueError, TypeError) as error:
            raise SaveError(str(error)) from None

        # Main quest is additive: a pre-quest save infers its
        # stage silently from depth (bosses seal every fifth
        # floor, so depth proves the seals above it fell); no
        # rewards or log lines are replayed. A present field is
        # validated strictly like the rest of the save.
        if "main_quest" in data:
            try:
                quest_state = validate_quest_state(data["main_quest"])
            except (TypeError, ValueError) as error:
                raise SaveError(str(error)) from error
            game.quest_enabled = quest_state["enabled"]
            game.quest_stage = quest_state["stage"]
            game.quest_boss_kills = quest_state["boss_kills"]
            game.quest_finale_choice = quest_state["finale_choice"]
            game.quest_abandoned = quest_state["abandoned"]
        else:
            game.quest_enabled = True
            game.quest_stage, game.quest_boss_kills = (
                legacy_quest_state(game.level)
            )
            game.quest_finale_choice = None
            game.quest_abandoned = False
        # Targeting is transient UI state, never part of a save.
        game.targeting_mode = False
        game.selected_target = None
        game._pre_ticked_turn = False
        # Low-HP warning latch is transient too; without it a hero
        # loaded at <=25% HP crashed _check_low_hp on the next turn.
        game._low_hp_warned = False
        game.sounds = None
        if game.arena_active and game.arena_awaiting_choice:
            game.overlay = "arena"
        game._low_hp_warned = False
        game.visible = set()
        game._update_fov()  # also folds visible tiles into explored
        # A trap beside a hero would already have been spotted in
        # play; reveal silently so loading never rewrites the log.
        reveal_adjacent_traps(game.traps, game.player.position, game.visible)
        game._refresh_buff_modifiers()
        game._speedrun_sync_pause()
        for hero in game.heroes[: game.player_count]:
            if hero.is_alive:
                reveal_adjacent_traps(
                    game.traps, hero.position, game.visible
                )
        return game

    @staticmethod
    def _chest_from_save(
        raw: object, game: Game, field: str = "boss_chest"
    ) -> dict | None:
        """Validate an additive chest save field (boss/cursed).

        ``None`` (or a missing field, handled by the caller) means
        no chest on this floor. Anything malformed — bad position,
        unknown gear/consumable keys, negative arrows — is a
        SaveError, matching the rest of the loader's strictness.
        ``field`` names the save field in error messages; the
        boss chest and a cursed floor's extra chest share the
        dict shape and this validation.
        """
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise SaveError(f"Save field '{field}' must be an object or null.")
        position = raw.get("position")
        if not (
            isinstance(position, list)
            and len(position) == 2
            and all(
                isinstance(v, int) and not isinstance(v, bool) for v in position
            )
        ):
            raise SaveError(f"Save field '{field}.position' must be an [x, y] pair.")
        tile = (position[0], position[1])
        require_in_bounds(game.grid, tile, f"{field}.position")
        if game.grid[tile[1]][tile[0]] != FLOOR:
            raise SaveError(f"Save field '{field}.position' is not on a floor tile.")
        templates = load_item_templates()
        gear_key = raw.get("gear_key")
        if gear_key not in templates:
            raise SaveError(f"Save field '{field}.gear_key' is unknown: {gear_key!r}.")
        consumables = raw.get("consumables")
        if not isinstance(consumables, list) or not all(
            key in templates for key in consumables
        ):
            raise SaveError(f"Save field '{field}.consumables' must be known item keys.")
        arrows = raw.get("arrows", 0)
        if not isinstance(arrows, int) or isinstance(arrows, bool) or arrows < 0:
            raise SaveError(f"Save field '{field}.arrows' must be a non-negative integer.")
        opened = raw.get("opened", False)
        if not isinstance(opened, bool):
            raise SaveError(f"Save field '{field}.opened' must be true or false.")
        return {
            "position": tile,
            "gear_key": gear_key,
            "consumables": list(consumables),
            "arrows": arrows,
            "opened": opened,
        }

    def save_to_file(self, path: Path | None = None) -> Path:
        """Write the save atomically, rotating backups first.

        Without ``path`` the active save slot's file is written
        (slot 1 is the historical savegame.json); an explicit
        path is written exactly as given, as before slots
        existed. The previous save becomes ``.bak1`` (older
        backups shift to ``.bak2``/``.bak3``; a corrupt previous
        file is quarantined to ``.corrupt`` instead of evicting
        good backups). Rotation is best-effort: if it fails,
        the save itself still proceeds and the reason is kept
        on ``last_save_backup_error``.
        """
        target = path if path is not None else self.save_slot_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(self.to_save_data(), indent=2) + "\n"
        self.last_save_backup_error = None
        try:
            rotate_save_backups(
                target, new_content=content.encode("utf-8")
            )
        except OSError as error:
            self.last_save_backup_error = (
                f"Could not rotate save backups: "
                f"{error.strerror or error}."
            )
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(target)
        self._save_slot_infos = None
        return target

    @staticmethod
    def _delete_save_chain(target: Path) -> None:
        """Best-effort delete of a save file and its whole chain.

        The chain is the file itself, its rotated backups
        (``.bak1``-``.bak3``), and the ``.corrupt`` quarantine:
        an ironman save must leave nothing behind that could
        resurrect the run, including through the recovery
        prompt's backup candidates. Failures are ignored — a
        file that cannot be deleted must never crash the game.
        """
        for path in (target, *backup_paths(target), corrupt_path(target)):
            try:
                path.unlink()
            except OSError:
                pass

    def _consume_ironman_save(self) -> None:
        """Delete this run's save chain (ironman stakes).

        Called when an ironman run ends (death or finishing at
        the win screen): the run is over and recorded, and no
        save of it may survive to be loaded again. Non-ironman
        runs keep the classic behavior — their saves are theirs
        to reload as often as they like.
        """
        if not self.ironman:
            return
        self._delete_save_chain(self.save_slot_file())
        self._save_slot_infos = None

    @classmethod
    def save_recovery_prompt(cls, path: Path | None = None):
        """Recovery prompt data for a save path and its backups.

        Candidates are validated with the full loader, so an offered
        backup really loads.  Read-only; nothing is loaded implicitly.
        """
        target = path if path is not None else default_save_path()
        return build_save_recovery_prompt(
            target, validator=cls.from_save_data
        )

    @classmethod
    def load_from_file(
        cls, path: Path | None = None, *, slot: int | None = None
    ) -> Game:
        """Load a save file; without ``path``, the given slot's file.

        ``slot`` (1-3) selects among the default base path's slot
        files; slot 1 is the historical savegame.json, so old
        saves load unchanged. The loaded game remembers its slot
        and base path, so its next save returns to the same slot.
        """
        if path is not None:
            target = path
            base_path, file_slot = slot_from_path(path)
        else:
            base_path = default_save_path()
            file_slot = normalize_save_slot(
                DEFAULT_SAVE_SLOT if slot is None else slot
            )
            target = save_slot_path(base_path, file_slot)
        try:
            # Real saves are ~15 KB; refuse absurd files before reading
            # them into memory. Loading never writes, so a failed load
            # leaves the existing save byte-for-byte intact. (A
            # *successful* ironman load is the one exception: it
            # consumes the save — see the end of this method.)
            if target.stat().st_size > 4 * 1024 * 1024:
                raise SaveError("Save file is too large to be an Aetherfall save.")
            text = target.read_text(encoding="utf-8")
        except FileNotFoundError:
            error = SaveError(
                "No saved game found. Save first with your save key."
            )
            cls._attach_recovery_prompt(error, target)
            raise error from None
        except UnicodeDecodeError:
            error = SaveError("Save file is not valid UTF-8 text.")
            cls._attach_recovery_prompt(error, target)
            raise error from None
        except OSError as os_error:
            error = SaveError(
                f"Could not read save file: "
                f"{os_error.strerror or os_error}."
            )
            cls._attach_recovery_prompt(error, target)
            raise error from None
        try:
            data = json.loads(text)
        except json.JSONDecodeError as json_error:
            error = SaveError(
                f"Save file is not valid JSON: {json_error.msg}."
            )
            cls._attach_recovery_prompt(error, target)
            raise error from None
        except RecursionError:
            error = SaveError(
                "Save file is nested too deeply to be a save."
            )
            cls._attach_recovery_prompt(error, target)
            raise error from None
        try:
            game = cls.from_save_data(data)
        except SaveError as error:
            cls._attach_recovery_prompt(error, target)
            raise
        game.save_path = base_path
        game.save_slot = file_slot
        game._save_slot_infos = None
        if game.ironman:
            # Ironman stakes: a successful load consumes the
            # save. The file and its rotated backups are deleted,
            # so the run now exists only in memory (plus whatever
            # save the player writes next, which a later load
            # will consume the same way). Only a successful load
            # reaches this line, so a corrupt ironman save is
            # never destroyed by merely trying to read it.
            cls._delete_save_chain(target)
        return game

    @classmethod
    def _attach_recovery_prompt(cls, error: SaveError, target: Path) -> None:
        """Attach backup/recovery prompt data to a load failure.

        Best-effort: prompt building must never mask the real error.
        """
        try:
            prompt = build_save_recovery_prompt(
                target,
                error=str(error),
                validator=cls.from_save_data,
            )
        except (OSError, SaveError, TypeError, ValueError, RecursionError):
            return
        error.recovery_prompt = prompt
        error.recovery_candidates = prompt.candidates

    def _play(self, name: str) -> None:
        # The mute preference gates playback here as well as in the
        # SoundBank, so a bank attached after toggling (load/restart)
        # can never leak sound while muted.
        if self.sounds is not None and not self.muted:
            self.sounds.play(name)

    def _play_enemy_voice(self, enemy: Fighter) -> None:
        """The acting enemy's distinct voice, if the hero can see it.

        Visibility-gated like the damage-direction chevron: a voice
        must never reveal an unseen enemy. Unknown (modded) enemy
        keys have no voice and stay silent. Mute gates via _play;
        the bank rate-limits repeats within one enemy phase.
        """
        cue = enemy_voice_cue(enemy.key)
        if cue is not None and enemy.position in self.visible:
            self._play(cue)

    def _play_footstep(self) -> None:
        """One biome-timbre step for a successful hero move."""
        self._play(footstep_cue(self.biome.key))

    def _check_low_hp(self) -> None:
        """Subtle warning cue once per dip into low HP (<=25%).

        Matches the HP bar's low band. Healing back above the band
        re-arms it; staying low never repeats it, and death stays
        silent. Checked after the enemy phase and after descending
        (poison tick + descend heal), which covers every damage and
        healing path that spends a turn. Mute gates it via _play.
        """
        for index, hero in enumerate(self.heroes[: self.player_count]):
            if not hero.is_alive:
                continue
            if hp_bar_fraction(hero.hp, hero.max_hp) > 0.25:
                self._low_hp_warned_by[index] = False
            elif not self._low_hp_warned_by[index]:
                self._low_hp_warned_by[index] = True
                self._play("low_hp")
        self._low_hp_warned = any(self._low_hp_warned_by)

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
        self.floor_curse = None
        self.cursed_chest = None
        self.floor_layout = LAYOUT_CLASSIC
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
        self.secrets = []
        self.sealed_vault = None
        self.aether_font = None
        self.font_channel = 0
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
        self.forge = None

        self.campfires = []


        self.god_shrine = None

        self.pillars = set()
        self.decor = {}
        self.vault_tiles = set()
        # No festival dressing/offering in the lesson room; the
        # real floor 1 after it gets both as usual.
        self.seasonal_offering = None
        self.seasonal_offering_claimed = False
        self.explored = set()
        self.mapped_tiles = set()
        self.first_strike_ready = True
        self._floor_cleared_announced = False
        self._boss_reward_claimed = False
        self.boss_chest = None
        # A channel never carries across floors.
        self.font_channel = 0
        self._font_channel_hp = None
        self._font_channel_turn = False
        self._counted_kills = set()
        self.inspected = None
        self.visual_effects.reset()
        self.boss_bar.reset()
        self.pickup_fly.reset()
        self.boss_intro.reset()
        self.cancel_targeting(log=False)
        self.cancel_touch_path()
        self._update_fov()
        # The whole room is the lesson: mark it explored so the
        # minimap/stairs read immediately, FOV still governs sight.
        self.explored.update(
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
        )

    def _relic_exclusions(self) -> set[str]:
        """Relic keys a new drop must not duplicate."""
        excluded = {
            item.key for item in self.items if item.kind == "relic"
        }
        if self.relic_key:
            excluded.add(self.relic_key)
        return excluded

    def _arena_enemy(
        self,
        templates: dict,
        key: str,
        position: tuple[int, int],
        *,
        is_boss: bool = False,
    ) -> Fighter:
        """One arena foe, scaled by wave (see core/arena.py)."""
        template = templates[key]
        settings = difficulty_settings(self.difficulty)
        if is_boss:
            boss_number = self.arena_wave // 5
            hp = template["hp"] + settings.boss_hp_bonus(boss_number)
            attack_bonus = settings.boss_attack_bonus(boss_number)
        else:
            scaling = wave_scaling_level(self.arena_wave)
            hp = template["hp"] + settings.enemy_hp_bonus(scaling)
            attack_bonus = settings.enemy_attack_bonus(scaling)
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
                None
                if ranged_attack is None
                else ranged_attack + attack_bonus
            ),
            inflicts_status=status_template(
                template.get("status_on_hit")
            ),
            is_boss=is_boss,
        )

    def _spawn_arena_wave(self) -> list[Fighter]:
        """Deterministic wave composition from the arena seed.

        Own RNG stream (seed + wave), so the same seed/difficulty
        replays the same waves; class never affects composition.
        Enemies enter at shuffled edge gates, at least a few tiles
        from the hero, and always hunt (aggro is bypassed in the
        arena) so a wave can never stall in a far corner.
        """
        templates = load_enemy_templates()
        rng = random.Random(
            self.seed * 1_000_003 + self.arena_wave * 7919 + 19
        )
        max_tier = wave_max_tier(self.arena_wave)
        pool = [
            key
            for key in sorted(templates)
            if templates[key].get("tier", 1) <= max_tier
            and not templates[key].get("boss", False)
        ]
        if not pool:  # a data file with only bosses still fields a wave
            pool = sorted(templates)
        count = wave_enemy_count(self.arena_wave)
        keys = [rng.choice(pool) for _ in range(count)]
        # From wave 2, guarantee a ranged threat when the pool has
        # one, so telegraph play matters in every later wave.
        ranged_pool = [
            key for key in pool if templates[key].get("ranged_range")
        ]
        if (
            self.arena_wave >= 2
            and ranged_pool
            and not any(templates[key].get("ranged_range") for key in keys)
        ):
            keys[-1] = rng.choice(ranged_pool)
        gates = list(ARENA_SPAWN_POINTS)
        rng.shuffle(gates)
        hero = self.player.position
        gates.sort(
            key=lambda point: (
                abs(point[0] - hero[0]) + abs(point[1] - hero[1]) < 5
            )
        )
        occupied = {hero, self.stairs, *ARENA_PILLARS}
        positions: list[tuple[int, int]] = []
        for gate in gates:
            if gate not in occupied:
                occupied.add(gate)
                positions.append(gate)
            if len(positions) >= count + 1:
                break
        enemies = [
            self._arena_enemy(templates, key, position)
            for key, position in zip(keys, positions, strict=False)
        ]
        # Elites from wave 3, same settings/affixes as the dungeon,
        # rolled on the wave stream after composition.
        elite_settings = load_elite_settings()
        affixes = load_affix_settings()
        for enemy in enemies:
            if should_spawn_elite(
                rng,
                level=self.arena_wave,
                settings=elite_settings,
                is_boss=False,
            ):
                apply_elite(
                    enemy, elite_settings, roll_affix(rng, affixes)
                )
        if wave_is_boss(self.arena_wave):
            boss_keys = sorted(
                (
                    key
                    for key in templates
                    if templates[key].get("boss", False)
                ),
                key=lambda key: (
                    templates[key].get("boss_cycle", 0),
                    key,
                ),
            )
            if boss_keys and len(positions) > len(enemies):
                boss_number = self.arena_wave // 5
                boss_key = boss_keys[(boss_number - 1) % len(boss_keys)]
                enemies.append(
                    self._arena_enemy(
                        templates,
                        boss_key,
                        positions[len(enemies)],
                        is_boss=True,
                    )
                )
        return enemies

    def _generate_arena_level(self) -> None:
        """The arena room and its current wave.

        The room is identical every wave (biome dressing shifts
        with the wave); the hero keeps their tile between waves
        and unclaimed elite drops stay where they fell.
        """
        self.floor_event = None
        self.floor_curse = None
        self.cursed_chest = None
        self.grid = [[WALL] * GRID_WIDTH for _ in range(GRID_HEIGHT)]
        room = Room(
            x=ARENA_ROOM_X,
            y=ARENA_ROOM_Y,
            width=ARENA_ROOM_WIDTH,
            height=ARENA_ROOM_HEIGHT,
        )
        for y in range(room.y, room.y + room.height):
            for x in range(room.x, room.x + room.width):
                self.grid[y][x] = FLOOR
        self.rooms = [room]
        self.pillars = set(ARENA_PILLARS)
        for x, y in self.pillars:
            self.grid[y][x] = WALL
        if not is_walkable(
            self.grid, self.player.position[0], self.player.position[1]
        ) or self.player.position == (0, 0):
            self.player.position = ARENA_HERO_START
        if self.arena_wave == 1 and self.turn_count == 0:
            self.player.position = ARENA_HERO_START
            self.items = []
        self.stairs = ARENA_GATE_TILE
        self.doors = []
        self.sealed_vault = None
        self.aether_font = None
        self.font_channel = 0
        self.enemies = self._spawn_arena_wave()
        self.traps = []
        self.shrines = []
        claimed = {self.player.position, self.stairs, *self.pillars}
        claimed.update(enemy.position for enemy in self.enemies)
        claimed.update(item.position for item in self.items)
        self.decor = place_decor(
            self.grid,
            self.rooms,
            seed=self.seed + self.arena_wave * 131 + 23,
            biome_key=self.biome.key,
            occupied=claimed,
        )
        self.vault_tiles = set()
        self.explored = set()
        self.mapped_tiles = set()
        self._floor_cleared_announced = False
        self._boss_reward_claimed = False
        self._counted_kills = set()
        self.inspected = None
        self.visual_effects.reset()
        self.boss_bar.reset()
        self.cancel_targeting(log=False)
        self.dash_mode = False
        self._dash_i_frames = False
        self._update_fov()
        # The arena is known ground: the whole room is explored
        # (minimap/readability), FOV still governs sight.
        self.explored.update(
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if self.grid[y][x] == FLOOR
        )

    def _generate_level(self) -> None:
        if self.tutorial_active:
            self._generate_tutorial_level()
            return
        if self.arena_active:
            self._generate_arena_level()
            return
        # Generation only ever sees P1 (spawn room centre), so a
        # seed's layout/spawns are identical solo or co-op whoever
        # descended; the active context is restored at the end.
        self.player = self.heroes[0]
        # Depth event roll first (own RNG stream, level seed + 12)
        # so spawn hooks below can read it; no event on level 1 or
        # boss floors, and event-free floors generate as before.
        self.floor_event = roll_floor_event(self._level_seed(), self.level)
        # Curse roll alongside it (own RNG stream, level seed
        # + 31): from level 4, some non-boss floors carry one
        # curse — a named penalty for richer hoards. The roll
        # consumes no generation stream, so layouts and spawns
        # are unchanged; its chest is placed truly last, below.
        # Frailty folds into the hero's derived defense modifier
        # here, so it holds from the floor's first frame and
        # clears the moment a descend re-rolls a curse-free floor.
        self.floor_curse = roll_floor_curse(
            self._level_seed(),
            self.level,
            load_cursed_floor_settings(),
        )
        self.cursed_chest = None
        if event_yields_to_curse(
            self.floor_event, cursed=self.floor_curse is not None
        ):
            # Blood Moon vs curse precedence: the curse wins.
            # The moon's faster cadence must never compound with
            # a second floor-wide modifier, so a floor that rolled
            # both keeps only the curse — no announcement, no HUD
            # tag, no cadence, no richer drops. The moon's knobs
            # are generation-inert (no elite/removal/bonus-item
            # hooks), so standing it down here shifts no spawns.
            self.floor_event = None
        # The moon's cadence alternation starts fresh on every
        # floor: a normal phase first, the bonus phase second.
        self._blood_moon_parity = False
        self._refresh_buff_modifiers()
        self._boss_music_latched = False
        # Layout roll on its own stream (level seed + 21): level 1
        # is always classic, boss floors favor the ring arena, and
        # other floors mix classic/cavern/ring/maze. Zones keep the
        # spawn/stairs contract, so every system below is unchanged.
        self.floor_layout = layout_for_level(self._level_seed(), self.level)
        self.grid, self.rooms = generate_dungeon(
            width=GRID_WIDTH,
            height=GRID_HEIGHT,
            seed=self._level_seed(),
            layout=self.floor_layout,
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
        # its own RNG stream (healing level seed + 6, ward + 7,
        # forge + 36) on a tile nothing else claimed, so none ever
        # changes a seed's layout or spawns, and the later kinds
        # never move the earlier ones.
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
            # difficulty-tuned healing-potion economy. From level 3
            # the vault loot may instead be a relic (own RNG stream,
            # level seed + 21); from level 5 it may instead be
            # enchanted gear (own stream, level seed + 16). At most
            # one special replaces the consumable — exactly one
            # vault item either way; the tile never moves.
            relic = roll_relic(
                self.seed,
                self.level,
                "vault",
                position=vault.loot,
                exclude=self._relic_exclusions(),
                relics=load_relics(),
            )
            if relic is not None:
                self.items.append(relic_item(relic, vault.loot))
                claimed.add(vault.loot)
            else:
                settings = load_enchant_drop_settings()
                gear = None
                if self.level >= settings.vault_min_level:
                    rng = random.Random(self._level_seed() + 16)
                    if rng.random() < settings.vault_chance:
                        gear = self._roll_enchanted_gear(rng, vault.loot)
                if gear is not None:
                    self.items.append(gear)
                    claimed.add(vault.loot)
                else:
                    loot_key = "stun_bomb" if self.level >= 4 else "arrows"
                    templates = load_item_templates()
                    if loot_key in templates:
                        self.items.append(
                            item_from_template(
                                loot_key, templates[loot_key], vault.loot
                            )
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
        # Biome mechanics last of all (own stream, level seed
        # + 17), outside the spawn/stairs rooms on unclaimed
        # tiles, so layout/spawns/loot never move and a boss
        # arena is never rearranged (core/biome_mechanics.py).
        self.biome_features = place_biome_features(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 17,
            biome_key=self.biome.key,
            occupied=claimed | set(self.decor),
        )
        self.vent_timer = VENT_CYCLE_TURNS - 1

        # Secret room last of all, on its own stream (level seed
        # + 16), claiming no tile any earlier system used — a
        # seed's layout and spawns are unchanged, only unclaimed
        # wall mass gains a hidden room.
        claimed.update(self.decor)
        secret = place_secret_room(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 16,
            level=self.level,
            occupied=claimed,
        )
        self.secrets = [secret] if secret is not None else []

        # Sealed vault after secrets, own RNG stream (level seed
        # + 28), on wall mass nothing else claimed and claimed
        # against everything placed after it — a dead-end chamber
        # off a non-spawn room, so a seed's layout/spawns never
        # move and the stairs are never inside it. The elite
        # guardian is appended after the normal spawns (template
        # stream + 29), so the elite/affix streams stay aligned
        # to the spawns they were tuned on. See
        # core/sealed_vault.py.
        if secret is not None:
            claimed.add(secret.door)
            claimed.update(secret.tiles)
        sealed = place_sealed_vault(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 28,
            level=self.level,
            occupied=claimed,
            settings=load_sealed_vault_settings(),
            boss_floor=self.level % 5 == 0,
        )
        self.sealed_vault = sealed
        if sealed is not None:
            claimed.add(sealed.door)
            claimed.update(sealed.tiles)
            guardian = self._spawn_vault_guardian(sealed)
            # Normal spawns carry uids 1..N (see _spawn_enemies);
            # the guardian takes the next one, like a summon.
            guardian.uid = len(self.enemies) + 1
            self.enemies.append(guardian)

        # Forge room truly last, own RNG stream (level seed + 26),
        # on a tile nothing else claimed (decor included), so a
        # seed's layout/spawns/decor never move for it.
        claimed.update(self.decor)
        self.forge = place_forge(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 26,
            level=self.level,
            occupied=claimed,
            boss_floor=self.level % 5 == 0,
        )


        # Merchant (level 2+, some floors): placed after shrines
        # with its own RNG stream (level seed + 11) on a tile
        # nothing else claimed, so it never changes a seed's
        # layout or spawns. See core/merchant.py.
        self.merchant = self._spawn_merchant()


        # Campfire last of all (own stream, level seed + 24), on a
        # tile nothing else claimed — decor included — so it never
        # moves a seed's layout, spawns, shrines, pillars, vault,
        # or decor. Rare: 25% of floors from level 2.
        campfire = place_campfire(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 24,
            level=self.level,
            occupied=claimed | set(self.decor),
            boss_floor=self.level % 5 == 0,
        )
        self.campfires = [campfire] if campfire is not None else []
        self._resting_safe = False


        # God shrine (level 2+, rare) truly last: own RNG stream
        # (level seed + 25) on a tile nothing else claimed --
        # pillars/vault/decor included -- so it never moves a
        # seed's layout, spawns, or dressing.
        self.god_shrine = self._spawn_god_shrine()


        # Wandering NPC last of all, own RNG stream (level seed
        # + 18), on a tile nothing else claimed, so a seed's
        # layout/spawns/loot never move. The offered errand is
        # rolled with the wanderer; an active quest from an
        # earlier floor is untouched (turn in to any wanderer).
        npc_occupied = claimed | set(self.decor)
        wanderer = roll_wanderer(
            seed=self._level_seed() + 18,
            level=self.level,
            candidates=npc_candidates(
                self.grid, self.rooms, npc_occupied
            ),
        )
        if wanderer is not None:
            npc, self.npc_offer = wanderer
            self.npcs = [npc]
        else:
            self.npcs = []
            self.npc_offer = None
        self._npc_announced = False
        self.dialogue_npc = None

        # Aether Font truly last of all (own stream, level seed
        # + 30), on a tile nothing else claimed — layout, spawns,
        # shrines, vault, forge, fires, altars, merchant, and the
        # wanderer all placed first — so it never moves a seed's
        # layout or spawns, never blocks a door or the stairs, and
        # is pure opt-in: channel it for a run-long boon or walk
        # past and lose nothing. See core/aether_font.py.
        font_occupied = claimed | set(self.decor)
        font_occupied.update(f.position for f in self.biome_features)
        if self.forge is not None:
            font_occupied.add(self.forge.position)
        font_occupied.update(fire.position for fire in self.campfires)
        if self.god_shrine is not None:
            font_occupied.add(self.god_shrine.position)
        if self.merchant is not None:
            font_occupied.add(self.merchant.position)
        font_occupied.update(npc.position for npc in self.npcs)
        self.aether_font = place_aether_font(
            self.grid,
            self.rooms,
            load_aether_font_settings(),
            seed=self._level_seed() + FONT_STREAM_OFFSET,
            level=self.level,
            occupied=font_occupied,
            boss_floor=self.level % 5 == 0,
        )

        # Cursed floor's extra chest (own stream, level seed
        # + 32), placed after even the font on a tile nothing
        # else claimed, so it never moves a seed's layout or
        # spawns either. Contents follow the boss chest's rules
        # and are rolled once, here, and saved with the chest.
        if self.floor_curse is not None:
            chest_occupied = set(font_occupied)
            if self.aether_font is not None:
                chest_occupied.add(self.aether_font.position)
            chest_position = place_curse_chest(
                self.grid,
                self.rooms,
                seed=self._level_seed() + CURSE_CHEST_STREAM_OFFSET,
                occupied=chest_occupied,
            )
            if chest_position is not None:
                loot = roll_curse_chest_loot(
                    seed=self._level_seed() + CURSE_CHEST_STREAM_OFFSET,
                    level=self.level,
                )
                self.cursed_chest = {
                    "position": chest_position,
                    "gear_key": loot["gear_key"],
                    "consumables": list(loot["consumables"]),
                    "arrows": loot["arrows"],
                    "opened": False,
                }

        if self.coop:
            self._place_partner()
        self._sync_active_hero()
        # Seasonal offering truly last (own stream, level seed
        # + 19), on a tile nothing else claimed, so festival or
        # not, a seed's layout/spawns/loot never move. Placed
        # even while toggled off (hidden/inert) so F8 restores
        # this floor's offering exactly; no event, no offering.
        self._place_seasonal_offering()
        # The companion arrives beside the hero on every floor and
        # forgets the old floor's hint; its cooldown carries over.
        self.companion.position = beside_hero(
            self.grid, self.player.position
        )
        self.companion.hint_level = 0
        self.companion.hint_position = None
        self.explored = set()
        self.mapped_tiles = set()
        # Optional objective last, own RNG stream (level seed + 12),
        # only among kinds this floor can satisfy (elite/vault/
        # merchant gated on presence), so spawns never move.
        merchant = getattr(self, "merchant", None)
        self.quest = choose_quest(
            seed=self._level_seed() + 12,
            level=self.level,
            enemy_count=len(self.enemies),
            has_elite=any(e.is_elite for e in self.enemies),
            has_vault=bool(self.vault_tiles),
            has_merchant=merchant is not None,
            hero_hp=self.player.hp,
        )
        if self.quest is not None and self.quest.kind == "bounty":
            self._mark_bounty_target()
        self.first_strike_ready = True
        self._floor_cleared_announced = False
        self._boss_reward_claimed = False
        self.boss_chest = None
        self._potions_used_this_floor = False
        self._counted_kills = set()
        self.inspected = None
        # A new floor never ghosts/flashes the previous one.
        self.visual_effects.reset()
        self.boss_bar.reset()
        self.pickup_fly.reset()
        self.boss_intro.reset()
        self.cancel_targeting(log=False)
        self.dash_mode = False
        self._dash_i_frames = False
        self.cancel_touch_path()
        self._update_fov()
        self._spot_traps()
        # New floor: fresh baselines so spawns/heals never count.
        if hasattr(self, "run_stats"):
            self._reset_stats_baseline()

    def skip_floor_transition(self) -> None:
        """End the descent transition now (any keypress skips it).

        Presentation only: the new floor is already generated, so
        skipping just drops the animation and its snapshot.
        """
        if self.floor_transition is not None:
            self.floor_transition.skip()
        self.floor_transition = None
        self._floor_snapshot = None

    def _announce_npc_if_seen(self) -> None:
        """Log the wanderer once per floor, when first seen."""
        if self._npc_announced or not self.player.is_alive:
            return
        for npc in self.npcs:
            if npc.position in self.visible:
                self._npc_announced = True
                kind_word = (
                    "ghost" if npc.kind == "ghost" else "pack-peddler"
                )
                self.log.append(
                    f"{npc.name} the {kind_word} ({npc.glyph}) is "
                    "nearby — bump into them to talk."
                )
                return

    def _place_partner(self) -> None:
        """Spawn the non-active hero beside P1 on a fresh floor.

        Runs after all generation (which only ever sees P1), so a
        seed's layout/spawns/loot are identical solo or co-op; P2
        takes the first free floor tile near the entrance that
        nothing else claimed. A fallen partner is placed too (the
        descend revive brings them back; see descend).
        """
        occupied = {self.heroes[0].position, self.stairs}
        occupied.update(enemy.position for enemy in self.enemies)
        occupied.update(item.position for item in self.items)
        occupied.update(trap.position for trap in self.traps)
        occupied.update(shrine.position for shrine in self.shrines)
        for door in self.doors:
            occupied.add(door.position)
            occupied.add(door.alcove)
        start = self.heroes[0].position
        candidates = sorted(
            (
                (x, y)
                for y, row in enumerate(self.grid)
                for x in range(len(row))
                if is_walkable(self.grid, x, y)
            ),
            key=lambda pos: (
                max(abs(pos[0] - start[0]), abs(pos[1] - start[1])),
                abs(pos[0] - start[0]) + abs(pos[1] - start[1]),
                pos,
            ),
        )
        for position in candidates:
            if position not in occupied:
                self.heroes[1].position = position
                return
        self.heroes[1].position = start

    def descend(self) -> None:
        """Go down the stairs to the next, harder level."""
        if (
            not self.player.is_alive
            or self.victory_pending
            or self.run_finished
        ):
            return
        if self._resolve_stunned_turn():
            return
        if self.arena_active:
            self.log.append(
                "The arena gate is sealed. Clear the wave!"
            )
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
        victory_depth = self.mode_settings.victory_depth
        if (
            victory_depth is not None
            and self.level == victory_depth
            and not self.victory_achieved
        ):
            # The victory floor is cleared: its boss has fallen (a
            # living boss seals these stairs, checked above), so
            # taking the stairs down wins the run. The offer pauses
            # here, before the descent's turn is spent: finishing
            # ends the run at the victory depth, and continuing
            # endless banks the win and lets a fresh descend take
            # the stairs for real. Offered once per run — a run
            # already past the victory depth never sees it.
            self.victory_achieved = True
            self.victory_pending = True
            self.visual_effects.queue_burst(
                "descend", self.player.position
            )
            self.log.append(
                f"Victory! The depth {victory_depth} boss has "
                f"fallen and the stairs are yours — the "
                f"{self.run_mode_label} is won ({self.score} pts). "
                "Enter continues endless; R finishes the run."
            )
            self._play("shrine")
            return
        # Descending takes a turn, so poison ticks before the hero leaves
        # this floor. Enemies on the new floor do not get a free turn.
        # In co-op the round only completes after both heroes acted
        # (turn_count counts rounds); see _complete_hero_action.
        if self._pre_ticked_turn:
            self._pre_ticked_turn = False
        else:
            if not self.coop:
                self.turn_count += 1
            self._tick_hero_statuses()
        if not self.player.is_alive:
            self._announce_death()
            if self.coop and not self.party_defeated:
                self._complete_hero_action()
            return
        # Floor outcome for achievements, captured before the new
        # floor replaces the enemy list.
        floor_cleared = bool(self.enemies) and all(
            not enemy.is_alive for enemy in self.enemies
        )
        dry_floor = not self._potions_used_this_floor
        self._sync_run_stats()
        self.run_stats.elapsed_seconds = self.stats_elapsed()
        if self.floor_curse is not None:
            # Leaving a cursed floor alive: it counts as survived
            # for the run summary (the new floor re-rolls its own
            # curse in _generate_level below).
            self.run_stats.cursed_floors_survived += 1
        self._stats_started_at = time.monotonic()

        # Floor quest judged at the stairs (after the poison
        # tick): untouched completes here, reward in hand before
        # the next floor; any other active quest is simply
        # missed — optional, no penalty.
        self._update_quest(descending=True)

        self.cancel_targeting(log=False)
        self.level += 1
        relic = self.relic
        healed = min(
            max(
                0,
                difficulty_settings(self.difficulty).descend_heal
                + self.class_settings.descend_heal_bonus
                + (3 if self.has_talent("second_wind") else 0)
                + (relic.descend_heal_delta if relic is not None else 0)
                + (self.patron.descend_heal_delta if self.patron else 0),
            ),
            self.player.max_hp - self.player.hp,
        )
        healed = max(0, healed)
        self.player.hp += healed
        if relic is not None and relic.descend_arrows > 0:
            self.inventory["arrows"] = (
                self.inventory.get("arrows", 0) + relic.descend_arrows
            )
            self.log.append(
                f"The {relic.name} provides "
                f"{relic.descend_arrows} arrows."
            )
        descender = self.active_player
        self._generate_level()
        self.mark_hint_seen(HINT_STAIRS)
        self._speedrun_on_descend()
        revived = None
        if self.coop:
            # The partner comes along: living partners heal by
            # their own class bonus, a fallen partner revives at
            # 25% HP with statuses cleared — nobody spectates.
            for index, hero in enumerate(self.heroes):
                if index == descender:
                    continue
                if hero.is_alive:
                    bonus = hero_class_settings(
                        self.hero_classes[index]
                    ).descend_heal_bonus
                    hero.hp += min(
                        difficulty_settings(self.difficulty).descend_heal
                        + bonus,
                        hero.max_hp - hero.hp,
                    )
                else:
                    hero.hp = revive_hp(hero.max_hp)
                    hero.statuses.clear()
                    hero.stun_immunity = 0
                    self._fallen_announced[index] = False
                    revived = index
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
                # A cursed floor's banner names the curse instead
                # of the biome tagline: the penalty is the news of
                # this floor, and the log carries both.
                tagline=(
                    self.floor_curse.banner
                    if self.floor_curse is not None
                    else self.biome.tagline
                ),
                mode=mode,
            )
        if self.coop:
            message = (
                f"{player_label(descender)} descends to level "
                f"{self.level} — the {self.biome.name}, bringing "
                f"{player_label(1 - descender)} along. "
                f"{self.biome.tagline}"
            )
        else:
            message = (
                f"You descend to level {self.level} — the {self.biome.name}. "
                f"{self.biome.tagline}"
            )
        if healed:
            message += f" (+{healed} HP)"
        if self.has_talent("deep_quiver"):
            self.inventory["arrows"] = (
                self.inventory.get("arrows", 0) + 2
            )
            message += " Deep Quiver: +2 arrows."
        self.log.append(message)
        if revived is not None:
            self.log.append(
                f"{player_label(revived)} revives at "
                f"{self.heroes[revived].hp} HP!"
            )
        if self.lore:
            flavor = biome_lore(self.biome.key, self.level, self.lang)
            if flavor:
                self.log.append(flavor)
        if self.floor_event is not None:
            self.log.append(
                ui_text(
                    f"event.{self.floor_event.key}.name", self.lang
                )
                + ": "
                + ui_text(
                    f"event.{self.floor_event.key}.announcement",
                    self.lang,
                )
            )
        if self.floor_curse is not None:
            # The curse is announced the moment the floor is
            # entered, in plain words (core/cursed_floors.py):
            # the penalty and the richer hoards, by name.
            self.log.append(self.floor_curse.announcement)
        stats = self.achievements.stats
        stats.descents += 1
        if dry_floor:
            stats.no_potion_floors += 1
        if floor_cleared:
            stats.floors_cleared += 1
        self._check_achievements()
        if self.biome_features:
            self.log.append(
                FEATURE_RULES[self.biome_features[0].kind]
            )
        layout_note = LAYOUT_ANNOUNCEMENTS.get(self.floor_layout)
        if layout_note:
            self.log.append(layout_note)

        if self.quest is not None:
            if (
                self.quest.kind == "bounty"
                and self.quest.target_name
            ):
                # The bounty announcement is localized (the one
                # floor-quest line that is): it names the target's
                # kind and affix in the player's language.
                self.log.append(
                    self.t(
                        "quest.bounty.announce",
                        target=self.quest.target_name,
                        reward=self.quest.reward_label(
                            gold_available=hasattr(self, "gold")
                        ),
                    )
                )
            else:
                self.log.append(self.quest_text())

        if self.level == ENDGAME_DEPTH:
            final_note = (
                f" The final boss waits at depth {FINAL_BOSS_DEPTH}."
                if self.final_boss
                else ""
            )
            self.log.append(
                "Endgame: the biome cycle turns strange, and "
                "crown-marked champions prowl these floors."
                + final_note
            )

        if self.active_seasonal_event is not None:
            event = self.active_seasonal_event
            self.log.append(
                f"{event.name}: {event.decor_name} dress this "
                f"floor; its {event.offering_name} [{event.glyph}] "
                f"restores {OFFERING_HEAL} HP once."
            )
        warning = wild_warning(self.level)
        if warning:
            self.log.append(warning)
        boss = self.living_boss()
        if boss is not None:
            self.log.append(
                ui_text("boss.warning", self.lang, name=boss.name)
            )
            if self.lore:
                taunt = boss_taunt(boss.key, "arrival", self.lang)
                if taunt:
                    self.log.append(taunt)
            # Each boss roars in its own voice on arrival; the
            # generic pulse remains the fallback for unknown bosses.
            self._play(boss_roar_cue(boss.key) or "boss")

            self._play("boss")
        self._announce_npc_if_seen()

        self._play("descend")
        self._quest_check()
        self._check_low_hp()
        if self.coop:
            # Descending spent the descender's action; foes on the
            # new floor get no free turn either way.
            self._complete_hero_action(enemy_phase=False)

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

    def _spawn_vault_guardian(self, vault: SealedVault) -> Fighter:
        """The sealed vault's elite guardian (core/sealed_vault.py).

        The template is picked on its own stream (level seed + 29)
        from the deepest room's tier pool, preferring the tuned
        minimum tier, scaled like a normal spawn, then made elite
        directly: the guardian is elite by role, not by roll, so
        the elite/affix streams (+ 4/+ 15) stay aligned to the
        normal spawns. Its affix rolls on the guardian stream
        too, so like every spawned elite it always carries one.
        """
        templates = load_enemy_templates()
        vault_settings = load_sealed_vault_settings()
        max_tier = 1 + 2 + (self.level - 1)
        pool = [
            key
            for key in sorted(templates)
            if templates[key].get("tier", 1) <= max_tier
            and not templates[key].get("boss", False)
        ]
        preferred = [
            key
            for key in pool
            if templates[key].get("tier", 1)
            >= vault_settings.guardian_min_tier
        ]
        rng = random.Random(self._level_seed() + GUARDIAN_STREAM_OFFSET)
        key = rng.choice(preferred or pool)
        affix = roll_affix(rng, load_affix_settings())
        template = templates[key]
        hp_bonus = self.settings.enemy_hp_bonus(self.level)
        attack_bonus = self.settings.enemy_attack_bonus(self.level)
        hp = template["hp"] + hp_bonus
        ranged_attack = template.get("ranged_attack")
        guardian = apply_behavior(
            Fighter(
                name=template["name"],
                hp=hp,
                max_hp=hp,
                attack=template["attack"] + attack_bonus,
                defense=template["defense"],
                speed=template["speed"],
                position=vault.guardian,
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
                behavior=normalize_behavior(template.get("behavior")),
            ),
            template,
        )
        apply_elite(guardian, load_elite_settings(), affix)
        return guardian

    def _spawn_enemies(self) -> list[Fighter]:
        templates = load_enemy_templates()
        rng = random.Random(self._level_seed() + 1)
        enemies: list[Fighter] = []
        occupied = {self.player.position, self.stairs}
        # Enemies live in the later rooms, away from the player's start.
        # Rooms further from the entrance (and deeper dungeon levels) draw
        # from higher enemy tiers, so the danger ramps up as you explore.
        # Deeper levels also scale enemy stats and add extra spawns.
        settings = self.settings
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
            if self.daily_modifier is not None:
                count += self.daily_modifier.extra_enemies_per_room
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
                    apply_behavior(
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
                            behavior=normalize_behavior(
                                template.get("behavior")
                            ),
                        ),
                        template,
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
        elite_settings = elite_settings_for_modifier(
            elite_settings_for_event(
                load_elite_settings(), self.floor_event
            ),
            self.daily_modifier,
        )
        elite_bonus = ascension_modifiers(self.ascension).elite_chance_bonus
        if elite_bonus:
            elite_settings = replace(
                elite_settings,
                chance=min(0.5, elite_settings.chance + elite_bonus),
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
        # Champion rolls (core/endgame.py) use their own stream
        # (level seed + 20; elites +4, affixes +15), in spawn order
        # over the non-elite enemies, depth 16+ only, capped per
        # floor — layout/types/positions/elites never move.
        champion_rng = random.Random(self._level_seed() + 20)
        champions = 0
        for enemy in enemies:
            if should_spawn_champion(
                champion_rng,
                level=self.level,
                is_boss=enemy.is_boss,
                is_elite=enemy.is_elite,
                champions_so_far=champions,
            ):
                apply_champion(enemy)
                champions += 1
        if self.level % 5 == 0:
            boss = self._spawn_boss(templates, occupied)
            if boss is not None:
                enemies.append(boss)
        # Per-floor identity (summons name their caller by uid);
        # assigned after all spawns so it never consumes RNG.
        for index, enemy in enumerate(enemies):
            enemy.uid = index + 1
        return enemies

    def _spawn_boss(
        self,
        templates: dict,
        occupied: set[tuple[int, int]],
    ) -> Fighter | None:
        """Place the fifth-level boss near the stairs, deterministically.

        Bosses are excluded from the normal spawn pool and rotate
        by their data ``boss_cycle`` order: the first boss floor
        (level 5) gets cycle 0 (the Aether Warden), level 10 cycle 1
        (the Pyre Tyrant), level 15 cycle 2 (the Rime Revenant),
        level 25 cycle 3 (the Gloom Herald), and so on, so
        consecutive boss fights never repeat the same enemy (depth
        20/40/... is the final boss instead, unless opted out, and
        those floors do not consume a rotation slot). A boss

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
                and not templates[key].get("final_boss", False)
            ),
            key=lambda key: (templates[key].get("boss_cycle", 0), key),
        )
        if not boss_keys:
            return None
        # Endgame (core/endgame.py): at depth 20 (and every 20
        # after) the final boss holds the floor instead of the
        # cycle boss, unless opted out (--no-final-boss). A data
        # file without the final boss falls back to the cycle.
        final_holds = self.final_boss and FINAL_BOSS_KEY in templates
        if final_holds and is_final_boss_depth(self.level):
            key = FINAL_BOSS_KEY
            # The Sovereign keeps the plain depth-based scaling it
            # has always had; only the cycle count skips its floors.
            boss_number = self.level // 5
        else:
            # The rotation count skips final-boss floors: the
            # Sovereign interrupts the cycle without consuming a
            # slot. A plain level // 5 count would park the fourth
            # cycle boss on depths 20/40/... — always Sovereign
            # floors — and the Gloom Herald would never be met in
            # a default run.
            if final_holds:
                boss_number = sum(
                    1
                    for floor in range(5, self.level + 1, 5)
                    if not is_final_boss_depth(floor)
                )
            else:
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
        settings = self.settings
        hp = template["hp"] + settings.boss_hp_bonus(boss_number)
        boss_fraction = ascension_modifiers(
            self.ascension
        ).boss_hp_fraction
        if boss_fraction:
            hp += round(hp * boss_fraction)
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
            behavior=normalize_behavior(template.get("behavior")),
        )

    def boss_enemy(self) -> Fighter | None:
        """The boss on this floor, living or defeated, if any."""
        return next((enemy for enemy in self.enemies if enemy.is_boss), None)

    def living_boss(self) -> Fighter | None:
        boss = self.boss_enemy()
        return boss if boss is not None and boss.is_alive else None

    def boss_danger_tiles(self) -> list[tuple[int, int]]:
        """Hatched tiles of the boss's pending special, if any."""
        boss = self.living_boss()
        if boss is None:
            return []
        if boss.key == GLOOM_HERALD_KEY and boss.herald_marks:
            return list(boss.herald_marks)
        if not boss.boss_telegraph_kind:
            return []
        return danger_tiles(
            boss.boss_telegraph_kind,
            boss.position,
            boss.boss_telegraph_target,
        )

    def _clear_boss_telegraph(self, boss: Fighter) -> None:
        boss.boss_telegraph_kind = ""
        boss.boss_telegraph_target = (-1, -1)
        # Pending gloom marks are a telegraph too: whatever cancels
        # a wound-up special (stun, phase change, the boss falling)
        # clears them, so they can never erupt unannounced.
        boss.herald_marks = ()

    def _spawn_boss_adds(self, boss: Fighter, phase: int) -> list[str]:
        """Summon the phase's fixed add pair beside the boss.

        Deterministic placement (nearest free floor tiles to the
        boss, position tie-break; never the hero/stairs/occupied
        tiles) and ordinary enemy scaling. Adds are appended after
        the enemy-phase snapshot, so they never act on the phase
        they arrive. Skipped entirely on a crowded floor.
        """
        living = sum(1 for enemy in self.enemies if enemy.is_alive)
        if living >= MAX_LIVING_FOR_ADDS:
            return []
        templates = load_enemy_templates()
        settings = difficulty_settings(self.difficulty)
        hp_bonus = settings.enemy_hp_bonus(self.level)
        attack_bonus = settings.enemy_attack_bonus(self.level)
        occupied = {self.player.position, self.stairs}
        occupied.update(
            enemy.position for enemy in self.enemies if enemy.is_alive
        )
        candidates = sorted(
            (
                (x, y)
                for y, row in enumerate(self.grid)
                for x, tile in enumerate(row)
                if tile == FLOOR
            ),
            key=lambda position: (distance(position, boss.position), position),
        )
        names = []
        for key in add_keys(boss.key, phase):
            template = templates.get(key)
            if template is None or template.get("boss", False):
                continue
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
                continue
            occupied.add(position)
            hp = template["hp"] + hp_bonus
            ranged_attack = template.get("ranged_attack")
            self.enemies.append(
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
                    alerted_turns=10,
                )
            )
            names.append(template["name"])
        return names

    def _boss_mechanics_turn(self, boss: Fighter) -> bool:
        """Boss phases/specials/enrage for one enemy phase.

        Returns True when the boss's action is spent here (phase
        transition, wind-up, or special resolution); False lets the
        normal ranged/melee/pathfinding logic run. Engaged means
        visible or within aggro range; a pending special always
        resolves (stepping far away is a valid answer, it just
        misses). See core/boss_mechanics.py.
        """
        hero = self.player.position
        manhattan = abs(boss.position[0] - hero[0]) + abs(
            boss.position[1] - hero[1]
        )
        engaged = (
            boss.position in self.visible
            or manhattan <= ENEMY_AGGRO_RANGE
            or boss.alerted_turns > 0
        )
        if not engaged and not boss.boss_telegraph_kind \
                and not boss.herald_marks:
            return False
        if engaged:
            boss.boss_fight_turns += 1
            if boss.boss_fight_turns == ENRAGE_WARN_TURNS:
                self.log.append(
                    f"{boss.name} is losing patience — finish it soon, "
                    "or it will grow stronger!"
                )
            stacks = enrage_stacks(boss.boss_fight_turns)
            if stacks > boss.boss_enrage:
                gained = stacks - boss.boss_enrage
                boss.boss_enrage = stacks
                boss.attack += gained
                if boss.ranged_attack is not None:
                    boss.ranged_attack += gained
                self.log.append(
                    f"{boss.name} enrages! (+{gained} attack, "
                    f"enrage {stacks})"
                )
                self._play("boss")
        # Phase transitions consume the boss's action: the roar and
        # the arriving adds are the threat this turn, and the hero
        # gets a full turn to answer them.
        desired = phase_for_hp(boss.hp, boss.max_hp)
        if desired > boss.boss_phase:
            while boss.boss_phase < desired:
                boss.boss_phase += 1
                boss.attack += 1
                if boss.boss_phase >= 3 and boss.ranged_attack is not None:
                    boss.ranged_attack += 1
                boss.aiming = False
                self._clear_boss_telegraph(boss)
                names = self._spawn_boss_adds(boss, boss.boss_phase)
                line = (
                    f"{boss.name} enters phase {boss.boss_phase}! "
                    "Its blows grow heavier."
                )
                if names:
                    line += (
                        " It calls for aid — "
                        + " and ".join(names)
                        + " join the fight!"
                    )
                self.log.append(line)
            self._play("boss")
            return True
        if boss.key == GLOOM_HERALD_KEY:
            # The Herald never slams or charges: its special is
            # the gloom-mark cycle in core/gloom_herald.py.
            return self._herald_mechanics_turn(boss)
        if boss.boss_telegraph_kind:
            self._resolve_boss_special(boss)
            return True
        if boss.boss_special_cooldown > 0:
            boss.boss_special_cooldown -= 1
            return False
        # Wind up only while the hero can see the boss, so the
        # hatched danger tiles are always a fair, readable warning.
        if boss.position not in self.visible:
            return False
        chebyshev = max(
            abs(boss.position[0] - hero[0]),
            abs(boss.position[1] - hero[1]),
        )
        if chebyshev <= SLAM_TRIGGER_DISTANCE:
            boss.boss_telegraph_kind = SLAM
            boss.boss_telegraph_target = hero
            boss.aiming = False
            self.log.append(
                f"{boss.name} rears back for a slam — "
                "step out of the hatched tiles!"
            )
            self._play("aim")
            return True
        direction = charge_direction(boss.position, hero)
        if direction is not None and (
            CHARGE_MIN_DISTANCE <= manhattan <= CHARGE_MAX_DISTANCE
        ):
            lane = [
                (
                    boss.position[0] + direction[0] * step,
                    boss.position[1] + direction[1] * step,
                )
                for step in range(1, manhattan)
            ]
            if all(
                is_walkable(self.grid, x, y) and self.enemy_at((x, y)) is None
                for x, y in lane
            ):
                boss.boss_telegraph_kind = CHARGE
                boss.boss_telegraph_target = hero
                boss.aiming = False
                self.log.append(
                    f"{boss.name} paws the ground, lining up a charge — "
                    "step out of the lane!"
                )
                self._play("aim")
                return True
        return False

    def _herald_mechanics_turn(self, boss: Fighter) -> bool:
        """The Gloom Herald's mark/erupt cycle for one enemy phase.

        Pending marks erupt first (the hero had a full turn to
        step clear); otherwise the Herald cools down, and only
        marks while the hero can see it, so the hatched tiles are
        always a fair, readable warning. Returns True when the
        Herald's action is spent (eruption or wind-up); False lets
        the normal ranged/melee logic run. See
        core/gloom_herald.py.
        """
        if boss.herald_marks:
            marks = boss.herald_marks
            boss.herald_marks = ()
            boss.boss_special_cooldown = MARK_COOLDOWN
            hero = self.player.position
            if hero in marks and not self._dash_i_frames:
                hp_before = self.player.hp
                message = resolve_attack(
                    boss,
                    self.player,
                    damage_value=boss.attack + ERUPTION_DAMAGE_BONUS,
                    verb="calls the gloom down on",
                )
                self.log.append(message)
                self._note_hero_damage(boss, hp_before)
                self._note_attack(boss, self.player)
                self._play("player_hurt")
            elif hero in marks:
                self.log.append(
                    f"{boss.name}'s gloom erupts — and whistles "
                    "past your dash!"
                )
                self._play("aim")
            else:
                self.log.append(
                    f"{boss.name}'s gloom erupts on empty floor!"
                )
            return True
        if boss.boss_special_cooldown > 0:
            boss.boss_special_cooldown -= 1
            return False
        if boss.position not in self.visible:
            return False
        walkable = {
            (x, y)
            for y, row in enumerate(self.grid)
            for x, tile in enumerate(row)
            if tile == FLOOR
        }
        blocked = {
            enemy.position for enemy in self.enemies if enemy.is_alive
        }
        boss.herald_marks = choose_marks(
            self.player.position,
            walkable,
            blocked,
            boss.boss_fight_turns,
        )
        boss.aiming = False
        self.log.append(
            f"{boss.name} tolls its bell — gloom pools on the "
            "hatched tiles around you! Step clear before they erupt!"
        )
        self._play("aim")
        return True

    def _resolve_boss_special(self, boss: Fighter) -> None:
        """Land (or whiff) the pending slam/charge, then cool down."""
        kind = boss.boss_telegraph_kind
        target = boss.boss_telegraph_target
        danger = danger_tiles(kind, boss.position, target)
        self._clear_boss_telegraph(boss)
        boss.boss_special_cooldown = cooldown_for_phase(boss.boss_phase)
        hero = self.player.position
        if kind == CHARGE:
            direction = charge_direction(boss.position, target)
            if direction is not None:
                # Rush to the marked tile, stopping early for walls,
                # other enemies, the stairs, or an adjacent hero.
                stop = boss.position
                position = boss.position
                while position != target:
                    nxt = (
                        position[0] + direction[0],
                        position[1] + direction[1],
                    )
                    if (
                        not is_walkable(self.grid, nxt[0], nxt[1])
                        or nxt == self.stairs
                        or self.enemy_at(nxt) is not None
                    ):
                        break
                    if nxt == hero:
                        break
                    position = nxt
                    stop = nxt
                boss.position = stop
        if hero in danger and not self._dash_i_frames:
            hp_before = self.player.hp
            if kind == SLAM:
                message = resolve_attack(
                    boss,
                    self.player,
                    damage_value=boss.attack + SLAM_DAMAGE_BONUS,
                    verb="slams",
                )
            else:
                message = resolve_attack(
                    boss,
                    self.player,
                    damage_value=boss.attack + CHARGE_DAMAGE_BONUS,
                    verb="charges into",
                )
            self.log.append(message)
            self._note_hero_damage(boss, hp_before)
            self._note_attack(boss, self.player)
            self._play("player_hurt")
        elif hero in danger:
            self.log.append(
                f"{boss.name}'s {kind} whistles past your dash!"
            )
            self._play("aim")
        else:
            self.log.append(
                f"{boss.name}'s {kind} crashes into empty floor!"
            )
    def _chain_lightning(self, victim: Fighter, hit_damage: int) -> None:
        """Stormcaller signature: a hero kill arcs to a nearby foe.

        Called from the hero's own damage sites (melee bump,
        whirlwind, bow) when the hit killed, with the damage the
        hit dealt. Only the Stormcaller arcs (the class's
        ``chain_arc_divisor`` gates it); the arc itself lives in
        core/chain_lightning.py — nearest living foe within 2
        tiles of the slain enemy, half the hit's damage (round
        down, minimum 1), once per kill, never chaining further.
        Kill counting, XP, and boss phases are *not* handled
        here: every call site already funnels into
        ``_check_boss_defeat`` right after, which counts the arc
        kill and shatters the gravefrost shell if the arc left
        the Revenant at half HP, exactly like a direct hit.
        """
        divisor = self.class_settings.chain_arc_divisor
        amount = arc_damage(hit_damage, divisor)
        if amount <= 0:
            return
        target = find_arc_target(self.enemies, victim)
        if target is None:
            return
        hp_damage, absorbed = apply_arc_damage(target, amount)
        message = (
            f"Lightning arcs from the {victim.name} to "
            f"{target.name} for {amount} damage."
        )
        if absorbed:
            if target.shield_hp > 0:
                message += (
                    f" The shield absorbs {absorbed} "
                    f"({target.shield_hp} left)."
                )
            else:
                message += f" The shield absorbs {absorbed} and shatters!"
            if hp_damage:
                message += f" {hp_damage} gets through."
        if not target.is_alive:
            message += f" {target.name} is defeated!"
        self.log.append(message)
        self.visual_effects.queue_burst("hit", target.position)
        self._play("enemy_death" if not target.is_alive else "hit")

    def _check_boss_phase(self) -> None:
        """Trigger the Rime Revenant's gravefrost shell, once.

        Called from the same funnels as the boss-defeat check
        (melee, bow, whirlwind, blasts, descend, enemy phase), so
        every damage source that leaves it alive at half HP counts
        exactly once; see core/bosses.py for the rule.
        """
        boss = self.living_boss()
        if boss is not None and trigger_gravefrost(boss):
            self.log.append(
                f"{boss.name}'s gravefrost shell shatters! Poison "
                "slides off, it steadies against stun and freeze, "
                "and its attacks grow stronger (+2). Any held aim "
                "is broken."
            )
            self._play("boss")

    def _roll_enchanted_gear(
        self, rng: random.Random, position: tuple[int, int]
    ) -> Item | None:
        """One enchanted weapon/armor for ``position``, or None.

        The base item matches the floor's gear tier (like the
        guaranteed floor gear) and the enchantment is a weighted
        pick among those legal for the kind at this depth. Callers
        own the chance roll and the RNG stream; this only builds
        the item, so drops never move a seed's layout or spawns.
        """
        kind = rng.choice(("armor", "melee_weapon"))
        enchantment = choose_enchantment(
            rng, load_enchantments(), kind=kind, level=self.level
        )
        if enchantment is None:
            return None
        key = gear_base_key(kind, self.level)
        if kind == "melee_weapon":
            # Sometimes the band's spear instead (core/leveling.py).
            # Rolled last: every caller's stream is discarded after
            # this call, so no other drop or spawn can shift.
            key = spear_substitute(key, WEAPON_TIERS.index(key), rng)
        template = load_item_templates().get(key)
        if template is None:
            return None
        return apply_enchantment(
            item_from_template(key, template, position), enchantment
        )


    def _check_boss_defeat(self) -> None:
        """Grant the one-time boss reward when the boss first falls."""
        self._check_boss_phase()
        self._record_kills()
        boss = self.boss_enemy()
        if boss is None or boss.is_alive or self._boss_reward_claimed:
            return
        self._boss_reward_claimed = True
        self.quest_boss_kills += 1
        boss.aiming = False
        self._clear_boss_telegraph(boss)
        if self.arena_active:
            # Arena bosses pay the classic bundle directly: no
            # chest/relic machinery in the arena room.
            for key, count in (
                ("greater_health_potion", 1),
                ("regeneration_potion", 1),
                ("stun_bomb", 1),
                ("frost_bomb", 1),
                ("smoke_bomb", 1),
                ("arrows", 6),
            ):
                self.inventory[key] = self.inventory.get(key, 0) + count
            if self.lore:
                taunt = boss_taunt(boss.key, "defeat", self.lang)
                if taunt:
                    self.log.append(taunt)
            self.log.append(
                f"{boss.name} falls! The arena roars. "
                "You claim a Greater Health Potion, a Regeneration "
                "Potion, a Stun Bomb, a Frost Bomb, a Smoke Bomb, "
                "and 6 arrows."
            )
            self._play("pickup")
            return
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
        ward_text = (
            "The arena roars."
            if self.arena_active
            else "The stair ward breaks."
        )
        self.log.append(
            f"{boss.name} falls! {ward_text} "
            + (
                "You claim a Greater Health Potion, a Regeneration Potion, "
                "a Stun Bomb, a Frost Bomb, a Smoke Bomb, and 6 arrows."
                if self.arena_active
                else f"{boss.name} dropped a chest! "
                "Step onto it to claim its loot."
            )
        )
        # Bosses always drop a relic on their tile (own RNG stream,
        # level seed + 23), exactly once via _boss_reward_claimed.
        relic = roll_relic(
            self.seed,
            self.level,
            "boss",
            position=boss.position,
            exclude=self._relic_exclusions(),
            relics=load_relics(),
        )
        if relic is not None:
            self.items.append(relic_item(relic, boss.position))
            self.log.append(
                f"{boss.name} drops the {relic.name} relic "
                f"({relic.summary})!"

            )
        # Guaranteed enchanted gear on the boss's tile (own RNG
        # stream, level seed + 15): walk over it to equip. Exactly
        # once, inside the same reward-claimed guard.
        gear = self._roll_enchanted_gear(
            random.Random(self._level_seed() + 15), boss.position
        )
        if gear is not None:
            self.items.append(gear)
            self.log.append(
                f"{boss.name} also drops a {gear.name}! "
                "Walk over it to equip."

            )
        self._play("pickup")
        # Talent offer (core/talents.py): deterministic 1-of-3 from
        # the unowned pool, opened as a free choice overlay. The
        # current turn still resolves (enemies act) before the
        # player answers; dying in that phase clears the offer in
        # _announce_death. A complete set offers nothing.
        if self.player.is_alive and not self.pending_talents:
            offer = offer_talents(self.seed, self.level, self.talents)
            if offer:
                self.pending_talents = list(offer)
                self.overlay = "talents"
                self.dash_mode = False
                self.cancel_targeting(log=False)
                names = ", ".join(
                    talent_settings(key).name for key in offer
                )
                keys = "/".join(
                    str(index + 1) for index in range(len(offer))
                )
                self.log.append(
                    f"Choose a talent ({keys}): {names}."
                )
            else:
                self.log.append(
                    "You have mastered every talent; no choice remains."
                )
        self._quest_check()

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
            for _ in range(self.settings.healing_potions)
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
        # The band's classic weapon, or its spear on spear floors
        # (own stream, level seed + 33 — see core/leveling.py). The
        # plan's length and order never change, so every other
        # guaranteed item keeps its tile for a seed.
        weapon_key = floor_weapon_key(self.level, self._level_seed())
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
        # Item wave 2: one rotating tradeoff consumable from
        # level 2, a second from level 4 (core/consumables.py).
        # Appended last like smoke, so earlier guaranteed items
        # keep their tiles; traps/shrines avoid the new tiles.
        for key in consumable_spawn_keys(self.seed, self.level):
            if key in templates:
                plan.append(key)

        # Antidotes from level 2 (poison sources multiply there),
        # appended after smoke so earlier guaranteed items keep
        # their tiles for a seed.
        if self.level >= 2 and "antidote" in templates:
            plan.append("antidote")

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
        spotted = []
        for hero in self.heroes[: self.player_count]:
            if hero.is_alive:
                spotted.extend(
                    reveal_adjacent_traps(
                        self.traps, hero.position, self.visible
                    )
                )
        for trap in spotted:
            self.log.append(
                f"You spot a {trap.name} nearby! "
                "Walk around it, or disarm it "
                f"({self._key_text('disarm')}) — "
                "stepping on it will spring it."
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
            trap.armed_by = self.active_player if self.coop else 0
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
            if not alerted:
                self.log.append(
                    self.t("trap.alarm.none", name=trap.name)
                )
            elif len(alerted) == 1:
                self.log.append(
                    self.t(
                        "trap.alarm.one",
                        name=trap.name,
                        duration=trap.duration,
                    )
                )
            else:
                self.log.append(
                    self.t(
                        "trap.alarm.many",
                        name=trap.name,
                        count=len(alerted),
                        duration=trap.duration,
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
                ]
                + [
                    hero.position
                    for hero in self.heroes[: self.player_count]
                    if hero is not self.player
                ],
                trap_positions=[other.position for other in self.traps]
                + [f.position for f in self.biome_features],
                item_positions=[item.position for item in self.items]
                + [
                    tile
                    for door in self.doors
                    for tile in (door.position, door.alcove)
                ]
                + self._secret_blocked_tiles(chamber=True),
                shrine_positions=[
                    shrine.position for shrine in self.shrines
                ]
                + ([self.forge.position] if self.forge else [])
                + [fire.position for fire in self.campfires]
                + ([self.god_shrine.position] if self.god_shrine is not None else [])
                + (
                    [self.aether_font.position]
                    if self.aether_font is not None
                    else []
                )
                + self._seasonal_offering_exclusion(),
                npc_positions=[npc.position for npc in self.npcs],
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
            template = status_template(trap.status_key)
            message = (
                apply_status(self.player, template) if template else None
            )
            self.log.append(
                f"You step on a {trap.name}! {message or ''}".strip()
            )
            self._play("stun")
        if not trap.damage and not trap.status_key:
            self.log.append(f"You step on a {trap.name}! It clicks, spent.")

    def disarm_trap(self) -> None:
        """Attempt to disarm a spotted trap beside the hero (the
        disarm action, default -).

        Only a revealed, unspent trap within one tile can be
        attempted — hidden traps must be spotted first, so there
        is no blind disarming. The attempt costs a turn either
        way: success spends the trap without springing it and
        pays ``DISARM_XP``; failure springs the trap on the hero
        at once, exactly as stepping on it would. With nothing
        disarmable beside the hero the press is a free no-op
        with a hint, like a whirlwind swung at empty air.

        The roll is deterministic for the run state (level seed
        + the disarm stream, the turn count, and the trap tile):
        each attempt costs a turn, so the next attempt rolls
        fresh, while saving and reloading before an attempt can
        never re-roll it.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        candidates = disarmable_traps(self.traps, self.player.position)
        if not candidates:
            self.log.append(self.t("trap.disarm.none"))
            return
        trap = candidates[0]
        self.cancel_targeting(log=False)
        rng = random.Random(
            self._level_seed()
            + DISARM_STREAM_OFFSET
            + self.turn_count * 131
            + trap.position[0] * 17
            + trap.position[1]
        )
        if rng.random() < disarm_chance(self.hero_level):
            trap.disarmed = True
            trap.triggered = True
            self.log.append(
                self.t(
                    "trap.disarm.success", name=trap.name, xp=DISARM_XP
                )
            )
            self._play("pickup")
            if not self.tutorial_active:
                self.hero_xp += DISARM_XP
                # Same visible feedback as a kill's XP: a violet
                # floater at the trap's tile.
                self.visual_effects.queue_xp(trap.position, DISARM_XP)
                self._apply_level_ups()
        else:
            self.log.append(
                self.t("trap.disarm.fail", name=trap.name)
            )
            self._trigger_trap(trap)
        self._finish_player_turn()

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

    def _spawn_forge_shrine(
        self,
        healing: Shrine | None = None,
        ward: Shrine | None = None,
    ) -> Shrine | None:
        """Place this floor's forge shrine, if the floor has one.

        Same placement rules as its siblings, with its own RNG
        stream (level seed + 36) and the healing and ward shrine
        tiles also occupied, so the forge shrine never changes a
        seed's layout, spawns, or other shrines. The stream also
        rolls the offered enchantment (after the tile), so the
        offer belongs to the floor. See core/shrines.py.
        """
        occupied = self._shrine_occupied()
        for shrine in (healing, ward):
            if shrine is not None:
                occupied.add(shrine.position)
        return place_forge_shrine(
            self.grid,
            self.rooms,
            load_shrine_settings("forge_shrine"),
            seed=self._level_seed() + 36,
            level=self.level,
            occupied=occupied,
            enchantments=load_enchantments(),
            boss_floor=self.level % 5 == 0,
        )

    def _spawn_shrines(self) -> list[Shrine]:
        """This floor's shrines: healing, then ward, then forge."""
        healing = self._spawn_shrine()
        ward = self._spawn_ward_shrine(healing)
        forge = self._spawn_forge_shrine(healing, ward)
        return [
            shrine
            for shrine in (healing, ward, forge)
            if shrine is not None
        ]

    def _spawn_merchant(self) -> Merchant | None:
        """Place this floor's merchant, if the floor has one.

        Own RNG stream (level seed + 11; enemies +1, items +2,
        traps +3, elites +4, doors +5, shrines +6/+7), avoiding
        every claimed tile including both shrines, so the merchant
        never moves a seed's layout, spawns, or shrines. Stock is
        filtered to items that exist in the data file.
        """
        occupied = self._shrine_occupied()
        occupied.update(shrine.position for shrine in self.shrines)
        return place_merchant(
            self.grid,
            self.rooms,
            load_merchant_settings(),
            seed=self._level_seed() + 11,
            level=self.level,
            occupied=occupied,
            available_keys=set(load_item_templates()),
            boss_floor=self.level % 5 == 0,
        )

    def _step_on_shrine(self, shrine: Shrine) -> None:
        """Use (or decline) a shrine the hero just stepped onto.

        Healing: hurt heals once and spends it; full HP stays
        ready. Ward: clears negative statuses and steadies once;
        with nothing to clear while already steadied it stays
        ready. Forge: opens the imbue choice (the step is the
        turn; the choice itself is free, like a god shrine).
        Either way the move that stepped here is the turn,
        so enemies still act afterwards, and a spent shrine is
        ordinary floor with a quiet log. Healing cures no status.
        """
        if not self.player.is_alive:
            return
        if shrine.spent:
            self.log.append(f"The {shrine.name} is spent and quiet.")
            return
        if shrine.effect == "forge":
            # The one-time re-roll resolves as the hero steps up:
            # if the equipped weapon already carries the offered
            # enchantment, the forge names another (stream + 37),
            # stored on the shrine so reopening can never re-roll.
            resolve_forge_offer(
                shrine,
                self.player.weapon_enchant,
                load_enchantments(),
                level=self.level,
                rng=random.Random(self._level_seed() + 37),
            )
            self.log.append(self.t("forge_shrine_arrive"))
            self._play("shrine")
            self.overlay = "forge_shrine"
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
        relic = self.relic
        if (
            healed > 0
            and relic is not None
            and relic.shrine_heal_halved
        ):
            # Pilgrim's Bell tradeoff: the shrine still spends, but
            # only half its light reaches the hero.
            withheld = healed - healed // 2
            self.player.hp -= withheld
            healed -= withheld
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

    # -- forge rooms ------------------------------------------------------

    def _maybe_open_forge(self) -> None:
        """Open the forge choice if the hero stands on a ready forge.

        Called after the arriving turn fully resolves (step, dash
        landing, or waiting on the anvil), so the choice itself is
        never a free escape: enemies already acted, and tempering
        will cost another turn. A spent forge is quiet floor; a
        dead hero is never trapped behind the overlay.
        """
        if (
            self.forge is not None
            and not self.forge.spent
            and self.player.is_alive
            and not self.tutorial_active
            and self.player.position == self.forge.position
            and self.overlay is None
        ):
            self.overlay = "forge"
            self.log.append(
                f"A forge ({FORGE_GLYPH})! Its anvil can temper your "
                "weapon or armor by one tier — for offerings or gold."
            )

    def forge_gold(self) -> int | None:
        """Gold purse, or None when no gold economy is merged yet."""
        gold = getattr(self, "gold", None)
        if isinstance(gold, bool) or not isinstance(gold, int):
            return None
        return gold

    def forge_lines(self) -> list[str]:
        """Forge choice overlay: tiers, exact costs, affordability."""
        player = self.player
        gold = self.forge_gold()
        lines = [
            (
                f"Forge ({FORGE_GLYPH}) — temper one tier, once. "
                "Choosing costs a turn; Esc declines free."
            ),
            (
                f"Weapon tier {player.forge_weapon_bonus}/{FORGE_MAX_TIER} "
                f"(attack {player.effective_attack}); armor tier "
                f"{player.forge_armor_bonus}/{FORGE_MAX_TIER} "
                f"(defense {player.effective_defense})."
                + (f" Gold: {gold}." if gold is not None else "")
            ),
        ]
        options = (
            (1, "weapon", "items"), (2, "armor", "items"),
            (3, "weapon", "gold"), (4, "armor", "gold"),
        )
        for number, kind, payment in options:
            tier = (
                player.forge_weapon_bonus
                if kind == "weapon"
                else player.forge_armor_bonus
            )
            label = "Temper weapon +1 attack" if kind == "weapon" else (
                "Temper armor +1 defense"
            )
            if tier >= FORGE_MAX_TIER:
                lines.append(f"{number}. {label} — already tier {tier} (max).")
            elif payment == "items":
                plan = plan_sacrifice(self.inventory, item_cost(tier + 1))
                if plan is None:
                    lines.append(
                        f"{number}. {label} to tier {tier + 1} — needs "
                        f"{item_cost(tier + 1)} offerings; your pack "
                        "cannot pay (brass keys never burn)."
                    )
                else:
                    lines.append(
                        f"{number}. {label} to tier {tier + 1} — burn "
                        f"{sacrifice_text(plan)}."
                    )
            elif gold is None:
                lines.append(
                    f"{number}. {label} to tier {tier + 1} — "
                    f"{gold_cost(tier + 1)} gold (no gold purse yet)."
                )
            else:
                lines.append(
                    f"{number}. {label} to tier {tier + 1} — "
                    f"{gold_cost(tier + 1)} gold"
                    + ("." if gold >= gold_cost(tier + 1)
                       else f" (you have {gold}).")
                )
        lines.append("Esc leaves the forge ready; wait here to reconsider.")
        return lines

    def choose_forge(self, number: int) -> bool:
        """Temper by overlay choice 1-4; True if the forge fired.

        Refusals (max tier, short pack, short gold) log why and
        keep the overlay open so another payment can be picked;
        nothing is spent and no turn passes. A successful tempering
        spends the forge, closes the overlay, and costs a turn.
        """
        options = {
            1: ("weapon", "items"), 2: ("armor", "items"),
            3: ("weapon", "gold"), 4: ("armor", "gold"),
        }
        if (
            self.overlay != "forge"
            or self.forge is None
            or self.forge.spent
            or number not in options
            or not self.player.is_alive
        ):
            return False
        kind, payment = options[number]
        player = self.player
        tier = (
            player.forge_weapon_bonus
            if kind == "weapon"
            else player.forge_armor_bonus
        )
        if tier >= FORGE_MAX_TIER:
            self.log.append(
                f"Your {kind} is already tempered to tier {tier} — "
                "the anvil can do no more for it."
            )
            return False
        if payment == "items":
            plan = plan_sacrifice(self.inventory, item_cost(tier + 1))
            if plan is None:
                self.log.append(
                    f"The forge wants {item_cost(tier + 1)} offerings; "
                    "your pack cannot pay. Nothing burns."
                )
                return False
            apply_sacrifice(self.inventory, plan)
            paid = f"burning {sacrifice_text(plan)}"
        else:
            gold = self.forge_gold()
            cost = gold_cost(tier + 1)
            if gold is None or gold < cost:
                self.log.append(
                    f"The forge wants {cost} gold"
                    + ("." if gold is None else f"; you have {gold}.")
                    + " Nothing is spent."
                )
                return False
            self.gold = gold - cost  # type: ignore[attr-defined]
            paid = f"for {cost} gold"
        if kind == "weapon":
            player.forge_weapon_bonus += 1
            result = f"attack {player.effective_attack}"
        else:
            player.forge_armor_bonus += 1
            result = f"defense {player.effective_defense}"
        self.forge.spent = True
        self.forge.choice = kind
        self.overlay = None
        self.log.append(
            f"You temper your {kind} to tier {tier + 1} {paid} — "
            f"{result}. The forge goes cold."
        )
        self._play("equip")
        self.visual_effects.queue_burst("pickup", player.position)
        self._finish_player_turn()
        return True


    def _spawn_god_shrine(self) -> GodShrine | None:
        """Place this floor's god shrine, if the floor has one.

        Own RNG stream (level seed + 25) after healing/ward
        shrines, avoiding every claimed tile; the offer excludes
        the patron carried when the floor was generated.
        """
        occupied = self._shrine_occupied()
        occupied.update(shrine.position for shrine in self.shrines)
        occupied.update(self.pillars)
        occupied.update(self.decor)
        occupied.update(self.vault_tiles)
        return place_god_shrine(
            self.grid,
            self.rooms,
            seed=self._level_seed() + 25,
            level=self.level,
            occupied=occupied,
            boss_floor=self.level % 5 == 0,
            patron_key=self.patron_key,
        )

    def _step_on_god_shrine(self, shrine: GodShrine) -> None:
        """Open the patron choice (or note a spent altar).

        The move that stepped here is the turn, so enemies act
        before the choice is answered; dying in that phase clears
        the overlay (see ``_announce_death``). Choosing is free.
        """
        if not self.player.is_alive:
            return
        if shrine.spent:
            self.log.append("The god shrine is spent and quiet.")
            return
        self.overlay = "god"
        self.log.append(
            "A god shrine hums. Choose a patron (1/2/3) or Esc "
            "to decline — it stays ready."
        )
        self._play("shrine")

    def god_shrine_lines(self) -> list[str]:
        """Patron choice overlay text (free to read/choose)."""
        shrine = self.god_shrine
        if shrine is None or shrine.spent:
            return ["God shrine — quiet.", "Esc closes."]
        lines = ["God shrine — choose a patron (boon and bane)"]
        if self.patron is not None:
            lines.append(
                f"Current: {self.patron.name}, {self.patron.title} "
                f"({self.patron.summary}). Switching trades both."
            )
        for index, key in enumerate(shrine.offered, start=1):
            patron = PATRONS[key]
            lines.append(
                f"{index}. {patron.name}, {patron.title} "
                f"[{patron.glyph}] — {patron.summary}."
            )
        lines.append(
            "1/2/3 chooses (free); Esc declines and the shrine "
            "stays ready (wait or step back on to reconsider)."
        )
        return lines

    def choose_patron(self, index: int) -> bool:
        """Claim offered patron ``index`` (0-based); free action."""
        shrine = self.god_shrine
        if (
            self.overlay != "god"
            or shrine is None
            or shrine.spent
            or not self.player.is_alive
            or not 0 <= index < len(shrine.offered)
        ):
            return False
        key = shrine.offered[index]
        old = self.patron
        patron = switch_patron(self.player, self.patron_key, key)
        self.patron_key = key
        shrine.spent = True
        self.overlay = None
        if old is not None:
            self.log.append(
                f"You forsake {old.name} and kneel to {patron.name}, "
                f"{patron.title}: {patron.summary}."
            )
        else:
            self.log.append(
                f"You kneel to {patron.name}, {patron.title}: "
                f"{patron.summary}."
            )
        self._play("shrine")
        return True

    def decline_patron(self) -> bool:
        """Close the choice; the shrine stays ready. Free."""
        if self.overlay != "god":
            return False
        self.overlay = None
        self.log.append(
            "You step back from the god shrine. It stays ready."
        )
        return True

    def _active_forge_shrine(self) -> Shrine | None:
        """The ready forge shrine under the hero, if any."""
        shrine = shrine_at(self.shrines, self.player.position)
        if (
            shrine is not None
            and shrine.effect == "forge"
            and not shrine.spent
        ):
            return shrine
        return None

    def forge_shrine_lines(self) -> list[str]:
        """Forge shrine imbue overlay text (free to read/choose).

        Names the offered enchantment and the one the weapon
        already carries in plain words, with the gold price, so a
        replacement is never a surprise; a forge with nothing to
        offer this weapon (none equipped, or the offer is the
        carried enchantment and the re-roll found nothing else)
        says so instead of offering a purchase.
        """
        shrine = self._active_forge_shrine()
        lines = [self.t("forge_shrine_title")]
        if shrine is None:
            lines.append(self.t("forge_shrine_decline"))
            return lines
        settings = load_shrine_settings("forge_shrine")
        cost = forge_shrine_cost(settings, self.level)
        state = forge_offer_state(shrine, self.player)
        enchantments = load_enchantments()
        offered = enchantment_by_key(
            enchantments, shrine.offered_enchant
        )
        carried = enchantment_by_key(
            enchantments, self.player.weapon_enchant
        )
        if state == "no_weapon":
            lines.append(self.t("forge_shrine_no_weapon"))
        else:
            if offered is not None:
                lines.append(
                    self.t(
                        "forge_shrine_offer",
                        enchant=enchantment_label(offered),
                        description=offered.description,
                        cost=cost,
                        gold=self.gold,
                    )
                )
            if carried is None:
                lines.append(
                    self.t(
                        "forge_shrine_current_none",
                        weapon=self.player.weapon_name,
                    )
                )
            else:
                lines.append(
                    self.t(
                        "forge_shrine_current",
                        weapon=self.player.weapon_name,
                        enchant=enchantment_label(carried),
                        description=carried.description,
                    )
                )
            if state == "void":
                lines.append(
                    self.t(
                        "forge_shrine_void",
                        weapon=self.player.weapon_name,
                    )
                )
            elif carried is None:
                lines.append(
                    self.t(
                        "forge_shrine_imbue",
                        cost=cost,
                        weapon=self.player.weapon_name,
                        enchant=enchantment_label(offered) if offered else "",
                    )
                )
            else:
                lines.append(
                    self.t(
                        "forge_shrine_replace",
                        cost=cost,
                        current=enchantment_label(carried),
                        offered=enchantment_label(offered) if offered else "",
                    )
                )
        lines.append(self.t("forge_shrine_decline"))
        return lines

    def choose_forge_shrine(self) -> bool:
        """Confirm the imbue (key 1 in the overlay); free to decline.

        Pays the depth-scaled price, rebuilds the equipped weapon
        from its template with the offered enchantment applied
        (the same snapshot write-back a gear swap uses), spends
        the shrine, and counts the imbue. Refusals — no weapon,
        a void offer, too little gold — spend nothing and leave
        the shrine ready.
        """
        shrine = self._active_forge_shrine()
        if (
            self.overlay != "forge_shrine"
            or shrine is None
            or not self.player.is_alive
        ):
            return False
        state = forge_offer_state(shrine, self.player)
        if state == "no_weapon":
            self.log.append(self.t("forge_shrine_no_weapon"))
            return False
        if state == "void":
            self.log.append(
                self.t(
                    "forge_shrine_void",
                    weapon=self.player.weapon_name,
                )
            )
            return False
        settings = load_shrine_settings("forge_shrine")
        cost = forge_shrine_cost(settings, self.level)
        if self.gold < cost:
            self.log.append(
                self.t(
                    "forge_shrine_poor", cost=cost, gold=self.gold
                )
            )
            return False
        enchantments = load_enchantments()
        offered = enchantment_by_key(
            enchantments, shrine.offered_enchant
        )
        template = load_item_templates().get(self.player.weapon_key)
        if offered is None or template is None:
            return False
        self.gold -= cost
        imbued = item_from_template(
            self.player.weapon_key, template, self.player.position
        )
        apply_enchantment(imbued, offered)
        self.player.weapon_name = imbued.name
        self.player.weapon_bonus = imbued.attack_bonus
        self.player.weapon_reach = imbued.reach
        self.player.weapon_enchant = imbued.enchant
        self.player.weapon_enchant_score = imbued.enchant_score
        self.player.weapon_lifesteal = imbued.lifesteal
        shrine.spent = True
        self.run_stats.forge_imbues += 1
        self.overlay = None
        self.log.append(
            self.t(
                "forge_shrine_done",
                weapon=self.player.weapon_name,
                enchant=enchantment_label(offered),
                cost=cost,
            )
        )
        self._play("equip")
        return True

    def decline_forge_shrine(self) -> bool:
        """Close the choice; the shrine stays ready. Free."""
        if self.overlay != "forge_shrine":
            return False
        self.overlay = None
        self.log.append(self.t("forge_shrine_left"))
        return True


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

    def _bomb_count(self, status_key: str) -> int:
        """Carried bombs that inflict ``status_key`` (crafted included).

        A tempest bomb inflicts stun and frozen, so it counts
        toward both throw keys; the inventory overlay lists the
        exact items.
        """
        templates = load_item_templates()
        return sum(
            count
            for key, count in self.inventory.items()
            if templates.get(key, {}).get("kind") == "bomb"
            and status_key
            in (
                templates[key].get("status_on_hit"),
                templates[key].get("secondary_status_on_hit"),
            )
        )

    def _weakest_bomb(self, status_key: str) -> Item | None:
        """Weakest carried bomb inflicting ``status_key``.

        Plain single-status bombs are thrown before a crafted
        tempest bomb, so the stronger variant is saved until it is
        the only one left (the potion weakest-first rule).
        """
        templates = load_item_templates()
        carried = [
            key
            for key, count in self.inventory.items()
            if count > 0
            and templates.get(key, {}).get("kind") == "bomb"
            and status_key
            in (
                templates[key].get("status_on_hit"),
                templates[key].get("secondary_status_on_hit"),
            )
        ]
        if not carried:
            return None
        key = min(
            carried,
            key=lambda k: (
                bool(templates[k].get("secondary_status_on_hit")),
                k,
            ),
        )
        return item_from_template(key, templates[key], self.player.position)

    def stun_bomb_count(self) -> int:
        return self._bomb_count("stun")

    def stun_bomb(self) -> Item | None:
        """The carried stun bomb template, if any are carried."""
        return self._weakest_bomb("stun")

    def frost_bomb_count(self) -> int:
        return self._bomb_count("frozen")

    def frost_bomb(self) -> Item | None:
        return self._weakest_bomb("frozen")

    def key_count(self) -> int:
        return self.inventory.get("brass_key", 0)

    def blink_scroll_count(self) -> int:
        """Blink-capable scrolls (plain + crafted vanishing)."""
        templates = load_item_templates()
        return sum(
            count
            for key, count in self.inventory.items()
            if templates.get(key, {}).get("kind") == "scroll"
            and templates[key].get("effect") in ("blink", "vanish")
        )

    def blink_scroll(self) -> Item | None:
        """Weakest carried blink scroll: plain before vanishing."""
        templates = load_item_templates()
        carried = [
            key
            for key, count in self.inventory.items()
            if count > 0
            and templates.get(key, {}).get("kind") == "scroll"
            and templates[key].get("effect") in ("blink", "vanish")
        ]
        if not carried:
            return None
        key = min(
            carried,
            key=lambda k: (templates[k].get("effect") != "blink", k),
        )
        return item_from_template(key, templates[key], self.player.position)

    def smoke_bomb_count(self) -> int:
        """Smoke bombs carried (plain + crafted dense)."""
        templates = load_item_templates()
        return sum(
            count
            for key, count in self.inventory.items()
            if templates.get(key, {}).get("kind") == "smoke"
        )

    def antidote_count(self) -> int:
        return self.inventory.get("antidote", 0)

    def smoke_bomb(self) -> Item | None:
        """Weakest carried smoke bomb: plain before dense."""
        templates = load_item_templates()
        carried = [
            key
            for key, count in self.inventory.items()
            if count > 0 and templates.get(key, {}).get("kind") == "smoke"
        ]
        if not carried:
            return None
        key = min(
            carried,
            key=lambda k: (templates[k].get("smoke_turns", 0), k),
        )
        return item_from_template(key, templates[key], self.player.position)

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
        self.inventory[bomb.key] -= 1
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
        scroll = self.blink_scroll()
        if scroll is None:
            self.log.append("You have no blink scrolls left.")
            return False
        destination = choose_blink_destination(
            self.grid,
            self.visible,
            hero_position=self.player.position,
            stairs=self.stairs,
            enemy_positions=[
                enemy.position for enemy in self.enemies if enemy.is_alive
            ]
            + [
                hero.position
                for hero in self.heroes[: self.player_count]
                if hero is not self.player
            ],
            trap_positions=[trap.position for trap in self.traps]
            + [
                f.position
                for f in self.biome_features
                if f.kind in ("lava_vent", "aether_rift")
            ],
            item_positions=[item.position for item in self.items]
            + [
                tile
                for door in self.doors
                if door.locked
                for tile in (door.position, door.alcove)
            ]
            + self._secret_blocked_tiles(chamber=True),
            shrine_positions=[shrine.position for shrine in self.shrines]
            + ([self.forge.position] if self.forge else [])
            + ([self.merchant.position] if self.merchant is not None else [])
            + [fire.position for fire in self.campfires]
            + ([self.god_shrine.position] if self.god_shrine is not None else [])
            + (
                [self.aether_font.position]
                if self.aether_font is not None
                else []
            )
            + self._seasonal_offering_exclusion(),
            npc_positions=[npc.position for npc in self.npcs],
            rng=rng
            if rng is not None
            else random.Random(
                self.seed * 1_000_003 + self.level * 7919 + self.turn_count
                + (self.active_player * 104729 if self.coop else 0)
            ),
        )
        if destination is None:
            self.log.append(
                f"The {scroll.name} fizzles: nowhere visible to blink "
                "to. (Scroll kept.)"
            )
            return False
        self.cancel_targeting(log=False)
        self.inventory[scroll.key] -= 1
        self.player.position = destination
        # A teleport snaps, even landing a tile away: never glide
        # the hero across the floor to the blink destination.
        self.visual_effects.snap(self.player)
        message = (
            f"You read a {scroll.name} — the world lurches and you "
            "blink to a new spot!"
        )
        if scroll.smoke_turns:
            # Crafted vanishing scroll: smoke covers the landing,
            # clearing held aim and suppressing new aim (never
            # shortening smoke already active).
            cleared = clear_aims(self.enemies)
            self.smoke_turns = max(self.smoke_turns, scroll.smoke_turns)
            message += (
                f" Smoke billows where you land — ranged enemies "
                f"cannot aim for {self.smoke_turns} turns."
            )
            if cleared:
                message += (
                    f" {', '.join(cleared)} lose"
                    f"{'s' if len(cleared) == 1 else ''} the shot."
                )
        self.log.append(message)
        self._play("descend")
        self._update_fov()
        self._spot_traps()
        # Wild magic (core/wild_magic.py): on deep floors the
        # scroll may surge after it lands, before enemies act.
        # The chance was telegraphed all floor (HUD/descend log).
        self._maybe_wild_surge()
        self._finish_player_turn()
        return True

    # -- item wave 2 consumables ---------------------------------------

    def consumable_count(self, key: str) -> int:
        return self.inventory.get(key, 0)

    def poison_arrow_count(self) -> int:
        return self.inventory.get("poison_arrows", 0)

    def total_arrow_count(self) -> int:
        """Plain plus coated arrows; coated are spent first."""
        return self.arrow_count() + self.poison_arrow_count()

    def use_item_lines(self) -> list[str]:
        """Use-item overlay: numbered tradeoff consumables carried.

        Numbering is the stable catalog order (poison arrows are
        ammunition, listed for reference, never numbered). Opening
        is free; pressing a number spends the item and the turn.
        """
        lines = [
            (f"Use item ({self._key_text('use_item')}) — "
             "each trades a benefit for a cost")
        ]
        carried = False
        for index, key in enumerate(USABLE_CONSUMABLES, start=1):
            spec = consumable_spec(key)
            count = self.consumable_count(key)
            if count <= 0 or spec is None:
                continue
            carried = True
            lines.append(
                f"{index} {spec.name} x{count} — {spec.summary}."
            )
        if not carried:
            lines.append(
                "You carry none yet — they appear from level 2."
            )
        if self.poison_arrow_count() > 0:
            spec = consumable_spec("poison_arrows")
            lines.append(
                f"Poison Arrows x{self.poison_arrow_count()} — "
                f"{spec.summary if spec else ''}."
            )
        lines.append(
            f"Number uses (costs a turn); "
            f"{self._key_text('cancel')} closes free."
        )
        return lines

    def use_consumable(self, key: str) -> bool:
        """Use one wave-2 consumable; costs it and a turn on success.

        Refusals spend nothing: none carried, a feast at full
        health with no poison to cure, or a reveal/mapping
        scroll on an already-mapped floor. While stunned/frozen
        the attempt is the lost action and the item is kept,
        like every other turn-spending action. Buffs refresh to
        full duration on re-use, never stack with themselves,
        and persist across floors (counters tick in
        ``_tick_consumable_buffs``).
        """
        spec = consumable_spec(key)
        if spec is None or key not in USABLE_CONSUMABLES:
            return False
        if not self.player.is_alive or self._resolve_stunned_turn():
            return False
        if self.consumable_count(key) <= 0:
            self.log.append(f"You have no {spec.name} left.")
            return False
        if key == "hearty_feast":
            poisoned = get_status(self.player, "poison") is not None
            if self.player.hp >= self.player.max_hp and not poisoned:
                self.log.append(
                    "You are full and unpoisoned — the feast "
                    "keeps. (Not spent.)"
                )
                return False
        if key == "reveal_scroll":
            whole_floor = {
                (x, y)
                for y, row in enumerate(self.grid)
                for x in range(len(row))
            }
            if whole_floor <= self.explored:
                self.log.append(
                    "This floor is already mapped. "
                    "(Scroll kept.)"
                )
                return False
        if key == "mapping_scroll":
            whole_floor = {
                (x, y)
                for y, row in enumerate(self.grid)
                for x in range(len(row))
            }
            if whole_floor <= self.explored | self.mapped_tiles:
                self.log.append(
                    "This floor is already charted. "
                    "(Scroll kept.)"
                )
                return False
        self.cancel_targeting(log=False)
        self.inventory[key] -= 1
        if key in COUNTER_FIELDS:
            setattr(self, COUNTER_FIELDS[key], COUNTER_DURATIONS[key])
        if key == "haste_draught":
            self._haste_parity = False
            self.log.append(
                f"You drink a {spec.name} — foes move at half "
                f"pace for {COUNTER_DURATIONS[key]} turns, but "
                f"reckless speed costs {HASTE_DEFENSE_PENALTY} "
                "defense."
            )
            self._play("potion")
        elif key == "adrenaline_draught":
            # Status-driven, not a counter: the adrenaline status
            # is the timer (half-pace foes in _enemy_phase), and
            # its expiry crashes into fatigue in _tick_hero_statuses.
            # A live ward turns the status aside like any other;
            # the draught is still spent, as with a warded potion.
            self._adrenaline_parity = False
            template = status_template("adrenaline")
            message = (
                apply_status(self.player, template)
                if template is not None
                else None
            )
            if has_status(self.player, "adrenaline"):
                self.log.append(
                    f"You drink the {spec.name} — your heart "
                    f"hammers: foes act every other turn for "
                    f"{ADRENALINE_TURNS} turns, but the crash "
                    f"brings fatigue (-{FATIGUE_DEFENSE_PENALTY} "
                    f"defense for {FATIGUE_TURNS} turns)."
                )
            elif message:
                self.log.append(message)
            self._play("potion")
        elif key == "stone_skin_elixir":
            self.log.append(
                f"You drink a {spec.name} — "
                f"+{STONE_SKIN_DEFENSE} defense for "
                f"{COUNTER_DURATIONS[key]} turns, but heavy "
                f"limbs cost {STONE_SKIN_ATTACK_PENALTY} melee "
                "attack."
            )
            self._play("potion")
        elif key == "reveal_scroll":
            self.explored |= {
                (x, y)
                for y, row in enumerate(self.grid)
                for x in range(len(row))
            }
            alerted = 0
            for enemy in self.enemies:
                if enemy.is_alive:
                    enemy.alerted_turns = max(
                        enemy.alerted_turns, REVEAL_ALERT_TURNS
                    )
                    alerted += 1
            self.log.append(
                f"You read a {spec.name} — the whole floor is "
                f"mapped, but the flash alerts {alerted} "
                f"{'foe' if alerted == 1 else 'foes'} for "
                f"{REVEAL_ALERT_TURNS} turns!"
            )
            self._play("descend")
        elif key == "mapping_scroll":
            # Geometry only: the tiles join mapped memory, never
            # explored, so no minimap marker (stairs, doors,
            # shrines, chests, merchant) can surface from them,
            # hidden traps stay hidden, and no foe is alerted.
            self.mapped_tiles |= {
                (x, y)
                for y, row in enumerate(self.grid)
                for x in range(len(row))
            }
            self.log.append(
                f"You read a {spec.name} — the floor's layout "
                "is charted on your map: walls and halls only, "
                "no markers, and no foe is the wiser."
            )
            self._play("descend")
        elif key == "ward_charm":
            cured = cure_negative_statuses(self.player)
            cured_text = (
                f" It clears {', '.join(cured).lower()}."
                if cured
                else ""
            )
            self.log.append(
                f"You break a {spec.name} — every status is "
                f"turned aside for {COUNTER_DURATIONS[key]} "
                f"turns, regeneration included.{cured_text}"
            )
            self._play("shrine")
        elif key == "hearty_feast":
            healed = min(
                FEAST_HEAL, self.player.max_hp - self.player.hp
            )
            self.player.hp += healed
            cured_poison = cure_status(self.player, "poison")
            cured_text = " and cures the poison" if cured_poison else ""
            self.log.append(
                f"You eat a {spec.name} and recover {healed} HP"
                f"{cured_text} — then drowsiness sets in "
                f"(-1 attack/defense for "
                f"{COUNTER_DURATIONS[key]} turns)."
            )
            self._play("potion")
        self._refresh_buff_modifiers()
        self._finish_player_turn()
        return True

    def _tick_consumable_buffs(self) -> None:
        """Tick buff counters after the enemy phase they covered."""
        for field, line in EXPIRY_LINES.items():
            remaining = getattr(self, field)
            if remaining <= 0:
                continue
            remaining -= 1
            setattr(self, field, remaining)
            if remaining == 0:
                if field == "haste_turns":
                    self._haste_parity = False
                if self.player.is_alive:
                    self.log.append(line)
        self._refresh_buff_modifiers()

    def _tick_hero_statuses(self) -> None:
        """Tick the hero's statuses for one finished hero turn.

        The one hero-side consequence of a tick lives here: when
        adrenaline runs out, the crash lands as fatigue in the same
        tick, so the defense penalty already applies to the enemy
        phase that follows. A ward raised after drinking turns the
        fatigue aside like any other status (``apply_status`` says
        so, and its line is logged instead). Modifiers refresh
        either way, since a status delta may have started or ended.
        """
        had_adrenaline = has_status(self.player, "adrenaline")
        self.log.extend(tick_statuses(self.player))
        if (
            had_adrenaline
            and self.player.is_alive
            and not has_status(self.player, "adrenaline")
        ):
            self._adrenaline_parity = False
            template = status_template("fatigue")
            if template is not None:
                message = apply_status(self.player, template)
                if has_status(self.player, "fatigue"):
                    self.log.append(
                        "The adrenaline crash hits — fatigue sets "
                        f"in (-{FATIGUE_DEFENSE_PENALTY} defense "
                        f"for {FATIGUE_TURNS} turns)."
                    )
                elif message:
                    self.log.append(message)
        self._refresh_buff_modifiers()

    def _enemy_phase(self) -> None:
        """Enemy phase, halved while hasted, then buff counters tick.

        Haste parity flips each finished hero turn: the drink turn
        itself skips the phase, then phases alternate, so a
        6-turn draught buys exactly 3 extra actions. Enemy status
        ticks skip with the phase (time dilation, not a freeze
        that still burns poison).
        """
        if self.haste_turns > 0:
            self._haste_parity = not self._haste_parity
            if self._haste_parity:
                if self.player.is_alive:
                    self.log.append(
                        "Haste! You act again before foes can move."
                    )
                self._tick_consumable_buffs()
                return
        if any(
            status.foes_half_pace for status in self.player.statuses
        ):
            # Adrenaline: the same cadence lever as haste, driven
            # by the status instead of a counter, on its own parity
            # (with both up, foes act one phase in four — buffs
            # stack, as elsewhere). The status ticks with the hero,
            # never here, so a skipped phase does not burn it.
            self._adrenaline_parity = not self._adrenaline_parity
            if self._adrenaline_parity:
                if self.player.is_alive:
                    self.log.append(
                        "Adrenaline! You act again before foes "
                        "can move."
                    )
                self._tick_consumable_buffs()
                return
        self._enemy_turns()
        if self._blood_moon_risen():
            # Blood Moon: the inverse of haste's halving — foes
            # gain a bonus phase every other hero turn. The parity
            # flips each phase and the bonus lands on the flipped-
            # to-False phases, so a moon floor always opens with a
            # normal phase. Telegraphs raised during this hero
            # turn are held through the bonus phase, never
            # resolved in it (see _enemy_turns), so the hero
            # always gets a full turn to answer one. Buff counters
            # tick once, below, exactly as on any other floor.
            self._blood_moon_parity = not self._blood_moon_parity
            if not self._blood_moon_parity:
                if self.player.is_alive:
                    self.log.append(
                        "The blood moon quickens your foes — "
                        "they surge again!"
                    )
                self._blood_moon_bonus_phase = True
                try:
                    self._enemy_turns()
                finally:
                    self._blood_moon_bonus_phase = False
        self._tick_consumable_buffs()

    def _blood_moon_risen(self) -> bool:
        """True while a Blood Moon quickens this floor's foes.

        The curse-wins precedence is enforced at generation (a
        cursed floor never keeps a Blood Moon); it is re-checked
        here so no state — loaded or hand-built — can ever stack
        the moon's cadence or richer drops on top of a curse.
        """
        return (
            self.floor_event is not None
            and self.floor_event.extra_foe_phase
            and self.floor_curse is None
        )

    def _maybe_wild_surge(
        self, rng: random.Random | None = None
    ) -> str | None:
        """Roll and apply a wild-magic surge; return its key or None.

        Only on wild depths (6+) and never in the tutorial. The
        default roll derives from seed/level/turn/surge-count, so
        it is reproducible for a given run state including after
        save/load (all four are saved); tests may inject ``rng``.
        Other scroll types can call this same hook when they land.
        """
        if self.tutorial_active or not self.player.is_alive:
            return None
        surge = roll_surge(
            self.level,
            rng
            if rng is not None
            else random.Random(
                self.seed * 2_000_003
                + self.level * 104_729
                + self.turn_count * 129_9709
                + self.wild_magic_surges * 15_485_863
            ),
        )
        if surge is None:
            return None
        self.wild_magic_surges += 1
        self.wild_magic_last = surge.key
        self.log.append(
            f"Wild magic surges — {surge.name}! ({surge.description}.)"
        )
        self._apply_wild_surge(surge)
        self._play("stun" if surge.kind == "chaotic" else "pickup")
        return surge.key

    def _apply_wild_surge(self, surge) -> None:
        """Apply one surge's effect (see core/wild_magic.py table).

        Fairness floors: backlash never kills (leaves 1 HP), and
        swap/scatter only use tiles the blink rules proved safe.
        Visible-only targeting throughout, so a surge never
        reveals or touches an enemy the hero cannot see.
        """
        hero = self.player
        visible = [
            enemy
            for enemy in self.enemies
            if enemy.is_alive and enemy.position in self.visible
        ]
        if surge.key == "aether_bloom":
            healed = min(10, hero.max_hp - hero.hp)
            hero.hp += healed
            template = status_template("regeneration")
            note = (
                apply_status(hero, template) if template else None
            )
            self.log.append(
                f"Aether blooms around you (+{healed} HP)."
                + (f" {note}" if note else "")
            )
        elif surge.key == "nova":
            if not visible:
                self.log.append("The nova bursts harmlessly in the dark.")
            for enemy in visible:
                enemy.hp = max(0, enemy.hp - 5)
                enemy.aiming = False
                self.log.append(
                    f"The nova blasts {enemy.name} for 5 damage."
                    + (
                        f" {enemy.name} is defeated!"
                        if not enemy.is_alive
                        else ""
                    )
                )
                if enemy.is_alive:
                    self.log.extend(break_on_damage(enemy))
            self._check_boss_defeat()
            self._record_kills()
        elif surge.key == "echo_scroll":
            self.inventory["blink_scroll"] = (
                self.inventory.get("blink_scroll", 0) + 2
            )
            self.log.append(
                "The scroll echoes — two Blink Scrolls settle "
                "into your pack."
            )
        elif surge.key == "overcharge":
            self.ability_ready_turn = {}
            self.inventory["arrows"] = (
                self.inventory.get("arrows", 0) + 6
            )
            self.log.append(
                "Overcharge! Your abilities are ready and 6 arrows "
                "condense in your quiver."
            )
        elif surge.key == "wardwind":
            cleared = clear_aims(self.enemies)
            self.smoke_turns = max(self.smoke_turns, 3)
            message = (
                "A wardwind scours the floor — ranged enemies "
                "cannot aim for 3 turns."
            )
            if cleared:
                message += (
                    f" {', '.join(cleared)} lose"
                    f"{'s' if len(cleared) == 1 else ''} the shot."
                )
            self.log.append(message)
        elif surge.key == "backlash":
            damage = min(4, max(0, hero.hp - 1))
            hero.hp -= damage
            if damage:
                self.log.extend(break_on_damage(hero))
            self.log.append(
                f"Raw aether scorches you for {damage} damage!"
                if damage
                else "Raw aether scorches the air, sparing you by a hair."
            )
            self._check_low_hp()
        elif surge.key == "swap":
            if not visible:
                self.log.append("The swap finds no one to trade with.")
                return
            enemy = min(
                visible,
                key=lambda e: (
                    distance(hero.position, e.position),
                    e.position,
                    e.name,
                ),
            )
            hero.position, enemy.position = enemy.position, hero.position
            enemy.aiming = False
            self.visual_effects.snap(hero)
            self.log.append(
                f"You and {enemy.name} trade places in a violet flash!"
            )
            self._update_fov()
            self._spot_traps()
        elif surge.key == "scatter":
            destination = choose_blink_destination(
                self.grid,
                self.visible,
                hero_position=hero.position,
                stairs=self.stairs,
                enemy_positions=[
                    enemy.position
                    for enemy in self.enemies
                    if enemy.is_alive
                ],
                trap_positions=[trap.position for trap in self.traps],
                item_positions=[item.position for item in self.items]
                + [
                    tile
                    for door in self.doors
                    if door.locked
                    for tile in (door.position, door.alcove)
                ],
                shrine_positions=[
                    shrine.position for shrine in self.shrines
                ]
                + (
                    [self.aether_font.position]
                    if self.aether_font is not None
                    else []
                ),
                rng=random.Random(
                    self.seed * 3_000_017
                    + self.level * 154_858_63
                    + self.turn_count * 324_528_43
                    + self.wild_magic_surges
                ),
            )
            if destination is None:
                self.log.append("The rebound fizzles — nowhere to scatter.")
                return
            hero.position = destination
            self.visual_effects.snap(hero)
            self.log.append("The blink rebounds — you scatter elsewhere!")
            self._update_fov()
            self._spot_traps()
        elif surge.key == "alarm":
            if not visible:
                self.log.append("The alarm echoes to no one.")
            for enemy in visible:
                enemy.alerted_turns = max(enemy.alerted_turns, 6)
            if visible:
                names = ", ".join(enemy.name for enemy in visible)
                self.log.append(f"{names} snap toward the sound!")
        elif surge.key == "gravity":
            moved = []
            occupied = {
                enemy.position for enemy in self.enemies if enemy.is_alive
            }
            trap_tiles = {trap.position for trap in self.traps}
            for enemy in sorted(
                visible,
                key=lambda e: distance(hero.position, e.position),
            ):
                here = distance(hero.position, enemy.position)
                if here <= 1:
                    continue
                occupied.discard(enemy.position)
                steps = [
                    (enemy.position[0] + dx, enemy.position[1] + dy)
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                ]
                steps = [
                    tile
                    for tile in steps
                    if is_walkable(self.grid, tile[0], tile[1])
                    and distance(hero.position, tile) < here
                    and tile != hero.position
                    and tile != self.stairs
                    and tile not in occupied
                    and tile not in trap_tiles
                ]
                if steps:
                    enemy.position = min(
                        steps,
                        key=lambda tile: (
                            distance(hero.position, tile),
                            tile,
                        ),
                    )
                    moved.append(enemy.name)
                occupied.add(enemy.position)
            self.log.append(
                "Gravity drags "
                + (", ".join(moved) if moved else "no one")
                + " toward you!"
                if moved
                else "The gravity well pulls, but nothing budges."
            )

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

    def hud_chips(self):
        """Buff/debuff chips for the graphical status bar.

        Same facts and order as the HUD effects line (statuses,
        STEADIED, SMOKE); see core/hud_polish.py. Presentation
        only: nothing here is saved or read by a rule.
        """
        return hero_chips(
            self.player.statuses,
            smoke_turns=self.smoke_turns,
            stun_immunity=self.player.stun_immunity,
        )

    def cooldown_states(self):
        """Graphical cooldown pip rows, dash then whirlwind."""
        return [
            cooldown_pips(
                key,
                "Dash" if key == "dash" else "Whirl",
                self._key_text(key),
                remaining=self.ability_cooldown(key),
                total=ability_settings(key).cooldown,
            )
            for key in ABILITY_ORDER
        ]

    def target_forecast(self, target=None):
        """Exact bow-shot forecast for ``target`` (default: selected).

        ``None`` when no shot exists to forecast (no bow, no
        arrows, no living target) — targeting with only bombs
        shows no forecast rather than a made-up number. Mirrors
        ``shoot``: bow damage plus the class bonus against the
        target's effective defense, on-hit status only if the
        target survives.
        """
        if target is None:
            target = self.selected_target
        bow = self.bow()
        if (
            target is None
            or not target.is_alive
            or bow is None
            or self.arrow_count() <= 0
        ):
            return None
        status = status_template(bow.status_on_hit)
        return damage_forecast(
            attack_value=bow.damage + self.class_settings.bow_damage_bonus,
            defense=target.effective_defense,
            hp=target.hp,
            max_hp=target.max_hp,
            status_name=status.name if status is not None else "",
            status_damage=status.damage_per_turn if status else 0,
            status_turns=status.turns_remaining if status else 0,
            target_frozen=get_status(target, "frozen") is not None,
        )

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
        if secret_at_chest(self.secrets, destination) is not None:
            self.log.append(
                f"You cannot {name} onto the chest. "
                "Walk into it to open it — carefully."
            )
            return False
        self.dash_mode = False
        self.cancel_targeting(log=False)
        self.ability_ready_turn["dash"] = ready_turn_for_use(
            "dash", self.turn_count
        ) - self._talent_bonus("swift_cooldowns")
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
        if destination == self.stairs and not self.arena_active:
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
        font = aether_font_at(self.aether_font, destination)
        if font is not None and self.player.is_alive:
            self._step_on_aether_font(font)
        god_shrine = god_shrine_at(self.god_shrine, destination)
        if god_shrine is not None and self.player.is_alive:
            self._step_on_god_shrine(god_shrine)
        if self.player.is_alive:
            self._step_on_seasonal_offering()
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
        self._maybe_open_forge()

        self._maybe_open_campfire()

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
        if self._sanctuary_blocks_attack():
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
        ) - self._talent_bonus("swift_cooldowns")
        self.log.append(f"You unleash {name}!")
        kills: list[tuple[Fighter, int]] = []
        for target in targets:
            hp_before = target.hp
            shield_before = target.shield_hp
            self.log.append(
                resolve_attack(
                    self.player,
                    target,
                    verb="strikes",
                    attacker_dashing=self._dash_i_frames,
                )
            )
            self._note_attack(self.player, target, attacker_is_hero=True)
            if not target.is_alive:
                kills.append(
                    (
                        target,
                        (shield_before - target.shield_hp)
                        + (hp_before - target.hp),
                    )
                )
        self._play(
            "enemy_death"
            if any(not target.is_alive for target in targets)
            else "hit"
        )
        whirlwind_kills = sum(
            1 for target in targets if not target.is_alive
        )
        if whirlwind_kills:
            self.note_achievement_event(
                "best_whirlwind_kills", whirlwind_kills, mode="max"
            )
        # Stormcaller chain lightning: each whirlwind kill is a
        # melee kill, so each arcs once (see _chain_lightning).
        # Arcs resolve after every strike has landed, so an arc
        # can never fell a foe before its own strike resolves.
        for victim, dealt in kills:
            self._chain_lightning(victim, dealt)
        self._check_boss_defeat()
        self._finish_player_turn()
        return True

    def armor_text(self) -> str:
        """HUD armor/defense summary, e.g. 'Chainmail (+2), defense 4'."""
        player = self.player
        forge = (
            f" forge +{player.forge_armor_bonus}"
            if player.forge_armor_bonus
            else ""
        )
        if player.armor_bonus > 0:
            return (
                f"Armor: {player.armor_name} (+{player.armor_bonus})"
                f"{forge}, defense {player.effective_defense}"
            )
        return f"Armor: none{forge}, defense {player.effective_defense}"

    def weapon_text(self) -> str:
        """HUD weapon/attack summary, e.g. 'Sword (+2), attack 10'."""
        player = self.player
        forge = (
            f" forge +{player.forge_weapon_bonus}"
            if player.forge_weapon_bonus
            else ""
        )
        sharpened = (
            f", sharpened +{player.sharpen_bonus}"
            if player.sharpen_bonus

            else ""
        )
        if player.weapon_bonus > 0:
            reach = (
                f", Reach {player.weapon_reach}" if player.weapon_reach > 1 else ""
            )
            return (
                f"Weapon: {player.weapon_name} (+{player.weapon_bonus})"
                f"{reach}{forge}{sharpened}, attack {player.effective_attack}"
            )
        return f"Weapon: none{forge}{sharpened}, attack {player.effective_attack}"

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
        if not self.coop:
            self.turn_count += 1
        self._tick_hero_statuses()
        if not self.player.is_alive:
            self._announce_death()
            if self.coop and not self.party_defeated:
                self._complete_hero_action()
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
            # Dart killed the recovering hero; partner may fight on.
            if self.coop and not self.party_defeated:
                self._complete_hero_action()
            return True
        if self.coop:
            self._complete_hero_action()
        else:
            self._enemy_turns()
        return True

    def bow(self) -> Item | None:
        """The carried ranged weapon, if any (the hero starts with one)."""
        templates = load_item_templates()
        for key, count in self.inventory.items():
            template = templates.get(key, {})
            if count > 0 and template.get("kind") == "weapon":
                bow = item_from_template(
                    key, template, self.player.position
                )
                bow.range += self._talent_bonus("longshot")
                return bow
        return None

    def use_potion(self) -> None:
        """Drink the weakest carried potion; costs a turn.

        Potions also cure poison, so drinking one is the answer to a
        slime's bite even at full health. On a Dry Run daily the
        attempt is refused for free and the potion is kept.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        if (
            self.daily_modifier is not None
            and self.daily_modifier.potions_blocked
        ):
            # Dry Run: blocked before anything is spent, and the
            # attempt costs no turn (like having no potion).
            self.log.append(
                "Dry Run: healing potions cannot be drunk today."
            )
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
        self._potions_used_this_floor = True
        self.cancel_targeting(log=False)
        self.inventory[key] -= 1
        item = item_from_template(key, templates[key], self.player.position)
        relic = self.relic
        if (
            relic is not None
            and relic.potion_heal_delta
            and item.heal < 999
        ):
            item.heal = max(1, item.heal + relic.potion_heal_delta)
        if self.patron is not None and self.patron.potion_heal_delta:
            # Morvain's bane: derived at drink time, never saved.
            item.heal = max(
                1, item.heal + self.patron.potion_heal_delta
            )
        if self.floor_curse is not None:
            # Thirst (core/cursed_floors.py): a fraction of the
            # final heal, derived at drink time like the deltas
            # above, so the curse never touches the saved item.
            item.heal = cursed_potion_heal(item.heal, self.floor_curse)
        if self.ascension:
            # Bitter Draughts (ascension tier 6): the same kind of
            # drink-time fraction, stacking with Thirst's; tier 0
            # through 5 leave the heal untouched.
            item.heal = ascension_potion_heal(item.heal, self.ascension)
        # One application: heal/cure plus any granted status
        # (a crafted sunblood tonic also grants regeneration).
        self.log.append(
            use_item(
                self.player,
                item,
                granted_status=(
                    status_template(item.grants_status)
                    if item.grants_status
                    else None
                ),
            )
        )
        self.mark_hint_seen(HINT_POTION)
        if self.has_talent("field_medic"):
            extra = min(4, self.player.max_hp - self.player.hp)
            if extra:
                self.player.hp += extra
                self.log.append(
                    f"Field Medic adds {extra} HP."
                )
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
        self._potions_used_this_floor = True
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

    def use_antidote(self) -> None:
        """Drink an antidote (O): cure poison only; costs a turn.

        Kept separate from Q so curing never spends a healing
        potion. With no poison to cure it is not spent (like a
        shrine at full health), so a stray keypress wastes nothing.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        if self.antidote_count() <= 0:
            self.log.append("You have no antidotes left.")
            return
        if get_status(self.player, "poison") is None:
            self.log.append("You are not poisoned; the antidote stays corked.")
            return
        template = load_item_templates().get("antidote")
        if template is None:
            self.log.append("You have no antidotes left.")
            return
        self.cancel_targeting(log=False)
        self.inventory["antidote"] -= 1
        item = item_from_template("antidote", template, self.player.position)
        self.log.append(use_item(self.player, item))
        self._play("potion")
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
        if bow is None:
            return []
        relic = self.relic
        attack_range = bow.range + (
            relic.bow_range_delta if relic is not None else 0
        )
        return self._legal_targets(max(1, attack_range))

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
        can_shoot = bow is not None and self.total_arrow_count() > 0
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
        forecast = self.target_forecast(selected)
        forecast_text = f" {forecast.text}." if forecast else ""
        self.log.append(
            f"Targeting {selected.name} ({shot_range:.1f} tiles, "
            f"HP {selected.hp}/{selected.max_hp}).{forecast_text} "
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
        if self._sanctuary_blocks_attack():
            return
        bow = self.bow()
        if bow is None:
            self.cancel_targeting(log=False)
            self.log.append("You have no bow.")
            return
        if self.total_arrow_count() <= 0:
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
        # Coated arrows are spent first: venom instead of the
        # bow's usual poison, at -1 direct damage (the trade is
        # logged so it is never a silent number change).
        coated = self.poison_arrow_count() > 0
        if coated:
            self.inventory["poison_arrows"] -= 1
            self.log.append(
                "You loose a poison arrow "
                f"(-{POISON_ARROW_DAMAGE_PENALTY} damage, venom)."
            )
        else:
            self.inventory["arrows"] -= 1
        hp_before = target.hp
        shield_before = target.shield_hp
        self.log.append(
            resolve_attack(
                self.player,
                target,
                damage_value=max(
                    1,
                    bow.damage
                    + self.class_settings.bow_damage_bonus
                    + self._talent_bonus("deadeye")
                    + self.player.arrow_bonus
                    + (
                        self.relic.bow_damage_delta
                        if self.relic is not None
                        else 0
                    )
                    + (self.patron.bow_damage_delta if self.patron else 0)
                    - (POISON_ARROW_DAMAGE_PENALTY if coated else 0),
                ),
                status_effect=status_template(
                    "venom" if coated else bow.status_on_hit
                ),
                verb="shoots",
            )
        )
        self._note_attack(self.player, target, attacker_is_hero=True)
        self._play("enemy_death" if not target.is_alive else "shoot")
        if not target.is_alive:
            # Stormcaller chain lightning: a bow kill arcs too
            # (see _chain_lightning).
            self._chain_lightning(
                target,
                (shield_before - target.shield_hp)
                + (hp_before - target.hp),
            )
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
        if self._sanctuary_blocks_attack():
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
        self.inventory[bomb.key] -= 1
        template = status_template(bomb.status_on_hit)
        messages = [
            apply_status(target, template) if template else None
        ]
        if bomb.secondary_status_on_hit:
            # Crafted tempest bomb: the second status lands too
            # (a steadied target shakes both off, bomb still spent).
            secondary = status_template(bomb.secondary_status_on_hit)
            messages.append(
                apply_status(target, secondary) if secondary else None
            )
        if any(m and "shakes off" not in m for m in messages):
            target.aiming = False
        detail = " ".join(m for m in messages if m)
        self.log.append(
            f"You throw a {bomb.name} at {target.name}. {detail}".strip()
        )
        self._play("stun")
        self._finish_player_turn()

    def wait(self) -> None:
        """Wait one turn (Space) — useful to let poison work or lure foes.

        Waiting on a ready campfire reopens its choice overlay
        instead (free), so declining with Esc is never final.
        Waiting on a ready god shrine reopens its patron choice
        instead (free), so declining never strands the offer.
        Waiting on an unspent Aether Font channels it (see
        _channel_aether_font); that wait is a real turn.
        """
        if not self.player.is_alive or self._resolve_stunned_turn():
            return
        campfire = campfire_at(self.campfires, self.player.position)
        if campfire is not None and not campfire.spent:
            self.overlay = "campfire"
            return
        shrine = god_shrine_at(self.god_shrine, self.player.position)
        if shrine is not None and not shrine.spent:
            self._step_on_god_shrine(shrine)
            return
        font = aether_font_at(self.aether_font, self.player.position)
        if font is not None and not font.spent:
            self._channel_aether_font(font)
            return
        self.cancel_targeting(log=False)
        self.log.append(
            f"{self.active_label} waits." if self.coop else "You wait."
        )
        self._finish_player_turn()
        self._maybe_open_forge()

    def _channel_aether_font(self, font: AetherFont) -> None:
        """Spend this turn channeling the Aether Font under the hero.

        One wait on the font is one channel turn: progress rises,
        the turn resolves as normal (foes act — the risk), and
        _resolve_font_channel then judges the turn: damage taken
        breaks the channel, a full count grants the boon. The
        ``_font_channel_turn`` flag tells _finish_player_turn this
        spend is a channel turn, so its any-other-action reset
        leaves the progress alone. Damage taken *between* channel
        turns (in co-op the foes act after both heroes, past the
        resolve below) is caught here against the HP recorded
        when the last channel turn resolved.
        """
        self.cancel_targeting(log=False)
        if (
            self.font_channel > 0
            and self._font_channel_hp is not None
            and self.player.hp < self._font_channel_hp
        ):
            self.font_channel = 0
            self.log.append(
                "Pain shatters the channel — the Font's gift "
                "slips away. It stays ready; channel again when "
                "the way is safe."
            )
            self._play("hurt")
        self._font_channel_hero = self.active_player
        hp_before = self.player.hp
        self.font_channel = min(
            font.channel_turns, self.font_channel + 1
        )
        self.log.append(
            f"You channel the {font.name} "
            f"({self.font_channel}/{font.channel_turns})."
        )
        self._font_channel_turn = True
        self._finish_player_turn()
        self._resolve_font_channel(font, hp_before)
        self._maybe_open_forge()

    def _resolve_font_channel(
        self, font: AetherFont, hp_before: int
    ) -> None:
        """Judge a resolved channel turn: broken, held, or granted.

        Net HP loss across the turn — a blow, a trap, a poison
        tick — breaks the channel and the progress is lost (a
        regeneration tick that fully covers a blow leaves the
        channel intact; the font reads the hero's state, not the
        blow). Reaching the full count grants the boon exactly
        once and spends the font. Either way the hero's HP is
        recorded for the between-turns check in
        _channel_aether_font.
        """
        if not self.player.is_alive:
            self.font_channel = 0
            self._font_channel_hp = None
            return
        if self.player.hp < hp_before:
            self.font_channel = 0
            self._font_channel_hp = None
            self.log.append(
                "Pain shatters the channel — the Font's gift "
                "slips away. It stays ready; channel again when "
                "the way is safe."
            )
            self._play("hurt")
            return
        if self.font_channel >= font.channel_turns:
            summary = apply_font_boon(font, self.player)
            self.font_channel = 0
            self._font_channel_hp = None
            if summary is not None:
                self.run_stats.fonts_channeled += 1
                self.log.append(
                    f"The {font.name} answers: {summary}. "
                    "The Font goes still."
                )
                self._play("shrine")
            return
        self._font_channel_hp = self.player.hp

    def _step_on_aether_font(self, font: AetherFont) -> None:
        """Log what the font under the hero is, on stepping onto it.

        Stepping on never starts or spends anything — channeling
        is waiting, deliberately — so this is only the hint that
        teaches the verb, mirroring the shrine step-on logs.
        """
        if not self.player.is_alive:
            return
        if font.spent:
            self.log.append(f"The {font.name} is spent and still.")
            return
        self.log.append(
            f"You step onto the {font.name}. Wait here to channel "
            f"it ({font.channel_turns} turns) for {boon_summary(font)} "
            "— but a blow taken breaks the channel."
        )

    # -- touch / mouse controls ------------------------------------------
    #
    # Pointer play mirrors keyboard play exactly: a tap spends the
    # same turns the equivalent keys would (bump-attack, potion,
    # bow, wait, descend), overlays/inspect stay free, and
    # click-to-move walks one tile per enemy phase along explored
    # floor only (core/touch.py), interrupting when new danger
    # appears. Nothing here is saved; keyboard input cancels a
    # queued walk (see handle_key).

    def cancel_touch_path(self, *, log: bool = False) -> bool:
        """Drop any queued click-to-move walk. Free; no turn spent."""
        had_path = bool(self.touch_path)
        self.touch_path = []
        self.touch_destination = None
        self._touch_attack_target = None
        self._touch_seen_enemy_ids = set()
        if had_path and log:
            self.log.append("You stop.")
        return had_path

    def touch_button_states(self) -> list[tuple[str, str, bool]]:
        """(action, label, enabled) per on-screen button, for draw.

        Labels carry counts so a touch player sees potion/arrow
        stock without opening the inventory; disabled buttons are
        dimmed in draw and tapping one explains itself in the log
        through the same action the keyboard would take.
        """
        return [
            (
                "potion",
                f"Potion {self.potion_count()}",
                self.potion_count() > 0,
            ),
            (
                "bow",
                f"Bow {self.arrow_count()}",
                self.arrow_count() > 0 and bool(self.bow_targets()),
            ),
            ("wait", "Wait", self.player.is_alive),
            ("inspect", "Inspect", bool(self.visible_enemies())),
            (
                "descend",
                "Descend",
                self.player.position == self.stairs,
            ),
        ]

    def _touch_blocked_tiles(self) -> set[tuple[int, int]]:
        """Tiles click-to-move routes around: spotted traps and
        visible enemies. Unspotted traps are not known, so they
        cannot be routed around (stepping on one interrupts the
        walk via the damage check); unseen enemies likewise."""
        blocked = {
            trap.position
            for trap in self.traps
            if trap.revealed and not trap.triggered
        }
        blocked.update(
            enemy.position for enemy in self.visible_enemies()
        )
        return blocked

    def _queue_touch_path(
        self,
        destination: tuple[int, int],
        *,
        attack_target: Fighter | None = None,
    ) -> bool:
        """Queue an auto-walk to an explored tile; False if no route."""
        walkable = {
            (x, y)
            for y, row in enumerate(self.grid)
            for x, tile in enumerate(row)
            if tile == FLOOR
        }
        # A locked door is WALL in the grid; tapping it paths to
        # beside it so the next tap unlocks (or reports no key).
        door = door_at(self.doors, destination)
        if door is not None and door.locked:
            walkable.add(destination)
        path = explored_path(
            self.player.position,
            destination,
            explored=self.explored,
            walkable=walkable,
            blocked=self._touch_blocked_tiles(),
        )
        if len(path) < 2:
            return False
        self.touch_path = path[1:]
        self.touch_destination = destination
        self._touch_attack_target = attack_target
        self._touch_seen_enemy_ids = {
            id(enemy) for enemy in self.visible_enemies()
        }
        self._touch_next_step_ms = 0
        return True

    def advance_touch_path(self, now_ms: int) -> bool:
        """Take one queued auto-walk step when due; True if stepped.

        Called every frame by the main loop (and directly by
        tests). Interrupts — clearing the queue — when the hero
        dies, an overlay/menu opens, a newly-seen enemy appears,
        the hero takes damage, the next tile is no longer free, or
        an attack target moves/dies. Arriving beside a tapped
        enemy bump-attacks it once, exactly like a movement key.
        """
        if not self.touch_path:
            return False
        if (
            not self.player.is_alive
            or self.overlay is not None
            or self.choosing_difficulty
            or self.dash_mode
        ):
            self.cancel_touch_path()
            return False
        if now_ms < self._touch_next_step_ms:
            return False
        new_enemies = [
            enemy
            for enemy in self.visible_enemies()
            if id(enemy) not in self._touch_seen_enemy_ids
        ]
        if new_enemies:
            self.cancel_touch_path()
            self.log.append(
                f"You stop — {new_enemies[0].name} in sight."
            )
            return False
        target = self._touch_attack_target
        if target is not None and (
            not target.is_alive
            or target.position not in self.visible
        ):
            self.cancel_touch_path()
            return False
        step = self.touch_path[0]
        dx = step[0] - self.player.position[0]
        dy = step[1] - self.player.position[1]
        if abs(dx) + abs(dy) != 1 or self.enemy_at(step) is not None:
            self.cancel_touch_path()
            return False
        hp_before = self.player.hp
        turn_before = self.turn_count
        self.touch_path = self.touch_path[1:]
        self.player_move(dx, dy)
        self._touch_next_step_ms = now_ms + TOUCH_STEP_INTERVAL_MS
        if self.turn_count == turn_before:
            # Blocked without spending a turn (wall/door): stop
            # rather than retry the same step every frame.
            self.cancel_touch_path()
            return False
        if not self.player.is_alive or self.player.hp < hp_before:
            self.cancel_touch_path()
            return True
        if not self.touch_path:
            destination = self.touch_destination
            attack = self._touch_attack_target
            self.cancel_touch_path()
            if (
                attack is not None
                and attack.is_alive
                and attack.position in self.visible
                and abs(attack.position[0] - self.player.position[0])
                + abs(attack.position[1] - self.player.position[1])
                == 1
            ):
                self.player_move(
                    attack.position[0] - self.player.position[0],
                    attack.position[1] - self.player.position[1],
                )
            elif destination is not None and destination == self.stairs:
                self.log.append(
                    "Tap Descend (or press "
                    f"{self._key_text('descend', limit=1)}) to go down."
                )
        return True

    def _touch_button(self, action: str) -> bool:
        """Run one on-screen button; same rules as its key."""
        self.cancel_touch_path()
        if action == "potion":
            self.use_potion()
        elif action == "bow":
            self.shoot()
        elif action == "wait":
            self.wait()
        elif action == "inspect":
            if self.overlay == "inspect":
                self.cycle_inspect()
            else:
                self.toggle_overlay("inspect")
        elif action == "descend":
            self.descend()
        else:
            return False
        return True

    def _touch_menu(self, x: int, y: int) -> bool:
        """Tap a class/difficulty row on the run-start menu."""
        if self.entering_seed:
            return False
        lines = self.difficulty_menu_lines()
        class_start = 2 + (1 if self.seed_message else 0)
        difficulty_start = class_start + len(HERO_CLASS_ORDER)
        selected_row = class_start + HERO_CLASS_ORDER.index(
            self.hero_class
        )
        # Reproduce menu_render's wrapping so tap rows match the
        # drawn rows at both text sizes; without a font (headless
        # construction) every line is one visual row.
        visual: list[int] = []
        spans: dict[int, int] = {}
        try:
            font = pygame.font.SysFont(
                None, 24 if self.large_text else 20,
                bold=self.large_text,
            )
            bold = pygame.font.SysFont(
                None, 24 if self.large_text else 20, bold=True
            )
            max_width = text_max_width(self.large_text)
            for index, line in enumerate(lines):
                row_font = bold if index in (0, selected_row) else font

                def measure(
                    text: str, _font: pygame.font.Font = row_font
                ) -> int:
                    return _font.size(text)[0]

                rows = wrap_line(line, max_width, measure)
                spans[index] = len(rows)
                visual.extend([index] * len(rows))
        except pygame.error:
            spans = {index: 1 for index in range(len(lines))}
            visual = list(range(len(lines)))
        layout = menu_layout(
            GRID_WIDTH * TILE_SIZE,
            GRID_HEIGHT * TILE_SIZE,
            len(visual),
            large_text=self.large_text,
        )
        visual_start: dict[int, int] = {}
        for visual_index, index in enumerate(visual):
            visual_start.setdefault(index, visual_index)
        for index in range(class_start, difficulty_start):
            rect = row_rect(layout, visual_start[index], spans[index])
            if rect[0] <= x < rect[0] + rect[2] and (
                rect[1] <= y < rect[1] + rect[3]
            ):
                return self.choose_hero_class(
                    HERO_CLASS_ORDER[index - class_start]
                )
        for index in range(
            difficulty_start, difficulty_start + len(DIFFICULTY_ORDER)
        ):
            rect = row_rect(layout, visual_start[index], spans[index])
            if rect[0] <= x < rect[0] + rect[2] and (
                rect[1] <= y < rect[1] + rect[3]
            ):
                return self.choose_difficulty(
                    DIFFICULTY_ORDER[index - difficulty_start]
                )
        return False

    def handle_pointer(
        self, x: int, y: int, *, button: int = 1
    ) -> bool:
        """Dispatch one mouse click / touch tap; True if it acted.

        Left tap: on-screen button, menu row, adjacent enemy
        (bump-attack), visible enemy in bow range (select it as
        the bow target — a second tap on the selected target
        shoots, like the shoot key), farther visible enemy
        (walk up and attack), explored
        floor/stairs/loot (click-to-move), own tile (wait), locked
        door beside the hero (unlock attempt). Right tap: inspect
        a visible enemy, otherwise cancel walk/targeting. Taps on
        unexplored tiles, walls, and the HUD do nothing and spend
        no turn — pointer play can never reveal unseen layout.
        While an overlay is open any tap closes it (free), like
        Esc; the lore intro likewise skips on tap.
        """
        if button not in (1, 3):
            return False
        if self.overlay is not None:
            self.close_overlay()
            return True
        if self.choosing_difficulty:
            if button != 1:
                return False
            return self._touch_menu(x, y)
        if self.dismiss_run_summary():
            # A tap dismisses the run summary and is consumed by
            # it, like a tap on an open overlay.
            return True
        if not self.player.is_alive:
            return False
        board_width = GRID_WIDTH * TILE_SIZE
        board_height = GRID_HEIGHT * TILE_SIZE
        if button == 1:
            action = button_at(
                x, y, board_width=board_width, board_height=board_height
            )
            if action is not None:
                return self._touch_button(action)
        tile = tile_at_pixel(
            x,
            y,
            tile_size=TILE_SIZE,
            grid_width=GRID_WIDTH,
            grid_height=GRID_HEIGHT,
        )
        if tile is None:
            return False
        if button == 3:
            enemy = self.enemy_at(tile)
            if (
                enemy is not None
                and enemy.position in self.visible
            ):
                self.cancel_touch_path()
                self.inspected = enemy
                self.overlay = "inspect"
                return True
            cancelled = self.cancel_touch_path(log=True)
            return self.cancel_targeting() or cancelled
        if self.dash_mode:
            # A tap cannot aim a dash; cancel it like Esc would.
            return self.cancel_dash()
        enemy = self.enemy_at(tile)
        if enemy is not None and enemy.position in self.visible:
            self.cancel_touch_path()
            dx = tile[0] - self.player.position[0]
            dy = tile[1] - self.player.position[1]
            action = enemy_click_action(
                adjacent=abs(dx) + abs(dy) == 1,
                in_bow_targets=(
                    self.bow() is not None
                    and self.arrow_count() > 0
                    and enemy in self.bow_targets()
                ),
                targeting=self.targeting_mode,
                already_selected=self.selected_target is enemy,
            )
            if action == "bump_attack":
                self.player_move(dx, dy)
                return True
            if action == "select_target":
                # Explicit targeting, like Tab: selecting is free
                # and never fires; the shot needs a second click
                # on the selected target or the shoot key/button.
                self.targeting_mode = True
                self.selected_target = enemy
                shot_range = distance(
                    self.player.position, enemy.position
                )
                self.log.append(
                    f"Targeting {enemy.name} ({shot_range:.1f} "
                    f"tiles, HP {enemy.hp}/{enemy.max_hp}). Click "
                    f"it again or press "
                    f"{self._key_text('shoot')} to shoot, "
                    f"{self._key_text('cancel')} cancels."
                )
                self._play("target")
                return True
            if action == "confirm_shot":
                self.shoot()
                return True
            if self._queue_touch_path(tile, attack_target=enemy):
                self.log.append(f"You move to attack {enemy.name}.")
                return True
            self.log.append(f"No explored path to {enemy.name}.")
            return False
        if tile == self.player.position:
            if self.cancel_touch_path(log=True):
                return True
            self.wait()
            return True
        door = door_at(self.doors, tile)
        if door is not None and door.locked:
            dx = tile[0] - self.player.position[0]
            dy = tile[1] - self.player.position[1]
            if abs(dx) + abs(dy) == 1:
                self.cancel_touch_path()
                self.player_move(dx, dy)
                return True
            if tile in self.explored and self._queue_touch_path(tile):
                self.log.append("You move to the locked door.")
                return True
            return False
        if tile not in self.explored or not is_walkable(
            self.grid, tile[0], tile[1]
        ):
            return False
        if self._queue_touch_path(tile):
            return True
        self.log.append("No explored path there.")
        return False

    def enemy_at(self, position: tuple[int, int]) -> Fighter | None:
        for enemy in self.enemies:
            if enemy.is_alive and enemy.position == position:
                return enemy
        return None

    def _reach_target(self, dx: int, dy: int) -> Fighter | None:
        """The enemy a reach weapon strikes two tiles away, or None.

        Reach is cardinal only, and the tile in between must be
        passable with nothing in the way: a wall or a closed door
        blocks the strike, and an enemy in between is simply the
        ordinary bump target (the caller checks it first). The
        reach comes from the hero's equipped weapon
        (``weapon_reach``); enemies never carry it, so reach is
        hero-only by construction.
        """
        if self.player.weapon_reach < 2:
            return None
        if (dx == 0) == (dy == 0):
            return None  # diagonal or zero step: no reach strike
        mid = (self.player.position[0] + dx, self.player.position[1] + dy)
        if not is_walkable(self.grid, mid[0], mid[1]):
            return None
        if self.enemy_at(mid) is not None:
            return None
        far = (mid[0] + dx, mid[1] + dy)
        return self.enemy_at(far)

    def player_move(self, dx: int, dy: int) -> None:
        """Move the hero one tile, or bump-attack an enemy in the way."""
        if self.victory_pending or self.run_finished:
            return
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
            self._hint_at_run_start = False
            self.mark_hint_seen(HINT_MOVE_ATTACK)
            self.cancel_targeting(log=False)
            self.player.position = target
            self.log.append(
                "You unlock the door with a brass key and step through."
            )
            self._play_footstep()
            self._play("pickup")
            self._pick_up_items()
            self._update_fov()
            self._spot_traps()
            self._finish_player_turn()
            return
        secret = secret_at_door(self.secrets, target)
        if secret is not None and not secret.opened:
            # Bumping a fake wall: it grinds open and the hero
            # steps through, spending the turn like unlocking a
            # door. An ordinary wall bump still spends nothing.
            was_revealed = secret.revealed
            open_secret_door(self.grid, secret)
            if not was_revealed:
                # Bumping an unspotted fake wall is the discovery;
                # a door already revealed by inspecting was
                # counted when its cracks were found.
                self.run_stats.secrets_found += 1
            self.cancel_targeting(log=False)
            self.player.position = target
            self.log.append(
                self.t("secret.open_known")
                if was_revealed
                else self.t("secret.open_new")
            )
            self._play("pickup")
            self.visual_effects.queue_burst("pickup", target)
            self._pick_up_items()
            self._update_fov()
            self._spot_traps()
            self._finish_player_turn()
            return
        vault = sealed_vault_at_door(self.sealed_vault, target)
        if vault is not None and not vault.opened:
            # Bumping the sealed door breaks the seal and the hero
            # steps through, spending the turn like unlocking a
            # door. The seal is no lock — the elite guardian
            # inside is the price of the chest beyond it.
            open_sealed_vault(self.grid, vault)
            self.run_stats.vaults_opened += 1
            self.cancel_targeting(log=False)
            self.player.position = target
            self.log.append(
                "You break the vault's seal and step inside. "
                "An elite guardian watches the chest!"
            )
            self._play("pickup")
            self.visual_effects.queue_burst("pickup", target)
            self._pick_up_items()
            self._update_fov()
            self._spot_traps()
            self._finish_player_turn()
            return
        chest_secret = secret_at_chest(self.secrets, target)
        if chest_secret is not None:
            self._open_chest(chest_secret)
            return
        if self.merchant is not None and target == self.merchant.position:
            # Bumping the merchant opens the shop; no turn spent,
            # like bumping a wall but friendlier.
            self.cancel_targeting(log=False)
            self.open_shop()
            return


        npc = npc_at(self.npcs, target)
        if npc is not None:
            # Friendly: bumping a wanderer talks instead of
            # attacking, and like a wall bump it spends no turn.
            self.talk_to_npc(npc)

            return
        enemy = self.enemy_at(target)
        reach_strike = False
        if enemy is None:
            # Spear reach: bump toward an enemy two tiles away and
            # the strike lands in place, through the same melee
            # funnel as an adjacent bump (affixes, lifesteal, and
            # chain lightning all treat it as the melee hit it is).
            reach_enemy = self._reach_target(dx, dy)
            if reach_enemy is not None:
                enemy = reach_enemy
                reach_strike = True
        if enemy is not None:
            self._hint_at_run_start = False
            self.mark_hint_seen(HINT_MOVE_ATTACK)
            if self._sanctuary_blocks_attack():
                return
            self.cancel_targeting(log=False)
            bonus = (
                self.class_settings.first_strike_bonus
                if self.first_strike_ready
                else 0
            )
            hp_before = enemy.hp
            shield_before = enemy.shield_hp
            message = resolve_attack(
                self.player,
                enemy,
                bonus_damage=bonus,
                attacker_dashing=self._dash_i_frames,
            )
            if reach_strike:
                message = f"Reach strike! {message}"
            if bonus:
                self.first_strike_ready = False
                message = f"First strike! {message}"
                if not enemy.is_alive and not self.tutorial_active:
                    self._note_class_quest_kill()
            self.log.append(message)
            self._note_attack(self.player, enemy, attacker_is_hero=True)
            self._play("enemy_death" if not enemy.is_alive else "hit")
            if not enemy.is_alive:
                # Stormcaller chain lightning: a melee kill arcs
                # (see _chain_lightning). The hit's damage is what
                # got through defense, shield absorb included.
                self._chain_lightning(
                    enemy,
                    (shield_before - enemy.shield_hp)
                    + (hp_before - enemy.hp),
                )
            if not enemy.is_alive and self.player.weapon_lifesteal > 0:
                # Lifesteal (enchanted melee weapon): heal on a
                # melee kill only — bow kills, poison ticks, and
                # thorns kills never feed it.
                healed = min(
                    self.player.weapon_lifesteal,
                    self.player.max_hp - self.player.hp,
                )
                if healed > 0:
                    self.player.hp += healed
                    self.log.append(
                        f"Your {self.player.weapon_name} drinks deep: "
                        f"+{healed} HP."
                    )
            self._check_boss_defeat()
            self._tutorial_advance("attack")
        elif is_walkable(self.grid, target[0], target[1]):
            self._hint_at_run_start = False
            self.mark_hint_seen(HINT_MOVE_ATTACK)
            self.cancel_targeting(log=False)
            self.player.position = target
            if (
                self._relic_declined is not None
                and self._relic_declined[1] != target
            ):
                self._relic_declined = None
            self._tutorial_advance("move")
            self._play_footstep()
            self._step_on_biome_feature(dx, dy)
            target = self.player.position
            if target == self.stairs and not self.arena_active:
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
            font = aether_font_at(self.aether_font, target)
            if font is not None:
                # Stepping onto a font only hints (see
                # _step_on_aether_font); channeling is waiting.
                self._step_on_aether_font(font)
            god_shrine = god_shrine_at(self.god_shrine, target)
            if god_shrine is not None and self.player.is_alive:
                self._step_on_god_shrine(god_shrine)
            if self.player.is_alive:
                self._step_on_seasonal_offering()
        else:
            return  # Bumped into a wall: no turn is spent.
        if not self.player.is_alive:
            # A lethal trap ends the hero on the spot: no pickup, no
            # status tick. Solo, enemies get no free turn; in co-op
            # the partner still acts (both must fall to lose).
            if not self.coop:
                self.turn_count += 1
            self._update_fov()
            self._announce_death()
            if self.coop and not self.party_defeated:
                self._complete_hero_action()
            return
        self._pick_up_items()
        self._update_fov()
        self._spot_traps()
        self._note_secret_hint()
        self._finish_player_turn()
        self._maybe_open_forge()
        self._maybe_open_campfire()

    def _secret_blocked_tiles(self, *, chamber: bool) -> list[tuple[int, int]]:
        """Tiles blink/teleport must never land the hero on.

        The chest always (landing on it would skip the gamble);
        the whole chamber too while its door is shut, so a
        teleport trap can never dump the hero into a secret room
        they have not found.
        """
        tiles: list[tuple[int, int]] = []
        for secret in self.secrets:
            tiles.append(secret.chest)
            if chamber and not secret.opened:
                tiles.append(secret.door)
                tiles.extend(secret.tiles)
        vault = self.sealed_vault
        if vault is not None:
            # Same rules: never teleport onto the chest (it would
            # skip the guardian), and never into a sealed chamber.
            tiles.append(vault.chest)
            if chamber and not vault.opened:
                tiles.append(vault.door)
                tiles.extend(vault.tiles)
        return tiles

    def _note_secret_hint(self) -> None:
        """One draft clue when the hero first nears a fake wall.

        Names no tile: the search (bump walls, or inspect beside
        one) is still the player's. Once per secret, saved.
        """
        for secret in self.secrets:
            if secret.revealed or secret.hinted:
                continue
            if (
                abs(secret.door[0] - self.player.position[0])
                + abs(secret.door[1] - self.player.position[1])
                == 1
            ):
                secret.hinted = True
                self.log.append(self.t("secret.hint"))

    def _open_chest(self, secret: SecretRoom) -> None:
        """Bump-open a secret-room chest: cache loot or a mimic.

        Spending the turn is the gamble: a real cache spills its
        loot onto the chamber floor to pick up, a mimic wakes in
        place and gets its enemy turn like anything else.
        """
        secret.chest_opened = True
        self.cancel_targeting(log=False)
        if secret.mimic:
            settings = difficulty_settings(self.difficulty)
            stats = mimic_stats(
                self.level,
                settings.enemy_hp_bonus(self.level),
                settings.enemy_attack_bonus(self.level),
            )
            mimic = Fighter(
                position=secret.chest,
                key="mimic",
                elite_drop=cache_loot_keys(self.level)[0],
                **stats,
            )
            self.enemies.append(mimic)
            self.log.append(self.t("secret.mimic"))
            self._play("hit")
            self.visual_effects.queue_burst("hit", secret.chest)
        else:
            templates = load_item_templates()
            names = []
            for key in cache_loot_keys(self.level):
                template = templates.get(key)
                if template is None:
                    continue
                item = item_from_template(key, template, secret.chest)
                self.items.append(item)
                names.append(item.name)
            self.log.append(
                self.t(
                    "secret.cache",
                    loot=(
                        " and ".join(names)
                        if names
                        else self.t("secret.cache_empty")
                    ),
                )
            )
            self._play("pickup")
            self.visual_effects.queue_burst("pickup", secret.chest)
        self._update_fov()
        self._finish_player_turn()

    def _step_on_biome_feature(self, dx: int, dy: int) -> None:
        """Ice slide / rift blink / vent warning for a stepped tile.

        Only the tile the hero ends on counts: sliding onto a trap
        or shrine springs/uses it (handled by the caller at the
        final position), and a rift landing never re-triggers.
        """
        feature = feature_at(self.biome_features, self.player.position)
        if feature is None:
            return
        if feature.kind == "slick_ice":
            beyond = (
                self.player.position[0] + dx,
                self.player.position[1] + dy,
            )
            if (
                is_walkable(self.grid, beyond[0], beyond[1])
                and self.enemy_at(beyond) is None
            ):
                self.player.position = beyond
                self.log.append("You slide across the slick ice!")
            else:
                self.log.append(
                    "You skid to a stop on the slick ice."
                )
            return
        if feature.kind == "aether_rift":
            twin = rift_pair(self.biome_features, feature)
            if twin is None:
                self.log.append(
                    "The aether rift sputters — it has no twin."
                )
            elif self.enemy_at(twin.position) is not None:
                self.log.append(
                    "The aether rift fizzles — something stands "
                    "at its twin."
                )
            else:
                self.player.position = twin.position
                self.visual_effects.snap(self.player)
                self.log.append(
                    "You step into the aether rift — the world "
                    "lurches and you emerge at its twin!"
                )
                self._play("descend")
            return
        if feature.kind == "lava_vent" and self.vent_warning:
            self.log.append(
                "The lava vent rumbles underfoot — it erupts "
                "after your next action! Step off!"
            )
            self._play("aim")
        elif feature.kind == "moss_patch" and not feature.spent:
            self.log.append(
                "Regen moss cushions your step "
                f"({feature.charges} heals left in this patch)."
            )

    def _resolve_biome_features(self) -> None:
        """Turn-end moss heal and lava-vent cycle, before enemies act.

        Runs at the head of the enemy phase, so every turn-spending
        action (move, wait, item, even a lost stunned turn) counts
        exactly once; free actions never reach here. Descending
        leaves the floor instead, so escaping down the stairs on
        the warning turn is legal counterplay.
        """
        if not self.player.is_alive or not self.biome_features:
            return
        feature = feature_at(self.biome_features, self.player.position)
        if (
            feature is not None
            and feature.kind == "moss_patch"
            and not feature.spent
            and self.player.hp < self.player.max_hp
        ):
            healed = min(
                MOSS_HEAL, self.player.max_hp - self.player.hp
            )
            self.player.hp += healed
            feature.charges -= 1
            self.log.append(
                f"The regen moss soothes you (+{healed} HP)"
                + (
                    "; the patch withers."
                    if feature.spent
                    else "."
                )
            )
            self._play("shrine")
        vents = {
            f.position
            for f in self.biome_features
            if f.kind == "lava_vent"
        }
        if not vents:
            return
        if self.vent_timer > 0:
            self.vent_timer -= 1
            return
        self.vent_timer = VENT_CYCLE_TURNS - 1
        self.log.append("The lava vents erupt!")
        victims = [
            fighter
            for fighter in [self.player, *self.enemies]
            if fighter.is_alive and fighter.position in vents
        ]
        for fighter in victims:
            fighter.hp = max(0, fighter.hp - VENT_DAMAGE)
            who = "You are" if fighter is self.player else (
                f"{fighter.name} is"
            )
            self.log.append(
                f"{who} caught in the eruption "
                f"({VENT_DAMAGE} damage)!"
            )
            if fighter.is_alive:
                self.log.extend(break_on_damage(fighter))
        if any(v is self.player for v in victims):
            self._play("player_hurt")
        elif victims:
            self._play("hit")


    def _note_class_quest_kill(self) -> None:
        """Count a first-strike kill toward the class quest.

        Exactly-once by construction: called only on the killing
        bump-attack that spent the floor's first strike, and
        progress caps at the goal, so the blink-scroll reward is
        granted once. Classes without a quest never reach here
        (their first-strike bonus is 0).
        """
        goal = self.class_settings.quest_goal
        if goal <= 0 or self.class_quest_progress >= goal:
            return
        self.class_quest_progress += 1
        if self.class_quest_progress >= goal:
            self.inventory["blink_scroll"] = (
                self.inventory.get("blink_scroll", 0) + 1
            )
            self.log.append(
                f"Class quest complete — "
                f"{self.class_settings.quest_text}. "
                "You gain a Blink Scroll."
            )
            self._play("pickup")
        else:
            self.log.append(
                f"Class quest: first-strike kills "
                f"{self.class_quest_progress}/{goal}."
            )

    def _pick_up_items(self) -> None:
        remaining = []
        for item in self.items:
            if item.position == self.player.position and item.kind == "relic":
                relic = relic_for_key(item.key, load_relics())
                if relic is None or self._pending_relic is not None or self._relic_declined == (item.key, item.position):
                    remaining.append(item)
                elif self.relic_key == item.key:
                    self._relic_declined = (item.key, item.position)
                    self.log.append(
                        f"You already carry the {relic.name}."
                    )
                    remaining.append(item)
                elif not self.relic_key:
                    apply_relic_stats(self.player, relic, +1)
                    self.relic_key = relic.key
                    self.run_stats.relics_taken += 1
                    self.log.append(
                        f"You take the {relic.name} relic "
                        f"({relic.summary})."
                    )
                    self._play("equip")
                    self.visual_effects.queue_burst(
                        "pickup", self.player.position
                    )
                    self._update_fov()
                else:
                    # Occupied slot: ask. The move's turn still
                    # resolves; the choice itself is free.
                    self._pending_relic = item
                    self.overlay = "relic"
                    self.log.append(
                        f"A {relic.name} relic ({relic.summary}) — "
                        "choose: take it or keep yours."
                    )
                    self._play("pickup")
                    remaining.append(item)
            elif item.position == self.player.position and item.kind in (
                "armor",
                "melee_weapon",
            ):
                equip = equip_armor if item.kind == "armor" else equip_weapon
                # Snapshot the worn enchantment before the swap so
                # the replaced gear drops with its trait intact.
                replaced_enchant = (
                    self.player.armor_enchant
                    if item.kind == "armor"
                    else self.player.weapon_enchant
                )
                equipped, message, replaced_key = equip(self.player, item)
                self.log.append(message)
                if equipped:
                    self._play("equip")
                    self.visual_effects.queue_burst(
                        "pickup", self.player.position
                    )
                    self.pickup_fly.queue(item)
                    if replaced_key:
                        # The old equipment drops here; not destroyed.
                        # It joins `remaining` after this pickup pass, so
                        # it cannot be re-grabbed in the same step.
                        template = load_item_templates().get(replaced_key)
                        if template is not None:
                            dropped = item_from_template(
                                replaced_key, template, item.position
                            )
                            enchantment = enchantment_by_key(
                                load_enchantments(), replaced_enchant
                            )
                            if enchantment is not None:
                                apply_enchantment(dropped, enchantment)
                            remaining.append(dropped)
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
                self.pickup_fly.queue(item)
            else:
                remaining.append(item)
        self.items = remaining
        # Stepping onto the boss chest opens it (same pass as
        # pickups, so move/dash/door entries all reach it).
        self._open_boss_chest()
        # Same for a cursed floor's extra chest: the curse's
        # compensation, claimed by stepping onto it.
        self._open_cursed_chest()
        # Same for the sealed vault's chest: the guardian is a
        # threat, not a lock, so stepping on the chest claims it
        # even with the guardian still standing.
        self._open_sealed_vault_chest()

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
        self._claim_chest(chest, "boss chest")

    def _open_cursed_chest(self) -> None:
        """Open a cursed floor's extra chest when the hero stands on it.

        The boss chest's terms exactly (same dict shape, same
        grant logic): the curse's compensation, claimed by
        stepping onto the chest, once.
        """
        chest = self.cursed_chest
        if (
            chest is None
            or chest.get("opened")
            or self.player.position != chest["position"]
        ):
            return
        self._claim_chest(chest, "cursed chest")

    def _claim_chest(self, chest: dict, label: str) -> None:
        """Grant an unopened chest dict's contents to the hero.

        Shared by the boss chest and a cursed floor's extra
        chest, which use the same dict shape: the gear piece is
        equipped when it beats the current piece (a replaced
        piece drops back on the chest tile; a non-upgrade stays
        on the floor there), then consumables and arrows land in
        the inventory. Marks the chest opened, exactly once.
        """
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
            f"You open the {label}: " + ", ".join(claimed) + "."
        )
        self.visual_effects.queue_burst("pickup", self.player.position)
        self._play("pickup")

    def _open_sealed_vault_chest(self) -> None:
        """Open the sealed vault's chest when the hero stands on it.

        Grants the chest's above-tier gear piece (equipped when it
        beats the current piece, following the normal equip rules;
        otherwise it drops as a floor item on the chest tile) plus
        its consumables and arrows, exactly once — the boss
        chest's terms, behind an elite instead of a boss.
        """
        vault = self.sealed_vault
        if (
            vault is None
            or vault.chest_opened
            or self.player.position != vault.chest
        ):
            return
        vault.chest_opened = True
        templates = load_item_templates()
        claimed = []
        gear_key = vault.gear_key
        gear_template = templates.get(gear_key)
        if gear_template is not None:
            gear = item_from_template(gear_key, gear_template, vault.chest)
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
                                replaced_key, replaced, vault.chest
                            )
                        )
                claimed.append(gear.name)
            else:
                # Not an upgrade: the piece stays on the floor here.
                self.items.append(gear)
                claimed.append(f"{gear.name} (left on the floor)")
        for key in vault.consumables:
            template = templates.get(key)
            if template is None:
                continue
            self.inventory[key] = self.inventory.get(key, 0) + 1
            claimed.append(template["name"])
        if vault.arrows:
            self.inventory["arrows"] = (
                self.inventory.get("arrows", 0) + vault.arrows
            )
            claimed.append(f"{vault.arrows} arrows")
        self.log.append(
            "You open the vault chest: " + ", ".join(claimed) + "."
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
        walking over the tile picks everything up as usual. The
        elite's enchanted-gear chance roll (level 3+) lands here too,
        under the same claimed flag.
        """
        counted = False
        for enemy in list(self.enemies):
            if not enemy.is_alive and id(enemy) not in self._counted_kills:
                self._counted_kills.add(id(enemy))
                self.enemies_defeated += 1
                self._award_xp(enemy)
                if self.arena_active:
                    tier = load_enemy_templates().get(
                        enemy.key, {}
                    ).get("tier", 1)
                    gained = kill_score(
                        tier if isinstance(tier, int) else 1,
                        is_elite=enemy.is_elite,
                        is_boss=enemy.is_boss,
                    )
                    self.arena_score += gained
                    self.log.append(
                        f"+{gained} score (total {self.arena_score})."
                    )
                if enemy.is_elite and enemy.elite_affix:
                    self.note_achievement_event("affixed_elite_kills")
                if (
                    self.has_talent("bloodlust")
                    and self.player.is_alive
                    and self.player.hp < self.player.max_hp
                ):
                    self.player.hp += 1
                    self.log.append("Bloodlust restores 1 HP.")
                if (
                    self.patron is not None
                    and self.patron.kill_heal
                    and self.player.is_alive
                    and not self.tutorial_active
                ):
                    healed = min(
                        self.patron.kill_heal,
                        self.player.max_hp - self.player.hp,
                    )
                    if healed:
                        self.player.hp += healed
                        self.log.append(
                            f"{self.patron.name} feeds on the fall: "
                            f"+{healed} HP."
                        )

                if not self.tutorial_active and self.codex.record_kill(
                    enemy.key
                ):
                    self._save_codex()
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
                counted = True
                stats = self.achievements.stats
                stats.total_kills += 1
                if enemy.is_elite:
                    stats.elite_kills += 1
                if enemy.is_boss:
                    stats.boss_kills += 1
                    self.run_stats.bosses_defeated += 1
                relic = self.relic
                if (
                    relic is not None
                    and relic.kill_heal > 0
                    and self.player.is_alive
                ):
                    healed = min(
                        relic.kill_heal,
                        self.player.max_hp - self.player.hp,
                    )
                    if healed > 0:
                        self.player.hp += healed
                        self.log.append(
                            f"The {relic.name} drinks deep: "
                            f"+{healed} HP."
                        )
                # Gold pays exactly once, with the kill count: the
                # seed derives from level seed, tile, and kill
                # number, so the same run always pays the same and
                # save/load can never re-pay a counted kill.
                dropped = gold_drop(
                    level=self.level,
                    is_elite=enemy.is_elite,
                    is_boss=enemy.is_boss,
                    seed=(
                        self._level_seed() * 1_000_003
                        + enemy.position[0] * 131
                        + enemy.position[1] * 17
                        + self.enemies_defeated
                    ),
                    # A cursed floor's hoards are richer: its
                    # boosted normal-enemy drop chance (derived
                    # from the curse, never saved per kill). A
                    # Blood Moon floor boosts the same lever by
                    # the same amount; the curse is checked first
                    # because the curse wins any floor the two
                    # would ever share.
                    drop_chance=(
                        self.floor_curse.gold_drop_chance
                        if self.floor_curse is not None
                        and self.floor_curse.gold_drop_chance is not None
                        else self.floor_event.gold_drop_chance
                        if self.floor_event is not None
                        and self.floor_event.gold_drop_chance is not None
                        else DROP_CHANCE
                    ),
                )
                if dropped:
                    self.gold += dropped
                    self.run_stats.gold_earned += dropped
                    self.log.append(
                        f"{enemy.name} drops {dropped} gold. "
                        f"(You have {self.gold}.)"
                    )
                    self._play("pickup")
                # Blood Moon: a slain normal enemy may also drop
                # a supply (a health potion or arrows). Exactly
                # once, inside this same counted-kill funnel, on
                # a seed salted apart from the gold roll so the
                # two never correlate; elites and bosses keep
                # their own guaranteed drops and never roll here.
                # _blood_moon_risen re-checks the curse-wins
                # precedence, so a cursed floor pays no moon loot.
                moon_event = self.floor_event
                if (
                    moon_event is not None
                    and moon_event.bonus_drop_chance > 0
                    and self._blood_moon_risen()
                    and not enemy.is_elite
                    and not enemy.is_boss
                ):
                    drop_key = roll_bonus_drop(
                        seed=(
                            self._level_seed() * 1_000_003
                            + enemy.position[0] * 131
                            + enemy.position[1] * 17
                            + self.enemies_defeated
                            + 999_983
                        ),
                        chance=moon_event.bonus_drop_chance,
                    )
                    if drop_key is not None:
                        template = load_item_templates().get(drop_key)
                        if template is not None:
                            drop = item_from_template(
                                drop_key, template, enemy.position
                            )
                            self.items.append(drop)
                            self.log.append(
                                f"{enemy.name} drops a {drop.name}!"
                            )
                            self._play("pickup")
                quest = self.npc_quest
                if (
                    quest is not None
                    and quest.kind == "slay"
                    and enemy.key == quest.target_key
                    and quest.progress < quest.needed
                ):
                    quest.progress += 1
                    if quest.progress >= quest.needed:
                        self.log.append(
                            f"Quest complete: {quest.objective_text()} "
                            f"({quest.progress_text(self.inventory)}). "
                            "Turn it in to any wanderer."
                        )
                    else:
                        self.log.append(
                            f"Quest: {quest.target_name} "
                            f"{quest.progress_text(self.inventory)}."
                        )
                if enemy.is_champion and not enemy.champion_drop_claimed:
                    enemy.champion_drop_claimed = True
                    template = load_item_templates().get(
                        enemy.champion_drop
                    )
                    if template is not None:
                        drop = item_from_template(
                            enemy.champion_drop, template, enemy.position
                        )
                        self.items.append(drop)
                        self.log.append(
                            f"{enemy.name} drops a {drop.name}!"
                        )
                        self._play("pickup")
                if (
                    (enemy.is_elite or enemy.key == "mimic")
                    and enemy.elite_drop
                    and not enemy.elite_drop_claimed
                ):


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
                    # Elites may also drop a relic (own RNG stream,
                    # level seed + 22), exactly once with the potion.
                    elite_relic = roll_relic(
                        self.seed,
                        self.level,
                        "elite",
                        position=enemy.position,
                        exclude=self._relic_exclusions(),
                        relics=load_relics(),
                    )
                    if elite_relic is not None:
                        self.items.append(
                            relic_item(elite_relic, enemy.position)
                        )
                        self.log.append(
                            f"{enemy.name} drops the "
                            f"{elite_relic.name} relic "
                            f"({elite_relic.summary})!"
                        )
                        self._play("pickup")
                    # Enchanted gear on top of the guaranteed potion:
                    # a chance roll from the elite minimum level,
                    # seeded by floor + tile so kill order and
                    # save/load can never re-roll it (the claimed
                    # flag already makes it exactly-once).
                    settings = load_enchant_drop_settings()
                    if self.level >= settings.elite_min_level:
                        rng = random.Random(
                            self._level_seed()
                            + 14
                            + enemy.position[0] * 131
                            + enemy.position[1] * 17
                        )
                        if rng.random() < settings.elite_chance:
                            gear = self._roll_enchanted_gear(
                                rng, enemy.position
                            )
                            if gear is not None:
                                self.items.append(gear)
                                self.log.append(
                                    f"{enemy.name} also drops a "
                                    f"{gear.name}!"
                                )

                if (
                    enemy.behavior == BEHAVIOR_SPLITTER
                    and enemy.split_generation == 0
                ):
                    # Splitter burst, exactly once via this funnel:
                    # two generation-1 copies on the corpse tile /
                    # free neighbours, delayed one enemy phase.
                    occupied = {
                        other.position
                        for other in self.enemies
                        if other.is_alive
                    }
                    occupied.add(self.player.position)
                    occupied.add(self.stairs)
                    tiles = []
                    if enemy.position not in occupied:
                        tiles.append(enemy.position)
                    tiles.extend(
                        free_adjacent_tiles(
                            self.grid, enemy.position, occupied
                        )
                    )
                    children = split_children(enemy, tiles)
                    next_uid = max(
                        (other.uid for other in self.enemies), default=0
                    )
                    for child in children:
                        next_uid += 1
                        child.uid = next_uid
                    self.enemies.extend(children)
                    if children:
                        self.log.append(
                            f"{enemy.name} bursts into "
                            f"{len(children)} smaller copies!"
                        )
                        self._play("enemy_death")
        if counted:
            # After any elite-drop line, so unlock toasts follow
            # the kill that earned them.
            self._check_achievements()


    def run_summary(self) -> str:
        """One-line summary of the run, shown on death and in the HUD.

        After death it also notes a new best-run record when this run
        set one (see ``_announce_death``).
        """
        enemy_word = "enemy" if self.enemies_defeated == 1 else "enemies"
        if self.arena_active:
            summary = (
                f"Arena summary: {self.difficulty_label} "
                f"{self.hero_class_label}, wave {self.arena_wave}, "
                f"score {self.arena_score}, "
                f"{self.enemies_defeated} {enemy_word} defeated, "
                f"{self.turn_count} turns, seed {self.seed}."
            )
            if self._new_record_note:
                summary += f" {self._new_record_note}"
            return summary
        classes = (
            " + ".join(
                hero_class_settings(key).label
                for key in self.hero_classes
            )
            + " co-op"
            if self.coop
            else self.hero_class_label
        )
        summary = (
            f"Run summary: {self.difficulty_label}"
            f"{' A' + str(self.ascension) if self.ascension else ''} "
            f"{classes}, depth {self.level}, "
            f"{self.turn_count} turns, {self.enemies_defeated} {enemy_word} "
            f"defeated, seed {self.seed}. "
            f"Hero level {self.hero_level} (Rank {self.hero_rank()})."
        )
        if (
            self.run_mode != DEFAULT_RUN_MODE
            or self.victory_achieved
            or self.ironman
        ):
            mode_text = self.run_mode_label
            if self.ironman:
                mode_text = (
                    f"{mode_text} Ironman"
                    if self.run_mode != DEFAULT_RUN_MODE
                    else "Ironman"
                )
            summary += (
                f" {mode_text}, {self.score} pts"
                + (" (won)" if self.victory_achieved else "")
                + "."
            )
        if self._new_record_note:
            summary += f" {self._new_record_note}"
        if self._meta_unlock_note:
            summary += f" {self._meta_unlock_note}"
        return summary

    def share_summary_line(self) -> str:
        """Copy-friendly one-line summary of this run (see records).

        Shown prominently on death — its own last log line, the HUD
        effects line, and the death banner — with the same fields
        the past-runs history records, so a shared line and the
        history entry always agree.
        """
        if self.arena_active:
            return arena_summary_line(
                __version__,
                self.difficulty_label,
                hero_class_label=self.hero_class_label,
                seed=self.seed,
                wave=self.arena_wave,
                score=self.arena_score,
                kills=self.enemies_defeated,
                turns=self.turn_count,
            )
        scored = (
            self.run_mode != DEFAULT_RUN_MODE
            or self.victory_achieved
            or self.ironman
        )

        line = run_summary_line(
            __version__,
            self.difficulty_label,
            hero_class_label=self.hero_class_label,
            seed=self.seed,
            depth=self.level,
            kills=self.enemies_defeated,
            turns=self.turn_count,
            outcome=(
                "victory"
                if self.victory_pending or self.run_finished
                else "fallen"
            ),
            ascension=self.ascension,
            mode_label=self.run_mode_label if scored else None,
            score=self.score if scored else None,
            daily_modifier_label=self.daily_modifier_label,

        )
        if self.ironman:
            line += " | ironman"
        return line + " | hotseat co-op" if self.coop else line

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
        self._sync_run_stats()
        title = (
            f"Arena — fallen on wave {self.arena_wave} "
            f"(score {self.arena_score})"
            if self.arena_active
            else self.t("death_title")
        )
        if self.entering_name:
            pending = self._pending_leaderboard
            score = pending.score if pending is not None else 0
            return [
                title,
                self.share_summary_line(),
                (
                    f"Leaderboard ({score} pts)! Name: "
                    f"{self.name_entry}_ Enter signs, Esc skips."
                ),
            ]
        footer = (
            f"{mini_summary(self.run_stats, self.stats_elapsed())} · "
            f"Press {self._key_text('restart')} for the menu "
            f"(A for arena). {self._key_text('records')} records."
            if self.arena_active
            else f"{mini_summary(self.run_stats, self.stats_elapsed())} · "
            f"Press {self._key_text('restart')} to try again. "
            f"{self._key_text('records')} shows past runs. "
            f"{self._key_text('stats')} stats."
        )
        epitaph_text = self.death_epitaph()
        if epitaph_text:
            footer = (
                f"{mini_summary(self.run_stats, self.stats_elapsed())} · "
                f"{epitaph_text} {self._key_text('restart')} again; "
                f"{self._key_text('records')} past runs. "
                f"{self._key_text('stats')} stats."
            )
        if self.replay_note:
            footer += f" {self.replay_note}"
        return [
            (
                f"Arena — fallen on wave {self.arena_wave} "
                f"(score {self.arena_score})"
                if self.arena_active
                else "Both heroes have fallen"
                if self.coop
                else self.t("death_title")
            ),
            self.share_summary_line(),
            footer,
        ]

    def victory_banner_lines(self) -> list[str]:
        """Win-screen banner text (title, share line, choice hint)."""
        if self.run_finished:
            footer = (
                f"Press {self._key_text('restart')} to play again. "
                f"{self._key_text('records')} shows past runs."
            )
        else:
            footer = (
                "Enter/Space: continue endless. "
                f"{self._key_text('restart')}: finish run here."
            )
        return [
            f"Victory — depth {self.level} reached!",
            self.share_summary_line(),
            footer,
        ]

    def continue_endless(self) -> bool:
        """Bank the Expedition victory and keep descending."""
        if not self.victory_pending:
            return False
        self.victory_pending = False
        self.log.append(
            "Victory banked. The descent continues endless — "
            f"score {self.score} pts and climbing."
        )
        return True

    def finish_victory(self) -> bool:
        """End the run at the win screen, recording the victory."""
        if not self.victory_pending:
            return False
        self.victory_pending = False
        self.run_finished = True
        self._record_finished_run("victory")
        # The run is over: an ironman run's save dies with it,
        # so the finished run cannot be reloaded and replayed.
        self._consume_ironman_save()
        self.log.append(
            f"You claim the victory at depth {self.level} "
            f"({self.score} pts)."
        )
        self.log.append(self.run_summary())
        self.log.append(self.share_summary_line())
        # Raise the summary screen over the win banner, as at
        # death; the first input dismisses it (see
        # dismiss_run_summary).
        self._summary_showing = True
        return True

    def _record_finished_run(self, outcome: str) -> None:
        """Persist records/history for a finished run, exactly once.

        Shared by death and finishing at the win screen; a won
        Expedition run that continues and later falls is recorded
        then, with its victory flag, so the victory count and the
        history entry can never double-count. Corrupt/unwritable
        files never crash run-end handling.
        """
        if self._run_recorded:
            return
        self._run_recorded = True
        self._record_kills()
        if self.records_path is not None:
            update = update_record(
                self.records_path,
                self.difficulty,
                depth=self.level,
                kills=self.enemies_defeated,
                turns=self.turn_count,
                seed=self.seed,
                hero_class=self.hero_class,
                mode=self.run_mode,
                score=self.score,
                victory=self.victory_achieved,
                ironman=self.ironman,
            )
            if update.is_new_best:
                self.records[self.difficulty] = update.current
            if update.is_new_class_best:
                self.class_records.setdefault(self.difficulty, {})[
                    self.hero_class
                ] = update.current
            if update.is_new_mode_best:
                self.mode_records.setdefault(self.difficulty, {})[
                    self.run_mode
                ] = BestRecord(
                    depth=self.level,
                    kills=self.enemies_defeated,
                    turns=self.turn_count,
                    seed=self.seed,
                    score=self.score,
                    victory=self.victory_achieved,
                )
            if update.is_new_ironman_best:
                self.ironman_records[self.difficulty] = BestRecord(
                    depth=self.level,
                    kills=self.enemies_defeated,
                    turns=self.turn_count,
                    seed=self.seed,
                    score=self.score,
                    victory=self.victory_achieved,
                )
            if self.victory_achieved:
                self.victories[self.difficulty] = update.victories
            self._new_record_note = new_best_note(
                update,
                self.difficulty_label,
                self.hero_class_label,
                mode_label=self.run_mode_label,
            )
        if self.history_path is not None:
            self.history, _saved = append_history(
                self.history_path,
                self.difficulty,
                depth=self.level,
                kills=self.enemies_defeated,
                turns=self.turn_count,
                seed=self.seed,
                outcome=outcome,
                hero_class=self.hero_class,
                mode=self.run_mode,
                score=self.score,
                victory=self.victory_achieved,
            )

    def _announce_hero_fallen(self, index: int) -> None:
        """Log one co-op hero falling while their partner fights on."""
        if self._fallen_announced[index]:
            return
        self._fallen_announced[index] = True
        partner = player_label(1 - index)
        self.log.append(
            f"{player_label(index)} has fallen! {partner} fights on "
            f"alone — descend to revive {player_label(index)}."
        )
        self._play("player_hurt")

    def _announce_death(self) -> None:
        if self.coop and not self.party_defeated:
            # One hero down is not defeat: name the fall, keep going.
            for index, hero in enumerate(self.heroes):
                if not hero.is_alive:
                    self._announce_hero_fallen(index)
            return
        if not self.player.is_alive and self.overlay in (
            "god",
            "forge_shrine",
        ):
            # Death in the enemy phase after stepping on a god or
            # forge shrine: never trap the death screen behind a
            # choice.
            self.overlay = None
        if self.party_defeated and not self._death_announced:
            # An unclaimed talent choice dies with the hero; the
            # death screen is never trapped behind the overlay.
            self.pending_talents = []
            if self.overlay == "talents":
                self.overlay = None
            self._record_kills()
            self._sync_run_stats()
            self.run_stats.elapsed_seconds = self.stats_elapsed()
            self._stats_started_at = None
            if self.overlay == "quest":
                # A pending finale never traps the death screen.
                self.overlay = None
            self._death_announced = True
            self._run_recorded = True
            if not self.arena_active:
                stats = self.achievements.stats
                stats.runs_finished += 1
                if self.daily:
                    stats.daily_runs_finished += 1
                self._check_achievements()
            if self.arena_active:
                # Arena attempts write only the arena best file;
                # dungeon records/history stay untouched.
                self._record_arena_best()
            self.speedrun_timer.finish(self._now())
            # Co-op runs never touch solo bests/history: two
            # heroes would inflate them. The share line still
            # names co-op.
            if not self.arena_active and self.records_path is not None and not self.coop:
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
                    ascension=self.ascension,
                    mode=self.run_mode,
                    score=self.score,
                    victory=self.victory_achieved,
                    daily_date=(
                        self.daily_date.isoformat()
                        if self.daily and self.daily_date
                        else None
                    ),
                    daily_modifier=(
                        self.daily_modifier.key
                        if self.daily_modifier
                        else None
                    ),
                    ironman=self.ironman,
                )
                if update.is_new_best:
                    self.records[self.difficulty] = update.current
                if update.is_new_class_best:
                    self.class_records.setdefault(self.difficulty, {})[
                        self.hero_class
                    ] = update.current
                if update.is_new_ascension_best:
                    self.ascension_records.setdefault(
                        self.difficulty, {}
                    )[self.ascension] = update.current
                if update.is_new_mode_best:
                    self.mode_records.setdefault(self.difficulty, {})[
                        self.run_mode
                    ] = BestRecord(
                        depth=self.level,
                        kills=self.enemies_defeated,
                        turns=self.turn_count,
                        seed=self.seed,
                        score=self.score,
                        victory=self.victory_achieved,
                    )
                if update.is_new_ironman_best:
                    self.ironman_records[self.difficulty] = BestRecord(
                        depth=self.level,
                        kills=self.enemies_defeated,
                        turns=self.turn_count,
                        seed=self.seed,
                        score=self.score,
                        victory=self.victory_achieved,
                    )
                if self.victory_achieved:
                    self.victories[self.difficulty] = update.victories
                if update.is_new_daily_best and self.daily_date:
                    self.daily_records = load_daily_records(
                        self.records_path
                    )
                self._new_record_note = new_best_note(
                    update,
                    self.difficulty_label,
                    self.hero_class_label,
                    ascension=self.ascension,
                    mode_label=self.run_mode_label,
                    daily_modifier_label=self.daily_modifier_label,
                )
            if self._profile_tracked and not self.tutorial_active:
                # Lifetime profile: totals + unlocks, exactly once
                # inside this guard. A corrupt/unwritable profile
                # file never crashes death handling (the in-memory
                # profile still updates for the next run).
                self.profile, newly = with_run(
                    self.profile,
                    depth=self.level,
                    kills=self.enemies_defeated,
                    turns=self.turn_count,
                    difficulty=self.difficulty,
                    hero_class=self.hero_class,
                )
                if self.profile_path is not None:
                    save_profile(self.profile_path, self.profile)
                if newly:
                    names = ", ".join(PERKS[key].label for key in newly)
                    self._meta_unlock_note = (
                        f"Unlocked starting perk"
                        f"{'s' if len(newly) > 1 else ''}: {names} "
                        f"({self._key_text('profile')} profile picks)."
                    )
            if not self.arena_active and self.history_path is not None and not self.coop:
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
                    damage_dealt=self.run_stats.damage_dealt,
                    damage_taken=self.run_stats.damage_taken,
                    items_used=self.run_stats.items_used,
                    duration_seconds=int(self.run_stats.elapsed_seconds),
                    mode=self.run_mode,
                    score=self.score,
                    victory=self.victory_achieved,
                    daily_modifier=(
                        self.daily_modifier.key
                        if self.daily_modifier
                        else ""
                    ),
                )
            if not self.arena_active:
                # Arena attempts stay out of the lifetime class
                # stats, like records/history/profile.
                self._toast_wave2_unlocks(
                    self.achievements_wave2.note_class_finished(
                        self.hero_class
                    )
                )
            self.offer_leaderboard("fallen")
            if (
                self.replay_recorder is not None
                and self.replay_dir is not None
            ):
                # Save the run replay beside records/history; an
                # unwritable directory never crashes death handling.
                try:
                    self.replay_path = save_replay(
                        self.replay_recorder.to_replay(
                            self.replay_result()
                        ),
                        self.replay_dir,
                    )
                    self.replay_note = "Replay saved."
                    self.log.append(
                        f"Replay saved: {self.replay_path} "
                        "(--replay FILE verifies it)."
                    )
                except OSError:
                    self.replay_note = "Replay not saved."
            # The run is over: an ironman run's save dies with
            # it, so the lost run can never be reloaded — death
            # is final. (Arena attempts never carry the flag;
            # start_arena clears it.)
            if not self.arena_active:
                self._consume_ironman_save()
            fallen = (
                f"You have fallen in the arena on wave "
                f"{self.arena_wave} with score {self.arena_score}. "
                f"Press {self._key_text('restart')} for the menu."
                if self.arena_active
                else f"Both heroes have fallen on level {self.level}. "
                f"Press {self._key_text('restart')} to try again."
                if self.coop
                else f"You have fallen on level {self.level}. "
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
            # The run is over: raise the summary screen over the
            # death banner. It is drawn while this holds and the
            # first input dismisses it (see dismiss_run_summary).
            self._summary_showing = True

    def _resolve_armed_darts(self) -> bool:
        """Fire armed dart traps whose telegraph turn has passed.

        Returns True if a dart killed the hero (death announced).
        """
        for trap in self.traps:
            if not trap.armed or self.turn_count <= trap.armed_at_turn:
                continue
            if self.coop and trap.armed_by != self.active_player:
                # Fires at the end of its owner's next action, not
                # the partner's; leave it armed until then.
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

    def _complete_hero_action(self, *, enemy_phase: bool = True) -> None:
        """Advance after the active hero spent an action.

        Solo: foes act (turn_count was already incremented by the
        caller, exactly as before). Co-op: the partner acts next
        within the round; only after the last living hero does the
        round complete — turn_count increments, foes act once
        (unless ``enemy_phase`` is False, e.g. descending), and the
        first living hero opens the next round. A fallen hero is
        skipped, so one standing hero plays solo-speed rounds.
        """
        if not self.coop:
            if enemy_phase:
                self._enemy_phase()
                self._update_quest()
            return
        nxt = next_after(self.active_player, self._alive_flags())
        if nxt is not None:
            self._set_active_player(nxt)
            return
        self.turn_count += 1
        if enemy_phase:
            self._enemy_phase()
            self._update_quest()
        if self.party_defeated:
            return
        opener = first_living(self._alive_flags())
        if opener is not None:
            self._set_active_player(opener)

    def _finish_player_turn(self) -> None:
        """End the hero's turn: poison ticks, then the round advances.

        Solo that means foes act; co-op the partner acts first and
        foes act once after both heroes (see _complete_hero_action).
        """
        # An Aether Font channel survives only the channeling
        # hero's channel turns: any other turn that hero spends
        # breaks it (see _channel_aether_font). The flag is
        # consumed here so a channel turn itself never trips the
        # reset; in co-op the partner's turns are not the
        # channeling hero's and leave the channel alone.
        if (
            self.font_channel > 0
            and not self._font_channel_turn
            and self.active_player == self._font_channel_hero
        ):
            self.log.append(
                "You break off the channel; the Font forgets "
                "your progress."
            )
            self.font_channel = 0
            self._font_channel_hp = None
        self._font_channel_turn = False
        self.dash_mode = False
        aim_lesson_shown = self._hint_displayed == HINT_AIM_WARNING
        if self._resolve_primed_blasts():
            self._complete_aim_lesson(aim_lesson_shown)
            return
        if self._resolve_armed_darts():
            if self.coop and not self.party_defeated:
                self._complete_hero_action()
            self._complete_aim_lesson(aim_lesson_shown)
            return
        # Capture the hero's action (damage dealt, items used)
        # before poison/enemy damage muddies the deltas.
        self._sync_run_stats()
        if self._pre_ticked_turn:
            self._pre_ticked_turn = False
            if not self.coop:
                self.turn_count += 1
            self._complete_hero_action()
            self._complete_aim_lesson(aim_lesson_shown)
            return
        if not self.coop:
            self.turn_count += 1
        self._tick_hero_statuses()
        if not self.player.is_alive:
            self._update_quest()
            self._announce_death()
            if self.coop and not self.party_defeated:
                self._complete_hero_action()
            self._complete_aim_lesson(aim_lesson_shown)
            return
        self._complete_hero_action()
        self._complete_aim_lesson(aim_lesson_shown)

    def _complete_aim_lesson(self, aim_lesson_shown: bool) -> None:
        """Mark the aim-warning hint learned once its turn resolved.

        Called at every exit of _finish_player_turn when draw()
        had the telegraphed-shot lesson on screen: the player
        acted with the warning visible, so the lesson is learned.
        """
        if aim_lesson_shown:
            self._hint_displayed = None
            self.mark_hint_seen(HINT_AIM_WARNING)

    def _update_fov(self) -> None:
        radius = VIEW_RADIUS + self._talent_bonus("aether_sight")
        if self.floor_event is not None and self.floor_event.fov_radius:
            radius = min(radius, self.floor_event.fov_radius)
        if self.floor_curse is not None and self.floor_curse.fov_radius:
            # Gloom (core/cursed_floors.py): the same radius lever
            # as the Darkness event; the smaller cap wins if a
            # floor somehow carries both.
            radius = min(radius, self.floor_curse.fov_radius)
        relic = self.relic
        if relic is not None:
            # Aether Lens: sight beyond the darkness cap, by design.
            radius = max(1, radius + relic.view_radius_delta)
        # Shared screen: visible is the union of living heroes'
        # sight; torch/HUD/minimap focus follows the active hero.
        self.visible = set()
        for hero in self.heroes[: self.player_count]:
            if hero.is_alive:
                self.visible |= compute_fov(self.grid, hero.position, radius)
        if not self.visible and self.heroes:
            self.visible = compute_fov(
                self.grid, self.player.position, radius
            )
        self.explored |= self.visible
        self._note_discoveries()

    def _note_hero_damage(
        self, enemy, hp_before: int, hero: Fighter | None = None
    ) -> None:
        """Point the damage-direction chevron at ``enemy``.

        Only for an actual enemy attack that dealt damage, and
        only while the attacker is visible — trap/poison damage
        never calls this, so the chevron never blames a bystander
        or reveals an unseen enemy. Presentation only.
        """
        hero = hero if hero is not None else self.player
        damage = hp_before - hero.hp
        if damage > 0 and enemy.position in self.visible:
            self.visual_effects.note_hero_damage(
                hero.position, enemy.position, damage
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
    def _behavior_turn(self, enemy: Fighter, distance_to_hero: int) -> bool:
        """Run one behavior-driven action; True if the turn is spent.

        See core/enemy_ai.py for the rules. Returning False means
        "plain chase-and-melee", which is also the fallback for a
        cornered coward/keeper and a pack enemy with no packmate or
        no reachable flank tile. Transition log lines fire once per
        state change and only for enemies the hero can see, so an
        unseen enemy never leaks its position through the log.
        """
        if not enemy.behavior:
            return False
        occupied = {
            other.position
            for other in self.enemies
            if other is not enemy and other.is_alive
        }
        hero = self.player.position
        if enemy.behavior == "coward":
            if not is_fleeing(
                behavior=enemy.behavior,
                hp=enemy.hp,
                max_hp=enemy.max_hp,
                is_boss=enemy.is_boss,
                is_elite=enemy.is_elite,
            ):
                enemy.ai_state = ""
                return False
            step = retreat_step(self.grid, enemy.position, hero, occupied)
            if step is None:
                # Cornered: fight like a plain enemy.
                enemy.ai_state = "fleeing"
                return False
            if enemy.ai_state != "fleeing" and enemy.position in self.visible:
                self.log.append(f"{enemy.name} breaks and flees!")
            enemy.ai_state = "fleeing"
            enemy.position = step
            return True
        if enemy.behavior == "keeper":
            retreat = (
                retreat_step(self.grid, enemy.position, hero, occupied)
                if distance_to_hero <= 2
                else None
            )
            action = keeper_action(
                distance=distance_to_hero,
                hero_disabled=any(
                    status.skips_turn for status in self.player.statuses
                ),
                can_retreat=retreat is not None,
            )
            if action == "hold":
                if (
                    enemy.ai_state != "holding"
                    and enemy.position in self.visible
                ):
                    self.log.append(
                        f"{enemy.name} holds its ground, chanting."
                    )
                enemy.ai_state = "holding"
                return True
            enemy.ai_state = ""
            if action == "retreat" and retreat is not None:
                enemy.position = retreat
                return True
            if action == "attack":
                self.log.append(resolve_attack(enemy, self.player))
                self._play("player_hurt")
                return True
            return False  # approach: plain chase closes the gap
        if enemy.behavior == "pack" and distance_to_hero > 1:
            allies = packmates(
                enemy.position,
                enemy.key,
                [
                    (other.key, other.position, other.is_alive)
                    for other in self.enemies
                    if other is not enemy
                ],
            )
            step = flank_step(
                self.grid, enemy.position, hero, allies, occupied
            )
            if step is not None and self.enemy_at(step) is None:
                enemy.position = step
                return True
        return False

    def _try_summon(self, caller: Fighter, distance_to_hero: int) -> bool:
        """Rift Caller summon (core/enemy_wave2.py); True if it acted.

        Only at mid range with line of sight (never through walls or
        while the hero is on top of it — then it fights normally),
        under the alive/lifetime caps, onto a free adjacent tile.
        The bat uses the cave-bat template with this floor's
        difficulty scaling, is marked summoned, and sits out its
        first enemy phase. No RNG: placement is fixed-order.
        """
        if not (SUMMON_MIN_RANGE <= distance_to_hero <= SUMMON_MAX_RANGE):
            return False
        if caller.summons_made >= SUMMON_MAX_TOTAL:
            return False
        alive = sum(
            1
            for other in self.enemies
            if other.is_alive
            and other.is_summoned
            and other.summon_owner_uid == caller.uid
            and caller.uid != 0
        )
        if alive >= SUMMON_MAX_ALIVE:
            return False
        if not can_ranged_attack(
            self.grid,
            caller.position,
            self.player.position,
            SUMMON_MAX_RANGE,
        ):
            return False
        occupied = {
            other.position for other in self.enemies if other.is_alive
        }
        occupied.add(self.player.position)
        occupied.add(self.stairs)
        tiles = free_adjacent_tiles(self.grid, caller.position, occupied)
        if not tiles:
            return False
        template = load_enemy_templates().get(SUMMON_KEY)
        if template is None:
            return False
        settings = difficulty_settings(self.difficulty)
        hp = template["hp"] + settings.enemy_hp_bonus(self.level)
        bat = Fighter(
            name=template["name"],
            hp=hp,
            max_hp=hp,
            attack=template["attack"]
            + settings.enemy_attack_bonus(self.level),
            defense=template["defense"],
            speed=template["speed"],
            position=tiles[0],
            color=tuple(template["color"]),
            key=SUMMON_KEY,
            inflicts_status=status_template(
                template.get("status_on_hit")
            ),
            is_summoned=True,
            summon_owner_uid=caller.uid,
            arrival_delay_turns=1,
        )
        bat.uid = max((other.uid for other in self.enemies), default=0) + 1
        self.enemies.append(bat)
        caller.summons_made += 1
        caller.summon_cooldown = SUMMON_COOLDOWN
        caller.aiming = False
        self.log.append(
            f"{caller.name} tears a rift open — "
            f"a {bat.name} flutters through!"
        )
        self._play("aim")
        return True

    def _enemy_turns(self) -> None:
        self._resolve_biome_features()
        if self.tutorial_active:
            # Training dummies never move or strike back; only
            # status ticks (bow poison) resolve, so the room stays
            # safe and every lesson target stays where it was put.
            for enemy in self.enemies:
                if enemy.is_alive:
                    self.log.extend(tick_statuses(enemy))
            self._record_kills()
            return
        # Snapshot: summons/split children appended mid-phase never
        # act in the phase they arrive (arrival delay covers the rest).
        # Campfire truce (core/campfire.py): while the hero stands
        # in a ready fire's zone (or rests through this phase),
        # enemies cannot aim at or attack them and will not step
        # into the zone. Held aim is cleared, so leaving the zone
        # never eats a shot that was aimed through the firelight.
        sanctuary = self.hero_in_safe_zone()
        ready_fire = self.ready_campfire()
        zone = (
            safe_tiles(ready_fire)
            if ready_fire is not None
            else set()
        )
        for enemy in list(self.enemies):

            if not enemy.is_alive or self.party_defeated:
                continue
            if self._blood_moon_bonus_phase and (
                enemy.aiming
                or enemy.boss_telegraph_kind
                or enemy.herald_marks
            ):
                # Blood Moon bonus phase: a telegraph raised
                # earlier this same hero turn — an archer's aim, a
                # boss's wound-up slam/charge, the Herald's marks
                # — is held, never resolved here. The hero always
                # gets a full turn between a telegraph and its
                # landing; the foe keeps its aim and acts again in
                # the next normal phase.
                continue
            # Regeneration/poison tick at the start of the enemy's turn,
            # even if it is too far away to notice the hero; it may die
            # before acting. Stun is consumed right after those ticks.
            # A dose active now holds the Regenerating affix shut for
            # the whole turn, even if it expires in this very tick.
            dosed = any(
                status.damage_per_turn > 0 for status in enemy.statuses
            )
            messages = tick_statuses(enemy)
            if messages:
                self.log.extend(messages)
                if not enemy.is_alive:
                    enemy.aiming = False
                    self._play("enemy_death")
                    continue
            if enemy.arrival_delay_turns > 0:
                # Fresh split/summon: still gathering itself.
                enemy.arrival_delay_turns -= 1
                continue
            regen_line = shield_regen_tick(enemy)
            if regen_line and enemy.position in self.visible:
                self.log.append(regen_line)
            # Regenerating affix: mends at the start of its turn,
            # on the same visibility rule as the shield regen.
            affix_line = affix_regen_tick(enemy, dosed=dosed)
            if affix_line and enemy.position in self.visible:
                self.log.append(affix_line)
            # Poison can cross the gravefrost threshold at the
            # start of the Revenant's own turn; shatter before
            # it acts so the phase is never a silent buff.
            if enemy.key == FROST_REVENANT_KEY:
                self._check_boss_phase()
            skip = self._skip_status(enemy)
            if consume_stun(enemy):
                # The skip cancels any held aim: the archer/boss must
                # spend a fresh turn aiming after it recovers. A
                # boss's wound-up slam/charge is cancelled the same
                # way — stunning the boss answers the telegraph.
                enemy.aiming = False
                if enemy.is_boss:
                    self._clear_boss_telegraph(enemy)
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
            # Each foe hunts the nearest living hero (ties to P1);
            # solo that is always the hero, exactly as before.
            target_index = nearest_hero_index(
                enemy.position,
                [hero.position for hero in self.heroes],
                self._alive_flags(),
            )
            if target_index is None:
                continue
            target = self.heroes[target_index]
            distance_to_hero = abs(
                enemy.position[0] - target.position[0]
            ) + abs(enemy.position[1] - target.position[1])
            alerted = enemy.alerted_turns > 0
            if alerted:
                enemy.alerted_turns -= 1
            if enemy.is_boss and self._boss_mechanics_turn(enemy):
                continue
            if (
                distance_to_hero > ENEMY_AGGRO_RANGE
                and not alerted
                and not self.arena_active
            ):
                enemy.aiming = False
                continue
            if enemy.behavior == BEHAVIOR_SUMMONER:
                if enemy.summon_cooldown > 0:
                    enemy.summon_cooldown -= 1
                elif self._try_summon(enemy, distance_to_hero):
                    continue
            # Ranged enemies telegraph: one turn aiming (drawn as a line
            # and "!" plus a log line), then they fire only if the shot
            # is still legal. Moving out of sight, closing to melee, or
            # killing the archer all answer the telegraph. While smoke
            # is active they cannot acquire (or hold) aim at all and
            # fall through to pathfinding/melee below.
            if (
                enemy.ranged_range
                and not sanctuary
                and not aim_suppressed(self.smoke_turns)
                and can_ranged_attack(
                    self.grid,
                    enemy.position,
                    target.position,
                    enemy.ranged_range,
                )
            ):
                if not enemy.aiming or (
                    self.coop and enemy.aiming_at != target_index
                ):
                    # A telegraph held on the partner does not
                    # transfer: aiming at a new hero takes its turn.
                    enemy.aiming = True
                    enemy.aiming_at = target_index
                    self.log.append(
                        f"{enemy.name} takes aim at "
                        f"{target.name if self.coop else 'you'}!"
                    )
                    self._play_enemy_voice(enemy)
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
                hp_before = target.hp
                self.log.append(
                    resolve_attack(
                        enemy,
                        target,
                        damage_value=enemy.effective_ranged_attack,
                        verb="shoots",
                    )
                )
                self._note_hero_damage(enemy, hp_before, target)
                self._note_attack(enemy, target)
                self._play_enemy_voice(enemy)
                self._play("player_hurt")
                continue
            enemy.aiming = False
            # Behavior movement (pack flank / coward flee / keeper
            # range-keeping) sits below the telegraph above: it never
            # interrupts an aim, and anything it does not handle
            # falls through to the plain chase-and-melee below.
            if self._behavior_turn(enemy, distance_to_hero):
                continue
            hero_tiles = {
                hero.position
                for hero in self.heroes[: self.player_count]
                if hero.is_alive
            }
            path = astar(self.grid, enemy.position, target.position)
            if len(path) > 2:
                step = path[1]
                # Truce: never step into a ready fire's zone from
                # outside (an enemy already inside may move out).
                if step in zone and enemy.position not in zone:
                    continue
                # Enemies never displace the merchant or a wanderer.
                if (
                    self.enemy_at(step) is None
                    and step not in hero_tiles
                    and (
                        self.merchant is None
                        or step != self.merchant.position
                    )
                    and npc_at(self.npcs, step) is None
                ):

                    enemy.position = step
                    # Swift affix: extra movement steps (never an
                    # extra attack — the step only happens while
                    # still closing in, and stops adjacent).
                    for _ in range(enemy.affix_extra_steps):
                        path = astar(
                            self.grid, enemy.position, target.position
                        )
                        if len(path) <= 2:
                            break
                        step = path[1]
                        if self.enemy_at(step) is not None:
                            break
                        if step in hero_tiles:
                            break
                        if npc_at(self.npcs, step) is not None:
                            break
                        if step in zone and enemy.position not in zone:
                            break
                        enemy.position = step
            elif len(path) == 2 and not sanctuary:
                hp_before = target.hp
                self.log.append(resolve_attack(enemy, target))
                self._note_hero_damage(enemy, hp_before)
                self._note_attack(enemy, self.player)
                self._play_enemy_voice(enemy)
                self._play("player_hurt")
                relic = self.relic
                if (
                    relic is not None
                    and relic.thorns_damage > 0
                    and self.player.is_alive
                    and enemy.is_alive
                ):
                    enemy.hp = max(0, enemy.hp - relic.thorns_damage)
                    self.log.append(
                        f"The {relic.name} bites {enemy.name} for "
                        f"{relic.thorns_damage} damage."
                        + (
                            f" {enemy.name} is defeated!"
                            if not enemy.is_alive
                            else ""
                        )
                    )

                if (
                    self.player.is_alive
                    and enemy.is_alive
                    and self.player.armor_thorns > 0
                ):
                    # Thorns (enchanted armor): flat reflect to a
                    # melee attacker while the wearer survives.
                    # Ranged shots, poison, and traps never trigger
                    # it; a thorns kill is recorded (and a boss
                    # reward granted) by the checks after the loop.
                    enemy.hp = max(0, enemy.hp - self.player.armor_thorns)
                    message = (
                        f"Thorns on your {self.player.armor_name} prick "
                        f"{enemy.name} for {self.player.armor_thorns} "
                        "damage."
                    )
                    if not enemy.is_alive:
                        message += f" {enemy.name} is defeated!"
                        self._play("enemy_death")
                    self.log.append(message)

        self._check_boss_defeat()
        self._record_kills()
        self._announce_death()
        # The companion acts last each hero turn; a zap kill can
        # clear the floor, so it runs before the cleared check.
        self._companion_turn()
        if (
            not self.party_defeated
            and self.enemies
            and all(not e.is_alive for e in self.enemies)
            and not self._floor_cleared_announced
        ):
            self._floor_cleared_announced = True
            if self.arena_active and not self.arena_awaiting_choice:
                self._arena_wave_cleared()
            elif not self.arena_active:
                self.log.append(
                    "Floor cleared! Find the stairs (>) and descend."
                )
        # Dash i-frames cover exactly this one enemy phase.
        self._dash_i_frames = False
        # Smoke ticks down at the end of the enemy phase it just
        # covered (see core/smoke.py). No expiry line after death:
        # the share line stays the last log line.
        if self.smoke_turns > 0:
            self.smoke_turns -= 1
            if self.smoke_turns == 0 and not self.party_defeated:
                self.log.append(
                    "The smoke clears — ranged enemies can aim again."
                )
        self._wander_npcs()
        self._announce_npc_if_seen()
        self._check_low_hp()
        self._sync_run_stats()


    def _wander_npcs(self) -> None:
        """Drift each wanderer one tile every third hero turn.

        Deterministic (core/npcs.wander_step); never steps onto
        the hero, an enemy, the stairs, a trap, a shrine, a door
        or alcove, or floor loot. It drifts even beside the hero
        (talking pauses turns, so dialogue is never interrupted),
        which guarantees a wanderer in a one-tile corridor always
        clears the way within a few turns instead of soft-blocking.
        """
        if not self.player.is_alive:
            return
        for npc in self.npcs:
            blocked = {self.player.position, self.stairs}
            blocked.update(
                enemy.position
                for enemy in self.enemies
                if enemy.is_alive
            )
            blocked.update(item.position for item in self.items)
            blocked.update(trap.position for trap in self.traps)
            blocked.update(shrine.position for shrine in self.shrines)
            for door in self.doors:
                blocked.add(door.position)
                blocked.add(door.alcove)
            blocked.update(
                other.position for other in self.npcs if other is not npc
            )
            npc.position = wander_step(
                self.grid,
                npc,
                seed=self.seed,
                level=self.level,
                turn_count=self.turn_count,
                blocked=blocked,
            )



    def minimap_markers(self) -> dict:
        """What the minimap may show, without leaking unseen content.

        Explored geometry is memory; the stairs marker appears once the
        stairs tile has been explored. The boss marker is the boss's
        exact tile only while the boss is currently visible; otherwise,
        on a boss floor whose stairs are explored, it marks the stairs
        (the boss room) rather than tracking the boss through walls.
        Revealed traps are marked once their tile is explored (live
        and spent traps are distinguished), as are explored doors
        (locked vs opened) and explored shrines (healing, ward,
        and forge under separate keys, ready vs spent); the Aether Font marks
        once explored and only while unspent — a spent font is
        inert scenery and drops off the map, like an opened chest.
        Hidden traps, unexplored shrines, enemies, and items
        are never marked — the one enemy exception besides the
        boss is the bounty target: while the bounty quest is
        active and the marked elite is currently visible, its
        exact tile carries the crosshair (it moves, so memory
        would lie, exactly like the boss rule).

        The ``explored`` tile set the renderer paints from is
        true explored memory unioned with ``mapped_tiles`` (the
        Scroll of Mapping's chart): mapped tiles paint as layout
        geometry, but every marker above gates on true explored
        alone, so a charted floor shows its walls and halls and
        nothing else — no stairs, door, shrine, chest, or
        merchant marker can surface from mapping.
        """
        boss = self.living_boss()
        boss_marker = None
        if boss is not None and boss.position in self.visible:
            boss_marker = boss.position
        elif (
            boss is not None
            and not self.arena_active
            and self.stairs in self.explored
        ):
            boss_marker = self.stairs
        bounty_marker = None
        if (
            self.quest is not None
            and self.quest.kind == "bounty"
            and self.quest.state == "active"
        ):
            target = self.bounty_target()
            if target is not None and target.position in self.visible:
                bounty_marker = target.position
        markers = {
            "explored": set(self.explored) | self.mapped_tiles,
            "visible": set(self.visible),
            "hero": self.player.position,
            "stairs": (
                self.stairs
                if self.stairs in self.explored and not self.arena_active
                else None
            ),
            "boss": boss_marker,
            "bounty": bounty_marker,
            "traps": sorted(
                (trap.position, trap.triggered)
                for trap in self.traps
                if trap.revealed and trap.position in self.explored
            ),
            "doors": sorted(
                [
                    (door.position, door.locked)
                    for door in self.doors
                    if door.position in self.explored
                ]
                + (
                    # The sealed door marks like a locked door:
                    # filled center until the seal breaks.
                    [(self.sealed_vault.door, not self.sealed_vault.opened)]
                    if self.sealed_vault is not None
                    and self.sealed_vault.door in self.explored
                    else []
                )
            ),
            "shrines": sorted(
                (shrine.position, shrine.spent)
                for shrine in self.shrines
                if shrine.effect == "heal"
                and shrine.position in self.explored
            ),
            "features": sorted(
                f.position
                for f in self.biome_features
                if f.position in self.explored

            ),
            "secrets": sorted(
                (secret.door, secret.opened)
                for secret in self.secrets
                if secret.revealed and secret.door in self.explored

            ),
            "ward_shrines": sorted(
                (shrine.position, shrine.spent)
                for shrine in self.shrines
                if shrine.effect == "ward"
                and shrine.position in self.explored
            ),
            "forge_shrines": sorted(
                (shrine.position, shrine.spent)
                for shrine in self.shrines
                if shrine.effect == "forge"
                and shrine.position in self.explored
            ),
            # An unopened boss chest marks once its tile is
            # explored; an opened chest is claimed and unmarked.
            # The sealed vault's chest marks the same way (the two
            # never share a floor: vaults skip boss floors), and a
            # cursed floor's extra chest takes the same slot when
            # neither of those is present.
            "chest": (
                self.boss_chest["position"]
                if self.boss_chest is not None
                and not self.boss_chest["opened"]
                and self.boss_chest["position"] in self.explored
                else self.sealed_vault.chest
                if self.sealed_vault is not None
                and not self.sealed_vault.chest_opened
                and self.sealed_vault.chest in self.explored
                else self.cursed_chest["position"]
                if self.cursed_chest is not None
                and not self.cursed_chest["opened"]
                and self.cursed_chest["position"] in self.explored
                else None

            ),
            "forges": (
                [(self.forge.position, self.forge.spent)]
                if self.forge is not None
                and self.forge.position in self.explored
                else []


            ),
            # Explored merchant only; never hinted at before seen.
            "merchant": (
                self.merchant.position
                if self.merchant is not None
                and self.merchant.position in self.explored
                else None


            ),
            "campfires": sorted(
                (fire.position, fire.spent)
                for fire in self.campfires
                if fire.position in self.explored


            ),
            "god_shrines": (
                [(self.god_shrine.position, self.god_shrine.spent)]
                if self.god_shrine is not None
                and self.god_shrine.position in self.explored
                else []


            ),
            # Aether Font: explored only, and only while unspent;
            # once spent it is inert scenery and, like an opened
            # chest, is claimed and unmarked.
            "aether_font": (
                self.aether_font.position
                if self.aether_font is not None
                and not self.aether_font.spent
                and self.aether_font.position in self.explored
                else None
            ),
            # Wanderers drift, so only a currently visible one is
            # marked; explored memory would point at empty floor.
            "npcs": sorted(
                npc.position
                for npc in self.npcs
                if npc.position in self.visible


            ),
            # Seasonal offering: explored only, and only while
            # seasonal events are on (off hides it everywhere).
            "seasonal": (
                [(self.seasonal_offering, self.seasonal_offering_claimed)]
                if self.active_seasonal_event is not None
                and self.seasonal_offering is not None
                and self.seasonal_offering in self.explored
                else []
            ),
        }
        if self.coop:
            # Partner: hollow diamond (sprites.py); always known
            # to the party, like the active hero marker. Solo
            # markers keep exactly their classic key set.
            markers["partner"] = self.heroes[
                1 - self.active_player
            ].position
        return markers

    def aiming_warning(self) -> str:
        """HUD aiming warning, or ``""`` when nobody visible aims.

        Only enemies the hero can actually see are named (same rule
        as inspect). Shown on the target line in ``draw`` rather
        than the effects line, which has no room beside the minimap
        once status pips ride along.
        """
        if self.party_defeated:
            return ""
        return aiming_tag(
            [
                enemy.name
                for enemy in self.visible_enemies()
                if enemy.aiming
            ]
        )

    def _coop_hud_lines(self, lines: list[str]) -> list[str]:
        """Co-op HUD header/controls: whose turn, both HP bars."""
        if not self.coop:
            return lines
        p1, p2 = self.heroes
        def hp(hero):
            return f"{hero.hp}/{hero.max_hp}" if hero.is_alive else "DOWN"
        lines = list(lines)
        lines[0] = (
            f"{self.active_label} to move · Lvl {self.level} "
            f"{self.difficulty_label} · P1 HP {hp(p1)} · "
            f"P2 HP {hp(p2)} · Foes "
            f"{sum(e.is_alive for e in self.enemies)}"
        )
        lines[-1] = (
            "P1 WASD+letters · P2 arrows/numpad (KP5 wait KP1 heal "
            "KP9 shoot KP. down) · F1 help"
        )
        return lines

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

    # -- floor quest ----------------------------------------------------

    def _mark_bounty_target(self) -> None:
        """Mark one of this floor's elites as the bounty target.

        Own RNG stream (level seed + 35) over the elites in spawn
        order, so the pick is deterministic for the seed and draws
        from no other stream — the floor's layout, spawns, and
        elite rolls are exactly what they would be without the
        quest. The target is an ordinary elite otherwise: same
        stats, same affix, same guaranteed drop; only the mark
        (and the name the quest text carries) is new. Called only
        when the rolled quest is a bounty, which ``choose_quest``
        only offers when an elite actually spawned.
        """
        quest = self.quest
        if quest is None or quest.kind != "bounty":
            return
        elites = [
            enemy
            for enemy in self.enemies
            if enemy.is_elite and enemy.is_alive
        ]
        if not elites:  # pragma: no cover - choose_quest gates this
            return
        rng = random.Random(self._level_seed() + 35)
        target = elites[rng.randrange(len(elites))]
        target.is_bounty = True
        quest.target_name = target.name

    def bounty_target(self) -> Fighter | None:
        """The living bounty-marked elite, if this floor has one."""
        for enemy in self.enemies:
            if enemy.is_bounty and enemy.is_alive:
                return enemy
        return None

    def quest_text(self) -> str:
        """HUD/log line for this floor's optional objective."""
        if self.quest is None:
            return ""
        return self.quest.hud_text(
            enemies_left=sum(e.is_alive for e in self.enemies),
            gold_available=hasattr(self, "gold"),
        )

    def _complete_quest(self) -> None:
        quest = self.quest
        if quest is None or quest.state != "active":
            return
        quest.state = "done"
        if hasattr(self, "gold"):
            amount = REWARD_GOLD[quest.kind]
            self.gold += amount
            self.run_stats.gold_earned += amount
            reward = f"{amount} gold"
        else:
            key, amount = REWARD_ITEM[quest.kind]
            self.inventory[key] = self.inventory.get(key, 0) + amount
            reward = quest.reward_label(gold_available=False)
        self.log.append(
            f"Quest complete: {quest.title}! Reward: {reward}."
        )
        self._play("shrine")
        self.visual_effects.queue_burst("pickup", self.player.position)

    def _update_quest(self, *, descending: bool = False) -> None:
        """Judge the floor quest after a turn (or at the stairs).

        Damage tracking runs for every kind so the untouched
        quest fails the moment HP drops, even if healing later
        masks it. Completion is checked here (kills, vault and
        merchant visits all funnel through turn end); untouched
        completes only when descending.
        """
        quest = self.quest
        if quest is None or quest.state != "active":
            return
        if self.player.hp < quest.last_hp:
            quest.damaged = True
        quest.last_hp = self.player.hp
        if not self.player.is_alive:
            quest.state = "failed"
            return
        if quest.kind == "untouched":
            if quest.damaged:
                quest.state = "failed"
                self.log.append(
                    "Quest missed: Descend untouched "
                    "(you took damage)."
                )
            elif descending:
                self._complete_quest()
            return
        if descending:
            quest.state = "failed"
            self.log.append(f"Quest missed: {quest.title}.")
            return
        if quest.kind == "clear_floor":
            if self.enemies and all(
                not e.is_alive for e in self.enemies
            ):
                self._complete_quest()
        elif quest.kind == "elite_hunter":
            if any(
                e.is_elite and not e.is_alive for e in self.enemies
            ):
                self._complete_quest()
        elif quest.kind == "bounty":
            # Only the marked elite pays — any other elite's
            # death is just a death (and its normal drop).
            target = next(
                (e for e in self.enemies if e.is_bounty), None
            )
            if target is not None and not target.is_alive:
                self._complete_quest()
        elif quest.kind == "find_vault":
            if self.player.position in self.vault_tiles:
                self._complete_quest()
        elif quest.kind == "find_merchant":
            merchant = getattr(self, "merchant", None)
            position = getattr(merchant, "position", None)
            if position is not None and (
                abs(position[0] - self.player.position[0])
                + abs(position[1] - self.player.position[1])
                <= 1
            ):
                self._complete_quest()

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
        if self.arena_active:
            effects.append(
                f"ARENA WAVE {self.arena_wave} SCORE "
                f"{self.arena_score}"
                + (
                    " — choose 1/2/3"
                    if self.arena_awaiting_choice
                    else ""
                )
            )
        if self.tutorial_active:
            effects.append(
                f"TUTORIAL {step_number(self.tutorial_step)}/"
                f"{len(TUTORIAL_STEPS)}: {self.tutorial_prompt()} "
                "Esc skips."
            )
        if self.vent_warning:
            effects.append("VENTS ERUPT NEXT TURN!")
        # Score tag only where it is the goal (Endless) or banked
        # (won Expedition); the Expedition goal itself is named in
        # the menu/help/opening log, keeping this line's width.
        if self.victory_achieved:
            effects.append(f"WON {self.score}")
        elif self.run_mode != DEFAULT_RUN_MODE:
            effects.append(f"SCORE {self.score}")

        if self.daily_modifier is not None:
            effects.append(self.daily_modifier.hud_tag)
        if self.floor_event is not None:
            effects.append(self.floor_event.tag)
        if self.floor_curse is not None:
            effects.append(self.floor_curse.tag)
        if self.speedrun_enabled and self.player.is_alive:
            effects.append(
                f"TIME {format_duration(self.speedrun_elapsed())}"
            )
        if self.active_seasonal_event is not None:
            event = self.active_seasonal_event
            # Festival named always; offering state only once its
            # tile is explored, so the HUD never leaks its place.
            if (
                self.seasonal_offering is not None
                and self.seasonal_offering in self.explored
            ):
                state = (
                    "SPENT" if self.seasonal_offering_claimed else "READY"
                )
                effects.append(f"{event.tag} {event.glyph} {state}")
            else:
                effects.append(f"{event.tag} {event.glyph}")
        if (
            self.class_settings.first_strike_bonus
            and self.first_strike_ready
            and self.player.is_alive
            and not self.tutorial_active
        ):
            effects.append("FIRST STRIKE READY")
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
        for label, turns in (
            ("HASTE", self.haste_turns),
            ("STONE SKIN", self.stone_skin_turns),
            ("WARD", self.ward_turns),
            ("DROWSY", self.feast_turns),
        ):
            if turns > 0:
                effects.append(
                    f"{label} ({turns} "
                    f"{'turn' if turns == 1 else 'turns'} "
                    f"{pip_text(turns)})"
                )
        # Venom on the hero (enemy-inflicted copies would read the
        # same as poison but tick harder; name it distinctly).
        venom = get_status(self.player, "venom")
        if venom is not None:
            effects.append(
                f"VENOMED ({venom.turns_remaining} turns "
                f"{pip_text(venom.turns_remaining)})"

            )
        # Adrenaline and its fatigue crash are real statuses, so
        # they ride this line like the other statuses (the fatigue
        # line states its defense cut, never color alone).
        adrenaline = get_status(self.player, "adrenaline")
        if adrenaline is not None:
            effects.append(
                f"ADRENALINE (foes half pace, "
                f"{adrenaline.turns_remaining} turns "
                f"{pip_text(adrenaline.turns_remaining)})"
            )
        fatigue = get_status(self.player, "fatigue")
        if fatigue is not None:
            effects.append(
                f"FATIGUED ({fatigue.defense_delta:+d} defense, "
                f"{fatigue.turns_remaining} turns "
                f"{pip_text(fatigue.turns_remaining)})"
            )
        if is_wild_depth(self.level) and not self.tutorial_active:
            # Telegraphed risk: the exact surge chance rides the
            # HUD for the whole floor, so a scroll read is never
            # a surprise gamble (see core/wild_magic.py).
            effects.append(
                f"WILD MAGIC {surge_percent(self.level)}% scroll surge"
            )

        # An explored shrine is named in the HUD (ready vs spent) so
        # its state is never color/glyph alone; an unexplored shrine
        # is never hinted at.
        explored_shrines = [
            shrine for shrine in self.shrines
            if shrine.position in self.explored
        ]
        # One tag per kind present, healing first, so a ward or
        # forge shrine never hides behind (or masquerades as) a
        # healing shrine.
        for effect, label in (
            ("heal", "SHRINE"),
            ("ward", "WARD"),
            ("forge", "FORGE SHRINE"),
        ):
            kind = [s for s in explored_shrines if s.effect == effect]
            if not kind:
                continue
            ready = next((s for s in kind if not s.spent), None)
            shown = ready if ready is not None else kind[0]
            state = "READY" if ready is not None else "SPENT"
            effects.append(f"{label} {shown.glyph} {state}")
        if self.forge is not None and self.forge.position in self.explored:
            state = "SPENT" if self.forge.spent else "READY"
            effects.append(f"FORGE {FORGE_GLYPH} {state}")
        explored_fires = [
            fire for fire in self.campfires
            if fire.position in self.explored
        ]
        if explored_fires:
            fire = explored_fires[0]
            effects.append(
                f"CAMPFIRE c {'SPENT' if fire.spent else 'READY'}"
            )
        if (
            self.god_shrine is not None
            and self.god_shrine.position in self.explored
        ):
            state = "SPENT" if self.god_shrine.spent else "READY"
            effects.append(f"GOD Ω {state}")
        if self.patron is not None:
            effects.append(f"PATRON {self.patron.name.upper()}")

        # Quest tracker rides after tutorial/event tags, before
        # statuses; with real status/shrine tags beside it, it
        # compacts to "QUEST n/5" so the line fits the minimap.
        quest_tag = self.quest_tracker_text(compact=bool(effects))
        if quest_tag:
            insert_at = int(self.tutorial_active) + int(
                self.floor_event is not None
            )
            effects.insert(insert_at, quest_tag)
        # Ability cooldowns ride on the effects line (key, flavored
        # name, ready/pips) so they are always visible; with no
        # status effects the tag stands alone instead of a
        # "No status effects" filler, which keeps the line beside
        # the minimap. On death the share line stands alone.
        if self.party_defeated:
            status_text = self.share_summary_line()
        else:
            ability_text = self.ability_hud_text()
            if self.daily_modifier is not None:
                # With a daily tag riding along, the ability
                # segment compacts so the worst case still fits
                # beside the minimap (mirrors the branch-era
                # large-text hint drop).
                ability_text = ability_text.replace(" / ", "/")
            status_text = "  ".join([*effects, ability_text])

        if self.arena_active:
            level_tag = f"Arena W{self.arena_wave}"
            seed_tag = f"Score {self.arena_score}"
        else:
            level_tag = self.t("hud_level", level=self.level)
            seed_tag = (
                f"{'Daily seed' if self.daily else 'Seed'} {self.seed}"
            )
        return self._coop_hud_lines([
            (
                f"{level_tag} {self.difficulty_label}"
                f"{' A' + str(self.ascension) if self.ascension else ''} "
                f"{self.hero_class_label} "
                f"{seed_tag} "
                f"{self.t('hud_foes', count=sum(e.is_alive for e in self.enemies))}"
            ),
            (
                f"{self.t('hud_heal_count', count=self.potion_count())}  "
                f"Regen {self.regeneration_potion_count()}  "
                f"Stun {self.stun_bomb_count()}  "
                f"Frost {self.frost_bomb_count()}  "
                f"Blink {self.blink_scroll_count()}  "
                f"Smoke {self.smoke_bomb_count()}  "
                f"Arrows {self.arrow_count()}  "
                f"Keys {self.key_count()}  "
                f"Antidote {self.antidote_count()}  "
                f"Gold: {self.gold}  "
                f"{self._key_text('help')} help"

            ),
            status_text,
        ])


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


def _ui_font(game: Game, font: pygame.font.Font) -> pygame.font.Font:
    """HUD/menu font for the game's UI scale + large-text combo.

    At 100% without large text this is the caller's base font, so
    the historical layout is pixel-identical; otherwise a scaled
    font (bold under large text, 24px floor, 30px cap — see
    core/ui_scale.py). Board glyphs/minimap keep the base font:
    tiles stay 24px at every scale.
    """
    if game.ui_scale == 100 and not game.large_text:
        return font
    return pygame.font.SysFont(
        None,
        ui_font_size(game.ui_scale, large_text=game.large_text),
        bold=game.large_text,
    )


# A scaled panel stays single-column while it fits at a readable
# size. Below this size the same content is set in two columns
# instead of shrinking further: the merged help text runs to 40+
# lines that do not wrap at panel width, so its single column is
# still taller than the window at the 14px floor (line count, not
# line width, is what overflows).
_PANEL_READABLE_SIZE = 18
_PANEL_FONT_FLOOR = 14
_PANEL_COLUMN_GUTTER = 24


def _panel_attempt(
    lines: list[str],
    size: int,
    *,
    bold: bool,
    wrap_width: int,
    columns: int,
    spacing_extra: int,
    height_pad: int,
) -> tuple[pygame.font.Font, list[tuple[str, int]], int, int, int]:
    """One scaled-panel layout candidate at ``size``.

    Returns (font, wrapped rows, spacing, height, rows per
    column). Rows stay in source order across columns: column
    one takes the first ``rows per column`` rows, column two
    the rest, so reading order is down, then across.
    """
    panel_font = pygame.font.SysFont(None, size, bold=bold)
    rows = wrap_lines(
        lines, wrap_width, lambda text: panel_font.size(text)[0]
    )
    spacing = size + spacing_extra
    rows_per_column = -(-len(rows) // columns)
    height = height_pad + rows_per_column * spacing
    return panel_font, rows, spacing, height, rows_per_column


def _scaled_panel_layout(
    lines: list[str],
    game: Game,
    screen_height: int,
    *,
    width: int,
    spacing_extra: int,
    height_pad: int,
    bold: bool = False,
) -> tuple[
    pygame.font.Font, list[tuple[str, int]], tuple[int, int, int, int],
    int, int, int, int,
]:
    """Full scaled-panel layout, including column geometry.

    Returns (font, rows, rect, spacing, columns, rows per
    column, column width). Single column first (the historical
    look): the font shrinks a point at a time until the wrapped
    panel fits the window. A panel that only fits below
    ``_PANEL_READABLE_SIZE`` single-column is retried in two
    columns from the requested size down, and the two-column
    layout wins whenever it fits at a larger size than the
    single column can — long overlays stay readable instead of
    bottoming out at the floor still too tall.
    """
    large = game.large_text or bold
    requested = ui_font_size(game.ui_scale, large_text=large)
    budget = screen_height - 24
    column_width = (width - 48 - _PANEL_COLUMN_GUTTER) // 2

    def attempt(size: int, columns: int):
        return _panel_attempt(
            lines, size, bold=large,
            wrap_width=width - 48 if columns == 1 else column_width,
            columns=columns, spacing_extra=spacing_extra,
            height_pad=height_pad,
        )

    def largest_fit(columns: int, floor: int):
        for size in range(requested, floor - 1, -1):
            result = attempt(size, columns)
            if result[3] <= budget:
                return size, result
        return None, None

    columns = 1
    _size, chosen = largest_fit(1, _PANEL_READABLE_SIZE)
    if chosen is None:
        one_size, one = largest_fit(1, _PANEL_FONT_FLOOR)
        two_size, two = largest_fit(2, _PANEL_FONT_FLOOR)
        if two is not None and (one is None or two_size > one_size):
            columns, chosen = 2, two
        elif one is not None:
            chosen = one
        elif two is not None:
            columns, chosen = 2, two
        else:
            # Nothing fits even at the floor: keep the shorter
            # of the two floor layouts (historical best effort).
            one_floor = attempt(_PANEL_FONT_FLOOR, 1)
            two_floor = attempt(_PANEL_FONT_FLOOR, 2)
            if two_floor[3] < one_floor[3]:
                columns, chosen = 2, two_floor
            else:
                chosen = one_floor
    panel_font, rows, spacing, height, rows_per_column = chosen
    board_height = GRID_HEIGHT * TILE_SIZE
    area = board_height if height <= board_height - 24 else screen_height
    left = (GRID_WIDTH * TILE_SIZE - width) // 2
    top = max(12, (area - height) // 2)
    rect = (left, top, width, height)
    return (
        panel_font, rows, rect, spacing, columns, rows_per_column,
        column_width,
    )


def _scaled_panel(
    lines: list[str],
    game: Game,
    screen_height: int,
    *,
    width: int,
    spacing_extra: int,
    height_pad: int,
    bold: bool = False,
) -> tuple[pygame.font.Font, list[tuple[str, int]], tuple[int, int, int, int], int]:
    """Wrapped panel layout for UI scale above 100%.

    Lines word-wrap to the panel width (never truncated); if the
    wrapped panel would exceed the window height the font shrinks
    a point at a time until it fits, and a panel that would have
    to shrink below a readable size is set in two columns instead
    (see ``_scaled_panel_layout``), so every line stays readable.
    Centered over the board when it fits there, over the whole
    window (board + HUD) when it does not.
    """
    panel_font, rows, rect, spacing, _columns, _rpc, _cw = (
        _scaled_panel_layout(
            lines, game, screen_height, width=width,
            spacing_extra=spacing_extra, height_pad=height_pad,
            bold=bold,
        )
    )
    return panel_font, rows, rect, spacing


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
    motion, absent in shapes/high-contrast), and screen-space
    floors carry a second dressing layer — runner rugs, mosaic
    medallions, drain grates, and bone piles by biome
    (core/floor_variety.py; hash-placed).
    Visible torches, items, shrines, stairs, and magic
    spill wide soft bloom halos from cached
    radial sprites (core/bloom.py; visible sources only, alpha
    capped and scaled by effects intensity/brightness, pulse
    stilled by reduced motion, absent in shapes/high-contrast;
    the vignette feather is the smoothstep curve there too).
    Picked-up items arc a kind-shaped mote (circle potion,
    triangle ammo, square bomb, shield armor, ...) from the
    pickup tile to the HUD line that counts them, with a soft
    trail and arrival ring (core/pickup_fly.py; shape encodes
    kind, not color alone; reduced motion is instant, effects
    intensity 0 removes it, shapes keeps a simple diamond
    mote). Drawn over the HUD, under menus/overlays.
    Each biome below the crypt has its own weather (core/weather.py; mossy rain drips with
    splash rings, ember ash fall under the drifting ashfall motes,
    frost breath puffs over mist,
    aether aurora ribbons; visible tiles only, alpha scaled by
    effects intensity, frozen and dimmed by reduced motion,
    absent in shapes/high-contrast and the tutorial).
    Wet floor — puddle patches, single-tile puddles, and hash-placed damp tiles — rings with occasional expanding ripples (core/puddle_ripples.py; visible tiles only, alpha scaled by effects intensity, stilled to a faint static ring by reduced motion, absent in shapes/high-contrast).
    Explored wall front faces carry sparse hash-placed dressing —
    branching cracks, climbing vines, narrow pennants, unlit iron
    sconces, mixed by biome and weathering with depth
    (core/wall_variety.py; front faces only, kept off torches/
    grates/doors/banners with a one-tile gap, under vignette/
    entities/telegraphs, alpha scaled by effects intensity,
    absent in shapes/high-contrast/tutorial).
    The HUD carries a buff/debuff chip bar with graphical cooldown pips, damaged visible enemies get HP mini-bars, and aiming shows an exact damage forecast plate plus a hatched forecast chunk on the target's bar (core/hud_polish.py; both renderers, shape + text).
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
        [
            (hero, True, hero.position in game.visible)
            for hero in game.heroes[: game.player_count]
        ]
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
    # A torch/grate on the fake wall (or inside the chamber)
    # would mark the secret before discovery: exclude both.
    secret_tiles = {
        tile
        for secret in game.secrets
        for tile in (secret.door, *secret.tiles)
    }
    wall_torches = [
        position
        for position in wall_torch_positions(game.grid, game._level_seed())
        if position not in door_tiles
        and position not in game.pillars
        and position not in secret_tiles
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
            exclude=set(wall_torches) | door_tiles | set(game.pillars)
            | secret_tiles,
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
    seasonal_event = game.active_seasonal_event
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
    floor_decor = None
    decor_excluded: frozenset[tuple[int, int]] = frozenset()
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
        decor_excluded = frozenset(
            door_tiles
            | set(wall_torches)
            | set(game.decor)
            | {game.stairs}
            | {shrine.position for shrine in game.shrines}
        )
        floor_decor = room_decor(
            game.grid,
            game.rooms,
            seed=game._level_seed(),
            biome_key=biome.key,
            depth=game.level,
            excluded=decor_excluded,
        )
        draw_room_decor(
            board,
            floor_decor,
            tile=TILE_SIZE,
            mode=mode,
            palette=palette,
            biome_key=biome.key,
            explored=game.explored,
            visible=game.visible,
        )
        # Floor variety 2 (core/floor_variety.py): runner rugs,
        # mosaic medallions, drain grates, and bone piles, the
        # second dressing layer beside the room rugs/banners.
        # Hash-placed like the room dressing — no RNG stream, no
        # save field — and kept off every claimed tile plus the
        # rugs/patches just drawn, so the layers never stack.
        # Explored-only, dimmed from memory, alpha scaled by
        # effects intensity (0 removes it), under the vignette
        # and everything readable; tutorial stays bare.
        draw_floor_variety(
            board,
            floor_variety(
                game.grid,
                game.rooms,
                seed=game._level_seed(),
                biome_key=biome.key,
                depth=game.level,
                excluded=decor_excluded
                | {tile for rug in floor_decor.rugs for tile in rug.tiles}
                | {tile for patch in floor_decor.patches for tile in patch.tiles},
            ),
            tile=TILE_SIZE,
            mode=mode,
            palette=palette,
            biome_key=biome.key,
            explored=game.explored,
            visible=game.visible,
            intensity=game.effects_intensity,
        )
        if not high_contrast:
            # Wall-face variety (core/wall_variety.py): sparse
            # cracks, vines, pennants, and unlit sconces on
            # explored front faces, mixed by biome and
            # weathering with depth — hash-placed, no RNG
            # stream, no save field. Kept off torches, grates,
            # doors, pillars, room-decor banners, and the wall
            # above stairs/shrines, with a one-tile gap between
            # dressed faces; over tiles/dressing but under the
            # vignette/grade and everything readable. Alpha
            # follows effects intensity (0 removes it); memory
            # faces draw dimmed. The tutorial room stays bare.
            draw_wall_dressing(
                board,
                resolve_wall_dressing(
                    game.grid,
                    game.explored,
                    game.visible,
                    seed=game._level_seed(),
                    biome_key=biome.key,
                    depth=game.level,
                    intensity=game.effects_intensity,
                    excluded=frozenset(
                        door_tiles
                        | set(wall_torches)
                        | set(wall_grates)
                        | set(game.pillars)
                        | set(game.decor)
                        | {game.stairs}
                        | {shrine.position for shrine in game.shrines}
                        | {banner.position for banner in floor_decor.banners}
                    ),
                ),
                tile=TILE_SIZE,
                mode=mode,
                palette=palette,
                biome_key=biome.key,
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
    if lit and not game.tutorial_active:
        # Per-biome weather (core/weather.py): mossy rain drips
        # landing as splash rings, ember ash fall, frost breath
        # over mist, aether aurora ribbons. Visible tiles only
        # (the renderer re-checks per mark/segment), alpha
        # follows effects intensity (0 removes it), reduced
        # motion freezes and dims it. Above tiles/dressing/
        # shafts/wet floor; below torches, entities,
        # telegraphs, and markers. The Stone Crypt has no
        # weather and the tutorial room stays clear.
        draw_weather(
            board,
            weather_marks(
                biome.key,
                now_ms,
                game.player.position,
                reduced_motion=game.reduced_motion,
                intensity=game.effects_intensity,
            ),
            tile=TILE_SIZE, mode=mode, palette=palette,
            visible=game.visible,
        )
    if seasonal_event is not None and sprites_mode and not high_contrast:
        # Festival motes above the biome atmosphere, below
        # torches/entities/markers; visible tiles only, reduced
        # motion stills them. High contrast suppresses them so
        # contrast never depends on dressing.
        draw_seasonal_particles(
            board,
            [
                particle
                for particle in seasonal_particles(
                    seasonal_event,
                    now_ms,
                    game.player.position,
                    reduced_motion=game.reduced_motion,
                )
                if (int(particle[0]), int(particle[1])) in game.visible
            ],
            seasonal_event,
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
    if game.stairs in game.visible and not game.arena_active:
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
    if game.stairs in game.explored and not game.arena_active:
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
    for secret in game.secrets:
        # Nothing secret draws before discovery: the fake wall is
        # an ordinary wall tile until revealed, and the chest and
        # chamber trim wait until the door has been opened.
        if secret.revealed and secret.door in game.explored:
            draw_secret_door(
                board, secret, font, tile=TILE_SIZE, mode=mode,
                dimmed=secret.door not in game.visible, palette=palette,
            )
        if secret.opened:
            for position in secret.tiles:
                if position in game.explored:
                    draw_vault_trim(
                        board, position, tile=TILE_SIZE, mode=mode,
                        dimmed=position not in game.visible,
                    )
            if secret.chest in game.explored:
                draw_chest(
                    board, secret, font, tile=TILE_SIZE, mode=mode,
                    dimmed=secret.chest not in game.visible,
                    palette=palette,
                )
    if game.sealed_vault is not None:
        # The sealed vault advertises itself (the opposite of the
        # secret room): the sealed door draws as soon as its tile
        # is explored, the chamber trim and chest once seen.
        vault = game.sealed_vault
        if vault.door in game.explored:
            draw_sealed_door(
                board, vault, font, tile=TILE_SIZE, mode=mode,
                dimmed=vault.door not in game.visible, palette=palette,
            )
        for position in vault.tiles:
            if position in game.explored:
                draw_vault_trim(
                    board, position, tile=TILE_SIZE, mode=mode,
                    dimmed=position not in game.visible,
                )
        if vault.chest in game.explored:
            draw_chest(
                board, vault, font, tile=TILE_SIZE, mode=mode,
                dimmed=vault.chest not in game.visible,
                palette=palette,
            )
    # Room variety: explored-only like doors/stairs, dimmed from
    # memory, so none of it ever reveals unseen layout.
    for position, kind in game.decor.items():
        if position in game.explored:
            draw_decor(
                board, position, kind, tile=TILE_SIZE, mode=mode,
                dimmed=position not in game.visible,
            )
    for feature in game.biome_features:
        if feature.position in game.explored:
            draw_biome_feature(
                board, feature, font, tile=TILE_SIZE, mode=mode,
                dimmed=feature.position not in game.visible,
                palette=palette,
                vent_warning=game.vent_warning,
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
    if floor_decor is not None:
        # Puddle ripples (core/puddle_ripples.py): occasional
        # expanding rings on standing water — puddle patches and
        # single-tile puddles — plus sparse hash-placed damp
        # tiles in drier biomes. Visible tiles only, so memory
        # stays still and unseen layout is never marked; alpha
        # follows effects intensity (0 removes them), reduced
        # motion stills each tile to one faint static ring, and
        # shapes/high-contrast draw nothing. Drawn after the
        # single-tile decor (whose opaque puddle ellipse would
        # otherwise cover a young ring) but under entities and
        # telegraphs; rings stay inside their tile, and damp never
        # lands on a rug or a claimed tile, so nothing readable is
        # ever ringed over.
        draw_puddle_ripples(
            board,
            resolve_puddle_ripples(
                puddle_wet_tiles(
                    floor_decor.patches,
                    grid=game.grid,
                    seed=game._level_seed(),
                    biome_key=biome.key,
                    depth=game.level,
                    excluded=decor_excluded
                    | {
                        tile_position
                        for rug in floor_decor.rugs
                        for tile_position in rug.tiles
                    },
                    extra_puddle_tiles=[
                        position
                        for position, kind in game.decor.items()
                        if kind == "puddle"
                    ],
                ),
                game.visible,
                now_ms,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
                grid=game.grid,
            ),
            tile=TILE_SIZE,
            mode=mode,
            palette=palette,
        )
    if seasonal_event is not None:
        # Festival motifs: hash-placed, explored-only and dimmed
        # from memory like biome decor, never on a tile that
        # already says something (stairs/offering/shrines/traps/
        # doors/decor/vault/items/enemies/hero).
        seasonal_excluded = {
            game.stairs,
            game.player.position,
            *game.decor,
            *game.vault_tiles,
        }
        if game.seasonal_offering is not None:
            seasonal_excluded.add(game.seasonal_offering)
        seasonal_excluded.update(s.position for s in game.shrines)
        seasonal_excluded.update(t.position for t in game.traps)
        seasonal_excluded.update(d.position for d in game.doors)
        seasonal_excluded.update(d.alcove for d in game.doors)
        seasonal_excluded.update(item.position for item in game.items)
        seasonal_excluded.update(
            enemy.position for enemy in game.enemies if enemy.is_alive
        )
        for position in seasonal_decor_tiles(
            seasonal_event,
            seed=game.seed,
            level=game.level,
            grid=game.grid,
            excluded=seasonal_excluded,
        ):
            if position in game.explored:
                draw_seasonal_decor(
                    board, position, seasonal_event, font,
                    tile=TILE_SIZE, mode=mode, palette=palette,
                    dimmed=position not in game.visible,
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

    for fire in game.campfires:
        if not fire.spent and fire.position in game.visible:
            draw_glow(
                board, fire.position,
                semantic_color(palette, "campfire"),
                tile=TILE_SIZE, mode=mode,
                strength=glow_pulse(
                    now_ms,
                    fire.position[0] * 31 + fire.position[1] * 17,
                    reduced_motion=game.reduced_motion,
                ),
            )
            # drawn in both renderers while the fire is ready.
            # Safe-zone outline: the truce boundary is information,
            # drawn in both renderers while the fire is ready.
            zone = safe_tiles(fire)
            xs = [tile[0] for tile in zone]
            ys = [tile[1] for tile in zone]
            pygame.draw.rect(
                board,
                semantic_color(palette, "campfire"),
                (
                    min(xs) * TILE_SIZE + 1,
                    min(ys) * TILE_SIZE + 1,
                    (max(xs) - min(xs) + 1) * TILE_SIZE - 2,
                    (max(ys) - min(ys) + 1) * TILE_SIZE - 2,
                ),
                1,
            )
    if (
        game.aether_font is not None
        and not game.aether_font.spent
        and game.aether_font.position in game.visible
    ):
        draw_glow(
            board, game.aether_font.position,
            game.aether_font.color,
            tile=TILE_SIZE, mode=mode,
            strength=glow_pulse(
                now_ms,
                game.aether_font.position[0] * 31
                + game.aether_font.position[1] * 17,
                reduced_motion=game.reduced_motion,
            ),
        )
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

    if game.merchant is not None and game.merchant.position in game.visible:
        draw_glow(
            board, game.merchant.position,
            semantic_color(palette, "merchant"),
            tile=TILE_SIZE, mode=mode,
            strength=glow_pulse(
                now_ms,
                game.merchant.position[0] * 31
                + game.merchant.position[1] * 17,
                reduced_motion=game.reduced_motion,
            ),
        )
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


    for npc in game.npcs:
        if npc.position in game.visible:
            draw_glow(
                board, npc.position,
                semantic_color(palette, "npc"),
                tile=TILE_SIZE, mode=mode,
                strength=glow_pulse(
                    now_ms,
                    npc.position[0] * 31 + npc.position[1] * 17,
                    reduced_motion=game.reduced_motion,
                ),
            )

    if (
        seasonal_event is not None
        and game.seasonal_offering is not None
        and not game.seasonal_offering_claimed
        and game.seasonal_offering in game.visible
    ):
        draw_glow(
            board, game.seasonal_offering,
            seasonal_colors(seasonal_event, palette)[0],
            tile=TILE_SIZE, mode=mode,
            strength=glow_pulse(
                now_ms,
                game.seasonal_offering[0] * 31
                + game.seasonal_offering[1] * 17,
                reduced_motion=game.reduced_motion,
            ),
        )
    entities: list[tuple[float, float, int, Callable[[], None]]] = []
    if (
        seasonal_event is not None
        and game.seasonal_offering is not None
        and game.seasonal_offering in game.explored
    ):
        offering = game.seasonal_offering
        entities.append((
            offering[1], offering[0], 0,
            functools.partial(
                draw_seasonal_offering,
                board, offering, seasonal_event, font,
                tile=TILE_SIZE, mode=mode, palette=palette,
                dimmed=offering not in game.visible,
                claimed=game.seasonal_offering_claimed,
            ),
        ))
    for fire in game.campfires:
        if fire.position in game.explored:
            entities.append((
                fire.position[1], fire.position[0], 0,
                functools.partial(
                    draw_campfire,
                    board, fire, font, tile=TILE_SIZE, mode=mode,
                    dimmed=fire.position not in game.visible,
                    palette=palette, now_ms=now_ms,
                    reduced_motion=game.reduced_motion,
                ),
            ))
    for shrine in game.shrines:
        if shrine.position in game.explored:
            entities.append((
                shrine.position[1], shrine.position[0], 0,
                functools.partial(
                    draw_shrine,
                    board, shrine, font, tile=TILE_SIZE, mode=mode,
                    dimmed=shrine.position not in game.visible,
                    palette=palette,
                ),
            ))
    if (
        game.aether_font is not None
        and game.aether_font.position in game.explored
    ):
        aether_font = game.aether_font
        entities.append((
            aether_font.position[1], aether_font.position[0], 0,
            functools.partial(
                draw_aether_font,
                board, aether_font, font, tile=TILE_SIZE, mode=mode,
                dimmed=aether_font.position not in game.visible,
                palette=palette,
                channel=(
                    game.font_channel
                    if game.player.position == aether_font.position
                    else 0
                ),
            ),
        ))
    if game.forge is not None and game.forge.position in game.explored:
        forge = game.forge
        entities.append((
            forge.position[1], forge.position[0], 0,
            functools.partial(
                draw_forge,
                board, forge, font, tile=TILE_SIZE, mode=mode,
                dimmed=forge.position not in game.visible,
                palette=palette,
            ),
        ))
    if (
        game.god_shrine is not None
        and game.god_shrine.position in game.explored
    ):
        god_shrine = game.god_shrine
        entities.append((
            god_shrine.position[1], god_shrine.position[0], 0,
            functools.partial(
                draw_god_shrine,
                board, god_shrine, font, tile=TILE_SIZE, mode=mode,
                dimmed=god_shrine.position not in game.visible,

                palette=palette,
            ),
        ))
    for item in game.items:
        if item.position in game.visible:
            entities.append((
                item.position[1], item.position[0], 1,
                functools.partial(
                    draw_item,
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
            functools.partial(
                draw_chest,
                board,
                SimpleNamespace(
                    chest=chest_position, chest_opened=False
                ),
                font, tile=TILE_SIZE, mode=mode,
                dimmed=chest_position not in game.visible,
                palette=palette,
            ),
        ))
    if (
        game.cursed_chest is not None
        and not game.cursed_chest["opened"]
        and game.cursed_chest["position"] in game.explored
    ):
        cursed_position = game.cursed_chest["position"]
        entities.append((
            cursed_position[1], cursed_position[0], 1,
            functools.partial(
                draw_chest,
                board,
                SimpleNamespace(
                    chest=cursed_position, chest_opened=False
                ),
                font, tile=TILE_SIZE, mode=mode,
                dimmed=cursed_position not in game.visible,
                palette=palette,
            ),
        ))

    for npc in game.npcs:
        # Visible only: wanderers drift, so explored memory would
        # draw them on floor they have already left.
        if npc.position in game.visible:
            entities.append((
                npc.position[1], npc.position[0], 2,
                functools.partial(
                    draw_npc,
                    board, npc, font, tile=TILE_SIZE, mode=mode,
                    palette=palette, badge=game.npc_badge(npc),
                    now_ms=now_ms,
                    reduced_motion=game.reduced_motion,
                ),
            ))

    # The companion hovers/trots in the entity pass, under
    # fighters sharing its tile; visible tiles only, and never
    # on the difficulty menu. The sprite floats; the pup walks.
    if (
        game.companion_enabled
        and not game.choosing_difficulty
        and game.companion.position in game.visible
    ):
        draw_companion_fn = (
            draw_pup if game.companion_kind == "pup" else draw_companion
        )
        entities.append((
            game.companion.position[1], game.companion.position[0], 2,
            lambda: draw_companion_fn(
                board, game.companion.position, font, tile=TILE_SIZE,
                mode=mode, palette=palette, now_ms=now_ms,
                reduced_motion=game.reduced_motion,
            ),
        ))
    # Fighters depth-sort by where they are drawn (glide position),
    # so crossing a row boundary mid-glide never pops the painter
    # order a frame before the sprite arrives.

    if game.merchant is not None and game.merchant.position in game.explored:
        # Explored merchant stays drawn from memory (dimmed), like
        # shrines; unexplored merchants draw nothing.
        merchant = game.merchant
        entities.append((
            merchant.position[1], merchant.position[0], 2,
            lambda: draw_merchant(
                board, merchant, font, tile=TILE_SIZE, mode=mode,
                dimmed=merchant.position not in game.visible,
                palette=palette,
            ),
        ))

    for enemy in game.enemies:
        if enemy.is_alive and enemy.position in game.visible:
            visual = game.visual_effects.visual_position(
                enemy, now_ms, tile_size=TILE_SIZE,
                reduced_motion=game.reduced_motion,
            )
            entities.append((visual[1], visual[0], 2, fighter_draw(enemy, False)))
    for hero in game.heroes[: game.player_count]:
        if hero.is_alive and hero.position in game.visible:
            visual = game.visual_effects.visual_position(
                hero, now_ms, tile_size=TILE_SIZE,
                reduced_motion=game.reduced_motion,
            )
            entities.append(
                (visual[1], visual[0], 3, fighter_draw(hero, True))
            )
    for _row, _col, _layer, draw_entity in sorted(
        entities, key=lambda entry: entry[:3]
    ):
        draw_entity()
    if game.coop:
        # Identity by label + ring, never color alone: each hero
        # wears P1/P2, the active hero gets a white ring, and a
        # fallen partner stays visible as a faded X marker.
        for index, hero in enumerate(game.heroes):
            if hero.position not in game.visible:
                continue
            cx = hero.position[0] * TILE_SIZE + TILE_SIZE // 2
            cy = hero.position[1] * TILE_SIZE + TILE_SIZE // 2
            if not hero.is_alive:
                pygame.draw.line(
                    board, (200, 200, 210), (cx - 6, cy - 6),
                    (cx + 6, cy + 6), 3,
                )
                pygame.draw.line(
                    board, (200, 200, 210), (cx + 6, cy - 6),
                    (cx - 6, cy + 6), 3,
                )
            if index == game.active_player and hero.is_alive:
                pygame.draw.circle(
                    board, (255, 255, 255), (cx, cy),
                    TILE_SIZE // 2 - 1, 2,
                )
            label = font.render(
                player_label(index), True, PLAYER_COLORS[index]
            )
            lx = cx - label.get_width() // 2
            ly = max(0, cy - TILE_SIZE - 4)
            pygame.draw.rect(
                board, (10, 10, 16),
                (lx - 2, ly - 1, label.get_width() + 4,
                 label.get_height() + 2),
            )
            board.blit(label, (lx, ly))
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
    floater_font = _ui_font(game, font)
    for position, text, heal, rise, alpha in game.visual_effects.floaters(
        now_ms, reduced_motion=game.reduced_motion, include_crit=False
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
    # Crit pops (core/crit_pop.py): heavy/noted hits pop larger
    # with a starburst/ring/sparks and "!"; intensity 0 resolves
    # inactive and the renderer draws the classic number.
    for position, text, rise, alpha, state in (
        game.visual_effects.crit_floaters(
            now_ms, intensity=game.effects_intensity,
            reduced_motion=game.reduced_motion,
        )
    ):
        draw_crit_floater(
            board, position, text, floater_font, tile=TILE_SIZE,
            mode=mode, state=state, rise=rise, alpha=alpha,
            palette=palette,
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
    # Boss slam/charge telegraph: hatched danger tiles for a visible
    # boss winding up a special (core/boss_mechanics.py), same pass
    # and shape language as the aim/explosion markers.
    boss = game.living_boss()
    draw_boss_telegraphs(
        board,
        (
            [(boss.position, game.boss_danger_tiles())]
            if boss is not None
            and boss.boss_telegraph_kind
            and boss.position in game.visible
            else []
        ),
        game.visible,
        font,
        tile=TILE_SIZE,
        palette=palette,
        now_ms=now_ms,
        reduced_motion=game.reduced_motion,
    )

    # Click-to-move route: dots on the remaining queued tiles and
    # a ring on the destination, above lighting/entities so the
    # walk the tap ordered is always readable. Shape, not color
    # alone (dots + ring), in both renderers and palettes; the
    # route only ever crosses explored floor (core/touch.py).
    if game.touch_path:
        for tile_x, tile_y in game.touch_path:
            pygame.draw.circle(
                board,
                color_target,
                (
                    tile_x * TILE_SIZE + TILE_SIZE // 2,
                    tile_y * TILE_SIZE + TILE_SIZE // 2,
                ),
                3,
            )
        if game.touch_destination is not None:
            dest_x, dest_y = game.touch_destination
            pygame.draw.circle(
                board,
                color_target,
                (
                    dest_x * TILE_SIZE + TILE_SIZE // 2,
                    dest_y * TILE_SIZE + TILE_SIZE // 2,
                ),
                TILE_SIZE // 2 - 2,
                2,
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

    # Enemy HP mini-bars (core/hud_polish.py): damaged visible
    # foes (plus the selected/inspected target at any HP) get a
    # ticked bar on their tile's top edge, under the markers.
    # Visible-only, so a bar can never report an unseen enemy;
    # the selected target's bar hatches the forecast chunk.
    forecast = (
        game.target_forecast()
        if game.targeting_mode
        and game.selected_target is not None
        and game.selected_target.position in game.visible
        else None
    )
    for enemy in game.enemies:
        if not enemy.is_alive or enemy.position not in game.visible:
            continue
        highlighted = enemy is game.selected_target and (
            game.targeting_mode
        ) or (
            game.overlay == "inspect" and enemy is game.inspected
        )
        draw_enemy_hp_bar(
            board,
            visual_center(enemy),
            enemy_hp_bar(
                enemy.hp, enemy.max_hp, highlighted=highlighted
            ),
            palette=palette,
            tile=TILE_SIZE,
            wide=enemy.is_boss or enemy.is_elite,
            forecast_after=(
                forecast.fraction_after
                if forecast is not None
                and enemy is game.selected_target
                else None
            ),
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
        if forecast is not None:
            # Exact damage plate above the label; the full
            # sentence rides the HUD target line and the log.
            draw_forecast_plate(
                board,
                center,
                forecast,
                font,
                palette=palette,
                board_width=GRID_WIDTH * TILE_SIZE,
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
    if not game.party_defeated and game.smoke_turns > 0:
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

    # Chromatic hit flash: channel-split ghost of the board
    # region only (HUD never splits), under the vignette/arc/
    # chevron so information cues stay crisp on top of the juice.
    if not game.choosing_difficulty:
        apply_chromatic_flash(
            screen,
            (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE),
            game.visual_effects.chromatic_flash(
                now_ms,
                enabled=game.chromatic_flash,
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            ),
            mode=mode,
            palette=palette,
        )

    # Low-health vignette (#45): board edges only, fixed to the
    # screen (shake-proof), under HUD/menus/overlays. Steady under
    # reduced motion; brackets + LOW HP plate carry it beyond color.
    if game.player.is_alive and not game.choosing_difficulty:
        # Vignette follows the active hero (camera focus).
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

    # Damage-direction arcs + heal glow (core/screen_effects.py):
    # the wide peripheral arc under the precise chevron, and the
    # soft heal confirmation. Fixed to the screen like the
    # vignette, under HUD/menus/overlays; raw intensity with an
    # information floor, steady/short under reduced motion.
    if not game.choosing_difficulty:
        draw_damage_arcs(
            screen,
            game.visual_effects.damage_arcs(
                now_ms,
                board_size_px=(
                    GRID_WIDTH * TILE_SIZE,
                    GRID_HEIGHT * TILE_SIZE,
                ),
                intensity=game.effects_intensity,
                reduced_motion=game.reduced_motion,
            ),
            palette=palette,
        )
        if game.player.is_alive:
            draw_heal_glow(
                screen,
                (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE),
                (
                    round(hero_x * TILE_SIZE) + TILE_SIZE // 2,
                    round(hero_y * TILE_SIZE) + TILE_SIZE // 2,
                ),
                game.visual_effects.heal_glow(
                    now_ms,
                    intensity=game.effects_intensity,
                    reduced_motion=game.reduced_motion,
                    tile_size=TILE_SIZE,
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
    boss_bar_visible = False
    if not game.party_defeated and not game.choosing_difficulty:
        # Boss intro cinematic: ~1.2s letterbox + name banner on
        # first sighting, under the boss bar so the bar stays
        # readable over the letterbox. Real clock (hit-stop cannot
        # stall it), any keypress skips (handle_key), reduced
        # motion is a static banner with no bars, effects
        # intensity 0 shows nothing (core/boss_intro.py).
        intro_view = game.boss_intro.observe(
            level=game.level,
            boss_key=boss.key if boss is not None else "",
            boss_name=boss.name if boss is not None else "",
            boss_visible=(
                boss is not None and boss.position in game.visible
            ),
            now_ms=real_ms,
            board_width=GRID_WIDTH * TILE_SIZE,
            board_height=GRID_HEIGHT * TILE_SIZE,
            reduced_motion=game.reduced_motion,
            intensity=game.effects_intensity,
            large_text=game.large_text,
        )
        draw_boss_intro_cinematic(
            screen,
            GRID_WIDTH * TILE_SIZE,
            GRID_HEIGHT * TILE_SIZE,
            (
                pygame.font.SysFont(None, 24, bold=True)
                if game.large_text
                else font
            ),
            view=intro_view,
            palette=palette,
            large_text=game.large_text,
        )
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
            banner_subtitle=(
                "Clear the wave to advance."
                if game.arena_active
                else "Stairs sealed until it falls."
            ),
        )
        draw_boss_bar(
            screen,
            GRID_WIDTH * TILE_SIZE,
            (
                cached_sys_font(24, bold=True)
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
        boss_bar_visible = boss_view.visible

    # Buff/debuff chips + graphical cooldown pips (core/hud_polish.py):
    # the board corner opposite the hero, fixed to the screen like
    # the boss bar, so the panel never covers the hero or the fight
    # around them; a top panel drops below the boss bar while a
    # boss is latched. The text HUD keeps the same facts.
    if game.player.is_alive and not game.choosing_difficulty:
        panel_font = (
            pygame.font.SysFont(None, 24, bold=True)
            if game.large_text
            else font
        )
        chips = game.hud_chips()
        cooldowns = game.cooldown_states()
        _left, _top, panel_width, panel_height = status_panel_rect(
            chips, cooldowns, panel_font, large_text=game.large_text
        )
        hero_x, hero_y = game.player.position
        panel_left = (
            GRID_WIDTH * TILE_SIZE - panel_width - 8
            if hero_x < GRID_WIDTH // 2
            else 8
        )
        if hero_y < GRID_HEIGHT // 2:
            panel_top = GRID_HEIGHT * TILE_SIZE - panel_height - 8
        else:
            panel_top = 8
            if boss_bar_visible:
                low_plate = is_low_health(
                    game.player.hp, game.player.max_hp
                )
                bar_top = (
                    56 if game.large_text and low_plate
                    else 52 if low_plate
                    else 8
                )
                panel_top = bar_top + (44 if game.large_text else 36) + 8
        draw_status_panel(
            screen,
            panel_font,
            chips=chips,
            cooldowns=cooldowns,
            palette=palette,
            left=panel_left,
            top=panel_top,
            large_text=game.large_text,
        )

    hud_top = GRID_HEIGHT * TILE_SIZE
    # The window's HUD strip grows with UI scale (hud_height);
    # derive it from the surface so a standard-size surface still
    # draws safely (scaled rows clip at the bottom, log last).
    hud_strip = max(HUD_HEIGHT, screen.get_height() - hud_top)
    # Large text: bigger bold font on a black panel (high contrast),
    # with the compact hud_lines layout; UI scale grows the font
    # further (30px cap, see core/ui_scale.py).
    hud_font = _ui_font(game, font)
    hud_color = (
        (255, 255, 255) if game.large_text or high_contrast else COLOR_TEXT
    )
    pygame.draw.rect(
        screen,
        (0, 0, 0) if game.large_text or high_contrast else COLOR_HUD,
        (0, hud_top, GRID_WIDTH * TILE_SIZE, hud_strip),
    )
    lines = game.hud_lines()
    target = game.selected_target
    if game.targeting_mode and target is not None and target.is_alive:
        shot_range = distance(game.player.position, target.position)
        if forecast is not None:
            # Forecast outranks the bomb keys (still in the log
            # line): exact damage beside the HP it would leave.
            target_text = (
                f"TARGET: {target.name} {shot_range:.1f} tiles "
                f"HP {target.hp}/{target.max_hp}  {forecast.text}  "
                f"{game._key_text('target')} cycle "
                f"{game._key_text('shoot')} shoot "
                f"{game._key_text('cancel')} cancel"
            )
        else:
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
            "("
            + game.t(
                "hud_inspect", key=game._key_text("inspect")
            )
            + ")"
        )
    elif boss is not None:
        target_text = (
            f"BOSS: {boss.name} — HP {boss.hp}/{boss.max_hp}. "
            + (
                "Clear the wave to advance."
                if game.arena_active
                else "Stairs sealed until the boss falls."
            )
        )
    elif game.npc_quest is not None:

        target_text = (
            f"{game.quest_tag()}  "
            f"(reward {game.npc_quest.reward_text()})"
        )
    elif game.quest_text():
        # Optional objective outranks the generic control hint
        # (help spells out targeting); aim/boss/target still win.
        target_text = game.quest_text()
    elif any(npc.position in game.visible for npc in game.npcs):
        nearby = next(
            npc for npc in game.npcs if npc.position in game.visible
        )
        target_text = (
            f"{nearby.name} ({nearby.glyph}) nearby — "
            "bump into them to talk (free)."
        )
    else:
        # No default hint line: the controls live in the menu's
        # HOW TO PLAY and the F1 help. This row only appears while
        # aiming, when an enemy is aiming, or on a boss floor.
        target_text = None
    # Tutorial hint row (core/hints.py): draw() records the
    # displayed hint so the aim lesson can complete when its
    # turn resolves; the row itself joins the status rows.
    hint_id = game.current_hint_id()
    game._hint_displayed = hint_id
    hint = game.hint_line()
    if game.ui_scale > 100:
        # Scaled HUD: status/counts/effects/target/latest log,
        # word-wrapped beside the minimap in the taller HUD
        # strip. The controls line(s) drop out (help spells them
        # out) so nothing else is lost at 25px/30px.
        kept = lines[:-2] if game.large_text else lines[:-1]
        minimap_left = minimap_rect(
            GRID_WIDTH, GRID_HEIGHT, GRID_WIDTH * TILE_SIZE, hud_top
        )[0]
        hud_source = list(kept)
        if hint is not None:
            hud_source.append(hint)
        target_index = -1
        if target_text is not None:
            target_index = len(hud_source)
            hud_source.append(target_text)
        hud_source += game.log[-1:]
        hud_rows = wrap_lines(
            hud_source,
            minimap_left - 24,
            lambda text: hud_font.size(text)[0],
        )
        scale_spacing = round(
            ui_font_size(game.ui_scale, large_text=game.large_text)
            * 0.88
        )
        for index, (line, source) in enumerate(hud_rows):
            y = hud_top + 6 + index * scale_spacing
            if y + scale_spacing > hud_top + hud_strip:
                break
            color = (
                color_target if source == target_index else hud_color
            )
            screen.blit(hud_font.render(line, True, color), (8, y))
    if not game.text_spacing and game.ui_scale <= 100:
        # Clean HUD layout: the three hud_lines, the contextual
        # target/warning row only when there is one, then the last
        # two log lines — well spaced, nothing else competes. A
        # tutorial hint rides as one extra row in target color.
        line_step = 26 if game.large_text else 22
        rows = list(lines)
        if hint is not None:
            rows.append(hint)
        for index, line in enumerate(rows):
            color = (
                color_target
                if hint is not None and index == len(lines)
                else hud_color
            )
            screen.blit(
                hud_font.render(line, True, color),
                (8, hud_top + 6 + index * line_step),
            )
        if target_text is not None:
            screen.blit(
                hud_font.render(target_text, True, color_target),
                (8, hud_top + 6 + len(rows) * line_step + 6),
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
    spacing = text_spacing_metrics(
        game.text_spacing, large_text=game.large_text
    )
    if game.text_spacing and game.ui_scale <= 100:
        # Spaced HUD text is fitted to the minimap edge (ellipsis)
        # instead of running underneath it; classic text is untouched.
        hud_text_width = minimap[0] - 16

        def hud_surface(text_font, text, color):
            if game.text_spacing:
                text = fit_spaced_line(
                    text_font, text, hud_text_width, spacing
                )
            return render_spaced_text(text_font, text, color, spacing)
        if game.large_text:
            # 6 compact HUD lines + target + latest log line at 21px
            # spacing fits the 176px HUD beside the minimap. Text
            # spacing widens letters/words here; the line pitch is
            # already at the HUD's limit, so it grows in overlays and
            # the menu (whose panels can grow) instead.
            hud_text_rows = lines + ([target_text] if target_text is not None else []) + game.log[-1:]
            for index, line in enumerate(hud_text_rows):
                color = color_target if index == len(lines) else hud_color
                screen.blit(
                    hud_surface(hud_font, line, color),
                    (8, hud_top + 4 + index * 21),
                )
        else:
            # Spaced text also gets a slightly taller line pitch; the
            # 176px HUD still fits 4 lines + target + 2 log lines.
            pitch = 20 + (2 if game.text_spacing else 0)
            for index, line in enumerate(lines):
                screen.blit(
                    hud_surface(font, line, hud_color),
                    (8, hud_top + 6 + index * pitch),
                )
            if target_text is not None:
                screen.blit(
                    hud_surface(font, target_text, color_target),
                    (8, hud_top + 6 + len(lines) * pitch + 6),
                )
            for index, message in enumerate(game.log[-2:]):
                screen.blit(
                    hud_surface(font, message, hud_color),
                    (8, hud_top + 6 + (len(lines) + 1) * pitch + 12
                     + index * pitch),
                )
        if sprites_mode:
            # Stone lip where the board meets the HUD (0.20.0).
            pygame.draw.line(
                screen, semantic_color(palette, "wall"),
                (0, hud_top), (GRID_WIDTH * TILE_SIZE - 1, hud_top), 2,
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
            bar_rect[2] + 10, hud_strip - (bar_rect[1] - hud_top) + 4,
        ),
    )
    draw_hp_bar(
        screen, bar_rect,
        hp_bar_fraction(game.player.hp, game.player.max_hp),
        mode=mode, palette=palette,
    )
    column_font = cached_sys_font(16, bold=True)
    hp_text = (
        f"P1 {game.heroes[0].hp}/{game.heroes[0].max_hp}  "
        f"P2 {game.heroes[1].hp}/{game.heroes[1].max_hp}"
        if game.coop
        else f"HP {game.player.hp}/{game.player.max_hp}"
    )
    hp_label = column_font.render(
        hp_text, True, (255, 255, 255)
    )
    hp_outline = column_font.render(
        hp_text, True, (0, 0, 0)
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
    # Pickup fly-to-HUD motes: over board + HUD so the landing
    # ring reads on the inventory line, under the death banner,
    # menus, and overlays drawn next. Animation clock, like the
    # rest of the frame; reduced motion / intensity 0 resolve
    # to nothing (instant pickup, as before).
    pickup_frames = game.pickup_fly.frames(
        now_ms,
        tile_size=TILE_SIZE,
        target=lambda kind: hud_target_px(
            GRID_WIDTH * TILE_SIZE,
            hud_top,
            kind=kind,
            large_text=game.large_text,
        ),
        intensity=game.effects_intensity,
        reduced_motion=game.reduced_motion,
    )
    if not game.choosing_difficulty:
        draw_pickup_flies(
            screen, pickup_frames, mode=mode, palette=palette
        )
    if (
        game.player.is_alive
        and not game.choosing_difficulty
        and game.overlay is None
    ):
        # On-screen touch/mouse buttons (core/touch.py layout):
        # translucent chips along the board's bottom-right edge,
        # labels carrying potion/arrow counts, disabled actions
        # dimmed with a thinner border (never color alone).
        # Hidden on the menu/death screen/under overlays, where a
        # tap means menu choice / nothing / close instead.
        button_font = cached_sys_font(20, bold=True)
        states = {
            action: (label, enabled)
            for action, label, enabled in game.touch_button_states()
        }
        for button in button_layout(
            GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE
        ):
            button_label, enabled = states[button.action]
            chip = pygame.Surface(button.rect[2:], pygame.SRCALPHA)
            chip.fill((10, 10, 18, 205 if enabled else 150))
            screen.blit(chip, button.rect[:2])
            pygame.draw.rect(
                screen,
                color_target if enabled else (110, 110, 120),
                button.rect,
                2 if enabled else 1,
                border_radius=6,
            )
            text = button_font.render(
                button_label,
                True,
                hud_color if enabled else (140, 140, 150),
            )
            screen.blit(
                text,
                (
                    button.rect[0]
                    + (button.rect[2] - text.get_width()) // 2,
                    button.rect[1]
                    + (button.rect[3] - text.get_height()) // 2,
                ),
            )
    if game.player.is_alive:
        # Re-arm the end-screen entrance for the next death.
        game._end_screen_started_ms = None
    # The end-of-run summary covers the end screen until the first
    # input dismisses it (see Game.dismiss_run_summary); the
    # leaderboard name prompt outranks it, as input does.
    show_summary = (
        game._summary_showing
        and not game.entering_name
        and not game.choosing_difficulty
        and game.overlay is None
        and (game.party_defeated or game.run_finished)
    )
    if show_summary:
        _draw_overlay(
            screen, game, font, palette, mode=mode,
            lines=game.summary_lines(),
        )
    if (
        game.party_defeated
        and not game.choosing_difficulty
        and game.overlay is None
        and not show_summary
    ):
        _draw_death_banner(
            screen, game, font, palette, mode=mode, now_ms=now_ms
        )
    if (
        (game.victory_pending or game.run_finished)
        and not game.choosing_difficulty
        and game.overlay is None
        and not show_summary
    ):
        draw_death_screen(
            screen,
            game.victory_banner_lines(),
            board_size=(GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE),
            text_color=COLOR_TEXT,
            large_text=game.large_text,
            palette=palette,
            mode=mode,
            now_ms=now_ms,
            reduced_motion=game.reduced_motion,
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
    lines: list[str],
    *,
    large_text: bool = False,
    text_spacing: bool = False,
) -> tuple[tuple[int, int, int, int], int]:
    """Panel rect + line spacing for an overlay, inside the grid area.

    Sized from the line count so the full inventory and the help
    text fit the window in both text modes (asserted in tests with
    real font metrics); large text gets a wider panel and the
    larger bold font, mirroring the difficulty menu. Spacing
    shrinks (to a readable floor) when a long overlay — a pack
    holding every item, crafted variants included — would
    otherwise spill past the grid area.
    """
    # Spaced text gets a wider panel so tracking reflows into
    # fewer wrapped rows; large text + spacing is the widest.
    if large_text and text_spacing:
        width = 1024
    elif large_text or text_spacing:
        width = 980
    else:
        width = 880
    spacing = (26 if large_text else 23) + (
        text_spacing_metrics(text_spacing, large_text=large_text).line_px
    )
    # Tighten spacing rather than overflow the board when an
    # overlay grows: the panel always fits, lines never spill.
    if lines:
        spacing = min(
            spacing, max(14, (GRID_HEIGHT * TILE_SIZE - 60) // len(lines))
        )
    height = 56 + len(lines) * spacing
    left = (GRID_WIDTH * TILE_SIZE - width) // 2
    top = max(0, (GRID_HEIGHT * TILE_SIZE - height) // 2)
    if text_spacing:
        # A long overlay with both accessibility options may
        # need the HUD strip too; clamp inside the window.
        window_height = GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT
        top = max(4, min(top, window_height - height - 4))
    return (left, top, width, height), spacing


def _fit_overlay_line(
    font: pygame.font.Font,
    text: str,
    max_width: int,
    spacing=None,
) -> str:
    """Truncate ``text`` with an ellipsis so it fits ``max_width``.

    Known lines fit by construction; this guards hand-edited data
    (a very long item name) from spilling off the panel. Measured
    with text-spacing tracking when that option is on.
    """
    if spacing is None:
        spacing = text_spacing_metrics(False)
    return fit_spaced_line(font, text, max_width, spacing)


def _draw_overlay(
    screen: pygame.Surface, game: Game, font: pygame.font.Font,
    palette: str = PALETTE_DEFAULT, mode: str = RENDERER_SPRITES,
    lines: list[str] | None = None,
) -> None:
    """Overlay panel (inventory/help/inspect/records), title first.

    High contrast in large-text mode (bold white on black, like the
    HUD); the title uses the target color in both modes so the
    panel reads as UI, not dungeon. ``lines`` overrides the open
    overlay's text (the end-of-run summary panel, which is a layer
    over the end screen rather than an overlay of its own).
    """
    if lines is None:
        lines = game.overlay_lines()
    if not lines:
        return
    if game.ui_scale > 100:
        # Wrapped near-window-width panel; font shrinks only as
        # far as needed to fit the window, and a panel too tall
        # at a readable size is set in two columns instead (see
        # _scaled_panel_layout).
        (
            panel_font, rows, rect, spacing, _columns,
            rows_per_column, column_width,
        ) = _scaled_panel_layout(
            lines, game, screen.get_height(),
            width=GRID_WIDTH * TILE_SIZE - 32,
            spacing_extra=6, height_pad=56,
        )
        left, top, width, height = rect
        color_target = semantic_color(palette, "target")
        background = (0, 0, 0) if game.large_text else (18, 18, 30)
        text_color = (255, 255, 255) if game.large_text else COLOR_TEXT
        draw_panel(screen, rect, background, color_target, mode=mode)
        for index, (text, source) in enumerate(rows):
            color = color_target if source == 0 else text_color
            column, row = divmod(index, rows_per_column)
            screen.blit(
                panel_font.render(text, True, color),
                (
                    left + 24
                    + column * (column_width + _PANEL_COLUMN_GUTTER),
                    top + 20 + row * spacing,
                ),
            )
        return
    if game.large_text:
        font = pygame.font.SysFont(None, 24, bold=True)
    tracking = text_spacing_metrics(
        game.text_spacing, large_text=game.large_text
    )
    if game.text_spacing:
        # Wider tracking reflows: wrap by spaced width (title
        # stays one line) instead of truncating readable text.
        panel_width = 1024 if game.large_text else 980
        wrapped: list[str] = []
        for index, line in enumerate(lines):
            if index == 0:
                wrapped.append(line)
            else:
                wrapped.extend(
                    wrap_spaced_line(
                        font, line, panel_width - 48, tracking
                    )
                )
        lines = wrapped
    (left, top, width, height), spacing = overlay_panel_rect(
        lines,
        large_text=game.large_text,
        text_spacing=game.text_spacing,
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
        fitted = _fit_overlay_line(font, text, width - 48, tracking)
        screen.blit(
            render_spaced_text(font, fitted, color, tracking),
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
    row while typing a seed. 4/5/6/7/8 and 1/2/3 remain as shortcuts.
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
        text_spacing=game.text_spacing,
    )


def _name_entry_char(key: int) -> str | None:
    """Character a key types into the leaderboard name prompt.

    ``handle_key`` receives key codes, not text events, so the
    prompt accepts letters, digits, space, and a few marks;
    case comes from the prefilled/--name value.
    """
    if pygame.K_a <= key <= pygame.K_z:
        return chr(key)
    if pygame.K_0 <= key <= pygame.K_9:
        return chr(key)
    if pygame.K_KP0 <= key <= pygame.K_KP9:
        return str(key - pygame.K_KP0)
    return {
        pygame.K_SPACE: " ",
        pygame.K_MINUS: "-",
        pygame.K_UNDERSCORE: "_",
        pygame.K_PERIOD: ".",
        pygame.K_QUOTE: "'",
    }.get(key)

# Hotseat co-op input split (experiment, fixed by design): P1 owns
# WASD + the remappable letter actions, P2 owns arrows/numpad.
# Shared free/system keys (F-keys, overlays, save/load/restart,
# display toggles) work on either turn. Wrong-player turn keys are
# ignored with a hint and never spend a turn.
P2_MOVE_KEYS = {
    pygame.K_UP: (0, -1),
    pygame.K_DOWN: (0, 1),
    pygame.K_LEFT: (-1, 0),
    pygame.K_RIGHT: (1, 0),
    pygame.K_KP8: (0, -1),
    pygame.K_KP2: (0, 1),
    pygame.K_KP4: (-1, 0),
    pygame.K_KP6: (1, 0),
}
P2_ACTION_KEYS = {
    pygame.K_KP5: "wait",
    pygame.K_KP1: "heal",
    pygame.K_KP3: "regen",
    pygame.K_KP9: "shoot",
    pygame.K_KP7: "target",
    pygame.K_KP0: "smoke",
    pygame.K_KP_PLUS: "blink",
    pygame.K_KP_MINUS: "stun",
    pygame.K_KP_MULTIPLY: "frost",
    pygame.K_KP_PERIOD: "descend",
    pygame.K_KP_ENTER: "descend",
}
P1_MOVE_KEYS = {
    pygame.K_w: (0, -1),
    pygame.K_s: (0, 1),
    pygame.K_a: (-1, 0),
    pygame.K_d: (1, 0),
}
_TURN_ACTIONS = {
    "move_up", "move_down", "move_left", "move_right", "target",
    "shoot", "stun", "frost", "smoke", "heal", "regen", "blink",
    "wait", "descend",
}


def _coop_hint(game: Game, message: str) -> None:
    if not game.log or game.log[-1] != message:
        game.log.append(message)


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
    it), Left/Right cycle within the current section, 4/5/6/7/8 pick
    the hero class, 1/2/3 start on a difficulty at once, and
    Enter/Esc start on the highlighted difficulty (Normal until
    the highlight moves), S opens seed entry (digits, Backspace, Enter to
    confirm, Esc to cancel), D sets the daily seed, C toggles
    the palette, T toggles
    large text, M toggles sound, F8 toggles music, F2 toggles
    torch lighting, F3
    toggles reduced motion, and I/L/P/O/F1 open the
    inventory/inspect/records/achievements/help overlays (the
    remapped overlay actions work too unless they collide with a fixed menu key);
    menu keys take precedence over bindings so a remapped action
    can never soft-lock run start. Remapped display/accessibility
    actions (palette, large text, mute, lighting, motion, effects,
    brightness, animation speed, log export, fullscreen) also work
    on the menu and in seed entry unless their key
    collides with a fixed menu key. The remaining fixed keys are
    deliberate anti-soft-lock fallbacks: 1/2/3 difficulty, 4/5/6/7/8
    class, S seed, D daily, digits/Backspace in seed entry, Esc,
    and **F11** fullscreen (also the remappable ``fullscreen``
    action's default). Fullscreen toggles in every state as a free
    action; the main loop applies the display mode change.
    **F12** (also the remappable ``screenshot`` action) is checked
    before everything else, even the banner dismissals above: it
    saves a PNG of the frame exactly as displayed — summary,
    banners and all — and changes nothing else, so the capture can
    never eat a press the state machine was waiting for.
    """
    if key == pygame.K_F12 or (
        action_for_key(game.keybindings, key) == "screenshot"
    ):
        game.save_screenshot()
        return game
    if game.level_banner is not None:
        # Level-up banner: any keypress dismisses it, but the key
        # is NOT consumed — the banner never blocks or eats input.
        game.level_banner = None
        game.level_banner_started_ms = None
    # The end-of-run summary is a layer over the end screen: the
    # first key there dismisses it, and the key itself is then
    # handled exactly as the banner would handle it (the pattern
    # of the level-up banner above).
    game.dismiss_run_summary()
    if (game.victory_pending or game.run_finished) and (
        game.overlay is None and not game.entering_name
    ):
        # Win screen: continue endless, finish here, or read
        # records; every other key waits. Restart after finishing
        # falls through to the normal restart dispatch below.
        # Checked before the descent-transition skip so the key
        # that answers the win screen is never eaten by it.
        action = action_for_key(game.keybindings, key)
        if game.victory_pending and key in (
            pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE
        ):
            game.continue_endless()
            return game
        if action == "records":
            game.toggle_overlay("records")
            return game
        if action != "restart":
            return game
        if game.victory_pending:
            game.finish_victory()
            if game.floor_transition is not None:
                # The restart fall-through below must not be eaten
                # by the descent-transition skip.
                game.skip_floor_transition()
            if game._summary_showing:
                # Finishing raised the run summary: this press
                # belongs to the finish, not to a restart. The next
                # press dismisses the summary (above) and restarts
                # from the win screen as usual.
                return game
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
    if game.boss_intro.skip(pygame.time.get_ticks()):
        # Boss intro cinematic: any keypress skips it and is
        # consumed by the skip, so a key mashed while the
        # letterbox covers part of the board can never also move
        # the hero. It lasts at most ~1.2s and never spends a
        # turn; an already-finished intro lets the key through.
        return game
    if key == pygame.K_F11 or action_for_key(game.keybindings, key) == "fullscreen":
        game.toggle_fullscreen()
        return game
    # Keyboard input takes over from a queued click-to-move walk;
    # the key itself then acts exactly as before.
    game.cancel_touch_path()
    if key == pygame.K_F8 and game.dev_tools:
        # Dev-tools debug overlay: fixed F8, only while the
        # tools are on, so F8 stays free for future actions in
        # a normal run. Free in every state (menu, seed entry,
        # in game, over another overlay); never spends a turn.
        # Returns at once: on the menu and in seed entry F8 is
        # also the seasonal/settings fallback key, and the
        # toggle above is the whole action for this press.
        game.toggle_overlay("debug")
        return game
    if game.overlay == "talents" and game.pending_talents:
        # A pending boss-kill talent choice: 1/2/3 (or numpad)
        # claims it free; every other key waits, like an overlay,
        # so the choice cannot be dismissed or lost. Fullscreen
        # above still works.
        talent_keys = {
            pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2,
            pygame.K_KP1: 0, pygame.K_KP2: 1, pygame.K_KP3: 2,
        }
        if key in talent_keys:
            game.choose_talent(talent_keys[key])
    if game.entering_name:
        # Leaderboard name prompt (death/victory): typing edits,
        # Enter signs, Esc skips; every other key waits so a
        # stray restart press cannot eat the prompt.
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            game.submit_leaderboard_name()
        elif key == pygame.K_ESCAPE:
            game.skip_leaderboard_name()
        elif key == pygame.K_BACKSPACE:
            game.name_entry = game.name_entry[:-1]
        else:
            char = _name_entry_char(key)
            if char is not None and len(game.name_entry) < NAME_MAX_LENGTH:
                game.name_entry += char
        return game
    if game.overlay == "lore":
        # The intro/lore page is skippable with any key; it is
        # a free overlay and never spends a turn.
        game.close_overlay()
        return game
    if game.overlay == "relic":
        if key in (pygame.K_1, pygame.K_KP1):
            game.choose_relic(take=True)
        elif key in (
            pygame.K_2,
            pygame.K_KP2,
            pygame.K_ESCAPE,
        ) or action_for_key(game.keybindings, key) == "cancel":
            game.choose_relic(take=False)

    if game.overlay == "companion":
        # Companion choice: 1 sprite, 2 moss pup, 3 travel
        # alone (all free); Esc/cancel keeps the current
        # companion and just closes; every other key waits,
        # like the campfire choice, so the pick cannot be
        # lost to a stray press. Fullscreen above still works.
        if key in (pygame.K_1, pygame.K_KP1):
            game.choose_companion("sprite")
        elif key in (pygame.K_2, pygame.K_KP2):
            game.choose_companion("pup")
        elif key in (pygame.K_3, pygame.K_KP3):
            game.choose_companion(None)
        elif key == pygame.K_ESCAPE or (
            action_for_key(game.keybindings, key) == "cancel"
        ):
            game.close_overlay()
        return game

    if game.overlay == "forge":
        # Forge choice: 1-4 tempers (costs a turn), Esc/cancel
        # declines free and leaves it ready, every other key waits
        # so a stray press cannot abandon the anvil mid-choice.
        # F11 above still works.
        forge_keys = {
            pygame.K_1: 1, pygame.K_2: 2, pygame.K_3: 3, pygame.K_4: 4,
            pygame.K_KP1: 1, pygame.K_KP2: 2, pygame.K_KP3: 3,
            pygame.K_KP4: 4,
        }
        if key in forge_keys:
            game.choose_forge(forge_keys[key])
        elif key == pygame.K_ESCAPE or (
            action_for_key(game.keybindings, key) == "cancel"
        ):
            game.close_overlay()
            game.log.append(
                "You leave the forge ready — wait on it to reconsider."
            )


    if game.overlay == "campfire":
        # Choice overlay: 1/2/3 chooses (costs a turn), Esc/cancel
        # leaves the fire ready, every other key waits so a stray
        # overlay key cannot abandon the choice. F11 handled above.
        campfire_keys = {
            pygame.K_1: "rest", pygame.K_KP1: "rest",
            pygame.K_2: "fletch", pygame.K_KP2: "fletch",
            pygame.K_3: "sharpen", pygame.K_KP3: "sharpen",
        }
        if key in campfire_keys:
            game.choose_campfire(campfire_keys[key])

        elif (
            key == pygame.K_ESCAPE
            or action_for_key(game.keybindings, key) == "cancel"
        ):
            game.close_overlay()
        return game

    if game.overlay == "dialogue":
        # Wanderer dialogue: 1/2/3 choose, Esc/cancel leaves,
        # every other key waits. Free, like every overlay.
        dialogue_keys = {
            pygame.K_1: 1, pygame.K_KP1: 1,
            pygame.K_2: 2, pygame.K_KP2: 2,
            pygame.K_3: 3, pygame.K_KP3: 3,
        }
        if key in dialogue_keys:
            game.dialogue_choice(dialogue_keys[key])
        elif (
            key == pygame.K_ESCAPE
            or action_for_key(game.keybindings, key) == "cancel"
        ):
            game.close_overlay()
        return game

    if game.overlay == "god":
        # Patron choice: 1/2/3 (or numpad) claims free, Esc/cancel
        # declines (shrine stays ready), F11 already handled above,
        # every other key waits.
        god_action = action_for_key(game.keybindings, key)
        digit_keys = {
            pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2,
            pygame.K_KP1: 0, pygame.K_KP2: 1, pygame.K_KP3: 2,
        }
        if key in digit_keys:
            game.choose_patron(digit_keys[key])
        elif key == pygame.K_ESCAPE or god_action == "cancel":
            game.decline_patron()

        return game

    if game.overlay == "forge_shrine":
        # Imbue choice: 1 (or numpad 1) confirms the purchase,
        # Esc/cancel declines free (shrine stays ready), F11
        # already handled above, every other key waits.
        forge_action = action_for_key(game.keybindings, key)
        if key in (pygame.K_1, pygame.K_KP1):
            game.choose_forge_shrine()
        elif key == pygame.K_ESCAPE or forge_action == "cancel":
            game.decline_forge_shrine()
        return game



    if game.overlay == "arena":
        # Between-wave choice: 1/2/3 picks, every other key waits
        # (fullscreen above still works), so the breather can
        # never be skipped or spent by a stray press.
        choice_keys = {
            pygame.K_1: "heal", pygame.K_KP1: "heal",
            pygame.K_2: "supplies", pygame.K_KP2: "supplies",
            pygame.K_3: "press_on", pygame.K_KP3: "press_on",
        }
        if key in choice_keys:
            game.choose_arena_reward(choice_keys[key])
        return game

    if game.overlay == "sync":
        # Profile sync: 1 exports, 2 imports after a confirming
        # second press (import overwrites local profile files).
        # Other overlay keys switch, Esc/cancel/sync closes, and
        # every other key waits; syncing never spends a turn.
        action = action_for_key(game.keybindings, key)
        if key in (pygame.K_1, pygame.K_KP1):
            game.export_profile_to_bundle()
        elif key in (pygame.K_2, pygame.K_KP2):
            if game._sync_import_armed:
                game.import_profile_from_bundle()
            else:
                game._sync_import_armed = True
        elif key == pygame.K_ESCAPE or action in ("cancel", "profile_sync"):
            game.close_overlay()
        elif action in ("inventory", "help", "inspect", "records", "lore"):
            game.toggle_overlay(action)
        return game
    if game.overlay is not None:
        action = action_for_key(game.keybindings, key)
        if game.overlay == "quest" and game.quest_finale_pending:
            # Finale choice: 1/2/3 decides (free), Esc defers,
            # F11 already handled above, everything else waits.
            finale_keys = {
                pygame.K_1: "seal", pygame.K_KP1: "seal",
                pygame.K_2: "claim", pygame.K_KP2: "claim",
                pygame.K_3: "leave", pygame.K_KP3: "leave",
            }
            if key in finale_keys:
                game.choose_quest_finale(finale_keys[key])
            elif key == pygame.K_ESCAPE or action == "cancel":
                game.close_overlay()
            return game
        if game.overlay == "quest" and key in (
            pygame.K_9, pygame.K_KP9
        ):
            game.abandon_quest()
            return game
        if game.overlay == "use_item" and not game.choosing_difficulty:
            digit_keys = {
                pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2,
                pygame.K_4: 3, pygame.K_5: 4, pygame.K_6: 5,
                pygame.K_KP1: 0, pygame.K_KP2: 1, pygame.K_KP3: 2,
                pygame.K_KP4: 3, pygame.K_KP5: 4, pygame.K_KP6: 5,
            }
            if key in digit_keys:
                item_key = USABLE_CONSUMABLES[digit_keys[key]]
                if game.consumable_count(item_key) > 0:
                    game.close_overlay()
                    game.use_consumable(item_key)
                else:
                    spec = consumable_spec(item_key)
                    game.log.append(
                        f"You have no {spec.name if spec else item_key} "
                        "left."
                    )
                return game
        if game.overlay == "profile" and action == "profile":
            # The profile key is the perk master toggle here;
            # Esc/cancel still closes (footer wording).
            game.toggle_meta_perks()
        elif game.overlay == "profile" and key in (
            pygame.K_0, pygame.K_1, pygame.K_2, pygame.K_3,
            pygame.K_4, pygame.K_5, pygame.K_6,
            pygame.K_KP0, pygame.K_KP1, pygame.K_KP2, pygame.K_KP3,
            pygame.K_KP4, pygame.K_KP5, pygame.K_KP6,
        ):
            # Digits pick the next run's starting perk (0 = off);
            # locked picks log why and change nothing.
            digit = int(pygame.key.name(key).replace("keypad ", ""))
            game.choose_meta_perk(
                None if digit == 0 else PERK_ORDER[digit - 1]
            )
        elif game.overlay == "shop" and key == pygame.K_TAB:
            # Tab flips the shop between buying and selling (free
            # action); digits then act on the list the mode shows.
            game.toggle_shop_mode()
        elif game.overlay == "shop" and key in (
            pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5,
            pygame.K_6, pygame.K_7, pygame.K_8, pygame.K_9,
            pygame.K_KP1, pygame.K_KP2, pygame.K_KP3, pygame.K_KP4,
            pygame.K_KP5, pygame.K_KP6, pygame.K_KP7, pygame.K_KP8,
            pygame.K_KP9,
        ):
            # Number keys buy (or, in sell mode, sell) while the
            # shop is open (free action); the overlay stays open
            # for another trade.
            digit = key - pygame.K_1 if key <= pygame.K_9 else key - pygame.K_KP1
            if game.shop_selling:
                game.sell_to_merchant(digit)
            else:
                game.buy_from_merchant(digit)
        elif key == pygame.K_ESCAPE or action == "cancel":
            game.close_overlay()
        elif game.overlay == "leaderboard" and key == pygame.K_TAB:
            game.cycle_leaderboard_filter()
        elif game.overlay == "settings" and action in (
            "palette", "large_text", "mute", "lighting",
            "reduced_motion", "effects_intensity", "brightness",
            "animation_speed",
        ):
            # A row's key applies that toggle in place; the
            # screen stays open showing the new value. Free.
            {
                "palette": game.toggle_palette,
                "large_text": game.toggle_large_text,
                "mute": game.toggle_mute,
                "lighting": game.toggle_lighting,
                "reduced_motion": game.toggle_reduced_motion,
                "effects_intensity": game.cycle_effects_intensity,
                "brightness": game.cycle_brightness,
                "animation_speed": game.cycle_animation_speed,
            }[action]()
        elif game.overlay == "settings" and action == "lore":
            # On the settings screen F7 flips lore on/off rather
            # than switching to the lore page.
            game.toggle_lore()
        elif game.overlay == "settings" and action == "companion":
            # On the settings screen the companion key opens
            # the companion choice (sprite / moss pup / alone)
            # rather than toggling: the settings row is where
            # the companion is managed.
            game.open_companion_choice()
        elif game.overlay == "inspect" and (
            action == "inspect"
            or (game.choosing_difficulty and key == pygame.K_l)
        ):
            game.cycle_inspect()
        elif game.overlay == "crafting" and not game.choosing_difficulty:
            recipe_digits = {
                pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2,
                pygame.K_4: 3, pygame.K_5: 4, pygame.K_6: 5,
                pygame.K_KP1: 0, pygame.K_KP2: 1, pygame.K_KP3: 2,
                pygame.K_KP4: 3, pygame.K_KP5: 4, pygame.K_KP6: 5,
            }
            if key in recipe_digits:
                index = recipe_digits[key]
                if index < len(RECIPES):
                    game.craft(RECIPES[index])
            elif action in (
                "inventory", "help", "inspect", "records", "lore",
                "craft",
            ):
                game.toggle_overlay(
                    "crafting" if action == "craft" else action
                )
        elif game.overlay == "codex" and (
            action in ("codex", "target")
            or (game.choosing_difficulty and key == pygame.K_PRINTSCREEN)
        ):
            # Like inspect cycling: the codex key (or Tab) flips
            # between the enemies and items pages; Esc closes.
            game.cycle_codex_page()
        elif action in (
            "inventory", "help", "inspect", "records", "lore", "settings", "achievements", "profile", "stats", "leaderboard", "use_item", "craft", "quest", "profile_sync"
, "speedrun", "codex"
        ):
            game.toggle_overlay(
                "crafting" if action == "craft" else action
                if action != "profile_sync" else "sync"
            )

        elif action in ("inventory", "help", "inspect", "records", "shop"):
            game.toggle_overlay(action)
        elif game.choosing_difficulty and key == pygame.K_j:
            game.toggle_overlay("quest")
        elif game.choosing_difficulty and key == pygame.K_i:
            game.toggle_overlay("inventory")
        elif game.choosing_difficulty and key == pygame.K_l:
            game.toggle_overlay("inspect")
        elif game.choosing_difficulty and key == pygame.K_p:
            game.toggle_overlay("records")
        elif game.choosing_difficulty and key == pygame.K_o:
            game.toggle_overlay("achievements")

        elif game.choosing_difficulty and key == pygame.K_k:
            game.toggle_overlay("crafting")

        elif game.choosing_difficulty and key == pygame.K_F1:
            game.toggle_overlay("help")
        elif game.choosing_difficulty and key == pygame.K_F8:
            game.toggle_overlay("settings")
        return game
    if game.choosing_difficulty:
        if game.entering_seed:
            seed_action = action_for_key(game.keybindings, key)
            if seed_action == "chromatic_flash":
                game.toggle_chromatic_flash()
                return game
            if seed_action == "animation_speed":
                game.cycle_animation_speed()
                return game
            if seed_action == "text_spacing":
                game.toggle_text_spacing()

            if seed_action == "language":
                game.cycle_language()
                return game
            if seed_action == "codex":
                game.toggle_overlay("codex")
                return game
            if seed_action == "export_log":
                game.export_log_to_file()
                return game
            if key == pygame.K_F8 or seed_action == "seasonal":
                game.toggle_seasonal_events()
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
            if seed_action == "achievements":
                game.toggle_overlay("achievements")
                return game
            if key == pygame.K_F7:
                game.toggle_overlay("lore")
            if key == pygame.K_o:
                game.toggle_overlay("achievements")
                return game
            if key == pygame.K_F8:
                game.toggle_overlay("leaderboard")
                return game
            if key == pygame.K_k:
                game.toggle_overlay("crafting")
                return game
            if key == pygame.K_j:
                game.toggle_overlay("quest")
                return game
            if key == pygame.K_F8 or seed_action == "settings":
                game.toggle_overlay("settings")
                return game
            if key == pygame.K_F8 or seed_action == "profile_sync":
                game.toggle_overlay("sync")
                return game
            if key == pygame.K_F8:
                game.toggle_overlay("codex")
                return game
            digit_text_keys = {
                pygame.K_0: "0", pygame.K_1: "1", pygame.K_2: "2",
                pygame.K_3: "3", pygame.K_4: "4", pygame.K_5: "5",
                pygame.K_6: "6", pygame.K_7: "7", pygame.K_8: "8",
                pygame.K_9: "9", pygame.K_KP0: "0", pygame.K_KP1: "1",
                pygame.K_KP2: "2", pygame.K_KP3: "3", pygame.K_KP4: "4",
                pygame.K_KP5: "5", pygame.K_KP6: "6", pygame.K_KP7: "7",
                pygame.K_KP8: "8", pygame.K_KP9: "9",
            }
            if key in digit_text_keys and len(game.seed_entry) < 10:
                game.seed_entry += digit_text_keys[key]
            elif key == pygame.K_BACKSPACE:
                game.seed_entry = game.seed_entry[:-1]
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER) or (
                seed_action == "descend" and key not in digit_text_keys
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
            pygame.K_7: "shadow",
            pygame.K_8: "stormcaller",
        }
        fixed_menu_keys = {
            *menu_keys, *class_keys, pygame.K_s, pygame.K_d,
            pygame.K_0, pygame.K_a, pygame.K_e, pygame.K_b,
            pygame.K_h, pygame.K_7, pygame.K_8, pygame.K_9,
            pygame.K_c, pygame.K_t, pygame.K_EQUALS, pygame.K_MINUS,
            pygame.K_KP_PLUS, pygame.K_KP_MINUS,
            pygame.K_m, pygame.K_F2, pygame.K_F3, pygame.K_F4,
            pygame.K_F6, pygame.K_F7, pygame.K_F8,
            pygame.K_F6, pygame.K_F10, pygame.K_F12,

            pygame.K_END, pygame.K_PAGEUP, pygame.K_PAGEDOWN,
            pygame.K_DELETE, pygame.K_INSERT, pygame.K_NUMLOCK,

            pygame.K_PAGEDOWN,
            pygame.K_INSERT,
            pygame.K_SCROLLLOCK,
            pygame.K_PRINTSCREEN,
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
        elif key == pygame.K_o or (
            menu_action == "achievements" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("achievements")
        elif menu_action == "profile" and key not in fixed_menu_keys:
            game.toggle_overlay("profile")
        elif menu_action == "leaderboard" and key not in fixed_menu_keys:
            game.toggle_overlay("leaderboard")

        elif key == pygame.K_k or (
            menu_action == "craft" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("crafting")

        elif key == pygame.K_j or (
            menu_action == "quest" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("quest")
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
        elif menu_action == "chromatic_flash" and key not in fixed_menu_keys:
            game.toggle_chromatic_flash()
        elif menu_action == "brightness" and key not in fixed_menu_keys:
            game.cycle_brightness()
        elif key == pygame.K_F10 or (
            menu_action == "animation_speed" and key not in fixed_menu_keys
        ):
            game.cycle_animation_speed()
        elif key == pygame.K_PAGEDOWN or (
            menu_action == "text_spacing" and key not in fixed_menu_keys
        ):
            game.toggle_text_spacing()

        elif menu_action == "language" and key not in fixed_menu_keys:
            game.cycle_language()
        elif menu_action == "export_log" and key not in fixed_menu_keys:
            game.export_log_to_file()
        elif key in (pygame.K_EQUALS, pygame.K_KP_PLUS):
            game.cycle_ascension(1)
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            game.cycle_ascension(-1)
        elif menu_action == "speedrun" and key not in fixed_menu_keys:
            game.toggle_speedrun()
        elif key == pygame.K_h:
            game.toggle_coop()
        elif menu_action == "seasonal" and key not in fixed_menu_keys:
            game.toggle_seasonal_events()
        elif game.coop and key in (
            pygame.K_7, pygame.K_8, pygame.K_9
        ):
            game.choose_hero_class(
                HERO_CLASS_ORDER[key - pygame.K_7], player_index=1
            )
        elif key in class_keys:
            game.choose_hero_class(class_keys[key])
        elif key == pygame.K_F10 or (
            menu_action == "stats" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("stats")
        elif key == pygame.K_e:
            game.toggle_run_mode()
        elif key == pygame.K_b:
            # Fixed menu key: B toggles ironman stakes for the
            # run being set up (never mid-run).
            game.toggle_ironman()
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
        elif key == pygame.K_a:
            # Fixed menu key: arena mode (A is move-left in game,
            # but menu keys take precedence while the menu is open).
            game.start_arena()
        elif key == pygame.K_c:
            game.toggle_palette()
        elif key == pygame.K_t:
            game.toggle_large_text()
        elif key == pygame.K_m:
            game.toggle_mute()
        elif key == pygame.K_F8:
            game.toggle_music()
        elif key == pygame.K_F2:
            game.toggle_lighting()
        elif key == pygame.K_F3:
            game.toggle_reduced_motion()
        elif key == pygame.K_F4:
            game.cycle_effects_intensity()
        elif key == pygame.K_F6:
            game.cycle_brightness()
        elif key == pygame.K_F8:
            game.toggle_chromatic_flash()
        elif key == pygame.K_F7 or (
            menu_action == "lore" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("lore")
        elif key == pygame.K_END or (
            menu_action == "companion" and key not in fixed_menu_keys
        ):
            game.toggle_companion()
        elif key == pygame.K_PAGEUP or (
            menu_action == "settings" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("settings")
        elif key == pygame.K_INSERT or (
            menu_action == "ui_scale" and key not in fixed_menu_keys
        ):
            game.cycle_ui_scale()
        elif key == pygame.K_DELETE or (
            menu_action == "hints" and key not in fixed_menu_keys
        ):
            game.press_hints_key()
        elif key == pygame.K_SCROLLLOCK or (
            menu_action == "save_slot" and key not in fixed_menu_keys
        ):
            game.cycle_save_slot()
        elif key == pygame.K_NUMLOCK or (
            menu_action == "profile_sync" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("sync")

        elif key == pygame.K_PRINTSCREEN or (
            menu_action == "codex" and key not in fixed_menu_keys
        ):
            game.toggle_overlay("codex")
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE):
            game.choose_difficulty(game.menu_difficulty)
        return game
    action = action_for_key(game.keybindings, key)
    if game.coop and not game.party_defeated:
        if game.active_player == 1:
            if key in P2_MOVE_KEYS:
                dx, dy = P2_MOVE_KEYS[key]
                game.player_move(dx, dy)
                return game
            p2_action = P2_ACTION_KEYS.get(key)
            if p2_action is not None:
                {
                    "wait": game.wait,
                    "heal": game.use_potion,
                    "regen": game.use_regeneration_potion,
                    "shoot": game.shoot,
                    "target": game.cycle_target,
                    "smoke": game.use_smoke_bomb,
                    "blink": game.use_blink_scroll,
                    "stun": game.throw_stun_bomb,
                    "frost": game.throw_frost_bomb,
                    "descend": game.descend,
                }[p2_action]()
                return game
            if action in _TURN_ACTIONS:
                _coop_hint(
                    game,
                    "P2's turn — arrows/numpad move, KP5 waits.",
                )
                return game
        else:
            if key in P2_MOVE_KEYS or key in P2_ACTION_KEYS:
                _coop_hint(
                    game, "P1's turn — WASD moves, letters act."
                )
                return game
            if action in MOVE_DELTAS and key not in P1_MOVE_KEYS:
                _coop_hint(
                    game, "P1's turn — WASD moves, letters act."
                )
                return game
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
    # Record the canonical action (not the raw key) before it
    # resolves, so the input that ends the run is included and a
    # replay reproduces it under any keybindings. The recorder
    # filters presentation-only actions itself.
    game.record_input(action)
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
    elif action == "antidote":
        game.use_antidote()
    elif action == "blink":
        game.use_blink_scroll()
    elif action == "smoke":
        game.use_smoke_bomb()
    elif action == "dash":
        game.begin_dash()
    elif action == "whirlwind":
        game.whirlwind()
    elif action == "disarm":
        game.disarm_trap()
    elif action == "palette":
        game.toggle_palette()
    elif action == "large_text":
        game.toggle_large_text()
    elif action == "mute":
        game.toggle_mute()
    elif action == "music":
        game.toggle_music()
    elif action == "lighting":
        game.toggle_lighting()
    elif action == "reduced_motion":
        game.toggle_reduced_motion()
    elif action == "effects_intensity":
        game.cycle_effects_intensity()
    elif action == "chromatic_flash":
        game.toggle_chromatic_flash()
    elif action == "brightness":
        game.cycle_brightness()
    elif action == "animation_speed":
        game.cycle_animation_speed()
    elif action == "text_spacing":
        game.toggle_text_spacing()

    elif action == "language":
        game.cycle_language()
    elif action == "export_log":
        game.export_log_to_file()
    elif action == "seasonal":
        game.toggle_seasonal_events()
    elif action == "companion":
        game.toggle_companion()
    elif action == "ui_scale":
        game.cycle_ui_scale()
    elif action == "hints":
        game.press_hints_key()
    elif action == "save_slot":
        game.cycle_save_slot()
    elif action == "profile_sync":
        game.toggle_overlay("sync")
    if action in (
        "inventory", "help", "inspect", "records", "lore", "settings", "achievements", "profile", "stats", "leaderboard", "use_item", "craft", "shop", "quest"


, "speedrun", "codex"
    ):
        game.toggle_overlay(
            "crafting" if action == "craft" else action
        )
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
            game.log.append(f"Game saved to slot {game.save_slot}.")
        except OSError as error:
            game.log.append(
                game.t(
                    "could_not_save",
                    error=error.strerror or error,
                )
            )
    elif action == "load":
        try:
            loaded = Game.load_from_file(game.save_slot_file())
            loaded.save_slot = game.save_slot
            loaded.save_path = game.save_path
            loaded._save_slot_infos = None
            loaded.keybindings = dict(game.keybindings)
            loaded.gamepad_bindings = dict(game.gamepad_bindings)
            loaded.palette = game.palette
            loaded.palette_path = game.palette_path
            loaded.large_text = game.large_text
            loaded.muted = game.muted
            loaded.fullscreen = game.fullscreen
            loaded.lighting = game.lighting
            loaded.reduced_motion = game.reduced_motion
            loaded.effects_intensity = game.effects_intensity
            loaded.chromatic_flash = game.chromatic_flash
            loaded.brightness = game.brightness
            loaded.lore = game.lore
            loaded.lang = game.lang
            loaded.animation_speed = game.animation_speed
            loaded.text_spacing = game.text_spacing
            loaded.keybinding_warnings = game.keybinding_warnings
            loaded.log_export_path = game.log_export_path
            loaded.screenshots_dir = game.screenshots_dir
            loaded.music_enabled = game.music_enabled
            loaded.music_volume = game.music_volume
            loaded.dynamic_music = game.dynamic_music
            loaded.speedrun_enabled = game.speedrun_enabled
            loaded.speedrun_path = game.speedrun_path
            loaded.speedrun_pbs = {
                key: dict(table)
                for key, table in game.speedrun_pbs.items()
            }
            loaded._time_source = game._time_source
            loaded._speedrun_sync_pause()
            # Seasonal preference is front-end state; the saved
            # festival itself is run state and wins. A save with
            # no festival adopts the current resolved one (and
            # gets this floor's offering) so old saves join in.
            loaded.seasonal_events = game.seasonal_events
            loaded.seasonal_date = game.seasonal_date
            if loaded._seasonal_event is None:
                loaded.seasonal_event_choice = game.seasonal_event_choice
                loaded._seasonal_event = game._seasonal_event
                if (
                    loaded._seasonal_event is not None
                    and loaded.seasonal_offering is None
                ):
                    loaded._place_seasonal_offering()
            else:
                loaded.seasonal_event_choice = loaded._seasonal_event.key
            loaded.companion_enabled = game.companion_enabled
            loaded.ui_scale = game.ui_scale
            loaded.hints_enabled = game.hints_enabled
            loaded.hints_seen = set(game.hints_seen)
            loaded.profile_bundle_path = game.profile_bundle_path
            loaded.keybindings_path = game.keybindings_path

            loaded.dev_tools = game.dev_tools
            loaded.records_path = game.records_path
            loaded.records = dict(game.records)
            loaded.class_records = {
                difficulty: dict(per_class)
                for difficulty, per_class in game.class_records.items()
            }
            loaded.ascension_records = {
                difficulty: dict(per_tier)
                for difficulty, per_tier in game.ascension_records.items()
            }
            loaded.mode_records = {
                difficulty: dict(per_mode)
                for difficulty, per_mode in game.mode_records.items()
            }
            loaded.ironman_records = dict(game.ironman_records)
            loaded.victories = dict(game.victories)

            loaded.daily_records = dict(game.daily_records)
            loaded.history_path = game.history_path
            loaded.history = list(game.history)
            loaded.achievements = AchievementState.from_data(
                game.achievements.to_data()
            )
            loaded.achievements_wave2 = Wave2State.from_data(
                game.achievements_wave2.to_data()
            )
            # A loaded deep/high-kill run may already have earned
            # depth/rampage unlocks its save predates.
            loaded._check_achievements()
            loaded.profile_path = game.profile_path
            loaded.profile = game.profile
            loaded._profile_tracked = game._profile_tracked
            loaded.leaderboard_path = game.leaderboard_path
            loaded.leaderboard = list(game.leaderboard)
            loaded.player_name = game.player_name
            loaded.leaderboard_filter = game.leaderboard_filter
            loaded.arena_records_path = game.arena_records_path
            loaded.arena_best = game.arena_best
            loaded.replay_dir = game.replay_dir

            loaded.codex_path = game.codex_path
            loaded.codex.merge(game.codex)
            loaded._note_discoveries()
            loaded.sounds = sounds
            if sounds is not None:
                sounds.set_muted(game.muted)
            loaded.log.append(f"Game loaded from slot {game.save_slot}.")
            return loaded
        except (SaveError, OSError) as error:
            game.log.append(f"Could not load: {error}")
            # Recovery is an explicit choice, never automatic: keep
            # the prompt data for the UI and name the backup in the
            # log so the player knows an older run survives.
            prompt = getattr(error, "recovery_prompt", None)
            game.pending_save_recovery_prompt = prompt
            if prompt is not None and prompt.has_recovery:
                option = prompt.recommended_option
                if option is not None and option.action == "load_backup":
                    game.log.append(
                        f"Backup save available: {option.detail}."
                    )
    elif action == "restart":
        # Quitting an arena attempt by restart still banks its
        # score in the arena best file (never dungeon records).
        game._record_arena_best()
        fresh = Game(
            seed=random_seed(),
            difficulty=game.difficulty,
            hero_class=game.hero_class,
            run_mode=game.run_mode,
            keybindings=game.keybindings,
            gamepad_bindings=game.gamepad_bindings,
            choosing_difficulty=True,
            records_path=game.records_path,
            palette=game.palette,
            palette_path=game.palette_path,
            large_text=game.large_text,
            muted=game.muted,
            history_path=game.history_path,
            codex_path=game.codex_path,
            fullscreen=game.fullscreen,
            lighting=game.lighting,
            reduced_motion=game.reduced_motion,
            effects_intensity=game.effects_intensity,
            chromatic_flash=game.chromatic_flash,
            brightness=game.brightness,
            lore=game.lore,
            lang=game.lang,
            animation_speed=game.animation_speed,
            text_spacing=game.text_spacing,
            keybinding_warnings=game.keybinding_warnings,
            log_export_path=game.log_export_path,
            screenshots_dir=game.screenshots_dir,
            music_enabled=game.music_enabled,
            music_volume=game.music_volume,
            dynamic_music=game.dynamic_music,
            profile_path=game.profile_path,
            profile=game.profile,
            ascension=game.ascension,
            leaderboard_path=game.leaderboard_path,
            player_name=game.player_name,
            quest=game.quest_enabled,
            arena_records_path=game.arena_records_path,
            final_boss=game.final_boss,

            speedrun=game.speedrun_enabled,
            speedrun_path=game.speedrun_path,
            time_source=game._time_source,
            replay_dir=game.replay_dir,
            coop=game.coop,
            hero_class_2=game.hero_classes[1],
            seasonal_events=game.seasonal_events,
            seasonal_event=game.seasonal_event_choice,
            seasonal_date=game.seasonal_date,
            companion=game.companion_enabled,
            companion_kind=game.companion_kind,
            ui_scale=game.ui_scale,
            hints_enabled=game.hints_enabled,
            hints_seen=set(game.hints_seen),
            save_slot=game.save_slot,
            save_path=game.save_path,
            profile_bundle_path=game.profile_bundle_path,
            keybindings_path=game.keybindings_path,
            dev_tools=game.dev_tools,
        )
        fresh.leaderboard = list(game.leaderboard)
        fresh.leaderboard_filter = game.leaderboard_filter
        fresh.arena_best = game.arena_best
        # Keep the in-memory history too: it may hold a run whose
        # history write failed, which a reload would lose.
        fresh.history = list(game.history)
        # The fresh game reloaded the codex file; union the live
        # copy too, in case a discovery write failed earlier.
        if fresh.codex.merge(game.codex):
            fresh._save_codex()
        fresh.class_records = {
            difficulty: dict(per_class)
            for difficulty, per_class in game.class_records.items()
        }
        # Same for achievements: lifetime state survives the restart
        # even if its last write to the records file failed.
        fresh.achievements = AchievementState.from_data(
            game.achievements.to_data()
        )
        fresh.achievements_wave2 = Wave2State.from_data(
            game.achievements_wave2.to_data()
        )
        fresh.ascension_records = {
            difficulty: dict(per_tier)
            for difficulty, per_tier in game.ascension_records.items()
        }
        fresh.mode_records = {
            difficulty: dict(per_mode)
            for difficulty, per_mode in game.mode_records.items()
        }
        fresh.ironman_records = dict(game.ironman_records)
        fresh.victories = dict(game.victories)

        fresh.daily_records = dict(game.daily_records)
        fresh.sounds = sounds
        if sounds is not None:
            sounds.set_muted(game.muted)
        return fresh
    return game


def run_replay(replay: Replay) -> Game:
    """Play a recorded run back through the real input dispatch.

    Canonical actions are fed as their default keys, so playback
    is independent of the player's keybindings. No records,
    history, or replay directory is attached: playback has no
    side effects and never re-records itself.
    """
    game = Game(
        seed=replay.seed,
        difficulty=replay.difficulty,
        daily=replay.daily,
    )
    for action in replay.actions:
        game = handle_key(DEFAULT_KEYBINDINGS[action][0], game)
    return game


def verify_replay(replay: Replay) -> tuple[Game, list[str]]:
    """Play ``replay`` back; return the game and any mismatches.

    An empty mismatch list means playback reproduced the recorded
    result exactly (or the replay carries no result to check).
    """
    game = run_replay(replay)
    mismatches: list[str] = []
    if replay.result is not None:
        actual = game.replay_result()
        if actual != replay.result:
            mismatches.append(
                f"expected {replay.result.describe()}, "
                f"got {actual.describe()}"
            )
    return game, mismatches


def replay_cli(path: Path) -> int:
    """``--replay FILE``: headless playback + verification."""
    try:
        replay = load_replay(path)
    except ReplayError as error:
        print(f"aetherfall: {error}", file=sys.stderr)
        return 1
    if replay.game_version and replay.game_version != __version__:
        print(
            f"Note: replay was recorded with Aetherfall "
            f"{replay.game_version}; this build is {__version__}, "
            "so rules changes may alter playback."
        )
    game, mismatches = verify_replay(replay)
    daily = " daily" if replay.daily else ""
    print(
        f"Replay: seed {replay.seed}{daily}, "
        f"{game.difficulty_label}, {len(replay.actions)} inputs."
    )
    print(f"Result: {game.replay_result().describe()}.")
    print(game.share_summary_line())
    if mismatches:
        for mismatch in mismatches:
            print(f"Mismatch: {mismatch}.", file=sys.stderr)
        return 1
    if replay.result is not None:
        print("Verified: playback matches the recorded result.")
    return 0



def handle_gamepad(intent: GamepadIntent, game: Game) -> Game:
    """Dispatch one gamepad intent with handle_key's state rules.

    Mirrors the keyboard: while an overlay is open only
    confirm/cancel (close), inventory/help (switch or close),
    pause with the settings overlay open (close it), and
    target-in-inspect (cycle) act, and everything else waits; on
    the difficulty menu confirm starts on Normal (confirming a
    seed entry first) and cancel backs out of seed entry, so a pad
    can never soft-lock run start. In game, move/wait/potion/bow
    spend turns exactly like their keys, confirm shoots while
    targeting and otherwise descends (the Enter key's job), X
    enters/cycles targeting but never fires on its own (the Tab
    key's job), Start opens the settings menu — the pad's pause,
    a free overlay — and overlays/targeting/cancel stay free.
    There is deliberately no pad restart/save/load. Always
    returns the same game object.
    """
    if intent.kind == "screenshot":
        # R3: capture the frame exactly as displayed, before the
        # summary dismissal below can change what is on screen;
        # like F12 it disturbs nothing and spends nothing.
        game.save_screenshot()
        return game
    # The end-of-run summary dismisses on the first pad input,
    # like on the first key (see handle_key).
    game.dismiss_run_summary()
    kind = intent.kind
    if game.overlay is not None:
        if kind in ("confirm", "cancel"):
            game.close_overlay()
        elif kind in ("inventory", "help"):
            game.toggle_overlay(kind)
        elif kind == "pause" and game.overlay == "settings":
            game.toggle_overlay("settings")
        elif kind == "target" and game.overlay == "inspect":
            game.cycle_inspect()
        return game
    if game.choosing_difficulty:
        if game.entering_seed:
            if kind == "confirm":
                game.enter_seed(game.seed_entry)
            elif kind == "cancel":
                game.entering_seed = False
                game.seed_entry = ""
            elif kind in ("inventory", "help"):
                game.toggle_overlay(kind)
            elif kind == "pause":
                game.toggle_overlay("settings")
        elif kind == "confirm":
            game.choose_difficulty(DEFAULT_DIFFICULTY)
        elif kind in ("inventory", "help"):
            game.toggle_overlay(kind)
        elif kind == "pause":
            game.toggle_overlay("settings")
        return game
    if kind == "move":
        game.player_move(intent.dx, intent.dy)
    elif kind == "confirm":
        if game.targeting_mode:
            game.shoot()
        else:
            game.descend()
    elif kind == "cancel":
        game.cancel_targeting()
    elif kind == "potion":
        game.use_potion()
    elif kind == "bow":
        game.shoot()
    elif kind == "target":
        game.cycle_target()
    elif kind in ("inventory", "help"):
        game.toggle_overlay(kind)
    elif kind == "pause":
        game.toggle_overlay("settings")
    elif kind == "wait":
        game.wait()
    return game


def open_gamepads(
    button_intents: dict[int, str] | None = None,
) -> dict[int, GamepadState]:
    """State for every pad connected at startup, keyed by instance id.

    ``button_intents`` is the player's remapped button -> intent
    map (the keybindings file's "gamepad" section, inverted);
    None means the default layout. A missing or broken pad must
    never stop the game starting, so any joystick error simply
    yields no pads; hotplug events add pads later through
    ``dispatch_gamepad_event``.
    """
    pads: dict[int, GamepadState] = {}
    try:
        pygame.joystick.init()
        for index in range(pygame.joystick.get_count()):
            stick = pygame.joystick.Joystick(index)
            stick.init()
            pads[stick.get_instance_id()] = GamepadState(button_intents)
    except pygame.error:
        return {}
    return pads


def dispatch_gamepad_event(
    event: pygame.event.Event,
    game: Game,
    pads: dict[int, GamepadState],
    now_ms: int,
    button_intents: dict[int, str] | None = None,
) -> Game:
    """Route one pygame joystick event; hotplug-safe.

    ``JOYDEVICEADDED`` initializes the new pad and starts tracking
    it; ``JOYDEVICEREMOVED`` drops its state so a direction held
    at disconnect cannot repeat forever. Events from untracked
    pads (e.g. connected before startup enumeration) start
    tracking on first sight. Non-joystick events are ignored.
    """
    if event.type == pygame.JOYDEVICEADDED:
        try:
            stick = pygame.joystick.Joystick(event.device_index)
            stick.init()
            pads.setdefault(
                stick.get_instance_id(), GamepadState(button_intents)
            )
        except pygame.error:
            pass
        return game
    if event.type == pygame.JOYDEVICEREMOVED:
        pads.pop(event.instance_id, None)
        return game
    if event.type not in (
        pygame.JOYBUTTONDOWN,
        pygame.JOYHATMOTION,
        pygame.JOYAXISMOTION,
    ):
        return game
    state = pads.setdefault(event.instance_id, GamepadState(button_intents))
    intent = None
    if event.type == pygame.JOYBUTTONDOWN:
        intent = state.button_down(event.button)
    elif event.type == pygame.JOYHATMOTION and event.hat == 0:
        intent = state.hat_motion(event.value, now_ms)
    elif event.type == pygame.JOYAXISMOTION:
        intent = state.axis_motion(event.axis, event.value, now_ms)
    if intent is not None:
        game = handle_gamepad(intent, game)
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
            "start today's daily challenge: the seed is today's date as "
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
        "--music",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "ambient music loop (a tenser variant plays during boss "
            "fights). Overrides the saved preference and is saved "
            "for future launches; --no-music turns it off. Pressing "
            "F8 in game toggles too; M mutes music and effects."
        ),
    )
    parser.add_argument(
        "--music-volume",
        type=int,
        default=None,
        metavar="PERCENT",
        help=(
            "music volume percent, 0 to 100 (default 35, under the "
            "sound effects). Overrides the saved preference and is "
            "saved for future launches."
        ),
    )
    parser.add_argument(
        "--dynamic-music",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "reactive music layers that follow the fight (pulse "
            "and arpeggio swelling with visible danger, holding "
            "through a few quiet seconds before calming). "
            "Overrides the saved preference and is saved for "
            "future launches; --no-dynamic-music pins the layers "
            "to their calm mix while the ambient/boss bed plays "
            "as usual."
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
        "--chromatic-flash",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "chromatic hit flash: brief red/cyan channel split "
            "when the hero takes damage. Overrides the saved "
            "preference and is saved for future launches; "
            "--no-chromatic-flash turns it off. Effects "
            "intensity 0 and reduced motion also remove it. "
            "Pressing F8 in game toggles too."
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
            "UI/lore language: 'en' (English), 'pt' (Português) "
            "or 'es' (Español). Overrides the saved preference "
            "and is saved for future launches. Untranslated "
            "strings fall back to English."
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
        "--text-spacing",
        "--dyslexia-spacing",
        dest="text_spacing",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "dyslexia-friendly text spacing: wider letter, word, "
            "and line spacing in the HUD, overlays, and menu. "
            "Overrides the saved preference and is saved for "
            "future launches; --no-text-spacing turns it off. "
            "Pressing F8 in game toggles too."
        ),
    )
    parser.add_argument(
        "--log-export-path",
        metavar="PATH",
        default=None,
        help=(
            "where the plain-text log export (Menu in game) is "
            "written; defaults to ~/.aetherfall/log-export.txt "
            "or $AETHERFALL_LOG_EXPORT."
        ),
    )
    parser.add_argument(
        "--screenshots-dir",
        metavar="PATH",
        default=None,
        help=(
            "where F12 screenshots are written; defaults to "
            "~/.aetherfall/screenshots or "
            "$AETHERFALL_SCREENSHOTS_DIR."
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
        "--export-achievements",
        metavar="PATH",
        nargs="?",
        const="-",
        default=None,
        help=(
            "write the platform-ready achievement export JSON "
            "(frozen platform ids, progress counters, unlock "
            "timestamps) to PATH, or to stdout when PATH is omitted "
            "or '-', then exit without starting the game. Reads "
            "~/.aetherfall/records.json (or $AETHERFALL_RECORDS); "
            "the records file is never modified."
        ),
    )
    parser.add_argument(
        "--meta-perks",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "unlockable starting perks earned across runs (one "
            "small bonus, picked on the F8 profile screen). "
            "--no-meta-perks plays the classic start; the choice "
            "is saved in the profile."
        ),
    )
    parser.add_argument(
        "--perk",
        choices=PERK_ORDER,
        default=None,
        help=(
            "starting perk selected for the next run, if unlocked "
            "(see the F8 profile screen for unlock progress). "
            "Saved in the profile like a profile-screen pick."
        ),
    )
    parser.add_argument(
        "--quest",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "main quest chain: five story beats across the "
            "descent (depths 3/5/8/10/15) with a finale choice, "
            "tracked in the HUD and on the quest page (J). It "
            "never bars the stairs; --no-quest disables it for "
            "the run, and it can be abandoned in game."
        ),
    )
    parser.add_argument(
        "--arena",
        action="store_true",
        help=(
            "start arena mode: single-room escalating waves for "
            "score, a boss every fifth wave, and a mend/supplies/"
            "press-on choice between waves. Separate from dungeon "
            "runs and records; pressing A on the menu does the "
            "same. --seed/--class still apply; the tutorial does "
            "not auto-start."
        ),
    )
    parser.add_argument(
        "--speedrun",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "speedrun timer: HUD clock, per-depth splits (N opens "
            "the splits overlay), and personal-best split times "
            "per difficulty + class. Overrides the saved "
            "preference and is saved for future launches; "
            "--no-speedrun turns it off. Pressing N on the "
            "run-start menu toggles it too. Presentation/records "
            "only; the dungeon is unchanged."
        ),
    )
    parser.add_argument(
        "--class",
        dest="hero_class",
        choices=HERO_CLASS_ORDER,
        default=None,
        help=(
            "hero class selected on the run-start menu (wanderer, "
            "warden, pyromancer, shadow, or stormcaller). Pressing "
            "4/5/6/7/8 on "
            "the menu "
            "changes it before the run starts."
        ),
    )
    sync = parser.add_mutually_exclusive_group()
    sync.add_argument(
        "--export-profile",
        metavar="PATH",
        nargs="?",
        const="",
        default=None,
        help=(
            "export the whole profile (run save, records, history, "
            "settings, keybindings, and any profile/leaderboard/"
            "speedrun/arena files) as one checksummed JSON bundle "
            "and exit; PATH defaults to ~/.aetherfall/"
            "profile-bundle.json or $AETHERFALL_PROFILE_BUNDLE. "
            "Copy the bundle through any sync folder to move "
            "machines. Pressing F8 in game opens the same sync."
        ),
    )
    sync.add_argument(
        "--import-profile",
        metavar="PATH",
        default=None,
        help=(
            "verify and import a profile bundle written by "
            "--export-profile, replacing the bundled profile "
            "files (each overwritten file keeps a "
            ".pre-import.bak), then exit. Files the bundle does "
            "not mention are left alone."
        ),
    )
    sync.add_argument(
        "--verify-profile",
        metavar="PATH",
        default=None,
        help=(
            "verify a profile bundle's checksums without "
            "importing it, then exit."
        ),
    )
    parser.add_argument(
        "--ascension",
        type=int,
        choices=range(MAX_ASCENSION + 1),
        default=0,
        metavar="{0,1,2,3,4,5}",
        help=(
            "ascension tier: post-victory stacking difficulty "
            "modifiers above the chosen difficulty (menu +/- picks "
            "tiers your best depth has unlocked; this flag is a "
            "deliberate override). Best runs record per tier."
        ),
    )
    parser.add_argument(
        "--name",
        metavar="NAME",
        default=None,
        help=(
            "name prefilled at the leaderboard prompt when a "
            "finished run makes the local top table (Enter signs, "
            "Esc skips; \\ views the board)."
        ),
    )
    parser.add_argument(
        "--export-leaderboard",
        metavar="PATH",
        nargs="?",
        const="-",
        default=None,
        help=(
            "write the local leaderboard as JSON to PATH (or "
            "stdout when PATH is omitted or '-') and exit."
        ),
    )
    parser.add_argument(
        "--import-leaderboard",
        metavar="PATH",
        default=None,
        help=(
            "merge an exported leaderboard JSON file into the "
            "local table (duplicates ignored) and exit."
        ),

    )
    parser.add_argument(
        "--mode",
        dest="run_mode",
        choices=RUN_MODE_ORDER,
        default=None,
        help=(
            "run mode selected on the run-start menu: expedition "
            "(clear depth 15 to win, then continue endless) or "
            "endless (score attack, no victory interruption). "
            "Pressing E on the menu toggles it."
        ),
    )
    parser.add_argument(
        "--endless",
        dest="run_mode",
        action="store_const",
        const="endless",
        default=argparse.SUPPRESS,
        help="start in endless score-attack mode; see --mode.",
    )
    parser.add_argument(
        "--ironman",
        action="store_true",
        help=(
            "ironman run: one life with stakes — loading a save "
            "consumes it (the file is deleted), the run's end "
            "deletes any save it still has, and its score counts "
            "double. Chosen before the run starts and never "
            "changeable mid-run. Pressing B on the run-start "
            "menu toggles it."
        ),
    )
    parser.add_argument(
        "--final-boss",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "final boss at depth 20 (and every 20 after): the Null "
            "Sovereign holds that boss floor instead of the "
            "alternating Warden/Tyrant. --no-final-boss keeps the "
            "classic cycle at every boss floor."
        ),
    )
    parser.add_argument(

        "--replay",
        metavar="FILE",
        default=None,
        help=(
            "play back a recorded run replay (seed + difficulty + "
            "inputs, saved under ~/.aetherfall/replays/ on death) "
            "headlessly and verify it reproduces the recorded "
            "result; prints the outcome and exits 0 on a match, "
            "1 on a mismatch or unreadable file. No window opens "
            "and no records/history are touched."
        ),
    )
    parser.add_argument(
        "--coop",
        action="store_true",
        help=(
            "hotseat co-op experiment: two heroes share the floor "
            "and alternate turns (P1 WASD + letters, P2 arrows/"
            "numpad), then foes act. Both must fall to lose; "
            "descending revives a fallen partner. Pressing H on "
            "the menu toggles it too."
        ),
    )
    parser.add_argument(
        "--players",
        type=int,
        choices=(1, 2),
        default=None,
        help="player count: 2 enables hotseat co-op (see --coop).",
    )
    parser.add_argument(
        "--class2",
        dest="hero_class_2",
        choices=HERO_CLASS_ORDER,
        default=None,
        help=(
            "player 2 hero class in co-op (wanderer, warden, or "
            "pyromancer). Pressing 7/8/9 on the menu changes it."
        ),
    )
    parser.add_argument(
        "--seasonal-events",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "seasonal/holiday dungeon dressing by date "
            "(Frostfall, Bloomtide, Ember Solstice, Hollow "
            "Moon): cosmetic motifs/motes plus one offering "
            "per floor that restores 3 HP once. Overrides the "
            "saved preference and is saved for future launches; "
            "--no-seasonal-events turns it off. Pressing F8 in "
            "game toggles too."
        ),
    )
    parser.add_argument(
        "--seasonal-event",
        choices=SEASONAL_CHOICES,
        default=None,
        metavar="{auto,off,frostfall,bloomtide,ember_solstice,"
        "hollow_moon}",
        help=(
            "which seasonal event this launch dresses for: "
            "'auto' uses today's date, 'off' none, or a named "
            "festival any time of year. Naming a festival also "
            "turns seasonal events on for this launch (unless "
            "--no-seasonal-events is given); the choice itself "
            "is not saved."

        ),
    )
    parser.add_argument(
        "--companion",
        dest="companion",
        action="store_true",
        default=None,
        help=(
            "summon the aether sprite companion: it follows you, "
            "zaps a visible enemy for 1 damage every few turns, "
            "and hints at explored potions. It cannot die or "
            "block a tile. Overrides the saved preference and is "
            "saved for future launches. Pressing End in game "
            "toggles it too. This is the default."
        ),
    )
    parser.add_argument(
        "--no-companion",
        dest="companion",
        action="store_false",
        help=(
            "dismiss the aether sprite companion, so the run "
            "plays exactly as without it. Overrides the saved "
            "preference and is saved for future launches. "
            "Pressing End in game toggles it too."
        ),
    )
    parser.add_argument(
        "--ui-scale",
        type=int,
        choices=UI_SCALES,
        default=None,
        help=(
            "UI text scale percent for HUD/menu text: 100, 125, or "
            "150 (30px cap with large text). Overrides the saved "
            "preference and is saved for future launches. Pressing "
            "Insert in game cycles too; the window grows taller "
            "at 125/150 so board tiles stay the same size."
        ),
    )
    parser.add_argument(
        "--hints",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "first-run tutorial hints in the HUD. Overrides the "
            "saved preference and is saved for future launches; "
            "--no-hints turns them off. Pressing Delete in game "
            "dismisses the current hint or toggles hints."
        ),
    )
    parser.add_argument(
        "--slot",
        type=int,
        choices=SAVE_SLOTS,
        default=None,
        metavar="{1,2,3}",
        help=(
            "active save slot for the save/load keys. Slot 1 is "
            "the original savegame.json; slots 2 and 3 are "
            "savegame-slot2.json / savegame-slot3.json beside it. "
            "Overrides the saved preference and is saved for "
            "future launches. Pressing ScrollLock in game cycles "
            "slots too."
        ),
    )
    parser.add_argument(
        "--check-save",
        nargs="?",
        const="",
        default=None,
        metavar="PATH",
        help=(
            "inspect the save file (default ~/.aetherfall/"
            "savegame.json or $AETHERFALL_SAVE_PATH) and its "
            ".bak1-.bak3 backups, print recovery prompt data, and "
            "exit without launching; exit status 0 when the "
            "current save or a backup loads, 1 when none does. "
            "Read-only."
        ),
    )
    parser.add_argument(
        "--dev-tools",
        action="store_true",
        help=(
            "developer tools: F8 opens a debug overlay (seed, "
            "floor derivation, spawn counts, settings). Off by "
            "default, never saved in the run, and rules never "
            "read it. See docs/DEV_TOOLS.md."
        ),
    )
    parser.add_argument(
        "--inspect-seed",
        metavar="DEPTHS",
        nargs="?",
        const="1-10",
        default=None,
        help=(
            "print the seed inspector for --seed (or a random "
            "seed) over DEPTHS ('5', '1,5,10', or '1-10'; "
            "default 1-10) and exit without opening the game: "
            "level seed, biome, depth event, and RNG streams "
            "per floor."
        ),
    )
    parser.add_argument(
        "--test-spawns",
        metavar="DEPTHS",
        nargs="?",
        const="1-10",
        default=None,
        help=(
            "generate the --seed floors at DEPTHS (default "
            "1-10) headlessly, print spawn counts, check spawn "
            "invariants (walkable tiles, no overlaps, boss "
            "placement, stairs reachable), and exit 0/1 "
            "without opening the game. --class and "
            "--difficulty select the profile tested."
        ),
    )
    parser.add_argument(
        "--difficulty",
        choices=DIFFICULTY_ORDER,
        default=DEFAULT_DIFFICULTY,
        help=(
            "difficulty profile for --test-spawns only; a "
            "normal launch still picks difficulty on the menu."
        ),
    )
    parser.add_argument(
        "--data-dir",
        metavar="PATH",
        default=None,
        help=(
            "mod folder overlaying the bundled data/ JSON files: "
            "entries in its enemies.json/items.json/... add to or "
            "replace bundled entries by key, missing files fall "
            "back to bundled data. Also settable via the "
            "AETHERFALL_DATA_DIR environment variable. Broken mod "
            "files are reported and ignored, never crash the game. "
            "See docs/MODDING.md."
        ),
    )
    parser.add_argument(
        "--validate-data",
        metavar="PATH",
        nargs="?",
        const="",
        default=None,
        help=(
            "validate a mod folder (or, with no PATH, the "
            "--data-dir folder or the bundled data/) and exit: "
            "prints readable errors/warnings, exit code 0 when "
            "valid, 1 otherwise. Does not start the game."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"aetherfall {__version__}"
    )
    return parser.parse_args(argv)


def run_profile_cli(args: argparse.Namespace) -> int | None:
    """Handle --export/--import/--verify-profile, or None to play.

    Runs before any preference is loaded or saved, so importing a
    bundle is never half-overwritten by launch-flag persistence,
    and never opens a window.
    """
    export = getattr(args, "export_profile", None)
    importing = getattr(args, "import_profile", None)
    verify = getattr(args, "verify_profile", None)
    if export is None and importing is None and verify is None:
        return None
    try:
        if export is not None:
            report = export_profile_bundle(
                Path(export) if export else default_bundle_path(),
                app_version=__version__,
            )
        elif importing is not None:
            report = import_profile_bundle(Path(importing))
        else:
            # verify is not None here: the guard above returned
            # already when all three were None.
            assert verify is not None
            report = verify_profile_bundle(Path(verify))
    except ProfileBundleError as error:
        print(f"Profile sync failed: {error}")
        return 1
    print(report.describe())
    if report.backups:
        print(
            f"Kept {len(report.backups)} pre-import backup(s) "
            "(.pre-import.bak)."
        )
    return 0



def check_floor_spawns(game: Game) -> list[str]:
    """Spawn invariants for one generated floor; [] means clean.

    The spawn tester's contract: hero/stairs/enemies/items/
    traps/shrines stand on floor, living combatants never share
    a tile, exactly one boss guards boss floors (and none
    elsewhere), and the stairs are reachable on foot (pillars
    and locked doors are wall in the grid, so plain A* over the
    grid is the honest check; the locked alcove's loot is
    deliberately not required reachable without its key).
    """
    problems: list[str] = []

    def require_floor(position, label: str) -> None:
        if not is_walkable(game.grid, position[0], position[1]):
            problems.append(f"{label} at {position} is not on floor")

    require_floor(game.player.position, "hero")
    require_floor(game.stairs, "stairs")
    if game.player.position == game.stairs:
        problems.append("hero spawns on the stairs")
    occupied = {game.player.position}
    for enemy in game.enemies:
        if not enemy.is_alive:
            continue
        require_floor(enemy.position, f"enemy {enemy.key}")
        if enemy.position in occupied:
            problems.append(
                f"enemy {enemy.key} shares tile {enemy.position}"
            )
        occupied.add(enemy.position)
    for label, objects in (
        ("item", game.items),
        ("trap", game.traps),
        ("shrine", game.shrines),
    ):
        for obj in objects:
            require_floor(obj.position, f"{label} {obj.key}")
            if label != "item" and obj.position == game.stairs:
                problems.append(f"{label} {obj.key} is on the stairs")
    bosses = [enemy for enemy in game.enemies if enemy.is_boss]
    expected_bosses = 1 if game.level % 5 == 0 else 0
    if len(bosses) != expected_bosses:
        problems.append(
            f"depth {game.level} has {len(bosses)} bosses, "
            f"expected {expected_bosses}"
        )
    if not astar(game.grid, game.player.position, game.stairs):
        problems.append("stairs are not reachable from the hero spawn")
    return problems


def dev_cli_report(
    args: argparse.Namespace, seed: int
) -> tuple[list[str], bool] | None:
    """Lines + ok for --inspect-seed/--test-spawns, else None.

    Pure reporting over the real generation path: the spawn
    tester builds an actual ``Game`` per depth (never saved,
    no records/history paths, so nothing touches the player's
    home) and checks it with :func:`check_floor_spawns`.
    """
    inspect = getattr(args, "inspect_seed", None)
    test = getattr(args, "test_spawns", None)
    if inspect is None and test is None:
        return None
    lines: list[str] = []
    ok = True
    if inspect is not None:
        lines.extend(
            format_seed_report(seed_report(seed, parse_depths(inspect)))
        )
    if test is not None:
        difficulty = getattr(args, "difficulty", DEFAULT_DIFFICULTY)
        hero_class = getattr(args, "hero_class", None) or DEFAULT_HERO_CLASS
        lines.append(
            f"Spawn test: seed {seed}, {difficulty}, {hero_class}"
        )
        for depth in parse_depths(test):
            game = Game(
                seed=seed,
                difficulty=difficulty,
                hero_class=hero_class,
                dev_tools=True,
            )
            game.level = depth
            game._generate_level()
            summary = spawn_summary(
                enemies=game.enemies,
                items=game.items,
                traps=game.traps,
                shrines=game.shrines,
                doors=game.doors,
            )
            problems = check_floor_spawns(game)
            ok = ok and not problems
            event = game.floor_event.key if game.floor_event else "none"
            lines.append(
                f"  depth {depth} ({game.biome.key}, event {event}): "
                f"{summary['enemies']} enemies "
                f"({format_counts(summary['enemies_by_key'])}), "
                f"{summary['elites']} elites, "
                f"{summary['bosses']} boss, "
                f"{summary['items']} items, "
                f"{summary['traps']} traps, "
                f"{summary['shrines']} shrines, "
                f"{summary['doors']} doors — "
                f"{'ok' if not problems else 'FAIL'}"
            )
            lines.extend(f"    ! {problem}" for problem in problems)
    return lines, ok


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
    if getattr(args, "arena", False):
        return False
    explicit = getattr(args, "tutorial", None)
    if explicit is not None:
        return bool(explicit)
    if tutorial_seen or getattr(args, "daily", False):
        return False
    return getattr(args, "seed", None) is None


def display_flags(fullscreen: bool, platform: str | None = None) -> int:
    """pygame display flags for a mode; always SCALED.

    ``pygame.SCALED`` keeps the logical size at the windowed size
    and scales it to the display in fullscreen, so HUD, overlays,
    and the minimap render identically in both modes and toggling
    never needs a layout change.  In a browser (pygbag) the canvas
    owns fullscreen, so ``FULLSCREEN`` is dropped there.
    """
    flags = pygame.SCALED
    if fullscreen and not is_web_platform(platform):
        flags |= pygame.FULLSCREEN
    return flags


def logical_size(ui_scale: int = 100) -> tuple[int, int]:
    """Logical window size for a UI scale (board + HUD strip).

    Width and board height never change; the HUD strip grows at
    125%/150% so scaled HUD text fits without shrinking tiles.
    """
    return (
        GRID_WIDTH * TILE_SIZE,
        GRID_HEIGHT * TILE_SIZE + hud_height(ui_scale),
    )


def apply_display_mode(
    fullscreen: bool, ui_scale: int = 100
) -> pygame.Surface:
    """(Re)create the display surface in the requested mode."""
    return pygame.display.set_mode(
        logical_size(ui_scale),
        display_flags(fullscreen),
    )


async def run_game(argv: list[str] | None = None) -> int:
    """The game loop as a coroutine.

    Desktop ``main()`` drives it with ``asyncio.run``; the pygbag
    web entry point awaits it directly.  The per-frame
    ``await asyncio.sleep(0)`` is what hands control back to the
    browser event loop — without it the tab freezes.  On desktop it
    is a no-op yield, so behaviour is unchanged.
    """
    args = parse_cli_args(argv)
    if args.validate_data is not None:
        target = (
            Path(args.validate_data).expanduser()
            if args.validate_data
            else resolve_data_dir(args.data_dir) or bundled_data_dir()
        )
        report = validate_data_dir(target)
        for line in report.lines():
            print(line)
        return 0 if report.ok else 1
    if args.export_achievements is not None:
        # Read-only export: no pygame, no records write, no invented
        # unlock times. A missing/corrupt records file exports the
        # all-locked document rather than failing.
        state = load_achievement_state(default_records_path())
        if args.export_achievements == "-":
            print(
                export_json(state, game_version=__version__), end=""
            )
        elif not write_export(
            Path(args.export_achievements),
            state,
            game_version=__version__,
        ):
            raise SystemExit(
                "aetherfall: could not write achievement export to "
                f"{args.export_achievements}"
            )
        return 0
    if args.export_leaderboard is not None or args.import_leaderboard:
        leaderboard_path = default_leaderboard_path()
        if args.import_leaderboard:
            _entries, added, _saved = import_leaderboard(
                leaderboard_path, Path(args.import_leaderboard)
            )
            print(
                f"Imported {added} new leaderboard "
                f"{'entry' if added == 1 else 'entries'}."
            )
        if args.export_leaderboard is not None:
            entries, last_name = load_leaderboard_state(leaderboard_path)
            text = export_leaderboard(entries, last_name)
            if args.export_leaderboard == "-":
                print(text, end="")
            else:
                Path(args.export_leaderboard).write_text(
                    text, encoding="utf-8"
                )
                print(f"Leaderboard exported to {args.export_leaderboard}.")
        return 0
    if args.replay is not None:
        return replay_cli(Path(args.replay))
    if getattr(args, "check_save", None) is not None:
        # Read-only save inspection; never touches preferences,
        # records, or the save files themselves.
        target = (
            Path(args.check_save)
            if args.check_save
            else default_save_path()
        )
        prompt = Game.save_recovery_prompt(target)
        for line in prompt.lines():
            print(line)
        loadable = any(
            candidate.loadable for candidate in prompt.candidates
        )
        raise SystemExit(0 if loadable else 1)
    sync_result = run_profile_cli(args)
    if sync_result is not None:
        return sync_result

    mod_errors = set_data_dir(resolve_data_dir(args.data_dir))
    seed, seed_message, daily = launch_seed(args)
    # Dev reports are print-and-exit: no window, no settings or
    # records touched. A bad depth spec is a readable error and
    # exit 2, not a traceback.
    try:
        dev_report = dev_cli_report(args, seed)
    except ValueError as error:
        print(f"aetherfall: {error}")
        return 2
    if dev_report is not None:
        lines, ok = dev_report
        print("\n".join(lines))
        return 0 if ok else 1
    keybindings, binding_errors = load_keybindings()
    pad_bindings, pad_errors = load_gamepad_bindings()
    # File-level failures are reported identically by both
    # loaders; list each problem once.
    binding_errors += [
        error for error in pad_errors if error not in binding_errors
    ]
    pad_intents = invert_pad_bindings(pad_bindings)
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
    music_enabled = (
        args.music
        if args.music is not None
        else load_music_preference(settings_path)
    )
    if args.music is not None:
        save_music_preference(music_enabled, settings_path)
    music_volume = normalize_music_volume(
        args.music_volume
        if args.music_volume is not None
        else load_music_volume_preference(settings_path)
    )
    if args.music_volume is not None:
        save_music_volume_preference(music_volume, settings_path)
    dynamic_music = (
        args.dynamic_music
        if args.dynamic_music is not None
        else load_dynamic_music_preference(settings_path)
    )
    if args.dynamic_music is not None:
        save_dynamic_music_preference(dynamic_music, settings_path)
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
    chromatic_flash = (
        args.chromatic_flash
        if args.chromatic_flash is not None
        else load_chromatic_flash_preference(settings_path)
    )
    if args.chromatic_flash is not None:
        save_chromatic_flash_preference(chromatic_flash, settings_path)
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
    speedrun = (
        args.speedrun
        if args.speedrun is not None
        else load_speedrun_preference(settings_path)
    )
    if args.speedrun is not None:
        save_speedrun_preference(speedrun, settings_path)
    animation_speed = (
        args.animation_speed
        if args.animation_speed is not None
        else load_animation_speed_preference(settings_path)
    )
    if args.animation_speed is not None:
        save_animation_speed_preference(animation_speed, settings_path)
    # Seasonal events default on (saved preference); naming a
    # festival turns them on for this launch only, while an
    # explicit --no-seasonal-events still wins and leaves the
    # festival resolved for F8. Only the explicit on/off flag
    # persists; the festival choice never does.
    seasonal_events = (
        args.seasonal_events
        if args.seasonal_events is not None
        else load_seasonal_events_preference(settings_path)
    )
    if args.seasonal_events is not None:
        save_seasonal_events_preference(seasonal_events, settings_path)
    elif args.seasonal_event not in (None, "auto", "off"):
        seasonal_events = True
    companion = (
        args.companion
        if args.companion is not None
        else load_companion_preference(settings_path)
    )
    if args.companion is not None:
        save_companion_preference(companion, settings_path)
    # Which companion travels (sprite or moss pup) is its own
    # persisted preference, chosen in the companion choice
    # overlay; a launch never overrides it.
    companion_kind = load_companion_kind_preference(settings_path)
    text_spacing = (
        args.text_spacing
        if args.text_spacing is not None
        else load_text_spacing_preference(settings_path)
    )
    if args.text_spacing is not None:
        save_text_spacing_preference(text_spacing, settings_path)
    ui_scale = (
        args.ui_scale
        if args.ui_scale is not None
        else load_ui_scale_preference(settings_path)
    )
    if args.ui_scale is not None:
        save_ui_scale_preference(ui_scale, settings_path)
    hints_enabled, hints_seen = load_hint_preferences(settings_path)
    if args.hints is not None:
        hints_enabled = args.hints
        save_hint_preferences(hints_enabled, hints_seen, settings_path)
    save_slot = (
        args.slot
        if args.slot is not None
        else load_save_slot_preference(settings_path)
    )
    if args.slot is not None:
        save_save_slot_preference(save_slot, settings_path)
    pygame.init()
    screen = apply_display_mode(fullscreen, ui_scale)
    pygame.display.set_caption("Aetherfall")
    font = pygame.font.SysFont(None, 20)
    clock = pygame.time.Clock()
    sounds = SoundBank(
        muted=muted,
        music_enabled=music_enabled,
        music_volume=music_volume / 100,
    )
    tutorial = should_auto_tutorial(
        args, load_tutorial_seen_preference(settings_path)
    )
    game = Game(
        seed=seed,
        hero_class=args.hero_class or DEFAULT_HERO_CLASS,
        run_mode=getattr(args, "run_mode", None) or DEFAULT_RUN_MODE,
        # An arena attempt is never an ironman dungeon run.
        ironman=args.ironman and not args.arena,
        keybindings=keybindings,
        gamepad_bindings=pad_bindings,
        choosing_difficulty=not tutorial and not args.arena,
        tutorial=tutorial,
        arena=args.arena,
        arena_records_path=default_arena_records_path(),
        seed_message=seed_message,
        records_path=default_records_path(),
        profile_path=default_profile_path(),
        meta_perks=args.meta_perks,
        meta_perk=args.perk,
        palette=palette,
        palette_path=settings_path,
        large_text=large_text,
        muted=muted,
        history_path=default_history_path(),
        # An arena attempt is never a daily dungeon run, even if
        # --daily supplied its seed.
        daily=daily and not args.arena,
        fullscreen=fullscreen,
        lighting=lighting,
        reduced_motion=reduced_motion,
        effects_intensity=effects_intensity,
        chromatic_flash=chromatic_flash,
        brightness=brightness,
        lore=lore,
        lang=lang,
        # The tutorial is the first-launch introduction; the lore
        # page would only bury its first prompt.
        show_intro=not tutorial and not args.arena,
        animation_speed=animation_speed,
        speedrun=speedrun,
        speedrun_path=default_speedrun_path(),
        text_spacing=text_spacing,
        keybinding_warnings=tuple(binding_errors)
        + tuple(fixed_menu_key_warnings(keybindings)),

        dev_tools=args.dev_tools,
        log_export_path=(
            Path(args.log_export_path)
            if args.log_export_path
            else default_log_export_path()
        ),
        screenshots_dir=(
            Path(args.screenshots_dir)
            if args.screenshots_dir
            else default_screenshots_dir()
        ),
        music_enabled=music_enabled,
        music_volume=music_volume,
        dynamic_music=dynamic_music,
        ascension=args.ascension,
        leaderboard_path=default_leaderboard_path(),
        player_name=args.name or "",
        quest=args.quest if args.quest is not None else True,
        final_boss=args.final_boss,

        replay_dir=default_replay_dir(),
        coop=args.coop or args.players == 2,
        hero_class_2=args.hero_class_2,
        seasonal_events=seasonal_events,
        seasonal_event=args.seasonal_event,
        companion=companion,
        companion_kind=companion_kind,
        ui_scale=ui_scale,
        hints_enabled=hints_enabled,
        hints_seen=hints_seen,
        save_slot=save_slot,
        save_path=default_save_path(),
        profile_bundle_path=default_bundle_path(),
        keybindings_path=default_keybindings_path(),
    )
    game.sounds = sounds
    game.sync_music()
    for message in binding_errors:
        game.log.append(f"Keybindings: {message}")
    for warning in fixed_menu_key_warnings(keybindings):
        game.log.append(f"Keybindings: {warning}")

    if data_dir() is not None:
        game.log.append(f"Mod data: {data_dir()}")
    for message in mod_errors:
        game.log.append(f"Mod data: {message}")

    running = True
    applied_fullscreen = game.fullscreen
    pads = open_gamepads(pad_intents)
    applied_ui_scale = game.ui_scale
    music_frame_ms = pygame.time.get_ticks()
    while running:
        now_ms = pygame.time.get_ticks()
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type in (
                pygame.JOYBUTTONDOWN,
                pygame.JOYHATMOTION,
                pygame.JOYAXISMOTION,
                pygame.JOYDEVICEADDED,
                pygame.JOYDEVICEREMOVED,
            ):
                game = dispatch_gamepad_event(
                    event, game, pads, now_ms, pad_intents
                )
            elif event.type == pygame.MOUSEBUTTONDOWN:
                game.handle_pointer(
                    event.pos[0], event.pos[1], button=event.button
                )
            elif event.type == pygame.FINGERDOWN:
                # Touch coordinates are normalized to the window;
                # SCALED keeps the logical size fixed, so map them
                # onto it directly.
                game.handle_pointer(
                    int(event.x * GRID_WIDTH * TILE_SIZE),
                    int(
                        event.y
                        * (GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
                    ),
                    button=1,
                )
            elif event.type == pygame.KEYDOWN:
                game = handle_key(event.key, game, sounds)
                if (
                    game.fullscreen != applied_fullscreen
                    or game.ui_scale != applied_ui_scale
                ):
                    # F11/F7 toggled state; apply the mode without
                    # restarting the run. SCALED keeps the logical
                    # size for fullscreen; UI scale grows the HUD
                    # strip (logical_size), board tiles unchanged.
                    try:
                        screen = apply_display_mode(
                            game.fullscreen, game.ui_scale
                        )
                        applied_fullscreen = game.fullscreen
                        applied_ui_scale = game.ui_scale
                    except pygame.error as error:
                        game.fullscreen = applied_fullscreen
                        game.ui_scale = applied_ui_scale
                        screen = apply_display_mode(
                            applied_fullscreen, applied_ui_scale
                        )
                        game.log.append(
                            f"Could not switch display mode: {error}"
                        )
        game.sync_music()
        game.update_music_layers(
            min(0.1, max(0.0, (now_ms - music_frame_ms) / 1000.0))
        )
        music_frame_ms = now_ms
        for pad_state in pads.values():
            intent = pad_state.poll(now_ms)
            if intent is not None:
                game = handle_gamepad(intent, game)
        # Click-to-move: one queued step per interval, interruptible
        # by any key/tap and by new danger (see advance_touch_path).
        game.advance_touch_path(pygame.time.get_ticks())
        draw(screen, game, font, now_ms=pygame.time.get_ticks())
        clock.tick(30)
        # Yield to the browser event loop under pygbag; harmless
        # on desktop.  Never remove: a blocking loop freezes the tab.
        await asyncio.sleep(0)

    pygame.quit()
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run_game(argv))


if __name__ == "__main__":
    raise SystemExit(main())
