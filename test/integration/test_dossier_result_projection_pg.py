"""A completed worker result reaches draft_ready without another model invocation."""

import hashlib
import json
from types import SimpleNamespace

import pytest
from src.infrastructure.agents.dossier_result_projection import PostgresDossierResultProjection

from test.integration.test_dossier_transition_currency_pg import (
    _JOB_WORKER,
    _USAGE,
    _enqueue_job,
    _expire_retention,
    _open_case,
    _revise_notice,
    _withdraw_consent,
)
from test.integration.test_dossier_transition_currency_pg import (
    env as env,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def completed_result(env, *, evidence="safe-fact:a", citation="https://x/1", idem="projection"):
    case_id = _open_case(env, idem, fields=[])
    job = _enqueue_job(env, case_id, link=True)
    assert job.store.claim_next(worker_id=_JOB_WORKER, scope=job.scope) is not None
    body = json.dumps(
        {
            "field_evidence_map": [{"field": "revenue", "evidence_ref": evidence}],
            "citations": [citation],
            "unresolved_conflicts": [],
        }
    ).encode()
    digest = hashlib.sha256(body).hexdigest()
    key = f"{job.scope.tenant_id}/dossier-drafts/{job.job_id}/{digest}.json"
    job.store.complete(
        job_id=job.job_id,
        worker_id=_JOB_WORKER,
        result_ref=f"storage:{key}",
        output_schema_ref="schema:mon03-dossier.v1",
        output_digest=digest,
        artifact_refs=(),
        provenance_refs=("safe-fact:a",),
        usage=_USAGE,
        scope=job.scope,
    )
    return case_id, job, key, body


def test_completed_result_is_projected_once_using_the_current_case_and_admitted_refs(env):
    case_id, job, key, body = completed_result(env)
    fetched = []
    projector = PostgresDossierResultProjection(
        env.factory,
        SimpleNamespace(get=lambda requested: fetched.append(requested) or body),
        clock=env.clock,
    )
    first = projector.run_once(job.scope, limit=1)
    assert first.projected == (case_id,) and first.errors == first.held == ()
    assert env.case(case_id)["state"] == "draft_ready"
    assert env.case(case_id)["version"] == 3
    assert projector.run_once(job.scope, limit=1).projected == ()
    assert fetched == [key]
    assert (
        env.admin.execute(
            "SELECT count(*) AS n FROM grant_dossier_artifacts WHERE case_id=%s", (case_id,)
        ).fetchone()["n"]
        == 1
    )
    assert (
        env.admin.execute(
            "SELECT count(*) AS n FROM model_budget_reservations WHERE deep_agent_job_id=%s",
            (job.job_id,),
        ).fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize(
    "change", ["withdrawn", "revised", "expired", "corrupt", "foreign_evidence", "foreign_citation"]
)
def test_current_authority_and_stored_content_are_checked_before_draft_promotion(env, change):
    case_id, job, key, body = completed_result(
        env,
        evidence="safe-fact:foreign" if change == "foreign_evidence" else "safe-fact:a",
        citation="https://foreign.example/1" if change == "foreign_citation" else "https://x/1",
    )
    if change == "withdrawn":
        _withdraw_consent(env, case_id)
    elif change == "revised":
        _revise_notice(env, case_id)
    elif change == "expired":
        _expire_retention(env, case_id)
    if change == "corrupt":
        body += b" "
    projector = PostgresDossierResultProjection(
        env.factory, SimpleNamespace(get=lambda _key: body), clock=env.clock
    )
    result = projector.run_once(job.scope, limit=1)
    assert result.projected == ()
    assert result.errors or result.held
    assert env.case(case_id)["state"] == "dossier_researching"
    assert (
        env.admin.execute(
            "SELECT count(*) AS n FROM grant_dossier_artifacts WHERE case_id=%s", (case_id,)
        ).fetchone()["n"]
        == 0
    )


def test_production_worker_recovers_a_storage_failure_without_reexecuting_a_model(env, monkeypatch):
    from dataclasses import replace

    from src.infrastructure.composition import config
    from src.infrastructure.composition.runtime import build_dossier_worker

    case_id, job, key, body = completed_result(env)
    monkeypatch.setattr(config, "_list_tenant_ids", lambda _factory: [job.scope.tenant_id])
    failed = [True]

    def get(requested):
        assert requested == key
        if failed[0]:
            raise LookupError("temporary storage outage")
        return body

    worker = build_dossier_worker(
        app_factory=env.factory,
        admin_factory=env.factory,
        storage=SimpleNamespace(get=get),
        gateway=SimpleNamespace(
            complete=lambda *_args: pytest.fail("completed result ran a model")
        ),
        worker_id=_JOB_WORKER,
        clock=env.clock,
    )
    assert worker is not None
    worker = replace(worker, result_projection=replace(worker.result_projection, clock=env.clock))
    first = worker.run_once()
    assert first["errors"] == [job.scope.tenant_id]
    assert first["projection_errors"] == [case_id]
    assert env.case(case_id)["state"] == "dossier_researching"
    failed[0] = False
    second = worker.run_once()
    assert second["projected_cases"] == [case_id] and second["errors"] == []
    assert second["job_ids"] == []
    assert env.case(case_id)["state"] == "draft_ready"
    assert worker.run_once()["projected_cases"] == []


def test_concurrent_projectors_create_one_artifact_and_one_case_transition(env):
    from concurrent.futures import ThreadPoolExecutor

    case_id, job, _, body = completed_result(env)
    projector = PostgresDossierResultProjection(
        env.factory, SimpleNamespace(get=lambda _key: body), clock=env.clock
    )
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: projector.run_once(job.scope, limit=1), range(2)))
    assert sum(len(result.projected) for result in results) == 1
    assert all(result.errors == () for result in results)
    assert env.case(case_id)["version"] == 3
    assert (
        env.admin.execute(
            "SELECT count(*) AS n FROM grant_dossier_artifacts WHERE case_id=%s", (case_id,)
        ).fetchone()["n"]
        == 1
    )


