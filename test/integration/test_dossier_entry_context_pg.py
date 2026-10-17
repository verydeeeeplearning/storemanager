"""실제 웹 시작 요청에서 admitted 입력과 초안 자동 연결까지 확인합니다."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
from src.infrastructure.agents.dossier_producer import (
    DossierResearchProducer,
    PostgresResearchReadyCases,
)
from src.infrastructure.composition import config, parts
from src.infrastructure.composition.runtime import build_dossier_worker
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_model_usage
from test.conftest import DB_TENANT_B
from test.integration.test_dossier_runner_pg import _seed_budgeted_parent
from test.integration.test_dossier_transition_currency_pg import _AUTH, _CONSENT, _OPPORTUNITY
from test.integration.test_dossier_transition_currency_pg import env as env  # noqa: F401

pytestmark = pytest.mark.integration


def open_web_case(env):
    # web/lib/dossier-actions.ts createBody의 실제 입력: 질문·문서 후보가 없습니다.
    response = env.client.post(
        f"/v1/grants/{_OPPORTUNITY}/dossiers",
        headers=_AUTH,
        json={
            "store_id": env.identity.store_id,
            "expected_source_version": env.source_version(),
            "goal_ref": "goal:grant-preparation:web-entry",
            "consent_ref": f"consent:{_CONSENT}",
            "retention_until": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
            "missing_fact_fields": [],
            "document_candidates": [],
            "idempotency_key": "dossier:web-entry",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["case_id"]


@pytest.mark.parametrize("basis_change", [None, "withdrawn", "revised", "expired", "deadline"])
@pytest.mark.parametrize("entry_kind", ["web", "failed", "supplement"])
def test_web_entry_freezes_real_profile_facts_and_projects_a_draft(
    env, monkeypatch, basis_change, entry_kind
):
    previous = None
    if entry_kind == "web":
        case_id = open_web_case(env)
    else:
        from test.integration.test_dossier_preparation_round_pg import parent_case, round_body

        previous = parent_case(env, entry_kind)
        before = env.case(previous), env.rows_written(previous)
        response = env.client.post(
            f"/v1/grants/dossiers/{previous}/preparations",
            headers=_AUTH,
            json=round_body(env, previous),
        )
        assert response.status_code == 201, response.text
        case_id = response.json()["data"]["case_id"]
    scope = GucTenantScope(env.identity.tenant_id)
    selector = PostgresResearchReadyCases(env.factory, clock=env.clock)
    selected = selector(env.identity.store_id, scope)
    assert len(selected) == 1 and selected[0].case_id == case_id
    facts = selected[0].facts
    assert len(facts) == 4
    assert {fact.text for fact in facts} == {
        '{"biz_type":"음식점"}',
        '{"region":"서울"}',
        '{"annual_revenue_krw":50000000}',
        '{"employee_count":4}',
    }
    assert all(fact.fact_ref.startswith("safe-fact:store-profile:") for fact in facts)
    assert all(fact.citation_ref == fact.fact_ref for fact in facts)
    assert selector(env.identity.store_id, scope)[0].facts == facts

    parent = _seed_budgeted_parent(env.run_store, scope, env.admin, env.identity.store_id)
    job_ref = DossierResearchProducer(
        ctx=parent,
        scope=scope,
        store=PostgresDeepAgentJobStore(env.factory),
        link_job=PostgresDossierJobLink(env.factory, scope, env.clock),
    ).request(case_id=case_id, facts=facts, citation_refs=selected[0].citation_refs)
    # 현재 프로필이 바뀌어도 이미 승인된 조사 입력은 바뀌지 않습니다.
    env.admin.execute("UPDATE stores SET employee_count=9 WHERE id=%s", (env.identity.store_id,))
    if basis_change:
        from test.integration.test_dossier_transition_currency_pg import (
            _expire_retention,
            _pass_deadline,
            _revise_notice,
            _withdraw_consent,
        )

        {
            "withdrawn": _withdraw_consent,
            "revised": _revise_notice,
            "expired": _expire_retention,
            "deadline": _pass_deadline,
        }[basis_change](env, case_id)
    calls, objects = [], {}

    def provider(payload):
        calls.append(payload)
        return (
            "",
            make_model_usage(
                input_tokens=10, output_tokens=20, model_name=parent.identity.model_name
            ),
            (
                ModelToolCall(
                    "MON03DossierDraft",
                    {
                        "field_evidence_map": [
                            {"field": "employee_count", "evidence_ref": facts[-1].fact_ref}
                        ],
                        "citations": list(selected[0].citation_refs),
                        "unresolved_conflicts": [],
                    },
                    "web-draft",
                ),
            ),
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
        worker_id="web-entry-worker",
        clock=env.clock,
    )
    assert worker is not None
    worker = replace(worker, result_projection=replace(worker.result_projection, clock=env.clock))
    result = worker.run_once()
    if basis_change:
        assert calls == [] and objects == {}
        assert result["projected_cases"] == []
        assert (
            env.admin.execute(
                "SELECT count(*) AS n FROM model_budget_reservations WHERE deep_agent_job_id=%s",
                (job_ref.removeprefix("deep-agent-job:"),),
            ).fetchone()["n"]
            == 0
        )
        return
    assert result["errors"] == [] and result["projected_cases"] == [case_id]
    assert result["job_ids"] == [job_ref.removeprefix("deep-agent-job:")]
    assert env.case(case_id)["state"] == "draft_ready"
    frozen = env.admin.execute(
        "SELECT context_projection FROM deep_agent_jobs WHERE job_id=%s",
        (job_ref.removeprefix("deep-agent-job:"),),
    ).fetchone()["context_projection"]
    assert frozen["facts"][-1]["text"] == '{"employee_count":4}'
    detail = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH)
    assert detail.status_code == 200, detail.text
    preview = detail.json()["data"]["artifacts"][0]["field_previews"][0]
    assert preview["field"] == "employee_count" and preview["value"] == "4"
    assert preview["source_kind"] == "store_profile" and preview["status"] == "available"
    assert len(calls) == len(objects) == 1
    assert worker.run_once()["job_ids"] == [] and len(calls) == 1
    assert env.rows_written(case_id)["grant_dossier_manual_attestations"] == 0
    if previous:
        assert (env.case(previous), env.rows_written(previous)) == before
        review = env.client.post(
            f"/v1/grants/dossiers/{case_id}/review",
            headers=_AUTH,
            json={
                "expected_version": env.case(case_id)["version"],
                "review_ref": "review:new-round-human",
                "reviewed_at": env.clock().isoformat(),
            },
        )
        assert review.status_code == 200, review.text
        manual = env.client.post(
            f"/v1/grants/dossiers/{case_id}/manual-submission",
            headers=_AUTH,
            json={
                "expected_version": env.case(case_id)["version"],
                "submitted_at": env.clock().isoformat(),
                "portal": "bizinfo",
                "receipt_or_reference": "manual-only-new-round",
            },
        )
        assert manual.status_code == 200, manual.text
        assert env.case(case_id)["state"] == "submitted_manually"
        assert env.rows_written(case_id)["grant_dossier_manual_attestations"] == 1
        assert (env.case(previous), env.rows_written(previous)) == before


@pytest.mark.parametrize("change", ["pii", "empty", "foreign", "withdrawn", "no_facts"])
def test_profile_context_never_admits_unsafe_or_out_of_scope_values(env, change):
    case_id = open_web_case(env)
    if change in {"pii", "empty"}:
        value = "점주 이메일: owner@example.com" if change == "pii" else ""
        env.admin.execute(
            "UPDATE stores SET biz_type=%s WHERE id=%s", (value, env.identity.store_id)
        )
    if change == "withdrawn":
        from test.integration.test_dossier_transition_currency_pg import _withdraw_consent

        _withdraw_consent(env, case_id)
    if change == "no_facts":
        env.admin.execute(
            "UPDATE stores SET biz_type='',region='',annual_revenue_krw=NULL,"
            "employee_count=NULL WHERE id=%s",
            (env.identity.store_id,),
        )
    scope = GucTenantScope(DB_TENANT_B if change == "foreign" else env.identity.tenant_id)
    selected = PostgresResearchReadyCases(env.factory, clock=env.clock)(
        env.identity.store_id, scope
    )
    # Changed/missing store facts cannot silently remain an eligible research input.
    assert selected == ()
