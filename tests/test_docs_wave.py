"""Docs wave: FAQ, roadmap, architecture diagrams, contributing deep dive.

File-reading tests only — no pygame, no display. They guard that the
new pages exist, cross-link, and that the Mermaid diagrams in
ARCHITECTURE.md stay well-formed fenced blocks GitHub can render.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_faq_and_roadmap_exist_and_cross_link():
    faq = read("docs/FAQ.md")
    roadmap = read("docs/ROADMAP.md")
    assert "](ARCHITECTURE.md)" in faq
    assert "](../CONTRIBUTING.md)" in faq
    assert "](../README.md)" in faq
    assert "](FAQ.md)" in roadmap
    assert "](ARCHITECTURE.md)" in roadmap
    assert "](../CONTRIBUTING.md)" in roadmap
    # The claim policy is stated wherever newcomers land.
    assert "7 days" in faq
    assert "7 days" in roadmap


def test_readme_and_contributing_point_at_new_docs():
    readme = read("README.md")
    assert "](docs/FAQ.md)" in readme
    assert "](docs/ROADMAP.md)" in readme
    contributing = read("CONTRIBUTING.md")
    assert "](docs/FAQ.md)" in contributing
    assert "](docs/ROADMAP.md)" in contributing
    assert "## Deep dive" in contributing


def test_architecture_mermaid_diagrams_well_formed():
    architecture = read("docs/ARCHITECTURE.md")
    blocks = re.findall(r"```mermaid\n(.*?)```", architecture, flags=re.DOTALL)
    # System map, turn flow, generation, render pipeline, game states.
    assert len(blocks) >= 5
    kinds = {block.strip().split(None, 1)[0] for block in blocks}
    assert {"flowchart", "sequenceDiagram", "stateDiagram-v2"} <= kinds
    for block in blocks:
        # No unclosed quotes, which break Mermaid rendering on GitHub.
        assert block.count('"') % 2 == 0
        assert block.strip()


def test_roadmap_makes_no_version_promises():
    roadmap = read("docs/ROADMAP.md")
    # Themes, not dated/versioned commitments.
    assert "Nothing here is a promise" in roadmap
    assert not re.search(r"\b0\.\d+\.0\b", roadmap)