def test_real_worker_graph_projects_its_new_result_before_returning(env, monkeypatch):
    from dataclasses import replace

    from src.domain.interfaces.ports import ContextFact, ModelToolCall
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
    from src.infrastructure.agents.dossier_producer import DossierResearchProducer
    from src.infrastructure.composition import config, parts
    from src.infrastructure.composition.runtime import build_dossier_worker
    from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
    from src.infrastructure.model.gateway import StaticModelGateway
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    from test.builders import make_model_usage
    from test.integration.test_dossier_runner_pg import _seed_budgeted_parent

    case_id = _open_case(env, "worker-graph-projection", fields=[])
    scope = GucTenantScope(env.identity.tenant_id)
    parent = _seed_budgeted_parent(env.run_store, scope, env.admin, env.identity.store_id)
    job_ref = DossierResearchProducer(
        ctx=parent,
        scope=scope,
        store=PostgresDeepAgentJobStore(env.factory),
        link_job=PostgresDossierJobLink(env.factory, scope, env.clock),
    ).request(
        case_id=case_id,
        facts=(ContextFact("safe-fact:a", "revenue", "https://x/1", "internal", "trusted"),),
        citation_refs=("https://x/1",),
    )
    calls, objects = [], {}
    structured = {
        "field_evidence_map": [{"field": "revenue", "evidence_ref": "safe-fact:a"}],
        "citations": ["https://x/1"],
        "unresolved_conflicts": [],
    }

    def provider(payload):
        calls.append(payload)
        return (
            "",
            make_model_usage(
                input_tokens=10, output_tokens=20, model_name=parent.identity.model_name
            ),
            (ModelToolCall("MON03DossierDraft", structured, "draft-response"),),
        )

    monkeypatch.setattr(config, "_list_tenant_ids", lambda _factory: [scope.tenant_id])
    monkeypatch.setattr(parts, "build_runtime_artifact_resolver", lambda: None)
    worker = build_dossier_worker(
        app_factory=env.factory,
        admin_factory=env.factory,
        storage=SimpleNamespace(
            put=lambda key, body, **_kw: objects.__setitem__(key, body), get=objects.__getitem__
        ),
        gateway=StaticModelGateway(
            provider=provider,
            provider_name=parent.policy.provider_allowlist[0],
            model_name=parent.identity.model_name,
            budget_ledger=PostgresModelBudgetLedger(env.factory),
        ),
        worker_id=_JOB_WORKER,
        clock=env.clock,
    )
    assert worker is not None
    worker = replace(worker, result_projection=replace(worker.result_projection, clock=env.clock))
    result = worker.run_once()
    assert result["errors"] == [] and result["projected_cases"] == [case_id]
    assert result["job_ids"] == [job_ref.removeprefix("deep-agent-job:")]
    assert env.case(case_id)["state"] == "draft_ready"
    assert len(calls) == len(objects) == 1
    assert worker.run_once()["job_ids"] == [] and len(calls) == 1


def test_held_or_invalid_results_do_not_consume_the_projection_success_limit(env):
    records = sorted([completed_result(env, idem="a"), completed_result(env, idem="b")])
    bad_case, bad_job, bad_key, bad_body = records[0]
    good_case, good_job, good_key, good_body = records[1]
    bad_body += b" "
    objects = {bad_key: bad_body, good_key: good_body}
    report = PostgresDossierResultProjection(
        env.factory, SimpleNamespace(get=objects.__getitem__), clock=env.clock
    ).run_once(good_job.scope, limit=1)
    assert report.projected == (good_case,) and report.errors == (bad_case,)
    assert env.case(bad_case)["state"] == "dossier_researching"
