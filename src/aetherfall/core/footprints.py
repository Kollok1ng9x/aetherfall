"""Footprint / scuff trails: where visible fighters have stepped.

A fighter crossing a dusty crypt, ash-strewn ember hall, or frost
vault leaves a short trail of prints behind it — alternating
left/right soles for the hero, clawed pads for enemies, an
elongated scuff where a noted dash lands. Prints fade over a few
seconds and are capped, so a corridor reads as recently travelled
without ever becoming a permanent map annotation.

Everything here is pure/headless and deterministic: prints are
recorded from observed steps (the same frame-to-frame observer
that glides sprites, ``core/visuals.py``), no RNG stream is
consumed, nothing is saved, and prints never feed back into
rules, FOV, pathfinding, or input. The logical tile stays the
truth; a print is only where a foot visibly landed.

Visibility contract (the important part):

* A step is recorded only when the fighter was visible before
  *and* after it — exactly like the glide/glow trail — so an
  unseen enemy's movement is never recorded at all.
* Resolving additionally filters to tiles visible *right now*:
  a print left in a tile the hero has since lost sight of is
  not drawn from explored memory, so a trail can never report
  that an enemy passed through a room the hero is no longer
  watching. Hero prints obey the same rule.
* Teleports (3+ tiles, blinks via ``VisualEffects.snap``) leave
  no print; a two-tile step prints its midpoint (when the path
  is straight/diagonal) and its landing tile.

Accessibility contract:

* Meaning is never color alone: the hero leaves a sole + heel
  boot print, enemies a pad with three claw ticks (elite/boss
  pads are larger), and a dash an elongated scuff streak — all
  readable in grayscale and kept as outlines in the shapes
  fallback / high-contrast palette (renderer side).
* Color is biome material first (dust / moss / ash / frost /
  aether), tinted toward the fighter's palette color, so the
  colorblind remap carries through; material hue carries no
  gameplay meaning, so confusing it loses nothing.
* Effects intensity is pure juice here: 0 removes prints
  entirely, 50 keeps the newest half, fainter. Reduced motion
  keeps a shorter trail whose fade is stepped into three steady
  bands instead of animating smoothly — the ground history
  stays, the motion goes.
* Alpha caps low and every mark stays inside its tile, and the
  caller draws prints over tiles/decor but under vignette,
  entities, and telegraphs, so a print can never hide a fighter,
  trap, door, or marker.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from aetherfall.core.effects import normalize_effects_intensity
from aetherfall.core.palette import (
    PALETTE_COLORBLIND,
    PALETTE_HIGH_CONTRAST,
    fighter_color,
    normalize_palette,
)

Color = tuple[int, int, int]
Tile = tuple[int, int]

# Memory bounds: a whole floor of wandering can never grow the
# tracker past these, however long the run. Per-owner caps keep
# one pacing enemy from evicting the hero's whole trail.
MAX_PRINTS = 120
MAX_PRINTS_PER_OWNER = 28
MAX_VISIBLE_PRINTS = 72

# A print's nominal life before material scaling. Long enough to
# read a trail across a room at turn-based thinking speed, short
# enough that it is history, not a map layer. Frost holds a print
# longest; loose crypt dust scuffs away fastest.
PRINT_LIFE_MS = 14_000
PRINT_FADE_IN_MS = 180
# Newest print's alpha cap (older ones decay); kept low because
# prints sit over lit floors and room dressing.
PRINT_ALPHA = 104
# Extra dimming for the oldest print in a long trail, so the
# direction of travel reads even when steps came in a burst.
RANK_FADE = 0.45


@dataclass(frozen=True)
class PrintMaterial:
    """One biome's ground material: look + how long it holds."""

    key: str
    base_color: Color
    accent_color: Color
    life_factor: float
    alpha_factor: float


