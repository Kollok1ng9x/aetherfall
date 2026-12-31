"""Internationalization scaffolding: a string table + lookup.

Pure and headless (no pygame), like the other ``core`` modules.
English is the source language and the fallback: ``translate``
looks in the requested language first, then English, then returns
the key itself, so a missing translation can never crash or blank
the UI -- it just shows English (or, for a typo'd key, the key,
which tests catch).

Adding a language means adding one dict to ``STRINGS`` with the
same keys; ``coverage`` reports how complete it is. Data-file
names (enemies, items, biomes, difficulties) are not in the table
yet and stay in English in every language.
"""

from __future__ import annotations

from typing import cast

LANGUAGES = ("en", "pt", "es")
DEFAULT_LANGUAGE = "en"

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # Shared labels / toggles
        "on": "on",
        "off": "off",
        "on_f": "on",
        "off_f": "off",
        "or_word": "or",
        "aegis_shield": "Aegis: a holy shield ({amount}) guards you.",
        "motion_reduced": "reduced",
        "motion_full": "full",
        "palette_default": "Default",
        "palette_colorblind": "Colorblind-friendly",
        "brightness_dim": "dim",
        "brightness_normal": "normal",
        "brightness_bright": "bright",
        "brightness_vivid": "vivid",
        "seed": "Seed: {seed}",
        "daily_seed": "Daily seed: {seed}",
        "weekly_seed": "Weekly seed: {seed}",
        "weekly_mod_blood_moon_label": "Blood Moon Rising",
        "weekly_mod_blood_moon_desc": (
            "a blood moon rises on every floor"
        ),
        "weekly_mod_cursed_depths_label": "Cursed Depths",
        "weekly_mod_cursed_depths_desc": "every floor is cursed",
        "weekly_mod_eternal_night_label": "Eternal Night",
        "weekly_mod_eternal_night_desc": (
            "darkness every floor — sight reaches less far"
        ),
        "weekly_mod_golden_fever_label": "Golden Fever",
        "weekly_mod_golden_fever_desc": (
            "foes drop gold twice as often"
        ),
        "weekly_mod_bitter_cup_label": "Bitter Cup",
        "weekly_mod_bitter_cup_desc": "potions heal half",
        "weekly_mod_swarm_label": "Swarm",
        "weekly_mod_swarm_desc": "one extra enemy per room",
        "weekly_mod_glass_cannon_label": "Glass Cannon",
        "weekly_mod_glass_cannon_desc": (
            "hero damage +2, hero defense -1"
        ),
        "weekly_mod_hoarders_dream_label": "Hoarder's Dream",
        "weekly_mod_hoarders_dream_desc": "chest loot is doubled",
        "weekly_mod_swift_descent_label": "Swift Descent",
        "weekly_mod_swift_descent_desc": "foes gain +1 speed",
        "weekly_mod_second_wind_label": "Second Wind",
        "weekly_mod_second_wind_desc": (
            "descending restores full HP"
        ),
        "menu_weekly_challenge": (
            "Weekly challenge (W): {modifier} — {description}. "
            "Best this week: {best}."
        ),
        "pref_save_failed": " (Could not save the preference.)",
        "quest.bounty.announce": (
            "Bounty: slay {target} — reward {reward}."
        ),
        "palette_msg": "Palette: {label}.",
        "large_text_on": "Large text: on.",
        "large_text_off": "Large text: off.",
        "sound_on": "Sound: on.",
        "sound_off": "Sound: off (muted).",
        "fullscreen_on": "Fullscreen: on (F11 toggles).",
        "fullscreen_off": "Fullscreen: off, windowed (F11 toggles).",
        "lighting_on": "Torch lighting: on (F2 toggles).",
        "lighting_off": "Torch lighting: off (F2 toggles).",
        "motion_on": "Reduced motion: on (F3 toggles).",
        "motion_off": "Reduced motion: off, full animation (F3 toggles).",
        "effects_msg": "Effects intensity: {label} (F4 cycles 100/50/0).",
        "effects_motion_note": " Reduced motion overrides it to 0 for now.",
        "brightness_msg": "Brightness: {label} (F6 cycles).",
        "game_saved": "Game saved.",
        "game_loaded": "Game loaded.",
        "could_not_save": "Could not save: {error}",
        "could_not_load": "Could not load: {error}",
        "screenshot_saved": "Screenshot saved: {name}",
        "screenshot_failed": "Could not save the screenshot: {error}",
        # Companion choice (Settings, then the companion key)
        "companion_choice_title": (
            "Companion — who travels with you? (free choice)"
        ),
        "companion_choice_sprite": (
            "Aether Sprite — floats beside you, zaps a visible "
            "enemy for 1 damage every few turns, and points out "
            "potions."
        ),
        "companion_choice_pup": (
            "Moss Pup — a mossy pup that follows at your heels; "
            "after a fight on each floor, it fetches a health "
            "potion or arrows when you are running low."
        ),
        "companion_choice_none": "Travel alone — no companion.",
        "companion_choice_current": " (current)",
        "companion_choice_keep": "Esc: keep your current companion.",
        "companion_chose_sprite": (
            "The Aether Sprite joins you — it zaps visible foes "
            "and hints at potions."
        ),
        "companion_chose_pup": (
            "The Moss Pup joins you — it fetches supplies after "
            "a fight when you run low."
        ),
        "companion_chose_none": (
            "You travel alone — no companion this run."
        ),
        "pup_fetch_potion": (
            "The Moss Pup bounds off and returns with a Health Potion."
        ),
        "pup_fetch_arrows": (
            "The Moss Pup bounds off and returns with {count} arrows."
        ),
        "pup_fetch_heal": (
            "Trained by the Beastmaster, the Moss Pup's return "
            "also restores {amount} of your health."
        ),
        # Difficulty menu
        "menu_choose": "Choose difficulty",
        "menu_step_hero": "STEP 1 — CHOOSE YOUR HERO",
        "menu_step_difficulty": "STEP 2 — CHOOSE DIFFICULTY",
        "menu_how_to_play": (
            "HOW TO PLAY — Find the stairs, go as deep as you can."
        ),
        "menu_step_start": "STEP 3 — PRESS ENTER TO START",
        "menu_more_options": "MORE OPTIONS — S seed, D daily seed",
        "hud_foes": "Foes: {count}",
        "hud_heal_count": "Heal {count}",
        "menu_recommended": " (recommended)",
        "menu_palette": (
            "Palette: {label} (C toggles; --palette colorblind also works)"
        ),
        "menu_large_text": (
            "Large text: {state} (T toggles; --large-text also works)"
        ),
        "menu_sound": "Sound: {state} (M toggles; --mute also works)",
        "menu_fullscreen": (
            "Fullscreen: {state} (F11 toggles; --fullscreen also works)"
        ),
        "menu_light_motion": (
            "Torch lighting: {lighting} (F2 toggles; --no-lighting also "
            "works)  Motion: {motion} (F3 toggles; --reduced-motion "
            "also works)"
        ),
        "menu_effects_brightness": (
            "Effects intensity: {effects} (F4 cycles 100/50/0)  "
            "Brightness: {brightness} (F6 cycles; --brightness also works)"
        ),
        "menu_overlays": (
            "I inventory. L inspect. P past runs. F1 help. "
            "(Free; Esc closes.)"
        ),
        "menu_enter_seed": (
            "Enter seed: {entry}_ (digits, Enter confirms, Esc cancels)"
        ),
        "menu_footer": (
            "Press 1, 2, or 3. Enter/Esc starts on Normal. "
            "S enters a seed. D daily seed."
        ),
        "menu_language": "Language: {label} (--lang en|pt also works)",
        "seed_only_at_start": "Seeds can only be entered at run start.",
        "seed_set": "Seed set to {seed}.",
        "daily_only_menu": "Daily runs start from the run-start menu.",
        "weekly_only_menu": "Weekly runs start from the run-start menu.",
        # HUD
        "hud_level": "Level {level}",
        "hud_seed": "Seed {seed}",
        "hud_daily_seed": "Daily seed {seed}",
        "hud_weekly_seed": "Weekly seed {seed}",
        "hud_enemies": "Enemies: {count}",
        "hud_fullscreen": "Fullscreen: {state} (F11)",
        "hud_sound": "Sound: {state} ({key})",
        "hud_heal": "Heal: {count}",
        "hud_regen": "Regen: {count}",
        "hud_stun": "Stun: {count}",
        "hud_frost": "Frost: {count}",
        "hud_blink": "Blink: {count}",
        "hud_smoke": "Smoke: {count}",
        "hud_arrows": "Arrows: {count}",
        "hud_keys": "Keys: {count}",
        "hud_healing_potions": "Healing potions: {count}",
        "hud_regen_potions": "Regen potions: {count}",
        "hud_stun_bombs": "Stun bombs: {count}",
        "hud_frost_bombs": "Frost bombs: {count}",
        "hud_blink_scrolls": "Blink scrolls: {count}",
        "hud_smoke_bombs": "Smoke bombs: {count}",
        "hud_palette": "Palette: {label} ({key})",
        "hud_large_text": "Large text ({key})",
        "hud_inventory": "{key} inventory",
        "hud_inspect": "{key} inspect",
        "hud_past_runs": "{key} past runs",
        "hud_help": "{key} help",
        "hud_no_effects": "No status effects",
        "hud_move": "{keys} move",
        "hud_target": "{key} target",
        "hud_shoot": "{key} shoot",
        "hud_stun_key": "{key} stun",
        "hud_frost_key": "{key} frost",
        "hud_smoke_key": "{key} smoke",
        "hud_heal_key": "{key} heal",
        "hud_regen_key": "{key} regen",
        "hud_blink_key": "{key} blink",
        "hud_wait": "{key} wait",
        "hud_descend": "{key} descend",
        "hud_save": "{key} save",
        "hud_load": "{key} load",
        "hud_restart": "{key} restart",
        "hud_cancel": "{key} cancel",
        "hud_items": "{key} items",
        "hud_past": "{key} past",
        "armor_none": "Armor: none, defense {defense}",
        "armor": "Armor: {name} (+{bonus}), defense {defense}",
        "weapon_none": "Weapon: none, attack {attack}",
        "weapon": "Weapon: {name} (+{bonus}), attack {attack}",
        "controls_line": (
            "{move} {target} target {shoot} shoot {stun} stun "
            "{frost} frost {smoke} smoke {cancel} cancel {heal} heal "
            "{regen} regen {blink} blink {wait} {descend} down "
            "{save}/{load} save/load {restart} restart"
        ),
        # Overlays
        "overlay_footer": "{keys} closes; other keys wait until it is closed.",
        "inventory_title": "Inventory — inspecting is free (no turn spent)",
        "inventory_empty": "You carry nothing.",
        "inventory_equipped": "Equipped: {armor}; {weapon} (melee only).",
        "statuses_none": "Active statuses: none.",
        "statuses_prefix": "Active statuses: ",
        "help_title": "Help — controls and rules (free to read)",
        "help_move": "Move {keys}: bump an enemy to attack. Wait: {wait}.",
        "help_target": (
            "Target {target}; shoot {shoot}; stun bomb {stun}; "
            "frost bomb {frost}; smoke bomb {smoke}."
        ),
        "help_items": (
            "Heal {heal}; regeneration {regen}; blink scroll {blink}; "
            "descend {descend}."
        ),
        "help_display": (
            "Inventory {inventory}; help {help}; palette {palette}; "
            "large text {large_text}. Sound {mute}; light {lighting}; "
            "motion {motion}; fx {effects} ({effects_label}); "
            "bright {brightness}."
        ),
        "help_system": (
            "Inspect {inspect} (cycles visible enemies); past runs "
            "{records}. Cancel {cancel}; save {save}; load {load}; "
            "restart {restart}."
        ),
        "help_menu_keys_1": (
            "Menu keys are fixed: 1/2/3 difficulty, S seed, "
            "D daily, C palette, T text, M sound,"
        ),
        "help_menu_keys_2": (
            "I inventory, L inspect, P past runs, F1 help, "
            "F2 lighting, F3 motion, F4 effects, F6 bright, "
            "F11 fullscreen."
        ),
        "help_goal": (
            "Goal: find the stairs (>) and descend deep. "
            "Biome: {biome} (shifts every 2 depths)."
        ),
        "help_warden": (
            "Every 5th level the Aether Warden's ward seals the "
            "stairs until it falls."
        ),
        "help_doors": (
            "Locked doors guard optional loot: a brass key opens "
            "one, but the stairs never need it."
        ),
        "help_traps": (
            "Traps hide until you step beside one; revealed traps "
            "still spring — walk around them, or disarm one beside "
            "you: a turn, 60% + 3% per level, +5 XP, and a slip "
            "springs it."
        ),
        "help_shrine": (
            "Shrines ({glyph}) heal {percent}% max HP once: "
            "step on one while hurt."
        ),
        "help_shrine_ready": (
            "At full HP it stays ready; spent shrines are ordinary floor."
        ),
        "help_ward": (
            "Ward shrines ({glyph}) clear poison/stun/frozen "
            "and steady you {turns} turns, once."
        ),
        "help_ward_ready": (
            "With nothing to clear while steadied, a ward stays ready."
        ),
        "help_forge_shrine": (
            "Forge shrines ({glyph}) imbue your weapon with the "
            "enchantment they name, for gold, once."
        ),
        "help_forge_shrine_ready": (
            "Replacing an enchantment always asks first; "
            "declining costs nothing."
        ),
        "help_tinker": (
            "The Tinker ({glyph}) strips your weapon's enchantment "
            "or rerolls it into a different one, for gold, once."
        ),
        "help_tinker_ready": (
            "A reroll never returns the enchantment it replaces; "
            "declining costs nothing."
        ),
        "help_cartographer": (
            "The Cartographer ({glyph}) charts the whole floor's "
            "layout for gold, once — geometry only, like a Scroll "
            "of Mapping."
        ),
        "help_cartographer_ready": (
            "A charted floor shows walls and halls on the map, "
            "but no markers; declining costs nothing."
        ),
        "help_alchemist": (
            "The Alchemist ({glyph}) transmutes any two "
            "drinkables you carry into one fine brew, for a "
            "small fee — once."
        ),
        "help_alchemist_ready": (
            "The brew is fixed for the floor, so there is "
            "nothing to fish for; declining costs nothing."
        ),
        "help_beastmaster": (
            "The Beastmaster ({glyph}) trains your travelling "
            "companion for gold — or recruits one if you travel "
            "alone — once."
        ),
        "help_beastmaster_ready": (
            "Training lasts the whole run; declining costs "
            "nothing."
        ),
        "help_jeweler": (
            "The Jeweler ({glyph}) re-cuts your worn amulet "
            "into a different one — or buys it outright — once."
        ),
        "help_jeweler_ready": (
            "The stone he will cut is fixed for the floor; "
            "declining costs nothing."
        ),
        "help_poison": (
            "Poison ticks each turn; regeneration heals first. "
            "Health potions cure poison."
        ),
        "help_stun_1": (
            "Stun/frozen skip actions; any damage shatters frozen. "
            "Recovering steadies you"
        ),
        "help_stun_2": (
            "against the next stun or freeze, so neither can lock you out."
        ),
        "help_ranged": (
            "Ranged enemies aim for a turn first — break sight, "
            "close in, shoot, or smoke ({smoke}) to clear aim."
        ),
        "help_elites": (
            "Star-marked elites (level 3+) are tougher and always "
            "drop a health potion."
        ),
        "help_free": (
            "Free actions: targeting/cancel, palette, large text, "
            "mute, lighting, motion, effects, F11, overlays."
        ),
        "inspect_none_title": "Inspect — no enemy in sight",
        "inspect_none_body": "Only enemies you can see can be inspected.",
        "inspect_footer": (
            "{key} cycles visible enemies; Esc closes; inspecting is free."
        ),
        "inspect_title": "Inspect — {name} ({position} of {total} visible)",
        "inspect_tier": "Tier {tier}. ",
        "inspect_stats": (
            "{tier}HP {hp}/{max_hp}. Attack {attack}. "
            "Defense {defense}. Speed {speed}. {tiles} tiles away."
        ),
        "inspect_ranged": (
            "Ranged: range {range}, attack {attack}; aims a turn "
            "first, then fires."
        ),
        "inspect_melee": "Melee only; no ranged attack.",
        "inspect_inflicts": "Hits inflict {name} ({detail}).",
        "inspect_no_status": "Hits inflict no status.",
        "inspect_boss": "Boss: its ward seals the stairs until it falls.",
        "inspect_elite": "Elite: tougher than its kind; drops a {drop}.",
        "records_title": "Records — best runs and recent history (free to read)",
        "records_empty_1": "No finished runs yet. Your history starts",
        "records_empty_2": "with your first fall; good luck down there.",
        "records_recent": "Recent runs (newest first, {shown} of {kept} kept):",
        "records_daily_today_best": "Daily today {date} ({modifier}): {result}",
        "records_weekly_week_best": (
            "Weekly this week {week} ({modifier}): {result}"
        ),
        "records_weekly_week_none": (
            "Weekly this week {week} ({modifier}): not attempted yet"
        ),
        "records_daily_today_none": (
            "Daily today {date} ({modifier}): not attempted yet"
        ),
        # Opening log
        "log_opening": (
            "You descend into Aetherfall — the {biome}. {tagline} "
            "Difficulty: {difficulty}. {seed}."
        ),
        "log_daily": (
            "Daily run: today's date is the seed (YYYYMMDD), "
            "so everyone gets this dungeon today."
        ),
        "log_weekly": (
            "Weekly run: this week's ISO week is the seed (YYYYWW), "
            "so everyone gets this dungeon all week."
        ),
        "log_controls": (
            "Move with {move}. {shoot} shoots; {target} targets; "
            "{stun} stuns; {heal} heals; {regen} regenerates; "
            "{blink} reads a blink scroll; {frost} throws a frost bomb."
        ),
        "log_equip": (
            "Walk over armor and weapons to equip them if they beat "
            "yours. Cultists stun!"
        ),
        "log_archers": (
            "Archers aim for a turn before firing — break their "
            "line of sight, or use a smoke bomb ({smoke}, from "
            "level 2) to clear their aim!"
        ),
        "log_traps": (
            "Watch for hidden traps: step next to one to spot it, "
            "then walk around it — stepping on it springs it."
        ),
        "trap.alarm.none": (
            "You step on a {name}! A bell rings out — "
            "but nothing nearby hears it."
        ),
        "trap.alarm.one": (
            "You step on a {name}! A bell rings out — 1 enemy is "
            "alerted to you for {duration} turns!"
        ),
        "trap.alarm.many": (
            "You step on a {name}! A bell rings out — {count} "
            "enemies are alerted to you for {duration} turns!"
        ),
        "trap.disarm.none": (
            "No spotted trap beside you to disarm. "
            "Step next to a trap to spot it first."
        ),
        "trap.disarm.success": (
            "You carefully disarm the {name}. +{xp} XP."
        ),
        "trap.disarm.fail": (
            "Your hand slips disarming the {name} — it springs!"
        ),
        # Throwing knives (aim, refusal, lost target, empty stack)
        "knife.aim": (
            "Throwing a knife at {name} ({distance} tiles, "
            "HP {hp}/{max_hp}).{forecast} {target_key} cycles, "
            "{shoot_key} throws, {cancel_key} cancels."
        ),
        "knife.no_target": (
            "No enemy in knife range with a clear throw. "
            "(Knife kept.)"
        ),
        "knife.target_lost": (
            "Your target is no longer a legal throw. "
            "Press {target_key} to target again."
        ),
        "knife.none_left": (
            "You have no {name} left."
        ),
        # Portal pairs (step-through travel, blocked exit)
        "portal.enter": (
            "You step into the portal — and out of its twin, "
            "across the floor."
        ),
        "portal.blocked": (
            "The portal's twin is blocked — something stands "
            "where you would step out."
        ),
        # Secret rooms (draft hint, reveal, door, chest)
        "secret.hint": (
            "A cold draft slips from a crack in a nearby wall..."
        ),
        "secret.inspect_reveal": (
            "Up close, this wall is cracked and hollow "
            "— a secret door! Walk into it to open it."
        ),
        "secret.open_known": (
            "The cracked wall grinds aside — a secret room!"
        ),
        "secret.open_new": (
            "The wall gives way — a secret room hides behind it!"
        ),
        "secret.mimic": (
            "The chest sprouts teeth — it's a mimic! "
            "Kill it for the loot it guards."
        ),
        "secret.cache": (
            "A treasure cache! Inside: {loot}. "
            "Step in to claim it."
        ),
        "secret.cache_empty": "dust",
        "chest.mimic": (
            "The chest sprouts teeth — it's a mimic! "
            "Kill it to claim the loot it was guarding."
        ),
        "chest.mimic_down": (
            "The mimic collapses — the chest it was guarding "
            "remains! Step onto it to claim its loot."
        ),
        "log_elites": (
            "From level 3, star-marked Elite enemies are tougher "
            "and always drop a health potion."
        ),
        "log_display": (
            "Palette: {palette}. Press {palette_key} to switch "
            "palettes (colorblind-friendly included); {large_key} "
            "toggles large text; sound is {sound} ({mute_key} "
            "toggles); fullscreen is {fullscreen} (F11 toggles); "
            "torch lighting {lighting} ({lighting_key}); motion "
            "{motion} ({motion_key}); effects intensity {effects} "
            "({effects_key}); brightness {brightness} "
            "({brightness_key})."
        ),
        "log_overlays": (
            "Press {inventory} to inspect your inventory and {help} "
            "for help; both are free. Frost wraiths freeze with "
            "telegraphed shots — break their line of sight!"
        ),
        "log_inspect": (
            "{inspect} inspects visible enemies (press again to "
            "cycle); {records} shows best and recent runs. "
            "Both are free."
        ),
        "log_doors": (
            "From level 2, a locked door guards loot: find the "
            "brass key on the floor and walk into the door to "
            "unlock it. Frost bombs freeze enemies, but any "
            "damage shatters the ice."
        ),
        "log_shrine": (
            "From level 2, some floors hold a Healing Shrine "
            "(&): step onto it while hurt to restore {percent}% "
            "of max HP once. At full HP it stays ready."
        ),
        "log_ward": (
            "Some floors also hold a Ward Shrine (§): step onto "
            "it to clear poison/stun/frozen and steady yourself "
            "against stun/freeze once. Venom vipers poison "
            "with their bite — cure it or ward it off!"
        ),
        # Death / summary
        "death_title": "You have fallen",
        "death_hint": (
            "Press {restart} to try again. {records} shows past runs."
        ),
        "death_log": (
            "You have fallen on level {level}. "
            "Press {restart} to try again."
        ),
        "run_summary": (
            "Run summary: {difficulty}, depth {level}, {turns} turns, "
            "{kills} {enemy_word} defeated, seed {seed}."
        ),
        # End-of-run summary screen (labels are bare nouns; the
        # screen renders them as "Label: value" rows).
        "summary_title": "Run summary",
        "summary_outcome_victory": "Victory — depth {depth} cleared",
        "summary_outcome_fallen": "Fallen at depth {depth}",
        "summary_outcome_arena": "Arena — fallen on wave {wave}",
        "summary_outcome_arena_endless": (
            "Endless Arena — fallen on wave {wave}"
        ),
        "summary_depth": "Depth reached",
        "summary_wave": "Wave reached",
        "summary_turns": "Turns",
        "summary_time": "Time",
        "summary_kills": "Enemies defeated",
        "summary_damage_dealt": "Damage dealt",
        "summary_damage_taken": "Damage taken",
        "summary_gold": "Gold earned",
        "summary_items": "Items used",
        "summary_bosses": "Bosses defeated",
        "summary_relics": "Relics collected",
        "summary_fonts": "Aether Fonts channeled",
        "summary_vaults": "Sealed Vaults opened",
        "summary_cursed": "Cursed floors survived",
        "summary_hero_level": "Hero level {level} (Rank {rank})",
        "summary_score": "Score",
        "summary_seed": "Seed",
        "summary_daily": "Daily run: {date} (seed {seed})",
        "summary_weekly": "Weekly run: week {week} (seed {seed})",
        "summary_ironman": "Ironman run",
        "summary_loop": "Loop reached",
        "victory_first_cleared": (
            "Victory! The depth {depth} boss has fallen and the "
            "stairs are yours — the {mode} is won ({score} pts). "
            "Enter descends into loop 1; R finishes the run."
        ),
        "victory_loop_cleared": (
            "Loop {loop} cleared! The depth {depth} boss has "
            "fallen and the stairs are yours — victory banked "
            "({score} pts). Enter descends into loop {next_loop}; "
            "R claims the victory."
        ),
        "loop_descend": (
            "Victory banked. You descend into loop {loop} — "
            "clear depth {depth} to win again "
            "(score {score} pts and climbing)."
        ),
        "menu_ironman": (
            "Ironman: {state} (B toggles) — loading a save "
            "consumes it; score x{mult}."
        ),
        "log_ironman": (
            "Ironman run: death is final — loading a save "
            "consumes it, and this run's score counts double."
        ),
        "records_ironman": "Ironman best",
        "records_hall_title": (
            "Hall of Fame — victorious heroes (newest first):"
        ),
        "records_hall_empty": "No victories yet — the hall awaits.",
        "summary_footer": (
            "Esc closes; {restart} restarts, {records} shows past runs."
        ),
        "summary_imbues": "Forge Shrine imbues",
        "summary_secrets": "Secret rooms found",
        "summary_gambles": "Gambler's chests played",
        "summary_wishes": "Wishes made",
        # Forge Shrine (imbue choice overlay and log)
        "forge_shrine_title": "Forge Shrine — imbue your weapon",
        "forge_shrine_arrive": (
            "A Forge Shrine (†)! Its fire can imbue your weapon "
            "with an enchantment — for gold."
        ),
        "forge_shrine_offer": (
            "The forge offers {enchant} ({description}) "
            "for {cost} gold. You have {gold}."
        ),
        "forge_shrine_current_none": (
            "Your {weapon} carries no enchantment."
        ),
        "forge_shrine_current": (
            "Your {weapon} carries {enchant} ({description})."
        ),
        "forge_shrine_imbue": (
            "1. Pay {cost} gold and imbue {weapon} with {enchant}."
        ),
        "forge_shrine_replace": (
            "1. Pay {cost} gold and replace {current} "
            "with {offered}."
        ),
        "forge_shrine_no_weapon": (
            "You carry no melee weapon for the forge to imbue."
        ),
        "forge_shrine_void": (
            "The forge offers nothing new for your {weapon} — "
            "it already carries all the fire can give it here."
        ),
        "forge_shrine_decline": (
            "Esc declines — nothing is spent and the shrine "
            "stays ready."
        ),
        "forge_shrine_done": (
            "The forge imbues your {weapon} with {enchant} "
            "for {cost} gold. The shrine's fire dies."
        ),
        "forge_shrine_poor": (
            "The forge wants {cost} gold; you have {gold}. "
            "Nothing is spent."
        ),
        "forge_shrine_left": (
            "You step back from the Forge Shrine. It stays ready."
        ),
        # Gambler's Chest (wager choice overlay and log)
        "gamblers_chest_title": "Gambler's Chest — one roll of the bones",
        "gamblers_chest_arrive": (
            "A Gambler's Chest (¢) rattles with coins. "
            "It offers a wager."
        ),
        "gamblers_chest_offer": (
            "Stake {stake} gold on one roll: the chest may pay "
            "triple, half again, or your stake back — or keep it, "
            "and worse. You have {gold}."
        ),
        "gamblers_chest_play": (
            "1. Stake {stake} gold and roll."
        ),
        "gamblers_chest_decline": (
            "Esc walks away — nothing is spent and the chest "
            "stays ready."
        ),
        "gamblers_chest_poor": (
            "The chest wants a {stake} gold stake; you have "
            "{gold}. Nothing is spent."
        ),
        "gamblers_chest_jackpot": (
            "Jackpot! The chest bursts open with {payout} gold "
            "— triple your {stake} stake! The chest locks, spent."
        ),
        "gamblers_chest_win": (
            "The chest clicks and pays out {payout} gold. Your "
            "{stake} stake was well placed. The chest locks, spent."
        ),
        "gamblers_chest_push": (
            "The chest shrugs and returns your {stake} gold. "
            "No harm, no gain. The chest locks, spent."
        ),
        "gamblers_chest_loss": (
            "The chest swallows your {stake} gold and locks "
            "with a smug click, spent."
        ),
        "gamblers_chest_cursed": (
            "The chest swallows your {stake} gold — and curses "
            "you! Your guard sags while the curse lasts. "
            "The chest locks, spent."
        ),
        "gamblers_chest_left": (
            "You walk away from the Gambler's Chest. It stays ready."
        ),
        # Wishing Well (wish choice overlay and log)
        "wishing_well_title": "Wishing Well — one sure blessing",
        "wishing_well_arrive": (
            "A Wishing Well (°) glimmers with still water. "
            "It offers a blessing."
        ),
        "wishing_well_offer": (
            "Toss {cost} gold into the well: a blessing is "
            "certain — healing, vigor, thorns, arrows, or a "
            "charted floor — but its kind is the well's secret. "
            "You have {gold}."
        ),
        "wishing_well_wish": (
            "1. Toss {cost} gold and wish."
        ),
        "wishing_well_decline": (
            "Esc walks away — nothing is spent and the well "
            "stays ready."
        ),
        "wishing_well_poor": (
            "The well wants a {cost} gold coin; you have "
            "{gold}. Nothing is spent."
        ),
        "wishing_well_left": (
            "You walk away from the Wishing Well. It stays ready."
        ),
        "wishing_well_blessing_healing": (
            "Your coin sinks. Warmth climbs your arm: the well "
            "restores {healed} health. The well runs dry."
        ),
        "wishing_well_blessing_regeneration": (
            "Your coin sinks. A green shimmer settles on your "
            "skin: the well grants regeneration. The well runs dry."
        ),
        "wishing_well_blessing_adrenaline": (
            "Your coin sinks. Your heart hammers and the world "
            "slows: the well grants adrenaline. The well runs dry."
        ),
        "wishing_well_blessing_thorns": (
            "Your coin sinks. Briars curl around your gear: "
            "the well grants thorns. The well runs dry."
        ),
        "wishing_well_blessing_arrows": (
            "Your coin sinks. A bundle of {arrows} arrows rises "
            "on the water, dry as bone. The well runs dry."
        ),
        "wishing_well_blessing_charting": (
            "Your coin sinks. The water flattens into a map of "
            "this floor, every hall drawn clear. The well runs dry."
        ),
        # The Tinker (enchantment strip/reroll choice overlay and log)
        "tinker_title": "The Tinker — rework your weapon's enchantment",
        "tinker_arrive": (
            "A Tinker (¶) tends his bench! He can strip or reroll "
            "your weapon's enchantment — for gold."
        ),
        "tinker_current": (
            "Your {weapon} carries {enchant} ({description})."
        ),
        "tinker_remove": (
            "1. Pay {cost} gold to strip {enchant} from {weapon}."
        ),
        "tinker_reroll": (
            "2. Pay {cost} gold to reroll {enchant} into a "
            "different enchantment."
        ),
        "tinker_reroll_void": (
            "The Tinker knows no other enchantment for your "
            "{weapon} at this depth — a reroll could only hand "
            "back the same fire."
        ),
        "tinker_no_weapon": (
            "You carry no melee weapon for the Tinker to work on."
        ),
        "tinker_no_enchant": (
            "Your {weapon} carries no enchantment — the Tinker "
            "has nothing to strip or reroll."
        ),
        "tinker_decline": (
            "Esc declines — nothing is spent and the Tinker "
            "stays ready."
        ),
        "tinker_spent": (
            "The Tinker's bench is packed away; he has done his "
            "work on this floor."
        ),
        "tinker_removed": (
            "The Tinker strips {enchant} from your {weapon} "
            "for {cost} gold. His bench goes quiet."
        ),
        "tinker_rerolled": (
            "The Tinker reworks your {weapon}: {old} gives way "
            "to {new} ({description}) for {cost} gold. His bench "
            "goes quiet."
        ),
        "tinker_poor": (
            "The Tinker wants {cost} gold; you have {gold}. "
            "Nothing is spent."
        ),
        "tinker_left": (
            "You step back from the Tinker's bench. He stays ready."
        ),
        # The Cartographer (floor-charting choice overlay and log)
        "cartographer_title": "The Cartographer — chart this floor",
        "cartographer_arrive": (
            "A Cartographer (¤) bends over his drafting table! "
            "He can chart this whole floor — for gold."
        ),
        "cartographer_offer": (
            "1. Pay {cost} gold to chart this floor: walls and "
            "halls on your map, no markers, and no foe the "
            "wiser. You have {gold}."
        ),
        "cartographer_charted": (
            "This floor is already fully charted — the "
            "Cartographer has nothing left to draw. Nothing "
            "is spent."
        ),
        "cartographer_decline": (
            "Esc declines — nothing is spent and the "
            "Cartographer stays ready."
        ),
        "cartographer_spent": (
            "The Cartographer's chart is rolled away; he has "
            "done his work on this floor."
        ),
        "cartographer_done": (
            "The Cartographer charts the floor for {cost} gold "
            "— walls and halls only, and no foe is the wiser. "
            "His table goes quiet."
        ),
        "cartographer_poor": (
            "The Cartographer wants {cost} gold; you have "
            "{gold}. Nothing is spent."
        ),
        "cartographer_left": (
            "You step back from the Cartographer's table. "
            "He stays ready."
        ),
        # The Alchemist (transmutation choice overlay and log)
        "alchemist_title": "The Alchemist — transmute two potions",
        "alchemist_arrive": (
            "An Alchemist (Æ) tends his bubbling bench! He can "
            "transmute two of your drinkables into a finer "
            "brew — for a fee."
        ),
        "alchemist_offer": (
            "Offer two drinkables — any two potions or draughts, "
            "matched or not — plus {cost} gold, and he will brew "
            "one fine draught in return. You have {gold}."
        ),
        "alchemist_first": (
            "First offering: {item}. Choose the second "
            "drinkable — the {cost} gold fee and the brew "
            "settle when you do."
        ),
        "alchemist_few": (
            "You carry fewer than two drinkables — the "
            "Alchemist needs two potions or draughts to work "
            "with. Nothing is spent."
        ),
        "alchemist_decline": (
            "Esc declines — nothing is spent and the "
            "Alchemist stays ready."
        ),
        "alchemist_spent": (
            "The Alchemist's flasks are stoppered and still; "
            "he has brewed his one transmutation on this floor."
        ),
        "alchemist_done": (
            "The Alchemist takes your {first} and {second} "
            "and {cost} gold, and the bench bubbles — he "
            "hands you a {result}! His bench goes quiet."
        ),
        "alchemist_poor": (
            "The Alchemist wants {cost} gold for the work; "
            "you have {gold}. Nothing is spent."
        ),
        "alchemist_left": (
            "You step back from the Alchemist's bench. "
            "He stays ready."
        ),
        # The Beastmaster (companion training/recruitment overlay and log)
        "beastmaster_title": (
            "The Beastmaster — train or recruit a companion"
        ),
        "beastmaster_arrive": (
            "A Beastmaster (Þ) tends her camp! She can train "
            "your companion — or recruit one if you travel "
            "alone — for gold."
        ),
        "beastmaster_offer_empower": (
            "For {cost} gold she will train your {companion} "
            "for the rest of the run. You have {gold}."
        ),
        "beastmaster_train_option": "Train the {companion}.",
        "beastmaster_boost_sprite": (
            "Training: its zap will strike for 2 damage "
            "instead of 1."
        ),
        "beastmaster_boost_pup": (
            "Training: its fetches will also restore 3 of "
            "your health on delivery."
        ),
        "beastmaster_trained": (
            "Your {companion} already carries the "
            "Beastmaster's training. Nothing more to teach."
        ),
        "beastmaster_offer_recruit": (
            "You travel alone. For {cost} gold she will "
            "recruit a companion to travel with you for the "
            "rest of the run. You have {gold}."
        ),
        "beastmaster_recruit_sprite": "Recruit the Aether Sprite.",
        "beastmaster_recruit_pup": "Recruit the Moss Pup.",
        "beastmaster_decline": (
            "Esc declines — nothing is spent and the "
            "Beastmaster stays ready."
        ),
        "beastmaster_spent": (
            "The Beastmaster's camp is quiet; she has done "
            "her one service on this floor."
        ),
        "beastmaster_empowered": (
            "The Beastmaster trains your {companion} for "
            "{cost} gold — the training holds for the rest "
            "of the run. Her camp goes quiet."
        ),
        "beastmaster_recruited": (
            "The Beastmaster whistles — {companion} joins "
            "you, recruited for {cost} gold! Her camp goes "
            "quiet."
        ),
        "beastmaster_poor": (
            "The Beastmaster wants {cost} gold for the work; "
            "you have {gold}. Nothing is spent."
        ),
        "beastmaster_left": (
            "You step back from the Beastmaster's camp. "
            "She stays ready."
        ),
        # The Jeweler (amulet re-cut/appraisal overlay and log)
        "jeweler_title": (
            "The Jeweler — re-cut or sell your amulet"
        ),
        "jeweler_arrive": (
            "A Jeweler (◊) tends his bench! He can re-cut "
            "your amulet into a different one — or buy it "
            "outright — for gold."
        ),
        "jeweler_current": (
            "Your {amulet} carries {summary}."
        ),
        "jeweler_offer_recut": (
            "For {cost} gold he will re-cut it into a "
            "different amulet — never the one it is. "
            "You have {gold}."
        ),
        "jeweler_recut_option": "Re-cut the {amulet}.",
        "jeweler_offer_sell": (
            "Or he will buy the {amulet} outright for "
            "{value} gold, leaving the slot empty."
        ),
        "jeweler_sell_option": "Sell the {amulet}.",
        "jeweler_no_amulet": (
            "You wear no amulet — the Jeweler has nothing "
            "to re-cut or appraise."
        ),
        "jeweler_decline": (
            "Esc declines — nothing is spent and the "
            "Jeweler stays ready."
        ),
        "jeweler_spent": (
            "The Jeweler's bench is still; he has done "
            "his one service on this floor."
        ),
        "jeweler_recut_done": (
            "The Jeweler re-cuts your {old} for {cost} "
            "gold — it is now {new} ({summary}). His "
            "bench goes still."
        ),
        "jeweler_sold": (
            "The Jeweler buys your {amulet} for {value} "
            "gold. The slot hangs empty. His bench goes "
            "still."
        ),
        "jeweler_poor": (
            "The Jeweler wants {cost} gold for the work; "
            "you have {gold}. Nothing is spent."
        ),
        "jeweler_left": (
            "You step back from the Jeweler's bench. "
            "He stays ready."
        ),
        # Merchant buy-back (sell mode)
        "shop_switch_to_sell": (
            "Press {key} to sell your supplies instead."
        ),
        "shop_switch_to_buy": "Press {key} to go back to buying.",
        "shop_sell_title": (
            "Merchant — sell supplies (you have {gold} gold)"
        ),
        "shop_sell_hint": (
            "Selling is free; press a number key to sell one."
        ),
        "shop_sell_empty": (
            "You carry nothing the merchant will buy back."
        ),
        "shop_sell_entry": (
            "{index}. {name} — sells for {price} gold "
            "(you carry {count})"
        ),
        "shop_sold": (
            "You sell a {name} for {price} gold. "
            "({gold} gold now.)"
        ),
        "shop_sell_too_far": (
            "You are too far from the merchant to sell."
        ),
        "target_line": (
            "TARGET: {name} — {tiles} tiles, HP {hp}/{max_hp}   "
            "{target} cycle   {shoot} shoot   {stun} stun   "
            "{frost} frost   {cancel} cancel"
        ),
        "boss_line": (
            "BOSS: {name} — HP {hp}/{max_hp}. "
            "Stairs sealed until the boss falls."
        ),
        "target_hint": (
            "{target}: choose a target   {shoot}: quick shot   "
            "{stun}: stun bomb   {frost}: frost bomb"
        ),
        "enemy_singular": "enemy",
        "enemy_plural": "enemies",
        "a11y.animation_fast": "fast",
        "a11y.animation_normal": "normal",
        "a11y.animation_slow": "slow",
        "a11y.animation_speed": "Animation speed: {label}",
        "a11y.high_contrast": "High contrast",
        "a11y.large_text": "Large text",
        "a11y.log_exported": "Log exported for screen readers.",
        "a11y.reduced_motion": "Reduced motion",
        "ability.cooldown": "cooldown {turns}",
        "ability.dash": "Dash",
        "ability.dash_aim": "Dash: pick a direction.",
        "ability.dash_cancelled": "Dash cancelled.",
        "ability.dash_help": "{key} {name} dashes 2 ({cooldown} cd).",
        "ability.not_ready": "{name} is not ready yet.",
        "ability.ready": "ready",
        "ability.whirlwind": "Whirlwind",
        "ability.whirlwind_help": (
            "{key} {name} hits adjacent foes ({cooldown} cd)."
        ),
        "affix.armored": "Armored",
        "affix.barbed": "Barbed",
        "affix.explosive": "Explosive",
        "affix.regenerating": "Regenerating",
        "affix.swift": "Swift",
        "affix.thorns": "Thorned",
        "affix.vampiric": "Vampiric",
        "boss.fallen": "{name} has fallen. The seal breaks.",
        "boss.enrage": (
            "{name} flies into a rage! Its blows grow heavier "
            "(+2 attack) and its hide hardens (+1 defense)."
        ),
        "boss.sealed": "The stairs are sealed.",
        "boss.warning": (
            "Warning: {name} guards the stairs on this level. The stairs "
            "stay sealed until the boss falls."
        ),
        "class.choose": "Choose class",
        "class.paladin": "Paladin",
        "class.paladin.desc": "Shielded guardian; aegis per floor.",
        "class.paladin.trait": "aegis: 5 shield/floor, +1 per 5 depths",
        "class.pyromancer": "Pyromancer",
        "class.pyromancer.desc": "Fragile ember archer; deeper pack.",
        "class.pyromancer.trait": "ember arrows +{bonus} bow damage",
        "class.ranger": "Ranger",
        "class.ranger.desc": "Bow specialist; deadeye aim.",
        "class.ranger.trait": "deadeye: +1 bow damage, +1 bow range",
        "class.shadow": "Shadow",
        "class.shadow.desc": "Frail assassin; blink start, first strike.",
        "class.shadow.trait": "first strike +3 melee once per floor",
        "class.stormcaller": "Stormcaller",
        "class.stormcaller.desc": "Lightning duelist; kills arc.",
        "class.stormcaller.trait": "kills arc half damage within 2 tiles",
        "class.wanderer": "Wanderer",
        "class.wanderer.desc": "Balanced delver; the classic hero.",
        "class.wanderer.trait": "balanced, no trait bonus",
        "class.warden": "Warden",
        "class.warden.desc": "Armored guardian; softer hits, fewer arrows.",
        "class.warden.trait": "+{bonus} HP when descending",
        "count.arrows.one": "{count} arrow",
        "count.arrows.other": "{count} arrows",
        "count.enemies.one": "{count} enemy",
        "count.enemies.other": "{count} enemies",
        "count.floors.one": "{count} floor",
        "count.floors.other": "{count} floors",
        "count.keys.one": "{count} brass key",
        "count.keys.other": "{count} brass keys",
        "count.kills.one": "{count} foe defeated",
        "count.kills.other": "{count} foes defeated",
        "count.lessons.one": "{count} lesson",
        "count.lessons.other": "{count} lessons",
        "count.potions.one": "{count} potion",
        "count.potions.other": "{count} potions",
        "count.turns.one": "{count} turn",
        "count.turns.other": "{count} turns",
        "end.defeat": "You died",
        "end.depth_reached": "Depth reached: {depth}",
        "end.new_best": "New best run!",
        "end.press_restart": "Press R to run again.",
        "end.victory": "Victory",
        "event.blood_moon.announcement": (
            "A blood moon rises — your foes move faster, "
            "and their pockets are richer."
        ),
        "event.blood_moon.name": "Blood Moon",
        "event.darkness.announcement": (
            "Darkness pools here — your sight reaches less far."
        ),
        "event.darkness.name": "Darkness",
        "event.haunted.announcement": (
            "A haunted hush — star-marked elites stalk this floor."
        ),
        "event.haunted.name": "Haunted",
        "event.quiet.announcement": (
            "An unnatural quiet — fewer foes stir on this floor."
        ),
        "event.quiet.name": "Quiet",
        "event.rich_veins.announcement": (
            "Rich veins glint in the walls — extra loot lies on this floor."
        ),
        "event.rich_veins.name": "Rich Veins",
        "tutorial.attack": "Walk into the training dummy to bump-attack it.",
        "tutorial.bow": (
            "Press {shoot} to shoot the far dummy ({target} targets first)."
        ),
        "tutorial.complete": "Tutorial complete — good luck down there.",
        "tutorial.descend": (
            "Stand on the stairs (>) and press {descend} to descend."
        ),
        "tutorial.lesson": "Lesson {step}/{total}: {prompt}",
        "tutorial.move": "Move with {keys} — one tile per turn.",
        "tutorial.potion": (
            "You are hurt — press {heal} to drink a health potion."
        ),
        "tutorial.skipped": "Tutorial skipped.",
        "tutorial.welcome": (
            "Welcome to Aetherfall — a safe training room. Five short "
            "lessons, then the real dungeon. Esc skips. {seed}."
        ),
    },
    "pt": {
        "on": "ligado",
        "off": "desligado",
        "on_f": "ligada",
        "off_f": "desligada",
        "or_word": "ou",
        "aegis_shield": "Égide: um escudo sagrado ({amount}) protege você.",
        "motion_reduced": "reduzido",
        "motion_full": "total",
        "palette_default": "Padrão",
        "palette_colorblind": "Amigável a daltônicos",
        "brightness_dim": "fraco",
        "brightness_normal": "normal",
        "brightness_bright": "forte",
        "brightness_vivid": "vivo",
        "seed": "Semente: {seed}",
        "daily_seed": "Semente diária: {seed}",
        "weekly_seed": "Semente semanal: {seed}",
        "weekly_mod_blood_moon_label": "Lua Sangrenta",
        "weekly_mod_blood_moon_desc": (
            "lua de sangue em cada andar"
        ),
        "weekly_mod_cursed_depths_label": "Profundezas Amaldiçoadas",
        "weekly_mod_cursed_depths_desc": (
            "cada andar amaldiçoado"
        ),
        "weekly_mod_eternal_night_label": "Noite Eterna",
        "weekly_mod_eternal_night_desc": (
            "escuridão em cada andar — vista menor"
        ),
        "weekly_mod_golden_fever_label": "Febre do Ouro",
        "weekly_mod_golden_fever_desc": (
            "inimigos derrubam o dobro de ouro"
        ),
        "weekly_mod_bitter_cup_label": "Taça Amarga",
        "weekly_mod_bitter_cup_desc": "as poções curam metade",
        "weekly_mod_swarm_label": "Enxame",
        "weekly_mod_swarm_desc": "um inimigo extra por sala",
        "weekly_mod_glass_cannon_label": "Canhão de Vidro",
        "weekly_mod_glass_cannon_desc": (
            "dano do herói +2, defesa do herói -1"
        ),
        "weekly_mod_hoarders_dream_label": "Sonho do Acumulador",
        "weekly_mod_hoarders_dream_desc": "o saque dos baús é dobrado",
        "weekly_mod_swift_descent_label": "Descida Veloz",
        "weekly_mod_swift_descent_desc": (
            "inimigos ganham +1 de velocidade"
        ),
        "weekly_mod_second_wind_label": "Segundo Fôlego",
        "weekly_mod_second_wind_desc": "descer restaura todo o HP",
        "menu_weekly_challenge": (
            "Desafio semanal (W): {modifier} — {description}. "
            "Melhor desta semana: {best}."
        ),
        "pref_save_failed": " (Não foi possível salvar a preferência.)",
        "quest.bounty.announce": (
            "Recompensa: abata {target} — recompensa: {reward}."
        ),
        "palette_msg": "Paleta: {label}.",
        "large_text_on": "Texto grande: ligado.",
        "large_text_off": "Texto grande: desligado.",
        "sound_on": "Som: ligado.",
        "sound_off": "Som: desligado (mudo).",
        "fullscreen_on": "Tela cheia: ligada (F11 alterna).",
        "fullscreen_off": "Tela cheia: desligada, janela (F11 alterna).",
        "lighting_on": "Luz das tochas: ligada (F2 alterna).",
        "lighting_off": "Luz das tochas: desligada (F2 alterna).",
        "motion_on": "Movimento reduzido: ligado (F3 alterna).",
        "motion_off": "Movimento reduzido: desligado, animação total (F3).",
        "effects_msg": "Intensidade dos efeitos: {label} (F4: 100/50/0).",
        "effects_motion_note": " O movimento reduzido força 0 por ora.",
        "brightness_msg": "Brilho: {label} (F6 alterna).",
        "game_saved": "Jogo salvo.",
        "game_loaded": "Jogo carregado.",
        "could_not_save": "Não foi possível salvar: {error}",
        "could_not_load": "Não foi possível carregar: {error}",
        "screenshot_saved": "Captura de tela salva: {name}",
        "screenshot_failed": "Não foi possível salvar a captura de tela: {error}",
        # Companion choice (Settings, then the companion key)
        "companion_choice_title": (
            "Companheiro — quem viaja com você? (escolha livre)"
        ),
        "companion_choice_sprite": (
            "Espírito do Éter — flutua ao seu lado, atinge um "
            "inimigo visível com 1 de dano a cada poucos turnos e "
            "aponta poções."
        ),
        "companion_choice_pup": (
            "Filhote de Musgo — um filhote coberto de musgo que o "
            "segue de perto; depois de uma luta em cada piso, ele "
            "busca uma poção de saúde ou flechas quando você está "
            "ficando sem."
        ),
        "companion_choice_none": "Viajar sozinho — sem companheiro.",
        "companion_choice_current": " (atual)",
        "companion_choice_keep": "Esc: manter seu companheiro atual.",
        "companion_chose_sprite": (
            "O Espírito do Éter se junta a você — ele atinge "
            "inimigos visíveis e aponta poções."
        ),
        "companion_chose_pup": (
            "O Filhote de Musgo se junta a você — ele busca "
            "suprimentos depois de uma luta quando você está "
            "ficando sem."
        ),
        "companion_chose_none": (
            "Você viaja sozinho — sem companheiro nesta jornada."
        ),
        "pup_fetch_potion": (
            "O Filhote de Musgo sai correndo e volta com uma Poção "
            "de Saúde."
        ),
        "pup_fetch_arrows": (
            "O Filhote de Musgo sai correndo e volta com {count} "
            "flechas."
        ),
        "pup_fetch_heal": (
            "Treinado pela Mestra de Feras, o retorno do Filhote "
            "de Musgo também restaura {amount} da sua saúde."
        ),
        "menu_choose": "Escolha a dificuldade",
        "menu_step_hero": "PASSO 1 — ESCOLHA SEU HERÓI",
        "menu_step_difficulty": "PASSO 2 — ESCOLHA A DIFICULDADE",
        "menu_how_to_play": (
            "COMO JOGAR — Ache a escada, desça o mais fundo que puder."
        ),
        "menu_step_start": "PASSO 3 — PRESSIONE ENTER PARA COMEÇAR",
        "menu_more_options": "MAIS OPÇÕES — S semente, D semente diária",
        "hud_foes": "Inim.: {count}",
        "hud_heal_count": "Cura: {count}",
        "menu_recommended": " (recomendado)",
        "menu_palette": "Paleta: {label} (C alterna; --palette também)",
        "menu_large_text": "Texto grande: {state} (T alterna)",
        "menu_sound": "Som: {state} (M alterna; --mute também)",
        "menu_fullscreen": "Tela cheia: {state} (F11 alterna)",
        "menu_light_motion": (
            "Luz das tochas: {lighting} (F2)  Movimento: {motion} (F3)"
        ),
        "menu_effects_brightness": (
            "Efeitos: {effects} (F4: 100/50/0)  Brilho: {brightness} (F6)"
        ),
        "menu_overlays": (
            "I inventário. L inspecionar. P partidas. F1 ajuda. "
            "(Grátis; Esc fecha.)"
        ),
        "menu_enter_seed": (
            "Digite a semente: {entry}_ (Enter confirma, Esc cancela)"
        ),
        "menu_footer": (
            "Aperte 1, 2 ou 3. Enter/Esc começa no Normal. "
            "S semente. D diária."
        ),
        "menu_language": "Idioma: {label} (--lang en|pt também)",
        "seed_only_at_start": "Só dá para digitar a semente no início.",
        "seed_set": "Semente definida: {seed}.",
        "daily_only_menu": "A partida diária começa pelo menu inicial.",
        "weekly_only_menu": "A partida semanal começa pelo menu inicial.",
        "hud_level": "Nv. {level}",
        "hud_seed": "Sem. {seed}",
        "hud_daily_seed": "Diária {seed}",
        "hud_weekly_seed": "Semanal {seed}",
        "hud_enemies": "Inim.: {count}",
        "hud_fullscreen": "Tela cheia: {state} (F11)",
        "hud_sound": "Som: {state} ({key})",
        "hud_heal": "Cura: {count}",
        "hud_regen": "Regen: {count}",
        "hud_stun": "Atordoar: {count}",
        "hud_frost": "Gelo: {count}",
        "hud_blink": "Telep.: {count}",
        "hud_smoke": "Fumaça: {count}",
        "hud_arrows": "Flechas: {count}",
        "hud_keys": "Chaves: {count}",
        "hud_healing_potions": "Cura: {count}",
        "hud_regen_potions": "Regen: {count}",
        "hud_stun_bombs": "Atord.: {count}",
        "hud_frost_bombs": "Gelo: {count}",
        "hud_blink_scrolls": "Telep.: {count}",
        "hud_smoke_bombs": "Fumaça: {count}",
        "hud_palette": "Paleta: {label} ({key})",
        "hud_large_text": "Texto grande ({key})",
        "hud_inventory": "{key} inventário",
        "hud_inspect": "{key} inspec.",
        "hud_past_runs": "{key} partidas",
        "hud_help": "{key} ajuda",
        "hud_no_effects": "Sem efeitos de status",
        "hud_move": "{keys} move",
        "hud_target": "{key} mira",
        "hud_shoot": "{key} tiro",
        "hud_stun_key": "{key} atord.",
        "hud_frost_key": "{key} gelo",
        "hud_smoke_key": "{key} fumaça",
        "hud_heal_key": "{key} cura",
        "hud_regen_key": "{key} regen",
        "hud_blink_key": "{key} telep.",
        "hud_wait": "{key} esper.",
        "hud_descend": "{key} desce",
        "hud_save": "{key} salva",
        "hud_load": "{key} carreg.",
        "hud_restart": "{key} reinic.",
        "hud_cancel": "{key} canc.",
        "hud_items": "{key} itens",
        "hud_past": "{key} part.",
        "armor_none": "Armadura: nenhuma, def. {defense}",
        "armor": "Armadura: {name} (+{bonus}), def. {defense}",
        "weapon_none": "Arma: nenhuma, atq. {attack}",
        "weapon": "Arma: {name} (+{bonus}), atq. {attack}",
        "controls_line": (
            "{move} {target} mira {shoot} tiro {stun} atord. "
            "{frost} gelo {smoke} fuma {cancel} canc. {heal} cura "
            "{regen} regen {blink} telep. {wait} {descend} desce "
            "{save}/{load} salva/carreg. {restart} reinic."
        ),
        "overlay_footer": "{keys} fecha; outras teclas esperam fechar.",
        "inventory_title": "Inventário — olhar é grátis (sem gastar turno)",
        "inventory_empty": "Você não carrega nada.",
        "inventory_equipped": "Equipado: {armor}; {weapon} (só corpo a corpo).",
        "statuses_none": "Status ativos: nenhum.",
        "statuses_prefix": "Status ativos: ",
        "help_title": "Ajuda — controles e regras (grátis)",
        "help_move": "Mova {keys}: encoste no inimigo p/ atacar. Esperar: {wait}.",
        "help_target": (
            "Mirar {target}; atirar {shoot}; bomba atord. {stun}; "
            "gelo {frost}; fumaça {smoke}."
        ),
        "help_items": (
            "Curar {heal}; regeneração {regen}; teleporte {blink}; "
            "descer {descend}."
        ),
        "help_display": (
            "Inventário {inventory}; ajuda {help}; paleta {palette}; "
            "texto grande {large_text}. Som {mute}; luz {lighting}; "
            "movimento {motion}; fx {effects} ({effects_label}); "
            "brilho {brightness}."
        ),
        "help_system": (
            "Inspecionar {inspect} (alterna visíveis); partidas "
            "{records}. Cancelar {cancel}; salvar {save}; carregar "
            "{load}; reiniciar {restart}."
        ),
        "help_menu_keys_1": (
            "Teclas do menu são fixas: 1/2/3 dificuldade, S semente, "
            "D diária, C paleta, T texto, M som,"
        ),
        "help_menu_keys_2": (
            "I inventário, L inspec., P partidas, F1 ajuda, "
            "F2 luz, F3 movimento, F4 efeitos, F6 brilho, "
            "F11 tela cheia."
        ),
        "help_goal": (
            "Objetivo: ache a escada (>) e desça fundo. "
            "Bioma: {biome} (muda a cada 2 níveis)."
        ),
        "help_warden": (
            "A cada 5 níveis, o selo do Aether Warden fecha a "
            "escada até ele cair."
        ),
        "help_doors": (
            "Portas trancadas guardam loot opcional: uma chave de "
            "latão abre uma, mas a escada nunca exige."
        ),
        "help_traps": (
            "Armadilhas se escondem até você ficar ao lado; "
            "reveladas ainda disparam — contorne, ou desarme uma "
            "ao seu lado: um turno, 60% + 3% por nível, +5 XP, e "
            "um deslize a dispara."
        ),
        "help_shrine": (
            "Santuários ({glyph}) curam {percent}% do HP máx. uma "
            "vez: pise machucado."
        ),
        "help_shrine_ready": (
            "Com HP cheio, continua pronto; usado vira chão comum."
        ),
        "help_ward": (
            "Santuários de proteção ({glyph}) limpam veneno/"
            "atordoamento/congelamento e firmam você por {turns} turnos."
        ),
        "help_ward_ready": (
            "Sem nada para limpar e já firme, ele continua pronto."
        ),
        "help_forge_shrine": (
            "Santuários da forja ({glyph}) imbuem sua arma com o "
            "encantamento que nomeiam, por ouro, uma vez."
        ),
        "help_forge_shrine_ready": (
            "Substituir um encantamento sempre pergunta antes; "
            "recusar não custa nada."
        ),
        "help_tinker": (
            "O Funileiro ({glyph}) remove o encantamento da sua "
            "arma ou o troca por um diferente, por ouro, uma vez."
        ),
        "help_tinker_ready": (
            "Uma troca nunca devolve o encantamento substituído; "
            "recusar não custa nada."
        ),
        "help_cartographer": (
            "O Cartógrafo ({glyph}) mapeia o layout de todo o "
            "andar por ouro, uma vez — só a geometria, como o "
            "pergaminho de mapeamento."
        ),
        "help_cartographer_ready": (
            "Um andar mapeado mostra paredes e corredores no "
            "mapa, mas nenhum marcador; recusar não custa nada."
        ),
        "help_alchemist": (
            "O Alquimista ({glyph}) transmuta quaisquer dois "
            "bebíveis que você carrega em uma mistura fina, "
            "por uma pequena taxa — uma vez."
        ),
        "help_alchemist_ready": (
            "A mistura é fixa para o andar, então não há o que "
            "pescar; recusar não custa nada."
        ),
        "help_beastmaster": (
            "A Mestra de Feras ({glyph}) treina seu companheiro "
            "de viagem por ouro — ou recruta um se você viaja "
            "sozinho — uma vez."
        ),
        "help_beastmaster_ready": (
            "O treinamento dura a jornada inteira; recusar não "
            "custa nada."
        ),
        "help_jeweler": (
            "O Joalheiro ({glyph}) relapida seu amuleto usado "
            "em outro diferente — ou o compra de uma vez — "
            "uma vez."
        ),
        "help_jeweler_ready": (
            "A pedra que ele cortará é fixa para o andar; "
            "recusar não custa nada."
        ),
        "help_poison": (
            "Veneno machuca a cada turno; regeneração cura antes. "
            "Poções de cura limpam veneno."
        ),
        "help_stun_1": (
            "Atordoado/congelado perde ações; dano quebra o gelo. "
            "Ao se recuperar, você fica firme"
        ),
        "help_stun_2": (
            "contra o próximo atordoamento ou gelo, sem travar você."
        ),
        "help_ranged": (
            "Inimigos de longe miram um turno antes — quebre a "
            "visão, aproxime, atire ou use fumaça ({smoke})."
        ),
        "help_elites": (
            "Elites com estrela (nível 3+) são mais fortes e "
            "sempre derrubam poção de cura."
        ),
        "help_free": (
            "Ações grátis: mirar/cancelar, paleta, texto grande, "
            "som, luz, movimento, efeitos, F11, telas."
        ),
        "inspect_none_title": "Inspecionar — nenhum inimigo à vista",
        "inspect_none_body": "Só dá para inspecionar quem você vê.",
        "inspect_footer": (
            "{key} alterna inimigos visíveis; Esc fecha; é grátis."
        ),
        "inspect_title": "Inspecionar — {name} ({position} de {total} visíveis)",
        "inspect_tier": "Tier {tier}. ",
        "inspect_stats": (
            "{tier}HP {hp}/{max_hp}. Ataque {attack}. "
            "Defesa {defense}. Velocidade {speed}. A {tiles} casas."
        ),
        "inspect_ranged": (
            "À distância: alcance {range}, ataque {attack}; mira "
            "um turno, depois atira."
        ),
        "inspect_melee": "Só corpo a corpo; sem ataque à distância.",
        "inspect_inflicts": "Golpes causam {name} ({detail}).",
        "inspect_no_status": "Golpes não causam status.",
        "inspect_boss": "Chefe: o selo dele fecha a escada até ele cair.",
        "inspect_elite": "Elite: mais forte que os outros; derruba {drop}.",
        "records_title": "Recordes — melhores e recentes (grátis)",
        "records_empty_1": "Nenhuma partida terminada ainda. Seu histórico",
        "records_empty_2": "começa na primeira queda; boa sorte lá embaixo.",
        "records_recent": "Recentes (novas primeiro, {shown} de {kept}):",
        "records_daily_today_best": "Diária de hoje {date} ({modifier}): {result}",
        "records_weekly_week_best": (
            "Semanal desta semana {week} ({modifier}): {result}"
        ),
        "records_weekly_week_none": (
            "Semanal desta semana {week} ({modifier}): ainda não tentada"
        ),
        "records_daily_today_none": (
            "Diária de hoje {date} ({modifier}): ainda não tentada"
        ),
        "log_opening": (
            "Você desce em Aetherfall — {biome}. {tagline} "
            "Dificuldade: {difficulty}. {seed}."
        ),
        "log_daily": (
            "Partida diária: a data de hoje é a semente (AAAAMMDD), "
            "então todos pegam esta masmorra hoje."
        ),
        "log_weekly": (
            "Partida semanal: a semana ISO desta semana é a semente "
            "(AAAASS), então todos pegam esta masmorra a semana toda."
        ),
        "log_controls": (
            "Mova com {move}. {shoot} atira; {target} mira; "
            "{stun} atordoa; {heal} cura; {regen} regenera; "
            "{blink} lê pergaminho de teleporte; {frost} joga gelo."
        ),
        "log_equip": (
            "Passe sobre armaduras e armas para equipar as melhores. "
            "Cultistas atordoam!"
        ),
        "log_archers": (
            "Arqueiros miram um turno antes de atirar — quebre a "
            "linha de visão ou use fumaça ({smoke}, do nível 2)!"
        ),
        "log_traps": (
            "Cuidado com armadilhas escondidas: fique ao lado para "
            "ver, depois contorne — pisar dispara."
        ),
        "trap.alarm.none": (
            "Você pisa em uma {name}! Um sino ecoa — "
            "mas nada por perto ouve."
        ),
        "trap.alarm.one": (
            "Você pisa em uma {name}! Um sino ecoa — 1 inimigo é "
            "alertado da sua posição por {duration} turnos!"
        ),
        "trap.alarm.many": (
            "Você pisa em uma {name}! Um sino ecoa — {count} "
            "inimigos são alertados da sua posição por "
            "{duration} turnos!"
        ),
        "trap.disarm.none": (
            "Nenhuma armadilha avistada ao seu lado para desarmar. "
            "Fique ao lado de uma armadilha para avistá-la primeiro."
        ),
        "trap.disarm.success": (
            "Você desarma uma {name} com cuidado. +{xp} XP."
        ),
        "trap.disarm.fail": (
            "Sua mão escorrega desarmando uma {name} — ela dispara!"
        ),
        # Facas de arremesso (mira, recusa, alvo perdido, pilha vazia)
        "knife.aim": (
            "Mirando uma faca em {name} ({distance} casas, "
            "HP {hp}/{max_hp}).{forecast} {target_key} alterna o "
            "alvo, {shoot_key} lança, {cancel_key} cancela."
        ),
        "knife.no_target": (
            "Nenhum inimigo ao alcance da faca com um lançamento "
            "livre. (A faca fica guardada.)"
        ),
        "knife.target_lost": (
            "Seu alvo não é mais um lançamento válido. "
            "Pressione {target_key} para mirar de novo."
        ),
        "knife.none_left": (
            "Você não tem mais {name}."
        ),
        # Pares de portais (travessia, saída bloqueada)
        "portal.enter": (
            "Você entra no portal — e sai do seu gêmeo, "
            "do outro lado do andar."
        ),
        "portal.blocked": (
            "O gêmeo do portal está bloqueado — algo está "
            "onde você sairia."
        ),
        # Salas secretas (pista da corrente de ar, revelação, porta, baú)
        "secret.hint": (
            "Uma corrente de ar frio escapa de uma fenda "
            "numa parede próxima..."
        ),
        "secret.inspect_reveal": (
            "De perto, esta parede é rachada e oca "
            "— uma porta secreta! Avance contra ela para abri-la."
        ),
        "secret.open_known": (
            "A parede rachada range e se abre — uma sala secreta!"
        ),
        "secret.open_new": (
            "A parede cede — uma sala secreta se esconde atrás dela!"
        ),
        "secret.mimic": (
            "O baú cria dentes — é um mímico! "
            "Mate-o pelo saque que ele guarda."
        ),
        "secret.cache": (
            "Um tesouro escondido! Dentro: {loot}. "
            "Entre para recolher."
        ),
        "secret.cache_empty": "poeira",
        "chest.mimic": (
            "O baú cria dentes — é um mímico! "
            "Mate-o para recolher o saque que ele guardava."
        ),
        "chest.mimic_down": (
            "O mímico desaba — o baú que ele guardava "
            "permanece! Entre nele para recolher o saque."
        ),
        "log_elites": (
            "Do nível 3, Elites com estrela são mais fortes e "
            "sempre derrubam poção de cura."
        ),
        "log_display": (
            "Paleta: {palette}. Aperte {palette_key} para trocar "
            "(inclui amigável a daltônicos); {large_key} texto "
            "grande; som {sound} ({mute_key}); tela cheia "
            "{fullscreen} (F11); luz das tochas {lighting} "
            "({lighting_key}); movimento {motion} ({motion_key}); "
            "efeitos {effects} ({effects_key}); brilho "
            "{brightness} ({brightness_key})."
        ),
        "log_overlays": (
            "Aperte {inventory} para o inventário e {help} para "
            "ajuda; ambos grátis. Espectros de gelo congelam com "
            "tiros telegrafados — quebre a visão deles!"
        ),
        "log_inspect": (
            "{inspect} inspeciona inimigos visíveis (aperte de novo "
            "para alternar); {records} mostra recordes e recentes. "
            "Ambos grátis."
        ),
        "log_doors": (
            "Do nível 2, uma porta trancada guarda loot: ache a "
            "chave de latão e encoste na porta para abrir. Bombas "
            "de gelo congelam, mas dano quebra o gelo."
        ),
        "log_shrine": (
            "Do nível 2, alguns andares têm Santuário de Cura "
            "(&): pise machucado para recuperar {percent}% do HP "
            "máx. uma vez. Com HP cheio, continua pronto."
        ),
        "log_ward": (
            "Alguns andares têm Santuário de Proteção (§): pise "
            "para limpar veneno/atordoamento/congelamento e ficar "
            "firme uma vez. Víboras envenenam na mordida!"
        ),
        "death_title": "Você caiu",
        "death_hint": (
            "Aperte {restart} para tentar de novo. "
            "{records} mostra partidas."
        ),
        "death_log": (
            "Você caiu no nível {level}. "
            "Aperte {restart} para tentar de novo."
        ),
        "run_summary": (
            "Resumo: {difficulty}, profundidade {level}, {turns} "
            "turnos, {kills} {enemy_word} derrotados, semente {seed}."
        ),
        "summary_title": "Resumo da partida",
        "summary_outcome_victory": (
            "Vitória — profundidade {depth} conquistada"
        ),
        "summary_outcome_fallen": "Você caiu na profundidade {depth}",
        "summary_outcome_arena": "Arena — você caiu na onda {wave}",
        "summary_outcome_arena_endless": (
            "Arena Sem Fim — você caiu na onda {wave}"
        ),
        "summary_depth": "Profundidade alcançada",
        "summary_wave": "Onda alcançada",
        "summary_turns": "Turnos",
        "summary_time": "Tempo",
        "summary_kills": "Inimigos derrotados",
        "summary_damage_dealt": "Dano causado",
        "summary_damage_taken": "Dano sofrido",
        "summary_gold": "Ouro ganho",
        "summary_items": "Itens usados",
        "summary_bosses": "Chefes derrotados",
        "summary_relics": "Relíquias coletadas",
        "summary_fonts": "Fontes do Éter canalizadas",
        "summary_vaults": "Cofres selados abertos",
        "summary_cursed": "Pisos amaldiçoados sobrevividos",
        "summary_hero_level": "Nível do herói {level} (Posto {rank})",
        "summary_score": "Pontuação",
        "summary_seed": "Semente",
        "summary_daily": "Partida diária: {date} (semente {seed})",
        "summary_weekly": "Partida semanal: semana {week} (semente {seed})",
        "summary_ironman": "Partida Ironman",
        "summary_loop": "Loop alcançado",
        "victory_first_cleared": (
            "Vitória! O chefe da profundidade {depth} caiu e as "
            "escadas são suas — a {mode} está vencida "
            "({score} pts). Enter desce para o loop 1; "
            "R encerra a partida."
        ),
        "victory_loop_cleared": (
            "Loop {loop} concluído! O chefe da profundidade "
            "{depth} caiu e as escadas são suas — vitória "
            "registrada ({score} pts). Enter desce para o "
            "loop {next_loop}; R reivindica a vitória."
        ),
        "loop_descend": (
            "Vitória registrada. Você desce para o loop {loop} — "
            "conclua a profundidade {depth} para vencer de novo "
            "(placar de {score} pts e subindo)."
        ),
        "menu_ironman": (
            "Ironman: {state} (tecla B) — carregar um save o "
            "consome; pontuação x{mult}."
        ),
        "log_ironman": (
            "Partida Ironman: a morte é definitiva — carregar "
            "um save o consome, e a pontuação desta partida "
            "vale o dobro."
        ),
        "records_ironman": "Melhor Ironman",
        "records_hall_title": (
            "Salão da Fama — heróis vitoriosos (mais recentes primeiro):"
        ),
        "records_hall_empty": "Ainda não há vitórias — o salão aguarda.",
        "summary_footer": (
            "Esc fecha; {restart} recomeça, {records} mostra partidas."
        ),
        "summary_imbues": "Imbuições do Santuário da Forja",
        "summary_secrets": "Salas secretas encontradas",
        "summary_gambles": "Baús do Apostador jogados",
        "summary_wishes": "Desejos feitos",
        # Santuário da Forja (escolha de imbuição e registro)
        "forge_shrine_title": "Santuário da Forja — imbua sua arma",
        "forge_shrine_arrive": (
            "Um Santuário da Forja (†)! Seu fogo pode imbuir sua "
            "arma com um encantamento — por ouro."
        ),
        "forge_shrine_offer": (
            "A forja oferece {enchant} ({description}) "
            "por {cost} de ouro. Você tem {gold}."
        ),
        "forge_shrine_current_none": (
            "Sua {weapon} não carrega encantamento."
        ),
        "forge_shrine_current": (
            "Sua {weapon} carrega {enchant} ({description})."
        ),
        "forge_shrine_imbue": (
            "1. Pague {cost} de ouro e imbua {weapon} com {enchant}."
        ),
        "forge_shrine_replace": (
            "1. Pague {cost} de ouro e substitua {current} "
            "por {offered}."
        ),
        "forge_shrine_no_weapon": (
            "Você não carrega arma corpo a corpo para a forja imbuir."
        ),
        "forge_shrine_void": (
            "A forja não oferece nada de novo para sua {weapon} — "
            "ela já carrega tudo o que o fogo pode dar aqui."
        ),
        "forge_shrine_decline": (
            "Esc recusa — nada é gasto e o santuário "
            "continua pronto."
        ),
        "forge_shrine_done": (
            "A forja imbui sua {weapon} com {enchant} "
            "por {cost} de ouro. O fogo do santuário se apaga."
        ),
        "forge_shrine_poor": (
            "A forja quer {cost} de ouro; você tem {gold}. "
            "Nada é gasto."
        ),
        "forge_shrine_left": (
            "Você se afasta do Santuário da Forja. Ele continua pronto."
        ),
        # Baú do Apostador (escolha da aposta e registro)
        "gamblers_chest_title": "Baú do Apostador — um lance dos ossos",
        "gamblers_chest_arrive": (
            "Um Baú do Apostador (¢) chacoalha com moedas. "
            "Ele oferece uma aposta."
        ),
        "gamblers_chest_offer": (
            "Aposte {stake} de ouro em um lance: o baú pode pagar "
            "o triplo, metade a mais, ou devolver sua aposta — ou "
            "ficar com ela, e pior. Você tem {gold}."
        ),
        "gamblers_chest_play": (
            "1. Aposte {stake} de ouro e jogue."
        ),
        "gamblers_chest_decline": (
            "Esc vai embora — nada é gasto e o baú "
            "continua pronto."
        ),
        "gamblers_chest_poor": (
            "O baú quer uma aposta de {stake} de ouro; você tem "
            "{gold}. Nada é gasto."
        ),
        "gamblers_chest_jackpot": (
            "Grande prêmio! O baú se abre com {payout} de ouro "
            "— o triplo da sua aposta de {stake}! O baú se fecha, gasto."
        ),
        "gamblers_chest_win": (
            "O baú estala e paga {payout} de ouro. Sua aposta de "
            "{stake} foi bem colocada. O baú se fecha, gasto."
        ),
        "gamblers_chest_push": (
            "O baú dá de ombros e devolve seus {stake} de ouro. "
            "Sem dano, sem ganho. O baú se fecha, gasto."
        ),
        "gamblers_chest_loss": (
            "O baú engole seus {stake} de ouro e se fecha "
            "com um clique presunçoso, gasto."
        ),
        "gamblers_chest_cursed": (
            "O baú engole seus {stake} de ouro — e o amaldiçoa! "
            "Sua guarda fraqueja enquanto a maldição durar. "
            "O baú se fecha, gasto."
        ),
        "gamblers_chest_left": (
            "Você vai embora do Baú do Apostador. Ele continua pronto."
        ),
        # Poço dos Desejos (escolha do desejo e registro)
        "wishing_well_title": "Poço dos Desejos — uma bênção certa",
        "wishing_well_arrive": (
            "Um Poço dos Desejos (°) brilha com água parada. "
            "Ele oferece uma bênção."
        ),
        "wishing_well_offer": (
            "Jogue {cost} de ouro no poço: uma bênção é certa "
            "— cura, vigor, espinhos, flechas ou um andar "
            "mapeado — mas o tipo é segredo do poço. "
            "Você tem {gold}."
        ),
        "wishing_well_wish": (
            "1. Jogue {cost} de ouro e faça um desejo."
        ),
        "wishing_well_decline": (
            "Esc vai embora — nada é gasto e o poço "
            "continua pronto."
        ),
        "wishing_well_poor": (
            "O poço quer uma moeda de {cost} de ouro; você "
            "tem {gold}. Nada é gasto."
        ),
        "wishing_well_left": (
            "Você vai embora do Poço dos Desejos. Ele continua pronto."
        ),
        "wishing_well_blessing_healing": (
            "Sua moeda afunda. Um calor sobe pelo seu braço: "
            "o poço restaura {healed} de vida. O poço seca."
        ),
        "wishing_well_blessing_regeneration": (
            "Sua moeda afunda. Um brilho verde pousa na sua "
            "pele: o poço concede regeneração. O poço seca."
        ),
        "wishing_well_blessing_adrenaline": (
            "Sua moeda afunda. Seu coração martela e o mundo "
            "desacelera: o poço concede adrenalina. O poço seca."
        ),
        "wishing_well_blessing_thorns": (
            "Sua moeda afunda. Espinhos se enrolam no seu "
            "equipamento: o poço concede espinhos. O poço seca."
        ),
        "wishing_well_blessing_arrows": (
            "Sua moeda afunda. Um feixe de {arrows} flechas "
            "sobe na água, seco como osso. O poço seca."
        ),
        "wishing_well_blessing_charting": (
            "Sua moeda afunda. A água se achata num mapa "
            "deste andar, cada corredor desenhado. O poço seca."
        ),
        # O Funileiro (escolha de remover/trocar encantamento e registro)
        "tinker_title": "O Funileiro — retrabalhe o encantamento da sua arma",
        "tinker_arrive": (
            "Um Funileiro (¶) cuida de sua bancada! Ele pode remover "
            "ou trocar o encantamento da sua arma — por ouro."
        ),
        "tinker_current": (
            "Sua {weapon} carrega {enchant} ({description})."
        ),
        "tinker_remove": (
            "1. Pague {cost} de ouro para remover {enchant} de {weapon}."
        ),
        "tinker_reroll": (
            "2. Pague {cost} de ouro para trocar {enchant} por um "
            "encantamento diferente."
        ),
        "tinker_reroll_void": (
            "O Funileiro não conhece outro encantamento para sua "
            "{weapon} nesta profundidade — uma troca só devolveria "
            "o mesmo fogo."
        ),
        "tinker_no_weapon": (
            "Você não carrega arma corpo a corpo para o Funileiro "
            "trabalhar."
        ),
        "tinker_no_enchant": (
            "Sua {weapon} não carrega encantamento — o Funileiro "
            "não tem nada para remover ou trocar."
        ),
        "tinker_decline": (
            "Esc recusa — nada é gasto e o Funileiro "
            "continua pronto."
        ),
        "tinker_spent": (
            "A bancada do Funileiro está guardada; ele já fez "
            "seu trabalho neste andar."
        ),
        "tinker_removed": (
            "O Funileiro remove {enchant} da sua {weapon} "
            "por {cost} de ouro. Sua bancada silencia."
        ),
        "tinker_rerolled": (
            "O Funileiro retrabalha sua {weapon}: {old} dá lugar "
            "a {new} ({description}) por {cost} de ouro. Sua "
            "bancada silencia."
        ),
        "tinker_poor": (
            "O Funileiro quer {cost} de ouro; você tem {gold}. "
            "Nada é gasto."
        ),
        "tinker_left": (
            "Você se afasta da bancada do Funileiro. Ele continua pronto."
        ),
        # O Cartógrafo (escolha de mapear o andar e registro)
        "cartographer_title": "O Cartógrafo — mapeie este andar",
        "cartographer_arrive": (
            "Um Cartógrafo (¤) se debruça sobre sua mesa de "
            "desenho! Ele pode mapear todo este andar — por ouro."
        ),
        "cartographer_offer": (
            "1. Pague {cost} de ouro para mapear este andar: "
            "paredes e corredores no seu mapa, sem marcadores, "
            "e nenhum inimigo percebe. Você tem {gold}."
        ),
        "cartographer_charted": (
            "Este andar já está totalmente mapeado — o "
            "Cartógrafo não tem mais nada para desenhar. "
            "Nada é gasto."
        ),
        "cartographer_decline": (
            "Esc recusa — nada é gasto e o Cartógrafo "
            "continua pronto."
        ),
        "cartographer_spent": (
            "O mapa do Cartógrafo está enrolado; ele já fez "
            "seu trabalho neste andar."
        ),
        "cartographer_done": (
            "O Cartógrafo mapeia o andar por {cost} de ouro — "
            "só paredes e corredores, e nenhum inimigo percebe. "
            "Sua mesa silencia."
        ),
        "cartographer_poor": (
            "O Cartógrafo quer {cost} de ouro; você tem {gold}. "
            "Nada é gasto."
        ),
        "cartographer_left": (
            "Você se afasta da mesa do Cartógrafo. Ele continua pronto."
        ),
        # O Alquimista (escolha de transmutação e registro)
        "alchemist_title": "O Alquimista — transmute duas poções",
        "alchemist_arrive": (
            "Um Alquimista (Æ) cuida de sua bancada borbulhante! "
            "Ele pode transmutar dois dos seus bebíveis em uma "
            "mistura mais fina — por uma taxa."
        ),
        "alchemist_offer": (
            "Ofereça dois bebíveis — quaisquer duas poções ou "
            "misturas, iguais ou não — mais {cost} de ouro, e ele "
            "preparará uma mistura fina em troca. Você tem {gold}."
        ),
        "alchemist_first": (
            "Primeira oferta: {item}. Escolha o segundo bebível — "
            "a taxa de {cost} de ouro e a mistura se resolvem "
            "quando você escolher."
        ),
        "alchemist_few": (
            "Você carrega menos de dois bebíveis — o Alquimista "
            "precisa de duas poções ou misturas para trabalhar. "
            "Nada é gasto."
        ),
        "alchemist_decline": (
            "Esc recusa — nada é gasto e o Alquimista "
            "continua pronto."
        ),
        "alchemist_spent": (
            "Os frascos do Alquimista estão tampados e parados; "
            "ele já preparou sua única transmutação neste andar."
        ),
        "alchemist_done": (
            "O Alquimista pega seu {first} e seu {second} "
            "e {cost} de ouro, e a bancada borbulha — ele lhe "
            "entrega um {result}! Sua bancada silencia."
        ),
        "alchemist_poor": (
            "O Alquimista quer {cost} de ouro pelo trabalho; "
            "você tem {gold}. Nada é gasto."
        ),
        "alchemist_left": (
            "Você se afasta da bancada do Alquimista. Ele "
            "continua pronto."
        ),
        # A Mestra de Feras (treinamento/recrutamento de companheiro)
        "beastmaster_title": (
            "A Mestra de Feras — treine ou recrute um companheiro"
        ),
        "beastmaster_arrive": (
            "Uma Mestra de Feras (Þ) cuida de seu acampamento! "
            "Ela pode treinar seu companheiro — ou recrutar um "
            "se você viaja sozinho — por ouro."
        ),
        "beastmaster_offer_empower": (
            "Por {cost} de ouro ela treinará seu {companion} "
            "pelo resto da jornada. Você tem {gold}."
        ),
        "beastmaster_train_option": "Treine o {companion}.",
        "beastmaster_boost_sprite": (
            "Treinamento: seu disparo causará 2 de dano em "
            "vez de 1."
        ),
        "beastmaster_boost_pup": (
            "Treinamento: suas buscas também restaurarão 3 da "
            "sua saúde na entrega."
        ),
        "beastmaster_trained": (
            "Seu {companion} já carrega o treinamento da "
            "Mestra de Feras. Nada mais a ensinar."
        ),
        "beastmaster_offer_recruit": (
            "Você viaja sozinho. Por {cost} de ouro ela "
            "recrutará um companheiro para viajar com você "
            "pelo resto da jornada. Você tem {gold}."
        ),
        "beastmaster_recruit_sprite": "Recrute o Espírito do Éter.",
        "beastmaster_recruit_pup": "Recrute o Filhote de Musgo.",
        "beastmaster_decline": (
            "Esc recusa — nada é gasto e a Mestra de Feras "
            "continua pronta."
        ),
        "beastmaster_spent": (
            "O acampamento da Mestra de Feras está quieto; ela "
            "já fez seu único serviço neste andar."
        ),
        "beastmaster_empowered": (
            "A Mestra de Feras treina seu {companion} por "
            "{cost} de ouro — o treinamento vale pelo resto da "
            "jornada. Seu acampamento silencia."
        ),
        "beastmaster_recruited": (
            "A Mestra de Feras assobia — um {companion} se "
            "junta a você, recrutado por {cost} de ouro! Seu "
            "acampamento silencia."
        ),
        "beastmaster_poor": (
            "A Mestra de Feras quer {cost} de ouro pelo "
            "trabalho; você tem {gold}. Nada é gasto."
        ),
        "beastmaster_left": (
            "Você se afasta do acampamento da Mestra de Feras. "
            "Ela continua pronta."
        ),
        # O Joalheiro (relapidagem/avaliação de amuleto)
        "jeweler_title": (
            "O Joalheiro — relapide ou venda seu amuleto"
        ),
        "jeweler_arrive": (
            "Um Joalheiro (◊) cuida de sua bancada! Ele pode "
            "relapidar seu amuleto em outro diferente — ou "
            "comprá-lo de uma vez — por ouro."
        ),
        "jeweler_current": (
            "Seu {amulet} carrega {summary}."
        ),
        "jeweler_offer_recut": (
            "Por {cost} de ouro ele o relapidará em um "
            "amuleto diferente — nunca o que ele já é. "
            "Você tem {gold}."
        ),
        "jeweler_recut_option": "Relapide o {amulet}.",
        "jeweler_offer_sell": (
            "Ou ele comprará o {amulet} de uma vez por "
            "{value} de ouro, deixando o espaço vazio."
        ),
        "jeweler_sell_option": "Venda o {amulet}.",
        "jeweler_no_amulet": (
            "Você não usa amuleto — o Joalheiro não tem "
            "nada para relapidar ou avaliar."
        ),
        "jeweler_decline": (
            "Esc recusa — nada é gasto e o Joalheiro "
            "continua pronto."
        ),
        "jeweler_spent": (
            "A bancada do Joalheiro está parada; ele já "
            "fez seu único serviço neste andar."
        ),
        "jeweler_recut_done": (
            "O Joalheiro relapida seu {old} por {cost} "
            "de ouro — agora é {new} ({summary}). Sua "
            "bancada silencia."
        ),
        "jeweler_sold": (
            "O Joalheiro compra seu {amulet} por {value} "
            "de ouro. O espaço fica vazio. Sua bancada "
            "silencia."
        ),
        "jeweler_poor": (
            "O Joalheiro quer {cost} de ouro pelo "
            "trabalho; você tem {gold}. Nada é gasto."
        ),
        "jeweler_left": (
            "Você se afasta da bancada do Joalheiro. "
            "Ele continua pronto."
        ),
        # Recompra do mercador (modo de venda)
        "shop_switch_to_sell": (
            "Pressione {key} para vender seus suprimentos."
        ),
        "shop_switch_to_buy": "Pressione {key} para voltar a comprar.",
        "shop_sell_title": (
            "Mercador — vender suprimentos (você tem {gold} de ouro)"
        ),
        "shop_sell_hint": (
            "Vender é grátis; pressione um número para vender um."
        ),
        "shop_sell_empty": (
            "Você não carrega nada que o mercador recompre."
        ),
        "shop_sell_entry": (
            "{index}. {name} — vende por {price} de ouro "
            "(você carrega {count})"
        ),
        "shop_sold": (
            "Você vende um {name} por {price} de ouro. "
            "(Agora tem {gold} de ouro.)"
        ),
        "shop_sell_too_far": (
            "Você está longe demais do mercador para vender."
        ),
        "target_line": (
            "ALVO: {name} — {tiles} casas, HP {hp}/{max_hp}   "
            "{target} alterna   {shoot} tiro   {stun} atord.   "
            "{frost} gelo   {cancel} canc."
        ),
        "boss_line": (
            "CHEFE: {name} — HP {hp}/{max_hp}. "
            "Escada selada até o chefe cair."
        ),
        "target_hint": (
            "{target}: escolha um alvo   {shoot}: tiro rápido   "
            "{stun}: bomba atord.   {frost}: bomba de gelo"
        ),
        "enemy_singular": "inimigo",
        "enemy_plural": "inimigos",
        "a11y.animation_fast": "rápida",
        "a11y.animation_normal": "normal",
        "a11y.animation_slow": "lenta",
        "a11y.animation_speed": "Velocidade da animação: {label}",
        "a11y.high_contrast": "Alto contraste",
        "a11y.large_text": "Texto grande",
        "a11y.log_exported": "Registro exportado para leitores de tela.",
        "a11y.reduced_motion": "Movimento reduzido",
        "ability.cooldown": "recarga {turns}",
        "ability.dash": "Investida",
        "ability.dash_aim": "Investida: escolha uma direção.",
        "ability.dash_cancelled": "Investida cancelada.",
        "ability.dash_help": (
            "{key} {name} avança 2 casas (recarga {cooldown})."
        ),
        "ability.not_ready": "{name} ainda não está pronto.",
        "ability.ready": "pronto",
        "ability.whirlwind": "Redemoinho",
        "ability.whirlwind_help": (
            "{key} {name} atinge inimigos adjacentes (recarga {cooldown})."
        ),
        "affix.armored": "Blindado",
        "affix.barbed": "Farpado",
        "affix.explosive": "Explosivo",
        "affix.regenerating": "Regenerante",
        "affix.swift": "Veloz",
        "affix.thorns": "Espinhoso",
        "affix.vampiric": "Vampírico",
        "boss.fallen": "{name} caiu. O selo se rompe.",
        "boss.enrage": (
            "{name} entra em fúria! Seus golpes ficam mais pesados "
            "(+2 de ataque) e seu couro endurece (+1 de defesa)."
        ),
        "boss.sealed": "A escada está selada.",
        "boss.warning": (
            "Aviso: {name} guarda a escada neste nível. A escada fica "
            "selada até o chefe cair."
        ),
        "class.choose": "Escolha a classe",
        "class.paladin": "Paladino",
        "class.paladin.desc": "Guardião blindado; égide por andar.",
        "class.paladin.trait": (
            "égide: 5 de escudo/andar, +1 a cada 5 profundidades"
        ),
        "class.pyromancer": "Piromante",
        "class.pyromancer.desc": "Arqueiro de brasas frágil; mochila maior.",
        "class.pyromancer.trait": "flechas de brasa +{bonus} de dano de arco",
        "class.ranger": "Patrulheiro",
        "class.ranger.desc": (
            "Especialista em arco; mira certeira, longo alcance."
        ),
        "class.ranger.trait": (
            "mira certeira: +1 de dano de arco, +1 de alcance de arco"
        ),
        "class.shadow": "Sombra",
        "class.shadow.desc": (
            "Assassino frágil; teleporte inicial, primeiro golpe."
        ),
        "class.shadow.trait": (
            "primeiro golpe +3 de dano corpo a corpo, uma vez por andar"
        ),
        "class.stormcaller": "Invocador de Raios",
        "class.stormcaller.desc": (
            "Duelista do raio; mortes lançam arcos em inimigos próximos."
        ),
        "class.stormcaller.trait": (
            "mortes lançam raios com metade do dano "
            "em um inimigo a até 2 casas"
        ),
        "class.wanderer": "Andarilho",
        "class.wanderer.desc": "Explorador equilibrado; o herói clássico.",
        "class.wanderer.trait": "equilibrado, sem bônus de traço",
        "class.warden": "Guardião",
        "class.warden.desc": (
            "Guardião de armadura; golpes mais fracos, menos flechas."
        ),
        "class.warden.trait": "+{bonus} de vida ao descer",
        "count.arrows.one": "{count} flecha",
        "count.arrows.other": "{count} flechas",
        "count.enemies.one": "{count} inimigo",
        "count.enemies.other": "{count} inimigos",
        "count.floors.one": "{count} andar",
        "count.floors.other": "{count} andares",
        "count.keys.one": "{count} chave de latão",
        "count.keys.other": "{count} chaves de latão",
        "count.kills.one": "{count} inimigo derrotado",
        "count.kills.other": "{count} inimigos derrotados",
        "count.lessons.one": "{count} lição",
        "count.lessons.other": "{count} lições",
        "count.potions.one": "{count} poção",
        "count.potions.other": "{count} poções",
        "count.turns.one": "{count} turno",
        "count.turns.other": "{count} turnos",
        "end.defeat": "Você morreu",
        "end.depth_reached": "Profundidade alcançada: {depth}",
        "end.new_best": "Nova melhor partida!",
        "end.press_restart": "Pressione R para jogar de novo.",
        "end.victory": "Vitória",
        "event.blood_moon.announcement": (
            "Uma lua de sangue se ergue — seus inimigos se movem "
            "mais rápido, e os bolsos deles estão mais cheios."
        ),
        "event.blood_moon.name": "Lua de Sangue",
        "event.darkness.announcement": (
            "A escuridão se acumula aqui — sua visão alcança menos."
        ),
        "event.darkness.name": "Escuridão",
        "event.haunted.announcement": (
            "Um silêncio assombrado — elites marcados com estrela rondam "
            "este andar."
        ),
        "event.haunted.name": "Assombrado",
        "event.quiet.announcement": (
            "Um silêncio antinatural — menos inimigos se movem neste andar."
        ),
        "event.quiet.name": "Silêncio",
        "event.rich_veins.announcement": (
            "Veios ricos brilham nas paredes — há tesouro extra neste "
            "andar."
        ),
        "event.rich_veins.name": "Veios Ricos",
        "tutorial.attack": (
            "Ande até o boneco de treino para atacá-lo com o corpo."
        ),
        "tutorial.bow": (
            "Pressione {shoot} para atirar no boneco distante ({target} "
            "mira primeiro)."
        ),
        "tutorial.complete": "Tutorial concluído — boa sorte lá embaixo.",
        "tutorial.descend": (
            "Fique sobre a escada (>) e pressione {descend} para descer."
        ),
        "tutorial.lesson": "Lição {step}/{total}: {prompt}",
        "tutorial.move": "Mova-se com {keys} — uma casa por turno.",
        "tutorial.potion": (
            "Você está ferido — pressione {heal} para beber uma poção de "
            "vida."
        ),
        "tutorial.skipped": "Tutorial pulado.",
        "tutorial.welcome": (
            "Bem-vindo a Aetherfall — uma sala de treino segura. Cinco "
            "lições curtas, depois a masmorra de verdade. Esc pula. {seed}."
        ),
    },
    "es": {
        # Shared labels / toggles
        "on": "activado",
        "off": "desactivado",
        "on_f": "activada",
        "off_f": "desactivada",
        "or_word": "o",
        "aegis_shield": "Égida: un escudo sagrado ({amount}) te protege.",
        "motion_reduced": "reducido",
        "motion_full": "completo",
        "palette_default": "Predeterminada",
        "palette_colorblind": "Apta para daltónicos",
        "brightness_dim": "tenue",
        "brightness_normal": "normal",
        "brightness_bright": "alto",
        "brightness_vivid": "vívido",
        "seed": "Semilla: {seed}",
        "daily_seed": "Semilla diaria: {seed}",
        "weekly_seed": "Semilla semanal: {seed}",
        "weekly_mod_blood_moon_label": "Luna Sangrienta",
        "weekly_mod_blood_moon_desc": (
            "una luna de sangre en cada piso"
        ),
        "weekly_mod_cursed_depths_label": "Profundidades Malditas",
        "weekly_mod_cursed_depths_desc": "cada piso está maldito",
        "weekly_mod_eternal_night_label": "Noche Eterna",
        "weekly_mod_eternal_night_desc": (
            "oscuridad en cada piso — menos vista"
        ),
        "weekly_mod_golden_fever_label": "Fiebre del Oro",
        "weekly_mod_golden_fever_desc": (
            "los enemigos sueltan el doble de oro"
        ),
        "weekly_mod_bitter_cup_label": "Copa Amarga",
        "weekly_mod_bitter_cup_desc": "las pociones curan la mitad",
        "weekly_mod_swarm_label": "Enjambre",
        "weekly_mod_swarm_desc": "un enemigo extra por sala",
        "weekly_mod_glass_cannon_label": "Cañón de Cristal",
        "weekly_mod_glass_cannon_desc": (
            "daño del héroe +2, defensa del héroe -1"
        ),
        "weekly_mod_hoarders_dream_label": "Sueño del Acaparador",
        "weekly_mod_hoarders_dream_desc": (
            "el botín de los cofres se duplica"
        ),
        "weekly_mod_swift_descent_label": "Descenso Veloz",
        "weekly_mod_swift_descent_desc": (
            "los enemigos ganan +1 de velocidad"
        ),
        "weekly_mod_second_wind_label": "Segundo Aliento",
        "weekly_mod_second_wind_desc": "bajar restaura todo el HP",
        "menu_weekly_challenge": (
            "Desafío semanal (W): {modifier} — {description}. "
            "Mejor de esta semana: {best}."
        ),
        "pref_save_failed": " (No se pudo guardar la preferencia.)",
        "quest.bounty.announce": (
            "Recompensa: abate a {target} — recompensa: {reward}."
        ),
        "palette_msg": "Paleta: {label}.",
        "large_text_on": "Texto grande: activado.",
        "large_text_off": "Texto grande: desactivado.",
        "sound_on": "Sonido: activado.",
        "sound_off": "Sonido: desactivado (silenciado).",
        "fullscreen_on": "Pantalla completa: activada (F11 alterna).",
        "fullscreen_off": "Pantalla completa: desactivada, ventana (F11 alterna).",
        "lighting_on": "Luz de antorchas: activada (F2 alterna).",
        "lighting_off": "Luz de antorchas: desactivada (F2 alterna).",
        "motion_on": "Movimiento reducido: activado (F3 alterna).",
        "motion_off": "Movimiento reducido: desactivado, animación completa (F3 alterna).",
        "effects_msg": "Intensidad de efectos: {label} (F4 alterna 100/50/0).",
        "effects_motion_note": " El movimiento reducido lo fuerza a 0 por ahora.",
        "brightness_msg": "Brillo: {label} (F6 alterna).",
        "game_saved": "Partida guardada.",
        "game_loaded": "Partida cargada.",
        "could_not_save": "No se pudo guardar: {error}",
        "could_not_load": "No se pudo cargar: {error}",
        "screenshot_saved": "Captura de pantalla guardada: {name}",
        "screenshot_failed": "No se pudo guardar la captura de pantalla: {error}",
        # Companion choice (Settings, then the companion key)
        "companion_choice_title": (
            "Compañero — ¿quién viaja contigo? (elección libre)"
        ),
        "companion_choice_sprite": (
            "Espíritu del Éter — flota a tu lado, golpea a un "
            "enemigo visible con 1 de daño cada pocos turnos y "
            "señala pociones."
        ),
        "companion_choice_pup": (
            "Cachorro de Musgo — un cachorro cubierto de musgo que "
            "te sigue de cerca; tras una pelea en cada piso, trae "
            "una poción de salud o flechas cuando te estás "
            "quedando sin provisiones."
        ),
        "companion_choice_none": "Viajar solo — sin compañero.",
        "companion_choice_current": " (actual)",
        "companion_choice_keep": "Esc: conservar tu compañero actual.",
        "companion_chose_sprite": (
            "El Espíritu del Éter se une a ti: golpea a los "
            "enemigos visibles y señala pociones."
        ),
        "companion_chose_pup": (
            "El Cachorro de Musgo se une a ti: trae provisiones "
            "después de una pelea cuando te estás quedando sin "
            "ellas."
        ),
        "companion_chose_none": (
            "Viajas solo: sin compañero en esta partida."
        ),
        "pup_fetch_potion": (
            "El Cachorro de Musgo sale corriendo y vuelve con una "
            "Poción de salud."
        ),
        "pup_fetch_arrows": (
            "El Cachorro de Musgo sale corriendo y vuelve con "
            "{count} flechas."
        ),
        "pup_fetch_heal": (
            "Entrenado por la Maestra de Bestias, el regreso "
            "del Cachorro de Musgo también restaura {amount} "
            "de tu salud."
        ),
        # Difficulty menu
        "menu_choose": "Elige la dificultad",
        "menu_step_hero": "PASO 1 — ELIGE TU HÉROE",
        "menu_step_difficulty": "PASO 2 — ELIGE LA DIFICULTAD",
        "menu_how_to_play": (
            "CÓMO JUGAR — Encuentra las escaleras y baja lo más hondo que puedas."
        ),
        "menu_step_start": "PASO 3 — PULSA ENTER PARA EMPEZAR",
        "menu_more_options": "MÁS OPCIONES — S semilla, D semilla diaria",
        "hud_foes": "Enem.: {count}",
        "hud_heal_count": "Cura: {count}",
        "menu_recommended": " (recomendado)",
        "menu_palette": (
            "Paleta: {label} (C alterna; --palette colorblind también sirve)"
        ),
        "menu_large_text": (
            "Texto grande: {state} (T alterna; --large-text también sirve)"
        ),
        "menu_sound": "Sonido: {state} (M alterna; --mute también sirve)",
        "menu_fullscreen": (
            "Pantalla completa: {state} (F11 alterna; --fullscreen también sirve)"
        ),
        "menu_light_motion": (
            "Luz de antorchas: {lighting} (F2 alterna; --no-lighting también "
            "sirve)  Movimiento: {motion} (F3 alterna; --reduced-motion "
            "también sirve)"
        ),
        "menu_effects_brightness": (
            "Intensidad de efectos: {effects} (F4 alterna 100/50/0)  "
            "Brillo: {brightness} (F6 alterna; --brightness también sirve)"
        ),
        "menu_overlays": (
            "I inventario. L inspeccionar. P partidas. F1 ayuda. "
            "(Gratis; Esc cierra.)"
        ),
        "menu_enter_seed": (
            "Escribe la semilla: {entry}_ (dígitos, Enter confirma, Esc cancela)"
        ),
        "menu_footer": (
            "Pulsa 1, 2 o 3. Enter/Esc empieza en Normal. "
            "S escribe una semilla. D semilla diaria."
        ),
        "menu_language": "Idioma: {label} (--lang en|pt|es también sirve)",
        "seed_only_at_start": "Las semillas solo se escriben al inicio de la partida.",
        "seed_set": "Semilla fijada en {seed}.",
        "daily_only_menu": "Las partidas diarias empiezan desde el menú inicial.",
        "weekly_only_menu": (
            "Las partidas semanales empiezan desde el menú inicial."
        ),
        # HUD
        "hud_level": "Nv. {level}",
        "hud_seed": "Sem. {seed}",
        "hud_daily_seed": "Diaria {seed}",
        "hud_weekly_seed": "Semanal {seed}",
        "hud_enemies": "Enem.: {count}",
        "hud_fullscreen": "Pantalla completa: {state} (F11)",
        "hud_sound": "Sonido: {state} ({key})",
        "hud_heal": "Cura: {count}",
        "hud_regen": "Regen.: {count}",
        "hud_stun": "Aturd.: {count}",
        "hud_frost": "Hielo: {count}",
        "hud_blink": "Parp.: {count}",
        "hud_smoke": "Humo: {count}",
        "hud_arrows": "Flechas: {count}",
        "hud_keys": "Llaves: {count}",
        "hud_healing_potions": "Cura: {count}",
        "hud_regen_potions": "Regen.: {count}",
        "hud_stun_bombs": "Aturd.: {count}",
        "hud_frost_bombs": "Hielo: {count}",
        "hud_blink_scrolls": "Parp.: {count}",
        "hud_smoke_bombs": "Humo: {count}",
        "hud_palette": "Paleta: {label} ({key})",
        "hud_large_text": "Texto grande ({key})",
        "hud_inventory": "{key} inventario",
        "hud_inspect": "{key} inspecc.",
        "hud_past_runs": "{key} partidas",
        "hud_help": "{key} ayuda",
        "hud_no_effects": "Sin efectos de estado",
        "hud_move": "{keys} mover",
        "hud_target": "{key} apuntar",
        "hud_shoot": "{key} disparar",
        "hud_stun_key": "{key} aturd.",
        "hud_frost_key": "{key} hielo",
        "hud_smoke_key": "{key} humo",
        "hud_heal_key": "{key} curar",
        "hud_regen_key": "{key} regen.",
        "hud_blink_key": "{key} parp.",
        "hud_wait": "{key} esperar",
        "hud_descend": "{key} bajar",
        "hud_save": "{key} guardar",
        "hud_load": "{key} cargar",
        "hud_restart": "{key} reint.",
        "hud_cancel": "{key} canc.",
        "hud_items": "{key} objetos",
        "hud_past": "{key} part.",
        "armor_none": "Armadura: ninguna, defensa {defense}",
        "armor": "Armadura: {name} (+{bonus}), defensa {defense}",
        "weapon_none": "Arma: ninguna, ataque {attack}",
        "weapon": "Arma: {name} (+{bonus}), ataque {attack}",
        "controls_line": (
            "{move} {target} apuntar {shoot} disparar {stun} aturd. "
            "{frost} hielo {smoke} humo {cancel} canc. {heal} curar "
            "{regen} regen. {blink} parp. {wait} {descend} bajar "
            "{save}/{load} guardar/cargar {restart} reint."
        ),
        # Overlays
        "overlay_footer": "{keys} cierra; las demás teclas esperan a que se cierre.",
        "inventory_title": "Inventario — mirar es gratis (no gasta turno)",
        "inventory_empty": "No llevas nada.",
        "inventory_equipped": "Equipado: {armor}; {weapon} (solo cuerpo a cuerpo).",
        "statuses_none": "Estados activos: ninguno.",
        "statuses_prefix": "Estados activos: ",
        "help_title": "Ayuda — controles y reglas (lectura gratis)",
        "help_move": "Mover {keys}: choca con un enemigo para atacar. Esperar: {wait}.",
        "help_target": (
            "Apuntar {target}; disparar {shoot}; bomba aturdidora {stun}; "
            "bomba de escarcha {frost}; bomba de humo {smoke}."
        ),
        "help_items": (
            "Curar {heal}; regeneración {regen}; pergamino de parpadeo {blink}; "
            "bajar {descend}."
        ),
        "help_display": (
            "Inventario {inventory}; ayuda {help}; paleta {palette}; "
            "texto grande {large_text}. Sonido {mute}; luz {lighting}; "
            "movimiento {motion}; efectos {effects} ({effects_label}); "
            "brillo {brightness}."
        ),
        "help_system": (
            "Inspeccionar {inspect} (alterna enemigos visibles); partidas "
            "{records}. Cancelar {cancel}; guardar {save}; cargar {load}; "
            "reiniciar {restart}."
        ),
        "help_menu_keys_1": (
            "Las teclas del menú son fijas: 1/2/3 dificultad, S semilla, "
            "D diaria, C paleta, T texto, M sonido,"
        ),
        "help_menu_keys_2": (
            "I inventario, L inspecc., P partidas, F1 ayuda, "
            "F2 luz, F3 movimiento, F4 efectos, F6 brillo, "
            "F11 pantalla completa."
        ),
        "help_goal": (
            "Objetivo: encuentra las escaleras (>) y baja hondo. "
            "Bioma: {biome} (cambia cada 2 profundidades)."
        ),
        "help_warden": (
            "Cada 5 pisos, el sello del Guardián del Éter bloquea "
            "las escaleras hasta que caiga."
        ),
        "help_doors": (
            "Las puertas cerradas guardan botín opcional: una llave de "
            "latón abre una, pero las escaleras nunca la exigen."
        ),
        "help_traps": (
            "Las trampas se esconden hasta que te acercas a una; "
            "una vez vistas siguen activas — rodéalas, o desarma "
            "una junto a ti: un turno, 60% + 3% por nivel, +5 XP, "
            "y un resbalón la activa."
        ),
        "help_shrine": (
            "Los santuarios ({glyph}) curan un {percent}% de PV máx. una "
            "vez: písalo estando herido."
        ),
        "help_shrine_ready": (
            "Con los PV llenos sigue listo; un santuario gastado es suelo normal."
        ),
        "help_ward": (
            "Los santuarios de protección ({glyph}) quitan veneno/"
            "aturdimiento/congelación y te afirman {turns} turnos, una vez."
        ),
        "help_ward_ready": (
            "Sin nada que quitar y ya afirmado, un santuario sigue listo."
        ),
        "help_forge_shrine": (
            "Los santuarios de la forja ({glyph}) imbuen tu arma "
            "con el encantamiento que nombran, por oro, una vez."
        ),
        "help_forge_shrine_ready": (
            "Sustituir un encantamiento siempre pregunta antes; "
            "rechazar no cuesta nada."
        ),
        "help_tinker": (
            "El Remendón ({glyph}) quita el encantamiento de tu "
            "arma o lo cambia por uno diferente, por oro, una vez."
        ),
        "help_tinker_ready": (
            "Un cambio nunca devuelve el encantamiento sustituido; "
            "rechazar no cuesta nada."
        ),
        "help_cartographer": (
            "El Cartógrafo ({glyph}) dibuja el plano de todo el "
            "piso por oro, una vez: solo la geometría, como el "
            "pergamino de mapeo."
        ),
        "help_cartographer_ready": (
            "Un piso dibujado muestra muros y pasillos en el "
            "mapa, pero ningún marcador; rechazar no cuesta nada."
        ),
        "help_alchemist": (
            "El Alquimista ({glyph}) transmuta dos bebibles "
            "cualesquiera que lleves en una mezcla fina, por "
            "una pequeña tarifa: una vez."
        ),
        "help_alchemist_ready": (
            "La mezcla es fija para el piso, así que no hay "
            "nada que pescar; rechazar no cuesta nada."
        ),
        "help_beastmaster": (
            "La Maestra de Bestias ({glyph}) entrena a tu "
            "compañero de viaje por oro — o recluta uno si "
            "viajas solo — una vez."
        ),
        "help_beastmaster_ready": (
            "El entrenamiento dura toda la partida; rechazar "
            "no cuesta nada."
        ),
        "help_jeweler": (
            "El Joyero ({glyph}) retalla tu amuleto en otro "
            "distinto — o te lo compra directamente — una vez."
        ),
        "help_jeweler_ready": (
            "La piedra que tallará es fija para el piso; "
            "rechazar no cuesta nada."
        ),
        "help_poison": (
            "El veneno daña cada turno; la regeneración cura primero. "
            "Las pociones de salud curan el veneno."
        ),
        "help_stun_1": (
            "Aturdido/congelado pierdes acciones; cualquier daño rompe "
            "la congelación. Al recuperarte quedas afirmado"
        ),
        "help_stun_2": (
            "contra el próximo aturdimiento o congelación, para que ninguno te bloquee."
        ),
        "help_ranged": (
            "Los enemigos a distancia apuntan un turno antes — rompe "
            "su línea de visión, acércate, dispara o usa humo ({smoke}) "
            "para borrar su puntería."
        ),
        "help_elites": (
            "Las élites con estrella (piso 3+) son más duras y siempre "
            "dejan caer una poción de salud."
        ),
        "help_free": (
            "Acciones gratis: apuntar/cancelar, paleta, texto grande, "
            "silencio, luz, movimiento, efectos, F11, paneles."
        ),
        "inspect_none_title": "Inspeccionar — ningún enemigo a la vista",
        "inspect_none_body": "Solo puedes inspeccionar a los enemigos que ves.",
        "inspect_footer": (
            "{key} alterna enemigos visibles; Esc cierra; inspeccionar es gratis."
        ),
        "inspect_title": "Inspeccionar — {name} ({position} de {total} visibles)",
        "inspect_tier": "Categoría {tier}. ",
        "inspect_stats": (
            "{tier}PV {hp}/{max_hp}. Ataque {attack}. "
            "Defensa {defense}. Velocidad {speed}. A {tiles} casillas."
        ),
        "inspect_ranged": (
            "A distancia: alcance {range}, ataque {attack}; apunta un turno "
            "primero y luego dispara."
        ),
        "inspect_melee": "Solo cuerpo a cuerpo; sin ataque a distancia.",
        "inspect_inflicts": "Sus golpes infligen {name} ({detail}).",
        "inspect_no_status": "Sus golpes no infligen estados.",
        "inspect_boss": "Jefe: su sello bloquea las escaleras hasta que caiga.",
        "inspect_elite": "Élite: más duro que los suyos; deja caer {drop}.",
        "records_title": "Récords — mejores partidas e historial reciente (lectura gratis)",
        "records_empty_1": "Aún no hay partidas terminadas. Tu historial empieza",
        "records_empty_2": "con tu primera caída; buena suerte ahí abajo.",
        "records_recent": "Partidas recientes (la más nueva primero, {shown} de {kept} guardadas):",
        "records_daily_today_best": "Diaria de hoy {date} ({modifier}): {result}",
        "records_weekly_week_best": (
            "Semanal de esta semana {week} ({modifier}): {result}"
        ),
        "records_weekly_week_none": (
            "Semanal de esta semana {week} ({modifier}): aún no intentada"
        ),
        "records_daily_today_none": (
            "Diaria de hoy {date} ({modifier}): aún no intentada"
        ),
        # Opening log
        "log_opening": (
            "Bajas a Aetherfall — {biome}. {tagline} "
            "Dificultad: {difficulty}. {seed}."
        ),
        "log_daily": (
            "Partida diaria: la fecha de hoy es la semilla (AAAAMMDD), "
            "así que hoy todos reciben esta mazmorra."
        ),
        "log_weekly": (
            "Partida semanal: la semana ISO de esta semana es la "
            "semilla (AAAASS), así que todos reciben esta mazmorra "
            "toda la semana."
        ),
        "log_controls": (
            "Muévete con {move}. {shoot} dispara; {target} apunta; "
            "{stun} aturde; {heal} cura; {regen} regenera; "
            "{blink} lee un pergamino de parpadeo; {frost} lanza una bomba de escarcha."
        ),
        "log_equip": (
            "Pisa armaduras y armas para equipar las que superen a "
            "las tuyas. ¡Los cultistas aturden!"
        ),
        "log_archers": (
            "Los arqueros apuntan un turno antes de disparar — rompe "
            "su línea de visión o usa una bomba de humo ({smoke}, desde "
            "el piso 2) para borrar su puntería."
        ),
        "log_traps": (
            "Cuidado con las trampas ocultas: acércate a una para "
            "verla y luego rodéala — pisarla la activa."
        ),
        "trap.alarm.none": (
            "¡Pisas una {name}! Suena una campana — "
            "pero nada cercano la oye."
        ),
        "trap.alarm.one": (
            "¡Pisas una {name}! Suena una campana — 1 enemigo es "
            "alertado de tu posición durante {duration} turnos!"
        ),
        "trap.alarm.many": (
            "¡Pisas una {name}! Suena una campana — {count} "
            "enemigos son alertados de tu posición durante "
            "{duration} turnos!"
        ),
        "trap.disarm.none": (
            "No hay ninguna trampa avistada junto a ti para "
            "desarmar. Acércate a una trampa para avistarla primero."
        ),
        "trap.disarm.success": (
            "Desarmas una {name} con cuidado. +{xp} XP."
        ),
        "trap.disarm.fail": (
            "Tu mano resbala al desarmar una {name} — ¡se activa!"
        ),
        # Cuchillos arrojadizos (puntería, rechazo, objetivo perdido)
        "knife.aim": (
            "Apuntando un cuchillo a {name} ({distance} casillas, "
            "HP {hp}/{max_hp}).{forecast} {target_key} cambia el "
            "objetivo, {shoot_key} lanza, {cancel_key} cancela."
        ),
        "knife.no_target": (
            "Ningún enemigo al alcance del cuchillo con un "
            "lanzamiento despejado. (El cuchillo se guarda.)"
        ),
        "knife.target_lost": (
            "Tu objetivo ya no es un lanzamiento válido. "
            "Pulsa {target_key} para apuntar de nuevo."
        ),
        "knife.none_left": (
            "No tienes más {name}."
        ),
        # Pares de portales (paso a través, salida bloqueada)
        "portal.enter": (
            "Entras en el portal — y sales de su gemelo, "
            "al otro lado del piso."
        ),
        "portal.blocked": (
            "El gemelo del portal está bloqueado: algo está "
            "donde saldrías."
        ),
        # Salas secretas (pista de la corriente, revelación, puerta, cofre)
        "secret.hint": (
            "Una corriente de aire frío se escapa de una grieta "
            "en una pared cercana..."
        ),
        "secret.inspect_reveal": (
            "De cerca, esta pared está agrietada y hueca "
            "— ¡una puerta secreta! Camina contra ella para abrirla."
        ),
        "secret.open_known": (
            "La pared agrietada se aparta rechinando "
            "— ¡una sala secreta!"
        ),
        "secret.open_new": (
            "La pared cede — ¡una sala secreta se esconde tras ella!"
        ),
        "secret.mimic": (
            "¡Al cofre le salen dientes — es un mímico! "
            "Mátalo por el botín que guarda."
        ),
        "secret.cache": (
            "¡Un tesoro escondido! Dentro: {loot}. "
            "Entra para recogerlo."
        ),
        "secret.cache_empty": "polvo",
        "chest.mimic": (
            "¡Al cofre le salen dientes — es un mímico! "
            "Mátalo para reclamar el botín que guardaba."
        ),
        "chest.mimic_down": (
            "El mímico se desploma — ¡el cofre que guardaba "
            "permanece! Entra en él para reclamar su botín."
        ),
        "log_elites": (
            "Desde el piso 3, los enemigos de élite con estrella son "
            "más duros y siempre dejan caer una poción de salud."
        ),
        "log_display": (
            "Paleta: {palette}. Pulsa {palette_key} para cambiar de "
            "paleta (incluida la apta para daltónicos); {large_key} "
            "alterna el texto grande; sonido {sound} ({mute_key} "
            "alterna); pantalla completa {fullscreen} (F11 alterna); "
            "luz de antorchas {lighting} ({lighting_key}); movimiento "
            "{motion} ({motion_key}); intensidad de efectos {effects} "
            "({effects_key}); brillo {brightness} ({brightness_key})."
        ),
        "log_overlays": (
            "Pulsa {inventory} para ver tu inventario y {help} para "
            "la ayuda; ambos son gratis. Los espectros de escarcha "
            "congelan con disparos telegrafiados — ¡rompe su línea de visión!"
        ),
        "log_inspect": (
            "{inspect} inspecciona a los enemigos visibles (pulsa de nuevo "
            "para alternar); {records} muestra las mejores partidas y "
            "las recientes. Ambos son gratis."
        ),
        "log_doors": (
            "Desde el piso 2, una puerta cerrada guarda botín: encuentra "
            "la llave de latón en el suelo y choca con la puerta para "
            "abrirla. Las bombas de escarcha congelan a los enemigos, "
            "pero cualquier daño rompe el hielo."
        ),
        "log_shrine": (
            "Desde el piso 2, algunos pisos tienen un Santuario de "
            "Curación (&): písalo estando herido para recuperar un "
            "{percent}% de tus PV máx. una vez. Con los PV llenos, sigue listo."
        ),
        "log_ward": (
            "Algunos pisos también tienen un Santuario de Protección "
            "(§): písalo para quitarte veneno/aturdimiento/congelación "
            "y afirmarte contra ellos una vez. ¡Las víboras venenosas "
            "envenenan al morder — cúralo o protégete!"
        ),
        # Death / summary
        "death_title": "Has caído",
        "death_hint": (
            "Pulsa {restart} para intentarlo de nuevo. {records} muestra las partidas."
        ),
        "death_log": (
            "Has caído en el piso {level}. "
            "Pulsa {restart} para intentarlo de nuevo."
        ),
        "run_summary": (
            "Resumen de la partida: {difficulty}, profundidad {level}, {turns} turnos, "
            "{kills} {enemy_word} derrotados, semilla {seed}."
        ),
        "summary_title": "Resumen de la partida",
        "summary_outcome_victory": (
            "Victoria — profundidad {depth} superada"
        ),
        "summary_outcome_fallen": "Has caído en la profundidad {depth}",
        "summary_outcome_arena": "Arena — has caído en la oleada {wave}",
        "summary_outcome_arena_endless": (
            "Arena Infinita — has caído en la oleada {wave}"
        ),
        "summary_depth": "Profundidad alcanzada",
        "summary_wave": "Oleada alcanzada",
        "summary_turns": "Turnos",
        "summary_time": "Tiempo",
        "summary_kills": "Enemigos derrotados",
        "summary_damage_dealt": "Daño infligido",
        "summary_damage_taken": "Daño recibido",
        "summary_gold": "Oro ganado",
        "summary_items": "Objetos usados",
        "summary_bosses": "Jefes derrotados",
        "summary_relics": "Reliquias recogidas",
        "summary_fonts": "Fuentes del Éter canalizadas",
        "summary_vaults": "Bóvedas selladas abiertas",
        "summary_cursed": "Pisos malditos superados",
        "summary_hero_level": "Nivel del héroe {level} (Rango {rank})",
        "summary_score": "Puntuación",
        "summary_seed": "Semilla",
        "summary_daily": "Partida diaria: {date} (semilla {seed})",
        "summary_weekly": "Partida semanal: semana {week} (semilla {seed})",
        "summary_ironman": "Partida Ironman",
        "summary_loop": "Bucle alcanzado",
        "victory_first_cleared": (
            "¡Victoria! El jefe de la profundidad {depth} ha "
            "caído y las escaleras son tuyas — la {mode} está "
            "ganada ({score} pts). Enter desciende al bucle 1; "
            "R termina la partida."
        ),
        "victory_loop_cleared": (
            "¡Bucle {loop} completado! El jefe de la profundidad "
            "{depth} ha caído y las escaleras son tuyas — "
            "victoria registrada ({score} pts). Enter desciende "
            "al bucle {next_loop}; R reclama la victoria."
        ),
        "loop_descend": (
            "Victoria registrada. Desciendes al bucle {loop} — "
            "completa la profundidad {depth} para ganar de nuevo "
            "(puntuación de {score} pts y subiendo)."
        ),
        "menu_ironman": (
            "Ironman: {state} (tecla B) — cargar una partida "
            "la consume; puntuación x{mult}."
        ),
        "log_ironman": (
            "Partida Ironman: la muerte es definitiva — cargar "
            "una partida la consume, y la puntuación de esta "
            "partida vale el doble."
        ),
        "records_ironman": "Mejor Ironman",
        "records_hall_title": (
            "Salón de la Fama — héroes victoriosos (el más reciente primero):"
        ),
        "records_hall_empty": "Aún no hay victorias — el salón aguarda.",
        "summary_footer": (
            "Esc cierra; {restart} reinicia, {records} muestra las partidas."
        ),
        "summary_imbues": "Imbuidas del Santuario de la Forja",
        "summary_secrets": "Salas secretas encontradas",
        "summary_gambles": "Cofres del Apostador jugados",
        "summary_wishes": "Deseos pedidos",
        # Santuario de la Forja (elección de imbuir y registro)
        "forge_shrine_title": "Santuario de la Forja — imbue tu arma",
        "forge_shrine_arrive": (
            "¡Un Santuario de la Forja (†)! Su fuego puede imbuir "
            "tu arma con un encantamiento — por oro."
        ),
        "forge_shrine_offer": (
            "La forja ofrece {enchant} ({description}) "
            "por {cost} de oro. Tienes {gold}."
        ),
        "forge_shrine_current_none": (
            "Tu {weapon} no lleva ningún encantamiento."
        ),
        "forge_shrine_current": (
            "Tu {weapon} lleva {enchant} ({description})."
        ),
        "forge_shrine_imbue": (
            "1. Paga {cost} de oro e imbue {weapon} con {enchant}."
        ),
        "forge_shrine_replace": (
            "1. Paga {cost} de oro y sustituye {current} "
            "por {offered}."
        ),
        "forge_shrine_no_weapon": (
            "No llevas ningún arma cuerpo a cuerpo que la forja "
            "pueda imbuir."
        ),
        "forge_shrine_void": (
            "La forja no ofrece nada nuevo para tu {weapon}: "
            "ya lleva todo lo que el fuego puede darle aquí."
        ),
        "forge_shrine_decline": (
            "Esc rechaza — no se gasta nada y el santuario "
            "sigue listo."
        ),
        "forge_shrine_done": (
            "La forja imbue tu {weapon} con {enchant} "
            "por {cost} de oro. El fuego del santuario se apaga."
        ),
        "forge_shrine_poor": (
            "La forja quiere {cost} de oro; tienes {gold}. "
            "No se gasta nada."
        ),
        "forge_shrine_left": (
            "Te apartas del Santuario de la Forja. Sigue listo."
        ),
        # Cofre del Apostador (elección de la apuesta y registro)
        "gamblers_chest_title": "Cofre del Apostador — una tirada de huesos",
        "gamblers_chest_arrive": (
            "Un Cofre del Apostador (¢) tintinea con monedas. "
            "Ofrece una apuesta."
        ),
        "gamblers_chest_offer": (
            "Apuesta {stake} de oro en una tirada: el cofre puede "
            "pagar el triple, la mitad más, o devolver tu apuesta "
            "— o quedársela, y peor. Tienes {gold}."
        ),
        "gamblers_chest_play": (
            "1. Apuesta {stake} de oro y tira."
        ),
        "gamblers_chest_decline": (
            "Esc se marcha — no se gasta nada y el cofre "
            "sigue listo."
        ),
        "gamblers_chest_poor": (
            "El cofre quiere una apuesta de {stake} de oro; "
            "tienes {gold}. No se gasta nada."
        ),
        "gamblers_chest_jackpot": (
            "¡Premio mayor! El cofre se abre con {payout} de oro "
            "—¡el triple de tu apuesta de {stake}! El cofre se cierra, gastado."
        ),
        "gamblers_chest_win": (
            "El cofre hace clic y paga {payout} de oro. Tu "
            "apuesta de {stake} estuvo bien puesta. El cofre se cierra, gastado."
        ),
        "gamblers_chest_push": (
            "El cofre se encoge de hombros y devuelve tus "
            "{stake} de oro. Sin daño, sin ganancia. El cofre se cierra, gastado."
        ),
        "gamblers_chest_loss": (
            "El cofre se traga tus {stake} de oro y se cierra "
            "con un clic engreído, gastado."
        ),
        "gamblers_chest_cursed": (
            "El cofre se traga tus {stake} de oro — ¡y te "
            "maldice! Tu guardia flaquea mientras dure la "
            "maldición. El cofre se cierra, gastado."
        ),
        "gamblers_chest_left": (
            "Te alejas del Cofre del Apostador. Sigue listo."
        ),
        # Pozo de los Deseos (elección del deseo y registro)
        "wishing_well_title": "Pozo de los Deseos — una bendición segura",
        "wishing_well_arrive": (
            "Un Pozo de los Deseos (°) brilla con agua quieta. "
            "Ofrece una bendición."
        ),
        "wishing_well_offer": (
            "Arroja {cost} de oro al pozo: una bendición es "
            "segura — curación, vigor, espinas, flechas o un "
            "piso cartografiado — pero su clase es el secreto "
            "del pozo. Tienes {gold}."
        ),
        "wishing_well_wish": (
            "1. Arroja {cost} de oro y pide un deseo."
        ),
        "wishing_well_decline": (
            "Esc se aleja — no se gasta nada y el pozo "
            "sigue listo."
        ),
        "wishing_well_poor": (
            "El pozo quiere una moneda de {cost} de oro; "
            "tienes {gold}. No se gasta nada."
        ),
        "wishing_well_left": (
            "Te alejas del Pozo de los Deseos. Sigue listo."
        ),
        "wishing_well_blessing_healing": (
            "Tu moneda se hunde. Un calor sube por tu brazo: "
            "el pozo restaura {healed} de salud. El pozo se seca."
        ),
        "wishing_well_blessing_regeneration": (
            "Tu moneda se hunde. Un brillo verde se posa en "
            "tu piel: el pozo concede regeneración. El pozo se seca."
        ),
        "wishing_well_blessing_adrenaline": (
            "Tu moneda se hunde. Tu corazón martillea y el "
            "mundo se frena: el pozo concede adrenalina. El pozo se seca."
        ),
        "wishing_well_blessing_thorns": (
            "Tu moneda se hunde. Zarzas se enroscan en tu "
            "equipo: el pozo concede espinas. El pozo se seca."
        ),
        "wishing_well_blessing_arrows": (
            "Tu moneda se hunde. Un haz de {arrows} flechas "
            "sube sobre el agua, seco como un hueso. El pozo se seca."
        ),
        "wishing_well_blessing_charting": (
            "Tu moneda se hunde. El agua se aplana en un mapa "
            "de este piso, cada pasillo dibujado. El pozo se seca."
        ),
        # El Remendón (elección de quitar/cambiar encantamiento y registro)
        "tinker_title": "El Remendón — rehace el encantamiento de tu arma",
        "tinker_arrive": (
            "¡Un Remendón (¶) atiende su banco! Puede quitar o "
            "cambiar el encantamiento de tu arma — por oro."
        ),
        "tinker_current": (
            "Tu {weapon} lleva {enchant} ({description})."
        ),
        "tinker_remove": (
            "1. Paga {cost} de oro para quitar {enchant} de {weapon}."
        ),
        "tinker_reroll": (
            "2. Paga {cost} de oro para cambiar {enchant} por un "
            "encantamiento diferente."
        ),
        "tinker_reroll_void": (
            "El Remendón no conoce otro encantamiento para tu "
            "{weapon} a esta profundidad: cambiarlo solo "
            "devolvería el mismo fuego."
        ),
        "tinker_no_weapon": (
            "No llevas ningún arma cuerpo a cuerpo en la que "
            "pueda trabajar el Remendón."
        ),
        "tinker_no_enchant": (
            "Tu {weapon} no lleva ningún encantamiento: el "
            "Remendón no tiene nada que quitar ni cambiar."
        ),
        "tinker_decline": (
            "Esc rechaza — no se gasta nada y el Remendón "
            "sigue listo."
        ),
        "tinker_spent": (
            "El banco del Remendón está recogido; ya hizo su "
            "trabajo en este piso."
        ),
        "tinker_removed": (
            "El Remendón quita {enchant} de tu {weapon} "
            "por {cost} de oro. Su banco queda en silencio."
        ),
        "tinker_rerolled": (
            "El Remendón rehace tu {weapon}: {old} deja paso "
            "a {new} ({description}) por {cost} de oro. Su "
            "banco queda en silencio."
        ),
        "tinker_poor": (
            "El Remendón quiere {cost} de oro; tienes {gold}. "
            "No se gasta nada."
        ),
        "tinker_left": (
            "Te apartas del banco del Remendón. Sigue listo."
        ),
        # El Cartógrafo (elección de dibujar el piso y registro)
        "cartographer_title": "El Cartógrafo — dibuja este piso",
        "cartographer_arrive": (
            "¡Un Cartógrafo (¤) se inclina sobre su mesa de "
            "dibujo! Puede dibujar todo este piso — por oro."
        ),
        "cartographer_offer": (
            "1. Paga {cost} de oro para dibujar este piso: "
            "muros y pasillos en tu mapa, sin marcadores, y "
            "ningún enemigo se entera. Tienes {gold}."
        ),
        "cartographer_charted": (
            "Este piso ya está dibujado por completo: el "
            "Cartógrafo no tiene nada más que trazar. No se "
            "gasta nada."
        ),
        "cartographer_decline": (
            "Esc rechaza — no se gasta nada y el Cartógrafo "
            "sigue listo."
        ),
        "cartographer_spent": (
            "El mapa del Cartógrafo está enrollado; ya hizo "
            "su trabajo en este piso."
        ),
        "cartographer_done": (
            "El Cartógrafo dibuja el piso por {cost} de oro: "
            "solo muros y pasillos, y ningún enemigo se entera. "
            "Su mesa queda en silencio."
        ),
        "cartographer_poor": (
            "El Cartógrafo quiere {cost} de oro; tienes "
            "{gold}. No se gasta nada."
        ),
        "cartographer_left": (
            "Te apartas de la mesa del Cartógrafo. Sigue listo."
        ),
        # El Alquimista (elección de transmutación y registro)
        "alchemist_title": "El Alquimista — transmuta dos pociones",
        "alchemist_arrive": (
            "¡Un Alquimista (Æ) atiende su banco burbujeante! "
            "Puede transmutar dos de tus bebibles en una mezcla "
            "más fina, por una tarifa."
        ),
        "alchemist_offer": (
            "Ofrece dos bebibles — dos pociones o mezclas "
            "cualesquiera, iguales o no — más {cost} de oro, y "
            "él preparará una mezcla fina a cambio. Tienes {gold}."
        ),
        "alchemist_first": (
            "Primera ofrenda: {item}. Elige el segundo bebible: "
            "la tarifa de {cost} de oro y la mezcla se resuelven "
            "cuando lo hagas."
        ),
        "alchemist_few": (
            "Llevas menos de dos bebibles: el Alquimista "
            "necesita dos pociones o mezclas para trabajar. "
            "No se gasta nada."
        ),
        "alchemist_decline": (
            "Esc rechaza — no se gasta nada y el Alquimista "
            "sigue listo."
        ),
        "alchemist_spent": (
            "Los frascos del Alquimista están tapados y quietos; "
            "ya preparó su única transmutación en este piso."
        ),
        "alchemist_done": (
            "El Alquimista toma tu {first} y tu {second} "
            "y {cost} de oro, y el banco burbujea: ¡te entrega "
            "un {result}! Su banco queda en silencio."
        ),
        "alchemist_poor": (
            "El Alquimista quiere {cost} de oro por el trabajo; "
            "tienes {gold}. No se gasta nada."
        ),
        "alchemist_left": (
            "Te apartas del banco del Alquimista. Sigue listo."
        ),
        # La Maestra de Bestias (entrenamiento/reclutamiento)
        "beastmaster_title": (
            "La Maestra de Bestias — entrena o recluta un compañero"
        ),
        "beastmaster_arrive": (
            "¡Una Maestra de Bestias (Þ) atiende su campamento! "
            "Puede entrenar a tu compañero — o reclutar uno si "
            "viajas solo — por oro."
        ),
        "beastmaster_offer_empower": (
            "Por {cost} de oro entrenará a tu {companion} por "
            "el resto de la partida. Tienes {gold}."
        ),
        "beastmaster_train_option": "Entrena al {companion}.",
        "beastmaster_boost_sprite": (
            "Entrenamiento: su descarga hará 2 de daño en "
            "lugar de 1."
        ),
        "beastmaster_boost_pup": (
            "Entrenamiento: sus entregas también restaurarán "
            "3 de tu salud al llegar."
        ),
        "beastmaster_trained": (
            "Tu {companion} ya lleva el entrenamiento de la "
            "Maestra de Bestias. Nada más que enseñar."
        ),
        "beastmaster_offer_recruit": (
            "Viajas solo. Por {cost} de oro reclutará un "
            "compañero para que viaje contigo el resto de la "
            "partida. Tienes {gold}."
        ),
        "beastmaster_recruit_sprite": "Recluta al Espíritu del Éter.",
        "beastmaster_recruit_pup": "Recluta al Cachorro de Musgo.",
        "beastmaster_decline": (
            "Esc rechaza: no se gasta nada y la Maestra de "
            "Bestias sigue lista."
        ),
        "beastmaster_spent": (
            "El campamento de la Maestra de Bestias está en "
            "silencio; ya hizo su único servicio en este piso."
        ),
        "beastmaster_empowered": (
            "La Maestra de Bestias entrena a tu {companion} "
            "por {cost} de oro: el entrenamiento vale por el "
            "resto de la partida. Su campamento se apaga."
        ),
        "beastmaster_recruited": (
            "La Maestra de Bestias silba: ¡un {companion} se "
            "une a ti, reclutado por {cost} de oro! Su "
            "campamento se apaga."
        ),
        "beastmaster_poor": (
            "La Maestra de Bestias quiere {cost} de oro por "
            "el trabajo; tienes {gold}. No se gasta nada."
        ),
        "beastmaster_left": (
            "Te apartas del campamento de la Maestra de "
            "Bestias. Sigue lista."
        ),
        # El Joyero (retalle/tasación del amuleto)
        "jeweler_title": (
            "El Joyero — retalla o vende tu amuleto"
        ),
        "jeweler_arrive": (
            "¡Un Joyero (◊) atiende su banco! Puede retallar "
            "tu amuleto en otro distinto — o comprártelo "
            "directamente — por oro."
        ),
        "jeweler_current": (
            "Tu {amulet} lleva {summary}."
        ),
        "jeweler_offer_recut": (
            "Por {cost} de oro lo retallará en un amuleto "
            "distinto — nunca el que ya es. Tienes {gold}."
        ),
        "jeweler_recut_option": "Retalla el {amulet}.",
        "jeweler_offer_sell": (
            "O te comprará el {amulet} directamente por "
            "{value} de oro, dejando el hueco vacío."
        ),
        "jeweler_sell_option": "Vende el {amulet}.",
        "jeweler_no_amulet": (
            "No llevas amuleto: el Joyero no tiene nada "
            "que retallar ni tasar."
        ),
        "jeweler_decline": (
            "Esc rechaza: no se gasta nada y el Joyero "
            "sigue listo."
        ),
        "jeweler_spent": (
            "El banco del Joyero está quieto; ya hizo su "
            "único servicio en este piso."
        ),
        "jeweler_recut_done": (
            "El Joyero retalla tu {old} por {cost} de oro: "
            "ahora es {new} ({summary}). Su banco se apaga."
        ),
        "jeweler_sold": (
            "El Joyero compra tu {amulet} por {value} de "
            "oro. El hueco queda vacío. Su banco se apaga."
        ),
        "jeweler_poor": (
            "El Joyero quiere {cost} de oro por el trabajo; "
            "tienes {gold}. No se gasta nada."
        ),
        "jeweler_left": (
            "Te apartas del banco del Joyero. Sigue listo."
        ),
        # Recompra del mercader (modo de venta)
        "shop_switch_to_sell": (
            "Pulsa {key} para vender tus suministros."
        ),
        "shop_switch_to_buy": "Pulsa {key} para volver a comprar.",
        "shop_sell_title": (
            "Mercader — vender suministros (tienes {gold} de oro)"
        ),
        "shop_sell_hint": (
            "Vender es gratis; pulsa un número para vender uno."
        ),
        "shop_sell_empty": (
            "No llevas nada que el mercader recompre."
        ),
        "shop_sell_entry": (
            "{index}. {name} — se vende por {price} de oro "
            "(llevas {count})"
        ),
        "shop_sold": (
            "Vendes un {name} por {price} de oro. "
            "(Ahora tienes {gold} de oro.)"
        ),
        "shop_sell_too_far": (
            "Estás demasiado lejos del mercader para vender."
        ),
        "target_line": (
            "OBJETIVO: {name} — {tiles} casillas, PV {hp}/{max_hp}   "
            "{target} alternar   {shoot} disparar   {stun} aturd.   "
            "{frost} escarcha   {cancel} cancelar"
        ),
        "boss_line": (
            "JEFE: {name} — PV {hp}/{max_hp}. "
            "Escaleras bloqueadas hasta que el jefe caiga."
        ),
        "target_hint": (
            "{target}: elige un objetivo   {shoot}: disparo rápido   "
            "{stun}: bomba aturdidora   {frost}: bomba de escarcha"
        ),
        "enemy_singular": "enemigo",
        "enemy_plural": "enemigos",
        "a11y.animation_fast": "rápida",
        "a11y.animation_normal": "normal",
        "a11y.animation_slow": "lenta",
        "a11y.animation_speed": "Velocidad de animación: {label}",
        "a11y.high_contrast": "Contraste alto",
        "a11y.large_text": "Texto grande",
        "a11y.log_exported": "Registro exportado para lectores de pantalla.",
        "a11y.reduced_motion": "Movimiento reducido",
        "ability.cooldown": "recarga {turns}",
        "ability.dash": "Embestida",
        "ability.dash_aim": "Embestida: elige una dirección.",
        "ability.dash_cancelled": "Embestida cancelada.",
        "ability.dash_help": "{key} {name} avanza 2 casillas (recarga {cooldown}).",
        "ability.not_ready": "{name} aún no está listo.",
        "ability.ready": "listo",
        "ability.whirlwind": "Torbellino",
        "ability.whirlwind_help": (
            "{key} {name} golpea a los enemigos adyacentes (recarga {cooldown})."
        ),
        "affix.armored": "Blindado",
        "affix.barbed": "Con púas",
        "affix.explosive": "Explosivo",
        "affix.regenerating": "Regenerante",
        "affix.swift": "Veloz",
        "affix.thorns": "Espinoso",
        "affix.vampiric": "Vampírico",
        "boss.fallen": "{name} ha caído. El sello se rompe.",
        "boss.enrage": (
            "{name} entra en furia! Sus golpes se vuelven más pesados "
            "(+2 de ataque) y su piel se endurece (+1 de defensa)."
        ),
        "boss.sealed": "Las escaleras están bloqueadas.",
        "boss.warning": (
            "Aviso: {name} guarda las escaleras en este piso. Las escaleras "
            "quedan bloqueadas hasta que el jefe caiga."
        ),
        "class.choose": "Elige clase",
        "class.paladin": "Paladín",
        "class.paladin.desc": "Guardián blindado; égida por piso.",
        "class.paladin.trait": (
            "égida: 5 de escudo/piso, +1 cada 5 profundidades"
        ),
        "class.pyromancer": "Piromante",
        "class.pyromancer.desc": "Arquero de brasas frágil; mochila más profunda.",
        "class.pyromancer.trait": "flechas de brasa +{bonus} de daño de arco",
        "class.ranger": "Explorador",
        "class.ranger.desc": (
            "Especialista en arco; puntería certera, largo alcance."
        ),
        "class.ranger.trait": (
            "puntería certera: +1 de daño de arco, +1 de alcance de arco"
        ),
        "class.shadow": "Sombra",
        "class.shadow.desc": "Asesino frágil; inicio con parpadeo, primer golpe.",
        "class.shadow.trait": "primer golpe +3 cuerpo a cuerpo una vez por piso",
        "class.stormcaller": "Invocador de Rayos",
        "class.stormcaller.desc": "Duelista del rayo; sus muertes lanzan arcos.",
        "class.stormcaller.trait": "las muertes lanzan un arco de mitad de daño a 2 casillas",
        "class.wanderer": "Errante",
        "class.wanderer.desc": "Explorador equilibrado; el héroe clásico.",
        "class.wanderer.trait": "equilibrado, sin bonificación de rasgo",
        "class.warden": "Guardián",
        "class.warden.desc": "Guardián con armadura; golpes más suaves, menos flechas.",
        "class.warden.trait": "+{bonus} PV al bajar",
        "count.arrows.one": "{count} flecha",
        "count.arrows.other": "{count} flechas",
        "count.enemies.one": "{count} enemigo",
        "count.enemies.other": "{count} enemigos",
        "count.floors.one": "{count} piso",
        "count.floors.other": "{count} pisos",
        "count.keys.one": "{count} llave de latón",
        "count.keys.other": "{count} llaves de latón",
        "count.kills.one": "{count} enemigo derrotado",
        "count.kills.other": "{count} enemigos derrotados",
        "count.lessons.one": "{count} lección",
        "count.lessons.other": "{count} lecciones",
        "count.potions.one": "{count} poción",
        "count.potions.other": "{count} pociones",
        "count.turns.one": "{count} turno",
        "count.turns.other": "{count} turnos",
        "end.defeat": "Has muerto",
        "end.depth_reached": "Profundidad alcanzada: {depth}",
        "end.new_best": "¡Nueva mejor partida!",
        "end.press_restart": "Pulsa R para jugar otra vez.",
        "end.victory": "Victoria",
        "event.blood_moon.announcement": (
            "Una luna de sangre se alza — tus enemigos se mueven "
            "más rápido y llevan los bolsillos más llenos."
        ),
        "event.blood_moon.name": "Luna de Sangre",
        "event.darkness.announcement": (
            "La oscuridad se acumula aquí — tu vista llega menos lejos."
        ),
        "event.darkness.name": "Oscuridad",
        "event.haunted.announcement": (
            "Un silencio embrujado — las élites con estrella acechan este piso."
        ),
        "event.haunted.name": "Embrujado",
        "event.quiet.announcement": (
            "Un silencio antinatural — menos enemigos se mueven en este piso."
        ),
        "event.quiet.name": "Silencio",
        "event.rich_veins.announcement": (
            "Vetas ricas brillan en las paredes — hay botín extra en este piso."
        ),
        "event.rich_veins.name": "Vetas Ricas",
        "tutorial.attack": "Choca con el muñeco de entrenamiento para atacarlo cuerpo a cuerpo.",
        "tutorial.bow": (
            "Pulsa {shoot} para disparar al muñeco lejano ({target} apunta primero)."
        ),
        "tutorial.complete": "Tutorial completado — buena suerte ahí abajo.",
        "tutorial.descend": (
            "Ponte sobre las escaleras (>) y pulsa {descend} para bajar."
        ),
        "tutorial.lesson": "Lección {step}/{total}: {prompt}",
        "tutorial.move": "Muévete con {keys} — una casilla por turno.",
        "tutorial.potion": (
            "Estás herido — pulsa {heal} para beber una poción de salud."
        ),
        "tutorial.skipped": "Tutorial saltado.",
        "tutorial.welcome": (
            "Bienvenido a Aetherfall — una sala de entrenamiento segura. Cinco "
            "lecciones cortas y luego la mazmorra de verdad. Esc salta. {seed}."
        ),
    },
}

