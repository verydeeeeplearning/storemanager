"""Permanent output rejection must remain distinct from retryable storage failure."""

import json
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace

import pytest
from src.infrastructure.okf.dossier_result_admission import (
    DossierResultRejected,
    admit_dossier_result,
)


def candidate(body=None):
    body = (
        body
        or json.dumps(
            {
                "field_evidence_map": [
                    {"field": "employee_count", "evidence_ref": "safe-fact:store-profile:count"}
                ],
                "citations": ["https://official.example/notice"],
                "unresolved_conflicts": [],
            }
        ).encode()
    )
    digest = sha256(body).hexdigest()
    row = {
        "case_id": "case-1",
        "tenant_id": "tenant-1",
        "job_id": "job-1",
        "output_digest": digest,
        "output_schema_ref": "schema:mon03-dossier.v1",
        "result_ref": f"storage:tenant-1/dossier-drafts/job-1/{digest}.json",
        "policy_snapshot_hash": "a" * 64,
        "specialist_manifest": [{"output_schema_ref": "schema:mon03-dossier-draft.v1"}],
        "context_projection": {
            "summary_ref": "summary:dossier:case-1",
            "selected_refs": ["safe-fact:store-profile:count"],
            "facts": [
                {"fact_ref": "safe-fact:store-profile:count", "text": '{"employee_count":4}'}
            ],
            "citation_refs": ["https://official.example/notice"],
        },
    }
    return row, body


@pytest.mark.parametrize(
    "reason",
    [
        "case_binding_mismatch",
        "schema_mismatch",
        "storage_binding_mismatch",
        "content_digest_mismatch",
        "draft_schema_invalid",
        "evidence_binding_mismatch",
    ],
)
def test_permanent_rejections_have_a_safe_reason_without_the_rejected_body(reason):
    row, body = candidate(
        b'{"private":"untrusted body"}' if reason == "draft_schema_invalid" else None
    )
    row = deepcopy(row)
    if reason == "case_binding_mismatch":
        row["context_projection"]["summary_ref"] = "summary:dossier:other-case"
    elif reason == "schema_mismatch":
        row["specialist_manifest"][0]["output_schema_ref"] = "schema:foreign"
    elif reason == "storage_binding_mismatch":
        row["result_ref"] = "storage:other-tenant/draft.json"
    elif reason == "content_digest_mismatch":
        body += b" "
    elif reason == "evidence_binding_mismatch":
        row["context_projection"]["facts"][0]["text"] = '{"annual_revenue_krw":4}'
    with pytest.raises(DossierResultRejected) as caught:
        admit_dossier_result(row, SimpleNamespace(get=lambda _key: body))
    assert caught.value.reason == reason
    assert "untrusted body" not in str(caught.value)


def test_storage_failure_is_retryable_and_success_keeps_frozen_field_binding():
    row, body = candidate()

    def unavailable(_key):
        raise LookupError("object temporarily unavailable")

    with pytest.raises(LookupError):
        admit_dossier_result(row, SimpleNamespace(get=unavailable))
    artifact = admit_dossier_result(row, SimpleNamespace(get=lambda _key: body))
    assert artifact.field_evidence_map == (("employee_count", "safe-fact:store-profile:count"),)
    draft = json.loads(body)
    draft["field_evidence_map"].append(draft["field_evidence_map"][0])
    duplicate_row, duplicate_body = candidate(json.dumps(draft).encode())
    with pytest.raises(DossierResultRejected, match="draft_schema_invalid"):
        admit_dossier_result(duplicate_row, SimpleNamespace(get=lambda _key: duplicate_body))
