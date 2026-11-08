"""An old rollout schema must stop registration before issuing another provider key."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from src.infrastructure.api.onboarding import create_onboarding_router

from test.integration.test_billing_method_replacement_admission_pg import _OWNER
from test.integration.test_billing_replaced_key_revoke_pg import (
    _KeyedGateway,
    _product,
    _subscribe,
)

pytestmark = pytest.mark.integration


class CountedGateway(_KeyedGateway):
    def __init__(self):
        super().__init__()
        self.issued = 0

    def register_method(self, **kwargs):
        self.issued += 1
        return super().register_method(**kwargs)

    def register(self, **kwargs):
        self.issued += 1
        return super().register(**kwargs)


@pytest.fixture
def older_schema(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory):
    gateway = CountedGateway()
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _subscribe(product, "current")
    name = "billing_old_" + uuid4().hex
    schema = sql.Identifier(name)
    table = sql.Identifier(name, "billing_subscription_operations")
    pg_admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
    pg_admin.execute(
        sql.SQL(
            "CREATE TABLE {} (LIKE public.billing_subscription_operations INCLUDING DEFAULTS)"
        ).format(table)
    )
    pg_admin.execute(
        sql.SQL(
            "ALTER TABLE {} DROP COLUMN replaced_provider_ref,"
            "DROP COLUMN replaced_key_revoke_status,"
            "DROP COLUMN replaced_key_revoke_attempts,DROP COLUMN replaced_key_retry_at"
        ).format(table)
    )

    def legacy_connection():
        connection = admin_conn_factory()
        connection.execute(sql.SQL("SET search_path TO {}, public").format(schema))
        connection.commit()
        return connection

    try:
        yield _product(app_conn_factory, legacy_connection, gateway), gateway
    finally:
        pg_admin.execute(sql.SQL("DROP TABLE {}").format(table))
        pg_admin.execute(sql.SQL("DROP SCHEMA {}").format(schema))


def test_registration_returns_unavailable_without_issuing_or_recording_a_new_key(
    older_schema, pg_admin
):
    product, gateway = older_schema
    before = pg_admin.execute("SELECT to_jsonb(s) body FROM billing_subscriptions s").fetchone()[
        "body"
    ]
    app = FastAPI()
    app.include_router(
        create_onboarding_router(identity_resolver=lambda _: _OWNER, service=product)
    )
    response = TestClient(app, raise_server_exceptions=False).post(
        "/v1/billing/payment-methods",
        headers={"Authorization": "Bearer synthetic-owner"},
        json={"paymentMethodToken": "replacement"},
    )
    assert response.status_code == 503
    assert gateway.issued == 1
    assert (
        pg_admin.execute("SELECT to_jsonb(s) body FROM billing_subscriptions s").fetchone()["body"]
        == before
    )


def test_an_old_schema_still_allows_cancellation(older_schema):
    product, gateway = older_schema
    assert product.cancel_subscription(_OWNER).state.value == "CANCELLED"
    assert gateway.revoked == ["key-current"]