# Human-readable names for the menu/settings line.
LANGUAGE_LABELS = {"en": "English", "pt": "Português", "es": "Español"}


def normalize_language(value: object) -> str:
    """Canonical language code; unknown/missing means English.

    Accepts regional spellings (``pt-BR``, ``en_US``) so a saved
    preference or CLI value from elsewhere still resolves.
    """
    if isinstance(value, str):
        code = value.strip().lower().replace("_", "-").split("-")[0]
        if code in LANGUAGES:
            return code
    return DEFAULT_LANGUAGE


def translate(language: object, _key: object = None, **values: object) -> str:
    """Look up a key, falling back to English, then to the key.

    Two call orders are supported, one per i18n wave:
    ``translate(lang, key)`` (wave 1, used via ``Game.t``) and
    ``translate(key, lang)`` (wave 2). The order is resolved by
    which argument is a known string key: a known key in second
    place means wave-1 order, a known key in first place means
    wave-2 order, and when neither is a known key a canonical
    language code in first place means wave-1 order. ``values``
    fill ``{name}`` placeholders; a missing placeholder value
    leaves the template untouched rather than raising, so a
    translation bug degrades to odd text, never a crash.
    """
    english = STRINGS[DEFAULT_LANGUAGE]
    if _key is None:
        language, _key = _key, language
    elif isinstance(_key, str) and _key in english and not (
        isinstance(language, str) and language in english
    ):
        pass  # wave-1 order: (language, key)
    elif isinstance(language, str) and language in english:
        language, _key = _key, language  # wave-2 order: (key, lang)
    elif not (
        isinstance(language, str) and language in LANGUAGES
    ):
        language, _key = _key, language  # unknown key, wave-2 order
    lang = normalize_language(language)
    # The swap logic above resolves the dual call orders; by here
    # ``_key`` is the string key (non-string keys simply miss and
    # fall back to themselves, as before).
    key = cast(str, _key)
    template = STRINGS[lang].get(key)
    if template is None:
        template = STRINGS[DEFAULT_LANGUAGE].get(key, key)
    if not values:
        return template
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError):
        return template


