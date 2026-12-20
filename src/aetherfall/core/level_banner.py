"""Level-up / rank-up banner: the progression moment, in text.

Pure helpers for the centered banner flashed when the hero gains
a level (core/leveling.py growth applied by the game). The banner
is presentation only: it never blocks input, any keypress dismisses
it (the game clears it in its key handler without consuming the
key), and it fades on its own after ``BANNER_MS``. The title and
subtitle are plain text — "LEVEL UP!" / "Lv 3 — Rank D" or, when
the rank changed on the same level, "RANK UP: D!" — so the moment
reads in every palette and renderer, never by color alone.
"""

from __future__ import annotations

# Total on-screen life: fade in, hold, fade out (~1s, in the same
# spirit as the floor-transition depth banner).
BANNER_MS = 1000
_FADE_IN_MS = 150
_FADE_OUT_MS = 250


def make_banner(
    level: int,
    rank: str,
    *,
    rank_up: bool = False,
    gains: str = "",
) -> tuple[str, str]:
    """(title, subtitle) for a level-up at ``level`` / ``rank``.

    A rank change headlines the banner — the promotion is the
    bigger moment — while the subtitle always names the new level
    and rank, plus the stat gains when given.
    """
    title = f"RANK UP: {rank}!" if rank_up else "LEVEL UP!"
    subtitle = f"Lv {level} — Rank {rank}"
    if gains:
        subtitle += f"  ({gains})"
    return title, subtitle


def banner_alpha(elapsed_ms: int) -> float:
    """Banner opacity 0..1 at ``elapsed_ms`` into its life.

    Quick fade-in, full-strength hold, fade-out at the end; at or
    past ``BANNER_MS`` the banner is gone (alpha 0).
    """
    if elapsed_ms < 0:
        return 0.0
    if elapsed_ms >= BANNER_MS:
        return 0.0
    if elapsed_ms < _FADE_IN_MS:
        return elapsed_ms / _FADE_IN_MS
    fade_start = BANNER_MS - _FADE_OUT_MS
    if elapsed_ms > fade_start:
        return max(0.0, (BANNER_MS - elapsed_ms) / _FADE_OUT_MS)
    return 1.0


def banner_done(elapsed_ms: int) -> bool:
    """True once the banner's life is over at ``elapsed_ms``."""
    return elapsed_ms >= BANNER_MS
