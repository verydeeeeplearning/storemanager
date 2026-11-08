"""P71-F056: 결제수단을 교체하면 이전 빌링키를 공급자에서 폐기한다.

교체해도 이전 키가 공급자에 살아 있으면 점주가 카드를 바꾼 뒤에도 이전 카드로 청구할 수 있는 키가
남는다. 폐기 결과를 모르면(실패·장애) 교체는 그대로 성공시키고, 폐기가 확인되지 않았다는 사실을
연산 기록에 남긴다. 새 키는 어떤 경우에도 폐기하지 않는다.
"""

from __future__ import annotations

import pytest
from src.domain.interfaces.ports.onboarding import PaymentOutcome, PaymentRegistration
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

from test.conftest import DB_TENANT_A
from test.integration.test_billing_method_replacement_admission_pg import _OWNER

pytestmark = pytest.mark.integration


class _KeyedGateway(MockPaymentGatewayAdapter):
    """토큰마다 다른 빌링키를 주고 폐기 호출을 기록한다. 모의 기본값은 키가 테넌트당 하나다."""

    def __init__(self, *, revoke_result: bool | Exception = True) -> None:
        super().__init__(env={"APP_ENV": "dev"})
        self.revoked: list[str] = []
        self._revoke_result = revoke_result

    def _registration(self, token: str):
        base = super().register_method(tenant_id=DB_TENANT_A, payment_method_token=token)
        if base.outcome is not PaymentOutcome.SUCCEEDED:
            return base
        return PaymentRegistration(
            outcome=PaymentOutcome.SUCCEEDED, customer_ref=f"key-{token.split(':')[0]}"
        )

    def register_method(self, *, tenant_id: str, payment_method_token: str):
        return self._registration(payment_method_token)

    def register(self, *, tenant_id: str, payment_method_token: str, plan_ref: str):
        return self._registration(payment_method_token)

    def cancel(self, *, tenant_id: str, customer_ref: str) -> bool:
        self.revoked.append(customer_ref)
        if isinstance(self._revoke_result, Exception):
            raise self._revoke_result
        return self._revoke_result


def _product(app_conn_factory, admin_conn_factory, gateway) -> PostgresOnboardingService:
    return PostgresOnboardingService(
        app_conn_factory,
        billing_conn_factory=admin_conn_factory,
        payment_gateway=gateway,
        map_search=MockMapSearchAdapter(env={"APP_ENV": "dev"}),
        grace_policy=GracePolicy(),
        phone_pepper="revoke-pepper-long-enough-for-test",
    )


def _stored_key(pg_admin) -> str | None:
    return pg_admin.execute("SELECT pg_customer_ref FROM billing_subscriptions").fetchone()[
        "pg_customer_ref"
    ]


def _method(product, token: str):
    return product.register_payment_method(_OWNER, PaymentMethodBody(paymentMethodToken=token))


def _subscribe(product, token: str):
    return product.create_subscription(
        _OWNER, SubscriptionCreateBody(paymentMethodToken=token, planRef="franchise-standard")
    )


def test_replacing_the_card_revokes_the_previous_key_once(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    gateway = _KeyedGateway()
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")
    assert gateway.revoked == [], "처음 등록에는 폐기할 이전 키가 없다"

    _method(product, "second")

    assert _stored_key(pg_admin) == "key-second"
    assert gateway.revoked == ["key-first"]


def test_registering_the_same_card_again_never_revokes_the_live_key(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    gateway = _KeyedGateway()
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first:a")
    # 토큰이 달라도 공급자가 같은 키를 주면 새 키가 이전 키와 같다. 폐기하면 카드가 없어진다.
    _method(product, "first:b")

    assert _stored_key(pg_admin) == "key-first"
    assert "key-first" not in gateway.revoked


@pytest.mark.parametrize("token", ["tok_decline_card", "tok_unavailable_card"])
def test_a_failed_replacement_keeps_and_does_not_revoke_the_previous_key(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory, token
):
    gateway = _KeyedGateway()
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")

    _method(product, token)

    assert _stored_key(pg_admin) == "key-first"
    assert gateway.revoked == []


@pytest.mark.parametrize("failure", [False, RuntimeError("provider down")], ids=["false", "raises"])
def test_an_unconfirmed_revoke_keeps_the_replacement_and_records_the_unconfirmed_key(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory, failure
):
    gateway = _KeyedGateway(revoke_result=failure)
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")

    result = _method(product, "second")

    assert _stored_key(pg_admin) == "key-second", "폐기 실패가 교체를 되돌리면 안 된다"
    assert result.has_payment_method is True
    reasons = [
        row["provider_reason"]
        for row in pg_admin.execute(
            "SELECT provider_reason FROM billing_subscription_operations ORDER BY completed_at"
        ).fetchall()
    ]
    assert reasons[-1] == "previous_key_revoke_unconfirmed", reasons


def test_joining_with_a_new_card_revokes_the_card_it_replaces(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    gateway = _KeyedGateway()
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")

    _subscribe(product, "second")

    assert _stored_key(pg_admin) == "key-second"
    assert gateway.revoked == ["key-first"]
