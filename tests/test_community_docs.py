"""Contributor front-door docs: files exist, cross-link, and agree.

These tests guard the 0.17.0 community front door (README screenshot,
CONTRIBUTING first-PR walkthrough, code of conduct, issue/PR
templates) so a future edit cannot silently break the links, the
claim policy wording, or version agreement. They read files only —
no pygame, no display.
"""

import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

GOOD_FIRST_URL = (
    "https://github.com/Kollok1ng9x/aetherfall/issues"
    "?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22"
)

# Native window size: 44x28 tiles at 24px plus the 176px HUD.
SCREENSHOT_SIZE = (1056, 848)


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_front_door_files_exist():
    for relative in (
        "README.md",
        "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md",
        "CHANGELOG.md",
        "docs/ARCHITECTURE.md",
        "docs/images/aetherfall.png",
        "tools/render_screenshot.py",
        ".github/pull_request_template.md",
        ".github/ISSUE_TEMPLATE/config.yml",
        ".github/ISSUE_TEMPLATE/bug_report.md",
        ".github/ISSUE_TEMPLATE/feature_request.md",
    ):
        assert (ROOT / relative).is_file(), f"missing {relative}"


def test_readme_front_door():
    readme = read("README.md")
    assert "](docs/images/aetherfall.png)" in readme
    assert "tools/render_screenshot.py --seed 35 --steps 23" in readme
    assert "## New here? Start contributing" in readme
    assert GOOD_FIRST_URL in readme
    assert "](CONTRIBUTING.md)" in readme
    assert "](CODE_OF_CONDUCT.md)" in readme
    # Claim policy, stated where a newcomer first lands.
    assert "reserved" in readme and "7 days" in readme
    assert "data/enemies.json" in readme  # data-only first PRs


def test_contributing_first_pr_walkthrough():
    contributing = read("CONTRIBUTING.md")
    assert "](CODE_OF_CONDUCT.md)" in contributing
    assert GOOD_FIRST_URL in contributing
    for phrase in (
        "Claim it by commenting",
        "reserved for you for 7 days",
        "Fork and branch",
        "pytest -q",
        "ruff check src tests tools",
        "tools/render_screenshot.py",
        "credited in the changelog",
    ):
        assert phrase in contributing, phrase


def test_code_of_conduct_enforcement_without_invented_email():
    conduct = read("CODE_OF_CONDUCT.md")
    assert "## Enforcement" in conduct
    assert "GitHub" in conduct
    assert "](CONTRIBUTING.md)" in conduct
    # Enforcement goes through GitHub; no contact address is invented.
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", conduct)


def test_pull_request_template_checklist():
    template = read(".github/pull_request_template.md")
    for phrase in (
        "## What and why",
        "## Linked issue",
        "## Tests run",
        "## Screenshots",
        "## Checklist",
        "pytest -q",
        "ruff check src tests tools",
        "src/aetherfall/core/",
        "data/",
        "7-day",
        "CODE_OF_CONDUCT.md",
    ):
        assert phrase in template, phrase
    assert template.count("- [ ]") >= 6


def test_issue_templates_and_config():
    config = read(".github/ISSUE_TEMPLATE/config.yml")
    assert "blank_issues_enabled: false" in config
    assert (
        "https://github.com/Kollok1ng9x/aetherfall/blob/main/CONTRIBUTING.md"
        in config
    )
    assert GOOD_FIRST_URL in config
    for relative in (
        ".github/ISSUE_TEMPLATE/bug_report.md",
        ".github/ISSUE_TEMPLATE/feature_request.md",
    ):
        template = read(relative)
        assert "good first issue" in template, relative
        assert "7 days" in template, relative


def test_screenshot_is_a_valid_png_at_native_size():
    data = (ROOT / "docs/images/aetherfall.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    # IHDR is the first chunk: length, type, then width/height (BE u32).
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == SCREENSHOT_SIZE
    assert len(data) > 10_000  # a real frame, not a blank placeholder


def test_screenshot_tool_is_headless_and_deterministic():
    tool = read("tools/render_screenshot.py")
    # Dummy SDL drivers are set before pygame is imported.
    assert tool.index('"SDL_VIDEODRIVER"') < tool.index("import pygame")
    assert tool.index('"SDL_AUDIODRIVER"') < tool.index("import pygame")
    assert "DEFAULT_SEED = 1234" in tool
    assert 'Path("docs/images/aetherfall.png")' in tool
    assert "now_ms" in tool  # fixed animation clock


def _version_from(pattern: str, text: str, source: str) -> str:
    match = re.search(pattern, text, flags=re.MULTILINE)
    assert match, f"no version found in {source}"
    return match.group(1)


def test_version_strings_agree():
    pyproject = _version_from(
        r'^version = "([^"]+)"', read("pyproject.toml"), "pyproject.toml"
    )
    package = _version_from(
        r'^__version__ = "([^"]+)"',
        read("src/aetherfall/__init__.py"),
        "src/aetherfall/__init__.py",
    )
    readme = _version_from(
        r"Status: early development \(v([^)]+)\)", read("README.md"), "README"
    )
    # First released entry under [Unreleased] in the changelog.
    changelog = _version_from(
        r"^## \[(\d+\.\d+\.\d+)\]", read("CHANGELOG.md"), "CHANGELOG.md"
    )
    assert pyproject == package == readme == changelog
