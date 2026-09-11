"""BIL-03 deterministic charge identity and request validation."""

import pytest
from src.infrastructure.billing.recurring import (
    ChargeLedgerStatus,
    RecurringChargeRequest,
    charge_id_for,
    idempotency_key_for,
)


def test_charge_identity_is_stable_for_tenant_period_and_revision() -> None:
    first = charge_id_for(tenant_id="tenant-a", billing_period="2026-09", billing_revision=4)
    replay = charge_id_for(tenant_id="tenant-a", billing_period="2026-09", billing_revision=4)
    different_period = charge_id_for(
        tenant_id="tenant-a", billing_period="2026-10", billing_revision=4
    )
    different_revision = charge_id_for(
        tenant_id="tenant-a", billing_period="2026-09", billing_revision=5
    )

    assert first == replay
    assert first != different_period
    assert first != different_revision
    assert idempotency_key_for(
        tenant_id="tenant-a", billing_period="2026-09", billing_revision=4
    ).startswith("storeos-recurring-")


def test_request_keeps_amount_opaque_and_rejects_invalid_values() -> None:
    request = RecurringChargeRequest(
        tenant_id="tenant-a",
        billing_period="2026-09",
        billing_revision=0,
        amount_ref="contract-price-ref",
        plan_ref="plan-ref",
        billable_stores=3,
    )
    assert request.amount_ref == "contract-price-ref"

    with pytest.raises(ValueError):
        RecurringChargeRequest(
            tenant_id="tenant-a",
            billing_period="2026-09",
            billing_revision=-1,
            amount_ref="price",
            plan_ref="plan",
            billable_stores=1,
        )
    with pytest.raises(ValueError):
        RecurringChargeRequest(
            tenant_id="tenant-a",
            billing_period="2026-09",
            billing_revision=0,
            amount_ref="",
            plan_ref="plan",
            billable_stores=1,
        )


def test_terminal_ledger_states_are_explicit() -> None:
    assert ChargeLedgerStatus.SUCCEEDED.terminal
    assert ChargeLedgerStatus.DECLINED.terminal
    assert ChargeLedgerStatus.NOT_SENT.terminal
    assert not ChargeLedgerStatus.PENDING.terminal
    assert not ChargeLedgerStatus.UNKNOWN.terminal
