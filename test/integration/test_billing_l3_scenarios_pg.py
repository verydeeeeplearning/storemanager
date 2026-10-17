"""L3 (PAY-01) 자사 구독 결제 로컬 시나리오: 환불 정정 표시와 다음 청구 예정일.

외부 결제사는 호출하지 않는다. HTTP 경계는 `httpx.MockTransport`가 대신하고, 나머지
(CLI 조립, 스케줄 선택, 원장, 고객 조회 API)는 실제 코드와 PostgreSQL로 실행한다.

이 파일이 고정하는 것
- 결제사가 이미 승인된 결제를 취소(CANCELED, PARTIAL_CANCELED)로 돌려준 UNKNOWN 청구는
  상태를 바꾸지 않고(성공도 거절도 아님) 환불·정산 검토 표시를 남긴다.
- 고객 화면의 다음 청구 예정일은 PM/FIN이 승인한 수금 승인(만기)에서만 나온다.
  승인이 없거나 이미 끝난 주기이거나 해지된 구독이면 비어 있다.
"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from src.domain.services.billing_policy import BillingPeriodWindow, BillingStoreEvent
from src.infrastructure.billing.collection_worker import (
    CollectionAuthorization,
    PostgresCollectionAuthorizationStore,
)
from src.infrastructure.billing.policy import PostgresBillingPolicyStore

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_billing_methods_pg import _auth, _current
from test.integration.test_billing_methods_pg import client as _billing_client_fixture
from test.integration.test_billing_policy_pg import _policy
from test.integration.test_billing_worker_pg import _authorize, _payment, _row, _worker

billing_client = _billing_client_fixture

pytestmark = pytest.mark.integration


def _lose_post_then_answer(authorization, **payment_changes):
    """POST는 응답을 잃고, 조회(GET)는 주어진 결제 상태를 돌려주는 결제사."""
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "POST":
            raise httpx.ReadTimeout("response lost", request=request)
        return httpx.Response(200, json=_payment(authorization, **payment_changes))

    return handler, requests


def _make_reconcilable(pg_admin):
    pg_admin.execute("UPDATE billing_charges SET retry_not_before=now()-interval '1 second'")


@pytest.mark.parametrize("provider_status", ["CANCELED", "PARTIAL_CANCELED"])
def test_provider_cancellation_found_by_query_flags_refund_review_but_stays_unresolved(
    seed_tenants, pg_admin, admin_conn_factory, provider_status
):
    authorization = _authorize(pg_admin, admin_conn_factory)
    handler, requests = _lose_post_then_answer(authorization, status=provider_status)

    assert _worker(admin_conn_factory, handler).run_once().unresolved == 1
    assert _row(pg_admin)["adjustment_required"] is False  # 응답 유실만으로는 표시하지 않는다.

    _make_reconcilable(pg_admin)
    result = _worker(admin_conn_factory, handler).run_once()

    row = _row(pg_admin)
    assert result.reconciled == 1 and result.unresolved == 1
    assert row["status"] == "UNKNOWN"  # 수금 성공으로도 거절로도 닫지 않는다.
    assert row["provider_reason"] == "provider_payment_requires_reconciliation"
    assert row["adjustment_required"] is True
    assert row["adjustment_reason"] == "provider_payment_canceled"
    detected_at = row["adjustment_detected_at"]
    assert detected_at is not None
    assert [request.method for request in requests] == ["POST", "GET"]

    # 같은 사실을 다시 확인해도 최초 발견 시각이 유지되고 재POST도 없다.
    _make_reconcilable(pg_admin)
    _worker(admin_conn_factory, handler).run_once()
    assert _row(pg_admin)["adjustment_detected_at"] == detected_at
    assert [request.method for request in requests] == ["POST", "GET", "GET"]


@pytest.mark.parametrize(
    "change",
    [{"orderId": "other-order"}, {"totalAmount": 999}, {"currency": "USD"}, {"type": "NORMAL"}],
)
def test_identity_mismatch_stays_unresolved_without_a_refund_flag(
    seed_tenants, pg_admin, admin_conn_factory, change
):
    authorization = _authorize(pg_admin, admin_conn_factory)
    handler, _ = _lose_post_then_answer(authorization, **change)
    _worker(admin_conn_factory, handler).run_once()
    _make_reconcilable(pg_admin)
    _worker(admin_conn_factory, handler).run_once()

    row = _row(pg_admin)
    assert row["status"] == "UNKNOWN"
    assert row["adjustment_required"] is False  # 다른 거래를 환불로 읽지 않는다.


def _active_customer_with_authorization(
    client, pg_admin, admin_conn_factory, *, due_at: datetime
) -> CollectionAuthorization:
    """HTTP로 가입(ACTIVE)한 점주에게 정책, 매장 개설 사실, 스냅샷, 수금 승인을 단다."""
    response = client.post(
        "/v1/billing/subscriptions",
        headers=_auth(),
        json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
    )
    assert response.status_code == 200 and response.json()["state"] == "PAYMENT_ACTIVE"
    pg_admin.execute(
        "UPDATE billing_subscriptions SET plan_ref='franchise-standard' WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
    revision = pg_admin.execute(
        "SELECT revision FROM billing_subscriptions WHERE tenant_id=%s", (DB_TENANT_A,)
    ).fetchone()["revision"]
    policies = PostgresBillingPolicyStore(admin_conn_factory)
    policies.put_policy(_policy())
    policies.record_store_event(
        tenant_id=DB_TENANT_A,
        event=BillingStoreEvent(
            DB_STORE_A, "opened", datetime(2026, 8, 1, tzinfo=UTC), "open-store-a"
        ),
    )
    snapshot = policies.snapshot_period(
        tenant_id=DB_TENANT_A,
        window=BillingPeriodWindow.monthly("2026-09"),
        billing_revision=revision,
    )
    return PostgresCollectionAuthorizationStore(admin_conn_factory).authorize(
        CollectionAuthorization(
            tenant_id=DB_TENANT_A,
            billing_period="2026-09",
            billing_revision=revision,
            snapshot_hash=snapshot.snapshot_hash,
            currency="KRW",
            amount_minor=110,
            tax_free_amount_minor=0,
            tax_exemption_amount_minor=0,
            approval_ref="synthetic-fin-approved-100-plus-10-vat",
            order_name="Synthetic test only",
            due_at=due_at,
        )
    )


def _next_billing_at(client, who: str = "owner") -> str | None:
    return _current(client, who)["nextBillingAt"]


def test_next_billing_date_comes_only_from_the_approved_collection_due_date(
    billing_client, pg_admin, admin_conn_factory
):
    assert _next_billing_at(billing_client) is None  # 구독도 승인도 없다.
    due_at = datetime(2027, 1, 1, tzinfo=UTC)
    _active_customer_with_authorization(billing_client, pg_admin, admin_conn_factory, due_at=due_at)

    shown = _next_billing_at(billing_client)
    assert shown is not None and datetime.fromisoformat(shown) == due_at
    # 청구 정보는 결제 관리자에게만 보인다. 직원과 다른 테넌트는 받지 않는다.
    assert _next_billing_at(billing_client, "staff") is None
    assert _next_billing_at(billing_client, "owner-b") is None


def test_next_billing_date_disappears_once_the_period_is_collected_or_the_plan_is_cancelled(
    billing_client, pg_admin, admin_conn_factory
):
    authorization = _active_customer_with_authorization(
        billing_client, pg_admin, admin_conn_factory, due_at=datetime(2027, 1, 1, tzinfo=UTC)
    )
    assert _next_billing_at(billing_client) is not None

    # 진행 중(UNKNOWN) 청구는 아직 수금되지 않았으므로 예정일이 남는다.
    pg_admin.execute(
        "INSERT INTO billing_charges(charge_id,tenant_id,subscription_id,billing_period,"
        "billing_revision,amount_ref,plan_ref,billable_stores,idempotency_key,status,started_at) "
        "SELECT gen_random_uuid(),p.tenant_id,s.id,p.billing_period,p.billing_revision,"
        "p.amount_ref,p.plan_ref,p.billable_stores,'synthetic-key','UNKNOWN',now() "
        "FROM billing_period_charge_inputs p JOIN billing_subscriptions s USING (tenant_id) "
        "WHERE p.tenant_id=%s AND p.billing_period=%s",
        (authorization.tenant_id, authorization.billing_period),
    )
    assert _next_billing_at(billing_client) is not None

    pg_admin.execute("UPDATE billing_charges SET status='SUCCEEDED', provider_ref='txn-1'")
    assert _next_billing_at(billing_client) is None  # 이 주기는 끝났다.


def test_next_billing_date_is_empty_for_a_cancelled_subscription(
    billing_client, pg_admin, admin_conn_factory
):
    _active_customer_with_authorization(
        billing_client, pg_admin, admin_conn_factory, due_at=datetime(2027, 1, 1, tzinfo=UTC)
    )
    cancelled = billing_client.post("/v1/billing/subscriptions/cancel", headers=_auth())
    assert cancelled.status_code == 200
    assert _current(billing_client)["state"] == "CANCELLED"
    assert _next_billing_at(billing_client) is None


def test_a_new_card_after_an_unknown_registration_supersedes_it(billing_client):
    """가입 응답이 유실돼 UNKNOWN인 점주는 새 카드 인증값으로 다시 등록할 수 있다."""
    unknown = billing_client.post(
        "/v1/billing/subscriptions",
        headers=_auth(),
        json={"paymentMethodToken": "tok_unavailable_now", "planRef": "plan_basic"},
    )
    assert unknown.json()["operationState"] == "UNKNOWN"
    assert unknown.json()["state"] == "PAYMENT_PENDING"

    retry = billing_client.post(
        "/v1/billing/subscriptions",
        headers=_auth(),
        json={"paymentMethodToken": "tok_ok_second", "planRef": "plan_basic"},
    )
    assert retry.status_code == 200
    assert retry.json()["state"] == "PAYMENT_ACTIVE"
    assert retry.json()["operationState"] == "SUCCEEDED"
