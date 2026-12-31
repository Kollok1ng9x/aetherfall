"""Turn-based combat resolution."""

from __future__ import annotations

from dataclasses import dataclass, field

from aetherfall.core.status import (
    StatusEffect,
    apply_status,
    break_on_damage,
    status_attack_delta,
    status_reflect_damage,
)


@dataclass
class Fighter:
    """A combatant: the player or an enemy loaded from data/enemies.json."""

    name: str
    hp: int
    max_hp: int
    attack: int
    defense: int
    speed: int
    position: tuple[int, int] = (0, 0)
    color: tuple[int, int, int] = (255, 255, 255)
    # Stable data-file key for enemies ("skeleton_archer"); empty for hero.
    key: str = ""
    # Ranged profile: range 0 means melee-only. ``ranged_attack`` falls
    # back to the melee ``attack`` value when not set in the data file.
    ranged_range: int = 0
    ranged_attack: int | None = None
    # Status template applied by this fighter's successful attacks
    # (for example a slime's poison), plus statuses currently afflicting it.
    inflicts_status: StatusEffect | None = None
    statuses: list[StatusEffect] = field(default_factory=list)
    # Ranged telegraph: an archer spends one turn aiming (visible to the
    # player) before it may fire, so the shot can be answered.
    aiming: bool = False
    # Hotseat co-op: which hero the aim is held on (0 solo/P1). If
    # the nearest hero changes, the telegraph restarts on them.
    aiming_at: int = 0
    # Alarm-trap alert: turns left hunting the hero beyond aggro range.
    alerted_turns: int = 0
    # Bosses guard the stairs on every fifth level; identity is saved so
    # stair blocking and the one-time reward survive save/load.
    is_boss: bool = False
    # Boss mechanics (see core/boss_mechanics.py): fight phase 1-3,
    # a pending telegraphed special ("slam"/"charge") and its marked
    # hero tile, turns until the next wind-up, engaged-turn count
    # driving the soft enrage, and enrage stacks already applied to
    # attack/ranged (so they are never applied twice). All default
    # for non-bosses; saved additively.
    boss_phase: int = 1
    boss_telegraph_kind: str = ""
    boss_telegraph_target: tuple[int, int] = (-1, -1)
    boss_special_cooldown: int = 3
    boss_fight_turns: int = 0
    boss_enrage: int = 0
    # One-time boss phase (the Rime Revenant's gravefrost shell,
    # core/bosses.py): set when it triggers so it can never repeat,
    # including across save/load. Always False for non-bosses.
    boss_phase_triggered: bool = False
    # One-time half-HP enrage (core/boss_enrage.py): triggered once
    # when a boss is left alive at half HP or less; ``pending``
    # while a telegraphed special is in flight, so the buff lands
    # only after the special resolves as promised. Always False
    # for non-bosses and for the Rime Revenant (gravefrost instead).
    boss_enrage_triggered: bool = False
    boss_enrage_pending: bool = False
    # Gloom Herald marks (core/gloom_herald.py): the floor tiles
    # the Herald has telegraphed around the hero, erupting at the
    # start of its next turn. Empty when nothing is pending; only
    # the Herald ever carries marks. Saved additively.
    herald_marks: tuple[tuple[int, int], ...] = ()
    # Embermancer zones (core/embermancer.py): the cross of floor
    # tiles the Embermancer has kindled around the hero, erupting
    # at the start of its next turn. Empty when nothing is
    # pending; only the Embermancer ever carries zones. Saved
    # additively.
    ember_marks: tuple[tuple[int, int], ...] = ()
    # Floor-chest mimic (see core/mimic_chests.py): this fighter
    # woke from a boss/cursed treasure chest and is holding that
    # chest's loot — its death puts the chest back, claimable,
    # where it fell. Secret-room mimics are False: their cache
    # drop rides ``elite_drop`` as before. Saved additively.
    chest_mimic: bool = False
    # Elite variant (see core/elites.py): scaled stats, prefixed name,
    # star marker, and a guaranteed drop. ``elite_drop`` names the item
    # key dropped on death; ``elite_drop_claimed`` makes the drop
    # exactly-once across save/load. A fighter is never both boss and
    # elite.
    is_elite: bool = False
    elite_drop: str = ""
    elite_drop_claimed: bool = False
    # Bounty mark (core/quests.py): this elite is the floor
    # quest's named target. An ordinary elite otherwise — same
    # stats, affix, and drops; only the mark (board crosshair,
    # minimap marker while visible) is new. Saved additively;
    # only an elite may carry it.
    is_bounty: bool = False
    # Elite affix (see core/elites.py): key/marker for naming and the
    # shape badge, plus the mechanical parameters snapshotted at
    # spawn (all zero for plain elites and everyone else).
    # ``affix_fuse`` > 0 means an explosive corpse is primed and will
    # burst when the fuse reaches 0; ``affix_primed_turn`` is the
    # turn it was primed, so the fuse only ticks on later player
    # turns (the hero always gets a chance to move clear).
    elite_affix: str = ""
    affix_marker: str = ""
    affix_drain_fraction: float = 0.0
    affix_thorns_damage: int = 0
    affix_thorns_fraction: float = 0.0
    affix_thorns_cap: int = 0
    affix_extra_steps: int = 0
    affix_blast_damage: int = 0
    affix_blast_radius: int = 0
    affix_fuse_turns: int = 0
    affix_fuse: int = 0
    affix_primed_turn: int = 0
    # Regenerating affix (see core/elites.py): HP mended at the
    # start of the bearer's turn, snapshotted like the other affix
    # parameters. ``affix_regen_delay`` is the spawn grace: set to
    # 1 when the affix is applied and spent by the first tick, so
    # the mending never lands on the turn the elite spawns.
    affix_regen_per_turn: int = 0
    affix_regen_delay: int = 0
    # Champion variant (see core/endgame.py): the depth-16+ tier
    # above elites — scaled stats, prefixed name, crown marker, and
    # a guaranteed Greater Health Potion drop, exactly once via
    # ``champion_drop_claimed`` (saved). A fighter is never boss,
    # elite, and champion at once; champions never carry an affix.
    is_champion: bool = False
    champion_drop: str = ""
    champion_drop_claimed: bool = False
    # Turns of stun immunity left after recovering from stun; prevents
    # repeated stuns from locking a fighter out of the game.
    stun_immunity: int = 0
    # Equipped armor (one slot): bonus added to base defense.
    armor_bonus: int = 0
    armor_key: str = ""
    armor_name: str = ""
    # Equipped melee weapon (one slot): bonus added to base attack for
    # melee only; ranged damage values are passed explicitly and never
    # include it.
    weapon_bonus: int = 0
    weapon_key: str = ""
    weapon_name: str = ""
    # Equipped weapon's melee reach in tiles (spears: 2); 1 for an
    # ordinary weapon or bare hands. Hero-only in play — enemies
    # never gain reach from it.
    weapon_reach: int = 1
    # Equipped amulet (one slot, see core/amulets.py): the passive
    # key and the hook amounts snapshotted from the passive table at
    # equip time, the same snapshot contract as enchantments — a
    # later retune never rewrites a worn amulet mid-run. Defense
    # folds into effective_defense; thorns and the gold percent are
    # read by the game layer at their funnels; the vitality passive
    # instead moves max_hp directly at equip/unequip time. All
    # inert (empty/0) with no amulet worn; saved additively.
    amulet_key: str = ""
    amulet_name: str = ""
    amulet_passive: str = ""
    amulet_score: int = 0
    amulet_defense: int = 0
    amulet_thorns: int = 0
    amulet_gold_percent: int = 0
    # Enemy behavior from data/enemies.json: one shared field, two
    # vocabularies — movement behaviors ("pack", "coward", "keeper";
    # see core/enemy_ai.py) and wave-2 behaviors ("splitter",
    # "shield", "summoner"; see core/enemy_wave2.py). Empty = plain
    # chase. ``ai_state`` remembers a logged transition
    # ("fleeing"/"holding") so the log announces it once, and
    # survives save/load.
    behavior: str = ""
    ai_state: str = ""
    # Enemy wave 2 fields (core/enemy_wave2.py), snapshotted from
    # the data template at spawn; all inert for plain fighters/hero.
    # ``uid`` is a per-floor identity so summons can name their caller
    # across save/load; 0 means unassigned (hero, hand-built tests).
    uid: int = 0
    shield_hp: int = 0
    shield_max: int = 0
    shield_regen_delay: int = 0
    split_generation: int = 0
    summon_cooldown: int = 0
    summons_made: int = 0
    is_summoned: bool = False
    summon_owner_uid: int = 0
    # Split/summoned newcomers sit out this many enemy phases.
    arrival_delay_turns: int = 0

    # Enchantments on the equipped gear (see core/enchantments.py):
    # key into data/enchantments.json ("" when unenchanted), the
    # trait's auto-equip score beyond the bonus, and the trait
    # amounts the game layer applies (lifesteal heals on a melee
    # kill; thorns reflects to a melee attacker).
    armor_enchant: str = ""
    armor_enchant_score: int = 0
    armor_thorns: int = 0
    weapon_enchant: str = ""
    weapon_enchant_score: int = 0
    weapon_lifesteal: int = 0
    # Frostbrand (enchantment): chance (0..1) that a melee hit
    # through the bump/reach funnel freezes a surviving target.
    weapon_frost_chance: float = 0.0
    # Stormbrand (enchantment): chance (0..1) that a melee hit
    # through the bump/reach funnel arcs ``weapon_storm_damage``
    # flat lightning damage to the nearest other living enemy
    # within ``weapon_storm_range`` tiles of the struck target.
    weapon_storm_chance: float = 0.0
    weapon_storm_damage: int = 0
    weapon_storm_range: int = 0
    # Venombrand (enchantment): chance (0..1) that a melee hit
    # through the bump/reach funnel poisons a surviving target
    # (the existing ``poison`` status, via the status system).
    weapon_venom_chance: float = 0.0
    # Voidbrand (enchantment): chance (0..1) that a melee hit
    # through the bump/reach funnel weakens a surviving target
    # (the ``weakened`` status, via the status system).
    weapon_void_chance: float = 0.0
    # Dawnbrand (enchantment): chance (0..1) that a melee kill
    # through the bump/reach funnel restores ``weapon_dawn_heal``
    # HP to the wielder (the on-kill counterpart to lifesteal).
    weapon_dawn_chance: float = 0.0
    weapon_dawn_heal: int = 0
    # Riftbrand (enchantment): chance (0..1) that a melee hit
    # through the bump/reach funnel rifts a surviving target to a
    # random legal tile within ``weapon_rift_range`` tiles
    # (bosses are too heavy to move and are never rifted).
    weapon_rift_chance: float = 0.0
    weapon_rift_range: int = 0
    # Reaperbrand (enchantment): chance (0..1) that a melee hit
    # through the bump/reach funnel executes a surviving target
    # left at or under ``weapon_reaper_threshold`` of its max HP,
    # through the ordinary kill path (bosses included).
    weapon_reaper_chance: float = 0.0
    weapon_reaper_threshold: float = 0.0


    # Temporary consumable-buff deltas (core/consumables.py): haste
    # and feast drowsiness lower defense, stone skin raises it and
    # lowers melee attack. Derived from the game layer's buff
    # counters — plus any status-carried defense_delta (fatigue) —
    # and recomputed on use/tick/load — never saved on the
    # fighter, so a save can never disagree with its counters.
    attack_modifier: int = 0
    defense_modifier: int = 0
    # Ward charm active: apply_status turns aside every status,
    # regeneration included. Derived from the ward counter.
    warded: bool = False


    # Campfire bonuses (core/campfire.py): permanent run-long +1s
    # from sharpening / fletching, capped at +3 each. They ride on
    # the fighter (not the equipped weapon) so equipping a better
    # weapon never loses them; saved additively, hero-only in play.
    sharpen_bonus: int = 0
    arrow_bonus: int = 0

    # Aether Font boons (core/aether_font.py): run-long +1s from
    # completed channels, uncapped (each floor's font works once).
    # Same contract as the campfire bonuses: on the fighter, not
    # the gear, and saved additively.
    font_attack_bonus: int = 0
    font_defense_bonus: int = 0


    @property
    def effective_defense(self) -> int:
        """Base defense plus armor, amulet, forge-armor, font, modifier."""
        return (
            self.defense
            + self.armor_bonus
            + self.amulet_defense
            + self.forge_armor_bonus
            + self.font_defense_bonus
            + self.defense_modifier
        )

    @property
    def effective_attack(self) -> int:
        """Base attack plus weapon, forge-weapon, and modifier.

        Status-carried attack deltas (weakened's -2) fold in here
        too, derived from the live status list like the reflect
        total — never stored, so a save can never disagree with
        the statuses it carries.
        """
        return (
            self.attack
            + self.weapon_bonus
            + self.forge_weapon_bonus
            + self.sharpen_bonus
            + self.font_attack_bonus
            + self.attack_modifier
            + status_attack_delta(self)
        )

    # Forge tiers (core/forge.py): permanent tempering bought at
    # rare forge rooms, +1 per tier to tier 3. Separate from the
    # equipment bonuses so swapping gear never loses tempering.
    forge_weapon_bonus: int = 0
    forge_armor_bonus: int = 0


    @property
    def is_alive(self) -> bool:
        return self.hp > 0

    @property
    def effective_ranged_attack(self) -> int:
        return self.attack if self.ranged_attack is None else self.ranged_attack


