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
windowed display. It also carries the UI text scale
(``ui_scale``: 100/125/150, press **F7** or launch with
``--ui-scale``; see ``core/ui_scale.py``).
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
from aetherfall.core.save_slots import normalize_save_slot
from aetherfall.core.ui_scale import normalize_ui_scale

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
    # Warm tan: browner/darker than every other enemy color; the
    # domed shell + thorn spikes and T glyph carry the rest.
    "thornback_beetle": (190, 150, 90),
    "aether_warden": _REDDISH_PURPLE,
    # Deep vermillion: darker and redder than the cultist's
    # vermillion and the imp's orange; the bulky horned silhouette,
    # P glyph, and BOSS label carry the rest.
    "pyre_tyrant": (205, 55, 25),
    # Deep teal-green / brass / violet: separated by brightness from
    # the slime's pale teal, the imp's orange, and the bat's sky
    # blue; silhouettes + M/B/R glyphs carry the rest.
    "murk_splitter": (0, 150, 110),
    "bulwark_knight": (190, 160, 90),
    "rift_caller": (160, 110, 240),
    # Deep ice blue: darker and bluer than the wraith's pale frost,
    # brighter than the golem's blue; the crowned silhouette, R
    # glyph, and BOSS label carry the rest.
    "frost_revenant": (110, 190, 255),
    # Muted indigo: darker and greyer than the rift caller's bright
    # violet and the warden's reddish purple; the hooded silhouette,
    # G glyph, and BOSS label carry the rest.
    "gloom_herald": (130, 120, 215),
    # Burnt amber: darker and browner than the imp's Okabe–Ito
    # orange and the tyrant's deep vermillion; the brazier-crowned
    # silhouette, E glyph, and BOSS label carry the rest.
    "embermancer": (200, 120, 20),

    # Amber-brown: the chest it pretends to be; fangs and the M
    # glyph carry the rest.
    "mimic": (190, 140, 60),

    # Pale lavender: lighter and greyer than the warden's reddish
    # purple and the bat's sky blue; the crowned silhouette, N
    # glyph, and BOSS label carry the rest.
    "null_sovereign": (190, 180, 230),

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
    "haste_draught": (120, 230, 255),
    "stone_skin_elixir": (170, 165, 150),
    "reveal_scroll": (255, 240, 170),
    # Chart blue: cooler and deeper than the reveal scroll's pale
    # yellow and the frost bomb's near-white blue.
    "mapping_scroll": (100, 160, 255),
    "poison_arrows": (150, 220, 0),
    # Bare steel: a pale blue-grey kept clear of the mapping
    # scroll's chart blue and the smoke bomb's neutral grey.
    "throwing_knives": (205, 210, 220),
    "ward_charm": (200, 200, 255),
    "hearty_feast": (230, 160, 90),
    # Hot rose: the stimulant's rush, kept clear of the haste
    # draught's pale cyan and regeneration's sky blue (the kind
    # fallback it would otherwise share).
    "adrenaline_draught": (255, 80, 130),
    # Briar olive: a darker, yellower green than the poison
    # arrows' bright lime, kept clear of the sky-blue kind
    # fallback it would otherwise share with regeneration.
    "briar_draught": (120, 170, 30),

    # Bluish green: distinct from health vermillion, regen sky
    # blue, and elixir yellow; the vial + cross glyph carry the rest.
    "antidote": (0, 190, 140),


    # Crafted variants: each keeps a hue no plain consumable uses
    # (sunblood green-gold, tempest pale storm blue, vanishing
    # violet-pink, dense smoke darker than plain smoke).
    "sunblood_tonic": (0, 200, 140),
    "tempest_bomb": (140, 200, 255),
    "vanishing_scroll": (255, 140, 220),
    "dense_smoke_bomb": (110, 115, 130),

}
_COLORBLIND_ITEM_KINDS: dict[str, Color] = {
    "potion": _VERMILLION,
    "scroll": _REDDISH_PURPLE,
    "smoke": (165, 165, 175),
    "consumable": _SKY_BLUE,
    "key": (200, 170, 60),
    "bomb": _WHITE,
    "ammo": (190, 150, 100),
    "armor": _BLUE,
    "melee_weapon": (140, 200, 255),
    "weapon": _BLUISH_GREEN,
    "relic": _ORANGE,
    # Pink: distinct from every other kind color here (the hero
    # owns yellow); the pendant silhouette and "Q" glyph carry
    # the rest.
    "amulet": (240, 140, 190),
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
    # Orange: distinct from healing bluish green and ward sky
    # blue (and from trap orange only by context — shrines are
    # never traps); the anvil silhouette, dagger glyph, and anvil
    # minimap marker carry the rest.
    "forge_shrine": _ORANGE,
    # Yellow: distinct from healing/ward hues; the idol silhouette,
    # omega glyph, and pentagon minimap marker carry the rest.
    "god_shrine": _YELLOW,
}
_COLORBLIND_STATUSES: dict[str, Color] = {
    "poison": _BLUISH_GREEN,
    "regeneration": _SKY_BLUE,
    "stun": _YELLOW,
    "frozen": _SKY_BLUE,
    "venom": (150, 220, 0),
    # The rush and its crash: hot rose while adrenal, a dull
    # grey-rose while fatigued — brightness separates them even
    # where hue does not.
    "adrenaline": (255, 80, 130),
    "fatigue": (150, 110, 120),
    # The draught's olive, so the status pip matches its source.
    "thorns": (120, 170, 30),
    # Void violet for the Voidbrand's weaken.
    "weakened": (170, 130, 220),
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
    "frost_revenant": (0, 255, 255),
    "gloom_herald": (150, 130, 255),
    "embermancer": (255, 140, 0),
    "null_sovereign": (255, 255, 128),

    "thornback_beetle": (255, 215, 0),
    "murk_splitter": (0, 220, 160),
    "bulwark_knight": (255, 190, 90),
    "rift_caller": (190, 120, 255),

    "mimic": (255, 180, 0),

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
    "haste_draught": (0, 255, 255),
    "stone_skin_elixir": (220, 220, 220),
    "reveal_scroll": (255, 255, 0),
    "mapping_scroll": (160, 200, 255),
    "throwing_knives": (235, 235, 245),
    "poison_arrows": (173, 255, 47),
    "ward_charm": (200, 200, 255),
    "hearty_feast": (255, 165, 0),
    "adrenaline_draught": (255, 80, 130),
    "briar_draught": (100, 255, 120),

    "sunblood_tonic": (0, 255, 170),
    "tempest_bomb": (140, 220, 255),
    "vanishing_scroll": (255, 140, 255),
    "dense_smoke_bomb": (160, 160, 175),

}
_HIGH_CONTRAST_ITEM_KINDS: dict[str, Color] = {
    "potion": (255, 0, 0),
    "scroll": (255, 0, 255),
    "smoke": (220, 220, 220),
    "consumable": (0, 255, 255),
    "key": (255, 215, 0),
    "bomb": (255, 255, 255),
    "ammo": (255, 190, 100),
    "armor": (65, 105, 255),
    "melee_weapon": (127, 212, 255),
    "weapon": (0, 255, 128),
    "relic": (255, 170, 0),
    "amulet": (255, 105, 180),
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
    "forge_shrine": (255, 128, 0),
    "god_shrine": (255, 215, 0),
}
_HIGH_CONTRAST_STATUSES: dict[str, Color] = {
    "poison": (0, 255, 128),
    "venom": (173, 255, 47),
    "regeneration": (0, 191, 255),
    "stun": (255, 255, 0),
    "frozen": (173, 216, 255),
    "adrenaline": (255, 80, 130),
    "fatigue": (190, 130, 140),
    "thorns": (100, 255, 120),
    "weakened": (200, 120, 255),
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
        "minimap_forge_shrine": (255, 150, 70),
        "chest": (255, 190, 70),
        # Violet for the gambler's chest: no other board feature
        # wears it, and the coin emblem + ¢ glyph carry the rest.
        "gamblers_chest": (190, 90, 230),
        # Water blue for the wishing well: the ° glyph and the
        # stone ring carry the rest of its identity.
        "wishing_well": (70, 170, 225),
        "minimap_wishing_well": (70, 170, 225),
        "minimap_chest": (255, 200, 80),
        "xp": (170, 120, 255),
        "feature_moss": (90, 220, 120),
        "feature_vent": (255, 90, 40),
        "feature_ice": (170, 230, 255),
        "feature_rift": (200, 140, 255),
        "minimap_feature": (140, 230, 200),

        "secret_door": (200, 170, 110),
        "minimap_secret": (255, 205, 110),


        "forge": (255, 140, 60),
        "minimap_forge": (255, 140, 60),


        "merchant": (245, 205, 80),
        "minimap_merchant": (245, 205, 80),

        # Copper tan for the tinker, darker and browner than the
        # merchant's gold; the bench silhouette, ¶ glyph, and
        # hammer minimap marker carry the meaning.
        "tinker": (215, 155, 95),
        "minimap_tinker": (215, 155, 95),

        # Sage green for the cartographer, a mapmaker's ink-pot
        # green worn by no other board feature; the drafting
        # table silhouette, ¤ glyph, and compass minimap marker
        # carry the meaning.
        "cartographer": (140, 195, 110),
        "minimap_cartographer": (140, 195, 110),

        # Violet for the alchemist, a potion-brew purple worn by
        # no other board feature; the bench silhouette, Æ glyph,
        # and flask minimap marker carry the meaning.
        "alchemist": (178, 120, 230),
        "minimap_alchemist": (178, 120, 230),

        # Russet for the beastmaster, a beast-tamer's worn
        # leather brown-orange worn by no other board feature;
        # the camp silhouette, Þ glyph, and claw minimap marker
        # carry the meaning.
        "beastmaster": (198, 102, 55),
        "minimap_beastmaster": (198, 102, 55),

        # Ruby pink for the jeweler, a cut gem's red-pink worn
        # by no other board feature; the bench silhouette, ◊
        # glyph, and gem minimap marker carry the meaning.
        "jeweler": (232, 84, 130),
        "minimap_jeweler": (232, 84, 130),


        # Teal for the portal pair: no other board feature
        # wears it, and the Θ glyph + ring silhouette carry
        # the rest. Both gates share the one color — the pair
        # reads as a pair.
        "portal": (64, 224, 208),
        "minimap_portal": (64, 224, 208),

        "campfire": (255, 150, 60),
        "minimap_campfire": (255, 150, 60),


        "minimap_god_shrine": (240, 200, 90),


        "npc": (170, 240, 220),
        "minimap_npc": (170, 240, 220),

        "seasonal": (255, 210, 90),
        "seasonal_secondary": (245, 245, 255),
        "minimap_seasonal": (255, 210, 90),
        "minimap_seasonal_spent": (130, 130, 140),
        # The font's own sky blue, as on the board; the basin
        # silhouette carries the meaning, never the color alone.
        "minimap_aether_font": (140, 220, 255),
        "companion": (175, 155, 255),
        # Mossy green for the pup; its four-legged silhouette
        # carries the meaning, never the color alone.
        "companion_pup": (130, 205, 110),
        # Bounty mark: a hot orange, distinct from elite gold and
        # boss magenta; the crosshair carries the meaning.
        "bounty": (255, 110, 50),
        "minimap_bounty": (255, 110, 50),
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
        "minimap_forge_shrine": _ORANGE,
        "chest": _ORANGE,
        # Reddish purple (the Okabe-Ito violet): distinct from
        # the orange chest; the coin emblem carries the rest.
        "gamblers_chest": _REDDISH_PURPLE,
        "wishing_well": _BLUE,
        "minimap_wishing_well": _BLUE,
        "minimap_chest": _YELLOW,
        "xp": _REDDISH_PURPLE,
        # Biome-mechanic terrain: Okabe-Ito hues, but the shapes
        # (+ clumps, ! vent plate, slide chevrons, rift diamond)
        # and text warnings carry the meaning without color.
        "feature_moss": _BLUISH_GREEN,
        "feature_vent": _VERMILLION,
        "feature_ice": _SKY_BLUE,
        "feature_rift": _REDDISH_PURPLE,
        "minimap_feature": _BLUISH_GREEN,

        "secret_door": _ORANGE,
        "minimap_secret": _ORANGE,


        "forge": _ORANGE,
        "minimap_forge": _ORANGE,
        # Orange: distinct from hero yellow, shrine bluish green,
        # ward sky blue, and boss reddish purple; the stall
        # silhouette, $ glyph, and minimap coin carry the rest.
        "merchant": _ORANGE,
        "minimap_merchant": _ORANGE,

        # Blue for the tinker: distinct from the ward's sky blue
        # by depth, and from the merchant/forge oranges; the bench
        # silhouette, ¶ glyph, and hammer marker carry the rest.
        "tinker": _BLUE,
        "minimap_tinker": _BLUE,

        # Bluish green for the cartographer: distinct from the
        # merchant/forge oranges and the tinker's deeper blue;
        # the drafting table silhouette, ¤ glyph, and compass
        # marker carry the rest.
        "cartographer": _BLUISH_GREEN,
        "minimap_cartographer": _BLUISH_GREEN,

        # Reddish purple for the alchemist (the Okabe-Ito
        # violet): the bench silhouette, Æ glyph, and flask
        # marker carry the rest.
        "alchemist": _REDDISH_PURPLE,
        "minimap_alchemist": _REDDISH_PURPLE,

        # Vermillion for the beastmaster (the Okabe-Ito
        # orange-red): the camp silhouette, Þ glyph, and claw
        # marker carry the rest.
        "beastmaster": _VERMILLION,
        "minimap_beastmaster": _VERMILLION,

        # Sky blue for the jeweler (a sapphire in the Okabe-Ito
        # set): the bench silhouette, ◊ glyph, and gem marker
        # carry the rest.
        "jeweler": _SKY_BLUE,
        "minimap_jeweler": _SKY_BLUE,


        # Sky blue for the portal pair; the Θ glyph and the
        # hourglass minimap silhouette (nothing like the ward
        # shrine's triangle) carry the meaning. Both gates
        # share the one color — the pair reads as a pair.
        "portal": _SKY_BLUE,
        "minimap_portal": _SKY_BLUE,

        # Orange: warm like fire, distinct from shrine green/blue;
        # flame silhouette + c glyph + pentagon marker carry it too.
        "campfire": _ORANGE,
        "minimap_campfire": _ORANGE,


        "minimap_god_shrine": _YELLOW,


        "npc": _BLUISH_GREEN,
        "minimap_npc": _BLUISH_GREEN,

        # Sky blue + orange: bright against the dark panel and
        # distinct from shrine green / trap orange by the pentagon
        # silhouette and glyph, never by color alone.
        "seasonal": _SKY_BLUE,
        "seasonal_secondary": _ORANGE,
        "minimap_seasonal": _SKY_BLUE,
        "minimap_seasonal_spent": (150, 150, 160),
        "minimap_aether_font": _SKY_BLUE,
        "companion": _SKY_BLUE,
        "companion_pup": _BLUISH_GREEN,
        # Vermillion: distinct from hero yellow, boss reddish
        # purple, and font sky blue; the crosshair carries it.
        "bounty": _VERMILLION,
        "minimap_bounty": _VERMILLION,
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
        "minimap_forge_shrine": (255, 128, 0),
        "chest": (255, 165, 0),
        "gamblers_chest": (255, 0, 255),
        "wishing_well": (0, 191, 255),
        "minimap_wishing_well": (0, 191, 255),
        "minimap_chest": (255, 215, 0),
        "xp": (255, 0, 255),
        "feature_moss": (0, 255, 128),
        "feature_vent": (255, 0, 0),
        "feature_ice": (0, 255, 255),
        "feature_rift": (255, 0, 255),
        "minimap_feature": (0, 255, 128),
        "secret_door": (255, 215, 0),
        "minimap_secret": (255, 215, 0),


        "forge": (255, 165, 0),
        "minimap_forge": (255, 165, 0),


        # Orange: distinct from hero yellow, shrine bluish green,
        # ward sky blue, and boss reddish purple; the stall
        # silhouette, $ glyph, and minimap coin carry the rest.
        "merchant": _ORANGE,
        "minimap_merchant": _ORANGE,

        # Bright steel blue for the tinker; the bench silhouette,
        # ¶ glyph, and hammer marker carry the meaning.
        "tinker": (100, 200, 255),
        "minimap_tinker": (100, 200, 255),

        # Bright chartreuse for the cartographer; the drafting
        # table silhouette, ¤ glyph, and compass marker carry
        # the meaning.
        "cartographer": (170, 255, 90),
        "minimap_cartographer": (170, 255, 90),

        # Bright magenta for the alchemist; the bench
        # silhouette, Æ glyph, and flask marker carry the
        # meaning.
        "alchemist": (255, 110, 255),
        "minimap_alchemist": (255, 110, 255),

        # Bright amber for the beastmaster; the camp
        # silhouette, Þ glyph, and claw marker carry the
        # meaning.
        "beastmaster": (255, 170, 60),
        "minimap_beastmaster": (255, 170, 60),

        # Hot pink-red for the jeweler; the bench silhouette,
        # ◊ glyph, and gem marker carry the meaning.
        "jeweler": (255, 90, 140),
        "minimap_jeweler": (255, 90, 140),


        # Cyan for the portal pair; the Θ glyph and hourglass
        # marker carry the meaning. Both gates share it.
        "portal": (0, 255, 255),
        "minimap_portal": (0, 255, 255),

        "campfire": (255, 140, 0),
        "minimap_campfire": (255, 140, 0),


        "minimap_god_shrine": (255, 215, 0),


        "npc": (0, 255, 255),
        "minimap_npc": (0, 255, 255),

        "seasonal": (255, 255, 0),
        "seasonal_secondary": (0, 255, 255),
        "minimap_seasonal": (255, 255, 0),
        "minimap_seasonal_spent": (190, 190, 190),
        "minimap_aether_font": (0, 255, 255),
        "companion": (0, 255, 255),
        "companion_pup": (0, 255, 0),
        "bounty": (255, 69, 0),
        "minimap_bounty": (255, 69, 0),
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
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_settings(updates: dict, path: Path | None) -> bool:
    """Merge ``updates`` into the settings file atomically.

    Other keys already in the file are preserved, so palette,
    large-text, mute, fullscreen, lighting, reduced-motion, and
    UI-scale preferences share one file.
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


def load_chromatic_flash_preference(path: Path | None = None) -> bool:
    """Saved chromatic-flash flag; missing/corrupt means on.

    Only an explicit ``false`` turns the F8 hit-flash option
    off, so older settings files get the effect (intensity and
    reduced motion still gate it at draw time).
    """
    return _load_settings(path).get("chromatic_flash") is not False


def save_chromatic_flash_preference(
    chromatic_flash: bool, path: Path | None = None
) -> bool:
    """Persist the chromatic-flash flag atomically; False if failed."""
    return _save_settings(
        {"chromatic_flash": bool(chromatic_flash)}, path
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
    """Saved lore language (``en``/``pt``/``es``); corrupt: English."""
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


def load_music_preference(path: Path | None = None) -> bool:
    """Saved ambient-music flag; missing/corrupt settings mean on.

    Only an explicit ``false`` turns it off, so settings files from
    before the music existed (no ``music`` key) get the loops.
    """
    return _load_settings(path).get("music") is not False


def save_music_preference(music: bool, path: Path | None = None) -> bool:
    """Persist the ambient-music flag atomically; False if write failed."""
    return _save_settings({"music": bool(music)}, path)


def load_dynamic_music_preference(path: Path | None = None) -> bool:
    """Saved dynamic-music flag; missing/corrupt settings mean on.

    Only an explicit ``false`` pins the reactive layers to their
    calm mix, so settings files from before the toggle existed
    (no ``dynamic_music`` key) keep the score that follows the
    fight (see ``core/music.py``).
    """
    return _load_settings(path).get("dynamic_music") is not False


def save_dynamic_music_preference(
    enabled: bool, path: Path | None = None
) -> bool:
    """Persist the dynamic-music flag atomically; False on failure."""
    return _save_settings({"dynamic_music": bool(enabled)}, path)


def normalize_music_volume(value: object) -> int:
    """A music volume percent in [0, 100]; junk means the default 35."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 35
    return max(0, min(100, int(value)))


def load_music_volume_preference(path: Path | None = None) -> int:
    """Saved music volume percent; missing/corrupt means 35."""
    return normalize_music_volume(_load_settings(path).get("music_volume"))


def save_music_volume_preference(
    volume: int, path: Path | None = None
) -> bool:
    """Persist the music volume percent; False if the write failed."""
    return _save_settings(
        {"music_volume": normalize_music_volume(volume)}, path
    )


def load_speedrun_preference(path: Path | None = None) -> bool:
    """Saved speedrun-timer flag; missing/corrupt means off (opt-in)."""
    return _load_settings(path).get("speedrun") is True


def save_speedrun_preference(
    enabled: bool, path: Path | None = None
) -> bool:
    """Persist the speedrun flag atomically; False if write failed."""
    return _save_settings({"speedrun": bool(enabled)}, path)

def load_seasonal_events_preference(path: Path | None = None) -> bool:
    """Saved seasonal-events flag; missing/corrupt means on.

    Only an explicit ``false`` turns festival dressing and the
    seasonal offering off, so older settings files get the
    festivals when their windows arrive (see core/seasonal.py).
    """
    return _load_settings(path).get("seasonal_events") is not False


def save_seasonal_events_preference(
    enabled: bool, path: Path | None = None
) -> bool:
    """Persist the seasonal-events flag; False if the write failed."""
    return _save_settings({"seasonal_events": bool(enabled)}, path)
def load_companion_preference(path: Path | None = None) -> bool:
    """Saved companion flag; missing/corrupt settings mean on.

    Only an explicit ``false`` dismisses the aether sprite, so
    settings files from before the companion existed get it.
    """
    return _load_settings(path).get("companion") is not False


def save_companion_preference(
    companion: bool, path: Path | None = None
) -> bool:
    """Persist the companion flag atomically; False if write failed."""
    return _save_settings({"companion": bool(companion)}, path)


def load_companion_kind_preference(path: Path | None = None) -> str:
    """Saved companion kind; missing/corrupt settings mean sprite.

    Only the known kinds are honoured, so settings files from
    before the moss pup existed — or with a hand-edited value —
    get the aether sprite, exactly as those runs always played.
    """
    value = _load_settings(path).get("companion_kind")
    return value if value in ("sprite", "pup") else "sprite"


def save_companion_kind_preference(
    kind: str, path: Path | None = None
) -> bool:
    """Persist the companion kind atomically; False if write failed."""
    return _save_settings(
        {"companion_kind": kind if kind in ("sprite", "pup") else "sprite"},
        path,
    )



def load_text_spacing_preference(path: Path | None = None) -> bool:
    """Saved dyslexia-friendly text-spacing flag; corrupt means off."""
    return _load_settings(path).get("text_spacing") is True


def save_text_spacing_preference(
    text_spacing: bool, path: Path | None = None
) -> bool:
    """Persist the text-spacing flag atomically; False if write failed."""
    return _save_settings({"text_spacing": bool(text_spacing)}, path)


def load_ui_scale_preference(path: Path | None = None) -> int:
    """Saved UI text scale; missing/corrupt settings mean 100%."""
    return normalize_ui_scale(_load_settings(path).get("ui_scale"))


def save_ui_scale_preference(scale: int, path: Path | None = None) -> bool:
    """Persist the UI text scale atomically; False if write failed."""
    return _save_settings({"ui_scale": normalize_ui_scale(scale)}, path)


def load_hint_preferences(path: Path | None = None) -> tuple[bool, frozenset[str]]:
    """Saved (hints_enabled, seen_hint_ids); defaults on/none seen.

    Only an explicit ``false`` disables hints, so settings files
    from before tutorial hints existed get them on first run. The
    seen ids are normalized by ``core/hints.py``; importing it here
    (rather than at module top) keeps palette free of a hard
    dependency cycle if hints ever needs palette data.
    """
    from aetherfall.core.hints import normalize_seen_hints

    data = _load_settings(path)
    return (
        data.get("hints_enabled") is not False,
        normalize_seen_hints(data.get("hints_seen")),
    )


def save_hint_preferences(
    enabled: bool,
    seen: frozenset[str] | set[str],
    path: Path | None = None,
) -> bool:
    """Persist hint on/off + seen ids atomically; False if failed."""
    from aetherfall.core.hints import HINT_IDS

    return _save_settings(
        {
            "hints_enabled": bool(enabled),
            "hints_seen": [hint for hint in HINT_IDS if hint in seen],
        },
        path,
    )


def load_save_slot_preference(path: Path | None = None) -> int:
    """Saved save-slot selection (1-3); missing/corrupt means slot 1."""
    return normalize_save_slot(_load_settings(path).get("save_slot"))


def save_save_slot_preference(
    slot: int, path: Path | None = None
) -> bool:
    """Persist the save-slot selection; False if the write failed."""
    return _save_settings({"save_slot": normalize_save_slot(slot)}, path)
