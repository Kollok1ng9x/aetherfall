"""Guard the CI hardening config so it cannot silently regress."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_ci_matrix_and_gates():
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    for version in ('"3.11"', '"3.12"', '"3.13"'):
        assert version in ci
    assert "fail-fast: false" in ci
    assert "contents: read" in ci
    assert "ruff check src tests tools" in ci
    assert "--cov" in ci
    assert "mypy src/aetherfall" in ci
    # The mypy baseline reached zero in phase 2: the type check is
    # blocking now, so no step may opt out with continue-on-error.
    assert "continue-on-error" not in ci


def test_dependabot_covers_pip_and_actions():
    text = (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")
    assert 'package-ecosystem: "pip"' in text
    assert 'package-ecosystem: "github-actions"' in text


def test_coverage_and_mypy_config_present():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "[tool.coverage.run]" in text
    assert "fail_under = 90" in text
    assert "[tool.mypy]" in text
    assert "pytest-cov" in text
    assert "mypy" in text
