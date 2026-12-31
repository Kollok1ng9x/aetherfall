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

LANGUAGES = ("en", "pt")
DEFAULT_LANGUAGE = "en"

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # Shared labels / toggles
        "on": "on",
        "off": "off",
        "on_f": "on",
        "off_f": "off",
        "or_word": "or",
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
        "pref_save_failed": " (Could not save the preference.)",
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
        # HUD
        "hud_level": "Level {level}",
        "hud_seed": "Seed {seed}",
        "hud_daily_seed": "Daily seed {seed}",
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
            "still spring — walk around them."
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
        # Opening log
        "log_opening": (
            "You descend into Aetherfall — the {biome}. {tagline} "
            "Difficulty: {difficulty}. {seed}."
        ),
        "log_daily": (
            "Daily run: today's date is the seed (YYYYMMDD), "
            "so everyone gets this dungeon today."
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
        "affix.explosive": "Explosive",
        "affix.swift": "Swift",
        "affix.thorns": "Thorned",
        "affix.vampiric": "Vampiric",
        "boss.fallen": "{name} has fallen. The seal breaks.",
        "boss.sealed": "The stairs are sealed.",
        "boss.warning": (
            "Warning: {name} guards the stairs on this level. The stairs "
            "stay sealed until the boss falls."
        ),
        "class.choose": "Choose class",
        "class.pyromancer": "Pyromancer",
        "class.pyromancer.desc": "Fragile ember archer; deeper pack.",
        "class.pyromancer.trait": "ember arrows +{bonus} bow damage",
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
        "pref_save_failed": " (Não foi possível salvar a preferência.)",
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
        "hud_level": "Nv. {level}",
        "hud_seed": "Sem. {seed}",
        "hud_daily_seed": "Diária {seed}",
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
            "reveladas ainda disparam — contorne."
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
        "log_opening": (
            "Você desce em Aetherfall — {biome}. {tagline} "
            "Dificuldade: {difficulty}. {seed}."
        ),
        "log_daily": (
            "Partida diária: a data de hoje é a semente (AAAAMMDD), "
            "então todos pegam esta masmorra hoje."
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
        "affix.explosive": "Explosivo",
        "affix.swift": "Veloz",
        "affix.thorns": "Espinhoso",
        "affix.vampiric": "Vampírico",
        "boss.fallen": "{name} caiu. O selo se rompe.",
        "boss.sealed": "A escada está selada.",
        "boss.warning": (
            "Aviso: {name} guarda a escada neste nível. A escada fica "
            "selada até o chefe cair."
        ),
        "class.choose": "Escolha a classe",
        "class.pyromancer": "Piromante",
        "class.pyromancer.desc": "Arqueiro de brasas frágil; mochila maior.",
        "class.pyromancer.trait": "flechas de brasa +{bonus} de dano de arco",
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
}

# Human-readable names for the menu/settings line.
LANGUAGE_LABELS = {"en": "English", "pt": "Português"}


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
    (gettext ``plural=(n > 1)``). Junk/negative counts are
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
    if normalize_language(lang) == "pt":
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
