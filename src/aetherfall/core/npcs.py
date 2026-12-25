"""Wandering friendly NPCs and their small cross-floor quests.

Two kinds of wanderer drift through the deep, neither of them a
merchant (there is no gold economy yet) and neither ever hostile:

* **Ghosts** (``ghost``, glyph ``g``) — the polite dead, who ask
  for errands and pay in supplies they no longer need.
* **Pack-peddlers** (``peddler``, glyph ``@``) — trader-adjacent
  travellers who barter errands for goods instead of coin.

Rules (kept small and predictable, like shrines):

* From level 2, each non-boss floor has a 45% chance to hold one
  wanderer. Placement runs last, on a tile nothing else claimed,
  with its own RNG stream (level seed + 18; enemies +1, items +2,
  traps +3, elites +4, doors +5, shrines +6/+7, pillars +8, vault
  +9, decor +10, depth event +12, quiet +13, bonus loot +14), so
  adding wanderers never changes a seed's layout, spawns, loot,
  traps, shrines, or room features — only the wanderer is new.
  Boss floors never hold one: the arena stays a duel.
* A wanderer blocks its tile like a friendly body: bump into it
  to talk (a free action — no turn is spent, exactly like bumping
  a wall), and it can never be attacked, targeted, or hurt.
  Enemies path around it; blink/teleport never land on it.
* Wander: every third hero turn the wanderer drifts one tile to
  an adjacent free floor tile, chosen by an RNG seeded from
  (run seed, level, turn, persona), so the same run always drifts
  the same way and saves need no RNG state. It never steps onto
  the hero, an enemy, the stairs, a trap, a shrine, a door, or
  floor loot, and it drifts even beside the hero (talking pauses
  turns, so dialogue is never interrupted) — a wanderer in a
  one-tile corridor therefore always clears the way.
* Quests: talking offers one small errand, deterministic from the
  floor seed — **fetch** (bring N of a consumable; the items are
  consumed on turn-in) or **slay** (defeat N of one enemy kind;
  only kills after accepting count, funnelled through the game's
  exactly-once kill counter). One quest at a time; it persists
  across floors and may be turned in to *any* wanderer (the
  deep's wanderers honor each other's bargains), which is what
  makes a cross-floor errand completable even though the giver
  has drifted on. Rewards are supplies (a potion, scroll, bombs,
  arrows), always worth more than a fetch costs. Declining costs
  nothing; abandoning is offered in dialogue while a quest is
  incomplete. Ignoring wanderers entirely changes nothing else.
"""

from __future__ import annotations

import random
import textwrap
from dataclasses import dataclass

from aetherfall.core.map_gen import Grid, Room, is_walkable

Point = tuple[int, int]
Color = tuple[int, int, int]

NPC_MIN_LEVEL = 2
NPC_CHANCE = 0.45
# The wanderer drifts on hero turns divisible by this.
WANDER_EVERY_TURNS = 3

QUEST_KINDS = ("fetch", "slay")


@dataclass(frozen=True)
class Persona:
    """One named wanderer: kind, display name, glyph, color, voice."""

    key: str
    kind: str  # "ghost" or "peddler"
    name: str
    glyph: str
    color: Color
    greeting: str
    lore: str
    farewell: str


PERSONAS: tuple[Persona, ...] = (
    Persona(
        key="mira_the_pale",
        kind="ghost",
        name="Mira the Pale",
        glyph="g",
        color=(205, 225, 255),
        greeting=(
            "Oh — a living one. Mind the cold spot; that's me. "
            "I died three floors down and the stairs won't take me."
        ),
        lore=(
            "The wardens seal the stairs every fifth floor. "
            "Kill the warden, not the ward — the seal dies with it."
        ),
        farewell="Drift safe, living one.",
    ),
    Persona(
        key="brother_ansel",
        kind="ghost",
        name="Brother Ansel",
        glyph="g",
        color=(190, 240, 220),
        greeting=(
            "Peace. I kept the shrines here, once. "
            "Now I keep the corridors company."
        ),
        lore=(
            "A shrine stepped on at full health stays ready. "
            "The deep rewards those who save their blessings."
        ),
        farewell="May your light hold.",
    ),
    Persona(
        key="old_fen",
        kind="peddler",
        name="Old Fen",
        glyph="@",
        color=(240, 190, 110),
        greeting=(
            "Fen's the name, pack's the shop — no coin down here, "
            "so I trade in errands. Everyone needs something."
        ),
        lore=(
            "Elites — the star-marked ones — always drop a potion. "
            "Expensive way to shop, but reliable."
        ),
        farewell="Mind the dart traps, friend.",
    ),
    Persona(
        key="tamsin",
        kind="peddler",
        name="Tamsin",
        glyph="@",
        color=(235, 150, 170),
        greeting=(
            "Tamsin, late of the surface markets. "
            "I carry what the deep drops and swap it for favors."
        ),
        lore=(
            "Ranged foes aim for a full turn first. "
            "Break their sight, or smoke them — never just stand there."
        ),
        farewell="Come back with all your fingers.",
    ),
)

PERSONAS_BY_KEY = {persona.key: persona for persona in PERSONAS}