# Keyed by biome key (core/biomes.py). Unknown biomes fall back
# to crypt dust rather than raising: decoration must never crash
# a frame over a future biome added data-side first.
MATERIALS: dict[str, PrintMaterial] = {
    "stone_crypt": PrintMaterial(
        key="dust",
        base_color=(196, 178, 140),
        accent_color=(150, 132, 96),
        life_factor=0.8,
        alpha_factor=0.9,
    ),
    "mossy_depths": PrintMaterial(
        key="moss",
        base_color=(96, 140, 84),
        accent_color=(62, 104, 58),
        life_factor=1.0,
        alpha_factor=1.0,
    ),
    "ember_halls": PrintMaterial(
        key="ash",
        base_color=(178, 168, 158),
        accent_color=(226, 128, 70),
        life_factor=1.15,
        alpha_factor=1.05,
    ),
    "frost_vault": PrintMaterial(
        key="frost",
        base_color=(196, 228, 248),
        accent_color=(240, 250, 255),
        life_factor=1.4,
        alpha_factor=1.1,
    ),
    "aether_deep": PrintMaterial(
        key="aether",
        base_color=(178, 140, 238),
        accent_color=(220, 190, 255),
        life_factor=1.25,
        alpha_factor=1.05,
    ),
}
_DEFAULT_MATERIAL = MATERIALS["stone_crypt"]


def material_for_biome(biome_key: object) -> PrintMaterial:
    """Ground material for a biome key; unknown means crypt dust."""
    if isinstance(biome_key, str):
        return MATERIALS.get(biome_key, _DEFAULT_MATERIAL)
    return _DEFAULT_MATERIAL


def print_life_ms(material: PrintMaterial) -> int:
    """How long one print of ``material`` lives, in ms."""
    return round(PRINT_LIFE_MS * material.life_factor)


def print_shape(
    *, is_hero: bool, dash: bool = False
) -> str:
    """Silhouette for one print: ``"boot"`` / ``"claw"`` / ``"scuff"``.

    Hero-vs-enemy and dash-vs-step read by shape alone, matching
    the glow-trail convention; elite/boss tiers read by size
    (:func:`print_scale`) on top of the claw shape.
    """
    if dash:
        return "scuff"
    return "boot" if is_hero else "claw"


def print_scale(
    *, is_hero: bool, is_elite: bool = False, is_boss: bool = False
) -> float:
    """Print size multiplier: bosses tread heaviest."""
    if is_boss and not is_hero:
        return 1.35
    if is_elite and not is_hero:
        return 1.15
    return 1.0


def _blend(first: Color, second: Color, fraction: float) -> Color:
    fraction = max(0.0, min(1.0, fraction))
    return tuple(  # type: ignore[return-value]
        round(a + (b - a) * fraction)
        for a, b in zip(first, second, strict=True)
    )


def print_colors(
    material: PrintMaterial,
    palette: str,
    *,
    is_hero: bool,
    key: str = "",
    color: Color = (255, 255, 255),
) -> tuple[Color, Color]:
    """``(fill, accent)`` colors for one print under ``palette``.

    Default/colorblind: the biome material tinted toward the
    fighter's palette color (so the colorblind remap carries
    through and hero/enemy prints differ in tint as a redundant
    cue under the shape difference). High contrast: the fighter's
    high-contrast color outright, with a white accent — the
    renderer draws outlines only there, so the print reads on
    the black floor without a soft fill.
    """
    normalized = normalize_palette(palette)
    fighter = fighter_color(
        normalized, key=key, default_color=color, is_hero=is_hero
    )
    if normalized == PALETTE_HIGH_CONTRAST:
        return fighter, (255, 255, 255)
    # Colorblind floors are bluer/darker; lean a little harder on
    # the (remapped) fighter tint so prints stay separable.
    tint = 0.55 if normalized == PALETTE_COLORBLIND else 0.45
    return (
        _blend(material.base_color, fighter, tint),
        _blend(material.accent_color, fighter, tint * 0.7),
    )


