"""Packaging/release polish: spec, docs, and resource resolution.

Guards the PyInstaller one-file setup so it cannot silently drift:
the spec must bundle ``data/`` and ``assets/`` at the paths
``aetherfall.resources.resource_root()`` resolves, and its artifact
version must derive from ``__version__`` (the four-way version
agreement itself is covered by ``test_version_strings_agree`` in
tests/test_community_docs.py).
"""

import re
import sys
from pathlib import Path

from aetherfall import __version__
from aetherfall.resources import resource_root

ROOT = Path(__file__).resolve().parents[1]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_resource_root_is_repo_root_from_source():
    assert resource_root() == ROOT
    assert (resource_root() / "data" / "enemies.json").is_file()
    assert (resource_root() / "assets" / "sfx").is_dir()


def test_resource_root_honours_pyinstaller_bundle(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert resource_root() == tmp_path


def test_spec_bundles_data_and_assets():
    spec = read("packaging/aetherfall.spec")
    assert '(str(ROOT / "data"), "data")' in spec
    assert '(str(ROOT / "assets"), "assets")' in spec
    assert "packaging" in spec and "launcher.py" in spec
    assert (ROOT / "packaging" / "launcher.py").is_file()


def test_spec_version_derives_from_package_not_hardcoded():
    spec = read("packaging/aetherfall.spec")
    assert "__version__" in spec
    # No literal version anywhere in the spec that could go stale.
    assert not re.search(r"\d+\.\d+\.\d+", spec)
    assert f"aetherfall-{__version__}" not in spec


def test_packaging_extra_declared():
    pyproject = read("pyproject.toml")
    assert "packaging = [" in pyproject
    assert "pyinstaller" in pyproject


def test_install_and_releasing_docs_exist():
    install = read("docs/INSTALL.md")
    assert "Windows" in install
    assert "pip install -e ." in install
    assert ".aetherfall" in install
    releasing = read("docs/RELEASING.md")
    assert "pyinstaller packaging/aetherfall.spec" in releasing
    assert "Release notes template" in releasing
    assert (ROOT / ".github" / "release.yml").is_file()
