"""BIL-02 subscription registration/cancellation races on PostgreSQL.

The provider is a deterministic in-process test double.  The database remains
real so the revision/operation fence, durable UNKNOWN result, and tenant-scoped
service write are exercised without contacting a payment provider.
"""

from __future__ import annotations

import threading
from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.onboarding import BillingState
from src.domain.interfaces.ports import PaymentOutcome, PaymentRegistration, PaymentSetup
from src.domain.services.grace_period import GracePolicy
from src.infrastructure.api.onboarding import (
    PostgresOnboardingService,
    SubscriptionCreateBody,
)

pytestmark = pytest.mark.integration

_OWNER = "billing-race-owner"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_PLAN = "plan_basic"


class _Provider:
    """Provider double with a controllable registration response."""

    def __init__(
        self,
        *,
        result: PaymentRegistration | None = None,
        block_register: bool = False,
        register_error: Exception | None = None,
        cancel_result: bool = True,
    ) -> None:
        self.result = result or PaymentRegistration(
            outcome=PaymentOutcome.SUCCEEDED, customer_ref="late-billing-key"
        )
        self.block_register = block_register
        self.register_error = register_error
        self.cancel_result = cancel_result
        self.register_started = threading.Event()
        self.release_register = threading.Event()
        self.register_calls = 0
        self.cancelled_refs: list[str] = []
        self._lock = threading.Lock()

    def setup(self, *, tenant_id: str) -> PaymentSetup:
        return PaymentSetup(vendor="race-provider", customer_key=f"customer-{tenant_id}")

    def register(
        self, *, tenant_id: str, payment_method_token: str, plan_ref: str
    ) -> PaymentRegistration:
        with self._lock:
            self.register_calls += 1
        self.register_started.set()
        if self.block_register and not self.release_register.wait(timeout=5):
            raise TimeoutError("test provider did not release registration")
        if self.register_error is not None:
            raise self.register_error
        return self.result

    def register_method(self, *, tenant_id: str, payment_method_token: str) -> PaymentRegistration:
        return self.result

    def cancel(self, *, tenant_id: str, customer_ref: str) -> bool:
        with self._lock:
            self.cancelled_refs.append(customer_ref)
        return self.cancel_result


def _identity(tenant_id: str) -> ProductIdentity:
    return ProductIdentity(tenant_id, _OWNER, "owner", _STORE)


def _service(
    app_conn_factory: Any,
    admin_conn_factory: Any,
    provider: _Provider,
) -> PostgresOnboardingService:
    from src.infrastructure.drivers.onboarding_mock import MockMapSearchAdapter

    return PostgresOnboardingService(
        app_conn_factory,
        billing_conn_factory=admin_conn_factory,
        payment_gateway=provider,
        map_search=MockMapSearchAdapter(),
        grace_policy=GracePolicy(),
        phone_pepper="integration-pepper-long-enough",
    )


def _subscription(pg_admin: Any, tenant_id: str) -> dict[str, Any]:
    row = pg_admin.execute(
        "SELECT state, billable_stores, pg_customer_ref, revision, operation_id::text, "
        "operation_kind, operation_state FROM billing_subscriptions WHERE tenant_id=%s",
        (tenant_id,),
    ).fetchone()
    return dict(row)


