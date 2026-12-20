"""Guided first-run tutorial: pure step order and room layout.

The tutorial is a scripted, safe training floor shown on first
launch (skippable) and reachable again from the run-start menu.
It teaches the five verbs every run needs, in order: move, bump
attack, bow shot, health potion, descend. Completing (or
skipping) it drops the hero into a fresh real floor 1 with the
seed/difficulty/class already chosen, so the lesson never costs
a run and never changes a seed's dungeon.

This module is pure data/rules: step sequencing and the fixed
room geometry. ``main.Game`` owns prompts (they name the player's
actual keybindings), spawning, and the transition to floor 1.
"""

from __future__ import annotations

# Lesson order. ``done`` is the terminal step after descending
# (or skipping); it is never an active prompt.
TUTORIAL_STEPS = ("move", "attack", "bow", "potion", "descend")
TUTORIAL_DONE = "done"
ALL_TUTORIAL_STEPS = (*TUTORIAL_STEPS, TUTORIAL_DONE)

# Fixed training-room geometry inside the standard 44x28 board:
# one open room so every lesson target is visible at once and no
# corridor navigation can confuse a first-time player.
ROOM_X = 4
ROOM_Y = 4
ROOM_WIDTH = 36
ROOM_HEIGHT = 20
HERO_START = (6, 14)
MELEE_DUMMY = (9, 14)
# Within bow range (6) of where the melee lesson ends (x=8).
BOW_DUMMY = (14, 14)
STAIRS = (36, 14)
# A spare health potion on the floor beside the stairs end of the
# room, so the potion lesson can never soft-lock on an empty pack.
POTION_TILE = (20, 14)

# Dummy toughness: the melee dummy falls to one bump from every
# class (attack 7-8 vs defense 0); the bow dummy survives a shot
# plus its poison so the potion/descend lessons still have a
# living bystander rather than a cleared floor.
MELEE_DUMMY_HP = 6
BOW_DUMMY_HP = 12

# Scripted nick when the potion lesson starts: enough that a
# health potion (heals 15) visibly matters, never lethal.
POTION_LESSON_WOUND = 10


def normalize_tutorial_step(step: object) -> str:
    """A valid step key; unknown/missing values mean the first lesson."""
    return step if step in ALL_TUTORIAL_STEPS else TUTORIAL_STEPS[0]


def step_number(step: str) -> int:
    """1-based lesson number for prompts (``done`` reports the total)."""
    if step in TUTORIAL_STEPS:
        return TUTORIAL_STEPS.index(step) + 1
    return len(TUTORIAL_STEPS)


def advance_step(current: str, completed_action: str) -> str:
    """Step after ``completed_action`` is performed.

    Lessons are soft-sequenced: doing a later verb early (shooting
    before moving, say) counts the earlier lessons as learned and
    jumps straight past it, so the tutorial can never strand the
    player on a lesson whose target is already gone. Repeating an
    earlier verb changes nothing.
    """
    if current not in TUTORIAL_STEPS:
        return TUTORIAL_DONE
    if completed_action not in TUTORIAL_STEPS:
        return current
    index = max(
        TUTORIAL_STEPS.index(current),
        TUTORIAL_STEPS.index(completed_action) + 1,
    )
    if index >= len(TUTORIAL_STEPS):
        return TUTORIAL_DONE
    return TUTORIAL_STEPS[index]
