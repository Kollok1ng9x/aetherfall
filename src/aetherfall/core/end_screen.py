"""Victory / death end-screen presentation math (presentation only).

The run-end banner used to pop in at full opacity in one frame:
a flat panel, a static title, the share line, and the same
menu ember/dust specks dimmed to a third. This module resolves
the polished version as pure, headless functions of an elapsed
time and an outcome, so a frame renders identically in tests
and in play and no gameplay randomness (layout, spawns, combat)
or save data can ever shift. ``menu_render.py`` only draws what
this module resolves; the banner text stays in ``main``.

Outcomes mirror ``core/records.HISTORY_OUTCOMES``: ``"fallen"``
is the only run ending today, ``"victory"`` is accepted so a
future victory flow gets the same banner with its own treatment
without a format or renderer change. The two outcomes differ by
*shape and motion*, never color alone (the renderer derives
every color from the palette, so the colorblind and
high-contrast remaps carry through):

* Victory: a filled star emblem on the title rule, upward
  chevrons at the rule ends, a wider/brighter ribbon behind the
  title, and embers that rise and brighten.
* Fallen: a hollow diamond emblem, downward chevrons, a dimmer
  ribbon, and ash that drifts slowly down at a low alpha cap —
  the panel stays somber, as before.

Entrance is a short staggered settle (~1.1s): the panel fades
and rises, then the title, the rule expanding from its center
emblem, the run-summary row, and finally the footer. Every
stage has an alpha floor, so the first frame is already plainly
readable and input is never blocked (restart works mid-fade).

Accessibility contract:

* Reduced motion means *settled instantly*: no entrance, no
  glow pulse, particles frozen at their scatter points. It is
  not a slower or shorter fade.
* Effects intensity scales only the particle count (pure
  juice: 0 means no embers/ash); the entrance, emblem, ribbon,
  and summary-panel shape cues always play.
* Large text is a renderer concern (black panel, white text,
  particles halved, no glow); nothing here depends on text size,
  and the summary row keeps its bordered-panel shape cue in
  every mode, including the shapes fallback (which drops the
  particles/glow/ribbon fill but keeps emblem, chevrons, rule,
  and corner ticks).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

Rect = tuple[int, int, int, int]
Point = tuple[int, int]

OUTCOME_VICTORY = "victory"
OUTCOME_FALLEN = "fallen"
END_OUTCOMES = (OUTCOME_VICTORY, OUTCOME_FALLEN)

# Entrance timeline (ms since the banner first appeared). Each
# stage eases out over its window; the whole settle is done by
# ENTRANCE_MS and the banner is fully static afterwards except
# for the slow particle drift / title glow.
ENTRANCE_MS = 1100
_PANEL_STAGE = (0, 450)
_TITLE_STAGE = (120, 530)
_RULE_STAGE = (300, 500)
_SUMMARY_STAGE = (450, 500)
_FOOTER_STAGE = (650, 450)

# Alpha floors: the first entrance frame is already readable.
MIN_PANEL_ALPHA = 90
MIN_TITLE_ALPHA = 160
MIN_SUMMARY_ALPHA = 140
MIN_FOOTER_ALPHA = 120
# Board dim behind the panel at settle (victory keeps more of
# the board visible; fallen matches the old somber scrim).
SCRIM_ALPHA_VICTORY = 72
SCRIM_ALPHA_FALLEN = 96
# Title glow caps (renderer skips glow for large text/shapes).
MAX_GLOW_ALPHA_VICTORY = 44
MAX_GLOW_ALPHA_FALLEN = 24

# Ember/ash atmosphere caps: decoration never competes with
# the summary text. Victory embers are brighter and denser;
# fallen ash stays at the old dimmed level.
EMBER_COUNT_VICTORY = 64
EMBER_COUNT_FALLEN = 40
MAX_EMBER_ALPHA_VICTORY = 128
MAX_EMBER_ALPHA_FALLEN = 52


def normalize_outcome(value: object) -> str:
    """``"victory"`` passes through; anything else is ``"fallen"``.

    Matches the records convention that only ``"fallen"``
    happens today: an unknown/hand-edited outcome gets the
    somber treatment rather than crashing the banner.
    """
    return OUTCOME_VICTORY if value == OUTCOME_VICTORY else OUTCOME_FALLEN


def _ease_out(progress: float) -> float:
    progress = max(0.0, min(1.0, progress))
    return 1.0 - (1.0 - progress) ** 3


def _stage(elapsed_ms: float, stage: tuple[int, int]) -> float:
    """Eased 0..1 progress of one entrance stage."""
    start, duration = stage
    return _ease_out((elapsed_ms - start) / duration)


def _alpha(floor: int, progress: float) -> int:
    return round(floor + (255 - floor) * progress)


@dataclass(frozen=True)
class EndScreenState:
    """One end-screen frame resolved from elapsed time."""

    outcome: str
    progress: float  # overall entrance 0..1 (1 = settled)
    settled: bool
    panel_alpha: int
    panel_y_offset: int  # px below final position, -> 0
    scrim_alpha: int
    title_alpha: int
    title_y_offset: int
    glow_radius: int
    glow_alpha: int
    ribbon_fraction: float  # title ribbon width 0..1 of final
    rule_fraction: float  # rule expansion from center 0..1
    emblem_kind: str  # "star" (victory) | "diamond" (fallen)
    emblem_alpha: int
    emblem_scale: float
    summary_alpha: int
    summary_y_offset: int
    footer_alpha: int
    footer_y_offset: int


def end_screen_state(
    elapsed_ms: int | None,
    outcome: object = OUTCOME_FALLEN,
    *,
    now_ms: int = 0,
    reduced_motion: bool = False,
) -> EndScreenState:
    """Resolve the banner frame ``elapsed_ms`` after it appeared.

    ``elapsed_ms=None`` (caller does not track appearance) and
    reduced motion both resolve to the settled frame. The title
    glow breathes on ``now_ms`` (period ~4.4s, well under
    flicker rates) and is static under reduced motion; victory
    glows brighter than fallen, both alpha-capped so the title
    face stays the brightest thing on the panel.
    """
    resolved = normalize_outcome(outcome)
    victory = resolved == OUTCOME_VICTORY
    if elapsed_ms is None or reduced_motion:
        elapsed = float(ENTRANCE_MS)
    else:
        elapsed = max(0.0, float(elapsed_ms))
    panel = _stage(elapsed, _PANEL_STAGE)
    title = _stage(elapsed, _TITLE_STAGE)
    rule = _stage(elapsed, _RULE_STAGE)
    summary = _stage(elapsed, _SUMMARY_STAGE)
    footer = _stage(elapsed, _FOOTER_STAGE)
    scrim_cap = SCRIM_ALPHA_VICTORY if victory else SCRIM_ALPHA_FALLEN
    glow_cap = (
        MAX_GLOW_ALPHA_VICTORY if victory else MAX_GLOW_ALPHA_FALLEN
    )
    if reduced_motion:
        glow_radius, glow_alpha = 2, glow_cap * 2 // 3
    else:
        pulse = 0.5 + 0.5 * math.sin(now_ms / 700.0)
        glow_radius = 2 + round(pulse)
        glow_alpha = round(glow_cap * (0.45 + 0.55 * pulse))
    return EndScreenState(
        outcome=resolved,
        progress=_ease_out(elapsed / ENTRANCE_MS),
        settled=elapsed >= ENTRANCE_MS,
        panel_alpha=_alpha(MIN_PANEL_ALPHA, panel),
        panel_y_offset=round(14 * (1.0 - panel)),
        scrim_alpha=round(scrim_cap * panel),
        title_alpha=_alpha(MIN_TITLE_ALPHA, title),
        title_y_offset=round(8 * (1.0 - title)),
        glow_radius=glow_radius,
        glow_alpha=glow_alpha,
        ribbon_fraction=title,
        rule_fraction=rule,
        emblem_kind="star" if victory else "diamond",
        emblem_alpha=round(255 * rule),
        emblem_scale=0.6 + 0.4 * rule,
        summary_alpha=_alpha(MIN_SUMMARY_ALPHA, summary),
        summary_y_offset=round(6 * (1.0 - summary)),
        footer_alpha=_alpha(MIN_FOOTER_ALPHA, footer),
        footer_y_offset=round(4 * (1.0 - footer)),
    )


def _hash01(index: int, salt: int) -> float:
    """Deterministic 0..1 scatter from an index (no RNG stream)."""
    value = (index * 2654435761 + salt * 40503) & 0xFFFFFFFF
    value ^= value >> 13
    value = (value * 1274126177) & 0xFFFFFFFF
    return (value & 0xFFFF) / 0xFFFF


def end_screen_particles(
    now_ms: int,
    panel: Rect,
    outcome: object = OUTCOME_FALLEN,
    *,
    reduced_motion: bool = False,
    intensity: object = 100,
) -> tuple[tuple[int, int, int, int, int], ...]:
    """Ember/ash specks drifting inside the end-screen panel.

    Returns ``(x, y, alpha, radius, kind)`` with kind 0 = ember
    (victory, rising) / ash (fallen, sinking) and kind 1 =
    drifting dust; the renderer maps kinds to palette colors.
    Hash-scattered over the panel with a slow wrap-around drift
    and a soft fade at the wrap, alpha-capped per outcome, and
    always inside the panel. Reduced motion freezes every speck
    at its scatter point with steady alpha; effects intensity
    scales only how many specks exist (0 = none).
    """
    victory = normalize_outcome(outcome) == OUTCOME_VICTORY
    total = EMBER_COUNT_VICTORY if victory else EMBER_COUNT_FALLEN
    cap = (
        MAX_EMBER_ALPHA_VICTORY if victory else MAX_EMBER_ALPHA_FALLEN
    )
    count = round(total * normalize_effects_intensity(intensity) / 100)
    left, top, width, height = panel
    margin = 10
    particles = []
    for index in range(count):
        kind = index % 2
        base_x = left + margin + _hash01(index, 11) * (width - 2 * margin)
        base_y = top + margin + _hash01(index, 12) * (height - 2 * margin)
        phase = _hash01(index, 13)
        if reduced_motion:
            x, y = base_x, base_y
            alpha = round(cap * (0.45 + 0.4 * phase))
        elif kind == 0 and victory:
            # Embers rise the panel height over ~18s, wrapping.
            rise = ((now_ms / 18000.0) + phase) % 1.0
            y = top + margin + (1.0 - rise) * (height - 2 * margin)
            x = base_x + 7 * math.sin(now_ms / 800.0 + index * 1.7)
            fade = math.sin(math.pi * rise)
            alpha = round(cap * (0.45 + 0.55 * phase) * fade)
        elif kind == 0:
            # Ash sinks the panel height over ~30s, wrapping.
            sink = ((now_ms / 30000.0) + phase) % 1.0
            y = top + margin + sink * (height - 2 * margin)
            x = base_x + 5 * math.sin(now_ms / 1200.0 + index * 1.9)
            fade = math.sin(math.pi * sink)
            alpha = round(cap * (0.35 + 0.65 * phase) * fade)
        else:
            x = base_x + 9 * math.sin(now_ms / 2100.0 + index * 2.3)
            y = base_y + 5 * math.sin(now_ms / 2600.0 + index * 1.1)
            alpha = round(cap * 0.7 * (0.5 + 0.5 * math.sin(
                now_ms / 1500.0 + index * 3.1)))
        x = max(left + 4, min(left + width - 5, round(x)))
        y = max(top + 4, min(top + height - 5, round(y)))
        alpha = max(0, min(cap, alpha))
        if alpha <= 0:
            continue
        radius = 2 if index % 4 == 0 else 1
        particles.append((x, y, alpha, radius, kind))
    return tuple(particles)


def emblem_points(
    center: Point, outcome: object, *, scale: float = 1.0
) -> tuple[Point, ...]:
    """Rule-center emblem polygon: star (victory) / diamond.

    The shape carries the outcome on top of the title text, so
    it reads in both palettes and in the shapes fallback; the
    renderer fills the star and outlines the diamond. ``scale``
    is the entrance growth factor from the state.
    """
    cx, cy = center
    if normalize_outcome(outcome) == OUTCOME_VICTORY:
        points = []
        for step in range(10):
            radius = (9 if step % 2 == 0 else 4) * scale
            angle = -math.pi / 2 + step * math.pi / 5
            points.append((
                round(cx + radius * math.cos(angle)),
                round(cy + radius * math.sin(angle)),
            ))
        return tuple(points)
    half_w = round(8 * scale)
    half_h = round(6 * scale)
    return (
        (cx, cy - half_h), (cx + half_w, cy),
        (cx, cy + half_h), (cx - half_w, cy),
    )


def chevron_points(
    center: Point, outcome: object, *, scale: float = 1.0
) -> tuple[Point, ...]:
    """Rule-end chevron polyline: up (victory) / down (fallen)."""
    cx, cy = center
    half_w = round(6 * scale)
    half_h = round(4 * scale)
    if normalize_outcome(outcome) == OUTCOME_VICTORY:
        return (
            (cx - half_w, cy + half_h), (cx, cy - half_h),
            (cx + half_w, cy + half_h),
        )
    return (
        (cx - half_w, cy - half_h), (cx, cy + half_h),
        (cx + half_w, cy - half_h),
    )


def ribbon_points(
    panel: Rect, title_center: Point, fraction: float
) -> tuple[Point, ...]:
    """Notched banner ribbon behind the title, expanding in.

    ``fraction`` is the entrance width (0..1 of the final
    ribbon, which insets from the panel edges); the notched
    ends read as a banner by shape. Height is fixed around the
    title center so the ribbon never reaches the rule or the
    summary row. An empty tuple at fraction 0 (nothing to draw).
    """
    fraction = max(0.0, min(1.0, fraction))
    if fraction <= 0:
        return ()
    _left, _top, width, _height = panel
    cx, cy = title_center
    half = round((width // 2 - 48) * fraction)
    half_h = 23  # bottom edge stays above the title rule
    notch = 10
    return (
        (cx - half, cy - half_h),
        (cx + half, cy - half_h),
        (cx + half - notch, cy),
        (cx + half, cy + half_h),
        (cx - half, cy + half_h),
        (cx - half + notch, cy),
    )


def corner_ticks(
    rect: Rect, *, length: int = 12, inset: int = 3
) -> tuple[tuple[Point, Point], ...]:
    """L-shaped corner tick segments framing the summary row.

    Eight segments (two per corner), inset from the row border
    so the ticks and the border read as a double frame — a
    shape cue that survives every palette and renderer.
    """
    left, top, width, height = rect
    x0, y0 = left + inset, top + inset
    x1, y1 = left + width - inset - 1, top + height - inset - 1
    return (
        ((x0, y0), (x0 + length, y0)),
        ((x0, y0), (x0, y0 + length)),
        ((x1, y0), (x1 - length, y0)),
        ((x1, y0), (x1, y0 + length)),
        ((x0, y1), (x0 + length, y1)),
        ((x0, y1), (x0, y1 - length)),
        ((x1, y1), (x1 - length, y1)),
        ((x1, y1), (x1, y1 - length)),
    )


def summary_accent_rect(share_rect: Rect) -> Rect:
    """Accent bar inside the summary row's left edge.

    A filled vertical bar (shape, not color alone) marking the
    share line as the row to copy; inset so it never touches
    the row border or the centered text.
    """
    left, top, _width, height = share_rect
    return (left + 5, top + 4, 4, height - 8)
