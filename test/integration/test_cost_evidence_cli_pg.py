"""Operator input -> durable source/allocation -> reproducible cost report."""

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from test.conftest import _ADMIN_DSN
from test.integration.test_cost_evidence_pg import (
    _CONTRACT,
    _PERIOD,
    _allocation,
    _evidence,
)

pytestmark = pytest.mark.integration


def _cli(arguments, cwd):
    return subprocess.run(
        [sys.executable, str(Path("scripts/ops/manage_cost_evidence.py").resolve()), *arguments],
        cwd=cwd,
        env={**os.environ, "PYTHONPATH": "", "STOREOS_SERVICE_DSN": _ADMIN_DSN},
        capture_output=True,
        text=True,
        timeout=20,
    )


def test_operator_cost_report_uses_actual_saved_sources(seed_tenants, tmp_path):
    from src.domain.services.cost_evidence import CostEvidenceKind

    tenant = seed_tenants["tenant_a"]

    def invoke(arguments):
        result = _cli(arguments, tmp_path)
        assert result.returncode == 0, result.stdout + result.stderr
        assert not result.stderr
        return json.loads(result.stdout)

    provider = _evidence(tenant, "invoice-cli", CostEvidenceKind.PROVIDER_INVOICE, 130)
    estimate = _evidence(
        tenant,
        "estimate-cli",
        CostEvidenceKind.MODEL_BUDGET_ESTIMATE,
        90,
        contract_ref=_CONTRACT,
    )
    margin = _evidence(
        tenant,
        "margin-cli",
        CostEvidenceKind.CONTRIBUTION_MARGIN,
        -10,
        contract_ref=_CONTRACT,
    )
    for index, source in enumerate((provider, estimate, margin)):
        path = tmp_path / f"source-{index}.json"
        path.write_text(json.dumps(asdict(source), default=str), encoding="utf-8")
        result = invoke(["record-evidence", "--file", str(path)])
        assert result["evidence_hash"] == source.evidence_hash
    allocation = _allocation(tenant, "allocation-cli", provider, 100)
    allocation_path = tmp_path / "allocation.json"
    allocation_path.write_text(json.dumps(asdict(allocation), default=str), encoding="utf-8")
    result = invoke(["record-allocation", "--file", str(allocation_path)])
    assert result["allocation_hash"] == allocation.allocation_hash
    report_command = [
        "report",
        "--tenant-id",
        tenant,
        "--period",
        _PERIOD,
        "--contract-ref",
        _CONTRACT,
        "--report-ref",
        "operator-cli",
        "--report-version",
        "1",
    ]
    report = invoke(report_command)
    assert report["provider_invoice_minor"] == 100
    assert report["unallocated_provider_cost_minor"] == 30
    assert report["provider_variance_minor"] == 10
    assert report["contribution_margin_minor"] == -10
    assert report["source_trace_complete"] is True
    assert [provider.evidence_ref, 1, provider.evidence_hash] in report["evidence_versions"]
    assert invoke(report_command) == report


def test_missing_allocation_source_returns_bounded_json_error(seed_tenants, tmp_path):
    from src.domain.services.cost_evidence import CostEvidenceKind

    tenant = seed_tenants["tenant_a"]
    missing = _evidence(tenant, "missing", CostEvidenceKind.PROVIDER_INVOICE, 100)
    allocation = _allocation(tenant, "orphan", missing, 40)
    path = tmp_path / "allocation.json"
    path.write_text(json.dumps(asdict(allocation), default=str), encoding="utf-8")
    result = _cli(["record-allocation", "--file", str(path)], tmp_path)
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "error": "cost_evidence_command_failed",
        "kind": "CostEvidenceNotFound",
    }


def test_operator_cost_command_is_packaged():
    from test.support.deployed_code import shipped_scripts_outside_src

    assert Path("scripts/ops/manage_cost_evidence.py").resolve() in {
        path.resolve() for path in shipped_scripts_outside_src()
    }
