"""Minimum production runbooks."""

from pathlib import Path

import pytest

pytestmark = [pytest.mark.readiness]

ROOT = Path(__file__).resolve().parents[2]
RUNBOOKS = {
    "security-incident.md": ("PII", "prompt injection", "trace redaction", "escalation"),
    "dependency-failure.md": ("model", "tool", "provider", "approval queue", "quota", "rollback"),
}


def test_security_incident_and_dependency_failure_runbooks_exist():
    for filename, required_terms in RUNBOOKS.items():
        path = ROOT / "docs" / "runbooks" / filename
        assert path.exists(), filename
        text = path.read_text(encoding="utf-8")
        missing = [term for term in required_terms if term not in text]
        assert not missing, f"{filename} missing {missing}"