def resolve_attack(
    attacker: Fighter,
    defender: Fighter,
    *,
    damage_value: int | None = None,
    status_effect: StatusEffect | None = None,
    verb: str = "hits",
    bonus_damage: int = 0,
    attacker_dashing: bool = False,
) -> str:
    """Apply one attack from ``attacker`` to ``defender``.

    Damage is the attack value minus effective defense (base + armor),
    with a minimum of 1 so
    heavily armored targets can always eventually be worn down. Ranged
    attacks pass ``damage_value`` (the bow's or archer's ranged attack)
    and never add the melee weapon bonus; melee uses
    ``attacker.effective_attack`` (base + equipped weapon). A status effect from the weapon or
    item takes precedence over the attacker's innate ``inflicts_status``,
    and is only applied if the defender survives the hit. Returns a log
    message (which may contain a second sentence for the status).
    ``bonus_damage`` adds to the attack value (the Shadow's first
    strike) without turning a melee hit ranged: thorns still bite.
    ``attacker_dashing`` marks an attacker mid-dash (the game layer's
    dash i-frames): a barbed defender's reflection cannot catch a
    dashing attacker, exactly as a telegraphed shot cannot.
    """
    attack_value = (
        attacker.effective_attack if damage_value is None else damage_value
    ) + max(0, bonus_damage)
    damage = max(1, attack_value - defender.effective_defense)
    # Shield-bearer pool (core/enemy_wave2.py): absorbs post-defense
    # damage before HP. Only damage that gets through can kill,
    # shatter frozen, or carry a status; the log names the absorb so
    # the shield is never a silent number change.
    absorbed = min(defender.shield_hp, damage)
    if absorbed:
        defender.shield_hp -= absorbed
        defender.shield_regen_delay = 2
    hp_damage = damage - absorbed
    defender.hp = max(0, defender.hp - hp_damage)
    message = f"{attacker.name} {verb} {defender.name} for {damage} damage."
    if absorbed:
        if defender.shield_hp > 0:
            message += (
                f" The shield absorbs {absorbed} "
                f"({defender.shield_hp} left)."
            )
        else:
            message += f" The shield absorbs {absorbed} and shatters!"
        if hp_damage:
            message += f" {hp_damage} gets through."
    if not defender.is_alive:
        message += f" {defender.name} is defeated!"
    # Elite affixes (core/elites.py), parameter-driven: a vampiric
    # attacker heals for a fraction of the damage dealt (even on a
    # killing blow, never above max HP); a thorned defender reflects
    # flat damage to a *melee* attacker only (``damage_value`` is
    # None exactly for melee), even if the blow killed it — ranged
    # attacks are the safe answer to thorns. Both are named in the
    # log so the affix is never a silent number change.
    if (
        attacker.affix_drain_fraction > 0
        and attacker.is_alive
        and hp_damage > 0
    ):
        drained = min(
            attacker.max_hp - attacker.hp,
            max(1, int(hp_damage * attacker.affix_drain_fraction)),
        )
        if drained > 0:
            attacker.hp += drained
            message += f" {attacker.name} drains {drained} HP."
    if (
        defender.affix_thorns_damage > 0
        and damage_value is None
        and attacker.is_alive
    ):
        attacker.hp = max(0, attacker.hp - defender.affix_thorns_damage)
        message += (
            f" Thorns bite {attacker.name} "
            f"for {defender.affix_thorns_damage} damage."
        )
        if not attacker.is_alive:
            message += f" {attacker.name} is defeated!"
    # Thorns status (core/status.py): the general version of the
    # affix above — any fighter carrying the status reflects its
    # flat ``reflect_damage`` to a melee attacker, under the same
    # rules: melee only, bites even on the killing blow, and the
    # subtraction is direct HP loss, so the attacker's defense and
    # shield pool do not blunt it (the flat-reflect rule the Briar
    # Amulet, thorned armor, and thorn relics all follow in the
    # game layer). Gear reflects are separate sources and stack
    # with the status; the status never stacks with itself. And
    # because reflected damage is subtracted here rather than
    # resolved as an attack, it can never trigger the attacker's
    # own thorns (or barbs) in return: reflection cannot chain.
    thorns_reflect = status_reflect_damage(defender)
    if thorns_reflect > 0 and damage_value is None and attacker.is_alive:
        attacker.hp = max(0, attacker.hp - thorns_reflect)
        message += (
            f" {defender.name}'s thorns bite {attacker.name} "
            f"for {thorns_reflect} damage."
        )
        if not attacker.is_alive:
            message += f" {attacker.name} is defeated!"
    # Barbed (fraction reflection): a melee attacker takes back a
    # fraction of the HP damage the hit actually dealt, capped per
    # hit *before* armor, then blunted by the attacker's effective
    # defense with the same max(1, value - defense) formula as any
    # attack — so the reflection goes through the normal damage
    # intake, never around it. Like flat thorns it bites even on
    # the killing blow (the affix is visible; the blow was the
    # attacker's choice), and like a telegraphed shot it cannot
    # catch a dashing attacker. Ranged hits reflect nothing: the
    # bow is the safe answer, and damage a shield pool absorbed
    # was never taken, so it reflects nothing either.
    if (
        defender.affix_thorns_fraction > 0
        and damage_value is None
        and attacker.is_alive
        and hp_damage > 0
    ):
        if attacker_dashing:
            message += (
                f" Barbs slash at {attacker.name}, but the dash "
                "carries them clear."
            )
        else:
            reflected = max(
                1, int(hp_damage * defender.affix_thorns_fraction)
            )
            if defender.affix_thorns_cap > 0:
                reflected = min(reflected, defender.affix_thorns_cap)
            reflected = max(1, reflected - attacker.effective_defense)
            attacker.hp = max(0, attacker.hp - reflected)
            message += (
                f" Barbs reflect {reflected} damage "
                f"back at {attacker.name}."
            )
            if not attacker.is_alive:
                message += f" {attacker.name} is defeated!"
    if not defender.is_alive or hp_damage == 0:
        # A fully absorbed hit never reaches the body: no frozen
        # shatter, no status. Break the shield first.
        return message
    # Damage shatters frozen before any new status from this hit is
    # applied, so a frost-inflicting hit could still freeze afresh.
    for break_message in break_on_damage(defender):
        message += f" {break_message}"
    effect = status_effect if status_effect is not None else attacker.inflicts_status
    if effect is not None:
        status_message = apply_status(defender, effect)
        if status_message:
            message += f" {status_message}"
    return message
