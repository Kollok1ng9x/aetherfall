"""Seeded procedural dungeon generation.

The dungeon is a grid of tiles: ``FLOOR`` (0) is walkable, ``WALL`` (1) is
not. Generation is fully deterministic for a given seed so tests (and bug
reports) can reproduce a layout exactly.

Four floor layouts share one contract with the rest of the game:

* ``classic`` — rectangular rooms joined by L corridors (the original
  generator, byte-identical to before layouts existed).
* ``cave`` — a cellular-automaton cavern: organic walls, one connected
  open space, no rectangular rooms.
* ``ring`` — an arena-ish ring: a central arena inside a wall band,
  an outer ring corridor, and seeded spokes joining them.
* ``maze`` — a braided corridor maze (a spanning tree plus extra
  loops) with small chambers carved at the spawn zones.

Every layout returns ``(grid, rooms)`` where ``rooms`` are rectangular
*spawn zones* in progression order: ``rooms[0]`` holds the hero spawn
(its center), ``rooms[-1]`` holds the stairs (at ``(x + 1, y + 1)``,
the tile the game layer uses), and the zones between distribute
enemies/items/traps/shrines. Zone centers and the stairs tile are
always floor, zones never overlap, the border is always wall, and
**every floor tile is reachable from the spawn center** — variants
are repaired (corridors carved to any stranded zone, stray pockets
walled off) before they are returned, so the guarantee holds by
construction and by check, not by luck.
"""

from __future__ import annotations

import itertools
import math
import random
from collections import deque
from dataclasses import dataclass

FLOOR = 0
WALL = 1

Grid = list[list[int]]
Point = tuple[int, int]

LAYOUT_CLASSIC = "classic"
LAYOUT_CAVE = "cave"
LAYOUT_RING = "ring"
LAYOUT_MAZE = "maze"
LAYOUTS = (LAYOUT_CLASSIC, LAYOUT_CAVE, LAYOUT_RING, LAYOUT_MAZE)

# Player-facing names/announcements for the non-classic layouts.
LAYOUT_NAMES = {
    LAYOUT_CLASSIC: "Classic",
    LAYOUT_CAVE: "Cavern",
    LAYOUT_RING: "Ring Arena",
    LAYOUT_MAZE: "Maze",
}
LAYOUT_ANNOUNCEMENTS = {
    LAYOUT_CAVE: (
        "The worked stone gives way to a natural cavern — "
        "open ground, few corners to hide behind."
    ),
    LAYOUT_RING: (
        "This floor is a ring arena: an open center, a circling "
        "corridor, and spokes between them."
    ),
    LAYOUT_MAZE: (
        "This floor is a corridor maze. Mark your turns; "
        "the chambers are where the fighting happens."
    ),
}

# The layout roll uses its own floor-seeded RNG stream (level seed
# + 21; enemies +1, items +2, traps +3, elites +4, doors +5,
# shrines +6/+7, pillars +8, vault +9, decor +10, depth events +12,
# quiet +13, rich veins +14, affixes +15), so choosing a layout
# never moves a seed's spawns, loot, or events — only the floor's
# shape. Level 1 is always classic (the onboarding floor, and the
# seed-1234 playtest floor, stay exactly as they were). Boss floors
# favor the ring arena, whose open center is built for the fight;
# other floors from level 2 mix all four layouts.
LAYOUT_STREAM_OFFSET = 21
LAYOUT_MIN_LEVEL = 2
_BOSS_RING_CHANCE = 0.65
# Cumulative roll for ordinary floors: classic / cave / ring / maze.
_LAYOUT_ROLL = (
    (0.45, LAYOUT_CLASSIC),
    (0.65, LAYOUT_CAVE),
    (0.80, LAYOUT_RING),
    (1.00, LAYOUT_MAZE),
)

