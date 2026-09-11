from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import scripts.checks.check_readiness_manifest as readiness_checker
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.checks.check_readiness_manifest import (
    check_readiness_manifest,
    fresh_results_from_junit,
    lab01_approval_results,
    only_external_approvals_pending,
    review_target_sha256,
)
from src.infrastructure.persistence.lab01_rules import lab01_approval_signing_payload

pytestmark = [pytest.mark.readiness]

READINESS_GATE_ID = "test/readiness/test_readiness_gate.py::test_production_readiness_gate"
TRACE_REDACTION_ID = "test/security/test_trace_redaction.py::test_trace_redaction_and_tenant_optout"
OUTCOME_PAIRS = [
    ("passing", "passing", "passing"),
    ("passing", "failure", "failed"),
    ("passing", "error", "failed"),
    ("passing", "skipped", "skipped"),
    ("failure", "passing", "failed"),
    ("failure", "failure", "failed"),
    ("failure", "error", "failed"),
    ("failure", "skipped", "failed"),
    ("error", "passing", "failed"),
    ("error", "failure", "failed"),
    ("error", "error", "failed"),
    ("error", "skipped", "failed"),
    ("skipped", "passing", "skipped"),
    ("skipped", "failure", "failed"),
    ("skipped", "error", "failed"),
    ("skipped", "skipped", "skipped"),
]


@pytest.mark.parametrize(("first", "second", "expected"), OUTCOME_PAIRS)
def test_fresh_results_from_junit_maps_pytest_nodeids(
    tmp_path: Path, first: str, second: str, expected: str
):
    status_xml = {
        "passing": "",
        "failure": "<failure />",
        "error": "<error />",
        "skipped": "<skipped />",
    }
    junit = tmp_path / "readiness.xml"
    junit.write_text(
        f"""<?xml version="1.0"?>
<testsuite>
  <testcase classname="test.readiness.test_readiness_gate" name="test_production_readiness_gate" />
  <testcase classname="test.unit.foo.test_bar" name="test_param_case[x]"><skipped /></testcase>
  <testcase classname="test.security.test_trace_redaction"
            name="test_trace_redaction_and_tenant_optout"><failure /></testcase>
  <testcase classname="test.readiness.test_pairs" name="test_pair[first]">
    {status_xml[first]}
  </testcase>
  <testcase classname="test.readiness.test_pairs" name="test_pair[second]">
    {status_xml[second]}
  </testcase>
</testsuite>
""",
        encoding="utf-8",
    )

    assert fresh_results_from_junit(junit) == {
        READINESS_GATE_ID: "passing",
        "test/unit/foo/test_bar.py::test_param_case": "skipped",
        TRACE_REDACTION_ID: "failed",
        "test/readiness/test_pairs.py::test_pair": expected,
    }


@pytest.mark.parametrize("source", ["missing", "pytest"])
def test_check_readiness_manifest_requires_fresh_passing_result(tmp_path: Path, source: str):
    if source == "pytest":
        _assert_pytest_parametrized_readiness(tmp_path)
        return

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
    assert result["missing"] == (TRACE_REDACTION_ID,)


