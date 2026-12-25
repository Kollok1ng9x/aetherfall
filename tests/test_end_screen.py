"""Headless tests for victory/death end-screen polish.

Presentation only: pure math in ``core/end_screen.py``
(hash-scattered, no RNG stream), drawing in ``menu_render.py``,
entrance clock stamped by ``main.draw``. These tests pin the
staggered entrance (alpha floors, settled/reduced-motion
stillness), outcome shape cues (star/up-chevron vs
diamond/down-chevron), ember/ash bounds and caps, summary-row
frame geometry, and gameplay/save invariance. Banner text and
input are unchanged; no run ends in victory yet, so the victory
banner is exercised directly through the renderer.
"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.end_screen import (
    EMBER_COUNT_FALLEN,
    EMBER_COUNT_VICTORY,
    ENTRANCE_MS,
    MAX_EMBER_ALPHA_FALLEN,
    MAX_EMBER_ALPHA_VICTORY,
    MAX_GLOW_ALPHA_FALLEN,
    MAX_GLOW_ALPHA_VICTORY,
    MIN_FOOTER_ALPHA,
    MIN_PANEL_ALPHA,
    MIN_SUMMARY_ALPHA,
    MIN_TITLE_ALPHA,
    SCRIM_ALPHA_FALLEN,
    SCRIM_ALPHA_VICTORY,
    chevron_points,
    corner_ticks,
    emblem_points,
    end_screen_particles,
    end_screen_state,
    normalize_outcome,
    ribbon_points,
    summary_accent_rect,
)
from aetherfall.main import (
    GRID_HEIGHT,
    GRID_WIDTH,
    HUD_HEIGHT,
    TILE_SIZE,
    Game,
    draw,
)
from aetherfall.menu_render import draw_end_banner, draw_victory_banner

BOARD = (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE)
PANEL = (150, 240, 760, 182)
LINES = [
    "You have fallen",
    "Aetherfall v0.26.0 · Normal · depth 3 · 12 kills · seed 1234",
    "Press R to try again. H shows past runs.",
]


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((64, 64))
    yield
    pygame.quit()


def test_normalize_outcome_defaults_to_fallen():
    assert normalize_outcome("victory") == "victory"
    assert normalize_outcome("fallen") == "fallen"
    for junk in ("abandoned", "", None, 42, object()):
        assert normalize_outcome(junk) == "fallen"


def test_entrance_staggers_from_readable_floors_to_settled():
    first = end_screen_state(0)
    assert not first.settled and first.progress == 0.0
    # First frame is already plainly readable, never invisible.
    assert first.panel_alpha == MIN_PANEL_ALPHA
    assert first.title_alpha == MIN_TITLE_ALPHA
    assert first.summary_alpha == MIN_SUMMARY_ALPHA
    assert first.footer_alpha == MIN_FOOTER_ALPHA
    assert first.panel_y_offset > 0 and first.rule_fraction == 0.0
    # Stages settle in order: panel, title, summary, footer.
    mid = end_screen_state(500)
    assert first.panel_alpha < mid.panel_alpha <= 255
    assert mid.title_alpha > first.title_alpha
    assert 0.0 < mid.rule_fraction < 1.0
    assert mid.footer_alpha == MIN_FOOTER_ALPHA  # footer last
    settled = end_screen_state(ENTRANCE_MS)
    assert settled.settled and settled.progress == 1.0
    assert settled.panel_alpha == settled.title_alpha == 255
    assert settled.summary_alpha == settled.footer_alpha == 255
    assert settled.panel_y_offset == settled.title_y_offset == 0
    assert settled.summary_y_offset == settled.footer_y_offset == 0
    assert settled.rule_fraction == settled.ribbon_fraction == 1.0
    assert settled.emblem_alpha == 255 and settled.emblem_scale == 1.0
    # Past the entrance (and negative junk) stays settled/sane.
    assert end_screen_state(999_999).settled
    assert end_screen_state(-50).panel_alpha == MIN_PANEL_ALPHA
    # Monotonic: nothing ever fades back out during the entrance.
    alphas = [
        end_screen_state(ms).summary_alpha
        for ms in range(0, ENTRANCE_MS + 1, 100)
    ]
    assert alphas == sorted(alphas)


def test_none_and_reduced_motion_resolve_settled_and_static():
    settled = end_screen_state(ENTRANCE_MS, now_ms=5_000)
    assert end_screen_state(None, now_ms=5_000) == settled
    for elapsed in (0, 300, ENTRANCE_MS):
        still = end_screen_state(
            elapsed, now_ms=1_000, reduced_motion=True
        )
        assert still.settled and still.panel_alpha == 255
        assert still.panel_y_offset == 0
        # Glow is one static ring under reduced motion.
        assert still.glow_alpha == end_screen_state(
            elapsed, now_ms=999_999, reduced_motion=True
        ).glow_alpha


def test_outcomes_differ_by_shape_scrim_and_glow_caps():
    victory = end_screen_state(None, "victory", now_ms=5_000)
    fallen = end_screen_state(None, "fallen", now_ms=5_000)
    assert victory.emblem_kind == "star"
    assert fallen.emblem_kind == "diamond"
    assert victory.scrim_alpha == SCRIM_ALPHA_VICTORY
    assert fallen.scrim_alpha == SCRIM_ALPHA_FALLEN
    assert victory.scrim_alpha < fallen.scrim_alpha
    for now_ms in range(0, 20_000, 733):
        v = end_screen_state(None, "victory", now_ms=now_ms)
        f = end_screen_state(None, "fallen", now_ms=now_ms)
        assert 0 < v.glow_alpha <= MAX_GLOW_ALPHA_VICTORY
        assert 0 < f.glow_alpha <= MAX_GLOW_ALPHA_FALLEN
        assert 2 <= v.glow_radius <= 3


def test_particles_bounded_deterministic_capped_and_scaled():
    for outcome, total, cap in (
        ("victory", EMBER_COUNT_VICTORY, MAX_EMBER_ALPHA_VICTORY),
        ("fallen", EMBER_COUNT_FALLEN, MAX_EMBER_ALPHA_FALLEN),
    ):
        for now_ms in (0, 5_000, 60_000, 3_600_000):
            particles = end_screen_particles(now_ms, PANEL, outcome)
            assert particles == end_screen_particles(
                now_ms, PANEL, outcome
            )
            assert 0 < len(particles) <= total
            assert {kind for *_, kind in particles} == {0, 1}
            for x, y, alpha, radius, _kind in particles:
                assert PANEL[0] < x < PANEL[0] + PANEL[2]
                assert PANEL[1] < y < PANEL[1] + PANEL[3]
                assert 0 < alpha <= cap
                assert radius in (1, 2)
        # Intensity scales only the count; 0 means no specks.
        assert end_screen_particles(5_000, PANEL, outcome,
                                    intensity=0) == ()
        half = end_screen_particles(5_000, PANEL, outcome, intensity=50)
        full = end_screen_particles(5_000, PANEL, outcome, intensity=100)
        assert 0 < len(half) <= len(full)
    # Victory embers are denser/brighter than fallen ash.
    assert EMBER_COUNT_VICTORY > EMBER_COUNT_FALLEN
    assert MAX_EMBER_ALPHA_VICTORY > MAX_EMBER_ALPHA_FALLEN


def test_particles_move_but_reduced_motion_is_static():
    for outcome in ("victory", "fallen"):
        early = end_screen_particles(1_000, PANEL, outcome)
        later = end_screen_particles(9_000, PANEL, outcome)
        assert early != later  # embers rise / ash sinks, dust sways
        still = end_screen_particles(
            1_000, PANEL, outcome, reduced_motion=True
        )
        assert still == end_screen_particles(
            999_999, PANEL, outcome, reduced_motion=True
        )


def test_emblem_and_chevron_shapes_carry_the_outcome():
    center = (400, 300)
    star = emblem_points(center, "victory")
    diamond = emblem_points(center, "fallen")
    assert len(star) == 10 and len(diamond) == 4
    for points in (star, diamond):
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        assert min(xs) < center[0] < max(xs)
        assert min(ys) < center[1] < max(ys)
    # Entrance scale shrinks both emblems toward the center.
    small = emblem_points(center, "victory", scale=0.6)
    assert max(p[0] for p in small) < max(p[0] for p in star)
    up = chevron_points(center, "victory")
    down = chevron_points(center, "fallen")
    assert up[1][1] < up[0][1]  # apex up
    assert down[1][1] > down[0][1]  # apex down
    assert up[1][0] == down[1][0] == center[0]


def test_ribbon_expands_inside_panel_and_summary_frame_geometry():
    title_center = (PANEL[0] + PANEL[2] // 2, PANEL[1] + 40)
    assert ribbon_points(PANEL, title_center, 0.0) == ()
    narrow = ribbon_points(PANEL, title_center, 0.4)
    full = ribbon_points(PANEL, title_center, 1.0)
    assert len(full) == 6  # notched banner ends
    for points in (narrow, full):
        for x, y in points:
            assert PANEL[0] < x < PANEL[0] + PANEL[2]
            assert PANEL[1] < y < PANEL[1] + PANEL[3]
    assert max(p[0] for p in narrow) < max(p[0] for p in full)
    share = (PANEL[0] + 18, PANEL[1] + 90, PANEL[2] - 36, 28)
    ticks = corner_ticks(share)
    assert len(ticks) == 8
    for start, end in ticks:
        for x, y in (start, end):
            assert share[0] < x < share[0] + share[2]
            assert share[1] < y < share[1] + share[3]
    accent = summary_accent_rect(share)
    assert share[0] < accent[0]
    assert accent[0] + accent[2] < share[0] + share[2] // 2
    assert share[1] < accent[1]
    assert accent[1] + accent[3] < share[1] + share[3]


def _banner_frame(*, outcome="fallen", elapsed_ms=None, now_ms=5_000,
                  large=False, palette="default", mode="sprites",
                  reduced=False, intensity=100, lines=None):
    screen = pygame.Surface(BOARD)
    screen.fill((24, 24, 36))
    draw_end_banner(
        screen, lines or LINES, board_size=BOARD,
        text_color=(230, 230, 230), large_text=large,
        palette=palette, mode=mode, now_ms=now_ms,
        reduced_motion=reduced, outcome=outcome,
        elapsed_ms=elapsed_ms, intensity=intensity,
    )
    return pygame.image.tobytes(screen, "RGB")


def test_draw_end_banner_all_modes_outcomes_and_stages():
    for outcome in ("victory", "fallen"):
        for large in (False, True):
            for palette in ("default", "colorblind", "high_contrast"):
                for mode in ("sprites", "shapes"):
                    for elapsed in (0, 400, ENTRANCE_MS, None):
                        frame = _banner_frame(
                            outcome=outcome, elapsed_ms=elapsed,
                            large=large, palette=palette, mode=mode,
                        )
                        assert frame != bytes(len(frame))
    # Victory and fallen read differently even in shapes mode
    # (emblem/chevron shape, not color alone).
    assert _banner_frame(outcome="victory", mode="shapes") != \
        _banner_frame(outcome="fallen", mode="shapes")
    # The entrance actually animates; settled differs from first.
    assert _banner_frame(elapsed_ms=0) != _banner_frame(elapsed_ms=None)
    assert _banner_frame(elapsed_ms=300) != \
        _banner_frame(elapsed_ms=900)
    # Reduced motion: static across elapsed and clock.
    assert _banner_frame(elapsed_ms=0, now_ms=1_000, reduced=True) == \
        _banner_frame(elapsed_ms=900, now_ms=9_000, reduced=True)
    # Intensity 0 drops the specks but keeps the banner.
    assert _banner_frame(intensity=0) != _banner_frame(intensity=100)
    # The victory wrapper draws the victory treatment.
    screen = pygame.Surface(BOARD)
    screen.fill((24, 24, 36))
    draw_victory_banner(
        screen, LINES, board_size=BOARD, text_color=(230, 230, 230),
        large_text=False, palette="default", mode="sprites",
        now_ms=5_000, reduced_motion=False,
    )
    assert pygame.image.tobytes(screen, "RGB") == \
        _banner_frame(outcome="victory")


def _game_frame(game, *, renderer="sprites", now_ms=5_000):
    screen = pygame.Surface((BOARD[0], BOARD[1] + HUD_HEIGHT))
    draw(screen, game, pygame.font.SysFont(None, 20),
         renderer=renderer, now_ms=now_ms)
    return pygame.image.tobytes(screen, "RGB")


def test_death_entrance_via_draw_and_state_invariance():
    game = Game(seed=1234)
    game.player.hp = 0
    # Settle the run-stats sync once: the banner footer carries the
    # stats mini summary, and the direct HP cut is recorded as
    # damage taken on first read. Draws afterwards must not move it.
    lines_before = game.death_banner_lines()
    before = (game.turn_count, game.seed, game.level,
              game.player.position, game.enemies_defeated)
    first = _game_frame(game, now_ms=10_000)
    assert game._end_screen_started_ms == 10_000
    mid = _game_frame(game, now_ms=10_400)
    settled = _game_frame(game, now_ms=10_000 + ENTRANCE_MS + 5_000)
    assert first != mid != settled
    assert before == (game.turn_count, game.seed, game.level,
                      game.player.position, game.enemies_defeated)
    # Banner text is untouched by the polish.
    assert game.death_banner_lines() == lines_before
    # Coming back alive re-arms the entrance for the next death.
    game.player.hp = game.player.max_hp
    _game_frame(game, now_ms=20_000)
    assert game._end_screen_started_ms is None
    # Reduced-motion death frame is static from the first frame.
    still = Game(seed=1234, reduced_motion=True)
    still.player.hp = 0
    assert _game_frame(still, now_ms=1_000) == \
        _game_frame(still, now_ms=9_000)
