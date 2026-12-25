"""Boss intro cinematic math (presentation only).

Pure and headless: no pygame, no gameplay RNG, nothing saved, and
no rule ever reads this state. When a boss first becomes visible
on a floor, a brief (~1.2s) cinematic plays over the board:
letterbox bars slide in from the top and bottom edges while a
name banner fades/slides into the center, then both leave. It
complements the persistent boss bar/banner (``core/boss_bar.py``)
and the on-tile first-sight ring (``core/sprite_animation.py``);
the tracker here owns only the letterbox moment.

Reveal contract (shared with the boss bar): nothing shows until
the boss has actually been *seen* (its tile in the hero's field
of view) on this floor, so the cinematic can never leak an
unseen boss's name. It plays once per encounter -- a different
boss, a new floor, or a reset re-arms it.

Accessibility, by construction:

* Any keypress skips it (``BossIntroTracker.skip``); the front
  end consumes that key, so a mashed key can never also move the
  hero while the bars cover part of the board. The game is
  turn-based and input never waits on the animation, so skipping
  (or not) can never spend a turn.
* Reduced motion: a static banner at full alpha for the whole
  duration -- no letterbox bars, no slide, no fade.
* Effects intensity 0: no intro at all. The first sighting is
  still latched, so raising the intensity mid-fight does not
  replay it. Intensity 50 halves the bar height; the banner
  (text/shape information) stays full strength at any nonzero
  intensity.
* Meaning is never color alone: the banner carries a ``BOSS``
  label, the boss's name, the sealed-stairs line, a skip hint,
  hollow eight-point stars (the minimap boss shape), a diamond
  accent row, and hatched inner edges on the letterbox bars.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.effects import normalize_effects_intensity

# Total cinematic length: long enough to read the name, short
# enough to never feel like a cutscene tax on a boss floor.
INTRO_DURATION_MS = 1200
BAR_IN_MS = 240
BAR_OUT_MS = 300
BANNER_FADE_IN_MS = 160
BANNER_SLIDE_MS = 280
BANNER_SLIDE_PX = 14

# Letterbox bar height at full intensity, capped so the bars can
# never cover more than about a fifth of the board between them.
MAX_BAR_PX = 64

SKIP_HINT = "Press any key to skip."


def intro_lines(name: str) -> tuple[str, str]:
    """Cinematic banner title + subtitle for a first sighting."""
    return (f"BOSS — {name}", "Stairs sealed until it falls.")


def max_bar_px(board_height: int, intensity: object = 100) -> int:
    """Full letterbox bar height for this board/intensity.

    Intensity scales the bars only (50 -> half height, 0 -> no
    bars); the cap keeps a small board mostly visible.
    """
    factor = normalize_effects_intensity(intensity)
    if board_height <= 0 or factor == 0:
        return 0
    cap = min(MAX_BAR_PX, board_height // 5)
    return round(cap * factor / 100)


def intro_motion(
    elapsed_ms: int, *, reduced_motion: bool = False
) -> tuple[float, int, int]:
    """(bar fraction 0..1, banner alpha 0..255, banner y offset px).

    Outside the duration everything is zero (draw nothing).
    Reduced motion is static: no bars at all, full-alpha banner,
    zero offset, for the whole duration. Otherwise the bars ease
    in, hold, and ease out over the last ``BAR_OUT_MS`` while the
    banner fades/slides in and fades out with the bars.
    """
    if elapsed_ms < 0 or elapsed_ms >= INTRO_DURATION_MS:
        return (0.0, 0, 0)
    if reduced_motion:
        return (0.0, 255, 0)
    remaining = INTRO_DURATION_MS - elapsed_ms
    if elapsed_ms < BAR_IN_MS:
        progress = elapsed_ms / BAR_IN_MS
        bar_fraction = 1.0 - (1.0 - progress) ** 3
    elif remaining < BAR_OUT_MS:
        progress = remaining / BAR_OUT_MS
        bar_fraction = progress * progress
    else:
        bar_fraction = 1.0
    alpha = 255
    if elapsed_ms < BANNER_FADE_IN_MS:
        alpha = round(255 * elapsed_ms / BANNER_FADE_IN_MS)
    if remaining < BAR_OUT_MS:
        alpha = min(alpha, round(255 * remaining / BAR_OUT_MS))
    if elapsed_ms < BANNER_SLIDE_MS:
        progress = elapsed_ms / BANNER_SLIDE_MS
        offset = round(BANNER_SLIDE_PX * (1.0 - progress) ** 2)
    else:
        offset = 0
    # Never 0 inside the duration: the first sighting frame shows.
    return (bar_fraction, max(1, min(255, alpha)), offset)


def banner_rect(
    board_width: int,
    board_height: int,
    *,
    large_text: bool = False,
    offset_y: int = 0,
) -> tuple[int, int, int, int]:
    """Cinematic name banner rect, centered on the board."""
    width = max(0, min(640, board_width - 160))
    height = 104 if large_text else 88
    top = (board_height - height) // 2 + offset_y
    top = max(0, min(max(0, board_height - height), top))
    return ((board_width - width) // 2, top, width, height)


def hatch_xs(width: int, *, spacing: int = 18) -> tuple[int, ...]:
    """X positions for the diagonal hatch ticks on a bar edge.

    A fixed pattern (not color) marks the letterbox edge, so the
    bars read as a deliberate frame in either palette/renderer.
    """
    if width <= 0 or spacing <= 0:
        return ()
    return tuple(range(spacing // 2, width, spacing))


def diamond_centers(
    rect: tuple[int, int, int, int], *, count: int = 5
) -> tuple[tuple[int, int], ...]:
    """Centers for the banner's diamond accent row (bottom edge)."""
    left, top, width, height = rect
    if width <= 0 or height <= 0 or count <= 0:
        return ()
    y = top + height - 10
    if count == 1:
        return ((left + width // 2, y),)
    span = min(width - 120, 40 * (count - 1))
    start = left + (width - span) // 2
    step = span / (count - 1)
    return tuple((round(start + step * index), y) for index in range(count))


@dataclass(frozen=True)
class BossIntroView:
    """What to draw this frame; ``visible=False`` draws nothing."""

    visible: bool = False
    name: str = ""
    title: str = ""
    subtitle: str = ""
    skip_hint: str = ""
    bar_height_px: int = 0
    banner_alpha: int = 0
    banner_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    progress: float = 0.0
    reduced_motion: bool = False


class BossIntroTracker:
    """Per-encounter first-sight latch + cinematic clock (transient).

    One tracker per game, reset on every new floor. An encounter
    is identified by (level, boss key/name); a different boss (or
    no living boss) clears the latch, so a later boss floor -- or
    a fresh run reaching the same boss -- plays afresh.
    """

    def __init__(self) -> None:
        self._encounter: tuple[int, str] | None = None
        self._seen = False
        self._started_ms: int | None = None
        self._done = False

    def reset(self) -> None:
        self._encounter = None
        self._seen = False
        self._started_ms = None
        self._done = False

    @property
    def seen(self) -> bool:
        """Whether the current boss has been sighted this floor."""
        return self._seen

    @property
    def active(self) -> bool:
        """Whether the cinematic has started and not finished."""
        return self._started_ms is not None and not self._done

    def skip(self, now_ms: int | None = None) -> bool:
        """End the cinematic now; True if a keypress was consumed.

        An already-finished cinematic (expired by ``now_ms``)
        returns False so the keypress acts normally instead of
        being eaten by an animation nobody can see anymore.
        """
        if not self.active:
            return False
        if (
            now_ms is not None
            and self._started_ms is not None
            and now_ms - self._started_ms >= INTRO_DURATION_MS
        ):
            self._done = True
            return False
        self._done = True
        return True

    def observe(
        self,
        *,
        level: int,
        boss_key: str,
        boss_name: str,
        boss_visible: bool,
        now_ms: int,
        board_width: int,
        board_height: int,
        reduced_motion: bool = False,
        intensity: object = 100,
        large_text: bool = False,
    ) -> BossIntroView:
        """Fold one frame's boss facts into the view to draw.

        Call only while play is on screen (not in the menu), so
        the clock starts on the first frame the player can
        actually see the boss. Intensity 0 latches the sighting
        but shows nothing, ever, for this encounter.
        """
        if not boss_name:
            self.reset()
            return BossIntroView()
        encounter = (level, boss_key or boss_name)
        if encounter != self._encounter:
            self._encounter = encounter
            self._seen = False
            self._started_ms = None
            self._done = False
        if boss_visible and not self._seen:
            self._seen = True
            self._started_ms = now_ms
            if normalize_effects_intensity(intensity) == 0:
                # No intro at intensity 0 -- and no replay if the
                # player raises the intensity mid-fight.
                self._done = True
        if normalize_effects_intensity(intensity) == 0:
            # No intro at intensity 0 -- and no replay if the
            # player raises the intensity mid-fight. Checked
            # every frame so dropping to 0 mid-intro ends it.
            if self._seen:
                self._done = True
            return BossIntroView()
        if not self._seen or self._done or self._started_ms is None:
            # Never reveal an unseen boss: no name, nothing.
            return BossIntroView()
        # Clock restarted (tests, new session): re-arm from this
        # frame rather than going negative.
        self._started_ms = min(self._started_ms, now_ms)
        elapsed = now_ms - self._started_ms
        if elapsed >= INTRO_DURATION_MS:
            self._done = True
            return BossIntroView()
        bar_fraction, alpha, offset = intro_motion(
            elapsed, reduced_motion=reduced_motion
        )
        title, subtitle = intro_lines(boss_name)
        return BossIntroView(
            visible=True,
            name=boss_name,
            title=title,
            subtitle=subtitle,
            skip_hint=SKIP_HINT,
            bar_height_px=round(
                max_bar_px(board_height, intensity) * bar_fraction
            ),
            banner_alpha=alpha,
            banner_rect=banner_rect(
                board_width,
                board_height,
                large_text=large_text,
                offset_y=offset,
            ),
            progress=elapsed / INTRO_DURATION_MS,
            reduced_motion=reduced_motion,
        )
