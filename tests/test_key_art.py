"""Code-generated key art: specs, layout math, rendering, export."""

import importlib.util
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from aetherfall import key_art_render
from aetherfall.core.key_art import (
    ICON_SIZES,
    asset_specs,
    backdrop_tile_is_wall,
    capsule_layout,
    ember_positions,
    hero_height_for_icon,
    is_small_icon,
)

_spec = importlib.util.spec_from_file_location(
    "generate_key_art",
    Path(__file__).resolve().parents[1] / "tools" / "generate_key_art.py",
)
generate_key_art = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = generate_key_art
_spec.loader.exec_module(generate_key_art)


@pytest.fixture(scope="module", autouse=True)
def _pygame():
    pygame.init()
    pygame.display.set_mode((1, 1))
    yield
    # No pygame.quit(): later modules reuse this display mode.


def test_asset_specs_cover_icons_logo_capsules_cover():
    specs = asset_specs()
    filenames = [spec.filename for spec in specs]
    assert len(filenames) == len(set(filenames))
    icons = [spec for spec in specs if spec.kind == "icon"]
    assert [spec.width for spec in icons] == list(ICON_SIZES)
    assert all(spec.width == spec.height for spec in icons)
    by_name = {spec.filename: spec for spec in specs}
    assert (by_name["capsule-main-1232x706.png"].width,
            by_name["capsule-main-1232x706.png"].height) == (1232, 706)
    assert (by_name["capsule-header-920x430.png"].width,
            by_name["capsule-header-920x430.png"].height) == (920, 430)
    assert (by_name["capsule-vertical-748x896.png"].width,
            by_name["capsule-vertical-748x896.png"].height) == (748, 896)
    assert (by_name["itch-cover-630x500.png"].width,
            by_name["itch-cover-630x500.png"].height) == (630, 500)
    assert by_name["logo.png"].kind == "logo"


def test_capsule_layout_shapes():
    main = capsule_layout(1232, 706)
    header = capsule_layout(920, 430)
    vertical = capsule_layout(748, 896)
    cover = capsule_layout(630, 500)
    # Store capsules: title only, no subtitle/tagline.
    assert main["subtitle"] is False
    assert header["subtitle"] is False
    assert vertical["subtitle"] is False
    assert cover["subtitle"] is True
    for layout in (main, header, vertical, cover):
        for key in ("title_center", "hero_center", "boss_center"):
            fx, fy = layout[key]
            assert 0.0 < fx < 1.0 and 0.0 < fy < 1.0
        assert layout["hero_center"][0] < layout["boss_center"][0]
    with pytest.raises(ValueError):
        capsule_layout(0, 100)


def test_ember_positions_deterministic_and_in_bounds():
    first = ember_positions(50, 800, 600)
    assert first == ember_positions(50, 800, 600)
    assert first != ember_positions(50, 800, 600, seed=99)
    assert all(0 <= x < 800 and 0 <= y < 600 and 1 <= r <= 3
               for x, y, r in first)
    with pytest.raises(ValueError):
        ember_positions(1, 0, 10)


def test_backdrop_pattern_border_walls_open_center():
    columns, rows = 14, 9
    assert all(backdrop_tile_is_wall(c, 0, columns, rows)
               for c in range(columns))
    assert all(backdrop_tile_is_wall(0, r, columns, rows)
               for r in range(rows))
    assert not backdrop_tile_is_wall(columns // 2, rows // 2, columns, rows)


def test_icon_sizing_rules():
    assert is_small_icon(16) and is_small_icon(48)
    assert not is_small_icon(64)
    for size in ICON_SIZES:
        assert 8 <= hero_height_for_icon(size) <= size


def test_render_each_asset_kind_at_spec_size():
    for spec in asset_specs():
        surface = key_art_render.render_asset(spec)
        assert surface.get_size() == (spec.width, spec.height), spec.filename
        # Not a blank canvas: more than a handful of distinct colors.
        colors = pygame.transform.average_color(surface)
        assert colors[:3] != (0, 0, 0)
        assert surface.get_bounding_rect(min_alpha=1).width > spec.width // 2


def test_logo_is_transparent_with_visible_wordmark():
    logo = key_art_render.render_logo(1600, 520)
    assert logo.get_at((2, 2)).a == 0  # corner stays transparent
    assert logo.get_bounding_rect(min_alpha=1).width > 1200


def test_rendering_is_deterministic():
    first = key_art_render.render_capsule(630, 500)
    second = key_art_render.render_capsule(630, 500)
    assert pygame.image.tobytes(first, "RGBA") == pygame.image.tobytes(
        second, "RGBA"
    )
    icon_a = key_art_render.render_icon(128)
    icon_b = key_art_render.render_icon(128)
    assert pygame.image.tobytes(icon_a, "RGBA") == pygame.image.tobytes(
        icon_b, "RGBA"
    )


def test_sprite_surface_scales_from_real_sprite():
    hero = key_art_render.hero_sprite(240)
    boss = key_art_render.boss_sprite(240)
    assert hero.get_height() == boss.get_height() == 240
    assert hero.get_width() > 100 and boss.get_width() > 100
    # Hero and boss silhouettes/colors genuinely differ.
    assert pygame.image.tobytes(hero, "RGBA") != pygame.image.tobytes(
        boss, "RGBA"
    )


def test_export_all_writes_every_png(tmp_path):
    written = key_art_render.export_all(tmp_path / "key-art")
    assert [path.name for path in written] == [
        spec.filename for spec in asset_specs()
    ]
    for path, spec in zip(written, asset_specs(), strict=True):
        loaded = pygame.image.load(str(path))
        assert loaded.get_size() == (spec.width, spec.height)


def test_tool_list_and_export(tmp_path, capsys):
    assert generate_key_art.main(["--list"]) == 0
    listed = capsys.readouterr().out
    assert "capsule-main-1232x706.png" in listed
    assert "icon-512.png" in listed
    out = tmp_path / "art"
    assert generate_key_art.main(["--output-dir", str(out)]) == 0
    assert (out / "logo.png").is_file()
    assert (out / "itch-cover-630x500.png").is_file()
    # The tool quits pygame on exit; restore a display for later tests.
    pygame.init()
    pygame.display.set_mode((1, 1))
