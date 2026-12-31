"""Minimap polish, ported from feat/minimap-polish-2.

The branch was built on the pre-framed-panel minimap (a pulsing
ring around a round hero marker, a beveled border); that renderer
was superseded by the framed-panel generation in
``core/minimap.py`` (breathing diamond hero, biome-tinted frame),
so its pixel tests do not apply here. What was genuinely missing
on main — and is ported — is the shape-first help legend:
``MINIMAP_LEGEND_LINES`` rewritten for the current silhouettes,
carried by the help overlay, with the panel still fitting. The
no-leak check is the branch's, widened to every marker kind the
current ``Game.minimap_markers`` can emit.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall.core.minimap import MARKER_SHAPES, MINIMAP_LEGEND_LINES
from aetherfall.main import (
    GRID_HEIGHT,
    TILE_SIZE,
    Game,
    overlay_panel_rect,
)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((10, 10))
    yield


# -- legend -----------------------------------------------------------


def test_help_carries_shape_first_legend_and_still_fits():
    for large_text in (False, True):
        game = Game(seed=42, large_text=large_text)
        lines = game.help_lines()
        for legend in MINIMAP_LEGEND_LINES:
            assert legend in lines
        font = pygame.font.SysFont(
            None, 24 if large_text else 20, bold=large_text
        )
        (_left, top, width, height), _spacing = overlay_panel_rect(
            lines, large_text=large_text
        )
        assert top + height <= GRID_HEIGHT * TILE_SIZE
        for line in lines:
            assert font.size(line)[0] <= width - 48, line


def test_legend_names_every_marker_shape():
    """Each silhouette in MARKER_SHAPES has a word in the legend.

    Pins the legend to the renderer: a future marker kind whose
    shape word is missing here fails until the legend learns it.
    """
    shape_words = {
        "hero": "diamond",
        "stairs": "stairs",
        "door": "door",
        "shrine": "heal",
        "ward_shrine": "ward",
        "forge_shrine": "anvil",
        "god_shrine": "pentagon",
        "boss": "star",
        "forge": "hexagon",
        "trap": "trap",
        "trap_spent": "dot",
        "secret": "secret",
        "campfire": "kite",
        "seasonal": "octagon",
        "aether_font": "basin",
        "bounty": "crosshair",
        "tinker": "hammer",
        "portal": "hourglass",
        "cartographer": "compass",
        "alchemist": "flask",
        "beastmaster": "claw",
        "jeweler": "gem",
        "wishing_well": "drop",
    }
    # Every current shape kind is accounted for above.
    assert set(shape_words) == set(MARKER_SHAPES)
    text = " ".join(MINIMAP_LEGEND_LINES).lower()
    for kind, word in shape_words.items():
        assert word in text, kind
    # Rendered kinds that are not polygon silhouettes in
    # MARKER_SHAPES: the filled chest square, the merchant's coin
    # ring, the wanderer's hollow circle — plus the rule that
    # markers only ever show explored tiles.
    for word in ("chest", "ring", "merchant", "circle", "explored"):
        assert word in text


# -- no leak ----------------------------------------------------------


def test_unexplored_content_stays_unmarked():
    """Only the hero's own tile may carry a marker when nothing
    else has been explored — every marker kind, not just stairs."""
    game = Game(seed=42)
    game.level = 3
    game._generate_level()
    game.explored = {game.player.position}
    game.visible = {game.player.position}
    markers = game.minimap_markers()
    hero = game.player.position
    if game.stairs != hero:
        assert markers["stairs"] is None
    assert markers["boss"] in (None, hero)
    assert markers["bounty"] in (None, hero)
    assert markers["chest"] in (None, hero)
    assert markers["merchant"] in (None, hero)
    assert markers["aether_font"] in (None, hero)
    for key in (
        "traps",
        "doors",
        "shrines",
        "ward_shrines",
        "features",
        "secrets",
        "forges",
        "campfires",
        "god_shrines",
        "seasonal",
        "npcs",
    ):
        for entry in markers[key]:
            position = entry[0] if isinstance(entry, tuple) else entry
            assert position == hero, (key, entry)
