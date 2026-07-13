from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from src.infrastructure.persistence.lab01_rules import (
    LAB01_REQUIREMENTS,
    LAB01_REVIEW_PATHS,
    lab01_approval_signing_payload,
    load_reviewed_lab01_bundle,
    provision_reviewed_lab01_rules,
    review_target_sha256,
)

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@localhost:5433/storeos"
)
APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@localhost:5433/storeos")


@pytest.fixture
def reviewed_bundle(tmp_path: Path):
    paths = []
    for relative in LAB01_REVIEW_PATHS:
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((ROOT / relative).read_bytes())
        paths.append(destination)
    private_key = Ed25519PrivateKey.generate()
    approval = {
        "schema_version": 2,
        "status": "approved",
        "reviewed_by": "Independent Reviewer",
        "reviewer_credential_ref": "firm-license:123",
        "reviewed_at": "2026-07-13T10:00:00+09:00",
        "reviewed_commit_sha": "a" * 40,
        "review_target_sha256": review_target_sha256(paths, root=tmp_path),
        "approved_requirements": sorted(LAB01_REQUIREMENTS),
        "signature_algorithm": "Ed25519",
        "reviewer_key_id": "labor-reviewer-test",
        "signature_base64": "",
    }
    approval["signature_base64"] = base64.b64encode(
        private_key.sign(lab01_approval_signing_payload(approval))
    ).decode("ascii")
    approval_path = tmp_path / "docs/release/lab01/2026-approval.json"
    approval_path.write_text(json.dumps(approval), encoding="utf-8")
    return load_reviewed_lab01_bundle(
        tmp_path,
        trusted_reviewer_keys={
            "labor-reviewer-test": base64.b64encode(
                private_key.public_key().public_bytes_raw()
            ).decode("ascii")
        },
    )


def test_reviewed_rules_are_atomic_idempotent_and_exact(pg_admin, reviewed_bundle):
    pg_admin.execute(
        "INSERT INTO labor_rate_set "
        "(id, tenant_id, effective_from, pension_rate, health_rate, employment_rate) "
        "VALUES (%s, NULL, '2026-01-01', 0.01, 0.01, 0.01)",
        (str(uuid4()),),
    )
    pg_admin.execute(
        "INSERT INTO holiday_calendar(id, tenant_id, calendar_date, kind, label) "
        "VALUES (%s, NULL, '2026-01-01', 'public', 'draft')",
        (str(uuid4()),),
    )
    provision_reviewed_lab01_rules(ADMIN_DSN, reviewed_bundle)
    provision_reviewed_lab01_rules(ADMIN_DSN, reviewed_bundle)

    rate = pg_admin.execute(
        "SELECT review_status, source_sha256, approval_file_sha256, "
        "review_target_sha256, reviewer_credential_ref, reviewer_key_id FROM labor_rate_set "
        "WHERE tenant_id IS NULL AND effective_from = '2026-01-01'"
    ).fetchone()
    holidays = pg_admin.execute(
        "SELECT count(*) AS count, count(*) FILTER (WHERE review_status = 'approved') "
        "AS approved, bool_and(approval_file_sha256 = %s AND review_target_sha256 = %s "
        "AND reviewer_credential_ref = 'firm-license:123' "
        "AND reviewer_key_id = 'labor-reviewer-test') AS provenance_matches "
        "FROM holiday_calendar WHERE tenant_id IS NULL "
        "AND calendar_date BETWEEN '2026-01-01' AND '2026-12-31'",
        (reviewed_bundle.approval_file_sha256, reviewed_bundle.review_target_sha256),
    ).fetchone()
    assert rate == {
        "review_status": "approved",
        "source_sha256": reviewed_bundle.package_sha256,
        "approval_file_sha256": reviewed_bundle.approval_file_sha256,
        "review_target_sha256": reviewed_bundle.review_target_sha256,
        "reviewer_credential_ref": "firm-license:123",
        "reviewer_key_id": "labor-reviewer-test",
    }
    assert holidays == {"count": 21, "approved": 21, "provenance_matches": True}


def test_approved_drift_rolls_back_the_whole_bundle(pg_admin, reviewed_bundle):
    provision_reviewed_lab01_rules(ADMIN_DSN, reviewed_bundle)
    pg_admin.execute(
        "DELETE FROM holiday_calendar WHERE tenant_id IS NULL "
        "AND calendar_date = '2026-01-01' AND kind = 'public'"
    )
    pg_admin.execute(
        "UPDATE holiday_calendar SET label = 'drifted' WHERE tenant_id IS NULL "
        "AND calendar_date = '2026-12-25' AND kind = 'public'"
    )

    with pytest.raises(RuntimeError, match="approved LAB-01 holiday drift"):
        provision_reviewed_lab01_rules(ADMIN_DSN, reviewed_bundle)

    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM holiday_calendar WHERE tenant_id IS NULL "
            "AND calendar_date = '2026-01-01' AND kind = 'public'"
        ).fetchone()["count"]
        == 0
    )


def test_unexpected_calendar_and_runtime_roles_fail_closed(pg_admin, reviewed_bundle):
    pg_admin.execute(
        "INSERT INTO holiday_calendar(id, tenant_id, calendar_date, kind, label) "
        "VALUES (%s, NULL, '2026-07-01', 'public', 'unexpected')",
        (str(uuid4()),),
    )
    with pytest.raises(RuntimeError, match="unexpected global LAB-01 holidays"):
        provision_reviewed_lab01_rules(ADMIN_DSN, reviewed_bundle)
    with pytest.raises(RuntimeError, match="migration/admin role"):
        provision_reviewed_lab01_rules(APP_DSN, reviewed_bundle)
