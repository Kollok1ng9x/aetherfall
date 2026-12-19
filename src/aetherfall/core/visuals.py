"""Pseudo-3D presentation math: depth shading, torch light, animation.

Everything here is pure and headless (no pygame import), so the
visual pass can be unit-tested without a display and can never
change a run: same seed + same inputs produce the same game, only
the pixels differ. ``sprites.py``/``main.py`` render what this
module resolves.

Three phases, all rendering-only:

* Depth (phase 1): walls get a lighter top face and a darker front
  face (extrusion inside the tile, so the 24px grid Luiz approved
  never shifts and nothing is hidden under a neighbouring tile),
  floors get a bevel, and fighters/items/shrines cast a soft drop
  shadow offset down-right, as if lit from the upper left.
* Torch lighting (phase 2): a radial falloff centred on the hero
  brightens nearby visible tiles slightly and dims toward the
  field-of-view edge, under a subtle vignette. Explored-but-unseen
  tiles are never brightened (callers only pass brightness for
  visible tiles, and :func:`lit_color` refuses to brighten a dimmed
  memory tile). Markers/telegraphs are drawn above the lighting in
  ``main.draw``, so they stay as readable as before. Toggleable
  (``lighting`` preference, F2) for anyone who finds it hurts
  readability.
* Animation (phase 3): a gentle idle bob, a short attacker lunge /
  victim recoil with a hit flash and floating damage/heal numbers,
  and a brief fade/rise ghost on death. :class:`VisualEffects`
  observes fighter HP/position/aliveness between frames and turns
  changes into timed effects; it never delays or blocks input and
  never feeds back into rules. A reduced-motion preference (F3)
  disables bobbing, lunges/recoil, and rising text/ghosts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

Color = tuple[int, int, int]

# Torch falloff: full brightness (plus a small warm boost) beside the
# hero, easing to EDGE_BRIGHTNESS at the view radius. The floor of
# the curve stays high enough that edge tiles, doors, traps, and
# shrines remain plainly readable in both palettes.
TORCH_RADIUS = 8.0
TORCH_NEAR_BOOST = 1.25
TORCH_EDGE_BRIGHTNESS = 0.68

BOB_PERIOD_MS = 1200
HIT_EFFECT_MS = 420
FLOATER_MS = 750
DEATH_EFFECT_MS = 650


def shade(color: Color, factor: float) -> Color:
    """``color`` scaled by ``factor``, clamped per channel."""
    return tuple(
        max(0, min(255, round(channel * factor))) for channel in color
    )  # type: ignore[return-value]


def wall_faces(base: Color) -> tuple[Color, Color, Color]:
    """(top, front, side) shades for an extruded wall tile.

    The top catches the light, the front is the base color, and the
    right side falls away — one consistent upper-left light source,
    matching the drop-shadow offset.
    """
    return shade(base, 1.45), base, shade(base, 0.62)


def floor_bevel(base: Color) -> tuple[Color, Color]:
    """(lit edge, shadow edge) for a beveled floor tile."""
    return shade(base, 1.35), shade(base, 0.55)


def torch_brightness(distance: float, radius: float = TORCH_RADIUS) -> float:
    """Brightness multiplier for a visible tile ``distance`` away.

    Pure function of distance: 1.25 beside the hero (a warm pool of
    light), 1.0 a few tiles out, easing to 0.68 at the view edge
    and never below it, so nothing visible becomes unreadable.
    """
    if radius <= 0:
        return 1.0
    fraction = max(0.0, min(1.0, distance / radius))
    # Smoothstep easing: gentle near the hero, steeper mid-range,
    # flattening at the edge instead of a hard ring.
    eased = fraction * fraction * (3.0 - 2.0 * fraction)
    return TORCH_NEAR_BOOST + (TORCH_EDGE_BRIGHTNESS - TORCH_NEAR_BOOST) * eased


def lit_color(color: Color, brightness: float, *, visible: bool) -> Color:
    """Apply torch ``brightness``; memory tiles are never brightened."""
    if not visible:
        brightness = min(brightness, 1.0)
    return shade(color, brightness)


def bob_offset(
    now_ms: int, phase: int = 0, *, reduced_motion: bool = False
) -> tuple[int, int]:
    """Idle bob: a 1px rise/fall, out of phase per fighter.

    ``phase`` is any stable per-fighter integer (position/key hash
    from the caller), so a crowd does not bob in lockstep and the
    same frame always renders the same. Reduced motion means still.
    """
    if reduced_motion:
        return (0, 0)
    angle = 2.0 * math.pi * ((now_ms + phase * 137) % BOB_PERIOD_MS) / BOB_PERIOD_MS
    return (0, round(math.sin(angle)))


def _ease_out(fraction: float) -> float:
    fraction = max(0.0, min(1.0, fraction))
    return 1.0 - (1.0 - fraction) ** 2


@dataclass
class _Effect:
    kind: str  # "hit" | "floater" | "death"
    position: tuple[int, int]
    start_ms: int
    duration_ms: int
    text: str = ""
    heal: bool = False
    fighter_key: str = ""
    name: str = ""
    is_hero: bool = False
    direction: tuple[int, int] = (0, 0)  # lunge/recoil direction, in px sign
    target_id: int = 0
    attacker_id: int = 0

    def fraction(self, now_ms: int) -> float:
        if self.duration_ms <= 0:
            return 1.0
        return max(0.0, min(1.0, (now_ms - self.start_ms) / self.duration_ms))


@dataclass
class _Seen:
    hp: int
    position: tuple[int, int]
    alive: bool


@dataclass
class VisualEffects:
    """Frame-to-frame observer turning HP/death changes into effects.

    The front end calls :meth:`observe` once per rendered frame with
    the fighters it is about to draw (hero + enemies) and which of
    them are visible; effects are then read back as per-fighter
    offsets/flashes plus floating text and death ghosts. Nothing
    here is saved, and resetting (new floor/load/restart) forgets
    every baseline so a fresh floor never ghosts the previous one.
    """

    _seen: dict[int, _Seen] = field(default_factory=dict)
    _effects: list[_Effect] = field(default_factory=list)
    _last_ms: int | None = None

    def reset(self) -> None:
        self._seen.clear()
        self._effects.clear()
        self._last_ms = None

    def observe(self, entries, now_ms: int) -> None:
        """Record one frame.

        ``entries`` is an iterable of ``(fighter, is_hero, visible)``.
        A fighter seen for the first time only sets a baseline (no
        effect), and changes that happen out of sight update the
        baseline silently, so effects never reveal unseen action.
        """
        if self._last_ms is not None and now_ms < self._last_ms:
            # Clock went backwards (tests, new session): start clean
            # rather than expiring everything oddly.
            self.reset()
        self._last_ms = now_ms
        entries = list(entries)
        by_id = {id(fighter): (fighter, is_hero) for fighter, is_hero, _ in entries}
        for fighter, is_hero, visible in entries:
            previous = self._seen.get(id(fighter))
            current = _Seen(fighter.hp, fighter.position, fighter.is_alive)
            self._seen[id(fighter)] = current
            if previous is None or not visible:
                continue
            if previous.alive and not current.alive:
                self._effects.append(
                    _Effect(
                        kind="death",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=DEATH_EFFECT_MS,
                        fighter_key=getattr(fighter, "key", ""),
                        name=fighter.name,
                        is_hero=is_hero,
                    )
                )
            delta = current.hp - previous.hp
            if delta < 0 and previous.alive:
                direction, attacker_id = self._attacker_direction(fighter, by_id)
                self._effects.append(
                    _Effect(
                        kind="hit",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=HIT_EFFECT_MS,
                        fighter_key=getattr(fighter, "key", ""),
                        name=fighter.name,
                        is_hero=is_hero,
                        direction=direction,
                        target_id=id(fighter),
                        attacker_id=attacker_id,
                    )
                )
                self._effects.append(
                    _Effect(
                        kind="floater",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=FLOATER_MS,
                        text=str(delta),
                    )
                )
            elif delta > 0 and current.alive:
                self._effects.append(
                    _Effect(
                        kind="floater",
                        position=current.position,
                        start_ms=now_ms,
                        duration_ms=FLOATER_MS,
                        text=f"+{delta}",
                        heal=True,
                    )
                )
        self._effects = [
            effect
            for effect in self._effects
            if now_ms - effect.start_ms < effect.duration_ms
        ]

    @staticmethod
    def _attacker_direction(victim, by_id) -> tuple[tuple[int, int], int]:
        """Sign vector from the nearest other living fighter to victim.

        Used for the victim's recoil (and, mirrored, it implies the
        attacker's lunge direction). (0, 0) when nobody is near —
        a trap or poison tick still flashes, it just does not shove.
        """
        best = None
        for other_id, (other, _is_hero) in by_id.items():
            if other is victim or not other.is_alive:
                continue
            dx = victim.position[0] - other.position[0]
            dy = victim.position[1] - other.position[1]
            dist = dx * dx + dy * dy
            if best is None or dist < best[0]:
                best = (dist, dx, dy, other_id)
        if best is None or best[0] > 25:  # beyond 5 tiles: no shove
            return (0, 0), 0
        _, dx, dy, attacker_id = best
        return ((dx > 0) - (dx < 0), (dy > 0) - (dy < 0)), attacker_id

    def fighter_offset(
        self, fighter, now_ms: int, *, reduced_motion: bool = False
    ) -> tuple[tuple[int, int], float]:
        """(pixel offset, hit-flash 0..1) for one fighter this frame."""
        phase = (
            fighter.position[0] * 31
            + fighter.position[1] * 17
            + sum(ord(char) for char in getattr(fighter, "key", "") or fighter.name)
        )
        offset = bob_offset(now_ms, phase, reduced_motion=reduced_motion)
        flash = 0.0
        for effect in self._effects:
            if effect.kind != "hit":
                continue
            is_victim = effect.target_id == id(fighter)
            is_attacker = effect.attacker_id == id(fighter)
            if not (is_victim or is_attacker):
                continue
            fraction = effect.fraction(now_ms)
            if is_victim:
                flash = max(flash, 1.0 - fraction)
            if not reduced_motion and effect.direction != (0, 0):
                # Attacker lunges toward the victim; the victim
                # recoils away. Both ease back and never move a
                # fighter between tiles or delay the next input.
                # Direction points attacker -> victim: the lunge
                # and the recoil travel the same way.
                shove = round(3 * math.sin(math.pi * min(1.0, fraction * 1.6)))
                offset = (
                    offset[0] + effect.direction[0] * shove,
                    offset[1] + effect.direction[1] * shove,
                )
        return offset, flash

    def floaters(self, now_ms: int, *, reduced_motion: bool = False):
        """Active floating numbers: (position, text, heal, rise_px, alpha)."""
        result = []
        for effect in self._effects:
            if effect.kind != "floater":
                continue
            fraction = effect.fraction(now_ms)
            rise = 0 if reduced_motion else round(14 * _ease_out(fraction))
            result.append(
                (
                    effect.position,
                    effect.text,
                    effect.heal,
                    rise,
                    round(255 * (1.0 - fraction)),
                )
            )
        return result

    def ghosts(self, now_ms: int, *, reduced_motion: bool = False):
        """Active death ghosts: (position, name, is_hero, rise_px, alpha)."""
        result = []
        for effect in self._effects:
            if effect.kind != "death":
                continue
            fraction = effect.fraction(now_ms)
            rise = 0 if reduced_motion else round(10 * _ease_out(fraction))
            result.append(
                (
                    effect.position,
                    effect.name,
                    effect.is_hero,
                    rise,
                    round(200 * (1.0 - fraction)),
                )
            )
        return result
