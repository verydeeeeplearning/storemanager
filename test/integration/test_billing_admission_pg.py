"""BIL review regressions: lifecycle races, queue fairness, concurrent policies."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from threading import Event, Thread

import psycopg
import pytest
from src.domain.services.billing_policy import (
    BillingPeriodWindow,
    BillingPolicyConflict,
    BillingStoreEvent,
)
from src.infrastructure.billing.collection_worker import (
    CollectionAuthorization,
    PostgresCollectionAuthorizationStore,
)
from src.infrastructure.billing.policy import PostgresBillingPolicyStore
from src.infrastructure.billing.recurring import PostgresRecurringBillingService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import _ADMIN_DSN, DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_billing_policy_pg import _policy
from test.integration.test_billing_worker_pg import _authorize, _payment, _worker
from test.integration.test_recurring_billing_pg import _insert_subscription

pytestmark = pytest.mark.integration


def _terminate(connect):
    PostgresBillingPolicyStore(connect).record_store_event(
        tenant_id=DB_TENANT_A,
        event=BillingStoreEvent(
            DB_STORE_A, "terminated", datetime(2026, 8, 31, tzinfo=UTC), "late-termination"
        ),
    )


def test_lifecycle_change_after_claim_blocks_the_final_dispatch(
    seed_tenants, pg_admin, admin_conn_factory
):
    authorization = _authorize(pg_admin, admin_conn_factory)
    requests = []

    class RacingService(PostgresRecurringBillingService):
        def _claim(self, *args, **kwargs):
            claim = super()._claim(*args, **kwargs)
            if claim.action == "charge":
                _terminate(admin_conn_factory)
            return claim

    def handler(request):
        import httpx

        requests.append(request)
        return httpx.Response(200, json=_payment(authorization))

    result = _worker(admin_conn_factory, handler, service_class=RacingService).run_once()
    assert requests == []
    assert result.errors == 0
    row = pg_admin.execute("SELECT * FROM billing_charges").fetchone()
    assert row["status"] == "NOT_SENT"
    assert row["provider_reason"] == "billing_lifecycle_changed"


@pytest.mark.parametrize("after_response", [False, True])
def test_lifecycle_change_after_admission_requires_durable_adjustment_review(
    seed_tenants, pg_admin, admin_conn_factory, after_response
):
    authorization = _authorize(pg_admin, admin_conn_factory)

    def handler(request):
        import httpx

        if not after_response:
            _terminate(admin_conn_factory)
        return httpx.Response(200, json=_payment(authorization))

    assert _worker(admin_conn_factory, handler).run_once().errors == 0
    if after_response:
        _terminate(admin_conn_factory)
    row = pg_admin.execute("SELECT * FROM billing_charges").fetchone()
    assert row["status"] == "SUCCEEDED"
    assert row["adjustment_required"] is True
    assert row["adjustment_reason"] == "store_lifecycle_changed_after_admission"
    assert row["adjustment_detected_at"] is not None
    assert row["dispatch_lifecycle_version"] == 1


def test_failed_oldest_schedule_backs_off_so_next_tenant_can_run(
    seed_tenants, pg_admin, admin_conn_factory
):
    first = _authorize(pg_admin, admin_conn_factory)
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_B)
    pg_admin.execute(
        "UPDATE billing_subscriptions SET plan_ref='franchise-standard' WHERE tenant_id=%s",
        (DB_TENANT_B,),
    )
    policies = PostgresBillingPolicyStore(admin_conn_factory)
    policies.put_policy(_policy(DB_TENANT_B))
    policies.record_store_event(
        tenant_id=DB_TENANT_B,
        event=BillingStoreEvent(DB_STORE_B, "opened", datetime(2026, 8, 1, tzinfo=UTC), "open-b"),
    )
    frozen = policies.snapshot_period(
        tenant_id=DB_TENANT_B,
        window=BillingPeriodWindow.monthly("2026-09"),
        billing_revision=4,
    )
    second = PostgresCollectionAuthorizationStore(admin_conn_factory).authorize(
        replace(
            first,
            tenant_id=DB_TENANT_B,
            snapshot_hash=frozen.snapshot_hash,
            due_at=datetime(2026, 9, 2, tzinfo=UTC),
        )
    )

    class PoisonedService(PostgresRecurringBillingService):
        def charge(self, request, **kwargs):
            if request.tenant_id == DB_TENANT_A:
                raise ValueError("poisoned record")
            return super().charge(request, **kwargs)

    def handler(request):
        import httpx

        return httpx.Response(200, json=_payment(second))

    worker = _worker(admin_conn_factory, handler, service_class=PoisonedService)
    assert worker.run_once(limit=1).errors == 1
    result = worker.run_once(limit=1)
    assert result.errors == 0 and result.dispatched == 1
    assert (
        pg_admin.execute("SELECT tenant_id::text AS tenant FROM billing_charges").fetchone()[
            "tenant"
        ]
        == DB_TENANT_B
    )
    attempt = pg_admin.execute("SELECT * FROM billing_collection_dispatch_attempts").fetchone()
    assert attempt["attempt_count"] == 1
    assert attempt["last_error_kind"] == "ValueError"
    assert attempt["retry_not_before"] > attempt["last_attempt_at"]


def test_concurrent_policy_registration_cannot_commit_overlapping_windows(
    seed_tenants, pg_admin, admin_conn_factory
):
    first_read = Event()
    release_first = Event()
    second_read = Event()
    results = []

    class FirstCursor(psycopg.Cursor):
        def execute(self, query, *args, **kwargs):
            result = super().execute(query, *args, **kwargs)
            if str(query).startswith("SELECT policy_ref,policy_revision"):
                first_read.set()
                assert release_first.wait(10)
            return result

    class SecondCursor(psycopg.Cursor):
        def execute(self, query, *args, **kwargs):
            result = super().execute(query, *args, **kwargs)
            if str(query).startswith("SELECT policy_ref,policy_revision"):
                second_read.set()
            return result

    def register(cursor, revision):
        try:
            store = PostgresBillingPolicyStore(
                lambda: psycopg.connect(_ADMIN_DSN, cursor_factory=cursor)
            )
            store.put_policy(_policy(revision=revision))
            results.append("created")
        except BillingPolicyConflict:
            results.append("conflict")

    first = Thread(target=register, args=(FirstCursor, 1))
    second = Thread(target=register, args=(SecondCursor, 2))
    first.start()
    assert first_read.wait(10)
    second.start()
    # The repaired writer holds the tenant lock before checking overlap; the
    # second transaction cannot pass its SELECT until the first commits.
    second_read.wait(1)
    release_first.set()
    first.join(10)
    second.join(10)
    assert not first.is_alive() and not second.is_alive()
    assert sorted(results) == ["conflict", "created"]
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM billing_policy_revisions").fetchone()["n"] == 1
    )


def test_worker_preserves_the_explicit_kst_snapshot_window(
    seed_tenants, pg_admin, admin_conn_factory
):
    _insert_subscription(pg_admin, tenant_id=DB_TENANT_A)
    pg_admin.execute(
        "UPDATE billing_subscriptions SET plan_ref='franchise-standard' WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
    policies = PostgresBillingPolicyStore(admin_conn_factory)
    policies.put_policy(_policy())
    policies.record_store_event(
        tenant_id=DB_TENANT_A,
        event=BillingStoreEvent(DB_STORE_A, "opened", datetime(2026, 8, 1, tzinfo=UTC), "open-a"),
    )
    frozen = policies.snapshot_period(
        tenant_id=DB_TENANT_A,
        window=BillingPeriodWindow.monthly("2026-09", tzinfo=timezone(timedelta(hours=9))),
        billing_revision=4,
    )
    authorization = PostgresCollectionAuthorizationStore(admin_conn_factory).authorize(
        CollectionAuthorization(
            tenant_id=DB_TENANT_A,
            billing_period="2026-09",
            billing_revision=4,
            snapshot_hash=frozen.snapshot_hash,
            currency="KRW",
            amount_minor=110,
            tax_free_amount_minor=0,
            tax_exemption_amount_minor=0,
            approval_ref="synthetic-fin-kst",
            order_name="Synthetic KST",
            due_at=datetime(2026, 9, 1, tzinfo=UTC),
        )
    )
    requests = []

    def handler(request):
        import httpx

        requests.append(request)
        return httpx.Response(200, json=_payment(authorization))

    result = _worker(admin_conn_factory, handler).run_once()
    assert result.errors == 0 and result.dispatched == 1
    assert len(requests) == 1


def test_dispatch_backoff_and_adjustment_evidence_are_service_written_tenant_reads(
    seed_tenants, pg_admin, admin_conn_factory, app_conn_factory
):
    authorization = _authorize(pg_admin, admin_conn_factory)

    class PoisonedService(PostgresRecurringBillingService):
        def charge(self, request, **kwargs):
            raise ValueError("poisoned record")

    assert _worker(admin_conn_factory, None, service_class=PoisonedService).run_once().errors == 1
    pg_admin.execute(
        "UPDATE billing_collection_dispatch_attempts SET retry_not_before=now()-interval '1 second'"
    )

    def handler(request):
        import httpx

        return httpx.Response(200, json=_payment(authorization))

    assert _worker(admin_conn_factory, handler).run_once().dispatched == 1
    _terminate(admin_conn_factory)
    for tenant, expected in ((DB_TENANT_A, 1), (DB_TENANT_B, 0)):
        with app_conn_factory() as conn:
            GucTenantScope(tenant).apply(conn)
            assert (
                conn.execute(
                    "SELECT count(*) FROM billing_collection_dispatch_attempts"
                ).fetchone()[0]
                == expected
            )
            assert (
                conn.execute(
                    "SELECT count(*) FROM billing_charges WHERE adjustment_required"
                ).fetchone()[0]
                == expected
            )
    for statement in (
        "UPDATE billing_collection_dispatch_attempts SET retry_not_before=now()",
        "UPDATE billing_charges SET adjustment_required=false",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), app_conn_factory() as conn:
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(statement)
