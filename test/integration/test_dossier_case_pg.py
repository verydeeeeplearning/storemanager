"""PLAN_40 F06 preparation-room persistence/API; no provider submission."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports import ContextFact, RunContext, TokenBudget
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_policy, make_run_context
from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_OWNER = "dossier-owner"
_STAFF = "dossier-staff"
_OPPORTUNITY = "62000000-0000-0000-0000-000000000001"
_CONSENT = "72000000-0000-0000-0000-000000000001"


@pytest.fixture
def dossier_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw,"
        "employee_count,onboarding_state) "
        "VALUES (%s,%s,'A','음식점','서울',50000000,4,'STORE_ACTIVE'),"
        "(%s,%s,'B','제조업','부산',1000000,1,'STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE','grant-dossier-test-contract',1)",
        (str(uuid4()), DB_TENANT_A),
    )
    for actor, role in ((_OWNER, "owner"), (_STAFF, "staff")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    pg_admin.execute(
        "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,status,version) "
        "VALUES (%s,%s,%s,'grant_application_preparation','product','granted','v1')",
        (_CONSENT, DB_TENANT_A, _OWNER),
    )
    pg_admin.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
        "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
        "biz_type,region,apply_end,requirement_axes_extracted) VALUES "
        "(%s,NULL,'dossier-fresh','지원 공고',"
        "'bizinfo','https://official.example/dossier-fresh','official_api','official',"
        "'allow',0.95,30,%s,'음식점','서울','20260730',jsonb_build_array('biz_type','region','annual_revenue_krw','employee_count'))",
        (_OPPORTUNITY, _NOW),
    )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
    }
    service = PostgresGrantService(app_conn_factory, clock=lambda: _NOW)
    return (
        TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: identities[token],
                grant_service=service,
            )
        ),
        pg_admin,
        app_conn_factory,
    )


def _auth(token: str = "owner") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _retention_until() -> str:
    """지금으로부터 30일 뒤 — 벽시계가 지나도 만료되지 않는다."""
    return (datetime.now(UTC) + timedelta(days=30)).isoformat()


def _create_payload(source_version: str) -> dict[str, object]:
    return {
        "store_id": DB_STORE_A,
        "expected_source_version": source_version,
        "goal_ref": "goal:grant-preparation:dossier-fresh",
        "consent_ref": f"consent:{_CONSENT}",
        # DB의 보존 게이트는 `retention_until <= now()`를 실시간으로 판정한다. 고정 시각을
        # 쓰면 그 시각이 지나는 순간 테스트가 만료된다 — 실제로 2026-08-14T12:00Z를 넘기며
        # 깨졌다. 형제 테스트들처럼 now 기준 상대값을 쓴다.
        "retention_until": _retention_until(),
        "missing_fact_fields": ["employee_count"],
        "document_candidates": [
            {
                "document_ref": "document:approved:business-registration",
                "source_sha256": "b" * 64,
            }
        ],
        "idempotency_key": "dossier:create:fresh:v1",
    }


def test_dossier_preparation_is_ref_only_cas_and_has_zero_external_effect(
    dossier_client,
):
    client, admin, _ = dossier_client
    opportunity = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_auth(),
        params={"storeId": DB_STORE_A},
    ).json()["data"]
    payload = _create_payload(opportunity["source_version"])

    created = client.post(f"/v1/grants/{_OPPORTUNITY}/dossiers", headers=_auth(), json=payload)
    assert created.status_code == 201
    envelope = created.json()
    case_id = envelope["data"]["case_id"]
    assert envelope["data"]["state"] == "facts_needed"
    assert envelope["data"]["external_effect_count"] == 0
    assert envelope["effect_capability"] == "PROPOSAL_ONLY"
    assert envelope["data"]["submission_capability"] == "USER_MANUAL_ONLY"
    assert "raw" not in created.text.lower()
    manager_case = admin.execute(
        "SELECT feature_id,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"grant-dossier:{case_id}"),
    ).fetchone()
    assert manager_case is not None
    assert manager_case["feature_id"] == "F06"
    assert manager_case["lifecycle"] == "detected"
    assert manager_case["approval_refs"] == []
    assert manager_case["outbox_refs"] == []
    assert manager_case["receipt_refs"] == []

    replay = client.post(f"/v1/grants/{_OPPORTUNITY}/dossiers", headers=_auth(), json=payload)
    assert replay.status_code == 201
    assert replay.json()["data"]["case_id"] == case_id

    selected = client.post(
        f"/v1/grants/dossiers/{case_id}/documents/document:approved:business-registration/select",
        headers=_auth(),
        json={"expected_version": 1},
    )
    assert selected.status_code == 200
    assert selected.json()["data"]["version"] == 2

    answered = client.post(
        f"/v1/grants/dossiers/{case_id}/answers",
        headers=_auth(),
        json={
            "expected_version": 2,
            "answers": [
                {
                    "field": "employee_count",
                    "safe_fact_ref": "safe-fact:employee-count:sha256",
                    "source_sha256": "c" * 64,
                }
            ],
        },
    )
    assert answered.status_code == 200
    assert answered.json()["data"]["state"] == "matched_candidate"
    assert answered.json()["data"]["questions"][0]["answered"] is True

    assert (
        client.post(
            f"/v1/grants/dossiers/{case_id}/manual-submission",
            headers=_auth(),
            json={
                "expected_version": 3,
                "submitted_at": "2026-07-14T12:00:00+00:00",
                "portal": "bizinfo",
                "receipt_or_reference": "manual-only",
            },
        ).status_code
        == 409
    )

    admin.execute("UPDATE grants_catalog SET title='변경된 공고' WHERE id=%s", (_OPPORTUNITY,))
    detail = client.get(f"/v1/grants/dossiers/{case_id}", headers=_auth())
    assert detail.status_code == 200
    assert detail.json()["data"]["source_changed"] is True

    cancelled = client.post(
        f"/v1/grants/dossiers/{case_id}/cancel",
        headers=_auth(),
        json={"expected_version": 3},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["state"] == "cancelled"
    assert (
        admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"grant-dossier:{case_id}"),
        ).fetchone()["lifecycle"]
        == "cancelled"
    )
    assert (
        admin.execute(
            "SELECT count(*) FROM grant_dossier_answers WHERE tenant_id=%s AND case_id=%s",
            (DB_TENANT_A, case_id),
        ).fetchone()["count"]
        == 1
    )


@pytest.mark.security
def test_dossier_role_and_rls_scope_fail_closed(dossier_client):
    client, _, app_conn_factory = dossier_client
    source_version = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_auth(),
        params={"storeId": DB_STORE_A},
    ).json()["data"]["source_version"]

    assert (
        client.post(
            f"/v1/grants/{_OPPORTUNITY}/dossiers",
            headers=_auth("staff"),
            json=_create_payload(source_version),
        ).status_code
        == 403
    )

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B, "other", "owner").apply(conn)
        assert conn.execute("SELECT count(*) FROM grant_dossier_cases").fetchone()[0] == 0


# ─────────────────────────────────────────────────────────────────────────────
# 조사 착수 대상 선별 (PLAN_45 Phase 3.5b)
#
# 🔍 착수 계기는 판단이 아니라 상태기계가 이미 정해뒀다. `start_research`의 전제는
# 정확히 `state == MATCHED_CANDIDATE AND missing_facts == ()`다. 그래서 모델에게
# "지금 조사할까"를 묻는 툴을 붙이지 않고 이 조건을 질의한다.
# ─────────────────────────────────────────────────────────────────────────────


def _open_case(client, opportunity_version: str, *, idem: str, fields: list[str]) -> str:
    payload = _create_payload(opportunity_version)
    payload["idempotency_key"] = idem
    payload["missing_fact_fields"] = fields
    payload["goal_ref"] = f"goal:grant-preparation:{idem}"
    created = client.post(f"/v1/grants/{_OPPORTUNITY}/dossiers", headers=_auth(), json=payload)
    assert created.status_code == 201, created.text
    return created.json()["data"]["case_id"]


def test_only_cases_with_every_fact_answered_are_research_ready(dossier_client):
    """🚨 조사 대상은 '점주가 다 답한 matched 케이스'뿐 — 결정론적이다."""
    from src.infrastructure.agents.dossier_producer import PostgresResearchReadyCases

    client, _admin, conn_factory = dossier_client
    version = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_auth(),
        params={"storeId": DB_STORE_A},
    ).json()["data"]["source_version"]

    answered_case = _open_case(client, version, idem="ready:v1", fields=["employee_count"])
    pending_case = _open_case(client, version, idem="pending:v1", fields=["employee_count"])

    # 한쪽만 사실을 답한다.
    resp = client.post(
        f"/v1/grants/dossiers/{answered_case}/answers",
        headers=_auth(),
        json={
            "expected_version": 1,
            "answers": [
                {
                    "field": "employee_count",
                    "safe_fact_ref": "safe-fact:employee-count:sha256",
                    "source_sha256": "c" * 64,
                }
            ],
        },
    )
    assert resp.status_code == 200 and resp.json()["data"]["state"] == "matched_candidate"

    ready = PostgresResearchReadyCases(conn_factory, clock=lambda: _NOW)(
        DB_STORE_A, GucTenantScope(DB_TENANT_A)
    )

    ids = [case.case_id for case in ready]
    assert answered_case in ids
    assert pending_case not in ids  # 아직 답을 기다리는 케이스는 대상이 아니다

    picked = next(case for case in ready if case.case_id == answered_case)
    # Legacy ref-only answers cannot invent a value. The real profile is the fallback.
    assert all(fact.fact_ref.startswith("safe-fact:store-profile:") for fact in picked.facts)
    assert any(fact.text == '{"employee_count":4}' for fact in picked.facts)
    assert not any(fact.fact_ref == "safe-fact:employee-count:sha256" for fact in picked.facts)
    assert picked.store_id == DB_STORE_A


@pytest.mark.security
def test_research_ready_selection_stays_within_the_tenant(dossier_client):
    """🔒 선별도 테넌트를 넘지 않는다."""
    from src.infrastructure.agents.dossier_producer import PostgresResearchReadyCases

    client, _admin, conn_factory = dossier_client
    version = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_auth(),
        params={"storeId": DB_STORE_A},
    ).json()["data"]["source_version"]
    case_id = _open_case(client, version, idem="tenant:v1", fields=["employee_count"])
    client.post(
        f"/v1/grants/dossiers/{case_id}/answers",
        headers=_auth(),
        json={
            "expected_version": 1,
            "answers": [
                {
                    "field": "employee_count",
                    "safe_fact_ref": "safe-fact:employee-count:sha256",
                    "source_sha256": "c" * 64,
                }
            ],
        },
    )

    other = PostgresResearchReadyCases(conn_factory, clock=lambda: _NOW)(
        DB_STORE_A, GucTenantScope(DB_TENANT_B)
    )

    assert other == ()


@pytest.mark.security
def test_a_cancelled_case_is_never_research_ready(dossier_client):
    """🔒 사실을 다 답했어도 **취소된** 케이스는 조사하지 않는다.

    앞 테스트는 미답변 질문으로만 걸러진 케이스를 본다 — state 조건이 독립적으로
    검증되지 않았다(뮤테이션 실측: `state='matched_candidate'`를 `state IS NOT NULL`로
    바꿔도 통과했다). 취소는 사실이 다 채워진 채로 대상에서 빠져야 하는 상태다.
    """
    from src.infrastructure.agents.dossier_producer import PostgresResearchReadyCases

    client, _admin, conn_factory = dossier_client
    version = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_auth(),
        params={"storeId": DB_STORE_A},
    ).json()["data"]["source_version"]
    case_id = _open_case(client, version, idem="cancel:v1", fields=["employee_count"])
    client.post(
        f"/v1/grants/dossiers/{case_id}/answers",
        headers=_auth(),
        json={
            "expected_version": 1,
            "answers": [
                {
                    "field": "employee_count",
                    "safe_fact_ref": "safe-fact:employee-count:sha256",
                    "source_sha256": "c" * 64,
                }
            ],
        },
    )
    select = PostgresResearchReadyCases(conn_factory, clock=lambda: _NOW)
    assert case_id in [c.case_id for c in select(DB_STORE_A, GucTenantScope(DB_TENANT_A))]

    cancelled = client.post(
        f"/v1/grants/dossiers/{case_id}/cancel",
        headers=_auth(),
        json={"expected_version": 2},
    )
    assert cancelled.status_code == 200, cancelled.text

    assert case_id not in [c.case_id for c in select(DB_STORE_A, GucTenantScope(DB_TENANT_A))]


# ─────────────────────────────────────────────────────────────────────────────
# 조사 job이 결속된 케이스의 취소 (PLAN_70 Phase 3 · D-52)
#
# 운영 취소 경로는 `PostgresGrantService.cancel_dossier` 의 인라인 SQL 이다. job 이 아직
# 결속되지 않은 케이스를 취소하는 시험은 위에 있지만, `deep_agent_job_id` 가 있는 케이스
# (`dossier_researching`)의 분기는 어느 시험도 지나지 않았다. 이 분기가 끊기면 케이스는
# 취소됐는데 job 이 계속 돌면서 모델 예산을 쓴다.
#
# 이 묶음은 이미 맞는 코드를 고정하는 특성화 시험이다. 처음부터 초록이어야 하며, 시험이
# 정말 잡는지는 변이(분기를 지우거나 조건을 빼기)로 확인한다.
# ─────────────────────────────────────────────────────────────────────────────

_TICK_LEASE = "tick-worker-1"
_BUDGET_CAPS = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 100,
    "max_output_tokens": 100,
    "max_cost_krw": 100,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}
_JOB_WORKER = "dossier-worker-1"
_USAGE = {
    "model_calls": 1,
    "tool_calls": 0,
    "subagent_calls": 0,
    "input_tokens": 10,
    "output_tokens": 10,
    "cost_krw": 1,
    "latency_ms": 10,
}


@dataclass(frozen=True)
class _ResearchingCase:
    case_id: str
    job_id: str
    ctx: RunContext
    scope: GucTenantScope
    store: Any
    conn_factory: Any


def _researching_case(dossier_client, run_store, *, idem: str) -> _ResearchingCase:
    """운영과 같은 결속 경로로 `dossier_researching` 케이스와 queued job 을 만든다.

    생산자(`DossierResearchProducer`)가 tick 리스 아래에서 job 을 올리고, 아웃터 런타임
    어댑터(`PostgresDossierJobLink`)가 케이스를 job 에 결속한다. 손으로 상태를 UPDATE 하면
    0060 트리거가 요구하는 전이 경로를 지나지 않으므로 쓰지 않는다.
    """
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
    from src.infrastructure.agents.dossier_producer import DossierResearchProducer

    client, admin, conn_factory = dossier_client
    version = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_auth(),
        params={"storeId": DB_STORE_A},
    ).json()["data"]["source_version"]
    case_id = _open_case(client, version, idem=idem, fields=[])
    scope = GucTenantScope(DB_TENANT_A)
    ctx = make_run_context(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        run_id=str(uuid4()),
        capability="mon03",
        lease_owner=_TICK_LEASE,
        run_version=0,
    )
    # 예산 예약은 run 에 얼린 정책의 상한을 요구한다. 기본 정책에는 상한이 없다.
    ctx = replace(
        ctx,
        policy=make_policy(
            tenant_id=DB_TENANT_A, provider_allowlist=("openai",), budget_caps=_BUDGET_CAPS
        ),
    )
    run_store.create(ctx.identity, ctx.policy, scope, capability="mon03")
    with conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner=%s, lease_expires_at=now() + interval '10 minutes' "
            "WHERE tenant_id=%s AND run_id=%s",
            (_TICK_LEASE, DB_TENANT_A, ctx.identity.run_id),
        )
    # 예산 원장은 graph_runs 에 저장된 identity·정책과 요청의 값이 같아야 예약을 허용한다.
    # 저장 뒤 다시 읽은 값을 쓰면 직렬화 차이로 인한 불일치를 피한다.
    state = run_store.load(ctx.identity.run_id, scope)
    assert state.policy is not None
    ctx = replace(ctx, identity=state.identity, policy=state.policy)
    store = PostgresDeepAgentJobStore(conn_factory)
    producer = DossierResearchProducer(
        ctx=ctx,
        scope=scope,
        store=store,
        # 서비스 시계(`_NOW`)와 같은 시각을 쓴다. 다르면 도메인이 시간이 거꾸로 간다며
        # 취소를 거절한다.
        link_job=PostgresDossierJobLink(conn_factory, scope, lambda: _NOW),
    )
    job_ref = producer.request(
        case_id=case_id,
        facts=(ContextFact("safe-fact:a", "연매출 1억", "https://x/1", "internal", "trusted"),),
    )
    job_id = job_ref.removeprefix("deep-agent-job:")
    case = _case_row(admin, case_id)
    assert case["state"] == "dossier_researching"
    assert str(case["deep_agent_job_id"]) == job_id
    assert _job_row(admin, job_id)["status"] == "queued"
    return _ResearchingCase(case_id, job_id, ctx, scope, store, conn_factory)


def _case_row(admin, case_id: str) -> dict[str, Any]:
    row = admin.execute(
        "SELECT state,version,deep_agent_job_id FROM grant_dossier_cases "
        "WHERE tenant_id=%s AND case_id=%s",
        (DB_TENANT_A, case_id),
    ).fetchone()
    assert row is not None
    return row


def _job_row(admin, job_id: str) -> dict[str, Any]:
    row = admin.execute(
        "SELECT status,error_code,lease_owner,lease_expires_at,finished_at "
        "FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s",
        (DB_TENANT_A, job_id),
    ).fetchone()
    assert row is not None
    return row


def _job_events(admin, job_id: str) -> list[dict[str, Any]]:
    return admin.execute(
        "SELECT event_seq,event_name,details FROM deep_agent_job_events "
        "WHERE tenant_id=%s AND job_id=%s ORDER BY event_seq",
        (DB_TENANT_A, job_id),
    ).fetchall()


def _result_count(admin, job_id: str) -> int:
    return admin.execute(
        "SELECT count(*) AS n FROM deep_agent_results WHERE tenant_id=%s AND job_id=%s",
        (DB_TENANT_A, job_id),
    ).fetchone()["n"]


def _cancel_over_http(client, admin, case_id: str):
    return client.post(
        f"/v1/grants/dossiers/{case_id}/cancel",
        headers=_auth(),
        json={"expected_version": _case_row(admin, case_id)["version"]},
    )


def _reserve(research: _ResearchingCase, ledger, *, request_id: str):
    """위임된 worker 의 이름으로 모델 예산을 예약한다. 요청 구성은 호출마다 같다."""
    from src.infrastructure.agents.model_seam import build_agent_model_request

    request = build_agent_model_request(
        research.ctx,
        purpose="store_monitor",
        data_class="internal",
        prompt_ref="dossier-prompt:cancel-test",
        request_id=request_id,
    )
    delegated = replace(
        request,
        lease_owner=f"deep-agent:{research.job_id}:{_JOB_WORKER}",
        run_version=research.ctx.run_version,
    )
    return ledger.reserve(
        delegated,
        research.ctx.policy,
        TokenBudget(100, 100, 100),
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=20,
        reserved_cost_krw=5,
    )


def _complete(research: _ResearchingCase) -> None:
    research.store.complete(
        job_id=research.job_id,
        worker_id=_JOB_WORKER,
        result_ref=f"storage:dossier/{research.job_id}.json",
        output_schema_ref="schema:mon03-dossier.v1",
        output_digest="a" * 64,
        artifact_refs=(),
        provenance_refs=("safe-fact:a",),
        usage=_USAGE,
        scope=research.scope,
    )


@pytest.mark.security
@pytest.mark.parametrize("claimed", [False, True], ids=["queued", "running"])
def test_cancelling_a_researching_case_closes_its_job_and_rejects_later_reservations(
    dossier_client, run_store, claimed
):
    """🔒 조사 중인 케이스를 취소하면 job 도 닫히고, 닫힌 job 은 더 이상 예산을 예약하지 못한다."""
    from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger

    client, admin, conn_factory = dossier_client
    research = _researching_case(dossier_client, run_store, idem=f"cancel-job:{claimed}")
    ledger = PostgresModelBudgetLedger(conn_factory)
    expected_before = ["queued"]
    if claimed:
        row = research.store.claim_next(worker_id=_JOB_WORKER, scope=research.scope)
        assert row is not None and str(row["job_id"]) == research.job_id
        # 대조: 취소 전에는 같은 요청 구성이 허용된다. 이 줄이 없으면 요청이 잘못 구성돼서
        # 거절된 것과 취소가 거절시킨 것을 구별하지 못한다.
        before = _reserve(research, ledger, request_id="model-request:cancel:before")
        assert before.allowed, before.reason
        expected_before.append("claimed")
    assert [e["event_name"] for e in _job_events(admin, research.job_id)] == expected_before

    cancelled = _cancel_over_http(client, admin, research.case_id)

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["state"] == "cancelled"
    job = _job_row(admin, research.job_id)
    assert job["status"] == "cancelled"
    assert job["error_code"] == "cancelled"
    assert job["lease_owner"] is None and job["lease_expires_at"] is None
    assert job["finished_at"] is not None
    events = _job_events(admin, research.job_id)
    assert [e["event_name"] for e in events] == [*expected_before, "cancelled"]
    assert [e["event_seq"] for e in events] == list(range(1, len(events) + 1))
    assert events[-1]["details"] == {"source": "grant_dossier_case", "case_id": research.case_id}
    assert _case_row(admin, research.case_id)["state"] == "cancelled"
    assert (
        admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"grant-dossier:{research.case_id}"),
        ).fetchone()["lifecycle"]
        == "cancelled"
    )

    # 취소된 job 은 다시 집히지 않고, 이전 worker 이름으로도 예산을 예약하지 못한다.
    assert research.store.claim_next(worker_id="dossier-worker-2", scope=research.scope) is None
    if claimed:
        after = _reserve(research, ledger, request_id="model-request:cancel:after")
        assert after.allowed is False
        assert after.reason == "deep agent job claim mismatch"


@pytest.mark.security
def test_cancel_after_the_job_completed_keeps_the_result_and_still_cancels_the_case(
    dossier_client, run_store
):
    """🔒 이미 완료된 job 은 취소가 건드리지 않는다. 결과는 남고 케이스만 취소된다."""
    client, admin, _ = dossier_client
    research = _researching_case(dossier_client, run_store, idem="cancel-after-complete")
    assert research.store.claim_next(worker_id=_JOB_WORKER, scope=research.scope) is not None
    _complete(research)
    assert _job_row(admin, research.job_id)["status"] == "completed"
    assert _result_count(admin, research.job_id) == 1

    cancelled = _cancel_over_http(client, admin, research.case_id)

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["state"] == "cancelled"
    assert _case_row(admin, research.case_id)["state"] == "cancelled"
    job = _job_row(admin, research.job_id)
    assert job["status"] == "completed" and job["error_code"] is None
    assert _result_count(admin, research.job_id) == 1
    names = [e["event_name"] for e in _job_events(admin, research.job_id)]
    assert names == ["queued", "claimed", "completed"]


@pytest.mark.security
def test_cancel_before_completion_makes_the_worker_lose_and_leaves_no_result(
    dossier_client, run_store
):
    """🔒 취소가 먼저 커밋되면 뒤늦게 끝난 worker 의 완료는 거절되고 결과 행이 생기지 않는다."""
    from src.infrastructure.agents.deep_agent_jobs import DeepAgentCancelled

    client, admin, _ = dossier_client
    research = _researching_case(dossier_client, run_store, idem="complete-after-cancel")
    assert research.store.claim_next(worker_id=_JOB_WORKER, scope=research.scope) is not None
    assert _cancel_over_http(client, admin, research.case_id).status_code == 200

    with pytest.raises(DeepAgentCancelled):
        _complete(research)

    assert _result_count(admin, research.job_id) == 0
    job = _job_row(admin, research.job_id)
    assert job["status"] == "cancelled" and job["error_code"] == "cancelled"
    names = [e["event_name"] for e in _job_events(admin, research.job_id)]
    assert names == ["queued", "claimed", "cancelled"]


def _wait_for_lock_waiters(admin, expected: int, *, timeout: float = 15.0) -> None:
    """job 행 잠금을 기다리는 백엔드가 `expected` 개가 될 때까지 기다린다."""
    deadline = time.monotonic() + timeout
    waiting = 0
    while time.monotonic() < deadline:
        waiting = admin.execute(
            "SELECT count(*) AS n FROM pg_stat_activity WHERE datname = current_database() "
            "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'"
        ).fetchone()["n"]
        if waiting >= expected:
            return
        time.sleep(0.05)
    raise AssertionError(f"잠금 대기 {expected}개를 기다렸으나 {waiting}개뿐이었다")


@pytest.mark.security
@pytest.mark.parametrize("first", ["cancel", "complete"])
def test_concurrent_cancel_and_complete_leave_exactly_one_terminal_job_state(
    dossier_client, run_store, admin_conn_factory, first
):
    """🔒 취소와 완료가 같은 job 행을 동시에 노려도 종결 상태는 정확히 하나다.

    별도 연결이 job 행을 잡아 둔 채로 두 호출을 모두 잠금 대기에 세운 뒤 풀어 준다. 어느 쪽이
    먼저 깨어나는지는 단언하지 않는다. 두 순서 모두에서 같은 불변식이 성립해야 한다.
    """
    from src.infrastructure.agents.deep_agent_jobs import DeepAgentCancelled

    _client, admin, conn_factory = dossier_client
    research = _researching_case(dossier_client, run_store, idem=f"race:{first}")
    assert research.store.claim_next(worker_id=_JOB_WORKER, scope=research.scope) is not None
    service = PostgresGrantService(conn_factory, clock=lambda: _NOW)
    owner = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    version = _case_row(admin, research.case_id)["version"]

    def cancel() -> None:
        service.cancel_dossier(owner, case_id=research.case_id, expected_version=version)

    def complete() -> None:
        _complete(research)

    calls = {"cancel": cancel, "complete": complete}
    order = [first, "complete" if first == "cancel" else "cancel"]
    holder = admin_conn_factory()
    errors: dict[str, BaseException | None] = {}
    holder.execute(
        "SELECT 1 FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s FOR UPDATE",
        (DB_TENANT_A, research.job_id),
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {}
        try:
            for position, name in enumerate(order, start=1):
                futures[name] = pool.submit(calls[name])
                _wait_for_lock_waiters(admin, position)
        finally:
            # 대기 확인이 실패해도 잠금은 반드시 풀어야 한다. 풀지 않으면 `with` 블록이
            # 잠금을 기다리는 스레드를 기다리며 영원히 멈춘다.
            holder.commit()
            holder.close()
        for name, future in futures.items():
            errors[name] = future.exception(timeout=30)

    assert errors["cancel"] is None, errors["cancel"]
    job = _job_row(admin, research.job_id)
    events = _job_events(admin, research.job_id)
    assert [e["event_seq"] for e in events] == list(range(1, len(events) + 1))
    names = [e["event_name"] for e in events]
    assert names.count("completed") + names.count("cancelled") == 1
    assert job["status"] in {"completed", "cancelled"}
    if job["status"] == "cancelled":
        assert isinstance(errors["complete"], DeepAgentCancelled), errors["complete"]
        assert _result_count(admin, research.job_id) == 0
        assert names == ["queued", "claimed", "cancelled"]
    else:
        assert errors["complete"] is None, errors["complete"]
        assert _result_count(admin, research.job_id) == 1
        assert names == ["queued", "claimed", "completed"]
    assert _case_row(admin, research.case_id)["state"] == "cancelled"


def test_a_dossier_cannot_be_opened_for_a_notice_whose_requirements_were_never_read(
    dossier_client,
):
    """🔴 F030 -> F031: 요건 정보가 없는 공고가 `pass` 라서 서류 준비가 열렸다.

    매장 정보가 충분해도 공고 쪽 자격 요건을 읽지 못했다면 '자격 있음' 이라 말할 근거가 없다.
    """
    client, admin, _ = dossier_client
    unread = "62000000-0000-0000-0000-0000000000f0"
    admin.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
        "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
        "apply_end) VALUES (%s,NULL,'dossier-unread','요건 미확인 공고','bizinfo',"
        "'https://official.example/dossier-unread','official_api','official','allow',"
        "0.95,30,%s,'20260730')",
        (unread, _NOW),
    )
    detail = client.get(
        f"/v1/grants/opportunities/{unread}", headers=_auth(), params={"storeId": DB_STORE_A}
    ).json()["data"]
    assert detail["preparation_allowed"] is False
    assert "grant_requirements_unconfirmed" in detail["preparation_block_reasons"]

    created = client.post(
        f"/v1/grants/{unread}/dossiers",
        headers=_auth(),
        json=_create_payload(detail["source_version"]),
    )

    assert created.status_code == 422, created.text
    assert admin.execute("SELECT count(*) AS n FROM grant_dossier_cases").fetchone()["n"] == 0
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM manager_cases WHERE source_ref LIKE 'grant-dossier:%%'"
        ).fetchone()["n"]
        == 0
    )


def test_a_dossier_opens_once_the_notice_requirements_are_declared_read(dossier_client):
    """🔒 양성 대조 - 요건을 읽어 제한이 없다고 확인된 공고는 열린다."""
    client, _admin, _ = dossier_client
    detail = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_auth(),
        params={"storeId": DB_STORE_A},
    ).json()["data"]
    assert detail["preparation_allowed"] is True, detail["preparation_block_reasons"]
    created = client.post(
        f"/v1/grants/{_OPPORTUNITY}/dossiers",
        headers=_auth(),
        json=_create_payload(detail["source_version"]),
    )
    assert created.status_code == 201, created.text