def print_alpha(
    age_ms: int,
    material: PrintMaterial,
    *,
    intensity: object = 100,
    reduced_motion: bool = False,
    rank_fraction: float = 0.0,
) -> int:
    """Alpha of a print ``age_ms`` old; 0 when gone/disabled.

    Smooth mode: quick fade-in as the foot lands, then a
    quadratic decay to zero at the material's life. Reduced
    motion: no fade-in and the decay quantized into three steady
    bands (fresh / mid / old), so nothing on the ground animates
    smoothly. ``rank_fraction`` (0 = newest print in the trail,
    1 = oldest) dims older prints further so travel direction
    reads at a glance. Intensity 0 means no prints at all; 50
    scales alpha with the same floor factor as glow trails.
    """
    normalized = normalize_effects_intensity(intensity)
    if normalized <= 0 or age_ms < 0:
        return 0
    life = print_life_ms(material)
    if age_ms >= life:
        return 0
    fraction = age_ms / life
    if reduced_motion:
        decay = 1.0 if fraction < 0.4 else 0.65 if fraction < 0.75 else 0.35
    else:
        fade_in = min(1.0, age_ms / PRINT_FADE_IN_MS)
        decay = fade_in * (1.0 - fraction * fraction)
    rank = max(0.0, min(1.0, rank_fraction))
    factor = 0.55 + 0.45 * normalized / 100
    alpha = (
        PRINT_ALPHA
        * material.alpha_factor
        * decay
        * (1.0 - RANK_FADE * rank)
        * factor
    )
    return max(0, min(255, round(alpha)))


