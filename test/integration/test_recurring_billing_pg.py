"""BIL-03 durable recurring charge intent/result and reconciliation proofs."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.interfaces.ports import ChargeOutcome, PaymentChargeResult
from src.infrastructure.billing.recurring import (
    ChargeIntentConflict,
    ChargeLedgerStatus,
    ChargeNotAdmissible,
    PostgresRecurringBillingService,
    RecurringChargeRequest,
)

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration


class _Gateway:
    def __init__(
        self,
        *,
        charge_result: PaymentChargeResult | None = None,
        query_result: PaymentChargeResult | None = None,
    ) -> None:
        self.charge_result = charge_result or PaymentChargeResult(
            outcome=ChargeOutcome.SUCCEEDED, provider_ref="provider-charge-1"
        )
        self.query_result = query_result or PaymentChargeResult(
            outcome=ChargeOutcome.UNKNOWN, decline_reason="not_found_yet"
        )
        self.charge_calls: list[dict[str, str]] = []
        self.query_calls: list[dict[str, str | None]] = []
        self._lock = threading.Lock()

    def charge(self, **kwargs: str) -> PaymentChargeResult:
        with self._lock:
            self.charge_calls.append(kwargs)
        return self.charge_result

    def query_charge(self, **kwargs: str | None) -> PaymentChargeResult:
        with self._lock:
            self.query_calls.append(kwargs)
        return self.query_result


def _insert_subscription(pg_admin: Any, *, tenant_id: str, state: str = "PAYMENT_ACTIVE") -> None:
    pg_admin.execute(
        "INSERT INTO billing_subscriptions "
        "(id,tenant_id,state,billable_stores,pg_customer_ref,plan_ref,revision) "
        "VALUES (%s,%s,%s,3,%s,%s,4)",
        (str(uuid4()), tenant_id, state, f"customer-{tenant_id}", "opaque-plan-ref"),
    )


def _request(
    tenant_id: str = DB_TENANT_A,
    *,
    period: str = "2026-09",
    revision: int = 4,
    stores: int = 3,
    amount_ref: str = "opaque-price-ref",
    plan_ref: str = "opaque-plan-ref",
) -> RecurringChargeRequest:
    return RecurringChargeRequest(
        tenant_id=tenant_id,
        billing_period=period,
        billing_revision=revision,
        amount_ref=amount_ref,
        plan_ref=plan_ref,
        billable_stores=stores,
    )


def _service(
    admin_conn_factory: Callable[[], Any], gateway: _Gateway, **kwargs: Any
) -> PostgresRecurringBillingService:
    return PostgresRecurringBillingService(admin_conn_factory, gateway, **kwargs)


def _row(pg_admin: Any, request: RecurringChargeRequest) -> Any:
    return pg_admin.execute(
        "SELECT status, provider_ref, provider_reason, lease_owner, started_at, "
        "billing_period, billing_revision, amount_ref, plan_ref, billable_stores "
        "FROM billing_charges WHERE tenant_id=%s AND billing_period=%s "
        "AND billing_revision=%s",
        (request.tenant_id, request.billing_period, request.billing_revision),
    ).fetchone()


def test_same_tenant_period_and_revision_are_idempotent(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    gateway = _Gateway()
    service = _service(admin_conn_factory, gateway)
    request = _request()

    first = service.charge(request, worker_id="worker-a")
    replay = service.charge(request, worker_id="worker-b")

    assert first.status is replay.status is ChargeLedgerStatus.SUCCEEDED
    assert first.charge_id == replay.charge_id
    assert first.idempotency_key == replay.idempotency_key
    assert len(gateway.charge_calls) == 1
    assert _row(pg_admin, request)["status"] == "SUCCEEDED"


def test_two_workers_share_one_lease_and_only_one_calls_provider(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    entered = threading.Event()
    release = threading.Event()

    class BlockingGateway(_Gateway):
        def charge(self, **kwargs: str) -> PaymentChargeResult:
            result = super().charge(**kwargs)
            entered.set()
            assert release.wait(timeout=5)
            return result

    gateway = BlockingGateway()
    service = _service(admin_conn_factory, gateway)
    request = _request()
    result: list[Any] = []
    error: list[BaseException] = []

    def run() -> None:
        try:
            result.append(service.charge(request, worker_id="worker-a"))
        except BaseException as exc:  # pragma: no cover - assertion below reports it
            error.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    assert entered.wait(timeout=5)
    second = service.charge(request, worker_id="worker-b")
    release.set()
    thread.join(timeout=5)

    assert not error
    assert not thread.is_alive()
    assert len(result) == 1
    assert second.status is ChargeLedgerStatus.PENDING
    assert second.in_flight is True
    assert result[0].status is ChargeLedgerStatus.SUCCEEDED
    assert len(gateway.charge_calls) == 1


def test_unknown_result_is_queried_before_any_recharge(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    gateway = _Gateway(
        charge_result=PaymentChargeResult(
            outcome=ChargeOutcome.UNKNOWN, decline_reason="transport_lost"
        ),
        query_result=PaymentChargeResult(
            outcome=ChargeOutcome.SUCCEEDED, provider_ref="provider-recovered"
        ),
    )
    service = _service(admin_conn_factory, gateway, reconcile_delay_seconds=1)
    request = _request()

    unknown = service.charge(request, worker_id="worker-a")
    assert unknown.status is ChargeLedgerStatus.UNKNOWN
    assert unknown.provider_reason == "transport_lost"

    recovered = service.reconcile(request, worker_id="worker-b")
    assert recovered.status is ChargeLedgerStatus.SUCCEEDED
    assert recovered.provider_ref == "provider-recovered"
    assert len(gateway.charge_calls) == 1
    assert len(gateway.query_calls) == 1


def test_cancelled_unknown_still_queries_after_billing_key_is_removed(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    gateway = _Gateway(
        charge_result=PaymentChargeResult(outcome=ChargeOutcome.UNKNOWN),
        query_result=PaymentChargeResult(
            outcome=ChargeOutcome.SUCCEEDED, provider_ref="late-accepted"
        ),
    )
    service = _service(admin_conn_factory, gateway)
    request = _request()
    assert service.charge(request).status is ChargeLedgerStatus.UNKNOWN
    pg_admin.execute(
        "UPDATE billing_subscriptions SET state='CANCELLED', revision=revision+1, "
        "pg_customer_ref=NULL WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
    result = service.reconcile(request)
    assert result.status is ChargeLedgerStatus.SUCCEEDED
    assert result.provider_reason == "late_success_subscription_changed"
    assert len(gateway.charge_calls) == len(gateway.query_calls) == 1


def test_reconcile_missing_intent_never_creates_a_charge(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    gateway = _Gateway()
    with pytest.raises(ChargeNotAdmissible, match="charge_intent_not_found"):
        _service(admin_conn_factory, gateway).reconcile(_request())
    assert pg_admin.execute("SELECT count(*) AS n FROM billing_charges").fetchone()["n"] == 0
    assert not gateway.charge_calls and not gateway.query_calls


def test_decline_is_terminal_and_is_not_queried_or_recharged(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    gateway = _Gateway(
        charge_result=PaymentChargeResult(
            outcome=ChargeOutcome.DECLINED, decline_reason="card_declined"
        )
    )
    service = _service(admin_conn_factory, gateway)
    request = _request()

    declined = service.charge(request, worker_id="worker-a")
    replay = service.reconcile(request, worker_id="worker-b")

    assert declined.status is replay.status is ChargeLedgerStatus.DECLINED
    assert declined.provider_reason == "card_declined"
    assert gateway.query_calls == []
    assert len(gateway.charge_calls) == 1


def test_recovered_pending_row_queries_after_worker_loss(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    request = _request()
    charge_id: str
    from src.infrastructure.billing.recurring import charge_id_for, idempotency_key_for

    charge_id = charge_id_for(
        tenant_id=request.tenant_id,
        billing_period=request.billing_period,
        billing_revision=request.billing_revision,
    )
    pg_admin.execute(
        "INSERT INTO billing_charges "
        "(charge_id,tenant_id,subscription_id,billing_period,billing_revision,amount_ref,"
        "plan_ref,billable_stores,idempotency_key,status,started_at,lease_owner,lease_expires_at) "
        "SELECT %s, tenant_id, id, %s, %s, %s, %s, %s, %s, 'PENDING', now() - interval '2 minutes',"
        "'dead-worker', now() - interval '1 minute' FROM billing_subscriptions WHERE tenant_id=%s",
        (
            charge_id,
            request.billing_period,
            request.billing_revision,
            request.amount_ref,
            request.plan_ref,
            request.billable_stores,
            idempotency_key_for(
                tenant_id=request.tenant_id,
                billing_period=request.billing_period,
                billing_revision=request.billing_revision,
            ),
            request.tenant_id,
        ),
    )
    gateway = _Gateway(
        query_result=PaymentChargeResult(
            outcome=ChargeOutcome.SUCCEEDED, provider_ref="provider-after-crash"
        )
    )
    service = _service(admin_conn_factory, gateway)

    recovered = service.reconcile(request, worker_id="worker-recovery")

    assert recovered.status is ChargeLedgerStatus.SUCCEEDED
    assert len(gateway.charge_calls) == 0
    assert len(gateway.query_calls) == 1
    assert _row(pg_admin, request)["started_at"] is not None


def test_frozen_inputs_cannot_be_overwritten_by_a_replay(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    gateway = _Gateway()
    service = _service(admin_conn_factory, gateway)
    service.charge(_request(), worker_id="worker-a")

    with pytest.raises(ChargeIntentConflict):
        service.charge(_request(amount_ref="a-different-price-ref"), worker_id="worker-b")

    row = _row(pg_admin, _request())
    assert row["amount_ref"] == "opaque-price-ref"
    assert row["status"] == "SUCCEEDED"


def test_non_active_subscription_is_recorded_as_not_sent(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A, state="CANCELLED")
    gateway = _Gateway()
    service = _service(admin_conn_factory, gateway)

    record = service.charge(_request(), worker_id="worker-a")

    assert record.status is ChargeLedgerStatus.NOT_SENT
    assert record.provider_ref is None
    assert gateway.charge_calls == []
    assert gateway.query_calls == []
    assert _row(pg_admin, _request())["status"] == "NOT_SENT"


def test_missing_subscription_is_not_a_cross_tenant_read(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    gateway = _Gateway()
    service = _service(admin_conn_factory, gateway)

    with pytest.raises(ChargeNotAdmissible, match="subscription_not_found"):
        service.charge(_request(DB_TENANT_B), worker_id="worker-b")

    assert gateway.charge_calls == []
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM billing_charges WHERE tenant_id=%s", (DB_TENANT_B,)
        ).fetchone()["count"]
        == 0
    )


def test_app_role_can_read_only_its_tenant_charge_evidence(
    seed_tenants, pg_admin, admin_conn_factory, app_conn_factory
) -> None:
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    gateway = _Gateway()
    service = _service(admin_conn_factory, gateway)
    request = _request()
    service.charge(request, worker_id="worker-a")

    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        visible = conn.execute(
            "SELECT status FROM billing_charges WHERE tenant_id=%s", (DB_TENANT_A,)
        ).fetchall()
        foreign = conn.execute(
            "SELECT status FROM billing_charges WHERE tenant_id=%s", (DB_TENANT_B,)
        ).fetchall()
        assert visible == [("SUCCEEDED",)]
        assert foreign == []
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "UPDATE billing_charges SET provider_reason='tampered' WHERE tenant_id=%s",
                (DB_TENANT_A,),
            )
