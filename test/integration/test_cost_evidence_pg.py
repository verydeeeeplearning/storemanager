"""BUD-03 durable cost evidence, allocation, and report proofs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from threading import Barrier, Event

import psycopg
import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege
from src.domain.services.cost_evidence import (
    CostAllocation,
    CostAllocationBasis,
    CostEvidence,
    CostEvidenceBasis,
    CostEvidenceKind,
    CostEvidenceValidationError,
)
from src.infrastructure.billing.cost_evidence import (
    CostEvidenceConflict,
    PostgresCostEvidenceStore,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_TENANT_B

pytestmark = pytest.mark.integration

_CAPTURED = datetime(2026, 9, 10, 12, tzinfo=UTC)
_PERIOD = "2026-09"
_CONTRACT = "contract:franchise-a"


def _evidence(
    tenant_id: str,
    evidence_ref: str,
    kind: CostEvidenceKind,
    amount: int | None,
    *,
    contract_ref: str | None = None,
    basis: CostEvidenceBasis = CostEvidenceBasis.MEASURED,
) -> CostEvidence:
    return CostEvidence(
        tenant_id=tenant_id,
        period=_PERIOD,
        evidence_ref=evidence_ref,
        evidence_version=1,
        kind=kind,
        basis=basis,
        source_ref=f"source:{evidence_ref}",
        source_version="fixture-v1",
        amount_minor=amount,
        currency="KRW" if amount is not None else None,
        contract_ref=contract_ref,
        captured_at=_CAPTURED,
    )


def _allocation(
    tenant_id: str,
    ref: str,
    source: CostEvidence,
    amount: int | None,
    *,
    contract_ref: str = _CONTRACT,
) -> CostAllocation:
    return CostAllocation(
        tenant_id=tenant_id,
        period=_PERIOD,
        allocation_ref=ref,
        allocation_version=1,
        source_evidence_ref=source.evidence_ref,
        source_evidence_version=source.evidence_version,
        target_contract_ref=contract_ref,
        basis=CostAllocationBasis.EXPLICIT,
        allocation_key_ref="allocation-rule:v1",
        allocated_amount_minor=amount,
        currency="KRW" if amount is not None else None,
        allocated_at=_CAPTURED,
    )


def test_loss_making_contract_preserves_signed_margin_evidence(
    seed_tenants, admin_conn_factory, pg_admin
) -> None:
    tenant = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    margin = _evidence(
        tenant,
        "loss-margin",
        CostEvidenceKind.CONTRIBUTION_MARGIN,
        -10,
        contract_ref=_CONTRACT,
    )
    assert store.record_evidence(margin) == margin
    table = store.build_contract_report(
        tenant_id=tenant,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="loss-report",
        report_version=1,
    )
    assert table.contribution_margin_minor == -10
    with pytest.raises(CostEvidenceValidationError):
        _evidence(tenant, "negative-invoice", CostEvidenceKind.PROVIDER_INVOICE, -10)
    # The DB protects direct writers too; only contribution_margin may be signed.
    with pytest.raises(CheckViolation) as failure, pg_admin.transaction():
        pg_admin.execute(
            "INSERT INTO commercial_cost_evidence "
            "(evidence_id,tenant_id,period,evidence_ref,evidence_version,evidence_kind,"
            "evidence_basis,source_ref,source_version,amount_minor,currency,evidence_hash) "
            "VALUES (gen_random_uuid(),%s,%s,'negative-invoice',1,'provider_invoice',"
            "'measured','source:negative','v1',-10,'KRW',%s)",
            (tenant, _PERIOD, "a" * 64),
        )
    assert failure.value.diag.constraint_name == "commercial_cost_evidence_signed_amount_check"


def test_cost_evidence_report_is_replayable_and_keeps_categories_separate(
    seed_tenants, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    store.record_evidence(
        _evidence(
            tenant_id,
            "model-budget:2026-09",
            CostEvidenceKind.MODEL_BUDGET_ESTIMATE,
            100,
            contract_ref=_CONTRACT,
            basis=CostEvidenceBasis.ESTIMATE,
        )
    )
    provider = store.record_evidence(
        _evidence(tenant_id, "provider-invoice:2026-09", CostEvidenceKind.PROVIDER_INVOICE, 130)
    )
    store.record_evidence(
        _evidence(
            tenant_id,
            "subscription-charge:2026-09",
            CostEvidenceKind.SUBSCRIPTION_CHARGE,
            300,
            contract_ref=_CONTRACT,
            basis=CostEvidenceBasis.CHARGED,
        )
    )
    store.record_evidence(
        _evidence(
            tenant_id,
            "onboarding-labor:2026-09",
            CostEvidenceKind.ONBOARDING_LABOR,
            40,
            contract_ref=_CONTRACT,
        )
    )
    store.record_evidence(
        _evidence(
            tenant_id,
            "support-labor:2026-09",
            CostEvidenceKind.SUPPORT_LABOR,
            20,
            contract_ref=_CONTRACT,
        )
    )
    store.record_allocation(_allocation(tenant_id, "provider-allocation:2026-09", provider, 100))

    first = store.build_contract_report(
        tenant_id=tenant_id,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="report:2026-09",
        report_version=1,
    )
    replay = store.build_contract_report(
        tenant_id=tenant_id,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="report:2026-09",
        report_version=1,
    )

    assert first == replay
    assert first.model_budget_estimate_minor == 100
    assert first.provider_invoice_minor == 100
    assert first.subscription_charge_minor == 300
    assert first.delivery_cost_minor == 160
    assert first.unallocated_provider_cost_minor == 30
    assert first.provider_variance_minor == 0
    assert first.source_trace_complete is True
    with admin_conn_factory() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM commercial_cost_reports "
                "WHERE tenant_id=%s AND contract_ref=%s AND period=%s",
                (tenant_id, _CONTRACT, _PERIOD),
            ).fetchone()[0]
            == 1
        )


def test_unknown_amount_and_allocation_conflict_are_fail_closed(
    seed_tenants, admin_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    unknown = store.record_evidence(
        _evidence(tenant_id, "provider-invoice:unknown", CostEvidenceKind.PROVIDER_INVOICE, None)
    )
    assert store.record_evidence(unknown) == unknown
    with pytest.raises(CostEvidenceConflict):
        store.record_evidence(
            _evidence(tenant_id, "provider-invoice:unknown", CostEvidenceKind.PROVIDER_INVOICE, 1)
        )
    with pytest.raises(CostEvidenceValidationError, match="unknown source amount"):
        store.record_allocation(_allocation(tenant_id, "unknown-allocation", unknown, 1))

    known = store.record_evidence(
        _evidence(tenant_id, "provider-invoice:bounded", CostEvidenceKind.PROVIDER_INVOICE, 100)
    )
    store.record_allocation(_allocation(tenant_id, "bounded-allocation-a", known, 60))
    with pytest.raises(CostEvidenceValidationError, match="exceeds source amount"):
        store.record_allocation(_allocation(tenant_id, "bounded-allocation-b", known, 50))

    report = store.build_contract_report(
        tenant_id=tenant_id,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="report:unknown",
        report_version=1,
    )
    assert report.provider_invoice_minor == 60
    assert report.unallocated_provider_cost_minor is None
    assert report.has_unknown_amounts is True


def test_app_role_reads_only_its_tenant_and_cannot_mutate_cost_evidence(
    seed_tenants, admin_conn_factory, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    item = store.record_evidence(
        _evidence(tenant_id, "provider-invoice:rls", CostEvidenceKind.PROVIDER_INVOICE, 10)
    )
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_id).apply(conn)
        assert (
            conn.execute(
                "SELECT count(*) FROM commercial_cost_evidence WHERE tenant_id=%s",
                (tenant_id,),
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM commercial_cost_evidence WHERE tenant_id=%s",
                (DB_TENANT_B,),
            ).fetchone()[0]
            == 0
        )
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "INSERT INTO commercial_cost_evidence("
                "evidence_id,tenant_id,period,evidence_ref,evidence_version,evidence_kind,"
                "evidence_basis,source_ref,source_version,amount_minor,currency,evidence_hash) "
                "VALUES (gen_random_uuid(),%s,%s,'bad',1,'provider_invoice','measured',"
                "'source:bad','v1',1,'KRW',%s)",
                (tenant_id, _PERIOD, "0" * 64),
            )
    with admin_conn_factory() as conn, pytest.raises(InsufficientPrivilege):
        conn.execute(
            "UPDATE commercial_cost_evidence SET source_ref='tampered' "
            "WHERE tenant_id=%s AND evidence_ref=%s AND evidence_version=1",
            (tenant_id, item.evidence_ref),
        )


def test_allocation_revision_replaces_previous_amount_and_preserves_old_report(
    seed_tenants, admin_conn_factory
) -> None:
    tenant = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    source = store.record_evidence(
        _evidence(tenant, "invoice:revision", CostEvidenceKind.PROVIDER_INVOICE, 100)
    )
    first = store.record_allocation(_allocation(tenant, "share:a", source, 60))
    old_report = store.build_contract_report(
        tenant_id=tenant,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="report:revision",
        report_version=1,
    )
    revised = replace(first, allocation_version=2, allocated_amount_minor=80)
    assert store.record_allocation(revised) == revised
    assert store.record_allocation(first) == first
    store.record_allocation(_allocation(tenant, "share:b", source, 20, contract_ref="contract:b"))
    with pytest.raises(CostEvidenceValidationError, match="exceeds source amount"):
        store.record_allocation(_allocation(tenant, "share:c", source, 1))
    updated = store.build_contract_report(
        tenant_id=tenant,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="report:revision",
        report_version=2,
    )
    assert updated.provider_invoice_minor == 80
    assert updated.unallocated_provider_cost_minor == 0
    assert (
        store.get_contract_report(
            tenant_id=tenant,
            period=_PERIOD,
            contract_ref=_CONTRACT,
            report_ref="report:revision",
            report_version=1,
        )
        == old_report
    )
    assert old_report.provider_invoice_minor == 60
    assert len(store.list_allocations(tenant_id=tenant, period=_PERIOD)) == 3


def test_moved_allocation_releases_original_source_without_counting_history(
    seed_tenants, admin_conn_factory
) -> None:
    tenant = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    first_source = store.record_evidence(
        _evidence(tenant, "invoice:a", CostEvidenceKind.PROVIDER_INVOICE, 100)
    )
    next_source = store.record_evidence(
        _evidence(tenant, "invoice:b", CostEvidenceKind.PROVIDER_INVOICE, 100)
    )
    first = store.record_allocation(_allocation(tenant, "share:moved", first_source, 60))
    store.record_allocation(
        replace(
            first,
            allocation_version=2,
            source_evidence_ref=next_source.evidence_ref,
            allocated_amount_minor=50,
        )
    )
    store.record_allocation(_allocation(tenant, "share:released", first_source, 100))
    report = store.build_contract_report(
        tenant_id=tenant,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="report:moved",
        report_version=1,
    )
    assert report.provider_invoice_minor == 150
    assert report.unallocated_provider_cost_minor == 50


def test_new_allocation_version_must_follow_the_current_version(
    seed_tenants, admin_conn_factory
) -> None:
    tenant = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    source = store.record_evidence(
        _evidence(tenant, "invoice:stale", CostEvidenceKind.PROVIDER_INVOICE, 100)
    )
    latest = replace(_allocation(tenant, "share:stale", source, 50), allocation_version=2)
    store.record_allocation(latest)
    with pytest.raises(CostEvidenceConflict, match="version"):
        store.record_allocation(replace(latest, allocation_version=1, allocated_amount_minor=10))


def test_concurrent_revisions_cannot_overallocate_or_duplicate_an_identity(
    seed_tenants, admin_conn_factory
) -> None:
    tenant = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    source = store.record_evidence(
        _evidence(tenant, "invoice:race", CostEvidenceKind.PROVIDER_INVOICE, 100)
    )
    first = store.record_allocation(_allocation(tenant, "share:race-a", source, 40))
    second = store.record_allocation(_allocation(tenant, "share:race-b", source, 40))
    barrier = Barrier(2)

    def revise(item):
        barrier.wait(timeout=5)
        try:
            return store.record_allocation(
                replace(item, allocation_version=2, allocated_amount_minor=60)
            )
        except CostEvidenceValidationError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(revise, (first, second)))
    assert sum(result is not None for result in results) == 1
    report = store.build_contract_report(
        tenant_id=tenant,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="report:race",
        report_version=1,
    )
    assert report.provider_invoice_minor == 100


def test_timezone_equivalent_evidence_and_allocation_replay_after_database_roundtrip(
    seed_tenants, admin_conn_factory
) -> None:
    tenant = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    source = replace(
        _evidence(tenant, "invoice:kst", CostEvidenceKind.PROVIDER_INVOICE, 100),
        captured_at=_CAPTURED.astimezone(timezone(timedelta(hours=9))),
    )
    stored = store.record_evidence(source)
    assert stored == store.record_evidence(replace(source, captured_at=_CAPTURED))
    share = replace(
        _allocation(tenant, "share:kst", source, 50),
        allocated_at=_CAPTURED.astimezone(timezone(timedelta(hours=9))),
    )
    assert store.record_allocation(share) == store.record_allocation(
        replace(share, allocated_at=_CAPTURED)
    )


def test_report_freezes_source_version_not_just_the_amount(seed_tenants, admin_conn_factory):
    tenant = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    original = store.record_evidence(
        _evidence(
            tenant,
            "invoice:binding",
            CostEvidenceKind.PROVIDER_INVOICE,
            100,
            contract_ref=_CONTRACT,
        )
    )
    query = dict(
        tenant_id=tenant,
        period=_PERIOD,
        contract_ref=_CONTRACT,
        report_ref="report:binding",
        report_version=1,
    )
    first = store.build_contract_report(**query)
    revised = store.record_evidence(replace(original, evidence_version=2, source_version="v2"))
    assert store.get_contract_report(**query) == first
    with pytest.raises(CostEvidenceConflict, match="report identity"):
        store.build_contract_report(**query)
    second = store.build_contract_report(**{**query, "report_version": 2})
    assert second.evidence_versions == ((revised.evidence_ref, 2, revised.evidence_hash),)
    assert first.evidence_versions == ((original.evidence_ref, 1, original.evidence_hash),)


def test_report_observes_one_snapshot_while_source_and_allocation_are_revised(
    seed_tenants, admin_conn_factory
):
    tenant = seed_tenants["tenant_a"]
    store = PostgresCostEvidenceStore(admin_conn_factory)
    original = store.record_evidence(
        _evidence(tenant, "invoice:snapshot", CostEvidenceKind.PROVIDER_INVOICE, 100)
    )
    share = store.record_allocation(_allocation(tenant, "share:snapshot", original, 60))
    source_read = Event()
    revision_committed = Event()

    class PausingCursor(psycopg.Cursor):
        def execute(self, query, *args, **kwargs):
            self.reading_evidence = "FROM commercial_cost_evidence" in str(query)
            return super().execute(query, *args, **kwargs)

        def fetchall(self):
            rows = super().fetchall()
            if self.reading_evidence:
                source_read.set()
                assert revision_committed.wait(timeout=10)
            return rows

    def report_connection():
        conn = admin_conn_factory()
        conn.cursor_factory = PausingCursor
        return conn

    def revise_sources():
        assert source_read.wait(timeout=10)
        try:
            store.record_evidence(replace(original, evidence_version=2, amount_minor=120))
            store.record_allocation(
                replace(
                    share,
                    allocation_version=2,
                    source_evidence_version=2,
                    allocated_amount_minor=80,
                )
            )
        finally:
            revision_committed.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        writer = pool.submit(revise_sources)
        report = PostgresCostEvidenceStore(report_connection).build_contract_report(
            tenant_id=tenant,
            period=_PERIOD,
            contract_ref=_CONTRACT,
            report_ref="report:snapshot",
            report_version=1,
        )
        writer.result(timeout=10)
    assert report.provider_invoice_minor == 60
    assert report.evidence_versions == ((original.evidence_ref, 1, original.evidence_hash),)
    assert report.allocation_versions == ((share.allocation_ref, 1, share.allocation_hash),)
