from __future__ import annotations

import json
from pathlib import Path

import pytest
from scripts.check_readiness_manifest import (
    check_readiness_manifest,
    fresh_results_from_junit,
)

pytestmark = [pytest.mark.readiness]

READINESS_GATE_ID = "test/readiness/test_readiness_gate.py::test_production_readiness_gate"
TRACE_REDACTION_ID = (
    "test/security/test_trace_redaction.py::test_trace_redaction_and_tenant_optout"
)


def test_fresh_results_from_junit_maps_pytest_nodeids(tmp_path: Path):
    junit = tmp_path / "readiness.xml"
    junit.write_text(
        """<?xml version="1.0"?>
<testsuite>
  <testcase classname="test.readiness.test_readiness_gate" name="test_production_readiness_gate" />
  <testcase classname="test.unit.foo.test_bar" name="test_param_case[x]"><skipped /></testcase>
  <testcase classname="test.security.test_trace_redaction"
            name="test_trace_redaction_and_tenant_optout"><failure /></testcase>
</testsuite>
""",
        encoding="utf-8",
    )

    assert fresh_results_from_junit(junit) == {
        READINESS_GATE_ID: "passing",
        "test/unit/foo/test_bar.py::test_param_case": "skipped",
        TRACE_REDACTION_ID: "failed",
    }


def test_check_readiness_manifest_requires_fresh_passing_result(tmp_path: Path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "test_id": READINESS_GATE_ID,
                    "w12_requirement": "production_readiness_gate",
                    "blocking": True,
                    "implementation_state": "passing",
                    "last_result": "passing",
                    "release_claim_allowed": True,
                },
                {
                    "test_id": TRACE_REDACTION_ID,
                    "w12_requirement": "trace_redaction",
                    "blocking": True,
                    "implementation_state": "passing",
                    "last_result": "passing",
                    "release_claim_allowed": True,
                },
            ]
        ),
        encoding="utf-8",
    )
    junit = tmp_path / "readiness.xml"
    junit.write_text(
        """<?xml version="1.0"?>
<testsuite>
  <testcase classname="test.readiness.test_readiness_gate" name="test_production_readiness_gate" />
</testsuite>
""",
        encoding="utf-8",
    )

    result = check_readiness_manifest(manifest, junit)

    assert result["ready"] is False
    assert result["failures"] == ("trace_redaction",)
    assert result["missing"] == (
        TRACE_REDACTION_ID,
    )