@dataclass
class Npc:
    """One wanderer placed on the current floor."""

    key: str  # persona key
    position: Point

    @property
    def persona(self) -> Persona:
        return PERSONAS_BY_KEY[self.key]

    @property
    def name(self) -> str:
        return self.persona.name

    @property
    def kind(self) -> str:
        return self.persona.kind

    @property
    def glyph(self) -> str:
        return self.persona.glyph

    @property
    def color(self) -> Color:
        return self.persona.color


def npc_at(npcs: list[Npc], position: Point) -> Npc | None:
    for npc in npcs:
        if npc.position == position:
            return npc
    return None


# Fetch errands: (item key, display name, count). Consumables a
# hero plausibly finds; never a healing potion (the tuned economy)
# and never a brass key (a floor may need its only key).
FETCH_TARGETS: tuple[tuple[str, str, int], ...] = (
    ("arrows", "Arrows", 6),
    ("smoke_bomb", "Smoke Bomb", 1),
    ("stun_bomb", "Stun Bomb", 1),
    ("frost_bomb", "Frost Bomb", 1),
    ("blink_scroll", "Blink Scroll", 1),
    ("regeneration_potion", "Regeneration Potion", 1),
)

# Slay errands by depth band: (enemy key, plural display name).
# Only kinds that actually spawn at that depth, never bosses.
SLAY_TARGETS_EARLY: tuple[tuple[str, str], ...] = (
    ("cave_bat", "Cave Bats"),
    ("goblin_skirmisher", "Goblin Skirmishers"),
    ("slime", "Slimes"),
)
SLAY_TARGETS_DEEP: tuple[tuple[str, str], ...] = (
    ("skeleton_archer", "Skeleton Archers"),
    ("cultist", "Cultists"),
    ("ember_imp", "Ember Imps"),
    ("venom_viper", "Venom Vipers"),
    ("frost_wraith", "Frost Wraiths"),
)

# Rewards: (item key, display name, count). Supplies only — no
# gold exists to pay with — and never the fetch item itself.
REWARDS: tuple[tuple[str, str, int], ...] = (
    ("greater_health_potion", "Greater Health Potion", 1),
    ("arrows", "Arrows", 12),
    ("blink_scroll", "Blink Scroll", 1),
    ("smoke_bomb", "Smoke Bomb", 2),
    ("regeneration_potion", "Regeneration Potion", 1),
    ("elixir_of_vigor", "Elixir of Vigor", 1),
)


@dataclass
class NpcQuest:
    """The hero's one active errand (run state, saved additively)."""

    kind: str  # "fetch" or "slay"
    target_key: str
    target_name: str
    needed: int
    reward_key: str
    reward_name: str
    reward_amount: int
    giver_name: str
    accepted_level: int
    # Slay progress (kills since accepting). Fetch progress is
    # derived from the inventory instead, so it is never stored
    # stale; this field stays 0 for fetch quests.
    progress: int = 0

    def held(self, inventory: dict[str, int]) -> int:
        """Fetch progress right now: items carried, capped."""
        return min(self.needed, max(0, inventory.get(self.target_key, 0)))

    def current(self, inventory: dict[str, int]) -> int:
        if self.kind == "fetch":
            return self.held(inventory)
        return min(self.needed, self.progress)

    def is_complete(self, inventory: dict[str, int]) -> bool:
        return self.current(inventory) >= self.needed

    def objective_text(self) -> str:
        if self.kind == "fetch":
            return f"bring {self.needed} {self.target_name}"
        return f"defeat {self.needed} {self.target_name}"

    def progress_text(self, inventory: dict[str, int]) -> str:
        return f"{self.current(inventory)}/{self.needed}"

    def tag_text(self, inventory: dict[str, int]) -> str:
        """One-line HUD/inventory summary, e.g. ``QUEST: ... 1/3``."""
        verb = "bring" if self.kind == "fetch" else "slay"
        state = " — turn in to a wanderer!" if self.is_complete(inventory) else ""
        return (
            f"QUEST: {verb} {self.target_name} "
            f"{self.progress_text(inventory)}{state}"
        )

    def reward_text(self) -> str:
        if self.reward_amount > 1:
            return f"{self.reward_amount} {self.reward_name}"
        return f"a {self.reward_name}"


def roll_quest(rng: random.Random, *, level: int, giver_name: str) -> NpcQuest:
    """The errand a wanderer on this floor offers (deterministic)."""
    kind = rng.choice(QUEST_KINDS)
    if kind == "fetch":
        target_key, target_name, needed = rng.choice(FETCH_TARGETS)
    else:
        pool = SLAY_TARGETS_EARLY if level < 4 else SLAY_TARGETS_DEEP
        target_key, target_name = rng.choice(pool)
        needed = rng.choice((2, 3))
    # The elixir is a deep reward; shallow floors pay in staples.
    rewards = [
        reward
        for reward in REWARDS
        if reward[0] != target_key
        and (level >= 6 or reward[0] != "elixir_of_vigor")
    ]
    reward_key, reward_name, reward_amount = rng.choice(rewards)
    return NpcQuest(
        kind=kind,
        target_key=target_key,
        target_name=target_name,
        needed=needed,
        reward_key=reward_key,
        reward_name=reward_name,
        reward_amount=reward_amount,
        giver_name=giver_name,
        accepted_level=level,
    )