# Variant generators need room to breathe; smaller grids fall back
# to classic rooms (the game itself always uses 44x28).
_VARIANT_MIN_WIDTH = 28
_VARIANT_MIN_HEIGHT = 18
# Spawn zones per variant floor (capped by max_rooms).
_VARIANT_ZONES = 7
_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def grid_fingerprint(grid) -> tuple:
    """Hashable snapshot of a grid, for cache keys.

    Bytes rows when tile values allow (the normal 0/1 dungeon),
    plain tuples otherwise. Cheap (C-speed row packing) next to
    re-resolving per-floor decoration every frame.
    """
    try:
        return tuple(bytes(row) for row in grid)
    except (TypeError, ValueError):
        return tuple(tuple(row) for row in grid)


@dataclass(frozen=True)
class Room:
    """An axis-aligned rectangular room carved into the grid.

    On variant layouts a ``Room`` is a spawn zone: a rectangle over
    cave/arena/maze floor whose center (and ``(x + 1, y + 1)``) is
    guaranteed floor, even though the rectangle may contain walls.
    """

    x: int
    y: int
    width: int
    height: int

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def intersects(self, other: Room) -> bool:
        return (
            self.x <= other.x + other.width
            and other.x <= self.x + self.width
            and self.y <= other.y + other.height
            and other.y <= self.y + self.height
        )


def layout_for_level(level_seed: int, level: int) -> str:
    """The layout for a floor: a pure function of seed and level."""
    if level < LAYOUT_MIN_LEVEL:
        return LAYOUT_CLASSIC
    rng = random.Random(level_seed + LAYOUT_STREAM_OFFSET)
    if level % 5 == 0:
        return (
            LAYOUT_RING
            if rng.random() < _BOSS_RING_CHANCE
            else LAYOUT_CLASSIC
        )
    roll = rng.random()
    for ceiling, layout in _LAYOUT_ROLL:
        if roll < ceiling:
            return layout
    return LAYOUT_MAZE  # pragma: no cover - ceilings end at 1.0


def _carve_room(grid: Grid, room: Room) -> None:
    for y in range(room.y, room.y + room.height):
        for x in range(room.x, room.x + room.width):
            grid[y][x] = FLOOR


def _carve_corridor(
    grid: Grid, start: tuple[int, int], end: tuple[int, int], rng: random.Random
) -> None:
    """Carve an L-shaped corridor between two points."""
    x1, y1 = start
    x2, y2 = end
    if rng.random() < 0.5:
        _carve_horizontal(grid, x1, x2, y1)
        _carve_vertical(grid, y1, y2, x2)
    else:
        _carve_vertical(grid, y1, y2, x1)
        _carve_horizontal(grid, x1, x2, y2)


def _carve_horizontal(grid: Grid, x1: int, x2: int, y: int) -> None:
    for x in range(min(x1, x2), max(x1, x2) + 1):
        grid[y][x] = FLOOR


def _carve_vertical(grid: Grid, y1: int, y2: int, x: int) -> None:
    for y in range(min(y1, y2), max(y1, y2) + 1):
        grid[y][x] = FLOOR


def _generate_classic(
    width: int,
    height: int,
    seed: int,
    max_rooms: int,
    min_room_size: int,
    max_room_size: int,
) -> tuple[Grid, list[Room]]:
    """Generate a dungeon grid and the list of rooms carved into it.

    Rooms never overlap (with a one-tile gap) and consecutive rooms are
    joined by corridors, so every room is reachable from every other.

    Raises ``ValueError`` for parameters no dungeon could satisfy
    (a grid too small for the largest room plus its wall border,
    ``max_rooms`` below 1, or an empty room-size range) instead of
    failing later with a bare ``randrange`` error or returning a
    room-less grid the game cannot spawn into.
    """
    if max_rooms < 1:
        raise ValueError("generate_dungeon: max_rooms must be at least 1")
    if min_room_size < 1 or max_room_size < min_room_size:
        raise ValueError(
            "generate_dungeon: room sizes must satisfy "
            "1 <= min_room_size <= max_room_size"
        )
    if width < max_room_size + 2 or height < max_room_size + 2:
        raise ValueError(
            "generate_dungeon: width and height must each be at least "
            "max_room_size + 2 so the largest room fits inside the border"
        )
    rng = random.Random(seed)
    grid: Grid = [[WALL] * width for _ in range(height)]
    rooms: list[Room] = []

    for _ in range(max_rooms):
        room_width = rng.randint(min_room_size, max_room_size)
        room_height = rng.randint(min_room_size, max_room_size)
        x = rng.randint(1, width - room_width - 1)
        y = rng.randint(1, height - room_height - 1)
        room = Room(x=x, y=y, width=room_width, height=room_height)
        if any(room.intersects(existing) for existing in rooms):
            continue
        _carve_room(grid, room)
        if rooms:
            _carve_corridor(grid, rooms[-1].center, room.center, rng)
        rooms.append(room)

    return grid, rooms


