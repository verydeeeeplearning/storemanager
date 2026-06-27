# 06 Dependencies And Maintenance Hygiene

Gate: FAIL.

Findings:

- F-001 HIGH: `pyproject.toml` depends on `Pillow>=10.4,<12`, but `uv lock --check` fails. Docker uses `uv sync --frozen --no-dev`, so a clean API image can fail dependency resolution. Evidence: `pyproject.toml:20`, `deploy/api/Dockerfile:10-12`, `uv lock --check` output.
- F-002 HIGH: CI installs `requirements-dev.txt`, which lacks Pillow, while source and tests import `PIL`. Fresh CI collection can fail after image sanitizer tests were added. Evidence: `.github/workflows/backend-tests.yml:38-43`, `requirements-dev.txt:1-22`, `src/infrastructure/okf/image_sanitizer.py:38`, `test/unit/okf/test_image_sanitizer.py:9`.
- F-030 MEDIUM: Installed package versions do not match `uv.lock` for multiple runtime packages, so installed-source API validation and frozen deploy validation are not the same environment.
- F-031 MEDIUM: Several dependencies are lower-bound-only in the pip CI path (`fastapi`, `uvicorn`, `langsmith`, OTel, `pytest`, `ruff`, `mypy`), allowing future incompatible versions into CI.
- F-032 MEDIUM: Requested scanners were unavailable: Bandit, Semgrep, Vulture, and pip-audit. `lint-imports` had no configuration. These gates are not passes.