def _operations(pg_admin: Any, tenant_id: str) -> list[dict[str, Any]]:
    rows = pg_admin.execute(
        "SELECT operation_kind, status, provider_ref, revision "
        "FROM billing_subscription_operations WHERE tenant_id=%s ORDER BY revision",
        (tenant_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _register(service: PostgresOnboardingService, tenant_id: str):
    return service.create_subscription(
        _identity(tenant_id),
        SubscriptionCreateBody(
            paymentMethodToken="auth-token",
            planRef=_PLAN,
        ),
    )


def test_cancel_wins_when_registration_returns_late(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    provider = _Provider(block_register=True)
    service = _service(app_conn_factory, admin_conn_factory, provider)
    outcome: list[Any] = []
    errors: list[BaseException] = []

    def register() -> None:
        try:
            outcome.append(_register(service, tenant_id))
        except BaseException as exc:  # pragma: no cover - assertion reports it
            errors.append(exc)

    thread = threading.Thread(target=register)
    thread.start()
    assert provider.register_started.wait(timeout=5), "registration did not reach provider"

    cancelled = service.cancel_subscription(_identity(tenant_id))
    provider.release_register.set()
    thread.join(timeout=5)

    assert not errors
    assert not thread.is_alive()
    assert cancelled.state is BillingState.CANCELLED
    assert outcome and outcome[0].state is BillingState.CANCELLED
    row = _subscription(pg_admin, tenant_id)
    assert row["state"] == BillingState.CANCELLED
    assert row["operation_state"] == "SUCCEEDED"
    assert provider.cancelled_refs == ["late-billing-key"]
    assert _operations(pg_admin, tenant_id) == [
        {
            "operation_kind": "SUBSCRIPTION_REGISTER",
            "status": "UNKNOWN",
            "provider_ref": "late-billing-key",
            "revision": 1,
        },
        {
            "operation_kind": "SUBSCRIPTION_CANCEL",
            "status": "SUCCEEDED",
            "provider_ref": None,
            "revision": 2,
        },
    ]


def test_response_before_cancel_still_revokes_the_current_key(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    provider = _Provider()
    service = _service(app_conn_factory, admin_conn_factory, provider)

    registered = _register(service, tenant_id)
    cancelled = service.cancel_subscription(_identity(tenant_id))

    assert registered.state is BillingState.ACTIVE
    assert cancelled.state is BillingState.CANCELLED
    assert provider.cancelled_refs == ["late-billing-key"]
    assert _subscription(pg_admin, tenant_id)["state"] == BillingState.CANCELLED


def test_cancel_provider_unknown_keeps_cancelled_entitlement_for_reconciliation(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    pg_admin.execute(
        "INSERT INTO billing_subscriptions"
        "(id,tenant_id,state,billable_stores,pg_customer_ref) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE',2,'active-billing-key')",
        (str(uuid4()), tenant_id),
    )
    provider = _Provider(cancel_result=False)
    service = _service(app_conn_factory, admin_conn_factory, provider)

    result = service.cancel_subscription(_identity(tenant_id))

    assert result.state is BillingState.CANCELLED
    assert provider.cancelled_refs == ["active-billing-key"]
    row = _subscription(pg_admin, tenant_id)
    assert row["state"] == BillingState.CANCELLED
    assert row["operation_state"] == "UNKNOWN"
    assert _operations(pg_admin, tenant_id)[0]["status"] == "UNKNOWN"


def test_provider_timeout_is_unknown_and_does_not_become_declined(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    provider = _Provider(register_error=TimeoutError("provider timeout"))
    service = _service(app_conn_factory, admin_conn_factory, provider)

    result = _register(service, tenant_id)

    assert result.state is BillingState.PENDING
    row = _subscription(pg_admin, tenant_id)
    assert row["state"] == BillingState.PENDING
    assert row["operation_state"] == "UNKNOWN"
    assert _operations(pg_admin, tenant_id)[0]["status"] == "UNKNOWN"


def test_replaying_the_same_registration_does_not_call_provider_twice(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    provider = _Provider()
    service = _service(app_conn_factory, admin_conn_factory, provider)

    first = _register(service, tenant_id)
    replay = _register(service, tenant_id)

    assert first.state is replay.state is BillingState.ACTIVE
    assert provider.register_calls == 1
    assert len(_operations(pg_admin, tenant_id)) == 1


def test_explicit_rejoin_after_cancellation_can_activate_a_new_revision(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    pg_admin.execute(
        "INSERT INTO billing_subscriptions"
        "(id,tenant_id,state,billable_stores,pg_customer_ref) "
        "VALUES (%s,%s,'CANCELLED',2,'old-billing-key')",
        (str(uuid4()), tenant_id),
    )
    provider = _Provider(
        result=PaymentRegistration(outcome=PaymentOutcome.SUCCEEDED, customer_ref="new-billing-key")
    )
    service = _service(app_conn_factory, admin_conn_factory, provider)

    result = _register(service, tenant_id)

    assert result.state is BillingState.ACTIVE
    row = _subscription(pg_admin, tenant_id)
    assert row["state"] == BillingState.ACTIVE
    assert row["revision"] == 1
    assert row["pg_customer_ref"] == "new-billing-key"
