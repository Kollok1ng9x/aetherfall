"""Boss health bar + intro banner math (presentation only).

Pure and headless: no pygame, no gameplay RNG, nothing saved, and
no rule ever reads this state. The tracker answers one question
per frame -- "what, if anything, should the boss bar/banner show?"

Reveal contract (the important part): nothing shows until the
boss has actually been *seen* (its tile in the hero's field of
view) on this floor. Before that the view is empty -- not even
the boss's name -- so the bar can never leak an unseen boss.
Once seen, the bar latches for as long as the boss lives, even
if it steps out of view: it shows name + HP only, never a
position, so it cannot track the boss through walls. The first
sighting also starts a brief intro banner naming the boss.

Reduced motion: the banner appears steady (full alpha, no slide)
for its whole duration and then simply goes away. Otherwise it
slides/fades in quickly and fades out at the end. Meaning is
never color alone: the renderer pairs the fill with a hollow
eight-point star (the minimap boss shape), a ``BOSS`` label, the
boss's name, numeric ``HP n/max``, and segment ticks.
"""

from __future__ import annotations

from dataclasses import dataclass

BANNER_DURATION_MS = 2800
BANNER_SLIDE_MS = 280
BANNER_FADE_IN_MS = 160
BANNER_FADE_OUT_MS = 500
BANNER_SLIDE_PX = 18

# Segment ticks across the fill: minor every tenth, so the fill
# level reads by position against fixed marks, not color alone.
TICK_FRACTIONS = tuple(index / 10 for index in range(1, 10))


def hp_fraction(hp: int, max_hp: int) -> float:
    """Clamped 0..1 boss HP fraction (0 for a degenerate max)."""
    if max_hp <= 0:
        return 0.0
    return max(0.0, min(1.0, hp / max_hp))


def bar_label(name: str, hp: int, max_hp: int) -> str:
    """Text-first bar label: role, name, and exact HP numbers."""
    return f"BOSS — {name}   HP {max(0, hp)}/{max(0, max_hp)}"


def banner_lines(
    name: str, subtitle: str = "Stairs sealed until it falls."
) -> tuple[str, str]:
    """Intro banner title + subtitle for a first sighting."""
    return (f"BOSS — {name}", subtitle)


def filled_px(inner_width: int, hp: int, max_hp: int) -> int:
    """Fill width in px; a living boss always shows a sliver."""
    if inner_width <= 0 or hp <= 0 or max_hp <= 0:
        return 0
    return max(2, round(inner_width * hp_fraction(hp, max_hp)))


def banner_motion(
    elapsed_ms: int, *, reduced_motion: bool = False
) -> tuple[int, int]:
    """(alpha 0..255, y offset px) for the banner at ``elapsed_ms``.

    Alpha 0 means "do not draw" (before the start or after the
    duration). Reduced motion is steady: full alpha, zero offset,
    for the whole banner -- no slide, no fade.
    """
    if elapsed_ms < 0 or elapsed_ms >= BANNER_DURATION_MS:
        return (0, 0)
    if reduced_motion:
        return (255, 0)
    alpha = 255
    if elapsed_ms < BANNER_FADE_IN_MS:
        alpha = round(255 * elapsed_ms / BANNER_FADE_IN_MS)
    remaining = BANNER_DURATION_MS - elapsed_ms
    if remaining < BANNER_FADE_OUT_MS:
        alpha = min(alpha, round(255 * remaining / BANNER_FADE_OUT_MS))
    if elapsed_ms < BANNER_SLIDE_MS:
        # Ease-out slide down into place.
        progress = elapsed_ms / BANNER_SLIDE_MS
        offset = -round(BANNER_SLIDE_PX * (1.0 - progress) ** 2)
    else:
        offset = 0
    # Never 0 inside the duration: the first sighting frame shows.
    return (max(1, min(255, alpha)), offset)