def plural_category(lang: object, count: object) -> str:
    """Cardinal plural category (``one``/``other``) for ``count``.

    English: ``one`` only at exactly 1. pt-BR: ``one`` at 0 and 1
    (gettext ``plural=(n > 1)``). Spanish follows the English rule
    (``one`` only at exactly 1). Junk/negative counts are
    ``other``, matching how a UI would label them.
    """
    if isinstance(count, bool) or not isinstance(count, (int, float)):
        return "other"
    if normalize_language(lang) == "pt":
        return "one" if 0 <= count <= 1 else "other"
    return "one" if count == 1 else "other"


def format_count(lang: object, count: int) -> str:
    """``count`` with the locale thousands separator (1,234/1.234)."""
    text = f"{count:,}"
    if normalize_language(lang) in ("pt", "es"):
        text = text.replace(",", ".")
    return text


def translate_plural(
    key: str, lang: object, count: int, **fields: object
) -> str:
    """Pluralized phrase: ``key.one``/``key.other`` + formatted count."""
    category = plural_category(lang, count)
    fields.setdefault("count", format_count(lang, count))
    return translate(f"{key}.{category}", lang, **fields)


def coverage(language: str) -> float:
    """Fraction of English keys translated in ``language`` (0..1)."""
    lang = normalize_language(language)
    english = STRINGS[DEFAULT_LANGUAGE]
    if not english:
        return 1.0
    done = sum(1 for key in english if key in STRINGS[lang])
    return done / len(english)
