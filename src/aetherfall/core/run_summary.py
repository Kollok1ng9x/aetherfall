"""End-of-run summary screen: a finished run as readable rows.

Pure and headless. ``Game`` gathers the run's tracked numbers
(``core/run_stats.py`` totals and event counters) plus localized
labels from the ``summary_*`` keys in ``core/i18n.py``; this module
only lays them out as ``Label: value`` rows, so the layout is
testable without a Game and every word lives in the string table.

The optional-feature rows (Aether Fonts channeled, Sealed Vaults
opened, cursed floors survived, Forge Shrine imbues, secret rooms
found, gambler's chests played, victory loop reached) appear only when the run actually
met the feature, and the
score row only for scored runs (a
non-default mode or a banked victory) — the same rule the share
line follows. Everything else is always shown, zeroes included:
a quiet run's summary should still read as a complete report.

A daily run's seed row is replaced by a daily line naming the
run as a daily and giving its calendar date (the seed rides
along, so the run stays reproducible) — the row count is the
same either way, so the panel budget never grows. A weekly
challenge run's seed row is replaced the same way by a weekly
line naming its ISO week.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RunSummary:
    """One finished run's report data (strings pre-localized)."""

    title: str
    outcome: str
    hero_line: str
    depth_label: str
    depth: int
    turns: int
    duration: str
    kills: int
    damage_dealt: int
    damage_taken: int
    items_used: int
    gold_earned: int
    bosses_defeated: int
    relics_taken: int
    fonts_channeled: int
    vaults_opened: int
    cursed_floors_survived: int
    hero_level_line: str
    score: int | None
    seed: int
    footer: str
    # Additive: older constructions (and older tests) omit it.
    forge_imbues: int = 0
    # Additive: secret rooms discovered this run.
    secrets_found: int = 0
    # Additive: gambler's chests played this run.
    gambles_played: int = 0
    # Additive: wishes made at wishing wells this run.
    wishes_made: int = 0
    # Additive: victory loop reached (core/victory_loop.py); the
    # loop row appears only for a run that descended into a loop.
    loop_count: int = 0
    # Pre-localized "Daily run: <date> (seed <seed>)" line for a
    # daily run; replaces the plain seed row when set.
    daily_line: str | None = None
    # Pre-localized "Weekly run: week <week> (seed <seed>)" line
    # for a weekly challenge run; replaces the plain seed row
    # when set (a run is never both daily and weekly).
    weekly_line: str | None = None


def run_summary_lines(
    summary: RunSummary, labels: dict[str, str]
) -> list[str]:
    """Overlay rows for the summary screen, title first."""
    lines = [
        summary.title,
        summary.outcome,
        summary.hero_line,
        f"{summary.depth_label}: {summary.depth}",
        f"{labels['turns']}: {summary.turns}",
        f"{labels['time']}: {summary.duration}",
        f"{labels['kills']}: {summary.kills}",
        f"{labels['damage_dealt']}: {summary.damage_dealt}",
        f"{labels['damage_taken']}: {summary.damage_taken}",
        f"{labels['gold']}: {summary.gold_earned}",
        f"{labels['items']}: {summary.items_used}",
        f"{labels['bosses']}: {summary.bosses_defeated}",
        f"{labels['relics']}: {summary.relics_taken}",
    ]
    if summary.fonts_channeled > 0:
        lines.append(f"{labels['fonts']}: {summary.fonts_channeled}")
    if summary.vaults_opened > 0:
        lines.append(f"{labels['vaults']}: {summary.vaults_opened}")
    if summary.cursed_floors_survived > 0:
        lines.append(
            f"{labels['cursed']}: {summary.cursed_floors_survived}"
        )
    if summary.forge_imbues > 0:
        lines.append(f"{labels['imbues']}: {summary.forge_imbues}")
    if summary.secrets_found > 0:
        lines.append(f"{labels['secrets']}: {summary.secrets_found}")
    if summary.gambles_played > 0:
        lines.append(f"{labels['gambles']}: {summary.gambles_played}")
    if summary.wishes_made > 0:
        lines.append(f"{labels['wishes']}: {summary.wishes_made}")
    if summary.loop_count > 0:
        lines.append(f"{labels['loop']}: {summary.loop_count}")
    lines.append(summary.hero_level_line)
    if summary.score is not None:
        lines.append(f"{labels['score']}: {summary.score}")
    if summary.daily_line is not None:
        lines.append(summary.daily_line)
    elif summary.weekly_line is not None:
        lines.append(summary.weekly_line)
    else:
        lines.append(f"{labels['seed']}: {summary.seed}")
    lines.append(summary.footer)
    return lines
