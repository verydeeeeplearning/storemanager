"""Durable BUD-03 commercial cost evidence and report store.

The domain layer keeps the economic categories and arithmetic pure.  This
adapter supplies the durable, tenant-scoped evidence boundary: each source
and allocation is versioned, append-only, and replayable, while a report is a
frozen projection of those references.  It never derives a price, tax, or
labor rate from a missing value.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from decimal import Decimal
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.services.cost_evidence import (
    ContractCostTable,
    CostAllocation,
    CostAllocationBasis,
    CostEvidence,
    CostEvidenceBasis,
    CostEvidenceKind,
    CostEvidenceValidationError,
    CostVarianceStatus,
    build_contract_cost_table,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]


def _enum_value(value: Any) -> str:
    """Accept domain enum|str fields without leaking enum reprs to SQL."""

    return str(getattr(value, "value", value))


class CostEvidenceConflict(ValueError):
    """A versioned evidence/report identity was reused with other contents."""


class CostEvidenceNotFound(LookupError):
    """A referenced source evidence or report does not exist."""


_EVIDENCE_COLUMNS = (
    "tenant_id::text AS tenant_id,period,evidence_ref,evidence_version,evidence_kind,"
    "evidence_basis,source_ref,source_version,contract_ref,amount_minor,currency,"
    "quantity,quantity_unit,captured_at"
)
_ALLOCATION_COLUMNS = (
    "tenant_id::text AS tenant_id,period,allocation_ref,allocation_version,"
    "source_evidence_ref,source_evidence_version,target_contract_ref,allocation_basis,"
    "allocation_key_ref,allocated_amount_minor,currency,allocated_at"
)
_REPORT_COLUMNS = (
    "tenant_id::text AS tenant_id,period,contract_ref,report_ref,report_version,currency,"
    "model_budget_estimate_minor,provider_invoice_minor,subscription_charge_minor,"
    "onboarding_labor_minor,support_labor_minor,contribution_margin_minor,allocated_cost_minor,"
    "unallocated_provider_cost_minor,provider_variance_minor,variance_status,evidence_refs,"
    "allocation_refs,source_trace_complete,evidence_versions,allocation_versions"
)


def _uuid(value: str, name: str) -> UUID:
    try:
        return UUID(value)
    except (AttributeError, TypeError, ValueError) as exc:
        raise CostEvidenceValidationError(f"{name} must be a UUID") from exc


def _evidence_from_row(row: Mapping[str, Any]) -> CostEvidence:
    return CostEvidence(
        tenant_id=str(row["tenant_id"]),
        period=str(row["period"]),
        evidence_ref=str(row["evidence_ref"]),
        evidence_version=int(row["evidence_version"]),
        kind=CostEvidenceKind(str(row["evidence_kind"])),
        basis=CostEvidenceBasis(str(row["evidence_basis"])),
        source_ref=str(row["source_ref"]),
        source_version=str(row["source_version"]),
        amount_minor=(int(row["amount_minor"]) if row["amount_minor"] is not None else None),
        currency=str(row["currency"]) if row["currency"] is not None else None,
        contract_ref=str(row["contract_ref"]) if row["contract_ref"] is not None else None,
        quantity=(
            row["quantity"]
            if row["quantity"] is None or isinstance(row["quantity"], Decimal)
            else Decimal(str(row["quantity"]))
        ),
        quantity_unit=(str(row["quantity_unit"]) if row["quantity_unit"] is not None else None),
        captured_at=row["captured_at"],
    )


def _allocation_from_row(row: Mapping[str, Any]) -> CostAllocation:
    return CostAllocation(
        tenant_id=str(row["tenant_id"]),
        period=str(row["period"]),
        allocation_ref=str(row["allocation_ref"]),
        allocation_version=int(row["allocation_version"]),
        source_evidence_ref=str(row["source_evidence_ref"]),
        source_evidence_version=int(row["source_evidence_version"]),
        target_contract_ref=str(row["target_contract_ref"]),
        basis=CostAllocationBasis(str(row["allocation_basis"])),
        allocation_key_ref=str(row["allocation_key_ref"]),
        allocated_amount_minor=(
            int(row["allocated_amount_minor"])
            if row["allocated_amount_minor"] is not None
            else None
        ),
        currency=str(row["currency"]) if row["currency"] is not None else None,
        allocated_at=row["allocated_at"],
    )


def _table_payload(table: ContractCostTable) -> dict[str, Any]:
    """Serialize only the non-secret, deterministic report projection."""

    return {
        "tenant_id": table.tenant_id,
        "contract_ref": table.contract_ref,
        "period": table.period,
        "currency": table.currency,
        "model_budget_estimate_minor": table.model_budget_estimate_minor,
        "provider_invoice_minor": table.provider_invoice_minor,
        "subscription_charge_minor": table.subscription_charge_minor,
        "onboarding_labor_minor": table.onboarding_labor_minor,
        "support_labor_minor": table.support_labor_minor,
        "contribution_margin_minor": table.contribution_margin_minor,
        "allocated_cost_minor": table.allocated_cost_minor,
        "unallocated_provider_cost_minor": table.unallocated_provider_cost_minor,
        "provider_variance_minor": table.provider_variance_minor,
        "variance_status": _enum_value(table.variance_status),
        "evidence_refs": list(table.evidence_refs),
        "allocation_refs": list(table.allocation_refs),
        "source_trace_complete": table.source_trace_complete,
        "evidence_versions": list(table.evidence_versions),
        "allocation_versions": list(table.allocation_versions),
    }


def _table_hash(table: ContractCostTable, *, report_ref: str, report_version: int) -> str:
    payload = {
        "report_ref": report_ref,
        "report_version": report_version,
        "table": _table_payload(table),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(encoded.encode("utf-8")).hexdigest()


def _table_from_row(row: Mapping[str, Any]) -> ContractCostTable:
    evidence_refs = tuple(str(value) for value in (row["evidence_refs"] or []))
    allocation_refs = tuple(str(value) for value in (row["allocation_refs"] or []))
    return ContractCostTable(
        tenant_id=str(row["tenant_id"]),
        contract_ref=str(row["contract_ref"]),
        period=str(row["period"]),
        currency=str(row["currency"]) if row["currency"] is not None else None,
        model_budget_estimate_minor=(
            int(row["model_budget_estimate_minor"])
            if row["model_budget_estimate_minor"] is not None
            else None
        ),
        provider_invoice_minor=(
            int(row["provider_invoice_minor"])
            if row["provider_invoice_minor"] is not None
            else None
        ),
        subscription_charge_minor=(
            int(row["subscription_charge_minor"])
            if row["subscription_charge_minor"] is not None
            else None
        ),
        onboarding_labor_minor=(
            int(row["onboarding_labor_minor"])
            if row["onboarding_labor_minor"] is not None
            else None
        ),
        support_labor_minor=(
            int(row["support_labor_minor"]) if row["support_labor_minor"] is not None else None
        ),
        contribution_margin_minor=(
            int(row["contribution_margin_minor"])
            if row["contribution_margin_minor"] is not None
            else None
        ),
        allocated_cost_minor=(
            int(row["allocated_cost_minor"]) if row["allocated_cost_minor"] is not None else None
        ),
        unallocated_provider_cost_minor=(
            int(row["unallocated_provider_cost_minor"])
            if row["unallocated_provider_cost_minor"] is not None
            else None
        ),
        provider_variance_minor=(
            int(row["provider_variance_minor"])
            if row["provider_variance_minor"] is not None
            else None
        ),
        variance_status=CostVarianceStatus(str(row["variance_status"])),
        evidence_refs=evidence_refs,
        allocation_refs=allocation_refs,
        source_trace_complete=bool(row["source_trace_complete"] and row["evidence_versions"]),
        evidence_versions=tuple(
            (str(ref), int(version), str(digest))
            for ref, version, digest in (row["evidence_versions"] or [])
        ),
        allocation_versions=tuple(
            (str(ref), int(version), str(digest))
            for ref, version, digest in (row["allocation_versions"] or [])
        ),
    )


class PostgresCostEvidenceStore:
    """Service-role writer and tenant-scoped reader for BUD-03 evidence."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _scope(conn: Connection, tenant_id: str) -> None:
        GucTenantScope(tenant_id).apply(conn)

    def record_evidence(self, evidence: CostEvidence) -> CostEvidence:
        tenant = _uuid(evidence.tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, evidence.tenant_id)
            cur.execute(
                "INSERT INTO commercial_cost_evidence("
                "evidence_id,tenant_id,period,evidence_ref,evidence_version,evidence_kind,"
                "evidence_basis,source_ref,source_version,contract_ref,amount_minor,currency,"
                "quantity,quantity_unit,captured_at,evidence_hash) VALUES ("
                "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id,evidence_ref,evidence_version) DO NOTHING",
                (
                    uuid4(),
                    tenant,
                    evidence.period,
                    evidence.evidence_ref,
                    evidence.evidence_version,
                    _enum_value(evidence.kind),
                    _enum_value(evidence.basis),
                    evidence.source_ref,
                    evidence.source_version,
                    evidence.contract_ref,
                    evidence.amount_minor,
                    evidence.currency,
                    evidence.quantity,
                    evidence.quantity_unit,
                    evidence.captured_at,
                    evidence.evidence_hash,
                ),
            )
            cur.execute(
                f"SELECT {_EVIDENCE_COLUMNS} FROM commercial_cost_evidence "
                "WHERE tenant_id=%s AND evidence_ref=%s AND evidence_version=%s",
                (tenant, evidence.evidence_ref, evidence.evidence_version),
            )
            row = cur.fetchone()
            if row is None:
                raise CostEvidenceNotFound("cost evidence disappeared during insert")
            stored = _evidence_from_row(row)
            if stored.evidence_hash != evidence.evidence_hash:
                raise CostEvidenceConflict("evidence identity already has different contents")
            return stored

    def get_evidence(
        self, *, tenant_id: str, evidence_ref: str, evidence_version: int
    ) -> CostEvidence | None:
        tenant = _uuid(tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, tenant_id)
            cur.execute(
                f"SELECT {_EVIDENCE_COLUMNS} FROM commercial_cost_evidence "
                "WHERE tenant_id=%s AND evidence_ref=%s AND evidence_version=%s",
                (tenant, evidence_ref, evidence_version),
            )
            row = cur.fetchone()
        return None if row is None else _evidence_from_row(row)

    def list_evidence(self, *, tenant_id: str, period: str) -> tuple[CostEvidence, ...]:
        tenant = _uuid(tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, tenant_id)
            cur.execute(
                f"SELECT {_EVIDENCE_COLUMNS} FROM commercial_cost_evidence "
                "WHERE tenant_id=%s AND period=%s ORDER BY evidence_ref,evidence_version",
                (tenant, period),
            )
            rows = cur.fetchall()
        return tuple(_evidence_from_row(row) for row in rows)

    def record_allocation(self, allocation: CostAllocation) -> CostAllocation:
        tenant = _uuid(allocation.tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, allocation.tenant_id)
            # Lock the logical allocation before its target source. Different
            # source corrections can otherwise race on the same ref/version.
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 6603))",
                (f"{tenant}:{allocation.allocation_ref}",),
            )
            cur.execute(
                f"SELECT {_ALLOCATION_COLUMNS} FROM commercial_cost_allocations "
                "WHERE tenant_id=%s AND allocation_ref=%s AND allocation_version=%s",
                (tenant, allocation.allocation_ref, allocation.allocation_version),
            )
            existing_row = cur.fetchone()
            if existing_row is not None:
                stored = _allocation_from_row(existing_row)
                if stored.allocation_hash != allocation.allocation_hash:
                    raise CostEvidenceConflict("allocation identity already has different contents")
                return stored
            cur.execute(
                "SELECT period, allocation_version FROM commercial_cost_allocations "
                "WHERE tenant_id=%s AND allocation_ref=%s "
                "ORDER BY allocation_version DESC LIMIT 1",
                (tenant, allocation.allocation_ref),
            )
            latest = cur.fetchone()
            if latest is not None:
                if allocation.allocation_version <= latest["allocation_version"]:
                    raise CostEvidenceConflict("new allocation version must follow current version")
                if allocation.period != latest["period"]:
                    raise CostEvidenceConflict(
                        "allocation reference cannot change accounting period"
                    )
            # Service-role source lock makes admission atomic across distinct
            # allocation refs targeting the same immutable invoice version.
            cur.execute(
                f"SELECT {_EVIDENCE_COLUMNS} FROM commercial_cost_evidence "
                "WHERE tenant_id=%s AND evidence_ref=%s AND evidence_version=%s FOR UPDATE",
                (tenant, allocation.source_evidence_ref, allocation.source_evidence_version),
            )
            source_row = cur.fetchone()
            if source_row is None:
                raise CostEvidenceNotFound("allocation source evidence is missing")
            source = _evidence_from_row(source_row)
            if source.period != allocation.period:
                raise CostEvidenceValidationError("allocation source period mismatch")
            cur.execute(
                "SELECT allocated_amount_minor FROM ("
                "SELECT DISTINCT ON (allocation_ref) allocation_ref, "
                "source_evidence_ref,source_evidence_version,allocated_amount_minor "
                "FROM commercial_cost_allocations WHERE tenant_id=%s "
                "ORDER BY allocation_ref,allocation_version DESC) AS latest "
                "WHERE source_evidence_ref=%s AND source_evidence_version=%s "
                "AND allocation_ref<>%s",
                (
                    tenant,
                    allocation.source_evidence_ref,
                    allocation.source_evidence_version,
                    allocation.allocation_ref,
                ),
            )
            allocated_so_far = sum(
                int(row["allocated_amount_minor"])
                for row in cur.fetchall()
                if row["allocated_amount_minor"] is not None
            )
            allocation.validate_against(source, allocated_so_far=allocated_so_far)
            cur.execute(
                "INSERT INTO commercial_cost_allocations("
                "allocation_id,tenant_id,period,allocation_ref,allocation_version,"
                "source_evidence_ref,source_evidence_version,target_contract_ref,allocation_basis,"
                "allocation_key_ref,allocated_amount_minor,currency,allocated_at,allocation_hash) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    uuid4(),
                    tenant,
                    allocation.period,
                    allocation.allocation_ref,
                    allocation.allocation_version,
                    allocation.source_evidence_ref,
                    allocation.source_evidence_version,
                    allocation.target_contract_ref,
                    _enum_value(allocation.basis),
                    allocation.allocation_key_ref,
                    allocation.allocated_amount_minor,
                    allocation.currency,
                    allocation.allocated_at,
                    allocation.allocation_hash,
                ),
            )
            cur.execute(
                f"SELECT {_ALLOCATION_COLUMNS} FROM commercial_cost_allocations "
                "WHERE tenant_id=%s AND allocation_ref=%s AND allocation_version=%s",
                (tenant, allocation.allocation_ref, allocation.allocation_version),
            )
            row = cur.fetchone()
            if row is None:
                raise CostEvidenceNotFound("allocation disappeared during insert")
            stored = _allocation_from_row(row)
            if stored.allocation_hash != allocation.allocation_hash:
                raise CostEvidenceConflict("allocation identity already has different contents")
            return stored

    def list_allocations(self, *, tenant_id: str, period: str) -> tuple[CostAllocation, ...]:
        tenant = _uuid(tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, tenant_id)
            cur.execute(
                f"SELECT {_ALLOCATION_COLUMNS} FROM commercial_cost_allocations "
                "WHERE tenant_id=%s AND period=%s ORDER BY allocation_ref,allocation_version",
                (tenant, period),
            )
            rows = cur.fetchall()
        return tuple(_allocation_from_row(row) for row in rows)

    def build_contract_report(
        self,
        *,
        tenant_id: str,
        period: str,
        contract_ref: str,
        report_ref: str,
        report_version: int,
    ) -> ContractCostTable:
        tenant = _uuid(tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            # Evidence and allocation reads must share one database snapshot:
            # two separate READ COMMITTED calls can bind an allocation to a
            # source correction that was not present in the first read.
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            self._scope(conn, tenant_id)
            cur.execute(
                f"SELECT {_EVIDENCE_COLUMNS} FROM commercial_cost_evidence "
                "WHERE tenant_id=%s AND period=%s ORDER BY evidence_ref,evidence_version",
                (tenant, period),
            )
            evidence = tuple(_evidence_from_row(row) for row in cur.fetchall())
            cur.execute(
                f"SELECT {_ALLOCATION_COLUMNS} FROM commercial_cost_allocations "
                "WHERE tenant_id=%s AND period=%s ORDER BY allocation_ref,allocation_version",
                (tenant, period),
            )
            allocations = tuple(_allocation_from_row(row) for row in cur.fetchall())
            table = build_contract_cost_table(
                evidence,
                allocations,
                contract_ref=contract_ref,
                tenant_id=tenant_id,
                period=period,
            )
            report_hash = _table_hash(table, report_ref=report_ref, report_version=report_version)
            payload = _table_payload(table)
            cur.execute(
                "INSERT INTO commercial_cost_reports("
                "report_id,tenant_id,period,contract_ref,report_ref,report_version,currency,"
                "model_budget_estimate_minor,provider_invoice_minor,subscription_charge_minor,"
                "onboarding_labor_minor,support_labor_minor,contribution_margin_minor,allocated_cost_minor,"
                "unallocated_provider_cost_minor,provider_variance_minor,variance_status,evidence_refs,"
                "allocation_refs,source_trace_complete,evidence_versions,allocation_versions,"
                "report_hash) VALUES ("
                "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id,contract_ref,period,report_ref,report_version) DO NOTHING",
                (
                    uuid4(),
                    tenant,
                    table.period,
                    table.contract_ref,
                    report_ref,
                    report_version,
                    table.currency,
                    table.model_budget_estimate_minor,
                    table.provider_invoice_minor,
                    table.subscription_charge_minor,
                    table.onboarding_labor_minor,
                    table.support_labor_minor,
                    table.contribution_margin_minor,
                    table.allocated_cost_minor,
                    table.unallocated_provider_cost_minor,
                    table.provider_variance_minor,
                    _enum_value(table.variance_status),
                    Jsonb(payload["evidence_refs"]),
                    Jsonb(payload["allocation_refs"]),
                    table.source_trace_complete,
                    Jsonb(payload["evidence_versions"]),
                    Jsonb(payload["allocation_versions"]),
                    report_hash,
                ),
            )
            cur.execute(
                f"SELECT {_REPORT_COLUMNS} FROM commercial_cost_reports WHERE tenant_id=%s "
                "AND contract_ref=%s AND period=%s AND report_ref=%s AND report_version=%s",
                (tenant, contract_ref, period, report_ref, report_version),
            )
            row = cur.fetchone()
            if row is None:
                raise CostEvidenceNotFound("cost report disappeared during insert")
            stored = _table_from_row(row)
            if (
                _table_hash(stored, report_ref=report_ref, report_version=report_version)
                != report_hash
            ):
                raise CostEvidenceConflict("report identity already has different contents")
            return stored

    def get_contract_report(
        self,
        *,
        tenant_id: str,
        period: str,
        contract_ref: str,
        report_ref: str,
        report_version: int,
    ) -> ContractCostTable | None:
        tenant = _uuid(tenant_id, "tenant_id")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, tenant_id)
            cur.execute(
                f"SELECT {_REPORT_COLUMNS} FROM commercial_cost_reports WHERE tenant_id=%s "
                "AND contract_ref=%s AND period=%s AND report_ref=%s AND report_version=%s",
                (tenant, contract_ref, period, report_ref, report_version),
            )
            row = cur.fetchone()
        return None if row is None else _table_from_row(row)


__all__ = [
    "CostEvidenceConflict",
    "CostEvidenceNotFound",
    "PostgresCostEvidenceStore",
]
