"""P71-F057 B1: 승인 뒤 결제수단을 교체해도 승인된 청구 주기가 막히지 않는다.

구독 revision은 결제수단 등록·구독 등록·해지마다 올라간다(`_begin_billing_operation`).
최종 발송 확인(`PostgresRecurringBillingService._validate_subscription`)은 구독 revision이
승인된 청구 revision과 같을 것을 요구했다. 따라서 주기가 승인된 뒤 점주가 카드만 바꿔도 그
주기는 `billing_revision_changed`로 NOT_SENT가 되었고, 주기당 승인은 불변이라 같은 주기를
새 revision으로 다시 승인할 수도 없어(`period_collection_authorization_is_immutable`)
그 주기는 영영 수금되지 않았다.

이 파일이 고정하는 것
- 결제수단 교체(성공·거절)만 있었던 경우는 승인된 주기가 그대로 수금된다(교체된 키로 한 번).
- 계약을 바꾼 연산(해지 뒤 재가입), 진행 중인 결제수단 교체, 원장에 기록이 없는 revision
  증가는 이전과 같이 NOT_SENT로 막힌다. 막는 쪽이 안전한 방향이므로 완화는 원장이 '이미
  끝난 결제수단 교체'만 있었음을 증명할 때로 한정한다.
"""

from __future__ import annotations

from uuid import uuid4

import httpx
import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.grace_period import GracePolicy
from src.infrastructure.api.onboarding import (
    PaymentMethodBody,
    PostgresOnboardingService,
    SubscriptionCreateBody,
)
from src.infrastructure.drivers.onboarding_mock import (
    MockMapSearchAdapter,
    MockPaymentGatewayAdapter,
)

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_billing_worker_pg import _authorize, _payment, _worker

pytestmark = pytest.mark.integration

_OWNER = ProductIdentity(DB_TENANT_A, "method-replacement-owner", "owner", DB_STORE_A)
_OLD_KEY = f"customer-{DB_TENANT_A}"
_NEW_KEY = f"mock-cus-{DB_TENANT_A}"


def _product(app_conn_factory, admin_conn_factory) -> PostgresOnboardingService:
    env = {"APP_ENV": "dev"}
    return PostgresOnboardingService(
        app_conn_factory,
        billing_conn_factory=admin_conn_factory,
        payment_gateway=MockPaymentGatewayAdapter(env=env),
        map_search=MockMapSearchAdapter(env=env),
        grace_policy=GracePolicy(),
        phone_pepper="method-replacement-pepper-long-enough",
    )


def _run(admin_conn_factory, authorization):
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=_payment(authorization))

    result = _worker(admin_conn_factory, handler).run_once()
    return result, requests


def _charge(pg_admin):
    return pg_admin.execute("SELECT * FROM billing_charges").fetchone()


def _subscription(pg_admin):
    return pg_admin.execute(
        "SELECT revision,pg_customer_ref,state FROM billing_subscriptions"
    ).fetchone()


@pytest.mark.parametrize(
    ("token", "expected_key"),
    [("tok_new_card", _NEW_KEY), ("tok_decline_new_card", _OLD_KEY)],
    ids=["replacement_succeeded", "replacement_declined"],
)
def test_card_replacement_after_authorization_still_collects_the_frozen_period_once(
    seed_tenants, pg_admin, admin_conn_factory, app_conn_factory, token, expected_key
):
    authorization = _authorize(pg_admin, admin_conn_factory)
    assert _subscription(pg_admin)["revision"] == 4
    _product(app_conn_factory, admin_conn_factory).register_payment_method(
        _OWNER, PaymentMethodBody(paymentMethodToken=token)
    )
    replaced = _subscription(pg_admin)
    assert replaced["revision"] == 5, "결제수단 연산은 구독 revision을 올린다(전제)"
    assert replaced["pg_customer_ref"] == expected_key
    assert replaced["state"] == "PAYMENT_ACTIVE"

    result, requests = _run(admin_conn_factory, authorization)

    row = _charge(pg_admin)
    assert (row["status"], row["provider_reason"]) == ("SUCCEEDED", None), row
    assert row["billing_revision"] == 4, "청구 revision은 승인 시점 값으로 고정된다"
    assert result.errors == 0 and result.dispatched == 1
    assert len(requests) == 1
    assert requests[0].url.path.endswith(expected_key)
    # 다시 돌려도 같은 주기를 두 번 수금하지 않는다.
    _, again = _run(admin_conn_factory, authorization)
    assert again == []
    assert pg_admin.execute("SELECT count(*) AS n FROM billing_charges").fetchone()["n"] == 1


