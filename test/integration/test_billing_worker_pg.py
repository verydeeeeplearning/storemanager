"""BIL-03 job -> immutable authorization -> ledger -> real HTTP adapter contract.

Only the HTTP edge is simulated; CLI assembly, scheduling, DB, and gateways run.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, replace
from datetime import UTC, datetime

import httpx
import pytest
from psycopg.errors import InsufficientPrivilege
from scripts.workers import run_recurring_billing
from src.domain.services.billing_policy import BillingPeriodWindow, BillingStoreEvent
from src.infrastructure.billing.collection_worker import (
    CollectionAuthorization,
    PostgresCollectionAuthorizationStore,
    RecurringBillingWorker,
)
from src.infrastructure.billing.policy import PostgresBillingPolicyStore
from src.infrastructure.billing.recurring import (
    ChargeIntentConflict,
    PostgresRecurringBillingService,
)
from src.infrastructure.drivers.recurring_billing import TossRecurringChargeGateway
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import _ADMIN_DSN, DB_STORE_A, DB_TENANT_A, DB_TENANT_B
from test.integration.test_billing_policy_pg import _policy
from test.integration.test_recurring_billing_pg import _insert_subscription

pytestmark = pytest.mark.integration


def _authorize(pg_admin, admin_conn_factory):
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    pg_admin.execute(
        "UPDATE billing_subscriptions SET plan_ref='franchise-standard' WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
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
        billing_revision=4,
    )
    authorization = CollectionAuthorization(
        tenant_id=DB_TENANT_A,
        billing_period="2026-09",
        billing_revision=4,
        snapshot_hash=snapshot.snapshot_hash,
        currency="KRW",
        amount_minor=110,
        tax_free_amount_minor=0,
        tax_exemption_amount_minor=0,
        approval_ref="synthetic-fin-approved-100-plus-10-vat",
        order_name="Synthetic test only",
        due_at=datetime(2026, 9, 1, tzinfo=UTC),
    )
    store = PostgresCollectionAuthorizationStore(admin_conn_factory)
    return store.authorize(authorization)


def _payment(authorization, **changes):
    return dict(
        {
            "orderId": authorization.order_id,
            "totalAmount": authorization.amount_minor,
            "currency": "KRW",
            "type": "BILLING",
            "status": "DONE",
            "paymentKey": "txn-a",
        },
        **changes,
    )


def _worker(
    admin_conn_factory, handler, *, enabled=True, service_class=PostgresRecurringBillingService
):
    gateway = TossRecurringChargeGateway(
        secret_key="test_sk_local_only",
        authorizations=PostgresCollectionAuthorizationStore(
            admin_conn_factory,
        ),
        client=httpx.Client(
            base_url="https://api.tosspayments.com", transport=httpx.MockTransport(handler)
        ),
    )
    return RecurringBillingWorker(
        admin_conn_factory,
        service_class(admin_conn_factory, gateway),
        collection_enabled=enabled,
    )


def _row(pg_admin):
    return pg_admin.execute("SELECT * FROM billing_charges").fetchone()


def test_cli_assembles_worker_and_calls_toss_once_from_frozen_authorization(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
    monkeypatch,
    capsys,
):
    authorization = _authorize(pg_admin, admin_conn_factory)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=_payment(authorization))

    original_client = httpx.Client
    client_timeouts = []

    def client(**kwargs):
        client_timeouts.append(kwargs["timeout"])
        return original_client(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "Client", client)
    env = {
        "STOREOS_SERVICE_DSN": _ADMIN_DSN,
        "PAYMENT_GATEWAY_API_KEY": "test_sk_local_only",
        "BILLING_PROVIDER_MODE": "test",
        "BILLING_COLLECTION_ENABLED": "1",
    }
    assert run_recurring_billing.main(["run-once"], environ=env) == 0
    assert run_recurring_billing.main(["run-once"], environ=env) == 0
    assert len(client_timeouts) == 4
    assert all(timeout >= 60 for timeout in client_timeouts[::2])
    assert all(timeout == 10 for timeout in client_timeouts[1::2])
    assert len(requests) == 1
    sent = requests[0]
    assert sent.method == "POST"
    assert sent.extensions["timeout"]["read"] >= 60
    assert sent.url.path.startswith("/v1/billing/customer-")
    payload = json.loads(sent.content)
    assert payload["amount"] == 110
    assert payload["taxFreeAmount"] == payload["taxExemptionAmount"] == 0
    assert payload["orderId"] == authorization.order_id
    assert sent.headers["Idempotency-Key"] == _row(pg_admin)["idempotency_key"]
    assert _row(pg_admin)["status"] == "SUCCEEDED"
    assert "test_sk_local_only" not in capsys.readouterr().out


def test_loss_then_cancel_queries_while_new_collection_disabled(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
):
    authorization = _authorize(pg_admin, admin_conn_factory)
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "POST":
            raise httpx.ReadTimeout("response lost", request=request)
        return httpx.Response(200, json=_payment(authorization))

    assert _worker(admin_conn_factory, handler).run_once().unresolved == 1
    pg_admin.execute(
        "UPDATE billing_subscriptions SET state='CANCELLED',revision=revision+1,"
        "pg_customer_ref=NULL WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
    pg_admin.execute("UPDATE billing_charges SET retry_not_before=now()-interval '1 second'")
    result = _worker(admin_conn_factory, handler, enabled=False).run_once()
    assert result.reconciled == 1 and result.dispatched == result.errors == result.unresolved == 0
    assert [request.method for request in requests] == ["POST", "GET"]
    assert requests[1].url.path == "/v1/payments/orders/" + authorization.order_id
    assert _row(pg_admin)["status"] == "SUCCEEDED"
    assert _row(pg_admin)["provider_reason"] == "late_success_subscription_changed"
    assert (
        pg_admin.execute("SELECT state FROM billing_subscriptions").fetchone()["state"]
        == "CANCELLED"
    )


def test_cancel_between_claim_and_dispatch_preflight_sends_nothing(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
):
    _authorize(pg_admin, admin_conn_factory)
    requests = []

    class CancelAfterClaim(PostgresRecurringBillingService):
        def _claim(self, *args, **kwargs):
            claim = super()._claim(*args, **kwargs)
            pg_admin.execute("UPDATE billing_subscriptions SET state='CANCELLED',revision=5")
            return claim

    result = _worker(admin_conn_factory, requests.append, service_class=CancelAfterClaim).run_once()
    assert result.errors == 0 and not requests
    assert _row(pg_admin)["status"] == "NOT_SENT"


def test_two_worker_jobs_have_one_post_and_late_success_is_preserved(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
):
    authorization = _authorize(pg_admin, admin_conn_factory)
    entered, release = threading.Event(), threading.Event()
    requests = []

    def handler(request):
        requests.append(request)
        entered.set()
        assert release.wait(timeout=10)
        return httpx.Response(200, json=_payment(authorization))

    result = []
    thread = threading.Thread(
        target=lambda: result.append(_worker(admin_conn_factory, handler).run_once())
    )
    thread.start()
    assert entered.wait(timeout=10)
    try:
        other = _worker(admin_conn_factory, handler).run_once()
        assert other.dispatched == other.reconciled == 0
        pg_admin.execute("UPDATE billing_subscriptions SET state='CANCELLED',revision=5")
    finally:
        release.set()
        thread.join(timeout=10)
    assert not thread.is_alive() and result[0].errors == 0
    assert len(requests) == 1 and _row(pg_admin)["status"] == "SUCCEEDED"
    assert _row(pg_admin)["provider_reason"] == "late_success_subscription_changed"


@pytest.mark.parametrize(
    "change",
    [
        {"orderId": "other-order"},
        {"totalAmount": 999},
        {"currency": "USD"},
        {"type": "NORMAL"},
        {"status": "CANCELED"},
        {"paymentKey": ""},
    ],
)
def test_provider_mismatch_and_cancelled_payment_remain_unresolved(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
    change,
):
    authorization = _authorize(pg_admin, admin_conn_factory)

    def handler(request):
        return httpx.Response(200, json=_payment(authorization, **change))

    result = _worker(admin_conn_factory, handler).run_once()
    assert result.unresolved == 1 and _row(pg_admin)["status"] == "UNKNOWN"


def test_404_reconciliation_never_reposts_even_after_provider_idempotency_expiry(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
):
    _authorize(pg_admin, admin_conn_factory)
    requests = []

    def handler(request):
        requests.append(request.method)
        return httpx.Response(404, json={"code": "NOT_FOUND_PAYMENT"})

    _worker(admin_conn_factory, handler).run_once()
    pg_admin.execute(
        "UPDATE billing_charges SET retry_not_before=now()-interval '1 day',"
        "started_at=now()-interval '20 days'"
    )
    assert _worker(admin_conn_factory, handler).run_once().unresolved == 1
    assert requests == ["POST", "GET"]


def test_authorization_is_snapshot_bound_append_only_and_tenant_scoped(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
    app_conn_factory,
):
    authorization = _authorize(pg_admin, admin_conn_factory)
    store = PostgresCollectionAuthorizationStore(admin_conn_factory)
    assert store.authorize(authorization) == authorization
    with pytest.raises(ChargeIntentConflict, match="immutable"):
        store.authorize(replace(authorization, amount_minor=220))
    with pytest.raises(ChargeIntentConflict, match="snapshot"):
        store.authorize(replace(authorization, snapshot_hash="f" * 64))
    with admin_conn_factory() as conn, pytest.raises(InsufficientPrivilege):
        conn.execute("UPDATE billing_collection_authorizations SET amount_minor=220")
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert conn.execute("SELECT * FROM billing_collection_authorizations").fetchall() == []
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        assert len(conn.execute("SELECT * FROM billing_collection_authorizations").fetchall()) == 1
        with pytest.raises(InsufficientPrivilege):
            conn.execute("DELETE FROM billing_collection_authorizations")


def test_disabled_admission_does_not_consume_due_authorization(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
):
    _authorize(pg_admin, admin_conn_factory)
    requests = []
    assert _worker(admin_conn_factory, requests.append, enabled=False).run_once().dispatched == 0
    assert not requests and _row(pg_admin) is None


@pytest.mark.parametrize("input_offset", ["+00:00", "+09:00"])
def test_operator_cli_creates_policy_event_snapshot_and_authorization_without_http(
    seed_tenants,
    pg_admin,
    tmp_path,
    monkeypatch,
    capsys,
    input_offset,
):
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    policy_file = tmp_path / "synthetic-policy.json"
    payload = asdict(_policy())
    for field in ("effective_from", "effective_to"):
        if payload[field] is not None:
            zone = datetime.fromisoformat("2026-01-01T00:00:00" + input_offset).tzinfo
            payload[field] = payload[field].astimezone(zone).isoformat()
    policy_file.write_text(json.dumps(payload), encoding="utf-8")

    def no_http(**kwargs):
        pytest.fail("preparing explicit billing inputs must not initialize provider HTTP")

    monkeypatch.setattr(httpx, "Client", no_http)
    env = {"STOREOS_SERVICE_DSN": _ADMIN_DSN}
    assert (
        run_recurring_billing.main(
            [
                "register-policy",
                "--file",
                str(policy_file),
            ],
            environ=env,
        )
        == 0
    )
    capsys.readouterr()
    # Replaying the same effective instants in UTC must preserve the policy.
    policy_file.write_text(
        json.dumps(asdict(_policy()), default=lambda value: value.isoformat()), encoding="utf-8"
    )
    assert (
        run_recurring_billing.main(["register-policy", "--file", str(policy_file)], environ=env)
        == 0
    )
    capsys.readouterr()
    assert (
        run_recurring_billing.main(
            [
                "record-store-event",
                "--tenant-id",
                DB_TENANT_A,
                "--store-id",
                DB_STORE_A,
                "--kind",
                "opened",
                "--event-ref",
                "source-open-a",
                "--effective-at",
                "2026-08-01T00:00:00+00:00",
            ],
            environ=env,
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run_recurring_billing.main(
            [
                "snapshot-period",
                "--tenant-id",
                DB_TENANT_A,
                "--billing-period",
                "2026-09",
                "--billing-revision",
                "4",
            ],
            environ=env,
        )
        == 0
    )
    output = json.loads(capsys.readouterr().out)
    assert output["subtotal_minor"] == 100 and output["billable_stores"] == 1
    assert (
        run_recurring_billing.main(
            [
                "authorize",
                "--tenant-id",
                DB_TENANT_A,
                "--billing-period",
                "2026-09",
                "--billing-revision",
                "4",
                "--snapshot-hash",
                output["snapshot_hash"],
                "--currency",
                "KRW",
                "--amount-minor",
                "110",
                "--tax-free-amount-minor",
                "0",
                "--tax-exemption-amount-minor",
                "0",
                "--approval-ref",
                "synthetic-fin",
                "--order-name",
                "Synthetic",
                "--due-at",
                "2026-09-01T00:00:00+00:00",
            ],
            environ=env,
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["provider_calls"] == 0
    assert _row(pg_admin) is None


def test_late_lifecycle_that_changes_the_snapshot_blocks_new_collection(
    seed_tenants,
    pg_admin,
    admin_conn_factory,
):
    _authorize(pg_admin, admin_conn_factory)
    PostgresBillingPolicyStore(admin_conn_factory).record_store_event(
        tenant_id=DB_TENANT_A,
        event=BillingStoreEvent(
            DB_STORE_A,
            "terminated",
            datetime(2026, 8, 31, tzinfo=UTC),
            "late-termination",
        ),
    )
    requests = []
    result = _worker(admin_conn_factory, requests.append).run_once()
    assert result.errors == 0 and not requests
    assert _row(pg_admin)["status"] == "NOT_SENT"
    assert _row(pg_admin)["provider_reason"] == "billing_lifecycle_changed"