def roll_wanderer(
    *,
    seed: int,
    level: int,
    candidates: list[Point],
) -> tuple[Npc, NpcQuest] | None:
    """Roll presence/persona/tile/quest over sorted ``candidates``.

    ``seed`` is the caller's stream (level seed + 18). The chance
    roll, persona, tile, and quest draw from it in that order, so
    the same seed and level always produce the same wanderer
    offering the same errand (or the same absence). Level 1 and
    boss floors (every 5th) never hold one.
    """
    if level < NPC_MIN_LEVEL or level % 5 == 0 or not candidates:
        return None
    rng = random.Random(seed)
    if rng.random() >= NPC_CHANCE:
        return None
    persona = rng.choice(PERSONAS)
    position = rng.choice(sorted(candidates))
    quest = roll_quest(rng, level=level, giver_name=persona.name)
    return Npc(key=persona.key, position=position), quest


def npc_candidates(
    grid: Grid,
    rooms: list[Room],
    occupied: set[Point],
) -> list[Point]:
    """Floor tiles a wanderer may claim: beyond the spawn room,
    unoccupied, walkable (mirrors shrine placement)."""
    if len(rooms) < 2:
        return []
    return sorted(
        {
            (x, y)
            for room in rooms[1:]
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
            if (x, y) not in occupied and is_walkable(grid, x, y)
        }
    )


def wander_step(
    grid: Grid,
    npc: Npc,
    *,
    seed: int,
    level: int,
    turn_count: int,
    blocked: set[Point],
) -> Point:
    """Where ``npc`` drifts this turn (its tile if it stays).

    Pure and deterministic: the choice derives from (seed, level,
    turn, persona) alone, so replays and save/load agree without
    stored RNG state. Stays put except every ``WANDER_EVERY_TURNS``
    hero turns, and never steps onto a blocked or unwalkable tile.
    The caller includes the hero, enemies, stairs, traps, shrines,
    doors, and loot in ``blocked``.
    """
    if turn_count <= 0 or turn_count % WANDER_EVERY_TURNS != 0:
        return npc.position
    x, y = npc.position
    options = sorted(
        (x + dx, y + dy)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))
        if (x + dx, y + dy) not in blocked
        and is_walkable(grid, x + dx, y + dy)
    )
    if not options:
        return npc.position
    rng = random.Random(
        seed * 1_000_003 + level * 7919 + turn_count * 131
        + sum(ord(char) for char in npc.key)
    )
    return rng.choice(options)


def dialogue_lines(
    npc: Npc,
    *,
    offered: NpcQuest | None,
    active: NpcQuest | None,
    inventory: dict[str, int],
) -> list[str]:
    """Dialogue overlay text for talking to ``npc``.

    ``offered`` is this floor's errand (shown when no quest is
    active); ``active`` is the hero's current quest. Choices are
    numbered for the 1/2/3 keys ``Game.dialogue_choice`` handles:
    1 accepts / turns in / asks for a reminder, 2 asks for lore
    (or abandons an incomplete quest), 3 leaves. Esc also leaves.
    """
    persona = npc.persona
    kind_word = "ghost" if persona.kind == "ghost" else "pack-peddler"

    def quoted(text: str) -> list[str]:
        # Wrapped so no dialogue line truncates in the overlay
        # panel at either text size.
        return textwrap.wrap(
            f'"{text}"', width=76, subsequent_indent="  "
        )

    lines = [
        f"{persona.name} — {kind_word} (talking is free)",
        *quoted(persona.greeting),
    ]
    if active is not None and active.is_complete(inventory):
        lines.extend(quoted(
            f"You did it — {active.objective_text()}, done. "
            f"{active.giver_name} spoke true of you."
        ))
        lines.append(
            f"Turn in: {active.objective_text()} "
            f"({active.progress_text(inventory)}) "
            f"for {active.reward_text()}."
        )
        lines.append("1) Turn in the quest")
        lines.append("2) Ask about the deep")
    elif active is not None:
        lines.extend(quoted(
            f"Still on {active.giver_name}'s errand? "
            f"{active.objective_text()} — "
            f"{active.progress_text(inventory)} so far. "
            "Any of us wanderers will settle it."
        ))
        lines.append(
            f"Reward on completion: {active.reward_text()}."
        )
        lines.append("1) Hear the errand again")
        lines.append("2) Abandon the quest")
    elif offered is not None:
        lines.extend(quoted(
            f"A favor, if you're willing: {offered.objective_text()}. "
            f"I'll pay {offered.reward_text()} — "
            "turn it in to me or any wanderer, on any floor."
        ))
        lines.append("1) Accept the quest")
        lines.append("2) Ask about the deep")
    else:
        lines.append('"No errands today, friend."')
        lines.append("1) Ask about the deep")
    lines.append("3) Leave (Esc also leaves; no turn spent)")
    return lines
