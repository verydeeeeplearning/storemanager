"""PLAN_40 F06 preparation-room persistence/API; no provider submission."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.tenant_scope import GucTenantScope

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
        "biz_type,region,apply_end) VALUES (%s,NULL,'dossier-fresh','지원 공고',"
        "'bizinfo','https://official.example/dossier-fresh','official_api','official',"
        "'allow',0.95,30,%s,'음식점','서울','20260730')",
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

    ready = PostgresResearchReadyCases(conn_factory)(DB_STORE_A, GucTenantScope(DB_TENANT_A))

    ids = [case.case_id for case in ready]
    assert answered_case in ids
    assert pending_case not in ids  # 아직 답을 기다리는 케이스는 대상이 아니다

    picked = next(case for case in ready if case.case_id == answered_case)
    assert [fact.fact_ref for fact in picked.facts] == ["safe-fact:employee-count:sha256"]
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

    other = PostgresResearchReadyCases(conn_factory)(DB_STORE_A, GucTenantScope(DB_TENANT_B))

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
    select = PostgresResearchReadyCases(conn_factory)
    assert case_id in [c.case_id for c in select(DB_STORE_A, GucTenantScope(DB_TENANT_A))]

    cancelled = client.post(
        f"/v1/grants/dossiers/{case_id}/cancel",
        headers=_auth(),
        json={"expected_version": 2},
    )
    assert cancelled.status_code == 200, cancelled.text

    assert case_id not in [c.case_id for c in select(DB_STORE_A, GucTenantScope(DB_TENANT_A))]