# -- shared variant helpers -------------------------------------------


def _distances(grid: Grid, start: Point) -> dict[Point, int]:
    """BFS distances over floor tiles from ``start``."""
    if grid[start[1]][start[0]] != FLOOR:
        return {}
    seen = {start: 0}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in _DIRECTIONS:
            nxt = (x + dx, y + dy)
            if (
                nxt not in seen
                and 0 <= nxt[1] < len(grid)
                and 0 <= nxt[0] < len(grid[nxt[1]])
                and grid[nxt[1]][nxt[0]] == FLOOR
            ):
                seen[nxt] = seen[(x, y)] + 1
                queue.append(nxt)
    return seen


def _components(grid: Grid) -> list[set[Point]]:
    """Connected floor components, largest first."""
    remaining = {
        (x, y)
        for y, row in enumerate(grid)
        for x, tile in enumerate(row)
        if tile == FLOOR
    }
    components: list[set[Point]] = []
    while remaining:
        start = min(remaining)
        component = set(_distances(grid, start))
        components.append(component)
        remaining -= component
    return sorted(components, key=len, reverse=True)


def _zone_around(center: Point, width: int, height: int) -> Room:
    """A zone rectangle whose ``Room.center`` is exactly ``center``."""
    return Room(
        x=center[0] - width // 2,
        y=center[1] - height // 2,
        width=width,
        height=height,
    )


def _zone_fits(zone: Room, width: int, height: int) -> bool:
    return (
        zone.x >= 1
        and zone.y >= 1
        and zone.x + zone.width < width
        and zone.y + zone.height < height
    )


def _floor_density(grid: Grid, center: Point, radius: int = 2) -> int:
    cx, cy = center
    return sum(
        1
        for y in range(cy - radius, cy + radius + 1)
        for x in range(cx - radius, cx + radius + 1)
        if 0 <= y < len(grid)
        and 0 <= x < len(grid[y])
        and grid[y][x] == FLOOR
    )


