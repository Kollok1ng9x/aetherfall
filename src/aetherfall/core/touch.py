"""Touch/mouse controls: pointer geometry and click-to-move paths.

Pure and headless: pixel-to-tile mapping, the on-screen button
layout, and pathfinding over *explored* tiles only. Restricting
click-to-move to explored floor is the fairness contract — a tap
can never reveal unseen layout, route through a room the hero has
not seen, or path around a wall the player does not know about.
Known hazards the hero has spotted (traps) and tiles held by
visible enemies are routed around when the caller passes them as
``blocked``; the destination itself may be blocked (tapping an
enemy paths to beside it, then the game layer attacks).

The game layer owns what a tap *means* (move, attack, inspect,
button); this module only answers where the tap landed and how
the hero would walk there. Keyboard play is untouched.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass

Point = tuple[int, int]
Rect = tuple[int, int, int, int]

# On-screen buttons, left to right. Potion/bow/wait are the core
# touch actions; inspect/descend round out a keyboard-free run
# (tap an enemy to inspect/attack, tap stairs + Descend to go down).
BUTTON_ACTIONS = ("potion", "bow", "wait", "inspect", "descend")
BUTTON_LABELS = {
    "potion": "Potion",
    "bow": "Bow",
    "wait": "Wait",
    "inspect": "Inspect",
    "descend": "Descend",
}

# One auto-walk step per interval in the main loop: fast enough to
# cross a room, slow enough to read each enemy phase and to cancel
# with a tap/key before walking into trouble.
STEP_INTERVAL_MS = 140

_BUTTON_WIDTH = 96
_BUTTON_HEIGHT = 38
_BUTTON_GAP = 6
_BUTTON_MARGIN = 8


@dataclass(frozen=True)
class TouchButton:
    """One on-screen button: action key plus its pixel rect."""

    action: str
    rect: Rect

    @property
    def label(self) -> str:
        return BUTTON_LABELS[self.action]

    def contains(self, x: int, y: int) -> bool:
        left, top, width, height = self.rect
        return left <= x < left + width and top <= y < top + height


def tile_at_pixel(
    x: int, y: int, *, tile_size: int, grid_width: int, grid_height: int
) -> Point | None:
    """Board tile under a pixel, or None outside the board.

    The board starts at the window origin (the HUD sits below it),
    so HUD taps and off-window pixels return None.
    """
    if tile_size <= 0 or x < 0 or y < 0:
        return None
    tile = (x // tile_size, y // tile_size)
    if tile[0] >= grid_width or tile[1] >= grid_height:
        return None
    return tile


def button_layout(board_width: int, board_height: int) -> tuple[TouchButton, ...]:
    """Buttons along the board's bottom-right edge.

    A translucent overlay row (drawn by the front end) rather than
    HUD space: the HUD text column, minimap, and HP bar already fill
    the HUD at both text sizes, and growing the window would change
    the logical size every layout depends on. Right-aligned so the
    hero's usual spawn area (first room, anywhere) is no more
    covered than anywhere else; buttons take tap precedence over
    the tiles beneath them.
    """
    total = (
        len(BUTTON_ACTIONS) * _BUTTON_WIDTH
        + (len(BUTTON_ACTIONS) - 1) * _BUTTON_GAP
    )
    left = board_width - _BUTTON_MARGIN - total
    top = board_height - _BUTTON_MARGIN - _BUTTON_HEIGHT
    return tuple(
        TouchButton(
            action,
            (
                left + index * (_BUTTON_WIDTH + _BUTTON_GAP),
                top,
                _BUTTON_WIDTH,
                _BUTTON_HEIGHT,
            ),
        )
        for index, action in enumerate(BUTTON_ACTIONS)
    )


def button_at(
    x: int, y: int, *, board_width: int, board_height: int
) -> str | None:
    """Button action under a pixel, or None."""
    for button in button_layout(board_width, board_height):
        if button.contains(x, y):
            return button.action
    return None


def enemy_click_action(
    *,
    adjacent: bool,
    in_bow_targets: bool,
    targeting: bool,
    already_selected: bool,
) -> str:
    """What a left click on a visible enemy means.

    Targeting stays explicit, mirroring the keyboard contract: a
    legal bow target is only *selected* on the first click (free,
    like Tab) and never shot; a click on the already-selected
    target while targeting confirms the shot (like the shoot
    key). Adjacent enemies are bump-attacked, exactly like a
    movement key. Anything else walks up to attack. Returns one
    of "bump_attack", "select_target", "confirm_shot",
    "walk_to_attack".
    """
    if adjacent:
        return "bump_attack"
    if in_bow_targets:
        if targeting and already_selected:
            return "confirm_shot"
        return "select_target"
    return "walk_to_attack"


def _heuristic(a: Point, b: Point) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def explored_path(
    start: Point,
    goal: Point,
    *,
    explored: set[Point] | frozenset[Point],
    walkable: set[Point] | frozenset[Point],
    blocked: set[Point] | frozenset[Point] = frozenset(),
) -> list[Point]:
    """Shortest 4-directional path over explored, walkable tiles.

    Includes both endpoints; ``[]`` when the goal is unexplored,
    unwalkable, or unreachable through explored floor. ``blocked``
    tiles (spotted traps, visible enemies) are routed around, but
    the goal may itself be blocked — the path then ends on the
    last free tile beside it, which is how tapping an enemy walks
    the hero into bump-attack range. The start tile is always
    allowed (the hero is standing on it).
    """
    if goal not in explored or goal not in walkable:
        return []
    if start == goal:
        return [start]
    # A blocked goal is approached, not entered.
    targets = (
        {
            (goal[0] + dx, goal[1] + dy)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        }
        if goal in blocked
        else {goal}
    )
    targets = {
        tile
        for tile in targets
        if tile == start
        or (tile in explored and tile in walkable and tile not in blocked)
    }
    if not targets:
        return []
    if start in targets:
        return [start]

    def heuristic(tile: Point) -> int:
        return min(_heuristic(tile, target) for target in targets)

    open_heap: list[tuple[int, int, Point]] = []
    counter = 0
    heapq.heappush(open_heap, (heuristic(start), counter, start))
    came_from: dict[Point, Point] = {}
    cost_so_far: dict[Point, int] = {start: 0}
    while open_heap:
        _, _, current = heapq.heappop(open_heap)
        if current in targets:
            path = [current]
            while current in came_from:
                current = came_from[current]
                path.append(current)
            path.reverse()
            return path
        cx, cy = current
        for neighbor in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if neighbor != start and (
                neighbor not in explored
                or neighbor not in walkable
                or neighbor in blocked
            ):
                continue
            new_cost = cost_so_far[current] + 1
            if neighbor not in cost_so_far or new_cost < cost_so_far[neighbor]:
                cost_so_far[neighbor] = new_cost
                counter += 1
                priority = new_cost + heuristic(neighbor)
                heapq.heappush(open_heap, (priority, counter, neighbor))
                came_from[neighbor] = current
    return []
