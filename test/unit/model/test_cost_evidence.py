"""BUD-03 pure cost evidence, allocation, and variance contracts."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from itertools import permutations

import pytest
from src.domain.services.cost_evidence import (
    CostAllocation,
    CostAllocationBasis,
    CostEvidence,
    CostEvidenceBasis,
    CostEvidenceKind,
    CostEvidenceValidationError,
    build_contract_cost_table,
)

TENANT = "11111111-1111-1111-1111-111111111111"
PERIOD = "2026-09"
CAPTURED = datetime(2026, 9, 10, 0, 0, tzinfo=UTC)


def evidence(
    ref: str,
    kind: CostEvidenceKind,
    amount: int | None,
    *,
    contract_ref: str | None = None,
    basis: CostEvidenceBasis | str = CostEvidenceBasis.MEASURED,
    version: int = 1,
    quantity: Decimal | None = None,
    quantity_unit: str | None = None,
) -> CostEvidence:
    return CostEvidence(
        tenant_id=TENANT,
        period=PERIOD,
        evidence_ref=ref,
        evidence_version=version,
        kind=kind,
        basis=basis,
        source_ref=f"source:{ref}",
        source_version="fixture-v1",
        contract_ref=contract_ref,
        amount_minor=amount,
        currency="KRW" if amount is not None else None,
        quantity=quantity,
        quantity_unit=quantity_unit,
        captured_at=CAPTURED,
    )


def allocation(
    ref: str,
    source: CostEvidence,
    amount: int | None,
    *,
    contract_ref: str = "contract:acme",
    version: int = 1,
) -> CostAllocation:
    return CostAllocation(
        tenant_id=TENANT,
        period=PERIOD,
        allocation_ref=ref,
        allocation_version=version,
        source_evidence_ref=source.evidence_ref,
        source_evidence_version=source.evidence_version,
        target_contract_ref=contract_ref,
        basis=CostAllocationBasis.EXPLICIT,
        allocation_key_ref="allocation-rule:v1",
        allocated_amount_minor=amount,
        currency="KRW" if amount is not None else None,
        allocated_at=CAPTURED,
    )


def test_cost_table_keeps_estimates_charges_and_labor_separate() -> None:
    estimate = evidence(
        "model-budget:2026-09",
        CostEvidenceKind.MODEL_BUDGET_ESTIMATE,
        100,
        contract_ref="contract:acme",
        basis=CostEvidenceBasis.ESTIMATE,
    )
    provider = evidence("provider-invoice:2026-09", CostEvidenceKind.PROVIDER_INVOICE, 130)
    charge = evidence(
        "subscription-charge:2026-09",
        CostEvidenceKind.SUBSCRIPTION_CHARGE,
        300,
        contract_ref="contract:acme",
        basis=CostEvidenceBasis.CHARGED,
    )
    onboarding = evidence(
        "onboarding-labor:2026-09",
        CostEvidenceKind.ONBOARDING_LABOR,
        40,
        contract_ref="contract:acme",
        quantity=Decimal("120"),
        quantity_unit="minute",
    )
    support = evidence(
        "support-labor:2026-09",
        CostEvidenceKind.SUPPORT_LABOR,
        20,
        contract_ref="contract:acme",
        quantity=Decimal("30"),
        quantity_unit="minute",
    )
    table = build_contract_cost_table(
        [estimate, provider, charge, onboarding, support],
        [allocation("provider-allocation:2026-09", provider, 100)],
        contract_ref="contract:acme",
        tenant_id=TENANT,
        period=PERIOD,
    )

    assert table.model_budget_estimate_minor == 100
    assert table.provider_invoice_minor == 100
    assert table.subscription_charge_minor == 300
    assert table.onboarding_labor_minor == 40
    assert table.support_labor_minor == 20
    assert table.allocated_cost_minor == 100
    assert table.unallocated_provider_cost_minor == 30
    assert table.provider_variance_minor == 0
    assert table.delivery_cost_minor == 160
    assert table.evidence_refs == tuple(
        sorted(item.evidence_ref for item in [estimate, provider, charge, onboarding, support])
    )
    assert table.source_trace_complete is True


def test_missing_amount_is_unknown_and_never_zero() -> None:
    estimate = evidence(
        "model-budget:unknown",
        CostEvidenceKind.MODEL_BUDGET_ESTIMATE,
        None,
        basis=CostEvidenceBasis.ESTIMATE,
    )
    provider = evidence("provider-invoice:unknown", CostEvidenceKind.PROVIDER_INVOICE, None)
    table = build_contract_cost_table(
        [estimate, provider],
        [],
        contract_ref="contract:acme",
        tenant_id=TENANT,
        period=PERIOD,
    )

    assert table.model_budget_estimate_minor is None
    assert table.provider_invoice_minor is None
    assert table.delivery_cost_minor is None
    assert table.provider_variance_minor is None
    assert table.unallocated_provider_cost_minor is None
    assert table.has_unknown_amounts is True


def test_direct_contract_evidence_does_not_require_fake_allocation() -> None:
    direct = evidence(
        "provider-invoice:direct",
        CostEvidenceKind.PROVIDER_INVOICE,
        55,
        contract_ref="contract:acme",
    )
    table = build_contract_cost_table(
        [direct],
        [],
        contract_ref="contract:acme",
        tenant_id=TENANT,
        period=PERIOD,
    )

    assert table.provider_invoice_minor == 55
    assert table.allocated_cost_minor is None
    assert table.unallocated_provider_cost_minor == 0


def test_allocation_is_bounded_to_known_source_and_currency() -> None:
    source = evidence("provider-invoice:bound", CostEvidenceKind.PROVIDER_INVOICE, 100)
    with pytest.raises(CostEvidenceValidationError, match="allocated amount"):
        CostAllocation(
            tenant_id=TENANT,
            period=PERIOD,
            allocation_ref="bad:over",
            allocation_version=1,
            source_evidence_ref=source.evidence_ref,
            source_evidence_version=source.evidence_version,
            target_contract_ref="contract:acme",
            basis=CostAllocationBasis.EXPLICIT,
            allocation_key_ref="allocation-rule:v1",
            allocated_amount_minor=101,
            currency="KRW",
            allocated_at=CAPTURED,
        ).validate_against(source, allocated_so_far=0)

    wrong_currency = allocation("bad:currency", source, 1)
    wrong_currency = CostAllocation(**{**wrong_currency.__dict__, "currency": "USD"})
    with pytest.raises(CostEvidenceValidationError, match="currency"):
        wrong_currency.validate_against(source, allocated_so_far=0)


def test_hash_is_stable_and_version_is_part_of_identity() -> None:
    first = evidence("model-budget:hash", CostEvidenceKind.MODEL_BUDGET_ESTIMATE, 10)
    same = evidence("model-budget:hash", CostEvidenceKind.MODEL_BUDGET_ESTIMATE, 10)
    second_version = evidence(
        "model-budget:hash",
        CostEvidenceKind.MODEL_BUDGET_ESTIMATE,
        10,
        version=2,
    )
    assert first.evidence_hash == same.evidence_hash
    assert first.evidence_hash != second_version.evidence_hash
    assert first.source_trace == ("source:model-budget:hash", "fixture-v1")


def test_new_evidence_version_replaces_old_version_in_a_report() -> None:
    old = evidence(
        "model-budget:revision",
        CostEvidenceKind.MODEL_BUDGET_ESTIMATE,
        10,
        contract_ref="contract:acme",
        basis=CostEvidenceBasis.ESTIMATE,
        version=1,
    )
    new = evidence(
        "model-budget:revision",
        CostEvidenceKind.MODEL_BUDGET_ESTIMATE,
        25,
        contract_ref="contract:acme",
        basis=CostEvidenceBasis.ESTIMATE,
        version=2,
    )
    table = build_contract_cost_table(
        [old, new],
        [],
        contract_ref="contract:acme",
        tenant_id=TENANT,
        period=PERIOD,
    )

    assert table.model_budget_estimate_minor == 25


def test_conflicting_historical_allocation_is_rejected_in_every_order() -> None:
    source = evidence("invoice:duplicates", CostEvidenceKind.PROVIDER_INVOICE, 100)
    original = allocation("share:duplicates", source, 20)
    conflict = replace(original, allocated_amount_minor=30)
    current = replace(original, allocation_version=2, allocated_amount_minor=40)
    for rows in permutations((original, conflict, current)):
        with pytest.raises(CostEvidenceValidationError, match="duplicate allocation identity"):
            build_contract_cost_table(
                [source], rows, tenant_id=TENANT, period=PERIOD, contract_ref="contract:acme"
            )


def test_report_keeps_exact_source_versions_and_hashes_even_with_unchanged_amounts() -> None:
    source = evidence("invoice:binding", CostEvidenceKind.PROVIDER_INVOICE, 100)
    share = allocation("share:binding", source, 60)
    revised = replace(source, evidence_version=2, source_version="corrected-source-v2")
    revised_share = replace(share, allocation_version=2, source_evidence_version=2)
    table = build_contract_cost_table(
        [source, revised],
        [share, revised_share],
        tenant_id=TENANT,
        period=PERIOD,
        contract_ref="contract:acme",
    )
    assert table.evidence_versions == ((revised.evidence_ref, 2, revised.evidence_hash),)
    assert table.allocation_versions == (
        (revised_share.allocation_ref, 2, revised_share.allocation_hash),
    )


def test_an_empty_report_does_not_claim_complete_source_tracing() -> None:
    table = build_contract_cost_table(
        [], [], tenant_id=TENANT, period=PERIOD, contract_ref="contract:empty"
    )
    assert table.source_trace_complete is False
