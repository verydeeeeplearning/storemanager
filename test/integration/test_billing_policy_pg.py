"""BIL-04 PostgreSQL policy/revision and immutable period-input proofs."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.services.billing_policy import (
    BillingPeriodChargeInput,
    BillingPeriodWindow,
    BillingPolicy,
    BillingPolicyConflict,
    BillingStoreEvent,
    LifecycleEffect,
    StoreCountBasis,
)
from src.infrastructure.billing.policy import (
    BillingPeriodInputConflict,
    PostgresBillingPolicyStore,
    recurring_charge_request_from_period_input,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration


def _at(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=UTC)


def _policy(tenant_id: str = DB_TENANT_A, *, revision: int = 1) -> BillingPolicy:
    return BillingPolicy(
        tenant_id=tenant_id,
        policy_ref="hq-contract-2026",
        policy_revision=revision,
        effective_from=_at(2026, 1, 1),
        effective_to=_at(2027, 1, 1),
        plan_ref="franchise-standard",
        price_ref="fin-price-list-ref",
        tax_policy_ref="tax-policy-ref",
        invoice_policy_ref="invoice-policy-ref",
        grace_policy_ref="grace-policy-ref",
        refund_policy_ref="refund-policy-ref",
        credit_policy_ref="credit-policy-ref",
        store_count_basis=StoreCountBasis.ACTIVE_ANYTIME,
        closure_effect=LifecycleEffect.BILL_THROUGH_PERIOD,
        termination_effect=LifecycleEffect.STOP_AT_EFFECTIVE,
        billing_cycle="monthly",
        unit_price_minor=100,
        currency="KRW",
    )


def _add_store(pg_admin, tenant_id: str) -> str:
    store_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'BIL04 store')",
        (store_id, tenant_id),
    )
    return store_id


def test_policy_store_freezes_roster_per_period_and_replay(
    seed_tenants, pg_admin, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    stores = [DB_STORE_A, *[_add_store(pg_admin, tenant_id) for _ in range(4)]]
    service = PostgresBillingPolicyStore(admin_conn_factory)
    service.put_policy(_policy(tenant_id))
    for store_id in stores[:3]:
        service.record_store_event(
            tenant_id=tenant_id,
            event=BillingStoreEvent(store_id, "opened", _at(2026, 8, 1), f"open-{store_id}"),
        )
    for store_id in stores[3:]:
        service.record_store_event(
            tenant_id=tenant_id,
            event=BillingStoreEvent(store_id, "opened", _at(2026, 10, 1), f"open-{store_id}"),
        )
    service.record_store_event(
        tenant_id=tenant_id,
        event=BillingStoreEvent(stores[2], "closed", _at(2026, 11, 1), "close-store-3"),
    )
    for index, store_id in enumerate(stores[:2] + stores[3:], start=1):
        service.record_store_event(
            tenant_id=tenant_id,
            event=BillingStoreEvent(store_id, "terminated", _at(2026, 12, 1), f"terminate-{index}"),
        )

    snapshots = [
        service.snapshot_period(
            tenant_id=tenant_id,
            window=BillingPeriodWindow.monthly(period),
            billing_revision=revision,
            policy_ref="hq-contract-2026",
            policy_revision=1,
        )
        for period, revision in (("2026-09", 10), ("2026-10", 11), ("2026-11", 12), ("2026-12", 13))
    ]
    assert [snapshot.billable_stores for snapshot in snapshots] == [3, 5, 4, 0]
    assert [snapshot.subtotal_minor for snapshot in snapshots] == [300, 500, 400, 0]
    assert snapshots[0].amount_ref != snapshots[1].amount_ref
    assert snapshots[0].policy_ref == "hq-contract-2026"

    # A later lifecycle fact changes the newly calculated roster, but cannot
    # rewrite the already frozen period input.
    late_store = _add_store(pg_admin, tenant_id)
    service.record_store_event(
        tenant_id=tenant_id,
        event=BillingStoreEvent(late_store, "opened", _at(2026, 9, 15), "open-after-snapshot"),
    )
    with pytest.raises(BillingPeriodInputConflict, match="different frozen"):
        service.snapshot_period(
            tenant_id=tenant_id,
            window=BillingPeriodWindow.monthly("2026-09"),
            billing_revision=10,
            policy_ref="hq-contract-2026",
            policy_revision=1,
        )
    replay = service.get_period_input(
        tenant_id=tenant_id, billing_period="2026-09", billing_revision=10
    )
    assert replay is not None
    assert replay.billable_stores == 3
    assert replay.snapshot_hash == snapshots[0].snapshot_hash


def test_policy_revision_overlap_and_same_revision_mutation_are_rejected(
    seed_tenants, admin_conn_factory
) -> None:
    service = PostgresBillingPolicyStore(admin_conn_factory)
    first = _policy(seed_tenants["tenant_a"])
    service.put_policy(first)
    with pytest.raises(BillingPolicyConflict, match="overlap"):
        service.put_policy(
            BillingPolicy(
                **{
                    **first.__dict__,
                    "policy_ref": "another-policy",
                    "policy_revision": 1,
                    "effective_from": _at(2026, 6, 1),
                    "effective_to": _at(2026, 12, 1),
                }
            )
        )
    with pytest.raises(BillingPolicyConflict, match="different contents"):
        service.put_policy(
            BillingPolicy(
                **{
                    **first.__dict__,
                    "plan_ref": "different-plan",
                }
            )
        )


def test_app_role_reads_own_policy_and_snapshot_but_cannot_write(
    seed_tenants, admin_conn_factory, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    service = PostgresBillingPolicyStore(admin_conn_factory)
    service.put_policy(_policy(tenant_id))
    service.record_store_event(
        tenant_id=tenant_id,
        event=BillingStoreEvent(DB_STORE_A, "opened", _at(2026, 1, 1), "open-a"),
    )
    snapshot = service.snapshot_period(
        tenant_id=tenant_id,
        window=BillingPeriodWindow.monthly("2026-09"),
        billing_revision=1,
        policy_ref="hq-contract-2026",
        policy_revision=1,
    )
    assert isinstance(snapshot, BillingPeriodChargeInput)
    request = recurring_charge_request_from_period_input(snapshot)
    assert request.amount_ref == snapshot.amount_ref
    assert request.billable_stores == 1

    # The billing worker is the writer, but even that privileged role cannot
    # rewrite historical policy, lifecycle, or period-input evidence.
    for statement, params in (
        (
            "UPDATE billing_policy_revisions SET plan_ref='tampered' "
            "WHERE tenant_id=%s AND policy_ref='hq-contract-2026' AND policy_revision=1",
            (tenant_id,),
        ),
        (
            "DELETE FROM billing_store_lifecycle_events WHERE tenant_id=%s AND event_ref='open-a'",
            (tenant_id,),
        ),
        (
            "UPDATE billing_period_charge_inputs SET amount_ref='tampered' "
            "WHERE tenant_id=%s AND billing_period='2026-09' AND billing_revision=1",
            (tenant_id,),
        ),
    ):
        with admin_conn_factory() as conn, pytest.raises(InsufficientPrivilege):
            conn.execute(
                statement,
                params,
            )

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_id).apply(conn)
        assert (
            conn.execute(
                "SELECT count(*) FROM billing_period_charge_inputs WHERE tenant_id=%s",
                (tenant_id,),
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM billing_policy_revisions WHERE tenant_id=%s",
                (tenant_id,),
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM billing_policy_revisions WHERE tenant_id=%s",
                (seed_tenants["tenant_b"],),
            ).fetchone()[0]
            == 0
        )
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "INSERT INTO billing_policy_revisions "
                "(id,tenant_id,policy_ref,policy_revision,effective_from,plan_ref,price_ref,"
                "tax_policy_ref,invoice_policy_ref,grace_policy_ref,refund_policy_ref,credit_policy_ref,"
                "store_count_basis,closure_effect,termination_effect,billing_cycle,policy_hash) "
                "VALUES (gen_random_uuid(),%s,'bad',99,now(),'plan','price','tax','invoice',"
                "'grace','refund','credit','active_anytime','stop_at_effective',"
                "'stop_at_effective','monthly',%s)",
                (tenant_id, "0" * 64),
            )
