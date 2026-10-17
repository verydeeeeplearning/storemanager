"""BIL-01 F06: direct API admission and retained records with one signed JWT/app RLS."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.domain.entities.onboarding import BillingState
from src.infrastructure.api.grants import PostgresGrantService, create_grant_router
from src.infrastructure.api.onboarding import PostgresOnboardingService, create_onboarding_router
from src.infrastructure.auth.identity_claims import CLAIM_NAMESPACE, derive_actor_id
from src.infrastructure.auth.identity_platform_jwt import (
    IdentityPlatformJWTVerifier,
    identity_platform_issuer,
)
from src.infrastructure.drivers.onboarding_mock import (
    MockMapSearchAdapter,
    MockPaymentGatewayAdapter,
)
from src.infrastructure.onboarding_config import grace_policy_from_env

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration
_SUBJECT = "bil-01-grants-owner"
_PROJECT = "bil-01-grants-local"
_OPPORTUNITY = "62000000-0000-0000-0000-000000000066"
_CONSENT = "72000000-0000-0000-0000-000000000066"
_TABLES = (
    "grant_dossier_cases",
    "grant_dossier_questions",
    "grant_dossier_answers",
    "grant_dossier_document_candidates",
    "grant_dossier_document_selections",
    "grant_dossier_artifacts",
    "grant_dossier_reviews",
    "grant_dossier_manual_attestations",
    "grant_dossier_supplements",
    "manager_cases",
    "deep_agent_jobs",
    "outbox",
)


@pytest.fixture
def paid_grants(pg_admin, app_conn_factory, admin_conn_factory):
    now = datetime.now(UTC)
    actor = derive_actor_id(_SUBJECT)
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'Paid grants'),(%s,'Foreign grants')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state,biz_type,region,"
        "annual_revenue_krw,employee_count) VALUES "
        "(%s,%s,'Paid','STORE_ACTIVE','food','Seoul',50000000,4),"
        "(%s,%s,'Foreign','STORE_ACTIVE','food','Seoul',50000000,4)",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A),
    )
    # An opaque plan and no next billing date cannot substitute for current state.
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE','opaque-grant-contract',1)",
        (str(uuid4()), DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,status,version) "
        "VALUES (%s,%s,%s,'grant_application_preparation','product','granted','v1')",
        (_CONSENT, DB_TENANT_A, actor),
    )
    pg_admin.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
        "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
        "biz_type,region,apply_end,requirement_axes_extracted) VALUES "
        "(%s,NULL,'bil01-grant','Official grant',"
        "'bizinfo','https://official.example/bil01','official_api','official',"
        "'allow',0.95,30,%s,'food','Seoul',%s,jsonb_build_array('biz_type','region','annual_revenue_krw','employee_count'))",
        (_OPPORTUNITY, now, (now + timedelta(days=30)).strftime("%Y%m%d")),
    )
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(
        {
            "sub": _SUBJECT,
            "aud": _PROJECT,
            "iss": identity_platform_issuer(_PROJECT),
            "iat": now,
            "exp": now + timedelta(hours=1),
            CLAIM_NAMESPACE: {"tenant_id": DB_TENANT_A, "role": "owner"},
        },
        key,
        algorithm="RS256",
    )
    verifier = IdentityPlatformJWTVerifier(
        _PROJECT,
        token_verifier=lambda raw, audience: jwt.decode(
            raw,
            key.public_key(),
            algorithms=["RS256"],
            audience=audience,
            issuer=identity_platform_issuer(_PROJECT),
        ),
    )
    app = FastAPI()
    app.include_router(
        create_grant_router(
            identity_resolver=verifier.verify,
            service=PostgresGrantService(app_conn_factory, clock=lambda: now),
        )
    )
    app.include_router(
        create_onboarding_router(
            identity_resolver=verifier.verify,
            service=PostgresOnboardingService(
                app_conn_factory,
                billing_conn_factory=admin_conn_factory,
                payment_gateway=MockPaymentGatewayAdapter(),
                map_search=MockMapSearchAdapter(),
                grace_policy=grace_policy_from_env(),
                phone_pepper="local-grants-pepper-at-least-16-chars",
            ),
        )
    )
    client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    listed = _matches(client)
    assert listed.status_code == 200, listed.text
    body = {
        "store_id": DB_STORE_A,
        "expected_source_version": listed.json()["data"]["items"][0]["source_version"],
        "goal_ref": "goal:grants-entitlement",
        "consent_ref": f"consent:{_CONSENT}",
        "retention_until": (now + timedelta(days=90)).isoformat(),
        "missing_fact_fields": ["employee_count"],
        "document_candidates": [
            {"document_ref": "document:approved:registration", "source_sha256": "b" * 64}
        ],
        "idempotency_key": "grants:paid-create",
    }
    return client, body, now


def _matches(client, store_id=DB_STORE_A):
    return client.get("/v1/grants/matches", params={"store_id": store_id})


def _create(client, body):
    return client.post(f"/v1/grants/{_OPPORTUNITY}/dossiers", json=body)


def _stored_rows(admin):
    return {
        table: admin.execute(
            f"SELECT row_to_json(t) AS data FROM {table} t WHERE tenant_id=%s "
            "ORDER BY row_to_json(t)::text",
            (DB_TENANT_A,),
        ).fetchall()
        for table in _TABLES
    }


def test_same_signed_jwt_cancellation_blocks_new_work_but_retains_dossier_and_cancel(
    paid_grants, pg_admin
):
    client, body, now = paid_grants
    created = _create(client, body)
    assert created.status_code == 201, created.text
    case_id = created.json()["data"]["case_id"]
    replay = _create(client, body)
    assert replay.status_code == 201 and replay.json()["data"]["case_id"] == case_id
    before = _stored_rows(pg_admin)
    cancelled = client.post("/v1/billing/subscriptions/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "CANCELLED"

    assert _matches(client).status_code == 403
    assert (
        client.get(
            f"/v1/grants/opportunities/{_OPPORTUNITY}", params={"storeId": DB_STORE_A}
        ).status_code
        == 403
    )
    assert _create(client, body).status_code == 403
    assert _create(client, {**body, "idempotency_key": "grants:after-cancel"}).status_code == 403
    for path, payload in (
        (
            "answers",
            {
                "answers": [
                    {
                        "field": "employee_count",
                        "safe_fact_ref": "safe-fact:count",
                        "source_sha256": "c" * 64,
                    }
                ]
            },
        ),
        ("documents/document:approved:registration/select", {}),
        (
            "supplements",
            {"request_ref": "manual-supplement:request", "recorded_at": now.isoformat()},
        ),
    ):
        response = client.post(
            f"/v1/grants/dossiers/{case_id}/{path}", json={"expected_version": 1, **payload}
        )
        assert response.status_code == 403, response.text
    assert _stored_rows(pg_admin) == before

    retained = client.get(f"/v1/grants/dossiers/{case_id}")
    assert retained.status_code == 200, retained.text
    assert retained.json()["data"] == created.json()["data"]
    assert retained.json()["available_actions"] == ["cancel"]
    assert client.get("/v1/billing/subscriptions/current").status_code == 200
    stopped = client.post(f"/v1/grants/dossiers/{case_id}/cancel", json={"expected_version": 1})
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["data"]["state"] == "cancelled"
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, derive_actor_id(_SUBJECT)),
    )
    assert client.get(f"/v1/grants/dossiers/{case_id}").status_code == 403


@pytest.mark.parametrize(
    "state", [None, BillingState.PENDING, BillingState.DECLINED, BillingState.PAST_DUE]
)
def test_current_missing_or_nonactive_payment_denies_direct_grant_reads_and_creation(
    paid_grants, pg_admin, state
):
    client, body, _ = paid_grants
    if state is None:
        pg_admin.execute("DELETE FROM billing_subscriptions WHERE tenant_id=%s", (DB_TENANT_A,))
    else:
        pg_admin.execute(
            "UPDATE billing_subscriptions SET state=%s WHERE tenant_id=%s", (state, DB_TENANT_A)
        )
    before = _stored_rows(pg_admin)
    assert _matches(client).status_code == 403
    assert _create(client, body).status_code == 403
    assert _stored_rows(pg_admin) == before


def test_paid_grants_do_not_admit_a_foreign_or_draft_store(paid_grants, pg_admin):
    client, body, _ = paid_grants
    assert _matches(client, DB_STORE_B).status_code == 403
    assert _create(client, {**body, "store_id": DB_STORE_B}).status_code == 403
    pg_admin.execute("UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE id=%s", (DB_STORE_A,))
    before = _stored_rows(pg_admin)
    assert _matches(client).status_code == 403
    assert _create(client, body).status_code == 403
    assert _stored_rows(pg_admin) == before
