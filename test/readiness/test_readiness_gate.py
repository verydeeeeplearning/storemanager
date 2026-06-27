"""Production readiness capstone."""

import pytest
from src.domain.services.release_gates import readiness_gate

pytestmark = [pytest.mark.readiness]


def test_production_readiness_gate():
    entries = [
        {
            "w12_requirement": "trace_redaction",
            "blocking": True,
            "implementation_state": "passing",
            "last_result": "passing",
            "release_claim_allowed": True,
        },
        {
            "w12_requirement": "health_liveness_no_dependency",
            "blocking": True,
            "implementation_state": "passing",
            "last_result": "passing",
            "release_claim_allowed": True,
        },
    ]

    assert readiness_gate(entries) == {
        "ready": False,
        "failures": ("trace_redaction", "health_liveness_no_dependency"),
    }
    assert readiness_gate(
        entries,
        fresh_results={
            "trace_redaction": "passing",
            "health_liveness_no_dependency": "passing",
        },
    ) == {"ready": True, "failures": ()}
    entries[0]["last_result"] = "failed"
    assert readiness_gate(
        entries,
        fresh_results={
            "trace_redaction": "passing",
            "health_liveness_no_dependency": "passing",
        },
    ) == {"ready": False, "failures": ("trace_redaction",)}
