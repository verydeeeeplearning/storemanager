"""Human-confirmed source files are downloadable only within the current dossier."""

import io
import json
from hashlib import sha256
from types import SimpleNamespace
from zipfile import ZipFile

import psycopg
import pytest
from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
from src.infrastructure.agents.dossier_producer import (
    DossierResearchProducer,
    PostgresResearchReadyCases,
)
from src.infrastructure.agents.dossier_result_projection import PostgresDossierResultProjection
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_document_file_reader_pg import attachment
from test.integration.test_dossier_entry_context_pg import open_web_case
from test.integration.test_dossier_runner_pg import _seed_budgeted_parent
from test.integration.test_dossier_transition_currency_pg import _AUTH, _withdraw_consent
from test.integration.test_dossier_transition_currency_pg import env as env  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.security]


def prepared(env):
    case_id = open_web_case(env)
    pin, key, body = attachment(env)
    scope = GucTenantScope(env.identity.tenant_id)
    selected = next(
        item
        for item in PostgresResearchReadyCases(env.factory, clock=env.clock)(
            env.identity.store_id, scope
        )
        if item.case_id == case_id
    )
    fact = next(
        f
        for f in selected.facts
        if f.fact_ref.startswith("document:") and f.fact_ref.endswith(":employee_count")
    )
    parent = _seed_budgeted_parent(env.run_store, scope, env.admin, env.identity.store_id)
    jobs = PostgresDeepAgentJobStore(env.factory)
    job_ref = DossierResearchProducer(
        ctx=parent,
        scope=scope,
        store=jobs,
        link_job=PostgresDossierJobLink(env.factory, scope, env.clock),
    ).request(case_id=case_id, facts=selected.facts, citation_refs=selected.citation_refs)
    claimed = jobs.claim_next(worker_id="attachment-download", scope=scope)
    assert str(claimed["job_id"]) == job_ref.removeprefix("deep-agent-job:")
    draft = json.dumps(
        {
            "field_evidence_map": [{"field": "employee_count", "evidence_ref": fact.fact_ref}],
            "citations": list(selected.citation_refs),
            "unresolved_conflicts": [],
        }
    ).encode()
    digest = sha256(draft).hexdigest()
    result_key = f"{scope.tenant_id}/dossier-drafts/{claimed['job_id']}/{digest}.json"
    jobs.complete(
        job_id=str(claimed["job_id"]),
        worker_id="attachment-download",
        result_ref="storage:" + result_key,
        output_schema_ref="schema:mon03-dossier.v1",
        output_digest=digest,
        artifact_refs=(),
        provenance_refs=(fact.fact_ref,),
        usage={
            "model_calls": 0,
            "tool_calls": 0,
            "subagent_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_krw": 0,
            "latency_ms": 1,
        },
        scope=scope,
    )
    objects = {key: body, result_key: draft}
    storage = SimpleNamespace(get=objects.__getitem__)
    env.service._result_storage = storage
    assert PostgresDossierResultProjection(env.factory, storage, clock=env.clock).run_once(
        scope
    ).projected == (case_id,)
    return case_id, pin, key, body, fact.fact_ref


def command(env, case_id, ref):
    return {
        "expected_version": env.case(case_id)["version"],
        "document_refs": [ref],
        "acknowledgements": [
            "facts_checked",
            "privacy_checked",
            "attachments_checked",
            "manual_submission_understood",
        ],
    }


def test_current_dossier_download_preserves_original_bytes_and_does_not_record_submission(env):
    case_id, pin, key, body, ref = prepared(env)
    reads = []
    env.service._result_storage = SimpleNamespace(
        get=lambda requested: reads.append(requested) or body
    )
    view = env.client.get(f"/v1/grants/dossiers/{case_id}/attachments", headers=_AUTH)
    assert view.status_code == 200, view.text
    assert view.json()["files"][0]["size_bytes"] == len(body) and reads == []
    before = env.case(case_id), env.rows_written(case_id)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/attachments/download",
        headers=_AUTH,
        json=command(env, case_id, ref),
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-sha256"] == sha256(response.content).hexdigest()
    with ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.read("attachment-1.txt") == body
        manifest = json.loads(archive.read("attachments.json"))
        assert (
            manifest["automatic_submission"] is False
            and manifest["official_form_completed"] is False
        )
        assert "storage_key" not in archive.read("attachments.json").decode()
    assert reads == [key] and (env.case(case_id), env.rows_written(case_id)) == before


@pytest.mark.parametrize(
    "change",
    [
        "consent",
        "document",
        "version",
        "foreign_reference",
        "unchecked",
        "storage",
        "document_during_read",
    ],
)
def test_download_rechecks_case_and_human_confirmation_and_never_returns_partial_bytes(env, change):
    case_id, pin, key, body, ref = prepared(env)
    request = command(env, case_id, ref)
    reads = []

    def get(requested):
        reads.append(requested)
        if change == "storage":
            raise LookupError("temporary storage failure")
        if change == "document_during_read":
            env.admin.execute(
                "UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id=%s",
                (pin.track_id,),
            )
        return body

    env.service._result_storage = SimpleNamespace(get=get)
    if change == "consent":
        _withdraw_consent(env, case_id)
    elif change == "document":
        env.admin.execute(
            "UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id=%s", (pin.track_id,)
        )
    elif change == "version":
        request["expected_version"] += 1
    elif change == "foreign_reference":
        request["document_refs"] = ["document:approved:outside-this-dossier"]
    elif change == "unchecked":
        request["acknowledgements"].pop()
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/attachments/download", headers=_AUTH, json=request
    )
    assert response.status_code == (
        503
        if change == "storage"
        else 422
        if change == "unchecked"
        else 409
        if change == "version"
        else 403
    ), response.text
    assert not response.headers["content-type"].startswith("application/zip")
    if change not in {"storage", "document_during_read"}:
        assert reads == []
    else:
        assert reads == [key]


def test_consent_revocation_serializes_with_download_and_blocks_the_next_request(env):
    case_id, pin, key, body, ref = prepared(env)
    request = command(env, case_id, ref)
    reads = []

    def get(requested):
        reads.append(requested)
        env.admin.execute("SET lock_timeout='150ms'")
        try:
            with pytest.raises(psycopg.errors.LockNotAvailable):
                _withdraw_consent(env, case_id)
        finally:
            env.admin.execute("SET lock_timeout=0")
        return body

    env.service._result_storage = SimpleNamespace(get=get)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/attachments/download", headers=_AUTH, json=request
    )
    assert response.status_code == 200, response.text
    assert reads == [key]
    _withdraw_consent(env, case_id)
    refused = env.client.post(
        f"/v1/grants/dossiers/{case_id}/attachments/download", headers=_AUTH, json=request
    )
    assert refused.status_code == 403 and reads == [key]