def bar_rect(
    board_width: int,
    *,
    large_text: bool = False,
    low_hp_plate: bool = False,
) -> tuple[int, int, int, int]:
    """Slim bar rect centered at the top of the board.

    Drops below the low-HP plate when that is showing so the two
    top-center cues never cover each other. Large text gets a
    taller bar for the bigger bold font.
    """
    width = max(0, min(680, board_width - 96))
    height = 44 if large_text else 36
    top = 52 if low_hp_plate else 8
    if large_text and low_hp_plate:
        top = 56
    return ((board_width - width) // 2, top, width, height)


def banner_rect(
    board_width: int,
    *,
    large_text: bool = False,
    offset_y: int = 0,
    low_hp_plate: bool = False,
) -> tuple[int, int, int, int]:
    """Intro banner rect, centered under the bar."""
    width = max(0, min(640, board_width - 160))
    height = 84 if large_text else 68
    bar = bar_rect(
        board_width, large_text=large_text, low_hp_plate=low_hp_plate
    )
    top = bar[1] + bar[3] + 14 + offset_y
    return ((board_width - width) // 2, top, width, height)


@dataclass(frozen=True)
class BossBarView:
    """What to draw this frame; ``visible=False`` draws nothing."""

    visible: bool = False
    name: str = ""
    hp: int = 0
    max_hp: int = 0
    fraction: float = 0.0
    label: str = ""
    banner_alpha: int = 0
    banner_offset_y: int = 0
    banner_title: str = ""
    banner_subtitle: str = ""

    @property
    def banner_visible(self) -> bool:
        return self.visible and self.banner_alpha > 0


class BossBarTracker:
    """Per-encounter seen latch + banner clock (transient).

    One tracker per game, reset on every new floor. An encounter
    is identified by (level, boss key/name); a different boss (or
    no living boss) clears the latch, so a later boss floor --
    or a fresh run reaching the same boss -- banners afresh.
    """

    def __init__(self) -> None:
        self._encounter: tuple[int, str] | None = None
        self._seen = False
        self._banner_started_ms: int | None = None

    def reset(self) -> None:
        self._encounter = None
        self._seen = False
        self._banner_started_ms = None

    @property
    def seen(self) -> bool:
        """Whether the current boss has been sighted this floor."""
        return self._seen

    def observe(
        self,
        *,
        level: int,
        boss_key: str,
        boss_name: str,
        hp: int,
        max_hp: int,
        boss_visible: bool,
        now_ms: int,
        reduced_motion: bool = False,
        banner_subtitle: str = "Stairs sealed until it falls.",
    ) -> BossBarView:
        """Fold one frame's boss facts into the view to draw.

        Call only while play is on screen (not in the menu), so
        the banner clock starts on the first frame the player
        can actually see the boss. A dead/absent boss (hp <= 0)
        hides everything and clears the latch.
        """
        if hp <= 0 or max_hp <= 0 or not boss_name:
            self.reset()
            return BossBarView()
        encounter = (level, boss_key or boss_name)
        if encounter != self._encounter:
            self._encounter = encounter
            self._seen = False
            self._banner_started_ms = None
        if boss_visible and not self._seen:
            self._seen = True
            self._banner_started_ms = now_ms
        if not self._seen:
            # Never reveal an unseen boss: no name, no HP, nothing.
            return BossBarView()
        alpha, offset = (0, 0)
        if self._banner_started_ms is not None:
            # Clock restarted (tests, new session): re-arm the
            # banner from this frame rather than going negative.
            self._banner_started_ms = min(self._banner_started_ms, now_ms)
            alpha, offset = banner_motion(
                now_ms - self._banner_started_ms,
                reduced_motion=reduced_motion,
            )
        title, subtitle = banner_lines(boss_name, banner_subtitle)
        return BossBarView(
            visible=True,
            name=boss_name,
            hp=hp,
            max_hp=max_hp,
            fraction=hp_fraction(hp, max_hp),
            label=bar_label(boss_name, hp, max_hp),
            banner_alpha=alpha,
            banner_offset_y=offset,
            banner_title=title if alpha > 0 else "",
            banner_subtitle=subtitle if alpha > 0 else "",
        )
