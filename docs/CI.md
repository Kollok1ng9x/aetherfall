# Continuous integration

`.github/workflows/ci.yml` runs on pushes to `main` and on pull requests,
with least-privilege permissions (`contents: read`) and per-ref concurrency
cancellation so superseded runs stop early.

## Matrix

Python 3.11, 3.12, and 3.13 on Ubuntu (`requires-python = ">=3.11"`).
`fail-fast: false` so one version's failure never hides the others.
Tests run headless (`SDL_VIDEODRIVER=dummy`, `SDL_AUDIODRIVER=dummy`).

## Gates

- **Lint (blocking):** `ruff check src tests tools`.
- **Tests (blocking):** full `pytest -q` on every matrix version.
- **Coverage (blocking, 3.12 only):** `pytest --cov` with config in
  `pyproject.toml` (`[tool.coverage.*]`). Measured **96%** on 0.25.0;
  the gate is `fail_under = 90`. The XML report is uploaded as the
  `coverage-xml` artifact. No external coverage service/token is used.
- **Type check (advisory):** `mypy src/aetherfall` runs with
  `continue-on-error: true`. Baseline on 0.25.0 is **101 errors in 6 files**,
  mostly unannotated JSON/savegame handling in `core/savegame.py`, plus
  `main.py`/`sprites.py`. Ratchet plan: annotate module by module
  (start with `core/`), and flip the step to blocking once the count
  reaches zero — do not silence it with blanket ignores.

`ruff format` is deliberately **not** gated: 87 files predate it, and a
repo-wide reformat would bury real diffs. Adopt it only as its own change.

## Dependabot

`.github/dependabot.yml` opens weekly update PRs for pip dependencies
and GitHub Actions versions (max 5 open each). Those PRs run the same CI.

## Running locally

```bash
pip install -e ".[dev]"
ruff check src tests tools
mypy src/aetherfall          # advisory; expect baseline errors
pytest -q --cov              # coverage gate: fail_under = 90
```
