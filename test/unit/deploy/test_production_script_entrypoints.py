from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    ("script", "expected_error"),
    (
        ("scripts/db/setup_storeos_checkpointer.py", "STOREOS_LOCAL_MIGRATIONS"),
        ("scripts/db/bootstrap_storeos_runtime.py", "production-only"),
    ),
)
def test_production_script_resolves_repo_imports_in_isolated_mode(
    script: str, expected_error: str
) -> None:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "APP_ENV", "STOREOS_LOCAL_MIGRATIONS"}
    }
    result = subprocess.run(
        # -I ignores PYTHONUTF8; explicitly align the child and parent pipe codec
        # for tracebacks containing the repository's Korean/space path.
        [sys.executable, "-I", "-X", "utf8", str(ROOT / script)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )

    assert result.returncode != 0
    assert "ModuleNotFoundError" not in result.stderr
    assert expected_error in result.stderr
