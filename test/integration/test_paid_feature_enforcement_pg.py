"""BIL-01: current paid entitlement on direct F05 APIs with one signed JWT and app RLS."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.domain.entities.onboarding import BillingState
from src.infrastructure.api.finance import PostgresFinanceService, create_finance_router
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
_DAY = date(2026, 9, 9)
_NOW = datetime(2026, 9, 9, 12, tzinfo=UTC)
_SUBJECT = "bil-01-owner"
_PROJECT = "bil-01-local-test"
_TABLES = (
    "menu_costs",
    "sales",
    "menu_variable_costs",
    "store_fixed_costs",
    "margin_snapshots",
    "margin_exceptions",
    "manager_cases",
)
_BODIES = {
    "menu-costs": {
        "menu_id": "coffee",
        "name": "Coffee",
        "unit_cost_krw": 6000,
        "sell_price_krw": 5000,
        "effective_from": _DAY.isoformat(),
    },
    "menu-variable-costs": {
        "menu_id": "coffee",
        "packaging_krw": 100,
        "supplies_krw": 0,
        "other_krw": 0,
        "effective_from": _DAY.isoformat(),
    },
    "store-fixed-costs": {
        "monthly_fixed_cost_krw": 100000,
        "operating_days_per_month": 25,
        "effective_from": _DAY.isoformat(),
    },
    "sales-entries": {
        "menu_id": "coffee",
        "units_sold": 10,
        "business_date": _DAY.isoformat(),
        "idempotency_key": "paid:sales",
    },
    "margin-observations": {
        "business_date": _DAY.isoformat(),
        "idempotency_key": "paid:observation",
    },
}


@pytest.fixture
def paid_client(pg_admin, app_conn_factory, admin_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'Paid tenant'),(%s,'Foreign tenant')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
        "VALUES (%s,%s,'Paid store','STORE_ACTIVE'),(%s,%s,'Foreign store','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, derive_actor_id(_SUBJECT)),
    )
    # Eligibility has no pricing interpretation: even an opaque plan with no next date works.
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE','opaque-contract-reference',1)",
        (str(uuid4()), DB_TENANT_A),
    )
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    issued = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": _SUBJECT,
            "aud": _PROJECT,
            "iss": identity_platform_issuer(_PROJECT),
            "iat": issued,
            "exp": issued + timedelta(hours=1),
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
    onboarding = PostgresOnboardingService(
        app_conn_factory,
        billing_conn_factory=admin_conn_factory,
        payment_gateway=MockPaymentGatewayAdapter(),
        map_search=MockMapSearchAdapter(),
        grace_policy=grace_policy_from_env(),
        phone_pepper="local-bil01-pepper-at-least-16-chars",
    )
    app = FastAPI()
    app.include_router(
        create_finance_router(
            identity_resolver=verifier.verify,
            service=PostgresFinanceService(app_conn_factory, clock=lambda: _NOW),
        )
    )
    app.include_router(
        create_onboarding_router(identity_resolver=verifier.verify, service=onboarding)
    )
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def _read(client, route="margins", store_id=DB_STORE_A):
    return client.get(
        f"/v1/finance/{route}", params={"store_id": store_id, "date": _DAY.isoformat()}
    )


def _write(client, route, *, fresh=False):
    body = {"store_id": DB_STORE_A, **_BODIES[route]}
    if fresh and "idempotency_key" in body:
        body["idempotency_key"] += ":after-cancel"
    return client.post(f"/v1/finance/{route}", json=body)


def _stored_rows(admin):
    return {
        table: admin.execute(
            f"SELECT row_to_json(t) AS data FROM {table} t WHERE tenant_id=%s "
            "ORDER BY row_to_json(t)::text",
            (DB_TENANT_A,),
        ).fetchall()
        for table in _TABLES
    }


def test_same_jwt_cancellation_blocks_direct_reads_writes_and_replay_without_erasing_data(
    paid_client,
    pg_admin,
):
    client = paid_client
    for route in _BODIES:
        response = _write(client, route)
        assert response.status_code in {200, 201}, response.text
    assert _read(client).status_code == 200
    assert _read(client, "margin-trend").status_code == 200
    assert _write(client, "margin-observations").json()["deduplicated"] is True
    before = _stored_rows(pg_admin)
    assert all(before[table] for table in _TABLES)

    cancelled = client.post("/v1/billing/subscriptions/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "CANCELLED"
    for route in ("margins", "margin-trend"):
        assert _read(client, route).status_code == 403
    for route in _BODIES:
        assert _write(client, route).status_code == 403
        assert _write(client, route, fresh=True).status_code == 403
    assert _stored_rows(pg_admin) == before

    # Recovery/account endpoints remain available with this same token after cancellation.
    current = client.get("/v1/billing/subscriptions/current")
    assert current.status_code == 200 and current.json()["state"] == "CANCELLED"
    method = client.post("/v1/billing/payment-methods", json={"paymentMethodToken": "tok_ok"})
    assert method.status_code == 200, method.text
    assert client.get("/v1/billing/subscriptions/current").json()["state"] == "CANCELLED"
    assert _read(client).status_code == 403
    assert _stored_rows(pg_admin) == before


@pytest.mark.parametrize(
    "state", [None, BillingState.PENDING, BillingState.DECLINED, BillingState.PAST_DUE]
)
def test_same_jwt_rechecks_missing_or_nonactive_subscription(paid_client, pg_admin, state):
    assert _read(paid_client).status_code == 200
    if state is None:
        pg_admin.execute("DELETE FROM billing_subscriptions WHERE tenant_id=%s", (DB_TENANT_A,))
    else:
        pg_admin.execute(
            "UPDATE billing_subscriptions SET state=%s WHERE tenant_id=%s", (state, DB_TENANT_A)
        )
    before = _stored_rows(pg_admin)
    for route in ("margins", "margin-trend"):
        assert _read(paid_client, route).status_code == 403
    for route in _BODIES:
        assert _write(paid_client, route).status_code == 403
    assert _stored_rows(pg_admin) == before
    assert paid_client.get("/v1/billing/subscriptions/current").status_code == 200


def test_paid_subscription_does_not_open_draft_or_foreign_stores(paid_client, pg_admin):
    assert _read(paid_client).status_code == 200
    assert _read(paid_client, store_id=DB_STORE_B).status_code == 403
    pg_admin.execute("UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE id=%s", (DB_STORE_A,))
    before = _stored_rows(pg_admin)
    assert _read(paid_client).status_code == 403
    for route in _BODIES:
        assert _write(paid_client, route).status_code == 403
    assert _stored_rows(pg_admin) == before