def test_cancel_then_rejoin_after_authorization_still_blocks_the_frozen_period(
    seed_tenants, pg_admin, admin_conn_factory, app_conn_factory
):
    """대조: 계약을 바꾼 연산은 결제수단 교체와 달리 승인된 주기를 막는다."""
    authorization = _authorize(pg_admin, admin_conn_factory)
    product = _product(app_conn_factory, admin_conn_factory)
    product.cancel_subscription(_OWNER)
    product.create_subscription(
        _OWNER,
        SubscriptionCreateBody(paymentMethodToken="tok_rejoin", planRef="franchise-standard"),
    )
    current = _subscription(pg_admin)
    assert current["state"] == "PAYMENT_ACTIVE" and current["revision"] > 4

    result, requests = _run(admin_conn_factory, authorization)

    row = _charge(pg_admin)
    assert (row["status"], row["provider_reason"]) == ("NOT_SENT", "billing_revision_changed")
    assert requests == [] and result.errors == 0


def test_card_replacement_still_in_flight_blocks_the_frozen_period(
    seed_tenants, pg_admin, admin_conn_factory
):
    """진행 중인 결제수단 교체는 어떤 키가 유효한지 아직 모르므로 발송하지 않는다."""
    authorization = _authorize(pg_admin, admin_conn_factory)
    subscription_id = pg_admin.execute("SELECT id FROM billing_subscriptions").fetchone()["id"]
    pg_admin.execute(
        "INSERT INTO billing_subscription_operations"
        "(operation_id,tenant_id,subscription_id,revision,operation_kind,status) "
        "VALUES (%s,%s,%s,5,'METHOD_REGISTER','PENDING')",
        (str(uuid4()), DB_TENANT_A, subscription_id),
    )
    pg_admin.execute(
        "UPDATE billing_subscriptions SET revision=5, operation_kind='METHOD_REGISTER', "
        "operation_state='PENDING' WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )

    result, requests = _run(admin_conn_factory, authorization)

    row = _charge(pg_admin)
    assert (row["status"], row["provider_reason"]) == ("NOT_SENT", "billing_revision_changed")
    assert requests == [] and result.errors == 0


def test_revision_increase_without_a_ledger_record_blocks_the_frozen_period(
    seed_tenants, pg_admin, admin_conn_factory
):
    """원장이 증명하지 못하는 revision 증가는 계약 변경일 수 있으므로 막는다."""
    authorization = _authorize(pg_admin, admin_conn_factory)
    pg_admin.execute(
        "UPDATE billing_subscriptions SET revision=5 WHERE tenant_id=%s", (DB_TENANT_A,)
    )

    result, requests = _run(admin_conn_factory, authorization)

    row = _charge(pg_admin)
    assert (row["status"], row["provider_reason"]) == ("NOT_SENT", "billing_revision_changed")
    assert requests == [] and result.errors == 0


def test_card_replacement_during_the_provider_call_does_not_flag_the_collected_money(
    seed_tenants, pg_admin, admin_conn_factory, app_conn_factory
):
    """발송 뒤 카드만 바뀐 경우는 해지와 달리 환불 검토 대상이 아니다."""
    authorization = _authorize(pg_admin, admin_conn_factory)
    product = _product(app_conn_factory, admin_conn_factory)
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        product.register_payment_method(_OWNER, PaymentMethodBody(paymentMethodToken="tok_during"))
        return httpx.Response(200, json=_payment(authorization))

    result = _worker(admin_conn_factory, handler).run_once()

    row = _charge(pg_admin)
    assert (row["status"], row["provider_reason"]) == ("SUCCEEDED", None), row
    assert len(requests) == 1 and requests[0].url.path.endswith(_OLD_KEY)
    assert result.errors == 0
    assert _subscription(pg_admin)["revision"] == 5
