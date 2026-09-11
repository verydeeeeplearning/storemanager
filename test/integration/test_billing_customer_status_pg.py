"""Customer billing evidence stays distinct from entitlement and provider secrets."""

from __future__ import annotations

import pytest

from test.integration.test_billing_methods_pg import _auth
from test.integration.test_billing_methods_pg import client as _billing_client_fixture

billing_client = _billing_client_fixture

pytestmark = pytest.mark.integration


def test_unknown_registration_is_visible_without_claiming_a_card_decline(billing_client):
    response = billing_client.post(
        "/v1/billing/subscriptions",
        headers=_auth(),
        json={"paymentMethodToken": "tok_unavailable_now", "planRef": "plan_basic"},
    )
    assert response.status_code == 200
    assert response.json()["operationState"] == "UNKNOWN"
    assert response.json()["declineReason"] is None
    current = billing_client.get("/v1/billing/subscriptions/current", headers=_auth()).json()
    assert current["operationState"] == "UNKNOWN"
    assert current["operationKind"] == "SUBSCRIPTION_REGISTER"
    assert current["recentCharges"] == []
    assert current["pendingChargeCount"] == 0


def test_cancelled_customer_keeps_frozen_charge_history_and_review_count(billing_client, pg_admin):
    from test.conftest import DB_TENANT_A

    billing_client.post(
        "/v1/billing/subscriptions",
        headers=_auth(),
        json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
    )
    pg_admin.execute(
        "INSERT INTO billing_charges(charge_id,tenant_id,subscription_id,billing_period,"
        "billing_revision,amount_ref,plan_ref,billable_stores,idempotency_key,status,"
        "provider_ref,provider_reason) SELECT gen_random_uuid(),tenant_id,id,'2026-08',"
        "revision,'synthetic-amount','plan_basic',3,'synthetic-idempotency','SUCCEEDED',"
        "'private-provider-reference','late_success_subscription_changed' "
        "FROM billing_subscriptions WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
    pg_admin.execute(
        "UPDATE billing_subscriptions SET billable_stores=5 WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
    assert (
        billing_client.post("/v1/billing/subscriptions/cancel", headers=_auth()).status_code == 200
    )
    response = billing_client.get("/v1/billing/subscriptions/current", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "CANCELLED"
    assert body["billableStores"] == 5
    assert body["adjustmentRequiredCount"] == 1
    charge = body["recentCharges"][0]
    assert charge["billableStores"] == 3
    assert charge["billingPeriod"] == "2026-08"
    assert charge["status"] == "SUCCEEDED"
    assert charge["adjustmentRequired"] is True
    assert charge["amountMinor"] is None  # No approved amount is invented.
    assert "private-provider-reference" not in response.text
    assert "synthetic-idempotency" not in response.text
    foreign = billing_client.get("/v1/billing/subscriptions/current", headers=_auth("owner-b"))
    assert foreign.status_code == 200
    assert foreign.json()["recentCharges"] == []
    staff = billing_client.get("/v1/billing/subscriptions/current", headers=_auth("staff"))
    assert staff.status_code == 200
    assert staff.json()["recentCharges"] == []
