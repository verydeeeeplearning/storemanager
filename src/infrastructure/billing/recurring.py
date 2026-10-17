"""Durable recurring charge intent and reconciliation (PLAN_66 BIL-03).

This module intentionally stops at the technical collection boundary:

* price, tax, invoice, refund and credit policy are represented by opaque refs;
* one row is keyed by tenant, billing period and subscription revision;
* a provider timeout or a lost response is ``UNKNOWN`` and is queried before
  another charge is ever attempted;
* two workers use a short database lease and the provider idempotency key.  A
  recovered in-flight row is queried first, which avoids turning a process crash
  after provider acceptance into a blind second charge.

The service-role connection is deliberate.  ``billing_subscriptions`` and this
ledger are writable only by the billing worker; app-role callers receive read
access through RLS but cannot create a collection intent.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.onboarding import BillingState
from src.domain.interfaces.ports import (
    ChargeOutcome,
    PaymentChargeResult,
    RecurringChargeGatewayPort,
)
from src.domain.services.billing_policy import BillingPolicyError
from src.infrastructure.billing.policy import PostgresBillingPolicyStore, lock_billing_tenant

_log = logging.getLogger(__name__)

ConnFactory = Callable[[], Connection]

_CHARGE_NAMESPACE = uuid.UUID("4a9bc6f3-8af3-4f3e-a8d2-c8c932c3f1bf")
_MIN_LEASE_SECONDS = 30
_MAX_LEASE_SECONDS = 3600
_MIN_RECONCILE_DELAY_SECONDS = 1
_MAX_RECONCILE_DELAY_SECONDS = 3600
_PERIOD_PATTERN = re.compile(r"^[^\x00\r\n]{1,100}$")
_REF_PATTERN = re.compile(r"^[^\x00\r\n]{1,300}$")
_WORKER_PATTERN = re.compile(r"^[^\x00\r\n]{1,200}$")
_CODE_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")

#: Reason a gateway reports when the provider says an approved payment was cancelled
#: (full or partial). The ledger stays UNKNOWN, because it is neither a new collection
#: nor proof that no money moved, and records a durable refund/settlement review flag.
PROVIDER_PAYMENT_CANCELED_REASON = "provider_payment_requires_reconciliation"
_PROVIDER_PAYMENT_CANCELED_ADJUSTMENT = "provider_payment_canceled"


class ChargeLedgerStatus(StrEnum):
    """Durable local state, including local non-send and unresolved states."""

    PENDING = "PENDING"
    SUCCEEDED = "SUCCEEDED"
    DECLINED = "DECLINED"
    UNKNOWN = "UNKNOWN"
    NOT_SENT = "NOT_SENT"

    @property
    def terminal(self) -> bool:
        return self in {
            ChargeLedgerStatus.SUCCEEDED,
            ChargeLedgerStatus.DECLINED,
            ChargeLedgerStatus.NOT_SENT,
        }


@dataclass(frozen=True)
class RecurringChargeRequest:
    """Frozen collection inputs supplied by a policy owner.

    ``amount_ref`` is intentionally not a numeric amount.  BIL-04 decides how
    that reference maps to a commercial price and tax treatment.
    """

    tenant_id: str
    billing_period: str
    billing_revision: int
    amount_ref: str
    plan_ref: str
    billable_stores: int

    def __post_init__(self) -> None:
        _require_ref(self.tenant_id, "tenant_id", max_length=100)
        _require_ref(self.billing_period, "billing_period", max_length=100)
        _require_ref(self.amount_ref, "amount_ref", max_length=300)
        _require_ref(self.plan_ref, "plan_ref", max_length=300)
        if type(self.billing_revision) is not int or self.billing_revision < 0:
            raise ValueError("billing_revision must be a non-negative integer")
        if type(self.billable_stores) is not int or self.billable_stores < 0:
            raise ValueError("billable_stores must be a non-negative integer")


@dataclass(frozen=True)
class RecurringChargeRecord:
    """Safe read model for one durable charge intent."""

    charge_id: str
    tenant_id: str
    billing_period: str
    billing_revision: int
    amount_ref: str
    plan_ref: str
    billable_stores: int
    idempotency_key: str
    status: ChargeLedgerStatus
    provider_ref: str | None = None
    provider_reason: str | None = None
    retry_not_before: datetime | None = None
    in_flight: bool = False
    adjustment_required: bool = False
    adjustment_reason: str | None = None
    adjustment_detected_at: datetime | None = None


class ChargeNotAdmissible(RuntimeError):
    """The requested revision cannot be collected under the current contract."""


class ChargeIntentConflict(RuntimeError):
    """A deterministic period/revision key was reused with different inputs."""


@dataclass(frozen=True)
class _Claim:
    record: RecurringChargeRecord
    action: str | None
    lease_generation: int | None = None
    customer_ref: str | None = None


def _require_ref(value: str, name: str, *, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_length or not _REF_PATTERN.fullmatch(cleaned):
        raise ValueError(f"{name} is invalid")
    return cleaned


def _require_period(value: str) -> str:
    cleaned = _require_ref(value, "billing_period", max_length=100)
    if not _PERIOD_PATTERN.fullmatch(cleaned):
        raise ValueError("billing_period is invalid")
    return cleaned


def _require_worker(value: str) -> str:
    cleaned = _require_ref(value, "worker_id", max_length=200)
    if not _WORKER_PATTERN.fullmatch(cleaned):
        raise ValueError("worker_id is invalid")
    return cleaned


def charge_id_for(*, tenant_id: str, billing_period: str, billing_revision: int) -> str:
    """Return the stable local identity for a period/revision intent."""

    tenant = _require_ref(tenant_id, "tenant_id", max_length=100)
    period = _require_period(billing_period)
    if type(billing_revision) is not int or billing_revision < 0:
        raise ValueError("billing_revision must be a non-negative integer")
    return str(uuid.uuid5(_CHARGE_NAMESPACE, f"{tenant}\0{period}\0{billing_revision}"))


def idempotency_key_for(*, tenant_id: str, billing_period: str, billing_revision: int) -> str:
    """Provider key derived without exposing the tenant or billing key."""

    charge_id = charge_id_for(
        tenant_id=tenant_id,
        billing_period=billing_period,
        billing_revision=billing_revision,
    )
    return f"storeos-recurring-{charge_id}"


def _safe_reason(reason: str | None, default: str) -> str:
    """Keep only a short stable provider code; never persist provider prose."""

    if not isinstance(reason, str):
        return default
    cleaned = reason.strip()
    if not cleaned or not _CODE_PATTERN.fullmatch(cleaned):
        return default
    return cleaned


def _normalize_result(result: PaymentChargeResult | Any) -> PaymentChargeResult:
    """Fail closed on malformed provider responses."""

    outcome = getattr(result, "outcome", None)
    if not isinstance(outcome, str):
        return PaymentChargeResult(outcome=ChargeOutcome.UNKNOWN, decline_reason="invalid_result")
    try:
        outcome = ChargeOutcome(outcome)
    except (TypeError, ValueError):
        return PaymentChargeResult(outcome=ChargeOutcome.UNKNOWN, decline_reason="invalid_result")

    provider_ref = getattr(result, "provider_ref", None)
    provider_ref = provider_ref.strip() if isinstance(provider_ref, str) else None
    if provider_ref == "":
        provider_ref = None
    reason = getattr(result, "decline_reason", None)
    if outcome is ChargeOutcome.SUCCEEDED and provider_ref is None:
        return PaymentChargeResult(
            outcome=ChargeOutcome.UNKNOWN,
            decline_reason="missing_provider_ref",
        )
    if outcome is ChargeOutcome.DECLINED:
        return PaymentChargeResult(
            outcome=outcome,
            provider_ref=None,
            decline_reason=_safe_reason(reason, "declined"),
        )
    if outcome is ChargeOutcome.UNKNOWN:
        return PaymentChargeResult(
            outcome=outcome,
            provider_ref=provider_ref,
            decline_reason=_safe_reason(reason, "provider_unknown"),
        )
    return PaymentChargeResult(outcome=outcome, provider_ref=provider_ref)


def _record(row: Mapping[str, Any] | None, *, in_flight: bool = False) -> RecurringChargeRecord:
    if row is None:  # pragma: no cover - all callers hold a row lock or read one row
        raise LookupError("billing charge row disappeared")
    return RecurringChargeRecord(
        charge_id=str(row["charge_id"]),
        tenant_id=str(row["tenant_id"]),
        billing_period=str(row["billing_period"]),
        billing_revision=int(row["billing_revision"]),
        amount_ref=str(row["amount_ref"]),
        plan_ref=str(row["plan_ref"]),
        billable_stores=int(row["billable_stores"]),
        idempotency_key=str(row["idempotency_key"]),
        status=ChargeLedgerStatus(row["status"]),
        provider_ref=row.get("provider_ref"),
        provider_reason=row.get("provider_reason"),
        retry_not_before=row.get("retry_not_before"),
        in_flight=in_flight,
        adjustment_required=bool(row.get("adjustment_required", False)),
        adjustment_reason=row.get("adjustment_reason"),
        adjustment_detected_at=row.get("adjustment_detected_at"),
    )


_SELECT_COLUMNS = (
    "charge_id::text AS charge_id, tenant_id::text AS tenant_id, billing_period, "
    "billing_revision, amount_ref, plan_ref, billable_stores, idempotency_key, status, "
    "provider_ref, provider_reason, retry_not_before, lease_owner, lease_expires_at, "
    "lease_generation, started_at, adjustment_required, adjustment_reason, adjustment_detected_at"
)


class PostgresRecurringBillingService:
    """Service-role durable charge worker.

    Every external call happens after the intent/lease transaction commits.  A
    provider call can therefore never hold a database lock, while the lease and
    idempotency key keep another worker from issuing the same intent concurrently.
    """

    def __init__(
        self,
        conn_factory: ConnFactory,
        gateway: RecurringChargeGatewayPort,
        *,
        lease_seconds: int = 120,
        reconcile_delay_seconds: int = 30,
    ) -> None:
        if (
            type(lease_seconds) is not int
            or not _MIN_LEASE_SECONDS <= lease_seconds <= _MAX_LEASE_SECONDS
        ):
            raise ValueError("lease_seconds must be between 30 and 3600")
        if (
            type(reconcile_delay_seconds) is not int
            or not _MIN_RECONCILE_DELAY_SECONDS
            <= reconcile_delay_seconds
            <= _MAX_RECONCILE_DELAY_SECONDS
        ):
            raise ValueError("reconcile_delay_seconds must be between 1 and 3600")
        self._connect = conn_factory
        self._gateway = gateway
        self._lease_seconds = lease_seconds
        self._reconcile_delay_seconds = reconcile_delay_seconds

    def charge(
        self,
        request: RecurringChargeRequest,
        *,
        worker_id: str | None = None,
    ) -> RecurringChargeRecord:
        """Create/claim one intent, then charge or query it exactly as fenced."""

        worker = _require_worker(worker_id or f"billing-{uuid.uuid4()}")
        claim = self._claim(request, worker, force_query=False)
        if claim.action is None:
            return claim.record

        if claim.customer_ref is None or claim.lease_generation is None:
            raise RuntimeError("billing charge claim is incomplete")

        try:
            if claim.action == "query":
                raw = self._gateway.query_charge(
                    tenant_id=request.tenant_id,
                    customer_ref=claim.customer_ref,
                    billing_period=request.billing_period,
                    idempotency_key=claim.record.idempotency_key,
                    provider_ref=claim.record.provider_ref,
                )
            else:
                stopped = self._check_before_send(request, worker=worker, claim=claim)
                if stopped is not None:
                    return stopped
                raw = self._gateway.charge(
                    tenant_id=request.tenant_id,
                    customer_ref=claim.customer_ref,
                    amount_ref=request.amount_ref,
                    plan_ref=request.plan_ref,
                    billing_period=request.billing_period,
                    idempotency_key=claim.record.idempotency_key,
                )
        except Exception as exc:  # noqa: BLE001 - transport loss is an UNKNOWN result
            _log.warning("recurring billing provider result unknown (%s)", type(exc).__name__)
            raw = PaymentChargeResult(
                outcome=ChargeOutcome.UNKNOWN,
                decline_reason="provider_exception",
            )

        result = _normalize_result(raw)
        return self._complete(
            request,
            worker=worker,
            lease_generation=claim.lease_generation,
            result=result,
        )

    def reconcile(
        self,
        request: RecurringChargeRequest,
        *,
        worker_id: str | None = None,
    ) -> RecurringChargeRecord:
        """Alias for the scheduler; UNKNOWN/PENDING recovery always queries first."""

        worker = _require_worker(worker_id or f"billing-{uuid.uuid4()}")
        claim = self._claim(request, worker, force_query=True)
        if claim.action is None:
            return claim.record
        if claim.customer_ref is None or claim.lease_generation is None:
            raise RuntimeError("billing charge claim is incomplete")
        try:
            raw = self._gateway.query_charge(
                tenant_id=request.tenant_id,
                customer_ref=claim.customer_ref,
                billing_period=request.billing_period,
                idempotency_key=claim.record.idempotency_key,
                provider_ref=claim.record.provider_ref,
            )
        except Exception as exc:  # noqa: BLE001 - transport loss is an UNKNOWN result
            _log.warning("recurring billing provider result unknown (%s)", type(exc).__name__)
            raw = PaymentChargeResult(
                outcome=ChargeOutcome.UNKNOWN,
                decline_reason="provider_exception",
            )
        return self._complete(
            request,
            worker=worker,
            lease_generation=claim.lease_generation,
            result=_normalize_result(raw),
        )

    def get(
        self,
        *,
        tenant_id: str,
        billing_period: str,
        billing_revision: int,
    ) -> RecurringChargeRecord | None:
        """Tenant-scoped read for operator reconciliation and evidence."""

        tenant = _require_ref(tenant_id, "tenant_id", max_length=100)
        period = _require_period(billing_period)
        charge_id = charge_id_for(
            tenant_id=tenant,
            billing_period=period,
            billing_revision=billing_revision,
        )
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                "WHERE tenant_id=%s AND charge_id=%s",
                (tenant, charge_id),
            )
            row = cur.fetchone()
        return None if row is None else _record(row)

    def _check_before_send(
        self,
        request: RecurringChargeRequest,
        *,
        worker: str,
        claim: _Claim,
    ) -> RecurringChargeRecord | None:
        """Final dispatch admission ordered against subscription cancellation.

        Cancellation committed before this row lock prevents POST. Cancellation
        after this admission may race the network; its result MUST still settle
        and is flagged for explicit refund/credit review, never called NOT_SENT.
        """
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            lock_billing_tenant(cur, request.tenant_id)
            cur.execute(
                "SELECT state,revision,plan_ref,pg_customer_ref FROM billing_subscriptions "
                "WHERE tenant_id=%s FOR UPDATE",
                (request.tenant_id,),
            )
            subscription = cur.fetchone()
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                "WHERE tenant_id=%s AND charge_id=%s FOR UPDATE",
                (request.tenant_id, claim.record.charge_id),
            )
            row = cur.fetchone()
            if row is None:
                raise RuntimeError("billing charge intent disappeared")
            if (
                row["lease_owner"] != worker
                or row["lease_generation"] != claim.lease_generation
                or row["lease_expires_at"] <= _now()
                or row["status"] != ChargeLedgerStatus.PENDING.value
            ):
                return _record(row, in_flight=True)
            try:
                if subscription is None:
                    raise ChargeNotAdmissible("subscription_not_found")
                self._validate_subscription(cur, subscription, request)
                if subscription.get("pg_customer_ref") != claim.customer_ref:
                    raise ChargeNotAdmissible("billing_key_changed")
                try:
                    lifecycle_version = PostgresBillingPolicyStore.validate_period_admission(
                        cur,
                        tenant_id=request.tenant_id,
                        billing_period=request.billing_period,
                        billing_revision=request.billing_revision,
                    )
                except BillingPolicyError as exc:
                    raise ChargeNotAdmissible("billing_lifecycle_changed") from exc
            except ChargeNotAdmissible as exc:
                cur.execute(
                    "UPDATE billing_charges SET status='NOT_SENT', provider_reason=%s, "
                    "completed_at=now(),lease_owner=NULL,lease_expires_at=NULL,updated_at=now() "
                    "WHERE tenant_id=%s AND charge_id=%s RETURNING " + _SELECT_COLUMNS,
                    (str(exc), request.tenant_id, claim.record.charge_id),
                )
                return _record(cur.fetchone())
            cur.execute(
                "UPDATE billing_charges SET dispatch_lifecycle_version=%s "
                "WHERE tenant_id=%s AND charge_id=%s",
                (lifecycle_version, request.tenant_id, claim.record.charge_id),
            )
        return None

    def _claim(
        self,
        request: RecurringChargeRequest,
        worker: str,
        *,
        force_query: bool,
    ) -> _Claim:
        period = _require_period(request.billing_period)
        charge_id = charge_id_for(
            tenant_id=request.tenant_id,
            billing_period=period,
            billing_revision=request.billing_revision,
        )
        idem = idempotency_key_for(
            tenant_id=request.tenant_id,
            billing_period=period,
            billing_revision=request.billing_revision,
        )

        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT id::text AS subscription_id, state, revision, plan_ref, pg_customer_ref "
                "FROM billing_subscriptions WHERE tenant_id=%s FOR UPDATE",
                (request.tenant_id,),
            )
            subscription = cur.fetchone()
            if subscription is None:
                raise ChargeNotAdmissible("subscription_not_found")

            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                "WHERE tenant_id=%s AND charge_id=%s FOR UPDATE",
                (request.tenant_id, charge_id),
            )
            row = cur.fetchone()
            if row is None:
                if force_query:
                    raise ChargeNotAdmissible("charge_intent_not_found")
                try:
                    current = self._validate_subscription(cur, subscription, request)
                except ChargeNotAdmissible as exc:
                    # Keep a durable no-send record for a scheduler intent
                    # that raced with cancellation or a revision change.  It
                    # is an explicit local fact, not a provider decline.
                    cur.execute(
                        "INSERT INTO billing_charges "
                        "(charge_id,tenant_id,subscription_id,billing_period,billing_revision,"
                        "amount_ref,plan_ref,billable_stores,idempotency_key,status,"
                        "provider_reason,completed_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                        "'NOT_SENT',%s,now())",
                        (
                            charge_id,
                            request.tenant_id,
                            subscription["subscription_id"],
                            period,
                            request.billing_revision,
                            request.amount_ref,
                            request.plan_ref,
                            request.billable_stores,
                            idem,
                            str(exc),
                        ),
                    )
                    cur.execute(
                        f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                        "WHERE tenant_id=%s AND charge_id=%s",
                        (request.tenant_id, charge_id),
                    )
                    return _Claim(record=_record(cur.fetchone()), action=None)
                cur.execute(
                    "INSERT INTO billing_charges "
                    "(charge_id,tenant_id,subscription_id,billing_period,billing_revision,"
                    "amount_ref,plan_ref,billable_stores,idempotency_key,status) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'PENDING')",
                    (
                        charge_id,
                        request.tenant_id,
                        current["subscription_id"],
                        period,
                        request.billing_revision,
                        request.amount_ref,
                        request.plan_ref,
                        request.billable_stores,
                        idem,
                    ),
                )
                cur.execute(
                    f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                    "WHERE tenant_id=%s AND charge_id=%s FOR UPDATE",
                    (request.tenant_id, charge_id),
                )
                row = cur.fetchone()
            else:
                self._check_intent_identity(row, request)

            assert row is not None  # INSERT followed by SELECT or existing row
            record = _record(row)
            if record.status.terminal:
                return _Claim(record=record, action=None)

            lease_owner = row.get("lease_owner")
            lease_expires_at = row.get("lease_expires_at")
            if (
                lease_owner
                and lease_owner != worker
                and lease_expires_at is not None
                and lease_expires_at > _now()
            ):
                return _Claim(record=_record(row, in_flight=True), action=None)

            if (
                not force_query
                and row.get("retry_not_before") is not None
                and row["retry_not_before"] > _now()
            ):
                return _Claim(record=record, action=None)

            action = (
                "query"
                if force_query
                or record.status is ChargeLedgerStatus.UNKNOWN
                or row.get("started_at") is not None
                else "charge"
            )
            # Admission governs NEW money movement only. Queries must survive
            # cancellation, key revocation and revision changes after dispatch.
            # Toss queries by the stable order ID and never needs the old card key.
            current = subscription
            # The first intent is validated above.  A recovered intent must be
            # checked again so cancellation/revision changes stop a call that
            # had not yet left our process.
            try:
                if action == "charge":
                    current = self._validate_subscription(cur, subscription, request)
            except ChargeNotAdmissible as exc:
                cur.execute(
                    "UPDATE billing_charges SET status='NOT_SENT', provider_reason=%s, "
                    "completed_at=now(), lease_owner=NULL, lease_expires_at=NULL, "
                    "retry_not_before=NULL, updated_at=now() "
                    "WHERE tenant_id=%s AND charge_id=%s AND status IN ('PENDING','UNKNOWN')",
                    (str(exc), request.tenant_id, charge_id),
                )
                cur.execute(
                    f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                    "WHERE tenant_id=%s AND charge_id=%s",
                    (request.tenant_id, charge_id),
                )
                return _Claim(record=_record(cur.fetchone()), action=None)

            customer_ref = (current.get("pg_customer_ref") or "").strip()
            if not customer_ref and action == "charge":
                cur.execute(
                    "UPDATE billing_charges SET status='NOT_SENT', provider_reason=%s, "
                    "completed_at=now(), lease_owner=NULL, lease_expires_at=NULL, "
                    "retry_not_before=NULL, updated_at=now() "
                    "WHERE tenant_id=%s AND charge_id=%s AND status IN ('PENDING','UNKNOWN')",
                    (
                        "missing_customer_ref",
                        request.tenant_id,
                        charge_id,
                    ),
                )
                cur.execute(
                    f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                    "WHERE tenant_id=%s AND charge_id=%s",
                    (request.tenant_id, charge_id),
                )
                return _Claim(record=_record(cur.fetchone()), action=None)

            cur.execute(
                "UPDATE billing_charges SET lease_owner=%s, "
                "lease_expires_at=now() + make_interval(secs => %s), "
                "lease_generation=lease_generation + 1, started_at=COALESCE(started_at,now()), "
                "updated_at=now() WHERE tenant_id=%s AND charge_id=%s "
                "AND status IN ('PENDING','UNKNOWN') RETURNING lease_generation",
                (worker, self._lease_seconds, request.tenant_id, charge_id),
            )
            claimed = cur.fetchone()
            if claimed is None:  # pragma: no cover - row lock prevents a competing update
                cur.execute(
                    f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                    "WHERE tenant_id=%s AND charge_id=%s",
                    (request.tenant_id, charge_id),
                )
                return _Claim(record=_record(cur.fetchone()), action=None)
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                "WHERE tenant_id=%s AND charge_id=%s",
                (request.tenant_id, charge_id),
            )
            claimed_row = cur.fetchone()
            return _Claim(
                record=_record(claimed_row),
                action=action,
                lease_generation=int(claimed["lease_generation"]),
                customer_ref=customer_ref,
            )

    @staticmethod
    def _only_finished_method_replacements(
        cur: Any, *, tenant_id: str, approved_revision: int, current_revision: int
    ) -> bool:
        """True only when the ledger proves every revision after approval is a finished card change.

        The subscription revision rises on every operation, so a plain equality
        check also rejects a card replacement that happened after a period was
        approved. That strands the period: its approval is immutable, so it can
        never be re-approved at the new revision. A finished card replacement
        (success or decline) does not change the contract, the plan or the
        entitlement; the charge uses whichever billing key is current at claim time.
        Contract operations (register, cancel), an unfinished replacement and a
        revision increase that the ledger cannot account for stay blocked.
        """
        if current_revision <= approved_revision:
            return False
        cur.execute(
            "SELECT count(*) AS n FROM billing_subscription_operations "
            "WHERE tenant_id=%s AND revision>%s AND revision<=%s "
            "AND operation_kind='METHOD_REGISTER' AND status IN ('SUCCEEDED','DECLINED')",
            (tenant_id, approved_revision, current_revision),
        )
        row = cur.fetchone()
        return row is not None and int(row["n"]) == current_revision - approved_revision

    @classmethod
    def _validate_subscription(
        cls, cur: Any, subscription: Mapping[str, Any], request: RecurringChargeRequest
    ) -> Mapping[str, Any]:
        if str(subscription["state"]) != BillingState.ACTIVE.value:
            raise ChargeNotAdmissible("subscription_not_active")
        current_revision = int(subscription["revision"])
        if (
            current_revision != request.billing_revision
            and not cls._only_finished_method_replacements(
                cur,
                tenant_id=request.tenant_id,
                approved_revision=request.billing_revision,
                current_revision=current_revision,
            )
        ):
            raise ChargeNotAdmissible("billing_revision_changed")
        if (subscription.get("plan_ref") or "").strip() != request.plan_ref:
            raise ChargeNotAdmissible("plan_ref_changed")
        return subscription

    @staticmethod
    def _check_intent_identity(row: Mapping[str, Any], request: RecurringChargeRequest) -> None:
        if (
            str(row["amount_ref"]) != request.amount_ref
            or str(row["plan_ref"]) != request.plan_ref
            or int(row["billable_stores"]) != request.billable_stores
        ):
            raise ChargeIntentConflict(
                "tenant/period/revision charge intent already has different frozen inputs"
            )

    def _complete(
        self,
        request: RecurringChargeRequest,
        *,
        worker: str,
        lease_generation: int,
        result: PaymentChargeResult,
    ) -> RecurringChargeRecord:
        status = {
            ChargeOutcome.SUCCEEDED: ChargeLedgerStatus.SUCCEEDED.value,
            ChargeOutcome.DECLINED: ChargeLedgerStatus.DECLINED.value,
            ChargeOutcome.UNKNOWN: ChargeLedgerStatus.UNKNOWN.value,
        }[result.outcome]
        provider_ref = result.provider_ref
        reason = (
            None
            if result.outcome is ChargeOutcome.SUCCEEDED
            else _safe_reason(
                result.decline_reason,
                "declined" if result.outcome is ChargeOutcome.DECLINED else "provider_unknown",
            )
        )
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            if result.outcome is ChargeOutcome.SUCCEEDED:
                cur.execute(
                    "SELECT state,revision,plan_ref FROM billing_subscriptions "
                    "WHERE tenant_id=%s FOR UPDATE",
                    (request.tenant_id,),
                )
                subscription = cur.fetchone()
                try:
                    if subscription is None:
                        raise ChargeNotAdmissible("subscription_not_found")
                    self._validate_subscription(cur, subscription, request)
                except ChargeNotAdmissible:
                    # Preserve the actual collected money; never undo a local
                    # cancellation or silently claim a refund occurred.
                    reason = "late_success_subscription_changed"
            if result.outcome is ChargeOutcome.UNKNOWN:
                # A provider-side cancellation of an approved payment needs a human
                # refund/settlement review. Keep the first detection time and reason.
                provider_cancelled = reason == PROVIDER_PAYMENT_CANCELED_REASON
                cur.execute(
                    "UPDATE billing_charges SET status=%s, provider_ref=COALESCE(provider_ref,%s), "
                    "provider_reason=%s, retry_not_before=now() + make_interval(secs => %s), "
                    "adjustment_required=adjustment_required OR %s, "
                    "adjustment_reason=CASE WHEN %s THEN "
                    "COALESCE(adjustment_reason,%s) ELSE adjustment_reason END, "
                    "adjustment_detected_at=CASE WHEN %s THEN "
                    "COALESCE(adjustment_detected_at,now()) ELSE adjustment_detected_at END, "
                    "lease_owner=NULL, lease_expires_at=NULL, updated_at=now() "
                    "WHERE tenant_id=%s AND charge_id=%s AND status IN ('PENDING','UNKNOWN') "
                    "AND lease_owner=%s AND lease_generation=%s",
                    (
                        status,
                        provider_ref,
                        reason,
                        self._reconcile_delay_seconds,
                        provider_cancelled,
                        provider_cancelled,
                        _PROVIDER_PAYMENT_CANCELED_ADJUSTMENT,
                        provider_cancelled,
                        request.tenant_id,
                        charge_id_for(
                            tenant_id=request.tenant_id,
                            billing_period=request.billing_period,
                            billing_revision=request.billing_revision,
                        ),
                        worker,
                        lease_generation,
                    ),
                )
            else:
                cur.execute(
                    "UPDATE billing_charges SET status=%s, provider_ref=%s, provider_reason=%s, "
                    "completed_at=now(), retry_not_before=NULL, lease_owner=NULL, "
                    "lease_expires_at=NULL, updated_at=now() "
                    "WHERE tenant_id=%s AND charge_id=%s AND status IN ('PENDING','UNKNOWN') "
                    "AND lease_owner=%s AND lease_generation=%s",
                    (
                        status,
                        provider_ref,
                        reason,
                        request.tenant_id,
                        charge_id_for(
                            tenant_id=request.tenant_id,
                            billing_period=request.billing_period,
                            billing_revision=request.billing_revision,
                        ),
                        worker,
                        lease_generation,
                    ),
                )
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM billing_charges "
                "WHERE tenant_id=%s AND charge_id=%s",
                (
                    request.tenant_id,
                    charge_id_for(
                        tenant_id=request.tenant_id,
                        billing_period=request.billing_period,
                        billing_revision=request.billing_revision,
                    ),
                ),
            )
            row = cur.fetchone()
        return _record(row)


def _now() -> datetime:
    """The database is authoritative for lease timestamps; this is only a guard."""

    # ``datetime.now`` is intentionally not used for a persisted decision.  The
    # local comparison is only reached with a DB timestamp and both are UTC in
    # psycopg deployments.  Returning a timezone-aware value avoids naive/aware
    # comparisons in unit fakes.
    from datetime import UTC

    return datetime.now(UTC)
