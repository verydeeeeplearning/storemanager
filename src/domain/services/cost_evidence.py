"""BUD-03 cost evidence and contract-level cost table rules.

The model budget is an operational estimate.  A provider invoice, a customer
subscription charge, and onboarding/support time are different evidence
streams and must remain different in the resulting report.  This module only
normalizes immutable, versioned references and performs arithmetic when the
source amounts are actually known.  It never supplies a price, tax rate,
labor rate, or allocation rule by itself.

The module is intentionally pure: persistence, authorization, and provider
transport belong to the infrastructure boundary.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

_TEXT_PATTERN = re.compile(r"^[^\x00\r\n]{1,300}$")
_PERIOD_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class CostEvidenceValidationError(ValueError):
    """An evidence or allocation input is incomplete or inconsistent."""


class CostEvidenceKind(StrEnum):
    """The economic meaning of one source record."""

    MODEL_BUDGET_ESTIMATE = "model_budget_estimate"
    PROVIDER_INVOICE = "provider_invoice"
    SUBSCRIPTION_CHARGE = "subscription_charge"
    ONBOARDING_LABOR = "onboarding_labor"
    SUPPORT_LABOR = "support_labor"
    CONTRIBUTION_MARGIN = "contribution_margin"


class CostEvidenceBasis(StrEnum):
    """How an amount was obtained; it is not a confidence score."""

    ESTIMATE = "estimate"
    MEASURED = "measured"
    INVOICED = "invoiced"
    CHARGED = "charged"
    DECLARED = "declared"


class CostAllocationBasis(StrEnum):
    """Explicitly recorded allocation driver."""

    EXPLICIT = "explicit"
    STORE_COUNT = "store_count"
    MODEL_USAGE = "model_usage"
    SUPPORT_MINUTES = "support_minutes"


class CostVarianceStatus(StrEnum):
    """Variance state that preserves an unavailable amount as unavailable."""

    UNAVAILABLE = "unavailable"
    MATCHED = "matched"
    OVER_ESTIMATE = "over_estimate"
    UNDER_ESTIMATE = "under_estimate"


def _text(value: Any, name: str, *, maximum: int = 300) -> str:
    if not isinstance(value, str):
        raise CostEvidenceValidationError(f"{name} must be a string")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > maximum or not _TEXT_PATTERN.fullmatch(cleaned):
        raise CostEvidenceValidationError(f"{name} is invalid")
    return cleaned


def _period(value: Any) -> str:
    period = _text(value, "period", maximum=7)
    if not _PERIOD_PATTERN.fullmatch(period):
        raise CostEvidenceValidationError("period must be YYYY-MM")
    return period


def _version(value: Any, name: str) -> int:
    if type(value) is not int or value < 1:
        raise CostEvidenceValidationError(f"{name} must be a positive integer")
    return value


def _enum(value: Any, enum_type: type[StrEnum], name: str) -> StrEnum:
    try:
        return value if isinstance(value, enum_type) else enum_type(value)
    except (TypeError, ValueError) as exc:
        raise CostEvidenceValidationError(f"{name} is invalid") from exc


def _amount(value: Any, name: str, *, signed: bool = False) -> int | None:
    if value is None:
        return None
    if type(value) is not int or (value < 0 and not signed):
        qualifier = "" if signed else "non-negative "
        raise CostEvidenceValidationError(f"{name} must be a {qualifier}integer or None")
    return value


def _currency(value: Any, *, amount: int | None) -> str | None:
    if value is None:
        if amount is not None:
            raise CostEvidenceValidationError("currency is required when amount is known")
        return None
    if not isinstance(value, str):
        raise CostEvidenceValidationError("currency is invalid")
    normalized = value.strip().upper()
    if not _CURRENCY_PATTERN.fullmatch(normalized):
        raise CostEvidenceValidationError("currency must be an uppercase 3-letter code")
    if amount is None:
        raise CostEvidenceValidationError("currency cannot be supplied for an unknown amount")
    return normalized


def _quantity(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise CostEvidenceValidationError("quantity is invalid")
    try:
        quantity = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise CostEvidenceValidationError("quantity is invalid") from exc
    if not quantity.is_finite() or quantity < 0:
        raise CostEvidenceValidationError("quantity must be finite and non-negative")
    return quantity


def _aware(value: Any, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise CostEvidenceValidationError(f"{name} must be timezone-aware")
    return value.astimezone(UTC)


def _sha256(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _enum_value(value: StrEnum | str) -> str:
    return value.value if isinstance(value, StrEnum) else str(value)


@dataclass(frozen=True)
class CostEvidence:
    """One immutable, tenant-scoped source amount or measured quantity.

    ``contract_ref=None`` means the evidence is shared at tenant/platform
    scope and must be allocated explicitly before it contributes to a specific
    contract.  ``amount_minor=None`` is deliberate unknown evidence; it is
    never converted to zero.
    """

    tenant_id: str
    period: str
    evidence_ref: str
    evidence_version: int
    kind: CostEvidenceKind | str
    basis: CostEvidenceBasis | str
    source_ref: str
    source_version: str
    amount_minor: int | None = None
    currency: str | None = None
    contract_ref: str | None = None
    quantity: Decimal | int | str | None = None
    quantity_unit: str | None = None
    captured_at: datetime | None = None

    def __post_init__(self) -> None:
        _text(self.tenant_id, "tenant_id")
        object.__setattr__(self, "period", _period(self.period))
        _text(self.evidence_ref, "evidence_ref")
        object.__setattr__(
            self,
            "evidence_version",
            _version(self.evidence_version, "evidence_version"),
        )
        object.__setattr__(self, "kind", _enum(self.kind, CostEvidenceKind, "kind"))
        object.__setattr__(self, "basis", _enum(self.basis, CostEvidenceBasis, "basis"))
        _text(self.source_ref, "source_ref")
        _text(self.source_version, "source_version", maximum=100)
        amount = _amount(
            self.amount_minor,
            "amount_minor",
            signed=self.kind is CostEvidenceKind.CONTRIBUTION_MARGIN,
        )
        object.__setattr__(self, "amount_minor", amount)
        object.__setattr__(self, "currency", _currency(self.currency, amount=amount))
        if self.contract_ref is not None:
            _text(self.contract_ref, "contract_ref", maximum=200)
        quantity = _quantity(self.quantity)
        object.__setattr__(self, "quantity", quantity)
        if self.quantity_unit is not None:
            _text(self.quantity_unit, "quantity_unit", maximum=50)
        if (quantity is None) != (self.quantity_unit is None):
            raise CostEvidenceValidationError(
                "quantity_unit is required when quantity is supplied, and vice versa"
            )
        if self.captured_at is not None:
            object.__setattr__(self, "captured_at", _aware(self.captured_at, "captured_at"))

    @property
    def identity(self) -> tuple[str, int]:
        return self.evidence_ref, self.evidence_version

    @property
    def source_trace(self) -> tuple[str, str]:
        return self.source_ref, self.source_version

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "amount_minor": self.amount_minor,
            "basis": _enum_value(self.basis),
            "captured_at": self.captured_at.isoformat() if self.captured_at else None,
            "contract_ref": self.contract_ref,
            "currency": self.currency,
            "evidence_ref": self.evidence_ref,
            "evidence_version": self.evidence_version,
            "kind": _enum_value(self.kind),
            "period": self.period,
            "quantity": str(self.quantity) if self.quantity is not None else None,
            "quantity_unit": self.quantity_unit,
            "source_ref": self.source_ref,
            "source_version": self.source_version,
            "tenant_id": self.tenant_id,
        }

    @property
    def evidence_hash(self) -> str:
        return _sha256(self.canonical_dict())


@dataclass(frozen=True)
class CostAllocation:
    """An immutable portion of shared evidence assigned to one contract."""

    tenant_id: str
    period: str
    allocation_ref: str
    allocation_version: int
    source_evidence_ref: str
    source_evidence_version: int
    target_contract_ref: str
    basis: CostAllocationBasis | str
    allocation_key_ref: str
    allocated_amount_minor: int | None = None
    currency: str | None = None
    allocated_at: datetime | None = None

    def __post_init__(self) -> None:
        _text(self.tenant_id, "tenant_id")
        object.__setattr__(self, "period", _period(self.period))
        _text(self.allocation_ref, "allocation_ref")
        object.__setattr__(
            self,
            "allocation_version",
            _version(self.allocation_version, "allocation_version"),
        )
        _text(self.source_evidence_ref, "source_evidence_ref")
        object.__setattr__(
            self,
            "source_evidence_version",
            _version(self.source_evidence_version, "source_evidence_version"),
        )
        _text(self.target_contract_ref, "target_contract_ref", maximum=200)
        object.__setattr__(self, "basis", _enum(self.basis, CostAllocationBasis, "basis"))
        _text(self.allocation_key_ref, "allocation_key_ref")
        amount = _amount(self.allocated_amount_minor, "allocated_amount_minor")
        object.__setattr__(self, "allocated_amount_minor", amount)
        object.__setattr__(self, "currency", _currency(self.currency, amount=amount))
        if self.allocated_at is not None:
            object.__setattr__(self, "allocated_at", _aware(self.allocated_at, "allocated_at"))

    @property
    def identity(self) -> tuple[str, int]:
        return self.allocation_ref, self.allocation_version

    @property
    def source_identity(self) -> tuple[str, int]:
        return self.source_evidence_ref, self.source_evidence_version

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "allocated_amount_minor": self.allocated_amount_minor,
            "allocated_at": self.allocated_at.isoformat() if self.allocated_at else None,
            "allocation_key_ref": self.allocation_key_ref,
            "allocation_ref": self.allocation_ref,
            "allocation_version": self.allocation_version,
            "basis": _enum_value(self.basis),
            "currency": self.currency,
            "period": self.period,
            "source_evidence_ref": self.source_evidence_ref,
            "source_evidence_version": self.source_evidence_version,
            "target_contract_ref": self.target_contract_ref,
            "tenant_id": self.tenant_id,
        }

    @property
    def allocation_hash(self) -> str:
        return _sha256(self.canonical_dict())

    def validate_against(self, source: CostEvidence, *, allocated_so_far: int) -> None:
        """Check source identity, currency, and cumulative known amount."""

        if source.tenant_id != self.tenant_id or source.period != self.period:
            raise CostEvidenceValidationError("allocation source tenant/period mismatch")
        if source.identity != self.source_identity:
            raise CostEvidenceValidationError("allocation source identity mismatch")
        if type(allocated_so_far) is not int or allocated_so_far < 0:
            raise CostEvidenceValidationError("allocated_so_far is invalid")
        if source.contract_ref is not None and source.contract_ref != self.target_contract_ref:
            raise CostEvidenceValidationError("contract-scoped evidence cannot move contracts")
        if source.amount_minor is None:
            if self.allocated_amount_minor is not None:
                raise CostEvidenceValidationError(
                    "unknown source amount cannot receive a numeric allocation"
                )
            return
        if self.allocated_amount_minor is None:
            raise CostEvidenceValidationError("known source amount requires a numeric allocation")
        if self.currency != source.currency:
            raise CostEvidenceValidationError("allocation currency does not match source currency")
        if allocated_so_far + self.allocated_amount_minor > source.amount_minor:
            raise CostEvidenceValidationError("allocated amount exceeds source amount")


def _amount_sum(records: Iterable[CostEvidence | CostAllocation]) -> int | None:
    values = [
        record.amount_minor if isinstance(record, CostEvidence) else record.allocated_amount_minor
        for record in records
    ]
    if not values or any(value is None for value in values):
        return None
    return sum(value for value in values if value is not None)


def _currency_for(records: Iterable[CostEvidence | CostAllocation]) -> str | None:
    currencies: set[str] = set()
    for record in records:
        amount = (
            record.amount_minor
            if isinstance(record, CostEvidence)
            else record.allocated_amount_minor
        )
        if amount is not None and record.currency is not None:
            currencies.add(record.currency)
    if len(currencies) > 1:
        raise CostEvidenceValidationError("a contract cost table cannot mix currencies")
    return next(iter(currencies), None)


@dataclass(frozen=True)
class ContractCostTable:
    """A period report whose categories retain their original evidence basis."""

    tenant_id: str
    contract_ref: str
    period: str
    currency: str | None
    model_budget_estimate_minor: int | None
    provider_invoice_minor: int | None
    subscription_charge_minor: int | None
    onboarding_labor_minor: int | None
    support_labor_minor: int | None
    contribution_margin_minor: int | None
    allocated_cost_minor: int | None
    unallocated_provider_cost_minor: int | None
    provider_variance_minor: int | None
    variance_status: CostVarianceStatus
    evidence_refs: tuple[str, ...]
    allocation_refs: tuple[str, ...]
    source_trace_complete: bool
    evidence_versions: tuple[tuple[str, int, str], ...] = ()
    allocation_versions: tuple[tuple[str, int, str], ...] = ()

    @property
    def delivery_cost_minor(self) -> int | None:
        """Known actual delivery cost; estimates and customer charges are excluded."""

        values = (
            self.provider_invoice_minor,
            self.onboarding_labor_minor,
            self.support_labor_minor,
        )
        return (
            None
            if any(value is None for value in values)
            else sum(value for value in values if value is not None)
        )

    @property
    def actual_cost_minor(self) -> int | None:
        """Alias used by finance/report consumers for actual delivery cost."""

        return self.delivery_cost_minor

    @property
    def estimated_cost_minor(self) -> int | None:
        """Alias that keeps the estimate visibly separate from actual cost."""

        return self.model_budget_estimate_minor

    @property
    def customer_charge_minor(self) -> int | None:
        """Alias for subscription charge evidence (revenue, not delivery cost)."""

        return self.subscription_charge_minor

    @property
    def unallocated_cost_minor(self) -> int | None:
        """Readable alias for the explicit provider-cost remainder."""

        return self.unallocated_provider_cost_minor

    @property
    def has_unknown_amounts(self) -> bool:
        return any(
            value is None
            for value in (
                self.model_budget_estimate_minor,
                self.provider_invoice_minor,
                self.subscription_charge_minor,
                self.onboarding_labor_minor,
                self.support_labor_minor,
                self.contribution_margin_minor,
                self.allocated_cost_minor,
                self.unallocated_provider_cost_minor,
                self.provider_variance_minor,
            )
        )


def build_contract_cost_table(
    evidence: Iterable[CostEvidence],
    allocations: Iterable[CostAllocation],
    *,
    contract_ref: str,
    tenant_id: str,
    period: str,
) -> ContractCostTable:
    """Build a contract table from immutable evidence and explicit allocations.

    Shared provider evidence contributes to a contract only through an
    allocation.  Its remainder is surfaced as ``unallocated_provider_cost``.
    When a source has multiple immutable versions, only the latest version is
    considered for a new report; historical reports remain immutable in the
    persistence adapter.
    Missing source amounts remain ``None`` so a dashboard cannot turn missing
    invoices or labor rates into an apparently precise zero.
    """

    _text(tenant_id, "tenant_id")
    _text(contract_ref, "contract_ref", maximum=200)
    period = _period(period)
    all_evidence_by_identity: dict[tuple[str, int], CostEvidence] = {}
    latest_evidence_by_ref: dict[str, CostEvidence] = {}
    for item in evidence:
        if item.tenant_id != tenant_id or item.period != period:
            raise CostEvidenceValidationError("evidence tenant/period does not match report")
        existing = all_evidence_by_identity.get(item.identity)
        if existing is not None and existing.evidence_hash != item.evidence_hash:
            raise CostEvidenceValidationError("duplicate evidence identity has different contents")
        all_evidence_by_identity[item.identity] = item
        latest = latest_evidence_by_ref.get(item.evidence_ref)
        if latest is None or item.evidence_version > latest.evidence_version:
            latest_evidence_by_ref[item.evidence_ref] = item
    evidence_by_identity = {item.identity: item for item in latest_evidence_by_ref.values()}
    allocation_list = list(allocations)
    seen_allocations: dict[tuple[str, int], CostAllocation] = {}
    latest_allocations_by_ref: dict[str, CostAllocation] = {}
    for allocation_item in allocation_list:
        if allocation_item.tenant_id != tenant_id or allocation_item.period != period:
            raise CostEvidenceValidationError("allocation tenant/period does not match report")
        previous = seen_allocations.get(allocation_item.identity)
        if previous is not None and previous.allocation_hash != allocation_item.allocation_hash:
            raise CostEvidenceValidationError(
                "duplicate allocation identity has different contents"
            )
        seen_allocations[allocation_item.identity] = allocation_item
        existing_allocation = latest_allocations_by_ref.get(allocation_item.allocation_ref)
        if existing_allocation is not None:
            if allocation_item.allocation_version <= existing_allocation.allocation_version:
                continue
        latest_allocations_by_ref[allocation_item.allocation_ref] = allocation_item
    allocation_by_source: dict[tuple[str, int], list[CostAllocation]] = {}
    target_allocations: list[CostAllocation] = []
    for allocation_item in latest_allocations_by_ref.values():
        source = all_evidence_by_identity.get(allocation_item.source_identity)
        if source is None:
            raise CostEvidenceValidationError("allocation source evidence is missing")
        latest_source = latest_evidence_by_ref.get(source.evidence_ref)
        if latest_source is None or latest_source.identity != source.identity:
            # A corrected source supersedes allocations that still point to an
            # older version.  The new allocation must reference the new source
            # version explicitly before it can affect a report.
            continue
        source = latest_source
        source_allocations = allocation_by_source.setdefault(allocation_item.source_identity, [])
        allocated_so_far = sum(
            allocation.allocated_amount_minor or 0 for allocation in source_allocations
        )
        allocation_item.validate_against(source, allocated_so_far=allocated_so_far)
        source_allocations.append(allocation_item)
        if allocation_item.target_contract_ref == contract_ref:
            target_allocations.append(allocation_item)

    relevant = [
        item
        for item in evidence_by_identity.values()
        if item.contract_ref == contract_ref
        or (item.kind is CostEvidenceKind.PROVIDER_INVOICE and item.contract_ref is None)
        or item.identity in {allocation.source_identity for allocation in target_allocations}
    ]

    def category_amount(kind: CostEvidenceKind) -> int | None:
        direct = [
            item
            for item in evidence_by_identity.values()
            if item.kind is kind and item.contract_ref == contract_ref
        ]
        shared = [
            allocation
            for allocation in target_allocations
            if allocation.source_identity in evidence_by_identity
            and evidence_by_identity[allocation.source_identity].kind is kind
            and evidence_by_identity[allocation.source_identity].contract_ref is None
        ]
        values: list[CostEvidence | CostAllocation] = [*direct, *shared]
        return _amount_sum(values)

    model_estimate = category_amount(CostEvidenceKind.MODEL_BUDGET_ESTIMATE)
    provider_invoice = category_amount(CostEvidenceKind.PROVIDER_INVOICE)
    subscription_charge = category_amount(CostEvidenceKind.SUBSCRIPTION_CHARGE)
    onboarding_labor = category_amount(CostEvidenceKind.ONBOARDING_LABOR)
    support_labor = category_amount(CostEvidenceKind.SUPPORT_LABOR)
    contribution_margin = category_amount(CostEvidenceKind.CONTRIBUTION_MARGIN)

    shared_provider = [
        item
        for item in evidence_by_identity.values()
        if item.kind is CostEvidenceKind.PROVIDER_INVOICE and item.contract_ref is None
    ]
    if not shared_provider:
        unallocated = 0
    elif any(item.amount_minor is None for item in shared_provider):
        unallocated = None
    else:
        remainders = []
        for source in shared_provider:
            allocated = allocation_by_source.get(source.identity, [])
            if any(item.allocated_amount_minor is None for item in allocated):
                unallocated = None
                break
            source_amount = source.amount_minor
            assert source_amount is not None
            remainders.append(
                source_amount - sum(item.allocated_amount_minor or 0 for item in allocated)
            )
        else:
            unallocated = sum(remainders)

    cost_kinds = {
        CostEvidenceKind.PROVIDER_INVOICE,
        CostEvidenceKind.ONBOARDING_LABOR,
        CostEvidenceKind.SUPPORT_LABOR,
    }
    cost_allocations = [
        item
        for item in target_allocations
        if evidence_by_identity[item.source_identity].kind in cost_kinds
    ]
    allocated_known = [item for item in cost_allocations if item.allocated_amount_minor is not None]
    allocated_cost = (
        _amount_sum(cost_allocations) if len(allocated_known) == len(cost_allocations) else None
    )
    if not cost_allocations:
        allocated_cost = None
    provider_variance = (
        provider_invoice - model_estimate
        if provider_invoice is not None and model_estimate is not None
        else None
    )
    if provider_variance is None:
        variance_status = CostVarianceStatus.UNAVAILABLE
    elif provider_variance == 0:
        variance_status = CostVarianceStatus.MATCHED
    elif provider_variance > 0:
        variance_status = CostVarianceStatus.OVER_ESTIMATE
    else:
        variance_status = CostVarianceStatus.UNDER_ESTIMATE

    source_refs = tuple(sorted({item.evidence_ref for item in relevant}))
    allocation_refs = tuple(sorted({item.allocation_ref for item in target_allocations}))
    source_trace_complete = bool(relevant) and all(
        bool(item.source_ref.strip()) and bool(item.source_version.strip()) for item in relevant
    )
    currency = _currency_for([*relevant, *target_allocations])
    return ContractCostTable(
        tenant_id=tenant_id,
        contract_ref=contract_ref,
        period=period,
        currency=currency,
        model_budget_estimate_minor=model_estimate,
        provider_invoice_minor=provider_invoice,
        subscription_charge_minor=subscription_charge,
        onboarding_labor_minor=onboarding_labor,
        support_labor_minor=support_labor,
        contribution_margin_minor=contribution_margin,
        allocated_cost_minor=allocated_cost,
        unallocated_provider_cost_minor=unallocated,
        provider_variance_minor=provider_variance,
        variance_status=variance_status,
        evidence_refs=source_refs,
        allocation_refs=allocation_refs,
        source_trace_complete=source_trace_complete,
        evidence_versions=tuple(
            sorted(
                (item.evidence_ref, item.evidence_version, item.evidence_hash) for item in relevant
            )
        ),
        # Other contracts' allocations also determine the shared invoice
        # remainder, so those versions belong to the report's source lineage.
        allocation_versions=tuple(
            sorted(
                (item.allocation_ref, item.allocation_version, item.allocation_hash)
                for source_items in allocation_by_source.values()
                for item in source_items
                if item.source_identity in {source.identity for source in relevant}
            )
        ),
    )


__all__ = [
    "ContractCostTable",
    "CostAllocation",
    "CostAllocationBasis",
    "CostEvidence",
    "CostEvidenceBasis",
    "CostEvidenceKind",
    "CostEvidenceValidationError",
    "CostVarianceStatus",
    "build_contract_cost_table",
]
