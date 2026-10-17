"""Durable commercial policy and period-input snapshots (PLAN_66 BIL-04).

The billing worker owns this store.  It records an explicit policy revision,
append-only store lifecycle facts, and one immutable period snapshot.  The app
role can read those facts under tenant RLS but cannot create or rewrite them.
No provider call is made here and no price/tax/refund semantics are guessed.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.services.billing_policy import (
    BillingLifecycleError,
    BillingPeriodChargeInput,
    BillingPeriodWindow,
    BillingPolicy,
    BillingPolicyConflict,
    BillingPolicyError,
    BillingPolicyIncomplete,
    BillingStoreEvent,
    LifecycleEffect,
    StoreCountBasis,
    StoreEventKind,
    calculate_period_charge_input,
    intervals_from_events,
)

ConnFactory = Callable[[], Connection]


def lock_billing_tenant(cur: Any, tenant_id: str) -> None:
    """Order policy/lifecycle writers and final admission without holding HTTP locks."""
    cur.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,6604))",
        (str(_uuid(tenant_id, "tenant_id")),),
    )


_POLICY_COLUMNS = (
    "tenant_id::text AS tenant_id, policy_ref, policy_revision, effective_from, effective_to, "
    "plan_ref, price_ref, tax_policy_ref, invoice_policy_ref, grace_policy_ref, "
    "refund_policy_ref, credit_policy_ref, store_count_basis, closure_effect, "
    "termination_effect, billing_cycle, unit_price_minor, currency, policy_hash"
)
_INPUT_COLUMNS = (
    "tenant_id::text AS tenant_id, billing_period, billing_revision, policy_ref, "
    "policy_revision, policy_hash, period_start, period_end, "
    "billable_store_ids, billable_stores, amount_ref, plan_ref, price_ref, "
    "tax_policy_ref, invoice_policy_ref, grace_policy_ref, refund_policy_ref, "
    "credit_policy_ref, store_count_basis, closure_effect, termination_effect, "
    "billing_cycle, unit_price_minor, currency, prorated_store_days, subtotal_minor, "
    "snapshot_hash"
)


def _enum_value(value: StoreCountBasis | LifecycleEffect | StoreEventKind | str) -> str:
    if isinstance(value, (StoreCountBasis, LifecycleEffect, StoreEventKind)):
        return value.value
    return str(value)


def _uuid(value: str, name: str) -> UUID:
    try:
        return UUID(value)
    except (AttributeError, ValueError, TypeError) as exc:
        raise BillingPolicyError(f"{name} must be a UUID") from exc


def _policy_from_row(row: Mapping[str, Any]) -> BillingPolicy:
    return BillingPolicy(
        tenant_id=str(row["tenant_id"]),
        policy_ref=str(row["policy_ref"]),
        policy_revision=int(row["policy_revision"]),
        effective_from=row["effective_from"],
        effective_to=row["effective_to"],
        plan_ref=str(row["plan_ref"]),
        price_ref=str(row["price_ref"]),
        tax_policy_ref=str(row["tax_policy_ref"]),
        invoice_policy_ref=str(row["invoice_policy_ref"]),
        grace_policy_ref=str(row["grace_policy_ref"]),
        refund_policy_ref=str(row["refund_policy_ref"]),
        credit_policy_ref=str(row["credit_policy_ref"]),
        store_count_basis=StoreCountBasis(str(row["store_count_basis"])),
        closure_effect=LifecycleEffect(str(row["closure_effect"])),
        termination_effect=LifecycleEffect(str(row["termination_effect"])),
        billing_cycle=str(row["billing_cycle"]),
        unit_price_minor=(
            int(row["unit_price_minor"]) if row["unit_price_minor"] is not None else None
        ),
        currency=str(row["currency"]) if row["currency"] is not None else None,
    )


def _event_from_row(row: Mapping[str, Any]) -> BillingStoreEvent:
    return BillingStoreEvent(
        store_id=str(row["store_id"]),
        kind=StoreEventKind(str(row["event_kind"])),
        effective_at=row["effective_at"],
        event_ref=str(row["event_ref"]),
    )


def _input_from_row(row: Mapping[str, Any]) -> BillingPeriodChargeInput:
    store_ids = tuple(sorted(str(store_id) for store_id in (row["billable_store_ids"] or [])))
    return BillingPeriodChargeInput(
        tenant_id=str(row["tenant_id"]),
        billing_period=str(row["billing_period"]),
        billing_revision=int(row["billing_revision"]),
        policy_ref=str(row["policy_ref"]),
        policy_revision=int(row["policy_revision"]),
        policy_hash=str(row["policy_hash"]),
        period_start=row["period_start"],
        period_end=row["period_end"],
        billable_store_ids=store_ids,
        billable_stores=int(row["billable_stores"]),
        amount_ref=str(row["amount_ref"]),
        plan_ref=str(row["plan_ref"]),
        price_ref=str(row["price_ref"]),
        tax_policy_ref=str(row["tax_policy_ref"]),
        invoice_policy_ref=str(row["invoice_policy_ref"]),
        grace_policy_ref=str(row["grace_policy_ref"]),
        refund_policy_ref=str(row["refund_policy_ref"]),
        credit_policy_ref=str(row["credit_policy_ref"]),
        store_count_basis=StoreCountBasis(str(row["store_count_basis"])),
        closure_effect=LifecycleEffect(str(row["closure_effect"])),
        termination_effect=LifecycleEffect(str(row["termination_effect"])),
        billing_cycle=str(row["billing_cycle"]),
        unit_price_minor=(
            int(row["unit_price_minor"]) if row["unit_price_minor"] is not None else None
        ),
        currency=str(row["currency"]) if row["currency"] is not None else None,
        prorated_store_days=(
            row["prorated_store_days"] if row["prorated_store_days"] is not None else None
        ),
        subtotal_minor=int(row["subtotal_minor"]) if row["subtotal_minor"] is not None else None,
        snapshot_hash=str(row["snapshot_hash"]),
    )


class BillingPolicyNotFound(LookupError):
    """Requested tenant policy revision does not exist."""


class BillingPeriodInputConflict(BillingPolicyConflict):
    """The same tenant/period/revision was already frozen with other inputs."""


class BillingStoreEventConflict(BillingPolicyConflict):
    """An event reference or boundary was reused with different facts."""


class PostgresBillingPolicyStore:
    """Service-role writer and tenant-scoped reader for BIL-04 snapshots."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def put_policy(self, policy: BillingPolicy) -> BillingPolicy:
        """Insert one policy revision idempotently; reject overlapping revisions."""

        tenant = _uuid(policy.tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            lock_billing_tenant(cur, policy.tenant_id)
            cur.execute(
                "SELECT policy_ref,policy_revision FROM billing_policy_revisions "
                "WHERE tenant_id=%s "
                "AND effective_from < COALESCE(%s,'infinity'::timestamptz) "
                "AND COALESCE(effective_to,'infinity'::timestamptz) > %s "
                "AND NOT (policy_ref=%s AND policy_revision=%s) LIMIT 1",
                (
                    tenant,
                    policy.effective_to,
                    policy.effective_from,
                    policy.policy_ref,
                    policy.policy_revision,
                ),
            )
            overlap = cur.fetchone()
            if overlap is not None:
                raise BillingPolicyConflict(
                    "tenant billing policy effective windows overlap "
                    f"({overlap['policy_ref']} r{overlap['policy_revision']})"
                )
            cur.execute(
                "INSERT INTO billing_policy_revisions "
                "(id,tenant_id,policy_ref,policy_revision,effective_from,effective_to,plan_ref,"
                "price_ref,tax_policy_ref,invoice_policy_ref,grace_policy_ref,refund_policy_ref,"
                "credit_policy_ref,store_count_basis,closure_effect,termination_effect,"
                "billing_cycle,unit_price_minor,currency,policy_hash) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id,policy_ref,policy_revision) DO NOTHING",
                (
                    uuid4(),
                    tenant,
                    policy.policy_ref,
                    policy.policy_revision,
                    policy.effective_from,
                    policy.effective_to,
                    policy.plan_ref,
                    policy.price_ref,
                    policy.tax_policy_ref,
                    policy.invoice_policy_ref,
                    policy.grace_policy_ref,
                    policy.refund_policy_ref,
                    policy.credit_policy_ref,
                    _enum_value(policy.store_count_basis),
                    _enum_value(policy.closure_effect),
                    _enum_value(policy.termination_effect),
                    policy.billing_cycle,
                    policy.unit_price_minor,
                    policy.currency,
                    policy.policy_hash,
                ),
            )
            cur.execute(
                f"SELECT {_POLICY_COLUMNS} FROM billing_policy_revisions "
                "WHERE tenant_id=%s AND policy_ref=%s AND policy_revision=%s",
                (tenant, policy.policy_ref, policy.policy_revision),
            )
            row = cur.fetchone()
            if row is None:  # pragma: no cover - unique row is inserted or already present
                raise RuntimeError("billing policy disappeared during insert")
            stored = _policy_from_row(row)
            if stored.canonical_dict() != policy.canonical_dict():
                raise BillingPolicyConflict("policy revision already has different contents")
            return stored

    def get_policy(
        self, *, tenant_id: str, policy_ref: str, policy_revision: int
    ) -> BillingPolicy | None:
        tenant = _uuid(tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"SELECT {_POLICY_COLUMNS} FROM billing_policy_revisions "
                "WHERE tenant_id=%s AND policy_ref=%s AND policy_revision=%s",
                (tenant, policy_ref, policy_revision),
            )
            row = cur.fetchone()
        return None if row is None else _policy_from_row(row)

    def policy_for_period(
        self, *, tenant_id: str, window: BillingPeriodWindow
    ) -> BillingPolicy | None:
        """Read the unique policy whose effective window covers the period."""

        tenant = _uuid(tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"SELECT {_POLICY_COLUMNS} FROM billing_policy_revisions "
                "WHERE tenant_id=%s AND effective_from<=%s "
                "AND (effective_to IS NULL OR effective_to>=%s) "
                "ORDER BY policy_revision DESC LIMIT 2",
                (tenant, window.starts_at, window.ends_at),
            )
            rows = cur.fetchall()
        if len(rows) > 1:
            raise BillingPolicyConflict("more than one billing policy covers the period")
        return None if not rows else _policy_from_row(rows[0])

    def record_store_event(self, *, tenant_id: str, event: BillingStoreEvent) -> BillingStoreEvent:
        """Append one store lifecycle fact with stable event-reference idempotency."""

        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            lock_billing_tenant(cur, tenant_id)
            return self._append_store_event(cur, tenant_id=tenant_id, event=event)

    def ensure_store_opened(
        self, *, tenant_id: str, event: BillingStoreEvent
    ) -> BillingStoreEvent | None:
        """Append an ``opened`` fact unless the recorded lifecycle already shows the store open.

        The product path (store commit) and the operator CLI can both record the opening
        of one store. Two ``opened`` facts without a close between them make every period
        snapshot of the tenant fail ('opened while already active'), so the product path
        defers to a fact that is already there. Returns ``None`` in that case.
        """

        if event.kind is not StoreEventKind.OPENED:
            raise BillingLifecycleError("ensure_store_opened only appends an opened fact")
        tenant = _uuid(tenant_id, "tenant_id")
        store = _uuid(event.store_id, "store_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            lock_billing_tenant(cur, tenant_id)
            cur.execute(
                "SELECT event_kind FROM billing_store_lifecycle_events "
                "WHERE tenant_id=%s AND store_id=%s ORDER BY effective_at DESC,event_ref DESC "
                "LIMIT 1",
                (tenant, store),
            )
            latest = cur.fetchone()
            if latest is not None and latest["event_kind"] == StoreEventKind.OPENED.value:
                cur.execute(
                    "SELECT 1 FROM billing_store_lifecycle_events WHERE tenant_id=%s "
                    "AND event_ref=%s",
                    (tenant, event.event_ref),
                )
                if cur.fetchone() is None:
                    return None  # another fact already opened this store
            return self._append_store_event(cur, tenant_id=tenant_id, event=event)

    @staticmethod
    def _append_store_event(
        cur: Any, *, tenant_id: str, event: BillingStoreEvent
    ) -> BillingStoreEvent:
        """Insert under the caller's tenant lock; the caller owns the transaction."""

        tenant = _uuid(tenant_id, "tenant_id")
        store = _uuid(event.store_id, "store_id")
        cur.execute(
            "INSERT INTO billing_store_lifecycle_events "
            "(event_id,tenant_id,store_id,event_kind,effective_at,event_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id,event_ref) DO NOTHING RETURNING event_id",
            (
                uuid4(),
                tenant,
                store,
                _enum_value(event.kind),
                event.effective_at,
                event.event_ref,
            ),
        )
        inserted = cur.fetchone() is not None
        cur.execute(
            "SELECT store_id::text AS store_id,event_kind,effective_at,event_ref "
            "FROM billing_store_lifecycle_events WHERE tenant_id=%s AND event_ref=%s",
            (tenant, event.event_ref),
        )
        row = cur.fetchone()
        if row is None:  # pragma: no cover - unique row is inserted or already present
            raise RuntimeError("billing store event disappeared during insert")
        stored = _event_from_row(row)
        if (
            stored.store_id != event.store_id
            or stored.kind is not event.kind
            or stored.effective_at != event.effective_at
        ):
            raise BillingStoreEventConflict("event_ref already has different lifecycle facts")
        if inserted:
            # Admission and event append share the tenant lock. An event
            # committed after admission must remain visible even if the
            # provider response has not yet arrived, or already succeeded.
            cur.execute(
                "UPDATE billing_charges c SET adjustment_required=true, "
                "adjustment_reason='store_lifecycle_changed_after_admission', "
                "adjustment_detected_at=COALESCE(adjustment_detected_at,now()) "
                "FROM billing_period_charge_inputs p WHERE c.tenant_id=%s "
                "AND p.tenant_id=c.tenant_id AND p.billing_period=c.billing_period "
                "AND p.billing_revision=c.billing_revision AND p.period_end>%s "
                "AND c.dispatch_lifecycle_version IS NOT NULL "
                "AND c.status IN ('PENDING','UNKNOWN','SUCCEEDED')",
                (tenant, event.effective_at),
            )
        return stored

    @staticmethod
    def validate_period_admission(
        cur: Any, *, tenant_id: str, billing_period: str, billing_revision: int
    ) -> int:
        """Recalculate under the caller's tenant lock immediately before dispatch.

        Legacy opaque gateway intents can lack a numeric policy snapshot. The
        Toss gateway independently requires the exact immutable authorization.
        """
        cur.execute(
            f"SELECT {_INPUT_COLUMNS} FROM billing_period_charge_inputs "
            "WHERE tenant_id=%s AND billing_period=%s AND billing_revision=%s",
            (tenant_id, billing_period, billing_revision),
        )
        row = cur.fetchone()
        if row is not None:
            stored = _input_from_row(row)
            cur.execute(
                f"SELECT {_POLICY_COLUMNS} FROM billing_policy_revisions "
                "WHERE tenant_id=%s AND policy_ref=%s AND policy_revision=%s",
                (tenant_id, stored.policy_ref, stored.policy_revision),
            )
            policy_row = cur.fetchone()
            if policy_row is None:
                raise BillingPeriodInputConflict("frozen billing policy is missing")
            cur.execute(
                "SELECT store_id::text AS store_id,event_kind,effective_at,event_ref "
                "FROM billing_store_lifecycle_events WHERE tenant_id=%s AND effective_at<%s "
                "ORDER BY store_id,effective_at,event_ref",
                (tenant_id, stored.period_end),
            )
            events = tuple(_event_from_row(item) for item in cur.fetchall())
            current = calculate_period_charge_input(
                _policy_from_row(policy_row),
                BillingPeriodWindow(billing_period, stored.period_start, stored.period_end),
                intervals_from_events(events),
                billing_revision=billing_revision,
            )
            if current.snapshot_hash != stored.snapshot_hash:
                raise BillingPeriodInputConflict("lifecycle differs from frozen billing inputs")
        cur.execute(
            "SELECT count(*) AS version FROM billing_store_lifecycle_events WHERE tenant_id=%s",
            (tenant_id,),
        )
        return int(cur.fetchone()["version"])

    def snapshot_period(
        self,
        *,
        tenant_id: str,
        window: BillingPeriodWindow,
        billing_revision: int,
        policy_ref: str | None = None,
        policy_revision: int | None = None,
    ) -> BillingPeriodChargeInput:
        """Freeze policy + lifecycle state and return a durable period input.

        If a policy ref is supplied it must be the policy that covers the full
        window.  Without a ref, exactly one covering policy is required.
        """

        tenant = _uuid(tenant_id, "tenant_id")
        if policy_ref is not None and policy_revision is None:
            raise BillingPolicyError("policy_revision is required with policy_ref")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            if policy_ref is not None:
                cur.execute(
                    f"SELECT {_POLICY_COLUMNS} FROM billing_policy_revisions "
                    "WHERE tenant_id=%s AND policy_ref=%s AND policy_revision=%s FOR SHARE",
                    (tenant, policy_ref, policy_revision),
                )
                policy_row = cur.fetchone()
            else:
                cur.execute(
                    f"SELECT {_POLICY_COLUMNS} FROM billing_policy_revisions "
                    "WHERE tenant_id=%s AND effective_from<=%s "
                    "AND (effective_to IS NULL OR effective_to>=%s) "
                    "ORDER BY policy_revision DESC LIMIT 2 FOR SHARE",
                    (tenant, window.starts_at, window.ends_at),
                )
                policy_rows = cur.fetchall()
                if len(policy_rows) > 1:
                    raise BillingPolicyConflict("more than one billing policy covers the period")
                policy_row = policy_rows[0] if policy_rows else None
            if policy_row is None:
                raise BillingPolicyNotFound("billing policy revision not found for period")
            policy = _policy_from_row(policy_row)
            if policy.tenant_id != tenant_id or not policy.applies_to(window):
                raise BillingPolicyIncomplete(
                    "selected billing policy must cover the complete period window"
                )
            cur.execute(
                "SELECT store_id::text AS store_id,event_kind,effective_at,event_ref "
                "FROM billing_store_lifecycle_events WHERE tenant_id=%s AND effective_at<%s "
                "ORDER BY store_id,effective_at,event_ref",
                (tenant, window.ends_at),
            )
            events = tuple(_event_from_row(row) for row in cur.fetchall())
            intervals = intervals_from_events(events)
            frozen = calculate_period_charge_input(
                policy,
                window,
                intervals,
                billing_revision=billing_revision,
            )
            cur.execute(
                "INSERT INTO billing_period_charge_inputs "
                "(input_id,tenant_id,billing_period,billing_revision,policy_ref,policy_revision,"
                "policy_hash,period_start,period_end,billable_store_ids,billable_stores,amount_ref,"
                "plan_ref,price_ref,tax_policy_ref,invoice_policy_ref,grace_policy_ref,"
                "refund_policy_ref,credit_policy_ref,store_count_basis,closure_effect,"
                "termination_effect,billing_cycle,unit_price_minor,currency,prorated_store_days,"
                "subtotal_minor,snapshot_hash) VALUES "
                "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id,billing_period,billing_revision) DO NOTHING",
                (
                    uuid4(),
                    tenant,
                    frozen.billing_period,
                    frozen.billing_revision,
                    frozen.policy_ref,
                    frozen.policy_revision,
                    frozen.policy_hash,
                    frozen.period_start,
                    frozen.period_end,
                    [_uuid(store_id, "store_id") for store_id in frozen.billable_store_ids],
                    frozen.billable_stores,
                    frozen.amount_ref,
                    frozen.plan_ref,
                    frozen.price_ref,
                    frozen.tax_policy_ref,
                    frozen.invoice_policy_ref,
                    frozen.grace_policy_ref,
                    frozen.refund_policy_ref,
                    frozen.credit_policy_ref,
                    frozen.store_count_basis.value,
                    frozen.closure_effect.value,
                    frozen.termination_effect.value,
                    frozen.billing_cycle,
                    frozen.unit_price_minor,
                    frozen.currency,
                    frozen.prorated_store_days,
                    frozen.subtotal_minor,
                    frozen.snapshot_hash,
                ),
            )
            cur.execute(
                f"SELECT {_INPUT_COLUMNS} FROM billing_period_charge_inputs "
                "WHERE tenant_id=%s AND billing_period=%s AND billing_revision=%s",
                (tenant, frozen.billing_period, frozen.billing_revision),
            )
            row = cur.fetchone()
            if row is None:  # pragma: no cover - unique row is inserted or already present
                raise RuntimeError("billing period input disappeared during insert")
            stored = _input_from_row(row)
            if stored.snapshot_hash != frozen.snapshot_hash:
                raise BillingPeriodInputConflict(
                    "tenant/period/revision already has different frozen billing inputs"
                )
            return stored

    def get_period_input(
        self, *, tenant_id: str, billing_period: str, billing_revision: int
    ) -> BillingPeriodChargeInput | None:
        tenant = _uuid(tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"SELECT {_INPUT_COLUMNS} FROM billing_period_charge_inputs "
                "WHERE tenant_id=%s AND billing_period=%s AND billing_revision=%s",
                (tenant, billing_period, billing_revision),
            )
            row = cur.fetchone()
        return None if row is None else _input_from_row(row)


__all__ = [
    "BillingPeriodInputConflict",
    "BillingPolicyNotFound",
    "BillingStoreEventConflict",
    "PostgresBillingPolicyStore",
]
