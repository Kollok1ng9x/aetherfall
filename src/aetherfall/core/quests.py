"""Optional floor objectives: one small quest per floor.

Every floor offers exactly one optional objective, chosen
deterministically from the floor seed (own RNG stream, level
seed + 12) among the kinds that floor can actually satisfy:

* ``clear_floor`` — defeat every enemy on the floor;
* ``untouched`` — descend without taking any damage;
* ``elite_hunter`` — defeat an elite (only when one spawned);
* ``bounty`` — defeat one specific marked elite (only when one
  spawned): the mark is applied at generation to an elite that
  actually exists, names it in the quest text, and pays gold
  like the other kill quests. The target is an ordinary elite
  otherwise — same stats, same affix, same drops;
* ``find_vault`` — step into the vault chamber (only when the
  floor has one);
* ``find_merchant`` — visit the merchant (only when a merchant
  is present; gated on the attribute so this works whether or
  not the merchant system is merged).

Quests are strictly optional: ignoring or failing one costs
nothing, and completing one grants a small reward — a health
potion for the harder kinds, arrows for the find-it kinds, or
gold instead when the game has a gold economy (``gold`` attr).
Selection never touches layout/spawn RNG streams, so a seed's
dungeon is identical with or without quests.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

QUEST_KINDS = (
    "clear_floor",
    "untouched",
    "elite_hunter",
    "find_vault",
    "find_merchant",
    "bounty",
)
QUEST_STATES = ("active", "done", "failed")

# Reward tuning: deliberately small. A potion is the strong
# reward (clear/untouched/elite all risk HP); find-it quests pay
# arrows. Gold amounts apply only when a gold economy exists.
REWARD_GOLD = {
    "clear_floor": 25,
    "untouched": 25,
    "elite_hunter": 20,
    "find_vault": 12,
    "find_merchant": 12,
    # A named target is the marquee kill quest: top of the gold
    # scale, level with clear_floor/untouched.
    "bounty": 25,
}
REWARD_ITEM = {
    "clear_floor": ("health_potion", 1),
    "untouched": ("health_potion", 1),
    "elite_hunter": ("health_potion", 1),
    "find_vault": ("arrows", 6),
    "find_merchant": ("arrows", 6),
    "bounty": ("health_potion", 1),
}
REWARD_ITEM_LABEL = {
    "health_potion": "a health potion",
    "arrows": "6 arrows",
}

_TITLES = {
    "clear_floor": "Clear the floor",
    "untouched": "Descend untouched",
    "elite_hunter": "Slay the elite",
    "find_vault": "Find the vault",
    "find_merchant": "Visit the merchant",
    "bounty": "Bounty hunt",
}


@dataclass
class FloorQuest:
    """One floor's optional objective and its progress state."""

    kind: str
    state: str = "active"  # active | done | failed
    # Hero HP when the floor started / last checked, so any drop
    # (enemy, trap, poison tick) marks the untouched quest failed
    # even if healing later masks it.
    last_hp: int = 0
    damaged: bool = False
    # Bounty only: the marked elite's full display name at
    # generation (affix + "Elite" + kind, e.g. "Vampiric Elite
    # Goblin Skirmisher"), so the quest text names its kind and
    # affix. The mark itself rides on the fighter (``is_bounty``,
    # saved with it); this is just the wording. Empty for every
    # other kind, and for a bounty whose target was never marked.
    target_name: str = ""

    @property
    def title(self) -> str:
        if self.kind == "bounty" and self.target_name:
            return f"Bounty: {self.target_name}"
        return _TITLES.get(self.kind, self.kind)

    def reward_label(self, *, gold_available: bool) -> str:
        if gold_available:
            return f"{REWARD_GOLD[self.kind]} gold"
        key, _amount = REWARD_ITEM[self.kind]
        return REWARD_ITEM_LABEL[key]

    def hud_text(
        self, *, enemies_left: int, gold_available: bool
    ) -> str:
        """Short HUD line; progress only where it helps."""
        if self.state == "done":
            return f"Quest done: {self.title}."
        if self.state == "failed":
            return f"Quest missed: {self.title}."
        detail = ""
        if self.kind == "clear_floor":
            word = "enemy" if enemies_left == 1 else "enemies"
            detail = f" ({enemies_left} {word} left)"
        reward = self.reward_label(gold_available=gold_available)
        return f"Quest: {self.title}{detail} — reward {reward}."


def choose_quest(
    *,
    seed: int,
    level: int,
    enemy_count: int,
    has_elite: bool,
    has_vault: bool,
    has_merchant: bool,
    hero_hp: int,
) -> FloorQuest:
    """Pick this floor's quest deterministically from feasible kinds.

    Weights keep the two always-available kinds common and the
    feature kinds as occasional variety. Level 1 stays gentle:
    no untouched (new players will take a hit learning).
    """
    candidates: list[tuple[str, int]] = []
    if enemy_count > 0:
        candidates.append(("clear_floor", 3))
    if level >= 2:
        candidates.append(("untouched", 2))
    if has_elite:
        candidates.append(("elite_hunter", 3))
        # A named target is rarer than any-elite hunting: the
        # front end marks one of the floor's actual elites.
        candidates.append(("bounty", 2))
    if has_vault:
        candidates.append(("find_vault", 2))
    if has_merchant:
        candidates.append(("find_merchant", 2))
    if not candidates:  # pragma: no cover - floors always spawn foes
        candidates.append(("clear_floor", 1))
    rng = random.Random(seed)
    total = sum(weight for _kind, weight in candidates)
    roll = rng.randrange(total)
    kind = candidates[-1][0]
    for candidate, weight in candidates:
        if roll < weight:
            kind = candidate
            break
        roll -= weight
    return FloorQuest(kind=kind, last_hp=hero_hp)


def quest_to_dict(quest: FloorQuest) -> dict:
    return {
        "kind": quest.kind,
        "state": quest.state,
        "last_hp": quest.last_hp,
        "damaged": quest.damaged,
        "target_name": quest.target_name,
    }


def quest_from_dict(data: object) -> FloorQuest | None:
    """Validate a saved quest; ``None`` for absent (old saves).

    Raises ValueError/TypeError with a readable reason for corrupt data;
    the caller wraps it in SaveError.
    """
    if data is None:
        return None
    if not isinstance(data, dict):
        raise TypeError("Save field 'quest' must be an object.")
    kind = data.get("kind")
    if kind not in QUEST_KINDS:
        raise ValueError(f"Save field 'quest.kind' {kind!r} is unknown.")
    state = data.get("state", "active")
    if state not in QUEST_STATES:
        raise ValueError(f"Save field 'quest.state' {state!r} is unknown.")
    last_hp = data.get("last_hp", 0)
    if not isinstance(last_hp, int) or isinstance(last_hp, bool):
        raise TypeError("Save field 'quest.last_hp' must be an integer.")
    damaged = data.get("damaged", False)
    if not isinstance(damaged, bool):
        raise TypeError("Save field 'quest.damaged' must be true or false.")
    # Additive: saves from before the bounty quest have no target.
    target_name = data.get("target_name", "")
    if not isinstance(target_name, str):
        raise TypeError("Save field 'quest.target_name' must be text.")
    return FloorQuest(
        kind=kind, state=state, last_hp=last_hp, damaged=damaged,
        target_name=target_name,
    )