def _select_zones(
    grid: Grid,
    count: int,
    rng: random.Random,
    *,
    zone_width: int = 5,
    zone_height: int = 5,
    min_density: int = 10,
) -> list[Room]:
    """Spawn zones spread over the floor, in progression order.

    The hero spawns in the west, the stairs sit in the zone farthest
    from the spawn by walking distance, and the zones between are
    farthest-point sampled so spawns distribute over the whole
    floor instead of clustering. Zones never overlap (with the same
    one-tile gap classic rooms keep).
    """
    height = len(grid)
    width = len(grid[0])
    candidates = [
        (x, y)
        for y in range(height)
        for x in range(width)
        if grid[y][x] == FLOOR
        and _zone_fits(_zone_around((x, y), zone_width, zone_height), width, height)
        and _floor_density(grid, (x, y)) >= min_density
    ]
    if not candidates:
        return []
    rng.shuffle(candidates)

    # Spawn: a roomy tile in the western third, rng-picked among the
    # densest few so seeds vary without ever spawning in a pocket.
    western = [c for c in candidates if c[0] <= width // 3] or candidates
    western.sort(key=lambda c: -_floor_density(grid, c))
    spawn = rng.choice(western[:12])
    from_spawn = _distances(grid, spawn)

    # Stairs: near-farthest reachable candidate from the spawn.
    spawn_zone = _zone_around(spawn, zone_width, zone_height)
    reachable = [
        c
        for c in candidates
        if c in from_spawn
        and c != spawn
        # Far by walking distance is not enough in a maze: the
        # stairs zone must also clear the spawn zone on the map.
        and not _zone_around(c, zone_width, zone_height).intersects(
            spawn_zone
        )
    ]
    if not reachable:
        return []
    farthest = max(from_spawn[c] for c in reachable)
    stairs_pool = [c for c in reachable if from_spawn[c] >= 0.9 * farthest]
    stairs = rng.choice(stairs_pool[:12])

    centers = [spawn, stairs]
    zones = [_zone_around(c, zone_width, zone_height) for c in centers]
    while len(centers) < count:
        # Farthest-point sampling by walking distance to the zones
        # already chosen (multi-source BFS from their centers).
        nearest: dict[Point, int] = {}
        queue: deque[Point] = deque()
        for center in centers:
            nearest[center] = 0
            queue.append(center)
        while queue:
            x, y = queue.popleft()
            for dx, dy in _DIRECTIONS:
                nxt = (x + dx, y + dy)
                if (
                    nxt not in nearest
                    and 0 <= nxt[1] < height
                    and 0 <= nxt[0] < width
                    and grid[nxt[1]][nxt[0]] == FLOOR
                ):
                    nearest[nxt] = nearest[(x, y)] + 1
                    queue.append(nxt)
        best: Point | None = None
        best_score = -1
        for candidate in candidates:
            if candidate in centers or candidate not in nearest:
                continue
            zone = _zone_around(candidate, zone_width, zone_height)
            if any(zone.intersects(existing) for existing in zones):
                continue
            if nearest[candidate] > best_score:
                best = candidate
                best_score = nearest[candidate]
        if best is None:
            break
        centers.append(best)
        zones.append(_zone_around(best, zone_width, zone_height))

    middle = sorted(centers[2:], key=lambda c: from_spawn.get(c, 0))
    ordered = [spawn, *middle, stairs]
    return [_zone_around(c, zone_width, zone_height) for c in ordered]


def _finalize_variant(
    grid: Grid, rooms: list[Room], rng: random.Random
) -> tuple[Grid, list[Room]]:
    """Enforce the shared contract on a variant floor.

    Carves a small pocket around every zone center and the stairs
    tile, joins any zone the generator stranded with a corridor,
    walls off floor that is still unreachable from the spawn, and
    restores the wall border. After this, every floor tile is
    reachable from ``rooms[0].center``.
    """
    height = len(grid)
    width = len(grid[0])
    for room in rooms:
        cx, cy = room.center
        for y in range(cy - 1, cy + 2):
            for x in range(cx - 2, cx + 3):
                if 0 < x < width - 1 and 0 < y < height - 1:
                    grid[y][x] = FLOOR
    last = rooms[-1]
    grid[last.y + 1][last.x + 1] = FLOOR

    spawn = rooms[0].center
    for room in rooms[1:]:
        if room.center not in _distances(grid, spawn):
            _carve_corridor(grid, spawn, room.center, rng)
    reachable = _distances(grid, spawn)
    for y in range(height):
        for x in range(width):
            if grid[y][x] == FLOOR and (x, y) not in reachable:
                grid[y][x] = WALL
    for x in range(width):
        grid[0][x] = WALL
        grid[height - 1][x] = WALL
    for y in range(height):
        grid[y][0] = WALL
        grid[y][width - 1] = WALL
    return grid, rooms


# -- cave --------------------------------------------------------------


def _cave_once(
    width: int, height: int, rng: random.Random
) -> Grid:
    """Cellular cavern seeded with chambers across the whole floor.

    Pure cellular automata on a 44x28 board tends to huddle in one
    corner, so the initial noise is biased: elliptical chambers are
    stamped across a jittered 3x3 sector grid and joined by winding
    drunkard's-walk tunnels, then cellular smoothing rounds every
    edge into organic cave wall. Only the largest component is
    kept, so the cavern is one connected space.
    """
    grid: Grid = [[WALL] * width for _ in range(height)]

    def carve_ellipse(cx: int, cy: int, rx: int, ry: int) -> None:
        for y in range(cy - ry, cy + ry + 1):
            for x in range(cx - rx, cx + rx + 1):
                if (
                    0 < x < width - 1
                    and 0 < y < height - 1
                    and ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1
                ):
                    grid[y][x] = FLOOR

    # Chambers: one per sector (a couple of sectors skipped by
    # seed), so open ground spans the floor instead of pooling.
    centers: list[Point] = []
    for sector_y in range(3):
        for sector_x in range(3):
            if rng.random() < 0.25 and len(centers) >= 5:
                continue
            cx = round((sector_x + rng.uniform(0.3, 0.7)) * width / 3)
            cy = round((sector_y + rng.uniform(0.3, 0.7)) * height / 3)
            cx = max(4, min(width - 5, cx))
            cy = max(3, min(height - 4, cy))
            centers.append((cx, cy))
            carve_ellipse(cx, cy, rng.randint(2, 4), rng.randint(1, 2))

    # Winding tunnels: a shuffled chain through the chambers plus
    # a couple of loops. The walker is biased toward its target but
    # staggers, and carves a 2-wide brush, so passages read as cave
    # throats rather than ruled corridors and survive smoothing.
    order = centers[:]
    rng.shuffle(order)
    links = list(itertools.pairwise(order))
    for _ in range(rng.randint(1, 3)):
        links.append((rng.choice(centers), rng.choice(centers)))
    for start, goal in links:
        if start == goal:
            continue
        x, y = start
        for _step in range(width * height):
            brush = [(x, y)]
            if rng.random() < 0.55:
                brush.append((x + 1, y))
            for px, py in brush:
                if 0 < px < width - 1 and 0 < py < height - 1:
                    grid[py][px] = FLOOR
            if abs(x - goal[0]) + abs(y - goal[1]) <= 1:
                break
            if rng.random() < 0.72:
                if abs(goal[0] - x) >= abs(goal[1] - y):
                    x += 1 if goal[0] > x else -1
                else:
                    y += 1 if goal[1] > y else -1
            else:
                dx, dy = rng.choice(_DIRECTIONS)
                x = max(1, min(width - 3, x + dx))
                y = max(1, min(height - 3, y + dy))

    # Cellular smoothing: two passes of the classic 4-5 rule over
    # noise sprinkled around the carved shape, rounding chamber
    # and tunnel edges into cave wall.
    for y in range(1, height - 1):
        for x in range(1, width - 1):
            if grid[y][x] == WALL and rng.random() < 0.04:
                grid[y][x] = FLOOR
    for _step in range(3):
        smoothed: Grid = [[WALL] * width for _ in range(height)]
        for y in range(1, height - 1):
            above, row, below = grid[y - 1], grid[y], grid[y + 1]
            out = smoothed[y]
            for x in range(1, width - 1):
                walls = (
                    above[x - 1] + above[x] + above[x + 1]
                    + row[x - 1] + row[x + 1]
                    + below[x - 1] + below[x] + below[x + 1]
                )
                out[x] = (
                    WALL
                    if walls >= 5 or (row[x] == WALL and walls == 4)
                    else FLOOR
                )
        grid = smoothed

    components = _components(grid)
    largest = components[0] if components else set()
    grid = [
        [FLOOR if (x, y) in largest else WALL for x in range(width)]
        for y in range(height)
    ]
    return grid



def _generate_cave(
    width: int, height: int, seed: int, max_rooms: int
) -> tuple[Grid, list[Room]]:
    rng = random.Random(seed ^ 0xCA7E)
    target = width * height * 0.26
    best: Grid | None = None
    best_error = float("inf")
    for _attempt in range(16):
        grid = _cave_once(width, height, rng)
        tiles = [
            (x, y)
            for y, row in enumerate(grid)
            for x, tile in enumerate(row)
            if tile == FLOOR
        ]
        if not tiles:
            continue
        span_x = max(x for x, _y in tiles) - min(x for x, _y in tiles) + 1
        span_y = max(y for _x, y in tiles) - min(y for _x, y in tiles) + 1
        error = (
            abs(len(tiles) - target)
            + 14 * max(0, width * 0.78 - span_x)
            + 14 * max(0, height * 0.72 - span_y)
        )
        if error < best_error:
            best, best_error = grid, error
        if (
            width * height * 0.20 <= len(tiles) <= width * height * 0.34
            and span_x >= width * 0.78
            and span_y >= height * 0.72
        ):
            break
    assert best is not None
    rooms = _select_zones(
        best, min(max_rooms, _VARIANT_ZONES), rng, min_density=11
    )
    return _finalize_variant(best, rooms, rng)


# -- ring arena ----------------------------------------------------------


def _generate_ring(
    width: int, height: int, seed: int, max_rooms: int
) -> tuple[Grid, list[Room]]:
    rng = random.Random(seed ^ 0x1216)
    grid: Grid = [[WALL] * width for _ in range(height)]
    cx = width // 2 + rng.randint(-1, 1)
    cy = height // 2 + rng.randint(-1, 1)
    rx = width // 2 - rng.randint(4, 5)
    ry = height // 2 - rng.randint(3, 4)

    def ellipse_value(x: int, y: int) -> float:
        return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2

    # The whole ellipse is floor, then a wall band splits it into
    # the central arena (inside) and the ring corridor (outside).
    for y in range(height):
        for x in range(width):
            if ellipse_value(x, y) <= 1.0:
                grid[y][x] = FLOOR
    for y in range(height):
        for x in range(width):
            if 0.30 < ellipse_value(x, y) < 0.62:
                grid[y][x] = WALL

    # Spokes: seeded radial passages through the band. At least the
    # four cardinal spokes always exist, so the arena is never
    # sealed; extra diagonal spokes vary by seed.
    spoke_angles = [0.0, math.pi / 2, math.pi, 3 * math.pi / 2]
    offset = rng.uniform(-0.18, 0.18)
    spoke_angles = [angle + offset for angle in spoke_angles]
    for _ in range(rng.randint(0, 2)):
        spoke_angles.append(
            rng.choice(
                [math.pi / 4, 3 * math.pi / 4, 5 * math.pi / 4, 7 * math.pi / 4]
            )
            + rng.uniform(-0.15, 0.15)
        )
    for angle in spoke_angles:
        for step in range(max(rx, ry) + 2):
            x = round(cx + math.cos(angle) * step * (rx / max(rx, ry)))
            y = round(cy + math.sin(angle) * step * (ry / max(rx, ry)))
            for px, py in ((x, y), (x + 1, y)):
                if (
                    0 < px < width - 1
                    and 0 < py < height - 1
                    and ellipse_value(px, py) <= 1.0
                ):
                    grid[py][px] = FLOOR

    # Arena cover blocks: symmetric wall clusters, kept only while
    # every floor tile stays reachable from the west ring.
    spawn = (cx - rx + 3, cy)
    grid[spawn[1]][spawn[0]] = FLOOR
    baseline = set(_distances(grid, spawn))
    block_offsets = [(0, 0), (1, 0), (0, 1), (1, 1)]
    for _ in range(rng.randint(2, 4)):
        bx = cx + rng.randint(-rx // 2, rx // 2)
        by = cy + rng.randint(-ry // 2, ry // 2)
        tiles = [(bx + dx, by + dy) for dx, dy in block_offsets]
        tiles += [
            (2 * cx - x, 2 * cy - y) for x, y in list(tiles)
        ]
        if any(
            not (0 < x < width - 1 and 0 < y < height - 1)
            or grid[y][x] != FLOOR
            or abs(x - cx) <= 2
            for x, y in tiles
        ):
            continue
        for x, y in tiles:
            grid[y][x] = WALL
        if baseline - set(tiles) <= set(_distances(grid, spawn)):
            baseline -= set(tiles)
        else:
            for x, y in tiles:
                grid[y][x] = FLOOR

    # Zones in progression order: west ring (spawn), north ring,
    # south ring, east ring, arena west, arena east (stairs/boss).
    centers = [
        spawn,
        (cx, cy - ry + 2),
        (cx, cy + ry - 2),
        (cx + rx - 3, cy),
        (cx - rx // 3, cy),
        (cx + rx // 3, cy),
    ]
    rooms = [_zone_around(center, 7, 5) for center in centers]
    rooms = rooms[: max(2, min(max_rooms, len(rooms)))]
    return _finalize_variant(grid, rooms, rng)


# -- corridor maze -------------------------------------------------------


def _generate_maze(
    width: int, height: int, seed: int, max_rooms: int
) -> tuple[Grid, list[Room]]:
    rng = random.Random(seed ^ 0x3A2E)
    grid: Grid = [[WALL] * width for _ in range(height)]
    step = 4
    cells_x = list(range(3, width - 2, step))
    cells_y = list(range(2, height - 1, step))
    cells = [(x, y) for y in cells_y for x in cells_x]
    cell_set = set(cells)

    # Recursive backtracker: a spanning tree over the cells, so
    # every corridor is reachable before braiding even starts.
    visited = {cells[0]}
    stack = [cells[0]]
    passages: set[tuple[Point, Point]] = set()
    while stack:
        current = stack[-1]
        neighbors = [
            (current[0] + dx * step, current[1] + dy * step)
            for dx, dy in _DIRECTIONS
            if (current[0] + dx * step, current[1] + dy * step) in cell_set
            and (current[0] + dx * step, current[1] + dy * step) not in visited
        ]
        if not neighbors:
            stack.pop()
            continue
        nxt = rng.choice(neighbors)
        passages.add((current, nxt))
        visited.add(nxt)
        stack.append(nxt)

    def carve_passage(a: Point, b: Point) -> None:
        x, y = a
        while (x, y) != b:
            grid[y][x] = FLOOR
            if x != b[0]:
                x += 1 if b[0] > x else -1
            else:
                y += 1 if b[1] > y else -1
        grid[b[1]][b[0]] = FLOOR

    for x, y in cells:
        grid[y][x] = FLOOR
    for a, b in passages:
        carve_passage(a, b)

    # Braiding: knock through some remaining cell walls so the maze
    # has loops to kite around instead of only dead ends.
    for x, y in cells:
        for dx, dy in ((step, 0), (0, step)):
            other = (x + dx, y + dy)
            if other not in cell_set:
                continue
            if ((x, y), other) in passages or (other, (x, y)) in passages:
                continue
            if rng.random() < 0.18:
                carve_passage((x, y), other)

    rooms = _select_zones(
        grid, min(max_rooms, _VARIANT_ZONES), rng, min_density=6
    )
    # Chambers: widen each spawn zone into a small fighting room.
    for room in rooms:
        cx, cy = room.center
        for y in range(cy - 1, cy + 2):
            for x in range(cx - 2, cx + 3):
                if 0 < x < width - 1 and 0 < y < height - 1:
                    grid[y][x] = FLOOR
    return _finalize_variant(grid, rooms, rng)


_GENERATORS = {
    LAYOUT_CAVE: _generate_cave,
    LAYOUT_RING: _generate_ring,
    LAYOUT_MAZE: _generate_maze,
}


def generate_dungeon(
    width: int = 44,
    height: int = 28,
    seed: int = 42,
    max_rooms: int = 12,
    min_room_size: int = 4,
    max_room_size: int = 9,
    layout: str = LAYOUT_CLASSIC,
) -> tuple[Grid, list[Room]]:
    """Generate a dungeon grid and its spawn zones for ``layout``.

    Classic rooms never overlap (with a one-tile gap) and
    consecutive rooms are joined by corridors, so every room is
    reachable from every other. Variant layouts (cave/ring/maze)
    return zones under the same contract — see the module
    docstring. Grids too small for a variant fall back to classic.
    """
    if layout not in LAYOUTS:
        raise ValueError(
            f"unknown layout {layout!r}; expected one of {LAYOUTS}"
        )
    if layout == LAYOUT_CLASSIC or (
        width < _VARIANT_MIN_WIDTH or height < _VARIANT_MIN_HEIGHT
    ):
        return _generate_classic(
            width, height, seed, max_rooms, min_room_size, max_room_size
        )
    return _GENERATORS[layout](width, height, seed, max_rooms)


def is_walkable(grid: Grid, x: int, y: int) -> bool:
    """Return True if tile (x, y) is inside the grid and is floor."""
    if not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
        return False
    return grid[y][x] == FLOOR