def step_print_tiles(
    from_position: Tile, to_position: Tile
) -> tuple[Tile, ...]:
    """Tiles that receive a print for one observed step.

    One tile: the landing tile. Two tiles straight/diagonal: the
    midpoint and the landing tile (both feet touched ground).
    Two tiles knight-ish (two steps could have gone either way
    round the corner): only the landing tile — never invent a
    path. Zero or 3+ tiles (teleport): nothing.
    """
    dx = to_position[0] - from_position[0]
    dy = to_position[1] - from_position[1]
    distance = max(abs(dx), abs(dy))
    if distance == 1:
        return (to_position,)
    if distance == 2 and (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
        midpoint = (from_position[0] + dx // 2, from_position[1] + dy // 2)
        return (midpoint, to_position)
    if distance == 2:
        return (to_position,)
    return ()


@dataclass(frozen=True)
class Footprint:
    """One recorded print (identity snapshotted at the step)."""

    owner_id: int
    position: Tile
    direction: Tile  # sign vector of travel, each axis -1/0/1
    side: int  # -1 left foot, +1 right foot (alternates)
    is_hero: bool
    key: str
    name: str
    color: Color
    is_elite: bool
    is_boss: bool
    material: PrintMaterial
    shape: str
    born_ms: int
    sequence: int


@dataclass(frozen=True)
class ResolvedPrint:
    """One print resolved for one frame (alpha + age applied)."""

    position: Tile
    direction: Tile
    side: int
    is_hero: bool
    key: str
    name: str
    color: Color
    is_elite: bool
    is_boss: bool
    material: PrintMaterial
    shape: str
    alpha: int
    age_fraction: float
    scale: float
    sequence: int


@dataclass
class FootprintTracker:
    """Bounded memory of recent visible steps, oldest first.

    Owned by ``VisualEffects``; the game layer never touches it
    directly. ``note_step`` is the only way in, and its caller
    guarantees the step was visible at both ends — the tracker
    additionally refuses teleports, same-tile non-steps, and
    anything past the caps, so misuse degrades to fewer prints,
    never to a leak or a crash.
    """

    _prints: list[Footprint] = field(default_factory=list)
    _stride: dict[int, int] = field(default_factory=dict)
    _sequence: int = 0

    def __len__(self) -> int:
        return len(self._prints)

    def reset(self) -> None:
        self._prints.clear()
        self._stride.clear()
        self._sequence = 0

    @property
    def prints(self) -> tuple[Footprint, ...]:
        """Recorded prints, oldest first (tests/diagnostics)."""
        return tuple(self._prints)

    def prune_owners(self, live_owner_ids) -> None:
        """Forget stride parity for owners no longer on the floor.

        Their prints stay and fade naturally; only the parity
        bookkeeping is bounded, so a recycled object id can never
        inherit a stranger's left/right foot.
        """
        live = set(live_owner_ids)
        self._stride = {
            owner: count
            for owner, count in self._stride.items()
            if owner in live
        }

    def note_step(
        self,
        owner_id: int,
        from_position: Tile,
        to_position: Tile,
        now_ms: int,
        *,
        is_hero: bool,
        key: str = "",
        name: str = "",
        color: Color = (255, 255, 255),
        is_elite: bool = False,
        is_boss: bool = False,
        biome_key: object = "stone_crypt",
        dash: bool = False,
    ) -> tuple[Footprint, ...]:
        """Record prints for one visible step; return those made.

        Alternates the owner's foot per print, refreshes (rather
        than stacks) a print when the owner re-steps a tile it
        already printed, expires dead prints, and enforces the
        per-owner and global caps oldest-first.
        """
        tiles = step_print_tiles(from_position, to_position)
        if not tiles:
            return ()
        direction = (
            (to_position[0] > from_position[0])
            - (to_position[0] < from_position[0]),
            (to_position[1] > from_position[1])
            - (to_position[1] < from_position[1]),
        )
        material = material_for_biome(biome_key)
        shape = print_shape(is_hero=is_hero, dash=dash)
        self._expire(now_ms)
        made = []
        for tile in tiles:
            stride = self._stride.get(owner_id, 0)
            self._stride[owner_id] = stride + 1
            self._sequence += 1
            footprint = Footprint(
                owner_id=owner_id,
                position=tile,
                direction=direction,
                side=1 if stride % 2 else -1,
                is_hero=is_hero,
                key=key,
                name=name,
                color=color,
                is_elite=is_elite,
                is_boss=is_boss,
                material=material,
                shape=shape,
                born_ms=now_ms,
                sequence=self._sequence,
            )
            # One print per owner per tile: re-stepping refreshes
            # it to newest instead of stacking soles.
            self._prints = [
                existing
                for existing in self._prints
                if not (
                    existing.owner_id == owner_id
                    and existing.position == tile
                )
            ]
            self._prints.append(footprint)
            made.append(footprint)
        self._enforce_caps(owner_id)
        return tuple(made)

    def _expire(self, now_ms: int) -> None:
        self._prints = [
            footprint
            for footprint in self._prints
            if now_ms - footprint.born_ms < print_life_ms(footprint.material)
        ]

    def _enforce_caps(self, owner_id: int) -> None:
        owned = [p for p in self._prints if p.owner_id == owner_id]
        excess = len(owned) - MAX_PRINTS_PER_OWNER
        if excess > 0:
            drop = {id(p) for p in owned[:excess]}
            self._prints = [p for p in self._prints if id(p) not in drop]
        excess = len(self._prints) - MAX_PRINTS
        if excess > 0:
            self._prints = self._prints[excess:]

    def resolve(
        self,
        now_ms: int,
        *,
        visible,
        intensity: object = 100,
        reduced_motion: bool = False,
    ) -> tuple[ResolvedPrint, ...]:
        """Live prints on currently visible tiles, oldest first.

        ``visible`` is the caller's current FOV tile set — prints
        outside it are withheld (never drawn from memory), which
        is what keeps an enemy trail from reporting movement in
        a room the hero no longer watches. Intensity 50 and
        reduced motion keep only the newest half; intensity 0
        resolves to nothing. Expired prints are pruned here too,
        so an idle floor's memory shrinks on its own.
        """
        if normalize_effects_intensity(intensity) <= 0:
            return ()
        self._expire(now_ms)
        visible_tiles = set(visible)
        live = [p for p in self._prints if p.position in visible_tiles]
        keep = MAX_VISIBLE_PRINTS
        if reduced_motion or normalize_effects_intensity(intensity) < 100:
            keep = min(keep, -(-len(live) // 2))
        if len(live) > keep:
            live = live[-keep:] if keep else []
        resolved = []
        total = len(live)
        for index, footprint in enumerate(live):
            # Rank 0 = newest, 1 = oldest shown.
            rank = (
                (total - 1 - index) / (total - 1) if total > 1 else 0.0
            )
            alpha = print_alpha(
                now_ms - footprint.born_ms,
                footprint.material,
                intensity=intensity,
                reduced_motion=reduced_motion,
                rank_fraction=rank,
            )
            if alpha <= 0:
                continue
            resolved.append(
                ResolvedPrint(
                    position=footprint.position,
                    direction=footprint.direction,
                    side=footprint.side,
                    is_hero=footprint.is_hero,
                    key=footprint.key,
                    name=footprint.name,
                    color=footprint.color,
                    is_elite=footprint.is_elite,
                    is_boss=footprint.is_boss,
                    material=footprint.material,
                    shape=footprint.shape,
                    alpha=alpha,
                    age_fraction=max(
                        0.0,
                        min(
                            1.0,
                            (now_ms - footprint.born_ms)
                            / print_life_ms(footprint.material),
                        ),
                    ),
                    scale=print_scale(
                        is_hero=footprint.is_hero,
                        is_elite=footprint.is_elite,
                        is_boss=footprint.is_boss,
                    ),
                    sequence=footprint.sequence,
                )
            )
        return tuple(resolved)


@dataclass(frozen=True)
class PrintMark:
    """One drawn piece of a print, in tile-local pixels.

    Coordinates are relative to the tile centre, already rotated
    to the travel direction, offset to the stepping foot, and
    scaled to ``tile``. ``kind`` is ``"polygon"`` (filled/outlined
    ``points``) or ``"line"`` (a ``width``-px stroke through
    ``points``); ``role`` picks the renderer's color/alpha:
    ``"soft"`` (material smudge underlay, sprites only),
    ``"fill"`` (the print body), ``"accent"`` (heel/claws/flecks).
    Every point stays inside the tile.
    """

    kind: str
    points: tuple[tuple[float, float], ...]
    width: int
    role: str


def _ellipse_points(
    center: tuple[float, float],
    along: tuple[float, float],
    perp: tuple[float, float],
    length: float,
    width: float,
    *,
    taper: float = 0.0,
) -> tuple[tuple[float, float], ...]:
    """Ellipse polygon; ``taper`` narrows the trailing half (sole)."""
    points = []
    for step in range(10):
        angle = step * math.tau / 10
        cos, sin = math.cos(angle), math.sin(angle)
        local_width = width / 2 * (1.0 - taper * max(0.0, -cos))
        points.append((
            center[0] + along[0] * cos * length / 2 + perp[0] * sin * local_width,
            center[1] + along[1] * cos * length / 2 + perp[1] * sin * local_width,
        ))
    return tuple(points)


def print_marks(
    resolved: ResolvedPrint, *, tile: int = 24
) -> tuple[PrintMark, ...]:
    """Geometry for one resolved print at ``tile`` px.

    The print sits slightly behind the tile centre (the foot
    planted entering the tile) and offset to its side of the
    stride, rotated to the travel direction. Boot = tapered sole
    + separated heel; claw = pad + three toe ticks fanned ahead;
    scuff = long tapered streak with side flecks. Material adds
    its own flecks: frost sparkle ticks, moss leaf diamonds,
    ember-ash ember dots, aether rim ticks, plain dust none.
    """
    unit = tile / 24.0
    dx, dy = resolved.direction
    length = math.hypot(dx, dy) or 1.0
    along = (dx / length, dy / length)
    perp = (-along[1], along[0])
    scale = resolved.scale
    # Centre of the print: behind centre, on its foot's side.
    center = (
        (-along[0] * 2.0 + perp[0] * resolved.side * 3.0) * unit,
        (-along[1] * 2.0 + perp[1] * resolved.side * 3.0) * unit,
    )

    def shift(
        point: tuple[float, float], forward: float, sideways: float
    ) -> tuple[float, float]:
        return (
            point[0] + (along[0] * forward + perp[0] * sideways) * unit,
            point[1] + (along[1] * forward + perp[1] * sideways) * unit,
        )

    marks: list[PrintMark] = []
    # Soft material smudge under every print (sprites only; the
    # renderer drops it for shapes/high contrast).
    smudge_length = (14.0 if resolved.shape == "scuff" else 10.0) * scale
    marks.append(PrintMark(
        kind="polygon",
        points=_ellipse_points(
            center, along, perp,
            smudge_length * unit, 6.5 * scale * unit,
        ),
        width=0,
        role="soft",
    ))
    if resolved.shape == "boot":
        marks.append(PrintMark(
            kind="polygon",
            points=_ellipse_points(
                shift(center, 1.0, 0.0), along, perp,
                9.0 * unit, 4.0 * unit, taper=0.35,
            ),
            width=0,
            role="fill",
        ))
        heel_center = shift(center, -4.8, 0.0)
        marks.append(PrintMark(
            kind="polygon",
            points=tuple(
                shift(heel_center, forward, sideways)
                for forward, sideways in (
                    (1.1, -1.7), (1.1, 1.7), (-1.1, 1.7), (-1.1, -1.7),
                )
            ),
            width=0,
            role="accent",
        ))
    elif resolved.shape == "scuff":
        marks.append(PrintMark(
            kind="polygon",
            points=_ellipse_points(
                center, along, perp,
                15.0 * unit, 3.6 * unit, taper=0.55,
            ),
            width=0,
            role="fill",
        ))
        for sideways in (-2.6, 2.6):
            start = shift(center, -4.5, sideways)
            marks.append(PrintMark(
                kind="line",
                points=(start, shift(start, 5.0, sideways * 0.25)),
                width=max(1, round(1.4 * unit)),
                role="accent",
            ))
    else:  # claw
        marks.append(PrintMark(
            kind="polygon",
            points=_ellipse_points(
                shift(center, -0.5, 0.0), along, perp,
                6.4 * scale * unit, 5.0 * scale * unit,
            ),
            width=0,
            role="fill",
        ))
        for fan in (-0.55, 0.0, 0.55):
            base = shift(center, 2.4 * scale, fan * 4.4 * scale)
            tip = shift(
                base, 3.4 * scale, fan * 2.2 * scale
            )
            marks.append(PrintMark(
                kind="line",
                points=(base, tip),
                width=max(1, round(1.6 * unit)),
                role="accent",
            ))
    # Material flecks beside the print, shape-coded per biome.
    material_key = resolved.material.key
    if material_key == "frost":
        for forward, sideways in ((4.5, -3.4), (-3.5, 3.6)):
            fleck = shift(center, forward, sideways)
            marks.append(PrintMark(
                kind="line",
                points=(shift(fleck, -1.2, 0.0), shift(fleck, 1.2, 0.0)),
                width=max(1, round(unit)),
                role="accent",
            ))
            marks.append(PrintMark(
                kind="line",
                points=(shift(fleck, 0.0, -1.2), shift(fleck, 0.0, 1.2)),
                width=max(1, round(unit)),
                role="accent",
            ))
    elif material_key == "moss":
        for forward, sideways in ((4.0, 3.4), (-4.0, -3.4)):
            fleck = shift(center, forward, sideways)
            marks.append(PrintMark(
                kind="polygon",
                points=tuple(
                    shift(fleck, f, s)
                    for f, s in ((1.6, 0.0), (0.0, 1.0), (-1.6, 0.0), (0.0, -1.0))
                ),
                width=0,
                role="accent",
            ))
    elif material_key in ("ash", "aether"):
        for forward, sideways in ((5.0, -2.8), (1.5, 3.8), (-4.5, 2.6)):
            fleck = shift(center, forward, sideways)
            marks.append(PrintMark(
                kind="polygon",
                points=_ellipse_points(
                    fleck, along, perp, 1.8 * unit, 1.8 * unit
                ),
                width=0,
                role="accent",
            ))
    return tuple(marks)
