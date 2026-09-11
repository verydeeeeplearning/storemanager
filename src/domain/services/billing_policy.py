"""Deterministic commercial billing policy and period snapshots (PLAN_66 BIL-04).

This module owns the part of recurring billing that must be decided before a
provider is called: which contract revision applies to a period, which stores
were billable at that period's boundaries, and which policy references travel
with the charge evidence.  It deliberately does not contain a production
price, tax rate, invoice rule, grace duration, refund rule, or credit amount.
Those values are supplied by the policy owner as explicit references (and an
optional configured minor-unit price).

The output is a frozen, reproducible input for BIL-03.  A later change to the
live store roster or policy cannot rewrite an already-created period input.
Provider collection, refunds, credits, invoice issuance, and tax calculation
remain outside this module.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

_TEXT_PATTERN = re.compile(r"^[^\x00\r\n]{1,300}$")
_PERIOD_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class BillingPolicyError(ValueError):
    """Base error for invalid or incomplete commercial policy input."""


class BillingPolicyIncomplete(BillingPolicyError):
    """The policy is intentionally incomplete for the requested calculation."""


class BillingPolicyConflict(BillingPolicyError):
    """A durable policy/snapshot identity already has different contents."""


class BillingLifecycleError(BillingPolicyError):
    """Store lifecycle events cannot form a deterministic interval."""


class StoreCountBasis(StrEnum):
    """Point-in-time or overlap rule used to count billable stores."""

    ACTIVE_AT_PERIOD_START = "active_at_period_start"
    ACTIVE_AT_PERIOD_END = "active_at_period_end"
    ACTIVE_ANYTIME = "active_anytime"


class LifecycleEffect(StrEnum):
    """Contract effect of a closure or termination boundary.

    The values describe policy; they do not trigger a refund or credit.  Such
    adjustments need a separate, reviewed provider/accounting contract.
    """

    STOP_AT_EFFECTIVE = "stop_at_effective"
    BILL_THROUGH_PERIOD = "bill_through_period"
    PRORATE_FROM_EFFECTIVE = "prorate_from_effective"
    CREDIT_NEXT_PERIOD = "credit_next_period"


class StoreEventKind(StrEnum):
    """Append-only lifecycle event used to derive an interval."""

    OPENED = "opened"
    CLOSED = "closed"
    TERMINATED = "terminated"


def _text(value: Any, name: str, *, maximum: int = 300) -> str:
    if not isinstance(value, str):
        raise BillingPolicyError(f"{name} must be a string")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > maximum or not _TEXT_PATTERN.fullmatch(cleaned):
        raise BillingPolicyError(f"{name} is invalid")
    return cleaned


def _aware(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise BillingPolicyError(f"{name} must be timezone-aware")
    return value.astimezone(UTC)


def _basis(value: StoreCountBasis | str) -> StoreCountBasis:
    try:
        return value if isinstance(value, StoreCountBasis) else StoreCountBasis(value)
    except (TypeError, ValueError) as exc:
        raise BillingPolicyError("store_count_basis is invalid") from exc


def _effect(value: LifecycleEffect | str, name: str) -> LifecycleEffect:
    try:
        return value if isinstance(value, LifecycleEffect) else LifecycleEffect(value)
    except (TypeError, ValueError) as exc:
        raise BillingPolicyError(f"{name} is invalid") from exc


@dataclass(frozen=True)
class BillingPolicy:
    """One explicit, versioned contract policy.

    ``unit_price_minor`` is optional by design.  A production policy may keep
    the amount entirely behind ``price_ref`` until FIN/PM approves a numeric
    price.  A period snapshot can still be produced for count and reference
    reconciliation, but ``subtotal_minor`` stays ``None`` in that case.
    """

    tenant_id: str
    policy_ref: str
    policy_revision: int
    effective_from: datetime
    effective_to: datetime | None
    plan_ref: str
    price_ref: str
    tax_policy_ref: str
    invoice_policy_ref: str
    grace_policy_ref: str
    refund_policy_ref: str
    credit_policy_ref: str
    store_count_basis: StoreCountBasis | str
    closure_effect: LifecycleEffect | str
    termination_effect: LifecycleEffect | str
    billing_cycle: str
    unit_price_minor: int | None = None
    currency: str | None = None

    def __post_init__(self) -> None:
        for value, name in (
            (self.tenant_id, "tenant_id"),
            (self.policy_ref, "policy_ref"),
            (self.plan_ref, "plan_ref"),
            (self.price_ref, "price_ref"),
            (self.tax_policy_ref, "tax_policy_ref"),
            (self.invoice_policy_ref, "invoice_policy_ref"),
            (self.grace_policy_ref, "grace_policy_ref"),
            (self.refund_policy_ref, "refund_policy_ref"),
            (self.credit_policy_ref, "credit_policy_ref"),
            (self.billing_cycle, "billing_cycle"),
        ):
            _text(value, name)
        if type(self.policy_revision) is not int or self.policy_revision < 1:
            raise BillingPolicyError("policy_revision must be a positive integer")
        start = _aware(self.effective_from, "effective_from")
        object.__setattr__(self, "effective_from", start)
        if self.effective_to is not None:
            end = _aware(self.effective_to, "effective_to")
            object.__setattr__(self, "effective_to", end)
            if end <= start:
                raise BillingPolicyError("effective_to must follow effective_from")
        if type(self.unit_price_minor) is not int or self.unit_price_minor < 0:
            if self.unit_price_minor is not None:
                raise BillingPolicyError("unit_price_minor must be a non-negative integer")
        if self.currency is not None:
            currency = _text(self.currency, "currency", maximum=3).upper()
            if not _CURRENCY_PATTERN.fullmatch(currency):
                raise BillingPolicyError("currency must be an ISO-4217-like uppercase code")
            object.__setattr__(self, "currency", currency)
        if self.unit_price_minor is not None and self.currency is None:
            raise BillingPolicyIncomplete("numeric unit price requires an explicit currency")
        object.__setattr__(self, "store_count_basis", _basis(self.store_count_basis))
        object.__setattr__(self, "closure_effect", _effect(self.closure_effect, "closure_effect"))
        object.__setattr__(
            self,
            "termination_effect",
            _effect(self.termination_effect, "termination_effect"),
        )

    @property
    def price_configured(self) -> bool:
        """Whether a numeric price is available for a subtotal calculation."""

        return self.unit_price_minor is not None

    @property
    def price_policy_ref(self) -> str:
        """Readable alias used by policy/admin surfaces."""

        return self.price_ref

    @property
    def tax_ref(self) -> str:
        return self.tax_policy_ref

    @property
    def invoice_ref(self) -> str:
        return self.invoice_policy_ref

    @property
    def grace_ref(self) -> str:
        return self.grace_policy_ref

    @property
    def refund_ref(self) -> str:
        return self.refund_policy_ref

    @property
    def credit_ref(self) -> str:
        return self.credit_policy_ref

    def applies_to(self, window: BillingPeriodWindow) -> bool:
        """Return whether this revision covers the complete period window."""

        return self.effective_from <= window.starts_at and (
            self.effective_to is None or self.effective_to >= window.ends_at
        )

    def canonical_dict(self) -> dict[str, Any]:
        """Stable, non-secret policy representation for hashing and storage."""

        basis = _basis(self.store_count_basis)
        closure = _effect(self.closure_effect, "closure_effect")
        termination = _effect(self.termination_effect, "termination_effect")
        return {
            "billing_cycle": self.billing_cycle,
            "closure_effect": closure.value,
            "credit_policy_ref": self.credit_policy_ref,
            "currency": self.currency,
            "effective_from": self.effective_from.isoformat(),
            "effective_to": self.effective_to.isoformat() if self.effective_to else None,
            "grace_policy_ref": self.grace_policy_ref,
            "invoice_policy_ref": self.invoice_policy_ref,
            "plan_ref": self.plan_ref,
            "policy_ref": self.policy_ref,
            "policy_revision": self.policy_revision,
            "price_ref": self.price_ref,
            "refund_policy_ref": self.refund_policy_ref,
            "store_count_basis": basis.value,
            "tax_policy_ref": self.tax_policy_ref,
            "tenant_id": self.tenant_id,
            "termination_effect": termination.value,
            "unit_price_minor": self.unit_price_minor,
        }

    @property
    def policy_hash(self) -> str:
        return _sha256(self.canonical_dict())


@dataclass(frozen=True)
class BillingPeriodWindow:
    """A caller-supplied period boundary; no host timezone is guessed."""

    billing_period: str
    starts_at: datetime
    ends_at: datetime

    def __post_init__(self) -> None:
        period = _text(self.billing_period, "billing_period", maximum=7)
        if not _PERIOD_PATTERN.fullmatch(period):
            raise BillingPolicyError("billing_period must be YYYY-MM")
        start = _aware(self.starts_at, "starts_at")
        end = _aware(self.ends_at, "ends_at")
        object.__setattr__(self, "starts_at", start)
        object.__setattr__(self, "ends_at", end)
        if end <= start:
            raise BillingPolicyError("ends_at must follow starts_at")
        object.__setattr__(self, "billing_period", period)

    @classmethod
    def monthly(cls, billing_period: str, *, tzinfo: Any = UTC) -> BillingPeriodWindow:
        """Construct a calendar-month window only with an explicit timezone."""

        period = _text(billing_period, "billing_period", maximum=7)
        match = _PERIOD_PATTERN.fullmatch(period)
        if match is None:
            raise BillingPolicyError("billing_period must be YYYY-MM")
        year, month = (int(part) for part in period.split("-"))
        if month == 12:
            next_month = datetime(year + 1, 1, 1, tzinfo=tzinfo)
        else:
            next_month = datetime(year, month + 1, 1, tzinfo=tzinfo)
        return cls(period, datetime(year, month, 1, tzinfo=tzinfo), next_month)


@dataclass(frozen=True)
class BillingStoreInterval:
    """One immutable billability interval derived from lifecycle events."""

    store_id: str
    active_from: datetime
    active_to: datetime | None = None
    ended_by: StoreEventKind | str | None = None

    def __post_init__(self) -> None:
        _text(self.store_id, "store_id", maximum=100)
        start = _aware(self.active_from, "active_from")
        object.__setattr__(self, "active_from", start)
        if self.active_to is not None:
            end = _aware(self.active_to, "active_to")
            object.__setattr__(self, "active_to", end)
            if end <= start:
                raise BillingLifecycleError("active_to must follow active_from")
        if self.ended_by is not None:
            try:
                ended_by = (
                    self.ended_by
                    if isinstance(self.ended_by, StoreEventKind)
                    else StoreEventKind(self.ended_by)
                )
            except (TypeError, ValueError) as exc:
                raise BillingLifecycleError("ended_by is invalid") from exc
            if self.active_to is None:
                raise BillingLifecycleError("ended_by requires active_to")
            object.__setattr__(self, "ended_by", ended_by)

    def overlaps(self, window: BillingPeriodWindow) -> bool:
        return self.active_from < window.ends_at and (
            self.active_to is None or self.active_to > window.starts_at
        )

    def active_at_start(self, window: BillingPeriodWindow) -> bool:
        return self.active_from <= window.starts_at and (
            self.active_to is None or self.active_to > window.starts_at
        )

    def active_at_end(self, window: BillingPeriodWindow) -> bool:
        # ``ends_at`` is exclusive; an interval ending exactly at the boundary
        # was active during the final instant of the period.
        return self.active_from < window.ends_at and (
            self.active_to is None or self.active_to >= window.ends_at
        )

    def overlap_seconds(self, window: BillingPeriodWindow) -> Decimal:
        if not self.overlaps(window):
            return Decimal(0)
        start = max(self.active_from, window.starts_at)
        end = min(self.active_to or window.ends_at, window.ends_at)
        return Decimal(str((end - start).total_seconds()))


@dataclass(frozen=True)
class BillingStoreEvent:
    """Append-only store lifecycle fact used to build intervals."""

    store_id: str
    kind: StoreEventKind | str
    effective_at: datetime
    event_ref: str

    def __post_init__(self) -> None:
        _text(self.store_id, "store_id", maximum=100)
        _text(self.event_ref, "event_ref", maximum=300)
        object.__setattr__(self, "effective_at", _aware(self.effective_at, "effective_at"))
        try:
            kind = self.kind if isinstance(self.kind, StoreEventKind) else StoreEventKind(self.kind)
        except (TypeError, ValueError) as exc:
            raise BillingLifecycleError("store event kind is invalid") from exc
        object.__setattr__(self, "kind", kind)


def intervals_from_events(events: Iterable[BillingStoreEvent]) -> tuple[BillingStoreInterval, ...]:
    """Fold append-only events into non-overlapping store intervals.

    Ambiguous same-timestamp transitions and close/terminate-without-open are
    rejected.  A malformed lifecycle must not silently change the billable
    count.
    """

    grouped: dict[str, list[BillingStoreEvent]] = defaultdict(list)
    for event in events:
        grouped[event.store_id].append(event)
    intervals: list[BillingStoreInterval] = []
    for store_id, store_events in grouped.items():
        ordered = sorted(store_events, key=lambda event: (event.effective_at, event.event_ref))
        active_from: datetime | None = None
        previous_at: datetime | None = None
        for event in ordered:
            if previous_at is not None and event.effective_at == previous_at:
                raise BillingLifecycleError("store lifecycle has same-time transitions")
            previous_at = event.effective_at
            if event.kind is StoreEventKind.OPENED:
                if active_from is not None:
                    raise BillingLifecycleError(f"store {store_id} opened while already active")
                active_from = event.effective_at
                continue
            if active_from is None:
                raise BillingLifecycleError(f"store {store_id} ended before it opened")
            intervals.append(
                BillingStoreInterval(
                    store_id=store_id,
                    active_from=active_from,
                    active_to=event.effective_at,
                    ended_by=event.kind,
                )
            )
            active_from = None
        if active_from is not None:
            intervals.append(BillingStoreInterval(store_id=store_id, active_from=active_from))
    return tuple(sorted(intervals, key=lambda interval: (interval.store_id, interval.active_from)))


@dataclass(frozen=True)
class BillingPeriodChargeInput:
    """Frozen period snapshot suitable for constructing a BIL-03 request."""

    tenant_id: str
    billing_period: str
    billing_revision: int
    policy_ref: str
    policy_revision: int
    policy_hash: str
    period_start: datetime
    period_end: datetime
    billable_store_ids: tuple[str, ...]
    billable_stores: int
    amount_ref: str
    plan_ref: str
    price_ref: str
    tax_policy_ref: str
    invoice_policy_ref: str
    grace_policy_ref: str
    refund_policy_ref: str
    credit_policy_ref: str
    store_count_basis: StoreCountBasis
    closure_effect: LifecycleEffect
    termination_effect: LifecycleEffect
    billing_cycle: str
    unit_price_minor: int | None = None
    currency: str | None = None
    prorated_store_days: Decimal | None = None
    subtotal_minor: int | None = None
    snapshot_hash: str = ""

    def __post_init__(self) -> None:
        _text(self.tenant_id, "tenant_id", maximum=100)
        _text(self.billing_period, "billing_period", maximum=7)
        if not _PERIOD_PATTERN.fullmatch(self.billing_period):
            raise BillingPolicyError("billing_period must be YYYY-MM")
        if type(self.billing_revision) is not int or self.billing_revision < 0:
            raise BillingPolicyError("billing_revision must be a non-negative integer")
        _text(self.policy_ref, "policy_ref")
        if type(self.policy_revision) is not int or self.policy_revision < 1:
            raise BillingPolicyError("policy_revision must be a positive integer")
        if not _SHA256_PATTERN.fullmatch(self.policy_hash):
            raise BillingPolicyError("policy_hash must be lowercase sha256")
        object.__setattr__(self, "period_start", _aware(self.period_start, "period_start"))
        object.__setattr__(self, "period_end", _aware(self.period_end, "period_end"))
        if self.period_end <= self.period_start:
            raise BillingPolicyError("period_end must follow period_start")
        ids = tuple(sorted(set(self.billable_store_ids)))
        if tuple(self.billable_store_ids) != ids:
            raise BillingPolicyError("billable_store_ids must be unique and sorted")
        for store_id in ids:
            _text(store_id, "store_id", maximum=100)
        if self.billable_stores != len(ids):
            raise BillingPolicyError("billable_stores must match billable_store_ids")
        _text(self.amount_ref, "amount_ref")
        _text(self.plan_ref, "plan_ref")
        for value, name in (
            (self.price_ref, "price_ref"),
            (self.tax_policy_ref, "tax_policy_ref"),
            (self.invoice_policy_ref, "invoice_policy_ref"),
            (self.grace_policy_ref, "grace_policy_ref"),
            (self.refund_policy_ref, "refund_policy_ref"),
            (self.credit_policy_ref, "credit_policy_ref"),
            (self.billing_cycle, "billing_cycle"),
        ):
            _text(value, name)
        if type(self.unit_price_minor) is not int or self.unit_price_minor < 0:
            if self.unit_price_minor is not None:
                raise BillingPolicyError("unit_price_minor must be a non-negative integer")
        if self.unit_price_minor is not None and self.currency is None:
            raise BillingPolicyIncomplete("numeric unit price requires an explicit currency")
        if self.currency is not None and not _CURRENCY_PATTERN.fullmatch(self.currency):
            raise BillingPolicyError("currency is invalid")
        if self.prorated_store_days is not None and self.prorated_store_days < 0:
            raise BillingPolicyError("prorated_store_days must be non-negative")
        if self.subtotal_minor is not None and self.subtotal_minor < 0:
            raise BillingPolicyError("subtotal_minor must be non-negative")
        if not _SHA256_PATTERN.fullmatch(self.snapshot_hash):
            raise BillingPolicyError("snapshot_hash must be lowercase sha256")
        object.__setattr__(self, "store_count_basis", _basis(self.store_count_basis))
        object.__setattr__(self, "closure_effect", _effect(self.closure_effect, "closure_effect"))
        object.__setattr__(
            self,
            "termination_effect",
            _effect(self.termination_effect, "termination_effect"),
        )

    @property
    def price_policy_ref(self) -> str:
        return self.price_ref

    @property
    def tax_ref(self) -> str:
        return self.tax_policy_ref

    @property
    def invoice_ref(self) -> str:
        return self.invoice_policy_ref

    @property
    def grace_ref(self) -> str:
        return self.grace_policy_ref

    @property
    def refund_ref(self) -> str:
        return self.refund_policy_ref

    @property
    def credit_ref(self) -> str:
        return self.credit_policy_ref

    def to_recurring_charge_kwargs(self) -> dict[str, Any]:
        """Return only the fields accepted by the BIL-03 charge request."""

        return {
            "tenant_id": self.tenant_id,
            "billing_period": self.billing_period,
            "billing_revision": self.billing_revision,
            "amount_ref": self.amount_ref,
            "plan_ref": self.plan_ref,
            "billable_stores": self.billable_stores,
        }

    def canonical_dict(self) -> dict[str, Any]:
        basis = _basis(self.store_count_basis)
        closure = _effect(self.closure_effect, "closure_effect")
        termination = _effect(self.termination_effect, "termination_effect")
        return {
            "amount_ref": self.amount_ref,
            "billable_store_ids": list(self.billable_store_ids),
            "billable_stores": self.billable_stores,
            "billing_cycle": self.billing_cycle,
            "billing_period": self.billing_period,
            "billing_revision": self.billing_revision,
            "closure_effect": closure.value,
            "credit_policy_ref": self.credit_policy_ref,
            "currency": self.currency,
            "grace_policy_ref": self.grace_policy_ref,
            "invoice_policy_ref": self.invoice_policy_ref,
            "period_end": self.period_end.isoformat(),
            "period_start": self.period_start.isoformat(),
            "plan_ref": self.plan_ref,
            "policy_hash": self.policy_hash,
            "policy_ref": self.policy_ref,
            "policy_revision": self.policy_revision,
            "price_ref": self.price_ref,
            "refund_policy_ref": self.refund_policy_ref,
            "store_count_basis": basis.value,
            "subtotal_minor": self.subtotal_minor,
            "tax_policy_ref": self.tax_policy_ref,
            "tenant_id": self.tenant_id,
            "termination_effect": termination.value,
            "unit_price_minor": self.unit_price_minor,
            "prorated_store_days": (
                str(self.prorated_store_days) if self.prorated_store_days is not None else None
            ),
        }


def _sha256(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _eligible_intervals(
    policy: BillingPolicy,
    window: BillingPeriodWindow,
    intervals: Iterable[BillingStoreInterval],
) -> tuple[BillingStoreInterval, ...]:
    candidates = tuple(intervals)
    basis = _basis(policy.store_count_basis)
    if basis is StoreCountBasis.ACTIVE_AT_PERIOD_START:
        selected = tuple(interval for interval in candidates if interval.active_at_start(window))
    elif basis is StoreCountBasis.ACTIVE_AT_PERIOD_END:
        selected = tuple(interval for interval in candidates if interval.active_at_end(window))
    else:
        selected = tuple(interval for interval in candidates if interval.overlaps(window))
    # One store can have multiple historical intervals.  A period count is a
    # store count, never an interval count.
    unique: dict[str, BillingStoreInterval] = {}
    for interval in selected:
        unique.setdefault(interval.store_id, interval)
    return tuple(unique[key] for key in sorted(unique))


def calculate_period_charge_input(
    policy: BillingPolicy,
    window: BillingPeriodWindow,
    intervals: Iterable[BillingStoreInterval],
    *,
    billing_revision: int,
) -> BillingPeriodChargeInput:
    """Freeze a deterministic period snapshot from policy + lifecycle facts."""

    basis = _basis(policy.store_count_basis)
    closure = _effect(policy.closure_effect, "closure_effect")
    termination = _effect(policy.termination_effect, "termination_effect")
    if not policy.applies_to(window):
        raise BillingPolicyIncomplete(
            "one policy revision must cover the complete billing period; split at an effective date"
        )
    if type(billing_revision) is not int or billing_revision < 0:
        raise BillingPolicyError("billing_revision must be a non-negative integer")
    selected = _eligible_intervals(policy, window, intervals)
    store_ids = tuple(sorted({interval.store_id for interval in selected}))
    prorated_store_days: Decimal | None = None
    if closure is LifecycleEffect.PRORATE_FROM_EFFECTIVE or (
        termination is LifecycleEffect.PRORATE_FROM_EFFECTIVE
    ):
        prorated_store_days = sum(
            (interval.overlap_seconds(window) / Decimal(86400) for interval in selected),
            Decimal(0),
        )
    # Numeric price is only applied to an integer store count.  Proration and
    # tax rounding have no policy contract yet, so the amount remains opaque.
    subtotal_minor: int | None = None
    if policy.unit_price_minor is not None and prorated_store_days is None:
        subtotal_minor = policy.unit_price_minor * len(store_ids)
    amount_payload = {
        "billing_period": window.billing_period,
        "billing_revision": billing_revision,
        "policy_hash": policy.policy_hash,
        "policy_revision": policy.policy_revision,
        "prorated_store_days": str(prorated_store_days)
        if prorated_store_days is not None
        else None,
        "store_ids": list(store_ids),
    }
    amount_ref = f"billing-policy:{_sha256(amount_payload)}"
    snapshot_payload = {
        **amount_payload,
        "amount_ref": amount_ref,
        "period_end": window.ends_at.isoformat(),
        "period_start": window.starts_at.isoformat(),
        "price_ref": policy.price_ref,
        "subtotal_minor": subtotal_minor,
        "tax_policy_ref": policy.tax_policy_ref,
        "invoice_policy_ref": policy.invoice_policy_ref,
        "grace_policy_ref": policy.grace_policy_ref,
        "refund_policy_ref": policy.refund_policy_ref,
        "credit_policy_ref": policy.credit_policy_ref,
        "store_count_basis": basis.value,
        "closure_effect": closure.value,
        "termination_effect": termination.value,
    }
    snapshot_hash = _sha256(snapshot_payload)
    return BillingPeriodChargeInput(
        tenant_id=policy.tenant_id,
        billing_period=window.billing_period,
        billing_revision=billing_revision,
        policy_ref=policy.policy_ref,
        policy_revision=policy.policy_revision,
        policy_hash=policy.policy_hash,
        period_start=window.starts_at,
        period_end=window.ends_at,
        billable_store_ids=store_ids,
        billable_stores=len(store_ids),
        amount_ref=amount_ref,
        plan_ref=policy.plan_ref,
        price_ref=policy.price_ref,
        tax_policy_ref=policy.tax_policy_ref,
        invoice_policy_ref=policy.invoice_policy_ref,
        grace_policy_ref=policy.grace_policy_ref,
        refund_policy_ref=policy.refund_policy_ref,
        credit_policy_ref=policy.credit_policy_ref,
        store_count_basis=basis,
        closure_effect=closure,
        termination_effect=termination,
        billing_cycle=policy.billing_cycle,
        unit_price_minor=policy.unit_price_minor,
        currency=policy.currency,
        prorated_store_days=prorated_store_days,
        subtotal_minor=subtotal_minor,
        snapshot_hash=snapshot_hash,
    )


# Short name for callers that treat the result as a period calculation.
calculate_period_charge = calculate_period_charge_input


__all__ = [
    "BillingLifecycleError",
    "BillingPeriodChargeInput",
    "BillingPeriodWindow",
    "BillingPolicy",
    "BillingPolicyConflict",
    "BillingPolicyError",
    "BillingPolicyIncomplete",
    "BillingStoreEvent",
    "BillingStoreInterval",
    "LifecycleEffect",
    "StoreCountBasis",
    "StoreEventKind",
    "calculate_period_charge",
    "calculate_period_charge_input",
    "intervals_from_events",
]
