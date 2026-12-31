"""Run-seed parsing: shared seeds reproduce a run exactly.

A seed is a non-negative integer up to ``MAX_SEED``. The death summary
prints the run's seed; entering that seed (``--seed`` on the command
line, or the seed entry on the difficulty menu) with the same
difficulty reproduces floor 1's layout and spawns exactly, because
every floor derives deterministically from the run seed.

Invalid input never crashes the game: :func:`parse_seed` raises a
readable :class:`ValueError`, and :func:`resolve_seed` turns that into
a message plus a freshly rolled random seed, so a typo costs the
player a message, not the run.

The daily run is the same idea with a shared seed: everyone who
starts a daily run on the same calendar date gets the seed
``YYYYMMDD`` for that date (2026-12-19 -> ``20261219``), so daily
runs can be compared and reproduced later by entering that seed.

The weekly challenge (``core/weekly_challenges.py``) is the daily's
sibling at week scale: everyone who starts it in the same ISO week
gets the seed ``YYYYWW`` for that week (2026-12-31 -> ``202653``).
"""

from __future__ import annotations

import random
import re
from datetime import date

MAX_SEED = 2**31 - 1

_SEED_PATTERN = re.compile(r"[0-9]+")


def daily_seed(on: date | None = None) -> int:
    """The daily-run seed for a date: ``YYYYMMDD`` as an integer.

    ``on`` is injectable so tests (and a future date picker) never
    depend on the wall clock; it defaults to today, local time.
    The result always fits the entered-seed range, so a daily seed
    can be re-entered manually on any later day.
    """
    day = on if on is not None else date.today()
    return day.year * 10000 + day.month * 100 + day.day


def weekly_seed(on: date | None = None) -> int:
    """The weekly-challenge seed for a date: ``YYYYWW`` as an integer.

    ``YYYY`` is the ISO week-numbering year and ``WW`` the ISO
    week (01-53) containing ``on``, so everyone who starts the
    weekly challenge in the same ISO week gets the same seed
    (2026-12-31 -> ``202653``), the weekly sibling of
    :func:`daily_seed`. ``on`` is injectable for the same reason
    the daily's is; it defaults to today, local time. The result
    always fits the entered-seed range, so a weekly seed can be
    re-entered manually on any later week.
    """
    day = on if on is not None else date.today()
    iso_year, iso_week, _weekday = day.isocalendar()
    return iso_year * 100 + iso_week


def random_seed(rng: random.Random | None = None) -> int:
    """A fresh seed in the same range entered seeds must fall in."""
    source = rng if rng is not None else random
    return source.randint(0, MAX_SEED)


def parse_seed(value: object) -> int:
    """Parse an entered seed, raising ``ValueError`` with a reason.

    Accepts an int or a string of decimal digits (surrounding space
    and leading zeros are fine). Rejects booleans, floats, signs,
    embedded spaces/underscores, empty text, and out-of-range values.
    """
    if isinstance(value, bool):
        # ValueError for every invalid seed: callers catch one type.
        raise ValueError("Seed must be a whole number.")  # noqa: TRY004
    if isinstance(value, int):
        seed = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("Invalid seed: enter a whole number.")
        if _SEED_PATTERN.fullmatch(text) is None:
            raise ValueError(
                f"Invalid seed {value!r}: digits only, 0 to {MAX_SEED}."
            )
        # Leading zeros are fine, however many: judge the length of
        # the significant digits, not the padded text.
        significant = text.lstrip("0") or "0"
        if len(significant) > len(str(MAX_SEED)):
            raise ValueError(f"Seed must be between 0 and {MAX_SEED}.")
        seed = int(significant)
    else:
        # ValueError for every invalid seed: callers catch one type.
        raise ValueError("Seed must be a whole number.")  # noqa: TRY004
    if not 0 <= seed <= MAX_SEED:
        raise ValueError(f"Seed must be between 0 and {MAX_SEED}.")
    return seed


def resolve_seed(
    value: object = None,
    *,
    rng: random.Random | None = None,
) -> tuple[int, str | None]:
    """Resolve an optional entered seed to ``(seed, message)``.

    ``None`` means no seed was entered: a random seed is rolled with
    no message. A valid seed is used as-is. An invalid seed is
    rejected with a readable message and a random seed is used
    instead, exactly as the menu and ``--seed`` flag promise.
    """
    if value is None:
        return random_seed(rng), None
    try:
        return parse_seed(value), None
    except ValueError as error:
        seed = random_seed(rng)
        return seed, f"{error} Using random seed {seed}."
