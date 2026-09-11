"""The documented file entrypoint works outside the repository working directory."""

import os
import subprocess
import sys
from pathlib import Path


def test_cost_evidence_script_entrypoint_bootstraps_the_application(tmp_path):
    entry = Path("scripts/ops/manage_cost_evidence.py").resolve()
    result = subprocess.run(
        [sys.executable, str(entry), "--help"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": ""},
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert "record-evidence" in result.stdout and "report" in result.stdout