def _assert_pytest_parametrized_readiness(tmp_path: Path) -> None:
    """Exercise real pytest XML without repository conftest, plugins, or DB fixtures."""
    test_dir = tmp_path / "test" / "readiness"
    test_dir.mkdir(parents=True)
    config = tmp_path / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    module = test_dir / "test_pairs.py"
    module.write_text(
        """import pytest

@pytest.fixture
def outcome(request):
    if request.param == "error":
        raise RuntimeError("intentional setup error")
    return request.param

def check_outcome(outcome):
    if outcome == "failure":
        pytest.fail("intentional assertion failure")
    if outcome == "skipped":
        pytest.skip("intentional skipped evidence")
"""
        + "".join(
            f"\n@pytest.mark.parametrize('outcome', [{first!r}, {second!r}], indirect=True)\n"
            f"def test_{first}_{second}(outcome):\n"
            "    check_outcome(outcome)\n"
            for first, second, _ in OUTCOME_PAIRS
        ),
        encoding="utf-8",
    )
    junit = tmp_path / "pytest-results.xml"
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(config),
            "--rootdir",
            str(tmp_path),
            "--noconftest",
            "--junitxml",
            str(junit),
            str(module),
        ],
        cwd=tmp_path,
        env={
            **os.environ,
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTEST_ADDOPTS": "",
            "PYTEST_PLUGINS": "",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert run.returncode == pytest.ExitCode.TESTS_FAILED, run.stdout + run.stderr
    assert "8 failed, 8 passed, 8 skipped, 8 errors" in run.stdout
    expected = {
        f"test/readiness/test_pairs.py::test_{first}_{second}": status
        for first, second, status in OUTCOME_PAIRS
    }
    assert fresh_results_from_junit(junit) == expected

    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "test_id": nodeid,
                    "w12_requirement": nodeid.split("::")[1],
                    "blocking": True,
                    "implementation_state": "passing",
                    "last_result": "passing",
                    "release_claim_allowed": True,
                }
                for nodeid in expected
            ]
        ),
        encoding="utf-8",
    )
    result = check_readiness_manifest(manifest, junit)
    assert result == {
        "ready": False,
        "failures": tuple(
            nodeid.split("::")[1] for nodeid, status in expected.items() if status != "passing"
        ),
        "missing": (),
    }
    for extra_args in ([], ["--defer-external-approvals-to-production"]):
        assert (
            readiness_checker.main(
                ["--manifest", str(manifest), "--junit", str(junit), *extra_args]
            )
            == 1
        )


def test_technical_ci_defers_only_exact_external_lab_approvals():
    pending = {
        "ready": False,
        "failures": ("lab01_calc_accuracy", "lab01_eligibility_exposure"),
        "missing": (),
    }

    assert only_external_approvals_pending(pending)
    assert not only_external_approvals_pending(
        pending | {"failures": (*pending["failures"], "trace_redaction")}
    )
    assert not only_external_approvals_pending(pending | {"missing": (TRACE_REDACTION_ID,)})


def test_lab01_approval_is_bound_to_exact_review_target(tmp_path: Path):
    paths = []
    for relative in readiness_checker._LAB01_REVIEW_PATHS:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relative, encoding="utf-8")
        paths.append(path)
    approval_path = tmp_path / "docs/release/lab01/2026-approval.json"
    private_key = Ed25519PrivateKey.generate()
    approval = {
        "schema_version": 2,
        "status": "approved",
        "reviewed_by": "independent reviewer",
        "reviewer_credential_ref": "firm-license:123",
        "reviewed_at": "2026-07-13T10:00:00+09:00",
        "reviewed_commit_sha": "a" * 40,
        "review_target_sha256": review_target_sha256(paths, root=tmp_path),
        "approved_requirements": [
            "lab01_calc_accuracy",
            "lab01_eligibility_exposure",
        ],
        "signature_algorithm": "Ed25519",
        "reviewer_key_id": "labor-reviewer-test",
        "signature_base64": "",
    }
    approval["signature_base64"] = base64.b64encode(
        private_key.sign(lab01_approval_signing_payload(approval))
    ).decode("ascii")
    approval_path.write_text(json.dumps(approval), encoding="utf-8")
    trusted_keys = {
        "labor-reviewer-test": base64.b64encode(private_key.public_key().public_bytes_raw()).decode(
            "ascii"
        )
    }

    assert all(lab01_approval_results(tmp_path, trusted_reviewer_keys=trusted_keys).values())

    paths[0].write_text("tampered", encoding="utf-8")
    assert not any(lab01_approval_results(tmp_path, trusted_reviewer_keys=trusted_keys).values())
